"""Build DecisionRecords and TRL prompt files from cached features.

Each record: a music segment (beat strength, duration), a storyboard line taken
from one MSR-VTT caption, and K candidates: the source video, hard distractors
(nearest by caption-text embedding) and random clips. The matching candidate is
shown with a *different* caption of its video, so the task isn't string match.

Splits are by source video and by track (hash-based, 80/10/10). A record in
split s only uses videos and tracks from split s.

Usage:
    python -m prompts.build_dataset --n 3000 --out data/processed
"""
from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from features.audio_beats import segments
from features.motion import buckets, percentile_rank, quantile_normalise
from prompts.build_prompt import build_messages
from rewards.schema import Candidate, DecisionRecord, RecordStore

SPLITS = ("train", "val", "test")


@dataclass
class Video:
    captions: list[str]
    caption_embs: np.ndarray  # [n_captions, d]
    clip_emb: np.ndarray  # [d]
    motion: np.ndarray  # normalised to [0, 1]
    motion_fps: float
    duration: float
    bucket: str


@dataclass
class Track:
    beat_times: np.ndarray
    beat_strengths: np.ndarray


def split_of(key: str) -> str:
    h = int(hashlib.md5(key.encode()).hexdigest(), 16) % 10
    return "train" if h < 8 else "val" if h == 8 else "test"


def _unit(x: np.ndarray) -> np.ndarray:
    return x / np.linalg.norm(x, axis=-1, keepdims=True)


def rank_strengths(segs: dict[str, list[dict]]) -> dict[str, list[dict]]:
    """Replace each segment's strength with its percentile among all segments.
    Raw per-track strengths skew high (median ~0.8), motion is ranked the same way."""
    allv = np.sort([s["strength"] for ss in segs.values() for s in ss])
    if allv.size == 0:
        return segs
    return {t: [{**s, "strength": float(percentile_rank(allv, s["strength"]))}
                for s in ss] for t, ss in segs.items()}


def build_records(
    videos: dict[str, Video],
    tracks: dict[str, Track],
    n: int,
    seed: int = 0,
    k: int = 4,
    n_hard: int = 2,
    hard_pool: int = 20,
) -> dict[str, list[DecisionRecord]]:
    rng = np.random.default_rng(seed)
    out: dict[str, list[DecisionRecord]] = {s: [] for s in SPLITS}
    segs = rank_strengths({t: segments(tracks[t].beat_times, tracks[t].beat_strengths, 2) for t in tracks})
    for split in SPLITS:
        vids = sorted(v for v in videos if split_of(v) == split and len(videos[v].captions) >= 2)
        trks = [t for t in sorted(tracks) if split_of(t) == split and segs[t]]
        if len(vids) < k or not trks:
            continue
        # mean caption embedding per video, for hard-distractor mining
        mean_emb = _unit(np.stack([videos[v].caption_embs.astype(np.float32).mean(0) for v in vids]))
        n_split = {"train": int(n * 0.8), "val": int(n * 0.1)}.get(split, n - int(n * 0.8) - int(n * 0.1))
        for i in range(n_split):
            t = trks[rng.integers(len(trks))]
            seg = segs[t][rng.integers(len(segs[t]))]
            ti = int(rng.integers(len(vids)))
            target = vids[ti]
            story_idx, shown_idx = rng.choice(len(videos[target].captions), 2, replace=False)

            sims = mean_emb @ mean_emb[ti]
            sims[ti] = -np.inf
            near = np.argsort(-sims)[:hard_pool]
            hard = [vids[j] for j in rng.choice(near, min(n_hard, len(near)), replace=False)]
            rest = [v for v in vids if v != target and v not in hard]
            rand = [rest[j] for j in rng.choice(len(rest), k - 1 - len(hard), replace=False)]

            chosen = [target, *hard, *rand]
            order = rng.permutation(k)
            cands = []
            for j in order:
                v = videos[chosen[j]]
                cap_i = shown_idx if j == 0 else int(rng.integers(len(v.captions)))
                cands.append(Candidate(chosen[j], v.captions[cap_i], v.duration, v.bucket,
                                       v.clip_emb, v.motion, v.motion_fps))
            out[split].append(DecisionRecord(
                record_id=f"{split}-{i:06d}",
                storyboard_text=videos[target].captions[story_idx],
                beat_strength=seg["strength"],
                target_duration=seg["duration"],
                candidates=cands,
                text_emb=videos[target].caption_embs[story_idx].astype(np.float32),
                meta={"split": split, "track": t, "segment_start": seg["start"],
                      "target_video": target, "target_index": int(np.where(order == 0)[0][0]),
                      "videos": [c.clip_id for c in cands]},
            ))
    return out


def load_videos(caption_npz: Path, clip_videos: Path, motion_dir: Path) -> dict[str, Video]:
    cap = np.load(caption_npz)
    vemb = np.load(clip_videos)
    vid_emb = dict(zip(vemb["ids"].tolist(), vemb["embs"]))
    by_vid: dict[str, list[int]] = {}
    for i, v in enumerate(cap["video_ids"].tolist()):
        by_vid.setdefault(v, []).append(i)

    raw, meta = {}, {}
    for p in sorted(motion_dir.glob("*.npz")):
        if p.stem in vid_emb and p.stem in by_vid:
            m = np.load(p)
            if m["motion"].size >= 2:
                raw[p.stem] = np.r_[m["motion"][1], m["motion"][1:]]  # older caches have motion[0] = 0
                meta[p.stem] = (float(m["fps"]), float(m["duration"]))
    norm = quantile_normalise(raw)
    bks = buckets(norm)
    # npz members are re-read from disk on every access, so pull them out once
    captions, cap_embs = cap["captions"].tolist(), cap["embs"]
    return {
        v: Video([captions[i] for i in by_vid[v]], cap_embs[by_vid[v]], vid_emb[v].astype(np.float32),
                 norm[v], meta[v][0], meta[v][1], bks[v])
        for v in norm
    }


def load_tracks(audio_dir: Path) -> dict[str, Track]:
    out = {}
    for p in sorted(audio_dir.glob("*.npz")):
        a = np.load(p)
        if a["beat_times"].size >= 3:
            out[p.stem] = Track(a["beat_times"], a["beat_strengths"])
    return out


def write(records: dict[str, list[DecisionRecord]], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for split, recs in records.items():
        RecordStore(recs).to_pickle(out_dir / f"{split}.pkl")
        with open(out_dir / f"{split}.jsonl", "w", encoding="utf-8") as f:
            for r in recs:
                f.write(json.dumps({"record_id": r.record_id, "prompt": build_messages(r.visible_view())}) + "\n")
        print(f"{split}: {len(recs)} records")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--captions", default="features/cache/clip/captions.npz")
    ap.add_argument("--clip-videos", default="features/cache/clip/videos.npz")
    ap.add_argument("--motion", default="features/cache/motion")
    ap.add_argument("--audio", default="features/cache/audio")
    ap.add_argument("--n", type=int, default=3000)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default="data/processed")
    args = ap.parse_args()
    videos = load_videos(Path(args.captions), Path(args.clip_videos), Path(args.motion))
    tracks = load_tracks(Path(args.audio))
    print(f"{len(videos)} videos, {len(tracks)} tracks")
    write(build_records(videos, tracks, args.n, args.seed), Path(args.out))


if __name__ == "__main__":
    main()
