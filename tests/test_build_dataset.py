import json

import numpy as np
import pytest

from features.cache_io import save_npz_atomic
from prompts.build_dataset import (
    DatasetError,
    SPLITS,
    Track,
    Video,
    build_records,
    is_non_trivial_caption,
    load_videos,
    rank_strengths,
    split_of,
    write,
)
from rewards.schema import RecordStore
from tests.fixtures import make_record


def synthetic():
    rng = np.random.default_rng(1)
    videos = {}
    for i in range(200):
        embs = rng.normal(size=(3, 16)).astype(np.float16)
        videos[f"video{i}"] = Video([f"v{i} caption {j}" for j in range(3)], embs, rng.normal(size=16),
                                    rng.random(80), 8.0, 10.0, "medium")
    beats = np.arange(0, 30, 0.5)
    tracks = {f"{i:06d}": Track(beats, rng.random(beats.size)) for i in range(60)}
    return videos, tracks


@pytest.fixture(scope="module")
def records():
    return build_records(*synthetic(), n=300, seed=0)


def test_split_sizes(records):
    assert [len(records[s]) for s in SPLITS] == [240, 30, 30]


def test_no_video_or_track_crosses_splits(records):
    for split in SPLITS:
        for r in records[split]:
            assert split_of(r.meta["track"]) == split
            assert all(split_of(v) == split for v in r.meta["videos"])


def test_candidates_are_distinct_and_target_is_present(records):
    for r in records["train"]:
        vids = r.meta["videos"]
        assert len(vids) == 4 and len(set(vids)) == 4
        assert vids[r.meta["target_index"]] == r.meta["target_video"]


def test_target_shown_with_different_caption_than_storyboard(records):
    for r in records["train"]:
        assert r.candidates[r.meta["target_index"]].caption != r.storyboard_text


def test_target_position_is_shuffled(records):
    assert {r.meta["target_index"] for r in records["train"]} == {0, 1, 2, 3}


def test_deterministic_for_seed(records):
    again = build_records(*synthetic(), n=300, seed=0)
    assert [r.meta for r in again["val"]] == [r.meta for r in records["val"]]


def test_rank_strengths_is_uniform_and_order_preserving():
    from prompts.build_dataset import rank_strengths

    segs = {"a": [{"start": 0, "duration": 1, "strength": 0.9}, {"start": 1, "duration": 1, "strength": 0.95}],
            "b": [{"start": 0, "duration": 1, "strength": 0.8}, {"start": 1, "duration": 1, "strength": 1.0}]}
    ranked = rank_strengths(segs)
    assert [s["strength"] for s in ranked["b"]] == [0.125, 0.875]
    assert [s["strength"] for s in ranked["a"]] == [0.375, 0.625]
    assert ranked["a"][0]["start"] == 0  # other fields kept


def test_rank_strengths_gives_ties_the_middle_rank():
    from prompts.build_dataset import rank_strengths

    segs = {"a": [{"strength": 1.0}, {"strength": 1.0}, {"strength": 1.0}, {"strength": 0.1}]}
    assert [s["strength"] for s in rank_strengths(segs)["a"]] == [0.625, 0.625, 0.625, 0.125]


# --- validation and leakage-free normalisation --------------------------------

def test_non_trivial_caption_filter():
    assert not is_non_trivial_caption("")
    assert not is_non_trivial_caption("   ")
    assert not is_non_trivial_caption("a car")
    assert not is_non_trivial_caption(None)
    assert is_non_trivial_caption("a red car drives away")


def test_rank_strengths_fits_on_reference_tracks_only():
    train = {"t0": [{"strength": 0.5}, {"strength": 1.0}]}
    val_a = {"v0": [{"strength": 0.1}, {"strength": 10.0}]}
    val_b = {"v0": [{"strength": 100.0}, {"strength": 1000.0}]}
    a = rank_strengths({**train, **val_a}, reference_keys=["t0"])
    b = rank_strengths({**train, **val_b}, reference_keys=["t0"])
    assert a["t0"] == b["t0"]
    assert a["v0"][0]["strength"] < a["t0"][0]["strength"]  # ranked against train only
    with pytest.raises(DatasetError, match="selects no tracks"):
        rank_strengths(train, reference_keys=["missing"])


