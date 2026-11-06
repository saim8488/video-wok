# Human rating workflow (Phase 2)

This directory contains the workflow for collecting human quality ratings of
proposed clip decisions and comparing them with the hidden media rewards. It is
implemented and tested on synthetic records. **No human ratings have been
collected yet, so RQ1 is not complete.**

The workflow has four pieces:

| File | Purpose |
|---|---|
| `tasks.py` | Build rater-visible tasks and a private task index from `DecisionRecord`s. |
| `server.py` + `static/index.html` | Local HTTP app that shows tasks and captures ratings. |
| `storage.py` | Append-only JSONL persistence, validation, duplicate detection and CSV export. |
| `stats.py` / `analysis.py` | Ordinal Krippendorff's alpha, per-signal associations and a data-quality report. |

## What raters see (and what they cannot see)

`tasks.json` contains only the fields a rater needs:

- storyboard line
- beat strength
- segment duration
- candidate captions, durations and coarse motion buckets
- the proposed `(clip, start)` decision

It does **not** contain `record_id`, proposal source, CLIP embeddings, motion
curves, frame rates, reward component scores or the combined reward. The private
`task_index.json` maps the opaque task id back to the record and decision for
analysis. The rating server reads `tasks.json` and `ratings.jsonl` only; it never
loads the record pickle, `task_index.json` or reward scores.

Task proposals are a deterministic mix of a reward-oracle decision, the target
clip and random decisions (with the default `--per-record 3`). Proposal source
is stored only in the private index. Ratings therefore measure the proposed
decision, not the automatic score.

## Setup

From the repository root, on Python 3.12 (the supported environment):

```bash
.venv/Scripts/python -m pytest -q
```

Build tasks from the validation split. The records must have been produced by
`prompts.build_dataset`:

```bash
.venv/Scripts/python -m rater_app.tasks \
  --records data/processed/val.pkl \
  --out data/ratings \
  --per-record 3 \
  --seed 0
```

This writes:

- `data/ratings/tasks.json` — safe to show to raters
- `data/ratings/task_index.json` — private; keep it away from the rating server
- `data/ratings/tasks_manifest.json` — counts and proposal-source totals

`data/ratings/` is gitignored because it contains study data.

Start the local rating app:

```bash
.venv/Scripts/python -m rater_app.server \
  --tasks data/ratings/tasks.json \
  --ratings data/ratings/ratings.jsonl
```

Open <http://127.0.0.1:8000/>. Each rater enters an ID and rates the proposed cut
on a 1–5 scale. The page resumes from ratings already submitted under that ID.
Ratings are appended to `data/ratings/ratings.jsonl` immediately.

The server binds to `127.0.0.1` by default. It has no authentication and no TLS.
Use it only for supervised, local sessions. `--allow-remote` exists only for a
trusted private network; do not expose it to the internet.

Download all ratings as CSV from the “Download ratings CSV” link, or:

```bash
curl -o data/ratings/ratings.csv http://127.0.0.1:8000/api/export.csv
```

## Analysing the ratings

```bash
.venv/Scripts/python -m rater_app.analysis \
  --records data/processed/val.pkl \
  --tasks data/ratings/tasks.json \
  --index data/ratings/task_index.json \
  --ratings data/ratings/ratings.jsonl \
  --weights configs/rewards.yaml \
  --out data/ratings/analysis.json
```

The command prints a summary and writes a JSON report with:

- **Agreement**: ordinal Krippendorff's alpha over tasks with at least two
  ratings. With fewer than two such tasks, or with no rating variation, the
  report says `unavailable` rather than printing a misleading number.
- **Associations**: task-level Spearman and Pearson correlation between each
  reward component (`semantic`, `energy`, `duration`, `cut`, `format`, `total`)
  and the mean human rating for that task. Fewer than three paired tasks,
  constant signals or constant ratings produce an explicit `unavailable`
  status.
- **Counts and data quality**: valid, invalid and duplicate rating rows; tasks
  without ratings; ratings for unknown tasks; index entries without public
  tasks; records missing from the pickle; and per-task decision errors.
- **Provisional weights**: weights are loaded from `configs/rewards.yaml`,
  validated, and labelled `weights_provisional: true`. They are not evidence of
  a final objective until real ratings support them.
- **RQ1 status**: always `incomplete` in this phase. A synthetic or partial
  rating file cannot establish reward validation.

Invalid or duplicate rows are excluded from the statistics and listed by line
number. A missing ratings file produces an `insufficient_data` report instead of
silently pretending that data exists.

## Storage and duplicate policy

- One JSON object per line: `task_id`, `rater_id`, `rating`, `comment`,
  `created_at`.
- `rater_id` must match `[A-Za-z0-9][A-Za-z0-9._@-]{0,63}`.
- Ratings must be integers from 1 to 5; booleans and floats are rejected.
- The same rater cannot rate the same task twice. The server returns `409` and
  the analysis reports any duplicate rows it finds in a manually edited file.
- CSV export writes the same columns atomically.

## Limitations

- Only synthetic records and synthetic ratings have been tested. No real
  participants, ratings or RQ1 conclusions exist yet.
- Rater IDs are self-declared and unauthenticated; this is a supervised local
  tool, not a survey platform.
- Task order is deterministic, so all raters see the same order. Randomising
  order for a real study is still open.
- The analysis measures association, not causation, and does not prove that any
  component should keep its current weight.
- `format` is always 1.0 for generated proposals, so its association is normally
  reported as unavailable (constant signal).
