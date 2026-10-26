# Assignment 02 — Review framework, questions and search strategy

Course: Methods in Business Research (MG 3010)
Group: Saim Ali Abbasi (23i-2065), Mohammad Abdullah (23i-0121)
Problem carried over from Assignment 1: objective verifiability of LLM-driven editing
decisions in short-form social-media video (clip selection + timing trained with
media-derived rewards).
Date frozen: 2026-10-26. RQ leads marked below are to be confirmed by the group.

## 1. Framework: PICOC

Rationale for choosing PICOC over plain PICO: the setting (platform, tool class,
model scale) materially changes both what is studied and how quality is judged, so the
review needs the Context element that plain PICO lacks.

- **P — Population / Problem.** LLM-based agents and models that make editing
  decisions on video (which clips, which start times, where cuts fall) for
  short-form social-media content, where edit quality is subjective and lacks
  objective ground truth.
- **I — Intervention / Method.** Verifiable-reward training of such decision models:
  rule-based and media-derived rewards (RLVR / GRPO after DeepSeekMath), rubric or
  generative reward models, structured (JSON / ledger) verify-able plan outputs.
- **C — Comparison.** Non-verifiable alternatives: neural reward models (RLHF-based),
  VLM-in-the-loop feedback pipelines that only critique at inference; offline reward
  learning from teacher trajectories (verifier-replayed SFT, DPO) vs online GRPO;
  human editors where reported.
- **O — Outcome.** Verification pass rates / timeline validity, semantic fit
  (CLIP-type scores), beat–cut alignment, human-rated rendering quality, reward–human
  correlation, training cost and latency.
- **C — Context.** Short-form social-media creation; consumer/prosumer tools;
  small open-weight models (1–8 B) as a practical constraint.

## 2. Review questions

**RQ1 — lead: Saim (confirm).** Which verifiable-reward formulations (rule-based,
media-derived, rubric/GenRM) and training methods (GRPO, DPO variants, RLHF-derived)
have been applied to open-ended or editing tasks, and how do they trade off
verifiability against freedom of expression?
- Key terms: *verifiable reward* — a reward computable by a deterministic checker;
  *GRPO* — group-relative policy optimisation introduced by DeepSeekMath (2024);
  *GenRM* — reward computed by an LLM itself against a stated principle/rubric.
- Rationale: fixes the reward-design space this project builds on and whether
  "rewards computed from the media" is defensible as a gap.

**RQ2 — lead: Mohammad (confirm).** What agentic architectures and LLM planners exist
for automated video editing (clip selection, trimming, timeline assembly), what tools
and representations do they use, and how are they evaluated?
- Key terms: *agent* — an LLM that plans and calls tools; *timeline* — the structured
  edit artifact; *retrieval* — CLIP-style candidate selection.
- Rationale: identifies the baselines and interfaces to position the project against
  (RefineCut, EditDuet, LAVE already cluster here).

**RQ3 — lead: shared between both members (confirm one primary).** How is edit
quality evaluated (metrics, benchmarks, human raters), which limitations and
reward-hacking risks do studies report, and does the evidence support online RLVR
with media-derived rewards at 1–2 B model scale?
- Key terms: *benchmark*, *human evaluation*, *reward hacking*, *ablation*.
- Rationale: maps evaluation practice and gaps; directly seeds the project's planned
  human-validated reward study.

Note: the brief says each member should lead one RQ; with two members and three RQs,
the split above must be recorded in the Contribution Statement.

## 3. Term lists (per framework concept)

**C1 — task/problem.** Primary: "automated video editing". Synonyms: "video editing",
"video cut*", "clip selec*", "shot selec*", "montage", "nonlinear editing". Related:
"video summarization", "short-form video", "social media video", "highlight
compilation", "trailer generation".

**C2 — agent/representation.** Primary: "large language model agent". Synonyms: "LLM
agent*", "agentic", "language agent*", "LLM planner*", "agent orchestration".

