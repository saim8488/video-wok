import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# ── Model / Cache Locations ──────────────────────────────────────────────────
# Keep every downloaded model inside the project folder — nothing on C:.
# Must be set before torch / huggingface / whisperx are imported anywhere.
_PROJECT_ROOT = Path(__file__).parent.parent
CACHE_DIR = _PROJECT_ROOT / ".cache"
os.environ.setdefault("HF_HOME",    str(CACHE_DIR / "huggingface"))  # F5-TTS, Whisper models
os.environ.setdefault("TORCH_HOME", str(CACHE_DIR / "torch"))        # WhisperX alignment models

# ── API Keys ────────────────────────────────────────────────────────────────
GROQ_API_KEY        = os.getenv("GROQ_API_KEY", "")
# Second key dedicated to TTS (Orpheus) so script + speech quotas don't collide;
# falls back to the main key if not set.
GROQ_API_KEY_2      = os.getenv("GROQ_API_KEY_2", "") or GROQ_API_KEY
KLING_API_KEY       = os.getenv("KLING_API_KEY", "")
SILICONFLOW_API_KEY = os.getenv("SILICONFLOW_API_KEY", "")
PIAPI_API_KEY       = os.getenv("PIAPI_API_KEY", "")

# ── Directory Paths ──────────────────────────────────────────────────────────
BASE_DIR    = Path(__file__).parent
ASSETS_DIR  = BASE_DIR / "assets"
VOICES_DIR  = ASSETS_DIR / "voices"
PRESETS_DIR = ASSETS_DIR / "presets"
FONTS_DIR   = ASSETS_DIR / "fonts"
VOICE_SAMPLES_DIR = ASSETS_DIR / "voice_samples"   # pre-generated preview clips for API voices
OUTPUTS_DIR = BASE_DIR / "outputs"

# Create all directories on startup
for _d in [VOICES_DIR, PRESETS_DIR, FONTS_DIR, VOICE_SAMPLES_DIR, OUTPUTS_DIR]:
    _d.mkdir(parents=True, exist_ok=True)

# ── Groq / LLM Settings ──────────────────────────────────────────────────────
GROQ_MODEL          = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
GROQ_FALLBACK_MODEL = "llama-3.3-70b-versatile"
# The one model call that needs eyes: brand/extract.py reading a reference reel
# (Phase 8). Separate from GROQ_MODEL because the text models refuse an image
# part outright ("content must be a string"), and there is no fallback — a text
# model cannot stand in for a model that looks at frames. On the on-demand tier
# this model is capped at 1000 output tokens a *minute*, so the reply is kept
# compact and `GROQ_VISION_MAX_TOKENS` stays under that cap or the call 429s
# before it starts.
GROQ_VISION_MODEL      = os.getenv("GROQ_VISION_MODEL", "qwen/qwen3.8-27b")
GROQ_VISION_MAX_TOKENS = int(os.getenv("GROQ_VISION_MAX_TOKENS", "900"))
GROQ_TEMP_SCRIPT    = 0.9
GROQ_TEMP_PROMPT    = 0.7
SCRIPT_MAX_RETRIES  = 2   # extra attempts when the script misses the word-count window

# ── TTS Settings ─────────────────────────────────────────────────────────────
TTS_DEFAULT_SPEED = 0.85
TTS_SEED          = 42

# Orpheus (second TTS engine, served via Groq API — uses GROQ_API_KEY_2)
ORPHEUS_MODEL     = "canopylabs/orpheus-v1-english"
ORPHEUS_VOICES    = ["autumn", "diana", "hannah", "austin", "daniel", "troy"]
ORPHEUS_MAX_CHARS = 190   # API rejects inputs over ~200 chars; scripts are chunked

# ── FFmpeg ───────────────────────────────────────────────────────────────────
# Caption burning needs an FFmpeg with libass; the conda-forge build has none,
# so we prefer the static build bundled with the imageio-ffmpeg pip package.
def _resolve_ffmpeg() -> str:
    exe = os.getenv("FFMPEG_EXE")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"