def test_build_records_rejects_invalid_arguments():
    videos, tracks = synthetic()
    with pytest.raises(DatasetError, match="n must be positive"):
        build_records(videos, tracks, n=0)
    with pytest.raises(DatasetError, match="k must be at least 2"):
        build_records(videos, tracks, n=10, k=1)
    with pytest.raises(DatasetError, match="n_hard"):
        build_records(videos, tracks, n=10, k=4, n_hard=4)
    with pytest.raises(DatasetError, match="hard_pool"):
        build_records(videos, tracks, n=10, hard_pool=0)


def _tiny(prefix: str, split: str, count: int) -> dict[str, Video]:
    """`count` videos whose hash split is `split`, each with 2 usable captions."""
    out = {}
    i = 0
    while len(out) < count:
        vid = f"{prefix}{i}"
        i += 1
        if split_of(vid) != split:
            continue
        embs = np.eye(2, dtype=np.float32)
        out[vid] = Video([f"{vid} caption one", f"{vid} caption two"], embs,
                         np.array([1.0, 0.0], dtype=np.float32), np.linspace(0.1, 1.0, 10),
                         8.0, 2.0, "medium")
    return out


def test_build_records_raises_when_a_split_is_empty():
    videos = _tiny("train-video-", "train", 4)
    tid = next(f"train-track-{i}" for i in range(1000) if split_of(f"train-track-{i}") == "train")
    tracks = {tid: Track(np.arange(0, 10, 0.5), np.linspace(0.1, 1.0, 20))}
    with pytest.raises(DatasetError, match="split 'val'"):
        build_records(videos, tracks, n=10, seed=0)


def test_build_records_raises_when_not_enough_videos_for_k():
    videos = _tiny("train-video-", "train", 4)
    tid = next(f"train-track-{i}" for i in range(1000) if split_of(f"train-track-{i}") == "train")
    tracks = {tid: Track(np.arange(0, 10, 0.5), np.linspace(0.1, 1.0, 20))}
    with pytest.raises(DatasetError, match="need at least k=5"):
        build_records(videos, tracks, n=10, k=5)


def test_build_records_rejects_inconsistent_embeddings():
    videos = _tiny("train-video-", "train", 4)
    first = next(iter(videos))
    videos[first].caption_embs = videos[first].caption_embs[:1]
    tid = next(f"train-track-{i}" for i in range(1000) if split_of(f"train-track-{i}") == "train")
    tracks = {tid: Track(np.arange(0, 10, 0.5), np.linspace(0.1, 1.0, 20))}
    with pytest.raises(DatasetError, match="captions but 1 caption embeddings"):
        build_records(videos, tracks, n=10)


# --- cache joining ------------------------------------------------------------

def _write_caches(tmp_path, ids, caption_map, skip_motion=(), skip_clip=()):
    rng = np.random.default_rng(7)
    flat_vids, flat_caps, flat_embs = [], [], []
    for vid in ids:
        for text in caption_map[vid]:
            flat_vids.append(vid)
            flat_caps.append(text)
            e = rng.normal(size=8).astype(np.float16)
            flat_embs.append(e / np.linalg.norm(e))
    cap_path = tmp_path / "captions.npz"
    save_npz_atomic(cap_path, video_ids=np.array(flat_vids), captions=np.array(flat_caps),
                    embs=np.stack(flat_embs))

    clip_ids = [v for v in ids if v not in skip_clip]
    clip_embs = rng.normal(size=(len(clip_ids), 8)).astype(np.float16)
    clip_embs /= np.linalg.norm(clip_embs, axis=1, keepdims=True)
    clip_path = tmp_path / "videos.npz"
    save_npz_atomic(clip_path, ids=np.array(clip_ids), embs=clip_embs)

    motion_dir = tmp_path / "motion"
    for vid in ids:
        if vid in skip_motion:
            continue
        save_npz_atomic(motion_dir / f"{vid}.npz", motion=np.linspace(0.1, 1.0, 10),
                        fps=8.0, duration=1.25)
    return cap_path, clip_path, motion_dir


def _ids_with_both_splits(count=12):
    train = _tiny("cache-video-t", "train", 2)
    val = _tiny("cache-video-v", "val", 1)
    rest = _tiny("cache-video-x", "train", count - 3)
    ids = sorted([*train, *val, *rest])
    cap_map = {v: [f"{v} caption one", f"{v} caption two"] for v in ids}
    return ids, cap_map


