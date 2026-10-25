# Related work: verified links and positioning

These are the papers from `agentic literature review.pdf`, each checked on arXiv or its venue page (2026-10-24).
"Relevance" says what each one means for this project.

| Paper | Venue | Link | Relevance |
|---|---|---|---|
| **Plans You Can Check (RefineCut)**, Wang et al. | EMNLP 2026 | [arXiv 2608.25622](https://arxiv.org/abs/2608.25622) · [code](https://github.com/Lancelot-wy/RefineCut) · [bench](https://huggingface.co/datasets/Randallhy/RefineCut-Bench) | **Closest prior work. Read it first.** |
| VideoAgent, Zhou et al. (HKUDS) | EMNLP 2026 | [arXiv 2606.23327](https://arxiv.org/abs/2606.23327) · [code](https://github.com/HKUDS/VideoAgent) | Baseline system and cost story ("LLM call at every step"). |
| RLVRR: From Verifiable Dot to Reward Chain | ICLR 2026 | [arXiv 2601.18533](https://arxiv.org/abs/2601.18533) | Precedent for splitting rewards into content and style for open-ended RLVR. |
| RLSVR / SpyRL | COLM 2026 | [arXiv 2607.23802](https://arxiv.org/abs/2607.23802) | Self-verifiable rewards via task transformation. Mostly framing. |
| EditDuet, Sandoval-Castañeda et al. (Adobe) | SIGGRAPH 2025 | [arXiv 2509.10761](https://arxiv.org/abs/2509.10761) | LLM editor and critic. Shows the editor relies on CLIP search (top-5). |
| LAVE, Wang et al. | IUI 2024 | [arXiv 2402.10294](https://arxiv.org/abs/2402.10294) | Motivating failure: trimming fails on motion and brightness that captions miss. |
| Thinking on Shots (MMLVE) | arXiv 2026 | [arXiv 2608.26809](https://arxiv.org/abs/2608.26809) | Inference-only VLM feedback loop with no learning. Contrast for "we train". |
| CutVerse | arXiv 2026 | [arXiv 2605.19484](https://arxiv.org/abs/2605.19484) | Benchmark that scores whole tasks only. Supports evaluating isolated micro-decisions. |
| DeepSeek-R1 | Nature 2025 | [arXiv 2501.12948](https://arxiv.org/abs/2501.12948) | GRPO, plus rule-based rewards instead of neural RMs to avoid reward hacking. |

## RefineCut changes the novelty claim

The implementation plan's contribution #2 was "first RLVR training of a video-editing decision model".
RefineCut already trains an open-weight planner (Qwen3-8B + LoRA) for video editing against a deterministic verifier,
with a benchmark of 7,971 captioned clips and 499 music tracks that include beat times and energy.

Here is what RefineCut does **not** do, which is where this project can stand:

| | RefineCut | This project |
|---|---|---|
| Training | Offline: verifier-replayed SFT, then **DPO**. The authors say it is not online RL. | **Online GRPO** (RLVR) |
| What the verifier checks | Structural ledger: durations, transitions, beat sync against metadata, inclusion/exclusion, pacing. **It doesn't run CLIP, motion, or audio analysis.** | Rewards **computed from the media**: CLIP similarity, frame-difference motion, onset alignment |
| Teachers | GPT-5.4, Qwen3-Max, DeepSeek-V4-Pro trajectories | None. The reward alone drives learning. |
| Model size | 8-9B | 0.6-4B on 8 GB VRAM |
| Reward validation against humans | Rubric plus a separate rendered-quality evaluation | **RQ1: per-signal correlation with human ratings** |

Their limitations section says raw-pixel perception is future work. The project's media-derived rewards are exactly that gap.

Suggested claim: *"First online RLVR for an editing decision using rewards computed from the video and audio,
with a human-validated reward study, at the 1-2B scale."*
Cite RefineCut as the closest work and contrast with it directly.

## Things to check in the papers next (not done)

- **VideoAgent's beat module.** The arXiv abstract doesn't name a "RhythmDetector". Check the repo before citing that name.
- **RefineCut's music features.** If `music/music_features.json` contains beat times and energy for 499 tracks, it may save some FMA work. The license is CC BY-NC, so it's fine for research but must be cited.
- **RefineCut-Bench as an OOD test set.** Its clips come with `motion_intensity` and captions, but its raw media aren't redistributed. Check whether the sources can be downloaded.
- **EditDuet's numbers.** The 86.9% preference and 8.2% failure figures come from a secondary summary. Confirm them against the paper before quoting.
