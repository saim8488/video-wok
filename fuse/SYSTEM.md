# 🔧 SYSTEM.md — Fuse Internals

Technical reference for how the pipeline works. For installation and running the app, see [README.md](README.md).

---

## Pipeline Flow

Each video is a **job** (UUID) that moves through six steps. Every step is a separate API call, so the frontend can show progress and let the user intervene (edit the script, pick a voice, etc.).

```
Topic ──▶ 1. Script (Groq LLM) ──▶ 2. Review/Regenerate
                                        │
                                        ▼
          3. TTS (F5-TTS voice clone) ──▶ audio.wav
                                        │
                                        ▼
          4. Alignment (WhisperX forced) ──▶ timestamps.json
                                        │
                                        ▼
          5. Background (preset clip / local SDXL / Manim / Kling AI) ──▶ background.mp4
                                        │
                                        ▼
          6. Compose (FFmpeg + libass) ──▶ final.mp4
```

### API Endpoints

| Endpoint | Purpose |
|---|---|
| `GET  /api/script/tones` | List tone presets |
| `POST /api/script/generate` | Topic + length + tone → script + Kling prompt (+ `target_min`/`target_max` word window) |
| `POST /api/script/custom` | User-written script → cleaned + Kling prompt generated from it |
| `POST /api/script/validate` | User-edited script → `_clean_script()`-normalized version + word count vs target window |
| `GET  /api/audio/voices` | List reference voices |
| `POST /api/audio/generate` | Script + voice → cloned narration (digits expanded to spoken words) |
| `POST /api/audio/upload-voice` | Multipart clip upload → transcode, 3–20s check, quality warnings, Whisper transcript |
| `POST /api/audio/voice-transcript` | Save the user-corrected reference transcript |
| `DELETE /api/audio/voices/{id}` | Remove a local reference voice |
| `POST /api/audio/upload-narration` | Multipart audio → becomes the job's `audio.wav` (skips TTS) |
| `POST /api/align/run` | Audio + script → word-level timestamps (display tokens: digits kept) + mismatch confidence |
| `GET  /api/progress/{job_id}` | Live stage/percent for the job's in-flight step (polled by the UI) |
| `GET  /api/video/categories` | List preset background categories |
| `GET  /api/video/clips/{category}` | Clip metadata: name, url, cached thumbnail, duration |
| `POST /api/video/preset` / `/generate` | Background from presets (optionally one specific `clip`) or Kling AI |
| `POST /api/video/ai-images` | Background from local SDXL stills (script → N scene prompts); `layout` images/split, `ken_burns`, `category` for the split's gameplay half |
| `GET  /api/video/manim/availability` | Whether Manim renders here, and whether LaTeX is present |
| `POST /api/video/manim` | Background from a Manim explainer animation, beats timed to the alignment |
| `POST /api/compose/render` | Everything → final captioned MP4 (`caption_options`: position/size/highlight) |

### Job Directory Layout

`backend/outputs/<job_id>/`:

| File | Written by |
|---|---|
| `audio_raw.wav` → `audio.wav` | TTS step (pydub re-encodes for consistency) |
| `timestamps.json` | Alignment step — `[{word, start, end}, …]`, words uppercased |
| `background.mp4` | Video step |
| `images/sceneNN.png` | AI-background step only — the stills before animation |
| `manim/beatNN/`, `manim/segments/` | Manim step only — per-beat renders and their conformed segments |
| `captions.ass` | Compose step (kept for debugging caption issues) |
| `final.mp4` | Compose step |

---

## Script Generation (`services/groq_service.py`)

### Model

- Primary: `openai/gpt-oss-120b` (Groq production model — fast, cheap, strong writer). For gpt-oss models `reasoning_effort="low"` is passed to keep latency down.
- Automatic fallback: `llama-3.3-70b-versatile` if the primary model errors.
- Override with the `GROQ_MODEL` env var — no code change needed.

### Tone presets

`TONES` maps a tone id → a **voice block** swapped into the system prompt. Structure, safety rules, and the few-shot example never change between tones; only the narrator persona does. Current tones: `documentary` (calm, precise), `explainer` (maths/CS, self-contained — no cliffhangers; also preselects the Manim background), `intrigue` (low, conspiratorial — but facts must stay real), `hype` (fast, punchy). Adding a tone = adding one dict entry; the frontend dropdown in `TopicInput.jsx` has a matching list.

### TTS-safety rules baked into the prompt

