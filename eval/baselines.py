"""Deterministic baselines for the automatic evaluation.

``first`` and ``random`` are deployable no-learning baselines. ``target_clip``
and ``reward_oracle`` read hidden metadata or hidden media features, so they are
upper-bound references, not policies that the model could run.
"""
from __future__ import annotations

import hashlib
import json

import numpy as np

from rewards.combine import COMPONENTS, validate_weights
from rewards.schema import Decision, DecisionRecord

BASELINES = ("random", "first", "target_clip", "reward_oracle")


class BaselineError(ValueError):
    """A baseline cannot be built for these records."""


def _json_decision(decision: Decision) -> str:
    return json.dumps(
        {"clip": int(decision.clip), "start": round(float(decision.start), 6)}
    )


def _target_index(record: DecisionRecord) -> int:
    target = record.meta.get("target_index")
    if isinstance(target, bool) or not isinstance(target, int):
        raise BaselineError(
            f"record {record.record_id!r} has no integer meta['target_index']"
        )
    if not 0 <= target < len(record.candidates):
        raise BaselineError(
            f"record {record.record_id!r} has an out-of-range target_index {target!r}"
        )
    return target


def _rng_for(record: DecisionRecord, seed: int) -> np.random.Generator:
    # A stable per-record stream, independent of Python's hash randomisation.
    digest = hashlib.sha256(f"{seed}:{record.record_id}".encode("utf-8")).digest()[:8]
    return np.random.default_rng(int.from_bytes(digest, "big"))


def random_decision(record: DecisionRecord, seed: int) -> Decision:
    if not record.candidates:
        raise BaselineError(f"record {record.record_id!r} has no candidates")
    rng = _rng_for(record, seed)
    clip = int(rng.integers(len(record.candidates)))
    candidate = record.candidates[clip]
    room = max(float(candidate.duration) - float(record.target_duration), 0.0)
    start = float(rng.uniform(0.0, room)) if room > 0 else 0.0
    return Decision(clip, start)


def decision_reward(decision: Decision, record: DecisionRecord, weights: dict[str, float]) -> float:
    scores = {name: float(fn(decision, record)) for name, fn in COMPONENTS.items()}
    scores["format"] = 1.0
    return sum(float(weights[name]) * scores[name] for name in weights)


def oracle_decision(
    record: DecisionRecord,
    weights: dict[str, float],
    *,
    step: float = 0.25,
) -> Decision:
    """Argmax over the clip x start grid, reading the hidden reward features."""
    if not record.candidates:
        raise BaselineError(f"record {record.record_id!r} has no candidates")
    if not np.isfinite(step) or step <= 0:
        raise BaselineError(f"step must be positive and finite, got {step!r}")

    best_score = -np.inf
    best: Decision | None = None
    for clip, candidate in enumerate(record.candidates):
        room = max(float(candidate.duration) - float(record.target_duration), 0.0)
        starts = np.arange(0.0, room + 1e-6, step)
        if starts.size == 0:
            starts = np.array([0.0])
        for start in starts:
            decision = Decision(clip, float(start))
            score = decision_reward(decision, record, weights)
            if score > best_score:
                best_score = score
                best = decision
    if best is None:  # defensive: every record has at least one candidate
        raise BaselineError(f"record {record.record_id!r} produced no oracle decision")
    return best


def make_predictions(
    records: list[DecisionRecord],
    kind: str,
    weights: dict[str, float],
    *,
    seed: int = 0,
    step: float = 0.25,
) -> list[dict]:
    if kind not in BASELINES:
        raise BaselineError(f"unknown baseline {kind!r}; valid: {list(BASELINES)}")
    if not records:
        raise BaselineError("no records to build baseline predictions from")
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise BaselineError(f"seed must be an integer, got {seed!r}")
    clean_weights = validate_weights(weights)

    rows: list[dict] = []
    for record in records:
        if kind == "random":
            decision = random_decision(record, seed)
        elif kind == "first":
            if not record.candidates:
                raise BaselineError(f"record {record.record_id!r} has no candidates")
            decision = Decision(0, 0.0)
        elif kind == "target_clip":
            decision = Decision(_target_index(record), 0.0)
        else:
            decision = oracle_decision(record, clean_weights, step=step)
        rows.append({
            "record_id": record.record_id,
            "completion": _json_decision(decision),
            "source": kind,
        })
    return rows
