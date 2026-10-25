"""Feature extractors on synthetic media: a click track and a moving square."""
import cv2
import numpy as np
import pytest
import soundfile as sf

from features.audio_beats import beats_and_strengths, segments
from features.motion import buckets, motion_curve, normalise


@pytest.fixture
def click_track(tmp_path):
    import librosa

    sr = 22050
    times = np.arange(0.5, 10.0, 0.5)  # 120 BPM
    y = librosa.clicks(times=times, sr=sr, length=sr * 10)
    path = tmp_path / "clicks.wav"
    sf.write(path, y, sr)
    return path


def test_beats_found_at_120_bpm(click_track):
    times, strengths, dur = beats_and_strengths(click_track)
    assert dur == pytest.approx(10.0, abs=0.05)
    assert len(times) >= 10
    assert np.median(np.diff(times)) == pytest.approx(0.5, abs=0.05)
    assert strengths.min() >= 0


def test_segments_cover_consecutive_beats():
    segs = segments(np.array([0.0, 0.5, 1.0, 1.5, 2.0]), np.array([1, 0.2, 0.8, 0.3, 0.5]), 2)
    assert segs == [
        {"start": 0.0, "duration": 1.0, "strength": 1.0},
        {"start": 1.0, "duration": 1.0, "strength": 0.8},
    ]


@pytest.fixture
def square_video(tmp_path):
    """2 s static, then 2 s of a square moving fast. 24 fps."""
    path = tmp_path / "sq.mp4"
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 24, (128, 128))
    for i in range(96):
        frame = np.zeros((128, 128, 3), np.uint8)
        x = 10 if i < 48 else 10 + ((i - 48) * 8) % 100
        frame[40:80, x : x + 20] = 255
        w.write(frame)
    w.release()
    return path


def test_motion_is_zero_then_high(square_video):
    curve, fps, dur = motion_curve(square_video, sample_fps=8)
    assert fps == pytest.approx(8.0)
    assert dur == pytest.approx(4.0, abs=0.1)
    half = len(curve) // 2
    assert curve[0] == curve[1]
    assert curve[1:half - 1].max() < 0.5
    assert curve[half + 1 :].mean() > 2.0


def test_normalise_and_buckets():
    curves = {"a": np.full(10, 1.0), "b": np.full(10, 5.0), "c": np.full(10, 10.0)}
    norm, scale = normalise(curves)
    assert all(v.max() <= 1.0 for v in norm.values())
    assert buckets(norm) == {"a": "low", "b": "medium", "c": "high"}


def test_quantile_normalise_spreads_skewed_motion():
    from features.motion import quantile_normalise

    rng = np.random.default_rng(0)
    curves = {f"v{i}": rng.exponential(0.05, 50) for i in range(20)}  # mostly near zero
    q = quantile_normalise(curves)
    allq = np.concatenate(list(q.values()))
    assert 0 < allq.min() and allq.max() < 1
    assert np.median(allq) == pytest.approx(0.5, abs=0.02)
    # monotonic within a curve
    c = curves["v0"]
    assert np.all(np.argsort(c, kind="stable") == np.argsort(q["v0"], kind="stable"))
