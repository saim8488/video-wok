# CLAUDE.md — working notes for Fuse

Fuse generates ready-to-post 9:16 videos: script → narration → forced alignment
→ background → burned-in animated captions.

There are now **two pipelines**, deliberately separate:

| | Lane | Docs |
|---|---|---|
| **Studio** | The original six-step flow. Topic in, 9:16 brainrot/explainer out. Finished and working. | [SYSTEM.md](SYSTEM.md), [ROADMAP.md](ROADMAP.md) |
| **Brand** | `backend/brand/` — branded short-form from a client's own assets, any of four aspect ratios. Phases 0-16 built: kit, cast, lint, critique, render, the Brand lane in the UI, previews plus the option grids, video backdrops, the generation workspace, match-move, an eleven-format library a finished video can be saved back into, a reference reel measured and labelled into a new format, match-move targets tagged by drawing a box in the browser, trend packs (a skin of cuts, moves, band, bed and cadence), a spoken line per beat voiced through Orpheus, and (Phase 13) a Brand Studio shell: Home composer, Brands page with uploads, Videos list, a painted sample brand, (Phase 14) Directions that differ on axes a person switches on, (Phase 15) a storyboard editor, and (Phase 16) a Formats and Trends library you can watch, Copy a style as a page, and export at every ratio. The Brand Studio plan in BRANDS.md is complete. | [BRANDS.md](BRANDS.md) |

**Read [SYSTEM.md](SYSTEM.md) before touching Studio internals** — it documents
why each piece works the way it does. [ROADMAP.md](ROADMAP.md) holds the UX plan
and records decisions that were considered and rejected, with reasons.
**Read [BRANDS.md](BRANDS.md) before touching `backend/brand/`** — it holds the
phase plan, what is built, and the model-facing contract. The lane now opens on a
**generation workspace** (Phase 10): an asset rail, one brief cast into four
candidates, and a pick that falls through into the Phase 5 editor with every
per-beat control intact. That last clause is the constraint the whole phase was
built under, and half its gate exists to check it — a prompt-first layer that
quietly becomes the only tool is the failure, not a crash.
[README.md](README.md) is setup only.

## Running things

- Backend: `start_backend.bat` (sets `PYTHONUTF8=1` — without it the emoji
  `print()`s crash TTS requests under a cp1252 console).
- Environment checks: `check_setup.bat`, or `check_setup.bat --full` for real
  inference plus a test render.
- **Vendored into video-wok** from the standalone Fuse repo (commit `76a534e`).
  The venv is video-wok's **uv venv at `../.venv`, Python 3.12** — invoke it as
  `..\.venv\Scripts\python.exe` (from `fuse/`). Every `.venv\python.exe` in
  these docs means that path now. Not 3.10: f5-tts pins `numpy<=1.26.4` there
  while whisperx needs `numpy>=2.1`. There is no conda ffmpeg on PATH any more;
  `backend/scripts/install_ffmpeg.py` copies the imageio-ffmpeg build into the
  venv for pydub and whisperx, which call `ffmpeg` by bare name.
- The agent reaches this code through `agent_tools/fuse.py` in the repo root,
  which calls the router functions directly. A router signature change breaks a
  tool there; `tests/test_agent_tools.py` checks the schemas still match.

## Constraints that bite

- **8GB VRAM (RTX 3060 Ti).** Only one model family fits at a time. Any new GPU
  stage must register in `services/gpu_service.py` and call
  `free_vram(keep=<owner>)` before loading — never assume the card is empty.
  It's Ampere, so FP8 saves memory but not compute time.
- **Three ffmpeg binaries.** The conda one has no libass; `config.FFMPEG_EXE`
  resolves to the imageio-ffmpeg build for anything involving captions. A
  `No such filter: 'subtitles'` error means the wrong binary got picked. The
  animated-background path uses a third — the one revideo bundles, together
  with the ffprobe neither of the others provides.
- **`backend/revideo/` contains only `node_modules`.** There is no `render.mjs`
  and no `services/revideo_service.py`, despite the traps SYSTEM.md records for
  them (a forced `--single-process` flag, Vite's watcher). Treat that toolchain
  as *unbuilt* — the notes are a design record for whoever builds it, not a
  description of code you can call.
- **ffmpeg stderr must go to a temp file, never a pipe** — a stderr pipe
  deadlocks once its buffer fills. `ffmpeg_service.run_ffmpeg_with_progress()`
  already handles this; copy that pattern.
- **Manim is the CPU stage — and ARCHIVED** (2026-09-24): it works and ships,
  but no new Manim work is planned; don't pick up its deferred items unasked.
  It does *not* register with `gpu_service` (cairo
  renderer, no VRAM) and it does *not* add a fourth ffmpeg (0.20 writes via PyAV
  in-process). Two traps will cost you an afternoon each and are documented in
  SYSTEM.md § Manim: MiKTeX's dvisvgm dies with "Windows API error 87" when the
  media dir is on a different drive from the process cwd, and `Scene.duration`
  is manim's own attribute that it overwrites on every `play()` — storing a beat
  length there produces a successful render of the wrong length. Verify visually
  with `scripts/manim_gallery.py` and `scripts/manim_beats_check.py`; a Manim
  render exiting 0 at the right resolution proves very little.
- **All model downloads stay inside the project.** `config.py` pins `HF_HOME`
  and `TORCH_HOME` to `.cache/` before any hub import — nothing lands on C:.
- **Endpoints are synchronous** and that's deliberate at this scale; progress
  polling works because FastAPI runs sync handlers in a threadpool.

## The brand pipeline (`backend/brand/`)

Separate lane from Studio: its own package, no shared routers or services, and it
does **not** touch `config.VIDEO_WIDTH/HEIGHT`. Studio stays 9:16 forever; brand
is ratio-native. Only `config` (paths, ffmpeg) is shared. Keep it that way — the
whole reason Phase 0 was cheap is that nothing working had to be refactored.

```
canvas.py  ratios + safe areas   draw.py       Pillow primitives
palette.py per-beat colour       ease.py       curves + time
templates.py the 10 beat templates             lint.py  mechanical checks
render.py  frames -> ffmpeg      tracking.py   match-move
timeline.py the validated schema  transitions.py the 8 beat-to-beat moves
compose.py timeline -> mp4 + audio mix
kit.py     BrandKit from a folder ingest.py    measure assets, gate targets
formats.py the elastic structure layer, and a video derived back into one
cast.py    brief + format -> timeline
critique.py keyframes, a revision patch, and the accept-or-discard verdict
job.py     one video between edits: sheet + document + thumbnails on disk
author.py  EVERY model call: a brief in, a critique patch back, and
           (Phase 8, vision) labels for a reference's measured beats
preview.py render profiles, beat clips, and the option grids
clip.py    decode a client's footage: PyAV, per frame, freeze past the end
gallery.py N candidates from one sheet — the reroll, shown N-up, varied
           on axes (trend, templates, plates, voice, structure)
mark.py    tag a region of a clip, track it once, warp a mark onto it
extract.py a reference reel: every cut measured, shots -> beats, labels -> format
packs.py   trend packs: the skin (cuts, moves, band, bed, cadence) as a folder
voice.py   a spoken line per beat: voiced once, fitted, placed at render
           (+ voice samples for the picker)
kit.py     (Phase 13) also the page's file manager: create, add_asset,
           move_asset, remove_asset (.trash/), update_manifest, health
library.py (Phase 16) every format and pack cast once against the sample
           brand: a strip of stills and a clip, cached by file hash
overlay.py the client's own video, full length, an image tracked onto an
           object; one box per shot (cuts from extract.measure); not a timeline
```

`routers/brand.py` is the lane's only footprint outside the package, and
`frontend/src/components/brand/` is its UI. Since Phase 13 it is a studio:
`BrandNav` (sidebar) -> Home (composer) / Videos / Brands / Formats / Trends /
Copy a style / brief, and an open
video's Directions (workspace) -> Editor (script, player, inspector, timeline:
`Editor.jsx` + `Inspector.jsx`) -> Export.
New pages style themselves from `studio.css`, whose classes are all `st-`
prefixed so they cannot collide with Studio's `.chip` and friends.

