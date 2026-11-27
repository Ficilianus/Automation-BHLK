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

from pathlib import Path
from typing import Dict, List, Optional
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
