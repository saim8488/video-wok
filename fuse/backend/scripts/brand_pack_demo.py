"""Trend packs, held to what a skin may and may not change — the Phase 11 gate.

A pack is content anybody can drop into `assets/packs/`, and everything in it
only affects how a video *feels*. That is exactly what makes it dangerous to
leave unchecked: a typo in a pack file is a repair, not an error, so a pack
naming a transition that does not exist loads, casts, renders and exits 0 while
quietly doing nothing. And a skin that reached past the skin — a pack that
changed which template draws a beat, which plate sits behind it, or how long it
runs — would be a second casting surface with none of the first one's rules.

So this checks both halves, and exits non-zero on any failure:

- **The library.** Every shipped pack loads with zero notes, is distinct from
  every other, and says what it is for.
- **The skin, and only the skin.** Every shipped pack is cast against every
  format. Each document must load with zero repairs and lint without errors
  (duplicate frames included — a narrower move rotation is how two beats end up
  framed alike), every cut must be the pack's answer to the format's cut, every
  unpinned still must move the pack's way, and a move the format *pinned* must
  survive. Then the same brief without a pack, compared beat by beat: templates,
  copy, plates and durations must be identical.
- **Precedence.** The sheet beats the pack beats the format, for the caption band
  and for the bed.
- **The bed.** A pack's sound reaches the document as `pack:<name>`, resolves in
  that pack and no other, and reaches the mixed file. An uncleared bed is a lint
  **error**; a cleared one is not; an IP trend is a warning. Three dangling
  `pack:` references are each a repair by name.
- **A hostile pack.** One case per note path, each named, and the pack still
  applies what it could.
- **Restyle.** A job switched to another pack keeps every locked beat byte for
  byte, keeps the templates, plates and durations of the rest, names the
  hand-edited beat it overwrote, and a later reroll still wears the pack.
- **The brief writer** is told the pack's cadence, after the brand's rules; the
  sheet it returns names the pack. No model is called.
- **Save-as-format** says out loud that the cuts it saved were a pack's.

    .venv\\python.exe backend\\scripts\\brand_pack_demo.py
    .venv\\python.exe backend\\scripts\\brand_pack_demo.py --video

Console output is ASCII only — these scripts run directly, without
start_backend.bat, so stdout is cp1252.
"""
from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import FFMPEG_EXE, OUTPUTS_DIR                         # noqa: E402
from brand import author, cast, compose, critique, formats, lint  # noqa: E402
from brand import job as job_mod                                  # noqa: E402
from brand import kit as kit_mod                                  # noqa: E402
from brand import packs as packs_mod                              # noqa: E402
from brand import preview                                         # noqa: E402
from brand import timeline as timeline_mod                        # noqa: E402
from brand import transitions as transitions_mod                  # noqa: E402

import brand_cast_demo as cast_demo                               # noqa: E402
import brand_format_demo as format_demo                           # noqa: E402

OUT_DIR = Path(__file__).resolve().parent.parent / "outputs" / "_brand_pack"
KIT_SLUG = "_demo_pack"
JOB_ID = "_brand_pack_job"

# Packs this gate writes into `assets/packs/` and removes afterwards. They live
# beside the shipped ones, so they are prefixed unmistakably and cleaned up in a
# `finally` — a leftover one would show up in the app's pack picker.
FIXTURE_PREFIX = "_demo_"
BED_PACK = f"{FIXTURE_PREFIX}bed"
CLEARED_PACK = f"{FIXTURE_PREFIX}cleared"
HOSTILE_PACK = f"{FIXTURE_PREFIX}hostile"
BROKEN_PACK = f"{FIXTURE_PREFIX}broken"

# The format the restyle, precedence and bed checks cast against. The workhorse,
# and the one whose `hook` pins a move — which is the only live case for "a pack's
# rotation does not overrule a format's pinned move".
WORKHORSE = "problem-proof-offer"


# ── Fixtures ────────────────────────────────────────────────────────────────

