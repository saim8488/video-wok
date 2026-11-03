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
| CutVerse | arXiv 2026 | [arXiv 2605.19484](https://arxiv.org/abs/2605.19484) | Benchmark scored mainly on whole-task success. Its milestone metric gives partial credit, but not for individual editing micro-decisions. Supports evaluating isolated micro-decisions. (Corrected 2026-11-03: A1 said "whole tasks only".) |
| DeepSeek-R1 | Nature 2025 | [arXiv 2501.12948](https://arxiv.org/abs/2501.12948) | GRPO, plus rule-based rewards instead of neural RMs to avoid reward hacking. R1-Zero AIME 2024 pass@1: 15.6% → 71.0% in arXiv v1 (cited in A1), 77.9% in v2 and the Nature version (cited in A2). |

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

Cite RefineCut as the closest offline work and contrast with it directly.

## Zhao et al. changes it again (2026-10-31)

[arXiv 2610.35497](https://arxiv.org/abs/2610.35497) (ICLR 2027 submission, under review) trains online GRPO on movie-trailer editing.
The old "first online RLVR for an editing decision" claim no longer holds, so drop "first" altogether.
A keyword check of their text found no study comparing the rewards with human ratings. Confirm this by reading the paper before relying on it.

| | Zhao et al. | This project |
|---|---|---|
| Decision | Multi-turn agent, 15-87 turns per task | One decision: a clip and a start offset for one beat segment |
| Policy input | Inspects the media through tools | Cheap text only; never sees the media |
| Reward | Match to the released trailer, plus Gemini judge scores (Fine Cut is judge-only) | Computed from the media: CLIP, motion, duration, cut alignment; no reference, no judge |
| Model | Qwen3.5-9B, 4 policy GPUs | Qwen3-1.7B, 4-bit, 8 GB VRAM |
| Domain | Movie trailers | Short-form social |

Their results support this design. Outcome-only GRPO improved every task type, finer-grained credit added at most 10.4% on the shorter tasks, and fixed LLM-judged process rewards led to reward hacking.

Suggested claim: *"Among the studies reviewed, none trains an LLM editing decision online using only rewards computed from the video and audio, with no reference edit or LLM judge, and tests those rewards against human ratings. We study this for a single clip-and-timing decision with a 1-2B model."*

## Things to check in the papers next (not done)

- **VideoAgent's beat module.** The arXiv abstract doesn't name a "RhythmDetector". Check the repo before citing that name.
- **RefineCut's music features.** If `music/music_features.json` contains beat times and energy for 499 tracks, it may save some FMA work. The license is CC BY-NC, so it's fine for research but must be cited.
- **RefineCut-Bench as an OOD test set.** Its clips come with `motion_intensity` and captions, but its raw media aren't redistributed. Check whether the sources can be downloaded.
- **EditDuet's numbers.** The 86.9% preference and 8.2% failure figures come from a secondary summary. Confirm them against the paper before quoting.
