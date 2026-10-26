"""A brand's mark, stuck to something moving in the client's own footage.

Phase 1b proved the tracking to ~1px against ground truth and Phase 3 recorded
what a target is. Neither of them put a mark in a video: `tracking.py` wants four
pixel coordinates and `ingest.probe_target` hands back a verdict nobody stored.
This module is the missing middle — the resolver from a name in a document to a
quad on a frame — and every decision in it exists to keep the numbers away from
the document.

    {"mark": {"asset": "brand:logo_primary", "target": "van_side", "placement": "on"}}

Nothing numeric, which is the contract BRANDS.md sets for this surface. Four
things are derived and none of them is a choice:

| Derived | From |
|---|---|
| the quad, per frame | the tracked target |
| the motion model | the target's `kind` — surface -> planar, subject -> rigid |
| the blend mode | the target's `finish` — matte multiplies, emissive pastes |
| opacity, feather, grain | constants here, for the same reason `BACKDROP_SCRIM` is one |

### One narrowing from the sketch, and it removes a way to be wrong

BRANDS.md's model-facing contract writes the clip into the object:
`{"attach": …, "to": …, "clip": "broll_02"}`. A beat has exactly one piece of
footage — its backdrop — and a mark tracked in a clip that is not the one on
screen is a mark composited onto a plate it was never measured against. So the
clip is the beat's own backdrop and the document does not name it twice. Same
class of change as `canvas` becoming `ratio`: strictly narrower, and what it
removes is a disagreement rather than a capability.

### Two files per clip, and which is which is the whole storage design

A **target is authored**: somebody drew a box on a frame and said what it is.
That belongs to the clip, so it is a sidecar next to it — `kitchen.mp4` gets
`kitchen.mp4.targets.json`, exactly as an F5 reference wav gets its `.txt` in the
Studio lane. Move the clip and its targets go with it; delete it and they go
too. Putting the list in `brand.json` would be the second source of truth that
kit.py already refuses for assets, arriving one level down.

A **track is derived**: hundreds of quads nobody typed. That is a cache, keyed by
what it was computed from — the clip's size and mtime, the box, the kind, the
range — and it lives in `.tracks/` beside the footage the way `.thumbs/` lives
beside a preset category. Delete it and it comes back. Change the clip and the
key stops matching, which is the same cache-busting argument `Job._hash` makes:
the fault to design against is being served the old answer for the new input.

The verdict travels in the **sidecar**, not the cache, and that is deliberate.
`lint` has to be able to say "this target was rejected" on every keystroke, and
tracking ninety frames to answer is not a thing a linter may do. Tagging is when
the tracking happens; everything afterwards reads what tagging wrote.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

from brand import ingest

# Where a mark may sit relative to its target, as (scale, (dx, dy)) — the scale
# is a fraction of the target's own width and the offsets are in target widths
# and heights, so "just above the head" is the same instruction whether the head
# is 60px or 600px across. A closed vocabulary for the same reason `BG_MOTIONS`
# is one: an offset in pixels is a number a model would have to invent and a
# person would have to re-invent at every ratio.
PLACEMENTS: dict[str, tuple[float, tuple[float, float]]] = {
    "on":     (0.62, (0.0, 0.0)),
    "above":  (0.44, (0.0, -0.72)),
    "beside": (0.40, (0.78, 0.0)),
}
DEFAULT_PLACEMENT = "on"

# How far an operator may nudge a mark off its placement, in target widths, and
# how far they may resize it. **Not a field a model writes** — `author.py` drops
# both from a revision, the same way `locked` is a person's word and not the
# model's. A drift correction is somebody looking at the frame saying "down a
# bit", and the bounds exist so that a stuck arrow key cannot walk the mark off
# the shot and into a document that renders a logo nobody can find.
MAX_NUDGE = 1.5
MIN_SCALE, MAX_SCALE = 0.2, 2.5

# Compositing constants, fixed here rather than exposed. The scrim is the
# precedent: a dial whose only use is producing a worse frame does not belong in
# a schema. Feather is in pixels of the rendered frame — a crisp warp edge over
# compressed footage is the single most obvious tell that something was pasted
# on — and the grain matches the plate's own noise floor.
MARK_OPACITY = 0.92
MARK_FEATHER = 2
MARK_GRAIN = 0.004

# Longest edge the tracker sees. Tracking is the expensive half of tagging and
# LK does not get better on more pixels; quads come back as fractions of the
# frame, so the scale cancels out entirely and this is a speed knob with no
# effect on the result. 960 keeps a 4K plate honest at a fraction of the cost.
TRACK_EDGE = 960

# Frames a tag tracks by default. Six seconds at 30fps — `formats.pace` clamps a
# beat to 6.0s at the longest, so a target that holds this long can cover any
# beat the format layer will ever produce. Longer is allowed and is what a
# document asks for when a clip runs under several beats.
TRACK_FRAMES = 180

SIDECAR_SUFFIX = ".targets.json"
CACHE_DIR = ".tracks"


class MarkError(ValueError):
    """A mark that cannot be resolved as written."""


@dataclass(frozen=True)
class Target:
    """One tagged region of one clip. Authored, plus the verdict it was given.

    `box` is in **fractions of the source frame**, not pixels, and that is what
    makes a tag survive everything that happens to the pixels afterwards: the
    tracker reads a downscaled copy, the renderer decodes at a preview size and
    again at full size, and the same four numbers describe the same region in
    all three. It is the units the layout-parity check already argues for, one
    layer down.
    """

    id: str
    kind: str = "surface"
    finish: str = "matte"
    box: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    start: int = 0                 # source frame the tag was drawn on
    frames: int = TRACK_FRAMES     # how many frames were asked for
    # The verdict, recorded when the tag was made. A rejected target keeps its
    # box: the reason is almost always "make it bigger", and throwing the box
    # away would discard the only thing that advice applies to.
    rejected: str = ""
    feature_count: int = 0
    confidence: float = 0.0
    tracked: int = 0               # frames the track actually held for
    first: int = 0                 # source frame the track begins on
    fps: float = 0.0

    @property
    def usable(self) -> bool:
        return not self.rejected

    @property
    def tracker(self) -> str:
        return ingest.KIND_TRACKER.get(self.kind, "planar")

    @property
    def blend(self) -> str:
        return ingest.FINISH_BLEND.get(self.finish, "multiply")

    @property
    def seconds(self) -> float:
        """How long the track covers, from its first frame. What a beat is checked against."""
        return self.tracked / self.fps if self.fps else 0.0

    @property
    def starts_at(self) -> float:
        """When in the clip the track begins, in seconds.

        Rarely zero and never ignorable: `first_trackable_frame` walks past a
        fade-in, so a mark on a clip that opens on black has nothing to sit on
        for the first few tenths of a second.
        """
        return self.first / self.fps if self.fps else 0.0

    def to_dict(self) -> dict:
        out = {
            "id": self.id,
            "kind": self.kind,
            "finish": self.finish,
            "box": [round(v, 5) for v in self.box],
            "start": self.start,
            "frames": self.frames,
            "feature_count": self.feature_count,
            "confidence": round(self.confidence, 4),
            "tracked": self.tracked,
            "first": self.first,
            "fps": round(self.fps, 3),
        }
        if self.rejected:
            out["rejected"] = self.rejected
        return out


def describe(target: Target) -> dict:
    """One target as a picker draws it: the tag, plus what is derived from it.

    The **only** shape a UI sees, called by both the kit endpoint and the job
    state. They answered with two different shapes at first — `to_dict()` from
    one and a hand-built dict from the other — and the one missing `usable`
    silently greyed out every target in the loupe, including the three that had
    tracked perfectly. Same lesson as `templates.draws()` having exactly three
    readers: a second copy of a derivation is a disagreement waiting for a
    caller.
    """
    return {
        **target.to_dict(),
        # Always present, unlike in `to_dict`, where an empty reason is left out
        # because storage should not carry blanks. A picker is the opposite case:
        # a key that is sometimes absent is a key every caller has to guard.
        "rejected": target.rejected,
        "usable": target.usable,
        "seconds": round(target.seconds, 2),
        "starts_at": round(target.starts_at, 2),
        "blend": target.blend,
        "tracker": target.tracker,
    }


def _target_from_dict(raw: dict) -> Target | None:
    if not isinstance(raw, dict) or not str(raw.get("id") or "").strip():
        return None
    box = raw.get("box")
    if not isinstance(box, (list, tuple)) or len(box) != 4:
        return None
    try:
        l, t, r, b = (float(v) for v in box)
    except (TypeError, ValueError):
        return None
    kind = raw.get("kind")
    finish = raw.get("finish")
    return Target(
        id=str(raw["id"]).strip(),
        kind=kind if kind in ingest.TARGET_KINDS else "surface",
        finish=finish if finish in ingest.FINISHES else "matte",
        box=(l, t, r, b),
        start=int(raw.get("start") or 0),
        frames=int(raw.get("frames") or TRACK_FRAMES),
        rejected=str(raw.get("rejected") or ""),
        feature_count=int(raw.get("feature_count") or 0),
        confidence=float(raw.get("confidence") or 0.0),
        tracked=int(raw.get("tracked") or 0),
        first=int(raw.get("first") or 0),
        fps=float(raw.get("fps") or 0.0),
    )


# ── The sidecar ─────────────────────────────────────────────────────────────

def sidecar(clip_path: Path | str) -> Path:
    """Where one clip's targets live. Beside the clip, named after it."""
    clip_path = Path(clip_path)
    return clip_path.with_suffix(clip_path.suffix + SIDECAR_SUFFIX)


