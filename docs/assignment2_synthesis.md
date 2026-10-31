# Thematic synthesis and research gap (assignment §7)

DRAFT, 2026-10-31, prepared with AI assistance. MA and SA must check each claim against the paper.
This text matches Section 8 of the report. IDs match the extraction table.

Editing agents are widespread, but none of the reviewed studies trains on rewards computed from the media or tests such rewards against humans.

**Planning is agentic, but rarely learned (RQ2).** Most systems share one pattern: an LLM plans, retrieval or a vision model finds footage, and a rule or critic checks the result [S02, S04, S12, S13]. They differ in coordination: an editor-critic pair [S02], a graph of over thirty agents [S04], or loops anchored to music [S12, S13]. All report wins, but on different tasks and mostly on their own benchmarks, so they cannot be ranked. S02, S04, S12 and S13 improve at inference through prompts, feedback or search, as does the contrast case S08, which edits pixels. Only S01 and S17 update weights for editing decisions, both offline. S01 lifts an 8B planner from 0.620 to 0.924 on its own score, and S17's 8B model beats a caption-only baseline on clip selection (0.659 vs 0.569).

**Rewards trade verifiability against expression (RQ1).** S07 and S11 use exact checkers on mathematics, which works only where a correct answer exists. Open-ended work loosens this by matching references [S05], building a verifiable game [S06], or having an LLM compare outputs [S10]. Each has a cost: S05 needs good references, S06 needs multi-agent self-play, and S10's reward is still a model. S01 brings a deterministic verifier to editing, but its authors say it checks structure, not taste. S13 computes music-to-cut alignment, but only to evaluate.

**Human agreement depends on how it is measured (RQ3).** Designs range from 2 experts [S12] to 43 editors and 2,582 judgments [S30]. Judge-human agreement looks strong: 80.6% [S02], 98.3-99% on task checks [S09] and Spearman 0.67 [S12]. S30 complicates this: single human judgments barely agree (Krippendorff's alpha 0.10), while rates pooled per agent are reliable (0.84). The studies may differ because majority votes and pooling hide disagreement on individual edits. S12 and S24 also question reference-based scoring, which penalises a different but valid edit.

**Better rewards do not guarantee better edits.** S10 shows length and explanation inflation under scalar reward models, S07 avoids neural reward models for this reason, and S37 argues verifiers can be gamed too. S38 finds several RLVR gaps shrink once sampling budgets match. In editing, 562 of 771 failed runs in S30 passed every explicit test and failed only on quality, so compliance is a weak stand-in for craft. Computed rewards avoid judge bias, but they remain proxies that could be hacked.

**Evidence-supported gaps.**

1. **Media-derived training rewards.** Editing rewards are structural [S01], supervised targets [S17] or absent [S02, S04, S12, S13]; computed signals appear only in evaluation [S13].
2. **Validation of reward signals.** Studies validate judges or final systems [S02, S12, S30], not individual reward components. S30's noise finding means this needs several raters per pair.
3. **Small models in short-form settings.** Trained editing models here use about 8B [S01, S17]. Only S17 targets short-form video, and only for advertising.
4. **Independent evaluation.** Eight of 17 studies are preprints, and most evaluate on their own benchmarks.

These gaps hold within this review's scope; they do not show that no such research exists.

**Effect on the Assignment 1 problem.** The evidence confirms the problem and sharpens the claim. Verifier-grounded training already exists offline [S01], and an ICLR 2027 submission outside the screened set trains online GRPO on trailer editing using reference matching and LLM judges (Zhao et al., arXiv:2610.35497, preprint). "First online RLVR for editing" no longer holds. The defensible gap is training an editing decision on rewards computed only from the media, then testing each signal against human ratings, on a small model for short-form video.
