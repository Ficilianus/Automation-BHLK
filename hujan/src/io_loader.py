"""
Modul I/O Loader: Membaca file CSV/XLSX/XLS, deteksi format (Wide/Long/Folder),
konversi kode sentinel ke NaN, dan standardisasi tanggal.
"""

import calendar
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple, Union, Optional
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


def _klasifikasikan_nilai_mentah(val: Any) -> Tuple[Optional[float], bool]:
    """
    Memisahkan nilai mentah menjadi (angka_valid_atau_None, apakah_sentinel).
    Sel kosong ('', None, NaN) -> (None, False).
    Kode sentinel (-999, -99, 8888, 9999, '-', 'x', 'null', teks tak valid) -> (None, True).
    """
    if val is None or (isinstance(val, float) and np.isnan(val)):
        return None, False
    if isinstance(val, (int, float, np.integer, np.floating)):
        f = float(val)
        if f in (-999.0, -99.0, 8888.0, 9999.0):
            return None, True
        return f, False
    s = str(val).strip()
    if s == "":
        return None, False
    if s in SENTINEL_VALUES:
        return None, True
    s_clean = s.replace(",", ".")
    try:
        f = float(s_clean)
        if f in (-999.0, -99.0, 8888.0, 9999.0):
            return None, True
        return f, False
    except ValueError:
        return None, True


def _cari_file_pos_di_folder(folder: Optional[Path], pos_nama: str) -> Optional[Path]:
    if folder is None or not folder.exists() or not folder.is_dir():
        return None
    # Jika format "NamaPos (DAS)", ekstrak NamaPos dan DAS
    das_hint = None
    pos_clean = pos_nama.strip()
    m_das = re.match(r"^(.*?)\s*\(([^()]+)\)\s*$", pos_clean)
    if m_das:
        pos_clean = m_das.group(1).strip()
        das_hint = m_das.group(2).strip()

    search_dirs: List[Path] = []
    if das_hint and das_hint != "tanpa DAS" and (folder / das_hint).is_dir():
        search_dirs.append(folder / das_hint)
    search_dirs.append(folder)

    target_norm = re.sub(r"[^a-z0-9]", "", pos_clean.lower())
    for sdir in search_dirs:
        candidates = list(sorted(sdir.glob("*.*")))
        if sdir == folder:
            candidates.extend(sorted(sdir.rglob("*.*")))
        for f in candidates:
            if not f.is_file() or f.suffix.lower() not in (".xlsx", ".xls", ".csv") or f.name.startswith("~$"):
                continue
            nama_f = ekstrak_nama_pos_dari_filename(f)
            if nama_f.lower() == pos_clean.lower():
                return f
            if re.sub(r"[^a-z0-9]", "", nama_f.lower()) == target_norm:
                return f
    return None


