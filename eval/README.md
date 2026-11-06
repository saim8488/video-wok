# Evaluation: metrics, baselines, statistics, latency and cost

Status: the automatic-evaluation **harness** is implemented and unit-tested on
synthetic records. **No evaluation has been run on real data**, no trained
adapter exists, and no result, latency or cost number in this repository is a
measurement. Reward weights remain provisional and RQ1 is not complete.

The harness itself runs on a CPU-only checkout. Producing real numbers needs a
finished `data/processed` build and, for candidate metrics, a trained policy (or
at least recorded policy predictions). Baselines can be evaluated without a
model. `train.predict` is the included exporter for a trained adapter (it has
not been run against a real adapter).

## What exists

| File | Purpose |
|---|---|
| `eval/predictions.py` | Loads and validates prediction JSONL; requires exactly one prediction per evaluated record. |
| `eval/metrics.py` | Per-record reward/parse/window/clip metrics, bootstrap mean intervals and paired comparisons. |
| `eval/baselines.py` | Deterministic `random`, `first`, `target_clip` and `reward_oracle` baselines. |
| `eval/report.py` | Builds `report.json` and `report.md` for a split; optional candidate predictions, latency and cost. |
| `eval/latency.py` | Summarises recorded `latency_s`; optionally times the base model locally. |
| `eval/cost.py` | GPU/API cost arithmetic from numbers supplied by the caller. |
| `eval/sanity_check.py` | Earlier dataset sanity check and reward-oracle heuristic (separate from the report). |
| `configs/eval.yaml` | Baseline list, bootstrap settings and cost assumptions. Cost values are `null`. |

## Prediction format

One JSON object per line:

```json
{"record_id": "v123_004", "completion": "{\"clip\": 2, \"start\": 1.5}", "latency_s": 0.42, "source": "grpo", "model": "qwen3-1.7b-grpo"}
```

- `record_id` and `completion` are required; `completion` must be a non-empty
  string and is parsed with `rewards.format.parse_decision`.
- `latency_s` is optional and must be finite and non-negative.
- `source` and `model` are optional labels.
- Unknown keys are rejected, blank lines are skipped, and duplicate
  `record_id`s are errors.
- Alignment is exact: every evaluated record must have one prediction, and a
  prediction for an unknown record is an error. Missing rows are never silently
  dropped. With `--limit N`, the file must cover the first `N` records only.

An unparseable completion is kept and scored with the same `INVALID_PENALTY`
(-1.0) as training, so the parse rate is visible instead of hidden.

`train.predict` writes exactly this format: one row per record with a measured
`latency_s`, plus a `*.manifest.json` sidecar. Greedy decoding is the default.

```powershell
.venv\Scripts\python -m train.predict --config configs/train.yaml `
  --adapter runs/grpo --split val --out runs/eval/grpo_predictions.jsonl
```

## Run

Baselines only (no model required):

```powershell
.venv\Scripts\python -m eval.report --records data/processed/val.pkl `
  --baselines first random --out runs/eval
```

Candidate predictions plus baselines:

```powershell
.venv\Scripts\python -m eval.report --records data/processed/val.pkl `
  --predictions runs/eval/grpo_predictions.jsonl --out runs/eval
```

Latency from recorded prediction values:

```powershell
.venv\Scripts\python -m eval.latency `
  --predictions runs/eval/grpo_predictions.jsonl --out runs/eval/latency.json
```

Measuring the **base** model (not a trained adapter) requires the optional
training stack and model weights; the output says so:

```powershell
.venv\Scripts\python -m eval.latency --config configs/train.yaml --limit 10 --warmup 1
```

Cost is computed only when the caller supplies every rate. With the shipped
`null` values the report says `unavailable`:

```powershell
.venv\Scripts\python -m eval.cost --gpu-hours 2 --gpu-hourly-usd 0.5 `
  --power-kw 0.3 --electricity-usd-per-kwh 0.2
```

`runs/` is gitignored. A report records the input paths, weights, record count
and the fact that weights are provisional.

## Baselines

| Name | Reads hidden data? | Meaning |
|---|---|---|
| `random` | No | Seeded uniform clip and valid start. A deployable no-information baseline. |
| `first` | No | Clip 0, start 0. A deployable trivial baseline. |
| `target_clip` | Yes (metadata) | The hidden `meta["target_index"]` clip at start 0. Upper-bound reference, **not deployable**. |
| `reward_oracle` | Yes (media features) | Argmax of the weighted reward over the clip x start grid (`oracle_step`, default 0.25 s). Upper-bound reference, **not deployable**. |

`random` is stable per `(seed, record_id)` and independent of Python's hash
randomisation. `target_clip` and `reward_oracle` are reported to show the gap
between a deployable policy and signals the policy never sees; they must not be
described as results of the method.

## Statistics

- `mean_reward_ci` is a percentile bootstrap interval for the mean reward
  (`bootstrap_resamples`, `confidence`, `seed` from `configs/eval.yaml`).
  With fewer than two records the interval is reported as `unavailable`.
- Paired comparisons report the candidate-minus-baseline mean, its bootstrap
  interval, and win/loss/tie counts over the same record ids.
- These are descriptive intervals, not a substitute for a pre-registered
  hypothesis test. RQ1 needs real human ratings and is **not** answered here.

## Cost accounting

`configs/eval.yaml` ships with every price and power value set to `null` on
purpose. Nothing in this repository invents a cloud rate, electricity price,
GPU power draw or API price. Fill in values only from a real quote or a measured
rate; a report with incomplete assumptions is labelled accordingly. The report's
cost section covers measured inference latency only, never training or data
preparation. An API-model baseline is not implemented.

## Configuration

`configs/eval.yaml` has three required top-level keys:

```yaml
baselines: [random, first, target_clip, reward_oracle]
metrics:
  bootstrap_resamples: 2000
  confidence: 0.95
  seed: 0
  oracle_step: 0.25
cost:
  currency: USD
  gpu_hourly_usd: null
  gpu_power_kw: null
  electricity_usd_per_kwh: null
  api_input_usd_per_mtok: null
  api_output_usd_per_mtok: null
```

Unknown keys, duplicate/unknown baselines, invalid ranges and negative costs are
rejected rather than silently ignored. Weights come from `configs/rewards.yaml`
and are loaded through the same validator as training.

## Not done / limitations

- No real-data evaluation, ablation, baseline run or comparison exists. No
  reward means, parse rates, win rates, latency values or costs have been
  produced.
- There is no trained adapter here. `train.predict` can export candidate
  predictions once one exists, but the exporter has only been tested with
  injected generation, not a real model.
- The report evaluates the hidden media reward, not human preference. RQ1 stays
  incomplete until real ratings are collected and analysed.
- The oracle grid is finite (`oracle_step`); it is an approximate upper bound,
  not the exact continuous optimum.
- Bootstrap intervals assume the evaluated records are exchangeable samples of
  the split; they do not account for source-video or track clustering.
- Latency measured locally depends on the hardware and must not be presented as
  VRAM or throughput evidence for training.
- Python 3.13 was used for the synthetic CPU tests here, although `pyproject.toml`
  declares Python 3.11–3.12. Re-run on 3.12 before treating the environment as
  reproducible.

## Tests

```powershell
.venv\Scripts\python -m pytest -q tests\test_eval.py
```

The tests cover prediction validation and exact alignment, invalid-completion
penalties, bootstrap intervals, paired wins/losses/ties, all four baselines,
latency summarisation, explicit cost arithmetic, config validation, report
generation and the `unavailable` paths. They use synthetic records and prove
the code paths, not experimental results.
