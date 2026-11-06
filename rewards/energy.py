"""Energy match: motion in the chosen window should track the beat strength."""
from __future__ import annotations

import numpy as np

from rewards.schema import Candidate, Decision, DecisionRecord


def window_slice(cand: Candidate, start: float, length: float) -> np.ndarray:
    if not (cand.motion_fps > 0):
        raise ValueError(f"candidate {cand.clip_id!r} has invalid motion_fps={cand.motion_fps!r}")
    if not np.isfinite(length) or length <= 0:
        raise ValueError(f"window length must be positive, got {length!r}")
    i0 = int(round(start * cand.motion_fps))
    i1 = int(round((start + length) * cand.motion_fps))
    return cand.motion[max(i0, 0) : max(i1, i0 + 1)]


def energy_reward(decision: Decision, record: DecisionRecord) -> float:
    """1 - |mean window motion - beat strength|; both live in [0, 1]."""
    cand = record.candidates[decision.clip]
    window = window_slice(cand, decision.start, record.target_duration)
    if window.size == 0:
        return 0.0
    m = float(np.clip(window.mean(), 0.0, 1.0))
    return 1.0 - abs(m - float(record.beat_strength))