def targets(clip_path: Path | str) -> list[Target]:
    """Every target tagged against one clip. Empty when there is no sidecar.

    A missing sidecar is the normal state of a clip nobody has tagged, so it is
    not a problem and does not produce one. A *malformed* one is skipped
    entry by entry rather than taken down whole: one bad hand edit should not
    lose the other four targets somebody spent an afternoon on.
    """
    path = sidecar(clip_path)
    if not path.exists():
        return []
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    raw = doc.get("targets") if isinstance(doc, dict) else doc
    if not isinstance(raw, list):
        return []
    out = []
    for entry in raw:
        target = _target_from_dict(entry)
        if target is not None:
            out.append(target)
    return out


def find(clip_path: Path | str, target_id: str) -> Target | None:
    return next((t for t in targets(clip_path) if t.id == target_id), None)


def write_targets(clip_path: Path | str, entries: list[Target]) -> Path:
    """Replace one clip's sidecar. The only writer, so the shape stays one shape."""
    path = sidecar(clip_path)
    path.write_text(json.dumps(
        {"clip": Path(clip_path).name,
         "targets": [t.to_dict() for t in entries]}, indent=2), encoding="utf-8")
    return path


def store(clip_path: Path | str, target: Target) -> Target:
    """Add or replace one target in a clip's sidecar, keeping the rest."""
    kept = [t for t in targets(clip_path) if t.id != target.id]
    write_targets(clip_path, kept + [target])
    return target


