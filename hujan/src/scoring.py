"""
Modul Scoring: Perhitungan skor kualitas data transparan (A11),
tabel rekapitulasi seluruh pengujian hipotesis (A3),
dan kesimpulan naratif otomatis berbasis bukti hidrologis nyata.
"""

from typing import Dict, List, Tuple, Optional, Any
import numpy as np
import pandas as pd
import config


def hitung_skor_kualitas_transparan(
    pos_utama: str,
    pos_pembanding: List[str],
    df_harian: pd.DataFrame,
    res_homogenitas: Dict,
    res_independensi: Dict,
    res_raps: Dict,
    dmc_dict: Dict,
    negatif_count: int,
    duplikat_count: int,
    outlier_count: int,
    ekstrem_unverified_count: int,
    bulan_dicurigai_count: int,
    qc_status_pembanding: Optional[Dict[str, str]] = None
) -> Tuple[Dict, pd.DataFrame]:
    """
    A11: Menghitung skor kualitas data 0 - 100 dengan tabel transparan:
    1. Kelengkapan Pos Utama (20%) & Pembanding (10%)
    2. Validitas Fisik & Anomali (20%): dipotong jika ada negatif, run identik, ekstrem tak terkonfirmasi, bulan dicurigai
    3. Konsistensi RAPS & Massa Ganda (20%)
    4. Homogenitas Deret Waktu (15%)
    5. Independensi Serial Lag-1 (15%)
    """
    s_u = df_harian[pos_utama]
    pct_u = (s_u.notna().sum() / len(s_u)) if len(s_u) > 0 else 0.0

    pct_pb_list = []
    for p in pos_pembanding:
        s_p = df_harian[p]
        pct_pb_list.append((s_p.notna().sum() / len(s_p)) if len(s_p) > 0 else 0.0)
    pct_pb_mean = float(np.mean(pct_pb_list)) if pct_pb_list else 0.0

    # 1. Kelengkapan
    skor_kelengkapan_u = round(pct_u * 20.0, 1)
    skor_kelengkapan_pb = round(pct_pb_mean * 10.0, 1)

    # 2. Validitas Fisik (Maks 20)
    penalti_fisik = 0.0
    alasan_fisik = []
    if negatif_count > 0:
        penalti_fisik += min(5.0, negatif_count * 2.0)
        alasan_fisik.append(f"{negatif_count} data negatif")
    if duplikat_count > 0:
        penalti_fisik += min(4.0, duplikat_count * 0.5)
        alasan_fisik.append(f"{duplikat_count} run identik")
    if ekstrem_unverified_count > 0:
        penalti_fisik += min(4.0, ekstrem_unverified_count * 1.0)
        alasan_fisik.append(f"{ekstrem_unverified_count} ekstrem tak terkonfirmasi")
    if bulan_dicurigai_count > 0:
        penalti_fisik += min(6.0, bulan_dicurigai_count * 2.0)
        alasan_fisik.append(f"{bulan_dicurigai_count} bulan dicurigai nol palsu")

    skor_fisik = round(max(0.0, 20.0 - penalti_fisik), 1)

    # 3. Konsistensi RAPS & DMC (Maks 20)
    skor_konsistensi = 20.0
    alasan_konsistensi = []
    if res_raps.get("valid", False) and not res_raps.get("konsisten", False):
        skor_konsistensi -= 8.0
        alasan_konsistensi.append("Uji RAPS tidak konsisten")
    if dmc_dict.get("valid", False) and dmc_dict.get("ada_patahan", False):
        skor_konsistensi -= 7.0
        alasan_konsistensi.append(f"Patahan kemiringan DMC tahun {dmc_dict.get('tahun_patah')}")
    skor_konsistensi = round(max(0.0, skor_konsistensi), 1)

    # 4. Homogenitas (Maks 15)
    klas_homo = res_homogenitas.get("klasifikasi", "Homogen")
    if klas_homo == "Homogen":
        skor_homogenitas = 15.0
        alasan_homo = "6 uji homogenitas lolos / konsisten"
    elif klas_homo == "Mungkin Tidak Homogen":
        skor_homogenitas = 9.0
        alasan_homo = "2 uji menolak H0"
    else:
        skor_homogenitas = 4.0
        alasan_homo = f">=3 uji menolak H0 ({res_homogenitas.get('jumlah_uji_tolak')} uji tolak)"

    # 5. Independensi (Maks 15)
    if res_independensi.get("valid", False):
        if res_independensi.get("soewarno_independen", True):
            skor_independensi = 15.0
            alasan_indep = "Korelasi lag-1 bebas serial (t-hitung < t-kritis)"
        else:
            skor_independensi = 7.0
            alasan_indep = "Terindikasi korelasi serial lag-1 signifikan"
    else:
        skor_independensi = 10.0
        alasan_indep = "Data n kecil untuk uji serial"

    total_skor = round(
        skor_kelengkapan_u + skor_kelengkapan_pb + skor_fisik +
        skor_konsistensi + skor_homogenitas + skor_independensi,
        1
    )

    # Label Tiga Tingkat (Ambang Tertulis)
    if total_skor >= 80.0:
        label = "Layak"
        warna = "#28a745"
        kategori_desc = "Memenuhi seluruh kriteria mutu dan asumsi dasar hidrologi."
    elif total_skor >= 60.0:
        label = "Layak dengan Koreksi"
        warna = "#ffc107"
        kategori_desc = "Dapat digunakan dengan penyesuaian/koreksi pada periode anomali."
    else:
        label = "Tidak Layak"
        warna = "#dc3545"
        kategori_desc = "Tingkat ketidaklengkapan atau anomali terlalu tinggi untuk analisis frekuensi langsung."

    tabel_skor = pd.DataFrame([
        {
            "Komponen Evaluasi": "Kelengkapan Pos Utama",
            "Bobot Maks": "20%",
            "Nilai Tercapai": f"{skor_kelengkapan_u} / 20",
            "Dasar Penilaian / Alasan Penalti": f"Terisi {pct_u*100:.1f}% dari kalender harian"
        },
        {
            "Komponen Evaluasi": "Kelengkapan Pos Pembanding",
            "Bobot Maks": "10%",
            "Nilai Tercapai": f"{skor_kelengkapan_pb} / 10",
            "Dasar Penilaian / Alasan Penalti": f"Rerata terisi {pct_pb_mean*100:.1f}%"
        },
        {
            "Komponen Evaluasi": "Validitas Fisik & Kejadian Ekstrem",
            "Bobot Maks": "20%",
            "Nilai Tercapai": f"{skor_fisik} / 20",
            "Dasar Penilaian / Alasan Penalti": "; ".join(alasan_fisik) if alasan_fisik else "Tidak ada anomali fisik negatif/duplikat/ekstrem"
        },
        {
            "Komponen Evaluasi": "Konsistensi (RAPS & DMC)",
            "Bobot Maks": "20%",
            "Nilai Tercapai": f"{skor_konsistensi} / 20",
            "Dasar Penilaian / Alasan Penalti": "; ".join(alasan_konsistensi) if alasan_konsistensi else "Kurva konsisten dalam batas kritis 95%"
        },
        {
            "Komponen Evaluasi": "Uji Homogenitas (6 Uji)",
            "Bobot Maks": "15%",
            "Nilai Tercapai": f"{skor_homogenitas} / 15",
            "Dasar Penilaian / Alasan Penalti": alasan_homo
        },
        {
            "Komponen Evaluasi": "Independensi Serial Lag-1",
            "Bobot Maks": "15%",
            "Nilai Tercapai": f"{skor_independensi} / 15",
            "Dasar Penilaian / Alasan Penalti": alasan_indep
        },
        {
            "Komponen Evaluasi": "TOTAL SKOR MUTU",
            "Bobot Maks": "100%",
            "Nilai Tercapai": f"{total_skor} / 100",
            "Dasar Penilaian / Alasan Penalti": f"Klasifikasi Akhir: {label.upper()} ({kategori_desc})"
        }
    ])

    skor_info = {
        "pos": pos_utama,
        "skor_total": total_skor,
        "label": label,
        "kategori": label,
        "warna": warna,
        "deskripsi": kategori_desc,
        "penalti_fisik": penalti_fisik,
        "alasan_fisik": alasan_fisik
    }

    return skor_info, tabel_skor


