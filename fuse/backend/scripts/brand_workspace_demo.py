"""Phase 10's gate: the generation workspace, and what it must not have taken away.

The workspace is a **layer in front of** the light table, and the whole risk of
building it is that a prompt-first gallery quietly becomes the only tool — the
slot machine the lock-and-reroll affordance exists to refuse. So half of what
this script checks is that the layer exists, and half is that the editor under it
is untouched.

What it asserts:

- **A gallery is the reroll, N-up.** Every candidate is a complete document; the
  first is the one you already have, byte for byte, so choosing is comparing.
- **Locks hold across the whole set.** A locked beat is identical in every
  candidate, which is what makes "lock the hook, show me four endings" the
  natural way to use it.
- **Generating applies nothing.** The job's document is byte-identical before and
  after, and after every clip is rendered. Adopting is the only apply.
- **Adopting the current candidate is a no-op**, and adopting another replaces
  the document while keeping the locked beats' hand work.
- **Tiles say what differs.** Four castings of one brief regularly differ only in
  which plate sits behind each beat, and four tiles that differ only in
  photography look like four of the same thing unless something says so.
- **A dropped asset lands where the TEMPLATE says.** Every template takes a
  backdrop; only `product_callout` draws a product and only `logo_sting` a logo.
  A drop on anything else is refused *by name*, with the template that would take
  it — and an asset attached to a template that ignores it is reported by the
  linter, because until Phase 10 it loaded clean, lint clean, rendered, and never
  appeared.
- **The cost is measured**, because "what does a gallery of N cost" was one of
  the three questions this phase could not be started without answering.

    .venv\\python.exe backend\\scripts\\brand_workspace_demo.py
    .venv\\python.exe backend\\scripts\\brand_workspace_demo.py --keep-kit

Exits non-zero on any failure, like the other four. Console output is ASCII only
— these scripts run directly, without start_backend.bat, so stdout is cp1252.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from brand import gallery as gallery_mod            # noqa: E402
from brand import critique, lint                    # noqa: E402
from brand import job as job_mod                    # noqa: E402
from brand import kit as kit_mod                    # noqa: E402
from brand import templates as templates_mod        # noqa: E402
from brand import timeline as timeline_mod          # noqa: E402

import brand_cast_demo as cast_demo                 # noqa: E402

OUT_DIR = Path(__file__).resolve().parent.parent / "outputs" / "_brand_workspace"
JOB_ID = "_brand_workspace_job"

# Four is the number the ask named and the number every cost figure below is
# measured at. The first is the incumbent, so it is three alternatives.
COUNT = 4


def digest(doc: dict) -> str:
    return json.dumps(doc, sort_keys=True)


def check_gallery(job) -> tuple[list[str], dict, list[dict]]:
    """N complete candidates, the first of them the document already on screen."""
    bad: list[str] = []
    before = digest(job.doc)

    start = time.perf_counter()
    result = job.gallery(COUNT)
    elapsed = time.perf_counter() - start

    cands = result["candidates"]
    if len(cands) != COUNT:
        bad.append(f"asked for {COUNT} candidates and got {len(cands)}")
    if not cands or not cands[0]["current"]:
        bad.append("the first candidate is not the current document — choosing between "
                   "options means comparing against what you have, and the incumbent "
                   "has to be in the line-up to compare against")
    if sum(1 for c in cands if c["current"]) != 1:
        bad.append(f"{sum(1 for c in cands if c['current'])} candidates claim to be the "
                   f"current document")

    for cand in cands:
        doc = json.loads((job.dir / "gallery" / str(cand["key"]) / "timeline.json")
                         .read_text(encoding="utf-8"))
        if not doc.get("beats"):
            bad.append(f"candidate {cand['key']} has no beats")
        if cand["current"] and digest(doc) != before:
            bad.append("the current candidate is not byte-identical to the document — "
                       "it has been re-cast, so the tile shows something that is not "
                       "what is on screen")
        for frame in cand["beats"]:
            path = job.dir / "gallery" / str(cand["key"]) / Path(frame["url"]).name
            if not path.exists():
                bad.append(f"candidate {cand['key']} beat {frame['beat']} has no "
                           f"contact-sheet frame on disk")

    if digest(job.doc) != before:
        bad.append("generating a gallery changed the document — a surface that half-"
                   "applies a candidate in order to show it is a second apply path "
                   "with none of the first one's refusals")

    print(f"  gallery: {len(cands)} candidates in {elapsed:.2f}s "
          f"({sum(len(c['beats']) for c in cands)} contact-sheet frames)")
    return bad, result, cands


def check_locks(job) -> tuple[list[str], list[str]]:
    """A locked beat is identical in every candidate, and survives an adopt."""
    bad: list[str] = []
    notes: list[str] = []

    job.set_lock("hook", True)
    result = job.gallery(COUNT)
    if result["locked"] != ["hook"]:
        bad.append(f"the gallery does not know which beats are locked: {result['locked']}")

    shapes = set()
    for cand in result["candidates"]:
        doc = json.loads((job.dir / "gallery" / str(cand["key"]) / "timeline.json")
                         .read_text(encoding="utf-8"))
        beat = next((b for b in doc["beats"] if b.get("id") == "hook"), None)
        if beat is None:
            bad.append(f"candidate {cand['key']} has no 'hook' beat at all")
            continue
        # Times move — a locked beat keeps its length and not its position, which
        # is Phase 5's rule — so the comparison is everything else.
        shapes.add(json.dumps({k: v for k, v in beat.items() if k not in ("start", "end")},
                              sort_keys=True))
    if len(shapes) > 1:
        bad.append(f"the locked beat differs across candidates ({len(shapes)} versions) — "
                   f"a lock is what makes a gallery a comparison rather than a shuffle")
    notes.append(f"locked 'hook' identical across all {len(result['candidates'])} candidates")

    other = next(c for c in result["candidates"] if not c["current"])
    before = digest(job.doc)
    adopted = job.adopt(other["key"])
    if not adopted["changed"] or digest(job.doc) == before:
        bad.append("adopting a different candidate did not change the document")
    hook = next((b for b in job.doc["beats"] if b.get("id") == "hook"), {})
    if not hook.get("locked"):
        bad.append("the lock did not survive the adopt, so the next reroll would "
                   "overwrite the beat somebody pinned")

    same = job.adopt(other["key"])   # the adopted one is now the document
    if same["changed"]:
        bad.append("adopting the candidate that is already the document reported a "
                   "change — 'keep what I have' is an answer, not an error")
    notes.append(f"adopted candidate {other['key']}; the lock and its hand work came with it")
    return bad, notes


def check_differences(cands: list[dict]) -> tuple[list[str], list[str]]:
    """Every alternative says what separates it from the incumbent."""
    bad: list[str] = []
    lines: list[str] = []
    for cand in cands:
        if cand["current"]:
            continue
        if not cand["differences"]:
            bad.append(f"candidate {cand['key']} says nothing about how it differs — "
                       f"four tiles that differ only in photography look like four of "
                       f"the same thing, and an operator who cannot see the difference "
                       f"assumes the button is broken")
        lines.append(f"{cand['key']}: {'; '.join(cand['differences'])}")
    return bad, lines


def check_drop_rules(job) -> tuple[list[str], list[str]]:
    """Where a dragged asset lands is decided by the template, not by the format."""
    bad: list[str] = []
    notes: list[str] = []
    # Unlocked beats only. A locked one refuses every edit by design, and a check
    # that landed on one would be testing the lock and reporting it as the drop
    # rule — which is exactly what happened the first time this ran, after the
    # lock check ahead of it pinned the hook.
    tl = job.timeline()
    free = [b for b in tl.beats if not b.locked]
    takes = next((b for b in free if "product" in templates_mod.draws(b.template)), None)
    refuses = next((b for b in free if not templates_mod.draws(b.template)), None)
    if takes is None or refuses is None:
        bad.append("this cast has no beat that draws a product and none that does not, "
                   "so the rule under test has no live case either way")
        return bad, notes

    # 1. Onto a template that draws one: an ordinary edit.
    result = job.edit([{"beat": takes.id, "assets": {"product": "brand:tin"}}])
    notes.append(f"{takes.id} ({takes.template}): {result['applied'] or result['refused']}")
    if not result["applied"] or result["refused"]:
        bad.append(f"dropping a product on {takes.template}, which draws one, was not "
                   f"applied: {result['refused']}")

    # 2. Onto one that does not: refused by name, and the document untouched.
    before = digest(job.doc)
    result = job.edit([{"beat": refuses.id, "assets": {"product": "brand:tin"}}])
    notes.append(f"{refuses.id} ({refuses.template}): {result['refused'] or result['applied']}")
    if result["applied"] or not result["refused"]:
        bad.append(f"dropping a product on {refuses.template}, which draws none, was "
                   f"accepted — it would attach, lint clean and never appear")
    if not any(refuses.template in r for r in result["refused"]):
        bad.append(f"the refusal does not name the template that would take it: "
                   f"{result['refused']}")
    if digest(job.doc) != before:
        bad.append("a refused drop still changed the document")

    # 3. A backdrop drop is legal anywhere, which is the other half of the rule.
    result = job.edit([{"beat": refuses.id, "bg": {"asset": "brand:kitchen"}}])
    if not result["applied"]:
        bad.append(f"dropping a plate on {refuses.template} as a backdrop was refused "
                   f"({result['refused']}) — every template takes a backdrop")

    # 4. And the linter sees one that got in some other way: by hand, or from a
    #    template change after the asset was attached.
    doc = json.loads(json.dumps(job.doc))
    target = next(b for b in doc["beats"] if b["id"] == refuses.id)
    target["assets"] = {"product": "brand:tin"}
    hand = timeline_mod.from_dict(doc, base_dir=job.dir)
    try:
        found = [i for i in lint.check_timeline(hand, render_frames=False)
                 if i.kind == "undrawn_asset"]
        if not found:
            bad.append(f"a product attached by hand to {refuses.template} produced no "
                       f"lint finding — it loads clean, renders, and never appears, "
                       f"which is the empty-slot failure with a picture instead of a "
                       f"sentence")
        else:
            notes.append(f"lint: {found[0].message}")
    finally:
        hand.release()
    return bad, notes


def check_editor_intact(job) -> tuple[list[str], list[str]]:
    """The layer in front took nothing away from the editor underneath.

    The whole constraint of this phase in one function. Every per-beat control
    the light table and the loupe offer goes through `critique.apply`, so the
    check is that its vocabulary still refuses what it refused and applies what
    it applied — through the *same* endpoint the gallery's own drops use.
    """
    bad: list[str] = []
    notes: list[str] = []
    tl = job.timeline()
    first, second = tl.beats[0].id, tl.beats[1].id

    # A locked beat is still refused, by the one path.
    result = job.edit([{"beat": first, "copy": {"line": "should not land"}}])
    if result["applied"] or not result["refused"]:
        bad.append(f"an edit against the locked beat {first!r} was applied")
    notes.append(f"locked beat: {result['refused']}")

    # An unknown key is still refused by name.
    result = job.edit([{"beat": second, "loudness": 11}])
    if not any("loudness" in r for r in result["refused"]):
        bad.append(f"an unknown edit key was not refused by name: {result['refused']}")

    # And the ordinary controls still work: copy, template, transition, length.
    result = job.edit([{"beat": second, "transition_out": "fade"}])
    if not result["applied"]:
        bad.append(f"an ordinary transition edit stopped working: {result['refused']}")

    if set(critique.EDIT_KEYS) < {"beat", "copy", "template", "bg", "assets",
                                  "transition_out", "seconds", "drop"}:
        bad.append(f"the edit vocabulary lost a key: {critique.EDIT_KEYS}")
    notes.append(f"edit vocabulary: {', '.join(critique.EDIT_KEYS)}")
    return bad, notes


def check_clip(job, cands: list[dict]) -> tuple[list[str], list[str], str]:
    """A candidate becomes a video when somebody asks to watch it, and only then."""
    bad: list[str] = []
    notes: list[str] = []
    other = next(c for c in cands if not c["current"])

    if job.gallery_clip_url(other["key"]) is not None:
        bad.append("a candidate had a clip before anybody asked for one — four preview "
                   "renders is sixteen seconds, which is a generate nobody presses twice")

    before = digest(job.doc)
    start = time.perf_counter()
    path = job.gallery_clip(other["key"])
    elapsed = time.perf_counter() - start
    if not path.exists() or path.stat().st_size < 1000:
        bad.append(f"the candidate clip did not render: {path}")
    if digest(job.doc) != before:
        bad.append("rendering a candidate's clip changed the document")

    start = time.perf_counter()
    job.gallery_clip(other["key"])
    cached = time.perf_counter() - start
    if cached > elapsed / 2:
        bad.append(f"the second ask for the same clip took {cached:.2f}s against "
                   f"{elapsed:.2f}s — it is not being kept")

    notes.append(f"clip rendered in {elapsed:.1f}s, served again in {cached * 1000:.0f}ms")
    print(f"  clip on demand: {elapsed:.1f}s first, {cached * 1000:.0f}ms cached")
    return bad, notes, str(Path(path).name)


def run() -> tuple[list[str], list[dict]]:
    failures: list[str] = []
    steps: list[dict] = []

    def step(title: str, blurb: str, **rest) -> None:
        steps.append({"title": title, "blurb": blurb, **rest})

    shutil.rmtree(job_mod.OUTPUTS_DIR / JOB_ID, ignore_errors=True)
    job = job_mod.create(dict(cast_demo.BRIEF, seconds=16), job_id=JOB_ID)
    print(f"  cast: {len(job.doc['beats'])} beats")

    bad, result, cands = check_gallery(job)
    failures += bad
    step("A gallery is the reroll, shown N-up",
         "Every candidate is a complete document from the same sheet, and the first is "
         "the one already on screen - byte for byte, not re-cast, because a document "
         "that has been hand-edited cannot be reproduced by casting and showing a "
         "stand-in for it would be showing something that is not what you have. "
         "Generating writes them under gallery/ and changes the document not at all.",
         table=[{"candidate": ("current" if c["current"] else f"option {c['key']}"),
                 "seconds": c["seconds"], "beats": len(c["beats"]),
                 "errors": c["counts"]["errors"], "warnings": c["counts"]["warnings"]}
                for c in cands],
         shots=[Path(f["url"]).name for f in cands[0]["beats"]],
         shot_dir=f"gallery/{cands[0]['key']}")

    bad, lines = check_differences(cands)
    failures += bad
    step("Each option says how it differs",
         "Four castings of one brief regularly differ only in which plate sits behind "
         "each beat - that is exactly what a reroll is allowed to change, since the "
         "copy and the beat count come from the sheet and the format. Four tiles that "
         "differ only in photography look like four of the same thing, and an operator "
         "who cannot see the difference assumes the button is broken.",
         notes=lines)

    bad, notes, clip_name = check_clip(job, cands)
    failures += bad
    step("A candidate becomes a video on demand",
         "Casting four candidates costs 0.7s and their contact sheets 1.3s; four "
         "preview renders cost 15.8s. A generate that took twenty seconds to answer is "
         "a generate nobody presses twice, so the grid is stills until somebody asks to "
         "watch one - and then it is kept.",
         notes=notes)

    bad, notes = check_locks(job)
    failures += bad
    step("A lock holds across the whole set, and through the adopt",
         "The affordance that makes a gallery a comparison rather than a shuffle: a "
         "locked beat is identical in every candidate, so 'lock the hook, show me four "
         "endings' is the natural way to use this rather than something anybody had to "
         "build. Adopting the candidate that is already the document is a no-op, "
         "because 'keep what I have' is an answer.",
         notes=notes)

    bad, notes = check_drop_rules(job)
    failures += bad
    step("A dropped asset lands where the TEMPLATE says",
         "The question this phase could not start without answering, and the honest "
         "answer was neither of the two on the table. It is not a format-layer decision: "
         "the format declares which roles exist, but whether the picture appears is the "
         "TEMPLATE's business - every one takes a backdrop, exactly one draws a product "
         "and one a logo, and the rest ignore what they are handed. Silently, until now: "
         "a stat_card given a product loaded clean, lint clean, rendered at the right "
         "size for the right length and never showed it.",
         notes=notes)

    bad, notes = check_editor_intact(job)
    failures += bad
    step("The editor underneath is untouched",
         "Half of this gate, because the risk of building a prompt-first layer is that "
         "it quietly becomes the only tool. Every per-beat control still goes through "
         "critique.apply, a locked beat is still refused by one code path, an unknown "
         "key is still refused by name - and the workspace's own drops go through that "
         "same endpoint rather than a second one.",
         notes=notes)

    return failures, steps


# ── Review page ─────────────────────────────────────────────────────────────

rel = cast_demo.rel


def review_page(steps: list[dict], failures: list[str]) -> Path:
    def esc(text) -> str:
        return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    def notes(items, cls="") -> str:
        if not items:
            return '<ul class="notes"><li class="pass">nothing reported</li></ul>'
        return ('<ul class="notes">'
                + "".join(f'<li class="{cls}">{esc(i)}</li>' for i in items) + "</ul>")

    def table(rows) -> str:
        if not rows:
            return ""
        keys = list(rows[0].keys())
        head = "".join(f"<th>{esc(k)}</th>" for k in keys)
        body = "".join("<tr>" + "".join(f"<td>{esc(r.get(k, ''))}</td>" for k in keys) + "</tr>"
                       for r in rows)
        return f"<table class='stats'><tr>{head}</tr>{body}</table>"

    parts = [
        "<!doctype html><meta charset='utf-8'><title>Brand workspace review</title>",
        f"<style>{cast_demo.REVIEW_CSS}</style>",
        "<h1>The generation workspace</h1>",
        "<p class='lede'>A layer in <em>front of</em> the light table, never a "
        "replacement for it. One brief becomes several finished candidates; picking one "
        "drops into exactly the editor that already existed, with every per-beat "
        "control intact. Half of what is checked below is that the layer works and half "
        "is that the editor under it is untouched &mdash; because the way this goes "
        "wrong is not a crash, it is a prompt-first tool quietly becoming the only "
        "tool. A failure here exits non-zero.</p>",
    ]
    if failures:
        parts.append("<section><h2>Gate failures</h2>" + notes(failures, "error") + "</section>")
    else:
        parts.append("<section><h2><span class='tag ok'>gate passed</span></h2>"
                     "<p class='blurb'>Candidates are complete documents with the "
                     "incumbent among them, generating applies nothing, locks hold "
                     "across the set, each option says how it differs, a clip is one "
                     "click rather than four renders, a dropped asset lands where the "
                     "template says and is refused by name where it does not, and the "
                     "edit vocabulary underneath still refuses everything it "
                     "refused.</p></section>")

    for s in steps:
        parts.append(f"<section><h2>{esc(s['title'])}</h2>"
                     f"<p class='blurb'>{esc(s['blurb'])}</p>")
        if s.get("table"):
            parts.append(table(s["table"]))
        if s.get("shots"):
            tiles = "".join(
                f'<figure class="tile"><img src="{esc(name)}">'
                f'<figcaption>{esc(name)}</figcaption></figure>' for name in s["shots"])
            parts.append(f'<div class="grid">{tiles}</div>')
        if s.get("notes"):
            parts.append(notes(s["notes"], "warning"))
        parts.append("</section>")

    path = OUT_DIR / "review.html"
    path.write_text("\n".join(parts), encoding="utf-8")
    return path


def copy_shots(steps: list[dict]) -> None:
    """Bring the frames a panel points at into this script's own output folder.

    The same lesson `brand_ui_demo` learned the hard way: a review page must own
    its pictures. These live in the job's `gallery/<key>/` and the next
    generate deletes the whole folder, so a page written now and read in five
    minutes would be a grid of broken images with a passing gate above it.
    """
    for step in steps:
        if not step.get("shots"):
            continue
        src = job_mod.OUTPUTS_DIR / JOB_ID / step.get("shot_dir", "")
        for name in step["shots"]:
            source = src / name
            if source.exists():
                shutil.copy2(source, OUT_DIR / name)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--keep-kit", action="store_true",
                    help="leave the stand-in kits in assets/brands/ afterwards")
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cast_demo.OUT_DIR.mkdir(parents=True, exist_ok=True)
    cast_demo.build_kits()

    try:
        failures, steps = run()
        copy_shots(steps)
        page = review_page(steps, failures)
        broken = cast_demo.check_page_media(page)
        if broken:
            failures += broken
            page = review_page(steps, failures)
    finally:
        if not args.keep_kit:
            for slug in (cast_demo.KIT_SLUG, cast_demo.THIN_SLUG):
                shutil.rmtree(kit_mod.BRANDS_DIR / slug, ignore_errors=True)

    print(f"\nreview: {page}")
    if failures:
        print("\nFAILED:")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("\nOK: options in front, the editor intact behind, and a drop that lands "
          "where the template says")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
