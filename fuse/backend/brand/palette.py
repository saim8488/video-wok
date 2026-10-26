"""Per-beat colour, sampled from the asset actually on screen.

There is deliberately **no stored brand palette and no setup wizard**. If a
client uploads their footage, their packaging and their logo, those assets
already carry the identity — asking someone to also type six hex codes is a
setup step that earns nothing.

What the assets do *not* carry is the colour of the pixels this pipeline
authors: text fills, card surfaces, underlines, bars, transition flashes. Those
get sampled from the asset in the beat, so type on a beat showing a red package
harmonises with that package and re-harmonises by itself when the packaging
changes.

A locked accent stays available for the brand whose guidelines genuinely
require one — but it is an override supplied when asked for, never a field
someone has to fill in before they can start.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from PIL import Image

from brand.draw import Color, contrast_ratio, luminance, readable_on, rgba

# Minimum contrast between body text and whatever sits behind it. 4.5 is the
# WCAG AA threshold for normal text; display type gets checked against 3.0
# separately by the linter. Sampling can produce a beautiful accent that is
# unreadable on the surface it landed on, so this is enforced rather than hoped.
MIN_TEXT_CONTRAST = 4.5


@dataclass(frozen=True)
class Palette:
    """The colours one beat draws with."""

    bg: str          # frame backdrop when no footage sits behind the graphic
    surface: str     # cards, chips, bars
    fg: str          # primary type
    muted: str       # secondary type, rules, de-emphasised detail
    accent: str      # the one colour that carries the brand in this beat
    on_accent: str   # type placed on top of the accent

    def with_accent(self, accent: Color | None) -> "Palette":
        """Override just the accent, keeping everything else consistent."""
        if not accent:
            return self
        acc = _hex(accent)
        return replace(self, accent=acc, on_accent=_hex(readable_on(acc)))


def _hex(color: Color) -> str:
    r, g, b, _ = rgba(color)
    return f"#{r:02X}{g:02X}{b:02X}"


def _saturation(color: Color) -> float:
    r, g, b, _ = rgba(color)
    mx, mn = max(r, g, b), min(r, g, b)
    return 0.0 if mx == 0 else (mx - mn) / mx


def default() -> Palette:
    """Neutral palette used when a beat has no asset to sample from.

    Near-black rather than pure black: pure #000 crushes against the platform
    letterbox on some players and removes any room for a darker shadow.
    """
    return Palette(
        bg="#0E1013",
        surface="#1A1D23",
        fg="#FFFFFF",
        muted="#9AA1AC",
        accent="#FFFFFF",
        on_accent="#0A0A0A",
    )


def from_image(img: Image.Image, *, locked_accent: Color | None = None) -> Palette:
    """Derive a beat palette from the asset that beat displays.

    Quantises to a handful of clusters rather than averaging: an average over
    a photograph reliably produces mud, while the dominant clusters are the
    colours a viewer would actually name if asked what is on screen.

    Accent selection scores clusters on saturation first and frequency second.
    The largest cluster in a product shot is usually the backdrop — white
    seamless, a wooden table — which is exactly the colour that should *not*
    become the brand accent.
    """
    if locked_accent:
        return default().with_accent(locked_accent)

    small = img.convert("RGB").resize((128, 128), Image.BILINEAR)
    quantized = small.quantize(colors=8, method=Image.MEDIANCUT)
    palette = quantized.getpalette() or []
    counts = sorted(quantized.getcolors() or [], reverse=True)
    if not counts:
        return default()

    total = sum(c for c, _ in counts) or 1
    clusters: list[tuple[float, str, float, float]] = []   # score, hex, share, lum
    for count, index in counts:
        r, g, b = palette[index * 3: index * 3 + 3]
        hexed = f"#{r:02X}{g:02X}{b:02X}"
        share = count / total
        sat, lum = _saturation(hexed), luminance(hexed)
        # Mid-luminance is weighted up: a near-black or blown-out cluster makes
        # a poor accent no matter how much of the frame it covers.
        mid = 1.0 - abs(lum - 0.45) / 0.55
        clusters.append((sat * 2.0 + share * 0.6 + max(mid, 0) * 0.8, hexed, share, lum))

    clusters.sort(reverse=True)
    accent = clusters[0][1]

    # Backdrop comes from the darkest substantial cluster, pulled well down so
    # it reads as a ground rather than competing with the asset.
    dark = min(clusters, key=lambda c: c[3])[1]
    bg = _mix_hex(dark, "#000000", 0.55)
    surface = _mix_hex(bg, "#FFFFFF", 0.10)

    fg = _hex(readable_on(surface))
    if contrast_ratio(surface, fg) < MIN_TEXT_CONTRAST:
        fg = "#FFFFFF" if luminance(surface) < 0.5 else "#0A0A0A"
    muted = _mix_hex(fg, surface, 0.45)

    return Palette(
        bg=bg,
        surface=surface,
        fg=fg,
        muted=muted,
        accent=accent,
        on_accent=_hex(readable_on(accent)),
    )


def _mix_hex(a: Color, b: Color, amount: float) -> str:
    ra, ga, ba, _ = rgba(a)
    rb, gb, bb, _ = rgba(b)
    m = lambda x, y: round(x + (y - x) * amount)  # noqa: E731
    return f"#{m(ra, rb):02X}{m(ga, gb):02X}{m(ba, bb):02X}"


def on_surface(pal: Palette, *surfaces: Color) -> Palette:
    """Return `pal` with every type colour legible on *all* of `surfaces`.

    Sampling picks the accent for saturation, which is right — but it picks it
    from the *asset*, and the type gets drawn on whatever ground the beat happens
    to have. A teal sampled from a photograph is a fine accent and 1.3:1 against a
    scrimmed backdrop, which is a beat nobody can read.

    Several grounds, because one beat has more than one: type sits directly on the
    frame ground *and* on cards and chips drawn in `surface`, and an accent that
    clears one can miss the other by a full point. Applied once per beat rather
    than per element, so a template never has to remember to ask — `Comparison`
    was calling `ensure_readable` by hand for its panel labels and was the only
    one that did.

    The grounds are corrected in sequence, which is only valid because they all
    sit on the same side of mid-luminance: `surface` is `bg` mixed a tenth of the
    way to white, so a colour pushed lighter to clear one has *more* contrast
    against the other, never less. Grounds either side of mid-grey would need
    picking rather than chaining.

    Everything is held to the 4.5 body threshold rather than the 3.0 display one.
    A palette cannot know what size a template will set its type at, and the same
    accent carries both a 34%-of-frame stat and a small tracked kicker — so the
    stricter bar is the only one correct for both.
    """
    def legible(color: Color) -> str:
        out = _hex(color)
        for ground in surfaces:
            out = ensure_readable(out, ground)
        return out

    accent = legible(pal.accent)
    return replace(
        pal,
        fg=legible(pal.fg),
        muted=legible(pal.muted),
        accent=accent,
        # Recomputed, not carried over: lightening an accent to clear the ground
        # can flip which of white/near-black reads on top of it, and chips draw
        # their label in `on_accent`.
        on_accent=_hex(readable_on(accent)),
    )


def ensure_readable(fg: Color, on: Color, minimum: float = MIN_TEXT_CONTRAST) -> str:
    """Push `fg` toward white or black until it clears `minimum` against `on`.

    Sampling occasionally yields a legitimately on-brand pairing that simply
    cannot be read. Degrading the colour is the right trade — an unreadable
    beat has no value at all, and this is cheaper than failing the render.
    """
    if contrast_ratio(fg, on) >= minimum:
        return _hex(fg)
    target = "#FFFFFF" if luminance(on) < 0.5 else "#000000"
    best = _hex(fg)
    for step in range(1, 11):
        candidate = _mix_hex(fg, target, step / 10)
        best = candidate
        if contrast_ratio(candidate, on) >= minimum:
            break
    return best
