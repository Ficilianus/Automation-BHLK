"""
Modul Data Prep: Menggabungkan dataset mentah (gabungData) dan
memeriksa kelengkapan serta data kosong (cekDataKosong).
"""

import os
import re
import calendar
import warnings
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import pandas as pd
import openpyxl

warnings.filterwarnings("ignore", category=UserWarning, module="openpyxl")

# Nama bulan untuk normalisasi
BULAN = {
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
    "des": 12, "desember": 12, "dec": 12, "december": 12
}

NAMA_BULAN_ID = {
    1: "Januari", 2: "Februari", 3: "Maret", 4: "April",
    5: "Mei", 6: "Juni", 7: "Juli", 8: "Agustus",
    9: "September", 10: "Oktober", 11: "November", 12: "Desember"
}


def parse_pilihan_nomor(input_str: str, max_pilihan: int) -> List[int]:
    """Mem-parse nomor input: '1,3,5' atau '1-4' atau 'semua'."""
    s = input_str.strip().lower()
    if s in ["", "semua", "all", "a"]:
        return list(range(1, max_pilihan + 1))
    terpilih = set()
    parts = re.split(r"[,\s]+", s)
    for p in parts:
        if not p:
            continue
        if "-" in p:
            sub = p.split("-")
            if len(sub) == 2 and sub[0].isdigit() and sub[1].isdigit():
                a, b = int(sub[0]), int(sub[1])
                for num in range(min(a, b), max(a, b) + 1):
                    if 1 <= num <= max_pilihan:
                        terpilih.add(num)
        elif p.isdigit():
            num = int(p)
            if 1 <= num <= max_pilihan:
                terpilih.add(num)
    return sorted(list(terpilih))


def konversi_curah_hujan(val) -> Optional[float]:
    """Konversi nilai curah hujan: '-' atau null -> None, 0 -> 0.0, desimal -> float."""
    if val is None:
        return None
    if isinstance(val, str):
        s = val.strip()
        if s in ["", "-", "null", "none", "nan", "NULL", "NONE", "NaN"]:
            return None
        s = s.replace(",", ".")
        try:
            val = float(s)
        except ValueError:
            return None
    try:
        val_f = float(val)
        return round(val_f, 2)
    except (ValueError, TypeError):
        return None


def cari_sheet_tahun(workbook, tahun: int):
    """Mencari sheet berdasarkan nama '14' atau '2014'."""
    target_names = [str(tahun)[-2:], str(tahun)]
    for sheetname in workbook.sheetnames:
        if sheetname.strip() in target_names:
            return workbook[sheetname]
    return None


def ekstrak_data_tahunan_dari_sheet(ws, tahun: int) -> Optional[List[Dict]]:
    """Mengekstrak tanggal dan nilai hujan dari sheet format pos hujan."""
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return None

    r_t, c_t = None, None
    for r_idx, row in enumerate(rows[:25]):
        for c_idx, cell_v in enumerate(row):
            if cell_v is not None and "tanggal" in str(cell_v).strip().lower():
                r_t, c_t = r_idx, c_idx
                break
        if r_t is not None:
            break

    if r_t is None:
        return None

    # Deteksi kolom bulan
    col_bulan = {}
    for offset in [0, 1]:
        r_chk = r_t + offset
        if r_chk < len(rows):
            for c_idx, val in enumerate(rows[r_chk]):
                if val is not None:
                    m = BULAN.get(str(val).strip().lower())
                    if m is not None and m not in col_bulan:
                        col_bulan[m] = c_idx

    # Pemetaan baris hari
    row_hari = {}
    for r_idx in range(r_t + 1, len(rows)):
        val = rows[r_idx][c_t]
        try:
            d = int(float(val))
            if 1 <= d <= 31 and d not in row_hari:
                row_hari[d] = r_idx
        except (ValueError, TypeError):
            continue

    hasil = []
    for m in range(1, 13):
        n_days = calendar.monthrange(tahun, m)[1]
        for d in range(1, n_days + 1):
            tgl = date(tahun, m, d)
            ch = None
            if m in col_bulan and d in row_hari:
                b_idx = row_hari[d]
                k_idx = col_bulan[m]
                if k_idx < len(rows[b_idx]):
                    ch = konversi_curah_hujan(rows[b_idx][k_idx])
            hasil.append({"tanggal": tgl, "curah hujan (mm)": ch})

    return hasil


