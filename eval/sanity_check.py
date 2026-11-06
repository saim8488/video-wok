"""Dataset sanity check and reward-oracle baselines.

The heuristic is the "upper-bound-ish" reference from the plan: it reads the
hidden features and takes the argmax of the reward over clip x start grid.
If it picks the matching clip almost always, the distractors are too easy.

Usage:
    python -m eval.sanity_check data/processed/val.pkl
"""
from __future__ import annotations

import argparse

import numpy as np

from rewards.combine import COMPONENTS, DEFAULT_WEIGHTS
from rewards.energy import window_slice
from rewards.schema import Decision, DecisionRecord, RecordStore

NAMES = ["semantic", "energy", "duration", "cut"]


def score(d: Decision, r: DecisionRecord, names=NAMES) -> float:
    return sum(DEFAULT_WEIGHTS[n] * COMPONENTS[n](d, r) for n in names)


def heuristic(r: DecisionRecord, names=NAMES, step: float = 0.25) -> tuple[float, Decision]:
    if not r.candidates:
        raise ValueError(f"record {r.record_id!r} has no candidates")
    if not (step > 0):
        raise ValueError(f"step must be positive, got {step!r}")
    best = (-np.inf, Decision(0, 0.0))
    for k, c in enumerate(r.candidates):
        for st in np.arange(0.0, max(c.duration - r.target_duration, 0.0) + 1e-6, step):
            d = Decision(k, float(st))
            best = max(best, (score(d, r, names), d), key=lambda x: x[0])
    return best


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("records")
    args = ap.parse_args()
    recs = list(RecordStore.from_pickle(args.records)._by_id.values())
    if not recs:
        raise SystemExit(f"error: {args.records} contains no records")
    rng = np.random.default_rng(0)

    target = [r.meta["target_index"] for r in recs]
    full = [heuristic(r) for r in recs]
    sem = [heuristic(r, ["semantic"])[1].clip for r in recs]
    print(f"{len(recs)} records")
    print(f"semantic-only heuristic picks target: {100 * np.mean(np.array(sem) == target):.1f}%")
    print(f"full-reward heuristic picks target:   {100 * np.mean([d.clip for _, d in full] == np.array(target)):.1f}%")
    print("mean reward (no format term):")
    print(f"  heuristic    {np.mean([s for s, _ in full]):.3f}")
    print(f"  random       {np.mean([score(Decision(int(rng.integers(len(r.candidates))), 0.0), r) for r in recs]):.3f}")
    print(f"  always-first {np.mean([score(Decision(0, 0.0), r) for r in recs]):.3f}")
    print(f"  oracle-clip  {np.mean([score(Decision(t, 0.0), r) for t, r in zip(target, recs)]):.3f}  (target clip, start 0)")

    bs = [r.beat_strength for r in recs]
    cands = [(c, r.target_duration) for r in recs for c in r.candidates]
    wm0 = [window_slice(c, 0.0, d).mean() for c, d in cands]
    wmr = [window_slice(c, rng.uniform(0, max(c.duration - d, 0.0)), d).mean() for c, d in cands]
    pct = lambda x: np.percentile(x, [10, 50, 90]).round(2)
    print(f"beat strength p10/50/90  {pct(bs)}")
    print(f"window motion p10/50/90  {pct(wmr)} random start, {pct(wm0)} at start 0 (clip openings are calmer)")
    print(f"segment dur   p10/50/90  {pct([r.target_duration for r in recs])}")
    print("motion buckets", {b: sum(c.motion_bucket == b for r in recs for c in r.candidates)
                             for b in ("low", "medium", "high")})


if __name__ == "__main__":
    main()
