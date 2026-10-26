# 🗺️ ROADMAP.md — UX Overhaul Plan

Working document for the UX improvement effort started **2026-07-18** after a full pipeline test.
For how the pipeline works internally see [SYSTEM.md](SYSTEM.md). For setup see [README.md](README.md).

**Status: Phase 1 not started yet.** This doc records what was observed during testing, what was decided, and what remains.

---

## Guiding philosophy

**Progressive disclosure** — full control for users who want it, zero-effort one-shot generation for users who don't:

- Every step appears with a **smart default already selected** (default voice, "surprise me" background, hormozi captions).
- Advanced options live behind a collapsed "Customize" section, never in the main flow.
- End goal: a **"Quick Generate" one-shot mode** (topic in → final video out, no stops) alongside the current six-step "Studio" wizard. Cheap to build since the backend is already six independent API calls.

---

## Observations from testing (2026-07-18) and decisions made

### 1. Script step
- Script is shown read-only; user wants to edit/add words. **Decision:** make it an editable textarea with a **live word count + estimated duration** (from `LENGTH_TARGETS` calibration in `backend/services/groq_service.py`; ~2 words/sec for F5, faster for Orpheus). Color the badge green inside the target window, amber outside. **Warn, don't block** — audio duration follows the script and video is stitched to audio duration, so nothing breaks. On accept, run the edited text through `_clean_script()` server-side (small validate endpoint) to catch digits/brackets/emojis the user typed.

### 2. Audio step
- **Voice previews:** F5 clone voices already have a working "Play Sample" (plays the reference wav). **Orpheus API voices have no preview at all** — `tts_service.list_voices()` returns `url: None` for them, so the button never renders. **Decision:** lazily generate one short sample sentence per Orpheus voice via the API, cache the wavs permanently in `backend/assets/voice_samples/`, serve as previews. The post-generation preview player stays as-is.
- **BUG — player bar said 0:30 while duration said 25.0s:** the audio URL is always `/outputs/<job>/audio.wav` (same URL across regenerations within a job), so the browser served stale cached metadata from a previous take. **Fix:** cache-buster query param on `audioUrl` (`?t=Date.now()`) and/or `Cache-Control: no-store` on `/outputs/`.
- **Upload own reference voice for cloning (Phase 3):** natural fit — F5 is zero-shot, an upload is just a wav landing in `assets/voices/`. Checks: accept wav/mp3/m4a → transcode to wav; enforce 3–15s (guide toward 8–15s per SYSTEM.md); cheap pydub quality heuristics (clipping, low RMS, long silences) as warnings; auto-transcribe with Whisper and **show the transcript for user correction** (corrected sidecar beats a Whisper guess); required "I own this voice / have permission" checkbox.
- **Upload pre-generated narration, skipping our TTS (Phase 3):** works because WhisperX is *forced* alignment — it doesn't care where the audio came from. Accept file → transcode → run existing alignment → sanity-check coverage vs script, warn on mismatch. UI becomes three tabs: **Preset voices / Clone my voice / Upload my narration**.
- **Paste own script from the start (Phase 2):** "Write it myself" toggle on step 1. Run `_clean_script()` + number normalization, show word count vs chosen length, optional LLM "polish for TTS" pass. Must also generate the Kling `video_prompt` from the script (normally produced during generation).

### 3. Background video step
- User only sees category cards, never actual clips — picking is blind. **Decision:** two-level flow: category card offers **"🎲 Surprise me"** (current random-stitch behavior, remains the default) and **"Browse clips"** → thumbnail grid. New endpoint `/api/video/categories/{id}/clips`; poster frames extracted with ffmpeg on first request and cached (e.g. `.thumbs/` beside clips). Click thumbnail → muted looping preview; selecting a clip loops/trims it to audio duration instead of random stitching.