**C3 — verification/reward/training.** Primary: "verifiable reward*". Synonyms: "RLVR",
"relation learning from verifiable rewards", "GRPO", "group relative policy
optimization", "rule-based reward*", "generative reward model", "rubric-based
reward", "outcome reward model". Related: "reward hacking", "DPO", "reinforcement
learning from human feedback", "verifier".

**C4 — evaluation (for the RQ3 string).** Primary: "human evaluation". Synonyms: "user
study", "benchmark", "win rate", "pairwise comparison", "questionnaire". Related:
"beat alignment", "cut alignment", "rendered quality".

## 4. Master Boolean strings

- **Master string (concept 1 AND 2 AND 3):**
  ("video edit*" OR "clip selec*" OR "shot selec*" OR montage OR "short-form video" OR "automat* video") AND ("LLM" OR "large language model*" OR "agent*" OR "plann*" OR "agentic") AND ("verifiable reward*" OR RLVR OR GRPO OR "reinforcement learning" OR "reward model*" OR verifier)
- **RQ1 variant (C3 + C4 focus, wider than video):**
  ("verifiable reward*" OR RLVR OR GRPO OR "generative reward model*" OR "rubric-based reward") AND ("edit*" OR "creative generation" OR "open-ended generation" OR writing)
- **RQ3 variant (C1 + C4):**
  ("video editing" OR "video edit*") AND ("benchmark" OR "human evaluation" OR "user study" OR "win rate")

Search-string rules applied: OR within a concept, AND across concepts, quotes for
phrases, `*` truncation only where the database supports it, NOT avoided (would risk
losing relevant records; revisit after validation counts).

## 5. Database adaptations (to be run and logged by the group)

| Database | Field/section | Adapted form |
|---|---|---|
| IEEE Xplore | All Metadata (title, abstract, keywords) | Master string as-is, truncated terms allowed; check Document Title as a narrow fallback |
| Scopus | TITLE-ABS-KEY( ... ) | TITLE-ABS-KEY(("video edit*" OR "clip selec*" OR montage OR "short-form video") AND ("LLM" OR "large language model*" OR "agent*") AND ("verifiable reward*" OR RLVR OR GRPO OR "reinforcement learning" OR "reward model*")) |
| Web of Science | TS=( ... ) | TS=(("video edit*" OR "clip selec*" OR montage OR "short-form video") AND ("LLM" OR "large language model*" OR "agent*") AND ("verifiable reward*" OR RLVR OR GRPO OR "reinforcement learning")) |
| ACM Digital Library | Title, Abstract, Keywords (advanced search) | Master string in advanced-search fields |
| ScienceDirect / SpringerLink | Article title, abstract, keywords | Master string; expected noisy — fall back to title-only if needed |
| Google Scholar | — | Discovery and citation chasing only; do not count as a source |
| arXiv | cs.MM, cs.CL categories | (cat:cs.MM OR cat:cs.CL) AND abs:(...) — countable via the arXiv API; label all hits as preprints unless a venue is confirmed |
| Semantic Scholar (API) | Natural-language pilot | Used for search validation and discovery; complement, not substitute |

## 6. Search log template (fill one row per query run)

Database | Date (YYYY-MM-DD) | Exact string used | Field/filters | Records retrieved | Changes made and why | Validation outcome (known papers found: list)

Validation rule from the brief: each string must retrieve the known Assignment-1
papers before the final search is recorded. Seeds: RLVRR (arXiv 2601.18533), RLSVR
(2607.23802), LAVE (2402.10294), EditDuet (2509.10761), RefineCut (2608.25622),
DeepSeek-R1 (2501.12948), VideoAgent (2606.23327), Thinking on Shots (2608.26809),
CutVerse (2605.19484), plus DeepSeekMath (2402.03300) and Writing-Zero (2506.00103).

## 7. Corpus targets (assignment §3.6)

Retrieve ≥30 records → screen ≥20 unique at title/abstract → ≥15 included
full-text studies; ≥50% from 2022 onward, ≥5 from 2025 onward; include foundational
studies and ≥1 review/survey paper. Included-set status as of 2026-10-26: 9 papers,
zero surveys — search must close both gaps.
