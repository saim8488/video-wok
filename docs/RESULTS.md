# First real-data results (2026-11-07)

These are the first runs on the real MSR-VTT + FMA data: one run per configuration,
one seed, scored on the 300 validation records. Reward weights are still
provisional and RQ1 (agreement with human ratings) is not answered. The test split
was used once, on 2026-11-12, for the final policies (see the last section). Run
outputs live under `runs/` (gitignored).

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

## Clip-relative cut reward and final runs (2026-11-12)

The cut reward now scores a start against the other valid starts in the same clip,
so a fixed offset earns about what a random start does (0.13-0.20 vs 0.146) instead
of 0.24-0.35. All earlier predictions were rescored under it; the numbers in the
tables above use the old cut reward and are not comparable with this section.

Six policies were trained one at a time (`scripts/run_final.sh`, 4 h 18 min in
total): DPO with seeds 0/1/2 (settings as on 2026-11-11, pairs rebuilt with the
new reward), GRPO from the base model with TRL's default `sum_then_normalize`
(`grpo_sum`) and with MO-GRPO `normalize_then_sum` (`grpo_mo`), and MO-GRPO
continuing from the `dpo_s0` adapter (`grpo_mo_dpo`). GRPO runs are 500 steps,
seed 0; only DPO has more than one seed.

### Validation (300 records, clip-relative cut reward)

| Policy | Mean reward (95% CI) | Clip acc. | Semantic | Cut | p50 latency |
|---|---|---|---|---|---|
| first | 0.618 (0.601-0.638) | 0.213 | - | - | - |
| random | 0.657 (0.638-0.677) | 0.300 | - | - | - |
| base Qwen3-1.7B | 0.738 (0.721-0.754) | 0.567 | 0.758 | 0.011 | 0.67 s |
| best-of-8 SFT (2026-11-07) | 0.735 (0.719-0.752) | 0.533 | 0.748 | 0.018 | 1.05 s |
| GRPO retrained (2026-11-07) | 0.753 (0.736-0.769) | 0.580 | 0.761 | 0.135 | 0.93 s |
| DPO seed 0 | 0.761 (0.746-0.776) | 0.633 | 0.806 | 0.031 | 1.03 s |
| DPO seed 1 | 0.761 (0.746-0.775) | 0.623 | 0.809 | 0.019 | 1.05 s |
| DPO seed 2 | 0.754 (0.738-0.770) | 0.607 | 0.788 | 0.025 | 1.08 s |
| GRPO, sum_then_normalize | 0.752 (0.735-0.769) | 0.567 | 0.751 | 0.141 | 1.03 s |
| MO-GRPO, normalize_then_sum | 0.733 (0.717-0.750) | 0.527 | 0.722 | 0.071 | 1.01 s |
| MO-GRPO from DPO seed 0 | 0.749 (0.733-0.764) | 0.610 | 0.788 | 0.001 | 0.92 s |
| target_clip (hidden) | 0.805 (0.795-0.814) | 1.000 | - | - | - |
| reward_oracle (hidden) | 0.952 (0.949-0.956) | 0.780 | - | - | - |

Across the three DPO seeds the mean reward is 0.759 (0.754-0.761) and clip accuracy
0.621 (0.607-0.633), so the DPO gain over base is not one lucky seed.

Paired differences on the same records (`python -m eval.compare`, 2,000 bootstrap
resamples; W/L/T are per-record reward wins/losses/ties; clip fixes/breaks count
records where the first policy gets the hidden target clip right and the second
wrong, and the reverse):

| Pair | Mean diff (95% CI) | W/L/T | Clip fixes/breaks |
|---|---|---|---|
| DPO s0 - base | +0.024 (+0.012 to +0.035) | 80/33/187 | 28/8 |
| DPO s1 - base | +0.023 (+0.011 to +0.036) | 93/46/161 | 28/11 |
| DPO s2 - base | +0.016 (+0.005 to +0.027) | 77/46/177 | 21/9 |
| GRPO sum - base | +0.014 (+0.005 to +0.025) | 185/112/3 | 7/7 |
| MO-GRPO - base | -0.004 (-0.017 to +0.007) | 149/119/32 | 8/20 |
| MO-GRPO from DPO - base | +0.011 (+0.000 to +0.022) | 60/60/180 | 22/9 |
| DPO s0 - GRPO sum | +0.009 (-0.003 to +0.021) | 133/163/4 | 26/6 |
| DPO s0 - MO-GRPO | +0.028 (+0.013 to +0.042) | 138/120/42 | 46/14 |
| MO-GRPO from DPO - DPO s0 | -0.012 (-0.019 to -0.005) | 48/108/144 | 5/12 |
| MO-GRPO - GRPO sum | -0.019 (-0.032 to -0.006) | 98/144/58 | 11/23 |

Reading:

- All three DPO seeds beat base; the gain is clip choice (21-28 target clips fixed
  vs 8-11 broken), not timing. The cut reward stays near base (0.02-0.03).
- GRPO (`sum_then_normalize`) also beats base, but almost entirely through the cut
  component (0.141 vs 0.011): it keeps base's clip on 276/300 records and fixes as
  many target clips as it breaks (7/7). With the constant-offset loophole closed,
  it now has to learn per-clip timing, and does to a degree.
- DPO s0 vs GRPO sum is not separable on mean reward (CI crosses 0). They win in
  different ways: DPO on semantic (clip choice), GRPO on cut (timing).
- MO-GRPO from the base model is worse than the default aggregation and does not
  beat base. Normalising each reward before summing gives the near-constant
  format/duration rewards as much weight as semantic and cut, and it lost clip
  accuracy (20 target clips broken, 8 fixed).
