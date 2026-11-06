"""Prediction JSONL loading and validation.

A prediction is the policy's answer for one record. Evaluation requires exactly
one prediction per evaluated record; missing or duplicate rows are errors, not
silently dropped, because either would change the reported means.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from eval.io import atomic_text


class PredictionError(ValueError):
    """A prediction file or row is malformed."""


ALLOWED_KEYS = frozenset({"record_id", "completion", "latency_s", "source", "model"})


def validate_prediction(row: object, where: str = "prediction") -> dict:
    if not isinstance(row, dict):
        raise PredictionError(f"{where} must be a JSON object")
    extra = sorted(set(row) - ALLOWED_KEYS)
    if extra:
        raise PredictionError(
            f"{where} has unexpected key(s) {extra}; allowed: {sorted(ALLOWED_KEYS)}"
        )
    record_id = row.get("record_id")
    if not isinstance(record_id, str) or not record_id.strip():
        raise PredictionError(f"{where}.record_id must be a non-empty string")
    completion = row.get("completion")
    if not isinstance(completion, str) or not completion.strip():
        raise PredictionError(f"{where}.completion must be a non-empty string")
    latency = row.get("latency_s")
    if latency is not None:
        if isinstance(latency, bool) or not isinstance(latency, (int, float)):
            raise PredictionError(f"{where}.latency_s must be numeric if present")
        latency = float(latency)
        if not math.isfinite(latency) or latency < 0:
            raise PredictionError(f"{where}.latency_s must be finite and >= 0")
    for key in ("source", "model"):
        value = row.get(key)
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise PredictionError(f"{where}.{key} must be a non-empty string if present")

    clean = {"record_id": record_id.strip(), "completion": completion}
    if latency is not None:
        clean["latency_s"] = latency
    for key in ("source", "model"):
        if row.get(key) is not None:
            clean[key] = row[key].strip()
    return clean


def load_predictions(path: str | Path) -> list[dict]:
    p = Path(path)
    if not p.exists():
        raise PredictionError(
            f"predictions file not found: {p}; run a policy first or omit --predictions"
        )
    try:
        lines = p.read_text(encoding="utf-8").splitlines()
    except OSError as e:
        raise PredictionError(f"cannot read predictions file {p}: {e}") from e

    rows: list[dict] = []
    seen: set[str] = set()
    for line_no, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            raw = json.loads(line)
        except json.JSONDecodeError as e:
            raise PredictionError(f"{p}:{line_no}: invalid JSON ({e.msg})") from e
        row = validate_prediction(raw, f"{p}:{line_no}")
        if row["record_id"] in seen:
            raise PredictionError(f"{p}:{line_no}: duplicate record_id {row['record_id']!r}")
        seen.add(row["record_id"])
        rows.append(row)
    if not rows:
        raise PredictionError(f"predictions file is empty: {p}")
    return rows


def dump_predictions(path: str | Path, rows: list[dict]) -> None:
    if not rows:
        raise PredictionError("refusing to write an empty predictions file")
    clean = [validate_prediction(row, f"row {i}") for i, row in enumerate(rows, start=1)]
    atomic_text(
        path,
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in clean),
    )


def align(
    record_ids: list[str],
    rows: list[dict],
    *,
    source: str = "predictions",
) -> list[dict]:
    """Require exactly one prediction for every evaluated record."""
    if len(set(record_ids)) != len(record_ids):
        raise PredictionError("record ids contain duplicates")
    by_id: dict[str, dict] = {}
    for i, row in enumerate(rows, start=1):
        clean = validate_prediction(row, f"{source} row {i}")
        if clean["record_id"] in by_id:
            raise PredictionError(f"duplicate prediction for {clean['record_id']!r}")
        by_id[clean["record_id"]] = clean

    missing = [rid for rid in record_ids if rid not in by_id]
    extra = sorted(set(by_id) - set(record_ids))
    if missing or extra:
        parts = []
        if missing:
            parts.append(f"{len(missing)} record(s) without a prediction, first {missing[0]!r}")
        if extra:
            parts.append(f"{len(extra)} prediction(s) for unknown record(s), first {extra[0]!r}")
        raise PredictionError(f"{source} do not match the evaluated records: " + "; ".join(parts))
    return [by_id[rid] for rid in record_ids]
