"""Build a BrandKit, ingest it, and probe targets in footage — the Phase 3 gate.

Phase 3's job is to make Phase 4's contract possible. The model is supposed to
emit `{"attach": "logo_primary", "to": "character_head", "placement": "on"}` with
nothing numeric in it, which only works if every number has already been derived
and stored against a *name*. This script proves that end to end:

1. Two kits are built on disk from generated plates — one sound, one with a
   fault of every kind planted in it.
2. Both are ingested and linted, so every kit check has a live case.
3. A timeline resolves `brand:` references out of the good kit and renders,
   proving the namespace stubbed in Phase 2 now reaches the client's folder.
4. Targets are probed in synthetic footage with known-good and known-bad
   regions, so the trackability gate is shown *accepting* and *rejecting*.

Step 4 is the one that matters most. A high inlier ratio does not mean a good
track — the spike saw confidence hold at 0.78-0.99 while a quad sheared into a
ribbon — so the gate has to be demonstrated saying no to something that looks
statistically fine.

    .venv\\python.exe backend\\scripts\\brand_ingest_demo.py
    .venv\\python.exe backend\\scripts\\brand_ingest_demo.py --no-video

Console output is ASCII only — these scripts run directly, without
start_backend.bat, so stdout is cp1252 and an arrow crashes the run.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2                                   # noqa: E402
import numpy as np                           # noqa: E402
from PIL import Image, ImageDraw             # noqa: E402

from config import FFMPEG_EXE                # noqa: E402
from brand import compose, draw, ingest, kit as kit_mod, lint, timeline as timeline_mod  # noqa: E402

OUT_DIR = Path(__file__).resolve().parent.parent / "outputs" / "_brand_ingest"

GOOD_SLUG = "_demo_northbound"
BAD_SLUG = "_demo_broken"

CLIP_W, CLIP_H, CLIP_FRAMES = 640, 360, 90


# ── Generated client assets ─────────────────────────────────────────────────
# Synthetic, and only so the ingest measurements can be judged without a real
# client's folder. Nothing in the pipeline synthesises imagery.

def _plate(size, hues, dot: bool = False, alpha: bool = False) -> Image.Image:
    top, bottom = hues
    img = draw.linear_gradient(size, bottom + (255,), top + (255,)).convert("RGBA")
    d = ImageDraw.Draw(img)
    w, h = size
    if dot:
        pad = min(w, h) // 5
        d.ellipse((pad, pad, w - pad, h - pad),
                  fill=tuple(min(255, c + 45) for c in top) + (255,))
    else:
        for i in range(6):
            x = round(w * (i + 0.5) / 6)
            d.line([(x, 0), (x - w // 8, h)], width=max(2, w // 90),
                   fill=tuple(min(255, c + 25) for c in bottom) + (255,))
    if alpha:
        # Punch the corners out so alpha coverage lands below the cutout
        # threshold — a PNG whose alpha channel exists but is fully opaque is a
        # rectangle, and ingest has to tell those apart.
        mask = Image.new("L", size, 0)
        ImageDraw.Draw(mask).ellipse((0, 0, w, h), fill=255)
        img.putalpha(mask)
    return img


def _write(path: Path, img: Image.Image) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)
    return path


def build_kits() -> tuple[Path, Path]:
    """Write two kits into assets/brands/ and return their roots.

    They are prefixed `_demo_` and removed at the end of the run. Writing into
    the real discovery folder rather than a private one is deliberate: the thing
    under test is *discovery*, and a kit loaded from somewhere kits do not live
    would not test it.
    """
    root = kit_mod.ensure_dir()
    good, bad = root / GOOD_SLUG, root / BAD_SLUG
    for path in (good, bad):
        shutil.rmtree(path, ignore_errors=True)

    # ── A sound kit ──
    _write(good / "logo" / "logo_primary.png",
           _plate((600, 600), ((240, 236, 228), (196, 62, 42)), dot=True, alpha=True))
    _write(good / "product" / "tin_hero.png",
           _plate((900, 900), ((196, 62, 42), (86, 22, 18)), dot=True, alpha=True))
    _write(good / "broll" / "kitchen.png",
           _plate((1440, 2560), ((150, 96, 62), (44, 28, 20))))
    _write(good / "broll" / "shelf.png",
           _plate((2560, 1440), ((62, 108, 132), (16, 34, 48))))
    (good / "brand.json").write_text(json.dumps({
        "name": "Northbound Coffee",
        "tone": ["warm", "plain-spoken", "no hype"],
        "do_not": ["never say 'game changer'", "no stock-photo smiling"],
        "accent": "#C43E2A",
        "rights_confirmed": True,
    }, indent=2), encoding="utf-8")

    # ── A kit with one of every fault ──
    #  - no brand.json at all      -> no rights affirmation (the one error)
    #  - no logo/ folder           -> nothing can close on a sting
    #  - a product shot too small  -> below the resolution floor
    #  - a product with no alpha   -> composites as a rectangle
    #  - a stray file at the root  -> ignored, with a note
    #  - an unknown role folder    -> ignored, with a note
    _write(bad / "product" / "tiny.png", _plate((180, 180), ((90, 140, 90), (20, 40, 25)), dot=True))
    _write(bad / "product" / "flat.png", _plate((900, 900), ((120, 90, 160), (30, 20, 50)), dot=True))
    _write(bad / "loose_file.png", _plate((500, 500), ((80, 80, 80), (20, 20, 20))))
    _write(bad / "fonts" / "ignored.png", _plate((500, 500), ((80, 80, 80), (20, 20, 20))))
    return good, bad


# ── Synthetic footage with a known-good and a known-bad region ──────────────

def build_clip() -> Path:
    """A panning shot carrying one trackable region and two untrackable ones.

    Three cases, and each one exists because it fails differently:

    - a **textured panel** that pans rigidly, which must be accepted;
    - a **flat panel**, a perfectly reasonable region to draw a box around with
      nothing inside it to track;
    - a **warped wall**, which is the important one. Its rows are displaced by a
      *sinusoid* that deepens over the shot. A linear velocity gradient would not
      do — a homography represents a slanted plane exactly, so a linear gradient
      is still planar and tracks fine. A sinusoidal profile is a surface no
      homography can describe, so the fit holds at first and then shears, which
      is precisely the real-footage failure mode: confidence stays high while the
      quad stops being a plausible shape.

    A first attempt used two panels moving in opposite directions inside one box
    and it was *accepted* — RANSAC discarded the second motion as outliers and
    tracked the dominant one cleanly. Two rigid motions are not non-planar. That
    is worth knowing and is why this generator looks the way it does.
    """
    frames = []
    rng = np.random.default_rng(7)
    noise = rng.integers(0, 60, (CLIP_H, CLIP_W, 3), dtype=np.uint8)

    for i in range(CLIP_FRAMES):
        frame = noise.copy()
        frame[:] = np.clip(frame.astype(np.int16) + 30, 0, 255).astype(np.uint8)
        shift = int(i * 1.2)
        progress = i / max(CLIP_FRAMES - 1, 1)

        # Rigid, well-textured, pans with the camera.
        x0, y0 = 60 + shift, 70
        for r in range(5):
            for c in range(8):
                if (r + c) % 2:
                    continue
                cv2.rectangle(frame, (x0 + c * 20, y0 + r * 20),
                              (x0 + c * 20 + 19, y0 + r * 20 + 19), (235, 228, 210), -1)

        # Non-planar: per-row sinusoidal displacement that TRAVELS through the
        # surface, so consecutive frames disagree about it too.
        for r in range(6):
            y = 200 + r * 20
            warp = int(np.sin(r * 1.15 + i * 0.42) * 30)
            for c in range(11):
                if (r + c) % 2:
                    continue
                x1 = 60 + shift + warp + c * 20
                cv2.rectangle(frame, (x1, y), (x1 + 19, y + 19), (120, 200, 235), -1)

        # Nothing to track: one solid fill.
        fx = 430 + shift
        cv2.rectangle(frame, (fx, 30), (fx + 150, 150), (78, 96, 120), -1)
        frames.append(frame)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / "plate.mp4"
    import subprocess
    proc = subprocess.Popen(
        [FFMPEG_EXE, "-y", "-f", "rawvideo", "-pix_fmt", "bgr24",
         "-s", f"{CLIP_W}x{CLIP_H}", "-r", "30", "-i", "pipe:0",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
         "-pix_fmt", "yuv420p", str(path)],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for frame in frames:
        proc.stdin.write(frame.tobytes())
    proc.stdin.close()
    proc.wait()
    return path


TARGETS = [
    # id,               box,                    kind,       what it proves
    ("textured_panel", (60, 70, 220, 170),  "surface"),  # accepted
    ("flat_panel",     (430, 30, 580, 150), "surface"),  # rejected: nothing to track
    ("tiny_corner",    (60, 70, 100, 110),  "surface"),  # rejected: box too small
    # Well textured and genuinely non-planar. This is the case a feature count
    # cannot catch and confidence actively lies about.
    ("warped_wall",    (70, 205, 290, 315), "surface"),
]


# ── Reporting ───────────────────────────────────────────────────────────────

def report_kit(slug: str) -> tuple[object, list[lint.Issue]]:
    kit = kit_mod.load(slug)
    issues = lint.check_kit(kit)
    summary = kit.summary()
    print(f"\n  kit {slug}")
    print(f"    name   : {summary['name']}")
    print(f"    assets : " + ", ".join(f"{r}={n}" for r, n in summary["assets"].items()))
    print(f"    rights : {'confirmed' if kit.rights_confirmed else 'NOT CONFIRMED'}")
    for asset in kit.assets.values():
        rec = asset.record
        detail = (f"{rec.width}x{rec.height} {rec.orientation}"
                  f"{' cutout' if rec.is_cutout else ''} accent={rec.accent}"
                  if rec else asset.kind)
        print(f"      {asset.role:8s} {asset.id:16s} {detail}")
    print(f"    lint   : {sum(i.severity == 'error' for i in issues)} error(s), "
          f"{sum(i.severity == 'warning' for i in issues)} warning(s)")
    for issue in issues:
        print(f"      [{issue.severity[:4]}] {issue.element}: {issue.message}")
    return kit, issues


def report_targets(clip: Path) -> list[ingest.TargetRecord]:
    print("\n  targets")
    records = []
    for target_id, box, kind in TARGETS:
        record = ingest.probe_target(clip, box, target_id=target_id, kind=kind,
                                     limit=CLIP_FRAMES)
        records.append(record)
        verdict = "ACCEPTED" if record.usable else "REJECTED"
        print(f"    {target_id:16s} {kind:8s} features={record.feature_count:4d} "
              f"conf={record.confidence:.2f} {verdict}")
        if record.rejected:
            print(f"      reason: {record.rejected}")
        else:
            print(f"      finish={record.finish} tracker={record.tracker} "
                  f"blend={record.blend} frames={record.frames}")
    return records


def _wrap_text(text: str, font, max_w: int, d: ImageDraw.ImageDraw, limit: int = 4) -> list[str]:
    lines, current = [], ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        if current and d.textlength(trial, font=font) > max_w:
            lines.append(current)
            current = word
            if len(lines) == limit:
                return lines
        else:
            current = trial
    if current and len(lines) < limit:
        lines.append(current)
    return lines


def target_contact(clip: Path, records: list[ingest.TargetRecord]) -> Path:
    """The quads drawn on sampled frames — the only way to judge a track.

    Captioned to stand on its own. A reviewer looking at this six months from now
    has no idea what the synthetic plate contains or why one outline is grey and
    another red, and an artifact that needs a person standing next to it to
    explain it is not much of a regression artifact.

    The grey outline in particular has to say what it is: a target rejected
    before tracking began has no track to draw, so what is drawn is the box *as
    tagged*, pinned at fixed coordinates. It slides off the subject as the shot
    pans, which looks exactly like a failed track and is not one.
    """
    from brand import tracking

    frames, _ = tracking.read_frames(clip, limit=CLIP_FRAMES)
    picks = [0, CLIP_FRAMES // 3, 2 * CLIP_FRAMES // 3, CLIP_FRAMES - 1]
    cell_w, cell_h = CLIP_W // 2, CLIP_H // 2
    pad, label_w, head_h = 10, 240, 74
    row_h = cell_h + pad

    sheet = Image.new("RGB",
                      (label_w + len(picks) * (cell_w + pad) + pad,
                       head_h + len(records) * row_h + pad), (18, 19, 22))
    d = ImageDraw.Draw(sheet)
    title = draw.load_font(15, "bold")
    font = draw.load_font(13, "bold")
    small = draw.load_font(11, "regular")

    d.text((pad, 10), "Trackability gate - four tagged regions of one panning clip",
           font=title, fill=(235, 238, 242))
    d.text((pad, 31),
           "Plate: blue checkerboard = rigid and detailed | brown square = flat, no detail | "
           "yellow band = detailed but deforming",
           font=small, fill=(139, 147, 160))
    d.text((pad, 47),
           "GREEN = tracked and accepted    RED = tracked, then rejected    "
           "GREY = box as tagged, never tracked (it does not follow the shot)",
           font=small, fill=(139, 147, 160))

    for col, idx in enumerate(picks):
        x = label_w + pad + col * (cell_w + pad)
        d.text((x, head_h - 16), f"frame {idx}", font=small, fill=(139, 147, 160))

    for row, record in enumerate(records):
        y = head_h + row * row_h
        d.text((pad, y + 4), record.id, font=font, fill=(235, 238, 242))
        d.text((pad, y + 22), "ACCEPTED" if record.usable else "REJECTED", font=small,
               fill=(150, 210, 160) if record.usable else (235, 140, 130))

        if record.usable:
            caption = (f"{record.feature_count} features, confidence "
                       f"{record.confidence:.2f} - held all {record.frames} frames")
        else:
            caption = record.rejected.split(" - ")[0].split(" — ")[0]
        for i, line in enumerate(_wrap_text(caption, small, label_w - pad * 2, d)):
            d.text((pad, y + 42 + i * 14), line, font=small, fill=(139, 147, 160))

        for col, idx in enumerate(picks):
            frame = frames[min(idx, len(frames) - 1)]
            if record.boxes and idx < len(record.boxes):
                quad = np.array(record.boxes[idx], dtype=np.float32)
                colour = (120, 220, 140) if record.usable else (110, 110, 235)
                frame = tracking.draw_debug(frame, quad, color=colour, thickness=2)
            else:
                # No track to draw. The box as tagged is still the useful thing
                # to show — the rejection says "enlarge it", and this is what
                # there is to enlarge.
                frame = tracking.draw_debug(
                    frame, ingest._box_to_quad(record.requested),
                    color=(130, 130, 140), thickness=1)
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            cell = Image.fromarray(rgb).resize((cell_w, cell_h), Image.LANCZOS)
            sheet.paste(cell, (label_w + pad + col * (cell_w + pad), y))

    path = OUT_DIR / "targets.png"
    sheet.save(path)
    return path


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
table{border-collapse:collapse;width:100%;font-size:13.5px;margin:10px 0 20px}
th,td{text-align:left;padding:7px 12px;border-bottom:1px solid var(--line)}
th{color:var(--muted);font-weight:600;font-size:12px;letter-spacing:.06em;text-transform:uppercase}
td.ok{color:#9ecfa8}td.no{color:#f0b4ac}
video{width:320px;display:block;background:#000;border:1px solid var(--line);border-radius:10px}
pre{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:16px;
    overflow-x:auto;font:12.5px/1.6 ui-monospace,SFMono-Regular,Menlo,monospace;color:#c8cfd8}
"""