Harness (all regenerate into `backend/outputs/`, which is gitignored):

```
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
.venv\python.exe backend\scripts\brand_reference_demo.py
.venv\python.exe backend\scripts\brand_pack_demo.py
.venv\python.exe backend\scripts\brand_voice_demo.py
.venv\python.exe backend\scripts\brand_studio_demo.py
.venv\python.exe backend\scripts\brand_directions_demo.py
.venv\python.exe backend\scripts\brand_editor_demo.py
.venv\python.exe backend\scripts\brand_library_demo.py
.venv\python.exe backend\scripts\brand_sample_kit.py     (builds the sample brand; SDXL, ~7 min once)
```

Each writes a `review.html` next to its output. These scripts are the regression
suite, not scaffolding — the gallery is what tells you six months from now that
template 14 broke, and `brand_timeline_demo.py` renders a deliberately *broken*
document alongside a good one, so an empty report there means a check stopped
firing rather than that the document improved. `brand_cast_demo.py` goes further
and **exits non-zero**: it asserts the zero-repair contract, that a short target
sheds beats, and that a bad revision is discarded. Run it after touching
`formats.py`, `cast.py`, `critique.py`, `templates.CATALOG` or the lint
thresholds. `brand_ui_demo.py` **also exits non-zero** and covers the job layer:
locks holding through a reroll, refusals not leaking, the disk round-trip, and
the thumbnail cache. Run it after touching `job.py`, `cast.py`'s reroll path or
`formats.pace()`.

`brand_preview_demo.py` is the third that **exits non-zero** and is the only
thing checking that a preview is the same video smaller — it
renders both canvases and compares them, both as pixels and as element boxes in
fractions of the frame. Run it after touching `preview.py`, `canvas.preview()`,
`render.encode`, `compose.render_timeline` or any template's `_layout()`; it is
what will tell you a new template sizes something in pixels.

`brand_clip_demo.py` is the fourth that **exits non-zero** and is the only thing
that decodes anything: it checks that a cold seek and a sequential read agree,
that the beat draws the footage at the beat's *own* time, that the tail freezes
rather than looping, that a clip's move is derived in all four places at once,
and that the file handle is released. Run it after touching `clip.py`,
`templates._clip_frame`, `_Wardrobe`, `critique.apply`'s `bg` branch or
`Timeline.release`.

`brand_workspace_demo.py` is the fifth that **exits non-zero**, and half of it
checks something that is not the feature: that the editor *underneath* the
workspace still refuses everything it refused. Run it after touching
`gallery.py`, `Job.gallery/adopt`, `critique.apply`'s `assets` branch or
`templates.CATALOG`'s `assets` key.

`brand_mark_demo.py` is the sixth that **exits non-zero**, and the only one that
measures against **ground truth** instead of against the pipeline's own answer —
its fixtures are `brand_track_spike`'s synthetic plates, so a tracked quad can be
compared with the quad the plate was built from. It checks that the track
survives the tag and the cache, that the rendered mark sits where the track says
*and on the frame the decoder drew*, that a mark on a turning surface turns with
it, that a nudge means what it says, that a preview is the same mark smaller, and
that every impossible mark is refused by name. Since Phase 7b it also checks
browser tagging through the router: a box drawn on the served still is tagged from
the frame the still *reported* and tracks against ground truth, while the same box
tagged from frame 0 is measured as far off. Run it after touching `mark.py`,
`clip.Decoder.project/shown_time`, `templates._mark_frame`, `critique.apply`'s
`mark` branch, `tracking.composite` or `ingest.probe_target`.

`brand_format_demo.py` is the seventh that **exits non-zero**, and the only one
that looks at the library as a *library* rather than at one format. Every file in
`assets/formats/` has to load with zero notes, cast against a real kit with zero
loader repairs and no lint errors, shed at its own floor with a note, and hold
three static properties: a role declaring a foreground has a template that draws
one, its candidates are real and distinct, and no two formats share a role
sequence. Then save-as-format: structure travels through disk and re-casts to the
same templates, weights re-pace to the durations they came from, nothing of the
client's reaches the file, and the three derivations that are wrong in ways that
look right each get a case. Run it after adding or editing a format file, or
after touching `formats.from_timeline`, `formats.pace`, `Job.save_format`,
`templates.CATALOG.example` or `templates.draws`. Contact sheets by default —
`--video` renders all eleven and takes minutes.

`brand_reference_demo.py` is the eighth that **exits non-zero**, and measures
against ground truth twice: a fixture reel drawn frame by frame with one trap per
shot, and this lane's own nine-beat render with one of each transition **at 30fps
and at 15fps**. Every boundary must be found to the frame and named, the render
must read back as the format that made it, a hostile label reply must come back
refused by name through both the operator's and the model's door, and nothing of
the reference may reach the file, checked as folded text. Every detector constant
has a trap that fails without it (BRANDS.md § Verifying Phase 8 lists which). Run
it after touching `extract.py`, `author.read_reference`, `formats.from_timeline`
or `templates.CATALOG` — a new template needs a line in `author.SHAPE_LOOKS`.

`brand_pack_demo.py` is the ninth that **exits non-zero**, and its claim is a
negative one: a pack dresses a video and *only* dresses it. Every shipped pack is
cast against every format and compared beat by beat with the same brief cast
bare. It also writes four `_demo_*` fixture packs into `assets/packs/` and
removes them in a `finally`. Run it after touching `packs.py`, a file in
`assets/packs/`, `cast._Wardrobe`, `cast._pack`, `Job.restyle`, or the pack
branches of `timeline._resolve_audio` and `lint.check_timeline`.

`brand_voice_demo.py` is the tenth that **exits non-zero**, and every check in it
is about where a voice lands in time. Its synthesiser is a stand-in, so it needs
no key; `--live` adds one real Orpheus call. Run it after touching `voice.py`,
`compose.narrated`, `Job.voice/_fitted/_entry`, the `say` branches of
`critique.apply` or `cast`, or the spoken-line checks in `lint`.

`brand_studio_demo.py` is the eleventh that **exits non-zero**, and holds the
Phase 13 setup surfaces to "a kit is still a folder": a kit built through the
page's calls must be the kit a file manager would have built, and cast with zero
repairs. It builds `gate-studio-*` kits (no underscore, on purpose: one check is
that a real job is *listed*) and removes them in a `finally`. Run it after
touching `kit.py`'s setup half, `job.list_jobs`, `voice.sample` or the kit and
jobs endpoints.

`brand_directions_demo.py` is the twelfth that **exits non-zero**, and its claim
is a negative one: **no two candidates are the same video**, checked with an
identity the gate writes out itself rather than `gallery.fingerprint`. With no
kit it must come back distinct or honestly short (every pack left out is cast
directly and shown to be a duplicate); each axis must turn only itself; Subtle
and Strong are presets; adopting takes the sheet and the tie counter; a
candidate's folder is its document's hash; structure asks a stubbed brief writer
once per format and then reads its cache; and a slow generate finishing after a
newer one does not sweep the newer one's candidates. About 80 seconds. Run it after
touching `gallery.py`, `Job.gallery/adopt/_restructure`, `cast`'s `ties`, a
trend pack, or the gallery endpoints.

`brand_editor_demo.py` is the thirteenth that **exits non-zero**, and the only
one that reads frontend source. It requires every `api.*` call, document
setting, edit key and panel the retired `LightTable.jsx`/`Loupe.jsx` used
(read from git at `448a14a`, a recorded list as fallback) to appear in
`Editor.jsx`/`Inspector.jsx`; the overlay boxes in `state.frame` to match the
canvas and a real template instance at every ratio and every caption band; and
the voice lane's lead to be where `voice.placements` puts a line. A few
seconds. Run it after touching either editor file, `Job.state`'s `frame`,
`narration` or `audio`, or `canvas`'s safe areas.

