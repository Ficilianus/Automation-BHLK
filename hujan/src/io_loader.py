"""
Modul I/O Loader: Membaca file CSV/XLSX/XLS, deteksi format (Wide/Long/Folder),
konversi kode sentinel ke NaN, dan standardisasi tanggal.
"""

import re
from pathlib import Path
from typing import Dict, List, Tuple, Union, Optional
import numpy as np
import pandas as pd

# Sentinel umum dalam data hidrometeorologi
SENTINEL_VALUES = {
    "-999", "-999.0", "-99", "-99.0", "8888", "9999",
    "-", "x", "X", "null", "none", "nan", "NULL", "NONE", "NaN", ""
}


def bersihkan_nilai_curah_hujan(val) -> Tuple[Optional[float], bool]:
    """
    Membersihkan nilai mentah curah hujan.
    Mengembalikan (nilai_float_atau_nan, apakah_sentinel).
    """
    if pd.isna(val) or val is None:
        return np.nan, False

    if isinstance(val, (int, float)):
        # Cek sentinel numerik
        if val in [-999, -99, 8888, 9999]:
            return np.nan, True
        return float(val), False

    s = str(val).strip()
    if s in SENTINEL_VALUES:
        return np.nan, True

    # Penanganan koma desimal
    s_clean = s.replace(",", ".")
    try:
        f = float(s_clean)
        if f in [-999.0, -99.0, 8888.0, 9999.0]:
            return np.nan, True
        return f, False
    except ValueError:
        return np.nan, True


def parse_tanggal_aman(series: pd.Series) -> pd.Series:
    """
    Mem-parse tanggal dari berbagai format (YYYY-MM-DD, DD/MM/YYYY, dsb).
    """
    # Coba format ISO dulu, jika gagal coba format Indonesia/dayfirst
    parsed = pd.to_datetime(series, errors="coerce", format="%Y-%m-%d")
    if parsed.isna().sum() > 0:
        fallback = pd.to_datetime(series, errors="coerce", dayfirst=True)
        # Ambil hasil fallback untuk baris yang sebelumnya gagal
        parsed = parsed.fillna(fallback)
    return parsed


def ekstrak_nama_pos_dari_filename(filepath: Path) -> str:
    """
    Mengekstrak nama pos yang rapi dari nama file,
    misal: 'post Danasari.xlsx' -> 'Danasari', 'Janggala_curah_hujan.xlsx' -> 'Janggala'
    """
    name = filepath.stem
    name = re.sub(r"^post\s*", "", name, flags=re.IGNORECASE)
    name = re.sub(r"_curah_hujan$", "", name, flags=re.IGNORECASE)
    name = name.replace("_", " ").strip()
    return name.title() if name else filepath.stem


def muat_data_dari_folder(folder_path: Path) -> Tuple[pd.DataFrame, Dict[str, int]]:
    """
    Membaca semua file Excel/CSV di dalam folder (satu file per pos hujan).
    Menggabungkannya menjadi DataFrame format Wide: index=tanggal, columns=pos.
    """
    files = sorted([
        f for f in folder_path.glob("*.*")
        if f.suffix.lower() in [".xlsx", ".xls", ".csv"] and not f.name.startswith("~$")
    ])

    if not files:
        raise FileNotFoundError(f"Tidak ada file data (.xlsx, .xls, .csv) di folder: {folder_path}")

    pos_series = {}
    sentinel_counts = {}

    for f in files:
        nama_pos = ekstrak_nama_pos_dari_filename(f)
        try:
            if f.suffix.lower() == ".csv":
                df = pd.read_csv(f)
            else:
                df = pd.read_excel(f)
        except Exception as e:
            print(f"[WARNING] Gagal membaca file {f.name}: {e}")
            continue

        # Cari kolom tanggal dan curah hujan
        kolom_tanggal = None
        kolom_ch = None

        for col in df.columns:
            c_low = str(col).strip().lower()
            if "tanggal" in c_low or "date" in c_low or "waktu" in c_low:
                kolom_tanggal = col
            elif "hujan" in c_low or "precip" in c_low or "rr" in c_low or "ch" in c_low:
                kolom_ch = col

        if kolom_tanggal is None or kolom_ch is None:
            # Jika hanya ada 2 kolom selain nomor, tebak posisi
            cols = [c for c in df.columns if str(c).strip().lower() not in ["no", "id", "index"]]
            if len(cols) >= 2:
                kolom_tanggal, kolom_ch = cols[0], cols[1]
            else:
                print(f"[WARNING] Kolom tanggal/hujan tidak terdeteksi pada {f.name}, dilewati.")
                continue

        # Bersihkan tanggal
        tgl_parsed = parse_tanggal_aman(df[kolom_tanggal])
        valid_idx = tgl_parsed.notna()

        # Bersihkan nilai hujan
        nilai_clean = []
        n_sentinel = 0
        for v in df.loc[valid_idx, kolom_ch]:
            c_val, is_sen = bersihkan_nilai_curah_hujan(v)
            nilai_clean.append(c_val)
            if is_sen:
                n_sentinel += 1

        sentinel_counts[nama_pos] = n_sentinel
        s_pos = pd.Series(nilai_clean, index=tgl_parsed[valid_idx], name=nama_pos)
        # Hapus duplikat tanggal jika ada di file individu (keep first)
        s_pos = s_pos[~s_pos.index.duplicated(keep="first")]
        pos_series[nama_pos] = s_pos

    if not pos_series:
        raise ValueError(f"Tidak ada data valid yang dapat dibaca dari folder: {folder_path}")

    df_combined = pd.DataFrame(pos_series)
    df_combined.index.name = "tanggal"
    df_combined = df_combined.sort_index()

    return df_combined, sentinel_counts


