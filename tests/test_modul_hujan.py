"""
Tes mandiri untuk Modul 1 - Analisis Curah Hujan & Heatmap 2 Versi.
Menghitung ulang keempat uji secara independen (numpy/scipy) dengan toleransi 1e-9,
menguji kasus tepi, serta memvalidasi heatmap, Excel, PDF, dan PPT.
"""

from __future__ import annotations

import calendar
import math
import re
import sys
import tempfile
import zlib
from pathlib import Path

import numpy as np
import openpyxl
import pandas as pd
from pptx import Presentation
from scipy import stats

PROJECT_ROOT = Path(__file__).resolve().parent.parent
HUJAN_DIR = PROJECT_ROOT / "hujan"
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(HUJAN_DIR) not in sys.path:
    sys.path.insert(0, str(HUJAN_DIR))

import config as hujan_config  # noqa: E402
from src.io_loader import muat_data_mentah_pos  # noqa: E402
from src.plots import (  # noqa: E402
    hitung_matriks_heatmap_pipeline,
    plot_heatmap_dua_panel,
    plot_heatmap_selisih,
)
from src.stats_tests import (  # noqa: E402
    jalankan_semua_uji_modul1,
    uji_independensi_box_jenkins_modul1,
    uji_outlier_wrc_1981,
    uji_stabilitas_f_t_modul1,
    uji_trend_spearman_modul1,
)
from app.services_hujan import _run_analisis_10_tahap_impl  # noqa: E402


def test_kn_wrc_dan_nilai_tetap():
    # Nilai tetap dari Tabel 3.1
    kn25, st25 = hujan_config.get_kn_wrc(25)
    assert st25 == "ok"
    assert abs(kn25 - 2.486) < 1e-9

    kn51, st51 = hujan_config.get_kn_wrc(51)
    assert st51 == "interpolasi"
    assert abs(kn51 - 2.7752) < 1e-9

    # n < 10 dan n > 140
    assert hujan_config.get_kn_wrc(9) == (None, "kurang_dari_10")
    assert hujan_config.get_kn_wrc(141) == (None, "di_luar_tabel")

    # Batas independensi n = 20
    s20 = pd.Series(np.linspace(80.0, 150.0, 20), index=range(2001, 2021))
    ind20 = uji_independensi_box_jenkins_modul1(s20)
    assert abs(ind20["L"] - (-0.4903)) < 1e-4
    assert abs(ind20["U"] - 0.3850) < 1e-4
    l_exact = (-1.0 - 1.96 * math.sqrt(18)) / 19.0
    u_exact = (-1.0 + 1.96 * math.sqrt(18)) / 19.0
    assert abs(ind20["L"] - l_exact) < 1e-9
    assert abs(ind20["U"] - u_exact) < 1e-9


