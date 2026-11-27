"""
Router FastAPI untuk modul Analisis SPI / SSI (Proyek A).
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.config import DATASET_SPI_DIR, validate_safe_filename
from app.jobs import JobConflictError, job_manager
from app.services_spi import list_spi_datasets, preview_spi_dataset, run_spi_analysis

router = APIRouter(prefix="/api/spi", tags=["SPI/SSI"])


class SpiRunRequest(BaseModel):
    filename: str = Field(..., description="Nama file dataset di folder dataset/")
    method: int = Field(2, description="Metode perhitungan: 1 (Template) atau 2 (Mentor)")
    output_name: str = Field(..., description="Nama file hasil tanpa ekstensi .xlsx")
    include_extra: bool = Field(False, description="Sertakan sheet pendukung")
    include_incomplete: bool = Field(False, description="Sertakan bulan tidak lengkap")
    das_filter: Optional[str] = Field(None, description="Filter kode DAS opsional (koma)")


@router.get("/datasets")
def get_spi_datasets():
    """Mengembalikan daftar dataset harian yang tersedia di folder dataset/."""
    return {"datasets": list_spi_datasets()}


@router.get("/preview")
def get_spi_preview(filename: str = Query(..., description="Nama file dataset")):
    """Mengembalikan pratinjau beberapa baris awal dataset."""
    try:
        return preview_spi_dataset(filename)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Gagal membaca pratinjau: {exc}") from exc


@router.post("/run")
def start_spi_run(req: SpiRunRequest):
    """Memvalidasi parameter dan menjalankan analisis SPI/SSI di background thread."""
    if req.method not in (1, 2):
        raise HTTPException(status_code=400, detail="Metode tidak valid. Pilih 1 (Template) atau 2 (Mentor).")

    try:
        clean_out = validate_safe_filename(req.output_name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    ds_path = (DATASET_SPI_DIR / req.filename).resolve()
    try:
        ds_path.relative_to(DATASET_SPI_DIR.resolve())
    except ValueError as exc:
        raise HTTPException(status_code=403, detail="Path dataset tidak diizinkan.") from exc

    if not ds_path.is_file():
        raise HTTPException(status_code=404, detail=f"File dataset '{req.filename}' tidak ditemukan.")

    stages = [
        "Membaca Dataset",
        "Menghitung Indeks SPI/SSI",
        "Validasi & Simpan Workbook",
    ]

    try:
        job = job_manager.start_job(
            kind="spi",
            title=f"SPI/SSI Metode {req.method} - {clean_out}.xlsx",
            mode=f"metode_{req.method}",
            params=req.model_dump(),
            stage_names=stages,
            worker_fn=lambda on_prog, cancel_ev, reg_clean: run_spi_analysis(
                filename=req.filename,
                method=req.method,
                output_name=clean_out,
                include_extra=req.include_extra,
                include_incomplete=req.include_incomplete,
                das_filter=req.das_filter,
                on_progress=on_prog,
                cancel_event=cancel_ev,
                register_cleanup=reg_clean,
            ),
        )
    except JobConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    return {"job": job}
