"""Reference extraction: a reel in, a draft format out. Phase 8.

BRANDS.md § Absorbing trends, mechanism 2. Somebody saves a Reel that is working
for somebody else; this reads its *structure* — how many beats, how long each
holds, how it cuts between them, what kind of drawing each one is — and drafts a
format a person tidies and names. Their footage, their audio and their words stay
behind. Only the shape travels.

It is the library's third door. The first is a JSON file written by hand; the
second is `formats.from_timeline`, a finished video saved back as a structure.
This one lands on the second: the reading is turned into a stand-in timeline
document and handed to `from_timeline`, so weights, repeat ranges, pools,
transitions and every one of its notes are derived in exactly one place. A second
copy of that logic here would be the drift the Phase 10 rule about
`templates.draws()` exists to prevent, arriving through a different module.

### Measure what can be measured; ask only about what cannot

The split is the whole design, and it is the same one the lane runs on
everywhere: a number is never a model's job when a number can be measured.

| Measured, here, in numpy | Read by a vision model, in `author.py` |
|---|---|
| Where every cut lands, to the frame | What *job* each beat does (hook, proof, offer…) |
| All eight transitions, whips' direction included | Which of the ten drawings it is closest to |
| How long each beat holds; the hook's length | What fills the frame behind: footage, the product, a flat card |
| Shots grouped into beats a template can hold | Whether the product or a logo sits on top; where running captions sit |

A model asked for cut times answers with round numbers that look right, and a
format paced from them is a plausible video of the wrong rhythm — the failure the
`xfade` chain was rejected over. So the model never sees a request for a time:
it is shown a contact sheet of beats that were *already* measured and asked to
label them. It cannot add a beat, drop one, merge two or move a boundary.

### A shot is not a beat

Reels cut every 0.4 seconds; a beat here is a unit of copy and cannot be shorter
than `formats.MIN_BEAT_SECONDS`, below which a template has not finished arriving.
So consecutive short shots are **grouped** into beats, and a shot that holds past
`formats.MAX_BEAT_SECONDS` is **split** — a talking-head reel changes its text
over one continuous shot, and nothing that looks at pixel differences can see
that. Both are notes, because both are the reference's rhythm failing to travel,
and a draft that quietly smoothed a frantic montage into three calm beats is
exactly what a person tidying it needs to be told.

Every beat therefore lands inside the window `pace()` can reproduce, which is
what makes "the derived weights re-pace to the measured durations" a claim the
gate can hold this to rather than a hope.

### What the measure sees, and what it cannot

All eight transitions in `transitions.ALL`: a cut is a one-frame spike, a dip a
short run of black or white, a dissolve a run whose middle is the average of its
ends, and a whip or a push a run whose middle frames are part of one picture
beside part of the other — which way is tested against all four directions, so
"whip left" is a reading rather than a guess. A boundary that is plainly a new
shot but whose kind cannot be read is recorded as a cut rather than dropped. The gate measures this lane's *own* render as well as a drawn
fixture, because real template content is harder than anything drawn for the
purpose: that is where the first version missed a plain cut between two scrimmed
plates and would have called a template's type fading in a dissolve.

What it cannot see: a transition outside that vocabulary reads as whichever of
the eight it most resembles, or as a cut. Camera moves inside a shot are not read
at all — a format's move is the caster's rotation unless a role pins one (see
`formats._role_doc`), and one reference is not the evidence of a pinned move that
a repeat is. Audio is never decoded.

### The source is deleted after measuring

`ingest(consume=True)` removes the uploaded file once the keyframes and the
reading are written. Keeping somebody else's video around to re-measure it later
earns nothing — the reading is the only input anything downstream uses — and it
is their footage. What stays, under `outputs/_references/<id>/`, is one keyframe
per beat for the operator and the model to look at, which is local working state
and never enters a format.
"""
from __future__ import annotations

import base64
import io
import json
import re
import shutil
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image, ImageDraw

from config import OUTPUTS_DIR
from brand import canvas as canvas_mod
from brand import clip as clip_mod
from brand import draw
from brand import formats as formats_mod
from brand import templates as templates_mod
from brand.formats import Note, MIN_BEAT_SECONDS, MAX_BEAT_SECONDS
from brand.timeline import CAPTION_BANDS

REFERENCES_DIR = OUTPUTS_DIR / "_references"

# A reference is a short. Past three minutes it is a different kind of video,
# and decoding every frame of it to answer a question about a 20-second format
# is a minute of work for a reading nobody can use.
MAX_REFERENCE_SECONDS = 180.0
MIN_REFERENCE_SECONDS = MIN_BEAT_SECONDS

# The long edge every frame is measured at. Cut detection compares whole-frame
# statistics and coarse structure; at 64px a frame is 7KB, so three minutes at
# 30fps is ~40MB held at once, and the per-frame decode resample is free.
ANALYSIS_EDGE = 64

# ── The cut signal ──────────────────────────────────────────────────────────
# Each frame's change from the one before is the larger of two distances, because
# each is blind where the other sees:
#   - mean absolute pixel difference catches a cut between two shots with the
#     same colours in different places — and is fooled by fast motion;
#   - a 1-D earth mover's distance between colour histograms is untroubled by
#     motion and catches a cut between two different palettes — and slides by
#     only the size of the shift across a fade, where an L1 histogram distance
#     jumps to ~1.0 per frame as every bin moves to its neighbour and turns
#     every frame of a dip into a "cut".

# A hard cut: a one-frame spike, big in absolute terms, big against the shot
# around it, and a peak against both neighbours. The neighbour test is what
# separates a cut from sustained motion, which raises the whole signal rather
# than one frame — but it is held against the *quieter* neighbour, with only a
# margin over the louder one. The first version demanded 3x both, and missed the
# cut into a shot with a bar whipping across it: the incoming shot's own motion
# was a third of the cut's size, on its side only. One side of a cut is often a
# shot that moves hard; the other side is what says this frame is a switch.
#
# The absolute floor is low on purpose. It was 0.10 and missed a plain cut in
# this lane's own render: two plates under a 70% scrim with small white type
# differ by 0.057 of the frame at a switch, while the frames either side of it
# differ by 0.0003. The ratios are what identify a cut; the floor only has to
# sit above compression noise.
CUT_MIN = 0.03
CUT_RATIO = 3.0
CUT_PEAK = 1.5
CUT_WINDOW = 15          # frames either side for the local median
# Lower than a run's `COVERAGE_MIN`: a hard cut between two plates under the
# same scrim changed 0.64 of the frame, and a one-frame spike is already strong
# evidence. What this stops is a line of type appearing in a single frame, which
# is a spike over a sliver of the picture.
CUT_COVERAGE = 0.40

