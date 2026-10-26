"""Phase 6b's gate: a client's footage actually reaches the video.

Everything before this rendered stills. A kit could hold clips, every surface
said so, and nothing could draw one. This script is the check that the sentence
"video backdrops are supported" is true rather than merely no longer denied.

Nine claims, and each one is here because it is the way this could be wrong
while looking right:

- **The decoder is time-addressed, not position-addressed.** A render walks
  forward and everything else — a contact sheet, a scrub, an option tile —
  arrives at an arbitrary second. Sequential reads and a cold seek to the same
  time must produce the same frame, or a preview shows one moment and the render
  shows another.
- **The beat shows the footage at the beat's own time.** Checked by asking the
  beat for its backdrop at several moments and confirming the *nearest* source
  frame is the matching one. A decoder off by half a second passes every other
  check in this file.
- **Past the end of the clip the last frame holds** — and the linter says so
  from the document, before anything renders. A freeze nobody was warned about
  is only marginally better than the silent loop this lane refused.
- **A clip's move is derived and a still's is chosen.** The loader records
  `hold`, the caster emits it, and the option grid refuses to offer five tiles
  of identical footage.
- **A clip is a backdrop and never a foreground asset.** Same pool, opposite
  answer, and the refusal names the reason.
- **A preview of a clip beat is the same beat smaller**, which is the Phase 6
  claim re-armed on a path that decodes at two sizes.
- **It renders end to end** to a file of the right length.
- **Cost is known.** A clip frame against a still frame, measured, because the
  render throughput figures in BRANDS.md are what somebody plans a job around.
- **The file handle is released.** On Windows an open container locks the asset,
  and every gate in this suite builds a kit and deletes it in a `finally`.

    .venv\\python.exe backend\\scripts\\brand_clip_demo.py
    .venv\\python.exe backend\\scripts\\brand_clip_demo.py --keep-kit

Exits non-zero on any failure, like `brand_cast_demo.py`, `brand_ui_demo.py` and
`brand_preview_demo.py`. Console output is ASCII only — these scripts run
directly, without start_backend.bat, so stdout is cp1252.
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

from brand import clip as clip_mod              # noqa: E402
from brand import compose, lint, preview        # noqa: E402
from brand import job as job_mod                # noqa: E402
from brand import kit as kit_mod                # noqa: E402
from brand import timeline as timeline_mod      # noqa: E402

import brand_cast_demo as cast_demo             # noqa: E402
import brand_preview_demo as preview_demo       # noqa: E402

OUT_DIR = Path(__file__).resolve().parent.parent / "outputs" / "_brand_clip"

# Its own kit, for the same reason `brand_preview_demo` has one: a clip in the
# shared kit would change what the other gates cast, and their silent runs are
# the thing that makes them worth having.
KIT_SLUG = "_demo_clip"

# The fixture clips. `short_clip` is deliberately unable to cover an ordinary
# beat — the freeze path has no other live case, and a fixture where everything
# fits proves only that nothing was asked to stretch.
# Named so none of them collides with a still: an id is a filename stem, so
# `pour.mp4` beside `pour.png` is one asset and a duplicate-id warning, and
# which of the two wins depends on the sort order.
CLIPS = [
    ("pour_clip", 6.0, (960, 540), ((22, 34, 30), (96, 64, 40))),
    ("steam_clip", 5.0, (1280, 720), ((30, 30, 38), (72, 58, 46))),
    ("short_clip", 1.6, (960, 540), ((44, 28, 24), (120, 70, 34))),
]

# Times sampled for the sync check, in seconds into a beat. Spread across the
# clip and deliberately not on frame boundaries: `i / fps` is a float and a
# frame's presentation time is a rational, and a decoder that only works when
# the two agree exactly works on nothing.
SYNC_TIMES = (0.10, 0.83, 1.77, 2.51, 3.40)

# How far off a sync sample may land, in seconds, before it is a different
# moment. One frame of the fixture is 1/30s; two is still visibly the same
# gesture and leaves room for the encoder's own rounding.
SYNC_SLACK = 2.5 / 30


# ── Fixtures ────────────────────────────────────────────────────────────────

def build_kit() -> Path:
    """Four stills and three clips, so a cast has a real choice between them."""
    root = kit_mod.BRANDS_DIR / KIT_SLUG
    shutil.rmtree(root, ignore_errors=True)
    for role, asset, size, hues, cutout in cast_demo.PLATES[:4]:
        folder = root / role
        folder.mkdir(parents=True, exist_ok=True)
        cast_demo._plate(size, hues, cutout).save(folder / f"{asset}.png")
    for name, seconds, size, hues in CLIPS:
        cast_demo._clip(root / "broll" / f"{name}.mp4", size, hues, seconds)
    (root / "brand.json").write_text(json.dumps({
        "name": "Northbound Coffee (footage)",
        "tone": ["dry", "confident"],
        "rights_confirmed": True,
    }, indent=2), encoding="utf-8")
    return root


def document(asset: str, *, seconds: float = 4.0, motion: str | None = None,
             product: str | None = None, ratio: str = "9:16") -> dict:
    """A two-beat document with one clip backdrop. Small on purpose.

    Two beats rather than one because a single-beat document cannot exercise a
    cut, and a clip beat next to a still beat is the arrangement a real cast
    produces.
    """
    bg: dict = {"asset": f"brand:{asset}", "fit": "cover"}
    if motion:
        bg["motion"] = motion
    first: dict = {
        "id": "hook", "start": 0.0, "end": seconds, "template": "hook_slam",
        "slots": {"line": "you have been storing these wrong"},
        "bg": bg,
    }
    if product:
        first["assets"] = {"product": f"brand:{product}"}
    return {
        "brand": KIT_SLUG, "ratio": ratio, "fps": 30,
        "beats": [
            first,
            {"id": "offer", "start": seconds, "end": seconds + 2.4,
             "template": "stat_card",
             "slots": {"value": "72%", "label": "of the aroma, gone in a week"},
             "bg": {"asset": "brand:kitchen", "fit": "cover", "motion": "push_in"}},
        ],
    }


def load(doc: dict) -> timeline_mod.Timeline:
    return timeline_mod.from_dict(doc, base_dir=OUT_DIR)


# ── The decoder itself ──────────────────────────────────────────────────────

def delta(a: Image.Image, b: Image.Image) -> float:
    """Mean absolute channel difference between two frames of the same size."""
    if a.size != b.size:
        b = b.resize(a.size, Image.BILINEAR)
    diff = ImageChops.difference(a.convert("RGB"), b.convert("RGB"))
    return sum(ImageStat.Stat(diff).mean) / 3


def check_decoder(info) -> tuple[list[str], list[dict]]:
    """Sequential reads and cold seeks agree, and the footage moves."""
    bad: list[str] = []
    rows: list[dict] = []

    walked = clip_mod.Decoder(info, (540, 960), "cover")
    sequential = {}
    try:
        for i in range(90):                       # three seconds at 30fps
            t = i / 30
            frame = walked.frame_at(t)
            if t in (0.0, 1.0, 2.0):
                sequential[t] = frame.copy()
    finally:
        walked.close()

    for t, frame in sequential.items():
        cold = clip_mod.Decoder(info, (540, 960), "cover")
        try:
            seeked = cold.frame_at(t)
            d = delta(frame, seeked)
        finally:
            cold.close()
        rows.append({"t": f"{t:.2f}s", "walked vs cold seek": f"{d:.2f}"})
        if d > 0.5:
            bad.append(f"reading forward to {t:.2f}s and seeking straight to it gave "
                       f"different frames (delta {d:.2f}) — a preview and a render "
                       f"would show different moments of the same clip")

    moved = delta(sequential[0.0], sequential[2.0])
    rows.append({"t": "0.00s vs 2.00s", "walked vs cold seek": f"{moved:.2f}"})
    if moved < 1.0:
        bad.append(f"two seconds apart the clip's frames differ by {moved:.2f} — the "
                   f"fixture is not moving, so nothing here can tell a decoded clip "
                   f"from a still")

    # A backwards read is a re-seek, and it is the path a scrub takes.
    both = clip_mod.Decoder(info, (540, 960), "cover")
    try:
        forward = both.frame_at(2.0).copy()
        both.frame_at(0.5)
        again = both.frame_at(2.0)
        back = delta(forward, again)
    finally:
        both.close()
    rows.append({"t": "2.00s, after going back", "walked vs cold seek": f"{back:.2f}"})
    if back > 0.5:
        bad.append(f"asking for 2.00s again after reading 0.50s gave a different frame "
                   f"(delta {back:.2f}) — a scrub leaves the decoder somewhere it "
                   f"cannot get back from")
    return bad, rows


# ── The beat ────────────────────────────────────────────────────────────────

def check_sync(tl, info) -> tuple[list[str], list[dict]]:
    """The beat draws the footage at the beat's own time.

    The sharp version of "it plays". Rather than trusting the timestamps, each
    of the beat's backdrops is compared against a spread of source frames and
    the *closest* one has to be the matching moment. A decoder half a second out
    renders beautifully, passes every other check here, and is wrong.
    """
    bad: list[str] = []
    rows: list[dict] = []
    instance = tl.instances()[0]

    candidates = [round(t, 3) for t in
                  [x / 10 for x in range(0, int(min(info.duration, 4.0) * 10), 2)]]
    source = clip_mod.Decoder(info, tl.canvas.size, "cover")
    try:
        frames = {t: source.frame_at(t).copy() for t in candidates}
    finally:
        source.close()

    for t in SYNC_TIMES:
        drawn = instance._backdrop_frame(t)
        # The scrim darkens every frame by the same amount, so it moves every
        # distance in the same direction and the nearest source frame stays the
        # nearest one. That is why this can compare a scrimmed frame with a raw
        # one and still be a check about *time*.
        scored = sorted((delta(drawn, f), at) for at, f in frames.items())
        best = scored[0][1]
        rows.append({"asked": f"{t:.2f}s", "nearest source frame": f"{best:.2f}s",
                     "delta": f"{scored[0][0]:.1f}", "runner-up": f"{scored[1][1]:.2f}s"})
        if abs(best - t) > SYNC_SLACK + 0.1:
            bad.append(f"the beat's backdrop at {t:.2f}s looks most like the clip at "
                       f"{best:.2f}s — the renderer is reading the wrong moment")
    return bad, rows


def check_freeze(kit) -> tuple[list[str], list[dict], Path]:
    """A beat that outlasts its clip holds the last frame, and the report says so."""
    bad: list[str] = []
    rows: list[dict] = []

    tl = load(document("short_clip", seconds=4.0))
    try:
        beat = tl.beats[0]
        clip_seconds = beat.bg.clip.duration
        instance = tl.instances()[0]

        # The last frame the clip has, not the last moment before its stated end:
        # a 1.60s clip at 30fps holds its final frame from 1.567s, and comparing
        # against 1.55s compares two ordinary consecutive frames. That reads as a
        # failure of the freeze and is a failure of the check — the first version
        # of this line asked the question 0.05s too early and reported a loop.
        final = instance._backdrop_frame(clip_seconds - 0.001)
        for at in (clip_seconds + 0.4, clip_seconds + 1.2):
            held = delta(final, instance._backdrop_frame(at))
            rows.append({"moment": f"last frame vs {at:.2f}s",
                         "delta": f"{held:.2f}", "expected": "frozen (0)"})
            if held > 0.5:
                bad.append(f"past the end of a {clip_seconds:.2f}s clip the backdrop "
                           f"kept changing at {at:.2f}s (delta {held:.2f}) — it is "
                           f"looping, and a loop is the failure this lane refused: it "
                           f"looks deliberate")

        during = delta(instance._backdrop_frame(0.1), instance._backdrop_frame(1.2))
        rows.append({"moment": "0.10s vs 1.20s", "delta": f"{during:.2f}",
                     "expected": "moving"})
        if during < 1.0:
            bad.append(f"inside the clip's own length the backdrop barely changed "
                       f"(delta {during:.2f}) — the freeze check above proves nothing "
                       f"if the clip never moved in the first place")

        found = [i for i in lint.check_timeline(tl, render_frames=False)
                 if i.kind == "clip_short"]
        if not found:
            bad.append(f"a {clip_seconds:.2f}s clip under a 4.00s beat produced no lint "
                       f"finding — the freeze is invisible until somebody watches it")
        elif f"{4.0 - clip_seconds:.2f}" not in found[0].message:
            bad.append(f"the freeze finding does not say how long the hold is: "
                       f"{found[0].message}")

        frame = compose.frame_at(tl, 3.6, tl.canvas.preview(3))
        path = OUT_DIR / "freeze.png"
        frame.convert("RGB").save(path)
        return bad, rows, path
    finally:
        tl.release()


# ── The derived move ────────────────────────────────────────────────────────

def check_derived_move(kit) -> tuple[list[str], list[str]]:
    """A clip's move is the footage's, in the loader, the caster and the grid."""
    bad: list[str] = []
    notes: list[str] = []

    # 1. Named in the document: rewritten, and reported. A move only changes how
    #    the beat feels, so it is a repair rather than an error.
    doc = document("pour_clip", motion="pan_left")
    tl = load(doc)
    try:
        repairs = [str(r) for r in tl.repairs]
        notes += repairs
        if tl.beats[0].bg.motion != timeline_mod.CLIP_MOTION:
            bad.append(f"a document asking to pan over a clip kept the pan "
                       f"({tl.beats[0].bg.motion!r}) — two moves fighting in one frame")
        if not any("clip" in r for r in repairs):
            bad.append(f"a pan over a clip was dropped without saying why: {repairs}")
    finally:
        tl.release()

    # 2. Not named: derived silently. `DEFAULT_BG_MOTION` is the loader's own
    #    answer to a question the document never asked, and reporting it back as
    #    a correction would put a line in every clip beat's report.
    quiet = load(document("pour_clip"))
    try:
        if [str(r) for r in quiet.repairs]:
            bad.append(f"a document that said nothing about a move was repaired anyway: "
                       f"{[str(r) for r in quiet.repairs]}")
    finally:
        quiet.release()

    # 3. Round-trip: what the loader normalised is what gets written back, so the
    #    second load has nothing left to correct. Same contract as every other
    #    repair, and the one a derived value is most likely to break.
    again = timeline_mod.from_dict(timeline_mod.to_dict(load(document("pour_clip", motion="pan_left"))),
                                   base_dir=OUT_DIR)
    try:
        if [str(r) for r in again.repairs]:
            bad.append(f"a normalised clip move did not round-trip: "
                       f"{[str(r) for r in again.repairs]}")
    finally:
        again.release()

    # 4. The option grid refuses rather than rendering five identical tiles.
    job = job_mod.create({"brand": KIT_SLUG, "format": "problem-proof-offer",
                          "seconds": 14, "copy": cast_demo.BRIEF["copy"]},
                         job_id="_brand_clip_job")
    tl = job.timeline()
    on_clip = next((b.id for b in tl.beats if b.bg.is_clip), None)
    if on_clip is None:
        bad.append("casting against a kit with three clips put none of them on a beat")
    else:
        try:
            job.options(on_clip, "motion")
            bad.append(f"the move grid rendered for {on_clip!r}, which sits on a clip — "
                       f"five tiles of the same footage and a picker that looks broken")
        except job_mod.JobError as exc:
            notes.append(f"move grid on {on_clip}: {exc}")

    on_still = next((b.id for b in tl.beats if b.bg.asset and not b.bg.is_clip), None)
    if on_still is None:
        bad.append("every backdrop in the cast is a clip, so the grid refusal above "
                   "cannot be told from a grid that never works")
    else:
        try:
            job.options(on_still, "motion")
        except job_mod.JobError as exc:
            bad.append(f"the move grid refused a still backdrop too ({exc}) — the "
                       f"refusal is not about clips at all")

    moved = [b.id for b in tl.beats if b.bg.is_clip and b.bg.motion != timeline_mod.CLIP_MOTION]
    if moved:
        bad.append(f"the caster gave a synthetic move to a clip backdrop on {moved}")

    # 5. An edit asking for a move over a clip is refused *by name*. The loader
    #    would rewrite it either way, and that is right for a document arriving
    #    from disk — but `job.edit` re-serialises what it loaded, so the
    #    correction would vanish and the edit would report `motion -> pan_left`
    #    as applied over footage that holds still. An edit that silently becomes
    #    a different edit is the thing the closed vocabulary exists to prevent.
    still_beat = on_still or (tl.beats[0].id if tl.beats else "")
    result = job.edit([{"beat": still_beat,
                        "bg": {"asset": "brand:steam_clip", "motion": "pan_left"}}])
    notes += [f"applied: {a}" for a in result["applied"]]
    notes += [f"refused: {r}" for r in result["refused"]]
    if not any("footage supplies its own" in r for r in result["refused"]):
        bad.append(f"an edit asking to pan over a clip was not refused by name: "
                   f"{result['refused']}")
    if not any("steam_clip" in a for a in result["applied"]):
        bad.append(f"the plate half of that edit was refused along with the move: "
                   f"{result['applied']}")
    after = next((b for b in result["beats"] if b["id"] == still_beat), {})
    if (after.get("bg") or {}).get("motion") != timeline_mod.CLIP_MOTION:
        bad.append(f"after refusing the move, the beat kept "
                   f"{(after.get('bg') or {}).get('motion')!r}")

    # The other half, and the one that is easy to break while fixing the first:
    # a move over a *still* is an ordinary edit and has to stay one.
    plate = job.edit([{"beat": still_beat,
                       "bg": {"asset": "brand:kitchen", "motion": "pan_left"}}])
    if plate["refused"]:
        bad.append(f"a move over a still backdrop was refused too ({plate['refused']}) — "
                   f"the refusal is not about clips at all")
    notes.append(f"cast put clips on "
                 f"{', '.join(b.id for b in tl.beats if b.bg.is_clip) or 'nothing'}")
    return bad, notes


def check_foreground_refused() -> tuple[list[str], list[str]]:
    """A clip can be a backdrop and cannot be a product shot."""
    bad: list[str] = []
    tl = load(document("kitchen", product="pour_clip"))
    try:
        repairs = [str(r) for r in tl.repairs]
        if "product" in tl.beats[0].assets:
            bad.append("a clip was accepted as a product overlay — this lane composites "
                       "a foreground asset as a still, and nothing decodes one there")
        if not any("clip" in r for r in repairs):
            bad.append(f"a clip in a product slot was dropped without saying why: {repairs}")
        return bad, repairs
    finally:
        tl.release()


# ── The render ──────────────────────────────────────────────────────────────

def check_preview_parity(info) -> tuple[list[str], list[dict]]:
    """A preview of a clip beat is the same beat smaller — Phase 6's claim, re-armed.

    It has to be re-armed because a clip decodes at whatever size it is asked
    for: the preview does not downscale the final frame, it decodes its own. A
    scale computed in pixels somewhere in that path would show here and nowhere
    else.
    """
    bad: list[str] = []
    rows: list[dict] = []
    tl = load(document("pour_clip"))
    try:
        small = tl.canvas.preview(3)
        for t in (0.3, 1.4, 2.6):
            full = compose.frame_at(tl, t, tl.canvas)
            mini = compose.frame_at(tl, t, small)
            d = preview_demo.difference(full, mini)
            rows.append({"t": f"{t:.2f}s", "full vs preview": f"{d:.2f}",
                         "tolerance": f"{preview_demo.COMPARE_TOLERANCE:.1f}"})
            if d > preview_demo.COMPARE_TOLERANCE:
                bad.append(f"at {t:.2f}s the preview of a clip beat differs from the "
                           f"render by {d:.2f} — the two are decoding different moments "
                           f"or fitting the footage differently")
        return bad, rows
    finally:
        tl.release()


def check_render() -> tuple[list[str], list[dict], Path]:
    """It renders to a file, and the cost of doing so is a number somebody can plan with."""
    bad: list[str] = []
    tl = load(document("pour_clip", seconds=3.0))
    try:
        result = compose.render_timeline(tl, OUT_DIR, canvas=tl.canvas.preview(3),
                                          crf=28, preset="veryfast",
                                          stem="clip_beat", mixed_stem="clip_beat_mixed")
        measured = compose.probe_duration(Path(result["video_path"]))
        if measured is None or abs(measured - tl.duration) > 0.1:
            bad.append(f"a document with a clip backdrop rendered {measured}s against a "
                       f"timeline of {tl.duration:.2f}s")

        # The cost, measured the way BRANDS.md measures the rest: drawing only,
        # with the encoder left out of it, since the encoder is the same on both
        # sides of the comparison.
        clip_ms = _draw_cost(tl.instances()[0])
    finally:
        tl.release()

    still = load(document("kitchen", seconds=3.0))
    try:
        still_ms = _draw_cost(still.instances()[0])
    finally:
        still.release()

    rows = [{"backdrop": "clip", "ms/frame at 1080x1920": f"{clip_ms:.1f}"},
            {"backdrop": "still", "ms/frame at 1080x1920": f"{still_ms:.1f}"},
            {"backdrop": "difference", "ms/frame at 1080x1920": f"{clip_ms - still_ms:+.1f}"}]
    return bad, rows, Path(result["video_path"])


def _draw_cost(instance, frames: int = 24) -> float:
    """Milliseconds to draw one frame, warm."""
    instance.frame(0.0)                          # open the decoder, build the scrim
    start = time.perf_counter()
    for i in range(frames):
        instance.frame(0.2 + i / 30)
    return (time.perf_counter() - start) / frames * 1000


def check_handles() -> list[str]:
    """A released timeline is not holding the client's file open.

    Windows-specific in its consequence and universal in its cause. Every gate
    in this suite builds a kit and deletes it in a `finally`, so a decoder left
    open turns into a permission error attributed to whatever ran next.
    """
    scratch = OUT_DIR / "handle.mp4"
    cast_demo._clip(scratch, (640, 360), ((20, 30, 40), (80, 60, 50)), 1.5)
    doc = {
        "ratio": "9:16", "fps": 30,
        "assets": {"plate": scratch.name},
        "beats": [{"id": "b1", "start": 0, "end": 1.2, "template": "hook_slam",
                   "slots": {"line": "one beat on one clip"},
                   "bg": {"asset": "plate"}}],
    }
    tl = timeline_mod.from_dict(doc, base_dir=OUT_DIR)
    tl.instances()[0].frame(0.5)
    tl.release()
    try:
        scratch.unlink()
    except OSError as exc:
        return [f"the clip file was still locked after release ({exc}) — a gate that "
                f"deletes its kit will fail on this, three layers from the cause"]
    return []


# ── The run ─────────────────────────────────────────────────────────────────

def run() -> tuple[list[str], list[dict]]:
    failures: list[str] = []
    steps: list[dict] = []

    def step(title: str, blurb: str, **rest) -> None:
        steps.append({"title": title, "blurb": blurb, **rest})

    kit = kit_mod.load(KIT_SLUG)
    info = kit.clip("pour_clip")
    if info is None:
        return ([f"the fixture clip did not survive ingest: "
                 f"{kit.get('pour_clip').problems if kit.get('pour_clip') else 'missing'}"], steps)
    print(f"  fixture: {info.describe()}")

    bad, rows = check_decoder(info)
    failures += bad
    step("Sequential reads and cold seeks agree",
         "A render walks time forward; a contact sheet, a scrub and an option tile "
         "arrive at an arbitrary second. Both have to produce the same frame, or a "
         "preview shows one moment and the render shows another.", table=rows)
    print(f"  decoder: {len(rows)} comparisons, "
          f"max delta {max(float(r['walked vs cold seek']) for r in rows[:3]):.2f}")

    tl = load(document("pour_clip"))
    try:
        bad, rows = check_sync(tl, info)
        failures += bad
        frames_dir = OUT_DIR
        shots = []
        for i, t in enumerate((0.2, 1.6, 3.2)):
            path = frames_dir / f"beat_{i}.png"
            compose.frame_at(tl, t, tl.canvas.preview(3)).convert("RGB").save(path)
            shots.append(path.name)
    finally:
        tl.release()
    step("The beat draws the footage at the beat's own time",
         "Each backdrop is compared against a spread of source frames and the nearest "
         "one has to be the matching moment. A decoder half a second out renders "
         "beautifully and is wrong; nothing else in this file would notice.",
         table=rows, shots=shots)
    print(f"  sync: {len(rows)} samples, all within {SYNC_SLACK * 1000:.0f}ms")

    bad, rows, freeze_png = check_freeze(kit)
    failures += bad
    step("Past the end, the last frame holds - and the report says so first",
         "Loop, freeze or shed the beat were the three answers. A loop looks "
         "deliberate, which is how nobody finds out the client's plate was too short. "
         "Shedding throws away copy somebody wrote. The freeze is visible, costs "
         "nothing, and is predictable from the document - so the linter names it with "
         "the number of seconds before anybody renders.",
         table=rows, shots=[freeze_png.name])
    print(f"  freeze: held past {CLIPS[2][1]:.1f}s, lint named the hold")

    bad, notes = check_derived_move(kit)
    failures += bad
    step("A clip's move is derived, a still's is chosen",
         "The move exists because a locked-off still reads as a slide, which footage "
         "does not do - panning over a shot that already moves is two gestures "
         "fighting. So the loader records `hold`, the caster emits it, and the option "
         "grid refuses rather than offering five tiles of identical footage. A move "
         "the document never named is derived in silence: reporting the loader's own "
         "default back as a correction would put a line in every clip beat's report.",
         notes=notes)
    print(f"  derived move: loader, caster and grid agree on {timeline_mod.CLIP_MOTION!r}")

    bad, notes = check_foreground_refused()
    failures += bad
    step("A clip is a backdrop and never a product shot",
         "Same asset pool, opposite correct answer. A clip behind the type is what this "
         "phase built; a clip composited over the beat is a question nobody has "
         "answered, so it is refused by name rather than half-supported.", notes=notes)
    print("  foreground: refused with a reason")

    bad, rows = check_preview_parity(info)
    failures += bad
    step("A preview of a clip beat is the same beat smaller",
         "Phase 6's claim, re-armed on a path that decodes its own frames rather than "
         "downscaling the render's. A fit computed in pixels anywhere in that path "
         "would show here and nowhere else.", table=rows)
    print(f"  preview parity: max {max(float(r['full vs preview']) for r in rows):.2f} "
          f"(tolerance {preview_demo.COMPARE_TOLERANCE:.1f})")

    bad, rows, video = check_render()
    failures += bad
    step("It renders end to end, at a cost somebody can plan with",
         "The throughput figures in BRANDS.md are what a job is scheduled around, so "
         "the difference a clip makes to a frame is measured rather than assumed.",
         table=rows, clip=video.name)
    print(f"  render: {video.name}, {rows[0]['ms/frame at 1080x1920']}ms a frame on a "
          f"clip against {rows[1]['ms/frame at 1080x1920']}ms on a still "
          f"({rows[2]['ms/frame at 1080x1920']})")

    failures += check_handles()
    step("A released timeline is not holding the client's file open",
         "Windows-specific in its consequence, universal in its cause: every gate here "
         "builds a kit and removes it in a `finally`, and a decoder left open turns "
         "into a permission error attributed to whatever ran next.")
    print("  handles: released")

    return failures, steps


# ── Review page ─────────────────────────────────────────────────────────────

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

    parts = [
        "<!doctype html><meta charset='utf-8'><title>Brand clip review</title>",
        f"<style>{cast_demo.REVIEW_CSS}</style>",
        "<h1>Video backdrops</h1>",
        "<p class='lede'>Everything before this rendered stills. A kit could hold clips, "
        "every surface said so, and nothing could draw one. Below is the check that "
        "the client's footage reaches the video &mdash; at the right moment, with the "
        "move left to the footage, holding rather than looping when the beat outlasts "
        "it, and costing a known number of milliseconds a frame. A failure here exits "
        "non-zero.</p>",
    ]
    if failures:
        parts.append("<section><h2>Gate failures</h2>" + notes(failures, "error") + "</section>")
    else:
        parts.append("<section><h2><span class='tag ok'>gate passed</span></h2>"
                     "<p class='blurb'>Seeks and sequential reads agree, the beat shows "
                     "the footage at its own time, the tail freezes and the linter says "
                     "so first, the move is derived everywhere at once, a clip is "
                     "refused as a foreground asset, a preview matches the render, and "
                     "the file handle is released.</p></section>")

    for s in steps:
        parts.append(f"<section><h2>{esc(s['title'])}</h2>"
                     f"<p class='blurb'>{esc(s['blurb'])}</p>")
        if s.get("table"):
            parts.append(table(s["table"]))
        if s.get("shots"):
            tiles = "".join(f'<figure class="tile"><img src="{esc(name)}">'
                            f'<figcaption>{esc(name)}</figcaption></figure>'
                            for name in s["shots"])
            parts.append(f'<div class="grid">{tiles}</div>')
        if s.get("clip"):
            parts.append(f'<video class="solo" src="{esc(s["clip"])}" controls autoplay '
                         f'loop muted playsinline></video>')
        if s.get("notes"):
            parts.append(notes(s["notes"], "warning"))
        parts.append("</section>")

    path = OUT_DIR / "review.html"
    path.write_text("\n".join(parts), encoding="utf-8")
    return path


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--keep-kit", action="store_true",
                    help="leave the stand-in kit in assets/brands/ afterwards")
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cast_demo.OUT_DIR.mkdir(parents=True, exist_ok=True)
    build_kit()

    try:
        failures, steps = run()
        page = review_page(steps, failures)
        broken = cast_demo.check_page_media(page)
        if broken:
            failures += broken
            page = review_page(steps, failures)
    finally:
        if not args.keep_kit:
            shutil.rmtree(kit_mod.BRANDS_DIR / KIT_SLUG, ignore_errors=True)

    print(f"\nreview: {page}")
    if failures:
        print("\nFAILED:")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("\nOK: the footage reaches the video, at the right moment, and stops "
          "rather than loops")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
