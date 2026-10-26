"""
Smoke scenes for the harness — not part of any video.

SmokeText exercises the path that needs no LaTeX (Pango text, shapes, a
transform, a plot). SmokeMath exercises the LaTeX path and is skipped by the
probe when no TeX distribution is installed, since it is the only thing here
that can fail for reasons unrelated to Manim itself.
"""
import vertical as V
from manim import (
    Axes, Circle, Create, FadeIn, MathTex, Scene, Square, Text, Transform,
    Write, BLUE, GREEN, WHITE, YELLOW,
)


class SmokeText(Scene):
    """No-LaTeX render: text, shapes, a transform, and axes with a plot."""

    def construct(self):
        title = Text("Fuse x Manim", font_size=54, color=WHITE)
        title.move_to([0, V.CONTENT_TOP - 0.8, 0])
        self.play(Write(title), run_time=0.8)

        # A transform is the cheapest way to prove the interpolation machinery
        # and the video writer agree on frame count.
        shape = Square(side_length=2.0, color=BLUE).move_to([0, 3.0, 0])
        self.play(Create(shape), run_time=0.6)
        self.play(Transform(shape, Circle(radius=1.0, color=GREEN).move_to([0, 3.0, 0])),
                  run_time=0.6)

        # Axes are the workhorse of a maths explainer and the most likely thing
        # to overflow a narrow frame, so the smoke test sizes one against the
        # content box rather than accepting the default.
        axes = Axes(
            x_range=[-3, 3, 1],
            y_range=[-2, 4, 2],
            x_length=V.CONTENT_WIDTH,
            y_length=4.5,
            tips=False,
        ).move_to([0, -0.5, 0])
        curve = axes.plot(lambda x: x**2 - 1, color=YELLOW)
        self.play(Create(axes), run_time=0.6)
        self.play(Create(curve), run_time=0.8)

        caption = Text("captions land below this line", font_size=28, color=WHITE)
        caption.move_to([0, V.CONTENT_BOTTOM + 0.4, 0])
        self.play(FadeIn(caption), run_time=0.5)
        self.wait(0.6)


class SmokeMath(Scene):
    """LaTeX render: fails loudly if no TeX distribution or dvisvgm is present."""

    def construct(self):
        eq = MathTex(r"\int_{0}^{\infty} e^{-x^2}\,dx = \frac{\sqrt{\pi}}{2}", font_size=44)
        eq.move_to([0, 1.0, 0])
        self.play(Write(eq), run_time=1.0)
        self.wait(0.5)
