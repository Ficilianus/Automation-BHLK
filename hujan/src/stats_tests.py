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


def _spearman_rsp_modul1(x_arr: np.ndarray, y_arr: np.ndarray) -> Tuple[float, float, float]:
    """
    Menghitung koefisien korelasi rank Spearman sesuai rumus Modul 1 Bab 3.2:
    Rsp = 1 - 6 * SUM(Di^2) / (n * (n^2 - 1)), Di = Kxi - Kyi (ties = rata-rata),
    tt = Rsp * SQRT((n - 2) / (1 - Rsp^2)), v = n - 2.
    Mengembalikan (Rsp, tt, p_value_dua_sisi).
    """
    x = np.asarray(x_arr, dtype=float)
    y = np.asarray(y_arr, dtype=float)
    n = len(x)
    if n < 3:
        return 0.0, 0.0, 1.0
    kx = stats.rankdata(x, method="average")
    ky = stats.rankdata(y, method="average")
    di = kx - ky
    rsp = float(1.0 - (6.0 * np.sum(di ** 2)) / (n * (n ** 2 - 1)))
    rsp = float(np.clip(rsp, -1.0, 1.0))
    v = n - 2
    if abs(rsp) >= 1.0 - 1e-12:
        tt = float("inf") if rsp > 0 else float("-inf")
        return rsp, tt, 0.0
    tt = float(rsp * np.sqrt(v / (1.0 - rsp ** 2)))
    p_val = float(2.0 * (1.0 - stats.t.cdf(abs(tt), v)))
    return rsp, tt, p_val


def _pearson_dan_rmse_modul1(y_obs: np.ndarray, y_ref: np.ndarray) -> Tuple[Optional[float], Optional[float]]:
    """
    Menghitung Koefisien Korelasi Pearson (r) dan RMSE sesuai Modul 1 Bab 4.1 (hal. 4-2 & 4-3):
    r = SUM((Yi - Ybar)*(Yhat_i - Yhat_bar)) / (SQRT(SUM((Yi - Ybar)^2)) * SQRT(SUM((Yhat_i - Yhat_bar)^2)))
    RMSE = SQRT((1/n) * SUM((yi - yhat_i)^2))
    """
    yo = np.asarray(y_obs, dtype=float)
    yr = np.asarray(y_ref, dtype=float)
    n = len(yo)
    if n < 2:
        return None, None
    rmse = float(np.sqrt(np.mean((yo - yr) ** 2)))
    do = yo - np.mean(yo)
    dr = yr - np.mean(yr)
    denom = float(np.sqrt(np.sum(do ** 2)) * np.sqrt(np.sum(dr ** 2)))
    r_pearson = float(np.sum(do * dr) / denom) if denom > 0 else 0.0
    return r_pearson, rmse


