import re
import soundfile as sf
from pydub import AudioSegment
from pathlib import Path
from config import (
    VOICES_DIR, OUTPUTS_DIR, VOICE_SAMPLES_DIR, TTS_DEFAULT_SPEED, TTS_SEED,
    GROQ_API_KEY_2, ORPHEUS_MODEL, ORPHEUS_VOICES, ORPHEUS_MAX_CHARS,
)
import torch

# Voice ids with this prefix route to the Orpheus engine (Groq API);
# everything else is an F5-TTS reference clip in assets/voices/.
ORPHEUS_PREFIX = "orpheus:"

# Lazy-load the TTS model so the server starts fast even without GPU
_tts_model = None
_whisper_model = None


def _get_model():
    global _tts_model
    if _tts_model is None:
        from f5_tts.api import F5TTS
        # Check for GPU availability
        device = "cuda" if torch.cuda.is_available() else "cpu"
        print(f"Loading F5-TTS model onto {device.upper()}... (This may take a moment)")
        _tts_model = F5TTS(device=device)
        print(f"✅ F5-TTS model loaded successfully on {device.upper()}.")
    return _tts_model


def _get_whisper_model():
    """Load Whisper model for transcribing reference audio."""
    global _whisper_model
    if _whisper_model is None:
        print("Loading Whisper model for transcription...")
        import whisperx
        device = "cuda" if torch.cuda.is_available() else "cpu"
        compute = "float16" if device == "cuda" else "int8"
        _whisper_model = whisperx.load_model("base", device, compute_type=compute, language="en")
        print("✅ Whisper model loaded successfully.")
    return _whisper_model


def _transcribe_audio(audio_path: str) -> str:
    """Transcribe reference audio using Whisper."""
    import whisperx
    print(f"Transcribing reference audio: {audio_path}")
    
    audio = whisperx.load_audio(audio_path)
    model = _get_whisper_model()
    result = model.transcribe(audio, batch_size=8)
    
    # Extract full text from segments
    text = " ".join([segment["text"] for segment in result.get("segments", [])])
    print(f"Reference text: {text}")
    return text


def preload_model():
    """Call this on server startup to download/load the model into memory ahead of time."""
    _get_model()


def unload():
    """Drop the F5-TTS and Whisper models so the next stage gets their VRAM.

    Called via gpu_service.free_vram(); both reload lazily on the next request.
    """
    global _tts_model, _whisper_model
    if _tts_model is not None:
        print("Unloading F5-TTS model…")
        _tts_model = None
    if _whisper_model is not None:
        print("Unloading Whisper transcription model…")
        _whisper_model = None


def _get_ref_text(voice_path: Path) -> str:
    """Get the reference transcript, cached in a sidecar .txt next to the .wav.

    You can also hand-write the .txt yourself (recommended — a corrected
    transcript gives F5-TTS a cleaner clone than a Whisper guess).
    """
    sidecar = voice_path.with_suffix(".txt")
    if sidecar.exists():
        cached = sidecar.read_text(encoding="utf-8").strip()
        if cached:
            print(f"Using cached reference transcript: {sidecar.name}")
            return cached

    text = _transcribe_audio(str(voice_path)).strip()
    sidecar.write_text(text, encoding="utf-8")
    print(f"Cached reference transcript to {sidecar.name}")
    return text


def list_voices() -> list[dict]:
    """Return F5 reference clips plus Orpheus API presets as selectable options."""
    voices = []
    for f in VOICES_DIR.glob("*.wav"):
        voices.append({
            "id":       f.stem,
            "name":     f.stem.replace("_", " ").title(),
            "engine":   "f5",
            "filename": f.name,
            "url":      f"/assets/voices/{f.name}",
            "path":     str(f),
            "has_transcript": f.with_suffix(".txt").exists(),
        })

    if GROQ_API_KEY_2:  # Orpheus needs an API key; hide presets when there is none
        for v in ORPHEUS_VOICES:
            sample = VOICE_SAMPLES_DIR / f"orpheus_{v}.wav"
            voices.append({
                "id":       f"{ORPHEUS_PREFIX}{v}",
                "name":     f"{v.title()} (Orpheus)",
                "engine":   "orpheus",
                "filename": "Groq API preset",
                "url":      f"/assets/voice_samples/{sample.name}" if sample.exists() else None,
                "path":     None,
                "has_transcript": True,
            })
    return voices