def gabung_file_dataset_mentah(
    file_path: Path,
    tahun_awal: int,
    tahun_akhir: int,
    output_dir: Path
) -> Path:
    """Membaca 1 file Excel mentah dan menyimpannya sebagai file 1-sheet terstandarisasi."""
    wb = openpyxl.load_workbook(file_path, data_only=True)
    all_data = []

    for thn in range(tahun_awal, tahun_akhir + 1):
        ws = cari_sheet_tahun(wb, thn)
        if ws is None:
            data_thn = None
        else:
            data_thn = ekstrak_data_tahunan_dari_sheet(ws, thn)

        if data_thn is None:
            data_thn = []
            for m in range(1, 13):
                n_days = calendar.monthrange(thn, m)[1]
                for d in range(1, n_days + 1):
                    data_thn.append({"tanggal": date(thn, m, d), "curah hujan (mm)": None})

        all_data.extend(data_thn)

    wb.close()

    df = pd.DataFrame(all_data)
    df["tanggal"] = pd.to_datetime(df["tanggal"])
    df = df.sort_values(by="tanggal", ascending=False).reset_index(drop=True)
    df.insert(0, "no", range(1, len(df) + 1))
    df["tanggal"] = df["tanggal"].dt.strftime("%Y-%m-%d")
    df = df[["no", "tanggal", "curah hujan (mm)"]]

    output_dir.mkdir(parents=True, exist_ok=True)
    nama_pos = re.sub(r"^post\s*", "", file_path.stem, flags=re.IGNORECASE).strip()
    nama_pos = re.sub(r"[^\w]+", "_", nama_pos)
    output_file = output_dir / f"{nama_pos}_curah_hujan.xlsx"

    with pd.ExcelWriter(output_file, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Curah Hujan", index=False)
        worksheet = writer.sheets["Curah Hujan"]
        worksheet.column_dimensions["A"].width = 8
        worksheet.column_dimensions["B"].width = 15
        worksheet.column_dimensions["C"].width = 20
        worksheet.freeze_panes = "A2"

    # Simpan koordinat pos ke file pendamping <NamaPos>_koordinat.json
    try:
        from src.geo import simpan_sidecar_koordinat
        simpan_sidecar_koordinat(output_file, file_path)
    except Exception:
        pass

    return output_file


def cek_kelengkapan_file_tunggal(file_path: Path) -> List[Dict]:
    """Menganalisis kelengkapan data per tahun dari 1 file curah hujan terstandarisasi."""
    nama_pos = file_path.stem.replace("_curah_hujan", "").replace("_", " ")
    df = pd.read_excel(file_path)

    if "tanggal" not in df.columns or "curah hujan (mm)" not in df.columns:
        return []

    df["tanggal_dt"] = pd.to_datetime(df["tanggal"])
    df["tahun"] = df["tanggal_dt"].dt.year
    df["bulan"] = df["tanggal_dt"].dt.month

    rekap = []
    for tahun, group in df.groupby("tahun"):
        tahun_i = int(tahun)
        total_hari = int(len(group))
        jml_null = int(group["curah hujan (mm)"].isna().sum())
        jml_terisi = int(total_hari - jml_null)
        persen_null = float((jml_null / total_hari) * 100) if total_hari > 0 else 0.0

        if jml_null == total_hari:
            status = "Kosong Total"
            rincian = "100% data kosong"
        elif jml_null == 0:
            status = "Lengkap"
            rincian = "Semua hari terisi"
        else:
            status = f"Sebagian ({jml_null} null)"
            null_months = group[group["curah hujan (mm)"].isna()]["bulan"].value_counts().sort_index()
            rincian = ", ".join([f"{NAMA_BULAN_ID[int(b)]} ({int(c)} hari)" for b, c in null_months.items()])

        rekap.append({
            "Pos Hujan": nama_pos,
            "Tahun": tahun_i,
            "Total Hari": total_hari,
            "Terisi": jml_terisi,
            "Null": jml_null,
            "Persen Null": f"{persen_null:.1f}%",
            "Status": status,
            "Rincian": rincian
        })

    return rekap


def tampilkan_rekap_kelengkapan(rekap_list: List[Dict]):
    """Mencetak tabel dan matriks kelengkapan data ke terminal."""
    if not rekap_list:
        print("[INFO] Tidak ada data kelengkapan untuk ditampilkan.")
        return

    df = pd.DataFrame(rekap_list)
    pos_unique = df["Pos Hujan"].unique()

    for pos in pos_unique:
        sub = df[df["Pos Hujan"] == pos]
        print(f"\nPos Hujan: {pos.upper()}")
        print("-" * 80)
        print(f"{'Tahun':<8} | {'Total':<8} | {'Terisi':<8} | {'Null':<8} | {'Status & Rincian Bulan Kosong'}")
        print("-" * 80)
        for _, r in sub.iterrows():
            print(f"{r['Tahun']:<8} | {r['Total Hari']:<8} | {r['Terisi']:<8} | {r['Null']:<8} | {r['Status']} -> {r['Rincian']}")

    if len(pos_unique) > 1:
        pivot = df.pivot(index="Tahun", columns="Pos Hujan", values="Status")
        print("\n" + "=" * 80)
        print("MATRIKS KELENGKAPAN STATUS (TAHUN vs POS HUJAN)")
        print("=" * 80)
        print(pivot.to_string())
        print("=" * 80)