The script text is fed **directly** to the voice engine and the caption aligner, so the prompt bans anything unspeakable:

- No stage directions (`[gasps]`, `(beat)`) — TTS would read them aloud and WhisperX would caption them.
- All numbers written as spoken words ("nineteen sixty-nine", not "1969").
- No digits, unit abbreviations, emojis, markdown, or labels.

`_clean_script()` is the safety net: strips code fences, bracket directions, `Script:` labels, and normalizes unicode punctuation (non-breaking hyphens, curly quotes, em dashes) that models like to emit and caption fonts/TTS handle badly.

### Length calibration & retry

F5-TTS runs at speed **0.85**, which lands around **115–125 spoken words/minute** (not the 140–150 of natural speech). Targets in `LENGTH_TARGETS`:

| Video length | Word window |
|---|---|
| 15 s | 26–32 |
| 30 s | 55–65 |
| 60 s | 105–120 |
| 90 s | 165–185 |

After generation the word count is checked. Within ±10% of the window → accepted. Otherwise the model gets a corrective follow-up message and retries (up to `SCRIPT_MAX_RETRIES` extra attempts); the closest attempt wins if none land.

---

## Voices / TTS (`services/tts_service.py`)

Two engines behind one interface — `generate_audio()` routes on the voice id:

| Engine | Voice ids | How it works |
|---|---|---|
| **F5-TTS** (local) | `<filename stem>` of a `.wav` in `assets/voices/` | Zero-shot cloning from your reference clip; runs on your GPU |
| **Orpheus** (Groq API) | `orpheus:<name>` — autumn, diana, hannah, austin, daniel, troy | `canopylabs/orpheus-v1-english` preset voices; very natural, instant, needs `GROQ_API_KEY_2` (falls back to `GROQ_API_KEY`). Requires a one-time terms acceptance in the Groq console. |

Orpheus notes:
- The API caps input at ~200 characters, so scripts are split on sentence boundaries (`_chunk_text`, max `ORPHEUS_MAX_CHARS`), generated per chunk, and stitched with a 120 ms breath between chunks. WhisperX alignment runs on the stitched file, so captions are unaffected.
- Orpheus speaks at natural pace (~145 wpm) while word targets are calibrated for F5 at 0.85 speed (~120 wpm) — Orpheus videos run ~15-20% shorter than the nominal length.
- Presets are hidden from `/api/audio/voices` when no Groq key is configured.
- **Preview samples:** each preset voice gets a cached preview clip in `assets/voice_samples/` (generated once by `backend/scripts/generate_voice_samples.py`, or `generate_voice_sample()` in `tts_service.py`). `list_voices()` returns the sample URL so the picker's "Play Sample" button works for API voices; F5 voices use the reference clip itself.

### F5-TTS reference clips

F5-TTS does zero-shot cloning from a single reference clip. **Clone quality is almost entirely determined by reference quality.**

### Reference clip guidelines (`backend/assets/voices/*.wav`)

- **8–15 seconds** of a single speaker, ending on a completed sentence.
- **Conversational, energetic narration** — the clone inherits the reference's prosody, so a flat reading (e.g. Harvard sentences) produces a flat narrator.
- Clean recording: no music, no reverb, no background noise, no clipping.
- Only use voices you own or have consent/license for. Cloning a real public figure's voice for published content is an impersonation risk — don't.

### Sidecar transcripts

F5-TTS needs the reference's transcript (`ref_text`). It is resolved from a **sidecar `.txt`** with the same name as the `.wav` (e.g. `narrator.wav` + `narrator.txt`):

1. If the `.txt` exists → used directly (no Whisper run).
2. Otherwise Whisper transcribes the clip **once** and writes the `.txt`.

Hand-writing/correcting the `.txt` is recommended — a corrected transcript beats a Whisper guess. Delete the `.txt` to force a re-transcription.

---

## Numbers: digits in captions, words in speech (`services/text_service.py`)

Scripts are written **with digits** ("1969", "35%", "$185,000,000") — that's what captions should show. The voice engine and the aligner need spoken words, so `expand_numbers()` produces the spoken text ("nineteen sixty nine…") plus a token map recording how many spoken words each display token expanded to. It handles years, cardinals, decimals, ordinals (3rd), percent, dollar amounts, and mixed tokens ("covid-19"); punctuation around a number stays attached so Orpheus sentence chunking is unaffected.

