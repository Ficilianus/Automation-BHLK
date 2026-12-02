"""
Router FastAPI untuk modul Analisis Data Curah Hujan (Proyek B).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import pandas as pd
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.config import HASIL_HUJAN_DIR, validate_process_name
from app.jobs import JobConflictError, job_manager
from app.services_hujan import (
    list_das_folders,
    list_hujan_sources,
    list_hujan_stations,
    preview_hujan_coordinates,
    run_hujan_job,
)

router = APIRouter(prefix="/api/hujan", tags=["Curah Hujan"])


class HujanRunRequest(BaseModel):
    mode: str = Field(..., description="Mode: gabung | cek | analisis | full")
    das: Optional[str] = Field(None, description="Nama DAS (atau '__all__' / '(tanpa DAS)')")
    nama_proses: str = Field("", description="Nama Proses Analisis (wajib untuk analisis/full)")
    conflict_mode: str = Field("version", description="version | overwrite")
    buat_ppt: bool = Field(True, description="Buat presentasi PowerPoint otomatis")
    buang_outlier_atas: bool = Field(False, description="Buang outlier atas yang tidak terverifikasi (Modul 1)")
    heatmap_pos_pembanding: bool = Field(False, description="Buat juga heatmap Versi A & B untuk Pos Pembanding")
    manual_coords: Optional[Dict[str, Dict[str, Any]]] = Field(None, description="Koreksi koordinat manual per pos")
    source_folder: str = Field("gabungan", description="Sumber folder data: dataset_hujan | gabungan")
    raw_folder: str = Field("dataset_hujan", description="Folder data mentah untuk mode full")
    files: Optional[List[str]] = Field(None, description="Daftar nama file terpilih (opsional, None=semua)")
    tahun_awal: int = Field(2014, description="Tahun awal untuk mode gabung/full")
    tahun_akhir: int = Field(2023, description="Tahun akhir untuk mode gabung/full")
    wilayah: str = Field("DAS Citanduy", description="Nama Wilayah / DAS")
    instansi: str = Field("", description="Nama Instansi (opsional)")
    pos_utama: str = Field("", description="Nama pos utama")
    pos_pembanding: List[str] = Field(default_factory=list, description="Minimal 2 pos pembanding")
    period_mode: str = Field("best10", description="all | best10 | custom")
    start_date: Optional[str] = Field(None, description="YYYY-MM-DD jika period_mode=custom")
    end_date: Optional[str] = Field(None, description="YYYY-MM-DD jika period_mode=custom")


@router.get("/das")
def get_hujan_das():
    """Mengembalikan daftar folder DAS beserta jumlah pos di setiap DAS."""
    das_list = list_das_folders()
    total_pos = sum(d["pos_count"] for d in das_list)
    return {"das": das_list, "total_pos": total_pos}


@router.get("/sources")
def get_hujan_sources(das: Optional[str] = Query(None, description="Filter DAS (opsional)")):
    """Mengembalikan daftar folder data curah hujan dan file di dalamnya."""
    return {"sources": list_hujan_sources(das=das)}


@router.get("/stations")
def get_hujan_stations(
    source: str = Query("gabungan", description="Kunci folder sumber data"),
    das: Optional[str] = Query(None, description="Filter DAS (opsional)"),
):
    """Mengembalikan daftar pos hujan serta rentang tanggal tersedia."""
    try:
        return list_hujan_stations(source, das=das)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Gagal memuat daftar pos: {exc}") from exc


@router.get("/coordinates")
def get_hujan_coordinates(
    stations: str = Query("", description="Daftar nama pos dipisah koma"),
    das: Optional[str] = Query(None, description="Filter DAS (opsional)"),
):
    """Mengembalikan tabel pratinjau hasil pembacaan koordinat pos."""
    pos_list = [s.strip() for s in stations.split(",") if s.strip()]
    if not pos_list:
        return {"coordinates": []}
    return {"coordinates": preview_hujan_coordinates(pos_list, das=das)}


@router.get("/check-process")
def check_process_name(name: str = Query(..., description="Nama proses analisis")):
    """Memvalidasi nama proses dan memeriksa apakah folder sudah ada di hasil/."""
    try:
        display_name, folder_name = validate_process_name(name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    target = HASIL_HUJAN_DIR / folder_name
    return {
        "valid": True,
        "display_name": display_name,
        "folder_name": folder_name,
        "exists": target.exists(),
    }


@router.post("/run")
def start_hujan_run(req: HujanRunRequest):
    """Memvalidasi parameter dan menjalankan salah satu dari 4 mode analisis curah hujan."""
    mode = req.mode.strip().lower()
    if mode not in ("gabung", "cek", "analisis", "full"):
        raise HTTPException(status_code=400, detail="Mode tidak valid. Pilih: gabung, cek, analisis, atau full.")

    if mode in ("gabung", "full") and req.tahun_awal > req.tahun_akhir:
        raise HTTPException(status_code=400, detail="Tahun awal tidak boleh lebih besar dari tahun akhir.")

    display_name = ""
    if mode in ("analisis", "full"):
        try:
            display_name, _ = validate_process_name(req.nama_proses)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        if req.conflict_mode not in ("version", "overwrite"):
            raise HTTPException(status_code=400, detail="conflict_mode harus 'version' atau 'overwrite'.")

        if not req.pos_utama.strip():
            raise HTTPException(status_code=400, detail="Pos utama wajib dipilih.")
        unique_pb = [p for p in dict.fromkeys(req.pos_pembanding) if p and p != req.pos_utama]
        if len(unique_pb) < 2:
            raise HTTPException(
                status_code=400,
                detail="Pilih minimal 2 pos pembanding yang berbeda dari pos utama.",
            )
        if req.period_mode == "custom":
            if not req.start_date or not req.end_date:
                raise HTTPException(status_code=400, detail="Tanggal mulai dan tanggal akhir wajib diisi.")
            try:
                dt_s = pd.to_datetime(req.start_date)
                dt_e = pd.to_datetime(req.end_date)
            except Exception as exc:
                raise HTTPException(status_code=400, detail=f"Format tanggal tidak valid: {exc}") from exc
            if dt_s > dt_e:
                raise HTTPException(status_code=400, detail="Tanggal mulai tidak boleh lebih besar dari tanggal akhir.")

    analisis_stages = [
        "Memuat Dataset Hujan",
        "Tahap 1-3: Kelengkapan & Anomali",
        "Tahap 4-5: HHMT & Grafik",
        "Membuat heatmap data mentah",
        "Membuat heatmap pipeline",
        "Tahap 6-8: Uji Statistik & Konsistensi",
        "Tahap 9-10: Skoring & Rekap",
        "Membaca koordinat pos",
        "Menghitung jarak antar pos",
        "Membuat peta & matriks jarak",
        "Menyusun PDF",
    ]
    if req.buat_ppt:
        analisis_stages.append("Menyusun PPT")

    stage_map = {
        "gabung": ["Olah & Gabung Data", "Cek Data Kosong"],
        "cek": ["Cek Data Kosong"],
        "analisis": analisis_stages,
        "full": ["Olah & Gabung Data", "Cek Data Kosong", *analisis_stages],
    }

    title_map = {
        "gabung": "Olah & Gabung Data Curah Hujan",
        "cek": "Cek Kelengkapan & Data Kosong",
        "analisis": f"{display_name} ({req.pos_utama or 'Pos'})",
        "full": f"{display_name} - Seluruh Alur ({req.pos_utama or 'Pos'})",
    }

    try:
        job = job_manager.start_job(
            kind="hujan",
            title=title_map[mode],
            mode=mode,
            params=req.model_dump(),
            stage_names=stage_map[mode],
            worker_fn=lambda on_prog, cancel_ev, reg_clean: run_hujan_job(
                mode=mode,
                params=req.model_dump(),
                on_progress=on_prog,
                cancel_event=cancel_ev,
                register_cleanup=reg_clean,
            ),
        )
    except JobConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    return {"job": job}
