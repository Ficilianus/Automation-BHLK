"""
Modul ekstraksi koordinat pos hujan, perhitungan jarak geografis (Haversine),
dan visualisasi peta sebaran serta matriks jarak secara offline.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import openpyxl
import pandas as pd

# Radius rata-rata bumi (IUGG) dalam km
EARTH_RADIUS_KM = 6371.0088

HEMI_LAT_NEG = {"LS", "S"}
HEMI_LAT_POS = {"LU", "N"}
HEMI_LON_POS = {"BT", "E"}
HEMI_LON_NEG = {"BB", "W"}
ALL_HEMIS = HEMI_LAT_NEG | HEMI_LAT_POS | HEMI_LON_POS | HEMI_LON_NEG

# Pola angka desimal (termasuk koma desimal seperti 35,97)
NUM_TOKEN_RE = re.compile(r"^[+-]?\d+(?:[.,]\d+)?$")


def normalisasi_nama_pos(nama: str) -> str:
    """Menormalisasi nama pos (huruf kecil, tanpa awalan 'post', tanpa label '(DAS)', tanpa spasi ganda)."""
    s = (nama or "").strip()
    s = re.sub(r"\s*\([^()]+\)\s*$", "", s).strip().lower()
    s = re.sub(r"^post[\s_]+", "", s)
    s = re.sub(r"_curah_hujan$", "", s)
    s = re.sub(r"[\s_]+", " ", s).strip()
    return s


def _to_float_token(tok: str) -> Optional[float]:
    s = tok.strip().replace(",", ".")
    if not re.match(r"^[+-]?\d+(?:\.\d+)?$", s):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _dms_to_decimal(deg: float, minutes: float = 0.0, seconds: float = 0.0, hemi: Optional[str] = None) -> float:
    val = abs(deg) + abs(minutes) / 60.0 + abs(seconds) / 3600.0
    if deg < 0:
        val = -val
    if hemi:
        h = hemi.upper()
        if h in HEMI_LAT_NEG or h in HEMI_LON_NEG:
            val = -abs(val)
        elif h in HEMI_LAT_POS or h in HEMI_LON_POS:
            val = abs(val)
    return val


def parse_koordinat_teks(raw_text: str) -> Dict[str, Any]:
    """
    Mem-parsing teks atau rangkaian token koordinat menjadi (lat, lon) desimal.
    Mendukung format desimal, DMS (LS/BT/S/E/N/W), koma desimal, dan pemisah '-' / ',' / ';' / '/'.
    """
    teks = (raw_text or "").strip()
    if not teks or teks in ("-", "tidak terbaca"):
        return {"lat": None, "lon": None, "status": "tidak_terbaca", "warning": "Teks koordinat kosong."}

    # Deteksi format UTM / asing (mis. 49M 123456 9123456 atau huruf zona UTM)
    if re.search(r"\b\d{1,2}[A-Z]\s+\d{5,7}\s+\d{6,8}\b", teks.upper()):
        return {"lat": None, "lon": None, "status": "tidak_terbaca", "warning": "Format UTM/asing tidak didukung otomatis."}

    # Tokenisasi sambil menjaga angka desimal berkoma (35,97 -> 35.97) dan simbol derajat/menit/detik
    cleaned = teks.replace("°", " ").replace("º", " ").replace("'", " ").replace("’", " ").replace('"', " ").replace("”", " ")
    # Ganti pemisah koma yang diikuti spasi (atau antara dua koordinat) dengan spasi, tapi pertahankan koma desimal (digit,digit)
    cleaned = re.sub(r"(?<=\d),(?=\d{1,4}(?:\s|$|[A-Za-z]))", ".", cleaned)
    cleaned = re.sub(r"[,;/]+", " ", cleaned)
    raw_tokens = [t.strip() for t in cleaned.split() if t.strip() and t.strip() != "-"]

    # Pisahkan angka yang menempel dengan huruf hemisfer (mis. 7.3456S atau 108.2345E)
    tokens: List[str] = []
    for t in raw_tokens:
        m = re.match(r"^([+-]?\d+(?:\.\d+)?)(LS|LU|BT|BB|S|N|E|W)$", t, re.IGNORECASE)
        if m:
            tokens.append(m.group(1))
            tokens.append(m.group(2).upper())
        else:
            tokens.append(t)

    # Kelompokkan angka hingga bertemu hemisfer atau dibagi dua jika tanpa hemisfer
    groups: List[Tuple[List[float], Optional[str]]] = []
    cur_nums: List[float] = []
    for tok in tokens:
        up = tok.upper()
        if up in ALL_HEMIS:
            if cur_nums:
                groups.append((cur_nums, up))
                cur_nums = []
            continue
        num = _to_float_token(tok)
        if num is not None:
            cur_nums.append(num)
        else:
            # Teks asing selain hemisfer -> tidak terbaca jika belum lengkap
            break

    if cur_nums:
        groups.append((cur_nums, None))

    lat: Optional[float] = None
    lon: Optional[float] = None

    if len(groups) == 2:
        g1_nums, g1_h = groups[0]
        g2_nums, g2_h = groups[1]

        def _eval_group(nums: List[float], h: Optional[str]) -> Optional[float]:
            if len(nums) == 1:
                return _dms_to_decimal(nums[0], 0.0, 0.0, h)
            if len(nums) == 2:
                return _dms_to_decimal(nums[0], nums[1], 0.0, h)
            if len(nums) == 3:
                return _dms_to_decimal(nums[0], nums[1], nums[2], h)
            return None

        v1 = _eval_group(g1_nums, g1_h)
        v2 = _eval_group(g2_nums, g2_h)
        if v1 is None or v2 is None:
            return {"lat": None, "lon": None, "status": "tidak_terbaca", "warning": "Komponen angka koordinat tidak lengkap."}

        # Tentukan mana lat dan mana lon berdasarkan hemisfer
        if g1_h in (HEMI_LAT_NEG | HEMI_LAT_POS) or g2_h in (HEMI_LON_POS | HEMI_LON_NEG):
            lat, lon = v1, v2
        elif g1_h in (HEMI_LON_POS | HEMI_LON_NEG) or g2_h in (HEMI_LAT_NEG | HEMI_LAT_POS):
            lon, lat = v1, v2
        else:
            # Tanpa hemisfer: cek rentang Indonesia (-11..6, 95..141)
            if -11.0 <= v1 <= 6.0 and 95.0 <= v2 <= 141.0:
                lat, lon = v1, v2
            elif -11.0 <= v2 <= 6.0 and 95.0 <= v1 <= 141.0:
                lon, lat = v1, v2
            else:
                lat, lon = v1, v2

    elif len(groups) == 1 and len(groups[0][0]) == 2 and groups[0][1] is None:
        # Dua angka desimal tanpa hemisfer: "-7.3456 108.2345"
        v1, v2 = groups[0][0]
        if -11.0 <= v1 <= 6.0 and 95.0 <= v2 <= 141.0:
            lat, lon = v1, v2
        elif -11.0 <= v2 <= 6.0 and 95.0 <= v1 <= 141.0:
            lon, lat = v1, v2
        else:
            lat, lon = v1, v2
    else:
        return {"lat": None, "lon": None, "status": "tidak_terbaca", "warning": "Format koordinat tidak lengkap atau tidak dikenali."}

    # Validasi batas bumi
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return {"lat": None, "lon": None, "status": "tidak_terbaca", "warning": f"Nilai di luar rentang bumi ({lat}, {lon})."}

    warn = ""
    if not (-11.0 <= lat <= 6.0 and 95.0 <= lon <= 141.0):
        if -11.0 <= lon <= 6.0 and 95.0 <= lat <= 141.0:
            warn = "Kemungkinan lintang dan bujur tertukar."
        else:
            warn = "Koordinat berada di luar wilayah Indonesia."

    return {
        "lat": round(float(lat), 6),
        "lon": round(float(lon), 6),
        "status": "valid_dengan_peringatan" if warn else "valid",
        "warning": warn,
    }


def _get_merged_top_left_value(ws, row: int, col: int):
    """Membaca nilai sel dari kiri-atas range merge bila sel termasuk dalam merged cells."""
    for rng in ws.merged_cells.ranges:
        if rng.min_row <= row <= rng.max_row and rng.min_col <= col <= rng.max_col:
            return ws.cell(rng.min_row, rng.min_col).value
    return ws.cell(row, col).value


def ekstrak_koordinat_dari_file(file_path: Path) -> Dict[str, Any]:
    """
    Mengekstrak teks koordinat dari file Excel pos hujan (sheet KetStat atau sheet pertama).
    Mendukung sel gabungan (merged C6:F6) maupun sel terpisah per komponen (C7:K7).
    """
    if not file_path.is_file() or file_path.suffix.lower() not in (".xlsx", ".xlsm"):
        return {"teks_asli": "", "lat": None, "lon": None, "status": "tidak_terbaca", "warning": "Bukan file Excel."}

    wb = openpyxl.load_workbook(file_path, data_only=True)
    try:
        ws = wb["KetStat"] if "KetStat" in wb.sheetnames else wb[wb.sheetnames[0]]
        target_row = None
        # Cari label "Koordinat" di kolom A baris 1-15 (case-insensitive)
        for r in range(1, min(16, ws.max_row + 1)):
            val_a = ws.cell(r, 1).value
            if val_a is not None and "koordinat" in str(val_a).strip().lower():
                target_row = r
                break

        if target_row is None:
            return {"teks_asli": "", "lat": None, "lon": None, "status": "tidak_terbaca", "warning": "Label 'Koordinat' tidak ditemukan pada baris 1-15."}

        # Kumpulkan token dari kolom B..P pada baris target_row
        tokens: List[str] = []
        seen_coords: set[Tuple[int, int]] = set()
        for c in range(2, min(17, ws.max_column + 1)):
            # Cek range merge agar tidak membaca sel merge yang sama berulang kali
            top_r, top_c = target_row, c
            for rng in ws.merged_cells.ranges:
                if rng.min_row <= target_row <= rng.max_row and rng.min_col <= c <= rng.max_col:
                    top_r, top_c = rng.min_row, rng.min_col
                    break
            if (top_r, top_c) in seen_coords:
                continue
            seen_coords.add((top_r, top_c))

            v = ws.cell(top_r, top_c).value
            if v is None:
                continue
            s = str(v).strip()
            if not s or s == ":":
                continue
            if s == "-":
                # '-' di antara lintang dan bujur adalah pemisah -> abaikan
                continue

            # Berhenti pada sel teks pertama selain hemisfer atau angka koordinat
            up = s.upper()
            is_hemi = up in ALL_HEMIS
            is_num = _to_float_token(s) is not None
            is_coord_str = bool(re.search(r"\d", s)) and not re.search(r"[A-Za-z]{4,}", s)
            if not (is_hemi or is_num or is_coord_str):
                break
            tokens.append(s)

        teks_asli = " ".join(tokens)
        parsed = parse_koordinat_teks(teks_asli)
        parsed["teks_asli"] = teks_asli
        return parsed
    finally:
        wb.close()


def simpan_sidecar_koordinat(gabungan_file: Path, raw_file: Path) -> Path:
    """Menyimpan koordinat hasil ekstraksi ke <NamaPos>_koordinat.json di folder data gabungan."""
    info = ekstrak_koordinat_dari_file(raw_file)
    info["source_file"] = raw_file.name
    stem = gabungan_file.stem.replace("_curah_hujan", "")
    sidecar = gabungan_file.parent / f"{stem}_koordinat.json"
    sidecar.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    return sidecar


def muat_koordinat_pos_list(
    daftar_pos: List[str],
    gabungan_dir: Path,
    raw_dir: Path,
    manual_overrides: Optional[Dict[str, Dict[str, Any]]] = None,
    das_name: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Mengumpulkan koordinat untuk daftar pos:
    1) Koreksi manual (jika diberikan user)
    2) Sidecar <NamaPos>_koordinat.json di folder gabungan (termasuk subfolder DAS)
    3) Pencocokan nama ternormalisasi ke file mentah di dataset_hujan/<DAS>/ (jika unik)
    """
    manual_overrides = manual_overrides or {}

    # Indeks sidecar di gabungan_dir (prioritas subfolder DAS bila ada, lalu rekursif)
    sidecar_map: Dict[str, Path] = {}
    if gabungan_dir.exists():
        for f in sorted(gabungan_dir.rglob("*_koordinat.json")):
            norm = normalisasi_nama_pos(f.stem.replace("_koordinat", ""))
            # Jika das_name cocok dengan folder induk, prioritaskan
            if das_name and f.parent.name.lower() == das_name.lower():
                sidecar_map[norm] = f
            elif norm not in sidecar_map:
                sidecar_map[norm] = f

    # Indeks file mentah di raw_dir (termasuk subfolder DAS)
    raw_map: Dict[str, List[Path]] = {}
    if raw_dir.exists():
        for f in sorted(raw_dir.rglob("*.xlsx")):
            if f.name.startswith("~$"):
                continue
            if das_name and das_name not in ("__all__", "(tanpa DAS)"):
                if f.parent.name.lower() != das_name.lower():
                    continue
            norm = normalisasi_nama_pos(f.stem)
            raw_map.setdefault(norm, []).append(f)

    hasil: List[Dict[str, Any]] = []
    for pos in daftar_pos:
        norm_p = normalisasi_nama_pos(pos)

        # 1. Override manual
        ov = manual_overrides.get(pos) or manual_overrides.get(norm_p)
        if ov and ov.get("lat") is not None and ov.get("lon") is not None:
            lat_f, lon_f = float(ov["lat"]), float(ov["lon"])
            warn = "" if (-11.0 <= lat_f <= 6.0 and 95.0 <= lon_f <= 141.0) else "Koordinat berada di luar wilayah Indonesia."
            hasil.append(
                {
                    "pos": pos,
                    "teks_asli": ov.get("teks_asli") or f"{lat_f}, {lon_f} (manual)",
                    "lat": round(lat_f, 6),
                    "lon": round(lon_f, 6),
                    "status": "valid",
                    "warning": warn,
                    "sumber": "koreksi_manual",
                }
            )
            continue

        # 2. Sidecar JSON
        if norm_p in sidecar_map:
            try:
                data = json.loads(sidecar_map[norm_p].read_text(encoding="utf-8"))
                data["pos"] = pos
                data["sumber"] = sidecar_map[norm_p].name
                hasil.append(data)
                continue
            except Exception:
                pass

        # 3. File mentah di raw_dir
        matches = raw_map.get(norm_p, [])
        if len(matches) == 1:
            data = ekstrak_koordinat_dari_file(matches[0])
            data["pos"] = pos
            data["sumber"] = matches[0].name
            hasil.append(data)
        elif len(matches) > 1:
            hasil.append(
                {
                    "pos": pos,
                    "teks_asli": "",
                    "lat": None,
                    "lon": None,
                    "status": "tidak_terbaca",
                    "warning": f"Ambigu: ditemukan {len(matches)} file cocok ({', '.join(m.name for m in matches)}).",
                    "sumber": "ambigu",
                }
            )
        else:
            hasil.append(
                {
                    "pos": pos,
                    "teks_asli": "",
                    "lat": None,
                    "lon": None,
                    "status": "tidak_terbaca",
                    "warning": f"Koordinat pos {pos} tidak ditemukan/tidak terbaca.",
                    "sumber": "tidak_ada",
                }
            )

    return hasil


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Menghitung jarak permukaan bumi (km) menggunakan rumus Haversine (R = 6371.0088 km)."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlmb / 2.0) ** 2
    return EARTH_RADIUS_KM * (2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a)))


