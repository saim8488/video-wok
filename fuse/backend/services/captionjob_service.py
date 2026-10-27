"""Caption a video you already have: upload -> transcript -> styled captions.

A caption job is an ordinary job folder with a different source. Studio jobs
build `background.mp4` + `audio.wav`; a caption job has the user's `source.*`
(its own picture AND sound) and a `job.json` saying so. Everything after the
transcript — the ASS styles, previews, render, exports — is shared with Studio
through ffmpeg_service, which reads `job.json` to know which inputs to use.

The frame size recorded here is the DISPLAY size (rotation applied), because
that is the canvas libass lays the captions out on.
"""
import json
import shutil
import subprocess
import uuid
from pathlib import Path

from config import OUTPUTS_DIR, FFMPEG_EXE
from services import media_service

# What a <video> element can play straight from disk. Anything else gets a
# small H.264 preview copy so the page can show it; the render still reads the
# untouched original.
_PLAYABLE_VIDEO = {"h264", "vp8", "vp9", "av1"}
_PLAYABLE_AUDIO = {"aac", "mp3", "opus", "vorbis"}
_PLAYABLE_EXTS  = {".mp4", ".m4v", ".mov", ".webm"}


def _meta_path(job_id: str) -> Path:
    return OUTPUTS_DIR / job_id / "job.json"


def load(job_id: str) -> dict | None:
    p = _meta_path(job_id)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _save(job_id: str, meta: dict) -> None:
    _meta_path(job_id).write_text(json.dumps(meta, indent=2), encoding="utf-8")


def create(tmp_path: Path, filename: str) -> dict:
    """Start a caption job from an uploaded video. Returns its state."""
    if media_service.kind_of(filename) != "video":
        raise ValueError(media_service.unsupported_message(filename, "video"))

    job_id = str(uuid.uuid4())
    job_dir = OUTPUTS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    ext = Path(filename).suffix.lower()
    src = job_dir / f"source{ext}"
    shutil.move(str(tmp_path), src)

    try:
        info = media_service.probe(src)
        if not info["has_video"]:
            raise ValueError("That file has no video track.")
        if not info["has_audio"]:
            raise ValueError("That video has no sound, so there's nothing to caption. "
                             "Captions are made from the speech in the video.")
        w, h = media_service.poster(src, job_dir / "poster.jpg", thumb_width=720)
        # yuv420p H.264 needs even dimensions; the render rounds the same way
        w, h = w // 2 * 2, h // 2 * 2

        playable = (ext in _PLAYABLE_EXTS and info["video_codec"] in _PLAYABLE_VIDEO
                    and info["audio_codec"] in _PLAYABLE_AUDIO)
        preview = src.name
        if not playable:
            preview = "preview.mp4"
            r = subprocess.run([FFMPEG_EXE, "-y", "-i", str(src), "-c:v", "libx264", "-preset", "ultrafast",
                                "-crf", "26", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
                                str(job_dir / preview)], capture_output=True, text=True)
            if r.returncode != 0:
                raise ValueError("Could not convert that video for playback in the browser.")

        # 16 kHz mono is what Whisper resamples to anyway
        r = subprocess.run([FFMPEG_EXE, "-y", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000",
                            "-sample_fmt", "s16", str(job_dir / "audio.wav")], capture_output=True, text=True)
        if r.returncode != 0:
            raise ValueError("Could not read the sound in that video.")
    except Exception:
        shutil.rmtree(job_dir, ignore_errors=True)
        raise

    _save(job_id, {
        "kind": "caption", "filename": filename, "source": src.name, "preview": preview,
        "width": w, "height": h, "duration": info["duration"], "language": None,
    })
    return state(job_id)


def state(job_id: str) -> dict:
    meta = load(job_id)
    if meta is None or meta.get("kind") != "caption":
        raise FileNotFoundError("That caption job no longer exists — upload the video again.")
    ts = OUTPUTS_DIR / job_id / "timestamps.json"
    words = json.loads(ts.read_text(encoding="utf-8")) if ts.exists() else None
    base = f"/outputs/{job_id}"
    return {
        "job_id":     job_id,
        "filename":   meta["filename"],
        "video_url":  f"{base}/{meta['preview']}",
        "poster_url": f"{base}/poster.jpg",
        "width":      meta["width"],
        "height":     meta["height"],
        "duration":   meta["duration"],
        "language":   meta.get("language"),
        "words":      words,
    }


def transcribe(job_id: str, language: str | None = None) -> dict:
    from services import whisperx_service
    meta = load(job_id)
    if meta is None:
        raise FileNotFoundError("That caption job no longer exists — upload the video again.")
    result = whisperx_service.transcribe_words(str(OUTPUTS_DIR / job_id / "audio.wav"), job_id, language)
    meta["language"] = result["language"]
    _save(job_id, meta)
    return {**state(job_id), "mode": "transcribed"}


def set_transcript(job_id: str, text: str) -> dict:
    """Apply an edited transcript.

    Same number of words as before: the edit is spelling, punctuation or case,
    so every word keeps its timing and this is instant. A different count means
    words were added or removed, and the whole text is force-aligned to the
    audio again (WhisperX, a few seconds).
    """
    from services import whisperx_service
    meta = load(job_id)
    if meta is None:
        raise FileNotFoundError("That caption job no longer exists — upload the video again.")
    ts = OUTPUTS_DIR / job_id / "timestamps.json"
    if not ts.exists():
        raise ValueError("Transcribe the video first.")
    tokens = text.split()
    if not tokens:
        raise ValueError("The transcript is empty.")
    words = json.loads(ts.read_text(encoding="utf-8"))

    if len(tokens) == len(words):
        words = [{**w, "word": t} for w, t in zip(words, tokens)]
        ts.write_text(json.dumps(words, indent=2), encoding="utf-8")
        return {**state(job_id), "mode": "in_place"}

    lang = meta.get("language") or "en"
    whisperx_service.align_audio(str(OUTPUTS_DIR / job_id / "audio.wav"), text, job_id, language=lang)
    return {**state(job_id), "mode": "realigned"}
