"""
Modul ekspor hasil analisis kualitas curah hujan ke presentasi PowerPoint (.pptx)
16:9 bertema kuning-biru (Stitch), mencakup 11 poin wajib berurutan, tabel HHMT per pos,
tabel HHMB bulanan pos target (kuning pudar = duplikat, merah pudar = melebihi SNI/batas),
speaker notes, dan pemeriksaan geometri.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd
from PIL import Image as PILImage
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt
import config

# Palet warna kuning-biru konsisten dengan desain Stitch
COLOR_NAVY = RGBColor(0x1E, 0x3A, 0x8A)     # #1E3A8A
COLOR_YELLOW = RGBColor(0xFA, 0xCC, 0x15)   # #FACC15
COLOR_BG = RGBColor(0xFA, 0xF8, 0xFF)       # #FAF8FF
COLOR_TEXT = RGBColor(0x13, 0x1B, 0x2E)     # #131B2E
COLOR_MUTED = RGBColor(0x44, 0x46, 0x51)    # #444651
COLOR_WHITE = RGBColor(0xFF, 0xFF, 0xFF)
COLOR_ROW_ALT = RGBColor(0xEA, 0xED, 0xFF)  # #EAEDFF

SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)
FONT_NAME = "Calibri"


def _hex_to_rgb(hex_str: str) -> Optional[RGBColor]:
    h = (hex_str or "").strip().lstrip("#")
    if len(h) != 6:
        return None
    try:
        return RGBColor(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except ValueError:
        return None


def _set_bg(slide, color: RGBColor) -> None:
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def _add_header_and_footer(
    slide,
    title: str,
    subtitle: str,
    nama_proses: str,
    tanggal_str: str,
    slide_num: int,
) -> None:
    _set_bg(slide, COLOR_BG)
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), SLIDE_W, Inches(0.95))
    bar.fill.solid()
    bar.fill.fore_color.rgb = COLOR_NAVY
    bar.line.fill.background()

    accent = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0.95), SLIDE_W, Inches(0.06))
    accent.fill.solid()
    accent.fill.fore_color.rgb = COLOR_YELLOW
    accent.line.fill.background()

    tb = slide.shapes.add_textbox(Inches(0.5), Inches(0.12), Inches(12.3), Inches(0.75))
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = title
    p.font.name = FONT_NAME
    p.font.size = Pt(22)
    p.font.bold = True
    p.font.color.rgb = COLOR_WHITE

    if subtitle:
        p2 = tf.add_paragraph()
        p2.text = subtitle
        p2.font.name = FONT_NAME
        p2.font.size = Pt(12)
        p2.font.color.rgb = COLOR_YELLOW

    ft = slide.shapes.add_textbox(Inches(0.5), Inches(7.08), Inches(10.5), Inches(0.32))
    p_ft = ft.text_frame.paragraphs[0]
    p_ft.text = f"{nama_proses}  |  {tanggal_str}"
    p_ft.font.name = FONT_NAME
    p_ft.font.size = Pt(10)
    p_ft.font.color.rgb = COLOR_MUTED

    pg = slide.shapes.add_textbox(Inches(11.5), Inches(7.08), Inches(1.3), Inches(0.32))
    p_pg = pg.text_frame.paragraphs[0]
    p_pg.alignment = PP_ALIGN.RIGHT
    p_pg.text = f"Hal. {slide_num}"
    p_pg.font.name = FONT_NAME
    p_pg.font.size = Pt(10)
    p_pg.font.bold = True
    p_pg.font.color.rgb = COLOR_NAVY


def _set_notes(slide, notes_text: str) -> None:
    slide.notes_slide.notes_text_frame.text = notes_text


def _add_bullets(slide, left: float, top: float, width: float, height: float, bullets: List[str], font_pt: int = 14) -> None:
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    for idx, b in enumerate(bullets[:6]):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.text = f"• {b}"
        p.font.name = FONT_NAME
        p.font.size = Pt(font_pt)
        p.font.color.rgb = COLOR_TEXT
        p.space_after = Pt(8)


def _add_image_fit(slide, img_path: Path, left: float, top: float, max_w: float, max_h: float) -> None:
    with PILImage.open(img_path) as im:
        w_px, h_px = im.size
    ratio = w_px / max(h_px, 1)
    box_ratio = max_w / max(max_h, 0.01)
    if ratio > box_ratio:
        w = max_w
        h = max_w / ratio
    else:
        h = max_h
        w = max_h * ratio
    x = left + (max_w - w) / 2.0
    y = top + (max_h - h) / 2.0
    slide.shapes.add_picture(str(img_path), Inches(x), Inches(y), width=Inches(w), height=Inches(h))


def _add_table_chunk(
    slide,
    df: pd.DataFrame,
    left: float,
    top: float,
    width: float,
    row_h: float = 0.34,
    font_pt: int = 11,
    row_colors: Optional[List[Optional[str]]] = None,
) -> None:
    n_rows = len(df) + 1
    n_cols = len(df.columns)
    tbl_shape = slide.shapes.add_table(
        n_rows, n_cols, Inches(left), Inches(top), Inches(width), Inches(min(n_rows * row_h, 5.65))
    )
    tbl = tbl_shape.table
    col_w = Inches(width / max(n_cols, 1))
    for c in range(n_cols):
        tbl.columns[c].width = col_w

    for c_idx, col_name in enumerate(df.columns):
        cell = tbl.cell(0, c_idx)
        cell.fill.solid()
        cell.fill.fore_color.rgb = COLOR_NAVY
        p = cell.text_frame.paragraphs[0]
        p.text = str(col_name)[:32]
        p.font.name = FONT_NAME
        p.font.size = Pt(max(11, font_pt))
        p.font.bold = True
        p.font.color.rgb = COLOR_WHITE

    for r_idx, (_, row) in enumerate(df.iterrows(), start=1):
        custom_rgb = None
        if row_colors and (r_idx - 1) < len(row_colors):
            hx = row_colors[r_idx - 1]
            if hx and hx.upper() != "#FFFFFF":
                custom_rgb = _hex_to_rgb(hx)
        bg = custom_rgb or (COLOR_ROW_ALT if r_idx % 2 == 0 else COLOR_WHITE)
        for c_idx, val in enumerate(row):
            cell = tbl.cell(r_idx, c_idx)
            cell.fill.solid()
            cell.fill.fore_color.rgb = bg
            p = cell.text_frame.paragraphs[0]
            p.text = "-" if pd.isna(val) else str(val)[:42]
            p.font.name = FONT_NAME
            p.font.size = Pt(max(11, font_pt))
            p.font.color.rgb = COLOR_TEXT


def _get_max_spearman_bulanan(df_spearman_pos: pd.DataFrame) -> Optional[float]:
    if df_spearman_pos is None or df_spearman_pos.empty:
        return None
    sub = df_spearman_pos
    if "Varian Data" in sub.columns:
        bul = sub[sub["Varian Data"].astype(str).str.contains("Bulanan Mentah", case=False, na=False)]
        if not bul.empty:
            sub = bul
    for col_cand in ("Koefisien Rho", "r Bulanan", "Rho"):
        if col_cand in sub.columns:
            vals = pd.to_numeric(sub[col_cand], errors="coerce").dropna()
            if not vals.empty:
                return float(vals.max())
    return None


def _interpretasi_grafik(
    key: str,
    pos_utama: str,
    skor_info: Dict[str, Any],
    dmc_dict: Dict[str, Any],
    raps_dict: Dict[str, Any],
    df_spearman_pos: pd.DataFrame,
) -> str:
    if key == "deret_bulanan":
        return f"Deret waktu hujan bulanan menunjukkan fluktuasi musiman untuk {pos_utama} dan pos pembanding sepanjang periode 10 tahun."
    if key == "klimatologi":
        return f"Pola klimatologi bulanan memperlihatkan kesesuaian musim hujan dan kemarau antara {pos_utama} dengan pos pembandingnya."
    if key == "heatmap":
        return f"Peta panas bulanan membantu mengidentifikasi tahun atau bulan dengan curah hujan nol mencurigakan pada {pos_utama}."
    if key == "boxplot":
        return f"Diagram kotak memperlihatkan sebaran median, kuartil, dan nilai ekstrem curah hujan per bulan pada {pos_utama}."
    if key == "overlay":
        return f"Perbandingan tahunan menyoroti keselarasan tren antar pos pembanding sekitar terhadap {pos_utama}."
    if key == "matriks_korelasi":
        r_val = _get_max_spearman_bulanan(df_spearman_pos)
        r_txt = f"{r_val:.3f}" if r_val is not None else "tidak tersedia"
        return f"Matriks korelasi antar pos menunjukkan tingkat keterkaitan spasial dengan nilai korelasi bulanan tertinggi r = {r_txt}."
    if key == "scatter_regresi":
        return f"Sebaran regresi harian antara {pos_utama} dan pos pembanding mengindikasikan konsistensi respons kejadian hujan."
    if key == "hhmt_plot":
        return f"Deret waktu Hujan Harian Maksimum Tahunan (HHMT) memantau kejadian hujan ekstrem dan potensi duplikasi tahunan pada {pos_utama}."
    if key == "massa_ganda_rasio":
        return (
            f"Kurva Massa Ganda (Mass Curve) menghasilkan slope = {dmc_dict.get('slope_keseluruhan', '-')} "
            f"dengan R² = {dmc_dict.get('r2_tunggal', '-')} (p-value Chow = {dmc_dict.get('p_value_patah', 1.0):.4f})."
        )
    if key == "raps":
        st = "KONSISTEN" if raps_dict.get("konsisten") else "PERLU KOREKSI"
        return (
            f"Uji RAPS menghasilkan Q = {raps_dict.get('Q_stat')} (batas {raps_dict.get('Q_kritis')}) "
            f"dan R = {raps_dict.get('R_stat')} (batas {raps_dict.get('R_kritis')}) sehingga data berstatus {st}."
        )
    return f"Visualisasi hasil analisis hidrologi pada pos utama {pos_utama} (Skor Mutu: {skor_info.get('skor_total', '-')}/100)."


def _format_kelengkapan_dengan_persen(
    df_status_thn: pd.DataFrame,
    df_pct_hilang: Optional[pd.DataFrame],
) -> pd.DataFrame:
    if df_status_thn is None or df_status_thn.empty:
        return pd.DataFrame()
    df_out = df_status_thn.copy()
    if df_pct_hilang is not None and not df_pct_hilang.empty:
        for col in df_out.columns:
            if col not in df_pct_hilang.columns:
                continue
            new_vals = []
            for idx in df_out.index:
                st = str(df_out.loc[idx, col])
                try:
                    pct_hilang = float(df_pct_hilang.loc[idx, col])
                    pct_lengkap = max(0.0, min(100.0, 100.0 - pct_hilang))
                    new_vals.append(f"{st} ({pct_lengkap:.1f}%)")
                except Exception:
                    new_vals.append(st)
            df_out[col] = new_vals
    df_res = df_out.reset_index()
    if "index" in df_res.columns:
        df_res = df_res.rename(columns={"index": "Tahun"})
    return df_res


def susun_presentasi_pptx(
    pptx_path: Path,
    nama_proses: str,
    wilayah: str,
    instansi: str,
    pos_utama: str,
    pos_pembanding: List[str],
    rentang_diminta: str,
    skor_info: Dict[str, Any],
    tabel_skor: Any,
    df_status_thn: pd.DataFrame,
    df_hhmt: pd.DataFrame,
    df_rekap_uji: pd.DataFrame,
    res_spearman_tren: Dict[str, Any],
    res_independensi: Dict[str, Any],
    res_homogenitas: Dict[str, Any],
    raps_dict: Dict[str, Any],
    dmc_dict: Dict[str, Any],
    df_spearman_pos: pd.DataFrame,
    kesimpulan_naratif: str,
    grafik_paths: Dict[str, Path],
    geo_info: Optional[Dict[str, Any]] = None,
    output_files_list: Optional[List[str]] = None,
    df_pct_hilang: Optional[pd.DataFrame] = None,
    negatif_list: Optional[List[Dict[str, Any]]] = None,
    pola_run_list: Optional[List[Dict[str, Any]]] = None,
    pola_duplikat_pos: Optional[List[Dict[str, Any]]] = None,
    df_ekstrem: Optional[pd.DataFrame] = None,
    duplikat_list: Optional[List[Dict[str, Any]]] = None,
    outlier_summary: Optional[Dict[str, Any]] = None,
    df_hhmb: Optional[pd.DataFrame] = None,
    df_duplikat_bulanan_antar_pos: Optional[pd.DataFrame] = None,
    modul1_res: Optional[Dict[str, Any]] = None,
    heatmap_meta: Optional[Dict[str, Any]] = None,
    df_rekap_tambahan: Optional[pd.DataFrame] = None,
) -> Dict[str, Any]:
    """Menyusun file PPTX 16:9 siap presentasi dengan urutan 11 langkah audit yang runtut."""
    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H
    blank_layout = prs.slide_layouts[6]
    tgl_str = datetime.now().strftime("%Y-%m-%d")
    skipped_slides: List[str] = []
    slide_no = 0

    def _new_slide(title: str, subtitle: str = "", notes: str = ""):
        nonlocal slide_no
        slide_no += 1
        sl = prs.slides.add_slide(blank_layout)
        _add_header_and_footer(sl, title, subtitle, nama_proses, tgl_str, slide_no)
        if notes:
            _set_notes(sl, notes)
        return sl

    def _add_chart_slide(g_key: str, custom_title: str) -> None:
        g_path = grafik_paths.get(g_key)
        if not g_path or not Path(g_path).exists():
            return
        interp = _interpretasi_grafik(g_key, pos_utama, skor_info, dmc_dict, raps_dict, df_spearman_pos)
        sl_g = _new_slide(custom_title, pos_utama, interp)
        _add_image_fit(sl_g, Path(g_path), 0.7, 1.2, 11.9, 4.9)
        tb_i = sl_g.shapes.add_textbox(Inches(0.7), Inches(6.22), Inches(11.9), Inches(0.75))
        tb_i.text_frame.word_wrap = True
        p_i = tb_i.text_frame.paragraphs[0]
        p_i.text = interp
        p_i.font.name = FONT_NAME
        p_i.font.size = Pt(13)
        p_i.font.color.rgb = COLOR_TEXT

    # =========================================================================
    # PEMBUKA: JUDUL & RINGKASAN EKSEKUTIF
    # =========================================================================
    slide_no += 1
    sl1 = prs.slides.add_slide(blank_layout)
    _set_bg(sl1, COLOR_NAVY)
    accent1 = sl1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.7), Inches(1.35), Inches(1.4), Inches(0.1))
    accent1.fill.solid()
    accent1.fill.fore_color.rgb = COLOR_YELLOW
    accent1.line.fill.background()

    tb1 = sl1.shapes.add_textbox(Inches(0.7), Inches(1.7), Inches(11.8), Inches(3.8))
    tf1 = tb1.text_frame
    tf1.word_wrap = True
    p = tf1.paragraphs[0]
    p.text = "Laporan Analisis Kualitas & Konsistensi Curah Hujan"
    p.font.name = FONT_NAME
    p.font.size = Pt(34)
    p.font.bold = True
    p.font.color.rgb = COLOR_WHITE

    for txt, col, sz in (
        (f"Proses: {nama_proses}", COLOR_YELLOW, 20),
        (f"Wilayah / DAS: {wilayah}" + (f"  |  Instansi: {instansi}" if instansi else ""), COLOR_WHITE, 16),
        (f"Pos Utama: {pos_utama}  |  Periode: {rentang_diminta}  |  Tanggal: {tgl_str}", COLOR_ROW_ALT, 14),
    ):
        px = tf1.add_paragraph()
        px.text = txt
        px.font.name = FONT_NAME
        px.font.size = Pt(sz)
        px.font.color.rgb = col
        px.space_before = Pt(12)
    _set_notes(sl1, f"Slide pembuka untuk proses {nama_proses} pada pos utama {pos_utama} ({rentang_diminta}).")

    skor_total = skor_info.get("skor_total", "-")
    kategori = skor_info.get("kategori", "-")
    homog_status = res_homogenitas.get("klasifikasi") or res_homogenitas.get("ringkasan_status") or "-"
    sl2 = _new_slide(
        "Ringkasan Eksekutif",
        f"Skor Mutu Data: {skor_total}/100 ({kategori})",
        f"Skor keseluruhan {skor_total}/100 ({kategori}). Merangkum 11 aspek audit kualitas data curah hujan.",
    )
    box_s = sl2.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.6), Inches(1.35), Inches(3.4), Inches(1.8))
    box_s.fill.solid()
    box_s.fill.fore_color.rgb = COLOR_NAVY
    box_s.line.color.rgb = COLOR_YELLOW
    p_sc = box_s.text_frame.paragraphs[0]
    p_sc.alignment = PP_ALIGN.CENTER
    p_sc.text = f"{skor_total} / 100\n{kategori}"
    p_sc.font.name = FONT_NAME
    p_sc.font.size = Pt(24)
    p_sc.font.bold = True
    p_sc.font.color.rgb = COLOR_YELLOW

    m1_out = (modul1_res or {}).get("outlier", {})
    m1_tr = (modul1_res or {}).get("trend", {})
    m1_st = (modul1_res or {}).get("stabilitas", {})
    m1_ind = (modul1_res or {}).get("independensi", {})
    temuan = [
        f"Data Periode ({rentang_diminta}): Pos Utama {pos_utama} & {len(pos_pembanding)} pos pembanding.",
        f"Audit Negatif & Pola Sama: {len(negatif_list or [])} nilai negatif, {len(pola_run_list or [])} run identik.",
        f"Ekstrem & Duplikat: {len(df_ekstrem) if df_ekstrem is not None else 0} hari ekstrem, {len(duplikat_list or [])} duplikat tanggal.",
        f"Modul 1 (Outlier & Trend): {m1_out.get('kesimpulan', '-')} | {m1_tr.get('kesimpulan', '-')}",
        f"Modul 1 (Stabilitas & Independensi): F={m1_st.get('kesimpulan_f', homog_status)}, t={m1_st.get('kesimpulan_t', '-')}, {m1_ind.get('kesimpulan', res_independensi.get('kesimpulan', '-'))}",
    ]
    _add_bullets(sl2, 4.3, 1.35, 8.4, 5.2, temuan, font_pt=14)

    # =========================================================================
    # BAGIAN 1: DATA 10 TAHUN & KELENGKAPAN (BESERTA PERSENTASE)
    # =========================================================================
    sl3 = _new_slide(
        "1. Data 10 Tahun & Daftar Pos Pengamatan",
        f"Pos Utama: {pos_utama} | Pembanding: {len(pos_pembanding)} pos (min. 2 pos)",
        "Daftar pos utama dan pos pembanding sekitar beserta periode data 10 tahun yang dianalisis.",
    )
    df_pos_tbl = pd.DataFrame([
        {"Peran": "Pos Utama" if p == pos_utama else "Pos Pembanding", "Nama Pos": p, "Periode Data": rentang_diminta}
        for p in ([pos_utama] + pos_pembanding)
    ])
    _add_table_chunk(sl3, df_pos_tbl, 0.6, 1.35, 12.1, font_pt=13)

    df_kel_pct = _format_kelengkapan_dengan_persen(df_status_thn, df_pct_hilang)
    if not df_kel_pct.empty:
        sl_kel = _new_slide(
            "1. Kelengkapan Data Tahunan (Persentase Kelengkapan)",
            f"Periode: {rentang_diminta}",
            "Menampilkan status dan persentase kelengkapan data per tahun untuk seluruh pos.",
        )
        _add_table_chunk(sl_kel, df_kel_pct.head(12), 0.5, 1.3, 12.3, font_pt=11)

    hm_a = grafik_paths.get("heatmap_mentah")
    hm_b = grafik_paths.get("heatmap_pipeline")
    hm_sel = grafik_paths.get("heatmap_selisih")
    if hm_a and Path(hm_a).exists() and hm_b and Path(hm_b).exists():
        sl_hm_cmp = _new_slide(
            "1. Kelengkapan & Hujan Bulanan: Data Mentah vs Pipeline",
            f"Pos Utama: {pos_utama} | Skala warna sama (maks = {(heatmap_meta or {}).get('vmax_gabungan', '-')} mm)",
            "Perbandingan langsung data mentah (Versi A) dan data setelah pembersihan pipeline (Versi B).",
        )
        _add_image_fit(sl_hm_cmp, Path(hm_a), 0.4, 1.25, 6.1, 4.1)
        _add_image_fit(sl_hm_cmp, Path(hm_b), 6.8, 1.25, 6.1, 4.1)
        _add_bullets(sl_hm_cmp, 0.4, 5.45, 6.1, 1.5, [
            f"Versi A (Mentah): {(heatmap_meta or {}).get('ket_a', 'Sebelum pembersihan sentinel/kalender.')}"
        ], font_pt=11)
        _add_bullets(sl_hm_cmp, 6.8, 5.45, 6.1, 1.5, [
            f"Versi B (Pipeline): {(heatmap_meta or {}).get('ket_b', 'Setelah pembersihan pipeline.')}"
        ], font_pt=11)

        _add_chart_slide("heatmap_mentah", f"1. Heatmap Versi A: Data Mentah ({pos_utama})")
        _add_chart_slide("heatmap_pipeline", f"1. Heatmap Versi B: Setelah Pipeline ({pos_utama})")

        if hm_sel and Path(hm_sel).exists():
            _add_chart_slide("heatmap_selisih", f"1. Selisih Heatmap (Versi B - Versi A) — {pos_utama}")
        else:
            sel_msg = ((heatmap_meta or {}).get("selisih") or {}).get("pesan", "Tidak ada perubahan akibat pipeline.")
            sl_nosel = _new_slide(
                f"1. Selisih Heatmap (Versi B - Versi A) — {pos_utama}",
                "Pemeriksaan Perubahan Pipeline",
                sel_msg,
            )
            _add_bullets(sl_nosel, 0.8, 1.8, 11.7, 3.0, [sel_msg], font_pt=16)

    # =========================================================================
    # BAGIAN 2: AUDIT DATA NEGATIF & POLA SAMA
    # =========================================================================
    n_neg = len(negatif_list or [])
    n_run = len(pola_run_list or [])
    n_dup_pos = len(pola_duplikat_pos or [])
    sl_neg = _new_slide(
        "2. Pemeriksaan Data Negatif & Pola Nilai Sama",
        f"Pos Utama: {pos_utama}",
        "Hasil audit nilai curah hujan negatif (<0 mm), deret angka identik berulang, dan duplikasi nilai antar pos.",
    )
    _add_bullets(sl_neg, 0.7, 1.45, 11.9, 5.0, [
        f"Data Negatif (< 0 mm): ditemukan {n_neg} data negatif pada seluruh pos aktif.",
        f"Run Nilai Identik / Nol Berkepanjangan: ditemukan {n_run} kejadian run identik/nol tidak wajar.",
        f"Duplikasi Pola Antar Pos: ditemukan {n_dup_pos} indikasi kesamaan pola identik antar stasiun.",
        "Status Audit Fisik Dasar: " + ("BERSIH (tidak ada nilai negatif)" if n_neg == 0 else f"PERLU PERIKSA ({n_neg} nilai negatif)."),
    ], font_pt=16)

    # =========================================================================
    # BAGIAN 3: DATA EKSTREM, DUPLIKAT, TABEL HHMT PER POS & HHMB POS TARGET
    # =========================================================================
    n_ext = len(df_ekstrem) if df_ekstrem is not None else 0
    n_dup_tgl = len(duplikat_list or [])
    n_unver = (
        int(len(df_ekstrem[df_ekstrem["Keputusan"].astype(str).str.startswith("Perlu Verifikasi")]))
        if (df_ekstrem is not None and not df_ekstrem.empty and "Keputusan" in df_ekstrem.columns)
        else 0
    )
    sl_ext = _new_slide(
        "3. Pemeriksaan Data Ekstrem & Duplikat Tanggal",
        "Ambang Ekstrem Harian SNI / Fisik: > 150 mm/hari",
        "Hasil pemeriksaan kejadian hujan ekstrem harian beserta verifikasi silang terhadap pos pembanding dan duplikat tanggal.",
    )
    _add_bullets(sl_ext, 0.7, 1.4, 11.9, 2.2, [
        f"Total Kejadian Hujan Ekstrem (> 150 mm): {n_ext} hari.",
        f"Hasil Verifikasi Pos Pembanding: {n_ext - n_unver} kejadian terkonfirmasi/wajar, {n_unver} kejadian perlu verifikasi.",
        f"Duplikat Tanggal pada Deret Waktu: ditemukan {n_dup_tgl} entri tanggal ganda.",
    ], font_pt=15)
    if df_ekstrem is not None and not df_ekstrem.empty:
        _add_table_chunk(sl_ext, df_ekstrem.head(5), 0.6, 3.8, 12.1, font_pt=11)

    # Tabel HHMT Per Pos Hujan (Kolom: No | Tahun | HHMT (mm)) dengan warna Kuning Pudar (Duplikat) & Merah Pudar (Melebihi batas)
    if df_hhmt is not None and not df_hhmt.empty and "Pos Hujan" in df_hhmt.columns:
        pos_order = [pos_utama] + [p for p in pos_pembanding if p != pos_utama]
        for p_name in pos_order:
            sub_p = df_hhmt[df_hhmt["Pos Hujan"] == p_name].copy()
            if sub_p.empty:
                continue
            sub_p["No"] = range(1, len(sub_p) + 1)
            colors_p = sub_p["_warna_hex"].tolist() if "_warna_hex" in sub_p.columns else [None] * len(sub_p)
            cols_show = [c for c in ("No", "Tahun", "HHMT (mm)") if c in sub_p.columns]
            df_show_p = sub_p[cols_show].reset_index(drop=True)
            for start_r in range(0, len(df_show_p), 12):
                chunk = df_show_p.iloc[start_r : start_r + 12]
                chunk_colors = colors_p[start_r : start_r + 12]
                part_lbl = f" (Bagian {start_r // 12 + 1})" if len(df_show_p) > 12 else ""
                peran_lbl = "Pos Target" if p_name == pos_utama else "Pos Pembanding"
                sl_hp = _new_slide(
                    f"3. Analisis HHMT Tahunan - {p_name}{part_lbl}",
                    f"{peran_lbl} | Kuning pudar: duplikat | Merah pudar: melebihi batas SNI (>150 mm)",
                    f"Tabel HHMT tahunan untuk {p_name} (No, Tahun, HHMT mm) dengan penandaan duplikat dan nilai ekstrem.",
                )
                _add_table_chunk(sl_hp, chunk, 1.2, 1.35, 10.9, font_pt=12, row_colors=chunk_colors)

    # Pemeriksaan Data Harian Bulanan Pos Target (hanya tampilkan di PPT jika ada duplikat persis / melebihi SNI)
    df_hhmb_temuan = pd.DataFrame()
    if df_hhmb is not None and not df_hhmb.empty and "Keterangan" in df_hhmb.columns:
        ket_s = df_hhmb["Keterangan"].astype(str)
        mask_temuan = ket_s.str.contains("Duplikat|Melebihi batas", case=False, na=False)
        df_hhmb_temuan = df_hhmb[mask_temuan].copy()

    has_hhmb_temuan = not df_hhmb_temuan.empty
    has_antar_pos = df_duplikat_bulanan_antar_pos is not None and not df_duplikat_bulanan_antar_pos.empty

    if has_hhmb_temuan:
        colors_b = df_hhmb_temuan["_warna_hex"].tolist() if "_warna_hex" in df_hhmb_temuan.columns else [None] * len(df_hhmb_temuan)
        cols_b = [c for c in ("No", "Tahun", "Bulan", "HHMB (mm)", "Keterangan") if c in df_hhmb_temuan.columns]
        df_show_b = df_hhmb_temuan[cols_b].reset_index(drop=True)
        df_show_b["No"] = range(1, len(df_show_b) + 1)
        for start_r in range(0, len(df_show_b), 12):
            chunk = df_show_b.iloc[start_r : start_r + 12]
            chunk_colors = colors_b[start_r : start_r + 12]
            part_lbl = f" (Bagian {start_r // 12 + 1})" if len(df_show_b) > 12 else ""
            sl_hb = _new_slide(
                f"3. Duplikat Harian Bulanan & Ekstrem ({pos_utama}){part_lbl}",
                "Khusus Pos Target | Kuning pudar: data harian 1 bulan sama persis | Merah pudar: melebihi SNI (>150 mm)",
                f"Hanya menampilkan bulan pada pos target {pos_utama} yang data hariannya sama persis dengan bulan lain atau melebihi batas SNI.",
            )
            _add_table_chunk(sl_hb, chunk, 0.7, 1.3, 11.9, font_pt=11, row_colors=chunk_colors)

    if has_antar_pos:
        df_dap = df_duplikat_bulanan_antar_pos.copy()
        colors_d = df_dap["_warna_hex"].tolist() if "_warna_hex" in df_dap.columns else [None] * len(df_dap)
        cols_d = [
            c for c in (
                "No", "Tahun (Target)", "Bulan (Target)", "HHMB Target (mm)",
                "Pos Pembanding", "Tahun (Pembanding)", "Bulan (Pembanding)", "Keterangan",
            )
            if c in df_dap.columns
        ]
        df_show_d = df_dap[cols_d].reset_index(drop=True)
        df_show_d["No"] = range(1, len(df_show_d) + 1)
        for start_r in range(0, len(df_show_d), 12):
            chunk = df_show_d.iloc[start_r : start_r + 12]
            chunk_colors = colors_d[start_r : start_r + 12]
            part_lbl = f" (Bagian {start_r // 12 + 1})" if len(df_show_d) > 12 else ""
            sl_hd = _new_slide(
                f"3. Duplikat Harian Bulanan: {pos_utama} vs Pos Pembanding{part_lbl}",
                "Perbandingan data harian 1 bulan penuh antar Pos Target dan setiap Pos Pembanding",
                f"Daftar bulan pada {pos_utama} yang seluruh data hariannya sama persis dengan bulan pada pos pembanding.",
            )
            _add_table_chunk(sl_hd, chunk, 0.5, 1.3, 12.3, font_pt=10, row_colors=chunk_colors)

    if not has_hhmb_temuan or not has_antar_pos:
        bullets_kosong = []
        n_bln_cek = len(df_hhmb) if df_hhmb is not None else 0
        if not has_hhmb_temuan:
            bullets_kosong.append(
                f"Intra-Pos Target ({pos_utama}): Dari {n_bln_cek} bulan yang diperiksa hari demi hari, "
                "TIDAK ditemukan bulan dengan data harian sama persis (duplikat) maupun HHMB > 150 mm."
            )
        if not has_antar_pos:
            pb_str = ", ".join(pos_pembanding) if pos_pembanding else "-"
            bullets_kosong.append(
                f"Antar-Pos ({pos_utama} vs {pb_str}): TIDAK ditemukan bulan yang seluruh data hariannya "
                "sama persis antara Pos Target dan Pos Pembanding."
            )
        bullets_kosong.append(
            "Catatan: Rekap lengkap nilai HHMB per bulan untuk Pos Target tetap tersimpan di Excel (sheet HHMB_Pos_Utama)."
        )
        sl_clean = _new_slide(
            f"3. Pemeriksaan Duplikat Harian Bulanan ({pos_utama})",
            "Pengecekan kesamaan data harian per bulan (Intra-Pos Target & Antar-Pos Pembanding)",
            "Ringkasan pemeriksaan kesamaan data harian per bulan pada Pos Target dan perbandingannya dengan Pos Pembanding.",
        )
        _add_bullets(sl_clean, 0.8, 1.6, 11.7, 4.5, bullets_kosong, font_pt=15)

    _add_chart_slide("hhmt_plot", f"3. Grafik Deret Waktu HHMT - {pos_utama}")

    # =========================================================================
    # BAGIAN 4: GRAFIK HUJAN BULANAN
    # =========================================================================
    _add_chart_slide("deret_bulanan", "4. Grafik Hujan Bulanan (Deret Waktu)")
    _add_chart_slide("klimatologi", "4. Grafik Hujan Bulanan (Pola Klimatologi)")
    _add_chart_slide("boxplot", f"4. Grafik Hujan Bulanan (Boxplot {pos_utama})")

    # =========================================================================
    # BAGIAN 5: PERBANDINGAN DENGAN POS SEKITAR (MIN. 2 POS)
    # =========================================================================
    peta_path = (geo_info or {}).get("peta_paths", {}).get("peta_posisi_pos") or grafik_paths.get("peta_posisi_pos")
    haversine_notes = (
        "Rumus Haversine (R = 6371.0088 km): "
        "a = sin^2((lat2 - lat1)/2) + cos(lat1)*cos(lat2)*sin^2((lon2 - lon1)/2); "
        "d = 2 * R * atan2(sqrt(a), sqrt(1 - a)). "
        "Dihitung untuk seluruh C(n,2) = n*(n-1)/2 pasangan pos."
    )
    if geo_info and peta_path and Path(peta_path).exists():
        pairs_all = geo_info.get("pairs", [])
        sl_loc = _new_slide(
            "5. Diagram Jaringan & Peta Jarak Antar Semua Pos",
            f"Metode: {geo_info.get('metode', 'Haversine (R = 6371.0088 km)')} | {len(pairs_all)} pasangan",
            haversine_notes,
        )
        _add_image_fit(sl_loc, Path(peta_path), 0.45, 1.25, 7.6, 5.5)
        if pairs_all:
            df_pairs_show = pd.DataFrame([
                {"Pasangan": f"{p['pos_1']} - {p['pos_2']}", "Jarak (km)": f"{float(p['jarak_km']):.2f}"}
                for p in pairs_all[:12]
            ])
            _add_table_chunk(sl_loc, df_pairs_show, 8.2, 1.35, 4.7, font_pt=10)

        df_mat = geo_info.get("df_matriks")
        if df_mat is not None and not df_mat.empty:
            df_mat_disp = df_mat.copy()
            for col_m in df_mat_disp.columns:
                df_mat_disp[col_m] = df_mat_disp[col_m].map(lambda v: f"{float(v):.2f}")
            df_mat_disp = df_mat_disp.reset_index().rename(columns={"index": "Pos Hujan"})
            sl_mat = _new_slide(
                f"5. Matriks Jarak Antar Semua Pos ({len(df_mat)} x {len(df_mat)}, km)",
                f"Simetris | Diagonal = 0.00 km | Total {len(pairs_all)} pasangan C(n,2)",
                haversine_notes,
            )
            _add_table_chunk(sl_mat, df_mat_disp, 0.5, 1.35, 12.3, font_pt=10)
    else:
        skipped_slides.append("Lokasi Pos (koordinat valid < 2 pos)")

    _add_chart_slide("overlay", "5. Perbandingan Tahunan dengan Pos Sekitar (Overlay)")
    _add_chart_slide("scatter_regresi", "5. Perbandingan Harian dengan Pos Sekitar (Scatter Regresi)")
    _add_chart_slide("jarak_vs_korelasi", "5. Hubungan Jarak vs Korelasi Spearman (Indikatif)")

    # =========================================================================
    # BAGIAN 6: MASS CURVE
    # =========================================================================
    _add_chart_slide("massa_ganda_rasio", "6. Mass Curve (Kurva Massa Ganda & Rasio)")

    # =========================================================================
    # BAGIAN 7: KORELASI ANTAR POS & UJI TREND SPEARMAN (MODUL 1)
    # =========================================================================
    _add_chart_slide("matriks_korelasi", "7. Matriks Korelasi Antar Pos (Spearman)")

    r_max_bul = _get_max_spearman_bulanan(df_spearman_pos)
    sl_sp = _new_slide(
        "7. Korelasi Antar Pos Sekitar (Spearman)",
        f"Korelasi Bulanan Tertinggi r = {r_max_bul:.3f}" if r_max_bul is not None else pos_utama,
        "Hasil uji korelasi Spearman antar pos sekitar (Bulanan Mentah, Anomali Bulanan, Total Tahunan).",
    )
    if df_spearman_pos is not None and not df_spearman_pos.empty:
        _add_table_chunk(sl_sp, df_spearman_pos.head(10), 0.5, 1.25, 12.3, font_pt=11)

    tr_m = (modul1_res or {}).get("trend", {})
    sl_tr = _new_slide(
        "7. Uji Trend Spearman (Modul 1 - Bab 3.2)",
        f"Pos Utama: {pos_utama} | Alpha = {config.DEFAULT_ALPHA:.2f}",
        (
            "Rumus Modul 1 Bab 3.2: Kyi = 1..n (kronologis); Kxi = rank kecil->besar (ties = rata-rata); "
            "Di = Kxi - Kyi; Rsp = 1 - 6*SUM(Di^2)/(n*(n^2-1)); tt = Rsp*SQRT((n-2)/(1-Rsp^2)), v = n - 2. "
            "Kriteria: tidak ada trend jika t(v, 2.5%) < tt < t(v, 97.5%)."
        ),
    )
    if tr_m.get("valid"):
        _add_bullets(sl_tr, 0.5, 1.3, 5.4, 5.4, [
            "Rumus: Rsp = 1 - 6*SUM(Di^2)/(n*(n^2-1)), tt = Rsp*SQRT((n-2)/(1-Rsp^2))",
            f"n = {tr_m['n']} tahun (v = {tr_m['v']})",
            f"Rsp = {tr_m['Rsp']:.4f} | tt = {tr_m['tt_str']}",
            f"Batas kritis t: [{tr_m['t_kritis_bawah']:.4f}, {tr_m['t_kritis_atas']:.4f}]",
            f"Kesimpulan: {tr_m['kesimpulan']}",
        ], font_pt=12)
    else:
        _add_bullets(sl_tr, 0.5, 1.3, 5.4, 5.4, [tr_m.get("kesimpulan", "Uji trend tidak dapat dijalankan.")], font_pt=13)
    if grafik_paths.get("modul1_trend") and Path(grafik_paths["modul1_trend"]).exists():
        _add_image_fit(sl_tr, Path(grafik_paths["modul1_trend"]), 6.1, 1.3, 6.8, 5.2)

    # =========================================================================
    # BAGIAN 8: DETEKSI OUTLIER (WRC 1981 - MODUL 1 BAB 3.1)
    # =========================================================================
    out_m = (modul1_res or {}).get("outlier", {})
    sl_out = _new_slide(
        "8. Uji Outlier Water Resources Council (1981) — Modul 1",
        f"Pos Utama: {pos_utama} | {out_m.get('jenis_pemeriksaan', 'Bab 3.1 Modul 1')}",
        (
            "Rumus Modul 1 Bab 3.1: y_i = log10(HHMT_i); Y_H = ybar + Kn*Sy; Y_L = ybar - Kn*Sy; "
            "batas (mm) = 10^Y; Kn dari Tabel 3.1 WRC (1981). Aturan: Cs > +0.4 periksa atas saja; "
            "Cs < -0.4 periksa bawah saja; -0.4 <= Cs <= +0.4 periksa keduanya."
        ),
    )
    if out_m.get("valid"):
        out_bullets = [
            "Rumus: Y_H = ybar + Kn*Sy; Y_L = ybar - Kn*Sy (y = log10 HHMT)",
            f"n = {out_m['n']} | ybar = {out_m['ybar']:.4f} | Sy = {out_m['Sy']:.4f} | Cs = {out_m['Cs']:.4f} | Kn = {out_m['Kn']:.4f}",
            f"Batas bawah = {out_m['batas_bawah_mm']:.1f} mm | Batas atas = {out_m['batas_atas_mm']:.1f} mm",
            f"Kesimpulan: {out_m['kesimpulan']}",
        ]
    else:
        out_bullets = [out_m.get("kesimpulan", "Uji outlier tidak dapat dijalankan.")]
    _add_bullets(sl_out, 0.5, 1.3, 5.4, 5.4, out_bullets, font_pt=12)
    if grafik_paths.get("modul1_outlier") and Path(grafik_paths["modul1_outlier"]).exists():
        _add_image_fit(sl_out, Path(grafik_paths["modul1_outlier"]), 6.1, 1.3, 6.8, 5.2)

    # =========================================================================
    # BAGIAN 9: UJI INDEPENDENSI (BOX-JENKINS - MODUL 1 BAB 3.4)
    # =========================================================================
    ind_m = (modul1_res or {}).get("independensi", {})
    sl_ind = _new_slide(
        "9. Uji Independensi Serial (Box-Jenkins r1) — Modul 1",
        f"Pos Utama: {pos_utama} | Bab 3.4 Modul 1",
        (
            "Rumus Modul 1 Bab 3.4: r1 = SUM((xi-xbar)*(x_{i+1}-xbar)) / SUM((xi-xbar)^2). "
            "Batas bawah L = (-1 - 1.96*SQRT(n-2))/(n-1); batas atas U = (-1 + 1.96*SQRT(n-2))/(n-1). "
            "Kriteria: independen jika L < r1 < U."
        ),
    )
    if ind_m.get("valid"):
        ind_bullets = [
            "Rumus: r1 = Cov_lag1 / Var; L, U = (-1 ± 1.96*SQRT(n-2))/(n-1)",
            f"n = {ind_m['n']} (celah tahun = {ind_m.get('n_celah', 0)})",
            f"r1 = {ind_m['r1']:.4f} | Batas [L, U] = [{ind_m['L']:.4f}, {ind_m['U']:.4f}]",
            f"Kesimpulan: {ind_m['kesimpulan']}",
        ]
    else:
        ind_bullets = [ind_m.get("kesimpulan", "Uji independensi tidak dapat dijalankan.")]
    _add_bullets(sl_ind, 0.5, 1.3, 5.4, 5.4, ind_bullets, font_pt=12)
    if grafik_paths.get("modul1_independensi") and Path(grafik_paths["modul1_independensi"]).exists():
        _add_image_fit(sl_ind, Path(grafik_paths["modul1_independensi"]), 6.1, 1.3, 6.8, 5.2)

    # =========================================================================
    # BAGIAN 10: UJI STABILITAS VARIANS & MEAN (F & t - MODUL 1 BAB 3.3)
    # =========================================================================
    st_m = (modul1_res or {}).get("stabilitas", {})
    sl_hom = _new_slide(
        "10. Uji Stabilitas Varians (F) & Mean (t Pooled) — Modul 1",
        f"Pos Utama: {pos_utama} | Bab 3.3 Modul 1",
        (
            "Rumus Modul 1 Bab 3.3: Split-half kronologis n1=floor(n/2), n2=n-n1. "
            "Uji F: Ft = s1^2/s2^2 (dua sisi alpha=5%). Uji t pooled variance: "
            "tt = (xbar1-xbar2)/SQRT((((n1-1)s1^2+(n2-1)s2^2)/(n1+n2-2))*(1/n1+1/n2)), v = n1+n2-2."
        ),
    )
    if st_m.get("valid"):
        st_bullets = [
            f"Split-half: n1={st_m['n1']} (mean={st_m['mean1']:.1f}), n2={st_m['n2']} (mean={st_m['mean2']:.1f})",
            f"Uji F: Ft = {st_m['Ft_str']}, kritis = [{st_m['F_kritis_bawah']:.3f}, {st_m['F_kritis_atas']:.3f}] -> {st_m['kesimpulan_f']}",
            f"Uji t (pooled, v={st_m['v_t']}): tt = {st_m['tt']:.4f}, kritis = [{st_m['t_kritis_bawah']:.3f}, {st_m['t_kritis_atas']:.3f}] -> {st_m['kesimpulan_t']}",
        ]
    else:
        st_bullets = [st_m.get("peringatan", "Uji stabilitas tidak dapat dijalankan.")]
    _add_bullets(sl_hom, 0.5, 1.3, 5.4, 5.4, st_bullets, font_pt=12)
    if grafik_paths.get("modul1_stabilitas") and Path(grafik_paths["modul1_stabilitas"]).exists():
        _add_image_fit(sl_hom, Path(grafik_paths["modul1_stabilitas"]), 6.1, 1.3, 6.8, 5.2)

    # =========================================================================
    # BAGIAN 11: REKAP, KESIMPULAN MODUL 1 & LAMPIRAN UJI TAMBAHAN
    # =========================================================================
    if df_rekap_uji is not None and not df_rekap_uji.empty:
        for start_r in range(0, len(df_rekap_uji), 11):
            chunk = df_rekap_uji.iloc[start_r : start_r + 11]
            part_lbl = f" (Bagian {start_r // 11 + 1})" if len(df_rekap_uji) > 11 else ""
            sl_t = _new_slide(f"11. Rekap Uji Statistik Resmi Modul 1{part_lbl}", pos_utama, "Rekapitulasi seluruh hasil uji resmi Modul 1 - Analisis Curah Hujan.")
            _add_table_chunk(sl_t, chunk, 0.5, 1.3, 12.3, font_pt=11)

    sl10 = _new_slide(
        "11. Kesimpulan & Rekomendasi (Modul 1)",
        f"Skor Akhir: {skor_total}/100 ({kategori})",
        kesimpulan_naratif,
    )
    paras = [p.strip() for p in kesimpulan_naratif.split("\n") if p.strip()]
    short_bullets = [p[:180] + ("..." if len(p) > 180 else "") for p in paras[:6]]
    _add_bullets(sl10, 0.7, 1.4, 11.9, 5.2, short_bullets or ["Analisis selesai."], font_pt=14)

    if config.TAMPILKAN_UJI_TAMBAHAN:
        _add_chart_slide("raps", f"Lampiran Uji Tambahan (di luar Modul 1): Kurva RAPS - {pos_utama}")
        if df_rekap_tambahan is not None and not df_rekap_tambahan.empty:
            for start_r in range(0, len(df_rekap_tambahan), 10):
                chunk = df_rekap_tambahan.iloc[start_r : start_r + 10]
                part_lbl = f" (Bagian {start_r // 10 + 1})" if len(df_rekap_tambahan) > 10 else ""
                sl_ut = _new_slide(
                    f"Lampiran: Uji Tambahan (di luar Modul 1){part_lbl}",
                    "Informasi tambahan — tidak memengaruhi skor maupun kesimpulan utama",
                    "Mann-Kendall, IQR/MAD/Grubbs, Soewarno/Durbin-Watson/Runs Test, Pettitt, SNHT, Buishand, von Neumann, RAPS, dan DMC.",
                )
                _add_table_chunk(sl_ut, chunk, 0.5, 1.3, 12.3, font_pt=10)

    sl11 = _new_slide(
        "Lampiran: Metodologi & Daftar Berkas",
        nama_proses,
        "Daftar berkas keluaran dan ringkasan ambang batas metodologi.",
    )
    app_bullets = [
        "Standar resmi: Modul 1 - Analisis Curah Hujan (Balai Teknik Bendungan) & WRC (1981), alpha = 0.05.",
        "Batas toleransi data hilang tahunan: 20% | Ambang HHMT minimal: 50 mm | Ekstrem harian: 150 mm.",
        "Uji jarak antar pos: Haversine (R = 6371.0088 km).",
    ]
    if output_files_list:
        app_bullets.append(f"Berkas hasil: {', '.join(output_files_list[:6])}.")
    _add_bullets(sl11, 0.7, 1.4, 11.9, 5.2, app_bullets, font_pt=14)

    pptx_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(pptx_path))
    geom = validate_pptx_geometry(pptx_path)
    return {
        "pptx_path": str(pptx_path),
        "n_slides": len(prs.slides),
        "skipped_slides": skipped_slides,
        "geometry_check": geom,
    }


def validate_pptx_geometry(pptx_path: Path) -> Dict[str, Any]:
    """Memeriksa lewat kode bahwa seluruh shape berada di dalam batas slide (untuk fallback tanpa LibreOffice)."""
    prs = Presentation(str(pptx_path))
    sw, sh = int(prs.slide_width), int(prs.slide_height)
    overflows: List[str] = []
    for s_idx, slide in enumerate(prs.slides, start=1):
        for sh_idx, shape in enumerate(slide.shapes, start=1):
            l, t, w, h = int(shape.left), int(shape.top), int(shape.width), int(shape.height)
            if l < -1000 or t < -1000 or (l + w) > sw + 5000 or (t + h) > sh + 5000:
                overflows.append(f"Slide {s_idx} shape {sh_idx} keluar batas")
    return {
        "valid": len(overflows) == 0,
        "n_slides": len(prs.slides),
        "overflows": overflows,
        "visual_libreoffice_checked": False,
    }


def build_ppt_from_existing_process(proc_dir: Path) -> Dict[str, Any]:
    """Membangun PPTX dari hasil proses yang sudah ada (grafik/, excel/, metadata.json)."""
    meta_path = proc_dir / "metadata.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    nama_proses = meta.get("nama_proses") or proc_dir.name
    wilayah = meta.get("wilayah", "DAS Citanduy")
    instansi = meta.get("instansi", "")
    pos_utama = meta.get("pos_utama", "Pos Utama")
    pos_pembanding = meta.get("pos_pembanding", [])
    rentang = meta.get("rentang", "-")
    skor_info = meta.get("skor", {"skor_total": "-", "kategori": "-"})

    excel_files = list((proc_dir / "excel").glob("*.xlsx")) if (proc_dir / "excel").exists() else list(proc_dir.glob("*.xlsx"))
    df_status = pd.DataFrame()
    df_hhmt = pd.DataFrame()
    df_hhmb = pd.DataFrame()
    df_dup_bulanan_antar_pos = pd.DataFrame()
    df_rekap = pd.DataFrame()
    df_rekap_tambahan = pd.DataFrame()
    df_sp = pd.DataFrame()
    if excel_files:
        xl = pd.ExcelFile(excel_files[0])
        if "Status_Kelengkapan" in xl.sheet_names:
            df_status = xl.parse("Status_Kelengkapan")
        if "HHMT" in xl.sheet_names:
            df_hhmt = xl.parse("HHMT")
        if "HHMB_Pos_Utama" in xl.sheet_names:
            df_hhmb = xl.parse("HHMB_Pos_Utama")
        if "Duplikat_Bulanan_Antar_Pos" in xl.sheet_names:
            df_dup_bulanan_antar_pos = xl.parse("Duplikat_Bulanan_Antar_Pos")
        if "Rekap_Uji_Statistik" in xl.sheet_names:
            df_rekap = xl.parse("Rekap_Uji_Statistik")
        if "Uji_Tambahan_Non_Modul1" in xl.sheet_names:
            df_rekap_tambahan = xl.parse("Uji_Tambahan_Non_Modul1")
        if "Korelasi_Spearman_Pos" in xl.sheet_names:
            df_sp = xl.parse("Korelasi_Spearman_Pos")

    grafik_paths: Dict[str, Path] = {}
    for folder in (proc_dir / "grafik", proc_dir / "peta"):
        if folder.exists():
            for png in sorted(folder.glob("*.png")):
                key = png.stem.replace("grafik_", "")
                if key == "matriks_jarak":
                    continue
                if key == "heatmap_pos_utama_mentah":
                    key = "heatmap_mentah"
                elif key == "heatmap_pos_utama_pipeline":
                    key = "heatmap_pipeline"
                elif key == "heatmap_pos_utama_selisih":
                    key = "heatmap_selisih"
                grafik_paths[key] = png

    out_ppt = proc_dir / "presentasi" / f"{proc_dir.name}.pptx"
    return susun_presentasi_pptx(
        pptx_path=out_ppt,
        nama_proses=nama_proses,
        wilayah=wilayah,
        instansi=instansi,
        pos_utama=pos_utama,
        pos_pembanding=pos_pembanding,
        rentang_diminta=rentang,
        skor_info=skor_info,
        tabel_skor=[],
        df_status_thn=df_status,
        df_hhmt=df_hhmt,
        df_rekap_uji=df_rekap,
        res_spearman_tren={},
        res_independensi={},
        res_homogenitas={},
        raps_dict={},
        dmc_dict={},
        df_spearman_pos=df_sp,
        kesimpulan_naratif="Presentasi dibangun ulang dari berkas hasil yang tersimpan (grafik PNG, Excel, dan metadata).",
        grafik_paths=grafik_paths,
        geo_info=None,
        output_files_list=[f.name for f in excel_files],
        df_hhmb=df_hhmb,
        df_duplikat_bulanan_antar_pos=df_dup_bulanan_antar_pos,
        df_rekap_tambahan=df_rekap_tambahan,
    )
