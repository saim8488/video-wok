"""Turn a template's frames into a video file.

Pillow generates RGBA frames; ffmpeg encodes them. Frames go over a pipe as
raw video rather than through a directory of PNGs — a 6-second beat is 180
files that exist only to be deleted, and the pipe is measurably faster.

**stderr goes to a temp file, never a pipe.** `ffmpeg_service` learned this the
expensive way: reading one stream while ffmpeg fills the other's buffer
deadlocks both processes. That applies here too, with stdin in the mix as well,
so the same pattern is repeated rather than reinvented.
"""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path
from typing import Callable, Iterator

from PIL import Image

from config import FFMPEG_EXE
from brand.canvas import Canvas


def frames(template, canvas: Canvas, duration: float) -> Iterator[Image.Image]:
    """Every frame of a beat, in order.

    Time is derived from the frame index and the canvas fps, so a beat renders
    identically at 30fps, at 60fps and at preview size — templates never see a
    frame number.
    """
    total = max(1, round(duration * canvas.fps))
    for i in range(total):
        yield template.frame(i / canvas.fps)


def still(template, at: float) -> Image.Image:
    """One frame, for contact sheets and option previews."""
    return template.frame(at)


def encode(
    source: Iterator[Image.Image],
    canvas: Canvas,
    out_path: Path,
    *,
    crf: int = 18,
    preset: str = "medium",
    on_frame: Callable[[int], None] | None = None,
) -> Path:
    """Encode an iterator of RGBA frames to H.264.

    The alpha channel is dropped here: a beat is composited over its backdrop
    during layout, so what leaves this function is already flat. Beats that
    need to overlay *other* video keep their alpha and go out as a PNG
    sequence instead — that path belongs to the compositor, not here.
    """
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        FFMPEG_EXE, "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{canvas.width}x{canvas.height}",
        "-r", str(canvas.fps),
        "-i", "pipe:0",
        "-an",
        "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        str(out_path),
    ]

    with tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as errf:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=errf)
        count = 0
        try:
            for img in source:
                if img.size != canvas.size:
                    img = img.resize(canvas.size, Image.LANCZOS)
                proc.stdin.write(img.convert("RGB").tobytes())
                count += 1
                if on_frame:
                    on_frame(count)
        except BrokenPipeError:
            pass                      # ffmpeg died; the real error is in errf
        finally:
            if proc.stdin:
                proc.stdin.close()
        proc.wait()
        if proc.returncode != 0:
            errf.seek(0)
            raise RuntimeError(f"FFmpeg error encoding {out_path.name}:\n{errf.read()[-3000:]}")

    return out_path


def render_beat(template, canvas: Canvas, duration: float, out_path: Path, **kwargs) -> Path:
    """Convenience: build a template's frames and encode them in one call."""
    return encode(frames(template, canvas, duration), canvas, out_path, **kwargs)
