"""CPU-only end-to-end integration checks.

These tests compose the real entry points over synthetic records: the dataset
writer, the training dry runs, the SFT target writer and the evaluation report.
They prove the stages fit together on the CPU. They are **not** experiment
results: no model is trained, no real media is read and no human rating exists.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import yaml

from prompts.build_dataset import write as write_dataset
from rewards.schema import RecordStore
from tests.fixtures import make_record
from train.baseline import build_sft_rows, write_baseline
from train.config import load_reward_weights
from train.data import load_split
from train.predict import predict_records, write_predictions

ROOT = Path(__file__).resolve().parents[1]
TRAIN_CONFIG = ROOT / "configs" / "train.yaml"
REWARDS = ROOT / "configs" / "rewards.yaml"
EVAL_CONFIG = ROOT / "configs" / "eval.yaml"


def _record(record_id: str) -> object:
    record = make_record()
    record.record_id = record_id
    record.meta["target_index"] = 0
    return record


def _dataset(tmp_path: Path) -> Path:
    """Write a processed split through the real dataset writer."""
    records = {
        "train": [_record("tr0"), _record("tr1")],
        "val": [_record("va0"), _record("va1")],
        "test": [_record("te0")],
    }
    out = tmp_path / "processed"
    write_dataset(
        records,
        out,
        {
            "seed": 0,
            "requested_n": 5,
            "k": 4,
            "inputs": {"note": "synthetic integration fixture"},
        },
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


def test_full_cpu_pipeline_from_processed_split_to_report(tmp_path, capsys):
    from eval.report import main as report_main
    from train.baseline import main as baseline_main
    from train.grpo import main as grpo_main
    from train.sft import main as sft_main

    processed = _dataset(tmp_path)
    config_path = _config(tmp_path, processed)
    capsys.readouterr()  # discard the dataset writer's per-split progress lines

    manifest = json.loads((processed / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["seed"] == 0
    assert manifest["splits"] == {"train": 2, "val": 2, "test": 1}
    assert manifest["total_records"] == 5

    # The dataset writer's prompts must satisfy the training loader's contract.
    split = load_split(processed, "train")
    assert [record.record_id for record in split.records()] == ["tr0", "tr1"]

    baseline_main(["--config", str(config_path), "--dry-run"])
    baseline_plan = json.loads(capsys.readouterr().out)
    assert baseline_plan["targets"] == "best_of_n_by_reward"
    assert baseline_plan["records"] == 2
    assert baseline_plan["weights_provisional"] is True

    grpo_main(["--config", str(config_path), "--dry-run"])
    grpo_plan = json.loads(capsys.readouterr().out)
    assert grpo_plan["trainer"] == "grpo"
    assert grpo_plan["records"] == 2
    assert grpo_plan["rewards"]["weights_provisional"] is True

    # Dry runs must not create output artifacts.
    assert not (tmp_path / "runs" / "grpo").exists()
    assert not (tmp_path / "runs" / "sft").exists()

    weights = load_reward_weights(REWARDS)
    good = json.dumps({"clip": 0, "start": 1.0})
    selection = build_sft_rows(
        split.records(), lambda record: [good, "not a decision", good], n=3, weights=weights
    )
    out = tmp_path / "runs" / "sft"
    write_baseline(
        selection,
        out,
        best_of_n=3,
        seed=0,
        config_path=str(config_path),
        weights=weights,
    )

    sft_main(["--config", str(config_path), "--rows", str(out / "sft_rows.jsonl"), "--dry-run"])
    sft_plan = json.loads(capsys.readouterr().out)
    assert sft_plan["trainer"] == "sft_best_of_n"
    assert sft_plan["rows"] == len(selection.rows) == 2

    val_records = RecordStore.from_pickle(processed / "val.pkl").records()

    def synthetic_policy(record):
        return json.dumps({"clip": 0, "start": 0.0})

    predictions = predict_records(
        val_records,
        synthetic_policy,
        source="synthetic-policy",
        model="fixture",
    )
    pred_path = tmp_path / "predictions.jsonl"
    write_predictions(pred_path, predictions, {"split": "val", "seed": 0})
    assert pred_path.with_name("predictions.manifest.json").exists()

    eval_out = tmp_path / "runs" / "eval"
    report_main(
        [
            "--records", str(processed / "val.pkl"),
            "--predictions", str(pred_path),
            "--rewards", str(REWARDS),
            "--config", str(EVAL_CONFIG),
            "--baselines", "first", "random",
            "--out", str(eval_out),
        ]
    )
    assert "status: evaluated" in capsys.readouterr().out
    assert (eval_out / "report.json").exists()
    assert (eval_out / "report.md").exists()

    report = json.loads((eval_out / "report.json").read_text(encoding="utf-8"))
    assert report["status"] == "evaluated"
    assert report["counts"] == {"records": 2, "baselines": 2}
    assert report["candidate"]["n"] == 2
    assert set(report["comparisons"]) == {"first", "random"}
    assert report["comparisons"]["first"]["ties"] == 2
    assert report["latency"]["status"] == "ok"
    assert report["latency"]["summary"]["n"] == 2
    assert report["cost"]["status"].startswith("unavailable")
    assert report["rq1_status"].startswith("incomplete")
    assert report["weights_provisional"] is True
    assert report["inputs"]["predictions"] == str(pred_path)
    assert any("not a training result" in note for note in report["notes"])

    markdown = (eval_out / "report.md").read_text(encoding="utf-8")
    assert "| metric | candidate | first | random |" in markdown


def test_cpu_entry_points_do_not_import_the_optional_training_stack():
    script = textwrap.dedent(
        """
        import importlib
        import sys

        BLOCKED = {
            "torch", "torchvision", "transformers", "trl", "peft",
            "bitsandbytes", "datasets", "accelerate", "open_clip",
        }

        class Blocker:
            def find_spec(self, fullname, path=None, target=None):
                if fullname.split(".")[0] in BLOCKED:
                    raise ModuleNotFoundError(
                        f"blocked optional dependency: {fullname}"
                    )
                return None

        sys.meta_path.insert(0, Blocker())

        modules = [
            "eval.report", "eval.latency", "eval.cost", "eval.baselines",
            "train.config", "train.data", "train.baseline", "train.grpo",
            "train.sft", "train.predict", "train.model", "rater_app.analysis",
        ]
        for name in modules:
            importlib.import_module(name)

        for name in [
            "eval.report", "train.baseline", "train.grpo", "train.sft",
            "train.predict",
        ]:
            module = importlib.import_module(name)
            try:
                module.main(["--help"])
            except SystemExit as exc:
                if exc.code not in (0, None):
                    raise AssertionError(f"{name} --help exited {exc.code}")

        print("cpu-only-ok")
        """
    )
    env = {
        **os.environ,
        "PYTHONPATH": str(ROOT),
        # Keep the nested interpreter's BLAS pools small; the parent test
        # process already holds memory and OpenBLAS can abort on allocation.
        "OPENBLAS_NUM_THREADS": "1",
        "OMP_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
        "NUMEXPR_NUM_THREADS": "1",
    }
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "cpu-only-ok" in result.stdout


def test_reproducibility_runbook_is_linked_and_its_file_references_exist():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "docs/REPRODUCIBILITY.md" in readme

    doc_path = ROOT / "docs" / "REPRODUCIBILITY.md"
    doc = doc_path.read_text(encoding="utf-8")
    for statement in (
        "[RESULTS.md](RESULTS.md)",
        "single-seed results under\nprovisional reward weights",
        "No ratings exist",
        "RQ1 is incomplete",
    ):
        assert statement in doc
    assert "No training has been run" not in doc  # stale since the first real runs

    for relative in re.findall(r"\[[^\]]+\]\(([^)]+)\)", doc):
        if relative.startswith(("http://", "https://", "#", "mailto:")):
            continue
        assert (doc_path.parent / relative).exists(), relative

    for relative in (
        "configs/train.yaml",
        "configs/eval.yaml",
        "configs/rewards.yaml",
        "requirements.txt",
        "requirements-train.txt",
        "data/download_data.sh",
        "features/audio_beats.py",
        "features/motion.py",
        "features/clip_embed.py",
        "prompts/build_dataset.py",
        "eval/README.md",
        "train/baseline.py",
        "train/sft.py",
        "train/grpo.py",
        "rater_app/tasks.py",
        "rater_app/server.py",
        "rater_app/analysis.py",
    ):
        assert (ROOT / relative).exists(), relative
