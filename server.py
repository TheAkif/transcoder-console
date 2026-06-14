# #!/usr/bin/env python3
# """
# server.py

# FastAPI backend that converts input.mp4 (in the same directory) into
# HLS renditions for selected resolutions, running ffmpeg per resolution.

# Usage:
#     pip install fastapi uvicorn
#     python server.py

# Then open index.html (served at http://localhost:8000/) in a browser.

# Requires:
#     - ffmpeg available on PATH (confirm with `ffmpeg -version`)
# """

# import subprocess
# import threading
# import time
# from pathlib import Path

# from fastapi import FastAPI, HTTPException
# from fastapi.staticfiles import StaticFiles
# from pydantic import BaseModel

# SCRIPT_DIR = Path(__file__).parent.resolve()
# INPUT_FILE = SCRIPT_DIR / "input.mp4"
# OUTPUT_DIR = SCRIPT_DIR / "output"

# # Bitrate ladder: name -> (width, height, video_bitrate, maxrate, bufsize, audio_bitrate)
# RESOLUTIONS = {
#     "1080p": (1920, 1080, "5000k", "5350k", "7500k", "128k"),
#     "720p":  (1280, 720,  "2800k", "2996k", "4200k", "128k"),
#     "480p":  (854,  480,  "1400k", "1498k", "2100k", "96k"),
# }

# SEGMENT_TIME = 6
# PRESET = "veryfast"
# GOP = 48

# app = FastAPI()

# # Simple in-memory progress state, polled by the frontend during /api/generate.
# _progress_lock = threading.Lock()
# _progress_state = {
#     "active": False,
#     "current": None,        # resolution currently encoding, e.g. "1080p"
#     "current_start": None,  # time.perf_counter() when current resolution started
#     "completed": {},        # name -> elapsed_seconds for finished resolutions
#     "order": [],             # resolutions in this run, in order
# }


# def _reset_progress(order: list[str]) -> None:
#     with _progress_lock:
#         _progress_state["active"] = True
#         _progress_state["current"] = None
#         _progress_state["current_start"] = None
#         _progress_state["completed"] = {}
#         _progress_state["order"] = order


# def _set_current(name: str) -> None:
#     with _progress_lock:
#         _progress_state["current"] = name
#         _progress_state["current_start"] = time.perf_counter()


# def _mark_done(name: str, elapsed: float) -> None:
#     with _progress_lock:
#         _progress_state["completed"][name] = round(elapsed, 2)
#         _progress_state["current"] = None
#         _progress_state["current_start"] = None


# def _finish_progress() -> None:
#     with _progress_lock:
#         _progress_state["active"] = False
#         _progress_state["current"] = None
#         _progress_state["current_start"] = None


# class GenerateRequest(BaseModel):
#     resolutions: list[str]


# def build_command(name: str) -> list[str]:
#     width, height, video_bitrate, maxrate, bufsize, audio_bitrate = RESOLUTIONS[name]

#     rendition_dir = OUTPUT_DIR / name
#     rendition_dir.mkdir(parents=True, exist_ok=True)

#     segment_pattern = str(rendition_dir / "seg_%03d.ts")
#     playlist_path = str(rendition_dir / "index.m3u8")

#     return [
#         "ffmpeg",
#         "-y",
#         "-i", str(INPUT_FILE),
#         "-vf", f"scale=w={width}:h={height}",
#         "-c:v", "libx264",
#         "-b:v", video_bitrate,
#         "-maxrate", maxrate,
#         "-bufsize", bufsize,
#         "-preset", PRESET,
#         "-g", str(GOP),
#         "-keyint_min", str(GOP),
#         "-sc_threshold", "0",
#         "-c:a", "aac",
#         "-b:a", audio_bitrate,
#         "-ac", "2",
#         "-f", "hls",
#         "-hls_time", str(SEGMENT_TIME),
#         "-hls_playlist_type", "vod",
#         "-hls_flags", "independent_segments",
#         "-hls_segment_filename", segment_pattern,
#         playlist_path,
#     ]


