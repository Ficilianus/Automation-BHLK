"""
Modul Stats Tests: Pengujian statistik hidrologi lengkap sesuai perbaikan:
- Uji Spearman 3 varian (Bulanan Mentah, Anomali Bulanan, Tahunan) dengan format p < 0.001 (A7)
- Uji Tren Mann-Kendall & Sen's slope + Spearman tren
- Deteksi Outlier 3 metode (IQR, Modified Z, Grubbs) dengan hitungan irisan (A3)
- Uji Independensi dengan derajat bebas df = n_pairs - 2 (Soewarno & Pearson) (A8)
- Uji Homogenitas 6 metode lengkap (Uji F, Uji t, Pettitt, SNHT, Buishand, von Neumann) (A3)
- Analisis Sensitivitas eksklusi tahun dicurigai (A2)
"""

from typing import Dict, List, Tuple, Optional
import numpy as np
import pandas as pd
from scipy import stats
import config


# ==============================================================================
# 7. UJI SPEARMAN 3 VARIAN (A7) & TREN
# ==============================================================================

def format_p_value(p: float) -> str:
    """Format p-value: nilai < 0.001 ditampilkan sebagai '< 0.001'."""
    if pd.isna(p):
        return "-"
    if p < 0.001:
        return "< 0.001"
    return f"{p:.4f}"


def uji_spearman_antar_pos_lengkap(
    df_harian: pd.DataFrame,
    pos_utama: str,
    pos_pembanding: List[str]
) -> pd.DataFrame:
    """
    Menghitung korelasi Spearman 3 varian:
    (1) Data Bulanan Mentah
    (2) Anomali Bulanan (nilai bulanan dikurangi rata-rata bulan bersangkutan)
    (3) Total Tahunan
    """
    df_m = df_harian.resample("ME").sum(min_count=20)
    # Anomali bulanan
    klim = df_m.groupby(df_m.index.month).transform("mean")
    df_anomali = df_m - klim
    # Tahunan
    df_y = df_harian.resample("YE").sum(min_count=300)

    hasil = []
    for pb in pos_pembanding:
        # 1. Bulanan Mentah
        sub_m = df_m[[pos_utama, pb]].dropna()
        if len(sub_m) >= 5:
            rho_m, p_m = stats.spearmanr(sub_m[pos_utama], sub_m[pb])
            hasil.append({
                "Pasangan Pos": f"{pos_utama} vs {pb}",
                "Varian Data": "Bulanan Mentah",
                "Jumlah Data (n)": len(sub_m),
                "Koefisien Rho": round(float(rho_m), 3),
                "P-Value": format_p_value(p_m),
                "Keputusan": "Signifikan (H0 ditolak)" if p_m < 0.05 else "Tidak Signifikan",
                "Kekuatan": "Sangat Kuat" if abs(rho_m) >= 0.8 else ("Kuat" if abs(rho_m) >= 0.6 else "Sedang")
            })

        # 2. Anomali Bulanan
        sub_anom = df_anomali[[pos_utama, pb]].dropna()
        if len(sub_anom) >= 5:
            rho_a, p_a = stats.spearmanr(sub_anom[pos_utama], sub_anom[pb])
            hasil.append({
                "Pasangan Pos": f"{pos_utama} vs {pb}",
                "Varian Data": "Anomali Bulanan",
                "Jumlah Data (n)": len(sub_anom),
                "Koefisien Rho": round(float(rho_a), 3),
                "P-Value": format_p_value(p_a),
                "Keputusan": "Signifikan (H0 ditolak)" if p_a < 0.05 else "Tidak Signifikan",
                "Kekuatan": "Sangat Kuat" if abs(rho_a) >= 0.8 else ("Kuat" if abs(rho_a) >= 0.6 else "Sedang")
            })

        # 3. Total Tahunan
        sub_y = df_y[[pos_utama, pb]].dropna()
        if len(sub_y) >= 5:
            rho_y, p_y = stats.spearmanr(sub_y[pos_utama], sub_y[pb])
            hasil.append({
                "Pasangan Pos": f"{pos_utama} vs {pb}",
                "Varian Data": "Total Tahunan",
                "Jumlah Data (n)": len(sub_y),
                "Koefisien Rho": round(float(rho_y), 3),
                "P-Value": format_p_value(p_y),
                "Keputusan": "Signifikan (H0 ditolak)" if p_y < 0.05 else "Tidak Signifikan",
                "Kekuatan": "Sangat Kuat" if abs(rho_y) >= 0.8 else ("Kuat" if abs(rho_y) >= 0.6 else "Sedang")
            })

    return pd.DataFrame(hasil)