def remove(clip_path: Path | str, target_id: str) -> bool:
    """Forget a target and its cached track. Returns whether there was one."""
    kept = [t for t in targets(clip_path) if t.id != target_id]
    if len(kept) == len(targets(clip_path)):
        return False
    write_targets(clip_path, kept)
    for stale in _cache_dir(clip_path).glob(f"{Path(clip_path).stem}-{target_id}-*.json"):
        stale.unlink(missing_ok=True)
    return True


# ── The cache ───────────────────────────────────────────────────────────────

def _cache_dir(clip_path: Path | str) -> Path:
    return Path(clip_path).parent / CACHE_DIR


def _key(clip_path: Path, target: Target) -> str:
    """What this track was computed from, hashed.

    The clip's size and mtime are in it for the reason `Job._hash` covers the
    document header: re-encode the plate and the quads describe a video that no
    longer exists, while every id still matches. A cache that cannot tell is a
    cache that serves the old answer to the new question.
    """
    try:
        stat = clip_path.stat()
        stamp = f"{stat.st_size}:{int(stat.st_mtime)}"
    except OSError:
        stamp = "0:0"
    payload = "|".join([
        stamp, target.id, target.kind,
        ",".join(f"{v:.5f}" for v in target.box),
        str(target.start), str(target.frames),
    ])
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:12]


