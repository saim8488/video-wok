"""
3Blue1Brown-flavoured look, in one place.

Manim Community inherited its default palette from 3b1b directly (BLUE is
#58C4DD, his blue), so the theme here is mostly about typography, weight, and
the fitting rules a 9:16 frame needs — not about redefining colours.

Fonts are chosen from what Pango can actually see on this machine (the probe
enumerates them). Arial Black is NOT a Pango family here — it resolves as Arial
at heavy weight, which is what SANS_BOLD does, keeping titles close to the
burned-in caption typeface without a font-matching gamble.
"""
from manim import (
    BLUE, BOLD, GREEN, GREY_B, RED, WHITE, YELLOW,
)

FONT_SANS = "Arial"
FONT_MONO = "Consolas"
SANS_BOLD = BOLD

# Semantic roles rather than raw colours, so a beat says what it means and the
# palette can move without touching every template.
C_TEXT = WHITE
C_MUTED = GREY_B
C_ACCENT = BLUE        # the 3b1b blue — structure, axes, primary shapes
C_EMPHASIS = YELLOW    # the thing the narration is pointing at right now
C_POSITIVE = GREEN
C_NEGATIVE = RED

# Font sizes tuned for a 8.0-unit-wide frame viewed on a phone. A 9:16 short is
# watched much smaller than a 16:9 lecture, so everything runs larger than
# Manim's defaults would suggest.
SIZE_TITLE = 52
SIZE_BODY = 34
SIZE_MATH = 46
SIZE_LABEL = 26
SIZE_CODE = 20


def fit(mobject, max_width: float, max_height: float | None = None):
    """
    Scale a mobject down to fit a box. Never scales up.

    Every template runs its content through this before placing it. A 9:16 frame
    is 8.0 units wide against the 14.2 a Manim mobject's defaults assume, so
    anything text-heavy overflows horizontally unless it is explicitly fitted —
    and an overflow reads as a broken video, not a styling nit.
    """
    if mobject.width > max_width:
        mobject.scale_to_fit_width(max_width)
    if max_height is not None and mobject.height > max_height:
        mobject.scale_to_fit_height(max_height)
    return mobject