def uji_tren_mann_kendall_dan_spearman(s_tahunan: pd.Series, alpha: float = 0.05) -> Dict:
    """Uji tren waktu: Spearman Rank vs Tahun dan Mann-Kendall + Sen's slope."""
    s = s_tahunan.dropna().sort_index()
    n = len(s)
    if n < 5:
        return {"valid": False, "pesan": f"Data tahunan tidak cukup untuk uji tren (n={n} < 5)."}

    tahun = s.index.values.astype(float)
    nilai = s.values

    # Spearman rank terhadap tahun
    rho, p_spearman = stats.spearmanr(tahun, nilai)

    # Mann-Kendall
    s_stat = 0
    slopes = []
    for i in range(n - 1):
        for j in range(i + 1, n):
            diff = nilai[j] - nilai[i]
            s_stat += int(np.sign(diff))
            dx = tahun[j] - tahun[i]
            if dx != 0:
                slopes.append(diff / dx)

    sen_slope = float(np.median(slopes)) if slopes else 0.0
    var_s = (n * (n - 1) * (2 * n + 5)) / 18.0

    if s_stat > 0:
        z_mk = (s_stat - 1) / np.sqrt(var_s)
    elif s_stat < 0:
        z_mk = (s_stat + 1) / np.sqrt(var_s)
    else:
        z_mk = 0.0

    p_mk = float(2 * (1 - stats.norm.cdf(abs(z_mk))))
    ada_tren = (p_mk < alpha) or (p_spearman < alpha)
    arah = "Naik (Positif)" if s_stat > 0 else ("Turun (Negatif)" if s_stat < 0 else "Stabil")

    return {
        "valid": True,
        "n": n,
        "spearman_rho": round(float(rho), 3),
        "spearman_p": format_p_value(p_spearman),
        "mk_stat_s": int(s_stat),
        "mk_z": round(float(z_mk), 3),
        "mk_p": format_p_value(p_mk),
        "sen_slope": round(sen_slope, 2),
        "ada_tren": ada_tren,
        "arah_tren": arah if ada_tren else "Tidak Ada Tren Signifikan"
    }


# ==============================================================================
# 8. DETEKSI OUTLIER 3 METODE DENGAN IRISAN (A3)
# ==============================================================================

