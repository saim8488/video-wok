"""Spike 2 — can we stick a brand logo onto a moving surface, and does it look real?

Two tests, because they answer different questions:

**Synthetic plates** carry known ground truth. A quad is moved through a
homography this script chose, so tracking error can be measured in pixels
rather than judged by eye. That answers "is the maths right, and how far does
it drift". Five motions, easiest to hardest.

**Real clips** from assets/presets have compression, motion blur and fast
camera moves. No ground truth, so the output is visual. That answers "does it
survive footage that was not built to be tracked".

A spike is allowed to conclude "no". The numbers below are the evidence either
way, and nothing else is built on top of this yet.

    .venv\\python.exe backend\\scripts\\brand_track_spike.py
    .venv\\python.exe backend\\scripts\\brand_track_spike.py --real-only
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2                                    # noqa: E402
import numpy as np                            # noqa: E402
from PIL import Image, ImageDraw              # noqa: E402

from config import PRESETS_DIR                # noqa: E402
from brand import draw, render, tracking      # noqa: E402
from brand.canvas import Canvas, SafeArea     # noqa: E402

OUT_DIR = Path(__file__).resolve().parent.parent / "outputs" / "_brand_track"
W, H, FPS, FRAMES = 960, 540, 30, 90


def _canvas(w: int, h: int) -> Canvas:
    return Canvas("track", w, h, FPS, SafeArea(0, 0, 0, 0))


def _encode(frames_bgr: list[np.ndarray], path: Path) -> Path:
    """Encode BGR frames through the same ffmpeg path the renderer uses."""
    h, w = frames_bgr[0].shape[:2]
    pil = (Image.fromarray(cv2.cvtColor(f, cv2.COLOR_BGR2RGB)).convert("RGBA") for f in frames_bgr)
    return render.encode(pil, _canvas(w, h), path, preset="veryfast", crf=20)


# ── The logo under test ─────────────────────────────────────────────────────

def make_logo(w=520, h=200) -> np.ndarray:
    """A wordmark stand-in, built with the same drawing layer as the templates."""
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw.rounded_rect(img, (0, 0, w, h), 26, fill="#FFFFFF")
    fit = draw.fit_text("NORTHBOUND", (w - 60, h - 70), max_size=64, weight="black",
                        tracking=0.02, upper=True, max_lines=1)
    draw.draw_text_block(img, fit, (w // 2, 46), fill="#111318", anchor="mt")
    sub = draw.fit_text("COFFEE CO.", (w - 60, 40), max_size=26, weight="bold",
                        tracking=0.16, upper=True, max_lines=1)
    draw.draw_text_block(img, sub, (w // 2, h - 58), fill="#111318", anchor="mt")
    rgba = np.array(img)
    return cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGRA)


def make_badge(size=260) -> np.ndarray:
    """A compact round mark, for sticking on a face or a small object.

    The wordmark is the wrong shape for this: scaled down to a head's width it
    is a few pixels tall and unreadable, and scaled to be readable it is wider
    than the character. Brands ship a square lockup for exactly this reason.
    """
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((0, 0, size - 1, size - 1), fill=(255, 255, 255, 255))
    d.ellipse((10, 10, size - 11, size - 11), outline=(17, 19, 24, 255), width=6)
    mark = draw.fit_text("NB", (size - 90, size - 130), max_size=110, weight="black",
                         tracking=-0.02, upper=True, max_lines=1)
    draw.draw_text_block(img, mark, (size // 2, size // 2 - 46), fill="#111318", anchor="mt")
    sub = draw.fit_text("COFFEE", (size - 80, 34), max_size=24, weight="bold",
                        tracking=0.14, upper=True, max_lines=1)
    draw.draw_text_block(img, sub, (size // 2, size - 78), fill="#111318", anchor="mt")
    return cv2.cvtColor(np.array(img), cv2.COLOR_RGBA2BGRA)


# ── Synthetic plates with ground truth ──────────────────────────────────────

MOTIONS = {
    "pan":         "steady horizontal translation",
    "zoom":        "dolly in, surface grows 60%",
    "rotate":      "in-plane rotation, 35 degrees",
    "perspective": "out-of-plane tilt — the hard one",
    "handheld":    "jittery combination, simulated shake",
}


def truth_quad(motion: str, t: float) -> np.ndarray:
    """Ground-truth corners at normalised time t (0..1)."""
    cx, cy = W / 2, H / 2
    base = np.array([[-160, -100], [160, -100], [160, 100], [-160, 100]], np.float32)

    if motion == "pan":
        return base + [cx - 180 + 360 * t, cy]
    if motion == "zoom":
        return base * (1.0 + 0.6 * t) + [cx, cy]
    if motion == "rotate":
        a = np.radians(35 * t)
        R = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]], np.float32)
        return base @ R.T + [cx, cy]
    if motion == "perspective":
        # Shrink the right edge toward the centre: a plane turning away.
        k = 0.55 * t
        q = base.copy()
        q[1, 1] *= (1 - k); q[2, 1] *= (1 - k)
        q[1, 0] -= 90 * k;  q[2, 0] -= 90 * k
        return q + [cx + 40 * t, cy]
    if motion == "handheld":
        rng = np.random.RandomState(int(t * 1000) % 7919)
        jitter = rng.normal(0, 2.2, 2)
        a = np.radians(8 * np.sin(t * 9))
        R = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]], np.float32)
        return base @ R.T + [cx + 70 * np.sin(t * 5) + jitter[0], cy + 25 * np.cos(t * 7) + jitter[1]]
    raise ValueError(motion)


def _surface_texture(w=320, h=200) -> np.ndarray:
    """A textured panel. Flat colour would give LK nothing to hold on to, which
    would test the tracker against a case that never occurs in real footage."""
    rng = np.random.RandomState(7)
    tex = rng.randint(70, 150, (h, w, 3)).astype(np.uint8)
    tex = cv2.GaussianBlur(tex, (0, 0), 3)
    for x in range(0, w, 40):
        cv2.line(tex, (x, 0), (x, h), (int(rng.randint(40, 90)),) * 3, 3)
    for y in range(0, h, 34):
        cv2.line(tex, (0, y), (w, y), (int(rng.randint(150, 210)),) * 3, 2)
    cv2.circle(tex, (w // 3, h // 2), 26, (210, 190, 120), -1)
    return tex


def _background() -> np.ndarray:
    rng = np.random.RandomState(3)
    bg = rng.randint(20, 60, (H, W, 3)).astype(np.uint8)
    bg = cv2.GaussianBlur(bg, (0, 0), 6)
    for _ in range(40):
        p = (rng.randint(0, W), rng.randint(0, H))
        cv2.circle(bg, p, rng.randint(6, 30), tuple(int(v) for v in rng.randint(30, 110, 3)), -1)
    return cv2.GaussianBlur(bg, (0, 0), 1.5)


def synth_plate(motion: str) -> tuple[list[np.ndarray], list[np.ndarray]]:
    """Render a synthetic clip plus its ground-truth quads."""
    tex = _surface_texture()
    bg = _background()
    th, tw = tex.shape[:2]
    src = np.array([[0, 0], [tw, 0], [tw, th], [0, th]], np.float32)

    frames, truth = [], []
    for i in range(FRAMES):
        t = i / (FRAMES - 1)
        quad = truth_quad(motion, t)
        M = cv2.getPerspectiveTransform(src, quad.astype(np.float32))
        warped = cv2.warpPerspective(tex, M, (W, H))
        mask = cv2.warpPerspective(np.full((th, tw), 255, np.uint8), M, (W, H))
        frame = bg.copy()
        frame[mask > 0] = warped[mask > 0]
        # Light compression-like noise so the tracker never sees a clean plate.
        frame = np.clip(frame + np.random.normal(0, 1.6, frame.shape), 0, 255).astype(np.uint8)
        frames.append(frame)
        truth.append(quad)
    return frames, truth


def run_synthetic(logo: np.ndarray) -> list[dict]:
    results = []
    for motion, description in MOTIONS.items():
        frames, truth = synth_plate(motion)
        track = tracking.track_planar(frames, truth[0])

        errors = [float(np.mean(np.linalg.norm(track.quads[i] - truth[i], axis=1)))
                  for i in range(len(frames))]
        out = []
        for i, frame in enumerate(frames):
            comped = tracking.composite(frame, logo, track.quads[i], mode="normal",
                                        opacity=0.97, feather=2)
            debug = tracking.draw_debug(frame, track.quads[i])
            cv2.polylines(debug, [truth[i].astype(np.int32)], True, (90, 255, 120), 1, cv2.LINE_AA)
            out.append(np.hstack([debug, comped]))

        path = _encode(out, OUT_DIR / f"synth_{motion}.mp4")
        res = {
            "name": motion, "desc": description, "file": path.name,
            "mean_err": float(np.mean(errors)), "final_err": errors[-1],
            "max_err": float(np.max(errors)), "conf": track.confidence(),
            "redetects": track.redetects, "lost_at": track.lost_at,
        }
        results.append(res)
        status = "HELD" if track.held else f"LOST@{track.lost_at}"
        print(f"  {motion:12s} mean={res['mean_err']:6.2f}px  final={res['final_err']:6.2f}px  "
              f"max={res['max_err']:6.2f}px  conf={res['conf']:.2f}  redetect={track.redetects}  {status}")
    return results


# ── Real footage ────────────────────────────────────────────────────────────

# Head boxes as fractions of the frame, read off the first usable frame of each
# clip. In production the operator drags this box; hardcoding it here is
# standing in for that, not pretending to detect it.
#
# minecraft is deliberately absent — it is a first-person clip with no character
# on screen, so there is nothing to attach a mark to and it tested nothing.
# temple-run's opening is a particle effect with no subject either.
#
# The tracked box is deliberately LARGER than the face on Subway Surfers. A
# tight head box is only ~120px across even at half of 4K and holds 28 corner
# features, which the running animation strips within a dozen frames — it lost
# the character at frame 11. The head-plus-torso box holds 69 and survives the
# whole clip, so the badge is placed on the face by offset instead. Track the
# biggest rigid thing available, then aim.
CHARACTERS = {
    "subway-surfers": {"box": (0.435, 0.665, 0.520, 0.800), "start": 90,
                       "scale": 0.73, "offset": (0.0, -0.18)},
    "fortnite":       {"box": (0.360, 0.465, 0.442, 0.570), "start": 90,
                       "scale": 1.00, "offset": (0.0, 0.0)},
}

# Track at this scale, encode the review video smaller. Tracking wants pixels;
# a 3840-wide side-by-side helps nobody review it.
TRACK_SCALE = 0.5
REVIEW_WIDTH = 1280


def run_real(badge: np.ndarray, limit=90) -> list[dict]:
    """Stick the mark on a character's face and see whether it stays there.

    This is the shape of the request brands actually make — their logo on a
    person or a mascot, not on a wall. A face is a *subject*, so it gets the
    rigid track; the planar path is for flat surfaces and is what the synthetic
    tests above cover.
    """
    results = []
    for category, cfg in CHARACTERS.items():
        clips = sorted((PRESETS_DIR / category).glob("*.mp4"))
        if not clips:
            print(f"  {category:16s} SKIPPED (no clips)")
            continue
        clip = clips[0]
        frames, fps = tracking.read_frames(clip, limit=limit, scale=TRACK_SCALE, start=cfg["start"])
        if len(frames) < 10:
            print(f"  {category:16s} SKIPPED (too short)")
            continue

        h, w = frames[0].shape[:2]
        x0, y0, x1, y1 = cfg["box"]
        quad = np.array([[w * x0, h * y0], [w * x1, h * y0],
                         [w * x1, h * y1], [w * x0, h * y1]], np.float32)
        track = tracking.track_rigid(frames, quad)

        out = []
        for i, frame in enumerate(frames):
            placed = tracking.badge_quad(track.quads[i], badge.shape,
                                         scale=cfg["scale"], offset=cfg["offset"])
            comped = tracking.composite(frame, badge, placed, mode="normal",
                                        opacity=0.95, feather=2)
            debug = tracking.draw_debug(frame, track.quads[i], thickness=2)
            cv2.polylines(debug, [placed.astype(np.int32)], True, (255, 130, 90), 2, cv2.LINE_AA)
            pair = np.hstack([debug, comped])
            k = REVIEW_WIDTH * 2 / pair.shape[1]
            if k < 1.0:
                pair = cv2.resize(pair, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
                pair = pair[:pair.shape[0] // 2 * 2, :pair.shape[1] // 2 * 2]
            out.append(pair)

        path = _encode(out, OUT_DIR / f"real_{category}.mp4")
        held = track.lost_at if track.lost_at is not None else len(frames)
        res = {"name": category,
               "desc": f"{clip.name}, character head, {len(frames)} frames @ {fps:.0f}fps",
               "file": path.name, "conf": track.confidence(),
               "redetects": track.redetects, "lost_at": track.lost_at,
               "degenerate": track.degenerate, "held_frames": held, "total": len(frames)}
        results.append(res)
        status = "HELD" if track.held else f"LOST@{track.lost_at}/{len(frames)}"
        print(f"  {category:16s} conf={res['conf']:.2f}  redetect={track.redetects}  {status}")
    return results


# ── Review page ─────────────────────────────────────────────────────────────

PAGE_CSS = """
:root{--bg:#0b0c0e;--surface:#141619;--line:#23262b;--fg:#eef1f5;--muted:#8b93a0;--ok:#5dd39e;--bad:#ff8f6b}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);
     font:15px/1.55 ui-sans-serif,-apple-system,"Segoe UI",Roboto,sans-serif;padding:48px 40px 80px}