`brand_library_demo.py` is the fourteenth that **exits non-zero**. Every format
and pack card must be a clean cast (zero loader repairs) with its stills on
disk; listing twice writes nothing, editing a format's file replaces its
preview, and a clip is rendered once. A pack card must match the bare brief in
templates, copy *and plates*. Formats must read back `stock` / `video` /
`reference` from the file and the library. Exporting 1:1 must write a
1080x1080 file and leave `timeline.json` byte for byte, an edit must stale it,
and switching the video's own ratio must not. It writes `gate-library-*`
formats and removes them in a `finally`. About 25 seconds warm. Run it after
touching `library.py`, `Job._at_ratio/export/export_plan`, `Format.origin` or
either saver, `extract.list_references`, or the library and export endpoints.

`brand_overlay_demo.py` is the fifteenth that **exits non-zero**, against
ground truth: tracks both ways from a box mid-clip, stops at a cut, renders
every frame with the audio, and the prompt only ever names things. About 30
seconds. Run it after touching `overlay.py`, `author`'s overlay half, or the
overlay endpoints.

**Run the gates one at a time.** `brand_cast_demo`, `brand_ui_demo` and
`brand_preview_demo` all build `assets/brands/_demo_cast` and all delete it in a
`finally`, so running two in parallel has one of them pull the kit out from under
the other. (`brand_clip_demo` and `brand_mark_demo` build only their own `_demo_clip` and
`_demo_mark`, but that is not worth remembering as an exception.) It fails as a *loader repair* — "background asset 'beans' needs kit
'_demo_cast', which is not loaded" — which reads exactly like a real regression in
the asset pool.

### Traps that already cost time here

