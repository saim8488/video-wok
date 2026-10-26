"""Look at a client's asset and write down what is true about it.

Ingest is the **agentic** edge of this pipeline — BRANDS.md is explicit that
opening an image, checking the cutout and tagging the b-roll is genuinely
iterative work where tool use earns its keep. This module is the tooling that
work uses: it measures, it derives defaults, and it refuses. It does not decide
what an asset is *for*.

Its real job is to make Phase 4's model-facing contract possible. The model is
supposed to emit

    {"attach": "logo_primary", "to": "character_head", "placement": "on"}

with nothing numeric in it. That only works if `character_head` already exists as
a *name* with a box, a motion model and a blend mode recorded against it. Every
number the model is not allowed to invent has to be derived here instead.

**The trackability gate is the point.** `probe_target()` does not return a
confidence for someone to interpret later — it returns a verdict. A target that
cannot be tracked is rejected here, at tag time, with a reason and a suggestion,
because the alternative is discovering it after a full render. The spike measured
a tight head box holding 28 corner features and losing the character at frame 11
while head-plus-torso held 69 and survived all 90; that is a fact you want on
screen while someone is still drawing the box.

And a high inlier ratio does **not** mean a good track — confidence stayed
0.78-0.99 while a quad sheared into a non-convex ribbon. The verdict here is
built on `quad_is_sane` and on whether the track actually held, never on
confidence alone.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

from brand import clip as clip_mod
from brand import palette as palette_mod

# Smallest edge, in pixels, an asset can have and still survive being composed
# at 1080 on the short edge. A 400px logo blown up to fill a `logo_sting` is
# visibly soft, and nobody notices until it is on a client's feed.
MIN_ASSET_EDGE = 400

# Alpha coverage below this means the file is a cutout rather than a rectangular
# image that happens to carry an alpha channel. Exported PNGs very often have a
# fully opaque alpha channel, so the channel's presence proves nothing.
CUTOUT_COVERAGE = 0.92

# A cutout with almost no transparent pixels is a rectangle with an alpha channel;
# one with almost none opaque is an empty file someone exported by mistake.
MIN_CUTOUT_CONTENT = 0.02

# Corner features inside a target box at the anchor frame, below which the track
# will not survive. MIN_POINTS (12) is where tracking gives up *mid-shot*; this
# is deliberately far above it, because a box that starts near the floor loses
# points immediately as the subject turns. 28 features died at frame 11 in the
# spike; 69 survived 90 frames.
MIN_TARGET_FEATURES = 45

# Fraction of the requested frame range a track must hold to be usable.
MIN_TRACK_SURVIVAL = 0.9

# Mean inlier ratio below which the motion model plainly does not describe the
# surface. This is a FLOOR, not a verdict, and the distinction is the whole
# lesson from the tracking spike: a high ratio proves nothing — 0.78-0.99 was
# measured while a quad sheared into a non-convex ribbon — so passing this check
# means nothing on its own and `quad_is_sane` remains the real test. But a *low*
# ratio is still informative in the one direction it points: at 0.59, two points
# in five disagree with the fit every frame, which is a surface no homography
# describes. The two checks are complementary and neither replaces the other.
MIN_TRACK_CONFIDENCE = 0.70

TARGET_KINDS = ("surface", "subject")
FINISHES = ("matte", "emissive", "glossy")

# Blend mode is DERIVED from finish, never chosen by a model. An emissive
# surface — a lit sign, a phone screen — already emits its own light, so a mark
# on it sits at normal. A matte one is lit by the scene and a mark on it has to
# be multiplied by that lighting or it reads as a sticker.
FINISH_BLEND = {"matte": "multiply", "emissive": "normal", "glossy": "normal"}

# Motion model is DERIVED from kind. A homography has eight degrees of freedom to
# absorb a run cycle's wobble with and uses them to shear the mark off a face; a
# similarity has four. The model should never see the word homography.
KIND_TRACKER = {"surface": "planar", "subject": "rigid"}


@dataclass
class ImageRecord:
    """What is true about one still asset."""

    id: str
    path: Path
    width: int = 0
    height: int = 0
    has_alpha: bool = False
    alpha_coverage: float = 1.0
    is_cutout: bool = False
    accent: str = ""
    problems: list[str] = field(default_factory=list)

    @property
    def aspect(self) -> float:
        return self.width / self.height if self.height else 0.0

    @property
    def orientation(self) -> str:
        if not self.width or not self.height:
            return "unknown"
        if abs(self.aspect - 1.0) < 0.05:
            return "square"
        return "landscape" if self.width > self.height else "portrait"

    @property
    def usable(self) -> bool:
        return not self.problems


@dataclass
class TargetRecord:
    """A trackable region of a clip, recorded by name so a model can reference it.

    This is the record BRANDS.md specifies: `id`, `kind`, `box` per keyframe,
    `frame_range`, `finish`, and `feature_count`. Everything a model would
    otherwise have to invent — the quad, the motion model, the blend mode — is
    derived and stored, so the model gets to say a name and nothing else.
    """

    id: str
    clip: Path
    kind: str = "surface"
    finish: str = "matte"
    # The box as tagged, kept even when the target is rejected — it is what
    # somebody has to enlarge to fix the rejection, so throwing it away would
    # discard the only thing the reason is telling them to change.
    requested: tuple[float, float, float, float] = (0, 0, 0, 0)
    frame_range: tuple[int, int] = (0, 0)
    feature_count: int = 0
    boxes: list[list[list[float]]] = field(default_factory=list)   # per frame, 4x2
    # The frame size `boxes` is measured in. Tracking reads a downscaled copy of
    # the clip, so these are NOT the clip's own pixels, and nothing recorded
    # which pixels they were — a box list is meaningless without the frame it
    # was measured on. `mark.py` divides by it to store quads as fractions.
    frame_size: tuple[int, int] = (0, 0)
    confidence: float = 0.0
    survived: int = 0
    redetects: int = 0
    rejected: str = ""          # empty when usable; otherwise the reason

    @property
    def usable(self) -> bool:
        return not self.rejected

    @property
    def tracker(self) -> str:
        return KIND_TRACKER.get(self.kind, "planar")

    @property
    def blend(self) -> str:
        return FINISH_BLEND.get(self.finish, "multiply")

    @property
    def frames(self) -> int:
        return self.frame_range[1] - self.frame_range[0]


# ── Stills ──────────────────────────────────────────────────────────────────

def describe_image(path: Path, asset_id: str | None = None) -> ImageRecord:
    """Measure a still asset and decide whether it is usable.

    Problems are collected rather than raised. A client folder with one bad
    export should produce a report, not an exception — the whole point of doing
    this at ingest is to hand somebody a list they can act on in one pass.
    """
    path = Path(path)
    record = ImageRecord(id=asset_id or path.stem, path=path)

    try:
        with Image.open(path) as img:
            img = img.convert("RGBA")
            record.width, record.height = img.size
            alpha = np.asarray(img.split()[3], dtype=np.uint8)
            record.accent = palette_mod.from_image(img).accent
    except Exception as exc:
        record.problems.append(f"could not be opened ({type(exc).__name__})")
        return record

    opaque = float((alpha > 200).mean())
    record.alpha_coverage = round(opaque, 4)
    # "Has alpha" means the channel carries information, not that it exists.
    record.has_alpha = bool(alpha.min() < 250)
    record.is_cutout = record.has_alpha and opaque < CUTOUT_COVERAGE

    if min(record.width, record.height) < MIN_ASSET_EDGE:
        record.problems.append(
            f"{record.width}x{record.height} is below the {MIN_ASSET_EDGE}px floor — "
            f"it will be visibly soft when composed at 1080")
    if record.has_alpha and opaque < MIN_CUTOUT_CONTENT:
        record.problems.append(
            f"only {opaque * 100:.1f}% of the image is opaque — is this an empty export?")
    return record


# ── Clips ───────────────────────────────────────────────────────────────────

@dataclass
class ClipRecord:
    """What is true about one moving asset.

    Deliberately the same shape as `ImageRecord` where a caller touches it —
    `usable` and `problems` — because `kit.Asset` reads exactly those two and
    should not have to ask which kind of thing it is holding first. What it adds
    is the pair of numbers a still does not have: how long the footage runs, and
    how fast, which is what `lint` needs to say a beat will outlast its plate.
    """

    id: str
    path: Path
    info: "clip_mod.ClipInfo | None" = None
    problems: list[str] = field(default_factory=list)

    @property
    def width(self) -> int:
        return self.info.width if self.info else 0

    @property
    def height(self) -> int:
        return self.info.height if self.info else 0

    @property
    def duration(self) -> float:
        return self.info.duration if self.info else 0.0

    @property
    def fps(self) -> float:
        return self.info.fps if self.info else 0.0

    @property
    def usable(self) -> bool:
        return self.info is not None and not self.problems


def describe_clip(path: Path, asset_id: str | None = None) -> ClipRecord:
    """Read a clip's header and decide whether it is usable.

    Header only — no frame is decoded here. A kit with twenty clips is loaded
    every time somebody opens a picker, and `describe_image` already sets the
    precedent that ingest measures cheaply at load and does the expensive work
    (`probe_target`) only when asked.
    """
    path = Path(path)
    record = ClipRecord(id=asset_id or path.stem, path=path)
    if not clip_mod.available():
        record.problems.append(
            "no video decoder in this environment (PyAV is not importable) — "
            "clips cannot be composited until it is installed")
        return record
    try:
        record.info = clip_mod.probe(path)
    except clip_mod.ClipError as exc:
        record.problems.append(str(exc))
        return record
    record.problems.extend(clip_mod.problems(record.info))
    return record


def suggest_role(record: ImageRecord) -> str:
    """A first guess at what an asset is for, to be confirmed by a human.

    Deliberately weak and deliberately advisory. The authoritative answer is
    which folder the file sits in — a guess that overrode that would be a second
    source of truth for the same question, and the wrong one.
    """
    if record.is_cutout and record.orientation in ("square", "landscape"):
        return "logo"
    if record.is_cutout:
        return "product"
    return "broll" if record.orientation == "landscape" else "product"


# ── Targets in footage ──────────────────────────────────────────────────────

def _box_to_quad(box: tuple[float, float, float, float]) -> np.ndarray:
    """(l, t, r, b) → 4 corners clockwise from top-left, which is what tracking wants."""
    l, t, r, b = box
    return np.array([[l, t], [r, t], [r, b], [l, b]], dtype=np.float32)


def derive_finish(frame: np.ndarray, box: tuple[float, float, float, float]) -> str:
    """Guess a surface's finish from its pixels. A default, not a verdict.

    Finish decides the blend mode, and getting it wrong is visible rather than
    catastrophic — a mark that sits slightly too bright on a matte box. So this
    is a heuristic that gives a human something to accept or change, which is the
    right shape for a stage BRANDS.md describes as agentic.

    Emissive things are bright *and* flat: a lit sign or a screen has its own
    output and little shading across it. Glossy things are bright *and* wildly
    uneven: a highlight next to a dark reflection. Matte is everything else,
    which is most of the world, and is also the safe default because multiply is
    the blend that fails gracefully.
    """
    l, t, r, b = (int(round(v)) for v in box)
    h, w = frame.shape[:2]
    patch = frame[max(0, t):min(h, b), max(0, l):min(w, r)]
    if patch.size == 0:
        return "matte"

    lum = patch.mean(axis=2) / 255.0
    mean, spread = float(lum.mean()), float(lum.std())
    blown = float((lum > 0.93).mean())

    if mean > 0.62 and spread < 0.16:
        return "emissive"
    if blown > 0.06 and spread > 0.22:
        return "glossy"
    return "matte"


def probe_target(
    clip: Path,
    box: tuple[float, float, float, float],
    *,
    target_id: str,
    kind: str = "surface",
    finish: str | None = None,
    start: int = 0,
    limit: int = 90,
    scale: float = 1.0,
) -> TargetRecord:
    """Tag a region of a clip, verify it can actually be tracked, and record it.

    Returns a `TargetRecord` either way. A rejected target carries the reason and
    a suggestion, because "no" without "try this instead" just moves the guessing
    somewhere else — and the suggestion is usually the same one: make the box
    bigger. Track the biggest rigid region available and place the mark by
    offset; a tight head box holds too few features to survive a turn.
    """
    from brand import tracking

    record = TargetRecord(id=target_id, clip=Path(clip), kind=kind,
                          requested=tuple(float(v) for v in box))
    if kind not in TARGET_KINDS:
        record.rejected = f"unknown kind {kind!r} (must be one of {', '.join(TARGET_KINDS)})"
        return record

    frames, _fps = tracking.read_frames(clip, limit=limit, scale=scale, start=start)
    if not frames:
        record.rejected = "clip decoded to no frames"
        return record

    quad = _box_to_quad(box)
    record.frame_size = (frames[0].shape[1], frames[0].shape[0])
    record.finish = finish if finish in FINISHES else derive_finish(frames[0], box)

    # Clips open on black, on a fade, on a slate. Starting a track there fails
    # instantly and looks like a tracker problem when it is a "nothing here yet"
    # problem — so the anchor is found rather than assumed.
    import cv2
    anchor = tracking.first_trackable_frame(frames, quad)
    gray = cv2.cvtColor(frames[anchor], cv2.COLOR_BGR2GRAY)
    record.feature_count = len(tracking._detect(gray, quad))
    record.frame_range = (start + anchor, start + len(frames))

    if record.feature_count < MIN_TARGET_FEATURES:
        record.rejected = (
            f"only {record.feature_count} trackable features in the box "
            f"(needs {MIN_TARGET_FEATURES}) — enlarge it to take in more texture; "
            f"a tight box loses its lock the moment the subject turns")
        return record

    run = frames[anchor:]
    track = (tracking.track_rigid(run, quad) if record.tracker == "rigid"
             else tracking.track_planar(run, quad))

    record.confidence = round(track.confidence(), 4)
    record.redetects = track.redetects
    record.survived = track.lost_at if track.lost_at is not None else track.frames
    record.boxes = [q.tolist() for q in track.quads]

    if not track.held:
        held = record.survived / max(track.frames, 1)
        if held < MIN_TRACK_SURVIVAL:
            # `degenerate` is the interesting failure: the quad stopped being a
            # plausible plane while the inlier ratio stayed high. That is almost
            # always a planar track pointed at something that is not planar.
            why = ("the quad sheared out of shape — this region is not flat, "
                   "so it wants kind=subject" if track.degenerate
                   else "the track lost its lock")
            record.rejected = (
                f"{why} at frame {record.survived} of {track.frames} "
                f"(confidence was {record.confidence:.2f}, which is why confidence "
                f"is not the check)")
    elif record.confidence < MIN_TRACK_CONFIDENCE:
        # Held all the way through, never degenerated, and still wrong. A track
        # can survive a surface it does not describe by re-fitting a poor model
        # every frame — the quad stays convex and drifts steadily off the thing
        # it was pinned to.
        record.rejected = (
            f"the track held but only {record.confidence:.2f} of tracked points "
            f"agree with the motion each frame (needs {MIN_TRACK_CONFIDENCE:.2f}) — "
            f"this region is deforming rather than moving rigidly, so no single "
            f"{'homography' if record.tracker == 'planar' else 'similarity'} fits it")
    return record


def as_dict(record: TargetRecord, *, with_boxes: bool = False) -> dict:
    """The target as a model would see it — names and words, no geometry.

    `with_boxes` is off by default and that is the whole design. The renderer
    needs the per-frame quads; the model needs to know that `character_head` is a
    subject with a matte finish that lasts 90 frames. Handing it 90 sets of four
    coordinates invites it to start editing them.
    """
    out = {
        "id": record.id,
        "kind": record.kind,
        "finish": record.finish,
        "frames": record.frames,
        "feature_count": record.feature_count,
        "usable": record.usable,
    }
    if record.rejected:
        out["rejected"] = record.rejected
    if with_boxes:
        out["boxes"] = record.boxes
        out["tracker"] = record.tracker
        out["blend"] = record.blend
    return out
