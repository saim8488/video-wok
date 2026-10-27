"""The user's own media: photos and clips as a Studio background, plus probing.

A background built from uploads is the same artifact every other source makes —
`background.mp4`, 1080x1920, at least narration + 1.5s long — so captions and
render need no changes. Uploads live under the job, in `media/`, with an
`index.json` that keeps their order and what probing found, so a page reload
gets the same list back without re-reading every file.

Images go through Pillow before ffmpeg ever sees them: ffmpeg ignores EXIF
orientation, so a portrait phone photo would otherwise come out on its side.
"""
import json
import math
import shutil
import subprocess
import uuid
from pathlib import Path

from config import OUTPUTS_DIR, FFMPEG_EXE, VIDEO_WIDTH, VIDEO_HEIGHT

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}
VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi"}
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".opus", ".flac"}

IMAGE_MIN_SECONDS  = 2.0    # an auto-timed photo never flashes by faster than this
IMAGE_DEFAULT_SECS = 4.0    # when the clips alone already cover the narration
FITS = ("cover", "blur")    # crop to fill | whole frame over a blurred copy of itself


# ── Probing ──────────────────────────────────────────────────────────────────

def probe(path: Path) -> dict:
    """{ duration, has_video, has_audio, video_codec, audio_codec } via PyAV."""
    import av
    info = {"duration": None, "has_video": False, "has_audio": False,
            "video_codec": None, "audio_codec": None}
    with av.open(str(path)) as c:
        v = next((s for s in c.streams if s.type == "video"), None)
        a = next((s for s in c.streams if s.type == "audio"), None)
        if c.duration:
            info["duration"] = c.duration / av.time_base
        elif v is not None and v.duration and v.time_base:
            info["duration"] = float(v.duration * v.time_base)
        if v is not None:
            info["has_video"], info["video_codec"] = True, v.codec_context.name
        if a is not None:
            info["has_audio"], info["audio_codec"] = True, a.codec_context.name
    if info["duration"] is not None:
        info["duration"] = round(info["duration"], 3)
    return info


def poster(src: Path, dst: Path, at: float = 0.5, thumb_width: int | None = 360) -> tuple[int, int]:
    """Write a poster frame of a video and return the video's DISPLAY size.

    The size is read from the decoded frame rather than the stream header:
    ffmpeg applies a phone clip's rotation flag when decoding, so a portrait
    video stored as 1920x1080 comes back 1080x1920 — which is the size the
    captions have to be laid out for.
    """
    from PIL import Image
    full = dst.with_suffix(".full.jpg")
    for seek in (at, 0.0):
        r = subprocess.run([FFMPEG_EXE, "-y", "-ss", f"{seek:.3f}", "-i", str(src),
                            "-frames:v", "1", "-q:v", "3", str(full)],
                           capture_output=True, text=True)
        if r.returncode == 0 and full.exists():
            break
    else:
        raise ValueError("Could not read a frame from that video.")
    with Image.open(full) as im:
        size = im.size
        if thumb_width:
            im.thumbnail((thumb_width, thumb_width * 2))
        im.convert("RGB").save(dst, quality=85)
    full.unlink(missing_ok=True)
    return size


def kind_of(filename: str) -> str | None:
    ext = Path(filename).suffix.lower()
    if ext in IMAGE_EXTS:
        return "image"
    if ext in VIDEO_EXTS:
        return "video"
    if ext in AUDIO_EXTS:
        return "audio"
    return None


def unsupported_message(filename: str, wanted: str) -> str:
    ext = Path(filename).suffix.lower() or "(no extension)"
    if ext in {".heic", ".heif"}:
        return f"“{filename}” is a HEIC photo, which isn't supported yet. Export it as JPG and try again."
    return f"“{filename}” isn't a supported {wanted} file ({ext})."


# ── Background uploads ───────────────────────────────────────────────────────

def _media_dir(job_id: str) -> Path:
    d = OUTPUTS_DIR / job_id / "media"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _read_index(job_id: str) -> list[dict]:
    p = _media_dir(job_id) / "index.json"
    if not p.exists():
        return []
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []


def _write_index(job_id: str, items: list[dict]) -> None:
    (_media_dir(job_id) / "index.json").write_text(json.dumps(items, indent=2), encoding="utf-8")


def _public(job_id: str, item: dict) -> dict:
    base = f"/outputs/{job_id}/media"
    return {**item, "url": f"{base}/{item['file']}", "thumb_url": f"{base}/{item['id']}.thumb.jpg"}


def list_media(job_id: str) -> list[dict]:
    return [_public(job_id, i) for i in _read_index(job_id)]


