"""Synthetic tests for the policy-prediction exporter.

No model is loaded: generation is injected, so these tests prove the export
contract and JSONL shape, not a policy's behaviour.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from eval.predictions import PredictionError, load_predictions
from prompts.build_dataset import write as write_dataset
from tests.fixtures import make_record
from train.config import load_config
from train.predict import (
    PredictError,
    export,
    main,
    predict_records,
    write_predictions,
)

ROOT = Path(__file__).resolve().parents[1]
TRAIN_CONFIG = ROOT / "configs" / "train.yaml"
REWARDS = ROOT / "configs" / "rewards.yaml"


def _record(record_id: str):
    record = make_record()
    record.record_id = record_id
    record.meta["target_index"] = 0
    return record


def _completion() -> str:
    return json.dumps({"clip": 0, "start": 0.0})


def _processed(tmp_path: Path) -> Path:
    out = tmp_path / "processed"
    write_dataset(
        {
            "train": [_record("tr0")],
            "val": [_record("va0"), _record("va1")],
            "test": [_record("te0")],
        },
        out,
        {"seed": 0, "requested_n": 4, "k": 4},
    )
    return out


def _config(tmp_path: Path, processed: Path) -> Path:
    doc = yaml.safe_load(TRAIN_CONFIG.read_text(encoding="utf-8"))
    doc["data"]["processed_dir"] = processed.as_posix()
    doc["data"]["max_records"] = None
    doc["rewards"]["config"] = REWARDS.resolve().as_posix()
    doc["grpo"]["output_dir"] = (tmp_path / "runs" / "grpo").as_posix()
    doc["sft"]["output_dir"] = (tmp_path / "runs" / "sft").as_posix()
    path = tmp_path / "train.yaml"
    path.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    return path


# --- per-record export ------------------------------------------------------

def test_predict_records_writes_one_row_per_record():
    records = [_record("a"), _record("b")]
    seen = []

    def generate(record):
        seen.append(record.record_id)
        return " " + _completion() + " "

    rows = predict_records(records, generate, source=" policy ", model=" base ")
    assert seen == ["a", "b"]
    assert [row["record_id"] for row in rows] == ["a", "b"]
    assert all(row["completion"] == " " + _completion() + " " for row in rows)
    assert all(row["source"] == "policy" for row in rows)
    assert all(row["model"] == "base" for row in rows)
    assert all(isinstance(row["latency_s"], float) and row["latency_s"] >= 0 for row in rows)


def test_predict_records_respects_limit():
    records = [_record("a"), _record("b")]
    rows = predict_records(records, lambda record: _completion(), source="p", model="m", limit=1)
    assert [row["record_id"] for row in rows] == ["a"]


@pytest.mark.parametrize(
    "kwargs, message",
    [
        ({"records": [], "generate": lambda r: "x"}, "no records"),
        ({"records": [_record("a"), _record("a")], "generate": lambda r: "x"}, "duplicates"),
        ({"records": [_record("a")], "generate": lambda r: ""}, "empty or non-string"),
        ({"records": [_record("a")], "generate": lambda r: 3}, "empty or non-string"),
        ({"records": [_record("a")], "generate": lambda r: "x", "limit": 0}, "limit"),
        ({"records": [_record("a")], "generate": lambda r: "x", "limit": True}, "limit"),
        ({"records": [_record("a")], "generate": lambda r: "x", "limit": 2}, "exceeds"),
    ],
)
def test_predict_records_rejects_invalid_inputs(kwargs, message):
    arguments = {"source": "p", "model": "m", **kwargs}
    with pytest.raises(PredictError, match=message):
        predict_records(arguments.pop("records"), arguments.pop("generate"), **arguments)


def test_predict_records_rejects_non_callable_and_bad_labels():
    with pytest.raises(PredictError, match="callable"):
        predict_records([_record("a")], None, source="p", model="m")
    with pytest.raises(PredictError, match="source"):
        predict_records([_record("a")], lambda r: "x", source=" ", model="m")
    with pytest.raises(PredictError, match="model"):
        predict_records([_record("a")], lambda r: "x", source="p", model="")


def test_predict_records_wraps_generator_failure():
    def broken(record):
        raise RuntimeError("generation exploded")

    with pytest.raises(PredictError, match="a.*generation exploded"):
        predict_records([_record("a")], broken, source="p", model="m")


# --- files and manifest -----------------------------------------------------

def test_write_predictions_roundtrips_and_writes_manifest(tmp_path):
    rows = predict_records(
        [_record("a"), _record("b")],
        lambda record: _completion(),
        source="policy",
        model="qwen+adapter",
    )
    path = tmp_path / "predictions.jsonl"
    manifest = write_predictions(path, rows, {"split": "val", "seed": 0})

    loaded = load_predictions(path)
    assert [row["record_id"] for row in loaded] == ["a", "b"]
    assert manifest["records"] == 2
    assert manifest["split"] == "val"
    assert manifest["predictions"] == "predictions.jsonl"
    assert manifest["latencies"]["n"] == 2
    assert "not a training result" in manifest["note"]

    sidecar = tmp_path / "predictions.manifest.json"
    assert sidecar.exists()
    assert json.loads(sidecar.read_text(encoding="utf-8")) == manifest


def test_write_predictions_refuses_empty_rows(tmp_path):
    with pytest.raises(PredictionError, match="empty"):
        write_predictions(tmp_path / "p.jsonl", [], {})


# --- export wiring (loader injected) ---------------------------------------

def test_export_uses_injected_loader_and_writes_predictions(tmp_path, monkeypatch):
    processed = _processed(tmp_path)
    config_path = _config(tmp_path, processed)
    cfg = load_config(config_path)
    records = [_record("va0"), _record("va1")]

    monkeypatch.setattr(
        "train.predict.make_generator",
        lambda *args, **kwargs: (lambda record: _completion()),
    )
    out = tmp_path / "val_predictions.jsonl"
    manifest = export(
        cfg,
        "val",
        records,
        config_path=config_path,
        adapter=None,
        out=out,
        limit=None,
        max_new_tokens=16,
        temperature=None,
        top_p=0.95,
        seed=0,
        source="base",
        loader=lambda cfg, adapter: (None, None),
    )
    assert manifest["records"] == 2
    assert manifest["model"] == cfg.model.id
    assert manifest["adapter"] is None
    assert manifest["decoding"] == "greedy"
    assert load_predictions(out)[0]["source"] == "base"


# --- CLI dry run ------------------------------------------------------------

def test_cli_dry_run_prints_plan_without_writing(tmp_path, capsys):
    processed = _processed(tmp_path)
    config_path = _config(tmp_path, processed)
    capsys.readouterr()  # discard the dataset writer's per-split progress lines
    adapter = tmp_path / "adapter"
    adapter.mkdir()
    out = tmp_path / "predictions.jsonl"

    main(
        [
            "--config", str(config_path),
            "--adapter", str(adapter),
            "--split", "val",
            "--out", str(out),
            "--limit", "1",
            "--dry-run",
        ]
    )
    plan = json.loads(capsys.readouterr().out)
    assert plan["exporter"] == "policy_predictions"
    assert plan["split"] == "val"
    assert plan["records"] == 2
    assert plan["limit"] == 1
    assert plan["adapter"] == str(adapter)
    assert plan["source"] == "policy"
    assert plan["decoding"] == "greedy"
    assert not out.exists()


def test_cli_dry_run_base_model_and_sampling(tmp_path, capsys):
    processed = _processed(tmp_path)
    config_path = _config(tmp_path, processed)
    capsys.readouterr()  # discard the dataset writer's per-split progress lines

    main(["--config", str(config_path), "--split", "val", "--temperature", "0.7", "--dry-run"])
    plan = json.loads(capsys.readouterr().out)
    assert plan["adapter"] is None
    assert plan["source"] == "base"
    assert plan["decoding"] == "sample"
    assert plan["temperature"] == 0.7


@pytest.mark.parametrize(
    "argv_mutate, message",
    [
        (lambda a, tmp: a + ["--adapter", str(tmp / "missing")], "adapter directory not found"),
        (lambda a, tmp: a + ["--limit", "99"], "exceeds"),
        (lambda a, tmp: a + ["--temperature", "0"], "temperature"),
        (lambda a, tmp: a + ["--top-p", "0"], "top_p"),
        (lambda a, tmp: a + ["--max-new-tokens", "0"], "max_new_tokens"),
    ],
)
def test_cli_rejects_invalid_inputs(tmp_path, argv_mutate, message):
    processed = _processed(tmp_path)
    config_path = _config(tmp_path, processed)
    with pytest.raises(SystemExit, match=message):
        main(argv_mutate(["--config", str(config_path), "--split", "val", "--dry-run"], tmp_path))


def test_cli_reports_missing_dataset(tmp_path):
    config_path = _config(tmp_path, tmp_path / "absent")
    with pytest.raises(SystemExit, match="processed data directory not found"):
        main(["--config", str(config_path), "--split", "val", "--dry-run"])
