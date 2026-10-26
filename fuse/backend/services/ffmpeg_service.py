import subprocess
import json
from config import OUTPUTS_DIR, FFMPEG_EXE
from services import caption_service


def _filter_path(path) -> str:
    """Escape a Windows path for use inside an ffmpeg filter option value."""
    return str(path).replace("\\", "/").replace(":", "\\:")


def run_ffmpeg_with_progress(cmd: list[str], total_seconds: float, on_pct, cwd: str | None = None) -> None:
    """Run ffmpeg with `-progress pipe:1`, calling on_pct(percent) as it encodes.

    cmd must NOT already contain -progress. stderr goes to a temp file, NOT a
    pipe — reading only stdout while ffmpeg fills a stderr pipe buffer
    deadlocks both processes once the buffer is full.
    """
    import tempfile
    full = cmd[:1] + ["-progress", "pipe:1", "-nostats"] + cmd[1:]
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as errf:
        proc = subprocess.Popen(
            full, stdout=subprocess.PIPE, stderr=errf,
            text=True, encoding="utf-8", errors="replace", cwd=cwd,
        )
        for line in proc.stdout:
            line = line.strip()
            if line.startswith("out_time_ms=") and total_seconds > 0:
                try:
                    secs = int(line.split("=", 1)[1]) / 1_000_000
                    on_pct(min(100.0, secs / total_seconds * 100))
                except ValueError:
                    pass
        proc.wait()
        if proc.returncode != 0:
            errf.seek(0)
            raise RuntimeError(f"FFmpeg error:\n{errf.read()[-3000:]}")


def compose_final(job_id: str, caption_style: str, duration: float, caption_options: dict | None = None) -> dict:
    """
    Combine background video + audio + ASS captions into the final 9:16 MP4.
    Returns: { final_path, final_url }
    """
    job_dir = OUTPUTS_DIR / job_id
    bg_path  = job_dir / "background.mp4"
    audio    = job_dir / "audio.wav"
    ts_path  = job_dir / "timestamps.json"
    ass_path = job_dir / "captions.ass"
    final    = job_dir / "final.mp4"

    # Validate inputs
    for p in [bg_path, audio, ts_path]:
        if not p.exists():
            raise FileNotFoundError(f"Required file missing: {p}")

    with open(ts_path) as f:
        words = json.load(f)

    caption_service.build_ass(words, caption_style, ass_path, options=caption_options)
    fonts_dir = caption_service.ensure_fonts()

    # Run with cwd=job_dir so the .ass file can be referenced by bare name —
    # avoids the drive-colon escaping mess inside the filter graph.
    caption_filter = f"subtitles=captions.ass:fontsdir='{_filter_path(fonts_dir)}'"
    total_duration = duration + 1.5

    from services import progress_service
    progress_service.report(job_id, "render", 0, "Compositing audio + captions + background…")
    run_ffmpeg_with_progress(
        [
            FFMPEG_EXE, "-y",
            "-i", str(bg_path),
            "-i", str(audio),
            "-map", "0:v",
            "-map", "1:a",
            "-vf", caption_filter,
            "-t", str(total_duration),
            "-c:v", "libx264",
            "-c:a", "aac",
            "-pix_fmt", "yuv420p",
            str(final),
        ],
        total_seconds=total_duration,
        on_pct=lambda p: progress_service.report(job_id, "render", p, "Compositing audio + captions + background…"),
        cwd=str(job_dir),
    )
    progress_service.clear(job_id)

    size_mb = final.stat().st_size / (1024 * 1024)

    return {
        "final_path": str(final),
        "final_url":  f"/outputs/{job_id}/final.mp4",
        "size_mb":    round(size_mb, 2),
        "duration":   round(total_duration, 2),
    }
