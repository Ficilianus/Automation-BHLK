"""
Modul pembaca data, pemindai multi-sheet (2 lapis + cache disk), dan pencari template
untuk otomasi analisis kekeringan SPI/SSI.
"""

from __future__ import annotations

import calendar
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import openpyxl
import pandas as pd

try:
    from python_calamine import CalamineWorkbook
    HAS_CALAMINE = True
except ImportError:
    HAS_CALAMINE = False

SCAN_CACHE_PATH = Path(__file__).resolve().parent / "_sheet_scan_cache.json"
EXCEL_EPOCH_1900 = datetime(1899, 12, 30)
DDMMYYYY_RE = re.compile(r"^\d{1,2}[-/]\d{1,2}[-/]\d{4}")
COL_A_CELL_RE = re.compile(
    r'<c\b([^>]*?\br="A(\d+)"[^>]*)>(.*?)</c>', re.DOTALL
)
TYPE_ATTR_RE = re.compile(r'\bt="([^"]+)"')
VAL_TAG_RE = re.compile(r"<v>(.*?)</v>", re.DOTALL)
TEXT_TAG_RE = re.compile(r"<t[^>]*>(.*?)</t>", re.DOTALL)


@dataclass
class DailyDataset:
    """Representasi dataset debit harian hasil pembacaan."""

    source_path: Path
    sheet_name: str
    header_rows: List[List[Optional[str]]]  # 5 baris header (A..last_col)
    das_codes: List[str]                    # Kode DAS (baris 5 kolom B dst.)
    dates: List[datetime]                   # Daftar tanggal harian (kolom A baris 6 dst.)
    values: np.ndarray                      # Shape (n_days, n_das), float64
    missing_days_count: int                 # Jumlah hari yang hilang pada rentang tanggal
    incomplete_months: List[Tuple[int, int, int, int]]  # (year, month, actual_days, calendar_days)
    complete_months: List[Tuple[int, int]]  # (year, month) berurutan
    date_warnings: List[str] = field(default_factory=list)


def find_template_file(project_root: Path) -> Path:
    """
    Mencari file template .xlsx secara otomatis di folder 'templete/' lalu 'template/'.
    Tidak melakukan hardcode nama file.
    """
    for folder_name in ("templete", "template"):
        folder = project_root / folder_name
        if folder.exists() and folder.is_dir():
            matches = sorted(folder.rglob("*.xlsx"))
            matches = [m for m in matches if not m.name.startswith("~$")]
            if matches:
                return matches[0]
    raise FileNotFoundError(
        "File template .xlsx tidak ditemukan di folder 'templete/' maupun 'template/'."
    )


def list_dataset_files(dataset_dir: Path) -> List[Path]:
    """Mengembalikan daftar file .xlsx dan .csv di folder dataset/ secara terurut."""
    if not dataset_dir.exists():
        return []
    return [
        p for p in sorted(dataset_dir.iterdir())
        if p.is_file() and p.suffix.lower() in (".xlsx", ".csv") and not p.name.startswith("~$")
    ]


def _parse_single_date(val: object) -> Optional[datetime]:
    """Mengonversi satu nilai sel tanggal (datetime, serial Excel, atau string) ke datetime."""
    if val is None or val == "":
        return None
    if isinstance(val, datetime):
        return val
    if isinstance(val, date):
        return datetime(val.year, val.month, val.day)
    if isinstance(val, (int, float)):
        if np.isnan(val):
            return None
        return EXCEL_EPOCH_1900 + timedelta(days=float(val))
    s = str(val).strip()
    if not s:
        return None
    if DDMMYYYY_RE.match(s):
        return pd.to_datetime(s, dayfirst=True).to_pydatetime()
    return pd.to_datetime(s).to_pydatetime()


