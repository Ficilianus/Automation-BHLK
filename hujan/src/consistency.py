"""
Modul Consistency: Analisis Kurva Massa Ganda (Double Mass Curve) per pos & rerata,
deteksi titik patah kemiringan dengan uji signifikansi (p-value), rasio tahunan,
serta RAPS dengan nilai kritis tabel dinamis (Buishand, 1982).
"""

from typing import Dict, List, Tuple, Optional
import numpy as np
import pandas as pd
from scipy import stats
import config


def hitung_massa_ganda_lengkap(
    df_tahunan: pd.DataFrame,
    pos_utama: str,
    pos_pembanding: List[str]
) -> Dict:
    """
    Menghitung Kurva Massa Ganda:
    - Satu kurva per pos pembanding DAN satu kurva terhadap rata-rata pembanding
    - Uji signifikansi perubahan kemiringan (F-test perbedaan slope / Chow test)
    - Faktor koreksi hanya ditampilkan bila patahan signifikan
    - Rasio tahunan (pos utama / rerata pembanding)
    """
    cols_needed = [pos_utama] + pos_pembanding
    sub = df_tahunan[cols_needed].dropna().sort_index()
    n = len(sub)

    if n < 5:
        return {
            "valid": False,
            "pesan": f"Tahun valid bersama ({n}) tidak mencukupi untuk kurva massa ganda (minimal 5 tahun)."
        }

    # 1. Rata-rata pembanding
    sub["rerata_pembanding"] = sub[pos_pembanding].mean(axis=1)

    # 2. Rasio tahunan
    sub["rasio_tahunan"] = sub[pos_utama] / sub["rerata_pembanding"]
    rasio_rata2 = float(sub["rasio_tahunan"].mean())
    selisih_pct = (rasio_rata2 - 1.0) * 100.0

    # 3. Kumulatif
    cum_data = pd.DataFrame(index=sub.index)
    cum_data[f"cum_{pos_utama}"] = sub[pos_utama].cumsum()
    cum_data["cum_rerata_pembanding"] = sub["rerata_pembanding"].cumsum()

    kurva_per_pembanding = {}
    for pb in pos_pembanding:
        cum_pb = sub[pb].cumsum()
        cum_data[f"cum_{pb}"] = cum_pb
        p_pb = np.polyfit(cum_pb, cum_data[f"cum_{pos_utama}"], 1)
        res_pb = cum_data[f"cum_{pos_utama}"] - np.polyval(p_pb, cum_pb)
        r2_pb = 1.0 - (np.sum(res_pb**2) / np.sum((cum_data[f"cum_{pos_utama}"] - cum_data[f"cum_{pos_utama}"].mean())**2))
        kurva_per_pembanding[pb] = {
            "slope": round(float(p_pb[0]), 3),
            "r2": round(float(r2_pb), 3)
        }

    x = cum_data["cum_rerata_pembanding"].values
    y = cum_data[f"cum_{pos_utama}"].values
    tahun = sub.index.values

    # Regresi tunggal keseluruhan
    p_all = np.polyfit(x, y, 1)
    res_all = y - np.polyval(p_all, x)
    ssr_all = float(np.sum(res_all**2))
    r2_tunggal = float(1.0 - ssr_all / np.sum((y - np.mean(y))**2))

    # Deteksi break point terbaik
    best_k = None
    min_ssr = float("inf")
    best_slopes = (float(p_all[0]), float(p_all[0]))

    for k in range(2, n - 2):
        x1, y1 = x[:k], y[:k]
        x2, y2 = x[k:], y[k:]

        p1 = np.polyfit(x1, y1, 1)
        p2 = np.polyfit(x2, y2, 1)

        res1 = y1 - np.polyval(p1, x1)
        res2 = y2 - np.polyval(p2, x2)
        total_ssr = np.sum(res1**2) + np.sum(res2**2)

        if total_ssr < min_ssr:
            min_ssr = float(total_ssr)
            best_k = k
            best_slopes = (float(p1[0]), float(p2[0]))

    # Uji F perubahan slope (Chow Test / Segmented Regression)
    # k = 2 parameter tambahan (slope & intercept segmen kedua)
    k_params = 2
    df1 = k_params
    df2 = n - 2 * k_params
    if df2 > 0 and min_ssr > 0:
        f_stat = ((ssr_all - min_ssr) / df1) / (min_ssr / df2)
        p_value_patah = float(1.0 - stats.f.cdf(f_stat, df1, df2))
    else:
        f_stat = 0.0
        p_value_patah = 1.0

    ada_patahan_signifikan = p_value_patah < 0.05
    tahun_patah = int(tahun[best_k]) if (best_k is not None and ada_patahan_signifikan) else None
    slope1, slope2 = best_slopes
    # Faktor koreksi standar hidrologi DMC: M_sesudah / M_sebelum (mengoreksi periode lama ke rezim terkini)
    faktor_koreksi = round(float(slope2 / slope1), 3) if (slope1 != 0 and ada_patahan_signifikan) else None
    faktor_koreksi_ke_awal = round(float(slope1 / slope2), 3) if (slope2 != 0 and ada_patahan_signifikan) else None

    # Narasi rasio rata-rata
    if selisih_pct < 0:
        narasi_rasio = f"Pos {pos_utama} rata-rata {abs(selisih_pct):.1f}% lebih rendah dibanding pembanding (kemungkinan akibat perbedaan elevasi/orografis atau tangkapan penakar hujan)."
    else:
        narasi_rasio = f"Pos {pos_utama} rata-rata {selisih_pct:.1f}% lebih tinggi dibanding pembanding."

    return {
        "valid": True,
        "n": n,
        "tahun": tahun,
        "cum_data": cum_data,
        "kurva_per_pembanding": kurva_per_pembanding,
        "slope_keseluruhan": round(float(p_all[0]), 3),
        "r2_tunggal": round(r2_tunggal, 3),
        "ada_patahan": ada_patahan_signifikan,
        "tahun_patah": tahun_patah,
        "p_value_patah": round(p_value_patah, 4),
        "f_stat_patah": round(float(f_stat), 3),
        "slope_sebelum": round(slope1, 3) if ada_patahan_signifikan else None,
        "slope_sesudah": round(slope2, 3) if ada_patahan_signifikan else None,
        "faktor_koreksi": faktor_koreksi,
        "faktor_koreksi_ke_awal": faktor_koreksi_ke_awal,
        "rasio_tahunan_series": sub["rasio_tahunan"],
        "rasio_rata2": round(rasio_rata2, 2),
        "narasi_rasio": narasi_rasio
    }