FFMPEG_EXE = _resolve_ffmpeg()

# ── LaTeX ────────────────────────────────────────────────────────────────────
# Manim renders MathTex/Tex by shelling out to `latex` and then `dvisvgm`, so
# both must be on PATH. MiKTeX's user-scope installer frequently does NOT
# register itself there — same class of problem as the FFmpeg resolution above,
# so it gets the same treatment: find it ourselves and prepend it to PATH for
# this process, rather than requiring the user to fix their environment.
# Text/MarkupText scenes never need this; only MathTex and Tex do.
_LATEX_CANDIDATES = [
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/MiKTeX/miktex/bin/x64",
    Path("C:/Program Files/MiKTeX/miktex/bin/x64"),
    Path("C:/Program Files (x86)/MiKTeX/miktex/bin"),
    Path(os.environ.get("APPDATA", "")) / "TinyTeX/bin/windows",
    CACHE_DIR / "tinytex/bin/windows",
]


def _resolve_latex_dir() -> str | None:
    """Directory holding latex.exe + dvisvgm.exe, or None if there is no TeX."""
    override = os.getenv("LATEX_DIR")
    if override:
        return override
    import shutil
    found = shutil.which("latex") or shutil.which("pdflatex")
    if found:
        return str(Path(found).parent)
    for d in _LATEX_CANDIDATES:
        if (d / "latex.exe").exists() or (d / "pdflatex.exe").exists():
            return str(d)
    return None


LATEX_DIR = _resolve_latex_dir()
if LATEX_DIR:
    # Prepend so a resolved install wins over a broken stub earlier on PATH.
    os.environ["PATH"] = LATEX_DIR + os.pathsep + os.environ.get("PATH", "")

# ── Video / Output Settings ──────────────────────────────────────────────────
VIDEO_WIDTH      = 1080
VIDEO_HEIGHT     = 1920   # 9:16
CAPTION_STYLES   = ["hormozi", "karaoke", "pop", "two_word"]

# ── Local AI backgrounds (SDXL + 4-step LoRA) ────────────────────────────────
# 768x1344 is the SDXL bucket closest to 9:16 (0.571 vs 0.5625). Going lower is
# tempting for speed but SDXL was trained near 1024² and composition falls apart
# below ~768 — and the saving is only ~1s/image. The result is upscaled to
# 1080x1920 during the Ken Burns pass, which the zoom hides.
IMAGE_WIDTH         = int(os.getenv("IMAGE_WIDTH", "768"))
IMAGE_HEIGHT        = int(os.getenv("IMAGE_HEIGHT", "1344"))
IMAGE_STEPS         = int(os.getenv("IMAGE_STEPS", "4"))   # 4-step distillation
IMAGE_SECONDS_EACH  = 5.0    # one still per ~5s of narration
IMAGE_MAX_COUNT     = 20     # ceiling for a 90s script

# Split-screen layout: AI stills on top, gameplay underneath. The stills are
# generated square (SDXL's strongest bucket) and cropped to the half-frame,
# rather than generating an odd 9:8 aspect the model was never trained on.
SPLIT_TOP_FRACTION  = float(os.getenv("SPLIT_TOP_FRACTION", "0.5"))
SPLIT_IMAGE_SIZE    = 1024   # square generation size for the split layout
CAPTION_FONT     = os.getenv("CAPTION_FONT", "Arial Black")   # family name of a font in assets/fonts

# Captioning an uploaded video transcribes it with no script to lean on, so it
# uses a bigger Whisper than alignment's "base": "small" is the sweet spot on an
# 8GB card (~1GB fp16). "medium" is more accurate on accents and jargon, and
# slower; "large-v3" needs most of the card.
CAPTION_WHISPER_MODEL = os.getenv("CAPTION_WHISPER_MODEL", "small")

# Background music under the narration: default level, and how far it dips
# while someone is speaking when ducking is on (sidechain compression).
MUSIC_DEFAULT_VOLUME = 0.25
# Background categories are discovered by scanning assets/presets/ — see preset_service.py
