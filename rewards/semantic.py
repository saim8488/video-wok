"""Semantic match: CLIP similarity between the chosen clip and the storyboard line."""
from __future__ import annotations

import numpy as np

from rewards.schema import Decision, DecisionRecord


def candidate_similarities(record: DecisionRecord) -> np.ndarray:
    return np.array([float(c.clip_emb @ record.text_emb) for c in record.candidates])


def semantic_reward(decision: Decision, record: DecisionRecord, normalize: str = "minmax") -> float:
    """Raw CLIP cosine sits in a narrow band (~0.15-0.35), so by default we min-max
    normalise within the candidate set: best candidate -> 1, worst -> 0."""
    sims = candidate_similarities(record)
    s = sims[decision.clip]
    if normalize == "raw":
        return float(s)
    if normalize != "minmax":
        raise ValueError(f"unknown normalize={normalize!r}")
    lo, hi = sims.min(), sims.max()
    if hi - lo < 1e-9:
        return 0.5
    return float((s - lo) / (hi - lo))
