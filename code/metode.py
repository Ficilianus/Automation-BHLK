"""
Modul perhitungan hidrologi & statistik SPI/SSI (Metode 1 Template & Metode 2 Mentor).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Tuple

import numpy as np
from scipy import stats


@dataclass
class MonthlyParams:
    """Parameter distribusi Gamma untuk satu bulan kalender (1..12)."""

    month: int
    n: int
    m: int
    q: float
    mean: float
    stdev: float
    lam: float
    beta: float
    alpha: float
    # Tambahan khusus Metode 2 (Thom/MLE pada nilai > 0)
    pos_count: int = 0
    mean_pos: float = 0.0
    mean_ln_pos: float = 0.0
    a_thom: float = 0.0
    valid_gamma: bool = True


@dataclass
class DasSpiResult:
    """Hasil perhitungan SPI/SSI lengkap untuk satu DAS."""

    das_code: str
    years: List[int]
    # Matriks [year_idx][month_idx(0..11)] -> nilai rata-rata debit bulanan atau None jika tidak ada
    matrix: List[List[float | None]]
    params: List[MonthlyParams]  # Panjang 12 (bulan 1..12)
    # Time-series
    ts_years: List[int]
    ts_months: List[int]
    ts_alpha: List[float]
    ts_beta: List[float]
    ts_q: List[float]
    ts_gamma: List[float]
    ts_h: List[float]
    ts_spi: List[float | None]
    ts_al: List[int]
    ts_am: List[int]
    ts_an: List[float]
    ts_ao: List[float]
    ts_ap: List[float]
    ts_kelas: List[str | None]


def classify_mckee(spi: float) -> str:
    """Klasifikasi kekeringan McKee (1993) sesuai batas yang ditentukan."""
    if spi <= -2.0:
        return "Sangat kering"
    if spi <= -1.5:
        return "Kering parah"
    if spi <= -1.0:
        return "Kering sedang"
    if spi < 1.0:
        return "Normal"
    if spi < 1.5:
        return "Basah sedang"
    if spi < 2.0:
        return "Sangat basah"
    return "Ekstrem basah"


def aggregate_monthly_all_das(
    dates: List[datetime],
    values: np.ndarray,
    target_months: List[Tuple[int, int]],
) -> np.ndarray:
    """
    Menghitung rata-rata debit harian per bulan secara vektorisasi untuk semua DAS.
    Mengembalikan array shape (len(target_months), n_das).
    """
    n_months = len(target_months)
    n_das = values.shape[1]
    monthly_vals = np.full((n_months, n_das), np.nan, dtype=np.float64)

    ym_to_idx: Dict[Tuple[int, int], int] = {
        ym: idx for idx, ym in enumerate(target_months)
    }
    row_month_idx = np.array(
        [ym_to_idx.get((d.year, d.month), -1) for d in dates], dtype=np.int32
    )

    for m_idx in range(n_months):
        mask = row_month_idx == m_idx
        if np.any(mask):
            monthly_vals[m_idx] = np.nanmean(values[mask], axis=0)

    return monthly_vals


def _build_year_month_grid(
    target_months: List[Tuple[int, int]],
    das_monthly_vals: np.ndarray,
) -> Tuple[List[int], List[List[float | None]]]:
    """Membentuk matriks Tahun x Bulan (1..12) untuk satu DAS."""
    years = sorted({yr for yr, _ in target_months})
    ym_val: Dict[Tuple[int, int], float] = {
        ym: float(das_monthly_vals[i]) for i, ym in enumerate(target_months)
    }
    matrix: List[List[float | None]] = []
    for yr in years:
        row: List[float | None] = []
        for mo in range(1, 13):
            v = ym_val.get((yr, mo))
            row.append(None if v is None or math.isnan(v) else v)
        matrix.append(row)
    return years, matrix


def _compute_event_blocks(
    ts_spi: List[float],
    limit: float = 0.0,
) -> Tuple[List[int], List[int], List[float], List[float], List[float]]:
    """
    Menghitung blok event (kolom AL, AM, AN, AO, AP) persis mengikuti rumus template.
    """
    n = len(ts_spi)
    al = [1 if s < limit else 0 for s in ts_spi]
    am = [
        0 if (i + 1 < n and al[i] < al[i + 1]) else al[i]
        for i in range(n)
    ]
    # AN: =IF(AL{r}>0,IF(AL{r}=1,AK{r},AN{r-1}+AK{r}),0)
    an = [ts_spi[i] if al[i] > 0 else 0.0 for i in range(n)]
    # AO: =IF(AN{r}>AN{r+1},0,ABS(AN{r}))
    # Pada baris terakhir, AN{r+1} adalah sel kosong (0); jika AN{r} <= 0 maka AN{r}>0 False -> ABS(AN{r})
    ao = []
    for i in range(n):
        next_an = an[i + 1] if i + 1 < n else 0.0
        if an[i] > next_an:
            ao.append(0.0)
        else:
            ao.append(abs(an[i]))
    ap = [ao[i] / am[i] if am[i] > 0 else 0.0 for i in range(n)]
    return al, am, an, ao, ap


def compute_das_spi(
    das_code: str,
    target_months: List[Tuple[int, int]],
    das_monthly_vals: np.ndarray,
    method: int,
    limit: float = 0.0,
) -> DasSpiResult:
    """
    Menghitung parameter Gamma dan deret waktu SPI/SSI untuk satu DAS.
    method=1: Metode 1 (Template - Method of Moments pada seluruh data)
    method=2: Metode 2 (Mentor - Thom/MLE pada nilai > 0 per bulan kalender)
    """
    years, matrix = _build_year_month_grid(target_months, das_monthly_vals)
    year_to_row = {yr: idx for idx, yr in enumerate(years)}

    params: List[MonthlyParams] = []
    for mo in range(1, 13):
        col_vals = np.array(
            [matrix[r][mo - 1] for r in range(len(years)) if matrix[r][mo - 1] is not None],
            dtype=np.float64,
        )
        n = int(len(col_vals))
        m = int(np.sum(col_vals <= 0.0)) if n > 0 else 0
        q = (m / n) if n > 0 else 1.0
        mean_all = float(np.mean(col_vals)) if n > 0 else 0.0
        stdev_all = float(np.std(col_vals, ddof=1)) if n >= 2 else 0.0

        if method == 1:
            if n >= 2 and stdev_all > 0.0 and mean_all > 0.0:
                lam = mean_all / (stdev_all ** 2)
                beta = 1.0 / lam
                alpha = mean_all * lam
                valid_gamma = True
            else:
                lam = 0.0
                beta = 1.0
                alpha = 1.0
                valid_gamma = False

            params.append(
                MonthlyParams(
                    month=mo,
                    n=n,
                    m=m,
                    q=q,
                    mean=mean_all,
                    stdev=stdev_all,
                    lam=lam,
                    beta=beta,
                    alpha=alpha,
                    valid_gamma=valid_gamma,
                )
            )
        else:
            pos = col_vals[col_vals > 0.0]
            pos_count = int(len(pos))
            if pos_count >= 2:
                mean_pos = float(np.mean(pos))
                mean_ln_pos = float(np.mean(np.log(pos)))
                a_thom = math.log(mean_pos) - mean_ln_pos
                if a_thom > 1e-12:
                    alpha = (1.0 + math.sqrt(1.0 + 4.0 * a_thom / 3.0)) / (4.0 * a_thom)
                    beta = mean_pos / alpha
                    lam = 1.0 / beta if beta > 0 else 0.0
                    valid_gamma = True
                else:
                    # Data positif hampir konstan (A <= 0) -> guard aman
                    alpha = 1.0
                    beta = mean_pos
                    lam = 1.0 / beta if beta > 0 else 0.0
                    valid_gamma = False
            elif pos_count == 1:
                mean_pos = float(pos[0])
                mean_ln_pos = math.log(mean_pos)
                a_thom = 0.0
                alpha = 1.0
                beta = mean_pos
                lam = 1.0 / beta if beta > 0 else 0.0
                valid_gamma = False
            else:
                mean_pos = 0.0
                mean_ln_pos = 0.0
                a_thom = 0.0
                alpha = 1.0
                beta = 1.0
                lam = 0.0
                valid_gamma = False

            params.append(
                MonthlyParams(
                    month=mo,
                    n=n,
                    m=m,
                    q=q,
                    mean=mean_all,
                    stdev=stdev_all,
                    lam=lam,
                    beta=beta,
                    alpha=alpha,
                    pos_count=pos_count,
                    mean_pos=mean_pos,
                    mean_ln_pos=mean_ln_pos,
                    a_thom=a_thom,
                    valid_gamma=valid_gamma,
                )
            )

    ts_years: List[int] = []
    ts_months: List[int] = []
    ts_alpha: List[float] = []
    ts_beta: List[float] = []
    ts_q: List[float] = []
    ts_gamma: List[float] = []
    ts_h: List[float] = []
    ts_spi: List[float | None] = []
    ts_kelas: List[str | None] = []

    for yr, mo in target_months:
        p = params[mo - 1]
        x = matrix[year_to_row[yr]][mo - 1]

        ts_years.append(yr)
        ts_months.append(mo)
        ts_alpha.append(p.alpha)
        ts_beta.append(p.beta)
        ts_q.append(p.q)

        if x is None or math.isnan(x):
            ts_gamma.append(0.0)
            ts_h.append(0.0)
            ts_spi.append(None)
            ts_kelas.append(None)
            continue

        if method == 1:
            if p.valid_gamma and x >= 0.0:
                g_val = float(stats.gamma.cdf(x, a=p.alpha, scale=p.beta))
            else:
                g_val = 0.0
            h_val = p.q + (1.0 - p.q) * g_val
            if h_val <= 0.0:
                spi_val: float | None = -8.0
            elif h_val >= 1.0:
                spi_val = 8.0
            else:
                spi_val = float(stats.norm.ppf(h_val))
        else:
            if p.q >= 1.0:
                g_val = 0.0
                h_val = 1.0
                spi_val = 0.0
            elif not p.valid_gamma:
                g_val = 0.0 if x <= 0.0 else 0.5
                h_val = p.q + (1.0 - p.q) * g_val
                spi_val = 0.0
            else:
                g_val = 0.0 if x <= 0.0 else float(stats.gamma.cdf(x, a=p.alpha, scale=p.beta))
                h_raw = p.q + (1.0 - p.q) * g_val
                h_val = min(max(h_raw, 1e-10), 1.0 - 1e-10)
                spi_val = float(stats.norm.ppf(h_val))

        if spi_val is not None and (math.isnan(spi_val) or math.isinf(spi_val)):
            spi_val = None

        ts_gamma.append(g_val)
        ts_h.append(h_val)
        ts_spi.append(spi_val)
        ts_kelas.append(classify_mckee(spi_val) if spi_val is not None else None)

    ts_spi_num = [0.0 if s is None else s for s in ts_spi]
    ts_al, ts_am, ts_an, ts_ao, ts_ap = _compute_event_blocks(ts_spi_num, limit=limit)

    return DasSpiResult(
        das_code=das_code,
        years=years,
        matrix=matrix,
        params=params,
        ts_years=ts_years,
        ts_months=ts_months,
        ts_alpha=ts_alpha,
        ts_beta=ts_beta,
        ts_q=ts_q,
        ts_gamma=ts_gamma,
        ts_h=ts_h,
        ts_spi=ts_spi,
        ts_al=ts_al,
        ts_am=ts_am,
        ts_an=ts_an,
        ts_ao=ts_ao,
        ts_ap=ts_ap,
        ts_kelas=ts_kelas,
    )