def build_kit() -> Path:
    """The format gate's kit under this gate's name: seven plates, a product, a logo."""
    root = kit_mod.BRANDS_DIR / KIT_SLUG
    shutil.rmtree(root, ignore_errors=True)
    for role, asset, size, hues, cutout in format_demo.PLATES:
        folder = root / role
        folder.mkdir(parents=True, exist_ok=True)
        cast_demo._plate(size, hues, cutout).save(folder / f"{asset}.png")
    (root / "brand.json").write_text(json.dumps({
        "name": "Northbound Coffee (packs)",
        "tone": ["dry", "confident", "unfussy"],
        "do_not": ["no exclamation marks"],
        "rights_confirmed": True,
    }, indent=2), encoding="utf-8")
    return root


def _tone(path: Path, seconds: float, hz: float = 110.0) -> Path:
    """A stand-in sound bed. Only that it is audio, and loops, matters."""
    rate = 22050
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(
            int(7000 * math.sin(2 * math.pi * hz * i / rate)).to_bytes(2, "little", signed=True)
            for i in range(int(rate * seconds))))
    return path


def _write_pack(slug: str, doc, *, bed: str = "") -> Path:
    root = packs_mod.PACKS_DIR / slug
    shutil.rmtree(root, ignore_errors=True)
    root.mkdir(parents=True, exist_ok=True)
    text = doc if isinstance(doc, str) else json.dumps(doc, indent=2)
    (root / packs_mod.MANIFEST).write_text(text, encoding="utf-8")
    if bed:
        _tone(root / packs_mod.AUDIO_DIR / f"{bed}.wav", 3.0)
    return root


def build_fixture_packs() -> None:
    """Four packs: one per claim that needs a file on disk rather than a dict."""
    _write_pack(BED_PACK, {
        "label": "Demo bed", "description": "A bed with no rights affirmation, and an IP flag.",
        "transitions": {"*": "fade"}, "motions": ["push_in", "pull_out"],
        "captions": "top", "bed": "loop", "duck": False,
        "copy": ["Say it like a sports commentator."], "ip": True,
    }, bed="loop")
    _write_pack(CLEARED_PACK, {
        "label": "Demo cleared", "description": "The same bed, licensed.",
        "transitions": {"*": "fade"}, "motions": ["push_in", "pull_out"],
        "bed": "loop", "rights_confirmed": True,
    }, bed="loop")
    # One case per note path. The list is the point: a short report here means a
    # check stopped firing, exactly as in `brand_timeline_demo.py`.
    _write_pack(HOSTILE_PACK, {
        "label": "Demo hostile",
        "transitions": {
            "swoosh": "fade",                       # unknown source transition
            "fade": ["whip_left", "zoom_blur"],     # one bad entry in a rotation
            "push_up": ["nope", "also_nope"],       # a rotation left empty
        },
        "motions": ["push_in", "spin"],             # a bad move, leaving a rotation of one
        "captions": "sideways",                     # unknown band
        "bed": "missing_track",                     # no such file
        "copy": ["x" * 400] + [f"line {i}" for i in range(12)],
    })
    _write_pack(BROKEN_PACK, "{ this is not json")


def remove_fixture_packs() -> None:
    for slug in (BED_PACK, CLEARED_PACK, HOSTILE_PACK, BROKEN_PACK):
        shutil.rmtree(packs_mod.PACKS_DIR / slug, ignore_errors=True)


def shipped() -> list[packs_mod.Pack]:
    return [p for p in packs_mod.list_packs() if not p.slug.startswith(FIXTURE_PREFIX)]


def sheet_for(fmt: formats.Format, pack: str = "", **extra) -> dict:
    sheet = format_demo.brief(fmt)
    sheet["brand"] = KIT_SLUG
    if pack:
        sheet["trend_pack"] = pack
    sheet.update(extra)
    return sheet


# ── Half one: the library ───────────────────────────────────────────────────

def check_library() -> list[str]:
    failures: list[str] = []
    library = shipped()
    if len(library) < 3:
        failures.append(f"only {len(library)} trend pack(s) ship — expected at least 3")

    seen: dict[str, str] = {}
    for pack in library:
        where = f"pack {pack.slug}"
        failures += [f"{where}: loads with a note: {n}" for n in pack.notes]
        if not pack.description.strip():
            failures.append(f"{where}: no description — a picker needs to say when to reach for it")
        if not pack.copy:
            failures.append(f"{where}: no copy guidance — the cadence is half of a trend")
        if not (pack.transitions or pack.motions or pack.captions or pack.bed):
            failures.append(f"{where}: changes nothing a video wears")
        for key, rotation in pack.transitions.items():
            for name in rotation:
                if not transitions_mod.known(name):
                    failures.append(f"{where}: {key} -> unknown {name!r}")
        if pack.motions and len(pack.motions) < packs_mod.MIN_MOTIONS:
            failures.append(f"{where}: a move rotation of one survived loading")
        skin = json.dumps([pack.transitions, pack.motions, pack.captions, pack.bed],
                          sort_keys=True)
        if skin in seen:
            failures.append(f"{where}: wears exactly the same skin as {seen[skin]}")
        seen[skin] = pack.slug
        json.dumps(pack.summary())
        print(f"  {pack.slug:14s} cuts={pack.transitions} moves={pack.motions} "
              f"band={pack.captions or '-'} bed={pack.bed or '-'}")
    return failures


