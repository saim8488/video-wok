"""The client's own footage, as it is, with an image stuck to something in it.

Every other output of this lane is a *timeline*: beats, templates, a scrim over
the footage so type reads on it, each beat 1.35-6s and each one starting its clip
from the top. Somebody asking "put the logo on the cake in this video" wants none
of that — they want their video back, full length, untouched except for the
image riding on the cake. So this is not a template and not a beat. It is the
match-move half of Phase 7 run over a whole clip, with nothing drawn on top.

    outputs/<id>/overlay.json   what was asked: clip, image, object, placement, boxes
    outputs/<id>/track.json     the solved tracks, one quad per frame (derived)
    outputs/<id>/shots.json     where the clip cuts (derived)
    outputs/<id>/overlay.mp4    the render

**The box is a person's, always.** The prompt in Home names the clip, the image
and the object in words; it never draws the box. A wrong box is not an error
anything could report — it is an image sliding off the thing the person meant,
in a file that rendered fine — so the box comes from somebody looking at the
frame, which is the line BRANDS.md draws for every coordinate in this lane.

### One box per shot

The first real clip this ran on cut from a close shot of a car to a wide shot
of the ramp at 2.3s, where the car is a speck somewhere else in the frame. A box
tracks inside one shot and no further: across a cut the object is in a new place
at a new size, and a tracker that survives a cut has latched onto whatever
happened to sit where the object used to be. So the clip's cuts are measured
once (`extract.measure`, Phase 8's detector, held to ground truth at 30 and 15fps)
and every track is **bounded by its shot**: it runs forwards and backwards from
the box and stops at the cut, never past it. A person boxes the object once in
every shot they want it in; a new box in a shot replaces that shot's old one.

### Why this does not use `mark.tag`

`mark.tag` tracks *forward* from the frame the box was drawn on, for at most
`TRACK_FRAMES` (one beat's worth), into a list held in memory. A whole clip
needs three things it does not do: tracking **backwards** too, so a box drawn
at 0:04 where the cake is clearest still covers 0:00-0:04; frames decoded **on
demand** rather than all at once, because a minute of 960px BGR is 2.8GB; and
coverage reported as a span of the clip rather than a pass/fail. The trackers
themselves (`tracking.track_planar`/`track_rigid`), the trackability floor
(`ingest.MIN_TARGET_FEATURES`), placement (`mark.place`/`mark.geometry`) and the
compositor (`mark.stamp`) are the Phase 7 ones, unchanged — a second copy of any
of them is how the thing that was verified stops being the thing that ships.

### One decoder, on purpose

Tracking, the stills the box is drawn on and the render all read frames through
OpenCV, never PyAV. Two reasons. A frame index means the same frame to all three
only if one decoder answers it — the clock-versus-decoder trap CLAUDE.md records
for match-move, arriving between two libraries instead of two clocks. And OpenCV
applies a phone video's rotation flag while PyAV hands back the stored, sideways
picture: a box drawn on one and tracked on the other would be a quarter-turn out.
The cut detector is the one exception: it reads PyAV at 64px, which is safe
because it reports *when* and not *where*, and its times are turned into frame
indices once, here.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

from config import FFMPEG_EXE, OUTPUTS_DIR

from brand import ingest
from brand import mark as mark_mod

OVERLAY_FILE = "overlay.json"
TRACK_FILE = "track.json"
SHOTS_FILE = "shots.json"
RESULT_FILE = "overlay.mp4"
POSTER_FILE = "poster.jpg"

# `on`, `above` and `beside` are `mark.PLACEMENTS` — a logo-shaped mark placed
# relative to the object. `fill` is the one this tool adds: the image warped onto
# the whole tracked box, which is what "replace what is on that screen" means and
# what no beat ever needed.
PLACEMENTS = tuple(mark_mod.PLACEMENTS) + ("fill",)
# `normal` pastes the image as it is; `multiply` lets the object's own shading
# through, so it reads as printed on. Not derived from the surface's finish as a
# beat's mark is: a person putting a picture on a dark object and getting
# multiply sees nothing at all, and "my image is invisible" is not a default.
BLENDS = ("normal", "multiply")
KINDS = ingest.TARGET_KINDS

# Over this many frames before a track ends mid-shot the image fades out rather
# than vanishing. A hard cut-out reads as a glitch; a fade reads as a choice. At
# a CUT there is no fade: the picture changes completely on that frame anyway,
# and a fade there would dim the image on the last frames of a good track.
FADE_FRAMES = 8
# Longest edge of the image after loading. It is warped into a box a fraction of
# the frame, so a 4000px logo only costs warp time.
MAX_IMAGE_EDGE = 1600
# The still a box is drawn on, and the placement preview.
STILL_EDGE = 720
# The feature floor a person may override, as a multiple of the tracker's own
# minimum. `ingest.MIN_TARGET_FEATURES` (45) is the lane's floor and stays it: it
# was set on a tight head box that held 28 features and died at frame 11. But a
# rigid object at night — the tesla clip this was built on — held 30 features
# for 1.6s, solidly, through a drift and smoke. So between this and 45 the box
# is refused *with an offer*, and "Track it anyway" is the person's decision,
# flagged in the verdict. Below it, the tracker gives up mid-shot by design.
FORCE_FLOOR_FACTOR = 2
# Cut kinds that end a shot. A fade or a dip blends two shots for a few frames;
# the track stops at the boundary's middle frame either way.
SHOT_BOUNDARIES = ("cut", "fade", "dip_to_black", "dip_to_white",
                   "whip_left", "whip_right", "push_up", "push_down")


class OverlayError(ValueError):
    """A request that cannot be met as written."""


# ── The document ─────────────────────────────────────────────────────────────

@dataclass
class Overlay:
    id: str
    dir: Path
    doc: dict = field(default_factory=dict)

    @property
    def brand(self) -> str:
        return self.doc.get("brand") or ""

    @property
    def targets(self) -> list[dict]:
        return list(self.doc.get("targets") or [])

    def save(self) -> "Overlay":
        self.doc["updated"] = time.time()
        (self.dir / OVERLAY_FILE).write_text(json.dumps(self.doc, indent=2), encoding="utf-8")
        return self

    def clip_path(self) -> Path | None:
        return _asset_path(self.brand, self.doc.get("clip"), "video")

    def image_path(self) -> Path | None:
        return _asset_path(self.brand, self.doc.get("image"), "image")

    def segments(self) -> list["Segment"]:
        """The solved track of every box, in box order. A box with no current track is skipped.

        Matched by key, so a segment solved for a box that has since been redrawn,
        or for a clip that has since been re-encoded, is never served for the new
        one — the cache-staleness rule `mark._key` makes, one module over.
        """
        clip = self.clip_path()
        raw = _read(self.dir / TRACK_FILE) or {}
        if clip is None:
            return []
        stored = {s.get("key"): s for s in raw.get("segments") or [] if isinstance(s, dict)}
        out = []
        for target in self.targets:
            seg = stored.get(_track_key(clip, target))
            if seg is not None:
                out.append(Segment.from_dict(seg))
        return out

    def coverage(self) -> "Coverage | None":
        clip = self.clip_path()
        if clip is None:
            return None
        shots = shots_of(self)
        frames = shots[-1][1] + 1 if shots else 0
        return Coverage(segments=self.segments(), frames=frames, shots=shots)

    def result(self) -> Path | None:
        path = self.dir / RESULT_FILE
        if not path.exists():
            return None
        # A render older than its inputs is a render of something else. Same
        # family as `Job._export_hash`: the file exists, the request moved on.
        if (self.doc.get("rendered_key") or "") != self.render_key():
            return None
        return path

    def render_key(self) -> str:
        clip = self.clip_path()
        image = self.image_path()
        payload = json.dumps({
            "clip": _stamp(clip) if clip else "",
            "image": _stamp(image) if image else "",
            "targets": self.targets,
            **{k: self.doc.get(k) for k in ("placement", "offset", "scale", "blend")},
        }, sort_keys=True)
        return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:12]


def _asset_path(brand: str, asset_id: str | None, kind: str) -> Path | None:
    if not brand or not asset_id:
        return None
    from brand import kit as kit_mod
    try:
        kit = kit_mod.load(brand, analyse=False)
    except FileNotFoundError:
        return None
    asset = kit.get(asset_id)
    if asset is None or asset.kind != kind:
        return None
    return asset.path


def _check_asset(brand: str, asset_id: str, kind: str) -> str:
    """An asset id that names a `kind` in this brand's kit, or OverlayError naming why not."""
    if _asset_path(brand, asset_id, kind) is None:
        what = "a video" if kind == "video" else "an image"
        raise OverlayError(f"{asset_id!r} is not {what} in the {brand!r} kit")
    return asset_id


