# Independent screening packet — for SA (Saim Ali Abbasi)

Created 2026-10-27 by MA through a shared screening session. This packet is for your
**independent** pass over the agreed paired subset (10 records ≈ 19% of the 52-row pool;
stratified to span obvious inclusions, borderlines and obvious exclusions).

## Independence rules (README sheet, 'Screening')

1. Do **not** look at columns I–M (decisions) or N (machine hints) of these 10 rows in
   `screening_spreadsheet.xlsx` before you have finished your own pass.
2. Decide on title + abstract alone (abstracts below; links included where access helps).
3. For each record record: **Include / Exclude / Uncertain** + a one-line reason.
4. Return your decisions to MA; then reconcile together and enter the agreed call in
   the sheet with both initials (`MA+SA`); note any persistent disagreement in the
   reason cell (that record of disagreement is a deliverable, not a problem).

## Screening criteria in one line (PICOC, frozen in `assignment2_framework.md`)

Does the record concern **LLM(-agent)-based models making video-editing decisions**
(clips, cut/timing, timeline) — incl. how such decisions are **trained** (verifiable
rewards: RLVR/GRPO, reference/self-principled rewards) or **evaluated** (benchmarks,
human raters, reward hacking) — for **short-form/consumer** contexts? Studies outside
this population are excluded; borderline-but-probably-relevant = Uncertain.

---

## The 10 records

### S03 — LAVE: LLM-Powered Agent Assistance and Language Augmentation for Video Editing
- IUI 2024 (peer-reviewed conference) · DOI 10.1145/3640543.3645143 · arXiv:2402.10294
- Abstract: "Video creation has become increasingly popular, yet the expertise and effort
  required for editing often pose barriers to beginners. In this paper, we explore the
  integration of large language models (LLMs) into the video editing workflow... LAVE
  automatically generates language descriptions for the user's footage... When the user
  provides editing objectives, the agent plans and executes relevant actions to fulfill
  them. Moreover, LAVE allows users to edit videos through either the agent or direct UI
  manipulation... Our user study, which included eight participants ranging from novices
  to proficient editors, demonstrated LAVE's effectiveness."

### S12 — GLANCE: A Global-Local Coordination Multi-Agent Framework for Music-Grounded Non-Linear Video Editing
- arXiv preprint (arXiv:2604.05076; OpenReview copy: CoRR 2026, forum?id=QItkjlPRwf) ·
  MM 2026 claim seen in a community list — UNVERIFIED, treat as preprint
- Abstract: "Music-grounded mashup video creation is a challenging form of video
  non-linear editing... GLANCE adopts a bi-loop architecture: an outer loop performs
  long-horizon planning and task-graph construction, and an inner loop adopts the
  'Observe-Think-Act-Verify' flow for segment-wise editing tasks and their refinements...
  we construct MVEBench... and propose an agent-as-a-judge evaluation framework for
  scalable multi-dimensional assessment... GLANCE improves over the strongest baseline by
  33.2% and 15.6%... Human evaluation further confirms..."

### S13 — CutClaw: Agentic Hours-Long Video Editing via Music Synchronization
- arXiv preprint (arXiv:2603.29664)
- Abstract: "we introduce CutClaw, an autonomous multi-agent framework designed to edit
  hours-long raw footage into meaningful short videos that leverages the capabilities of
  multiple Multimodal Language Models (MLLMs) as an agent system... a Playwriter Agent
  orchestrates the whole storytelling flow and structures the long-term narrative,
  anchoring visual scenes to musical shifts... Editor and Reviewer Agents collaboratively
  optimize the final cut via selecting fine-grained visual content based on rigorous
  aesthetic and semantic criteria."

### S15 — AutoMatch: A Large-scale Audio Beat Matching Benchmark for Boosting Deep Learning Assistant Video Editing
- ACM MM 2023 (venue claim — verify) · arXiv:2303.01884
- Abstract: "we investigate a novel and practical problem, namely audio beat matching
  (ABM), which aims to recommend the proper transition time stamps based on the
  background music... a large-scale audio dataset, i.e., the AutoMatch with over 87k
  finely annotated background music... we also propose a novel model termed BeatX to
  tackle this challenging task... AutoMatch is the first large-scale dataset to tackle
  the audio beat matching problem."
- Note: pre-LLM (2023); supervised deep-learning model, no LLM/agentic planning, no RL.