def test_perhitungan_independen_toleransi_1e9():
    # Seri 25 tahun sintetis dengan 1 nilai kembar & 1 outlier atas potensial
    vals = [
        82.4, 95.1, 74.0, 110.5, 88.2, 102.0, 91.5, 88.2, 120.4, 79.3,
        105.6, 98.1, 84.7, 115.2, 90.0, 101.3, 87.5, 93.8, 108.4, 96.2,
        85.9, 112.0, 99.4, 89.1, 104.5,
    ]
    tahun = list(range(2000, 2025))
    s = pd.Series(vals, index=tahun, dtype=float)

    # 1. Outlier WRC independen
    res_out = uji_outlier_wrc_1981(s)
    y = np.log10(np.array(vals))
    ybar = float(np.mean(y))
    sy = float(np.std(y, ddof=1))
    cs = float(stats.skew(y, bias=False))
    kn = 2.486
    yh = ybar + kn * sy
    yl = ybar - kn * sy
    assert abs(res_out["ybar"] - ybar) < 1e-9
    assert abs(res_out["Sy"] - sy) < 1e-9
    assert abs(res_out["Cs"] - cs) < 1e-9
    assert abs(res_out["Kn"] - kn) < 1e-9
    assert abs(res_out["Y_H"] - yh) < 1e-9
    assert abs(res_out["Y_L"] - yl) < 1e-9
    assert abs(res_out["batas_atas_mm"] - (10 ** yh)) < 1e-9
    assert abs(res_out["batas_bawah_mm"] - (10 ** yl)) < 1e-9

    # 2. Trend Spearman independen
    res_tr = uji_trend_spearman_modul1(s, alpha=0.05)
    n = len(vals)
    ky = np.arange(1, n + 1, dtype=float)
    kx = stats.rankdata(np.array(vals), method="average")
    di = kx - ky
    rsp_ind = 1.0 - (6.0 * np.sum(di ** 2)) / (n * (n ** 2 - 1))
    v = n - 2
    tt_ind = rsp_ind * math.sqrt(v / (1.0 - rsp_ind ** 2))
    t_low = stats.t.ppf(0.025, v)
    t_high = stats.t.ppf(0.975, v)
    assert abs(res_tr["Rsp"] - rsp_ind) < 1e-9
    assert abs(res_tr["tt"] - tt_ind) < 1e-9
    assert abs(res_tr["t_kritis_bawah"] - t_low) < 1e-9
    assert abs(res_tr["t_kritis_atas"] - t_high) < 1e-9

    # 3. Stabilitas F & t independen (n = 25 ganjil -> n1=12, n2=13; Ft = s_besar^2 / s_kecil^2 >= 1)
    res_st = uji_stabilitas_f_t_modul1(s, alpha=0.05)
    n1 = n // 2
    n2 = n - n1
    g1, g2 = np.array(vals[:n1]), np.array(vals[n1:])
    s1 = math.sqrt((np.sum(g1 ** 2) - (np.sum(g1) ** 2) / n1) / (n1 - 1))
    s2 = math.sqrt((np.sum(g2 ** 2) - (np.sum(g2) ** 2) / n2) / (n2 - 1))
    ft_ind = max(s1 ** 2, s2 ** 2) / min(s1 ** 2, s2 ** 2)
    v1_ind, v2_ind = (n1 - 1, n2 - 1) if (s1 ** 2) >= (s2 ** 2) else (n2 - 1, n1 - 1)
    f975_ind = stats.f.ppf(0.975, v1_ind, v2_ind)
    sp2 = ((n1 - 1) * (s1 ** 2) + (n2 - 1) * (s2 ** 2)) / (n1 + n2 - 2)
    tt_st_ind = (np.mean(g1) - np.mean(g2)) / math.sqrt(sp2 * (1.0 / n1 + 1.0 / n2))
    assert res_st["n1"] == n1 and res_st["n2"] == n2
    assert res_st["Ft"] >= 1.0
    assert abs(res_st["Ft"] - ft_ind) < 1e-9
    assert abs(res_st["F_kritis_975"] - f975_ind) < 1e-9
    assert abs(res_st["tt"] - tt_st_ind) < 1e-9

    # Uji juga kasus dibalik ketika varians bagian 2 > bagian 1
    s_rev = pd.Series(list(g2) + list(g1), index=tahun[: len(g2) + len(g1)], dtype=float)
    res_st_rev = uji_stabilitas_f_t_modul1(s_rev, alpha=0.05)
    assert res_st_rev["Ft"] >= 1.0

    # 4. Independensi Box-Jenkins independen
    res_ind = uji_independensi_box_jenkins_modul1(s)
    x = np.array(vals)
    xb = np.mean(x)
    r1_ind = np.sum((x[:-1] - xb) * (x[1:] - xb)) / np.sum((x - xb) ** 2)
    l_ind = (-1.0 - 1.96 * math.sqrt(n - 2)) / (n - 1)
    u_ind = (-1.0 + 1.96 * math.sqrt(n - 2)) / (n - 1)
    assert abs(res_ind["r1"] - r1_ind) < 1e-9
    assert abs(res_ind["L"] - l_ind) < 1e-9
    assert abs(res_ind["U"] - u_ind) < 1e-9


