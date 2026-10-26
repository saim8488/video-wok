import json

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from config import OUTPUTS_DIR
from services import (
    beat_service, groq_service, image_service, kling_service, manim_service,
    preset_service,
)

router = APIRouter()


class PresetRequest(BaseModel):
    job_id:   str
    category: str
    duration: float
    clip:     str | None = None   # specific clip filename; None = stitch whole category


class KlingRequest(BaseModel):
    job_id:       str
    video_prompt: str
    duration:     float


class AIImagesRequest(BaseModel):
    job_id:    str
    script:    str
    duration:  float
    seed:      int | None = None
    layout:    str  = "images"        # "images" | "split"
    ken_burns: bool = True
    category:  str | None = None      # gameplay category, required for "split"
    clip:      str | None = None      # specific gameplay clip; None = whole category


class ManimRequest(BaseModel):
    job_id:   str
    script:   str
    duration: float


class VideoResponse(BaseModel):
    background_url: str
    image_urls:     list[str] | None = None
    beats:          list[dict] | None = None
    warnings:       list[str] | None = None


@router.get("/categories")
def get_categories():
    """List available preset video categories."""
    return {"categories": preset_service.list_categories()}


@router.get("/clips/{category}")
def get_clips(category: str):
    """List clips in a preset category with thumbnails for the clip browser."""
    try:
        clips = preset_service.list_clips_meta(category)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {"clips": clips, "count": len(clips)}


@router.post("/preset", response_model=VideoResponse)
def use_preset(req: PresetRequest):
    """
    Step 4 (Free): Stitch preset clips and loop to match audio duration.
    """
    try:
        result = preset_service.stitch_preset(
            category=req.category,
            duration=req.duration,
            job_id=req.job_id,
            clip=req.clip,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Preset error: {str(e)}")

    return VideoResponse(background_url=result["background_url"])


@router.post("/ai-images", response_model=VideoResponse)
def generate_ai_images(req: AIImagesRequest):
    """
    Step 4 (Free, local GPU): SDXL stills, full-frame or split over gameplay.

    One still per ~5s of narration, prompted from the script's visual beats.
    Runs on the local card — no API cost, unlike the Kling path.
    """
    try:
        count   = image_service.image_count(req.duration)
        prompts = groq_service.generate_scene_prompts(req.script, count)
        result  = image_service.build_background(
            prompts=prompts,
            duration=req.duration,
            job_id=req.job_id,
            seed=req.seed,
            layout=req.layout,
            ken_burns=req.ken_burns,
            category=req.category,
            clip=req.clip,
        )
    except ValueError as e:
        # Unknown layout/category, or split without a category.
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        # No CUDA, or the models were never downloaded — actionable, not a 500.
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"AI background error: {str(e)}")

    return VideoResponse(
        background_url=result["background_url"],
        image_urls=result["image_urls"],
    )


@router.get("/manim/availability")
def manim_availability():
    """Whether Manim explainers can render here, and whether LaTeX is present.

    The UI needs both: no manim at all hides the tab, while manim without a TeX
    toolchain still works but silently loses every formula beat to a text card —
    worth saying up front rather than letting the user wonder.
    """
    return manim_service.availability()


@router.post("/manim", response_model=VideoResponse)
def generate_manim(req: ManimRequest):
    """
    Step 4 (Free, local CPU): a Manim explainer animation as the background.

    Unlike every other background source this one is timed TO the narration:
    beats come from the script's sentences, their spans from the alignment
    written in step 4, so each animation lands on the words describing it.
    Requires alignment to have run — without timestamps.json the beats fall back
    to an even split, which is a visibly worse video.
    """
    avail = manim_service.availability()
    if not avail["available"]:
        raise HTTPException(status_code=400, detail=avail["reason"])

    ts_path = OUTPUTS_DIR / req.job_id / "timestamps.json"
    words = []
    if ts_path.exists():
        try:
            words = json.loads(ts_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            words = []

    beats = beat_service.build_beats(req.script, words, req.duration)
    if not beats:
        raise HTTPException(status_code=400, detail="Script produced no beats")

    specs = groq_service.generate_beat_specs(beats)

    try:
        result = manim_service.build_background(req.job_id, beats, specs)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Manim background error: {str(e)}")

    warnings = list(result["warnings"])
    if not words:
        warnings.insert(0, "No alignment found — beats were spaced evenly "
                           "instead of matched to the narration")
    if not avail["latex"]:
        warnings.append("No LaTeX toolchain — formula beats used text cards")

    return VideoResponse(
        background_url=result["background_url"],
        beats=[{k: b[k] for k in ("index", "start", "end", "text")} for b in beats],
        warnings=warnings or None,
    )


@router.post("/generate", response_model=VideoResponse)
def generate_kling(req: KlingRequest):
    """
    Step 4 (Paid): Generate background video via Kling AI API.
    """
    try:
        result = kling_service.generate_video(
            prompt=req.video_prompt,
            duration=req.duration,
            job_id=req.job_id,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Kling error: {str(e)}")

    return VideoResponse(background_url=result["background_url"])
