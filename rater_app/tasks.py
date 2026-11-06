"""Build the public rating tasks and the private task index.

Two files are written:

``tasks.json``
    Only what a rater may see: storyboard line, beat strength, segment
    duration, candidate captions/durations/coarse motion buckets, and the
    proposed cut. It never contains record ids, proposal sources, reward
    scores, CLIP embeddings, motion curves or clip ids.

``task_index.json``
    The private mapping from an opaque task id back to ``record_id`` and the
    proposed ``(clip, start)``. Analysis uses it; the rating server does not.

The proposal mix is deterministic for a seed: a reward-oracle proposal, a
target-clip proposal, and one or more random proposals. The source is kept in
the index only. Raters rate the decision, not the automatic score.

Usage:
    python -m rater_app.tasks --records data/processed/val.pkl --out data/ratings
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import tempfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from eval.sanity_check import heuristic
from rewards.schema import Decision, DecisionRecord, RecordStore


class TaskError(ValueError):
    """A record or option cannot be turned into a rating task."""


@dataclass(frozen=True)
class CandidateView:
    index: int
    caption: str
    duration: float
    motion_bucket: str

    def to_dict(self) -> dict:
        return {
            "index": self.index,
            "caption": self.caption,
            "duration": self.duration,
            "motion_bucket": self.motion_bucket,
        }


@dataclass(frozen=True)
class Proposal:
    clip: int
    start: float

    def to_dict(self) -> dict:
        return {"clip": self.clip, "start": self.start}


@dataclass(frozen=True)
class PublicTask:
    task_id: str
    storyboard_text: str
    beat_strength: float
    target_duration: float
    candidates: tuple[CandidateView, ...]
    proposal: Proposal

    def to_dict(self) -> dict:
        return {
            "task_id": self.task_id,
            "storyboard_text": self.storyboard_text,
            "beat_strength": self.beat_strength,
            "target_duration": self.target_duration,
            "candidates": [c.to_dict() for c in self.candidates],
            "proposal": self.proposal.to_dict(),
        }


@dataclass(frozen=True)
class TaskIndexEntry:
    task_id: str
    record_id: str
    clip: int
    start: float
    source: str

    def to_dict(self) -> dict:
        return {
            "task_id": self.task_id,
            "record_id": self.record_id,
            "clip": self.clip,
            "start": self.start,
            "source": self.source,
        }


def task_id_for(record_id: str, clip: int, start: float, seed: int) -> str:
    """An opaque, stable id. The rater cannot turn it back into a record."""
    key = f"{seed}:{record_id}:{clip}:{start:.3f}".encode("utf-8")
    return hashlib.sha256(key).hexdigest()[:16]


def _target_index(record: DecisionRecord) -> int:
    k = len(record.candidates)
    if k == 0:
        raise TaskError(f"record {record.record_id!r} has no candidates")
    target = record.meta.get("target_index")
    if isinstance(target, bool) or not isinstance(target, int) or not 0 <= target < k:
        raise TaskError(
            f"record {record.record_id!r} has no valid meta['target_index']; "
            "build the dataset with prompts.build_dataset"
        )
    return target


def _check_record(record: DecisionRecord) -> None:
    if not isinstance(record.record_id, str) or not record.record_id:
        raise TaskError("record_id must be a non-empty string")
    if not record.candidates:
        raise TaskError(f"record {record.record_id!r} has no candidates")
    if not math.isfinite(float(record.beat_strength)):
        raise TaskError(f"record {record.record_id!r} has a non-finite beat_strength")
    if not math.isfinite(float(record.target_duration)) or record.target_duration <= 0:
        raise TaskError(f"record {record.record_id!r} has an invalid target_duration")
    for i, c in enumerate(record.candidates):
        if not math.isfinite(float(c.duration)) or c.duration < 0:
            raise TaskError(
                f"record {record.record_id!r} candidate {i} has an invalid duration"
            )
        if c.motion_bucket not in {"low", "medium", "high"}:
            raise TaskError(
                f"record {record.record_id!r} candidate {i} has motion_bucket "
                f"{c.motion_bucket!r}"
            )


def _random_decision(record: DecisionRecord, rng: np.random.Generator) -> Decision:
    k = len(record.candidates)
    clip = int(rng.integers(k))
    cand = record.candidates[clip]
    room = max(float(cand.duration) - float(record.target_duration), 0.0)
    start = float(rng.uniform(0.0, room)) if room > 0 else 0.0
    return Decision(clip=clip, start=start)


def _proposals_for(
    record: DecisionRecord,
    rng: np.random.Generator,
    per_record: int,
    heuristic_step: float,
) -> list[tuple[Decision, str]]:
    target = _target_index(record)
    wanted: list[str] = ["heuristic", "target"] + ["random"] * max(0, per_record - 2)
    wanted = wanted[:per_record]

    out: list[tuple[Decision, str]] = []
    seen: set[tuple[int, float]] = set()

    def add(decision: Decision, source: str) -> bool:
        start = round(float(decision.start), 3)
        key = (int(decision.clip), start)
        if key in seen:
            return False
        seen.add(key)
        out.append((Decision(int(decision.clip), start), source))
        return True

    for source in wanted:
        if source == "heuristic":
            _, decision = heuristic(record, step=heuristic_step)
            add(decision, source)
        elif source == "target":
            add(Decision(target, 0.0), source)
        else:
            add(_random_decision(record, rng), source)

    # Deduplication can leave fewer tasks than requested. Fill with extra random
    # proposals before accepting a smaller task set.
    attempts = 0
    while len(out) < per_record and attempts < per_record * 20:
        attempts += 1
        add(_random_decision(record, rng), "random")

    if not out:
        raise TaskError(f"record {record.record_id!r} produced no unique proposals")
    return out


def build_tasks(
    records: list[DecisionRecord],
    *,
    per_record: int = 3,
    seed: int = 0,
    heuristic_step: float = 0.25,
) -> tuple[list[PublicTask], list[TaskIndexEntry]]:
    """Build deterministic public tasks and their private index."""
    if isinstance(per_record, bool) or not isinstance(per_record, int) or per_record < 1:
        raise TaskError(f"per_record must be a positive int, got {per_record!r}")
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise TaskError(f"seed must be an int, got {seed!r}")
    if not math.isfinite(float(heuristic_step)) or heuristic_step <= 0:
        raise TaskError(f"heuristic_step must be positive, got {heuristic_step!r}")
    if not records:
        raise TaskError("no records to build rating tasks from")

    public: list[PublicTask] = []
    index: list[TaskIndexEntry] = []
    seen_ids: set[str] = set()

    for record in records:
        _check_record(record)
        # A string seed keeps the random streams stable across processes and
        # independent of Python's hash randomisation.
        rng_seed = int.from_bytes(
            hashlib.sha256(f"{seed}:{record.record_id}".encode("utf-8")).digest()[:8], "big"
        )
        rng = np.random.default_rng(rng_seed)
        proposals = _proposals_for(record, rng, per_record, heuristic_step)
        candidates = tuple(
            CandidateView(i, c.caption, float(c.duration), c.motion_bucket)
            for i, c in enumerate(record.candidates)
        )
        for decision, source in proposals:
            tid = task_id_for(record.record_id, decision.clip, decision.start, seed)
            if tid in seen_ids:
                raise TaskError(f"task id collision for record {record.record_id!r}")
            seen_ids.add(tid)
            public.append(
                PublicTask(
                    task_id=tid,
                    storyboard_text=record.storyboard_text,
                    beat_strength=float(record.beat_strength),
                    target_duration=float(record.target_duration),
                    candidates=candidates,
                    proposal=Proposal(decision.clip, round(float(decision.start), 3)),
                )
            )
            index.append(
                TaskIndexEntry(
                    task_id=tid,
                    record_id=record.record_id,
                    clip=decision.clip,
                    start=round(float(decision.start), 3),
                    source=source,
                )
            )

    if not public:
        raise TaskError("no rating tasks were built")
    return public, index


def _atomic_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    os.close(fd)
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def write_tasks(
    public: list[PublicTask],
    index: list[TaskIndexEntry],
    out_dir: str | Path,
    *,
    seed: int = 0,
    per_record: int = 3,
    record_source: str | None = None,
) -> dict:
    """Write tasks.json, task_index.json and tasks_manifest.json atomically."""
    if len(public) != len(index):
        raise TaskError("public tasks and index entries must have the same length")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    sources = Counter(e.source for e in index)
    public_doc = {
        "format_version": 1,
        "seed": seed,
        "per_record": per_record,
        "tasks": [t.to_dict() for t in public],
    }
    index_doc = {
        "format_version": 1,
        "seed": seed,
        "per_record": per_record,
        "tasks": [e.to_dict() for e in index],
    }
    manifest = {
        "format_version": 1,
        "seed": seed,
        "per_record": per_record,
        "n_tasks": len(public),
        "n_records": len({e.record_id for e in index}),
        "proposal_sources": dict(sorted(sources.items())),
        "record_source": record_source,
        "note": "tasks.json is rater-visible; task_index.json is private and must not be served.",
    }
    _atomic_text(
        out / "tasks.json", json.dumps(public_doc, indent=2, ensure_ascii=False) + "\n"
    )
    _atomic_text(
        out / "task_index.json", json.dumps(index_doc, indent=2, ensure_ascii=False) + "\n"
    )
    _atomic_text(
        out / "tasks_manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
    )
    return manifest


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--records", default="data/processed/val.pkl")
    ap.add_argument("--out", default="data/ratings")
    ap.add_argument("--per-record", type=int, default=3)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--heuristic-step", type=float, default=0.25)
    args = ap.parse_args()

    try:
        store = RecordStore.from_pickle(args.records)
        public, index = build_tasks(
            store.records(),
            per_record=args.per_record,
            seed=args.seed,
            heuristic_step=args.heuristic_step,
        )
        manifest = write_tasks(
            public,
            index,
            args.out,
            seed=args.seed,
            per_record=args.per_record,
            record_source=args.records,
        )
    except (TaskError, FileNotFoundError, ValueError) as e:
        raise SystemExit(f"error: {e}") from e

    print(f"wrote {manifest['n_tasks']} tasks from {manifest['n_records']} records to {args.out}")
    print(f"proposal sources: {manifest['proposal_sources']}")
    print("tasks.json is rater-visible; task_index.json is private and must not be served.")


if __name__ == "__main__":
    main()
