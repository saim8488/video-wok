# video-wok

Research pipeline for learning a short-form clip decision with verifiable media rewards.

A small LLM (Qwen3-1.7B, 4-bit LoRA, GRPO) makes one editing decision: for a beat segment of a music track,
it picks one of K=4 candidate clips and a start offset, and outputs `{"clip": 2, "start": 1.5}`.

The policy sees only cheap text: captions, durations, coarse motion buckets, beat strength and segment duration.
Rewards are computed from the real media, which the model never sees: CLIP similarity, motion energy, duration fit and cut alignment.
The model has to learn to predict what the expensive signals would say.

Status: the data pipeline, rewards, human-rating workflow, training and evaluation are implemented
and tested. Features, the decision dataset, best-of-8 SFT, two GRPO runs and the validation
evaluation have been run on the real data (one seed each). GRPO beats the base model on the reward,
but by learning a fixed start offset, not better clip choice; see [docs/RESULTS.md](docs/RESULTS.md).
No human-rating study has been run, so RQ1 is not complete and reward weights are provisional.

- First results and the motion-artifact fix: [docs/RESULTS.md](docs/RESULTS.md)
- Status and next steps: [docs/BACKLOG.md](docs/BACKLOG.md)
- Reproducibility runbook: [docs/REPRODUCIBILITY.md](docs/REPRODUCIBILITY.md)
- Related work and how this differs from RefineCut: [docs/related_work.md](docs/related_work.md)

## Setup

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv -r requirements.txt
.venv/Scripts/python -m pytest -q        # Linux/macOS: .venv/bin/python
```

The full venv, with CLIP and the Fuse pipeline (CUDA 12.6 torch 2.8, which whisperx pins), is one more install on top. Flags are explained in `requirements-fuse.txt`:

```bash
uv pip install --python .venv -r requirements.txt -r requirements-fuse.txt open_clip_torch --extra-index-url https://download.pytorch.org/whl/cu126 --index-strategy unsafe-best-match --no-sources
.venv/Scripts/python fuse/backend/scripts/install_ffmpeg.py
```

## Fuse tools

`fuse/` is the Fuse short-form video app (Studio: topic to 9:16 brainrot video; Brand: branded video from a client's asset kit), vendored with its UI. `agent_tools/` exposes it to the agent as tool calls. It's an addition: none of it is scored by the current rewards or benchmarks.

```python
from agent_tools import schemas, call
tools = schemas()                                    # pass as tools= to the chat template
call("fuse_write_script", {"topic": "octopus hearts", "length": "30 seconds"})
```

Every call returns `{"ok": true, "result": ...}` or `{"ok": false, "error": ...}`. Studio runs `fuse_write_script` → `fuse_narrate` → `fuse_align` → `fuse_background_*` → `fuse_render`, or all of them at once with `fuse_make_video`. Keys go in `fuse/.env` (copy `fuse/.env.example`). Groq is needed for scripts and Orpheus voices.

Run the UI (two shells): `fuse\start_backend.bat`, then `cd fuse/frontend && npm install && npm run dev`, and open http://localhost:5173.
The UI has two modes. **Create a video**: topic, script, voice (or your own narration), visuals (the clip library, AI images, or your own photos and clips), then captions and an optional music bed with auto-ducking, previewed live on your footage. **Caption a video**: upload any video with speech, fix the transcript, style, export.
Both modes export the captioned MP4, the video without captions, caption files (SRT/VTT/ASS/JSON), and a transparent ProRes 4444 caption overlay for editors.
Transcribing an uploaded video uses Whisper `small` (set `CAPTION_WHISPER_MODEL` in `fuse/.env` to change it). Fuse's Brand lane is vendored in `fuse/backend/brand/` but has no UI here. Fuse's own docs are in [fuse/README.md](fuse/README.md), [fuse/SYSTEM.md](fuse/SYSTEM.md) and [fuse/BRANDS.md](fuse/BRANDS.md).

## Data

```bash
bash data/download_data.sh          # MSR-VTT + FMA small, ~10 GB download, ~20 GB after extraction
bash data/download_data.sh all      # + QVHighlights annotations, RefineCut-Bench metadata
```

The targets `msrvtt`, `fma` and `extra` fetch one dataset each. MSR-VTT and FMA come from different hosts, so running `msrvtt` and `fma` in two shells roughly halves the wait. Checksummed files are verified, archives are tested before extraction, and a corrupt or empty file is a hard error rather than a silent skip.

| Data | Source | License |
|---|---|---|
| MSR-VTT | HF mirror [`friedrichor/MSR-VTT`](https://huggingface.co/datasets/friedrichor/MSR-VTT) (7k/9k train, 1k-A test) | Mirror lists none, so the original MSR-VTT research terms apply |
| FMA small + metadata | [mdeff/fma](https://github.com/mdeff/fma) | Metadata CC BY 4.0. Audio uses each artist's CC license. |
| QVHighlights (optional) | [jayleicn/moment_detr](https://github.com/jayleicn/moment_detr) | CC BY-NC-SA 4.0 |
| RefineCut-Bench (optional) | [Randallhy/RefineCut-Bench](https://huggingface.co/datasets/Randallhy/RefineCut-Bench) | CC BY-NC 4.0, metadata only |

## Features (cached, offline)

```bash
.venv/Scripts/python -m features.audio_beats data/raw/fma/fma_small features/cache/audio
.venv/Scripts/python -m features.motion data/raw/msrvtt/videos features/cache/motion
.venv/Scripts/python -m features.clip_embed captions data/raw/msrvtt/msrvtt_train_9k.json data/raw/msrvtt/msrvtt_test_1k.json --out features/cache/clip/captions.npz
.venv/Scripts/python -m features.clip_embed videos data/raw/msrvtt/videos features/cache/clip/videos.npz
.venv/Scripts/python -m prompts.build_dataset --n 3000 --out data/processed
```

CLIP needs a CUDA torch build: `uv pip install --python .venv torch torchvision --index-url https://download.pytorch.org/whl/cu126 && uv pip install --python .venv open_clip_torch`.

