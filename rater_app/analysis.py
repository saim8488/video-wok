"""Analyse human ratings against the hidden reward signals.

This is the Phase 2 analysis path, not an RQ1 result. It reports:

- inter-rater reliability (ordinal Krippendorff's alpha) when at least two
  tasks have two or more ratings;
- task-level Spearman/Pearson associations between each reward component and
  the mean human rating;
- missing, duplicate and invalid data explicitly.

Reward weights come from ``configs/rewards.yaml`` and are always labelled
provisional until real human validation exists.

Usage:
    python -m rater_app.analysis --records data/processed/val.pkl \
        --tasks data/ratings/tasks.json \
        --index data/ratings/task_index.json \
        --ratings data/ratings/ratings.jsonl \
        --out data/ratings/analysis.json
"""
from __future__ import annotations

import argparse
import json
import math
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import yaml

from rater_app.stats import associate, krippendorff_alpha_ordinal, rater_summary, task_aggregates
from rater_app.storage import load_ratings
from rewards.combine import COMPONENTS, validate_weights
from rewards.schema import Decision, RecordStore


class AnalysisError(RuntimeError):
    """The analysis inputs are missing or malformed."""


def _load_json(path: str | Path, kind: str) -> dict:
    p = Path(path)
    if not p.exists():
        raise AnalysisError(f"{kind} file not found: {p}")
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise AnalysisError(f"{kind} file is not valid JSON: {p}: {e}") from e
    if not isinstance(doc, dict):
        raise AnalysisError(f"{kind} file must contain a JSON object: {p}")
    return doc


def load_tasks(path: str | Path) -> dict[str, dict]:
    doc = _load_json(path, "tasks")
    tasks = doc.get("tasks")
    if not isinstance(tasks, list) or not tasks:
        raise AnalysisError(f"tasks file has no non-empty 'tasks' list: {path}")
    out: dict[str, dict] = {}
    for i, task in enumerate(tasks):
        if not isinstance(task, dict) or not isinstance(task.get("task_id"), str):
            raise AnalysisError(f"tasks[{i}] is not an object with a string task_id")
        if task["task_id"] in out:
            raise AnalysisError(f"duplicate task_id in tasks file: {task['task_id']!r}")
        out[task["task_id"]] = task
    return out


def load_index(path: str | Path) -> dict[str, dict]:
    doc = _load_json(path, "task_index")
    entries = doc.get("tasks")
    if not isinstance(entries, list):
        raise AnalysisError(f"task index has no 'tasks' list: {path}")
    out: dict[str, dict] = {}
    for i, entry in enumerate(entries):
        if not isinstance(entry, dict) or not isinstance(entry.get("task_id"), str):
            raise AnalysisError(f"task_index.tasks[{i}] is not an object with a string task_id")
        tid = entry["task_id"]
        if tid in out:
            raise AnalysisError(f"duplicate task_id in task index: {tid!r}")
        out[tid] = entry
    return out