def buat_tabel_rekap_pengujian_lengkap(
    pos_utama: str,
    res_spearman_tren: Dict,
    res_independensi: Dict,
    res_homogenitas: Dict,
    res_raps: Dict,
    dmc_dict: Dict,
    grubbs_dict: Dict
) -> pd.DataFrame:
    """
    A3: Rekapitulasi LENGKAP seluruh uji statistik:
    - Tren: Mann-Kendall, Sen's slope, Spearman rank
    - Independensi: Soewarno Spearman lag-1, Pearson lag-1, Durbin-Watson, Runs Test
    - Homogenitas (6 uji): Uji F, Uji t, Pettitt, SNHT, Buishand, von Neumann
    - Konsistensi: RAPS, Double Mass Curve
    - Outlier Maksimum: Grubbs-Beck
    """
    rekap = []

    # 1. Tren Mann-Kendall
    if res_spearman_tren.get("valid", False):
        rekap.append({
            "Uji Statistik": "Uji Tren Mann-Kendall",
            "Hipotesis Nol (H0)": "Tidak ada tren curah hujan tahunan",
            "Statistik Uji": f"Z = {res_spearman_tren['mk_z']}",
            "P-Value / Nilai Kritis": f"p = {res_spearman_tren['mk_p']}",
            "Keputusan": "Tolak H0 (Ada Tren)" if res_spearman_tren["ada_tren"] else "Terima H0 (Tidak Ada Tren)",
            "Makna Hidrologis": f"Seri {res_spearman_tren['arah_tren'].lower()}"
        })
        rekap.append({
            "Uji Statistik": "Uji Tren Spearman Rank",
            "Hipotesis Nol (H0)": "Tidak ada korelasi rank terhadap tahun",
            "Statistik Uji": f"rho = {res_spearman_tren['spearman_rho']}",
            "P-Value / Nilai Kritis": f"p = {res_spearman_tren['spearman_p']}",
            "Keputusan": "Tolak H0" if res_spearman_tren["ada_tren"] else "Terima H0",
            "Makna Hidrologis": f"Sen's slope = {res_spearman_tren['sen_slope']} mm/tahun"
        })

    # 2. Independensi Serial Soewarno (Spearman Lag-1)
    if res_independensi.get("valid", False):
        rekap.append({
            "Uji Statistik": "Korelasi Serial Soewarno (Spearman Lag-1)",
            "Hipotesis Nol (H0)": "Data tahunan saling bebas (independen)",
            "Statistik Uji": f"r1 = {res_independensi['r1_soewarno']}, t = {res_independensi['t_hitung']}",
            "P-Value / Nilai Kritis": f"t-kritis = {res_independensi['t_kritis']} (df={res_independensi['df']})",
            "Keputusan": "Terima H0 (Independen)" if res_independensi["soewarno_independen"] else "Tolak H0",
            "Makna Hidrologis": "Asumsi kebebasan acak terpenuhi untuk analisis banjir"
        })
        rekap.append({
            "Uji Statistik": "Korelasi Serial Pearson Lag-1",
            "Hipotesis Nol (H0)": "Tidak ada autokorelasi linier lag-1",
            "Statistik Uji": f"r1 = {res_independensi['r1_pearson']}",
            "P-Value / Nilai Kritis": f"p = {res_independensi['p_pearson']}",
            "Keputusan": "Terima H0" if res_independensi["soewarno_independen"] else "Tolak H0",
            "Makna Hidrologis": f"Durbin-Watson = {res_independensi['durbin_watson']}"
        })
        rekap.append({
            "Uji Statistik": "Runs Test (Wald-Wolfowitz)",
            "Hipotesis Nol (H0)": "Urutan nilai di atas/bawah median acak",
            "Statistik Uji": f"Runs = {res_independensi['runs_count']}, Z = {res_independensi['z_runs']}",
            "P-Value / Nilai Kritis": f"p = {res_independensi['p_runs']}",
            "Keputusan": "Terima H0 (Acak)" if res_independensi["runs_independen"] else "Tolak H0",
            "Makna Hidrologis": "Fluktuasi tahun basah/kering berselang-seling acak"
        })

    # 3. Enam Uji Homogenitas (A3)
    ft = res_homogenitas.get("hasil_ft", {})
    if ft.get("valid", False):
        rekap.append({
            "Uji Statistik": "Uji F (Kestabilan Varians)",
            "Hipotesis Nol (H0)": "Varians paruh 1 = paruh 2",
            "Statistik Uji": f"F = {ft['f_stat']}",
            "P-Value / Nilai Kritis": f"p = {ft.get('p_f_str', '-')}",
            "Keputusan": "Terima H0 (Homogen)" if ft["homogen_varians"] else "Tolak H0",
            "Makna Hidrologis": "Variabilitas hujan antar dekade terbukti stabil"
        })
        rekap.append({
            "Uji Statistik": "Uji t (Kestabilan Rata-Rata)",
            "Hipotesis Nol (H0)": "Rata-rata paruh 1 = paruh 2",
            "Statistik Uji": f"t = {ft['t_stat']}",
            "P-Value / Nilai Kritis": f"p = {ft.get('p_t_str', '-')}",
            "Keputusan": "Terima H0 (Homogen)" if ft["homogen_rata"] else "Tolak H0",
            "Makna Hidrologis": "Rata-rata tidak mengalami pergeseran signifikan"
        })

    pet = res_homogenitas.get("hasil_pettitt", {})
    if pet.get("valid", False):
        rekap.append({
            "Uji Statistik": "Pettitt Change-Point Test",
            "Hipotesis Nol (H0)": "Deret homogen tanpa titik patah",
            "Statistik Uji": f"K = {pet['k_stat']}",
            "P-Value / Nilai Kritis": f"p = {pet.get('p_val_str', '-')}",
            "Keputusan": "Terima H0 (Homogen)" if pet["homogen"] else f"Tolak H0 (Patah: {pet['tahun_patah']})",
            "Makna Hidrologis": "Tidak terjadi perubahan mendadak akibat relokasi alat"
        })

    snht = res_homogenitas.get("hasil_snht", {})
    if snht.get("valid", False):
        rekap.append({
            "Uji Statistik": "SNHT (Alexandersson)",
            "Hipotesis Nol (H0)": "Deret baku terdistribusi normal standar",
            "Statistik Uji": f"T = {snht['t_stat']}",
            "P-Value / Nilai Kritis": f"T-kritis = {snht['t_kritis']}",
            "Keputusan": "Terima H0 (Homogen)" if snht["homogen"] else f"Tolak H0 (Patah: {snht['tahun_patah']})",
            "Makna Hidrologis": "Keseragaman deret terkonfirmasi"
        })

    bui = res_homogenitas.get("hasil_buishand", {})
    if bui.get("valid", False):
        rekap.append({
            "Uji Statistik": "Buishand Range Test",
            "Hipotesis Nol (H0)": "Kumulatif deviasi terdistribusi simetris",
            "Statistik Uji": f"R/sqrt(n) = {bui['r_scaled']}",
            "P-Value / Nilai Kritis": f"R-kritis = {bui['r_kritis']}",
            "Keputusan": "Terima H0 (Homogen)" if bui["homogen"] else "Tolak H0",
            "Makna Hidrologis": "Deviasi kumulatif berada dalam toleransi"
        })

    vn = res_homogenitas.get("hasil_von_neumann", {})
    if vn.get("valid", False):
        rekap.append({
            "Uji Statistik": "von Neumann Ratio Test",
            "Hipotesis Nol (H0)": "Rasio varians selisih berurutan = 2",
            "Statistik Uji": f"N = {vn['v_stat']}",
            "P-Value / Nilai Kritis": f"Rentang Kritis: {vn['rentang_homogen']}",
            "Keputusan": "Terima H0 (Homogen)" if vn["homogen"] else "Tolak H0",
            "Makna Hidrologis": "Stasioneritas deret waktu terkonfirmasi"
        })

    # 4. Konsistensi RAPS & DMC
    if res_raps.get("valid", False):
        rekap.append({
            "Uji Statistik": "Uji Konsistensi RAPS",
            "Hipotesis Nol (H0)": "Akumulasi deviasi konsisten",
            "Statistik Uji": f"Q = {res_raps['Q_stat']}, R = {res_raps['R_stat']}",
            "P-Value / Nilai Kritis": f"Q-crit={res_raps['Q_kritis']}, R-crit={res_raps['R_kritis']} ({res_raps.get('tingkat_kepercayaan', '95%')})",
            "Keputusan": "Terima H0 (Konsisten)" if res_raps["konsisten"] else "Tolak H0",
            "Makna Hidrologis": "Perekaman data konsisten tanpa lonjakan buatan"
        })

    if dmc_dict.get("valid", False):
        rekap.append({
            "Uji Statistik": "Kurva Massa Ganda (Chow Test)",
            "Hipotesis Nol (H0)": "Kemiringan kumulatif tunggal / konstan",
            "Statistik Uji": f"F = {dmc_dict.get('f_stat_patah', 0.0)}",
            "P-Value / Nilai Kritis": f"p = {dmc_dict.get('p_value_patah', 1.0):.4f}",
            "Keputusan": "Tolak H0 (Ada Patahan)" if dmc_dict.get("ada_patahan") else "Terima H0 (Konsisten)",
            "Makna Hidrologis": f"R2 = {dmc_dict.get('r2_tunggal', '-')} ({'Perlu koreksi' if dmc_dict.get('ada_patahan') else 'Tidak perlu koreksi'})"
        })

    # 5. Outlier Grubbs-Beck
    if grubbs_dict and grubbs_dict.get("n_tahun", 0) >= 5:
        rekap.append({
            "Uji Statistik": "Uji Pencilan Grubbs (Maksimum Tahunan)",
            "Hipotesis Nol (H0)": "Tidak ada pencilan tunggal ekstrem",
            "Statistik Uji": f"G = {grubbs_dict['G_hitung']}",
            "P-Value / Nilai Kritis": f"G-kritis = {grubbs_dict['G_kritis']}",
            "Keputusan": "Tolak H0 (Ada Pencilan)" if grubbs_dict["ada_outlier"] else "Terima H0 (Bebas Outlier)",
            "Makna Hidrologis": f"Maksimum: {grubbs_dict['nilai_ekstrem']} mm (Thn {grubbs_dict['tahun_ekstrem']})"
        })

    return pd.DataFrame(rekap)


