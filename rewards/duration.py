"""Duration fit: the clip must have enough footage after `start` to fill the segment."""
from __future__ import annotations

from rewards.schema import Decision, DecisionRecord


def duration_reward(decision: Decision, record: DecisionRecord, power: float = 2.0) -> float:
    available = record.candidates[decision.clip].duration - decision.start
    target = record.target_duration
    if available >= target:
        return 1.0
    if available <= 0:
        return 0.0
    return (available / target) ** power
