"""Agreement and association statistics for human ratings.

Everything here is deliberately conservative: with too few tasks, constant
scores or missing pairs, the result is reported as ``unavailable`` instead of
inventing a correlation. RQ1 needs real ratings; this module only measures what
is in the file it is given.

Krippendorff's alpha for ordinal ratings is implemented directly (coincidence
matrix, ordinal difference function) so the project does not add a dependency
for one statistic.
"""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field

import numpy as np
from scipy import stats as scipy_stats

from rater_app.storage import Rating, RatingError, validate_rating


@dataclass(frozen=True)
class AlphaResult:
    alpha: float | None
    n_units: int
    n_ratings: int
    status: str

    def to_dict(self) -> dict:
        return {
            "alpha": None if self.alpha is None else round(self.alpha, 6),
            "n_units": self.n_units,
            "n_ratings": self.n_ratings,
            "status": self.status,
        }


def krippendorff_alpha_ordinal(units: list[dict[str, int]]) -> AlphaResult:
    """Ordinal Krippendorff's alpha for units of ``{rater_id: rating}``.

    Units with fewer than two ratings are ignored, as required by the statistic.
    Returns ``alpha=None`` and a human-readable status when the coefficient is
    undefined.
    """
    clean: list[dict[str, int]] = []
    n_ratings = 0
    for unit in units:
        if not isinstance(unit, dict):
            raise TypeError(f"each unit must be a dict, got {type(unit).__name__}")
        values = {}
        for rater, value in unit.items():
            values[rater] = validate_rating(value)
        if len(values) >= 2:
            clean.append(values)
            n_ratings += len(values)

    n_units = len(clean)
    if n_units < 2:
        return AlphaResult(None, n_units, n_ratings,
                           "unavailable: fewer than 2 tasks with at least 2 ratings")
    if n_ratings < 2:
        return AlphaResult(None, n_units, n_ratings, "unavailable: too few ratings")

    values = sorted({v for unit in clean for v in unit.values()})
    if len(values) < 2:
        return AlphaResult(None, n_units, n_ratings,
                           "unavailable: all ratings are identical")
    index = {v: i for i, v in enumerate(values)}
    n_c = {v: 0 for v in values}
    for unit in clean:
        for v in unit.values():
            n_c[v] += 1

    # Coincidence matrix.
    o = np.zeros((len(values), len(values)), dtype=float)
    for unit in clean:
        counts = Counter(unit.values())
        m = len(unit)
        for c, n_uc in counts.items():
            ic = index[c]
            for k, n_uk in counts.items():
                ik = index[k]
                if ic == ik:
                    o[ic, ik] += n_uc * (n_uc - 1) / (m - 1)
                else:
                    o[ic, ik] += n_uc * n_uk / (m - 1)

    # Expected coincidence matrix under independence.
    n = float(n_ratings)
    e = np.zeros_like(o)
    for c in values:
        ic = index[c]
        for k in values:
            ik = index[k]
            if ic == ik:
                e[ic, ik] = n_c[c] * (n_c[c] - 1) / (n - 1)
            else:
                e[ic, ik] = n_c[c] * n_c[k] / (n - 1)

    def ordinal_delta2(i: int, j: int) -> float:
        if i == j:
            return 0.0
        lo, hi = sorted((i, j))
        span = sum(n_c[values[g]] for g in range(lo, hi + 1))
        return (span - (n_c[values[lo]] + n_c[values[hi]]) / 2.0) ** 2

    do = 0.0
    de = 0.0
    for i in range(len(values)):
        for j in range(len(values)):
            d2 = ordinal_delta2(i, j)
            do += o[i, j] * d2
            de += e[i, j] * d2

    if not math.isfinite(de) or de <= 0:
        return AlphaResult(None, n_units, n_ratings,
                           "unavailable: expected disagreement is zero")
    alpha = 1.0 - do / de
    if not math.isfinite(alpha):
        return AlphaResult(None, n_units, n_ratings,
                           "unavailable: non-finite coefficient")
    return AlphaResult(float(alpha), n_units, n_ratings, "ok")


@dataclass(frozen=True)
class Association:
    n: int
    spearman: float | None = None
    spearman_p: float | None = None
    pearson: float | None = None
    pearson_p: float | None = None
    status: str = "ok"

    def to_dict(self) -> dict:
        def r(v: float | None) -> float | None:
            return None if v is None else round(float(v), 6)

        return {
            "n": self.n,
            "spearman": r(self.spearman),
            "spearman_p": r(self.spearman_p),
            "pearson": r(self.pearson),
            "pearson_p": r(self.pearson_p),
            "status": self.status,
        }


def associate(x: list[float], y: list[float]) -> Association:
    """Task-level Spearman/Pearson association, or an explicit unavailable reason."""
    if len(x) != len(y):
        raise ValueError(f"x and y must have the same length, got {len(x)} and {len(y)}")
    n = len(x)
    if n < 3:
        return Association(n, status="unavailable: fewer than 3 paired tasks")
    if len(set(float(v) for v in x)) < 2:
        return Association(n, status="unavailable: constant signal")
    if len(set(float(v) for v in y)) < 2:
        return Association(n, status="unavailable: constant ratings")
    try:
        rho, rho_p = scipy_stats.spearmanr(x, y)
        r, r_p = scipy_stats.pearsonr(x, y)
    except ValueError as e:
        return Association(n, status=f"unavailable: {e}")
    if not all(math.isfinite(float(v)) for v in (rho, rho_p, r, r_p)):
        return Association(n, status="unavailable: non-finite statistic")
    return Association(n, float(rho), float(rho_p), float(r), float(r_p), "ok")


@dataclass(frozen=True)
class TaskAggregate:
    task_id: str
    mean: float
    n: int
    ratings: tuple[int, ...] = field(default_factory=tuple)


def task_aggregates(ratings: list[Rating]) -> dict[str, TaskAggregate]:
    """Mean human rating per task. Invalid rows should already be excluded."""
    grouped: dict[str, list[int]] = {}
    for rating in ratings:
        if not isinstance(rating, Rating):
            raise TypeError(f"expected Rating, got {type(rating).__name__}")
        try:
            value = validate_rating(rating.rating)
        except RatingError as e:
            raise RatingError(f"task {rating.task_id!r}: {e}") from e
        grouped.setdefault(rating.task_id, []).append(value)
    out = {}
    for task_id, values in grouped.items():
        out[task_id] = TaskAggregate(
            task_id=task_id,
            mean=float(np.mean(values)),
            n=len(values),
            ratings=tuple(values),
        )
    return out


def rater_summary(ratings: list[Rating]) -> dict[str, dict]:
    grouped: dict[str, list[int]] = {}
    for rating in ratings:
        grouped.setdefault(rating.rater_id, []).append(rating.rating)
    return {
        rater: {"n": len(values), "mean": round(float(np.mean(values)), 6)}
        for rater, values in sorted(grouped.items())
    }