Feature extractors verify every cache they reuse and report per-file failures. Add `--max-failures N` to accept up to `N` known-bad videos/tracks; otherwise a failure exits non-zero (successful caches are kept, so a re-run retries only the failures). `prompts.build_dataset` refuses to build from inconsistent caption/CLIP/motion/audio caches and writes `data/processed/manifest.json` with split counts, exclusions and the train-only normalisation reference.

## Human rating (Phase 2)

`rater_app/` collects human quality ratings without exposing hidden reward scores or features. It writes rater-visible `tasks.json`, keeps the private task index separate, serves a local rating page, persists ratings as append-only JSONL, exports CSV, and computes ordinal Krippendorff's alpha plus per-signal associations with aggregated ratings.

```bash
.venv/Scripts/python -m rater_app.tasks --records data/processed/val.pkl --out data/ratings
.venv/Scripts/python -m rater_app.server --tasks data/ratings/tasks.json --ratings data/ratings/ratings.jsonl
# open http://127.0.0.1:8000/ in a browser
.venv/Scripts/python -m rater_app.analysis --records data/processed/val.pkl \
  --tasks data/ratings/tasks.json --index data/ratings/task_index.json \
  --ratings data/ratings/ratings.jsonl --weights configs/rewards.yaml
```

The server is for local, supervised use only (no authentication or TLS). Reward weights remain provisional until real ratings have been collected and analysed; the analysis report always says RQ1 is incomplete. See [rater_app/README.md](rater_app/README.md) for the full workflow and limitations.

## Training

`train/` contains strict config loading, dataset/prompt contract checks, reward wiring, best-of-N-by-reward SFT target selection, GRPO/SFT entry points, and a prediction exporter for the evaluation harness. The heavy stack is optional (`requirements-train.txt`). First runs and their results are in [docs/RESULTS.md](docs/RESULTS.md).

```bash
.venv/Scripts/python -m train.grpo --config configs/train.yaml --dry-run
.venv/Scripts/python -m train.baseline --config configs/train.yaml --dry-run --limit 10
.venv/Scripts/python -m train.predict --config configs/train.yaml --split val --dry-run
```

The dry runs validate the config, processed dataset and rewards without loading a model. Real runs require CUDA torch, TRL/peft/bitsandbytes, the Qwen3-1.7B weights and a completed `data/processed` build. After training, `train.predict` writes an evaluation-ready prediction JSONL: `.venv/Scripts/python -m train.predict --config configs/train.yaml --adapter runs/grpo --split val --out runs/eval/grpo_predictions.jsonl`. See [train/README.md](train/README.md) for the install/run order, configuration and limitations.

## Evaluation

`eval/` evaluates supplied decisions against the hidden media rewards: automatic metrics, deterministic baselines, percentile bootstrap intervals, paired comparisons, latency summaries and explicit cost arithmetic. It runs on the CPU with synthetic records and can evaluate the baselines without a model.

```bash
.venv/Scripts/python -m eval.report --records data/processed/val.pkl \
  --baselines first random --out runs/eval
.venv/Scripts/python -m eval.report --records data/processed/val.pkl \
  --predictions runs/eval/grpo_predictions.jsonl --out runs/eval
```

Candidate predictions come from `train.predict`. Validation results for the base model, best-of-8 SFT and GRPO are in [docs/RESULTS.md](docs/RESULTS.md); cost numbers are not configured. `target_clip` and `reward_oracle` read hidden metadata/features and are upper-bound references, not deployable policies. Cost values in `configs/eval.yaml` are deliberately `null`; the report says `unavailable` instead of inventing a price. See [eval/README.md](eval/README.md) for the prediction format and limitations.

## Layout

```
configs/    reward weights, training settings and evaluation settings (all provisional)
data/       download script; raw/ is gitignored
docs/       status, reproducibility runbook and related-work notes
features/   beat, motion and CLIP extractors + validated cache I/O -> features/cache/
rewards/    one file per reward, weighted sum, TRL GRPOTrainer adapter
prompts/    prompt builder (visible fields only) and decision-dataset builder
tests/      reward, cache/dataset, prompt-leakage, feature, rating, training and eval tests
agent_tools/ tool registry (OpenAI/Qwen function-calling schemas) and the fuse_* tools
fuse/       vendored Fuse app: FastAPI backend + React UI; outputs land in fuse/backend/outputs/
eval/       sanity check plus evaluation harness: metrics, baselines, statistics, latency, cost
rater_app/  human-rating task builder, local server, storage, export and analysis
train/      GRPO/best-of-N SFT scaffolding plus the policy-prediction exporter
notebooks/  not started; see docs/BACKLOG.md
```
