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

## Day 2 (2026-10-27): title/abstract screening COMPLETE

MA screened all 52 records in a guided session (`screening_spreadsheet.xlsx`, initials
`MA`); every decision recorded with a criterion reason; recalc clean. PRISMA (live):

- 52 identified → **52 screened at T/A** → 28 excluded, 1 Uncertain (S30)
- Full texts assessed 11 → excluded 3 (S03 LAVE, S43 ELLMPEG, S44 UniCreative)
- **Studies included: 8 = S01, S02, S05, S06, S07, S08, S09, S11** (LAVE demoted, see
  below)

### Notable decisions (group's own calls, not machine hints)
- **S03 LAVE: excluded at FULL-TEXT on quality** (n=8 user study, no benchmark, weak
  methodology) though T/A-relevant — it was read in A1, so this is a documented demotion,
  not a T/A exclude. Keep citing informally in related-work narrative; NOT in the
  systematic included set / extraction table. Saim's independent packet may disagree —
  that's the point of paired screening.
- **S15 AutoMatch, S16 concerts, S22 Meetor, S23 RankCut, S41 Video-R1, S42 VMR-RLVR
  excluded** on C2/population grounds or scope curation. S39 (Rubrics-as-Rewards)
  excluded as group scope decision → **framework C3 needs a one-line amendment**
  (narrow rubric-as-reward language, keep deterministic/reference/self-principled) —
  pending Saim confirm; framework is FROZEN so this must be logged as a dated change.
- Timeline-Bench S30 = Uncertain: group wants to check if the 56-task benchmark is small
  enough to actually run before including.

### Verify-list changes (from day-1 §2)
- ✅ Closed: S37 reward-hacking survey DOI = 10.1007/s44163-026-01980-z; S28 agentic-AI
  survey DOI corrected to 10.1007/s44163-026-02342-5 (sheet's tooltip DOI was WRONG);
  S04 VideoAgent = EMNLP 2026 main, ACL Anthology 2026.emnlp-main.949; S40 RISE =
  NeurIPS 2025 poster (OpenReview, checked by MA); S27 SyncCLIPAgent DOI =
  10.1007/s10586-026-06308-1.
- ✅ Typo fixed: "Meector" → "Meetor" (ACM TOMM 2024, row S22).
- ⚠️ Still open: S12 GLANCE "MM 2026" claim (OpenReview copy shows CoRR 2026 = preprint —
  treat as preprint until proven); S15 AutoMatch venue page; S24 WSDM-Comp industry-origin
  check; S28 Saim-style survey-label double-check; UniCreative re-verify at submission.

### Next (blocking)
1. **Saim: paired independent screening** on the corrected stratified subset
   S03, S12, S13, S15, S18, S24, S25, S37, S45, S48 — packet at
   `docs/paired_screening_packet.md` (blind: don't read the sheet's I–N for those rows
   first). Reconcile with MA after; record `MA+SA`.
2. **Full-text reads to reach ≥15 includes** (8 locked; 13 T/A-include candidates
   remain): priority S27 SyncCLIPAgent, S12 GLANCE, S13 CutClaw, S30 Timeline-Bench
   (decide Uncertain), S24 trailer survey, S10 Writing-Zero, S04 VideoAgent, S29
   AVE-Compass, S17 AutoCut, S28 + S35 + S37 + S38 surveys; S28/S35/S37/S38 as
   survey-anchor reads.
3. Then the five report artifacts (day-1 §4 list) + reference-library export
   (RIS/BibTeX) + optional Google Scholar citation chase.

## Working agreements

- All decisions on records: Include/Exclude/Uncertain made by the group; the
  machine-suggested "Notes" column is a hint to verify, never the decision.
- Every string change is logged at the moment it happens (§3.4 rule).
- arXiv-only papers are labelled preprints everywhere; peer-review status must be
  verified against the venue page before the extraction table cites it.
