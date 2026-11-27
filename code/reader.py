"""
Modul pembaca data dan pencari template untuk otomasi analisis kekeringan SPI/SSI.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import datetime, date
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np
import openpyxl
import pandas as pd


@dataclass
class DailyDataset:
    """Representasi dataset debit harian hasil pembacaan."""

    source_path: Path
    sheet_name: str
    header_rows: List[List[Optional[str]]]  # 5 baris header (A..last_col)
    das_codes: List[str]                    # Kode DAS (baris 5 kolom B dst.)
    dates: List[datetime]                   # Daftar tanggal harian (kolom A baris 6 dst.)
    values: np.ndarray                      # Shape (n_days, n_das), float64
    missing_days_count: int                 # Jumlah hari yang hilang pada rentang tanggal
    incomplete_months: List[Tuple[int, int, int, int]]  # (year, month, actual_days, calendar_days)
    complete_months: List[Tuple[int, int]]  # (year, month) berurutan


def find_template_file(project_root: Path) -> Path:
    """
    Mencari file template .xlsx secara otomatis di folder 'templete/' lalu 'template/'.
    Tidak melakukan hardcode nama file.
    """
    for folder_name in ("templete", "template"):
        folder = project_root / folder_name
        if folder.exists() and folder.is_dir():
            matches = sorted(folder.rglob("*.xlsx"))
            matches = [m for m in matches if not m.name.startswith("~$")]
            if matches:
                return matches[0]
    raise FileNotFoundError(
        "File template .xlsx tidak ditemukan di folder 'templete/' maupun 'template/'."
    )


def list_dataset_files(dataset_dir: Path) -> List[Path]:
    """Mengembalikan daftar file .xlsx dan .csv di folder dataset/ secara terurut."""
    if not dataset_dir.exists():
        return []
    files = [
        p for p in sorted(dataset_dir.iterdir())
        if p.is_file() and p.suffix.lower() in (".xlsx", ".csv") and not p.name.startswith("~$")
    ]
    return files


def _parse_excel_dates(raw_dates: List[object]) -> List[datetime]:
    """Mengonversi kolom tanggal mentah menjadi list datetime."""
    parsed: List[datetime] = []
    for val in raw_dates:
        if isinstance(val, datetime):
            parsed.append(val)
        elif isinstance(val, date):
            parsed.append(datetime(val.year, val.month, val.day))
        elif isinstance(val, str):
            parsed.append(pd.to_datetime(val).to_pydatetime())
        else:
            parsed.append(pd.to_datetime(val).to_pydatetime())
    return parsed


def _analyze_dates(
    dates: List[datetime],
) -> Tuple[int, List[Tuple[int, int, int, int]], List[Tuple[int, int]]]:
    """
    Mendeteksi hari hilang dan bulan tidak lengkap.
    Bulan dianggap lengkap jika jumlah hari data unik >= jumlah hari kalender bulan itu.
    """
    unique_dates = sorted({d.date() for d in dates})
    if not unique_dates:
        return 0, [], []

    # Hitung hari hilang antara tanggal awal dan akhir
    total_span_days = (unique_dates[-1] - unique_dates[0]).days + 1
    missing_days_count = max(0, total_span_days - len(unique_dates))

    # Hitung jumlah hari unik per (tahun, bulan)
    counts_per_ym: dict[Tuple[int, int], int] = {}
    for d in unique_dates:
        ym = (d.year, d.month)
        counts_per_ym[ym] = counts_per_ym.get(ym, 0) + 1

    # Urutkan semua bulan dari bulan pertama sampai terakhir
    sorted_yms = sorted(counts_per_ym.keys())
    incomplete_months: List[Tuple[int, int, int, int]] = []
    complete_months: List[Tuple[int, int]] = []

    for yr, mo in sorted_yms:
        cal_days = calendar.monthrange(yr, mo)[1]
        actual_days = counts_per_ym[(yr, mo)]
        if actual_days < cal_days:
            incomplete_months.append((yr, mo, actual_days, cal_days))
        else:
            complete_months.append((yr, mo))

    return missing_days_count, incomplete_months, complete_months


def read_dataset(
    file_path: Path,
    selected_das: Optional[List[str]] = None,
) -> DailyDataset:
    """
    Membaca dataset harian (.xlsx atau .csv) dengan format 5 baris header (seperti template)
    atau format tabel sederhana (1 baris header).
    """
    if not file_path.exists():
        raise FileNotFoundError(f"File dataset tidak ditemukan: {file_path}")

    suffix = file_path.suffix.lower()
    if suffix == ".xlsx":
        return _read_xlsx_dataset(file_path, selected_das)
    if suffix == ".csv":
        return _read_csv_dataset(file_path, selected_das)
    raise ValueError(f"Format file tidak didukung: {suffix}. Gunakan .xlsx atau .csv.")


def _read_xlsx_dataset(
    file_path: Path,
    selected_das: Optional[List[str]] = None,
) -> DailyDataset:
    """Membaca dataset dari file .xlsx menggunakan mode read_only agar hemat memori."""
    wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
    try:
        sheet_name = "jawa" if "jawa" in wb.sheetnames else wb.sheetnames[0]
        ws = wb[sheet_name]
        rows_iter = ws.iter_rows(values_only=True)

        raw_top5 = []
        for _ in range(5):
            try:
                raw_top5.append(list(next(rows_iter)))
            except StopIteration:
                break

        if len(raw_top5) < 5:
            raise ValueError(
                f"Sheet '{sheet_name}' memiliki kurang dari 5 baris header."
            )

        # Tentukan jumlah kolom DAS berdasarkan baris 5 (kode DAS tidak kosong)
        row5 = raw_top5[4]
        valid_col_indices = [
            idx for idx in range(1, len(row5))
            if row5[idx] is not None and str(row5[idx]).strip() != ""
        ]
        if not valid_col_indices:
            raise ValueError(
                f"Tidak ditemukan kode DAS pada baris 5 sheet '{sheet_name}'."
            )

        # Filter jika user menentukan --das
        if selected_das:
            wanted = {s.strip() for s in selected_das if s.strip()}
            filtered = []
            for idx in valid_col_indices:
                code = str(row5[idx]).strip()
                short_code = code.split("_")[-1] if "_" in code else code
                if code in wanted or short_code in wanted:
                    filtered.append(idx)
            if not filtered:
                raise ValueError(
                    f"Tidak ada kode DAS yang cocok dengan filter: {selected_das}"
                )
            valid_col_indices = filtered

        header_rows: List[List[Optional[str]]] = []
        for r_idx in range(5):
            r = raw_top5[r_idx]
            row_vals: List[Optional[str]] = [
                str(r[0]) if r[0] is not None else None
            ]
            for c_idx in valid_col_indices:
                val = r[c_idx] if c_idx < len(r) else None
                row_vals.append(str(val) if val is not None else None)
            header_rows.append(row_vals)

        das_codes = [
            str(raw_top5[4][c_idx]).strip() for c_idx in valid_col_indices
        ]

        raw_dates: List[object] = []
        data_rows: List[List[float]] = []
        max_col_needed = max(valid_col_indices)

        for row in rows_iter:
            if not row or row[0] is None:
                continue
            raw_dates.append(row[0])
            vals = []
            for c_idx in valid_col_indices:
                v = row[c_idx] if c_idx <= max_col_needed and c_idx < len(row) else None
                vals.append(float(v) if v is not None else np.nan)
            data_rows.append(vals)
    finally:
        wb.close()

    if not raw_dates:
        raise ValueError(f"Tidak ada data harian pada sheet '{sheet_name}'.")

    dates = _parse_excel_dates(raw_dates)
    values = np.array(data_rows, dtype=np.float64)
    missing_days, incomplete_months, complete_months = _analyze_dates(dates)

    return DailyDataset(
        source_path=file_path,
        sheet_name=sheet_name,
        header_rows=header_rows,
        das_codes=das_codes,
        dates=dates,
        values=values,
        missing_days_count=missing_days,
        incomplete_months=incomplete_months,
        complete_months=complete_months,
    )


def _read_csv_dataset(
    file_path: Path,
    selected_das: Optional[List[str]] = None,
) -> DailyDataset:
    """Membaca dataset dari file .csv (mendukung 1 baris header atau 5 baris header)."""
    df_preview = pd.read_csv(file_path, nrows=6, header=None)
    # Cek apakah baris 0-4 adalah header bertingkat (baris 5 punya tanggal di kolom 0)
    has_5_headers = False
    if len(df_preview) >= 6:
        try:
            pd.to_datetime(df_preview.iloc[5, 0])
            has_5_headers = True
        except Exception:
            has_5_headers = False

    if has_5_headers:
        df_raw = pd.read_csv(file_path, header=None, low_memory=False)
        row5 = df_raw.iloc[4].tolist()
        valid_col_indices = [
            idx for idx in range(1, len(row5))
            if pd.notna(row5[idx]) and str(row5[idx]).strip() != ""
        ]
        if selected_das:
            wanted = {s.strip() for s in selected_das if s.strip()}
            valid_col_indices = [
                idx for idx in valid_col_indices
                if str(row5[idx]).strip() in wanted
                or str(row5[idx]).strip().split("_")[-1] in wanted
            ]
        header_rows = []
        for r_idx in range(5):
            r = df_raw.iloc[r_idx]
            row_vals = [str(r.iloc[0]) if pd.notna(r.iloc[0]) else None]
            for c_idx in valid_col_indices:
                row_vals.append(str(r.iloc[c_idx]) if pd.notna(r.iloc[c_idx]) else None)
            header_rows.append(row_vals)
        das_codes = [str(row5[c]).strip() for c in valid_col_indices]
        data_df = df_raw.iloc[5:].dropna(subset=[0])
        dates = _parse_excel_dates(data_df.iloc[:, 0].tolist())
        values = data_df.iloc[:, valid_col_indices].astype(np.float64).to_numpy()
    else:
        df = pd.read_csv(file_path)
        if df.shape[1] < 2:
            raise ValueError("File CSV harus memiliki minimal 1 kolom tanggal dan 1 kolom DAS.")
        all_cols = list(df.columns[1:])
        if selected_das:
            wanted = {s.strip() for s in selected_das if s.strip()}
            all_cols = [
                c for c in all_cols
                if str(c).strip() in wanted or str(c).strip().split("_")[-1] in wanted
            ]
        if not all_cols:
            raise ValueError(f"Tidak ada kolom DAS yang cocok dengan filter: {selected_das}")
        das_codes = [str(c).strip() for c in all_cols]
        header_rows = [
            ["GMT+7"] + ["Q.sim"] * len(das_codes),
            [None] + ["(m3/s)"] * len(das_codes),
            [None] + ["OutletSB"] * len(das_codes),
            [None] + [f"Outlet_{c}" for c in das_codes],
            [None] + das_codes,
        ]
        df = df.dropna(subset=[df.columns[0]])
        dates = _parse_excel_dates(df.iloc[:, 0].tolist())
        values = df[all_cols].astype(np.float64).to_numpy()

    missing_days, incomplete_months, complete_months = _analyze_dates(dates)
    return DailyDataset(
        source_path=file_path,
        sheet_name="jawa",
        header_rows=header_rows,
        das_codes=das_codes,
        dates=dates,
        values=values,
        missing_days_count=missing_days,
        incomplete_months=incomplete_months,
        complete_months=complete_months,
    )