def hitung_matriks_jarak(
    coords_list: List[Dict[str, Any]],
    pos_utama: str,
) -> Dict[str, Any]:
    """Menghitung matriks jarak (km, 2 desimal), daftar pasangan terurut, dan ringkasan ke Pos Utama."""
    valid_coords = [c for c in coords_list if c.get("lat") is not None and c.get("lon") is not None]
    names = [c["pos"] for c in valid_coords]
    n = len(valid_coords)

    mat = np.zeros((n, n), dtype=float)
    pairs: List[Dict[str, Any]] = []
    for i in range(n):
        for j in range(i + 1, n):
            d_km = round(
                haversine_km(
                    valid_coords[i]["lat"], valid_coords[i]["lon"],
                    valid_coords[j]["lat"], valid_coords[j]["lon"],
                ),
                2,
            )
            mat[i, j] = d_km
            mat[j, i] = d_km
            pairs.append({"pos_1": names[i], "pos_2": names[j], "jarak_km": d_km})

    pairs.sort(key=lambda x: x["jarak_km"])
    df_matriks = pd.DataFrame(mat, index=names, columns=names)

    jarak_utama: Dict[str, Optional[float]] = {}
    if pos_utama in names:
        idx_u = names.index(pos_utama)
        for j, p_name in enumerate(names):
            if p_name != pos_utama:
                jarak_utama[p_name] = float(mat[idx_u, j])

    terdekat = min(jarak_utama.items(), key=lambda x: x[1]) if jarak_utama else None
    terjauh = max(jarak_utama.items(), key=lambda x: x[1]) if jarak_utama else None

    return {
        "valid_coords": valid_coords,
        "df_matriks": df_matriks,
        "pairs": pairs,
        "jarak_ke_utama": jarak_utama,
        "terdekat": terdekat,
        "terjauh": terjauh,
        "metode": f"Haversine (R = {EARTH_RADIUS_KM} km)",
    }


