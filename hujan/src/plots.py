"""
Modul Plots: Visualisasi grafik hidrologi beresolusi tinggi (200 DPI).
- Deret bulanan 10 tahun
- Klimatologi bulanan (error bar dipotong di 0, legenda di luar plot) (A12)
- Heatmap tahun x bulan dengan batas merah putus-putus pada bulan dicurigai (A2)
- Boxplot bulanan
- Overlay tahunan & matriks korelasi
- Scatter regresi R2
- Kurva Massa Ganda per pembanding & rerata + Kurva Rasio Tahunan (A6)
- Grafik HHMT dengan penanda warna O/D (B5)
"""

import calendar
from pathlib import Path
from typing import Any, Dict, List, Optional
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches
import seaborn as sns
import numpy as np
import pandas as pd
import config

sns.set_theme(style="whitegrid", font="sans-serif")
plt.rcParams.update({
    "font.size": 9,
    "axes.labelsize": 9.5,
    "axes.titlesize": 10.5,
    "xtick.labelsize": 8.5,
    "ytick.labelsize": 8.5,
    "figure.titlesize": 11.5,
    "figure.dpi": 200
})

NAMA_BULAN_SINGKAT = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Ags", "Sep", "Okt", "Nov", "Des"]


def plot_deret_bulanan(df_bulanan: pd.DataFrame, output_dir: Path) -> Path:
    """Grafik deret waktu total curah hujan bulanan."""
    fig, ax = plt.subplots(figsize=(10, 4.5))
    x_idx = df_bulanan.index.to_timestamp() if hasattr(df_bulanan.index, "to_timestamp") else df_bulanan.index
    for col in df_bulanan.columns:
        ax.plot(x_idx, df_bulanan[col], marker="o", markersize=3, label=col, alpha=0.85)

    ax.set_title("Deret Waktu Curah Hujan Bulanan")
    ax.set_xlabel("Waktu (Bulan - Tahun)")
    ax.set_ylabel("Curah Hujan Bulanan (mm)")
    ax.legend(bbox_to_anchor=(1.02, 1), loc="upper left", frameon=True, fontsize=8)
    fig.tight_layout()

    out_file = output_dir / "grafik_deret_bulanan.png"
    fig.savefig(out_file, dpi=200, bbox_inches="tight")
    plt.close(fig)
    return out_file


def plot_klimatologi_bulanan(df_harian: pd.DataFrame, pos_utama: str, pos_pembanding: List[str], output_dir: Path) -> Path:
    """
    Klimatologi rata-rata bulanan.
    A12: Error bar dipotong di 0 mm (tidak tembus negatif) & legenda di luar area plot.
    """
    df_m = df_harian.resample("ME").sum(min_count=20)
    df_m["bulan"] = df_m.index.month

    mean_m = df_m.groupby("bulan").mean()
    std_m = df_m.groupby("bulan").std().fillna(0)

    fig, ax = plt.subplots(figsize=(10, 4.5))
    x = np.arange(1, 13)
    n_pos = 1 + len(pos_pembanding)
    width = 0.8 / n_pos

    # Pos Utama: hitung lower error agar tidak < 0
    mu = mean_m[pos_utama].values
    sd = std_m[pos_utama].values
    err_low = np.minimum(sd, mu)
    err_high = sd
    yerr_utama = np.array([err_low, err_high])

    ax.bar(x - (len(pos_pembanding) * width) / 2, mu, yerr=yerr_utama,
           width=width, label=f"{pos_utama} (Utama)", capsize=2.5, color="#1f77b4", alpha=0.9)

    colors = ["#ff7f0e", "#2ca02c", "#d62728", "#9467bd", "#8c564b"]
    for idx, p in enumerate(pos_pembanding):
        offset = ((idx + 1) - len(pos_pembanding) / 2) * width
        c = colors[idx % len(colors)]
        mu_p = mean_m[p].values
        sd_p = std_m[p].values
        err_low_p = np.minimum(sd_p, mu_p)
        yerr_p = np.array([err_low_p, sd_p])
        ax.bar(x + offset, mu_p, yerr=yerr_p, width=width, label=p, capsize=2.5, color=c, alpha=0.75)

    ax.set_xticks(x)
    ax.set_xticklabels(NAMA_BULAN_SINGKAT)
    ax.set_ylim(bottom=0)  # Potong di 0 mm
    ax.set_title("Klimatologi Rata-Rata Curah Hujan Bulanan (± Standar Deviasi, Dipotong di 0 mm)")
    ax.set_xlabel("Bulan")
    ax.set_ylabel("Curah Hujan (mm)")
    # Legenda di luar area plot
    ax.legend(bbox_to_anchor=(1.02, 1), loc="upper left", frameon=True, fontsize=8)
    fig.tight_layout()

    out_file = output_dir / "grafik_klimatologi_bulanan.png"
    fig.savefig(out_file, dpi=200, bbox_inches="tight")
    plt.close(fig)
    return out_file


