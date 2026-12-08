"""
Lapisan layanan murni (tanpa input/print) untuk modul Analisis Curah Hujan (Proyek B).
Mendukung folder per proses `hasil/<nama_proses>/`, koordinat & jarak antar pos, dan ekspor PPTX.
"""

from __future__ import annotations

import json
import re
import sys
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import matplotlib
matplotlib.use("Agg")

import numpy as np
import pandas as pd

from app.config import (
    DATASET_HUJAN_DIR,
    HASIL_GABUNGAN_DIR,
    HASIL_HUJAN_DIR,
    HUJAN_DIR,
    PROJECT_ROOT,
    resolve_process_output_dir,
    validate_process_name,
)
from app.jobs import JobCancelledError

if str(HUJAN_DIR) not in sys.path:
    sys.path.insert(0, str(HUJAN_DIR))

import config as hujan_config  # noqa: E402
from src.cleaning import deteksi_duplikat, susun_kalender_lengkap  # noqa: E402
from src.consistency import hitung_massa_ganda_lengkap, hitung_raps_dinamis  # noqa: E402
from src.data_prep import (  # noqa: E402
    cek_kelengkapan_file_tunggal,
    gabung_file_dataset_mentah,
)
from src.geo import (  # noqa: E402
    ekstrak_koordinat_dari_file,
    hitung_matriks_jarak,
    muat_koordinat_pos_list,
    normalisasi_nama_pos,
    plot_jarak_vs_korelasi,
    plot_matriks_jarak,
    plot_peta_posisi_pos,
)
from src.io_loader import ekstrak_nama_pos_dari_filename, muat_data, muat_data_mentah_pos  # noqa: E402
from src.plots import (  # noqa: E402
    hitung_matriks_heatmap_pipeline,
    plot_boxplot_bulanan,
    plot_deret_bulanan,
    plot_garis_pipeline_bulanan,
    plot_heatmap_dua_panel,
    plot_heatmap_hujan_bulanan_tunggal,
    plot_heatmap_selisih,
    plot_hhmt_timeseries,
    plot_klimatologi_bulanan,
    plot_kurva_massa_ganda_dan_rasio,
    plot_kurva_raps,
    plot_matriks_korelasi,
    plot_modul1_independensi,
    plot_modul1_outlier,
    plot_modul1_stabilitas,
    plot_modul1_trend,
    plot_overlay_perbandingan,
    plot_scatter_regresi,
)
from src.quality import (  # noqa: E402
    analisis_hhmb_berwarna,
    analisis_hhmt_berwarna,
    analisis_kelengkapan_tahunan,
    deteksi_bulan_dicurigai_kosong,
    deteksi_data_negatif,
    deteksi_duplikat_bulanan_antar_pos,
    deteksi_ekstrem_dan_verifikasi,
    deteksi_pola_sama,
    statistik_deskriptif_per_pos,
)
from src.report_pdf import simpan_hasil_ke_excel, susun_laporan_pdf_lengkap  # noqa: E402
from src.report_ppt import susun_presentasi_pptx  # noqa: E402
from src.scoring import (  # noqa: E402
    bangun_kesimpulan_naratif_modul1,
    buat_tabel_rekap_modul1,
    buat_tabel_rekap_pengujian_lengkap,
    hitung_skor_kualitas_modul1,
)
from src.stats_tests import (  # noqa: E402
    analisis_sensitivitas_eksklusi_tahun,
    deteksi_outlier_multi_metode_lengkap,
    evaluasi_homogenitas_lengkap_6_uji,
    jalankan_semua_uji_modul1,
    uji_independensi_lengkap,
    uji_spearman_antar_pos_lengkap,
    uji_tren_mann_kendall_dan_spearman,
)

APP_VERSION = "2.6.0"


def list_das_folders() -> List[Dict[str, Any]]:
    """Memindai subfolder DAS di dataset_hujan/ beserta fallback file langsung di root."""
    DATASET_HUJAN_DIR.mkdir(parents=True, exist_ok=True)
    HASIL_GABUNGAN_DIR.mkdir(parents=True, exist_ok=True)
    das_list: List[Dict[str, Any]] = []

    for sub in sorted(DATASET_HUJAN_DIR.iterdir()):
        if not sub.is_dir() or sub.name.startswith(".") or sub.name.startswith("__"):
            continue
        raw_files = [f for f in sub.glob("*.xlsx") if not f.name.startswith("~$")]
        gab_sub = HASIL_GABUNGAN_DIR / sub.name
        gab_files = [f for f in gab_sub.glob("*.xlsx") if not f.name.startswith("~$")] if gab_sub.exists() else []
        das_list.append({
            "name": sub.name,
            "label": sub.name,
            "pos_count": len(raw_files),
            "gabungan_count": len(gab_files),
            "is_fallback": False,
        })

    # Fallback: file .xlsx langsung di root dataset_hujan/
    root_raw = [f for f in DATASET_HUJAN_DIR.glob("*.xlsx") if not f.name.startswith("~$")]
    if root_raw:
        root_gab = [f for f in HASIL_GABUNGAN_DIR.glob("*.xlsx") if not f.name.startswith("~$")]
        das_list.append({
            "name": "(tanpa DAS)",
            "label": "(tanpa DAS)",
            "pos_count": len(root_raw),
            "gabungan_count": len(root_gab),
            "is_fallback": True,
        })

    return das_list


def _safe_das_name(das: Optional[str]) -> str:
    d = (das or "").strip()
    if not d:
        folders = list_das_folders()
        return folders[0]["name"] if folders else "(tanpa DAS)"
    if d in ("__all__", "(tanpa DAS)"):
        return d
    if "/" in d or "\\" in d or ".." in d:
        raise ValueError("Nama DAS tidak valid.")
    return d


def resolve_das_dirs(das: Optional[str]) -> Tuple[Path, Path, str]:
    """Mengembalikan (raw_dir, gabungan_dir, das_key) untuk DAS terpilih."""
    d = _safe_das_name(das)
    if d in ("__all__", "(tanpa DAS)"):
        return DATASET_HUJAN_DIR, HASIL_GABUNGAN_DIR, d
    raw_dir = DATASET_HUJAN_DIR / d
    gab_dir = HASIL_GABUNGAN_DIR / d
    return raw_dir, gab_dir, d


