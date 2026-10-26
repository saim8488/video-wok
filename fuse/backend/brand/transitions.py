"""How one beat becomes the next. A closed vocabulary of eight.

A transition is a pure function of two frames and a progress value, authored in
Pillow and numpy exactly like the beats themselves. That is a deliberate choice
over ffmpeg's `xfade`, which is the obvious alternative and was rejected:

**Rejected: an `xfade` filter chain.** Compositing ten beats means ten labelled
inputs, nine `xfade` nodes and nine hand-computed offsets, where every offset
depends on the sum of the durations before it. Get one wrong and the output is a
plausible video of the wrong length — the silent-and-plausible failure mode this
pipeline exists to avoid. It also forces a per-beat MP4 and a concat step, so a
transition bug can only be diagnosed by decoding an intermediate file. Authoring
here instead means the whole video is *one* frame stream and *one* encode, and a
transition can be inspected frame by frame as a PNG.

**Each transition carries its own duration and the timeline cannot override it.**
A whip is 0.20s because that is what a whip is; asking a model to pick the number
just adds a value it has to invent and a way for it to be wrong. Same reasoning
as deleting `TitleBeat` rather than discouraging it — if the schema exposes a
knob, that knob eventually gets turned.

Transitions overlap the cut rather than sitting between the beats: the window is
centred on the boundary, so beat starts and ends stay authoritative and the total
duration of a timeline never depends on which transitions it happens to use.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np
from PIL import Image

from brand import ease


def _blend(a: Image.Image, b: Image.Image, p: float) -> Image.Image:
    """Cross-dissolve. Both frames are full-frame and opaque by this point."""
    return Image.blend(a, b, ease.clamp01(p))


def _solid(size: tuple[int, int], color: tuple[int, int, int, int]) -> Image.Image:
    return Image.new("RGBA", size, color)


def _through(a: Image.Image, b: Image.Image, p: float, color) -> Image.Image:
    """Fade out to a flat colour and back in — a dip, not a dissolve.

    The two halves are eased separately so the frame *sits* on the colour for an
    instant at the midpoint. A linear ramp through the same colour reads as a
    dissolve that happens to pass through black.
    """
    mid = _solid(a.size, color)
    if p < 0.5:
        return _blend(a, mid, ease.out_quad(p * 2))
    return _blend(mid, b, ease.in_cubic((p - 0.5) * 2))


def _smear(img: Image.Image, pixels: int, horizontal: bool = True) -> Image.Image:
    """Cheap directional blur: the mean of a few shifted copies.

    Pillow's `Kernel` filter only takes 3x3 and 5x5, which is nowhere near long
    enough for a whip, and a real convolution over 1080x1920 per frame is not
    worth it for a seven-frame window. `np.roll` wraps, so a thin strip of the
    opposite edge bleeds in — at these shift lengths that strip is a handful of
    pixels at the frame edge during a 0.2s move, and it is invisible.
    """
    if pixels < 2:
        return img
    taps = 7
    arr = np.asarray(img, dtype=np.float32)
    axis = 1 if horizontal else 0
    acc = np.zeros_like(arr)
    for k in range(taps):
        shift = round(-pixels / 2 + pixels * k / (taps - 1))
        acc += np.roll(arr, shift, axis=axis)
    return Image.fromarray((acc / taps).astype(np.uint8), "RGBA")


def _slide(a: Image.Image, b: Image.Image, p: float, dx: int, dy: int,
           smear: float = 0.0) -> Image.Image:
    """Move `a` off by (dx, dy) at full progress while `b` follows it in.

    `smear` is a fraction of the travelled axis, applied in proportion to the
    instantaneous speed of the move (`4p(1-p)` peaks at the midpoint), so the
    blur builds and clears with the motion instead of being constant.
    """
    w, h = a.size
    eased = ease.in_out_cubic(ease.clamp01(p))
    ox, oy = round(dx * eased), round(dy * eased)

    out = Image.new("RGBA", (w, h), (0, 0, 0, 255))
    out.paste(a, (ox, oy))
    out.paste(b, (ox - dx, oy - dy))

    if smear:
        speed = 4 * eased * (1 - eased)
        axis_px = abs(dx) or abs(dy)
        out = _smear(out, round(axis_px * smear * speed), horizontal=bool(dx))
    return out


@dataclass(frozen=True)
class Transition:
    """A named move, its fixed length, and the function that draws it."""

    id: str
    label: str
    seconds: float
    apply: Callable[[Image.Image, Image.Image, float], Image.Image]

    @property
    def is_cut(self) -> bool:
        return self.seconds <= 0.0


# A cut renders nothing — the frame stream simply switches beats. It is in the
# registry so `cut` is a name the timeline can say out loud rather than an
# absence the schema has to special-case.
CUT = Transition("cut", "Cut", 0.0, lambda a, b, p: b if p >= 0.5 else a)

ALL: list[Transition] = [
    CUT,
    Transition("fade", "Cross dissolve", 0.32,
               lambda a, b, p: _blend(a, b, ease.in_out_cubic(p))),
    Transition("dip_to_black", "Dip to black", 0.44,
               lambda a, b, p: _through(a, b, p, (0, 0, 0, 255))),
    Transition("dip_to_white", "Dip to white", 0.40,
               lambda a, b, p: _through(a, b, p, (255, 255, 255, 255))),
    # Whips carry a speed-proportional smear; pushes deliberately do not. A push
    # is a mechanical move of two flat cards and blurring it just makes it look
    # like a failed whip.
    Transition("whip_left", "Whip left", 0.20,
               lambda a, b, p: _slide(a, b, p, -a.width, 0, smear=0.07)),
    Transition("whip_right", "Whip right", 0.20,
               lambda a, b, p: _slide(a, b, p, a.width, 0, smear=0.07)),
    Transition("push_up", "Push up", 0.26,
               lambda a, b, p: _slide(a, b, p, 0, -a.height)),
    Transition("push_down", "Push down", 0.26,
               lambda a, b, p: _slide(a, b, p, 0, a.height)),
]

REGISTRY: dict[str, Transition] = {t.id: t for t in ALL}

DEFAULT = "cut"

CATALOG: list[dict] = [
    {"id": t.id, "label": t.label, "seconds": t.seconds} for t in ALL
]


def get(name: str | None) -> Transition:
    """Resolve a transition by name, degrading to a cut for anything unknown.

    Unlike a ratio or a template id, an unrecognised transition name changes how
    a boundary *feels* and never what the video contains — so it degrades quietly
    here and the loader records the substitution as a repair. A model inventing
    `"swoosh"` should cost a cut, not a failed render.
    """
    return REGISTRY.get(name or DEFAULT, CUT)


def known(name: str | None) -> bool:
    """Whether `name` is in the vocabulary — used to report repairs, not to gate."""
    return (name or DEFAULT) in REGISTRY


def names() -> list[str]:
    return list(REGISTRY)
