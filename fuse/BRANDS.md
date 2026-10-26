# BRANDS.md — Fuse for Brands

Drafted 2026-08-16. Reorients Fuse from a personal brainrot generator into a
service that produces branded short-form at volume.

**State: Phases 0 through 13 are built** — `backend/brand/` discovers a client's
BrandKit from a folder, measures and gates every asset in it, casts a brief into
a timeline against a human-authored elastic format, and takes that validated
document to a mixed MP4 at any of four aspect ratios, with a linter covering the
individual beats, the document as a whole, and the kit, plus a critique pass that
applies a model's revision only when it does not measure worse. A person sits
between the cast and the render: the Brand lane in the frontend is a light table
of every beat, a loupe for editing one, and lock-plus-reroll over the rest. As of
Phase 6 that person can also see the thing *move* — a whole-video preview at a
third of the size, a clip of any single beat, and the transition and backdrop-move
vocabularies rendered as grids of moving tiles rather than offered as words in a
dropdown. As of Phase 6b a beat can sit on the client's **footage**: a clip is
measured at ingest, placed by the caster, decoded per frame at whatever size is
being rendered, and held on its last frame — never looped — when the beat
outlasts it, with the linter naming the hold before anybody renders.
As of Phase 10 the lane opens on a **generation workspace**: the client's kit is
a rail you drag from, one brief becomes four finished candidates to choose
between, and picking one falls through into the same light table and loupe — a
layer in front of the editor, never a replacement for it.
As of Phase 7 a brand's **mark sticks to something moving in that footage**: a
region of a clip is tagged once and tracked once, a beat names it, and the
renderer warps the mark onto it every frame — with the quad, the motion model and
the blend all derived, and a bounded drift correction as the only number an
operator ever types. As of Phase 9 there are **eleven structures rather than
three**, and a finished video can be **saved back into that library** as a new
one — the flywheel, so hand-built creative for one client becomes stock for every
client without an engineer. As of Phase 8 the library has a **third door**: a
reel whose structure is worth borrowing is measured to the frame, labelled — by a
person, or a vision model and then a person — and saved as a format, while its
footage, audio and words stay behind. As of Phase 11 a video can wear a **trend
pack**: a folder of cuts, backdrop moves, a caption band, a sound bed and a text
cadence, shipped as content. Switching packs changes nothing but that skin.
As of Phase 12 each beat can carry a **spoken line**, voiced once through
Orpheus, fitted to its beat and laid down against that beat's start at render
time, so the audio-drift check finally has a voice to measure.
As of Phase 13 the lane is a **Brand Studio** rather than a wizard: Home is a
composer with every parameter as a chip, brands are set up by dropping files on
a page, every past video is listed, and a painted sample brand ships so a first
run is never grey cards. As of Phase 14 the options are **Directions that
differ** on axes a person switches on, and none is ever a copy of another. As of
Phase 15 the light table and the loupe are one **storyboard editor**: the beats
as a script, a player with the linter's boxes drawn over it, one inspector with
every control the loupe had, and a timeline with a voice lane. As of Phase 16
every format and trend is a card that plays, Copy a style is a page that shows
the measurement, and a video exports at every ratio from one document.
The [phase table](#phasing) is authoritative for what
is done; sections above it are marked ✅ where they describe something that now
exists.

For Studio internals see [SYSTEM.md](SYSTEM.md); for its UX history and rejected
decisions see [ROADMAP.md](ROADMAP.md). This document follows the same convention:
rejected options stay here with their reasons. Traps that cost real debugging time
live in [CLAUDE.md](CLAUDE.md) § brand pipeline, not here.

---

## Start here — the next step

Ordered so that each one is small enough to finish and unblocks the one after it.
**The Brand Studio plan is complete** — Phases 13 to 16, in
[The Brand Studio](#the-brand-studio--phase-13-onward). What comes next is not
planned in this document yet, and each of these is a decision before it is a
build:

- **Import from a product page.** Paste a link, seed a kit and a brief. Common
  in the market and deferred on 2026-09-24 until after Phase 16 because scraping
  is fragile and site-specific; it is now the next thing to decide.

- **Burned captions from the spoken lines.** Phase 12 knows every line's text and
  exactly where it starts, which is most of what a caption needs, but only per
  *line*, not per word. A line-level caption drawn in Pillow needs no alignment
  and no GPU; word-level karaoke needs forced alignment, which this lane has
  avoided so far. The caption band has been reserved and linted since Phase 2, and
  a trend pack already names one, so this is where both finally get used.
- **Sprites in a trend pack**: the Kachow half of a trend that is not cuts or a
  sound. A sprite is a new drawing primitive, which is Tier 2 (an engineer), so a
  pack cannot carry one until a template draws one.
- **Adding and reordering beats from the UI**: refused on purpose today as
  format-layer decisions; worth revisiting only if operators keep saving a format
  just to change the order.

**Recently closed, so nobody re-opens them.** **Trend packs are built**, see
[Trend packs](#trend-packs--brandpackspy). **Narration is built**, see
[Narration](#narration--brandvoicepy), including why it voices per beat instead
of force-aligning a script. **Tagging in the browser is built**
— see [Tagging in the browser](#tagging-in-the-browser--phase-7b). **Reel extraction is built** — see
[Reference extraction](#reference-extraction--brandextractpy), including why it
makes a third model call and why the first version of its detector was a 30fps
detector without saying so. **Match-move is built** — see
[Match-move in production](#match-move-in-production--brandmarkpy), where the
three questions it turned on are answered, one of them by measurement rather than
by argument.

The brief writer is now told what
the kit holds — `author._inventory()`, asset ids by role, phrased as inventory
rather than as slots, because placement stays [the caster's
derivation](#the-cast-sheet). Previews, beat clips and the option grids are
[built](#previews-and-the-option-grids--brandpreviewpy). **Video backdrops are
built** — see [Footage as a backdrop](#footage-as-a-backdrop--brandclippy) for
the three questions that phase existed to answer and what each one was answered
with. **The generation workspace is built** — see
[The generation workspace](#the-generation-workspace--brandgallerypy), where its own three questions
are answered with what building it settled, two of them differently from the
guesses recorded when it was requested. **The format library is built** — eleven
structures and a video that can be saved back into it; see
[The format library, and saving into it](#the-format-library-and-saving-into-it--brandformatspy).

**Before starting anything**, run the fourteen gates; they take a few minutes
together and they are the difference between a regression you find now and one
you find in six months:

```
.venv\python.exe backend\scripts\brand_cast_demo.py --no-video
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
```

Each builds stand-in kits in `assets/brands/` and removes them afterwards. Pass
`--keep-kit` to any of them if you want a kit to click around with in the app.
`assets/brands/*` is gitignored — a client's kit is the client's — so a leftover
`_demo_*` folder will not reach a commit, but it will change what the *other*
gates cast, so delete it when you are done. `brand_preview_demo.py --quick` skips
the full render, which is most of its runtime and the only thing it needs in
order to prove a preview cannot overwrite one.

---

## What changes

The unit of work stops being *a video* and becomes *a brand*. A brand is set up
once — assets, fonts, voice, tone — and then produces N videos a week
against that setup. That is the retention story, the pricing story, and the reason
the marginal cost of video #40 is near zero.

The unit of *creative* work also moves. Nobody hand-builds video #40. Humans
author **formats** and **trend packs**; the model casts each brand's assets into
them. Creativity happens once per format and pays out across every video and every
client that uses it.

---

## Architecture: the model writes a score, the renderer plays it

The model emits **one validated JSON document** — a timeline. A deterministic
renderer executes it. The model never writes code, never touches ffmpeg, never
picks a pixel coordinate.

### Rejected: an agent loop calling tools live

Flexible and demos beautifully, but the output is a sequence of actions rather
than an artifact. Not reproducible (same brief, two different videos), not
diffable, not editable mid-stream, dozens of round trips per video, and
undebuggable when beat 30 goes wrong. Worst of all it puts the human back outside
the machine — watch it run, then accept or reject.

### Rejected: model writes code in a sandboxed DSL

Already disproven inside this repo. `PlotBeat`'s original hand-picked `y_range`
let a curve run clean off the frame while the render exited 0 at the correct
resolution and duration. Generated code fails *silently and plausibly*, which is
the one failure mode a paid service cannot absorb. Templates cannot produce that
class of error.

### Accepted: deterministic middle, agentic edges

| Stage | Nature | Why |
|---|---|---|
| Asset ingest | Agentic | Genuinely iterative — open the image, check the cutout, tag the b-roll. Tool use earns its keep here. |
| Timeline authoring | One call, validated | Reproducible, cheap, inspectable, editable. |
| Critique pass | Agentic, optional | Render 6 keyframes at 270×480, show the model, let it revise the *document*. A bad revision is discarded and the original kept — impossible in an agent loop. |
| Render | Deterministic | ffmpeg + Pillow. No model in the loop. |

**Absolute vocabulary, no escape hatch.** If the schema permits raw ffmpeg args or
arbitrary coordinates, that is what we will be debugging at 2am. `TitleBeat` was
*deleted* rather than discouraged in the prompt for exactly this reason — a
template that exists eventually gets picked.

---

## Four layers

| Layer | Owns | Changes |
|---|---|---|
| **BrandKit** ✅ | Logo + cutout, fonts, product shots, b-roll, voice, tone words, do-nots. **No stored palette** | Once per client |
| **Format** ✅ | Structure — beat count, pacing, hook pattern, where copy goes | Authored by humans, weekly-ish |
| **Trend Pack** ✅ | Skin — transition set, backdrop moves, caption band, sound bed, copy cadence. Sprites wait for a template that draws one | Shipped as content, no code |
| **Timeline** | One video: beats × slots × assets × timings | Per job, model-authored, human-editable |

Auto-discovered from folders the way `assets/presets/<category>/` already is.

### The BrandKit — `brand/kit.py`

✅ Built, Phase 3. A kit is a folder:

```
backend/assets/brands/<slug>/
    logo/      logo_primary.png
    product/   tin_hero.png
    broll/     kitchen.png, shelf.png
    brand.json (optional)
```

**Role comes from the folder, id from the filename.** Adding an asset is a file
copy. The alternative — a manifest listing every file — is a second thing to keep
in sync that drifts the first time somebody drags a PNG in, and there is then no
correct answer about which source wins. `brand.json` therefore holds *only* what
a folder cannot express: display name, tone words, do-nots, a locked accent, and
the rights affirmation. It never lists assets, and it is optional; a kit that is
just a folder of images is a valid kit, because requiring a manifest before
anything works reintroduces the setup step this design exists to remove.

A timeline reaches into it by namespace: `brand:tin_hero` resolves from the
client's kit, a bare `tin_hero` from the document's own `assets` map. The two
pools have different lifetimes — a kit is set up once and reused by every video
that client ever gets, while the local map belongs to one job — so a one-off
asset never gets silently promoted into a client's permanent kit.

The kit's `accent` applies only when the document has not named one. **Still no
stored palette**: colour is sampled per beat from the asset on screen, and
`accent` exists for the brand whose guidelines genuinely pin one colour down.

**Colour is not a BrandKit field.** k-means over pixels is used, but per beat on
the asset that beat displays — not once on the logo at setup. See
[Per-beat colour](#per-beat-colour-brandpalettepy); it is built and it removes a
setup step rather than adding one. A locked accent remains available as an
override for brands whose guidelines require one.

### Per-beat colour (`brand/palette.py`)

✅ Built. There is deliberately **no stored brand palette and no setup wizard**.
If a client uploads their footage, their packaging and their logo, those assets
already carry the identity — asking someone to also type six hex codes is a setup
step that earns nothing.

What the assets do *not* carry is the colour of the pixels this pipeline authors:
text fills, card surfaces, underlines, bars, transition flashes. Those get sampled
from the asset in the beat, so type on a beat showing a red package harmonises
with that package and re-harmonises by itself when the packaging changes.

Quantised to a handful of clusters rather than averaged — an average over a
photograph reliably produces mud. Accent selection scores clusters on saturation
first and frequency second, because the largest cluster in a product shot is
usually the backdrop (white seamless, a wooden table), which is exactly the colour
that should *not* become the brand accent. Contrast is then enforced rather than
hoped for: `ensure_readable()` pushes a sampled colour toward white or black until
it clears WCAG, because a beautiful unreadable beat has no value at all.

### The timeline — `brand/timeline.py`

✅ Built. The document as it actually loads:

```json
{
  "brand": "acme", "format": "unboxing-brainrot", "trend_pack": "kachow-2026-08",
  "ratio": "9:16", "fps": 30,
  "accent": "#C43E2A",
  "assets": { "broll_02": "shots/kitchen.jpg", "logo": "brand/logo.png" },
  "audio": { "bed": "pack:hook", "duck": true },
  "voice": "troy",
  "captions": { "band": "bottom" },
  "beats": [
    { "id": "b1", "start": 0.0, "end": 2.4, "template": "hook_slam",
      "slots": { "line": "you've been storing these WRONG" },
      "say": "You've been storing your coffee wrong this whole time.",
      "bg": { "asset": "brand:broll_02", "fit": "cover", "motion": "push_in" },
      "assets": { "product": "brand:tin" },
      "transition_out": "whip_left", "locked": false }
  ]
}
```

Lands in `outputs/<job_id>/timeline.json` like every other artifact, so it is
hand-editable and independently re-renderable. `to_dict()` round-trips it.

Three departures from the sketch this section used to carry, all narrowing:

- **`canvas: {w, h}` became `ratio`.** An arbitrary width/height pair permits
  sizes no safe area is defined for. A literal `canvas` block still loads by
  reverse lookup against the four known ratios; anything else raises.
- **`layers` is gone.** It existed for the mascot rig, which is deferred, and a
  layer type nothing renders is precisely the "a template that exists eventually
  gets picked" trap.
- **`captions` reserves a band, it does not style one.** Nothing in this lane
  burns captions yet. The band is linted against now because a template library
  that composes straight through it is expensive to discover later.

**Where the line between an error and a repair sits.** A name that only affects
how something *feels* — a transition, a backdrop move, a caption band — degrades
to the default and is recorded as a repair. A name that decides *what appears* —
a ratio, a template id — raises, because substituting a template silently
produces a beat whose copy belongs to something else. Repairs are never
swallowed: `Timeline.repairs` is folded into the lint report, so one call covers
both what was wrong with the document and what is wrong with the frames.

There is deliberately **no field for** an ffmpeg argument, a pixel coordinate, a
font size, a scrim strength or a transition length. Each transition carries its
own duration; asking a model to pick 0.2 seconds only adds a number it can get
wrong. Bed level and ducking response are constants for the same reason — `duck`
is a boolean because that is the only part of the decision the document owns.

---

## Formats and casting — `brand/formats.py`, `brand/cast.py`

✅ Built, Phase 4. This is the layer between a brief and a timeline, and the
reason it exists is subtraction: casting a brief straight to a timeline hands a
model beat counts, durations, template ids, transitions and asset placement all
at once — five ways to produce a plausible video of the wrong shape. With a
format in between, the model does two things, **names a format and writes copy**,
and every one of those five decisions is either declared once by a human or
derived.

### The cast sheet

```json
{"brand": "northbound", "format": "problem-proof-offer", "ratio": "9:16",
 "seconds": 18,
 "copy": {
   "hook":  {"kicker": "nobody tells you", "line": "you store coffee wrong"},
   "proof": [{"value": "72%", "label": "of the aroma, gone in a week"},
             {"title": "what kills it", "items": ["light", "air", "heat"]}],
   "offer": {"label": "Northbound Tin", "sub": "airtight, opaque, $24"}}}
```

Everything in it is a name or a sentence. No template id, no duration, no
transition, no asset reference, no coordinate. It is **narrower than the
timeline**, which does carry template ids and times — and that difference is
exactly the set of decisions a human editing a cast document should be making and
a model working from a sentence should not.

Three derivations, none of them the model's:

| Derived | From | Why not the model |
|---|---|---|
| Template per beat | which slots the copy block fills, best fit first | A block with `value` is a stat card, one with `items` is a bullet build. The model wrote the copy; asking it to also name the drawing is asking it to agree with itself. **Satisfied is not enough** — `needs` sets overlap, so candidates are scored by how much of the copy they actually *read*. `product_callout` needs only `label`, which every stat card also has, and being earlier in the role's list it silently won every time: each stat card in `before-after` drew as a product callout with two thirds of its copy dropped, and nothing reported it because dropping unread slots is normal and the beat was not blank. Ties — `bullet_build` and `ranked_list` read exactly the same pair — are real and are what a reroll rotates through. |
| Duration per beat | the format's weights, paced to a target | A model picking seconds produces a video whose length disagrees with its narration. Here the narration *sets* the target, which is why the audio-drift check passes by construction. |
| Asset per beat | the kit, by role, rotating | Only the caster knows what the client uploaded, what ingest rejected, and what the previous beat already used. |

### Elastic means two axes, and shedding is the interesting one

A format declares roles, not beats. Each role carries a `min`..`max` repeat range
and a `weight` — never a duration, because the right number of seconds depends on
the length of the video the format is being asked to fill.

- **Count** comes from the copy: three proof blocks make three proof beats.
- **Time** comes from `pace()`, which divides the target by weight, clamps each
  beat into the range a beat can live in (1.35–6.0s), and redistributes what the
  clamp took, iterating to a fixed point so the total stays exact.

The half that turns scaling into stretching is **shedding**. A nine-second target
against a seven-beat brief does not pin all seven at the floor, where every one of
them cuts off its own entry animation; it drops beats **from the back — the last
beat above what its role requires** — until the target is reachable. Formats are
written front-loaded, so the sign-off is what a cutdown loses and the offer is
not. The rule stops on its own at the required spine, and below *that* it says so
rather than cutting the offer to hit a number.

Every drop is a note, because every drop is copy somebody wrote that will not
appear in the video. A cutdown that silently loses the CTA is the failure this
reports its way out of.

**Backdrops rotate, product shots do not.** Repeating a backdrop across beats is
what makes two beats render the same frame; rotating through three angles of the
product mid-spot reads as three different products. Same asset pool, opposite
correct behaviour.

The asset and the move over it are chosen **together**, which they were not at
first. Rotating the pool and cycling the moves independently meant a kit with
four b-roll plates against a four-move cycle wrapped in lockstep, and the fifth
backdrop beat came back with the first plate *and* the first move — framed
identically to beat one, differing only by two small glyphs, and caught by the
duplicate-frame check. Running out of assets is ordinary and gets a note; a
client sends what they have. Framing two beats identically is not, and pairing
the two decisions is what stops it.

### The zero-repair contract

**A cast document loads with zero loader repairs.** Same shape of testable claim
as `to_dict`'s round-trip: if casting emits something the loader has to correct,
the caster is wrong, not the document. It is why slots are filtered against the
chosen template here, why the last beat never carries a transition, and why an
asset ingest rejected is never referenced. `brand_cast_demo.check_clean()`
enforces it.

Everything casting could not honour is a **note** instead — a role with no copy, a
kit with no b-roll, a target the format cannot reach, six copy blocks into a
five-block role. The notes are the interesting output: a clean render of a format
that quietly dropped two of the three proof points somebody wrote is precisely
what this pipeline exists to make visible.

### Rejected: a `role` field on the beat

The role survives into the timeline as the **beat id** — `hook`, `proof_2` — and
nowhere else. A `role` field would be a second source of truth that a hand edit
could contradict, with no correct answer about which wins; an id is already
understood to be a label an operator may change. Same argument as `brand.json` not
listing assets.

### Formats are files, not folders

`backend/assets/formats/<slug>.json`, discovered by glob — drop a file in, it
appears. A kit is a folder because it holds assets. A format is only a document,
and making somebody create a directory to hold one JSON file adds a step to the
thing this design wants authored weekly. Eleven ship today — see
[the library](#the-format-library-and-saving-into-it--brandformatspy).

---

## The critique pass — `brand/critique.py`

✅ Built, Phase 4. Six keyframes at 270×480, a packet describing the document, and
a patch back. Then the part that is a claim about control flow rather than about
prompting: **the patch is applied to a copy, both documents are linted, and the
winner is chosen by a rule in Python after the fact.**

That is what an agent loop cannot do. There the model's action *is* the state
change — by the time you can see that beat 7 got worse, beat 7 is already worse
and the only way back is another action. Here a revision that adds errors never
reaches the render.

The rule has three outcomes and each is load-bearing. Better is kept. **A tie is
kept**, because the revision was asked for, it did no measurable harm, and the
things it improves — a clumsy line, a repeated word — are exactly the ones no
mechanical check can score. Only a document that measures *worse* is discarded,
and when it is, `Verdict.doc` is the original.

`review()` renders frames by default even though it costs a preview frame per
beat. The duplicate-beat check is the only one that catches a model resolving a
critique by making two beats say the same thing, and a critique pass is precisely
when that happens.

The edit vocabulary is smaller than the timeline's: copy, template, backdrop,
transition, length, drop. It may **not** add a beat (a new beat has no copy, no
assets and no place in the pacing the format computed) or reorder beats (a
structural decision belonging to the format layer, one level up). Anything else in
an edit object is refused *by name* — a silently ignored key is a revision the
model believes it made, and a critique loop that converges on nothing while
reporting progress is worse than one that fails.

**That rule has two dimensions and only one of them was enforced at first.** An
unknown edit *key* was refused; an unknown *slot* was not. Copy written into a
slot the beat's template cannot draw was accepted, reported as applied, and then
dropped by `_resolve_slots` on the next load — the exact failure this paragraph
describes, reached through the other axis. It is refused by name now, against
the template the beat will have *after* the edit rather than the one it had, so
that filling a slot only the new template reads is the ordinary thing it should
be. The one exemption is **blanking**: a request to remove copy from a slot the
template cannot draw stays allowed, because that is how both the loupe and a
model switching template clear what the previous template left behind, and
there is nothing to silently ignore in a request to remove something.

Retiming rewrites the whole beat list as durations first. `to_dict` emits absolute
`start`/`end`, and editing one beat's length in that form means editing every
subsequent pair by hand — one wrong offset produces a plausible video of the wrong
length, which is the failure the `xfade` chain was rejected over.

`locked` acquires teeth here: an edit against a locked beat is refused and
reported. An operator who locked their hook and then asked for a revision meant
it. Phase 5's lock-and-reroll affordance turned out to need nothing added here:
the same `apply()` refuses the loupe's edits against a locked beat, by one code
path rather than two.

---

## Absorbing trends

The premise: a fixed library goes stale in weeks. Trends arrive faster than
engineering does. Three mechanisms, escalating in cost.

### 1. Trends are usually skins

✅ Built, Phase 11: see [Trend packs](#trend-packs--brandpackspy). Kachow is a sprite, a sound, and a text cadence over an ordinary hook-body-payoff.
Decomposing skin from structure means most trends ship as a **trend pack** —
a folder of assets and presets, zero code, same day.

### 2. Reference extraction

✅ Built, Phase 8 — see [Reference extraction](#reference-extraction--brandextractpy).
Drop in a trending reel. Every cut is measured, a vision model labels the beats
it was shown, and a human tidies the draft and names it. Formats are derived
from references, not written from a blank page.

Extract structure only. Their footage and their audio are theirs — and so are
their words, which is why nothing reads the text on screen.

### 3. Escalation ladder

| Tier | Work | Who | Time |
|---|---|---|---|
| 0 | Existing format + trend pack | Model | Minutes |
| 1 | New format from existing templates | Operator, in the editor | Hours |
| 2 | New template (new drawing primitive) | Engineer, in Python | ~A day |

**The model never reaches Tier 2.** Humans do, and each Tier 2 addition becomes
permanent library inventory. The library compounds; the model's vocabulary only
ever grows through reviewed human work.

Tier 0 is built as of Phase 4 — `cast.cast()` is that row. Tier 1 is built as of
Phase 9 and has three doors as of Phase 8: write the JSON, press **Save as
format** on a finished video, or drop a reference reel into **New format from a
reference** and label what was measured. Neither needs code, which is the
point of the format layer being data. Trend packs are built as of Phase 11 and
override exactly what a format used to carry on their behalf: the cuts, the
unpinned moves and the caption band.

### 4. Hand-built work becomes inventory

✅ Built, Phase 9. Any timeline an operator hand-builds can be **saved as a
format**. One-off creative for one client turns into reusable stock for every
client. This is the flywheel — without it, bespoke work is a treadmill. What it
took to be a derivation rather than a copy is
[below](#the-format-library-and-saving-into-it--brandformatspy).

---

## Where the human sits — `brand/job.py`, `routers/brand.py`, the Brand lane

✅ Built, Phase 5. Between the timeline and the render, always.

- **Light table ⇄ loupe.** A contact sheet of every beat, and a close-up of one.
  A contact sheet rather than a track because the question at this stage is
  *does this video read*, and a timeline strip answers a different one.
- Per beat, in the loupe: swap template, edit copy, replace the backdrop, change
  the transition, nudge the length, drop the beat
- **Lock + reroll unlocked only** — the single affordance that turns generation
  from a slot machine into a tool
- Per-beat low-res preview, so iteration is seconds not a full compose — a
  scrubbable still and, since Phase 6, a clip of the beat playing; plus the
  transition and move vocabularies as grids of moving tiles. See
  [the preview layer](#previews-and-the-option-grids--brandpreviewpy).

The brief is **structured, not free text** — the fields are generated from the
chosen format's roles, so adding a format adds a form and nothing in the UI knows
what `problem-proof-offer` is. A paragraph can seed it and a model emits exactly
this sheet, but the operator edits the fields. "Make it fun and viral" is not an
input anyone can build on.

### A human edit is applied, not judged

Beat revision goes through `critique.apply()` — the *same six-key vocabulary the
model gets*, so a locked beat is refused by one code path rather than two — but
never through `critique.review()`. The verdict exists because the model cannot
see what it changed and a plausible revision may be worse. A person clicked that
control while looking at the frame. Discarding their edit because the linter
scored it worse would be the tool overruling the operator, silently, at the exact
moment they were trying something. The linter still runs and still reports; it
just does not get a veto on this side.

### What a lock is a claim about

A locked beat keeps its template, its copy, its assets and its **length**. It
does *not* keep its position, and that is not a weaker guarantee — holding a
beat's length is what makes the seconds around it re-divide, so pinning a start
time as well would mean pinning every beat before it too. `pace()` takes the
held lengths verbatim rather than clamping them into the format's 1.35–6.0s
range, because clamping an operator's nudge back into range is the silent undo
locking exists to prevent.

### Reroll re-derives exactly what casting derived

`cast(sheet, variant=, keep=)` is the whole implementation. Rerolling re-runs the
three derivations casting owns — which template draws a block, which plate sits
behind it and how it moves, and how the seconds divide — over copy that has not
changed. It deliberately cannot change what a reroll is not: not the copy, not
the beat count, not the order. Those come from the sheet and the format, and a
button that quietly rewrote them would be a second casting surface with no
document to diff against.

An unlocked beat that was hand-edited **is** overwritten. That is the contract
rather than an oversight — rerolling is asking for different work, and locking is
how you say which work to keep — but the light table marks edited beats and the
button names them before it costs you one.

Two things had to be added for the reroll to be a reroll rather than a redraw of
the same thing:

- **A locked beat still consumes a rotation step.** It does not call
  `backdrop()`, so it originally consumed none, and the shift `variant` applied
  was cancelled exactly by the number of locks ahead of each pick — a kit of six
  plates rerolled four beats straight back onto the plates they already had. A
  beat holding a plate has taken it out of the rotation whether or not this cast
  is the one that chose it. `_Wardrobe.skip()`.
- **A locked beat's (asset, move) pair is reserved before anything is picked.**
  Otherwise the reroll is free to hand a neighbour that exact pair, which is the
  identical-framing failure `backdrop()` pairs its two decisions to avoid,
  arriving through the one door still open. `_Wardrobe.reserve()`.

### Where the model actually gets called — `brand/author.py`

Phase 4 built both model-facing surfaces and deliberately called neither, so that
a bad video was unambiguously the pipeline's fault before a model was in the
loop. That held, so Phase 5 makes the calls — **two of them, and there will not
be a third that authors a video** (Phase 8 added one that reads a reference; see
[why that is not the same thing](#why-a-third-model-call-when-this-lane-said-there-would-not-be-one)):

| Call | In | Out |
|---|---|---|
| `write_brief()` | one sentence about the video | a draft cast sheet |
| `suggest_revision()` | the document in words + the linter's findings | a patch against it |

Phase 14's Structure axis did not add a row. It calls `write_brief()` with the
video's existing copy as the brief and another format fixed, which is the same
call with a different sentence, and it proposes like every other call here: the
rewritten directions are candidates, and nothing is applied until somebody
adopts one. See [Phase 14](#phase-14--directions-that-differ).

**Both propose; neither applies.** The brief answers with a sheet that *fills the
form in*, and the operator edits the half they disagree with before anything is
cast — a button going from a sentence to a rendered timeline would put them back
outside the machine, watching it run and then accepting or rejecting, which is
the shape [the agent loop was rejected over](#rejected-an-agent-loop-calling-tools-live).
The critique answers with edits the operator ticks one at a time, and accepting
runs the *ordinary edit endpoint*, so an accepted critique takes the same path as
a hand edit and gets the same locked-beat refusal.

**The model's output is filtered, never trusted.** Both replies are rebuilt from
the closed vocabulary rather than passed along — a brief filtered to the format's
actual roles and each template's actual slots, a revision to `EDIT_KEYS` and to
beats that exist. `cast()` and `apply()` are the real gates and would reject the
junk anyway, but several steps later, where it reads as the pipeline
malfunctioning rather than as the model saying something it was not allowed to.

Four things that only showed up against a real model, all fixed where they
belong rather than in a prompt:

- **It nested every block under the template name** — `{"hook": {"hook_slam":
  {…}}}` — which is a fair reading of a prompt that lists shapes by template id.
  The parser unwraps that form as well as the flat one, because throwing away an
  otherwise perfect brief over an encoding choice is a bad trade.
- **Slot names alone are ambiguous.** Told `price_slash` "needs old, new", it
  wrote `old: "Coffee loses flavor in a week"` — prose in a slot that draws a
  struck-out price. The prompt now shows each shape *by example*, from the same
  `templates.CATALOG.example` the gallery renders, so it cannot describe a shape
  the library does not draw. Examples then invite copying, so the prompt says
  they are style and length only.
- **It retimed all five beats to take a 20-second video to 15** "for better phone
  viewing" — a defensible opinion and completely not its call. The prompt forbids
  retargeting the total, and the critique panel shows the resulting duration next
  to the Accept button, because *no lint check can see this*: every beat was
  still legal.
- **It writes non-breaking hyphens.** "UV‑blocking" arrived through both the
  brief and the revision path. Normalised in both.

The critique gets **no pictures**: `packet()` describes the document in words and
carries the findings, which is what a text model can act on — copy, pacing,
repetition. The keyframes exist for a *person*, and `contact_sheet()` renders the
same frames the packet describes so a disagreement is resolvable. Handing images
to a vision model changes nothing here but the payload; it is not done because
the configured model is a text model, and pretending otherwise would produce
confident critiques of frames nobody looked at.

### The report has two halves with different lifetimes

The linter's issues are measured from the document on screen. A cast note
describes a decision made before anyone touched it — fix the beat a note
complains about and the note stays true about the cast and false about the video.
Printing them as one list makes the fixed one look like a check that stopped
working, so the job records which beats have been hand-edited and the report says
which half is history.

### The job on disk

Three files in `outputs/<job_id>/`, and the split is the design:

```
sheet.json     the cast sheet — copy, format, target length. What was asked for.
timeline.json  the document as it now stands, edits included. What will render.
cast.json      what the last cast could not honour, the variant, the edited beats.
```

The **document is the artifact** and the sheet is kept beside it rather than
regenerated from it: a reroll needs the copy in role form, which a timeline has
dissolved into beats, and once a beat is edited the two have genuinely diverged.
Nothing writes the sheet back from the document.

Thumbnails cache under a hash of the beat entry **plus the document header that
affects how it draws** — ratio, fps, accent, brand, asset map. Editing one beat
re-renders one beat and the URL changes with the picture, which is the same
cache-busting problem the Studio lane solved with `?t=` timestamps. Leaving any
of the header out produces the classic fault: change the ratio, get the old
picture back.

---

## Previews and the option grids — `brand/preview.py`

✅ Built, Phase 6. Phase 5 gave the operator stills, and a still is the wrong
instrument for a good half of what is actually wrong with a beat: a backdrop
panning the wrong way, an entry animation cut off by a length nudge, three whips
in a row. All three are invisible in a contact sheet and obvious in half a second
of video.

**Everything here is the same renderer at a smaller size.** No second code path,
no approximation — `canvas.preview()` keeps the fractional geometry and changes
only the pixel count, so a preview frame is the final frame with fewer pixels.
That claim has been in `canvas.py`'s docstring since Phase 0 and nothing checked
it until now; `brand_preview_demo.py` renders both canvases at the same moments
and compares them.

### A profile is one object because the four decisions are one decision

How small, how many frames a second, how hard to compress, and **what to call the
file**. The last one is what stops a preview from landing on `video.mp4` and
destroying a finished render, so it travels with the rest rather than being a
caller's argument — `compose.render_timeline` takes `stem` and `mixed_stem`
because `Profile` supplies them together. Three exist: `final`, `preview` (a
third of the width, 15fps, measured at 6.5× cheaper per frame), and `option` (a
sixth of the width).

**Frame rate is dropped for a preview and kept for an option clip**, and those
look like the same trade while being opposite. A whole-video preview is about
structure and pacing over twenty seconds, so halving the frame rate halves the
cost of the thing being judged least. An option clip is under a second long and
exists to answer *what does this transition look like*; a 0.20s whip at 15fps is
three frames, which does not show a whip so much as assert that one occurred.

### What a preview is not

It is a true preview of *where things are* and not of type size to the pixel.
`FittedText` picks an integer point size, so a headline the fitter sets at 125 at
full frame becomes 40 rather than 41.7 at a third of it — a type block about 4%
smaller relative to the frame. That is inherent to integer font sizes rather than
a bug, and it is why the gate carries two checks instead of one: a blunt pixel
difference, and a sharp comparison of every declared element's box **as a fraction
of its frame**. The second is the one that names the element that moved, and the
one that would catch a template wrapping a line differently at preview size —
which lints clean and overflows in the render.

### An option grid is a dropdown that shows its answers

`transition_out` and the backdrop move are closed vocabularies of eight and five,
and nobody knows what `push_up` looks like against *this* pair of beats until they
see it. The alternative available before was to apply one, look, and apply
another. A transition renders as the boundary it lives on with a third of a second
either side, because a transition belongs to the *pair* of beats and there is
nothing to see in either alone; a move renders as the whole beat, because a pan
truncated halfway is a preview of half a pan and the speed of the move is set by
the beat's length.

**Nothing in a grid is applied to render it.** Each tile comes from a timeline
loaded off a deep copy of the document and thrown away after; picking one moves
the loupe's draft, and Apply goes through the ordinary edit endpoint. That is the
same single apply path an accepted critique takes, so the locked-beat refusal
cannot differ between them — the argument that made
[a human edit applied and not judged](#a-human-edit-is-applied-not-judged) work,
holding one level further out.

The move became editable at all in this phase. `critique.apply`'s `bg` key
accepted only an asset name, so a beat's move was whatever the caster chose and
could only be changed by swapping the plate. It now takes an object of
`asset`/`motion`/`fit`, each checked against its vocabulary **here** rather than
left to the loader — a loader repair is right for a document arriving from disk
and wrong for an edit, because an edit that silently becomes a different edit is
what refusing unknown keys by name exists to prevent.

### Clips are cached, stills are not

Opposite calls for opposite reasons, and both are right. A scrub is dozens of
stills and none of them is an artifact, so `still.png` is streamed. A beat clip
is the *same* few seconds every time the loupe opens, so it is written to
`clips/` under a content hash — which also means the browser gets range requests
and the video can be scrubbed, which a streamed body cannot support.

The hash is the thumbnail's, generalised in one direction: it takes a **list** of
beats. A transition clip is a picture of two of them and goes stale when the
incoming beat is edited, and hashing only the beat whose transition it is serves
the old cut back. Same fault the ratio one was, from the side.

---

## Footage as a backdrop — `brand/clip.py`

✅ Built, Phase 6b. Everything before this rendered stills. A kit could hold
clips, every surface said so since Phase 6, and nothing could draw one. Three
questions had to be answered before a line of it was written, and each answer
turned out to decide more than it looked like.

### Where the decode happens: in process, with PyAV

The alternative was a rawvideo pipe per beat. That would have meant a fourth
ffmpeg in a repo that already documents three, a pipe whose buffer is the
deadlock `ffmpeg_service` learned about the expensive way, and — the reason it
was actually rejected — **no random access**. `frame_at(t)` is called by contact
sheets, by the scrub still, by the duplicate-beat hash and by every option tile,
none of which start at zero.

The still path pre-scales a backdrop once and crops a window per frame, which is
what took the renderer from 0.26× to 0.70× realtime, and that trick does not
transfer: there is no single image to scale. What replaces it falls out of the
third question below. A clip needs **no overscan**, because the footage supplies
its own motion, so the decoder can scale straight to the canvas — libswscale, in
C, on the way out of the decode — and Pillow is left with a crop, which copies
rather than resamples.

Measured on the way in, per frame of a 720p clip at 1080×1920: decode alone
0.7ms, `reformat` to size 6.5ms, and then `to_image()` 9ms against `frombuffer`
2.4ms (`to_ndarray` is worse than either). The `frombuffer` path is the one that
shipped, and the stride it has to respect — swscale aligns each row, so a 180px
preview comes back 184px wide — is folded into the crop the cover fit needs
anyway.

The result is that **a clip beat renders slightly cheaper than a still one**:
98.9ms a frame against 110.5ms at 1080×1920 in `brand_clip_demo`. That is not an
optimisation to be proud of so much as a consequence — the still path pays a
full-frame Pillow resample per frame to move a plate that is not moving, and the
clip path pays a decode and a scale to move one that is.

### When the clip is shorter than the beat: it freezes, and the linter says so first

Loop, freeze, or shed the beat. **A loop is the failure this lane refuses on
principle** — it looks deliberate, so nobody ever finds out the client's
four-second plate was asked to cover six. Shedding throws away copy somebody
wrote. A freeze is visible as a freeze and costs nothing to render.

What makes it honest rather than merely cheap is that it is **predictable from
the document**: `lint.check_timeline` names the beat, the clip, and the number of
seconds the last frame will hold, before a frame is drawn. The renderer is
allowed to be dumb here on purpose. The caster helps first — `_Wardrobe.backdrop`
takes the beat's length and prefers a plate that covers it — and when nothing in
the kit does, that is a cast note as well.

### Does a moving backdrop take a move? No: it is derived

`BG_MOTIONS` exists because a locked-off still behind moving type reads as a
slide. Footage does not have that problem, and a synthetic pan over a shot that
is already panning is two gestures fighting for one frame. So **a clip's move is
derived and a still's is chosen**, and that one sentence has to hold in four
places at once or it is not true anywhere:

- the **loader** records `hold` for a clip, and reports a repair only when the
  document actually *named* a different move — `DEFAULT_BG_MOTION` is the
  loader's own answer to a question the document never asked, and reporting it
  back as a correction would put a line in every clip beat's report;
- the **caster** emits `hold`, so a cast document still loads with zero repairs;
- an **edit** asking for a move over a clip is refused *by name*, in
  `critique.apply`, alongside the existing checks on `motion` and `fit`. The
  loader would rewrite it either way, but `job.edit` re-serialises what it
  loaded, so the correction would vanish and the edit would report
  `motion -> pan_left` as applied over footage that holds still;
- the **move grid** refuses rather than rendering five tiles of the same footage,
  and the loupe disables both the dropdown and the button with the reason.

### A clip is a backdrop and never a foreground asset

Same pool, opposite answer, and it is the third pair like this in the lane after
"backdrops rotate, product shots do not" and "a clip is not a still". A clip
behind the type is what this phase built; a clip composited *over* the beat as a
product shot is a compositing question nobody has answered, so `_Pool.resolve`
refuses it by name and `_Wardrobe` keeps two pools per role.

### Both, never one: a clip travels with a poster frame

`Background` carries `clip` **and** `image` when the backdrop moves. The poster
is not a fallback — it is what every surface that legitimately wants a *picture*
reads: `palette.from_image` sampling the colour the type harmonises to, the
linter measuring contrast against the ground, a thumbnail. Making those ask a
decoder for a frame would put a video codec behind a colour lookup. It is taken
once per load at 480px on the long edge, and the renderer is the only thing that
ever touches the decoder.

### The file handle is part of the design

A decoder holds an open container, and on Windows that locks the client's asset.
Every gate in this suite builds a kit and deletes it in a `finally`, so a decoder
left open turns into a permission error attributed to whatever ran next.
`Timeline.release()` closes every instance's decoder, `Job._replace` calls it on
the timeline an edit supersedes, and `preview.option_clip` calls it on the
throwaway document each tile loads.

---

## Match-move in production — `brand/mark.py`

✅ Built 2026-08-27. The tracking has held to ~1px against ground truth since
Phase 1b and `ingest.probe_target` has recorded targets since Phase 3, and
neither of them ever put a mark in a video. That gap is the kind that closes on
paper: both ends were verified and the chain between them had never been run.

    {"mark": {"asset": "brand:logo_primary", "target": "van_side", "placement": "on"}}

Three names and nothing else, which is
[the contract](#the-model-facing-contract) this phase existed to make true. Four
things are derived and none of them is offered as a choice: the quad from the
tracked target, the motion model from the target's `kind`, the blend from its
`finish`, and the size and position from `placement`.

### One narrowing, and it removes a way to be wrong

The sketch wrote the clip into the object — `{"attach": …, "to": …, "clip":
"broll_02"}`. A beat has exactly one piece of footage, its backdrop, and a mark
tracked in a clip that is not the one on screen is a mark composited onto a plate
it was never measured against. So the clip is the beat's own backdrop and the
document does not name it twice. Same class of change as `canvas` becoming
`ratio`: strictly narrower, and what it removes is a disagreement rather than a
capability.

### Two files per clip, and which is which is the whole storage design

A **target is authored** — somebody drew a box and said what it is — so it is a
sidecar beside the clip: `kitchen.mp4` gets `kitchen.mp4.targets.json`, exactly
as an F5 reference wav gets its `.txt` in the Studio lane. Move the clip and the
targets go with it. Putting the list in `brand.json` would be the second source
of truth [that manifest already refuses](#the-brandkit--brandkitpy), one level
down.

A **track is derived** — hundreds of quads nobody typed — so it is a cache in
`.tracks/` beside the footage, keyed by what it was computed from: the clip's
size and mtime, the box, the kind, the range. Delete it and it comes back;
re-encode the plate and the key stops matching.

The **verdict travels in the sidecar**, not in the cache, and that is what makes
the linter able to say "this target was rejected" on every keystroke. Tagging is
when the tracking happens; everything afterwards reads what tagging wrote.

Quads are stored as **fractions of the source frame**, never pixels. The tracker
reads a downscaled copy, the renderer decodes at a preview size and again at
full size, and the same four numbers describe the same region in all three — the
units [the layout-parity check](#what-a-preview-is-not) already argues for, one
layer down. `ingest.TargetRecord` grew a `frame_size` in this phase because
until now nothing recorded which pixels its boxes were measured in, which is a
box list that cannot be interpreted.

### The three questions, answered

**1. Which frame does the mark sit on? The one the decoder drew, not the one the
clock asked for.** `round(t * fps)` and the decoder's own answer agree almost
always, which is the problem: they part near a frame boundary, and a mark one
frame ahead of the surface slides visibly on exactly the fast motion match-move
exists for. `clip.Decoder.shown_time` is the presentation time of the frame that
was actually returned, and it is what the renderer indexes by.
`brand_mark_demo` measures this by asking which ground-truth frame the *rendered*
mark is nearest to, which is the check nothing else in the suite would fail.

**2. How is a mark placed on a surface? In the surface's own plane.**
`tracking.badge_quad` builds a placement from the quad's mean edge vectors, which
is a parallelogram — correct for a subject under a similarity transform, and on a
surface turning away from camera it produces a mark that is in the right place
and visibly not on the wall. `mark.place` maps a logo-shaped rectangle through
the same homography the surface has, so it leans the way the surface leans and by
less, because it spans the middle of the plane rather than all of it. Measured:
surface taper 2.10, mark 1.57, a parallelogram 1.00.

**3. What does it cost? Twelve milliseconds a frame — after the answer changed.**
The first version handed the whole frame to `tracking.composite`, which is right
for the spike, where the frame *was* the plate: it warps to the size it is
given, feathers that entire alpha channel and draws grain over all of it. At
1080×1920 that was **287ms a frame** on top of a clip beat that costs 92ms to
draw — the mark cost three times the video. Cropping to the mark's own bounding
box first makes the cost proportional to the mark and changes no arithmetic;
measured at **+12 to +25ms**, depending on how much of the frame the mark
covers. It is worth recording as a shape rather than as a number: the compositor
was verified on a full-frame case and reused unchanged on a
five-percent-of-the-frame one.

### The one number in the document, and whose it is

`offset` and `scale` are a **drift correction**: a track can hold to a pixel and
still be pinned to the wrong part of the thing it holds, and no amount of
vocabulary fixes that — it needs somebody looking at the frame saying "down a
bit". They are in target widths rather than pixels, so the same correction reads
the same at every ratio, and they are bounded so a stuck arrow key cannot walk a
mark out of the shot.

They are an **operator's field, not a model's**, which the lane already has a
precedent for in `locked`. `author.suggest_revision` strips both and says so; a
model may still propose a mark, because a mark is three names. The loupe renders
a *draft* nudge through `preview.draft_timeline` — a deep copy, applying
nothing, the same rule [the option grids](#an-option-grid-is-a-dropdown-that-shows-its-answers)
follow — because a correction whose value can only be seen has to be seeable
before it is committed.

### Refused in `critique.apply`, not in the loader

A mark on a beat with no footage under it is refused **by name, on the edit
path**, alongside the existing checks on `motion` and `fit`, and for the identical
reason: `job.edit` saves `to_dict(from_dict(revised))`, so a correction the
loader makes is gone by the time anything reads the document while the edit still
reports success. Swapping a beat's plate **drops its mark and says so**, because
the target was measured in the plate that just left — it is the one place an edit
removes something nobody named, and the alternative is a beat carrying a mark
that cannot draw and no line saying why.

### What it does not do, on purpose

**The caster never places a mark.** Every other asset decision is
[the caster's derivation](#the-cast-sheet), and this one is not: a mark on a
client's footage is a deliberate creative act, and auto-placing a logo on
whatever surface happened to be tagged is precisely the kind of thing that looks
deliberate and is not. A mark is attached in the loupe, or by a model proposing
one, and both go through the one apply path.

~~**A box cannot be drawn in the browser yet.**~~ **It can, as of Phase 7b** —
see [Tagging in the browser](#tagging-in-the-browser--phase-7b) below.

**A mark cannot be a clip.** Same answer as a foreground asset, and the same
reason: a moving thing composited over a beat is a compositing question nobody
has answered. `_Pool.resolve` refuses it before this code is reached.

### Tagging in the browser — Phase 7b

✅ Built 2026-09-24. Phase 7 tagged through an endpoint and a script: somebody
who already knew the box typed four fractions. **Tag a region…** in the loupe's
mark section (on any beat whose backdrop is a clip) opens a panel where a person
scrubs to a frame, drags a box, names it, says surface or subject, presses
**Track it**, and sees the verdict and a strip of the solved track across the
clip. The target is in the mark picker the moment the panel closes.

Three pieces were added, and each one is the renderer's own arithmetic rather
than a second copy of it:

| Piece | What it is | Why it is shaped that way |
|---|---|---|
| `mark.still()` + `GET …/clips/{asset}/frame.jpg?frame=N` | A frame to draw on, and in `X-Frame` **the frame the decoder drew** | The tag's `start` is that header, not the slider. `round(t * fps)` and `Decoder.shown_time` part near a frame boundary — the trap Phase 7 recorded for rendering, arriving here through the UI |
| `mark.track_strip()` + `GET …/targets/{id}/track.jpg` | Six frames across the track with the solved quad outlined | The verdict cannot say "it tracked the wrong thing" — a confident fit to the wrong surface stays convex. Quads are looked up by the *shown* frame, as the renderer does, so the strip cannot look right while a render is a frame out. A rejected tag gets a strip too: it is the explanation of the rejection |
| `mark.check_target_id()`, inside `mark.tag()` | Target names normalised for case and space, anything else refused by name | A name a person typed now reaches documents and cache file names; `van side` could be `van_side` or `van-side`, so the tagger says which. In `tag()` rather than the router so a script gets the same refusal |

The kit detail now carries `fps` and `frames` for each clip, because the
scrubber moves in frames: a tag is recorded against a frame index, and a
seconds slider would ask for frames that do not exist.

**The box is fractions of the picture.** The drawing stage is sized by the still
itself once it arrives, so the box's fractions are fractions of the image and
the size it is shown at never reaches a tag — the same units argument
`Target.box` already makes against the three sizes a clip is decoded at.

**The panel is a sibling of the loupe, not a child.** Nested inside the loupe's
backdrop, a click on the tagger's backdrop bubbled up and would have closed the
loupe too, and Escape is the tagger's while it is open.

**What it does not do.** It does not tag stills (a mark needs something moving),
and it does not track live as the box is dragged — a track is 90-180 decoded
frames and the verdict is worth the second it takes. It does not offer a
"subject" preview any different from a surface one; the strip shows whichever
motion model the kind chose.

---

## The generation workspace — `brand/gallery.py`

✅ Built 2026-08-22, requested 2026-08-20. Phase 5 built a **form-first** editor:
the brief maps a format's roles to fields, and the light table is a report you
act on. It works and it is honest, but it reads like filling in a form. Two parts
of a different shape were asked for, and both are now in front of it:

- **Asset-forward workspace.** The client's kit is a rail down the left, always
  visible, dragged onto beats — rather than a `<select>` inside the loupe, which
  made the assets feel like a setting rather than the material.
- **Prompt-first, results-gallery.** One brief becomes four finished candidates;
  reroll became *"generate four options"* rather than *"reroll this one in
  place"*.

**The constraint was the whole difficulty, and it is what half the gate checks:**
full customisation stays. `brand_workspace_demo.py` asserts that the editor
underneath still refuses what it refused — a locked beat by one code path, an
unknown key by name, the vocabulary intact — because the way this goes wrong is
not a crash, it is a prompt-first layer quietly becoming the only tool. The
workspace is a second *face* on the same job rather than a fourth step: both
read the same document, both write through the same endpoints, and moving
between them costs nothing.

### A gallery is the reroll, shown N-up

That is the whole implementation. Every candidate is `cast(sheet, variant=n,
keep=<locked>)` — the same call `reroll()` makes — so a candidate inherits every
guarantee the reroll already had, and locked beats come back identical across the
whole set. "Lock the hook, show me four endings" is not a feature anybody added;
it falls out.

**Candidate 0 is the document you already have**, edits included, rather than a
re-cast at the current variant. A hand-edited document cannot be reproduced by
casting, so re-casting it would show a stand-in for what is on screen — and
choosing is comparing, so the incumbent has to be in the line-up.

**Adopting is the only apply.** Generating writes candidates under
`gallery/<variant>/` and leaves `timeline.json` untouched, the same rule the
option grids follow one level in. Adopting the current candidate is a no-op
rather than an error, because "keep what I have" is an answer.

### The three questions, answered — two of them differently than expected

**1. Where does a dragged asset land? Neither of the two answers on the table.**
The question assumed this was a format-layer decision: refuse the drop, or give
formats a per-beat asset slot. It is neither, because the format is not the thing
that knows. A format declares which *roles* exist; whether the picture appears is
the **template's** business — every template draws a backdrop, exactly one draws
a product (`product_callout`) and one a logo (`logo_sting`), and the other eight
ignore whatever they are handed.

Silently, until this phase. A `stat_card` given a product loaded with zero
repairs, lint clean, rendered at the right size for the right length, and never
showed it — the empty-slot failure arriving through the assets door, and just as
invisible, because an element that is never drawn cannot overflow, collide or
fail contrast. It stayed theoretical while assets were placed only by the caster
and became reachable the moment one could be dropped.

So three things changed together, and they have to agree or a drop is accepted by
one and dropped by another: `templates.CATALOG` gained an **`assets`** key (the
`needs` of pictures), `lint.check_timeline` reports an attached asset the
template will not draw, and **`assets` joined the edit vocabulary** so a drop is
an ordinary edit through the one apply path — with the locked-beat refusal that
comes with it. The UI reads the same catalog: a b-roll plate is a backdrop
anywhere, a product or a logo lands where it is drawn, and anywhere else the
target says `needs Logo sting` and the drop costs no request.

**2. What does a gallery of N cost? Much less than the estimate.** Measured on a
seven-beat, sixteen-second spot:

| | cost |
|---|---|
| four casts | 0.73s (0.18s each) |
| four contact sheets at preview size | 1.3s (46ms a frame, 28 frames) |
| four contact sheets at option size | 0.83s (30ms a frame) |
| **one preview clip of the whole video** | **4.0s** |
| four preview clips | 15.8s |
| four clips at the option profile | 10.8s |

The note written when this phase was requested guessed that rendering four
videos to choose between was out of reach "at 0.3× realtime" — that figure is for
a *full* render, and a preview is 7.6× cheaper. Sixteen seconds for four is not
out of reach at all. It is still not what a generate should spend, so the shipped
answer is **contact sheets up front, a clip on demand**: a generate answers in
about two seconds, and playing a candidate costs four the first time and nothing
after. A generate that took twenty seconds is a generate nobody presses twice.

**3. Does the prompt drive more than the copy? Yes — and it stayed one call.**
Leaving the format to `write_brief` looked like it needed a third model call,
which this lane records that it will not make. It does not: choosing a format is
not a new *kind* of decision, it is the brief with one more thing left open, so
the picker's empty option asks the same call to name a structure and write for
it. What made that affordable was factoring the prompt the other way round —
the copy shapes are shown **once, by template id**, and each format is a few
lines of roles. One format's prompt is 2.7KB; three formats' is 4.4KB, and ten
would add about two more, because the shapes do not grow with the library.

It arrives as a **suggestion**: `sheet["format"]` fills the picker in and the
reason sits under it, exactly as the note asked. An unknown format id falls back
to the first one *with a note* rather than raising — the copy in the same reply
is usually fine, and throwing away a written brief over a mistyped structure name
is the trade `_unwrap` already refused to make on the other axis.

### What it does not do, on purpose

**Four candidates of one brief differ by photography, not by structure.** That is
exactly what a reroll is allowed to change — the copy and the beat count come
from the sheet and the format — and it is worth stating because four tiles that
differ only in which plate sits behind each beat *look* like four of the same
thing. `gallery.differences()` names it per tile ("3 beat(s) on a different
plate: hook, contrast, verdict"), and a tile with nothing to say says that too,
with the reason: a kit with one plate and no tied templates leaves a reroll
nothing to turn.

Casting the same copy into a *different format* would give real structural
variety and is not possible: copy is keyed by role id, and role ids differ
between formats, so it would arrive as a document of empty beats. The honest path
to structural variety is Phase 9 — more formats, and the format suggestion above
picking between them.

---

## The format library, and saving into it — `brand/formats.py`

✅ Built, Phase 9. Two halves that only pay off together: **eleven structures
instead of three**, and a way to make the twelfth without an engineer.

The workspace is what makes the count matter. Four candidates of one format
differ by photography — that is exactly what a reroll is allowed to change — and
`gallery.differences()` says so per tile because four tiles that differ only in
which plate sits behind each beat *look* like four of the same thing. Four
candidates across four *formats* differ by structure, and casting the same copy
into a different format is
[not possible](#what-it-does-not-do-on-purpose) — copy is keyed by role id and
role ids differ between formats. So structural variety is the library plus
`write_brief` choosing from it, and that is the shape Phase 9 delivers.

### The eleven

| Format | Shape | Reach for it when |
|---|---|---|
| `problem-proof-offer` | hook, problem, proof ×1-3, offer, signoff | The workhorse. |
| `three-reasons` | hook, reason ×2-5, recap, signoff | A listicle. |
| `before-after` | hook, contrast ×1-2, verdict, credit, signoff | The comparison carries it. |
| `testimonial-wall` | hook, voice ×2-4, tally, offer, signoff | Other people's words are the argument. |
| `founder-note` | hook, who, story ×1-3, promise, offer, signoff | One person explains why the thing exists. |
| `objection-handler` | hook, objection ×1-2, answer ×1-3, proof, offer, signoff | Say what they are already thinking. |
| `spec-sheet` | hook, spec ×2-4, shot ×1-2, price, signoff | The numbers are the pitch. |
| `offer-first` | offer, why ×1-3, proof, recap, signoff | The deal is the news. |
| `how-its-made` | hook, step ×2-5, payoff, credit, signoff | Process as proof. |
| `countdown` | hook, list, entry ×1-4, winner, signoff | The list up front, then each entry. |
| `quick-tip` | hook, tip ×1-2, aside, signoff | Top of funnel: no product, no price. |

Two of them are there for reasons worth writing down. **`offer-first` inverts the
shedding rule** — everything after the price is justification, so a cutdown loses
the argument and keeps the offer, which is the opposite of every other format
here and precisely why formats are
[written front-loaded](#elastic-means-two-axes-and-shedding-is-the-interesting-one).
**`quick-tip` is the only two-beat spine**, which makes it the only structure that
survives a ten-second cut with its point intact; every other format's floor is
four or five required beats.

The prompt cost of the growth is the thing that was checked before the files were
written, because it is the one that would have made "ten formats" the wrong
answer. `_choose_system` shows the copy shapes **once, by template id**, and each
format is a few lines of roles — one format's prompt is 2.7KB, three formats' was
4.4KB, and eleven is about 7KB. The shapes do not grow with the library.

### Save-as-format is a derivation, and the design is what does not travel

`formats.from_timeline(doc, slug=, kit=)`. The document goes in; a structure
comes out; the client stays behind.

| Travels | Derived from | Stays with the video |
|---|---|---|
| Role ids, in order | Beat ids with `_N` stripped | The copy |
| Candidate templates | Which templates the role's beats used | Asset references |
| Repeat range | How many beats the role produced | The ratio, the accent, the fps |
| Weight | The role's mean duration over the document's | Absolute start/end times |
| `bg` / `fg` pools | What kit role each attached asset came from | Marks, and locks |
| `transition_out` | What the role's beats cut out on | The audio |

The kit is the one input the document cannot supply. `brand:kitchen` says nothing
about what `kitchen` *is*, and only the kit knows whether it is a b-roll plate, a
product shot or footage — the same asymmetry `critique.apply` takes a `clips=`
set for. Without a kit every backdrop is recorded as b-roll and a note says so,
because a format derived from a client whose kit has since been deleted is still
worth having.

**Nothing is invented.** A single-beat role comes back as `min: 1, max: 1` and no
role comes back optional, because a document records what happened and never what
could have been left out. The derivation says this out loud in a note, and that
note is the whole hand-editing brief: widening a repeat and marking the roles a
cutdown may lose are the two edits that turn a record of one video into a format.
That is the hour Tier 1 budgets for, and guessing at it would produce a format
whose elasticity nobody chose.

### Three derivations that are wrong in ways that look right

Each of these renders, exits 0 and produces a plausible video, which is why each
one has its own case in the gate.

**A move only travels when the document could say it was chosen**, and there is
exactly one arrangement in which it can. A clip's move is `timeline.CLIP_MOTION`
— [derived rather than chosen](#does-a-moving-backdrop-take-a-move-no-it-is-derived) —
so footage never votes; recording it would freeze a role that gets a *still* next
time, locked off for a reason nobody picked in a video nobody has cast yet. But
one *still* says nothing either, and that is the half that had to be found by
looking at real output: `cast._Wardrobe` rotates `MOTION_CYCLE` for any role that
does not name a move, so a single-beat role always shows exactly one, whether
somebody chose it or the rotation landed there. Recording it makes an arbitrary
pick structural and takes away the last thing a reroll had left to turn on that
beat — the failure `_eligible`'s "nothing here is a reroll's to change" note
exists to warn about, manufactured silently.

The rotation is also the signal that resolves it. Consecutive beats of one role
get *different* moves by construction, so a **repeat whose beats all share one
move** can only have been pinned. That travels. Everything else rotates, and the
derivation names the single-backdrop roles in one note so an operator can put a
move back if it was deliberate.

**A foreground no candidate template draws must be dropped by name.** Only
`product_callout` draws a product and only `logo_sting` a logo. A role declaring
`fg: product` whose templates draw neither attaches a picture to every beat it
ever produces and shows none of them — [the invisible-asset failure](#the-three-questions-answered--two-of-them-differently-than-expected)
from Phase 10, manufactured once and then inherited by every video cast from that
format. The derivation reads `templates.draws()`, the same list the linter and
`critique.apply` read, because a fourth copy of it is how a drop gets accepted by
one and dropped by another.

**A role that comes back after another one cannot be two roles with one id.**
`from_dict` raises on a duplicate role id — the beat ids would collide and land
one role's copy on the other — and beat ids like `hook, proof_1, offer, proof_2`
are reachable by renaming a beat in the loupe. Runs are grouped
**consecutively** and a re-appearance is suffixed (`proof`, `proof-b`) with a
note, which is what the document actually showed: two positions, not one role
that teleports.

### Rejected: reconstructing the sheet and re-casting it

The obvious implementation is to recover the cast sheet from the document and
declare the format to be whatever `cast()` was working from. It is wrong for the
same reason [a gallery candidate that is the current document must be the
document](#traps-from-the-workspace-phase-10): a hand-edited document cannot be
reproduced by `cast()`, so the saved format would be the format the operator
*started* from rather than the one they built. Every hand edit — a switched
template, a nudged length — would be silently absent from the thing whose entire
purpose is to preserve them. The gate checks exactly this: switch a beat's
template and nudge its length, re-derive, and both have to be in the role.

### Rejected: a "save" that copies the document

Storing the timeline and casting new copy into it would preserve everything
perfectly and be useless: the durations are absolute, the assets are one client's,
and the beat count is one brief's. Weights, pools and repeat ranges are the
lossy step, and losing exactly those three things is what makes the result a
format rather than a video with the words swapped.

### What it does not do, on purpose

**Saving does not change the job.** It is the one mutating call in the lane that
answers with something other than the whole job state, because the document is
untouched — the response is the derivation, and there is nothing for a UI to
re-render.

**A format is never replaced without being asked.** The shipped structures live in
`assets/formats/` alongside anything an operator saves, and "save as" is one
keystroke from replacing the workhorse every other job casts against. The panel
says a name is taken and turns Save into Replace; `formats.save` refuses without
`overwrite=True` regardless of who is calling.

**There is no delete, and no editing a saved format in the app.** A format is a
file; the operator has a file manager and a text editor, and the notes the
derivation returns are written to be read next to the JSON. An in-app format
editor is a second authoring surface for something one file already expresses,
and it would have to grow a validation story that `from_dict` already has.

---

## Reference extraction — `brand/extract.py`

✅ Built, Phase 8. The library's third door. Somebody drops a reel whose
*structure* is worth borrowing; every cut is measured to the frame, the shots are
grouped into beats a template can hold, the file is deleted, and what is left is
a contact sheet and one row per beat for a person — or a vision model, then a
person — to label. The labelled reading becomes a format through
`formats.from_timeline`, the same derivation save-as-format uses, so weights,
repeat ranges, pools, transitions and every note are derived in one place.
Their footage, their audio and their words stay behind. Only the shape travels.

### Measure what can be measured; ask only about what cannot

| Measured, in numpy | Read by a vision model (`author.read_reference`) |
|---|---|
| Where every boundary lands, to the frame | What *job* each beat does — hook, proof, offer |
| All eight transitions, a whip's direction included | Which of the ten drawings it is closest to |
| How long each beat holds; the hook's length | What fills the frame behind: footage, the product, a flat card |
| Shots grouped into holdable beats; long shots split | Whether the product or a logo sits on top; where running captions sit |

A model asked for cut times answers with round numbers that look right, and a
format paced from them is a plausible video of the wrong rhythm. So the model is
**told** the times and never asked for one: it sees a contact sheet of beats
that were already measured, and it cannot add, drop, merge or retime a beat.
Its reply is rebuilt through `extract.filter_labels` — the same function an
operator's edits go through — so a label the panel would refuse is refused for
the model by the same line.

### The measure, and what each part of it is for

Every frame is decoded at 64px. Each frame's change from the last is the larger
of a pixel difference (catches a cut between two shots with the same colours)
and a histogram earth mover's distance (untroubled by motion; slides smoothly
through a fade, where an L1 histogram distance jumps every frame). Then, in
order of confidence:

1. **Dips** — short runs of near-black or near-white with content either side,
   fade ramps included. First, because a hard-edged dip is two spikes a cut
   detector would call two cuts around a tiny black shot.
2. **Clean cuts** — a one-frame spike above compression noise, 3x the quieter
   side of it and 1.5x the louder, over at least 40% of the frame.
3. **Runs** — consecutive changing frames, trimmed to their core. A run that
   changes most of the frame and whose middle is the average of its ends is a
   **fade**; a short one whose middle frames are part of one picture beside part
   of the other is a **whip or push**, the direction tested against all four; a
   short one that is neither is a **cut**; a long one is a camera move and is
   the shot's own business.
4. **Shouldered cuts** — spikes with change on both sides that no run claimed.

Three decisions in there that were measured into place rather than chosen:

- **The quieter side decides a cut.** The first version demanded 3x both
  neighbours and missed the cut into a shot with a bar whipping across it. One
  side of a cut is often a shot that moves hard; the other side is what says
  this frame is a switch.
- **Coverage is what separates a transition from something inside a shot.** A
  template's type fading in passes the blend test perfectly — it *is* a blend —
  but changes a third of the frame. Measured in this lane's own render: type
  fading in 0.33, a dissolve 0.78, a whip 0.88, a push 0.79.
- **A boundary whose kind cannot be read is a cut, never nothing.** Dropping a
  boundary merges two beats, which loses a whole beat of the reference's
  structure; misnaming it costs one transition.

### It was a 30fps detector without saying so

Found by opening the panel and dropping in a preview, which is exactly what an
operator would do. The same nine-beat video that measured perfectly at 30fps read
as seven beats at the preview profile's 15fps: at 15fps a whip is three frames
and its middle frame passed as a cut, phase correlation read a whip as a
diagonal, a dissolve's eased middle was two frames and under the minimum run,
and the incoming beat's entry animation stretched a push past the length a move
may have. Four fixes, each now pinned by the gate at both frame rates:
direction is **tested** by split-matching rather than tracked (it does not care
how many frames a move took), runs are trimmed to their **core** before they are
judged, two frames are enough to be a run, and spikes with change on both sides
wait until runs have had the chance to read them.

### A shot is not a beat

Reels cut every 0.4s; a beat here is a unit of copy and cannot be shorter than
`MIN_BEAT_SECONDS`. Consecutive short shots are **grouped** greedily from the
front (a short shot before a long one folds backwards into the previous beat),
and a shot longer than `MAX_BEAT_SECONDS` is **split** evenly — a talking-head
reel changes its text over one continuous shot, which nothing looking at pixel
differences can see. Both are notes. Every beat therefore lands inside the
window `pace()` can reproduce.

**A role has one weight**, so a repeat paces its beats evenly — a reference whose
three proof beats held 1.6s, 3.4s and 2.5s gets the mean for each. The role's
*share of the runtime* survives, which is what the gate checks; the unevenness
inside it does not, and a note says so whenever the beats differed by more than
30%, with the edit that would keep it (split the role in the file).

### Why a third model call, when this lane said there would not be one

`author.py` said "there is no third function", and the reason it gave was the
whole architecture: *the model writes a score and the renderer plays it*.
`read_reference` writes neither a score nor any part of one. It labels beats
that were measured, for a *format* a person tidies and saves — the ingest edge
the architecture table always called agentic. It cannot touch a time, a beat
count or a document, and its reply goes through the operator's filter. The rule's
reason still holds; its wording described the only calls that existed.

It needs a different model. The text models reject an image part outright
(`content must be a string`), so `config.GROQ_VISION_MODEL`
(`qwen/qwen3.8-27b` by default) is called through `groq_service.vision` with no
fallback — a text model cannot stand in for eyes. On the on-demand tier it is
capped at **1000 output tokens a minute**, enforced against the *requested*
ceiling, so `GROQ_VISION_MAX_TOKENS` is 900 and the reply format is compact.
One read a minute is the practical rate.

### Nothing of theirs is kept, and nothing of theirs travels

- **The upload is deleted** once the reading and the keyframes are written —
  on failure too. It is spooled into `outputs/_references/_incoming/`, not a
  system temp folder, so a failed measure cannot leave somebody else's footage
  somewhere nobody looks.
- **What stays** is one keyframe per beat and the contact sheet, local working
  state under `outputs/_references/<id>/` that never enters a format.
- **A role name is the only free text that reaches the file**, so it is cut to
  two words and sixteen characters with a note: a model asked to name the job of
  a beat that says "your coffee is stale" will sometimes answer
  `your-coffee-is-stale`. The model's own one-line reading of the structure is a
  note, never a field. Keys that carry words (`text`, `copy`, `quote`…) are
  refused by name, with a note saying why.
- **The description is factual** — beat count, length, first cut — and says to
  edit it. A description drafted by a model looking at their video is the
  easiest place for their words to arrive.

### Rejected: fetching the reel from a pasted URL

"Paste a Reel" was the phrasing when this was planned. A URL means a platform
downloader, a login wall, a dependency that breaks whenever the platform
changes, and — the one that decides it — a server fetching somebody else's video
on its own initiative. The operator saving the file is the moment the question
"may I look at this" is theirs to answer. So the door is a file drop.

### Rejected: letting the model group shots into beats

It can see the frames, so it could say "shots 3-6 are one list". But grouping
decides durations, and durations are the one thing this design keeps away from
a model — a grouping it gets slightly wrong is a format with the wrong rhythm and
nothing to report it. Measured grouping plus a model that labels is the narrower
surface, and an operator who disagrees relabels two beats with one role.

### Rejected: reading the words on screen

OCR would make the model's labels better — a big number is a stat card whatever
it looks like. It would also put their copy one step from the file, and the
whole claim of this phase is that it never gets there. The shape of a beat is
readable from the picture; that is enough.

### What it does not do, on purpose

**It does not cast.** A saved reference is a format in the picker; the brief is
written next, by a person or `write_brief`, like any other format.

**It does not read camera moves.** A role's backdrop move is the caster's
rotation unless a role pins one, and one reference is not the evidence of a
pinned move that a repeat is (see
[the three derivations](#three-derivations-that-are-wrong-in-ways-that-look-right)).

**It does not mark anything optional.** Like save-as-format it records what one
video did; `min: 0` and a wider `max` are the operator's edits in the file, and
the `structure` note says so.

---

## Trend packs — `brand/packs.py`

✅ Built, Phase 11. The fourth layer, and the last of this document's original
four to exist. A pack is a folder:

```
backend/assets/packs/<slug>/
    pack.json
    audio/     hook.mp3            (optional — a sound bed)
```

A folder for the kit's reason (it can hold assets), and valid with only
`pack.json` in it. Three ship: `snap-cut` (every second cut whips, soft cuts go
hard, stills pan), `quiet-luxury` (every cut a dissolve or a dip, stills only
push and pull) and `raw-ugc` (hard cuts only, stills drift like a hand-held
phone). None ships a bed: a sound belongs in `audio/`, and only the operator can
say it is licensed.

```json
{"label": "Snap cut", "description": "When to reach for it.",
 "transitions": {"cut": ["cut", "whip_left", "cut", "whip_right"], "fade": "whip_left", "*": "push_up"},
 "motions": ["pan_left", "pan_right", "push_in"],
 "captions": "middle", "bed": "hook", "duck": true,
 "copy": ["Hook lines are lowercase and blunt, like a text message."],
 "rights_confirmed": false, "ip": false}
```

### What a pack owns, and why that is all

| Key | Overrides | |
|---|---|---|
| `transitions` | the format's cut out of each role | a map from the format's transition (or `*`) to a **rotation**, so "every second cut whips" is expressible |
| `motions` | `cast.MOTION_CYCLE` | only for roles that leave the move open; a format that **pins** a move keeps it |
| `captions` | the format's band | the sheet's band still wins |
| `bed` + `duck` | nothing (formats have no audio) | written into the document as `pack:<name>` |
| `copy` | nothing: it is guidance to the brief writer | stated *after* the brand's do-nots, so the brand wins a collision |
| `rights_confirmed`, `ip` | nothing: they are checked | see below |

**Not a pack's:** colour, type, a template, a beat, a duration. Colour is sampled
per beat from the client's assets, and a pack carrying one would dress every
client in the same accent. That is the leak `brand_format_demo` searches a
derived format for, arriving through the skin. Anything that decides *what
appears* is a format's or a template's. A sprite is a drawing primitive, which is
Tier 2.

**A pack overrides a format; a sheet overrides a pack.** Precedence goes by how
close the decision sits to the job. The one exception is a move the format
*pinned*: that is a structural claim, and the caster already gave a pinned move
standing over its own rotation.

**Everything in a pack is a repair, never an error.** An unknown transition, an
unknown move, a band that does not exist, a missing bed file: each is a note by
name, and the rest of the pack applies. An unknown pack named in a *sheet* is a
note too, and the document is cast without one. The same pack picked from the
light table's list is refused, because a pick that silently did nothing is a
control that lies. A move rotation of one is refused as a rotation (the caster
keeps its own): pairing a plate with a move is how a repeated plate comes back
framed differently, and a rotation of one cannot do that.

### Rights

§ Risks named both of these before anything was built. A bed carries its own
affirmation, `rights_confirmed`, default false, and an unconfirmed bed that the
document actually plays is a lint **error**. Trending audio is usually licensed
for in-platform use, not for a delivered file. The answer the risk section gives
still stands, and it is why no shipped pack has a bed: deliver the clean mix and
add the sound in-app. `ip: true` is a **warning**, because it is a question for
the client's legal team that this lane cannot answer.

### Restyle is a reroll that holds the variant

Switching an existing video to another pack writes the pack into the sheet and
re-casts at the **current** variant with the locks spliced back. Template choice,
plate choice and pacing depend on the variant and the copy, not on the pack, so
they come back as they were and only the skin moves.
`brand_pack_demo.check_restyle` checks this beat by beat.

**Rejected: re-dressing the document in place.** A document has already
dissolved the format's cuts into the previous pack's, so re-mapping means
recovering each beat's role and the format's original cut, then re-running the
backdrop pairing by hand. That is a second copy of the caster's rules. Going
through the caster costs what a reroll costs: an unlocked hand edit is
re-derived. The response names those beats and the UI confirms first, exactly as
a reroll does.

### What a pack found about the caster

Casting every pack against every format caught a lockstep the four-move default
had hidden. The wardrobe paired **plate** with move so that a repeated plate comes
back framed differently, but two *different* plates under the same template and
the same move frame alike too, because a 70% scrim flattens most of what tells
plates apart. A two-move rotation against a role that alternates two templates
wraps in step, and `how-its-made` came back with two identical stat cards. The
wardrobe now also avoids a repeated (template, move) pair when the rotation
allows it.

The same run showed the limit of that fix. A rotation of **centred** moves only
(`hold`, `push_in`) separates two beats by a few percent of zoom, which is not a
difference a viewer, or the duplicate check, can see. That is why `raw-ugc`
drifts sideways. `quiet-luxury` is centred-only and passes on every format
today; a new centred-only pack is the first place to look if a duplicate appears.

### What it does not do, on purpose

- **No pack option grid.** Previewing a video in four packs is four preview
  renders (~4s each). Restyling is one click and the preview is one more; whether
  operators want the grid is worth watching before building it.
- **No pack-level voice.** The voice is the brand's (`brand.json`), not the
  trend's. A trend that changes who is speaking is a different ad.

---

## Narration — `brand/voice.py`

✅ Built, Phase 12. Each beat may carry `say`, the line spoken over it, and the
document names a `voice` from `config.ORPHEUS_VOICES`. It falls back to the
kit's `brand.json` `voice` and then to the lane's default.

### Per beat, not per video

Studio voices a whole script and force-aligns it to find where each word landed.
Here the beat already knows where its words go, so nothing needs finding:

- **No alignment, no GPU.** Orpheus is an API and WhisperX never runs, so the
  claim in [This version needs no GPU](#this-version-needs-no-gpu) still holds.
- **One edit costs one line.** Lines are cached under
  `outputs/<job>/voice/<sha1(voice, text)>.wav`. Re-voicing is free for every
  line nobody touched, an undo finds the old file, and switching the voice and
  back costs nothing the second time.
- **The mix follows the edit.** Lines are **placed at render time** against each
  beat's start as it stands, never baked into a narration file when they are
  voiced. Nudge a beat after voicing and every later line moves with it. A baked
  file would bring back the `xfade` offset problem: one number per beat, each
  depending on every duration before it.

### Fitting: the narration sets the beat

**Voice lines** voices what is missing, then sets every *unlocked* beat that has a
line to `lead (0.25s) + line + tail (0.30s)`, never under 1.35s. The lead is half
the longest transition plus a breath, so a voice does not start while the last
picture is still dissolving away. A locked beat keeps its length, because a lock
is a claim about length, and is reported when its line outgrows it. A reroll, a
restyle or an adopt refits from the **cache only**: casting paces by weight and
knows nothing about lines, and refitting must never cost a call.

### What the linter says

| Finding | Severity | Why |
|---|---|---|
| A line not voiced yet | warning | the beat is silent until it is |
| A line spilling into the next beat | warning | audible, but over the wrong picture |
| A line running past the end of the video | **error** | the mux trims it, so those words are gone |
| An uploaded narration *and* per-beat lines | warning | the upload wins; two voices would talk over each other |

The old whole-track drift check still runs for an uploaded narration file.

### Where a line comes from

A line is copy, so it has every door copy has:

- a `say` key in a sheet's copy block, carried past slot filtering because nothing draws it;
- the brief writer, when asked (**Also write a spoken line for each beat**). The rule asks for 6–16 spoken words that may say more than the screen but never something different;
- the loupe's **Spoken line** box;
- a `say` key in the edit vocabulary, for a revision.

A reworded line costs no thumbnail. `say` is left out of the picture hash, since
it changes what a beat sounds like and not one pixel of it.

### Only config is shared with Studio

The Orpheus call is ten lines of its own rather than an import of `tts_service`,
which loads torch and F5-TTS at import. `voice.SYNTH` is the seam the gate
replaces with a deterministic stand-in.

### What it does not do, on purpose

- **No number expansion.** Studio's `text_service` turns "72%" into words for TTS
  and back again for captions. The brief rule asks for numbers written the way
  they are spoken, and Orpheus reads plain digits acceptably. Sharing Studio's
  service would break the lane's one-way dependency on `config`.
- **No captions yet.** See [Start here](#start-here--the-next-step).
- **No uploaded per-beat audio.** A whole uploaded narration still works as it
  always did, and it wins over lines.

---

## The Brand Studio — Phase 13 onward

✅ Phases 13 to 16 built. The proposal this follows, with the market
research and a mockup of every screen, is at
<https://claude.ai/artifact/Kao2D8H9oE1FQHQmw4yAci>. Decided with the user on
2026-09-24: the chrome stays **monochrome** and the colour comes from the
client's own assets; the sample brand is painted with **local SDXL**; Directions
vary **trend + templates** by default; build **13 → 16** in order, product-page
import later.

Why it exists: the lane opened on a long form, a brand kit was a folder you made
by hand, "copy a style" was a link under a dropdown, and four "options" cast with
no kit came back identical. That last one was not a bug — `gallery.build()` is
`cast(sheet, variant=n)` and a variant only turns the plate rotation and ties
between equally good templates, so with no plates there is nothing to turn — but
the screen looked like a broken app.

### Phase 13 — the studio shell, Brands, Videos, the sample brand

**The lane is pages now, not a wizard.** `BrandNav` replaces the three steps in
the app sidebar: Home, Videos, Brands, Copy a style, Write a brief, and — when a
video is open — its Directions, Editor and Export as a group. The brand switcher
sits at the top of the nav because every page reads it. `App.jsx` migrates an old
session's `brandStep` to a page.

**Home is the composer.** One prompt, and every parameter as a chip: format,
trend, ratio (as shapes), length, voice, spoken lines. **Make directions** calls
`author.write_brief` and casts the sheet it returns, then lands on the options —
the same two calls the brief form's AI button and Cast button make, so it is not
a second casting surface. With no AI key the same button opens the brief form
pre-filled. Start cards (copy a style, from a format, ride a trend, add assets),
recent videos and the brand's health sit around it.

**Brands is a file manager for a folder** (`kit.create / add_asset / move_asset /
remove_asset / update_manifest / health`). A kit is still a folder and an id is
still a filename; `kit.load()` cannot tell a kit built on the page from one
built in Explorer, and that is the property that keeps one source of truth.

- An upload with no role named is sorted by `ingest.suggest_role` (a wide cutout
  is a logo, a cutout a product, a photo b-roll) and footage always lands in
  b-roll. The role shows on the tile with a move control, because it is a guess.
- Ids come from filenames, normalised, and never overwrite: a second `tin.png`
  becomes `tin_2`. Replacing an asset three videos use would change those videos.
- A move keeps the id, so every `brand:<id>` reference survives, and a clip
  carries its `.targets.json` sidecar with it.
- Removal moves the file into the kit's `.trash/`, which the loader skips. A
  permanent delete from a page is one mis-click from a client's only packshot.
- `update_manifest` writes only the fields the page owns and keeps any other key
  in `brand.json` exactly as it was.
- `health()` turns what ingest already measured into a score and sentences — a
  weighted checklist (rights 25, b-roll 25, product 20, logo 15, tone 10, voice
  5) with partial credit for a partial pool. It measures nothing new.

**Videos lists every job** from `timeline.json` alone (`job.list_jobs`), with a
title derived from the first beat's copy and whichever thumbnail is already on
disk. **A job cast against an underscore kit is not listed**: the gates leave
their jobs in `outputs/` for their review pages, and there were over a hundred
of them burying the real videos. The brand switcher files `_demo_*` kits under
"Test kits" for the same reason and never picks one on its own.

**Voice samples** (`voice.sample`, `GET /voices`, `POST /voices/{voice}/sample`):
one clip per voice, voiced the first time somebody presses play and kept in
`outputs/_brand_voices/`, so the picker costs one call per voice per install.

**The sample brand** (`scripts/brand_sample_kit.py`) paints seven b-roll plates
and three product angles with Studio's own SDXL loader (about seven minutes on
the 3060 Ti), cuts the products out of their white seamless with a flood fill
from the border, draws two wordmarks with Pillow, and pushes one plate into a
six-second clip. It is marked `"sample": true` and scores 100. `assets/brands/*`
is gitignored, so it is built per install; `--no-gpu` draws placeholders, and
`--recut` redoes the cutouts from the kept raw renders without the GPU.

The Directions page, the editor and the export screen were the Phase 10, Phase 5
and Phase 6 surfaces, unchanged. Phases 14, 15 and 16 rebuilt all three.

### Phase 14 — Directions that differ

**Why four options came back identical.** A gallery was `cast(variant=n)` four
times, and a variant turns exactly two things: which plate is behind each beat,
and which of two *equally good* templates draws it. With no kit there are no
plates, and most copy fits exactly one template, so four variants were four
copies of one video. That was correct by every Phase 10 rule, and on screen it
looked like a broken button.

**A candidate is now a `Direction`** (`gallery.Direction`), a point on five axes
the person switches on and off:

| Axis | Turns | Holds still | Costs |
|---|---|---|---|
| Trend | the trend pack: cuts, moves over stills, band, bed | templates, plates | nothing |
| Templates | ties between templates that read the same copy | plates, pack | nothing |
| Backgrounds (`plates`) | which plate is behind each beat, and its move | templates, pack | nothing |
| Voice | who speaks the lines | everything else | nothing until voiced |
| Structure | the format, with the copy rewritten for it | the pack | one brief-writer call per format, cached |

Trend and Templates are on by default (decided 2026-09-24). **Vary subtle** is
Backgrounds alone and **Vary strong** is Trend + Templates. Both are presets over
the same axes, not new vocabulary. Varying from a card keeps that card second in
the line-up, beside its variations.

**`variant` was split in two.** `cast()` takes `ties=` beside `variant=`. Left as
None it follows `variant`, which is the reroll: both counters turn together.
A Direction sets them separately, because "new backgrounds, same drawings" needs
one counter to hold still while the other turns. The job stores `ties` in
`cast.json`. A job saved before the split has no `ties`, and it follows
`variant`, which is what that job was already doing.

**No two candidates are the same video.** Every cast is compared by
`gallery.fingerprint()` against the line-up so far. A repeat is dropped and the
next step is tried. Identity ignores labels: two documents that only *name*
different packs while wearing identical cuts are one video. It ignores the
voice when nobody speaks, and it reads a missing voice as the kit's default.
When the axes run out, the gallery comes back **short** and says which
switched-on axis could not vary, why, and which switched-off axis could. It
never pads the grid with a video already on screen. With no kit, Snap cut on a
`problem-proof-offer` whose cuts already match the pack's comes back as the
same video, and it is left out for that reason.

**What cannot vary is said before trying.** The probe cast reports `tied` (the
unlocked beats whose copy fits more than one template) and `plated` (the
unlocked beats wearing a kit plate). `available()` turns those into a reason
per axis, such as "this video has no brand kit, so there are no backdrops to
turn". The page greys that switch out and puts the reason in its tooltip.

**Adopting takes the sheet with the document.** A direction in another pack,
voice or structure was cast from a different sheet. The sheet is what the next
reroll re-casts, so adopting only the document means the first reroll quietly
puts the video back in its old pack. `adopt()` also writes the candidate's
`variant`, its `ties` and its cast notes.

**A candidate's folder is its document's hash** (`gallery.key_of`), never the
step that produced it. Candidates used to live in `gallery/<variant>/`, and a
variant is not a document: lock a beat, regenerate, and variant 3 is a
different video in the same folder. Its cached `preview.mp4` was then served
as the new video's clip, because the clip cache only asks whether the file
exists. A hash cannot go stale that way. A candidate that comes back in a
later generate finds its clip and contact sheet already on disk, which is what
makes a second hover instant.

**Two generates can be in flight at once**, typically a slow Structure one and
the click after it. Each used to sweep every folder outside its own line-up, so
the older one finishing last deleted the line-up on screen, and every button
answered "no candidate". Found by clicking in the app. A generate now sweeps
only folders written before it started, and the page paints only the answer to
its newest request. The endpoints take `{key}` now and refuse
anything that is not twelve hex characters, since the key becomes a path.

**Structure goes through the brief writer, not a new call.** A format decides
which roles exist, so copy written for one format cannot be cast into another.
`Job._restructure` sends the existing copy back through `author.write_brief`
as the brief, with an instruction to keep every fact and invent none. That is
the call Home already makes. The result is cached under
`gallery/_structures/`, keyed by the copy, the format and the pack, so toggling
the other axes costs no further calls. It proposes only: nothing is applied
until somebody adopts. Without an AI key the axis is off, with that reason.

**The page** (`Workspace.jsx`) has a row of axis switches, and the choice is
remembered per browser. Under it is a grid of cards. Each card shows the first
beat large, and **hovering it plays the candidate**: the preview renders on the
first hover (about four seconds) and is kept. A 280ms delay stops a mouse
crossing the grid from starting four renders. The rest of the card is a strip
of the other beats (still drop targets for the asset rail), the cuts written
out as words because a still cannot show a cut, chips naming what differs from
the current video, and **Use this / Subtle / Strong**. A short line-up shows
its reasons and a **Vary ⟨axis⟩** button for each axis that could help. The
light table, the loupe and the drag-and-drop underneath are unchanged.

What it does not do, on purpose. It does not vary pacing or the order of
beats. Those are format decisions, and a direction that reordered the video
would be a different brief. It does not voice candidates: a voice direction
names its voice, and its lines are voiced once it is adopted, because voicing
four candidates is four rounds of model calls for one comparison. The Brands
page's voice samples are where voices are compared by ear.

### Phase 15 — the storyboard editor

**The light table and the loupe are one screen now** (`Editor.jsx`, with
`Inspector.jsx` for the selected beat). The light table answered "does each
beat read" and the loupe "change this one beat", and moving between them meant
opening a modal over the thing you were judging. The editor keeps both
questions on screen at once:

| Region | What it holds |
|---|---|
| Top bar | The title (derived the way Videos derives it), the ratio as four shapes, Trend and Voice pickers, an **Accent & band** popover, a health pill that opens the report, Reroll unlocked, AI review, Save as format, Export |
| Script (left) | One row per beat: a thumbnail, its number and id, its length, a lock, an `edited` badge, an issue count, the on-screen copy, and the spoken line (amber until voiced). **Voice N lines** sits under it when any are unvoiced. Up and down arrows walk it |
| Player (middle) | **Still** (scrubbable), **Play beat** (that beat's clip), or **Whole video** (the low-res preview, with a playhead on the timeline and the playing beat marked in the script; clicking a beat seeks to it). Overlays for the **safe area** and the **caption band** |
| Inspector (right) | Tabs **Design** (template tiles and the copy), **Backdrop** (plate tiles, move tiles, See the moves), **Cut** (transition tiles, See the cuts, length), **Voice** (the line, its voiced state and audio, Voice lines), **Mark** (the Phase 7 mark and Phase 7b tagging). Apply / Revert / Drop beat under all five |
| Timeline (bottom) | Beats at their true lengths over their own thumbnails with the cut between each pair, a **Voice** lane, and a **Sound** lane naming the bed |
| Report | The document-level issues and the cast notes, the two halves kept apart as before. Open by itself when there are errors |

**Everything the two old screens did is still here**, and that is checked
rather than claimed. `brand_editor_demo.py` reads the retired `LightTable.jsx`
and `Loupe.jsx` out of git history (commit `448a14a`) and requires every
`api.*` call, every document setting, every edit key and every panel they used
to appear in the new two files. Deleting the See the cuts button fails it by
name. The other twelve gates ran unchanged and prove the backend underneath
did not move.

**The overlays are the linter's boxes, not the UI's opinion.** The job state
now carries `frame`: the safe area (`canvas.safe_box`), the content box
templates compose in, the caption band, and every band so the settings could
preview one. All are fractions of the frame, so they sit right at whatever
size the player is. The content box is computed by calling
`BeatTemplate.content_box` on a stand-in holding only the canvas, so no
template is laid out to answer a state request. The gate compares it with a
real instance at every ratio, which is what would notice the two drifting.

**The voice lane draws a line where the mixer will put it.** The state carries
`narration.lead` and `tail`, and each line is drawn from the beat's start plus
the lead, `line_seconds` long. A line that runs past its beat turns red. In
the walkthrough that happened on a locked beat, whose line needed 4.87s of a
3.16s beat: the fit refused to lengthen it, and the lane showed the spill
beside the note saying so. That is the "visible before the linter says so"
the proposal asked for.

**Template tiles say what switching costs, not what it looks like.** A picture
grid of templates was rejected in Phase 6: the template is scored from the
copy (`cast._eligible`), and ten pictures invite picking the prettiest over
the one that reads the most of the copy. So the Design tab sorts templates
into three groups: those that read all of the copy (the tie a reroll turns),
those that would drop some of it ("drops note"), and those that need copy
this beat does not have ("needs value"). Every one is still selectable, as it
was in the loupe's dropdown. Backdrops are picture tiles, because a plate is a
picture. Moves and cuts are named tiles plus the Phase 6 option grids.

**The editor sizes itself from its own width** (a CSS container query), not
the window's. The app sidebar takes a different share at every window size,
and three columns only care how much room they were given. It is also the one
studio page allowed past the 1240px reading width. Four layouts, by width:
three columns, three narrower columns, the inspector below, one column.

What it does not do, on purpose. Beats cannot be dragged to a new length on
the timeline: the length slider is on the Cut tab, and a drag handle would be
a second way to set one number. Beats cannot be added or reordered, the same
format-layer refusal as before. Assets cannot be dropped onto the editor. That
stays on Directions, where the rail is.

### Phase 16 — the library, Copy a style, and export — `brand/library.py`

**Formats and Trends are pages you can watch.** The sidebar has a Library
group: Formats, Trends, Copy a style. Every format and every trend pack is a
card with a 9:16 still that plays on hover, the rest of its beats as a strip,
its roles (`hook · proof ×1–3 · signoff?`) or its moves, its cuts as words, and
its length range, or its bed and rights for a pack. **Use this format** and
**Use this trend** fill in Home's chips, and picks add up: a format from one
page and a trend from the other both land. A trend can also restyle the open
video, through the same restyle the editor offers, with the same confirm.

**Every preview is a real cast.** A format is cast from copy built out of
`templates.CATALOG.example`, the same examples the template gallery renders and
the brief form shows, so a card cannot promise copy no layout was checked
against. Every role is included once, repeats sit at their floor, and optional
roles are included too, because a card is a picture of the whole structure. A
pack is `problem-proof-offer` wearing it, so the three trend cards differ only
by the pack. They are cast against the sample brand when it is built, and never
against a client's kit, which would put one client's footage on a card every
other client sees.

**Rendered once, kept until the file changes.** A preview lives in
`outputs/_library/<kind>/<slug>/<hash>/`. The hash covers the format or pack
file's bytes, the sample kit's files and `library.VERSION`. Stills are made
the first time the library is listed (about seven seconds for all fourteen, then
half a second). A clip is made on the first hover (about three seconds, then
instant). Editing a format's file gives it a new folder, and the old one is
swept after the new one is written.

**A format knows where it came from.** `Format.origin` is `stock` for the eleven
shipped files, and they needed no edit because an absent field reads as stock.
It is `video` for a format saved from the editor and `reference` for one
measured off a reel; the two savers write it. The Formats page files them
under All / Stock / Yours / From references. The field decides nothing about
casting.

**Copy a style is a page.** The Phase 8 panel's logic moved over whole, and so
did its rules: measured then labelled, the preview is the save, only the shape
travels. Around it:
- **Measured before** lists every reel measured, with its contact sheet
  (`extract.list_references`). The reels themselves are gone.
- **The measurement is the centre of the page.** Every shot is drawn at its
  real length, painted with its beat's keyframe, with the kind of cut written
  where it happened and the beats it was grouped into underneath. Every
  competitor's clone is a black box; this one measures to the frame, and that
  is worth showing.
- **Use this structure now** takes a saved format straight to Home.

The brief form's "New format from a reference…" link opens this page now.

**Export renders every ratio from one document.** Every template lays out in
fractions, so a 16:9 cut of a 9:16 video is a real layout rather than a crop.
The export page shows all four ratios side by side at one height, each with a
poster drawn at that ratio and the linter's report at that ratio. A headline
that fits a tall frame can run under the safe area in a wide one, and that is
caught here, before the render. Tick the ratios and **Render N files**:
- Each ratio renders in turn into `exports/<ratio>/`, under one progress bar.
- A ratio that fails is named, and the others still render.
- `Job._at_ratio` loads a copy of the document with the ratio replaced, so the
  video's own ratio and `timeline.json` never change.

A file is offered again only while it is still of this document. The folder
records an export hash, which is the document minus its own ratio: switching
the video from 9:16 to 4:5 leaves a rendered 1:1 file current, while an edit
does not.

What it does not do, on purpose:
- **No "New trend pack" button.** A pack is a folder of JSON and optional
  audio. A form for it would be a second editor for a file format that has
  one, and packs are content that ships rather than something made per client.
- **No product-page import.** It was deferred until after this phase (decided
  2026-09-24) and stays a decision before it is a build.
- **No multi-ratio preview.** The preview profile is still one ratio at a time,
  from the editor.

---

### Image on video — `brand/overlay.py` (2026-10-18)

Asked for in Home's prompt box: "put the tiramisu on the car in my tesla video".
The client's footage comes back **full length and untouched** (same frames, same
audio), with an image stuck to an object. It is not a timeline: no beats, no
scrim, no templates. Videos lists it with `kind: "overlay"`.

- **The prompt names, the person draws.** `author.write_brief(overlay=True)`
  (Home only, Auto format only, kit has a clip and a still) may answer
  `{"overlay": {clip, image, object, placement}}`, rebuilt from the kit's own
  names. Never a box: the overlay page asks the person to drag one.
- **One box per shot.** `extract.measure` (Phase 8's cut detector) splits the
  clip into shots once; every track runs forwards *and* backwards from its box
  and stops at its shot's edges. The tesla clip is 4 shots (a cut at 2.13s,
  dips at 12.43s and 12.93s); a box in shot 1 tracked exactly frames 0-50 and
  let go at the cut. A new box in a shot replaces that shot's box.
- **Trackers, floor, placement and compositor are Phase 7's, unchanged.**
  Frames are decoded on demand (`_Forward`), so a long clip costs one frame of
  memory. One decoder (OpenCV) for stills, tracking and render, so an index is
  the same frame everywhere and a phone video's rotation is applied once.
- **"Track it anyway."** A box with 24-44 features (under the lane's 45) is
  refused *with an offer*; the person can override and the track is flagged.
  The tesla car at night had 30 and held 1.6s cleanly through drift and smoke.
- **The video sets the length.** Audio padded with `apad` (only when the clip
  has audio) and the file cut by `-frames:v`. Both shortcuts lost frames:
  `-shortest` cut at the audio (392 of 393), and unbounded `apad` wrote silent
  packets past the end that made OpenCV read 77 of 90.
- **Placement** `on` / `above` / `beside` (`mark.PLACEMENTS`) or `fill` (warped
  over the whole box); **blend** `normal` (default: a picture on a dark object
  stays visible) or `multiply`. The image fades over 8 frames where a track
  ends inside a shot, never at a cut.

Not done: one placement for the whole video (none per shot); a JPEG photo
pastes as a rectangle (use a PNG with transparency); variable-frame-rate phone
footage is encoded at its average rate, so audio may drift on long VFR clips —
not measured.

---

## The linter — `brand/lint.py`

Mechanical checks, no LLM involved. This is what separates "usually good" from
"never embarrassing," and never-embarrassing is what a brand is buying.

**Built and enforced** over every template at every ratio:

| Check | Catches |
|---|---|
| Text fits its box | measured in `_layout()`, before a pixel is rendered |
| Contrast ratio | WCAG, 3.0 for display type and 4.5 for body |
| Safe area | anything under platform chrome, inflated by the idle float |
| Box collision | overlapping text — a two-line tagline through a CTA chip |
| Vertical balance | dead space above vs below; found 7 of 10 templates skewed |
| Horizontal offset | content centre vs *frame* centre, not the safe box's |
| Empty required slot | a template with no copy in the slot it is built around |

Two exemptions exist for templates that belong against an edge: `anchored`
(vertical) and `anchored_x` (horizontal). `lower_third` sets both.

The empty-slot check arrived with Phase 4 and is the only one here that is not a
measurement. A `stat_card` with no `value` still renders, still exits 0, still
lands at the right size for the right length — with nothing on it. No layout
check can see it, because an element with no text is simply never drawn, so
nothing overflows, collides or fails contrast. It stayed theoretical while
timelines were hand-written and became reachable in bulk the moment a machine
started filling slots. `templates.CATALOG` therefore distinguishes `slots`
(everything a template reads) from `needs` (the subset without which the beat is
a blank card), and the format layer uses the same key to choose between
candidate templates.

**Timeline-level checks** — `check_timeline()`, built in Phase 2. These are the
ones that cannot be seen one beat at a time:

| Check | Catches |
|---|---|
| Two beats frame-hash identical | a repeated hook, or padding to length with a beat already used |
| Narration against video length | copy that runs past the last beat and gets trimmed away unspoken |
| Logo legibility | a logo asset supplied but never drawn above 2% of the frame |
| Caption band | graphics sitting where burned captions will go |
| Beat too short to arrive | under ~1.2s a template cuts off its own entry animation |
| Loader repairs | every correction the schema made, surfaced rather than swallowed |

The duplicate check is the only one that has to render anything — a dHash over a
preview-size still per beat — and `render_frames=False` skips it, so a UI can
lint on every keystroke and pay for pixels only when it wants to. It exists
because a duplicated beat is the signature failure of a model authoring a
document, and *nothing measured from a layout can see it*: both beats are
individually perfect.

The 1.2s floor is measured, not guessed. `logo_sting` starts its CTA chip at
0.75s over a 0.35s curve and `hook_slam` with a ten-word line reaches
0.18 + 9×0.075 + 0.28; both land at ~1.14s.

A linter only sees what a template *declares*. Elements drawn but not returned
from `_layout()` are invisible to it, which is how the CTA collision passed a
clean check — see CLAUDE.md § brand pipeline traps.

---

## Rendering

**ffmpeg composites; it does not author.** `caption_service` already learned this
the expensive way — one `drawtext` per word hit filter-chain and command-length
limits and was replaced by libass. A stat card with three animated elements is a
filtergraph nobody can debug.

- **Author** each beat as RGBA frames in Pillow + numpy, piped to ffmpeg as
  rawvideo — ✅ built, `brand/draw.py` and `brand/render.py`. No new toolchain, no
  VRAM, frame-level testable.
- **Composite** — ✅ built, `brand/transitions.py` and `brand/compose.py`, but
  **in Pillow rather than in ffmpeg**, which is a reversal of what this section
  used to say. See below.
- **Escalate** to revideo/Motion Canvas only for real kinetic typography and
  particles. Not needed so far. Note that `backend/revideo/` contains *only*
  `node_modules` — there is no `render.mjs` and no `revideo_service.py`. Treat
  that toolchain as unbuilt.
- Manim stays as-is for the `explainer` tone. Peer renderer, wrong idiom for brands.

### Rejected: an `xfade` filter chain

The plan was to composite beats with ffmpeg. Writing it made the cost obvious:
ten beats means ten labelled inputs, nine `xfade` nodes and nine hand-computed
offsets, each depending on the sum of every duration before it. One wrong offset
produces a plausible video of the wrong length — the silent-and-plausible failure
this whole pipeline is built to avoid. It also forces a per-beat MP4 and a concat
step, so a transition bug can only be inspected through an intermediate file.

Authoring transitions as a function of two frames and a progress value instead
means the video is **one frame stream and one encode**. The total duration is
exactly the last beat's end time and cannot drift; any frame can be produced
alone for a preview, a contact sheet or a hash; and a wrong frame is a PNG. The
transition window straddles the cut, so beat times stay authoritative regardless
of which transitions a document happens to use. ffmpeg still does what it is good
at — encoding, and the audio mix.

Audio is a second pass with `-c:v copy`. Folding it into the first pass would
save a few seconds; keeping it separate means `video.mp4` and `final.mp4` both
land in the job folder, so a mix problem is diagnosed by playing the silent video
rather than by re-rendering 400 frames.

**Measured throughput**, 13.2s of video, five beats, CPU only: 0.44× realtime at
9:16, 0.54× at 4:5, 0.74× at 1:1, 0.43× at 16:9. Backdrops are most of that cost
— the same timeline without them runs at 0.68×. Phase 1's 0.63× figure was
measured on backdrop-free beats and is not comparable.

Phase 4's cast documents run at 0.28–0.35× at 9:16, and the drop is the same
effect rather than a regression: casting puts a backdrop on every beat a format
declares one for, so six of seven beats carry one where the hand-written spot
carried three of five. It is worth knowing which number applies to a real job —
the cast one does.

**Preview throughput**, measured the same way in Phase 6: a frame of drawing costs
about 100ms at 1080×1920 and about 15ms at 360×640, so `preview.PREVIEW` is ~6.5×
cheaper per frame and renders half as many of them. A sixteen-second cast document
previews in a few seconds. Encoding is excluded from that figure because it is the
same encoder on both sides; the profile drops to crf 30 and `veryfast` anyway,
since a preview that takes as long to compress as it saved in drawing has bought
nothing.

**Typography is the biggest open quality lever.** `assets/fonts/` holds only Arial
Black and Arial Bold, auto-copied by `caption_service.ensure_fonts()`. Arial Black
is a caption face and it is what makes the templates read generic. Dropping a
proper grotesque in costs nothing and lifts every template at once.

**Second lever: the accent legibility floor.** A sampled accent is now pushed to
4.5:1 against every ground it might be drawn on, because a palette cannot know
what size a template will set its type at. That is correct for a small tracked
kicker and costs visible saturation on a stat value filling a third of the frame.
Splitting the accent into display and body variants would recover it; it has not
been done because it adds a field every template has to choose between.

### Mascot — deferred

Recorded because the design still holds, not because it is scheduled. When it
lands it is **not a separate feature** — it is an overlay layer in this same
system, driven by the same alignment data. Cutout via `rembg` (CPU, ~170MB).
Mouth via jaw-split rotation driven by the audio RMS envelope; skip visemes,
amplitude flapping is ~85% as convincing for a stylized mouth. Eyes are ellipse
overlays with idle blink and saccade drift. What sells it is secondary motion —
bob, tilt, scale pulse on stressed words — a tuning cost, not a research cost.

---

## This version needs no GPU

Brands bring their own footage and product shots, so SDXL is out. Voice is already
an API (Orpheus). Forced alignment is the only remaining GPU stage and it has CPU
and API paths.

Confirmed by both spikes rather than assumed: graphics render on CPU at ~0.63×
realtime, and match-move runs on OpenCV optical flow with **no model download at
all**. The obvious tracker upgrades (SAM2, CoTracker, OpenCV's own Nano/ViT) do
want a card or ONNX weights, so if drift correction ever needs them this claim
weakens — but nothing built so far touches the GPU.

That takes the brand product off the 3060 Ti and its one-job-at-a-time ceiling and
onto a cheap VPS. Marginal cost per video is a few cents of LLM plus electricity.
Different company than the one bottlenecked on a desktop.

---

## Risks

- ~~**Aspect ratio is hardcoded 9:16.**~~ **Resolved, Phase 0.** Not by
  refactoring Studio — `caption_service`, `preset_service` and `image_service` are
  still 9:16 and still fine, because the brand pipeline is a separate lane and was
  built ratio-native instead. That decision is what made this cost nothing. It
  also surfaced the trap now recorded in CLAUDE.md: the 9:16 safe area is
  asymmetric, so `canvas.safe_box` must never be composed against directly.
- **Trending audio is usually not licensable for an exported MP4.** In-platform it
  is free; burned into a file we deliver, it is not. Practical answer: deliver a
  clean mix with a ducked bed and let the brand add trending audio in-app at post
  time. Design the export for that.
- **IP-based trends are legally spicy for brands specifically.** Turning a client's
  cookie into a recognizable Pixar character invites a cease and desist that a
  random shitposter never gets. Trend packs must distinguish structural/audio
  trends from IP-character trends and flag the latter for client legal.
- ~~**Asset rights affirmation** needed on upload.~~ **Resolved, Phase 3.**
  `rights_confirmed` in `brand.json`, defaulting to false, and it is the only
  **error** a kit can raise — everything else about a kit is a setup warning.
  `check_timeline` pulls it forward too, because an unaffirmed kit makes the
  *video* undeliverable rather than the setup merely incomplete.
- **Too many primitives is worse than too many templates.** The 9 → 20 Manim
  lesson: the model reaches for whatever is easiest to reach, so the library's
  shape determines the output's shape. Keep options as opinionated peers.

---

## Phasing

| Phase | Deliverable | State |
|---|---|---|
| 0 | Aspect ratio native to the pipeline (9:16, 4:5, 1:1, 16:9) | ✅ 2026-08-16 |
| 1 | Template library + gallery — the aesthetics gate | ✅ 2026-08-16 |
| 1b | Match-move spike | ✅ 2026-08-16 |
| 2 | Timeline schema, renderer, linter. Hand-written JSON renders correctly | ✅ 2026-08-17 |
| 3 | Asset ingest + tagging (colour sampling landed with Phase 2) | ✅ 2026-08-17 |
| 4 | Elastic formats; model picks format and maps assets; critique pass | ✅ 2026-08-18 |
| 5 | UI: light table ⇄ loupe, beat revision, lock + reroll | ✅ 2026-08-19 |
| 6 | Preview system + option surfaces (transitions, moves) | ✅ 2026-08-20 |
| 6b (report) | Video assets named everywhere instead of skipped in silence | ✅ 2026-08-20 |
| 6b (render) | [Video backdrops **usable**](#footage-as-a-backdrop--brandclippy) — decode, hold past the end, derived move | ✅ 2026-08-22 |
| 7 | [Match-move production build](#match-move-in-production--brandmarkpy) + drift-correction UI | ✅ 2026-08-27 |
| 7b | [Tagging a target in the browser](#tagging-in-the-browser--phase-7b) | ✅ 2026-09-24 |
| 8 | [Reel extraction](#reference-extraction--brandextractpy) with optional guidance prompt | ✅ 2026-09-24 |
| 9 | [Library to ~10 formats, save-as-format](#the-format-library-and-saving-into-it--brandformatspy) | ✅ 2026-09-07 |
| 10 | [Generation workspace](#the-generation-workspace--brandgallerypy) — asset-forward, prompt-first, nothing removed | ✅ 2026-08-22 |
| 11 | [Trend packs](#trend-packs--brandpackspy): cuts, moves, band, bed and cadence as a folder; restyle | ✅ 2026-09-24 |
| 12 | [Narration](#narration--brandvoicepy): a line per beat, voiced once, fitted, placed at render | ✅ 2026-09-24 |
| 13 | [Brand Studio shell](#the-brand-studio--phase-13-onward): Home composer, Brands with uploads, Videos, sample brand | ✅ 2026-09-24 |
| 14 | [Directions that differ](#phase-14--directions-that-differ): variation axes, Vary subtle/strong, hover-to-play | ✅ 2026-09-25 |
| 15 | [Storyboard editor](#phase-15--the-storyboard-editor): script column, player, one inspector, timeline with a voice lane | ✅ 2026-09-25 |
| 16 | [Formats and Trends library](#phase-16--the-library-copy-a-style-and-export--brandlibrarypy) with moving previews, Copy a style page, export every ratio | ✅ 2026-09-25 |

Phase 2 before Phase 4 is deliberate: prove the renderer against hand-written JSON
before letting a model near it, so a bad video is unambiguously the model's fault
or unambiguously the renderer's.

**What Phase 2 left for later, explicitly.** Video backdrops load as a reported
repair rather than a clip — moving footage belongs with the compositor in Phase 6,
and a still is enough to prove the schema. Captions reserve a band but nothing
burns one; the brand lane has no forced alignment yet. Match-move is proven but
not reachable from a timeline, because the target vocabulary it needs is what
Phase 3's ingest produces — building the resolver first would mean inventing that
vocabulary twice.

**What Phase 6 left for later, explicitly** — and Phase 6b has since closed the
first of them. Video backdrops render as of 2026-08-22; what was left then was
the renderer half, and [Footage as a backdrop](#footage-as-a-backdrop--brandclippy)
is what it turned into. Beats cannot be added or reordered from the UI — both are
format-layer decisions, and the edit vocabulary refuses them on purpose.
Narration was not wired into this lane then; Phase 12 wired it. The critique is still one round: ask, review, accept. Looping it
automatically is the agent loop this design rejected, and doing it by hand is the
Ask again button. There is deliberately **no option grid for the template**: the
choice is scored from the copy by `cast._eligible`, and a grid of ten tiles would
invite picking the one that looks best on this beat over the one that reads the
most of the copy — the failure the scoring exists to prevent, offered back as an
affordance. A reroll rotating through the *tied* candidates is the right shape for
that decision and already exists.

One thing surfaced in Phase 6 and was fixed rather than parked: `brand_ui_demo`'s
`review.html` had been rendering a grid of broken images while reporting a clean
pass, for two independent reasons — a path built one directory too deep, and
panels pointing at thumbnails that `Job._sweep` had already deleted, since the
page shows four successive states of one job. Every review page now copies the
frames it shows and `cast_demo.check_page_media()` reads each written page back
and fails the gate on any picture that is not on disk. That check is the general
lesson: **a review page is the half a person reads, so nothing in it is asserted
— which is exactly why it needs its own assertion.**

**What Phase 4 left for later, explicitly.** Trend packs were not built then: a
format carried its own transitions and caption band, which is where a pack now
overrides (Phase 11), and shipping a pack layer with nothing to put in it would
have been a vocabulary that exists before its content. Nothing calls a model — `cast()` takes
the sheet a model would emit and `critique.review()` takes the patch it would
send back, and both are exercised by hand-written documents, for the same reason
Phase 2 came before Phase 4: a bad video should be unambiguously the model's
fault or unambiguously the pipeline's. Save-as-format, Tier 1's other half, is
Phase 9 and needs the UI first.

`brand_timeline_demo.py` is the gate. It renders two documents: a clean
thirteen-second spot that must lint **silently** at every ratio, and a
deliberately broken one carrying a live case for every repair path and every
timeline check — currently two blocking errors, thirteen loader repairs and five
linter findings. A long report on the second is the pass condition; an empty one
means a check stopped firing.

`brand_ui_demo.py` is Phase 5's and asserts the seven claims the UI would
otherwise be the only place to discover were false: a locked beat survives a
reroll byte for byte *and* keeps a hand-set length while the total still lands on
the target; every beat with a backdrop comes back on a different plate; an edit
against a locked beat is refused **and the document is untouched**; the job
round-trips through disk with zero repairs; one edit costs exactly one thumbnail;
and a lock naming a beat the new cast does not produce reports rather than
evaporating. The plate check is specifically not a whole-beat comparison — a
reroll can hand a beat its old plate back with a different move, which passes a
structural diff while the framing barely changes, and that is the regression that
actually happened.

`brand_preview_demo.py` is Phase 6's, and it is the only place the pipeline's
oldest unchecked claim is checked: that a preview is the same video smaller. Both
canvases render the same moments and are compared as pixels, and every declared
element's box is compared **as a fraction of its frame** — the units the claim is
made in, and the check that would name the element a pixel constant moved. Then:
a preview lasts exactly as long as the final and cannot write to its files; a beat
clip is that beat alone from its own zero; every transition and every move renders,
they differ from each other, and generating them leaves the document byte-identical;
a clip goes stale on its own beat, on the ratio, and — for a transition — on the
*incoming* beat; and a kit holding video says so in `summary()`, in `check_kit`,
in the cast notes and in the loader's repair. A brief prompt check rides along
because it needs neither a model nor a key.

`brand_clip_demo.py` is Phase 6b's, and it is the only thing that checks a client's
footage reaches the video. Nine claims, each one a way this could be wrong while
looking right: sequential reads and a cold seek to the same second produce the
same frame; the beat's backdrop at *t* is nearest to the source frame at *t*,
which is the check a decoder half a second out fails and every other check here
passes; past the end the last frame holds and the linter has already named the
hold in seconds; the derived move holds in the loader, the caster, an edit and
the option grid at once; a clip is refused as a foreground asset; a preview of a
clip beat matches the render — re-armed from Phase 6 because a clip decodes its
own frames at each size rather than downscaling; it renders end to end; the cost
per frame is measured; and the file handle is released, which every other gate
depends on when it deletes its kit.

`brand_workspace_demo.py` is Phase 10's, and half of it checks something that is
not the feature. The way a prompt-first layer goes wrong is not a crash — it is
the layer quietly becoming the only tool — so alongside the gallery's own claims
(candidates are complete documents, the incumbent is among them byte for byte,
generating applies nothing, locks hold across the set, each option says how it
differs, a clip is one click rather than four renders) it asserts that the editor
underneath still refuses everything it refused: a locked beat by one code path,
an unknown key by name, and the whole edit vocabulary intact. It also carries the
drop rule in both directions, including the linter finding that only became
reachable when an asset could be dropped at all.

`brand_mark_demo.py` is Phase 7's, and it is the only thing in the suite that
measures against **ground truth** rather than against the pipeline's own answer:
its fixtures are `brand_track_spike`'s synthetic plates, so the quads a track
produces can be compared with the quads the plate was built from. Twelve claims,
and the two that matter most are the two nothing else could see — the mark's
position against the *solved* track, measured by differencing the rendered
backdrop against the same backdrop with no mark on it, and which **frame** that
position names, which is what separates indexing off `Decoder.shown_time` from
indexing off the clock. Then: the tag survives the round trip through fractions
and a JSON cache, a mark on a turning surface turns with it, a nudge moves it by
the amount asked, a preview is the same mark smaller as a fraction of the frame,
an untrackable box is refused while somebody is still drawing it, a rejected or
missing or footage-less target is reported by name and draws nothing, the edit
path refuses a mark with no footage under it and drops one whose plate changed,
a re-tag changes the thumbnail's name though the document is byte-identical, and
the file handle is released.

`brand_format_demo.py` is Phase 9's, and it is the only thing that looks at the
library as a *library* rather than at one format. A format is a data file, which
is the point and also the risk: a typo'd template id is a **repair**, not an
error, so a format naming a template that does not exist loads, drops the
candidate, casts, renders, exits 0 and draws the wrong thing forever. So every
file on disk is required to load with zero notes, to cast against a real kit with
zero loader repairs and no lint errors, to shed at its own floor with a note, and
to hold three static properties: a role declaring a foreground has a template
that draws one, its candidates are real and distinct, and no two formats have the
same role sequence — a library of near-duplicates makes a picker useless. Then
the other half, save-as-format: structure travels through disk and casts the same
copy to the same templates, weights re-pace to the durations they came from, and
nothing of the client's reaches the file — checked as **text**, because a
key-by-key check passes through whatever it did not think to test. Three
derivations get a case each because each is wrong in a way that looks right: a
clip's `hold` must not become the role's motion, a foreground nothing draws must
be dropped by name, and a role that comes back after another one must be
suffixed rather than collide.

`brand_reference_demo.py` is Phase 8's, and it measures against **ground
truth** twice over. A fixture reel is drawn frame by frame with one trap per shot
— in-shot motion, a montage, a whipping bar, a dissolve, a dip, a long shot with a
pop of type and an abrupt pan, a punch-in zoom — and every boundary must be found
to the frame and nothing else found. Then this lane's own render, nine beats with
one of each of the eight transitions, at 30fps and 15fps, must read back
transition for transition and then as the format that made it. The other half
needs no pixels: a hostile reply through the label filter with every refusal
named, the same reply through the stubbed model path coming back identical, the
four endpoints through the router, and the derived format held to the library's
contract — zero loader notes, a clean cast, each role's share of the runtime, and
nothing of the reference in the file, checked as folded text. Every constant in
the detector has a trap that fails without it.

`brand_pack_demo.py` is Phase 11's, and its central claim is a negative one: a
pack dresses a video and **only** dresses it. Every shipped pack is cast against
every format (thirty-three documents), and each must load with zero repairs and
lint without errors, duplicate frames included, since a narrower move rotation is
exactly how two beats end up framed alike. Every cut must be the pack's answer to
the format's cut, worked out by the gate from the pack file rather than by asking
`Pack.restyle`. The first version asked, and a mutation that made every pack
dress nothing passed. Every unpinned still must move the pack's way and every
pinned one must keep the format's move. Then the same brief with no pack,
compared beat by beat: templates, copy, plates, durations. Around that: the sheet
beats the pack beats the format; a `pack:` bed resolves in its own pack and
reaches the mixed file; an uncleared bed is an error and an IP trend a warning;
a hostile pack reports every note path by name; restyling a job keeps its locks,
names the hand edit it overwrote and survives a reroll.

`brand_voice_demo.py` is Phase 12's, and every check in it is about *where a
voice lands in time*. The synthesiser is a stand-in writing tones of known length
at a sample rate that is not the lane's, so the normaliser is exercised and every
onset is findable to the millisecond. Only missing lines cost a call; one edit
costs one call; a failing line is named and the rest land. Fitting is checked
against the rule written out in the gate, not against `voice.fitted_seconds`.
Every line starts at its beat's start plus the lead within 4ms, and after a beat
is lengthened every later line moves with it. That is the claim that justifies
placing lines at render time rather than baking a narration file. `--live` adds
one real Orpheus call.

`brand_cast_demo.py` is Phase 4's, and asserts rather than shows. One brief is
cast at five target lengths against one format: 20s and 32s keep every beat and
must lint **silently** with zero loader repairs, 9s must shed from the back and
name the copy that went with the dropped beat, 3s must run out of things to shed
and say so, and 60s must refuse to stretch. A hostile sheet carries a live case
for every note path. Then three revisions run against one document with a fault
planted in it, one per branch of the accept rule — and an accepted bad revision
fails the script, because that single behaviour is the argument for a
patch-and-verdict design over an agent loop.

**Deferred as under-defined** (removed from the plan rather than parked
mid-build): logo colour extraction as a setup step, and the mascot rig. Colour is
sampled per beat from the asset on screen instead — see `brand/palette.py`.

---

## Verifying a phase by hand

**Every phase ends with a section here listing how to check every single thing it
added.** The gates prove the parts a script can reach; a browser is the only place
the rest is real, and "the gate is green" is not the same claim as "a person can
do the thing". Both halves get written down at the end of the phase, while the
person who built it still remembers which clicks matter.

Kill the servers when you are done — port 8000 and port 5173, verified by port
rather than by closing a window.

### Phase 6 — previews and option grids

**1. The automated half.** Run the three gates **one at a time** (they share
`assets/brands/_demo_cast` and each deletes it in a `finally`, so in parallel one
pulls the kit out from under another and it presents as a bogus loader repair):

```
.venv\python.exe backend\scripts\brand_cast_demo.py --no-video
.venv\python.exe backend\scripts\brand_ui_demo.py
.venv\python.exe backend\scripts\brand_preview_demo.py
```

All three must print `OK:` and exit 0. `brand_preview_demo` alone covers: a
preview frame matching the final frame, every element box matching as a fraction
of the frame, the ≥3× speed floor, a preview not touching `video.mp4`/`final.mp4`,
a beat clip being that beat at its own length, all 8 transition and 5 move clips
rendering and differing, the grids leaving the document byte-identical, the clip
cache going stale on the right things, video assets reported in four places, and
the brief prompt carrying the kit inventory. Console lines to sanity-check rather
than skim past:

| Line | Expect | If it moved |
|---|---|---|
| `frame match: max delta` | ~10.1 | Above 16 fails. It is `hook_slam`'s integer font size; a *new* beat appearing here means a template sized something in pixels. |
| `layout parity: max drift` | ~0.0157 | Above 0.03 fails and names the element. |
| `speed` | ~6.5x | Under 3× fails — the profile has stopped buying what it exists to buy. |
| `transition options` | 8 distinct | Fewer distinct means a picker whose tiles are the same picture. |
| `motion options` | 5 distinct | Same. |

Then open each `review.html` **in a real browser** (not an embedded preview pane —
they reference their pictures by relative path):

```
backend\outputs\_brand_cast\review.html
backend\outputs\_brand_ui\review.html
backend\outputs\_brand_preview\review.html
```

Every tile should be showing a picture, and on the preview page every tile should
be *playing*. A blank grid used to be invisible to the gate and had to be caught
by eye — `cast_demo.check_page_media()` now reads each written page back and
fails on any `src`/`poster` that is not on disk, so a blank tile that is still a
blank tile means a picture rendered black, not that a path broke.

To prove a check still bites rather than having quietly stopped firing, break the
thing on purpose and confirm it fails — e.g. set `MIN_SPEEDUP = 20` or
`LAYOUT_TOLERANCE = 0.001` in `brand_preview_demo.py`, run, see the failure, put
it back.

**2. The manual half.** Start both servers, open the Brand lane, pick the
`Northbound Coffee` kit (leave one behind with
`brand_cast_demo.py --keep-kit` first), press **Fill every field with the example
copy**, then **Cast this brief**.

| Check | Do this | Expect |
|---|---|---|
| Whole-video preview | **Preview**, bottom right | A player appears above the buttons reading `360×640 · 15fps · …MB · <the document's length>` — the *same* seconds as the Render button says |
| It is its own file | Render first, then Preview | `outputs/<job>/` holds `video.mp4` **and** `preview.mp4`; the render's bytes and mtime are unchanged |
| Preview is invalidated by an edit | Preview, then edit any beat | The player disappears rather than sitting there showing a video of the old document |
| Beat clip | Open a beat, **Play beat** | Video at the beat's exact length, looping; the scrubber and its two time readouts are replaced, not stacked underneath |
| Clip is scrubbable | Drag the clip's own scrub bar | It seeks — this is the 302-to-a-file path working; a streamed body would refuse to seek |
| Transition grid | **See the cuts** | 8 tiles, each ~0.67s, all playing, exactly one badged `now` |
| Move grid | **See the moves** | 5 tiles, each the beat's full length, exactly one badged `now` |
| Grids are exclusive | Open one, then the other | The first closes — two grids is 13 clips decoding at once |
| Last beat has no cut | Open the last beat | **See the cuts** is disabled with a tooltip saying so |
| No backdrop, no move | Set Backdrop to `— none —` | **See the moves** and the move dropdown both disable |
| Picking is a draft, not an apply | Click a tile, then **Escape** | The grid closes and the dropdown moved, but reopening the beat shows the original — nothing was applied |
| Picking then applying | Click a tile, **Apply** | `timeline.json`'s `bg.motion` for that beat is the one you picked |
| Grids change nothing | Open both grids, close the loupe without applying | `timeline.json` is byte-identical |
| Locked beat | Lock a beat, open it | Both grid buttons are disabled alongside every other control |
| Clips are visible (6b) | Drop an `.mp4` into a kit's `broll/`, re-cast | Backdrop picker lists it in a disabled `N clip(s) — not usable yet` group; the report carries a cast note naming it |

**3. The API half**, if you are changing the router rather than the UI. With the
backend up and `$id` a job id:

```
curl "http://127.0.0.1:8000/api/brand/vocabulary"
curl -X POST "http://127.0.0.1:8000/api/brand/jobs/$id/preview" -H "Content-Type: application/json" -d "{\"profile\":\"preview\"}"
curl "http://127.0.0.1:8000/api/brand/jobs/$id/beats/hook/options?kind=transition"
curl -o NUL -w "%{http_code} -> %{redirect_url}\n" "http://127.0.0.1:8000/api/brand/jobs/$id/beats/hook/clip.mp4"
```

`vocabulary` must carry `preview_profiles` and `option_kinds`. `preview` must
answer with `file: "preview.mp4"` — never `video.mp4`. `clip.mp4` must answer
**302**, and following it must give `video/mp4` plus a **206** for a `Range`
header. Asking for `{"profile":"final"}` must be refused with a 400, not honoured.

### Phase 6b — video backdrops

**1. The automated half.** One command, and it is the only gate that touches the
decoder:

```
.venv\python.exe backend\scripts\brand_clip_demo.py
.venv\python.exe backend\scripts\brand_workspace_demo.py
```

It must print `OK:` and exit 0. Console lines worth reading rather than skimming:

| Line | Expect | If it moved |
|---|---|---|
| `fixture` | `960x540, 6.00s at 30fps` | The fixture encoder changed. Everything below is measured against it. |
| `decoder: 5 comparisons, max delta` | `0.00` | Anything above 0.5 means a cold seek and a sequential read disagree — a preview and a render would show different moments of the same clip. |
| `sync: 5 samples, all within 83ms` | all five | A sample naming the wrong source frame means the renderer is reading the wrong moment; the failure line says which second it found instead. |
| `preview parity: max` | ~6.2 (tolerance 16.0) | Above 16 means the preview and the render are fitting or timing the footage differently. Note this is *lower* than the 10.1 the whole-document check reports — a clip beat has no `hook_slam` headline in it. |
| `render: … ms a frame on a clip against … on a still` | ~99ms vs ~110ms | A clip beat is **cheaper** than a still one, because the still path resamples a full frame per frame to move a plate that is not moving. If the clip number climbs past the still one, the per-frame scale has moved out of the decoder and into Pillow. |

`brand_preview_demo.py` covers the reporting half against a kit holding two real
clips and one 64-byte file that only claims to be one; its `video assets:` line
should read `3 listed, 2 measured, 0 repair(s) on a good one, 1 on the broken
one`, and `cast put clips on 2 beat(s), all on hold, 0 repairs`.

To prove a check still bites, break it on purpose: change
`_clip_frame`'s `frame_at(t)` to `frame_at(t + 0.5)` in `templates.py` and
confirm all five sync samples fail with the offset visible in the message, then
put it back.

**2. The manual half.** Leave a kit behind with
`brand_clip_demo.py --keep-kit` (it builds `_demo_clip`: four stills and three
clips, one of them deliberately 1.6s), start both servers, open the Brand lane,
pick **Northbound Coffee (footage)**, press **Fill every field with the example
copy**, then **Cast this brief**.

| Check | Do this | Expect |
|---|---|---|
| Clips are offered | Open any beat, look at **Backdrop** | A `3 clip(s)` group listing `pour_clip · 6.0s`, `short_clip · 1.6s`, `steam_clip · 5.0s` — selectable, with their lengths |
| A clip has no move | Pick `pour_clip` | **Backdrop move** goes disabled and reads `the footage's own`; **See the moves** disables too, both titled "Footage supplies its own move" |
| A still still does | Pick a `broll / …` still again | Both come back enabled with the five moves |
| The move is what gets stored | Apply, then read `outputs/<job>/timeline.json` | That beat's `bg.motion` is `hold`, whatever the dropdown said before |
| The freeze is named before you see it | Set a 4s beat's backdrop to `short_clip`, Apply | The tile gets a warning badge and the loupe reads `backdrop 'brand:short_clip' runs 1.60s under a 4.07s beat — its last frame holds for the final 2.47s` |
| It actually plays | **Play beat** on a clip beat | The clip's footage moves inside the beat; the length is still the beat's |
| Cuts still work over footage | **See the cuts** on a clip beat | 8 tiles, all playing — a transition is about the pair of beats and is unaffected |
| The whole video | **Preview**, then **Render video** | `preview.mp4` at 360×640 and `video.mp4` at 1080×1920, both the document's length, with the footage moving under the beats that carry it |

**3. The API half**, with the backend up and `$id` a job id:

```
curl "http://127.0.0.1:8000/api/brand/kits/_demo_clip"
curl "http://127.0.0.1:8000/api/brand/jobs/$id/beats/<clip-beat>/options?kind=motion"
curl -X POST "http://127.0.0.1:8000/api/brand/jobs/$id/edit" -H "Content-Type: application/json" -d "{\"edits\":[{\"beat\":\"hook\",\"bg\":{\"asset\":\"brand:steam_clip\",\"motion\":\"pan_left\"}}]}"
```

The kit must carry `clip_seconds` and a `seconds` on every video row of
`assets_detail`. The move grid on a clip beat must answer **400** with "footage
supplies its own move" — and the same call on a still beat must answer 200, or
the refusal is not about clips at all. The edit must come back with the plate in
`applied` and the move in `refused` **by name**, and the stored `bg.motion` must
be `hold`: an edit reporting `motion -> pan_left` over footage that holds still
is an edit that silently became a different edit.

### Phase 7 — match-move

**1. The automated half.** One command, and it is the only gate that owns its
fixtures' ground truth:

```
.venv\python.exe backend\scripts\brand_mark_demo.py
```

Must print `OK:` and exit 0. Six console lines carry numbers:

| Line | Expect | If it moved |
|---|---|---|
| `track` | ~0.73px mean, ~1.97px worst | The mean is the Phase 1b claim arriving through a tag, a downscaled pass and a JSON cache. A mean above 1.0px is precision lost in one of those three; a worst above 2.5px on its own is one frame where the track slipped. |
| `placement` | drift ~0.0002 of the frame, overlap 1.00 | Above 0.012 and the decoder's fit and the placement solve disagree. Overlap under 0.90 is right place, wrong size. |
| `perspective` | surface ~2.10, mark ~1.57 | The mark has to lean with the surface and by less than it. A mark taper of 1.000 means it is being placed on the screen rather than in the plane. |
| `nudge` | 0.251 for a 0.25 ask | A drift correction that does not mean what it says is worse than none. |
| `preview parity` | ~0.0018 | Above 0.02 means something in the mark path is measured in pixels. |
| `cost` | ~105-130ms with a mark, +12 to +25ms over the same beat without one | Past ~60ms of difference the compositor has stopped cropping to the mark and is working over the whole frame again — which is where it started, at +287ms. Both numbers move with what else is running on the machine; the difference is the one to read. |

To prove a check still bites rather than having quietly stopped firing, break it
on purpose and confirm it fails: change `_mark_frame`'s `shown_time` to
`t` in `templates.py` and watch the placement check name the wrong source frame;
or return `tracking.badge_quad(...)` from `mark.place` and watch the perspective
check report a taper of 1.000. Put both back.

Then open the review page **in a real browser**, where the two rendered frames
are the half a person reads:

```
backend\outputs\_brand_mark\review.html
```

The magenta badge should be sitting *on* the grey panel in both, and in
`perspective.png` its left edge should be taller than its right, matching the
panel it is on.

**2. The manual half.** Leave a kit behind with `brand_mark_demo.py --keep-kit`
(it builds `_demo_mark`: two tracked plates, one still, one mark, and four tags
including a deliberately untrackable one), start both servers, open the Brand
lane and pick **Northbound Coffee (footage with targets)**. Press **Example
copy**, then **Cast this brief**, then **Open in the editor** and click the first
beat.

Every row below was walked in a browser when this phase closed; two of them are
here because doing that is what found the bug.

| Check | Do this | Expect |
|---|---|---|
| A mark needs footage | Look at **Mark on the footage** — the cast puts a still behind the hook | `· needs a clip backdrop`, and a line saying to put a clip behind the beat |
| The panel follows the DRAFT, not the document | Set **Backdrop** to `broll / wall · 3.0s` without applying | The panel fills in immediately: `too_tight · surface · not trackable` greyed out, `matte_face` and `wall_face` at `3.0s` |
| A rejection is legible | Hover `too_tight` | The reason from the trackability gate — 2 features where 45 are needed, and enlarge the box |
| Attaching one | Pick `wall_face`, then `logo / mark` in the second picker | Three placement buttons, two nudge sliders and a size slider appear |
| The draft is drawn | Wait a moment | The frame on the left redraws with a magenta badge on the grey panel — over the *drafted* plate, which is not in the document yet |
| Placement is a vocabulary | Press **above** | The badge moves above the panel and gets smaller. Three buttons, no coordinates |
| The drift correction | Drag **across** to -0.35 | The badge moves about a third of the panel's width left, within a moment of letting go |
| A draft is not an apply | Press **Escape**, reopen the beat | Everything is back where it was and `timeline.json` never changed |
| Applying | Set it up again and press **Apply** | The beat's tile redraws with the badge; `timeline.json`'s beat gains `"mark": {"asset": "brand:mark", "target": "wall_face", "placement": "on", "offset": [-0.35, 0.15]}` |
| Reopening keeps it | Open the beat again | Both pickers, the placement button and both sliders show what was applied |
| It moves | **Play beat** | The badge stays on the panel while the panel travels across frame |
| The fixture's two warnings | Read the beat's report | `runs 3.00s under a 4.07s beat` for the plate, `off screen for 1.07s` for the mark — the same failure from two sides — plus `has no transparency … reads as a sticker`, which is true: the fixture mark is a rounded rectangle, and that check has no other live case |
| Swapping the plate takes it | Set Backdrop to `broll / panel`, **Apply** | The report says `mark dropped — its footage changed`, and the panel is empty |
| A locked beat refuses | Lock the beat, try to change the mark | Every control in the panel is disabled, and an edit sent anyway comes back `locked, left alone` |
| The whole video | **Preview** | `preview.mp4` at 360x640 with the badge riding the panel through the hook |

**3. The API half**, with the backend up, `$id` a job id and `_demo_mark` on
disk:

```
curl "http://127.0.0.1:8000/api/brand/kits/_demo_mark/clips/wall/targets"
curl -X POST "http://127.0.0.1:8000/api/brand/kits/_demo_mark/clips/wall/targets" -H "Content-Type: application/json" -d "{\"target\":\"tiny\",\"box\":[0.30,0.46,0.34,0.52]}"
curl -X POST "http://127.0.0.1:8000/api/brand/jobs/$id/edit" -H "Content-Type: application/json" -d "{\"edits\":[{\"beat\":\"hook\",\"mark\":{\"asset\":\"brand:mark\",\"target\":\"wall_face\",\"offset\":[9,0]}}]}"
curl -X POST "http://127.0.0.1:8000/api/brand/kits/_demo_mark/clips/shelf/targets" -H "Content-Type: application/json" -d "{\"target\":\"x\",\"box\":[0.1,0.1,0.5,0.5]}"
```

The listing must carry `usable`, `seconds` and `rejected` on **every** row — one
shape, whether the target passed or not, because the kit endpoint and the job
state both answer this question and a picker cannot tell which of them it got.
Tagging the tiny box must answer **200** with `rejected` set — not a 4xx, because
the tag was made and the reason is a thing to act on. The edit must be **refused
by name** for the out-of-range offset and leave the document untouched. Tagging a
*still* must answer **400** saying a mark tracks moving footage.

Two more worth running when the loupe is what changed:

```
curl -X POST "http://127.0.0.1:8000/api/brand/jobs/$id/beats/hook/mark_still.png" -H "Content-Type: application/json" -d "{\"mark\":{\"asset\":\"brand:mark\",\"target\":\"wall_face\",\"placement\":\"on\"},\"bg\":\"brand:wall\",\"at\":0.5}" -o draft.png
curl -X POST "http://127.0.0.1:8000/api/brand/jobs/$id/edit" -H "Content-Type: application/json" -d "{\"edits\":[{\"beat\":\"hook\",\"bg\":{\"asset\":\"brand:wall\"},\"mark\":{\"asset\":\"brand:mark\",\"target\":\"wall_face\"}}]}"
```

`draft.png` must have the badge in it **with `bg` passed and not without it** —
that is the drafted plate travelling with the drafted mark, and dropping it
renders a beat with no footage under it. The edit must apply both in one object,
in that order, for the same reason copy is checked against the template a beat
will have.

### Phase 10 — the generation workspace

**1. The automated half.**

```
.venv\python.exe backend\scripts\brand_workspace_demo.py
```

Must print `OK:` and exit 0. Two console lines carry numbers:

| Line | Expect | If it moved |
|---|---|---|
| `gallery: 4 candidates in …s (28 contact-sheet frames)` | ~2-3s | Past ~6s and a generate has stopped being something you press to explore. The frame count is beats x candidates. |
| `clip on demand: …s first, …ms cached` | ~4s first, ~0ms after | A second ask that costs the same as the first means the clip is not being kept, and a grid of four would then cost four renders every time somebody looked. |

The gate's other half is the one worth understanding before changing anything
here: `check_editor_intact` asserts that a locked beat is still refused, an
unknown edit key is still refused *by name*, an ordinary edit still applies, and
`critique.EDIT_KEYS` still holds everything it held. It is checking that the
layer in front did not take anything away, which is the failure mode this phase
actually has.

To prove a check bites: delete `"assets"` from `critique.EDIT_KEYS` and confirm
the drop-rule panel fails rather than the vocabulary one; then put it back.

**2. The manual half.** Leave a kit with a product and a logo in it
(`brand_cast_demo.py --no-video --keep-kit` builds `_demo_cast`), start both
servers, open the Brand lane, pick **Northbound Coffee**, press **Fill every
field with the example copy**, then **Cast this brief** — which now lands on the
options rather than the light table.

| Check | Do this | Expect |
|---|---|---|
| The kit is present | Look left | A rail of every usable asset, clips marked `clip`, product and logo among them |
| Four candidates | — | `Current` plus `Option 1..3`, each a strip of beat frames, each with a line saying how it differs |
| The incumbent is real | Compare `Current`'s strip with the light table | The same frames — it is the document, not a re-cast of it |
| A candidate moves | **Play** on an option | A player, the document's length, at 360x640; press again and it is instant |
| Generating changes nothing | Note `timeline.json`'s bytes, press **Generate four more** | Byte-identical. Only **Use this** writes |
| A backdrop drop | Drag a b-roll plate over any beat | The tile says `as backdrop`; release and the report line says `backdrop asset -> brand:…` |
| A product drop where it is drawn | Drag `tin` over the `offer` beat (a product callout) | The tile says `as product`, and the beat entry gains `assets: {product: …}` |
| A drop where it is not | Drag `mark` (logo) over a stat card | The tile turns amber and says `needs Logo sting`; releasing changes nothing and the report says why |
| A drop on another option | Drag onto a tile that is not `Current` | It is adopted first, then edited — an edit must never land on a document you are not looking at |
| Nothing was taken away | **Use this**, then open a beat | The loupe, with template, copy, backdrop, move, transition, length, lock, drop — all of it |
| The way back | **Options** in the light table's header | Back to the candidates, same job |
| The suggestion | On the brief, set Format to `— let the copy suggest one —`, write a sentence, **Write copy** | The picker fills itself in with a structure and the reason appears under it (needs a Groq key) |

**3. The API half.** With the backend up and `$id` a job id:

```
curl -X POST "http://127.0.0.1:8000/api/brand/jobs/$id/gallery" -H "Content-Type: application/json" -d "{\"count\":4}"
curl -o NUL -w "%{http_code} -> %{redirect_url}\n" "http://127.0.0.1:8000/api/brand/jobs/$id/gallery/1/clip.mp4"
curl -X POST "http://127.0.0.1:8000/api/brand/jobs/$id/gallery/1/adopt"
curl -X POST "http://127.0.0.1:8000/api/brand/jobs/$id/edit" -H "Content-Type: application/json" -d "{\"edits\":[{\"beat\":\"hook\",\"assets\":{\"product\":\"brand:tin\"}}]}"
```

`gallery` must answer with `candidates[0].current == true` and leave the document
alone. `clip.mp4` must answer **302** and the file behind it must serve a **206**
for a `Range` header. `adopt` on the variant that is already current must come
back `changed: false`. The last one must be **refused by name** on a beat whose
template draws no product, and the refusal must name the template that does.

---

### Phase 9 — the format library and save-as-format

**1. The gate.**

```
.venv\python.exe backend\scripts\brand_format_demo.py
```

Contact sheets by default and about **11 seconds**; `--video` renders all eleven
formats and takes several minutes, which is what you want the first time a format
is added and never again. It must print `OK: 11 format(s) cast clean, and a video
saved back into the library` and exit **0**. The numbers to read:

- `library: 11 format(s)`, every row marked `ok`, each with its span and its role
  sequence. A row marked `FAIL` names which of the static properties broke.
- Each format then casts at its widest copy — 5 to 9 beats, 13 to 24 seconds —
  with **zero loader repairs and no lint errors**. Cast *notes* are expected and
  are printed: the first backdrop beat of every format lands on the fixture's
  clip, so every format reports "the backdrop is a clip, so the footage supplies
  the move instead". That note disappearing would mean the derived-move path
  stopped firing.
- `cast 11 format(s) in ~11s`.

To prove a check bites, one at a time and put each back:

| Break this | The gate must say |
|---|---|
| Add `"fg": "logo"` to `spec-sheet`'s `spec` role | `asks for a logo but none of stat_card, bullet_build, comparison draws one` |
| Change a template id in any format to `stat_carrd` | `loads with a repair: unknown template` |
| Copy `three-reasons.json` to another slug unchanged | `has the same roles as 'three-reasons'` |
| Delete two format files | `the library holds 9 formats; Phase 9's deliverable is at least 10` |
| In `formats._role_doc`, record the motion for clip beats too | `a beat on footage pinned motion 'hold' on its role` |
| In `_role_doc`, drop the `stills > 1` condition on the motion vote | `one still beat pinned motion 'pan_left' on its role` |
| In `_role_doc`, require only that the motions agree, not that they cover every beat | `a repeated role whose beats used different moves recorded ...` |
| In `_role_doc`, set `fg` without the `templates.draws()` check | `a product on a template that draws nothing became fg='product'` |
| Round weights to zero decimals | `the derived weights do not reproduce the pacing` |

**2. The manual half.** Build a kit and leave it
(`brand_cast_demo.py --no-video --keep-kit` gives `_demo_cast`), start both
servers, open the Brand lane.

| Check | Do this | Expect |
|---|---|---|
| The library is eleven | Brief step, open the Format picker | Eleven structures, each with its own one-line description |
| A format authors a form | Pick `countdown`, then `spec-sheet` | The copy fields change shape with the format — roles, repeats and slot names all follow the file |
| The shortest one | Pick `quick-tip`, set the length to 10s | It casts four beats and does not complain about being too short; the others shed at that length |
| The inverted one | Pick `offer-first`, set the length to 9s | The offer is beat one and survives; the notes name what was dropped from the back |
| The model can pick | Set Format to `— let the copy suggest one —`, write a sentence, **Write copy** | A structure is chosen from all eleven and its reason appears under the picker (needs a Groq key) |
| Save as format exists | Cast anything, then **Save as format** in the light table header | A panel with a name, a label, a "when to reach for it" and a live preview of the roles |
| The preview is live | Type a different name | The role list and the notes redraw; nothing is written yet |
| What did not travel | Read the notes | At least the "every role is required" line and the "copy stayed with the video" line; on a clip beat, the footage-move line |
| A hand edit reaches it | Open a beat, switch its template, nudge its length, Apply, then **Save as format** | The role's candidate list has the new template and its weight has moved |
| It refuses a taken name | Name it `before-after` | An amber banner, and the button reads **Replace it** rather than **Save format** |
| It normalises rather than nags | Type `My Format` in the name field and tab out | It becomes `my-format` |
| It actually lands | Save under a new name, go back to the Brief, reopen the picker | The new structure is in the list and casts |
| Nothing else moved | Compare `timeline.json` before and after saving | Byte-identical — saving is the one mutating call that does not touch the document |

Delete the format you saved from `backend/assets/formats/` when you are done, or
the other gates will cast against it.

**3. The API half.** With the backend up and `$id` a job id:

```
curl -X POST "http://127.0.0.1:8000/api/brand/jobs/$id/save_format" -H "Content-Type: application/json" -d "{\"slug\":\"scratch-one\",\"dry_run\":true}"
curl -X POST "http://127.0.0.1:8000/api/brand/jobs/$id/save_format" -H "Content-Type: application/json" -d "{\"slug\":\"scratch-one\"}"
curl -X POST "http://127.0.0.1:8000/api/brand/jobs/$id/save_format" -H "Content-Type: application/json" -d "{\"slug\":\"scratch-one\"}"
curl -X POST "http://127.0.0.1:8000/api/brand/jobs/$id/save_format" -H "Content-Type: application/json" -d "{\"slug\":\"../evil\"}"
curl "http://127.0.0.1:8000/api/brand/formats"
```

The dry run must answer `"saved": false` and write no file. The first real save
must answer `"saved": true` with a path. The second must be **400** naming the
collision, not a silent overwrite. The bad slug must be **400**. `formats` must
then list twelve, including `scratch-one` — delete it afterwards.

### Phase 7b — tagging in the browser

**1. The gate.** `brand_mark_demo.py` carries it, against the same ground-truth
plates as the rest of Phase 7:

```
.venv\python.exe backend\scripts\brand_mark_demo.py
```

Must print `OK` and exit **0**, with the line
`browser tagging: 60 frames from 30, 0.2px mean; wrong start: 121.0px off at frame 30`
(numbers to within a few tenths). The first half is a box drawn on the served
still of frame 30, tagged from the frame the still reported, tracked against
ground truth. The second half is the same box tagged as though it were drawn on
frame 0 — it has to be far off, or the fixture has stopped telling a right start
from a wrong one and the first number proves nothing. It also checks the kit
detail's `fps`/`frames`, that every frame asked for is the frame reported (and
past the end clamps to the last), that the still's pixels are that frame, the
strip for a usable and a rejected tag, three refused names, and that a delete
removes the cached track. The strip is written to
`outputs/_brand_mark/track_strip.jpg` and shown on the review page.

To prove it bites: in `mark.tag`, replace `start=int(start)` with `start=0` in
the `draft` and `solved` targets — the drawn box must then fail with
`the drawn target's track begins at frame 0`.

**2. The manual half.** `brand_mark_demo.py --keep-kit` leaves `_demo_mark`
(two clips, `wall` and `panel`, and a `mark` logo). Start both servers, cast
`quick-tip` against **Northbound Coffee (footage with targets)** with the example
copy, open the editor, click the hook.

| Check | Do this | Expect |
|---|---|---|
| The door | Set the backdrop to `broll / wall` | **Tag a region…** under "Mark on the footage" |
| The panel | Click it | A frame of the clip, a frame slider, name, finish, Surface/Subject, and the tags already on this clip with their verdicts |
| The frame is the decoder's | Drag the slider to 30 | The label reads `FRAME 30 · 1.00s` — the number comes back from the server |
| Drawing | Drag across the textured panel | A purple box follows the pointer |
| Tracking | Name it `Wall_Panel`, **Track it** | A green box, "wall_panel tracks for 2.0s from 1.00s · ~110 features · planar, multiply", and a six-frame strip with the outline holding on the panel |
| Normalised, not rewritten | Read the list | `wall_panel`, not `Wall_Panel` |
| Refused | Name it `van side`, **Track it** | A red banner naming the rule; nothing tagged |
| Re-tag | Same name again | The button reads **Re-tag it** and says every beat using it moves |
| A rejection explains itself | **Show** on `too_tight` | An amber box, the reason ("only 2 trackable features… enlarge it"), and its strip |
| Escape is the tagger's | Press Escape | The tagger closes; the loupe stays |
| It is offered | Open the mark picker | `wall_panel · surface · 2.0s` |
| It renders | Pick it and the `mark` logo, **Apply** | The hook's frame shows the mark on the panel; the tile counts a `mark_gap` warning because the track covers 2s of a 6s beat |

Every row above was walked in a browser when this phase closed. Walking the last
one found a pre-existing fault: the light table's report said **Every check
passes on the current document** over four warnings, because it lists only
document-level issues and a beat's own sit on its tile. It now says how many are
on the beats.

**3. The API half.** With the backend up:

```
curl -s -D - -o frame.jpg "http://127.0.0.1:8000/api/brand/kits/_demo_mark/clips/wall/frame.jpg?frame=30" | findstr X-Frame
curl -X POST "http://127.0.0.1:8000/api/brand/kits/_demo_mark/clips/wall/targets" -H "Content-Type: application/json" -d "{\"target\":\"Scratch_One\",\"box\":[0.25,0.28,0.62,0.72],\"kind\":\"surface\",\"start\":30}"
curl -o strip.jpg -w "%{http_code}\n" "http://127.0.0.1:8000/api/brand/kits/_demo_mark/clips/wall/targets/scratch_one/track.jpg"
curl -X POST "http://127.0.0.1:8000/api/brand/kits/_demo_mark/clips/wall/targets" -H "Content-Type: application/json" -d "{\"target\":\"van side\",\"box\":[0.25,0.28,0.62,0.72]}"
curl -X DELETE "http://127.0.0.1:8000/api/brand/kits/_demo_mark/clips/wall/targets/scratch_one"
```

`X-Frame: 30`. The tag answers with `"id": "scratch_one"` and `"usable": true`.
The strip answers **200**. `van side` is **400** naming the rule. The delete
answers `"removed": true`.

### Phase 8 — reference extraction

**1. The gate.**

```
.venv\python.exe backend\scripts\brand_reference_demo.py
```

About **30 seconds**. Must print `OK: the reel was measured to the frame, read
through one door, and only its shape reached the library` and exit **0**. The
lines to read:

| Line | Expect | If it moved |
|---|---|---|
| `measure: 549 frames, 18.30s in …s` | ~1.5s, 8 boundaries: five cuts at 2.0-3.6, a fade at 7.0, a dip at ~9.48, a cut at 16.5 | Anything extra is in-shot motion read as a boundary |
| `ingest: … 7 beats` | B2 holds shots 2-5; B5 and B6 are shot 8 split | A montage that became four beats, or a 7s beat |
| `option: 718 frames at 30fps` / `preview: 359 frames at 15fps` | Both list `whip_left, whip_right, push_up, push_down, fade, dip_to_black, cut, dip_to_white` in that order | The first thing to break when the detector is tuned on one frame rate |
| `reads back as: hook > step > payoff > credit > signoff` | `how-its-made`'s roles | A boundary lost or invented upstream |
| `derived zz-reference-hostile: your-coffee > proof > offer > brewlinefreshnes > signoff` | Role names cut to two words and 16 characters | A sentence arriving in the file as a role id |

`--live` also asks the real vision model to read the fixture and the own render
and prints its labels and a `n/9 shapes match` line. It is reported, never a
failure — a model's opinion is not a regression — and it costs two reads, which
at the vision model's per-minute cap may 429 on the second.

To prove a check bites, in `extract.py`, one at a time, and put each back:

| Break this | The gate must say |
|---|---|
| `CUT_MIN = 0.10` | `missed the cut at 19.76s` — two scrimmed plates differ by 0.057 at a switch |
| `CUT_PEAK = 0.0` | `found a cut at 13.533s` — the pan onset |
| `CUT_COVERAGE = 0.0` | `found a cut at 11.000s` — the card of type popping in |
| `COVERAGE_MIN = 0.0` | `a fade at 8.300s is inside a beat` — a template's type fading in |
| `BLEND_RESIDUAL = 0.0` | `the fade at 7.00s was measured as cut` |
| `MOVE_MAX_SECONDS = 9.0` | `found a cut at 8.017s` — the punch-in zoom |
| `RUN_CORE = 0.0` | `own render at 15fps: missed the push_up` |
| `GRAD_MIN_FRAMES = 3` | `own render at 15fps: missed the whip_left` |
| `SLIDE_FIT = 0.0` | `the whip_left at 2.34s was measured as cut` |
| `if False and i + 1 < n` in `_cuts` (no shouldered deferral) | `own render at 15fps: the whip_right at 5.20s was measured as cut` |
| `MAX_ROLE_CHARS = 60` | `one run-on word as a role is cut` |
| `if False:` in `_drop` | `the uploaded reel is still on disk` |

**2. The manual half.** Build a kit and a reel to drop in: run the gate once
with `--keep-kit` (leaves `_demo_reference`), then render a reel into `outputs/`
— any preview of any job works, and this lane's own `preview.mp4` at 15fps is the
harder case. Start both servers, open the Brand lane.

| Check | Do this | Expect |
|---|---|---|
| The door exists | Under the Format picker | **New format from a reference…** |
| The upload is measured | Open it, drop the reel | Within seconds: a contact sheet, `N shots → M beats`, and "what measuring found" — the first cut, the ratio, which transitions |
| The reel is gone | Look in `backend/outputs/_references/<id>/` | `reading.json`, `labels.json`, `sheet.jpg`, `frames/` — **no video file** |
| One row per measured beat | Scroll the beats | Each row: its frame, its span, its shot count and what it cuts out on. No way to add or remove a row |
| Labels start as a guess, and say so | Before touching anything | "labels guessed from position" and a note that nobody has read the frames |
| The preview is live | Rename B2-B6 to `step` | "What gets saved" collapses them into one `step` role, `up to 5` |
| A sentence is not a role | Type `Stale In Nine Days Flat` as a role | An amber line: cut to `stale-in` — a role names a job, not a line |
| A foreground only where it is drawn | Set a beat to Quote card, on top: product | The derived role does not carry the product, and a note says quote_card draws none |
| The model reads it | Optional hint, **Read** (needs a Groq key) | The table refills, "labels from the model", and the model's one-line reading as a note. A second read within a minute may be refused by the tier's token cap |
| It saves | Name it, **Save format** | "Saved as …", then **Use it** |
| It is in the library | **Use it** | The panel closes, the picker shows the new format and the brief form has its roles |
| It casts | **Example copy**, **Cast this brief** | Four candidates, no cast errors |
| A taken name | Reopen, drop again, name it `before-after` | Amber banner and **Replace it** |

Walked in a browser when this phase closed, on a 15fps nine-beat preview: the
door, the upload, one row per beat with every transition named, the live
preview collapsing a run, the role cut to `stale-in`, save, **Use it** selecting
the new format, and a cast into it. **Not clicked**: **Read** (the model path was
run against the real model through the gate's `--live`, not through the button),
the foreground row and the taken-name row — the derivation and `formats.save`
behind them are the gate's and Phase 9's, and the panel only renders what they
answer. Walk those three the first time this panel changes.

Delete the saved format from `backend/assets/formats/` and `outputs/_references/`
when you are done.

**3. The API half.** With the backend up:

```
curl -F "file=@reel.mp4" http://127.0.0.1:8000/api/brand/references
curl -X POST "http://127.0.0.1:8000/api/brand/references/$ref/derive" -H "Content-Type: application/json" -d "{\"slug\":\"scratch-reel\",\"dry_run\":true}"
curl -X POST "http://127.0.0.1:8000/api/brand/references/$ref/derive" -H "Content-Type: application/json" -d "{\"slug\":\"scratch-reel\",\"dry_run\":true,\"labels\":{\"beats\":[{\"beat\":1,\"shape\":\"nope\"}]}}"
curl -X POST "http://127.0.0.1:8000/api/brand/references/$ref/read" -H "Content-Type: application/json" -d "{\"guidance\":\"\"}"
curl -X POST "http://127.0.0.1:8000/api/brand/references/$ref/derive" -H "Content-Type: application/json" -d "{\"slug\":\"../evil\"}"
curl "http://127.0.0.1:8000/api/brand/references/not-an-id"
```

The upload must answer with `reading`, `labels`, `sheet_url`, `frames`, `choices`
and `ai`, and leave nothing in `_incoming/`. A non-video upload must be **400**
and also leave nothing. The dry run must answer `"saved": false` and write no
file. The bad shape must come back in `label_notes` as `'nope' is not a template`.
`read` needs a key and answers **400** naming the reason without one. The bad slug
must be **400**, the bad id **404**. These are the gate's `check_api`, so the gate
already runs every one of them.


### Phase 11 — trend packs

**1. The gate.**

```
.venv\python.exe backend\scripts\brand_pack_demo.py
```

About **35 seconds**. It must print `PASS: every pack dresses every format, and
only dresses it` and exit **0**. The numbers to read:

- `library:` lists three packs, each with its cut map, its moves, `band=-` and
  `bed=-`. None of the shipped packs sets a band or a bed.
- `skin over structure:` lists each pack with `11 formats, 0 failure(s)`.
- `hostile pack:` prints **eleven** notes. Fewer means a note path stopped firing.
- `restyle:` shows the cuts before and after, and `"overwritten": ["proof_1"]`.
  In `after`, the second cut is still `fade`: that beat is locked, and the last
  cut becomes `whip_right` because the locked beat's `fade` still counted in the
  rotation.

`--video` also renders a preview of the workhorse in each pack. `--keep-kit`
leaves `_demo_pack` and the four `_demo_*` fixture packs on disk, and the
fixtures will then show up in the app's pack picker.

To prove a check bites, break one of these at a time and put it back:

| Break this | The gate must say |
|---|---|
| Make `Pack.restyle` return `list(cuts)` | `beat offer cuts 'fade', pack says 'whip_left'` and `restyle to snap-cut changed no cut at all` |
| In `cast._Wardrobe.__init__`, ignore `motions` | `moves 'pull_out', outside the pack's ['pan_left', 'pan_right', 'push_in']` |
| In `cast._Wardrobe.backdrop`, drop the `(template, move)` preference | `x how-its-made: lint error step_2+step_5: these two beats render the same frame` |
| Set `raw-ugc`'s motions to `["hold", "push_in"]` | the same duplicate, on `raw-ugc x how-its-made` |
| Delete the pack-bed rights check in `lint.check_timeline` | `an uncleared pack bed is not a lint error` |
| In `cast`, let the pack's `bed` win over the sheet's | `sheet bed did not win over the pack's` |
| Copy `snap-cut/` to `snap-cut-2/` unchanged | `wears exactly the same skin as snap-cut` |

**2. The manual half.** Build a kit and leave it (`brand_cast_demo.py --no-video
--keep-kit` gives `_demo_cast`), start both servers, and open the Brand lane.

| Check | Do this | Expect |
|---|---|---|
| The picker exists | Brief step, below the ratio and length | A **Trend pack** picker: none, Quiet luxury, Raw UGC, Snap cut |
| It says what it is for | Pick **Quiet luxury** | Its description appears under the picker |
| The skin reaches the video | Fill with **Example copy**, pick `problem-proof-offer`, cast, **Open in the editor** | The light table header reads `… · problem-proof-offer · quiet-luxury` |
| The cuts are the pack's | Open the hook in the loupe, then the proof | Transition out is `fade` where the format says `whip_left`, then `dip_to_black` where it says `push_up` |
| It restyles | Light table, **9:16** button (document settings), **Trend pack** → **Raw UGC** | Header changes to `raw-ugc`; an info line says templates, plates and lengths are unchanged; both cuts are now plain cuts |
| Not every pack changes every cut | Restyle to **Snap cut** | This three-beat brief keeps the format's `whip_left` and `push_up`: Snap cut only remaps plain cuts, fades, dips and `push_down`. A brief with the optional `problem` beat shows its `fade` becoming a whip |
| Hand work is warned about | Edit a beat's copy, then restyle again | A confirm names that beat before anything happens |
| Locks hold | Lock a beat, restyle | That beat's transition and move stay exactly as they were |
| Back to none | **Trend pack** → **none** | The header loses the pack name and the format's own cuts come back |
| A bed's rights | Copy any pack folder to `mytest/`, add `audio/loop.wav` and `"bed": "loop"`, reload the brief and pick it | An amber banner saying the bed is not cleared; the cast video's report shows a **rights** error naming `pack mytest` |
| An IP trend | Add `"ip": true` to that pack's `pack.json` | A second banner about legal sign-off; the report shows an **ip** warning |
| The cadence reaches the model | With a Groq key, pick **Quiet luxury**, **Write copy** about anything | Copy with no exclamation marks and no hype words (a judgement call, not a gate) |

Delete `backend/assets/packs/mytest/` when you are done.

**3. The API half.** With the backend up and `$id` a job id:

```
curl "http://127.0.0.1:8000/api/brand/packs"
curl -X POST "http://127.0.0.1:8000/api/brand/jobs/$id/restyle" -H "Content-Type: application/json" -d "{\"pack\":\"snap-cut\"}"
curl -X POST "http://127.0.0.1:8000/api/brand/jobs/$id/restyle" -H "Content-Type: application/json" -d "{\"pack\":\"\"}"
curl -X POST "http://127.0.0.1:8000/api/brand/jobs/$id/restyle" -H "Content-Type: application/json" -d "{\"pack\":\"nope\"}"
curl -X POST "http://127.0.0.1:8000/api/brand/cast" -H "Content-Type: application/json" -d "{\"sheet\":{\"format\":\"quick-tip\",\"trend_pack\":\"nope\",\"copy\":{}}}"
```

`packs` must list three, each with `transitions`, `motions`, `rights_confirmed`,
`ip` and `notes: []`. The first restyle must answer with `trend_pack:
"snap-cut"`, `kept` and `overwritten`. The second must answer with `trend_pack:
""`. `nope` must be **400** naming it. The cast with an unknown pack must
**succeed**, with `trend_pack: ""` and a note saying `no trend pack 'nope' is
installed`.

### Phase 12 — narration

**1. The gate.**

```
.venv\python.exe backend\scripts\brand_voice_demo.py
.venv\python.exe backend\scripts\brand_voice_demo.py --live
```

About **25 seconds**, with no key and no network (the synthesiser is a stand-in).
It must print `PASS: every line voiced once, fitted to its beat, and placed where
its beat is` and exit **0**, with `0 failure(s)` on each of document, cast, brief
writer, edit, voicing, fit, placement, lint, reroll and render. It then prints the
final beats with each line's length. The hook shows `line= 0.00s` on purpose: a
reroll put back the sheet's original line, which was never voiced, and the linter
says so. `--live` adds one real Orpheus call and prints `live line: ~3s`. It
needs `GROQ_API_KEY_2` (or `GROQ_API_KEY`).

To prove a check bites:

| Break this | The gate must say |
|---|---|
| In `voice.assemble`, place lines with no lead | `beat hook: line starts at 0.0500s, beat says 0.2500s` |
| Make `voice.fitted_seconds` return `max(1.35, line)` | `beat hook: 1.480s, fitted should be 2.030s` |
| In `compose.narrated`, return `tl.audio` unconditionally | `a narrated preview has no audio stream` |
| Hash `say` in `Job._entry` | `rewording a line changed the beat's thumbnail name` |
| In `Job._fitted`, skip the refit | `after a reroll beat … is no longer fitted to its line` |
| Remove the `if path.exists()` short-circuit in `voice.voice_lines` | `voicing again made 7 call(s) for lines already on disk` |

**2. The manual half.** This costs real Orpheus calls, one per line and a few
cents in total. Build a kit (`brand_cast_demo.py --no-video --keep-kit`), start
both servers, and open the Brand lane.

| Check | Do this | Expect |
|---|---|---|
| A line field per beat | Brief step, any format | Every block has a **Spoken line · optional** box under its copy |
| The AI can write them | With a key, tick **Also write a spoken line for each beat**, then **Write copy** | Every block's spoken line fills in, one sentence each |
| A line alone is not a beat | Fill only the spoken line of an empty repeat block, then cast | That block is not cast (no blank card under a voice) |
| Unvoiced is visible | Cast a brief with lines, open the editor | A **Voice lines · 0/N** button, and each lined beat carries a "has not been voiced yet" warning |
| Voicing | Press **Voice lines** | It reads `Voicing…`, then `N/N`; an info line says N new lines were voiced and fitted; the beat lengths change and the report clears |
| Hear one line | Open a beat in the loupe | **Spoken line** says `voiced, 3.2s of a 3.8s beat` (or similar) with a player under it that plays the line |
| One edit, one call | Reword that line and **Apply** | The count drops to `N-1/N` and that beat gets its warning back; **Voice lines** then says `1 new line, N-1 already on disk` |
| The preview talks | **Preview** | The low-res video plays with the voice, each line starting as its beat arrives |
| A locked beat holds | Lock a beat, shorten it to 1.5s in the loupe first, then **Voice lines** | Its length stays 1.5s; the info line says it is locked and too short; its tile shows the spill warning |
| The voice is a choice | **9:16** (document settings) → **Voice** → another voice | Every line goes back to unvoiced; **Voice lines** re-voices them all; switching back costs nothing |
| A reroll keeps the fit | **Reroll unlocked** | Beats come back fitted to their lines, with no `Voicing…` step |
| The render carries it | **Render** | `final.mp4` has the voice; `final_voice.wav` sits beside it in the job folder, and `preview_mixed_voice.wav` is untouched |

**3. The API half.** With the backend up and `$id` a job whose beats have lines:

```
curl -X POST "http://127.0.0.1:8000/api/brand/jobs/$id/voice" -H "Content-Type: application/json" -d "{\"fit\":false}"
curl -X POST "http://127.0.0.1:8000/api/brand/jobs/$id/voice" -H "Content-Type: application/json" -d "{}"
curl -X POST "http://127.0.0.1:8000/api/brand/jobs/$id/edit" -H "Content-Type: application/json" -d "{\"edits\":[{\"beat\":\"hook\",\"say\":\"A new line.\"}]}"
curl -X POST "http://127.0.0.1:8000/api/brand/jobs/$id/document" -H "Content-Type: application/json" -d "{\"voice\":\"diana\"}"
curl "http://127.0.0.1:8000/api/brand/vocabulary"
```

The first call must voice every line (`voiced.voiced` lists them) and leave every
beat's length alone. The second must voice nothing (`voiced.cached` lists them
all) and change the lengths. The edit must answer `applied: ["beat hook:
line"]`. The voice switch must answer with `voice: "diana"` and every beat
`voiced: false`. `vocabulary` must carry `voices`. A job with no lines must answer
`voice` with **400**, `no beat has a line to voice`.


### Phase 13 — the studio shell, Brands, Videos and the sample brand

**1. The gates.**

```
.venv\python.exe backend\scripts\brand_sample_kit.py
.venv\python.exe backend\scripts\brand_studio_demo.py
```

The sample kit takes about **seven minutes** the first time (SDXL paints ten
images) and seconds after that. It must end with `health 100/100` and `OK:
sample brand ready`. `brand_studio_demo` takes about **15 seconds**. It must
print `0 failure(s)` for setup, health, casts, videos and router, then
`sample brand: 13 assets, health 100`, then `PASS: the studio's setup surfaces
make the same kit a file manager would`. Its setup line lists the five fixture
uploads and where each landed: `forced->broll, kitchen_plate->broll, pour->broll,
wordmark->logo, tin_hero->product`. `forced` was uploaded into product and then
moved.

To prove a check bites:

| Break this | The gate must say |
|---|---|
| In `kit.add_asset`, skip the `suggest_role` move | `'wordmark.png' sorted into 'broll', expected 'logo'` |
| In `kit.add_asset`, drop the `_2` collision loop | `'Kitchen Plate.jpg' stored as 'kitchen_plate', expected 'kitchen_plate_2'` |
| In `kit._files`, return no extras | `a clip's tag sidecar did not travel with it` |
| In `kit.load`, stop skipping dot-folders | `the trash folder produced loader notes` |
| In `kit.update_manifest`, rebuild the manifest from scratch | `a save from the page dropped a hand-added manifest key` |
| In `job.list_jobs`, drop the underscore filter | `a job cast against a gate's underscore kit is listed as a video` |
| In `voice.sample`, drop the cache check | `a voice sample was synthesised 2 times for two asks` |

**2. The manual half.** Build the sample brand, start both servers, open the
Brand lane.

| Check | Do this | Expect |
|---|---|---|
| It is a studio | Click **Brand** | The sidebar shows the brand switcher (Northbound Coffee (sample)), Home, Videos with a count, Brands, Copy a style, Write a brief |
| Home is the composer | Look at Home | "What are we making for Northbound Coffee?", a prompt box, chips for Format, Trend, the four ratio shapes, Length, Voice (`troy (brand)`) and Spoken lines on, and four start cards |
| Health is visible | The right-hand card | `Northbound Coffee · kit health`, `Ready 100%`, six green lines |
| One sentence makes a video | Type a sentence, pick **Snap cut**, **Make directions** (needs a Groq key) | "Writing and casting…", then the options screen; the sidebar gains an "Open video" group named after the hook |
| The copy is the copy | On the options screen, **Edit the brief** | The brief form with every field the AI wrote, the format and Snap cut preselected, and a spoken line on every block |
| Trends are pickable | Home, **Ride a trend** | Three cards with descriptions and their cuts; clicking one sets the Trend chip |
| No key, no dead button | Remove the key from `.env`, reload | The button reads **Write the copy** and opens the brief form with the chips' values |
| Brands shows the kit | **Brands** | The kit name, a Sample brand tag, Rights confirmed on, tabs Assets 13 / Voice and tone / Footage targets 1, grouped tiles with green ticks, the clip playing on hover with a `▶ 6s` badge |
| Upload sorts | Drop a landscape photo and a transparent wide PNG on the drop zone | A result list saying which went to B-roll and which to Logos; tiles appear in those groups |
| A bad file is named | Drop a `.txt` with them | Its own line: "not an image or a video this lane can use"; the others still land |
| Move keeps it | Hover a tile, change its role in the menu | It moves group; its name is unchanged |
| Remove is recoverable | Hover a tile, trash icon, confirm | It leaves the grid; the file is in the kit's `.trash/` folder on disk |
| A new brand | **New brand**, type a name, **Create** | An empty kit with health 0% and a red rights line; the switcher lists it |
| Voice samples | Voice and tone tab, press play on a voice | A spinner the first time (one Orpheus call), then the sample plays; the second press plays at once |
| Tone and rules | Add and remove a tone word and a "Never" rule | They persist after a reload; `brand.json` holds them |
| Footage | Footage targets tab | The clip, playing on hover, with **Tag a target**, which opens the Phase 7b tagger |
| Videos | **Videos** | Your videos with titles and thumbnails, a This brand / All brands toggle and a search; no `_demo` gate videos |
| Reopen | Click a video | The editor opens on it, and the sidebar's Open video group appears |
| Close | **Close** in the sidebar | Back to Home with no open video |

Delete any brand you created from `backend/assets/brands/` when you are done.

**3. The API half.** With the backend up:

```
curl -X POST http://127.0.0.1:8000/api/brand/kits -H "Content-Type: application/json" -d "{\"name\":\"Scratch Roasters\"}"
curl -F "files=@plate.jpg" -F "files=@notes.txt" http://127.0.0.1:8000/api/brand/kits/scratch-roasters/assets
curl -X POST http://127.0.0.1:8000/api/brand/kits/scratch-roasters/assets/plate/move -H "Content-Type: application/json" -d "{\"role\":\"product\"}"
curl -X PATCH http://127.0.0.1:8000/api/brand/kits/scratch-roasters -H "Content-Type: application/json" -d "{\"voice\":\"gravel\"}"
curl -X DELETE http://127.0.0.1:8000/api/brand/kits/scratch-roasters/assets/plate
curl http://127.0.0.1:8000/api/brand/jobs
curl http://127.0.0.1:8000/api/brand/voices
```

Create answers with the kit and a `health` block scoring 0. The upload answers
`added: [plate]` and `refused: [notes.txt]` with the reason. The move answers
with `plate` under `product`. The bad voice is **400** naming the six voices. The
delete answers with a `note` pointing at `.trash/`. `jobs` lists titles and
thumbnails and no underscore-kit jobs. `voices` lists six, each with a
`sample_url` or `null`. The gate runs every one of these through a TestClient.

### Phase 14 — Directions that differ

**1. The gate.**

```
.venv\python.exe backend\scripts\brand_directions_demo.py
```

About **80 seconds** (one preview render, many generates). It prints one line
per line-up and must end with `OK: no two directions are the same video, and
each says how it differs`:

```
  no kit (bare): 4 directions, left out as duplicates: none
  no kit (short): 3 directions, left out as duplicates: ['snap-cut']
  plates: 4 directions
  templates: 2 directions
  trend: 4 directions
  voice: 4 directions
  structure: 4 directions, 3 stubbed model call(s)
```

`templates: 2` is correct: the fixture's copy has exactly one tie
(`bullet_build` and `ranked_list` both read `{title, items}`), so the current
video and one alternative are all there is. `short` has to stay short. If a
change to the packs makes Snap cut differ on that brief, the gate fails and
asks for a fixture that still reaches the short path. `review.html` shows every
line-up as cards: the first beat, the cuts as words, and the chips.

To prove a check bites:

| Break this | The gate must say |
|---|---|
| In `gallery.build`, stop refusing a fingerprint already seen | `no kit: candidates ... are the same video - the gallery showed a duplicate` |
| In `Job.adopt`, drop `self.sheet = dict(cand.sheet)` | `adopting a trend direction did not write its pack into the sheet` and `a reroll after adopting quiet-luxury went back to ''` |
| In `cast`, pick templates by `variant` instead of `ties` | `plates: candidate ... templates same=False` and `templates: nothing came back against a kit with seven plates and a tie` |
| In `gallery.vary`, let Templates turn the plates too | `templates: candidate ... plates same=False` and `vary strong: ... changed a plate, which strong does not turn` |
| In `Job._restructure`, skip the cache | `regenerating structure called the model again (3 calls) instead of reading the cache` |
| In `Job.gallery`'s sweep, drop the `st_mtime >= started` guard | `an older generate finishing late swept 3 candidate(s) of the newer line-up` |

The Phase 10 gate, `brand_workspace_demo.py`, now uses candidate keys and must
still end `OK: options in front, the editor intact behind, ...`.

**2. The manual half.** Build the sample brand if you have not
(`brand_sample_kit.py`), start both servers, open the Brand lane and make a
video on Home (or open one from Videos), then **Directions** in the sidebar.

| Check | Do this | Expect |
|---|---|---|
| Axes are visible | Look above the cards | `Vary` and five switches. Trend and Templates are on the first time |
| A dead axis says why | Hover a struck-through switch | A tooltip with the reason, e.g. "every unlocked beat's copy fits exactly one template" |
| Cards differ | Look at the four cards | Current, then `A · Quiet luxury`, `B · Raw UGC`, `C · Snap cut`. Each has different cuts written under its strip, and chips such as `Trend: Raw UGC` and `2 new moves` |
| Hover plays | Rest the mouse on a card's large still | After about a quarter second, `Rendering preview…` for roughly five seconds, then the candidate plays muted and looped |
| The second hover is instant | Move off and back on | It plays at once. The clip was kept |
| Touch still works | Press the round ▶ on a card | The same as hovering |
| Backgrounds | Switch **Backgrounds** on | Four cards again, now with `4 new backdrops` chips. Reload the page: the switch is still on |
| Subtle | **Subtle** on card A | A banner `Varying A · Quiet luxury — same trend and templates, new backgrounds`. A is second; the rest keep Quiet luxury and its cuts but sit on different plates |
| Strong | **All directions**, then **Strong** on a card | Its variations change trend (and templates where there is a tie); the plates stay |
| Adopting takes the trend | **Use this** on the Raw UGC card | The editor opens, and its header reads `raw-ugc`. Press **Reroll unlocked**: still `raw-ugc` |
| Locks hold | In the editor, lock the hook. Go back to Directions | `hook stays identical in every direction`, with the same hook on every card |
| No kit is honest | Cast a video with no brand, open its Directions | Two or three cards, not four. A dashed box saying Templates and Backgrounds cannot vary and why, that the other combinations were videos already shown, and a **Vary structure** button |
| Structure (needs a Groq key) | Press **Vary structure** | About four seconds, then cards reading `Structure: Quick tip`, `Structure: Spec sheet`, etc. Open one and check the copy kept the facts |
| Structure without a key | Remove the key, reload | The Structure switch is struck through: "needs the AI key" |
| Drag still works | Drag a b-roll plate from the rail onto a beat in any card's strip | `as backdrop` while hovering. After the drop the card is adopted, the edit applies, and the line-up regenerates |

Delete any videos you cast for this from `backend/outputs/` when you are done.

**3. The API half.** With the backend up and a job id `J`:

```
curl -X POST http://127.0.0.1:8000/api/brand/jobs/J/gallery -H "Content-Type: application/json" -d "{\"count\":4}"
curl -X POST http://127.0.0.1:8000/api/brand/jobs/J/gallery -H "Content-Type: application/json" -d "{\"count\":4,\"axes\":[\"trend\",\"plates\"]}"
curl -X POST http://127.0.0.1:8000/api/brand/jobs/J/gallery -H "Content-Type: application/json" -d "{\"count\":5,\"mode\":\"subtle\",\"base\":\"KEY\"}"
curl -X POST http://127.0.0.1:8000/api/brand/jobs/J/gallery -H "Content-Type: application/json" -d "{\"axes\":[\"backgrounds\"]}"
curl -I http://127.0.0.1:8000/api/brand/jobs/J/gallery/KEY/clip.mp4
curl -X POST http://127.0.0.1:8000/api/brand/jobs/J/gallery/KEY/adopt
```

A generate answers with `axes`, `available` (per axis: `label`, `available`,
`why`), `short` (sentences, empty when the count was met) and `candidates`.
Each candidate carries `key`, `letter`, `trend`, `format`, `voice`, `cuts`,
`direction`, `differences` and `clip_url` (null until someone has watched it).
The subtle call answers `base: KEY`, with that candidate second and
`pinned: true`. `backgrounds` is a **400** naming the five axes, because the id
is `plates` and only the label says Backgrounds. The clip is a **302** to
`gallery/KEY/preview.mp4` after about five seconds the first time. The adopt
answers with the job state, whose `trend_pack` and `ties` are the candidate's.

### Phase 15 — the storyboard editor

**1. The gates.** The phase was planned with "the existing gates re-run
unchanged as the proof", and they did: all twelve pass with no edits to any
of them. They prove the backend under the editor did not move. The new one
proves the editor kept every control:

```
.venv\python.exe backend\scripts\brand_editor_demo.py
```

A few seconds (2s measured). It must print:

```
  carry-over: old editor read from git 448a14a: 13 api calls, 3 panels, 4 document keys, 8 edit keys
  9:16: safe [0.04, 0.06, 0.86, 0.8], content [0.14, 0.065, 0.86, 0.795]
  4:5: safe [0.05, 0.05, 0.95, 0.92], content [0.05, 0.057, 0.95, 0.913]
  1:1: safe [0.05, 0.05, 0.95, 0.92], content [0.05, 0.058, 0.95, 0.912]
  16:9: safe [0.05, 0.05, 0.95, 0.88], content [0.05, 0.058, 0.95, 0.871]
  voice lane: hook: a 1.4s line placed 0.25s into its beat, where compose.narrated puts it
```

then `OK: the editor offers everything the light table and loupe did, ...`.
The 9:16 content box starts at 0.14 on the left although the safe area starts
at 0.04. That is correct: `content_box` takes the larger side margin on both
sides so layouts stay centred on the frame. Without git history the gate falls
back to its recorded list and says so.

To prove a check bites:

| Break this | The gate must say |
|---|---|
| In `Inspector.jsx`, rename the `api.brandBeatOptions(` call | `the new editor lost api call(s) the old one had: brandBeatOptions` |
| In `Editor.jsx`, send `accnt` instead of `accent` | `the new editor lost document setting(s) the old one had: accent` |
| In `Inspector.jsx`, make Drop beat send `drop: false` | `the new editor lost edit key(s) the old one had: drop` |
| In `job._frame`, report the safe box as the content box | `9:16: content overlay [...] is not what a real template reports` and `the content box is not centred` |
| In `Job.state`, report `lead` as 0 | `the voice lane draws hook's line at start+0.0, the mixer places it at 0.250s into the beat` |

**2. The manual half.** Start both servers and open any video (Videos, then a
tile, lands on the editor). Use one with spoken lines for the voice rows. The
first thirteen rows were run in the in-app browser on 2026-09-25 by script (the
pane was hidden, so there were no screenshots); the last three were not.

| Check | Do this | Expect |
|---|---|---|
| One screen | Open a video | The title and `format · N beats · Ns` at the top, the script on the left, the player in the middle, the inspector on the right, the timeline underneath. At a 1280px window, three columns still fit |
| Script | Look at the left column | Each beat's number, id, length, lock, copy, and its spoken line in quotes. `· not voiced` in amber until voiced, `no spoken line` when there is none |
| Select | Click a beat, or press ↓ / ↑ | The inspector, the player and the timeline block all follow |
| Edit, Apply | Design tab, change a value | The button reads **Apply 1 change**. After Apply, the script row shows the new copy and an `edited` badge |
| Unapplied guard | Change a field, then click another beat | "You have unapplied changes to … Discard them?" |
| Template tiles | Design on a list beat | `Bullet build` and `Ranked list` first (they read all of the copy), then tiles marked `needs …`. Picking Ranked list and applying changes the beat's label |
| Backdrop | Backdrop tab, pick a plate tile and **pan left** | **Apply 1 change** (plate and move are one field), and the thumbnail changes |
| A clip | Backdrop, pick the clip tile | The move tiles grey out: the footage supplies its own |
| Cuts | Cut tab, **See the cuts** | Eight clips, the current one marked `now`. Clicking one moves the draft only |
| Caption band | **Accent & band** → Caption band: bottom | An amber band labelled `BOTTOM CAPTION BAND` over the player, and the health pill gains warnings where type sits in it |
| Lock + reroll | Lock the hook in the script, **Reroll unlocked** | A confirm naming your edited beats, then "Rerolled everything except hook, which stayed locked." |
| Whole video | Player: **Whole video** | About five seconds, then the preview plays with a red playhead on the timeline and the playing beat marked in the script. Clicking a later beat seeks to it |
| Voice lane | **Voice N lines** (Orpheus key needed) | "Voiced 2 new line(s)…". The voice lane shows each line at its beat's start plus 0.25s. A locked beat whose line is too long shows red, beside the fit note "locked at … but its line needs …" |
| Restyle | Trend: Raw UGC | "Now wearing raw-ugc…". The timeline's cuts read `cut` except on a locked beat, which keeps its own |
| Mark | On a clip beat, Mark tab, **Tag a region…** | The Phase 7b tagger opens over the editor. With a tagged target, choosing it re-renders the player with the draft mark |
| Drop | Select a beat, **Drop beat**, confirm | One beat fewer, and the selection moves to the first beat |
| Not tried in the browser | AI review, the Accent field, Save as format's save | Same components and endpoints as before, so their Phase 4, 5 and 9 walkthroughs still apply |

Delete any videos you cast for this when you are done.

**3. The API half.**

```
curl http://127.0.0.1:8000/api/brand/jobs/J
```

The state now also carries `title`; `frame` with `safe`, `content`, `caption`
(null when no band) and `bands`, each an `[l, t, r, b]` of fractions (bands as
`[top, bottom]`); `narration.lead` (0.25) and `narration.tail` (0.3); and
`audio.bed` and `audio.duck`. Every endpoint the editor calls already existed
and is walked through under its own phase above.

### Phase 16 — the library, Copy a style, and export

**1. The gate.**

```
.venv\python.exe backend\scripts\brand_library_demo.py
```

About **25 seconds** warm, longer on the first run while every preview is cast.
It renders one library clip and one 1:1 export. It must print:

```
  library: 11 formats and 3 packs, cast against sample-northbound; first listing ..s, second ~0.6s
  cache: a clip rendered in ~3s and was served again in ~250ms
  export: 1:1 exported in ~8s; the document was untouched; an edit staled it, a ratio switch did not
  origin: stock / video / reference each read back from the file and the library
```

then `OK: every format and pack plays from a clean cast, ...`. Without the
sample brand it says "no kit" and still passes. It writes `gate-library-*`
formats (no underscore, because the library hides underscored ones) and
removes them in a `finally`.

To prove a check bites:

| Break this | The gate must say |
|---|---|
| In `library._built`, drop the `_sweep(folder)` call | `editing a format's file did not replace its preview` |
| In `Job.save_format`, stop writing `origin` | `a format saved from a video has origin None` |
| In `Job._at_ratio`, set the ratio on `self.doc` instead of a copy | `exporting another ratio changed the video's own document` |
| In `export_plan`/`export`, use `_doc_hash` instead of `_export_hash` | `switching the video to 4:5 made the 1:1 export stale` |
| In `library._built`, cast at `variant=len(slug)` (and bump `VERSION`) | `pack quiet-luxury: its preview changed templates, copy or plates` |

The gate found a real bug on its first run. Spreading five strip picks over a
four-beat format rounded two onto one beat, so quick-tip's card showed three of
its four beats (`formats/quick-tip: 3 stills for 4 beats`). The last row also
only bit after the pack check was widened to compare plates: on this brief no
block has a second template, so a wrong variant changed only the plates.

**2. The manual half.** Build the sample brand first (`brand_sample_kit.py`),
or the cards cast on palette grounds. Every row below was run in the in-app
browser on 2026-09-25 by script (the pane was hidden, so there were no
screenshots).

| Check | Do this | Expect |
|---|---|---|
| Library in the nav | Open the Brand lane | A **Library** group: Formats, Trends, Copy a style, Write a brief |
| Formats | **Formats** | "Casting the previews…" the first time, then 11 cards, tabs `All 11 · Stock 11 · Yours 0 · From references 0`, each card with roles, cuts and a range such as `5.4–36s` |
| Hover plays | Rest the mouse on a card's still | About three seconds of "Rendering…" the first time, then it plays; the second hover is immediate |
| Use a format | **Use this format** on Countdown | Home, with the Format chip on Countdown |
| Picks add up | Then **Trends → Use this trend** on Snap cut | Home with Format Countdown *and* Trend Snap cut |
| Trends | **Trends** | Three cards with their moves, cuts, `no bed` and `rights not confirmed` |
| Restyle from the library | With a video open, **Restyle the open video** on Quiet luxury, confirm | The editor, Trend Quiet luxury, cuts `fade · dip to black` |
| Copy a style | **Copy a style** | A drop zone and "Measured before" |
| Measure | Drop a short video | Chips (name, `16.0s · 30fps · 1920×1080`, `7 shots → 7 beats`), the shot strip with cut types, the beat strip, one row per beat, and "What gets saved" on the right |
| Save and use | Name it, **Save as format**, then **Use this structure now** | "Saved as …", then Home with the Format chip on it and the attachment chip reading "Structure copied from a reference" |
| It is in the library | **Formats → From references** | The new card, tagged "from a reel". Its reel is under **Copy a style → Measured before** |
| Export | Open a video, **Export** | Four cards at one height (9:16 narrow, 16:9 wide), the video's own ratio ticked, each "clean at this ratio" or its count |
| Render two | Tick 1:1, **Render 2 files** | A progress bar across both; "Rendered 9:16, 1:1"; each card turns into a player with **Download · N MB** named `<title>-1x1.mp4` |
| The ratio stayed | Back to the editor | Still the video's own ratio |

Delete any format you saved (`backend/assets/formats/<name>.json`) and any test
video when you are done.

**3. The API half.**

```
curl http://127.0.0.1:8000/api/brand/library/formats
curl http://127.0.0.1:8000/api/brand/library/packs
curl -I http://127.0.0.1:8000/api/brand/library/packs/snap-cut/clip.mp4
curl http://127.0.0.1:8000/api/brand/library/rugs
curl http://127.0.0.1:8000/api/brand/references
curl http://127.0.0.1:8000/api/brand/jobs/J/exports
curl -X POST http://127.0.0.1:8000/api/brand/jobs/J/exports -H "Content-Type: application/json" -d "{\"ratios\":[\"1:1\",\"16:9\"]}"
curl -X POST http://127.0.0.1:8000/api/brand/jobs/J/exports -H "Content-Type: application/json" -d "{\"ratios\":[\"21:9\"]}"
```

The library answers with cards: the format's or pack's own summary (with
`origin` on formats), plus `preview` {seconds, beats, cuts, kit}, `strip` [{beat,
url}] and `clip_url` (null until watched). The clip is a **302** to
`outputs/_library/...preview.mp4`, and `rugs` is a **404** naming the two
libraries. `references` lists {id, name, duration, shots, beats, sheet_url}.
`exports` GET answers per ratio with `size`, `current`, `poster_url`, `counts`,
`issues` and `file` (null or {url, size_mb, duration}). The POST answers
`rendered`, `failed` and the fresh plan. `21:9` is a **400** naming the four
ratios.

---

### Image on video (overlay)

**1. The gate.** `.venv\python.exe backend\scripts\brand_overlay_demo.py`,
about 30 seconds, must print `OK:` and exit 0. Ground truth throughout:

| Line | Expect |
|---|---|
| `track wall` / `track panel` | ~0.2-0.35px mean, under 1px worst, backwards included (limits 1.0 / 2.5) |
| `track cuts shot 1/2` | the same, each stopping at the cut at frame 89/90 |
| `render wall` | 90 frames (its tone is 1s shorter, on purpose), image ~0.7px from the box, IoU ~0.986 |
| `render cuts` | 180 frames, no audio stream, image on the right panel both sides of the cut |
| `leaving` | covered to ~2.67s, a reason and a fade, not a rejection |

Break it to see it bite: paint with `index + 1` in `render` (~4px, fails),
reverse `_Backward`'s order (~90px), or pass `[0, total - 1]` as the shot in
`tag` (the cut check fails). All three were run when this was built.

**2. By hand** (CAKE-ERA has `tesla.mp4` and `tiramisu.jpeg`):

| Do this | Expect |
|---|---|
| Home: "put the tiramisu on the car in my tesla video", Make directions | The overlay page: video `tesla`, image `tiramisu`, object "the car" |
| Home: an ad brief instead | Directions as before; the ad path is unchanged |
| Read the shot list | 4 shots, each "no box: the image is not drawn here" |
| Box the car on frame 0, "Person or round thing", Track it in shot 1 | "Tracked all of shot 1", green span to 2.13s |
| Box it in shot 2 at ~4.6s round the tiny car | Refused: "only 15 trackable details... draw it bigger" |
| Box it in shot 4 at ~16s | Refused at 30 with **Track it anyway**; pressed, tracks 14.81-16.39s, flagged |
| The ✕ on shot 2 | Shot 2 back to "no box" |
| Change the placement or a nudge | The preview frame redraws; after a render, "You changed something since the last render" |
| Render the video | 393 frames, 1920x1080, with audio; tiramisu on the car in shots 1 and 4 only |
| Videos | The tile reads "image on video"; opening it brings the page back |
| Home: "Attach a video to edit" | Uploads into the brand's b-roll and names it on the chip |

**3. API.** `POST /api/brand/overlays {brand, clip, image, object, placement}`;
`GET /overlays/{id}`; `PATCH` (a new `clip` drops every box);
`GET /overlays/{id}/frame.jpg?frame=N&mark=true` (`X-Frame` is the decoded frame);
`POST /overlays/{id}/track {box, start, kind, force}` (a refused box is a **200**
with the reason in `boxes[n].track.rejected`); `DELETE /overlays/{id}/boxes/{n}`;
`POST /overlays/{id}/render`. `POST /author/brief` with `overlay: true` may answer
`{overlay, brand, notes}` instead of `{sheet}`.

---

## The model-facing contract

Four surfaces exist today and only three are drivable by a model. The difference
is the whole design, so it is recorded here rather than rediscovered.

**Templates are ready.** The model emits `{"template": "stat_card", "slots":
{…}}` — a named id and named slots, every one optional, validated and repaired
before render, degrading to something sane on bad input. It cannot produce a
broken frame.

**The timeline is ready.** Everything in the document is a name, a string, a
boolean or a time in seconds. There is no coordinate, no dimension, no filter
argument, and no duration a transition should have decided for itself. Times are
the one number the model does write, and they are the one it can reason about —
they come from the narration it just authored, and every way of getting them
wrong (a hole, an overlap, a beat too short to exist) is either repaired against
the running cursor or reported.

**The cast sheet is ready, and is the one a model should actually be handed.** It
is strictly narrower than the timeline: a format name, a target length, and copy
keyed by role. Not one template id, not one duration, not one asset reference.
The timeline stays the right surface for a *human* editing a video after casting
— that is why both exist, and the gap between them is the list of decisions that
are a person's judgement rather than a sentence's implication.

**The critique patch is ready.** An edit names a beat and changes its copy, its
template, its backdrop, its transition or its length, or drops it. Nothing else
is accepted, unknown keys are refused by name rather than ignored, and the whole
patch is discarded if the result measures worse. It is the only surface where the
model sees rendered output, and it still never writes a coordinate.

**The reference labels are ready (Phase 8), and are the narrowest of all.** One
entry per beat that was already measured — a role name, a template id, a
backdrop pool, a foreground pool — plus a caption band. No time, no beat count,
no copy. It is the one surface a model reaches with pictures, and it is rebuilt
through the same filter an operator's edits are, so there is no second standard.

**A spoken line is copy, and travels the way copy does (Phase 12).** It arrives as
`say` in a sheet block or as a `say` edit in a revision, is cleaned of the same
unicode punctuation, and is refused on a locked beat by the same check. Its
*length* is never the model's: it is measured off the voiced file and turned
into a beat length by `voice.fit`.

**A trend pack reaches the model as cadence only (Phase 11).** Its `copy` lines
are appended to the brief prompt after the brand's rules. Its cuts, moves, band
and bed are the caster's and never appear in a prompt.

**Tracking was not, and is now — through a fifth surface rather than by
loosening this one.** `track_rigid(frames, quad)` wants four pixel coordinates,
`badge_quad` wants a scale and an offset in box widths, `composite` wants a blend
mode, opacity, feather radius and grain. Handed *"put their logo on the guy's
face"*, a model would have to invent all of it, and every wrong guess costs a full
render to discover — that is handing the model ffmpeg instead of a template.
`brand/mark.py` is the template: a beat's `mark` is three names, and every number
above is derived from a target that was tagged and measured by somebody else. The
one pair of numbers that does exist, the drift correction, is an operator's and
is stripped out of anything a model sends.

### What the model emits

```json
{"beat": "hook", "mark": {"asset": "brand:logo_primary", "target": "van_side", "placement": "on"}}
```

Nothing numeric, and one fewer name than this section used to carry: the clip is
the beat's own backdrop rather than a fourth key, because a mark tracked in a
clip that is not on screen is a mark composited onto a plate it was never
measured against. Three things are derived, never chosen:

| Derived | From | Why not the model |
|---|---|---|
| The quad | Ingest tagging (Phase 3) | A model cannot produce pixel coordinates from a sentence. It references a *name*; ingest recorded the box. |
| Motion model | The target's kind | Surface → homography (`track_planar`). Subject → similarity (`track_rigid`). The model should never see the word homography. |
| Blend mode | The target's finish | Emissive (screen, lit sign) → `normal`. Matte (box, wall, shirt) → `multiply`. |

`placement` is a closed vocabulary — `on`, `above`, `beside` — never an offset.
Each is a scale and an offset in *target widths*, so the same word means the same
gesture whether the target is sixty pixels across or six hundred.

### What ingest records per target — `brand/ingest.py`

✅ Built, Phase 3. `id`, `kind` (`surface` \| `subject`), `box` per keyframe,
`frame_range`, `finish` (`matte` \| `emissive` \| `glossy`), and
`feature_count` — plus the box as originally tagged, because that is the thing a
rejection is telling somebody to enlarge. Phase 7 added `frame_size`: the boxes
are measured on a *downscaled* copy of the clip and nothing recorded which
pixels they were in, which is a box list nobody can interpret.
`mark.py` divides by it and stores fractions.

`feature_count` is a **gate, not a statistic**. The spike measured a tight head
box holding 28 corner features and losing the character at frame 11, while
head-plus-torso held 69 and survived all 90. Untrackable targets are rejected at
ingest with a reason and a suggestion, never discovered by the model at render
time — the same principle as the linter.

**Three independent gates, and building the test cases proved none of them
subsumes another:**

| Gate | Catches | Blind to |
|---|---|---|
| Feature count at the anchor frame | a box with nothing in it to track | anything that starts well |
| `quad_is_sane` | a quad that folds, slivers or explodes | a bad fit that stays convex |
| Mean inlier ratio ≥ 0.70 | a surface no single motion model describes | a confident fit to the wrong thing |

The confidence floor was **added during Phase 3, not planned**. A deliberately
non-planar test surface held its track for all 90 frames and never tripped
`quad_is_sane` — the quad stayed convex and inside the area and aspect bounds
while visibly shearing into a wedge — and was accepted at 0.59 confidence. This
does not contradict "a high inlier ratio does not mean a good track": high
confidence still proves nothing, and `quad_is_sane` is still the real test. But a
*low* ratio is informative in the one direction it points, and the three checks
are complementary.

Two synthetic attempts to provoke the gross-shear case failed and are worth
recording so nobody repeats them. Two rigid motions inside one box were correctly
**accepted** — RANSAC discards the second group as outliers and tracks the
dominant one cleanly, so two rigid motions are not non-planar. And a slowly
deepening warp fits fine, because tracking composes *consecutive* homographies
and a gentle deformation barely perturbs any single frame pair. The deformation
has to travel through the surface for consecutive frames to disagree about it.

`finish` is derived by heuristic from the pixels in the box — bright and flat
reads as emissive, bright and uneven as glossy, everything else as matte, which
is also the safe default because multiply fails gracefully. It is a *default for
a human to confirm*, which is the right shape for a stage this document already
calls agentic.
