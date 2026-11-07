"""Per-frame motion energy from frame differences, cached to .npz.

Raw curves are in grey-level units. Call `normalise` (or `quantile_normalise`) across the
dataset afterwards so rewards see values in [0, 1] and buckets are dataset tertiles.

Usage:
    python -m features.motion data/raw/msrvtt/videos features/cache/motion

A video that OpenCV cannot decode is reported by name and makes the command exit
non-zero; the successful caches are still written, so a re-run retries only the failures.
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path
from typing import Iterable

import cv2
import numpy as np

from features.cache_io import CacheError, find_sources, load_npz, report, save_npz_atomic

CACHE_KEYS = ("motion", "fps", "duration")
MIN_SAMPLES = 2
# Leading samples overwritten by pad_leading. Sample 0 has no predecessor, and in
# the 3 fps MSR-VTT mirror the first two frames are often near-duplicates: the
# first frame difference is ~0.15x a clip's typical difference (median over 300
# videos; < 0.1x in 41% of them). Left as is, every clip shows a fake motion
# onset at the third sample (0.67 s), which the cut-alignment reward rewards.
LEAD_PAD = 2


def pad_leading(curve: np.ndarray, n: int = LEAD_PAD) -> np.ndarray:
    """Copy sample `n` into samples [0, n) so the clip start shows no fake onset.

    Idempotent. Curves with `n` or fewer samples fall back to padding sample 0 only.
    """
    out = np.asarray(curve, dtype=np.float64).copy()
    if out.size == 0:
        return out
    k = n if out.size > n else min(1, out.size - 1)
    if k > 0:
        out[:k] = out[k]
    return out


def motion_curve(path: str | Path, sample_fps: float = 8.0, size: int = 64) -> tuple[np.ndarray, float, float]:
    """Return (motion per sampled frame, sample_fps, duration), leading samples padded."""
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise ValueError("OpenCV could not open the video")
    try:
        native_fps = cap.get(cv2.CAP_PROP_FPS)
        if not math.isfinite(native_fps) or native_fps <= 0:
            native_fps = 30.0
        n_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        step = max(int(round(native_fps / sample_fps)), 1)
        values, prev, idx = [], None, 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            if idx % step == 0:
                grey = cv2.cvtColor(cv2.resize(frame, (size, size)), cv2.COLOR_BGR2GRAY).astype(np.float32)
                values.append(0.0 if prev is None else float(np.abs(grey - prev).mean()))
                prev = grey
            idx += 1
    finally:
        cap.release()
    if len(values) < MIN_SAMPLES:
        raise ValueError(f"decoded {len(values)} sampled frame(s); video is empty or truncated")
    duration = n_frames / native_fps if n_frames > 0 else idx / native_fps
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError(f"decoded duration is {duration!r}")
    return pad_leading(np.array(values)), native_fps / step, duration


def normalise(curves: dict[str, np.ndarray], pct: float = 99.0) -> tuple[dict[str, np.ndarray], float]:
    """Scale all curves by one dataset-wide percentile and clip to [0, 1]."""
    allv = _stack(curves, "motion")
    scale = max(float(np.percentile(allv, pct)), 1e-9)
    return {k: np.clip(v / scale, 0.0, 1.0) for k, v in curves.items()}, scale


def percentile_rank(sorted_ref: np.ndarray, x) -> np.ndarray:
    """Mid-rank percentile of x within sorted_ref, so tied values share the middle rank."""
    lo = np.searchsorted(sorted_ref, x, side="left")
    hi = np.searchsorted(sorted_ref, x, side="right")
    return (lo + hi) / (2 * sorted_ref.size)


def quantile_normalise(
    curves: dict[str, np.ndarray], reference_keys: Iterable[str] | None = None
) -> dict[str, np.ndarray]:
    """Map every frame value to its percentile among the reference frames.

    Pass `reference_keys` (normally the train-split videos) so the mapping is fit on
    training data only; validation/test values are still mapped into [0, 1] but cannot
    shift the distribution. Beat strengths are rank-normalised the same way in
    prompts.build_dataset, so the energy reward compares like with like: 0.5 means
    "median" on both sides.
    """
    ref = _reference(curves, reference_keys)
    allv = np.sort(np.concatenate([c for c in ref.values() if c.size]))
    if allv.size == 0:
        raise ValueError("cannot normalise motion: the reference curves are empty")
    return {k: percentile_rank(allv, v) for k, v in curves.items()}


def buckets(curves: dict[str, np.ndarray], reference_keys: Iterable[str] | None = None) -> dict[str, str]:
    """low / medium / high by tertiles of mean motion, fit on the reference curves."""
    ref = _reference(curves, reference_keys)
    means = {k: float(v.mean()) if v.size else 0.0 for k, v in curves.items()}
    lo, hi = np.percentile([means[k] for k in ref], [100 / 3, 200 / 3])
    return {k: "low" if m < lo else "high" if m >= hi else "medium" for k, m in means.items()}


def _reference(curves: dict[str, np.ndarray], reference_keys: Iterable[str] | None) -> dict[str, np.ndarray]:
    if not curves:
        raise ValueError("no motion curves to normalise")
    if reference_keys is None:
        return curves
    ref = {k: curves[k] for k in reference_keys if k in curves}
    if not ref:
        raise ValueError("reference_keys selects no curves; check the split assignment")
    return ref


def _stack(curves: dict[str, np.ndarray], what: str) -> np.ndarray:
    if not curves:
        raise ValueError(f"no {what} curves")
    parts = [c for c in curves.values() if c.size]
    if not parts:
        raise ValueError(f"all {what} curves are empty")
    return np.concatenate(parts)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("video_dir")
    ap.add_argument("out_dir")
    ap.add_argument(
        "--max-failures",
        type=int,
        default=0,
        help="allow this many undecodable videos before exiting non-zero",
    )
    args = ap.parse_args()

    try:
        files = find_sources(args.video_dir, "*.mp4", "video")
    except CacheError as e:
        print(f"error: {e}", file=sys.stderr)
        raise SystemExit(2) from e

    out = Path(args.out_dir)
    written = cached = 0
    failures: list[tuple[Path, Exception]] = []
    for path in files:
        dst = out / f"{path.stem}.npz"
        if dst.exists():
            try:
                load_npz(dst, CACHE_KEYS)
            except CacheError as e:
                print(f"rebuild {dst.name}: {e}", file=sys.stderr)
            else:
                cached += 1
                continue
        try:
            curve, fps, dur = motion_curve(path)
            save_npz_atomic(dst, motion=curve, fps=fps, duration=dur)
            written += 1
        except Exception as e:
            failures.append((path, e))

    raise SystemExit(report("motion", out, written, cached, failures, args.max_failures))


if __name__ == "__main__":
    main()
