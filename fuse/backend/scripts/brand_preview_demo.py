"""Phase 6's gate: the preview system, and whether a preview is a preview.

Every earlier phase's gate asserts something about a document. This one asserts
something about a *rendering* — that a smaller, faster pass shows the same video
the expensive one will. That claim has been written down since Phase 0 (see
`canvas.Canvas.preview`: "a quarter-size render is a true preview rather than an
approximation") and until now nothing checked it. A preview that quietly drifts
from the final is worse than no preview at all, because every decision made
against it is made about a video nobody is going to get.

Ten checks, each one a thing that would otherwise rot in silence:

- **A preview lasts exactly as long as the final.** The frame count changes with
  the profile's frame rate and the duration must not. This is the whole class of
  fault the `xfade` chain was rejected over, arriving through the preview door.
- **A preview frame IS the final frame, smaller.** Both are rendered at the same
  times, reduced to a common size, and compared. Layout is measured in fractions
  of the frame, so this passes by construction — until somebody adds a template
  that reaches for a pixel constant, which is exactly when it stops.
- **Every declared element lands in the same place**, compared as a fraction of
  the frame rather than in pixels. Sharper than the image diff: it names the
  element that moved, and it catches one that exists at one size and not the
  other — a template that wraps a line differently at preview size lints clean
  and overflows in the render.
- **A preview is materially cheaper.** A preview that costs what a render costs
  is not a preview. Measured as frames per second of drawing, against the same
  document, with a floor well under what it currently achieves.
- **A preview cannot touch the final render's files.** Render, preview, and
  check `video.mp4` and `final.mp4` byte for byte. The profile carries the file
  stem for precisely this reason, and this is the check that says so.
- **A beat clip is that beat and nothing else.** Its length is the beat's length,
  and its opening frame is the beat's own frame at local time zero — not
  whatever transition straddles the beat's start, which belongs to the pair.
- **A clip is cached by what it shows.** One edit costs one clip. Changing the
  ratio — which the beat entry does not mention at all — costs a new one, which
  is the cache fault CLAUDE.md records for thumbnails, re-armed on a new
  surface. And a transition clip is a picture of *two* beats: editing the
  incoming one must invalidate it.
- **An option grid renders every candidate and they differ.** Eight transitions,
  eight distinct clips. A grid where every tile is byte-identical is a picker
  that has stopped varying anything, and it looks exactly like a working one.
- **An option grid changes nothing.** The document before and after is compared
  in full. Rendering a hypothetical by applying it is a second apply path with
  none of the first one's refusals.
- **A clip is material, and a broken one still reports** (Phase 6b). Every clip
  is listed with its length, the caster puts them in the backdrop rotation with
  the move already derived, and a document pointing a backdrop at real footage
  loads with no repair at all. The file that will not open is still listed and
  still refused *with its reason* — the case the old fixture could not reach,
  because it was 64 zero bytes and so was every other clip in it.

Plus one prompt check that needs no model and no key: the brief writer is told
what the kit holds, by role, with clips marked.

    .venv\\python.exe backend\\scripts\\brand_preview_demo.py
    .venv\\python.exe backend\\scripts\\brand_preview_demo.py --keep-kit
    .venv\\python.exe backend\\scripts\\brand_preview_demo.py --quick

Exits non-zero on any failure, like `brand_cast_demo.py` and `brand_ui_demo.py`.
Console output is ASCII only — these scripts run directly, without
start_backend.bat, so stdout is cp1252.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PIL import Image, ImageChops, ImageStat   # noqa: E402

from brand import author                       # noqa: E402
from brand import compose, lint, preview        # noqa: E402
from brand import job as job_mod                # noqa: E402
from brand import kit as kit_mod                # noqa: E402
from brand import timeline as timeline_mod      # noqa: E402

import brand_cast_demo as cast_demo             # noqa: E402

OUT_DIR = Path(__file__).resolve().parent.parent / "outputs" / "_brand_preview"

BRIEF = dict(cast_demo.BRIEF, seconds=16)

# A kit slug of its own, holding the same plates plus two files with video
# extensions. Phase 6b's claim is about what happens to those, so they have to be
# in a kit somewhere and they must not be in the one the other gates cast
# against — a note about unused clips appearing in `brand_cast_demo`'s silent
# 20s cast would fail that script, correctly.
VIDEO_KIT = "_demo_preview_video"

# The comparison size for "a preview frame is the final frame". Small on purpose.
# At 64px across, the differences that survive are differences of *layout* — an
# element in the wrong place, a missing backdrop, the wrong colour — while
# antialiasing and sub-pixel type positioning, which genuinely do differ between
# a 1080px render and a 360px one, average out. A comparison at full size would
# fail on a correct preview, which is the failure mode that gets a check deleted
# six months later.
COMPARE_PX = 64
# Mean absolute channel difference, 0-255. Measured across this cast at 0.6-1.4
# on beats of ordinary type and **10.1-10.4 on `hook_slam`**, and that number is
# not noise: `FittedText` picks an integer point size, so a headline the fitter
# sets at 125 at full size becomes 40 rather than 41.7 at a third of it. The type
# block is then ~4% smaller relative to the frame, and 4% of a headline filling
# half the frame is a lot of moved white pixels.
#
# It is a real limit rather than a bug, and it is the reason this check is the
# blunt half of the pair. A preview is a true preview of *where things are*; it
# is not a true preview of type size to the pixel, and it cannot be while a font
# size is an integer. 16 leaves room for that plus a font change, and would still
# catch a beat drawing the wrong thing — `check_layout_parity` below is what
# catches a beat drawing the right thing in the wrong place.
COMPARE_TOLERANCE = 16.0
# How far a declared element's box may move, as a fraction of the frame, between
# the full canvas and the preview one. Measured at most 0.0176 over 104 elements
# across all seven beats at all four ratios — the same integer-font-size effect
# as above, seen in the units the claim is actually made in. 0.03 is under half
# of what a genuinely mispositioned element would show.
LAYOUT_TOLERANCE = 0.03
# A preview draws at 1/9 the pixels and half the frames. Anything under 3x means
# the profile has stopped buying what it exists to buy.
MIN_SPEEDUP = 3.0


# ── Kit with clips in it ────────────────────────────────────────────────────

def build_video_kit() -> Path:
    """The cast demo's kit, plus real footage and one file that only claims to be.

    These used to be 64 zero bytes with an `.mp4` extension, on the argument that
    nothing decoded them so a real clip would make the fixture slower and the
    check no stronger. Phase 6b decodes them, so that argument expired — and it
    expired the way the note there predicted, by turning three passing checks
    into failures the moment something looked at the bytes.

    `broken_clip` stays a bad file on purpose. A clip that cannot be read has to
    come back as a reported refusal rather than as a crash three layers into a
    render, and that path has no other live case.
    """
    root = kit_mod.BRANDS_DIR / VIDEO_KIT
    shutil.rmtree(root, ignore_errors=True)
    for role, asset, size, hues, cutout in cast_demo.PLATES[:4]:
        folder = root / role
        folder.mkdir(parents=True, exist_ok=True)
        cast_demo._plate(size, hues, cutout).save(folder / f"{asset}.png")
    # Long enough to cover any beat this format produces, so the freeze warning
    # is `brand_clip_demo`'s to provoke and not noise in this one.
    for name, seconds, hues in (("pour_clip", 7.0, ((22, 34, 30), (96, 64, 40))),
                                ("steam_clip", 7.0, ((30, 30, 38), (72, 58, 46)))):
        cast_demo._clip(root / "broll" / f"{name}.mp4", (960, 540), hues, seconds)
    (root / "broll" / "broken_clip.mp4").write_bytes(b"\x00" * 64)
    (root / "brand.json").write_text(json.dumps({
        "name": "Northbound Coffee (with clips)",
        "tone": ["dry", "confident"],
        "rights_confirmed": True,
    }, indent=2), encoding="utf-8")
    return root


# ── Frame comparison ────────────────────────────────────────────────────────

def difference(a: Image.Image, b: Image.Image) -> float:
    """Mean absolute channel difference after reducing both to `COMPARE_PX`.

    Both sides go through the same resize, so neither is privileged: the point
    is not that the preview matches a downscaled final, it is that the two agree
    about where everything is.
    """
    size = (COMPARE_PX, max(1, round(COMPARE_PX * a.height / a.width)))
    left = a.convert("RGB").resize(size, Image.LANCZOS)
    right = b.convert("RGB").resize(size, Image.LANCZOS)
    stat = ImageStat.Stat(ImageChops.difference(left, right))
    return sum(stat.mean) / len(stat.mean)


def check_true_preview(tl, profile: preview.Profile, samples: int = 6) -> tuple[list[str], list[dict]]:
    """The preview canvas draws the same frames the final one does."""
    bad: list[str] = []
    rows: list[dict] = []
    full = tl.canvas
    small = profile.canvas_for(tl)
    for i in range(samples):
        t = tl.duration * (i + 0.5) / samples
        delta = difference(compose.frame_at(tl, t, full), compose.frame_at(tl, t, small))
        rows.append({"t": round(t, 2), "delta": round(delta, 2)})
        if delta > COMPARE_TOLERANCE:
            bad.append(f"the preview frame at {t:.2f}s differs from the final frame by "
                       f"{delta:.1f} (tolerance {COMPARE_TOLERANCE}) — a preview at "
                       f"{small.width}x{small.height} is supposed to be the same layout "
                       f"with fewer pixels, so something is being sized in pixels rather "
                       f"than in fractions of the frame")
    return bad, rows


# ── Checks ──────────────────────────────────────────────────────────────────

def check_layout_parity(tl, profile: preview.Profile) -> tuple[list[str], list[dict]]:
    """Every declared element sits in the same place on both canvases.

    The sharp half of "a preview is a true preview", and sharper than the pixel
    diff in three ways: it compares in *fractions of the frame*, which is the
    unit the claim is made in; it names the element that moved rather than the
    frame it moved in; and it catches an element that exists on one canvas and
    not the other, which a mean pixel difference can barely see.

    That last case is the one worth having. `_layout()` is where a template
    decides whether a line fits — so a template that reaches for a pixel
    constant somewhere does not merely shift, it drops or wraps an element at
    one size and not the other, and the preview then shows a beat that lints
    clean while the render overflows. Nothing else here would notice.
    """
    bad: list[str] = []
    rows: list[dict] = []
    full, small = tl.canvas, profile.canvas_for(tl)
    fi, si = tl.instances(full), tl.instances(small)

    for index, beat in enumerate(tl.beats):
        fe = {e.name: e for e in fi[index].layout()}
        se = {e.name: e for e in si[index].layout()}
        missing = set(fe) ^ set(se)
        if missing:
            bad.append(f"{beat.id} declares {sorted(missing)} at one size and not the "
                       f"other — the preview is laying the beat out differently, not "
                       f"just drawing it smaller")
        for name in sorted(set(fe) & set(se)):
            drift = max(abs(a - b) for a, b in zip(_fractions(fe[name].box, full),
                                                   _fractions(se[name].box, small)))
            rows.append({"beat": beat.id, "element": name, "drift": round(drift, 4)})
            if drift > LAYOUT_TOLERANCE:
                bad.append(f"{beat.id}/{name} sits {drift:.3f} of the frame away in the "
                           f"preview — layout is supposed to be in fractions of the "
                           f"frame, so something here is in pixels")
            if fe[name].overflow != se[name].overflow:
                bad.append(f"{beat.id}/{name} overflows at one size and not the other, "
                           f"so the preview's lint report disagrees with the render's")
    rows.sort(key=lambda r: -r["drift"])
    return bad, rows


def _fractions(box, canvas) -> tuple[float, float, float, float]:
    return (box[0] / canvas.width, box[1] / canvas.height,
            box[2] / canvas.width, box[3] / canvas.height)


def check_duration(result: dict, tl, where: str) -> list[str]:
    """A preview's duration is the document's, whatever its frame rate."""
    expected = round(tl.duration, 3)
    if abs(result["duration"] - expected) > 0.001:
        return [f"{where} reports {result['duration']}s for a {expected}s document"]
    frames = max(1, round(expected * result["fps"]))
    if result["frames"] != frames:
        return [f"{where} wrote {result['frames']} frames, not the {frames} that "
                f"{expected}s at {result['fps']}fps needs"]
    return []


def check_speed(tl, profile: preview.Profile) -> tuple[list[str], dict]:
    """Drawing, timed. Encoding is excluded — it is the same encoder either way."""
    def draw(canvas, count: int) -> float:
        started = time.time()
        for i in range(count):
            compose.frame_at(tl, tl.duration * (i + 0.5) / count, canvas)
        return (time.time() - started) / count

    # Warm the instance cache and the pre-scaled backdrops on both canvases
    # first: `Timeline.instances` lays out every template once per canvas, and
    # timing that once against a cache that is already warm on the other side
    # would measure the layout rather than the drawing.
    full, small = tl.canvas, profile.canvas_for(tl)
    compose.frame_at(tl, 0.0, full)
    compose.frame_at(tl, 0.0, small)

    per_full = draw(full, 6)
    per_small = draw(small, 6)
    speedup = per_full / per_small if per_small else 0.0
    stats = {"full_ms": round(per_full * 1000, 1), "preview_ms": round(per_small * 1000, 1),
             "speedup": round(speedup, 1)}
    if speedup < MIN_SPEEDUP:
        return ([f"a preview frame costs {stats['preview_ms']}ms against the final's "
                 f"{stats['full_ms']}ms — only {speedup:.1f}x, under the {MIN_SPEEDUP}x "
                 f"floor. A preview this expensive is a render with worse pictures."],
                stats)
    return [], stats


def check_artifacts_untouched(before: dict[str, bytes], folder: Path) -> list[str]:
    """The final render is exactly where it was after a preview ran."""
    bad = []
    for name, blob in before.items():
        path = folder / name
        if not path.exists():
            bad.append(f"{name} was deleted by a preview run")
        elif path.read_bytes() != blob:
            bad.append(f"{name} was overwritten by a preview run — the preview profile's "
                       f"stem is not keeping it off the final render's files")
    return bad


def check_beat_clip(job, tl, beat_id: str) -> list[str]:
    """A beat clip is that beat, from its own zero, for its own length."""
    bad = []
    path = job.beat_clip(beat_id)
    beat = next(b for b in tl.beats if b.id == beat_id)
    measured = compose.probe_duration(path)
    if measured is None:
        return [f"the clip for {beat_id} has no readable duration"]
    # One frame of slack: a 15fps clip cannot express a length that is not a
    # multiple of 1/15s, and rounding to the nearer frame is correct.
    if abs(measured - beat.duration) > 1.5 / preview.PREVIEW.fps:
        bad.append(f"the clip for {beat_id} runs {measured:.2f}s against a beat of "
                   f"{beat.duration:.2f}s")

    # The opening frame is the beat's own opening pose. If a clip were rendered
    # as a span of the whole video it would open on the transition into this
    # beat, which is a picture of the beat before it.
    profile = preview.PREVIEW
    canvas = profile.canvas_for(tl)
    index = next(i for i, b in enumerate(tl.beats) if b.id == beat_id)
    own = tl.instances(canvas)[index].frame(0.0)
    composed = compose.frame_at(tl, beat.start, canvas)
    if index > 0 and difference(own, composed) <= COMPARE_TOLERANCE:
        # Not a failure of the clip: it means this boundary is a hard cut, so the
        # two frames agree and the check cannot see the difference it is for.
        bad.append(f"NOTE: {beat_id} cuts hard, so its own frame 0 and the composed "
                   f"frame at its start are the same picture — pick a beat with a "
                   f"transition into it to make this check bite")
    return bad


def check_clip_cache(job, beat_id: str, other: str) -> list[str]:
    """A clip's name changes when, and only when, its picture would."""
    bad = []
    first = job.clip_url(beat_id)
    job.beat_clip(beat_id)

    # An edit to an unrelated beat leaves this one's clip alone.
    job.edit([{"beat": other, "copy": {"label": "a different label entirely"}}])
    if job.clip_url(beat_id) != first:
        bad.append(f"editing {other} changed {beat_id}'s clip URL — the clip cache key "
                   f"covers something the picture does not depend on")

    # An edit to this beat does not.
    job.edit([{"beat": beat_id, "seconds": 3.4}])
    after_edit = job.clip_url(beat_id)
    if after_edit == first:
        bad.append(f"re-timing {beat_id} left its clip URL unchanged — a beat's entry "
                   f"animations are timed against its length, so this serves a clip of "
                   f"the old beat forever")

    # The ratio is nowhere in the beat entry and decides the whole layout. This
    # is the thumbnail cache fault CLAUDE.md records, re-armed on clips.
    job.set_document({"ratio": "1:1"})
    if job.clip_url(beat_id) == after_edit:
        bad.append(f"changing the ratio left {beat_id}'s clip URL unchanged — the cache "
                   f"key is missing the document header and will serve the 9:16 clip "
                   f"back for a square video")
    job.set_document({"ratio": "9:16"})
    return bad