def create(brand: str, *, clip: str = "", image: str = "", object_: str = "",
           placement: str = "on", prompt: str = "") -> Overlay:
    """A new overlay. Clip and image may be empty: the page asks for them.

    Empty is allowed because both doors arrive with less than everything. The
    prompt may name the object but not which image (a kit with no logo in it),
    and the start card on Home opens with nothing chosen at all. Refusing to
    create until everything is known would push the asking back onto the caller.
    """
    if not brand:
        raise OverlayError("an overlay belongs to a brand; pick one first")
    if clip:
        _check_asset(brand, clip, "video")
    if image:
        _check_asset(brand, image, "image")
    if placement not in PLACEMENTS:
        raise OverlayError(f"unknown placement {placement!r} ({', '.join(PLACEMENTS)})")
    oid = "ov-" + uuid.uuid4().hex[:12]
    folder = OUTPUTS_DIR / oid
    folder.mkdir(parents=True, exist_ok=True)
    ov = Overlay(id=oid, dir=folder, doc={
        "kind": "overlay", "brand": brand, "clip": clip, "image": image,
        "object": str(object_ or "").strip()[:60], "prompt": str(prompt or "").strip()[:400],
        "placement": placement, "offset": [0.0, 0.0], "scale": 1.0, "blend": "normal",
        "targets": [], "created": time.time(),
    })
    _size(ov)
    ov.save()
    _poster(ov)
    return ov


