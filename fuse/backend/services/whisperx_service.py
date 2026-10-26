import json
import re
from pathlib import Path
from config import OUTPUTS_DIR
from services import text_service


def _word_set(text: str) -> set[str]:
    return set(re.sub(r"[^a-z0-9' ]", " ", text.lower()).split())

# Lazy-load WhisperX to avoid slow startup
_model = None
_model_lang = None


def _get_model(language: str = "en"):
    global _model, _model_lang
    if _model is None or _model_lang != language:
        import whisperx
        # Use int8 on CPU, float16 on GPU
        try:
            import torch
            device      = "cuda" if torch.cuda.is_available() else "cpu"
            compute     = "float16" if device == "cuda" else "int8"
        except Exception:
            device, compute = "cpu", "int8"

        _model      = whisperx.load_model("base", device, compute_type=compute, language=language)
        _model_lang = language
    return _model


def unload():
    """Drop the cached transcription model (see gpu_service.free_vram()).

    The alignment model is already function-local — it dies with the call — but
    its blocks stay in torch's caching allocator until empty_cache() runs, which
    free_vram() does right after this.
    """
    global _model, _model_lang
    if _model is not None:
        print("Unloading WhisperX transcription model…")
        _model = None
        _model_lang = None


def align_audio(audio_path: str, script: str, job_id: str) -> dict:
    """
    Use WhisperX forced-alignment to get per-word timestamps.
    This uses the script text as ground truth — no hallucinated words.

    The script may contain digits ("1969", "35%"): alignment runs on the
    expanded spoken words (matching what TTS actually said), then the spans
    are merged back so captions show the display tokens with digit form.
    Returns: { timestamps_path, words: [ { word, start, end } ] }
    """
    import whisperx
    import torch
    from services import gpu_service, progress_service

    device = "cuda" if torch.cuda.is_available() else "cpu"

    # F5-TTS has finished producing this job's audio by now, and SDXL may be
    # resident from an earlier background step — both can go.
    gpu_service.free_vram(keep="whisper", reason="WhisperX alignment")

    spoken_script, token_map = text_service.expand_numbers(script)

    # Load audio
    progress_service.report(job_id, "align", 5, "Loading the alignment model…")
    audio = whisperx.load_audio(audio_path)

    # Step 1: Transcribe to get segments (we override with script for alignment)
    model   = _get_model()
    progress_service.report(job_id, "align", 30, "Listening to the audio…")
    result  = model.transcribe(audio, batch_size=8)

    # The real transcription tells us whether the audio actually speaks this
    # script — forced alignment alone would stretch ANY words over the audio.
    # (Mainly relevant for user-uploaded narration.)
    # Whisper writes numbers as digits ("1969"), our spoken text as words —
    # expand the transcription too so both sides compare in the same form
    heard_text, _ = text_service.expand_numbers(
        " ".join(seg.get("text", "") for seg in result.get("segments", []))
    )
    heard = _word_set(heard_text)
    expected = _word_set(spoken_script)
    script_overlap = len(expected & heard) / max(len(expected), 1)
    print(f"Script overlap vs transcription: {script_overlap:.2f} (heard {len(heard)} distinct words)")

    # Step 2: Load alignment model
    progress_service.report(job_id, "align", 60, "Matching words to timestamps…")
    align_model, metadata = whisperx.load_align_model(
        language_code=result["language"],
        device=device,
    )

    # Step 3: Forced alignment using the actual script
    # Replace result segments text with our known script for accurate alignment.
    # The segment end must be the REAL audio duration: newer whisperx versions
    # no longer clip it, and an oversized end (e.g. 9999) makes alignment fall
    # back to interpolating word times across the whole fake window.
    sample_rate    = getattr(getattr(whisperx, "audio", None), "SAMPLE_RATE", 16000)
    audio_duration = len(audio) / sample_rate
    result["segments"] = [{"text": spoken_script, "start": 0.0, "end": audio_duration}]

    aligned = whisperx.align(
        result["segments"],
        align_model,
        metadata,
        audio,
        device,
        return_char_alignments=False,
    )

    # Extract word-level timestamps (some words may come back without times —
    # interpolate inside the merge window by carrying the previous end)
    words = []
    prev_end = 0.0
    unaligned = 0
    for seg in aligned["segments"]:
        for w in seg.get("words", []):
            if "start" not in w:
                unaligned += 1
            start = round(w.get("start", prev_end), 3)
            end   = round(w.get("end", start), 3)
            prev_end = end
            words.append({
                "word":  w["word"].strip().upper(),
                "start": start,
                "end":   end,
            })

    # Two mismatch signals: words the aligner failed on entirely, and low
    # overlap between the heard transcription and the expected script.
    # Overlap under ~0.55 means the audio is speaking something else;
    # legitimate audio scores high but not perfect (Whisper mishears a bit).
    align_ratio = 1.0 - (unaligned / len(words)) if words else 0.0
    matched_ratio = min(align_ratio, script_overlap)
    low_confidence = align_ratio < 0.8 or script_overlap < 0.55

    # Collapse spoken number words back into display tokens ("35%", "1969")
    merged = text_service.merge_alignment(words, token_map)
    if merged is not None:
        words = merged
    else:
        print("⚠ token map mismatch — captions will show spoken words for numbers")

    # Save timestamps JSON
    job_dir = OUTPUTS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    ts_path = job_dir / "timestamps.json"

    with open(ts_path, "w") as f:
        json.dump(words, f, indent=2)
    progress_service.clear(job_id)

    return {
        "timestamps_path": str(ts_path),
        "word_count":      len(words),
        "words":           words,
        "matched_ratio":   round(matched_ratio, 3),
        "low_confidence":  low_confidence,
    }