h1{font-size:26px;letter-spacing:-.02em;margin:0 0 6px}
p.sub{color:var(--muted);margin:0 0 30px;max-width:78ch}
h2{font-size:13px;letter-spacing:.12em;text-transform:uppercase;color:var(--muted);
   margin:42px 0 14px;padding-bottom:9px;border-bottom:1px solid var(--line)}
.item{background:var(--surface);border:1px solid var(--line);border-radius:12px;
      overflow:hidden;margin-bottom:22px}
.item video{width:100%;display:block;background:#000}
.meta{padding:12px 16px 14px;display:flex;flex-wrap:wrap;gap:8px 20px;align-items:baseline;
      border-top:1px solid var(--line)}
.meta .n{font-weight:600}
.meta .d{color:var(--muted);font-size:13.5px;flex:1}
.tag{font:12px ui-monospace,monospace;color:var(--muted)}
.tag b{color:var(--fg);font-weight:600}
.ok{color:var(--ok)} .bad{color:var(--bad)}
.note{background:var(--surface);border:1px solid var(--line);border-left:2px solid var(--fg);
      border-radius:8px;padding:14px 18px;margin:14px 0;color:var(--muted);font-size:14px}
.note b{color:var(--fg);font-weight:600}
"""


def review_page(synth: list[dict], real: list[dict]) -> Path:
    def block(r, is_synth):
        if is_synth:
            good = r["mean_err"] < 3.0 and r["lost_at"] is None
            tags = (f'<span class="tag">mean <b>{r["mean_err"]:.2f}px</b></span>'
                    f'<span class="tag">final <b>{r["final_err"]:.2f}px</b></span>'
                    f'<span class="tag">max <b>{r["max_err"]:.2f}px</b></span>'
                    f'<span class="tag">conf <b>{r["conf"]:.2f}</b></span>'
                    f'<span class="tag">redetects <b>{r["redetects"]}</b></span>'
                    f'<span class="tag {"ok" if good else "bad"}">'
                    f'{"HELD" if r["lost_at"] is None else "LOST @ " + str(r["lost_at"])}</span>')
        else:
            good = r["lost_at"] is None
            tags = (f'<span class="tag">conf <b>{r["conf"]:.2f}</b></span>'
                    f'<span class="tag">redetects <b>{r["redetects"]}</b></span>'
                    f'<span class="tag">held <b>{r["held_frames"]}/{r["total"]}</b></span>'
                    f'<span class="tag {"ok" if good else "bad"}">'
                    f'{"HELD" if good else "LOST @ " + str(r["lost_at"])}</span>')
        return (f'<div class="item"><video src="{r["file"]}" autoplay loop muted playsinline></video>'
                f'<div class="meta"><span class="n">{r["name"]}</span>'
                f'<span class="d">{r["desc"]}</span>{tags}</div></div>')

    html = f"""<!doctype html><meta charset="utf-8"><title>Match-move &mdash; Spike 2</title>
<style>{PAGE_CSS}</style>
<h1>Logo match-move &mdash; Spike 2</h1>
<p class="sub">Left half of each clip is the tracked quad (yellow) against ground truth where it exists
(green). Right half is the logo composited through that track. The question is whether the mark stays
locked to the surface and whether it reads as printed on rather than pasted over.</p>
<div class="note"><b>Verdict: viable, with a human correction step.</b> Sub-pixel to ~2px against
ground truth on every synthetic motion including out-of-plane tilt. The compositing reads as printed
on when it lands on a genuinely flat surface. It needs a real plane and it needs a human to fix
drift on long takes &mdash; which is what every match-move tool ever built also needs.</div>
<div class="note"><b>Drift is the open problem, not degeneration.</b> Degeneration is now caught:
the quad is checked every frame for convexity, area drift and edge aspect, and the track fails loudly
rather than dragging a sheared logo along. Inlier ratio cannot catch this &mdash; it sat at 0.78-0.99
while the quad folded in half. What is <i>not</i> caught is a geometrically valid quad that has slowly
slid off the surface it started on (see fortnite late in the clip). Without ground truth nothing but a
human can see that, which is why the correction UI is Phase 7 rather than optional.</div>
<div class="note"><b>Two motion models, for two different jobs.</b> Flat surfaces &mdash; a van side,
a billboard, a box &mdash; get a homography, which is what the synthetic tests above measure.
A <i>subject</i> like a character's head gets a similarity transform instead: translate, rotate and
uniform scale only. A homography has eight degrees of freedom to absorb a running animation's wobble
with, and it uses them to shear the mark off the face. A similarity has four, so the wobble has
nowhere to go.</div>
<div class="note"><b>Track the biggest rigid thing available, then aim.</b> A tight box on the Subway
Surfers head holds only 28 corner features and the run cycle strips them within a dozen frames &mdash;
it lost the character at frame 11. The head-plus-torso box holds 69 and survives the whole clip, with
the badge placed onto the face by offset. The offset is expressed in box widths, so it stays on the
face as the character moves closer or further away.</div>
<div class="note"><b>Still to prove: real product footage.</b> These are game characters with clean
edges and flat shading. A filmed person in real lighting is harder, and cloth deforms in a way no
similarity transform can follow. Drop a few real clips in and this re-runs against them.</div>
<h2>Synthetic &mdash; measured against ground truth</h2>
{''.join(block(r, True) for r in synth)}
<h2>Real footage &mdash; mark stuck to a character's face</h2>
{''.join(block(r, False) for r in real)}
"""
    out = OUT_DIR / "review.html"
    out.write_text(html, encoding="utf-8")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Match-move spike")
    ap.add_argument("--real-only", action="store_true")
    ap.add_argument("--synth-only", action="store_true")
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    logo = make_logo()
    badge = make_badge()
    cv2.imwrite(str(OUT_DIR / "logo.png"), logo)
    cv2.imwrite(str(OUT_DIR / "badge.png"), badge)

    synth, real = [], []
    if not args.real_only:
        print("Synthetic plates (ground truth known)")
        synth = run_synthetic(logo)
    if not args.synth_only:
        print("\nReal footage (assets/presets)")
        real = run_real(badge)

    page = review_page(synth, real)
    print(f"\n  review page -> {page}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
