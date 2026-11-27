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