def add_media(job_id: str, tmp_path: Path, filename: str) -> dict:
    """Store one uploaded photo or clip for this job's background."""
    from PIL import Image, ImageOps

    kind = kind_of(filename)
    if kind not in ("image", "video"):
        raise ValueError(unsupported_message(filename, "photo or video"))

    d = _media_dir(job_id)
    item_id = uuid.uuid4().hex[:10]
    thumb = d / f"{item_id}.thumb.jpg"

    if kind == "image":
        # Normalise once: upright (EXIF), RGB, PNG — every later step reads this
        try:
            with Image.open(tmp_path) as im:
                im = ImageOps.exif_transpose(im).convert("RGB")
                file = f"{item_id}.png"
                im.save(d / file)
                w, h = im.size
                im.thumbnail((360, 720))
                im.save(thumb, quality=85)
        except Exception as e:
            raise ValueError(f"Could not open “{filename}” as an image ({e}).")
        item = {"id": item_id, "kind": "image", "name": filename, "file": file,
                "width": w, "height": h, "duration": None}
    else:
        ext = Path(filename).suffix.lower()
        file = f"{item_id}{ext}"
        dst = d / file
        shutil.move(str(tmp_path), dst)   # temp dir may be on another drive
        try:
            info = probe(dst)
            if not info["has_video"]:
                raise ValueError(f"“{filename}” has no video track.")
            w, h = poster(dst, thumb, at=min(0.5, (info["duration"] or 1) / 2))
        except ValueError:
            dst.unlink(missing_ok=True)
            raise
        except Exception as e:
            dst.unlink(missing_ok=True)
            raise ValueError(f"Could not read “{filename}” as a video ({e}).")
        item = {"id": item_id, "kind": "video", "name": filename, "file": file,
                "width": w, "height": h, "duration": info["duration"]}

    items = _read_index(job_id)
    items.append(item)
    _write_index(job_id, items)
    return _public(job_id, item)


def remove_media(job_id: str, item_id: str) -> list[dict]:
    items = _read_index(job_id)
    keep = [i for i in items if i["id"] != item_id]
    if len(keep) == len(items):
        raise FileNotFoundError(f"No uploaded media with id {item_id}")
    d = _media_dir(job_id)
    for i in items:
        if i["id"] == item_id:
            (d / i["file"]).unlink(missing_ok=True)
            (d / f"{item_id}.thumb.jpg").unlink(missing_ok=True)
    _write_index(job_id, keep)
    return list_media(job_id)


def plan(items: list[dict], total: float) -> list[float]:
    """Seconds each item is on screen, in order.

    Clips play their own length (or less, when `seconds` trims them). Photos
    with no `seconds` share whatever the clips leave of the narration, never
    less than IMAGE_MIN_SECONDS. If the sequence still comes up short of the
    narration it loops — the caller reports that rather than hiding it.
    """
    fixed, auto = 0.0, 0
    for it in items:
        if it["kind"] == "video":
            fixed += min(it.get("seconds") or it["duration"] or 0, it["duration"] or 0)
        elif it.get("seconds"):
            fixed += it["seconds"]
        else:
            auto += 1
    share = IMAGE_DEFAULT_SECS
    if auto:
        left = total - fixed
        share = max(IMAGE_MIN_SECONDS, left / auto) if left > 0 else IMAGE_DEFAULT_SECS
    out = []
    for it in items:
        if it["kind"] == "video":
            dur = it["duration"] or 0
            out.append(min(it.get("seconds") or dur, dur))
        else:
            out.append(float(it.get("seconds") or share))
    return [round(max(0.5, s), 3) for s in out]


def _fit_chain(fit: str, w: int = VIDEO_WIDTH, h: int = VIDEO_HEIGHT) -> str:
    """filter_complex body taking [0:v] to [out] at w x h."""
    if fit == "blur":
        # Blur at quarter size, then scale up: same look, a fraction of the cost
        return (
            f"[0:v]split=2[a][b];"
            f"[a]scale={w // 4}:{h // 4}:force_original_aspect_ratio=increase,"
            f"crop={w // 4}:{h // 4},boxblur=12:2,eq=brightness=-0.06,scale={w}:{h}[bg];"
            f"[b]scale={w}:{h}:force_original_aspect_ratio=decrease[fg];"
            f"[bg][fg]overlay=(W-w)/2:(H-h)/2,fps=30,setsar=1,format=yuv420p[out]"
        )
    return (f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,"
            f"crop={w}:{h},fps=30,setsar=1,format=yuv420p[out]")


