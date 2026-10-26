from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from config import CAPTION_STYLES
from services import ffmpeg_service

router = APIRouter()


class CaptionOptions(BaseModel):
    position:  str = "bottom"        # bottom | middle | top
    size:      str = "normal"        # small | normal | large
    highlight: str | None = None     # '#RRGGBB' override for hormozi/karaoke


class ComposeRequest(BaseModel):
    job_id:          str
    caption_style:   str
    duration:        float
    caption_options: CaptionOptions | None = None


class ComposeResponse(BaseModel):
    final_url: str
    size_mb:   float
    duration:  float


@router.post("/render", response_model=ComposeResponse)
def render(req: ComposeRequest):
    """
    Step 6: Combine background video + audio + captions → final 9:16 MP4.
    """
    if req.caption_style not in CAPTION_STYLES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid caption style. Choose from: {CAPTION_STYLES}",
        )

    try:
        result = ffmpeg_service.compose_final(
            job_id=req.job_id,
            caption_style=req.caption_style,
            duration=req.duration,
            caption_options=req.caption_options.model_dump() if req.caption_options else None,
        )
    except FileNotFoundError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail=str(e))

    return ComposeResponse(
        final_url=result["final_url"],
        size_mb=result["size_mb"],
        duration=result["duration"],
    )
