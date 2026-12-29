#!/usr/bin/env python3
"""Assemble the demo video from captured frames plus one narration track.

Frames are PNGs in a shot list JSON:

    [{"image": "frames/01-shoebox.png", "seconds": 8, "caption": "Twelve receipts, one shoebox"},
     ...]

Each frame is scaled and letterboxed to 1080p, a caption band is drawn at the bottom when a caption
is present, and the narration audio is muxed over the whole thing. Nothing here fakes app output:
the frames are screenshots of the real running app.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

W, H = 1920, 1080
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def fit(image_path: str, out_path: str, caption: str | None) -> None:
    img = Image.open(image_path).convert("RGB")
    scale = min(W / img.width, H / img.height)
    img = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS)
    canvas = Image.new("RGB", (W, H), "#111111")
    canvas.paste(img, ((W - img.width) // 2, (H - img.height) // 2))
    if caption:
        draw = ImageDraw.Draw(canvas, "RGBA")
        band = 96
        draw.rectangle([(0, H - band), (W, H)], fill=(17, 17, 17, 225))
        font = ImageFont.truetype(FONT, 40) if os.path.exists(FONT) else ImageFont.load_default()
        draw.text((60, H - band + 26), caption, font=font, fill=(245, 245, 245))
    canvas.save(out_path)


def build(shot_list: str, narration: str, out: str, workdir: str) -> str:
    shots = json.load(open(shot_list))
    os.makedirs(workdir, exist_ok=True)
    lines = []
    for i, shot in enumerate(shots, 1):
        frame = os.path.join(workdir, f"{i:02d}.png")
        fit(shot["image"], frame, shot.get("caption"))
        lines.append(f"file '{os.path.abspath(frame)}'")
        lines.append(f"duration {shot['seconds']}")
    if shots:
        lines.append(f"file '{os.path.abspath(os.path.join(workdir, f'{len(shots):02d}.png'))}'")
    concat = os.path.join(workdir, "concat.txt")
    open(concat, "w").write("\n".join(lines) + "\n")

    cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat]
    if narration and os.path.exists(narration):
        cmd += ["-i", narration, "-c:a", "aac", "-b:a", "160k", "-shortest"]
    cmd += ["-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-preset", "medium",
            "-crf", "20", "-movflags", "+faststart", out]
    subprocess.run(cmd, check=True)
    return out


if __name__ == "__main__":
    if len(sys.argv) < 4:
        print("usage: make_video.py shots.json narration.m4a out.mp4 [workdir]")
        raise SystemExit(2)
    workdir = sys.argv[4] if len(sys.argv) > 4 else "/tmp/belegbuch-frames"
    print(build(sys.argv[1], sys.argv[2], sys.argv[3], workdir))