def _parse_excel_dates(raw_dates: List[object]) -> Tuple[List[datetime], List[str]]:
    """
    Mengonversi kolom tanggal mentah menjadi list datetime sekaligus memvalidasi
    keterurutan harian (mendeteksi celah atau lompatan tanggal).
    """
    parsed: List[datetime] = []
    warnings: List[str] = []
    n_dayfirst = 0

    for val in raw_dates:
        if isinstance(val, str) and DDMMYYYY_RE.match(val.strip()):
            n_dayfirst += 1
        dt = _parse_single_date(val)
        if dt is None:
            raise ValueError(f"Nilai tanggal tidak valid atau kosong: {val!r}")
        parsed.append(dt)

    # Validasi selisih tanggal berurutan selalu 1 hari
    deviations: List[str] = []
    for i in range(1, len(parsed)):
        diff_days = (parsed[i].date() - parsed[i - 1].date()).days
        if diff_days != 1:
            deviations.append(
                f"{parsed[i - 1].strftime('%Y-%m-%d')} -> {parsed[i].strftime('%Y-%m-%d')} ({diff_days} hari)"
            )
            if len(deviations) >= 5:
                break

    if deviations:
        prefix = (
            f"Terdeteksi selisih tanggal tidak 1 hari pada {len(deviations)}+ titik "
            f"(termasuk string dd-mm-yyyy: {n_dayfirst} sel): "
            if n_dayfirst > 0
            else "Terdeteksi selisih tanggal tidak 1 hari: "
        )
        warnings.append(prefix + "; ".join(deviations))

    return parsed, warnings


def _analyze_dates(
    dates: List[datetime],
) -> Tuple[int, List[Tuple[int, int, int, int]], List[Tuple[int, int]]]:
    """
    Mendeteksi hari hilang dan bulan tidak lengkap.
    Bulan dianggap lengkap jika jumlah hari data unik >= jumlah hari kalender bulan itu.
    """
    unique_dates = sorted({d.date() for d in dates})
    if not unique_dates:
        return 0, [], []

    total_span_days = (unique_dates[-1] - unique_dates[0]).days + 1
    missing_days_count = max(0, total_span_days - len(unique_dates))

    counts_per_ym: dict[Tuple[int, int], int] = {}
    for d in unique_dates:
        ym = (d.year, d.month)
        counts_per_ym[ym] = counts_per_ym.get(ym, 0) + 1

    sorted_yms = sorted(counts_per_ym.keys())
    incomplete_months: List[Tuple[int, int, int, int]] = []
    complete_months: List[Tuple[int, int]] = []

    for yr, mo in sorted_yms:
        cal_days = calendar.monthrange(yr, mo)[1]
        actual_days = counts_per_ym[(yr, mo)]
        if actual_days < cal_days:
            incomplete_months.append((yr, mo, actual_days, cal_days))
        else:
            complete_months.append((yr, mo))

    return missing_days_count, incomplete_months, complete_months


def _file_cache_key(file_path: Path) -> str:
    st = file_path.stat()
    return f"{file_path.resolve()}|{st.st_mtime_ns}|{st.st_size}"