def _size(ov: Overlay) -> None:
    """Record the clip's shape as it decodes, for the Videos tile's aspect."""
    clip = ov.clip_path()
    try:
        ov.doc["size"] = clip_facts(clip)["size"] if clip else None
    except OverlayError:
        ov.doc["size"] = None


def load(overlay_id: str) -> Overlay:
    if not overlay_id.startswith("ov-") or not all(c.isalnum() or c == "-" for c in overlay_id):
        raise OverlayError(f"{overlay_id!r} is not an overlay id")
    folder = OUTPUTS_DIR / overlay_id
    doc = _read(folder / OVERLAY_FILE)
    if not isinstance(doc, dict):
        raise OverlayError(f"no overlay {overlay_id!r}")
    return Overlay(id=overlay_id, dir=folder, doc=doc)


def update(ov: Overlay, patch: dict) -> Overlay:
    """Change what is asked. A new clip forgets every box; nothing else does.

    The boxes were drawn on frames of the clip that just left, so they mean
    nothing on the new one — the same rule as a beat's mark being dropped when
    its plate is swapped. Placement, blend and the nudge are read at render
    time, so changing them never touches a track.
    """
    doc = ov.doc
    if "clip" in patch and patch["clip"] != doc.get("clip"):
        doc["clip"] = _check_asset(ov.brand, patch["clip"], "video") if patch["clip"] else ""
        doc["targets"] = []
        for name in (TRACK_FILE, SHOTS_FILE):
            (ov.dir / name).unlink(missing_ok=True)
        _size(ov)
    if "image" in patch:
        doc["image"] = _check_asset(ov.brand, patch["image"], "image") if patch["image"] else ""
    if "placement" in patch:
        if patch["placement"] not in PLACEMENTS:
            raise OverlayError(f"unknown placement {patch['placement']!r} ({', '.join(PLACEMENTS)})")
        doc["placement"] = patch["placement"]
    if "blend" in patch:
        if patch["blend"] not in BLENDS:
            raise OverlayError(f"unknown blend {patch['blend']!r} ({', '.join(BLENDS)})")
        doc["blend"] = patch["blend"]
    if "offset" in patch or "scale" in patch:
        # The same bounds a beat's mark is held to, so a stuck arrow key cannot
        # walk the image out of the shot.
        (dx, dy), scale, _ = mark_mod.clamp_nudge(
            patch.get("offset", doc.get("offset")), patch.get("scale", doc.get("scale")))
        doc["offset"], doc["scale"] = [round(dx, 4), round(dy, 4)], round(scale, 4)
    if "object" in patch:
        doc["object"] = str(patch["object"] or "").strip()[:60]
    ov.save()
    _poster(ov)
    return ov


# ── Frames ───────────────────────────────────────────────────────────────────

def _open(path: Path):
    import cv2
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise OverlayError(f"{path.name} could not be opened")
    return cap


def clip_facts(path: Path) -> dict:
    """Size, rate and length as OpenCV will decode them — rotated, like the frames."""
    import cv2
    cap = _open(path)
    try:
        ok, frame = cap.read()
        if not ok:
            raise OverlayError(f"{path.name} decoded to no frames")
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0) or 30.0
        count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    finally:
        cap.release()
    h, w = frame.shape[:2]
    return {"size": [w, h], "fps": round(fps, 3), "frames": max(1, count),
            "seconds": round(max(1, count) / fps, 2)}


def frame_at(path: Path, index: int) -> tuple[np.ndarray, int]:
    """One BGR frame and the index it actually is.

    A seek, so the index is read back from the decoder rather than assumed: past
    the end the last frame comes back with its own index, never a black one.
    """
    import cv2
    cap = _open(path)
    try:
        index = max(0, int(index))
        cap.set(cv2.CAP_PROP_POS_FRAMES, index)
        ok, frame = cap.read()
        if not ok:
            # Past the end, or a seek the container refused: walk to the last frame.
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            frame, shown, i = None, 0, 0
            while True:
                ok, f = cap.read()
                if not ok or i > index:
                    break
                frame, shown, i = f, i, i + 1
            if frame is None:
                raise OverlayError(f"{path.name} decoded to no frames")
            return frame, shown
        shown = int(round(cap.get(cv2.CAP_PROP_POS_FRAMES))) - 1
        return frame, max(0, shown)
    finally:
        cap.release()