- `tts_service.generate_audio()` expands internally before either engine speaks.
- Alignment runs on the expanded text, then `merge_alignment()` collapses each spoken span back into its display token — "$185,000,000" gets `start` of "one" and `end` of "dollars". On a count mismatch it falls back to the spoken words unmerged (warning logged).
- All word counts shown to the user (`word_count`, length-retry check) are **spoken** counts via `groq_service.spoken_word_count()` — that's what the length calibration is in.
- Dependency: `num2words` (in requirements.txt).

## Alignment (`services/whisperx_service.py`)

WhisperX **forced alignment**: the known script (digits expanded to spoken words) is substituted as ground truth over the real audio duration, so word timestamps come from alignment, not from a fresh (hallucination-prone) transcription. Spans are merged back into display tokens (see above). Output is uppercased tokens with start/end times in `timestamps.json`.

**Mismatch detection** (mainly for uploaded narration): forced alignment will stretch *any* words over audio, so the response also compares WhisperX's actual transcription (numbers expanded to the same form) against the expected script. Word-set overlap < 0.55, or > 20% completely unalignable words, sets `low_confidence: true` — the UI warns that captions may drift.

## User Uploads (`tts_service.save_reference_voice` / `save_narration`)

- **Reference voice (cloning)**: any audio format → 24 kHz mono wav in `assets/voices/`; 3–20s enforced (8–15s recommended); clipping/quietness warnings via pydub; Whisper transcript written as the sidecar and returned for user correction (a corrected transcript beats the guess). Consent confirmation is required by the endpoint.
- **Narration (skip TTS)**: transcoded straight into `outputs/<job>/audio.wav`. Because alignment is forced, the rest of the pipeline is unchanged — the mismatch check above guards against audio that doesn't speak the script.

## VRAM Management (`services/gpu_service.py`)

The 8GB card can't hold every model at once, and each ML service caches its
model in a module global. Because the pipeline is strictly sequential, each
GPU stage calls `gpu_service.free_vram(keep=<owner>)` before loading, which
invokes `unload()` on every *other* service and then `torch.cuda.empty_cache()`.

| Owner | Service | Holds |
|---|---|---|
| `tts` | `tts_service` | F5-TTS + the Whisper model used for reference-clip transcripts |
| `whisper` | `whisperx_service` | The WhisperX transcription model (the alignment model is already function-local) |
| `image` | `image_service` | The SDXL pipeline |

Freeing is best-effort — a failed unload prints a warning and never breaks the
pipeline. Reload costs a few seconds and is only paid when the user steps back
to redo an earlier stage. Without this, the AI-background step OOMed on a card
still holding ~3GB of finished audio models.

## AI Backgrounds (`services/image_service.py`)

Local alternative to the paid Kling path: **SDXL + a 4-step distillation LoRA**,
one still per ~5s of narration, animated with an ffmpeg Ken Burns pass.

**Why SDXL and not Z-Image Turbo / FLUX.** A background must cover the whole
narration, so a 60s video needs ~12 stills. At 4 steps SDXL renders each in a
few seconds on the 3060 Ti; a 6B/12B model at 25–40s per image would take
several minutes per video — slower than the API it replaces. (The 3060 Ti is
Ampere and has no FP8 tensor cores, so FP8 builds save memory but not time.)

**Layouts** (`layout` + `ken_burns` on the request):

| Layout | Frame | Notes |
|---|---|---|
| `images` | Stills fill 1080×1920 | Generated at 768×1344 |
| `split` | Stills over gameplay, 50/50 | Stills generated **square (1024²)** and cropped — the top half is ~9:8, an aspect SDXL was never trained on, so cropping a square render beats asking for it directly. `SPLIT_TOP_FRACTION` moves the divide. |

Gameplay-only backgrounds stay on `POST /api/video/preset` — unchanged. The split
layout reuses `preset_service.build_stitched()` for its bottom half, and stitches
it *before* generating images so a bad category fails in a second rather than
after a minute of GPU work.

`ken_burns=false` swaps `zoompan` for a plain cover-crop hold. This is an
aesthetic choice, not a performance one — the measured difference is ~1s per
video. Static holds suit detailed stills that the zoom fights, and produce a
noticeably smaller file.

**The `d` trap**: `zoompan`'s `d` is frames emitted *per input frame*, so the
Ken Burns chain must be fed exactly one frame — `_segment_inputs()` passes a
bare `-i image.png` for that path and only uses `-loop 1 -t` for static holds.
Feeding zoompan a looped stream makes the first still expand to fill the entire
video, restarting its zoom on a loop while every later still silently vanishes.
This shipped as a bug once; `scripts/`-free repro is a frame-hash comparison of
mid-segment frames, which is the check worth keeping.