- **Never compose against `canvas.safe_box` directly — use
  `BeatTemplate.content_box`.** The 9:16 safe area is *asymmetric* (4% left, 14%
  right to clear TikTok's action rail), so its centre is 54px left of the frame
  centre. Every template centred on it sat visibly off to one side, and only at
  9:16. `content_box` takes the larger inset on both sides and is also inset
  vertically for the idle float.
- **Centre the whole composed group, not the biggest element.** Anchoring a
  headline on the centre and hanging a label under it puts the mass low every
  time. `stack_top()` exists for this; the linter enforces it both ways.
- **Text is positioned by BASELINE, never ink top.** Pillow's `t` anchor measures
  from whatever ink a string happens to contain, so `"4"` and `"On top of the
  fridge"` land at different heights from the same y, and bare periods float up
  to cap height. `FittedText.ascent` is the fix; use it for cross-size alignment.
- **Declare every element you draw in `_layout()`.** The linter can only see
  declared elements. Undeclared ones are how a two-line tagline ran straight
  through a CTA chip while the checker reported zero issues.
- **`id`, `label`, `anchored`, `anchored_x` are plain class attributes, NOT
  annotated.** `BeatTemplate` is a dataclass, so an annotated attribute becomes a
  field and `__init__` overwrites whatever a subclass set — `LowerThird.anchored
  = True` was silently `False` on every instance.
- **Console output in `backend/scripts/` must be ASCII.** They are run directly,
  without `start_backend.bat`, so stdout is cp1252 and a `→` crashes the run.
- **A high inlier ratio does NOT mean a good track.** Point `track_planar` at a
  non-planar region and RANSAC locks onto some dominant motion while the quad
  shears into a non-convex ribbon — confidence stayed 0.78–0.99 throughout.
  `quad_is_sane()` (convexity, area drift, edge aspect) is the real check.
- **Subjects get `track_rigid`, surfaces get `track_planar`.** A homography has
  eight degrees of freedom to absorb a run cycle's wobble with and uses them to
  shear the mark off a face; a similarity has four. Also: track the biggest rigid
  region available and place the mark by *offset* — a tight head box held 28
  features and died at frame 11, head-plus-torso held 69 and survived.
- OpenCV 5.0 has **no CSRT, no KCF, no `cv2.legacy`**. Nano/ViT need ONNX weights;
  the LK + `estimateAffinePartial2D` path needs no download at all.
- **A template does not keep the palette you hand it.** `BeatTemplate.__post_init__`
  runs it through `palette.on_surface()` against both the frame ground and
  `palette.surface`, because `from_image` picks the accent for *saturation* and
  has no idea where the type will land — a teal sampled from a photo measured
  1.3:1 as a stat value over a scrimmed version of that same photo. Everything is
  held to the 4.5 body threshold since a palette cannot know type sizes, which
  costs some punch on huge display numbers. That is the deliberate trade.
- **Pre-scale the backdrop once, then crop per frame.** Resampling the source
  asset every frame cost ~13ms and took the renderer from 0.70x to 0.26x
  realtime — two thirds of the render was rescaling something sitting behind a
  70% scrim. `MAX_BG_ZOOM` sizes it once; every per-frame resample is then a
  downscale of at most ~8%, which is also why BILINEAR is correct there.
- **Beat template instances must be built once per beat, never per frame.**
  `_layout()` stashes positions on `self` that `_draw()` reads back.
  `Timeline.instances()` caches them per canvas for exactly this reason.
- **During a transition the incoming beat is asked for a negative local time.**
  It is not a bug: the window straddles the cut, and `BeatTemplate.frame()`
  clamps at zero, so the incoming beat holds its opening pose while it slides in.
  "Fixing" the clamp starts its entry animation before it is on screen.
- **`to_dict` round-trips are checked by REPAIR COUNT, not by structure.** The
  first version wrote asset *references* without the asset *map*, so a saved
  timeline reloaded with no backdrops and six complaints while every beat id and
  duration still matched — a structural comparison passed it. The contract is
  `from_dict(to_dict(tl))` produces zero *new* repairs, and
  `brand_timeline_demo.check_roundtrip()` enforces it.
- **Asset references keep their namespace when stored.** `brand:tin` and `tin`
  are different pools — the client's kit and the document's own map. Storing the
  stripped name makes `to_dict` write `tin` for what was `brand:tin`, and the
  reload then silently reads from the other pool.
- **`quad_is_sane` does NOT catch a bad fit that stays convex.** A deliberately
  non-planar surface tracked all 90 frames, visibly sheared into a wedge, and
  passed every convexity/area/aspect bound — accepted at 0.59 inlier ratio.
  `ingest.MIN_TRACK_CONFIDENCE` exists because of that. It does not contradict
  "high confidence means nothing"; the three gates (feature count, quad sanity,
  confidence floor) are complementary and none subsumes another.
- **Two rigid motions in one box is not a non-planar test case.** RANSAC discards
  the second group as outliers and tracks the dominant one cleanly — correctly
  *accepted*. Nor is a slowly deepening warp: tracking composes *consecutive*
  homographies, and a gentle deformation barely perturbs any one frame pair. To
  provoke a genuine planar failure the deformation has to travel through the
  surface. Both dead ends cost a cycle each in `brand_ingest_demo.py`.
- **A cast document must load with ZERO loader repairs**, and that is the
  contract, not a nicety. Three ways to break it, all found by building it: the
  last beat carrying a `transition_out` (the loader drops it and reports), slots
  not filtered against the *chosen* template before emitting, and a `kit=`
  passed to `cast()` without `brand` in the document — the loader then has no kit
  to resolve `brand:` against and every asset the caster placed comes back as a
  dangling reference. `brand_cast_demo.check_clean()` fails the run on any of
  them.
- **Write kit references with their `brand:` namespace.** A bare name resolves
  against the document's own `assets` map, which a cast document does not have.
  Same trap as the `to_dict` one below, from the other direction.
- **Shedding beats is ONE rule, not two.** "Drop repeats above `min`, then drop
  optional roles" reads like two passes and is one: a role with `min: 0` and a
  single beat is already above its minimum, so the first pass always matched it
  and the second could never fire. The rule is "from the back, the last beat
  above what its role requires", it stops at the required spine by itself, and
  the two-pass version was a comment describing behaviour the code did not have.
- **Backdrops rotate, product shots do not.** Same asset pool, opposite correct
  behaviour: repeating a backdrop across beats is what makes two beats render the
  same frame and trip the duplicate check, while rotating through three angles of
  the product mid-spot reads as three different products.
- **Pick the backdrop and its move together, never from two independent
  cycles.** They were independent, and a kit with four b-roll plates against a
  four-move cycle wrapped in lockstep: the fifth backdrop beat got the first
  plate *and* the first move back, framed exactly like beat one and differing
  only by two small glyphs. `_Wardrobe.backdrop()` tracks `(asset, move)` pairs,
  so an asset may come back once the pool is exhausted but never with the same
  move. Pool exhaustion itself is normal and gets a note; identical framing does
  not.
- **`pace()` must redistribute after clamping.** Proportional division then a
  clamp silently misses the target — the clamped beats keep the time they were
  allotted and the rest never gets it back. Pin, remove from the division,
  re-divide the remainder, repeat to a fixed point; when everything is pinned and
  the total still misses, that is a *report*, not a rounding error.
- **`templates.CATALOG` has `slots` AND `needs`, and they are different.**
  `slots` is everything a template reads; `needs` is the subset without which the
  beat is a blank card. A `stat_card` with no `value` renders, exits 0, lands at
  the right size for the right length and shows nothing — no layout check can see
  it, because an element with no text is simply never drawn. `formats.py` picks
  between candidate templates by `needs` and `lint.check_timeline` reports the
  ones left empty; adding a template means filling in both keys.
- **`critique.review()` has to render frames.** The duplicate-beat check is the
  only one that catches a model resolving a critique by making two beats say the
  same thing, and a critique pass is exactly when that happens. `render_frames`
  exists for a UI linting on keystroke, not for the verdict.
- **A critique edit retimes by rewriting the whole beat list as durations.**
  `to_dict` emits absolute `start`/`end`; changing one beat's length in that form
  means hand-editing every pair after it, and one wrong offset is a plausible
  video of the wrong length — the failure the `xfade` chain was rejected over.
- **`author.py` filters the model's reply, it does not validate it.** Rebuilt
  from the closed vocabulary rather than checked key by key: a validator passes
  through whatever it did not think to test. Four things a real model did on the
  first calls, all handled in code rather than by asking the prompt harder —
  nesting each block under its template name (`{"hook": {"hook_slam": {...}}}`,
  unwrapped), writing prose into `price_slash.old` (the prompt now shows each
  shape by its `CATALOG.example`), retiming every beat to change the total length
  (forbidden in the prompt, and the resulting duration is shown next to Accept
  because no lint check can see it), and emitting non-breaking hyphens (mapped on
  both the brief and the revision path).
- **A model call in this lane PROPOSES; the operator applies.** `write_brief`
  fills the form, `suggest_revision` fills a checklist, and accepting a critique
  runs the ordinary edit endpoint — so there is exactly one apply path and the
  locked-beat refusal cannot drift between two of them.
- **Template selection scores candidates, it does not take the first satisfied
  one.** `needs` sets overlap: `product_callout` needs only `label`, which every
  `stat_card` block also has, so being earlier in `before-after`'s verdict role
  it won every time — every stat card drew as a product callout with two thirds
  of its copy dropped, silently, because dropping unread slots is normal and the
  beat was not blank. `cast._eligible` returns only the candidates reading the
  most of the copy. Ties are real (`bullet_build` and `ranked_list` read the same
  pair) and are what a reroll rotates through.
- **`templates.CATALOG.example` has one consumer that keeps it honest.**
  `brand_gallery.py` renders from it and the brief form shows it as placeholder
  text. Keep them one source: a placeholder promising copy no layout was ever
  checked against is how a form teaches somebody to write copy that overflows.
- **The brief form must never render `role.copy` directly.** It is the *union* of
  every candidate template's slots — `before-after`'s verdict role is three
  candidates and seven boxes, with nothing telling anyone that `old`+`new` means
  a price slash and `label`+`sub` means a product callout. The form offers the
  shapes and shows one template's slots; that is a filter on the form, not a
  field in the sheet, which stays copy-only.
- **A kit's role comes from its folder, never from `brand.json`.** The manifest
  holds only what a folder cannot express (tone, do-nots, accent, rights). Adding
  an asset list would create a second source of truth that drifts the first time
  somebody drags a PNG in.
- **A locked beat still consumes a rotation step.** It never calls
  `_Wardrobe.backdrop()`, so it originally consumed none — and the offset
  `variant` applies was then cancelled exactly by the number of locks ahead of
  each pick. A kit with six plates rerolled four beats straight back onto the
  plates they already had, with the button reporting success. `skip()` advances
  the cursor for a locked beat because a beat holding a plate has taken it out of
  the rotation whether or not this cast chose it. Its pair also has to be
  `reserve()`d before the loop, or a neighbour can be handed the identical
  framing.
- **A whole-beat diff does NOT prove a reroll rerolled.** `backdrop()` guarantees
  a different *move* for a repeated plate, so a beat can come back on the plate it
  already had, differ structurally, and look almost identical. `brand_ui_demo`
  compares the backdrop **asset** specifically for this reason; the weaker check
  passed the live regression.
- **A lock is a claim about content and length, not position.** Holding one
  beat's length is precisely what makes the seconds around it re-divide, so a
  locked beat's `start`/`end` move and must. `formats.pace(held=)` takes those
  lengths verbatim rather than clamping them to 1.35–6.0s — clamping an
  operator's nudge back into the format's range is the silent undo locking exists
  to prevent.
- **A human edit goes through `critique.apply()` but never `critique.review()`.**
  The accept-or-discard verdict exists because the model cannot see what it
  changed. A person clicked that control while looking at the frame; discarding
  their edit for scoring worse is the tool overruling the operator at the moment
  they were trying something. Same six-key vocabulary, no veto.
- **Cast notes go stale the moment a beat is edited; lint issues never do.** Fix
  the beat a note complains about and the note stays true about the *cast* and
  false about the video, which reads as a checker that stopped firing.
  `job.edited_beats` is what lets the report say which half is history — and the
  same list is what lets a reroll name the hand work it is about to overwrite.
- **A brand job's thumbnail hash must cover the document header, not just the
  beat.** A beat draws against the ratio, the accent and the brand — the ratio
  decides the whole layout and the brand decides which pool `brand:tin` resolves
  in. Hash the beat alone and changing the ratio serves the old picture back.
- **Some cached pictures are pictures of TWO beats.** A transition option clip
  shows the boundary, so it goes stale when the *incoming* beat is edited just
  as surely as when the outgoing one is. `Job._hash` takes a list for exactly
  this; hashing only the beat whose `transition_out` it is serves the old cut
  back after the next beat's copy changes. Same failure as the ratio one,
  arriving from the side.
- **A preview is a true preview of LAYOUT, not of type size to the pixel.**
  `FittedText` picks an integer point size, so a headline set at 125 at full
  frame becomes 40 rather than 41.7 at a third of it — a type block ~4% smaller
  relative to the frame. Measured: every other beat's frames differ by 0.6–1.4
  (mean channel, compared at 64px), `hook_slam`'s by 10.1–10.4, and the element
  boxes differ by at most 0.0176 of the frame. It is a limit rather than a bug
  and it is why `brand_preview_demo` carries two checks: the pixel diff is blunt
  and the fractional element-box comparison is the sharp one. Do not "fix" the
  residual by tightening the tolerance until it fails.
- **The render profile owns the file name, and that is the point.**
  `preview.Profile` carries `stem` and `mixed_stem` alongside the size and crf,
  because the alternative is a "preview" landing on `video.mp4`/`final.mp4` and
  destroying a finished render every time somebody checks the pacing. Never pass
  a size to `compose.render_timeline` without passing the stems with it — which
  is enforced by there being a Profile rather than four keyword arguments.
- **An option grid must not apply anything to render itself.**
  `preview.variant_timeline` loads a *deep copy* of the document. Mutating the
  job's loaded timeline and putting it back works right until an exception lands
  between the two, and an option surface that half-applies a candidate is a
  second apply path with none of the first one's locked-beat refusals.
- **An edit's copy is checked against the template the beat will HAVE, not the
  one it had** — which is why the `template` branch of `critique.apply` runs
  before the `copy` branch and writes `target["template"]` first. Filling
  `items` in the same object that switches to `bullet_build` is the ordinary
  case. Until this was enforced, copy for a slot the template could not draw was
  accepted, reported as applied, and then dropped by `_resolve_slots` on the
  next load: `{"beat": "problem", "copy": {"label": …}}` against a `comparison`
  beat answered `applied: ["beat problem: copy label"]`, `refused: []`, and a
  byte-identical document. It cost a cycle in `brand_preview_demo`, where a
  check compared a document with itself and blamed the cache.
- **Blanking a slot the template cannot draw must stay ALLOWED.** It is the
  other half of the rule above and the easy half to break. Both the loupe and a
  model switching template clear carried-over copy by sending `slot: ""` for
  every slot the *new* template does not read — refuse that and every template
  change in the UI starts reporting refusals for something it does on purpose.
  `brand_cast_demo.check_slot_vocabulary()` covers both halves.
- **A review page must own its pictures, and its paths are now checked.** Two
  separate faults, both of which rendered a blank grid while the gate reported a
  clean pass, because nothing in a review page is asserted. First, `".." +
  "/outputs/…"` resolves one directory too deep — from
  `outputs/_brand_ui/review.html` it lands on `outputs/outputs/…`. Use
  `cast_demo.rel()`, which strips the leading `/outputs/` instead of prefixing
  `..`. Second, and less obvious: `brand_ui_demo` shows four successive states of
  **one** job, and `Job._sweep` deletes a beat's superseded thumbnail the moment
  that beat is redrawn — so by the time the page was written, only the last
  panel's pictures still existed. Each panel now copies its frames into
  `outputs/_brand_ui/frames/` as it is recorded. `cast_demo.check_page_media()`
  reads every written page back and fails the gate on any `src`/`poster` that is
  not on disk; all three demos call it. Only `brand_ui_demo` ever had either bug
  — `brand_cast_demo` writes its artifacts into its own output directory and
  references them by bare filename.

### Traps from the workspace (Phase 10)

- **An asset attached to a template that does not draw it is invisible.** Only
  `product_callout` draws a product and only `logo_sting` a logo; the other eight
  templates ignore what they are handed. A `stat_card` given a product loaded
  with zero repairs, lint clean, rendered at the right size for the right length
  and never showed it — the empty-slot failure arriving through the assets door.
  `templates.CATALOG` now carries an `assets` key, `lint` reports it and
  `critique.apply` refuses an edit that would create it. **All three read
  `templates.draws()`**; a UI or a check with its own copy of that list is how a
  drop gets accepted by one and dropped by another.
- **Sweep a cache directory AFTER writing the new files, never before.**
  `Job.gallery` used to `rmtree` the folder up front, which reads as the tidier
  order and opens a window where the browser is still fetching contact-sheet
  frames from URLs that no longer exist. An `<img>` that 404s does not retry, so
  a regenerate produced a grid of broken tiles under a successful response — and
  in dev, React StrictMode's double-effect hit that window every single time.
- **A candidate that is the current document must be the document, not a re-cast
  of it.** A hand-edited document cannot be reproduced by `cast()`, so a gallery
  that re-cast the incumbent would show a stand-in for what is on screen and
  invite somebody to "keep" something they have never seen.
- **A drop onto a candidate that is not the current one has to adopt it first.**
  Otherwise the edit lands on a document the operator is not looking at. The
  workspace does the adopt then the edit, both through the ordinary endpoints.
- **A gate that locks a beat and then tests edits will test the lock.** The
  workspace demo's drop-rule check picked the first beat whose template draws
  nothing — which the lock check ahead of it had just pinned — and reported "the
  refusal does not name the template" for a refusal that correctly said "locked".
  It filters to unlocked beats now.
- **Clearing a note list inside a refresh wipes the note the refresh was for.**
  A drop applies an edit, then regenerates the gallery; `generate()` clears the
  applied/refused lines, so setting them before it made a refusal vanish on the
  same tick. For a refused drop that line is the entire answer.
- **`write_brief` picking a format did NOT need a third model call.** BRANDS.md
  records that this lane makes exactly two, and the format is the brief with one
  more thing left open rather than a new decision. What made it fit was showing
  the copy shapes **once by template id** instead of inline under every role: one
  format's prompt is 2.7KB, three formats' is 4.4KB, and the shapes do not grow
  with the library.

### Traps from the footage path (Phase 6b)

- **A decoder is state, so it is built per beat instance and closed by hand.**
  Same rule as a beat template and for a sharper reason: it holds a decode
  position, so rebuilding it per frame re-seeks to a keyframe for every frame.
  And on Windows an open container **locks the client's file** — every gate here
  builds a kit and deletes it in a `finally`, so a decoder left open surfaces as
  a permission error attributed to whatever ran next. `Timeline.release()`,
  `Job._replace`, and `preview.option_clip`'s `finally` are the three places that
  matter.
- **A clip fixture has to be distinguishable frame by frame *in the part of the
  frame that survives the crop*.** Two versions of `brand_cast_demo._clip` were
  wrong here and both looked fine. Sliding the plate's own diagonal bands
  repeats: they recur six times across the frame, so the clip came back around to
  looking like itself about four times over, and the "which source frame is
  this" check answered the wrong one for a renderer behaving perfectly. Then a
  marker travelling edge to edge was invisible for most of its journey — a 16:9
  clip fitted `cover` into 9:16 shows the middle **third** of its width, so four
  of five sampled moments were pixel-identical. The fixture now moves marks
  through the centre *and* dims monotonically.
- **`frame_at(duration - 0.05)` is not the last frame.** A 1.6s clip at 30fps
  holds its final frame from 1.567s, so comparing the freeze against 1.55s
  compares two ordinary consecutive frames and reports a loop that is not
  happening. The freeze check compares frames taken *after* the end against each
  other.
- **A repair is for a move the document named, never for the loader's own
  default.** `DEFAULT_BG_MOTION` is `push_in`, so normalising a clip to `hold`
  unconditionally put a repair line on every clip beat in every report — for
  something nobody wrote. `_resolve_background` keeps the raw value to tell the
  two apart.
- **`job.edit` re-serialises what it loaded, so a loader repair on an edit
  disappears.** It saves `to_dict(from_dict(revised))`, which means a correction
  the loader made is gone by the time anything reads the document — and the edit
  still reports the uncorrected version as applied. That is why a move over a
  clip is refused **in `critique.apply`**, by name, next to the existing `motion`
  and `fit` checks, rather than being left to the loader. `apply` takes a
  `clips=` set from `Timeline.clip_refs()` because `brand:kitchen` says nothing
  about what `kitchen` is — only the kit knows.
- **The poster and the decoder travel together, and only the renderer sees the
  decoder.** `Background` carries both. Everything wanting a *picture* —
  `palette.from_image`, the linter's contrast ground, a thumbnail — reads the
  poster, or a colour lookup ends up behind a video codec.
- **Two pools per role in `_Wardrobe`, keyed by whether the asset may move.** A
  clip is a backdrop and never a product shot, and `_pool(role, moving=False)` is
  what keeps a foreground slot from being handed footage.
- **`ingest.py` has a parameter named `clip`**, so `brand.clip` is imported there
  as `clip_mod`. Importing it plainly shadows the module inside `probe_target`.

### Traps from match-move (Phase 7)

- **Index a mark off the frame the DECODER drew, never off the clock.**
  `round(t * fps)` and `Decoder.shown_time` agree almost always, which is exactly
  what makes the disagreement expensive: they part near a frame boundary, and a
  mark one frame ahead of the surface it is stuck to slides visibly on the fast
  motion match-move exists for. `brand_mark_demo` catches it by asking which
  ground-truth frame the *rendered* mark is nearest to; nothing else in the suite
  would notice.
- **`tracking.composite` warps, feathers and grains the WHOLE frame it is
  given.** That is right for the spike, where the frame was the plate, and it
  costs the same whether the mark covers the frame or two percent of it —
  measured at **287ms a frame** at 1080x1920, on a clip beat that costs 92ms to
  draw. `mark.stamp` crops to the quad's bounding box (plus the feather radius,
  or the soft edge is cut off square) and pastes back: +12 to +25ms, same
  arithmetic.
  The general shape is worth more than the number — a helper verified on a
  full-frame case, reused unchanged on a small-region one.
