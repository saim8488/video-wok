import subprocess
import json
from pathlib import Path
from config import OUTPUTS_DIR, FFMPEG_EXE, VIDEO_WIDTH, VIDEO_HEIGHT, MUSIC_DEFAULT_VOLUME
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


# ── Job inputs ───────────────────────────────────────────────────────────────
# Two kinds of job reach the compositor. A Studio job built `background.mp4`
# (silent, 1080x1920) and `audio.wav` (the narration). A caption job is the
# user's own video, picture and sound together, at whatever size it was shot —
# captionjob_service writes `job.json` to say so. Everything below asks
# _inputs() which files to read instead of assuming Studio's.

def _inputs(job_id: str, duration: float | None) -> dict:
    from services import captionjob_service
    job_dir = OUTPUTS_DIR / job_id
    meta = captionjob_service.load(job_id)
    if meta and meta.get("kind") == "caption":
        src = job_dir / meta["source"]
        if not src.exists():
            raise FileNotFoundError(f"Required file missing: {src}")
        return {
            "kind":   "caption",
            "video":  src,
            "voice":  None,                        # the source's own audio, 0:a
            "canvas": (meta["width"], meta["height"]),
            "total":  float(meta["duration"]),
            # rotation is applied on decode; even dims for yuv420p
            "vf":     "scale=trunc(iw/2)*2:trunc(ih/2)*2,setsar=1",
        }
    bg, audio = job_dir / "background.mp4", job_dir / "audio.wav"
    for p in (bg, audio):
        if not p.exists():
            raise FileNotFoundError(f"Required file missing: {p}")
    return {
        "kind":   "studio",
        "video":  bg,
        "voice":  audio,
        "canvas": (VIDEO_WIDTH, VIDEO_HEIGHT),
        "total":  float(duration) + 1.5,
        "vf":     "setsar=1",
    }


def _words(job_id: str) -> list[dict]:
    ts_path = OUTPUTS_DIR / job_id / "timestamps.json"
    if not ts_path.exists():
        raise FileNotFoundError(f"Required file missing: {ts_path}")
    with open(ts_path, encoding="utf-8") as f:
        return json.load(f)


def _music(job_id: str, music: dict | None) -> dict | None:
    """The music settings to mix with, or None when there is nothing to mix."""
    if not music or not music.get("enabled", True):
        return None
    path = OUTPUTS_DIR / job_id / "music.m4a"
    if not path.exists():
        return None
    return {"path": path,
            "volume": max(0.0, min(1.5, float(music.get("volume", MUSIC_DEFAULT_VOLUME)))),
            "duck": bool(music.get("duck", True))}


def _build_cmd(inp: dict, out: Path, *, captions: str | None, music: dict | None,
               start: float = 0.0, length: float | None = None, preview: bool = False) -> list[str]:
    """One ffmpeg command for every MP4 the job exports.

    captions: an .ass file name inside the job dir to burn, or None for a clean
    copy. music: from _music(). start/length cut a window (previews).
    The narration is never touched — only the music bed moves under it:
    sidechain compression keyed on the voice pulls the bed down whenever
    someone speaks and lets it back up in the gaps.
    """
    length = inp["total"] - start if length is None else length
    seek = ["-ss", f"{start:.3f}"] if start > 0 else []
    cmd = [FFMPEG_EXE, "-y", *seek, "-i", str(inp["video"])]
    voice = "0:a"
    if inp["voice"] is not None:
        cmd += [*seek, "-i", str(inp["voice"])]
        voice = "1:a"
    if music:
        m_idx = 2 if inp["voice"] is not None else 1
        cmd += ["-stream_loop", "-1", "-i", str(music["path"])]

    vf = inp["vf"]
    if captions:
        vf += f",subtitles={captions}:fontsdir='{_filter_path(caption_service.ensure_fonts())}'"
    if preview:
        vf += ",scale=trunc(iw/4)*2:trunc(ih/4)*2"
    graph = f"[0:v]{vf}[vout]"
    amap = voice
    if music:
        fade = "" if preview else f",afade=t=out:st={max(length - 1.5, 0):.2f}:d=1.5"
        graph += (f";[{voice}]aformat=sample_rates=48000:channel_layouts=stereo,apad[vpad]"
                  f";[{m_idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
                  f"volume={music['volume']:.3f}{fade}[mus]")
        if music["duck"]:
            graph += (";[vpad]asplit=2[vmix][vkey]"
                      ";[mus][vkey]sidechaincompress=threshold=0.015:ratio=10:attack=15:release=450[bed]"
                      ";[vmix][bed]amix=inputs=2:duration=longest:normalize=0[aout]")
        else:
            graph += ";[vpad][mus]amix=inputs=2:duration=longest:normalize=0[aout]"
        amap = "[aout]"

    speed = ["-preset", "ultrafast", "-crf", "28"] if preview else ["-preset", "medium", "-crf", "20"]
    return cmd + [
        "-filter_complex", graph,
        "-map", "[vout]", "-map", amap,
        "-t", f"{length:.3f}",
        "-c:v", "libx264", *speed, "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k" if preview else "192k",
        "-movflags", "+faststart",
        str(out),
    ]