def _load_scan_cache() -> Dict[str, Any]:
    if SCAN_CACHE_PATH.exists():
        try:
            data = json.loads(SCAN_CACHE_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def _save_scan_cache(cache: Dict[str, Any]) -> None:
    try:
        # Batasi ukuran cache agar tetap ramping
        if len(cache) > 50:
            keys = list(cache.keys())[-50:]
            cache = {k: cache[k] for k in keys}
        SCAN_CACHE_PATH.write_text(
            json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception:
        pass


def _estimate_months_between(start_dt: datetime, end_dt: datetime) -> int:
    total = (end_dt.year - start_dt.year) * 12 + (end_dt.month - start_dt.month) + 1
    end_cal = calendar.monthrange(end_dt.year, end_dt.month)[1]
    if end_dt.day < end_cal:
        total -= 1
    if start_dt.day > 1:
        total -= 1
    return max(0, total)


def scan_dataset_sheets_instant(file_path: Path) -> Dict[str, Any]:
    """
    Lapisan (a) pemindaian instan:
    Membaca daftar sheet visible, baris 1-5, A6, dan max_row (<dimension ref>)
    tanpa memuat seluruh isi sel. Jika detail latar belakang sudah ada di cache disk,
    hasil lengkap langsung dikembalikan.
    """
    if not file_path.is_file():
        raise FileNotFoundError(f"File dataset tidak ditemukan: {file_path}")

    cache_key = _file_cache_key(file_path)
    cache = _load_scan_cache()
    cached_entry = cache.get(cache_key)
    if cached_entry and cached_entry.get("details_ready"):
        return cached_entry

    if file_path.suffix.lower() == ".csv":
        ds = _read_csv_dataset(file_path)
        start_str = ds.dates[0].strftime("%Y-%m-%d") if ds.dates else None
        end_str = ds.dates[-1].strftime("%Y-%m-%d") if ds.dates else None
        res = {
            "filename": file_path.name,
            "details_ready": True,
            "sheets": [
                {
                    "name": ds.sheet_name,
                    "valid": True,
                    "reason": "",
                    "n_das": len(ds.das_codes),
                    "n_rows": len(ds.dates),
                    "start_date": start_str,
                    "end_date": end_str,
                    "est_complete_months": len(ds.complete_months),
                }
            ],
        }
        cache[cache_key] = res
        _save_scan_cache(cache)
        return res

    wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
    sheets_out: List[Dict[str, Any]] = []
    try:
        for sname in wb.sheetnames:
            ws = wb[sname]
            if getattr(ws, "sheet_state", "visible") != "visible":
                continue

            rows_head: List[List[Any]] = []
            for row in ws.iter_rows(min_row=1, max_row=6, values_only=True):
                rows_head.append(list(row))

            valid = True
            reason = ""
            n_das = 0
            start_dt: Optional[datetime] = None

            if len(rows_head) < 6:
                valid = False
                reason = "Jumlah baris kurang dari 6 (tidak memiliki header 5 baris + data)."
            else:
                row5 = rows_head[4]
                das_codes = [
                    str(v).strip()
                    for v in row5[1:]
                    if v is not None and str(v).strip() != ""
                ]
                n_das = len(das_codes)
                a6 = rows_head[5][0] if rows_head[5] else None
                try:
                    start_dt = _parse_single_date(a6)
                except Exception:
                    start_dt = None

                if start_dt is None:
                    valid = False
                    reason = "Sel A6 tidak berisi tanggal yang valid."
                elif n_das < 1:
                    valid = False
                    reason = "Baris 5 tidak memiliki kode DAS."

            max_row = ws.max_row or 0
            n_rows = max(0, max_row - 5) if valid else 0
            est_months = max(0, round(n_rows / 30.4375)) if valid and n_rows > 0 else 0

            sheets_out.append(
                {
                    "name": sname,
                    "valid": valid,
                    "reason": reason,
                    "n_das": n_das,
                    "n_rows": n_rows,
                    "start_date": start_dt.strftime("%Y-%m-%d") if start_dt else None,
                    "end_date": None,
                    "est_complete_months": est_months,
                }
            )
    finally:
        wb.close()

    res = {
        "filename": file_path.name,
        "details_ready": False,
        "sheets": sheets_out,
    }
    cache[cache_key] = res
    _save_scan_cache(cache)
    return res


def _get_sheet_zip_targets(zf: zipfile.ZipFile) -> Dict[str, str]:
    """Memetakan nama sheet Excel ke path XML di dalam arsip .xlsx."""
    wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
    rels_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))

    rid_to_target: Dict[str, str] = {}
    for rel in rels_root:
        rid = rel.attrib.get("Id", "")
        target = rel.attrib.get("Target", "").lstrip("/")
        if not target.startswith("xl/"):
            target = f"xl/{target}"
        rid_to_target[rid] = target

    mapping: Dict[str, str] = {}
    for elem in wb_root.iter():
        if elem.tag.endswith("}sheet") or elem.tag == "sheet":
            name = elem.attrib.get("name", "")
            rid = ""
            for k, v in elem.attrib.items():
                if k.endswith("}id") or k == "r:id":
                    rid = v
                    break
            if name and rid in rid_to_target:
                mapping[name] = rid_to_target[rid]
    return mapping


def _load_shared_strings_if_needed(zf: zipfile.ZipFile) -> List[str]:
    if "xl/sharedStrings.xml" not in zf.namelist():
        return []
    root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
    strings: List[str] = []
    for si in root:
        parts = [t.text or "" for t in si.iter() if t.tag.endswith("}t") or t.tag == "t"]
        strings.append("".join(parts))
    return strings