def hitung_raps_dinamis(s_tahunan: pd.Series, alpha: float = 0.05) -> Dict:
    """
    Menghitung Rescaled Adjusted Partial Sums (RAPS) dengan nilai kritis
    tabel Buishand (1982) terinterpolasi dinamis sesuai n.
    """
    s = s_tahunan.dropna().sort_index()
    n = len(s)
    if n < 5:
        return {"valid": False, "pesan": f"Data tidak cukup untuk uji RAPS (n={n} < 5)."}

    mean_y = float(s.mean())
    std_y = float(s.std(ddof=1))

    if std_y == 0:
        return {"valid": False, "pesan": "Standar deviasi nol."}

    sk = np.cumsum(s.values - mean_y) / std_y
    q_stat = float(np.max(np.abs(sk)) / np.sqrt(n))
    r_stat = float((np.max(sk) - np.min(sk)) / np.sqrt(n))

    # Ambil nilai kritis dari tabel Buishand (1982) di config
    q_kritis, r_kritis = config.get_kritis_raps(n, alpha)
    konsisten = (q_stat < q_kritis) and (r_stat < r_kritis)

    df_raps = pd.DataFrame({
        "Tahun": s.index,
        "RAPS (S_k*)": np.round(sk, 3)
    }).set_index("Tahun")

    return {
        "valid": True,
        "n": n,
        "df_raps": df_raps,
        "Q_stat": round(q_stat, 3),
        "Q_kritis": q_kritis,
        "R_stat": round(r_stat, 3),
        "R_kritis": r_kritis,
        "alpha": alpha,
        "tingkat_kepercayaan": f"{(1 - alpha) * 100:.0f}%",
        "konsisten": konsisten,
        "tahun_ekstrem_raps": int(s.index[np.argmax(np.abs(sk))])
    }
