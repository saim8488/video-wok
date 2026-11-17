"""Collect the saved run outputs in runs/ into small CSV files.

Nothing is re-trained, re-generated or re-scored here: the script only parses
files the final runs already wrote (training logs, evaluation reports, paired
comparison reports and saved model answers). Run it once from the repository
root on the machine that holds runs/ (a few seconds, no GPU):

    python submission/results/export_results.py

It writes four files next to this script. The analysis notebook
(submission/23i-0121_B.ipynb) reads only the CSV files in this folder, so it runs
anywhere without runs/, the raw media or the model weights.

- training_logs.csv  the metrics TRL logged every 10 steps of each training run
                     (runs/*.log).
- components.csv     mean reward, 95% CI, clip accuracy and the mean of every
                     reward component per policy (runs/eval_*/<policy>/report.json).
- paired_all.csv     every paired comparison, with CLIP and SigLIP rewards
                     (runs/eval_*/paired/paired.json).
- predictions.csv    the clip and start time each policy answered on each record,
                     and its generation time (runs/eval_*/<policy>_predictions.jsonl).

Column meanings are in submission/codebook.md.
"""
from __future__ import annotations

import ast
import csv
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RUNS = REPO / "runs"
OUT = Path(__file__).resolve().parent

# Report folder name -> policy name used in the paper and in policy_results.csv.
NAMES = {"base": "base", "sft": "sft_best_of_8", "dpo_s0": "dpo_s0", "dpo_s1": "dpo_s1",
         "dpo_s2": "dpo_s2", "grpo_sum": "grpo_sum", "grpo_mo": "grpo_mo",
         "grpo_mo_dpo": "grpo_mo_from_dpo", "grpo_v2": "grpo_v2"}
# (split, semantic encoder, evaluation folder)
EVALS = [("val", "clip", "eval_v3_relcut"), ("val", "siglip", "eval_v3_siglip"),
         ("test", "clip", "eval_test")]


def _write(name: str, rows: list[dict]) -> None:
    cols = list(dict.fromkeys(k for r in rows for k in r))
    with open(OUT / name, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, cols)
        w.writeheader()
        w.writerows(rows)
    print(f"{name}: {len(rows)} rows")


def _summary(split, encoder, policy, block, latency=None) -> dict:
    ci = block["mean_reward_ci"]
    return {"split": split, "encoder": encoder, "policy": policy,
            "mean_reward": block["mean_reward"], "ci_low": ci["ci_low"], "ci_high": ci["ci_high"],
            "clip_accuracy": block["clip_accuracy"], "parse_rate": block["parse_rate"],
            **block["mean_component_scores"],
            "latency_p50_s": None if latency is None else latency.get("median_s")}


def export_components() -> None:
    rows = []
    for split, encoder, folder in EVALS:
        baselines_done = False
        for name, policy in NAMES.items():
            path = RUNS / folder / name / "report.json"
            if not path.exists():
                continue
            rep = json.loads(path.read_text(encoding="utf-8"))
            rows.append(_summary(split, encoder, policy, rep["candidate"],
                                 rep.get("latency", {}).get("summary")))
            if not baselines_done:  # the same baselines are stored in every report
                rows += [_summary(split, encoder, b, rep["baselines"][b])
                         for b in ("first", "random", "target_clip", "reward_oracle")]
                baselines_done = True
    _write("components.csv", rows)


def export_paired() -> None:
    rows = []
    for split, encoder, folder in EVALS:
        rep = json.loads((RUNS / folder / "paired" / "paired.json").read_text(encoding="utf-8"))
        for pair, r in rep["pairs"].items():
            a, b = (NAMES.get(x, x) for x in pair.split(" - "))
            ci = r["difference_ci"]
            rows.append({"split": split, "encoder": encoder, "pair": f"{a} - {b}",
                         "diff": r["mean_difference"], "ci_low": ci["ci_low"],
                         "ci_high": ci["ci_high"], "wins": r["wins"], "losses": r["losses"],
                         "ties": r["ties"], "same_clip": r["same_clip"],
                         "fixes": r["clip_fixes"], "breaks": r["clip_breaks"]})
    _write("paired_all.csv", rows)