def _extract_last_col_a_value(zf: zipfile.ZipFile, entry_path: str) -> Tuple[Optional[str], Optional[str]]:
    """
    Mendekompresi XML sheet secara berurutan (streaming tanpa parsing seluruh sel)
    dan mengambil nilai mentah sel kolom A terakhir.
    """
    last_attrs = None
    last_inner = None
    tail = ""

    with zf.open(entry_path, "r") as stream:
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                break
            text = tail + chunk.decode("utf-8", errors="ignore")
            matches = list(COL_A_CELL_RE.finditer(text))
            if matches:
                m = matches[-1]
                last_attrs = m.group(1)
                last_inner = m.group(3)
            # Pertahankan ekor 2 KB agar tag <c r="A..."> yang terpotong batas chunk tidak hilang
            tail = text[-2048:]

    if last_attrs is None or last_inner is None:
        return None, None

    t_m = TYPE_ATTR_RE.search(last_attrs)
    cell_type = t_m.group(1) if t_m else ""
    v_m = VAL_TAG_RE.search(last_inner)
    if v_m:
        return cell_type, v_m.group(1)
    t_tag = TEXT_TAG_RE.search(last_inner)
    if t_tag:
        return "inlineStr", t_tag.group(1)
    return cell_type, None


def compute_dataset_sheets_details(file_path: Path) -> Dict[str, Any]:
    """
    Lapisan (b) pemindaian latar belakang:
    Mengisi tanggal akhir dan perkiraan bulan lengkap untuk semua sheet valid
    menggunakan dekompresi XML berurutan lalu menyimpannya ke cache disk JSON.
    """
    instant = scan_dataset_sheets_instant(file_path)
    if instant.get("details_ready") or file_path.suffix.lower() != ".xlsx":
        return instant

    cache_key = _file_cache_key(file_path)
    shared_strings: Optional[List[str]] = None

    with zipfile.ZipFile(file_path, "r") as zf:
        sheet_targets = _get_sheet_zip_targets(zf)
        for sh in instant["sheets"]:
            if not sh.get("valid"):
                continue
            entry = sheet_targets.get(sh["name"])
            if not entry:
                continue
            cell_type, raw_val = _extract_last_col_a_value(zf, entry)
            if raw_val is None:
                continue

            parsed_val: Any = raw_val
            if cell_type == "s":
                if shared_strings is None:
                    shared_strings = _load_shared_strings_if_needed(zf)
                idx = int(raw_val)
                parsed_val = shared_strings[idx] if 0 <= idx < len(shared_strings) else raw_val
            elif cell_type in ("inlineStr", "str"):
                parsed_val = raw_val
            else:
                try:
                    parsed_val = float(raw_val)
                except ValueError:
                    parsed_val = raw_val

            try:
                end_dt = _parse_single_date(parsed_val)
            except Exception:
                end_dt = None

            if end_dt is not None:
                sh["end_date"] = end_dt.strftime("%Y-%m-%d")
                if sh.get("start_date"):
                    start_dt = datetime.strptime(sh["start_date"], "%Y-%m-%d")
                    sh["est_complete_months"] = _estimate_months_between(start_dt, end_dt)

    instant["details_ready"] = True
    cache = _load_scan_cache()
    cache[cache_key] = instant
    _save_scan_cache(cache)
    return instant


def read_dataset(
    file_path: Path,
    selected_das: Optional[List[str]] = None,
    sheet_name: Optional[str] = None,
) -> DailyDataset:
    """
    Membaca dataset harian (.xlsx atau .csv) dengan format 5 baris header (seperti template)
    atau format tabel sederhana (1 baris header).
    """
    if not file_path.exists():
        raise FileNotFoundError(f"File dataset tidak ditemukan: {file_path}")

    suffix = file_path.suffix.lower()
    if suffix == ".xlsx":
        if HAS_CALAMINE:
            try:
                return _read_xlsx_calamine(file_path, selected_das, sheet_name)
            except Exception:
                pass
        return _read_xlsx_openpyxl(file_path, selected_das, sheet_name)
    if suffix == ".csv":
        return _read_csv_dataset(file_path, selected_das)
    raise ValueError(f"Format file tidak didukung: {suffix}. Gunakan .xlsx atau .csv.")


