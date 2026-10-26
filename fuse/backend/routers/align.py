from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from services import whisperx_service

router = APIRouter()


class AlignRequest(BaseModel):
    job_id: str
    script: str


class AlignResponse(BaseModel):
    word_count:     int
    words:          list[dict]
    matched_ratio:  float = 1.0
    low_confidence: bool  = False   # True → audio likely doesn't match the script


@router.post("/run", response_model=AlignResponse)
def run_alignment(req: AlignRequest):
    """
    Step 3b: Run WhisperX forced alignment on the generated audio + script.
    Produces per-word timestamps with no hallucinations.
    Requires audio.wav to already exist in the job's output folder.
    """
    from pathlib import Path
    from config import OUTPUTS_DIR

    audio_path = OUTPUTS_DIR / req.job_id / "audio.wav"
    if not audio_path.exists():
        raise HTTPException(
            status_code=400,
            detail="Audio not found. Generate audio before running alignment.",
        )

    try:
        result = whisperx_service.align_audio(
            audio_path=str(audio_path),
            script=req.script,
            job_id=req.job_id,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"WhisperX error: {str(e)}")

    return AlignResponse(
        word_count=result["word_count"],
        words=result["words"],
        matched_ratio=result.get("matched_ratio", 1.0),
        low_confidence=result.get("low_confidence", False),
    )