def bangun_kesimpulan_naratif_lengkap(
    pos_utama: str,
    pos_pembanding: List[str],
    skor_dict: Dict,
    res_homogenitas: Dict,
    res_independensi: Dict,
    res_spearman_tren: Dict,
    dmc_dict: Dict,
    outlier_summary: Dict,
    negatif_count: int,
    bulan_dicurigai_count: int,
    n_tahun_efektif: int,
    qc_status_pembanding: Optional[Dict[str, str]] = None
) -> str:
    """
    A11: Narasi kesimpulan otomatis berbasis bukti nyata (tanpa pujian bawaan).
    Menyertakan paragraf 'Catatan Kehati-hatian' jika n < 15 atau terdapat temuan A2.
    """
    label = skor_dict["label"]
    skor = skor_dict["skor_total"]
    klas_homo = res_homogenitas.get("klasifikasi", "Homogen")

    paragraf = []

    # Paragraf 1: Skor dan Klasifikasi
    paragraf.append(
        f"Evaluasi kualitas dan konsistensi data curah hujan pos **{pos_utama}** menghasilkan skor kelayakan keseluruhan "
        f"sebesar **{skor}/100** dengan klasifikasi akhir **{label.upper()}**. Evaluasi ini didasarkan pada perbandingan "
        f"dengan stasiun sekitar ({', '.join(pos_pembanding)}) dengan tingkat signifikansi α = 0.05."
    )

    # Paragraf 2: Bukti Uji Statistik
    bukti = []
    if res_homogenitas.get("jumlah_uji_tolak", 0) <= 1:
        bukti.append(f"deret data homogen secara statistik ({res_homogenitas.get('total_uji', 6) - res_homogenitas.get('jumlah_uji_tolak', 0)} dari {res_homogenitas.get('total_uji', 6)} uji menerima H0)")
    else:
        bukti.append(f"terdapat {res_homogenitas.get('jumlah_uji_tolak', 0)} uji homogenitas yang menolak H0 ({klas_homo})")

    if res_independensi.get("soewarno_independen", True):
        bukti.append("asumsi independensi serial lag-1 terpenuhi (acak bebas)")
    else:
        bukti.append("terdeteksi ketergantungan serial lag-1 yang signifikan")

    if res_spearman_tren.get("ada_tren", False):
        bukti.append(f"terdeteksi tren perubahan iklim ({res_spearman_tren.get('arah_tren')})")
    else:
        bukti.append("kondisi iklim bersifat stasioner tanpa tren yang signifikan")

    paragraf.append("Berdasarkan hasil uji inferensial hidrologis: " + "; ".join(bukti) + ".")

    # Paragraf 3: Temuan Anomali Fisik
    anomali_teks = []
    if bulan_dicurigai_count > 0:
        anomali_teks.append(f"ditemukan **{bulan_dicurigai_count} bulan** yang dicurigai sebagai nol palsu (bulan basah bercurah 0 mm)")
    if negatif_count > 0:
        anomali_teks.append(f"terdapat {negatif_count} entri data bernilai negatif")
    tot_outlier = outlier_summary.get("total_unik_harian", 0)
    if tot_outlier > 0:
        anomali_teks.append(f"terdapat {tot_outlier} pencilan harian (IQR: {outlier_summary.get('total_iqr')}, MAD: {outlier_summary.get('total_mad')}, irisan: {outlier_summary.get('irisan_iqr_mad')})")

    if anomali_teks:
        paragraf.append("Temuan anomali pada rekaman data: " + "; ".join(anomali_teks) + ".")
    else:
        paragraf.append("Tidak ditemukan anomali fisik serius seperti nilai negatif atau pencilan tak wajar.")

    # Paragraf 4: CATATAN KEHATI-HATIAN (Wajib jika n < 15 atau ada A2)
    catatan_kehati_hatian = []
    if n_tahun_efektif < 15:
        catatan_kehati_hatian.append(
            f"Panjang sampel tahunan efektif ({n_tahun_efektif} tahun) berada di bawah batas rekomendasi standar WMO "
            f"(minimal 15–30 tahun) untuk analisis debit banjir rancangan dengan periode ulang tinggi (> 25 tahun)."
        )
    if bulan_dicurigai_count > 0:
        catatan_kehati_hatian.append(
            "Adanya bulan basah bernilai 0 mm (diduga nol palsu) berisiko mengecilkan total curah hujan tahunan "
            "dan membiaskan neraca air bulanan."
        )
    if qc_status_pembanding:
        buruk = [p for p, st in qc_status_pembanding.items() if st in ["Buruk", "Belum QC"]]
        if buruk:
            catatan_kehati_hatian.append(f"Pos pembanding ({', '.join(buruk)}) memiliki catatan kualitas rendah yang perlu diwaspadai.")

    if catatan_kehati_hatian:
        paragraf.append("**Catatan Kehati-hatian:** " + " ".join(catatan_kehati_hatian))

    # Paragraf 5: Rekomendasi Penggunaan
    if label == "Layak":
        paragraf.append(
            f"**Rekomendasi:** Dataset pos {pos_utama} layak dipakai untuk analisis hidrologi, pemodelan DAS Citanduy, "
            f"dan estimasi curah hujan andalan dengan tetap memperhatikan pencilan ekstrem yang telah ditandai."
        )
    elif label == "Layak dengan Koreksi":
        paragraf.append(
            f"**Rekomendasi:** Dataset pos {pos_utama} direkomendasikan untuk digunakan dengan koreksi atau mengabaikan "
            f"tahun-tahun yang memuat bulan dicurigai kosong pada analisis debit puncak."
        )
    else:
        paragraf.append(
            f"**Rekomendasi:** Dataset pos {pos_utama} tidak disarankan untuk digunakan langsung tanpa rekonstruksi "
            f"data atau penggantian stasiun referensi."
        )

    return "\n\n".join(paragraf)


