"""
Lapisan layanan murni (tanpa input/print/tqdm) untuk modul SPI/SSI (Proyek A).
Mendukung dataset 1-sheet, CSV, serta multi-sheet (Mode A pisah per pulau & Mode B gabung).
"""

from __future__ import annotations

import gc
import sys
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import openpyxl

from app.config import (
    CODE_SPI_DIR,
    DATA_SOS_DIR,
    DATASET_SPI_DIR,
    PROJECT_ROOT,
    validate_safe_filename,
)
from app.jobs import JobCancelledError

if str(CODE_SPI_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_SPI_DIR))

from builder import build_combined_workbook, build_workbook  # noqa: E402
from metode import aggregate_monthly_all_das, compute_das_spi  # noqa: E402
from reader import (  # noqa: E402
    compute_dataset_sheets_details,
    find_template_file,
    list_dataset_files,
    read_dataset,
    scan_dataset_sheets_instant,
)
from validator import inspect_spi_sheet, validate_spi_metode2_vs_scipy  # noqa: E402

_BG_SCAN_LOCK = threading.Lock()
_BG_SCAN_ACTIVE: set[str] = set()


def _safe_dataset_path(filename: str) -> Path:
    target = (DATASET_SPI_DIR / filename).resolve()
    try:
        target.relative_to(DATASET_SPI_DIR.resolve())
    except ValueError as exc:
        raise PermissionError("Nama file dataset tidak valid.") from exc
    if not target.is_file():
        raise FileNotFoundError(f"File dataset '{filename}' tidak ditemukan di folder dataset/.")
    return target


def list_spi_datasets() -> List[Dict[str, Any]]:
    """Mengembalikan daftar file dataset SPI/SSI di folder `dataset/`."""
    files = list_dataset_files(DATASET_SPI_DIR)
    items: List[Dict[str, Any]] = []
    for idx, f in enumerate(files, start=1):
        stat = f.stat()
        items.append(
            {
                "nomor": idx,
                "name": f.name,
                "size_bytes": stat.st_size,
                "size_mb": round(stat.st_size / (1024 * 1024), 2),
                "modified_at": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
            }
        )
    return items


def get_dataset_sheets(filename: str) -> Dict[str, Any]:
    """
    Pemindaian 2-lapis:
    (a) Mengembalikan metadata instan (<dimension ref>, header 1-5, A6) segera.
    (b) Jika detail tanggal akhir belum di-cache di disk, jalankan pemindaian
        streaming XML di latar belakang agar UI bisa menampilkan 'menghitung...'.
    """
    target = _safe_dataset_path(filename)
    info = scan_dataset_sheets_instant(target)

    if not info.get("details_ready"):
        key = str(target)
        with _BG_SCAN_LOCK:
            if key not in _BG_SCAN_ACTIVE:
                _BG_SCAN_ACTIVE.add(key)

                def _bg_worker() -> None:
                    try:
                        compute_dataset_sheets_details(target)
                    except Exception:
                        pass
                    finally:
                        with _BG_SCAN_LOCK:
                            _BG_SCAN_ACTIVE.discard(key)

                threading.Thread(target=_bg_worker, daemon=True, name="sheet-detail-scan").start()

    return info


def check_spi_output_exists(output_name: str, output_mode: str, n_sheets: int) -> Dict[str, Any]:
    """Memeriksa apakah file/subfolder output sudah ada di `data SOS/`."""
    clean_out = validate_safe_filename(output_name)
    if n_sheets > 1 and output_mode == "pisah":
        target_dir = DATA_SOS_DIR / clean_out
        exists = target_dir.exists() and any(target_dir.glob("*.xlsx"))
        return {"exists": exists, "target": f"data SOS/{clean_out}/"}
    target_file = DATA_SOS_DIR / f"{clean_out}.xlsx"
    return {"exists": target_file.exists(), "target": f"data SOS/{clean_out}.xlsx"}


