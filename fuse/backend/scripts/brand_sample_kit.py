"""Build the sample brand Fuse ships with, so a first run is never grey cards.

A Brand lane with no kit renders every beat on a flat palette ground, and that
is what somebody opening the app for the first time saw: four identical dark
cards. This script makes a complete kit, `sample-northbound`, from scratch:

- seven b-roll plates and three product angles, painted by the local SDXL
  pipeline Studio already uses (DMD2, 4 steps, a few seconds each on the 3060 Ti);
- the product shots cut out of their white seamless by a flood fill from the
  corners, so they composite as objects rather than rectangles;
- two wordmark logos drawn with Pillow (a model draws lettering badly, and a logo
  that says "NORTHBUOND" is worse than none);
- one clip: a slow push over a plate, so video backdrops have something to show.

It is generated, so its rights are ours and `rights_confirmed` is true. It is
marked `"sample": true`, which the UI shows as a badge and nothing else reads.
`assets/brands/*` is gitignored, so the kit never reaches a commit — run this
once per install.

    .venv\\python.exe backend\\scripts\\brand_sample_kit.py
    .venv\\python.exe backend\\scripts\\brand_sample_kit.py --force
    .venv\\python.exe backend\\scripts\\brand_sample_kit.py --no-gpu

`--no-gpu` draws procedural placeholder plates instead of calling SDXL, for a
machine without a CUDA card. Console output is ASCII only.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
# Studio's `gpu_service` and `image_service` print emoji, and this runs under a
# cp1252 console without `start_backend.bat`'s PYTHONUTF8. Replace rather than
# crash on a status line.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass

import numpy as np                                  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter, ImageFont   # noqa: E402

from config import ASSETS_DIR, FFMPEG_EXE             # noqa: E402
from brand import kit as kit_mod                      # noqa: E402

SLUG = "sample-northbound"
FONT = ASSETS_DIR / "fonts" / "ariblk.ttf"

MANIFEST = {
    "name": "Northbound Coffee",
    "tone": ["dry", "confident", "unfussy"],
    "do_not": ["no exclamation marks", "never say 'game changer'"],
    "voice": "troy",
    "rights_confirmed": True,
    "sample": True,
}

STYLE = ("editorial product photography, natural light, shallow depth of field, "
         "high detail, no text, no people")

BROLL = {
    "kitchen_counter": "overhead shot of a rustic wooden kitchen counter with roasted coffee "
                       "beans spilled across it, morning window light",
    "pour_over": "hot water being poured into a pour-over coffee dripper, steam rising, "
                 "warm amber light, close up",
    "pantry_shelf": "a minimal scandinavian pantry shelf with glass jars of coffee beans, "
                    "soft daylight",
    "bean_macro": "macro shot of dark roasted coffee beans, rich oily texture, dramatic "
                  "side lighting",
    "grinder": "a vintage hand-crank coffee grinder on an oak table, morning light, cosy cafe",
    "two_mugs": "two ceramic mugs of black coffee on a linen tablecloth, top-down, soft shadows",
    "dawn_kitchen": "a modern kitchen at dawn with a kettle and coffee equipment, moody blue "
                    "tones, window light",
}

PRODUCT = {
    "tin_front": "a tall matte deep red cylindrical coffee canister with a black lid, side "
                 "view at eye level, standing upright, centered, isolated on a pure white "
                 "seamless background, studio lighting",
    "tin_angle": "a matte deep red cylindrical coffee tin with a black lid, three-quarter "
                 "view from slightly above, isolated on a pure white seamless background, "
                 "studio lighting",
    "tin_open": "an open matte deep red coffee tin full of dark roasted coffee beans, lid "
                "leaning against it, isolated on a pure white seamless background, studio "
                "lighting",
}

CLIP_FROM = "pour_over"
CLIP_SECONDS = 6.0


# ── Painting ────────────────────────────────────────────────────────────────

class Painter:
    """SDXL through Studio's own loader, so this script adds no new model."""

    def __init__(self):
        from services import gpu_service, image_service

        gpu_service.free_vram(keep="image", reason="sample brand kit")
        self.svc = image_service
        self.pipe = image_service._load_pipe()

    def paint(self, prompt: str, size: tuple[int, int], seed: int) -> Image.Image:
        import torch

        kwargs = {
            "prompt": f"{prompt}, {STYLE}",
            "negative_prompt": self.svc.NEGATIVE_PROMPT,
            "width": size[0], "height": size[1], "guidance_scale": 0.0,
            "generator": torch.Generator(device="cuda").manual_seed(seed),
        }
        if self.svc._lora_kind == "dmd2":
            kwargs["timesteps"] = self.svc._DMD2_TIMESTEPS
        else:
            kwargs["num_inference_steps"] = self.svc.IMAGE_STEPS
        return self.pipe(**kwargs).images[0]

    def close(self):
        self.svc.unload()


