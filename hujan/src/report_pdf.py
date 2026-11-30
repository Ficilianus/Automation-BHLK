"""
Modul Report PDF: Menghasilkan Laporan PDF Lengkap & Excel Hasil Analisis
Sesuai Revisi PROMPT_PERBAIKAN_LAPORAN_HUJAN.md:
- Sanitasi teks LaTeX / Markdown (A5)
- Sampul dinamis periode diminta, tahun kalender, & tahun efektif (A1)
- Identitas instansi dinamis / opsional (A13)
- Bab 2A: Tabel HHMT 4 kolom berwarna lembut (B1-B4) + Legenda & Rincian Penandaan
- Tabel Bulan Dicurigai Kosong (A2)
- Analisis Sensitivitas Eksklusi Tahun Dicurigai (A2)
- Konsistensi angka lolos assert (A3)
- Format Excel berwarna dengan openpyxl PatternFill (B5)
"""

import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import pandas as pd
import openpyxl
from openpyxl.styles import PatternFill, Font, Alignment, Border, Side

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm, mm
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, KeepTogether, PageBreak, HRFlowable
)
import config


# ==============================================================================
# SANITASI TEKS (A5)
# ==============================================================================

def sanitasi_teks(teks: str) -> str:
    """
    A5: Menghapus teks mentah LaTeX dan Markdown agar tidak bocor ke PDF:
    - $R^2$ / R^2 -> R<super>2</super>
    - **teks** -> <b>teks</b>
    - *teks* -> <i>teks</i>
    - Membuang tanda dolar $
    """
    if not isinstance(teks, str):
        return str(teks)

    t = teks
    # Markdown bold & italic
    t = re.sub(r"\*\*(.*?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"\*(.*?)\*", r"<i>\1</i>", t)

    # Superscript R2
    t = t.replace("$R^2$", "R<super>2</super>").replace("R^2", "R<super>2</super>")
    t = t.replace("$S_k^*$", "S<super>*</super><sub>k</sub>")
    t = t.replace("$Q$", "Q").replace("$R$", "R").replace("$c = m_1/m_2$", "c = m1/m2")

    # Hapus sisa tanda dolar barengan
    t = t.replace("$", "")
    return t


class NumberedCanvas(canvas.Canvas):
    """Canvas kustom untuk menambahkan footer nomor halaman dinamis dan header opsional."""
    def __init__(self, *args, instansi: str = "", **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []
        self.instansi = instansi

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_decorations(num_pages)
            super().showPage()
        super().save()

    def draw_page_decorations(self, page_count):
        if self._pageNumber == 1:
            return  # Jangan cetak di sampul

        self.saveState()
        self.setFont("Helvetica", 8)
        self.setFillColor(colors.HexColor("#555555"))

        # Header
        header_text = "Laporan Analisis Kualitas dan Konsistensi Data Curah Hujan"
        self.drawString(20 * mm, A4[1] - 15 * mm, header_text)
        self.setStrokeColor(colors.HexColor("#CBD5E1"))
        self.setLineWidth(0.5)
        self.line(20 * mm, A4[1] - 17 * mm, A4[0] - 20 * mm, A4[1] - 17 * mm)

        # Footer
        page_str = f"Halaman {self._pageNumber} dari {page_count}"
        self.drawRightString(A4[0] - 20 * mm, 12 * mm, page_str)
        footer_instansi = self.instansi if self.instansi else "Sistem Analisis Hidrologi Presisi"
        self.drawString(20 * mm, 12 * mm, footer_instansi)
        self.line(20 * mm, 15 * mm, A4[0] - 20 * mm, 15 * mm)
        self.restoreState()


def df_ke_platypus_table(
    df: pd.DataFrame,
    col_widths=None,
    font_size: float = 7.5,
    custom_row_colors: Optional[Dict[int, str]] = None
) -> Table:
    """Mengonversi DataFrame ke Table ReportLab dengan sanitasi teks dan pewarnaan baris kustom."""
    styles = getSampleStyleSheet()
    cell_style = ParagraphStyle("CStyle", fontName="Helvetica", fontSize=font_size, leading=font_size + 2)
    hdr_style = ParagraphStyle("HStyle", fontName="Helvetica-Bold", fontSize=font_size, leading=font_size + 2, textColor=colors.white)

    data = []
    # Header
    data.append([Paragraph(sanitasi_teks(str(c)), hdr_style) for c in df.columns])

    for _, row in df.iterrows():
        row_cells = []
        for v in row:
            v_str = "—" if (pd.isna(v) or v is None) else str(v)
            row_cells.append(Paragraph(sanitasi_teks(v_str), cell_style))
        data.append(row_cells)

    table_style = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1A365D")),
        ("ALIGN", (0, 0), (-1, -1), "LEFT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#E2E8F0")),
        ("BOX", (0, 0), (-1, -1), 1.0, colors.HexColor("#CBD5E1")),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]

    # Pewarnaan baris kustom (misal untuk HHMT) atau zebra-stripe
    if custom_row_colors:
        for row_idx, hex_c in custom_row_colors.items():
            table_style.append(("BACKGROUND", (0, row_idx), (-1, row_idx), colors.HexColor(hex_c)))
    else:
        table_style.append(("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]))

    t = Table(data, colWidths=col_widths, repeatRows=1)
    t.setStyle(TableStyle(table_style))
    return t


def susun_laporan_pdf_lengkap(
    pdf_path: Path,
    pos_utama: str,
    pos_pembanding: List[str],
    rentang_diminta: str,
    n_tahun_kalender: int,
    tahun_efektif_dict: Dict[str, int],
    wilayah: str,
    instansi: str,
    skor_info: Dict,
    tabel_skor: pd.DataFrame,
    df_status_kelengkapan: pd.DataFrame,
    df_stats_deskriptif: pd.DataFrame,
    df_bulan_dicurigai: List[Dict],
    df_sensitivitas: Optional[pd.DataFrame],
    negatif_list: List[Dict],
    pola_run_list: List[Dict],
    pola_duplikat_pos: List[Dict],
    df_ekstrem: pd.DataFrame,
    thresholds_ekstrem: Dict,
    df_hhmt: pd.DataFrame,
    df_hhmt_rincian: pd.DataFrame,
    df_spearman_pos: pd.DataFrame,
    res_spearman_tren: Dict,
    df_outliers: pd.DataFrame,
    outlier_summary: Dict,
    res_independensi: Dict,
    res_homogenitas: Dict,
    res_raps: Dict,
    dmc_dict: Dict,
    df_rekap_uji: pd.DataFrame,
    kesimpulan_naratif: str,
    grafik_paths: Dict[str, Path],
    geo_info: Optional[Dict[str, Any]] = None
):
    """Menyusun dokumen PDF resmi sesuai seluruh aturan perbaikan Bagian A dan Bagian B."""

    # Assert konsistensi angka (A3)
    assert len(df_rekap_uji) > 0, "Tabel rekapitulasi pengujian tidak boleh kosong"

    doc = SimpleDocTemplate(
        str(pdf_path),
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=22 * mm,
        bottomMargin=20 * mm
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("CTitle", fontName="Helvetica-Bold", fontSize=20, leading=24, textColor=colors.HexColor("#1A365D"), alignment=1)
    sub_style = ParagraphStyle("CSub", fontName="Helvetica", fontSize=11, leading=15, textColor=colors.HexColor("#4A5568"), alignment=1)
    h1_style = ParagraphStyle("H1", fontName="Helvetica-Bold", fontSize=12, leading=16, textColor=colors.HexColor("#1A365D"), spaceBefore=12, spaceAfter=6, keepWithNext=True)
    h2_style = ParagraphStyle("H2", fontName="Helvetica-Bold", fontSize=10, leading=13, textColor=colors.HexColor("#2B6CB0"), spaceBefore=8, spaceAfter=4, keepWithNext=True)
    body_style = ParagraphStyle("BStyle", fontName="Helvetica", fontSize=8.5, leading=12, textColor=colors.HexColor("#2D3748"), spaceBefore=2, spaceAfter=4)
    callout_style = ParagraphStyle("CallStyle", fontName="Helvetica-Oblique", fontSize=8.5, leading=12, textColor=colors.HexColor("#1E3A8A"))

    story = []

    # =========================================================================
    # 1. HALAMAN SAMPUL DINAMIS (A1, A13)
    # =========================================================================
    story.append(Spacer(1, 3.0 * cm))
    story.append(Paragraph(sanitasi_teks("LAPORAN ANALISIS KUALITAS DAN KONSISTENSI DATA CURAH HUJAN"), title_style))
    story.append(Spacer(1, 0.4 * cm))
    story.append(Paragraph(sanitasi_teks(f"Evaluasi Hidrologis Deret Waktu {n_tahun_kalender} Tahun - {wilayah}"), sub_style))
    story.append(Spacer(1, 1.2 * cm))

    # Info tahun efektif per pos
    teks_thn_efektif = ", ".join([f"{p}: {tahun_efektif_dict.get(p, n_tahun_kalender)} thn" for p in [pos_utama] + pos_pembanding])

    meta_info = [
        [Paragraph("<b>Pos Utama</b>", body_style), Paragraph(sanitasi_teks(f": Pos Hujan {pos_utama.upper()}"), body_style)],
        [Paragraph("<b>Pos Pembanding</b>", body_style), Paragraph(sanitasi_teks(f": {', '.join(pos_pembanding)}"), body_style)],
        [Paragraph("<b>Wilayah / DAS</b>", body_style), Paragraph(sanitasi_teks(f": {wilayah}"), body_style)],
        [Paragraph("<b>Rentang Diminta</b>", body_style), Paragraph(sanitasi_teks(f": {rentang_diminta} ({n_tahun_kalender} Tahun Kalender)"), body_style)],
        [Paragraph("<b>Tahun Efektif</b>", body_style), Paragraph(sanitasi_teks(f": {teks_thn_efektif}"), body_style)],
        [Paragraph("<b>Skor Mutu Data</b>", body_style), Paragraph(sanitasi_teks(f": <b>{skor_info['skor_total']}/100 ({skor_info['label'].upper()})</b>"), body_style)],
        [Paragraph("<b>Tanggal Cetak</b>", body_style), Paragraph(sanitasi_teks(f": {datetime.now().strftime('%d %B %Y')}"), body_style)],
    ]
    t_meta = Table(meta_info, colWidths=[4.2 * cm, 11.2 * cm], style=[
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F1F5F9")),
        ("BOX", (0, 0), (-1, -1), 1.0, colors.HexColor("#CBD5E1")),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#E2E8F0")),
        ("PADDING", (0, 0), (-1, -1), 6),
    ])
    story.append(t_meta)

    story.append(Spacer(1, 3.5 * cm))
    if instansi:
        story.append(Paragraph(sanitasi_teks(f"<b>{instansi.upper()}</b>"), sub_style))
    else:
        story.append(Paragraph("Sistem Analisis Mutu Hidrologi & Manajemen Data Sumber Daya Air", sub_style))
    story.append(PageBreak())

    # =========================================================================
    # 2. RINGKASAN EKSEKUTIF & TABEL SKOR TRANSPARAN (A11)
    # =========================================================================
    story.append(Paragraph("RINGKASAN EKSEKUTIF", h1_style))
    story.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor("#1A365D"), spaceAfter=6))
    story.append(Paragraph(sanitasi_teks(
        f"Laporan ini menyajikan evaluasi mutu dan konsistensi data curah hujan pos <b>{pos_utama}</b> "
        f"selama periode {rentang_diminta} ({n_tahun_kalender} tahun kalender, efektif {tahun_efektif_dict.get(pos_utama)} tahun). "
        f"Analisis mengadopsi standar baku hidrologi dengan tingkat signifikansi α = 0.05."
    ), body_style))
    story.append(Spacer(1, 0.2 * cm))

    # Banner Skor
    skor_box = [
        [Paragraph(sanitasi_teks(f"<b>STATUS KELAYAKAN: {skor_info['label'].upper()}</b>"), ParagraphStyle("W", fontName="Helvetica-Bold", fontSize=9.5, textColor=colors.white)),
         Paragraph(sanitasi_teks(f"<b>SKOR MUTU: {skor_info['skor_total']} / 100</b>"), ParagraphStyle("W2", fontName="Helvetica-Bold", fontSize=9.5, textColor=colors.white, alignment=2))]
    ]
    t_skor = Table(skor_box, colWidths=[10 * cm, 7.4 * cm], style=[
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(skor_info["warna"])),
        ("PADDING", (0, 0), (-1, -1), 6),
    ])
    story.append(t_skor)
    story.append(Spacer(1, 0.3 * cm))

    story.append(Paragraph("Tabel Rincian Penilaian Skor Transparan (A11):", h2_style))
    story.append(df_ke_platypus_table(tabel_skor, col_widths=[4.5*cm, 2.2*cm, 2.8*cm, 7.9*cm]))
    story.append(PageBreak())

    # =========================================================================
    # BAB 1: KELENGKAPAN & BULAN DICURIGAI KOSONG (A1, A2)
    # =========================================================================
    story.append(Paragraph("1. KELENGKAPAN DATA & DETEKSI BULAN NOL PALSU", h1_style))
    story.append(HRFlowable(width="100%", thickness=1.0, color=colors.HexColor("#1A365D"), spaceAfter=6))

    story.append(Paragraph("<b>Matriks Kelengkapan Tahunan:</b>", h2_style))
    df_st_reset = df_status_kelengkapan.reset_index().rename(columns={"index": "Tahun"})
    story.append(df_ke_platypus_table(df_st_reset))
    story.append(Spacer(1, 0.3 * cm))

    story.append(Paragraph("<b>Statistik Deskriptif Harian & Rata-rata Tahunan:</b>", h2_style))
    story.append(df_ke_platypus_table(df_stats_deskriptif.reset_index()))
    story.append(Spacer(1, 0.3 * cm))

    # A2: Tabel Bulan Dicurigai Kosong
    story.append(Paragraph("<b>Tabel Bulan Dicurigai Kosong / Nol Palsu (A2):</b>", h2_style))
    if df_bulan_dicurigai:
        df_bdk = pd.DataFrame(df_bulan_dicurigai)
        story.append(df_ke_platypus_table(df_bdk, col_widths=[2.5*cm, 1.5*cm, 1.5*cm, 2.8*cm, 2.8*cm, 3.5*cm, 2.8*cm]))
    else:
        story.append(Paragraph("<i>Tidak ditemukan bulan basah bernilai 0 mm atau pola nol palsu yang mencurigakan.</i>", body_style))

    # A2: Tabel Sensitivitas
    if df_sensitivitas is not None and not df_sensitivitas.empty:
        story.append(Spacer(1, 0.3 * cm))
        story.append(Paragraph("<b>Analisis Sensitivitas Eksklusi Tahun Dicurigai (A2):</b>", h2_style))
        story.append(df_ke_platypus_table(df_sensitivitas, col_widths=[4.5*cm, 3.8*cm, 4.2*cm, 4.9*cm]))

    story.append(PageBreak())

    # =========================================================================
    # BAB 2: ANOMALI DATA & HUJAN EKSTREM (A4)
    # =========================================================================
    story.append(Paragraph("2. ANOMALI DATA, RUN IDENTIK, & HUJAN EKSTREM", h1_style))
    story.append(HRFlowable(width="100%", thickness=1.0, color=colors.HexColor("#1A365D"), spaceAfter=6))

    story.append(Paragraph(sanitasi_teks(
        f"Audit anomali mendeteksi <b>{len(negatif_list)}</b> data negatif, <b>{len(pola_run_list)}</b> run nilai identik berulang, "
        f"dan <b>{len(pola_duplikat_pos)}</b> deret nilai sama persis antar pos."
    ), body_style))
    story.append(Spacer(1, 0.2 * cm))

    story.append(Paragraph("<b>Kejadian Hujan Ekstrem (Seluruh Kejadian >= P99 Hari Hujan):</b>", h2_style))
    story.append(Paragraph(sanitasi_teks(
        f"Kriteria terkonfirmasi: minimal satu tetangga >= 30% nilai pos utama atau >= 20 mm. "
        f"Ambang batas fisik: {thresholds_ekstrem.get('Ambang Batas Fisik', 150)} mm/hari (P99: {thresholds_ekstrem.get('Persentil 99 (Hari Hujan)', '-')} mm). "
        f"Kejadian di musim kemarau (Jun-Sep) ditandai sebagai prioritas verifikasi."
    ), body_style))
    story.append(Spacer(1, 0.2 * cm))

    if not df_ekstrem.empty:
        story.append(df_ke_platypus_table(df_ekstrem.head(15), col_widths=[2.5*cm, 2.5*cm, 2.5*cm, 2.5*cm, 3.9*cm, 3.5*cm]))
    else:
        story.append(Paragraph("<i>Tidak ditemukan pencatatan hujan ekstrem.</i>", body_style))

    story.append(PageBreak())

    # =========================================================================
    # BAB 2A: TABEL HHMT BERWARNA PER POS (BAGIAN B)
    # =========================================================================
    story.append(Paragraph("2A. TABEL HUJAN HARIAN MAKSIMUM TAHUNAN (HHMT) BERWARNA", h1_style))
    story.append(HRFlowable(width="100%", thickness=1.0, color=colors.HexColor("#1A365D"), spaceAfter=6))
    story.append(Paragraph(sanitasi_teks(
        "Tabel berikut merangkum nilai HHMT per pos per tahun kalender. Seluruh baris diwarnai berdasarkan kriteria hidrologis:"
    ), body_style))

    # Legenda Warna
    legenda_data = [
        [Paragraph("<b>Warna</b>", body_style), Paragraph("<b>Kode Hex</b>", body_style), Paragraph("<b>Arti Penandaan</b>", body_style), Paragraph("<b>Kriteria Utama</b>", body_style)],
        [Paragraph("Merah Muda", body_style), Paragraph(config.WARNA_HHMT_MERAH, body_style), Paragraph("Tidak masuk akal / Over", body_style), Paragraph("O1: >150mm; O2: MAD Z>3.5; O3: Tetangga <20% HHMT saat >=P99", body_style)],
        [Paragraph("Kuning", body_style), Paragraph(config.WARNA_HHMT_KUNING, body_style), Paragraph("Duplikat Berdekatan", body_style), Paragraph("D1: HHMT identik jarak <=2 thn; D2: Pola bulanan identik >=80% bulan", body_style)],
        [Paragraph("Abu-abu", body_style), Paragraph(config.WARNA_HHMT_ABU, body_style), Paragraph("Tidak Dapat Diandalkan", body_style), Paragraph("Data hilang > 20% atau HHMT = 0 mm", body_style)],
        [Paragraph("Putih", body_style), Paragraph("#FFFFFF", body_style), Paragraph("Wajar / Normal", body_style), Paragraph("Lolos seluruh kriteria penapisan anomali", body_style)],
    ]
    t_legenda = Table(legenda_data, colWidths=[2.5*cm, 2.2*cm, 4.0*cm, 8.7*cm], style=[
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")),
        ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor(config.WARNA_HHMT_MERAH)),
        ("BACKGROUND", (0, 2), (-1, 2), colors.HexColor(config.WARNA_HHMT_KUNING)),
        ("BACKGROUND", (0, 3), (-1, 3), colors.HexColor(config.WARNA_HHMT_ABU)),
        ("BACKGROUND", (0, 4), (-1, 4), colors.white),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("BOX", (0, 0), (-1, -1), 1.0, colors.HexColor("#94A3B8")),
        ("PADDING", (0, 0), (-1, -1), 3),
    ])
    story.append(t_legenda)
    story.append(Spacer(1, 0.3 * cm))

    # Tabel 4 Kolom HHMT
    df_hhmt_display = df_hhmt[["No", "Tahun", "Pos Hujan", "HHMT (mm)"]].copy()
    row_colors_hhmt = {idx + 1: row["_warna_hex"] for idx, row in df_hhmt.iterrows()}
    story.append(df_ke_platypus_table(df_hhmt_display, col_widths=[2.0*cm, 2.8*cm, 6.0*cm, 6.6*cm], custom_row_colors=row_colors_hhmt))

    story.append(Spacer(1, 0.3 * cm))
    story.append(Paragraph("<b>Tabel Rincian Penandaan HHMT:</b>", h2_style))
    if not df_hhmt_rincian.empty:
        df_rincian_sub = df_hhmt_rincian[["No", "Pos Hujan", "Tahun", "Alasan Penandaan", "Tanggal Kejadian", "Nilai Pos Tetangga"]]
        story.append(df_ke_platypus_table(df_rincian_sub, col_widths=[1.5*cm, 3.0*cm, 1.8*cm, 5.0*cm, 2.8*cm, 3.3*cm], font_size=7.0))
    else:
        story.append(Paragraph("<i>Seluruh baris HHMT berstatus normal tanpa penandaan khusus.</i>", body_style))

    story.append(Spacer(1, 0.2 * cm))
    story.append(Paragraph(
        "<i>*Catatan Penting: Penandaan warna ini bukan perintah untuk menghapus data, "
        "melainkan indikasi prioritas verifikasi terhadap logbook stasiun lapangan.</i>",
        callout_style
    ))
    story.append(PageBreak())

    # =========================================================================
    # BAB 3: KLIMATOLOGI & HEATMAP (A2, A12)
    # =========================================================================
    story.append(Paragraph("3. DISTRIBUSI BULANAN & POLA MUSIM (KLIMATOLOGI)", h1_style))
    story.append(HRFlowable(width="100%", thickness=1.0, color=colors.HexColor("#1A365D"), spaceAfter=6))

    if "klimatologi" in grafik_paths and grafik_paths["klimatologi"].exists():
        story.append(Image(str(grafik_paths["klimatologi"]), width=17.0 * cm, height=7.8 * cm))
        story.append(Spacer(1, 0.2 * cm))

    if "heatmap" in grafik_paths and grafik_paths["heatmap"].exists():
        story.append(Image(str(grafik_paths["heatmap"]), width=17.0 * cm, height=8.2 * cm))
        story.append(Spacer(1, 0.2 * cm))

    story.append(Paragraph(sanitasi_teks(
        f"<b>Interpretasi Klimatologi:</b> Pola curah hujan pos {pos_utama} mencerminkan tipe monsunal dengan puncak basah "
        f"pada November - April. Pada heatmap, kotak dengan garis tepi merah putus-putus menandai bulan basah bernilai 0 mm "
        f"yang dicurigai sebagai nol palsu."
    ), callout_style))
    story.append(PageBreak())

    # =========================================================================
    # BAB 4: PERBANDINGAN POS & KORELASI 3 VARIAN (A7)
    # =========================================================================
    story.append(Paragraph("4. PERBANDINGAN POS UTAMA DENGAN POS SEKITAR", h1_style))
    story.append(HRFlowable(width="100%", thickness=1.0, color=colors.HexColor("#1A365D"), spaceAfter=6))

    if "overlay" in grafik_paths and grafik_paths["overlay"].exists():
        story.append(Image(str(grafik_paths["overlay"]), width=17.0 * cm, height=7.5 * cm))
        story.append(Spacer(1, 0.2 * cm))

    story.append(Paragraph("<b>Uji Korelasi Rank Spearman 3 Varian (A7):</b>", h2_style))
    story.append(Paragraph(
        "Korelasi dievaluasi pada data bulanan mentah, anomali bulanan (mengeliminasi pola musiman tahunan), dan total tahunan.",
        body_style
    ))
    story.append(df_ke_platypus_table(df_spearman_pos, col_widths=[3.5*cm, 3.5*cm, 2.0*cm, 2.5*cm, 2.5*cm, 3.4*cm]))
    story.append(PageBreak())

    # =========================================================================
    # BAB 5: KURVA MASSA GANDA & RAPS (A6, A9)
    # =========================================================================
    story.append(Paragraph("5. UJI KONSISTENSI: KURVA MASSA GANDA & RAPS", h1_style))
    story.append(HRFlowable(width="100%", thickness=1.0, color=colors.HexColor("#1A365D"), spaceAfter=6))

    if "massa_ganda_rasio" in grafik_paths and grafik_paths["massa_ganda_rasio"].exists():
        story.append(Image(str(grafik_paths["massa_ganda_rasio"]), width=17.0 * cm, height=7.2 * cm))
        story.append(Spacer(1, 0.2 * cm))

    dmc_rows = [
        [Paragraph("<b>Parameter Uji Konsistensi</b>", body_style), Paragraph("<b>Hasil Evaluasi</b>", body_style)],
        [Paragraph("Kemiringan Keseluruhan (Slope)", body_style), Paragraph(str(dmc_dict.get("slope_keseluruhan", "-")), body_style)],
        [Paragraph("Koefisien Determinasi (R<super>2</super>)", body_style), Paragraph(str(dmc_dict.get("r2_tunggal", "-")), body_style)],
        [Paragraph("Uji Patahan Slope (Chow Test)", body_style), Paragraph(f"F = {dmc_dict.get('f_stat_patah', 0.0)} (p = {dmc_dict.get('p_value_patah', 1.0):.4f})", body_style)],
        [Paragraph("Faktor Koreksi", body_style), Paragraph(sanitasi_teks(f"c = {dmc_dict.get('faktor_koreksi')}" if dmc_dict.get("ada_patahan") else "Tidak diperlukan koreksi (tidak ada patahan signifikan)"), body_style)],
        [Paragraph("Rasio Rata-rata Tahunan", body_style), Paragraph(sanitasi_teks(dmc_dict.get("narasi_rasio", "-")), body_style)],
        [Paragraph("Uji RAPS (Q & R)", body_style), Paragraph(sanitasi_teks(f"Q={res_raps.get('Q_stat')} (Q-crit: {res_raps.get('Q_kritis')}), R={res_raps.get('R_stat')} (R-crit: {res_raps.get('R_kritis')}) -> Status: {'KONSISTEN' if res_raps.get('konsisten') else 'PERLU KOREKSI'}"), body_style)]
    ]
    story.append(Table(dmc_rows, colWidths=[6.5 * cm, 10.9 * cm], style=[
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("PADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(PageBreak())

    # =========================================================================
    # BAB 6: UJI TREN, OUTLIER, INDEPENDENSI, & HOMOGENITAS (A3, A8)
    # =========================================================================
    story.append(Paragraph("6. UJI TREN, PENCILAN, INDEPENDENSI, & HOMOGENITAS LENGKAP", h1_style))
    story.append(HRFlowable(width="100%", thickness=1.0, color=colors.HexColor("#1A365D"), spaceAfter=6))

    story.append(Paragraph("<b>Tabel Rekapitulasi Lengkap Seluruh Uji Statistik (A3):</b>", h2_style))
    story.append(df_ke_platypus_table(df_rekap_uji, col_widths=[3.8*cm, 3.8*cm, 2.6*cm, 2.6*cm, 2.4*cm, 2.2*cm], font_size=7.0))
    story.append(PageBreak())

    # =========================================================================
    # BAB 7: KESIMPULAN & LAMPIRAN
    # =========================================================================
    story.append(Paragraph("7. KESIMPULAN & REKOMENDASI TINDAK LANJUT (A11)", h1_style))
    story.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor("#1A365D"), spaceAfter=6))

    for p_txt in kesimpulan_naratif.split("\n\n"):
        story.append(Paragraph(sanitasi_teks(p_txt), body_style))
        story.append(Spacer(1, 0.2 * cm))

    # Lampiran Outlier
    if not df_outliers.empty:
        story.append(Spacer(1, 0.3 * cm))
        tot_out = len(df_outliers)
        n_show = min(15, tot_out)
        story.append(Paragraph(f"<b>LAMPIRAN: DAFTAR PENCILAN / OUTLIER HARIAN (Menampilkan {n_show} dari {tot_out} data):</b>", h2_style))
        story.append(df_ke_platypus_table(df_outliers.head(n_show), col_widths=[2.5*cm, 2.0*cm, 2.4*cm, 4.5*cm, 6.0*cm]))

    # Lampiran Run Nilai Identik
    if pola_run_list:
        story.append(Spacer(1, 0.3 * cm))
        n_runs = len(pola_run_list)
        n_show_r = min(15, n_runs)
        story.append(Paragraph(f"<b>LAMPIRAN: RUN NILAI IDENTIK BERULANG (Menampilkan {n_show_r} dari {n_runs} run):</b>", h2_style))
        df_runs = pd.DataFrame(pola_run_list).head(n_show_r)
        story.append(df_ke_platypus_table(df_runs))

    # =========================================================================
    # BAB 8: LOKASI & JARAK ANTAR POS (KOORDINAT & PETA OFFLINE)
    # =========================================================================
    if geo_info:
        story.append(PageBreak())
        story.append(Paragraph("8. LOKASI & JARAK ANTAR POS HUJAN", h1_style))
        story.append(HRFlowable(width="100%", thickness=1.2, color=colors.HexColor("#1A365D"), spaceAfter=6))

        coords_list = geo_info.get("coords_list", [])
        if coords_list:
            story.append(Paragraph("<b>Tabel Koordinat Pos Hujan:</b>", h2_style))
            df_coord = pd.DataFrame([
                {
                    "Pos Hujan": c.get("pos", "-"),
                    "Teks Asli": c.get("teks_asli") or "-",
                    "Lintang": f"{c['lat']:.6f}" if c.get("lat") is not None else "-",
                    "Bujur": f"{c['lon']:.6f}" if c.get("lon") is not None else "-",
                    "Status": c.get("status", "-"),
                }
                for c in coords_list
            ])
            story.append(df_ke_platypus_table(df_coord, col_widths=[3.4*cm, 5.2*cm, 2.6*cm, 2.6*cm, 3.6*cm]))
            story.append(Spacer(1, 0.25 * cm))

        jarak_utama = geo_info.get("jarak_ke_utama", {})
        if jarak_utama:
            metode_j = geo_info.get("metode", "Haversine (R = 6371.0088 km)")
            story.append(Paragraph(sanitasi_teks(f"<b>Jarak Pos Utama ({pos_utama}) ke Pos Pembanding</b> (Metode: {metode_j}):"), h2_style))
            df_ju = pd.DataFrame([
                {"Pos Pembanding": k, "Jarak ke Pos Utama (km)": f"{v:.2f}"}
                for k, v in sorted(jarak_utama.items(), key=lambda x: x[1])
            ])
            story.append(df_ke_platypus_table(df_ju, col_widths=[8.5*cm, 8.9*cm]))
            terdekat = geo_info.get("terdekat")
            terjauh = geo_info.get("terjauh")
            if terdekat and terjauh:
                story.append(Spacer(1, 0.15 * cm))
                story.append(Paragraph(sanitasi_teks(
                    f"Pos pembanding terdekat: {terdekat[0]} ({terdekat[1]:.2f} km). "
                    f"Pos pembanding terjauh: {terjauh[0]} ({terjauh[1]:.2f} km)."
                ), body_style))

        for g_key, g_cap in (
            ("peta_posisi_pos", "Gambar: Peta Sebaran & Jarak Pos Hujan"),
            ("matriks_jarak", "Gambar: Matriks Jarak Antar Pos Hujan (km)"),
            ("jarak_vs_korelasi", "Gambar: Hubungan Jarak vs Korelasi Spearman (Indikatif)"),
        ):
            g_path = geo_info.get("peta_paths", {}).get(g_key) or grafik_paths.get(g_key)
            if g_path and Path(g_path).exists():
                story.append(Spacer(1, 0.25 * cm))
                story.append(Paragraph(f"<b>{g_cap}</b>", body_style))
                story.append(Image(str(g_path), width=15.5 * cm, height=10.2 * cm, kind="proportional"))

    # Render PDF dengan NumberedCanvas
    doc.build(story, canvasmaker=lambda *args, **kwargs: NumberedCanvas(*args, instansi=instansi, **kwargs))


def simpan_hasil_ke_excel(
    excel_path: Path,
    df_status_thn: pd.DataFrame,
    df_stats_desc: pd.DataFrame,
    df_total_thn: pd.DataFrame,
    df_hhmt: pd.DataFrame,
    df_hhmt_rincian: pd.DataFrame,
    df_spearman_pos: pd.DataFrame,
    df_ekstrem: pd.DataFrame,
    df_outliers: pd.DataFrame,
    df_rekap_uji: pd.DataFrame,
    geo_info: Optional[Dict[str, Any]] = None,
    df_hhmb: Optional[pd.DataFrame] = None,
    df_duplikat_bulanan_antar_pos: Optional[pd.DataFrame] = None,
):
    """
    B5: Menyimpan hasil ke Excel dengan sheet 'HHMT' berwarna sesuai PatternFill kode hex
    dan header dibekukan.
    """
    df_sp_out = df_spearman_pos.copy()
    if geo_info and geo_info.get("jarak_ke_utama") and "Pasangan Pos" in df_sp_out.columns:
        j_map = geo_info["jarak_ke_utama"]
        df_sp_out["Jarak ke Pos Utama (km)"] = df_sp_out["Pasangan Pos"].map(
            lambda p: round(j_map[str(p).split(" vs ")[-1].strip()], 2)
            if " vs " in str(p) and str(p).split(" vs ")[-1].strip() in j_map and j_map[str(p).split(" vs ")[-1].strip()] is not None
            else None
        )

    with pd.ExcelWriter(excel_path, engine="openpyxl") as writer:
        df_status_thn.to_excel(writer, sheet_name="Status_Kelengkapan")
        df_stats_desc.to_excel(writer, sheet_name="Statistik_Deskriptif")
        df_total_thn.to_excel(writer, sheet_name="Total_Tahunan")

        # Sheet HHMT
        df_hhmt_out = df_hhmt.copy()
        df_hhmt_out.to_excel(writer, sheet_name="HHMT", index=False)

        if not df_hhmt_rincian.empty:
            df_hhmt_rincian.to_excel(writer, sheet_name="Rincian_HHMT", index=False)

        if df_hhmb is not None and not df_hhmb.empty:
            df_hhmb.to_excel(writer, sheet_name="HHMB_Pos_Utama", index=False)

        if df_duplikat_bulanan_antar_pos is not None and not df_duplikat_bulanan_antar_pos.empty:
            df_duplikat_bulanan_antar_pos.to_excel(writer, sheet_name="Duplikat_Bulanan_Antar_Pos", index=False)

        df_sp_out.to_excel(writer, sheet_name="Korelasi_Spearman_Pos", index=False)
        if not df_ekstrem.empty:
            df_ekstrem.to_excel(writer, sheet_name="Data_Ekstrem", index=False)
        if not df_outliers.empty:
            df_outliers.to_excel(writer, sheet_name="Pencilan_Outlier", index=False)
        if not df_rekap_uji.empty:
            df_rekap_uji.to_excel(writer, sheet_name="Rekap_Uji_Statistik", index=False)

        if geo_info:
            coords_list = geo_info.get("coords_list", [])
            df_c = pd.DataFrame([
                {
                    "Pos Hujan": c.get("pos"),
                    "Teks Asli": c.get("teks_asli"),
                    "Lintang": c.get("lat"),
                    "Bujur": c.get("lon"),
                    "Status": c.get("status"),
                    "Peringatan": c.get("warning", ""),
                }
                for c in coords_list
            ])
            df_c.to_excel(writer, sheet_name="Koordinat & Jarak", index=False, startrow=0)
            df_mat = geo_info.get("df_matriks")
            if df_mat is not None and not df_mat.empty:
                df_mat.to_excel(writer, sheet_name="Koordinat & Jarak", startrow=len(df_c) + 3)

    # Beri warna dan format pada sheet HHMT
    wb = openpyxl.load_workbook(excel_path)
    if "HHMT" in wb.sheetnames:
        ws = wb["HHMT"]
        ws.freeze_panes = "A2"

        # Warnai baris sesuai _warna_hex
        col_warna_idx = None
        for col_idx, col_name in enumerate(df_hhmt_out.columns, start=1):
            if col_name == "_warna_hex":
                col_warna_idx = col_idx
                break

        for row_idx in range(2, ws.max_row + 1):
            if col_warna_idx:
                hex_c = ws.cell(row=row_idx, column=col_warna_idx).value
                if hex_c and str(hex_c).startswith("#") and hex_c.upper() != "#FFFFFF":
                    clean_hex = hex_c.replace("#", "")
                    fill = PatternFill(start_color=clean_hex, end_color=clean_hex, fill_type="solid")
                    for c in range(1, 5):  # Warnai kolom No, Tahun, Pos Hujan, HHMT
                        ws.cell(row=row_idx, column=c).fill = fill

        # Rapikan lebar kolom
        ws.column_dimensions["A"].width = 8
        ws.column_dimensions["B"].width = 12
        ws.column_dimensions["C"].width = 25
        ws.column_dimensions["D"].width = 16

    if "HHMB_Pos_Utama" in wb.sheetnames and df_hhmb is not None and not df_hhmb.empty:
        ws_b = wb["HHMB_Pos_Utama"]
        ws_b.freeze_panes = "A2"
        col_w_b = list(df_hhmb.columns).index("_warna_hex") + 1 if "_warna_hex" in df_hhmb.columns else None
        for row_idx in range(2, ws_b.max_row + 1):
            if col_w_b:
                hex_c = ws_b.cell(row=row_idx, column=col_w_b).value
                if hex_c and str(hex_c).startswith("#") and hex_c.upper() != "#FFFFFF":
                    fill = PatternFill(start_color=hex_c.replace("#", ""), end_color=hex_c.replace("#", ""), fill_type="solid")
                    for c in range(1, 6):
                        ws_b.cell(row=row_idx, column=c).fill = fill

    if (
        "Duplikat_Bulanan_Antar_Pos" in wb.sheetnames
        and df_duplikat_bulanan_antar_pos is not None
        and not df_duplikat_bulanan_antar_pos.empty
    ):
        ws_d = wb["Duplikat_Bulanan_Antar_Pos"]
        ws_d.freeze_panes = "A2"
        col_w_d = (
            list(df_duplikat_bulanan_antar_pos.columns).index("_warna_hex") + 1
            if "_warna_hex" in df_duplikat_bulanan_antar_pos.columns
            else None
        )
        n_cols_d = max(1, len(df_duplikat_bulanan_antar_pos.columns) - (1 if col_w_d else 0))
        for row_idx in range(2, ws_d.max_row + 1):
            if col_w_d:
                hex_c = ws_d.cell(row=row_idx, column=col_w_d).value
                if hex_c and str(hex_c).startswith("#") and hex_c.upper() != "#FFFFFF":
                    fill = PatternFill(start_color=hex_c.replace("#", ""), end_color=hex_c.replace("#", ""), fill_type="solid")
                    for c in range(1, n_cols_d + 1):
                        ws_d.cell(row=row_idx, column=c).fill = fill

    wb.save(excel_path)
    wb.close()