def muat_data_dari_file_tunggal(file_path: Path) -> Tuple[pd.DataFrame, Dict[str, int]]:
    """
    Membaca data dari satu file tunggal (format Wide atau Long).
    """
    if file_path.suffix.lower() == ".csv":
        df = pd.read_csv(file_path)
    else:
        df = pd.read_excel(file_path)

    cols_lower = {str(c).strip().lower(): c for c in df.columns}

    # Cari kolom tanggal
    kolom_tanggal = None
    for k, v in cols_lower.items():
        if "tanggal" in k or "date" in k or "waktu" in k:
            kolom_tanggal = v
            break

    if kolom_tanggal is None:
        raise ValueError("Kolom 'tanggal' tidak ditemukan pada file.")

    tgl_parsed = parse_tanggal_aman(df[kolom_tanggal])
    df["_tanggal_clean"] = tgl_parsed
    df = df[df["_tanggal_clean"].notna()].copy()

    # Cek apakah format Long (ada kolom pos & curah hujan)
    kolom_pos = None
    kolom_ch = None
    for k, v in cols_lower.items():
        if k in ["pos", "stasiun", "nama_pos", "station"]:
            kolom_pos = v
        elif "hujan" in k or "precip" in k or "curah" in k or "rr" in k:
            kolom_ch = v

    sentinel_counts = {}

    if kolom_pos is not None and kolom_ch is not None:
        # Format Long -> Pivot ke Wide
        pivoted_data = {}
        for pos_name, grp in df.groupby(kolom_pos):
            clean_vals = []
            n_sen = 0
            for v in grp[kolom_ch]:
                c_val, is_sen = bersihkan_nilai_curah_hujan(v)
                clean_vals.append(c_val)
                if is_sen:
                    n_sen += 1
            sentinel_counts[str(pos_name)] = n_sen
            s = pd.Series(clean_vals, index=grp["_tanggal_clean"], name=str(pos_name))
            s = s[~s.index.duplicated(keep="first")]
            pivoted_data[str(pos_name)] = s

        df_wide = pd.DataFrame(pivoted_data)
        df_wide.index.name = "tanggal"
        return df_wide.sort_index(), sentinel_counts

    else:
        # Format Wide: kolom lain dianggap nama pos
        pos_cols = [c for c in df.columns if c not in [kolom_tanggal, "_tanggal_clean", "no", "id", "index", "No"]]
        df_wide = pd.DataFrame(index=df["_tanggal_clean"].drop_duplicates().sort_values())
        df_wide.index.name = "tanggal"

        for col in pos_cols:
            clean_vals = []
            n_sen = 0
            for v in df[col]:
                c_val, is_sen = bersihkan_nilai_curah_hujan(v)
                clean_vals.append(c_val)
                if is_sen:
                    n_sen += 1
            sentinel_counts[str(col)] = n_sen
            s = pd.Series(clean_vals, index=df["_tanggal_clean"], name=str(col))
            s = s[~s.index.duplicated(keep="first")]
            df_wide[str(col)] = s

        return df_wide.sort_index(), sentinel_counts


def muat_data(path_input: Union[str, Path]) -> Tuple[pd.DataFrame, Dict[str, int]]:
    """
    Fungsi utama I/O Loader: otomatis mengenali apakah input adalah folder atau file.
    """
    p = Path(path_input)
    if not p.exists():
        raise FileNotFoundError(f"Path input tidak ditemukan: {p}")

    if p.is_dir():
        return muat_data_dari_folder(p)
    else:
        return muat_data_dari_file_tunggal(p)
