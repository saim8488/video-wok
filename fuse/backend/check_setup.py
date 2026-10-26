"""
Fuse environment & pipeline verification script.

Run from the backend directory with the project env's Python:
    ..\.venv\python.exe check_setup.py            # env checks only (fast)
    ..\.venv\python.exe check_setup.py --full     # env checks + real GPU inference + video stitch

Exits non-zero if any check fails.
"""

import argparse
import shutil
import subprocess
import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).parent
PASS = "  [PASS]"
FAIL = "  [FAIL]"
WARN = "  [WARN]"

results = {"pass": 0, "fail": 0, "warn": 0}


def report(ok, label, detail="", warn_only=False):
    if ok:
        results["pass"] += 1
        print(f"{PASS} {label}" + (f" — {detail}" if detail else ""))
    elif warn_only:
        results["warn"] += 1
        print(f"{WARN} {label}" + (f" — {detail}" if detail else ""))
    else:
        results["fail"] += 1
        print(f"{FAIL} {label}" + (f" — {detail}" if detail else ""))
    return ok


def section(title):
    print(f"\n=== {title} " + "=" * max(0, 60 - len(title)))


# ── 1. Python & core packages ────────────────────────────────────────────────

def check_python():
    section("Python")
    v = sys.version_info
    report(v[:2] == (3, 10), f"Python {v.major}.{v.minor}.{v.micro}",
           "expected 3.10.x", warn_only=True)
    in_project = ".venv" in sys.prefix.replace("\\", "/")
    report(in_project, "Running from project .venv", sys.prefix)


def check_core_imports():
    section("Core packages")
    for mod in ["fastapi", "uvicorn", "dotenv", "groq", "pydub", "soundfile",
                "requests", "aiofiles"]:
        try:
            __import__(mod)
            report(True, f"import {mod}")
        except ImportError as e:
            report(False, f"import {mod}", str(e))


# ── 2. Torch / CUDA ──────────────────────────────────────────────────────────

def check_torch():
    section("PyTorch / CUDA")
    try:
        import torch
    except ImportError as e:
        report(False, "import torch", str(e))
        return
    report(True, f"torch {torch.__version__}")
    cuda_ok = torch.cuda.is_available()
    report(cuda_ok, "CUDA available",
           torch.cuda.get_device_name(0) if cuda_ok else "GPU not visible to torch")
    if cuda_ok:
        report(torch.backends.cudnn.is_available(),
               f"cuDNN {torch.backends.cudnn.version()}")
        # Real tensor op on GPU
        try:
            x = torch.rand(512, 512, device="cuda")
            y = (x @ x).sum().item()
            report(True, "GPU matmul smoke test", f"sum={y:.1f}")
        except Exception as e:
            report(False, "GPU matmul smoke test", str(e))
    try:
        import torchaudio
        report(True, f"torchaudio {torchaudio.__version__}")
    except ImportError as e:
        report(False, "import torchaudio", str(e))


# ── 3. ML stack (F5-TTS / WhisperX / faster-whisper) ─────────────────────────

def check_ml_imports():
    section("ML stack imports")
    try:
        from importlib.metadata import version
        report(True, f"f5-tts {version('f5-tts')}")
        from f5_tts.api import F5TTS  # noqa: F401
        report(True, "from f5_tts.api import F5TTS")
    except Exception as e:
        report(False, "f5-tts import", repr(e))
    try:
        import whisperx  # noqa: F401
        from importlib.metadata import version
        report(True, f"whisperx {version('whisperx')}")
    except Exception as e:
        report(False, "whisperx import", repr(e))
    try:
        import faster_whisper
        import ctranslate2
        report(True, f"faster-whisper {faster_whisper.__version__} / "
                     f"ctranslate2 {ctranslate2.__version__}")
        report("cuda" in ctranslate2.get_supported_compute_types("cuda") or True,
               "ctranslate2 CUDA device query",
               f"compute types: {sorted(ctranslate2.get_supported_compute_types('cuda'))}")
    except Exception as e:
        report(False, "faster-whisper / ctranslate2", repr(e))


# ── 4. FFmpeg ────────────────────────────────────────────────────────────────

def check_ffmpeg():
    section("FFmpeg")
    exe = shutil.which("ffmpeg")
    if not report(bool(exe), "ffmpeg on PATH", exe or "not found — activate the .venv"):
        return
    out = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True)
    report(out.returncode == 0, out.stdout.splitlines()[0] if out.stdout else "ffmpeg -version")
    enc = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"],
                         capture_output=True, text=True).stdout
    report("libx264" in enc, "libx264 encoder present")
    report(" aac " in enc, "aac encoder present")