def _finish(job_id: str, out: Path, inp: dict) -> dict:
    size_mb = out.stat().st_size / (1024 * 1024)
    return {
        "path":     str(out),
        "url":      f"/outputs/{job_id}/{out.name}",
        "size_mb":  round(size_mb, 2),
        "duration": round(inp["total"], 2),
        "width":    inp["canvas"][0],
        "height":   inp["canvas"][1],
    }


def _render(job_id: str, cmd: list[str], total: float, msg: str) -> None:
    from services import progress_service
    progress_service.report(job_id, "render", 0, msg)
    # cwd=job_dir so .ass files are referenced by bare name — avoids the
    # drive-colon escaping mess inside the filter graph.
    run_ffmpeg_with_progress(
        cmd, total_seconds=total,
        on_pct=lambda p: progress_service.report(job_id, "render", p, msg),
        cwd=str(OUTPUTS_DIR / job_id),
    )
    progress_service.clear(job_id)


def compose_final(job_id: str, caption_style: str, duration: float, caption_options: dict | None = None,
                  music: dict | None = None) -> dict:
    """
    The finished video: picture + sound (+ music bed) with captions burned in.
    Returns: { final_path, final_url, size_mb, duration, width, height }
    """
    job_dir = OUTPUTS_DIR / job_id
    inp = _inputs(job_id, duration)
    caption_service.build_ass(_words(job_id), caption_style, job_dir / "captions.ass",
                              options=caption_options, canvas=inp["canvas"])
    final = job_dir / "final.mp4"
    _render(job_id, _build_cmd(inp, final, captions="captions.ass", music=_music(job_id, music)),
            inp["total"], "Burning captions into your video…")
    r = _finish(job_id, final, inp)
    return {**r, "final_path": r["path"], "final_url": r["url"]}


def compose_clean(job_id: str, duration: float, music: dict | None = None) -> dict:
    """The same video with no captions — for adding captions elsewhere."""
    inp = _inputs(job_id, duration)
    mix = _music(job_id, music)
    if inp["kind"] == "caption" and not mix:
        # Nothing to change: the clean version IS the upload.
        return _finish(job_id, inp["video"], inp)
    out = OUTPUTS_DIR / job_id / "clean.mp4"
    _render(job_id, _build_cmd(inp, out, captions=None, music=mix),
            inp["total"], "Rendering the video without captions…")
    return _finish(job_id, out, inp)


