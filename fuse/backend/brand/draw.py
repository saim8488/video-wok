"""Drawing primitives for brand beat templates.

Pillow does the authoring, ffmpeg does the compositing. That split is
deliberate: `caption_service` already paid for the alternative once — one
`drawtext` filter per word hit ffmpeg's command-length and filter-chain limits
and had to be rewritten onto libass. A stat card with three animated elements
is a filtergraph nobody can debug, and a few hundred lines of Pillow that
anyone can step through.

Two rules hold everywhere in this module:

1. **Measure before you draw.** Every text call resolves to a concrete box
   first, so the linter can assert it fits and sits inside the safe area
   without rendering anything. Text that overflows its container is the single
   most common way generated graphics look broken.
2. **Nothing knows the frame size.** Callers pass a `Canvas` and work in its
   fractional units, so one template renders correctly at all four ratios.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from config import FONTS_DIR

Color = str | tuple

# Fallbacks used when assets/fonts has nothing better. Arial Black is what
# `caption_service.ensure_fonts()` copies in, so it is always present — but it
# is a *caption* face, and leaning on it for every card is why generated
# graphics tend to look generic. Dropping a proper grotesque into
# assets/fonts/ is the cheapest visual upgrade available to this pipeline.
_WEIGHT_FILES = {
    "black":   ("ariblk.ttf", "Arial-Black.ttf", "Montserrat-ExtraBold.ttf", "Inter-Black.ttf"),
    "bold":    ("arialbd.ttf", "Arial-Bold.ttf", "Montserrat-Bold.ttf", "Inter-Bold.ttf"),
    "regular": ("arial.ttf", "Arial.ttf", "Inter-Regular.ttf"),
}


def _font_path(weight: str) -> Path | None:
    """First matching font file for a weight, else any font in the dir."""
    candidates = _WEIGHT_FILES.get(weight, ())
    for name in candidates:
        p = FONTS_DIR / name
        if p.exists():
            return p
    # Any font beats no font — a wrong weight still renders, a missing file
    # raises inside the render loop where it costs the whole beat.
    for pattern in ("*.ttf", "*.otf"):
        found = sorted(FONTS_DIR.glob(pattern))
        if found:
            return found[0]
    return None


@lru_cache(maxsize=256)
def load_font(size: int, weight: str = "black") -> ImageFont.FreeTypeFont:
    """Load a font at a pixel size. Cached — this is called per element per frame."""
    size = max(1, int(size))
    path = _font_path(weight)
    if path is None:
        return ImageFont.load_default(size)
    return ImageFont.truetype(str(path), size)


# ── Colour ──────────────────────────────────────────────────────────────────

def rgba(color: Color, alpha: float | None = None) -> tuple[int, int, int, int]:
    """Normalise #RGB / #RRGGBB / #RRGGBBAA / tuple into an RGBA tuple.

    `alpha` (0..1) multiplies whatever alpha the colour already carries, so
    fading an element never needs the caller to rebuild its colour.
    """
    if isinstance(color, str):
        h = color.lstrip("#")
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        if len(h) == 6:
            h += "ff"
        if len(h) != 8:
            raise ValueError(f"Bad colour {color!r}")
        out = tuple(int(h[i:i + 2], 16) for i in (0, 2, 4, 6))
    else:
        out = tuple(color)
        if len(out) == 3:
            out = out + (255,)
        elif len(out) != 4:
            raise ValueError(f"Bad colour {color!r}")
    if alpha is not None:
        out = out[:3] + (max(0, min(255, round(out[3] * alpha))),)
    return out  # type: ignore[return-value]


def luminance(color: Color) -> float:
    """Relative luminance 0..1 (WCAG). Drives automatic text-on-fill choices."""
    r, g, b, _ = rgba(color)

    def lin(c: float) -> float:
        c /= 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contrast_ratio(a: Color, b: Color) -> float:
    """WCAG contrast ratio between two colours (1.0 .. 21.0).

    The linter's readability check. Large display type wants >= 3.0; anything
    at body size wants >= 4.5.
    """
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def readable_on(background: Color, light: Color = "#FFFFFF", dark: Color = "#0A0A0A") -> Color:
    """Pick whichever of light/dark reads better on `background`."""
    return dark if contrast_ratio(background, dark) >= contrast_ratio(background, light) else light


# ── Text measurement and fitting ────────────────────────────────────────────

@dataclass
class FittedText:
    """A text block resolved to concrete lines, size and pixel extent.

    Produced before anything is drawn so callers (and the linter) can assert
    the block fits its container. `overflow` is True when even the minimum
    size could not contain the text — the template then decides whether to
    truncate, drop a slot, or degrade, rather than silently drawing outside
    its box.
    """

    lines: list[str]
    font: ImageFont.FreeTypeFont
    size: int
    width: int
    height: int
    line_height: int
    tracking: int
    ascent: int = 0          # baseline offset from the top of a line box
    overflow: bool = False


def text_width(text: str, font: ImageFont.FreeTypeFont, tracking: int = 0) -> int:
    """Advance width of a string, including letter-spacing."""
    if not text:
        return 0
    w = int(font.getlength(text))
    return w + tracking * (len(text) - 1) if tracking else w


def _wrap(text: str, font: ImageFont.FreeTypeFont, max_w: int, tracking: int) -> list[str]:
    """Greedy word wrap. A single word wider than the box gets its own line —
    the caller's size loop is what resolves that, not a mid-word break."""
    words, lines, cur = text.split(), [], ""
    for word in words:
        trial = f"{cur} {word}".strip()
        if cur and text_width(trial, font, tracking) > max_w:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines or [""]


