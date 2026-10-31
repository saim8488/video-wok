# Inclusion and exclusion criteria (assignment §4.1): DRAFT for group approval

Drafted 2026-10-31. No written criteria list existed, although §4.1 requires one. These are
codified from the PICOC framework, the one-line rule in `paired_screening_packet.md` and the
reasons used in the sheet.

**State this honestly in the report:** title/abstract screening ran on 2026-10-27 using the
one-line rule; the numbered list was written afterwards and all decisions were re-checked
against it. Do not present it as written before screening. Log any later change with a date.

## Inclusion criteria

| # | Criterion | Reason |
|---|---|---|
| IC1 | Addresses at least one of: (a) LLM or agent models making editing decisions on video (selection, order, trim, cut timing, timeline); (b) verifiable, reference-based or self-principled rewards, or GRPO-family training, for open-ended or editing tasks; (c) evaluation or reward-hacking evidence for such systems | Maps to RQ2, RQ1 and RQ3 |
| IC2 | Published 2020-2026 | Matches logged date filters; LLM agents are recent |
| IC3 | Written in English | Team can verify it |
| IC4 | Traceable scholarly work; peer-review status verified. Preprints allowed if labelled and justified | §3.1 and §8; this field is preprint-heavy |
| IC5 | Reports method and results, or a stated analysis for surveys and position papers | Extraction needs them |
| IC6 | Full text lawfully accessible | §8 verification |

## Exclusion criteria

| # | Criterion | Reason | Applied at T/A to |
|---|---|---|---|
| EC1 | Generative or pixel-level editing only (diffusion, inpainting, instruction edits), with no clip or timeline decisions | Different task from assembly decisions | S18, S31, S33 |
| EC2 | No LLM or agent decision maker (signal-based or pre-LLM supervised) | Fails Population | S15, S16, S22 |
| EC3 | Video task other than editing (retrieval, VQA, recommendation, summarisation, provenance, misinformation, colourisation, reel generation) | Fails Population | S26, S34, S41, S46, S47, S48, S49, S50, S51 |
| EC4 | Off-domain record matched on stray terms | Search noise | S45, S52 |
| EC5 | Human-factors study with no editing system or decision evaluated | No decision evidence | S25 |
| EC6 | Too little method or results to extract, judged on the **full text** | Extraction impossible | none yet |
| EC7 | Not traceable, or duplicate of an included record | §8; PRISMA | none yet |

## Decisions that do not map cleanly

These are recorded reasons that are not criteria. §4.1 says criteria must be applied consistently
and not changed to reach a number, so a marker could challenge them. Each needs the group to pick
a criterion, or reverse the decision. Decisions are unchanged in the sheet.

| ID | Recorded reason | Problem | Suggested action |
|---|---|---|---|
| S32 | "benchmark count already high" | A quota, which is what §4.1 warns against | Re-word to EC1 if it holds |
| S14 DIRECT | "overlaps coverage; redundant" | Redundancy is not a criterion, and the paper meets IC1(a) | Move to full text |
| S19 Unified Agentic | "thin abstract" | Should be Uncertain, then full text (§4.2) | Move to full text |
| S23 RankCut | "different editing paradigm" | An LLM choosing moments to keep meets IC1(a), and S27 also works with speech | Move to full text |
| S20 Crayotter | "long-form focus" | S13 is included with hours-long input; only defensible if S20's output is long | Check output length |
| S21 EditIQ | "not short-form" | Context alone; the sheet hints it is non-LLM, so EC2 may fit | Verify, then EC2 |
| S39 Rubrics as Rewards | "not adopting rubric path" | RQ1 and framework C3 both name rubrics; a scope change needs a dated amendment | Reverse, or amend the RQ first |
| S36, S42 | "too broad", "too distant" | Both meet IC1(b) as written | Reverse, or justify |
| S40 Trust But Verify | "budget beyond project scope" | Project feasibility is not eligibility | Reverse, or justify |
| S03 LAVE | Quality (n=8, no benchmark) | §6 says quality should inform comparison, and S03 is a validation seed. S27 has n=22 and a heuristic reference, so the rule would need to apply there too | **Recommend reinstating** with a low quality score |
| S30 | "only if small enough to test" | Feasibility, as above | Decide on IC1(c) |
| S44 UniCreative | "not video"; abstract only | See `fulltext_screening_packet.md` | Read and re-decide |
| S08 Thinking on Shots | Included from A1 as a contrast case | Full text shows pixel-level editing with generative models (ADD, DELETE, MODIFY on entities), which meets EC1 as applied to S18, S29, S31, S33 and S35 | **Decide: exclude (16 studies remain), or keep and explain why it is treated differently** |

## Worked examples (§4.1)

- **Included: S01 RefineCut.** An LLM planner makes clip, trim and order decisions over a timeline and is
  trained against a verifier (Sect. 2-3). Meets IC1(a) and IC1(b). It is peer-reviewed at EMNLP 2026 and
  reports method and results.
- **Excluded: S45 AMP.** Physics-based character animation that matched a stray term in run ACM-2. There are no
  video-editing decisions, so EC4 applies.
- **Borderline, then excluded: S29 AVE-Compass.** Included at title/abstract because it evaluates audio-visual editing
  and proposes a planning agent. The full text shows generative models changing pixels and audio, with no clip or
  timeline decisions (Sect. 5.1, pp.7-8), so EC1 applies.
