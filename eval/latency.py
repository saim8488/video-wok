"""Latency measurement and aggregation.

A policy run may record ``latency_s`` per prediction; this module summarises it.
It can also time any callable locally. Measuring the actual trained adapter still
requires the optional training stack and a GPU.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np

from eval.io import atomic_text
from eval.predictions import PredictionError, load_predictions


class LatencyError(ValueError):
    """Latency values are missing or malformed."""


def summarize_latencies(values: list[float] | tuple[float, ...] | np.ndarray) -> dict:
    arr = np.asarray(values, dtype=float)
    if arr.ndim != 1:
        raise LatencyError("latency values must be one-dimensional")
    if arr.size == 0:
        raise LatencyError("at least one latency value is required")
    if not np.all(np.isfinite(arr)) or np.any(arr < 0):
        raise LatencyError("latency values must be finite and non-negative")
    return {
        "n": int(arr.size),
        "mean_s": round(float(arr.mean()), 6),
        "median_s": round(float(np.median(arr)), 6),
        "p95_s": round(float(np.percentile(arr, 95)), 6),
        "min_s": round(float(arr.min()), 6),
        "max_s": round(float(arr.max()), 6),
        "total_s": round(float(arr.sum()), 6),
    }


def measure_callable(callable_obj, items: list, *, warmup: int = 0, repeats: int = 1) -> dict:
    if not callable(callable_obj):
        raise LatencyError("callable_obj must be callable")
    if isinstance(warmup, bool) or not isinstance(warmup, int) or warmup < 0:
        raise LatencyError(f"warmup must be a non-negative integer, got {warmup!r}")
    if isinstance(repeats, bool) or not isinstance(repeats, int) or repeats < 1:
        raise LatencyError(f"repeats must be a positive integer, got {repeats!r}")
    if not items:
        raise LatencyError("at least one item is required")

    for item in items[:warmup]:
        callable_obj(item)

    values: list[float] = []
    for item in items:
        for _ in range(repeats):
            start = time.perf_counter()
            callable_obj(item)
            values.append(time.perf_counter() - start)
    return {
        "warmup": warmup,
        "repeats": repeats,
        "summary": summarize_latencies(values),
        "values_s": [round(value, 9) for value in values],
    }


def _from_predictions(path: str | Path) -> dict:
    rows = load_predictions(path)
    missing = [row["record_id"] for row in rows if "latency_s" not in row]
    if missing:
        raise LatencyError(
            f"{len(missing)} prediction(s) have no latency_s, first {missing[0]!r}"
        )
    return summarize_latencies([row["latency_s"] for row in rows])


def _from_model(config_path: str, split_name: str | None, limit: int | None,
                warmup: int, repeats: int) -> dict:
    from train.config import ConfigError, load_config
    from train.data import TrainDataError, load_split
    from train.model import ModelSampler, ModelSetupError

    try:
        cfg = load_config(config_path)
        split = load_split(
            cfg.data.processed_dir,
            split_name or cfg.data.eval_split or cfg.data.train_split,
            max_records=cfg.data.max_records,
        )
        records = split.records()
        if limit is not None:
            if limit < 1:
                raise LatencyError(f"limit must be positive, got {limit!r}")
            records = records[:limit]
        sampler = ModelSampler(
            cfg.model,
            n=1,
            max_new_tokens=cfg.grpo.max_completion_length,
            temperature=cfg.grpo.temperature,
            seed=cfg.grpo.seed,
        )
        result = measure_callable(sampler, records, warmup=warmup, repeats=repeats)
        result["note"] = (
            "Measured the base model, not a trained adapter; pass recorded "
            "latency_s from the evaluated policy for a trained model."
        )
        return result
    except (ConfigError, TrainDataError, ModelSetupError) as e:
        raise LatencyError(str(e)) from e


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--predictions", default=None,
                    help="JSONL with latency_s per row")
    ap.add_argument("--config", default=None,
                    help="measure the base model from a training config")
    ap.add_argument("--split", default=None)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--warmup", type=int, default=0)
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--out", default="runs/eval/latency.json")
    args = ap.parse_args(argv)

    try:
        if args.predictions:
            payload = _from_predictions(args.predictions)
        elif args.config:
            payload = _from_model(args.config, args.split, args.limit,
                                  args.warmup, args.repeats)
        else:
            raise LatencyError("supply either --predictions or --config")
        atomic_text(Path(args.out), json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    except (LatencyError, PredictionError, OSError) as e:
        raise SystemExit(f"error: {e}") from e

    summary = payload.get("summary", payload)
    print(
        f"n={summary['n']} mean={summary['mean_s']:.3f}s "
        f"p95={summary['p95_s']:.3f}s total={summary['total_s']:.3f}s"
    )
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
