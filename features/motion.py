"""Per-frame motion energy from frame differences, cached to .npz.

Raw curves are in grey-level units. Call `normalise` across the whole dataset
afterwards so rewards see values in [0, 1] and buckets are dataset tertiles.

Usage:
    python -m features.motion data/raw/msrvtt/videos features/cache/motion
"""
from __future__ import annotations

import argparse
from pathlib import Path

import cv2
import numpy as np


def motion_curve(path: str | Path, sample_fps: float = 8.0, size: int = 64) -> tuple[np.ndarray, float, float]:
    """Return (motion per sampled frame, sample_fps, duration). motion[0] copies motion[1]."""
    cap = cv2.VideoCapture(str(path))
    native_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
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
    cap.release()
    if len(values) > 1:
        values[0] = values[1]  # frame 0 has no predecessor
    return np.array(values), native_fps / step, n_frames / native_fps


def normalise(curves: dict[str, np.ndarray], pct: float = 99.0) -> tuple[dict[str, np.ndarray], float]:
    """Scale all curves by one dataset-wide percentile and clip to [0, 1]."""
    allv = np.concatenate([c for c in curves.values() if c.size])
    scale = max(float(np.percentile(allv, pct)), 1e-9)
    return {k: np.clip(v / scale, 0.0, 1.0) for k, v in curves.items()}, scale


def percentile_rank(sorted_ref: np.ndarray, x) -> np.ndarray:
    """Mid-rank percentile of x within sorted_ref, so tied values share the middle rank."""
    lo = np.searchsorted(sorted_ref, x, side="left")
    hi = np.searchsorted(sorted_ref, x, side="right")
    return (lo + hi) / (2 * sorted_ref.size)


def quantile_normalise(curves: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """Map every frame value to its percentile among all frames in the dataset.

    Beat strengths are rank-normalised the same way in prompts.build_dataset, so
    the energy reward compares like with like: 0.5 means "median" on both sides."""
    allv = np.sort(np.concatenate([c for c in curves.values() if c.size]))
    return {k: percentile_rank(allv, v) for k, v in curves.items()}


def buckets(curves: dict[str, np.ndarray]) -> dict[str, str]:
    """low / medium / high by dataset tertiles of mean motion."""
    means = {k: float(v.mean()) if v.size else 0.0 for k, v in curves.items()}
    lo, hi = np.percentile(list(means.values()), [100 / 3, 200 / 3])
    return {k: "low" if m < lo else "high" if m >= hi else "medium" for k, m in means.items()}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("video_dir")
    ap.add_argument("out_dir")
    args = ap.parse_args()
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for path in sorted(Path(args.video_dir).rglob("*.mp4")):
        dst = out / f"{path.stem}.npz"
        if dst.exists():
            continue
        curve, fps, dur = motion_curve(path)
        np.savez(dst, motion=curve, fps=fps, duration=dur)


if __name__ == "__main__":
    main()
