"""
Modul validasi untuk format sheet gabungan 'SPI':
1. Pengecekan LibreOffice headless (soffice) jika tersedia.
2. Validasi regresi Metode 1 sheet 'SPI' terhadap nilai cached sheet 'jawa_L0001' di template.
3. Validasi independen Metode 2 sheet 'SPI' terhadap perhitungan SciPy.
4. Pemeriksaan integritas struktur sheet 'SPI' (jumlah baris, kolom, dan bebas error/#N/A/nan).
"""

from __future__ import annotations

import math
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import List, Tuple

import numpy as np
import openpyxl
from scipy import stats

from metode import aggregate_monthly_all_das
from reader import read_dataset


EXCEL_ERRORS = ("#DIV/0!", "#NAME?", "#NUM!", "#REF!", "#N/A", "#VALUE!", "nan", "NaN")


def check_libreoffice_recalc(xlsx_path: Path) -> dict:
    """
    Mencari executable 'soffice'. Jika tersedia, menjalankan konversi headless untuk
    menghitung ulang seluruh rumus dan memeriksa apakah ada cell error Excel.
    """
    soffice = shutil.which("soffice")
    if not soffice:
        for candidate in (
            r"C:\Program Files\LibreOffice\program\soffice.exe",
            r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
        ):
            if Path(candidate).exists():
                soffice = candidate
                break

    if not soffice:
        return {
            "available": False,
            "message": "LibreOffice (soffice) tidak ditemukan di sistem; melewati recalc LibreOffice.",
            "errors": [],
        }

    with tempfile.TemporaryDirectory() as tmpdir:
        cmd = [
            soffice,
            "--headless",
            "--convert-to",
            "xlsx",
            "--outdir",
            tmpdir,
            str(xlsx_path),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        if proc.returncode != 0:
            return {
                "available": True,
                "message": f"LibreOffice gagal dijalankan: {proc.stderr.strip()}",
                "errors": [],
            }

        recalc_path = Path(tmpdir) / xlsx_path.name
        wb = openpyxl.load_workbook(recalc_path, read_only=True, data_only=True)
        found_errors: List[Tuple[str, str, str]] = []
        try:
            for sname in wb.sheetnames:
                ws = wb[sname]
                for r_idx, row in enumerate(ws.iter_rows(values_only=True), start=1):
                    for c_idx, val in enumerate(row, start=1):
                        if isinstance(val, str) and any(val.startswith(e) for e in EXCEL_ERRORS):
                            found_errors.append((sname, f"R{r_idx}C{c_idx}", val))
        finally:
            wb.close()

    return {
        "available": True,
        "message": "LibreOffice recalc selesai.",
        "errors": found_errors,
    }


def inspect_spi_sheet(output_path: Path) -> dict:
    """
    Memeriksa struktur sheet 'SPI': jumlah baris data, jumlah kolom DAS,
    dan memastikan tidak ada nilai error (#N/A, #NUM!, #DIV/0!, nan).
    """
    wb = openpyxl.load_workbook(output_path, read_only=True, data_only=True)
    try:
        if "SPI" not in wb.sheetnames:
            raise ValueError("Sheet 'SPI' tidak ditemukan di file hasil.")
        ws = wb["SPI"]
        rows = list(ws.iter_rows(values_only=True))
    finally:
        wb.close()

    header = list(rows[0]) if rows else []
    das_cols = [str(c) for c in header[2:] if c is not None]
    data_rows = [r for r in rows[1:] if r and r[0] is not None]

    error_cells: List[Tuple[int, int, str]] = []
    for r_idx, r in enumerate(data_rows, start=2):
        for c_idx, val in enumerate(r, start=1):
            if isinstance(val, str) and any(val.strip().startswith(e) for e in EXCEL_ERRORS):
                error_cells.append((r_idx, c_idx, val))
            elif isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
                error_cells.append((r_idx, c_idx, str(val)))

    return {
        "n_rows": len(data_rows),
        "n_das": len(das_cols),
        "das_headers_sample": das_cols[:5],
        "error_cells": error_cells,
        "sample_rows": [list(r[:7]) for r in data_rows[:10]],
    }


def validate_spi_metode1_vs_template(
    output_path: Path,
    template_path: Path,
    das_code: str = "jawa_L0001",
    tol: float = 1e-6,
) -> dict:
    """
    Membandingkan kolom DAS di sheet 'SPI' hasil Metode 1 (--include-incomplete)
    dengan nilai cached kolom AK (NormsInv) di sheet template (mis. 'jawa_L0001').
    """
    wb_out = openpyxl.load_workbook(output_path, read_only=True, data_only=True)
    try:
        ws_spi = wb_out["SPI"]
        out_rows = list(ws_spi.iter_rows(values_only=True))
    finally:
        wb_out.close()

    header = list(out_rows[0])
    if das_code not in header:
        raise ValueError(f"Kolom '{das_code}' tidak ditemukan di sheet 'SPI'.")
    col_idx = header.index(das_code)

    wb_tpl = openpyxl.load_workbook(template_path, read_only=True, data_only=True)
    try:
        ws_tpl = wb_tpl[das_code]
        tpl_rows = list(ws_tpl.iter_rows(values_only=True))
    finally:
        wb_tpl.close()

    out_vals = [r[col_idx] for r in out_rows[1:] if r and r[0] is not None]
    tpl_vals = [r[36] for r in tpl_rows[3:] if len(r) > 36 and r[36] is not None]

    n_cmp = min(len(out_vals), len(tpl_vals))
    max_diff = 0.0
    mismatches = 0
    for i in range(n_cmp):
        diff = abs(float(out_vals[i]) - float(tpl_vals[i]))
        max_diff = max(max_diff, diff)
        if diff > tol:
            mismatches += 1

    return {
        "das_code": das_code,
        "n_compared": n_cmp,
        "len_out": len(out_vals),
        "len_tpl": len(tpl_vals),
        "max_diff": max_diff,
        "mismatches": mismatches,
        "passed": (len(out_vals) == len(tpl_vals) and mismatches == 0),
    }


def validate_spi_metode2_vs_scipy(
    output_path: Path,
    dataset_path: Path,
    das_code: str = "jawa_L0001",
    tol: float = 1e-6,
) -> dict:
    """
    Memvalidasi nilai pada sheet 'SPI' hasil Metode 2 terhadap perhitungan independen SciPy.
    """
    dataset = read_dataset(dataset_path, selected_das=[das_code])
    target_months = list(dataset.complete_months)
    monthly_all = aggregate_monthly_all_das(dataset.dates, dataset.values, target_months)

    # Hitung independen per bulan kalender
    expected: List[float | None] = []
    for i, (yr, mo) in enumerate(target_months):
        x = float(monthly_all[i, 0])
        if math.isnan(x):
            expected.append(None)
            continue

        mo_vals = np.array(
            [
                float(monthly_all[k, 0])
                for k, (_, m_k) in enumerate(target_months)
                if m_k == mo and not math.isnan(monthly_all[k, 0])
            ],
            dtype=np.float64,
        )
        n = len(mo_vals)
        m = int(np.sum(mo_vals <= 0.0))
        q = m / n if n > 0 else 1.0
        pos = mo_vals[mo_vals > 0.0]

        if q >= 1.0:
            expected.append(0.0)
            continue
        if len(pos) < 2:
            expected.append(0.0)
            continue
        a_val = math.log(float(np.mean(pos))) - float(np.mean(np.log(pos)))
        if a_val <= 1e-12:
            expected.append(0.0)
            continue
        alpha = (1.0 + math.sqrt(1.0 + 4.0 * a_val / 3.0)) / (4.0 * a_val)
        beta = float(np.mean(pos)) / alpha
        g_val = 0.0 if x <= 0.0 else float(stats.gamma.cdf(x, a=alpha, scale=beta))
        h_val = min(max(q + (1.0 - q) * g_val, 1e-10), 1.0 - 1e-10)
        expected.append(float(stats.norm.ppf(h_val)))

    wb_out = openpyxl.load_workbook(output_path, read_only=True, data_only=True)
    try:
        ws_spi = wb_out["SPI"]
        out_rows = list(ws_spi.iter_rows(values_only=True))
    finally:
        wb_out.close()

    header = list(out_rows[0])
    col_idx = header.index(das_code)
    out_vals = [r[col_idx] for r in out_rows[1:] if r and r[0] is not None]

    max_diff = 0.0
    mismatches = 0
    for i in range(min(len(out_vals), len(expected))):
        if expected[i] is None and out_vals[i] is None:
            continue
        if expected[i] is None or out_vals[i] is None:
            mismatches += 1
            continue
        diff = abs(float(out_vals[i]) - float(expected[i]))
        max_diff = max(max_diff, diff)
        if diff > tol:
            mismatches += 1

    return {
        "das_code": das_code,
        "n_months": len(out_vals),
        "max_diff": max_diff,
        "mismatches": mismatches,
        "passed": (len(out_vals) == len(expected) and mismatches == 0),
    }
