"""
The beat template library — 3b1b-flavoured, 9:16, spec-driven.

Each class is one kind of visual beat. The LLM picks a template and fills its
slots; it never writes Python. That is a deliberate trade: a generated
`plot(lambda x: x**2)` over a hand-picked y_range silently draws a curve that
shoots off the axes (this exact failure showed up in the very first harness
render), whereas PlotBeat fits the range to the sampled function every time.
Templates cannot be creative, but they cannot be wrong in that way either.

Every template:
  - lays out inside vertical.CONTENT_* so nothing hides under platform chrome
    or the burned-in captions,
  - runs its content through theme.fit() so a long label shrinks instead of
    overflowing an 8-unit-wide frame,
  - spends its beat duration via BeatScene.rt()/hold().
"""
import math

import numpy as np
import theme as T
import vertical as V
from beat import BeatScene
from manim import (
    Angle, Arrow, Axes, BarChart, Circle, Circumscribe, Code, Create,
    DashedLine, DOWN, Dot, FadeIn, Graph, Intersection, LaggedStart, Line,
    MathTex, Matrix, NumberLine, NumberPlane, Polygon, Rectangle, RIGHT,
    SurroundingRectangle, Text, Transform, TransformMatchingTex, UP, VGroup,
    Write,
)

# ── Expression evaluation ────────────────────────────────────────────────────
# Plot/number-line beats take their function as a string. It is evaluated with
# no builtins and a maths-only namespace: these specs come from an LLM, and
# while the template path is not the arbitrary-code path, "a spec cannot execute
# anything" is a property worth keeping true from the start.
_MATH_NS = {
    name: getattr(math, name)
    for name in ("sin", "cos", "tan", "asin", "acos", "atan", "sinh", "cosh",
                 "tanh", "exp", "log", "log2", "log10", "sqrt", "floor", "ceil",
                 "pi", "e")
}
_MATH_NS.update(abs=abs, min=min, max=max, pow=pow)


def make_fn(expression: str):
    """A one-variable callable from a spec string like 'x**2 - 1'."""
    code = compile(expression, "<beat-expression>", "eval")

    def fn(x):
        return eval(code, {"__builtins__": {}}, {**_MATH_NS, "x": x})

    return fn


def math_or_text(expression, font_size: float, color):
    """
    MathTex when LaTeX accepts it, plain text when it does not.

    Every LaTeX slot in this file is filled by a model, and LaTeX rejects things
    a model emits without thinking: a unicode infinity or theta, a bare %, & or
    #, an unbalanced brace. MathTex raises at CONSTRUCTION time when that
    happens, which would sink the whole beat to a narration text card.
    Degrading just the one label keeps the visual.
    """
    try:
        return MathTex(str(expression), font_size=font_size, color=color)
    except Exception:      # noqa: BLE001 — any LaTeX failure, not just ValueError
        return Text(str(expression), font=T.FONT_SANS,
                    font_size=font_size * 0.8, color=color)


def numbers(values, default: list[float]) -> list[float]:
    """Coerce a spec list to floats, dropping anything that is not a number.

    Models mix in strings like "1/2" or "S_n" among real numbers; dropping those
    beats failing the beat, and an empty result falls back to the default.
    """
    out = []
    for value in values or []:
        try:
            out.append(float(value))
        except (TypeError, ValueError):
            continue
    return out or list(default)


def nice_step(span: float) -> float:
    """A tick step that yields ~4-6 ticks across `span`, rounded to 1/2/5x10^n."""
    if span <= 0:
        return 1.0
    raw = span / 5
    magnitude = 10 ** math.floor(math.log10(raw))
    for factor in (1, 2, 5, 10):
        if raw <= factor * magnitude:
            return factor * magnitude
    return 10 * magnitude


