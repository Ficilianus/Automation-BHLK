"""
Router FastAPI untuk modul Analisis Data Curah Hujan (Proyek B).
"""

from __future__ import annotations

from typing import List, Optional

import pandas as pd
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.jobs import JobConflictError, job_manager
from app.services_hujan import list_hujan_sources, list_hujan_stations, run_hujan_job

router = APIRouter(prefix="/api/hujan", tags=["Curah Hujan"])


class HujanRunRequest(BaseModel):
    mode: str = Field(..., description="Mode: gabung | cek | analisis | full")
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


@router.get("/sources")
def get_hujan_sources():
    """Mengembalikan daftar folder data curah hujan dan file di dalamnya."""
    return {"sources": list_hujan_sources()}


@router.get("/stations")
def get_hujan_stations(source: str = Query("gabungan", description="Kunci folder sumber data")):
    """Mengembalikan daftar pos hujan serta rentang tanggal tersedia."""
    try:
        return list_hujan_stations(source)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Gagal memuat daftar pos: {exc}") from exc


@router.post("/run")
def start_hujan_run(req: HujanRunRequest):
    """Memvalidasi parameter dan menjalankan salah satu dari 4 mode analisis curah hujan."""
    mode = req.mode.strip().lower()
    if mode not in ("gabung", "cek", "analisis", "full"):
        raise HTTPException(status_code=400, detail="Mode tidak valid. Pilih: gabung, cek, analisis, atau full.")

    if mode in ("gabung", "full") and req.tahun_awal > req.tahun_akhir:
        raise HTTPException(status_code=400, detail="Tahun awal tidak boleh lebih besar dari tahun akhir.")

    if mode in ("analisis", "full"):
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

    stage_map = {
        "gabung": ["Olah & Gabung Data", "Cek Data Kosong"],
        "cek": ["Cek Data Kosong"],
        "analisis": [
            "Memuat Dataset Hujan",
            "Tahap 1-3: Kelengkapan & Anomali",
            "Tahap 4-5: HHMT & Grafik",
            "Tahap 6-8: Uji Statistik & Konsistensi",
            "Tahap 9-10: Skoring, Excel & PDF",
        ],
        "full": [
            "Olah & Gabung Data",
            "Cek Data Kosong",
            "Memuat Dataset Hujan",
            "Tahap 1-3: Kelengkapan & Anomali",
            "Tahap 4-5: HHMT & Grafik",
            "Tahap 6-8: Uji Statistik & Konsistensi",
            "Tahap 9-10: Skoring, Excel & PDF",
        ],
    }

    title_map = {
        "gabung": "Olah & Gabung Data Curah Hujan",
        "cek": "Cek Kelengkapan & Data Kosong",
        "analisis": f"Analisis Kualitas 10 Tahap - {req.pos_utama or 'Pos'}",
        "full": f"Seluruh Alur Curah Hujan - {req.pos_utama or 'Pos'}",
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
