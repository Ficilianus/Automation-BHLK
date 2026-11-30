"""
Lapisan layanan murni (tanpa input/print) untuk modul Analisis Curah Hujan (Proyek B).
Mendukung folder per proses `hasil/<nama_proses>/`, koordinat & jarak antar pos, dan ekspor PPTX.
"""

from __future__ import annotations

import json
import sys
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import matplotlib
matplotlib.use("Agg")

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
    hitung_matriks_jarak,
    muat_koordinat_pos_list,
    plot_jarak_vs_korelasi,
    plot_matriks_jarak,
    plot_peta_posisi_pos,
)
from src.io_loader import muat_data  # noqa: E402
from src.plots import (  # noqa: E402
    plot_boxplot_bulanan,
    plot_deret_bulanan,
    plot_heatmap_tahun_bulan,
    plot_hhmt_timeseries,
    plot_klimatologi_bulanan,
    plot_kurva_massa_ganda_dan_rasio,
    plot_kurva_raps,
    plot_matriks_korelasi,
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
    bangun_kesimpulan_naratif_lengkap,
    buat_tabel_rekap_pengujian_lengkap,
    hitung_skor_kualitas_transparan,
)
from src.stats_tests import (  # noqa: E402
    analisis_sensitivitas_eksklusi_tahun,
    deteksi_outlier_multi_metode_lengkap,
    evaluasi_homogenitas_lengkap_6_uji,
    uji_independensi_lengkap,
    uji_spearman_antar_pos_lengkap,
    uji_tren_mann_kendall_dan_spearman,
)

APP_VERSION = "2.5.0"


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


def list_hujan_sources() -> List[Dict[str, Any]]:
    sources: List[Dict[str, Any]] = []
    for key, label, path in (
        ("dataset_hujan", "Data Mentah Hujan (dataset_hujan/)", DATASET_HUJAN_DIR),
        ("gabungan", "Data Gabungan Siap Analisis (hasil/gabungan/)", HASIL_GABUNGAN_DIR),
    ):
        path.mkdir(parents=True, exist_ok=True)
        files = sorted(
            [
                f.name
                for f in path.glob("*.*")
                if f.suffix.lower() in (".xlsx", ".xls", ".csv") and not f.name.startswith("~$")
            ]
        )
        sources.append(
            {
                "key": key,
                "label": label,
                "rel_path": str(path.relative_to(PROJECT_ROOT)).replace("\\", "/"),
                "file_count": len(files),
                "files": files,
            }
        )
    return sources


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


def list_hujan_stations(source_key: str = "gabungan") -> Dict[str, Any]:
    source_path = _resolve_hujan_source(source_key)
    files = sorted(
        [
            f
            for f in source_path.glob("*.*")
            if f.suffix.lower() in (".xlsx", ".xls", ".csv") and not f.name.startswith("~$")
        ]
    )
    if not files:
        return {
            "source": source_key,
            "stations": [],
            "min_date": None,
            "max_date": None,
            "best_10y_start": None,
            "best_10y_end": None,
        }
    df_raw, _ = muat_data(source_path)
    stations = list(df_raw.columns)
    b_start, b_end = cari_jendela_10_tahun_terbaik(df_raw, stations)
    return {
        "source": source_key,
        "stations": stations,
        "min_date": df_raw.index.min().strftime("%Y-%m-%d"),
        "max_date": df_raw.index.max().strftime("%Y-%m-%d"),
        "min_year": int(df_raw.index.min().year),
        "max_year": int(df_raw.index.max().year),
        "best_10y_start": f"{b_start}-01-01",
        "best_10y_end": f"{b_end}-12-31",
    }