class Placeholder:
    """No GPU: a soft two-tone gradient per plate. Honest about being a placeholder."""

    def paint(self, prompt: str, size: tuple[int, int], seed: int) -> Image.Image:
        rng = np.random.default_rng(seed)
        a, b = rng.integers(20, 170, 3), rng.integers(40, 220, 3)
        w, h = size
        t = np.linspace(0, 1, w)[None, :, None] * 0.6 + np.linspace(0, 1, h)[:, None, None] * 0.4
        arr = (a * (1 - t) + b * t).astype(np.uint8)
        return Image.fromarray(np.broadcast_to(arr, (h, w, 3)).copy()).filter(
            ImageFilter.GaussianBlur(2))

    def close(self):
        pass


# ── Product cutouts ─────────────────────────────────────────────────────────

def cut_out(img: Image.Image, tolerance: int = 72, chroma: int = 30) -> Image.Image:
    """Remove a white seamless by flood fill from the edges, then feather the edge.

    A flood fill rather than a threshold: a threshold also punches holes in the
    product wherever it has a white highlight, which is exactly where a studio
    shot has them. Only light, colourless pixels *connected to the border* go.
    The tolerance is wide on purpose: SDXL paints a soft grey floor shadow under
    a product on "white seamless", and at 28 the first run kept it as a grey
    smear hanging off every tin. A red or black product is nowhere near it.
    """
    rgb = np.asarray(img.convert("RGB"), dtype=np.int16)
    h, w, _ = rgb.shape
    near_white = (rgb.min(axis=2) >= 255 - tolerance) & \
                 ((rgb.max(axis=2) - rgb.min(axis=2)) < chroma)
    background = np.zeros((h, w), dtype=bool)
    queue = deque((y, x) for y in (0, h - 1) for x in range(w))
    queue.extend((y, x) for x in (0, w - 1) for y in range(h))
    while queue:
        y, x = queue.popleft()
        if background[y, x] or not near_white[y, x]:
            continue
        background[y, x] = True
        if y > 0: queue.append((y - 1, x))
        if y < h - 1: queue.append((y + 1, x))
        if x > 0: queue.append((y, x - 1))
        if x < w - 1: queue.append((y, x + 1))
    alpha = Image.fromarray(np.where(background, 0, 255).astype(np.uint8))
    alpha = alpha.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(1.2))
    out = img.convert("RGBA")
    out.putalpha(alpha)
    bbox = alpha.point(lambda v: 255 if v > 16 else 0).getbbox()
    return out.crop(bbox) if bbox else out


# ── Logos ───────────────────────────────────────────────────────────────────