# ==============================================================================
# SKORING, REKAP, DAN KESIMPULAN RESMI BERBASIS MODUL 1
# ==============================================================================

def hitung_skor_kualitas_modul1(
    pos_utama: str,
    pos_pembanding: List[str],
    df_harian: pd.DataFrame,
    modul1_res: Dict[str, Any],
    negatif_count: int,
    duplikat_count: int,
    ekstrem_unverified_count: int,
    bulan_dicurigai_count: int,
) -> Tuple[Dict[str, Any], pd.DataFrame]:
    """
    Menghitung skor mutu data (0 - 100) dengan bobot resmi Modul 1 di config.py:
    - Kelengkapan Pos Utama (20%) & Pembanding (10%)
    - Validitas Fisik & Anomali (20%)
    - Uji Outlier WRC 1981 (10%)
    - Uji Trend Spearman Modul 1 (10%)
    - Uji Stabilitas Varians & Mean F & t (15%)
    - Uji Independensi Box-Jenkins r1 (15%)
    Uji Tambahan (RAPS/DMC, Mann-Kendall, Pettitt, dll.) TIDAK masuk skor.
    """
    bobot = config.BOBOT_SKOR_MODUL1
    s_u = df_harian[pos_utama]
    pct_u = (s_u.notna().sum() / len(s_u)) if len(s_u) > 0 else 0.0

    pct_pb_list = []
    for p in pos_pembanding:
        s_p = df_harian[p]
        pct_pb_list.append((s_p.notna().sum() / len(s_p)) if len(s_p) > 0 else 0.0)
    pct_pb_mean = float(np.mean(pct_pb_list)) if pct_pb_list else 0.0

    skor_kelengkapan_u = round(pct_u * bobot["kelengkapan_utama"], 1)
    skor_kelengkapan_pb = round(pct_pb_mean * bobot["kelengkapan_pembanding"], 1)

    # Validitas Fisik (Maks 20)
    penalti_fisik = 0.0
    alasan_fisik = []
    if negatif_count > 0:
        penalti_fisik += min(5.0, negatif_count * 2.0)
        alasan_fisik.append(f"{negatif_count} data negatif")
    if duplikat_count > 0:
        penalti_fisik += min(4.0, duplikat_count * 0.5)
        alasan_fisik.append(f"{duplikat_count} run identik")
    if ekstrem_unverified_count > 0:
        penalti_fisik += min(4.0, ekstrem_unverified_count * 1.0)
        alasan_fisik.append(f"{ekstrem_unverified_count} ekstrem tak terkonfirmasi")
    if bulan_dicurigai_count > 0:
        penalti_fisik += min(6.0, bulan_dicurigai_count * 2.0)
        alasan_fisik.append(f"{bulan_dicurigai_count} bulan dicurigai nol palsu")
    skor_fisik = round(max(0.0, bobot["validitas_fisik"] - penalti_fisik), 1)

    # Outlier WRC (10)
    res_out = modul1_res.get("outlier", {})
    st_out = res_out.get("status_skor", "tidak_dapat_diuji")
    skor_outlier = float(config.SKOR_OUTLIER_MODUL1.get(st_out, 5.0))
    alasan_out = res_out.get("kesimpulan", "Uji outlier tidak dapat dijalankan.")

    # Trend Spearman (10)
    res_tr = modul1_res.get("trend", {})
    st_tr = res_tr.get("status_skor", "tidak_dapat_diuji")
    skor_trend = float(config.SKOR_TREND_MODUL1.get(st_tr, 5.0))
    alasan_trend = res_tr.get("kesimpulan", "Uji trend tidak dapat dijalankan.")

    # Stabilitas F & t (15)
    res_st = modul1_res.get("stabilitas", {})
    st_stab = res_st.get("status_skor", "tidak_dapat_diuji")
    skor_stabilitas = float(config.SKOR_STABILITAS_MODUL1.get(st_stab, 7.5))
    if res_st.get("valid"):
        alasan_stab = f"Uji F: {res_st.get('kesimpulan_f')}; Uji t: {res_st.get('kesimpulan_t')}"
    else:
        alasan_stab = res_st.get("peringatan") or "Uji stabilitas tidak dapat dijalankan."

    # Independensi r1 (15)
    res_ind = modul1_res.get("independensi", {})
    st_ind = res_ind.get("status_skor", "n_kecil")
    skor_indep = float(config.SKOR_INDEPENDENSI_MODUL1.get(st_ind, 10.0))
    alasan_indep = res_ind.get("kesimpulan", "Uji independensi tidak dapat dijalankan.")

    total_skor = round(
        skor_kelengkapan_u
        + skor_kelengkapan_pb
        + skor_fisik
        + skor_outlier
        + skor_trend
        + skor_stabilitas
        + skor_indep,
        1,
    )

    if total_skor >= 80.0:
        label = "Layak"
        warna = "#28a745"
        kategori_desc = "Memenuhi seluruh kriteria mutu dan asumsi dasar hidrologi Modul 1."
    elif total_skor >= 60.0:
        label = "Layak dengan Koreksi"
        warna = "#ffc107"
        kategori_desc = "Dapat digunakan dengan verifikasi/koreksi pada periode anomali atau outlier."
    else:
        label = "Tidak Layak"
        warna = "#dc3545"
        kategori_desc = "Tingkat ketidaklengkapan, anomali, atau pelanggaran asumsi terlalu tinggi."

    tabel_skor = pd.DataFrame([
        {
            "Komponen Evaluasi": "Kelengkapan Pos Utama",
            "Bobot Maks": f"{bobot['kelengkapan_utama']:.0f}%",
            "Nilai Tercapai": f"{skor_kelengkapan_u} / {bobot['kelengkapan_utama']:.0f}",
            "Dasar Penilaian / Alasan Penalti": f"Terisi {pct_u*100:.1f}% dari kalender harian",
        },
        {
            "Komponen Evaluasi": "Kelengkapan Pos Pembanding",
            "Bobot Maks": f"{bobot['kelengkapan_pembanding']:.0f}%",
            "Nilai Tercapai": f"{skor_kelengkapan_pb} / {bobot['kelengkapan_pembanding']:.0f}",
            "Dasar Penilaian / Alasan Penalti": f"Rerata terisi {pct_pb_mean*100:.1f}%",
        },
        {
            "Komponen Evaluasi": "Validitas Fisik & Kejadian Ekstrem",
            "Bobot Maks": f"{bobot['validitas_fisik']:.0f}%",
            "Nilai Tercapai": f"{skor_fisik} / {bobot['validitas_fisik']:.0f}",
            "Dasar Penilaian / Alasan Penalti": "; ".join(alasan_fisik) if alasan_fisik else "Tidak ada anomali fisik negatif/duplikat/ekstrem",
        },
        {
            "Komponen Evaluasi": "Uji Outlier (WRC 1981)",
            "Bobot Maks": f"{bobot['outlier_wrc']:.0f}%",
            "Nilai Tercapai": f"{skor_outlier} / {bobot['outlier_wrc']:.0f}",
            "Dasar Penilaian / Alasan Penalti": alasan_out,
        },
        {
            "Komponen Evaluasi": "Uji Trend (Spearman Modul 1)",
            "Bobot Maks": f"{bobot['trend_spearman']:.0f}%",
            "Nilai Tercapai": f"{skor_trend} / {bobot['trend_spearman']:.0f}",
            "Dasar Penilaian / Alasan Penalti": alasan_trend,
        },
        {
            "Komponen Evaluasi": "Uji Stabilitas Varians & Mean (F & t)",
            "Bobot Maks": f"{bobot['stabilitas_ft']:.0f}%",
            "Nilai Tercapai": f"{skor_stabilitas} / {bobot['stabilitas_ft']:.0f}",
            "Dasar Penilaian / Alasan Penalti": alasan_stab,
        },
        {
            "Komponen Evaluasi": "Uji Independensi Serial (Box-Jenkins r1)",
            "Bobot Maks": f"{bobot['independensi_r1']:.0f}%",
            "Nilai Tercapai": f"{skor_indep} / {bobot['independensi_r1']:.0f}",
            "Dasar Penilaian / Alasan Penalti": alasan_indep,
        },
        {
            "Komponen Evaluasi": "TOTAL SKOR MUTU",
            "Bobot Maks": "100%",
            "Nilai Tercapai": f"{total_skor} / 100",
            "Dasar Penilaian / Alasan Penalti": f"Klasifikasi Akhir: {label.upper()} ({kategori_desc})",
        },
    ])

    skor_info = {
        "pos": pos_utama,
        "skor_total": total_skor,
        "label": label,
        "kategori": label,
        "warna": warna,
        "deskripsi": kategori_desc,
        "penalti_fisik": penalti_fisik,
        "alasan_fisik": alasan_fisik,
        "rincian_komponen": {
            "kelengkapan_utama": skor_kelengkapan_u,
            "kelengkapan_pembanding": skor_kelengkapan_pb,
            "validitas_fisik": skor_fisik,
            "outlier_wrc": skor_outlier,
            "trend_spearman": skor_trend,
            "stabilitas_ft": skor_stabilitas,
            "independensi_r1": skor_indep,
        },
    }
    return skor_info, tabel_skor


