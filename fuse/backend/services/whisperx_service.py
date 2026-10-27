import json
import re
from pathlib import Path
from config import OUTPUTS_DIR, CAPTION_WHISPER_MODEL
from services import text_service


def _word_set(text: str) -> set[str]:
    return set(re.sub(r"[^a-z0-9' ]", " ", text.lower()).split())

# Lazy-load WhisperX to avoid slow startup. One model at a time: the key is
# (size, language) so captioning an upload ("small", auto-detect) and aligning
# a script ("base", en) swap rather than stack on an 8GB card.
_model = None
_model_lang = None


def _get_model(language: str | None = "en", size: str = "base"):
    global _model, _model_lang
    if _model is None or _model_lang != (size, language):
        import whisperx
        _model = None   # drop the old one before the new one loads
        # Use int8 on CPU, float16 on GPU
        try:
            import torch
            device      = "cuda" if torch.cuda.is_available() else "cpu"
            compute     = "float16" if device == "cuda" else "int8"
        except Exception:
            device, compute = "cpu", "int8"

        _model      = whisperx.load_model(size, device, compute_type=compute, language=language)
        _model_lang = (size, language)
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


def align_audio(audio_path: str, script: str, job_id: str, language: str = "en") -> dict:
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

    # Digit expansion speaks English (num2words), so other languages align the
    # text exactly as written.
    if language == "en":
        spoken_script, token_map = text_service.expand_numbers(script)
    else:
        spoken_script, token_map = script, None

    # Load audio
    progress_service.report(job_id, "align", 5, "Loading the alignment model…")
    audio = whisperx.load_audio(audio_path)

    # Step 1: Transcribe to get segments (we override with script for alignment)
    model   = _get_model(language)
    progress_service.report(job_id, "align", 30, "Listening to the audio…")
    result  = model.transcribe(audio, batch_size=8)

    # The real transcription tells us whether the audio actually speaks this
    # script — forced alignment alone would stretch ANY words over the audio.
    # (Mainly relevant for user-uploaded narration.)
    # Whisper writes numbers as digits ("1969"), our spoken text as words —
    # expand the transcription too so both sides compare in the same form
    heard_text = " ".join(seg.get("text", "") for seg in result.get("segments", []))
    if token_map is not None:
        heard_text, _ = text_service.expand_numbers(heard_text)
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
                # Case is kept; the caption renderer uppercases (an option)
                "word":  w["word"].strip(),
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
    if token_map is not None:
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


def transcribe_words(audio_path: str, job_id: str, language: str | None = None) -> dict:
    """Caption audio that has no script: transcribe, then align for word times.

    The Studio path aligns a KNOWN script; an uploaded video has none, so the
    words come from Whisper itself — which is why this uses a bigger model
    (config.CAPTION_WHISPER_MODEL) than alignment's "base". language=None
    auto-detects. Writes timestamps.json like align_audio, in the words' own
    case. Returns { words, text, language }.
    """
    import whisperx
    import torch
    from services import gpu_service, progress_service

    device = "cuda" if torch.cuda.is_available() else "cpu"
    gpu_service.free_vram(keep="whisper", reason="WhisperX transcription")

    progress_service.report(job_id, "transcribe", 5, "Loading speech recognition…")
    audio = whisperx.load_audio(audio_path)
    model = _get_model(language, size=CAPTION_WHISPER_MODEL)

    progress_service.report(job_id, "transcribe", 25, "Listening to your video…")
    result = model.transcribe(audio, batch_size=8)
    lang = result.get("language") or language or "en"
    if not result.get("segments"):
        progress_service.clear(job_id)
        return {"words": [], "text": "", "language": lang}

    progress_service.report(job_id, "transcribe", 70, "Timing every word…")
    align_model, metadata = whisperx.load_align_model(language_code=lang, device=device)
    aligned = whisperx.align(result["segments"], align_model, metadata, audio, device,
                             return_char_alignments=False)

    words = [
        {"word": w["word"].strip(), "start": w.get("start"), "end": w.get("end")}
        for seg in aligned["segments"] for w in seg.get("words", [])
        if w.get("word", "").strip()
    ]
    words = fill_missing_times(words)

    ts_path = OUTPUTS_DIR / job_id / "timestamps.json"
    ts_path.parent.mkdir(parents=True, exist_ok=True)
    ts_path.write_text(json.dumps(words, indent=2), encoding="utf-8")
    progress_service.clear(job_id)
    return {"words": words, "text": " ".join(w["word"] for w in words), "language": lang}


def fill_missing_times(words: list[dict]) -> list[dict]:
    """Give every word a start and end.

    The alignment model's alphabet has no digits, so "1969" or "$5" come back
    untimed. Each untimed run is spread evenly between its timed neighbours
    instead of collapsing onto the previous word's end (zero-length words
    never show on screen).
    """
    out = [dict(w) for w in words]
    i = 0
    while i < len(out):
        if out[i].get("start") is not None and out[i].get("end") is not None:
            i += 1
            continue
        j = i
        while j < len(out) and (out[j].get("start") is None or out[j].get("end") is None):
            j += 1
        lo = out[i - 1]["end"] if i > 0 else 0.0
        hi = out[j]["start"] if j < len(out) else lo + 0.35 * (j - i)
        step = max(hi - lo, 0.05 * (j - i)) / (j - i)
        for k in range(i, j):
            out[k]["start"] = round(lo + step * (k - i), 3)
            out[k]["end"]   = round(lo + step * (k - i + 1), 3)
        i = j
    for w in out:
        w["start"], w["end"] = round(float(w["start"]), 3), round(float(w["end"]), 3)
    return out