def _cache_path(clip_path: Path, target: Target) -> Path:
    return _cache_dir(clip_path) / f"{clip_path.stem}-{target.id}-{_key(clip_path, target)}.json"


@dataclass
class Track:
    """A solved target: one quad per frame, in fractions of the source frame."""

    target: Target
    quads: list[list[list[float]]] = field(default_factory=list)
    first: int = 0           # source frame index quads[0] describes
    fps: float = 0.0

    @property
    def frames(self) -> int:
        return len(self.quads)

    def quad_at(self, source_frame: int) -> np.ndarray | None:
        """The quad on a given source frame, or None outside the tracked range.

        **None rather than the nearest quad, on purpose.** Holding the first
        quad before the track begins would pin a mark to a position the surface
        has not reached yet, over footage that is visibly moving underneath it —
        the same class of lie as looping a clip that ran out. Outside the range
        the mark is simply not drawn, and `lint` says how much of the beat that
        costs before anybody renders.
        """
        if not self.quads:
            return None
        index = int(source_frame) - self.first
        if index < 0 or index >= len(self.quads):
            return None
        return np.asarray(self.quads[index], dtype=np.float32)


def _load_cache(path: Path, target: Target) -> Track | None:
    if not path.exists():
        return None
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    quads = doc.get("quads")
    if not isinstance(quads, list) or not quads:
        return None
    return Track(target=target, quads=quads,
                 first=int(doc.get("first") or 0), fps=float(doc.get("fps") or 0.0))


def _sweep_cache(clip_path: Path, target_id: str, keep: Path) -> None:
    """Drop the tracks this target used to have, now that it has a new one.

    Re-tagging the same name with a different box writes a new key and leaves the
    old file behind forever — one per correction, in a client's asset folder.
    Swept *after* the new file is written, never before, for the reason
    `Job.gallery` records: sweeping first opens a window where something is still
    reading a file that no longer exists.
    """
    for stale in _cache_dir(clip_path).glob(f"{clip_path.stem}-{target_id}-*.json"):
        if stale.name != keep.name:
            stale.unlink(missing_ok=True)


def _save_cache(path: Path, track: Track) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "target": track.target.id,
        "first": track.first,
        "fps": track.fps,
        "quads": [[[round(v, 5) for v in point] for point in quad] for quad in track.quads],
    }), encoding="utf-8")


def solve(clip_path: Path | str, target: Target, *, refresh: bool = False) -> Track:
    """The per-frame quads for one target, from cache or by tracking.

    The only place tracking is run outside `tag()`, and it exists because a cache
    is allowed to be missing: somebody cleaned `.tracks/`, or the clip was
    re-encoded and the key stopped matching. A rejected target still solves —
    the quads are real up to the point the track failed — because refusing to
    return them would leave a UI unable to *show* somebody why their tag was
    rejected.
    """
    clip_path = Path(clip_path)
    path = _cache_path(clip_path, target)
    if not refresh:
        cached = _load_cache(path, target)
        if cached is not None:
            return cached

    record, size, fps = _probe(clip_path, target)
    track = Track(target=target,
                  quads=_normalise(record.boxes, size),
                  first=record.frame_range[0], fps=fps)
    if track.quads:
        _save_cache(path, track)
    return track


def _probe(clip_path: Path, target: Target) -> tuple[ingest.TargetRecord, tuple[int, int], float]:
    """Run the trackability gate over one tag. Pixels in, verdict and quads out."""
    from brand import clip as clip_mod

    info = clip_mod.probe(clip_path)
    if not info.width or not info.height:
        raise MarkError(f"{clip_path.name} has no frame size in its header")
    scale = min(1.0, TRACK_EDGE / max(info.width, info.height))
    l, t, r, b = target.box
    box = (l * info.width * scale, t * info.height * scale,
           r * info.width * scale, b * info.height * scale)

    record = ingest.probe_target(
        clip_path, box, target_id=target.id, kind=target.kind,
        finish=target.finish, start=target.start, limit=target.frames, scale=scale)
    return record, record.frame_size or (1, 1), info.fps


