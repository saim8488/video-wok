import tempfile
from pathlib import Path

from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from pydantic import BaseModel
from services import media_service, tts_service

router = APIRouter()


async def _save_upload_tmp(file: UploadFile) -> Path:
    """Spool an uploaded file to disk for ffmpeg to read."""
    suffix = Path(file.filename or "upload").suffix or ".bin"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(await file.read())
        return Path(tmp.name)


class AudioRequest(BaseModel):
    job_id:   str
    script:   str
    voice_id: str
    speed:    float = 0.85


class AudioResponse(BaseModel):
    audio_url:        str
    duration_seconds: float


@router.get("/voices")
def get_voices():
    """List all available reference voices."""
    return {"voices": tts_service.list_voices()}


class TranscriptRequest(BaseModel):
    voice_id:   str
    transcript: str


@router.post("/upload-voice")
async def upload_voice(
    file: UploadFile = File(...),
    name: str = Form(...),
    consent: bool = Form(...),
):
    """
    Upload a reference clip to clone with F5-TTS. Transcodes, validates length,
    returns quality warnings + a Whisper transcript the user should correct.
    """
    if not consent:
        raise HTTPException(status_code=400, detail="You must confirm you own this voice or have permission to clone it.")
    if not name.strip():
        raise HTTPException(status_code=400, detail="Give the voice a name.")

    tmp = await _save_upload_tmp(file)
    try:
        result = tts_service.save_reference_voice(tmp, name.strip())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        tmp.unlink(missing_ok=True)
    return result


@router.post("/voice-transcript")
def voice_transcript(req: TranscriptRequest):
    """Save the user-corrected reference transcript (better clones than a Whisper guess)."""
    if not req.transcript.strip():
        raise HTTPException(status_code=400, detail="Transcript cannot be empty")
    try:
        tts_service.update_voice_transcript(req.voice_id, req.transcript)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {"ok": True}


@router.delete("/voices/{voice_id}")
def remove_voice(voice_id: str):
    """Delete a local reference voice (uploaded or otherwise)."""
    try:
        tts_service.delete_voice(voice_id)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {"ok": True}


@router.post("/upload-narration", response_model=AudioResponse)
async def upload_narration(file: UploadFile = File(...), job_id: str = Form(...)):
    """
    Upload finished narration (e.g. from another TTS service) — becomes the
    job's audio.wav, skipping our TTS. Alignment runs on it as usual.
    """
    tmp = await _save_upload_tmp(file)
    try:
        result = tts_service.save_narration(tmp, job_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        tmp.unlink(missing_ok=True)
    return AudioResponse(
        audio_url=result["audio_url"],
        duration_seconds=result["duration_seconds"],
    )


@router.post("/generate", response_model=AudioResponse)
def generate(req: AudioRequest):
    """
    Step 3: Generate audio using F5-TTS with the selected reference voice.
    """
    try:
        result = tts_service.generate_audio(
            script=req.script,
            voice_id=req.voice_id,
            job_id=req.job_id,
            speed=req.speed,
        )
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"TTS error: {str(e)}")

    return AudioResponse(
        audio_url=result["audio_url"],
        duration_seconds=result["duration_seconds"],
    )


# ── Background music ─────────────────────────────────────────────────────────
# One track per job, mixed under the narration at render time (volume and
# ducking are render options, so changing them never needs a re-upload).

@router.get("/music/{job_id}")
def get_music(job_id: str):
    return {"music": media_service.music_info(job_id)}


@router.post("/music")
async def upload_music(file: UploadFile = File(...), job_id: str = Form(...)):
    tmp = await _save_upload_tmp(file)
    try:
        return {"music": media_service.save_music(job_id, tmp, file.filename or "music")}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        tmp.unlink(missing_ok=True)


@router.delete("/music/{job_id}")
def delete_music(job_id: str):
    media_service.remove_music(job_id)
    return {"music": None}
