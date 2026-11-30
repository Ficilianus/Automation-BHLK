"""
Modul pembangun workbook Excel output menggunakan XlsxWriter.
Default menghasilkan satu sheet gabungan 'SPI'. Opsi include_extra=True menambahkan
sheet pendukung ('Kelas' untuk Metode 2, 'Data bulanan', dan 'jawa').
"""

from __future__ import annotations

import math
from datetime import datetime
from pathlib import Path
from typing import Callable, List, Optional

import numpy as np
import xlsxwriter
from xlsxwriter.utility import xl_col_to_name

from metode import DasSpiResult, aggregate_monthly_all_das, compute_das_spi
from reader import DailyDataset


def _safe_sheet_name(raw_name: str, used_names: set[str]) -> str:
    """Memastikan nama sheet valid Excel (maks 31 karakter, tanpa karakter terlarang)."""
    cleaned = raw_name
    for ch in ("\\", "/", "?", "*", "[", "]", ":"):
        cleaned = cleaned.replace(ch, "_")
    cleaned = cleaned.strip() or "Sheet"
    base = cleaned[:31]
    candidate = base
    counter = 1
    while candidate.lower() in used_names:
        suffix = f"_{counter}"
        candidate = base[: 31 - len(suffix)] + suffix
        counter += 1
    used_names.add(candidate.lower())
    return candidate


def _write_spi_or_kelas_sheet(
    ws: xlsxwriter.worksheet.Worksheet,
    target_months: List[tuple[int, int]],
    das_codes: List[str],
    results: List[DasSpiResult],
    is_kelas: bool,
    fmt_hdr,
    fmt_ym,
    fmt_val,
) -> None:
    """Menulis sheet gabungan 'SPI' atau 'Kelas' dengan freeze panes di C2."""
    n_das = len(das_codes)

    ws.freeze_panes(1, 2)  # C2
    ws.set_column(0, 1, 7)
    ws.set_column(2, 1 + n_das, 15 if is_kelas else 11)

    ws.write(0, 0, "Year", fmt_hdr)
    ws.write(0, 1, "Month", fmt_hdr)
    for j, code in enumerate(das_codes):
        ws.write(0, 2 + j, code, fmt_hdr)

    for i, (yr, mo) in enumerate(target_months):
        r_idx = 1 + i
        ws.write_number(r_idx, 0, yr, fmt_ym)
        ws.write_number(r_idx, 1, mo, fmt_ym)

        for j in range(n_das):
            res = results[j]
            if is_kelas:
                val = res.ts_kelas[i]
                if val is not None and val != "":
                    ws.write_string(r_idx, 2 + j, val, fmt_val)
            else:
                val_num = res.ts_spi[i]
                if val_num is not None and not math.isnan(val_num) and not math.isinf(val_num):
                    ws.write_number(r_idx, 2 + j, float(val_num), fmt_val)