def deteksi_outlier_multi_metode_lengkap(
    df: pd.DataFrame,
    pos_utama: str,
    ambang_mad: float = 3.5
) -> Tuple[pd.DataFrame, Dict]:
    """
    Deteksi pencilan harian dan tahunan:
    - IQR (Tukey 1.5x) pada hari hujan >= 1 mm
    - Modified Z-score MAD (ambang 3.5)
    - Grubbs-Beck Test pada hujan maksimum tahunan (log-transformed)
    Melaporkan jumlah per metode dan irisan secara transparan.
    """
    s_harian = df[pos_utama].dropna()
    rain_days = s_harian[s_harian >= 1.0]

    if len(rain_days) < 10:
        return pd.DataFrame(), {}

    # 1. IQR
    q1 = float(rain_days.quantile(0.25))
    q3 = float(rain_days.quantile(0.75))
    iqr = q3 - q1
    batas_iqr = q3 + 1.5 * iqr
    outliers_iqr = rain_days[rain_days > batas_iqr]

    # 2. Modified Z-score MAD
    med = float(rain_days.median())
    mad = float(np.median(np.abs(rain_days - med)))
    if mad == 0:
        mad = float(np.mean(np.abs(rain_days - med)))
    mod_z = 0.6745 * np.abs(rain_days - med) / mad if mad > 0 else np.zeros(len(rain_days))
    outlier_mad_mask = mod_z > ambang_mad
    outliers_mad = rain_days[outlier_mad_mask]

    # Irisan IQR & MAD
    irisan_iqr_mad = outliers_iqr.index.intersection(outliers_mad.index)
    union_idx = outliers_iqr.index.union(outliers_mad.index)

    tabel_outlier = []
    for idx in union_idx:
        val = rain_days.loc[idx]
        metode_list = []
        if idx in outliers_iqr.index:
            metode_list.append("IQR (Tukey)")
        if idx in outliers_mad.index:
            metode_list.append(f"Modified Z ({mod_z.loc[idx]:.1f})")

        tabel_outlier.append({
            "Tanggal": idx.strftime("%Y-%m-%d"),
            "Pos": pos_utama,
            "Nilai (mm)": round(val, 1),
            "Metode yang Menandai": ", ".join(metode_list),
            "Rekomendasi": "Pertahankan & verifikasi catatan lapangan"
        })

    # 3. Grubbs Test pada Maksimum Tahunan
    max_tahunan = df[pos_utama].groupby(df.index.year).max().dropna()
    grubbs_info = {}
    if len(max_tahunan) >= 5:
        log_m = np.log10(max_tahunan.values)
        n_g = len(log_m)
        mean_g = np.mean(log_m)
        std_g = np.std(log_m, ddof=1)
        g_stat = float(np.max(np.abs(log_m - mean_g)) / std_g) if std_g > 0 else 0.0

        t_crit = stats.t.ppf(1 - 0.05 / (2 * n_g), n_g - 2)
        g_crit = ((n_g - 1) / np.sqrt(n_g)) * np.sqrt(t_crit**2 / (n_g - 2 + t_crit**2))

        thn_max = int(max_tahunan.index[np.argmax(np.abs(log_m - mean_g))])
        grubbs_info = {
            "n_tahun": n_g,
            "G_hitung": round(g_stat, 3),
            "G_kritis": round(float(g_crit), 3),
            "ada_outlier": bool(g_stat > g_crit),
            "tahun_ekstrem": thn_max,
            "nilai_ekstrem": round(float(max_tahunan.loc[thn_max]), 1)
        }

    ringkasan_hitung = {
        "total_iqr": len(outliers_iqr),
        "total_mad": len(outliers_mad),
        "irisan_iqr_mad": len(irisan_iqr_mad),
        "total_unik_harian": len(union_idx),
        "grubbs": grubbs_info
    }

    df_outlier = pd.DataFrame(tabel_outlier).sort_values(by="Nilai (mm)", ascending=False).reset_index(drop=True)
    return df_outlier, ringkasan_hitung


# ==============================================================================
# 9. UJI INDEPENDENSI DERAJAT BEBAS TEPAT (A8)
# ==============================================================================