def plot_heatmap_tahun_bulan(
    df_harian: pd.DataFrame,
    pos_utama: str,
    output_dir: Path,
    bulan_dicurigai: Optional[List[Dict]] = None
) -> Path:
    """
    Heatmap tahun x bulan untuk pos utama.
    A2: Kotak bulan yang dicurigai kosong diberi border merah putus-putus.
    """
    df_m = df_harian[[pos_utama]].copy()
    df_m_sum = df_m.resample("ME").sum(min_count=1)
    df_m_sum["tahun"] = df_m_sum.index.year
    df_m_sum["bulan"] = df_m_sum.index.month

    pivot = df_m_sum.pivot(index="tahun", columns="bulan", values=pos_utama)
    pivot = pivot.reindex(columns=range(1, 13))
    pivot.columns = NAMA_BULAN_SINGKAT

    fig, ax = plt.subplots(figsize=(10, 5))
    cmap = sns.color_palette("YlGnBu", as_cmap=True)
    cmap.set_bad(color="#d3d3d3")  # Abu-abu = NaN / Kosong

    sns.heatmap(pivot, cmap=cmap, annot=True, fmt=".0f", linewidths=0.5,
                cbar_kws={"label": "Curah Hujan (mm)"}, ax=ax)

    # Tambahkan garis putus-putus merah untuk bulan dicurigai
    if bulan_dicurigai:
        tahun_order = list(pivot.index)
        for b in bulan_dicurigai:
            thn = b["Tahun"]
            bln = b["Bulan"]
            if thn in tahun_order and 1 <= bln <= 12:
                row_idx = tahun_order.index(thn)
                col_idx = bln - 1
                rect = patches.Rectangle((col_idx, row_idx), 1, 1, linewidth=2,
                                         edgecolor="red", linestyle="--", facecolor="none")
                ax.add_patch(rect)

    ax.set_title(f"Heatmap Curah Hujan Bulanan (mm) - Pos {pos_utama}\n"
                 f"(Abu-abu = Data Hilang/NaN; Kotak Merah Putus-putus = Dicurigai Nol Palsu)")
    ax.set_xlabel("Bulan")
    ax.set_ylabel("Tahun")
    fig.tight_layout()

    out_file = output_dir / "grafik_heatmap_pos_utama.png"
    fig.savefig(out_file, dpi=200, bbox_inches="tight")
    plt.close(fig)
    return out_file


def plot_boxplot_bulanan(df_harian: pd.DataFrame, pos_utama: str, output_dir: Path) -> Path:
    """Boxplot variasi bulanan pos utama."""
    df_m = df_harian[[pos_utama]].copy().resample("ME").sum(min_count=20)
    df_m["bulan_num"] = df_m.index.month
    df_m["bulan_nama"] = df_m["bulan_num"].apply(lambda b: NAMA_BULAN_SINGKAT[b - 1])

    fig, ax = plt.subplots(figsize=(9, 4.5))
    sns.boxplot(data=df_m, x="bulan_nama", y=pos_utama, hue="bulan_nama",
                order=NAMA_BULAN_SINGKAT, palette="Blues", legend=False, ax=ax)
    sns.stripplot(data=df_m, x="bulan_nama", y=pos_utama,
                  order=NAMA_BULAN_SINGKAT, color="black", size=3.5, jitter=0.2, alpha=0.6, ax=ax)

    ax.set_title(f"Distribusi Variasi Curah Hujan Bulanan - Pos {pos_utama}")
    ax.set_xlabel("Bulan")
    ax.set_ylabel("Curah Hujan Bulanan (mm)")
    fig.tight_layout()

    out_file = output_dir / "grafik_boxplot_bulanan.png"
    fig.savefig(out_file, dpi=200)
    plt.close(fig)
    return out_file


def plot_overlay_perbandingan(df_harian: pd.DataFrame, pos_utama: str, pos_pembanding: List[str], output_dir: Path) -> Path:
    """Overlay total hujan tahunan pos utama vs pembanding."""
    df_thn = df_harian.resample("YE").sum(min_count=300)
    df_thn.index = df_thn.index.year

    fig, ax = plt.subplots(figsize=(10, 4.5))
    ax.plot(df_thn.index, df_thn[pos_utama], marker="s", linewidth=2.5, color="#1f77b4", label=f"{pos_utama} (Utama)")

    colors = ["#ff7f0e", "#2ca02c", "#d62728", "#9467bd", "#8c564b"]
    for idx, p in enumerate(pos_pembanding):
        c = colors[idx % len(colors)]
        ax.plot(df_thn.index, df_thn[p], marker="o", linestyle="--", linewidth=1.5, color=c, label=p, alpha=0.8)

    ax.set_title("Perbandingan Fluktuasi Curah Hujan Tahunan Antar Pos")
    ax.set_xlabel("Tahun")
    ax.set_ylabel("Total Hujan Tahunan (mm)")
    ax.legend(bbox_to_anchor=(1.02, 1), loc="upper left", frameon=True, fontsize=8)
    fig.tight_layout()

    out_file = output_dir / "grafik_overlay_tahunan.png"
    fig.savefig(out_file, dpi=200, bbox_inches="tight")
    plt.close(fig)
    return out_file


def plot_matriks_korelasi(df_harian: pd.DataFrame, output_dir: Path) -> Path:
    """Matriks korelasi Spearman bulanan antar pos."""
    df_bulanan = df_harian.resample("ME").sum(min_count=20)
    corr = df_bulanan.corr(method="spearman")

    fig, ax = plt.subplots(figsize=(7, 5.5))
    sns.heatmap(corr, annot=True, cmap="coolwarm", vmin=-1, vmax=1, fmt=".2f", linewidths=0.5, ax=ax)
    ax.set_title("Matriks Korelasi Spearman Antar Pos (Data Bulanan)")
    fig.tight_layout()

    out_file = output_dir / "grafik_matriks_korelasi.png"
    fig.savefig(out_file, dpi=200)
    plt.close(fig)
    return out_file


