"""Load and validate the dataset produced by ``prompts.build_dataset``.

The pickle contains the records with hidden reward features; the JSONL contains
only the prompt the policy is allowed to see. Training joins them by
``record_id`` and checks the stored prompt against a fresh
``build_messages(record.visible_view())`` so a stale or tampered JSONL cannot
silently change what the policy sees.

Heavy imports (datasets/transformers) are lazy, so this module works on a
CPU-only checkout.
"""
from __future__ import annotations

import json
import pickle
from dataclasses import dataclass
from pathlib import Path

from prompts.build_prompt import build_messages
from rewards.schema import DecisionRecord, RecordStore


class TrainDataError(RuntimeError):
    """The processed dataset is missing or internally inconsistent."""


@dataclass(frozen=True)
class SplitData:
    split: str
    store: RecordStore
    prompts: dict[str, list[dict]]

    def __len__(self) -> int:
        return len(self.store)

    def records(self) -> list[DecisionRecord]:
        return self.store.records()

    def prompt_for(self, record_id: str) -> list[dict]:
        try:
            return self.prompts[record_id]
        except KeyError:
            raise TrainDataError(
                f"record_id {record_id!r} has no prompt in split {self.split!r}"
            ) from None


def _validate_messages(value: object, where: str) -> list[dict]:
    if not isinstance(value, list) or not value:
        raise TrainDataError(f"{where} must be a non-empty list of messages")
    messages: list[dict] = []
    for i, message in enumerate(value):
        if not isinstance(message, dict):
            raise TrainDataError(f"{where}[{i}] must be an object")
        extra = sorted(set(message) - {"role", "content"})
        if extra:
            raise TrainDataError(f"{where}[{i}] has unexpected key(s) {extra}")
        role = message.get("role")
        content = message.get("content")
        if role not in {"system", "user"}:
            raise TrainDataError(
                f"{where}[{i}].role must be 'system' or 'user', got {role!r}"
            )
        if not isinstance(content, str) or not content.strip():
            raise TrainDataError(f"{where}[{i}].content must be a non-empty string")
        messages.append({"role": role, "content": content})
    if messages[-1]["role"] != "user":
        raise TrainDataError(f"{where} must end with a user message")
    return messages


def _read_prompts(path: Path) -> dict[str, list[dict]]:
    prompts: dict[str, list[dict]] = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as e:
        raise TrainDataError(f"cannot read prompts file {path}: {e}") from e
    for line_no, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as e:
            raise TrainDataError(f"{path}:{line_no}: invalid JSON ({e.msg})") from e
        if not isinstance(row, dict):
            raise TrainDataError(f"{path}:{line_no}: row must be a JSON object")
        extra = sorted(set(row) - {"record_id", "prompt"})
        if extra:
            raise TrainDataError(
                f"{path}:{line_no}: unexpected key(s) {extra}; the prompt file may "
                "contain hidden fields"
            )
        record_id = row.get("record_id")
        if not isinstance(record_id, str) or not record_id:
            raise TrainDataError(f"{path}:{line_no}: record_id must be a non-empty string")
        if record_id in prompts:
            raise TrainDataError(f"{path}:{line_no}: duplicate record_id {record_id!r}")
        prompts[record_id] = _validate_messages(row.get("prompt"), f"{path}:{line_no}: prompt")
    if not prompts:
        raise TrainDataError(f"prompts file is empty: {path}")
    return prompts


def load_split(
    processed_dir: str | Path,
    split: str,
    *,
    max_records: int | None = None,
) -> SplitData:
    """Load one split and verify the pickle/JSONL contract."""
    root = Path(processed_dir)
    if not root.exists():
        raise TrainDataError(
            f"processed data directory not found: {root}; run prompts.build_dataset first"
        )
    if not root.is_dir():
        raise TrainDataError(f"processed data path is not a directory: {root}")
    if split not in {"train", "val", "test"}:
        raise TrainDataError(f"split must be 'train', 'val' or 'test', got {split!r}")

    pkl_path = root / f"{split}.pkl"
    jsonl_path = root / f"{split}.jsonl"
    for path in (pkl_path, jsonl_path):
        if not path.exists():
            raise TrainDataError(
                f"missing {split} split file: {path}; run prompts.build_dataset first"
            )

    try:
        store = RecordStore.from_pickle(pkl_path)
    except (OSError, pickle.UnpicklingError, EOFError, AttributeError, ValueError) as e:
        raise TrainDataError(
            f"cannot read record store {pkl_path}: {type(e).__name__}: {e}"
        ) from e
    if len(store) == 0:
        raise TrainDataError(f"record store is empty: {pkl_path}")

    prompts = _read_prompts(jsonl_path)
    record_ids = [record.record_id for record in store.records()]
    missing = [rid for rid in record_ids if rid not in prompts]
    extra = sorted(set(prompts) - set(record_ids))
    if missing or extra:
        parts = []
        if missing:
            parts.append(f"{len(missing)} record(s) without a prompt, first {missing[0]!r}")
        if extra:
            parts.append(f"{len(extra)} prompt(s) without a record, first {extra[0]!r}")
        raise TrainDataError(
            f"{split} pickle and JSONL are inconsistent: " + "; ".join(parts)
        )
    if list(prompts) != record_ids:
        for i, (prompt_id, record_id) in enumerate(zip(prompts, record_ids)):
            if prompt_id != record_id:
                raise TrainDataError(
                    f"{split} pickle and JSONL are in a different order at row {i + 1}: "
                    f"prompt {prompt_id!r} vs record {record_id!r}"
                )
        raise TrainDataError(f"{split} pickle and JSONL have a different row order")

    for record in store.records():
        expected = build_messages(record.visible_view())
        if prompts[record.record_id] != expected:
            raise TrainDataError(
                f"{split} prompt for {record.record_id!r} does not match the record's "
                "visible view; rebuild the dataset instead of editing files by hand"
            )

    if max_records is not None:
        if isinstance(max_records, bool) or not isinstance(max_records, int) or max_records < 1:
            raise TrainDataError(f"max_records must be a positive integer, got {max_records!r}")
        keep = record_ids[:max_records]
        store = RecordStore([store[rid] for rid in keep])
        prompts = {rid: prompts[rid] for rid in keep}

    return SplitData(split=split, store=store, prompts=prompts)


def to_hf_dataset(data: SplitData):
    """Convert a split to the conversational dataset TRL expects.

    Requires the optional ``datasets`` package; imported lazily.
    """
    try:
        from datasets import Dataset
    except ImportError as e:  # pragma: no cover - depends on the optional stack
        raise TrainDataError(
            "the optional 'datasets' package is not installed; "
            "install requirements-train.txt to run training"
        ) from e
    rows = [
        {"prompt": data.prompt_for(record.record_id), "record_id": record.record_id}
        for record in data.records()
    ]
    return Dataset.from_list(rows)