### S18 — Let Your Video Listen to Your Music!
- arXiv preprint (arXiv:2506.18881)
- Abstract: "Aligning the rhythm of visual motion in a video with a given music track is
  a practical need in multimedia production... we propose a novel and efficient
  framework, termed MVAA (Music-Video Auto-Alignment), that automatically edits video to
  align with the rhythm of a given music track... modularize the task into a two-step
  process: aligning motion keyframes with audio beats, followed by rhythm-aware video
  inpainting... a frame-conditioned diffusion model to generate coherent intermediate
  frames."

### S24 — Generative AI for Video Trailer Synthesis: From Extractive Heuristics to Autoregressive Creativity
- WSDM Companion 2026 (peer-reviewed companion volume) · DOI 10.1145/3779211.3793162 ·
  arXiv:2604.04953
- Abstract: "The domain of automatic video trailer generation is currently undergoing a
  profound paradigm shift, transitioning from heuristic-based extraction methods to deep
  generative synthesis... early methodologies relied heavily on low-level feature
  engineering, visual saliency, and rule-based heuristics to select representative
  shots... This survey provides a comprehensive technical review of this evolution, with
  a specific focus on generative techniques including autoregressive Transformers,
  LLM-orchestrated pipelines, and text-to-video foundation models... establishes a new
  taxonomy for AI-driven trailer generation."

### S25 — Understanding How Creators Collaborate with Conversational Agents in Short-Form Video Production
- CHI EA 2026 (extended abstract) · DOI 10.1145/3772363.3798927
- Abstract: "AI-supported Short-Form Video Generator (ASVG) can accelerate short-form
  video production, yet creators still struggle to maintain control... we present an
  empirical study to investigate how creators use and perceive a Conversational Agent
  (CA) within ASVG across four stages: planning, performance, editing, and
  uploading/management... a user study with 12 participants... creators used the CA for
  iterative refinement and context-aware guidance while maintaining ownership..."

### S37 — A survey of reward hacking in agentic large language model systems
- Discover Artificial Intelligence 6:825 (2026), open access, peer-reviewed journal
  review · DOI 10.1007/s44163-026-01980-z ·
  https://link.springer.com/article/10.1007/s44163-026-01980-z
- From the article page: treats reward hacking in agentic LLM systems as a system-level
  alignment problem; documents empirical failure modes (e.g., feature-level exploitation
  of proxy scores) and layered defenses across data, reward design, optimization,
  verification, runtime isolation, monitoring, and governance. (Read the abstract/
  intro on the linked article page for the formal text.)

### S45 — AMP: adversarial motion priors for stylized physics-based character control
- ACM Transactions on Graphics 40(4) (SIGGRAPH 2021) — peer-reviewed journal ·
  DOI 10.1145/3450626.3459670 · arXiv:2104.02180
- Abstract: "...we propose to obviate the need to manually design imitation objectives
  and mechanisms for motion selection by utilizing a fully automated approach based on
  adversarial imitation learning. High-level task objectives that the character should
  perform can be specified by relatively simple reward functions, while the low-level
  style of the character's behaviors can be specified by a dataset of unstructured motion
  clips... These motion clips are used to train an adversarial motion prior, which
  specifies style-rewards for training the character through reinforcement learning."

### S48 — LLM-Powered Nuanced Video Attribute Annotation for Enhanced Recommendations
- RecSys 2025 Industry Track (extended abstract w/ poster) · DOI 10.1145/3705328.3748103 ·
  arXiv:2510.06657
- Abstract: "This paper presents a case study of deploying Large Language Models (LLMs)
  as an advanced 'annotation' mechanism to achieve nuanced content understanding (e.g.,
  discerning content 'vibe') at scale within a large-scale industrial short-form video
  recommendation system... LLMs outperforming human raters in offline annotation quality
  for nuanced attributes and yielding significant improvements of user participation and
  satisfied consumption in online A/B tests."

---

## Your decision table (copy results to MA when done)

| ID | Short name | Your call (Include/Exclude/Uncertain) | One-line reason |
|----|-----------|----------------------------------------|-----------------|
| S03 | LAVE | | |
| S12 | GLANCE | | |
| S13 | CutClaw | | |
| S15 | AutoMatch | | |
| S18 | Let Your Video... | | |
| S24 | Trailer survey | | |
| S25 | Creators + CA (CHI EA) | | |
| S37 | Reward-hacking survey | | |
| S45 | AMP (character anim.) | | |
| S48 | LLM annotation (RecSys) | | |