def _normalise(boxes: list, size: tuple[int, int]) -> list[list[list[float]]]:
    """Pixel quads at the tracking scale -> fractions of the source frame."""
    w, h = (size[0] or 1), (size[1] or 1)
    return [[[float(x) / w, float(y) / h] for x, y in quad] for quad in boxes]


def tag(clip_path: Path | str, box: tuple[float, float, float, float], *,
        target_id: str, kind: str = "surface", finish: str | None = None,
        start: int = 0, frames: int = TRACK_FRAMES) -> Target:
    """Tag a region of a clip, track it, and write down both halves.

    This is the expensive call and the only one that has to be: everything after
    it reads what it wrote. The verdict lands in the sidecar so the linter can
    refuse a rejected target without decoding anything, and the quads land in the
    cache so the renderer can composite without tracking anything.

    A rejection is stored rather than raised. `probe_target` already answers with
    a reason and a suggestion, and a tag somebody can see and enlarge is more use
    than an exception that leaves nothing behind to enlarge.
    """
    clip_path = Path(clip_path)
    # Held to a rule since Phase 7b, when a person typing into a box became the
    # ordinary way a name arrives. Here rather than in the router so a script
    # tagging a clip gets the same refusal as the browser.
    target_id = check_target_id(target_id)
    if kind not in ingest.TARGET_KINDS:
        raise MarkError(f"unknown target kind {kind!r} "
                        f"(one of {', '.join(ingest.TARGET_KINDS)})")
    l, t, r, b = (float(v) for v in box)
    if not (0.0 <= l < r <= 1.0 and 0.0 <= t < b <= 1.0):
        raise MarkError(f"box {box} is not a left/top/right/bottom rectangle in "
                        f"fractions of the frame")

    draft = Target(id=target_id, kind=kind, finish=finish or "matte",
                   box=(l, t, r, b), start=int(start), frames=int(frames))
    record, size, fps = _probe(clip_path, draft)

    solved = Target(
        id=target_id, kind=kind, finish=record.finish, box=(l, t, r, b),
        start=int(start), frames=int(frames), rejected=record.rejected,
        feature_count=record.feature_count, confidence=record.confidence,
        tracked=record.survived, first=record.frame_range[0], fps=fps,
    )
    track = Track(target=solved, quads=_normalise(record.boxes, size),
                  first=record.frame_range[0], fps=fps)
    if track.quads:
        path = _cache_path(clip_path, solved)
        _save_cache(path, track)
        _sweep_cache(clip_path, target_id, path)
    return store(clip_path, solved)


# ── Placement ───────────────────────────────────────────────────────────────

_UNIT = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]], dtype=np.float32)


