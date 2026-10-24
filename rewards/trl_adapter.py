"""Reward functions in the shape TRL's GRPOTrainer expects.

GRPOTrainer calls each function as f(prompts, completions, **columns) and logs
each one separately, so we hand it one function per component and set the
weights through GRPOConfig(reward_weights=...). A single-reward ablation is then
just a different list of names.

The dataset must carry a `record_id` column; hidden features are looked up from
the RecordStore, never from the prompt.
"""
from __future__ import annotations

from rewards.combine import COMPONENTS, INVALID_PENALTY
from rewards.format import format_reward, parse_decision
from rewards.schema import RecordStore


def _text(completion) -> str:
    # conversational datasets give [{"role": "assistant", "content": ...}]
    if isinstance(completion, list):
        return completion[-1]["content"]
    return completion


def make_reward_funcs(store: RecordStore, names: list[str]):
    funcs = []
    for name in names:
        funcs.append(_make_one(store, name))
    return funcs


def _make_one(store: RecordStore, name: str):
    def reward_fn(prompts, completions, record_id, **kwargs) -> list[float]:
        out = []
        for completion, rid in zip(completions, record_id):
            record = store[rid]
            text = _text(completion)
            k = len(record.candidates)
            if name == "format":
                out.append(format_reward(text, k))
                continue
            decision = parse_decision(text, k)
            out.append(INVALID_PENALTY if decision is None else COMPONENTS[name](decision, record))
        return out

    reward_fn.__name__ = f"reward_{name}"
    return reward_fn