# ── User uploads (reference voices + external narration) ────────────────────

UPLOAD_MIN_SECS = 3.0
UPLOAD_MAX_SECS = 20.0


def _transcode_to_wav(src_path: Path, dst_path: Path) -> None:
    """Any audio format → 24 kHz mono 16-bit wav (what the TTS stack expects)."""
    from config import FFMPEG_EXE
    import subprocess
    result = subprocess.run(
        [FFMPEG_EXE, "-y", "-i", str(src_path), "-ac", "1", "-ar", "24000",
         "-sample_fmt", "s16", str(dst_path)],
        capture_output=True, text=True,
    )
    if result.returncode != 0 or not dst_path.exists():
        raise ValueError(f"Could not read that audio file. FFmpeg said: {result.stderr[-400:]}")


def _quality_warnings(seg: AudioSegment) -> list[str]:
    """Cheap heuristics for reference-clip quality — warnings, never blockers."""
    warnings = []
    if seg.max >= 32200:   # 16-bit ceiling is 32767
        warnings.append("The recording clips (distorts) at its loudest points — a cleaner take will clone better.")
    if seg.dBFS < -30:
        warnings.append("The recording is very quiet — the clone may come out flat. Consider a louder take.")
    return warnings


def save_reference_voice(tmp_path: Path, name: str) -> dict:
    """Validate + store an uploaded reference clip for F5-TTS cloning.

    Transcodes to wav, enforces length bounds, transcribes for the sidecar,
    and returns quality warnings plus the transcript for user correction.
    """
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "my_voice"
    voice_path = VOICES_DIR / f"{slug}.wav"
    n = 2
    while voice_path.exists():
        voice_path = VOICES_DIR / f"{slug}_{n}.wav"
        n += 1

    _transcode_to_wav(tmp_path, voice_path)

    seg = AudioSegment.from_wav(str(voice_path))
    duration = seg.duration_seconds
    if not (UPLOAD_MIN_SECS <= duration <= UPLOAD_MAX_SECS):
        voice_path.unlink(missing_ok=True)
        raise ValueError(
            f"Reference clips must be {UPLOAD_MIN_SECS:.0f}–{UPLOAD_MAX_SECS:.0f} seconds "
            f"(yours is {duration:.1f}s). 8–15 seconds of clean, energetic speech works best."
        )

    warnings = _quality_warnings(seg)

    # Transcribe now so the user can correct it — a corrected sidecar beats a Whisper guess
    transcript = _transcribe_audio(str(voice_path)).strip()
    voice_path.with_suffix(".txt").write_text(transcript, encoding="utf-8")

    return {
        "voice_id":   voice_path.stem,
        "name":       voice_path.stem.replace("_", " ").title(),
        "duration":   round(duration, 1),
        "warnings":   warnings,
        "transcript": transcript,
        "url":        f"/assets/voices/{voice_path.name}",
    }


def update_voice_transcript(voice_id: str, transcript: str) -> None:
    """Overwrite the sidecar transcript for an uploaded/local voice."""
    voice_path = VOICES_DIR / f"{voice_id}.wav"
    if not voice_path.exists():
        raise FileNotFoundError(f"Voice not found: {voice_id}")
    voice_path.with_suffix(".txt").write_text(transcript.strip(), encoding="utf-8")