def wordmark(ink: tuple[int, int, int], rule: tuple[int, int, int]) -> Image.Image:
    """NORTHBOUND over COFFEE CO., on transparency. Drawn, not painted."""
    # Sized so the short edge clears `ingest.MIN_ASSET_EDGE` (400px): the first
    # version was 330px tall and ingest refused both logos as too soft.
    big = ImageFont.truetype(str(FONT), 230)
    small = ImageFont.truetype(str(FONT), 84)
    top, bottom = "NORTHBOUND", "COFFEE CO."
    tw = int(big.getlength(top))
    canvas = Image.new("RGBA", (tw + 120, 500), (0, 0, 0, 0))
    d = ImageDraw.Draw(canvas)
    d.text((60, 30), top, font=big, fill=ink + (255,))
    d.rectangle((60, 300, 60 + tw, 316), fill=rule + (255,))
    bw = int(small.getlength(bottom))
    d.text((60 + (tw - bw) // 2, 350), bottom, font=small, fill=ink + (255,))
    return canvas


# ── Clip ────────────────────────────────────────────────────────────────────

def push_clip(still: Path, out: Path, seconds: float = CLIP_SECONDS) -> None:
    """A slow push over one plate, 1920x1080. One input frame, as `zoompan` needs.

    ROADMAP.md records why: fed a looped input, `zoompan` restarts its zoom on
    every input frame. Here there is exactly one frame and `d` covers the clip.
    """
    frames = int(seconds * 30)
    vf = (f"scale=2688:-2,zoompan=z='min(zoom+0.0007,1.14)':"
          f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1920x1080:fps=30,"
          f"format=yuv420p")
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as errf:
        proc = subprocess.run([FFMPEG_EXE, "-y", "-hide_banner", "-i", str(still),
                               "-vf", vf, "-frames:v", str(frames), "-c:v", "libx264",
                               "-crf", "20", "-preset", "veryfast", str(out)],
                              stdout=subprocess.DEVNULL, stderr=errf)
        if proc.returncode != 0:
            errf.seek(0)
            raise RuntimeError(f"ffmpeg failed making the sample clip:\n{errf.read()[-1500:]}")


# ── Main ────────────────────────────────────────────────────────────────────

def main() -> int:
    ap = argparse.ArgumentParser(description="Build the sample brand kit")
    ap.add_argument("--force", action="store_true", help="repaint everything")
    ap.add_argument("--no-gpu", action="store_true", help="placeholder plates, no SDXL")
    ap.add_argument("--recut", action="store_true",
                    help="redo the product cutouts from the kept raw renders, no GPU")
    args = ap.parse_args()

    root = kit_mod.BRANDS_DIR / SLUG
    for role in kit_mod.ROLE_DIRS:
        (root / role).mkdir(parents=True, exist_ok=True)
    (root / kit_mod.MANIFEST).write_text(json.dumps(MANIFEST, indent=2) + "\n", encoding="utf-8")

    if args.recut:
        for raw in sorted((root / ".raw").glob("*.png")):
            cut_out(Image.open(raw)).save(root / "product" / raw.name)
            print(f"  recut product/{raw.name}")

    todo = [(role, name, prompt) for role, table in (("broll", BROLL), ("product", PRODUCT))
            for name, prompt in table.items()
            if args.force or not (root / role / f"{name}.{'jpg' if role == 'broll' else 'png'}").exists()]
    painter = None
    try:
        if todo:
            painter = Placeholder() if args.no_gpu else Painter()
        for i, (role, name, prompt) in enumerate(todo):
            size = (1344, 768) if role == "broll" else (1024, 1024)
            print(f"  painting {role}/{name} ({i + 1}/{len(todo)})")
            img = painter.paint(prompt, size, seed=4100 + i * 17)
            if role == "broll":
                img.convert("RGB").save(root / role / f"{name}.jpg", quality=90)
            else:
                # The uncut render is kept in a dot-folder the kit loader skips,
                # so a better cutout never needs the GPU again (`--recut`).
                raw = root / ".raw"
                raw.mkdir(exist_ok=True)
                img.convert("RGB").save(raw / f"{name}.png")
                cut_out(img).save(root / role / f"{name}.png")
    finally:
        if painter is not None:
            painter.close()

    for name, ink, rule in (("wordmark_light", (244, 240, 232), (196, 67, 43)),
                            ("wordmark_dark", (22, 20, 18), (196, 67, 43))):
        path = root / "logo" / f"{name}.png"
        if args.force or not path.exists():
            wordmark(ink, rule).save(path)
            print(f"  drew logo/{name}")

    clip = root / "broll" / f"{CLIP_FROM}_push.mp4"
    if args.force or not clip.exists():
        push_clip(root / "broll" / f"{CLIP_FROM}.jpg", clip)
        print(f"  made broll/{clip.name}")

    kit = kit_mod.load(SLUG)
    report = kit_mod.health(kit)
    print(f"\nkit {SLUG}: {len(kit.assets)} assets, health {report['score']}/100")
    for line in report["lines"]:
        print(f"  [{'ok' if line['ok'] else line['severity']}] {line['text']}")
    unusable = [a.id for a in kit.assets.values() if not a.usable]
    if unusable:
        print(f"\nFAIL: unusable assets: {', '.join(unusable)}")
        return 1
    print("\nOK: sample brand ready")
    return 0


if __name__ == "__main__":
    sys.exit(main())