# Everything that is neither a dip nor a cut is a *run*: consecutive frames that
# each change a little. Three things produce one, and the measure has to tell
# them apart:
#
#   - a dissolve, whose middle frame looks like the average of its two ends
#     (the blend test);
#   - a whip or a push, whose middle frames are literally part of one picture
#     beside part of the other (the slide fit, `_slide`);
#   - something happening *inside* a shot: type fading in, a product sliding up.
#
# The third is the trap, and `COVERAGE_MIN` is the answer to it. A template's
# copy fading in passes the blend test perfectly — it IS a blend between two
# states — but it changes a third of the frame, where a dissolve between two
# shots changes three quarters of it. Measured in this lane's own render: type
# fading in 0.33, a dissolve 0.78, a whip 0.88, a push 0.79.
#
# Everything here is in frames of whatever the reference was shot at, and that
# is where the first version was quietly a 30fps detector. At 15fps a whip is
# three frames, a dissolve's eased middle is two, and the incoming beat's own
# entry animation carries straight on from the transition — so a run is trimmed
# to its **core** (the frames within `RUN_CORE` of its peak) before it is judged,
# and two frames are enough to be one.
GRAD_STEP = 0.012
GRAD_TOTAL = 0.05
GRAD_MIN_FRAMES = 2
GRAD_MAX_SECONDS = 1.5
RUN_CORE = 0.25
MOVE_MAX_SECONDS = 0.45
BLEND_RESIDUAL = 0.45
COVERAGE_MIN = 0.55
COVERAGE_LEVEL = 8        # of 255: what counts as a pixel having changed
# A slide is accepted when splitting the frames between the two pictures
# explains them this much better than either picture whole does. Otherwise the
# boundary is real —
# coverage and size already said so — and only its kind is unreadable, which
# makes it a cut. **A boundary whose kind cannot be read is a cut, never
# nothing**: dropping it merges two beats, which costs a whole beat of the
# reference's structure, where misnaming it costs one transition.
SLIDE_FIT = 0.6

# A dip: a short run of near-black or near-white frames with content on both
# sides. Longer than this and it is a shot — a black title card — not a dip.
DARK, BRIGHT = 0.07, 0.93
DIP_MAX_SECONDS = 0.8
RAMP_MAX_SECONDS = 0.6

# Every name in `transitions.ALL`. The Phase 8 gate asserts the two agree, so a
# ninth transition is either measured or visibly not.
MEASURED = ("cut", "fade", "dip_to_black", "dip_to_white",
            "whip_left", "whip_right", "push_up", "push_down")

# ── Labels ──────────────────────────────────────────────────────────────────
LABEL_KEYS = ("beat", "role", "shape", "bg", "fg")
# Keys a model reaches for that carry the reference's own words. Named in the
# refusal so the note says *why* dropping them is the point rather than a quirk.
TEXT_KEYS = ("text", "copy", "words", "caption", "line", "quote", "slots", "title", "label")
MAX_ROLE_WORDS = 2
MAX_ROLE_CHARS = 16

# Spellings that could not have meant anything else, repaired rather than
# refused — the line `formats.check_slug` draws. Anything not here is refused
# by name.
_BG_SYNONYMS = {
    "broll": "broll", "b-roll": "broll", "b_roll": "broll", "footage": "broll",
    "video": "broll", "photo": "broll", "scene": "broll",
    "product": "product",
    "none": "none", "flat": "none", "plain": "none", "card": "none",
    "colour": "none", "color": "none", "solid": "none",
}
_FG_SYNONYMS = {"product": "product", "logo": "logo", "none": "none", "": "none"}

# What a label looks like before anybody has read the frames. Deliberately dull:
# a hook, a repeated middle that rotates through the three shapes most middles
# are, and an end card. Every one of those is a guess and a note says so.
_MIDDLE_SHAPES = ("stat_card", "bullet_build", "quote_card")

# Contact sheet geometry. Tiles are the reference's own aspect; the long edge is
# what a vision model needs to tell a stat card from a quote.
TILE_LONG_EDGE = 320
SHEET_COLUMNS = 5
SHEET_PAD = 10
SHEET_LABEL_H = 44

# Upload cap. A three-minute 1080p reel is ~60MB; this is generous and still
# stops somebody dropping a feature film into a form.
MAX_UPLOAD_BYTES = 300 * 1024 * 1024


class ExtractError(RuntimeError):
    """A reference that cannot be measured, or a reference id that does not exist."""


# ── Measuring ───────────────────────────────────────────────────────────────

@dataclass
class Boundary:
    """Where one shot ends and the next begins, and how."""

    t: float
    kind: str


@dataclass
class Measurement:
    duration: float
    fps: float
    frames: int
    width: int
    height: int
    boundaries: list[Boundary]
    seconds: float = 0.0          # how long measuring took, for the gate's cost line


def _thumbs(path: Path) -> tuple[list[np.ndarray], list[float], float, int, int]:
    """Every frame at `ANALYSIS_EDGE`, with its presentation time.

    Decoded sequentially and never seeked: a cut is a claim about one frame
    against the next, and the only way to have both is to have all of them. The
    resample happens inside the decoder (`to_ndarray` passes through to
    `reformat`), so what reaches Python is already 64px.
    """
    import av

    try:
        container = av.open(str(path))
    except Exception as exc:
        raise ExtractError(f"{path.name} could not be opened ({type(exc).__name__})") from exc
    try:
        stream = next((s for s in container.streams if s.type == "video"), None)
        if stream is None:
            raise ExtractError(f"{path.name} has no video stream")
        stream.thread_type = "AUTO"
        w, h = int(stream.codec_context.width or 0), int(stream.codec_context.height or 0)
        if not w or not h:
            raise ExtractError(f"{path.name} reports no frame size")
        fps = float(stream.average_rate or stream.guessed_rate or 0) or 30.0
        scale = ANALYSIS_EDGE / max(w, h)
        tw, th = max(8, round(w * scale)), max(8, round(h * scale))

        thumbs: list[np.ndarray] = []
        times: list[float] = []
        limit = MAX_REFERENCE_SECONDS + 1.0
        for frame in container.decode(stream):
            t = float(frame.time) if frame.time is not None else len(times) / fps
            if t > limit:
                raise ExtractError(f"{path.name} runs past {MAX_REFERENCE_SECONDS:.0f}s — a "
                                   f"reference is a short, not a whole video")
            thumbs.append(frame.to_ndarray(width=tw, height=th, format="rgb24"))
            times.append(t)
    except ExtractError:
        raise
    except Exception as exc:
        raise ExtractError(f"{path.name} failed to decode ({type(exc).__name__}: {exc})") from exc
    finally:
        # Explicitly, for the reason `clip.Decoder.close` gives: on Windows an
        # open container locks the file, and `ingest` deletes it next.
        container.close()

    if not thumbs:
        raise ExtractError(f"{path.name} decoded to no frames")
    # Times relative to the first frame. A stream with a start offset would
    # otherwise put the first cut late by the offset.
    first = times[0]
    return thumbs, [t - first for t in times], fps, w, h


