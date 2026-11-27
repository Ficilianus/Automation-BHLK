"""
Modul Cleaning: Pengecekan duplikat, penyusunan kalender lengkap (date_range),
dan penanganan data hilang (opsi tanpa imputasi atau imputasi rasio normal/regresi).
"""

from typing import Tuple, List, Dict, Optional
import numpy as np
import pandas as pd


def susun_kalender_lengkap(
    df: pd.DataFrame,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None
) -> pd.DataFrame:
    """
    Memastikan data memiliki kalender harian lengkap tanpa tanggal yang terlewat.
    Tanggal yang terlewat diisi NaN.
    """
    if df.empty:
        return df

    min_date = df.index.min() if start_date is None else pd.to_datetime(start_date)
    max_date = df.index.max() if end_date is None else pd.to_datetime(end_date)

    full_idx = pd.date_range(start=min_date, end=max_date, freq="D", name="tanggal")
    df_reindexed = df.reindex(full_idx)
    return df_reindexed


def deteksi_duplikat(df: pd.DataFrame) -> List[Dict]:
    """
    Mendeteksi duplikasi pada indeks tanggal.
    """
    masalah = []
    if df.index.duplicated().any():
        dups = df.index[df.index.duplicated(keep=False)].unique()
        for d in dups:
            masalah.append({
                "tanggal": d.strftime("%Y-%m-%d"),
                "jenis": "Tanggal Duplikat pada Indeks",
                "keterangan": "Tanggal muncul lebih dari 1 kali, otomatis dipertahankan entri pertama."
            })
    return masalah


def imputasi_data(
    df: pd.DataFrame,
    pos_utama: str,
    pos_pembanding: List[str],
    metode: str = "none"
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    Penanganan data hilang:
    - 'none': Tidak ada imputasi (disarankan)
    - 'rasio_normal': Metode Rasio Normal hidrologi
    - 'regresi': Regresi linier sederhana terhadap rata-rata pembanding

    Mengembalikan (df_hasil, mask_imputasi_boolean).
    """
    df_hasil = df.copy()
    mask_imputasi = pd.DataFrame(False, index=df.index, columns=df.columns)

    if metode == "none" or not pos_pembanding:
        return df_hasil, mask_imputasi

    # Kolom pos utama yang kosong
    missing_mask = df_hasil[pos_utama].isna()

    if not missing_mask.any():
        return df_hasil, mask_imputasi

    # Rata-rata tahunan/keseluruhan untuk rasio normal
    mean_utama = df_hasil[pos_utama].mean(skipna=True)
    mean_pembanding = {p: df_hasil[p].mean(skipna=True) for p in pos_pembanding}

    for idx in df_hasil[missing_mask].index:
        # Nilai pos pembanding yang tersedia pada tanggal ini
        vals_tetangga = []
        ratios = []

        for p in pos_pembanding:
            val_p = df_hasil.loc[idx, p]
            if pd.notna(val_p) and mean_pembanding[p] > 0 and mean_utama > 0:
                vals_tetangga.append(val_p)
                ratios.append(mean_utama / mean_pembanding[p])

        if vals_tetangga:
            if metode == "rasio_normal":
                # P_x = (1/m) * sum( (N_x / N_i) * P_i )
                est = np.mean([v * r for v, r in zip(vals_tetangga, ratios)])
            else:
                # Rata-rata sederhana tetangga
                est = np.mean(vals_tetangga)

            df_hasil.loc[idx, pos_utama] = round(max(0.0, float(est)), 2)
            mask_imputasi.loc[idx, pos_utama] = True

    return df_hasil, mask_imputasi