# ── Half two: the skin, and only the skin ───────────────────────────────────

def _still_moves(doc: dict) -> dict[str, str]:
    return {b["id"]: b["bg"]["motion"] for b in doc["beats"]
            if isinstance(b.get("bg"), dict) and b["bg"].get("motion")
            and b["bg"]["motion"] != timeline_mod.CLIP_MOTION}


def _expected_cuts(table: dict[str, list[str]], bases: list[str]) -> list[str]:
    """The pack's map applied by hand: exact key, else `*`, each key rotating on its own."""
    count: dict[str, int] = {}
    out = []
    for base in bases:
        key = base if base in table else ("*" if "*" in table else None)
        if key is None:
            out.append(base)
            continue
        out.append(table[key][count.get(key, 0) % len(table[key])])
        count[key] = count.get(key, 0) + 1
    return out


def check_skin(pack: packs_mod.Pack, fmt: formats.Format) -> tuple[list[str], dict]:
    """One pack over one format: clean, dressed the pack's way, and nothing more."""
    where = f"{pack.slug} x {fmt.slug}"
    failures: list[str] = []
    try:
        tl, casting = cast.build(sheet_for(fmt, pack.slug), base_dir=OUT_DIR)
    except (cast.CastError, timeline_mod.TimelineError) as exc:
        return [f"{where}: will not cast: {exc}"], {}
    try:
        failures += [f"{where}: loader repaired a packed cast: {r}" for r in tl.repairs]
        issues = lint.check_timeline(tl)
        failures += [f"{where}: lint error {i.element}: {i.message}"
                     for i in issues if i.severity == "error"]
        failures += [f"{where}: cast note from a shipped pack: {n}" for n in casting.notes
                     if str(n).startswith(f"pack {pack.slug}")]

        doc = casting.doc
        if doc.get("trend_pack") != pack.slug:
            failures.append(f"{where}: document names pack {doc.get('trend_pack')!r}")

        # Every cut is the pack's answer to the format's cut — worked out here from
        # the pack's own map, not by asking `Pack.restyle`. Checking the caster
        # against the function the caster calls is circular: break `restyle` and
        # both agree on the wrong answer. The first version did exactly that, and
        # a mutation making every pack dress nothing passed this check.
        expected = _expected_cuts(pack.transitions,
                                  [p.role.transition_out for p in casting.placements])
        for i, (beat, want) in enumerate(zip(doc["beats"][:-1], expected[:-1])):
            got = beat.get("transition_out", transitions_mod.DEFAULT)
            if got != want:
                failures.append(f"{where}: beat {beat['id']} cuts {got!r}, pack says {want!r}")

        # Every unpinned still moves the pack's way; a pinned move survives.
        pinned = {p.beat_id: p.role.motion for p in casting.placements if p.role.motion}
        for bid, move in _still_moves(doc).items():
            if bid in pinned:
                if move != pinned[bid]:
                    failures.append(f"{where}: beat {bid} pinned {pinned[bid]!r} by the format "
                                    f"but the pack moved it {move!r}")
            elif pack.motions and move not in pack.motions:
                failures.append(f"{where}: beat {bid} moves {move!r}, outside the pack's "
                                f"{pack.motions}")

        # The skin and only the skin: the same brief with no pack.
        plain = cast.cast(sheet_for(fmt), base_dir=OUT_DIR).doc
        for a, b in zip(plain["beats"], doc["beats"]):
            for key in ("id", "template", "slots", "duration", "assets"):
                if a.get(key) != b.get(key):
                    failures.append(f"{where}: beat {a.get('id')} {key} changed under a pack "
                                    f"({a.get(key)!r} -> {b.get(key)!r})")
            if (a.get("bg") or {}).get("asset") != (b.get("bg") or {}).get("asset"):
                failures.append(f"{where}: beat {a.get('id')} plate changed under a pack")
        if len(plain["beats"]) != len(doc["beats"]):
            failures.append(f"{where}: a pack changed the beat count")

        row = {"pack": pack.slug, "format": fmt.slug,
               "cuts": [b.get("transition_out", "cut") for b in doc["beats"][:-1]],
               "moves": _still_moves(doc), "issues": issues}
        return failures, row
    finally:
        tl.release()


