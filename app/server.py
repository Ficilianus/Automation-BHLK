"""
Server utama FastAPI untuk Hidro Toolkit Dashboard.
Hanya bind ke 127.0.0.1 (lokal, tanpa hosting, tanpa login).
"""

from __future__ import annotations

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from app.api_files import router as files_router
from app.api_hujan import router as hujan_router
from app.api_spi import router as spi_router
from app.config import SERVER_HOST, SERVER_PORT, WEB_DIR, ensure_directories
from app.jobs import job_manager

ensure_directories()

app = FastAPI(
    title="Hidro Toolkit Dashboard",
    description="Aplikasi web lokal untuk Otomasi SPI/SSI & Analisis Kualitas Curah Hujan",
    version="1.0.0",
)

app.include_router(spi_router)
app.include_router(hujan_router)
app.include_router(files_router)


@app.get("/api/health")
def health_check():
    """Endpoint pengecekan kesehatan server lokal."""
    return {"status": "ok", "host": SERVER_HOST, "port": SERVER_PORT}


@app.get("/api/jobs/active")
def get_active_job():
    """Mengembalikan state job yang sedang berjalan (jika ada), untuk pemulihan saat refresh."""
    return {"job": job_manager.get_active_job()}


@app.get("/api/jobs/recent")
def get_recent_jobs(limit: int = 15):
    """Mengembalikan riwayat eksekusi job terbaru untuk layar Beranda."""
    return {"jobs": job_manager.get_recent_jobs(limit=limit)}


@app.get("/api/jobs/{job_id}")
def get_job_status(job_id: str):
    """Mengembalikan snapshot status job tertentu."""
    job = job_manager.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job tidak ditemukan.")
    return {"job": job}


@app.get("/api/jobs/{job_id}/stream")
async def stream_job_progress(job_id: str):
    """Endpoint SSE untuk memantau progress, tahap, dan log secara real-time."""
    if job_manager.get_job(job_id) is None:
        raise HTTPException(status_code=404, detail="Job tidak ditemukan.")
    return StreamingResponse(
        job_manager.sse_stream(job_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/api/jobs/{job_id}/cancel")
def cancel_running_job(job_id: str):
    """Membatalkan job yang sedang berjalan dan membersihkan file setengah jadi."""
    try:
        job = job_manager.cancel_job(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"job": job}


# Sajikan aset web statis lokal jika sudah tersedia
if WEB_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")


@app.get("/")
@app.get("/index.html")
def serve_index():
    """Mengembalikan halaman Beranda."""
    index_path = WEB_DIR / "index.html"
    if index_path.is_file():
        return FileResponse(index_path)
    return JSONResponse({"message": "Frontend belum tersedia."}, status_code=404)


@app.get("/spi")
@app.get("/spi.html")
def serve_spi():
    """Mengembalikan halaman Analisis SPI / SSI."""
    p = WEB_DIR / "spi.html"
    if p.is_file():
        return FileResponse(p)
    return JSONResponse({"message": "Halaman SPI belum tersedia."}, status_code=404)


@app.get("/hujan")
@app.get("/hujan.html")
def serve_hujan():
    """Mengembalikan halaman Analisis Data Curah Hujan."""
    p = WEB_DIR / "hujan.html"
    if p.is_file():
        return FileResponse(p)
    return JSONResponse({"message": "Halaman Hujan belum tersedia."}, status_code=404)


@app.get("/riwayat")
@app.get("/riwayat.html")
def serve_riwayat():
    """Mengembalikan halaman Riwayat & Hasil."""
    p = WEB_DIR / "riwayat.html"
    if p.is_file():
        return FileResponse(p)
    return JSONResponse({"message": "Halaman Riwayat belum tersedia."}, status_code=404)


if __name__ == "__main__":
    uvicorn.run("app.server:app", host=SERVER_HOST, port=SERVER_PORT, reload=False)
