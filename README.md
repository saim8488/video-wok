# video-wok

Agentic short-form clip composer trained with RLVR.

A small LLM (Qwen3-1.7B, 4-bit LoRA, GRPO) makes one editing decision: for a beat segment of a music track,
it picks one of K=4 candidate clips and a start offset, and outputs `{"clip": 2, "start": 1.5}`.

The policy sees only cheap text: captions, durations, coarse motion buckets, beat strength and segment duration.
Rewards are computed from the real media, which the model never sees: CLIP similarity, motion energy, duration fit and cut alignment.
The model has to learn to predict what the expensive signals would say.

- Status and next steps: [docs/BACKLOG.md](docs/BACKLOG.md)
- Related work and how this differs from RefineCut: [docs/related_work.md](docs/related_work.md)

## Setup

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv -r requirements.txt
.venv/Scripts/python -m pytest -q        # Linux/macOS: .venv/bin/python
```

## Data

```bash
bash data/download_data.sh          # MSR-VTT + FMA small, ~9.7 GB, into data/raw/
bash data/download_data.sh --all    # + QVHighlights annotations, RefineCut-Bench metadata
```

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
```

## Layout

```
configs/    reward weights and ablations
data/       download script; raw/ is gitignored
features/   beat, motion (CLIP embeddings: TODO) extractors -> features/cache/
rewards/    one file per reward, weighted sum, TRL GRPOTrainer adapter
prompts/    prompt builder (visible fields only)
tests/      reward unit tests, prompt-leakage guard, feature tests
train/ eval/ rater_app/ notebooks/   not started
```