def plot_scatter_regresi(df_harian: pd.DataFrame, pos_utama: str, pos_pembanding: List[str], output_dir: Path) -> Path:
    """Scatter plot pos utama vs pembanding dengan garis regresi dan R2."""
    df_m = df_harian.resample("ME").sum(min_count=20)
    n_plots = len(pos_pembanding)
    fig, axes = plt.subplots(1, n_plots, figsize=(4.5 * n_plots, 4.0), sharey=True)
    if n_plots == 1:
        axes = [axes]

    for idx, p in enumerate(pos_pembanding):
        ax = axes[idx]
        sub = df_m[[pos_utama, p]].dropna()
        x = sub[p]
        y = sub[pos_utama]

        if len(sub) >= 3:
            slope, intercept = np.polyfit(x, y, 1)
            y_pred = slope * x + intercept
            r2 = 1 - np.sum((y - y_pred)**2) / np.sum((y - y.mean())**2)
            ax.scatter(x, y, color="#1f77b4", alpha=0.6, edgecolors="none")
            x_line = np.linspace(x.min(), x.max(), 100)
            ax.plot(x_line, slope * x_line + intercept, color="red", linestyle="--",
                    label=f"y = {slope:.2f}x + {intercept:.1f}\n$R^2$ = {r2:.3f}")
        else:
            ax.scatter(x, y, color="#1f77b4")

        ax.set_title(f"{pos_utama} vs {p}")
        ax.set_xlabel(f"{p} (mm)")
        if idx == 0:
            ax.set_ylabel(f"{pos_utama} (mm)")
        ax.legend(loc="upper left", frameon=True, fontsize=8)

    fig.tight_layout()
    out_file = output_dir / "grafik_scatter_regresi.png"
    fig.savefig(out_file, dpi=200)
    plt.close(fig)
    return out_file


def plot_kurva_massa_ganda_dan_rasio(
    dmc_dict: Dict,
    raps_dict: Dict,
    pos_utama: str,
    pos_pembanding: List[str],
    output_dir: Path
) -> Path:
    """
    A6: Kurva Massa Ganda untuk tiap pembanding & rerata, plus kurva Rasio Tahunan.
    """
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 4.8))

    # 1. Kurva Massa Ganda Rerata & Individual
    if dmc_dict.get("valid", False):
        cum_data = dmc_dict["cum_data"]
        y_utama = cum_data[f"cum_{pos_utama}"]
        x_rerata = cum_data["cum_rerata_pembanding"]

        # Garis terhadap rerata
        ax1.plot(x_rerata, y_utama, marker="s", color="#1f77b4", linewidth=2.5,
                 label=f"vs Rerata Pembanding ($R^2$={dmc_dict.get('r2_tunggal', 0):.2f})")

        # Garis terhadap pembanding individual
        colors = ["#ff7f0e", "#2ca02c", "#d62728", "#9467bd"]
        for idx, pb in enumerate(pos_pembanding):
            if f"cum_{pb}" in cum_data.columns:
                info_pb = dmc_dict["kurva_per_pembanding"].get(pb, {})
                c = colors[idx % len(colors)]
                ax1.plot(cum_data[f"cum_{pb}"], y_utama, linestyle="--", color=c, alpha=0.7,
                         label=f"vs {pb} ($R^2$={info_pb.get('r2', 0):.2f})")

        ax1.set_title(f"Kurva Massa Ganda Kumulatif - Pos {pos_utama}")
        ax1.set_xlabel("Kumulatif Pembanding (mm)")
        ax1.set_ylabel(f"Kumulatif {pos_utama} (mm)")
        ax1.legend(loc="upper left", frameon=True, fontsize=7.5)
    else:
        ax1.text(0.5, 0.5, "Data Tidak Cukup untuk Kurva Massa Ganda", ha="center", va="center")

    # 2. Grafik Rasio Tahunan (Pos Utama / Rerata Pembanding)
    if dmc_dict.get("valid", False):
        rasio_series = dmc_dict["rasio_tahunan_series"]
        ax2.plot(rasio_series.index, rasio_series.values, marker="o", color="#d62728", linewidth=1.8, label="Rasio Tahunan")
        ax2.axhline(1.0, color="black", linestyle="--", alpha=0.5, label="Rasio = 1.0 (Identik)")
        ax2.axhline(dmc_dict["rasio_rata2"], color="blue", linestyle=":", label=f"Rerata Rasio ({dmc_dict['rasio_rata2']:.2f})")

        ax2.set_title(f"Fluktuasi Rasio Tahunan ({pos_utama} / Rerata Pembanding)")
        ax2.set_xlabel("Tahun")
        ax2.set_ylabel("Rasio")
        ax2.legend(loc="upper right", frameon=True, fontsize=8)
    else:
        ax2.text(0.5, 0.5, "Data Tidak Cukup untuk Rasio Tahunan", ha="center", va="center")

    fig.tight_layout()
    out_file = output_dir / "grafik_massa_ganda_rasio.png"
    fig.savefig(out_file, dpi=200)
    plt.close(fig)
    return out_file


