# Full-text screening packet (assignment §4.2 stage 4)

Prepared 2026-10-31 as an assistant-assisted evidence pull. Decisions are blank on purpose:
MA and SA decide, then enter them in `screening_spreadsheet.xlsx` columns L and M.

Page numbers are PDF pages. "Evidence suggests" is a hint to check, never the decision.
Apply the criteria in `assignment2_criteria.md`.

**Check before relying on this packet (§8):**
- This is not a substitute for reading. Open each paper and confirm the facts you cite.
- S28 and S37 were checked against the PDFs MA downloaded on 2026-10-31; page numbers are
  from those PDFs.
- **S27 is recorded as not retrieved (paywalled, 2026-10-31).** Its notes below came from an
  automated extract of the Springer page and nobody in the group has verified them. Do not cite
  them (§8).
- For the arXiv papers, facts come from targeted sections, not a cover-to-cover read.

## Decision table

| ID | Paper | Status verified 2026-10-31 | Evidence suggests | Decision | Reason + page/section |
|---|---|---|---|---|---|
| S04 | VideoAgent | EMNLP 2026 main per the 2026-10-27 anthology check; arXiv comment still says "Preprint" | Fits RQ2 | | |
| S12 | GLANCE | **Preprint**: arXiv "under review"; PDF footer "MM '26, Preprint, Under review"; no acceptance notice found | Fits RQ2/RQ3 | | |
| S13 | CutClaw | arXiv preprint | Fits RQ2 | | |
| S17 | AutoCut | **CVPR 2026**: poster page and OpenReview agree; sheet still says preprint | Fits RQ2 | | |
| S27 | SyncCLIPAgent | Cluster Computing 29, art. 483 (2026), Crossref; **full text not accessible to MA** | On topic, but full text unavailable | **Not retrieved** (MA, 2026-10-31) | Publisher paywall; report not assessed; no findings cited |
| S30 | Timeline-Bench | Preprint; ICLR 2027 submission on OpenReview, under review; vendor authors | Fits RQ3 | | |
| S10 | Writing-Zero | arXiv preprint | Fits RQ1 | | |
| S38 | RLVR measurement gaps | Preprint (v3), position paper; **ICLR 2026 submission withdrawn** per OpenReview | Fits RQ1/RQ3; label as not peer-reviewed | | |
| S37 | Reward-hacking survey | Discover AI 6:825 (2026), Crossref | Fits RQ3 | | |
| S24 | Trailer survey | WSDM Companion 2026; arXiv "accepted in WSDM 2026" | Fits RQ2/RQ3 (survey) | | |
| S29 | AVE-Compass | Preprint; ICLR 2027 submission on OpenReview, under review | **Conflict: see below** | | |
| S35 | Flow-GRPO survey | arXiv preprint | **Conflict: see below** | | |
| S28 | Agentic AI assessment | Discover AI 6:1343 (2026), Crossref | **Weak: see below** | **Exclude** (MA, 2026-10-31) | No clip or timeline decisions; search ended mid-2025 (pp.18, 36, 42) |

Nine papers fit without stretching. With the 8 already included, that gives 17, so §3.6's target
of 15 can be met without S29 or S35. Eleven decisions remain.

## Evidence

### RQ2: editing agents and planners

**S04 VideoAgent** (Zhou et al.; arXiv:2606.23327)
- Method: shot-planning agent plus 30+ editing agents, with textual-gradient graph
  orchestration (p.1). Names a `RhythmDetector` agent (p.2), which closes that open item in
  `related_work.md` for the paper itself.
- Data: Shot2Story (retrieval) and the new VideoEdit benchmark (§3.1).
- Results: 87-95% orchestration success, 60% lower API cost, ratings 4% below human videos
  (p.1). Human study: 26 participants, 18 trending videos (§3.2.1, p.6).
- Limits: no authors' limitations section found by keyword; check when extracting. Code public.

**S12 GLANCE** (Lin et al.; arXiv:2604.05076)
- Method: outer planning loop plus inner Observe-Think-Act-Verify loop, with conflict
  resolution (§3).
- Data: MVEBench, on-beat and story-driven mashups, 8 task types (§4, p.6). Collected mashups
  are explicitly not ground truth.