def check_precedence(fmt: formats.Format) -> list[str]:
    failures: list[str] = []
    # Pack over format: the fixture pack names a band, the workhorse names none.
    doc = cast.cast(sheet_for(fmt, BED_PACK), base_dir=OUT_DIR).doc
    if (doc.get("captions") or {}).get("band") != "top":
        failures.append(f"pack band did not apply: {doc.get('captions')!r}")
    # Sheet over pack.
    doc = cast.cast(sheet_for(fmt, BED_PACK, captions="bottom"), base_dir=OUT_DIR).doc
    if (doc.get("captions") or {}).get("band") != "bottom":
        failures.append(f"sheet band did not win over the pack's: {doc.get('captions')!r}")
    # A sheet's own bed wins over the pack's, and the pack's duck does not ride along.
    own = _tone(OUT_DIR / "own_bed.wav", 2.0)
    doc = cast.cast(sheet_for(fmt, BED_PACK, audio={"bed": own.name}), base_dir=OUT_DIR).doc
    if (doc.get("audio") or {}).get("bed") != own.name:
        failures.append(f"sheet bed did not win over the pack's: {doc.get('audio')!r}")
    if "duck" in (doc.get("audio") or {}):
        failures.append("the pack's duck setting rode along with a bed that is not the pack's")
    return failures


def check_bed(fmt: formats.Format, *, video: bool) -> tuple[list[str], dict]:
    failures: list[str] = []
    info: dict = {}

    tl, casting = cast.build(sheet_for(fmt, BED_PACK), base_dir=OUT_DIR)
    try:
        audio = casting.doc.get("audio") or {}
        if audio.get("bed") != f"pack:loop":
            failures.append(f"pack bed did not reach the document: {audio!r}")
        if audio.get("duck") is not False:
            failures.append(f"pack duck setting did not travel with its bed: {audio!r}")
        failures += [f"bed pack: loader repaired: {r}" for r in tl.repairs]
        if tl.audio.bed is None or tl.audio.bed.parent.parent.name != BED_PACK:
            failures.append(f"pack:loop did not resolve inside {BED_PACK}: {tl.audio.bed}")
        issues = lint.check_timeline(tl, render_frames=False)
        rights = [i for i in issues if i.kind == "rights" and i.severity == "error"]
        if not any(BED_PACK in i.element for i in rights):
            failures.append("an uncleared pack bed is not a lint error")
        if not any(i.kind == "ip" and i.severity == "warning" for i in issues):
            failures.append("an IP trend is not flagged")
        info["issues"] = [i for i in issues if i.kind in ("rights", "ip")]

        # Round trip: the reference is written back as it was written.
        again = timeline_mod.from_dict(timeline_mod.to_dict(tl), base_dir=OUT_DIR)
        if again.repairs:
            failures.append(f"a packed document does not round-trip: {again.repairs}")
        again.release()
    finally:
        tl.release()

    # Cleared: no rights error.
    tl, _ = cast.build(sheet_for(fmt, CLEARED_PACK), base_dir=OUT_DIR)
    try:
        if any(i.kind == "rights" for i in lint.check_timeline(tl, render_frames=False)):
            failures.append("a cleared pack bed is still reported as uncleared")

        # The mix reaches the file. Two beats at preview size — the claim is that
        # a `pack:` bed survives into ffmpeg, not anything about the frames.
        doc = timeline_mod.to_dict(tl)
        doc["beats"] = doc["beats"][:2]
        doc["beats"][-1].pop("transition_out", None)
        short = timeline_mod.from_dict(doc, base_dir=OUT_DIR)
        try:
            result = preview.render_preview(short, OUT_DIR / "bed_mix", profile=preview.PREVIEW)
        finally:
            short.release()
        probe = subprocess.run([FFMPEG_EXE, "-hide_banner", "-i", result["final_path"]],
                               capture_output=True, text=True, encoding="utf-8",
                               errors="replace").stderr
        if "Audio:" not in probe:
            failures.append("the preview of a pack-bedded document has no audio stream")
        info["mix"] = f"bed_mix/{Path(result['final_path']).name}"
    finally:
        tl.release()

    # Three dangling `pack:` references, each a repair by name.
    base = {"ratio": "9:16", "beats": [{"id": "only", "template": "hook_slam",
                                       "slots": {"line": "hello"}}]}
    for label, extra, needle in (
        ("no pack named", {"audio": {"bed": "pack:loop"}}, "names none"),
        ("pack not installed", {"trend_pack": "gone-pack", "audio": {"bed": "pack:loop"}},
         "not installed"),
        ("no such sound", {"trend_pack": BED_PACK, "audio": {"bed": "pack:other"}},
         "no sound 'other'"),
    ):
        tl = timeline_mod.from_dict({**base, **extra}, base_dir=OUT_DIR)
        hits = [r for r in tl.repairs if needle in r.what]
        if not hits:
            failures.append(f"dangling pack bed ({label}) was not repaired by name: "
                            f"{[str(r) for r in tl.repairs]}")
        tl.release()
    return failures, info


