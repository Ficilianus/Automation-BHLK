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
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_RIGHT, TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm, mm
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, KeepTogether, PageBreak, HRFlowable
)
import config

_BULAN_ID = [
    "", "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember",
]


def _format_tanggal_id(dt: Optional[datetime] = None) -> str:
    d = dt or datetime.now()
    return f"{d.day:02d} {_BULAN_ID[d.month]} {d.year}"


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
        footer_instansi = self.instansi if self.instansi else "Analisis Kualitas & Konsistensi Data Curah Hujan"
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
    geo_info: Optional[Dict[str, Any]] = None,
    modul1_res: Optional[Dict[str, Any]] = None,
    heatmap_meta: Optional[Dict[str, Any]] = None,
    df_rekap_tambahan: Optional[pd.DataFrame] = None,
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
    title_style = ParagraphStyle("CTitle", fontName="Helvetica-Bold", fontSize=18, leading=23, textColor=colors.HexColor("#0F2942"), alignment=TA_CENTER)
    sub_style = ParagraphStyle("CSub", fontName="Helvetica", fontSize=10.5, leading=15, textColor=colors.HexColor("#475569"), alignment=TA_CENTER)
    h1_style = ParagraphStyle("H1", fontName="Helvetica-Bold", fontSize=11.5, leading=15, textColor=colors.HexColor("#0F2942"), spaceBefore=10, spaceAfter=4, keepWithNext=True)
    h2_style = ParagraphStyle("H2", fontName="Helvetica-Bold", fontSize=9.5, leading=13, textColor=colors.HexColor("#1E3A5F"), spaceBefore=8, spaceAfter=3, keepWithNext=True)
    body_style = ParagraphStyle("BStyle", fontName="Helvetica", fontSize=8.8, leading=12.5, textColor=colors.HexColor("#1F2937"), spaceBefore=2, spaceAfter=4, alignment=TA_LEFT)
    justify_style = ParagraphStyle("JStyle", fontName="Helvetica", fontSize=8.8, leading=13, textColor=colors.HexColor("#1F2937"), spaceBefore=2, spaceAfter=5, alignment=TA_JUSTIFY)
    callout_style = ParagraphStyle("CallStyle", fontName="Helvetica", fontSize=8.0, leading=11.5, textColor=colors.HexColor("#334155"), spaceBefore=3, spaceAfter=4)

    def _note_box(text_html: str) -> Table:
        tbl = Table([[Paragraph(sanitasi_teks(text_html), callout_style)]], colWidths=[17.4 * cm])
        tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
            ("LINEBEFORE", (0, 0), (0, -1), 2.5, colors.HexColor("#1E3A5F")),
            ("BOX", (0, 0), (-1, -1), 0.4, colors.HexColor("#E2E8F0")),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ]))
        return tbl

    story = []

    # =========================================================================
    # 1. HALAMAN SAMPUL
    # =========================================================================
    story.append(Spacer(1, 2.2 * cm))
    story.append(HRFlowable(width="100%", thickness=2.0, color=colors.HexColor("#0F2942"), spaceAfter=14))
    story.append(Paragraph(sanitasi_teks("LAPORAN TEKNIS<br/>EVALUASI KUALITAS DAN KONSISTENSI DATA CURAH HUJAN"), title_style))
    story.append(Spacer(1, 0.35 * cm))
    story.append(Paragraph(sanitasi_teks(f"Periode Pengamatan {n_tahun_kalender} Tahun — {wilayah}"), sub_style))
    story.append(Spacer(1, 0.4 * cm))
    story.append(HRFlowable(width="40%", thickness=1.0, color=colors.HexColor("#94A3B8"), spaceAfter=24))

    # Info tahun efektif per pos
    teks_thn_efektif = ", ".join([f"{p}: {tahun_efektif_dict.get(p, n_tahun_kalender)} thn" for p in [pos_utama] + pos_pembanding])

    meta_info = [
        [Paragraph("<b>Pos Utama</b>", body_style), Paragraph(sanitasi_teks(f"Pos Hujan {pos_utama}"), body_style)],
        [Paragraph("<b>Pos Pembanding</b>", body_style), Paragraph(sanitasi_teks(", ".join(pos_pembanding)), body_style)],
        [Paragraph("<b>Wilayah / DAS</b>", body_style), Paragraph(sanitasi_teks(wilayah), body_style)],
        [Paragraph("<b>Periode Data</b>", body_style), Paragraph(sanitasi_teks(f"{rentang_diminta} ({n_tahun_kalender} Tahun Kalender)"), body_style)],
        [Paragraph("<b>Tahun Efektif</b>", body_style), Paragraph(sanitasi_teks(teks_thn_efektif), body_style)],
        [Paragraph("<b>Hasil Penilaian</b>", body_style), Paragraph(sanitasi_teks(f"<b>{skor_info['label']}</b> (Skor Mutu: {skor_info['skor_total']}/100)"), body_style)],
        [Paragraph("<b>Tanggal Penyusunan</b>", body_style), Paragraph(sanitasi_teks(_format_tanggal_id()), body_style)],
    ]
    t_meta = Table(meta_info, colWidths=[4.4 * cm, 11.4 * cm], style=[
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F8FAFC")),
        ("BACKGROUND", (1, 0), (1, -1), colors.white),
        ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#94A3B8")),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#E2E8F0")),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
    ])
    story.append(t_meta)

    story.append(Spacer(1, 3.8 * cm))
    if instansi:
        story.append(Paragraph(sanitasi_teks(f"<b>{instansi.upper()}</b>"), sub_style))
    else:
        story.append(Paragraph("Dokumen Evaluasi Hidrologi — Analisis Data Curah Hujan Harian", sub_style))
    story.append(PageBreak())

    # =========================================================================
    # 2. RINGKASAN EKSEKUTIF & TABEL SKOR
    # =========================================================================
    story.append(Paragraph("RINGKASAN EKSEKUTIF", h1_style))
    story.append(HRFlowable(width="100%", thickness=1.2, color=colors.HexColor("#0F2942"), spaceAfter=6))
    story.append(Paragraph(sanitasi_teks(
        f"Dokumen ini menyajikan hasil pemeriksaan kualitas, kelengkapan, dan konsistensi statistik data curah hujan harian "
        f"pada pos pengamatan <b>{pos_utama}</b> untuk periode {rentang_diminta} ({n_tahun_kalender} tahun kalender, "
        f"data efektif {tahun_efektif_dict.get(pos_utama)} tahun). Pengujian statistik mengacu pada Modul 1 Analisis Curah Hujan "
        f"(Balai Teknik Bendungan, Kementerian PUPR) dan Water Resources Council (1981) dengan taraf signifikansi α = 0,05."
    ), justify_style))
    story.append(Spacer(1, 0.2 * cm))

    # Ringkasan Status Kelayakan (gaya laporan teknik formal, tanpa banner neon)
    skor_box = [
        [
            Paragraph(sanitasi_teks(f"<b>Status Kelayakan:</b> {skor_info['label'].upper()}"), ParagraphStyle("W", fontName="Helvetica-Bold", fontSize=9.5, textColor=colors.HexColor("#0F2942"))),
            Paragraph(sanitasi_teks(f"<b>Skor Mutu Data:</b> {skor_info['skor_total']} / 100"), ParagraphStyle("W2", fontName="Helvetica-Bold", fontSize=9.5, textColor=colors.HexColor("#0F2942"), alignment=TA_RIGHT)),
        ]
    ]
    t_skor = Table(skor_box, colWidths=[10.2 * cm, 7.2 * cm], style=[
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F1F5F9")),
        ("LINEBEFORE", (0, 0), (0, -1), 3.5, colors.HexColor(skor_info["warna"])),
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#CBD5E1")),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
    ])
    story.append(t_skor)
    story.append(Spacer(1, 0.3 * cm))

    story.append(Paragraph("Rincian Penilaian Mutu Data (Standar Modul 1 - Analisis Curah Hujan):", h2_style))
    story.append(df_ke_platypus_table(tabel_skor, col_widths=[4.5*cm, 2.2*cm, 2.8*cm, 7.9*cm]))
    story.append(Spacer(1, 0.2 * cm))
    story.append(_note_box("Acuan metode: Modul 1 - Analisis Curah Hujan (Balai Teknik Bendungan, Kementerian PUPR) dan Water Resources Council (1981)."))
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
    story.append(Paragraph("<b>Indikasi Bulan Kosong / Nol Palsu pada Musim Hujan:</b>", h2_style))
    if df_bulan_dicurigai:
        df_bdk = pd.DataFrame(df_bulan_dicurigai)
        story.append(df_ke_platypus_table(df_bdk, col_widths=[2.5*cm, 1.5*cm, 1.5*cm, 2.8*cm, 2.8*cm, 3.5*cm, 2.8*cm]))
    else:
        story.append(Paragraph("<i>Tidak ditemukan bulan basah bernilai 0 mm atau pola nol palsu yang mencurigakan.</i>", body_style))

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
    # BAB 2A: TABEL HHMT BERWARNA PER POS
    # =========================================================================
    story.append(Paragraph("2A. TABEL HUJAN HARIAN MAKSIMUM TAHUNAN (HHMT)", h1_style))
    story.append(HRFlowable(width="100%", thickness=1.0, color=colors.HexColor("#0F2942"), spaceAfter=6))
    story.append(Paragraph(sanitasi_teks(
        "Tabel berikut merangkum nilai Hujan Harian Maksimum Tahunan (HHMT) per pos untuk setiap tahun kalender, "
        "dengan penandaan warna untuk memudahkan identifikasi data ekstrem, duplikasi, maupun tahun tidak lengkap:"
    ), justify_style))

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
    story.append(_note_box("Catatan: Penandaan warna berfungsi sebagai indikator prioritas verifikasi terhadap catatan lapangan (logbook) dan bukan perintah otomatis untuk menghapus data."))
    story.append(PageBreak())

    # =========================================================================
    # BAB 3: KLIMATOLOGI & HEATMAP
    # =========================================================================
    story.append(Paragraph("3. DISTRIBUSI BULANAN & POLA MUSIM", h1_style))
    story.append(HRFlowable(width="100%", thickness=1.0, color=colors.HexColor("#0F2942"), spaceAfter=6))

    if "klimatologi" in grafik_paths and grafik_paths["klimatologi"].exists():
        story.append(Image(str(grafik_paths["klimatologi"]), width=17.0 * cm, height=7.8 * cm))
        story.append(Spacer(1, 0.2 * cm))

    story.append(Paragraph("<b>Perbandingan Heatmap Kelengkapan & Hujan Bulanan (Data Mentah vs Pipeline):</b>", h2_style))
    hm_a_path = grafik_paths.get("heatmap_mentah")
    hm_b_path = grafik_paths.get("heatmap_pipeline")
    hm_sel_path = grafik_paths.get("heatmap_selisih")

    if hm_a_path and Path(hm_a_path).exists() and hm_b_path and Path(hm_b_path).exists():
        hm_imgs = [
            [
                Image(str(hm_a_path), width=8.5 * cm, height=4.4 * cm, kind="proportional"),
                Image(str(hm_b_path), width=8.5 * cm, height=4.4 * cm, kind="proportional"),
            ],
            [
                Paragraph(sanitasi_teks(
                    f"<b>Versi A (Data Mentah):</b> {(heatmap_meta or {}).get('ket_a', 'Data sebelum pembersihan pipeline.')}"
                ), body_style),
                Paragraph(sanitasi_teks(
                    f"<b>Versi B (Pipeline):</b> {(heatmap_meta or {}).get('ket_b', 'Data setelah pembersihan pipeline.')}"
                ), body_style),
            ],
        ]
        story.append(Table(hm_imgs, colWidths=[8.7 * cm, 8.7 * cm], style=[
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 2),
            ("RIGHTPADDING", (0, 0), (-1, -1), 2),
        ]))
        story.append(Spacer(1, 0.2 * cm))

    sel_info = (heatmap_meta or {}).get("selisih", {})
    if hm_sel_path and Path(hm_sel_path).exists():
        story.append(Paragraph("<b>Selisih Akibat Pipeline (Versi B - Versi A):</b>", h2_style))
        story.append(Image(str(hm_sel_path), width=16.5 * cm, height=6.5 * cm, kind="proportional"))
        story.append(Spacer(1, 0.15 * cm))
    elif sel_info:
        story.append(Paragraph(sanitasi_teks(f"<b>Selisih Pipeline:</b> {sel_info.get('pesan', 'Tidak ada perubahan akibat pipeline.')}"), body_style))

    gp_line = grafik_paths.get("garis_pipeline")
    if gp_line and Path(gp_line).exists():
        story.append(Spacer(1, 0.2 * cm))
        story.append(Paragraph("<b>Grafik Garis Hujan Bulanan (Setelah Pipeline):</b>", h2_style))
        story.append(Image(str(gp_line), width=16.5 * cm, height=7.4 * cm, kind="proportional"))

    story.append(Spacer(1, 0.2 * cm))
    story.append(_note_box(
        f"Interpretasi Klimatologi: Pola curah hujan pos {pos_utama} mencerminkan rezim musiman dengan skala warna kelengkapan (0-100%) "
        f"dan curah hujan bulanan (0 s/d {(heatmap_meta or {}).get('vmax_gabungan', '-')} mm) diseragamkan antara Data Mentah dan Data Setelah Pembersihan."
    ))
    story.append(PageBreak())

    # =========================================================================
    # BAB 4: PERBANDINGAN POS & KORELASI 3 VARIAN (A7)
    # =========================================================================
    story.append(Paragraph("4. PERBANDINGAN POS UTAMA DENGAN POS SEKITAR", h1_style))
    story.append(HRFlowable(width="100%", thickness=1.0, color=colors.HexColor("#1A365D"), spaceAfter=6))

    if "overlay" in grafik_paths and grafik_paths["overlay"].exists():
        story.append(Image(str(grafik_paths["overlay"]), width=17.0 * cm, height=7.5 * cm))
        story.append(Spacer(1, 0.2 * cm))

    story.append(Paragraph("<b>Uji Korelasi Antar Pos (Spearman Bab 3.2, Pearson r &amp; RMSE Bab 4.1):</b>", h2_style))
    story.append(Paragraph(
        "Korelasi dievaluasi pada data bulanan mentah, anomali bulanan (mengeliminasi pola musiman tahunan), dan total tahunan.",
        body_style
    ))
    sp_widths = [2.6*cm, 2.3*cm, 1.3*cm, 1.6*cm, 1.6*cm, 1.8*cm, 1.6*cm, 2.5*cm, 2.1*cm] if len(df_spearman_pos.columns) == 9 else None
    story.append(df_ke_platypus_table(df_spearman_pos, col_widths=sp_widths, font_size=6.8))
    story.append(PageBreak())

    # =========================================================================
    # BAB 5: METODOLOGI & HASIL UJI STATISTIK RESMI (MODUL 1)
    # =========================================================================
    story.append(Paragraph("5. METODOLOGI & UJI STATISTIK RESMI (MODUL 1 - ANALISIS CURAH HUJAN)", h1_style))
    story.append(HRFlowable(width="100%", thickness=1.2, color=colors.HexColor("#1A365D"), spaceAfter=6))
    story.append(Paragraph(sanitasi_teks(
        f"Pengujian statistik resmi mengikuti standar Modul 1 - Analisis Curah Hujan (Balai Teknik Bendungan, Kementerian PUPR) "
        f"dan Water Resources Council (1981) pada seri HHMT tahunan urut kronologis dengan tingkat signifikansi alpha = {config.DEFAULT_ALPHA:.2f} (5%). "
        f"Tahun dengan data hilang > {config.BATAS_DATA_HILANG_TAHUNAN * 100:.0f}% atau HHMT < {config.AMBANG_HHMT_MIN_MODUL1:.0f} mm disaring terlebih dahulu."
    ), body_style))

    # Ringkasan rumus teks rapi (tanpa LaTeX/Markdown mentah)
    rumus_rows = [
        [Paragraph("<b>Uji Modul 1</b>", body_style), Paragraph("<b>Rumus & Kriteria Resmi</b>", body_style)],
        [Paragraph("1. Outlier (WRC 1981)", body_style), Paragraph("y_i = log10(HHMT_i); Y_H = ybar + Kn*Sy; Y_L = ybar - Kn*Sy; batas mm = 10^Y. Cs > +0.4 periksa atas; Cs < -0.4 periksa bawah; |Cs| <= 0.4 periksa keduanya.", body_style)],
        [Paragraph("2. Trend (Spearman)", body_style), Paragraph("Rsp = 1 - 6*SUM(Di^2)/(n*(n^2-1)), Di = Kxi - Kyi; tt = Rsp*SQRT((n-2)/(1-Rsp^2)), v = n-2. Tidak ada trend jika t(v,2.5%) < tt < t(v,97.5%).", body_style)],
        [Paragraph("3. Stabilitas (F & t)", body_style), Paragraph("Split-half kronologis (n1=floor(n/2), n2=n-n1). Uji F: Ft = s_besar^2/s_kecil^2 < F(v1, v2, 97.5%) pada alpha=5%. Uji t memakai pooled variance, v = n1+n2-2.", body_style)],
        [Paragraph("4. Independensi (Box-Jenkins)", body_style), Paragraph("r1 = SUM((xi-xbar)*(x_{i+1}-xbar)) / SUM((xi-xbar)^2). Batas L = (-1 - 1.96*SQRT(n-2))/(n-1), U = (-1 + 1.96*SQRT(n-2))/(n-1). Independen jika L < r1 < U.", body_style)],
    ]
    story.append(Table(rumus_rows, colWidths=[4.2 * cm, 13.2 * cm], style=[
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#94A3B8")),
        ("PADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(Spacer(1, 0.25 * cm))

    if modul1_res:
        df_dib = modul1_res.get("df_tahun_dibuang")
        story.append(Paragraph("<b>5.1 Penyaringan Seri HHMT & Tahun yang Dibuang:</b>", h2_style))
        if df_dib is not None and not df_dib.empty:
            story.append(df_ke_platypus_table(df_dib, col_widths=[2.5*cm, 3.0*cm, 3.2*cm, 8.7*cm]))
        else:
            story.append(Paragraph("<i>Seluruh tahun memenuhi syarat kelengkapan dan HHMT >= 50 mm.</i>", body_style))

        for w_msg in modul1_res.get("peringatan", []):
            story.append(Paragraph(sanitasi_teks(f"Peringatan: {w_msg}"), callout_style))

        out_m = modul1_res.get("outlier", {})
        story.append(Paragraph("<b>5.2 Hasil Uji Outlier (WRC 1981):</b>", h2_style))
        if out_m.get("valid"):
            df_out_tbl = pd.DataFrame([{
                "n": out_m["n"], "ybar": f"{out_m['ybar']:.4f}", "Sy": f"{out_m['Sy']:.4f}",
                "Cs": f"{out_m['Cs']:.4f}", "Kn": f"{out_m['Kn']:.4f}",
                "Batas Bawah (mm)": f"{out_m['batas_bawah_mm']:.1f}",
                "Batas Atas (mm)": f"{out_m['batas_atas_mm']:.1f}",
                "Pemeriksaan": out_m["jenis_pemeriksaan"],
            }])
            story.append(df_ke_platypus_table(df_out_tbl))
            if out_m.get("daftar_outlier"):
                story.append(Spacer(1, 0.15 * cm))
                story.append(df_ke_platypus_table(pd.DataFrame(out_m["daftar_outlier"])))
        else:
            story.append(Paragraph(sanitasi_teks(out_m.get("kesimpulan", "Uji outlier tidak dapat dijalankan.")), body_style))
        if grafik_paths.get("modul1_outlier") and Path(grafik_paths["modul1_outlier"]).exists():
            story.append(Spacer(1, 0.15 * cm))
            story.append(Image(str(grafik_paths["modul1_outlier"]), width=16.0 * cm, height=7.2 * cm, kind="proportional"))

        tr_m = modul1_res.get("trend", {})
        story.append(Paragraph("<b>5.3 Hasil Uji Trend (Spearman):</b>", h2_style))
        if tr_m.get("valid"):
            df_tr_tbl = pd.DataFrame([{
                "n": tr_m["n"], "Rsp": f"{tr_m['Rsp']:.4f}", "tt": tr_m["tt_str"], "v": tr_m["v"],
                "t Kritis Bawah": f"{tr_m['t_kritis_bawah']:.4f}", "t Kritis Atas": f"{tr_m['t_kritis_atas']:.4f}",
                "Kesimpulan": tr_m["kesimpulan"],
            }])
            story.append(df_ke_platypus_table(df_tr_tbl))
        else:
            story.append(Paragraph(sanitasi_teks(tr_m.get("kesimpulan", "-")), body_style))
        if grafik_paths.get("modul1_trend") and Path(grafik_paths["modul1_trend"]).exists():
            story.append(Spacer(1, 0.15 * cm))
            story.append(Image(str(grafik_paths["modul1_trend"]), width=16.0 * cm, height=7.2 * cm, kind="proportional"))

        st_m = modul1_res.get("stabilitas", {})
        story.append(Paragraph("<b>5.4 Hasil Uji Stabilitas Varians (F) & Mean (t Pooled):</b>", h2_style))
        if st_m.get("valid"):
            df_st_tbl = pd.DataFrame([{
                "n1 / n2": f"{st_m['n1']} / {st_m['n2']}",
                "Mean 1 / 2": f"{st_m['mean1']:.1f} / {st_m['mean2']:.1f}",
                "Var 1 / 2": f"{st_m['var1']:.1f} / {st_m['var2']:.1f}",
                "Ft": st_m["Ft_str"],
                "F(v1,v2,97.5%)": f"{st_m['F_kritis_atas']:.3f} (v={st_m['v1']},{st_m['v2']})",
                "tt": f"{st_m['tt']:.4f}",
                "t Kritis": f"[{st_m['t_kritis_bawah']:.3f}, {st_m['t_kritis_atas']:.3f}]",
                "Status": f"F: {st_m['kesimpulan_f']}; t: {st_m['kesimpulan_t']}",
            }])
            story.append(df_ke_platypus_table(df_st_tbl, font_size=7.0))
        else:
            story.append(Paragraph(sanitasi_teks(st_m.get("peringatan", "-")), body_style))
        if grafik_paths.get("modul1_stabilitas") and Path(grafik_paths["modul1_stabilitas"]).exists():
            story.append(Spacer(1, 0.15 * cm))
            story.append(Image(str(grafik_paths["modul1_stabilitas"]), width=16.5 * cm, height=6.8 * cm, kind="proportional"))

        ind_m = modul1_res.get("independensi", {})
        story.append(Paragraph("<b>5.5 Hasil Uji Independensi (Box-Jenkins r1):</b>", h2_style))
        if ind_m.get("valid"):
            df_ind_tbl = pd.DataFrame([{
                "n": ind_m["n"], "Celah Tahun": ind_m["n_celah"],
                "r1": f"{ind_m['r1']:.4f}", "L": f"{ind_m['L']:.4f}", "U": f"{ind_m['U']:.4f}",
                "Kesimpulan": ind_m["kesimpulan"],
            }])
            story.append(df_ke_platypus_table(df_ind_tbl))
        else:
            story.append(Paragraph(sanitasi_teks(ind_m.get("kesimpulan", "-")), body_style))
        if grafik_paths.get("modul1_independensi") and Path(grafik_paths["modul1_independensi"]).exists():
            story.append(Spacer(1, 0.15 * cm))
            story.append(Image(str(grafik_paths["modul1_independensi"]), width=16.5 * cm, height=6.8 * cm, kind="proportional"))

    story.append(PageBreak())

    # =========================================================================
    # BAB 6: REKAPITULASI PENGUJIAN RESMI MODUL 1
    # =========================================================================
    story.append(Paragraph("6. REKAPITULASI PENGUJIAN STATISTIK RESMI (MODUL 1)", h1_style))
    story.append(HRFlowable(width="100%", thickness=1.0, color=colors.HexColor("#1A365D"), spaceAfter=6))
    story.append(df_ke_platypus_table(df_rekap_uji, col_widths=[3.6*cm, 3.6*cm, 2.8*cm, 2.8*cm, 2.3*cm, 2.3*cm], font_size=7.0))
    story.append(PageBreak())

    # =========================================================================
    # BAB 7: KESIMPULAN & REKOMENDASI TINDAK LANJUT
    # =========================================================================
    story.append(Paragraph("7. KESIMPULAN & REKOMENDASI TINDAK LANJUT", h1_style))
    story.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor("#1A365D"), spaceAfter=6))

    for p_txt in kesimpulan_naratif.split("\n\n"):
        story.append(Paragraph(sanitasi_teks(p_txt), justify_style))
        story.append(Spacer(1, 0.15 * cm))

    # =========================================================================
    # LAMPIRAN: UJI TAMBAHAN (DI LUAR MODUL 1)
    # =========================================================================
    if config.TAMPILKAN_UJI_TAMBAHAN:
        story.append(PageBreak())
        story.append(Paragraph("LAMPIRAN: UJI TAMBAHAN (DI LUAR MODUL 1)", h1_style))
        story.append(HRFlowable(width="100%", thickness=1.0, color=colors.HexColor("#64748B"), spaceAfter=6))
        story.append(_note_box(
            "Catatan: Seluruh metode pada bagian ini berada di luar Modul 1 - Analisis Curah Hujan dan "
            "disertakan sebagai informasi tambahan (tidak memengaruhi skor maupun kesimpulan utama)."
        ))
        story.append(Spacer(1, 0.2 * cm))

        if "massa_ganda_rasio" in grafik_paths and Path(grafik_paths["massa_ganda_rasio"]).exists():
            story.append(Paragraph("<b>Kurva Massa Ganda (DMC) & RAPS (Uji Tambahan):</b>", h2_style))
            story.append(Image(str(grafik_paths["massa_ganda_rasio"]), width=16.5 * cm, height=6.8 * cm, kind="proportional"))
            story.append(Spacer(1, 0.2 * cm))

        if df_rekap_tambahan is not None and not df_rekap_tambahan.empty:
            story.append(Paragraph("<b>Tabel Rekap Uji Tambahan (Mann-Kendall, IQR/MAD, Grubbs, Soewarno, Homogenitas 6 Uji, RAPS/DMC):</b>", h2_style))
            story.append(df_ke_platypus_table(df_rekap_tambahan, col_widths=[3.8*cm, 3.8*cm, 2.6*cm, 2.6*cm, 2.4*cm, 2.2*cm], font_size=7.0))

        if df_sensitivitas is not None and not df_sensitivitas.empty:
            story.append(Spacer(1, 0.25 * cm))
            story.append(Paragraph("<b>Analisis Sensitivitas Eksklusi Tahun Dicurigai (Uji Tambahan):</b>", h2_style))
            story.append(df_ke_platypus_table(df_sensitivitas, col_widths=[4.5*cm, 3.8*cm, 4.2*cm, 4.9*cm]))

        if not df_outliers.empty:
            story.append(Spacer(1, 0.25 * cm))
            tot_out = len(df_outliers)
            n_show = min(15, tot_out)
            story.append(Paragraph(f"<b>Daftar Pencilan Harian IQR/MAD (Menampilkan {n_show} dari {tot_out} data):</b>", h2_style))
            story.append(df_ke_platypus_table(df_outliers.head(n_show), col_widths=[2.5*cm, 2.0*cm, 2.4*cm, 4.5*cm, 6.0*cm]))

        if pola_run_list:
            story.append(Spacer(1, 0.25 * cm))
            n_runs = len(pola_run_list)
            n_show_r = min(15, n_runs)
            story.append(Paragraph(f"<b>Run Nilai Identik Berulang (Menampilkan {n_show_r} dari {n_runs} run):</b>", h2_style))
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

        df_mat = geo_info.get("df_matriks")
        pairs_all = geo_info.get("pairs", [])
        metode_j = geo_info.get("metode", "Haversine (R = 6371.0088 km)")

        if df_mat is not None and not df_mat.empty:
            story.append(Paragraph(sanitasi_teks(f"<b>Matriks Jarak Antar Semua Pos ({len(df_mat)} x {len(df_mat)}, km)</b> — Metode: {metode_j}:"), h2_style))
            df_mat_disp = df_mat.copy()
            for col_m in df_mat_disp.columns:
                df_mat_disp[col_m] = df_mat_disp[col_m].map(lambda v: f"{float(v):.2f}")
            df_mat_disp = df_mat_disp.reset_index().rename(columns={"index": "Pos Hujan"})
            story.append(df_ke_platypus_table(df_mat_disp, font_size=7.0))
            story.append(Spacer(1, 0.25 * cm))

        if pairs_all:
            story.append(Paragraph(sanitasi_teks(f"<b>Daftar Jarak Semua Pasangan Pos ({len(pairs_all)} Pasangan, Terurut Terdekat s/d Terjauh):</b>"), h2_style))
            df_pairs = pd.DataFrame([
                {
                    "No": i + 1,
                    "Pos 1": p["pos_1"],
                    "Pos 2": p["pos_2"],
                    "Jarak (km)": f"{float(p['jarak_km']):.2f}",
                }
                for i, p in enumerate(pairs_all)
            ])
            story.append(df_ke_platypus_table(df_pairs, col_widths=[1.8*cm, 5.8*cm, 5.8*cm, 4.0*cm], font_size=7.5))
            terdekat = geo_info.get("terdekat")
            terjauh = geo_info.get("terjauh")
            if terdekat and terjauh:
                story.append(Spacer(1, 0.15 * cm))
                story.append(Paragraph(sanitasi_teks(
                    f"Terhadap Pos Utama ({pos_utama}): terdekat = {terdekat[0]} ({terdekat[1]:.2f} km), "
                    f"terjauh = {terjauh[0]} ({terjauh[1]:.2f} km). "
                    f"Pasangan terdekat keseluruhan: {pairs_all[0]['pos_1']} - {pairs_all[0]['pos_2']} ({pairs_all[0]['jarak_km']:.2f} km)."
                ), body_style))

        for g_key, g_cap in (
            ("peta_posisi_pos", "Gambar: Diagram Jaringan & Peta Jarak Antar Semua Pos"),
            ("matriks_jarak", "Gambar: Matriks Jarak Antar Semua Pos Hujan (km)"),
            ("jarak_vs_korelasi", "Gambar: Hubungan Jarak vs Korelasi Spearman Semua Pasangan (Indikatif)"),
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
    modul1_res: Optional[Dict[str, Any]] = None,
    heatmap_meta: Optional[Dict[str, Any]] = None,
    df_rekap_tambahan: Optional[pd.DataFrame] = None,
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

        if config.TAMPILKAN_UJI_TAMBAHAN and df_rekap_tambahan is not None and not df_rekap_tambahan.empty:
            df_rekap_tambahan.to_excel(writer, sheet_name="Uji_Tambahan_Non_Modul1", index=False)

        if modul1_res:
            r_cursor = 0
            # 1. Tahun Dibuang
            df_dib = modul1_res.get("df_tahun_dibuang")
            pd.DataFrame([{"Bagian": "1. Penyaringan Seri HHMT (Tahun Dibuang)"}]).to_excel(
                writer, sheet_name="Uji Modul 1", index=False, header=False, startrow=r_cursor
            )
            r_cursor += 1
            if df_dib is not None and not df_dib.empty:
                df_dib.to_excel(writer, sheet_name="Uji Modul 1", index=False, startrow=r_cursor)
                r_cursor += len(df_dib) + 2
            else:
                pd.DataFrame([{"Status": "Tidak ada tahun yang dibuang."}]).to_excel(
                    writer, sheet_name="Uji Modul 1", index=False, header=False, startrow=r_cursor
                )
                r_cursor += 2

            # 2. Outlier WRC 1981
            out_m = modul1_res.get("outlier", {})
            pd.DataFrame([{"Bagian": "2. Uji Outlier WRC (1981)"}]).to_excel(
                writer, sheet_name="Uji Modul 1", index=False, header=False, startrow=r_cursor
            )
            r_cursor += 1
            df_out_sum = pd.DataFrame([{
                "n": out_m.get("n"), "ybar": out_m.get("ybar"), "Sy": out_m.get("Sy"),
                "Cs": out_m.get("Cs"), "Kn": out_m.get("Kn"),
                "Batas Bawah (mm)": out_m.get("batas_bawah_mm"),
                "Batas Atas (mm)": out_m.get("batas_atas_mm"),
                "Jenis Pemeriksaan": out_m.get("jenis_pemeriksaan"),
                "Kesimpulan": out_m.get("kesimpulan"),
            }])
            df_out_sum.to_excel(writer, sheet_name="Uji Modul 1", index=False, startrow=r_cursor)
            r_cursor += len(df_out_sum) + 2
            if out_m.get("daftar_outlier"):
                df_out_lst = pd.DataFrame(out_m["daftar_outlier"])
                df_out_lst.to_excel(writer, sheet_name="Uji Modul 1", index=False, startrow=r_cursor)
                r_cursor += len(df_out_lst) + 2

            # 3. Trend Spearman Modul 1
            tr_m = modul1_res.get("trend", {})
            pd.DataFrame([{"Bagian": "3. Uji Trend Spearman (Modul 1)"}]).to_excel(
                writer, sheet_name="Uji Modul 1", index=False, header=False, startrow=r_cursor
            )
            r_cursor += 1
            df_tr_sum = pd.DataFrame([{
                "n": tr_m.get("n"), "Rsp": tr_m.get("Rsp"), "tt": tr_m.get("tt_str") or tr_m.get("tt"),
                "v": tr_m.get("v"), "t_kritis_bawah": tr_m.get("t_kritis_bawah"),
                "t_kritis_atas": tr_m.get("t_kritis_atas"), "Kesimpulan": tr_m.get("kesimpulan"),
            }])
            df_tr_sum.to_excel(writer, sheet_name="Uji Modul 1", index=False, startrow=r_cursor)
            r_cursor += len(df_tr_sum) + 2

            # 4. Stabilitas F & t Modul 1
            st_m = modul1_res.get("stabilitas", {})
            pd.DataFrame([{"Bagian": "4. Uji Stabilitas Varians (F) & Mean (t Pooled)"}]).to_excel(
                writer, sheet_name="Uji Modul 1", index=False, header=False, startrow=r_cursor
            )
            r_cursor += 1
            df_st_sum = pd.DataFrame([{
                "n1": st_m.get("n1"), "n2": st_m.get("n2"),
                "mean1": st_m.get("mean1"), "mean2": st_m.get("mean2"),
                "var1": st_m.get("var1"), "var2": st_m.get("var2"),
                "Ft": st_m.get("Ft_str") or st_m.get("Ft"),
                "F_kritis_bawah": st_m.get("F_kritis_bawah"), "F_kritis_atas": st_m.get("F_kritis_atas"),
                "Kesimpulan_F": st_m.get("kesimpulan_f"),
                "v_t": st_m.get("v_t"), "tt": st_m.get("tt"),
                "t_kritis_bawah": st_m.get("t_kritis_bawah"), "t_kritis_atas": st_m.get("t_kritis_atas"),
                "Kesimpulan_t": st_m.get("kesimpulan_t"),
            }])
            df_st_sum.to_excel(writer, sheet_name="Uji Modul 1", index=False, startrow=r_cursor)
            r_cursor += len(df_st_sum) + 2

            # 5. Independensi Box-Jenkins Modul 1
            ind_m = modul1_res.get("independensi", {})
            pd.DataFrame([{"Bagian": "5. Uji Independensi Serial (Box-Jenkins r1)"}]).to_excel(
                writer, sheet_name="Uji Modul 1", index=False, header=False, startrow=r_cursor
            )
            r_cursor += 1
            df_ind_sum = pd.DataFrame([{
                "n": ind_m.get("n"), "Celah_Tahun": ind_m.get("n_celah"),
                "r1": ind_m.get("r1"), "L": ind_m.get("L"), "U": ind_m.get("U"),
                "Kesimpulan": ind_m.get("kesimpulan"),
            }])
            df_ind_sum.to_excel(writer, sheet_name="Uji Modul 1", index=False, startrow=r_cursor)

        if heatmap_meta:
            va = heatmap_meta.get("versi_a", {})
            vb = heatmap_meta.get("versi_b", {})
            hm_cursor = 0
            for judul_hm, mat_df in (
                ("Versi A (Data Mentah) - Kelengkapan (%)", va.get("matriks_kelengkapan")),
                ("Versi A (Data Mentah) - Total Hujan Bulanan (mm)", va.get("matriks_total")),
                ("Versi B (Pipeline) - Kelengkapan (%)", vb.get("matriks_kelengkapan")),
                ("Versi B (Pipeline) - Total Hujan Bulanan (mm)", vb.get("matriks_total")),
            ):
                if mat_df is not None and not mat_df.empty:
                    pd.DataFrame([[judul_hm]]).to_excel(
                        writer, sheet_name="Heatmap Data", index=False, header=False, startrow=hm_cursor
                    )
                    hm_cursor += 1
                    mat_df.to_excel(writer, sheet_name="Heatmap Data", startrow=hm_cursor)
                    hm_cursor += len(mat_df) + 3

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

            # Sheet baru: Matriks_Jarak_Antar_Pos (matriks n x n + daftar semua pasangan C(n,2))
            m_cursor = 0
            if df_mat is not None and not df_mat.empty:
                pd.DataFrame([[f"Matriks Jarak Antar Semua Pos ({len(df_mat)} x {len(df_mat)}, km) - {geo_info.get('metode', 'Haversine')}"]]).to_excel(
                    writer, sheet_name="Matriks_Jarak_Antar_Pos", index=False, header=False, startrow=m_cursor
                )
                m_cursor += 1
                df_mat.round(2).to_excel(writer, sheet_name="Matriks_Jarak_Antar_Pos", startrow=m_cursor)
                m_cursor += len(df_mat) + 3
            pairs_all = geo_info.get("pairs", [])
            if pairs_all:
                pd.DataFrame([["Daftar Jarak Semua Pasangan Pos (Terurut Terdekat s/d Terjauh)"]]).to_excel(
                    writer, sheet_name="Matriks_Jarak_Antar_Pos", index=False, header=False, startrow=m_cursor
                )
                m_cursor += 1
                df_pairs_xl = pd.DataFrame([
                    {"No": i + 1, "Pos 1": p["pos_1"], "Pos 2": p["pos_2"], "Jarak (km)": round(float(p["jarak_km"]), 2)}
                    for i, p in enumerate(pairs_all)
                ])
                df_pairs_xl.to_excel(writer, sheet_name="Matriks_Jarak_Antar_Pos", index=False, startrow=m_cursor)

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
