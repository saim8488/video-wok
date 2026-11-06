# Backlog and status

Last updated: 2026-11-06.

This file separates code that exists and is tested from work that still needs real
data, GPU access, API budget or human participants. A component having code does
not mean the corresponding experiment has been run.

## Implemented and tested on synthetic inputs (CPU)

- **Feature cache I/O** — `features/cache_io.py`: directory/file validation,
  schema checks, clear errors for missing or corrupt `.npz`, atomic writes, and
  failure reporting that exits non-zero.
- **Audio beats** — `features/audio_beats.py`: beat times, strengths and
  two-beat segments; corrupt or silent tracks are reported by name.
- **Motion** — `features/motion.py`: per-frame motion, quantile normalisation and
  tertile buckets. Normalisation/bucketing can be fit on a reference split only.
- **Rewards** — semantic (CLIP cosine), energy, duration, cut alignment, format,
  weighted combination, and the TRL adapter. All reject invalid targets,
  frame rates, weights, component names and misaligned columns.
- **Dataset builder** — `prompts/build_dataset.py`: joins captions, clip
  embeddings and motion caches; reports excluded videos; rejects inconsistent
  caches; keeps videos and tracks inside their split; uses train-only statistics;
  guarantees distinct candidates and a different target caption; writes an atomic
  record store, TRL prompt JSONL and `manifest.json`.
- **Prompt-leakage guard** — `tests/test_prompt_leakage.py` checks that hidden
  embeddings, motion curves, clip ids and reward scores never reach the prompt.
- **Human-rating workflow** — `rater_app/`: deterministic task generation with a
  rater-visible `tasks.json` and a private `task_index.json`; a localhost stdlib
  server; append-only JSONL ratings with duplicate detection and CSV export;
  ordinal Krippendorff's alpha; per-signal task-level associations; and explicit
  missing/invalid-data reporting. Synthetic tests cover hidden-field exclusion,
  validation, persistence/export, statistics and one HTTP round trip.
- **Training scaffolding** — `train/` and `configs/train.yaml`: strict config and
  reward-weight validation; pickle/prompt alignment plus prompt-integrity checks;
  reward wiring for TRL; best-of-N-by-reward SFT target selection and manifests;
  GRPO and SFT entry points with lazy optional imports. Dry runs validate the
  config, dataset, prompts and rewards without loading a model. Synthetic tests
  cover the config, dataset contract, selection and target validation.
- **Evaluation harness** — `eval/` and `configs/eval.yaml`: strict prediction
  JSONL loading and exact one-to-one alignment; invalid completions kept and
  penalised; per-record reward/parse/window/clip metrics; percentile bootstrap
  intervals; paired win/loss/tie comparisons; deterministic `random`, `first`,
  `target_clip` and `reward_oracle` baselines; latency summarisation; explicit
  GPU/API cost arithmetic; `report.json`/`report.md` generation. Missing,
  duplicate or misaligned predictions are errors. Cost values stay `null` so an
  incomplete report says `unavailable`. Synthetic tests cover these paths.
- **Policy-prediction exporter** — `train/predict.py`: loads the base model plus
  an optional LoRA adapter, generates one completion per record with greedy or
  seeded sampling, measures generation latency, and writes
  `eval.report`-compatible JSONL plus a `*.manifest.json` sidecar. `--dry-run`
  validates the config, split and adapter path without loading a model. Tested
  with injected generation only.
- **Reproducibility runbook** — `docs/REPRODUCIBILITY.md`: environment capture,
  deterministic settings, raw-data and feature-cache steps, dataset build,
  ratings, training/evaluation commands, artifact inventory and known gaps. It is
  a runbook, not a report of results.
- **Integration check** — `tests/test_integration.py`: writes a processed split
  through the real dataset writer, loads it with the training contract, runs the
  baseline/GRPO/SFT dry runs, writes best-of-N SFT targets, exports predictions
  through `train.predict` with injected generation, evaluates them with latency,
  and verifies the CLI entry points import and show help with the optional
  training stack blocked. CPU-only and synthetic.
- **Feature/unit/integration tests** — `tests/`: 261 tests pass on synthetic media
  and records.

## Implemented but not run on the real datasets

- `data/download_data.sh` — URLs, file sizes and FMA SHA-1s were checked against
  the upstream sources on 2026-11-06 (metadata only, no bulk download). The
  script now verifies checksums, tests archives and fails loudly.
- Real feature caches for MSR-VTT and FMA.
- End-to-end `prompts.build_dataset` over real caches.
- `eval/sanity_check.py` over real validation records.
- `eval.report` over real validation records, including the deterministic
  baselines and any recorded policy predictions. The report and `report.md` have
  been exercised only on synthetic records.
- `train.predict` against a real adapter and model weights; it has only been
  tested with injected generation. No real prediction JSONL exists.