# def write_master_playlist(names: list[str]) -> None:
#     lines = ["#EXTM3U"]
#     for name in names:
#         _, _, _, maxrate, _, _ = RESOLUTIONS[name]
#         width, height = RESOLUTIONS[name][0], RESOLUTIONS[name][1]
#         bandwidth = int(maxrate.rstrip("k")) * 1000
#         lines.append(f"#EXT-X-STREAM-INF:BANDWIDTH={bandwidth},RESOLUTION={width}x{height}")
#         lines.append(f"{name}/index.m3u8")

#     (OUTPUT_DIR / "master.m3u8").write_text("\n".join(lines) + "\n", encoding="utf-8")


# @app.post("/api/generate")
# def generate(req: GenerateRequest):
#     if not INPUT_FILE.exists():
#         raise HTTPException(status_code=400, detail=f"input.mp4 not found at {INPUT_FILE}")

#     invalid = [r for r in req.resolutions if r not in RESOLUTIONS]
#     if invalid:
#         raise HTTPException(status_code=400, detail=f"Unknown resolution(s): {invalid}")

#     if not req.resolutions:
#         raise HTTPException(status_code=400, detail="No resolutions selected")

#     OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

#     results = {}
#     overall_start = time.perf_counter()
#     _reset_progress(req.resolutions)

#     try:
#         for name in req.resolutions:
#             cmd = build_command(name)
#             _set_current(name)
#             start = time.perf_counter()
#             proc = subprocess.run(cmd, capture_output=True, text=True)
#             elapsed = time.perf_counter() - start
#             _mark_done(name, elapsed)

#             results[name] = {
#                 "command": " ".join(cmd),
#                 "returncode": proc.returncode,
#                 "stderr_tail": "\n".join(proc.stderr.strip().splitlines()[-10:]),
#                 "elapsed_seconds": round(elapsed, 2),
#             }
#             if proc.returncode != 0:
#                 raise HTTPException(
#                     status_code=500,
#                     detail={"message": f"ffmpeg failed for {name}", "results": results},
#                 )
#     finally:
#         _finish_progress()

#     total_elapsed = round(time.perf_counter() - overall_start, 2)

#     write_master_playlist(req.resolutions)

#     return {
#         "status": "ok",
#         "results": results,
#         "master_playlist": "/output/master.m3u8",
#         "total_elapsed_seconds": total_elapsed,
#     }


# @app.get("/api/progress")
# def get_progress():
#     with _progress_lock:
#         current_elapsed = None
#         if _progress_state["current"] and _progress_state["current_start"] is not None:
#             current_elapsed = round(time.perf_counter() - _progress_state["current_start"], 2)

#         return {
#             "active": _progress_state["active"],
#             "current": _progress_state["current"],
#             "current_elapsed_seconds": current_elapsed,
#             "completed": dict(_progress_state["completed"]),
#             "order": list(_progress_state["order"]),
#         }


# # Serve generated HLS output and the frontend
# app.mount("/output", StaticFiles(directory=str(OUTPUT_DIR), check_dir=False), name="output")
# app.mount("/", StaticFiles(directory=str(SCRIPT_DIR), html=True), name="static")


# if __name__ == "__main__":
#     import uvicorn

#     OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
#     print(f"Input file expected at: {INPUT_FILE}")
#     print("Open http://localhost:8000/ in your browser")
#     uvicorn.run(app, host="0.0.0.0", port=8000)



#!/usr/bin/env python3
"""
server.py

FastAPI backend that converts input.mp4 (in the same directory) into
HLS renditions for selected resolutions, running ffmpeg per resolution.

Usage:
    pip install fastapi uvicorn
    python server.py

Then open index.html (served at http://localhost:8000/) in a browser.

Requires:
    - ffmpeg available on PATH (confirm with `ffmpeg -version`)
"""

