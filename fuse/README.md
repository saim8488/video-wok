# ⚡ Fuse — AI Short-Form Video Generator

> **In video-wok:** this folder is vendored from the standalone Fuse repo and shares video-wok's venv.
> Install it with the commands in the [top-level README](../README.md#setup), not with the conda steps below:
> the Setup Guide here is kept as the record of the original environment. Wherever it says
> `.venv\python.exe`, use `..\.venv\Scripts\python.exe`. The agent calls this pipeline through
> [`agent_tools/fuse.py`](../agent_tools/fuse.py).

Fuse is a complete pipeline for generating ready-to-post vertical videos (Instagram Reels, YouTube Shorts, TikToks) using AI: script generation with tone presets, voice cloning, word-synced animated captions (Hormozi / karaoke / pop styles), and background video.

**Stack:** FastAPI + React, Groq (GPT-OSS 120B) for scripts, F5-TTS for voice cloning + Orpheus (Groq API) preset voices, WhisperX for caption timing, FFmpeg + libass for rendering, SDXL (local, optional) or Kling AI (paid, optional) for AI backgrounds.

There are **two pipelines**, deliberately kept separate:

| Lane | What it does | State | Docs |
|---|---|---|---|
| **Studio** | Topic in, 9:16 brainrot/explainer out. The six-step flow this setup guide covers. | Finished | [SYSTEM.md](SYSTEM.md), [ROADMAP.md](ROADMAP.md) |
| **Brand** | Branded short-form built from a client's own assets, at any of four aspect ratios. | Phases 0–13 built, usable from the app | [BRANDS.md](BRANDS.md) |

📘 **How Studio works internally → [SYSTEM.md](SYSTEM.md)** (pipeline, caption engine, prompt system, voice reference guide, config reference).
🗺️ **UX overhaul plan and status → [ROADMAP.md](ROADMAP.md)** (observations, decisions, phase checklist).
🎨 **The brand pipeline → [BRANDS.md](BRANDS.md)** (phase plan, schema, the model-facing contract).

Everything below is Studio setup. In video-wok the brand pipeline has no UI: it is reachable only through the `fuse_brand_*` agent tools (see [its section](#-the-brand-pipeline) at the end).

---

## 🚀 Setup Guide

### Prerequisites
1. **Miniconda / Anaconda** — only used to create the project-local environment
2. **Node.js** — for the frontend

That's it. FFmpeg and everything else lives inside the project env.

### Step 1: Create the Project-Local Environment
The env lives **inside the project folder** at `.venv` — it is *not* a global named conda env.
Python **3.11 is required**: on Python ≤ 3.10, `f5-tts` pins `numpy<=1.26.4` while `whisperx` needs `numpy>=2.1` — an unresolvable conflict. On 3.11+ it resolves cleanly.

All commands below are run **from the project root folder**.

```cmd
conda create -p .venv python=3.11 -y -c conda-forge --override-channels
conda install -p .venv -y -c conda-forge --override-channels ffmpeg
```

Notes:
- `-c conda-forge --override-channels` avoids Anaconda's ToS-gated default channels.
- FFmpeg is installed *inside* the env (`.venv\Library\bin\ffmpeg.exe`) for audio processing — no system-wide FFmpeg or PATH edits needed. (Caption rendering uses a second, libass-enabled FFmpeg that arrives automatically with `pip install -r backend\requirements.txt` in Step 4 — details in [SYSTEM.md](SYSTEM.md#two-ffmpeg-binaries-important).)

Then activate the env (all commands in the following steps assume it's active):
```cmd
conda activate .\.venv
```
*(If you get "Run 'conda init' before 'conda activate'": run `conda init`, close the terminal, open a new one, and activate again. Your prompt should show the env path in parentheses.)*

### Step 2: Set Up Environment Variables
```cmd
copy .env.example .env
```
Open `.env` in a text editor and paste your Groq (required for script generation), Kling, and SiliconFlow keys. The TTS → alignment → render pipeline works without any keys.

### Step 3: Install PyTorch

Make sure the env is active (`conda activate .\.venv` from the project root) before running any `pip` command.

⚠️ **Version pins and `torchvision` are not optional.** WhisperX hard-requires `torch~=2.8.0`, and if `torchvision` isn't installed from the same index now, a later install will pull it from PyPI and silently replace your CUDA torch with a CPU-only build.

#### Option A: NVIDIA GPU (RTX 3060 Ti / any GTX 16xx or newer) — recommended
```cmd
pip install torch==2.8.0 torchaudio==2.8.0 torchvision==0.23.0 --index-url https://download.pytorch.org/whl/cu126
```
*(~2.7 GB download. The cu126 build bundles CUDA 12.6 + cuDNN 9 — no separate CUDA Toolkit install needed; any reasonably recent NVIDIA driver works.)*

#### Option B: CPU only (laptop / no NVIDIA GPU — slow inference, fine for testing)
```cmd
pip install torch==2.8.0 torchaudio==2.8.0 torchvision==0.23.0 --index-url https://download.pytorch.org/whl/cpu
```

### Step 4: Install Backend + ML Dependencies
```cmd
pip install -r backend\requirements.txt
pip install f5-tts git+https://github.com/m-bain/whisperX.git
```

*(Optional — local AI backgrounds)* adds SDXL image generation as a free
alternative to the Kling API:
```cmd
pip install diffusers accelerate peft
```

Rules that keep this working:
- Install `f5-tts` and `whisperX` **together in one command** so pip resolves one compatible set.
- Do **not** install `faster-whisper` separately — whisperX brings its own compatible version.
- The full verified version list is in [`backend/requirements-ml.txt`](backend/requirements-ml.txt).

### Step 5: Verify the Setup
```cmd
check_setup.bat          :: fast checks — imports, versions, CUDA, ffmpeg, assets
check_setup.bat --full   :: + real TTS inference, WhisperX alignment, video render
```
`--full` produces a watchable test video at `backend\outputs\check_setup_test\final.mp4`.

### Step 6: Add Reference Files
1. Place short `.wav` files (8–15 s of clean, natural speech) into `backend/assets/voices/` — F5-TTS clones these. See [SYSTEM.md](SYSTEM.md#voice-cloning-servicestts_servicepy) for what makes a good reference clip.
2. Place background clips (`.mp4`/`.mov`/`.mkv`/`.webm`) into folders inside `backend/assets/presets/` — **every folder automatically becomes a selectable category** (e.g., `presets/minecraft/clip1.mp4`).
3. *(Optional)* Drop a caption font (e.g. Montserrat ExtraBold `.ttf`) into `backend/assets/fonts/` — otherwise Arial Black is used automatically.
4. *(Optional, needs a Groq key)* Generate preview clips for the Orpheus preset voices so they're playable in the voice picker:
```cmd
.venv\python.exe backend\scripts\generate_voice_samples.py
```
One-time — samples are cached in `backend/assets/voice_samples/` and skipped on rerun (`--force` to regenerate). Rerun after adding voices to `ORPHEUS_VOICES`.

5. *(Optional, needs an NVIDIA GPU)* Download the image models for local AI backgrounds — **~7.7GB**, cached in `.cache/` inside the project:
```cmd
.venv\python.exe backend\scripts\download_image_models.py
```
Rerunnable; anything already cached is skipped. This enables the **"Free — AI Images (local)"** tab on the background step, which renders one still per ~5s of narration on your own card — no API credits. Two layouts (**images only**, or **split screen** with gameplay underneath) and a **Ken Burns motion** toggle; gameplay-only backgrounds remain on the preset tab. Without the models that tab returns an actionable error and the preset/Kling paths are unaffected.
5. Generate the caption style preview loops shown in the caption picker (no API key needed — pure ffmpeg):
```cmd
.venv\python.exe backend\scripts\generate_caption_previews.py
```

*(First generation downloads ~1.9 GB of models — F5-TTS ~1.4 GB, WhisperX ~500 MB — into the project-local `.cache/` folder. One-time only. Nothing is stored outside the project folder.)*

---

## 🏃‍♂️ Running the Application

You will need two terminal windows.

### 1. Start the Backend
Double-click **`start_backend.bat`** (wires up the env + FFmpeg automatically), or manually from the project root:
```cmd
conda activate .\.venv
cd backend
python -m uvicorn main:app --reload --port 8000
```
*(Use `python -m uvicorn`, not bare `uvicorn` — the `uvicorn.exe` launcher hard-codes the absolute env path from install time and breaks if the project folder ever moves.)*
*(`conda activate` requires `conda init` to have been run once, followed by a **fresh** terminal window. The `.bat` file needs neither.)*

### 2. Start the Frontend
Open a **new** terminal (no conda needed):
```cmd
cd frontend
npm install
npm run dev
```

### 3. Open the App
Go to **http://localhost:5173** in your browser.

---

## 🎨 The Brand Pipeline

A second lane at `backend/brand/`, for producing branded short-form from a
client's own assets at 9:16, 4:5, 1:1 or 16:9. It shares only `config` with
Studio — its own package, its own router, its own job state, none of Studio's
services — which is why Studio stays 9:16 forever and this one is ratio-native.

**No extra setup.** No GPU, no model downloads, no API keys, no Node toolchain.
It draws with Pillow, decodes client footage with PyAV (`av`, in
`requirements.txt`, already pulled in by Manim) and encodes with the FFmpeg that
Step 4 already installed, so if `check_setup.bat` passes, this runs.

### Setting up a client

A BrandKit is a folder. Role comes from the folder, id from the filename, so
adding an asset is a file copy:

```
backend/assets/brands/<slug>/
    logo/      logo_primary.png
    product/   tin_hero.png
    broll/     kitchen.png, shelf.png, pour.mp4
    brand.json (optional)
```

**b-roll can be footage.** An `.mp4`, `.mov`, `.webm` or `.mkv` under `broll/`
sits behind a beat as moving video: it is measured when the kit loads, the caster
prefers a clip long enough to cover the beat it lands on, and if none is, the
last frame holds for the rest of the beat and the report says by how many
seconds. A clip brings its own motion, so the backdrop-move control is derived
rather than offered for one. Footage is a *backdrop* only — a product shot or a
logo composites as a still, and a clip in one of those slots is refused with the
reason.

**A region of footage can be tagged and tracked**, so a brand's mark rides
something moving in the client's own shot — a passing van, a phone screen, a box
someone is holding. Tagging is one call per region and it either passes the
trackability gate or comes back with a reason and a suggestion; after that a beat
names the target and the renderer does the rest. The box is drawn through the API
today (`POST /api/brand/kits/<slug>/clips/<asset>/targets` with the rectangle in
fractions of the frame), and the loupe offers whatever a clip has been tagged
with. The tag lands in a sidecar beside the clip and the track in a `.tracks/`
cache next to it — both regenerable, both travelling with the footage.

`brand.json` holds only what a folder cannot express — and **`rights_confirmed`
must be set before anything ships**, mirroring the voice-clone consent checkbox
on the Studio side:

```json
{
  "name": "Northbound Coffee",
  "tone": ["warm", "plain-spoken", "no hype"],
  "do_not": ["never say 'game changer'"],
  "accent": "#C43E2A",
  "rights_confirmed": true
}
```

A timeline then refers to `brand:tin_hero` and it resolves out of that folder.

### Authoring a format

A **format** is the structure a brief gets cast into — how many beats, in what
order, which templates may draw each, how the runtime is shared out. It holds no
assets and no copy, so it is one file rather than a folder:

```
backend/assets/formats/<slug>.json
```

Drop a file in and it appears; there is no registry to edit and no restart.
Eleven ship with the repo: the workhorse `problem-proof-offer`, the listicle
`three-reasons`, plus `before-after`, `testimonial-wall`, `founder-note`,
`objection-handler`, `spec-sheet`, `offer-first`, `how-its-made`, `countdown`
and `quick-tip`. A role declares candidate templates, how many times it may
repeat, and a *weight* rather than a duration (abbreviated here; the real file
has five roles):

```json
{
  "id": "problem-proof-offer",
  "label": "Problem, proof, offer",
  "roles": [
    { "id": "hook",  "templates": ["hook_slam", "quote_card"],
      "bg": "broll", "weight": 1.0, "transition_out": "whip_left" },
    { "id": "proof", "templates": ["stat_card", "bullet_build", "quote_card"],
      "bg": "broll", "weight": 1.2, "min": 1, "max": 3 },
    { "id": "offer", "templates": ["product_callout", "price_slash"],
      "bg": "broll", "fg": "product", "weight": 1.3 }
  ]
}
```

Weights rather than seconds is the whole trick: the same format carries a
twelve-second cutdown and a thirty-second spot, shedding beats from the back
when the target is shorter than its beats can hold. `min: 0` marks a role that
drops out when the brief has nothing for it.

You do not have to start from a blank file. **Save as format**, in the light
table's header, turns the video on screen into one of these: the roles, their
templates, their repeats and their share of the runtime are derived from the
document, and the copy, the assets, the ratio, the accent and any marks stay
behind. The panel previews what it will write and lists what did not travel
before anything lands on disk. What comes out is rigid by design — it records
one video, so nothing is optional and no repeat is wider than what it saw — and
the two edits that turn it into a real format are setting `min: 0` on the roles a
cutdown may lose and raising `max` on the ones that should stretch. It says so in
the notes.

### Using it from the app

> **Not in video-wok:** the Brand UI and its HTTP routes were not ported. This
> section describes the original Fuse app.

Start the backend and frontend as normal and switch the sidebar from **Studio**
to **Brand**. Three steps, the middle one with two faces:

1. **Brief** — pick a kit, a format and a ratio, set a target length, and write
   the copy. The fields come from the format's roles, so authoring a format
   authors a form. **Draft it with AI** (needs a Groq key) turns one sentence
   into a full draft that fills the fields — which you then edit, because it
   proposes rather than casts. Leave the format on **— let the copy suggest
   one —** and the same call picks the structure too, filling the picker in with
   its reason underneath; it is a suggestion, and changing it costs a click.
   **Example copy** fills them from the template library's own samples, no key
   needed.
2. **Options** — the workspace. The client's kit is a rail down the left, always
   visible; the middle is four castings of the same brief, each a strip of beat
   frames with a line saying how it differs from the one you have. **Play** any
   of them (rendered on the first ask, about four seconds, then kept). **Use
   this** takes one and drops into the light table below. Drag an asset from the
   rail onto a beat: a b-roll plate becomes the backdrop anywhere, a product or a
   logo lands where the template draws one, and anywhere else the tile says which
   template would take it and the drop does nothing. Locked beats are identical
   in every option, so "lock the hook, show me four endings" works by itself.
   **Light table** — every beat as a frame, with the linter's report under it.
   Click a beat to open the **loupe**: scrub it, edit its copy, swap its
   template, change its backdrop — a still or one of the client's clips — change
   its transition, nudge its length, or drop it. On a beat sitting on footage the
   loupe also offers **a mark**: a tagged target to stick it to, one of three
   placements, and a drift correction for when the track is right and the badge
   is sitting slightly off the thing it is on. The frame beside it redraws as you
   nudge and nothing is written until Apply.
   **Lock** a beat and **Reroll unlocked** re-derives everything else from the
   same copy — different templates where the copy allows, different plates,
   different moves — while the locked beats come back untouched. **AI review**
   shows the model the document and the linter's findings and comes back with
   proposed edits as a before/after checklist: tick the ones you want, and they
   go through the same path as a hand edit. The ratio, accent and caption band
   can be changed here too, after casting. **Options** in the header goes back to
   the candidates — same job, nothing lost either way. **Save as format**, also
   in the header, turns whatever you have built into a new structure in the
   library: the roles, templates, repeats and pacing travel, the copy and the
   client's assets do not, and the panel shows both lists before it writes
   anything.
3. **Render** — one frame stream and one encode, with a real per-frame
   percentage rather than an estimate.

Everything lands in `backend/outputs/<job_id>/` — `sheet.json` (what was asked
for), `timeline.json` (what will render), `video.mp4`/`final.mp4` — so a job is
hand-editable and independently re-renderable, the same as every Studio job. The
library calls behind it are `brand.cast.build()` and `brand.job`.

### Harness scripts

Each renders into `backend/outputs/` (gitignored) and writes a `review.html`
next to its output. They are the regression suite, not scaffolding — run them
after touching anything under `backend/brand/`:

```cmd
.venv\python.exe backend\scripts\brand_gallery.py --ratio all --motion
.venv\python.exe backend\scripts\brand_timeline_demo.py --ratio all
.venv\python.exe backend\scripts\brand_ingest_demo.py
.venv\python.exe backend\scripts\brand_track_spike.py
.venv\python.exe backend\scripts\brand_cast_demo.py --ratio all
.venv\python.exe backend\scripts\brand_ui_demo.py
.venv\python.exe backend\scripts\brand_preview_demo.py
.venv\python.exe backend\scripts\brand_clip_demo.py
.venv\python.exe backend\scripts\brand_workspace_demo.py
.venv\python.exe backend\scripts\brand_mark_demo.py
.venv\python.exe backend\scripts\brand_format_demo.py
```

- **`brand_gallery.py`** — every beat template at every ratio, as contact sheets
  plus motion clips. This is the aesthetics gate.
- **`brand_timeline_demo.py`** — a hand-written JSON timeline through the schema,
  the composer and the linter. It renders two documents: a clean one that must
  report **nothing**, and a deliberately broken one that must report a long list.
  An empty report on the second means a check stopped firing.
- **`brand_ingest_demo.py`** — builds two throwaway `_demo_` kits in
  `assets/brands/`, ingests and lints them, and probes targets in synthetic
  footage so the trackability gate is shown both accepting and rejecting. The
  kits are removed afterwards (`--keep-kits` to inspect them).
- **`brand_cast_demo.py`** — a brief cast into videos at five target lengths
  from one format, plus the critique pass. One of the six that **exit non-zero**:
  it asserts that a cast document loads with zero repairs, that a short target
  sheds beats instead of pinning them at the pacing floor, and that a revision
  making the video measurably worse is discarded with the original kept. Renders
  MP4s by default (`--no-video` for contact sheets only) and builds two
  throwaway `_demo_cast` kits it removes afterwards (`--keep-kit` to inspect).
- **`brand_ui_demo.py`** — the job layer the Brand lane is built on, and the
  second one that **exits non-zero**: a locked beat survives a reroll byte for
  byte and keeps a hand-set length while the total still lands on target, every
  beat with a backdrop comes back on a different plate, an edit against a locked
  beat is refused without touching the document, the job round-trips through
  disk with no repairs, one edit costs one thumbnail, and a lock naming a beat
  the new cast does not produce reports rather than evaporating.
- **`brand_preview_demo.py`** — the preview system, and the third that **exits
  non-zero**. Its central claim is that a preview is the same video smaller: the
  full canvas and the preview canvas render the same moments and are compared,
  and every declared element's box is compared as a fraction of its frame. It
  also checks that a preview cannot write to the final render's files, that a
  beat clip is that beat alone at its own length, that the transition and move
  grids render every candidate, that they differ, and that generating them
  changes nothing in the document. `--quick` skips the full render (and with it
  the clobber check); `--keep-kit` leaves the throwaway kits behind.
- **`brand_clip_demo.py`** — video backdrops, and the fourth that **exits
  non-zero**. It is the only gate that decodes anything: reading a clip forward
  and seeking straight to the same second must give the same frame, a beat's
  backdrop at *t* must be nearest the source frame at *t*, the tail must freeze
  rather than loop with the linter naming the hold first, a clip's move must be
  derived in the loader, the caster, an edit and the option grid alike, a clip
  must be refused as a foreground asset, and the file handle must be released —
  which the other three depend on when they delete their kits. `--keep-kit`
  leaves a kit of stills and clips behind to click around with.
- **`brand_workspace_demo.py`** — the generation workspace, and the fifth that
  **exits non-zero**. Half of it checks the gallery: candidates are complete
  documents with the incumbent among them byte for byte, generating applies
  nothing, locks hold across the set, each option says how it differs, and a clip
  is one click rather than four renders. The other half checks that the editor
  *underneath* still refuses everything it refused — because the way a
  prompt-first layer goes wrong is not a crash, it is the layer becoming the only
  tool. It also covers the drop rule in both directions.
- **`brand_mark_demo.py`** — match-move in production, and the sixth that
  **exits non-zero**. The only gate that measures against **ground truth**
  instead of against the pipeline's own answer: its fixtures are the tracking
  spike's synthetic plates, so a tracked quad can be compared with the quad the
  plate was built from. It checks the track through the tag and the cache, then
  the two things nothing else could see — where the rendered mark sits relative
  to the track, measured by differencing the backdrop against the same backdrop
  with no mark on it, and which source *frame* that position names, which is what
  separates indexing off the decoder from indexing off the clock. Then a mark on
  a turning surface turning with it, a nudge meaning what it says, a preview
  matching the render as a fraction of the frame, an untrackable box refused
  while somebody is still drawing it, every impossible mark refused by name, and
  the file handle released. `--keep-kit` leaves a tagged kit behind.
- **`brand_track_spike.py`** — match-move against ground truth, at the level of
  the tracker alone. Still worth running on its own after touching `tracking.py`:
  it covers five camera motions and real footage, where `brand_mark_demo` covers
  two motions and everything downstream of them.
- **`brand_format_demo.py`** — the format library, and a video saved back into
  it. The seventh that **exits non-zero**, and the only one that looks at the
  library as a *library*: every file in `assets/formats/` has to load with no
  repairs, cast against a real kit with none either, shed at its own floor with a
  note, declare no foreground its templates cannot draw, and not duplicate
  another format's shape. Then the other half — a document derived back into a
  format, written, re-read and re-cast to the same templates, with the weights
  reproducing the durations they came from and nothing of the client's reaching
  the file. Contact sheets in about ten seconds; `--video` renders all eleven and
  takes minutes.

Open the generated `review.html` in a real browser rather than an embedded
preview pane — the pages reference their clips and contact sheets by relative
path, and a viewer that inlines the HTML has no base directory to resolve them
against.

---

## 🛠️ Setup Troubleshooting
| Symptom | Cause / Fix |
|---|---|
| `conda activate` says *"Run 'conda init' before 'conda activate'"* | Run `conda init`, then **open a new terminal**. Or skip activation and use `.venv\python.exe` / the `.bat` files. |
| `torch.cuda.is_available()` is `False` after installs | Something reinstalled CPU torch from PyPI. Re-run the Step 3 CUDA command — it restores the cu126 build. |
| pip prints numpy version conflicts | You're on a Python 3.10 env — delete `.venv` and redo Step 1 with Python 3.11. |
| `Fatal error in launcher: Unable to create process using '"<old path>\python.exe"'` | The project folder was moved/renamed — pip's `.exe` launchers (`uvicorn.exe`, `pip.exe`, …) hard-code the old absolute path. Run tools as modules instead (`python -m uvicorn`, `python -m pip`), or regenerate a launcher with `python -m pip install --force-reinstall --no-deps <package>`. |

Runtime issues (captions, voices, rendering) → see the [deep troubleshooting table in SYSTEM.md](SYSTEM.md#deep-troubleshooting).
