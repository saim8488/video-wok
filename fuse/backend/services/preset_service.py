import re
import subprocess
import json
from pathlib import Path
from config import PRESETS_DIR, OUTPUTS_DIR, FFMPEG_EXE

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm"}
THUMBS_DIRNAME = ".thumbs"   # cached poster frames, generated on first request


def _count_clips(cat_dir: Path) -> int:
    return sum(1 for p in cat_dir.iterdir() if p.suffix.lower() in VIDEO_EXTS)


def _category_dir(category: str) -> Path:
    """Resolve a category name to its folder, rejecting anything outside presets."""
    cat_dir = (PRESETS_DIR / category).resolve()
    if not cat_dir.is_dir() or cat_dir.parent != PRESETS_DIR.resolve():
        raise ValueError(f"Unknown category: {category}")
    return cat_dir


def list_categories() -> list[dict]:
    """Return every folder inside assets/presets/ as a category — no hardcoded list.

    Any folder the user drops in becomes selectable; empty folders are shown
    (greyed out in the UI) so it's obvious where clips belong. Available
    categories sort first.
    """
    categories = []
    for cat_dir in sorted(PRESETS_DIR.iterdir()):
        if not cat_dir.is_dir():
            continue
        clip_count = _count_clips(cat_dir)
        # A real poster frame from the first clip beats an emoji on the card
        thumb = None
        if clip_count:
            first = next((p for p in sorted(cat_dir.iterdir()) if p.suffix.lower() in VIDEO_EXTS), None)
            if first:
                t = _ensure_thumbnail(first)
                if t:
                    thumb = f"/assets/presets/{cat_dir.name}/{THUMBS_DIRNAME}/{t.name}"
        categories.append({
            "id":         cat_dir.name,
            "name":       cat_dir.name.replace("_", " ").replace("-", " ").title(),
            "clip_count": clip_count,
            "available":  clip_count > 0,
            "thumb_url":  thumb,
        })
    return sorted(categories, key=lambda c: (not c["available"], c["name"]))


def list_clips(category: str) -> list[str]:
    """Return all video clip paths for a given category."""
    cat_dir = _category_dir(category)
    return [str(p) for p in sorted(cat_dir.iterdir()) if p.suffix.lower() in VIDEO_EXTS]


def _probe_duration(path: Path) -> float | None:
    """Read a clip's duration by parsing ffmpeg's stderr (no ffprobe in the env)."""
    result = subprocess.run(
        [FFMPEG_EXE, "-hide_banner", "-i", str(path)],
        capture_output=True, text=True,
    )
    m = re.search(r"Duration:\s*(\d+):(\d\d):(\d\d(?:\.\d+)?)", result.stderr)
    if not m:
        return None
    h, mnt, s = int(m.group(1)), int(m.group(2)), float(m.group(3))
    return round(h * 3600 + mnt * 60 + s, 2)


def _ensure_thumbnail(clip: Path) -> Path | None:
    """Extract (once) and cache a 9:16 poster frame beside the clip."""
    thumbs_dir = clip.parent / THUMBS_DIRNAME
    thumbs_dir.mkdir(exist_ok=True)
    thumb = thumbs_dir / f"{clip.stem}.jpg"
    if thumb.exists():
        return thumb

    # Grab a frame at 1s; fall back to the first frame for very short clips
    for seek in ("1", "0"):
        result = subprocess.run([
            FFMPEG_EXE, "-y", "-ss", seek, "-i", str(clip),
            "-frames:v", "1",
            "-vf", "scale=270:480:force_original_aspect_ratio=increase,crop=270:480",
            "-q:v", "4",
            str(thumb),
        ], capture_output=True)
        if result.returncode == 0 and thumb.exists() and thumb.stat().st_size > 0:
            return thumb
    return None


def list_clips_meta(category: str) -> list[dict]:
    """Return clip metadata (name, urls, duration) for the frontend clip browser."""
    cat_dir = _category_dir(category)
    clips = []
    for p in sorted(cat_dir.iterdir()):
        if p.suffix.lower() not in VIDEO_EXTS:
            continue
        thumb = _ensure_thumbnail(p)
        clips.append({
            "id":        p.name,
            "name":      p.stem.replace("_", " ").replace("-", " ").title(),
            "url":       f"/assets/presets/{cat_dir.name}/{p.name}",
            "thumb_url": f"/assets/presets/{cat_dir.name}/{THUMBS_DIRNAME}/{thumb.name}" if thumb else None,
            "duration":  _probe_duration(p),
        })
    return clips


def _resolve_clip(category: str, clip: str) -> Path:
    """Resolve a clip filename inside a category, rejecting path escapes."""
    cat_dir = _category_dir(category)
    clip_path = (cat_dir / clip).resolve()
    if clip_path.parent != cat_dir or not clip_path.exists() or clip_path.suffix.lower() not in VIDEO_EXTS:
        raise ValueError(f"Unknown clip: {clip}")
    return clip_path


def build_stitched(category: str, job_id: str, clip: str | None = None) -> Path:
    """
    Concatenate a category's clips (or just `clip`) into one stream-copied file.

    Shared by the preset background and the split-screen layout in
    image_service — both need "the gameplay footage as a single input" before
    they scale it into place. Stream copy, so this is fast.
    """
    if clip:
        clips = [str(_resolve_clip(category, clip))]
    else:
        clips = list_clips(category)
    if not clips:
        raise ValueError(f"No clips found in category: {category}")

    job_dir = OUTPUTS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    concat_file = job_dir / "concat.txt"
    stitched    = job_dir / "stitched.mp4"

    # Write concat list (forward slashes — the concat demuxer parses these reliably)
    with open(concat_file, "w") as f:
        for c in clips:
            f.write(f"file '{c.replace(chr(92), '/')}'\n")

    subprocess.run([
        FFMPEG_EXE, "-y",
        "-f", "concat", "-safe", "0",
        "-i", str(concat_file),
        "-c", "copy",
        str(stitched),
    ], check=True, capture_output=True)
    return stitched


def stitch_preset(category: str, duration: float, job_id: str, clip: str | None = None) -> dict:
    """
    Build the background: loop/trim to fill duration, scale to 9:16.
    With `clip` set, only that clip is used; otherwise all clips in the
    category are concatenated ("surprise me").
    Returns: { background_path, background_url }
    """
    job_dir = OUTPUTS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    background = job_dir / "background.mp4"

    from services import ffmpeg_service, progress_service
    progress_service.report(job_id, "background", 0, "Preparing clips…")

    stitched = build_stitched(category, job_id, clip)

    # Loop + trim to audio duration + scale to 9:16 (re-encode — the slow part)
    total = duration + 1.5
    ffmpeg_service.run_ffmpeg_with_progress([
        FFMPEG_EXE, "-y",
        "-stream_loop", "-1",
        "-i", str(stitched),
        "-t", str(total),
        "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920",
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        str(background),
    ], total_seconds=total,
       on_pct=lambda p: progress_service.report(job_id, "background", p, "Scaling background to 9:16…"))
    progress_service.clear(job_id)

    return {
        "background_path": str(background),
        "background_url":  f"/outputs/{job_id}/background.mp4",
    }
