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

VALID_NAMES = {"format", *COMPONENTS}


def _text(completion) -> str:
    # conversational datasets give [{"role": "assistant", "content": ...}]
    if isinstance(completion, list):
        if not completion or "content" not in completion[-1]:
            raise ValueError("completion list is empty or has no 'content' in its last turn")
        return completion[-1]["content"]
    if not isinstance(completion, str):
        raise TypeError(f"completion must be str or a message list, got {type(completion).__name__}")
    return completion


def make_reward_funcs(store: RecordStore, names: list[str]):
    if not names:
        raise ValueError("at least one reward component is required")
    unknown = sorted(set(names) - VALID_NAMES)
    if unknown:
        raise ValueError(f"unknown reward component(s): {unknown}; valid: {sorted(VALID_NAMES)}")
    if len(set(names)) != len(names):
        raise ValueError(f"duplicate reward component(s) in {names!r}")
    funcs = []
    for name in names:
        funcs.append(_make_one(store, name))
    return funcs


def _make_one(store: RecordStore, name: str):
    def reward_fn(prompts, completions, record_id, **kwargs) -> list[float]:
        completions = list(completions)
        ids = list(record_id)
        if len(completions) != len(ids):
            raise ValueError(
                f"{len(completions)} completions but {len(ids)} record ids; "
                "the dataset columns are misaligned"
            )
        out = []
        for completion, rid in zip(completions, ids):
            if rid not in store:
                raise KeyError(
                    f"record_id {rid!r} is not in the reward store ({len(store)} records); "
                    "the eval/train split is inconsistent with the dataset build"
                )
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
