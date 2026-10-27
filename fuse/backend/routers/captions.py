"""Caption a video you already have.

Upload -> transcribe -> (edit) -> the shared style/preview/render/export
endpoints in routers/compose.py, which treat a caption job like any other.
"""
from fastapi import APIRouter, HTTPException, UploadFile, File
from pydantic import BaseModel

from routers.audio import _save_upload_tmp
from services import captionjob_service

router = APIRouter()

_NO_WHISPER = ("Speech recognition isn't installed in this environment, so the video can't be "
               "transcribed. Install the ML dependencies (whisperx) — see the setup steps in README.md.")


class TranscribeRequest(BaseModel):
    language: str | None = None     # None / "auto" = detect; else an ISO code like "en", "es"


class TranscriptRequest(BaseModel):
    text: str


def _job(fn):
    try:
        return fn()
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except ModuleNotFoundError as e:
        if "whisperx" in str(e) or "torch" in str(e):
            raise HTTPException(status_code=400, detail=_NO_WHISPER)
        raise


@router.post("/upload")
async def upload(file: UploadFile = File(...)):
    """Start a caption job from a video. Answers with the job's state."""
    tmp = await _save_upload_tmp(file)
    try:
        return _job(lambda: captionjob_service.create(tmp, file.filename or "video.mp4"))
    finally:
        tmp.unlink(missing_ok=True)


@router.get("/{job_id}")
def get_job(job_id: str):
    return _job(lambda: captionjob_service.state(job_id))


@router.post("/{job_id}/transcribe")
def transcribe(job_id: str, req: TranscribeRequest):
    """Write the words and their timings from the speech in the video."""
    lang = None if req.language in (None, "", "auto") else req.language
    try:
        return _job(lambda: captionjob_service.transcribe(job_id, lang))
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Transcription failed: {e}")


@router.post("/{job_id}/transcript")
def set_transcript(job_id: str, req: TranscriptRequest):
    """Apply an edited transcript — instant for spelling fixes, re-timed otherwise."""
    try:
        return _job(lambda: captionjob_service.set_transcript(job_id, req.text))
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Re-timing failed: {e}")