# Saved answers. grpo_v1 and grpo_v2 are the GRPO runs trained with the absolute
# cut reward (before / after the motion fix), kept to show the two loopholes.
PREDICTIONS = {
    "val": {"base": "eval_v2/base", "sft_best_of_8": "eval_v2/sft",
            "grpo_v1": "eval_v2/grpo_v1", "grpo_v2": "eval_v2/grpo_v2",
            "dpo_s0": "eval_v3_relcut/dpo_s0", "dpo_s1": "eval_v3_relcut/dpo_s1",
            "dpo_s2": "eval_v3_relcut/dpo_s2", "grpo_sum": "eval_v3_relcut/grpo_sum",
            "grpo_mo": "eval_v3_relcut/grpo_mo", "grpo_mo_from_dpo": "eval_v3_relcut/grpo_mo_dpo"},
    "test": {p: f"eval_test/{p}" for p in
             ("base", "dpo_s0", "dpo_s1", "dpo_s2", "grpo_sum", "grpo_mo")},
}


def export_predictions() -> None:
    rows = []
    for split, policies in PREDICTIONS.items():
        for policy, stem in policies.items():
            for line in open(RUNS / f"{stem}_predictions.jsonl", encoding="utf-8"):
                p = json.loads(line)
                try:
                    ans = json.loads(p["completion"])
                    clip, start = int(ans["clip"]), float(ans["start"])
                except (ValueError, KeyError, TypeError):
                    clip = start = None  # unparseable answer (none in the final runs)
                rows.append({"split": split, "policy": policy, "record_id": p["record_id"],
                             "clip": clip, "start": start,
                             "latency_s": round(p.get("latency_s", float("nan")), 4)})
    _write("predictions.csv", rows)


# training run -> log file. TRL logged the metrics every 10 steps.
LOGS = {
    "grpo_v1": "grpo_v1.log", "grpo_v2": "grpo_v2.log", "grpo_sum": "grpo_sum.log",
    "grpo_mo": "grpo_mo.log", "grpo_mo_from_dpo": "grpo_mo_dpo.log",
    "grpo_semantic_only_t09_g4": "grpo_semantic_only.log",
    "grpo_semantic_only_t12_g8": "grpo_semantic_only_t12_g8.log",
    "dpo_s0": "dpo_s0.log", "dpo_s1": "dpo_s1.log", "dpo_s2": "dpo_s2.log",
    "sft_best_of_8": "sft.log",
}
LOG_KEYS = {
    "loss": "loss", "reward": "reward", "reward_std": "reward_std",
    "frac_reward_zero_std": "frac_zero_std", "entropy": "entropy",
    "rewards/reward_semantic/mean": "semantic", "rewards/reward_energy/mean": "energy",
    "rewards/reward_duration/mean": "duration", "rewards/reward_cut/mean": "cut",
    "rewards/reward_format/mean": "format",
    "rewards/accuracies": "dpo_accuracy", "rewards/margins": "dpo_margin",
}


def export_training_logs(logging_steps: int = 10) -> None:
    rows = []
    for run, name in LOGS.items():
        text = (RUNS / name).read_text(encoding="utf-8", errors="replace")
        step = 0
        for blob in re.findall(r"\{'[^{}]*\}", text):
            d = ast.literal_eval(blob)
            if "loss" not in d or "train_runtime" in d:
                continue  # skip the reward-weight line and the end-of-run summary
            step += logging_steps
            rows.append({"run": run, "step": step,
                         **{col: float(d[k]) for k, col in LOG_KEYS.items() if k in d}})
    _write("training_logs.csv", rows)


if __name__ == "__main__":
    export_training_logs()
    export_components()
    export_paired()
    export_predictions()