import json
import subprocess
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

SCRIPT_DIR = Path(__file__).parent.resolve()
INPUT_FILE = SCRIPT_DIR / "input.mp4"
OUTPUT_DIR = SCRIPT_DIR / "output"
JOBS_DIR = OUTPUT_DIR / "jobs"
INDEX_FILE = JOBS_DIR / "index.json"

# Bitrate ladder: name -> (width, height, video_bitrate, maxrate, bufsize, audio_bitrate)
RESOLUTIONS = {
    "1080p": (1920, 1080, "5000k", "5350k", "7500k", "128k"),
    "720p":  (1280, 720,  "2800k", "2996k", "4200k", "128k"),
    "480p":  (854,  480,  "1400k", "1498k", "2100k", "96k"),
}

SEGMENT_TIME = 6
PRESET = "veryfast"
GOP = 48

app = FastAPI()

# Simple in-memory progress state, polled by the frontend during /api/generate.
_progress_lock = threading.Lock()
_progress_state = {
    "active": False,
    "current": None,        # resolution currently encoding, e.g. "1080p"
    "current_start": None,  # time.perf_counter() when current resolution started
    "completed": {},        # name -> elapsed_seconds for finished resolutions
    "order": [],             # resolutions in this run, in order
}


def _reset_progress(order: list[str]) -> None:
    with _progress_lock:
        _progress_state["active"] = True
        _progress_state["current"] = None
        _progress_state["current_start"] = None
        _progress_state["completed"] = {}
        _progress_state["order"] = order


def _set_current(name: str) -> None:
    with _progress_lock:
        _progress_state["current"] = name
        _progress_state["current_start"] = time.perf_counter()


def _mark_done(name: str, elapsed: float) -> None:
    with _progress_lock:
        _progress_state["completed"][name] = round(elapsed, 2)
        _progress_state["current"] = None
        _progress_state["current_start"] = None


def _finish_progress() -> None:
    with _progress_lock:
        _progress_state["active"] = False
        _progress_state["current"] = None
        _progress_state["current_start"] = None


class GenerateRequest(BaseModel):
    resolutions: list[str]


def load_jobs() -> list[dict]:
    if INDEX_FILE.exists():
        return json.loads(INDEX_FILE.read_text(encoding="utf-8"))
    return []


def save_jobs(jobs: list[dict]) -> None:
    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    INDEX_FILE.write_text(json.dumps(jobs, indent=2), encoding="utf-8")


def build_command(name: str, target_dir: Path) -> list[str]:
    width, height, video_bitrate, maxrate, bufsize, audio_bitrate = RESOLUTIONS[name]

    rendition_dir = target_dir / name
    rendition_dir.mkdir(parents=True, exist_ok=True)

    segment_pattern = str(rendition_dir / "seg_%03d.ts")
    playlist_path = str(rendition_dir / "index.m3u8")

    return [
        "ffmpeg",
        "-y",
        "-i", str(INPUT_FILE),
        "-vf", f"scale=w={width}:h={height}",
        "-c:v", "libx264",
        "-b:v", video_bitrate,
        "-maxrate", maxrate,
        "-bufsize", bufsize,
        "-preset", PRESET,
        "-g", str(GOP),
        "-keyint_min", str(GOP),
        "-sc_threshold", "0",
        "-c:a", "aac",
        "-b:a", audio_bitrate,
        "-ac", "2",
        "-f", "hls",
        "-hls_time", str(SEGMENT_TIME),
        "-hls_playlist_type", "vod",
        "-hls_flags", "independent_segments",
        "-hls_segment_filename", segment_pattern,
        playlist_path,
    ]


