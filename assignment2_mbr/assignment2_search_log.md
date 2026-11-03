# Assignment 02 — Search log

Searches run 2026-10-26 to 2026-10-27, update search 2026-10-31; log finalised 2026-11-03.
Database runs (ACM DL, IEEE Xplore, SpringerLink) were run by hand in each database's interface.
Runs S1–S10 used open APIs (arXiv, Semantic Scholar, OpenAlex) to validate the strings against
known papers and to find candidates. Every run lists its exact string, date, field and count.
Where a count was not recorded, the log says so; it is never estimated. Strings come from
`docs/assignment2_framework.md` §5.

## Runs

### Group-run database searches (paste strings, count, screenshot per run)

| Database | Date | Run | Exact string / structure | Field | Records | Validation outcome |
|---|---|---|---|---|---|---|
| ACM DL | 2026-10-26 | ACM-1 (pilot, Title field) | Concept-1 group: ("video editing" OR "clip selection" OR "shot selection" OR montage OR "short-form video" OR "automated video" OR "automatic video") | Title | Count not recorded | ✗ narrow by design; surfaced Meetor (TOMM '24), Classical Concerts (McGE '25), CHI EA '26 collab paper. Full AND structure run as ACM-2 and ACM-2a below. |
| ACM DL | 2026-10-26 | ACM-2 (3-row AND, Abstract field) | Row1 task OR-group AND Row2 agent OR-group AND Row3 reward OR-group ("verifiable reward" OR "verifiable rewards" OR RLVR OR GRPO OR "reinforcement learning" OR "reward model" OR "reward models" OR verifier) + Publication Date 2020-2026 | Abstract | **2** | Reward-vocabulary terms are essentially absent from ACM abstracts → the 3-concept AND is too strict for this database. Change logged: drop Row 3 for ACM-2a. Still surfaced RankCut (IUI '26); AMP (TOG '21) matched a stray agent/planning term — exclusion worked example. |
| ACM DL | 2026-10-26 | **ACM-2a (final ACM run)** — change documented per §3.4 | Rows 1+2 only (task AND agent OR-groups; Row 3 dropped — see ACM-2) + Publication Date 2020-2026 | Abstract | **59** | ✔ **VALIDATED**: EditDuet (SIGGRAPH '25) and LAVE (IUI '24) both retrieved. Also surfaced: EditEval (MM '25), EditIQ (IUI '25), Generative AI for Video Trailer Synthesis (WSDM-Comp '26), Reel Deal (CHIGreece '25), Adaptive Multi-Agent Text-to-Video Retrieval (ICMR '26). Noisy/excluded-in-screening hits: scientific-QA SPARQL, RAG video colorization, LLM video-attribute annotation (RecSys EA), adversarial-robustness WSDM abstract, RAG summarization (ICIMMI '25). Carried forward: 14 of 59 into the Screening spreadsheet after relevance inspection; the other 45 were not screened (reported as a limitation). |
| IEEE Xplore | 2026-10-26 | IEEE-1 (Command Search, `.md` = All Metadata) | (C1 OR-group).md AND (C2 OR-group without reward terms).md + year facet 2020-2026 applied on results page | All Metadata | **3** — all pre-2020, none relevant | ✗ 0 usable records after year filter. Honest limitation, recorded: the agentic-LLM editing literature is concentrated in ACM venues (see ACM-2a) and arXiv, not IEEE. |
| IEEE Xplore | 2026-10-26 | IEEE-2 (rescue, C1 extended with related terms) | (C1 OR-group + "video summarization" OR "highlight detection").md AND (LLM OR "large language model" OR "language model" OR agent).md, year 2020-2026 | All Metadata | Count not recorded | Off-domain (summarization-adjacent) only; no editing-agent candidates → IEEE closed as a contributing source for the included set; count not recorded, so it is left out of the PRISMA totals. |
| SpringerLink | 2026-10-27 | Springer-1 (raw) | ("video editing" OR montage OR "short-form video" OR "automated video") AND ("large language model" OR LLM OR agent OR agentic); custom date 2020+ | Keywords (metadata) | **2,159** | Too broad: bare "agent"/"planner"/"montage" in a full-metadata index. Change logged → narrowing run. |
| SpringerLink | 2026-10-27 | **Springer-1b (final Springer run)** | ("video editing" OR "clip selection" OR "short-form video") AND ("large language model" OR LLM OR agentic); date range 2020-2027 | Keywords (metadata) | **223** | ✔ Closed. Page-1 relevance scan yielded: SyncCLIPAgent (Cluster Computing '26, LLM segment selection + audio sync - RQ2 hit), "A critical assessment of the rise of agentic AI" (Discover Artificial Intelligence, Oct '26, open access, peer-reviewed survey #3), fact-checking fake news (title-stage exclude). Intended: first 20 relevance-sorted records into the Screening spreadsheet. Actual: 2 carried forward (S27, S28); the other 221 were not screened (MA decision 2026-10-31: no further records added). Reported as a limitation and as "not carried forward" in PRISMA. |
| ScienceDirect / SpringerLink | — | SD-1 | not required | — | 0 | Skipped: source requirement (≥5) already met by ACM DL, IEEE Xplore, arXiv, SpringerLink, Semantic Scholar and OpenAlex with logged counts. |

### Pilot searches (run via open APIs by assistant)

| # | Source | Exact query | Records | Validation / notes |
|---|---|---|---|---|
| S1 | arXiv API (cs.MM, cs.CL) | `(cat:cs.MM OR cat:cs.CL) AND (abs:"video editing" OR abs:"video cut" OR abs:"clip selection") AND (abs:"language model" OR abs:"agentic" OR abs:"agent")` | **18 total** (12 listed) | ✔ found Thinking on Shots, LAVE. Missed EditDuet / VideoAgent / CutVerse → these don't say "video editing" in the abstract; add a "multi-agent"/"benchmark" concept or search by title |
| S2 | arXiv API | `(abs:"verifiable reward" OR abs:"RLVR" OR abs:"GRPO") AND (abs:"editing" OR abs:"open-ended" OR abs:"creative" OR abs:"writing" OR abs:"video")` | **605 total** | ✔ found RLSVR and Writing-Zero; RLVRR (arXiv 2601.18533) not in top hits → add "reward chain"/"reference-based reward" terms for it |
| S3 | arXiv API | `(abs:"verifiable rewards" OR abs:"RLVR") AND (abs:"survey" OR abs:"review" OR abs:"position")` | **184 total** | Survey/position hunting — top hits below |
| S4 | arXiv API | `(abs:"beat" OR abs:"music") AND (abs:"video editing" OR abs:"montage")` | **17 total** | ✔ found RefineCut ("Plans You Can Check"); small, high-precision space |
| S5 | arXiv API | `abs:"GRPO" AND (abs:"video" OR abs:"multimodal")` | **620 total** | GRPO+video space; mostly video reasoning, not editing |
| S6 | Semantic Scholar API | `survey reinforcement learning verifiable rewards LLM` | 3,230 | ✔ found post-training RL survey, reward-hacking survey |
| S7 | Semantic Scholar API | `LLM agent video editing timeline verifier planner` | rate-limited (HTTP 429) | re-run later |
| S8 | OpenAlex API | `"reinforcement learning with verifiable rewards" survey` | 1,128 | Most hits are preprints; confirms RLVR survey space is preprint-heavy |
| S9 | arXiv API (2026-10-31, update search) | `(abs:"video editing" OR abs:"video cut" OR abs:"clip selection" OR abs:"montage") AND (abs:"GRPO" OR abs:"verifiable reward" OR abs:"verifiable rewards" OR abs:"RLVR" OR abs:"reinforcement learning")` | **11 total** | Change from S1: category filter dropped, because an OpenAlex lookup surfaced 2610.35497 (cs.LG), which S1's cs.MM/cs.CL filter could not retrieve. New candidates: 2610.35497, 2411.04942, 2511.14100, 2512.16906. Not added to the Screening sheet (MA decision, 2026-10-31: no more papers); 2610.35497 cited in the gap discussion only |
| S10 | arXiv API (2026-10-31, update search) | `(abs:"video editing" OR abs:"video editor") AND (abs:"agent" OR abs:"agentic" OR abs:"language model") AND submittedDate:[202609260000 TO 202610312359]` | **8 total** | Catches records newer than the 2026-10-26 runs. New candidates: 2610.28346, 2610.37690. Not added to the Screening sheet (MA decision, 2026-10-31: no more papers) |
| S7 retry | Semantic Scholar API (2026-10-31) | `LLM agent video editing timeline verifier planner` | rate-limited (HTTP 429) | Third failure; no records obtained |

## Candidate shortlist from the runs (to screen)

### A0. Hits from the group's own ACM DL run (2026-10-26, Title-field pilot)
Note: string was run in the **Title** field only, so this row validates concept 1 in
ACM and must be re-run over Abstract/Anywhere fields with the full AND structure.
24. **Meetor: A Human-Centered Automatic Video Editing System for Meeting Recordings** — ACM TOMM 2024, DOI 10.1145/3648681. RQ2 candidate.
25. **When and How to Cut Classical Concerts?** — McGE '25 workshop, DOI 10.1145/3746278.3759387 (same paper as shortlist #5; ACM record found, DOI now verified).
26. **Understanding How Creators Collaborate with Conversational Agents in Short-Form Video Production** — CHI EA '26, DOI 10.1145/3772363.3798927. Borderline: peer-reviewed extended abstract; human-collaboration angle, not an editing algorithm → use as the *borderline* worked example.
27. **RankCut: A Ranking-Based LLM Approach to Extractive Summarization for Transcript-Based Video Editing** — IUI '26, DOI 10.1145/3742413.3789115. LLM selects which video moments to keep from transcripts — RQ2 candidate (editing decisions, LLM-driven).
28. **Generative AI for Video Trailer Synthesis: From Extractive Heuristics to Autoregressive Creativity** — WSDM Companion '26, DOI 10.1145/3779211.3793162. Trailer generation = clip-selection montage task; borderline-to-include.
29. **EditEval: Towards Comprehensive and Automatic Evaluation for Text-guided Video Editing** — ACM MM '25, DOI 10.1145/3746027.3755100. Evaluation metrics vs human judgments (RQ3) — but for generative text-guided editing, not assembly editing; likely borderline → maybe excluded on scope.
30. **The Reel Deal: Designing and Evaluating LLM-Generated Short-Form Educational Videos** — CHIGreece '25, DOI 10.1145/3749012.3749048. Short-form video generation + evaluation; domain-adjacent, likely exclude (generation, not editing decisions) or keep for RQ3 eval-practice context.

### A1. SpringerLink finds (Springer-1b, 2026-10-27)
31. **SyncCLIPAgent: leveraging LLMs for automated video editing with audiovisual synchronization** — Cluster Computing, July 2026. LLM-driven segment selection + speech/audio alignment; top-priority RQ2 candidate. (DOI: click through from the Springer results page and record it.)
32. **A critical assessment of the rise of agentic AI, its capabilities, task domains and open challenges** — Discover Artificial Intelligence, Oct 2026, open access. Peer-reviewed survey (generic agentic AI); third survey entry alongside the GRPO survey (#15) and the reward-hacking survey (#17). DOI shown as 10.1007/s10796-026-10755-x in the result tooltip - confirm on the article page, the journal/DOI pairing needs one check.
- Title-stage exclude from Springer page 1: "An LLM-based Fact-Checking Approach for Multilingual Fake News Detection in Short-Form Video News" (Information Systems Frontiers, 2026) — detection, not editing.

### A2. Study-count tracker (assignment §3.6)
Included set: 9 (Assignment-1 papers). Reading queue: VideoAgent, Writing-Zero, DeepSeekMath. Survey requirement: met (entries 15, 17, 32). To reach ≥15 included: screen the pool in
docs/screening_spreadsheet.xlsx (50 rows) + the Springer top-20 → target 6+ confirmations from the candidates above.
- Also verified from ACM-2a: EditIQ DOI = 10.1145/3708359.3712113 (shortlist #10, confirmed).
- Excluded at screening (domain criteria, good worked-exclusion examples): "Timing Matters" (CHI '26, misinformation corrections), "Mend the Measurement Gap" (RecSys '26, recommendation).


**Verified against known IDs:** Thinking on Shots = 2608.26809 ✔, LAVE = 2402.10294 ✔
(matches `docs/related_work.md`), RefineCut = 2608.25622 ✔.

### A. Music/beat-grounded editing — highest-fit theme for the project
1. **GLANCE: A Global-Local Coordination Multi-Agent Framework for Music-Grounded Non-Linear Video Editing** — arXiv 2604.05076 (2026). Closest in spirit to beat-segment decisions.
2. **CutClaw: Agentic Hours-Long Video Editing via Music Synchronization** — arXiv 2603.29664 (2026).
3. **DIRECT: Video Mashup Creation via Hierarchical Multi-Agent Planning and Intent-Guided Editing** — arXiv 2604.04875 (2026).
4. **AutoMatch: A Large-scale Audio Beat Matching Benchmark for Boosting Deep Learning Assistant Video Editing** — arXiv 2303.01884 (2023). Foundational beat-matching benchmark — good RQ3 anchor + recency-group member.
5. **When and How to Cut Classical Concerts? A Multimodal Automated Video Editing Approach** — arXiv 2510.05661 (2025).
6. **AutoCut: End-to-end advertisement video editing based on multimodal discretization and controllable generation** — arXiv 2603.28366 (2026).
7. **Let Your Video Listen to Your Music!** — arXiv 2506.18881 (2025).

### B. Editing agents / planners (RQ2 baselines)
8. **Unified Agentic Video Editing Across Levels of Complexity and Creativity** — arXiv 2609.12769 (2026).
9. **Crayotter: Traceable Multi-Agent Workflows for Long-Form Video Editing** — arXiv 2606.07636 (2026). "Traceable" = verifiability angle.
10. **EditIQ: Automated Cinematic Editing of Static Wide-Angle Videos via Dialogue Interpretation and Saliency Cues** — arXiv ~2604 (2026; re-confirm ID before citing).

### C. Evaluation / benchmarks (RQ3) — also the "isolated micro-decision" argument of CutVerse
11. **AVE-Compass: Towards Holistic Evaluation for Audio-Video Editing Abilities** — arXiv 2607.24821 (2026).
12. **Timeline-Bench: Evaluating Agents on Realistic Video-Editing Tasks, from Raw Footage to Final Cut** — arXiv 2609.35143 (2026).
13. **SST-EM: Advanced Metrics for Evaluating Semantic, Spatial and Temporal Aspects in Video Editing** — arXiv 2501.07554 (2025).
14. **VEFX-Bench** — arXiv 2604.16272 (2026). Generic video editing/VFX; borderline.

### D. Surveys / position papers — fills the "≥1 survey" requirement
15. **Advances in GRPO for Generation Models: A Survey** — arXiv 2603.06623 (2026). *Directly* covers GRPO — the project's algorithm. Top pick.
16. **Reinforcement Learning for LLM Post-Training: A Survey** — arXiv 2407.16216 (2024). Foundational RLHF/post-training survey; check journal/conference status.
17. **A survey of reward hacking in agentic LLM systems** — Discover Artificial Intelligence (2026), journal. Peer-reviewed. Supports the reward-hacking part of RQ3.
18. **Position: The Hidden Costs and Measurement Gaps of RLVR** — arXiv 2509.21882 (2025). Position paper; counts as grey literature unless a venue is confirmed.
19. **Rubrics as Rewards: Reinforcement Learning Beyond Verifiable Domains** — arXiv 2507.17746 (2025). Bridges verifiable→non-verifiable; pairs with RLVRR/RLSVR.
20. **Trust, But Verify: A Self-Verification Approach to RLVR** — NeurIPS (arXiv 2505.13445, 2025). Peer-reviewed venue listed by Semantic Scholar — verify on the NeurIPS site before citing as such.

### E. RLVR for video (reasoning, not editing — borderline cases)
21. **Video-R1: Reinforcing Video Reasoning in MLLMs** — arXiv 2503.21776 (2025). GRPO on video; justify inclusion via RQ1, not RQ2.
22. **Extending RLVR to Open-Ended Tasks via Verifiable Multiple-Choice Reformulation** — arXiv 2511.02463 (2025).

## Validation summary (assignment §3.5)

Strings S1–S6 collectively retrieve: LAVE ✔, Thinking on Shots ✔, RLSVR ✔,
RefineCut ✔, Writing-Zero ✔. Not yet retrieved by any string: RLVRR, EditDuet,
VideoAgent (2606.23327), CutVerse, DeepSeekMath. Next string adjustments to record:
- add "reward chain" / "reference-based reward" (RLVRR), or title-search it;
- add "multi-agent" to the C2 terms (EditDuet, VideoAgent);
- add "benchmark" concept (CutVerse);
- DeepSeekMath: accept that it is found via GRPO-topic searches, not video ones — document as a known-relevant seed not expected to surface in the task strings.

## Next actions

- Re-run S7 (S2 rate limit) and the OpenAlex hunt for a peer-reviewed RLVR survey.
- Run framework §5 strings in the five required DBs; log dates/counts.
- Screen the 22 shortlist candidates → expect ~6–10 to make the included list,
  which with the current 9 brings the set to 15+.
