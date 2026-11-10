# First real-data results (2026-11-07)

These are the first runs on the real MSR-VTT + FMA data: one run per configuration,
one seed, scored on the 300 validation records. Reward weights are still
provisional and RQ1 (agreement with human ratings) is not answered. The test split
has not been used. Run outputs live under `runs/` (gitignored).

## Setup

- Qwen3-1.7B, 4-bit NF4 + LoRA r=16, thinking mode off, settings in `configs/train.yaml`.
- RTX 3060 Ti 8 GB, Windows 10, Python 3.12.14, torch 2.8.0+cu126, transformers 5.22.1,
  TRL 1.17.1, PEFT 0.21.2, bitsandbytes 0.50.2.
- Run times: best-of-8 target selection 3 h 38 min (2,400 records); SFT 300 steps
  18.5 min; GRPO 500 steps ~44 min; prediction export 4-6 min per policy.
  Whole-GPU memory in use during training was ~3.6-3.9 GB (includes the desktop).

## Motion artifact found and fixed

The first GRPO run answered `"start": 0.7` for 290/300 records and gained only on
the cut component. Cause: the 3 fps MSR-VTT mirror often has near-duplicate first
frames (first frame difference ~0.15x a clip's typical one; < 0.1x in 41% of 300
videos checked), and the cache stored 0 for frame 0. Every clip showed a fake onset
at 0.67 s, the strongest onset in 33% of validation clips.

Fix: `features.motion.pad_leading` overwrites the first two samples with the third,
both at extraction and when `prompts.build_dataset` loads existing caches. The
dataset was rebuilt with `--audio features/cache/audio_valid` (a copy of the audio
cache without 4 tracks that have fewer than 3 beats; the builder now rejects them).
All 300 validation records are unchanged; 25/1,200 motion buckets changed. The best
fixed start offset now gets a mean cut reward of 0.36 instead of 0.67.

## Validation results after the fix

| Policy | Mean reward (95% CI) | Clip acc. | Semantic | Cut | p50 latency |
|---|---|---|---|---|---|
| first | 0.622 (0.604-0.641) | 0.213 | 0.468 | 0.032 | - |
| random | 0.670 (0.652-0.690) | 0.300 | 0.514 | 0.276 | - |
| base Qwen3-1.7B | 0.743 (0.727-0.759) | 0.567 | 0.758 | 0.066 | 0.67 s |
| best-of-8 SFT | 0.741 (0.725-0.758) | 0.533 | 0.748 | 0.079 | 1.05 s |
| GRPO, first run | 0.756 (0.739-0.773) | 0.540 | 0.736 | 0.246 | 1.07 s |
| GRPO, retrained after fix | 0.769 (0.752-0.784) | 0.580 | 0.761 | 0.293 | 0.93 s |
| reward-ranked DPO (2026-11-11) | 0.774 (0.760-0.789) | 0.637 | 0.819 | 0.097 | 1.01 s |
| target_clip (hidden) | 0.809 (0.798-0.818) | 1.000 | 0.935 | 0.034 | - |
| reward_oracle (hidden) | 0.953 (0.950-0.957) | 0.777 | 0.997 | 0.826 | - |

Paired differences (bootstrap over the same records): GRPO (fixed) - base
+0.025 (+0.013 to +0.038); GRPO (fixed) - SFT +0.027 (+0.013 to +0.041);
SFT - base -0.002 (-0.012 to +0.007).

## What GRPO actually learned

The retrained GRPO policy starts 198/300 clips at 5 s and most others at 7-12 s.
It picks the same clip as the base model 86% of the time; swapping in its clip
choices while keeping the base model's starts is worth +0.002 (-0.009 to +0.013).
Applying a fixed 5 s start to the base model's clips scores 0.767, and a fixed
1.5 s start scores 0.774. So the gain is a global timing rule, not better clip
selection. The best-of-8 SFT targets were selected with the pre-fix reward and
were not regenerated.

## Semantic-only GRPO ablation (2026-11-10, stopped early)

`configs/train_semantic_only.yaml` keeps only `semantic` and `format`. Two runs were
stopped after ~100 steps because they had almost no learning signal:

- temperature 0.9, 4 generations: `frac_reward_zero_std` 0.8-1.0 at every log step.
- temperature 1.2, 8 generations (same 8 completions per step): 0.7-1.0, entropy
  falling from 0.063 to 0.015; format reward stayed at 0.99-1.0.

In nearly every group all samples pick the same clip, so the group-relative
advantage is zero. Sampling more widely does not fix it because the clip token is
near-deterministic. The obstacle to learning clip choice with GRPO is exploration,
not the reward mix. (Force-killing the first run left `cublasLt64_12.dll` failing
to initialise in every new process until a reboot.)

## Reward-ranked DPO (2026-11-11)

`train/dpo.py` builds the contrast directly instead of sampling it. For each of the
2,400 training records, every candidate clip is scored with the full weighted
hidden reward at its best start offset (0.1 s grid). The best clip is `chosen`; a
random clip at least 0.05 lower is `rejected` (2,400 pairs, mean reward gap 0.28).
`meta["target_index"]` is never read, so the label stays held out; as a check,
`chosen` matches it for 64% of pairs and `rejected` for 9%. DPO: beta 0.1, lr 2e-5,
300 steps x 8 pairs (one epoch), LoRA as above, 27 min, ~3.9 GB in use. Preference
accuracy rose from 0.54 to ~0.72 and margins from 0.03 to ~0.7.

On validation (row in the table above), DPO is the first policy whose clip choice
beats the base model: 0.637 vs 0.567 clip accuracy. Against the target it fixes 32
base errors and breaks 11 (sign test p ~ 0.002). Paired reward difference DPO -
base is +0.031 (+0.018 to +0.044). Taking DPO's clips with the base model's start
offsets is worth +0.025 (+0.014 to +0.038) of that, against +0.002 for GRPO, so the
gain comes from clip selection. It keeps the same clip as base 82% of the time, no
longer favours clip 0 (picks 76/87/79/58 over indices 0-3), and does not exploit
the cut reward (0.097). Starts are mostly 0.0 s (127) and 0.5 s (97). One seed; the
reward oracle's clip accuracy (0.777) leaves headroom.

## Open next steps

- Make the cut reward clip-relative so a constant offset earns nothing.
- DPO: more seeds, a second epoch, harder negatives (base model's own wrong pick),
  and GRPO initialised from the DPO adapter.
- Stronger frozen text/video encoder (e.g. SigLIP) for the semantic reward caches.
- Human ratings for RQ1; expose the policy as an agent tool; final test-split numbers.
