"""
Router FastAPI untuk manajemen Riwayat & Hasil di folder `data SOS/` dan `hasil/`.
Dilengkapi proteksi path traversal dan dukungan os.startfile di Windows.
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.config import (
    DATA_SOS_DIR,
    HASIL_HUJAN_DIR,
    PROJECT_ROOT,
    resolve_safe_output_path,
)

router = APIRouter(prefix="/api/files", tags=["Riwayat & Hasil"])


class FolderActionRequest(BaseModel):
    scope: str = "spi"  # spi | hujan | root


class FileActionRequest(BaseModel):
    scope: str
    path: str


def _classify_file(path: Path, scope: str) -> str:
    ext = path.suffix.lower()
    if ext == ".pdf":
        return "pdf"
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
            "xlsx": sum(1 for x in all_files if x["category"] == "xlsx"),
            "png": sum(1 for x in all_files if x["category"] == "png"),
        },
    }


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

    target.mkdir(parents=True, exist_ok=True)
    if hasattr(os, "startfile"):
        os.startfile(str(target))
        return {"opened": True, "path": str(target)}
    return {"opened": False, "path": str(target), "message": "os.startfile hanya tersedia di Windows."}


@router.post("/open-file")
def open_output_file(req: FileActionRequest):
    """Membuka berkas hasil di aplikasi bawaan Windows (Excel/PDF Reader) via os.startfile."""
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