def _cdf(thumb: np.ndarray) -> np.ndarray:
    hists = [np.histogram(thumb[..., c], bins=32, range=(0, 256))[0] for c in range(3)]
    hist = np.asarray(hists, dtype=np.float64)
    hist /= max(1.0, hist[0].sum())
    return np.cumsum(hist, axis=1)


def _pix(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.abs(a.astype(np.float32) - b.astype(np.float32)).mean() / 255.0)


def _signal(thumbs: list[np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    """(change from the previous frame, luma) per frame. `change[0]` is zero."""
    n = len(thumbs)
    cdfs = [_cdf(t) for t in thumbs]
    change = np.zeros(n)
    for i in range(1, n):
        emd = float(np.abs(cdfs[i] - cdfs[i - 1]).sum(axis=1).mean() / 32.0)
        change[i] = max(_pix(thumbs[i - 1], thumbs[i]), emd)
    weights = np.array([0.299, 0.587, 0.114], dtype=np.float32)
    luma = np.array([float((t.astype(np.float32) @ weights).mean() / 255.0) for t in thumbs])
    return change, luma


def _dips(change, luma, times, fps, consumed) -> list[Boundary]:
    """Runs of near-black or near-white frames between two pieces of content.

    Found first, before cuts, because a dip with hard edges — cut to black, hold
    three frames, cut back — is two spikes a cut detector would happily report as
    two cuts around a tiny black shot. Claiming the whole window here, fade ramps
    included, is what stops that.
    """
    n = len(luma)
    out: list[Boundary] = []
    ramp = max(1, round(RAMP_MAX_SECONDS * fps))
    i = 0
    while i < n:
        dark, bright = luma[i] < DARK, luma[i] > BRIGHT
        if not (dark or bright):
            i += 1
            continue
        j = i
        while j + 1 < n and ((luma[j + 1] < DARK) if dark else (luma[j + 1] > BRIGHT)):
            j += 1
        if (j - i + 1) / fps > DIP_MAX_SECONDS:
            i = j + 1                  # a black or white *shot*, not a dip
            continue

        # The fade ramps either side: frames still changing on the way in and
        # on the way out. `a` ends as the last settled frame of the outgoing
        # shot, `b` as the first settled frame of the incoming one.
        a = i - 1
        while a >= 1 and change[a] >= GRAD_STEP and (i - a) <= ramp:
            a -= 1
        b = j + 1
        while b + 1 < n and change[b + 1] >= GRAD_STEP and (b - j) <= ramp:
            b += 1
        consumed[max(1, a + 1):min(n, b + 1)] = True

        # A fade up from black at the very start, or out at the very end, is
        # part of the first or last shot rather than a boundary between two.
        if i > 0 and j < n - 1:
            mid = (times[i] + times[j] + 1.0 / fps) / 2.0
            out.append(Boundary(round(mid, 3), "dip_to_black" if dark else "dip_to_white"))
        i = j + 1
    return out


def _cuts(change, thumbs, times, consumed, *, shouldered: bool) -> list[Boundary]:
    """One-frame spikes. Called twice, either side of `_runs`.

    A spike with change on *both* sides of it may be the middle frame of a short
    transition rather than a cut — at 15fps a whip is three frames, and its
    middle one passes every test below. So the first pass leaves those alone
    (`shouldered=False`), `_runs` gets the chance to read them as the transition
    they are, and the second pass takes whatever is still unclaimed as a cut.
    """
    n = len(change)
    out: list[Boundary] = []
    for i in range(1, n):
        if consumed[i] or change[i] < CUT_MIN:
            continue
        if not shouldered and i + 1 < n and min(change[i - 1], change[i + 1]) >= GRAD_STEP:
            continue
        # The shot's level on each side, and the quieter of the two — for the
        # same reason as the neighbours below. A median over both sides at once
        # is dominated by whichever shot moves more, and put the cut into the
        # whipping bar a hair under threshold.
        lo, hi = max(1, i - CUT_WINDOW), min(n, i + CUT_WINDOW + 1)
        sides = [change[lo:max(lo, i - 1)], change[min(hi, i + 2):hi]]
        levels = [float(np.median(side)) for side in sides if side.size]
        median = min(levels) if levels else 0.0
        before, after = change[i - 1], (change[i + 1] if i + 1 < n else 0.0)
        quiet, loud = min(before, after), max(before, after)
        if change[i] >= CUT_RATIO * max(median, quiet, 0.01) and change[i] >= CUT_PEAK * loud \
                and _coverage(thumbs[i - 1], thumbs[i]) >= CUT_COVERAGE:
            out.append(Boundary(round(times[i], 3), "cut"))
            consumed[i] = True
    return out


def _coverage(a: np.ndarray, b: np.ndarray) -> float:
    """The fraction of the frame that differs between two pictures."""
    diff = np.abs(a.astype(np.int16) - b.astype(np.int16)).max(axis=2)
    return float((diff > COVERAGE_LEVEL).mean())


def _slide(thumbs: list[np.ndarray], a: int, b: int) -> str | None:
    """Which way the picture slid between frames `a` and `b`, or None.

    Tested rather than tracked. Every whip and push in `transitions.ALL` is one
    picture moving off while the next moves on, so each frame in between is
    *part of the outgoing picture beside part of the incoming one*: during a whip
    left, the left of the screen shows the right of the outgoing frame and the
    right of the screen the left of the incoming one. Each of the four
    directions is that claim with the halves swapped or turned, so each is
    tested by trying every split and keeping the best.

    The first version summed OpenCV phase correlations between consecutive
    frames, which answers "how far did this move" directly — and was right at
    30fps and wrong at 15, where a whip moves a third of the frame per frame and
    read as a diagonal. This does not care how many frames the move took.
    """
    A = thumbs[a].astype(np.float32)
    B = thumbs[b].astype(np.float32)
    h, w = A.shape[:2]

    def err(x, y):
        return float(np.abs(x - y).mean()) if x.size else 0.0

    scores = {name: 0.0 for name in ("whip_left", "whip_right", "push_up", "push_down")}
    whole = 0.0
    for k in range(a + 1, b):
        F = thumbs[k].astype(np.float32)
        whole += min(err(F, A), err(F, B))
        best = {name: float("inf") for name in scores}
        # 0 and w included: at either end of a move a frame is simply one of
        # the two pictures, and a split forced to keep a column of the other
        # one scores those frames worse than "no slide" does.
        for c in range(0, w + 1):
            # Split at column c. Whip left: the outgoing frame's right edge is
            # on the left; the incoming frame's left edge arrives on the right.
            best["whip_left"] = min(best["whip_left"],
                                    (err(F[:, :c], A[:, w - c:]) * c
                                     + err(F[:, c:], B[:, :w - c]) * (w - c)) / w)
            best["whip_right"] = min(best["whip_right"],
                                     (err(F[:, :c], B[:, w - c:]) * c
                                      + err(F[:, c:], A[:, :w - c]) * (w - c)) / w)
        for r in range(0, h + 1):
            best["push_up"] = min(best["push_up"],
                                  (err(F[:r], A[h - r:]) * r + err(F[r:], B[:h - r]) * (h - r)) / h)
            best["push_down"] = min(best["push_down"],
                                    (err(F[:r], B[h - r:]) * r + err(F[r:], A[:h - r]) * (h - r)) / h)
        for name in scores:
            scores[name] += best[name]

    if b - a < 2 or whole <= 0:
        return None
    ranked = sorted(scores.items(), key=lambda item: item[1])
    name, score = ranked[0]
    return name if score <= SLIDE_FIT * whole else None


def _runs(change, thumbs, times, fps, consumed) -> list[Boundary]:
    """Dissolves, whips and pushes. See the constants for how the three differ."""
    n = len(change)
    out: list[Boundary] = []
    k = 1
    while k < n:
        if consumed[k] or change[k] < GRAD_STEP:
            k += 1
            continue
        first = k
        while k + 1 < n and not consumed[k + 1] and change[k + 1] >= GRAD_STEP:
            k += 1
        last = k
        k += 1

        # The core: out from the peak while the change stays within RUN_CORE of
        # it. What falls outside is the tail of an ease, or the next beat's type
        # arriving, and judging it as part of the transition is what stretched a
        # 15fps push past the length a move is allowed.
        peak = first + int(np.argmax(change[first:last + 1]))
        floor = max(GRAD_STEP, RUN_CORE * change[peak])
        start = end = peak
        while start - 1 >= first and change[start - 1] >= floor:
            start -= 1
        while end + 1 <= last and change[end + 1] >= floor:
            end += 1

        count = end - start + 1
        seconds = count / fps
        if count < GRAD_MIN_FRAMES or seconds > GRAD_MAX_SECONDS:
            continue
        a, b = start - 1, end
        total = _pix(thumbs[a], thumbs[b])
        if total < GRAD_TOTAL or _coverage(thumbs[a], thumbs[b]) < COVERAGE_MIN:
            continue                   # something inside a shot, not a new shot
        at = round((times[a] + times[b]) / 2.0 + 0.5 / fps, 3)

        mid = (a + b) // 2
        blend = (thumbs[a].astype(np.float32) + thumbs[b].astype(np.float32)) / 2.0
        residual = float(np.abs(thumbs[mid].astype(np.float32) - blend).mean() / 255.0)
        if residual <= BLEND_RESIDUAL * total:
            consumed[first:last + 1] = True
            out.append(Boundary(at, "fade"))
            continue

        if seconds > MOVE_MAX_SECONDS:
            continue                   # a camera move, which is the shot's own business
        consumed[first:last + 1] = True
        out.append(Boundary(at, _slide(thumbs, a, b) or "cut"))
    return out


def measure(path: Path | str) -> Measurement:
    """Every shot boundary in a video, and what kind of boundary it is."""
    path = Path(path)
    if not path.exists():
        raise ExtractError(f"{path.name} does not exist")
    started = time.time()
    thumbs, times, fps, width, height = _thumbs(path)
    duration = round(times[-1] + 1.0 / fps, 3)
    if duration < MIN_REFERENCE_SECONDS:
        raise ExtractError(f"{path.name} is {duration:.2f}s — shorter than one beat")

    change, luma = _signal(thumbs)
    consumed = np.zeros(len(thumbs), dtype=bool)
    found = _dips(change, luma, times, fps, consumed)
    found += _cuts(change, thumbs, times, consumed, shouldered=False)
    found += _runs(change, thumbs, times, fps, consumed)
    found += _cuts(change, thumbs, times, consumed, shouldered=True)

    # Two boundaries two frames apart are one event seen twice (a cut landing on
    # the edge of a dip's ramp). The first *found* wins — dips, clean cuts, runs,
    # then the cuts runs did not claim, which is the order of confidence — so
    # this walks them in that order and sorts afterwards; sorting first would
    # keep whichever came earlier.
    kept: list[Boundary] = []
    for boundary in found:
        if boundary.t <= 1.5 / fps or boundary.t >= duration - 1.5 / fps:
            continue
        if any(abs(boundary.t - other.t) < 2.0 / fps for other in kept):
            continue
        kept.append(boundary)
    kept.sort(key=lambda b: b.t)

    return Measurement(duration=duration, fps=round(fps, 3), frames=len(thumbs),
                       width=width, height=height, boundaries=kept,
                       seconds=round(time.time() - started, 2))


# ── Shots into beats ────────────────────────────────────────────────────────

def _segments(shots: list[dict], notes: list[Note]) -> list[dict]:
    """Shots, with any that outlast a beat cut into equal pieces."""
    out: list[dict] = []
    for index, shot in enumerate(shots):
        length = shot["end"] - shot["start"]
        pieces = max(1, int(np.ceil(length / MAX_BEAT_SECONDS - 1e-9)))
        if pieces > 1:
            notes.append(Note(f"shot {index + 1}",
                              f"holds {length:.1f}s, longer than a beat can ({MAX_BEAT_SECONDS:g}s) "
                              f"— it became {pieces} beats with no cut between them in the "
                              f"reference. A reel usually changes its on-screen text inside a "
                              f"long shot, which measuring cuts cannot see"))
        step = length / pieces
        for p in range(pieces):
            out.append({
                "start": shot["start"] + p * step,
                "end": shot["end"] if p == pieces - 1 else shot["start"] + (p + 1) * step,
                "shots": [index],
                # What leads out of this piece: the shot's own boundary on its
                # last piece, and nothing — a plain cut — where it was split.
                "into": shot["into"] if p == pieces - 1 else "cut",
                "split": p < pieces - 1,
            })
    return out


def _length(group: list[dict]) -> float:
    return group[-1]["end"] - group[0]["start"] if group else 0.0


def group_beats(shots: list[dict], notes: list[Note]) -> list[dict]:
    """Shots grouped into beats a template can hold. See the module header.

    Greedy from the front, and the only subtle case is a short shot followed by
    a long one: adding the long one would overshoot the ceiling, so the short
    one is folded **backwards** into the previous beat when that one has room.
    A beat that still ends up outside the window is allowed and becomes a
    pacing note downstream rather than a silently different video.
    """
    segments = _segments(shots, notes)
    beats: list[list[dict]] = []
    current: list[dict] = []
    for seg in segments:
        if not current:
            current = [seg]
        elif _length(current) < MIN_BEAT_SECONDS:
            if _length(current) + (seg["end"] - seg["start"]) <= MAX_BEAT_SECONDS:
                current.append(seg)
            elif beats and _length(beats[-1]) + _length(current) <= MAX_BEAT_SECONDS:
                beats[-1] += current
                current = [seg]
            else:
                current.append(seg)
        else:
            beats.append(current)
            current = [seg]
    if current:
        if _length(current) < MIN_BEAT_SECONDS and beats \
                and _length(beats[-1]) + _length(current) <= MAX_BEAT_SECONDS:
            beats[-1] += current
        else:
            beats.append(current)

    out: list[dict] = []
    for index, group in enumerate(beats):
        shot_ids = sorted({s for seg in group for s in seg["shots"]})
        longest = max(group, key=lambda seg: seg["end"] - seg["start"])
        out.append({
            "n": index + 1,
            "start": round(group[0]["start"], 3),
            "end": round(group[-1]["end"], 3),
            "shots": [s + 1 for s in shot_ids],
            # Cuts *inside* the beat — the rhythm that did not travel.
            "cuts": sum(1 for seg in group[:-1] if not seg["split"]),
            "transition_out": group[-1]["into"] if index < len(beats) - 1 else None,
            "split": any(seg["split"] for seg in group),
            "keyframe_at": round((longest["start"] + longest["end"]) / 2.0, 3),
        })

    short = [i for i, shot in enumerate(shots) if shot["end"] - shot["start"] < MIN_BEAT_SECONDS]
    if short:
        busiest = max(out, key=lambda b: b["cuts"])
        notes.append(Note("rhythm",
                          f"{len(short)} of {len(shots)} shots are shorter than a beat can be "
                          f"({MIN_BEAT_SECONDS:g}s), so they were grouped — beat "
                          f"{busiest['n']} holds {busiest['cuts'] + 1} shots. A beat here is a "
                          f"unit of copy, not a shot, and the cut rhythm inside a beat does not "
                          f"travel"))
    return out


def _nearest_ratio(width: int, height: int) -> str:
    aspect = width / height if height else 1.0
    return min(canvas_mod.RATIOS,
               key=lambda r: abs(np.log(canvas_mod.RATIOS[r].width / canvas_mod.RATIOS[r].height)
                                 - np.log(aspect)))


def reading_of(m: Measurement) -> tuple[dict, list[Note]]:
    """A measurement as the document the rest of this module works from."""
    notes: list[Note] = []
    edges = [0.0] + [b.t for b in m.boundaries] + [m.duration]
    kinds = [b.kind for b in m.boundaries] + [None]
    shots = [{"n": i + 1, "start": round(edges[i], 3), "end": round(edges[i + 1], 3),
              "into": kinds[i]} for i in range(len(edges) - 1)]
    beats = group_beats(shots, notes)

    first_cut = m.boundaries[0].t if m.boundaries else m.duration
    notes.append(Note("hook", f"the first cut lands at {first_cut:.2f}s; the hook beat is "
                              f"0-{beats[0]['end']:.2f}s"))
    ratio = _nearest_ratio(m.width, m.height)
    notes.append(Note("ratio", f"the reference is {m.width}x{m.height} (nearest {ratio}); a "
                               f"format carries no ratio and casts at any of the four"))
    kinds_used = sorted({b.kind for b in m.boundaries} - {"cut"})
    if kinds_used:
        notes.append(Note("transitions", f"measured {', '.join(kinds_used)} as well as cuts"))
    return {
        "duration": m.duration, "fps": m.fps, "frames": m.frames,
        "width": m.width, "height": m.height, "ratio": ratio,
        "shots": shots, "beats": beats,
        "measured_in": m.seconds,
    }, notes


# ── Pictures ────────────────────────────────────────────────────────────────

def _tile_size(width: int, height: int) -> tuple[int, int]:
    scale = TILE_LONG_EDGE / max(width, height)
    return max(8, round(width * scale)), max(8, round(height * scale))


def keyframes(path: Path, reading: dict) -> list[Image.Image]:
    """One frame per beat, from the middle of its longest shot.

    Through `clip.Decoder` rather than a second decode loop of its own: the
    times are ascending, so this is one forward pass, and the decoder is the
    thing in this lane that already knows how to hold a position.
    """
    info = clip_mod.probe(path)
    dec = clip_mod.Decoder(info, _tile_size(reading["width"], reading["height"]), fit="cover")
    try:
        return [dec.frame_at(b["keyframe_at"]).convert("RGB") for b in reading["beats"]]
    finally:
        dec.close()


def contact_sheet(frames: list[Image.Image], reading: dict) -> Image.Image:
    """The beats as a person and the model both see them. Numbered, timed, and
    labelled with what measuring found, so a disagreement about a label is about
    the same picture on both sides."""
    tw, th = _tile_size(reading["width"], reading["height"])
    columns = min(SHEET_COLUMNS, max(1, len(frames)))
    rows = (len(frames) + columns - 1) // columns
    sheet = Image.new("RGB", (columns * tw + (columns + 1) * SHEET_PAD,
                              rows * (th + SHEET_LABEL_H) + (rows + 1) * SHEET_PAD),
                      (16, 16, 18))
    d = ImageDraw.Draw(sheet)
    big, small = draw.load_font(18), draw.load_font(14, "regular")
    for index, (frame, beat) in enumerate(zip(frames, reading["beats"])):
        col, row = index % columns, index // columns
        x = SHEET_PAD + col * (tw + SHEET_PAD)
        y = SHEET_PAD + row * (th + SHEET_LABEL_H + SHEET_PAD)
        sheet.paste(frame.resize((tw, th)), (x, y))
        d.text((x, y + th + 4), f"B{beat['n']}  {beat['start']:.1f}-{beat['end']:.1f}s",
               font=big, fill=(230, 232, 238))
        tail = beat["transition_out"] or "end"
        detail = f"{beat['cuts'] + 1} shot{'s' if beat['cuts'] else ''} · then {tail}"
        d.text((x, y + th + 25), detail, font=small, fill=(150, 154, 166))
    return sheet


def jpeg_bytes(image: Image.Image, quality: int = 82) -> bytes:
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, "JPEG", quality=quality)
    return buffer.getvalue()


def data_url(image: Image.Image) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(jpeg_bytes(image)).decode("ascii")


# ── Labels ──────────────────────────────────────────────────────────────────

def default_labels(reading: dict) -> dict:
    """What a label is before anyone has looked at the frames. Position only."""
    n = len(reading["beats"])
    beats = []
    for i in range(n):
        if i == 0:
            beats.append({"beat": 1, "role": "hook", "shape": "hook_slam", "bg": "broll", "fg": "none"})
        elif i == n - 1 and n >= 3:
            beats.append({"beat": n, "role": "signoff", "shape": "logo_sting", "bg": "broll", "fg": "logo"})
        else:
            beats.append({"beat": i + 1, "role": "point",
                          "shape": _MIDDLE_SHAPES[(i - 1) % len(_MIDDLE_SHAPES)],
                          "bg": "broll", "fg": "none"})
    return {"captions": "none", "beats": beats}


def _role_slug(value) -> tuple[str, bool]:
    """(slug, was trimmed). A role names a job, never a line of copy.

    Held to two words because a role id is the one free-text field that reaches
    the format file, and a model asked to name the job of a beat that says "your
    coffee is stale" will sometimes answer `your-coffee-is-stale`. Two words is
    enough for every role in the shipped library and too short to carry a line.
    """
    words = re.findall(r"[a-z0-9]+", str(value or "").lower())
    if not words:
        return "", False
    slug = "-".join(words[:MAX_ROLE_WORDS])[:MAX_ROLE_CHARS].strip("-")
    if slug and slug[0].isdigit():
        slug = f"beat-{slug}"[:MAX_ROLE_CHARS].strip("-")
    return slug, len(words) > MAX_ROLE_WORDS or len("-".join(words)) > MAX_ROLE_CHARS


def filter_labels(raw, reading: dict, notes: list[Note], *, who: str = "the model") -> dict:
    """Rebuild a set of labels from the closed vocabulary. **The one door.**

    A model's reply and an operator's edits both come through here, so a label
    the panel would refuse is refused for the model by the same line — the rule
    Phase 5 made about `critique.apply`, applied to this lane's third surface.

    Rebuilt rather than validated, as `author._filter_copy` is: start from one
    label per measured beat and copy across what matches, so nothing the filter
    did not think of can pass through. Every drop is a note naming what went.
    """
    if isinstance(raw, list):
        raw = {"beats": raw}
    if not isinstance(raw, dict):
        raw = {}
    count = len(reading["beats"])
    defaults = default_labels(reading)["beats"]

    by_index: dict[int, dict] = {}
    for position, entry in enumerate(raw.get("beats") or []):
        if not isinstance(entry, dict):
            notes.append(Note(f"label {position + 1}", "is not an object, dropped"))
            continue
        try:
            index = int(entry.get("beat", position + 1)) - 1
        except (TypeError, ValueError):
            index = position
        if not 0 <= index < count:
            notes.append(Note(f"label {position + 1}",
                              f"{who} labelled beat {index + 1}, and the reference has {count} "
                              f"— dropped. A label cannot add a beat"))
            continue
        if index in by_index:
            notes.append(Note(f"beat {index + 1}", f"{who} labelled it twice; the first label is kept"))
            continue
        by_index[index] = entry

    beats: list[dict] = []
    for index in range(count):
        entry, fallback = by_index.get(index), defaults[index]
        where = f"beat {index + 1}"
        if entry is None:
            notes.append(Note(where, f"{who} gave no label — it keeps the measured default "
                                     f"({fallback['role']}, {fallback['shape']})"))
            beats.append(dict(fallback))
            continue

        # `template` for `shape` is the one alias taken quietly: it is the word
        # the rest of this lane uses for exactly this, and it could not have
        # meant anything else.
        entry = dict(entry)
        if "shape" not in entry and "template" in entry:
            entry["shape"] = entry.pop("template")
        extra = sorted(k for k in entry if k not in LABEL_KEYS)
        if extra:
            texty = [k for k in extra if k in TEXT_KEYS]
            why = (" — the words on screen are the reference's and never travel"
                   if texty else "")
            notes.append(Note(where, f"{', '.join(extra)} is not part of a label, dropped{why}"))

        role, trimmed = _role_slug(entry.get("role"))
        if not role:
            notes.append(Note(where, f"{who} named no role — it is {fallback['role']!r}"))
            role = fallback["role"]
        elif trimmed:
            notes.append(Note(where, f"role {str(entry.get('role'))[:40]!r} is longer than a "
                                     f"role name, cut to {role!r} — a role names a job, not a line"))

        shape = entry.get("shape")
        if isinstance(shape, list):
            shape = shape[0] if shape else None
        shape = str(shape or "")
        if shape not in templates_mod.REGISTRY:
            notes.append(Note(where, (f"{shape!r} is not a template" if shape else "no shape given")
                                     + f" — it draws as {fallback['shape']}"))
            shape = fallback["shape"]

        raw_bg = str(entry.get("bg") or "broll").strip().lower()
        bg = _BG_SYNONYMS.get(raw_bg)
        if bg is None:
            notes.append(Note(where, f"backdrop {raw_bg!r} is not broll, product or none — broll"))
            bg = "broll"

        raw_fg = str(entry.get("fg") or "none").strip().lower()
        fg = _FG_SYNONYMS.get(raw_fg)
        if fg is None:
            notes.append(Note(where, f"foreground {raw_fg!r} is not product, logo or none — none"))
            fg = "none"

        beats.append({"beat": index + 1, "role": role, "shape": shape, "bg": bg, "fg": fg})

    captions = str(raw.get("captions") or "none").strip().lower()
    if captions not in CAPTION_BANDS:
        notes.append(Note("captions", f"{captions!r} is not a caption band "
                                      f"({', '.join(CAPTION_BANDS)}) — none"))
        captions = "none"
    return {"captions": captions, "beats": beats}


# ── Deriving the format ─────────────────────────────────────────────────────

# The stand-in kit `from_timeline` asks "what IS this asset" of. One asset per
# pool, with names that are not English words, because the gate searches the
# derived file for them as text — the lesson `brand_format_demo` recorded about
# a plate called `tin`.
_POOL_ASSETS = {"broll": "zzref_plate", "product": "zzref_shot", "logo": "zzref_mark"}


def _stand_in(reading: dict, labels: dict) -> tuple[dict, SimpleNamespace]:
    """The reading as the timeline document it would be if it had been cast.

    Beat ids follow `Role.beat_id` — `proof`, or `proof_1, proof_2` for a run —
    because that naming is the only thing `from_timeline` reads a role from.
    """
    beats_in = reading["beats"]
    rows = labels["beats"]
    runs: list[tuple[str, int]] = []
    for row in rows:
        if runs and runs[-1][0] == row["role"]:
            runs[-1] = (row["role"], runs[-1][1] + 1)
        else:
            runs.append((row["role"], 1))

    ids: list[str] = []
    for role, count in runs:
        ids += [role] if count == 1 else [f"{role}_{i + 1}" for i in range(count)]

    beats: list[dict] = []
    for index, (beat, row) in enumerate(zip(beats_in, rows)):
        entry: dict = {"id": ids[index], "template": row["shape"],
                       "duration": round(beat["end"] - beat["start"], 3)}
        if row["bg"] != "none":
            entry["bg"] = {"asset": f"brand:{_POOL_ASSETS[row['bg']]}"}
        if row["fg"] != "none":
            entry["assets"] = {row["fg"]: f"brand:{_POOL_ASSETS[row['fg']]}"}
        if index < len(beats_in) - 1:
            entry["transition_out"] = beat.get("transition_out") or "cut"
        beats.append(entry)

    doc = {"beats": beats}
    if labels.get("captions", "none") != "none":
        doc["captions"] = {"band": labels["captions"]}
    kit = SimpleNamespace(assets={
        asset: SimpleNamespace(role=pool, kind="image") for pool, asset in _POOL_ASSETS.items()})
    return doc, kit


def describe(reading: dict) -> str:
    """A factual default description. Says what was measured, claims nothing about why."""
    beats = reading["beats"]
    first = reading["shots"][0]["end"] if reading["shots"] else reading["duration"]
    return (f"Read from a reference: {len(beats)} beats over about {reading['duration']:.0f}s, "
            f"first cut at {first:.1f}s. Edit this line to say when to reach for it.")


def derive(reading: dict, labels, *, slug: str, label: str = "", description: str = "",
           who: str = "the operator") -> tuple[formats_mod.Derivation, dict, list[Note]]:
    """A labelled reading becomes a format, through `formats.from_timeline`.

    Returns the derivation, the labels as filtered, and the label notes kept
    separate from the derivation's — the first say what was refused on the way
    in, the second what the structure could not express, and a panel shows
    them under different headings.
    """
    label_notes: list[Note] = []
    clean = filter_labels(labels, reading, label_notes, who=who)
    doc, kit = _stand_in(reading, clean)
    derived = formats_mod.from_timeline(doc, slug=slug, label=label,
                                        description=description.strip() or describe(reading),
                                        kit=kit)
    # "assets stayed with the video" is true of the stand-in and meaningless to
    # an operator, who attached nothing: the stand-in's assets are how a pool
    # label reaches `from_timeline`. It is replaced by the sentence that is
    # actually true of a reference.
    derived.notes = [n for n in derived.notes if n.where != "this video"]

    # A role has one weight, so a repeat paces its beats evenly. A cast document
    # never notices — its repeats were paced evenly to begin with — but a
    # reference's three proof beats held 1.6s, 3.4s and 2.5s, and the draft
    # gives each the mean. The role's *total* time survives; the unevenness
    # inside it does not, and a person tidying the draft should know which.
    index = 0
    for role_id, count in derived.counts.items():
        lengths = [b["end"] - b["start"] for b in reading["beats"][index:index + count]]
        index += count
        if count > 1 and max(lengths) > 1.3 * min(lengths):
            derived.notes.append(Note(f"role {role_id}",
                                      f"its beats held {min(lengths):.1f}-{max(lengths):.1f}s in the "
                                      f"reference; a role has one weight, so they pace evenly. "
                                      f"Split it into two roles in the file if the difference was "
                                      f"the point"))
    derived.notes.append(Note("the reference",
                              "its footage, its audio and every word on screen stayed behind — "
                              "the format carries beats, drawings, pools and cuts"))
    return derived, clean, label_notes


# ── The reference on disk ───────────────────────────────────────────────────

_ID_RE = re.compile(r"^[a-f0-9]{12}$")


@dataclass
class Reference:
    """One measured reel, between the upload and the save. Mirrors `job.Job`.

    Three files, and like a job's the split is the design:

        reading.json  what was measured. Written once; nothing re-measures it.
        labels.json   the current labels, who wrote them, and what was refused.
        sheet.jpg     the contact sheet the model and the operator both look at.
    """

    id: str
    dir: Path
    reading: dict
    labels: dict
    label_source: str = "measured"
    label_notes: list[str] = field(default_factory=list)
    reading_notes: list[str] = field(default_factory=list)
    name: str = ""

    @property
    def sheet_path(self) -> Path:
        return self.dir / "sheet.jpg"

    def frame_path(self, n: int) -> Path:
        return self.dir / "frames" / f"b{n:02d}.jpg"

    def url(self, path: Path) -> str:
        return f"/outputs/{REFERENCES_DIR.name}/{self.id}/{path.relative_to(self.dir).as_posix()}"

    def save(self) -> None:
        (self.dir / "reading.json").write_text(json.dumps(
            {"name": self.name, "reading": self.reading, "notes": self.reading_notes},
            indent=2), encoding="utf-8")
        (self.dir / "labels.json").write_text(json.dumps(
            {"source": self.label_source, "labels": self.labels, "notes": self.label_notes},
            indent=2), encoding="utf-8")

    def state(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "reading": self.reading,
            "reading_notes": self.reading_notes,
            "labels": self.labels,
            "label_source": self.label_source,
            "label_notes": self.label_notes,
            "sheet_url": self.url(self.sheet_path),
            "frames": [self.url(self.frame_path(b["n"])) for b in self.reading["beats"]],
        }

    def read(self, guidance: str = "") -> dict:
        """Ask the vision model to label the beats. Replaces the current labels.

        The reply is filtered through `filter_labels` inside `author`, so what is
        stored here has already been through the same door an operator's edits
        go through.
        """
        from brand import author

        labels, notes = author.read_reference(Image.open(self.sheet_path), self.reading,
                                              guidance=guidance)
        self.labels, self.label_source = labels, "model"
        self.label_notes = [str(n) for n in notes]
        self.save()
        return self.state()

    def derive(self, slug: str, *, labels=None, label: str = "", description: str = "",
               overwrite: bool = False, dry_run: bool = False) -> dict:
        """The draft format, and — unless `dry_run` — the file.

        One call with a flag rather than two, for the reason `Job.save_format`
        gives: a preview that went down a second path would be a preview of
        something other than what saving writes.
        """
        given = labels is not None
        derived, clean, label_notes = derive(
            self.reading, labels if given else self.labels, slug=slug, label=label,
            description=description, who="the operator" if given else "the labels")

        path = formats_mod.FORMATS_DIR / f"{derived.doc['id']}.json"
        exists = path.exists()
        written = None
        derived.doc["origin"] = "reference"
        if not dry_run:
            written = formats_mod.save(derived.doc, overwrite=overwrite)
            if given:
                self.labels, self.label_source = clean, "operator"
                self.label_notes = [str(n) for n in label_notes]
                self.save()
        return {
            "format": derived.doc,
            "summary": derived.format.summary(),
            "notes": [str(n) for n in derived.notes],
            "label_notes": [str(n) for n in label_notes],
            "labels": clean,
            "counts": derived.counts,
            "saved": written is not None,
            "existed": exists,
            "path": str(written) if written else None,
        }


def ingest(source: Path | str, *, name: str = "", consume: bool = True,
           ref_id: str | None = None) -> Reference:
    """Measure a reel, write its reading and pictures, and — by default — delete it.

    `consume` deletes `source` whether or not measuring succeeded: a file that
    failed to measure is no more ours to keep than one that worked.
    """
    source = Path(source)
    ref_id = ref_id or uuid.uuid4().hex[:12]
    root = REFERENCES_DIR / ref_id
    try:
        m = measure(source)
        reading, notes = reading_of(m)
        frames = keyframes(source, reading)
    except clip_mod.ClipError as exc:
        _drop(source, consume)
        raise ExtractError(str(exc)) from exc
    except Exception:
        _drop(source, consume)
        raise
    _drop(source, consume)

    (root / "frames").mkdir(parents=True, exist_ok=True)
    for beat, frame in zip(reading["beats"], frames):
        frame.save(root / "frames" / f"b{beat['n']:02d}.jpg", quality=86)
    contact_sheet(frames, reading).save(root / "sheet.jpg", quality=88)

    ref = Reference(id=ref_id, dir=root, reading=reading, labels=default_labels(reading),
                    label_notes=["nobody has read the frames yet — every label is a guess "
                                 "from the beat's position"],
                    reading_notes=[str(n) for n in notes], name=name or source.name)
    ref.save()
    return ref


def _drop(path: Path, consume: bool) -> None:
    if consume:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def load(ref_id: str) -> Reference:
    if not _ID_RE.match(str(ref_id or "")):
        raise ExtractError(f"no reference {ref_id!r}")
    root = REFERENCES_DIR / ref_id
    try:
        reading = json.loads((root / "reading.json").read_text(encoding="utf-8"))
        labels = json.loads((root / "labels.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ExtractError(f"no reference {ref_id!r}") from exc
    return Reference(id=ref_id, dir=root, reading=reading["reading"], labels=labels["labels"],
                     label_source=labels.get("source", "measured"),
                     label_notes=labels.get("notes") or [],
                     reading_notes=reading.get("notes") or [], name=reading.get("name", ""))


def list_references(limit: int = 24) -> list[dict]:
    """Recently measured reels, newest first, for the Copy a style page (Phase 16).

    Read from each reference's `reading.json` alone. The reel itself is gone by
    design, so what is listed is the measurement: a name, a length, how many
    shots and beats, and the contact sheet.
    """
    if not REFERENCES_DIR.is_dir():
        return []
    rows = []
    for root in REFERENCES_DIR.iterdir():
        if not (root.is_dir() and _ID_RE.match(root.name)):
            continue
        path = root / "reading.json"
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            reading = raw["reading"]
        except (OSError, json.JSONDecodeError, KeyError):
            continue
        rows.append({
            "id": root.name,
            "name": raw.get("name") or root.name,
            "duration": round(float(reading.get("duration") or 0), 2),
            "shots": len(reading.get("shots") or []),
            "beats": len(reading.get("beats") or []),
            "sheet_url": f"/outputs/{REFERENCES_DIR.name}/{root.name}/sheet.jpg",
            "measured": path.stat().st_mtime,
        })
    rows.sort(key=lambda r: r["measured"], reverse=True)
    return rows[:max(1, int(limit))]


def remove(ref_id: str) -> None:
    """Forget a reference and its keyframes. Only ever the gate's cleanup."""
    if _ID_RE.match(str(ref_id or "")):
        shutil.rmtree(REFERENCES_DIR / ref_id, ignore_errors=True)