def _extract_sheet_from_rows(
    file_path: Path,
    target_sheet: str,
    raw_top5: List[List[Any]],
    data_rows_iter,
    selected_das: Optional[List[str]],
) -> DailyDataset:
    if len(raw_top5) < 5:
        raise ValueError(f"Sheet '{target_sheet}' memiliki kurang dari 5 baris header.")

    row5 = raw_top5[4]
    valid_col_indices = [
        idx for idx in range(1, len(row5))
        if row5[idx] is not None and str(row5[idx]).strip() != ""
    ]
    if not valid_col_indices:
        raise ValueError(f"Tidak ditemukan kode DAS pada baris 5 sheet '{target_sheet}'.")

    if selected_das:
        wanted = {s.strip() for s in selected_das if s.strip()}
        filtered = []
        for idx in valid_col_indices:
            code = str(row5[idx]).strip()
            short_code = code.split("_")[-1] if "_" in code else code
            if code in wanted or short_code in wanted:
                filtered.append(idx)
        if not filtered:
            raise ValueError(f"Tidak ada kode DAS yang cocok dengan filter: {selected_das}")
        valid_col_indices = filtered

    header_rows: List[List[Optional[str]]] = []
    for r_idx in range(5):
        r = raw_top5[r_idx]
        row_vals: List[Optional[str]] = [str(r[0]) if len(r) > 0 and r[0] is not None else None]
        for c_idx in valid_col_indices:
            val = r[c_idx] if c_idx < len(r) else None
            row_vals.append(str(val) if val is not None else None)
        header_rows.append(row_vals)

    das_codes = [str(raw_top5[4][c_idx]).strip() for c_idx in valid_col_indices]
    raw_dates: List[object] = []
    data_rows: List[List[float]] = []
    max_col_needed = max(valid_col_indices)

    for row in data_rows_iter:
        if not row or row[0] is None or row[0] == "":
            continue
        raw_dates.append(row[0])
        vals = []
        for c_idx in valid_col_indices:
            v = row[c_idx] if c_idx <= max_col_needed and c_idx < len(row) else None
            if v is None or v == "":
                vals.append(np.nan)
            else:
                vals.append(float(v))
        data_rows.append(vals)

    if not raw_dates:
        raise ValueError(f"Tidak ada data harian pada sheet '{target_sheet}'.")

    dates, date_warnings = _parse_excel_dates(raw_dates)
    values = np.array(data_rows, dtype=np.float64)
    missing_days, incomplete_months, complete_months = _analyze_dates(dates)

    return DailyDataset(
        source_path=file_path,
        sheet_name=target_sheet,
        header_rows=header_rows,
        das_codes=das_codes,
        dates=dates,
        values=values,
        missing_days_count=missing_days,
        incomplete_months=incomplete_months,
        complete_months=complete_months,
        date_warnings=date_warnings,
    )


def _read_xlsx_calamine(
    file_path: Path,
    selected_das: Optional[List[str]] = None,
    sheet_name: Optional[str] = None,
) -> DailyDataset:
    """Pembaca cepat .xlsx menggunakan python-calamine."""
    wb = CalamineWorkbook.from_path(str(file_path))
    if sheet_name:
        if sheet_name not in wb.sheet_names:
            raise ValueError(f"Sheet '{sheet_name}' tidak ditemukan di '{file_path.name}'.")
        target_sheet = sheet_name
    else:
        target_sheet = "jawa" if "jawa" in wb.sheet_names else wb.sheet_names[0]

    rows = wb.get_sheet_by_name(target_sheet).to_python(skip_empty_area=False)
    raw_top5 = rows[:5]
    return _extract_sheet_from_rows(file_path, target_sheet, raw_top5, rows[5:], selected_das)


