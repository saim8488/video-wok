"""Export one policy prediction per record for the evaluation harness.

Loads the base model plus a trained LoRA adapter (or the base model alone),
generates one completion per record, measures wall-clock latency and writes an
``eval.report``-compatible prediction JSONL plus a sidecar manifest.

No adapter exists in this repository and no export has been run on real data.
Importing this module and the ``--dry-run`` path work on a CPU-only checkout; a
real export needs the optional training stack, model weights and a finished
``data/processed`` build.

Usage:
    python -m train.predict --config configs/train.yaml \
        --adapter runs/grpo --split val \
        --out runs/eval/grpo_predictions.jsonl
    python -m train.predict --config configs/train.yaml \
        --adapter runs/grpo --split val --dry-run
"""
from __future__ import annotations

import argparse
import json
import time
import zlib
from pathlib import Path

from eval.latency import summarize_latencies
from eval.predictions import PredictionError, dump_predictions
from prompts.build_prompt import build_messages
from rewards.schema import DecisionRecord
from train.config import ConfigError, TrainConfig, load_config
from train.data import TrainDataError, load_split
from train.files import atomic_text
from train.model import (
    ModelSetupError,
    generate_completions,
    load_base_model,
    load_model_with_adapter,
    load_tokenizer,
)


class PredictError(RuntimeError):
    """The prediction export cannot be built from the supplied inputs."""


