"""Synthetic tests for the Phase 2 human-rating workflow."""
from __future__ import annotations

import csv
import io
import json
import threading
import urllib.error
import urllib.request

import pytest

from rater_app.analysis import analyze, load_weights
from rater_app.server import ServerError, make_server
from rater_app.stats import (
    associate,
    krippendorff_alpha_ordinal,
    task_aggregates,
)
from rater_app.storage import (
    DuplicateRatingError,
    Rating,
    RatingDataError,
    RatingError,
    RatingStore,
    load_ratings,
    ratings_to_csv,
    validate_rater_id,
)
from rater_app.tasks import build_tasks, write_tasks
from rewards.combine import COMPONENTS
from rewards.schema import Decision, RecordStore
from tests.fixtures import make_record


def _record(record_id: str = "r0", target: int = 0):
    r = make_record()
    r.record_id = record_id
    r.meta["target_index"] = target
    return r


# --- task generation ----------------------------------------------------------

def test_build_tasks_is_deterministic_and_mixes_sources():
    record = _record("record-A")
    a_public, a_index = build_tasks([record], per_record=3, seed=0)
    b_public, b_index = build_tasks([record], per_record=3, seed=0)
    c_public, c_index = build_tasks([record], per_record=3, seed=1)

    assert [t.task_id for t in a_public] == [t.task_id for t in b_public]
    assert [e.to_dict() for e in a_index] == [e.to_dict() for e in b_index]
    assert [t.to_dict() for t in a_public] == [t.to_dict() for t in b_public]
    assert [t.task_id for t in a_public] != [t.task_id for t in c_public]
    assert {e.source for e in a_index} == {"heuristic", "target", "random"}
    assert len({t.task_id for t in a_public}) == 3


def test_public_task_has_no_private_or_hidden_fields():
    record = _record("SECRET-RECORD-ID")
    public, index = build_tasks([record], per_record=3, seed=0)
    task = public[0].to_dict()
    assert set(task) == {
        "task_id", "storyboard_text", "beat_strength", "target_duration",
        "candidates", "proposal",
    }
    assert set(task["candidates"][0]) == {"index", "caption", "duration", "motion_bucket"}
    assert set(task["proposal"]) == {"clip", "start"}
    text = json.dumps(task).lower()
    for hidden in ("record_id", "source", "clip_emb", "text_emb", "motion_fps", "reward"):
        assert hidden not in text
    assert "SECRET-RECORD-ID" not in text
    assert index[0].record_id == "SECRET-RECORD-ID"


def test_build_tasks_rejects_bad_records_and_options():
    record = _record()
    with pytest.raises(ValueError, match="per_record"):
        build_tasks([record], per_record=0)
    with pytest.raises(ValueError, match="heuristic_step"):
        build_tasks([record], heuristic_step=0)
    with pytest.raises(ValueError, match="no records"):
        build_tasks([])
    record.meta.pop("target_index")
    with pytest.raises(ValueError, match="target_index"):
        build_tasks([record])


def test_write_tasks_keeps_private_index_separate(tmp_path):
    record = _record("SECRET-RECORD-ID")
    public, index = build_tasks([record], per_record=3, seed=0)
    manifest = write_tasks(public, index, tmp_path, seed=0, per_record=3)

    public_text = (tmp_path / "tasks.json").read_text(encoding="utf-8")
    index_text = (tmp_path / "task_index.json").read_text(encoding="utf-8")
    assert "SECRET-RECORD-ID" not in public_text
    assert "SECRET-RECORD-ID" in index_text
    assert "source" not in public_text.lower()
    assert manifest["n_tasks"] == 3
    assert manifest["n_records"] == 1
    assert set(manifest["proposal_sources"]) == {"heuristic", "target", "random"}


# --- rating storage -----------------------------------------------------------