class _Forward:
    """Frames from `start` onwards at the tracking scale, decoded as they are asked for.

    The trackers take a sequence and index it in order — `frames[0]`, then
    `frames[1]`, `frames[2]`… — and call `len()` once to size their padding. That
    is all this supports, which is what keeps a minute of footage at one frame of
    memory instead of 1800. Asking for a frame behind the last one is a bug in the
    caller and raises rather than silently re-decoding.
    """

    def __init__(self, path: Path, start: int, count: int, scale: float):
        self._cap = _open(path)
        for _ in range(start):
            if not self._cap.grab():
                break
        self._n = max(1, count - start)
        self._scale = scale
        self._at = -1
        self._frame = None

    def __len__(self) -> int:
        return self._n

    def __getitem__(self, i: int):
        import cv2
        if not isinstance(i, int):
            raise TypeError("frames are read in order, one index at a time")
        if i < self._at:
            raise IndexError(f"frame {i} is behind the decoder (at {self._at})")
        while self._at < i:
            ok, frame = self._cap.read()
            if ok:
                if self._scale != 1.0:
                    frame = cv2.resize(frame, None, fx=self._scale, fy=self._scale,
                                       interpolation=cv2.INTER_AREA)
                self._frame = frame
            # Not ok: the header over-counted. Holding the last frame makes the
            # track hold its last quad, and the render never reaches that index.
            self._at += 1
        return self._frame

    def close(self) -> None:
        self._cap.release()


class _Backward:
    """Frames from `start` back to 0, from a list decoded once in grayscale.

    Backwards cannot be decoded on demand — a codec only runs forwards — so the
    stretch before the box is held, at a third of the BGR cost, and handed back
    three-channel because that is what the trackers convert from.
    """

    def __init__(self, grays: list[np.ndarray]):
        self._grays = grays

    def __len__(self) -> int:
        return len(self._grays)

    def __getitem__(self, i: int):
        import cv2
        return cv2.cvtColor(self._grays[len(self._grays) - 1 - i], cv2.COLOR_GRAY2BGR)


# ── Shots ────────────────────────────────────────────────────────────────────

def _measure_shots(clip: Path, frames: int, fps: float) -> tuple[list[list[int]], str]:
    """[first, last] frame of every shot, and a note when the cuts could not be read.

    A clip the detector refuses (too short to be a reference, or longer than
    `extract.MAX_REFERENCE_SECONDS`) is treated as one shot **with a note**
    rather than failing: tracking still works, it just has nothing to stop it at
    a cut but losing its lock, and the page says so.
    """
    from brand import extract

    try:
        measured = extract.measure(clip)
    except extract.ExtractError as exc:
        return [[0, frames - 1]], f"cuts were not checked ({exc})"
    starts = sorted({min(frames - 1, max(1, int(round(b.t * fps))))
                     for b in measured.boundaries if b.kind in SHOT_BOUNDARIES})
    shots, first = [], 0
    for s in starts:
        if s > first:
            shots.append([first, s - 1])
            first = s
    shots.append([first, frames - 1])
    return shots, ""


def shots_of(ov: Overlay) -> list[list[int]]:
    """The clip's shots in OpenCV frame indices, measured once and kept beside the overlay."""
    clip = ov.clip_path()
    if clip is None:
        return []
    raw = _read(ov.dir / SHOTS_FILE)
    if isinstance(raw, dict) and raw.get("clip") == _stamp(clip):
        return raw["shots"]
    total = _count(clip)
    fps = clip_facts(clip)["fps"]
    shots, note = _measure_shots(clip, total, fps)
    (ov.dir / SHOTS_FILE).write_text(json.dumps(
        {"clip": _stamp(clip), "frames": total, "shots": shots, "note": note}), encoding="utf-8")
    return shots


def _shot_note(ov: Overlay) -> str:
    raw = _read(ov.dir / SHOTS_FILE)
    return (raw or {}).get("note", "") if isinstance(raw, dict) else ""


def shot_index(shots: list[list[int]], frame: int) -> int:
    for i, (a, b) in enumerate(shots):
        if a <= frame <= b:
            return i
    return len(shots) - 1


def _count(clip: Path) -> int:
    """Frames as a sequential read sees them. Counted, not read from the header:
    every quad is indexed by frame, and a header a few frames out leaves the
    image missing from the end of the video."""
    cap = _open(clip)
    n = 0
    try:
        while cap.grab():
            n += 1
    finally:
        cap.release()
    return max(1, n)


# ── Tracking one box, inside its shot ────────────────────────────────────────