- Results: +33.2% and +15.6% over the strongest baseline, VideoAgent (p.2, p.8).
- Human check: 2 experts, 50 sampled examples per task (p.9). On-beat Rhythm Alignment 3.43
  for GLANCE vs 2.57 for EditDuet.
- Concern: the proposed judge is validated on only two raters. "Code will be available".

**S13 CutClaw** (Zhao et al.; arXiv:2603.29664)
- Method: Playwriter, Editor and Reviewer agents; hours-long footage to 20-60 s output (§3,
  §4.1). This is why it differs from a long-form output paper such as S20: check S20's output
  length if you cite this distinction.
- Data: 10 source pairs (5 films, 5 vlogs), about 24 h, 20 cases (§4.1, p.11).
- Metrics: GPT-5.2 scores two metrics; AV Harmony is a **computed** onset-to-cut offset
  (delta-t <= 0.1 s) (p.11). Directly useful for the media-derived reward argument. Plus user study.
- Limits: no visual hooks; high latency (§4.3, p.14). Code public.

**S17 AutoCut** (Zhou et al.; arXiv:2603.28366; CVPR 2026)
- Method: tokenises video and audio; supervised fine-tuning covers selection, ordering, script
  and BGM. A Qwen3-8B caption baseline is trained on the same SFT data (p.10). Trained
  **offline, not by RL**: a contrast case for RQ1.
- Data: about 700K alignment samples, about 100K SFT samples; real advertisements (§4.1, p.4, p.9).
- Evaluation: 10 annotators, 100 samples, pairwise vs GPT-4o (p.11). About $2.5 per 100 videos on
  an RTX 4090 (p.11).
- Limits: renders from a material database, so bounded by material coverage (p.12). Code and data
  public.

**S27 SyncCLIPAgent** (Yuan and Liang; Crossref lists the names reversed, so confirm on the page)
- Method: CLIP plus Whisper plus LLM planner produces a validated edit decision list with
  segment bounds, timeline position, sync cue and transition (§3.3).
- Data: 22 vlog segments of 5-15 min (§4).
- Results: 22/22 validation pass; P 0.60, R 0.51, F1 0.47 against a **heuristic** reference;
  pilot scores about 3/5 (§4.8).
- Concern: the authors say the 1.1 ms anchor difference is internal consistency and not true
  sync accuracy, and that the 0.47 semantic score is a proxy. A 100% "validation" rate here
  means the plan rendered, not that the edit was good. Strong evidence for the verifiability
  gap. Also read §5.1. Code: github.com/davidyuan666/SyncClip.

### RQ3: evaluation

**S30 Timeline-Bench** (Gupta et al.; arXiv:2609.35143): the sheet's Uncertain to resolve
- 56 tasks, 16 agents, 2,582 blind judgments by 43 editors (p.1).
- Best agent resolves 26.8%, average 14.0%; 562 of 771 unresolved runs fail only the quality
  test (p.1, p.9).
- Single judgments are noisy, Krippendorff's alpha = 0.10, while per-agent rates are reliable at
  0.84 (p.7). Probably the best evidence in the corpus that edit quality is subjective.
- Limits: one run per task; quality test calibrated on the raters it is validated against (§7, p.9).
- Concern: authors are from a vendor (TensorTest/Ritivel Labs); tasks are professional, not
  short-form.
- **Your Uncertain reason was "include only if small enough to test".** That answers whether
  you can run it, not whether it is eligible evidence, so it should not decide inclusion. For
  the record: 56 tasks at 16-61 min median per run (p.6) is roughly 15-57 hours per agent, and
  it needs frontier agents, so it is not practical for 1-2B models as it stands.

### RQ1: rewards and training

**S10 Writing-Zero** (Jia et al.; arXiv:2506.00103)
- Method: pairwise GenRM with self-principled critique, plus BRPO.
- Data: mainly Chinese, in-house queries (§4.1, p.7).
- Results: reduces length and explanation hacking, e.g. explanation length 417 to 58 vs a scalar
  RM (§5.1, Table 3, pp.9-10).
- Limits: limited compute; **multimodal extension left as future work** (§7, p.12). This supports
  the gap directly. No video.