def test_rating_validation_and_store_roundtrip(tmp_path):
    rating = Rating.create("abc123", "rater-01", 4, "  useful  ")
    assert rating.comment == "useful"
    assert validate_rater_id(" rater-01 ") == "rater-01"

    path = tmp_path / "ratings.jsonl"
    store = RatingStore(path)
    store.add(rating)
    assert store.has("rater-01", "abc123")
    with pytest.raises(DuplicateRatingError):
        store.add(rating)

    loaded = load_ratings(path)
    assert loaded.ratings == [rating]
    assert loaded.ok
    assert not loaded.missing

    csv_text = ratings_to_csv(loaded.ratings)
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert rows[0]["rater_id"] == "rater-01"
    assert rows[0]["rating"] == "4"

    export = tmp_path / "ratings.csv"
    store.export_csv(export)
    assert export.read_text(encoding="utf-8").splitlines()[0].startswith("task_id,rater_id")


@pytest.mark.parametrize("rater", ["", "has space", "-starts-with-dash", "x" * 65])
def test_invalid_rater_ids_are_rejected(rater):
    with pytest.raises(RatingError):
        validate_rater_id(rater)


@pytest.mark.parametrize("rating", [0, 6, True, 4.5, "4", None])
def test_invalid_ratings_are_rejected(rating):
    with pytest.raises(RatingError):
        Rating.create("task1", "rater-01", rating)


def test_invalid_comment_and_task_id_are_rejected():
    with pytest.raises(RatingError, match="comment"):
        Rating.create("task1", "rater-01", 4, "x" * 1001)
    with pytest.raises(RatingError, match="task_id"):
        Rating.create("bad task id", "rater-01", 4)


def test_load_ratings_reports_bad_and_duplicate_rows(tmp_path):
    path = tmp_path / "ratings.jsonl"
    good = {"task_id": "task1", "rater_id": "rater-01", "rating": 4,
            "comment": "", "created_at": "2026-01-01T00:00:00+00:00"}
    path.write_text(
        json.dumps(good) + "\n"
        + "{not json}\n"
        + json.dumps({**good, "rater_id": "rater-02", "rating": 9}) + "\n"
        + json.dumps({**good, "rating": 5}) + "\n",
        encoding="utf-8",
    )
    loaded = load_ratings(path)
    assert len(loaded.ratings) == 1
    assert len(loaded.invalid) == 2
    assert len(loaded.duplicates) == 1
    assert "line 2" in loaded.invalid[0]
    assert "line 3" in loaded.invalid[1]
    assert "line 4" in loaded.duplicates[0]
    with pytest.raises(RatingDataError):
        load_ratings(path, strict=True)


def test_missing_ratings_file_is_not_an_error(tmp_path):
    loaded = load_ratings(tmp_path / "missing.jsonl")
    assert loaded.ratings == []
    assert loaded.missing
    assert loaded.ok


# --- agreement and association ------------------------------------------------

def test_krippendorff_alpha_perfect_agreement():
    result = krippendorff_alpha_ordinal([
        {"a": 1, "b": 1},
        {"a": 2, "b": 2},
        {"a": 3, "b": 3},
    ])
    assert result.status == "ok"
    assert result.alpha == pytest.approx(1.0)
    assert result.n_units == 3
    assert result.n_ratings == 6


def test_krippendorff_alpha_unavailable_cases():
    assert krippendorff_alpha_ordinal([]).alpha is None
    assert krippendorff_alpha_ordinal([{"a": 1, "b": 1}]).alpha is None
    same = [{"a": 3, "b": 3} for _ in range(3)]
    result = krippendorff_alpha_ordinal(same)
    assert result.alpha is None
    assert "identical" in result.status


def test_krippendorff_alpha_rejects_out_of_range_ratings():
    with pytest.raises(RatingError):
        krippendorff_alpha_ordinal([{"a": 1, "b": 9}, {"a": 2, "b": 2}])


def test_associate_reports_unavailable_instead_of_faking():
    assert associate([1, 2], [1, 2]).status.startswith("unavailable")
    assert associate([1, 1, 1], [1, 2, 3]).status.startswith("unavailable")
    assert associate([1, 2, 3], [2, 2, 2]).status.startswith("unavailable")
    ok = associate([1, 2, 3, 4], [1, 2, 3, 4])
    assert ok.status == "ok"
    assert ok.spearman == pytest.approx(1.0)
    assert ok.pearson == pytest.approx(1.0)