@dataclass
class Segment:
    """One box's track: one quad per frame of its shot (fractions of the frame)."""

    quads: list = field(default_factory=list)   # indexed from `shot[0]`
    shot: list = field(default_factory=lambda: [0, 0])
    fps: float = 30.0
    start: int = 0             # the frame the box was drawn on
    first: int = 0             # first frame with a quad
    last: int = -1             # last frame with a quad
    feature_count: int = 0
    confidence: float = 0.0
    rejected: str = ""         # the box could not be tracked at all
    lost_after: str = ""       # why the forward track ended before the shot did
    lost_before: str = ""      # why the backward track ended before the shot began
    forced: bool = False       # tracked below the feature floor because a person said so
    key: str = ""

    @property
    def usable(self) -> bool:
        return not self.rejected and self.last >= self.first

    @property
    def can_force(self) -> bool:
        return bool(self.rejected) and self.feature_count >= _force_floor()

    def quad_at(self, index: int) -> np.ndarray | None:
        i = index - self.shot[0]
        if self.first <= index <= self.last and 0 <= i < len(self.quads) and self.quads[i] is not None:
            return np.asarray(self.quads[i], dtype=np.float32)
        return None

    def fade(self, index: int) -> float:
        """Opacity: 1 inside the track, ramping to 0 where it ends inside its shot.

        No ramp at a shot's own edge. The cut changes the whole picture on that
        frame, so the image leaves with it; fading there would only dim the last
        good frames.
        """
        if self.quad_at(index) is None:
            return 0.0
        out = 1.0
        if self.last < self.shot[1]:
            out = min(out, (self.last - index + 1) / FADE_FRAMES)
        if self.first > self.shot[0]:
            out = min(out, (index - self.first + 1) / FADE_FRAMES)
        return max(0.0, min(1.0, out))

    def to_dict(self) -> dict:
        return {
            "key": self.key, "shot": self.shot, "fps": self.fps, "start": self.start,
            "first": self.first, "last": self.last, "feature_count": self.feature_count,
            "confidence": round(self.confidence, 4), "rejected": self.rejected,
            "lost_after": self.lost_after, "lost_before": self.lost_before, "forced": self.forced,
            "quads": [None if q is None else [[round(float(v), 5) for v in p] for p in q]
                      for q in self.quads],
        }

    @classmethod
    def from_dict(cls, raw: dict) -> "Segment":
        keys = ("quads", "shot", "fps", "start", "first", "last", "feature_count",
                "confidence", "rejected", "lost_after", "lost_before", "forced", "key")
        return cls(**{k: raw[k] for k in keys if k in raw})

    def describe(self) -> dict:
        fps = self.fps or 30.0
        return {
            "usable": self.usable, "rejected": self.rejected, "start": self.start,
            "shot": self.shot, "first": self.first, "last": self.last,
            "from_s": round(self.first / fps, 2) if self.usable else 0.0,
            "to_s": round((self.last + 1) / fps, 2) if self.usable else 0.0,
            "whole_shot": self.usable and self.first == self.shot[0] and self.last == self.shot[1],
            "feature_count": self.feature_count, "confidence": round(self.confidence, 2),
            "weak": bool(self.usable and self.confidence < ingest.MIN_TRACK_CONFIDENCE),
            "lost_after": self.lost_after, "lost_before": self.lost_before,
            "forced": self.forced, "can_force": self.can_force,
        }


def _force_floor() -> int:
    from brand import tracking
    return FORCE_FLOOR_FACTOR * tracking.MIN_POINTS


@dataclass
class Coverage:
    """Every box's segment over the whole clip. Later boxes win where two overlap."""

    segments: list[Segment]
    frames: int
    shots: list[list[int]]

    def at(self, index: int) -> tuple[np.ndarray | None, float]:
        for seg in reversed(self.segments):
            quad = seg.quad_at(index)
            if quad is not None:
                return quad, seg.fade(index)
        return None, 0.0

    @property
    def any(self) -> bool:
        return any(s.usable for s in self.segments)

    def describe(self, fps: float) -> dict:
        covered = np.zeros(max(1, self.frames), dtype=bool)
        for seg in self.segments:
            if seg.usable:
                covered[seg.first:seg.last + 1] = True
        spans, i = [], 0
        while i < len(covered):
            if covered[i]:
                j = i
                while j + 1 < len(covered) and covered[j + 1]:
                    j += 1
                spans.append([i, j])
                i = j + 1
            else:
                i += 1
        boxed = {shot_index(self.shots, s.start) for s in self.segments if s.usable}
        return {
            "frames": self.frames, "fps": fps, "seconds": round(self.frames / (fps or 30.0), 2),
            "coverage": round(float(covered.mean()), 4), "spans": spans,
            "shots": [{"first": a, "last": b, "from_s": round(a / fps, 2),
                       "to_s": round((b + 1) / fps, 2), "boxed": i in boxed}
                      for i, (a, b) in enumerate(self.shots)],
        }


def _stamp(path: Path) -> str:
    try:
        st = path.stat()
        return f"{path.name}:{st.st_size}:{int(st.st_mtime)}"
    except OSError:
        return f"{path.name}:0:0"


def _track_key(clip: Path, target: dict) -> str:
    # `force` only when set, so turning the override into a key did not orphan
    # every track solved before it existed (it did, once: shot 1 of the tesla
    # clip went from "tracked" to missing on the next state read).
    fields = {"clip": _stamp(clip), "box": target.get("box"),
              "start": target.get("start"), "kind": target.get("kind")}
    if target.get("force"):
        fields["force"] = True
    payload = json.dumps(fields, sort_keys=True)
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:12]