def _read_xlsx_openpyxl(
    file_path: Path,
    selected_das: Optional[List[str]] = None,
    sheet_name: Optional[str] = None,
) -> DailyDataset:
    """Fallback pembaca .xlsx menggunakan openpyxl mode read_only."""
    wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
    try:
        if sheet_name:
            if sheet_name not in wb.sheetnames:
                raise ValueError(f"Sheet '{sheet_name}' tidak ditemukan di '{file_path.name}'.")
            target_sheet = sheet_name
        else:
            target_sheet = "jawa" if "jawa" in wb.sheetnames else wb.sheetnames[0]
        ws = wb[target_sheet]
        rows_iter = ws.iter_rows(values_only=True)
        raw_top5 = []
        for _ in range(5):
            try:
                raw_top5.append(list(next(rows_iter)))
            except StopIteration:
                break
        return _extract_sheet_from_rows(file_path, target_sheet, raw_top5, rows_iter, selected_das)
    finally:
        wb.close()


def _read_csv_dataset(
    file_path: Path,
    selected_das: Optional[List[str]] = None,
) -> DailyDataset:
    """Membaca dataset dari file .csv (mendukung 1 baris header atau 5 baris header)."""
    df_preview = pd.read_csv(file_path, nrows=6, header=None)
    has_5_headers = False
    if len(df_preview) >= 6:
        try:
            _parse_single_date(df_preview.iloc[5, 0])
            has_5_headers = True
        except Exception:
            has_5_headers = False

    if has_5_headers:
        df_raw = pd.read_csv(file_path, header=None, low_memory=False)
        row5 = df_raw.iloc[4].tolist()
        valid_col_indices = [
            idx for idx in range(1, len(row5))
            if pd.notna(row5[idx]) and str(row5[idx]).strip() != ""
        ]
        if selected_das:
            wanted = {s.strip() for s in selected_das if s.strip()}
            valid_col_indices = [
                idx for idx in valid_col_indices
                if str(row5[idx]).strip() in wanted
                or str(row5[idx]).strip().split("_")[-1] in wanted
            ]
        header_rows = []
        for r_idx in range(5):
            r = df_raw.iloc[r_idx]
            row_vals = [str(r.iloc[0]) if pd.notna(r.iloc[0]) else None]
            for c_idx in valid_col_indices:
                row_vals.append(str(r.iloc[c_idx]) if pd.notna(r.iloc[c_idx]) else None)
            header_rows.append(row_vals)
        das_codes = [str(row5[c]).strip() for c in valid_col_indices]
        data_df = df_raw.iloc[5:].dropna(subset=[0])
        dates, date_warnings = _parse_excel_dates(data_df.iloc[:, 0].tolist())
        values = data_df.iloc[:, valid_col_indices].astype(np.float64).to_numpy()
    else:
        df = pd.read_csv(file_path)
        if df.shape[1] < 2:
            raise ValueError("File CSV harus memiliki minimal 1 kolom tanggal dan 1 kolom DAS.")
        all_cols = list(df.columns[1:])
        if selected_das:
            wanted = {s.strip() for s in selected_das if s.strip()}
            all_cols = [
                c for c in all_cols
                if str(c).strip() in wanted or str(c).strip().split("_")[-1] in wanted
            ]
        if not all_cols:
            raise ValueError(f"Tidak ada kolom DAS yang cocok dengan filter: {selected_das}")
        das_codes = [str(c).strip() for c in all_cols]
        header_rows = [
            ["GMT+7"] + ["Q.sim"] * len(das_codes),
            [None] + ["(m3/s)"] * len(das_codes),
            [None] + ["OutletSB"] * len(das_codes),
            [None] + [f"Outlet_{c}" for c in das_codes],
            [None] + das_codes,
        ]
        df = df.dropna(subset=[df.columns[0]])
        dates, date_warnings = _parse_excel_dates(df.iloc[:, 0].tolist())
        values = df[all_cols].astype(np.float64).to_numpy()

    missing_days, incomplete_months, complete_months = _analyze_dates(dates)
    return DailyDataset(
        source_path=file_path,
        sheet_name="jawa",
        header_rows=header_rows,
        das_codes=das_codes,
        dates=dates,
        values=values,
        missing_days_count=missing_days,
        incomplete_months=incomplete_months,
        complete_months=complete_months,
        date_warnings=date_warnings,
    )
