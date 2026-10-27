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
bash data/download_data.sh          # MSR-VTT + FMA small, ~9.7 GB, into data/raw/
bash data/download_data.sh all      # + QVHighlights annotations, RefineCut-Bench metadata
```

The targets `msrvtt`, `fma` and `extra` fetch one dataset each. MSR-VTT and FMA come from different hosts, so running `msrvtt` and `fma` in two shells roughly halves the wait.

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

## Layout

```
configs/    reward weights and ablations
data/       download script; raw/ is gitignored
features/   beat, motion (CLIP embeddings: TODO) extractors -> features/cache/
rewards/    one file per reward, weighted sum, TRL GRPOTrainer adapter
prompts/    prompt builder (visible fields only)
tests/      reward unit tests, prompt-leakage guard, feature tests, tool registry
agent_tools/ tool registry (OpenAI/Qwen function-calling schemas) and the fuse_* tools
fuse/       vendored Fuse app: FastAPI backend + React UI; outputs land in fuse/backend/outputs/
train/ eval/ rater_app/ notebooks/   not started
```
