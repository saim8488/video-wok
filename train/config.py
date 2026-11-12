"""Strict loading and validation for ``configs/train.yaml``.

This module has no heavy imports: torch, transformers, TRL and peft are only
imported by the actual training entry points. That keeps configuration and
plan/dry-run checks usable on a CPU-only checkout.

Unknown keys are rejected rather than ignored: a typo in a learning rate would
otherwise silently change the experiment.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import yaml

from rewards.combine import COMPONENTS, validate_weights

VALID_REWARD_NAMES = frozenset({"format", *COMPONENTS})
SPLIT_NAMES = frozenset({"train", "val", "test"})
DTYPES = frozenset({"float16", "bfloat16", "float32"})
TOP_KEYS = frozenset({"model", "lora", "data", "rewards", "grpo", "sft"})
AGGREGATIONS = frozenset({"sum_then_normalize", "normalize_then_sum"})


class ConfigError(ValueError):
    """The training configuration is missing or invalid."""


@dataclass(frozen=True)
class ModelConfig:
    id: str
    trust_remote_code: bool
    dtype: str
    load_in_4bit: bool
    bnb_4bit_quant_type: str
    bnb_4bit_use_double_quant: bool
    bnb_4bit_compute_dtype: str


@dataclass(frozen=True)
class LoraSpec:
    r: int
    alpha: int
    dropout: float
    target_modules: tuple[str, ...]


@dataclass(frozen=True)
class DataConfig:
    processed_dir: str
    train_split: str
    eval_split: str | None
    max_records: int | None


@dataclass(frozen=True)
class RewardsConfig:
    config: str
    names: tuple[str, ...]


@dataclass(frozen=True)
class GRPOSpec:
    output_dir: str
    seed: int
    learning_rate: float
    per_device_train_batch_size: int
    gradient_accumulation_steps: int
    num_generations: int
    max_prompt_length: int
    max_completion_length: int
    temperature: float
    max_steps: int
    logging_steps: int
    save_steps: int
    gradient_checkpointing: bool
    bf16: bool
    report_to: tuple[str, ...]
    # "normalize_then_sum" is MO-GRPO: each reward component is standardised
    # within its group before the weighted sum, so no component wins by variance.
    multi_objective_aggregation: str = "sum_then_normalize"
    # Optional LoRA adapter directory to continue from (e.g. a DPO run).
    init_adapter: str | None = None


@dataclass(frozen=True)
class SFTSpec:
    output_dir: str
    best_of_n: int
    seed: int
    learning_rate: float
    per_device_train_batch_size: int
    gradient_accumulation_steps: int
    max_length: int
    max_steps: int
    logging_steps: int
    save_steps: int
    gradient_checkpointing: bool
    bf16: bool
    report_to: tuple[str, ...]


@dataclass(frozen=True)
class TrainConfig:
    model: ModelConfig
    lora: LoraSpec
    data: DataConfig
    rewards: RewardsConfig
    grpo: GRPOSpec
    sft: SFTSpec


def _mapping(value: object, where: str) -> dict:
    if not isinstance(value, dict):
        raise ConfigError(f"{where} must be a mapping, got {type(value).__name__}")
    return value


def _check_keys(mapping: dict, allowed: frozenset[str], where: str,
                optional: frozenset[str] = frozenset()) -> None:
    missing = sorted(allowed - set(mapping))
    extra = sorted(set(mapping) - allowed - optional)
    if missing or extra:
        parts = []
        if missing:
            parts.append(f"missing {missing}")
        if extra:
            parts.append(f"unknown {extra}")
        raise ConfigError(f"{where} has {' and '.join(parts)}; allowed keys: {sorted(allowed)}")


def _bool(mapping: dict, key: str, where: str) -> bool:
    value = mapping.get(key)
    if not isinstance(value, bool):
        raise ConfigError(f"{where}.{key} must be true or false, got {value!r}")
    return value


def _int(mapping: dict, key: str, where: str, *, minimum: int | None = None) -> int:
    value = mapping.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{where}.{key} must be an integer, got {value!r}")
    if minimum is not None and value < minimum:
        raise ConfigError(f"{where}.{key} must be >= {minimum}, got {value!r}")
    return value


def _optional_int(mapping: dict, key: str, where: str) -> int | None:
    value = mapping.get(key)
    if value is None:
        return None
    return _int(mapping, key, where, minimum=1)


def _float(
    mapping: dict,
    key: str,
    where: str,
    *,
    minimum: float | None = None,
    maximum: float | None = None,
) -> float:
    value = mapping.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{where}.{key} must be numeric, got {value!r}")
    value = float(value)
    if not math.isfinite(value):
        raise ConfigError(f"{where}.{key} must be finite, got {value!r}")
    if minimum is not None and value < minimum:
        raise ConfigError(f"{where}.{key} must be >= {minimum}, got {value!r}")
    if maximum is not None and value > maximum:
        raise ConfigError(f"{where}.{key} must be <= {maximum}, got {value!r}")
    return value


def _str(mapping: dict, key: str, where: str) -> str:
    value = mapping.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{where}.{key} must be a non-empty string, got {value!r}")
    return value.strip()


def _str_tuple(mapping: dict, key: str, where: str, *, allow_empty: bool = False) -> tuple[str, ...]:
    value = mapping.get(key)
    if not isinstance(value, list):
        raise ConfigError(f"{where}.{key} must be a list, got {type(value).__name__}")
    if not allow_empty and not value:
        raise ConfigError(f"{where}.{key} must not be empty")
    out = []
    for i, item in enumerate(value):
        if not isinstance(item, str) or not item.strip():
            raise ConfigError(f"{where}.{key}[{i}] must be a non-empty string, got {item!r}")
        out.append(item.strip())
    return tuple(out)


def _model(doc: dict) -> ModelConfig:
    m = _mapping(doc.get("model"), "model")
    _check_keys(
        m,
        frozenset({
            "id", "trust_remote_code", "dtype", "load_in_4bit",
            "bnb_4bit_quant_type", "bnb_4bit_use_double_quant",
            "bnb_4bit_compute_dtype",
        }),
        "model",
    )
    dtype = _str(m, "dtype", "model")
    if dtype not in DTYPES:
        raise ConfigError(f"model.dtype must be one of {sorted(DTYPES)}, got {dtype!r}")
    compute_dtype = _str(m, "bnb_4bit_compute_dtype", "model")
    if compute_dtype not in DTYPES:
        raise ConfigError(
            f"model.bnb_4bit_compute_dtype must be one of {sorted(DTYPES)}, "
            f"got {compute_dtype!r}"
        )
    quant_type = _str(m, "bnb_4bit_quant_type", "model")
    if quant_type not in {"nf4", "fp4"}:
        raise ConfigError(
            f"model.bnb_4bit_quant_type must be 'nf4' or 'fp4', got {quant_type!r}"
        )
    return ModelConfig(
        id=_str(m, "id", "model"),
        trust_remote_code=_bool(m, "trust_remote_code", "model"),
        dtype=dtype,
        load_in_4bit=_bool(m, "load_in_4bit", "model"),
        bnb_4bit_quant_type=quant_type,
        bnb_4bit_use_double_quant=_bool(m, "bnb_4bit_use_double_quant", "model"),
        bnb_4bit_compute_dtype=compute_dtype,
    )


def _lora(doc: dict) -> LoraSpec:
    m = _mapping(doc.get("lora"), "lora")
    _check_keys(m, frozenset({"r", "alpha", "dropout", "target_modules"}), "lora")
    r = _int(m, "r", "lora", minimum=1)
    alpha = _int(m, "alpha", "lora", minimum=1)
    dropout = _float(m, "dropout", "lora", minimum=0.0)
    if dropout >= 1.0:
        raise ConfigError(f"lora.dropout must be < 1, got {dropout!r}")
    return LoraSpec(
        r=r,
        alpha=alpha,
        dropout=dropout,
        target_modules=_str_tuple(m, "target_modules", "lora"),
    )


def _data(doc: dict) -> DataConfig:
    m = _mapping(doc.get("data"), "data")
    _check_keys(m, frozenset({"processed_dir", "train_split", "eval_split", "max_records"}), "data")
    train_split = _str(m, "train_split", "data")
    if train_split not in SPLIT_NAMES:
        raise ConfigError(f"data.train_split must be one of {sorted(SPLIT_NAMES)}, got {train_split!r}")
    eval_value = m.get("eval_split")
    if eval_value is not None:
        if not isinstance(eval_value, str) or eval_value.strip() not in SPLIT_NAMES:
            raise ConfigError(
                f"data.eval_split must be null or one of {sorted(SPLIT_NAMES)}, "
                f"got {eval_value!r}"
            )
        eval_split = eval_value.strip()
    else:
        eval_split = None
    return DataConfig(
        processed_dir=_str(m, "processed_dir", "data"),
        train_split=train_split,
        eval_split=eval_split,
        max_records=_optional_int(m, "max_records", "data"),
    )


def _rewards(doc: dict) -> RewardsConfig:
    m = _mapping(doc.get("rewards"), "rewards")
    _check_keys(m, frozenset({"config", "names"}), "rewards")
    names = _str_tuple(m, "names", "rewards")
    if len(set(names)) != len(names):
        raise ConfigError(f"rewards.names contains duplicates: {list(names)!r}")
    unknown = sorted(set(names) - VALID_REWARD_NAMES)
    if unknown:
        raise ConfigError(
            f"rewards.names has unknown component(s) {unknown}; "
            f"valid: {sorted(VALID_REWARD_NAMES)}"
        )
    return RewardsConfig(config=_str(m, "config", "rewards"), names=names)


def _grpo(doc: dict) -> GRPOSpec:
    m = _mapping(doc.get("grpo"), "grpo")
    _check_keys(
        m,
        frozenset({
            "output_dir", "seed", "learning_rate", "per_device_train_batch_size",
            "gradient_accumulation_steps", "num_generations", "max_prompt_length",
            "max_completion_length", "temperature", "max_steps", "logging_steps",
            "save_steps", "gradient_checkpointing", "bf16", "report_to",
        }),
        "grpo",
        optional=frozenset({"multi_objective_aggregation", "init_adapter"}),
    )
    aggregation = m.get("multi_objective_aggregation", "sum_then_normalize")
    if aggregation not in AGGREGATIONS:
        raise ConfigError(
            f"grpo.multi_objective_aggregation must be one of {sorted(AGGREGATIONS)}, "
            f"got {aggregation!r}"
        )
    init_adapter = m.get("init_adapter")
    if init_adapter is not None and (not isinstance(init_adapter, str) or not init_adapter.strip()):
        raise ConfigError(f"grpo.init_adapter must be null or a path, got {init_adapter!r}")
    num_generations = _int(m, "num_generations", "grpo", minimum=2)
    learning_rate = _float(m, "learning_rate", "grpo", minimum=0.0)
    if learning_rate <= 0:
        raise ConfigError(f"grpo.learning_rate must be > 0, got {learning_rate!r}")
    temperature = _float(m, "temperature", "grpo", minimum=0.0)
    if temperature <= 0:
        raise ConfigError(f"grpo.temperature must be > 0, got {temperature!r}")
    return GRPOSpec(
        output_dir=_str(m, "output_dir", "grpo"),
        seed=_int(m, "seed", "grpo", minimum=0),
        learning_rate=learning_rate,
        per_device_train_batch_size=_int(m, "per_device_train_batch_size", "grpo", minimum=1),
        gradient_accumulation_steps=_int(m, "gradient_accumulation_steps", "grpo", minimum=1),
        num_generations=num_generations,
        max_prompt_length=_int(m, "max_prompt_length", "grpo", minimum=1),
        max_completion_length=_int(m, "max_completion_length", "grpo", minimum=1),
        temperature=temperature,
        max_steps=_int(m, "max_steps", "grpo", minimum=1),
        logging_steps=_int(m, "logging_steps", "grpo", minimum=1),
        save_steps=_int(m, "save_steps", "grpo", minimum=1),
        gradient_checkpointing=_bool(m, "gradient_checkpointing", "grpo"),
        bf16=_bool(m, "bf16", "grpo"),
        report_to=_str_tuple(m, "report_to", "grpo", allow_empty=True),
        multi_objective_aggregation=aggregation,
        init_adapter=None if init_adapter is None else init_adapter.strip(),
    )


def _sft(doc: dict) -> SFTSpec:
    m = _mapping(doc.get("sft"), "sft")
    _check_keys(
        m,
        frozenset({
            "output_dir", "best_of_n", "seed", "learning_rate",
            "per_device_train_batch_size", "gradient_accumulation_steps",
            "max_length", "max_steps", "logging_steps", "save_steps",
            "gradient_checkpointing", "bf16", "report_to",
        }),
        "sft",
    )
    learning_rate = _float(m, "learning_rate", "sft", minimum=0.0)
    if learning_rate <= 0:
        raise ConfigError(f"sft.learning_rate must be > 0, got {learning_rate!r}")
    return SFTSpec(
        output_dir=_str(m, "output_dir", "sft"),
        best_of_n=_int(m, "best_of_n", "sft", minimum=2),
        seed=_int(m, "seed", "sft", minimum=0),
        learning_rate=learning_rate,
        per_device_train_batch_size=_int(m, "per_device_train_batch_size", "sft", minimum=1),
        gradient_accumulation_steps=_int(m, "gradient_accumulation_steps", "sft", minimum=1),
        max_length=_int(m, "max_length", "sft", minimum=1),
        max_steps=_int(m, "max_steps", "sft", minimum=1),
        logging_steps=_int(m, "logging_steps", "sft", minimum=1),
        save_steps=_int(m, "save_steps", "sft", minimum=1),
        gradient_checkpointing=_bool(m, "gradient_checkpointing", "sft"),
        bf16=_bool(m, "bf16", "sft"),
        report_to=_str_tuple(m, "report_to", "sft", allow_empty=True),
    )


def load_config(path: str | Path = "configs/train.yaml") -> TrainConfig:
    p = Path(path)
    if not p.exists():
        raise ConfigError(f"training config not found: {p}")
    try:
        doc = yaml.safe_load(p.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise ConfigError(f"training config is not valid YAML: {p}: {e}") from e
    doc = _mapping(doc, "config")
    _check_keys(doc, TOP_KEYS, "config")
    return TrainConfig(
        model=_model(doc),
        lora=_lora(doc),
        data=_data(doc),
        rewards=_rewards(doc),
        grpo=_grpo(doc),
        sft=_sft(doc),
    )


def load_reward_weights(path: str | Path) -> dict[str, float]:
    """Load and validate the ``weights`` mapping from a rewards YAML file."""
    p = Path(path)
    if not p.exists():
        raise ConfigError(f"reward weights file not found: {p}")
    try:
        doc = yaml.safe_load(p.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise ConfigError(f"reward weights file is not valid YAML: {p}: {e}") from e
    if not isinstance(doc, dict) or "weights" not in doc:
        raise ConfigError(f"reward weights file has no top-level 'weights' mapping: {p}")
    try:
        return validate_weights(doc["weights"])
    except ValueError as e:
        raise ConfigError(f"invalid reward weights in {p}: {e}") from e


def reward_weight_vector(cfg: RewardsConfig) -> list[float]:
    """Weights ordered like ``cfg.names`` for TRL's ``reward_weights`` argument."""
    weights = load_reward_weights(cfg.config)
    missing = [name for name in cfg.names if name not in weights]
    if missing:
        raise ConfigError(
            f"rewards.names contains {missing} but {cfg.config} has no weight for them"
        )
    return [weights[name] for name in cfg.names]