def plot_kurva_raps(raps_dict: Dict, pos_utama: str, output_dir: Path) -> Path:
    """Kurva RAPS dengan batas kritis tabel Buishand dinamis."""
    fig, ax = plt.subplots(figsize=(9, 4.2))

    if raps_dict.get("valid", False):
        df_raps = raps_dict["df_raps"]
        sk = df_raps["RAPS (S_k*)"]
        tahun = df_raps.index
        n = raps_dict["n"]

        ax.plot(tahun, sk, marker="s", color="#1f77b4", linewidth=2, label="Nilai RAPS ($S_k^*$)")
        ax.axhline(0, color="gray", linestyle="-", linewidth=0.8)

        # Batas kritis Q * sqrt(n)
        q_limit = raps_dict["Q_kritis"] * np.sqrt(n)
        ax.axhline(q_limit, color="red", linestyle="--", alpha=0.7, label=f"Batas Kritis Q (±{q_limit:.2f})")
        ax.axhline(-q_limit, color="red", linestyle="--", alpha=0.7)

        ax.set_title(f"Kurva RAPS (Rescaled Adjusted Partial Sums) - Pos {pos_utama}\n"
                     f"Status: {'KONSISTEN' if raps_dict['konsisten'] else 'PERLU KOREKSI'} (n={n}, α={raps_dict.get('alpha', 0.05)})")
        ax.set_xlabel("Tahun")
        ax.set_ylabel("Nilai RAPS ($S_k^*$)")
        ax.legend(loc="upper right", frameon=True, fontsize=8)
    else:
        ax.text(0.5, 0.5, "Data Tidak Cukup untuk RAPS", ha="center", va="center")

    fig.tight_layout()
    out_file = output_dir / "grafik_raps.png"
    fig.savefig(out_file, dpi=200)
    plt.close(fig)
    return out_file


def plot_hhmt_timeseries(df_hhmt: pd.DataFrame, output_dir: Path) -> Path:
    """
    B5: Visualisasi HHMT per tahun per pos dengan penanda warna O (merah) dan D (kuning).
    """
    fig, ax = plt.subplots(figsize=(10, 4.5))

    pos_list = df_hhmt["Pos Hujan"].unique()
    colors = ["#1f77b4", "#ff7f0e", "#2ca02c", "#9467bd", "#8c564b"]

    for idx, pos in enumerate(pos_list):
        sub = df_hhmt[df_hhmt["Pos Hujan"] == pos].copy()
        # Filter nilai numerik
        sub["val_num"] = pd.to_numeric(sub["HHMT (mm)"], errors="coerce")
        c = colors[idx % len(colors)]
        ax.plot(sub["Tahun"], sub["val_num"], marker="o", markersize=4, linestyle="-",
                color=c, label=pos, alpha=0.75)

        # Tandai titik merah (Over / Anomali O)
        red_pts = sub[sub["_warna_hex"] == config.WARNA_HHMT_MERAH]
        if not red_pts.empty:
            ax.scatter(red_pts["Tahun"], red_pts["val_num"], color="red", s=70,
                       edgecolors="black", zorder=5, label=f"Anomali O ({pos})" if idx==0 else None)

        # Tandai titik kuning (Duplikat D)
        yel_pts = sub[sub["_warna_hex"] == config.WARNA_HHMT_KUNING]
        if not yel_pts.empty:
            ax.scatter(yel_pts["Tahun"], yel_pts["val_num"], color="#ffc107", s=60,
                       edgecolors="black", marker="s", zorder=4, label=f"Duplikat D ({pos})" if idx==0 else None)

    ax.set_title("Deret Hujan Harian Maksimum Tahunan (HHMT) per Pos")
    ax.set_xlabel("Tahun")
    ax.set_ylabel("HHMT (mm)")
    ax.legend(bbox_to_anchor=(1.02, 1), loc="upper left", frameon=True, fontsize=8)
    fig.tight_layout()

    out_file = output_dir / "grafik_hhmt_timeseries.png"
    fig.savefig(out_file, dpi=200, bbox_inches="tight")
    plt.close(fig)
    return out_file


# ==============================================================================
# HEATMAP KELENGKAPAN & HUJAN BULANAN 2 VERSI (DATA MENTAH vs PIPELINE)
# ==============================================================================

def hitung_matriks_heatmap_pipeline(
    df_harian: pd.DataFrame,
    pos_nama: str,
) -> Dict[str, pd.DataFrame]:
    """
    Menghitung matriks tahun x bulan (Jan..Des) dari data hasil pipeline:
    - matriks_kelengkapan: persentase hari terisi (penyebut = jumlah hari kalender bulan itu)
    - matriks_total: total curah hujan bulanan (mm); NaN jika 0 hari terisi.
    """
    tahun_list = sorted(df_harian.index.year.unique())
    mat_kel = pd.DataFrame(index=tahun_list, columns=NAMA_BULAN_SINGKAT, dtype=float)
    mat_tot = pd.DataFrame(index=tahun_list, columns=NAMA_BULAN_SINGKAT, dtype=float)

    if pos_nama not in df_harian.columns or df_harian.empty:
        mat_kel.index.name = "Tahun"
        mat_tot.index.name = "Tahun"
        return {"matriks_kelengkapan": mat_kel, "matriks_total": mat_tot}

    s = df_harian[pos_nama]
    for thn in tahun_list:
        for bln in range(1, 13):
            col_name = NAMA_BULAN_SINGKAT[bln - 1]
            n_kal = calendar.monthrange(int(thn), bln)[1]
            sub = s[(s.index.year == thn) & (s.index.month == bln)].dropna()
            n_valid = len(sub)
            mat_kel.loc[thn, col_name] = round((n_valid / n_kal) * 100.0, 1)
            mat_tot.loc[thn, col_name] = round(float(sub.sum()), 1) if n_valid > 0 else np.nan

    mat_kel.index.name = "Tahun"
    mat_tot.index.name = "Tahun"
    return {"matriks_kelengkapan": mat_kel, "matriks_total": mat_tot}


