"""GRPO training entry point.

The training stack (torch, transformers, TRL, peft, bitsandbytes) is optional and
imported lazily. ``--dry-run`` validates the config, dataset, prompts, rewards
and dataset columns without loading a model, so it works on a CPU-only checkout.

No GRPO run has been performed in this repository yet. The values in
``configs/train.yaml`` are starting points, not tuned hyperparameters.

Usage:
    python -m train.grpo --config configs/train.yaml --dry-run
    python -m train.grpo --config configs/train.yaml
"""
from __future__ import annotations

import argparse
import inspect
import json
from dataclasses import replace
from pathlib import Path

from train.config import AGGREGATIONS, ConfigError, TrainConfig, load_config
from train.data import SplitData, TrainDataError, load_split, to_hf_dataset
from train.files import atomic_text
from train.model import ModelSetupError
from train.reward_setup import build_reward_funcs, describe


class GRPOSetupError(RuntimeError):
    """The installed TRL/transformers version cannot build this trainer."""


def _params(callable_obj) -> dict:
    return inspect.signature(callable_obj).parameters


def _supports(params: dict, name: str) -> bool:
    return name in params or any(
        p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()
    )


def _require_supported(params: dict, required: list[str], where: str) -> None:
    missing = [name for name in required if not _supports(params, name)]
    if missing:
        raise GRPOSetupError(
            f"{where} does not support {missing}; pin a compatible TRL/transformers "
            "version or adapt train/grpo.py to the installed API"
        )


def plan(cfg: TrainConfig, split: SplitData, *, max_steps: int | None = None) -> dict:
    return {
        "trainer": "grpo",
        "model": cfg.model.id,
        "load_in_4bit": cfg.model.load_in_4bit,
        "lora": {
            "r": cfg.lora.r,
            "alpha": cfg.lora.alpha,
            "dropout": cfg.lora.dropout,
            "target_modules": list(cfg.lora.target_modules),
        },
        "split": split.split,
        "records": len(split),
        "rewards": describe(cfg.rewards),
        "num_generations": cfg.grpo.num_generations,
        "temperature": cfg.grpo.temperature,
        "seed": cfg.grpo.seed,
        "multi_objective_aggregation": cfg.grpo.multi_objective_aggregation,
        "init_adapter": cfg.grpo.init_adapter,
        "max_steps": cfg.grpo.max_steps if max_steps is None else max_steps,
        "output_dir": cfg.grpo.output_dir,
        "note": "dry-run validates inputs only; no model is loaded and nothing is trained",
    }