**S38 Hidden Costs of RLVR** (Wu et al.; arXiv:2509.21882)
- Position paper with budget-matched reproductions. Identifies budget mismatch, attempt inflation
  and contamination; proposes a minimum standard (pp.1-2, also pp.4, 7-8), including a judge
  robustness test.
- "Video" appears 0 times, so it informs reward and evaluation practice only.

### Surveys

**S37 Reward hacking** (Morampudi et al.; PDF, 29 pp.)
- "Structured narrative review", not systematic (§2, p.2). No registered protocol, no
  stage-by-stage record counts and no dual independent screening (p.3).
- Covers RLVR, RLHF, RLAIF, DPO and LLM-as-a-judge; names judge gaming, benchmark overfitting and
  verifier gaming (p.1). Recommends adversarially tested evaluators separated from agents (p.25).
- "Video" appears 0 times and "GRPO" 0 times. Useful for RQ3 risk framing only. Data statement:
  no datasets (p.26).

**S24 Trailer survey** (Dharmaratnakar et al.; arXiv:2604.04953)
- All four authors are at Google LLC, which closes the industry-origin check.
- No search method found by keyword: a narrative survey, so say so.
- §8 flags the "validity of alternatives" problem and proposes AV-sync alignment (p.5). Calls
  subjective evaluation a crisis (p.6). Covers LLM orchestration (p.3).

### The three that conflict with your own decisions

**S29 AVE-Compass** (Wen et al.; arXiv:2607.24821)
- 145 videos, 196 instructions, 2,688 checklist items (p.1).
- Its baselines are Wan2.7, HappyHorse, Seedance, LTX2 and Gemini-Omni (p.7): generative
  instruction editors, not clip-assembly decision makers.
- You excluded S18, S31, S32 and S33 at T/A as generative editing. Your T/A reason for S29 was
  "beat-alignment territory", and the full text does not really show that. The same rule
  likely excludes it. Its AVE-Agent planner and AV-sync metric are the argument for keeping it.

**S35 Flow-GRPO survey** (Liu et al.; arXiv:2603.06623)
- Covers GRPO on **diffusion and flow generators**, not LLM decision makers.
- "Video editing" here means pixel editing (VIVA, ReViSE; p.22).
- Same conflict as S29. Reward-hacking §3.5 (p.10) and verifiable physics rewards (p.20) could be
  background. It does not survey GRPO for LLM editing decisions, unlike the sheet's "top pick" hint.

**S28 Agentic AI assessment** (Khan et al.; PDF, 50 pp.)
- General nine-domain survey. §7's table of video systems is mostly generators (p.15, pp.18ff.).
- "Video editing" appears on only pp.18 and 42, as "zero-shot video editing". No hits for timeline,
  clip selection or montage, or for LAVE, EditDuet, VideoAgent or CutClaw.
- "Did not strictly follow a PRISMA-style" method; "Literature search ceased in mid-2025"
  (§12.6, p.36). Selection favours systems with 50+ citations or from prominent labs (p.36).
- Quality note: p.36 contains a stray "(Reviewer #1)" in the running text.
- Thin evidence for editing decisions, and its search predates most of this corpus. S24 and S37
  already meet the survey requirement.

## Re-check: S44 UniCreative

The sheet records a full-text exclusion, but `paper_pool.txt` says only the abstract was read.
§5 needs page or section evidence, so this needs a real read:
- PDF now fetched from the ACL Anthology. AC-GenRM and ACPO, evaluated on writing benchmarks
  (LitBench, Blessing) (pp.1-2, 6, 9, 12). "Short-form" here means short **texts**, not video.
- Your reason was "not video-editing". But S05, S06 and S10 are also not video, and RQ1 explicitly
  covers "open-ended or editing tasks". Either the reason changes, or S44 meets the same rule as
  S10. Decide together.

## OpenReview status check (2026-10-31)

Title lookups through the OpenReview API, for papers already in the pool. A "CoRR" listing only
mirrors arXiv, and a "Submission" is under review; neither counts as peer-reviewed. Spreadsheet
columns C and E have not been changed.

