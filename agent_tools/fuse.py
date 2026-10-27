"""Fuse's video pipeline as agent tools.

Fuse (vendored in `fuse/`) is a FastAPI app with two lanes: Studio, the 9:16
brainrot/explainer flow (script -> narration -> alignment -> background ->
captions), and Brand, short-form built from a client's own asset kit. Each tool
here calls the same router function the UI's endpoint does, so validation and
error messages match what a person clicking through the app would get. See
fuse/SYSTEM.md and fuse/BRANDS.md for what each step does internally.

Fuse imports its own modules top-level (`config`, `services`, `brand`), so the
first tool call puts `fuse/backend` on sys.path. Every artifact lands in
`fuse/backend/outputs/<job_id>/`; results carry both the URL the UI uses and the
local path.
"""
from __future__ import annotations

import sys
from pathlib import Path

from agent_tools.registry import tool

FUSE_BACKEND = Path(__file__).resolve().parent.parent / "fuse" / "backend"
OUTPUTS_DIR = FUSE_BACKEND / "outputs"

LENGTHS = ["15 seconds", "30 seconds", "60 seconds", "90 seconds"]
TONES = ["documentary", "intrigue", "explainer", "hype"]
CAPTION_STYLES = ["hormozi", "karaoke", "pop", "two_word"]

_JOB = {"type": "string", "description": "Job id returned by fuse_write_script; names the output folder"}
_SCRIPT = {"type": "string", "description": "The narration script, as returned by fuse_write_script"}
_DURATION = {"type": "number", "description": "Narration length in seconds, from fuse_narrate"}


def _backend() -> None:
    p = str(FUSE_BACKEND)
    if p not in sys.path:
        sys.path.insert(0, p)


def _with_paths(d: dict) -> dict:
    """Add a local `*_path` next to every `/outputs/...` URL in a result."""
    out = dict(d)
    for k, v in d.items():
        if isinstance(v, str) and v.startswith("/outputs/"):
            base = k.removesuffix("url").rstrip("_")  # audio_url -> audio_path, url -> path
            out[f"{base}_path" if base else "path"] = str(OUTPUTS_DIR / v.removeprefix("/outputs/"))
    return out


# ── Studio ──────────────────────────────────────────────────────────────────


@tool(
    "fuse_list_options",
    "List what the Studio pipeline accepts: script tones and lengths, narration voices, "
    "background clip categories and caption styles.",
    group="fuse.studio",
)
def list_options() -> dict:
    _backend()
    from routers import audio, script, video

    return {
        "tones": script.tones(),
        "lengths": LENGTHS,
        "voices": [{k: v[k] for k in ("id", "name", "engine")} for v in audio.get_voices()["voices"]],
        "background_categories": video.get_categories()["categories"],
        "caption_styles": CAPTION_STYLES,
    }


@tool(
    "fuse_write_script",
    "Write a short-form narration script for a topic (Groq LLM). Starts a new job and returns its "
    "job_id, the script, a background video prompt and the word count against the target window.",
    {
        "topic": {"type": "string"},
        "length": {"type": "string", "enum": LENGTHS},
        "tone": {"type": "string", "enum": TONES},
    },
    required=("topic",),
    group="fuse.studio",
)
def write_script(topic: str, length: str = "60 seconds", tone: str = "documentary") -> dict:
    _backend()
    from routers import script

    return script.generate(script.ScriptRequest(topic=topic, length=length, tone=tone)).model_dump()


@tool(
    "fuse_use_script",
    "Start a job from a script you wrote yourself instead of generating one. Cleans it for TTS "
    "(stage directions, markdown, odd punctuation) and returns the same fields as fuse_write_script.",
    {"script": {"type": "string"}, "length": {"type": "string", "enum": LENGTHS}},
    required=("script",),
    group="fuse.studio",
)
def use_script(script: str, length: str = "60 seconds") -> dict:
    _backend()
    from routers import script as script_router

    return script_router.custom(script_router.CustomScriptRequest(script=script, length=length)).model_dump()


