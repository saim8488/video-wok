"""Best-of-N-by-reward SFT targets.

The baseline samples N completions from the base model for each training record,
scores them with the hidden media rewards, and keeps the highest-scoring
completion. The selected rows become the SFT dataset. Sampling needs the
optional stack; scoring/selection and target writing are CPU-only and tested
with synthetic samplers.

Usage:
    python -m train.baseline --config configs/train.yaml --dry-run
    python -m train.baseline --config configs/train.yaml
"""
from __future__ import annotations

import argparse
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

from prompts.build_prompt import build_messages
from rewards.combine import INVALID_PENALTY, score_components, validate_weights
from rewards.schema import DecisionRecord
from train.config import ConfigError, load_config, load_reward_weights
from train.data import TrainDataError, load_split
from train.files import atomic_text


class BaselineError(RuntimeError):
    """Best-of-N targets cannot be built from the supplied records/completions."""


@dataclass(frozen=True)
class Selection:
    record_id: str
    completion: str
    score: float
    sample_index: int
    valid: bool


@dataclass
class BaselineResult:
    rows: list[dict] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)
    n_records: int = 0

    @property
    def n_selected(self) -> int:
        return len(self.rows)

    @property
    def mean_reward(self) -> float | None:
        if not self.rows:
            return None
        return sum(float(row["reward"]) for row in self.rows) / len(self.rows)


def select_best(
    record: DecisionRecord,
    completions: list[str] | tuple[str, ...],
    weights: dict[str, float],
    *,
    require_valid: bool = True,
) -> Selection | None:
    """Highest-reward completion; ties keep the earliest sample.

    ``require_valid=True`` ignores completions that do not parse or violate the
    candidate range. Returns ``None`` when no acceptable completion exists.
    """
    w = validate_weights(weights)
    if not isinstance(completions, (list, tuple)) or not completions:
        raise BaselineError("completions must be a non-empty list of strings")
    best: Selection | None = None
    for index, text in enumerate(completions):
        if not isinstance(text, str) or not text.strip():
            raise BaselineError(f"completion {index} must be a non-empty string")
        scores = score_components(text.strip(), record)
        if scores is None:
            if require_valid:
                continue
            candidate = Selection(record.record_id, text, INVALID_PENALTY, index, False)
        else:
            total = sum(float(w[name]) * float(scores[name]) for name in w)
            if not math.isfinite(total):
                raise BaselineError(f"completion {index} produced a non-finite reward")
            candidate = Selection(record.record_id, text, total, index, True)
        if best is None or candidate.score > best.score:
            best = candidate
    return best


def build_sft_rows(
    records: list[DecisionRecord],
    sampler,
    *,
    n: int,
    weights: dict[str, float],
    require_valid: bool = True,
) -> BaselineResult:
    """Run the sampler once per record and keep the best completion."""
    if isinstance(n, bool) or not isinstance(n, int) or n < 2:
        raise BaselineError(f"n (best-of) must be an integer >= 2, got {n!r}")
    if not callable(sampler):
        raise BaselineError("sampler must be callable: record -> list of completions")
    w = validate_weights(weights)
    if not records:
        raise BaselineError("no records to build SFT targets from")

    result = BaselineResult(n_records=len(records))
    for position, record in enumerate(records, start=1):
        try:
            completions = sampler(record)
        except Exception as e:  # noqa: BLE001 - report which record failed, then stop
            raise BaselineError(
                f"sampler failed for record {record.record_id!r}: {type(e).__name__}: {e}"
            ) from e
        if not isinstance(completions, (list, tuple)) or len(completions) != n:
            got = len(completions) if isinstance(completions, (list, tuple)) else type(completions)
            raise BaselineError(
                f"sampler returned {got} completions for record {record.record_id!r}; expected {n}"
            )
        try:
            selection = select_best(record, completions, w, require_valid=require_valid)
        except (TypeError, ValueError, KeyError) as e:
            raise BaselineError(
                f"cannot score record {record.record_id!r}: {type(e).__name__}: {e}"
            ) from e
        if selection is None:
            result.skipped.append({
                "record_id": record.record_id,
                "reason": "no valid completion",
            })
            continue
        prompt = build_messages(record.visible_view())
        result.rows.append({
            "record_id": record.record_id,
            "messages": [*prompt, {"role": "assistant", "content": selection.completion}],
            "reward": round(selection.score, 6),
            "sample_index": selection.sample_index,
        })
        if position % 25 == 0:
            print(f"sampled {position}/{len(records)} records", flush=True)
    return result