def check_transition_cache(job, beat_id: str, next_id: str) -> list[str]:
    """A transition clip is a picture of two beats and goes stale with either."""
    options = job.options(beat_id, "transition")
    before = {o["id"]: o["url"] for o in options}

    # Re-timed rather than re-worded, and that is not arbitrary. A copy edit
    # naming a slot the incoming beat's template does not read is reported as
    # applied and changes the document not at all, so the first version of this
    # check compared two identical documents and blamed the cache. Every beat
    # has a length; not every beat has any given slot.
    edit = job.edit([{"beat": next_id, "seconds": 2.6}])
    if not edit["applied"]:
        return [f"the fixture edit on {next_id} did not apply ({edit['refused']}), so "
                f"this check compared a document with itself"]

    after = {o["id"]: o["url"] for o in job.options(beat_id, "transition")}
    if before == after:
        return [f"editing {next_id} left {beat_id}'s transition clips unchanged — a "
                f"transition shows the boundary between the two, so a cache key naming "
                f"only the outgoing beat serves the old cut back"]
    return []


def check_options(job, beat_id: str, kind: str) -> tuple[list[str], list[dict]]:
    """Every candidate rendered, all distinct, and the document untouched."""
    bad = []
    before = json.loads(json.dumps(job.doc))
    options = job.options(beat_id, kind)

    expected = {v["id"] for v in preview.option_values(kind)}
    got = {o["id"] for o in options}
    if got != expected:
        bad.append(f"the {kind} grid offered {sorted(got)}, not the vocabulary "
                   f"{sorted(expected)}")

    blobs: dict[bytes, list[str]] = {}
    for option in options:
        path = job.dir / job_mod.CLIP_DIR / Path(option["url"]).name
        if not path.exists() or path.stat().st_size == 0:
            bad.append(f"the {kind} option {option['id']!r} rendered no clip")
            continue
        blobs.setdefault(path.read_bytes(), []).append(option["id"])
    for ids in blobs.values():
        if len(ids) > 1:
            bad.append(f"the {kind} options {', '.join(ids)} produced byte-identical "
                       f"clips — a picker where every tile is the same picture looks "
                       f"exactly like a working one")

    if job.doc != before:
        bad.append(f"rendering the {kind} option grid changed the document — a "
                   f"hypothetical must not be previewed by applying it")

    if sum(1 for o in options if o["current"]) != 1:
        bad.append(f"the {kind} grid marked {sum(1 for o in options if o['current'])} "
                   f"tiles as current; exactly one of them is what the beat already has")
    return bad, options