def test_kasus_tepi():
    # Seri naik murni -> Rsp = 1 aman tanpa crash
    s_naik = pd.Series(np.arange(60.0, 80.0), index=range(2001, 2021))
    r_naik = uji_trend_spearman_modul1(s_naik)
    assert r_naik["valid"] is True and r_naik["ada_trend"] is True

    # n < 10 -> peringatan uji outlier tidak dapat dijalankan
    s9 = pd.Series([80.0 + i for i in range(9)], index=range(2015, 2024))
    r9 = uji_outlier_wrc_1981(s9)
    assert r9["valid"] is False
    assert "uji outlier tidak dapat dijalankan" in r9["peringatan"].lower()

    # Seri konstan (varians nol)
    s_const = pd.Series([100.0] * 12, index=range(2010, 2022))
    assert uji_outlier_wrc_1981(s_const)["valid"] is False
    assert uji_stabilitas_f_t_modul1(s_const)["valid"] is True
    assert uji_independensi_box_jenkins_modul1(s_const)["r1"] == 0.0

    # Semua HHMT < 50 mm
    idx = pd.date_range("2015-01-01", "2024-12-31", freq="D")
    df_low = pd.DataFrame({"PosA": 10.0}, index=idx)
    res_low = jalankan_semua_uji_modul1(df_low, "PosA")
    assert res_low["n_awal"] == 0
    assert len(res_low["df_tahun_dibuang"]) == 10

    # Pos 1 tahun & pos kosong semua -> heatmap tidak error
    idx1 = pd.date_range("2020-01-01", "2020-12-31", freq="D")
    df_empty = pd.DataFrame({"PosKosong": np.nan}, index=idx1)
    hm = hitung_matriks_heatmap_pipeline(df_empty, "PosKosong")
    assert hm["matriks_kelengkapan"].loc[2020, "Jan"] == 0.0
    assert pd.isna(hm["matriks_total"].loc[2020, "Jan"])
    with tempfile.TemporaryDirectory() as tmp:
        p_out = Path(tmp) / "hm_empty.png"
        plot_heatmap_dua_panel(hm["matriks_kelengkapan"], hm["matriks_total"], "PosKosong", "pipeline", p_out, 100.0)
        assert p_out.exists()


def test_heatmap_sentinel_dan_bersih():
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        raw_dir = tmp_dir / "raw"
        raw_dir.mkdir()
        # Buat file tabular mentah 2020 dengan 3 sentinel (-999, 9999, -) di Jan & 1 duplikat tanggal
        dates = list(pd.date_range("2020-01-01", "2020-02-29", freq="D"))
        vals = [10.0] * len(dates)
        vals[0] = -999
        vals[1] = 9999
        vals[2] = "-"
        # Tambah baris duplikat untuk 2020-01-05 (nilai 5.0)
        dates.append(pd.Timestamp("2020-01-05"))
        vals.append(5.0)
        pd.DataFrame({"tanggal": dates, "curah hujan (mm)": vals}).to_excel(raw_dir / "PosUji.xlsx", index=False)

        res_a = muat_data_mentah_pos("PosUji", raw_dir, raw_dir, "2020-01-01", "2020-02-29")
        assert res_a["total_sentinel"] == 3
        assert res_a["duplikat_tanggal_count"] == 1
        assert res_a["matriks_sentinel"].loc[2020, "Jan"] == 3
        # Penyebut Jan = 31; valid unik = 31 - 3 = 28 hari -> 28/31*100 = 90.3%
        assert abs(res_a["matriks_kelengkapan"].loc[2020, "Jan"] - round(28 / 31 * 100.0, 1)) < 1e-9

        # Data bersih -> selisih tidak digambar
        mat_kel = pd.DataFrame(100.0, index=[2020], columns=["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"])
        mat_tot = pd.DataFrame(50.0, index=[2020], columns=mat_kel.columns)
        sel = plot_heatmap_selisih(mat_kel, mat_tot, mat_kel, mat_tot, "PosBersih", tmp_dir / "selisih.png")
        assert sel["ada_selisih"] is False
        assert sel["path"] is None
        assert "Tidak ada perubahan akibat pipeline" in sel["pesan"]


