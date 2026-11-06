"""Build an automatic-evaluation report for a split.

The report can be built without a trained model: omit ``--predictions`` to
evaluate only the deterministic baselines. Supplying a policy prediction file
adds the candidate metrics, paired comparisons, latency summary and (if cost
assumptions are configured) an inference-only cost estimate.

No report produced here is a training result. RQ1 still needs real human ratings.

Usage:
    python -m eval.report --records data/processed/val.pkl
    python -m eval.report --records data/processed/val.pkl \
        --predictions runs/eval/grpo_predictions.jsonl --out runs/eval
"""
from __future__ import annotations

import argparse
import json
import math
import pickle
from datetime import datetime, timezone
from pathlib import Path

import yaml

from eval.baselines import BASELINES, BaselineError, make_predictions
from eval.cost import CostError, inference_gpu_cost
from eval.io import atomic_text
from eval.latency import LatencyError, summarize_latencies
from eval.metrics import aggregate, evaluate_records, paired_comparison
from eval.predictions import PredictionError, align, load_predictions
from rewards.schema import RecordStore
from train.config import ConfigError, load_reward_weights

TOP_KEYS = frozenset({"baselines", "metrics", "cost"})
METRIC_KEYS = frozenset({"bootstrap_resamples", "confidence", "seed", "oracle_step"})
COST_KEYS = frozenset({
    "currency", "gpu_hourly_usd", "gpu_power_kw", "electricity_usd_per_kwh",
    "api_input_usd_per_mtok", "api_output_usd_per_mtok",
})


class ReportError(RuntimeError):
    """The evaluation inputs or configuration are invalid."""


def _mapping(value: object, where: str) -> dict:
    if not isinstance(value, dict):
        raise ReportError(f"{where} must be a mapping, got {type(value).__name__}")
    return value


def _check_keys(mapping: dict, allowed: frozenset[str], where: str) -> None:
    missing = sorted(allowed - set(mapping))
    extra = sorted(set(mapping) - allowed)
    if missing or extra:
        parts = []
        if missing:
            parts.append(f"missing {missing}")
        if extra:
            parts.append(f"unknown {extra}")
        raise ReportError(f"{where} has {' and '.join(parts)}; allowed keys: {sorted(allowed)}")