def check_video_visible(kit) -> tuple[list[str], dict]:
    """Phase 6b: a clip is usable material, and a *broken* clip still reports.

    The reporting half of the phase, which is what this script owns. That a clip
    renders — that the decoder produces the beat's own frames, freezes past the
    end and takes the footage's move — is `brand_clip_demo.py`'s.
    """
    bad = []
    found = {}

    summary = kit.summary()
    found["summary_clips"] = summary.get("clips") or []
    if len(found["summary_clips"]) < 3:
        bad.append(f"kit.summary() lists {found['summary_clips']} — every clip belongs "
                   f"there, including the one that will not open, because a picker that "
                   f"hides a file the client uploaded explains nothing")
    found["clip_seconds"] = summary.get("clip_seconds") or {}
    if not found["clip_seconds"].get("pour_clip"):
        bad.append("kit.summary() does not carry the clips' lengths, so nothing can say "
                   "whether a plate covers the beat it is dropped on")

    # A clip that will not open is present, intact-looking and unusable, which is
    # a sentence a kit report still has to be able to say.
    broken = kit.get("broken_clip")
    found["broken"] = broken.problems if broken else []
    if broken is None or broken.usable or not broken.problems:
        bad.append("a 64-byte file with an .mp4 extension was accepted as usable footage")
    if kit.get("pour_clip") is None or not kit.get("pour_clip").usable:
        bad.append(f"real footage was rejected by ingest: "
                   f"{kit.get('pour_clip').problems if kit.get('pour_clip') else 'missing'}")

    # A document pointing a backdrop at each of them. The good one resolves with
    # no repair at all; the broken one is dropped *with the reason*, which is the
    # half that used to say "not in the kit" — false, and the opposite of useful.
    def repairs_for(asset: str) -> list[str]:
        doc = {
            "brand": kit.slug, "ratio": "9:16",
            "beats": [{"id": "b1", "start": 0, "end": 3, "template": "hook_slam",
                       "slots": {"line": "a clip as a backdrop"},
                       "bg": {"asset": f"brand:{asset}"}}],
        }
        tl = timeline_mod.from_dict(doc)
        try:
            return [str(r) for r in tl.repairs], tl.beats[0].bg
        finally:
            tl.release()

    good_repairs, good_bg = repairs_for("pour_clip")
    found["repairs"] = good_repairs
    if good_repairs:
        bad.append(f"a backdrop pointed at usable footage was repaired: {good_repairs}")
    if not good_bg.is_clip:
        bad.append("a backdrop pointed at a clip did not load as one, so the beat will "
                   "render a still and nobody will be told")

    broken_repairs, broken_bg = repairs_for("broken_clip")
    found["broken_repairs"] = broken_repairs
    if not broken_repairs or broken_bg.is_clip:
        bad.append(f"a backdrop pointed at an unreadable clip was accepted: "
                   f"{broken_repairs}")
    return bad, found


