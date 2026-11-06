"""Beat times and per-beat strength with librosa, cached to .npz.

Usage:
    python -m features.audio_beats data/raw/fma/fma_small features/cache/audio

A corrupt or silent track is reported by name and makes the command exit non-zero; the
successful caches are still written, so re-running retries only the failures.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import librosa
import numpy as np

from features.cache_io import CacheError, find_sources, load_npz, report, save_npz_atomic

CACHE_KEYS = ("beat_times", "beat_strengths", "duration")
MIN_BEATS = 3


def beats_and_strengths(path: str | Path, sr: int = 22050) -> tuple[np.ndarray, np.ndarray, float]:
    """Return (beat_times, beat_strengths, duration). Strengths are onset strength
    over the track's 95th percentile, unclipped: values above 1 are kept so they
    can still be ranked against each other in prompts.build_dataset."""
    y, sr = librosa.load(str(path), sr=sr, mono=True)
    if y.size == 0:
        raise ValueError("decoded audio is empty")
    onset_env = librosa.onset.onset_strength(y=y, sr=sr)
    _, beat_frames = librosa.beat.beat_track(onset_envelope=onset_env, sr=sr)
    beat_times = librosa.frames_to_time(beat_frames, sr=sr)
    raw = onset_env[beat_frames] if len(beat_frames) else np.zeros(0)
    scale = np.percentile(onset_env, 95) if onset_env.size else 1.0
    strengths = raw / max(scale, 1e-9)
    return beat_times, strengths, len(y) / sr


def segments(beat_times: np.ndarray, strengths: np.ndarray, beats_per_segment: int = 2) -> list[dict]:
    """Group beats into cut segments. A segment starts on a beat and its
    strength is the strength of that opening beat."""
    out = []
    for i in range(0, len(beat_times) - beats_per_segment, beats_per_segment):
        out.append(
            {
                "start": float(beat_times[i]),
                "duration": float(beat_times[i + beats_per_segment] - beat_times[i]),
                "strength": float(strengths[i]),
            }
        )
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("audio_dir")
    ap.add_argument("out_dir")
    ap.add_argument(
        "--max-failures",
        type=int,
        default=0,
        help="allow this many corrupt/unreadable tracks before exiting non-zero",
    )
    args = ap.parse_args()

    try:
        files = find_sources(args.audio_dir, "*.mp3", "audio")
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
            times, strengths, dur = beats_and_strengths(path)
            if times.size < MIN_BEATS:
                raise ValueError(f"only {times.size} beats detected (need >= {MIN_BEATS})")
            if strengths.size != times.size:
                raise ValueError(f"{strengths.size} strengths for {times.size} beats")
            if not np.isfinite(dur) or dur <= 0:
                raise ValueError(f"decoded duration is {dur!r}")
            save_npz_atomic(dst, beat_times=times, beat_strengths=strengths, duration=dur)
            written += 1
        except Exception as e:  # a few FMA mp3s are known to be corrupt
            failures.append((path, e))

    raise SystemExit(report("audio", out, written, cached, failures, args.max_failures))


if __name__ == "__main__":
    main()