def buat_tabel_rekap_modul1(modul1_res: Dict[str, Any]) -> pd.DataFrame:
    """
    Menyusun tabel rekapitulasi RESMI keempat uji Modul 1 (WRC 1981, Spearman,
    Stabilitas F & t, Independensi Box-Jenkins) dari SATU objek hasil.
    """
    rekap = []
    out = modul1_res.get("outlier", {})
    tr = modul1_res.get("trend", {})
    st = modul1_res.get("stabilitas", {})
    ind = modul1_res.get("independensi", {})

    # 1. Outlier WRC 1981
    if out.get("valid"):
        rekap.append({
            "Uji Statistik (Modul 1)": "1. Uji Outlier (WRC 1981)",
            "Hipotesis / Kriteria": out.get("jenis_pemeriksaan", "-"),
            "Statistik Uji": f"n={out['n']}, Cs={out['Cs']:.3f}, Kn={out['Kn']:.3f}",
            "Nilai Batas / Kritis": f"Batas bawah={out['batas_bawah_mm']:.1f} mm; atas={out['batas_atas_mm']:.1f} mm",
            "Keputusan": "Tidak Ada Outlier" if not out["daftar_outlier"] else f"{len(out['daftar_outlier'])} Outlier Terdeteksi",
            "Makna Hidrologis": out.get("kesimpulan", "-"),
        })
    else:
        rekap.append({
            "Uji Statistik (Modul 1)": "1. Uji Outlier (WRC 1981)",
            "Hipotesis / Kriteria": "Tabel 3.1 Kn (minimal n = 10)",
            "Statistik Uji": f"n={out.get('n', 0)}",
            "Nilai Batas / Kritis": "-",
            "Keputusan": "Tidak Dapat Diuji",
            "Makna Hidrologis": out.get("kesimpulan", "Uji outlier tidak dapat dijalankan."),
        })

    # 2. Trend Spearman
    if tr.get("valid"):
        rekap.append({
            "Uji Statistik (Modul 1)": "2. Uji Trend (Spearman)",
            "Hipotesis / Kriteria": f"t({tr['v']}, 2.5%) < tt < t({tr['v']}, 97.5%)",
            "Statistik Uji": f"n={tr['n']}, Rsp={tr['Rsp']:.4f}, tt={tr['tt_str']}",
            "Nilai Batas / Kritis": f"[{tr['t_kritis_bawah']:.4f}, {tr['t_kritis_atas']:.4f}] (v={tr['v']})",
            "Keputusan": tr["kesimpulan"],
            "Makna Hidrologis": "Seri stasioner terhadap waktu" if not tr["ada_trend"] else "Terdapat kecenderungan tren waktu",
        })
    else:
        rekap.append({
            "Uji Statistik (Modul 1)": "2. Uji Trend (Spearman)",
            "Hipotesis / Kriteria": "Minimal n = 3",
            "Statistik Uji": f"n={tr.get('n', 0)}",
            "Nilai Batas / Kritis": "-",
            "Keputusan": "Tidak Dapat Diuji",
            "Makna Hidrologis": tr.get("kesimpulan", "-"),
        })

    # 3. Stabilitas Varians (F) & Mean (t)
    if st.get("valid"):
        rekap.append({
            "Uji Statistik (Modul 1)": "3a. Uji Stabilitas Varians (Uji F)",
            "Hipotesis / Kriteria": f"Ft < F(v1={st['v1']}, v2={st['v2']}, 97.5%)",
            "Statistik Uji": f"n1={st['n1']}, n2={st['n2']}, Ft={st['Ft_str']}",
            "Nilai Batas / Kritis": f"F(97.5%) = {st['F_kritis_atas']:.4f}",
            "Keputusan": st["kesimpulan_f"],
            "Makna Hidrologis": "Sebaran varians paruh awal & akhir konsisten" if st["stabil_varians"] else "Terjadi perubahan varians antar periode",
        })
        rekap.append({
            "Uji Statistik (Modul 1)": "3b. Uji Stabilitas Mean (Uji t Pooled)",
            "Hipotesis / Kriteria": f"t(v={st['v_t']}, 2.5%) < tt < t(v={st['v_t']}, 97.5%)",
            "Statistik Uji": f"xbar1={st['mean1']:.1f}, xbar2={st['mean2']:.1f}, tt={st['tt']:.4f}",
            "Nilai Batas / Kritis": f"[{st['t_kritis_bawah']:.4f}, {st['t_kritis_atas']:.4f}] (v={st['v_t']})",
            "Keputusan": st["kesimpulan_t"],
            "Makna Hidrologis": "Rata-rata HHMT stabil antar periode" if st["stabil_mean"] else "Terjadi pergeseran rata-rata HHMT",
        })
    else:
        rekap.append({
            "Uji Statistik (Modul 1)": "3. Uji Stabilitas Varians & Mean (F & t)",
            "Hipotesis / Kriteria": "Minimal n = 4",
            "Statistik Uji": f"n={st.get('n', 0)}",
            "Nilai Batas / Kritis": "-",
            "Keputusan": "Tidak Dapat Diuji",
            "Makna Hidrologis": st.get("peringatan", "-"),
        })

    # 4. Independensi Box-Jenkins
    if ind.get("valid"):
        rekap.append({
            "Uji Statistik (Modul 1)": "4. Uji Independensi (Box-Jenkins)",
            "Hipotesis / Kriteria": "L < r1 < U (korelasi serial lag-1)",
            "Statistik Uji": f"n={ind['n']}, r1={ind['r1']:.4f}",
            "Nilai Batas / Kritis": f"L={ind['L']:.4f}, U={ind['U']:.4f}",
            "Keputusan": ind["kesimpulan"],
            "Makna Hidrologis": (
                "Asumsi independensi terpenuhi untuk analisis frekuensi"
                if ind["independen"]
                else "Terindikasi autokorelasi antar tahun berurutan"
            ),
        })
    else:
        rekap.append({
            "Uji Statistik (Modul 1)": "4. Uji Independensi (Box-Jenkins)",
            "Hipotesis / Kriteria": "Minimal n = 3",
            "Statistik Uji": f"n={ind.get('n', 0)}",
            "Nilai Batas / Kritis": "-",
            "Keputusan": "Tidak Dapat Diuji",
            "Makna Hidrologis": ind.get("kesimpulan", "-"),
        })

    return pd.DataFrame(rekap)