def write_baseline(
    result: BaselineResult,
    out_dir: str | Path,
    *,
    best_of_n: int,
    seed: int,
    config_path: str,
    weights: dict[str, float],
) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rows_path = out / "sft_rows.jsonl"
    atomic_text(
        rows_path,
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in result.rows),
    )
    manifest = {
        "format_version": 1,
        "targets": "best_of_n_by_reward",
        "config": str(config_path),
        "best_of_n": best_of_n,
        "seed": seed,
        "weights": dict(sorted(weights.items())),
        "weights_provisional": True,
        "n_records": result.n_records,
        "n_selected": result.n_selected,
        "n_skipped": len(result.skipped),
        "mean_selected_reward": (
            None if result.mean_reward is None else round(result.mean_reward, 6)
        ),
        "skipped": result.skipped[:100],
        "rows_file": rows_path.name,
    }
    atomic_text(
        out / "sft_manifest.json",
        json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
    )
    return manifest


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", default="configs/train.yaml")
    ap.add_argument("--split", default=None, help="default: data.train_split from the config")
    ap.add_argument("--out", default=None, help="default: sft.output_dir from the config")
    ap.add_argument("--limit", type=int, default=None,
                    help="only sample this many records (smoke runs)")
    ap.add_argument("--dry-run", action="store_true", help="validate inputs and print the plan")
    args = ap.parse_args(argv)

    try:
        cfg = load_config(args.config)
        split_name = args.split or cfg.data.train_split
        split = load_split(
            cfg.data.processed_dir, split_name, max_records=cfg.data.max_records
        )
        records = split.records()
        if args.limit is not None:
            if args.limit < 1:
                raise BaselineError(f"--limit must be positive, got {args.limit!r}")
            records = records[: args.limit]
        weights = load_reward_weights(cfg.rewards.config)
        out_dir = Path(args.out or cfg.sft.output_dir)
        plan = {
            "targets": "best_of_n_by_reward",
            "model": cfg.model.id,
            "split": split_name,
            "records": len(records),
            "best_of_n": cfg.sft.best_of_n,
            "max_new_tokens": cfg.grpo.max_completion_length,
            "temperature": cfg.grpo.temperature,
            "output_dir": str(out_dir),
            "weights": dict(sorted(weights.items())),
            "weights_provisional": True,
            "note": "No model is loaded for --dry-run.",
        }
        if args.dry_run:
            print(json.dumps(plan, indent=2, ensure_ascii=False))
            return

        from train.model import ModelSampler

        sampler = ModelSampler(
            cfg.model,
            n=cfg.sft.best_of_n,
            max_new_tokens=cfg.grpo.max_completion_length,
            temperature=cfg.grpo.temperature,
            seed=cfg.sft.seed,
        )
        result = build_sft_rows(records, sampler, n=cfg.sft.best_of_n, weights=weights)
        manifest = write_baseline(
            result,
            out_dir,
            best_of_n=cfg.sft.best_of_n,
            seed=cfg.sft.seed,
            config_path=args.config,
            weights=weights,
        )
    except (ConfigError, TrainDataError, BaselineError, OSError) as e:
        raise SystemExit(f"error: {e}") from e

    print(
        f"wrote {manifest['n_selected']} SFT rows from {manifest['n_records']} records "
        f"({manifest['n_skipped']} skipped) to {out_dir}"
    )
    if manifest["mean_selected_reward"] is not None:
        print(f"mean selected reward: {manifest['mean_selected_reward']:.4f}")


if __name__ == "__main__":
    main()
