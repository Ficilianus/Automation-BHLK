"""
Modul Quality: Pemeriksaan kelengkapan, deteksi data negatif, pola sama,
bulan dicurigai kosong (A2), hujan ekstrem (A4), dan Tabel HHMT berwarna (Bagian B).
"""

from typing import Dict, List, Tuple, Optional
import numpy as np
import pandas as pd
import config


# ==============================================================================
# 1. KELENGKAPAN & STATISTIK DESKRIPTIF
# ==============================================================================

def analisis_kelengkapan_tahunan(
    df: pd.DataFrame,
    batas_hilang: float = 0.20
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    1. Matriks kelengkapan (Lengkap / Sebagian / Kosong Total)
    2. Persentase data hilang tahun x pos
    3. Rekap total hujan tahunan (hanya tahun dengan data hilang <= batas_hilang)
    """
    df_copy = df.copy()
    df_copy["tahun"] = df_copy.index.year

    pos_cols = [c for c in df_copy.columns if c != "tahun"]
    tahun_list = sorted(df_copy["tahun"].unique())

    matriks_status = {}
    persen_hilang_dict = {}
    total_tahunan_dict = {}

    for pos in pos_cols:
        status_col = []
        persen_col = []
        total_col = []

        for thn in tahun_list:
            sub = df_copy[df_copy["tahun"] == thn][pos]
            total_hari = len(sub)
            jml_null = sub.isna().sum()
            persen = (jml_null / total_hari) if total_hari > 0 else 0.0

            persen_col.append(round(persen * 100, 1))

            if jml_null == total_hari:
                status_col.append("Kosong Total")
                total_col.append(np.nan)
            elif jml_null == 0:
                status_col.append("Lengkap")
                total_col.append(round(sub.sum(), 1))
            else:
                status_col.append(f"Sebagian ({jml_null} null)")
                if persen <= batas_hilang:
                    total_col.append(round(sub.sum(), 1))
                else:
                    total_col.append(np.nan)

        matriks_status[pos] = status_col
        persen_hilang_dict[pos] = persen_col
        total_tahunan_dict[pos] = total_col

    df_status = pd.DataFrame(matriks_status, index=tahun_list)
    df_persen = pd.DataFrame(persen_hilang_dict, index=tahun_list)
    df_total = pd.DataFrame(total_tahunan_dict, index=tahun_list)

    return df_status, df_persen, df_total


def statistik_deskriptif_per_pos(df: pd.DataFrame) -> pd.DataFrame:
    """Menghitung statistik deskriptif harian dan tahunan per pos."""
    stats = []
    for col in df.columns:
        s = df[col].dropna()
        if len(s) == 0:
            stats.append({
                "Pos": col, "Jumlah Hari Data": 0, "Min (mm)": np.nan, "Maks (mm)": np.nan,
                "Rata-rata (mm)": np.nan, "Median (mm)": np.nan, "Std Dev (mm)": np.nan,
                "Hari Hujan (>=1mm)": 0, "Rata-rata Tahunan (mm)": np.nan
            })
            continue

        hari_hujan = (s >= 1.0).sum()
        tot_tahunan = df[col].groupby(df.index.year).sum(min_count=300)
        mean_tahunan = tot_tahunan.mean()

        stats.append({
            "Pos": col,
            "Jumlah Hari Data": len(s),
            "Min (mm)": round(s.min(), 1),
            "Maks (mm)": round(s.max(), 1),
            "Rata-rata (mm)": round(s.mean(), 2),
            "Median (mm)": round(s.median(), 2),
            "Std Dev (mm)": round(s.std(), 2),
            "Hari Hujan (>=1mm)": int(hari_hujan),
            "Rata-rata Tahunan (mm)": round(mean_tahunan, 1) if pd.notna(mean_tahunan) else np.nan
        })

    return pd.DataFrame(stats).set_index("Pos")


# ==============================================================================
# 2. BULAN DICURIGAI KOSONG / NOL PALSU (A2)
# ==============================================================================

def deteksi_bulan_dicurigai_kosong(
    df: pd.DataFrame,
    pos_utama: str,
    pos_pembanding: List[str]
) -> List[Dict]:
    """
    Mendeteksi bulan yang bernilai 0 mm mencurigakan (nol palsu) pada pos utama:
    (a) Total bulanan = 0 pada bulan basah (Nov - Apr).
    (b) Run 0 mm berturut-turut >= 30 hari pada bulan basah.
    (c) Total bulan < 5% dari klimatologi bulan itu sementara pos tetangga normal.
    """
    df_m = df.resample("ME").sum(min_count=1)
    klimatologi = df_m.groupby(df_m.index.month).mean()

    temuan = []
    for dt, row in df_m.iterrows():
        thn = dt.year
        bln = dt.month
        val_utama = row[pos_utama]

        if pd.isna(val_utama):
            continue

        is_bulan_basah = bln in config.BULAN_BASAH
        klim_utama = klimatologi.loc[bln, pos_utama] if bln in klimatologi.index else 0.0

        # Rata-rata pembanding pada bulan yang sama
        vals_tetangga = [row[p] for p in pos_pembanding if pd.notna(row[p])]
        rerata_tetangga = np.mean(vals_tetangga) if vals_tetangga else 0.0

        alasan = []
        if is_bulan_basah and val_utama == 0.0:
            alasan.append("Total 0.0 mm pada bulan basah (Nov-Apr)")

        if klim_utama > 50.0 and val_utama < (0.05 * klim_utama) and rerata_tetangga > 50.0:
            alasan.append(f"Total {val_utama:.1f} mm < 5% klimatologi ({klim_utama:.1f} mm) saat tetangga {rerata_tetangga:.1f} mm")

        # Cek apakah ada run 0 >= 30 hari di dalam bulan ini
        sub_daily = df.loc[(df.index.year == thn) & (df.index.month == bln), pos_utama]
        if is_bulan_basah and len(sub_daily) >= 28:
            if (sub_daily == 0.0).sum() >= 28 and rerata_tetangga > 20.0:
                alasan.append("Seluruh hari dalam bulan bernilai 0 mm")

        if alasan:
            tetangga_str = ", ".join([f"{p}: {row[p]:.1f} mm" for p in pos_pembanding if pd.notna(row[p])])
            temuan.append({
                "Pos": pos_utama,
                "Tahun": thn,
                "Bulan": bln,
                "Total Pos Utama (mm)": round(val_utama, 1),
                "Klimatologi Normal (mm)": round(klim_utama, 1),
                "Data Pos Tetangga": tetangga_str if tetangga_str else "-",
                "Keterangan": "; ".join(alasan)
            })

    return temuan


# ==============================================================================
# 3. DATA NEGATIF & POLA SAMA (A3)
# ==============================================================================

def deteksi_data_negatif(df: pd.DataFrame) -> List[Dict]:
    """Mendeteksi nilai curah hujan negatif (< 0)."""
    temuan = []
    for pos in df.columns:
        neg = df[df[pos] < 0]
        for idx, row in neg.iterrows():
            temuan.append({
                "Tanggal": idx.strftime("%Y-%m-%d"),
                "Pos": pos,
                "Nilai (mm)": row[pos],
                "Keterangan": "Nilai negatif fisik mustahil untuk curah hujan."
            })
    return temuan


def deteksi_pola_sama(
    df: pd.DataFrame,
    min_run_identik: int = 3,
    min_run_nol: int = 60
) -> Tuple[List[Dict], List[Dict]]:
    """
    (a) Run nilai identik > 0 sepanjang >= min_run_identik hari berturut-turut.
    (b) Run nilai 0 sangat panjang >= min_run_nol hari.
    (c) Nilai identik antar pos pada tanggal yang sama sepanjang >= 5 hari.
    """
    temuan_run = []
    temuan_duplikat_pos = []

    for pos in df.columns:
        s = df[pos].dropna()
        if len(s) < 2:
            continue

        cur_val = None
        run_len = 0
        start_date = None
        prev_date = None

        for dt, val in s.items():
            if cur_val is not None and np.isclose(val, cur_val, atol=1e-3):
                run_len += 1
            else:
                if cur_val is not None:
                    if cur_val > 0 and run_len >= min_run_identik:
                        temuan_run.append({
                            "Pos": pos,
                            "Nilai (mm)": cur_val,
                            "Mulai": start_date.strftime("%Y-%m-%d"),
                            "Selesai": prev_date.strftime("%Y-%m-%d"),
                            "Panjang (Hari)": run_len,
                            "Jenis": f"Nilai identik konstan > 0 (>= {min_run_identik} hari)"
                        })
                    elif cur_val == 0 and run_len >= min_run_nol:
                        temuan_run.append({
                            "Pos": pos,
                            "Nilai (mm)": 0.0,
                            "Mulai": start_date.strftime("%Y-%m-%d"),
                            "Selesai": prev_date.strftime("%Y-%m-%d"),
                            "Panjang (Hari)": run_len,
                            "Jenis": f"Kekeringan / Run 0 sangat panjang (>= {min_run_nol} hari)"
                        })

                cur_val = val
                run_len = 1
                start_date = dt
            prev_date = dt

        if cur_val is not None:
            if cur_val > 0 and run_len >= min_run_identik:
                temuan_run.append({
                    "Pos": pos, "Nilai (mm)": cur_val,
                    "Mulai": start_date.strftime("%Y-%m-%d"), "Selesai": prev_date.strftime("%Y-%m-%d"),
                    "Panjang (Hari)": run_len, "Jenis": f"Nilai identik konstan > 0 (>= {min_run_identik} hari)"
                })
            elif cur_val == 0 and run_len >= min_run_nol:
                temuan_run.append({
                    "Pos": pos, "Nilai (mm)": 0.0,
                    "Mulai": start_date.strftime("%Y-%m-%d"), "Selesai": prev_date.strftime("%Y-%m-%d"),
                    "Panjang (Hari)": run_len, "Jenis": f"Kekeringan / Run 0 sangat panjang (>= {min_run_nol} hari)"
                })

    # Cek salin-tempel antar pos
    cols = list(df.columns)
    for i in range(len(cols)):
        for j in range(i + 1, len(cols)):
            p1, p2 = cols[i], cols[j]
            sub = df[[p1, p2]].dropna()
            match = (np.isclose(sub[p1], sub[p2], atol=1e-3)) & (sub[p1] > 0)
            if match.any():
                match_blocks = (match != match.shift()).cumsum()
                for _, block in sub[match].groupby(match_blocks):
                    if len(block) >= 5:
                        temuan_duplikat_pos.append({
                            "Pos 1": p1,
                            "Pos 2": p2,
                            "Mulai": block.index[0].strftime("%Y-%m-%d"),
                            "Selesai": block.index[-1].strftime("%Y-%m-%d"),
                            "Panjang (Hari)": len(block),
                            "Keterangan": "Indikasi salin-tempel data antar pos (nilai sama persis berturut-turut)."
                        })

    return temuan_run, temuan_duplikat_pos


# ==============================================================================
# 4. HUJAN EKSTREM & CEK SILANG TETANGGA (A4)
# ==============================================================================

def deteksi_ekstrem_dan_verifikasi(
    df: pd.DataFrame,
    pos_utama: str,
    pos_pembanding: List[str],
    ambang_harian: float = 150.0
) -> Tuple[pd.DataFrame, Dict[str, float]]:
    """
    Mendeteksi nilai hujan ekstrem:
    - Urut nilai menurun.
    - Menampilkan seluruh kejadian >= P99 hari hujan.
    - Kolom terpisah: '> P99 hari hujan' dan '> Batas fisik (150 mm)'.
    - Kriteria terkonfirmasi: minimal satu tetangga >= 30% nilai utama atau >= 20 mm.
    - Menandai kejadian di musim kemarau (Jun-Sep) sebagai prioritas verifikasi.
    """
    s_utama = df[pos_utama].dropna()
    rain_days = s_utama[s_utama >= 1.0]

    if len(rain_days) == 0:
        return pd.DataFrame(), {}

    p99 = float(np.percentile(rain_days, 99))
    p999 = float(np.percentile(rain_days, 99.9))

    cutoff = min(ambang_harian, p99)
    ekstrem_df = df[df[pos_utama] >= cutoff].copy()

    hasil = []
    for dt, row in ekstrem_df.iterrows():
        val = row[pos_utama]
        bulan = dt.month

        # Cek nilai tetangga pada hari yang sama
        terkonfirmasi = False
        keterangan_tetangga = []

        for p in pos_pembanding:
            v_p = row[p]
            if pd.notna(v_p):
                keterangan_tetangga.append(f"{p}: {v_p:.1f} mm")
                # Kriteria eksplisit: tetangga >= 30% nilai utama atau >= 20 mm
                if v_p >= (0.30 * val) or v_p >= 20.0:
                    terkonfirmasi = True
            else:
                keterangan_tetangga.append(f"{p}: Kosong")

        is_kemarau = bulan in config.BULAN_KERING
        if is_kemarau:
            prioritas = "Prioritas Verifikasi (Musim Kemarau)"
        else:
            prioritas = "Wajar (Terkonfirmasi Tetangga)" if terkonfirmasi else "Perlu Verifikasi (Tetangga Rendah/Kosong)"

        hasil.append({
            "Tanggal": dt.strftime("%Y-%m-%d"),
            "Curah Hujan (mm)": round(val, 1),
            "> P99 (Hari Hujan)": "Ya" if val >= p99 else "Tidak",
            "> Batas Fisik (150 mm)": "Ya" if val >= ambang_harian else "Tidak",
            "Data Tetangga": "; ".join(keterangan_tetangga),
            "Keputusan": prioritas
        })

    thresholds = {
        "Ambang Batas Fisik": ambang_harian,
        "Persentil 99 (Hari Hujan)": round(p99, 1),
        "Persentil 99.9 (Hari Hujan)": round(p999, 1)
    }

    df_hasil = pd.DataFrame(hasil)
    if not df_hasil.empty:
        df_hasil = df_hasil.sort_values(by="Curah Hujan (mm)", ascending=False).reset_index(drop=True)

    return df_hasil, thresholds


# ==============================================================================
# 5. TABEL HHMT PER POS (HUJAN HARIAN MAKSIMUM TAHUNAN) BERWARNA (BAGIAN B)
# ==============================================================================

def analisis_hhmt_berwarna(
    df: pd.DataFrame,
    pos_utama: str,
    pos_pembanding: List[str],
    ambang_hhmt_fisik: float = config.AMBANG_HHMT_FISIK,
    z_hhmt: float = config.Z_HHMT_MAD,
    jendela_tahun: int = config.JENDELA_DUPLIKAT_TAHUN,
    toleransi_hhmt: float = config.TOLERANSI_HHMT_MM,
    min_pct_bulan_identik: float = config.MIN_PERSEN_BULAN_IDENTIK,
    ambang_tidak_lengkap_pct: float = config.AMBANG_TIDAK_LENGKAP_PERSEN,
    aktifkan_o3: bool = config.AKTIFKAN_O3,
    aktifkan_abu: bool = config.AKTIFKAN_ABU
) -> Tuple[pd.DataFrame, pd.DataFrame, Dict]:
    """
    Menyusun Tabel HHMT (Hujan Harian Maksimum Tahunan) 4 Kolom:
    | No | Tahun | Pos Hujan | HHMT (mm) |
    Aturan Pewarnaan:
    - Merah Muda (#F7C6C6): O1 (>150mm), O2 (Z-score MAD > 3.5), O3 (tak terkonfirmasi tetangga < 20%)
    - Kuning (#FFF2A8): D1 (HHMT identik jarak <= 2 tahun), D2 (pola bulanan identik >= 80% bulan)
    - Abu-abu (#E7E9ED): Data hilang > 20% atau HHMT = 0
    - Putih: Normal
    """
    semua_pos = [pos_utama] + [p for p in pos_pembanding if p != pos_utama]
    tahun_list = sorted(df.index.year.unique())

    # 1. Hitung HHMT, tanggal kejadian, persentase data hilang per pos per tahun
    hhmt_records = []
    p99_rain_dict = {}

    for pos in semua_pos:
        s_rain = df[df[pos] >= 1.0][pos]
        p99_rain_dict[pos] = float(np.percentile(s_rain, 99)) if len(s_rain) > 0 else 100.0

    for pos in semua_pos:
        for thn in tahun_list:
            sub = df.loc[df.index.year == thn, pos]
            n_total = len(sub)
            n_null = sub.isna().sum()
            pct_null = (n_null / n_total * 100.0) if n_total > 0 else 100.0

            sub_valid = sub.dropna()
            if len(sub_valid) == 0:
                max_val = np.nan
                tgl_max = None
            else:
                max_val = float(sub_valid.max())
                tgl_max = sub_valid.idxmax()

            hhmt_records.append({
                "pos": pos,
                "tahun": thn,
                "hhmt": max_val,
                "tgl_max": tgl_max,
                "pct_null": pct_null
            })

    df_raw_hhmt = pd.DataFrame(hhmt_records)

    # 2. Hitung Modified Z-score MAD per pos pada seri HHMT
    mad_z_dict = {}
    for pos in semua_pos:
        vals = df_raw_hhmt[(df_raw_hhmt["pos"] == pos) & (df_raw_hhmt["hhmt"].notna())]["hhmt"].values
        if len(vals) >= 8:
            med = np.median(vals)
            mad = np.median(np.abs(vals - med))
            if mad == 0:
                mad = np.mean(np.abs(vals - med))
            if mad > 0:
                for idx, row in df_raw_hhmt[df_raw_hhmt["pos"] == pos].iterrows():
                    v = row["hhmt"]
                    z = 0.6745 * abs(v - med) / mad if pd.notna(v) else 0.0
                    mad_z_dict[(pos, row["tahun"])] = z

    # 3. Hitung pola bulanan per pos per tahun untuk kriteria D2
    df_bulanan = df.resample("ME").sum(min_count=1)
    monthly_by_pos_year = {}
    for pos in semua_pos:
        for thn in tahun_list:
            sub_m = df_bulanan.loc[df_bulanan.index.year == thn, pos].values
            monthly_by_pos_year[(pos, thn)] = sub_m

    # 4. Evaluasi Kriteria O1, O2, O3, D1, D2, Abu-abu
    baris_tabel = []
    rincian_penandaan = []
    no_counter = 1

    for pos in semua_pos:
        sub_pos = df_raw_hhmt[df_raw_hhmt["pos"] == pos].sort_values(by="tahun").reset_index(drop=True)

        for i, row in sub_pos.iterrows():
            thn = row["tahun"]
            hhmt_val = row["hhmt"]
            tgl_max = row["tgl_max"]
            pct_null = row["pct_null"]

            alasan_list = []
            warna = config.WARNA_HHMT_PUTIH
            pasangan_thn = []
            nilai_tetangga_str = "-"

            if pd.isna(hhmt_val) or pct_null >= 100.0:
                hhmt_display = "—"
                if aktifkan_abu:
                    warna = config.WARNA_HHMT_ABU
                    alasan_list.append("Tahun kosong total")
            else:
                hhmt_display = f"{hhmt_val:.1f}"

                # O1: HHMT > ambang fisik (150 mm)
                if hhmt_val > ambang_hhmt_fisik:
                    alasan_list.append(f"[O1] HHMT {hhmt_val:.1f} mm > ambang fisik {ambang_hhmt_fisik:.0f} mm")

                # O2: Modified Z-score MAD > 3.5
                z_score = mad_z_dict.get((pos, thn), 0.0)
                if z_score > z_hhmt:
                    alasan_list.append(f"[O2] Pencilan statistik MAD (Z = {z_score:.2f} > {z_hhmt})")

                # O3: Tak terkonfirmasi tetangga pada tanggal kejadian
                if aktifkan_o3 and tgl_max is not None and hhmt_val >= p99_rain_dict.get(pos, 100.0):
                    tetangga_vals = []
                    tetangga_teks = []
                    for pb in [p for p in semua_pos if p != pos]:
                        if tgl_max in df.index:
                            v_pb = df.loc[tgl_max, pb]
                            if pd.notna(v_pb):
                                tetangga_vals.append(v_pb)
                                tetangga_teks.append(f"{pb}: {v_pb:.1f} mm")
                    nilai_tetangga_str = "; ".join(tetangga_teks) if tetangga_teks else "-"

                    if tetangga_vals and all(v < (config.AMBANG_TETANGGA_O3_PCT * hhmt_val) for v in tetangga_vals):
                        alasan_list.append(f"[O3] HHMT >= P99 ({p99_rain_dict.get(pos):.1f} mm) dan semua tetangga < 20% HHMT")

                # D1 & D2: Perbandingan dengan tahun-tahun berjarak <= jendela_tahun
                for j, other_row in sub_pos.iterrows():
                    if i != j:
                        other_thn = other_row["tahun"]
                        if 1 <= abs(thn - other_thn) <= jendela_tahun:
                            other_val = other_row["hhmt"]
                            # D1: Nilai HHMT identik (selisih <= toleransi)
                            if pd.notna(hhmt_val) and pd.notna(other_val) and abs(hhmt_val - other_val) <= toleransi_hhmt:
                                if f"[D1] Nilai identik dengan tahun {other_thn}" not in alasan_list:
                                    alasan_list.append(f"[D1] Nilai identik ({hhmt_val:.1f} mm) dengan tahun {other_thn}")
                                    pasangan_thn.append(str(other_thn))

                            # D2: Pola bulanan identik (>= 80% bulan bernilai sama)
                            m1 = monthly_by_pos_year.get((pos, thn), np.array([]))
                            m2 = monthly_by_pos_year.get((pos, other_thn), np.array([]))
                            if len(m1) == 12 and len(m2) == 12:
                                # Bulan di mana minimal salah satunya > 0
                                valid_m = [(a, b) for a, b in zip(m1, m2) if (pd.notna(a) and pd.notna(b) and (a > 0 or b > 0))]
                                if len(valid_m) >= 6:
                                    n_sama = sum(1 for a, b in valid_m if np.isclose(a, b, atol=1e-2))
                                    pct_sama = (n_sama / len(valid_m)) * 100.0
                                    if pct_sama >= min_pct_bulan_identik:
                                        d2_str = f"[D2] Pola bulanan identik {n_sama}/{len(valid_m)} bulan ({pct_sama:.0f}%) dengan tahun {other_thn}"
                                        if d2_str not in alasan_list:
                                            alasan_list.append(d2_str)
                                            pasangan_thn.append(str(other_thn))

                # Abu-abu: Data hilang > 20% atau HHMT = 0
                if aktifkan_abu:
                    if pct_null > ambang_tidak_lengkap_pct:
                        alasan_list.append(f"[Abu-abu] Data hilang > {ambang_tidak_lengkap_pct:.0f}% ({pct_null:.1f}%)")
                    elif hhmt_val == 0.0:
                        alasan_list.append("[Abu-abu] HHMT = 0.0 mm (tidak dapat diandalkan)")

                # Prioritas Pewarnaan: Merah > Kuning > Abu-abu > Putih
                ada_merah = any(a.startswith(("[O1]", "[O2]", "[O3]")) for a in alasan_list)
                ada_kuning = any(a.startswith(("[D1]", "[D2]")) for a in alasan_list)
                ada_abu = any(a.startswith("[Abu-abu]") or a == "Tahun kosong total" for a in alasan_list)

                if ada_merah:
                    warna = config.WARNA_HHMT_MERAH
                elif ada_kuning:
                    warna = config.WARNA_HHMT_KUNING
                elif ada_abu:
                    warna = config.WARNA_HHMT_ABU
                else:
                    warna = config.WARNA_HHMT_PUTIH

            baris_tabel.append({
                "No": no_counter,
                "Tahun": thn,
                "Pos Hujan": pos,
                "HHMT (mm)": hhmt_display,
                "_warna_hex": warna,
                "_alasan": "; ".join(alasan_list)
            })

            if warna != config.WARNA_HHMT_PUTIH:
                rincian_penandaan.append({
                    "No": no_counter,
                    "Pos Hujan": pos,
                    "Tahun": thn,
                    "HHMT (mm)": hhmt_display,
                    "Tanggal Kejadian": tgl_max.strftime("%Y-%m-%d") if (pd.notna(tgl_max)) else "-",
                    "Alasan Penandaan": "; ".join(alasan_list),
                    "Nilai Pos Tetangga": nilai_tetangga_str,
                    "Pasangan Duplikat": ", ".join(sorted(set(pasangan_thn))) if pasangan_thn else "-"
                })

            no_counter += 1

    df_hhmt = pd.DataFrame(baris_tabel)
    df_rincian = pd.DataFrame(rincian_penandaan)

    return df_hhmt, df_rincian, monthly_by_pos_year


_NAMA_BULAN_ID = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]


def _monthly_daily_signature(grp: pd.Series) -> Optional[Tuple[int, Tuple[Optional[float], ...]]]:
    """
    Membuat signature unik dari deret data harian suatu bulan (hari ke-1 s/d akhir bulan).
    Mengembalikan None jika bulan kosong total atau seluruh hari bernilai 0 mm
    (agar bulan kemarau kering alami 0 mm tidak dianggap duplikat salin-tempel).
    """
    if grp is None or len(grp) == 0:
        return None
    grp_sorted = grp.sort_index()
    vals = tuple(None if pd.isna(v) else round(float(v), 3) for v in grp_sorted.values)
    # Minimal ada satu hari hujan > 0 mm agar bermakna sebagai pola duplikat
    if not any(v is not None and v > 0.0 for v in vals):
        return None
    return (len(vals), vals)


def analisis_hhmb_berwarna(
    df: pd.DataFrame,
    pos_utama: str,
    ambang_fisik: float = config.AMBANG_HHMT_FISIK,
) -> pd.DataFrame:
    """
    Menyusun Tabel Hujan Harian Maksimum Bulanan (HHMB) khusus untuk Pos Target (pos_utama):
    | No | Tahun | Bulan | HHMB (mm) | Keterangan | _warna_hex |

    Deteksi duplikat memeriksa apakah data HARIAN per hari dalam 1 bulan penuh sama persis
    dengan bulan lain pada Pos Target (misal Okt 2015 == Okt 2016 setiap harinya).
    Aturan pewarnaan:
    - Merah pudar (#F7C6C6): melebihi ambang fisik / SNI (> 150 mm)
    - Kuning pudar (#FFF2A8): data harian 1 bulan penuh sama persis dengan bulan lain
    - Abu-abu (#E7E9ED): kosong total atau 0 mm
    """
    cols_out = ["No", "Tahun", "Bulan", "HHMB (mm)", "Keterangan", "_warna_hex"]
    if pos_utama not in df.columns:
        return pd.DataFrame(columns=cols_out)

    s = df[pos_utama]
    records = []
    sig_groups: Dict[Tuple[int, Tuple[Optional[float], ...]], List[Tuple[int, int, str]]] = {}

    for (thn, bln), grp in s.groupby([s.index.year, s.index.month]):
        thn_i = int(thn)
        bln_i = int(bln)
        bln_lbl = _NAMA_BULAN_ID[bln_i - 1]
        valid = grp.dropna()
        max_v = float(valid.max()) if len(valid) > 0 else np.nan
        sig = _monthly_daily_signature(grp)
        if sig is not None:
            sig_groups.setdefault(sig, []).append((thn_i, bln_i, f"{bln_lbl} {thn_i}"))
        records.append({
            "Tahun": thn_i,
            "BulanNum": bln_i,
            "Bulan": bln_lbl,
            "val": max_v,
            "sig": sig,
        })

    rows = []
    for idx, rec in enumerate(records, start=1):
        v = rec["val"]
        sig = rec["sig"]
        label_self = f"{rec['Bulan']} {rec['Tahun']}"
        pasangan = []
        if sig is not None and len(sig_groups.get(sig, [])) > 1:
            pasangan = [lbl for _, _, lbl in sig_groups[sig] if lbl != label_self]

        is_dup = len(pasangan) > 0
        dup_txt = f"Duplikat harian sama persis dgn {', '.join(pasangan[:3])}"
        if len(pasangan) > 3:
            dup_txt += f" (+{len(pasangan) - 3} bln)"

        if pd.isna(v):
            val_disp = "—"
            warna = config.WARNA_HHMT_ABU
            ket = "Kosong"
        else:
            val_disp = f"{v:.1f}"
            is_ext = v > ambang_fisik
            if is_ext and is_dup:
                warna = config.WARNA_HHMT_MERAH
                ket = f"Melebihi batas (>{ambang_fisik:.0f} mm) & {dup_txt}"
            elif is_ext:
                warna = config.WARNA_HHMT_MERAH
                ket = f"Melebihi batas (>{ambang_fisik:.0f} mm)"
            elif is_dup:
                warna = config.WARNA_HHMT_KUNING
                ket = dup_txt
            elif v == 0:
                warna = config.WARNA_HHMT_ABU
                ket = "Nol (0 mm)"
            else:
                warna = config.WARNA_HHMT_PUTIH
                ket = "Normal"

        rows.append(
            {
                "No": idx,
                "Tahun": rec["Tahun"],
                "Bulan": rec["Bulan"],
                "HHMB (mm)": val_disp,
                "Keterangan": ket,
                "_warna_hex": warna,
            }
        )

    return pd.DataFrame(rows)


def deteksi_duplikat_bulanan_antar_pos(
    df: pd.DataFrame,
    pos_utama: str,
    pos_pembanding: List[str],
    ambang_fisik: float = config.AMBANG_HHMT_FISIK,
) -> pd.DataFrame:
    """
    Membandingkan setiap bulan pada Pos Target (pos_utama) terhadap seluruh bulan
    pada masing-masing Pos Pembanding, mengecek apakah data harian per hari dalam 1 bulan penuh
    sama persis (identik). Hanya pasangan yang sama persis yang dikembalikan.
    """
    cols_out = [
        "No",
        "Tahun (Target)",
        "Bulan (Target)",
        "HHMB Target (mm)",
        "Pos Pembanding",
        "Tahun (Pembanding)",
        "Bulan (Pembanding)",
        "HHMB Pembanding (mm)",
        "Keterangan",
        "_warna_hex",
    ]
    if pos_utama not in df.columns or not pos_pembanding:
        return pd.DataFrame(columns=cols_out)

    # Kumpulkan signature semua bulan pada setiap pos pembanding
    pembanding_map: Dict[Tuple[int, Tuple[Optional[float], ...]], List[Dict]] = {}
    for pos_p in pos_pembanding:
        if pos_p not in df.columns or pos_p == pos_utama:
            continue
        sp = df[pos_p]
        for (thn_p, bln_p), grp_p in sp.groupby([sp.index.year, sp.index.month]):
            sig_p = _monthly_daily_signature(grp_p)
            if sig_p is None:
                continue
            valid_p = grp_p.dropna()
            max_p = float(valid_p.max()) if len(valid_p) > 0 else np.nan
            pembanding_map.setdefault(sig_p, []).append({
                "pos": pos_p,
                "tahun": int(thn_p),
                "bulan_num": int(bln_p),
                "bulan": _NAMA_BULAN_ID[int(bln_p) - 1],
                "max_v": max_p,
            })

    rows = []
    su = df[pos_utama]
    idx_no = 0
    for (thn_u, bln_u), grp_u in su.groupby([su.index.year, su.index.month]):
        sig_u = _monthly_daily_signature(grp_u)
        if sig_u is None:
            continue
        matches = pembanding_map.get(sig_u)
        if not matches:
            continue
        valid_u = grp_u.dropna()
        max_u = float(valid_u.max()) if len(valid_u) > 0 else np.nan
        thn_ui = int(thn_u)
        bln_ui = int(bln_u)
        bln_u_lbl = _NAMA_BULAN_ID[bln_ui - 1]

        for m in matches:
            idx_no += 1
            same_ym = (thn_ui == m["tahun"] and bln_ui == m["bulan_num"])
            ket = "Data harian 1 bulan penuh sama persis (Periode sama)" if same_ym else "Data harian 1 bulan penuh sama persis"
            is_ext = pd.notna(max_u) and max_u > ambang_fisik
            warna = config.WARNA_HHMT_MERAH if is_ext else config.WARNA_HHMT_KUNING
            rows.append({
                "No": idx_no,
                "Tahun (Target)": thn_ui,
                "Bulan (Target)": bln_u_lbl,
                "HHMB Target (mm)": f"{max_u:.1f}" if pd.notna(max_u) else "—",
                "Pos Pembanding": m["pos"],
                "Tahun (Pembanding)": m["tahun"],
                "Bulan (Pembanding)": m["bulan"],
                "HHMB Pembanding (mm)": f"{m['max_v']:.1f}" if pd.notna(m["max_v"]) else "—",
                "Keterangan": ket,
                "_warna_hex": warna,
            })

    return pd.DataFrame(rows, columns=cols_out)