def test_citanduy_integrasi_dan_konsistensi():
    gabungan_dir = PROJECT_ROOT / "hasil" / "gabungan"
    if not gabungan_dir.exists() or not list(gabungan_dir.glob("*.xlsx")):
        return  # Lewati jika data Citanduy tidak ada

    with tempfile.TemporaryDirectory() as tmp:
        proc_dir = Path(tmp) / "Validasi_Citanduy"
        res = _run_analisis_10_tahap_impl(
            data_dir=gabungan_dir,
            proc_dir=proc_dir,
            nama_proses_asli="Validasi Citanduy",
            wilayah="DAS Citanduy",
            instansi="Balai Teknik Bendungan",
            pos_utama_in="Ciamis",
            pos_pembanding_in=["Cineam", "Danasari", "Gunung Putri", "Janggala", "Sidamulih"],
            period_mode="best10",
            start_date_in=None,
            end_date_in=None,
            buat_ppt=True,
            manual_coords=None,
            emit=lambda *args: None,
            check_cancel=lambda: None,
            register_cleanup=None,
        )

        grafik_dir = proc_dir / "grafik"
        assert not (grafik_dir / "grafik_heatmap_pos_utama.png").exists(), "File heatmap lama duplikat tidak boleh dibuat"
        assert (grafik_dir / "grafik_heatmap_pos_utama_mentah.png").exists()
        assert (grafik_dir / "grafik_heatmap_pos_utama_pipeline.png").exists()

        excel_path = proc_dir / "excel" / res["excel_filename"]
        pdf_path = proc_dir / "laporan" / res["pdf_filename"]
        ppt_path = proc_dir / "presentasi" / res["ppt_filename"]

        # Cek Excel sheets & konsistensi matriks Heatmap Data + tidak ada NaN/inf teks
        wb = openpyxl.load_workbook(excel_path)
        assert "Uji Modul 1" in wb.sheetnames
        assert "Heatmap Data" in wb.sheetnames
        assert "Matriks_Jarak_Antar_Pos" in wb.sheetnames
        ws_rekap = wb["Rekap_Uji_Statistik"]
        for row in ws_rekap.iter_rows(values_only=True):
            for cell_v in row:
                if isinstance(cell_v, str):
                    assert "nan" not in cell_v.lower() and "inf" not in cell_v.lower(), f"Nilai tak valid di Rekap_Uji_Statistik: {cell_v}"
        wb.close()

        # Cek PDF: tangkap seluruh teks Paragraph dan Image yang dirender oleh report_pdf
        import src.report_pdf as rpdf  # noqa: E402
        captured_paragraphs: list[str] = []
        captured_images: list[str] = []
        orig_para = rpdf.Paragraph
        orig_img = rpdf.Image

        def spy_para(text, *args, **kwargs):
            captured_paragraphs.append(str(text))
            return orig_para(text, *args, **kwargs)

        def spy_img(filename, *args, **kwargs):
            captured_images.append(str(filename))
            return orig_img(filename, *args, **kwargs)

        rpdf.Paragraph = spy_para
        rpdf.Image = spy_img
        try:
            proc_dir2 = Path(tmp) / "Validasi_Citanduy_Spy"
            res2 = _run_analisis_10_tahap_impl(
                data_dir=gabungan_dir,
                proc_dir=proc_dir2,
                nama_proses_asli="Validasi Citanduy Spy",
                wilayah="DAS Citanduy",
                instansi="Balai Teknik Bendungan",
                pos_utama_in="Ciamis",
                pos_pembanding_in=["Cineam", "Danasari"],
                period_mode="best10",
                start_date_in=None,
                end_date_in=None,
                buat_ppt=False,
                manual_coords=None,
                emit=lambda *args: None,
                check_cancel=lambda: None,
                register_cleanup=None,
            )
        finally:
            rpdf.Paragraph = orig_para
            rpdf.Image = orig_img

        full_pdf_text = "\n".join(captured_paragraphs)
        assert "$" not in full_pdf_text, "Simbol '$' ditemukan di PDF"
        assert "**" not in full_pdf_text, "Simbol '**' ditemukan di PDF"

        idx_lampiran = full_pdf_text.find("LAMPIRAN: UJI TAMBAHAN")
        assert idx_lampiran != -1, "Bagian Lampiran Uji Tambahan tidak ditemukan di PDF"
        before_lampiran = full_pdf_text[:idx_lampiran]
        for kw in ("Grubbs", "Mann-Kendall", "Soewarno"):
            assert kw not in before_lampiran, f"Kata '{kw}' bocor sebelum bagian Uji Tambahan di PDF"

        # Cek tidak ada PNG duplikat di PDF dan kedua heatmap ada di PDF
        assert len(captured_images) == len(set(captured_images)), "Ditemukan PNG duplikat di PDF!"
        img_names_pdf = {Path(p).name for p in captured_images}
        assert "grafik_heatmap_pos_utama_mentah.png" in img_names_pdf
        assert "grafik_heatmap_pos_utama_pipeline.png" in img_names_pdf
        assert "grafik_heatmap_pos_utama.png" not in img_names_pdf

        # Cek PPT: tidak ada gambar duplikat pada slide yang sama, dan selain heatmap_mentah/pipeline
        # (yang memang tampil di slide perbandingan + slide besar), tidak ada PNG duplikat antar slide.
        prs = Presentation(ppt_path)
        assert len(prs.slides) >= 20
        allowed_twice = {
            hash((grafik_dir / "grafik_heatmap_pos_utama_mentah.png").read_bytes()),
            hash((grafik_dir / "grafik_heatmap_pos_utama_pipeline.png").read_bytes()),
        }
        seen_hashes: dict[int, int] = {}
        for sl in prs.slides:
            slide_hashes = []
            for sh in sl.shapes:
                if sh.shape_type == 13:  # PICTURE
                    h = hash(sh.image.blob)
                    slide_hashes.append(h)
                    seen_hashes[h] = seen_hashes.get(h, 0) + 1
            assert len(slide_hashes) == len(set(slide_hashes)), "Ditemukan PNG duplikat dalam satu slide PPTX!"
        for h, cnt in seen_hashes.items():
            max_ok = 2 if h in allowed_twice else 1
            assert cnt <= max_ok, f"Ditemukan PNG duplikat berlebih ({cnt}x) di PPTX!"

        # Cek setiap slide '3. Analisis HHMT Tahunan' (Kelompok 1 & Kelompok 2) wajib memuat Pos Utama ('Ciamis')
        hhmt_slides = []
        for sl in prs.slides:
            texts = [sh.text for sh in sl.shapes if sh.has_text_frame]
            joined = "\n".join(texts)
            if "3. Analisis HHMT Tahunan" in joined:
                hhmt_slides.append(joined)
        assert len(hhmt_slides) >= 2, f"Harusnya minimal 2 slide kelompok HHMT untuk 5 pembanding, didapat {len(hhmt_slides)}"
        for idx_s, txt_s in enumerate(hhmt_slides, start=1):
            assert "Ciamis" in txt_s and "(Pos Target)" in txt_s, f"Kelompok HHMT ke-{idx_s} tidak menyertakan Pos Utama!"


