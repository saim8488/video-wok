"""Offline DPO on reward-ranked preference pairs over enumerated actions.

GRPO stalls on this task because the policy's samples for one prompt almost
always pick the same clip, so most groups have zero reward variance. Here the
contrast is built directly instead of sampled: for every training record each
candidate clip is scored with the hidden rewards (start offset grid-searched
per clip), the best clip becomes ``chosen`` and a random clip whose reward is at
least ``--margin`` lower becomes ``rejected``.

Only the hidden reward features are used; ``meta["target_index"]`` is never
read, so the evaluation label stays held out.

Usage:
    python -m train.dpo --config configs/train.yaml --dry-run
    python -m train.dpo --config configs/train.yaml
"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

import numpy as np

from rewards.combine import total_reward
from rewards.schema import DecisionRecord
from train.config import load_config, load_reward_weights
from train.data import load_split
from train.files import atomic_text


def _answer(clip: int, start: float) -> str:
    return json.dumps({"clip": clip, "start": round(float(start), 1)})


def best_action_per_clip(record: DecisionRecord, weights: dict[str, float],
                         step: float = 0.1) -> list[tuple[float, str]]:
    """For each candidate: (reward, answer text) at its best start on a grid."""
    out = []
    for i, cand in enumerate(record.candidates):
        last = max(0.0, float(cand.duration) - float(record.target_duration))
        starts = np.round(np.arange(0.0, last + 1e-9, step), 1)
        best = max((total_reward(_answer(i, s), record, weights), _answer(i, s)) for s in starts)
        out.append(best)
    return out


def build_pairs(records: list[DecisionRecord], weights: dict[str, float],
                margin: float, seed: int) -> list[dict]:
    rng = random.Random(seed)
    pairs = []
    for record in records:
        scored = best_action_per_clip(record, weights)
        top = max(range(len(scored)), key=lambda i: scored[i][0])
        losers = [i for i in range(len(scored)) if scored[top][0] - scored[i][0] >= margin]
        if not losers:
            continue
        lose = rng.choice(losers)
        pairs.append({
            "record_id": record.record_id,
            "chosen": scored[top][1],
            "rejected": scored[lose][1],
            "chosen_reward": scored[top][0],
            "rejected_reward": scored[lose][0],
        })
    return pairs


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", default="configs/train.yaml")
    ap.add_argument("--output-dir", default="runs/dpo_reward_pairs")
    ap.add_argument("--margin", type=float, default=0.05)
    ap.add_argument("--beta", type=float, default=0.1)
    ap.add_argument("--learning-rate", type=float, default=2e-5)
    ap.add_argument("--max-steps", type=int, default=300)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    cfg = load_config(args.config)
    weights = load_reward_weights(cfg.rewards.config)
    split = load_split(cfg.data.processed_dir, cfg.data.train_split,
                       max_records=cfg.data.max_records)
    prompts = split.prompts
    records = split.records()

    pairs = build_pairs(records, weights, args.margin, args.seed)
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    atomic_text(out / "pairs.jsonl", "".join(json.dumps(p) + "\n" for p in pairs))
    gap = np.mean([p["chosen_reward"] - p["rejected_reward"] for p in pairs])
    print(f"{len(pairs)}/{len(records)} pairs, mean reward gap {gap:.3f}, weights {weights}")
    if args.dry_run:
        print(json.dumps(pairs[:2], indent=2))
        return

    from datasets import Dataset
    import trl
    from train.model import load_model_for_training

    model, tokenizer = load_model_for_training(cfg.model, cfg.lora, gradient_checkpointing=True)
    # Render prompts ourselves so thinking mode matches train.predict exactly.
    rows = [{
        "prompt": tokenizer.apply_chat_template(prompts[p["record_id"]], tokenize=False,
                                                add_generation_prompt=True, enable_thinking=False),
        "chosen": p["chosen"],
        "rejected": p["rejected"],
    } for p in pairs]
    dpo_args = trl.DPOConfig(
        output_dir=str(out), seed=args.seed, beta=args.beta,
        learning_rate=args.learning_rate, max_steps=args.max_steps,
        per_device_train_batch_size=1, gradient_accumulation_steps=8,
        logging_steps=10, save_steps=100, gradient_checkpointing=True,
        bf16=True, report_to=[], max_length=640,
    )
    trainer = trl.DPOTrainer(model=model, args=dpo_args, train_dataset=Dataset.from_list(rows),
                             processing_class=tokenizer)
    trainer.train()
    trainer.save_model(str(out))
    tokenizer.save_pretrained(str(out))
    print(f"saved DPO adapter and tokenizer to {out}")


if __name__ == "__main__":
    main()