def plot_heatmap_dua_panel(
    mat_kelengkapan: pd.DataFrame,
    mat_total: pd.DataFrame,
    pos_nama: str,
    mode: str,
    output_path: Path,
    vmax_total_gabungan: float,
    mat_sentinel: Optional[pd.DataFrame] = None,
    bulan_dicurigai: Optional[List[Dict]] = None,
    keterangan_bawah: str = "",
) -> Path:
    """
    Menggambar heatmap 2 panel (Kelengkapan % & Hujan Bulanan mm) dengan tata letak,
    ukuran, dan skala warna seragam antara Versi A (Data Mentah) dan Versi B (Pipeline).
    Palet biru-kuning ramah cetak hitam-putih (YlGnBu).
    """
    n_tahun = max(1, len(mat_kelengkapan.index))
    n_sel = n_tahun * 12
    tampil_angka_sel = n_sel <= 150
    fig_h = max(4.6, min(11.0, 2.2 + n_tahun * 0.36))

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.5, fig_h), sharey=True)
    cmap_kel = sns.color_palette("YlGnBu", as_cmap=True)
    cmap_kel.set_bad(color="#E0E0E0")
    cmap_tot = sns.color_palette("YlGnBu", as_cmap=True)
    cmap_tot.set_bad(color="#E0E0E0")

    vmax_tot = max(10.0, float(vmax_total_gabungan)) if np.isfinite(vmax_total_gabungan) else 100.0

    # Panel 1: Kelengkapan (%)
    sns.heatmap(
        mat_kelengkapan.astype(float),
        cmap=cmap_kel,
        vmin=0.0,
        vmax=100.0,
        annot=tampil_angka_sel,
        fmt=".0f",
        annot_kws={"size": 7.5},
        linewidths=0.5,
        linecolor="#CCCCCC",
        cbar_kws={"label": "Kelengkapan (%)", "shrink": 0.9},
        ax=ax1,
    )
    ax1.set_title("Panel 1: Kelengkapan Hari Terisi (%)", fontsize=11, fontweight="bold", pad=8)
    ax1.set_xlabel("Bulan")
    ax1.set_ylabel("Tahun")

    # Panel 2: Total Curah Hujan Bulanan (mm)
    sns.heatmap(
        mat_total.astype(float),
        cmap=cmap_tot,
        vmin=0.0,
        vmax=vmax_tot,
        annot=tampil_angka_sel,
        fmt=".0f",
        annot_kws={"size": 7.5},
        linewidths=0.5,
        linecolor="#CCCCCC",
        cbar_kws={"label": "Total Hujan Bulanan (mm)", "shrink": 0.9},
        ax=ax2,
    )
    ax2.set_title(f"Panel 2: Curah Hujan Bulanan (mm, maks={vmax_tot:.0f})", fontsize=11, fontweight="bold", pad=8)
    ax2.set_xlabel("Bulan")
    ax2.set_ylabel("")

    tahun_order = list(mat_kelengkapan.index)

    # Jika jumlah sel > 150, tampilkan angka total tahunan di sisi kanan panel 2
    if not tampil_angka_sel:
        row_totals = mat_total.sum(axis=1, min_count=1)
        for r_idx, thn in enumerate(tahun_order):
            tot_v = row_totals.loc[thn]
            lbl_v = f"{tot_v:.0f}" if pd.notna(tot_v) else "-"
            ax2.text(12.15, r_idx + 0.5, lbl_v, va="center", ha="left", fontsize=7.5, color="#1E293B")
        ax2.text(12.15, -0.35, "Total/thn", va="bottom", ha="left", fontsize=7.5, fontweight="bold", color="#1E293B")

    # Penanda sel sentinel pada Versi A (arsir diagonal)
    if mode == "mentah" and mat_sentinel is not None and not mat_sentinel.empty:
        for r_idx, thn in enumerate(tahun_order):
            if thn not in mat_sentinel.index:
                continue
            for c_idx, col_name in enumerate(NAMA_BULAN_SINGKAT):
                n_sen = int(mat_sentinel.loc[thn, col_name]) if col_name in mat_sentinel.columns else 0
                if n_sen > 0:
                    for ax_cur in (ax1, ax2):
                        rect = patches.Rectangle(
                            (c_idx, r_idx), 1, 1,
                            linewidth=1.3, edgecolor="#B45309", facecolor="none", hatch="///",
                        )
                        ax_cur.add_patch(rect)

    # Penanda bulan dicurigai A2 pada Versi B (kotak merah putus-putus)
    if mode == "pipeline" and bulan_dicurigai:
        for b in bulan_dicurigai:
            thn = b.get("Tahun")
            bln = b.get("Bulan")
            if thn in tahun_order and bln is not None and 1 <= int(bln) <= 12:
                r_idx = tahun_order.index(thn)
                c_idx = int(bln) - 1
                rect = patches.Rectangle(
                    (c_idx, r_idx), 1, 1,
                    linewidth=2.0, edgecolor="red", linestyle="--", facecolor="none",
                )
                ax2.add_patch(rect)

    judul_mode = "Versi A: Data Mentah (Sebelum Pipeline)" if mode == "mentah" else "Versi B: Data Pipeline (Setelah Pembersihan)"
    fig.suptitle(f"Heatmap Kelengkapan & Hujan Bulanan — {pos_nama} ({judul_mode})", fontsize=13, fontweight="bold", y=0.98)
    if keterangan_bawah:
        fig.text(0.5, 0.01, keterangan_bawah, ha="center", va="bottom", fontsize=8.5, color="#334155")

    fig.tight_layout(rect=[0, 0.05 if keterangan_bawah else 0.01, 0.96 if not tampil_angka_sel else 1.0, 0.93])
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=200, bbox_inches="tight")
    plt.close(fig)
    return output_path


