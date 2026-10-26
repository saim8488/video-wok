"""Phase 8 gate: a reel in, a draft format out — and only the shape travels.

    .venv\\python.exe backend\\scripts\\brand_reference_demo.py

Exits non-zero on any failure. Like `brand_mark_demo`, it measures against
**ground truth** rather than against the pipeline's own answer: the fixture reel
is drawn here, frame by frame, so every cut, dissolve and dip it contains is
known to the frame before `extract.measure` is asked to find it. A check that
compared the measure with itself would pass a detector that found nothing.

What the fixture is built to catch, one trap per shot:

    A   0.0- 2.0  a big disc sweeping across a still plate   in-shot motion, not a cut
    B-E 2.0- 3.6  four 0.4s shots                             a montage: 4 shots, 1 beat
    F   3.6- 7.0  a bar whipping across, fast                 heavy motion, not a cut
        7.0       a 10-frame cross dissolve                   measured as `fade`
    G   7.0- 9.5  a punch-in zoom, 0.8s                       a move longer than a transition
        9.5       fade to black, hold, fade up                measured as `dip_to_black`
    H   9.5-16.5  one 7s shot: type pops in, then a pan starts   split; a pop and an onset, not cuts
    I  16.5-18.3  an end card

A drawn fixture is easier than real content, so the measure is also run on
**this lane's own render** — nine beats of real templates, one of each of the
eight transitions, at 30fps and at the preview profile's 15fps — and the video
has to read back as the format that made it.

Then the half that needs no pixels: the label filter is the one door both the
model and the operator come through, so a hostile reply is sent down both paths
and has to come back identical, with every refusal named; the vision call is
exercised end to end against a stubbed model, so its prompt and its payload are
checked without a key; the four endpoints are called through the router; and
the derived format is held to the same contract as a saved video — zero loader
notes, a clean cast against a real kit, each role's share of the runtime
reproduced, and **nothing of the reference in the file**, checked as text.

Every constant in `extract.py` that decides what counts as a boundary has a
trap here that fails without it; BRANDS.md § Phase 8 lists which.

Run it after touching `extract.py`, `author.read_reference`, `formats.from_timeline`
or `templates.CATALOG` (a new template needs a line in `author.SHAPE_LOOKS`).
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from brand import author, cast, extract, formats, lint, preview, render   # noqa: E402
from brand import transitions as transitions_mod                   # noqa: E402
from brand import kit as kit_mod                                   # noqa: E402
from brand import templates as templates_mod                       # noqa: E402
from brand import timeline as timeline_mod                         # noqa: E402

import brand_cast_demo as cast_demo                                # noqa: E402
import brand_format_demo as format_demo                            # noqa: E402

OUT_DIR = Path(__file__).resolve().parent.parent / "outputs" / "_brand_reference"
KIT_SLUG = "_demo_reference"
SLUG_PREFIX = "zz-reference"

FPS = 30
SIZE = (540, 960)

# Every boundary the fixture contains, as (seconds, kind). The measure must find
# each within TOLERANCE and must find nothing else.
TRUTH = [(2.0, "cut"), (2.4, "cut"), (2.8, "cut"), (3.2, "cut"), (3.6, "cut"),
         (7.0, "fade"), (9.5, "dip_to_black"), (16.5, "cut")]
DURATION = 18.3
# A cut is exact to the frame. A dissolve's or a dip's "moment" is the middle of
# a window, so two frames either way is the honest precision of the claim.
TOLERANCE = {"cut": 0.5 / FPS + 1e-3, "fade": 2.0 / FPS + 1e-3,
             "dip_to_black": 2.0 / FPS + 1e-3}

# What grouping and splitting must make of those shots.
EXPECTED_BEATS = [(0.0, 2.0), (2.0, 3.6), (3.6, 7.0), (7.0, 9.5), (9.5, 13.0),
                  (13.0, 16.5), (16.5, 18.3)]

# A string that stands in for the words on the reference's screen. It is planted
# in every free-text field of a hostile reply, and it must not appear anywhere
# in a derived format. Not an English phrase, so it cannot match by accident.
PLANTED = "Qzxv Brewline tastes 9x fresher"

# What a careful reader would say about the fixture. Used for the clean
# derivation — the labels a good model or an operator would arrive at.
GOOD_LABELS = {"captions": "bottom", "beats": [
    {"beat": 1, "role": "hook",    "shape": "hook_slam",       "bg": "broll",   "fg": "none"},
    {"beat": 2, "role": "proof",   "shape": "stat_card",       "bg": "broll",   "fg": "none"},
    {"beat": 3, "role": "proof",   "shape": "bullet_build",    "bg": "product", "fg": "none"},
    {"beat": 4, "role": "proof",   "shape": "quote_card",      "bg": "broll",   "fg": "none"},
    {"beat": 5, "role": "offer",   "shape": "product_callout", "bg": "broll",   "fg": "product"},
    {"beat": 6, "role": "offer",   "shape": "price_slash",     "bg": "none",    "fg": "none"},
    {"beat": 7, "role": "signoff", "shape": "logo_sting",      "bg": "none",    "fg": "logo"},
]}


# ── The fixture reel ────────────────────────────────────────────────────────

# (top hue, bottom hue, where the "text block" sits as a fraction of height)
_SHOTS = {
    "A": ((38, 44, 70), (120, 84, 60), 0.30),
    "B": ((150, 40, 40), (60, 16, 20), 0.55),
    "C": ((30, 120, 70), (12, 48, 30), 0.25),
    "D": ((200, 170, 60), (90, 60, 20), 0.70),
    "E": ((70, 60, 160), (24, 20, 70), 0.40),
    "F": ((40, 90, 110), (16, 40, 52), 0.60),
    "G": ((150, 100, 150), (60, 36, 70), 0.35),
    "H": ((90, 110, 60), (36, 48, 24), 0.50),
    "I": ((230, 226, 220), (170, 164, 158), 0.45),
}
# (shot, start, end) — the cut list the TRUTH above is written from.
_CUT_LIST = [("A", 0.0, 2.0), ("B", 2.0, 2.4), ("C", 2.4, 2.8), ("D", 2.8, 3.2),
             ("E", 3.2, 3.6), ("F", 3.6, 7.0), ("G", 7.0, 9.5), ("H", 9.5, 16.5),
             ("I", 16.5, DURATION)]
_DISSOLVE = (7.0, 10)            # centre, frames
_DIP = (9.5, 7, 4)               # centre, ramp frames each side, frames held black

_base_cache: dict[str, Image.Image] = {}


def _base(name: str) -> Image.Image:
    if name not in _base_cache:
        top, bottom, text_y = _SHOTS[name]
        img = Image.new("RGB", SIZE)
        w, h = SIZE
        arr = np.linspace(0.0, 1.0, h)[:, None, None]
        grad = (np.array(top)[None, None, :] * (1 - arr) + np.array(bottom)[None, None, :] * arr)
        img = Image.fromarray(np.repeat(grad, w, axis=1).astype(np.uint8))
        d = ImageDraw.Draw(img)
        # A "text block": what an on-screen caption looks like to a cut detector.
        y = round(h * text_y)
        d.rectangle([round(w * 0.12), y, round(w * 0.88), y + round(h * 0.09)],
                    fill=tuple(min(255, c + 90) for c in top))
        d.rectangle([round(w * 0.2), y + round(h * 0.11), round(w * 0.8), y + round(h * 0.15)],
                    fill=tuple(min(255, c + 60) for c in top))
        _base_cache[name] = img
    return _base_cache[name]


def _shot_frame(name: str, local: float, length: float) -> Image.Image:
    """One frame of one shot, with the motion that shot exists to test."""
    img = _base(name).copy()
    d = ImageDraw.Draw(img)
    w, h = SIZE
    p = local / max(length, 1e-6)
    if name == "A":
        # In-shot motion a lazy detector calls a cut: a disc a fifth of the
        # frame wide, crossing the whole width in two seconds.
        r = w // 10
        cx, cy = round(w * (0.1 + 0.8 * p)), round(h * 0.72)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(245, 240, 230))
    elif name == "G":
        # A punch-in: the whole frame zooms 1.0 -> 1.5 in 0.8s, the in-shot move
        # reels use most. Every pixel changes and the two ends differ a lot, so
        # coverage and size both say "new shot"; what says otherwise is that it
        # takes longer than any transition does (`MOVE_MAX_SECONDS`).
        # Over a checker, because real footage has detail and a zoom over a
        # smooth gradient changes nothing a measure can see.
        arr = np.asarray(img).copy()
        yy, xx = np.mgrid[0:h, 0:w]
        arr[((xx // 45) + (yy // 45)) % 2 == 0] //= 2
        img = Image.fromarray(arr)
        if local >= 0.6:
            z = 1.0 + 0.5 * min(1.0, (local - 0.6) / 0.8)
            box = (w * (1 - 1 / z) / 2, h * (1 - 1 / z) / 2, w * (1 + 1 / z) / 2, h * (1 + 1 / z) / 2)
            img = img.crop(tuple(round(c) for c in box)).resize(SIZE)
    elif name == "F":
        # Heavier: a full-height bar whipping across in 0.6s, three times.
        phase = (local % 1.1) / 0.6
        if phase <= 1.0 and local < 3.0:        # three sweeps, none during the mix
            x = round(-w * 0.25 + w * 1.5 * phase)
            d.rectangle([x, 0, x + w // 4, h], fill=(235, 235, 240))
    elif name == "H":
        # Three things happen inside this shot, and none of them is a boundary.
        #
        # A camera pan that starts *abruptly* at 4.0s: over vertical stripes, so
        # the whole frame changes on the first moving frame by as much as on
        # every frame after it. A spike against the still side and level with
        # the moving side — `CUT_PEAK` is what says an onset is not a cut.
        arr = np.asarray(img).copy()
        for x in range(0, w, 40):
            arr[:, x:x + 12] = np.minimum(255, arr[:, x:x + 12].astype(int) + 45)
        shift = 0 if local < 4.0 else round(min(local - 4.0, 1.0) * FPS * 10)
        img = Image.fromarray(np.roll(arr, shift, axis=1))
        # A slow push throughout, so the long shot is never a still: its split
        # is about length.
        s = 1.0 + 0.08 * p
        crop = (w * (1 - 1 / s) / 2, h * (1 - 1 / s) / 2, w * (1 + 1 / s) / 2, h * (1 + 1 / s) / 2)
        img = img.crop(tuple(round(c) for c in crop)).resize(SIZE)
        # And a card of type that appears in ONE frame at 1.5s and stays: a
        # clean one-frame spike over a quarter of the picture. `CUT_COVERAGE` is
        # what says a pop is not a cut.
        if local >= 1.5:
            ImageDraw.Draw(img).rectangle([round(w * 0.1), round(h * 0.08),
                                           round(w * 0.9), round(h * 0.38)],
                                          fill=(236, 238, 226))
    return img


def _plain(t: float) -> Image.Image:
    for name, start, end in _CUT_LIST:
        if start - 1e-9 <= t < end - 1e-9:
            return _shot_frame(name, t - start, end - start)
    name, start, end = _CUT_LIST[-1]
    return _shot_frame(name, t - start, end - start)


def fixture_frames():
    total = round(DURATION * FPS)
    centre, frames = _DISSOLVE
    d0 = centre - frames / 2 / FPS
    dip_centre, ramp, hold = _DIP
    black_from = dip_centre - hold / 2 / FPS
    black_to = dip_centre + hold / 2 / FPS
    for i in range(total):
        t = i / FPS
        if d0 - 1e-9 <= t < d0 + frames / FPS - 1e-9:
            # Both shots keep moving through the mix, as they would in an edit.
            p = (t - d0 + 0.5 / FPS) / (frames / FPS)
            a = _shot_frame("F", t - 3.6, 3.4)
            b = _shot_frame("G", max(0.0, t - 7.0), 2.5)
            yield Image.blend(a, b, p)
        elif black_from - ramp / FPS - 1e-9 <= t < black_from - 1e-9:
            p = (t - (black_from - ramp / FPS) + 1.0 / FPS) / (ramp / FPS)
            yield Image.blend(_shot_frame("G", t - 7.0, 2.5), Image.new("RGB", SIZE), min(1.0, p))
        elif black_from - 1e-9 <= t < black_to - 1e-9:
            yield Image.new("RGB", SIZE)
        elif black_to - 1e-9 <= t < black_to + ramp / FPS - 1e-9:
            p = (t - black_to + 1.0 / FPS) / (ramp / FPS)
            yield Image.blend(Image.new("RGB", SIZE), _shot_frame("H", t - 9.5, 7.0), min(1.0, p))
        else:
            yield _plain(t)


def build_fixture(path: Path) -> Path:
    render.encode(fixture_frames(), cast_demo._Grid(SIZE[0], SIZE[1], FPS), path,
                  crf=20, preset="veryfast")
    return path


# ── Half one: measuring ─────────────────────────────────────────────────────

def check_measure(m: extract.Measurement) -> list[str]:
    """Every true boundary found, to the frame, and nothing else found."""
    failures: list[str] = []
    found = list(m.boundaries)
    for t, kind in TRUTH:
        match = min(found, key=lambda b: abs(b.t - t), default=None)
        if match is None or abs(match.t - t) > TOLERANCE[kind]:
            failures.append(f"measure: missed the {kind} at {t:.2f}s"
                            + (f" (nearest found: {match.kind} at {match.t:.3f}s)" if match else ""))
            continue
        if match.kind != kind:
            failures.append(f"measure: the {kind} at {t:.2f}s was measured as {match.kind}")
        found.remove(match)
    for extra in found:
        failures.append(f"measure: found a {extra.kind} at {extra.t:.3f}s that the fixture does "
                        f"not contain — in-shot motion read as a boundary")
    if abs(m.duration - DURATION) > 1.5 / FPS:
        failures.append(f"measure: duration {m.duration:.3f}s, the fixture is {DURATION:.3f}s")
    return failures


def check_grouping(reading: dict, notes: list[str]) -> list[str]:
    """Shots into beats: the montage grouped, the long shot split, every beat holdable."""
    failures: list[str] = []
    beats = reading["beats"]
    spans = [(b["start"], b["end"]) for b in beats]
    if len(spans) != len(EXPECTED_BEATS) or any(
            abs(a - c) > 0.05 or abs(b - d) > 0.05
            for (a, b), (c, d) in zip(spans, EXPECTED_BEATS)):
        failures.append(f"grouping: beats {[(round(a, 2), round(b, 2)) for a, b in spans]}, "
                        f"expected {EXPECTED_BEATS}")
    for prev, nxt in zip(beats, beats[1:]):
        if abs(prev["end"] - nxt["start"]) > 1e-6:
            failures.append(f"grouping: a gap or overlap between beat {prev['n']} and {nxt['n']}")
    if beats and (beats[0]["start"] != 0.0 or abs(beats[-1]["end"] - reading["duration"]) > 1e-6):
        failures.append("grouping: the beats do not cover the reference end to end")
    for b in beats:
        length = b["end"] - b["start"]
        if not formats.MIN_BEAT_SECONDS - 1e-6 <= length <= formats.MAX_BEAT_SECONDS + 1e-6:
            failures.append(f"grouping: beat {b['n']} is {length:.2f}s, outside what a beat "
                            f"can hold — pace() will not give it back")
    montage = next((b for b in beats if abs(b["start"] - 2.0) < 0.05), None)
    if montage and montage["cuts"] != 3:
        failures.append(f"grouping: the montage beat holds {montage['cuts'] + 1} shots, not 4")
    if beats and beats[-1]["transition_out"] is not None:
        failures.append("grouping: the last beat carries a transition — the loader drops one "
                        "with nothing to cut to, which breaks the zero-repair contract")
    for want in ("rhythm:", "shot 8:", "hook:", "ratio:"):
        if not any(n.startswith(want) for n in notes):
            failures.append(f"grouping: no {want[:-1]!r} note — {notes}")
    kinds = [b["transition_out"] for b in beats[:-1]]
    if kinds != ["cut", "cut", "fade", "dip_to_black", "cut", "cut"]:
        failures.append(f"grouping: transitions out of each beat are {kinds}")
    return failures


# ── Half two: the one door ──────────────────────────────────────────────────

def hostile_reply(count: int) -> dict:
    """Every way a reply can say something it was not allowed to. One per line."""
    return {
        "captions": "subtitles",
        "why": "hook then proof then offer",
        "beats": [
            {"beat": 1, "role": "Your Coffee Is Stale Already", "shape": "hook_slam",
             "bg": "footage", "fg": "none", "text": PLANTED},
            {"beat": 2, "role": "proof", "shape": "stat_carrd", "bg": "broll"},
            {"beat": 2, "role": "proof", "shape": "stat_card", "bg": "broll"},
            {"beat": 3, "role": "proof", "template": "bullet_build", "bg": "hologram",
             "copy": {"items": [PLANTED]}},
            {"beat": 4, "role": "proof", "shape": ["quote_card", "stat_card"], "fg": "mascot"},
            {"beat": 5, "role": "offer", "shape": "product_callout", "fg": "product"},
            {"beat": 6, "role": "Brewlinefreshnessguarantee", "shape": "price_slash",
             "bg": "flat"},
            {"beat": 99, "role": "bonus", "shape": "hook_slam"},
            "not a label",
        ],
    }


# Each: (a substring the notes must contain, what it proves)
HOSTILE_NOTES = [
    ("'Your Coffee Is Stale Already' is longer than a role name", "a sentence as a role is cut"),
    ("'Brewlinefreshnessguarantee' is longer than a role name",
     "one run-on word as a role is cut - the word cap alone would pass it"),
    ("'stat_carrd' is not a template", "an unknown shape is refused by name"),
    ("labelled it twice", "a duplicate label keeps the first"),
    ("text is not part of a label, dropped — the words on screen", "on-screen words refused"),
    ("copy is not part of a label", "copy smuggled in a label refused"),
    ("backdrop 'hologram'", "an unknown backdrop refused by name"),
    ("foreground 'mascot'", "an unknown foreground refused by name"),
    ("labelled beat 99", "a label cannot add a beat"),
    ("is not an object", "a non-object label refused"),
    ("beat 7: the model gave no label", "a missing label keeps the default, and says so"),
    ("'subtitles' is not a caption band", "an unknown caption band refused"),
]


def check_filter(reading: dict) -> tuple[list[str], dict, list[str]]:
    failures: list[str] = []
    notes: list = []
    labels = extract.filter_labels(hostile_reply(len(reading["beats"])), reading, notes)
    text = [str(n) for n in notes]
    for needle, claim in HOSTILE_NOTES:
        if not any(needle in n for n in text):
            failures.append(f"filter: {claim} — no note containing {needle!r}")
    rows = labels["beats"]
    if len(rows) != len(reading["beats"]):
        failures.append(f"filter: {len(rows)} labels for {len(reading['beats'])} beats")
    expect = {0: ("your-coffee", "hook_slam", "broll"), 1: ("proof", "hook_slam", "broll"),
              2: ("proof", "bullet_build", "broll"), 3: ("proof", "quote_card", "broll"),
              5: ("brewlinefreshnes", "price_slash", "none")}
    for index, (role, shape, bg) in expect.items():
        got = (rows[index]["role"], rows[index]["shape"], rows[index]["bg"])
        # beat 2's first label names an unknown shape and falls back to the
        # positional default; the duplicate that follows is ignored.
        if index == 1:
            shape = extract.default_labels(reading)["beats"][1]["shape"]
        if got != (role, shape, bg):
            failures.append(f"filter: beat {index + 1} came back {got}, expected {(role, shape, bg)}")
    if any(set(r) != set(extract.LABEL_KEYS) for r in rows):
        failures.append("filter: a label came back with keys outside the vocabulary")
    if PLANTED in json.dumps(labels):
        failures.append("filter: the planted on-screen text survived into the labels")
    if labels["captions"] != "none":
        failures.append(f"filter: captions came back {labels['captions']!r}")
    # 'footage' and 'flat' could not have meant anything else: repaired, silently.
    if any("footage" in n or "'flat'" in n for n in text):
        failures.append("filter: a synonym that could only mean one thing was reported")
    return failures, labels, text


def check_read_path(ref: extract.Reference) -> tuple[list[str], dict]:
    """The model path end to end, against a stub. No key, no network.

    Checks the three things only this path can get wrong: that the reply goes
    through the *same* filter an operator's labels do, that the prompt offers
    every drawing in the catalog and tells the model the measured times, and
    that the picture sent is the sheet, as a JPEG small enough to be accepted.
    """
    import config
    from services import groq_service

    failures: list[str] = []
    sent: dict = {}
    reply = hostile_reply(len(ref.reading["beats"]))

    def stub(messages, temperature):
        sent["messages"], sent["temperature"] = messages, temperature
        # Fenced and wrapped in prose, the way real models answer.
        return "Here you go:\n```json\n" + json.dumps(reply) + "\n```"

    saved = (groq_service.vision, config.GROQ_API_KEY)
    groq_service.vision, config.GROQ_API_KEY = stub, config.GROQ_API_KEY or "stub"
    try:
        state = ref.read("it is a countdown; the last beat is the product")
    except author.AuthorError as exc:
        return [f"read path: {exc}"], {}
    finally:
        groq_service.vision, config.GROQ_API_KEY = saved

    direct: list = []
    want = extract.filter_labels(reply, ref.reading, direct, who="the model")
    if state["labels"] != want:
        failures.append("read path: the model's labels differ from the same reply sent through "
                        "filter_labels — two doors")
    if state["label_notes"][1:] != [str(n) for n in direct]:
        failures.append("read path: the model path reported different refusals from the filter")
    if not state["label_notes"] or not state["label_notes"][0].startswith("the model's reading"):
        failures.append("read path: the model's 'why' is not reported as a note")
    if state["label_source"] != "model":
        failures.append(f"read path: labels recorded as from {state['label_source']!r}")

    system = sent["messages"][0]["content"]
    user = sent["messages"][1]["content"]
    text = next(p["text"] for p in user if p["type"] == "text")
    image = next(p["image_url"]["url"] for p in user if p["type"] == "image_url")
    catalog = [t["id"] for t in templates_mod.CATALOG]
    missing = [tid for tid in catalog if f'"{tid}"' not in system]
    if missing:
        failures.append(f"read path: the prompt does not offer {missing}")
    stale = sorted(set(author.SHAPE_LOOKS) - set(catalog))
    unlooked = sorted(set(catalog) - set(author.SHAPE_LOOKS))
    if stale or unlooked:
        failures.append(f"read path: author.SHAPE_LOOKS is out of step with the catalog "
                        f"(stale {stale}, missing {unlooked})")
    for beat in ref.reading["beats"]:
        if f"B{beat['n']}: {beat['start']:.2f}-{beat['end']:.2f}s" not in text:
            failures.append(f"read path: beat {beat['n']}'s measured times are not in the prompt")
    if "countdown" not in text or text.index("countdown") < text.index("B1:"):
        failures.append("read path: the guidance is missing or comes before the measurement")
    if not image.startswith("data:image/jpeg;base64,"):
        failures.append("read path: the picture is not sent as a JPEG data URL")
    elif len(image) > 4_000_000:
        failures.append(f"read path: the sheet is {len(image) / 1e6:.1f}MB as base64, over the "
                        f"4MB an image part may be")
    if sent["temperature"] != author.REFERENCE_TEMP:
        failures.append("read path: not sent at REFERENCE_TEMP")
    return failures, {"system": system, "text": text, "bytes": len(image)}


# ── Half three: the derived format ──────────────────────────────────────────

def build_kit() -> None:
    root = kit_mod.BRANDS_DIR / KIT_SLUG
    shutil.rmtree(root, ignore_errors=True)
    for role, asset, size, hues, cutout in format_demo.PLATES:
        folder = root / role
        folder.mkdir(parents=True, exist_ok=True)
        cast_demo._plate(size, hues, cutout).save(folder / f"{asset}.png")
    (root / "brand.json").write_text(json.dumps({
        "name": "Northbound Coffee (references)", "rights_confirmed": True}, indent=2),
        encoding="utf-8")


def check_derived(ref: extract.Reference, labels, *, slug: str, source_name: str,
                  extra_text: list[str]) -> tuple[list[str], dict]:
    """The contract a saved video is held to, applied to a read reel."""
    failures: list[str] = []
    path = formats.FORMATS_DIR / f"{slug}.json"

    dry = ref.derive(slug, labels=labels, dry_run=True)
    if dry["saved"] or path.exists():
        failures.append(f"{slug}: a dry run wrote a format to disk")
    result = ref.derive(slug, labels=labels)
    if not result["saved"] or not path.exists():
        return failures + [f"{slug}: saving wrote no file"], result

    # Through the file, the way an operator gets it back.
    fmt = formats.load(slug)
    failures += [f"{slug}: the saved format loads with a repair: {n}" for n in fmt.notes]

    produced = [p.beat_id for p in fmt.fit(result["counts"], notes=[])]
    if len(produced) != len(ref.reading["beats"]):
        failures.append(f"{slug}: re-fitting gives {len(produced)} beats for a reference of "
                        f"{len(ref.reading['beats'])}")

    # Per ROLE, not per beat. A role has one weight, so a repeat paces evenly and
    # a reference whose proof beats held 1.6s and 3.4s gets 2.5s twice — which
    # `extract.derive` says in a note. What must survive is each role's share of
    # the runtime: that is what a weight *is*.
    want = [b["end"] - b["start"] for b in ref.reading["beats"]]
    placements = fmt.fit(result["counts"], notes=[])
    got = formats.pace([p.role.weight for p in placements], sum(want), [])
    bad, index = [], 0
    for role_id, count in result["counts"].items():
        w, g = sum(want[index:index + count]), sum(got[index:index + count])
        index += count
        if abs(w - g) > format_demo.PACE_SLACK * count:
            bad.append(f"{role_id}: {w:.2f}s measured, {g:.2f}s paced")
    if bad:
        failures.append(f"{slug}: the weights do not reproduce each role's share of the "
                        f"reference: {'; '.join(bad)}")
    if slug.endswith("-read") and not any(n.startswith("role proof: its beats held")
                                          for n in result["notes"]):
        failures.append(f"{slug}: the proof beats held different lengths and no note says a "
                        f"role paces its repeats evenly")

    # Nothing of the reference, as text. Key by key would pass whatever it did
    # not think to test.
    text = json.dumps(result["format"], ensure_ascii=False)
    for key in ("ratio", "fps", "assets", "accent", "brand", "audio", "width", "height"):
        if f'"{key}"' in text:
            failures.append(f"{slug}: the format carries {key!r}")
    # Compared folded: case, and hyphens and underscores as spaces. A role id is
    # a slug, so on-screen words reaching the file through one arrive lowercased
    # and hyphenated — "Stale Already" as `stale-already` — and an exact search
    # would pass them.
    def fold(value: str) -> str:
        return " ".join(value.lower().replace("-", " ").replace("_", " ").split())
    folded = fold(text)
    for needle in [PLANTED, source_name, Path(source_name).stem, "zzref", *extra_text]:
        if needle and fold(needle) in folded:
            failures.append(f"{slug}: the format carries {needle!r} from the reference")

    # And it casts: same zero-repair contract as every format in the library.
    sheet = dict(format_demo.brief(fmt), brand=KIT_SLUG)
    try:
        tl, casting = cast.build(sheet, base_dir=OUT_DIR)
    except (cast.CastError, timeline_mod.TimelineError) as exc:
        return failures + [f"{slug}: will not cast: {exc}"], result
    failures += [f"{slug}: loader repaired its cast: {r}" for r in tl.repairs]
    failures += [f"{slug}: lint error {i.element}: {i.message}"
                 for i in lint.check_timeline(tl) if i.severity == "error"]
    tl.release()

    try:
        ref.derive(slug, labels=labels)
        failures.append(f"{slug}: saving over an existing format without overwrite succeeded")
    except formats.FormatError:
        pass
    return failures, result


OWN_FORMAT = "how-its-made"
# One of each, in an order that puts every kind between two different templates
# over two different plates — the hard case, and the ordinary one.
OWN_TRANSITIONS = ["whip_left", "whip_right", "push_up", "push_down", "fade",
                   "dip_to_black", "cut", "dip_to_white"]


def check_own_render(tmp: Path, *, live: bool) -> tuple[list[str], dict]:
    """A video this lane made has to read back as the format that made it.

    The fixture above is drawn for the purpose, which makes it easier than real
    content in exactly the ways that matter: flat plates, blocks for type, motion
    only where a trap was placed. This lane's own render is real content — type
    animating in, plates drifting under a scrim, a product sliding up — with
    every boundary at a time and of a kind the document states. It is where the
    first version of the measure missed a plain cut between two scrimmed plates,
    and would have called a template's copy fading in a dissolve.

    Rendered **twice**, at 30fps and at the preview profile's 15fps, because the
    second version was a 30fps detector without saying so: at 15fps a whip is
    three frames, its middle frame passed as a cut, a push was read as a whip,
    and three boundaries disappeared into their neighbours. Found by dropping a
    preview into the panel, which is exactly what an operator would do.
    """
    failures: list[str] = []
    fmt = formats.load(OWN_FORMAT)
    doc = cast.cast(dict(format_demo.brief(fmt), brand=KIT_SLUG)).doc
    if len(doc["beats"]) != len(OWN_TRANSITIONS) + 1:
        return [f"own render: {OWN_FORMAT} cast {len(doc['beats'])} beats, the check needs "
                f"{len(OWN_TRANSITIONS) + 1}"], {}
    for beat, kind in zip(doc["beats"], OWN_TRANSITIONS):
        beat["transition_out"] = kind
    tl = timeline_mod.from_dict(doc, base_dir=tmp)
    truth = [(b.end, b.transition_out) for b in tl.beats[:-1]]
    spans = [(b.start, b.end) for b in tl.beats]
    kit = tl.kit
    videos: dict[str, Path] = {}
    try:
        started = time.time()
        for profile in (preview.OPTION, preview.PREVIEW):
            result = preview.render_preview(tl, tmp / f"own_{profile.id}", profile=profile)
            videos[profile.id] = tmp / f"own_{profile.id}" / result["file"]
        render_seconds = time.time() - started
    finally:
        tl.release()

    measured: dict[str, extract.Measurement] = {}
    for profile_id, path in videos.items():
        m = extract.measure(path)
        measured[profile_id] = m
        where = f"own render at {m.fps:g}fps"
        found = list(m.boundaries)
        for t, kind in truth:
            match = min(found, key=lambda b: abs(b.t - t), default=None)
            if match is None or abs(match.t - t) > 2.0 / m.fps + 1e-3:
                failures.append(f"{where}: missed the {kind} at {t:.2f}s"
                                + (f" (nearest: {match.kind} at {match.t:.3f}s)" if match else ""))
                continue
            if match.kind != kind:
                failures.append(f"{where}: the {kind} at {t:.2f}s was measured as {match.kind}")
            found.remove(match)
        for extra in found:
            failures.append(f"{where}: a {extra.kind} at {extra.t:.3f}s is inside a beat — a "
                            f"template's own animation read as a boundary")
    m = measured[preview.OPTION.id]
    video = videos[preview.OPTION.id]
    covered = sorted(k for _, k in truth)
    if covered != sorted(extract.MEASURED) or set(extract.MEASURED) != set(transitions_mod.REGISTRY):
        failures.append(f"own render: exercises {covered}, measures {sorted(extract.MEASURED)}, "
                        f"the vocabulary is {sorted(transitions_mod.REGISTRY)} — they must agree")

    ref = extract.ingest(video, name=video.name, consume=True)
    got = [(b["start"], b["end"]) for b in ref.reading["beats"]]
    if len(got) != len(spans) or any(abs(a - c) > 2.0 / FPS + 1e-3 or abs(b - d) > 2.0 / FPS + 1e-3
                                     for (a, b), (c, d) in zip(got, spans)):
        failures.append(f"own render: read back as beats {[(round(a, 2), round(b, 2)) for a, b in got]} "
                        f"where the document had {[(round(a, 2), round(b, 2)) for a, b in spans]}")

    # The labels a perfect reader would give: the document's own answers.
    def pool(ref_):
        asset = kit.get(str(ref_).removeprefix("brand:")) if ref_ else None
        return getattr(asset, "role", "none") if asset else "none"
    truth_labels = {"captions": "none", "beats": [
        {"beat": i + 1, "role": formats._role_of(b["id"]), "shape": b["template"],
         "bg": pool((b.get("bg") or {}).get("asset")),
         "fg": next(iter(b.get("assets") or {}), "none")}
        for i, b in enumerate(doc["beats"])]}

    slug = f"{SLUG_PREFIX}-own"
    derived, _, label_notes = extract.derive(ref.reading, truth_labels, slug=slug)
    failures += [f"own render: a perfect labelling was refused: {n}" for n in label_notes]
    back = {r.id: r for r in derived.format.roles}
    original = {r.id: r for r in fmt.roles}
    if list(back) != list(original):
        failures.append(f"own render: reads back as roles {list(back)}, the format is "
                        f"{list(original)}")
    for rid, role in back.items():
        if rid not in original:
            continue
        want = original[rid]
        if not set(role.templates) <= set(want.templates):
            failures.append(f"own render: role {rid} reads back drawing {role.templates}, which "
                            f"the format never offered ({want.templates})")
        if (role.fg, role.bg) != (want.fg, want.bg):
            failures.append(f"own render: role {rid} reads back with fg={role.fg} bg={role.bg}, "
                            f"the format says fg={want.fg} bg={want.bg}")
        if role.max < want.min:
            failures.append(f"own render: role {rid} repeats at most {role.max}")
    if back.get("hook") and back["hook"].transition_out != "whip_left":
        failures.append(f"own render: the hook's measured whip did not travel "
                        f"({back['hook'].transition_out})")

    live_line = ""
    if live:
        try:
            state = ref.read("")
            rows = state["labels"]["beats"]
            agree = sum(r["shape"] == t["shape"] for r, t in zip(rows, truth_labels["beats"]))
            live_line = (f"live read of the own render: {agree}/{len(rows)} shapes match the "
                         f"document — " + ", ".join(f"B{r['beat']} {r['shape']}"
                                                   f"{'' if r['shape'] == t['shape'] else ' (was ' + t['shape'] + ')'}"
                                                   for r, t in zip(rows, truth_labels["beats"])))
        except author.AuthorError as exc:
            live_line = f"live read of the own render: {exc}"
    extract.remove(ref.id)
    return failures, {"render_seconds": render_seconds, "measured": measured,
                      "truth": truth,
                      "doc": derived.doc, "notes": [str(n) for n in derived.notes],
                      "live": live_line}


def check_api(source: Path, tmp: Path) -> tuple[list[str], list[str]]:
    """The HTTP surface, through the router itself. Returns (failures, ref ids made).

    Only the brand router is mounted, so this does not load the Studio lane's
    models to test four endpoints.
    """
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from routers import brand as brand_router

    app = FastAPI()
    app.include_router(brand_router.router, prefix="/api/brand")
    client = TestClient(app)
    failures: list[str] = []
    made: list[str] = []

    before = set(extract.REFERENCES_DIR.glob("_incoming/*"))
    with source.open("rb") as fh:
        r = client.post("/api/brand/references", files={"file": ("reel.mp4", fh, "video/mp4")})
    if r.status_code != 200:
        return [f"api: upload answered {r.status_code}: {r.text[:200]}"], made
    state = r.json()
    made.append(state["id"])
    if set(extract.REFERENCES_DIR.glob("_incoming/*")) - before:
        failures.append("api: the upload left a file in _incoming")
    for key in ("reading", "labels", "sheet_url", "frames", "choices", "ai"):
        if key not in state:
            failures.append(f"api: the reference state has no {key!r}")
    if sorted(state.get("choices", {}).get("bg", [])) != sorted(formats.BG_SOURCES):
        failures.append("api: the panel is offered backdrop pools the filter does not accept")

    rid = state["id"]
    slug = f"{SLUG_PREFIX}-api"
    r = client.post(f"/api/brand/references/{rid}/derive", json={"slug": slug, "dry_run": True})
    if r.status_code != 200 or r.json().get("saved") or (formats.FORMATS_DIR / f"{slug}.json").exists():
        failures.append(f"api: a dry-run derive answered {r.status_code} or wrote a file")
    r = client.post(f"/api/brand/references/{rid}/derive",
                    json={"slug": slug, "dry_run": True,
                          "labels": {"beats": [{"beat": 1, "role": "hook", "shape": "nope"}]}})
    notes = r.json().get("label_notes", []) if r.status_code == 200 else []
    if not any("'nope' is not a template" in n for n in notes):
        failures.append("api: an operator's bad shape was not refused by name through the API")
    for path, want in ((f"/api/brand/references/{rid}/derive", 400),
                       ("/api/brand/references/../../etc", 404),
                       ("/api/brand/references/0123456789ab", 404)):
        r = (client.post(path, json={"slug": "../evil", "dry_run": True})
             if path.endswith("derive") else client.get(path))
        if r.status_code != want:
            failures.append(f"api: {path} answered {r.status_code}, expected {want}")
    junk = tmp / "junk.mp4"
    junk.write_bytes(b"not a video")
    with junk.open("rb") as fh:
        r = client.post("/api/brand/references", files={"file": ("junk.mp4", fh, "video/mp4")})
    if r.status_code != 400:
        failures.append(f"api: an unreadable upload answered {r.status_code}, expected 400")
    if set(extract.REFERENCES_DIR.glob("_incoming/*")) - before:
        failures.append("api: a failed upload left its file in _incoming")
    return failures, made


def check_refusals(tmp: Path) -> list[str]:
    """What cannot be measured is refused by name, and the upload still goes."""
    failures: list[str] = []
    short = tmp / "too_short.mp4"
    render.encode((_plain(i / FPS) for i in range(FPS)), cast_demo._Grid(SIZE[0], SIZE[1], FPS),
                  short, crf=28, preset="veryfast")
    junk = tmp / "not_a_video.mp4"
    junk.write_bytes(b"this is not a container")
    for path, needle in ((short, "shorter than one beat"), (junk, "could not be opened")):
        try:
            extract.ingest(path, consume=True)
            failures.append(f"refusal: {path.name} was ingested")
        except extract.ExtractError as exc:
            if needle not in str(exc):
                failures.append(f"refusal: {path.name} refused as {exc!r}, expected {needle!r}")
        if path.exists():
            failures.append(f"refusal: {path.name} is still on disk after a failed ingest — "
                            f"a file that failed to measure is no more ours to keep")
    return failures


# ── Review page ─────────────────────────────────────────────────────────────

def review_page(ref: extract.Reference, measured: extract.Measurement, derived: list[dict],
                filter_notes: list[str], failures: list[str]) -> Path:
    shutil.copy(ref.sheet_path, OUT_DIR / "sheet.jpg")
    rows = "".join(
        f"<tr><td>{t:.2f}s</td><td>{k}</td><td>"
        + ", ".join(f"{b.kind} {b.t:.3f}s" for b in measured.boundaries
                    if abs(b.t - t) <= TOLERANCE[k])
        + "</td></tr>" for t, k in TRUTH)
    parts = [
        "<!doctype html><meta charset='utf-8'><title>Brand references - Phase 8</title>",
        f"<style>{cast_demo.REVIEW_CSS} table{{border-collapse:collapse}}"
        f"td,th{{padding:4px 10px;border-bottom:1px solid #333}}</style>",
        "<h1>A reel in, a draft format out</h1>",
        "<p class='lede'>The fixture reel is drawn by this script, so every boundary in it is "
        "known before the measure is asked to find it. Only the shape travels.</p>",
        f"<p class='lede'><span class='tag {'bad' if failures else 'ok'}'>"
        f"{len(failures)} failure(s)</span></p>",
    ]
    if failures:
        parts.append(cast_demo._notes_html(failures, "error"))
    parts.append("<section><h2>Measured against the truth</h2>")
    parts.append(f"<table><tr><th>truth</th><th>kind</th><th>measured</th></tr>{rows}</table>")
    parts.append("<h3>The contact sheet the model and the operator both see</h3>")
    parts.append("<img class='sheet' src='sheet.jpg' alt=''>")
    parts.append(cast_demo._notes_html(ref.reading_notes))
    parts.append("</section><section><h2>The one door</h2>")
    parts.append("<p class='blurb'>A hostile reply, and what the filter said about it.</p>")
    parts.append(cast_demo._notes_html(filter_notes))
    parts.append("</section><section><h2>Derived</h2>")
    for entry in derived:
        parts.append(f"<h3>{cast_demo._esc(entry['title'])}</h3>")
        parts.append(f"<pre>{cast_demo._esc(cast_demo._json(entry['doc']))}</pre>")
        parts.append(cast_demo._notes_html(entry["notes"]))
    parts.append("</section>")
    page = OUT_DIR / "review.html"
    page.write_text("\n".join(parts), encoding="utf-8")
    return page


# ── Entry point ─────────────────────────────────────────────────────────────

def main() -> int:
    ap = argparse.ArgumentParser(description="Brand reference extraction gate")
    ap.add_argument("--keep-kit", action="store_true",
                    help="leave the stand-in kit in assets/brands/ afterwards")
    ap.add_argument("--live", action="store_true",
                    help="also ask the real vision model to read the fixture (needs a key; "
                         "reported, never a failure — a model's opinion is not a regression)")
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = OUT_DIR / "tmp"
    tmp.mkdir(exist_ok=True)
    failures: list[str] = []
    refs: list[str] = []
    written: list[Path] = []
    derived_panels: list[dict] = []

    try:
        build_kit()
        source = build_fixture(tmp / "someone_elses_reel.mp4")
        upload = tmp / "upload_copy.mp4"
        shutil.copy(source, upload)

        measured = extract.measure(source)
        print(f"measure: {measured.frames} frames, {measured.duration:.2f}s in "
              f"{measured.seconds:.2f}s ({measured.frames / max(measured.seconds, 1e-6):.0f} fps)")
        for b in measured.boundaries:
            print(f"  {b.t:7.3f}s  {b.kind}")
        failures += check_measure(measured)

        started = time.time()
        ref = extract.ingest(upload, name=source.name, consume=True)
        refs.append(ref.id)
        print(f"ingest: reference {ref.id} in {time.time() - started:.2f}s, "
              f"{len(ref.reading['beats'])} beats")
        for b in ref.reading["beats"]:
            print(f"  B{b['n']}  {b['start']:6.2f}-{b['end']:6.2f}s  shots {b['shots']}  "
                  f"-> {b['transition_out']}")
        for n in ref.reading_notes:
            print(f"  [note] {n}")
        if upload.exists():
            failures.append("ingest: the uploaded reel is still on disk — their footage is theirs")
        leftovers = [p.name for p in ref.dir.rglob("*") if p.suffix.lower() in (".mp4", ".mov",
                                                                                  ".webm", ".mkv")]
        if leftovers:
            failures.append(f"ingest: video files kept beside the reading: {leftovers}")
        failures += check_grouping(ref.reading, ref.reading_notes)
        if len(list((ref.dir / "frames").glob("*.jpg"))) != len(ref.reading["beats"]):
            failures.append("ingest: not one keyframe per beat")

        filter_failures, _, filter_notes = check_filter(ref.reading)
        failures += filter_failures
        read_failures, prompt = check_read_path(extract.load(ref.id))
        failures += read_failures
        print(f"read path: prompt {len(prompt.get('system', ''))} chars, sheet "
              f"{prompt.get('bytes', 0) / 1e3:.0f}KB as base64")

        for slug, labels, title, extra in (
            (f"{SLUG_PREFIX}-read", GOOD_LABELS, "Labelled as a careful reader would", []),
            (f"{SLUG_PREFIX}-measured", extract.default_labels(ref.reading),
             "Measured only — nobody read the frames", []),
            (f"{SLUG_PREFIX}-hostile", hostile_reply(len(ref.reading["beats"])),
             "The hostile reply, through the operator's door",
             ["hook then proof then offer", "Stale Already"]),
        ):
            written.append(formats.FORMATS_DIR / f"{slug}.json")
            problems, result = check_derived(extract.load(ref.id), labels, slug=slug,
                                             source_name=source.name, extra_text=extra)
            failures += problems
            roles = result.get("format", {}).get("roles", [])
            print(f"derived {slug}: {' > '.join(r['id'] for r in roles)}")
            derived_panels.append({"title": title, "doc": result.get("format", {}),
                                   "notes": result.get("label_notes", []) + result.get("notes", [])})

        good = json.loads((formats.FORMATS_DIR / f"{SLUG_PREFIX}-read.json").read_text("utf-8"))
        roles = {r["id"]: r for r in good["roles"]}
        if list(roles) != ["hook", "proof", "offer", "signoff"]:
            failures.append(f"derived: roles {list(roles)}, expected hook > proof > offer > signoff")
        else:
            if roles["proof"]["templates"] != ["stat_card", "bullet_build", "quote_card"] \
                    or roles["proof"].get("max") != 3:
                failures.append(f"derived: the proof run did not become one repeatable role with "
                                f"three candidates: {roles['proof']}")
            if roles["offer"].get("fg") != "product":
                failures.append("derived: the offer's product did not survive, though "
                                "product_callout draws one")
            if roles["signoff"].get("fg") != "logo" or roles["signoff"].get("bg") != "none":
                failures.append(f"derived: the end card lost its logo or its flat ground: "
                                f"{roles['signoff']}")
            if good.get("captions") != "bottom":
                failures.append("derived: the caption band did not travel")

        own_failures, own = check_own_render(tmp, live=args.live)
        failures += own_failures
        if own:
            print(f"own render: two profiles rendered in {own['render_seconds']:.1f}s")
            for profile_id, m in own["measured"].items():
                print(f"  {profile_id}: {m.frames} frames at {m.fps:g}fps measured in "
                      f"{m.seconds:.2f}s — " + ", ".join(f"{b.kind} {b.t:.2f}" for b in m.boundaries))
            print(f"  reads back as: {' > '.join(r['id'] for r in own['doc']['roles'])}")
            if own["live"]:
                print(f"  {own['live']}")
            derived_panels.append({"title": f"This lane's own {OWN_FORMAT} render, read back",
                                   "doc": own["doc"], "notes": own["notes"]})

        failures += check_refusals(tmp)
        api_failures, made = check_api(source, tmp)
        failures += api_failures
        refs += made

        if args.live:
            try:
                state = extract.load(ref.id).read("")
                print("live read:")
                for row in state["labels"]["beats"]:
                    print(f"  B{row['beat']}  {row['role']:10s} {row['shape']:16s} "
                          f"bg={row['bg']:8s} fg={row['fg']}")
                for n in state["label_notes"]:
                    print(f"  [note] {n}")
            except author.AuthorError as exc:
                print(f"live read: {exc}")

        page = review_page(extract.load(ref.id), measured, derived_panels, filter_notes, failures)
        broken = cast_demo.check_page_media(page)
        if broken:
            failures += broken
            page = review_page(extract.load(ref.id), measured, derived_panels, filter_notes,
                               failures)
        print(f"\nreview: {page}")
    finally:
        for ref_id in refs:
            extract.remove(ref_id)
        for path in written:
            path.unlink(missing_ok=True)
        shutil.rmtree(tmp, ignore_errors=True)
        if not args.keep_kit:
            shutil.rmtree(kit_mod.BRANDS_DIR / KIT_SLUG, ignore_errors=True)

    if failures:
        print(f"\nFAILED: {len(failures)} problem(s)")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("\nOK: the reel was measured to the frame, read through one door, and only its "
          "shape reached the library")
    return 0


if __name__ == "__main__":
    sys.exit(main())
