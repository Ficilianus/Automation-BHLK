"""
Manajer job tunggal (single active job) dengan dukungan Thread, pembatalan aman,
pembersihan file setengah jadi, dan streaming progress real-time via SSE.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, AsyncGenerator, Callable, Dict, List, Optional

from app.config import JOBS_HISTORY_FILE


def _to_json_safe(obj: Any) -> Any:
    """Rekursif mengubah tipe numpy/pandas/Path ke tipe Python native agar JSON-safe."""
    try:
        import numpy as np  # type: ignore
        if isinstance(obj, np.integer):
            return int(obj)
        if isinstance(obj, np.floating):
            return float(obj)
        if isinstance(obj, np.bool_):
            return bool(obj)
        if isinstance(obj, np.ndarray):
            return [_to_json_safe(v) for v in obj.tolist()]
    except ImportError:
        pass
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, dict):
        return {str(k): _to_json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_json_safe(v) for v in obj]
    return obj


class JobCancelledError(Exception):
    """Dilempar saat pengguna membatalkan job yang sedang berjalan."""


class JobConflictError(Exception):
    """Dilempar saat mencoba menjalankan job baru ketika masih ada job aktif."""


@dataclass
class JobRecord:
    job_id: str
    kind: str  # "spi" atau "hujan"
    title: str
    mode: str
    params: Dict[str, Any]
    stages: List[Dict[str, str]]
    status: str = "running"  # running | completed | failed | cancelled
    percent: float = 0.0
    current_stage: str = ""
    logs: List[str] = field(default_factory=list)
    started_at_ts: float = field(default_factory=time.time)
    started_at_iso: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    finished_at_iso: Optional[str] = None
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    cleanup_paths: List[Path] = field(default_factory=list)
    cancel_event: threading.Event = field(default_factory=threading.Event)

    def elapsed_seconds(self) -> float:
        return round(time.time() - self.started_at_ts, 1)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "job_id": self.job_id,
            "kind": self.kind,
            "title": self.title,
            "mode": self.mode,
            "status": self.status,
            "percent": round(self.percent, 1),
            "current_stage": self.current_stage,
            "stages": list(self.stages),
            "logs": list(self.logs),
            "started_at": self.started_at_iso,
            "finished_at": self.finished_at_iso,
            "elapsed_seconds": self.elapsed_seconds(),
            "result": _to_json_safe(self.result) if self.result is not None else None,
            "error": self.error,
        }


class JobManager:
    """Mengelola eksekusi job di background thread dan menyiarkan event ke klien SSE."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._current_job: Optional[JobRecord] = None
        self._jobs_by_id: Dict[str, JobRecord] = {}
        self._condition = threading.Condition(self._lock)
        self._history: List[Dict[str, Any]] = self._load_history()

    def _load_history(self) -> List[Dict[str, Any]]:
        if JOBS_HISTORY_FILE.exists():
            try:
                data = json.loads(JOBS_HISTORY_FILE.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    return data[:30]
            except Exception:
                pass
        return []

    def _save_history(self) -> None:
        try:
            JOBS_HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
            JOBS_HISTORY_FILE.write_text(
                json.dumps(self._history[:30], ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    def _record_to_history(self, job: JobRecord) -> None:
        entry = {
            "job_id": job.job_id,
            "kind": job.kind,
            "title": job.title,
            "mode": job.mode,
            "status": job.status,
            "percent": round(job.percent, 1),
            "started_at": job.started_at_iso,
            "finished_at": job.finished_at_iso,
            "elapsed_seconds": job.elapsed_seconds(),
            "result": _to_json_safe(job.result) if job.result is not None else None,
            "error": job.error,
        }
        self._history = [h for h in self._history if h.get("job_id") != job.job_id]
        self._history.insert(0, entry)
        self._history = self._history[:30]
        self._save_history()

    def get_active_job(self) -> Optional[Dict[str, Any]]:
        with self._lock:
            if self._current_job and self._current_job.status == "running":
                return self._current_job.to_dict()
            return None

    def get_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            job = self._jobs_by_id.get(job_id)
            if job:
                return job.to_dict()
            for item in self._history:
                if item.get("job_id") == job_id:
                    return item
            return None

    def get_recent_jobs(self, limit: int = 15) -> List[Dict[str, Any]]:
        with self._lock:
            items = list(self._history[:limit])
            if self._current_job and self._current_job.status == "running":
                active_dict = self._current_job.to_dict()
                items = [i for i in items if i.get("job_id") != active_dict["job_id"]]
                items.insert(0, active_dict)
            return items[:limit]

    def start_job(
        self,
        kind: str,
        title: str,
        mode: str,
        params: Dict[str, Any],
        stage_names: List[str],
        worker_fn: Callable[
            [
                Callable[[float, str, str], None],
                threading.Event,
                Callable[[Path], None],
            ],
            Dict[str, Any],
        ],
    ) -> Dict[str, Any]:
        """Memulai job baru di thread terpisah. Menolak jika masih ada job aktif."""
        with self._lock:
            if self._current_job and self._current_job.status == "running":
                raise JobConflictError(
                    f"Sedang ada proses berjalan ({self._current_job.title}). "
                    "Tunggu hingga selesai atau klik Batalkan terlebih dahulu."
                )

            job_id = uuid.uuid4().hex[:12]
            stages = [{"name": s, "status": "pending"} for s in stage_names]
            if stages:
                stages[0]["status"] = "running"

            job = JobRecord(
                job_id=job_id,
                kind=kind,
                title=title,
                mode=mode,
                params=params,
                stages=stages,
                current_stage=stage_names[0] if stage_names else "Memulai",
            )
            self._current_job = job
            self._jobs_by_id[job_id] = job
            self._append_log(job, f"Memulai proses: {title}")

        def register_cleanup(path: Path) -> None:
            with self._lock:
                if path not in job.cleanup_paths:
                    job.cleanup_paths.append(path)

        def on_progress(percent: float, stage_name: str, message: str) -> None:
            with self._lock:
                job.percent = max(0.0, min(100.0, float(percent)))
                if stage_name:
                    job.current_stage = stage_name
                    found_idx = None
                    for idx, st in enumerate(job.stages):
                        if st["name"] == stage_name:
                            found_idx = idx
                            break
                    if found_idx is not None:
                        for idx, st in enumerate(job.stages):
                            if idx < found_idx:
                                st["status"] = "done"
                            elif idx == found_idx:
                                st["status"] = "running"
                            else:
                                st["status"] = "pending"
                if message:
                    self._append_log(job, message)
                self._condition.notify_all()

        def runner() -> None:
            try:
                res = worker_fn(on_progress, job.cancel_event, register_cleanup)
                if job.cancel_event.is_set():
                    raise JobCancelledError("Proses dibatalkan oleh pengguna.")
                with self._lock:
                    job.status = "completed"
                    job.percent = 100.0
                    job.finished_at_iso = datetime.now().isoformat(timespec="seconds")
                    for st in job.stages:
                        st["status"] = "done"
                    job.result = _to_json_safe(res) if res is not None else None
                    self._append_log(job, "Proses selesai dengan sukses.")
                    self._record_to_history(job)
                    self._condition.notify_all()
            except JobCancelledError as exc:
                self._cleanup_partial_files(job)
                with self._lock:
                    job.status = "cancelled"
                    job.finished_at_iso = datetime.now().isoformat(timespec="seconds")
                    job.error = str(exc) or "Proses dibatalkan oleh pengguna."
                    for st in job.stages:
                        if st["status"] == "running":
                            st["status"] = "cancelled"
                    self._append_log(job, f"[DIBATALKAN] {job.error}")
                    self._record_to_history(job)
                    self._condition.notify_all()
            except PermissionError:
                self._cleanup_partial_files(job)
                with self._lock:
                    job.status = "failed"
                    job.finished_at_iso = datetime.now().isoformat(timespec="seconds")
                    job.error = "File sedang dibuka di Excel atau terkunci oleh program lain, tutup lalu coba lagi."
                    for st in job.stages:
                        if st["status"] == "running":
                            st["status"] = "error"
                    self._append_log(job, f"[ERROR] {job.error}")
                    self._record_to_history(job)
                    self._condition.notify_all()
            except Exception as exc:
                self._cleanup_partial_files(job)
                with self._lock:
                    job.status = "failed"
                    job.finished_at_iso = datetime.now().isoformat(timespec="seconds")
                    job.error = str(exc) or "Terjadi kesalahan saat memproses data."
                    for st in job.stages:
                        if st["status"] == "running":
                            st["status"] = "error"
                    self._append_log(job, f"[ERROR] {job.error}")
                    self._record_to_history(job)
                    self._condition.notify_all()

        thread = threading.Thread(target=runner, daemon=True, name=f"job-{job_id}")
        thread.start()
        return job.to_dict()

    def _append_log(self, job: JobRecord, message: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        job.logs.append(f"[{ts}] {message}")
        if len(job.logs) > 500:
            job.logs = job.logs[-500:]

    def _cleanup_partial_files(self, job: JobRecord) -> None:
        """Menghapus file setengah jadi ketika job dibatalkan atau gagal sebelum selesai."""
        for p in job.cleanup_paths:
            try:
                if p.is_file() and p.exists():
                    p.unlink(missing_ok=True)
                elif p.is_dir() and p.exists():
                    shutil.rmtree(p, ignore_errors=True)
            except Exception:
                pass

    def cancel_job(self, job_id: Optional[str] = None) -> Dict[str, Any]:
        with self._lock:
            target = self._jobs_by_id.get(job_id) if job_id else self._current_job
            if not target:
                raise KeyError("Job tidak ditemukan.")
            if target.status != "running":
                return target.to_dict()
            target.cancel_event.set()
            self._append_log(target, "Permintaan pembatalan diterima, menghentikan proses...")
            self._condition.notify_all()
            return target.to_dict()

    async def sse_stream(self, job_id: str) -> AsyncGenerator[str, None]:
        """Generator SSE yang mengirim snapshot awal lalu pembaruan progress secara real-time."""
        last_sent_sig = None
        while True:
            state = self.get_job(job_id)
            if state is None:
                payload = json.dumps({"error": "Job tidak ditemukan."}, ensure_ascii=False)
                yield f"event: error\ndata: {payload}\n\n"
                return

            sig = (
                state["status"],
                state["percent"],
                state["current_stage"],
                len(state.get("logs", [])),
            )
            if sig != last_sent_sig:
                last_sent_sig = sig
                payload = json.dumps(state, ensure_ascii=False)
                yield f"event: state\ndata: {payload}\n\n"

            if state["status"] in ("completed", "failed", "cancelled"):
                return

            await asyncio.sleep(0.35)


# Instance singleton untuk dipakai seluruh router FastAPI
job_manager = JobManager()
