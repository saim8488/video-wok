"""Cast one brief at five lengths from one format — the Phase 4 gate.

Phase 2 proved the renderer against JSON a human wrote. This proves the layer
above it: a cast sheet — a format name and some copy, nothing else — becomes a
document the renderer already knows how to play. Everything between the two is
derived, so this script's job is to show the derivations and to fail loudly when
one of them stops working.

Six things are checked, and each exists because it is the thing that would
otherwise rot silently:

- **Elasticity, on both axes.** One brief and one format at five target lengths.
  20s and 32s keep every beat and only re-pace. 9s is shorter than seven beats
  can hold, so the format sheds from the back and says what copy went with the
  beat. 3s is shorter than its *required* beats can hold and has nothing left to
  shed. 60s is longer than it can stretch to. The last three are cast sheets
  whose deliverable is the note, not the video.
- **The zero-repair contract.** A cast document loads with no loader repairs at
  all. If casting emits something the loader has to correct, the caster is wrong.
  `check_clean()` is that assertion, and it is the tightest check here.
- **An under-supplied kit.** The same good brief against a client who sent two
  b-roll plates and nothing else. Not a malformed sheet — the ordinary case, and
  the only live one for the empty-pool notes and for backdrops having to repeat.
- **A hostile sheet.** Copy for a role the format does not have, a key no
  template reads, six blocks into a five-block role, copy satisfying no candidate
  template, an unreadable ratio, frame rate and length. Every note path has a
  live case; a short report here means a check stopped firing, exactly as in
  `brand_timeline_demo.py`.
- **The critique pass.** Three revisions against one document with a fault
  planted in it, one per branch of the accept rule: better is kept, the same is
  kept, worse is *discarded with the original kept*. The third is the whole
  argument for a patch-and-verdict design over an agent loop, so an accepted bad
  revision is a hard failure of this script.
- **The edit vocabulary in its second dimension.** `apply` refuses unknown edit
  *keys* by name and, since this check existed to notice it did not, unknown
  *slots* too — copy for a slot the beat's template cannot draw used to be
  reported as applied and then dropped silently by the loader.
  `check_slot_vocabulary()` covers the refusal, the mixed patch where only half
  is illegal, and the exemption that makes it usable: blanking a slot the
  template cannot draw stays allowed, because that is how a template switch
  clears the copy the previous one left behind.

    .venv\\python.exe backend\\scripts\\brand_cast_demo.py
    .venv\\python.exe backend\\scripts\\brand_cast_demo.py --ratio all
    .venv\\python.exe backend\\scripts\\brand_cast_demo.py --no-video

Console output is ASCII only — these scripts run directly, without
start_backend.bat, so stdout is cp1252.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import time
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image, ImageDraw          # noqa: E402

from brand import cast, compose, critique, draw, formats, lint  # noqa: E402
from brand import kit as kit_mod          # noqa: E402
from brand import timeline as timeline_mod  # noqa: E402

OUT_DIR = Path(__file__).resolve().parent.parent / "outputs" / "_brand_cast"
KIT_SLUG = "_demo_cast"


# ── Kits to cast against ────────────────────────────────────────────────────
# Seven b-roll plates, one more than the longest format's backdrop beats. That
# is what makes a clean cast genuinely silent: rotation is a real behaviour with
# a real failure mode (two beats over the same plate render near-identically),
# and a kit that runs out mid-video cannot tell the two apart from a bug.

PLATES = [
    ("broll", "kitchen", (1400, 1050), ((34, 40, 52), (86, 74, 60)), False),
    ("broll", "shelf",   (1400, 1050), ((58, 42, 38), (28, 46, 44)), False),
    ("broll", "pour",    (1200, 1600), ((22, 34, 30), (96, 64, 40)), False),
    ("broll", "beans",   (1600, 1200), ((44, 28, 24), (120, 70, 34)), False),
    ("broll", "counter", (1500, 1000), ((30, 30, 38), (72, 58, 46)), False),
    ("broll", "grinder", (1100, 1500), ((40, 26, 30), (88, 52, 52)), False),
    ("broll", "mugs",    (1600, 1100), ((26, 38, 40), (70, 80, 62)), False),
    ("product", "tin",   (900, 1200),  ((176, 62, 44), (60, 20, 16)), True),
    ("logo",    "mark",  (900, 480),   ((236, 236, 240), (150, 150, 158)), True),
]

# A second, deliberately under-supplied kit. Seven b-roll plates above is enough
# for every beat of the longest format to get its own, which is what makes the
# clean casts genuinely silent; this one has two and nothing else, which is the
# more common real situation — a client sends what they have. It is the only
# live case for the empty-pool notes and for backdrops repeating, and both are
# paths a production job hits far more often than a malformed sheet.
THIN_SLUG = "_demo_cast_thin"
THIN_PLATES = [
    ("broll", "counter_a", (1400, 1050), ((36, 34, 40), (80, 68, 58)), False),
    ("broll", "counter_b", (1400, 1050), ((30, 36, 42), (64, 72, 60)), False),
]


def _plate(size, hues, cutout: bool) -> Image.Image:
    """A gradient plate with faint diagonal bands, the same as the other demos.

    The bands are +25 on the base hue and no more, which is deliberate twice
    over. A flat gradient slides invisibly and would make the backdrop motion
    vocabulary untestable, so there has to be *something* to move against — but
    these sit behind a 70% scrim with display type on top, so anything with real
    contrast reads as debris in the frame rather than as texture.

    An earlier version of this function drew a row of ellipses and built their
    fill by taking the red and blue channels from one hue and the green from the
    other, which is not a colour related to anything on screen. It looked exactly
    like what it was.
    """
    top, bottom = hues
    w, h = size
    img = draw.linear_gradient(size, bottom + (255,), top + (255,)).convert("RGBA")
    d = ImageDraw.Draw(img)
    for i in range(6):
        x = round(w * (i + 0.5) / 6)
        d.line([(x, 0), (x - w // 8, h)], width=max(2, w // 90),
               fill=tuple(min(255, c + 25) for c in bottom) + (255,))
    if cutout:
        # An alpha cutout, which is what `ingest.describe_image` looks for when
        # it decides whether a product shot is a cutout or a photograph. A
        # rounded rectangle rather than the ellipse the other demos punch,
        # because this one is standing in for a tin.
        mask = Image.new("L", size, 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            [int(w * 0.18), int(h * 0.12), int(w * 0.82), int(h * 0.88)],
            radius=int(min(w, h) * 0.08), fill=255)
        img.putalpha(mask)
    return img


@dataclass(frozen=True)
class _Grid:
    """Just enough of a `Canvas` for `render.encode` to size its pipe.

    A real `Canvas` is one of four ratios at a fixed resolution, and a stand-in
    clip is deliberately neither — footage a client sends is whatever shape their
    camera was.
    """

    width: int
    height: int
    fps: int

    @property
    def size(self) -> tuple[int, int]:
        return (self.width, self.height)


def _clip(path: Path, size, hues, seconds: float, fps: int = 30) -> Path:
    """A stand-in b-roll clip: a `_plate` with a marker sweeping once across it.

    Written through `render.encode`, which is the encoder the renderer itself
    uses, so a fixture cannot pass by being encoded more politely than the real
    thing.

    **Every frame has to be distinguishable from every other one, in the part of
    the frame that survives being cropped.** That is a good deal stronger than
    "it moves", and two versions of this got it wrong in different ways.

    The first slid the plate's own diagonal bands sideways — and those bands
    repeat six times across the frame, so the clip came back around to looking
    like itself about four times over. A check that asks *which* source frame a
    rendered backdrop matches answers the wrong one, for a renderer behaving
    perfectly.

    The second travelled a marker from edge to edge, which is invisible for most
    of its journey: a 16:9 clip fitted `cover` into a 9:16 frame shows the middle
    **third** of its width and nothing else. Five sampled moments came back
    pixel-identical because the marker was off-crop in four of them.

    So: the marks stay inside the middle of both axes, where every ratio's crop
    keeps them, and the whole frame also dims slightly and monotonically across
    the clip. The dimming is what makes "which frame is this" answerable even
    where nothing structural is visible; the marks are what make it answerable
    for a reason other than brightness.

    It is deliberately far more legible than real footage: a fixture is compared
    frame against frame by a script, not watched, and b-roll with this much
    contrast in it would read as debris under a scrim.
    """
    from brand import render

    plate = _plate(size, hues, False)
    w, h = size
    mark = max(8, min(w, h) // 9)
    grid = _Grid(w, h, fps)

    def frames():
        total = max(1, round(seconds * fps))
        for i in range(total):
            progress = i / max(1, total - 1)
            frame = Image.eval(plate, lambda v, p=progress: int(v * (1.0 - 0.28 * p)))
            frame.putalpha(255)
            d = ImageDraw.Draw(frame)
            # Two marks, crossing rather than mirroring. One bar travelling and
            # another travelling back at the same rate makes the frame at p a
            # mirror of the frame at 1-p, which is the same failure as the
            # repeating bands, arrived at by symmetry.
            bright = (round(w * (0.34 + 0.32 * progress)), round(h * (0.10 + 0.80 * progress)))
            dark = (round(w * (0.62 - 0.24 * progress)), round(h * (0.70 - 0.44 * progress)))
            d.ellipse([bright[0] - mark, bright[1] - mark, bright[0] + mark, bright[1] + mark],
                      fill=(250, 250, 250, 255))
            d.rectangle([dark[0] - mark, dark[1] - mark // 2,
                         dark[0] + mark, dark[1] + mark // 2], fill=(12, 12, 16, 255))
            yield frame

    path.parent.mkdir(parents=True, exist_ok=True)
    render.encode(frames(), grid, path, crf=20, preset="veryfast")
    return path


def _tone(name: str, seconds: float, hz: float = 210.0) -> Path:
    """A stand-in narration track of an exact length.

    Only its duration matters. `cast` paces to whatever the narration measures
    when the sheet does not state a length, which is what makes the linter's
    audio-drift check pass by construction rather than by the model guessing a
    number that happens to agree with the copy it just wrote.
    """
    import math
    import wave

    path = OUT_DIR / name
    rate = 22050
    frames = int(rate * seconds)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(
            int(9000 * math.sin(2 * math.pi * hz * i / rate)).to_bytes(2, "little", signed=True)
            for i in range(frames)))
    return path


def _build_one(slug: str, plates: list, name: str) -> Path:
    root = kit_mod.BRANDS_DIR / slug
    for role, asset, size, hues, cutout in plates:
        folder = root / role
        folder.mkdir(parents=True, exist_ok=True)
        _plate(size, hues, cutout).save(folder / f"{asset}.png")
    (root / "brand.json").write_text(json.dumps({
        "name": name,
        "tone": ["dry", "confident", "unfussy"],
        "do_not": ["no exclamation marks", "never say 'game changer'"],
        "rights_confirmed": True,
    }, indent=2), encoding="utf-8")
    return root


def build_kits() -> tuple[Path, Path]:
    return (_build_one(KIT_SLUG, PLATES, "Northbound Coffee"),
            _build_one(THIN_SLUG, THIN_PLATES, "Northbound Coffee (thin kit)"))


# ── The brief ───────────────────────────────────────────────────────────────
# One brief, cast at several lengths. Copy is awkward on purpose — a stat that
# counts up, a bullet list, a line long enough to wrap — because copy that fits
# comfortably proves nothing about a layout or about template selection.

BRIEF = {
    "brand": KIT_SLUG,
    "format": "problem-proof-offer",
    "copy": {
        "hook": {"kicker": "nobody tells you this",
                 "line": "you have been storing your coffee wrong"},
        "problem": {"left_label": "THE BAG", "left": "opens, breathes, stales",
                    "right_label": "A TIN", "right": "opens, seals, keeps"},
        # Three proof blocks that deliberately fill three different sets of
        # slots, so template selection has something to select between: a stat,
        # a list, and a testimonial.
        "proof": [
            {"value": "72%", "label": "of the aroma is gone", "note": "within one week"},
            {"title": "what actually kills it", "items": ["light", "oxygen", "heat", "damp"]},
            {"quote": "I stopped buying beans weekly and nobody noticed",
             "author": "Ade, roaster"},
        ],
        "offer": {"label": "The Northbound Tin", "sub": "airtight, opaque, twenty four dollars"},
        "signoff": {"name": "NORTHBOUND", "tagline": "coffee that stays coffee",
                    "cta": "link in bio"},
    },
}

# Every note path in `cast.py` and `formats.py` with a live case, the way
# `brand_timeline_demo.BROKEN` carries one for every repair path. A short report
# on this one is the failure.
HOSTILE = {
    "brand": KIT_SLUG,
    "format": "three-reasons",
    "ratio": "21:9",                 # not a ratio -> note, falls back
    "fps": "thirty",                 # not a frame rate -> note
    "seconds": "as long as it takes",  # not a length -> note, paces naturally
    "copy": {
        "hook": {"line": "three reasons", "headline": "this key is on no template"},
        # Six reasons into a role that takes five: one block of copy somebody
        # wrote that will not appear anywhere, which must be said out loud.
        "reason": [
            {"value": "1", "label": "it seals"},
            {"value": "2", "label": "it blocks light"},
            {"value": "3", "label": "it stacks"},
            {"value": "4", "label": "it is refillable"},
            {"value": "5", "label": "it looks better"},
            {"value": "6", "label": "this one is dropped"},
        ],
        # Fills none of ranked_list's or bullet_build's required slots.
        "recap": {"title": "in short"},
        "signoff": {"tagline": "no name, so the sting renders blank"},
        "outro": {"line": "this role does not exist in this format"},
    },
}


# ── Checks ──────────────────────────────────────────────────────────────────

def check_clean(casting: cast.Casting, tl) -> list[str]:
    """The zero-repair contract: casting must not emit anything needing repair.

    The same shape of assertion as `brand_timeline_demo.check_roundtrip()`, and
    for the same reason — the count is what is checkable, because a structural
    comparison of two documents passes while the repairs pile up.
    """
    problems = [f"loader repaired a cast document: {r}" for r in tl.repairs]

    ids = [b.id for b in tl.beats]
    if ids != casting.beat_ids:
        problems.append(f"beat ids drifted between casting and loading: "
                        f"{casting.beat_ids} -> {ids}")
    if abs(tl.duration - casting.seconds) > 0.05:
        problems.append(f"cast to {casting.seconds:.2f}s but the timeline is "
                        f"{tl.duration:.2f}s")
    return problems


def report(label: str, casting: cast.Casting, tl, issues: list[lint.Issue]) -> dict:
    errors = [i for i in issues if i.severity == "error"]
    warns = [i for i in issues if i.severity == "warning"]
    print(f"\n  {label}: {casting.format.slug}, {len(tl.beats)} beats, "
          f"{tl.duration:.2f}s at {tl.canvas.name}")
    for beat in tl.beats:
        bg = beat.bg.asset or "-"
        print(f"    {beat.start:6.2f}-{beat.end:5.2f}s  {beat.id:10s} {beat.template:16s} "
              f"bg={bg:16s} {beat.transition.id if not beat.transition.is_cut else ''}")
    print(f"    notes: {len(casting.notes)}   lint: {len(errors)} error(s), "
          f"{len(warns)} warning(s)")
    for note in casting.notes:
        print(f"      [cast] {note}")
    for issue in issues:
        print(f"      [{issue.severity[:4]}] {issue.element}: {issue.message}")
    return {"notes": [str(n) for n in casting.notes],
            "issues": issues}


def run_cast(name: str, sheet: dict, blurb: str, *, ratio: str,
             video: bool, expect_clean: bool, suffix: str = "") -> dict:
    """Cast one sheet, lint it, contact-sheet it, and check the contract."""
    sheet = dict(sheet, ratio=sheet.get("ratio", ratio))
    name = f"{name}_{suffix.replace(':', 'x')}" if suffix else name
    failures: list[str] = []
    try:
        tl, casting = cast.build(sheet, base_dir=OUT_DIR)
    except (cast.CastError, timeline_mod.TimelineError) as exc:
        print(f"\n  {name}: REJECTED - {exc}")
        return {"title": name, "blurb": blurb, "notes": [], "sheet": _json(sheet),
                "doc": "", "issues": [lint.Issue("cast", "rejected", str(exc), "error")],
                "sheet_png": None, "clip": None, "failures": []}

    issues = lint.check_timeline(tl)
    report(name, casting, tl, issues)

    # The zero-repair contract holds for EVERY sheet, including the hostile one.
    # That is the point of it: bad input becomes a cast *note*, never a loader
    # repair, because a repair means the caster emitted something malformed and
    # a note means the caster handled something malformed. Only the additional
    # demand — a completely silent cast — is reserved for the clean cases.
    contract = check_clean(casting, tl)
    failures += contract
    if expect_clean:
        failures += [f"expected a silent cast, got: {i}" for i in issues]
        failures += [f"expected no cast notes, got: {n}" for n in casting.notes]
    elif not casting.notes:
        failures.append("the hostile sheet produced no notes at all — "
                        "a check has stopped firing")
    for problem in contract:
        print(f"      [FAIL] {problem}")

    # `name` already carries the ratio when the run sweeps several, so the stem
    # only adds it for a single-ratio run. The document a sheet came from has to
    # be findable next to it by name.
    ratio_tag = tl.canvas.name.replace(":", "x")
    stem = name if name.endswith(ratio_tag) else f"{name}_{ratio_tag}"
    sheet_png = OUT_DIR / f"{stem}_sheet.png"
    critique.contact_sheet(tl).save(sheet_png)
    (OUT_DIR / f"{name}.json").write_text(_json(casting.doc), encoding="utf-8")

    clip = None
    if video:
        started = time.time()
        result = compose.render_timeline(tl, OUT_DIR / stem, preset="veryfast")
        elapsed = max(time.time() - started, 0.01)
        print(f"    render: {elapsed:.1f}s for {result['frames']} frames "
              f"({tl.duration / elapsed:.2f}x realtime)")
        clip = {"file": f"{stem}/{Path(result['final_path']).name}",
                **{k: result[k] for k in ("duration", "frames", "size_mb")}}

    return {"title": name, "blurb": blurb, "notes": [str(n) for n in casting.notes],
            "sheet": _json(sheet), "doc": _json(casting.doc), "issues": issues,
            "sheet_png": sheet_png.name, "clip": clip, "failures": failures}


# ── The critique round ──────────────────────────────────────────────────────

def plant_fault(doc: dict) -> dict:
    """Give the critique pass something real to fix.

    A clean cast is the wrong document to critique against: every verdict would
    be a tie, and a tie only exercises the "did no measurable harm" branch. So
    the offer beat loses the copy in its one required slot and the hook is
    locked. The planted document renders at the right size for the right length
    with a blank card in the middle of it — the failure the whole lane exists to
    refuse — and it is the linter, not the eye, that has to notice.
    """
    out = json.loads(json.dumps(doc))
    for beat in out["beats"]:
        if beat["id"] == "offer":
            beat["slots"].pop("label", None)
        if beat["id"] == "hook":
            beat["locked"] = True
    return out


def check_slot_vocabulary(doc: dict) -> list[str]:
    """Copy for a slot the template cannot draw is refused, by name.

    `apply` refuses unknown *edit keys* by name and used not to refuse unknown
    *slots* at all: `{"beat": "problem", "copy": {"label": …}}` against a
    `comparison` beat came back `applied: ["beat problem: copy label"]`,
    `refused: []`, and a byte-identical document, because `_resolve_slots` drops
    the slot on the next load. That is the exact failure the by-name refusals
    exist to prevent — a revision the model believes it made — reached through
    the slot dimension instead of the key dimension, and no gate could see it.

    Three cases, and the third is the one that makes this hard to get right:
    blanking a slot the template cannot draw has to stay allowed, because that
    is how both the loupe and a model switching template clear copy carried over
    from the previous one. Refuse it and every template switch in the UI starts
    reporting refusals for something it does on purpose.
    """
    bad: list[str] = []
    # `apply` answers in the duration form it works in, so the untouched
    # document to compare against is that same form — not the absolute-time one
    # it was handed. Reconstructing start/end from durations to compare the
    # other way round is a second implementation of `_as_durations` that can
    # disagree with the first, and did.
    before = json.dumps(critique._as_durations(doc), sort_keys=True)

    # `problem` draws with `comparison` — left_label/left/right_label/right.
    revised, applied, refused = critique.apply(
        doc, {"edits": [{"beat": "problem", "copy": {"label": "not a slot here"}}]})
    if applied:
        bad.append(f"copy for a slot the template cannot draw was reported as applied: "
                   f"{applied}")
    if not any("label" in r for r in refused):
        bad.append(f"copy for a slot the template cannot draw was not refused by name: "
                   f"{refused}")
    if json.dumps(revised, sort_keys=True) != before:
        bad.append("a refused copy edit changed the document anyway")

    # The same edit alongside a legal one: the legal half still lands.
    _, applied, refused = critique.apply(
        doc, {"edits": [{"beat": "problem",
                         "copy": {"left": "opens, breathes, stales", "label": "nope"}}]})
    if not any("left" in a for a in applied):
        bad.append(f"a legal slot in the same patch as an illegal one did not apply: "
                   f"{applied}")
    if not any("label" in r for r in refused):
        bad.append(f"the illegal half of a mixed patch was not refused: {refused}")

    # The loupe's template switch: fill the new template's slots and blank the
    # ones it does not read. Nothing here may be refused.
    _, applied, refused = critique.apply(
        doc, {"edits": [{"beat": "proof_3", "template": "bullet_build",
                         "copy": {"title": "what kills it", "items": ["light", "air"],
                                  "quote": "", "author": ""}}]})
    if refused:
        bad.append(f"switching template and blank-clearing the slots it drops was "
                   f"refused: {refused} — this is what the loupe does on every "
                   f"template change")
    if not any("items" in a for a in applied):
        bad.append(f"a slot only the NEW template reads did not apply, so copy is "
                   f"being checked against the template the beat had rather than the "
                   f"one it will have: {applied}")
    return bad


def run_critique(doc: dict) -> tuple[list[dict], list[str]]:
    """Three revisions against one faulty document, one per branch of the rule.

    The rule has exactly three outcomes and each is load-bearing, so each gets a
    live case: a revision that measures better is kept, one that measures the
    same is kept because the linter cannot score a clumsy line, and one that
    measures worse is thrown away. The third is the argument for this design over
    an agent loop and an accepted bad revision is a hard failure of this script.
    """
    good = {
        "notes": "the offer beat is blank and the hook reads long",
        "edits": [
            # Fixes the planted fault, which is what earns the acceptance.
            {"beat": "offer", "copy": {"label": "The Northbound Tin"}},
            # Refused: the operator locked the hook before asking for a revision.
            {"beat": "hook", "copy": {"line": "you are storing coffee wrong"}},
            {"beat": "nope", "copy": {"line": "no such beat"}},
            {"beat": "offer", "loudness": "louder"},
        ],
    }
    tie = {
        "notes": "tighten the proof copy",
        "edits": [
            {"beat": "proof_1", "copy": {"label": "of the aroma, gone"}},
            {"beat": "proof_2", "transition_out": "fade"},
        ],
    }
    bad = {
        "notes": "make it punchier",
        "edits": [
            # Empties a required slot: the beat still renders, at the right size,
            # for the right length, with nothing on it.
            {"beat": "proof_1", "copy": {"value": None}},
            # Makes proof_3 a copy of proof_2. Nothing measured from a layout can
            # see this; both beats are individually perfect.
            {"beat": "proof_3", "template": "bullet_build",
             "copy": {"title": "what actually kills it",
                      "items": ["light", "oxygen", "heat", "damp"],
                      "quote": None, "author": None}},
        ],
    }

    rounds, failures = [], []
    for label, revision, must_accept in (("good revision", good, True),
                                         ("tie revision", tie, True),
                                         ("bad revision", bad, False)):
        verdict = critique.review(doc, revision, base_dir=OUT_DIR)
        print(f"\n  {label}: {verdict.summary()}")
        for line in verdict.applied:
            print(f"      [applied] {line}")
        for line in verdict.refused:
            print(f"      [refused] {line}")

        if verdict.accepted is not must_accept:
            failures.append(
                f"{label} was {'accepted' if verdict.accepted else 'discarded'} "
                f"and should have been the other way round")
        if not verdict.accepted and verdict.doc is not doc:
            failures.append(f"{label} was discarded but the original was not kept")

        sheet_png = OUT_DIR / f"critique_{label.split()[0]}.png"
        critique.contact_sheet(verdict.timeline).save(sheet_png)
        rounds.append({
            "title": label,
            "verdict": verdict,
            "revision": _json(revision),
            "sheet_png": sheet_png.name,
        })
    return rounds, failures


# ── Review page ─────────────────────────────────────────────────────────────

def rel(url: str) -> str:
    """A served `/outputs/<job>/…` URL as a path relative to a review page.

    Shared with the other demos, alongside `REVIEW_CSS`, because it is the same
    question every review page has to answer: how does a page in
    `outputs/_brand_<name>/` address an artifact in a sibling job folder.

    The answer is that the URL **loses** its leading `/outputs` rather than
    gaining a `..`. Concatenating `".."` onto the served URL — which reads
    plausibly and is what `brand_ui_demo` did — resolves to
    `outputs/outputs/<job>/…`, so the page rendered a grid of broken images while
    still reporting its pass or fail correctly. The gate cannot see this: nothing
    in a review page is asserted, which is exactly why the page is the half a
    person looks at.

    This script's own artifacts are written into its output directory and
    referenced by bare filename, so it never needed this — which is why the bug
    lived in one of the three and not all of them.
    """
    return "../" + url.removeprefix("/outputs/")


def check_page_media(page: Path) -> list[str]:
    """Every picture a written review page points at is actually on disk.

    Shared by all three demos, and it exists because the alternative is what
    happened: `brand_ui_demo` addressed its thumbnails one directory too deep
    for long enough that somebody had to notice by eye. The gate could not — a
    review page is the half a person reads, so nothing in it is asserted, and a
    page of broken images reports its pass exactly as loudly as a good one.

    Checked after the page is written rather than as it is built, so it covers
    however the markup was assembled and cannot drift from it.
    """
    html = page.read_text(encoding="utf-8")
    refs = (re.findall(r'(?:src|poster)="([^"]+)"', html)
            + re.findall(r"(?:src|poster)='([^']+)'", html))
    bad = []
    for ref in dict.fromkeys(refs):          # de-duped, order kept
        if ref.startswith(("http:", "https:", "data:", "//")):
            continue
        if not (page.parent / ref).exists():
            bad.append(f"the review page points at {ref!r}, which is not on disk — "
                       f"the page renders blank and the gate cannot see it")
    return bad


REVIEW_CSS = """
body { background:#0d0d0f; color:#e8e8ec; font:15px/1.55 -apple-system,Segoe UI,sans-serif;
       margin:0; padding:40px 48px 90px; }