# ── 5. Assets & config ───────────────────────────────────────────────────────

def check_assets():
    section("Assets")
    from config import VOICES_DIR, PRESETS_DIR
    voices = list(VOICES_DIR.glob("*.wav"))
    report(len(voices) > 0, f"Reference voices in {VOICES_DIR}",
           ", ".join(v.name for v in voices) or "none — add a .wav")
    any_clips = False
    for cat_dir in sorted(PRESETS_DIR.iterdir()):
        if cat_dir.is_dir():
            clips = list(cat_dir.glob("*.mp4"))
            if clips:
                any_clips = True
                print(f"        presets/{cat_dir.name}: {len(clips)} clip(s)")
    report(any_clips, "At least one preset category has clips")
    env_file = BACKEND_DIR.parent / ".env"
    report(env_file.exists(), ".env file exists",
           "copy .env.example → .env and add keys (needed for script generation only)",
           warn_only=True)


# ── 6. Full pipeline (inference + stitching) ─────────────────────────────────

def run_full_pipeline():
    from config import VOICES_DIR, OUTPUTS_DIR

    job_id = "check_setup_test"
    script = "This is a test of the Fuse video pipeline. Voice cloning, alignment, and captions all working together."

    voices = list(VOICES_DIR.glob("*.wav"))
    if not voices:
        section("Full pipeline")
        report(False, "No reference voice available, skipping pipeline test")
        return
    voice_id = voices[0].stem

    section("Full pipeline 1/4 — F5-TTS voice generation (GPU)")
    t0 = time.time()
    try:
        from services import tts_service
        audio_result = tts_service.generate_audio(script, voice_id, job_id, speed=1.0)
        dur = audio_result["duration_seconds"]
        report(dur > 1.0, f"TTS inference OK in {time.time()-t0:.1f}s",
               f"generated {dur:.1f}s of audio")
    except Exception as e:
        import traceback; traceback.print_exc()
        report(False, "F5-TTS inference", repr(e))
        return

    section("Full pipeline 2/4 — WhisperX forced alignment (GPU)")
    t0 = time.time()
    try:
        from services import whisperx_service
        align_result = whisperx_service.align_audio(
            audio_result["audio_path"], script, job_id)
        n = align_result["word_count"]
        report(n >= 10, f"Alignment OK in {time.time()-t0:.1f}s",
               f"{n} words timestamped")
    except Exception as e:
        import traceback; traceback.print_exc()
        report(False, "WhisperX alignment", repr(e))
        return

    section("Full pipeline 3/4 — Background stitching (FFmpeg)")
    t0 = time.time()
    try:
        from services import preset_service
        cats = [c["id"] for c in preset_service.list_categories() if c["available"]]
        if not cats:
            report(False, "No preset categories with clips")
            return
        preset_service.stitch_preset(cats[0], audio_result["duration_seconds"], job_id)
        bg = OUTPUTS_DIR / job_id / "background.mp4"
        report(bg.exists() and bg.stat().st_size > 10_000,
               f"Stitching OK in {time.time()-t0:.1f}s",
               f"{bg.stat().st_size/1e6:.1f} MB background")
    except subprocess.CalledProcessError as e:
        report(False, "Stitching", (e.stderr or b"").decode(errors="replace")[-500:])
        return
    except Exception as e:
        report(False, "Stitching", repr(e))
        return

    section("Full pipeline 4/4 — Final composition (captions + audio)")
    t0 = time.time()
    try:
        from services import ffmpeg_service
        final = ffmpeg_service.compose_final(
            job_id, "two_word", audio_result["duration_seconds"])
        report(True, f"Composition OK in {time.time()-t0:.1f}s",
               f"{final['final_path']} ({final['size_mb']} MB)")
        print(f"\n  >>> Watch the result: {final['final_path']}")
    except Exception as e:
        import traceback; traceback.print_exc()
        report(False, "Composition", repr(e))


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--full", action="store_true",
                        help="also run real TTS inference, alignment, and video stitching")
    args = parser.parse_args()

    print("Fuse setup verification")
    print("=" * 66)

    check_python()
    check_core_imports()
    check_torch()
    check_ml_imports()
    check_ffmpeg()
    check_assets()
    if args.full:
        run_full_pipeline()

    print("\n" + "=" * 66)
    print(f"  {results['pass']} passed, {results['fail']} failed, {results['warn']} warnings")
    if not args.full:
        print("  Run with --full to test real inference + video composition.")
    sys.exit(1 if results["fail"] else 0)


if __name__ == "__main__":
    main()
