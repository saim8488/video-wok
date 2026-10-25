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

## Next, in order

1. **Run `bash data/download_data.sh`** and the two feature extractors on the real data. Spot-check motion on 10 MSR-VTT clips by eye.
2. **`features/clip_embed.py`**: open_clip ViT-B/32. Sample 4-8 frames per clip, take the mean embedding and L2-normalise it. Also embed the caption text. This needs a torch CUDA install.
3. **`prompts/build_dataset.py`**:
   - Sample (track, segment) pairs and an MSR-VTT caption.
   - Pick 1 matching clip, 1-2 hard distractors (nearest by caption-text embedding) and 1-2 random clips.
   - Shuffle the candidate order, emit `DecisionRecord`s, and split 80/10/10 **by source video and track**.
   - Add a test that no video or track appears in two splits.
4. **Wire `configs/rewards.yaml`** into the reward params. Right now the defaults are hard-coded in `rewards/*.py`.
5. **Heuristic baseline** (`eval/heuristic.py`): argmax of the total reward over the clip × a start grid. Then measure how often the heuristic picks the "matching" clip. If it's above ~95%, the distractors are too easy.
6. **Sanity check before any training:**
   - Do random and always-first floors score clearly below the heuristic?
   - Does a prompted Qwen3-1.7B with `enable_thinking=False` produce parseable JSON?
7. **Rater app and RQ1** (Phase 4).
8. **GRPO** (Phase 5): start from Unsloth's Qwen3 (4B) GRPO notebook and swap in `unsloth/Qwen3-1.7B-unsloth-bnb-4bit`. Pass `make_reward_funcs(store, [...])` and `reward_weights`.

## Known simplifications to revisit

- The semantic reward uses one mean embedding for the whole clip and ignores `start`. Switch to embeddings over the chosen window if RQ1 shows it matters.
- The energy reward compares mean window motion with the beat strength of a single segment. A whole-montage version (Spearman across segments) belongs in eval.
- The cut-alignment reward assumes the beat falls at the start of the segment, which is how `features.audio_beats.segments` builds segments.