h1 { font-size:26px; margin:0 0 6px; } h2 { font-size:19px; margin:38px 0 4px; }
p.lede, p.blurb { color:#9a9aa4; max-width:74ch; margin:0 0 18px; }
section { border-top:1px solid #26262c; padding-top:22px; margin-top:30px; }
img.sheet { max-width:100%; border-radius:8px; display:block; margin:14px 0; }
.cols { display:flex; gap:22px; flex-wrap:wrap; }
.col { flex:1 1 320px; min-width:300px; }
pre { background:#161619; border:1px solid #26262c; border-radius:8px; padding:12px 14px;
      overflow:auto; max-height:340px; font:12px/1.5 ui-monospace,Consolas,monospace;
      color:#c3c3cb; }
ul.notes { list-style:none; padding:0; margin:10px 0; }
ul.notes li { padding:5px 10px; border-left:3px solid #3d5a80; background:#141418;
              margin-bottom:4px; border-radius:0 4px 4px 0; font-size:13px; }
li.error { border-left-color:#b8412f; } li.warning { border-left-color:#b8892f; }
li.pass { border-left-color:#3f8f52; }
.tag { display:inline-block; padding:2px 8px; border-radius:99px; font-size:11px;
       text-transform:uppercase; letter-spacing:.06em; background:#26262c; color:#b9b9c3; }
.tag.ok { background:#1d3325; color:#8fd6a2; } .tag.bad { background:#3a1d1a; color:#e6a094; }
video { width:280px; border-radius:8px; background:#000; }
h3 { font-size:15px; margin:16px 0 6px; color:#c9c9d2; }
"""


def _json(obj) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False)


def _esc(text: str) -> str:
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def _notes_html(items, cls: str = "") -> str:
    if not items:
        return '<ul class="notes"><li class="pass">nothing reported</li></ul>'
    rows = "".join(f'<li class="{cls}">{_esc(i)}</li>' for i in items)
    return f'<ul class="notes">{rows}</ul>'


def _issues_html(issues: list[lint.Issue]) -> str:
    if not issues:
        return '<ul class="notes"><li class="pass">lint clean</li></ul>'
    rows = "".join(f'<li class="{i.severity}">{_esc(i.element)}: {_esc(i.message)}</li>'
                   for i in issues)
    return f'<ul class="notes">{rows}</ul>'


def review_page(cases: list[dict], rounds: list[dict], catalog: list[dict],
                failures: list[str]) -> Path:
    parts = [
        "<!doctype html><meta charset='utf-8'><title>Brand cast review</title>",
        f"<style>{REVIEW_CSS}</style>",
        "<h1>Casting a brief into a video</h1>",
        "<p class='lede'>A cast sheet names a format and writes copy. Everything "
        "else on this page &mdash; beat count, durations, template ids, backdrop "
        "moves, transitions and which asset lands on which beat &mdash; was "
        "derived. Notes are what casting could not honour; the linter then "
        "reports what is wrong with the frames.</p>",
    ]

    if failures:
        parts.append("<section><h2>Gate failures</h2>"
                     + _notes_html(failures, "error") + "</section>")
    else:
        parts.append("<section><h2><span class='tag ok'>gate passed</span></h2>"
                     "<p class='blurb'>Every clean cast loaded without a repair, "
                     "the hostile sheet reported, and the bad revision was "
                     "discarded with the original kept.</p></section>")

    parts.append("<section><h2>Format catalog</h2><p class='blurb'>What a model "
                 "sees when it picks a format: names, counts and copy keys. No "
                 "template ids, no durations.</p>"
                 f"<pre>{_esc(_json(catalog))}</pre></section>")

    for case in cases:
        parts.append(f"<section><h2>{_esc(case['title'])}</h2>"
                     f"<p class='blurb'>{_esc(case['blurb'])}</p>")
        if case["sheet_png"]:
            parts.append(f"<img class='sheet' src='{case['sheet_png']}'>")
        if case["clip"]:
            parts.append(f"<video controls src='{case['clip']['file']}'></video>")
        parts.append("<div class='cols'>")
        parts.append("<div class='col'><h3>Cast notes</h3>"
                     + _notes_html(case["notes"], "warning")
                     + "<h3>Lint</h3>" + _issues_html(case["issues"]) + "</div>")
        parts.append(f"<div class='col'><h3>Sheet in</h3><pre>{_esc(case['sheet'])}</pre></div>")
        parts.append(f"<div class='col'><h3>Document out</h3><pre>{_esc(case['doc'])}</pre></div>")
        parts.append("</div></section>")

    parts.append("<section><h2>Critique pass</h2><p class='blurb'>Three revisions "
                 "against one document with a fault planted in it, one per branch "
                 "of the accept rule. Each is applied to a copy and both documents "
                 "are linted; the verdict is a rule in Python, after the fact "
                 "&mdash; which is the one thing an agent loop cannot do, because "
                 "there the model's action is already the state change.</p>")
    for round_ in rounds:
        v = round_["verdict"]
        tag = "ok" if v.accepted else "bad"
        parts.append(f"<h3>{_esc(round_['title'])} "
                     f"<span class='tag {tag}'>{'accepted' if v.accepted else 'discarded'}"
                     f"</span></h3><p class='blurb'>{_esc(v.summary())}</p>"
                     f"<img class='sheet' src='{round_['sheet_png']}'>"
                     "<div class='cols'>"
                     f"<div class='col'><h3>Applied</h3>{_notes_html(v.applied)}"
                     f"<h3>Refused</h3>{_notes_html(v.refused, 'warning')}</div>"
                     f"<div class='col'><h3>Before</h3>{_issues_html(v.issues_before)}</div>"
                     f"<div class='col'><h3>After</h3>{_issues_html(v.issues_after)}</div>"
                     f"</div><pre>{_esc(round_['revision'])}</pre>")
    parts.append("</section>")

    path = OUT_DIR / "review.html"
    path.write_text("\n".join(parts), encoding="utf-8")
    return path


# ── Entry point ─────────────────────────────────────────────────────────────

def main() -> int:
    ap = argparse.ArgumentParser(description="Brand cast demo")
    ap.add_argument("--ratio", default="9:16", help="a ratio name, or 'all'")
    # Video by default, matching `brand_timeline_demo.py`. A review page whose
    # every panel is a still cannot show a transition, a backdrop move or an
    # entry animation, which is most of what a beat actually is.
    ap.add_argument("--no-video", dest="video", action="store_false",
                    help="contact sheets only, skip encoding")
    ap.add_argument("--keep-kit", action="store_true",
                    help="leave the stand-in kit in assets/brands/ afterwards")
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    root, thin = build_kits()
    print(f"kits: {root.name}, {thin.name}")
    print(f"formats: {', '.join(formats.names()) or 'none'}")

    ratios = ["9:16", "4:5", "1:1", "16:9"] if args.ratio == "all" else [args.ratio]
    failures: list[str] = []
    cases: list[dict] = []

    # Elasticity: one brief, one format, four target lengths, and both axes are
    # exercised. 20s and 32s keep every beat and only re-pace. 9s is below what
    # seven beats can hold, so the format *sheds* — a different structure out of
    # the same brief, which is the whole claim of the layer. 60s is beyond what
    # it can stretch to and must say so rather than hold frames.
    for seconds, blurb, clean in (
        (9.0, "Nine seconds. Too short for the seven beats this brief asked for, "
              "so the format sheds from the back — the sign-off is the first thing "
              "a cutdown loses — and the note names the copy that went with it.", False),
        (3.0, "Three. Below what the format's *required* beats can hold, so after "
              "shedding everything optional there is nothing left to drop. It says "
              "so and paces to the floor rather than cutting the offer to hit a "
              "number.", False),
        (20.0, "Twenty. Every beat the brief asked for, comfortably paced.", True),
        (32.0, "Thirty-two. Identical structure to the twenty, more room per beat.", True),
        (60.0, "Sixty, which this format cannot reach. The pacing note is the "
               "deliverable here, not the video.", False),
    ):
        for ratio in ratios:
            label = f"cast_{int(seconds)}s"
            cases.append(run_cast(
                label, dict(BRIEF, seconds=seconds), blurb,
                ratio=ratio, video=args.video, expect_clean=clean,
                suffix=ratio if len(ratios) > 1 else ""))

    # No `seconds` at all: the narration sets the target. This is the only case
    # that exercises the path, and it is the one that matters most in production
    # — every real job arrives with a narration track and no number — so it has
    # to lint silently, which means the audio-drift check has to find nothing.
    narrated = dict(BRIEF, audio={"narration": _tone("narration.wav", 17.5).name,
                                  "duck": True})
    narrated.pop("seconds", None)
    cases.append(run_cast(
        "cast_narrated", narrated,
        "No target length in the sheet. The narration is 17.5s, so the video is "
        "17.5s, and the linter's audio-drift check has nothing to report because "
        "the two were never independent numbers in the first place.",
        ratio=ratios[0], video=args.video, expect_clean=True))

    # The same brief against a kit with two b-roll plates and nothing else. Not
    # a malformed sheet — a perfectly good brief meeting a client who sent what
    # they had, which is the ordinary case and the only live one for the
    # empty-pool and repeating-backdrop notes.
    cases.append(run_cast(
        "thin_kit", dict(BRIEF, brand=THIN_SLUG, seconds=20.0),
        "A well-formed brief against an under-supplied kit: two b-roll plates, no "
        "product shot, no logo. Nothing here is wrong with the request. The "
        "backdrops repeat with a different move rather than framing identically, "
        "the beats that wanted a product or a logo render without one, and each "
        "of those is said out loud instead of being discovered in the render.",
        ratio=ratios[0], video=args.video, expect_clean=False))

    cases.append(run_cast(
        "hostile", HOSTILE,
        "Every note path with a live case: an unknown ratio, an unreadable frame "
        "rate and length, copy for a role that does not exist, a key no template "
        "reads, six blocks into a five-block role, and copy that satisfies no "
        "candidate template. A short report here means a check stopped firing.",
        ratio=ratios[0], video=args.video, expect_clean=False))

    for case in cases:
        failures += case["failures"]

    # The critique pass runs against the 20s cast, which is the one with room in
    # every beat — a critique of a document already at the pacing floor would be
    # arguing with the format rather than with the copy — with a fault planted in
    # it so the verdicts have something to be about.
    stem = "cast_20s" + (f"_{ratios[0].replace(':', 'x')}" if len(ratios) > 1 else "")
    base_doc = plant_fault(json.loads((OUT_DIR / f"{stem}.json").read_text(encoding="utf-8")))
    (OUT_DIR / "critique_base.json").write_text(_json(base_doc), encoding="utf-8")
    failures += check_slot_vocabulary(base_doc)
    rounds, critique_failures = run_critique(base_doc)
    failures += critique_failures

    page = review_page(cases, rounds, formats.catalog(), failures)
    # Written, then read back and checked. A broken picture path is invisible to
    # every other check here, so it gets re-rendered with the complaint on it.
    broken = check_page_media(page)
    if broken:
        failures += broken
        page = review_page(cases, rounds, formats.catalog(), failures)
    print(f"\nreview: {page}")

    # `assets/brands/` is where real client kits live and is not gitignored the
    # way `outputs/` is, so a stand-in kit left behind is a folder of synthetic
    # PNGs waiting to be committed. Same cleanup as `brand_ingest_demo.py`.
    if not args.keep_kit:
        for slug in (KIT_SLUG, THIN_SLUG):
            shutil.rmtree(kit_mod.BRANDS_DIR / slug, ignore_errors=True)
        print("removed the stand-in kits (--keep-kit to leave them)")

    if failures:
        print(f"\nFAILED: {len(failures)} gate failure(s)")
        for line in failures:
            print(f"  - {line}")
        return 1
    print("\nOK: casts loaded clean, hostile sheet reported, bad revision discarded")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
