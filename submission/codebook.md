# Codebook

Variables in the dataset export (`data/*_records.jsonl`), the prediction files and the result files (`results/*.csv`).

## 1. Decision records (`data/{train,val,test}_records.jsonl`)

One line per decision. 2,400 train, 300 validation and 300 test records.

| Field | Type | Range / values | Shown to the model? | Meaning |
|---|---|---|---|---|
| `record_id` | string | `train-000000` ... | no | Unique record id |
| `split` | string | train, val, test | no | Split, assigned by `md5(video id, track id) % 10` (80/10/10) |
| `storyboard_text` | string | | yes | One MSR-VTT caption of the target video (the shot we want) |
| `beat_strength` | float | 0 to 1 | yes | Strength of the beat that starts the segment, as a percentile rank over the training split (0 = soft, 1 = hard hit) |
| `target_duration` | float | seconds | yes | Length of the two-beat segment the clip must fill (`d` in the paper) |
| `candidates[i].caption` | string | | yes | A *different* caption of candidate video `i` |
| `candidates[i].duration` | float | seconds | yes | Length of candidate video `i` (`D_c`) |
| `candidates[i].motion_bucket` | string | low, medium, high | yes | Tertile of the clip's mean normalised motion |
| `candidate_video_ids` | list of 4 strings | MSR-VTT ids | no | Source videos of the four candidates, in prompt order |
| `track_id` | string | FMA-small id | no | Source music track |
| `segment_start` | float | seconds | no | Start of the two-beat segment in the track |
| `target_video_id` | string | MSR-VTT id | no | Video whose caption is the storyboard line |
| `target_index` | int | 0 to 3 | no | Position of the target among the candidates. Used only for clip accuracy; never used in training |

Hidden features (not in the export, recomputed by `features/`): CLIP ViT-B/32 and SigLIP embeddings of every clip and caption, the per-frame motion curve (mean absolute difference of 64x64 greyscale frames at 3 fps, quantile-normalised with training-split statistics), and librosa beat times and strengths.

Missing values: none in the records. Four FMA tracks with fewer than 3 beats were removed before records were built.

## 2. Model answer and predictions (`runs/**/<policy>_predictions.jsonl`)

| Field | Meaning |
|---|---|
| `record_id` | Record the prediction is for |
| `completion` | Raw model text; parsed as `{"clip": int 0-3, "start": float seconds}` |
| `latency_s` | Time to generate the answer (s) |
| `source`, `model` | Labels of the policy |

An answer that cannot be parsed gets reward -1.

## 3. Policy results (`results/policy_results.csv`)

| Column | Meaning |
|---|---|
| `split` | val (Sample 1, used for all choices) or test (Sample 2, scored once) |
| `policy` | `first` (always clip 0, start 0), `random`, `base` (prompted Qwen3-1.7B), `sft_best_of_8`, `dpo_s0/1/2` (reward-ranked DPO, seeds 0-2), `grpo_sum` (GRPO, sum then normalise), `grpo_mo` (MO-GRPO, normalise then sum), `grpo_mo_from_dpo`, `target_clip` and `reward_oracle` (read hidden data; references, not policies) |
| `mean_reward` | Mean total reward R over 300 records (range -1 to 1) |
| `ci_low`, `ci_high` | 95% percentile bootstrap interval, 2,000 resamples |
| `clip_accuracy` | Share of records where the policy picked the target clip |
| `semantic`, `cut` | Mean semantic and cut-alignment reward components (0 to 1) |
| `latency_p50_s` | Median seconds per decision on one RTX 3060 Ti |
| `is_reference` | 1 if the row reads hidden data |

## 4. Paired results (`results/paired_results.csv`)

| Column | Meaning |
|---|---|
| `pair` | `a - b`: first policy minus second, on the same records |
| `diff`, `ci_low`, `ci_high` | Mean paired reward difference and its 95% bootstrap interval |
| `wins`, `losses`, `ties` | Records where `a` scores higher, lower or equal |
| `fixes`, `breaks` | Records where `a` picks the target and `b` does not, and the reverse |

## 5. Other files

- `results/siglip_val.csv`: the same validation predictions rescored with SigLIP instead of CLIP (`clip_mean_reward`, `siglip_mean_reward`, `siglip_semantic`).
- `results/robustness.csv`: one component changed at a time, with the effect and the date of the run in `docs/RESULTS.md`.

## Reward components (all in [0, 1])

| Name | Weight | Meaning |
|---|---|---|
| `r_sem` | 0.4 | CLIP similarity of the chosen clip to the storyboard line, min-max scaled over the four candidates |
| `r_en` | 0.2 | 1 - |mean motion in the chosen window - beat strength| |
| `r_dur` | 0.2 | Enough footage after the start to fill the segment |
| `r_cut` | 0.1 | Closeness of the start to a strong motion onset, relative to the clip's other valid starts |
| `r_fmt` | 0.1 | 1 for a bare JSON answer, 0.5 for JSON inside extra text |