def _get_gabungan_files_for_das(das_key: str) -> List[Tuple[str, Path]]:
    """
    Mengembalikan daftar (das_asal, file_path) dari hasil/gabungan/.
    - Jika hasil/gabungan/<DAS>/ sudah ada isinya -> pakai itu.
    - Fallback: jika belum ada, cocokkan file di root hasil/gabungan/ dengan nama pos di dataset_hujan/<DAS>/.
    """
    if das_key == "__all__":
        out: List[Tuple[str, Path]] = []
        seen_paths: set[Path] = set()
        for sub in sorted(HASIL_GABUNGAN_DIR.iterdir()):
            if sub.is_dir() and not sub.name.startswith("."):
                for f in sorted(sub.glob("*.xlsx")):
                    if not f.name.startswith("~$"):
                        out.append((sub.name, f))
                        seen_paths.add(f.resolve())
        # Cek root gabungan hanya jika belum tercakup
        raw_sub_norms: Dict[str, str] = {}
        for d_info in list_das_folders():
            if d_info["is_fallback"]:
                continue
            rdir = DATASET_HUJAN_DIR / d_info["name"]
            for rf in rdir.glob("*.xlsx"):
                if not rf.name.startswith("~$"):
                    raw_sub_norms[normalisasi_nama_pos(rf.stem)] = d_info["name"]
        for f in sorted(HASIL_GABUNGAN_DIR.glob("*.xlsx")):
            if f.name.startswith("~$") or f.resolve() in seen_paths:
                continue
            pos_n = normalisasi_nama_pos(ekstrak_nama_pos_dari_filename(f))
            das_lbl = raw_sub_norms.get(pos_n, "(tanpa DAS)")
            out.append((das_lbl, f))
        return out

    if das_key == "(tanpa DAS)":
        return [("(tanpa DAS)", f) for f in sorted(HASIL_GABUNGAN_DIR.glob("*.xlsx")) if not f.name.startswith("~$")]

    gab_sub = HASIL_GABUNGAN_DIR / das_key
    if gab_sub.exists():
        sub_files = [f for f in sorted(gab_sub.glob("*.xlsx")) if not f.name.startswith("~$")]
        if sub_files:
            return [(das_key, f) for f in sub_files]

    # Fallback kompatibilitas: cocokkan dengan file mentah di dataset_hujan/<das_key>/
    raw_sub = DATASET_HUJAN_DIR / das_key
    if raw_sub.exists():
        raw_norms = {normalisasi_nama_pos(f.stem) for f in raw_sub.glob("*.xlsx") if not f.name.startswith("~$")}
        matched = []
        for f in sorted(HASIL_GABUNGAN_DIR.glob("*.xlsx")):
            if f.name.startswith("~$"):
                continue
            if normalisasi_nama_pos(ekstrak_nama_pos_dari_filename(f)) in raw_norms:
                matched.append((das_key, f))
        return matched
    return []


def _muat_data_gabungan_das(das_key: str) -> Tuple[pd.DataFrame, Dict[str, str]]:
    """
    Memuat DataFrame wide (index=tanggal, columns=pos) untuk DAS tertentu atau '__all__'.
    Untuk '__all__', kolom berformat 'NamaPos (DAS)'. Mengembalikan (df_combined, pos_to_das_map).
    """
    from src.io_loader import bersihkan_nilai_curah_hujan, parse_tanggal_aman

    pairs = _get_gabungan_files_for_das(das_key)
    if not pairs:
        raise FileNotFoundError(f"Tidak ada data gabungan untuk DAS '{das_key}'. Jalankan 'Olah & Gabung Data' terlebih dahulu.")

    pos_series: Dict[str, pd.Series] = {}
    pos_das_map: Dict[str, str] = {}
    for das_lbl, fpath in pairs:
        try:
            df = pd.read_excel(fpath)
        except Exception:
            continue
        col_tgl = next((c for c in df.columns if "tanggal" in str(c).lower() or "date" in str(c).lower()), None)
        col_ch = next((c for c in df.columns if "hujan" in str(c).lower() or "rr" in str(c).lower() or "ch" in str(c).lower()), None)
        if col_tgl is None or col_ch is None:
            continue
        tgl_parsed = parse_tanggal_aman(df[col_tgl])
        valid_idx = tgl_parsed.notna()
        vals = [bersihkan_nilai_curah_hujan(v)[0] for v in df.loc[valid_idx, col_ch]]
        nama_base = ekstrak_nama_pos_dari_filename(fpath)
        col_name = f"{nama_base} ({das_lbl})" if das_key == "__all__" else nama_base
        s = pd.Series(vals, index=tgl_parsed[valid_idx], name=col_name)
        s = s[~s.index.duplicated(keep="first")]
        pos_series[col_name] = s
        pos_das_map[col_name] = das_lbl

    if not pos_series:
        raise ValueError(f"Tidak ada data valid yang dapat dibaca untuk DAS '{das_key}'.")
    df_comb = pd.DataFrame(pos_series).sort_index()
    df_comb.index.name = "tanggal"
    return df_comb, pos_das_map


def _resolve_hujan_source(folder_key: str) -> Path:
    key = (folder_key or "gabungan").strip()
    if key in ("gabungan", "hasil/gabungan", "hasil_curah_hujan"):
        return HASIL_GABUNGAN_DIR
    if key in ("mentah", "dataset_hujan"):
        return DATASET_HUJAN_DIR
    for root in (DATASET_HUJAN_DIR, HASIL_GABUNGAN_DIR):
        cand = (root / key).resolve()
        try:
            cand.relative_to(root.resolve())
            if cand.exists():
                return cand
        except ValueError:
            continue
    raise FileNotFoundError(f"Sumber data hujan '{folder_key}' tidak ditemukan.")


def list_hujan_sources(das: Optional[str] = None) -> List[Dict[str, Any]]:
    raw_dir, gab_dir, das_key = resolve_das_dirs(das)
    if das_key == "__all__":
        raw_files = sorted([
            f"{f.parent.name}/{f.name}" if f.parent != DATASET_HUJAN_DIR else f.name
            for f in DATASET_HUJAN_DIR.rglob("*.xlsx")
            if not f.name.startswith("~$")
        ])
        gab_pairs = _get_gabungan_files_for_das("__all__")
        gab_files = [f"{d}/{f.name}" if d != "(tanpa DAS)" else f.name for d, f in gab_pairs]
    else:
        raw_files = sorted([
            f.name for f in raw_dir.glob("*.xlsx")
            if not f.name.startswith("~$")
        ]) if raw_dir.exists() else []
        gab_pairs = _get_gabungan_files_for_das(das_key)
        gab_files = [f.name for _, f in gab_pairs]

    return [
        {
            "key": "dataset_hujan",
            "label": f"Data Mentah Hujan ({das_key})",
            "rel_path": str(raw_dir.relative_to(PROJECT_ROOT)).replace("\\", "/") if raw_dir.exists() else "dataset_hujan",
            "file_count": len(raw_files),
            "files": raw_files,
        },
        {
            "key": "gabungan",
            "label": f"Data Gabungan Siap Analisis ({das_key})",
            "rel_path": str(gab_dir.relative_to(PROJECT_ROOT)).replace("\\", "/") if gab_dir.exists() else "hasil/gabungan",
            "file_count": len(gab_files),
            "files": gab_files,
        },
    ]