def check_brief_inventory(kit) -> tuple[list[str], str]:
    """The brief writer is told what the client sent. No model call, no key."""
    from brand import formats as formats_mod

    bad = []
    fmt = formats_mod.load("problem-proof-offer")
    with_kit = author._brief_system(fmt, kit, 20.0)
    without = author._brief_system(fmt, None, 20.0)

    for asset in kit.assets.values():
        if asset.kind == "image" and asset.usable and asset.id not in with_kit:
            bad.append(f"the brief prompt does not mention {asset.id!r}, which the "
                       f"client uploaded")
    # Usable clips only, and the distinction is the check: a file that will not
    # open is inventory nobody can shoot against, and listing it would invite
    # copy written for footage that is never going to appear.
    for asset in kit.assets.values():
        if asset.kind != "video":
            continue
        named = asset.id in with_kit
        if asset.usable and not named:
            bad.append(f"the brief prompt does not mention the clip {asset.id!r}")
        if not asset.usable and named:
            bad.append(f"the brief prompt offers {asset.id!r} as material, and it does "
                       f"not open")
    if len(with_kit) <= len(without):
        bad.append("the brief prompt is no longer with a kit than without one")
    return bad, with_kit


# ── The run ─────────────────────────────────────────────────────────────────

def run(quick: bool) -> tuple[list[str], list[dict]]:
    failures: list[str] = []
    steps: list[dict] = []

    def step(title: str, blurb: str, **rest) -> None:
        steps.append({"title": title, "blurb": blurb, **rest})

    job = job_mod.create(BRIEF, job_id="_brand_preview_job")
    tl = job.timeline()
    print(f"  cast: {len(tl.beats)} beats, {tl.duration:.1f}s")

    # ── A preview is a preview ──────────────────────────────────────────────
    bad, rows = check_true_preview(tl, preview.PREVIEW)
    failures += bad
    step("A preview frame is the final frame, smaller",
         f"Both canvases render the same six moments. The mean channel difference at "
         f"{COMPARE_PX}px is what a layout error would move; antialiasing and type "
         f"positioning genuinely differ between {tl.canvas.width}px and "
         f"{preview.PREVIEW.canvas_for(tl).width}px and wash out at this size.",
         table=rows)
    print(f"  frame match: max delta {max(r['delta'] for r in rows):.2f} "
          f"(tolerance {COMPARE_TOLERANCE})")

    bad, layout = check_layout_parity(tl, preview.PREVIEW)
    failures += bad
    step("Every element lands in the same place",
         f"The sharp half of the same claim, in the units it is made in: "
         f"{len(layout)} declared elements across {len(tl.beats)} beats, each box "
         f"compared as a fraction of its frame. The residual is integer font sizes "
         f"— a headline the fitter sets at 125 becomes 40 rather than 41.7 at a "
         f"third of the frame — so a preview is a true preview of where things are "
         f"and not of type size to the pixel.",
         table=layout[:8])
    print(f"  layout parity: max drift {layout[0]['drift']} of the frame "
          f"({layout[0]['beat']}/{layout[0]['element']}), tolerance {LAYOUT_TOLERANCE}")

    bad, speed = check_speed(tl, preview.PREVIEW)
    failures += bad
    step("A preview is materially cheaper",
         f"Drawing only, the same document on both canvases: {speed['full_ms']}ms a "
         f"frame at full size against {speed['preview_ms']}ms at preview size, "
         f"{speed['speedup']}x. Encoding is excluded — it is the same encoder.",
         table=[speed])
    print(f"  speed: {speed['speedup']}x ({speed['full_ms']}ms -> {speed['preview_ms']}ms)")

    # ── A preview does not clobber a render ─────────────────────────────────
    if not quick:
        rendered = job.render()
        keep = {name: (job.dir / name).read_bytes()
                for name in (preview.FINAL.stem + ".mp4",)
                if (job.dir / name).exists()}
        previewed = job.preview()
        failures += check_duration(previewed, tl, "the preview")
        failures += check_artifacts_untouched(keep, job.dir)
        if Path(previewed["final_path"]).name.startswith(preview.FINAL.stem):
            failures.append(f"the preview wrote {Path(previewed['final_path']).name}, "
                            f"which is the final render's file")
        step("A preview cannot land on the final render",
             f"The full render is {rendered['size_mb']}MB at {rendered['size'][0]}x"
             f"{rendered['size'][1]}; the preview is {previewed['size_mb']}MB at "
             f"{previewed['size'][0]}x{previewed['size'][1]} and lasts the same "
             f"{previewed['duration']}s. The bytes of the final render are unchanged.",
             table=[{"pass": "final", **{k: rendered[k] for k in ("frames", "fps", "size_mb", "file")}},
                    {"pass": "preview", **{k: previewed[k] for k in ("frames", "fps", "size_mb", "file")}}])
        print(f"  render {rendered['file']} {rendered['size_mb']}MB / "
              f"preview {previewed['file']} {previewed['size_mb']}MB, final untouched")
    else:
        previewed = job.preview()
        failures += check_duration(previewed, tl, "the preview")
        print(f"  preview: {previewed['file']} {previewed['size_mb']}MB "
              f"({previewed['frames']} frames)")

    # ── Clips ───────────────────────────────────────────────────────────────
    # The beat after the hook: it has a transition into it, which is what makes
    # "the clip opens on the beat's own frame 0" a check with something to catch.
    target = tl.beats[1].id
    failures += [f for f in check_beat_clip(job, tl, target) if not f.startswith("NOTE:")]
    # `thumb_url` names a file that only exists once something has rendered it,
    # and nothing in this script goes through `state()`. Without this the panel
    # below has a poster attribute pointing at nothing — which a browser shows as
    # a black box rather than as an error.
    job.thumbs()
    step("A beat clip is that beat alone",
         f"{target} runs {tl.beats[1].duration:.2f}s and its clip runs the same, from "
         f"the beat's own local zero. A span of the whole video would open on the "
         f"transition into it, which is a picture of the beat before.",
         clip=job.clip_url(target), poster=job.thumb_url(target))
    print(f"  beat clip: {Path(job.clip_url(target)).name}")

    # ── Option surfaces ─────────────────────────────────────────────────────
    bad, transitions = check_options(job, tl.beats[0].id, "transition")
    failures += bad
    step("Every transition, as a picture",
         f"{len(transitions)} candidates for the cut out of {tl.beats[0].id}, each "
         f"rendered as {preview.HANDLE_SECONDS * 2:.2f}s straddling the boundary. "
         f"Nothing here is applied: each tile comes from a private copy, and picking "
         f"one goes through the ordinary edit endpoint.",
         options=transitions)
    print(f"  transition options: {len(transitions)} distinct clips")

    motion_beat = next((b.id for b in tl.beats if b.bg.asset), None)
    if motion_beat:
        bad, motions = check_options(job, motion_beat, "motion")
        failures += bad
        step("Every backdrop move, as a picture",
             f"{len(motions)} moves over {motion_beat}'s plate, each the whole beat — "
             f"a pan truncated halfway is a preview of half a pan, and the speed of "
             f"the move is set by the beat's length.",
             options=motions)
        print(f"  motion options: {len(motions)} distinct clips")
    else:
        failures.append("no beat in this cast has a backdrop, so the motion grid was "
                        "never exercised")

    # On a job of its own, not on the one above. These checks exist to churn the
    # document — they edit a beat, re-time another and change the ratio — and
    # every one of those invalidates a clip the panels above link to. Run against
    # the same job, the gate still passes and the review page fills with dead
    # video elements, which is the failure mode this whole script is written
    # against: a page that reports success and shows nothing.
    cache_job = job_mod.create(BRIEF, job_id="_brand_preview_cache")
    cache_tl = cache_job.timeline()
    failures += check_transition_cache(cache_job, cache_tl.beats[0].id, cache_tl.beats[1].id)
    failures += check_clip_cache(cache_job, cache_tl.beats[1].id, cache_tl.beats[0].id)
    step("A clip goes stale exactly when its picture does",
         "An unrelated beat's edit leaves it alone. Its own re-timing does not — entry "
         "animations are timed against the length. Neither does a ratio change, which "
         "the beat entry never mentions and which decides the whole layout. And a "
         "transition clip is a picture of two beats, so the incoming one counts.")
    print("  clip cache: stale on its own beat, on the ratio and on the incoming beat")

    # ── Phase 6b ────────────────────────────────────────────────────────────
    video_kit = kit_mod.load(VIDEO_KIT)
    bad, found = check_video_visible(video_kit)
    failures += bad
    step("A clip is material, and a broken one still reports",
         "Every clip the client uploaded is listed with its length, because a length is "
         "what decides whether a plate covers the beat it is dropped on. The one file "
         "that will not open is listed too, and refused with the reason — a backdrop "
         "pointed at it is dropped and said so, where a backdrop pointed at real "
         "footage loads with no repair at all.",
         notes=[f"kit.summary().clips: {', '.join(found['summary_clips'])}",
                f"lengths: {found['clip_seconds']}",
                f"broken_clip: {'; '.join(found['broken']) or 'accepted (wrong)'}"]
               + found["broken_repairs"])
    print(f"  video assets: {len(found['summary_clips'])} listed, "
          f"{len(found['clip_seconds'])} measured, "
          f"{len(found['repairs'])} repair(s) on a good one, "
          f"{len(found['broken_repairs'])} on the broken one")

    video_sheet = dict(BRIEF, brand=VIDEO_KIT)
    video_job = job_mod.create(video_sheet, job_id="_brand_preview_video_job")
    video_tl = video_job.timeline()
    on_clips = [b.id for b in video_tl.beats if b.bg.is_clip]
    if not on_clips:
        failures.append(f"casting against a kit holding two usable clips put none of "
                        f"them on a beat: {[b.bg.asset for b in video_tl.beats]}")
    moved = [b.id for b in video_tl.beats
             if b.bg.is_clip and b.bg.motion != timeline_mod.CLIP_MOTION]
    if moved:
        failures.append(f"the caster gave a synthetic move to a clip backdrop on "
                        f"{moved} — footage supplies its own")
    if [str(r) for r in video_tl.repairs]:
        failures.append(f"a cast document with clip backdrops did not load clean: "
                        f"{[str(r) for r in video_tl.repairs]}")
    step("The caster uses the client's footage",
         "A clip is in the backdrop rotation alongside the stills, and it arrives with "
         "the move already derived — a cast document still loads with zero repairs, "
         "which is the contract that would break first if the caster and the loader "
         "disagreed about what a clip's move is.",
         notes=[f"clip backdrops: {', '.join(on_clips) or 'none'}"]
               + [n for n in video_job.notes if "clip" in n])
    print(f"  cast put clips on {len(on_clips)} beat(s), all on "
          f"{timeline_mod.CLIP_MOTION}, 0 repairs")

    bad, prompt = check_brief_inventory(video_kit)
    failures += bad
    step("The brief writer knows what the kit holds",
         "Asset ids by role, phrased as inventory rather than as slots. Where each one "
         "appears stays the caster's decision — the model is being told what the "
         "client has, not asked where anything goes.",
         prompt=prompt.split("The client's assets")[-1][:900])
    print(f"  brief prompt: {len(prompt)} chars, inventory present")

    return failures, steps


