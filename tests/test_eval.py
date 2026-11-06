"""Synthetic tests for the Phase 4 automatic-evaluation harness.

Everything here runs on the CPU with hand-built records. These tests show that
the harness computes what it is given; they are not evaluation results.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import pytest
import yaml

from eval.baselines import (
    BASELINES,
    BaselineError,
    decision_reward,
    make_predictions,
    oracle_decision,
    random_decision,
)
from eval.cost import CostError, api_cost, gpu_cost, inference_gpu_cost
from eval.latency import (
    LatencyError,
    measure_callable,
    summarize_latencies,
)
from eval.metrics import (
    EvaluationError,
    aggregate,
    bootstrap_mean,
    evaluate_one,
    evaluate_records,
    paired_comparison,
)
from eval.predictions import (
    PredictionError,
    align,
    dump_predictions,
    load_predictions,
    validate_prediction,
)
from eval.report import (
    ReportError,
    build_report,
    format_markdown,
    load_eval_config,
)
from rewards.combine import DEFAULT_WEIGHTS, total_reward
from rewards.format import parse_decision
from rewards.schema import RecordStore
from tests.fixtures import make_record

ROOT = Path(__file__).resolve().parents[1]
REWARDS = ROOT / "configs" / "rewards.yaml"
EVAL_CONFIG = ROOT / "configs" / "eval.yaml"


def _record(record_id: str = "r0", target: int | None = 0):
    record = make_record()
    record.record_id = record_id
    if target is not None:
        record.meta["target_index"] = target
    return record


def _completion(clip: int, start: float) -> str:
    return json.dumps({"clip": clip, "start": start})


def _write_records(path: Path, records: list) -> Path:
    RecordStore(records).to_pickle(path)
    return path


def _config(tmp_path: Path, mutate) -> Path:
    doc = yaml.safe_load(EVAL_CONFIG.read_text(encoding="utf-8"))
    mutate(doc)
    path = tmp_path / "eval.yaml"
    path.write_text(yaml.safe_dump(doc), encoding="utf-8")
    return path


# --- prediction loading and alignment -----------------------------------


def test_validate_prediction_accepts_minimal_and_optional():
    clean = validate_prediction(
        {
            "record_id": " r0 ",
            "completion": '{"clip": 0, "start": 0}',
            "latency_s": 1,
            "source": " policy ",
            "model": "qwen",
        }
    )
    assert clean == {
        "record_id": "r0",
        "completion": '{"clip": 0, "start": 0}',
        "latency_s": 1.0,
        "source": "policy",
        "model": "qwen",
    }


@pytest.mark.parametrize(
    "row, message",
    [
        ([], "must be a JSON object"),
        ({"completion": "x"}, "record_id"),
        ({"record_id": "", "completion": "x"}, "record_id"),
        ({"record_id": 3, "completion": "x"}, "record_id"),
        ({"record_id": "r", "completion": ""}, "completion"),
        ({"record_id": "r", "completion": 3}, "completion"),
        ({"record_id": "r", "completion": "x", "latency_s": "1"}, "latency_s"),
        ({"record_id": "r", "completion": "x", "latency_s": -0.1}, "latency_s"),
        ({"record_id": "r", "completion": "x", "latency_s": True}, "latency_s"),
        ({"record_id": "r", "completion": "x", "latency_s": math.inf}, "latency_s"),
        ({"record_id": "r", "completion": "x", "source": ""}, "source"),
        ({"record_id": "r", "completion": "x", "model": 3}, "model"),
        ({"record_id": "r", "completion": "x", "extra": 1}, "unexpected key"),
    ],
)
def test_validate_prediction_rejects_invalid_rows(row, message):
    with pytest.raises(PredictionError, match=message):
        validate_prediction(row)


def test_dump_and_load_predictions_roundtrip(tmp_path):
    rows = [
        {"record_id": "a", "completion": _completion(0, 0.0), "latency_s": 0.5},
        {"record_id": "b", "completion": _completion(1, 1.5), "source": "policy"},
    ]
    path = tmp_path / "predictions.jsonl"
    dump_predictions(path, rows)
    assert len(path.read_text(encoding="utf-8").splitlines()) == 2
    assert load_predictions(path) == [validate_prediction(row) for row in rows]


def test_dump_predictions_refuses_empty(tmp_path):
    with pytest.raises(PredictionError, match="empty"):
        dump_predictions(tmp_path / "p.jsonl", [])


def test_load_predictions_reports_missing_file(tmp_path):
    with pytest.raises(PredictionError, match="not found"):
        load_predictions(tmp_path / "absent.jsonl")


def test_load_predictions_rejects_bad_json(tmp_path):
    path = tmp_path / "p.jsonl"
    path.write_text("{nope}\n", encoding="utf-8")
    with pytest.raises(PredictionError, match="invalid JSON"):
        load_predictions(path)


def test_load_predictions_rejects_duplicate_record_ids(tmp_path):
    path = tmp_path / "p.jsonl"
    path.write_text(
        json.dumps({"record_id": "a", "completion": "x"}) + "\n"
        + json.dumps({"record_id": "a", "completion": "y"}) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(PredictionError, match="duplicate record_id"):
        load_predictions(path)


def test_load_predictions_rejects_empty_file(tmp_path):
    path = tmp_path / "p.jsonl"
    path.write_text("\n\n", encoding="utf-8")
    with pytest.raises(PredictionError, match="empty"):
        load_predictions(path)


def test_align_returns_predictions_in_record_order():
    rows = [
        {"record_id": "b", "completion": "second"},
        {"record_id": "a", "completion": "first"},
    ]
    aligned = align(["a", "b"], rows)
    assert [row["record_id"] for row in aligned] == ["a", "b"]
    assert [row["completion"] for row in aligned] == ["first", "second"]


def test_align_rejects_missing_or_extra_predictions():
    rows = [{"record_id": "a", "completion": "x"}]
    with pytest.raises(PredictionError, match="without a prediction"):
        align(["a", "b"], rows)
    with pytest.raises(PredictionError, match="unknown record"):
        align(["a"], rows + [{"record_id": "c", "completion": "y"}])


def test_align_rejects_duplicate_predictions_and_record_ids():
    rows = [
        {"record_id": "a", "completion": "x"},
        {"record_id": "a", "completion": "y"},
    ]
    with pytest.raises(PredictionError, match="duplicate prediction"):
        align(["a"], rows)
    with pytest.raises(PredictionError, match="record ids contain duplicates"):
        align(["a", "a"], rows[:1])


# --- metrics ------------------------------------------------------------


def test_evaluate_one_valid_completion_matches_total_reward():
    record = _record()
    completion = _completion(0, 1.0)
    row = evaluate_one(record, completion, DEFAULT_WEIGHTS)
    assert row.parsed is True
    assert row.fits_window is True
    assert row.clip_correct is True
    assert row.target_clip == 0
    assert row.reward == pytest.approx(total_reward(completion, record))
    assert set(row.scores) == set(DEFAULT_WEIGHTS)


def test_evaluate_one_invalid_completion_uses_penalty():
    row = evaluate_one(_record(), "not a decision", DEFAULT_WEIGHTS)
    assert row.parsed is False
    assert row.fits_window is False
    assert row.scores is None
    assert row.clip is None
    assert row.start is None
    assert row.clip_correct is None
    assert row.reward == pytest.approx(-1.0)


def test_evaluate_one_flags_window_and_clip_errors():
    row = evaluate_one(_record(), _completion(2, 0.0), DEFAULT_WEIGHTS)
    assert row.parsed is True
    assert row.fits_window is False
    assert row.clip_correct is False
    assert row.scores["duration"] < 1.0


def test_evaluate_one_rejects_empty_completion():
    with pytest.raises(EvaluationError, match="non-empty string"):
        evaluate_one(_record(), "   ", DEFAULT_WEIGHTS)


def test_evaluate_one_rejects_bad_weights():
    with pytest.raises(ValueError, match="weight"):
        evaluate_one(_record(), _completion(0, 0.0), {"semantic": -1.0})


def test_evaluate_records_checks_length_ids_and_empty():
    records = [_record("a"), _record("b")]
    completions = [_completion(0, 0.0), _completion(0, 0.0)]
    assert len(evaluate_records(records, completions, DEFAULT_WEIGHTS)) == 2

    with pytest.raises(EvaluationError, match="same length"):
        evaluate_records(records, completions[:1], DEFAULT_WEIGHTS)
    with pytest.raises(EvaluationError, match="duplicate record_id"):
        evaluate_records([_record("a"), _record("a")], completions, DEFAULT_WEIGHTS)
    with pytest.raises(EvaluationError, match="no records"):
        evaluate_records([], [], DEFAULT_WEIGHTS)


def test_bootstrap_mean_is_seeded_and_reports_interval():
    values = [0.0, 0.25, 0.5, 0.75, 1.0]
    first = bootstrap_mean(values, resamples=500, seed=7)
    second = bootstrap_mean(values, resamples=500, seed=7)
    assert first == second
    assert first["n"] == 5
    assert first["mean"] == pytest.approx(0.5)
    assert first["ci_low"] <= first["mean"] <= first["ci_high"]
    assert first["status"] == "ok"


def test_bootstrap_mean_single_value_has_no_interval():
    result = bootstrap_mean([0.5], resamples=10, seed=0)
    assert result["n"] == 1
    assert result["mean"] == pytest.approx(0.5)
    assert result["ci_low"] is None
    assert result["ci_high"] is None
    assert result["status"].startswith("unavailable")


@pytest.mark.parametrize(
    "kwargs, message",
    [
        ({"resamples": 0}, "resamples"),
        ({"resamples": True}, "resamples"),
        ({"confidence": 0.0}, "confidence"),
        ({"confidence": 1.0}, "confidence"),
        ({"seed": True}, "seed"),
        ({"seed": "1"}, "seed"),
    ],
)
def test_bootstrap_mean_rejects_bad_options(kwargs, message):
    with pytest.raises(EvaluationError, match=message):
        bootstrap_mean([0.0, 1.0], **kwargs)


@pytest.mark.parametrize("values", [[], [1.0, math.nan], [[1.0, 2.0]]])
def test_bootstrap_mean_rejects_bad_values(values):
    with pytest.raises(EvaluationError):
        bootstrap_mean(values)


def test_aggregate_reports_rates_and_components():
    records = [_record("a"), _record("b")]
    completions = [_completion(0, 1.0), "not a decision"]
    rows = evaluate_records(records, completions, DEFAULT_WEIGHTS)
    result = aggregate(rows, resamples=100, seed=0)
    assert result["n"] == 2
    assert result["parse_rate"] == pytest.approx(0.5)
    assert result["fits_window_rate"] == pytest.approx(0.5)
    assert result["clip_accuracy"] == pytest.approx(1.0)
    assert result["clip_accuracy_n"] == 1
    assert result["mean_reward"] == pytest.approx(0.0)
    assert result["mean_parsed_reward"] == pytest.approx(1.0)
    assert result["mean_component_scores"] == {
        "semantic": 1.0,
        "energy": 1.0,
        "duration": 1.0,
        "cut": 1.0,
        "format": 1.0,
    }
    assert result["mean_reward_ci"]["status"] == "ok"


def test_aggregate_without_targets_has_no_clip_accuracy():
    records = [_record("a", target=None)]
    rows = evaluate_records(records, [_completion(0, 1.0)], DEFAULT_WEIGHTS)
    result = aggregate(rows, resamples=10, seed=0)
    assert result["clip_accuracy"] is None
    assert result["clip_accuracy_n"] == 0


def test_aggregate_rejects_empty_rows():
    with pytest.raises(EvaluationError, match="no rows"):
        aggregate([])


def test_paired_comparison_counts_wins_losses_ties():
    records = [_record("a"), _record("b"), _record("c")]
    candidate_rows = evaluate_records(
        records, [_completion(0, 1.0)] * 3, DEFAULT_WEIGHTS
    )
    baseline_rows = evaluate_records(
        records,
        ["not a decision", _completion(0, 1.0), _completion(1, 0.0)],
        DEFAULT_WEIGHTS,
    )
    result = paired_comparison(candidate_rows, baseline_rows, resamples=100, seed=0)
    assert result["n"] == 3
    assert result["wins"] == 2
    assert result["losses"] == 0
    assert result["ties"] == 1
    assert result["mean_difference"] > 0
    assert result["difference_ci"]["status"] == "ok"


def test_paired_comparison_rejects_misaligned_rows():
    rows_a = evaluate_records([_record("a")], [_completion(0, 1.0)], DEFAULT_WEIGHTS)
    rows_b = evaluate_records([_record("b")], [_completion(0, 1.0)], DEFAULT_WEIGHTS)
    with pytest.raises(EvaluationError, match="different record_id sets"):
        paired_comparison(rows_a, rows_b)
    with pytest.raises(EvaluationError, match="must align"):
        paired_comparison(rows_a, rows_a + rows_a)
    duplicated = rows_a + rows_a
    with pytest.raises(EvaluationError, match="duplicate record_id"):
        paired_comparison(duplicated, duplicated)


# --- baselines ----------------------------------------------------------


def test_random_baseline_is_deterministic_and_in_range():
    record = _record()
    first = random_decision(record, seed=3)
    second = random_decision(record, seed=3)
    assert first == second
    assert 0 <= first.clip < len(record.candidates)
    room = record.candidates[first.clip].duration - record.target_duration
    assert 0.0 <= first.start <= max(room, 0.0) + 1e-12


def test_first_and_target_clip_baselines():
    record = _record("a", target=1)
    first = make_predictions([record], "first", DEFAULT_WEIGHTS)[0]
    target = make_predictions([record], "target_clip", DEFAULT_WEIGHTS)[0]
    assert parse_decision(first["completion"], 4) == parse_decision(
        _completion(0, 0.0), 4
    )
    assert parse_decision(target["completion"], 4) == parse_decision(
        _completion(1, 0.0), 4
    )
    assert first["source"] == "first"
    assert target["source"] == "target_clip"


def test_target_clip_requires_target_metadata():
    with pytest.raises(BaselineError, match="target_index"):
        make_predictions([_record(target=None)], "target_clip", DEFAULT_WEIGHTS)
    with pytest.raises(BaselineError, match="out-of-range"):
        make_predictions([_record(target=99)], "target_clip", DEFAULT_WEIGHTS)


def test_reward_oracle_beats_other_baselines():
    record = _record()
    oracle = oracle_decision(record, DEFAULT_WEIGHTS, step=0.25)
    oracle_reward = decision_reward(oracle, record, DEFAULT_WEIGHTS)
    for decision in (random_decision(record, 0), random_decision(record, 1)):
        assert oracle_reward >= decision_reward(decision, record, DEFAULT_WEIGHTS)
    assert oracle_reward >= decision_reward(
        parse_decision(_completion(0, 0.0), 4), record, DEFAULT_WEIGHTS
    )


def test_decision_reward_matches_json_reward():
    record = _record()
    for decision in (random_decision(record, 0), oracle_decision(record, DEFAULT_WEIGHTS)):
        completion = _completion(decision.clip, decision.start)
        assert decision_reward(decision, record, DEFAULT_WEIGHTS) == pytest.approx(
            total_reward(completion, record, DEFAULT_WEIGHTS)
        )


def test_oracle_rejects_bad_step():
    for step in (0.0, -0.25, math.inf):
        with pytest.raises(BaselineError, match="step"):
            oracle_decision(_record(), DEFAULT_WEIGHTS, step=step)


def test_make_predictions_covers_every_kind_and_record():
    records = [_record("a"), _record("b")]
    for kind in BASELINES:
        rows = make_predictions(records, kind, DEFAULT_WEIGHTS, seed=1)
        assert [row["record_id"] for row in rows] == ["a", "b"]
        assert all(row["source"] == kind for row in rows)
        assert all(parse_decision(row["completion"], 4) is not None for row in rows)


def test_make_predictions_rejects_unknown_kind_and_empty_records():
    with pytest.raises(BaselineError, match="unknown baseline"):
        make_predictions([_record()], "nope", DEFAULT_WEIGHTS)
    with pytest.raises(BaselineError, match="no records"):
        make_predictions([], "first", DEFAULT_WEIGHTS)


def test_baselines_reject_records_without_candidates():
    record = _record()
    record.candidates = []
    for kind in ("random", "first", "reward_oracle"):
        with pytest.raises(BaselineError, match="no candidates"):
            make_predictions([record], kind, DEFAULT_WEIGHTS)


# --- latency ------------------------------------------------------------


def test_summarize_latencies():
    result = summarize_latencies([1.0, 2.0, 3.0, 4.0])
    assert result["n"] == 4
    assert result["mean_s"] == pytest.approx(2.5)
    assert result["median_s"] == pytest.approx(2.5)
    assert result["min_s"] == pytest.approx(1.0)
    assert result["max_s"] == pytest.approx(4.0)
    assert result["total_s"] == pytest.approx(10.0)
    assert result["p95_s"] == pytest.approx(3.85)


@pytest.mark.parametrize(
    "values",
    [[], [-0.1], [math.nan], [[1.0, 2.0]]],
)
def test_summarize_latencies_rejects_bad_values(values):
    with pytest.raises(LatencyError):
        summarize_latencies(values)


def test_measure_callable_records_warmup_and_repeats():
    calls = []

    def work(item):
        calls.append(item)

    result = measure_callable(work, [1, 2, 3], warmup=1, repeats=2)
    assert calls == [1, 1, 1, 2, 2, 3, 3]
    assert result["warmup"] == 1
    assert result["repeats"] == 2
    assert result["summary"]["n"] == 6
    assert len(result["values_s"]) == 6


def test_measure_callable_rejects_bad_arguments():
    with pytest.raises(LatencyError, match="callable"):
        measure_callable(3, [1])
    with pytest.raises(LatencyError, match="warmup"):
        measure_callable(lambda item: None, [1], warmup=-1)
    with pytest.raises(LatencyError, match="repeats"):
        measure_callable(lambda item: None, [1], repeats=0)
    with pytest.raises(LatencyError, match="at least one item"):
        measure_callable(lambda item: None, [])


# --- cost ---------------------------------------------------------------


def test_gpu_cost_arithmetic():
    result = gpu_cost(
        2.0, 0.5, power_kw=0.3, electricity_usd_per_kwh=0.2
    )
    assert result["gpu_rental"] == pytest.approx(1.0)
    assert result["energy_kwh"] == pytest.approx(0.6)
    assert result["electricity"] == pytest.approx(0.12)
    assert result["total"] == pytest.approx(1.12)
    assert result["status"] == "ok"


def test_api_cost_arithmetic():
    result = api_cost(1_000_000, 500_000, 1.0, 2.0)
    assert result["input_cost"] == pytest.approx(1.0)
    assert result["output_cost"] == pytest.approx(1.0)
    assert result["total"] == pytest.approx(2.0)


@pytest.mark.parametrize(
    "call",
    [
        lambda: gpu_cost(-1.0, 1.0),
        lambda: gpu_cost(True, 1.0),
        lambda: gpu_cost(1.0, math.nan),
        lambda: gpu_cost(1.0, 1.0, currency=""),
        lambda: api_cost(-1, 0, 1.0, 1.0),
        lambda: api_cost(True, 0, 1.0, 1.0),
        lambda: api_cost(0, 0, -1.0, 1.0),
        lambda: api_cost(0, 0, 1.0, 1.0, currency=""),
    ],
)
def test_cost_rejects_invalid_inputs(call):
    with pytest.raises(CostError):
        call()


def test_inference_gpu_cost_unavailable_without_rate():
    result = inference_gpu_cost(3600.0, None)
    assert result["status"].startswith("unavailable")


def test_inference_gpu_cost_with_rate():
    result = inference_gpu_cost(
        3600.0, 2.0, power_kw=0.5, electricity_usd_per_kwh=0.2
    )
    assert result["gpu_rental"] == pytest.approx(2.0)
    assert result["electricity"] == pytest.approx(0.1)
    assert result["total"] == pytest.approx(2.1)


# --- evaluation config --------------------------------------------------


def test_load_eval_config_default_has_no_invented_costs():
    cfg = load_eval_config(EVAL_CONFIG)
    assert cfg["baselines"] == list(BASELINES)
    assert cfg["metrics"]["bootstrap_resamples"] == 2000
    assert cfg["cost"]["currency"] == "USD"
    for key in (
        "gpu_hourly_usd",
        "gpu_power_kw",
        "electricity_usd_per_kwh",
        "api_input_usd_per_mtok",
        "api_output_usd_per_mtok",
    ):
        assert cfg["cost"][key] is None


@pytest.mark.parametrize(
    "mutate, message",
    [
        (lambda d: d.pop("cost"), "missing"),
        (lambda d: d.__setitem__("extra", 1), "unknown"),
        (lambda d: d.__setitem__("baselines", []), "non-empty"),
        (lambda d: d.__setitem__("baselines", ["nope"]), "baselines\\[0\\]"),
        (lambda d: d["baselines"].append(d["baselines"][0]), "duplicates"),
        (lambda d: d["metrics"].pop("seed"), "missing"),
        (lambda d: d["metrics"].__setitem__("bootstrap_resamples", 0), "bootstrap_resamples"),
        (lambda d: d["metrics"].__setitem__("confidence", 1.0), "confidence"),
        (lambda d: d["metrics"].__setitem__("seed", -1), "seed"),
        (lambda d: d["metrics"].__setitem__("oracle_step", 0), "oracle_step"),
        (lambda d: d["cost"].pop("currency"), "missing"),
        (lambda d: d["cost"].__setitem__("currency", ""), "currency"),
        (lambda d: d["cost"].__setitem__("gpu_hourly_usd", -1), "gpu_hourly_usd"),
    ],
)
def test_load_eval_config_rejects_invalid_documents(tmp_path, mutate, message):
    path = _config(tmp_path, mutate)
    with pytest.raises(ReportError, match=message):
        load_eval_config(path)


def test_load_eval_config_reports_missing_file(tmp_path):
    with pytest.raises(ReportError, match="not found"):
        load_eval_config(tmp_path / "absent.yaml")


# --- reports ------------------------------------------------------------


def test_build_report_with_baselines_only(tmp_path):
    records = [_record("a"), _record("b")]
    path = _write_records(tmp_path / "val.pkl", records)
    report = build_report(
        path,
        rewards_path=REWARDS,
        config_path=EVAL_CONFIG,
        baselines=["first", "target_clip"],
        limit=2,
    )
    assert report["status"] == "baselines_only"
    assert report["candidate"] is None
    assert report["comparisons"] == {}
    assert report["latency"]["status"].startswith("unavailable")
    assert report["cost"]["status"].startswith("unavailable")
    assert report["rq1_status"].startswith("incomplete")
    assert report["weights_provisional"] is True
    assert report["counts"] == {"records": 2, "baselines": 2}
    assert set(report["baselines"]) == {"first", "target_clip"}
    assert report["baselines"]["first"]["n"] == 2

    markdown = format_markdown(report)
    assert "| metric | first | target_clip |" in markdown
    assert "| arm | mean reward | 95% CI |" in markdown
    assert "No candidate predictions were supplied" in markdown


def test_build_report_with_candidate_predictions(tmp_path):
    records = [_record("a"), _record("b")]
    path = _write_records(tmp_path / "val.pkl", records)
    predictions = make_predictions(records, "first", DEFAULT_WEIGHTS)
    for row in predictions:
        row["latency_s"] = 0.5
    pred_path = tmp_path / "predictions.jsonl"
    dump_predictions(pred_path, predictions)

    report = build_report(
        path,
        predictions_path=pred_path,
        rewards_path=REWARDS,
        config_path=EVAL_CONFIG,
        baselines=["first", "random"],
    )
    assert report["status"] == "evaluated"
    assert report["candidate"]["n"] == 2
    assert set(report["comparisons"]) == {"first", "random"}
    assert report["comparisons"]["first"]["ties"] == 2
    assert report["comparisons"]["first"]["mean_difference"] == pytest.approx(0.0)
    assert report["latency"]["status"] == "ok"
    assert report["latency"]["summary"]["n"] == 2
    assert report["cost"]["status"].startswith("unavailable")

    markdown = format_markdown(report)
    assert "| metric | candidate | first | random |" in markdown
    assert "| candidate |" in markdown


def test_build_report_with_complete_cost_assumptions(tmp_path):
    records = [_record("a")]
    path = _write_records(tmp_path / "val.pkl", records)
    predictions = make_predictions(records, "first", DEFAULT_WEIGHTS)
    predictions[0]["latency_s"] = 3600.0
    pred_path = tmp_path / "predictions.jsonl"
    dump_predictions(pred_path, predictions)

    def mutate(doc):
        doc["cost"]["gpu_hourly_usd"] = 2.0
        doc["cost"]["gpu_power_kw"] = 0.5
        doc["cost"]["electricity_usd_per_kwh"] = 0.2

    config_path = _config(tmp_path, mutate)
    report = build_report(
        path,
        predictions_path=pred_path,
        rewards_path=REWARDS,
        config_path=config_path,
        baselines=["first"],
    )
    cost = report["cost"]
    assert cost["status"] == "ok"
    assert cost["total"] == pytest.approx(2.1)
    assert cost["assumptions_complete"] is True
    assert "inference only" in cost["scope"]


def test_build_report_rejects_misaligned_predictions(tmp_path):
    records = [_record("a"), _record("b")]
    path = _write_records(tmp_path / "val.pkl", records)
    pred_path = tmp_path / "predictions.jsonl"
    dump_predictions(pred_path, [{"record_id": "a", "completion": _completion(0, 0.0)}])
    with pytest.raises(ReportError, match="without a prediction"):
        build_report(
            path,
            predictions_path=pred_path,
            rewards_path=REWARDS,
            config_path=EVAL_CONFIG,
            baselines=["first"],
        )

    dump_predictions(
        pred_path,
        [
            {"record_id": "a", "completion": _completion(0, 0.0)},
            {"record_id": "c", "completion": _completion(0, 0.0)},
        ],
    )
    with pytest.raises(ReportError, match="unknown record"):
        build_report(
            path,
            predictions_path=pred_path,
            rewards_path=REWARDS,
            config_path=EVAL_CONFIG,
            baselines=["first"],
        )


def test_build_report_limit_limits_the_expected_predictions(tmp_path):
    records = [_record("a"), _record("b")]
    path = _write_records(tmp_path / "val.pkl", records)
    pred_path = tmp_path / "predictions.jsonl"
    dump_predictions(
        pred_path,
        [{"record_id": "a", "completion": _completion(0, 1.0), "latency_s": 0.1}],
    )
    report = build_report(
        path,
        predictions_path=pred_path,
        rewards_path=REWARDS,
        config_path=EVAL_CONFIG,
        baselines=["first"],
        limit=1,
    )
    assert report["counts"]["records"] == 1
    assert report["candidate"]["n"] == 1


def test_build_report_rejects_bad_inputs(tmp_path):
    path = _write_records(tmp_path / "val.pkl", [_record("a")])

    with pytest.raises(ReportError, match="not found"):
        build_report(tmp_path / "absent.pkl", config_path=EVAL_CONFIG)
    with pytest.raises(ReportError, match="empty"):
        empty = tmp_path / "empty.pkl"
        RecordStore([]).to_pickle(empty)
        build_report(empty, config_path=EVAL_CONFIG)
    with pytest.raises(ReportError, match="limit"):
        build_report(path, config_path=EVAL_CONFIG, limit=0)
    with pytest.raises(ReportError, match="baseline selection"):
        build_report(path, config_path=EVAL_CONFIG, baselines=[])
    with pytest.raises(ReportError, match="baseline selection"):
        build_report(path, config_path=EVAL_CONFIG, baselines=["nope"])

    junk = tmp_path / "junk.pkl"
    junk.write_bytes(b"not a pickle")
    with pytest.raises(ReportError, match="cannot read records"):
        build_report(junk, config_path=EVAL_CONFIG)


def test_build_report_reports_baseline_failure_for_missing_target(tmp_path):
    record = _record("a", target=None)
    path = _write_records(tmp_path / "val.pkl", [record])
    with pytest.raises(ReportError, match="baseline 'target_clip' failed"):
        build_report(
            path,
            rewards_path=REWARDS,
            config_path=EVAL_CONFIG,
            baselines=["target_clip"],
        )


def test_report_cli_writes_json_and_markdown(tmp_path, capsys):
    from eval.report import main

    records = [_record("a")]
    path = _write_records(tmp_path / "val.pkl", records)
    out = tmp_path / "report"
    main(
        [
            "--records", str(path),
            "--rewards", str(REWARDS),
            "--config", str(EVAL_CONFIG),
            "--baselines", "first",
            "--out", str(out),
        ]
    )
    assert (out / "report.json").exists()
    assert (out / "report.md").exists()
    payload = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert payload["status"] == "baselines_only"
    assert "status: baselines_only" in capsys.readouterr().out


def test_latency_cli_summarises_recorded_values(tmp_path, capsys):
    from eval.latency import main

    pred_path = tmp_path / "predictions.jsonl"
    dump_predictions(
        pred_path,
        [
            {"record_id": "a", "completion": "x", "latency_s": 0.5},
            {"record_id": "b", "completion": "y", "latency_s": 1.5},
        ],
    )
    out = tmp_path / "latency.json"
    main(["--predictions", str(pred_path), "--out", str(out)])
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["n"] == 2
    assert payload["mean_s"] == pytest.approx(1.0)
    assert "wrote" in capsys.readouterr().out
