import uuid
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from services import groq_service

router = APIRouter()


class ScriptRequest(BaseModel):
    topic: str
    length: str = "60 seconds"
    tone: str = "documentary"
    job_id: str | None = None   # Optional — frontend can pass existing job_id


class ScriptResponse(BaseModel):
    job_id:       str
    script:       str
    video_prompt: str
    word_count:   int
    target_min:   int   # word-count window the TTS calibration expects
    target_max:   int


class ValidateRequest(BaseModel):
    script: str
    length: str = "60 seconds"


class ValidateResponse(BaseModel):
    script:     str    # cleaned, TTS-safe version
    changed:    bool   # True when cleaning altered the user's text
    word_count: int
    target_min: int
    target_max: int


@router.get("/tones")
def tones():
    """List the available script tone presets."""
    return [
        {"id": tone_id, "label": cfg["label"]}
        for tone_id, cfg in groq_service.TONES.items()
    ]


@router.post("/generate", response_model=ScriptResponse)
def generate(req: ScriptRequest):
    """
    Step 1: Generate a short-form video script + Kling AI video prompt from a topic.
    """
    if not req.topic.strip():
        raise HTTPException(status_code=400, detail="Topic cannot be empty")

    if req.tone not in groq_service.TONES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid tone. Choose from: {list(groq_service.TONES)}",
        )

    try:
        script       = groq_service.generate_script(req.topic, req.length, req.tone)
        video_prompt = groq_service.generate_video_prompt(script)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Groq API error: {str(e)}")

    job_id = req.job_id or str(uuid.uuid4())
    lo, hi = groq_service._target_for(req.length)

    return ScriptResponse(
        job_id=job_id,
        script=script,
        video_prompt=video_prompt,
        word_count=groq_service.spoken_word_count(script),
        target_min=lo,
        target_max=hi,
    )


class CustomScriptRequest(BaseModel):
    script: str
    length: str = "60 seconds"


@router.post("/custom", response_model=ScriptResponse)
def custom(req: CustomScriptRequest):
    """
    Step 1 (alternative): use a user-written script instead of generating one.
    Cleans it for TTS safety and generates the Kling video prompt from it.
    """
    if not req.script.strip():
        raise HTTPException(status_code=400, detail="Script cannot be empty")

    cleaned = groq_service._clean_script(req.script)
    if not cleaned:
        raise HTTPException(status_code=400, detail="Script is empty after cleaning")

    try:
        video_prompt = groq_service.generate_video_prompt(cleaned)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Groq API error: {str(e)}")

    lo, hi = groq_service._target_for(req.length)
    return ScriptResponse(
        job_id=str(uuid.uuid4()),
        script=cleaned,
        video_prompt=video_prompt,
        word_count=groq_service.spoken_word_count(cleaned),
        target_min=lo,
        target_max=hi,
    )


@router.post("/validate", response_model=ValidateResponse)
def validate(req: ValidateRequest):
    """
    Normalize a user-edited (or pasted) script through the same TTS-safety
    cleaning as generated scripts: strips brackets/stage directions, markdown,
    labels, and unicode punctuation the voice engine and captions choke on.
    """
    if not req.script.strip():
        raise HTTPException(status_code=400, detail="Script cannot be empty")

    cleaned = groq_service._clean_script(req.script)
    lo, hi = groq_service._target_for(req.length)

    return ValidateResponse(
        script=cleaned,
        changed=cleaned != " ".join(req.script.split()),
        word_count=groq_service.spoken_word_count(cleaned),
        target_min=lo,
        target_max=hi,
    )