def _issues_html(issues: list[lint.Issue]) -> str:
    if not issues:
        return '<ul class="issues"><li class="none">clean</li></ul>'
    return '<ul class="issues">' + "".join(
        f'<li class="{"err" if i.severity == "error" else "warn"}">'
        f'[{i.severity}] {i.element}: {i.message}</li>' for i in issues) + "</ul>"


def review_page(good_kit, good_issues, bad_issues, records, clip_name, contract) -> Path:
    rows = "".join(
        f'<tr><td>{r.id}</td><td>{r.kind}</td><td>{r.finish}</td>'
        f'<td>{r.feature_count}</td><td>{r.confidence:.2f}</td>'
        f'<td>{r.tracker}</td><td>{r.blend}</td>'
        f'<td class="{"ok" if r.usable else "no"}">{"accepted" if r.usable else "rejected"}</td></tr>'
        for r in records)
    reasons = "".join(
        f'<li class="warn">{r.id}: {r.rejected}</li>' for r in records if r.rejected)

    html = f"""<!doctype html><meta charset="utf-8"><title>Brand ingest &mdash; Phase 3</title>
<style>{REVIEW_CSS}</style>
<h1>Brand ingest &mdash; Phase 3</h1>
<p class="sub">A BrandKit is a folder. Ingest measures what is in it, refuses what cannot be
used, and derives every number a model is not allowed to invent &mdash; so that Phase 4 can
say <code>{{"attach": "logo_primary", "to": "character_head"}}</code> and nothing else.</p>

<div class="note"><b>Role comes from the folder, id from the filename.</b> Adding an asset is
a file copy. <code>brand.json</code> holds only what a folder cannot express &mdash; tone,
do-nots, a locked accent, and the rights affirmation. It never lists assets.</div>

<h2>The good kit</h2>
<p class="sub">{len(good_kit.assets)} assets across
{", ".join(f"{r}={n}" for r, n in good_kit.summary()["assets"].items())}.
Tone: {", ".join(good_kit.tone)}. Do-nots: {"; ".join(good_kit.do_not)}.</p>
{_issues_html(good_issues)}

<h2>The broken kit</h2>
<p class="sub">One fault of every kind, planted on purpose. A missing rights affirmation is
the only <b>error</b> a kit can raise &mdash; everything else is a setup warning.</p>
{_issues_html(bad_issues)}

<h2>Targets &mdash; the trackability gate</h2>
<p class="sub">Every target below is a region somebody could reasonably draw a box around.
Two of them cannot be tracked, and the point of this stage is that they are refused
<em>here</em>, while the box is still being drawn, rather than after a full render.</p>
<div class="note"><b>Confidence is a floor, not a verdict.</b> The tracking spike watched inlier
ratios hold at 0.78&ndash;0.99 while a quad sheared into a non-convex ribbon, so a high ratio
proves nothing and <code>quad_is_sane</code> remains the real test. A <em>low</em> ratio is
still informative in the one direction it points, which is how <code>warped_wall</code> below
is caught: it never fell apart and never lost its lock, it simply describes a surface no
homography fits. Three independent gates, none of which replaces another.</div>
<div class="note"><b>What this plate does not cover.</b> The gross-shear rejection &mdash; quad
degenerates while confidence stays high &mdash; needs real parallax and is exercised by
<code>brand_track_spike.py</code> against footage, not here. Two synthetic attempts failed to
provoke it: two rigid motions in one box were correctly <em>accepted</em> (RANSAC discards the
second as outliers), and a slowly deepening warp fits fine because tracking composes
<em>consecutive</em> homographies, which a gentle deformation barely perturbs.</div>
<table><tr><th>id</th><th>kind</th><th>finish</th><th>features</th><th>conf</th>
<th>tracker</th><th>blend</th><th>verdict</th></tr>{rows}</table>
{f'<ul class="issues">{reasons}</ul>' if reasons else ""}
<div class="strip"><img src="targets.png" alt="tracked targets"></div>

<h2>What the model would see</h2>
<p class="sub">Names and words, no geometry. The renderer gets the per-frame quads; the model
gets to know that a target exists, what kind of thing it is, and how long it lasts.</p>
<pre>{contract}</pre>

<h2>A timeline against the kit</h2>
<p class="sub">The same document shape as Phase 2, but its assets are <code>brand:</code>
references resolved out of the client's folder rather than a local map.</p>
{f'<video src="{clip_name}" autoplay loop muted playsinline></video>' if clip_name else
 '<p class="sub">Skipped (--no-video).</p>'}
"""
    out = OUT_DIR / "review.html"
    out.write_text(html, encoding="utf-8")
    print(f"\n  review page -> {out}")
    return out


