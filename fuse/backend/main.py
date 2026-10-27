from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager

from config import OUTPUTS_DIR, ASSETS_DIR
from routers import script, audio, video, align, compose, progress, captions
from services import tts_service


@asynccontextmanager
async def lifespan(app: FastAPI):
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    yield


app = FastAPI(
    title="video-wok API",
    version="1.0.0",
    description="AI-powered short-form video generation pipeline",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],  # Vite dev server
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve generated output files as static
app.mount("/outputs", StaticFiles(directory=str(OUTPUTS_DIR)), name="outputs")
app.mount("/assets", StaticFiles(directory=str(ASSETS_DIR)), name="assets")

# ── Routers ──────────────────────────────────────────────────────────────────
app.include_router(script.router,  prefix="/api/script",  tags=["Script"])
app.include_router(audio.router,   prefix="/api/audio",   tags=["Audio"])
app.include_router(video.router,   prefix="/api/video",   tags=["Video"])
app.include_router(align.router,   prefix="/api/align",   tags=["Align"])
app.include_router(compose.router, prefix="/api/compose", tags=["Compose"])
app.include_router(progress.router, prefix="/api/progress", tags=["Progress"])
# Caption a video you already have: its own job kind, sharing compose's exports.
app.include_router(captions.router, prefix="/api/captions", tags=["Captions"])


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "video-wok API v1.0.0"}