def cari_jendela_10_tahun_terbaik(df: pd.DataFrame, pos_aktif: List[str]) -> Tuple[int, int]:
    tahun_tersedia = sorted(df.index.year.unique())
    if not tahun_tersedia:
        return 2014, 2023
    if len(tahun_tersedia) <= 10:
        return int(min(tahun_tersedia)), int(max(tahun_tersedia))
    best_start = tahun_tersedia[0]
    best_score = -1.0
    for i in range(len(tahun_tersedia) - 9):
        window_thn = tahun_tersedia[i : i + 10]
        if window_thn[-1] - window_thn[0] != 9:
            continue
        sub = df[df.index.year.isin(window_thn)][pos_aktif]
        score = sub.notna().sum().sum() / max(len(sub) * len(pos_aktif), 1)
        if score > best_score:
            best_score = score
            best_start = window_thn[0]
    return int(best_start), int(best_start + 9)


def list_hujan_stations(source_key: str = "gabungan", das: Optional[str] = None) -> Dict[str, Any]:
    _, _, das_key = resolve_das_dirs(das)
    try:
        df_raw, pos_das_map = _muat_data_gabungan_das(das_key)
    except FileNotFoundError:
        return {
            "source": source_key,
            "das": das_key,
            "stations": [],
            "station_meta": [],
            "min_date": None,
            "max_date": None,
            "best_10y_start": None,
            "best_10y_end": None,
        }
    stations = list(df_raw.columns)
    b_start, b_end = cari_jendela_10_tahun_terbaik(df_raw, stations)
    coords = preview_hujan_coordinates(stations, das=das_key)
    coord_by_pos = {c["pos"]: c for c in coords}
    station_meta = []
    for st in stations:
        c = coord_by_pos.get(st, {})
        station_meta.append({
            "pos": st,
            "das": pos_das_map.get(st, das_key),
            "lat": c.get("lat"),
            "lon": c.get("lon"),
            "status": c.get("status", "tidak_terbaca"),
        })
    return {
        "source": source_key,
        "das": das_key,
        "stations": stations,
        "station_meta": station_meta,
        "min_date": df_raw.index.min().strftime("%Y-%m-%d"),
        "max_date": df_raw.index.max().strftime("%Y-%m-%d"),
        "min_year": int(df_raw.index.min().year),
        "max_year": int(df_raw.index.max().year),
        "best_10y_start": f"{b_start}-01-01",
        "best_10y_end": f"{b_end}-12-31",
    }


def preview_hujan_coordinates(stations: List[str], das: Optional[str] = None) -> List[Dict[str, Any]]:
    """Membaca pratinjau koordinat untuk daftar pos sebelum proses dijalankan."""
    raw_dir, gab_dir, das_key = resolve_das_dirs(das)
    if das_key == "__all__":
        return muat_koordinat_pos_list(stations, HASIL_GABUNGAN_DIR, DATASET_HUJAN_DIR, das_name=None)
    # Gunakan HASIL_GABUNGAN_DIR jika gab_dir belum berisi sidecar
    gab_use = gab_dir if (gab_dir.exists() and list(gab_dir.glob("*_koordinat.json"))) else HASIL_GABUNGAN_DIR
    return muat_koordinat_pos_list(stations, gab_use, DATASET_HUJAN_DIR, das_name=das_key)


def _cari_nama_pos_cocok(nama_input: str, daftar_pos: List[str]) -> str:
    import re

    if nama_input in daftar_pos:
        return nama_input
    clean_in = re.sub(r"[_\s]+", "", nama_input).lower()
    for p in daftar_pos:
        clean_p = re.sub(r"[_\s]+", "", p).lower()
        if clean_in == clean_p:
            return p
    return nama_input


def _run_gabung_impl(
    source_key: str,
    files_selected: Optional[List[str]],
    tahun_awal: int,
    tahun_akhir: int,
    target_data_dir: Path,
    emit: Callable[[float, str, str], None],
    check_cancel: Callable[[], None],
    register_cleanup: Optional[Callable[[Path], None]],
    pct_start: float = 5.0,
    pct_end: float = 95.0,
    das: Optional[str] = None,
) -> Tuple[List[Path], List[Dict[str, Any]]]:
    raw_dir, gab_das_dir, das_key = resolve_das_dirs(das)
    if das_key == "__all__":
        all_files = sorted([f for f in DATASET_HUJAN_DIR.rglob("*.xlsx") if not f.name.startswith("~$")])
    else:
        all_files = sorted([f for f in raw_dir.glob("*.xlsx") if not f.name.startswith("~$")]) if raw_dir.exists() else []
    if not all_files:
        raise FileNotFoundError(f"Tidak ada file Excel (.xlsx) untuk DAS '{das_key}'.")

    if files_selected:
        wanted = set(files_selected)
        files_to_proc = [
            f for f in all_files
            if f.name in wanted or f"{f.parent.name}/{f.name}" in wanted
        ]
        if not files_to_proc:
            raise ValueError("Tidak ada file yang cocok dengan pilihan Anda.")
    else:
        files_to_proc = all_files

    target_data_dir.mkdir(parents=True, exist_ok=True)
    gab_das_dir.mkdir(parents=True, exist_ok=True)
    hasil_files: List[Path] = []
    n_files = len(files_to_proc)

    for idx, f in enumerate(files_to_proc, start=1):
        check_cancel()
        pct = pct_start + ((idx - 1) / max(n_files, 1)) * (pct_end - pct_start) * 0.75
        emit(pct, "Olah & Gabung Data", f"Menggabungkan ({idx}/{n_files}): {f.name}...")
        # Tentukan subfolder gabungan per DAS agar pos bernama sama antar DAS tidak saling menimpa
        sub_das = f.parent.name if f.parent != DATASET_HUJAN_DIR else "(tanpa DAS)"
        dest_dir = target_data_dir
        if das_key == "__all__" and target_data_dir == HASIL_GABUNGAN_DIR and sub_das != "(tanpa DAS)":
            dest_dir = HASIL_GABUNGAN_DIR / sub_das
        out_f = gabung_file_dataset_mentah(f, tahun_awal, tahun_akhir, dest_dir)
        if register_cleanup and target_data_dir in (HASIL_GABUNGAN_DIR, gab_das_dir):
            register_cleanup(out_f)
        # Simpan juga salinan di gab_das_dir bila target berbeda agar daftar pos tetap segar
        if target_data_dir != gab_das_dir:
            salinan_dir = (HASIL_GABUNGAN_DIR / sub_das) if (das_key == "__all__" and sub_das != "(tanpa DAS)") else gab_das_dir
            gabung_file_dataset_mentah(f, tahun_awal, tahun_akhir, salinan_dir)
        hasil_files.append(out_f)

    rekap: List[Dict[str, Any]] = []
    for idx, out_f in enumerate(hasil_files, start=1):
        check_cancel()
        pct = pct_start + (0.75 + 0.25 * (idx / max(len(hasil_files), 1))) * (pct_end - pct_start)
        emit(pct, "Cek Data Kosong", f"Memeriksa kelengkapan: {out_f.name}...")
        rekap.extend(cek_kelengkapan_file_tunggal(out_f))

    return hasil_files, rekap


