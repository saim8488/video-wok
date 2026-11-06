"""Parse the policy's JSON decision and score format validity."""
from __future__ import annotations

import json
import math
import re

from rewards.schema import Decision

_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL)
_OBJ_RE = re.compile(r"\{[^{}]*\}")


def _clean(text: str) -> str:
    return _THINK_RE.sub("", text).strip()


def _check_args(text: str, num_candidates: int) -> None:
    if not isinstance(text, str):
        raise TypeError(f"completion must be str, got {type(text).__name__}")
    if isinstance(num_candidates, bool) or not isinstance(num_candidates, int):
        raise TypeError(f"num_candidates must be int, got {num_candidates!r}")
    if num_candidates < 1:
        raise ValueError(f"num_candidates must be positive, got {num_candidates}")


def _to_decision(obj: object, num_candidates: int) -> Decision | None:
    if not isinstance(obj, dict) or "clip" not in obj or "start" not in obj:
        return None
    clip, start = obj["clip"], obj["start"]
    # bool is a subclass of int; reject it explicitly
    if isinstance(clip, bool) or not isinstance(clip, int):
        return None
    if isinstance(start, bool) or not isinstance(start, (int, float)):
        return None
    if not 0 <= clip < num_candidates or not math.isfinite(start) or start < 0:
        return None
    return Decision(clip=clip, start=float(start))


def parse_decision(text: str, num_candidates: int) -> Decision | None:
    """Return the first valid {"clip": int, "start": number} object in `text`, or None."""
    _check_args(text, num_candidates)
    cleaned = _clean(text)
    for match in _OBJ_RE.finditer(cleaned):
        try:
            obj = json.loads(match.group(0))
        except json.JSONDecodeError:
            continue
        decision = _to_decision(obj, num_candidates)
        if decision is not None:
            return decision
    return None


def format_reward(text: str, num_candidates: int) -> float:
    """1.0 for a bare valid JSON object, 0.5 for a valid object wrapped in extra text, else 0."""
    _check_args(text, num_candidates)
    cleaned = _clean(text)
    try:
        if _to_decision(json.loads(cleaned), num_candidates) is not None:
            return 1.0
    except json.JSONDecodeError:
        pass
    return 0.5 if parse_decision(text, num_candidates) is not None else 0.0
