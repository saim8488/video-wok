"""Automatic evaluation metrics and bootstrap intervals.

The evaluated quantity is the hidden media reward of the chosen edit. Invalid or
unparseable completions receive the same ``INVALID_PENALTY`` as training. This
module never pretends a model was trained: it only measures the predictions it
is given.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from rewards.combine import INVALID_PENALTY, score_components, validate_weights
from rewards.format import parse_decision
from rewards.schema import DecisionRecord


class EvaluationError(ValueError):
    """The records or predictions cannot be evaluated."""


@dataclass(frozen=True)
class RowResult:
    record_id: str
    completion: str
    parsed: bool
    fits_window: bool
    reward: float
    scores: dict[str, float] | None
    clip: int | None
    start: float | None
    target_clip: int | None
    clip_correct: bool | None

    def to_dict(self) -> dict:
        return {
            "record_id": self.record_id,
            "parsed": self.parsed,
            "fits_window": self.fits_window,
            "reward": round(float(self.reward), 6),
            "clip": self.clip,
            "start": None if self.start is None else round(float(self.start), 6),
            "target_clip": self.target_clip,
            "clip_correct": self.clip_correct,
            "scores": (
                None
                if self.scores is None
                else {name: round(float(value), 6) for name, value in self.scores.items()}
            ),
        }


def _target_index(record: DecisionRecord) -> int | None:
    target = record.meta.get("target_index")
    if isinstance(target, bool) or not isinstance(target, int):
        return None
    if not 0 <= target < len(record.candidates):
        return None
    return target


def _fits_window(record: DecisionRecord, clip: int, start: float) -> bool:
    candidate = record.candidates[clip]
    return start + float(record.target_duration) <= float(candidate.duration) + 1e-9


def evaluate_one(
    record: DecisionRecord,
    completion: str,
    weights: dict[str, float],
) -> RowResult:
    if not isinstance(completion, str) or not completion.strip():
        raise EvaluationError(
            f"completion for record {record.record_id!r} must be a non-empty string"
        )
    clean_weights = validate_weights(weights)
    decision = parse_decision(completion, len(record.candidates))
    target = _target_index(record)
    if decision is None:
        return RowResult(
            record_id=record.record_id,
            completion=completion,
            parsed=False,
            fits_window=False,
            reward=INVALID_PENALTY,
            scores=None,
            clip=None,
            start=None,
            target_clip=target,
            clip_correct=None,
        )

    scores = score_components(completion, record)
    if scores is None:  # defensive: parse_decision succeeded above
        raise EvaluationError(
            f"record {record.record_id!r}: parser accepted a completion that scoring rejected"
        )
    total = sum(float(clean_weights[name]) * float(scores[name]) for name in clean_weights)
    if not math.isfinite(total):
        raise EvaluationError(f"record {record.record_id!r}: non-finite reward")
    return RowResult(
        record_id=record.record_id,
        completion=completion,
        parsed=True,
        fits_window=_fits_window(record, decision.clip, decision.start),
        reward=float(total),
        scores={name: float(value) for name, value in scores.items()},
        clip=decision.clip,
        start=float(decision.start),
        target_clip=target,
        clip_correct=None if target is None else decision.clip == target,
    )


def evaluate_records(
    records: list[DecisionRecord],
    completions: list[str] | tuple[str, ...],
    weights: dict[str, float],
) -> list[RowResult]:
    if not records:
        raise EvaluationError("no records to evaluate")
    if len(records) != len(completions):
        raise EvaluationError(
            f"records and completions must have the same length, got "
            f"{len(records)} and {len(completions)}"
        )
    ids = [record.record_id for record in records]
    if len(set(ids)) != len(ids):
        raise EvaluationError("records contain duplicate record_id values")
    clean = validate_weights(weights)
    return [
        evaluate_one(record, completion, clean)
        for record, completion in zip(records, completions)
    ]


def bootstrap_mean(
    values: list[float] | tuple[float, ...] | np.ndarray,
    *,
    resamples: int = 2000,
    confidence: float = 0.95,
    seed: int = 0,
) -> dict:
    """Percentile bootstrap interval for a mean.

    With fewer than two values the interval is reported as unavailable rather
    than returning a meaningless point interval.
    """
    if isinstance(resamples, bool) or not isinstance(resamples, int) or resamples < 1:
        raise EvaluationError(f"resamples must be a positive integer, got {resamples!r}")
    if not (0 < confidence < 1):
        raise EvaluationError(f"confidence must be between 0 and 1, got {confidence!r}")
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise EvaluationError(f"seed must be an integer, got {seed!r}")

    arr = np.asarray(values, dtype=float)
    if arr.ndim != 1:
        raise EvaluationError("values must be one-dimensional")
    if arr.size == 0:
        raise EvaluationError("values must not be empty")
    if not np.all(np.isfinite(arr)):
        raise EvaluationError("values must be finite")
    n = int(arr.size)
    if n < 2:
        return {
            "n": n,
            "mean": round(float(arr.mean()), 6),
            "ci_low": None,
            "ci_high": None,
            "confidence": confidence,
            "resamples": resamples,
            "status": "unavailable: fewer than 2 values",
        }

    rng = np.random.default_rng(seed)
    means = np.empty(resamples, dtype=float)
    chunk = max(1, 2_000_000 // n)
    for start in range(0, resamples, chunk):
        stop = min(start + chunk, resamples)
        indices = rng.integers(0, n, size=(stop - start, n))
        means[start:stop] = arr[indices].mean(axis=1)
    alpha = (1.0 - confidence) / 2.0
    lo, hi = np.percentile(means, [100.0 * alpha, 100.0 * (1.0 - alpha)])
    return {
        "n": n,
        "mean": round(float(arr.mean()), 6),
        "ci_low": round(float(lo), 6),
        "ci_high": round(float(hi), 6),
        "confidence": confidence,
        "resamples": resamples,
        "status": "ok",
    }


def _rate(values: list[bool]) -> float | None:
    if not values:
        return None
    return float(sum(bool(value) for value in values) / len(values))


def aggregate(
    rows: list[RowResult],
    *,
    resamples: int = 2000,
    confidence: float = 0.95,
    seed: int = 0,
) -> dict:
    if not rows:
        raise EvaluationError("no rows to aggregate")
    parsed = [row for row in rows if row.parsed]
    clips = [row.clip_correct for row in rows if row.clip_correct is not None]
    components: dict[str, float | None] = {}
    if parsed:
        for name in parsed[0].scores or {}:
            components[name] = round(
                float(np.mean([row.scores[name] for row in parsed if row.scores])), 6
            )
    else:
        components = {}

    return {
        "n": len(rows),
        "parse_rate": _rate([row.parsed for row in rows]),
        "fits_window_rate": _rate([row.fits_window for row in rows]),
        "clip_accuracy": _rate(clips),
        "clip_accuracy_n": len(clips),
        "mean_reward": round(float(np.mean([row.reward for row in rows])), 6),
        "mean_reward_ci": bootstrap_mean(
            [row.reward for row in rows],
            resamples=resamples,
            confidence=confidence,
            seed=seed,
        ),
        "mean_parsed_reward": (
            round(float(np.mean([row.reward for row in parsed])), 6) if parsed else None
        ),
        "mean_component_scores": components,
    }


def paired_comparison(
    candidate: list[RowResult],
    baseline: list[RowResult],
    *,
    resamples: int = 2000,
    confidence: float = 0.95,
    seed: int = 0,
    tolerance: float = 1e-12,
) -> dict:
    """Paired reward difference, bootstrap interval and win/loss/tie counts."""
    if len(candidate) != len(baseline):
        raise EvaluationError(
            f"comparison rows must align, got {len(candidate)} and {len(baseline)}"
        )
    candidate_by_id = {row.record_id: row for row in candidate}
    baseline_by_id = {row.record_id: row for row in baseline}
    if len(candidate_by_id) != len(candidate) or len(baseline_by_id) != len(baseline):
        raise EvaluationError("comparison rows contain duplicate record_id values")
    if set(candidate_by_id) != set(baseline_by_id):
        raise EvaluationError("comparison rows cover different record_id sets")

    diffs = []
    wins = losses = ties = 0
    for record_id in candidate_by_id:
        diff = candidate_by_id[record_id].reward - baseline_by_id[record_id].reward
        diffs.append(float(diff))
        if diff > tolerance:
            wins += 1
        elif diff < -tolerance:
            losses += 1
        else:
            ties += 1

    interval = bootstrap_mean(
        diffs, resamples=resamples, confidence=confidence, seed=seed
    )
    return {
        "n": len(diffs),
        "mean_difference": round(float(np.mean(diffs)), 6),
        "difference_ci": interval,
        "wins": wins,
        "losses": losses,
        "ties": ties,
    }