**Pieces that matter:**
- **VAE**: SDXL's own VAE overflows in fp16 and renders black frames —
  `madebyollin/sdxl-vae-fp16-fix` is loaded instead.
- **LoRA**: DMD2 4-step preferred, ByteDance SDXL-Lightning as fallback. They
  need different schedulers — DMD2 uses `LCMScheduler` with the fixed timesteps
  `[999, 749, 499, 249]`; Lightning uses `EulerDiscreteScheduler` with
  `timestep_spacing="trailing"`. Both run at `guidance_scale=0`.
- **Resolution**: 768×1344, the SDXL bucket nearest 9:16. Lower is tempting for
  speed but SDXL was trained near 1024² and composition degrades below ~768,
  for barely 1s/image. Upscaled to 1080×1920 during the Ken Burns pass.
- **Offload**: `enable_model_cpu_offload()` keeps steady state near 5.5GB so the
  step survives even if something else is holding VRAM.
- **Ken Burns**: `zoompan` samples the *source* pixel grid, so each still is
  pre-scaled 2× before zooming or the motion stair-steps. Segments alternate
  push-in and pull-out with a slight horizontal drift, then concat in a single
  `filter_complex` — no intermediate files.

**Measured on the 3060 Ti** (2026-07-21, 768×1344, DMD2 4-step):

| | |
|---|---|
| Cold model load | ~25s (once per backend run, or after another stage evicts it) |
| Per image | **6.4s** |
| Peak VRAM | **5.82GB allocated** — fits with room to spare |
| 15s video (3 images) | 51s end to end including load and encode |
| 60s video (12 images) | ~2 minutes projected |

Encode cost of the assembly step alone, 20s output, 5 stills (2026-07-21):
Ken Burns **4.1s** · static holds **3.0s** · split screen **15.8s**. Image
generation dominates total time; `zoompan` is nearly free, and the split layout's
cost is decoding and rescaling the gameplay footage, not the stills.

For comparison the Kling path budgets ~160s and costs credits.

**Prompts**: `groq_service.generate_scene_prompts(script, count)` walks the
script and returns exactly `count` still-image prompts (numbered lines, parsed
and padded by cycling if the model returns too few). Prompts describe stills,
never camera motion — the motion is the Ken Burns pass.

Setup: `backend/scripts/download_image_models.py` (~7.7GB into `.cache/`).

## Manim Explainers (`services/manim_service.py`, `services/beat_service.py`, `manim_scenes/`)

> **🗄️ Archived (2026-09-24).** Built, working, and still reachable from the UI,
> but no longer being developed — see [ROADMAP.md](ROADMAP.md) § Manim
> explainers. This section documents the code as it stands.

Animated maths/CS explainers as the background, in the 3Blue1Brown idiom. The
only background source **timed to the narration**: alignment runs before the
background step, so `timestamps.json` already exists and every animation can
land on the words describing it.

**No GPU.** Manim renders on the CPU (cairo), so this stage does *not* register
with `gpu_service` — it is the one stage that can overlap a GPU stage instead of
queueing behind it. **No fourth ffmpeg** either: manim 0.20 writes video through
PyAV in-process (it dropped the ffmpeg subprocess in 0.19). The conform/concat
pass afterwards uses `config.FFMPEG_EXE` like everything else.

### The beat model

1. `beat_service.split_sentences()` splits the script — **deterministically**.
2. `sentence_spans()` maps each sentence to a word span in `timestamps.json`
   positionally, resyncing on mismatch.
3. `build_beats()` groups sentences until each beat clears `MIN_BEAT_SECONDS`,
   then closes all gaps: beats are contiguous, the first starts at 0.0, the last
   ends at `duration + 1.5` (same tail every other background source uses).
4. `groq_service.generate_beat_specs()` asks the LLM to pick a template and fill
   its slots per beat.
5. `manim_service.build_background()` renders, conforms, concatenates, verifies.

**Why the split is deterministic and the model only fills slots.** The obvious
design — ask for beats *with* their narration text — requires matching that text
back to the script to find its timing, and a model that paraphrases by one word
desynchronises the video from the audio. Here the timing path never depends on
the model reproducing anything. The worst a bad reply can do is a plainer visual:
every failure (bad JSON, unknown template, missing key, render error) degrades to
`beat_service.fallback_spec()` — `AmbientBeat`, quiet abstract motion carrying no
text. Its `variant` comes from the beat index so consecutive fallbacks differ,
which also keeps `verify_segments()` honest: two identical ambient beats would
hash the same and read as a beat that never reached the screen.

