#!/usr/bin/env python3
"""Web UI for the YouTube downloader."""

from __future__ import annotations

import asyncio
import json
import re
import threading
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from download import DOWNLOADS, QUALITY_PRESETS, download_urls

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"

app = FastAPI(title="Tape", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=STATIC), name="static")

YOUTUBE_RE = re.compile(
    r"^(https?://)?(www\.)?(youtube\.com|youtu\.be|m\.youtube\.com)/.+",
    re.IGNORECASE,
)

jobs: dict[str, dict[str, Any]] = {}
jobs_lock = threading.Lock()


class DownloadRequest(BaseModel):
    url: str = Field(..., min_length=8)
    quality: str = "best"
    audio_format: str = "mp3"
    subtitles: bool = False


def _set_job(job_id: str, **fields: Any) -> None:
    with jobs_lock:
        job = jobs.setdefault(job_id, {})
        job.update(fields)


def _get_job(job_id: str) -> dict[str, Any] | None:
    with jobs_lock:
        job = jobs.get(job_id)
        return dict(job) if job else None


def _run_download(job_id: str, req: DownloadRequest) -> None:
    def hook(status: dict) -> None:
        state = status.get("status")
        if state == "downloading":
            percent_raw = status.get("_percent_str") or "0%"
            try:
                percent = float(str(percent_raw).replace("%", "").strip() or 0)
            except ValueError:
                percent = 0.0
            _set_job(
                job_id,
                status="downloading",
                percent=max(0.0, min(100.0, percent)),
                speed=(status.get("_speed_str") or "").strip(),
                eta=(status.get("_eta_str") or "").strip(),
                message="Downloading…",
            )
        elif state == "finished":
            _set_job(
                job_id,
                status="processing",
                percent=100.0,
                message="Processing / merging…",
            )

    _set_job(job_id, status="starting", percent=0.0, message="Starting download…")

    try:
        code, files, err = download_urls(
            [req.url],
            quality=req.quality,
            output=DOWNLOADS,
            playlist=False,
            audio_format=req.audio_format,
            subtitles=req.subtitles,
            progress_hooks=[hook],
        )
        if code != 0 or not files:
            _set_job(
                job_id,
                status="error",
                message=err or "Download failed. Check the URL and try again.",
            )
            return

        path = Path(files[-1])
        # After audio extract / merge, prefer a real on-disk MP4 (or audio) file
        if not path.exists() or path.suffix.lower() not in {
            ".mp4",
            ".mp3",
            ".m4a",
            ".opus",
            ".wav",
            ".webm",
            ".mkv",
        }:
            matches = sorted(
                [
                    p
                    for p in path.parent.glob(f"{path.stem.split('.f')[0]}*")
                    if p.is_file()
                    and p.suffix.lower()
                    in {".mp4", ".mp3", ".m4a", ".opus", ".wav", ".webm", ".mkv"}
                ],
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            path = matches[0] if matches else path

        if not path.exists():
            _set_job(job_id, status="error", message="File was not found after download.")
            return

        _set_job(
            job_id,
            status="done",
            percent=100.0,
            message="Ready",
            filename=path.name,
            filepath=str(path),
        )
    except Exception as exc:  # noqa: BLE001 — surface any yt-dlp failure to UI
        _set_job(job_id, status="error", message=str(exc) or "Unexpected error")


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    return HTMLResponse((STATIC / "index.html").read_text(encoding="utf-8"))


@app.post("/api/download")
def start_download(req: DownloadRequest) -> dict[str, str]:
    url = req.url.strip()
    if not YOUTUBE_RE.match(url):
        raise HTTPException(status_code=400, detail="Paste a valid YouTube URL.")
    if req.quality not in QUALITY_PRESETS:
        raise HTTPException(status_code=400, detail="Invalid quality preset.")
    if req.audio_format not in {"mp3", "m4a", "opus", "wav"}:
        raise HTTPException(status_code=400, detail="Invalid audio format.")

    job_id = uuid.uuid4().hex
    _set_job(
        job_id,
        status="queued",
        percent=0.0,
        message="Queued…",
        speed="",
        eta="",
        filename=None,
        filepath=None,
    )
    thread = threading.Thread(target=_run_download, args=(job_id, req), daemon=True)
    thread.start()
    return {"job_id": job_id}


@app.get("/api/progress/{job_id}")
async def progress(job_id: str) -> StreamingResponse:
    if _get_job(job_id) is None:
        raise HTTPException(status_code=404, detail="Unknown job.")

    async def event_stream():
        while True:
            job = _get_job(job_id)
            if job is None:
                yield f"data: {json.dumps({'status': 'error', 'message': 'Job lost'})}\n\n"
                break
            payload = {
                "status": job.get("status"),
                "percent": job.get("percent", 0),
                "message": job.get("message", ""),
                "speed": job.get("speed", ""),
                "eta": job.get("eta", ""),
                "filename": job.get("filename"),
            }
            yield f"data: {json.dumps(payload)}\n\n"
            if payload["status"] in {"done", "error"}:
                break
            await asyncio.sleep(0.35)

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@app.get("/api/file/{job_id}")
def get_file(job_id: str) -> FileResponse:
    job = _get_job(job_id)
    if not job or job.get("status") != "done" or not job.get("filepath"):
        raise HTTPException(status_code=404, detail="File not ready.")
    path = Path(job["filepath"])
    if not path.exists():
        raise HTTPException(status_code=404, detail="File missing on disk.")
    return FileResponse(
        path,
        filename=path.name,
        media_type="application/octet-stream",
    )


if __name__ == "__main__":
    import os

    import uvicorn

    DOWNLOADS.mkdir(parents=True, exist_ok=True)
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8000"))
    print(f"Tape → http://{host}:{port}")
    uvicorn.run("app:app", host=host, port=port, reload=False)
