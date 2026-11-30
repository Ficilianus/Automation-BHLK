"""
Router FastAPI untuk manajemen Riwayat & Hasil di folder `data SOS/` dan `hasil/`.
Mendukung daftar per proses analisis hujan (termasuk proses lama bertanda format lama),
pembuatan PPT dari hasil yang sudah ada, proteksi path traversal, dan os.startfile.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.config import (
    DATA_SOS_DIR,
    HASIL_HUJAN_DIR,
    HUJAN_DIR,
    PROJECT_ROOT,
    resolve_safe_output_path,
)

if str(HUJAN_DIR) not in sys.path:
    sys.path.insert(0, str(HUJAN_DIR))

from src.report_ppt import build_ppt_from_existing_process  # noqa: E402

router = APIRouter(prefix="/api/files", tags=["Riwayat & Hasil"])


class FolderActionRequest(BaseModel):
    scope: str = "spi"  # spi | hujan | root
    subpath: Optional[str] = None


class FileActionRequest(BaseModel):
    scope: str
    path: str


class BuildPptRequest(BaseModel):
    folder: str = ""  # kosong = format lama di root hasil/


def _classify_file(path: Path, scope: str) -> str:
    ext = path.suffix.lower()
    if ext == ".pdf":
        return "pdf"
    if ext == ".pptx":
        return "pptx"
    if ext == ".png":
        return "png"
    if ext == ".xlsx":
        return "spi" if scope == "spi" else "xlsx"
    return "other"


def _format_size(size_bytes: int) -> str:
    if size_bytes >= 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.2f} MB"
    if size_bytes >= 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes} B"


def _scan_output_dir(root_dir: Path, scope: str) -> List[Dict[str, Any]]:
    if not root_dir.exists():
        return []
    items: List[Dict[str, Any]] = []
    for f in root_dir.rglob("*"):
        if not f.is_file() or f.name.startswith("~$"):
            continue
        rel = str(f.relative_to(root_dir)).replace("\\", "/")
        stat = f.stat()
        items.append(
            {
                "scope": scope,
                "folder_label": "data SOS" if scope == "spi" else "hasil",
                "rel_path": rel,
                "name": f.name,
                "category": _classify_file(f, scope),
                "ext": f.suffix.lower(),
                "size_bytes": stat.st_size,
                "size_label": _format_size(stat.st_size),
                "modified_ts": stat.st_mtime,
                "modified_at": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
            }
        )
    return items


@router.get("")
def list_output_files():
    """Mengembalikan daftar seluruh berkas hasil di `data SOS/` dan `hasil/`."""
    spi_files = _scan_output_dir(DATA_SOS_DIR, "spi")
    hujan_files = _scan_output_dir(HASIL_HUJAN_DIR, "hujan")
    all_files = sorted(spi_files + hujan_files, key=lambda x: x["modified_ts"], reverse=True)
    return {
        "files": all_files,
        "counts": {
            "total": len(all_files),
            "spi": sum(1 for x in all_files if x["category"] == "spi"),
            "pdf": sum(1 for x in all_files if x["category"] == "pdf"),
            "pptx": sum(1 for x in all_files if x["category"] == "pptx"),
            "xlsx": sum(1 for x in all_files if x["category"] == "xlsx"),
            "png": sum(1 for x in all_files if x["category"] == "png"),
        },
    }


@router.get("/hujan-processes")
def list_hujan_processes():
    """Mengembalikan daftar proses analisis curah hujan per folder di `hasil/` (termasuk format lama)."""
    HASIL_HUJAN_DIR.mkdir(parents=True, exist_ok=True)
    processes: List[Dict[str, Any]] = []

    for sub in sorted(HASIL_HUJAN_DIR.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if not sub.is_dir() or sub.name in ("gabungan", "grafik"):
            continue
        meta_path = sub / "metadata.json"
        if meta_path.is_file():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except Exception:
                meta = {}
            files_info = meta.get("files", {})
            processes.append(
                {
                    "folder": sub.name,
                    "nama_proses": meta.get("nama_proses") or sub.name,
                    "created_at": meta.get("created_at") or datetime.fromtimestamp(sub.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
                    "pos_utama": meta.get("pos_utama", "-"),
                    "wilayah": meta.get("wilayah", "-"),
                    "rentang": meta.get("rentang", "-"),
                    "skor": meta.get("skor", {}),
                    "pdf_rel": files_info.get("pdf"),
                    "excel_rel": files_info.get("excel"),
                    "ppt_rel": files_info.get("pptx"),
                    "format_lama": False,
                }
            )

    # Deteksi berkas proses lama langsung di root `hasil/` (jangan dipindah/dihapus)
    legacy_pdfs = sorted(HASIL_HUJAN_DIR.glob("Laporan_Analisis_Hujan_*.pdf"))
    legacy_xlsx = HASIL_HUJAN_DIR / "hasil_analisis.xlsx"
    if legacy_pdfs or legacy_xlsx.exists():
        pdf_p = legacy_pdfs[0] if legacy_pdfs else None
        ref_mtime = (pdf_p or legacy_xlsx).stat().st_mtime
        processes.append(
            {
                "folder": "",
                "nama_proses": "Analisis Hujan Sebelumnya (format lama)",
                "created_at": datetime.fromtimestamp(ref_mtime).strftime("%Y-%m-%d %H:%M"),
                "pos_utama": "-",
                "wilayah": "-",
                "rentang": "-",
                "skor": {},
                "pdf_rel": pdf_p.name if pdf_p else None,
                "excel_rel": legacy_xlsx.name if legacy_xlsx.exists() else None,
                "ppt_rel": None,
                "format_lama": True,
            }
        )

    return {"processes": processes}


@router.post("/hujan-process/build-ppt")
def build_ppt_for_process(req: BuildPptRequest):
    """Membuat file PPTX dari hasil proses yang sudah tersimpan."""
    try:
        proc_dir = resolve_safe_output_path("hujan", req.folder) if req.folder else HASIL_HUJAN_DIR
    except (ValueError, PermissionError) as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    if not proc_dir.is_dir():
        raise HTTPException(status_code=404, detail="Folder proses tidak ditemukan.")

    try:
        res = build_ppt_from_existing_process(proc_dir)
        ppt_name = Path(res["pptx_path"]).name
        ppt_rel = f"{req.folder}/presentasi/{ppt_name}" if req.folder else f"presentasi/{ppt_name}"
        meta_path = proc_dir / "metadata.json"
        if meta_path.is_file():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            meta.setdefault("files", {})["pptx"] = ppt_rel
            meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"ok": True, "ppt_rel": ppt_rel, "n_slides": res["n_slides"]}
    except PermissionError as exc:
        raise HTTPException(
            status_code=423,
            detail="File PPT sedang dibuka di PowerPoint atau program lain, tutup file lalu coba lagi.",
        ) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Gagal membuat PPT: {exc}") from exc


@router.delete("/hujan-process")
def delete_hujan_process(folder: str = Query(..., description="Nama folder proses di hasil/")):
    """Menghapus satu folder proses analisis curah hujan secara aman."""
    if not folder or folder in ("gabungan", "grafik", ".", ".."):
        raise HTTPException(status_code=400, detail="Nama folder proses tidak boleh kosong atau folder sistem.")
    try:
        target = resolve_safe_output_path("hujan", folder)
    except (ValueError, PermissionError) as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    if not target.is_dir():
        raise HTTPException(status_code=404, detail="Folder proses tidak ditemukan.")

    try:
        shutil.rmtree(target)
    except PermissionError as exc:
        raise HTTPException(
            status_code=423,
            detail="Ada file di dalam folder proses yang sedang dibuka (Excel/PDF/PPT), tutup lalu coba lagi.",
        ) from exc
    return {"deleted": True, "folder": folder}


@router.get("/download")
def download_output_file(
    scope: str = Query(..., description="spi atau hujan"),
    path: str = Query(..., description="Path relatif di dalam folder output"),
):
    """Mengunduh berkas dari folder output yang diizinkan (aman dari path traversal)."""
    try:
        target = resolve_safe_output_path(scope, path)
    except (ValueError, PermissionError) as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    if not target.is_file():
        raise HTTPException(status_code=404, detail="Berkas tidak ditemukan.")

    return FileResponse(path=target, filename=target.name)


@router.delete("")
def delete_output_file(
    scope: str = Query(..., description="spi atau hujan"),
    path: str = Query(..., description="Path relatif di dalam folder output"),
):
    """Menghapus berkas dari folder output yang diizinkan."""
    try:
        target = resolve_safe_output_path(scope, path)
    except (ValueError, PermissionError) as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    if not target.is_file():
        raise HTTPException(status_code=404, detail="Berkas tidak ditemukan.")

    try:
        target.unlink()
    except PermissionError as exc:
        raise HTTPException(
            status_code=423,
            detail="File sedang dibuka di Excel atau program lain, tutup lalu coba lagi.",
        ) from exc

    return {"deleted": True, "name": target.name}


@router.post("/open-folder")
def open_output_folder(req: FolderActionRequest):
    """Membuka folder output di Windows File Explorer via os.startfile."""
    folder_map = {
        "spi": DATA_SOS_DIR,
        "hujan": HASIL_HUJAN_DIR,
        "root": PROJECT_ROOT,
    }
    target = folder_map.get(req.scope)
    if target is None:
        raise HTTPException(status_code=400, detail="Scope folder tidak valid.")

    if req.subpath and req.scope in ("spi", "hujan"):
        try:
            target = resolve_safe_output_path(req.scope, req.subpath)
        except (ValueError, PermissionError) as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

    target.mkdir(parents=True, exist_ok=True)
    if hasattr(os, "startfile"):
        os.startfile(str(target))
        return {"opened": True, "path": str(target)}
    return {"opened": False, "path": str(target), "message": "os.startfile hanya tersedia di Windows."}


@router.post("/open-file")
def open_output_file(req: FileActionRequest):
    """Membuka berkas hasil di aplikasi bawaan Windows (Excel/PDF/PPT) via os.startfile."""
    try:
        target = resolve_safe_output_path(req.scope, req.path)
    except (ValueError, PermissionError) as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    if not target.is_file():
        raise HTTPException(status_code=404, detail="Berkas tidak ditemukan.")

    if hasattr(os, "startfile"):
        os.startfile(str(target))
        return {"opened": True, "name": target.name}
    return {"opened": False, "name": target.name}