def _why(track, tracker: str) -> str:
    if track.degenerate:
        return ("the box stopped looking like a flat thing seen in perspective — if it is a "
                "person or something round, choose 'Person or round thing'"
                if tracker == "planar" else
                "the box grew or shrank past what one object plausibly does")
    return "the tracker lost its lock — usually the object left the frame, was covered, or blurred"


def track_box(clip: Path, box, start: int, kind: str, shot: list[int], *,
              force: bool = False, on_progress=None) -> Segment:
    """Track a box drawn on frame `start` to both ends of its shot, and no further.

    Returns a Segment either way. A box with too little texture is rejected
    before any tracking, with `ingest`'s own floor. A track that ends before its
    shot does is *not* a rejection: the covered span is real, the image fades
    out where it ends, and the page says where and why.
    """
    import cv2

    from brand import tracking

    if kind not in KINDS:
        raise OverlayError(f"unknown kind {kind!r} ({', '.join(KINDS)})")
    l, t, r, b = (float(v) for v in box)
    if not (0.0 <= l < r <= 1.0 and 0.0 <= t < b <= 1.0):
        raise OverlayError("the box must be left/top/right/bottom in fractions of the frame")

    first_f, last_f = int(shot[0]), int(shot[1])
    start = max(first_f, min(int(start), last_f))
    facts = clip_facts(clip)
    w, h = facts["size"]
    scale = min(1.0, mark_mod.TRACK_EDGE / max(w, h))
    report = on_progress or (lambda *a: None)

    report("scan", 2, "Reading the shot")
    grays = _shot_grays(clip, first_f, start, scale)
    anchor = grays[-1]
    th, tw = anchor.shape[:2]
    quad = np.array([[l * tw, t * th], [r * tw, t * th], [r * tw, b * th], [l * tw, b * th]],
                    dtype=np.float32)
    span = last_f - first_f + 1
    seg = Segment(quads=[None] * span, shot=[first_f, last_f], fps=facts["fps"],
                  start=start, first=start, last=start - 1)
    seg.feature_count = len(tracking._detect(anchor, quad))
    floor = _force_floor() if force else ingest.MIN_TARGET_FEATURES
    if seg.feature_count < floor:
        seg.rejected = (f"only {seg.feature_count} trackable details inside the box (needs "
                        f"{ingest.MIN_TARGET_FEATURES}) — draw it bigger, taking in more of the "
                        f"object, or pick a frame where it is sharper")
        return seg
    seg.forced = seg.feature_count < ingest.MIN_TARGET_FEATURES

    tracker = ingest.KIND_TRACKER[kind]
    run = tracking.track_rigid if tracker == "rigid" else tracking.track_planar
    confidences: list[float] = []

    def keep(track, index_of) -> int:
        held = track.lost_at if track.lost_at is not None else track.frames
        for i in range(held):
            seg.quads[index_of(i) - first_f] = [[float(x) / tw, float(y) / th]
                                                for x, y in track.quads[i]]
        confidences.extend(track.inlier_ratio[1:held])
        return held

    report("track", 10, "Tracking forwards")
    forward = _Forward(clip, start, last_f + 1, scale)
    try:
        ftrack = run(forward, quad)
    finally:
        forward.close()
    seg.last = start + keep(ftrack, lambda i: start + i) - 1
    if ftrack.lost_at is not None and seg.last < last_f:
        seg.lost_after = _why(ftrack, tracker)

    if start > first_f:
        report("track", 70, "Tracking backwards")
        btrack = run(_Backward(grays), quad)
        seg.first = start - keep(btrack, lambda i: start - i) + 1
        if btrack.lost_at is not None and seg.first > first_f:
            seg.lost_before = _why(btrack, tracker)
    seg.confidence = float(np.mean(confidences)) if confidences else 1.0
    report("track", 100, "Tracked")
    return seg


def _shot_grays(clip: Path, first: int, start: int, scale: float) -> list[np.ndarray]:
    """Grayscale frames `first`..`start` at the tracking scale, for the backward pass.

    Only the stretch between the shot's start and the box is held — backwards
    cannot be decoded on demand, since a codec runs forwards — and the last one
    is the anchor the box was drawn on.
    """
    import cv2
    cap = _open(clip)
    out: list[np.ndarray] = []
    try:
        for _ in range(first):
            if not cap.grab():
                break
        for _ in range(start - first + 1):
            ok, frame = cap.read()
            if not ok:
                break
            if scale != 1.0:
                frame = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
            out.append(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))
    finally:
        cap.release()
    if not out:
        raise OverlayError("that frame is past the end of the clip")
    return out


