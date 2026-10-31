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

## Day 3 (2026-10-31): full-text stage prepared; decisions pending

Assistant pulled evidence for the 13 pending full texts; no sheet decisions were changed.
- `fulltext_screening_packet.md`: evidence and blank decision table for the 13, plus S44.
- `assignment2_criteria.md`: DRAFT IC/EC list (§4.1 had none) and 13 recorded decisions that
  do not map to a criterion.
- Search log runs S9, S10 (run labels, not study IDs) and the S7 retry added.

Verify-list changes: S12 GLANCE = preprint (under review; no acceptance found). S17 AutoCut =
CVPR 2026 (poster page checked; sheet still says preprint). S24 authors all Google LLC.
S15 venue, RefineCut DOI and EMNLP status, and S28 label remain open. OpenReview statuses are
tabled in the packet: S38 and S42 were withdrawn from ICLR 2026, S36 is accepted by TMLR, S39 is an
ICLR 2026 poster, and Zhao et al. is an ICLR 2027 submission (under review). Sheet columns C and E
are not yet updated.

### Blocking, in order
1. Zhao et al. (arXiv:2610.35497, ICLR 2027 submission) is handled by the revised claim in
   `related_work.md`: no change to the project's model or budget; use it in the §7 gap paragraph.
2. MA + SA: approve criteria, then settle the "do not map" table.
3. MA + SA: 11 full-text decisions remain in columns L-M. Nine fit, giving 17 with the existing
   8. Recorded by MA on 2026-10-31: S27 = Not retrieved (paywall), S28 = Exclude. PRISMA now:
   24 sought, 1 not retrieved, 12 assessed, 4 excluded, 8 included. Do not cite S27's figures.
4. Saim's blind packet is still not returned. Its S15 entry carries a "Note: pre-LLM..." line
   that leaks the exclusion reason; tell Saim to ignore it, and record that it was visible.
5. PRISMA does not reconcile. The sheet holds 14 of ACM-2a's 59 and 2 of Springer-1b's 223 (the
   log promised the top 20). "Duplicates removed" is blank, and ACM-1 and IEEE-2 counts are
   missing. MA decided on 2026-10-31 to add no more papers, so do not export or screen more.
   MA does not have the ACM-1 or IEEE-2 counts: record both as "not recorded" and leave them out
   of the PRISMA totals, never estimate them. No duplicate count was kept at pooling either, so
   report a minimum reconstructed from the sheet's source-run column, labelled as such. Name which
   runs were pilots, show records not carried forward as their own PRISMA count, and state all of
   this and the unscreened update-search records (log runs S9/S10) as limitations.
6. Then: extraction + quality table, PRISMA diagram + checklist, synthesis, report, RIS/BibTeX,
   contribution statement.

Log clean-up before submission: ACM-1 and ACM-2 share one table row (line 15), "Meector" typo
remains in the log, and its header still says "draft".

## Day 3, continued (2026-10-31): deliverables drafted

Draft report: https://claude.ai/artifact/VHsMQQGNGDEes4ctFFY1GB. Decisions from the AI-assisted full-text
pass are in `screening_spreadsheet.xlsx` marked DRAFT: 17 included, 6 excluded, 1 not retrieved.
Also new: `extraction_quality_table.xlsx`, `reference_library.bib`, `prisma_flow_diagram.svg`/`.png`,
`prisma_checklist.md`, `assignment2_synthesis.md`, `contribution_statement.md`.

Still needs the group:
1. Saim's blind screening (10 records); reconcile, record `MA+SA`, update report Section 6.
2. Check every full-text decision, extraction entry, quality score and synthesis claim against the papers.
3. Decide S08 (conflicts with EC1) and the 10 scope-based T/A exclusions; S03 LAVE; S44 needs a real read.
4. Fill report Section 11, confirm RQ leads, and check that instructors permit the AI use declared there.
5. Export the report to Word or PDF and submit with the appendix files by 8 Nov, 8 PM.

A1 errata found: DeepSeek-R1-Zero AIME is 15.6% to 77.9% in arXiv v2, not 71.0%. CutVerse also has a
milestone metric, so "scores whole tasks only" needs softening.

## Working agreements

- All decisions on records: Include/Exclude/Uncertain made by the group; the
  machine-suggested "Notes" column is a hint to verify, never the decision.
- Every string change is logged at the moment it happens (§3.4 rule).
- arXiv-only papers are labelled preprints everywhere; peer-review status must be
  verified against the venue page before the extraction table cites it.