def compose_overlay(job_id: str, caption_style: str, duration: float,
                    caption_options: dict | None = None) -> dict:
    """Captions alone on a transparent frame: ProRes 4444 with alpha, in a .mov.

    Goes on a track above the video in Premiere, Resolve, Final Cut or CapCut.
    Same size and length as the video, so the two line up when both start at 0.
    """
    job_dir = OUTPUTS_DIR / job_id
    inp = _inputs(job_id, duration)
    caption_service.build_ass(_words(job_id), caption_style, job_dir / "captions.ass",
                              options=caption_options, canvas=inp["canvas"])
    out = job_dir / "captions_overlay.mov"
    w, h = inp["canvas"]
    fonts = _filter_path(caption_service.ensure_fonts())
    _render(job_id, [
        FFMPEG_EXE, "-y",
        "-f", "lavfi", "-i", f"color=c=black@0.0:s={w}x{h}:r=30:d={inp['total']:.3f},format=rgba",
        # alpha=1: without it libass draws the text but leaves alpha at 0
        "-vf", f"subtitles=captions.ass:alpha=1:fontsdir='{fonts}'",
        "-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le",
        "-alpha_bits", "16", "-vendor", "apl0",
        str(out),
    ], inp["total"], "Rendering transparent captions…")
    return _finish(job_id, out, inp)


PREVIEW_SECONDS = 6.0


def compose_preview(job_id: str, caption_style: str, duration: float, caption_options: dict | None = None,
                    music: dict | None = None, at: float | None = None) -> dict:
    """A few seconds of the real render, small and fast, to judge a style by.

    Real libass on the real footage: the style cards' loops show a style, this
    shows the user's own video in it. Starts at `at`, or just before the first word.
    """
    job_dir = OUTPUTS_DIR / job_id
    inp = _inputs(job_id, duration)
    words = _words(job_id)
    if at is None:
        at = max(0.0, (words[0]["start"] - 0.3) if words else 0.0)
    at = max(0.0, min(at, max(inp["total"] - 1.0, 0.0)))
    length = min(PREVIEW_SECONDS, inp["total"] - at)

    # The cut resets timestamps to 0, so the preview gets its own shifted .ass
    shifted = [{**w, "start": w["start"] - at, "end": w["end"] - at}
               for w in words if w["end"] > at and w["start"] < at + length]
    caption_service.build_ass(shifted, caption_style, job_dir / "preview.ass",
                              options=caption_options, canvas=inp["canvas"])
    out = job_dir / "preview.mp4"
    cmd = _build_cmd(inp, out, captions="preview.ass", music=_music(job_id, music),
                     start=at, length=length, preview=True)
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       cwd=str(job_dir))
    if r.returncode != 0:
        raise RuntimeError(f"FFmpeg error:\n{r.stderr[-3000:]}")
    return {"url": f"/outputs/{job_id}/preview.mp4", "at": round(at, 2), "seconds": round(length, 2)}


CAPTION_FORMATS = ("srt", "vtt", "ass", "json")


def export_captions(job_id: str, fmt: str, caption_style: str = "hormozi",
                    caption_options: dict | None = None, duration: float | None = None) -> tuple[str, str]:
    """(text, media type) of a caption file. SRT/VTT are plain phrases for
    platforms and editors; ASS keeps the chosen style; JSON has per-word times."""
    if fmt not in CAPTION_FORMATS:
        raise ValueError(f"Unknown caption format: {fmt}")
    words = _words(job_id)
    upper = bool((caption_options or {}).get("uppercase", False))
    if fmt == "srt":
        return caption_service.build_srt(words, upper), "application/x-subrip"
    if fmt == "vtt":
        return caption_service.build_vtt(words, upper), "text/vtt"
    if fmt == "json":
        return json.dumps(words, indent=2, ensure_ascii=False), "application/json"
    inp = _inputs(job_id, duration if duration is not None else (words[-1]["end"] if words else 0.0))
    path = OUTPUTS_DIR / job_id / "captions_export.ass"
    caption_service.build_ass(words, caption_style, path, options=caption_options, canvas=inp["canvas"])
    return path.read_text(encoding="utf-8"), "text/x-ssa"