### 4. Captions step
- Current previews are faked with styled HTML spans in `CaptionPicker.jsx`. **Decision:** pre-render one short real mp4 loop per style (2–3s, fixed phrase, through the actual libass pipeline) committed as static assets — pixel-accurate, zero runtime cost.
- **Options to expose** (collapsed "Customize" section): position top/middle/bottom (`MarginV`; middle matters because bottom collides with TikTok/Reels UI), highlight color swatches, font size S/M/L. **Not** font family yet (libass font matching is finicky). All are just parameters into the ASS `Style:` line.
- **Numbers as digits in captions while TTS speaks words:** needs a display-text layer. The spoken script ("nineteen sixty-nine") goes to TTS + alignment as today; a mapping of spoken-word-spans → display tokens (`["nineteen","sixty","nine"] → "1969"`) lets the caption builder collapse each span into one token spanning first-word start → last-word end. Get the mapping for free by having the LLM write digits and expanding with `num2words`. Handles %, $, decimals later. Works with all four caption styles.

### 5. Progress, previews, navigation
- **Progress:** every backend call is a synchronous POST, so no real progress exists today. V1 (Phase 1): elapsed time + staged status text ("Generating chunk 2 of 5…") + honest estimate ranges. V2 (Phase 3): async jobs polled via `/api/job/{id}/progress` or SSE; ffmpeg gives real percent via `-progress` (out_time ÷ audio duration); Orpheus per-chunk percent; F5 estimated from rolling averages. No fake precise ETAs.
- **Composite preview at each stage: decided NO** — showing an unfinished composite after every step looks broken and doubles render work. Show each stage's own artifact well instead. Optional middle ground (later): "Quick preview" button rendering first ~8s at low res / ultrafast preset before committing to the full render.
- **Back navigation: decided YES, essential.** All state lives in one object in `frontend/src/App.jsx`; all artifacts persist under `backend/outputs/<job_id>/`. Make completed steps in `StepIndicator` clickable. **Invalidation chain:** script changed → audio + alignment stale; audio changed → alignment stale (rerun automatically), background kept (warn only if duration changed materially); background and captions independent. Looking back invalidates nothing — only regenerating does. **Persistence:** write `state.json` into the job dir after each step (+ localStorage mirror) so refresh/return resumes the job. Retain job dirs ~7 days, cleanup on backend startup.

### Bugs found while reading code
- `frontend/src/components/RenderProgress.jsx` line ~4: stale `CAPTION_LABELS` map (`two_word`, `word_by_word`, `highlighted`) — actual styles are hormozi/karaoke/pop/two_word, so the Render Summary shows an empty caption label for three of four styles.
- Audio player cache bug (described in §2 above).

---

## Implementation plan

### Phase 1 — bugs + quick wins ✅ DONE (2026-07-18)
1. ✅ Audio URL cache-buster (`?t=<timestamp>` in `VoiceSelector.jsx` — fixes 30s/25s player conflict) + fixed stale `CAPTION_LABELS` in `RenderProgress.jsx`.
2. ✅ Editable script textarea (`ScriptReview.jsx`) with live word count vs target window (`target_min/max` now returned by `/api/script/generate`) + duration estimate; new `/api/script/validate` endpoint runs `_clean_script` on edited text — if cleaning changed anything, the cleaned version is shown with a notice before advancing.
3. ✅ Orpheus voice samples: `backend/scripts/generate_voice_samples.py` (rerunnable; skips existing, `--force` to redo) generated all six into `assets/voice_samples/`; `list_voices()` now returns their URLs so every voice shows "Play Sample". `generate_voice_sample()` in `tts_service.py` is reusable for future voices.
4. ✅ Back navigation: clickable `StepIndicator` (any step up to `maxStep`), invalidation chain in `App.jsx` (script change/regenerate clears audio + clamps maxStep; looking back changes nothing), localStorage session resume on refresh. *(Server-side `state.json` deferred to Phase 3 async work — localStorage covers the single-user local case.)*
5. ✅ V1 progress polish: elapsed-seconds tickers on audio generation and final render + engine-aware estimate text; `badge-yellow` → real `badge-amber` class.

