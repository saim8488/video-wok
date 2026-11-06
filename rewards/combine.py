"""Weighted combination of the component rewards."""
from __future__ import annotations

import math

from rewards.cut_alignment import cut_alignment_reward
from rewards.duration import duration_reward
from rewards.energy import energy_reward
from rewards.format import format_reward, parse_decision
from rewards.schema import DecisionRecord
from rewards.semantic import semantic_reward

COMPONENTS = {
    "semantic": semantic_reward,
    "energy": energy_reward,
    "duration": duration_reward,
    "cut": cut_alignment_reward,
}

DEFAULT_WEIGHTS = {"semantic": 0.4, "energy": 0.2, "duration": 0.2, "cut": 0.1, "format": 0.1}

INVALID_PENALTY = -1.0


def validate_weights(weights: dict[str, float]) -> dict[str, float]:
    """Reject unknown, negative, non-finite or all-zero weights.

    A typo in a config file would otherwise silently drop a reward component and
    change the experiment; failing here keeps the configured ablation honest.
    """
    if not isinstance(weights, dict) or not weights:
        raise ValueError(f"weights must be a non-empty dict, got {weights!r}")
    unknown = sorted(set(weights) - set(DEFAULT_WEIGHTS))
    if unknown:
        raise ValueError(
            f"unknown reward weight(s): {unknown}; valid: {sorted(DEFAULT_WEIGHTS)}"
        )
    clean = {}
    for name, w in weights.items():
        if isinstance(w, bool) or not isinstance(w, (int, float)):
            raise ValueError(f"weight for {name!r} must be numeric, got {w!r}")
        w = float(w)
        if not math.isfinite(w) or w < 0:
            raise ValueError(f"weight for {name!r} must be finite and >= 0, got {w!r}")
        clean[name] = w
    if sum(clean.values()) <= 0:
        raise ValueError(f"at least one reward weight must be positive, got {weights!r}")
    return clean


def score_components(completion: str, record: DecisionRecord) -> dict[str, float] | None:
    """Every component score for one completion, or None if it doesn't parse."""
    if not record.candidates:
        raise ValueError(f"record {record.record_id!r} has no candidates")
    k = len(record.candidates)
    decision = parse_decision(completion, k)
    if decision is None:
        return None
    scores = {name: fn(decision, record) for name, fn in COMPONENTS.items()}
    scores["format"] = format_reward(completion, k)
    return scores


def total_reward(completion: str, record: DecisionRecord,
                 weights: dict[str, float] | None = None) -> float:
    weights = validate_weights(DEFAULT_WEIGHTS if weights is None else weights)
    scores = score_components(completion, record)
    if scores is None:
        return INVALID_PENALTY
    return sum(w * scores[name] for name, w in weights.items())