def write_master_playlist(target_dir: Path, names: list[str]) -> None:
    lines = ["#EXTM3U"]
    for name in names:
        _, _, _, maxrate, _, _ = RESOLUTIONS[name]
        width, height = RESOLUTIONS[name][0], RESOLUTIONS[name][1]
        bandwidth = int(maxrate.rstrip("k")) * 1000
        lines.append(f"#EXT-X-STREAM-INF:BANDWIDTH={bandwidth},RESOLUTION={width}x{height}")
        lines.append(f"{name}/index.m3u8")

    (target_dir / "master.m3u8").write_text("\n".join(lines) + "\n", encoding="utf-8")


@app.post("/api/generate")
def generate(req: GenerateRequest):
    if not INPUT_FILE.exists():
        raise HTTPException(status_code=400, detail=f"input.mp4 not found at {INPUT_FILE}")

    invalid = [r for r in req.resolutions if r not in RESOLUTIONS]
    if invalid:
        raise HTTPException(status_code=400, detail=f"Unknown resolution(s): {invalid}")

    if not req.resolutions:
        raise HTTPException(status_code=400, detail="No resolutions selected")

    timestamp = datetime.now()
    job_id = timestamp.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    job_dir = JOBS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    order = ["1080p", "720p", "480p"]
    ordered = [r for r in order if r in req.resolutions]

    results = {}
    overall_start = time.perf_counter()
    _reset_progress(ordered)

    try:
        for name in ordered:
            cmd = build_command(name, job_dir)
            _set_current(name)
            start = time.perf_counter()
            proc = subprocess.run(cmd, capture_output=True, text=True)
            elapsed = time.perf_counter() - start
            _mark_done(name, elapsed)

            results[name] = {
                "command": " ".join(cmd),
                "returncode": proc.returncode,
                "stderr_tail": "\n".join(proc.stderr.strip().splitlines()[-10:]),
                "elapsed_seconds": round(elapsed, 2),
            }
            if proc.returncode != 0:
                raise HTTPException(
                    status_code=500,
                    detail={"message": f"ffmpeg failed for {name}", "results": results},
                )
    finally:
        _finish_progress()

    total_elapsed = round(time.perf_counter() - overall_start, 2)

    write_master_playlist(job_dir, ordered)

    job_entry = {
        "id": job_id,
        "name": INPUT_FILE.stem,
        "created_at": timestamp.isoformat(),
        "resolutions": ordered,
        "total_elapsed_seconds": total_elapsed,
        "timings": {name: results[name]["elapsed_seconds"] for name in ordered},
        "master_playlist": f"/output/jobs/{job_id}/master.m3u8",
        "single_playlist": (
            f"/output/jobs/{job_id}/{ordered[0]}/index.m3u8"
            if len(ordered) == 1 else None
        ),
    }

    jobs = load_jobs()
    jobs.insert(0, job_entry)
    save_jobs(jobs)

    return {
        "status": "ok",
        "results": results,
        "job": job_entry,
        "total_elapsed_seconds": total_elapsed,
    }


@app.get("/api/jobs")
def list_jobs():
    return {"jobs": load_jobs()}


@app.get("/api/progress")
def get_progress():
    with _progress_lock:
        current_elapsed = None
        if _progress_state["current"] and _progress_state["current_start"] is not None:
            current_elapsed = round(time.perf_counter() - _progress_state["current_start"], 2)

        return {
            "active": _progress_state["active"],
            "current": _progress_state["current"],
            "current_elapsed_seconds": current_elapsed,
            "completed": dict(_progress_state["completed"]),
            "order": list(_progress_state["order"]),
        }


# Serve generated HLS output and the frontend
app.mount("/output", StaticFiles(directory=str(OUTPUT_DIR), check_dir=False), name="output")
app.mount("/", StaticFiles(directory=str(SCRIPT_DIR), html=True), name="static")


if __name__ == "__main__":
    import uvicorn

    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    print(f"Input file expected at: {INPUT_FILE}")
    print("Open http://localhost:8000/ in your browser")
    uvicorn.run(app, host="0.0.0.0", port=8000)