def test_load_videos_joins_caches_and_reports_stats(tmp_path):
    ids, cap_map = _ids_with_both_splits()
    cap, clip, motion = _write_caches(tmp_path, ids, cap_map)
    cache = load_videos(cap, clip, motion)
    assert sorted(cache.videos) == sorted(ids)
    assert cache.stats["joined_videos"] == len(ids)
    assert cache.stats["excluded_fewer_than_two_captions"] == 0
    assert cache.stats["normalisation_reference_videos"] >= 1
    for v in cache.videos.values():
        assert v.bucket in {"low", "medium", "high"}
        assert 0 <= v.motion.min() < v.motion.max() <= 1


def test_load_videos_reports_missing_motion_not_silent_drop(tmp_path):
    ids, cap_map = _ids_with_both_splits()
    missing = ids[3]
    cap, clip, motion = _write_caches(tmp_path, ids, cap_map, skip_motion={missing})
    with pytest.raises(DatasetError, match="missing motion caches") as e:
        load_videos(cap, clip, motion)
    assert missing in str(e.value)


def test_load_videos_reports_missing_clip_embedding(tmp_path):
    ids, cap_map = _ids_with_both_splits()
    missing = ids[2]
    cap, clip, motion = _write_caches(tmp_path, ids, cap_map, skip_clip={missing})
    with pytest.raises(DatasetError, match="missing CLIP embeddings") as e:
        load_videos(cap, clip, motion)
    assert missing in str(e.value)


def test_load_videos_counts_single_caption_videos(tmp_path):
    ids, cap_map = _ids_with_both_splits()
    cap_map[ids[0]] = ["only one caption here"]
    cap, clip, motion = _write_caches(tmp_path, ids, cap_map)
    cache = load_videos(cap, clip, motion)
    assert cache.stats["excluded_fewer_than_two_captions"] == 1
    assert ids[0] not in cache.videos


def test_load_videos_normalisation_ignores_held_out_motion(tmp_path):
    ids, cap_map = _ids_with_both_splits()
    cap, clip, motion = _write_caches(tmp_path, ids, cap_map)
    first = load_videos(cap, clip, motion)
    val_id = next(v for v in ids if split_of(v) == "val")
    save_npz_atomic(motion / f"{val_id}.npz", motion=np.full(10, 1e6), fps=8.0, duration=1.25)
    second = load_videos(cap, clip, motion)
    for vid in ids:
        if split_of(vid) == "train":
            assert np.array_equal(first.videos[vid].motion, second.videos[vid].motion)
    assert np.all(second.videos[val_id].motion > 0)


def test_load_tracks_rejects_inconsistent_cache(tmp_path):
    from prompts.build_dataset import load_tracks

    save_npz_atomic(tmp_path / "ok.npz", beat_times=np.arange(4.0), beat_strengths=np.ones(4),
                    duration=2.0)
    assert set(load_tracks(tmp_path)) == {"ok"}
    save_npz_atomic(tmp_path / "bad.npz", beat_times=np.arange(4.0),
                    beat_strengths=np.ones(3), duration=2.0)
    with pytest.raises(DatasetError, match="bad.npz"):
        load_tracks(tmp_path)


# --- writing and manifest -----------------------------------------------------

def test_write_is_atomic_and_writes_manifest(tmp_path):
    r = make_record()
    records = {split: [r] for split in SPLITS}
    write(records, tmp_path, {"seed": 0, "requested_n": 3, "k": 4})
    assert {p.name for p in tmp_path.iterdir()} == {
        "manifest.json", "train.pkl", "train.jsonl",
        "val.pkl", "val.jsonl", "test.pkl", "test.jsonl",
    }
    manifest = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["format_version"] == 1
    assert manifest["splits"] == {"train": 1, "val": 1, "test": 1}
    assert manifest["total_records"] == 3
    assert manifest["seed"] == 0
    assert len(RecordStore.from_pickle(tmp_path / "train.pkl")) == 1
    line = json.loads((tmp_path / "train.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert line["record_id"] == r.record_id
    prompt = json.dumps(line["prompt"])
    assert "clip_emb" not in prompt and "motion_fps" not in prompt


def test_write_refuses_empty_split(tmp_path):
    r = make_record()
    with pytest.raises(DatasetError, match="empty splits"):
        write({"train": [r], "val": [], "test": [r]}, tmp_path)