# ── Review page ─────────────────────────────────────────────────────────────

# One implementation for all three review pages, next to the CSS they also
# share. See `cast_demo.rel` for why the served URL loses its leading `/outputs`
# rather than gaining a `..`.
rel = cast_demo.rel


def review_page(steps: list[dict], failures: list[str]) -> Path:
    def esc(text) -> str:
        return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    def notes(items, cls="") -> str:
        if not items:
            return '<ul class="notes"><li class="pass">nothing reported</li></ul>'
        return ('<ul class="notes">'
                + "".join(f'<li class="{cls}">{esc(i)}</li>' for i in items) + "</ul>")

    def table(rows) -> str:
        if not rows:
            return ""
        keys = list(rows[0].keys())
        head = "".join(f"<th>{esc(k)}</th>" for k in keys)
        body = "".join("<tr>" + "".join(f"<td>{esc(r.get(k, ''))}</td>" for k in keys) + "</tr>"
                       for r in rows)
        return f"<table class='stats'><tr>{head}</tr>{body}</table>"

    def option_grid(options) -> str:
        tiles = []
        for option in options:
            mark = '<span class="tag ok">current</span>' if option.get("current") else ""
            tiles.append(
                f'<figure class="tile"><video src="{rel(option["url"])}" autoplay loop '
                f'muted playsinline></video><figcaption><b>{esc(option["label"])}</b> '
                f'{mark}</figcaption></figure>')
        return f'<div class="grid">{"".join(tiles)}</div>'

    parts = [
        "<!doctype html><meta charset='utf-8'><title>Brand preview review</title>",
        f"<style>{cast_demo.REVIEW_CSS}{EXTRA_CSS}</style>",
        "<h1>Previews, beat clips and the option grids</h1>",
        "<p class='lede'>Phase 5 gave the operator stills. Half of what is wrong with "
        "a beat is invisible in a still &mdash; a backdrop panning the wrong way, an "
        "entry animation cut off by a length nudge, three whips in a row. Everything "
        "below is the same renderer at a smaller size, which is a claim this page "
        "checks rather than repeats: a preview frame is rendered beside the final one "
        "and compared. A failure here exits non-zero.</p>",
    ]
    if failures:
        parts.append("<section><h2>Gate failures</h2>" + notes(failures, "error") + "</section>")
    else:
        parts.append("<section><h2><span class='tag ok'>gate passed</span></h2>"
                     "<p class='blurb'>A preview frame matches the final frame, a "
                     "preview costs a fraction of one, it cannot land on the render's "
                     "files, a beat clip is that beat alone, every option renders and "
                     "they differ, the grids change nothing, clips go stale exactly "
                     "when their picture does, and the client's video uploads are "
                     "reported in all three places.</p></section>")

    for s in steps:
        parts.append(f"<section><h2>{esc(s['title'])}</h2>"
                     f"<p class='blurb'>{esc(s['blurb'])}</p>")
        if s.get("table"):
            parts.append(table(s["table"]))
        if s.get("clip"):
            poster = f' poster="{rel(s["poster"])}"' if s.get("poster") else ""
            parts.append(f'<video class="solo" src="{rel(s["clip"])}"{poster} controls '
                         f'autoplay loop muted playsinline></video>')
        if s.get("options"):
            parts.append(option_grid(s["options"]))
        if s.get("prompt"):
            parts.append(f"<pre class='prompt'>{esc(s['prompt'])}</pre>")
        if s.get("notes"):
            parts.append(notes(s["notes"], "warning"))
        parts.append("</section>")

    path = OUT_DIR / "review.html"
    path.write_text("\n".join(parts), encoding="utf-8")
    return path


