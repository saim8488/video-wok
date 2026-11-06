"""Model loading and generation helpers.

All heavy imports are inside functions. Importing this module (and running the
dry-run plan) does not require torch, transformers, peft or bitsandbytes.
"""
from __future__ import annotations

import zlib
from typing import Any

from prompts.build_prompt import build_messages
from rewards.schema import DecisionRecord
from train.config import LoraSpec, ModelConfig


class ModelSetupError(RuntimeError):
    """The optional training stack is missing or the model cannot be loaded."""


def _torch():
    try:
        import torch
    except ImportError as e:  # pragma: no cover - depends on the optional stack
        raise ModelSetupError(
            "torch is not installed; install requirements-train.txt and the CUDA "
            "torch build before running training"
        ) from e
    return torch


def _require(module: str, purpose: str):
    try:
        return __import__(module)
    except ImportError as e:  # pragma: no cover - depends on the optional stack
        raise ModelSetupError(
            f"the optional '{module}' package is required for {purpose}; "
            "install requirements-train.txt"
        ) from e


def load_tokenizer(cfg: ModelConfig):
    transformers = _require("transformers", "tokenizer loading")
    tokenizer = transformers.AutoTokenizer.from_pretrained(
        cfg.id, trust_remote_code=cfg.trust_remote_code
    )
    if tokenizer.pad_token is None:
        if tokenizer.eos_token is None:
            raise ModelSetupError(f"tokenizer for {cfg.id!r} has neither pad_token nor eos_token")
        tokenizer.pad_token = tokenizer.eos_token
    tokenizer.padding_side = "left"
    return tokenizer


def load_base_model(cfg: ModelConfig, *, gradient_checkpointing: bool):
    torch = _torch()
    transformers = _require("transformers", "model loading")
    kwargs: dict[str, Any] = {"trust_remote_code": cfg.trust_remote_code}
    if cfg.load_in_4bit:
        kwargs["quantization_config"] = transformers.BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type=cfg.bnb_4bit_quant_type,
            bnb_4bit_use_double_quant=cfg.bnb_4bit_use_double_quant,
            bnb_4bit_compute_dtype=getattr(torch, cfg.bnb_4bit_compute_dtype),
        )
        kwargs["device_map"] = "auto"
    model = transformers.AutoModelForCausalLM.from_pretrained(cfg.id, **kwargs)

    if cfg.load_in_4bit:
        peft = _require("peft", "4-bit preparation")
        model = peft.prepare_model_for_kbit_training(
            model, use_gradient_checkpointing=gradient_checkpointing
        )
    elif gradient_checkpointing:
        model.gradient_checkpointing_enable()
    return model


def load_model_for_training(cfg: ModelConfig, lora: LoraSpec, *, gradient_checkpointing: bool):
    """Load the base model, prepare it for k-bit training and attach LoRA."""
    model = load_base_model(cfg, gradient_checkpointing=gradient_checkpointing)
    tokenizer = load_tokenizer(cfg)
    peft = _require("peft", "LoRA")
    lora_config = peft.LoraConfig(
        r=lora.r,
        lora_alpha=lora.alpha,
        lora_dropout=lora.dropout,
        target_modules=list(lora.target_modules),
        bias="none",
        task_type="CAUSAL_LM",
    )
    model = peft.get_peft_model(model, lora_config)
    if gradient_checkpointing:
        model.gradient_checkpointing_enable()
    if hasattr(model, "config"):
        model.config.use_cache = False
    return model, tokenizer


def _render_prompt(tokenizer, messages: list[dict]) -> str:
    if tokenizer.chat_template:
        try:
            return tokenizer.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True, enable_thinking=False
            )
        except (TypeError, ValueError):
            return tokenizer.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True
            )
    # Fallback for a base checkpoint without a chat template.
    lines = [f"{m['role']}: {m['content']}" for m in messages]
    return "\n\n".join(lines) + "\n\nassistant:"


def generate_completions(
    model,
    tokenizer,
    messages: list[dict],
    *,
    n: int,
    max_new_tokens: int,
    temperature: float,
    top_p: float = 0.95,
    seed: int = 0,
) -> list[str]:
    """Sample ``n`` completions for one prompt. Used by the best-of-N baseline."""
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise ValueError(f"n must be a positive integer, got {n!r}")
    if not (temperature > 0):
        raise ValueError(f"temperature must be positive, got {temperature!r}")
    torch = _torch()
    torch.manual_seed(seed)
    text = _render_prompt(tokenizer, messages)
    inputs = tokenizer(text, return_tensors="pt")
    device = next(model.parameters()).device
    inputs = {key: value.to(device) for key, value in inputs.items()}
    prompt_length = inputs["input_ids"].shape[1]
    model.eval()
    outputs: list[str] = []
    with torch.inference_mode():
        for _ in range(n):
            generated = model.generate(
                **inputs,
                do_sample=True,
                temperature=float(temperature),
                top_p=float(top_p),
                max_new_tokens=int(max_new_tokens),
                pad_token_id=tokenizer.pad_token_id,
            )
            new_tokens = generated[0, prompt_length:]
            outputs.append(
                tokenizer.decode(new_tokens, skip_special_tokens=True).strip()
            )
    return outputs


class ModelSampler:
    """Best-of-N sampler backed by the base model (no LoRA, no training)."""

    def __init__(
        self,
        cfg: ModelConfig,
        *,
        n: int,
        max_new_tokens: int,
        temperature: float,
        top_p: float = 0.95,
        seed: int = 0,
    ):
        if isinstance(n, bool) or not isinstance(n, int) or n < 1:
            raise ValueError(f"n must be a positive integer, got {n!r}")
        self.cfg = cfg
        self.n = n
        self.max_new_tokens = max_new_tokens
        self.temperature = temperature
        self.top_p = top_p
        self.seed = seed
        self.model = load_base_model(cfg, gradient_checkpointing=False)
        self.tokenizer = load_tokenizer(cfg)

    def __call__(self, record: DecisionRecord) -> list[str]:
        offset = zlib.crc32(record.record_id.encode("utf-8")) % 1_000_003
        return generate_completions(
            self.model,
            self.tokenizer,
            build_messages(record.visible_view()),
            n=self.n,
            max_new_tokens=self.max_new_tokens,
            temperature=self.temperature,
            top_p=self.top_p,
            seed=self.seed + offset,
        )