def plot_peta_posisi_pos(
    coords_list: List[Dict[str, Any]],
    pos_utama: str,
    jarak_ke_utama: Dict[str, Optional[float]],
    out_dir: Path,
    pairs: Optional[List[Dict[str, Any]]] = None,
) -> Optional[Path]:
    """
    Menggambar diagram jaringan & peta koordinat pos hujan offline untuk SEMUA pasangan C(n,2)
    dengan aspek cos(lat), skala batang, panah utara, dan penempatan label jarak anti-tumpuk.
    """
    valid = [c for c in coords_list if c.get("lat") is not None and c.get("lon") is not None]
    if len(valid) < 2:
        return None

    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "peta_posisi_pos.png"

    lats = [c["lat"] for c in valid]
    lons = [c["lon"] for c in valid]
    mean_lat = float(np.mean(lats))
    aspect = 1.0 / max(math.cos(math.radians(mean_lat)), 0.1)

    lon_span = max(max(lons) - min(lons), 0.05)
    lat_span = max(max(lats) - min(lats), 0.05)

    fig, ax = plt.subplots(figsize=(9.2, 6.6), dpi=160)
    ax.set_facecolor("#FAF8FF")
    ax.grid(True, linestyle="--", alpha=0.45, color="#94A3B8")

    # Kumpulkan jarak semua pasangan C(n,2)
    pair_dist: Dict[Tuple[str, str], float] = {}
    for p in (pairs or []):
        pair_dist[(p["pos_1"], p["pos_2"])] = float(p["jarak_km"])
        pair_dist[(p["pos_2"], p["pos_1"])] = float(p["jarak_km"])

    placed_labels: List[Tuple[float, float]] = [(c["lon"], c["lat"]) for c in valid]
    thresh_x = lon_span * 0.095
    thresh_y = lat_span * 0.065

    # Gambar garis untuk SEMUA pasangan C(n,2)
    n_v = len(valid)
    for i in range(n_v):
        for j in range(i + 1, n_v):
            c1, c2 = valid[i], valid[j]
            touches_main = (c1["pos"] == pos_utama) or (c2["pos"] == pos_utama)
            d_km = pair_dist.get((c1["pos"], c2["pos"]))
            if d_km is None:
                d_km = round(haversine_km(c1["lat"], c1["lon"], c2["lat"], c2["lon"]), 2)

            ax.plot(
                [c1["lon"], c2["lon"]],
                [c1["lat"], c2["lat"]],
                linestyle="-" if touches_main else "--",
                linewidth=1.35 if touches_main else 0.9,
                color="#1E3A8A" if touches_main else "#64748B",
                alpha=0.80 if touches_main else 0.55,
                zorder=2 if touches_main else 1,
            )

            # Cari posisi label sepanjang segmen + offset tegak lurus yang tidak bertumpuk
            dx = c2["lon"] - c1["lon"]
            dy = c2["lat"] - c1["lat"]
            seg_len = math.hypot(dx, dy) or 1.0
            nx_p, ny_p = -dy / seg_len, dx / seg_len

            best_pos = ((c1["lon"] + c2["lon"]) / 2.0, (c1["lat"] + c2["lat"]) / 2.0)
            best_score = -1.0
            for frac in (0.50, 0.38, 0.62, 0.30, 0.70):
                for perp in (0.0, 0.035, -0.035, 0.07, -0.07):
                    cand_x = c1["lon"] + frac * dx + perp * lon_span * nx_p
                    cand_y = c1["lat"] + frac * dy + perp * lat_span * ny_p
                    min_d = min(
                        math.hypot((cand_x - px) / max(thresh_x, 1e-6), (cand_y - py) / max(thresh_y, 1e-6))
                        for px, py in placed_labels
                    )
                    if min_d > best_score:
                        best_score = min_d
                        best_pos = (cand_x, cand_y)
                    if min_d >= 1.15:
                        break
                if best_score >= 1.15:
                    break

            placed_labels.append(best_pos)
            ax.text(
                best_pos[0], best_pos[1], f"{d_km:.2f}",
                fontsize=7.2 if n_v > 5 else 7.8,
                color="#00236F" if touches_main else "#334155",
                bbox=dict(
                    boxstyle="round,pad=0.14",
                    fc="#FFE083" if touches_main else "#E2E8F0",
                    ec="#CBD5E1" if not touches_main else "none",
                    alpha=0.90,
                ),
                ha="center", va="center", zorder=3,
            )

    for c in valid:
        is_u = c["pos"] == pos_utama
        ax.scatter(
            c["lon"], c["lat"],
            s=190 if is_u else 105,
            marker="*" if is_u else "o",
            color="#FACC15" if is_u else "#1E3A8A",
            edgecolors="#00236F" if is_u else "#FFFFFF",
            linewidths=1.2,
            zorder=5,
            label="Pos Utama" if is_u else None,
        )
        ax.annotate(
            f"{c['pos']}\n({c['lat']:.4f}, {c['lon']:.4f})",
            (c["lon"], c["lat"]),
            textcoords="offset points", xytext=(0, 10),
            ha="center", fontsize=8, fontweight="bold" if is_u else "normal",
            color="#00236F",
            bbox=dict(boxstyle="round,pad=0.12", fc="#FFFFFF", ec="none", alpha=0.75),
            zorder=6,
        )

    # Margin ruang agar label tidak terpotong
    ax.set_xlim(min(lons) - lon_span * 0.25, max(lons) + lon_span * 0.25)
    ax.set_ylim(min(lats) - lat_span * 0.25, max(lats) + lat_span * 0.25)
    ax.set_aspect(aspect)

    # Panah utara (pojok kanan atas)
    ax.annotate(
        "U", xy=(0.95, 0.94), xytext=(0.95, 0.83),
        xycoords="axes fraction", textcoords="axes fraction",
        ha="center", va="center", fontsize=11, fontweight="bold", color="#1E3A8A",
        arrowprops=dict(arrowstyle="-|>", color="#1E3A8A", lw=2.0),
    )

    # Skala batang sederhana (dalam km di pojok kiri bawah)
    km_per_deg_lon = 111.32 * math.cos(math.radians(mean_lat))
    bar_km = 5.0 if lon_span * km_per_deg_lon < 25 else 10.0
    bar_deg = bar_km / max(km_per_deg_lon, 1.0)
    x0, y0 = min(lons) - lon_span * 0.15, min(lats) - lat_span * 0.18
    ax.plot([x0, x0 + bar_deg], [y0, y0], color="#00236F", lw=3)
    ax.text(x0 + bar_deg / 2.0, y0 + lat_span * 0.03, f"{bar_km:.0f} km", ha="center", fontsize=8, color="#00236F", fontweight="bold")

    n_pairs = n_v * (n_v - 1) // 2
    ax.set_title(f"Diagram Jaringan & Jarak Antar Semua Pos ({n_v} Pos, {n_pairs} Pasangan, km)", fontsize=11.5, fontweight="bold", color="#1E3A8A")
    ax.set_xlabel("Bujur (Longitude, °BT)", fontsize=9)
    ax.set_ylabel("Lintang (Latitude, °LS)", fontsize=9)
    fig.tight_layout()
    fig.savefig(out_path, dpi=160)
    plt.close(fig)
    return out_path


