"""
Lapisan layanan murni (tanpa input/print/tqdm) untuk modul SPI/SSI (Proyek A).
Memanggil fungsi inti di folder `code/` tanpa mengubah logika perhitungannya.
"""

from __future__ import annotations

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

from builder import build_workbook  # noqa: E402
from reader import find_template_file, list_dataset_files, read_dataset  # noqa: E402
from validator import inspect_spi_sheet, validate_spi_metode2_vs_scipy  # noqa: E402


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


def preview_spi_dataset(filename: str, max_rows: int = 8) -> Dict[str, Any]:
    """Membaca cuplikan awal dataset SPI/SSI untuk pratinjau di UI."""
    target = (DATASET_SPI_DIR / filename).resolve()
    try:
        target.relative_to(DATASET_SPI_DIR.resolve())
    except ValueError as exc:
        raise PermissionError("Nama file dataset tidak valid.") from exc

    if not target.is_file():
        raise FileNotFoundError(f"File dataset '{filename}' tidak ditemukan.")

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
    include_extra: bool = False,
    include_incomplete: bool = False,
    das_filter: Optional[str] = None,
    on_progress: Optional[Callable[[float, str, str], None]] = None,
    cancel_event: Optional[threading.Event] = None,
    register_cleanup: Optional[Callable[[Path], None]] = None,
) -> Dict[str, Any]:
    """Menjalankan analisis SPI/SSI secara murni dengan callback progress dan pembatalan."""
    if method not in (1, 2):
        raise ValueError("Metode harus bernilai 1 (Template) atau 2 (Mentor).")

    clean_out = validate_safe_filename(output_name)
    dataset_path = (DATASET_SPI_DIR / filename).resolve()
    try:
        dataset_path.relative_to(DATASET_SPI_DIR.resolve())
    except ValueError as exc:
        raise PermissionError("Path dataset berada di luar folder dataset/.") from exc

    if not dataset_path.is_file():
        raise FileNotFoundError(f"Dataset '{filename}' tidak ditemukan di folder dataset/.")

    # Cek keberadaan template (sesuai perilaku CLI lama)
    find_template_file(PROJECT_ROOT)

    DATA_SOS_DIR.mkdir(parents=True, exist_ok=True)
    target_path = DATA_SOS_DIR / f"{clean_out}.xlsx"
    if register_cleanup:
        register_cleanup(target_path)

    def _emit(pct: float, stage: str, msg: str) -> None:
        if on_progress:
            on_progress(pct, stage, msg)

    def _check_cancel() -> None:
        if cancel_event and cancel_event.is_set():
            raise JobCancelledError("Analisis SPI/SSI dibatalkan oleh pengguna.")

    _check_cancel()
    _emit(5.0, "Membaca Dataset", f"Membaca dataset '{dataset_path.name}'...")

    selected_das = [s.strip() for s in das_filter.split(",") if s.strip()] if das_filter else None
    dataset = read_dataset(dataset_path, selected_das=selected_das)
    _check_cancel()

    _emit(
        20.0,
        "Menghitung Indeks SPI/SSI",
        f"Data terbaca: {len(dataset.dates)} hari, {len(dataset.das_codes)} DAS. Memulai Metode {method}...",
    )

    if dataset.incomplete_months:
        inc_str = ", ".join(f"{y}-{m:02d} ({act}/{cal})" for y, m, act, cal in dataset.incomplete_months)
        info_inc = (
            f"Mode sertakan bulan tidak lengkap: {inc_str}"
            if include_incomplete
            else f"Bulan tidak lengkap dikeluarkan: {inc_str}"
        )
        _emit(22.0, "Menghitung Indeks SPI/SSI", info_inc)

    def _cb(idx: int, total: int, das_code: str) -> None:
        _check_cancel()
        if idx == 1 or idx == total or idx % 25 == 0:
            pct = 22.0 + (idx / max(total, 1)) * 63.0
            _emit(pct, "Menghitung Indeks SPI/SSI", f"Memproses DAS {idx}/{total}: {das_code}")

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
    extra_validation = None
    if method == 2 and dataset.das_codes:
        extra_validation = validate_spi_metode2_vs_scipy(
            target_path, dataset_path, das_code=dataset.das_codes[0]
        )

    size_mb = round(target_path.stat().st_size / (1024 * 1024), 2)
    _emit(
        100.0,
        "Validasi & Simpan Workbook",
        f"Selesai! File '{target_path.name}' ({size_mb:.2f} MB) berhasil dibuat.",
    )

    return {
        "scope": "spi",
        "filename": target_path.name,
        "rel_path": target_path.name,
        "output_dir": str(DATA_SOS_DIR),
        "size_mb": size_mb,
        "n_months": summary["n_months"],
        "n_das": summary["n_das"],
        "method": method,
        "include_extra": include_extra,
        "error_cells": len(spi_info.get("error_cells", [])),
        "validation_passed": extra_validation["passed"] if extra_validation else True,
    }