def check_hostile(fmt: formats.Format) -> tuple[list[str], list[str]]:
    failures: list[str] = []
    pack = packs_mod.load(HOSTILE_PACK)
    text = [str(n) for n in pack.notes]
    for needle in ("'swoosh' is not a transition", "unknown transition 'zoom_blur'",
                   "nothing usable left", "unknown backdrop move 'spin'",
                   "rotation of 1 move", "unknown caption band 'sideways'",
                   "no audio/missing_track", "cut short", "only the first"):
        if not any(needle in n for n in text):
            failures.append(f"hostile pack: no note containing {needle!r}")
    if pack.transitions.get("fade") != ["whip_left"]:
        failures.append(f"hostile pack: the usable half of a rotation was lost: "
                        f"{pack.transitions}")
    if pack.motions:
        failures.append("hostile pack: a rotation of one move was kept")

    broken = packs_mod.load(BROKEN_PACK)
    if not any("unreadable" in str(n) for n in broken.notes):
        failures.append("an unreadable pack.json is not reported")

    # Its notes reach the cast, prefixed, and the document still loads clean.
    tl, casting = cast.build(sheet_for(fmt, HOSTILE_PACK), base_dir=OUT_DIR)
    try:
        carried = [str(n) for n in casting.notes if str(n).startswith(f"pack {HOSTILE_PACK}")]
        if len(carried) < len(text):
            failures.append(f"hostile pack: {len(text)} notes, {len(carried)} reached the cast")
        failures += [f"hostile pack: loader repaired: {r}" for r in tl.repairs]
    finally:
        tl.release()

    # An unknown pack is a note, not a failure, and is not written into the document.
    casting = cast.cast(sheet_for(fmt, "no-such-pack"), base_dir=OUT_DIR)
    if not any("no trend pack 'no-such-pack'" in str(n) for n in casting.notes):
        failures.append("an unknown pack in a sheet is not noted")
    if casting.doc.get("trend_pack"):
        failures.append("an unknown pack was written into the document")
    return failures, text