def plot_heatmap_selisih(
    mat_kel_a: pd.DataFrame,
    mat_tot_a: pd.DataFrame,
    mat_kel_b: pd.DataFrame,
    mat_tot_b: pd.DataFrame,
    pos_nama: str,
    output_path: Path,
    total_sentinel: int = 0,
    duplikat_tanggal: int = 0,
    n_bulan_a2: int = 0,
) -> Dict[str, Any]:
    """
    Menggambar heatmap ke-3 'Selisih (Versi B - Versi A)' hanya jika ada perubahan.
    Jika tidak ada sel yang berubah, mengembalikan ada_selisih=False dan tidak menggambar peta kosong.
    """
    idx_union = sorted(set(mat_kel_a.index).union(set(mat_kel_b.index)))
    kel_a = mat_kel_a.reindex(index=idx_union, columns=NAMA_BULAN_SINGKAT)
    kel_b = mat_kel_b.reindex(index=idx_union, columns=NAMA_BULAN_SINGKAT)
    tot_a = mat_tot_a.reindex(index=idx_union, columns=NAMA_BULAN_SINGKAT)
    tot_b = mat_tot_b.reindex(index=idx_union, columns=NAMA_BULAN_SINGKAT)

    diff_kel = kel_b - kel_a
    diff_tot = tot_b.fillna(0.0) - tot_a.fillna(0.0)

    mask_kel_berubah = diff_kel.abs() > 0.05
    mask_tot_berubah = (diff_tot.abs() > 0.05) | (tot_a.isna() != tot_b.isna())
    n_sel_kel = int(mask_kel_berubah.sum().sum())
    n_sel_tot = int(mask_tot_berubah.sum().sum())
    n_sel_berubah = int((mask_kel_berubah | mask_tot_berubah).sum().sum())

    if n_sel_berubah == 0 and total_sentinel == 0 and duplikat_tanggal == 0 and n_bulan_a2 == 0:
        return {
            "ada_selisih": False,
            "path": None,
            "n_sel_berubah": 0,
            "pesan": "Tidak ada perubahan akibat pipeline.",
        }

    # Mask sel yang tidak berubah sebagai NaN agar tampil putih/abu netral
    diff_kel_plot = diff_kel.where(mask_kel_berubah, np.nan)
    diff_tot_plot = diff_tot.where(mask_tot_berubah, np.nan)

    n_tahun = max(1, len(idx_union))
    tampil_angka = (n_tahun * 12) <= 150
    fig_h = max(4.6, min(11.0, 2.2 + n_tahun * 0.36))
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.5, fig_h), sharey=True)

    cmap_d = sns.color_palette("RdBu_r", as_cmap=True)
    cmap_d.set_bad(color="#F8FAFC")

    max_dk = float(np.nanmax(np.abs(diff_kel_plot.values))) if n_sel_kel > 0 else 10.0
    max_dt = float(np.nanmax(np.abs(diff_tot_plot.values))) if n_sel_tot > 0 else 10.0
    max_dk = max(1.0, max_dk)
    max_dt = max(1.0, max_dt)

    sns.heatmap(
        diff_kel_plot.astype(float), cmap=cmap_d, vmin=-max_dk, vmax=max_dk,
        annot=tampil_angka, fmt="+.1f", annot_kws={"size": 7.5},
        linewidths=0.5, linecolor="#CBD5E1",
        cbar_kws={"label": "Selisih Kelengkapan (%)", "shrink": 0.9}, ax=ax1,
    )
    ax1.set_title(f"Selisih Kelengkapan (B - A): {n_sel_kel} sel berubah", fontsize=11, fontweight="bold", pad=8)
    ax1.set_xlabel("Bulan")
    ax1.set_ylabel("Tahun")

    sns.heatmap(
        diff_tot_plot.astype(float), cmap=cmap_d, vmin=-max_dt, vmax=max_dt,
        annot=tampil_angka, fmt="+.1f", annot_kws={"size": 7.5},
        linewidths=0.5, linecolor="#CBD5E1",
        cbar_kws={"label": "Selisih Total Hujan (mm)", "shrink": 0.9}, ax=ax2,
    )
    ax2.set_title(f"Selisih Hujan Bulanan (B - A): {n_sel_tot} sel berubah", fontsize=11, fontweight="bold", pad=8)
    ax2.set_xlabel("Bulan")
    ax2.set_ylabel("")

    ket = (
        f"Sel berubah: {n_sel_berubah} bulan | Kode sentinel dibersihkan: {total_sentinel} sel | "
        f"Duplikat tanggal ditangani: {duplikat_tanggal} baris | Bulan nol palsu ditandai (A2): {n_bulan_a2} bulan"
    )
    fig.suptitle(f"Selisih Pipeline (Versi B - Versi A) — Pos {pos_nama}", fontsize=13, fontweight="bold", y=0.98)
    fig.text(0.5, 0.01, ket, ha="center", va="bottom", fontsize=8.8, color="#334155")
    fig.tight_layout(rect=[0, 0.05, 1.0, 0.93])

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=200, bbox_inches="tight")
    plt.close(fig)
    return {
        "ada_selisih": True,
        "path": output_path,
        "n_sel_berubah": n_sel_berubah,
        "pesan": ket,
    }


