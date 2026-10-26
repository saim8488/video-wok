"""Canvas geometry for brand videos — ratio-aware from the ground up.

The brainrot / explainer pipeline is hardcoded 9:16 through
`config.VIDEO_WIDTH/HEIGHT` and stays that way. Brands ask for feed and
landscape crops as well, so this pipeline treats frame size as *data* from the
first line rather than retrofitting it after a template library has been
written against 1080x1920 constants.

**Templates lay out in fractions of the frame, never in pixels.** That is the
whole reason one template can render correctly at all four ratios. It is the
same discipline `manim_scenes/vertical.py` applies for the explainer path:
fix the coordinate system independently of the pixel dimensions, and a preview
render becomes an exact preview rather than an approximation.

Safe areas are part of the canvas, not an afterthought in each template. A
graphic that lands under TikTok's action rail is broken no matter how good it
looks in isolation, and the only way to keep that check cheap is to make the
usable box the thing templates are handed.
"""
from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class SafeArea:
    """Fractions of the frame that platform chrome is expected to cover.

    Values are deliberately the *worst case* across the platforms a given
    aspect is posted to, because one asset usually goes to several. Being
    conservative costs a little composition room; being wrong costs a reshoot.
    """

    top: float
    bottom: float
    left: float
    right: float


# TikTok / Reels / Shorts stack a caption, an @handle and a CTA along the
# bottom and run the like/comment/share rail up the right edge. The bottom is
# the expensive one — it eats a fifth of the frame.
_SAFE_PORTRAIT = SafeArea(top=0.06, bottom=0.20, left=0.04, right=0.14)

# Feed posts (1:1, 4:5) are not overlaid in-app; the margins here are
# typographic breathing room plus a little slack for the caption fold.
_SAFE_FEED = SafeArea(top=0.05, bottom=0.08, left=0.05, right=0.05)

# 16:9 lands on YouTube and in-stream players: progress bar and controls along
# the bottom, occasional subtitle track just above it.
_SAFE_LANDSCAPE = SafeArea(top=0.05, bottom=0.12, left=0.05, right=0.05)


@dataclass(frozen=True)
class Canvas:
    """A frame size plus everything a template needs to lay out inside it."""

    name: str
    width: int
    height: int
    fps: int
    safe: SafeArea

    # ── Basic geometry ──────────────────────────────────────────────────────
    @property
    def size(self) -> tuple[int, int]:
        return (self.width, self.height)

    @property
    def aspect(self) -> float:
        return self.width / self.height

    @property
    def short_edge(self) -> int:
        return min(self.width, self.height)

    @property
    def long_edge(self) -> int:
        return max(self.width, self.height)

    @property
    def is_portrait(self) -> bool:
        return self.height > self.width

    @property
    def is_landscape(self) -> bool:
        return self.width > self.height

    @property
    def is_square(self) -> bool:
        return self.width == self.height

    # ── Fraction → pixel conversion ─────────────────────────────────────────
    def px(self, fx: float, fy: float) -> tuple[int, int]:
        """Fractional (0..1) frame position → integer pixel coordinates."""
        return (round(fx * self.width), round(fy * self.height))

    def w(self, fraction: float) -> int:
        """Fraction of the frame *width* in pixels."""
        return round(fraction * self.width)

    def h(self, fraction: float) -> int:
        """Fraction of the frame *height* in pixels."""
        return round(fraction * self.height)

    def unit(self, fraction: float) -> int:
        """Fraction of the SHORT edge in pixels — the scale-invariant unit.

        Type sizes, corner radii, stroke weights and padding all use this.
        Scaling those off the short edge is what stops a headline that reads
        correctly at 9:16 from becoming a billboard at 16:9: the short edge is
        the one a viewer's eye actually measures against.
        """
        return round(fraction * self.short_edge)

    # ── Usable region ───────────────────────────────────────────────────────
    @property
    def safe_box(self) -> tuple[int, int, int, int]:
        """(left, top, right, bottom) pixel box clear of platform chrome."""
        return (
            round(self.safe.left * self.width),
            round(self.safe.top * self.height),
            round((1.0 - self.safe.right) * self.width),
            round((1.0 - self.safe.bottom) * self.height),
        )

    @property
    def safe_size(self) -> tuple[int, int]:
        left, top, right, bottom = self.safe_box
        return (right - left, bottom - top)

    @property
    def center(self) -> tuple[int, int]:
        """Centre of the SAFE box, not of the frame.

        Optically centring inside the usable region is almost always what a
        template wants — the frame centre sits low once a fifth of the bottom
        is covered by platform UI.
        """
        left, top, right, bottom = self.safe_box
        return ((left + right) // 2, (top + bottom) // 2)

    def in_safe_area(self, box: tuple[int, int, int, int]) -> bool:
        """Does an (l, t, r, b) pixel box sit entirely inside the safe box?

        The linter's most-used check. Kept on the canvas so every caller asks
        the question the same way.
        """
        sl, st, sr, sb = self.safe_box
        l, t, r, b = box
        return l >= sl and t >= st and r <= sr and b <= sb

    # ── Variants ────────────────────────────────────────────────────────────
    def at_fps(self, fps: int) -> "Canvas":
        return replace(self, fps=fps)

    def preview(self, divisor: int = 4) -> "Canvas":
        """A smaller canvas with identical fractional geometry.

        Because templates lay out in fractions, a quarter-size render is a
        true preview of the full-size one rather than an approximation — the
        property that makes per-beat previews cheap enough to show on every
        option in the UI. Dimensions stay even; some encoders reject odd ones.
        """
        w = max(2, (self.width // divisor) // 2 * 2)
        h = max(2, (self.height // divisor) // 2 * 2)
        return replace(self, width=w, height=h)


# ── The offered ratios ──────────────────────────────────────────────────────
# 1080 on the short edge throughout: it is the delivery standard every target
# platform re-encodes from, and keeping it constant means `unit()` returns the
# same pixel size for the same fraction across all four.
RATIOS: dict[str, Canvas] = {
    "9:16": Canvas("9:16", 1080, 1920, 30, _SAFE_PORTRAIT),
    "4:5":  Canvas("4:5",  1080, 1350, 30, _SAFE_FEED),
    "1:1":  Canvas("1:1",  1080, 1080, 30, _SAFE_FEED),
    "16:9": Canvas("16:9", 1920, 1080, 30, _SAFE_LANDSCAPE),
}

DEFAULT_RATIO = "9:16"


def get(ratio: str | None = None, fps: int | None = None) -> Canvas:
    """Look up a canvas by ratio name. Unknown names raise rather than default.

    Silently falling back to 9:16 would let a typo in a timeline produce a
    plausible-looking video at the wrong aspect — exactly the class of quiet
    wrongness this pipeline is built to avoid.
    """
    key = ratio or DEFAULT_RATIO
    if key not in RATIOS:
        raise ValueError(f"Unknown ratio {key!r}. Available: {', '.join(RATIOS)}")
    canvas = RATIOS[key]
    return canvas.at_fps(fps) if fps else canvas


def names() -> list[str]:
    """Ratio ids, portrait first — the order the UI should offer them in."""
    return list(RATIOS)
