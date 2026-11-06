"""Cut alignment: the cut lands on a beat, so a visual onset should sit near `start`."""
from __future__ import annotations

import numpy as np

from rewards.schema import Decision, DecisionRecord


def cut_alignment_reward(decision: Decision, record: DecisionRecord, sigma: float = 0.5) -> float:
    """Gaussian-weighted motion onset around the start offset, relative to the
    strongest onset anywhere in the clip. The best possible start scores 1.0.
    sigma=0.5 s because the MSR-VTT mirror is 3 fps (one motion sample per 0.33 s)."""
    cand = record.candidates[decision.clip]
    if not (cand.motion_fps > 0):
        raise ValueError(f"candidate {cand.clip_id!r} has invalid motion_fps={cand.motion_fps!r}")
    if not (sigma > 0):
        raise ValueError(f"sigma must be positive, got {sigma!r}")
    onset = np.maximum(np.diff(cand.motion), 0.0)
    if onset.size == 0 or onset.max() <= 0:
        return 0.0
    # onset[i] is the change between frame i and i + 1
    times = (np.arange(onset.size) + 1) / cand.motion_fps
    weights = np.exp(-((times - decision.start) ** 2) / (2 * sigma**2))
    return float((onset * weights).max() / onset.max())