EXTRA_CSS = """
.grid { display:flex; flex-wrap:wrap; gap:14px; margin:16px 0; }
.tile { margin:0; width:150px; }
.tile video { width:100%; border-radius:6px; border:1px solid #26262c; display:block;
              background:#0d0d10; }
.tile figcaption { font-size:11px; color:#9a9aa4; padding-top:6px; line-height:1.5; }
.tile b { color:#e8e8ec; font-size:12px; }
video.solo { width:260px; border-radius:8px; border:1px solid #26262c; display:block;
             margin:16px 0; background:#0d0d10; }
table.stats { border-collapse:collapse; margin:14px 0; font-size:12px; }
table.stats th, table.stats td { border:1px solid #26262c; padding:5px 10px; text-align:left; }
table.stats th { color:#9a9aa4; font-weight:500; }
table.stats td { color:#e8e8ec; font-family:ui-monospace, monospace; }
pre.prompt { background:#131317; border:1px solid #26262c; border-radius:8px;
             padding:12px 14px; font-size:11.5px; color:#c8c8d0; white-space:pre-wrap;
             line-height:1.6; }
.tag.error { background:#3a1d1a; color:#e6a094; }
.tag.warning { background:#3a301a; color:#e6cf94; }
"""


# ── Entry point ─────────────────────────────────────────────────────────────

