"""
Konfigurasi terpusat untuk aplikasi web Hidro Toolkit Dashboard.
Seluruh path folder dataset, output, dan aset web diatur di satu tempat ini.
"""

from __future__ import annotations

import re
from pathlib import Path

# Root proyek utama: D:\6. Projek automation BHLK
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Folder modul perhitungan (tidak mengubah logika inti)
CODE_SPI_DIR = PROJECT_ROOT / "code"
HUJAN_DIR = PROJECT_ROOT / "hujan"

# Folder dataset input
DATASET_SPI_DIR = PROJECT_ROOT / "dataset"
DATASET_HUJAN_DIR = PROJECT_ROOT / "dataset_hujan"

# Folder hasil output (yang diizinkan untuk akses riwayat/unduh/hapus/buka)
DATA_SOS_DIR = PROJECT_ROOT / "data SOS"
HASIL_HUJAN_DIR = PROJECT_ROOT / "hasil"
HASIL_GABUNGAN_DIR = HASIL_HUJAN_DIR / "gabungan"

# Folder aset frontend statis lokal
WEB_DIR = Path(__file__).resolve().parent / "web"

# File penyimpanan riwayat eksekusi job (untuk tampilan Beranda)
JOBS_HISTORY_FILE = Path(__file__).resolve().parent / "riwayat_jobs.json"

# Pengaturan server lokal (wajib 127.0.0.1, bukan 0.0.0.0)
SERVER_HOST = "127.0.0.1"
SERVER_PORT = 8000

# Regex karakter ilegal nama file di Windows
ILLEGAL_FILENAME_RE = re.compile(r'[\\/:*?"<>|]')
WINDOWS_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def validate_process_name(raw_name: str) -> tuple[str, str]:
    """
    Memvalidasi 'Nama Proses Analisis' sesuai aturan Windows & keamanan lokal.
    Mengembalikan (nama_tampilan_asli, nama_folder_aman_dengan_underscore).
    """
    display = (raw_name or "").strip()
    if not display:
        raise ValueError("Nama Proses Analisis wajib diisi dan tidak boleh kosong.")
    if len(display) > 60:
        raise ValueError("Nama Proses Analisis maksimal 60 karakter.")
    if display.endswith(".") or display.startswith("."):
        raise ValueError("Nama Proses Analisis tidak boleh diawali atau diakhiri titik.")
    if ILLEGAL_FILENAME_RE.search(display) or ".." in display:
        raise ValueError('Nama Proses Analisis mengandung karakter ilegal (\\ / : * ? " < > |) atau "..".')

    folder_name = re.sub(r"\s+", "_", display).strip(".")
    if not folder_name:
        raise ValueError("Nama Proses Analisis tidak valid.")
    if folder_name.upper() in WINDOWS_RESERVED_NAMES:
        raise ValueError(f"Nama '{folder_name}' dicadangkan oleh Windows. Gunakan nama lain.")
    return display, folder_name


def resolve_process_output_dir(folder_name: str, conflict_mode: str = "version") -> Path:
    """
    Menentukan folder tujuan di dalam `hasil/<nama_proses>/`.
    Jika sudah ada: 'version' membuat _2, _3, ...; 'overwrite' menimpa folder tersebut.
    """
    HASIL_HUJAN_DIR.mkdir(parents=True, exist_ok=True)
    candidate = (HASIL_HUJAN_DIR / folder_name).resolve()
    try:
        candidate.relative_to(HASIL_HUJAN_DIR.resolve())
    except ValueError as exc:
        raise PermissionError("Path proses berada di luar folder hasil/.") from exc

    if not candidate.exists() or conflict_mode == "overwrite":
        return candidate

    idx = 2
    while True:
        alt = (HASIL_HUJAN_DIR / f"{folder_name}_{idx}").resolve()
        if not alt.exists():
            return alt
        idx += 1


def ensure_directories() -> None:
    """Memastikan seluruh folder kerja dan output tersedia."""
    for folder in (
        DATASET_SPI_DIR,
        DATASET_HUJAN_DIR,
        DATA_SOS_DIR,
        HASIL_HUJAN_DIR,
        HASIL_GABUNGAN_DIR,
        WEB_DIR,
    ):
        folder.mkdir(parents=True, exist_ok=True)


def validate_safe_filename(name: str) -> str:
    """Memvalidasi nama file output agar bebas karakter ilegal dan path traversal."""
    cleaned = (name or "").strip()
    if cleaned.lower().endswith(".xlsx"):
        cleaned = cleaned[:-5].strip()
    if not cleaned:
        raise ValueError("Nama file hasil tidak boleh kosong.")
    if ILLEGAL_FILENAME_RE.search(cleaned) or ".." in cleaned:
        raise ValueError(
            'Nama file mengandung karakter ilegal (\\ / : * ? " < > |) atau "..".'
        )
    return cleaned


def resolve_safe_output_path(scope: str, rel_path: str) -> Path:
    """
    Mengubah path relatif menjadi Path absolut di dalam folder output yang diizinkan.
    Mencegah path traversal (../, symlink keluar, atau akses di luar data SOS / hasil).
    """
    allowed_roots = {
        "spi": DATA_SOS_DIR.resolve(),
        "hujan": HASIL_HUJAN_DIR.resolve(),
    }
    if scope not in allowed_roots:
        raise ValueError("Scope folder output tidak dikenal.")

    base_dir = allowed_roots[scope]
    base_dir.mkdir(parents=True, exist_ok=True)

    candidate = (base_dir / rel_path).resolve()
    try:
        candidate.relative_to(base_dir)
    except ValueError as exc:
        raise PermissionError("Akses ditolak: path berada di luar folder output yang diizinkan.") from exc

    return candidate
