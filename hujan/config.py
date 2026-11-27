"""
Modul Konfigurasi Default & Parameter Hidrologi Lengkap
Mendukung:
- Batas fisik & toleransi data hilang
- Tabel nilai kritis RAPS (Q/sqrt(n) & R/sqrt(n)) berdasarkan Buishand (1982)
- Parameter deteksi HHMT (Bagian B)
- Parameter deteksi bulan dicurigai kosong (A2)
"""

from pathlib import Path
import numpy as np

# Lokasi path default (diarahkan ke struktur terpadu di root proyek)
BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_RAW_DATA_DIR = BASE_DIR / "dataset_hujan"
DEFAULT_DATA_DIR = BASE_DIR / "hasil" / "gabungan"
DEFAULT_OUTPUT_DIR = BASE_DIR / "hasil"

# Ambang Batas Hidrologi Umum
DEFAULT_ALPHA = 0.05                    # Tingkat signifikansi
AMBANG_EKSTREM_HARIAN = 150.0          # Batas hujan ekstrem fisik (mm/hari)
BATAS_DATA_HILANG_TAHUNAN = 0.20        # Toleransi data hilang per tahun (20%)
MIN_RUN_NILAI_IDENTIK = 3              # Minimal hari berturut-turut nilai sama > 0
MIN_RUN_NILAI_NOL = 60                 # Minimal hari berturut-turut nilai 0
AMBANG_MAD_Z = 3.5                     # Ambang batas Modified Z-score (Iglewicz & Hoaglin)

# Random state untuk reproducibility
RANDOM_STATE = 42

# Format tanggal standar
DATE_FORMAT = "%Y-%m-%d"

# ==============================================================================
# PARAMETER BULAN DICURIGAI KOSONG (A2)
# ==============================================================================
BULAN_BASAH = [11, 12, 1, 2, 3, 4]     # November s/d April (musim hujan Jawa/Citanduy)
BULAN_KERING = [6, 7, 8, 9]            # Juni s/d September (musim kemarau)
MIN_RUN_NOL_BULAN_BASAH = 30           # Run 0 berturut-turut >= 30 hari di bulan basah
AMBANG_PCT_KLIMATOLOGI_MIN = 0.05      # Total bulanan < 5% dari rata-rata klimatologi

# ==============================================================================
# PARAMETER TABEL HHMT BERWARNA (BAGIAN B)
# ==============================================================================
AMBANG_HHMT_FISIK = 150.0              # O1: HHMT > 150 mm
Z_HHMT_MAD = 3.5                       # O2: Modified Z-score MAD > 3.5
AMBANG_TETANGGA_O3_PCT = 0.20          # O3: Tetangga < 20% HHMT saat HHMT >= P99
JENDELA_DUPLIKAT_TAHUN = 2             # Jarak tahun duplikat (<= 2 tahun)
TOLERANSI_HHMT_MM = 0.0                # D1: Selisih HHMT <= 0 mm
MIN_PERSEN_BULAN_IDENTIK = 80.0        # D2: Minimal 80% bulan identik
AMBANG_TIDAK_LENGKAP_PERSEN = 20.0     # Abu-abu: data hilang > 20% atau HHMT = 0
AKTIFKAN_O3 = True                     # Opsi aktifkan kriteria O3
AKTIFKAN_ABU = True                    # Opsi aktifkan penanda abu-abu

# Warna Hex Tabel HHMT
WARNA_HHMT_MERAH = "#F7C6C6"           # Merah muda lembut: Tidak masuk akal / Over (O1, O2, O3)
WARNA_HHMT_KUNING = "#FFF2A8"          # Kuning lembut: Duplikat berdekatan (D1, D2)
WARNA_HHMT_ABU = "#E7E9ED"             # Abu-abu lembut: Tidak dapat diandalkan
WARNA_HHMT_PUTIH = "#FFFFFF"           # Putih: Normal

# ==============================================================================
# TABEL NILAI KRITIS RAPS (Buishand, 1982: Some methods for testing the
# homogeneity of rainfall records, Journal of Hydrology, 58: 11-27)
# Q / sqrt(n) dan R / sqrt(n)
# ==============================================================================
TABEL_KRITIS_RAPS = {
    # n: {alpha_0.10: (Q, R), alpha_0.05: (Q, R), alpha_0.01: (Q, R)}
    10: {0.10: (1.05, 1.21), 0.05: (1.14, 1.28), 0.01: (1.29, 1.38)},
    13: {0.10: (1.10, 1.30), 0.05: (1.19, 1.38), 0.01: (1.35, 1.50)},
    15: {0.10: (1.12, 1.34), 0.05: (1.20, 1.42), 0.01: (1.38, 1.55)},
    20: {0.10: (1.14, 1.43), 0.05: (1.22, 1.48), 0.01: (1.42, 1.62)},
    30: {0.10: (1.17, 1.50), 0.05: (1.24, 1.54), 0.01: (1.46, 1.70)},
    50: {0.10: (1.19, 1.58), 0.05: (1.27, 1.62), 0.01: (1.50, 1.78)},
    100: {0.10: (1.21, 1.64), 0.05: (1.29, 1.70), 0.01: (1.53, 1.86)},
}

def get_kritis_raps(n: int, alpha: float = 0.05) -> tuple[float, float]:
    """
    Menginterpolasi nilai kritis Q/sqrt(n) dan R/sqrt(n) berdasarkan n nyata.
    Sumber: Buishand (1982).
    """
    n_keys = sorted(TABEL_KRITIS_RAPS.keys())
    if n <= n_keys[0]:
        q, r = TABEL_KRITIS_RAPS[n_keys[0]][alpha]
    elif n >= n_keys[-1]:
        q, r = TABEL_KRITIS_RAPS[n_keys[-1]][alpha]
    else:
        # Interpolasi linier antara dua n terdekat
        for i in range(len(n_keys) - 1):
            n1, n2 = n_keys[i], n_keys[i + 1]
            if n1 <= n <= n2:
                q1, r1 = TABEL_KRITIS_RAPS[n1][alpha]
                q2, r2 = TABEL_KRITIS_RAPS[n2][alpha]
                frac = (n - n1) / (n2 - n1)
                q = q1 + frac * (q2 - q1)
                r = r1 + frac * (r2 - r1)
                break
    return round(float(q), 3), round(float(r), 3)
