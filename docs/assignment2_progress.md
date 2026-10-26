# Assignment 02 — progress handoff

Written 2026-10-27 (end of day 1 of the assignment-week). Needed by 8 Nov, 8 PM.
Read this before continuing; files referenced below are all in `docs/`.

## What's decided and done

- **Framework frozen** → `assignment2_framework.md`: PICOC (justified), 3 RQs with
  leads (RQ1 Saim — confirm, RQ2 Mohammad — confirm, RQ3 shared — confirm one),
  term lists C1–C4, master string + RQ variants, per-database adaptations.
- **Search log** → `assignment2_search_log.md`: every run has exact strings, dates,
  fields and counts (group-run rows: ACM-1/2/2a, IEEE-1/2, Springer-1/1b; pilot rows:
  S1–S8 via open APIs). Highlights: ACM-2a = 59, **validated on LAVE + EditDuet**;
  arXiv total 1,444; SpringerLink 2,159 raw → 223 narrowed (change documented).
- **Source requirement (≥5 databases) closed**: ACM DL, IEEE Xplore, arXiv,
  SpringerLink, Semantic Scholar, OpenAlex. ScienceDirect skipped with justification
  (log row SD-1). Only Google Scholar's citation chase remains as an optional source.
- **Paper pool / exclusions** → `paper_pool.txt`: ELLMPEG + UniCreative excluded
  (full-text, with reasons); DeepSeekMath excluded-then-reinstated (decision trail
  documented); queue: VideoAgent, Writing-Zero.
- **Screening spreadsheet** → `screening_spreadsheet.xlsx`: 52 pooled deduped records
  (S01–S52), PRISMA counts sheet with live formulas, README sheet. Formulas recalc
  clean. Columns I–M deliberately empty — decisions must be ours, not machine-made.
- **Survey requirement met**: GRPO survey (2603.06623), reward-hacking survey
  (Discover AI journal), agentic-AI assessment (Discover AI, DOI pending check).

## Gaps that will block marks (owner — me/us)

1. **Screening**: ≥20 title/abstract decisions needed (columns I–K). Do the paired
   independent subset first (same ~10 rows, both initials — README sheet says how).
   Recommended read order: SyncCLIPAgent, GLANCE, CutClaw, Timeline-Bench, AutoMatch
   + the 3 surveys. Target: ≥15 full-text → included (currently 9 papers).
2. **Dates/venues to VERIFY** (assignment §8): VideoAgent venue (preprint vs EMNLP
   claim), SyncCLIPAgent DOI, agentic-AI-assessment DOI, AutoMatch venue, Trust-But-
   Verify NeurIPS status, RL post-training survey status, IEEE-2 count (number only).
3. **Reference library deliverable**: still needs an RIS/BibTeX export (Zotero
   preferred — SpringerLink's new UI killed bulk export; CSV download was found but
   not downloaded; per-article export or Zotero batches work).
4. **Still to produce** — the five report artifacts: PRISMA flow diagram (from the
   sheet's live counts), extraction+quality table (upgrade the PDF version with
   DOI/status/RQ/quality-score columns), 500–700-word thematic synthesis
   (theme-based, NOT one-paragraph-per-paper), 5–7 page report (§10 structure),
   contribution statement (RQ leads!).

## Sessions (assistant) to resume

- S7 Semantic Scholar retry (rate-limited twice; retry later, matters little — S6
  already landed the surveys).
- After screening decisions exist: build the extraction/quality table + PRISMA
  diagram + synthesis drafts from the log + spreadsheet + PDF.

## Working agreements

- All decisions on records: Include/Exclude/Uncertain made by the group; the
  machine-suggested "Notes" column is a hint to verify, never the decision.
- Every string change is logged at the moment it happens (§3.4 rule).
- arXiv-only papers are labelled preprints everywhere; peer-review status must be
  verified against the venue page before the extraction table cites it.
