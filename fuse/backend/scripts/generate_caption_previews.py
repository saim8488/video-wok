"""Render a short real preview loop for every caption style.

Run from the project root:
    .venv\\python.exe backend\\scripts\\generate_caption_previews.py [--force]

Each style renders a fixed phrase with fake word timings over a dark
background — through the exact same ASS/libass pipeline as final videos, so
the preview cards in the frontend are pixel-accurate. Outputs land in
backend/assets/caption_previews/<style>.mp4 and are skipped unless --force.
Rerun after adding a style to CAPTION_STYLES.
"""
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, str(Path(__file__).parent.parent))

from config import ASSETS_DIR, CAPTION_STYLES, FFMPEG_EXE
from services import caption_service

PREVIEWS_DIR = ASSETS_DIR / "caption_previews"

# ~3s phrase, evenly timed — long enough to show the highlight/fill/bounce
PHRASE = ["YOUR", "CAPTIONS", "WILL", "LOOK", "EXACTLY", "LIKE", "THIS"]
WORD_SECS = 0.42


def _fake_words() -> list[dict]:
    words, t = [], 0.15
    for w in PHRASE:
        words.append({"word": w, "start": round(t, 2), "end": round(t + WORD_SECS - 0.04, 2)})
        t += WORD_SECS
    return words


def render_preview(style: str, force: bool = False) -> Path | None:
    out = PREVIEWS_DIR / f"{style}.mp4"
    if out.exists() and not force:
        return out

    ass_path = PREVIEWS_DIR / f"{style}.ass"
    # Previews are portrait like the real thing; middle position so the text
    # is visible in a small card without cropping
    caption_service.build_ass(_fake_words(), style, ass_path, options={"position": "middle"})
    fonts_dir = caption_service.ensure_fonts()

    duration = round(len(PHRASE) * WORD_SECS + 0.4, 2)
    fonts = str(fonts_dir).replace("\\", "/").replace(":", "\\:")
    result = subprocess.run([
        FFMPEG_EXE, "-y",
        "-f", "lavfi", "-i", f"color=c=0x14141e:s=1080x1920:d={duration}",
        "-vf", f"subtitles={ass_path.name}:fontsdir='{fonts}',scale=270:480",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an",
        str(out),
    ], capture_output=True, text=True, cwd=str(PREVIEWS_DIR))

    ass_path.unlink(missing_ok=True)
    if result.returncode != 0:
        print(f"  {style:<10} FAILED:\n{result.stderr[-800:]}")
        return None
    return out


def main() -> int:
    PREVIEWS_DIR.mkdir(parents=True, exist_ok=True)
    force = "--force" in sys.argv
    failed = []
    for style in CAPTION_STYLES:
        out = render_preview(style, force=force)
        if out:
            print(f"  {style:<10} → {out.name}")
        else:
            failed.append(style)

    if failed:
        print(f"\n❌ {len(failed)} preview(s) failed: {failed}")
        return 1
    print(f"\n✅ All {len(CAPTION_STYLES)} caption previews ready in assets/caption_previews/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