### Templates

Eighteen offerable scenes in `manim_scenes/templates.py`, plus `AmbientBeat`
which is fallback-only. The LLM never writes Python. `PlotBeat` is the argument
for that: Manim does **not** clip a plot to its axes, so a generated `y_range`
guess lets the curve run off the frame while the render still exits 0 at the
right resolution and duration — `fit_y_range()` samples the function and fits the
window every time.

| Group | Templates |
|---|---|
| Structure | `DiagramBeat`, `TimelineBeat`, `ComparisonBeat`, `GraphBeat` |
| Symbolic | `FormulaBeat`, `FormulaTransformBeat`, `MatrixBeat` |
| Functions | `PlotBeat`, `AreaUnderCurveBeat` |
| Number | `NumberLineBeat`, `NumberGridBeat`, `ConvergenceBeat`, `BarChartBeat` |
| Geometry / algebra | `UnitCircleBeat`, `PolygonBeat`, `GridTransformBeat`, `VennBeat` |
| CS | `CodeBeat` |
| Fallback only | `AmbientBeat` — three text-free motifs, cycled by `variant` |

**THERE IS NO PROSE TEMPLATE, and this is load-bearing.** The compose step burns
word-by-word captions over this background, so a card of sentences puts two
blocks of text on screen saying the same thing — it was the worst-looking thing
in the first real render. `TitleBeat` and `StatementBeat` were **deleted**, not
discouraged in the prompt, because a template that exists eventually gets picked.
`manim_probe.py` asserts no text-only template has crept back in. Short `title`
labels on a drawn visual are fine: they name the object, they sit at the top away
from the caption band, and they are not what the narrator is saying.

**Why the library is this wide.** The first version had nine templates, only one
of which drew a mathematical object, and the model reached for `DiagramBeat` for
everything — a modular-arithmetic beat came out as a three-box flowchart. The
prompt now carries an explicit narration→template mapping and the maths templates
exist for it to reach for instead. Variety is a product requirement, not polish:
a creator making videos weekly notices repetition long before a viewer does.

`beat_service.TEMPLATE_CATALOG` duplicates the template list as plain data so the
router and LLM layer never import manim. `manim_probe.py` asserts the two agree.

### Spec validation (`beat_service.validate_spec`)

Specs are checked and repaired **before** anything renders, because a bad slot
discovered mid-render costs the whole beat:

- **Numeric slots are coerced or dropped.** Models put prose in them constantly —
  `"limit": "∞"`, `"count": "thirty"`, `"values": ["lots"]`. Dropping the slot
  lets the template's own default take over; if a *required* slot was the one
  that emptied, the beat degrades to `AmbientBeat`.
- **Function strings are compiled and sample-evaluated.** `"1/n"` and
  `"sum(1/k)"` look like maths but are not valid Python in `x`, and they raise
  `NameError` deep inside Manim's plotting. A rejected expression falls back
  rather than plotting something wrong — a misleading curve is worse than none.
- **Every LaTeX slot goes through `templates.math_or_text()`**, which falls back
  to plain text when LaTeX refuses the string. MathTex raises at *construction*,
  so an unescaped `%` or a unicode `θ` would otherwise take down the beat.

### Geometry (`manim_scenes/vertical.py`)

Manim's `frame_width`/`frame_height` are **independent of the pixel dimensions
and of each other** — setting 1080×1920 leaves world units at the 16:9 default
(14.222 × 8) and renders everything squashed. Both are set explicitly to
8.0 × 14.222 (ratio exactly 9:16). Because world units are fixed, a 270×480
preview uses identical coordinates to the final — verifying at preview size is
not an approximation. Content lays out inside `CONTENT_*`, which clears platform
chrome and the caption band at ~82% height.

### Duration conforming

A scene's length is decided by its animations and their clamped run_times; a
beat's length is decided by the narration. They never agree to the frame, so
`conform_segment()` settles it in ffmpeg — `tpad=stop_mode=clone` fills any
shortfall, `-t` cuts any overrun. Deterministic trimming beats trusting
arithmetic. Segments then concat with `-c copy` (uniform encoder config).

### Verification

