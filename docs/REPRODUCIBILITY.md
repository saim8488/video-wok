# Reproducibility and runbook

Status: this is a runbook for reproducing the pipeline, not a report of results.
No real feature build, training job, evaluation or human-rating study has been
completed in this checkout. The numeric claims that a finished run would produce
— reward means, win rates, latency, VRAM and cost — **do not exist yet**. Do not
present the commands below as evidence that they do.

The CPU paths and synthetic tests are reproducible today. The real-data and GPU
paths depend on datasets, model weights, hardware and participants that are not
present here.

## Record the environment first

Every real run should save the environment next to its artifacts (paths under
`runs/` are gitignored):

```bash
mkdir -p runs/env
.venv/Scripts/python --version > runs/env/python-version.txt
.venv/Scripts/python -m pip freeze > runs/env/pip-freeze.txt
nvidia-smi > runs/env/nvidia-smi.txt 2>&1 || true
```

Record the OS, CPU/GPU model, driver and CUDA version as well. If a package is
installed from a git URL or a model is downloaded from Hugging Face, record the
commit/revision, not only the package name.

## 1. Python environment

The intended environment is Python 3.12. `pyproject.toml` declares
`>=3.11,<3.13`; this checkout's CPU suite was run on Python 3.13 because 3.12 and
`uv` were not installed. Re-run the suite on 3.12 before treating the environment
claim as final.

Core CPU/test stack (no CLIP, no training):

```bash
python3.12 -m venv .venv
.venv/Scripts/python -m pip install --upgrade pip
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m pytest -q
```

CLIP feature extraction (CUDA build first, then `open_clip_torch`):

```bash
.venv/Scripts/python -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cu126
.venv/Scripts/python -m pip install open_clip_torch
```

Optional training stack (large downloads; approval needed):

```bash
.venv/Scripts/python -m pip install torch --index-url https://download.pytorch.org/whl/cu126
.venv/Scripts/python -m pip install -r requirements-train.txt
```

`requirements-train.txt` lists lower bounds, not pinned versions. TRL's API has
changed between releases, so the entry points inspect signatures and fail with an
explicit error if an installed version is incompatible. After the first
successful run, freeze exact versions and pin the base-model revision. No
lockfile is committed because no such run exists.

`requirements-fuse.txt` pins a CUDA 12.6 torch for the vendored Fuse app. Fuse is
not part of the research pipeline or its evaluation; keep the environments
separate so its pins do not silently change the training stack.

## 2. Deterministic settings

| Stage | Knob | Default | Recorded in |
|---|---|---|---|
| Split assignment | `md5(source_id) % 10` (80/10/10) | no seed | `prompts/build_dataset.py`; `manifest.json` records counts |
| Record sampling | `prompts.build_dataset --seed` | `0` | `data/processed/manifest.json` |
| Motion/bucket/beat-rank fit | train split only | train keys | `manifest.json` (`normalisation_reference`) |
| Best-of-N targets | `sft.seed`, `sft.best_of_n` | `0`, `8` | `sft_manifest.json` |
| GRPO | `grpo.seed` | `0` | `train_plan.json` |
| Rater tasks | `rater_app.tasks --seed` | `0` | `tasks_manifest.json` |
| Bootstrap / random baseline | `metrics.seed` | `0` | evaluation `report.json` |
| Random baseline per record | `sha256(seed:record_id)` | stable | evaluation `report.json` |

The split hash and the per-record baseline stream are independent of Python's
hash randomisation, so reruns on another machine choose the same split and the
same random baseline decisions.

Seeds do not make GPU training bit-for-bit deterministic: bf16/4-bit kernels,
CUDA atomics, library versions and model revisions can change results. Report
the seed *and* the environment; do not claim bitwise reproducibility.

## 3. Raw data

`data/download_data.sh` downloads MSR-VTT and FMA, and optionally QVHighlights
annotations and RefineCut-Bench metadata. Only the URLs, sizes and FMA SHA-1s
were checked against upstream; **no bulk download was performed here**. The
script verifies the FMA SHA-1s it is given, tests archives and fails loudly on
corrupt files; files without a supplied hash are size/shape-checked only.

```bash
bash data/download_data.sh            # MSR-VTT + FMA
bash data/download_data.sh all        # + QVHighlights annotations, RefineCut-Bench metadata
```

Expected raw layout:

```text
data/raw/msrvtt/videos/*.mp4
data/raw/msrvtt/msrvtt_train_9k.json
data/raw/msrvtt/msrvtt_test_1k.json
data/raw/fma/fma_small/**/*.mp3
data/raw/fma/fma_metadata/tracks.csv
```

`data/raw/` is gitignored. The README lists the sources and licences; MSR-VTT and
FMA carry their original research/artist terms, and the optional QVHighlights and
RefineCut-Bench material is non-commercial. A reproduction must respect those
terms and must not redistribute the media.

