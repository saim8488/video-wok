"""Supervised fine-tuning on best-of-N-by-reward targets.

Expects ``sft_rows.jsonl`` from ``python -m train.baseline``. The optional
training stack is imported lazily; ``--dry-run`` validates the rows without
loading a model.

No SFT run has been performed in this repository yet.

Usage:
    python -m train.sft --config configs/train.yaml --dry-run
    python -m train.sft --config configs/train.yaml
"""
from __future__ import annotations

import argparse
import inspect
import json
import math
from dataclasses import replace
from pathlib import Path

from train.config import ConfigError, TrainConfig, load_config
from train.files import atomic_text
from train.model import ModelSetupError


class SFTError(RuntimeError):
    """SFT targets or the optional training stack are invalid."""


def _params(callable_obj) -> dict:
    return inspect.signature(callable_obj).parameters


def _supports(params: dict, name: str) -> bool:
    return name in params or any(
        p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()
    )


def _require_supported(params: dict, required: list[str], where: str) -> None:
    missing = [name for name in required if not _supports(params, name)]
    if missing:
        raise SFTError(
            f"{where} does not support {missing}; pin a compatible TRL/transformers "
            "version or adapt train/sft.py to the installed API"
        )


def _validate_messages(value: object, where: str) -> list[dict]:
    if not isinstance(value, list) or not value:
        raise SFTError(f"{where} must be a non-empty list of messages")
    roles = []
    messages = []
    for i, message in enumerate(value):
        if not isinstance(message, dict):
            raise SFTError(f"{where}[{i}] must be an object")
        extra = sorted(set(message) - {"role", "content"})
        if extra:
            raise SFTError(f"{where}[{i}] has unexpected key(s) {extra}")
        role = message.get("role")
        content = message.get("content")
        if role not in {"system", "user", "assistant"}:
            raise SFTError(f"{where}[{i}].role is invalid: {role!r}")
        if not isinstance(content, str) or not content.strip():
            raise SFTError(f"{where}[{i}].content must be a non-empty string")
        roles.append(role)
        messages.append({"role": role, "content": content})
    if roles != ["system", "user", "assistant"]:
        raise SFTError(
            f"{where} must contain exactly one system, one user and one assistant "
            f"message, got roles {roles}"
        )
    return messages


def load_sft_rows(path: str | Path) -> list[dict]:
    p = Path(path)
    if not p.exists():
        raise SFTError(
            f"SFT targets not found: {p}; run python -m train.baseline first"
        )
    rows = []
    seen: set[str] = set()
    try:
        lines = p.read_text(encoding="utf-8").splitlines()
    except OSError as e:
        raise SFTError(f"cannot read SFT targets {p}: {e}") from e
    for line_no, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as e:
            raise SFTError(f"{p}:{line_no}: invalid JSON ({e.msg})") from e
        if not isinstance(row, dict):
            raise SFTError(f"{p}:{line_no}: row must be a JSON object")
        extra = sorted(set(row) - {"record_id", "messages", "reward", "sample_index"})
        if extra:
            raise SFTError(f"{p}:{line_no}: unexpected key(s) {extra}")
        record_id = row.get("record_id")
        if not isinstance(record_id, str) or not record_id:
            raise SFTError(f"{p}:{line_no}: record_id must be a non-empty string")
        if record_id in seen:
            raise SFTError(f"{p}:{line_no}: duplicate record_id {record_id!r}")
        seen.add(record_id)
        messages = _validate_messages(row.get("messages"), f"{p}:{line_no}: messages")
        reward = row.get("reward")
        if isinstance(reward, bool) or not isinstance(reward, (int, float)):
            raise SFTError(f"{p}:{line_no}: reward must be numeric")
        if not math.isfinite(float(reward)):
            raise SFTError(f"{p}:{line_no}: reward must be finite")
        sample_index = row.get("sample_index")
        if isinstance(sample_index, bool) or not isinstance(sample_index, int) or sample_index < 0:
            raise SFTError(f"{p}:{line_no}: sample_index must be a non-negative integer")
        rows.append({
            "record_id": record_id,
            "messages": messages,
            "reward": float(reward),
            "sample_index": sample_index,
        })
    if not rows:
        raise SFTError(f"SFT targets file is empty: {p}")
    return rows


def plan(cfg: TrainConfig, rows: list[dict], *, max_steps: int | None = None) -> dict:
    return {
        "trainer": "sft_best_of_n",
        "model": cfg.model.id,
        "load_in_4bit": cfg.model.load_in_4bit,
        "rows": len(rows),
        "max_length": cfg.sft.max_length,
        "max_steps": cfg.sft.max_steps if max_steps is None else max_steps,
        "output_dir": cfg.sft.output_dir,
        "note": "dry-run validates targets only; no model is loaded and nothing is trained",
    }


