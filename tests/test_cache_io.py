"""Cache validation, atomic writes and failure reporting."""
import numpy as np
import pytest

from features.cache_io import (
    CacheError,
    find_sources,
    load_npz,
    report,
    require_dir,
    require_nonempty_ids,
    save_npz_atomic,
)


def test_require_dir_reports_the_path(tmp_path):
    with pytest.raises(CacheError, match="missing"):
        require_dir(tmp_path / "missing", "video")
    f = tmp_path / "file.txt"
    f.write_text("x")
    with pytest.raises(CacheError, match="not a directory"):
        require_dir(f, "video")


def test_find_sources_rejects_empty_and_duplicate_stems(tmp_path):
    with pytest.raises(CacheError, match="no audio files"):
        find_sources(tmp_path, "*.mp3", "audio")
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    (tmp_path / "a" / "track.npz").write_bytes(b"x")
    (tmp_path / "b" / "track.npz").write_bytes(b"x")
    with pytest.raises(CacheError, match="duplicate audio ids"):
        find_sources(tmp_path, "*.npz", "audio")


def test_load_npz_rejects_missing_wrong_schema_and_corrupt(tmp_path):
    with pytest.raises(CacheError, match="not found"):
        load_npz(tmp_path / "none.npz", ("motion",))
    good = tmp_path / "good.npz"
    save_npz_atomic(good, motion=np.zeros(3))
    with pytest.raises(CacheError, match="missing keys"):
        load_npz(good, ("motion", "fps"))
    bad = tmp_path / "bad.npz"
    bad.write_bytes(b"not a zip")
    with pytest.raises(CacheError, match="unreadable"):
        load_npz(bad, ("motion",))
    assert set(load_npz(good, ("motion",))) == {"motion"}


def test_save_npz_atomic_roundtrip_leaves_no_temp_files(tmp_path):
    out = tmp_path / "nested" / "cache.npz"
    save_npz_atomic(out, a=np.arange(3), b=np.ones(2, dtype=np.float32))
    assert out.exists()
    loaded = load_npz(out, ("a", "b"))
    assert np.array_equal(loaded["a"], np.arange(3))
    assert loaded["b"].dtype == np.float32
    assert [p.name for p in out.parent.iterdir()] == ["cache.npz"]


def test_require_nonempty_ids():
    require_nonempty_ids(["a", "b"], "videos")
    with pytest.raises(CacheError, match="empty"):
        require_nonempty_ids([], "videos")
    with pytest.raises(CacheError, match="blank"):
        require_nonempty_ids(["a", "  "], "videos")


def test_report_exit_codes(tmp_path):
    assert report("motion", tmp_path, 3, 1, []) == 0
    failures = [(tmp_path / "x.mp4", ValueError("bad"))]
    assert report("motion", tmp_path, 3, 1, failures) == 2
    assert report("motion", tmp_path, 3, 1, failures, max_failures=1) == 0
    assert report("motion", tmp_path, 3, 1, failures, max_failures=0) == 2
