"""The format library, and a video saved back into it — the Phase 9 gate.

Phase 4 proved that *one* format casts. This proves the two things Phase 9 is:
that the whole **library** casts, and that a finished video can become a new
entry in it.

Both halves fail silently if nobody checks them, and they fail differently.

**The library.** A format is a data file, which is the point — Tier 1 of
BRANDS.md's escalation ladder needs no engineer — and it is also the risk: a
typo'd template id is a *repair*, not an error, so a format naming a template
that does not exist loads, drops the candidate, casts, renders, exits 0, and
draws the wrong thing for the rest of its life. Nothing in the pipeline would
say so. Every format on disk is therefore loaded here and required to produce
**zero format notes**, cast against a real kit with **zero loader repairs and no
lint errors**, and hold three static properties nothing else checks: that a role
declaring a foreground has a template that draws one (the invisible-asset failure
from Phase 10, arriving through the format door), that its candidates are real
and distinct, and that no two formats in the library have the same shape — the
library is only worth having if its entries differ.

**Save-as-format.** The flywheel: hand-built creative becomes stock. It is a
derivation, so the two claims are what travels and what does not.

- *Structure travels.* The derived format, fitted to the counts it came from,
  produces the same beats in the same order with the same templates — checked
  through disk, not in memory, because writing and re-reading is what the
  operator actually does.
- *Pacing travels.* Durations become weights, which is the only lossy step that
  matters. `pace()` over the derived weights at the document's own length has to
  reproduce the document's durations.
- *The client does not travel.* No copy, no asset id, no ratio, no accent, no
  mark appears anywhere in the derived file. Checked as text, because that is the
  only check a new key cannot walk past.
- Three derivations get their own case each, because each is a way to be wrong
  while looking right: a beat sitting on footage must not pin `hold` on the role
  (the move over footage is derived, so a still cast against that role later
  would be frozen for no reason anybody chose); a foreground no candidate
  template draws must be dropped by name rather than carried into every future
  video as an attached, invisible picture; and a role that comes back after
  another one cannot be two roles with one id, so it is suffixed instead of
  raising.
- And the refusals: an unusable name, and an existing format that is never
  replaced without being asked for.

    .venv\\python.exe backend\\scripts\\brand_format_demo.py
    .venv\\python.exe backend\\scripts\\brand_format_demo.py --video
    .venv\\python.exe backend\\scripts\\brand_format_demo.py --keep-kit

Contact sheets by default, unlike the other gates: eleven formats at their widest
copy is about four minutes of video, and nothing this asserts about them needs an
encoder. `--video` renders them all, which is what you want the first time a
format is added to the library.

Exits non-zero on any failure. Builds `assets/brands/_demo_format` and removes it
in a `finally` — its own kit, like every other gate here, because a clip in the
shared one would change what the other gates cast.

Console output is ASCII only — these scripts run directly, without
start_backend.bat, so stdout is cp1252.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from brand import cast, compose, critique, formats, lint          # noqa: E402
from brand import job as job_mod                                  # noqa: E402
from brand import kit as kit_mod                                  # noqa: E402
from brand import templates as templates_mod                      # noqa: E402
from brand import timeline as timeline_mod                        # noqa: E402

import brand_cast_demo as cast_demo                               # noqa: E402

OUT_DIR = Path(__file__).resolve().parent.parent / "outputs" / "_brand_format"
KIT_SLUG = "_demo_format"

# How many formats the library is expected to hold. Phase 9's deliverable is "to
# ~10", and the number is asserted rather than described because a format file
# deleted by accident is otherwise invisible — the catalog just gets shorter.
MIN_LIBRARY = 10

# Slugs this gate writes into `assets/formats/` and removes afterwards. They live
# beside the real library, so they are named unmistakably and cleaned up in a
# `finally` — a leftover `_derived_*` would show up in the app's format picker.
DERIVED_PREFIX = "zz-derived"

# Plates named so none of them is a substring of anything the derivation writes.
# The "nothing travels" check is a text search, and an asset called `tin` would
# match the word inside a sentence and pass a check that should have failed.
PLATES = [
    ("broll", "plate_kitchen", (1400, 1050), ((34, 40, 52), (86, 74, 60)), False),
    ("broll", "plate_shelf",   (1400, 1050), ((58, 42, 38), (28, 46, 44)), False),
    ("broll", "plate_pour",    (1200, 1600), ((22, 34, 30), (96, 64, 40)), False),
    ("broll", "plate_beans",   (1600, 1200), ((44, 28, 24), (120, 70, 34)), False),
    ("broll", "plate_counter", (1500, 1000), ((30, 30, 38), (72, 58, 46)), False),
    ("broll", "plate_grinder", (1100, 1500), ((40, 26, 30), (88, 52, 52)), False),
    ("broll", "plate_mugs",    (1600, 1100), ((26, 38, 40), (70, 80, 62)), False),
    ("product", "shot_vessel", (900, 1200),  ((176, 62, 44), (60, 20, 16)), True),
    ("logo",    "wordmark",    (900, 480),   ((236, 236, 240), (150, 150, 158)), True),
]

# One clip, for the one claim that needs footage: a derived role must not inherit
# a clip's `hold`.
CLIP = ("footage_pour", 5.0, (960, 540), ((22, 34, 30), (96, 64, 40)))

# How far a re-paced duration may sit from the one it was derived from. Weights
# are rounded to two decimals before `pace()` ever sees them, so the residual is
# a rounding artefact rather than a drift, and it scales with the beat.
PACE_SLACK = 0.12


# ── Fixtures ────────────────────────────────────────────────────────────────

def build_kit() -> Path:
    """Seven plates, a product, a logo and one clip.

    Seven is one more than the longest format's backdrop beats, which is what
    makes a clean cast genuinely silent: rotation has a real failure mode, and a
    kit that runs out mid-video cannot be told apart from a bug.
    """
    root = kit_mod.BRANDS_DIR / KIT_SLUG
    shutil.rmtree(root, ignore_errors=True)
    for role, asset, size, hues, cutout in PLATES:
        folder = root / role
        folder.mkdir(parents=True, exist_ok=True)
        cast_demo._plate(size, hues, cutout).save(folder / f"{asset}.png")
    name, seconds, size, hues = CLIP
    cast_demo._clip(root / "broll" / f"{name}.mp4", size, hues, seconds)
    (root / "brand.json").write_text(json.dumps({
        "name": "Northbound Coffee (formats)",
        "tone": ["dry", "confident", "unfussy"],
        "do_not": ["no exclamation marks"],
        "rights_confirmed": True,
    }, indent=2), encoding="utf-8")
    return root


def _vary(value, index: int):
    """One copy block's text, made distinguishable from the previous block's.

    Index 0 is the catalog example **verbatim**, which matters beyond tidiness:
    `templates.CATALOG.example` is what the gallery renders and what the brief
    form offers as placeholder text, and a gate that only ever cast mangled
    versions of it would stop being evidence that the example itself fits.
    """
    if index == 0:
        return value
    if isinstance(value, list):
        return [f"{v} {index + 1}" for v in value]
    text = str(value)
    if re.search(r"\d", text):
        # A number slot stays a number slot. Appending a word to "$48" draws a
        # struck-out price with prose in it, which is the exact thing the shapes
        # in the brief prompt exist to prevent.
        return re.sub(r"\d+", lambda m: str(max(1, int(m.group()) - index * 3)), text, count=1)
    return f"{text} {index + 1}"


def _block(template_id: str, index: int) -> dict:
    entry = templates_mod.spec(template_id) or {}
    return {slot: _vary(value, index)
            for slot, value in (entry.get("example") or {}).items()}


def brief(fmt: formats.Format, *, widest: bool = True) -> dict:
    """A cast sheet filling every role of one format, from the catalog's examples.

    Repeats rotate through the role's candidate templates rather than repeating
    one, because a role's candidate list is the thing a repeat exists to use —
    three `stat_card`s in a row would test the pacing and nothing else.
    """
    copy: dict = {}
    for role in fmt.roles:
        count = role.max if widest else max(1, role.min)
        blocks = [_block(role.templates[i % len(role.templates)], i) for i in range(count)]
        copy[role.id] = blocks if count > 1 else blocks[0]
    return {"brand": KIT_SLUG, "format": fmt.slug, "ratio": "9:16", "copy": copy}


# ── Half one: the library ───────────────────────────────────────────────────

def check_library() -> tuple[list[str], list[dict]]:
    """The static properties of every format on disk. No casting, no pixels.

    Each of these is a repair rather than an error somewhere downstream, which is
    exactly why they are asserted here: a format that names a template that does
    not exist loads, drops the candidate silently and draws something else.
    """
    failures: list[str] = []
    rows: list[dict] = []
    library = formats.list_formats()

    on_disk = set(formats.names())
    loaded = {f.slug for f in library}
    for missing in sorted(on_disk - loaded):
        failures.append(f"format file {missing!r} is on disk but does not load at all")

    if len(library) < MIN_LIBRARY:
        failures.append(f"the library holds {len(library)} formats; Phase 9's deliverable "
                        f"is at least {MIN_LIBRARY}")

    shapes: dict[tuple, str] = {}
    for fmt in library:
        problems: list[str] = []
        for note in fmt.notes:
            problems.append(f"loads with a repair: {note}")

        for role in fmt.roles:
            where = f"role {role.id}"
            if len(set(role.templates)) != len(role.templates):
                problems.append(f"{where} lists a template twice: {role.templates}")
            for tid in role.templates:
                if templates_mod.spec(tid) is None:
                    problems.append(f"{where} names {tid!r}, which is not in the catalog")
            # The invisible-asset failure, arriving through the format door: a
            # role that attaches a picture no candidate draws makes every video
            # cast from it carry an asset that never appears, and no layout check
            # can see an element that is never drawn.
            if role.fg != "none":
                drawn = {a for tid in role.templates for a in templates_mod.draws(tid)}
                if role.fg not in drawn:
                    problems.append(f"{where} asks for a {role.fg} but none of "
                                    f"{', '.join(role.templates)} draws one")
            if role.min > role.max:
                problems.append(f"{where} has min {role.min} above max {role.max}")

        low, high = fmt.span({r.id: r.max for r in fmt.roles})
        if not (0 < low < high):
            problems.append(f"spans {low:.1f}-{high:.1f}s, which is not a range")

        # Two formats with the same role sequence are one format under two names,
        # and a library of near-duplicates is what makes a picker useless. Ids
        # rather than templates: the ids are the shape.
        shape = tuple(r.id for r in fmt.roles)
        if shape in shapes:
            problems.append(f"has the same roles as {shapes[shape]!r} "
                            f"({', '.join(shape)}) — one of the two is redundant")
        shapes[shape] = fmt.slug

        failures += [f"format {fmt.slug}: {p}" for p in problems]
        rows.append({"slug": fmt.slug, "label": fmt.label, "span": (low, high),
                     "roles": [r.id for r in fmt.roles], "problems": problems,
                     "description": fmt.description})
    return failures, rows


def cast_format(fmt: formats.Format, *, video: bool) -> dict:
    """Cast one format at its natural length and hold it to the zero-repair contract."""
    sheet = brief(fmt)
    failures: list[str] = []
    try:
        tl, casting = cast.build(sheet, base_dir=OUT_DIR)
    except (cast.CastError, timeline_mod.TimelineError) as exc:
        return {"slug": fmt.slug, "failures": [f"format {fmt.slug} will not cast: {exc}"],
                "notes": [], "issues": [], "beats": [], "seconds": 0.0,
                "sheet_png": None, "clip": None, "doc": {}}

    issues = lint.check_timeline(tl)
    errors = [i for i in issues if i.severity == "error"]
    failures += [f"format {fmt.slug}: loader repaired a cast document: {r}" for r in tl.repairs]
    failures += [f"format {fmt.slug}: lint error {i.element}: {i.message}" for i in errors]

    beats = [(b.id, b.template, round(b.duration, 2)) for b in tl.beats]
    print(f"\n  {fmt.slug}: {len(tl.beats)} beats, {tl.duration:.2f}s")
    for beat in tl.beats:
        print(f"    {beat.start:6.2f}-{beat.end:5.2f}s  {beat.id:12s} {beat.template:16s} "
              f"bg={beat.bg.asset or '-':16s}")
    for note in casting.notes:
        print(f"      [cast] {note}")
    for issue in errors:
        print(f"      [FAIL] {issue.element}: {issue.message}")

    sheet_png = OUT_DIR / f"cast_{fmt.slug}.png"
    critique.contact_sheet(tl).save(sheet_png)
    (OUT_DIR / f"cast_{fmt.slug}.json").write_text(cast_demo._json(casting.doc),
                                                   encoding="utf-8")

    clip = None
    if video:
        result = compose.render_timeline(tl, OUT_DIR / f"cast_{fmt.slug}", preset="veryfast")
        clip = {"file": f"cast_{fmt.slug}/{Path(result['final_path']).name}",
                **{k: result[k] for k in ("duration", "frames", "size_mb")}}

    doc = casting.doc
    tl.release()
    return {"slug": fmt.slug, "failures": failures, "notes": [str(n) for n in casting.notes],
            "issues": issues, "beats": beats, "seconds": tl.duration,
            "sheet_png": sheet_png.name, "clip": clip, "doc": doc}


def check_shedding(fmt: formats.Format) -> list[str]:
    """At its own floor the format sheds and says so, rather than raising."""
    low, _ = fmt.span({r.id: r.max for r in fmt.roles})
    sheet = dict(brief(fmt), seconds=round(low, 2))
    try:
        casting = cast.cast(sheet)
    except cast.CastError as exc:
        return [f"format {fmt.slug} cannot be cut down to its own floor "
                f"({low:.1f}s): {exc}"]
    spine = max(1, sum(r.min for r in fmt.roles))
    if len(casting.doc["beats"]) > sum(r.max for r in fmt.roles):
        return [f"format {fmt.slug} produced more beats at {low:.1f}s than at its natural length"]
    if len(casting.doc["beats"]) < spine:
        return [f"format {fmt.slug} shed into its required spine: {spine} roles are required "
                f"but only {len(casting.doc['beats'])} beats came back"]
    if not casting.notes:
        return [f"format {fmt.slug} shed beats at {low:.1f}s without a single note — "
                f"a cutdown that silently loses copy is the failure notes exist for"]
    return []


# ── Half two: saving a video back into the library ──────────────────────────

def _text_of(doc: dict) -> str:
    return json.dumps(doc, ensure_ascii=False)


def check_nothing_travels(derived: dict, source: dict, kit) -> list[str]:
    """No copy, no asset, no ratio, no accent, no mark reaches the format.

    Checked as **text** rather than key by key, because a key-by-key check passes
    through whatever it did not think to test — the same argument `author._unwrap`
    makes for rebuilding a model's reply from the closed vocabulary instead of
    validating it. A format carrying one client's accent dresses every other
    client's video in it, and nothing downstream would report that.
    """
    problems: list[str] = []
    text = _text_of(derived)

    for key in ("ratio", "accent", "fps", "assets", "brand", "trend_pack", "audio"):
        if key in derived:
            problems.append(f"the derived format carries {key!r}, which belongs to one video")

    for asset_id in getattr(kit, "assets", {}):
        if re.search(rf"\b{re.escape(asset_id)}\b", text):
            problems.append(f"the derived format names the client's asset {asset_id!r}")

    for beat in source.get("beats") or []:
        for value in (beat.get("slots") or {}).values():
            for line in (value if isinstance(value, list) else [value]):
                line = str(line).strip()
                if len(line) >= 8 and line in text:
                    problems.append(f"the derived format carries this video's copy: {line!r}")
        if beat.get("mark") and "mark" in text:
            problems.append("the derived format mentions a mark, which is tagged against "
                            "one client's footage and cannot travel")
    return problems


def check_pacing(derivation: formats.Derivation, source: dict) -> list[str]:
    """Durations became weights, and the weights give the durations back.

    The one lossy step in the derivation, so the one that gets measured. Paced to
    the document's own length, the derived weights have to reproduce the document
    the operator saved — otherwise "save as format" quietly changes the rhythm of
    the thing it claims to be preserving.
    """
    beats = [b for b in source.get("beats") or [] if isinstance(b, dict)]
    want = [formats._beat_seconds(b) for b in beats]
    total = sum(want)
    if total <= 0:
        return []
    placements = derivation.format.fit(derivation.counts, notes=[])
    got = formats.pace([p.role.weight for p in placements], total, [])
    if len(got) != len(want):
        return [f"re-pacing gave {len(got)} durations for {len(want)} beats"]
    bad = [f"{beats[i].get('id')}: was {want[i]:.2f}s, re-paces to {got[i]:.2f}s"
           for i in range(len(want)) if abs(got[i] - want[i]) > PACE_SLACK]
    return [f"the derived weights do not reproduce the pacing: {'; '.join(bad)}"] if bad else []


def check_round_trip(derivation: formats.Derivation, source: dict, *,
                     slug: str) -> tuple[list[str], Path | None]:
    """Written to disk, read back, and cast again — the structure has to survive.

    Through the file rather than in memory, because writing and re-reading is
    what the operator does, and `from_dict` is the only door that reports what it
    had to repair.
    """
    problems: list[str] = []
    try:
        path = formats.save(derivation.doc, overwrite=True)
    except formats.FormatError as exc:
        return [f"saving the derived format failed: {exc}"], None

    try:
        reloaded = formats.load(slug)
    except formats.FormatError as exc:
        return [f"the derived format does not load back: {exc}"], path

    problems += [f"the derived format loads with a repair: {n}" for n in reloaded.notes]

    produced = [p.beat_id for p in reloaded.fit(derivation.counts, notes=[])]
    original = [str(b.get("id")) for b in source.get("beats") or []]
    if produced != original:
        problems.append(f"re-fitting the saved format gives {produced} for a video of {original}")

    # Cast the same copy against the saved format and require the same drawings.
    # The beat ids surviving is the weaker half of the claim; the templates are
    # what decides whether the saved structure makes the same *video*.
    sheet = {"brand": source.get("brand") or KIT_SLUG, "format": slug,
             "ratio": source.get("ratio", "9:16"),
             "seconds": round(sum(formats._beat_seconds(b)
                                  for b in source.get("beats") or []), 2),
             "copy": _copy_of(source)}
    try:
        recast = cast.cast(sheet)
    except cast.CastError as exc:
        return problems + [f"the saved format will not cast the video's own copy: {exc}"], path

    want = [(b.get("id"), b.get("template")) for b in source.get("beats") or []]
    got = [(b.get("id"), b.get("template")) for b in recast.doc["beats"]]
    if got != want:
        problems.append(f"casting the video's own copy against the saved format gives {got}, "
                        f"where the video was {want}")
    return problems, path


def _copy_of(doc: dict) -> dict:
    """The document's slots, re-keyed by role — the sheet it would have come from.

    Not a general inverse of casting and does not need to be: it exists so the
    round-trip can cast the *same words* against the saved format, which is the
    only way to compare templates rather than just beat ids.
    """
    copy: dict = {}
    for beat in doc.get("beats") or []:
        if not isinstance(beat, dict):
            continue
        role = formats._role_of(str(beat.get("id") or ""))
        copy.setdefault(role, []).append(dict(beat.get("slots") or {}))
    return {role: blocks[0] if len(blocks) == 1 else blocks for role, blocks in copy.items()}


def check_motion(kit) -> tuple[list[str], dict]:
    """A move only travels when the document could say it was *chosen*.

    Three cases in one document, because the rule needs all three to be a rule:

    - **Footage never votes.** A clip's move is `timeline.CLIP_MOTION`, derived
      rather than chosen, so recording it would freeze a role that gets a still
      next time — locked off for a reason nobody picked, in a video nobody has
      cast yet.
    - **One still says nothing either.** The caster rotates `cast.MOTION_CYCLE`
      for any role that does not name a move, so a single-beat role always shows
      exactly one, whether it was chosen or the rotation landed there. Pinning it
      makes an arbitrary pick structural and removes the last thing a reroll had
      to change on that beat.
    - **A repeat that agrees with itself is the signal.** Consecutive beats of one
      role get *different* moves by construction, so all of them sharing one can
      only mean it was pinned. That travels — and a repeat whose beats disagree
      is the rotation working, which does not.
    """
    def beat(bid, asset, motion, last=False):
        entry = {"id": bid, "template": "stat_card", "duration": 2.4,
                 "slots": {"value": "94%", "label": "of the aroma, gone in a week"},
                 "bg": {"asset": f"brand:{asset}", "fit": "cover", "motion": motion}}
        if not last:
            entry["transition_out"] = "fade"
        return entry

    doc = {
        "brand": KIT_SLUG, "format": "hand-built", "ratio": "9:16", "fps": 30,
        "beats": [
            beat("hook", CLIP[0], "hold"),
            beat("lone", "plate_shelf", "pan_left"),
            beat("steady_1", "plate_beans", "push_in"),
            beat("steady_2", "plate_counter", "push_in"),
            beat("mixed_1", "plate_grinder", "pan_left"),
            beat("mixed_2", "plate_mugs", "pull_out", last=True),
        ],
    }
    derived = formats.from_timeline(doc, slug=f"{DERIVED_PREFIX}-motion", kit=kit)
    roles = {r["id"]: r for r in derived.doc["roles"]}
    problems = []

    if "motion" in roles["hook"]:
        problems.append(f"a beat on footage pinned motion {roles['hook']['motion']!r} on its "
                        f"role — a clip's move is derived, so a still cast against that role "
                        f"later would be held for no reason anybody chose")
    if not any("footage" in str(n) for n in derived.notes):
        problems.append("the derivation dropped a clip's move without saying so")

    if "motion" in roles["lone"]:
        problems.append(f"one still beat pinned motion {roles['lone']['motion']!r} on its role — "
                        f"the caster rotates, so a single beat cannot say whether that move was "
                        f"chosen, and pinning it leaves a reroll nothing to turn")
    if not any("chosen or was the caster's rotation" in str(n) for n in derived.notes):
        problems.append("a single-beat role's move was dropped without saying so")

    if roles["steady"].get("motion") != "push_in":
        problems.append(f"a repeated role whose beats all used one move did not record it: "
                        f"{roles['steady'].get('motion')!r} instead of 'push_in' — that "
                        f"agreement is the only evidence a document carries that a move "
                        f"was pinned rather than rotated")
    if "motion" in roles["mixed"]:
        problems.append(f"a repeated role whose beats used different moves recorded "
                        f"{roles['mixed']['motion']!r} — that is the rotation working")
    return problems, derived.doc


def check_undrawn_foreground(kit) -> tuple[list[str], dict]:
    """A foreground no candidate template draws is dropped, by name.

    The other half of the invisible-asset rule. `check_library` catches a
    hand-authored format that does it; this catches the derivation *creating*
    one, which is how the failure would get into the library without anybody
    writing it down.
    """
    doc = {
        "brand": KIT_SLUG, "format": "hand-built", "ratio": "9:16", "fps": 30,
        "beats": [
            {"id": "shows", "template": "product_callout", "duration": 2.6,
             "slots": {"label": "The vacuum tin"},
             "assets": {"product": "brand:shot_vessel"},
             "bg": {"asset": "brand:plate_pour", "fit": "cover", "motion": "push_in"},
             "transition_out": "fade"},
            {"id": "hides", "template": "stat_card", "duration": 2.6,
             "slots": {"value": "94%", "label": "of the aroma, gone in a week"},
             "assets": {"product": "brand:shot_vessel"},
             "bg": {"asset": "brand:plate_beans", "fit": "cover", "motion": "push_in"}},
        ],
    }
    derived = formats.from_timeline(doc, slug=f"{DERIVED_PREFIX}-fg", kit=kit)
    roles = {r["id"]: r for r in derived.doc["roles"]}
    problems = []
    if roles["shows"].get("fg") != "product":
        problems.append(f"a product on a template that draws one was not carried over: "
                        f"{roles['shows'].get('fg')!r}")
    if roles["hides"].get("fg"):
        problems.append(f"a product on a template that draws nothing became "
                        f"fg={roles['hides']['fg']!r} — every video cast from this format "
                        f"would carry an asset that never appears")
    if not any("hides" in str(n) and "draws one" in str(n) for n in derived.notes):
        problems.append("the dropped foreground was not named in the notes")
    if roles["shows"].get("bg") != "broll" or roles["hides"].get("bg") != "broll":
        problems.append("a b-roll backdrop did not come back as a b-roll role")
    return problems, derived.doc


def check_interleaved_role(kit) -> tuple[list[str], dict]:
    """A role that comes back after another one is suffixed, not duplicated.

    Two roles with one id is what `from_dict` raises on — the beat ids would
    collide and land one role's copy on the other — so a document whose beat ids
    interleave, which the loupe makes reachable by renaming a beat, has to become
    two positions rather than a crash or a silent merge.
    """
    doc = {
        "brand": KIT_SLUG, "format": "hand-built", "ratio": "9:16", "fps": 30,
        "beats": [
            {"id": "proof_1", "template": "stat_card", "duration": 2.4,
             "slots": {"value": "94%", "label": "gone in a week"},
             "transition_out": "fade"},
            {"id": "offer", "template": "product_callout", "duration": 2.4,
             "slots": {"label": "The vacuum tin"},
             "assets": {"product": "brand:shot_vessel"}, "transition_out": "fade"},
            {"id": "proof_2", "template": "quote_card", "duration": 2.4,
             "slots": {"quote": "my morning cup tastes like the roastery again"}},
        ],
    }
    problems = []
    try:
        derived = formats.from_timeline(doc, slug=f"{DERIVED_PREFIX}-split", kit=kit)
    except formats.FormatError as exc:
        return [f"an interleaved role raised instead of being suffixed: {exc}"], {}

    ids = [r["id"] for r in derived.doc["roles"]]
    if len(ids) != 3 or len(set(ids)) != 3:
        problems.append(f"an interleaved role produced roles {ids}, which is not three positions")
    if ids[0] != "proof":
        problems.append(f"the first run lost its name: {ids[0]!r}")
    if not any("comes back later" in str(n) for n in derived.notes):
        problems.append("the split was not reported")
    produced = [p.beat_id for p in derived.format.fit(derived.counts, notes=[])]
    if len(produced) != 3:
        problems.append(f"the suffixed format fits to {produced} rather than three beats")
    return problems, derived.doc


def check_refusals(sample: dict, kit) -> list[str]:
    """The two things save-as-format must refuse, by name."""
    problems = []
    for bad in ("../evil", "Has Spaces", "", "trailing-", "under_score", "a" * 60):
        try:
            formats.from_timeline(sample, slug=bad, kit=kit)
            problems.append(f"{bad!r} was accepted as a format name")
        except formats.FormatError:
            pass

    # Normalised rather than refused, and the difference is the rule this package
    # draws everywhere: case and surrounding space could not have meant anything
    # else, while `Has Spaces` could be two different filenames.
    for typed, want in ((" Before-After ", "before-after"), ("UPPER", "upper")):
        try:
            got = formats.check_slug(typed)
            if got != want:
                problems.append(f"{typed!r} normalised to {got!r} rather than {want!r}")
        except formats.FormatError as exc:
            problems.append(f"{typed!r} was refused rather than normalised: {exc}")

    slug = f"{DERIVED_PREFIX}-overwrite"
    derived = formats.from_timeline(sample, slug=slug, kit=kit)
    formats.save(derived.doc, overwrite=True)
    try:
        formats.save(derived.doc)
        problems.append("an existing format was replaced without being asked for — the shipped "
                        "structures live in the same folder as anything an operator saves")
    except formats.FormatError:
        pass
    try:
        formats.save(derived.doc, overwrite=True)
    except formats.FormatError as exc:
        problems.append(f"an explicit overwrite was still refused: {exc}")

    try:
        formats.from_timeline({"beats": []}, slug=f"{DERIVED_PREFIX}-empty", kit=kit)
        problems.append("a document with no beats was accepted as a format")
    except formats.FormatError:
        pass
    return problems


def check_hand_edit(job: job_mod.Job) -> tuple[list[str], dict]:
    """A hand edit reaches the format. The whole point of saving one.

    Save-as-format exists because an operator built something by hand. If the
    derivation read the *cast* rather than the document in front of them, the
    saved format would be the format they started from — which would look
    entirely correct until somebody compared the two.
    """
    problems = []
    target = next((b for b in job.doc["beats"]
                   if b.get("template") == "stat_card" and not b.get("locked")), None)
    if target is None:
        return ["no stat_card beat to edit in the sample job"], {}

    beat_id = target["id"]
    before = formats.from_timeline(job.doc, slug=f"{DERIVED_PREFIX}-before",
                                   kit=getattr(job.timeline(), "kit", None))
    result = job.edit([
        {"beat": beat_id, "template": "bullet_build",
         "copy": {"title": "what kills it", "items": ["light", "air", "heat"],
                  "value": "", "label": "", "note": ""}},
        {"beat": beat_id, "seconds": 5.4},
    ])
    if result.get("refused"):
        return [f"the sample edit was refused: {result['refused']}"], {}

    after = formats.from_timeline(job.doc, slug=f"{DERIVED_PREFIX}-after",
                                  kit=getattr(job.timeline(), "kit", None))
    role_id = formats._role_of(beat_id)
    role_before = next(r for r in before.doc["roles"] if r["id"] == role_id)
    role_after = next(r for r in after.doc["roles"] if r["id"] == role_id)

    if "bullet_build" not in role_after["templates"]:
        problems.append(f"the hand-edited template did not reach the format: "
                        f"{role_after['templates']}")
    if role_after["weight"] <= role_before["weight"]:
        problems.append(f"a beat lengthened by hand did not gain weight: "
                        f"{role_before['weight']} -> {role_after['weight']}")
    return problems, after.doc


# ── Review page ─────────────────────────────────────────────────────────────

def review_page(rows: list[dict], casts: list[dict], derived: list[dict],
                failures: list[str]) -> Path:
    parts = [
        "<!doctype html><meta charset='utf-8'><title>Brand formats - Phase 9</title>",
        f"<style>{cast_demo.REVIEW_CSS}</style>",
        "<h1>The format library, and a video saved back into it</h1>",
        "<p class='lede'>Phase 9 is two things: the library grown to the size the "
        "generation workspace needs, and the flywheel that grows it further without "
        "an engineer. Every format below is cast from the template catalog's own "
        "example copy, so a shape that overflows here overflows in the brief form "
        "that offers it as placeholder text.</p>",
        f"<p class='lede'><span class='tag {'bad' if failures else 'ok'}'>"
        f"{len(failures)} failure(s)</span></p>",
    ]
    if failures:
        parts.append(cast_demo._notes_html(failures, "error"))

    parts.append("<section><h2>The library</h2>")
    parts.append("<p class='blurb'>Every file in <code>assets/formats/</code>, its span at "
                 "its widest copy, and its roles in order. Two formats with the same roles "
                 "are one format under two names.</p>")
    for row in rows:
        low, high = row["span"]
        parts.append(f"<h3>{cast_demo._esc(row['label'])} "
                     f"<span class='tag'>{cast_demo._esc(row['slug'])}</span> "
                     f"<span class='tag'>{low:g}-{high:g}s</span></h3>")
        parts.append(f"<p class='blurb'>{cast_demo._esc(row['description'])}</p>")
        parts.append(f"<p class='blurb'><code>{' &rarr; '.join(cast_demo._esc(r) for r in row['roles'])}</code></p>")
        if row["problems"]:
            parts.append(cast_demo._notes_html(row["problems"], "error"))
    parts.append("</section>")

    parts.append("<section><h2>Every format, cast</h2>")
    parts.append("<p class='blurb'>One sheet per format, filled from "
                 "<code>templates.CATALOG.example</code> at each role's widest repeat. "
                 "The contract is zero loader repairs and no lint errors.</p>")
    for case in casts:
        parts.append(f"<h3>{cast_demo._esc(case['slug'])} "
                     f"<span class='tag'>{len(case['beats'])} beats</span> "
                     f"<span class='tag'>{case['seconds']:.1f}s</span></h3>")
        if case["sheet_png"]:
            parts.append(f"<img class='sheet' src='{case['sheet_png']}' alt=''>")
        if case.get("clip"):
            parts.append(f"<video src='{case['clip']['file']}' controls muted loop></video>")
        parts.append(cast_demo._notes_html(case["notes"]))
        parts.append(cast_demo._issues_html(case["issues"]))
    parts.append("</section>")

    parts.append("<section><h2>Saved back into the library</h2>")
    parts.append("<p class='blurb'>What a finished video becomes. Structure travels; the "
                 "copy, the assets, the ratio, the accent and the marks do not.</p>")
    for entry in derived:
        parts.append(f"<h3>{cast_demo._esc(entry['title'])}</h3>")
        parts.append(f"<p class='blurb'>{cast_demo._esc(entry['blurb'])}</p>")
        parts.append(f"<pre>{cast_demo._esc(cast_demo._json(entry['doc']))}</pre>")
        parts.append(cast_demo._notes_html(entry.get("notes") or []))
    parts.append("</section>")

    page = OUT_DIR / "review.html"
    page.write_text("\n".join(parts), encoding="utf-8")
    return page


# ── Entry point ─────────────────────────────────────────────────────────────

def main() -> int:
    ap = argparse.ArgumentParser(description="Brand format library + save-as-format gate")
    # Contact sheets by default, unlike the other gates: eleven formats at their
    # widest copy is about four minutes of video, and what this gate is actually
    # asserting about them — zero repairs, no lint errors, a structure that
    # survives a round trip through disk — needs no encoder. `--video` renders
    # them anyway, which is what you want the first time a format is added.
    ap.add_argument("--video", action="store_true",
                    help="also render every format (slow: eleven full encodes)")
    ap.add_argument("--keep-kit", action="store_true",
                    help="leave the stand-in kit in assets/brands/ afterwards")
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    failures: list[str] = []
    casts: list[dict] = []
    derived_panels: list[dict] = []
    written: list[Path] = []
    job = None

    try:
        build_kit()
        print(f"kit: {KIT_SLUG}")

        library_failures, rows = check_library()
        failures += library_failures
        print(f"\nlibrary: {len(rows)} format(s)")
        for row in rows:
            mark = "FAIL" if row["problems"] else "ok"
            print(f"  [{mark:4s}] {row['slug']:20s} {row['span'][0]:5.1f}-{row['span'][1]:5.1f}s  "
                  f"{' > '.join(row['roles'])}")

        started = time.time()
        library = formats.list_formats()
        for fmt in library:
            case = cast_format(fmt, video=args.video)
            failures += case["failures"]
            casts.append(case)
            failures += check_shedding(fmt)
        print(f"\ncast {len(library)} format(s) in {time.time() - started:.1f}s")

        # The derivation runs against a real job rather than a hand-built
        # document, because a job is what an operator presses the button on —
        # and because `Job.save_format` is where the kit comes from, which is the
        # one question the document cannot answer about itself.
        sample = next(c for c in casts if c["slug"] == "problem-proof-offer")
        job = job_mod.create(brief(formats.load("problem-proof-offer")))
        kit = getattr(job.timeline(), "kit", None)

        slug = f"{DERIVED_PREFIX}-spot"
        result = job.save_format(slug, label="Derived spot", dry_run=True)
        if result["saved"] or (formats.FORMATS_DIR / f"{slug}.json").exists():
            failures.append("a dry run wrote a format to disk")
        derivation = formats.from_timeline(job.doc, slug=slug, kit=kit)

        failures += check_nothing_travels(derivation.doc, job.doc, kit)
        failures += check_pacing(derivation, job.doc)
        trip_failures, path = check_round_trip(derivation, job.doc, slug=slug)
        failures += trip_failures
        if path:
            written.append(path)
        derived_panels.append({
            "title": f"problem-proof-offer, saved as {slug}",
            "blurb": "A cast document derived back into a structure, written to disk, read "
                     "back and cast again with the same copy. Beat ids and templates both "
                     "have to come back, and the weights have to re-pace to the durations "
                     "they came from.",
            "doc": derivation.doc, "notes": [str(n) for n in derivation.notes]})

        for check, title, blurb in (
            (check_motion, "A move travels only when the document says it was chosen",
             "Footage never votes: a clip's move is derived, so recording it would freeze a "
             "role that gets a still next time. One still says nothing either, because the "
             "caster rotates and a single beat always shows exactly one move. A repeat whose "
             "beats all agree is the only evidence a document carries that a move was "
             "pinned — consecutive beats get different moves by construction."),
            (check_undrawn_foreground, "A foreground nothing draws is dropped",
             "Only product_callout draws a product. A stat card handed one renders "
             "correctly and shows nothing, so carrying that into a format would "
             "manufacture the invisible-asset failure once and inherit it forever."),
            (check_interleaved_role, "A role that comes back is suffixed",
             "Two roles with one id is what the parser raises on, because the beat ids "
             "would collide and land one role's copy on the other. Three positions is what "
             "the document actually showed."),
        ):
            problems, doc = check(kit)
            failures += problems
            derived_panels.append({"title": title, "blurb": blurb, "doc": doc, "notes": []})

        failures += check_refusals(job.doc, kit)
        written.append(formats.FORMATS_DIR / f"{DERIVED_PREFIX}-overwrite.json")

        edit_failures, edited = check_hand_edit(job)
        failures += edit_failures
        if edited:
            derived_panels.append({
                "title": "A hand edit reaches the format",
                "blurb": "The beat's template was switched and its length nudged in the "
                         "loupe. Both have to show up in the derived role, or save-as-format "
                         "is saving the format the operator started from.",
                "doc": edited, "notes": []})

        page = review_page(rows, casts, derived_panels, failures)
        broken = cast_demo.check_page_media(page)
        if broken:
            failures += broken
            page = review_page(rows, casts, derived_panels, failures)
        print(f"\nreview: {page}")
    finally:
        # Both directories, both in a `finally`. The kit locks the client's clip
        # open on Windows if anything held a decoder, and a leftover derived
        # format would appear in the app's picker as a real structure.
        #
        # The job is released by hand for the first of those reasons: it holds a
        # loaded timeline, the sample cast puts the fixture clip behind its first
        # beat, and `rmtree(..., ignore_errors=True)` would leave the whole kit
        # on disk without saying a word.
        try:
            if job is not None:
                job.timeline().release()
        except Exception:
            pass
        for slug in (f"{DERIVED_PREFIX}-spot", f"{DERIVED_PREFIX}-motion", f"{DERIVED_PREFIX}-fg",
                     f"{DERIVED_PREFIX}-split", f"{DERIVED_PREFIX}-overwrite",
                     f"{DERIVED_PREFIX}-before", f"{DERIVED_PREFIX}-after"):
            (formats.FORMATS_DIR / f"{slug}.json").unlink(missing_ok=True)
        for path in written:
            Path(path).unlink(missing_ok=True)
        if not args.keep_kit:
            shutil.rmtree(kit_mod.BRANDS_DIR / KIT_SLUG, ignore_errors=True)
            print("removed the stand-in kit (--keep-kit to leave it)")

    if failures:
        print(f"\nFAILED: {len(failures)} gate failure(s)")
        for line in failures:
            print(f"  - {line}")
        return 1
    print(f"\nOK: {len(casts)} format(s) cast clean, and a video saved back into the library")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
