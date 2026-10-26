"""Easing curves and the time helpers templates animate with.

Everything a template animates goes through `track()`, which turns a wall-clock
time inside a beat into a 0..1 progress value with a curve applied. Keeping
that in one place means a template never sees a frame index and never has to
know the fps — the same spec renders identically at 30fps, at 60fps, and at
preview size.

Curve choice is most of what separates motion that reads as designed from
motion that reads as a PowerPoint transition. Linear is almost never right for
anything a viewer watches enter the frame.
"""
from __future__ import annotations

import math
from typing import Callable


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


# ── Curves ──────────────────────────────────────────────────────────────────
# All take and return 0..1. `out` curves decelerate into their target and are
# the default for anything entering frame; `in_out` suits moves between two
# resting states; `back` overshoots slightly, which is what makes a pop feel
# like it has weight rather than just appearing.

def linear(t: float) -> float:
    return t


def out_quad(t: float) -> float:
    return 1.0 - (1.0 - t) ** 2


def out_cubic(t: float) -> float:
    return 1.0 - (1.0 - t) ** 3


def out_quint(t: float) -> float:
    return 1.0 - (1.0 - t) ** 5


def in_cubic(t: float) -> float:
    return t ** 3


def in_out_cubic(t: float) -> float:
    return 4 * t ** 3 if t < 0.5 else 1 - ((-2 * t + 2) ** 3) / 2


def out_expo(t: float) -> float:
    """Very fast start, long settle. The 'snappy' curve for hard cuts."""
    return 1.0 if t >= 1.0 else 1.0 - math.pow(2, -10 * t)


def out_back(t: float, overshoot: float = 1.70158) -> float:
    """Overshoots past 1 then settles. Use sparingly — it reads as playful."""
    c3 = overshoot + 1
    return 1 + c3 * (t - 1) ** 3 + overshoot * (t - 1) ** 2


def out_elastic(t: float) -> float:
    """Springy overshoot with a couple of oscillations."""
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0
    c4 = (2 * math.pi) / 3
    return math.pow(2, -10 * t) * math.sin((t * 10 - 0.75) * c4) + 1


CURVES: dict[str, Callable[[float], float]] = {
    "linear":       linear,
    "out_quad":     out_quad,
    "out_cubic":    out_cubic,
    "out_quint":    out_quint,
    "in_cubic":     in_cubic,
    "in_out_cubic": in_out_cubic,
    "out_expo":     out_expo,
    "out_back":     out_back,
    "out_elastic":  out_elastic,
}

DEFAULT_CURVE = "out_cubic"


def curve(name: str | None) -> Callable[[float], float]:
    """Resolve a curve by name, falling back to the default for unknown names.

    Unlike ratios, an unrecognised curve name degrades quietly on purpose: it
    changes how a move *feels*, never whether the output is correct, so a
    model inventing `"smooth"` should cost a slightly different motion rather
    than a failed render.
    """
    return CURVES.get(name or DEFAULT_CURVE, CURVES[DEFAULT_CURVE])


# ── Time → progress ─────────────────────────────────────────────────────────

def track(
    t: float,
    start: float,
    duration: float,
    curve_name: str | None = DEFAULT_CURVE,
) -> float:
    """Progress 0..1 of an animation starting at `start` and lasting `duration`.

    Clamped at both ends, so a template can ask for the state of a move that
    has not begun (0.0) or finished long ago (1.0) without special-casing.
    A non-positive duration snaps straight to 1.0 rather than dividing by zero.
    """
    if duration <= 0:
        return 1.0 if t >= start else 0.0
    return curve(curve_name)(clamp01((t - start) / duration))


def mix(a: float, b: float, p: float) -> float:
    """Interpolate a → b at progress p. p is NOT clamped.

    Overshooting curves (`out_back`, `out_elastic`) return values outside 0..1
    by design, and clamping here would silently flatten exactly the motion
    those curves exist to produce.
    """
    return a + (b - a) * p


def mix_int(a: float, b: float, p: float) -> int:
    return round(mix(a, b, p))


def stagger(index: int, step: float, base: float = 0.0) -> float:
    """Start time for item `index` in a sequence that enters one after another.

    A list whose rows all arrive together reads as a slide; the same rows
    offset by 60-90ms read as being placed.
    """
    return base + index * step