def test_geo_das_dan_matriks_semua_pasangan():
    from src.geo import haversine_km, hitung_matriks_jarak, parse_koordinat_teks
    from app.services_hujan import list_das_folders

    # 1. Konversi DMS ke desimal (LS/BB negatif, koma desimal, pemisah '-')
    p1 = parse_koordinat_teks("7 23 35,97 LS - 108 25 31.26 BT")
    assert p1["lat"] is not None and p1["lon"] is not None
    assert abs(p1["lat"] - (-(7 + 23 / 60.0 + 35.97 / 3600.0))) < 1e-5
    assert abs(p1["lon"] - (108 + 25 / 60.0 + 31.26 / 3600.0)) < 1e-5

    p_bb = parse_koordinat_teks("1 15 0 LU - 95 30 0 BB")
    assert p_bb["lat"] > 0 and p_bb["lon"] < 0

    # 2. Nilai Haversine dibandingkan dengan perhitungan independen (toleransi 1e-9)
    lat1, lon1 = -7.393325, 108.425350
    lat2, lon2 = -7.327500, 108.353611
    d_proj = haversine_km(lat1, lon1, lat2, lon2)
    r_km = 6371.0088
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    a = math.sin(math.radians(lat2 - lat1) / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    d_ind = 2.0 * r_km * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    assert abs(d_proj - d_ind) < 1e-9

    # 3. Matriks semua pasangan: n = 5 -> C(5,2) = 10 pasangan, simetris, diagonal 0
    coords_5 = [
        {"pos": "Pos1", "lat": -7.30, "lon": 108.30},
        {"pos": "Pos2", "lat": -7.35, "lon": 108.40},
        {"pos": "Pos3", "lat": -7.40, "lon": 108.35},
        {"pos": "Pos4", "lat": -7.25, "lon": 108.45},
        {"pos": "Pos5", "lat": -7.45, "lon": 108.50},
    ]
    jres = hitung_matriks_jarak(coords_5, "Pos1")
    assert len(jres["pairs"]) == 5 * 4 // 2
    mat = jres["df_matriks"].to_numpy()
    assert mat.shape == (5, 5)
    assert np.allclose(np.diag(mat), 0.0)
    assert np.allclose(mat, mat.T)

    # 4. Deteksi folder DAS
    das_folders = list_das_folders()
    das_names = [d["name"] for d in das_folders]
    assert "Citanduy" in das_names, f"Folder DAS 'Citanduy' tidak terdeteksi: {das_names}"


if __name__ == "__main__":
    test_kn_wrc_dan_nilai_tetap()
    test_perhitungan_independen_toleransi_1e9()
    test_kasus_tepi()
    test_heatmap_sentinel_dan_bersih()
    test_geo_das_dan_matriks_semua_pasangan()
    test_citanduy_integrasi_dan_konsistensi()
    print("SEMUA UJI VALIDASI MODUL 1, HEATMAP, DAS & GEO LOLOS!")
