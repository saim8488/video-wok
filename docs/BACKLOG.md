# Backlog

This file records what's done in the first ~2-hour pass and what comes next, in order.

## Done (2026-10-24)

- Repo layout, `pyproject.toml`, `requirements.txt`, `.gitignore` for data and caches.
- `data/download_data.sh`: MSR-VTT (HF mirror `friedrichor/MSR-VTT`) and FMA, with sha1 checks. `--all` adds QVHighlights annotations and RefineCut-Bench metadata. Every URL returned HTTP 200. **The full download hasn't been run** (~9.7 GB).
- `rewards/`: the format, semantic, energy, duration and cut-alignment rewards, a weighted sum, and a TRL `GRPOTrainer` adapter that gives one function per component.
- `prompts/build_prompt.py`: a text-only prompt built from `DecisionRecord.visible_view()`.
- `features/audio_beats.py` (librosa) and `features/motion.py` (frame difference). Tested on synthetic media only.
- `tests/`: 34 tests covering hand-built good and bad decisions for each reward, a prompt-leakage guard, and features on a click track and a moving-square video.
- `docs/related_work.md`: verified links and the RefineCut positioning.

## Done (2026-10-25)

- `features/clip_embed.py`: open_clip ViT-B/32 (laion2b). One mean embedding per clip from 8 frames, plus every caption. **It hasn't been run yet**, because torch isn't installed in `.venv`.
- `prompts/build_dataset.py`: hash-based 80/10/10 split by video and by track, 2 hard distractors plus 1 random clip, and the matching clip shown with a different caption from the storyboard line. Six tests in `tests/test_build_dataset.py`.
- `download_data.sh` now takes `msrvtt` / `fma` / `extra` / `all` targets.
- Downloads were stopped on purpose. Only the MSR-VTT caption JSON files are in `data/raw/msrvtt/`. A partial `fma_metadata.zip.part` remains, and the next run resumes it.

## Next, in order

1. **Install torch (cu126) and open_clip**, then embed the captions. The caption JSON files are already downloaded.
2. **Download the media:** run `bash data/download_data.sh msrvtt` and `... fma` in two shells. That's about 1 MB/s from HF, so roughly 40 min for MSR-VTT and about 2 h for FMA.
3. **Run the motion, CLIP-video and beat extractors.** Spot-check motion on 10 MSR-VTT clips by eye.
4. **Run `prompts.build_dataset`** on the real features.
5. **Wire `configs/rewards.yaml`** into the reward params. Right now the defaults are hard-coded in `rewards/*.py`.
6. **Heuristic baseline** (`eval/heuristic.py`): argmax of the total reward over the clip × a start grid. Then measure how often the heuristic picks the "matching" clip. If it's above ~95%, the distractors are too easy.
7. **Sanity check before any training:**
   - Do random and always-first floors score clearly below the heuristic?
   - Does a prompted Qwen3-1.7B with `enable_thinking=False` produce parseable JSON?
8. **Rater app and RQ1** (Phase 4).
9. **GRPO** (Phase 5): start from Unsloth's Qwen3 (4B) GRPO notebook and swap in `unsloth/Qwen3-1.7B-unsloth-bnb-4bit`. Pass `make_reward_funcs(store, [...])` and `reward_weights`.

## Known simplifications to revisit

- The semantic reward uses one mean embedding for the whole clip and ignores `start`. Switch to embeddings over the chosen window if RQ1 shows it matters.
- The energy reward compares mean window motion with the beat strength of a single segment. A whole-montage version (Spearman across segments) belongs in eval.
- The cut-alignment reward assumes the beat falls at the start of the segment, which is how `features.audio_beats.segments` builds segments.