- Continuing MO-GRPO from the DPO adapter loses part of what DPO gained (-0.012)
  and its cut reward falls to 0.001. So stacking GRPO on DPO did not help here.

### SigLIP robustness check

`scripts/run_siglip_check.sh` re-embedded every clip and caption with
`google/siglip-base-patch16-224` and rescored the same saved predictions with the
semantic reward computed from SigLIP instead of CLIP; nothing was retrained.
Results in `runs/eval_v3_siglip/`.

| Policy | CLIP mean reward | SigLIP mean reward | SigLIP semantic |
|---|---|---|---|
| base | 0.738 | 0.732 | 0.743 |
| DPO s0 / s1 / s2 | 0.761 / 0.761 / 0.754 | 0.755 / 0.757 / 0.749 | 0.792 / 0.799 / 0.777 |
| GRPO sum | 0.752 | 0.748 | 0.740 |
| MO-GRPO | 0.733 | 0.733 | 0.721 |
| MO-GRPO from DPO | 0.749 | 0.743 | 0.774 |

The ranking is unchanged and every paired difference keeps its sign and its
significance call: DPO s0/s1/s2 - base +0.023/+0.025/+0.017 (all CIs above 0),
GRPO sum - base +0.016 (+0.006 to +0.026), MO-GRPO - base +0.001 (-0.010 to
+0.012), DPO s0 - GRPO sum +0.007 (-0.005 to +0.020), MO-GRPO from DPO - DPO s0
-0.012 (-0.020 to -0.005). So the DPO gain in semantic score is not specific to the
CLIP encoder the training reward used. Both encoders are frozen proxies; this is
not a substitute for human ratings.

### Test split (300 records, run once)

The policies were fixed on validation before the test split was touched;
`scripts/run_test.sh` exported and scored them once (34 min). `grpo_mo_dpo` was
left out because validation already showed it below DPO s0. Results in
`runs/eval_test/`. All six parse 100% of records.

| Policy | Mean reward (95% CI) | Clip acc. | Semantic | Cut | p50 latency |
|---|---|---|---|---|---|
| first | 0.632 (0.614-0.652) | 0.267 | - | - | - |
| random | 0.659 (0.640-0.678) | 0.227 | - | - | - |
| base Qwen3-1.7B | 0.730 (0.713-0.746) | 0.537 | 0.747 | 0.011 | 0.65 s |
| DPO seed 0 | 0.749 (0.734-0.764) | 0.613 | 0.799 | 0.020 | 1.05 s |
| DPO seed 1 | 0.754 (0.739-0.769) | 0.607 | 0.804 | 0.021 | 1.09 s |
| DPO seed 2 | 0.752 (0.737-0.767) | 0.610 | 0.799 | 0.020 | 1.08 s |
| GRPO, sum_then_normalize | 0.755 (0.738-0.771) | 0.570 | 0.763 | 0.135 | 1.06 s |
| MO-GRPO, normalize_then_sum | 0.735 (0.718-0.751) | 0.533 | 0.732 | 0.058 | 1.08 s |
| target_clip (hidden) | 0.799 (0.787-0.810) | 1.000 | - | - | - |
| reward_oracle (hidden) | 0.946 (0.941-0.950) | 0.780 | - | - | - |

| Pair | Mean diff (95% CI) | W/L/T | Clip fixes/breaks |
|---|---|---|---|
| DPO s0 - base | +0.019 (+0.007 to +0.032) | 67/52/181 | 30/7 |
| DPO s1 - base | +0.024 (+0.013 to +0.037) | 87/59/154 | 31/10 |
| DPO s2 - base | +0.023 (+0.012 to +0.034) | 74/62/164 | 27/5 |
| GRPO sum - base | +0.025 (+0.016 to +0.035) | 181/113/6 | 12/2 |
| MO-GRPO - base | +0.005 (-0.007 to +0.016) | 155/105/40 | 12/13 |
| DPO s0 - GRPO sum | -0.006 (-0.019 to +0.008) | 118/172/10 | 23/10 |
| DPO s0 - MO-GRPO | +0.014 (-0.001 to +0.030) | 101/140/59 | 40/16 |
| MO-GRPO - GRPO sum | -0.020 (-0.033 to -0.008) | 110/134/56 | 9/20 |

What holds on test:

- All three DPO seeds beat base (+0.019 to +0.024, all CIs above 0) and raise clip
  accuracy from 0.537 to 0.607-0.613, fixing 27-31 target clips for 5-10 broken.
  This replicates the validation result across seeds and on held-out records.
- GRPO (`sum_then_normalize`) also beats base, by +0.025, through timing (cut
  0.135 vs 0.011) with a small clip-accuracy gain (0.570). On test it is level
  with DPO on mean reward; DPO s0 - GRPO sum is -0.006 and the CI crosses 0.
  Validation had DPO slightly ahead (+0.009, also crossing 0), so the two methods
  are not separable on the total reward. They improve different components:
  DPO the clip choice, GRPO the start offset. Only GRPO has a single seed.
- MO-GRPO does not beat base on test either and is below the default aggregation
  (-0.020).
- Latency: the fine-tuned policies have a p50 of ~1.05-1.09 s against 0.65 s for
  base on the same GPU.

The test split has now been used and should not be used again for model choice.

## Open next steps

- Human ratings for RQ1; the reward weights are still provisional.
- GRPO for clip choice still needs an exploration fix (see the semantic-only
  ablation); DPO is the method that moves clip choice.
- MO-GRPO with per-reward weights that down-weight the near-constant format and
  duration rewards.
- Expose the DPO policy as an agent tool.