The script's comment gives the MSR-VTT mirror's video archive as 2.2 GB; it does
not state the FMA archive sizes. No download or disk measurement was performed
here, so measure the actual disk requirement before starting a run.

## 4. Feature caches

```bash
.venv/Scripts/python -m features.audio_beats data/raw/fma/fma_small features/cache/audio
.venv/Scripts/python -m features.motion data/raw/msrvtt/videos features/cache/motion
.venv/Scripts/python -m features.clip_embed captions \
  data/raw/msrvtt/msrvtt_train_9k.json data/raw/msrvtt/msrvtt_test_1k.json \
  --out features/cache/clip/captions.npz
.venv/Scripts/python -m features.clip_embed videos \
  data/raw/msrvtt/videos features/cache/clip/videos.npz
```

- Audio: beat times, strengths and two-beat segments; silent/corrupt tracks are
  reported by name.
- Motion: per-frame motion, quantile normalisation and tertile buckets.
- CLIP: `ViT-B-32` with `laion2b_s34b_b79k`, mean over 8 evenly spaced frames by
  default; device is CUDA when available, otherwise CPU.
- Every cache is validated before reuse. Add `--max-failures N` only to accept a
  known number of bad files; otherwise a failure exits non-zero and successful
  caches are kept so a rerun retries only the failures.

`features/cache/` is gitignored.

## 5. Build the decision dataset

```bash
.venv/Scripts/python -m prompts.build_dataset --n 3000 --seed 0 --out data/processed
```

This writes `train.pkl`, `val.pkl`, `test.pkl`, matching `*.jsonl` prompt files
and `manifest.json`. The prompt JSONL contains only `record_id` and the visible
messages; the pickle contains the hidden reward features and is never shown to
the policy. The builder checks every cache join, keeps videos and tracks inside
their split, fits normalisation on the train split only, and reports excluded
videos. `manifest.json` is the record of the seed, requested record count, `k`,
input paths and split counts.

Changing `--n`, `--seed`, the feature caches or the source data changes the
dataset. Keep the matching manifest with any result.

## 6. Human ratings (RQ1)

```bash
.venv/Scripts/python -m rater_app.tasks \
  --records data/processed/val.pkl --out data/ratings --per-record 3 --seed 0
.venv/Scripts/python -m rater_app.server \
  --tasks data/ratings/tasks.json --ratings data/ratings/ratings.jsonl
.venv/Scripts/python -m rater_app.analysis \
  --records data/processed/val.pkl \
  --tasks data/ratings/tasks.json --index data/ratings/task_index.json \
  --ratings data/ratings/ratings.jsonl --weights configs/rewards.yaml \
  --out data/ratings/analysis.json
```

The server is local and unauthenticated; use it only for supervised sessions.
Task order is deterministic. Ratings are append-only JSONL with duplicate
rejection and a CSV export.

**No ratings exist.** The analysis always marks RQ1 incomplete; a synthetic or
partial file cannot validate the reward weights.

## 7. Training

Dry runs validate the config, processed dataset, prompts and rewards without
loading a model or downloading weights:

```bash
.venv/Scripts/python -m train.baseline --config configs/train.yaml --dry-run --limit 10
.venv/Scripts/python -m train.grpo --config configs/train.yaml --dry-run
.venv/Scripts/python -m train.predict --config configs/train.yaml --split val --dry-run
```

`train.predict --dry-run` also checks that an optional `--adapter` directory
exists. It does not load the model.

`train.sft --dry-run` validates the SFT target file, so it needs an existing
`sft_rows.jsonl` (written by a real best-of-N run) or an explicit `--rows` path;
it cannot run on a fresh checkout.

Real run order, after a finished `data/processed` build and the optional stack:

```bash
.venv/Scripts/python -m train.baseline --config configs/train.yaml
.venv/Scripts/python -m train.sft --config configs/train.yaml --dry-run
.venv/Scripts/python -m train.sft --config configs/train.yaml
.venv/Scripts/python -m train.grpo --config configs/train.yaml
```

Export one prediction per validation record for evaluation:

```bash
.venv/Scripts/python -m train.predict --config configs/train.yaml \
  --adapter runs/grpo --split val --out runs/eval/grpo_predictions.jsonl
```

The exporter uses greedy decoding by default; pass `--temperature` to sample
(with `--seed`). It writes `*.jsonl` plus a `*.manifest.json` sidecar recording
the adapter, decoding settings and measured latency summary. If
`data.max_records` limited the split, pass the same `--limit` to `eval.report`.

