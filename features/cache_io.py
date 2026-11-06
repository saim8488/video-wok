"""Shared validation and atomic-write helpers for the feature extractors and builders.

Every cache read or write goes through here so that a missing directory, a truncated
``.npz`` or a half-written archive fails with a message that names the file, instead of
silently producing an empty cache and a "done" message.
"""
from __future__ import annotations

import os
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Iterable, Sequence

import numpy as np


class CacheError(RuntimeError):
    """An input directory or cache file is missing, unreadable or inconsistent."""


def require_dir(path: str | Path, what: str) -> Path:
    p = Path(path)
    if not p.exists():
        raise CacheError(f"{what} directory not found: {p}")
    if not p.is_dir():
        raise CacheError(f"{what} path is not a directory: {p}")
    return p


def find_sources(directory: str | Path, pattern: str, what: str) -> list[Path]:
    """Every matching file under `directory`, or a clear error if there are none."""
    root = require_dir(directory, what)
    files = sorted(root.rglob(pattern))
    if not files:
        raise CacheError(f"no {what} files matching {pattern!r} under {root}")
    counts = Counter(p.stem for p in files)
    dupes = sorted(stem for stem, n in counts.items() if n > 1)
    if dupes:
        raise CacheError(
            f"duplicate {what} ids would overwrite the same cache file: {dupes[:5]}"
        )
    return files


def load_npz(path: str | Path, required: Sequence[str]) -> dict[str, np.ndarray]:
    """Load a cache file, failing loudly on a missing/truncated/wrong-schema file."""
    p = Path(path)
    if not p.exists():
        raise CacheError(f"cache file not found: {p}")
    try:
        with np.load(p, allow_pickle=False) as data:
            missing = [k for k in required if k not in data]
            if missing:
                raise CacheError(f"cache {p} is missing keys {missing}; delete it and rebuild")
            return {k: data[k] for k in required}
    except CacheError:
        raise
    except Exception as e:  # truncated zip header, corrupt array, wrong dtype, ...
        raise CacheError(f"cache {p} is unreadable ({e}); delete it and rebuild") from e


def save_npz_atomic(path: str | Path, **arrays: np.ndarray) -> None:
    """Write all arrays, then rename, so a crash cannot leave a partial cache file."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=p.name + ".", suffix=".tmp.npz")
    os.close(fd)
    try:
        np.savez(tmp, **arrays)
        os.replace(tmp, p)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def require_nonempty_ids(values: Iterable[str], what: str) -> None:
    values = list(values)
    if not values:
        raise CacheError(f"{what} is empty")
    if any(not str(v).strip() for v in values):
        raise CacheError(f"{what} contains blank ids")


def report(
    label: str,
    out_dir: str | Path,
    written: int,
    cached: int,
    failures: list[tuple[Path, Exception]],
    max_failures: int = 0,
) -> int:
    """Print the real outcome and return a process exit code.

    A run with failures is not a success: the completed caches are kept so a re-run only
    retries the failures, but the exit code is non-zero unless `max_failures` allows them.
    """
    print(f"{label}: wrote {written}, reused {cached}, failed {len(failures)} -> {out_dir}")
    if not failures:
        return 0
    print(f"{label}: {len(failures)} input(s) failed:", file=sys.stderr)
    for path, err in failures[:20]:
        print(f"  {path}: {err}", file=sys.stderr)
    if len(failures) > 20:
        print(f"  ... and {len(failures) - 20} more", file=sys.stderr)
    if len(failures) <= max_failures:
        print(f"{label}: within --max-failures={max_failures}; continuing", file=sys.stderr)
        return 0
    print(
        f"{label}: re-run to retry only the failures, or pass --max-failures "
        f"{len(failures)} to accept them",
        file=sys.stderr,
    )
    return 2