def bangun_kesimpulan_naratif_modul1(
    pos_utama: str,
    pos_pembanding: List[str],
    skor_dict: Dict[str, Any],
    modul1_res: Dict[str, Any],
    negatif_count: int,
    bulan_dicurigai_count: int,
    n_tahun_efektif: int,
) -> str:
    """
    Menyusun narasi kesimpulan resmi berbasis HANYA hasil Modul 1 (tanpa dipengaruhi
    Uji Tambahan) dan tanpa karakter Markdown mentah ('**' atau '$').
    """
    label = skor_dict["label"]
    skor = skor_dict["skor_total"]
    alpha = modul1_res.get("alpha", config.DEFAULT_ALPHA)

    out = modul1_res.get("outlier", {})
    tr = modul1_res.get("trend", {})
    st = modul1_res.get("stabilitas", {})
    ind = modul1_res.get("independensi", {})

    paragraf = []
    paragraf.append(
        f"Evaluasi kualitas data curah hujan pos {pos_utama} (Modul 1 - Analisis Curah Hujan, "
        f"Balai Teknik Bendungan) menghasilkan skor kelayakan sebesar {skor}/100 dengan klasifikasi "
        f"akhir {label.upper()} pada tingkat signifikansi alpha = {alpha:.2f}, dengan stasiun pembanding "
        f"({', '.join(pos_pembanding)})."
    )

    bukti = []
    bukti.append(f"Uji Outlier WRC (1981): {out.get('kesimpulan', '-')}")
    bukti.append(f"Uji Trend Spearman: {tr.get('kesimpulan', '-')}")
    if st.get("valid"):
        bukti.append(f"Uji Stabilitas: {st.get('kesimpulan_f', '-')} dan {st.get('kesimpulan_t', '-')}")
    else:
        bukti.append(f"Uji Stabilitas: {st.get('peringatan', 'Tidak dapat diuji')}")
    bukti.append(f"Uji Independensi (Box-Jenkins): {ind.get('kesimpulan', '-')}")
    paragraf.append("Hasil keempat uji statistik resmi Modul 1 pada seri HHMT (>= 50 mm): " + "; ".join(bukti) + ".")

    anomali_teks = []
    if bulan_dicurigai_count > 0:
        anomali_teks.append(f"ditemukan {bulan_dicurigai_count} bulan yang dicurigai nol palsu (bulan basah bercurah 0 mm)")
    if negatif_count > 0:
        anomali_teks.append(f"terdapat {negatif_count} entri data bernilai negatif")
    if anomali_teks:
        paragraf.append("Temuan anomali fisik harian: " + "; ".join(anomali_teks) + ".")
    else:
        paragraf.append("Tidak ditemukan anomali fisik harian berupa nilai negatif atau bulan nol palsu.")

    catatan = list(modul1_res.get("peringatan", []))
    if n_tahun_efektif < config.MIN_TAHUN_MODUL1:
        msg_n = f"Panjang sampel tahunan efektif ({n_tahun_efektif} tahun) kurang dari 20 tahun sesuai syarat Modul 1, sehingga hasil uji statistik kurang andal."
        if msg_n not in catatan:
            catatan.append(msg_n)
    if bulan_dicurigai_count > 0:
        catatan.append("Adanya bulan basah bernilai 0 mm berisiko membiaskan total curah hujan tahunan.")
    if catatan:
        paragraf.append("Catatan Kehati-hatian: " + " ".join(catatan))

    if label == "Layak":
        paragraf.append(
            f"Rekomendasi: Seri HHMT pos {pos_utama} layak digunakan untuk analisis hidrologi lanjutan "
            "sesuai standar Modul 1."
        )
    elif label == "Layak dengan Koreksi":
        paragraf.append(
            f"Rekomendasi: Seri data pos {pos_utama} dapat digunakan dengan melakukan verifikasi atau koreksi "
            "pada outlier atas maupun tahun dengan indikasi data kosong/anomali."
        )
    else:
        paragraf.append(
            f"Rekomendasi: Seri data pos {pos_utama} belum memenuhi syarat keandalan Modul 1 tanpa perbaikan "
            "atau pemutakhiran data dasar."
        )

    return "\n\n".join(paragraf)