`verify_segments()` samples one frame **75% through each beat** and compares
hashes. This exists because of the `zoompan` bug below: a background whose first
segment expanded over the whole video passed duration, resolution and
single-frame checks cleanly. Identical adjacent hashes mean a beat never reached
the screen. 75% rather than the midpoint because a titled diagram on a 9s beat is
legitimately still building at half way.

### Measured on the 3060 Ti (2026-08-01, CPU-bound)

| | |
|---|---|
| Text scene, 1080×1920 | **0.89× realtime** |
| MathTex scene | **0.38× realtime** — every expression is a latex + dvisvgm round trip |
| Preview (270×480) | 1.6× realtime |
| 36s explainer, 4 beats, full res, end to end | **~40s** |
| Whole 9-template gallery, preview size | 23s |

### Traps

- **dvisvgm dies across drives.** MiKTeX's dvisvgm exits −4 with
  "Windows API error 87: The parameter is incorrect" — no stdout, no stderr —
  whenever the `.dvi` it converts is on a *different drive* from the process
  cwd. Manim builds those paths itself and always passes them absolute, so the
  only lever is the working directory: `render_file()` anchors cwd to the media
  dir, putting them on the same drive by construction.
- **`Scene.duration` is manim's own attribute**, overwritten on every
  `play()`/`wait()` with that animation's run time. Storing a beat length there
  makes the budget silently become "however long the last animation was" — the
  render succeeds, just at the wrong length. `BeatScene` uses `beat_duration`.
  Note `hasattr(Scene, "duration")` returns **False**: it is set in `__init__`,
  so the collision is only visible on an instance.
- **MiKTeX may not be on PATH.** Its user-scope installer often skips
  registration, so `config._resolve_latex_dir()` finds it and prepends it —
  the same treatment `_resolve_ffmpeg()` gets, for the same reason.

### Harness

| Script | What it checks |
|---|---|
| `scripts/manim_probe.py` | Install, fonts, LaTeX, 9:16 geometry, catalog sync, real smoke renders |
| `scripts/manim_preview.py <file> <Scene>` | One scene → contact sheet with safe-area guides |
| `scripts/manim_gallery.py` | Every template with a sample spec → one sheet; a broken template becomes a red cell, never aborts the run |
| `scripts/manim_beats_check.py` | Script → beats → render → background.mp4, with synthesised word timings so no TTS/WhisperX run is needed. `--llm` uses real Groq specs |

## Progress Reporting (`services/progress_service.py`)

Steps report `(job_id, stage, pct, message)` into an in-process registry; `GET /api/progress/{job_id}` serves it and the frontend `ProgressBar` polls once a second while a request is in flight. Real percent sources: ffmpeg `-progress pipe:1` (background stitch + final render, via `ffmpeg_service.run_ffmpeg_with_progress` — stderr goes to a temp file because a stderr *pipe* deadlocks ffmpeg once the buffer fills), Orpheus chunk counts, coarse WhisperX stage percentages. Endpoints stay synchronous; polling works because FastAPI runs sync handlers in a threadpool.

## Quick Generate

Frontend-only orchestration (`QuickGenerate.jsx`): chains the same six API calls with defaults — first Orpheus voice (fallback: first clone), random available preset category, hormozi captions — with a five-stage checklist and live progress. The result is a normal job: every artifact is on disk and Studio navigation works on it afterwards.

---

## Caption System (`services/caption_service.py`)

Captions are rendered as **ASS subtitles via libass**, not drawtext. Why:

- Per-word karaoke fills, inline color/scale overrides, fades — impossible with drawtext.
- One `subtitles=` filter regardless of script length. The old approach chained one drawtext per word (200+ filters for a 90 s script) and hit command-length/escaping limits.
- The generated `captions.ass` is a plain-text artifact you can open and debug.

### Two FFmpeg binaries (important)

| Binary | Source | Used for |
|---|---|---|
| `.venv\Library\bin\ffmpeg.exe` | conda-forge | PATH / pydub / WhisperX audio loading. **Has no libass.** |
| `imageio-ffmpeg` bundled build | pip package | Final composition (`FFMPEG_EXE` in config). Full gyan.dev build **with libass**. |

`config._resolve_ffmpeg()` picks: `FFMPEG_EXE` env var → imageio-ffmpeg → bare `ffmpeg`. If final renders ever fail with `No such filter: 'subtitles'`, the wrong binary is being used.

### Styles