def _blur_still(src: Path, dst: Path) -> Path:
    """A photo laid whole over a blurred, cropped copy of itself, at 9:16."""
    from PIL import Image, ImageFilter, ImageEnhance
    with Image.open(src) as im:
        im = im.convert("RGB")
        W, H = VIDEO_WIDTH, VIDEO_HEIGHT
        k = max(W / im.width, H / im.height)
        bg = im.resize((math.ceil(im.width * k), math.ceil(im.height * k)))
        left, top = (bg.width - W) // 2, (bg.height - H) // 2
        bg = bg.crop((left, top, left + W, top + H)).filter(ImageFilter.GaussianBlur(40))
        bg = ImageEnhance.Brightness(bg).enhance(0.9)
        k = min(W / im.width, H / im.height)
        fg = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
        bg.paste(fg, ((W - fg.width) // 2, (H - fg.height) // 2))
        bg.save(dst)
    return dst


def build_background(job_id: str, duration: float, order: list[dict],
                     fit: str = "cover", ken_burns: bool = True) -> dict:
    """Turn the chosen uploads, in order, into the job's background.mp4.

    order: [{ id, seconds? }] — ids from list_media(). Each item becomes a
    normalised 1080x1920/30fps segment, the segments are joined by stream copy,
    and the join is looped/trimmed to narration + 1.5s like every other source.
    """
    from services import ffmpeg_service, progress_service
    from services.image_service import _segment_filter, _segment_inputs

    if fit not in FITS:
        raise ValueError(f"Unknown fit: {fit}")
    if not order:
        raise ValueError("Add at least one photo or clip.")
    index = {i["id"]: i for i in _read_index(job_id)}
    items = []
    for o in order:
        if o["id"] not in index:
            raise ValueError("One of the selected files is no longer uploaded — refresh and try again.")
        items.append({**index[o["id"]], "seconds": o.get("seconds")})

    total = duration + 1.5
    seconds = plan(items, total)
    job_dir = OUTPUTS_DIR / job_id
    d = _media_dir(job_id)
    work = d / "segments"
    work.mkdir(exist_ok=True)
    for old in work.glob("*"):
        old.unlink()

    n = len(items)
    segs = []
    for i, (it, secs) in enumerate(zip(items, seconds)):
        progress_service.report(job_id, "background", i / n * 90, f"Preparing {i + 1} of {n}: {it['name']}…")
        seg = work / f"seg{i:03d}.mp4"
        src = d / it["file"]
        enc = ["-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", str(seg)]
        if it["kind"] == "video":
            cmd = [FFMPEG_EXE, "-y", "-i", str(src), "-t", f"{secs:.3f}",
                   "-filter_complex", _fit_chain(fit), "-map", "[out]", *enc]
        else:
            if fit == "blur":
                src = _blur_still(src, work / f"still{i:03d}.png")
            frames = max(2, math.ceil(secs * 30))
            chain = _segment_filter(i, frames, VIDEO_WIDTH, VIDEO_HEIGHT, ken_burns, 0, 0)
            cmd = [FFMPEG_EXE, "-y", *_segment_inputs(src, secs, ken_burns),
                   "-vf", chain + ",format=yuv420p", "-frames:v", str(frames), *enc]
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            raise RuntimeError(f"Could not prepare “{it['name']}”:\n{r.stderr[-1500:]}")
        segs.append(seg)

    progress_service.report(job_id, "background", 92, "Joining everything together…")
    listing = work / "concat.txt"
    listing.write_text("".join(f"file '{s.as_posix()}'\n" for s in segs), encoding="utf-8")
    sequence = work / "sequence.mp4"
    subprocess.run([FFMPEG_EXE, "-y", "-f", "concat", "-safe", "0", "-i", str(listing),
                    "-c", "copy", str(sequence)], check=True, capture_output=True)

    sequence_len = sum(seconds)
    background = job_dir / "background.mp4"
    loop = ["-stream_loop", "-1"] if sequence_len < total else []
    ffmpeg_service.run_ffmpeg_with_progress(
        [FFMPEG_EXE, "-y", *loop, "-i", str(sequence), "-t", f"{total:.3f}", "-c", "copy", str(background)],
        total_seconds=total,
        on_pct=lambda p: progress_service.report(job_id, "background", 92 + p * 0.08, "Joining everything together…"),
    )
    progress_service.clear(job_id)
    return {
        "background_path": str(background),
        "background_url":  f"/outputs/{job_id}/background.mp4",
        "sequence_seconds": round(sequence_len, 2),
        "loops":            sequence_len < total,
    }


# ── Background music ─────────────────────────────────────────────────────────

def music_path(job_id: str) -> Path:
    return OUTPUTS_DIR / job_id / "music.m4a"


def save_music(job_id: str, tmp_path: Path, filename: str) -> dict:
    """Store a music bed for the job (any audio, or a video's soundtrack)."""
    if kind_of(filename) not in ("audio", "video"):
        raise ValueError(unsupported_message(filename, "audio"))
    dst = music_path(job_id)
    dst.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([FFMPEG_EXE, "-y", "-i", str(tmp_path), "-vn", "-ac", "2", "-ar", "48000",
                        "-c:a", "aac", "-b:a", "192k", str(dst)], capture_output=True, text=True)
    if r.returncode != 0 or not dst.exists():
        raise ValueError(f"Could not read the audio in “{filename}”.")
    info = probe(dst)
    meta = {"name": filename, "duration": info["duration"]}
    dst.with_suffix(".json").write_text(json.dumps(meta), encoding="utf-8")
    return music_info(job_id)


def music_info(job_id: str) -> dict | None:
    p = music_path(job_id)
    if not p.exists():
        return None
    try:
        meta = json.loads(p.with_suffix(".json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        meta = {"name": "music", "duration": None}
    return {**meta, "url": f"/outputs/{job_id}/music.m4a"}


def remove_music(job_id: str) -> None:
    p = music_path(job_id)
    p.unlink(missing_ok=True)
    p.with_suffix(".json").unlink(missing_ok=True)