def tag(ov: Overlay, box, start: int, kind: str, *, force: bool = False,
        on_progress=None) -> Overlay:
    """Box the object on one frame and track it through that frame's shot. The expensive call.

    A new box in a shot that already has one **replaces** it: two boxes in one
    shot would be two answers to where the object is, and the later-wins rule
    would silently pick between them frame by frame.
    """
    clip = ov.clip_path()
    if clip is None:
        raise OverlayError("choose the video first")
    shots = shots_of(ov)
    total = shots[-1][1] + 1
    start = max(0, min(int(start), total - 1))
    here = shot_index(shots, start)
    target = {"box": [round(float(v), 5) for v in box], "start": start, "kind": kind}
    if force:
        target["force"] = True
    seg = track_box(clip, target["box"], start, kind, shots[here], force=force,
                    on_progress=on_progress)
    seg.key = _track_key(clip, target)

    kept = [t for t in ov.targets if shot_index(shots, int(t.get("start", 0))) != here]
    ov.doc["targets"] = kept + [target]
    raw = _read(ov.dir / TRACK_FILE) or {}
    live = {_track_key(clip, t) for t in ov.doc["targets"]}
    segments = [s for s in raw.get("segments") or [] if s.get("key") in live and s.get("key") != seg.key]
    (ov.dir / TRACK_FILE).write_text(json.dumps({"segments": segments + [seg.to_dict()]}),
                                     encoding="utf-8")
    ov.save()
    _poster(ov)
    return ov


def remove_box(ov: Overlay, index: int) -> Overlay:
    targets = ov.targets
    if not 0 <= index < len(targets):
        raise OverlayError(f"no box {index}")
    del targets[index]
    ov.doc["targets"] = targets
    ov.save()
    _poster(ov)
    return ov


# ── Drawing ──────────────────────────────────────────────────────────────────

@dataclass
class _Painter:
    """Everything a frame needs to have the image put on it, resolved once."""

    logo: Image.Image
    coverage: Coverage
    placement: str
    scale: float
    offset: tuple[float, float]
    blend: str

    def paint(self, frame: Image.Image, index: int) -> Image.Image:
        quad, alpha = self.coverage.at(index)
        if quad is None or alpha <= 0.0:
            return frame
        px = quad * np.array(frame.size, dtype=np.float32)
        if self.placement == "fill":
            placed = px
        else:
            scale, offset = mark_mod.geometry(self.placement, self.offset, self.scale)
            placed = mark_mod.place(px, self.logo.size, scale, offset)
        return mark_mod.stamp(frame, self.logo, placed, blend=self.blend, opacity=alpha,
                              feather=mark_mod.MARK_FEATHER, grain=mark_mod.MARK_GRAIN)


def _painter(ov: Overlay) -> _Painter | None:
    coverage = ov.coverage()
    image = ov.image_path()
    if coverage is None or not coverage.any or image is None:
        return None
    logo = Image.open(image).convert("RGBA")
    if max(logo.size) > MAX_IMAGE_EDGE:
        logo.thumbnail((MAX_IMAGE_EDGE, MAX_IMAGE_EDGE), Image.LANCZOS)
    return _Painter(logo=logo, coverage=coverage, placement=ov.doc.get("placement") or "on",
                    scale=float(ov.doc.get("scale") or 1.0),
                    offset=tuple(ov.doc.get("offset") or (0.0, 0.0)),
                    blend=ov.doc.get("blend") or "normal")


def still(ov: Overlay, index: int, *, with_mark: bool = True,
          max_edge: int = STILL_EDGE) -> tuple[Image.Image, int]:
    """One frame, scaled down, with the image on it when there is a track. And which frame."""
    import cv2
    clip = ov.clip_path()
    if clip is None:
        raise OverlayError("choose the video first")
    frame, shown = frame_at(clip, index)
    img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    if max(img.size) > max_edge:
        img.thumbnail((max_edge, max_edge), Image.LANCZOS)
    painter = _painter(ov) if with_mark else None
    if painter is not None:
        img = painter.paint(img.convert("RGBA"), shown).convert("RGB")
    return img, shown


def _poster(ov: Overlay) -> None:
    """The tile in the Videos list. Best effort: a missing poster is a blank tile."""
    try:
        start = ov.targets[0]["start"] if ov.targets else 0
        img, _ = still(ov, start, max_edge=480)
        img.save(ov.dir / POSTER_FILE, "JPEG", quality=84)
    except Exception:
        pass