Also fixed while testing: `start_backend.bat` now sets `PYTHONUTF8=1` — the backend's emoji `print()`s crashed TTS requests under a cp1252 console (`'charmap' codec can't encode`).

Post-review fixes (same day, after user feedback):
- Script-editing guidance moved out of the card subtitle into a small muted hint below the textarea.
- Render result now persists in app state/localStorage (`final` in `App.jsx`) — navigating away and back to Render shows the finished video with Download + "Render Again"; invalidated when audio, background, or caption style changes. Final video URL also gets the cache-buster treatment.

### Phase 2 — control surfaces ✅ DONE (2026-07-18)
6. ✅ Clip browser: `/api/video/clips/{category}` returns name/url/thumb_url/duration per clip (poster frames cached in `.thumbs/` beside clips, generated on first request via ffmpeg; durations parsed from ffmpeg stderr — no ffprobe in env). `/api/video/preset` takes optional `clip` to loop one specific clip instead of stitching the category. Frontend: category → "🎲 Surprise Me" (default) or "🖼 Browse Clips" grid; selected thumbnail becomes a muted looping preview.
7. ✅ Caption customization: `build_ass()` takes options {position: bottom/middle/top (Alignment+MarginV), size: small/normal/large (fontsize ×0.85/1/1.15), highlight: #RRGGBB (hormozi inline color, karaoke PrimaryColour)}; threaded through `/api/compose/render` as `caption_options`. `backend/scripts/generate_caption_previews.py` renders real 3s preview loops per style through the actual libass pipeline into `assets/caption_previews/` (gitignored, regenerable); CaptionPicker plays them and has a collapsed "Customize" section (position/size/highlight swatches).
8. ✅ Digits in captions: `services/text_service.py` — `expand_numbers()` turns display script ("1969", "35%", "$185,000,000", "3rd", "2.5", "covid-19") into spoken words + a token map; TTS speaks the expansion (`tts_service.generate_audio` expands internally); WhisperX aligns the spoken words and `merge_alignment()` collapses each span back into the display token with merged timing (fallback to spoken words on count mismatch). Script prompt now asks for digits; word counts everywhere are SPOKEN counts (`groq_service.spoken_word_count`). Requires `num2words` (added to requirements.txt — existing envs: `pip install num2words`).
9. ✅ Paste-your-own-script: `/api/script/custom` cleans the script, generates the Kling prompt from it, returns spoken word count vs targets. TopicInput has "✨ Generate from a topic" / "📝 I'll write it myself" tabs; user scripts flow into ScriptReview with Regenerate hidden (no topic to regenerate from).
10. ✅ Estimate-based progress bars: shared `ProgressBar.jsx` fills to 85% over the estimate, crawls to 95% and holds, completes when the response lands. Wired into audio generation (Orpheus ≈ 5+0.08·words s, F5 ≈ 15+0.7·words s), alignment (~15s), preset stitching (≈ 8+0.25·duration s), Kling (~160s), final render (≈ 12+1.2·duration s).

Phase 2 verified end-to-end 2026-07-18: custom script with digits → Orpheus audio → merged timestamps ("$185,000,000." spans its seven spoken words) → specific clip via browser → middle-position large blue-highlight hormozi captions → final render frame-checked.

### Phase 3 — power features ✅ DONE (2026-07-19)
10. ✅ Upload reference voice: `POST /api/audio/upload-voice` (multipart) — transcodes any format to 24k mono wav, enforces 3–20s, pydub quality warnings (clipping / too quiet), Whisper-transcribes for the sidecar and returns the transcript for user correction (`POST /api/audio/voice-transcript` saves it), consent checkbox required. `DELETE /api/audio/voices/{id}` removes local voices (✕ on cards). VoiceSelector "⬆ Clone My Voice" tab.
11. ✅ Upload own narration: `POST /api/audio/upload-narration` transcodes into the job's `audio.wav`, existing forced alignment runs on it. **Mismatch detection**: forced alignment stretches ANY words over audio, so the real signal is comparing WhisperX's transcription (numbers expanded to match) against the expected script — word-set overlap < 0.55 (or >20% unalignable words) → `low_confidence` warning in the align response, surfaced as a banner. VoiceSelector "🎧 Upload Narration" tab.
12. ✅ Real progress: in-memory registry (`services/progress_service.py`) + `GET /api/progress/{job_id}`, polled 1/s by `ProgressBar` when given a jobId. Real percent from ffmpeg `-progress pipe:1` (stitch + final render — `run_ffmpeg_with_progress()` in ffmpeg_service; stderr MUST go to a temp file, a stderr pipe deadlocks once its buffer fills) and Orpheus chunk counts; stage messages from F5/WhisperX. Remaining time derived from the real rate ("43% · ~12s left"); falls back to the estimate fill when no report exists. Endpoints stay synchronous — polling works because FastAPI runs sync handlers in a threadpool. (Full async/SSE not needed at this scale; revisit only if the app goes multi-user.)
13. ✅ Quick Generate: "⚡ Quick Generate" on step 1 chains script → first Orpheus voice (fallback: first clone) → alignment → random available category stitch → hormozi-default render, showing a 5-stage checklist with live progress bars. Lands on the result screen as a normal job (all steps marked done, studio navigation works). Cancel stops after the current stage and drops into Studio at the furthest completed step; errors offer "Continue in Studio". Not persisted mid-run — a reload never silently restarts the pipeline.

---

## UI redesign ✅ (2026-07-19)

Full visual overhaul after user feedback ("childish", then "no purple, no floating card"): **strict monochrome** — pitch-black theme by default, full-white light mode (toggle at the sidebar bottom; `data-theme` on `<html>`, persisted as `fuse_theme`). The accent IS white in dark mode / black in light mode (still travels as `--purple` in the variable set so inline styles didn't need touching; `--accent-contrast` is the text-on-accent color). Green/amber/red remain only as functional status colors. **Layout is an app shell**: fixed left sidebar (logo, vertical clickable step list, Start Over + theme toggle at the bottom) with the content column to the right — no more card floating in a void; collapses to a top bar under 760px. Every emoji replaced with stroke SVG icons (`components/Icon.jsx`; `StepIndicator.jsx` deleted — steps live in the sidebar now); category cards show a real poster-frame thumbnail (first clip, `thumb_url` on `/api/video/categories`). **Buttons are "keycap" style** — white key on black (inverted in light), inner top highlight + hard bottom edge, sink 1px on press, light-sweep across the primary CTA on hover.

## Status: all three phases complete

Everything from the original 2026-07-18 testing session is implemented and verified. Remaining ideas (not committed to): low-res "Quick preview" button before final render; per-machine rolling-average estimates; async/SSE if the app ever goes multi-user; font-family caption option once libass matching is made robust.

Researched 2026-07-19 (not implemented): **Background music** — bundling in the repo is only safe for CC0/public-domain tracks (FreePD's 800+ CC0 catalog survives at github.com/0lhi/FreePD after the site closed); Pixabay/Mixkit are free + no attribution for use *in rendered videos* but their licenses bar redistributing the standalone files, so those fit an auto-discovered `assets/music/` folder the user fills themselves (mirroring how presets work). MusicGen weights are CC-BY-NC — no commercial use; ACE-Step (Apache 2.0, 8GB VRAM min) could generate original tracks locally instead. **Local image gen on the 3060 Ti (8GB)** — ✅ **implemented 2026-07-21, but NOT with Z-Image.** The earlier note assumed one image per video; a background actually has to cover the whole narration (~12 stills for a 60s script), which inverts the model choice:
- **Per-image speed dominates.** 12 images × 30s (Z-Image) = 6 minutes per video — slower than the Kling API it replaces. SDXL at 4 steps (DMD2 LoRA) is a few seconds per image.
- The 3060 Ti is **Ampere and has no FP8 tensor cores**, so the "~13s/image" FP8 figure quoted above came from a 40-series card; on this hardware FP8 saves memory but not time.
- **VRAM was the blocker, not model size**: F5-TTS and WhisperX were cached in module globals and never freed, leaving ~3GB resident during the background step. Fixed with `gpu_service.free_vram()` — see SYSTEM.md § VRAM Management.

Verified 2026-07-21 on the 3060 Ti: **6.4s per image, 5.82GB peak VRAM**, 51s end-to-end for a 15s video (3 images) including the ~25s cold model load; ~2min projected for a 60s video vs Kling's ~160s and credit cost. Output is photoreal and correctly framed 9:16.

**Layouts added 2026-07-21** (same session): the background step now offers three shapes — gameplay only (the existing preset path, unchanged), **split screen** with AI stills over looping gameplay, and **images only** — plus a **Ken Burns on/off toggle**. Measured assembly cost for a 20s output with 5 stills: Ken Burns 4.1s, static 3.0s, split 15.8s — the Ken Burns toggle is a taste choice, not a speed lever; image generation dominates total time. Split stills are generated square and cropped because the half-frame is ~9:8, outside SDXL's training buckets.

**Bug found in first release, fixed same day:** `zoompan`'s `d` counts frames emitted *per input frame*, so feeding it `-loop 1 -t` made the first still expand across the entire video (visibly restarting its zoom) while every later still never appeared. Fixed by feeding the Ken Burns path a single input frame. Worth recording because the original verification — checking output duration, resolution, and one extracted frame — passed cleanly on broken output. The check that catches it is comparing frame hashes sampled from the middle of each segment.

Shipped: `services/image_service.py` (SDXL + DMD2 4-step, fp16-fix VAE, 768×1344, Ken Burns via zoompan), `services/gpu_service.py`, `groq_service.generate_scene_prompts()`, `POST /api/video/ai-images`, a third "Free — AI Images (local)" tab in `VideoSelector.jsx`, and `scripts/download_image_models.py`. Z-Image Turbo remains interesting as a future *quality* tier if a "hero image" mode is ever added — the unload plumbing is what would make it fit.

---

## Manim explainers (started 2026-08-01) — 🗄️ ARCHIVED (2026-09-24)

> **Archived: not part of the current plan.** Phases 0–2.2 below are built and
> still ship — the Manim tab works when manim is installed — but nothing further
> is scheduled. Phase 3 (free-form codegen) and the deferred items at the end of
> this section are **not** open work; they stay here as a design record for
> whoever revives the lane. Do not start them without the user asking.

A fourth background source: animated maths/CS explainers in the 3Blue1Brown
idiom, rendered locally with Manim Community 0.20. Full internals in
[SYSTEM.md](SYSTEM.md) § Manim Explainers.

**Decisions made up front** (user choices, 2026-08-01):
- **9:16 only.** 16:9 long-form was considered and rejected for now — it would
  mean making frame size a job parameter across `caption_service`,
  `preset_service` and `image_service`. Revisit if the content demands it.
- **MiKTeX installed**, so MathTex/Tex are available. The path degrades
  gracefully without it (text/plot/diagram/code beats still render).
- **Templates first, free-form codegen later.** The LLM picks a template and
  fills slots; it never writes Python.
- **Style: 3b1b, but self-contained** — no cliffhangers, no "part two", no
  teasing a longer video. Enforced in the new `explainer` tone's voice block in
  `groq_service.TONES`, since the other three tones are all shorts-narrator
  personas built around intrigue.

**Why templates rather than generated Manim code.** The very first harness
render made the case: a hand-picked `y_range` let a plotted curve run clean off
the axes, because Manim does not clip a plot to its axes — and the render still
exited 0 at the right resolution and duration. `PlotBeat.fit_y_range()` samples
the function instead. Generated code reproduces that class of error freely;
templates cannot.

**Why beat splitting is deterministic.** Asking the model for beats *with* their
narration text means matching that text back to the script to find its timing,
and one paraphrased word desynchronises video from audio. The script is split
here; the model only ever fills slots for a beat it is handed.

### Phase 0 — install + harness ✅ (2026-08-01)
`pip install manim` resolved cleanly into the existing 3.11 env — no numpy /
pillow / scipy / networkx changes, so no separate venv was needed. Built
`manim_service` (availability, PyAV `probe_video`, subprocess `render_file`),
`manim_scenes/vertical.py`, and the probe + preview harness. Measured 0.89×
realtime at 1080×1920.

### Phase 1 — template library ✅ (2026-08-01)
Nine templates, `theme.py`, `BeatScene` (spec-driven, fraction-of-budget
timing), and `manim_gallery.py`. Whole library renders in 23s at preview size.

### Phase 2 — narration sync ✅ (2026-08-01)
`beat_service` (sentence splitting, positional span mapping, gapless grouping),
`groq_service.generate_beat_specs()` + the `explainer` tone, duration conforming
and concat in `manim_service.build_background()`, per-beat frame verification,
`POST /api/video/manim`, and a fourth tab in `VideoSelector.jsx` that only
appears when manim is installed. Verified end to end through the UI: 4 beats,
1080×1920, 35.767s for a 34.25s narration, real progress reporting.

### Phase 2.1 — visual vocabulary + UX corrections ✅ (2026-08-01)

From user feedback on the first real explainer render ("the only diagrams the
model makes are fucking flowcharts and plain texts"):

- **Library 9 → 20 templates.** The nine originals had exactly one that drew a
  mathematical object, so `DiagramBeat` became the model's answer to everything —
  a modular-arithmetic beat rendered as a three-box flowchart. Added
  `NumberGridBeat`, `AreaUnderCurveBeat`, `GridTransformBeat`, `UnitCircleBeat`,
  `PolygonBeat`, `GraphBeat`, `ConvergenceBeat`, `VennBeat`, `MatrixBeat`,
  `TimelineBeat`, `ComparisonBeat`. The prompt now carries a narration→template
  mapping and caps StatementBeat and DiagramBeat at one use each per video.
  Verified over four consecutive LLM runs: varied, mathematical, no flowcharts.
- **Spec validation before render.** Real model output kept killing beats:
  `"limit": "∞"`, `"expression": "1/n"`, `"values": ["lots"]`. Numeric slots are
  now coerced or dropped, function strings are compiled and sample-evaluated, and
  every LaTeX slot falls back to plain text rather than raising. Fallback rate
  went from ~1 beat per run to zero across four runs.
- **`explainer` is now a step-1 choice**, not a background option discovered at
  step 5 — the script style has to be decided before the script is written. It
  also preselects the Manim tab.
- **Session moved to `sessionStorage`.** `localStorage` meant closing the tab and
  coming back reopened a stale job. Refresh still resumes; theme stays in
  `localStorage`.

Two geometry bugs found by the gallery and fixed: a transformed `NumberPlane`
grows past the frame (the plane is now pre-scaled so the *transformed* extent
fits), and Venn labels straddled their own circles (cleared by radius plus half
the label's width).

### Phase 2.2 — no text cards ✅ (2026-08-01)

User feedback on a real render: text-only beats "look bad when there's captions
so they should NOT BE THERE AT ALL". Correct — the pipeline burns word-by-word
captions over the background, so a prose card shows the viewer the same sentence
twice.

`TitleBeat` and `StatementBeat` were **deleted**, not discouraged in the prompt:
a template that exists eventually gets picked. The fallback that every failure
path lands on used to be a text card of the narration — the exact thing being
removed — so it became `AmbientBeat`, three text-free motifs (dot lattice,
concentric rings, drifting rules) cycled by beat index so consecutive fallbacks
never look alike. `manim_probe.py` now asserts no text-only template has returned.

Short `title` labels on drawn visuals were kept deliberately: they name the
object, sit at the top away from the caption band, and are not what the narrator
is saying. Verified over three LLM runs — every beat a drawn visual, no cards.

**Deferred / open:**
- **Layout under-fills the frame** — content sits in the upper ~60% with more
  dead space above the caption band than the captions need. Formula and code
  beats in particular read small on a phone. One change in
  `_TitledBeat.content_box()`; left alone pending a taste call.
- **Phase 3, free-form codegen** behind a flag: AST allowlist, subprocess
  timeout, render-error repair loop, template fallback. The subprocess isolation
  and verbatim-stderr plumbing in `render_file()` were built for this.
- Captions over a diagram are visually noisy — `caption_options` already has
  position/size, but a "none" style may be worth adding for this source.

## Notes for future sessions

- Run the backend with `start_backend.bat` ("it just works").
- Update the checkboxes above as items land; move decided-against ideas here with the reason rather than deleting them.
- Decided against: automatic composite previews at every stage (looks unfinished, doubles work); exposing font family in caption options for now (libass matching is fragile).
