"""Beat times and per-beat strength with librosa, cached to .npz.

Usage:
    python -m features.audio_beats data/raw/fma_small features/cache/audio
"""
from __future__ import annotations

import argparse
from pathlib import Path

import librosa
import numpy as np


def beats_and_strengths(path: str | Path, sr: int = 22050) -> tuple[np.ndarray, np.ndarray, float]:
    """Return (beat_times, beat_strengths, duration). Strengths are onset strength
    over the track's 95th percentile, unclipped: values above 1 are kept so they
    can still be ranked against each other in prompts.build_dataset."""
    y, sr = librosa.load(str(path), sr=sr, mono=True)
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
    args = ap.parse_args()
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for path in sorted(Path(args.audio_dir).rglob("*.mp3")):
        dst = out / f"{path.stem}.npz"
        if dst.exists():
            continue
        try:
            times, strengths, dur = beats_and_strengths(path)
        except Exception as e:  # a few FMA mp3s are known to be corrupt
            print(f"skip {path.name}: {e}")
            continue
        np.savez(dst, beat_times=times, beat_strengths=strengths, duration=dur)


if __name__ == "__main__":
    main()