def preview_hujan_coordinates(stations: List[str]) -> List[Dict[str, Any]]:
    """Membaca pratinjau koordinat untuk daftar pos sebelum proses dijalankan."""
    return muat_koordinat_pos_list(stations, HASIL_GABUNGAN_DIR, DATASET_HUJAN_DIR)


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
) -> Tuple[List[Path], List[Dict[str, Any]]]:
    raw_dir = _resolve_hujan_source(source_key)
    all_files = sorted([f for f in raw_dir.glob("*.xlsx") if not f.name.startswith("~$")])
    if not all_files:
        raise FileNotFoundError(f"Tidak ada file Excel (.xlsx) di folder '{raw_dir.name}'.")

    if files_selected:
        wanted = set(files_selected)
        files_to_proc = [f for f in all_files if f.name in wanted]
        if not files_to_proc:
            raise ValueError("Tidak ada file yang cocok dengan pilihan Anda.")
    else:
        files_to_proc = all_files

    target_data_dir.mkdir(parents=True, exist_ok=True)
    HASIL_GABUNGAN_DIR.mkdir(parents=True, exist_ok=True)
    hasil_files: List[Path] = []
    n_files = len(files_to_proc)

    for idx, f in enumerate(files_to_proc, start=1):
        check_cancel()
        pct = pct_start + ((idx - 1) / max(n_files, 1)) * (pct_end - pct_start) * 0.75
        emit(pct, "Olah & Gabung Data", f"Menggabungkan ({idx}/{n_files}): {f.name}...")
        out_f = gabung_file_dataset_mentah(f, tahun_awal, tahun_akhir, target_data_dir)
        if register_cleanup and target_data_dir == HASIL_GABUNGAN_DIR:
            register_cleanup(out_f)
        # Simpan juga salinan di HASIL_GABUNGAN_DIR bila target berbeda agar daftar pos tetap segar
        if target_data_dir != HASIL_GABUNGAN_DIR:
            gabung_file_dataset_mentah(f, tahun_awal, tahun_akhir, HASIL_GABUNGAN_DIR)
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
) -> List[Dict[str, Any]]:
    target_dir = _resolve_hujan_source(source_key)
    all_files = sorted([f for f in target_dir.glob("*.xlsx") if not f.name.startswith("~$")])
    if not all_files:
        raise FileNotFoundError(f"Belum ada file Excel hasil gabungan di '{target_dir.name}'.")

    files_to_check = [f for f in all_files if f.name in set(files_selected)] if files_selected else all_files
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
    emit(_p(4), "Memuat Dataset Hujan", f"Memuat data dari '{data_dir.name}'...")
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
    grafik_paths: Dict[str, Path] = {}
    df_bulanan = df.resample("ME").sum(min_count=20)
    grafik_paths["deret_bulanan"] = plot_deret_bulanan(df_bulanan, grafik_dir)
    grafik_paths["klimatologi"] = plot_klimatologi_bulanan(df, pos_utama, pos_pembanding, grafik_dir)
    grafik_paths["heatmap"] = plot_heatmap_tahun_bulan(df, pos_utama, grafik_dir, bulan_dicurigai)
    grafik_paths["boxplot"] = plot_boxplot_bulanan(df, pos_utama, grafik_dir)
    grafik_paths["overlay"] = plot_overlay_perbandingan(df, pos_utama, pos_pembanding, grafik_dir)
    grafik_paths["matriks_korelasi"] = plot_matriks_korelasi(df, grafik_dir)
    grafik_paths["scatter_regresi"] = plot_scatter_regresi(df, pos_utama, pos_pembanding, grafik_dir)
    grafik_paths["hhmt_plot"] = plot_hhmt_timeseries(df_hhmt, grafik_dir)

    # Tahap 6-8
    check_cancel()
    _log("Tahap 6-8: Uji Statistik & Konsistensi", 54, "[6/10] Uji konsistensi Kurva Massa Ganda & RAPS dinamis...")
    dmc_dict = hitung_massa_ganda_lengkap(df_total_thn, pos_utama, pos_pembanding)
    raps_dict = hitung_raps_dinamis(df_total_thn[pos_utama], alpha)
    grafik_paths["massa_ganda_rasio"] = plot_kurva_massa_ganda_dan_rasio(
        dmc_dict, raps_dict, pos_utama, pos_pembanding, grafik_dir
    )
    grafik_paths["raps"] = plot_kurva_raps(raps_dict, pos_utama, grafik_dir)

    check_cancel()
    _log("Tahap 6-8: Uji Statistik & Konsistensi", 60, "[7/10] Uji korelasi Spearman 3 varian & tren waktu...")
    df_spearman_pos = uji_spearman_antar_pos_lengkap(df, pos_utama, pos_pembanding)
    res_spearman_tren = uji_tren_mann_kendall_dan_spearman(df_total_thn[pos_utama], alpha)

    check_cancel()
    _log("Tahap 6-8: Uji Statistik & Konsistensi", 66, "[8/10] Deteksi outlier & uji independensi/homogenitas 6 uji...")
    df_outliers, outlier_summary = deteksi_outlier_multi_metode_lengkap(df, pos_utama, hujan_config.AMBANG_MAD_Z)
    res_independensi = uji_independensi_lengkap(df_total_thn[pos_utama], alpha)
    res_homogenitas = evaluasi_homogenitas_lengkap_6_uji(df_total_thn[pos_utama], alpha)

    # Tahap 9-10 Skoring
    check_cancel()
    _log("Tahap 9-10: Skoring & Rekap", 72, "[9/10] Menghitung skor kualitas transparan & kesimpulan naratif...")
    unverified_ext = (
        len(df_ekstrem[df_ekstrem["Keputusan"].str.startswith("Perlu Verifikasi")])
        if not df_ekstrem.empty
        else 0
    )
    skor_info, tabel_skor = hitung_skor_kualitas_transparan(
        pos_utama, pos_pembanding, df, res_homogenitas, res_independensi,
        raps_dict, dmc_dict, len(negatif_list), len(pola_run_list),
        outlier_summary.get("total_unik_harian", 0), unverified_ext, len(bulan_dicurigai),
    )
    df_rekap_uji = buat_tabel_rekap_pengujian_lengkap(
        pos_utama, res_spearman_tren, res_independensi, res_homogenitas,
        raps_dict, dmc_dict, outlier_summary.get("grubbs", {}),
    )
    kesimpulan_naratif = bangun_kesimpulan_naratif_lengkap(
        pos_utama, pos_pembanding, skor_info, res_homogenitas, res_independensi,
        res_spearman_tren, dmc_dict, outlier_summary, len(negatif_list),
        len(bulan_dicurigai), thn_efektif_dict.get(pos_utama, n_kalender),
    )

    # Tahap Baru 1: Membaca koordinat pos
    check_cancel()
    _log("Membaca koordinat pos", 76, "Membaca & memvalidasi koordinat pos hujan...")
    coords_list = muat_koordinat_pos_list(pos_aktif, HASIL_GABUNGAN_DIR, DATASET_HUJAN_DIR, manual_coords)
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
    p_peta = plot_peta_posisi_pos(coords_list, pos_utama, jarak_res["jarak_ke_utama"], peta_dir)
    if p_peta:
        peta_paths["peta_posisi_pos"] = p_peta
    p_mat = plot_matriks_jarak(jarak_res["df_matriks"], peta_dir)
    if p_mat:
        peta_paths["matriks_jarak"] = p_mat
    p_jvk = plot_jarak_vs_korelasi(df_spearman_pos, jarak_res["jarak_ke_utama"], pos_utama, grafik_dir)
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
    )
    susun_laporan_pdf_lengkap(
        pdf_path, pos_utama, pos_pembanding, rentang_diminta, n_kalender,
        thn_efektif_dict, wilayah, instansi, skor_info,
        tabel_skor, df_status_thn, df_stats_desc, bulan_dicurigai, df_sensitivitas,
        negatif_list, pola_run_list, pola_duplikat_pos, df_ekstrem, thresholds_ekstrem,
        df_hhmt, df_hhmt_rincian, df_spearman_pos, res_spearman_tren, df_outliers,
        outlier_summary, res_independensi, res_homogenitas, raps_dict, dmc_dict,
        df_rekap_uji, kesimpulan_naratif, grafik_paths, geo_info=geo_info,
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
        "wilayah": wilayah,
        "instansi": instansi,
        "pos_utama": pos_utama,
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

    if mode == "gabung":
        thn_awal = int(params.get("tahun_awal", 2014))
        thn_akhir = int(params.get("tahun_akhir", 2023))
        if thn_awal > thn_akhir:
            raise ValueError("Tahun awal tidak boleh lebih besar dari tahun akhir.")
        hasil_files, rekap = _run_gabung_impl(
            source_key=params.get("source_folder", "dataset_hujan"),
            files_selected=params.get("files"),
            tahun_awal=thn_awal,
            tahun_akhir=thn_akhir,
            target_data_dir=HASIL_GABUNGAN_DIR,
            emit=on_progress,
            check_cancel=_check_cancel,
            register_cleanup=register_cleanup,
        )
        on_progress(100.0, "Cek Data Kosong", f"Berhasil menggabungkan {len(hasil_files)} file.")
        return {
            "scope": "hujan",
            "mode": "gabung",
            "files": [f.name for f in hasil_files],
            "rekap": rekap,
            "output_dir": str(HASIL_GABUNGAN_DIR),
        }

    if mode == "cek":
        rekap = _run_cek_impl(
            source_key=params.get("source_folder", "gabungan"),
            files_selected=params.get("files"),
            emit=on_progress,
            check_cancel=_check_cancel,
        )
        on_progress(100.0, "Cek Data Kosong", f"Pengecekan selesai ({len(rekap)} baris rekap tahunan).")
        return {
            "scope": "hujan",
            "mode": "cek",
            "rekap": rekap,
            "output_dir": str(HASIL_GABUNGAN_DIR),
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
        )
        res["mode"] = "full"
        res["gabung_files"] = [f.name for f in hasil_files]
        res["rekap_count"] = len(rekap)
        return res

    raise ValueError(f"Mode hujan tidak dikenal: {mode}")