def uji_independensi_lengkap(s_tahunan: pd.Series, alpha: float = 0.05) -> Dict:
    """
    Uji independensi data tahunan:
    - Korelasi Serial Lag-1 Spearman Rank (Metode Soewarno) & Pearson
    - Derajat bebas dihitung tepat: df = n_pairs - 2 (misal n=13 -> n_pairs=12 -> df=10)
    - Durbin-Watson statistic & Runs Test (Wald-Wolfowitz)
    """
    s = s_tahunan.dropna().sort_index()
    n = len(s)
    if n < 5:
        return {"valid": False, "pesan": f"Data tidak cukup untuk uji independensi (n={n} < 5)."}

    x = s.values[:-1]
    y = s.values[1:]
    n_pairs = len(x)
    df_bebas = n_pairs - 2

    if df_bebas < 1:
        return {"valid": False, "pesan": "Derajat bebas tidak cukup."}

    # 1. Spearman Lag-1 (Soewarno)
    r1_spearman, _ = stats.spearmanr(x, y)
    r1_spearman = float(r1_spearman) if pd.notna(r1_spearman) else 0.0
    denom_sp = np.sqrt(max(1e-6, 1.0 - r1_spearman**2))
    t_hitung_sp = float(r1_spearman * np.sqrt(df_bebas) / denom_sp)
    t_kritis = float(stats.t.ppf(1 - alpha / 2, df_bebas))
    p_val_t_sp = float(2 * (1 - stats.t.cdf(abs(t_hitung_sp), df_bebas)))
    indep_soewarno = abs(t_hitung_sp) < t_kritis

    # 2. Pearson Lag-1
    r1_pearson, p_pearson = stats.pearsonr(x, y)

    # 3. Durbin-Watson
    diff = np.diff(s.values)
    dw_stat = float(np.sum(diff**2) / np.sum((s.values - np.mean(s.values))**2))

    # 4. Runs Test (Wald-Wolfowitz) terhadap median
    med = np.median(s.values)
    binary = (s.values > med).astype(int)
    runs = 1 + np.sum(binary[1:] != binary[:-1])
    n1 = int(np.sum(binary == 1))
    n2 = int(np.sum(binary == 0))

    if n1 > 0 and n2 > 0:
        mu_r = (2 * n1 * n2) / (n1 + n2) + 1
        var_r = (2 * n1 * n2 * (2 * n1 * n2 - n1 - n2)) / (((n1 + n2)**2) * (n1 + n2 - 1))
        z_runs = float((runs - mu_r) / np.sqrt(var_r)) if var_r > 0 else 0.0
        p_runs = float(2 * (1 - stats.norm.cdf(abs(z_runs))))
        indep_runs = p_runs > alpha
    else:
        z_runs = 0.0
        p_runs = 1.0
        indep_runs = True

    return {
        "valid": True,
        "n": n,
        "n_pairs": n_pairs,
        "df": df_bebas,
        "r1_soewarno": round(r1_spearman, 3),
        "t_hitung": round(t_hitung_sp, 3),
        "t_kritis": round(t_kritis, 3),
        "p_val_t": format_p_value(p_val_t_sp),
        "soewarno_independen": indep_soewarno,
        "r1_pearson": round(float(r1_pearson), 3),
        "p_pearson": format_p_value(float(p_pearson)),
        "durbin_watson": round(dw_stat, 3),
        "runs_count": int(runs),
        "z_runs": round(z_runs, 3),
        "p_runs": format_p_value(p_runs),
        "runs_independen": indep_runs,
        "kesimpulan": "Data Independen (Bebas Serial)" if indep_soewarno else "Terindikasi Korelasi Serial"
    }


# ==============================================================================
# 10. UJI HOMOGENITAS LENGKAP 6 METODE (A3)
# ==============================================================================

def uji_f_dan_t_split(s_tahunan: pd.Series, alpha: float = 0.05) -> Dict:
    """Uji F (kestabilan varians) dan Uji t (kestabilan rata-rata) split-half."""
    s = s_tahunan.dropna().sort_index().values
    n = len(s)
    if n < 6:
        return {"valid": False, "pesan": "n < 6 untuk split-half"}

    mid = n // 2
    g1, g2 = s[:mid], s[mid:]
    var1, var2 = np.var(g1, ddof=1), np.var(g2, ddof=1)
    f_stat = float(var1 / var2) if var2 > 0 else 1.0
    df1, df2 = len(g1) - 1, len(g2) - 1
    p_f = float(2 * min(stats.f.cdf(f_stat, df1, df2), 1 - stats.f.cdf(f_stat, df1, df2)))
    homogen_f = p_f > alpha

    t_stat, p_t = stats.ttest_ind(g1, g2, equal_var=homogen_f)
    homogen_t = float(p_t) > alpha

    return {
        "valid": True,
        "f_stat": round(f_stat, 3), "p_f": p_f, "p_f_str": format_p_value(p_f), "homogen_varians": homogen_f,
        "t_stat": round(float(t_stat), 3), "p_t": float(p_t), "p_t_str": format_p_value(float(p_t)), "homogen_rata": homogen_t
    }


def uji_pettitt(s_tahunan: pd.Series) -> Dict:
    """Uji Pettitt change-point non-parametrik."""
    s = s_tahunan.dropna().sort_index()
    tahun = s.index.values
    x = s.values
    n = len(x)
    if n < 5:
        return {"valid": False, "pesan": "n < 5"}

    u_vals = np.zeros(n)
    for t in range(n):
        s_sum = 0
        for i in range(t + 1):
            for j in range(t + 1, n):
                s_sum += int(np.sign(x[i] - x[j]))
        u_vals[t] = s_sum

    k_stat = float(np.max(np.abs(u_vals)))
    change_idx = int(np.argmax(np.abs(u_vals)))
    p_approx = float(2 * np.exp(-6 * (k_stat**2) / (n**3 + n**2)))

    return {
        "valid": True,
        "k_stat": int(k_stat),
        "p_val": p_approx,
        "p_val_str": format_p_value(p_approx),
        "tahun_patah": int(tahun[change_idx]),
        "homogen": p_approx > 0.05
    }