def _ekstrak_baris_mentah_dari_excel_matriks(file_path: Path, tahun_list: List[int]) -> Optional[List[Tuple[date, Any]]]:
    """
    Membaca workbook format matriks tahunan (sheet '14'/'2014', tanggal 1-31 x bulan)
    tanpa konversi sentinel, dan mengabaikan tanggal yang tidak ada di kalender (A9.a).
    Mengembalikan None jika file bukan format matriks tahunan.
    """
    import openpyxl

    bulan_map = {
        "jan": 1, "januari": 1, "january": 1,
        "feb": 2, "februari": 2, "february": 2,
        "mar": 3, "maret": 3, "march": 3,
        "apr": 4, "april": 4,
        "mei": 5, "may": 5,
        "jun": 6, "juni": 6, "june": 6,
        "jul": 7, "juli": 7, "july": 7,
        "ags": 8, "agu": 8, "agustus": 8, "aug": 8, "august": 8,
        "sep": 9, "sept": 9, "september": 9,
        "okt": 10, "oktober": 10, "oct": 10, "october": 10,
        "nov": 11, "november": 11,
        "des": 12, "desember": 12, "dec": 12, "december": 12,
    }
    wb = openpyxl.load_workbook(file_path, data_only=True, read_only=True)
    try:
        sheet_names = {s.strip(): s for s in wb.sheetnames}
        matched_any = False
        records: List[Tuple[date, Any]] = []
        for thn in tahun_list:
            cand = [str(thn), str(thn)[-2:]]
            sname = next((sheet_names[c] for c in cand if c in sheet_names), None)
            if sname is None:
                continue
            ws = wb[sname]
            rows = list(ws.iter_rows(values_only=True))
            if not rows:
                continue
            r_t, c_t = None, None
            for r_idx, row in enumerate(rows[:25]):
                for c_idx, cell_v in enumerate(row):
                    if cell_v is not None and "tanggal" in str(cell_v).strip().lower():
                        r_t, c_t = r_idx, c_idx
                        break
                if r_t is not None:
                    break
            if r_t is None or c_t is None:
                continue
            matched_any = True
            col_bulan: Dict[int, int] = {}
            for offset in (0, 1):
                r_chk = r_t + offset
                if r_chk < len(rows):
                    for c_idx, val in enumerate(rows[r_chk]):
                        if val is not None:
                            m = bulan_map.get(str(val).strip().lower())
                            if m is not None and m not in col_bulan:
                                col_bulan[m] = c_idx
            row_hari: Dict[int, int] = {}
            for r_idx in range(r_t + 1, len(rows)):
                val = rows[r_idx][c_t] if c_t < len(rows[r_idx]) else None
                try:
                    d = int(float(val))
                    if 1 <= d <= 31 and d not in row_hari:
                        row_hari[d] = r_idx
                except (ValueError, TypeError):
                    continue
            for m in range(1, 13):
                n_days = calendar.monthrange(thn, m)[1]
                for d in range(1, n_days + 1):
                    val = None
                    if m in col_bulan and d in row_hari:
                        b_idx = row_hari[d]
                        k_idx = col_bulan[m]
                        if k_idx < len(rows[b_idx]):
                            val = rows[b_idx][k_idx]
                    records.append((date(thn, m, d), val))
        return records if matched_any else None
    finally:
        wb.close()


def _ekstrak_baris_mentah_dari_tabular(file_path: Path, pos_nama: str) -> List[Tuple[date, Any]]:
    """Membaca file tabular (CSV/XLSX) apa adanya sebelum pembersihan sentinel & deduplikasi."""
    df_raw = pd.read_csv(file_path) if file_path.suffix.lower() == ".csv" else pd.read_excel(file_path)
    cols_lower = {str(c).strip().lower(): c for c in df_raw.columns}
    kolom_tgl = next((v for k, v in cols_lower.items() if "tanggal" in k or "date" in k or "waktu" in k), None)
    kolom_ch = next((v for k, v in cols_lower.items() if "hujan" in k or "precip" in k or "rr" in k or "ch" in k), None)
    if kolom_tgl is None and len(df_raw.columns) >= 2:
        cols = [c for c in df_raw.columns if str(c).strip().lower() not in ("no", "id", "index")]
        if len(cols) >= 2:
            kolom_tgl, kolom_ch = cols[0], cols[1]
    if kolom_ch is None:
        # Cek wide format dimana nama kolom adalah pos_nama
        for c in df_raw.columns:
            if str(c).strip().lower() == pos_nama.lower():
                kolom_ch = c
                break
    if kolom_tgl is None or kolom_ch is None:
        return []
    tgl_parsed = parse_tanggal_aman(df_raw[kolom_tgl])
    out: List[Tuple[date, Any]] = []
    for tgl, val in zip(tgl_parsed, df_raw[kolom_ch]):
        if pd.notna(tgl):
            out.append((tgl.date(), val))
    return out


