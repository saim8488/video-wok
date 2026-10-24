"""Weighted combination of the component rewards."""
from __future__ import annotations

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


def score_components(completion: str, record: DecisionRecord) -> dict[str, float] | None:
    """Every component score for one completion, or None if it doesn't parse."""
    k = len(record.candidates)
    decision = parse_decision(completion, k)
    if decision is None:
        return None
    scores = {name: fn(decision, record) for name, fn in COMPONENTS.items()}
    scores["format"] = format_reward(completion, k)
    return scores


def total_reward(completion: str, record: DecisionRecord, weights: dict[str, float] | None = None) -> float:
    weights = DEFAULT_WEIGHTS if weights is None else weights
    scores = score_components(completion, record)
    if scores is None:
        return INVALID_PENALTY
    return sum(w * scores[name] for name, w in weights.items())