def _positive(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise PredictError(f"{name} must be a positive integer, got {value!r}")
    return value


def _check_label(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise PredictError(f"{name} must be a non-empty string")
    return value.strip()


def predict_records(
    records: list[DecisionRecord],
    generate,
    *,
    source: str,
    model: str,
    limit: int | None = None,
) -> list[dict]:
    """Generate one row per record and measure each call's wall-clock latency.

    ``generate`` is injected so the export can be tested without torch. An empty
    completion is an error: evaluation would otherwise reject the row later.
    """
    if not callable(generate):
        raise PredictError("generate must be callable: record -> completion")
    if not records:
        raise PredictError("no records to predict")
    ids = [record.record_id for record in records]
    if len(set(ids)) != len(ids):
        raise PredictError("record ids contain duplicates")
    source = _check_label(source, "source")
    model = _check_label(model, "model")
    if limit is not None:
        _positive(limit, "limit")
        if limit > len(records):
            raise PredictError(
                f"limit {limit} exceeds the {len(records)} available record(s); "
                "pass the same limit used to select the split"
            )
        records = records[:limit]

    rows: list[dict] = []
    for record in records:
        started = time.perf_counter()
        try:
            completion = generate(record)
        except PredictError:
            raise
        except Exception as e:
            raise PredictError(
                f"generation failed for record {record.record_id!r}: "
                f"{type(e).__name__}: {e}"
            ) from e
        latency = time.perf_counter() - started
        if not isinstance(completion, str) or not completion.strip():
            raise PredictError(
                f"empty or non-string completion for record {record.record_id!r}"
            )
        rows.append(
            {
                "record_id": record.record_id,
                "completion": completion,
                "latency_s": latency,
                "source": source,
                "model": model,
            }
        )
    return rows


def write_predictions(
    path: str | Path,
    rows: list[dict],
    manifest: dict,
) -> dict:
    """Write the prediction JSONL and a manifest next to it."""
    out = Path(path)
    dump_predictions(out, rows)
    report = {
        **manifest,
        "format_version": 1,
        "exporter": "policy_predictions",
        "predictions": out.name,
        "records": len(rows),
        "latencies": summarize_latencies([row["latency_s"] for row in rows]),
        "note": "These are policy samples, not a training result.",
    }
    atomic_text(
        out.with_name(out.stem + ".manifest.json"),
        json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
    )
    return report


def load_policy(cfg: TrainConfig, adapter: str | Path | None):
    if adapter is None:
        return (
            load_base_model(cfg.model, gradient_checkpointing=False),
            load_tokenizer(cfg.model),
        )
    return load_model_with_adapter(cfg.model, adapter)


def make_generator(
    model,
    tokenizer,
    *,
    max_new_tokens: int,
    temperature: float | None,
    top_p: float,
    seed: int,
):
    def generate(record: DecisionRecord) -> str:
        offset = zlib.crc32(record.record_id.encode("utf-8")) % 1_000_003
        return generate_completions(
            model,
            tokenizer,
            build_messages(record.visible_view()),
            n=1,
            max_new_tokens=max_new_tokens,
            temperature=temperature,
            top_p=top_p,
            seed=seed + offset,
        )[0]

    return generate


def _select_records(
    cfg: TrainConfig,
    split_name: str,
    *,
    limit: int | None,
    adapter: str | Path | None,
) -> list[DecisionRecord]:
    if limit is not None:
        _positive(limit, "limit")
    split = load_split(
        cfg.data.processed_dir, split_name, max_records=cfg.data.max_records
    )
    records = split.records()
    if adapter is not None and not Path(adapter).is_dir():
        raise PredictError(f"adapter directory not found: {adapter}")
    if limit is not None and limit > len(records):
        raise PredictError(
            f"limit {limit} exceeds the {len(records)} record(s) loaded from "
            f"split {split_name!r}"
        )
    if not records:
        raise PredictError(f"split {split_name!r} has no records")
    return records


def plan(
    cfg: TrainConfig,
    split_name: str,
    records: list[DecisionRecord],
    *,
    adapter: str | Path | None,
    out: str | Path,
    limit: int | None,
    max_new_tokens: int,
    temperature: float | None,
    top_p: float,
    seed: int,
    source: str,
) -> dict:
    return {
        "exporter": "policy_predictions",
        "model": cfg.model.id,
        "adapter": None if adapter is None else str(adapter),
        "split": split_name,
        "records": len(records),
        "max_records": cfg.data.max_records,
        "limit": limit,
        "out": str(out),
        "decoding": "greedy" if temperature is None else "sample",
        "temperature": temperature,
        "top_p": None if temperature is None else top_p,
        "seed": seed,
        "max_new_tokens": max_new_tokens,
        "source": source,
        "note": "dry-run validates the config, split and adapter path; no model is loaded",
    }


def export(
    cfg: TrainConfig,
    split_name: str,
    records: list[DecisionRecord],
    *,
    config_path: str | Path,
    adapter: str | Path | None,
    out: str | Path,
    limit: int | None,
    max_new_tokens: int,
    temperature: float | None,
    top_p: float,
    seed: int,
    source: str,
    loader=load_policy,
) -> dict:
    model, tokenizer = loader(cfg, adapter)
    generate = make_generator(
        model,
        tokenizer,
        max_new_tokens=max_new_tokens,
        temperature=temperature,
        top_p=top_p,
        seed=seed,
    )
    model_label = (
        cfg.model.id
        if adapter is None
        else f"{cfg.model.id} + LoRA {Path(adapter).name}"
    )
    rows = predict_records(
        records, generate, source=source, model=model_label, limit=limit
    )
    return write_predictions(
        out,
        rows,
        {
            "config": str(config_path),
            "model": cfg.model.id,
            "adapter": None if adapter is None else str(adapter),
            "split": split_name,
            "limit": limit,
            "max_records": cfg.data.max_records,
            "decoding": "greedy" if temperature is None else "sample",
            "temperature": temperature,
            "top_p": None if temperature is None else top_p,
            "seed": seed,
            "max_new_tokens": max_new_tokens,
            "source": source,
        },
    )


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", default="configs/train.yaml")
    ap.add_argument("--adapter", default=None,
                    help="saved LoRA adapter directory; omit to evaluate the base model")
    ap.add_argument("--split", default=None,
                    help="default: data.eval_split from the config, else val")
    ap.add_argument("--out", default=None,
                    help="default: runs/eval/<split>_predictions.jsonl")
    ap.add_argument("--limit", type=int, default=None,
                    help="only predict the first N records of the split")
    ap.add_argument("--max-new-tokens", type=int, default=None,
                    help="default: grpo.max_completion_length from the config")
    ap.add_argument("--temperature", type=float, default=None,
                    help="sampling temperature; omit for greedy decoding")
    ap.add_argument("--top-p", type=float, default=0.95)
    ap.add_argument("--seed", type=int, default=None,
                    help="default: grpo.seed from the config")
    ap.add_argument("--source", default=None,
                    help="prediction source label; default: policy or base")
    ap.add_argument("--dry-run", action="store_true",
                    help="validate inputs and print the plan without loading a model")
    args = ap.parse_args(argv)

    try:
        cfg = load_config(args.config)
        split_name = args.split or cfg.data.eval_split or "val"
        max_new_tokens = (
            cfg.grpo.max_completion_length
            if args.max_new_tokens is None
            else _positive(args.max_new_tokens, "max_new_tokens")
        )
        if args.seed is not None and (
            isinstance(args.seed, bool) or args.seed < 0
        ):
            raise PredictError(f"seed must be a non-negative integer, got {args.seed!r}")
        seed = cfg.grpo.seed if args.seed is None else args.seed
        if args.temperature is not None and not (args.temperature > 0):
            raise PredictError(
                f"temperature must be positive when supplied, got {args.temperature!r}"
            )
        if not (0 < args.top_p <= 1):
            raise PredictError(f"top_p must be in (0, 1], got {args.top_p!r}")
        source = _check_label(
            args.source or ("policy" if args.adapter else "base"), "source"
        )
        out = Path(
            args.out
            or (Path("runs") / "eval" / f"{split_name}_predictions.jsonl")
        )
        records = _select_records(
            cfg, split_name, limit=args.limit, adapter=args.adapter
        )
        resolved = plan(
            cfg,
            split_name,
            records,
            adapter=args.adapter,
            out=out,
            limit=args.limit,
            max_new_tokens=max_new_tokens,
            temperature=args.temperature,
            top_p=args.top_p,
            seed=seed,
            source=source,
        )
        if args.dry_run:
            print(json.dumps(resolved, indent=2, ensure_ascii=False))
            return
        manifest = export(
            cfg,
            split_name,
            records,
            config_path=args.config,
            adapter=args.adapter,
            out=out,
            limit=args.limit,
            max_new_tokens=max_new_tokens,
            temperature=args.temperature,
            top_p=args.top_p,
            seed=seed,
            source=source,
        )
    except (
        ConfigError,
        TrainDataError,
        PredictError,
        PredictionError,
        ModelSetupError,
        OSError,
        ValueError,
    ) as e:
        raise SystemExit(f"error: {e}") from e

    latency = manifest["latencies"]
    print(
        f"wrote {manifest['records']} predictions for split {split_name!r} to {out} "
        f"(median latency {latency['median_s']:.3f}s)"
    )


if __name__ == "__main__":
    main()