def place(quad: np.ndarray, logo_size: tuple[int, int], scale: float,
          offset: tuple[float, float]) -> np.ndarray:
    """Where a logo of this shape sits on this tracked quad.

    Solved **in the target's own plane** rather than on the screen, which is what
    `tracking.badge_quad` does and is the one thing it cannot do: it builds the
    placement from the quad's mean edge vectors, so on a surface turning away
    from camera it produces a parallelogram sitting on a trapezoid — a mark that
    is correctly positioned and visibly not on the wall. Mapping a rectangle
    through the same homography the surface has keeps the perspective it has.

    The logo's aspect is corrected by the quad's *apparent* aspect, since nothing
    here knows the surface's real-world proportions. For a subject — a similarity
    transform, four degrees of freedom — the correction is exact and this reduces
    to what `badge_quad` would have returned.
    """
    quad = np.asarray(quad, dtype=np.float32).reshape(4, 2)
    edges = np.roll(quad, -1, axis=0) - quad
    bw = (np.linalg.norm(edges[0]) + np.linalg.norm(edges[2])) / 2.0
    bh = (np.linalg.norm(edges[1]) + np.linalg.norm(edges[3])) / 2.0
    if bw < 1e-3 or bh < 1e-3:
        return quad

    lw, lh = max(1, logo_size[0]), max(1, logo_size[1])
    # Width in unit-square terms is the scale directly; the height then carries
    # both the logo's aspect and the squash the surface applies to it.
    u = float(scale)
    v = u * (lh / lw) * (bw / bh)
    cx, cy = 0.5 + offset[0], 0.5 + offset[1]
    rect = np.array([[cx - u / 2, cy - v / 2], [cx + u / 2, cy - v / 2],
                     [cx + u / 2, cy + v / 2], [cx - u / 2, cy + v / 2]], dtype=np.float32)

    import cv2
    H = cv2.getPerspectiveTransform(_UNIT, quad)
    return cv2.perspectiveTransform(rect.reshape(-1, 1, 2), H).reshape(4, 2).astype(np.float32)


def clamp_nudge(offset: tuple[float, float] | None,
                scale: float | None) -> tuple[tuple[float, float], float, bool]:
    """An operator's drift correction, held inside what a correction may be.

    Returns the bounded pair, the bounded scale, and whether anything moved — the
    last one because a loader that silently corrects a number owes a repair line
    for it, and a caller that guesses whether one is due gets it wrong.
    """
    dx, dy = offset or (0.0, 0.0)
    out_x = max(-MAX_NUDGE, min(MAX_NUDGE, float(dx)))
    out_y = max(-MAX_NUDGE, min(MAX_NUDGE, float(dy)))
    out_scale = max(MIN_SCALE, min(MAX_SCALE, float(scale if scale else 1.0)))
    moved = (abs(out_x - float(dx)) > 1e-9 or abs(out_y - float(dy)) > 1e-9
             or abs(out_scale - float(scale if scale else 1.0)) > 1e-9)
    return (out_x, out_y), out_scale, moved


def geometry(placement: str, offset: tuple[float, float] | None,
             scale: float | None) -> tuple[float, tuple[float, float]]:
    """The placement's (scale, offset), with an operator's nudge folded in.

    The nudge is *relative*: `scale` multiplies what the placement chose and the
    offset adds to it. That is what makes a drift correction survive a change of
    placement — somebody who nudged a badge 0.1 to the left and then moved it
    from `on` to `above` still means 0.1 to the left.
    """
    base_scale, base_offset = PLACEMENTS.get(placement, PLACEMENTS[DEFAULT_PLACEMENT])
    (dx, dy), factor, _ = clamp_nudge(offset, scale)
    return base_scale * factor, (base_offset[0] + dx, base_offset[1] + dy)


# ── Compositing ─────────────────────────────────────────────────────────────