| Style | Look |
|---|---|
| `hormozi` | 3-word groups; the spoken word is green (`#39FF14`) and 12% larger |
| `karaoke` | 4-word groups; words fill white → yellow as spoken (`\k` timing) |
| `pop` | One word at a time with a scale-up bounce (`\t` transforms) |
| `two_word` | 2-word groups on a ~45% black box — the clean/readable option |

Shared behavior: groups break on word count, line width, or a pause > 0.6 s (`MAX_CHUNK_GAP`); each caption stays on screen until the next appears unless there's a long pause.

### Caption options (`build_ass(..., options=)` / `caption_options` in the render request)

| Option | Values | Effect |
|---|---|---|
| `position` | `bottom` (default) / `middle` / `top` | ASS Alignment + MarginV (bottom = ~82% height as before; middle avoids platform UI collisions) |
| `size` | `small` / `normal` / `large` | Fontsize ×0.85 / ×1 / ×1.15 |
| `highlight` | `#RRGGBB` or null | Hormozi's inline spoken-word color; karaoke's fill target (PrimaryColour). Ignored by pop/two_word. |

### Style previews

`backend/scripts/generate_caption_previews.py` renders a short phrase with fake timings per style **through the real libass pipeline** into `assets/caption_previews/<style>.mp4` (gitignored; regenerate with the script, `--force` to redo). The frontend's CaptionPicker plays these loops, so preview = actual render output. Rerun after adding a style.

### Fonts

- Fonts live in `backend/assets/fonts/` and are passed to libass via `fontsdir`.
- If the folder has no `.ttf`/`.otf`, `ensure_fonts()` copies **Arial Black** + Arial Bold from `C:\Windows\Fonts` automatically.
- To use a custom font (e.g. Montserrat ExtraBold): drop the `.ttf` into `assets/fonts/` and set `CAPTION_FONT` in `.env`/environment to the font's **family name** (e.g. `Montserrat ExtraBold`).

### Adding a new style

1. Add a `Style:` line to `_STYLES` and a builder to `_BUILDERS` in `caption_service.py`.
2. Add the id to `CAPTION_STYLES` in `config.py`.
3. Add a preview card in `frontend/src/components/CaptionPicker.jsx`.

---

## Config Reference (`backend/config.py`)

| Setting | Default | Notes |
|---|---|---|
| `GROQ_MODEL` | `openai/gpt-oss-120b` | env-overridable |
| `GROQ_FALLBACK_MODEL` | `llama-3.3-70b-versatile` | used when primary errors |
| `GROQ_TEMP_SCRIPT` / `GROQ_TEMP_PROMPT` | 0.9 / 0.7 | |
| `SCRIPT_MAX_RETRIES` | 2 | extra attempts on word-count miss |
| `TTS_DEFAULT_SPEED` | 0.85 | slower = clearer; drives word targets (F5 only) |
| `GROQ_API_KEY_2` | falls back to `GROQ_API_KEY` | dedicated key for Orpheus TTS calls |
| `ORPHEUS_MODEL` / `ORPHEUS_VOICES` | orpheus-v1-english / 6 presets | `ORPHEUS_MAX_CHARS` 190 controls chunking |
| `TTS_SEED` | 42 | reproducible narration |
| `FFMPEG_EXE` | auto-resolved | env-overridable; must have libass |
| `CAPTION_STYLES` | hormozi, karaoke, pop, two_word | |
| `CAPTION_FONT` | `Arial Black` | family name of a font in `assets/fonts` |
| `VIDEO_WIDTH` × `VIDEO_HEIGHT` | 1080 × 1920 | 9:16 |
| `IMAGE_WIDTH` × `IMAGE_HEIGHT` | 768 × 1344 | env-overridable; SDXL bucket nearest 9:16 — see AI Backgrounds |
| `IMAGE_STEPS` | 4 | matches the 4-step distillation LoRA |
| `IMAGE_SECONDS_EACH` / `IMAGE_MAX_COUNT` | 5.0 / 20 | one still per 5s of narration, capped for a 90s script |
| `SPLIT_TOP_FRACTION` | 0.5 | env-overridable; share of the frame the stills get in the split layout |
| `SPLIT_IMAGE_SIZE` | 1024 | square generation size for split stills |
| `LATEX_DIR` | auto-resolved | env-overridable; dir holding `latex.exe` + `dvisvgm.exe`. Prepended to PATH at import — MiKTeX's user-scope installer often does not register itself |
| `CACHE_DIR` | `<project>/.cache` | `config.py` pins `HF_HOME` + `TORCH_HOME` here (the `.bat` launchers set them too) so all model downloads stay inside the project — nothing on C:. Env vars set before launch win over the defaults. |

