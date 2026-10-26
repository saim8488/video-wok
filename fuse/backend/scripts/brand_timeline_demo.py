"""Render a hand-written timeline — the Phase 2 gate.

Phase 2 exists so that when a model eventually authors a document, a bad video is
unambiguously the model's fault or unambiguously the renderer's. That only holds
if the renderer is first proven against JSON a human wrote, which is what this
script does: one full timeline through the schema, the composer and the linter, at
every aspect ratio.

It is the regression suite, not scaffolding. Two timelines are rendered:

- `good.json` — a realistic thirteen-second spot. Everything in it should pass,
  at every ratio, with nothing reported at all.
- `broken.json` — the same document with faults planted throughout it on
  purpose. Every repair path and every timeline-level check has a live case
  here, so this file is what tells you in six months that the duplicate-beat
  check stopped firing. Its report is expected to be long; an *empty* one is
  the failure.

    .venv\\python.exe backend\\scripts\\brand_timeline_demo.py
    .venv\\python.exe backend\\scripts\\brand_timeline_demo.py --ratio all
    .venv\\python.exe backend\\scripts\\brand_timeline_demo.py --no-video

Console output is ASCII only — these scripts run directly, without
start_backend.bat, so stdout is cp1252 and an arrow crashes the run.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image, ImageDraw          # noqa: E402

from brand import canvas as canvas_mod    # noqa: E402
from brand import compose, draw, lint, timeline as timeline_mod, transitions  # noqa: E402

OUT_DIR = Path(__file__).resolve().parent.parent / "outputs" / "_brand_timeline"
ASSET_DIR = OUT_DIR / "assets"


# ── The document under test ─────────────────────────────────────────────────
# Copy is deliberately awkward — long words, real punctuation, a stat that counts
# up, a testimonial that has to wrap. Content that fits comfortably proves nothing
# about a layout, and a timeline of comfortable content proves nothing about a
# renderer either.

GOOD = {
    "brand": "northbound",
    "format": "problem-proof-offer",
    "trend_pack": "none",
    "ratio": "9:16",
    "fps": 30,
    "assets": {
        "kitchen": "assets/kitchen.png",
        "shelf": "assets/shelf.png",
        "tin": "assets/tin.png",
        "logo": "assets/logo.png",
    },
    "captions": {"band": "none"},
    "audio": {"narration": "assets/narration.wav", "bed": "assets/bed.wav", "duck": True},
    "beats": [
        {
            "id": "hook", "template": "hook_slam", "duration": 2.6,
            "slots": {"kicker": "nobody tells you this",
                      "line": "You've been storing your coffee completely wrong"},
            "bg": {"asset": "kitchen", "fit": "cover", "motion": "push_in"},
            "transition_out": "whip_left",
        },
        {
            "id": "proof", "template": "stat_card", "duration": 2.4,
            "slots": {"value": "94%", "label": "of beans lose their aroma in 14 days",
                      "note": "Independent panel, 2026"},
            "bg": {"asset": "shelf", "motion": "pan_left"},
            "transition_out": "fade",
        },
        {
            "id": "why", "template": "bullet_build", "duration": 3.0,
            "slots": {"title": "Why it goes stale",
                      "items": ["Oxygen gets in", "Light breaks down the oils",
                                "Heat from the kettle", "The bag never resealed"]},
            "transition_out": "push_up",
        },
        {
            "id": "product", "template": "product_callout", "duration": 2.6,
            "slots": {"label": "The vacuum tin", "sub": "Holds 500g - dishwasher safe"},
            # Bare name: this document carries its own assets map. `brand:tin`
            # would reach into the client's BrandKit instead, which is what
            # brand_ingest_demo.py exercises.
            "assets": {"product": "tin"},
            "transition_out": "dip_to_black",
        },
        {
            "id": "close", "template": "logo_sting", "duration": 2.6,
            "slots": {"name": "Northbound Coffee", "tagline": "Roasted small, sealed tight",
                      "cta": "northbound.co"},
            "assets": {"logo": "logo"},
        },
    ],
}

# Every entry here is wrong on purpose, and the comment says which check owns it.
BROKEN = {
    "brand": "northbound",
    # no "ratio"                                  -> repair: defaults to 9:16
    "fps": 240,                                   # repair: out of range
    "captions": {"band": "bottom"},               # check: caption_band collision
    "assets": {"missing": "assets/nope.png",      # repair: will not open
               "clip": "assets/broll.mp4",        # repair: a clip that is not there
               "logo": "assets/logo.png"},
    "audio": {"narration": "assets/overlong.wav",  # check: outlasts the video
              "bed": "assets/nothere.wav"},        # repair: does not exist
    "beats": [
        {
            "id": "a", "template": "hook_slam", "duration": 0.6,   # check: too_short
            "slots": {"line": "Same beat twice", "headline": "not a slot here"},
            #                                     ^ repair: unknown slot dropped
            "bg": {"asset": "missing", "motion": "orbit"},
            #       ^ repair: asset dropped        ^ repair: unknown motion
            "transition_out": "swoosh",           # repair: unknown transition
        },
        {
            "id": "a", "template": "hook_slam", "start": 4.0,      # repair: duplicate id
            #                                     ^ repair: 3.4s hole closed
            "duration": 2.0,
            "slots": {"line": "Same beat twice"},  # check: duplicate frame hash
        },
        {
            # A tall list reaches down into the reserved caption band.
            "id": "tall", "template": "bullet_build", "duration": 2.4,
            "slots": {"title": "Four reasons this list is too tall",
                      "items": ["Oxygen gets into the bag", "Light breaks down the oils",
                                "Heat from the kettle nearby", "The bag never resealed"]},
        },
        {
            # A logo asset is supplied, but a quote card never draws one, so no
            # beat in this document ever shows the mark.
            "id": "c", "template": "quote_card", "duration": 2.0,
            "slots": {"quote": "The tin is the only thing that fixed it.", "author": "Priya M."},
            "assets": {"logo": "logo", "mascot": "logo"},
            #                            ^ repair: unknown asset role
            "transition_out": "fade",             # repair: last beat, nothing to cut to
        },
    ],
}


# ── Stand-in client assets ──────────────────────────────────────────────────
# Synthetic, and only so the colour sampling and the backdrop motion can be
# judged without a real client's folder. Nothing in the pipeline synthesises
# imagery; a palette derived from these is derived exactly the way a palette from
# an uploaded photograph would be.

def _plate(name: str, size, hues, dot: bool = False) -> Path:
    top, bottom = hues
    img = draw.linear_gradient(size, bottom + (255,), top + (255,)).convert("RGBA")
    d = ImageDraw.Draw(img)
    w, h = size
    if dot:
        pad = min(w, h) // 5
        d.ellipse((pad, pad, w - pad, h - pad),
                  fill=tuple(min(255, c + 45) for c in top) + (255,))
    else:
        # A few bands so a pan has something to move against — a flat gradient
        # slides invisibly and would make the motion vocabulary untestable.
        for i in range(6):
            x = round(w * (i + 0.5) / 6)
            d.line([(x, 0), (x - w // 8, h)], width=max(2, w // 90),
                   fill=tuple(min(255, c + 25) for c in bottom) + (255,))
    ASSET_DIR.mkdir(parents=True, exist_ok=True)
    path = ASSET_DIR / f"{name}.png"
    img.save(path)
    return path


def _tone(name: str, seconds: float, hz: float, amplitude: float = 0.25) -> Path:
    """A WAV of the right length. The content does not matter; the duration does.

    Written with the stdlib `wave` module rather than synthesised by ffmpeg so the
    file's length is exact and known independently of the thing being tested —
    a probe that agrees with ffmpeg because ffmpeg made the file proves nothing.
    """
    import array
    import math

    rate = 22050
    count = int(rate * seconds)
    samples = array.array(
        "h", (int(amplitude * 32767 * math.sin(2 * math.pi * hz * i / rate))
              for i in range(count)))
    ASSET_DIR.mkdir(parents=True, exist_ok=True)
    path = ASSET_DIR / f"{name}.wav"
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(samples.tobytes())
    return path


def write_assets() -> None:
    _plate("kitchen", (1440, 2560), ((150, 96, 62), (44, 28, 20)))
    _plate("shelf", (2560, 1440), ((62, 108, 132), (16, 34, 48)))
    _plate("tin", (900, 900), ((196, 62, 42), (86, 22, 18)), dot=True)
    _plate("logo", (600, 600), ((240, 236, 228), (196, 62, 42)), dot=True)
    # Narration is exactly the length of the good timeline, so that case stays
    # clean. The bed is short on purpose: it has to loop to cover the video, which
    # is what `-stream_loop -1` in the mix is there for.
    _tone("narration", 13.2, 180.0)
    _tone("bed", 4.0, 90.0, amplitude=0.18)
    # Deliberately longer than the broken timeline's 7.0s, so the "narration runs
    # past the last beat" check has a case.
    _tone("overlong", 9.4, 220.0)


# ── Reporting ───────────────────────────────────────────────────────────────

def check_roundtrip(tl) -> list[str]:
    """`from_dict(to_dict(tl))` must be a no-op, repairs included.

    The zero-new-repairs part is the half that is easy to get wrong and easy to
    miss: an early `to_dict` wrote asset *references* without the asset *map*, so
    a saved timeline reloaded as a video with no backdrops and six complaints,
    while every beat id and duration still matched. Comparing structure alone
    would have passed it.
    """
    doc = timeline_mod.to_dict(tl)
    back = timeline_mod.from_dict(doc, base_dir=tl.base_dir, source=tl.source)
    problems = []
    if [b.id for b in back.beats] != [b.id for b in tl.beats]:
        problems.append("beat ids changed")
    if abs(back.duration - tl.duration) > 1e-6:
        problems.append(f"duration {tl.duration:.3f} -> {back.duration:.3f}")
    if back.canvas.name != tl.canvas.name or back.canvas.fps != tl.canvas.fps:
        problems.append(f"canvas {tl.canvas.name}@{tl.canvas.fps} -> "
                        f"{back.canvas.name}@{back.canvas.fps}")
    for a, b in zip(tl.beats, back.beats):
        if (a.bg.asset, a.bg.fit, a.bg.motion) != (b.bg.asset, b.bg.fit, b.bg.motion):
            problems.append(f"{a.id} background changed")
        if a.asset_refs != b.asset_refs:
            problems.append(f"{a.id} assets {a.asset_refs} -> {b.asset_refs}")
        if a.transition_out != b.transition_out or a.slots != b.slots:
            problems.append(f"{a.id} transition or slots changed")
    extra = len(back.repairs) - len(tl.repairs)
    if extra > 0:
        problems.append(f"{extra} new repair(s) on reload: "
                        + "; ".join(str(r) for r in back.repairs[-extra:]))
    return problems


def report(name: str, tl, issues: list[lint.Issue]) -> dict:
    errors = [i for i in issues if i.severity == "error"]
    warns = [i for i in issues if i.severity == "warning"]
    print(f"\n  {name}: {tl.canvas.name} {tl.canvas.width}x{tl.canvas.height}@{tl.canvas.fps}fps, "
          f"{len(tl.beats)} beats, {tl.duration:.2f}s, {tl.frame_count} frames")
    for beat in tl.beats:
        move = beat.transition.id
        print(f"    {beat.start:6.2f}-{beat.end:5.2f}s  {beat.id:8s} {beat.template:16s} "
              f"{move if move != 'cut' else '':12s}")
    print(f"    lint: {len(errors)} error(s), {len(warns)} warning(s)")
    for issue in issues:
        print(f"      [{issue.severity[:4]}] {issue.element}: {issue.message}")
    return {"errors": [str(i) for i in errors], "warnings": [str(i) for i in warns]}


def contact_strip(tl, cell_w: int = 210) -> Image.Image:
    """One frame per beat in a row, with the transition into each one named."""
    stills = compose.beat_stills(tl)
    cell_h = round(cell_w * tl.canvas.height / tl.canvas.width)
    pad, label_h = 12, 40
    sheet = Image.new("RGB", (len(stills) * (cell_w + pad) + pad, cell_h + label_h + pad * 2),
                      (18, 19, 22))
    d = ImageDraw.Draw(sheet)
    name_font = draw.load_font(14, "bold")
    note_font = draw.load_font(11, "regular")
    for i, (bid, img) in enumerate(stills):
        x = pad + i * (cell_w + pad)
        sheet.paste(img.convert("RGB").resize((cell_w, cell_h), Image.LANCZOS), (x, pad))
        beat = tl.beats[i]
        d.text((x, pad + cell_h + 6), f"{bid}  {beat.duration:.1f}s", font=name_font,
               fill=(235, 238, 242))
        note = f"{beat.template} -> {beat.transition.id}"
        d.text((x, pad + cell_h + 23), note, font=note_font, fill=(140, 147, 158))
    return sheet


def transition_strip(ratio: str, frames_each: int = 5) -> Image.Image:
    """Every transition sampled across its own window.

    A contact sheet of finished beats cannot show whether a whip whips. This is
    the only artifact that looks at the transition vocabulary itself, so a smear
    that stops working, or a dip that no longer dips, shows up as a row of frames
    that plainly does not move.
    """
    cvs = canvas_mod.get(ratio).preview(5)
    a = Image.new("RGBA", cvs.size, (200, 70, 48, 255))
    b = Image.new("RGBA", cvs.size, (40, 96, 128, 255))
    for plate, tint in ((a, (255, 220, 210)), (b, (215, 240, 255))):
        d = ImageDraw.Draw(plate)
        for i in range(5):
            y = round(cvs.height * (i + 1) / 6)
            d.line([(0, y), (cvs.width, y)], width=max(2, cvs.height // 120), fill=tint + (255,))

    moving = [t for t in transitions.ALL if not t.is_cut]
    pad, label_w = 8, 120
    sheet = Image.new("RGB",
                      (label_w + frames_each * (cvs.width + pad) + pad,
                       len(moving) * (cvs.height + pad) + pad),
                      (18, 19, 22))
    d = ImageDraw.Draw(sheet)
    font = draw.load_font(13, "bold")
    small = draw.load_font(11, "regular")
    for row, transition in enumerate(moving):
        y = pad + row * (cvs.height + pad)
        d.text((pad, y + cvs.height // 2 - 14), transition.id, font=font, fill=(235, 238, 242))
        d.text((pad, y + cvs.height // 2 + 3), f"{transition.seconds:.2f}s", font=small,
               fill=(140, 147, 158))
        for col in range(frames_each):
            p = (col + 0.5) / frames_each
            frame = transition.apply(a, b, p)
            sheet.paste(frame.convert("RGB"),
                        (label_w + pad + col * (cvs.width + pad), y))
    return sheet


REVIEW_CSS = """
:root{--bg:#0b0c0e;--surface:#141619;--line:#23262b;--fg:#eef1f5;--muted:#8b93a0;--accent:#e8eaed}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);
     font:15px/1.55 ui-sans-serif,-apple-system,"Segoe UI",Roboto,sans-serif;padding:48px 40px 80px}