def plot_matriks_jarak(df_matriks: pd.DataFrame, out_dir: Path) -> Optional[Path]:
    """Menggambar heatmap matriks jarak antar pos dengan palet kuning-biru."""
    if df_matriks.empty or len(df_matriks) < 2:
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "matriks_jarak.png"

    fig, ax = plt.subplots(figsize=(7.2, 5.5), dpi=160)
    data = df_matriks.to_numpy(dtype=float)
    im = ax.imshow(data, cmap="YlGnBu")
    cbar = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    cbar.set_label("Jarak (km)", fontsize=9)

    labels = list(df_matriks.columns)
    ax.set_xticks(range(len(labels)))
    ax.set_yticks(range(len(labels)))
    ax.set_xticklabels(labels, rotation=25, ha="right", fontsize=8.5)
    ax.set_yticklabels(labels, fontsize=8.5)

    vmax = float(np.max(data)) if np.max(data) > 0 else 1.0
    for i in range(len(labels)):
        for j in range(len(labels)):
            val = data[i, j]
            txt_color = "#FFFFFF" if val > vmax * 0.55 else "#131B2E"
            ax.text(j, i, f"{val:.2f}", ha="center", va="center", color=txt_color, fontsize=8.5, fontweight="bold")

    ax.set_title("Matriks Jarak Antar Pos Hujan (km)", fontsize=12, fontweight="bold", color="#1E3A8A")
    fig.tight_layout()
    fig.savefig(out_path, dpi=160)
    plt.close(fig)
    return out_path