def build_trainer(cfg: TrainConfig, split: SplitData, *, max_steps: int | None = None):
    try:
        import trl
    except ImportError as e:  # pragma: no cover - depends on the optional stack
        raise GRPOSetupError(
            "the optional 'trl' package is not installed; install requirements-train.txt"
        ) from e
    from train.model import load_model_for_training

    dataset = to_hf_dataset(split)
    model, tokenizer = load_model_for_training(
        cfg.model,
        cfg.lora,
        gradient_checkpointing=cfg.grpo.gradient_checkpointing,
        init_adapter=cfg.grpo.init_adapter,
    )
    reward_funcs, reward_weights = build_reward_funcs(split.store, cfg.rewards)

    config_params = _params(trl.GRPOConfig.__init__)
    required = [
        "output_dir", "seed", "learning_rate", "per_device_train_batch_size",
        "gradient_accumulation_steps", "num_generations", "max_completion_length",
        "temperature", "max_steps", "logging_steps", "save_steps",
        "gradient_checkpointing", "bf16", "report_to", "remove_unused_columns",
    ]
    _require_supported(config_params, required, "trl.GRPOConfig")
    config_kwargs = {
        "output_dir": str(cfg.grpo.output_dir),
        "seed": cfg.grpo.seed,
        "learning_rate": cfg.grpo.learning_rate,
        "per_device_train_batch_size": cfg.grpo.per_device_train_batch_size,
        "gradient_accumulation_steps": cfg.grpo.gradient_accumulation_steps,
        "num_generations": cfg.grpo.num_generations,
        "max_completion_length": cfg.grpo.max_completion_length,
        "temperature": cfg.grpo.temperature,
        "max_steps": cfg.grpo.max_steps if max_steps is None else max_steps,
        "logging_steps": cfg.grpo.logging_steps,
        "save_steps": cfg.grpo.save_steps,
        "gradient_checkpointing": cfg.grpo.gradient_checkpointing,
        "bf16": cfg.grpo.bf16,
        "report_to": list(cfg.grpo.report_to),
        # reward functions receive the `record_id` column
        "remove_unused_columns": False,
    }
    if _supports(config_params, "max_prompt_length"):
        config_kwargs["max_prompt_length"] = cfg.grpo.max_prompt_length
    # TRL renders the conversational prompts itself. Qwen3 defaults to thinking
    # mode, which would spend the short completion budget on <think> text and
    # train on a different prompt format than train.predict/train.baseline use.
    if not _supports(config_params, "chat_template_kwargs"):
        raise GRPOSetupError(
            "trl.GRPOConfig has no chat_template_kwargs, so Qwen3 thinking mode "
            "cannot be disabled; install a TRL version that supports it"
        )
    config_kwargs["chat_template_kwargs"] = {"enable_thinking": False}
    # TRL takes per-component weights on the config, ordered like reward_funcs.
    if not _supports(config_params, "reward_weights"):
        raise GRPOSetupError(
            "trl.GRPOConfig has no reward_weights argument; "
            "pin a TRL version that supports per-component reward weights"
        )
    config_kwargs["reward_weights"] = list(reward_weights)
    if cfg.grpo.multi_objective_aggregation != "sum_then_normalize":
        if not _supports(config_params, "multi_objective_aggregation"):
            raise GRPOSetupError(
                "trl.GRPOConfig has no multi_objective_aggregation argument; "
                "pin a TRL version that supports MO-GRPO (normalize_then_sum)"
            )
        config_kwargs["multi_objective_aggregation"] = cfg.grpo.multi_objective_aggregation
    args = trl.GRPOConfig(**config_kwargs)

    trainer_params = _params(trl.GRPOTrainer.__init__)
    _require_supported(trainer_params, ["model", "reward_funcs", "args", "train_dataset"],
                       "trl.GRPOTrainer")
    trainer_kwargs = {
        "model": model,
        "reward_funcs": reward_funcs,
        "args": args,
        "train_dataset": dataset,
    }
    if _supports(trainer_params, "processing_class"):
        trainer_kwargs["processing_class"] = tokenizer
    elif _supports(trainer_params, "tokenizer"):
        trainer_kwargs["tokenizer"] = tokenizer
    else:
        raise GRPOSetupError(
            "trl.GRPOTrainer accepts neither 'processing_class' nor 'tokenizer'; "
            "adapt train/grpo.py to the installed API"
        )
    return trl.GRPOTrainer(**trainer_kwargs), tokenizer


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", default="configs/train.yaml")
    ap.add_argument("--dry-run", action="store_true", help="validate inputs and print the plan")
    ap.add_argument("--max-steps", type=int, default=None, help="override grpo.max_steps")
    ap.add_argument("--output-dir", default=None, help="override grpo.output_dir")
    ap.add_argument("--seed", type=int, default=None, help="override grpo.seed")
    ap.add_argument("--aggregation", default=None, choices=sorted(AGGREGATIONS),
                    help="override grpo.multi_objective_aggregation (normalize_then_sum = MO-GRPO)")
    ap.add_argument("--init-adapter", default=None,
                    help="continue from this LoRA adapter directory (e.g. a DPO run)")
    args = ap.parse_args(argv)

    try:
        cfg = load_config(args.config)
        if args.max_steps is not None:
            if args.max_steps < 1:
                raise GRPOSetupError(f"--max-steps must be positive, got {args.max_steps!r}")
            cfg = replace(cfg, grpo=replace(cfg.grpo, max_steps=args.max_steps))
        overrides = {
            "output_dir": args.output_dir,
            "seed": args.seed,
            "multi_objective_aggregation": args.aggregation,
            "init_adapter": args.init_adapter,
        }
        overrides = {k: v for k, v in overrides.items() if v is not None}
        if overrides:
            cfg = replace(cfg, grpo=replace(cfg.grpo, **overrides))
        if cfg.grpo.init_adapter is not None and not Path(cfg.grpo.init_adapter).is_dir():
            raise GRPOSetupError(f"init adapter directory not found: {cfg.grpo.init_adapter}")
        split = load_split(
            cfg.data.processed_dir, cfg.data.train_split, max_records=cfg.data.max_records
        )
        resolved = plan(cfg, split)
        if args.dry_run:
            print(json.dumps(resolved, indent=2, ensure_ascii=False))
            return

        atomic_text(
            Path(cfg.grpo.output_dir) / "train_plan.json",
            json.dumps(resolved, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        )
        trainer, tokenizer = build_trainer(cfg, split)
        trainer.train()
        trainer.save_model(cfg.grpo.output_dir)
        tokenizer.save_pretrained(cfg.grpo.output_dir)
    except (ConfigError, TrainDataError, GRPOSetupError, ModelSetupError, OSError) as e:
        raise SystemExit(f"error: {e}") from e

    print(f"saved GRPO adapter and tokenizer to {cfg.grpo.output_dir}")


if __name__ == "__main__":
    main()