For a smoke run, set `data.max_records` (for example 32) and pass `--max-steps 1`
to SFT/GRPO; `train.baseline` accepts `--limit 32`. Artifacts land under `runs/`
(gitignored): `sft_rows.jsonl`, `sft_manifest.json`, adapters/tokenizers and
`train_plan.json`/`sft_plan.json`.

**No training has been run.** There are no adapters, trained weights, loss
curves, VRAM measurements or tuned hyperparameters. The hyperparameters in
`configs/train.yaml` are starting points. `data.eval_split` is recorded but not
wired into the trainers.

## 8. Evaluation

The harness can evaluate the deterministic baselines without a model:

```bash
.venv/Scripts/python -m eval.report --records data/processed/val.pkl \
  --baselines random first target_clip reward_oracle --out runs/eval
```

To evaluate a policy, supply one prediction per evaluated record:

```bash
.venv/Scripts/python -m eval.report --records data/processed/val.pkl \
  --predictions runs/eval/policy_predictions.jsonl --out runs/eval
```

Prediction JSONL requires `record_id` and `completion`, with optional
`latency_s`, `source` and `model`; unknown keys, duplicates and missing/extra
records are errors. See [eval/README.md](../eval/README.md) for the full contract.

The report includes bootstrap intervals, paired comparisons and latency when
`latency_s` is present. `configs/eval.yaml` ships every cost value as `null`, so
cost is reported as `unavailable` unless a real quote or measured rate is
supplied. `target_clip` and `reward_oracle` read hidden metadata/features and are
upper-bound references, not deployable policies.

**No real evaluation exists.** `train.predict` now exports predictions for a
trained adapter, but it has only been exercised with injected generation. A real
export still needs a trained adapter, the optional stack and model weights. Do
not describe the synthetic baseline report as a result.

## 9. End-to-end order

1. Install the CPU stack; run `pytest -q`.
2. Download the raw data and check the checksums.
3. Build the audio, motion and CLIP caches.
4. Build `data/processed` and keep `manifest.json`.
5. Run the baseline and GRPO dry runs (CPU; no model).
6. Install the optional GPU stack, then run best-of-N, the SFT dry run, SFT and
   GRPO.
7. Export policy predictions for `val` with `train.predict` (see §7/§8).
8. Run `eval.report`; keep `report.json` and `report.md`.
9. Collect human ratings and run `rater_app.analysis` (independent of training).
10. Record the environment, seeds, manifest/report paths and exact commands used.

## 10. Artifact inventory

Gitignored, generated per run:

- `data/raw/` — source media.
- `features/cache/` — audio, motion and CLIP caches.
- `data/processed/` — pickles, prompt JSONL and `manifest.json`.
- `data/ratings/` — tasks, private index, ratings and analysis.
- `runs/` — training adapters, plans, exported predictions with manifests,
  evaluation reports and environment snapshots.

Only code, configs, tests and documentation are committed. A result should be
reported with the manifests and report paths that produced it, not copied numbers
without context.

## 11. Known reproducibility gaps

- No real feature build, dataset build, training run, evaluation or human study
  exists, so none of the result numbers can be reproduced yet.
- No pinned dependency lockfile and no pinned Hugging Face model revision. The
  training/eval requirements are lower bounds.
- Splits are hash-based 80/10/10 by source video/track, not the official
  MSR-VTT/FMA splits.
- The CPU suite was run on Python 3.13 while the project declares 3.11–3.12.
- The reward `params` block in `configs/rewards.yaml` is documentation only; the
  current code uses the defaults in `rewards/*.py`. Editing it does not change a
  run yet.
- The oracle baseline is an argmax over a finite start grid
  (`metrics.oracle_step`), not the continuous optimum.
- Bootstrap intervals treat records as exchangeable and do not cluster by source
  video or track.
- No cost, latency, VRAM or throughput number has been measured. `configs/eval.yaml`
  deliberately leaves prices `null`.
- Human ratings do not exist; RQ1 is incomplete and reward weights remain
  provisional.
- The prediction exporter (`train.predict`) is implemented but has only been
  tested with injected generation. Loading a real adapter, exporting predictions
  and measuring real latency have not been run.

## 12. Verification

```bash
.venv/Scripts/python -m pytest -q
.venv/Scripts/python -m pytest -q tests/test_integration.py
.venv/Scripts/python -m eval.report --help
.venv/Scripts/python -m train.grpo --help
.venv/Scripts/python -m train.predict --help
.venv/Scripts/python -m rater_app.analysis --help
```

The suite currently reports 261 passing tests on this checkout, all on synthetic
media/records. `tests/test_integration.py` composes the dataset writer, training
dry runs, SFT target writer, prediction export and evaluation report, and checks
that the CPU entry points import without the optional training stack. That proves
the code paths and their wiring, not the experiments. The integration check is
CPU-only and does not download datasets or model weights.