def check_restyle(fmt: formats.Format) -> tuple[list[str], dict]:
    failures: list[str] = []
    shutil.rmtree(OUTPUTS_DIR / JOB_ID, ignore_errors=True)
    job = job_mod.create(sheet_for(fmt), job_id=JOB_ID)
    try:
        ids = [b["id"] for b in job.doc["beats"]]
        locked, edited = ids[1], ids[2]
        job.set_lock(locked, True)
        # A hand edit on a beat that is NOT locked: restyle re-derives it, and has
        # to say so. Retimed rather than recopied, so the check below can tell
        # "re-derived" from "kept" by a number.
        job.edit([{"beat": edited, "seconds": 3.33}])
        before = json.loads(json.dumps(job.doc))
        state = job.restyle("snap-cut")

        after = job.doc
        if after.get("trend_pack") != "snap-cut":
            failures.append(f"restyle did not dress the document: {after.get('trend_pack')!r}")
        b_by = {b["id"]: b for b in before["beats"]}
        a_by = {b["id"]: b for b in after["beats"]}
        strip = lambda b: {k: v for k, v in b.items() if k not in ("start", "end")}
        if strip(a_by[locked]) != strip(b_by[locked]):
            failures.append(f"restyle changed locked beat {locked}")
        if edited not in state.get("overwritten", []):
            failures.append(f"restyle did not name the hand-edited beat it overwrote: "
                            f"{state.get('overwritten')}")
        if abs((a_by[edited]["end"] - a_by[edited]["start"]) - 3.33) < 0.01:
            failures.append("restyle kept an unlocked hand edit — it was supposed to re-derive it")
        for bid in ids:
            if bid in (locked, edited):
                continue
            for key in ("template", "slots"):
                if a_by[bid].get(key) != b_by[bid].get(key):
                    failures.append(f"restyle changed beat {bid} {key}")
            if (a_by[bid].get("bg") or {}).get("asset") != (b_by[bid].get("bg") or {}).get("asset"):
                failures.append(f"restyle changed beat {bid}'s plate")
        cuts = [b.get("transition_out", "cut") for b in after["beats"][:-1]]
        if cuts == [b.get("transition_out", "cut") for b in before["beats"][:-1]]:
            failures.append("restyle to snap-cut changed no cut at all")

        # The pack sticks: a reroll of a restyled job still wears it.
        job.reroll()
        if job.doc.get("trend_pack") != "snap-cut":
            failures.append("a reroll after restyle dropped the pack")

        # And comes off.
        job.restyle("")
        if job.doc.get("trend_pack"):
            failures.append("restyle to no pack left one on")
        try:
            job.restyle("no-such-pack")
            failures.append("restyle to an uninstalled pack was accepted")
        except job_mod.JobError:
            pass
        return failures, {"before": cuts and [b.get("transition_out", "cut")
                                               for b in before["beats"][:-1]],
                          "after": cuts, "overwritten": state.get("overwritten")}
    finally:
        tl = job._timeline
        if tl is not None:
            tl.release()
        shutil.rmtree(OUTPUTS_DIR / JOB_ID, ignore_errors=True)


def check_brief(fmt: formats.Format) -> list[str]:
    failures: list[str] = []
    kit = kit_mod.load(KIT_SLUG)
    pack = packs_mod.load("quiet-luxury")
    system = author._brief_system(fmt, kit, 20.0, pack)
    for line in pack.copy:
        if line not in system:
            failures.append(f"brief prompt is missing the pack's line {line!r}")
    if system.find(pack.copy[0]) < system.find("Never:"):
        failures.append("the pack's cadence comes before the brand's do-nots — the brand has to win")
    if pack.copy[0] in author._brief_system(fmt, kit, 20.0):
        failures.append("pack guidance leaked into a brief with no pack")
    if pack.copy[0] not in author._choose_system([fmt], kit, 20.0, pack):
        failures.append("the format-choosing prompt is missing the pack's cadence")

    # The sheet names the pack. The model call is stubbed with a valid reply.
    reply = json.dumps({r.id: format_demo._block(r.templates[0], 0) for r in fmt.roles})
    real = author._ask
    author._ask = lambda *a, **k: reply
    try:
        sheet, _ = author.write_brief("storage tins", fmt, kit=kit, pack=pack)
    finally:
        author._ask = real
    if sheet.get("trend_pack") != pack.slug:
        failures.append(f"write_brief did not put the pack in the sheet: {sheet.get('trend_pack')!r}")
    return failures


def check_save_format(fmt: formats.Format) -> list[str]:
    doc = cast.cast(sheet_for(fmt, "snap-cut"), base_dir=OUT_DIR).doc
    derived = formats.from_timeline(doc, slug="zz-pack-probe", kit=kit_mod.load(KIT_SLUG))
    failures = []
    if not any(n.where == "trend pack" and "snap-cut" in n.what for n in derived.notes):
        failures.append("save-as-format did not say the cuts it saved were a pack's")
    if "snap-cut" in json.dumps(derived.doc):
        failures.append("the pack's name travelled into a saved format")
    return failures


# ── Review page ─────────────────────────────────────────────────────────────