- **A quad is meaningless without the frame size it was measured in.** Tracking
  reads a downscaled copy of the clip, and `ingest.TargetRecord` recorded boxes
  in those pixels while recording nothing about which pixels they were.
  `TargetRecord.frame_size` exists for that, and `mark.py` stores fractions of
  the source frame so the tag survives every size the clip is later decoded at.
- **`tracking.badge_quad` cannot place a mark on a turning surface.** It builds
  the placement from the quad's *mean* edge vectors, so it always produces a
  parallelogram — right for a subject under a similarity transform, and on a
  tilting plane it is a mark that is correctly positioned and visibly not on the
  wall. `mark.place` maps a rectangle through the surface's own homography
  instead. Measured on the fixture: surface taper 2.10, mark 1.57, a
  parallelogram 1.00.
- **A mark on a beat with no footage must be refused in `critique.apply`, by
  name.** Identical to the move-over-a-clip rule and for the identical reason:
  `job.edit` saves `to_dict(from_dict(revised))`, so a loader correction is gone
  before anything reads the document while the edit still reports success.
- **Swapping a beat's plate has to drop its mark.** The target was measured in
  the plate that just left, so the mark can no longer draw — and a beat carrying
  one that reports a repair on every load for the rest of its life is worse than
  an edit that says `mark dropped — its footage changed`. It is the one place an
  edit removes something nobody named, which is why it says so out loud.
