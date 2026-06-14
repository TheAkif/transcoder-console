#!/usr/bin/env python3
"""
generate_hls.py

Reads input.mp4 from the same directory as this script and converts it
to a single 720p HLS rendition (.m3u8 + .ts segments).

Usage:
    python generate_hls.py

Requires:
    - ffmpeg available on PATH (confirm with `ffmpeg -version`)

Output:
    output/720p/index.m3u8
    output/720p/seg_000.ts, seg_001.ts, ...
"""

import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent.resolve()
INPUT_FILE = SCRIPT_DIR / "input.mp4"
OUTPUT_DIR = SCRIPT_DIR / "output" / "720p"

WIDTH = 1280
HEIGHT = 720
VIDEO_BITRATE = "2800k"
MAXRATE = "2996k"
BUFSIZE = "4200k"
AUDIO_BITRATE = "128k"
SEGMENT_TIME = 6
PRESET = "veryfast"
GOP = 48


def main() -> None:
    if not INPUT_FILE.exists():
        sys.exit(f"ERROR: input file not found: {INPUT_FILE}")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    segment_pattern = str(OUTPUT_DIR / "seg_%03d.ts")
    playlist_path = str(OUTPUT_DIR / "index.m3u8")

    cmd = [
        "ffmpeg",
        "-y",
        "-i", str(INPUT_FILE),
        "-vf", f"scale=w={WIDTH}:h={HEIGHT}",
        "-c:v", "libx264",
        "-b:v", VIDEO_BITRATE,
        "-maxrate", MAXRATE,
        "-bufsize", BUFSIZE,
        "-preset", PRESET,
        "-g", str(GOP),
        "-keyint_min", str(GOP),
        "-sc_threshold", "0",
        "-c:a", "aac",
        "-b:a", AUDIO_BITRATE,
        "-ac", "2",
        "-f", "hls",
        "-hls_time", str(SEGMENT_TIME),
        "-hls_playlist_type", "vod",
        "-hls_flags", "independent_segments",
        "-hls_segment_filename", segment_pattern,
        playlist_path,
    ]

    print("Running command:")
    print(" ".join(cmd))
    print()

    result = subprocess.run(cmd)
    if result.returncode != 0:
        sys.exit(f"ERROR: ffmpeg failed (exit code {result.returncode})")

    print(f"\nDone. Output written to: {OUTPUT_DIR}")


if __name__ == "__main__":
    main()