| ID | OpenReview shows | Effect |
|---|---|---|
| S05 RLVRR | ICLR 2026 Poster | Confirms the sheet |
| S06 RLSVR | COLM 2026 | Confirms the sheet |
| S17 AutoCut | CVPR 2026 | Update sheet: not a preprint |
| S12 GLANCE, S14 DIRECT | CoRR 2026 only | Preprints |
| S11 DeepSeekMath | CoRR 2024 only | Preprint |
| S29, S30, S32 | ICLR 2027 Submission | Preprints, under review |
| S38 Hidden Costs | ICLR 2026 **Withdrawn** Submission, plus CoRR | Preprint |
| S42 MC reformulation | ICLR 2026 **Withdrawn** Submission | Preprint |
| S01 RefineCut, S04 VideoAgent | ACL ARR May 2026 Submission | Shows submission, not acceptance. S04 has the anthology check; **S01's EMNLP status still needs one** |
| S36 RL post-training survey | Accepted by TMLR | Closes the sheet's VERIFY; currently excluded |
| S39 Rubrics as Rewards | ICLR 2026 Poster; NeurIPS 2025 workshop | Peer-reviewed; currently excluded with a scope reason |
| S41 Video-R1 | NeurIPS 2025 poster | Peer-reviewed; exclusion unaffected (EC3) |
| S20 Crayotter | AACL-IJCNLP 2026 System Demonstrations | Peer-reviewed demo; currently excluded |

No match: S08, S09, S10, S13, S15, S18, S19, S31, S35, S43. That does not prove a paper is absent,
because several titles use common words. Keep their current labels.

## Records from the 2026-10-31 update search: closed

MA decided on 2026-10-31 to add no more papers. These records from log runs S9 and S10 (run labels,
not study IDs) are not being screened; only Zhao et al. was read beyond its title. Report this as a
search limitation.

| Record | Note |
|---|---|
| **Zhao et al., arXiv:2610.35497 (2026-10-26), "When Fine-Grained Credit Assignment Helps and Hurts"** | **Read this one first: see below** |
| arXiv:2411.04942, "A Reinforcement Learning-Based Automatic Video Editing Method Using Pre-trained Vision-Language" (2024) | Title suggests RQ1+RQ2 |
| arXiv:2610.28346, "Auto-Director: Leveraging Multi-Agent Collaboration for Autonomous Video Editing" | RQ2 candidate by title |
| arXiv:2610.37690, "Cassette-Editor: A Video Editing Agent That Edits the Way You Do" | RQ2 candidate by title |
| arXiv:2511.14100, "Text-Driven Reasoning Video Editing via RL on Digital Twin Representations" | Check generative vs decision |
| arXiv:2512.16906, "VIVA: VLM-Guided Instruction-Based Video Editing" | Pixel editing per S35 p.22; likely excluded |

### Why 2610.35497 matters

Status: preprint, under review as ICLR 2027 Submission 39546 (OpenReview id AUkvPP5mxS, noted by
MA). Do not call it peer-reviewed. Cite it in the §7 gap paragraph; it stays outside the screened
set unless the group decides otherwise.

It trains **online GRPO on video-editing tasks**, which is the project's claim:
- Qwen3.5-9B, 50 updates, 716 training tasks and 81 held-out tasks from 49 films (pp.3, 7).
- Outcome reward mixes a deterministic verifier with LLM judges, weighted by task type
  (Eq. 4.1, p.6).
- Reports reward hacking under fixed LLM process rewards, reduced by decaying the weight (abstract).

Effect on `related_work.md`: **"First online RLVR for an editing decision" no longer holds.**
What still separates the project, on this first read:

| | Zhao et al. | This project |
|---|---|---|
| Reward source | Match to the released trailer, plus LLM judges | Computed from the media, no reference |
| Model scale | 9B | 0.6-4B on 8 GB |
| Domain | Movie trailers | Short-form social |
| Human validation of the reward | None found by keyword search; confirm | Planned per-signal correlation |

§7 asks how the evidence changes the A1 gap, so this belongs in that paragraph. The paper was
missed because S1 filtered to cs.MM and cs.CL, and it is in cs.LG. It is a preprint, submitted
on the same date as the original runs (2026-10-26), 5 days before this update search.
