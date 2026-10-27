from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel
from config import CAPTION_STYLES, MUSIC_DEFAULT_VOLUME
from services import ffmpeg_service

router = APIRouter()


class CaptionOptions(BaseModel):
    position:  str = "bottom"        # bottom | middle | top
    size:      str = "normal"        # small | normal | large
    highlight: str | None = None     # '#RRGGBB' override for hormozi/karaoke
    uppercase: bool = True           # ALL CAPS (the burned-in look) or the words' own case


class MusicOptions(BaseModel):
    enabled: bool  = True
    volume:  float = MUSIC_DEFAULT_VOLUME   # 0..1.5 of the track's own level
    duck:    bool  = True                   # dip under speech


class ComposeRequest(BaseModel):
    job_id:          str
    caption_style:   str
    duration:        float                  # narration seconds; ignored for caption jobs
    caption_options: CaptionOptions | None = None
    music:           MusicOptions | None = None


class ComposeResponse(BaseModel):
    final_url: str
    size_mb:   float
    duration:  float
    width:     int = 1080
    height:    int = 1920


class FileResponse(BaseModel):
    url:      str
    size_mb:  float
    duration: float
    width:    int
    height:   int


class CleanRequest(BaseModel):
    job_id:   str
    duration: float
    music:    MusicOptions | None = None


class PreviewRequest(ComposeRequest):
    at: float | None = None                 # seconds; None = just before the first word


class PreviewResponse(BaseModel):
    url:     str
    at:      float
    seconds: float


def _check_style(style: str) -> None:
    if style not in CAPTION_STYLES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid caption style. Choose from: {CAPTION_STYLES}",
        )


def _opts(o: BaseModel | None) -> dict | None:
    return o.model_dump() if o else None


def _run(fn):
    try:
        return fn()
    except FileNotFoundError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/render", response_model=ComposeResponse)
def render(req: ComposeRequest):
    """
    Step 6: Combine picture + sound (+ music) + captions → final MP4.
    """
    _check_style(req.caption_style)
    result = _run(lambda: ffmpeg_service.compose_final(
        job_id=req.job_id,
        caption_style=req.caption_style,
        duration=req.duration,
        caption_options=_opts(req.caption_options),
        music=_opts(req.music),
    ))
    return ComposeResponse(
        final_url=result["final_url"],
        size_mb=result["size_mb"],
        duration=result["duration"],
        width=result["width"],
        height=result["height"],
    )


@router.post("/clean", response_model=FileResponse)
def render_clean(req: CleanRequest):
    """The video with no captions burned in (music still mixed if chosen)."""
    r = _run(lambda: ffmpeg_service.compose_clean(req.job_id, req.duration, music=_opts(req.music)))
    return FileResponse(**{k: r[k] for k in FileResponse.model_fields})


@router.post("/overlay", response_model=FileResponse)
def render_overlay(req: ComposeRequest):
    """Captions alone on transparency (ProRes 4444 .mov) for a video editor."""
    _check_style(req.caption_style)
    r = _run(lambda: ffmpeg_service.compose_overlay(
        req.job_id, req.caption_style, req.duration, caption_options=_opts(req.caption_options)))
    return FileResponse(**{k: r[k] for k in FileResponse.model_fields})


@router.post("/preview", response_model=PreviewResponse)
def render_preview(req: PreviewRequest):
    """A few seconds of the real render at quarter size — for judging a style."""
    _check_style(req.caption_style)
    r = _run(lambda: ffmpeg_service.compose_preview(
        req.job_id, req.caption_style, req.duration,
        caption_options=_opts(req.caption_options), music=_opts(req.music), at=req.at))
    return PreviewResponse(**r)


@router.get("/{job_id}/captions.{fmt}")
def caption_file(job_id: str, fmt: str, style: str = "hormozi", position: str = "bottom",
                 size: str = "normal", highlight: str | None = None, uppercase: bool = False,
                 duration: float | None = None):
    """Download the captions as a file: srt | vtt | ass (styled) | json (per word).

    A GET with the options in the query so a plain <a download> link works.
    """
    if fmt == "ass":
        _check_style(style)
    opts = {"position": position, "size": size, "highlight": highlight or None, "uppercase": uppercase}
    text, media_type = _run(lambda: ffmpeg_service.export_captions(job_id, fmt, style, opts, duration))
    return Response(
        content=text.encode("utf-8"),
        media_type=f"{media_type}; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="captions.{fmt}"'},
    )