def muat_data_mentah_pos(
    pos_nama: str,
    raw_dir: Optional[Path],
    data_dir: Path,
    start_date: str,
    end_date: str,
) -> Dict[str, Any]:
    """
    Memuat data mentah (Versi A sebelum pipeline) untuk satu pos dalam periode [start_date, end_date].
    Prioritas sumber: dataset_hujan (raw_dir) jika ada file cocok, lalu data_dir (gabungan).
    Mengembalikan matriks kelengkapan (%), total (mm), jumlah sentinel, dan metadata sumber.
    """
    dt_start = pd.to_datetime(start_date).date()
    dt_end = pd.to_datetime(end_date).date()
    tahun_list = list(range(dt_start.year, dt_end.year + 1))

    sumber_file: Optional[Path] = None
    sumber_jenis = "gabungan"
    if raw_dir is not None:
        sumber_file = _cari_file_pos_di_folder(raw_dir, pos_nama)
        if sumber_file is not None:
            sumber_jenis = "dataset_hujan"
    if sumber_file is None:
        if data_dir.is_file():
            sumber_file = data_dir
            sumber_jenis = "file_tunggal"
        else:
            sumber_file = _cari_file_pos_di_folder(data_dir, pos_nama)
            sumber_jenis = "gabungan"

    records: List[Tuple[date, Any]] = []
    tgl_modif = "-"
    if sumber_file is not None and sumber_file.exists():
        tgl_modif = datetime.fromtimestamp(sumber_file.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
        if sumber_file.suffix.lower() in (".xlsx", ".xls"):
            mat_recs = _ekstrak_baris_mentah_dari_excel_matriks(sumber_file, tahun_list)
            if mat_recs is not None:
                records = mat_recs
            else:
                records = _ekstrak_baris_mentah_dari_tabular(sumber_file, pos_nama)
        else:
            records = _ekstrak_baris_mentah_dari_tabular(sumber_file, pos_nama)

    # Filter sesuai periode yang dipilih user (A9.b)
    filtered = [(d, v) for d, v in records if dt_start <= d <= dt_end]

    # Hitung agregasi per (tahun, bulan) sesuai A8.a, A8.b, A8.c
    seen_dates = set()
    duplikat_tanggal_count = 0
    cell_stats: Dict[Tuple[int, int], Dict[str, Any]] = {}
    for thn in tahun_list:
        for bln in range(1, 13):
            cell_stats[(thn, bln)] = {
                "valid_dates": set(),
                "total_mm": 0.0,
                "n_valid_rows": 0,
                "n_sentinel": 0,
            }

    for d, raw_v in filtered:
        if d in seen_dates:
            duplikat_tanggal_count += 1
        else:
            seen_dates.add(d)
        key = (d.year, d.month)
        val_num, is_sen = _klasifikasikan_nilai_mentah(raw_v)
        if is_sen:
            cell_stats[key]["n_sentinel"] += 1
        elif val_num is not None:
            cell_stats[key]["valid_dates"].add(d)
            cell_stats[key]["total_mm"] += float(val_num)
            cell_stats[key]["n_valid_rows"] += 1

    nama_bln = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]
    mat_kel = pd.DataFrame(index=tahun_list, columns=nama_bln, dtype=float)
    mat_tot = pd.DataFrame(index=tahun_list, columns=nama_bln, dtype=float)
    mat_sen = pd.DataFrame(index=tahun_list, columns=nama_bln, dtype=int)
    total_sentinel = 0

    for thn in tahun_list:
        for bln in range(1, 13):
            col_name = nama_bln[bln - 1]
            st = cell_stats[(thn, bln)]
            n_kal = calendar.monthrange(thn, bln)[1]
            n_unik = len(st["valid_dates"])
            mat_kel.loc[thn, col_name] = round((n_unik / n_kal) * 100.0, 1)
            mat_tot.loc[thn, col_name] = round(st["total_mm"], 1) if st["n_valid_rows"] > 0 else np.nan
            mat_sen.loc[thn, col_name] = int(st["n_sentinel"])
            total_sentinel += int(st["n_sentinel"])

    mat_kel.index.name = "Tahun"
    mat_tot.index.name = "Tahun"
    mat_sen.index.name = "Tahun"

    return {
        "pos": pos_nama,
        "matriks_kelengkapan": mat_kel,
        "matriks_total": mat_tot,
        "matriks_sentinel": mat_sen,
        "total_sentinel": total_sentinel,
        "duplikat_tanggal_count": duplikat_tanggal_count,
        "sumber_jenis": sumber_jenis,
        "sumber_file": sumber_file.name if sumber_file else "-",
        "tgl_modifikasi": tgl_modif,
    }