def _number(value: object, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ReportError(f"{where} must be numeric, got {value!r}")
    value = float(value)
    if not math.isfinite(value):
        raise ReportError(f"{where} must be finite, got {value!r}")
    return value


def _optional_number(value: object, where: str) -> float | None:
    if value is None:
        return None
    value = _number(value, where)
    if value < 0:
        raise ReportError(f"{where} must be >= 0, got {value!r}")
    return value


def load_eval_config(path: str | Path = "configs/eval.yaml") -> dict:
    p = Path(path)
    if not p.exists():
        raise ReportError(f"evaluation config not found: {p}")
    try:
        doc = yaml.safe_load(p.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise ReportError(f"evaluation config is not valid YAML: {p}: {e}") from e
    doc = _mapping(doc, "config")
    _check_keys(doc, TOP_KEYS, "config")

    baselines = doc.get("baselines")
    if not isinstance(baselines, list) or not baselines:
        raise ReportError("baselines must be a non-empty list")
    clean_baselines = []
    for i, name in enumerate(baselines):
        if not isinstance(name, str) or name not in BASELINES:
            raise ReportError(
                f"baselines[{i}] must be one of {list(BASELINES)}, got {name!r}"
            )
        clean_baselines.append(name)
    if len(set(clean_baselines)) != len(clean_baselines):
        raise ReportError(f"baselines contains duplicates: {clean_baselines!r}")

    metrics = _mapping(doc.get("metrics"), "metrics")
    _check_keys(metrics, METRIC_KEYS, "metrics")
    resamples = metrics.get("bootstrap_resamples")
    if isinstance(resamples, bool) or not isinstance(resamples, int) or resamples < 1:
        raise ReportError(
            f"metrics.bootstrap_resamples must be a positive integer, got {resamples!r}"
        )
    confidence = _number(metrics.get("confidence"), "metrics.confidence")
    if not 0 < confidence < 1:
        raise ReportError(f"metrics.confidence must be between 0 and 1, got {confidence!r}")
    seed = metrics.get("seed")
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        raise ReportError(f"metrics.seed must be a non-negative integer, got {seed!r}")
    oracle_step = _number(metrics.get("oracle_step"), "metrics.oracle_step")
    if oracle_step <= 0:
        raise ReportError(f"metrics.oracle_step must be > 0, got {oracle_step!r}")

    cost = _mapping(doc.get("cost"), "cost")
    _check_keys(cost, COST_KEYS, "cost")
    currency = cost.get("currency")
    if not isinstance(currency, str) or not currency.strip():
        raise ReportError(f"cost.currency must be a non-empty string, got {currency!r}")
    clean_cost = {"currency": currency.strip()}
    for key in COST_KEYS - {"currency"}:
        clean_cost[key] = _optional_number(cost.get(key), f"cost.{key}")

    return {
        "baselines": clean_baselines,
        "metrics": {
            "bootstrap_resamples": resamples,
            "confidence": confidence,
            "seed": seed,
            "oracle_step": oracle_step,
        },
        "cost": clean_cost,
    }


def _latency_section(rows: list[dict]) -> dict:
    missing = [row["record_id"] for row in rows if "latency_s" not in row]
    if missing:
        return {
            "status": f"unavailable: {len(missing)} prediction(s) have no latency_s",
            "missing_first": missing[0],
        }
    try:
        return {"status": "ok", "summary": summarize_latencies(
            [row["latency_s"] for row in rows]
        )}
    except LatencyError as e:
        return {"status": f"unavailable: {e}"}


def _cost_section(latency: dict, cost_cfg: dict) -> dict:
    if latency.get("status") != "ok":
        return {"status": "unavailable: latency is unavailable"}
    total_s = latency["summary"]["total_s"]
    try:
        result = inference_gpu_cost(
            total_s,
            cost_cfg["gpu_hourly_usd"],
            power_kw=cost_cfg["gpu_power_kw"],
            electricity_usd_per_kwh=cost_cfg["electricity_usd_per_kwh"],
            currency=cost_cfg["currency"],
        )
    except CostError as e:
        return {"status": f"unavailable: {e}"}
    result["scope"] = "inference only; training cost is not included"
    result["assumptions_complete"] = all(
        cost_cfg[key] is not None
        for key in ("gpu_hourly_usd", "gpu_power_kw", "electricity_usd_per_kwh")
    )
    return result


def build_report(
    records_path: str | Path,
    *,
    predictions_path: str | Path | None = None,
    rewards_path: str | Path = "configs/rewards.yaml",
    config_path: str | Path = "configs/eval.yaml",
    baselines: list[str] | None = None,
    limit: int | None = None,
) -> dict:
    cfg = load_eval_config(config_path)
    if baselines is not None:
        unknown = [name for name in baselines if name not in BASELINES]
        if unknown or not baselines:
            raise ReportError(f"invalid baseline selection: {baselines!r}")
        if len(set(baselines)) != len(baselines):
            raise ReportError(f"baseline selection contains duplicates: {baselines!r}")
        cfg["baselines"] = list(baselines)

    try:
        weights = load_reward_weights(rewards_path)
    except (ConfigError, ValueError) as e:
        raise ReportError(f"cannot load reward weights: {e}") from e
    try:
        records = RecordStore.from_pickle(records_path).records()
    except (OSError, ValueError, pickle.UnpicklingError, EOFError, AttributeError) as e:
        raise ReportError(f"cannot read records: {e}") from e
    if not records:
        raise ReportError(f"record store is empty: {records_path}")
    if limit is not None:
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise ReportError(f"limit must be a positive integer, got {limit!r}")
        records = records[:limit]
    record_ids = [record.record_id for record in records]

    metric_cfg = cfg["metrics"]
    metric_kwargs = {
        "resamples": metric_cfg["bootstrap_resamples"],
        "confidence": metric_cfg["confidence"],
        "seed": metric_cfg["seed"],
    }

    baseline_rows: dict[str, list] = {}
    baseline_reports: dict[str, dict] = {}
    for name in cfg["baselines"]:
        try:
            preds = make_predictions(
                records, name, weights,
                seed=metric_cfg["seed"], step=metric_cfg["oracle_step"],
            )
        except BaselineError as e:
            raise ReportError(f"baseline {name!r} failed: {e}") from e
        try:
            rows = evaluate_records(
                records, [row["completion"] for row in preds], weights
            )
            baseline_reports[name] = aggregate(rows, **metric_kwargs)
        except ValueError as e:
            raise ReportError(f"baseline {name!r} could not be evaluated: {e}") from e
        baseline_rows[name] = rows

    candidate: dict | None = None
    comparisons: dict[str, dict] = {}
    latency: dict
    candidate_rows: list | None = None
    if predictions_path is not None:
        try:
            preds = load_predictions(predictions_path)
            preds = align(record_ids, preds, source=str(predictions_path))
        except PredictionError as e:
            raise ReportError(str(e)) from e
        try:
            candidate_rows = evaluate_records(
                records, [row["completion"] for row in preds], weights
            )
            candidate = aggregate(candidate_rows, **metric_kwargs)
            comparisons = {
                name: paired_comparison(candidate_rows, baseline_rows[name], **metric_kwargs)
                for name in cfg["baselines"]
            }
        except ValueError as e:
            raise ReportError(
                f"candidate predictions could not be evaluated: {e}"
            ) from e
        latency = _latency_section(preds)
        status = "evaluated"
    else:
        latency = {"status": "unavailable: no policy predictions supplied"}
        status = "baselines_only"

    cost = _cost_section(latency, cfg["cost"])
    report = {
        "format_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": status,
        "rq1_status": "incomplete: no RQ1 conclusion is possible without real human ratings",
        "weights_provisional": True,
        "inputs": {
            "records": str(records_path),
            "predictions": None if predictions_path is None else str(predictions_path),
            "rewards": str(rewards_path),
            "config": str(config_path),
            "limit": limit,
        },
        "counts": {
            "records": len(records),
            "baselines": len(cfg["baselines"]),
        },
        "weights": weights,
        "candidate": candidate,
        "baselines": baseline_reports,
        "comparisons": comparisons,
        "latency": latency,
        "cost": cost,
        "notes": [
            "This report measures supplied decisions; it is not a training result.",
            "target_clip and reward_oracle read hidden metadata/features and are upper-bound references, not deployable policies.",
            "Reward weights are provisional until validated against real human ratings.",
            "RQ1 is incomplete until real ratings have been collected and analysed.",
            "Cost, when configured, covers measured inference latency only, not training or data preparation.",
        ],
    }
    return report


def _fmt(value: object) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:.4f}"
    return str(value)


def format_markdown(report: dict) -> str:
    lines = [
        "# Automatic evaluation",
        "",
        f"- Status: **{report['status']}**",
        f"- Generated: {report['generated_at']}",
        f"- Records: {report['counts']['records']}",
        f"- RQ1: {report['rq1_status']}",
        "",
        "## Reward metrics",
        "",
    ]
    names = (["candidate"] if report["candidate"] is not None else []) + list(
        report["baselines"]
    )
    lines.append("| metric | " + " | ".join(names) + " |")
    lines.append("|---|" + "|".join("---" for _ in names) + "|")
    sections = {}
    if report["candidate"] is not None:
        sections["candidate"] = report["candidate"]
    sections.update(report["baselines"])

    def cell(name: str, key: str) -> str:
        item = sections.get(name, {})
        return _fmt(item.get(key))

    for key in (
        "n", "mean_reward", "mean_parsed_reward", "parse_rate",
        "fits_window_rate", "clip_accuracy",
    ):
        lines.append(f"| {key} | " + " | ".join(cell(name, key) for name in names) + " |")

    lines.extend(["", "| arm | mean reward | 95% CI |", "|---|---|---|"])
    for name in names:
        ci = sections.get(name, {}).get("mean_reward_ci", {})
        lines.append(
            f"| {name} | {_fmt(ci.get('mean'))} | {_fmt(ci.get('ci_low'))} to "
            f"{_fmt(ci.get('ci_high'))} |"
        )
    lines.extend(["", "## Paired comparisons (candidate minus baseline)", ""])
    if report["comparisons"]:
        lines.append("| baseline | mean difference | 95% CI | wins | losses | ties |")
        lines.append("|---|---|---|---|---|---|")
        for name, item in report["comparisons"].items():
            ci = item.get("difference_ci", {})
            lines.append(
                f"| {name} | {_fmt(item.get('mean_difference'))} | "
                f"{_fmt(ci.get('ci_low'))} to {_fmt(ci.get('ci_high'))} | "
                f"{item.get('wins')} | {item.get('losses')} | {item.get('ties')} |"
            )
    else:
        lines.append("No candidate predictions were supplied, so no paired comparisons exist.")

    lines.extend(["", "## Latency", ""])
    latency = report["latency"]
    if latency.get("status") == "ok":
        summary = latency["summary"]
        lines.append(
            f"- n={summary['n']}, mean={summary['mean_s']:.3f}s, "
            f"p50={summary['median_s']:.3f}s, p95={summary['p95_s']:.3f}s, "
            f"total={summary['total_s']:.3f}s"
        )
    else:
        lines.append(f"- {latency.get('status')}")

    lines.extend(["", "## Cost", ""])
    cost = report["cost"]
    if cost.get("status") == "ok":
        lines.append(
            f"- {cost['currency']} {cost['total']:.6f} total "
            f"({cost.get('scope', 'unspecified scope')})"
        )
        if not cost.get("assumptions_complete", False):
            lines.append("- Some optional cost assumptions were left at zero/null.")
    else:
        lines.append(f"- {cost.get('status')}")

    lines.extend(["", "## Notes", ""])
    lines.extend(f"- {note}" for note in report["notes"])
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--records", default="data/processed/val.pkl")
    ap.add_argument("--predictions", default=None,
                    help="JSONL with one policy completion per record")
    ap.add_argument("--rewards", default="configs/rewards.yaml")
    ap.add_argument("--config", default="configs/eval.yaml")
    ap.add_argument("--out", default="runs/eval")
    ap.add_argument("--baselines", nargs="+", default=None, choices=list(BASELINES))
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args(argv)

    try:
        report = build_report(
            args.records,
            predictions_path=args.predictions,
            rewards_path=args.rewards,
            config_path=args.config,
            baselines=args.baselines,
            limit=args.limit,
        )
        out = Path(args.out)
        atomic_text(
            out / "report.json",
            json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        )
        atomic_text(out / "report.md", format_markdown(report))
    except (ReportError, OSError) as e:
        raise SystemExit(f"error: {e}") from e

    print(f"status: {report['status']}")
    print(f"records: {report['counts']['records']}")
    if report["candidate"] is not None:
        print(f"candidate mean reward: {report['candidate']['mean_reward']:.4f}")
    print(f"wrote {out / 'report.json'} and {out / 'report.md'}")


if __name__ == "__main__":
    main()
