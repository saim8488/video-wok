"""Training scaffolding tests. None of these need torch, transformers or TRL."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
import yaml

from prompts.build_prompt import build_messages
from rewards.combine import total_reward
from rewards.schema import RecordStore
from tests.fixtures import make_record
from train.baseline import BaselineError, build_sft_rows, select_best, write_baseline
from train.config import ConfigError, load_config, load_reward_weights, reward_weight_vector
from train.data import TrainDataError, load_split
from train.grpo import plan as grpo_plan
from train.sft import SFTError, load_sft_rows, plan as sft_plan

WEIGHTS_PATH = "configs/rewards.yaml"


def _record(index: int = 0):
    record = make_record()
    record.record_id = f"r{index}"
    record.meta["target_index"] = 0
    return record


def _prompt_row(record) -> dict:
    return {
        "record_id": record.record_id,
        "prompt": build_messages(record.visible_view()),
    }


def _processed_dir(tmp_path: Path, records, split: str = "train") -> Path:
    root = tmp_path / "processed"
    root.mkdir(parents=True, exist_ok=True)
    RecordStore(records).to_pickle(root / f"{split}.pkl")
    lines = [json.dumps(_prompt_row(r), ensure_ascii=False) + "\n" for r in records]
    (root / f"{split}.jsonl").write_text("".join(lines), encoding="utf-8")
    return root


def _config_doc() -> dict:
    return yaml.safe_load(Path("configs/train.yaml").read_text(encoding="utf-8"))


def _write_config(tmp_path: Path, doc: dict) -> Path:
    path = tmp_path / "train.yaml"
    path.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    return path


def _config_with_paths(tmp_path: Path, processed: Path, out: Path) -> Path:
    doc = _config_doc()
    doc["data"]["processed_dir"] = processed.as_posix()
    doc["data"]["max_records"] = 2
    doc["rewards"]["config"] = Path(WEIGHTS_PATH).resolve().as_posix()
    doc["grpo"]["output_dir"] = (tmp_path / "grpo").as_posix()
    doc["sft"]["output_dir"] = out.as_posix()
    return _write_config(tmp_path, doc)


# --- configuration -----------------------------------------------------------

def test_grpo_optional_keys(tmp_path):
    doc = _config_doc()
    cfg = load_config(_write_config(tmp_path, doc))
    assert cfg.grpo.multi_objective_aggregation == "sum_then_normalize"
    assert cfg.grpo.init_adapter is None
    doc["grpo"]["multi_objective_aggregation"] = "normalize_then_sum"
    doc["grpo"]["init_adapter"] = "runs/some_adapter"
    cfg = load_config(_write_config(tmp_path, doc))
    assert cfg.grpo.multi_objective_aggregation == "normalize_then_sum"
    assert cfg.grpo.init_adapter == "runs/some_adapter"
    doc["grpo"]["multi_objective_aggregation"] = "bogus"
    with pytest.raises(ConfigError, match="multi_objective_aggregation"):
        load_config(_write_config(tmp_path, doc))


def test_default_config_and_reward_weights():
    cfg = load_config("configs/train.yaml")
    # hub id or a local copy of the same weights
    assert cfg.model.id.replace("\\", "/").endswith("Qwen/Qwen3-1.7B")
    assert cfg.rewards.names == ("semantic", "energy", "duration", "cut", "format")
    assert reward_weight_vector(cfg.rewards) == [0.4, 0.2, 0.2, 0.1, 0.1]
    assert load_reward_weights(WEIGHTS_PATH)["semantic"] == 0.4


@pytest.mark.parametrize("case,match", [
    ("extra", "unknown"),
    ("lora_r", "lora.r"),
    ("num_generations", "num_generations"),
    ("unknown_reward", "unknown component"),
    ("duplicate_reward", "duplicates"),
    ("bad_split", "train_split"),
    ("bad_dtype", "dtype"),
    ("empty_names", "must not be empty"),
    ("zero_lr", "learning_rate"),
    ("zero_temperature", "temperature"),
    ("missing_section", "sft"),
])
def test_config_rejects_invalid_values(tmp_path, case, match):
    doc = _config_doc()
    if case == "extra":
        doc["extra"] = {}
    elif case == "lora_r":
        doc["lora"]["r"] = 0
    elif case == "num_generations":
        doc["grpo"]["num_generations"] = 1
    elif case == "unknown_reward":
        doc["rewards"]["names"] = ["semantic", "bogus"]
    elif case == "duplicate_reward":
        doc["rewards"]["names"] = ["semantic", "semantic"]
    elif case == "bad_split":
        doc["data"]["train_split"] = "dev"
    elif case == "bad_dtype":
        doc["model"]["dtype"] = "int8"
    elif case == "empty_names":
        doc["rewards"]["names"] = []
    elif case == "zero_lr":
        doc["grpo"]["learning_rate"] = 0
    elif case == "zero_temperature":
        doc["grpo"]["temperature"] = 0
    elif case == "missing_section":
        del doc["sft"]
    with pytest.raises(ConfigError, match=match):
        load_config(_write_config(tmp_path, copy.deepcopy(doc)))


# --- dataset contract --------------------------------------------------------

def test_load_split_validates_pickle_and_prompt_alignment(tmp_path):
    records = [_record(0), _record(1)]
    root = _processed_dir(tmp_path, records)
    data = load_split(root, "train")
    assert len(data) == 2
    assert [r.record_id for r in data.records()] == ["r0", "r1"]
    assert data.prompt_for("r0") == build_messages(records[0].visible_view())


def test_load_split_respects_max_records(tmp_path):
    root = _processed_dir(tmp_path, [_record(0), _record(1)])
    data = load_split(root, "train", max_records=1)
    assert len(data) == 1
    assert data.records()[0].record_id == "r0"


def test_load_split_rejects_reordered_prompts(tmp_path):
    root = _processed_dir(tmp_path, [_record(0), _record(1)])
    path = root / "train.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    path.write_text("\n".join(reversed(lines)) + "\n", encoding="utf-8")
    with pytest.raises(TrainDataError, match="order"):
        load_split(root, "train")


def test_load_split_rejects_stale_prompt(tmp_path):
    records = [_record(0)]
    root = _processed_dir(tmp_path, records)
    path = root / "train.jsonl"
    row = json.loads(path.read_text(encoding="utf-8"))
    row["prompt"][-1]["content"] += " edited"
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    with pytest.raises(TrainDataError, match="visible view"):
        load_split(root, "train")


def test_load_split_rejects_hidden_or_missing_fields(tmp_path):
    root = _processed_dir(tmp_path, [_record(0)])
    path = root / "train.jsonl"
    row = json.loads(path.read_text(encoding="utf-8"))
    row["clip_emb"] = [1, 2, 3]
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    with pytest.raises(TrainDataError, match="unexpected key"):
        load_split(root, "train")

    path.unlink()
    with pytest.raises(TrainDataError, match="missing"):
        load_split(root, "train")


def test_load_split_rejects_prompt_without_record(tmp_path):
    records = [_record(0), _record(1)]
    root = _processed_dir(tmp_path, records)
    path = root / "train.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    path.write_text(lines[0] + "\n", encoding="utf-8")
    with pytest.raises(TrainDataError, match="without a prompt"):
        load_split(root, "train")


# --- best-of-N targets -------------------------------------------------------

def test_select_best_matches_total_reward():
    record = _record(0)
    weights = load_reward_weights(WEIGHTS_PATH)
    texts = [
        json.dumps({"clip": 9, "start": 0.0}),   # invalid clip
        json.dumps({"clip": 0, "start": 0.0}),
        json.dumps({"clip": 1, "start": 0.0}),
        "not json",
    ]
    expected = max(range(len(texts)), key=lambda i: total_reward(texts[i], record, weights))
    selection = select_best(record, texts, weights)
    assert selection is not None
    assert selection.valid
    assert selection.sample_index == expected
    assert selection.completion == texts[expected]


def test_select_best_is_deterministic_and_can_report_invalid():
    record = _record(0)
    weights = load_reward_weights(WEIGHTS_PATH)
    good = json.dumps({"clip": 0, "start": 0.0})
    tied = select_best(record, [good, good], weights)
    assert tied is not None and tied.sample_index == 0

    assert select_best(record, ["nope", "still nope"], weights) is None
    weak = select_best(record, ["nope"], weights, require_valid=False)
    assert weak is not None
    assert not weak.valid
    assert weak.score == -1.0


def test_select_best_rejects_empty_or_blank_completions():
    record = _record(0)
    weights = load_reward_weights(WEIGHTS_PATH)
    with pytest.raises(BaselineError, match="non-empty list"):
        select_best(record, [], weights)
    with pytest.raises(BaselineError, match="completion 0"):
        select_best(record, ["  "], weights)


def test_build_sft_rows_skips_records_without_valid_completions():
    records = [_record(0), _record(1)]
    weights = load_reward_weights(WEIGHTS_PATH)
    good = json.dumps({"clip": 0, "start": 0.0})

    def sampler(record):
        if record.record_id == "r1":
            return ["not json"] * 3
        return [good, "not json", good]

    result = build_sft_rows(records, sampler, n=3, weights=weights)
    assert result.n_records == 2
    assert result.n_selected == 1
    assert len(result.skipped) == 1
    assert result.skipped[0]["record_id"] == "r1"
    row = result.rows[0]
    assert [m["role"] for m in row["messages"]] == ["system", "user", "assistant"]
    assert row["messages"][-1]["content"] == good
    assert row["sample_index"] == 0
    assert row["reward"] == pytest.approx(total_reward(good, records[0], weights))


def test_build_sft_rows_rejects_wrong_sample_counts_and_sampler_failures():
    record = _record(0)
    weights = load_reward_weights(WEIGHTS_PATH)
    with pytest.raises(BaselineError, match="expected 3"):
        build_sft_rows([record], lambda r: ["x", "y"], n=3, weights=weights)

    def broken(_record):
        raise RuntimeError("generation failed")

    with pytest.raises(BaselineError, match="r0"):
        build_sft_rows([record], broken, n=3, weights=weights)


def test_write_baseline_keeps_hidden_fields_out_of_targets(tmp_path):
    record = _record(0)
    weights = load_reward_weights(WEIGHTS_PATH)
    good = json.dumps({"clip": 0, "start": 0.0})
    result = build_sft_rows([record], lambda r: [good, "bad", good], n=3, weights=weights)
    out = tmp_path / "sft"
    manifest = write_baseline(
        result, out, best_of_n=3, seed=0, config_path="configs/train.yaml", weights=weights
    )
    text = (out / "sft_rows.jsonl").read_text(encoding="utf-8")
    assert "clip_emb" not in text
    assert "motion_fps" not in text
    assert "reward" in text
    assert manifest["n_selected"] == 1
    assert manifest["n_records"] == 1
    assert manifest["weights_provisional"] is True
    rows = load_sft_rows(out / "sft_rows.jsonl")
    assert len(rows) == 1


# --- SFT target validation ---------------------------------------------------

def test_load_sft_rows_rejects_bad_targets(tmp_path):
    path = tmp_path / "sft_rows.jsonl"
    good = {
        "record_id": "r0",
        "messages": [
            {"role": "system", "content": "s"},
            {"role": "user", "content": "u"},
            {"role": "assistant", "content": '{"clip": 0, "start": 0.0}'},
        ],
        "reward": 1.0,
        "sample_index": 0,
    }
    path.write_text(json.dumps(good) + "\n" + json.dumps(good) + "\n", encoding="utf-8")
    with pytest.raises(SFTError, match="duplicate record_id"):
        load_sft_rows(path)

    bad = copy.deepcopy(good)
    bad["messages"][-1]["role"] = "user"
    path.write_text(json.dumps(bad) + "\n", encoding="utf-8")
    with pytest.raises(SFTError, match="exactly one system"):
        load_sft_rows(path)

    with pytest.raises(SFTError, match="not found"):
        load_sft_rows(tmp_path / "missing.jsonl")


def test_sft_and_grpo_plans_are_cpu_only(tmp_path):
    records = [_record(0), _record(1)]
    root = _processed_dir(tmp_path, records)
    split = load_split(root, "train")
    cfg = load_config("configs/train.yaml")

    grpo = grpo_plan(cfg, split)
    assert grpo["trainer"] == "grpo"
    assert grpo["records"] == 2
    assert grpo["rewards"]["names"] == list(cfg.rewards.names)
    assert grpo["rewards"]["weights"] == [0.4, 0.2, 0.2, 0.1, 0.1]
    assert grpo["rewards"]["weights_provisional"] is True

    weights = load_reward_weights(WEIGHTS_PATH)
    good = json.dumps({"clip": 0, "start": 0.0})
    result = build_sft_rows(records, lambda r: [good, "bad", good], n=3, weights=weights)
    rows = result.rows
    sft = sft_plan(cfg, rows)
    assert sft["trainer"] == "sft_best_of_n"
    assert sft["rows"] == 2


# --- CLIs (dry runs only) ----------------------------------------------------

def test_grpo_and_baseline_dry_runs(tmp_path, capsys):
    root = _processed_dir(tmp_path, [_record(0), _record(1)])
    config_path = _config_with_paths(tmp_path, root, tmp_path / "sft")

    from train.baseline import main as baseline_main
    from train.grpo import main as grpo_main

    baseline_main(["--config", str(config_path), "--dry-run", "--limit", "1"])
    plan = json.loads(capsys.readouterr().out)
    assert plan["targets"] == "best_of_n_by_reward"
    assert plan["records"] == 1

    grpo_main(["--config", str(config_path), "--dry-run"])
    plan = json.loads(capsys.readouterr().out)
    assert plan["trainer"] == "grpo"
    assert plan["records"] == 2


def test_sft_dry_run(tmp_path, capsys):
    root = _processed_dir(tmp_path, [_record(0)])
    out = tmp_path / "sft"
    config_path = _config_with_paths(tmp_path, root, out)
    weights = load_reward_weights(WEIGHTS_PATH)
    good = json.dumps({"clip": 0, "start": 0.0})
    result = build_sft_rows([_record(0)], lambda r: [good, "bad", good], n=3, weights=weights)
    write_baseline(result, out, best_of_n=3, seed=0, config_path=str(config_path), weights=weights)

    from train.sft import main as sft_main

    sft_main(["--config", str(config_path), "--rows", str(out / "sft_rows.jsonl"), "--dry-run"])
    plan = json.loads(capsys.readouterr().out)
    assert plan["trainer"] == "sft_best_of_n"
    assert plan["rows"] == 1
