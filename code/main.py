"""
Program CLI interaktif untuk otomasi pembuatan workbook analisis kekeringan SPI/SSI
dari data debit harian.
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path
from typing import List, Optional

from tqdm import tqdm

# Pastikan folder code/ ada di sys.path saat dijalankan dari mana saja
CODE_DIR = Path(__file__).resolve().parent
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from builder import build_workbook
from reader import find_template_file, list_dataset_files, read_dataset
from validator import (
    check_libreoffice_recalc,
    inspect_spi_sheet,
    validate_spi_metode1_vs_template,
    validate_spi_metode2_vs_scipy,
)

PROJECT_ROOT = CODE_DIR.parent
DATASET_DIR = PROJECT_ROOT / "dataset"
# Satu konstanta lokasi penyimpanan hasil (ubah di sini jika folder dipindah)
DATA_SOS_DIR = PROJECT_ROOT / "data SOS"

ILLEGAL_FILENAME_RE = re.compile(r'[\\/:*?"<>|]')


def _prompt_dataset_file(files: List[Path]) -> Path:
    """Meminta user memilih file dataset dengan angka saja."""
    print("\n=== DAFTAR FILE DATASET ===")
    for idx, f in enumerate(files, start=1):
        size_mb = f.stat().st_size / (1024 * 1024)
        print(f"  [{idx}] {f.name} ({size_mb:.2f} MB)")

    while True:
        raw = input("\nPilih nomor file dataset: ").strip()
        if not raw.isdigit():
            print("Input tidak valid. Masukkan ANGKA saja.")
            continue
        choice = int(raw)
        if 1 <= choice <= len(files):
            return files[choice - 1]
        print(f"Nomor di luar jangkauan (1..{len(files)}). Coba lagi.")


def _prompt_method() -> int:
    """Meminta user memilih metode perhitungan (1 atau 2)."""
    print("\n=== PILIHAN METODE ===")
    print("  [1] Metode 1: sesuai template (Method of Moments pada seluruh data)")
    print("  [2] Metode 2: Metode mentor (Thom/MLE nilai > 0, klasifikasi McKee)")

    while True:
        raw = input("\nPilih nomor metode [1/2]: ").strip()
        if raw in ("1", "2"):
            return int(raw)
        print("Input tidak valid. Masukkan 1 atau 2.")


def _prompt_extra(method: int) -> bool:
    """Menanyakan apakah user ingin menyertakan sheet data pendukung beserta penjelasannya."""
    print("\n=== SHEET DATA PENDUKUNG ===")
    print("  [N] Tidak (Default): hanya membuat 1 sheet 'SPI' berisi hasil akhir (ukuran file kecil ~1-2 MB, proses cepat).")
    if method == 2:
        print("  [y] Ya             : menyertakan sheet tambahan 'Kelas' (klasifikasi McKee), 'Data bulanan' (rumus AVERAGEIFS),")
        print("                       dan 'jawa' (data harian asli) untuk penelusuran (ukuran file jauh lebih besar).")
    else:
        print("  [y] Ya             : menyertakan sheet tambahan 'Data bulanan' (rumus AVERAGEIFS) dan 'jawa' (data harian asli)")
        print("                       untuk penelusuran (ukuran file jauh lebih besar).")
    raw = input("\nSertakan sheet data pendukung? [y/N]: ").strip().lower()
    return raw in ("y", "ya", "yes")


def _prompt_target_path(target_dir: Path) -> Path:
    """Meminta nama file hasil (tanpa ekstensi), memvalidasi karakter & overwrite."""
    target_dir.mkdir(parents=True, exist_ok=True)
    while True:
        raw = input("\nMasukkan nama file hasil (tanpa .xlsx): ").strip()
        if not raw:
            print("Nama file tidak boleh kosong.")
            continue
        if raw.lower().endswith(".xlsx"):
            raw = raw[:-5].strip()
        if not raw or ILLEGAL_FILENAME_RE.search(raw):
            print('Nama file mengandung karakter ilegal (\\ / : * ? " < > |). Coba lagi.')
            continue

        out_path = target_dir / f"{raw}.xlsx"
        if out_path.exists():
            ans = input(f"File '{out_path.name}' sudah ada. Timpa? [y/n]: ").strip().lower()
            if ans not in ("y", "ya", "yes"):
                continue
        return out_path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Otomasi Workbook Analisis Kekeringan SPI/SSI dari Data Debit Harian"
    )
    parser.add_argument(
        "--file",
        type=str,
        default=None,
        help="Path atau nama file dataset di folder dataset/ (opsional).",
    )
    parser.add_argument(
        "--method",
        type=int,
        choices=[1, 2],
        default=None,
        help="Metode perhitungan: 1 (Template) atau 2 (Mentor).",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="Nama file hasil tanpa ekstensi .xlsx (disimpan di folder 'data SOS/').",
    )
    parser.add_argument(
        "--extra",
        action="store_true",
        help="Sertakan sheet pendukung ('Kelas' untuk Metode 2, 'Data bulanan', dan 'jawa').",
    )
    parser.add_argument(
        "--das",
        type=str,
        default=None,
        help="Filter kode DAS dipisahkan koma, mis. L0001,L0002 (opsional, untuk pengujian).",
    )
    parser.add_argument(
        "--include-incomplete",
        action="store_true",
        help="Sertakan bulan tidak lengkap (mis. untuk validasi regresi 310 bulan terhadap template).",
    )
    parser.add_argument(
        "--validate",
        action="store_true",
        help="Jalankan validasi sheet 'SPI' terhadap template / SciPy setelah selesai.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    print("============================================================")
    print("  OTOMASI ANALISIS KEKERINGAN HIDROLOGI (SPI / SSI)")
    print("============================================================")

    try:
        template_path = find_template_file(PROJECT_ROOT)
        print(f"Template terdeteksi: {template_path.relative_to(PROJECT_ROOT)}")
    except FileNotFoundError as exc:
        print(f"[ERROR] {exc}")
        return 1

    # 1. Pilih file dataset
    if args.file:
        cand = Path(args.file)
        if not cand.is_absolute():
            cand_in_ds = DATASET_DIR / args.file
            cand = cand_in_ds if cand_in_ds.exists() else (PROJECT_ROOT / args.file)
        dataset_path = cand
    else:
        files = list_dataset_files(DATASET_DIR)
        if not files:
            print(f"[ERROR] Tidak ada file .xlsx atau .csv di folder '{DATASET_DIR}'.")
            return 1
        dataset_path = _prompt_dataset_file(files)

    # 2. Pilih metode
    method = args.method if args.method is not None else _prompt_method()

    # 3. Nama file hasil (disimpan ke DATA_SOS_DIR)
    if args.output:
        clean_name = args.output[:-5] if args.output.lower().endswith(".xlsx") else args.output
        if ILLEGAL_FILENAME_RE.search(clean_name):
            print("[ERROR] Nama file hasil mengandung karakter ilegal.")
            return 1
        DATA_SOS_DIR.mkdir(parents=True, exist_ok=True)
        target_path = DATA_SOS_DIR / f"{clean_name}.xlsx"
    else:
        target_path = _prompt_target_path(DATA_SOS_DIR)

    # 4. Opsi sheet pendukung
    include_extra = args.extra if args.output is not None else (_prompt_extra(method) or args.extra)

    selected_das: Optional[List[str]] = (
        [s.strip() for s in args.das.split(",") if s.strip()] if args.das else None
    )

    t0 = time.perf_counter()
    print(f"\nMembaca dataset: {dataset_path.name} ...")
    try:
        dataset = read_dataset(dataset_path, selected_das=selected_das)
    except Exception as exc:
        print(f"[ERROR] Gagal membaca dataset: {exc}")
        return 1

    print(f"Data terbaca: {len(dataset.dates)} hari, {len(dataset.das_codes)} DAS.")
    if dataset.missing_days_count > 0:
        print(
            f"[PERINGATAN] Terdeteksi {dataset.missing_days_count} hari hilang pada deret tanggal harian!"
        )
    if dataset.incomplete_months:
        inc_str = ", ".join(
            f"{y}-{m:02d} ({act}/{cal} hari)"
            for y, m, act, cal in dataset.incomplete_months
        )
        if args.include_incomplete:
            print(f"[INFO] Mode --include-incomplete aktif. Bulan tidak lengkap disertakan: {inc_str}")
        else:
            print(f"[INFO] Bulan tidak lengkap dikeluarkan dari perhitungan: {inc_str}")

    print(f"\nMemproses dengan Metode {method} dan menulis ke '{target_path.name}'...")
    pbar = tqdm(total=len(dataset.das_codes), unit="DAS", ncols=80)

    def _on_progress(idx: int, total: int, das_code: str) -> None:
        pbar.set_description(f"DAS {idx}/{total}: {das_code}")
        pbar.update(1)

    try:
        summary = build_workbook(
            dataset=dataset,
            output_path=target_path,
            method=method,
            include_incomplete=args.include_incomplete,
            include_extra=include_extra,
            progress_cb=_on_progress,
        )
    except PermissionError:
        pbar.close()
        print(
            f"\n[ERROR] Tidak dapat menulis ke '{target_path}'. "
            "Pastikan file tidak sedang dibuka di Excel."
        )
        return 1
    except Exception as exc:
        pbar.close()
        print(f"\n[ERROR] Gagal membangun workbook: {exc}")
        return 1
    finally:
        pbar.close()

    elapsed = time.perf_counter() - t0
    size_mb = target_path.stat().st_size / (1024 * 1024)
    try:
        rel_path = target_path.relative_to(PROJECT_ROOT)
    except ValueError:
        rel_path = target_path

    print(f"\nSelesai dalam {elapsed:.2f} detik!")
    print(f"Lokasi : {rel_path} ({size_mb:.2f} MB)")
    print(f"Bulan  : {summary['n_months']} bulan | DAS: {summary['n_das']} kolom")

    # Pengecekan LibreOffice otomatis jika tersedia & --extra aktif
    if include_extra:
        lo_res = check_libreoffice_recalc(target_path)
        print(f"\n[LibreOffice] {lo_res['message']}")
        if lo_res["available"] and lo_res["errors"]:
            print(f"[PERINGATAN] Ditemukan {len(lo_res['errors'])} sel error:")
            for sname, coord, err in lo_res["errors"][:15]:
                print(f"  - {sname}!{coord}: {err}")

    # Validasi opsional
    if args.validate:
        spi_info = inspect_spi_sheet(target_path)
        print(
            f"\n[Inspeksi Sheet SPI]: baris={spi_info['n_rows']}, "
            f"kolom_DAS={spi_info['n_das']}, error_cells={len(spi_info['error_cells'])}"
        )
        first_das = dataset.das_codes[0]
        if method == 1 and first_das in ("jawa_L0001", "L0001"):
            reg = validate_spi_metode1_vs_template(target_path, template_path, das_code=first_das)
            print(
                f"[Validasi Regresi Metode 1 vs Template ({reg['das_code']})]: "
                f"{'LULUS' if reg['passed'] else 'GAGAL'} | "
                f"n={reg['n_compared']}, max_diff={reg['max_diff']:.3e}"
            )
        elif method == 2:
            v2 = validate_spi_metode2_vs_scipy(target_path, dataset_path, das_code=first_das)
            print(
                f"[Validasi Metode 2 vs SciPy ({v2['das_code']})]: "
                f"{'LULUS' if v2['passed'] else 'GAGAL'} | "
                f"bulan={v2['n_months']}, max_diff={v2['max_diff']:.3e}"
            )

    return 0


if __name__ == "__main__":
    sys.exit(main())
