"""Brand beat templates — the visual vocabulary the model gets to choose from.

The model picks a template id and fills its slots. It never writes drawing
code. The explainer pipeline's `manim_scenes/templates.py` exists for the same
reason and its history is the argument: a hand-picked `y_range` once let a
plotted curve run clean off the frame while the render still exited 0 at the
correct resolution and duration. Generated code reproduces that class of
silent wrongness freely; a template cannot.

Two structural rules, both load-bearing:

**Layout is separate from drawing.** `layout()` measures every element and
returns concrete boxes without rendering a pixel, so the linter can assert that
text fits and sits inside the safe area before a single frame is encoded.
`draw()` then animates those boxes. Discovering an overflow at frame 200 costs
the whole beat; discovering it in `layout()` costs nothing.

**Every slot is optional.** A template handed nothing but a headline renders a
headline. There is no required field anywhere in this file, because the model
picks the template *after* seeing what assets exist, and a format that demands
six images from a client who uploaded two is a format that fails.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from PIL import Image

from brand import clip as clip_mod
from brand import draw, ease
from brand.canvas import Canvas
from brand.palette import Palette, default as default_palette, ensure_readable, on_surface


@dataclass
class Element:
    """One laid-out piece of a beat, measured before anything is drawn."""

    name: str
    kind: str                       # "text" | "image" | "shape"
    box: tuple[int, int, int, int]  # l, t, r, b in pixels
    overflow: bool = False
    on: str | None = None           # colour behind it, for the contrast check
    color: str | None = None        # colour of the thing itself
    display: bool = True            # False for elements exempt from safe-area checks


# Amplitude of the idle float, as a fraction of the canvas short edge. Content
# travels from +IDLE_FLOAT to -IDLE_FLOAT across the beat. `lint` inflates every
# box by this before checking the safe area, so the float can never be what
# pushes an element under platform chrome.
IDLE_FLOAT = 0.008

# How dark the scrim over client footage is. **Not a schema field.** The scrim is
# what makes the contrast check pass by construction rather than by luck, so
# exposing it would hand the model a dial whose only use is producing an
# unreadable beat. Fixed here, adjustable only by editing this line.
BACKDROP_SCRIM = 0.70

# Closed vocabulary for how a still backdrop moves under a beat, mapping progress
# through the beat to (zoom factor, horizontal position as a 0..1 fraction of the
# overscan). A locked-off still behind moving type reads as a slide; every option
# here therefore moves, including `hold`, which only holds its *zoom*.
#
# Everything is overscanned so there is slack to pan into. Without it a pan
# exposes the frame edge, which is the one failure a viewer notices immediately.
BG_MOTIONS: dict[str, "callable"] = {
    "push_in":   lambda p: (ease.mix(1.02, 1.08, p), 0.5),
    "pull_out":  lambda p: (ease.mix(1.08, 1.02, p), 0.5),
    "hold":      lambda p: (1.04, 0.5),
    "pan_left":  lambda p: (1.10, ease.mix(1.0, 0.0, p)),
    "pan_right": lambda p: (1.10, ease.mix(0.0, 1.0, p)),
}

DEFAULT_BG_MOTION = "push_in"
BG_FITS = ("cover", "contain")

# Largest zoom any motion reaches. The backdrop is pre-scaled to this size ONCE
# and each frame crops a window out of it, rather than resampling the original
# asset every frame — see `_backdrop_source`.
MAX_BG_ZOOM = max(max(m(0.0)[0], m(1.0)[0]) for m in BG_MOTIONS.values())


@dataclass
class BeatTemplate:
    """Base class. Subclasses implement `_layout()` and `_draw()`."""

    spec: dict
    canvas: Canvas
    duration: float
    palette: Palette = field(default_factory=default_palette)
    backdrop: Image.Image | None = None
    # Set when the backdrop is a client clip: `clip.ClipInfo`, alongside a poster
    # frame in `backdrop`. Both, never one — see `timeline.Background`. Every
    # surface that wants a *picture* of this beat keeps reading `backdrop`, and
    # only `_backdrop_frame` knows there is a decoder.
    backdrop_clip: object | None = None
    # A `mark.Plan` when this beat sticks the brand's mark to something moving in
    # that footage, else None. Resolved by `timeline._mark_plan`, because solving
    # it means reading a track off disk — the same reason the decoder and the
    # laid-out elements are built once per instance and not once per frame.
    mark: object | None = None
    idle_float: bool = True
    bg_fit: str = "cover"
    bg_motion: str = DEFAULT_BG_MOTION

    # Declared WITHOUT annotations on purpose. An annotated attribute in a
    # dataclass becomes a field, and `__init__` then writes the base default
    # over whatever a subclass set — so `LowerThird.anchored = True` was
    # silently False on every instance. Plain class attributes override
    # normally and stay out of the constructor.
    id = "base"
    label = "Base"
    # False means "should be optically centred in the content box", which the
    # linter enforces. True exempts a template that belongs against an edge.
    anchored = False      # vertical
    anchored_x = False    # horizontal — set by left/right-aligned templates

    _elements: list[Element] | None = field(default=None, init=False, repr=False)
    # Built once per instance and reused across every frame of the beat. Both are
    # identical on every frame, and rebuilding them was most of the render cost.
    _bg_source: Image.Image | None = field(default=None, init=False, repr=False)
    _bg_decoder: object | None = field(default=None, init=False, repr=False)
    _scrim_layer: Image.Image | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        # The palette is sampled from an asset; the type is drawn on whatever
        # ground this beat happens to have. Those are not the same question, and
        # a saturated accent lifted off a photograph is regularly unreadable over
        # a scrimmed version of that same photograph — measured at 1.3:1 for a
        # stat value, which is invisible. Harmonising once here means no template
        # has to remember to ask, and the linter's contrast check then compares
        # against exactly the colours that will be drawn. Both grounds are passed:
        # the frame's, and the card/chip fill that half these templates set type
        # on — an accent can clear one and miss the other by a full point.
        self.palette = on_surface(self.palette, self._surface_behind(), self.palette.surface)

    # ── Public API ──────────────────────────────────────────────────────────
    def layout(self) -> list[Element]:
        """Measure everything. Cached — called by the linter and by every frame."""
        if self._elements is None:
            self._elements = self._layout()
        return self._elements

    def frame(self, t: float) -> Image.Image:
        """Render the beat at `t` seconds from its start.

        Content is drawn to its own transparent layer and composited with a
        slow vertical float. Templates whose entry animation completes early
        would otherwise hold a pixel-identical frame for the rest of the beat —
        measured at two thirds of a 3s beat for `comparison` and `lower_third`,
        which reads as a slide dropped into a video. The float is a few pixels
        over several seconds: invisible as movement, decisive in stopping the
        frame from looking frozen.
        """
        base = self._backdrop_frame(t)
        self.layout()
        content = draw.blank(self.canvas)
        self._draw(content, max(0.0, t))
        draw.paste(base, content, (0, self.idle_offset(t)))
        return base

    def idle_offset(self, t: float) -> int:
        """Vertical float in pixels at time `t`, centred on the resting layout."""
        if not self.idle_float:
            return 0
        amp = self.canvas.unit(IDLE_FLOAT)
        progress = ease.track(t, 0.0, max(self.duration, 0.01), "in_out_cubic")
        return round(ease.mix(amp, -amp, progress))

    # ── Helpers available to subclasses ─────────────────────────────────────
    def slot(self, name: str, fallback=None):
        """Read a slot. Blank strings count as absent — models emit them often."""
        value = self.spec.get(name, fallback)
        if isinstance(value, str) and not value.strip():
            return fallback
        return value

    def slots(self, name: str, limit: int | None = None) -> list:
        """Read a list slot, tolerating a single value or None."""
        value = self.spec.get(name)
        if value is None:
            return []
        items = value if isinstance(value, (list, tuple)) else [value]
        items = [i for i in items if i not in (None, "")]
        return items[:limit] if limit else items

    @property
    def content_box(self) -> tuple[int, int, int, int]:
        """The usable region: symmetric horizontally, inset for the idle float.

        **The safe box is not symmetric and must not be composed in directly.**
        At 9:16 it insets 4% on the left and 14% on the right to clear TikTok's
        action rail, so its centre sits 54px left of the frame centre — and
        every template centring on it put its content visibly off to one side.
        The other three ratios are already symmetric, which is why the problem
        only showed at 9:16.

        Both horizontal margins are therefore taken as the LARGER of the two.
        Composition stays centred on the real frame centre and still clears the
        rail; the cost is some usable width on the unobstructed side, which is
        the correct trade — an off-centre layout is visible to everyone, and a
        slightly narrower one is visible to nobody.

        Vertically the box is inset by the idle-float amplitude so templates
        that fill their region edge to edge cannot be carried under platform
        chrome by the float itself.
        """
        l, t, r, b = self.canvas.safe_box
        pad = self.canvas.unit(IDLE_FLOAT) if self.idle_float else 0
        inset = max(l, self.canvas.width - r)
        return (inset, t + pad, self.canvas.width - inset, b - pad)

    @property
    def content_size(self) -> tuple[int, int]:
        l, t, r, b = self.content_box
        return (r - l, b - t)

    def stack_top(self, total_height: int) -> int:
        """Top y for a stack of `total_height` centred in the content box.

        Templates must centre the WHOLE composed group, not their largest
        element. Anchoring the headline on the frame centre and hanging a
        label, a note and a chip beneath it puts the visual mass low every
        time — measured at 36% dead space above versus 16% below on
        `stat_card`, and the reverse on anything that stacks downward from the
        top. Both read as "not centred" even though each individual element
        was placed exactly where it was asked to go.
        """
        _, top, _, bottom = self.content_box
        return top + max(0, ((bottom - top) - total_height) // 2)

    def _flow_clamp(self, y: int, height: int) -> int:
        """Keep an element flowing down the frame inside the content box.

        Elements placed at a fixed offset from the centre run out of room on
        the short ratios long before they do at 9:16 — this is what put the
        CTA chip under the fold at 1:1 and the price tag under it at 16:9.
        """
        return min(y, self.content_box[3] - height)

    def _backdrop_frame(self, t: float) -> Image.Image:
        """Fill the frame: client footage if supplied, otherwise the palette ground.

        The backdrop always moves. A locked-off still behind moving type reads as
        a slide; a couple of percent of drift over a beat is invisible as motion
        but reads as production value. Which move comes from `BG_MOTIONS`, and
        the vocabulary has no "static" member for that reason.
        """
        c = self.canvas
        if self.backdrop_clip is not None:
            return self._clip_frame(t)
        if self.backdrop is None:
            return draw.blank(c, self.palette.bg)

        progress = ease.track(t, 0.0, max(self.duration, 0.01), "linear")
        motion = BG_MOTIONS.get(self.bg_motion, BG_MOTIONS[DEFAULT_BG_MOTION])
        zoom, x_frac = motion(progress)

        # A window is CROPPED out of the pre-scaled source and resampled to the
        # frame, rather than the original asset being resized every frame.
        # Resampling a 1440x2560 client photo per frame cost 13ms and dropped the
        # renderer from 0.70x realtime to 0.26x — nearly two thirds of the render
        # was spent rescaling a backdrop that sits behind a 70% scrim.
        source = self._backdrop_source()
        sw, sh = source.size
        # The window shrinks as the zoom grows: at MAX_BG_ZOOM it is the whole
        # source, so every resample here is a downscale of at most ~8%. That is
        # why BILINEAR is correct — at these ratios it is indistinguishable from
        # LANCZOS and several times cheaper.
        win_w = max(1, round(c.width * MAX_BG_ZOOM / zoom))
        win_h = max(1, round(c.height * MAX_BG_ZOOM / zoom))
        # Position is expressed as a fraction of the OVERSCAN rather than in
        # pixels, so the same pan reads the same at every ratio — at 16:9 the
        # slack is much wider than at 9:16 and a fixed pixel offset would be a
        # different gesture in each.
        left = round((sw - win_w) * x_frac)
        top = (sh - win_h) // 2
        window = source.crop((left, top, left + win_w, top + win_h))

        img = draw.blank(c, self.palette.bg)
        draw.paste(img, window.resize(c.size, Image.BILINEAR), (0, 0))

        # Text over photography is unreadable roughly half the time depending
        # on what the shot contains. The scrim makes the contrast check pass by
        # construction instead of by luck.
        draw.paste(img, self._scrim(), (0, 0))
        return img

    def _clip_frame(self, t: float) -> Image.Image:
        """One frame of a moving backdrop, scrimmed like a still one.

        **No zoom and no pan.** `BG_MOTIONS` exists because a locked-off still
        behind moving type reads as a slide, which is not a problem footage has;
        panning over a shot that is already moving is two gestures fighting for
        the same frame. The loader therefore records `hold` for a clip and this
        path ignores the move entirely, which is also what makes a clip cheap:
        with no overscan to leave slack for, the decoder can scale straight to
        the canvas and nothing is resampled per frame.

        Everything after the fill is identical to the still path, deliberately —
        the same scrim at the same strength, so the contrast the linter measured
        against a poster frame is the contrast the render actually has.
        """
        c = self.canvas
        if self._bg_decoder is None:
            self._bg_decoder = clip_mod.Decoder(self.backdrop_clip, c.size, self.bg_fit)
        img = draw.blank(c, self.palette.bg)
        # Past the end of the clip the decoder holds its last frame. That freeze
        # is reported by `lint.check_timeline` from the document alone, before
        # anybody renders — the renderer's job here is to be predictable.
        draw.paste(img, self._bg_decoder.frame_at(t), (0, 0))
        img = self._mark_frame(img)
        draw.paste(img, self._scrim(), (0, 0))
        return img

    def _mark_frame(self, img: Image.Image) -> Image.Image:
        """Stick the brand's mark to the plate, if this beat has one.

        **Under the scrim, not over it.** A mark on a van is lit by the scene the
        van is in, and the scrim is what stands in for that scene being darker
        than the graphics need. Compositing it on top would make it the one thing
        in the frame that is not in the shot — and would also break the contrast
        the linter measured, which is taken against the scrimmed ground.

        The frame index comes from the decoder rather than from the clock. They
        agree almost always, which is the problem: `round(t * fps)` disagrees by
        one frame near a boundary, and a mark one frame ahead of the surface it
        is stuck to slides visibly on exactly the fast motion match-move exists
        for. `Decoder.shown_time` is what was actually drawn.
        """
        if self.mark is None or self._bg_decoder is None:
            return img
        fps = self.mark.track.fps or self.canvas.fps
        source_frame = round(self._bg_decoder.shown_time * fps)
        quad = self.mark.quad_for(source_frame, self._bg_decoder.project)
        if quad is None:
            # Outside the tracked range: nothing is drawn, and `lint` has already
            # said how many seconds of the beat that costs.
            return img
        from brand import mark as mark_mod
        return mark_mod.stamp(img, self.mark.logo, quad, blend=self.mark.blend)

    def close(self) -> None:
        """Release the clip's file handle, if this beat holds one.

        A still costs nothing to hold and a decoder holds an open file. On
        Windows that keeps the asset locked, so a harness that builds a kit and
        deletes it in a `finally` fails on a permission error nowhere near the
        cause. `Timeline.release()` is what calls this.
        """
        if self._bg_decoder is not None:
            self._bg_decoder.close()
            self._bg_decoder = None

    def _backdrop_source(self) -> Image.Image:
        """The backdrop scaled once to the largest size any motion asks for."""
        if self._bg_source is None:
            c = self.canvas
            fit = self.bg_fit if self.bg_fit in BG_FITS else "cover"
            self._bg_source = draw.fit_image(
                self.backdrop,
                (round(c.width * MAX_BG_ZOOM), round(c.height * MAX_BG_ZOOM)),
                mode=fit)
        return self._bg_source

    def _scrim(self) -> Image.Image:
        """The scrim gradient, built once. It is identical on every frame."""
        if self._scrim_layer is None:
            self._scrim_layer = draw.scrim(self.canvas.size, "#000000", BACKDROP_SCRIM)
        return self._scrim_layer

    def _surface_behind(self) -> str:
        """Colour the linter should check text contrast against."""
        return "#0A0A0A" if self.backdrop is not None else self.palette.bg

    # ── Subclass hooks ──────────────────────────────────────────────────────
    def _layout(self) -> list[Element]:
        raise NotImplementedError

    def _draw(self, img: Image.Image, t: float) -> None:
        raise NotImplementedError


# ── Shared bits of visual language ──────────────────────────────────────────

def _accent_bar(img, canvas: Canvas, box, palette: Palette, progress: float, thickness=None) -> None:
    """A short accent rule that wipes in. The cheapest brand signal available."""
    l, t, r, b = box
    thickness = thickness or canvas.unit(0.014)
    width = round((r - l) * ease.clamp01(progress))
    if width <= 0:
        return
    draw.rounded_rect(img, (l, t, l + width, t + thickness), thickness // 2, fill=palette.accent)


def _chip_metrics(canvas: Canvas, text: str, center_top) -> tuple:
    """Resolve a chip's type and box WITHOUT drawing it.

    Split out from `_chip` so `_layout()` and `_draw()` derive the same box
    from the same code. A template that measures one box and draws another is
    a template the linter cannot police.
    """
    pad_x, pad_y = canvas.unit(0.030), canvas.unit(0.016)
    fitted = draw.fit_text(text, (canvas.w(0.7), canvas.unit(0.12)),
                           max_size=canvas.unit(0.048), weight="black",
                           tracking=0.02, upper=True, max_lines=1)
    cx, y = center_top
    w, h = fitted.width + pad_x * 2, fitted.height + pad_y * 2
    return fitted, (cx - w // 2, y, cx - w // 2 + w, y + h), (pad_x, pad_y)


def _chip(img, canvas: Canvas, center_top, text: str, palette: Palette, alpha=1.0) -> tuple[int, int, int, int]:
    """A small filled pill of type — used for labels, tags and prices.

    Positioned by (centre-x, top-y) rather than by its top-left corner: the
    width depends on the text, so a caller placing it by corner has to guess
    how wide it will be, and guessing wrong is how a chip ends up overlapping
    the line above it.
    """
    fitted, box, (pad_x, pad_y) = _chip_metrics(canvas, text, center_top)
    x, y, x2, y2 = box
    w, h = x2 - x, y2 - y
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw.rounded_rect(layer, (0, 0, w, h), canvas.unit(0.018), fill=palette.accent)
    draw.draw_text_block(layer, fitted, (pad_x, pad_y), fill=palette.on_accent)
    shadow = draw.drop_shadow(layer, blur=canvas.unit(0.020), offset=(0, canvas.unit(0.008)), opacity=0.5)
    draw.paste(img, shadow, (x - (shadow.width - w) // 2, y - (shadow.height - h) // 2), alpha)
    return box


def _count_up(value: str, progress: float) -> str:
    """Animate the numeric part of a string toward its final value.

    Operates on whatever number it finds and leaves prefixes and suffixes
    alone, so "$4.2M", "87%" and "3x" all count correctly without the caller
    having to decompose them.
    """
    match = re.search(r"-?\d[\d,]*\.?\d*", value)
    if not match or progress >= 1.0:
        return value
    raw = match.group().replace(",", "")
    try:
        target = float(raw)
    except ValueError:
        return value
    current = target * progress
    decimals = len(raw.split(".")[1]) if "." in raw else 0
    shown = f"{current:,.{decimals}f}" if "," in match.group() else f"{current:.{decimals}f}"
    return value[:match.start()] + shown + value[match.end():]


# ── Templates ───────────────────────────────────────────────────────────────

class HookSlam(BeatTemplate):
    """Opening statement. Words slam in one at a time over the client's footage.

    The workhorse for the first beat of anything. Words arrive individually
    rather than as a block because a full sentence appearing at once gives the
    viewer no reason to keep reading it.
    """

    id = "hook_slam"
    label = "Hook slam"

    def _layout(self) -> list[Element]:
        c = self.canvas
        text = str(self.slot("line", "") or "")
        kicker = self.slot("kicker")
        box_w, box_h = self.content_size
        self._fit = draw.fit_text(text, (box_w, round(box_h * 0.55)),
                                  max_size=c.unit(0.155), min_size=c.unit(0.06),
                                  tracking=-0.025, line_spacing=1.02, upper=True)
        self._kicker_fit = None
        if kicker:
            self._kicker_fit = draw.fit_text(str(kicker), (round(box_w * 0.9), c.unit(0.10)),
                                             max_size=c.unit(0.048), weight="bold",
                                             tracking=0.06, upper=True, max_lines=1)

        gap = c.unit(0.045)
        total = self._fit.height + (self._kicker_fit.height + gap if self._kicker_fit else 0)
        y = self.stack_top(total)
        cx = (self.content_box[0] + self.content_box[2]) // 2

        els = []
        if self._kicker_fit:
            self._ky = y
            els.append(Element("kicker", "text",
                               (cx - self._kicker_fit.width // 2, y,
                                cx + self._kicker_fit.width // 2, y + self._kicker_fit.height),
                               self._kicker_fit.overflow, self._surface_behind(), self.palette.accent))
            y += self._kicker_fit.height + gap
        self._line_top = y
        self._pos = (cx, y + self._fit.height // 2)
        els.append(Element("line", "text",
                           (cx - self._fit.width // 2, y,
                            cx + self._fit.width // 2, y + self._fit.height),
                           self._fit.overflow, self._surface_behind(), self.palette.fg))
        return els

    def _draw(self, img, t):
        c, p = self.canvas, self.palette
        cx, _ = self._pos
        if self._kicker_fit:
            a = ease.track(t, 0.0, 0.35, "out_cubic")
            draw.draw_text_block(img, self._kicker_fit, (cx, self._ky), fill=p.accent,
                                 anchor="mt", align="center", alpha=a)

        # Per-word entry, staggered down the block.
        idx = 0
        y = self._line_top
        for line in self._fit.lines:
            words = line.split()
            widths = [draw.text_width(w, self._fit.font, self._fit.tracking) for w in words]
            space = draw.text_width(" ", self._fit.font, self._fit.tracking)
            total = sum(widths) + space * (len(words) - 1)
            x = cx - total // 2
            for w, wd in zip(words, widths):
                start = 0.18 + ease.stagger(idx, 0.075)
                a = ease.track(t, start, 0.28, "out_quint")
                scale = ease.mix(1.35, 1.0, ease.track(t, start, 0.34, "out_back"))
                if a > 0.001:
                    self._word(img, w, (x + wd // 2, y + self._fit.line_height // 2), scale, a)
                x += wd + space
                idx += 1
            y += self._fit.line_height

    def _word(self, img, word, center, scale, alpha):
        size = max(8, round(self._fit.size * scale))
        fitted = draw.fit_text(word, (self.canvas.width * 3, size * 3),
                               max_size=size, min_size=size,
                               tracking=-0.025, upper=True, max_lines=1)
        layer = Image.new("RGBA", (fitted.width + 8, round(fitted.height * 1.5) + 8), (0, 0, 0, 0))
        draw.draw_text_block(layer, fitted, (4, 4), fill=self.palette.fg)
        shadow = draw.drop_shadow(layer, blur=self.canvas.unit(0.022),
                                  offset=(0, self.canvas.unit(0.010)), opacity=0.55)
        cx, cy = center
        draw.paste(img, shadow, (cx - shadow.width // 2, cy - shadow.height // 2), alpha)


class StatCard(BeatTemplate):
    """One number, made enormous, counting up. Label under it, accent rule over it."""

    id = "stat_card"
    label = "Stat card"

    def _layout(self) -> list[Element]:
        c = self.canvas
        self._value = str(self.slot("value", "") or "")
        self._label = self.slot("label")
        self._note = self.slot("note")
        box_w, _ = self.content_size
        self._vfit = draw.fit_text(self._value, (box_w, c.h(0.30)),
                                   max_size=c.unit(0.34), min_size=c.unit(0.10),
                                   tracking=-0.035, max_lines=1)
        self._lfit = None
        if self._label:
            self._lfit = draw.fit_text(str(self._label), (round(box_w * 0.92), c.unit(0.24)),
                                       max_size=c.unit(0.062), weight="bold",
                                       tracking=0.03, upper=True, max_lines=2)
        self._nfit = None
        if self._note and self._lfit:
            self._nfit = draw.fit_text(str(self._note), (round(box_w * 0.8), c.unit(0.10)),
                                       max_size=c.unit(0.036), weight="regular", max_lines=2)

        bar_h, bar_gap = c.unit(0.014), c.unit(0.041)
        total = bar_h + bar_gap + self._vfit.height
        if self._lfit:
            total += c.unit(0.055) + self._lfit.height
        if self._nfit:
            total += c.unit(0.030) + self._nfit.height

        y = self.stack_top(total)
        cx = (self.content_box[0] + self.content_box[2]) // 2
        self._bar_y = y
        y += bar_h + bar_gap
        self._value_y = y
        els = [Element("value", "text",
                       (cx - self._vfit.width // 2, y, cx + self._vfit.width // 2, y + self._vfit.height),
                       self._vfit.overflow, self._surface_behind(), self.palette.accent)]
        y += self._vfit.height
        if self._lfit:
            y += c.unit(0.055)
            self._label_y = y
            els.append(Element("label", "text",
                               (cx - self._lfit.width // 2, y, cx + self._lfit.width // 2, y + self._lfit.height),
                               self._lfit.overflow, self._surface_behind(), self.palette.fg))
            y += self._lfit.height
        if self._nfit:
            y += c.unit(0.030)
            self._note_y = y
            els.append(Element("note", "text",
                               (cx - self._nfit.width // 2, y, cx + self._nfit.width // 2, y + self._nfit.height),
                               self._nfit.overflow, self._surface_behind(), self.palette.muted))
        return els

    def _draw(self, img, t):
        c, p = self.canvas, self.palette
        cx = (self.content_box[0] + self.content_box[2]) // 2
        grow = ease.track(t, 0.05, 0.5, "out_expo")
        counted = _count_up(self._value, ease.track(t, 0.05, min(0.9, self.duration * 0.55), "out_quint"))
        fitted = draw.fit_text(counted, (c.width * 2, c.unit(0.4)),
                               max_size=self._vfit.size, min_size=self._vfit.size,
                               tracking=-0.035, max_lines=1)
        layer = Image.new("RGBA", (fitted.width + 8, round(fitted.height * 1.4) + 8), (0, 0, 0, 0))
        draw.draw_text_block(layer, fitted, (4, 4), fill=p.accent)
        shadow = draw.drop_shadow(layer, blur=c.unit(0.030), offset=(0, c.unit(0.012)), opacity=0.5)
        draw.paste(img, shadow, (cx - shadow.width // 2, self._value_y - (shadow.height - fitted.height) // 2),
                   ease.clamp01(grow))

        bar_w = c.w(0.18)
        _accent_bar(img, c, (cx - bar_w // 2, self._bar_y, cx + bar_w // 2, 0),
                    p, ease.track(t, 0.0, 0.4, "out_cubic"))

        if self._lfit:
            a = ease.track(t, 0.35, 0.4, "out_cubic")
            rise = round(ease.mix(c.unit(0.03), 0, a))
            draw.draw_text_block(img, self._lfit, (cx, self._label_y + rise), fill=p.fg,
                                 anchor="mt", align="center", alpha=a)
            if self._nfit:
                a2 = ease.track(t, 0.55, 0.4, "out_cubic")
                draw.draw_text_block(img, self._nfit, (cx, self._note_y + rise), fill=p.muted,
                                     anchor="mt", align="center", alpha=a2)


class PriceSlash(BeatTemplate):
    """Old price struck through, new price dropped in beneath it."""

    id = "price_slash"
    label = "Price slash"

    def _layout(self) -> list[Element]:
        c = self.canvas
        self._old = str(self.slot("old", "") or "")
        self._new = str(self.slot("new", "") or "")
        self._tag = self.slot("tag")
        box_w, _ = self.content_size
        self._ofit = draw.fit_text(self._old, (round(box_w * 0.7), c.unit(0.16)),
                                   max_size=c.unit(0.13), weight="bold", max_lines=1)
        self._nfit = draw.fit_text(self._new, (box_w, c.h(0.22)),
                                   max_size=c.unit(0.30), min_size=c.unit(0.10),
                                   tracking=-0.03, max_lines=1)
        chip_h = _chip_metrics(c, str(self._tag), (0, 0))[1][3] if self._tag else 0
        gap_on, gap_nt = c.unit(0.035), c.unit(0.06)
        total = self._ofit.height + gap_on + self._nfit.height + (gap_nt + chip_h if self._tag else 0)

        cx = (self.content_box[0] + self.content_box[2]) // 2
        self._oy = self.stack_top(total)
        self._ny = self._oy + self._ofit.height + gap_on
        els = [
            Element("old", "text",
                    (cx - self._ofit.width // 2, self._oy, cx + self._ofit.width // 2, self._oy + self._ofit.height),
                    self._ofit.overflow, self._surface_behind(), self.palette.muted),
            Element("new", "text",
                    (cx - self._nfit.width // 2, self._ny, cx + self._nfit.width // 2, self._ny + self._nfit.height),
                    self._nfit.overflow, self._surface_behind(), self.palette.accent),
        ]
        self._tag_y = None
        if self._tag:
            self._tag_y = self._flow_clamp(self._ny + self._nfit.height + gap_nt, chip_h)
            _, box, _ = _chip_metrics(c, str(self._tag), (cx, self._tag_y))
            els.append(Element("tag", "text", box, False, self.palette.accent, self.palette.on_accent))
        return els

    def _draw(self, img, t):
        c, p = self.canvas, self.palette
        cx = (self.content_box[0] + self.content_box[2]) // 2
        a_old = ease.track(t, 0.0, 0.3, "out_cubic")
        draw.draw_text_block(img, self._ofit, (cx, self._oy), fill=p.muted, anchor="mt", align="center", alpha=a_old)

        # The strike wipes across after the price has landed — the gesture only
        # reads if the viewer saw the number it is cancelling.
        strike = ease.track(t, 0.35, 0.28, "out_expo")
        if strike > 0:
            y = self._oy + self._ofit.height // 2
            half = self._ofit.width // 2 + c.unit(0.012)
            w = round(half * 2 * strike)
            th = c.unit(0.012)
            draw.rounded_rect(img, (cx - half, y - th // 2, cx - half + w, y + th // 2), th // 2, fill=p.accent)

        drop = ease.track(t, 0.55, 0.45, "out_back")
        if drop > 0.001:
            layer = Image.new("RGBA", (self._nfit.width + 8, round(self._nfit.height * 1.4) + 8), (0, 0, 0, 0))
            draw.draw_text_block(layer, self._nfit, (4, 4), fill=p.accent)
            shadow = draw.drop_shadow(layer, blur=c.unit(0.028), offset=(0, c.unit(0.012)), opacity=0.5)
            y = round(ease.mix(self._ny - c.unit(0.06), self._ny, drop))
            draw.paste(img, shadow, (cx - shadow.width // 2, y - (shadow.height - self._nfit.height) // 2),
                       ease.clamp01(drop))

        if self._tag and self._tag_y is not None:
            a = ease.track(t, 0.85, 0.3, "out_back")
            if a > 0.001:
                _chip(img, c, (cx, self._tag_y), str(self._tag), p, ease.clamp01(a))


class BulletBuild(BeatTemplate):
    """Two to four short lines arriving one after another with accent markers."""

    id = "bullet_build"
    label = "Bullet build"

    def _layout(self) -> list[Element]:
        c = self.canvas
        self._items = [str(i) for i in self.slots("items", limit=4)]
        self._title = self.slot("title")
        l, top, r, bottom = self.content_box
        els: list[Element] = []
        indent = c.unit(0.075)
        gap = c.unit(0.052)

        self._tfit = None
        title_block = 0
        if self._title:
            self._tfit = draw.fit_text(str(self._title), (r - l, c.unit(0.20)),
                                       max_size=c.unit(0.085), tracking=-0.02, upper=True, max_lines=2)
            title_block = self._tfit.height + c.unit(0.022) + c.unit(0.014) + c.unit(0.06)
        # Bullet text stays left-aligned — that is correct for a list — but the
        # BLOCK is centred in the frame. Pinning the block to the left edge of
        # the content box left it 18% off centre at 16:9, where the copy is far
        # narrower than the frame.

        # Rows are sized to their content and stacked with a fixed gap, then
        # the title and the rows are centred together as ONE block. Centring
        # the rows in the space left under a top-pinned title still leaves the
        # composition top-heavy, which is what it was.
        fits = [draw.fit_text(item, (r - l - indent, c.unit(0.17)),
                              max_size=c.unit(0.062), weight="bold", max_lines=2)
                for item in self._items]
        rows_h = sum(f.height for f in fits) + gap * max(len(fits) - 1, 0)

        block_w = max([indent + f.width for f in fits] + ([self._tfit.width] if self._tfit else [0]))
        block_l = max(l, (self.content_box[0] + self.content_box[2]) // 2 - block_w // 2)
        self._block_l = block_l

        y = self.stack_top(title_block + rows_h)
        if self._tfit:
            self._title_y = y
            els.append(Element("title", "text", (block_l, y, block_l + self._tfit.width, y + self._tfit.height),
                               self._tfit.overflow, self._surface_behind(), self.palette.fg))
            self._bar_y = y + self._tfit.height + c.unit(0.022)
            y += title_block

        self._rows = []
        for i, fit in enumerate(fits):
            self._rows.append((fit, y))
            els.append(Element(f"item{i}", "text",
                               (block_l + indent, y, block_l + indent + fit.width, y + fit.height),
                               fit.overflow, self._surface_behind(), self.palette.fg))
            y += fit.height + gap
        return els

    def _draw(self, img, t):
        c, p = self.canvas, self.palette
        l = self._block_l
        if self._tfit:
            a = ease.track(t, 0.0, 0.35, "out_cubic")
            draw.draw_text_block(img, self._tfit, (l, self._title_y), fill=p.fg, alpha=a)
            _accent_bar(img, c, (l, self._bar_y, l + c.w(0.16), 0),
                        p, ease.track(t, 0.15, 0.35, "out_cubic"))

        for i, (fit, ry) in enumerate(self._rows):
            start = 0.30 + ease.stagger(i, 0.13)
            a = ease.track(t, start, 0.36, "out_cubic")
            if a <= 0.001:
                continue
            slide = ease.mix(c.unit(0.05), 0, a)
            marker = c.unit(0.022)
            my = ry + fit.line_height // 2 - marker // 2
            draw.rounded_rect(img, (l + round(slide), my, l + round(slide) + marker, my + marker),
                              marker // 2, fill=p.accent, alpha=a)
            draw.draw_text_block(img, fit, (l + c.unit(0.075) + round(slide), ry), fill=p.fg, alpha=a)


class Comparison(BeatTemplate):
    """Two panels set against each other — us/them, before/after, old/new."""

    id = "comparison"
    label = "Comparison"

    def _layout(self) -> list[Element]:
        c = self.canvas
        self._left_label = str(self.slot("left_label", "BEFORE") or "BEFORE")
        self._right_label = str(self.slot("right_label", "AFTER") or "AFTER")
        self._left = str(self.slot("left", "") or "")
        self._right = str(self.slot("right", "") or "")
        l, top, r, bottom = self.content_box
        # Portrait stacks; landscape and square sit side by side. The same spec
        # therefore reads correctly at every ratio without the model knowing
        # which one it is composing for.
        self._stacked = self.canvas.is_portrait
        gap = c.unit(0.04)
        if self._stacked:
            h = (bottom - top - gap) // 2
            self._panels = [(l, top, r, top + h), (l, top + h + gap, r, bottom)]
        else:
            w = (r - l - gap) // 2
            self._panels = [(l, top, l + w, bottom), (l + w + gap, top, r, bottom)]

        els: list[Element] = []
        self._content = []
        for i, (text, label, box) in enumerate(
                [(self._left, self._left_label, self._panels[0]),
                 (self._right, self._right_label, self._panels[1])]):
            pl, pt, pr, pb = box
            pad = c.unit(0.045)
            lab = draw.fit_text(label, (pr - pl - pad * 2, c.unit(0.09)),
                                max_size=c.unit(0.044), weight="black", tracking=0.05,
                                upper=True, max_lines=1)
            body = draw.fit_text(text, (pr - pl - pad * 2, (pb - pt) - pad * 3 - lab.height),
                                 max_size=c.unit(0.072), weight="bold", max_lines=4)
            # Body sits centred in the space under the label rather than
            # hanging off it. A short line pinned to the top of a tall panel
            # leaves the panel looking unfinished rather than composed.
            body_top = pad * 2 + lab.height
            body_avail = (pb - pt) - pad - body_top
            body_dy = body_top + max(0, (body_avail - body.height) // 2)
            self._content.append((lab, body, box, body_dy))
            fill = self.palette.accent if i == 1 else self.palette.surface
            text_col = self.palette.on_accent if i == 1 else self.palette.fg
            els.append(Element(f"panel{i}", "shape", box, False))
            els.append(Element(f"label{i}", "text",
                               (pl + pad, pt + pad, pl + pad + lab.width, pt + pad + lab.height),
                               lab.overflow, fill, text_col))
            els.append(Element(f"body{i}", "text",
                               (pl + pad, pt + body_dy, pl + pad + body.width, pt + body_dy + body.height),
                               body.overflow, fill, text_col))
        return els

    def _draw(self, img, t):
        c, p = self.canvas, self.palette
        for i, (lab, body, box, body_dy) in enumerate(self._content):
            start = ease.stagger(i, 0.16)
            a = ease.track(t, start, 0.42, "out_cubic")
            if a <= 0.001:
                continue
            pl, pt, pr, pb = box
            offset = round(ease.mix(c.unit(0.04), 0, a))
            panel = Image.new("RGBA", (pr - pl, pb - pt), (0, 0, 0, 0))
            # The second panel is the one being argued for, so it carries the
            # accent; the first stays neutral. Colour is doing the rhetoric.
            fill = p.accent if i == 1 else p.surface
            draw.rounded_rect(panel, (0, 0, panel.width, panel.height), c.unit(0.030), fill=fill)
            text_col = p.on_accent if i == 1 else p.fg
            pad = c.unit(0.045)
            draw.draw_text_block(panel, lab, (pad, pad),
                                 fill=ensure_readable(p.muted if i == 0 else p.on_accent, fill, 3.0))
            draw.draw_text_block(panel, body, (pad, body_dy), fill=text_col)
            shadow = draw.drop_shadow(panel, blur=c.unit(0.026), offset=(0, c.unit(0.010)), opacity=0.40)
            draw.paste(img, shadow,
                       (pl - (shadow.width - panel.width) // 2,
                        pt - (shadow.height - panel.height) // 2 + offset), a)


class ProductCallout(BeatTemplate):
    """The client's product with a label chip pinned to it."""

    id = "product_callout"
    label = "Product callout"

    def _layout(self) -> list[Element]:
        c = self.canvas
        self._label = self.slot("label")
        self._sub = self.slot("sub")
        l, top, r, bottom = self.content_box
        cx = (l + r) // 2

        # Type is measured BEFORE the product is sized, and the product takes
        # what is left. Sizing the image off the frame first and hoping the
        # captions fit underneath works at 9:16 and runs off the bottom of a
        # square — which is exactly what it did.
        self._lfit = None
        self._sfit = None
        reserve = 0
        if self._label:
            self._lfit = draw.fit_text(str(self._label), (r - l, c.unit(0.22)),
                                       max_size=c.unit(0.095), tracking=-0.02, upper=True, max_lines=2)
            reserve += c.unit(0.06) + self._lfit.height
        if self._sub and self._lfit:
            self._sfit = draw.fit_text(str(self._sub), (round((r - l) * 0.85), c.unit(0.12)),
                                       max_size=c.unit(0.042), weight="regular", max_lines=2)
            reserve += c.unit(0.028) + self._sfit.height

        side = max(c.unit(0.2), min(r - l, (bottom - top) - reserve - c.unit(0.05)))
        py = self.stack_top(side + reserve)
        self._product_box = (cx - side // 2, py, cx + side // 2, py + side)
        els = [Element("product", "image", self._product_box, False)]

        if self._lfit:
            ly = self._product_box[3] + c.unit(0.06)
            els.append(Element("label", "text",
                               (cx - self._lfit.width // 2, ly, cx + self._lfit.width // 2, ly + self._lfit.height),
                               self._lfit.overflow, self._surface_behind(), self.palette.fg))
        if self._sfit and self._lfit:
            sy = self._product_box[3] + c.unit(0.06) + self._lfit.height + c.unit(0.028)
            els.append(Element("sub", "text",
                               (cx - self._sfit.width // 2, sy,
                                cx + self._sfit.width // 2, sy + self._sfit.height),
                               self._sfit.overflow, self._surface_behind(), self.palette.muted))
        return els

    def _draw(self, img, t):
        c, p = self.canvas, self.palette
        cx = (self._product_box[0] + self._product_box[2]) // 2
        a = ease.track(t, 0.0, 0.5, "out_back")

        product = self.spec.get("_product_image")
        pl, pt, pr, pb = self._product_box
        size = pr - pl
        if product is not None:
            scaled = round(size * ease.mix(0.82, 1.0, ease.clamp01(a)))
            fitted = draw.fit_image(product, (scaled, scaled), mode="contain")
            shadow = draw.drop_shadow(fitted, blur=c.unit(0.045), offset=(0, c.unit(0.022)), opacity=0.5)
            draw.paste(img, shadow, (cx - shadow.width // 2, pt + (size - scaled) // 2 - (shadow.height - scaled) // 2),
                       ease.clamp01(a))
        else:
            # No product supplied: an accent ring stands in rather than a hole.
            ring = round(size * 0.7 * ease.clamp01(a))
            if ring > 4:
                draw.rounded_rect(img, (cx - ring // 2, pt + (size - ring) // 2,
                                        cx + ring // 2, pt + (size + ring) // 2),
                                  ring // 2, outline=p.accent, width=c.unit(0.012), alpha=ease.clamp01(a))

        if self._lfit:
            a2 = ease.track(t, 0.4, 0.4, "out_cubic")
            ly = self._product_box[3] + c.unit(0.06) + round(ease.mix(c.unit(0.03), 0, a2))
            draw.draw_text_block(img, self._lfit, (cx, ly), fill=p.fg, anchor="mt", align="center", alpha=a2)
            if self._sfit:
                a3 = ease.track(t, 0.6, 0.4, "out_cubic")
                draw.draw_text_block(img, self._sfit, (cx, ly + self._lfit.height + c.unit(0.028)),
                                     fill=p.muted, anchor="mt", align="center", alpha=a3)


class QuoteCard(BeatTemplate):
    """A testimonial with an oversized quote mark and an attribution."""

    id = "quote_card"
    label = "Quote card"

    def _layout(self) -> list[Element]:
        c = self.canvas
        self._quote = str(self.slot("quote", "") or "")
        self._author = self.slot("author")
        l, top, r, bottom = self.content_box
        pad = c.unit(0.055)
        self._card = (l, top + c.unit(0.08), r, bottom - c.unit(0.08))
        cw = self._card[2] - self._card[0]
        self._qfit = draw.fit_text(f"“{self._quote}”", (cw - pad * 2, (self._card[3] - self._card[1]) - pad * 3),
                                   max_size=c.unit(0.082), min_size=c.unit(0.034),
                                   weight="bold", line_spacing=1.16, max_lines=6)
        self._afit = None
        if self._author:
            self._afit = draw.fit_text(str(self._author), (cw - pad * 2, c.unit(0.09)),
                                       max_size=c.unit(0.040), weight="black",
                                       tracking=0.05, upper=True, max_lines=1)

        # The card fills its region, but the quote inside it was pinned to the
        # top — so a short testimonial left a gap above the attribution and the
        # card read as empty even though its own box was balanced. The quote is
        # centred in the space between the padding and the author line.
        author_block = (self._afit.height + pad if self._afit else 0)
        inner_top = self._card[1] + pad
        inner_h = (self._card[3] - pad - author_block) - inner_top
        self._quote_dy = pad + max(0, (inner_h - self._qfit.height) // 2)

        els = [Element("card", "shape", self._card, False),
               Element("quote", "text",
                       (self._card[0] + pad, self._card[1] + self._quote_dy,
                        self._card[0] + pad + self._qfit.width,
                        self._card[1] + self._quote_dy + self._qfit.height),
                       self._qfit.overflow, self.palette.surface, self.palette.fg)]
        if self._afit:
            ay = self._card[3] - pad - self._afit.height
            els.append(Element("author", "text",
                               (self._card[0] + pad, ay, self._card[0] + pad + self._afit.width, ay + self._afit.height),
                               self._afit.overflow, self.palette.surface, self.palette.accent))
        return els

    def _draw(self, img, t):
        c, p = self.canvas, self.palette
        a = ease.track(t, 0.0, 0.45, "out_cubic")
        if a <= 0.001:
            return
        cl, ct, cr, cb = self._card
        card = Image.new("RGBA", (cr - cl, cb - ct), (0, 0, 0, 0))
        draw.rounded_rect(card, (0, 0, card.width, card.height), c.unit(0.034), fill=p.surface)
        _accent_bar(img, c, (cl, ct - c.unit(0.03), cl + c.w(0.14), 0), p, ease.track(t, 0.1, 0.4, "out_cubic"))

        pad = c.unit(0.055)
        a_q = ease.track(t, 0.18, 0.5, "out_cubic")
        draw.draw_text_block(card, self._qfit, (pad, self._quote_dy), fill=p.fg, alpha=a_q)
        if self._afit:
            a_a = ease.track(t, 0.5, 0.4, "out_cubic")
            draw.draw_text_block(card, self._afit, (pad, card.height - pad - self._afit.height),
                                 fill=p.accent, alpha=a_a)
        shadow = draw.drop_shadow(card, blur=c.unit(0.032), offset=(0, c.unit(0.014)), opacity=0.45)
        rise = round(ease.mix(c.unit(0.035), 0, a))
        draw.paste(img, shadow, (cl - (shadow.width - card.width) // 2,
                                 ct - (shadow.height - card.height) // 2 + rise), a)


class RankedList(BeatTemplate):
    """A numbered countdown or tier list. Rows arrive bottom-up."""

    id = "ranked_list"
    label = "Ranked list"

    def _layout(self) -> list[Element]:
        c = self.canvas
        self._items = [str(i) for i in self.slots("items", limit=5)]
        self._title = self.slot("title")
        l, top, r, bottom = self.content_box
        els: list[Element] = []
        self._tfit = None
        title_block = 0
        if self._title:
            self._tfit = draw.fit_text(str(self._title), (r - l, c.unit(0.16)),
                                       max_size=c.unit(0.080), tracking=-0.02, upper=True, max_lines=1)
            title_block = self._tfit.height + c.unit(0.05)

        n = max(len(self._items), 1)
        row_h = min(c.unit(0.135), (bottom - top - title_block - c.unit(0.02)) // n)
        gap = round(row_h * 0.16)
        rows_h = n * row_h + gap * (n - 1)

        # Title and rows centre together. Previously the rows started under a
        # top-pinned title and simply stopped, leaving 48% of the content box
        # empty underneath at 9:16 — by far the worst offender.
        y = self.stack_top(title_block + rows_h)
        if self._tfit:
            self._title_y = y
            els.append(Element("title", "text", (l, y, l + self._tfit.width, y + self._tfit.height),
                               self._tfit.overflow, self._surface_behind(), self.palette.fg))
            y += title_block

        num_w = c.unit(0.11)
        self._rows = []
        for i, item in enumerate(self._items):
            ry = y + i * (row_h + gap)
            fit = draw.fit_text(item, (r - l - num_w - c.unit(0.05), row_h - c.unit(0.02)),
                                max_size=round(row_h * 0.46), weight="bold", max_lines=1)
            self._rows.append((fit, ry, row_h, num_w))
            # The row PLATE spans the full content width and is what the viewer
            # sees; the text box inside it is not. Declaring only the text made
            # the balance checks measure something that is not on screen.
            els.append(Element(f"plate{i}", "shape", (l, ry, r, ry + row_h), False))
            els.append(Element(f"row{i}", "text",
                               (l + num_w, ry, l + num_w + fit.width, ry + row_h),
                               fit.overflow, self.palette.surface, self.palette.fg))
        return els

    def _draw(self, img, t):
        c, p = self.canvas, self.palette
        l, _, r, _ = self.content_box
        if self._tfit:
            a = ease.track(t, 0.0, 0.32, "out_cubic")
            draw.draw_text_block(img, self._tfit, (l, self._title_y), fill=p.fg, alpha=a)

        for i, (fit, ry, row_h, num_w) in enumerate(self._rows):
            start = 0.22 + ease.stagger(i, 0.11)
            a = ease.track(t, start, 0.38, "out_cubic")
            if a <= 0.001:
                continue
            slide = round(ease.mix(c.unit(0.06), 0, a))
            row = Image.new("RGBA", (r - l, row_h), (0, 0, 0, 0))
            draw.rounded_rect(row, (0, 0, row.width, row.height), c.unit(0.020), fill=p.surface)
            nfit = draw.fit_text(str(len(self._rows) - i), (num_w, row_h),
                                 max_size=round(row_h * 0.62), tracking=-0.03, max_lines=1)

            # The rank and its label are different type sizes, so centring each
            # one in the row leaves them visibly off from each other. They share
            # a baseline instead: the label is centred, and the number is placed
            # so its baseline lands on the label's.
            label_y = row_h // 2 - fit.height // 2
            baseline = label_y + fit.ascent
            draw.draw_text_block(row, fit, (num_w, label_y), fill=p.fg)
            draw.draw_text_block(row, nfit, (num_w // 2 - nfit.width // 2, baseline - nfit.ascent),
                                 fill=p.accent)
            draw.paste(img, row, (l + slide, ry), a)


class LogoSting(BeatTemplate):
    """Closing card: logo (or wordmark) with an accent wipe and a line of copy."""

    id = "logo_sting"
    label = "Logo sting"

    def _layout(self) -> list[Element]:
        c = self.canvas
        self._name = str(self.slot("name", "") or "")
        self._tagline = self.slot("tagline")
        self._cta = self.slot("cta")
        box_w, _ = self.content_size
        self._nfit = draw.fit_text(self._name, (box_w, c.h(0.18)),
                                   max_size=c.unit(0.16), min_size=c.unit(0.06),
                                   tracking=-0.03, upper=True, max_lines=2)
        self._tfit = None
        if self._tagline:
            self._tfit = draw.fit_text(str(self._tagline), (round(box_w * 0.85), c.unit(0.10)),
                                       max_size=c.unit(0.044), weight="bold",
                                       tracking=0.06, upper=True, max_lines=2)

        # The logo is part of the stack, so a brand with a mark and a brand
        # without one both end up optically centred rather than one of them
        # sitting high with a hole underneath.
        self._logo_side = c.unit(0.30) if self.spec.get("_logo_image") is not None else 0
        logo_gap = c.unit(0.09) if self._logo_side else 0
        bar_h, bar_gap = c.unit(0.014), c.unit(0.038)
        chip_h = _chip_metrics(c, str(self._cta), (0, 0))[1][3] if self._cta else 0

        total = self._logo_side + logo_gap + self._nfit.height + bar_gap + bar_h
        if self._tfit:
            total += c.unit(0.047) + self._tfit.height
        if self._cta:
            total += c.unit(0.075) + chip_h

        y = self.stack_top(total)
        cx = (self.content_box[0] + self.content_box[2]) // 2
        els = []
        if self._logo_side:
            self._logo_y = y
            els.append(Element("logo", "image",
                               (cx - self._logo_side // 2, y, cx + self._logo_side // 2, y + self._logo_side), False))
            y += self._logo_side + logo_gap
        self._name_y = y
        els.append(Element("name", "text",
                           (cx - self._nfit.width // 2, y, cx + self._nfit.width // 2, y + self._nfit.height),
                           self._nfit.overflow, self._surface_behind(), self.palette.fg))
        y += self._nfit.height + bar_gap
        self._bar_y = y
        y += bar_h
        if self._tfit:
            y += c.unit(0.047)
            self._tag_y = y
            els.append(Element("tagline", "text",
                               (cx - self._tfit.width // 2, y, cx + self._tfit.width // 2, y + self._tfit.height),
                               self._tfit.overflow, self._surface_behind(), self.palette.muted))
            y += self._tfit.height
        self._cta_y = None
        if self._cta:
            self._cta_y = self._flow_clamp(y + c.unit(0.075), chip_h)
            _, box, _ = _chip_metrics(c, str(self._cta), (cx, self._cta_y))
            els.append(Element("cta", "text", box, False, self.palette.accent, self.palette.on_accent))
        return els

    def _draw(self, img, t):
        c, p = self.canvas, self.palette
        cx = (self.content_box[0] + self.content_box[2]) // 2

        logo = self.spec.get("_logo_image")
        if logo is not None and self._logo_side:
            a_l = ease.track(t, 0.0, 0.45, "out_back")
            scaled = round(self._logo_side * ease.mix(0.85, 1.0, ease.clamp01(a_l)))
            fitted = draw.fit_image(logo, (scaled, scaled), mode="contain")
            draw.paste(img, fitted,
                       (cx - fitted.width // 2, self._logo_y + (self._logo_side - scaled) // 2),
                       ease.clamp01(a_l))

        a = ease.track(t, 0.15, 0.45, "out_cubic")
        draw.draw_text_block(img, self._nfit, (cx, self._name_y), fill=p.fg,
                             anchor="mt", align="center", alpha=a)

        bar_w = c.w(0.34)
        _accent_bar(img, c, (cx - bar_w // 2, self._bar_y, cx + bar_w // 2, 0),
                    p, ease.track(t, 0.4, 0.5, "out_expo"))

        # Positions come from `_layout` so what is drawn is what was measured.
        if self._tfit:
            a2 = ease.track(t, 0.55, 0.4, "out_cubic")
            draw.draw_text_block(img, self._tfit, (cx, self._tag_y),
                                 fill=p.muted, anchor="mt", align="center", alpha=a2)
        if self._cta and self._cta_y is not None:
            a3 = ease.track(t, 0.75, 0.35, "out_back")
            if a3 > 0.001:
                _chip(img, c, (cx, self._cta_y), str(self._cta), p, ease.clamp01(a3))


class LowerThird(BeatTemplate):
    """A name/handle strip that slides in low, for talking-head footage."""

    id = "lower_third"
    label = "Lower third"
    # Deliberately a corner element — low and hard left. Exempt from both
    # balance checks rather than centred, which would defeat the point of it.
    anchored = True
    anchored_x = True

    def _layout(self) -> list[Element]:
        c = self.canvas
        self._name = str(self.slot("name", "") or "")
        self._role = self.slot("role")
        l, _, r, bottom = self.content_box
        self._nfit = draw.fit_text(self._name, (round((r - l) * 0.8), c.unit(0.11)),
                                   max_size=c.unit(0.070), tracking=-0.02, upper=True, max_lines=1)
        self._rfit = None
        if self._role:
            self._rfit = draw.fit_text(str(self._role), (round((r - l) * 0.8), c.unit(0.07)),
                                       max_size=c.unit(0.036), weight="bold",
                                       tracking=0.05, upper=True, max_lines=1)
        h = self._nfit.height + (self._rfit.height + c.unit(0.018) if self._rfit else 0) + c.unit(0.06)
        self._strip = (l, bottom - h, l + max(self._nfit.width, self._rfit.width if self._rfit else 0) + c.unit(0.10), bottom)
        pad_x, pad_y = c.unit(0.05), c.unit(0.03)
        els = [
            Element("strip", "shape", self._strip, False),
            Element("name", "text",
                    (self._strip[0] + pad_x, self._strip[1] + pad_y,
                     self._strip[0] + pad_x + self._nfit.width, self._strip[1] + pad_y + self._nfit.height),
                    self._nfit.overflow, self.palette.surface, self.palette.fg),
        ]
        if self._rfit:
            ry = self._strip[1] + pad_y + self._nfit.height + c.unit(0.018)
            els.append(Element("role", "text",
                               (self._strip[0] + pad_x, ry, self._strip[0] + pad_x + self._rfit.width, ry + self._rfit.height),
                               self._rfit.overflow, self.palette.surface, self.palette.accent))
        return els

    def _draw(self, img, t):
        c, p = self.canvas, self.palette
        a = ease.track(t, 0.0, 0.45, "out_expo")
        if a <= 0.001:
            return
        sl, st, sr, sb = self._strip
        strip = Image.new("RGBA", (sr - sl, sb - st), (0, 0, 0, 0))
        draw.rounded_rect(strip, (0, 0, strip.width, strip.height), c.unit(0.016), fill=p.surface)
        draw.rounded_rect(strip, (0, 0, c.unit(0.012), strip.height), 0, fill=p.accent)
        pad = c.unit(0.05)
        draw.draw_text_block(strip, self._nfit, (pad, c.unit(0.03)), fill=p.fg)
        if self._rfit:
            draw.draw_text_block(strip, self._rfit, (pad, c.unit(0.03) + self._nfit.height + c.unit(0.018)),
                                 fill=p.accent)
        slide = round(ease.mix(-(sr - sl), 0, a))
        draw.paste(img, strip, (sl + slide, st), 1.0)


# ── Registry ────────────────────────────────────────────────────────────────
# Plain data so routers and the LLM layer can enumerate templates without
# importing Pillow — the same separation `beat_service.TEMPLATE_CATALOG` keeps
# from manim in the explainer pipeline.

ALL: list[type[BeatTemplate]] = [
    HookSlam, StatCard, PriceSlash, BulletBuild, Comparison,
    ProductCallout, QuoteCard, RankedList, LogoSting, LowerThird,
]

REGISTRY: dict[str, type[BeatTemplate]] = {t.id: t for t in ALL}

# `slots` is everything a template will read; `needs` is the subset without which
# the beat is a blank card. The split exists because a template with an empty
# required slot still renders, exits 0 and produces a plausible-looking frame with
# nothing on it — the silent failure this library is built to make impossible.
# `formats.py` picks between candidate templates by which `needs` a copy block
# satisfies, and `lint.check_timeline` reports the ones left empty.
#
# `example` is one filled-in version of the template, and it lives here rather
# than in the tool that happens to want it because two now do: `brand_gallery.py`
# renders the library from it, and the brief form shows it as placeholder text.
# The gallery is what keeps it honest — every line below has been drawn at every
# ratio and checked, so a placeholder is never copy the layout cannot take.
#
# The copy is deliberately awkward rather than convenient: long words, real
# punctuation, a stat that has to count up, lines that have to wrap. Content that
# fits comfortably proves nothing about a layout, and a placeholder that is
# shorter than real copy teaches an operator the wrong length.
#
# `assets` is the third key and it is `needs`' equivalent for pictures: which of
# `timeline.ASSET_ROLES` this template actually **draws**. Only two templates draw
# any — `product_callout` a product, `logo_sting` a logo — and every other one
# silently ignores whatever it is handed. That is the same silent failure as an
# unread copy slot, arriving through the assets door: a `stat_card` given a
# product loads with zero repairs, lints clean, renders at the right size for the
# right length, and never shows the product. `lint.check_timeline` reports it and
# `critique.apply` refuses an edit that would create it, which is what makes an
# asset droppable onto a beat at all.
CATALOG: list[dict] = [
    {"id": "hook_slam",       "label": "Hook slam",       "slots": ["line", "kicker"],
     "needs": ["line"],
     "example": {"kicker": "nobody tells you this",
                 "line": "You've been storing your coffee completely wrong"}},
    {"id": "stat_card",       "label": "Stat card",       "slots": ["value", "label", "note"],
     "needs": ["value"],
     "example": {"value": "94%", "label": "of beans lose their aroma in 14 days",
                 "note": "Independent panel, 2026"}},
    {"id": "price_slash",     "label": "Price slash",     "slots": ["old", "new", "tag"],
     "needs": ["old", "new"],
     "example": {"old": "$48", "new": "$29", "tag": "this week only"}},
    {"id": "bullet_build",    "label": "Bullet build",    "slots": ["title", "items"],
     "needs": ["items"],
     "example": {"title": "Why it goes stale",
                 "items": ["Oxygen gets in", "Light breaks down oils",
                           "Heat near the kettle", "The bag was never resealable"]}},
    {"id": "comparison",      "label": "Comparison",      "slots": ["left_label", "left", "right_label", "right"],
     "needs": ["left", "right"],
     "example": {"left_label": "Supermarket bag", "left": "Stale in 9 days",
                 "right_label": "Our tin", "right": "Fresh past 60 days"}},
    {"id": "product_callout", "label": "Product callout", "slots": ["label", "sub"],
     "needs": ["label"], "assets": ["product"],
     "example": {"label": "The vacuum tin", "sub": "Holds 500g · dishwasher safe"}},
    {"id": "quote_card",      "label": "Quote card",      "slots": ["quote", "author"],
     "needs": ["quote"],
     "example": {"quote": "I genuinely cannot go back to the old bag. My morning cup "
                          "tastes like the roastery again.",
                 "author": "Priya M. · verified buyer"}},
    {"id": "ranked_list",     "label": "Ranked list",     "slots": ["title", "items"],
     "needs": ["items"],
     "example": {"title": "Worst places to keep beans",
                 "items": ["On top of the fridge", "Next to the hob",
                           "In the freezer door", "The original bag"]}},
    {"id": "logo_sting",      "label": "Logo sting",      "slots": ["name", "tagline", "cta"],
     "needs": ["name"], "assets": ["logo"],
     "example": {"name": "Northbound Coffee", "tagline": "Roasted small, sealed tight",
                 "cta": "northbound.co"}},
    {"id": "lower_third",     "label": "Lower third",     "slots": ["name", "role"],
     "needs": ["name"],
     "example": {"name": "Dana Whitlock", "role": "Head roaster"}},
]


def spec(template_id: str) -> dict | None:
    """The catalog entry for a template id, or None."""
    return next((t for t in CATALOG if t["id"] == template_id), None)


def draws(template_id: str) -> list[str]:
    """Which asset roles this template puts on screen. Empty for most of them.

    A function rather than a bare `entry["assets"]` because absent means none and
    every caller would otherwise write the same `.get(..., [])`. It is asked
    three times — by the linter, by an edit deciding whether to accept a dropped
    asset, and by a UI deciding whether the drop is even offered — and all three
    have to agree or a drop is accepted by one and dropped by another.
    """
    entry = spec(template_id)
    return list(entry.get("assets") or []) if entry else []


def get(template_id: str) -> type[BeatTemplate]:
    if template_id not in REGISTRY:
        raise ValueError(f"Unknown template {template_id!r}. Available: {', '.join(REGISTRY)}")
    return REGISTRY[template_id]