def _run_cek_impl(
    source_key: str,
    files_selected: Optional[List[str]],
    emit: Callable[[float, str, str], None],
    check_cancel: Callable[[], None],
    das: Optional[str] = None,
) -> List[Dict[str, Any]]:
    _, _, das_key = resolve_das_dirs(das)
    pairs = _get_gabungan_files_for_das(das_key)
    if not pairs:
        raise FileNotFoundError(f"Belum ada file Excel hasil gabungan untuk DAS '{das_key}'.")

    if files_selected:
        wanted = set(files_selected)
        files_to_check = [
            f for d, f in pairs
            if f.name in wanted or f"{d}/{f.name}" in wanted
        ]
    else:
        files_to_check = [f for _, f in pairs]
    if not files_to_check:
        raise ValueError("File yang dipilih untuk dicek tidak ditemukan.")

    rekap: List[Dict[str, Any]] = []
    for idx, f in enumerate(files_to_check, start=1):
        check_cancel()
        pct = 10.0 + (idx / max(len(files_to_check), 1)) * 85.0
        emit(pct, "Cek Data Kosong", f"Memeriksa ({idx}/{len(files_to_check)}): {f.name}...")
        rekap.extend(cek_kelengkapan_file_tunggal(f))
    return rekap


def _run_analisis_10_tahap_impl(
    data_dir: Path,
    proc_dir: Path,
    nama_proses_asli: str,
    wilayah: str,
    instansi: str,
    pos_utama_in: str,
    pos_pembanding_in: List[str],
    period_mode: str,
    start_date_in: Optional[str],
    end_date_in: Optional[str],
    buat_ppt: bool,
    manual_coords: Optional[Dict[str, Dict[str, Any]]],
    emit: Callable[[float, str, str], None],
    check_cancel: Callable[[], None],
    register_cleanup: Optional[Callable[[Path], None]],
    pct_base: float = 0.0,
    pct_span: float = 100.0,
    buang_outlier_atas: bool = False,
    heatmap_pos_pembanding: bool = False,
    das: Optional[str] = None,
) -> Dict[str, Any]:
    """Menjalankan analisis kualitas 10 tahap + koordinat/jarak + PDF + PPTX ke folder proses."""
    def _p(local_pct: float) -> float:
        return pct_base + (local_pct / 100.0) * pct_span

    laporan_dir = proc_dir / "laporan"
    excel_dir = proc_dir / "excel"
    grafik_dir = proc_dir / "grafik"
    presentasi_dir = proc_dir / "presentasi"
    peta_dir = proc_dir / "peta"
    for d in (proc_dir, laporan_dir, excel_dir, grafik_dir, presentasi_dir, peta_dir):
        d.mkdir(parents=True, exist_ok=True)
    if register_cleanup and not proc_dir.exists():
        register_cleanup(proc_dir)

    check_cancel()
    das_key = _safe_das_name(das) if das else None
    emit(_p(4), "Memuat Dataset Hujan", f"Memuat data dari '{data_dir.name}'...")
    if das_key and data_dir == HASIL_GABUNGAN_DIR:
        df_raw, _ = _muat_data_gabungan_das(das_key)
    else:
        df_raw, _ = muat_data(data_dir)
    daftar_pos = list(df_raw.columns)

    pos_utama = _cari_nama_pos_cocok(pos_utama_in, daftar_pos)
    if pos_utama not in daftar_pos:
        raise ValueError(f"Pos utama '{pos_utama_in}' tidak ditemukan pada dataset.")

    pos_pembanding = [_cari_nama_pos_cocok(p, daftar_pos) for p in pos_pembanding_in]
    pos_pembanding = [p for p in dict.fromkeys(pos_pembanding) if p != pos_utama and p in daftar_pos]
    if len(pos_pembanding) < 2:
        raise ValueError("Minimal harus memilih 2 pos pembanding yang valid dan berbeda dari pos utama.")

    pos_aktif = [pos_utama] + pos_pembanding

    thn_min = int(df_raw.index.min().year)
    thn_max = int(df_raw.index.max().year)
    if period_mode == "all":
        start_date, end_date = f"{thn_min}-01-01", f"{thn_max}-12-31"
    elif period_mode == "custom":
        if not start_date_in or not end_date_in:
            raise ValueError("Tanggal mulai dan tanggal akhir wajib diisi untuk mode tanggal kustom.")
        dt_s, dt_e = pd.to_datetime(start_date_in), pd.to_datetime(end_date_in)
        if dt_s.year < 1900 or dt_e.year > 2100:
            raise ValueError("Tahun tanggal tidak wajar (harus antara 1900 s/d 2100).")
        if dt_s > dt_e:
            raise ValueError("Tanggal mulai tidak boleh lebih besar dari tanggal akhir.")
        start_date, end_date = dt_s.strftime("%Y-%m-%d"), dt_e.strftime("%Y-%m-%d")
    else:
        b_start, b_end = cari_jendela_10_tahun_terbaik(df_raw, pos_aktif)
        start_date, end_date = f"{b_start}-01-01", f"{b_end}-12-31"

    logs: List[str] = []

    def _log(stage: str, pct: float, msg: str) -> None:
        logs.append(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}")
        emit(_p(pct), stage, msg)

    df = df_raw[pos_aktif].copy()
    df = susun_kalender_lengkap(df, start_date, end_date)
    duplikat_list = deteksi_duplikat(df)

    start_yr, end_yr = df.index.min().year, df.index.max().year
    n_kalender = end_yr - start_yr + 1
    rentang_diminta = f"{df.index.min().strftime('%Y-%m-%d')} s/d {df.index.max().strftime('%Y-%m-%d')}"
    thn_efektif_dict = {p: int((df[p].groupby(df.index.year).count() > 0).sum()) for p in pos_aktif}
    alpha = hujan_config.DEFAULT_ALPHA

    # Tahap 1-3
    check_cancel()
    _log("Tahap 1-3: Kelengkapan & Anomali", 12, "[1/10] Menghitung kelengkapan data & statistik deskriptif...")
    df_status_thn, df_pct_hilang, df_total_thn = analisis_kelengkapan_tahunan(df, hujan_config.BATAS_DATA_HILANG_TAHUNAN)
    df_stats_desc = statistik_deskriptif_per_pos(df)

    check_cancel()
    _log("Tahap 1-3: Kelengkapan & Anomali", 20, "[2/10] Memeriksa indikasi bulan nol palsu & sensitivitas...")
    bulan_dicurigai = deteksi_bulan_dicurigai_kosong(df, pos_utama, pos_pembanding)
    thn_dicurigai = sorted(list({b["Tahun"] for b in bulan_dicurigai}))
    sensitivitas = analisis_sensitivitas_eksklusi_tahun(df_total_thn[pos_utama], thn_dicurigai, alpha)
    df_sensitivitas = sensitivitas.get("tabel_perbandingan") if sensitivitas.get("ada_perbedaan") else None

    check_cancel()
    _log("Tahap 1-3: Kelengkapan & Anomali", 28, "[3/10] Audit data negatif, run identik, dan hujan ekstrem...")
    negatif_list = deteksi_data_negatif(df)
    pola_run_list, pola_duplikat_pos = deteksi_pola_sama(
        df, hujan_config.MIN_RUN_NILAI_IDENTIK, hujan_config.MIN_RUN_NILAI_NOL
    )
    df_ekstrem, thresholds_ekstrem = deteksi_ekstrem_dan_verifikasi(
        df, pos_utama, pos_pembanding, hujan_config.AMBANG_EKSTREM_HARIAN
    )

    # Tahap 4-5
    check_cancel()
    _log("Tahap 4-5: HHMT & Grafik", 36, "[4/10] Menyusun Tabel HHMT tahunan & HHMB bulanan berwarna...")
    df_hhmt, df_hhmt_rincian, _ = analisis_hhmt_berwarna(df, pos_utama, pos_pembanding)
    df_hhmb = analisis_hhmb_berwarna(df, pos_utama)
    df_dup_bulanan_antar_pos = deteksi_duplikat_bulanan_antar_pos(df, pos_utama, pos_pembanding)

    check_cancel()
    _log("Tahap 4-5: HHMT & Grafik", 44, "[5/10] Membuat grafik klimatologi, heatmap, dan overlay...")
    grafik_paths: Dict[str, Any] = {}
    df_bulanan = df.resample("ME").sum(min_count=20)
    grafik_paths["deret_bulanan"] = plot_deret_bulanan(df_bulanan, grafik_dir)
    grafik_paths["klimatologi"] = plot_klimatologi_bulanan(df, pos_utama, pos_pembanding, grafik_dir)
    grafik_paths["boxplot"] = plot_boxplot_bulanan(df, pos_utama, grafik_dir)
    grafik_paths["overlay"] = plot_overlay_perbandingan(df, pos_utama, pos_pembanding, grafik_dir)
    grafik_paths["matriks_korelasi"] = plot_matriks_korelasi(df, grafik_dir)
    grafik_paths["scatter_regresi"] = plot_scatter_regresi(df, pos_utama, pos_pembanding, grafik_dir)
    grafik_paths["hhmt_plot"] = plot_hhmt_timeseries(df_hhmt, grafik_dir)

    # Heatmap 2 Versi (Data Mentah vs Pipeline) + Selisih untuk Pos Utama
    check_cancel()
    _log("Membuat heatmap data mentah", 47, f"Menyusun heatmap Data Mentah (Versi A) untuk {pos_utama}...")
    raw_info_a = muat_data_mentah_pos(pos_utama, DATASET_HUJAN_DIR, data_dir, start_date, end_date)
    pipe_info_b = hitung_matriks_heatmap_pipeline(df, pos_utama)

    max_a = float(np.nanmax(raw_info_a["matriks_total"].values)) if raw_info_a["matriks_total"].notna().any().any() else 0.0
    max_b = float(np.nanmax(pipe_info_b["matriks_total"].values)) if pipe_info_b["matriks_total"].notna().any().any() else 0.0
    vmax_gabungan = max(10.0, max_a, max_b)

    ket_a = (
        f"Sumber: {raw_info_a['sumber_jenis']} ({raw_info_a['sumber_file']}, modifikasi {raw_info_a['tgl_modifikasi']}) | "
        f"Sentinel: {raw_info_a['total_sentinel']} sel (diarsir) | Duplikat tanggal: {raw_info_a['duplikat_tanggal_count']} baris"
    )
    grafik_paths["heatmap_mentah"] = plot_heatmap_dua_panel(
        mat_kelengkapan=raw_info_a["matriks_kelengkapan"],
        mat_total=raw_info_a["matriks_total"],
        pos_nama=pos_utama,
        mode="mentah",
        output_path=grafik_dir / "grafik_heatmap_pos_utama_mentah.png",
        vmax_total_gabungan=vmax_gabungan,
        mat_sentinel=raw_info_a["matriks_sentinel"],
        keterangan_bawah=ket_a,
    )

    check_cancel()
    _log("Membuat heatmap pipeline", 50, f"Menyusun heatmap Pipeline (Versi B) & Selisih untuk {pos_utama}...")
    ket_b = (
        f"Setelah pipeline (sentinel -> NaN, kalender harian lengkap, deduplikasi tanggal) | "
        f"Kotak merah putus-putus: bulan nol palsu A2 ({len(bulan_dicurigai)} bulan)"
    )
    grafik_paths["heatmap_pipeline"] = plot_heatmap_dua_panel(
        mat_kelengkapan=pipe_info_b["matriks_kelengkapan"],
        mat_total=pipe_info_b["matriks_total"],
        pos_nama=pos_utama,
        mode="pipeline",
        output_path=grafik_dir / "grafik_heatmap_pos_utama_pipeline.png",
        vmax_total_gabungan=vmax_gabungan,
        bulan_dicurigai=bulan_dicurigai,
        keterangan_bawah=ket_b,
    )
    selisih_res = plot_heatmap_selisih(
        mat_kel_a=raw_info_a["matriks_kelengkapan"],
        mat_tot_a=raw_info_a["matriks_total"],
        mat_kel_b=pipe_info_b["matriks_kelengkapan"],
        mat_tot_b=pipe_info_b["matriks_total"],
        pos_nama=pos_utama,
        output_path=grafik_dir / "grafik_heatmap_pos_utama_selisih.png",
        total_sentinel=raw_info_a["total_sentinel"],
        duplikat_tanggal=raw_info_a["duplikat_tanggal_count"],
        n_bulan_a2=len(bulan_dicurigai),
    )
    if selisih_res.get("ada_selisih") and selisih_res.get("path"):
        grafik_paths["heatmap_selisih"] = selisih_res["path"]

    grafik_paths["heatmap_hujan_murni"] = plot_heatmap_hujan_bulanan_tunggal(
        mat_total=pipe_info_b["matriks_total"],
        pos_nama=pos_utama,
        output_path=grafik_dir / "grafik_heatmap_hujan_murni.png",
        vmax_total=vmax_gabungan,
        bulan_dicurigai=None,
        judul_mode="Data Murni Tanpa Penanda Anomali",
    )
    grafik_paths["heatmap_hujan_anomali"] = plot_heatmap_hujan_bulanan_tunggal(
        mat_total=pipe_info_b["matriks_total"],
        pos_nama=pos_utama,
        output_path=grafik_dir / "grafik_heatmap_hujan_anomali.png",
        vmax_total=vmax_gabungan,
        bulan_dicurigai=bulan_dicurigai,
        judul_mode=f"Deteksi Anomali / Nol Palsu ({len(bulan_dicurigai)} bulan ditandai)",
    )

    grafik_paths["garis_pipeline"] = plot_garis_pipeline_bulanan(
        mat_kel_a=raw_info_a["matriks_kelengkapan"],
        mat_tot_a=raw_info_a["matriks_total"],
        mat_kel_b=pipe_info_b["matriks_kelengkapan"],
        mat_tot_b=pipe_info_b["matriks_total"],
        pos_nama=pos_utama,
        output_path=grafik_dir / "grafik_garis_pipeline_pos_utama.png",
        bulan_dicurigai=bulan_dicurigai,
    )

    heatmap_meta: Dict[str, Any] = {
        "pos_utama": pos_utama,
        "vmax_gabungan": round(vmax_gabungan, 1),
        "versi_a": raw_info_a,
        "versi_b": pipe_info_b,
        "ket_a": ket_a,
        "ket_b": ket_b,
        "selisih": selisih_res,
        "bulan_dicurigai": bulan_dicurigai,
        "pembanding": [],
    }

    if heatmap_pos_pembanding:
        for pb in pos_pembanding:
            pb_slug = re.sub(r"[^A-Za-z0-9_-]+", "_", pb).strip("_")
            pb_a = muat_data_mentah_pos(pb, DATASET_HUJAN_DIR, data_dir, start_date, end_date)
            pb_b = hitung_matriks_heatmap_pipeline(df, pb)
            m_a = float(np.nanmax(pb_a["matriks_total"].values)) if pb_a["matriks_total"].notna().any().any() else 0.0
            m_b = float(np.nanmax(pb_b["matriks_total"].values)) if pb_b["matriks_total"].notna().any().any() else 0.0
            vmax_pb = max(10.0, m_a, m_b)
            p_a = plot_heatmap_dua_panel(
                pb_a["matriks_kelengkapan"], pb_a["matriks_total"], pb, "mentah",
                grafik_dir / f"grafik_heatmap_{pb_slug}_mentah.png", vmax_pb, mat_sentinel=pb_a["matriks_sentinel"],
                keterangan_bawah=f"Sumber: {pb_a['sumber_jenis']} ({pb_a['sumber_file']}, {pb_a['tgl_modifikasi']}) | Sentinel: {pb_a['total_sentinel']}",
            )
            p_b = plot_heatmap_dua_panel(
                pb_b["matriks_kelengkapan"], pb_b["matriks_total"], pb, "pipeline",
                grafik_dir / f"grafik_heatmap_{pb_slug}_pipeline.png", vmax_pb,
                keterangan_bawah="Setelah pembersihan pipeline",
            )
            heatmap_meta["pembanding"].append({"pos": pb, "path_mentah": p_a, "path_pipeline": p_b})

    # Tahap 6-8: Uji Resmi Modul 1 + Uji Tambahan (Lampiran)
    check_cancel()
    _log("Tahap 6-8: Uji Statistik & Konsistensi", 56, "[6/10] Menjalankan 4 Uji Resmi Modul 1 (WRC, Spearman, F/t, Box-Jenkins)...")
    modul1_res = jalankan_semua_uji_modul1(
        df, pos_utama,
        buang_outlier_atas=buang_outlier_atas,
        alpha=alpha,
        batas_hilang=hujan_config.BATAS_DATA_HILANG_TAHUNAN,
        ambang_min=hujan_config.AMBANG_HHMT_MIN_MODUL1,
    )
    grafik_paths["modul1_outlier"] = plot_modul1_outlier(modul1_res, grafik_dir)
    grafik_paths["modul1_trend"] = plot_modul1_trend(modul1_res, grafik_dir)
    grafik_paths["modul1_stabilitas"] = plot_modul1_stabilitas(modul1_res, grafik_dir)
    grafik_paths["modul1_independensi"] = plot_modul1_independensi(modul1_res, grafik_dir)

    check_cancel()
    _log("Tahap 6-8: Uji Statistik & Konsistensi", 62, "[7/10] Korelasi Spearman antar pos & Uji Tambahan (di luar Modul 1)...")
    df_spearman_pos = uji_spearman_antar_pos_lengkap(df, pos_utama, pos_pembanding)
    dmc_dict = hitung_massa_ganda_lengkap(df_total_thn, pos_utama, pos_pembanding)
    raps_dict = hitung_raps_dinamis(df_total_thn[pos_utama], alpha)
    grafik_paths["massa_ganda_rasio"] = plot_kurva_massa_ganda_dan_rasio(
        dmc_dict, raps_dict, pos_utama, pos_pembanding, grafik_dir
    )
    grafik_paths["raps"] = plot_kurva_raps(raps_dict, pos_utama, grafik_dir)

    check_cancel()
    _log("Tahap 6-8: Uji Statistik & Konsistensi", 67, "[8/10] Uji Tambahan (Mann-Kendall, IQR/MAD/Grubbs, 6 Uji Homogenitas)...")
    res_spearman_tren = uji_tren_mann_kendall_dan_spearman(df_total_thn[pos_utama], alpha)
    df_outliers, outlier_summary = deteksi_outlier_multi_metode_lengkap(df, pos_utama, hujan_config.AMBANG_MAD_Z)
    res_independensi = uji_independensi_lengkap(df_total_thn[pos_utama], alpha)
    res_homogenitas = evaluasi_homogenitas_lengkap_6_uji(df_total_thn[pos_utama], alpha)

    # Tahap 9-10 Skoring Resmi Modul 1
    check_cancel()
    _log("Tahap 9-10: Skoring & Rekap", 72, "[9/10] Menghitung skor kualitas Modul 1 & kesimpulan naratif resmi...")
    unverified_ext = (
        len(df_ekstrem[df_ekstrem["Keputusan"].str.startswith("Perlu Verifikasi")])
        if not df_ekstrem.empty
        else 0
    )
    skor_info, tabel_skor = hitung_skor_kualitas_modul1(
        pos_utama, pos_pembanding, df, modul1_res,
        len(negatif_list), len(pola_run_list), unverified_ext, len(bulan_dicurigai),
    )
    df_rekap_uji = buat_tabel_rekap_modul1(modul1_res)
    df_rekap_tambahan = buat_tabel_rekap_pengujian_lengkap(
        pos_utama, res_spearman_tren, res_independensi, res_homogenitas,
        raps_dict, dmc_dict, outlier_summary.get("grubbs", {}),
    )
    kesimpulan_naratif = bangun_kesimpulan_naratif_modul1(
        pos_utama, pos_pembanding, skor_info, modul1_res,
        len(negatif_list), len(bulan_dicurigai),
        modul1_res.get("n_uji", thn_efektif_dict.get(pos_utama, n_kalender)),
    )

    # Tahap Baru 1: Membaca koordinat pos
    check_cancel()
    _log("Membaca koordinat pos", 76, "Membaca & memvalidasi koordinat pos hujan...")
    coords_list = muat_koordinat_pos_list(
        pos_aktif, data_dir if data_dir != HASIL_GABUNGAN_DIR else HASIL_GABUNGAN_DIR,
        DATASET_HUJAN_DIR, manual_coords, das_name=das_key,
    )
    coord_warnings: List[str] = []
    for c in coords_list:
        if c.get("lat") is None or c.get("lon") is None:
            w_msg = f"Koordinat pos {c['pos']} tidak terbaca ({c.get('warning', '')})"
            coord_warnings.append(w_msg)
            _log("Membaca koordinat pos", 77, f"[PERINGATAN] {w_msg}")
        elif c.get("warning"):
            w_msg = f"Pos {c['pos']}: {c['warning']}"
            coord_warnings.append(w_msg)
            _log("Membaca koordinat pos", 77, f"[PERINGATAN] {w_msg}")

    # Tahap Baru 2: Menghitung jarak antar pos
    check_cancel()
    _log("Menghitung jarak antar pos", 80, "Menghitung matriks jarak Haversine (R = 6371.0088 km)...")
    jarak_res = hitung_matriks_jarak(coords_list, pos_utama)

    # Tahap Baru 3: Membuat peta & matriks jarak
    check_cancel()
    _log("Membuat peta & matriks jarak", 84, "Membuat peta posisi pos dan heatmap matriks jarak offline...")
    peta_paths: Dict[str, Path] = {}
    p_peta = plot_peta_posisi_pos(coords_list, pos_utama, jarak_res["jarak_ke_utama"], peta_dir, pairs=jarak_res["pairs"])
    if p_peta:
        peta_paths["peta_posisi_pos"] = p_peta
    p_mat = plot_matriks_jarak(jarak_res["df_matriks"], peta_dir)
    if p_mat:
        peta_paths["matriks_jarak"] = p_mat
    p_jvk = plot_jarak_vs_korelasi(df_spearman_pos, jarak_res["jarak_ke_utama"], pos_utama, grafik_dir, df_harian=df, pairs=jarak_res["pairs"])
    if p_jvk:
        grafik_paths["jarak_vs_korelasi"] = p_jvk

    geo_info = {
        "coords_list": coords_list,
        "df_matriks": jarak_res["df_matriks"],
        "pairs": jarak_res["pairs"],
        "jarak_ke_utama": jarak_res["jarak_ke_utama"],
        "terdekat": jarak_res["terdekat"],
        "terjauh": jarak_res["terjauh"],
        "metode": jarak_res["metode"],
        "peta_paths": peta_paths,
        "warnings": coord_warnings,
    }

    # Tahap Baru 4: Menyusun PDF & Excel
    check_cancel()
    _log("Menyusun PDF", 88, "[10/10] Menyusun Excel hasil & Laporan PDF resmi...")
    excel_path = excel_dir / "hasil_analisis.xlsx"
    tgl_awal_str, tgl_akhir_str = df.index.min().strftime("%Y%m%d"), df.index.max().strftime("%Y%m%d")
    nama_pos_clean = pos_utama.replace(" ", "_")
    pdf_path = laporan_dir / f"Laporan_Analisis_Hujan_{nama_pos_clean}_{tgl_awal_str}_{tgl_akhir_str}.pdf"
    log_file = proc_dir / "log_proses.txt"

    simpan_hasil_ke_excel(
        excel_path, df_status_thn, df_stats_desc, df_total_thn,
        df_hhmt, df_hhmt_rincian, df_spearman_pos, df_ekstrem,
        df_outliers, df_rekap_uji, geo_info=geo_info, df_hhmb=df_hhmb,
        df_duplikat_bulanan_antar_pos=df_dup_bulanan_antar_pos,
        modul1_res=modul1_res,
        heatmap_meta=heatmap_meta,
        df_rekap_tambahan=df_rekap_tambahan,
    )
    susun_laporan_pdf_lengkap(
        pdf_path, pos_utama, pos_pembanding, rentang_diminta, n_kalender,
        thn_efektif_dict, wilayah, instansi, skor_info,
        tabel_skor, df_status_thn, df_stats_desc, bulan_dicurigai, df_sensitivitas,
        negatif_list, pola_run_list, pola_duplikat_pos, df_ekstrem, thresholds_ekstrem,
        df_hhmt, df_hhmt_rincian, df_spearman_pos, res_spearman_tren, df_outliers,
        outlier_summary, res_independensi, res_homogenitas, raps_dict, dmc_dict,
        df_rekap_uji, kesimpulan_naratif, grafik_paths, geo_info=geo_info,
        modul1_res=modul1_res, heatmap_meta=heatmap_meta, df_rekap_tambahan=df_rekap_tambahan,
    )

    # Tahap Baru 5: Menyusun PPT
    ppt_info: Optional[Dict[str, Any]] = None
    pptx_path: Optional[Path] = None
    if buat_ppt:
        check_cancel()
        _log("Menyusun PPT", 94, f"Menyusun presentasi PowerPoint {proc_dir.name}.pptx...")
        pptx_path = presentasi_dir / f"{proc_dir.name}.pptx"
        ppt_info = susun_presentasi_pptx(
            pptx_path=pptx_path,
            nama_proses=nama_proses_asli,
            wilayah=wilayah,
            instansi=instansi,
            pos_utama=pos_utama,
            pos_pembanding=pos_pembanding,
            rentang_diminta=rentang_diminta,
            skor_info=skor_info,
            tabel_skor=tabel_skor,
            df_status_thn=df_status_thn,
            df_hhmt=df_hhmt,
            df_rekap_uji=df_rekap_uji,
            res_spearman_tren=res_spearman_tren,
            res_independensi=res_independensi,
            res_homogenitas=res_homogenitas,
            raps_dict=raps_dict,
            dmc_dict=dmc_dict,
            df_spearman_pos=df_spearman_pos,
            kesimpulan_naratif=kesimpulan_naratif,
            grafik_paths=grafik_paths,
            geo_info=geo_info,
            output_files_list=[pdf_path.name, excel_path.name, pptx_path.name],
            df_pct_hilang=df_pct_hilang,
            negatif_list=negatif_list,
            pola_run_list=pola_run_list,
            pola_duplikat_pos=pola_duplikat_pos,
            df_ekstrem=df_ekstrem,
            duplikat_list=duplikat_list,
            outlier_summary=outlier_summary,
            df_hhmb=df_hhmb,
            df_duplikat_bulanan_antar_pos=df_dup_bulanan_antar_pos,
            modul1_res=modul1_res,
            heatmap_meta=heatmap_meta,
            df_rekap_tambahan=df_rekap_tambahan,
            df_hhmt_rincian=df_hhmt_rincian,
        )
        if ppt_info.get("skipped_slides"):
            _log("Menyusun PPT", 97, f"[INFO PPT] Slide dilewati: {', '.join(ppt_info['skipped_slides'])}")

    log_file.write_text("\n".join(logs), encoding="utf-8")

    # Simpan metadata.json
    proc_rel = proc_dir.name
    pdf_rel = f"{proc_rel}/laporan/{pdf_path.name}"
    excel_rel = f"{proc_rel}/excel/{excel_path.name}"
    ppt_rel = f"{proc_rel}/presentasi/{pptx_path.name}" if pptx_path else None

    metadata = {
        "nama_proses": nama_proses_asli,
        "folder_proses": proc_rel,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "app_version": APP_VERSION,
        "mode": "analisis",
        "das": das_key or "(default)",
        "wilayah": wilayah,
        "instansi": instansi,
        "pos_utama": pos_utama,
        "das": das_key or "(default)",
        "pos_pembanding": pos_pembanding,
        "rentang": rentang_diminta,
        "skor": skor_info,
        "coord_warnings": coord_warnings,
        "ppt_info": ppt_info,
        "files": {
            "pdf": pdf_rel,
            "excel": excel_rel,
            "pptx": ppt_rel,
            "n_grafik": len(grafik_paths),
            "n_peta": len(peta_paths),
        },
    }
    (proc_dir / "metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    _log("Menyusun PPT" if buat_ppt else "Menyusun PDF", 100, f"Selesai! Hasil tersimpan di hasil/{proc_rel}/")

    return {
        "scope": "hujan",
        "mode": "analisis",
        "nama_proses": nama_proses_asli,
        "folder_proses": proc_rel,
        "pdf_filename": pdf_path.name,
        "pdf_rel_path": pdf_rel,
        "excel_filename": excel_path.name,
        "excel_rel_path": excel_rel,
        "ppt_filename": pptx_path.name if pptx_path else None,
        "ppt_rel_path": ppt_rel,
        "output_dir": str(proc_dir),
        "pos_utama": pos_utama,
        "das": das_key or "(default)",
        "pos_pembanding": pos_pembanding,
        "rentang": rentang_diminta,
        "skor": skor_info,
        "coord_warnings": coord_warnings,
        "ppt_info": ppt_info,
        "n_grafik": len(grafik_paths),
    }


def run_hujan_job(
    mode: str,
    params: Dict[str, Any],
    on_progress: Callable[[float, str, str], None],
    cancel_event: threading.Event,
    register_cleanup: Callable[[Path], None],
) -> Dict[str, Any]:
    """Dispatcher murni untuk 4 mode analisis curah hujan."""
    def _check_cancel() -> None:
        if cancel_event.is_set():
            raise JobCancelledError("Proses analisis curah hujan dibatalkan oleh pengguna.")

    das_param = params.get("das")

    if mode == "gabung":
        thn_awal = int(params.get("tahun_awal", 2014))
        thn_akhir = int(params.get("tahun_akhir", 2023))
        if thn_awal > thn_akhir:
            raise ValueError("Tahun awal tidak boleh lebih besar dari tahun akhir.")
        _, gab_das_dir, das_key = resolve_das_dirs(das_param)
        hasil_files, rekap = _run_gabung_impl(
            source_key=params.get("source_folder", "dataset_hujan"),
            files_selected=params.get("files"),
            tahun_awal=thn_awal,
            tahun_akhir=thn_akhir,
            target_data_dir=gab_das_dir,
            emit=on_progress,
            check_cancel=_check_cancel,
            register_cleanup=register_cleanup,
            das=das_key,
        )
        on_progress(100.0, "Cek Data Kosong", f"Berhasil menggabungkan {len(hasil_files)} file ({das_key}).")
        return {
            "scope": "hujan",
            "mode": "gabung",
            "das": das_key,
            "files": [f.name for f in hasil_files],
            "rekap": rekap,
            "output_dir": str(gab_das_dir),
        }

    if mode == "cek":
        _, gab_das_dir, das_key = resolve_das_dirs(das_param)
        rekap = _run_cek_impl(
            source_key=params.get("source_folder", "gabungan"),
            files_selected=params.get("files"),
            emit=on_progress,
            check_cancel=_check_cancel,
            das=das_key,
        )
        on_progress(100.0, "Cek Data Kosong", f"Pengecekan selesai ({len(rekap)} baris rekap tahunan).")
        return {
            "scope": "hujan",
            "mode": "cek",
            "das": das_key,
            "rekap": rekap,
            "output_dir": str(gab_das_dir),
        }

    display_name, folder_name = validate_process_name(params.get("nama_proses", ""))
    conflict_mode = params.get("conflict_mode", "version")
    proc_dir = resolve_process_output_dir(folder_name, conflict_mode=conflict_mode)
    existed_before = proc_dir.exists()
    proc_dir.mkdir(parents=True, exist_ok=True)
    if not existed_before:
        register_cleanup(proc_dir)

    if mode == "analisis":
        data_dir = _resolve_hujan_source(params.get("source_folder", "gabungan"))
        return _run_analisis_10_tahap_impl(
            data_dir=data_dir,
            proc_dir=proc_dir,
            nama_proses_asli=display_name,
            wilayah=params.get("wilayah") or "DAS Citanduy",
            instansi=params.get("instansi") or "",
            pos_utama_in=params.get("pos_utama", ""),
            pos_pembanding_in=params.get("pos_pembanding") or [],
            period_mode=params.get("period_mode", "best10"),
            start_date_in=params.get("start_date"),
            end_date_in=params.get("end_date"),
            buat_ppt=bool(params.get("buat_ppt", True)),
            manual_coords=params.get("manual_coords"),
            emit=on_progress,
            check_cancel=_check_cancel,
            register_cleanup=None,
            buang_outlier_atas=bool(params.get("buang_outlier_atas", False)),
            heatmap_pos_pembanding=bool(params.get("heatmap_pos_pembanding", False)),
            das=das_param,
        )

    if mode == "full":
        thn_awal = int(params.get("tahun_awal", 2014))
        thn_akhir = int(params.get("tahun_akhir", 2023))
        if thn_awal > thn_akhir:
            raise ValueError("Tahun awal tidak boleh lebih besar dari tahun akhir.")
        proc_data_dir = proc_dir / "data"
        hasil_files, rekap = _run_gabung_impl(
            source_key=params.get("raw_folder", "dataset_hujan"),
            files_selected=params.get("files"),
            tahun_awal=thn_awal,
            tahun_akhir=thn_akhir,
            target_data_dir=proc_data_dir,
            emit=on_progress,
            check_cancel=_check_cancel,
            register_cleanup=None,
            pct_start=2.0,
            pct_end=22.0,
            das=das_param,
        )
        res = _run_analisis_10_tahap_impl(
            data_dir=proc_data_dir,
            proc_dir=proc_dir,
            nama_proses_asli=display_name,
            wilayah=params.get("wilayah") or "DAS Citanduy",
            instansi=params.get("instansi") or "",
            pos_utama_in=params.get("pos_utama", ""),
            pos_pembanding_in=params.get("pos_pembanding") or [],
            period_mode=params.get("period_mode", "best10"),
            start_date_in=params.get("start_date"),
            end_date_in=params.get("end_date"),
            buat_ppt=bool(params.get("buat_ppt", True)),
            manual_coords=params.get("manual_coords"),
            emit=on_progress,
            check_cancel=_check_cancel,
            register_cleanup=None,
            pct_base=22.0,
            pct_span=78.0,
            buang_outlier_atas=bool(params.get("buang_outlier_atas", False)),
            heatmap_pos_pembanding=bool(params.get("heatmap_pos_pembanding", False)),
            das=das_param,
        )
        res["mode"] = "full"
        res["gabung_files"] = [f.name for f in hasil_files]
        res["rekap_count"] = len(rekap)
        return res

    raise ValueError(f"Mode hujan tidak dikenal: {mode}")