def test_task_aggregates_mean_and_counts():
    ratings = [
        Rating.create("t1", "rater-01", 2),
        Rating.create("t1", "rater-02", 4),
        Rating.create("t2", "rater-01", 5),
    ]
    aggregates = task_aggregates(ratings)
    assert aggregates["t1"].mean == pytest.approx(3.0)
    assert aggregates["t1"].n == 2
    assert aggregates["t2"].mean == pytest.approx(5.0)


# --- analysis -----------------------------------------------------------------

def _analysis_inputs(tmp_path, n_records=4):
    records = [
        _record(f"r{i}", target=i % 4)
        for i in range(n_records)
    ]
    store = RecordStore(records)
    records_path = tmp_path / "records.pkl"
    store.to_pickle(records_path)

    public, index = build_tasks(records, per_record=3, seed=0)
    write_tasks(public, index, tmp_path, seed=0, per_record=3)
    weights = load_weights("configs/rewards.yaml")

    scored = []
    for entry in index:
        record = store[entry.record_id]
        decision = Decision(entry.clip, entry.start)
        scores = {name: float(fn(decision, record)) for name, fn in COMPONENTS.items()}
        scores["total"] = sum(weights[name] * scores[name] for name in weights if name in scores)
        scored.append((entry.task_id, scores))

    ordered = sorted(scored, key=lambda item: item[1]["semantic"])
    rating_for = {
        task_id: 1 + min(4, int(rank * 5 / len(ordered)))
        for rank, (task_id, _) in enumerate(ordered)
    }

    ratings_path = tmp_path / "ratings.jsonl"
    rating_store = RatingStore(ratings_path)
    for rater in ("rater-01", "rater-02"):
        for task_id, rating in rating_for.items():
            rating_store.add(Rating.create(task_id, rater, rating))

    return {
        "tasks": tmp_path / "tasks.json",
        "index": tmp_path / "task_index.json",
        "ratings": ratings_path,
        "records": records_path,
        "weights": "configs/rewards.yaml",
        "rating_for": rating_for,
    }


def test_analysis_computes_alpha_associations_and_provisional_labels(tmp_path):
    paths = _analysis_inputs(tmp_path)
    report = analyze(
        paths["tasks"], paths["index"], paths["ratings"], paths["records"], paths["weights"]
    )

    assert report["status"] == "ok"
    assert report["weights_provisional"] is True
    assert "incomplete" in report["rq1_status"]
    assert report["counts"]["raters"] == 2
    assert report["counts"]["ratings_valid"] == 2 * len(paths["rating_for"])
    assert report["counts"]["tasks_used_for_association"] == len(paths["rating_for"])
    assert report["agreement"]["status"] == "ok"
    assert report["agreement"]["alpha"] == pytest.approx(1.0)
    assert report["associations"]["semantic"]["status"] == "ok"
    assert report["associations"]["semantic"]["n"] == len(paths["rating_for"])
    assert report["associations"]["semantic"]["spearman"] > 0.7
    assert report["associations"]["format"]["status"].startswith("unavailable")
    assert report["missing"]["tasks_without_ratings"]["count"] == 0


def test_analysis_reports_missing_invalid_and_unknown_rows(tmp_path):
    record = _record("r0")
    store = RecordStore([record])
    records_path = tmp_path / "records.pkl"
    store.to_pickle(records_path)
    public, index = build_tasks([record], per_record=3, seed=0)
    write_tasks(public, index, tmp_path, seed=0, per_record=3)
    task_ids = [t.task_id for t in public]

    good = {
        "task_id": task_ids[0], "rater_id": "rater-01", "rating": 4,
        "comment": "", "created_at": "2026-01-01T00:00:00+00:00",
    }
    ratings_path = tmp_path / "ratings.jsonl"
    ratings_path.write_text(
        json.dumps(good) + "\n"
        + "{not json}\n"
        + json.dumps({**good, "rater_id": "rater-02", "rating": 9}) + "\n"
        + json.dumps({**good, "rating": 5}) + "\n"
        + json.dumps({**good, "task_id": "unknown-task", "rater_id": "rater-03", "rating": 3}) + "\n",
        encoding="utf-8",
    )

    report = analyze(
        tmp_path / "tasks.json", tmp_path / "task_index.json", ratings_path,
        records_path, "configs/rewards.yaml",
    )
    assert report["status"] == "insufficient_data"
    assert report["counts"]["rating_rows_invalid"] == 2
    assert report["counts"]["rating_rows_duplicate"] == 1
    assert report["missing"]["ratings_unknown_task"]["count"] == 1
    assert report["missing"]["tasks_without_ratings"]["count"] == 2
    assert report["agreement"]["alpha"] is None
    assert report["associations"]["semantic"]["status"].startswith("unavailable")