@tool(
    "fuse_narrate",
    "Voice the script into the job's audio.wav. voice_id comes from fuse_list_options: a local "
    "F5-TTS clone, or 'orpheus:<name>' for an Orpheus preset voice. Returns duration_seconds.",
    {
        "job_id": _JOB,
        "script": _SCRIPT,
        "voice_id": {"type": "string"},
        "speed": {"type": "number", "description": "F5-TTS speed, default 0.85"},
    },
    required=("job_id", "script", "voice_id"),
    group="fuse.studio",
)
def narrate(job_id: str, script: str, voice_id: str, speed: float = 0.85) -> dict:
    _backend()
    from routers import audio

    req = audio.AudioRequest(job_id=job_id, script=script, voice_id=voice_id, speed=speed)
    return _with_paths(audio.generate(req).model_dump())


@tool(
    "fuse_align",
    "Force-align the job's narration to its script (WhisperX) for word-level caption timing. "
    "Run after fuse_narrate and before fuse_render. low_confidence means the audio does not match the script.",
    {"job_id": _JOB, "script": _SCRIPT},
    required=("job_id", "script"),
    group="fuse.studio",
)
def align(job_id: str, script: str) -> dict:
    _backend()
    from routers import align as align_router

    r = align_router.run_alignment(align_router.AlignRequest(job_id=job_id, script=script))
    # The word list is for the caption renderer, not for the agent's context.
    return {k: v for k, v in r.model_dump().items() if k != "words"}


@tool(
    "fuse_background_preset",
    "Build the background from gameplay clips in a preset category (free, no GPU), looped to the "
    "narration length. clip picks one file in the category; omit it to stitch the whole category.",
    {"job_id": _JOB, "category": {"type": "string"}, "duration": _DURATION, "clip": {"type": "string"}},
    required=("job_id", "category", "duration"),
    group="fuse.studio",
)
def background_preset(job_id: str, category: str, duration: float, clip: str | None = None) -> dict:
    _backend()
    from routers import video

    req = video.PresetRequest(job_id=job_id, category=category, duration=duration, clip=clip)
    return _with_paths(video.use_preset(req).model_dump(exclude_none=True))


@tool(
    "fuse_background_ai_images",
    "Build the background from local SDXL stills, one per ~5 s of narration (needs CUDA and the "
    "downloaded image models). layout 'split' puts the stills over gameplay from `category`.",
    {
        "job_id": _JOB,
        "script": _SCRIPT,
        "duration": _DURATION,
        "layout": {"type": "string", "enum": ["images", "split"]},
        "ken_burns": {"type": "boolean"},
        "category": {"type": "string"},
        "clip": {"type": "string"},
        "seed": {"type": "integer"},
    },
    required=("job_id", "script", "duration"),
    group="fuse.studio",
)
def background_ai_images(job_id: str, script: str, duration: float, layout: str = "images", ken_burns: bool = True,
                         category: str | None = None, clip: str | None = None, seed: int | None = None) -> dict:
    _backend()
    from routers import video

    req = video.AIImagesRequest(job_id=job_id, script=script, duration=duration, seed=seed, layout=layout,
                                ken_burns=ken_burns, category=category, clip=clip)
    return _with_paths(video.generate_ai_images(req).model_dump(exclude_none=True))


@tool(
    "fuse_background_manim",
    "Build a Manim explainer animation as the background, timed to the narration's sentences "
    "(CPU). Run fuse_align first, or the beats are spaced evenly.",
    {"job_id": _JOB, "script": _SCRIPT, "duration": _DURATION},
    required=("job_id", "script", "duration"),
    group="fuse.studio",
)
def background_manim(job_id: str, script: str, duration: float) -> dict:
    _backend()
    from routers import video

    req = video.ManimRequest(job_id=job_id, script=script, duration=duration)
    return _with_paths(video.generate_manim(req).model_dump(exclude_none=True))


@tool(
    "fuse_background_kling",
    "Generate the background video with the Kling API from the video_prompt fuse_write_script "
    "returned. PAID: costs API credits on every call.",
    {"job_id": _JOB, "video_prompt": {"type": "string"}, "duration": _DURATION},
    required=("job_id", "video_prompt", "duration"),
    group="fuse.studio",
)
def background_kling(job_id: str, video_prompt: str, duration: float) -> dict:
    _backend()
    from routers import video

    req = video.KlingRequest(job_id=job_id, video_prompt=video_prompt, duration=duration)
    return _with_paths(video.generate_kling(req).model_dump(exclude_none=True))