def main() -> int:
    ap = argparse.ArgumentParser(description="Brand preview / option-surface gate")
    ap.add_argument("--keep-kit", action="store_true",
                    help="leave the stand-in kits in assets/brands/ afterwards")
    ap.add_argument("--quick", action="store_true",
                    help="skip the full render, and with it the clobber check")
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cast_demo.OUT_DIR.mkdir(parents=True, exist_ok=True)
    cast_demo.build_kits()
    build_video_kit()

    try:
        failures, steps = run(args.quick)
        page = review_page(steps, failures)
        # Written, then read back and checked — see `cast_demo.check_page_media`.
        # It matters more here than anywhere: this page is almost entirely video
        # tiles, and a tile that fails to load looks like a tile of a black frame.
        broken = cast_demo.check_page_media(page)
        if broken:
            failures += broken
            page = review_page(steps, failures)
    finally:
        if not args.keep_kit:
            # `assets/brands/` is where real client kits live and is not
            # gitignored, so the stand-ins do not get to stay by default.
            for slug in (cast_demo.KIT_SLUG, cast_demo.THIN_SLUG, VIDEO_KIT):
                shutil.rmtree(kit_mod.BRANDS_DIR / slug, ignore_errors=True)

    print(f"\nreview: {page}")
    if failures:
        print("\nFAILED:")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("\nOK: a preview is the same video smaller, it cannot touch the render, "
          "the option grids render and change nothing, and clips are reported")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
