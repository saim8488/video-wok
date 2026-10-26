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

- `features/clip_embed.py`: open_clip ViT-B/32 (laion2b). One mean embedding per clip from 8 frames, plus every caption. Run on 2026-10-25.
- `prompts/build_dataset.py`: hash-based 80/10/10 split by video and by track, 2 hard distractors plus 1 random clip, and the matching clip shown with a different caption from the storyboard line. Tests are in `tests/test_build_dataset.py`.
- `download_data.sh` now takes `msrvtt` / `fma` / `extra` / `all` targets.
- All data downloaded: MSR-VTT (10,000 videos) and FMA small (8,000 tracks, sha1 OK).
- Features cached in `features/cache/`:
  - **Beats:** 7,994 tracks. 6 FMA files are corrupt and were skipped. Strengths are unclipped and rank-normalised in the builder, with ties sharing the middle rank.
  - **Motion:** 10,000 clips.
  - **CLIP:** 10,000 videos and 167,733 captions. Text-to-video R@1 is 32.9 on 1,000 videos, in line with zero-shot ViT-B/32.
- **The MSR-VTT mirror is 3 fps, 298x224.** We decided to keep it, so cut-alignment sigma was widened from 0.25 s to 0.5 s. Fetch a full-fps copy only if RQ1 shows cut timing matters.
- **Test-1k videos have only one caption on this mirror,** so the builder can't use them. Records are drawn from the other 9,000 videos.
- **Dataset** in `data/processed/` (gitignored): 2,400 train, 300 val, 300 test. Rebuild with `python -m prompts.build_dataset --n 3000`.
- **`eval/sanity_check.py`** on val:
  - The full-reward heuristic picks the matching clip 77.7% of the time (semantic-only: 79.0%), so the distractors are hard enough.
  - Mean reward without the format term: heuristic 0.857, random 0.546, always-first 0.543.
  - Beat strength median is 0.51, and window motion median is 0.51 at random starts.

## Done (2026-10-26)

- **Fuse vendored into `fuse/`** (backend, React UI and docs, from Fuse commit `76a534e`). It shares the repo venv (`requirements-fuse.txt`). Its local media (`backend/assets/presets`, voices, brand kits, ~16 GB) and model cache stay in the standalone Fuse folder and aren't copied.
- **`agent_tools/`**: a tool registry with OpenAI/Qwen-style schemas and `call()` returning errors as observations. Fifteen `fuse_*` tools wrap the Studio and Brand router functions. `tests/test_agent_tools.py` checks the schemas against the function signatures. The current benchmarks don't touch any of this.

## Next, in order

1. **Wire `configs/rewards.yaml`** into the reward params. Right now the defaults are hard-coded in `rewards/*.py`.
2. **Prompted baseline:** check that Qwen3-1.7B with `enable_thinking=False` produces parseable JSON on val, and score it with `eval/sanity_check` helpers. This is the "before training" point.
3. **Rater app and RQ1** (Phase 4).
4. **GRPO** (Phase 5): start from Unsloth's Qwen3 (4B) GRPO notebook and swap in `unsloth/Qwen3-1.7B-unsloth-bnb-4bit`. Pass `make_reward_funcs(store, [...])` and `reward_weights`.

## Known simplifications to revisit

- The semantic reward uses one mean embedding for the whole clip and ignores `start`. Switch to embeddings over the chosen window if RQ1 shows it matters.
- The energy reward compares mean window motion with the beat strength of a single segment. A whole-montage version (Spearman across segments) belongs in eval.
- The cut-alignment reward assumes the beat falls at the start of the segment, which is how `features.audio_beats.segments` builds segments.