def fit_text(
    text: str,
    box: tuple[int, int],
    *,
    max_size: int,
    min_size: int | None = None,
    weight: str = "black",
    tracking: float = 0.0,
    line_spacing: float = 1.08,
    upper: bool = False,
    max_lines: int | None = None,
) -> FittedText:
    """Find the largest size at which `text` fits `box` (width, height).

    Steps down from `max_size` rather than binary-searching: wrapping makes
    fit non-monotonic in ways that trip a bisection (one size smaller can
    produce an extra line and a *taller* block), and the loop is a few hundred
    microseconds on a cached font.

    `tracking` is a fraction of the type size, so letter-spacing scales with
    the text instead of collapsing at small sizes.
    """
    if upper:
        text = text.upper()
    max_w, max_h = box
    min_size = min_size or max(8, max_size // 4)

    best: FittedText | None = None
    for size in range(int(max_size), int(min_size) - 1, -2):
        font = load_font(size, weight)
        track_px = round(tracking * size)
        lines = _wrap(text, font, max_w, track_px)
        if max_lines and len(lines) > max_lines:
            continue
        line_h = round(size * line_spacing)
        block_w = max((text_width(l, font, track_px) for l in lines), default=0)
        block_h = line_h * len(lines)
        ascent = font.getmetrics()[0]
        best = FittedText(lines, font, size, block_w, block_h, line_h, track_px, ascent)
        if block_w <= max_w and block_h <= max_h:
            return best

    # Nothing fit. Return the smallest attempt flagged as overflowing so the
    # caller can degrade deliberately instead of drawing past its container.
    if best is None:
        font = load_font(min_size, weight)
        best = FittedText([text], font, min_size, text_width(text, font), min_size, min_size, 0,
                          font.getmetrics()[0])
    best.overflow = True
    return best


def draw_text_block(
    img: Image.Image,
    fitted: FittedText,
    xy: tuple[int, int],
    *,
    fill: Color = "#FFFFFF",
    anchor: str = "lt",
    align: str = "left",
    alpha: float = 1.0,
) -> tuple[int, int, int, int]:
    """Draw a fitted block and return the (l, t, r, b) box it occupies.

    `anchor` is a two-char Pillow-style code over the *block*: horizontal in
    (l, m, r) and vertical in (t, m, b). Returning the real box is what lets
    templates stack elements without recomputing the layout twice.
    """
    x, y = xy
    if anchor[0] == "m":
        x -= fitted.width // 2
    elif anchor[0] == "r":
        x -= fitted.width
    if anchor[1] == "m":
        y -= fitted.height // 2
    elif anchor[1] == "b":
        y -= fitted.height

    d = ImageDraw.Draw(img)
    color = rgba(fill, alpha)
    for i, line in enumerate(fitted.lines):
        lw = text_width(line, fitted.font, fitted.tracking)
        lx = x
        if align == "center":
            lx = x + (fitted.width - lw) // 2
        elif align == "right":
            lx = x + (fitted.width - lw)
        ly = y + i * fitted.line_height
        # Everything is positioned by BASELINE, never by ink top. Pillow's "t"
        # anchor measures from the top of whatever ink a string happens to
        # contain, so "4" and "On top of the fridge" land at different heights
        # from the same y — which is what threw the ranked-list numbers out of
        # alignment with their rows, and what floated bare periods up to cap
        # height in tracked text. Baseline positioning depends only on the font
        # metrics, so two different sizes can be aligned by arithmetic.
        if fitted.tracking:
            cx = lx
            for ch in line:
                d.text((cx, ly + fitted.ascent), ch, font=fitted.font, fill=color, anchor="ls")
                cx += int(fitted.font.getlength(ch)) + fitted.tracking
        else:
            d.text((lx, ly + fitted.ascent), line, font=fitted.font, fill=color, anchor="ls")

    return (x, y, x + fitted.width, y + fitted.height)


# ── Shapes ──────────────────────────────────────────────────────────────────

def rounded_rect(
    img: Image.Image,
    box: tuple[int, int, int, int],
    radius: int,
    fill: Color | None = None,
    outline: Color | None = None,
    width: int = 0,
    alpha: float = 1.0,
) -> None:
    """Rounded rectangle. Radius is clamped so it can never exceed the box."""
    l, t, r, b = box
    radius = max(0, min(radius, (r - l) // 2, (b - t) // 2))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle(
        box,
        radius=radius,
        fill=rgba(fill, alpha) if fill is not None else None,
        outline=rgba(outline, alpha) if outline is not None else None,
        width=width,
    )


def drop_shadow(
    layer: Image.Image,
    *,
    blur: int = 24,
    offset: tuple[int, int] = (0, 12),
    color: Color = "#000000",
    opacity: float = 0.45,
    grow: int = 0,
) -> Image.Image:
    """Return `layer` composited over its own blurred silhouette.

    Shadows are built from the element's alpha channel on an element-sized
    canvas, never the full frame — blurring 1080x1920 once per element per
    frame is what turns a fast renderer into a slow one.

    Without this, flat fills on flat backgrounds are exactly what makes
    generated graphics read as a slide deck. It is doing a lot of the work.
    """
    pad = blur * 2 + max(abs(offset[0]), abs(offset[1])) + grow
    w, h = layer.size
    canvas = Image.new("RGBA", (w + pad * 2, h + pad * 2), (0, 0, 0, 0))

    silhouette = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    tint = Image.new("RGBA", canvas.size, rgba(color, opacity))
    mask = canvas.copy()
    mask.paste(layer, (pad + offset[0], pad + offset[1]))
    silhouette.paste(tint, (0, 0), mask.split()[3])
    silhouette = silhouette.filter(ImageFilter.GaussianBlur(blur))

    silhouette.paste(layer, (pad, pad), layer)
    return silhouette


def linear_gradient(
    size: tuple[int, int],
    start: Color,
    end: Color,
    vertical: bool = True,
) -> Image.Image:
    """Two-stop linear gradient, built with numpy rather than a per-pixel loop."""
    import numpy as np

    w, h = size
    c0 = np.array(rgba(start), dtype=np.float32)
    c1 = np.array(rgba(end), dtype=np.float32)
    n = h if vertical else w
    ramp = np.linspace(0.0, 1.0, max(n, 1), dtype=np.float32)[:, None]
    row = c0[None, :] * (1 - ramp) + c1[None, :] * ramp        # (n, 4)
    arr = np.repeat(row[:, None, :], w if vertical else h, axis=1)
    if not vertical:
        arr = arr.transpose(1, 0, 2)
    return Image.fromarray(arr.astype("uint8"), "RGBA")


def scrim(
    size: tuple[int, int],
    color: Color = "#000000",
    strength: float = 0.65,
    from_bottom: bool = True,
) -> Image.Image:
    """A transparent-to-dark gradient for laying text over photography.

    Text straight onto a photo is unreadable roughly half the time depending
    on what the shot happens to contain. A scrim makes the contrast check
    pass by construction rather than by luck.
    """
    top = rgba(color, 0.0)
    bottom = rgba(color, strength)
    return linear_gradient(size, top if from_bottom else bottom,
                           bottom if from_bottom else top, vertical=True)


# ── Images ──────────────────────────────────────────────────────────────────

def fit_image(
    img: Image.Image,
    box: tuple[int, int],
    mode: str = "cover",
    focus: tuple[float, float] = (0.5, 0.5),
) -> Image.Image:
    """Resize an image into `box` (width, height).

    `cover` fills the box and crops the overflow around `focus`; `contain`
    fits the whole image inside and leaves transparent margins. Cover is the
    default because a brand's product shot filling the frame beats the same
    shot letterboxed with bars.
    """
    bw, bh = box
    if bw <= 0 or bh <= 0:
        return Image.new("RGBA", (max(bw, 1), max(bh, 1)), (0, 0, 0, 0))

    img = img.convert("RGBA")
    iw, ih = img.size
    scale = max(bw / iw, bh / ih) if mode == "cover" else min(bw / iw, bh / ih)
    nw, nh = max(1, round(iw * scale)), max(1, round(ih * scale))
    resized = img.resize((nw, nh), Image.LANCZOS)

    out = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    fx, fy = focus
    ox = round((bw - nw) * fx)
    oy = round((bh - nh) * fy)
    out.paste(resized, (ox, oy), resized)
    return out


def paste(base: Image.Image, layer: Image.Image, xy: tuple[int, int], alpha: float = 1.0) -> None:
    """Alpha-composite `layer` onto `base` at xy, optionally faded.

    Uses alpha_composite over a padded copy rather than `paste`, because
    `paste` replaces the destination alpha instead of blending it — visible
    the moment two translucent elements overlap.
    """
    if alpha <= 0:
        return
    if alpha < 1.0:
        faded = layer.copy()
        a = faded.split()[3].point(lambda v: round(v * alpha))
        faded.putalpha(a)
        layer = faded
    x, y = xy
    if layer.size == base.size and (x, y) == (0, 0):
        base.alpha_composite(layer)
        return
    base.alpha_composite(layer, dest=(max(0, x), max(0, y))) if x >= 0 and y >= 0 else _paste_negative(base, layer, x, y)


def _paste_negative(base: Image.Image, layer: Image.Image, x: int, y: int) -> None:
    """alpha_composite has no negative dest, so crop the off-canvas part first."""
    cx, cy = max(0, -x), max(0, -y)
    cropped = layer.crop((cx, cy, layer.width, layer.height))
    if cropped.width <= 0 or cropped.height <= 0:
        return
    base.alpha_composite(cropped, dest=(max(0, x), max(0, y)))


def blank(canvas, color: Color = "#00000000") -> Image.Image:
    """A fresh transparent (or filled) RGBA frame for a canvas."""
    return Image.new("RGBA", canvas.size, rgba(color))
