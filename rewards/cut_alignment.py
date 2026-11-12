"""Cut alignment: the cut lands on a beat, so a visual onset should sit near `start`."""
from __future__ import annotations

import numpy as np

from rewards.schema import Decision, DecisionRecord


def _proximity(onset: np.ndarray, fps: float, starts: np.ndarray, sigma: float) -> np.ndarray:
    """Gaussian-weighted onset strength near each start, relative to the clip's
    strongest onset. onset[i] is the change between frame i and i + 1."""
    times = (np.arange(onset.size) + 1) / fps
    weights = np.exp(-((times[None, :] - starts[:, None]) ** 2) / (2 * sigma**2))
    return (onset[None, :] * weights).max(axis=1) / onset.max()


def cut_alignment_reward(decision: Decision, record: DecisionRecord, sigma: float = 0.5,
                         relative: bool = True, step: float = 0.1) -> float:
    """How well `start` sits on a motion onset of the chosen clip.

    The raw score is the Gaussian-weighted onset around the start offset, relative
    to the strongest onset anywhere in the clip. With ``relative=True`` (default)
    it is rescaled against the other start offsets that fit the target duration
    in the *same clip*: the clip's average start scores 0 and its best start 1.
    A start that is no better than picking an offset blindly therefore earns
    nothing, so a fixed global offset cannot collect this reward.
    ``relative=False`` gives the raw score (the reward used before 2026-11-12).

    sigma=0.5 s because the MSR-VTT mirror is 3 fps (one motion sample per 0.33 s).
    """
    cand = record.candidates[decision.clip]
    if not (cand.motion_fps > 0):
        raise ValueError(f"candidate {cand.clip_id!r} has invalid motion_fps={cand.motion_fps!r}")
    if not (sigma > 0):
        raise ValueError(f"sigma must be positive, got {sigma!r}")
    if not (step > 0):
        raise ValueError(f"step must be positive, got {step!r}")
    onset = np.maximum(np.diff(cand.motion), 0.0)
    if onset.size == 0 or onset.max() <= 0:
        return 0.0
    raw = float(_proximity(onset, cand.motion_fps, np.array([decision.start]), sigma)[0])
    if not relative:
        return raw
    last = max(0.0, float(cand.duration) - float(record.target_duration))
    curve = _proximity(onset, cand.motion_fps, np.arange(0.0, last + 1e-9, step), sigma)
    base, top = float(curve.mean()), float(curve.max())
    if top - base < 1e-9:
        return 0.0  # one usable start, or every start is equally good
    return float(np.clip((raw - base) / (top - base), 0.0, 1.0))
