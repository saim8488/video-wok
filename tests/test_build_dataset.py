import numpy as np
import pytest

from prompts.build_dataset import SPLITS, Track, Video, build_records, split_of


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
