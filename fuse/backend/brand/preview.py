"""Cheap moving pictures: previews, beat clips, and the option surfaces.

Phase 5 put a person between the cast and the render, and gave them stills. A
still is the wrong instrument for most of what is actually wrong with a beat —
a backdrop that pans the wrong way, an entry animation cut off by a length nudge,
a whip into a beat that was already sliding. All three are invisible in a contact
sheet and obvious in half a second of video.

**Everything here is the same renderer at a smaller size.** There is no second
code path and no approximation: `canvas.preview()` keeps the fractional geometry
and only changes the pixel count, so a preview frame is the final frame with
fewer pixels. That is a claim rather than a hope, and `brand_preview_demo.py`
renders both and compares them.

### Why a profile is a thing rather than four keyword arguments

A preview is four decisions that only make sense together — how small, how many
frames a second, how hard to compress, and what to call the file. Passing them
separately is how a "preview" ends up written to `video.mp4` at crf 18, and the
file name is the half that has to travel with the rest: the whole reason a
preview is safe to run at any moment is that it cannot land on the final render's
artifacts.

### Frame rate is dropped for a preview and kept for an option clip

They look like the same trade and they are opposite. A whole-video preview is
about structure and pacing over twenty seconds, so halving the frame rate halves
the cost of the thing being judged least — a `push_in` at 15fps still reads as a
push_in. An option clip is under a second long and exists to answer *what does
this transition look like*; a 0.20s whip at 15fps is three frames, which does not
show a whip so much as assert that one occurred. `OPTION` therefore keeps the
document's frame rate and buys its speed back on size instead.

### Option clips run against a private copy of the document

An option surface renders the document as it *would* be under a change nobody has
made yet. Doing that by mutating the loaded timeline and putting it back
afterwards works right up until an exception lands between the two, so the
variation happens on a timeline loaded for the purpose and thrown away after —
the job's own document and its cached timeline are never touched at all.
"""
from __future__ import annotations

import copy as copy_mod
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator

from PIL import Image

from brand import compose, render
from brand import templates as templates_mod
from brand import timeline as timeline_mod
from brand import transitions as transitions_mod
from brand.canvas import Canvas
from brand.timeline import Timeline

# How much of the outgoing and incoming beat an option clip shows either side of
# the cut. A transition seen with no handles is a jump between two frames nobody
# has had time to read; a third of a second each way is enough to know what you
# were looking at before the move started.
HANDLE_SECONDS = 0.34


@dataclass(frozen=True)
class Profile:
    """One coherent set of render settings, including where it may write.

    `stem` is part of the profile rather than a caller's argument because it is
    what stops a preview from overwriting a final render. A profile answers "how
    expensive, how good, and which file" in one object, and those three are never
    independently correct.
    """

    id: str
    label: str
    divisor: int              # 1 renders at full frame size
    fps: int | None           # None keeps the document's own frame rate
    crf: int
    x264: str                 # libx264 speed preset
    stem: str                 # the silent video's file name
    mixed_stem: str           # the mixed video's file name

    def canvas_for(self, tl: Timeline) -> Canvas:
        """This profile's canvas for a document — same geometry, fewer pixels."""
        c = tl.canvas if self.divisor <= 1 else tl.canvas.preview(self.divisor)
        return c.at_fps(self.fps) if self.fps else c

    def describe(self) -> dict:
        return {"id": self.id, "label": self.label, "divisor": self.divisor,
                "fps": self.fps, "crf": self.crf}


# `final` is here so the full render and the previews are described by the same
# object; `job.render()` reads its numbers rather than repeating them.
FINAL = Profile("final", "Final", 1, None, 18, "medium", "video", "final")

# A third of the width and half the frame rate is about a twentieth of the pixel
# work. crf 30 and `veryfast`, because a preview that takes as long to *encode*
# as it saved in drawing has bought nothing.
PREVIEW = Profile("preview", "Preview", 3, 15, 30, "veryfast", "preview", "preview_mixed")

# A sixth of the width, at the document's own frame rate. See the module header
# for why this one does not drop frames.
OPTION = Profile("option", "Option", 6, None, 32, "superfast", "option", "option_mixed")

PROFILES: dict[str, Profile] = {p.id: p for p in (FINAL, PREVIEW, OPTION)}

DEFAULT = PREVIEW.id