# ==============================================================================
# GRAFIK UJI STATISTIK RESMI MODUL 1
# ==============================================================================

def plot_modul1_outlier(modul1_res: Dict[str, Any], output_dir: Path) -> Path:
    """Grafik Uji Outlier WRC (1981): log10(HHMT) dengan garis Y_H dan Y_L."""
    out = modul1_res.get("outlier", {})
    s_awal = modul1_res.get("seri_awal", pd.Series(dtype=float))
    pos = modul1_res.get("pos_utama", "Pos")

    fig, ax = plt.subplots(figsize=(9.5, 4.4))
    if out.get("valid") and not s_awal.empty:
        tahun = s_awal.index.values.astype(int)
        y_vals = np.log10(s_awal.values.astype(float))
        ax.plot(tahun, y_vals, marker="o", color="#1D4ED8", linewidth=1.6, label="log10(HHMT)")
        ax.axhline(out["ybar"], color="#64748B", linestyle=":", linewidth=1.4, label=f"ybar = {out['ybar']:.3f}")
        if out.get("periksa_atas"):
            ax.axhline(out["Y_H"], color="#DC2626", linestyle="--", linewidth=1.6,
                       label=f"Batas Atas Y_H = {out['Y_H']:.3f} ({out['batas_atas_mm']:.1f} mm)")
        if out.get("periksa_bawah"):
            ax.axhline(out["Y_L"], color="#D97706", linestyle="--", linewidth=1.6,
                       label=f"Batas Bawah Y_L = {out['Y_L']:.3f} ({out['batas_bawah_mm']:.1f} mm)")

        for item in out.get("daftar_outlier", []):
            clr = "#DC2626" if "Atas" in item["Jenis"] else "#D97706"
            ax.scatter([item["Tahun"]], [item["log10(HHMT)"]], color=clr, s=90, edgecolors="black", zorder=6)
            ax.annotate(str(item["Tahun"]), (item["Tahun"], item["log10(HHMT)"]),
                        textcoords="offset points", xytext=(0, 8), ha="center", fontsize=8, fontweight="bold")

        ax.set_title(f"Uji Outlier WRC (1981) — {pos} (n={out['n']}, Cs={out['Cs']:.3f}, Kn={out['Kn']:.3f})")
        ax.set_xlabel("Tahun")
        ax.set_ylabel("log10(HHMT)")
        ax.legend(loc="best", frameon=True, fontsize=8)
    else:
        ax.text(0.5, 0.5, out.get("kesimpulan", "Uji outlier tidak dapat dijalankan"), ha="center", va="center", fontsize=11)
        ax.set_title(f"Uji Outlier WRC (1981) — {pos}")

    fig.tight_layout()
    out_file = output_dir / "grafik_modul1_outlier.png"
    fig.savefig(out_file, dpi=200)
    plt.close(fig)
    return out_file


def plot_modul1_trend(modul1_res: Dict[str, Any], output_dir: Path) -> Path:
    """Grafik Uji Trend Spearman Modul 1: HHMT vs Tahun + ringkasan Rsp dan tt."""
    tr = modul1_res.get("trend", {})
    s_uji = modul1_res.get("seri_uji", pd.Series(dtype=float))
    pos = modul1_res.get("pos_utama", "Pos")

    fig, ax = plt.subplots(figsize=(9.5, 4.4))
    if tr.get("valid") and not s_uji.empty:
        tahun = s_uji.index.values.astype(int)
        vals = s_uji.values.astype(float)
        ax.plot(tahun, vals, marker="o", color="#0F766E", linewidth=1.8, label="HHMT Uji (mm)")
        if len(tahun) >= 2:
            slope, intercept = np.polyfit(tahun, vals, 1)
            ax.plot(tahun, slope * tahun + intercept, color="#DC2626", linestyle="--", linewidth=1.4, label="Garis Kecenderungan Linier")
        box_txt = (
            f"n = {tr['n']} | Rsp = {tr['Rsp']:.4f}\n"
            f"tt = {tr['tt_str']} | t kritis = [{tr['t_kritis_bawah']:.3f}, {tr['t_kritis_atas']:.3f}]\n"
            f"Kesimpulan: {tr['kesimpulan']}"
        )
        ax.text(0.02, 0.96, box_txt, transform=ax.transAxes, va="top", ha="left", fontsize=8.5,
                bbox=dict(boxstyle="round,pad=0.4", facecolor="#F8FAFC", edgecolor="#CBD5E1"))
        ax.set_title(f"Uji Trend Spearman (Modul 1) — {pos}")
        ax.set_xlabel("Tahun")
        ax.set_ylabel("HHMT (mm)")
        ax.legend(loc="lower right", frameon=True, fontsize=8)
    else:
        ax.text(0.5, 0.5, tr.get("kesimpulan", "Uji trend tidak dapat dijalankan"), ha="center", va="center", fontsize=11)
        ax.set_title(f"Uji Trend Spearman (Modul 1) — {pos}")

    fig.tight_layout()
    out_file = output_dir / "grafik_modul1_trend.png"
    fig.savefig(out_file, dpi=200)
    plt.close(fig)
    return out_file