def load_weights(path: str | Path) -> dict[str, float]:
    p = Path(path)
    if not p.exists():
        raise AnalysisError(f"reward weights file not found: {p}")
    try:
        doc = yaml.safe_load(p.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise AnalysisError(f"reward weights file is not valid YAML: {p}: {e}") from e
    if not isinstance(doc, dict) or "weights" not in doc:
        raise AnalysisError(f"reward weights file has no top-level 'weights' mapping: {p}")
    try:
        return validate_weights(doc["weights"])
    except ValueError as e:
        raise AnalysisError(f"invalid reward weights in {p}: {e}") from e


def _limited(items: list[str], max_list: int) -> dict:
    ordered = sorted(items)
    return {
        "count": len(ordered),
        "items": ordered[:max_list],
        "truncated": len(ordered) > max_list,
    }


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


def analyze(
    tasks_path: str | Path,
    index_path: str | Path,
    ratings_path: str | Path,
    records_path: str | Path,
    weights_path: str | Path,
    *,
    max_list: int = 50,
) -> dict:
    if isinstance(max_list, bool) or not isinstance(max_list, int) or max_list < 0:
        raise AnalysisError(f"max_list must be a non-negative int, got {max_list!r}")

    tasks = load_tasks(tasks_path)
    index = load_index(index_path)
    weights = load_weights(weights_path)
    store = RecordStore.from_pickle(records_path)
    rating_load = load_ratings(ratings_path, strict=False)
    aggregates = task_aggregates(rating_load.ratings)

    ratings_by_task: dict[str, list] = {}
    for rating in rating_load.ratings:
        ratings_by_task.setdefault(rating.task_id, []).append(rating)
    known_ratings_by_task = {tid: rs for tid, rs in ratings_by_task.items() if tid in tasks}
    known_aggregates = {tid: agg for tid, agg in aggregates.items() if tid in tasks}

    tasks_without_ratings = [tid for tid in tasks if tid not in known_aggregates]
    tasks_without_index = [tid for tid in tasks if tid not in index]
    index_without_task = [tid for tid in index if tid not in tasks]
    ratings_unknown_task = [tid for tid in aggregates if tid not in tasks]
    records_missing = {
        entry.get("record_id")
        for entry in index.values()
        if isinstance(entry.get("record_id"), str) and entry["record_id"] not in store
    }
    records_missing.discard(None)

    rows: list[dict] = []
    decision_errors: list[str] = []
    for task_id, aggregate in known_aggregates.items():
        entry = index.get(task_id)
        if entry is None:
            continue
        record_id = entry.get("record_id")
        if not isinstance(record_id, str) or record_id not in store:
            continue
        record = store[record_id]
        clip = entry.get("clip")
        start = entry.get("start")
        if (
            isinstance(clip, bool)
            or not isinstance(clip, int)
            or not 0 <= clip < len(record.candidates)
            or isinstance(start, bool)
            or not isinstance(start, (int, float))
            or not math.isfinite(float(start))
            or float(start) < 0
        ):
            decision_errors.append(
                f"task {task_id!r}: invalid indexed decision clip={clip!r} start={start!r}"
            )
            continue
        decision = Decision(clip=clip, start=float(start))
        try:
            scores = {name: float(fn(decision, record)) for name, fn in COMPONENTS.items()}
            scores["format"] = 1.0  # every proposal is a valid serialised decision
            scores["total"] = sum(float(w) * scores[name] for name, w in weights.items())
        except Exception as e:  # report corrupt records instead of dropping them silently
            decision_errors.append(f"task {task_id!r}: {type(e).__name__}: {e}")
            continue
        rows.append({"task_id": task_id, "mean": aggregate.mean, "scores": scores})

    signals = [*COMPONENTS, "format", "total"]
    associations = {
        name: associate(
            [float(row["scores"][name]) for row in rows],
            [float(row["mean"]) for row in rows],
        ).to_dict()
        for name in signals
    }

    alpha = krippendorff_alpha_ordinal(
        [{r.rater_id: r.rating for r in rs} for rs in known_ratings_by_task.values()]
    )
    any_association = any(a["status"] == "ok" for a in associations.values())
    status = "ok" if rows and any_association else "insufficient_data"

    report = {
        "format_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": status,
        "rq1_status": "incomplete: no RQ1 conclusion is possible without real human ratings",
        "weights_provisional": True,
        "weights_source": str(weights_path),
        "weights": weights,
        "inputs": {
            "tasks": str(tasks_path),
            "task_index": str(index_path),
            "ratings": str(ratings_path),
            "records": str(records_path),
        },
        "counts": {
            "tasks_in_file": len(tasks),
            "index_entries": len(index),
            "ratings_valid": len(rating_load.ratings),
            "rating_rows_invalid": len(rating_load.invalid),
            "rating_rows_duplicate": len(rating_load.duplicates),
            "raters": len(rater_summary(rating_load.ratings)),
            "tasks_with_ratings": len(known_aggregates),
            "tasks_with_2plus_ratings": sum(
                1 for rs in known_ratings_by_task.values() if len(rs) >= 2
            ),
            "tasks_used_for_association": len(rows),
        },
        "missing": {
            "ratings_file_missing": rating_load.missing,
            "tasks_without_ratings": _limited(tasks_without_ratings, max_list),
            "tasks_without_index": _limited(tasks_without_index, max_list),
            "index_without_task": _limited(index_without_task, max_list),
            "ratings_unknown_task": _limited(ratings_unknown_task, max_list),
            "records_missing": _limited([r for r in records_missing if r], max_list),
        },
        "invalid": {
            "rating_rows": rating_load.invalid,
            "duplicate_rating_rows": rating_load.duplicates,
            "decision_errors": decision_errors,
        },
        "agreement": alpha.to_dict(),
        "associations": associations,
        "rater_summary": rater_summary(rating_load.ratings),
        "notes": [
            "This report measures the supplied ratings; it is not an RQ1 result.",
            "Reward weights are provisional until they are validated against real human ratings.",
            "Associations are task-level: mean human rating vs. the hidden signal for the "
            "proposed cut in that task.",
        ],
    }
    if rating_load.invalid or rating_load.duplicates:
        report["notes"].append(
            "Invalid or duplicate rating rows were excluded; see the 'invalid' section."
        )
    return report


def format_report(report: dict) -> str:
    counts = report["counts"]
    lines = [
        f"Ratings: {counts['ratings_valid']} valid from {counts['raters']} rater(s) "
        f"across {counts['tasks_with_ratings']} task(s)",
        f"Tasks used for association: {counts['tasks_used_for_association']} "
        f"of {counts['tasks_in_file']}",
        f"Invalid rating rows: {counts['rating_rows_invalid']}; "
        f"duplicate rows: {counts['rating_rows_duplicate']}",
        "",
        "Inter-rater agreement (ordinal Krippendorff's alpha):",
    ]
    agreement = report["agreement"]
    if agreement["alpha"] is None:
        lines.append(f"  unavailable ({agreement['status']})")
    else:
        lines.append(
            f"  alpha={agreement['alpha']:.3f} over {agreement['n_units']} task(s) "
            f"and {agreement['n_ratings']} rating(s)"
        )
    lines.extend(["", "Task-level association with mean human rating:"])
    for name, item in report["associations"].items():
        if item["status"] == "ok":
            lines.append(
                f"  {name:8s} spearman={item['spearman']:+.3f} (p={item['spearman_p']:.3g}) "
                f"pearson={item['pearson']:+.3f} n={item['n']}"
            )
        else:
            lines.append(f"  {name:8s} {item['status']}")
    missing = report["missing"]
    if missing["ratings_file_missing"]:
        lines.append("")
        lines.append("Ratings file is missing; collect ratings first.")
    if report["status"] != "ok":
        lines.append("")
        lines.append("Status: insufficient data for any association.")
    lines.extend([
        "",
        "Note: reward weights are provisional; RQ1 is not complete.",
    ])
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tasks", default="data/ratings/tasks.json")
    ap.add_argument("--index", default="data/ratings/task_index.json")
    ap.add_argument("--ratings", default="data/ratings/ratings.jsonl")
    ap.add_argument("--records", default="data/processed/val.pkl")
    ap.add_argument("--weights", default="configs/rewards.yaml")
    ap.add_argument("--out", default="data/ratings/analysis.json")
    ap.add_argument("--max-list", type=int, default=50)
    args = ap.parse_args()

    try:
        report = analyze(
            args.tasks,
            args.index,
            args.ratings,
            args.records,
            args.weights,
            max_list=args.max_list,
        )
        _atomic_text(Path(args.out), json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    except (AnalysisError, FileNotFoundError, ValueError) as e:
        raise SystemExit(f"error: {e}") from e

    print(format_report(report))
    print(f"\nWrote JSON report to {args.out}")


if __name__ == "__main__":
    main()