def review_page(rows: list[dict], bed: dict, restyle: dict, hostile: list[str],
                failures: list[str]) -> Path:
    css = cast_demo.REVIEW_CSS
    parts = [f"<!doctype html><meta charset='utf-8'><title>Trend packs</title><style>{css}</style>",
             "<h1>Trend packs — Phase 11</h1>",
             "<p class='lede'>Every shipped pack over every format. Each row is the cut "
             "out of each beat as the pack dressed it; the gate checks each against the "
             "pack's own map and checks that nothing but the skin moved.</p>"]
    if failures:
        parts.append(cast_demo._notes_html(failures, "error"))
    parts.append("<section><h2>Skin over structure</h2>")
    for row in rows:
        moves = ", ".join(f"{k}:{v}" for k, v in row["moves"].items())
        parts.append(f"<h3>{cast_demo._esc(row['pack'])} <span class='tag'>"
                     f"{cast_demo._esc(row['format'])}</span></h3>"
                     f"<p class='blurb'><code>{' | '.join(row['cuts'])}</code><br>"
                     f"<small>{cast_demo._esc(moves)}</small></p>")
    parts.append("</section>")
    parts.append("<section><h2>The bed</h2>")
    parts.append(cast_demo._issues_html(bed.get("issues") or []))
    if bed.get("mix"):
        parts.append(f"<video controls src='{bed['mix']}'></video>")
    parts.append("</section><section><h2>Restyle</h2>")
    parts.append(f"<pre>{cast_demo._esc(cast_demo._json(restyle))}</pre></section>")
    parts.append("<section><h2>A hostile pack's notes</h2>")
    parts.append(cast_demo._notes_html(hostile))
    parts.append("</section>")
    page = OUT_DIR / "review.html"
    page.write_text("\n".join(parts), encoding="utf-8")
    return page


def main() -> int:
    ap = argparse.ArgumentParser(description="Trend pack gate (Phase 11)")
    ap.add_argument("--keep-kit", action="store_true",
                    help="leave the stand-in kit and fixture packs on disk afterwards")
    ap.add_argument("--video", action="store_true",
                    help="also render one preview per shipped pack (slow)")
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    failures: list[str] = []
    build_kit()
    build_fixture_packs()
    try:
        print("library:")
        failures += check_library()

        workhorse = formats.load(WORKHORSE)
        rows: list[dict] = []
        print("\nskin over structure:")
        for pack in shipped():
            for fmt in formats.list_formats():
                problems, row = check_skin(pack, fmt)
                failures += problems
                if row:
                    rows.append(row)
            print(f"  {pack.slug}: {len(formats.names())} formats, "
                  f"{sum(1 for f in failures if f.startswith(pack.slug))} failure(s)")
            if args.video:
                tl, _ = cast.build(sheet_for(workhorse, pack.slug), base_dir=OUT_DIR)
                try:
                    preview.render_preview(tl, OUT_DIR / f"pack_{pack.slug}")
                finally:
                    tl.release()

        print("\nprecedence:")
        got = check_precedence(workhorse)
        failures += got
        print(f"  {len(got)} failure(s)")

        print("\nbed:")
        got, bed = check_bed(workhorse, video=args.video)
        failures += got
        print(f"  {len(got)} failure(s)")

        print("\nhostile pack:")
        got, hostile = check_hostile(workhorse)
        failures += got
        for line in hostile:
            print(f"  [note] {line[:110]}")

        print("\nrestyle:")
        got, restyle = check_restyle(workhorse)
        failures += got
        print(f"  {json.dumps(restyle)}")

        print("\nbrief writer:")
        got = check_brief(workhorse)
        failures += got
        print(f"  {len(got)} failure(s)")

        print("\nsave-as-format:")
        got = check_save_format(workhorse)
        failures += got
        print(f"  {len(got)} failure(s)")

        page = review_page(rows, bed, restyle, hostile, failures)
        failures += cast_demo.check_page_media(page)
        print(f"\nreview: {page}")
    finally:
        if not args.keep_kit:
            shutil.rmtree(kit_mod.BRANDS_DIR / KIT_SLUG, ignore_errors=True)
            remove_fixture_packs()

    if failures:
        print(f"\nFAIL: {len(failures)} problem(s)")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("\nPASS: every pack dresses every format, and only dresses it")
    return 0


if __name__ == "__main__":
    sys.exit(main())