def stamp(frame: Image.Image, logo: Image.Image, quad: np.ndarray, *,
          blend: str = "multiply", opacity: float = MARK_OPACITY,
          feather: int = MARK_FEATHER, grain: float = MARK_GRAIN) -> Image.Image:
    """Warp `logo` onto `quad` in a canvas-sized RGBA frame.

    Hands the actual blending to `tracking.composite`, which is the code the
    spike measured and the review page was judged on. It works in three channels
    and this lane composites in four, so the round trip through RGB is the cost
    of not having a second compositor — and a second one is how the thing that
    was verified stops being the thing that ships. Channel order is irrelevant to
    every operation in there (it is per-pixel arithmetic), so RGB goes through
    the BGR parameter unharmed.

    **Only the mark's own corner of the frame goes through it.** `composite`
    warps to the size of whatever it is handed, feathers that whole alpha channel
    and draws grain across all of it — which is right for the spike, where the
    frame *was* the plate, and costs the same whether the mark covers the frame
    or two percent of it. Measured at 1080x1920: 287ms a frame over the full
    frame against a beat that costs 92ms to draw without one. Cropping to the
    quad's bounding box first makes the cost proportional to the mark, which is
    what it should have been, and the arithmetic is unchanged — the quad is
    translated into the crop and the result is pasted back.
    """
    from brand import tracking

    quad = np.asarray(quad, dtype=np.float32).reshape(4, 2)
    width, height = frame.size
    # The feather blurs outward, so the box has to carry its radius with it or
    # the softened edge is cut off square — which is the one thing feathering
    # exists to avoid.
    pad = max(2, feather * 3)
    left = max(0, int(np.floor(quad[:, 0].min())) - pad)
    top = max(0, int(np.floor(quad[:, 1].min())) - pad)
    right = min(width, int(np.ceil(quad[:, 0].max())) + pad)
    bottom = min(height, int(np.ceil(quad[:, 1].max())) + pad)
    if right <= left or bottom <= top:
        return frame                              # entirely off frame: nothing to draw

    window = frame.crop((left, top, right, bottom))
    plate = np.asarray(window.convert("RGB"), dtype=np.uint8)
    mark = np.asarray(logo.convert("RGBA"), dtype=np.uint8)
    out = tracking.composite(plate, mark, quad - [left, top],
                             mode=blend, opacity=opacity, feather=feather, grain=grain)

    stamped = frame.copy()
    stamped.paste(Image.fromarray(out, "RGB"), (left, top))
    return stamped


@dataclass
class Plan:
    """Everything the renderer needs to draw one beat's mark, resolved once.

    Built per beat instance, like the beat template and the decoder, and for the
    same reason: it holds the solved track, which is a disk read and possibly a
    ninety-frame tracking run.
    """

    logo: Image.Image
    track: Track
    scale: float
    offset: tuple[float, float]
    blend: str

    def quad_for(self, source_frame: int, project) -> np.ndarray | None:
        """The mark's corners on the rendered frame, or None if it is not on screen.

        `project` maps a point in fractions of the *source* frame to canvas
        pixels — `clip.Decoder.project`. It is passed in rather than computed
        because the decoder is the only thing that knows how the footage was
        fitted and cropped, and a second copy of that arithmetic is how a mark
        ends up half a crop away from the surface it was tracked on.
        """
        quad = self.track.quad_at(source_frame)
        if quad is None:
            return None
        return place(project(quad), self.logo.size, self.scale, self.offset)


# ── Tagging in the browser (Phase 7b) ───────────────────────────────────────
# Phase 7 tagged through an endpoint and a script: somebody who already knew the
# box typed four fractions. A person with a new client kit needs to *see* a
# frame, drag a box over it, and see whether the track held. Three pieces, and
# each of them is the renderer's own arithmetic rather than a second copy of it.

# The long edge of the frame a tagger draws on. The box is sent back as
# fractions, so this decides only how sharp the picture is, never where the box
# lands.
STILL_EDGE = 720
# The strip that shows a track holding: this many frames across its range.
STRIP_FRAMES = 6
STRIP_EDGE = 260

# What a target id may be. It is written into documents (`"target": "van_side"`)
# and into cache file names (`kitchen-van_side-<key>.json`), so it is held to
# the same kind of rule a format slug is: case and surrounding space are
# normalised, anything else is refused rather than guessed at.
TARGET_ID_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789_-"
MAX_TARGET_ID = 40


def check_target_id(value) -> str:
    """A target name as it will be stored, or `MarkError` saying why not.

    Same line as `formats.check_slug`: `" Van_Side "` could only ever have meant
    `van_side`, so it is repaired; `van side` could be `van_side` or `van-side`,
    so the tagger says which. Refused rather than repaired because the name ends
    up in a document an operator will read, and a silently rewritten name is a
    name they did not type.
    """
    name = str(value or "").strip().lower()
    if not name:
        raise MarkError("a target needs a name")
    if len(name) > MAX_TARGET_ID:
        raise MarkError(f"{name!r} is longer than {MAX_TARGET_ID} characters")
    bad = sorted({c for c in name if c not in TARGET_ID_CHARS})
    if bad or not name[0].isalnum():
        raise MarkError(f"{name!r} is not a usable name — lowercase letters, digits, '_' and "
                        f"'-', starting with a letter or digit, as in 'van_side'")
    return name