def get(name: str | None) -> Profile:
    """Resolve a profile by name. Unknown names raise.

    Unlike a transition, a profile decides *what gets written where*, so a typo
    degrading to a default is a preview quietly landing on the final render's
    file name — the same reason `canvas.get` refuses to guess a ratio.
    """
    key = name or DEFAULT
    if key not in PROFILES:
        raise ValueError(f"Unknown preview profile {key!r}. Available: {', '.join(PROFILES)}")
    return PROFILES[key]


def catalog() -> list[dict]:
    """The profiles a UI may ask for. `final` is not one of them.

    A preview control offering "final" would be a second render button with none
    of the render step's reporting, sitting next to the first.
    """
    return [p.describe() for p in (PREVIEW, OPTION)]


# ── Spans of a document ─────────────────────────────────────────────────────

def span_frames(tl: Timeline, start: float, end: float,
                canvas: Canvas | None = None) -> Iterator[Image.Image]:
    """The composed frames between two times, transitions included.

    Frame times are `start + i/fps` rather than an accumulating cursor, for the
    same reason `compose.frames` counts from the frame index: a span rendered
    from 4.0s has to contain the frames the whole-video render puts there, or an
    option clip is a preview of something the video will not do.
    """
    c = canvas or tl.canvas
    start = max(0.0, min(start, tl.duration))
    end = max(start, min(end, tl.duration))
    count = max(1, round((end - start) * c.fps))
    for i in range(count):
        yield compose.frame_at(tl, start + i / c.fps, c)


def span_clip(tl: Timeline, start: float, end: float, out_path: Path,
              profile: Profile = OPTION) -> Path:
    """Render a slice of the document to its own MP4."""
    c = profile.canvas_for(tl)
    return render.encode(span_frames(tl, start, end, c), c, Path(out_path),
                         crf=profile.crf, preset=profile.x264)


def beat_clip(tl: Timeline, beat_id: str, out_path: Path,
              profile: Profile = PREVIEW) -> Path:
    """One beat, alone, from its own local time zero.

    Beat-local rather than a span of the whole video, for the same reason
    `job.still` is: the loupe is looking at *this beat*. A span across the beat's
    wall-clock times would open on whatever transition straddles its start, which
    belongs to the pair of beats and to neither one of them.
    """
    index = _index_of(tl, beat_id)
    beat = tl.beats[index]
    c = profile.canvas_for(tl)
    instance = tl.instances(c)[index]
    return render.encode(render.frames(instance, c, beat.duration), c, Path(out_path),
                         crf=profile.crf, preset=profile.x264)


def render_preview(tl: Timeline, out_dir: Path, *, profile: Profile = PREVIEW,
                   on_progress: Callable[[str, float, str], None] | None = None) -> dict:
    """The whole video at preview size. Same composer, same audio mix, own files.

    Delegated to `compose.render_timeline` rather than reimplemented, because a
    preview that goes down a different path is a preview of a different video —
    which is the one thing it must not be.
    """
    result = compose.render_timeline(
        tl, out_dir, canvas=profile.canvas_for(tl),
        crf=profile.crf, preset=profile.x264,
        stem=profile.stem, mixed_stem=profile.mixed_stem,
        on_progress=on_progress)
    return {**result, "profile": profile.id}


# ── Option surfaces ─────────────────────────────────────────────────────────

def option_values(kind: str) -> list[dict]:
    """The closed vocabulary an option surface offers, with its labels.

    Read from the same registries the editor's dropdowns read, so an option grid
    can never offer a choice the document would refuse — and a new transition
    appears in both places by existing.
    """
    if kind == "transition":
        return [{"id": t["id"], "label": t["label"], "seconds": t["seconds"]}
                for t in transitions_mod.CATALOG]
    if kind == "motion":
        return [{"id": name, "label": name.replace("_", " ")}
                for name in sorted(templates_mod.BG_MOTIONS)]
    raise ValueError(f"Unknown option kind {kind!r}. Available: transition, motion")