@tool(
    "fuse_render",
    "Burn animated captions over background + narration into the final 9:16 MP4. "
    "Needs fuse_narrate, fuse_align and one fuse_background_* step done for this job.",
    {
        "job_id": _JOB,
        "caption_style": {"type": "string", "enum": CAPTION_STYLES},
        "duration": _DURATION,
        "position": {"type": "string", "enum": ["bottom", "middle", "top"]},
        "size": {"type": "string", "enum": ["small", "normal", "large"]},
        "highlight": {"type": "string", "description": "'#RRGGBB' highlight colour for hormozi/karaoke"},
    },
    required=("job_id", "caption_style", "duration"),
    group="fuse.studio",
)
def render(job_id: str, caption_style: str, duration: float, position: str = "bottom", size: str = "normal",
           highlight: str | None = None) -> dict:
    _backend()
    from routers import compose

    opts = compose.CaptionOptions(position=position, size=size, highlight=highlight)
    req = compose.ComposeRequest(job_id=job_id, caption_style=caption_style, duration=duration, caption_options=opts)
    return _with_paths(compose.render(req).model_dump())


@tool(
    "fuse_make_video",
    "Run the whole Studio pipeline in one call: script, narration, alignment, a preset gameplay "
    "background and captions. Returns the job_id, the script and the final video.",
    {
        "topic": {"type": "string"},
        "voice_id": {"type": "string"},
        "category": {"type": "string", "description": "Background category from fuse_list_options"},
        "length": {"type": "string", "enum": LENGTHS},
        "tone": {"type": "string", "enum": TONES},
        "caption_style": {"type": "string", "enum": CAPTION_STYLES},
    },
    required=("topic", "voice_id", "category"),
    group="fuse.studio",
)
def make_video(topic: str, voice_id: str, category: str, length: str = "60 seconds", tone: str = "documentary",
               caption_style: str = "hormozi") -> dict:
    s = write_script(topic, length, tone)
    job, text = s["job_id"], s["script"]
    seconds = narrate(job, text, voice_id)["duration_seconds"]
    aligned = align(job, text)
    background_preset(job, category, seconds)
    final = render(job, caption_style, seconds)
    return {"job_id": job, "script": text, "low_confidence_alignment": aligned["low_confidence"], **final}


# ── Brand ───────────────────────────────────────────────────────────────────
# The Brand lane has no UI or HTTP routes in video-wok; these tools call the
# vendored `brand` package (fuse/backend/brand/) directly.


@tool(
    "fuse_brand_catalog",
    "List what the Brand pipeline can cast with: client kits, formats (with the copy each role takes) "
    "and trend packs.",
    group="fuse.brand",
)
def brand_catalog() -> dict:
    _backend()
    from brand import formats, kit, packs

    return {"kits": kit.list_kits(),
            "formats": [f.summary() for f in formats.list_formats()],
            "packs": packs.catalog()}


@tool(
    "fuse_brand_cast",
    "Cast a brief into a branded video document. `sheet` is a cast sheet: "
    "brand (kit slug), format, ratio, seconds and copy (role -> blocks of template slots); see "
    "fuse/BRANDS.md. Returns the job state: beats, cast notes and lint issues.",
    {"sheet": {"type": "object"}},
    required=("sheet",),
    group="fuse.brand",
)
def brand_cast(sheet: dict) -> dict:
    _backend()
    from brand import job as job_mod

    # state() can render a contact sheet too; the agent reads text, so skip the frames.
    return job_mod.create(sheet).state(render_frames=False)


@tool(
    "fuse_brand_edit",
    "Apply beat edits to a brand job. Each edit names a beat and any of: copy, template, bg, "
    "assets, transition_out, seconds, drop. Refusals come back by name and change nothing.",
    {"job_id": {"type": "string"}, "edits": {"type": "array", "items": {"type": "object"}}},
    required=("job_id", "edits"),
    group="fuse.brand",
)
def brand_edit(job_id: str, edits: list[dict]) -> dict:
    _backend()
    from brand import job as job_mod

    return job_mod.load(job_id).edit(edits)


@tool(
    "fuse_brand_render",
    "Render a brand job's document to MP4 (deterministic, no model calls).",
    {"job_id": {"type": "string"}},
    required=("job_id",),
    group="fuse.brand",
)
def brand_render(job_id: str) -> dict:
    _backend()
    from brand import job as job_mod
    from services import progress_service

    try:
        result = job_mod.load(job_id).render(
            on_progress=lambda stage, pct, msg: progress_service.report(job_id, stage, pct, msg))
    finally:
        progress_service.clear(job_id)
    return _with_paths({**result, "final_url": result["url"]})