# ── The timeline that uses the kit ──────────────────────────────────────────

def kit_timeline() -> dict:
    return {
        "brand": GOOD_SLUG,
        "format": "kit-resolved",
        "ratio": "9:16",
        "beats": [
            {"id": "hook", "template": "hook_slam", "duration": 2.4,
             "slots": {"kicker": "from the kit", "line": "Every asset here came from a folder"},
             "bg": {"asset": "brand:kitchen", "motion": "push_in"},
             "transition_out": "whip_left"},
            {"id": "product", "template": "product_callout", "duration": 2.4,
             "slots": {"label": "The vacuum tin", "sub": "resolved as brand:tin_hero"},
             "assets": {"product": "brand:tin_hero"},
             "transition_out": "dip_to_black"},
            {"id": "close", "template": "logo_sting", "duration": 2.4,
             "slots": {"name": "Northbound Coffee", "cta": "northbound.co"},
             "assets": {"logo": "brand:logo_primary"}},
        ],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Brand ingest demo")
    ap.add_argument("--no-video", action="store_true", help="skip encoding the timeline")
    ap.add_argument("--keep-kits", action="store_true",
                    help="leave the _demo_ kits in assets/brands/ afterwards")
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    print("Building demo kits in assets/brands/")
    build_kits()

    try:
        good_kit, good_issues = report_kit(GOOD_SLUG)
        _bad_kit, bad_issues = report_kit(BAD_SLUG)

        print("\nBuilding synthetic plate")
        clip = build_clip()
        records = report_targets(clip)
        target_contact(clip, records)

        contract = json.dumps([ingest.as_dict(r) for r in records], indent=2)
        (OUT_DIR / "targets.json").write_text(
            json.dumps([ingest.as_dict(r, with_boxes=True) for r in records], indent=2),
            encoding="utf-8")

        print("\nTimeline resolved from the kit")
        doc = kit_timeline()
        (OUT_DIR / "kit_timeline.json").write_text(json.dumps(doc, indent=2), encoding="utf-8")
        tl = timeline_mod.from_dict(doc, base_dir=OUT_DIR)
        issues = lint.check_timeline(tl)
        resolved = sum(1 for b in tl.beats if b.bg.image is not None or b.assets)
        print(f"    {len(tl.beats)} beats, {tl.duration:.2f}s, "
              f"{resolved}/{len(tl.beats)} beats resolved an asset from the kit")
        print(f"    accent from kit: {tl.accent}")
        print(f"    lint: {sum(i.severity == 'error' for i in issues)} error(s), "
              f"{sum(i.severity == 'warning' for i in issues)} warning(s)")
        for issue in issues:
            print(f"      [{issue.severity[:4]}] {issue.element}: {issue.message}")

        clip_name = None
        if not args.no_video:
            result = compose.render_timeline(tl, OUT_DIR / "kit_render", preset="veryfast")
            clip_name = f"kit_render/{Path(result['final_path']).name}"
            print(f"    rendered {result['frames']} frames -> {clip_name}")

        review_page(good_kit, good_issues, bad_issues, records, clip_name, contract)
    except Exception:
        print(traceback.format_exc())
        return 1
    finally:
        if not args.keep_kits:
            for slug in (GOOD_SLUG, BAD_SLUG):
                shutil.rmtree(kit_mod.BRANDS_DIR / slug, ignore_errors=True)
            print("\n  removed the _demo_ kits (--keep-kits to leave them)")

    print(f"\nOutput: {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