def build_trainer(cfg: TrainConfig, rows: list[dict], *, max_steps: int | None = None):
    try:
        from datasets import Dataset
        import trl
    except ImportError as e:  # pragma: no cover - depends on the optional stack
        raise SFTError(
            "the optional 'datasets'/'trl' packages are not installed; "
            "install requirements-train.txt"
        ) from e
    from train.model import load_model_for_training

    model, tokenizer = load_model_for_training(
        cfg.model,
        cfg.lora,
        gradient_checkpointing=cfg.sft.gradient_checkpointing,
    )
    dataset = Dataset.from_list([{"messages": row["messages"]} for row in rows])

    config_params = _params(trl.SFTConfig.__init__)
    required = [
        "output_dir", "seed", "learning_rate", "per_device_train_batch_size",
        "gradient_accumulation_steps", "max_steps", "logging_steps", "save_steps",
        "gradient_checkpointing", "bf16", "report_to", "remove_unused_columns",
    ]
    _require_supported(config_params, required, "trl.SFTConfig")
    config_kwargs = {
        "output_dir": str(cfg.sft.output_dir),
        "seed": cfg.sft.seed,
        "learning_rate": cfg.sft.learning_rate,
        "per_device_train_batch_size": cfg.sft.per_device_train_batch_size,
        "gradient_accumulation_steps": cfg.sft.gradient_accumulation_steps,
        "max_steps": cfg.sft.max_steps if max_steps is None else max_steps,
        "logging_steps": cfg.sft.logging_steps,
        "save_steps": cfg.sft.save_steps,
        "gradient_checkpointing": cfg.sft.gradient_checkpointing,
        "bf16": cfg.sft.bf16,
        "report_to": list(cfg.sft.report_to),
        "remove_unused_columns": False,
    }
    if _supports(config_params, "max_length"):
        config_kwargs["max_length"] = cfg.sft.max_length
    elif _supports(config_params, "max_seq_length"):
        config_kwargs["max_seq_length"] = cfg.sft.max_length
    else:
        raise SFTError(
            "trl.SFTConfig accepts neither 'max_length' nor 'max_seq_length'; "
            "adapt train/sft.py to the installed API"
        )
    args = trl.SFTConfig(**config_kwargs)

    trainer_params = _params(trl.SFTTrainer.__init__)
    _require_supported(trainer_params, ["model", "args", "train_dataset"], "trl.SFTTrainer")
    trainer_kwargs = {"model": model, "args": args, "train_dataset": dataset}
    if _supports(trainer_params, "processing_class"):
        trainer_kwargs["processing_class"] = tokenizer
    elif _supports(trainer_params, "tokenizer"):
        trainer_kwargs["tokenizer"] = tokenizer
    else:
        raise SFTError(
            "trl.SFTTrainer accepts neither 'processing_class' nor 'tokenizer'; "
            "adapt train/sft.py to the installed API"
        )
    return trl.SFTTrainer(**trainer_kwargs), tokenizer


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", default="configs/train.yaml")
    ap.add_argument("--rows", default=None,
                    help="default: <sft.output_dir>/sft_rows.jsonl")
    ap.add_argument("--dry-run", action="store_true", help="validate targets and print the plan")
    ap.add_argument("--max-steps", type=int, default=None, help="override sft.max_steps")
    args = ap.parse_args(argv)

    try:
        cfg = load_config(args.config)
        if args.max_steps is not None:
            if args.max_steps < 1:
                raise SFTError(f"--max-steps must be positive, got {args.max_steps!r}")
            cfg = replace(cfg, sft=replace(cfg.sft, max_steps=args.max_steps))
        rows_path = Path(args.rows or (Path(cfg.sft.output_dir) / "sft_rows.jsonl"))
        rows = load_sft_rows(rows_path)
        resolved = plan(cfg, rows)
        if args.dry_run:
            print(json.dumps(resolved, indent=2, ensure_ascii=False))
            return

        atomic_text(
            Path(cfg.sft.output_dir) / "sft_plan.json",
            json.dumps(resolved, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        )
        trainer, tokenizer = build_trainer(cfg, rows)
        trainer.train()
        trainer.save_model(cfg.sft.output_dir)
        tokenizer.save_pretrained(cfg.sft.output_dir)
    except (ConfigError, SFTError, ModelSetupError, OSError) as e:
        raise SystemExit(f"error: {e}") from e

    print(f"saved SFT adapter and tokenizer to {cfg.sft.output_dir}")


if __name__ == "__main__":
    main()
