# Training: GRPO and best-of-N SFT

Status: the training **scaffolding** and the policy-prediction **exporter** are
implemented; their CPU paths are tested on synthetic records. **No training job
has been run**, no GPU was used, and there are no training results, VRAM
measurements or tuned hyperparameters. No prediction file has been exported from
a real adapter. Reward weights remain provisional and RQ1 is not complete.

## What exists

| File | Purpose |
|---|---|
| `configs/train.yaml` | Model, LoRA, data, reward and trainer settings. |
| `train/config.py` | Strict loader: unknown keys, bad ranges and typo'd reward names fail. |
| `train/data.py` | Loads the pickle + prompt JSONL and verifies ids, order and that every stored prompt matches `build_messages(record.visible_view())`. |
| `train/reward_setup.py` | Connects the existing reward components/weights to TRL's GRPO trainer. |
| `train/baseline.py` | Samples N completions per record, scores them with the hidden rewards, and writes the best completion as an SFT target. |
| `train/grpo.py` | GRPO entry point with lazy torch/TRL imports. |
| `train/sft.py` | SFT entry point for the best-of-N targets. |
| `train/predict.py` | Loads the base model plus an adapter, generates one prediction per record with measured latency, and writes `eval.report`-compatible JSONL and a sidecar manifest. |
| `train/model.py` | 4-bit + LoRA loading, greedy/sampled generation and adapter attachment. |

`python -m train.grpo --dry-run` and `python -m train.baseline --dry-run`
validate the config, dataset, prompts, rewards and dataset columns **without
loading a model**, so they work on a CPU-only checkout.

## Prerequisites

1. A finished dataset build: `data/processed/{train,val,test}.pkl` and matching
   `.jsonl` files from `prompts.build_dataset`. The trainer refuses to run if
   the pickle and prompts disagree or if a prompt does not match the record.
2. The optional stack (approval required; large downloads):

```powershell
# CUDA build first, otherwise pip may install a CPU wheel.
.venv\Scripts\python -m pip install torch --index-url https://download.pytorch.org/whl/cu126
.venv\Scripts\python -m pip install -r requirements-train.txt
```

3. Model weights (`Qwen/Qwen3-1.7B`) downloaded from Hugging Face on first use,
   and enough disk/VRAM. No VRAM number has been measured here; the 4-bit LoRA
   configuration is the intended path for a modest GPU, not a verified fit.

The versions in `requirements-train.txt` are lower bounds. TRL's API has changed
between releases; the entry points inspect signatures and fail with an explicit
message if an installed version is incompatible. Pin exact versions after the
first successful run.

## Validate without a GPU

```powershell
.venv\Scripts\python -m pytest -q tests\test_train.py tests\test_predict.py
.venv\Scripts\python -m train.baseline --config configs/train.yaml --dry-run --limit 10
.venv\Scripts\python -m train.grpo --config configs/train.yaml --dry-run
.venv\Scripts\python -m train.predict --config configs/train.yaml --split val --dry-run
```

The dry runs print the resolved plan (model, split, record count, reward names
and weights, effective settings) and do not download anything. `train.predict
--dry-run` also validates the optional adapter path; it does not load a model.

## Run order

```powershell
# 1. Best-of-N-by-reward targets from the base model.
.venv\Scripts\python -m train.baseline --config configs/train.yaml

# 2. Validate and then SFT on those targets.
.venv\Scripts\python -m train.sft --config configs/train.yaml --dry-run
.venv\Scripts\python -m train.sft --config configs/train.yaml

# 3. GRPO with the hidden media rewards.
.venv\Scripts\python -m train.grpo --config configs/train.yaml --dry-run
.venv\Scripts\python -m train.grpo --config configs/train.yaml

# 4. Export one prediction per validation record for eval.report.
.venv\Scripts\python -m train.predict --config configs/train.yaml `
  --adapter runs/grpo --split val --out runs/eval/grpo_predictions.jsonl
```

`train.predict` uses greedy decoding by default; pass `--temperature` to sample
(with `--seed`). It writes exactly one row per record plus a
`*.manifest.json` sidecar with the adapter, decoding settings and latency
summary. If `data.max_records` limited the split, pass the same `--limit` to
`eval.report`.

For a first smoke run, set `data.max_records` (for example 32) and pass
`--max-steps 1` to `train.sft`/`train.grpo`; `train.baseline` accepts
`--limit 32`.

Artifacts land under `runs/` (gitignored):

- `runs/sft_best_of_n/sft_rows.jsonl`, `sft_manifest.json`
- `runs/sft_best_of_n/` adapter, tokenizer, `sft_plan.json`
- `runs/grpo/` adapter, tokenizer, `train_plan.json`
- `runs/eval/*_predictions.jsonl` and `*.manifest.json` from `train.predict`

The manifest records the reward weights and labels them provisional. The plan
files record the resolved configuration used for the run.

## Configuration notes

- `rewards.names` selects components and `configs/rewards.yaml` supplies their
  weights. Removing a component is a single-reward ablation; `format` should
  stay so outputs remain parseable.
- `grpo.num_generations` is the group size per prompt and must be at least 2.
- GRPO passes `chat_template_kwargs={"enable_thinking": False}` so Qwen3 does
  not open with a `<think>` block; this matches the prompt format used by
  `train.baseline` and `train.predict`. A TRL version without
  `GRPOConfig.chat_template_kwargs` is rejected with an explicit error.
- `data.eval_split` is the default split for `train.predict` but is not wired
  into the trainers; evaluation remains a separate stage.
- `report_to: []` keeps runs offline. Enable a tracker deliberately.
- Starting learning rates, step budgets and generation lengths are guesses, not
  tuned values. Do not report them as results.

## Not done / limitations

- No training, evaluation, ablation or baseline run exists. No loss curves,
  reward curves, win rates, VRAM numbers or cost numbers have been produced.
- The best-of-N sampler uses the base model and strips the model's final answer
  as-is; malformed samples are dropped and counted in `sft_manifest.json`.
- The prediction exporter is tested with injected generation only. Loading a
  real adapter, generating predictions and measuring real latency have not been
  run. Its latency covers the generation call, not model loading.
- The analysis of whether the trained policy is better than baselines, and the
  human-rating validation, belong to the next stage. RQ1 remains incomplete
  until real ratings are collected and analysed.
- Training on Python 3.13 is not the supported path; `pyproject.toml` declares
  Python 3.11–3.12.