## Project Structure

- `/backend/routers` — FastAPI endpoints (one file per pipeline step)
- `/backend/services` — AI and media logic (`groq`, `tts`, `whisperx`, `caption`, `ffmpeg`, `preset`, `kling`, `image`, `gpu`, `manim`, `beat`)
- `/backend/manim_scenes` — Manim scene code: `vertical.py` (9:16 geometry, imported first by every scene), `theme.py`, `beat.py` (BeatScene base), `templates.py` (the beat template library), `smoke.py` (harness scenes)
- `/backend/scripts` — maintenance scripts (`generate_voice_samples.py` — Orpheus voice previews; `generate_caption_previews.py` — caption style preview loops; `download_image_models.py` — SDXL + LoRA for AI backgrounds) and the Manim harness (`manim_probe.py`, `manim_preview.py`, `manim_gallery.py`, `manim_beats_check.py`)
- `/backend/assets` — `voices/` (refs + sidecar transcripts), `voice_samples/` (cached voice previews), `caption_previews/` (style preview loops), `presets/` (background clips — every subfolder is auto-discovered as a category; `.mp4`/`.mov`/`.mkv`/`.webm`; `.thumbs/` inside each holds cached poster frames), `fonts/` (caption fonts)
- `/backend/outputs` — per-job working files
- `/backend/check_setup.py` — environment + pipeline verification
- `/frontend/src` — React interface (one component per step)

## Frontend Session Behavior

- Long operations show an **estimate-based progress bar** (`ProgressBar.jsx`): fills to 85% over the expected duration (heuristics from script length / audio duration), crawls to 95% and holds if exceeded, completes when the response lands. Real backend-reported percent is planned with the Phase 3 async rework.

- App state (job id, script, chosen voice/style, render result) mirrors to **`sessionStorage`** — a refresh or back-navigation resumes the in-progress job, but closing the tab ends the session. It was `localStorage` originally, which meant every new visit reopened a stale half-finished job. The **theme** stays in `localStorage`, because that is a lasting preference rather than session state. "Start Over" clears it.
- The **tone chosen at step 1 drives more than the narrator voice**: `explainer` writes a self-contained maths/CS script *and* preselects the Manim background tab, since that script style exists to be animated. Still switchable — a default, not a lock.
- Completed steps in the step indicator are clickable. Invalidation chain: script change/regenerate → audio + alignment stale (cleared); new audio/background/caption style → finished render stale (cleared). Just looking back invalidates nothing.
- Generated media URLs (`audio.wav`, `final.mp4`) are cache-busted with `?t=<timestamp>` — the file path is identical across regenerations within a job, and without the buster the browser replays a stale cached take (symptom: player timeline length disagrees with reported duration).

## Deep Troubleshooting

| Symptom | Cause / Fix |
|---|---|
| `No such filter: 'subtitles'` during render | Compose is using the conda FFmpeg (no libass). Check `imageio-ffmpeg` is installed; check `FFMPEG_EXE`. |
| Captions in wrong font | libass couldn't match `CAPTION_FONT` against `assets/fonts` — the family name must match the font's internal name, not the filename. |
| Captions out of sync | Run `check_setup.bat --full`; confirm word timestamps stay within audio duration; check `captions.ass` in the job dir. |
| Cloned voice sounds flat/robotic | Reference clip has flat prosody or noise — see reference guidelines above. Also try correcting the sidecar `.txt`. |
| Script too long/short despite retries | Check `LENGTH_TARGETS` vs your actual TTS speed; at speed 1.0 raise targets ~15%. |
| `torch.cuda.is_available()` is `False` | Something reinstalled CPU torch from PyPI. Re-run the README Step 3 CUDA command. |
| Manim: "installation does not support converting .dvi to SVG" | Usually not dvisvgm at all — check the media dir is on the same drive as the process cwd (see Manim § Traps). Run `manim_probe.py`. |
| Manim beats come out the wrong length | Something stored a value on `self.duration` inside a Scene. Use `beat_duration`. |
| Manim tab missing in the UI | `GET /api/video/manim/availability` returned `available: false` — manim is not installed in `.venv`. |
| pip numpy conflicts | Python 3.10 env — delete `.venv`, redo setup with 3.11. |