def plot_modul1_stabilitas(modul1_res: Dict[str, Any], output_dir: Path) -> Path:
    """Grafik Uji Stabilitas Varians (F) dan Mean (t) Split-Half Modul 1."""
    st = modul1_res.get("stabilitas", {})
    s_uji = modul1_res.get("seri_uji", pd.Series(dtype=float))
    pos = modul1_res.get("pos_utama", "Pos")

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 4.3))
    if st.get("valid") and not s_uji.empty:
        n1 = st["n1"]
        tahun = s_uji.index.values.astype(int)
        vals = s_uji.values.astype(float)
        ax1.plot(tahun[:n1], vals[:n1], marker="o", color="#1D4ED8", label=f"Bagian 1 (n1={n1})")
        ax1.plot(tahun[n1:], vals[n1:], marker="s", color="#D97706", label=f"Bagian 2 (n2={st['n2']})")
        ax1.axhline(st["mean1"], xmin=0.02, xmax=0.48, color="#1D4ED8", linestyle="--", linewidth=1.6)
        ax1.axhline(st["mean2"], xmin=0.52, xmax=0.98, color="#D97706", linestyle="--", linewidth=1.6)
        ax1.set_title(f"Pembagian Seri Kronologis (Uji t = {st['tt']:.3f})")
        ax1.set_xlabel("Tahun")
        ax1.set_ylabel("HHMT (mm)")
        ax1.legend(loc="best", frameon=True, fontsize=8)

        labels = ["Bagian 1", "Bagian 2"]
        means = [st["mean1"], st["mean2"]]
        stds = [st["s1"], st["s2"]]
        ax2.bar(labels, means, yerr=stds, capsize=5, color=["#3B82F6", "#F59E0B"], alpha=0.85, edgecolor="#1E293B")
        ax2.set_title(f"Mean ± Simpangan Baku (Ft = {st['Ft_str']})")
        ax2.set_ylabel("HHMT (mm)")
        info = (
            f"Uji F: {st['kesimpulan_f']}\n"
            f"Uji t (pooled): {st['kesimpulan_t']}"
        )
        ax2.text(0.5, 0.95, info, transform=ax2.transAxes, ha="center", va="top", fontsize=8,
                 bbox=dict(boxstyle="round,pad=0.35", facecolor="#F8FAFC", edgecolor="#CBD5E1"))
    else:
        ax1.text(0.5, 0.5, st.get("peringatan", "Uji stabilitas tidak dapat dijalankan"), ha="center", va="center")
        ax2.axis("off")

    fig.suptitle(f"Uji Stabilitas Varians & Mean (Modul 1) — {pos}", fontsize=11.5, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.94])
    out_file = output_dir / "grafik_modul1_stabilitas.png"
    fig.savefig(out_file, dpi=200)
    plt.close(fig)
    return out_file


def plot_modul1_independensi(modul1_res: Dict[str, Any], output_dir: Path) -> Path:
    """Grafik Uji Independensi Box-Jenkins Modul 1: x_i vs x_{i+1} dan batas [L, U]."""
    ind = modul1_res.get("independensi", {})
    s_uji = modul1_res.get("seri_uji", pd.Series(dtype=float))
    pos = modul1_res.get("pos_utama", "Pos")

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 4.3))
    if ind.get("valid") and len(s_uji) >= 3:
        x = s_uji.values.astype(float)
        ax1.scatter(x[:-1], x[1:], color="#2563EB", alpha=0.8, edgecolors="#1E293B")
        ax1.set_title("Scatter Korelasi Serial Lag-1 ($x_i$ vs $x_{i+1}$)")
        ax1.set_xlabel("$HHMT_i$ (mm)")
        ax1.set_ylabel("$HHMT_{i+1}$ (mm)")

        ax2.barh(["r1 Lag-1"], [ind["r1"]], color="#10B981" if ind["independen"] else "#EF4444", height=0.35)
        ax2.axvline(ind["L"], color="#DC2626", linestyle="--", linewidth=1.6, label=f"Batas Bawah L = {ind['L']:.3f}")
        ax2.axvline(ind["U"], color="#DC2626", linestyle="--", linewidth=1.6, label=f"Batas Atas U = {ind['U']:.3f}")
        ax2.axvline(0.0, color="#64748B", linestyle=":", linewidth=1.0)
        ax2.set_xlim(min(-0.8, ind["L"] - 0.15), max(0.8, ind["U"] + 0.15))
        ax2.set_title(f"Nilai r1 = {ind['r1']:.4f} | {ind['kesimpulan']}")
        ax2.legend(loc="lower right", frameon=True, fontsize=8)
    else:
        ax1.text(0.5, 0.5, ind.get("kesimpulan", "Uji independensi tidak dapat dijalankan"), ha="center", va="center")
        ax2.axis("off")

    fig.suptitle(f"Uji Independensi Korelasi Serial (Modul 1) — {pos}", fontsize=11.5, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.94])
    out_file = output_dir / "grafik_modul1_independensi.png"
    fig.savefig(out_file, dpi=200)
    plt.close(fig)
    return out_file
