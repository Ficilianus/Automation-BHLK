"""
Router FastAPI untuk modul Analisis SPI / SSI (Proyek A).
"""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.config import DATASET_SPI_DIR, validate_safe_filename
from app.jobs import JobConflictError, job_manager
from app.services_spi import (
    check_spi_output_exists,
    get_dataset_sheets,
    list_spi_datasets,
    preview_spi_dataset,
    run_spi_analysis,
)

router = APIRouter(prefix="/api/spi", tags=["SPI/SSI"])


class SpiRunRequest(BaseModel):
    filename: str = Field(..., description="Nama file dataset di folder dataset/")
    method: int = Field(2, description="Metode perhitungan: 1 (Template) atau 2 (Mentor)")
    output_name: str = Field(..., description="Nama file/subfolder hasil tanpa ekstensi .xlsx")
    sheets: Optional[List[str]] = Field(None, description="Daftar sheet/pulau terpilih")
    output_mode: str = Field("pisah", description="Mode output multi-sheet: pisah | gabung")
    include_extra: bool = Field(False, description="Sertakan sheet pendukung")
    include_incomplete: bool = Field(False, description="Sertakan bulan tidak lengkap")
    das_filter: Optional[str] = Field(None, description="Filter kode DAS opsional (koma)")


@router.get("/datasets")
def get_spi_datasets():
    """Mengembalikan daftar dataset harian yang tersedia di folder dataset/."""
    return {"datasets": list_spi_datasets()}


@router.get("/datasets/{filename}/sheets")
def get_spi_dataset_sheets(filename: str):
    """Mengembalikan daftar sheet/pulau beserta metadata (2-lapis + cache disk)."""
    try:
        return get_dataset_sheets(filename)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Gagal memindai sheet: {exc}") from exc


@router.get("/check-output")
def check_output_collision(
    output_name: str = Query(...),
    output_mode: str = Query("pisah"),
    n_sheets: int = Query(1),
):
    """Memeriksa apakah file/subfolder output sudah ada di data SOS/."""
    try:
        return check_spi_output_exists(output_name, output_mode, n_sheets)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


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
    if req.output_mode not in ("pisah", "gabung"):
        raise HTTPException(status_code=400, detail="Mode output harus 'pisah' atau 'gabung'.")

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

    # Validasi sheet di server
    scan_info = get_dataset_sheets(req.filename)
    valid_map = {s["name"]: s for s in scan_info["sheets"] if s.get("valid")}
    if req.sheets is not None:
        if len(req.sheets) == 0:
            raise HTTPException(status_code=400, detail="Pilih minimal 1 pulau / sheet untuk diproses.")
        for sh in req.sheets:
            if sh not in valid_map:
                raise HTTPException(status_code=400, detail=f"Sheet '{sh}' tidak valid atau tidak ditemukan di '{req.filename}'.")
        selected_sheets = list(dict.fromkeys(req.sheets))
    else:
        if "jawa" in valid_map:
            selected_sheets = ["jawa"]
        elif valid_map:
            selected_sheets = [next(iter(valid_map.keys()))]
        else:
            raise HTTPException(status_code=400, detail="Tidak ada sheet valid pada dataset ini.")

    if len(selected_sheets) > 1 and req.output_mode == "gabung" and not req.das_filter:
        for s in selected_sheets:
            if valid_map[s]["n_das"] + 2 > 16384:
                raise HTTPException(
                    status_code=400,
                    detail=f"Sheet '{s}' memiliki {valid_map[s]['n_das'] + 2} kolom, melebihi batas Excel (16.384 kolom).",
                )

    if len(selected_sheets) == 1:
        stages = [
            "Membaca Dataset",
            "Menghitung Indeks SPI/SSI",
            "Validasi & Simpan Workbook",
        ]
        title = f"SPI/SSI Metode {req.method} ({selected_sheets[0]}) - {clean_out}.xlsx"
    else:
        n_sh = len(selected_sheets)
        stages = [f"Pulau {i}/{n_sh}: {sh}" for i, sh in enumerate(selected_sheets, start=1)]
        if req.output_mode == "gabung":
            stages.append("Menulis File Gabungan")
        title = f"SPI/SSI {n_sh} Pulau ({req.output_mode}) - {clean_out}"

    try:
        job = job_manager.start_job(
            kind="spi",
            title=title,
            mode=f"metode_{req.method}_{req.output_mode}",
            params=req.model_dump(),
            stage_names=stages,
            worker_fn=lambda on_prog, cancel_ev, reg_clean: run_spi_analysis(
                filename=req.filename,
                method=req.method,
                output_name=clean_out,
                sheets=selected_sheets,
                output_mode=req.output_mode,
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