def draft_timeline(doc: dict, base_dir: Path | None, beat_id: str,
                   mark: dict | None, bg: str | None = None) -> Timeline:
    """The document as it would be with one beat's mark — and plate — as drafted.

    The drift-correction surface's other half. A nudge is only meaningful against
    the frame it moves, so the loupe has to be able to *see* an offset it has not
    applied — and seeing it must not be an apply, for the reason the option grids
    load a deep copy: an editing surface that half-writes a draft is a second
    apply path with none of the first one's refusals.

    **The plate travels with the mark**, which is not an extra convenience. The
    ordinary way somebody puts a mark on a beat is to choose the clip and the
    region and press Apply once, so for the whole of that the drafted backdrop is
    not in the document yet — and a mark drawn against the saved backdrop is a
    mark with no footage under it, which the loader drops. The preview then
    renders a frame with nothing on it while the operator moves a slider.

    `mark=None` renders the beat with its mark taken off, which is what the
    "before" of any comparison is.
    """
    patched = copy_mod.deepcopy(doc)
    beat = next((b for b in patched.get("beats") or []
                 if isinstance(b, dict) and b.get("id") == beat_id), None)
    if beat is None:
        raise ValueError(f"no beat {beat_id!r} in this document")
    if bg is not None:
        if bg:
            # `hold` unconditionally: a preview of a mark is a preview of a beat
            # sitting on footage, and footage supplies its own move. The loader
            # would rewrite anything else and report a repair on a document
            # nobody is going to save.
            beat["bg"] = {**(beat.get("bg") or {}), "asset": bg,
                          "motion": timeline_mod.CLIP_MOTION}
        else:
            beat.pop("bg", None)
    if mark:
        beat["mark"] = dict(mark)
    else:
        beat.pop("mark", None)
    return timeline_mod.from_dict(patched, base_dir=base_dir)


def variant_timeline(doc: dict, base_dir: Path | None, beat_id: str,
                     kind: str, value: str) -> Timeline:
    """The document as it would be with one beat's `kind` set to `value`.

    A freshly loaded timeline off a deep copy of the document, so nothing the
    caller holds is touched — see the module header. The patch goes on the
    *document* rather than on the loaded objects so it passes through the same
    loader every other read does: an option preview of something `from_dict`
    would have repaired away is a preview of a video nobody can make.
    """
    patched = copy_mod.deepcopy(doc)
    beat = next((b for b in patched.get("beats") or []
                 if isinstance(b, dict) and b.get("id") == beat_id), None)
    if beat is None:
        raise ValueError(f"no beat {beat_id!r} in this document")

    if kind == "transition":
        beat["transition_out"] = value
    elif kind == "motion":
        bg = beat.get("bg")
        if not isinstance(bg, dict) or not bg.get("asset"):
            raise ValueError(f"beat {beat_id!r} has no backdrop, so it has no move to vary")
        bg["motion"] = value
    else:
        raise ValueError(f"Unknown option kind {kind!r}. Available: transition, motion")

    tl = timeline_mod.from_dict(patched, base_dir=base_dir)

    # Checked after the load, not before it: `{"asset": "brand:kitchen"}` says
    # nothing about what `kitchen` is — only the kit knows, and only after ingest
    # measured it. A clip supplies its own move, so the loader has already
    # rewritten this patch to `hold`; rendering the grid anyway would give five
    # tiles of identical footage and a picker that looks broken.
    varied = next((b for b in tl.beats if b.id == beat_id), None)
    if kind == "motion" and varied is not None and varied.bg.is_clip:
        tl.release()
        raise ValueError(f"beat {beat_id!r} sits on a clip, and footage supplies its own "
                         f"move — there is nothing to vary")
    return tl


def option_clip(doc: dict, base_dir: Path | None, beat_id: str, kind: str,
                value: str, out_path: Path, profile: Profile = OPTION) -> Path:
    """One tile of an option grid: this beat under this candidate.

    A transition renders as the boundary it lives on, with a handle either side,
    because a transition is a property of the *pair* of beats and there is
    nothing to see in either one alone. A move renders as the whole beat, because
    a pan truncated halfway is a preview of half a pan — and the speed of the
    move is set by the beat's length, so a fixed-length excerpt would show a
    different move for every beat it was asked about.
    """
    tl = variant_timeline(doc, base_dir, beat_id, kind, value)
    try:
        index = _index_of(tl, beat_id)

        if kind == "motion":
            return beat_clip(tl, beat_id, out_path, profile)

        if index >= len(tl.beats) - 1:
            raise ValueError(f"beat {beat_id!r} is last, so its transition has nothing to cut to")
        beat = tl.beats[index]
        return span_clip(tl, beat.end - HANDLE_SECONDS, beat.end + HANDLE_SECONDS,
                         out_path, profile)
    finally:
        # This timeline exists for one tile. A grid is eight of them, and eight
        # decoders held open on the same plate is eight file handles for one
        # picture.
        tl.release()


def _index_of(tl: Timeline, beat_id: str) -> int:
    index = next((i for i, b in enumerate(tl.beats) if b.id == beat_id), None)
    if index is None:
        raise ValueError(f"no beat {beat_id!r} in this timeline")
    return index