- The Phase 2 rating workflow over real validation records and with real
  participants; only synthetic records and synthetic ratings have been used.

These need the datasets in `data/raw/` and enough disk for extracted archives.

## Requires GPU access or model weights

- CLIP video/caption embedding cache (`open_clip` ViT-B-32). This is the only
  feature step that needs torch; it was not installed or run here.
- GRPO training for Qwen3-1.7B with 4-bit LoRA and short sequences. The
  entry point exists in `train/grpo.py`; no run has been performed.
- Best-of-N-by-reward SFT targets and training. The code exists in
  `train/baseline.py` and `train/sft.py`; neither has been run on real data.
- Prediction export and candidate evaluation of a trained adapter.
  `train.predict`, `eval.report` and `eval.latency` are ready, but no adapter has
  been trained, so no genuine policy predictions or real latency values exist.
- VRAM numbers (including any 8 GB target) must be measured on the actual
  hardware; none have been measured yet.

## Requires human participants

- Collecting real ratings with `rater_app/`, running `rater_app.analysis`, and
  using the results to revise or validate reward weights. **RQ1 is not complete**
  until real ratings have been collected and analysed; no ratings exist yet.

## Requires paid API or cloud budget

- Optional API-model baseline. Not implemented; any spend needs explicit approval
  first.
- Electricity/rental and API-price assumptions in the cost report. `configs/eval.yaml`
  leaves them `null`; if a value cannot be measured or quoted, the report must say
  `unavailable` rather than guess.

## Known limitations and deliberate choices

- Splits are hash-based (80/10/10) by source video id and track id, not the
  official MSR-VTT/FMA splits. This keeps records isolated by video and track;
  switching to official splits remains open.
- MSR-VTT `test_1k` provides one caption per video, so those videos are excluded
  by the "two distinct non-trivial captions" rule. This is counted and reported.
- Motion normalisation, motion buckets and beat-strength ranks are fit on the
  train split to avoid transductive leakage.
- Reward weights in `configs/rewards.yaml` are provisional until human
  validation; they are not evidence of the final objective.
- The training stack (`torch`, `transformers`, TRL, `peft`, `bitsandbytes`,
  `datasets`, `accelerate`) is optional and not installed in this checkout.
  `requirements-train.txt` lists lower bounds only; exact versions must be
  frozen after a first successful run. The entry points inspect library
  signatures and fail with an explicit error instead of silently dropping
  settings when an installed API differs.
- No training job or real-data evaluation/baseline run exists. The evaluation
  harness has only been exercised on synthetic records. There are no loss or
  reward curves, win rates, latency measurements, VRAM measurements or cost
  numbers, and the starting hyperparameters in `configs/train.yaml` are not
  tuned results.
- `data.eval_split` is recorded in the training config but is not wired into the
  trainers yet; evaluation remains a separate stage.
- The Phase 2 rating server is a local, supervised tool with no authentication
  or TLS and binds to `127.0.0.1` by default. Task order is deterministic, so
  randomising order for a real study remains open.
- The analysis measures task-level association, not causation or validated
  reward weights. A synthetic rating file cannot establish RQ1.
- The project does **not** claim to be the first RLVR video-editing model. The
  contribution is a small text-only policy trained with hidden, media-derived
  rewards and evaluated against human ratings, within the reviewed literature.
- `torch`, `open_clip_torch`, TRL/unsloth and GPU packages are optional and not
  in `requirements.txt`.

## Environment note

`pyproject.toml` declares Python `>=3.11,<3.13`. This checkout was tested on
Python 3.13 because 3.12 and `uv` were not installed; the CPU suite passed, but
the supported/reproducible path remains Python 3.12. Re-run the suite on 3.12
before relying on the environment claim in the final reproducibility docs.

## Phase map

- Phase 1: data pipeline and status — this file, cache validation, dataset
  contracts, synthetic tests, README/status fixes.
- Phase 2: rater workflow and reward validation.
- Phase 3: GRPO training and SFT baseline.
- Phase 4: evaluation, baselines, statistics, latency and cost accounting.
  Harness implemented and tested on synthetic records; real reports still need
  a processed dataset, a trained policy (for candidate metrics) and explicit cost
  assumptions.
- Phase 5: reproducibility documentation — `docs/REPRODUCIBILITY.md` records the
  environment, seeds, commands and artifacts, and lists the remaining gaps. It
  does not contain results.
- Phase 6: final integration check — `tests/test_integration.py` composes the
  dataset writer, training dry runs, SFT target writer, prediction export and
  evaluation report on synthetic records. It proves the stages connect; it is not
  a result.
- Follow-up: policy-prediction exporter — `train/predict.py` closes the
  adapter-to-evaluation gap. Tested with injected generation only; a real export
  still needs a trained adapter and model weights.