- **A cached picture can go stale from OUTSIDE the document.** A mark draws where
  a tagged target says, and the tag lives in a sidecar beside the client's clip:
  re-tag `van_side` with a bigger box under the same name and every byte of
  `timeline.json` is identical while every frame of that beat has moved.
  `Job._mark_tags` folds the resolved tag into the thumbnail hash. Fourth in the
  same family as the ratio, the incoming beat and the request.
- **Tag once, read forever.** The verdict lives in the *sidecar* and the quads in
  the `.tracks/` cache, so `lint` can say "this target was rejected" without
  decoding anything. A linter that ran a ninety-frame track to answer a keystroke
  is not a linter.
- **A 16:9 fixture in a 9:16 frame shows the middle third of its width**, so a
  tracked region a third of the plate wide is *wider than the frame* and a mark on
  it runs off both edges. The measured centroid is then pulled toward frame
  centre and the "which source frame is this" check answers several frames along,
  for a renderer behaving perfectly. `brand_mark_demo` measures at 16:9 and fails
  loudly if the expected quad leaves the frame. Same trap `brand_cast_demo._clip`
  records from the other side.
- **A drafted mark has to be previewed over the drafted PLATE.** Putting a mark
  on a beat means choosing the clip and the region and pressing Apply once, so
  for all of that the backdrop the mark needs is not in the document. A preview
  that patched only the mark rendered a beat with no footage under it — the
  loader drops the mark, and the operator moves a slider against a frame that
  cannot change. `preview.draft_timeline` takes the plate too. Found by opening
  the app; no measurement in `brand_mark_demo` could see it until one was added.
- **One shape for a target, because two callers answer the same question.** The
  kit endpoint answers for a plate that is drafted and the job state for the one
  that is saved, and they answered with two different dicts — `to_dict()` from
  one, a hand-built one from the other. The one missing `usable` greyed out every
  target in the picker, including the three that had tracked perfectly.
  `mark.describe()` is the only shape a UI sees. Same lesson as `templates.draws()`
  having exactly three readers.
- **A perspective check against `place()`'s own output is circular.** The mark
  spans the middle 62% of the plane, so its taper is legitimately *lower* than the
  whole surface's — a check demanding they match fails a correct renderer. The
  real claim is that the mark leans (not a parallelogram) and leans less than the
  surface, with `badge_quad`'s 1.000 measured alongside as the thing ruled out.

### Traps from the format library (Phase 9)

- **A format naming a template that does not exist is a REPAIR, not an error.**
  `_parse_role` drops the unknown candidate with a note and carries on, which is
  right — a format should not stop working over a typo in its third choice — and
  it means a typo'd id is invisible unless something reads the notes. Nothing
  did until `brand_format_demo.check_library()`, which is why the library gate
  exists at all: `stat_carrd` loads, casts, renders, exits 0 and silently draws
  whatever the next candidate is, forever.
- **A derived format must be derived from the DOCUMENT, never re-cast from the
  sheet.** Recovering the sheet and asking `cast()` what format it used is the
  obvious implementation and it saves the format the operator *started* from: a
  hand-edited document cannot be reproduced by `cast()`, so every switched
  template and nudged length would be silently missing from the thing whose whole
  purpose is to keep them. Same shape as the workspace rule that a candidate
  which *is* the current document must be the document.
- **A derived move needs TWO beats to be evidence of anything.** Two separate
  ways to get this wrong, and the second only showed up in real output. A clip
  backdrop always carries `timeline.CLIP_MOTION` (`hold`), derived rather than
  chosen, so footage is excluded from the vote — pin it and a still cast against
  that role later is locked off for a reason nobody picked. And one *still* says
  nothing either: `cast._Wardrobe` rotates `MOTION_CYCLE` for any role that does
  not name a move, so a single-beat role always shows exactly one whether or not
  anybody chose it. The first working version pinned a move on every
  non-repeating role of every derived format, which reads as correct in the JSON
  and silently leaves a reroll nothing to turn. The signal is a **repeat whose
  beats all agree** — consecutive beats get different moves by construction, so
  agreement can only mean it was pinned.
- **`_runs` groups CONSECUTIVE beats, and that is not a detail.**
  `formats.from_dict` raises on two roles with one id — the beat ids collide and
  one role's copy lands on the other — and `hook, proof_1, offer, proof_2` is
  reachable by renaming a beat in the loupe. The second run is suffixed
  (`proof-b`) with a note. Merging it instead would reorder the video.
- **A derived `fg` has to be checked against `templates.draws()`.** A role
  declaring `fg: product` whose candidates draw none attaches a picture to every
  beat it ever produces and shows none of them — the Phase 10 invisible-asset
  failure, manufactured once and then inherited by every video cast from that
  format. That makes **four** readers of `templates.draws()`; a fifth copy of the
  list is how a drop gets accepted by one and dropped by another.
- **The kit is the only input that can answer "what IS this asset".**
  `brand:kitchen` says nothing about whether `kitchen` is a plate, a product shot
  or footage — same asymmetry `critique.apply` takes a `clips=` set for. Without
  a kit every backdrop is recorded as b-roll, and that is a note rather than a
  failure on purpose: a format derived from a client whose kit is gone is still
  worth having.
- **"Nothing of the client's travels" has to be checked as TEXT.** Key by key it
  passes through whatever it did not think to test — the same argument
  `author._unwrap` makes for rebuilding a model's reply rather than validating
  it. A format carrying one client's accent dresses every other client's video
  in it and nothing downstream reports that.
- **A gate fixture's asset ids must not be substrings of English.** The
  "nothing travels" check searches the derived JSON for each kit asset id, so a
  plate called `tin` matches the word inside a sentence and passes a check that
  should have failed. `brand_format_demo` names its plates `plate_*` and its
  product `shot_vessel` for exactly this.
- **`check_slug` normalises case and space, and refuses everything else.** The
  usual line: a difference that could not have meant anything else is repaired,
  one that could mean two things is refused. `Has Spaces` could be `has-spaces`
  or `has_spaces`, so the operator says which; `UPPER` could only be `upper`.
- **`from_timeline` derives nothing optional and no wider repeat than it saw**,
  and says so in a note. That note is the entire hand-editing brief — widening a
  repeat and marking a role optional are the two edits that turn a record of one
  video into a format — and guessing at either produces elasticity nobody chose.

### Traps from reference extraction (Phase 8)

- **Tune a frame-difference detector at more than one frame rate.** The first
  one measured this lane's own 30fps render perfectly and read the same video at
  the preview profile's 15fps as seven beats instead of nine: a whip is three
  frames there and its middle frame passes every cut test, phase correlation read
  a whip as a diagonal, a dissolve's eased middle is two frames, and the incoming
  beat's entry animation stretched a push past the move limit. Found by dropping
  a preview into the panel. `brand_reference_demo` renders both now.
- **Test a drawn fixture AND real content.** The drawn fixture passed while the
  lane's own render had a missed cut (two scrimmed plates differ by 0.057 of the
  frame at a switch, under the 0.10 floor it started with) and a template's type
  fading in would have been called a dissolve. Real content is harder in exactly
  the ways a fixture drawn for the purpose is not.
