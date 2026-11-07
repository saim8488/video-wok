"""Build DecisionRecords and TRL prompt files from cached features.

Each record: a music segment (beat strength, duration), a storyboard line taken
from one MSR-VTT caption, and K candidates: the source video, hard distractors
(nearest by caption-text embedding) and random clips. The matching candidate is
shown with a *different* caption of its video, so the task isn't string match.

Splits are by source video and by track (hash-based, 80/10/10). A record in
split s only uses videos and tracks from split s. All dataset-wide statistics
used by the visible inputs (motion quantiles, motion buckets, beat-strength
ranks) are fit on the train split only, so validation/test values cannot shift
the mapping.

Usage:
    python -m prompts.build_dataset --n 3000 --out data/processed

Every cache join is checked: a video with captions but no CLIP embedding or no
motion cache is an error naming the missing ids, not a silent drop. The only
expected exclusion is a video with fewer than two distinct non-trivial captions
(e.g. MSR-VTT ``test_1k`` has one caption per video); that count is reported and
written to ``manifest.json``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from features.audio_beats import segments
from features.cache_io import CacheError, find_sources, load_npz
from features.motion import buckets, pad_leading, percentile_rank, quantile_normalise
from prompts.build_prompt import build_messages
from rewards.schema import Candidate, DecisionRecord, RecordStore

SPLITS = ("train", "val", "test")
MIN_CAPTION_CHARS = 8
MIN_CAPTION_WORDS = 2
MIN_BEATS = 3


class DatasetError(RuntimeError):
    """Feature caches do not satisfy the dataset-building contract."""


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


@dataclass
class VideoCache:
    videos: dict[str, Video]
    stats: dict


def split_of(key: str) -> str:
    h = int(hashlib.md5(key.encode()).hexdigest(), 16) % 10
    return "train" if h < 8 else "val" if h == 8 else "test"


def is_non_trivial_caption(text: object) -> bool:
    """False for blank, whitespace-only, one-word or near-empty captions."""
    if not isinstance(text, str):
        return False
    clean = " ".join(text.split())
    return len(clean) >= MIN_CAPTION_CHARS and len(clean.split()) >= MIN_CAPTION_WORDS


def _unit(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=np.float32)
    norm = np.linalg.norm(x, axis=-1, keepdims=True)
    if not np.all(np.isfinite(norm)) or np.any(norm < 1e-12):
        raise DatasetError("zero or non-finite embedding cannot be normalised")
    return x / norm


def _usable_caption_indices(captions: list[str]) -> list[int]:
    """Indices of distinct, non-trivial captions (first occurrence wins)."""
    seen: set[str] = set()
    out = []
    for i, text in enumerate(captions):
        if not is_non_trivial_caption(text):
            continue
        key = " ".join(text.split())
        if key in seen:
            continue
        seen.add(key)
        out.append(i)
    return out


def rank_strengths(
    segs: dict[str, list[dict]], reference_keys: list[str] | None = None
) -> dict[str, list[dict]]:
    """Replace each segment's strength with its percentile among reference segments.

    Raw per-track strengths skew high (median ~0.8), motion is ranked the same way.
    Pass `reference_keys` (the train tracks) so the mapping is fit on training data
    only; defaults to every track for backwards compatibility with pure callers.
    """
    keys = list(segs) if reference_keys is None else [k for k in reference_keys if k in segs]
    if reference_keys is not None and not keys:
        raise DatasetError("rank_strengths: reference_keys selects no tracks")
    allv = np.sort([s["strength"] for k in keys for s in segs[k]])
    if allv.size == 0:
        raise DatasetError("rank_strengths: no segment strengths to rank")
    return {t: [{**s, "strength": float(percentile_rank(allv, s["strength"]))}
                for s in ss] for t, ss in segs.items()}


def _validate_inputs(videos: dict[str, Video], tracks: dict[str, Track]) -> None:
    if not videos:
        raise DatasetError("no videos loaded; run the feature extractors first")
    if not tracks:
        raise DatasetError("no tracks loaded; run features.audio_beats first")
    for vid, v in videos.items():
        if len(v.captions) != len(v.caption_embs):
            raise DatasetError(
                f"video {vid!r}: {len(v.captions)} captions but "
                f"{len(v.caption_embs)} caption embeddings"
            )
        if v.caption_embs.ndim != 2 or v.clip_emb.ndim != 1:
            raise DatasetError(f"video {vid!r}: embeddings must be 2-D captions and 1-D clip")
        if v.caption_embs.shape[1] != v.clip_emb.shape[0]:
            raise DatasetError(
                f"video {vid!r}: caption dim {v.caption_embs.shape[1]} != clip dim "
                f"{v.clip_emb.shape[0]}"
            )
        if v.motion.ndim != 1 or v.motion.size < 2:
            raise DatasetError(f"video {vid!r}: motion curve needs at least 2 samples")
        if not np.isfinite(v.motion_fps) or v.motion_fps <= 0:
            raise DatasetError(f"video {vid!r}: invalid motion_fps={v.motion_fps!r}")
        if not np.isfinite(v.duration) or v.duration <= 0:
            raise DatasetError(f"video {vid!r}: invalid duration={v.duration!r}")
    for tid, t in tracks.items():
        if t.beat_times.ndim != 1 or t.beat_strengths.ndim != 1:
            raise DatasetError(f"track {tid!r}: beats and strengths must be 1-D")
        if t.beat_times.size != t.beat_strengths.size:
            raise DatasetError(
                f"track {tid!r}: {t.beat_times.size} beat times but "
                f"{t.beat_strengths.size} strengths"
            )
        if t.beat_times.size < MIN_BEATS:
            raise DatasetError(
                f"track {tid!r}: only {t.beat_times.size} beats (need >= {MIN_BEATS})"
            )


def build_records(
    videos: dict[str, Video],
    tracks: dict[str, Track],
    n: int,
    seed: int = 0,
    k: int = 4,
    n_hard: int = 2,
    hard_pool: int = 20,
) -> dict[str, list[DecisionRecord]]:
    if n < 1:
        raise DatasetError(f"n must be positive, got {n}")
    if k < 2:
        raise DatasetError(f"k must be at least 2 (target + one distractor), got {k}")
    if not 0 <= n_hard < k:
        raise DatasetError(f"n_hard must be in [0, k), got n_hard={n_hard}, k={k}")
    if hard_pool < 1:
        raise DatasetError(f"hard_pool must be positive, got {hard_pool}")
    _validate_inputs(videos, tracks)

    rng = np.random.default_rng(seed)
    out: dict[str, list[DecisionRecord]] = {s: [] for s in SPLITS}
    segs = {t: segments(tracks[t].beat_times, tracks[t].beat_strengths, 2) for t in tracks}
    train_tracks = [t for t in sorted(tracks) if split_of(t) == "train"]
    if not train_tracks:
        raise DatasetError("no train-split tracks; cannot fit beat-strength ranks")
    segs = rank_strengths(segs, reference_keys=train_tracks)

    for split in SPLITS:
        vids = sorted(
            v for v in videos
            if split_of(v) == split and len(_usable_caption_indices(videos[v].captions)) >= 2
        )
        trks = [t for t in sorted(tracks) if split_of(t) == split and segs[t]]
        if len(vids) < k:
            raise DatasetError(
                f"split {split!r} has {len(vids)} usable video(s) with >= 2 distinct "
                f"non-trivial captions; need at least k={k}. Lower --k or add data."
            )
        if not trks:
            raise DatasetError(
                f"split {split!r} has no tracks with usable beat segments; "
                "the hash split may be too small"
            )
        # mean caption embedding per video, for hard-distractor mining; split-local only
        means = []
        for v in vids:
            idx = _usable_caption_indices(videos[v].captions)
            means.append(videos[v].caption_embs[idx].astype(np.float32).mean(0))
        mean_emb = _unit(np.stack(means))

        n_split = {"train": int(n * 0.8), "val": int(n * 0.1)}.get(
            split, n - int(n * 0.8) - int(n * 0.1)
        )
        if n_split < 1:
            raise DatasetError(
                f"split {split!r} would get {n_split} records from --n {n}; "
                "increase --n"
            )
        for i in range(n_split):
            t = trks[rng.integers(len(trks))]
            seg = segs[t][rng.integers(len(segs[t]))]
            ti = int(rng.integers(len(vids)))
            target = vids[ti]
            target_idx = _usable_caption_indices(videos[target].captions)
            story_idx, shown_idx = rng.choice(target_idx, 2, replace=False)

            sims = mean_emb @ mean_emb[ti]
            # exclude the target explicitly: a small split can have fewer videos
            # than hard_pool, in which case the -inf sentinel alone is not enough
            near = [j for j in np.argsort(-sims) if j != ti][:hard_pool]
            n_hard_here = min(n_hard, len(near))
            hard = [vids[j] for j in rng.choice(near, n_hard_here, replace=False)]
            rest = [v for v in vids if v != target and v not in hard]
            n_rand = k - 1 - n_hard_here
            if len(rest) < n_rand:
                raise DatasetError(
                    f"split {split!r} cannot build k={k} distinct candidates: "
                    f"{len(rest)} videos left after the target and {n_hard_here} hard "
                    f"distractors, need {n_rand}"
                )
            rand = [rest[j] for j in rng.choice(len(rest), n_rand, replace=False)]

            chosen = [target, *hard, *rand]
            if len(set(chosen)) != k:
                raise DatasetError(f"internal error: candidate pool is not distinct: {chosen}")
            order = rng.permutation(k)
            cands = []
            for j in order:
                v = videos[chosen[j]]
                if j == 0:
                    cap_i = int(shown_idx)
                else:
                    choices = _usable_caption_indices(v.captions)
                    cap_i = int(choices[rng.integers(len(choices))])
                cands.append(Candidate(chosen[j], v.captions[cap_i], v.duration, v.bucket,
                                       v.clip_emb, v.motion, v.motion_fps))
            out[split].append(DecisionRecord(
                record_id=f"{split}-{i:06d}",
                storyboard_text=videos[target].captions[int(story_idx)],
                beat_strength=seg["strength"],
                target_duration=seg["duration"],
                candidates=cands,
                text_emb=videos[target].caption_embs[int(story_idx)].astype(np.float32),
                meta={"split": split, "track": t, "segment_start": seg["start"],
                      "target_video": target, "target_index": int(np.where(order == 0)[0][0]),
                      "videos": [c.clip_id for c in cands]},
            ))

    empty = [s for s in SPLITS if not out[s]]
    if empty:
        raise DatasetError(f"splits {empty} are empty after generation; check --n and the data")
    return out


def load_videos(
    caption_npz: Path,
    clip_videos: Path,
    motion_dir: Path,
    reference_split: str = "train",
) -> VideoCache:
    """Join captions + clip embeddings + motion caches, failing loudly on any gap.

    Dataset-wide normalisation (quantile mapping and motion buckets) is fit on
    `reference_split` only. Videos with fewer than two distinct non-trivial
    captions are excluded and counted; everything else must join exactly.
    """
    cap = _load_captions(caption_npz)
    vemb = load_npz(clip_videos, ("ids", "embs"))
    video_ids = [str(v) for v in vemb["ids"].tolist()]
    if len(video_ids) != len(vemb["embs"]):
        raise DatasetError(
            f"{clip_videos}: {len(video_ids)} video ids but {len(vemb['embs'])} embeddings"
        )
    if vemb["embs"].ndim != 2:
        raise DatasetError(f"{clip_videos}: embs must be 2-D, got shape {vemb['embs'].shape}")
    if len(set(video_ids)) != len(video_ids):
        raise DatasetError(f"{clip_videos}: duplicate video ids would collapse joins")
    vid_emb = dict(zip(video_ids, vemb["embs"]))

    motion_files = find_sources(motion_dir, "*.npz", "motion cache")
    raw: dict[str, np.ndarray] = {}
    meta: dict[str, tuple[float, float]] = {}
    for p in motion_files:
        m = load_npz(p, ("motion", "fps", "duration"))
        if m["motion"].ndim != 1 or m["motion"].size < 2:
            raise DatasetError(
                f"{p}: motion needs at least 2 samples, got shape {m['motion'].shape}"
            )
        fps, dur = float(m["fps"]), float(m["duration"])
        if not np.isfinite(fps) or fps <= 0:
            raise DatasetError(f"{p}: invalid fps={fps!r}")
        if not np.isfinite(dur) or dur <= 0:
            raise DatasetError(f"{p}: invalid duration={dur!r}")
        # Older caches have motion[0] = 0 and no lead padding; padding is idempotent.
        raw[p.stem] = pad_leading(m["motion"])
        meta[p.stem] = (fps, dur)

    caption_ids = set(cap["by_video"])
    motion_ids = set(raw)
    missing_clip = sorted(caption_ids - set(vid_emb))
    missing_motion = sorted(caption_ids - motion_ids)
    if missing_clip or missing_motion:
        raise DatasetError(
            "caption/clip/motion caches are inconsistent: "
            f"{len(missing_clip)} video(s) missing CLIP embeddings (e.g. {missing_clip[:5]}), "
            f"{len(missing_motion)} missing motion caches (e.g. {missing_motion[:5]}). "
            "Re-run the corresponding extractor over the same videos directory."
        )
    extra_motion = sorted(motion_ids - set(vid_emb))
    extra_clip = sorted(set(vid_emb) - motion_ids)
    if extra_motion or extra_clip:
        print(
            f"note: {len(extra_motion)} motion-only and {len(extra_clip)} clip-only ids "
            "are outside the caption set; ignored",
            file=sys.stderr,
        )

    joined = sorted(caption_ids)
    train_ref = [v for v in joined if split_of(v) == reference_split]
    if not train_ref:
        raise DatasetError(
            f"no {reference_split}-split videos among the {len(joined)} caption ids; "
            "cannot fit normalisation without leakage"
        )

    norm = quantile_normalise(raw, reference_keys=train_ref)
    bks = buckets(norm, reference_keys=train_ref)

    captions_all = cap["captions"]
    cap_embs = cap["embs"]
    excluded: dict[str, int] = {}
    data: dict[str, Video] = {}
    for v in joined:
        row = cap["by_video"][v]
        idx = _usable_caption_indices([captions_all[i] for i in row])
        if len(idx) < 2:
            excluded[v] = len(idx)
            continue
        positions = [row[i] for i in idx]
        data[v] = Video(
            captions=[captions_all[i] for i in positions],
            caption_embs=cap_embs[positions],
            clip_emb=vid_emb[v].astype(np.float32),
            motion=norm[v],
            motion_fps=meta[v][0],
            duration=meta[v][1],
            bucket=bks[v],
        )
    if not data:
        raise DatasetError(
            "no video has two distinct non-trivial captions after joining the caches"
        )
    stats = {
        "caption_ids": len(caption_ids),
        "clip_ids": len(video_ids),
        "motion_ids": len(motion_ids),
        "joined_videos": len(data),
        "excluded_fewer_than_two_captions": len(excluded),
        "normalisation_reference": reference_split,
        "normalisation_reference_videos": len(train_ref),
        "motion_only_ids": len(extra_motion),
        "clip_only_ids": len(extra_clip),
    }
    print(
        f"videos: {len(data)} usable, {len(excluded)} excluded for <2 distinct "
        f"non-trivial captions; normalisation fit on {len(train_ref)} {reference_split} videos"
    )
    return VideoCache(data, stats)


def _load_captions(path: Path) -> dict:
    data = load_npz(path, ("video_ids", "captions", "embs"))
    vids = [str(v) for v in data["video_ids"].tolist()]
    captions = [c if isinstance(c, str) else str(c) for c in data["captions"].tolist()]
    if not (len(vids) == len(captions) == len(data["embs"])):
        raise DatasetError(
            f"{path}: {len(vids)} ids, {len(captions)} captions, "
            f"{len(data['embs'])} embeddings; rebuild the caption cache"
        )
    if data["embs"].ndim != 2:
        raise DatasetError(f"{path}: embs must be 2-D, got shape {data['embs'].shape}")
    by_video: dict[str, list[int]] = {}
    for i, v in enumerate(vids):
        if not v.strip():
            raise DatasetError(f"{path}: blank video id at row {i}")
        by_video.setdefault(v, []).append(i)
    return {"video_ids": vids, "captions": captions, "embs": data["embs"],
            "by_video": by_video}


def load_tracks(audio_dir: Path) -> dict[str, Track]:
    files = find_sources(audio_dir, "*.npz", "audio cache")
    out: dict[str, Track] = {}
    bad: list[tuple[Path, str]] = []
    for p in files:
        a = load_npz(p, ("beat_times", "beat_strengths", "duration"))
        times, strengths = a["beat_times"], a["beat_strengths"]
        if times.ndim != 1 or strengths.ndim != 1:
            bad.append((p, "beats/strengths are not 1-D"))
        elif times.size != strengths.size:
            bad.append((p, f"{times.size} beat times but {strengths.size} strengths"))
        elif times.size < MIN_BEATS:
            bad.append((p, f"only {times.size} beats (need >= {MIN_BEATS})"))
        elif not np.all(np.isfinite(times)) or not np.all(np.isfinite(strengths)):
            bad.append((p, "non-finite beat times or strengths"))
        elif not np.isfinite(float(a["duration"])) or float(a["duration"]) <= 0:
            bad.append((p, f"invalid duration={float(a['duration'])!r}"))
        else:
            out[p.stem] = Track(times, strengths)
    if bad:
        detail = "; ".join(f"{p.name}: {why}" for p, why in bad[:5])
        raise DatasetError(
            f"{len(bad)} of {len(files)} audio caches are invalid ({detail}). "
            "Delete them and re-run features.audio_beats."
        )
    if not out:
        raise DatasetError(f"no audio caches under {audio_dir}")
    print(f"tracks: {len(out)}")
    return out


def _atomic_text(path: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    os.close(fd)
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def write(records: dict[str, list[DecisionRecord]], out_dir: Path,
          manifest: dict | None = None) -> None:
    missing = [s for s in SPLITS if s not in records]
    if missing:
        raise DatasetError(f"records are missing splits: {missing}")
    empty = [s for s in SPLITS if not records[s]]
    if empty:
        raise DatasetError(f"refusing to write empty splits: {empty}")
    out_dir.mkdir(parents=True, exist_ok=True)
    for split, recs in records.items():
        RecordStore(recs).to_pickle(out_dir / f"{split}.pkl")
        lines = [
            json.dumps({"record_id": r.record_id, "prompt": build_messages(r.visible_view())})
            + "\n"
            for r in recs
        ]
        _atomic_text(out_dir / f"{split}.jsonl", "".join(lines))
        print(f"{split}: {len(recs)} records")
    doc = {
        **(manifest or {}),
        "format_version": 1,
        "splits": {s: len(records[s]) for s in SPLITS},
        "total_records": sum(len(records[s]) for s in SPLITS),
    }
    _atomic_text(out_dir / "manifest.json", json.dumps(doc, indent=2, sort_keys=True) + "\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--captions", default="features/cache/clip/captions.npz")
    ap.add_argument("--clip-videos", default="features/cache/clip/videos.npz")
    ap.add_argument("--motion", default="features/cache/motion")
    ap.add_argument("--audio", default="features/cache/audio")
    ap.add_argument("--n", type=int, default=3000)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--k", type=int, default=4)
    ap.add_argument("--out", default="data/processed")
    args = ap.parse_args()

    try:
        cache = load_videos(Path(args.captions), Path(args.clip_videos), Path(args.motion))
        tracks = load_tracks(Path(args.audio))
        records = build_records(cache.videos, tracks, args.n, args.seed, k=args.k)
        manifest = {
            "seed": args.seed,
            "requested_n": args.n,
            "k": args.k,
            "inputs": {
                "captions": str(args.captions),
                "clip_videos": str(args.clip_videos),
                "motion": str(args.motion),
                "audio": str(args.audio),
            },
            "video_cache": cache.stats,
        }
        write(records, Path(args.out), manifest)
    except (DatasetError, CacheError) as e:
        print(f"error: {e}", file=sys.stderr)
        raise SystemExit(2) from e


if __name__ == "__main__":
    main()
