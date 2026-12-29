#!/usr/bin/env python3
"""Build the demo video: one segment per shot (frame + its narration clip), then concatenate.

    python tools/build_demo.py shots.json out.mp4

shots.json:
    [{"image": "frames/01.png", "audio": "/downloads/clip1.wav", "caption": "...", "pad": 0.6}, ...]

`pad` adds silence at the end of a segment so a frame does not cut off the moment the voice stops.
Segments are muxed individually so a longer clip simply holds its frame longer; nothing drifts.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile

from make_video import fit


def duration(path: str) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", path], capture_output=True, text=True, check=True)
    return float(out.stdout.strip())


def segment(image: str, audio: str | None, caption: str | None, out: str, workdir: str,
            pad: float = 0.6) -> float:
    frame = os.path.join(workdir, os.path.basename(out) + ".png")
    fit(image, frame, caption)
    if audio:
        length = duration(audio) + pad
        subprocess.run(["ffmpeg", "-y", "-loop", "1", "-i", frame, "-i", audio,
                        "-af", f"apad=pad_dur={pad}", "-t", f"{length:.3f}",
                        "-c:v", "libx264", "-preset", "medium", "-crf", "20",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
                        "-r", "30", out], check=True, capture_output=True)
        return length
    length = 4.0
    subprocess.run(["ffmpeg", "-y", "-loop", "1", "-i", frame, "-t", f"{length}",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "20",
                    "-pix_fmt", "yuv420p", "-r", "30", out], check=True, capture_output=True)
    return length


def build(shot_list: str, out: str) -> str:
    shots = json.load(open(shot_list))
    with tempfile.TemporaryDirectory() as workdir:
        parts, total = [], 0.0
        for i, shot in enumerate(shots, 1):
            part = os.path.join(workdir, f"seg{i:02d}.mp4")
            total += segment(shot["image"], shot.get("audio"), shot.get("caption"), part,
                             workdir, shot.get("pad", 0.6))
            parts.append(part)
        concat = os.path.join(workdir, "parts.txt")
        open(concat, "w").write("\n".join(f"file '{p}'" for p in parts) + "\n")
        subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat,
                        "-c", "copy", "-movflags", "+faststart", out], check=True,
                       capture_output=True)
    print(f"{out}: {total:.1f}s across {len(shots)} shots")
    return out


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("usage: build_demo.py shots.json out.mp4")
        raise SystemExit(2)
    build(sys.argv[1], sys.argv[2])