# --- local HTTP server --------------------------------------------------------

def _request(url, *, data=None, method=None):
    headers = {"Content-Type": "application/json"} if data is not None else {}
    body = None if data is None else json.dumps(data).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=10) as response:
        return response.status, response.read()


def test_local_server_roundtrip_and_hidden_field_exclusion(tmp_path):
    record = _record("SECRET-RECORD-ID")
    public, index = build_tasks([record], per_record=3, seed=0)
    write_tasks(public, index, tmp_path, seed=0, per_record=3)
    ratings_path = tmp_path / "ratings.jsonl"

    server = make_server(tmp_path / "tasks.json", ratings_path, port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        status, raw = _request(base + "/api/health")
        assert status == 200
        assert json.loads(raw)["tasks"] == 3

        status, raw = _request(base + "/api/tasks")
        payload = json.loads(raw)
        text = raw.decode("utf-8")
        assert status == 200
        assert len(payload["tasks"]) == 3
        assert "SECRET-RECORD-ID" not in text
        assert "record_id" not in text
        assert "source" not in text

        status, raw = _request(base + "/")
        assert status == 200
        assert b"human rating" in raw

        task_id = payload["tasks"][0]["task_id"]
        status, raw = _request(
            base + "/api/ratings",
            data={"task_id": task_id, "rater_id": "rater-01", "rating": 4, "comment": "ok"},
            method="POST",
        )
        assert status == 201
        assert json.loads(raw)["rating"]["rating"] == 4

        with pytest.raises(urllib.error.HTTPError) as duplicate:
            _request(
                base + "/api/ratings",
                data={"task_id": task_id, "rater_id": "rater-01", "rating": 5},
                method="POST",
            )
        assert duplicate.value.code == 409

        with pytest.raises(urllib.error.HTTPError) as invalid:
            _request(
                base + "/api/ratings",
                data={"task_id": task_id, "rater_id": "rater-02", "rating": 0},
                method="POST",
            )
        assert invalid.value.code == 400

        with pytest.raises(urllib.error.HTTPError) as unknown:
            _request(
                base + "/api/ratings",
                data={"task_id": "unknown-task", "rater_id": "rater-02", "rating": 3},
                method="POST",
            )
        assert unknown.value.code == 400

        status, raw = _request(base + "/api/ratings?rater_id=rater-01")
        saved = json.loads(raw)
        assert status == 200
        assert len(saved["ratings"]) == 1
        assert saved["ratings"][0]["task_id"] == task_id

        status, raw = _request(base + "/api/export.csv")
        assert status == 200
        assert task_id.encode() in raw
        assert raw.decode("utf-8").startswith("task_id,rater_id,rating,comment,created_at")
    finally:
        server.shutdown()
        thread.join(timeout=10)
        server.server_close()

    loaded = load_ratings(ratings_path)
    assert len(loaded.ratings) == 1
    assert loaded.ratings[0].rater_id == "rater-01"


def test_server_refuses_remote_bind_without_explicit_flag(tmp_path):
    public, index = build_tasks([_record()], per_record=1, seed=0)
    write_tasks(public, index, tmp_path)
    with pytest.raises(ServerError, match="non-loopback"):
        make_server(tmp_path / "tasks.json", tmp_path / "ratings.jsonl", host="0.0.0.0")


def test_server_rejects_hidden_fields_in_tasks_file(tmp_path):
    public, index = build_tasks([_record()], per_record=1, seed=0)
    write_tasks(public, index, tmp_path)
    doc = json.loads((tmp_path / "tasks.json").read_text(encoding="utf-8"))
    doc["tasks"][0]["record_id"] = "SECRET-RECORD-ID"
    (tmp_path / "tasks.json").write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ServerError, match="unexpected key"):
        make_server(tmp_path / "tasks.json", tmp_path / "ratings.jsonl", port=0)