def preview_spi_dataset(filename: str, max_rows: int = 8) -> Dict[str, Any]:
    """Membaca cuplikan awal dataset SPI/SSI untuk pratinjau di UI."""
    target = _safe_dataset_path(filename)
    if target.suffix.lower() == ".csv":
        import csv

        rows: List[List[str]] = []
        with open(target, "r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.reader(fh)
            for i, row in enumerate(reader):
                rows.append([str(c) for c in row[:10]])
                if i >= max_rows:
                    break
        return {"filename": target.name, "preview_rows": rows}

    wb = openpyxl.load_workbook(target, read_only=True, data_only=True)
    ws = wb.active
    rows = []
    for i, row in enumerate(ws.iter_rows(values_only=True)):
        rows.append(["" if c is None else str(c) for c in row[:10]])
        if i >= max_rows:
            break
    wb.close()
    return {"filename": target.name, "preview_rows": rows}


def run_spi_analysis(
    filename: str,
    method: int,
    output_name: str,
    sheets: Optional[List[str]] = None,
    output_mode: str = "pisah",
    include_extra: bool = False,
    include_incomplete: bool = False,
    das_filter: Optional[str] = None,
    on_progress: Optional[Callable[[float, str, str], None]] = None,
    cancel_event: Optional[threading.Event] = None,
    register_cleanup: Optional[Callable[[Path], None]] = None,
) -> Dict[str, Any]:
    """
    Menjalankan analisis SPI/SSI untuk 1 atau banyak sheet/pulau:
    - 1 sheet: menulis `data SOS/<output_name>.xlsx` seperti sebelumnya.
    - >1 sheet Mode A ('pisah'): menulis `data SOS/<output_name>/<output_name>_<sheet>.xlsx` per pulau.
    - >1 sheet Mode B ('gabung'): menulis satu `data SOS/<output_name>.xlsx` gabungan union (Year, Month).
    """
    if method not in (1, 2):
        raise ValueError("Metode harus bernilai 1 (Template) atau 2 (Mentor).")
    if output_mode not in ("pisah", "gabung"):
        raise ValueError("Mode output tidak valid. Pilih 'pisah' atau 'gabung'.")

    clean_out = validate_safe_filename(output_name)
    dataset_path = _safe_dataset_path(filename)
    find_template_file(PROJECT_ROOT)

    scan_info = scan_dataset_sheets_instant(dataset_path)
    valid_map = {s["name"]: s for s in scan_info["sheets"] if s.get("valid")}

    if not sheets:
        # Kompatibilitas default: 'jawa' jika ada, atau sheet valid pertama
        if "jawa" in valid_map:
            target_sheets = ["jawa"]
        elif valid_map:
            target_sheets = [next(iter(valid_map.keys()))]
        else:
            raise ValueError(f"Tidak ada sheet valid di '{dataset_path.name}'.")
    else:
        target_sheets = []
        for s in sheets:
            if s not in valid_map:
                raise ValueError(f"Sheet '{s}' tidak ditemukan atau tidak valid pada '{dataset_path.name}'.")
            if s not in target_sheets:
                target_sheets.append(s)

    if not target_sheets:
        raise ValueError("Pilih minimal 1 pulau / sheet untuk diproses.")

    selected_das = [s.strip() for s in das_filter.split(",") if s.strip()] if das_filter else None

    def _emit(pct: float, stage: str, msg: str) -> None:
        if on_progress:
            on_progress(pct, stage, msg)

    def _check_cancel() -> None:
        if cancel_event and cancel_event.is_set():
            raise JobCancelledError("Analisis SPI/SSI dibatalkan oleh pengguna.")

    DATA_SOS_DIR.mkdir(parents=True, exist_ok=True)

    # KASUS 1: Tunggal (1 sheet) -> identik dengan perilaku sebelumnya
    if len(target_sheets) == 1:
        sh = target_sheets[0]
        target_path = DATA_SOS_DIR / f"{clean_out}.xlsx"
        if register_cleanup:
            register_cleanup(target_path)

        _check_cancel()
        _emit(5.0, "Membaca Dataset", f"Membaca sheet '{sh}' dari '{dataset_path.name}'...")
        dataset = read_dataset(dataset_path, selected_das=selected_das, sheet_name=sh)
        for w in dataset.date_warnings:
            _emit(15.0, "Membaca Dataset", f"[PERINGATAN TANGGAL - {sh}] {w}")
        _check_cancel()

        _emit(
            20.0,
            "Menghitung Indeks SPI/SSI",
            f"Data '{sh}' terbaca: {len(dataset.dates)} hari, {len(dataset.das_codes)} DAS. Metode {method}...",
        )

        def _cb(idx: int, total: int, das_code: str) -> None:
            _check_cancel()
            if idx == 1 or idx == total or idx % 50 == 0:
                pct = 20.0 + (idx / max(total, 1)) * 65.0
                _emit(pct, "Menghitung Indeks SPI/SSI", f"Pulau {sh} - DAS {idx}/{total}: {das_code}")

        summary = build_workbook(
            dataset=dataset,
            output_path=target_path,
            method=method,
            include_incomplete=include_incomplete,
            include_extra=include_extra,
            progress_cb=_cb,
        )
        _check_cancel()
        _emit(90.0, "Validasi & Simpan Workbook", f"Memeriksa sheet 'SPI' pada '{target_path.name}'...")
        spi_info = inspect_spi_sheet(target_path)
        size_mb = round(target_path.stat().st_size / (1024 * 1024), 2)
        _emit(100.0, "Validasi & Simpan Workbook", f"Selesai! '{target_path.name}' ({size_mb:.2f} MB) siap.")

        return {
            "scope": "spi",
            "output_mode": "single",
            "filename": target_path.name,
            "rel_path": target_path.name,
            "output_dir": str(DATA_SOS_DIR),
            "size_mb": size_mb,
            "n_months": summary["n_months"],
            "n_das": summary["n_das"],
            "method": method,
            "include_extra": include_extra,
            "error_cells": len(spi_info.get("error_cells", [])),
            "date_warnings": dataset.date_warnings,
        }

    # KASUS 2: Multi-sheet Mode A (Pisah per pulau)
    n_islands = len(target_sheets)
    if output_mode == "pisah":
        out_subdir = DATA_SOS_DIR / clean_out
        out_subdir.mkdir(parents=True, exist_ok=True)
        if register_cleanup:
            register_cleanup(out_subdir)

        island_results: List[Dict[str, Any]] = []
        generated_files: List[Dict[str, Any]] = []
        all_warnings: List[str] = []

        for s_idx, sh in enumerate(target_sheets, start=1):
            _check_cancel()
            stage_name = f"Pulau {s_idx}/{n_islands}: {sh}"
            base_pct = ((s_idx - 1) / n_islands) * 100.0
            span_pct = 100.0 / n_islands
            out_file = out_subdir / f"{clean_out}_{sh}.xlsx"

            try:
                _emit(base_pct + 2.0, stage_name, f"Pulau {s_idx}/{n_islands}: {sh} - Membaca dataset...")
                dataset = read_dataset(dataset_path, selected_das=selected_das, sheet_name=sh)
                for w in dataset.date_warnings:
                    all_warnings.append(f"[{sh}] {w}")
                    _emit(base_pct + span_pct * 0.2, stage_name, f"[PERINGATAN TANGGAL - {sh}] {w}")

                def _cb_a(idx: int, total: int, das_code: str, _sh=sh, _s_idx=s_idx, _base=base_pct, _span=span_pct) -> None:
                    _check_cancel()
                    if idx == 1 or idx == total or idx % 100 == 0:
                        pct = _base + _span * (0.25 + 0.65 * (idx / max(total, 1)))
                        _emit(pct, stage_name, f"Pulau {_s_idx}/{n_islands}: {_sh} - Menghitung SPI per DAS ({idx}/{total})")

                summary = build_workbook(
                    dataset=dataset,
                    output_path=out_file,
                    method=method,
                    include_incomplete=include_incomplete,
                    include_extra=include_extra,
                    progress_cb=_cb_a,
                )
                size_mb = round(out_file.stat().st_size / (1024 * 1024), 2)
                rel = f"{clean_out}/{out_file.name}"
                generated_files.append(
                    {
                        "sheet": sh,
                        "filename": out_file.name,
                        "rel_path": rel,
                        "size_mb": size_mb,
                        "n_months": summary["n_months"],
                        "n_das": summary["n_das"],
                    }
                )
                island_results.append({"sheet": sh, "status": "ok", "filename": out_file.name, "size_mb": size_mb})
                _emit(base_pct + span_pct * 0.98, stage_name, f"Pulau {s_idx}/{n_islands}: {sh} selesai -> {out_file.name} ({size_mb:.2f} MB)")
                del dataset
                gc.collect()
            except JobCancelledError:
                raise
            except PermissionError:
                err_msg = f"File '{out_file.name}' sedang dibuka di Excel, tutup lalu coba lagi."
                island_results.append({"sheet": sh, "status": "error", "error": err_msg})
                _emit(base_pct + span_pct * 0.98, stage_name, f"[ERROR] {sh}: {err_msg}")
            except Exception as exc:
                island_results.append({"sheet": sh, "status": "error", "error": str(exc)})
                _emit(base_pct + span_pct * 0.98, stage_name, f"[ERROR] {sh}: {exc}")

        if not generated_files:
            raise RuntimeError("Semua pulau gagal diproses pada Mode Pisah.")

        return {
            "scope": "spi",
            "output_mode": "pisah",
            "folder_rel": f"data SOS/{clean_out}/",
            "files": generated_files,
            "island_results": island_results,
            "n_success": len(generated_files),
            "n_total": n_islands,
            "method": method,
            "date_warnings": all_warnings,
        }

    # KASUS 3: Multi-sheet Mode B (Gabung jadi satu file berisi banyak sheet per pulau)
    target_path = DATA_SOS_DIR / f"{clean_out}.xlsx"
    if register_cleanup:
        register_cleanup(target_path)

    sheet_entries: List[Dict[str, Any]] = []
    all_warnings = []
    eff_extra = include_extra and method == 2
    if include_extra and method == 1:
        _emit(2.0, f"Pulau 1/{n_islands}: {target_sheets[0]}", "[INFO] Opsi --extra pada Mode B hanya tersedia untuk Metode 2 (sheet Kelas); dilewati pada Metode 1.")

    for s_idx, sh in enumerate(target_sheets, start=1):
        _check_cancel()
        stage_name = f"Pulau {s_idx}/{n_islands}: {sh}"
        base_pct = ((s_idx - 1) / n_islands) * 80.0
        span_pct = 80.0 / n_islands

        _emit(base_pct + 1.0, stage_name, f"Pulau {s_idx}/{n_islands}: {sh} - Membaca dataset...")
        dataset = read_dataset(dataset_path, selected_das=selected_das, sheet_name=sh)
        for w in dataset.date_warnings:
            all_warnings.append(f"[{sh}] {w}")
            _emit(base_pct + span_pct * 0.2, stage_name, f"[PERINGATAN TANGGAL - {sh}] {w}")

        target_months = (
            sorted({(d.year, d.month) for d in dataset.dates})
            if include_incomplete
            else list(dataset.complete_months)
        )
        if not target_months:
            raise ValueError(f"Tidak ada bulan lengkap pada sheet '{sh}'.")

        monthly_all = aggregate_monthly_all_das(dataset.dates, dataset.values, target_months)
        n_das_sh = len(dataset.das_codes)
        results_sh = []
        for j, das_code in enumerate(dataset.das_codes):
            _check_cancel()
            if j == 0 or (j + 1) == n_das_sh or (j + 1) % 100 == 0:
                pct = base_pct + span_pct * (0.3 + 0.65 * ((j + 1) / max(n_das_sh, 1)))
                _emit(pct, stage_name, f"Pulau {s_idx}/{n_islands}: {sh} - Menghitung SPI per DAS ({j + 1}/{n_das_sh})")
            results_sh.append(
                compute_das_spi(
                    das_code=das_code,
                    target_months=target_months,
                    das_monthly_vals=monthly_all[:, j],
                    method=method,
                    limit=0.0,
                )
            )

        sheet_entries.append(
            {
                "sheet_name": sh,
                "target_months": target_months,
                "das_codes": dataset.das_codes,
                "results": results_sh,
            }
        )
        # Bebaskan matriks data harian dari RAM segera setelah tiap pulau selesai
        del dataset, monthly_all
        gc.collect()

    _check_cancel()
    _emit(85.0, "Menulis File Gabungan", f"Menulis workbook gabungan '{target_path.name}' (mode hemat memori)...")
    comb = build_combined_workbook(
        output_path=target_path,
        sheet_entries=sheet_entries,
        method=method,
        include_extra=eff_extra,
    )
    for dw in comb.get("duplicate_warnings", []):
        all_warnings.append(dw)
        _emit(95.0, "Menulis File Gabungan", f"[DUPLIKAT KODE DAS] {dw}")

    size_mb = round(target_path.stat().st_size / (1024 * 1024), 2)
    _emit(100.0, "Menulis File Gabungan", f"Selesai! '{target_path.name}' ({size_mb:.2f} MB, {comb['n_months']} bulan x {comb['n_das']} DAS).")

    return {
        "scope": "spi",
        "output_mode": "gabung",
        "filename": target_path.name,
        "rel_path": target_path.name,
        "output_dir": str(DATA_SOS_DIR),
        "size_mb": size_mb,
        "n_months": comb["n_months"],
        "n_das": comb["n_das"],
        "method": method,
        "include_extra": eff_extra,
        "duplicate_warnings": comb.get("duplicate_warnings", []),
        "date_warnings": all_warnings,
    }