def plot_jarak_vs_korelasi(
    df_spearman: pd.DataFrame,
    jarak_ke_utama: Dict[str, Optional[float]],
    pos_utama: str,
    out_dir: Path,
    df_harian: Optional[pd.DataFrame] = None,
    pairs: Optional[List[Dict[str, Any]]] = None,
) -> Optional[Path]:
    """Grafik scatter jarak vs korelasi Spearman bulanan untuk semua pasangan pos (indikatif)."""
    pts: List[Tuple[str, float, float, bool]] = []

    if df_harian is not None and not df_harian.empty and pairs:
        from scipy import stats as _scipy_stats
        df_m = df_harian.resample("ME").sum(min_count=20)
        for p in pairs:
            p1, p2, d_km = p["pos_1"], p["pos_2"], float(p["jarak_km"])
            if p1 in df_m.columns and p2 in df_m.columns:
                sub = df_m[[p1, p2]].dropna()
                if len(sub) >= 5:
                    rho, _ = _scipy_stats.spearmanr(sub[p1], sub[p2])
                    if pd.notna(rho):
                        is_main = (p1 == pos_utama or p2 == pos_utama)
                        pts.append((f"{p1}–{p2}", d_km, float(rho), is_main))
    elif not df_spearman.empty and "Pasangan Pos" in df_spearman.columns:
        sub = df_spearman
        if "Varian Data" in sub.columns:
            bulanan = sub[sub["Varian Data"] == "Bulanan Mentah"]
            if not bulanan.empty:
                sub = bulanan

        for _, row in sub.iterrows():
            pair_txt = str(row["Pasangan Pos"])
            pb = pair_txt.split(" vs ")[-1].strip() if " vs " in pair_txt else pair_txt
            d_km = jarak_ke_utama.get(pb)
            r_val = row.get("Koefisien Rho")
            if d_km is not None and r_val is not None and not pd.isna(r_val):
                pts.append((pb, float(d_km), float(r_val), True))

    if len(pts) < 3:
        return None

    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "jarak_vs_korelasi.png"

    fig, ax = plt.subplots(figsize=(7.4, 4.7), dpi=160)
    main_pts = [p for p in pts if p[3]]
    other_pts = [p for p in pts if not p[3]]
    if other_pts:
        ax.scatter([p[1] for p in other_pts], [p[2] for p in other_pts], s=70, color="#64748B", alpha=0.78, label="Antar Pos Pembanding", zorder=2)
    if main_pts:
        ax.scatter([p[1] for p in main_pts], [p[2] for p in main_pts], s=95, color="#1E3A8A", edgecolors="#FACC15", linewidths=1.5, label=f"Dengan {pos_utama}", zorder=3)

    xs = [p[1] for p in pts]
    ys = [p[2] for p in pts]
    x_span = max(max(xs) - min(xs), 1.0)
    y_span = max(max(ys) - min(ys), 0.05)
    ax.set_xlim(min(xs) - 0.14 * x_span, max(xs) + 0.22 * x_span)
    ax.set_ylim(min(ys) - 0.14 * y_span, max(ys) + 0.14 * y_span)

    ax.grid(True, linestyle="--", alpha=0.4)
    ax.set_xlabel("Jarak Antar Pos (km)", fontsize=9)
    ax.set_ylabel("Korelasi Spearman Bulanan (Rho)", fontsize=9)
    ax.set_title("Hubungan Jarak vs Korelasi Semua Pasangan (Indikatif)", fontsize=11, fontweight="bold", color="#1E3A8A")
    if other_pts:
        ax.legend(loc="best", fontsize=8)
    fig.tight_layout()
    fig.canvas.draw()

    # Penempatan label 2D anti-tumpuk dengan angka korelasi (rho) di setiap titik
    bbox_ax = ax.get_window_extent()
    pt_per_px = 72.0 / fig.dpi
    ax_l = bbox_ax.x0 * pt_per_px
    ax_r = bbox_ax.x1 * pt_per_px
    ax_b = bbox_ax.y0 * pt_per_px
    ax_t = bbox_ax.y1 * pt_per_px

    def _to_pt(xd: float, yd: float) -> Tuple[float, float]:
        px, py = ax.transData.transform((xd, yd))
        return float(px * pt_per_px), float(py * pt_per_px)

    occupied: List[Tuple[float, float, float, float]] = []
    for _, x_v, y_v, is_m in pts:
        px, py = _to_pt(x_v, y_v)
        r_d = 6.5 if is_m else 5.5
        occupied.append((px - r_d, py - r_d, px + r_d, py + r_d))

    candidates = [
        (0, 11), (0, -12),
        (22, 9), (-22, 9), (22, -10), (-22, -10),
        (36, 0), (-36, 0),
        (0, 22), (0, -23),
        (28, 19), (-28, 19), (28, -20), (-28, -20),
        (46, 11), (-46, 11), (46, -12), (-46, -12),
        (0, 34), (0, -35),
        (42, 28), (-42, 28), (42, -29), (-42, -29),
    ]

    def _ov_area(b1: Tuple[float, float, float, float], b2: Tuple[float, float, float, float]) -> float:
        return max(0.0, min(b1[2], b2[2]) - max(b1[0], b2[0])) * max(0.0, min(b1[3], b2[3]) - max(b1[1], b2[1]))

    # Prioritaskan titik dengan pos utama lebih dulu
    pts_sorted = sorted(pts, key=lambda p: (0 if p[3] else 1, p[1], -p[2]))
    for name, x_v, y_v, is_m in pts_sorted:
        lbl_txt = f"{name} ({y_v:.3f})"
        px, py = _to_pt(x_v, y_v)
        w_box = max(36.0, len(lbl_txt) * 3.8 + 6.0)
        h_box = 10.5

        best_off = candidates[0]
        best_cost = float("inf")
        for dx, dy in candidates:
            cx, cy = px + dx, py + dy
            cb = (cx - w_box / 2.0, cy - h_box / 2.0, cx + w_box / 2.0, cy + h_box / 2.0)
            out_pen = 0.0
            if cb[0] < ax_l + 2:
                out_pen += (ax_l + 2 - cb[0]) * 50.0
            if cb[2] > ax_r - 2:
                out_pen += (cb[2] - (ax_r - 2)) * 50.0
            if cb[1] < ax_b + 2:
                out_pen += (ax_b + 2 - cb[1]) * 50.0
            if cb[3] > ax_t - 2:
                out_pen += (cb[3] - (ax_t - 2)) * 50.0
            ov = sum(_ov_area(cb, ob) for ob in occupied)
            cost = ov * 10.0 + out_pen + (dx * dx + dy * dy) * 0.002
            if ov == 0.0 and out_pen == 0.0:
                best_off = (dx, dy)
                break
            if cost < best_cost:
                best_cost = cost
                best_off = (dx, dy)

        dx_f, dy_f = best_off
        cx_f, cy_f = px + dx_f, py + dy_f
        occupied.append((cx_f - w_box / 2.0 - 1.0, cy_f - h_box / 2.0 - 1.0, cx_f + w_box / 2.0 + 1.0, cy_f + h_box / 2.0 + 1.0))

        need_leader = (dx_f * dx_f + dy_f * dy_f) > 16.0 ** 2
        arrow_kw = dict(arrowstyle="-", color="#1E3A8A" if is_m else "#64748B", lw=0.6, alpha=0.65, shrinkA=1, shrinkB=2) if need_leader else None
        ax.annotate(
            lbl_txt,
            (x_v, y_v),
            textcoords="offset points",
            xytext=(dx_f, dy_f),
            ha="center",
            va="center",
            fontsize=6.7,
            fontweight="bold" if is_m else "normal",
            color="#0F2942" if is_m else "#334155",
            zorder=5 if is_m else 4,
            arrowprops=arrow_kw,
            bbox=dict(boxstyle="round,pad=0.12", facecolor="white", edgecolor="#CBD5E1", alpha=0.86, linewidth=0.45),
        )

    fig.savefig(out_path, dpi=160, bbox_inches="tight")
    plt.close(fig)
    return out_path