def uji_spearman_antar_pos_lengkap(
    df_harian: pd.DataFrame,
    pos_utama: str,
    pos_pembanding: List[str]
) -> pd.DataFrame:
    """
    Menghitung korelasi Spearman (rumus Modul 1 Bab 3.2) serta Pearson r & RMSE (Modul 1 Bab 4.1)
    pada 3 varian:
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
        for nama_var, df_src in (
            ("Bulanan Mentah", df_m),
            ("Anomali Bulanan", df_anomali),
            ("Total Tahunan", df_y),
        ):
            sub = df_src[[pos_utama, pb]].dropna()
            if len(sub) >= 5:
                u_vals = sub[pos_utama].values
                p_vals = sub[pb].values
                rho_v, _, p_v = _spearman_rsp_modul1(u_vals, p_vals)
                r_pear, rmse_v = _pearson_dan_rmse_modul1(u_vals, p_vals)
                hasil.append({
                    "Pasangan Pos": f"{pos_utama} vs {pb}",
                    "Varian Data": nama_var,
                    "Jumlah Data (n)": len(sub),
                    "Koefisien Rho": round(float(rho_v), 3),
                    "Pearson r": round(float(r_pear), 3) if r_pear is not None else None,
                    "RMSE (mm)": round(float(rmse_v), 2) if rmse_v is not None else None,
                    "P-Value": format_p_value(p_v),
                    "Keputusan": "Signifikan (H0 ditolak)" if p_v < 0.05 else "Tidak Signifikan",
                    "Kekuatan": "Sangat Kuat" if abs(rho_v) >= 0.8 else ("Kuat" if abs(rho_v) >= 0.6 else "Sedang")
                })

    return pd.DataFrame(hasil)


def uji_tren_mann_kendall_dan_spearman(s_tahunan: pd.Series, alpha: float = 0.05) -> Dict:
    """Uji tren waktu: Spearman Rank vs Tahun (rumus Modul 1 Bab 3.2) dan Mann-Kendall + Sen's slope."""
    s = s_tahunan.dropna().sort_index()
    n = len(s)
    if n < 5:
        return {"valid": False, "pesan": f"Data tahunan tidak cukup untuk uji tren (n={n} < 5)."}

    tahun = s.index.values.astype(float)
    nilai = s.values.astype(float)

    # Spearman rank terhadap tahun (rumus Modul 1 Bab 3.2)
    rho, _, p_spearman = _spearman_rsp_modul1(nilai, tahun)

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
    """Uji F (kestabilan varians, Ft = s_besar^2 / s_kecil^2 < F_{97.5%}) dan Uji t pooled (Modul 1 Bab 3.3)."""
    s = s_tahunan.dropna().sort_index().values.astype(float)
    n = len(s)
    if n < 6:
        return {"valid": False, "pesan": "n < 6 untuk split-half"}

    mid = n // 2
    g1, g2 = s[:mid], s[mid:]
    n1, n2 = len(g1), len(g2)
    var1, var2 = float(np.var(g1, ddof=1)), float(np.var(g2, ddof=1))
    if np.isclose(var1, 0.0) and np.isclose(var2, 0.0):
        f_stat, df1, df2, p_f, homogen_f = 1.0, n1 - 1, n2 - 1, 1.0, True
    elif var1 >= var2:
        df1, df2 = n1 - 1, n2 - 1
        f_stat = float(var1 / var2) if var2 > 0 else float("inf")
        f_crit = float(stats.f.ppf(1.0 - alpha / 2.0, df1, df2))
        p_f = float(2.0 * (1.0 - stats.f.cdf(f_stat, df1, df2))) if np.isfinite(f_stat) else 0.0
        homogen_f = bool(f_stat < f_crit)
    else:
        df1, df2 = n2 - 1, n1 - 1
        f_stat = float(var2 / var1) if var1 > 0 else float("inf")
        f_crit = float(stats.f.ppf(1.0 - alpha / 2.0, df1, df2))
        p_f = float(2.0 * (1.0 - stats.f.cdf(f_stat, df1, df2))) if np.isfinite(f_stat) else 0.0
        homogen_f = bool(f_stat < f_crit)

    t_stat, p_t = stats.ttest_ind(g1, g2, equal_var=True)
    homogen_t = float(p_t) > alpha

    return {
        "valid": True,
        "f_stat": round(f_stat, 3) if np.isfinite(f_stat) else float("inf"),
        "p_f": p_f, "p_f_str": format_p_value(p_f), "homogen_varians": homogen_f,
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


# ==============================================================================
# 12. MODUL 1 - ANALISIS CURAH HUJAN (BALAI TEKNIK BENDUNGAN, PUPR)
# ==============================================================================

def siapkan_seri_hhmt_modul1(
    df: pd.DataFrame,
    pos_utama: str,
    batas_hilang: float = config.BATAS_DATA_HILANG_TAHUNAN,
    ambang_min: float = config.AMBANG_HHMT_MIN_MODUL1,
) -> Dict:
    """
    Menyiapkan seri data HHMT tahunan (urut kronologis) sesuai Bab 3 Modul 1:
    - Membuang tahun dengan data hilang > batas_hilang (20%, A6) atau kosong total.
    - Membuang tahun dengan HHMT < ambang_min (50 mm).
    - Mencatat seluruh tahun yang dibuang beserta alasannya.
    """
    if pos_utama not in df.columns or df.empty:
        return {
            "s_hhmt": pd.Series(dtype=float),
            "df_dibuang": pd.DataFrame(columns=["Tahun", "HHMT (mm)", "Data Hilang (%)", "Alasan Dibuang"]),
            "n_total_tahun": 0,
            "n_tersedia": 0,
            "peringatan": ["Data pos utama kosong atau tidak ditemukan."],
        }

    s_raw = df[pos_utama]
    tahun_list = sorted(s_raw.index.year.unique())
    dibuang_rows = []
    valid_dict: Dict[int, float] = {}

    for thn in tahun_list:
        sub = s_raw[s_raw.index.year == thn]
        total_hari = len(sub)
        jml_null = int(sub.isna().sum())
        pct_hilang = (jml_null / total_hari) if total_hari > 0 else 1.0
        sub_valid = sub.dropna()
        hhmt = float(sub_valid.max()) if len(sub_valid) > 0 else np.nan

        if jml_null == total_hari or pd.isna(hhmt):
            dibuang_rows.append({
                "Tahun": int(thn),
                "HHMT (mm)": None,
                "Data Hilang (%)": round(pct_hilang * 100.0, 1),
                "Alasan Dibuang": "Kosong total (100% data hilang)",
            })
        elif pct_hilang > batas_hilang:
            dibuang_rows.append({
                "Tahun": int(thn),
                "HHMT (mm)": round(hhmt, 2),
                "Data Hilang (%)": round(pct_hilang * 100.0, 1),
                "Alasan Dibuang": f"Data hilang > {batas_hilang * 100:.0f}% ({pct_hilang * 100:.1f}%)",
            })
        elif hhmt < ambang_min:
            dibuang_rows.append({
                "Tahun": int(thn),
                "HHMT (mm)": round(hhmt, 2),
                "Data Hilang (%)": round(pct_hilang * 100.0, 1),
                "Alasan Dibuang": f"HHMT < {ambang_min:.0f} mm (syarat Modul 1)",
            })
        else:
            valid_dict[int(thn)] = hhmt

    s_hhmt = pd.Series(valid_dict, dtype=float).sort_index()
    s_hhmt.index.name = "Tahun"
    df_dibuang = pd.DataFrame(dibuang_rows, columns=["Tahun", "HHMT (mm)", "Data Hilang (%)", "Alasan Dibuang"])

    peringatan: List[str] = []
    n_valid = len(s_hhmt)
    if n_valid == 0:
        peringatan.append("Tidak ada tahun HHMT yang memenuhi syarat (>= 50 mm dan data hilang <= 20%).")
    elif n_valid < config.MIN_TAHUN_OUTLIER_WRC:
        peringatan.append(
            f"Jumlah tahun HHMT layak hanya n={n_valid} (< 10 tahun): "
            "uji outlier tidak dapat dijalankan, dan hasil uji lain kurang andal (< 20 tahun)."
        )
    elif n_valid < config.MIN_TAHUN_MODUL1:
        peringatan.append(
            f"Jumlah tahun HHMT layak n={n_valid} (< 20 tahun): kurang dari 20 tahun, hasil kurang andal."
        )

    return {
        "s_hhmt": s_hhmt,
        "df_dibuang": df_dibuang,
        "n_total_tahun": len(tahun_list),
        "n_tersedia": n_valid,
        "peringatan": peringatan,
    }


def uji_outlier_wrc_1981(
    s_hhmt: pd.Series,
    buang_outlier_atas: bool = False,
) -> Dict:
    """
    1. Uji Outlier Water Resources Council (1981) - Bab 3.1 Modul 1.
    - Transformasi y_i = log10(HHMT_i)
    - Batas Y_H = ybar + Kn*Sy, Y_L = ybar - Kn*Sy (konversi 10^Y)
    - Cs > +0.4: periksa atas saja; Cs < -0.4: periksa bawah saja; |Cs| <= 0.4: keduanya.
    - Outlier bawah dibuang; outlier atas ditandai 'perlu diverifikasi kebenarannya'
      (dibuang hanya jika buang_outlier_atas=True).
    """
    s = s_hhmt.dropna().sort_index()
    n = len(s)
    if n < config.MIN_TAHUN_OUTLIER_WRC:
        return {
            "valid": False,
            "status_skor": "tidak_dapat_diuji",
            "n": n,
            "Cs": None,
            "ybar": None,
            "Sy": None,
            "Kn": None,
            "kn_status": "kurang_dari_10",
            "Y_H": None,
            "Y_L": None,
            "batas_atas_mm": None,
            "batas_bawah_mm": None,
            "jenis_pemeriksaan": "Tidak dapat diuji",
            "periksa_atas": False,
            "periksa_bawah": False,
            "daftar_outlier": [],
            "tahun_dibuang_bawah": [],
            "tahun_dibuang_atas": [],
            "tahun_perlu_verifikasi": [],
            "seri_setelah_outlier": s.copy(),
            "kesimpulan": f"Uji outlier tidak dapat dijalankan (n={n} < 10 tahun).",
            "peringatan": f"uji outlier tidak dapat dijalankan (n={n} < 10 tahun pada Tabel 3.1 Kn WRC)",
        }

    kn, kn_status = config.get_kn_wrc(n)
    if kn is None or kn_status == "di_luar_tabel":
        return {
            "valid": False,
            "status_skor": "tidak_dapat_diuji",
            "n": n,
            "Cs": None,
            "ybar": None,
            "Sy": None,
            "Kn": None,
            "kn_status": "di_luar_tabel",
            "Y_H": None,
            "Y_L": None,
            "batas_atas_mm": None,
            "batas_bawah_mm": None,
            "jenis_pemeriksaan": "Di luar tabel Kn (n > 140)",
            "periksa_atas": False,
            "periksa_bawah": False,
            "daftar_outlier": [],
            "tahun_dibuang_bawah": [],
            "tahun_dibuang_atas": [],
            "tahun_perlu_verifikasi": [],
            "seri_setelah_outlier": s.copy(),
            "kesimpulan": f"n={n} berada di luar jangkauan Tabel 3.1 Kn (maks 140); tidak dilakukan ekstrapolasi.",
            "peringatan": f"n={n} di luar tabel Kn WRC (10..140).",
        }

    y = np.log10(s.values.astype(float))
    ybar = float(np.mean(y))
    sy = float(np.std(y, ddof=1))

    if sy == 0.0 or np.isclose(sy, 0.0):
        return {
            "valid": False,
            "status_skor": "tidak_dapat_diuji",
            "n": n,
            "Cs": 0.0,
            "ybar": round(ybar, 4),
            "Sy": 0.0,
            "Kn": round(kn, 4),
            "kn_status": kn_status,
            "Y_H": round(ybar, 4),
            "Y_L": round(ybar, 4),
            "batas_atas_mm": round(float(10.0 ** ybar), 2),
            "batas_bawah_mm": round(float(10.0 ** ybar), 2),
            "jenis_pemeriksaan": "Tidak dapat diuji (varians nol)",
            "periksa_atas": False,
            "periksa_bawah": False,
            "daftar_outlier": [],
            "tahun_dibuang_bawah": [],
            "tahun_dibuang_atas": [],
            "tahun_perlu_verifikasi": [],
            "seri_setelah_outlier": s.copy(),
            "kesimpulan": "Uji outlier tidak dapat dijalankan karena seluruh nilai HHMT identik (Sy = 0).",
            "peringatan": "Seri konstan (Sy = 0), uji outlier tidak dapat dijalankan.",
        }

    cs_raw = stats.skew(y, bias=False)
    cs = float(cs_raw) if pd.notna(cs_raw) else 0.0

    y_h = ybar + kn * sy
    y_l = ybar - kn * sy
    batas_atas_mm = float(10.0 ** y_h)
    batas_bawah_mm = float(10.0 ** y_l)

    if cs > config.BATAS_SKEWNESS_WRC:
        periksa_atas, periksa_bawah = True, False
        jenis_pem = f"Outlier Atas Saja (Cs = {cs:.3f} > +0.4)"
    elif cs < -config.BATAS_SKEWNESS_WRC:
        periksa_atas, periksa_bawah = False, True
        jenis_pem = f"Outlier Bawah Saja (Cs = {cs:.3f} < -0.4)"
    else:
        periksa_atas, periksa_bawah = True, True
        jenis_pem = f"Outlier Atas & Bawah (-0.4 <= Cs = {cs:.3f} <= +0.4)"

    daftar_outlier = []
    tahun_dibuang_bawah = []
    tahun_dibuang_atas = []
    tahun_perlu_verifikasi = []

    for thn, val in s.items():
        yi = float(np.log10(float(val)))
        thn_i = int(thn)
        if periksa_atas and yi > y_h:
            if buang_outlier_atas:
                status_txt = "Dibuang (opsi buang outlier atas aktif)"
                tahun_dibuang_atas.append(thn_i)
            else:
                status_txt = "Perlu diverifikasi kebenarannya (dipertahankan)"
                tahun_perlu_verifikasi.append(thn_i)
            daftar_outlier.append({
                "Tahun": thn_i,
                "HHMT (mm)": round(float(val), 2),
                "log10(HHMT)": round(yi, 4),
                "Jenis": "Outlier Atas",
                "Batas (mm)": round(batas_atas_mm, 2),
                "Status": status_txt,
            })
        elif periksa_bawah and yi < y_l:
            tahun_dibuang_bawah.append(thn_i)
            daftar_outlier.append({
                "Tahun": thn_i,
                "HHMT (mm)": round(float(val), 2),
                "log10(HHMT)": round(yi, 4),
                "Jenis": "Outlier Bawah",
                "Batas (mm)": round(batas_bawah_mm, 2),
                "Status": "Dibuang (outlier bawah sesuai Modul 1)",
            })

    dibuang_set = set(tahun_dibuang_bawah) | set(tahun_dibuang_atas)
    seri_setelah = s[~s.index.isin(dibuang_set)].copy()

    if len(daftar_outlier) == 0:
        status_skor = "tidak_ada"
        kesimpulan = "Tidak ditemukan outlier atas maupun bawah berdasarkan kriteria WRC (1981)."
    elif len(tahun_perlu_verifikasi) > 0:
        status_skor = "atas_belum_verifikasi"
        kesimpulan = (
            f"Terdeteksi {len(tahun_perlu_verifikasi)} outlier atas (tahun {', '.join(map(str, tahun_perlu_verifikasi))}) "
            "yang perlu diverifikasi kebenarannya"
            + (f" serta {len(tahun_dibuang_bawah)} outlier bawah yang dibuang." if tahun_dibuang_bawah else ".")
        )
    else:
        status_skor = "hanya_bawah"
        kesimpulan = (
            f"Terdeteksi {len(tahun_dibuang_bawah)} outlier bawah"
            + (f" dan {len(tahun_dibuang_atas)} outlier atas" if tahun_dibuang_atas else "")
            + " yang telah dibuang dari seri uji lanjutan."
        )

    return {
        "valid": True,
        "status_skor": status_skor,
        "n": n,
        "Cs": float(cs),
        "ybar": float(ybar),
        "Sy": float(sy),
        "Kn": float(kn),
        "kn_status": kn_status,
        "Y_H": float(y_h),
        "Y_L": float(y_l),
        "batas_atas_mm": float(batas_atas_mm),
        "batas_bawah_mm": float(batas_bawah_mm),
        "jenis_pemeriksaan": jenis_pem,
        "periksa_atas": periksa_atas,
        "periksa_bawah": periksa_bawah,
        "daftar_outlier": daftar_outlier,
        "tahun_dibuang_bawah": tahun_dibuang_bawah,
        "tahun_dibuang_atas": tahun_dibuang_atas,
        "tahun_perlu_verifikasi": tahun_perlu_verifikasi,
        "seri_setelah_outlier": seri_setelah,
        "kesimpulan": kesimpulan,
        "peringatan": "",
    }


def uji_trend_spearman_modul1(
    s_hhmt: pd.Series,
    alpha: float = config.DEFAULT_ALPHA,
) -> Dict:
    """
    2. Uji Trend Spearman (Bab 3.2 Modul 1):
    - Kyi = 1..n (kronologis), Kxi = rank kecil ke besar (ties = rata-rata)
    - Di = Kxi - Kyi
    - Rsp = 1 - 6*SUM(Di^2) / (n*(n^2 - 1))
    - tt = Rsp * SQRT((n - 2) / (1 - Rsp^2)), v = n - 2
    - Tidak ada trend jika t(v, 2.5%) < tt < t(v, 97.5%)
    """
    s = s_hhmt.dropna().sort_index()
    n = len(s)
    if n < 3:
        return {
            "valid": False,
            "status_skor": "tidak_dapat_diuji",
            "n": n,
            "Rsp": None,
            "tt": None,
            "v": None,
            "t_kritis_bawah": None,
            "t_kritis_atas": None,
            "ada_trend": None,
            "kesimpulan": f"Uji trend tidak dapat dijalankan (n={n} < 3).",
            "peringatan": f"n={n} < 3, uji trend Spearman tidak dapat dijalankan.",
        }

    ky = np.arange(1, n + 1, dtype=float)
    kx = stats.rankdata(s.values.astype(float), method="average")
    di = kx - ky
    sum_di2 = float(np.sum(di ** 2))
    rsp = float(1.0 - (6.0 * sum_di2) / (n * (n ** 2 - 1)))
    v = n - 2
    t_crit_low = float(stats.t.ppf(alpha / 2.0, v))
    t_crit_high = float(stats.t.ppf(1.0 - alpha / 2.0, v))

    if abs(rsp) >= 1.0 - 1e-12:
        ada_trend = True
        return {
            "valid": True,
            "status_skor": "ada_trend",
            "n": n,
            "Rsp": round(rsp, 6),
            "tt": float("inf") if rsp > 0 else float("-inf"),
            "tt_str": "+inf" if rsp > 0 else "-inf",
            "v": v,
            "t_kritis_bawah": round(t_crit_low, 4),
            "t_kritis_atas": round(t_crit_high, 4),
            "ada_trend": ada_trend,
            "kesimpulan": "Seri data mengandung trend (|Rsp| = 1, korelasi monoton sempurna)",
            "peringatan": "|Rsp| = 1 sehingga penyebut (1 - Rsp^2) = 0; seri dinyatakan mengandung trend.",
        }

    tt = float(rsp * np.sqrt(v / (1.0 - rsp ** 2)))
    tidak_ada_trend = bool(t_crit_low < tt < t_crit_high)
    ada_trend = not tidak_ada_trend
    kesimpulan = "Seri data tidak mengandung trend" if tidak_ada_trend else "Seri data mengandung trend"

    return {
        "valid": True,
        "status_skor": "tidak_ada_trend" if tidak_ada_trend else "ada_trend",
        "n": n,
        "Rsp": float(rsp),
        "tt": float(tt),
        "tt_str": f"{tt:.4f}",
        "v": v,
        "t_kritis_bawah": float(t_crit_low),
        "t_kritis_atas": float(t_crit_high),
        "ada_trend": ada_trend,
        "kesimpulan": kesimpulan,
        "peringatan": "",
    }


def uji_stabilitas_f_t_modul1(
    s_hhmt: pd.Series,
    alpha: float = config.DEFAULT_ALPHA,
) -> Dict:
    """
    3. Uji Stabilitas Varians (F) dan Mean (t) Split-Half (Bab 3.3 Modul 1, hal. 3-3 & 3-4):
    - n1 = floor(n/2), n2 = n - n1 secara kronologis
    - s = [ (SUM(xi^2) - (SUM(Xi))^2 / n) / (n - 1) ]^0.5
    - Uji F: Ft = s_besar^2 / s_kecil^2 >= 1 dengan v1 = n_besar - 1, v2 = n_kecil - 1;
      Varians stabil pada tingkat kesalahan 5% apabila Ft < F{v1, v2, 97.5%}
    - Uji t: tt = (xbar1 - xbar2) / SQRT(((n1-1)*s1^2 + (n2-1)*s2^2)/(n1+n2-2) * (1/n1 + 1/n2)),
      v = n1 + n2 - 2 (pooled variance); Mean stabil bila t{v, 2.5%} < tt < t{v, 97.5%}
    """
    s = s_hhmt.dropna().sort_index()
    n = len(s)
    if n < 4:
        return {
            "valid": False,
            "status_skor": "tidak_dapat_diuji",
            "n": n,
            "n1": n // 2,
            "n2": n - (n // 2),
            "stabil_varians": None,
            "stabil_mean": None,
            "kesimpulan_f": f"Tidak dapat diuji (n={n} < 4).",
            "kesimpulan_t": f"Tidak dapat diuji (n={n} < 4).",
            "peringatan": f"n={n} < 4, uji stabilitas F dan t tidak dapat dijalankan.",
        }

    vals = s.values.astype(float)
    n1 = n // 2
    n2 = n - n1
    g1, g2 = vals[:n1], vals[n1:]

    xbar1, xbar2 = float(np.mean(g1)), float(np.mean(g2))
    s1 = float(np.sqrt((np.sum(g1 ** 2) - (np.sum(g1) ** 2) / n1) / (n1 - 1)))
    s2 = float(np.sqrt((np.sum(g2 ** 2) - (np.sum(g2) ** 2) / n2) / (n2 - 1)))
    var1, var2 = s1 ** 2, s2 ** 2

    peringatan = ""
    if np.isclose(var1, 0.0) and np.isclose(var2, 0.0):
        v1, v2 = n1 - 1, n2 - 1
        pembilang_f = "Bagian 1"
        ft = 1.0
        f_crit_low = float(stats.f.ppf(alpha / 2.0, v1, v2))
        f_crit_high = float(stats.f.ppf(1.0 - alpha / 2.0, v1, v2))
        stabil_f = True
        kesimpulan_f = "Varians stabil (seri konstan, s1^2 = s2^2 = 0)"
        peringatan = "Kedua bagian memiliki varians nol (seri konstan)."
    elif var1 >= var2:
        v1, v2 = n1 - 1, n2 - 1
        pembilang_f = "Bagian 1"
        f_crit_low = float(stats.f.ppf(alpha / 2.0, v1, v2))
        f_crit_high = float(stats.f.ppf(1.0 - alpha / 2.0, v1, v2))
        if np.isclose(var2, 0.0):
            ft = float("inf")
            stabil_f = False
            kesimpulan_f = "Varians tidak stabil (s2^2 = 0)"
            peringatan = "Varians bagian kedua bernilai nol."
        else:
            ft = float(var1 / var2)
            stabil_f = bool(ft < f_crit_high)
            kesimpulan_f = "Varians stabil (homogen)" if stabil_f else "Varians tidak stabil"
    else:
        v1, v2 = n2 - 1, n1 - 1
        pembilang_f = "Bagian 2"
        f_crit_low = float(stats.f.ppf(alpha / 2.0, v1, v2))
        f_crit_high = float(stats.f.ppf(1.0 - alpha / 2.0, v1, v2))
        if np.isclose(var1, 0.0):
            ft = float("inf")
            stabil_f = False
            kesimpulan_f = "Varians tidak stabil (s1^2 = 0)"
            peringatan = "Varians bagian pertama bernilai nol."
        else:
            ft = float(var2 / var1)
            stabil_f = bool(ft < f_crit_high)
            kesimpulan_f = "Varians stabil (homogen)" if stabil_f else "Varians tidak stabil"

    ft_rasio_12 = float(var1 / var2) if not np.isclose(var2, 0.0) else float("inf")

    v_t = n1 + n2 - 2
    t_crit_low = float(stats.t.ppf(alpha / 2.0, v_t))
    t_crit_high = float(stats.t.ppf(1.0 - alpha / 2.0, v_t))
    sp2 = ((n1 - 1) * var1 + (n2 - 1) * var2) / v_t
    se = float(np.sqrt(sp2 * (1.0 / n1 + 1.0 / n2)))

    if np.isclose(se, 0.0):
        tt = 0.0
        stabil_t = True
        kesimpulan_t = "Mean stabil (seri konstan, tt = 0)"
    else:
        tt = float((xbar1 - xbar2) / se)
        stabil_t = bool(t_crit_low < tt < t_crit_high)
        kesimpulan_t = "Mean stabil (homogen)" if stabil_t else "Mean tidak stabil"

    if stabil_f and stabil_t:
        status_skor = "lolos_keduanya"
    elif stabil_f or stabil_t:
        status_skor = "lolos_satu"
    else:
        status_skor = "gagal_keduanya"

    return {
        "valid": True,
        "status_skor": status_skor,
        "n": n,
        "n1": n1,
        "n2": n2,
        "mean1": float(xbar1),
        "mean2": float(xbar2),
        "var1": float(var1),
        "var2": float(var2),
        "s1": float(s1),
        "s2": float(s2),
        "v1": v1,
        "v2": v2,
        "pembilang_f": pembilang_f,
        "Ft": float(ft) if np.isfinite(ft) else float("inf"),
        "Ft_str": f"{ft:.4f}" if np.isfinite(ft) else "inf",
        "Ft_rasio_12": ft_rasio_12,
        "F_kritis_975": float(f_crit_high),
        "F_kritis_bawah": float(f_crit_low),
        "F_kritis_atas": float(f_crit_high),
        "stabil_varians": stabil_f,
        "kesimpulan_f": kesimpulan_f,
        "v_t": v_t,
        "tt": float(tt),
        "t_kritis_bawah": float(t_crit_low),
        "t_kritis_atas": float(t_crit_high),
        "stabil_mean": stabil_t,
        "kesimpulan_t": kesimpulan_t,
        "peringatan": peringatan,
    }


def uji_independensi_box_jenkins_modul1(s_hhmt: pd.Series) -> Dict:
    """
    4. Uji Independensi Korelasi Serial Lag-1 Box-Jenkins (Bab 3.4 Modul 1):
    - r1 = SUM((xi - xbar)*(x_{i+1} - xbar)) / SUM((xi - xbar)^2)
    - L = (-1 - 1.96*SQRT(n - 2)) / (n - 1)
    - U = (-1 + 1.96*SQRT(n - 2)) / (n - 1)
    - Independen jika L < r1 < U.
    """
    s = s_hhmt.dropna().sort_index()
    n = len(s)
    if n < 3:
        return {
            "valid": False,
            "status_skor": "n_kecil",
            "n": n,
            "r1": None,
            "L": None,
            "U": None,
            "n_celah": 0,
            "independen": None,
            "kesimpulan": f"Uji independensi tidak dapat dijalankan (n={n} < 3).",
            "peringatan": f"n={n} < 3, uji independensi Box-Jenkins tidak dapat dijalankan.",
        }

    tahun_arr = s.index.values.astype(int)
    n_celah = int(np.sum(np.diff(tahun_arr) > 1)) if len(tahun_arr) > 1 else 0
    x = s.values.astype(float)
    xbar = float(np.mean(x))
    denom = float(np.sum((x - xbar) ** 2))
    l_bound = float((-1.0 - 1.96 * np.sqrt(n - 2)) / (n - 1))
    u_bound = float((-1.0 + 1.96 * np.sqrt(n - 2)) / (n - 1))

    if np.isclose(denom, 0.0):
        return {
            "valid": True,
            "status_skor": "n_kecil",
            "n": n,
            "r1": 0.0,
            "L": round(l_bound, 4),
            "U": round(u_bound, 4),
            "n_celah": n_celah,
            "independen": True,
            "kesimpulan": "Seri konstan (varians = 0, r1 = 0); dianggap independen dengan catatan.",
            "peringatan": "Varians nol (seri konstan).",
        }

    num = float(np.sum((x[:-1] - xbar) * (x[1:] - xbar)))
    r1 = float(num / denom)
    independen = bool(l_bound < r1 < u_bound)

    return {
        "valid": True,
        "status_skor": "lolos" if independen else "gagal",
        "n": n,
        "r1": float(r1),
        "L": float(l_bound),
        "U": float(u_bound),
        "n_celah": n_celah,
        "independen": independen,
        "kesimpulan": "Data independen (bebas korelasi serial)" if independen else "Data tidak independen (terindikasi korelasi serial)",
        "peringatan": f"Terdapat {n_celah} celah tahun akibat tahun yang dibuang." if n_celah > 0 else "",
    }


def jalankan_semua_uji_modul1(
    df: pd.DataFrame,
    pos_utama: str,
    buang_outlier_atas: bool = False,
    alpha: float = config.DEFAULT_ALPHA,
    batas_hilang: float = config.BATAS_DATA_HILANG_TAHUNAN,
    ambang_min: float = config.AMBANG_HHMT_MIN_MODUL1,
) -> Dict:
    """
    Menjalankan seluruh rangkaian Uji Statistik Resmi Modul 1 - Analisis Curah Hujan
    dan mengembalikan SATU objek hasil tunggal yang dipakai bersama di PDF, PPT, Excel, dan Skoring.
    """
    prep = siapkan_seri_hhmt_modul1(df, pos_utama, batas_hilang=batas_hilang, ambang_min=ambang_min)
    s_awal = prep["s_hhmt"]

    res_outlier = uji_outlier_wrc_1981(s_awal, buang_outlier_atas=buang_outlier_atas)
    s_uji = res_outlier["seri_setelah_outlier"]

    res_trend = uji_trend_spearman_modul1(s_uji, alpha=alpha)
    res_stabilitas = uji_stabilitas_f_t_modul1(s_uji, alpha=alpha)
    res_independensi = uji_independensi_box_jenkins_modul1(s_uji)

    peringatan_semua = list(prep["peringatan"])
    for r in (res_outlier, res_trend, res_stabilitas, res_independensi):
        p = r.get("peringatan", "")
        if p and p not in peringatan_semua:
            peringatan_semua.append(p)

    return {
        "pos_utama": pos_utama,
        "alpha": alpha,
        "buang_outlier_atas": buang_outlier_atas,
        "ambang_hhmt_min": ambang_min,
        "batas_hilang": batas_hilang,
        "n_total_tahun": prep["n_total_tahun"],
        "n_awal": prep["n_tersedia"],
        "n_uji": len(s_uji),
        "seri_awal": s_awal,
        "seri_uji": s_uji,
        "df_tahun_dibuang": prep["df_dibuang"],
        "outlier": res_outlier,
        "trend": res_trend,
        "stabilitas": res_stabilitas,
        "independensi": res_independensi,
        "peringatan": peringatan_semua,
    }