- **Judge a cut against its QUIETER side.** The incoming shot of a cut is often
  moving hard; a test demanding a spike 3x *both* neighbours missed the cut into
  a whipping bar. Same for the local median — take each side's and keep the
  lower.
- **Coverage separates a transition from something inside a shot.** A blend test
  alone passes type fading in, because it *is* a blend. Measured: type fading in
  0.33 of the frame, dissolve 0.78, whip 0.88, push 0.79.
- **A boundary whose kind cannot be read is a cut, never nothing.** Dropping it
  merges two beats. Misnaming costs one transition.
- **Whip/push direction is TESTED, not tracked.** `_slide` split-matches each
  frame against the two end pictures in all four directions, and the split must
  be allowed to reach both edges (a frame at either end of a move is simply one
  of the pictures) — without that the end frames scored worse than "no slide".
- **A mutation that does not bite means the fixture has no case for it, not that
  the constant is fine.** Four constants passed the gate when broken; each got a
  trap (a pop of type, a pan onset, a punch-in zoom over texture — a zoom over a
  smooth gradient changes too little per frame to test anything) or was deleted.
  A fixture shot's "motion" must also not leak into a neighbouring transition: F's
  whipping bar started a fourth sweep during the dissolve and made its middle
  frame genuinely not a blend.
- **A role has one weight**, so a derived repeat paces evenly — check pacing per
  ROLE share, not per beat, and note uneven repeats.
- **A role id is the one free text that reaches a format file** — cap it (two
  words, 16 chars) or a model's `your-coffee-is-stale` puts their copy in the
  library. Search the derived file for planted text **folded** (case, hyphens):
  a slug is lowercase-hyphenated and an exact search passes it.
- **The vision model's per-minute token cap is enforced against the REQUESTED
  `max_tokens`**, not what the reply uses: the first call 429'd before it ran.
  `GROQ_VISION_MAX_TOKENS` stays under 1000 on the on-demand tier. The text models
  reject an image part outright, so there is no fallback.
- **An uploaded reference is deleted even when it fails to measure** — spool it
  into `outputs/_references/_incoming/`, never a system temp dir.

### Traps from trend packs (Phase 11)

- **A gate that asks the function under test for the expected answer is
  circular.** The first `check_skin` compared the cast's cuts with
  `pack.restyle(...)`, the same function the caster calls. A mutation that made
  every pack dress nothing passed it; only the restyle check caught it, by
  accident. The gate now works the mapping out from the pack file itself.
  `brand_voice_demo` writes the fitting rule out for the same reason. When you add
  a check, break the code once and watch it fail.
- **Two different plates under the same template and the same move frame alike.**
  The wardrobe paired *plate* with move, which stops a repeated plate reframing
  identically, but a 70% scrim flattens most of what tells two plates apart. A
  two-move rotation against a role alternating two templates wrapped in lockstep
  and produced duplicate stat cards. The four-move default had hidden it for nine
  phases. `_Wardrobe._framed` prefers a new (template, move) pair when the
  rotation allows.
- **A rotation of centred moves only cannot separate two beats.** `hold` against
  `push_in` differs by a few percent of zoom at the sampled moment: a real
  duplicate to a viewer and to `lint`'s dHash. `raw-ugc` pans because of this.
  `quiet-luxury` is centred-only and passes today on template variety alone.
- **Restyle is a reroll at the same variant, not an in-place re-map.** Template,
  plate and pacing depend on variant and copy, not on the pack, so re-casting
  holds them. Re-mapping a document's cuts would mean recovering the format's
  original cuts from cuts that are already a previous pack's.
- **A pack's rotation counts locked beats too.** Otherwise locking a beat shifts
  which boundary is "every second", and a restyle moves cuts nobody touched.
- **`pack:` resolves in the document's own pack only.** It is the same pool rule
  as `brand:` against a bare name, one namespace further along.
- **Fixture packs live beside the shipped ones** in `assets/packs/`. They are
  prefixed `_demo_` and gitignored. A leftover one shows up in the app's picker.

### Traps from narration (Phase 12)

- **Place lines at render time; never bake a narration file when voicing.** A
  baked file is one offset per beat, each depending on every duration before it.
  Nudge a beat and every later line is wrong while the file still "matches" the
  video's length. `compose.narrated` lays lines against each beat's start as it
  stands, and the gate lengthens a beat to prove the later lines move with it.
- **`say` is not a slot.** Casting strips it before slot filtering (otherwise
  every block reports "copy key say is not on hook_slam"), `critique.apply` has a
  branch for it, and `Job._entry` leaves it out of the thumbnail hash, since a
  reworded line changes no pixel.
- **Casting paces by weight and knows nothing about lines.** Every reroll,
  restyle and adopt goes through `Job._fitted`, which refits from the cache only
  and never calls the voice.
- **The voice cache is keyed by voice AND text.** Switching voice makes every line
  unvoiced; that is correct, and switching back is free.
- **Normalise every voiced line to 24kHz mono before measuring or mixing it.** The
  gate's stand-in writes 22.05kHz on purpose. A line that skipped the normaliser
  measures the wrong length and is placed at the wrong sample.
- **Write a line to `.part` and rename.** A render reading the cache mid-voice
  must find the whole line or no line.
- **`voice.py` does not import `tts_service`.** That module loads torch and
  F5-TTS at import, and the lane shares only `config` with Studio.

### Traps from the Brand Studio (Phase 13)

- **An underscore at the front of a kit slug means a test kit.** The gates leave
  their jobs in `outputs/` for their review pages; the Videos list had 118
  entries, almost all of them the fixture brief. `job.list_jobs` skips jobs whose
  brand starts with `_`, and `BrandNav` files `_demo_*` kits under "Test kits"
  and never auto-selects one. A gate that needs its job *listed* must use a kit
  without the underscore (`brand_studio_demo` does) and clean it up.
- **A prompt rule stated once after examples that contradict it is ignored.**
  The first narrated brief from Home came back with no spoken lines: every JSON
  example above the rule showed slots only and the rules said values map *slot*
  names. `author._SAY_RULES` is now its own section, says the key is required and
  shows a block carrying it. A gate check on "the rule is in the prompt" must
  test a distinctive line: `_SAY_RULES[0]` is now a blank line, which is "in"
  every string.
- **A white-seamless cutout needs a wide, colourless tolerance.** SDXL paints a
  soft grey floor shadow under a product on "white seamless". At a tolerance of
  28 it stayed as a grey smear under every tin; at 72 with a chroma limit it is
  gone and a red or black product is untouched. The flood fill starts from the
  border so a white highlight on the product is never punched out. Raw renders
  are kept in `.raw/` so `--recut` can redo cutouts without the GPU.
- **Scripts that call Studio's GPU services must survive cp1252.**
  `gpu_service` prints emoji; `brand_sample_kit.py` reconfigures stdout and
  stderr with `errors="replace"` before importing it.
- **Some frontend files are CRLF.** A Node or Python string replace written
  with `\n` silently matches nothing in `BrandBrief.jsx`; use the Edit tool or
  normalise line endings first.

### Traps from Directions (Phase 14)

- **A variant is not a document, so it cannot name a cache folder.**
  Candidates lived in `gallery/<variant>/` and the clip cache asked only whether
  `preview.mp4` existed. Lock a beat and regenerate, and variant 3 is a
  different video in the same folder, which got the old video's clip. Folders
  are `gallery.key_of(doc)` now, and endpoints take that key (twelve hex
  characters, checked, since it becomes a path).
- **One counter cannot hold one axis still while another turns.** `variant`
  turned both the plates and the template ties, so "new backgrounds, same
  drawings" was not expressible. `cast(ties=)` is the second counter; None
  follows `variant`, which keeps every old job and the reroll unchanged. The job
  stores `ties` in `cast.json`.
- **Adopting a document without its sheet is undone by the next reroll.** The
  sheet is what a reroll re-casts, so adopting a Snap cut candidate and then
  rerolling went back to no pack. `adopt()` writes the candidate's sheet,
  variant, ties and notes.
