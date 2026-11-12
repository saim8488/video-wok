"""Paired comparisons between saved policy predictions on one split.

Each pair is scored on the same records with the same reward weights, then
``paired_comparison`` gives the mean reward difference (first minus second), a
bootstrap interval over records and win/loss/tie counts. Clip agreement and the
clip-accuracy fix/break counts against the hidden target are added so a reward
gain can be traced to clip choice or to timing.

Usage:
    python -m eval.compare --records data/processed/val.pkl \
        --policy base=runs/eval_v2/base_predictions.jsonl \
        --policy dpo_s0=runs/eval_v3_relcut/dpo_s0_predictions.jsonl \
        --pair dpo_s0:base --out runs/eval_v3_relcut/paired
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from eval.io import atomic_text
from eval.metrics import evaluate_records, paired_comparison
from eval.predictions import align, load_predictions
from eval.report import load_eval_config
from rewards.schema import RecordStore
from train.config import load_reward_weights


def _rows(records, path, weights):
    preds = align([r.record_id for r in records], load_predictions(path), source=str(path))
    return evaluate_records(records, [p["completion"] for p in preds], weights)


def compare(records_path, policies: dict[str, str], pairs: list[tuple[str, str]],
            rewards_path="configs/rewards.yaml", config_path="configs/eval.yaml") -> dict:
    cfg = load_eval_config(config_path)["metrics"]
    kwargs = {"resamples": cfg["bootstrap_resamples"], "confidence": cfg["confidence"],
              "seed": cfg["seed"]}
    weights = load_reward_weights(rewards_path)
    records = RecordStore.from_pickle(records_path).records()
    rows = {name: _rows(records, path, weights) for name, path in policies.items()}
    out = {"records": str(records_path), "n": len(records), "policies": policies,
           "pairs": {}}
    for a, b in pairs:
        result = paired_comparison(rows[a], rows[b], **kwargs)
        by_b = {r.record_id: r for r in rows[b]}
        same = fixes = breaks = 0
        for ra in rows[a]:
            rb = by_b[ra.record_id]
            same += ra.clip is not None and ra.clip == rb.clip
            fixes += bool(ra.clip_correct) and not rb.clip_correct
            breaks += bool(rb.clip_correct) and not ra.clip_correct
        result.update(same_clip=same, clip_fixes=fixes, clip_breaks=breaks)
        out["pairs"][f"{a} - {b}"] = result
    return out


def format_markdown(result: dict) -> str:
    lines = [f"# Paired comparisons ({result['records']}, n={result['n']})", "",
             "| pair | mean diff | 95% CI | W/L/T | same clip | clip fixes/breaks |",
             "|---|---|---|---|---|---|"]
    for name, r in result["pairs"].items():
        ci = r["difference_ci"]
        lines.append(
            f"| {name} | {r['mean_difference']:+.4f} | {ci["ci_low"]:+.4f} to {ci["ci_high"]:+.4f} "
            f"| {r['wins']}/{r['losses']}/{r['ties']} | {r['same_clip']} "
            f"| {r['clip_fixes']}/{r['clip_breaks']} |")
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--records", required=True)
    ap.add_argument("--policy", action="append", required=True, help="name=predictions.jsonl")
    ap.add_argument("--pair", action="append", required=True, help="a:b, reports a minus b")
    ap.add_argument("--rewards", default="configs/rewards.yaml")
    ap.add_argument("--config", default="configs/eval.yaml")
    ap.add_argument("--out", required=True, help="output directory")
    args = ap.parse_args(argv)
    policies = dict(p.split("=", 1) for p in args.policy)
    pairs = [tuple(p.split(":", 1)) for p in args.pair]
    for a, b in pairs:
        for n in (a, b):
            if n not in policies:
                ap.error(f"pair names unknown policy {n!r}")
    result = compare(args.records, policies, pairs, args.rewards, args.config)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    atomic_text(out / "paired.json", json.dumps(result, indent=2) + "\n")
    md = format_markdown(result)
    atomic_text(out / "paired.md", md)
    print(md)


if __name__ == "__main__":
    main()