def delete_voice(voice_id: str) -> None:
    """Remove a local reference voice and its sidecar."""
    voice_path = VOICES_DIR / f"{voice_id}.wav"
    if not voice_path.exists():
        raise FileNotFoundError(f"Voice not found: {voice_id}")
    voice_path.unlink()
    voice_path.with_suffix(".txt").unlink(missing_ok=True)


def save_narration(tmp_path: Path, job_id: str) -> dict:
    """Store user-supplied narration as the job's audio.wav (skips TTS entirely).

    Forced alignment doesn't care where the audio came from, so the rest of
    the pipeline (captions, render) works unchanged.
    """
    job_dir = OUTPUTS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    audio_path = job_dir / "audio.wav"

    _transcode_to_wav(tmp_path, audio_path)
    duration = AudioSegment.from_wav(str(audio_path)).duration_seconds

    return {
        "audio_path":       str(audio_path),
        "audio_url":        f"/outputs/{job_id}/audio.wav",
        "duration_seconds": round(duration, 3),
    }


# Spoken by every preset voice in its preview clip (see scripts/generate_voice_samples.py)
SAMPLE_SENTENCE = "Hey, this is what I sound like. Pick me, and let's make your video together."


def generate_voice_sample(voice: str, force: bool = False) -> Path:
    """Generate (once) and cache a short preview clip for an Orpheus preset voice.

    Cached in assets/voice_samples/ — delete a file or pass force=True to redo it.
    """
    if voice not in ORPHEUS_VOICES:
        raise ValueError(f"Unknown Orpheus voice: {voice}. Available: {ORPHEUS_VOICES}")

    sample_path = VOICE_SAMPLES_DIR / f"orpheus_{voice}.wav"
    if sample_path.exists() and not force:
        return sample_path

    client = _orpheus_client()
    response = client.audio.speech.create(
        model=ORPHEUS_MODEL,
        voice=voice,
        input=SAMPLE_SENTENCE,
        response_format="wav",
    )
    response.write_to_file(str(sample_path))
    print(f"✅ Voice sample saved: {sample_path}")
    return sample_path


# ── Orpheus engine (Groq API) ────────────────────────────────────────────────

def _orpheus_client():
    from groq import Groq
    if not GROQ_API_KEY_2:
        raise RuntimeError("Orpheus voices need GROQ_API_KEY_2 (or GROQ_API_KEY) in .env")
    return Groq(api_key=GROQ_API_KEY_2)


def _chunk_text(text: str, max_chars: int = ORPHEUS_MAX_CHARS) -> list[str]:
    """Split the script into <=max_chars chunks on sentence (then word) boundaries.

    The Orpheus API rejects inputs over ~200 characters, so long scripts are
    generated in pieces and stitched back together.
    """
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    pieces = []
    for s in sentences:
        while len(s) > max_chars:
            cut = s.rfind(" ", 0, max_chars)
            cut = cut if cut > 0 else max_chars
            pieces.append(s[:cut])
            s = s[cut:].lstrip()
        if s:
            pieces.append(s)

    chunks, cur = [], ""
    for p in pieces:
        if not cur:
            cur = p
        elif len(cur) + 1 + len(p) <= max_chars:
            cur += " " + p
        else:
            chunks.append(cur)
            cur = p
    if cur:
        chunks.append(cur)
    return chunks


