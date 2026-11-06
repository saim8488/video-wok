"""Append-only rating storage and export.

Ratings live in a JSON Lines file so a crash cannot corrupt earlier submissions
and the raw file is easy to audit. The rating server and the analysis CLI both
read this format. Invalid lines are reported with line numbers instead of being
silently dropped.

Usage from analysis:
    from rater_app.storage import load_ratings
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import tempfile
import threading
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

MIN_RATING = 1
MAX_RATING = 5
MAX_COMMENT = 1000
MAX_RATER_ID = 64
MAX_TASK_ID = 128

_RATER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]{0,%d}$" % (MAX_RATER_ID - 1))
_TASK_RE = re.compile(r"^[A-Za-z0-9_-]{1,%d}$" % MAX_TASK_ID)


class RatingError(ValueError):
    """A rating record is malformed or outside the allowed range."""


class DuplicateRatingError(RatingError):
    """This rater has already rated this task."""


class RatingDataError(RatingError):
    """A ratings file contains invalid or duplicate rows."""


def validate_rater_id(value: object) -> str:
    if not isinstance(value, str):
        raise RatingError(f"rater_id must be a string, got {type(value).__name__}")
    value = value.strip()
    if not _RATER_RE.fullmatch(value):
        raise RatingError(
            "rater_id must be 1-64 characters: letters, digits, '.', '_', '@' or '-', "
            "starting with a letter or digit"
        )
    return value


def validate_task_id(value: object) -> str:
    if not isinstance(value, str):
        raise RatingError(f"task_id must be a string, got {type(value).__name__}")
    value = value.strip()
    if not _TASK_RE.fullmatch(value):
        raise RatingError("task_id must be 1-128 letters, digits, '_' or '-'")
    return value


def validate_rating(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise RatingError(f"rating must be an integer {MIN_RATING}-{MAX_RATING}, got {value!r}")
    if not MIN_RATING <= value <= MAX_RATING:
        raise RatingError(f"rating must be {MIN_RATING}-{MAX_RATING}, got {value!r}")
    return value


def validate_comment(value: object) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise RatingError(f"comment must be a string, got {type(value).__name__}")
    value = value.strip()
    if len(value) > MAX_COMMENT:
        raise RatingError(f"comment must be at most {MAX_COMMENT} characters")
    return value


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class Rating:
    task_id: str
    rater_id: str
    rating: int
    comment: str = ""
    created_at: str = ""

    def validated(self) -> Rating:
        if not isinstance(self.created_at, str) or not self.created_at.strip():
            raise RatingError("created_at must be a non-empty ISO-8601 string")
        return replace(
            self,
            task_id=validate_task_id(self.task_id),
            rater_id=validate_rater_id(self.rater_id),
            rating=validate_rating(self.rating),
            comment=validate_comment(self.comment),
            created_at=self.created_at.strip(),
        )

    def to_dict(self) -> dict:
        return {
            "task_id": self.task_id,
            "rater_id": self.rater_id,
            "rating": self.rating,
            "comment": self.comment,
            "created_at": self.created_at,
        }

    @classmethod
    def create(
        cls,
        task_id: object,
        rater_id: object,
        rating: object,
        comment: object = "",
        created_at: str | None = None,
    ) -> Rating:
        # Keep the objects as received so `.validated()` can report the real type
        # instead of silently stringifying an invalid id.
        value = cls(
            task_id=task_id,  # type: ignore[arg-type]
            rater_id=rater_id,  # type: ignore[arg-type]
            rating=rating,  # type: ignore[arg-type]
            comment=comment,  # type: ignore[arg-type]
            created_at=created_at or utc_now(),
        )
        return value.validated()

    @classmethod
    def from_dict(cls, row: object) -> Rating:
        if not isinstance(row, dict):
            raise RatingError(f"rating row must be an object, got {type(row).__name__}")
        missing = [k for k in ("task_id", "rater_id", "rating") if k not in row]
        if missing:
            raise RatingError(f"rating row is missing {missing}")
        return cls(
            task_id=row["task_id"],
            rater_id=row["rater_id"],
            rating=row["rating"],
            comment=row.get("comment", ""),
            created_at=row.get("created_at", ""),
        ).validated()


@dataclass
class RatingLoad:
    ratings: list[Rating]
    invalid: list[str]
    duplicates: list[str]
    missing: bool = False

    @property
    def ok(self) -> bool:
        return not self.invalid and not self.duplicates


def load_ratings(path: str | Path, *, strict: bool = False) -> RatingLoad:
    """Read a JSONL ratings file, reporting bad rows with line numbers.

    Missing files are not an error so a fresh run can start with no ratings.
    With ``strict=True`` any invalid or duplicate row raises ``RatingDataError``.
    """
    p = Path(path)
    if not p.exists():
        return RatingLoad([], [], [], missing=True)

    ratings: list[Rating] = []
    invalid: list[str] = []
    duplicates: list[str] = []
    seen: dict[tuple[str, str], int] = {}

    with open(p, "r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as e:
                invalid.append(f"line {line_no}: invalid JSON ({e.msg})")
                continue
            try:
                rating = Rating.from_dict(row)
            except RatingError as e:
                invalid.append(f"line {line_no}: {e}")
                continue
            key = (rating.rater_id, rating.task_id)
            if key in seen:
                duplicates.append(
                    f"line {line_no}: duplicate rating for rater {rating.rater_id!r} "
                    f"and task {rating.task_id!r} (first at line {seen[key]})"
                )
                continue
            seen[key] = line_no
            ratings.append(rating)

    if strict and (invalid or duplicates):
        messages = invalid + duplicates
        raise RatingDataError("; ".join(messages))

    return RatingLoad(ratings, invalid, duplicates)


def ratings_to_csv(ratings: list[Rating]) -> str:
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(
        buf,
        fieldnames=["task_id", "rater_id", "rating", "comment", "created_at"],
        lineterminator="\n",
    )
    writer.writeheader()
    for r in ratings:
        writer.writerow(r.to_dict())
    return buf.getvalue()


class RatingStore:
    """Thread-safe append-only store used by the local rating server."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._load()

    def _load(self) -> None:
        loaded = load_ratings(self.path, strict=False)
        self._ratings = loaded.ratings
        self._seen = {(r.rater_id, r.task_id) for r in self._ratings}
        self.invalid = loaded.invalid
        self.duplicates = loaded.duplicates
        self.missing = loaded.missing

    def all(self) -> list[Rating]:
        with self._lock:
            return list(self._ratings)

    def for_rater(self, rater_id: object) -> list[Rating]:
        rater = validate_rater_id(rater_id)
        with self._lock:
            return [r for r in self._ratings if r.rater_id == rater]

    def has(self, rater_id: object, task_id: object) -> bool:
        rater = validate_rater_id(rater_id)
        task = validate_task_id(task_id)
        with self._lock:
            return (rater, task) in self._seen

    def add(self, rating: Rating) -> Rating:
        rating = rating.validated()
        key = (rating.rater_id, rating.task_id)
        with self._lock:
            if key in self._seen:
                raise DuplicateRatingError(
                    f"rater {rating.rater_id!r} already rated task {rating.task_id!r}"
                )
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(rating.to_dict(), ensure_ascii=False) + "\n")
                f.flush()
                os.fsync(f.fileno())
            self._ratings.append(rating)
            self._seen.add(key)
            return rating

    def export_csv(self, path: str | Path) -> None:
        p = Path(path)
        with self._lock:
            text = ratings_to_csv(self._ratings)
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=p.name + ".", suffix=".tmp")
        os.close(fd)
        try:
            with open(tmp, "w", encoding="utf-8", newline="") as f:
                f.write(text)
            os.replace(tmp, p)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)

    def csv_text(self) -> str:
        with self._lock:
            return ratings_to_csv(self._ratings)