def uji_snht(s_tahunan: pd.Series) -> Dict:
    """Standard Normal Homogeneity Test (SNHT - Alexandersson)."""
    s = s_tahunan.dropna().sort_index()
    tahun = s.index.values
    x = s.values
    n = len(x)
    if n < 5:
        return {"valid": False, "pesan": "n < 5"}

    mean_x = np.mean(x)
    std_x = np.std(x, ddof=1)
    if std_x == 0:
        return {"valid": False, "pesan": "std = 0"}

    z = (x - mean_x) / std_x
    t_vals = np.zeros(n - 1)
    for k in range(1, n):
        z1 = np.mean(z[:k])
        z2 = np.mean(z[k:])
        t_vals[k - 1] = k * (z1**2) + (n - k) * (z2**2)

    t_stat = float(np.max(t_vals))
    break_idx = int(np.argmax(t_vals)) + 1
    t_crit = 6.95 if n <= 10 else 7.65

    return {
        "valid": True,
        "t_stat": round(t_stat, 3),
        "t_kritis": t_crit,
        "tahun_patah": int(tahun[min(break_idx, n - 1)]),
        "homogen": t_stat < t_crit
    }


def uji_buishand_range(s_tahunan: pd.Series) -> Dict:
    """Buishand Range Test."""
    s = s_tahunan.dropna().sort_index()
    x = s.values
    n = len(x)
    if n < 5:
        return {"valid": False, "pesan": "n < 5"}

    mean_x = np.mean(x)
    std_x = np.std(x, ddof=1)
    if std_x == 0:
        return {"valid": False, "pesan": "std = 0"}

    s_k = np.cumsum(x - mean_x)
    r_stat = float((np.max(s_k) - np.min(s_k)) / std_x)
    r_scaled = r_stat / np.sqrt(n)
    r_crit = 1.48

    return {
        "valid": True,
        "r_scaled": round(r_scaled, 3),
        "r_kritis": r_crit,
        "homogen": r_scaled < r_crit
    }


def uji_von_neumann_ratio(s_tahunan: pd.Series) -> Dict:
    """von Neumann Ratio Test."""
    s = s_tahunan.dropna().sort_index().values
    n = len(s)
    if n < 5:
        return {"valid": False, "pesan": "n < 5"}

    diff = np.diff(s)
    denom = np.sum((s - np.mean(s))**2)
    v_stat = float(np.sum(diff**2) / denom) if denom > 0 else 2.0
    homogen = 1.18 <= v_stat <= 2.82

    return {
        "valid": True,
        "v_stat": round(v_stat, 3),
        "rentang_homogen": "1.18 - 2.82",
        "homogen": homogen
    }


def evaluasi_homogenitas_lengkap_6_uji(s_tahunan: pd.Series, alpha: float = 0.05) -> Dict:
    """Menjalankan seluruh 6 uji homogenitas dan merangkum keputusannya."""
    res_ft = uji_f_dan_t_split(s_tahunan, alpha)
    res_pet = uji_pettitt(s_tahunan)
    res_snht = uji_snht(s_tahunan)
    res_bui = uji_buishand_range(s_tahunan)
    res_vn = uji_von_neumann_ratio(s_tahunan)

    daftar_uji = [
        ("Uji F (Kestabilan Varians)", res_ft.get("homogen_varians", True)),
        ("Uji t (Kestabilan Rata-rata)", res_ft.get("homogen_rata", True)),
        ("Pettitt Test", res_pet.get("homogen", True)),
        ("SNHT (Alexandersson)", res_snht.get("homogen", True)),
        ("Buishand Range Test", res_bui.get("homogen", True)),
        ("von Neumann Ratio", res_vn.get("homogen", True))
    ]

    tolak_count = sum(1 for _, h in daftar_uji if not h)
    if tolak_count <= 1:
        klasifikasi = "Homogen"
        warna = "#28a745"
    elif tolak_count == 2:
        klasifikasi = "Mungkin Tidak Homogen"
        warna = "#ffc107"
    else:
        klasifikasi = "Tidak Homogen"
        warna = "#dc3545"

    return {
        "klasifikasi": klasifikasi,
        "warna": warna,
        "jumlah_uji_tolak": tolak_count,
        "total_uji": len(daftar_uji),
        "daftar_uji": daftar_uji,
        "hasil_ft": res_ft,
        "hasil_pettitt": res_pet,
        "hasil_snht": res_snht,
        "hasil_buishand": res_bui,
        "hasil_von_neumann": res_vn
    }