def build_workbook(
    dataset: DailyDataset,
    output_path: Path,
    method: int,
    include_incomplete: bool = False,
    include_extra: bool = False,
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
) -> dict:
    """
    Membangun workbook Excel output:
    - Default: satu sheet gabungan 'SPI' berisi nilai angka presisi penuh (format '0.000').
    - Jika include_extra=True: tambahkan 'Kelas' (khusus Metode 2), 'Data bulanan', dan 'jawa'.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if include_incomplete:
        target_months = sorted({(d.year, d.month) for d in dataset.dates})
    else:
        target_months = list(dataset.complete_months)

    if not target_months:
        raise ValueError("Tidak ada bulan lengkap yang dapat dianalisis dari dataset.")

    monthly_all = aggregate_monthly_all_das(dataset.dates, dataset.values, target_months)
    n_days, n_das = dataset.values.shape
    n_months = len(target_months)

    # Hitung seluruh DAS di Python terlebih dahulu
    results: List[DasSpiResult] = []
    for j, das_code in enumerate(dataset.das_codes):
        if progress_cb:
            progress_cb(j + 1, n_das, das_code)
        res = compute_das_spi(
            das_code=das_code,
            target_months=target_months,
            das_monthly_vals=monthly_all[:, j],
            method=method,
            limit=0.0,
        )
        results.append(res)

    wb = xlsxwriter.Workbook(
        str(output_path),
        {"constant_memory": False, "nan_inf_to_errors": True},
    )

    fmt_default = wb.add_format({"font_name": "Aptos Narrow", "font_size": 11})
    fmt_spi_hdr = wb.add_format({"font_name": "Aptos Narrow", "font_size": 11, "bold": True})
    fmt_spi_ym = wb.add_format({"font_name": "Aptos Narrow", "font_size": 11, "num_format": "0"})
    fmt_spi_val = wb.add_format({"font_name": "Aptos Narrow", "font_size": 11, "num_format": "0.000"})

    used_sheet_names: set[str] = set()

    # 1. Sheet utama 'SPI'
    ws_spi = wb.add_worksheet(_safe_sheet_name("SPI", used_sheet_names))
    _write_spi_or_kelas_sheet(
        ws=ws_spi,
        target_months=target_months,
        das_codes=dataset.das_codes,
        results=results,
        is_kelas=False,
        fmt_hdr=fmt_spi_hdr,
        fmt_ym=fmt_spi_ym,
        fmt_val=fmt_spi_val,
    )

    # 2. Sheet tambahan jika --extra aktif
    if include_extra:
        if method == 2:
            ws_kelas = wb.add_worksheet(_safe_sheet_name("Kelas", used_sheet_names))
            _write_spi_or_kelas_sheet(
                ws=ws_kelas,
                target_months=target_months,
                das_codes=dataset.das_codes,
                results=results,
                is_kelas=True,
                fmt_hdr=fmt_spi_hdr,
                fmt_ym=fmt_spi_ym,
                fmt_val=fmt_default,
            )

        daily_sheet_name = _safe_sheet_name(dataset.sheet_name or "jawa", used_sheet_names)
        monthly_sheet_name = _safe_sheet_name("Data bulanan", used_sheet_names)

        fmt_date_daily = wb.add_format(
            {"font_name": "Aptos Narrow", "font_size": 11, "num_format": "m/d/yy h:mm"}
        )
        fmt_date_hdr = wb.add_format(
            {"font_name": "Aptos Narrow", "font_size": 11, "num_format": "mm-dd-yy"}
        )
        fmt_month_yr = wb.add_format(
            {"font_name": "Aptos Narrow", "font_size": 11, "num_format": r"mmmm\ yyyy"}
        )
        fmt_note = wb.add_format(
            {"font_name": "Aptos Narrow", "font_size": 10, "italic": True, "font_color": "#B00020"}
        )

        # Sheet 'Data bulanan'
        ws_mon = wb.add_worksheet(monthly_sheet_name)
        ws_mon.set_column(0, 0, 16.66)
        ws_mon.set_column(1, n_das, 10.22)
        ws_mon.merge_range("A1:A4", None, fmt_default)

        for r_idx in range(4):
            row_hdr = dataset.header_rows[r_idx]
            for c_idx in range(1, len(row_hdr)):
                val = row_hdr[c_idx]
                if val is not None:
                    ws_mon.write(r_idx, c_idx, val, fmt_default)

        ws_mon.write(4, 0, "Date", fmt_date_hdr)
        for j, code in enumerate(dataset.das_codes):
            ws_mon.write(4, 1 + j, code, fmt_default)

        start_year = target_months[0][0]
        start_month = target_months[0][1]
        last_daily_row = 5 + n_days

        for idx, (yr, mo) in enumerate(target_months):
            r_excel = 6 + idx
            r_idx = 5 + idx
            month_offset = start_month - 1 + idx
            date_formula = (
                f"=DATE({start_year}, {month_offset + 1}, 1)"
                if start_month != 1
                else f"=DATE({start_year}, ROW(A{idx + 1}), 1)"
            )
            ws_mon.write_formula(r_idx, 0, date_formula, fmt_month_yr, datetime(yr, mo, 1))

            for j in range(n_das):
                col_ltr = xl_col_to_name(1 + j)
                avg_formula = (
                    f"=AVERAGEIFS({daily_sheet_name}!{col_ltr}$6:{col_ltr}${last_daily_row}, "
                    f'{daily_sheet_name}!$A$6:$A${last_daily_row}, ">="&$A{r_excel}, '
                    f'{daily_sheet_name}!$A$6:$A${last_daily_row}, "<"&EDATE($A{r_excel}, 1))'
                )
                val = float(monthly_all[idx, j])
                if np.isnan(val):
                    ws_mon.write_formula(r_idx, 1 + j, avg_formula, fmt_default)
                else:
                    ws_mon.write_formula(r_idx, 1 + j, avg_formula, fmt_default, val)

        note_parts = []
        if not include_incomplete and dataset.incomplete_months:
            inc_str = ", ".join(
                f"{y}-{m:02d} ({act}/{cal} hari)"
                for y, m, act, cal in dataset.incomplete_months
            )
            note_parts.append(f"Catatan: Bulan tidak lengkap dikeluarkan: {inc_str}.")
        if dataset.missing_days_count > 0:
            note_parts.append(
                f"Peringatan: Terdeteksi {dataset.missing_days_count} hari hilang pada data harian."
            )
        if note_parts:
            ws_mon.write(5 + n_months + 1, 0, " ".join(note_parts), fmt_note)

        # Sheet 'jawa' (data harian asli)
        ws_daily = wb.add_worksheet(daily_sheet_name)
        for r_idx in range(5):
            row_hdr = dataset.header_rows[r_idx]
            for c_idx, val in enumerate(row_hdr):
                if val is not None:
                    ws_daily.write(r_idx, c_idx, val, fmt_default)

        for i in range(n_days):
            r = 5 + i
            ws_daily.write_datetime(r, 0, dataset.dates[i], fmt_date_daily)
            row_vals = dataset.values[i]
            for j in range(n_das):
                v = float(row_vals[j])
                if not np.isnan(v) and not np.isinf(v):
                    ws_daily.write_number(r, 1 + j, v, fmt_default)

    wb.close()

    return {
        "n_days": n_days,
        "n_das": n_das,
        "n_months": n_months,
        "missing_days": dataset.missing_days_count,
        "incomplete_months": dataset.incomplete_months,
        "output_path": output_path,
        "results": results,
    }


def build_combined_workbook(
    output_path: Path,
    sheet_entries: List[dict],
    method: int,
    include_extra: bool = False,
) -> dict:
    """
    Membangun SATU workbook gabungan (Mode B) yang berisi BANYAK sheet,
    satu sheet untuk setiap pulau/sheet terpilih (dinamai sesuai nama pulau).
    Menggunakan `constant_memory=True` agar hemat RAM saat menulis banyak sheet/kolom.
    """
    if not sheet_entries:
        raise ValueError("Tidak ada data pulau yang dapat digabungkan.")

    for ent in sheet_entries:
        if not ent["target_months"]:
            raise ValueError(f"Tidak ada bulan lengkap pada sheet '{ent['sheet_name']}'.")
        total_cols = 2 + len(ent["das_codes"])
        total_rows = 1 + len(ent["target_months"])
        if total_cols > 16384:
            raise ValueError(
                f"Sheet '{ent['sheet_name']}' memiliki {total_cols} kolom, melebihi batas Excel (16.384 kolom)."
            )
        if total_rows > 1048576:
            raise ValueError(
                f"Sheet '{ent['sheet_name']}' memiliki {total_rows} baris, melebihi batas Excel (1.048.576 baris)."
            )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb = xlsxwriter.Workbook(
        str(output_path),
        {"constant_memory": True, "nan_inf_to_errors": True},
    )
    fmt_default = wb.add_format({"font_name": "Aptos Narrow", "font_size": 11})
    fmt_spi_hdr = wb.add_format({"font_name": "Aptos Narrow", "font_size": 11, "bold": True})
    fmt_spi_ym = wb.add_format({"font_name": "Aptos Narrow", "font_size": 11, "num_format": "0"})
    fmt_spi_val = wb.add_format({"font_name": "Aptos Narrow", "font_size": 11, "num_format": "0.000"})

    used_sheet_names: set[str] = set()
    total_das = 0
    max_months = 0
    written_sheets: List[str] = []

    for ent in sheet_entries:
        s_name = _safe_sheet_name(ent["sheet_name"], used_sheet_names)
        ws = wb.add_worksheet(s_name)
        _write_spi_or_kelas_sheet(
            ws=ws,
            target_months=ent["target_months"],
            das_codes=ent["das_codes"],
            results=ent["results"],
            is_kelas=False,
            fmt_hdr=fmt_spi_hdr,
            fmt_ym=fmt_spi_ym,
            fmt_val=fmt_spi_val,
        )
        written_sheets.append(s_name)
        total_das += len(ent["das_codes"])
        max_months = max(max_months, len(ent["target_months"]))

        # Mode B + --extra: sheet Kelas per pulau khusus Metode 2
        if include_extra and method == 2:
            k_name = _safe_sheet_name(f"Kelas_{ent['sheet_name']}", used_sheet_names)
            ws_k = wb.add_worksheet(k_name)
            _write_spi_or_kelas_sheet(
                ws=ws_k,
                target_months=ent["target_months"],
                das_codes=ent["das_codes"],
                results=ent["results"],
                is_kelas=True,
                fmt_hdr=fmt_spi_hdr,
                fmt_ym=fmt_spi_ym,
                fmt_val=fmt_default,
            )

    wb.close()
    return {
        "n_das": total_das,
        "n_months": max_months,
        "sheets_written": written_sheets,
        "duplicate_warnings": [],
        "output_path": output_path,
    }