h1{font-size:26px;letter-spacing:-.02em;margin:0 0 6px}
p.sub{color:var(--muted);margin:0 0 34px;max-width:74ch}
h2{font-size:13px;letter-spacing:.12em;text-transform:uppercase;color:var(--muted);
   margin:44px 0 16px;padding-bottom:9px;border-bottom:1px solid var(--line)}
h3{font-size:14px;margin:26px 0 10px;font-weight:600}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:20px}
.card{background:var(--surface);border:1px solid var(--line);border-radius:12px;overflow:hidden}
.card video{width:100%;display:block;background:#000}
.card .name{padding:9px 12px 11px;font-size:13px;border-top:1px solid var(--line)}
.card .name span{color:var(--muted)}
.strip{overflow-x:auto;border:1px solid var(--line);border-radius:10px;background:var(--surface);
       padding:6px;margin-bottom:22px}
.strip img{display:block;max-width:none}
.note{background:var(--surface);border:1px solid var(--line);border-left:2px solid var(--accent);
      border-radius:8px;padding:14px 18px;margin:14px 0;color:var(--muted);font-size:14px}
.note b{color:var(--fg);font-weight:600}
ul.issues{list-style:none;padding:0;margin:8px 0 0;font:13px/1.7 ui-monospace,SFMono-Regular,Menlo,monospace}
ul.issues li{padding:3px 0 3px 10px;border-left:2px solid var(--line)}
ul.issues li.err{border-left-color:#e0574a;color:#f0b4ac}
ul.issues li.warn{border-left-color:#c9973c;color:#dcc48f}
ul.issues li.none{border-left-color:#3f7a4f;color:#9ecfa8}
pre{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:16px;
    overflow-x:auto;font:12.5px/1.6 ui-monospace,SFMono-Regular,Menlo,monospace;color:#c8cfd8}
"""


def _issue_list(issues: list[lint.Issue]) -> str:
    if not issues:
        return '<ul class="issues"><li class="none">clean</li></ul>'
    return '<ul class="issues">' + "".join(
        f'<li class="{"err" if i.severity == "error" else "warn"}">'
        f'[{i.severity}] {i.element}: {i.message}</li>' for i in issues
    ) + "</ul>"


def review_page(sections: list[dict], ratios: list[str]) -> Path:
    blocks = ""
    for s in sections:
        clips = "".join(
            f'<div class="card"><video src="{c["file"]}" autoplay loop muted playsinline></video>'
            f'<div class="name">{c["ratio"]}<span> &mdash; {c["duration"]:.2f}s, '
            f'{c["frames"]} frames, {c["size_mb"]} MB</span></div></div>'
            for c in s["clips"]
        )
        strips = "".join(
            f'<h3>{st["ratio"]} &mdash; one frame per beat</h3>'
            f'<div class="strip"><img src="{st["file"]}" alt="{st["ratio"]} beats"></div>'
            for st in s["strips"]
        )
        grid = f'<div class="grid">{clips}</div>' if clips else ""
        blocks += (
            f'<h2>{s["title"]}</h2><p class="sub">{s["blurb"]}</p>'
            f'{_issue_list(s["issues"])}{grid}{strips}'
            f'<h3>The document as loaded</h3><pre>{s["json"]}</pre>'
        )

    html = f"""<!doctype html><meta charset="utf-8"><title>Brand timeline &mdash; Phase 2</title>
<style>{REVIEW_CSS}</style>
<h1>Brand timeline &mdash; Phase 2</h1>
<p class="sub">A hand-written JSON document through the schema, the composer and the linter.
The question this artifact answers is whether the renderer is trustworthy <em>before</em>
a model is allowed to write for it &mdash; so that a bad video afterwards is unambiguously
the model's fault or unambiguously the renderer's.</p>
<div class="note"><b>Transitions are authored in Pillow, not ffmpeg.</b> The whole video is
one frame stream and one encode, so the total duration is exactly the last beat's end time
and any frame can be produced on its own.</div>
<div class="note"><b>Assets are synthetic.</b> Backdrops, the product shot and the logo are
generated plates &mdash; enough to judge the colour sampling and the backdrop motion, not a
substitute for a real client folder.</div>
<h2>Transition vocabulary</h2>
<p class="sub">Each row is one transition sampled across its own window. A contact sheet of
finished beats cannot show whether a whip whips.</p>
<div class="strip"><img src="transitions.png" alt="transitions"></div>
{blocks}
<h2>Ratios covered</h2><p class="sub">{", ".join(ratios)}</p>
"""
    out = OUT_DIR / "review.html"
    out.write_text(html, encoding="utf-8")
    print(f"\n  review page -> {out}")
    return out


# ── Runner ──────────────────────────────────────────────────────────────────

def _ticker(label: str):
    """A progress callback that prints at quarters.

    Reporting through a callback rather than `progress_service` is what keeps the
    brand lane from importing a Studio service; printing it here is how that
    contract gets exercised instead of assumed.
    """
    state = {"next": 0.0}

    def on_progress(stage: str, pct: float, message: str) -> None:
        if pct >= state["next"] or pct >= 100:
            print(f"    {label} {stage}: {pct:5.1f}%  {message}")
            state["next"] = (pct // 25 + 1) * 25

    return on_progress


def run_case(name: str, doc: dict, ratios: list[str], *,
             video: bool, blurb: str, override_ratio: bool = True) -> dict:
    """Load, lint and render one document at each ratio.

    `override_ratio=False` leaves the document's own ratio field alone — the
    broken case relies on *not* having one, since a missing ratio is one of the
    repairs it exists to prove still fires.
    """
    doc_path = OUT_DIR / f"{name}.json"
    doc_path.write_text(json.dumps(doc, indent=2), encoding="utf-8")

    clips, strips, issues = [], [], []
    for ratio in ratios:
        variant = dict(doc, ratio=ratio) if override_ratio else doc
        label = f"{name} {ratio}"
        try:
            tl = timeline_mod.from_dict(variant, base_dir=OUT_DIR, source=doc_path)
        except timeline_mod.TimelineError as exc:
            print(f"\n  {label}: REJECTED - {exc}")
            issues.append(lint.Issue("timeline", "rejected", str(exc), "error"))
            continue

        found = lint.check_timeline(tl)
        for problem in check_roundtrip(tl):
            found.append(lint.Issue("roundtrip", "roundtrip", problem, "error"))
        report(label, tl, found)
        if not issues:
            issues = found

        stem = f"{name}_{ratio.replace(':', 'x')}"
        strip = OUT_DIR / f"{stem}_beats.png"
        contact_strip(tl).save(strip)
        strips.append({"ratio": tl.canvas.name, "file": strip.name})

        if video:
            started = time.time()
            # Rendered into its own folder, the same way every Studio job artifact
            # lands in outputs/<job_id>/ — video.mp4 and final.mp4 side by side so
            # a mix problem can be diagnosed without re-rendering a frame.
            result = compose.render_timeline(
                tl, OUT_DIR / stem, preset="veryfast", on_progress=_ticker(label),
            )
            elapsed = max(time.time() - started, 0.01)
            print(f"    render: {elapsed:.1f}s for {result['frames']} frames "
                  f"({result['frames'] / elapsed:.1f} fps, "
                  f"{tl.duration / elapsed:.2f}x realtime)")
            clips.append({
                "ratio": tl.canvas.name,
                "file": f"{stem}/{Path(result['final_path']).name}",
                **{k: result[k] for k in ("duration", "frames", "size_mb")},
            })

    return {
        "title": name,
        "blurb": blurb,
        "issues": issues,
        "clips": clips,
        "strips": strips,
        "json": doc_path.read_text(encoding="utf-8"),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Brand timeline demo")
    ap.add_argument("--ratio", default="9:16", help="9:16 | 4:5 | 1:1 | 16:9 | all")
    ap.add_argument("--no-video", action="store_true", help="skip encoding, layout + lint only")
    args = ap.parse_args()

    ratios = canvas_mod.names() if args.ratio == "all" else [args.ratio]
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    print("Writing stand-in client assets")
    write_assets()

    print("\nTransition vocabulary")
    transition_strip(ratios[0]).save(OUT_DIR / "transitions.png")
    for t in transitions.ALL:
        print(f"  {t.id:14s} {t.seconds:.2f}s  {t.label}")

    sections = []
    try:
        sections.append(run_case(
            "good", GOOD, ratios, video=not args.no_video,
            blurb="A realistic thirteen-second spot. Everything in this document should pass; "
                  "anything reported here is a regression."))
        sections.append(run_case(
            "broken", BROKEN, ratios[:1], video=not args.no_video, override_ratio=False,
            blurb="The same document with faults planted throughout it on purpose &mdash; two "
                  "that would block a ship, thirteen the loader repaired as it read, and five "
                  "the linter found in the composed result. Every repair path and every "
                  "timeline-level check has a live case here, so an empty report below means a "
                  "check stopped firing, not that the document got better."))
    except Exception:
        print(traceback.format_exc())
        return 1

    review_page(sections, ratios)
    print(f"\nOutput: {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