# ==============================================================================
# 11. ANALISIS SENSITIVITAS (A2)
# ==============================================================================

def analisis_sensitivitas_eksklusi_tahun(
    s_tahunan: pd.Series,
    tahun_dicurigai: List[int],
    alpha: float = 0.05
) -> Dict:
    """
    Menjalankan perbandingan hasil statistik:
    (1) Dengan seluruh tahun
    (2) Tanpa tahun-tahun yang memuat bulan dicurigai kosong
    """
    s_all = s_tahunan.dropna().sort_index()
    tahun_filter = [thn for thn in s_all.index if thn not in tahun_dicurigai]
    s_clean = s_all.loc[tahun_filter]

    if len(s_clean) < 5 or not tahun_dicurigai:
        return {"ada_perbedaan": False, "pesan": "Tidak ada tahun dicurigai atau data bersih n < 5."}

    # Hitung metrik kedua kondisi
    mk_all = uji_tren_mann_kendall_dan_spearman(s_all, alpha)
    mk_clean = uji_tren_mann_kendall_dan_spearman(s_clean, alpha)

    mean_all = float(s_all.mean())
    mean_clean = float(s_clean.mean())
    std_all = float(s_all.std())
    std_clean = float(s_clean.std())

    homo_all = evaluasi_homogenitas_lengkap_6_uji(s_all, alpha)
    homo_clean = evaluasi_homogenitas_lengkap_6_uji(s_clean, alpha)

    tabel_sensitivitas = pd.DataFrame([
        {
            "Parameter Hidrologi": "Jumlah Tahun (n)",
            "Seluruh Data (Lengkap)": len(s_all),
            "Eksklusi Tahun Dicurigai": len(s_clean),
            "Perubahan / Dampak": f"-{len(s_all) - len(s_clean)} tahun ({', '.join(map(str, tahun_dicurigai))})"
        },
        {
            "Parameter Hidrologi": "Rata-Rata Tahunan (mm)",
            "Seluruh Data (Lengkap)": round(mean_all, 1),
            "Eksklusi Tahun Dicurigai": round(mean_clean, 1),
            "Perubahan / Dampak": f"{mean_clean - mean_all:+.1f} mm ({((mean_clean/mean_all)-1)*100:+.1f}%)"
        },
        {
            "Parameter Hidrologi": "Standar Deviasi (mm)",
            "Seluruh Data (Lengkap)": round(std_all, 1),
            "Eksklusi Tahun Dicurigai": round(std_clean, 1),
            "Perubahan / Dampak": f"{std_clean - std_all:+.1f} mm"
        },
        {
            "Parameter Hidrologi": "Tren Mann-Kendall",
            "Seluruh Data (Lengkap)": f"Z = {mk_all.get('mk_z')}",
            "Eksklusi Tahun Dicurigai": f"Z = {mk_clean.get('mk_z')}",
            "Perubahan / Dampak": mk_clean.get("arah_tren")
        },
        {
            "Parameter Hidrologi": "Klasifikasi Homogenitas",
            "Seluruh Data (Lengkap)": homo_all.get("klasifikasi"),
            "Eksklusi Tahun Dicurigai": homo_clean.get("klasifikasi"),
            "Perubahan / Dampak": f"Uji tolak H0: {homo_all.get('jumlah_uji_tolak')} -> {homo_clean.get('jumlah_uji_tolak')}"
        }
    ])

    return {
        "ada_perbedaan": True,
        "tahun_dikeluarkan": tahun_dicurigai,
        "tabel_perbandingan": tabel_sensitivitas,
        "mk_bersih": mk_clean,
        "homo_bersih": homo_clean
    }