def fit_y_range(fn, x_min: float, x_max: float, samples: int = 240):
    """
    A y_range that actually contains the curve.

    Manim does not clip a plot to its axes, so a hand-guessed y_range lets the
    curve run off the top of the frame while the render still exits 0 at the
    right resolution and duration. Sampling the function and fitting to it is
    the whole reason a plot template beats generated plot code.
    """
    ys = []
    for i in range(samples + 1):
        x = x_min + (x_max - x_min) * i / samples
        try:
            y = fn(x)
        except (ValueError, ZeroDivisionError, OverflowError):
            continue
        if isinstance(y, (int, float)) and math.isfinite(y):
            ys.append(y)
    if not ys:
        return [-1, 1, 1]

    lo, hi = min(ys), max(ys)
    # A pole or a steep tail can make the interesting part invisible, so clamp
    # the window to the middle of the distribution when the extremes run away.
    ys.sort()
    p05, p95 = ys[len(ys) // 20], ys[-max(1, len(ys) // 20)]
    if (hi - lo) > 8 * max(abs(p95 - p05), 1e-9):
        lo, hi = p05, p95

    if hi - lo < 1e-9:
        lo, hi = lo - 1, hi + 1
    pad = (hi - lo) * 0.15
    lo, hi = lo - pad, hi + pad
    step = nice_step(hi - lo)
    return [math.floor(lo / step) * step, math.ceil(hi / step) * step, step]


# ── Shared layout ────────────────────────────────────────────────────────────

class _TitledBeat(BeatScene):
    """Beats that may carry a heading above their content."""

    def add_title(self, run_time: float | None = None):
        """Place and animate the optional title. Returns the mobject or None."""
        text = self.get("title")
        if not text:
            return None
        title = Text(str(text), font=T.FONT_SANS, weight=T.SANS_BOLD,
                     font_size=T.SIZE_TITLE, color=T.C_TEXT)
        T.fit(title, V.CONTENT_WIDTH)
        title.move_to([0, V.CONTENT_TOP - title.height / 2, 0])
        self.play(Write(title), run_time=run_time or self.rt(0.15))
        return title

    def content_box(self, title) -> tuple[float, float, float]:
        """(centre_y, width, height) of the area left under the title."""
        top = V.CONTENT_TOP - (title.height + 0.7 if title else 0.0)
        return (top + V.CONTENT_BOTTOM) / 2, V.CONTENT_WIDTH, top - V.CONTENT_BOTTOM


# ── Templates ────────────────────────────────────────────────────────────────

class AmbientBeat(BeatScene):
    """
    Text-free visual for a beat with nothing specific to draw. The fallback.

    THERE IS NO PROSE TEMPLATE, deliberately. The pipeline burns word-by-word
    captions over this video, so a card of sentences puts two blocks of text on
    screen saying the same thing — it reads as a broken slide, and it was the
    single worst-looking thing in the first real render. When a beat cannot be
    given a real visual, the honest answer is something quiet that carries no
    claim and competes with nothing.

    `variant` cycles the motif so consecutive fallbacks never look alike — which
    also keeps manim_service.verify_segments() honest, since two identical
    ambient beats would hash the same and read as a beat that never appeared.
    """

    def construct(self):
        variant = int(self.get("variant", 0)) % 3
        top, bottom = V.CONTENT_TOP, V.CONTENT_BOTTOM
        centre_y = (top + bottom) / 2
        height = top - bottom

        if variant == 0:
            self._lattice(centre_y, height)
        elif variant == 1:
            self._rings(centre_y, height)
        else:
            self._drift(centre_y, height)
        self.hold()

    def _lattice(self, centre_y: float, height: float):
        """A dot grid waking up in a diagonal wave."""
        cols, rows = 5, 9
        spacing = min(V.CONTENT_WIDTH / cols, height / rows)
        dots = VGroup()
        for r in range(rows):
            for c in range(cols):
                x = (c - (cols - 1) / 2) * spacing
                y = centre_y + ((rows - 1) / 2 - r) * spacing
                dots.add(Dot([x, y, 0], radius=0.055, color=T.C_ACCENT)
                         .set_opacity(0.35))
        self.play(LaggedStart(*[d.animate.set_opacity(0.9).scale(1.6) for d in dots],
                              lag_ratio=0.012),
                  run_time=self.rt(0.45, lo=0.8))

    def _rings(self, centre_y: float, height: float):
        """Concentric circles opening outward."""
        largest = min(V.CONTENT_WIDTH, height) * 0.42
        rings = VGroup(*[
            Circle(radius=largest * (i + 1) / 5, color=T.C_ACCENT, stroke_width=2.5)
            .set_fill(opacity=0).set_stroke(opacity=0.55 - i * 0.07)
            .move_to([0, centre_y, 0])
            for i in range(5)
        ])
        self.play(LaggedStart(*[Create(r) for r in rings], lag_ratio=0.18),
                  run_time=self.rt(0.5, lo=0.9))

    def _drift(self, centre_y: float, height: float):
        """Diagonal rules sweeping across."""
        lines = VGroup()
        count = 7
        for i in range(count):
            offset = (i - (count - 1) / 2) * (height / count)
            lines.add(Line(
                [-V.CONTENT_WIDTH / 2, centre_y + offset - 0.8, 0],
                [V.CONTENT_WIDTH / 2, centre_y + offset + 0.8, 0],
                color=T.C_ACCENT, stroke_width=2,
            ).set_stroke(opacity=0.4))
        self.play(LaggedStart(*[Create(l) for l in lines], lag_ratio=0.12),
                  run_time=self.rt(0.5, lo=0.9))


class FormulaBeat(_TitledBeat):
    """One equation, revealed — optionally with a part of it called out."""

    def construct(self):
        title = self.add_title()
        centre_y, width, height = self.content_box(title)

        formula = math_or_text(self.get("formula", ""), T.SIZE_MATH, T.C_TEXT)
        T.fit(formula, width, height * 0.6)
        formula.move_to([0, centre_y, 0])
        self.play(Write(formula), run_time=self.rt(0.35))

        caption_text = self.get("caption")
        if caption_text:
            caption = Text(str(caption_text), font=T.FONT_SANS,
                           font_size=T.SIZE_LABEL, color=T.C_MUTED)
            T.fit(caption, width)
            caption.next_to(formula, DOWN, buff=0.7)
            self.play(FadeIn(caption), run_time=self.rt(0.15))

        # Calling out a sub-expression is the move that makes a formula beat
        # feel explained rather than displayed.
        if self.get("emphasise"):
            self.play(Circumscribe(formula, color=T.C_EMPHASIS),
                      run_time=self.rt(0.25, lo=0.6))
        self.hold()


class FormulaTransformBeat(_TitledBeat):
    """Equation A becomes equation B — the signature derivation step."""

    def construct(self):
        title = self.add_title()
        centre_y, width, height = self.content_box(title)

        before = math_or_text(self.get("from", ""), T.SIZE_MATH, T.C_TEXT)
        after = math_or_text(self.get("to", ""), T.SIZE_MATH, T.C_TEXT)
        for m in (before, after):
            T.fit(m, width, height * 0.5)
            m.move_to([0, centre_y, 0])

        self.play(Write(before), run_time=self.rt(0.3))
        beat_pause = max(0.2, self.beat_duration * 0.1)
        self.wait(beat_pause)
        self._used += beat_pause
        # TransformMatchingTex pairs identical sub-expressions and moves them,
        # so the parts that survived the step stay legible through the change.
        self.play(TransformMatchingTex(before, after), run_time=self.rt(0.35, lo=0.7))
        self.hold()


class PlotBeat(_TitledBeat):
    """A function on axes, with the y-range fitted to the function."""

    def construct(self):
        title = self.add_title()
        centre_y, width, height = self.content_box(title)

        expression = str(self.get("expression", "x"))
        x_min, x_max = (float(v) for v in (self.get("x_range") or [-3, 3])[:2])
        fn = make_fn(expression)
        y_range = fit_y_range(fn, x_min, x_max)
        x_step = nice_step(x_max - x_min)

        axes = Axes(
            x_range=[x_min, x_max, x_step],
            y_range=y_range,
            x_length=min(width, 7.0),
            y_length=min(height * 0.75, 7.5),
            tips=False,
            axis_config={"include_numbers": True, "font_size": T.SIZE_LABEL,
                         "color": T.C_MUTED},
        )
        axes.move_to([0, centre_y, 0])
        curve = axes.plot(fn, x_range=[x_min, x_max], color=T.C_ACCENT)

        self.play(Create(axes), run_time=self.rt(0.25))
        self.play(Create(curve), run_time=self.rt(0.35, lo=0.5))

        label_text = self.get("label")
        if label_text:
            label = math_or_text(label_text, T.SIZE_LABEL + 6, T.C_EMPHASIS)
            T.fit(label, width * 0.8)
            label.next_to(axes, DOWN, buff=0.4)
            self.play(FadeIn(label), run_time=self.rt(0.15))
        self.hold()


class NumberLineBeat(_TitledBeat):
    """A number line with a dot travelling along it — good for limits, ranges."""

    def construct(self):
        title = self.add_title()
        centre_y, width, height = self.content_box(title)

        x_min, x_max = (float(v) for v in (self.get("x_range") or [0, 10])[:2])
        line = NumberLine(
            x_range=[x_min, x_max, nice_step(x_max - x_min)],
            length=min(width, 7.0),
            include_numbers=True,
            font_size=T.SIZE_LABEL,
            color=T.C_MUTED,
        )
        line.move_to([0, centre_y, 0])
        self.play(Create(line), run_time=self.rt(0.2))

        marks = self.get("marks") or []
        start = float(self.get("from", x_min))
        end = float(self.get("to", x_max))

        dot = Dot(line.n2p(start), color=T.C_EMPHASIS, radius=0.12)
        self.play(FadeIn(dot), run_time=self.rt(0.1, lo=0.2))
        for value in marks:
            tick = Dot(line.n2p(float(value)), color=T.C_ACCENT, radius=0.08)
            self.play(FadeIn(tick), run_time=self.rt(0.06, lo=0.15, hi=0.4))
        self.play(dot.animate.move_to(line.n2p(end)), run_time=self.rt(0.35, lo=0.6))
        self.hold()


class CodeBeat(_TitledBeat):
    """A code block, optionally with one line called out."""

    def construct(self):
        title = self.add_title()
        centre_y, width, height = self.content_box(title)

        source = str(self.get("code", ""))
        block = Code(
            code_string=source,
            language=str(self.get("language", "python")),
            formatter_style="monokai",
            background="rectangle",
            add_line_numbers=bool(self.get("line_numbers", True)),
        )
        T.fit(block, width, height * 0.85)
        block.move_to([0, centre_y, 0])
        self.play(FadeIn(block), run_time=self.rt(0.25))

        # Highlighting by geometry rather than by indexing into Code's internals:
        # the mobject's sub-structure has changed across Manim releases, a band
        # computed from line count has not.
        highlight = self.get("highlight_line")
        if highlight:
            n_lines = max(1, len(source.rstrip("\n").split("\n")))
            line_h = block.height / n_lines
            index = max(0, min(n_lines - 1, int(highlight) - 1))
            band = Rectangle(width=block.width, height=line_h,
                             stroke_color=T.C_EMPHASIS, stroke_width=3,
                             fill_opacity=0.12, fill_color=T.C_EMPHASIS)
            band.move_to([block.get_center()[0],
                          block.get_top()[1] - line_h * (index + 0.5), 0])
            self.play(Create(band), run_time=self.rt(0.2))
        self.hold()


class DiagramBeat(_TitledBeat):
    """A vertical chain of labelled boxes — pipelines, stages, state machines."""

    def construct(self):
        title = self.add_title()
        centre_y, width, height = self.content_box(title)

        labels = [str(x) for x in (self.get("nodes") or [])]
        if not labels:
            self.hold()
            return

        # Vertical chaining, because a 9:16 frame has height to spare and no
        # width — the same diagram laid out left-to-right would be unreadable.
        boxes = VGroup()
        for label in labels:
            text = T.fit(Text(label, font=T.FONT_SANS, font_size=T.SIZE_LABEL + 4,
                              color=T.C_TEXT), width * 0.7)
            box = SurroundingRectangle(text, buff=0.3, color=T.C_ACCENT,
                                       corner_radius=0.12)
            boxes.add(VGroup(box, text))
        boxes.arrange(DOWN, buff=0.9)
        T.fit(boxes, width, height)
        boxes.move_to([0, centre_y, 0])

        arrows = VGroup(*[
            Arrow(boxes[i].get_bottom(), boxes[i + 1].get_top(), buff=0.08,
                  color=T.C_MUTED, stroke_width=3, max_tip_length_to_length_ratio=0.25)
            for i in range(len(boxes) - 1)
        ])

        for i, box in enumerate(boxes):
            self.play(FadeIn(box), run_time=self.rt(0.12, lo=0.2, hi=0.6))
            if i < len(arrows):
                self.play(Create(arrows[i]), run_time=self.rt(0.08, lo=0.15, hi=0.4))
        self.hold()


class BarChartBeat(_TitledBeat):
    """Magnitude comparison — the beat for 'this is N times that'."""

    def construct(self):
        title = self.add_title()
        centre_y, width, height = self.content_box(title)

        values = numbers(self.get("values"), [1])
        names = [str(n) for n in (self.get("names") or [])] or None
        top = max(values) * 1.15
        chart = BarChart(
            values=values,
            bar_names=names,
            y_range=[0, top, nice_step(top)],
            x_length=min(width, 6.8),
            y_length=min(height * 0.7, 7.0),
            bar_colors=[T.C_ACCENT, T.C_EMPHASIS, T.C_POSITIVE, T.C_NEGATIVE],
            y_axis_config={"font_size": T.SIZE_LABEL, "color": T.C_MUTED},
        )
        chart.move_to([0, centre_y, 0])
        self.play(Create(chart), run_time=self.rt(0.4, lo=0.6))
        self.hold()


# ── Mathematical visuals ─────────────────────────────────────────────────────
# The templates above cover text, one equation, one curve, and boxes-and-arrows.
# That vocabulary pushes the model toward flowcharts for everything, because a
# flowchart is the only structural visual on offer. These are the ones that make
# a maths beat look like maths: the object itself, drawn.

class NumberGridBeat(_TitledBeat):
    """Integers in a grid with some called out — divisibility, primes, residues."""

    def construct(self):
        title = self.add_title()
        centre_y, width, height = self.content_box(title)

        count = max(1, int(self.get("count", 30)))
        columns = max(1, int(self.get("columns", 6)))
        highlight = {int(v) for v in (self.get("highlight") or [])}
        start = int(self.get("start", 1))

        cells = VGroup(*[
            Text(str(n), font=T.FONT_MONO, font_size=T.SIZE_LABEL + 6, color=T.C_MUTED)
            for n in range(start, start + count)
        ])
        cells.arrange_in_grid(cols=columns, buff=0.42)
        T.fit(cells, width, height * 0.78)
        cells.move_to([0, centre_y, 0])
        self.play(FadeIn(cells), run_time=self.rt(0.2))

        # Colouring the members of the set AFTER the grid exists is the whole
        # point — the viewer sees the pattern being picked out, which a
        # pre-coloured grid never shows.
        targets = [cells[n - start] for n in sorted(highlight)
                   if start <= n < start + count]
        if targets:
            self.play(
                *[t.animate.set_color(T.C_EMPHASIS).scale(1.2) for t in targets],
                run_time=self.rt(0.3, lo=0.6),
            )

        label_text = self.get("label")
        if label_text:
            label = T.fit(math_or_text(label_text, T.SIZE_LABEL + 8,
                                       T.C_EMPHASIS), width * 0.9)
            label.next_to(cells, DOWN, buff=0.5)
            self.play(FadeIn(label), run_time=self.rt(0.15))
        self.hold()


class AreaUnderCurveBeat(_TitledBeat):
    """An integral, drawn: rectangles collapsing into the area they approximate."""

    def construct(self):
        title = self.add_title()
        centre_y, width, height = self.content_box(title)

        expression = str(self.get("expression", "x"))
        x_min, x_max = (float(v) for v in (self.get("x_range") or [0, 4])[:2])
        fn = make_fn(expression)
        area_range = [float(v) for v in (self.get("area_range") or [x_min, x_max])[:2]]

        axes = Axes(
            x_range=[x_min, x_max, nice_step(x_max - x_min)],
            y_range=fit_y_range(fn, x_min, x_max),
            x_length=min(width, 7.0),
            y_length=min(height * 0.72, 7.0),
            tips=False,
            axis_config={"include_numbers": True, "font_size": T.SIZE_LABEL,
                         "color": T.C_MUTED},
        )
        axes.move_to([0, centre_y, 0])
        curve = axes.plot(fn, x_range=[x_min, x_max], color=T.C_ACCENT)

        self.play(Create(axes), run_time=self.rt(0.14))
        self.play(Create(curve), run_time=self.rt(0.16, lo=0.4))

        area = axes.get_area(curve, x_range=area_range, color=T.C_ACCENT, opacity=0.45)
        bars = self.get("riemann")
        if bars:
            steps = bars if isinstance(bars, int) and bars > 1 else 10
            rects = axes.get_riemann_rectangles(
                curve, x_range=area_range,
                dx=(area_range[1] - area_range[0]) / steps,
                fill_opacity=0.55, stroke_width=0.5, stroke_color=T.C_TEXT,
            )
            self.play(FadeIn(rects), run_time=self.rt(0.13))
            # The limit, animated: the approximation becoming the thing itself.
            self.play(Transform(rects, area), run_time=self.rt(0.22, lo=0.5))
        else:
            self.play(FadeIn(area), run_time=self.rt(0.25, lo=0.5))

        label_text = self.get("label")
        if label_text:
            label = T.fit(math_or_text(label_text, T.SIZE_LABEL + 8,
                                       T.C_EMPHASIS), width * 0.9)
            label.next_to(axes, DOWN, buff=0.4)
            self.play(FadeIn(label), run_time=self.rt(0.15))
        self.hold()


class GridTransformBeat(_TitledBeat):
    """A 2x2 matrix applied to the plane — the linear-algebra signature move."""

    def construct(self):
        title = self.add_title()
        centre_y, width, height = self.content_box(title)

        rows = self.get("matrix") or [[1, 1], [0, 1]]
        a, b = (float(v) for v in rows[0][:2])
        c, d = (float(v) for v in rows[1][:2])

        # A transformation GROWS the plane, and Manim does not clip to a frame —
        # a shear sized to fit before the animation runs straight off the screen
        # and through the caption band. Size the plane so the TRANSFORMED extent
        # is what fits: push the four corners through the matrix, and pick the
        # scene-units-per-plane-unit that keeps the worst one inside the box.
        extent = 2.0
        corners = [(sx * extent, sy * extent) for sx in (-1, 1) for sy in (-1, 1)]
        grown_x = max(abs(a * x + b * y) for x, y in corners)
        grown_y = max(abs(c * x + d * y) for x, y in corners)
        half_w, half_h = width / 2, min(height * 0.62, 7.0) / 2
        unit = min(half_w / max(grown_x, extent), half_h / max(grown_y, extent))
        span = extent * unit

        plane = NumberPlane(
            x_range=[-extent, extent, 1], y_range=[-extent, extent, 1],
            x_length=span * 2, y_length=span * 2,
            background_line_style={"stroke_color": T.C_ACCENT, "stroke_width": 1.5,
                                   "stroke_opacity": 0.3},
            axis_config={"stroke_color": T.C_TEXT, "include_numbers": False},
        )
        plane.move_to([0, centre_y, 0])
        origin = plane.get_origin()

        # The basis vectors ARE the explanation — where i-hat and j-hat land is
        # what the matrix means. They have to out-read the grid, so they get
        # heavy strokes and a big tip rather than Arrow's defaults.
        i_vec = Arrow(origin, plane.c2p(1, 0), buff=0, color=T.C_EMPHASIS,
                      stroke_width=10, max_tip_length_to_length_ratio=0.32,
                      max_stroke_width_to_length_ratio=12)
        j_vec = Arrow(origin, plane.c2p(0, 1), buff=0, color=T.C_POSITIVE,
                      stroke_width=10, max_tip_length_to_length_ratio=0.32,
                      max_stroke_width_to_length_ratio=12)

        self.play(Create(plane), run_time=self.rt(0.2))
        self.play(FadeIn(i_vec), FadeIn(j_vec), run_time=self.rt(0.12, lo=0.25))

        # about_point is essential: apply_matrix transforms around the SCENE
        # origin by default, and the plane is centred on the content box, not on
        # (0,0,0). Without it the whole grid swings off-frame instead of shearing.
        matrix = np.array([[a, b, 0], [c, d, 0], [0, 0, 1]])
        self.play(
            plane.animate.apply_matrix(matrix, about_point=origin),
            i_vec.animate.apply_matrix(matrix, about_point=origin),
            j_vec.animate.apply_matrix(matrix, about_point=origin),
            run_time=self.rt(0.35, lo=0.8),
        )

        label_text = self.get("label")
        if label_text:
            label = T.fit(math_or_text(label_text, T.SIZE_LABEL + 8,
                                       T.C_TEXT), width * 0.9)
            label.move_to([0, V.CONTENT_BOTTOM + 0.5, 0])
            self.play(FadeIn(label), run_time=self.rt(0.12))
        self.hold()


class UnitCircleBeat(_TitledBeat):
    """The unit circle with an angle and its sine/cosine legs — trig, drawn."""

    def construct(self):
        title = self.add_title()
        centre_y, width, height = self.content_box(title)

        degrees = float(self.get("angle", 55))
        theta = math.radians(degrees)
        radius = min(width, height * 0.55) / 2

        circle = Circle(radius=radius, color=T.C_MUTED, stroke_width=3)
        circle.move_to([0, centre_y, 0])
        centre = circle.get_center()
        point = centre + np.array([radius * math.cos(theta), radius * math.sin(theta), 0])
        foot = centre + np.array([radius * math.cos(theta), 0, 0])

        h_axis = Line(centre + np.array([-radius * 1.15, 0, 0]),
                      centre + np.array([radius * 1.15, 0, 0]), color=T.C_MUTED)
        v_axis = Line(centre + np.array([0, -radius * 1.15, 0]),
                      centre + np.array([0, radius * 1.15, 0]), color=T.C_MUTED)
        spoke = Line(centre, point, color=T.C_TEXT, stroke_width=4)

        self.play(Create(h_axis), Create(v_axis), Create(circle),
                  run_time=self.rt(0.22))
        self.play(Create(spoke), run_time=self.rt(0.15, lo=0.3))

        arc = Angle(Line(centre, centre + RIGHT), spoke, radius=radius * 0.28,
                    color=T.C_TEXT)
        angle_label = math_or_text(self.get("angle_label", r"\theta"),
                                   T.SIZE_LABEL + 6, T.C_TEXT)
        angle_label.move_to(centre + np.array([radius * 0.45 * math.cos(theta / 2),
                                               radius * 0.45 * math.sin(theta / 2), 0]))
        self.play(Create(arc), FadeIn(angle_label), run_time=self.rt(0.12, lo=0.25))

        legs = VGroup()
        if self.get("show_sin", True):
            legs.add(Line(foot, point, color=T.C_EMPHASIS, stroke_width=5))
        if self.get("show_cos", True):
            legs.add(DashedLine(centre, foot, color=T.C_POSITIVE, stroke_width=5))
        if legs:
            self.play(Create(legs), run_time=self.rt(0.2, lo=0.4))
        self.hold()


class PolygonBeat(_TitledBeat):
    """A labelled shape — triangles, squares, geometric proofs."""

    def construct(self):
        title = self.add_title()
        centre_y, width, height = self.content_box(title)

        points = self.get("vertices") or [[0, 0], [3, 0], [0, 2]]
        corners = [np.array([float(p[0]), float(p[1]), 0.0]) for p in points]
        shape = Polygon(*corners, color=T.C_ACCENT, stroke_width=5)
        if self.get("fill", True):
            shape.set_fill(T.C_ACCENT, opacity=0.18)
        T.fit(shape, width * 0.85, height * 0.65)
        shape.move_to([0, centre_y, 0])
        self.play(Create(shape), run_time=self.rt(0.3, lo=0.5))

        # Side labels sit outside the edge, pushed away from the centroid so they
        # never land on top of the shape they are labelling.
        labels = self.get("side_labels") or []
        marks = VGroup()
        vertices = shape.get_vertices()
        centroid = sum(vertices) / len(vertices)
        for i, text in enumerate(labels[:len(vertices)]):
            if not text:
                continue
            start, end = vertices[i], vertices[(i + 1) % len(vertices)]
            midpoint = (start + end) / 2
            outward = midpoint - centroid
            norm = np.linalg.norm(outward)
            offset = (outward / norm * 0.45) if norm > 1e-6 else UP * 0.4
            marks.add(math_or_text(text, T.SIZE_LABEL + 4,
                                   T.C_EMPHASIS).move_to(midpoint + offset))
        if marks:
            self.play(FadeIn(marks), run_time=self.rt(0.2, lo=0.4))
        self.hold()


class GraphBeat(_TitledBeat):
    """Nodes and edges in a real layout — trees, networks, state machines.

    Distinct from DiagramBeat, which is a strictly linear top-to-bottom chain.
    Anything with branching or cycles belongs here.
    """

    def construct(self):
        title = self.add_title()
        centre_y, width, height = self.content_box(title)

        names = [str(n) for n in (self.get("nodes") or ["A", "B", "C"])]
        raw_edges = self.get("edges") or [[0, 1], [1, 2]]

        # Edges may arrive as indices or as names; accept both, drop anything
        # that points at a node that does not exist.
        edges = []
        for pair in raw_edges:
            try:
                u, v = pair[0], pair[1]
                u = names[int(u)] if not isinstance(u, str) else u
                v = names[int(v)] if not isinstance(v, str) else v
            except (ValueError, IndexError, TypeError):
                continue
            if u in names and v in names and u != v:
                edges.append((u, v))

        layout = str(self.get("layout", "circular"))
        kwargs = {"layout": layout}
        if layout == "tree":
            kwargs["root_vertex"] = names[0]
        graph = Graph(
            names, edges, labels=True, label_fill_color=T.C_TEXT,
            vertex_config={"fill_color": T.C_ACCENT, "radius": 0.28},
            edge_config={"stroke_color": T.C_MUTED, "stroke_width": 3},
            **kwargs,
        )
        T.fit(graph, width * 0.92, height * 0.8)
        graph.move_to([0, centre_y, 0])
        self.play(Create(graph), run_time=self.rt(0.4, lo=0.7))
        self.hold()


class ConvergenceBeat(_TitledBeat):
    """Successive values closing in on a limit — series, iteration, approximation."""

    def construct(self):
        title = self.add_title()
        centre_y, width, height = self.content_box(title)

        values = numbers(self.get("values"), [1, 1.5, 1.75, 1.875])
        limit = self.get("limit")
        limit = float(limit) if limit is not None else max(values)

        lo, hi = min(values + [limit]), max(values + [limit])
        pad = max((hi - lo) * 0.2, 0.5)
        line = NumberLine(
            x_range=[lo - pad, hi + pad, nice_step(hi - lo + 2 * pad)],
            length=min(width, 7.0), include_numbers=True,
            font_size=T.SIZE_LABEL, color=T.C_MUTED,
        )
        line.move_to([0, centre_y, 0])
        self.play(Create(line), run_time=self.rt(0.18))

        marker = DashedLine(
            line.n2p(limit) + np.array([0, -0.5, 0]),
            line.n2p(limit) + np.array([0, 1.0, 0]),
            color=T.C_EMPHASIS, stroke_width=4,
        )
        limit_label = math_or_text(self.get("limit_label", "L"),
                                   T.SIZE_LABEL + 6, T.C_EMPHASIS)
        limit_label.next_to(marker, UP, buff=0.15)
        self.play(Create(marker), FadeIn(limit_label), run_time=self.rt(0.15, lo=0.3))

        # Each term lands and shrinks the visible gap — the point of the beat is
        # the spacing collapsing, so the dots stay on screen rather than moving.
        #
        # Only the first two terms and the last get a tag. Labelling every term
        # defeats the beat: convergence means the later dots pile up, so their
        # tags pile up too and the collision is worst exactly where the viewer is
        # meant to be looking. The tags also sit BELOW the axis numbers rather
        # than between them.
        tagged = {0, 1, len(values) - 1}
        share = 0.45 / max(len(values), 1)
        for i, value in enumerate(values):
            dot = Dot(line.n2p(value), color=T.C_ACCENT, radius=0.1)
            parts = [FadeIn(dot)]
            if i in tagged:
                tag = MathTex(f"a_{{{i + 1}}}", font_size=T.SIZE_LABEL,
                              color=T.C_ACCENT)
                tag.move_to(line.n2p(value) + np.array([0, -0.95, 0]))
                parts.append(FadeIn(tag))
            self.play(*parts, run_time=self.rt(share, lo=0.18, hi=0.5))
        self.hold()


class VennBeat(_TitledBeat):
    """Overlapping sets with a region called out — logic, probability, classification."""

    def construct(self):
        title = self.add_title()
        centre_y, width, height = self.content_box(title)

        names = [str(n) for n in (self.get("sets") or ["A", "B"])][:3]
        radius = min(width * 0.32, height * 0.24)
        offset = radius * 0.62

        if len(names) >= 3:
            centres = [
                np.array([-offset, offset * 0.62, 0]),
                np.array([offset, offset * 0.62, 0]),
                np.array([0, -offset * 0.9, 0]),
            ]
        else:
            centres = [np.array([-offset, 0, 0]), np.array([offset, 0, 0])]

        palette = [T.C_ACCENT, T.C_POSITIVE, T.C_EMPHASIS]
        circles = VGroup(*[
            Circle(radius=radius, color=palette[i % len(palette)], stroke_width=4)
            .set_fill(palette[i % len(palette)], opacity=0.22)
            .move_to(centre)
            for i, centre in enumerate(centres[:len(names)])
        ])
        labels = VGroup(*[
            Text(name, font=T.FONT_SANS, weight=T.SANS_BOLD,
                 font_size=T.SIZE_LABEL + 6, color=palette[i % len(palette)])
            for i, name in enumerate(names)
        ])
        for i, label in enumerate(labels):
            direction = centres[i] - np.array([0, 0, 0])
            norm = np.linalg.norm(direction)
            # Clear the circle by its radius PLUS half the label's own width, or
            # the label straddles the stroke it is meant to be naming.
            clearance = radius + 0.3 + max(label.width, label.height) / 2
            push = (direction / norm * clearance) if norm > 1e-6 else UP * clearance
            label.move_to(centres[i] + push)

        group = VGroup(circles, labels)
        T.fit(group, width, height * 0.85)
        group.move_to([0, centre_y, 0])
        self.play(Create(circles), FadeIn(labels), run_time=self.rt(0.3, lo=0.5))

        # The overlap is the point of a Venn beat, so it gets its own moment.
        if self.get("highlight_intersection", True) and len(circles) >= 2:
            overlap = Intersection(circles[0], circles[1],
                                   color=T.C_EMPHASIS, fill_opacity=0.55,
                                   stroke_width=3)
            self.play(FadeIn(overlap), run_time=self.rt(0.2, lo=0.4))
            caption_text = self.get("caption")
            if caption_text:
                caption = T.fit(Text(str(caption_text), font=T.FONT_SANS,
                                     font_size=T.SIZE_LABEL, color=T.C_EMPHASIS),
                                width * 0.9)
                caption.move_to([0, V.CONTENT_BOTTOM + 0.5, 0])
                self.play(FadeIn(caption), run_time=self.rt(0.12))
        self.hold()


class MatrixBeat(_TitledBeat):
    """An actual matrix or vector, with a row, column or entry picked out."""

    def construct(self):
        title = self.add_title()
        centre_y, width, height = self.content_box(title)

        rows = self.get("matrix") or [[1, 2], [3, 4]]
        entries = [[str(v) for v in row] for row in rows]
        matrix = Matrix(entries, h_buff=1.5, v_buff=0.9)
        matrix.set_color(T.C_TEXT)
        T.fit(matrix, width * 0.9, height * 0.6)
        matrix.move_to([0, centre_y, 0])
        self.play(Write(matrix), run_time=self.rt(0.3, lo=0.6))

        # Row/column/entry are 1-based in the spec — the model thinks in maths
        # indices, not Python ones, and getting this wrong highlights the wrong
        # thing without any error.
        target = None
        if self.get("highlight_row"):
            index = int(self.get("highlight_row")) - 1
            group = matrix.get_rows()
            target = group[index] if 0 <= index < len(group) else None
        elif self.get("highlight_column"):
            index = int(self.get("highlight_column")) - 1
            group = matrix.get_columns()
            target = group[index] if 0 <= index < len(group) else None

        if target is not None:
            box = SurroundingRectangle(target, buff=0.18, color=T.C_EMPHASIS,
                                       corner_radius=0.1)
            self.play(target.animate.set_color(T.C_EMPHASIS), Create(box),
                      run_time=self.rt(0.25, lo=0.5))

        label_text = self.get("label")
        if label_text:
            label = T.fit(math_or_text(label_text, T.SIZE_LABEL + 8,
                                       T.C_MUTED), width * 0.9)
            label.next_to(matrix, DOWN, buff=0.6)
            self.play(FadeIn(label), run_time=self.rt(0.15))
        self.hold()


class TimelineBeat(_TitledBeat):
    """A vertical spine with dated or numbered stops — process, history, algorithm steps.

    Deliberately a different SHAPE from DiagramBeat: a continuous line with
    markers and side labels, not a stack of boxes. Two structural templates that
    look alike would just move the redundancy rather than remove it.
    """

    def construct(self):
        title = self.add_title()
        centre_y, width, height = self.content_box(title)

        steps = [str(s) for s in (self.get("steps") or [])][:6]
        marks = [str(m) for m in (self.get("marks") or [])]
        if not steps:
            self.hold()
            return

        usable = min(height * 0.82, 8.5)
        spine_x = -width * 0.32
        top_y = centre_y + usable / 2
        gap = usable / max(len(steps) - 1, 1) if len(steps) > 1 else 0

        spine = Line([spine_x, top_y, 0], [spine_x, top_y - usable, 0],
                     color=T.C_MUTED, stroke_width=3)
        self.play(Create(spine), run_time=self.rt(0.15))

        share = 0.5 / len(steps)
        for i, step in enumerate(steps):
            y = top_y - gap * i
            dot = Dot([spine_x, y, 0], color=T.C_ACCENT, radius=0.11)
            label = T.fit(
                Text(step, font=T.FONT_SANS, font_size=T.SIZE_LABEL + 2,
                     color=T.C_TEXT),
                width * 0.6,
            )
            label.move_to([spine_x + 0.45 + label.width / 2, y, 0])
            parts = [FadeIn(dot), FadeIn(label, shift=RIGHT * 0.2)]
            if i < len(marks):
                mark = Text(marks[i], font=T.FONT_MONO, font_size=T.SIZE_LABEL - 2,
                            color=T.C_EMPHASIS)
                mark.move_to([spine_x - 0.45 - mark.width / 2, y, 0])
                parts.append(FadeIn(mark))
            self.play(*parts, run_time=self.rt(share, lo=0.2, hi=0.6))
        self.hold()


class ComparisonBeat(_TitledBeat):
    """Two things side by side — naive vs clever, before vs after, O(n^2) vs O(n log n)."""

    def construct(self):
        title = self.add_title()
        centre_y, width, height = self.content_box(title)

        left = self.get("left") or {}
        right = self.get("right") or {}
        panel_h = min(height * 0.4, 4.2)
        panels = VGroup()

        for side, spec, colour in ((left, left, T.C_NEGATIVE),
                                   (right, right, T.C_POSITIVE)):
            heading = T.fit(
                Text(str(spec.get("heading", "")), font=T.FONT_SANS,
                     weight=T.SANS_BOLD, font_size=T.SIZE_BODY, color=colour),
                width * 0.8,
            )
            body_text = str(spec.get("body", ""))
            body = (T.fit(math_or_text(body_text, T.SIZE_MATH - 4,
                                       T.C_TEXT), width * 0.75)
                    if spec.get("math") else
                    T.fit(Text(body_text, font=T.FONT_SANS,
                               font_size=T.SIZE_BODY - 2, color=T.C_TEXT),
                          width * 0.8))
            body.next_to(heading, DOWN, buff=0.4)
            content = VGroup(heading, body)
            frame = SurroundingRectangle(content, buff=0.5, color=colour,
                                         corner_radius=0.15, stroke_width=3)
            frame.stretch_to_fit_width(width * 0.94)
            panels.add(VGroup(frame, content))

        # Stacked, not side by side: a 9:16 frame has height to spare and no
        # width, and two half-width panels would shrink the text to nothing.
        panels.arrange(DOWN, buff=0.7)
        T.fit(panels, width, height * 0.92)
        panels.move_to([0, centre_y, 0])

        self.play(FadeIn(panels[0]), run_time=self.rt(0.22, lo=0.4))
        self.play(FadeIn(panels[1]), run_time=self.rt(0.22, lo=0.4))
        self.hold()


# Registry the service renders against — name -> required spec keys.
TEMPLATES = {
    "AmbientBeat":          (),
    "FormulaBeat":          ("formula",),
    "FormulaTransformBeat": ("from", "to"),
    "PlotBeat":             ("expression",),
    "NumberLineBeat":       ("x_range",),
    "CodeBeat":             ("code",),
    "DiagramBeat":          ("nodes",),
    "BarChartBeat":         ("values",),
    "NumberGridBeat":       ("highlight",),
    "AreaUnderCurveBeat":   ("expression",),
    "GridTransformBeat":    ("matrix",),
    "UnitCircleBeat":       ("angle",),
    "PolygonBeat":          ("vertices",),
    "GraphBeat":            ("nodes", "edges"),
    "ConvergenceBeat":      ("values",),
    "VennBeat":             ("sets",),
    "MatrixBeat":           ("matrix",),
    "TimelineBeat":         ("steps",),
    "ComparisonBeat":       ("left", "right"),
}