def render(ov: Overlay, *, on_progress=None, crf: int = 18, preset: str = "medium") -> Path:
    """The whole clip, frame for frame, with the image on it and the clip's own audio.

    Sequential decode, so the index each frame is painted with is the index the
    tracker gave it. Frames go to ffmpeg as raw RGB on stdin and stderr goes to a
    temp file — a stderr pipe deadlocks once its buffer fills (CLAUDE.md).
    Odd frame sizes lose their last row or column: yuv420p cannot hold them.
    """
    import cv2

    painter = _painter(ov)
    if painter is None:
        if ov.image_path() is None:
            raise OverlayError("choose the image first")
        raise OverlayError("draw a box around the object and track it first")
    clip = ov.clip_path()
    facts = clip_facts(clip)
    w, h = facts["size"]
    w2, h2 = w - (w % 2), h - (h % 2)
    total = painter.coverage.frames
    report = on_progress or (lambda *a: None)

    out = ov.dir / RESULT_FILE
    part = ov.dir / (RESULT_FILE + ".part.mp4")
    cmd = [
        FFMPEG_EXE, "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w2}x{h2}", "-r", str(facts["fps"]),
        "-i", "pipe:0",
        "-i", str(clip),
        "-map", "0:v:0", "-map", "1:a:0?",
        "-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p",
        # The VIDEO sets the length: audio padded with silence, the file cut at
        # exactly `frames / fps`. Two wrong versions first. `-shortest` alone
        # cut the tesla clip at its audio, one frame early (392 of 393). Then
        # `apad` with `-shortest` let the muxer run silent packets on past the
        # last frame, and OpenCV — which gives up after 4096 packets with no
        # video in them — read 77 of 90 frames from a file PyAV read whole.
        # `apad` on a clip with no audio is an error, hence the condition.
        *(["-c:a", "aac", "-b:a", "192k", "-af", "apad"] if _has_audio(clip) else []),
        # Cut by FRAME COUNT, not seconds: `-t frames/fps` at 23.976 rounded
        # the tesla clip to 392 of 393.
        "-frames:v", str(total), "-t", f"{(total + 0.5) / float(facts['fps']):.6f}",
        "-movflags", "+faststart",
        str(part),
    ]
    cap = _open(clip)
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as errf:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=errf)
        index = 0
        try:
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                img = painter.paint(img, index)
                if img.size != (w2, h2):
                    img = img.crop((0, 0, w2, h2))
                proc.stdin.write(img.convert("RGB").tobytes())
                index += 1
                if index % 10 == 0:
                    report("render", min(99.0, 100.0 * index / max(1, total)),
                           f"Frame {index} of {total}")
        except BrokenPipeError:
            pass                                      # ffmpeg died; its reason is in errf
        finally:
            cap.release()
            if proc.stdin:
                proc.stdin.close()
        proc.wait()
        if proc.returncode != 0:
            errf.seek(0)
            part.unlink(missing_ok=True)
            raise RuntimeError(f"FFmpeg error writing the overlay:\n{errf.read()[-3000:]}")
    # Renamed into place so a player never opens half a file.
    part.replace(out)
    ov.doc["rendered_key"] = ov.render_key()
    ov.save()
    return out


def _has_audio(clip: Path) -> bool:
    import av
    try:
        with av.open(str(clip)) as container:
            return any(s.type == "audio" for s in container.streams)
    except Exception:
        return False


# ── The page's view of it ─────────────────────────────────────────────────────

def state(ov: Overlay) -> dict:
    clip = ov.clip_path()
    facts = coverage = None
    if clip is not None:
        try:
            facts = clip_facts(clip)
            coverage = ov.coverage()
        except OverlayError:
            facts = coverage = None
    segments = {s.key: s for s in ov.segments()}
    boxes = []
    for i, t in enumerate(ov.targets):
        seg = segments.get(_track_key(clip, t)) if clip else None
        boxes.append({"index": i, **t, "track": seg.describe() if seg else None})
    result = ov.result()
    return {
        "id": ov.id, "kind": "overlay", **{k: ov.doc.get(k) for k in (
            "brand", "clip", "image", "object", "prompt", "placement", "offset", "scale", "blend")},
        "clip_facts": facts,
        "boxes": boxes,
        "coverage": coverage.describe(facts["fps"]) if coverage else None,
        "shot_note": _shot_note(ov),
        "url": f"/outputs/{ov.id}/{RESULT_FILE}?v={ov.doc.get('rendered_key', '')}" if result else None,
        "stale": (ov.dir / RESULT_FILE).exists() and result is None,
        "choices": {"placements": list(PLACEMENTS), "blends": list(BLENDS), "kinds": list(KINDS)},
    }


def list_overlays(limit: int = 60) -> list[dict]:
    """Overlays as the Videos list shows them. JSON only."""
    out = []
    if not OUTPUTS_DIR.is_dir():
        return out
    for folder in OUTPUTS_DIR.glob("ov-*"):
        doc = _read(folder / OVERLAY_FILE)
        if not isinstance(doc, dict) or str(doc.get("brand") or "").startswith("_"):
            continue
        poster = folder / POSTER_FILE
        size = doc.get("size") or [9, 16]
        out.append({
            "job_id": folder.name, "kind": "overlay",
            "title": _title(doc), "brand": doc.get("brand") or "",
            "clip": doc.get("clip") or "", "image": doc.get("image") or "",
            "ratio": f"{size[0]}:{size[1]}",
            "thumb_url": f"/outputs/{folder.name}/{POSTER_FILE}?v={int(poster.stat().st_mtime)}"
                         if poster.exists() else None,
            "rendered": (folder / RESULT_FILE).exists(),
            "updated": float(doc.get("updated") or 0),
        })
    out.sort(key=lambda j: j["updated"], reverse=True)
    return out[:limit]


def _title(doc: dict) -> str:
    image, obj = doc.get("image") or "an image", doc.get("object") or ""
    return f"{image} on {obj}" if obj else f"{image} on {doc.get('clip') or 'a video'}"


def _read(path: Path):
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