- **Identity must ignore labels.** On a format whose cuts already match Snap
  cut, and with no kit so moves are invisible, the Snap cut cast differs from
  the bare one *only* in `trend_pack`. A structural diff calls that a different
  direction; a viewer sees the same video. `fingerprint` drops `trend_pack` and
  `format`, drops the voice when nobody speaks, and reads a missing voice as the
  kit's default.
- **A switched-on axis may have nothing to turn.** Copy whose every block fits
  one template has no ties, and a kitless video has no plates. The probe cast's
  `tied` and `plated` lists say so before anything is tried, and the response
  carries the reason per axis. Only the *active* axes step, so a dead axis
  never moves its counter — which is why adopting from Trend+Templates on such a
  video leaves `ties` at 0.
- **Structure is a model call, and a toggle must not repeat it.** It goes
  through `author.write_brief` (the call Home already makes, so still no new
  kind of call) with the existing copy as the brief. It is cached in
  `gallery/_structures/`, which the candidate sweep skips because it is
  underscored.
- **Two generates in flight sweep each other.** Each removed every candidate
  folder outside its own line-up, so a slow Structure generate that finished
  after the Subtle click behind it deleted the newer line-up, and every button on
  the page answered "no candidate ... generate it first". A generate now sweeps
  only folders whose `timeline.json` predates its own start, and the page paints
  only the answer to its newest request. Found by clicking in the app;
  `brand_directions_demo.check_race` forces it with a stub that sleeps. Third in
  the family of "sweep after writing" and the StrictMode double-effect.
- **The in-app browser pane can be hidden, and then nothing composits.**
  Screenshots and clicks time out while `find`, `javascript_tool` and
  `get_page_text` still work. Verify by driving the page with scripted clicks
  and reading text back, and say that no screenshot was taken.

### Traps from the storyboard editor (Phase 15)

- **A rewrite of a UI can lose a control and pass every gate.** The twelve
  gates proved the backend under the editor had not moved and could not say
  whether the new screen still offered See the cuts. `brand_editor_demo` reads
  the retired files from git and checks the carry-over as source: API calls,
  document settings, edit keys, panels. It is a static check and says so: it
  proves the call is in the code, not that a person can reach it. The manual
  walkthrough is the other half.
- **Parse top-level keys only.** `setDoc({ captions: { band: … } })` sets
  `captions`; a regex over the whole object body also found `band` and made
  the recorded list disagree with git on the first run.
- **The inspector's key must include what the thumbnail hash leaves out.** It
  is remounted on a key built from the beat, so an applied edit, a reroll or a
  voice fit hands it a fresh draft. `say` and the voiced state are not in the
  thumbnail's hash (a reworded line changes no pixel), so keying on
  `thumb_url` alone would keep a stale spoken line in the draft after an edit
  or a voice fit. Designed around rather than hit; the key lists both.
- **Size an editor by its container, not the viewport.** The app sidebar takes
  a different share at every window width. The viewport breakpoint dropped the
  inspector under the player at 1280px, pushing the timeline off screen, while
  the editor still had 970px to work with. `.st-ed` is a container and its
  breakpoints are `@container`.
- **The studio pages are capped at 1240px; the editor is not.**
  `.content.content-studio:has(.st-ed)` lifts it to 1720px, because three
  columns and a timeline are the one layout that wants a wide screen.
- **Compute a box on a stand-in, then check it against the real thing.** The
  state's content box calls `BeatTemplate.content_box.fget` on an object
  holding only the canvas, so a state request lays out no template. The gate
  compares that with a real instance at every ratio, which is what notices if
  `content_box` ever starts reading something else from `self`.
- **The sidebar's Close closes the video.** A scripted click on the first
  button labelled "Close", meant for a modal, sent the session back to Home.
  Scope selectors to the panel you mean.

### Traps from the library and export (Phase 16)

- **Spreading N picks over fewer than N items drops one.** The strip spread
  `min(5, beats)` picks across the beats by rounding, and for four beats two
  picks rounded onto one beat: quick-tip's card showed three of its four. Take
  every item when there are few enough, and spread only when there are more.
  The gate caught it on its first run.
- **A pack check that compares templates and copy but not plates passes a
  wrong variant.** On `problem-proof-offer`'s example copy no block has a second
  template, so a preview cast at another variant differed only in its plates.
  The first version of `check_pack_cards` passed that mutation. A pack owns the
  cuts and the moves over stills and nothing else, so the check compares
  everything else, plates included.
- **An export's identity is the document minus its own ratio.** Keyed on the
  whole document, switching the video from 9:16 to 4:5 would mark a rendered
  1:1 file stale, although that file renders its own ratio and did not change.
  `Job._export_hash` drops `ratio`; any other edit still stales it, and the
  gate breaks it both ways.
- **Export at another ratio from a copy, never through `set_document`.**
  `Job._at_ratio` loads a deep copy with the ratio replaced. Going through the
  document would turn a 9:16 video into a 16:9 one because somebody exported a
  YouTube cut.
- **A silent render has no `final.mp4`.** `compose.render_timeline` writes the
  mixed file only when there is audio; otherwise `file` is `video.mp4`. Read
  the name from the result (or the export's `export.json`), never assume it.
  The gate's first version assumed it.
- **The library hides underscored slugs, so a gate format needs a real-looking
  name.** `gate-library-*`, removed in a `finally`, the same move
  `brand_studio_demo` makes for kits.
- **Home is remounted on every visit, so a preset has to accumulate.** Using a
  format and then a trend kept only the trend until `useInHome` merged picks.
- **A script's 45-second limit is not a hung render.** The in-app browser's
  script timeout fired during a two-ratio export while the backend was fine and
  polling progress, and the console's hundreds of `ERR_CONNECTION_REFUSED` were
  old entries from when the servers were stopped. Check the server log before
  believing either.

### Traps from image on video (overlay)

- **Real footage has cuts; a box tracks inside one shot.** The first real
  clip cut at 2.1s and the track let go there. Every track is bounded by
  its shot, so one can never latch onto the next shot's contents.
- **`.st-ov` is the editor's.** The overlay page uses `st-iov-`; sharing the
  prefix made each page restyle the other.
- **Let the video set the length.** `-shortest` lost a frame to short audio;
  unbounded `apad` wrote silent packets past the end and OpenCV read 77 of
  90 frames from a file PyAV read whole. Pad when there is audio, cut by
  `-frames:v`.
- **A fixture cut must change the whole frame.** Two plates on one
  background change 12% at the "cut", which `extract` rightly calls motion.

### Traps from tagging in the browser (Phase 7b)

- **A tag's start is the frame the server says it drew, not the slider value.**
  `mark.still` returns it and the frame endpoint puts it in `X-Frame`; the UI
  tags from that. Same decoder-versus-clock trap as match-move rendering.
- **A modal opened from inside the loupe must be a sibling of the loupe's
  backdrop.** Nested, a click on its own backdrop bubbles up and closes the loupe
  underneath; Escape has to be routed to the top panel too.
- **A report that lists part of the issues must not say "every check passes".**
  The light table's report shows document-level issues only and printed the
  all-clear over four beat warnings. Count from `state.counts`, which is the
  whole document.

## Conventions

- **Every phase ends by writing down how to test every single thing it added**,
  in that lane's doc — BRANDS.md § *Verifying a phase* for `backend/brand/`,
  ROADMAP.md for Studio — and by saying it in the handover too. Three halves,
  because they fail differently: the **gate command** and what its numbers should
  read; the **manual walkthrough**, as a table of do-this / expect-this, because
  a green gate is not the claim that a person can do the thing; and the **API
  calls** for anything a UI is not the only caller of. Write it while you still
  remember which clicks matter. If a claim has no way to check it, that is the
  finding — say so rather than leaving the row out.
- One router per pipeline step, one service per concern; routers stay thin and
  translate service exceptions into HTTP status codes.
- Long-running steps report through `progress_service.report(job_id, stage,
  pct, message)`. Prefer a real percent over a fabricated one — the UI falls
  back to an estimate fill when no report exists, which is honest.
- Comments explain *why*, not what. The existing code is fairly densely
  commented on non-obvious choices (scheduler picks, VAE swaps, buffer
  deadlocks); match that.
- Every job artifact lands in `backend/outputs/<job_id>/` so steps stay
  independently re-runnable and debuggable.
