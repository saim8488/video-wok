"""Wire the existing reward components into the training entry points.

The prompt file carries only ``record_id`` and the visible prompt; the hidden
features are looked up in the ``RecordStore`` here. Reward names and their
weights are validated before any model is loaded.
"""
from __future__ import annotations

from rewards.schema import RecordStore
from rewards.trl_adapter import make_reward_funcs
from train.config import (
    ConfigError,
    RewardsConfig,
    load_reward_weights,
    reward_weight_vector,
)


def build_reward_funcs(store: RecordStore, cfg: RewardsConfig):
    """Return ``(reward_funcs, reward_weights)`` for TRL's GRPOTrainer.

    ``reward_weights[i]`` corresponds to ``reward_funcs[i]`` as required by TRL.
    """
    names = list(cfg.names)
    if not names:
        raise ConfigError("rewards.names must not be empty")
    funcs = make_reward_funcs(store, names)
    weights = reward_weight_vector(cfg)
    return funcs, weights


def describe(cfg: RewardsConfig) -> dict:
    """A JSON-friendly description for dry runs and provenance files."""
    weights = load_reward_weights(cfg.config)
    return {
        "names": list(cfg.names),
        "weights": [weights[name] for name in cfg.names],
        "weights_provisional": True,
    }