def _generate_orpheus(script: str, voice: str, job_id: str) -> dict:
    """Generate narration through the Orpheus TTS API, chunking long scripts."""
    if voice not in ORPHEUS_VOICES:
        raise FileNotFoundError(f"Unknown Orpheus voice: {voice}. Available: {ORPHEUS_VOICES}")

    client  = _orpheus_client()
    job_dir = OUTPUTS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    audio_path = job_dir / "audio.wav"

    chunks = _chunk_text(script)
    print(f"Orpheus: generating {len(chunks)} chunk(s) with voice '{voice}'...")
    from services import progress_service

    gap = AudioSegment.silent(duration=120)   # natural breath between chunks
    combined = None
    for i, chunk in enumerate(chunks):
        progress_service.report(job_id, "tts", i / len(chunks) * 100,
                                f"Generating speech — part {i + 1} of {len(chunks)}…")
        part_path = job_dir / f"orpheus_part{i}.wav"
        response = client.audio.speech.create(
            model=ORPHEUS_MODEL,
            voice=voice,
            input=chunk,
            response_format="wav",
        )
        response.write_to_file(str(part_path))
        segment = AudioSegment.from_wav(str(part_path))
        combined = segment if combined is None else combined + gap + segment
        part_path.unlink()

    combined.export(str(audio_path), format="wav")
    progress_service.clear(job_id)
    duration = len(combined) / 1000.0
    print(f"✅ Orpheus audio saved: {audio_path} ({duration:.1f}s)")

    return {
        "audio_path":       str(audio_path),
        "audio_url":        f"/outputs/{job_id}/audio.wav",
        "duration_seconds": round(duration, 3),
    }


def generate_audio(script: str, voice_id: str, job_id: str, speed: float = TTS_DEFAULT_SPEED) -> dict:
    """
    Generate narration with the engine the voice id belongs to:
    'orpheus:<name>' → Orpheus via Groq API, anything else → local F5-TTS clone.
    Digits in the script are expanded to spoken words first ("1969" →
    "nineteen sixty nine") — captions keep the digit form via the aligner.
    Returns: { audio_path, audio_url, duration_seconds }
    """
    from services import text_service
    script, _ = text_service.expand_numbers(script)

    if voice_id.startswith(ORPHEUS_PREFIX):
        return _generate_orpheus(script, voice_id[len(ORPHEUS_PREFIX):], job_id)

    # Resolve the reference voice file
    voice_path = VOICES_DIR / f"{voice_id}.wav"
    if not voice_path.exists():
        raise FileNotFoundError(f"Voice file not found: {voice_path}")

    raw_path   = OUTPUTS_DIR / job_id / "audio_raw.wav"
    audio_path = OUTPUTS_DIR / job_id / "audio.wav"

    from services import gpu_service, progress_service
    # Reclaim VRAM from a previous stage (usually SDXL, if the user stepped
    # back to redo the audio) before loading F5.
    gpu_service.free_vram(keep="tts", reason="F5-TTS")
    progress_service.report(job_id, "tts", None, "Loading the F5-TTS model…")
    print("Getting/loading F5-TTS model...")
    tts = _get_model()

    print("Running inference... (This may take a while on CPU)")
    # Reference transcript: cached sidecar .txt, transcribed once if missing
    ref_text = _get_ref_text(voice_path)
    progress_service.report(job_id, "tts", None, "Cloning the voice — this scales with script length…")

    wav, sr, _ = tts.infer(
        ref_file=str(voice_path),
        ref_text=ref_text,
        gen_text=script,
        seed=TTS_SEED,
        speed=speed,
    )
    print("Inference complete!")

    # Only create directory after successful inference
    job_dir = OUTPUTS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    print("Saving raw audio to disk...")
    sf.write(str(raw_path), wav, sr)
    if not raw_path.exists():
        raise RuntimeError(f"Failed to save raw audio: {raw_path}")

    print("Converting to standard WAV using pydub...")
    # Convert to standard WAV via pydub (ensures consistent encoding)
    audio = AudioSegment.from_wav(str(raw_path))
    audio.export(str(audio_path), format="wav")
    
    if not audio_path.exists():
        raise RuntimeError(f"Failed to save final audio: {audio_path}")

    progress_service.clear(job_id)
    duration = len(audio) / 1000.0
    print(f"✅ Audio saved: {audio_path}")

    return {
        "audio_path":       str(audio_path),
        "audio_url":        f"/outputs/{job_id}/audio.wav",
        "duration_seconds": round(duration, 3),
    }
