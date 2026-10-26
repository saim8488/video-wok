"""
BeatScene — the base every template scene builds on.

A "beat" is one narration sentence and the visual that accompanies it. The
narration timing is authoritative (it comes from WhisperX forced alignment), so
a beat is handed a target duration and must fill it.

TIMING MODEL: templates express their animations as FRACTIONS of the beat's
duration rather than absolute run_times, so the same template works for a 2s
beat and an 8s one without re-tuning. Fractions are clamped — an 0.08s Write
reads as a glitch and a 4s one reads as stalling — and whatever the clamps leave
over becomes the final hold. The clamping means total length is close but not
exact, which is fine: the assembly pass conforms every segment to its span in
ffmpeg. Deterministic trimming beats trusting arithmetic to land on the frame.

PARAMETERS arrive as JSON via the FUSE_BEAT_SPEC env var (a file path). Env
rather than CLI args because Manim owns its own argument parser, and a file
rather than an inline blob because specs carry LaTeX full of backslashes and
quotes that do not survive a Windows command line intact.
"""
import json
import os
from pathlib import Path

from manim import Scene

DEFAULT_DURATION = 5.0


def load_spec() -> dict:
    """The beat's parameters. Empty dict when unset, so scenes stay previewable."""
    path = os.environ.get("FUSE_BEAT_SPEC")
    if not path:
        return {}
    return json.loads(Path(path).read_text(encoding="utf-8"))


class BeatScene(Scene):
    """Base class: spec loading, the duration budget, and safe-area placement."""

    def setup(self):
        self.spec = load_spec()
        # NOT self.duration: Scene sets `self.duration` in __init__ and
        # OVERWRITES it on every play()/wait() with that animation's run time
        # (manim/scene/scene.py). Assigning the beat length there means the
        # budget silently becomes "however long the last animation was" after
        # the first play — the render still succeeds, just at the wrong length.
        # The collision is invisible to hasattr(Scene, "duration") because it is
        # an instance attribute, so it has to be checked on an instance.
        self.beat_duration = float(self.spec.get("duration", DEFAULT_DURATION))
        self._used = 0.0

    # ── Timing ──────────────────────────────────────────────────────────────
    def rt(self, fraction: float, lo: float = 0.3, hi: float = 1.6) -> float:
        """A run_time that is `fraction` of the beat, clamped to a watchable range."""
        value = max(lo, min(hi, self.beat_duration * fraction))
        self._used += value
        return value

    def hold(self, minimum: float = 0.4) -> None:
        """Wait out whatever the animations left, so the beat fills its span."""
        self.wait(max(minimum, self.beat_duration - self._used))

    # ── Content ─────────────────────────────────────────────────────────────
    def get(self, key: str, default=None):
        return self.spec.get(key, default)
