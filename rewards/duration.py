"""Duration fit: the clip must have enough footage after `start` to fill the segment."""
from __future__ import annotations

from rewards.schema import Decision, DecisionRecord


def duration_reward(decision: Decision, record: DecisionRecord, power: float = 2.0) -> float:
    target = float(record.target_duration)
    if not (target > 0):
        raise ValueError(f"target_duration must be positive, got {target!r}")
    if power <= 0:
        raise ValueError(f"power must be positive, got {power!r}")
    available = float(record.candidates[decision.clip].duration) - float(decision.start)
    if available >= target:
        return 1.0
    if available <= 0:
        return 0.0
    return (available / target) ** power