def _still_size(info, max_edge: int) -> tuple[int, int]:
    w, h = info.width or 640, info.height or 360
    scale = min(1.0, max_edge / max(w, h))
    return max(1, round(w * scale)), max(1, round(h * scale))


def still(clip_path: Path | str, frame: int, *, max_edge: int = STILL_EDGE) -> tuple[Image.Image, int]:
    """One frame of a clip to draw a box on, and **which frame it actually is**.

    The second value is the load-bearing one. A tag is recorded against a source
    frame index (`Target.start`), and the obvious way to get it — the index the
    UI asked for — is the clock, which CLAUDE.md records as the trap in this
    exact module: `round(t * fps)` and the frame the decoder drew agree almost
    always and part near a frame boundary. So the index comes back from
    `Decoder.shown_time`, and the tagger sends *that* as the tag's start. The box
    is then drawn on the frame the track begins from, not on its neighbour.
    """
    from brand import clip as clip_mod

    info = clip_mod.probe(clip_path)
    fps = info.fps or 30.0
    last = max(0, int(round(info.duration * fps)) - 1)
    wanted = max(0, min(int(frame), last))
    dec = clip_mod.Decoder(info, _still_size(info, max_edge), fit="cover")
    try:
        image = dec.frame_at(wanted / fps).convert("RGB")
        shown = int(round(dec.shown_time * fps))
    finally:
        dec.close()
    return image, shown


def track_strip(clip_path: Path | str, target: Target, *, count: int = STRIP_FRAMES,
                edge: int = STRIP_EDGE) -> Image.Image:
    """The solved track drawn over frames across its range — does it stick?

    What a tagger needs after the verdict, and what the verdict cannot say: a
    target can pass every gate and still be tracking the wrong thing (the
    `quad_is_sane` trap — a confident fit to the wrong surface stays convex).
    Six frames with the quad outlined on each is the cheapest way for a person to
    see that before a beat is built on it.

    Quads are drawn at the frame **the decoder drew**, looked up through
    `Track.quad_at(shown frame)` — the same indexing the renderer uses — so the
    strip cannot look right while the render is a frame out. A rejected target
    still gets a strip, up to where its track failed, because the strip is the
    explanation of the rejection.
    """
    from PIL import ImageDraw

    from brand import clip as clip_mod
    from brand import draw

    clip_path = Path(clip_path)
    track = solve(clip_path, target)
    info = clip_mod.probe(clip_path)
    fps = info.fps or track.fps or 30.0
    size = _still_size(info, edge)
    span = max(1, track.frames)
    picks = sorted({track.first + round(i * (span - 1) / max(1, count - 1))
                    for i in range(count)}) if track.frames else [target.start]

    pad, label = 6, 22
    sheet = Image.new("RGB", (len(picks) * (size[0] + pad) + pad, size[1] + label + 2 * pad),
                      (16, 16, 18))
    d = ImageDraw.Draw(sheet)
    font = draw.load_font(14, "regular")
    colour = (80, 220, 140) if target.usable else (245, 166, 35)
    dec = clip_mod.Decoder(info, size, fit="cover")
    try:
        for index, frame_index in enumerate(picks):
            tile = dec.frame_at(frame_index / fps).convert("RGB")
            shown = int(round(dec.shown_time * fps))
            quad = track.quad_at(shown)
            td = ImageDraw.Draw(tile)
            if quad is not None:
                points = [(float(x) * size[0], float(y) * size[1]) for x, y in quad]
                td.line(points + [points[0]], fill=colour, width=3)
            else:
                td.text((8, 8), "no track here", font=font, fill=(245, 166, 35))
            x = pad + index * (size[0] + pad)
            sheet.paste(tile, (x, pad))
            d.text((x, pad + size[1] + 4), f"frame {shown}  {shown / fps:.2f}s",
                   font=font, fill=(170, 172, 182))
    finally:
        dec.close()
    return sheet
