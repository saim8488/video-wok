"""Phase 5's gate: the job layer the light table and the loupe are built on.

Phase 4 proved a brief becomes a document. This proves the thing that happens
next — a person changing it — and every claim here is one a UI would otherwise
be the only place to discover was false.

Eight checks, each because the alternative rots quietly:

- **A locked beat survives a reroll byte for byte.** The whole affordance. It is
  checked against the *serialised* beat rather than against a summary, because a
  reroll that preserves the template and the copy while quietly changing the
  backdrop move still moves the picture.
- **A reroll changes the beats it can change.** The other half, and the one that
  fails silently: a reroll that returned the same document every time would look
  like a working button. It was briefly exactly that — locked beats did not
  consume a rotation step, so the shift `variant` applied was cancelled by the
  number of locks ahead of each pick and half the grid came back identical.
- **A locked beat's length is honoured verbatim and the total still lands.**
  `pace()` divides the remainder over the free beats and iterates to a fixed
  point; a locked beat is removed from the division rather than clamped into the
  format's range, which is the difference between keeping a nudge and undoing it.
- **An edit against a locked beat is refused and the document is untouched.**
  Not "refused" alone: a refusal reported next to a document that changed anyway
  is worse than no refusal.
- **The job round-trips through disk with zero new repairs.** Same contract as
  `to_dict`'s, one level up: everything a UI does is a write followed by a read.
- **Editing one beat re-renders one thumbnail, and a locked beat's survives a
  reroll.** The light table is a dozen pictures and an edit touches one of them.
  Two faults live here and both happened: a hash that ignores something the
  picture depends on serves the old frame forever, and a hash that covers
  something it does *not* depend on redraws frames that did not change — a beat's
  absolute `start`/`end` shift whenever anything before it re-times, so hashing
  them redrew every locked beat on every roll.
- **A stale lock reports.** Lock a beat, change the brief so that beat no longer
  exists, reroll: the lock cannot apply and saying so is the difference between a
  lock that stopped holding and a lock that stopped holding *quietly*.

    .venv\\python.exe backend\\scripts\\brand_ui_demo.py
    .venv\\python.exe backend\\scripts\\brand_ui_demo.py --keep-kit

Exits non-zero on any failure, like `brand_cast_demo.py`. Console output is
ASCII only — these scripts run directly, without start_backend.bat, so stdout is
cp1252.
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

from brand import job as job_mod            # noqa: E402
from brand import kit as kit_mod            # noqa: E402
from brand import timeline as timeline_mod  # noqa: E402

import brand_cast_demo as cast_demo         # noqa: E402

OUT_DIR = Path(__file__).resolve().parent.parent / "outputs" / "_brand_ui"

# One brief, cast twice: 20s keeps every beat, and the sheet is the same one
# Phase 4 already proves casts clean. Nothing here is testing the caster; this is
# testing what an operator does to its output.
BRIEF = dict(cast_demo.BRIEF, seconds=20)


# ── Checks ──────────────────────────────────────────────────────────────────

def beat_of(doc: dict, beat_id: str) -> dict | None:
    return next((b for b in doc.get("beats") or []
                 if isinstance(b, dict) and b.get("id") == beat_id), None)


def as_duration(beat: dict | None) -> dict | None:
    """A beat with its absolute times replaced by its length.

    Which is the form a lock is a claim about. A locked beat keeps its template,
    its copy, its assets and its **length**; it cannot keep its position, because
    an earlier beat re-timing is exactly what holding this one's length causes —
    pin 5.2s here and the remaining seconds re-divide over everything else,
    including the beats before it. Comparing absolute `start`/`end` would fail a
    reroll that did precisely what it was asked to.
    """
    if beat is None:
        return None
    out = {k: v for k, v in beat.items() if k not in ("start", "end")}
    out["duration"] = round(beat.get("end", 0) - beat.get("start", 0), 3)
    return out


def check_locks_held(before: dict, after: dict, locked: list[str]) -> list[str]:
    """Locked beats identical, unlocked beats moved. Both halves, one check."""
    bad = []
    for bid in locked:
        was, now = as_duration(beat_of(before, bid)), as_duration(beat_of(after, bid))
        if was != now:
            bad.append(f"locked beat {bid} changed across a reroll: "
                       f"{json.dumps(was, sort_keys=True)} -> {json.dumps(now, sort_keys=True)}")

    # Only beats with something to reroll count. A beat whose copy fits one
    # template and which has no backdrop has nothing a reroll could turn, and
    # `cast` says so in a note rather than pretending otherwise.
    movable = [b["id"] for b in before.get("beats") or []
               if b.get("id") not in locked and b.get("bg")]
    unmoved = [bid for bid in movable
               if as_duration(beat_of(before, bid)) == as_duration(beat_of(after, bid))]
    if unmoved:
        bad.append(f"a reroll left {', '.join(unmoved)} untouched — every beat with a "
                   f"backdrop has at least a different plate or move available")

    # The *plate* specifically, and not because a different move would be
    # insufficient. This is the check for the regression that actually happened:
    # locked beats consumed no rotation step, so the shift `variant` applied was
    # cancelled by the number of locks ahead of each pick and beats came back on
    # the plate they already had. A move can differ while the asset repeats — the
    # pair-avoidance in `backdrop()` guarantees a different move — so a check on
    # the whole beat passes while the framing barely moves. The kit here holds
    # more plates than there are backdrop beats, so a working rotation gives
    # every one of them a plate it did not just have.
    stuck = [bid for bid in movable
             if (beat_of(before, bid).get("bg") or {}).get("asset")
             == (beat_of(after, bid).get("bg") or {}).get("asset")]
    if stuck:
        bad.append(f"a reroll gave {', '.join(stuck)} the same backdrop plate back — the "
                   f"asset rotation is not advancing past the locked beats")
    return bad


def check_held_length(state: dict, locked: dict[str, float], target: float) -> list[str]:
    """A locked length is kept verbatim and the free beats absorb the difference."""
    bad = []
    for bid, seconds in locked.items():
        beat = next((b for b in state["beats"] if b["id"] == bid), None)
        if beat is None:
            bad.append(f"beat {bid} vanished")
        elif abs(beat["duration"] - seconds) > 0.02:
            bad.append(f"locked beat {bid} was re-timed from {seconds:.2f}s "
                       f"to {beat['duration']:.2f}s")
    if abs(state["duration"] - target) > 0.1:
        bad.append(f"the reroll totals {state['duration']:.2f}s, not the {target:.1f}s "
                   f"asked for — pace() did not redistribute around the held beats")
    return bad


def check_roundtrip(job) -> list[str]:
    """Read the job back off disk. Zero *new* repairs, same document."""
    fresh = job_mod.load(job.id)
    if fresh.doc != job.doc:
        return ["the document on disk is not the document in memory"]
    repairs = [str(r) for r in fresh.timeline().repairs]
    return [f"reloading the saved job produced a repair: {r}" for r in repairs]


def check_thumb_reuse(job, edited: str, before: dict[str, str]) -> list[str]:
    """One edit, one new thumbnail. The other eleven come off disk."""
    after = {b["id"]: b["thumb_url"] for b in job.state()["beats"]}
    moved = [bid for bid in after if before.get(bid) != after.get(bid)]
    if moved != [edited]:
        return [f"editing {edited} changed the thumbnails for {', '.join(moved) or 'nothing'} "
                f"— the cache key is either too broad or too narrow"]
    folder = job.dir / job_mod.THUMB_DIR
    stale = [p.name for p in folder.glob(f"{edited}-*.png")]
    if len(stale) > 1:
        return [f"{edited} left {len(stale)} thumbnails behind: {', '.join(stale)}"]
    return []


def check_thumbs_held(state: dict, before: dict[str, str], locked: list[str]) -> list[str]:
    """A locked beat's thumbnail survives the reroll, not just its beat entry.

    A separate check from `check_locks_held` because it failed while that one
    passed: the beat came back identical in everything but `start`/`end`, which
    shift because holding this beat's length is what re-times the others — and
    the cache key hashed absolute times, so the picture that had not changed got
    a new URL and was redrawn on every roll.
    """
    after = {b["id"]: b["thumb_url"] for b in state["beats"]}
    redrawn = [bid for bid in locked if before.get(bid) != after.get(bid)]
    if redrawn:
        return [f"a reroll gave {', '.join(redrawn)} a new thumbnail URL although the beat "
                f"is locked — the cache key covers something the picture does not depend on"]
    return []


# ── The run ─────────────────────────────────────────────────────────────────

def run(keep_kit: bool) -> tuple[list[str], list[dict]]:
    failures: list[str] = []
    steps: list[dict] = []
    frames = OUT_DIR / "frames"

    def step(title: str, blurb: str, **rest) -> None:
        """Record a panel, and take its pictures with it.

        This page shows four successive states of *one* job, and `Job._sweep`
        deletes a beat's superseded thumbnail the moment that beat is redrawn —
        which is correct for a job folder and fatal for a page written at the
        end. Left alone, every panel but the last pointed at a file that had
        already been swept, so the page rendered a grid of broken images while
        the gate reported a clean pass.

        So each panel keeps its own copy and the page owns its pictures rather
        than pointing into a job folder that is still moving underneath it. It
        is also what makes the panels *comparable*: the whole point of the
        reroll panel is that it sits next to the cast panel showing the beats
        as they were.
        """
        state = rest.get("state")
        if state:
            frames.mkdir(parents=True, exist_ok=True)
            shot = json.loads(json.dumps(state))
            for beat in shot.get("beats") or []:
                url = beat.get("thumb_url") or ""
                src = job_mod.OUTPUTS_DIR / url.removeprefix("/outputs/")
                if not url or not src.exists():
                    continue          # left as-is, and check_page_media says so
                # The source name is already `<beat>-<hash>.png` and already
                # sanitised by `Job._thumb_name`; the step number in front is
                # what keeps two panels showing an unchanged beat apart.
                kept = frames / f"{len(steps):02d}-{src.name}"
                shutil.copyfile(src, kept)
                beat["thumb_url"] = f"/outputs/{OUT_DIR.name}/{frames.name}/{kept.name}"
            rest["state"] = shot
        steps.append({"title": title, "blurb": blurb, **rest})

    started = time.time()
    job = job_mod.create(BRIEF)
    cast_state = job.state()
    step("Cast", f"{len(cast_state['beats'])} beats, {cast_state['duration']:.1f}s, "
                 f"{len(cast_state['notes'])} note(s). This is what the light table opens on.",
         state=cast_state)
    print(f"  cast: {len(cast_state['beats'])} beats, {cast_state['duration']:.1f}s, "
          f"{time.time() - started:.1f}s")

    # ── An edit, and what it costs ──────────────────────────────────────────
    thumbs_before = {b["id"]: b["thumb_url"] for b in cast_state["beats"]}
    edited = "proof_1"
    result = job.edit([{"beat": edited, "copy": {"label": "of the aroma is already gone"}}])
    if not result["applied"]:
        failures.append(f"an ordinary copy edit on {edited} applied nothing: {result['refused']}")
    failures += check_thumb_reuse(job, edited, thumbs_before)
    step("One edit, one new frame",
         "A copy change on proof_1. The other beats' thumbnail URLs are unchanged, "
         "so the light table redraws one tile and serves the rest from disk.",
         applied=result["applied"], state=job.state())
    print(f"  edit: {result['applied']}")

    # ── Locks ───────────────────────────────────────────────────────────────
    locked_ids = ["hook", edited]
    for bid in locked_ids:
        job.set_lock(bid, True)
    # A hand-set length on a locked beat, which the reroll must keep verbatim
    # while the free beats re-divide the remainder around it.
    job.set_lock(edited, False)
    job.edit([{"beat": edited, "seconds": 5.2}])
    job.set_lock(edited, True)

    refused = job.edit([{"beat": "hook", "copy": {"line": "this must not land"}}])
    if refused["applied"]:
        failures.append(f"an edit against a locked beat applied: {refused['applied']}")
    if not any("locked" in r for r in refused["refused"]):
        failures.append(f"an edit against a locked beat was not refused by name: "
                        f"{refused['refused']}")
    if beat_of(job.doc, "hook").get("slots", {}).get("line") == "this must not land":
        failures.append("an edit against a locked beat was refused and applied anyway")
    step("A locked beat refuses an edit",
         "Refused by name and the document is untouched. A refusal reported next to a "
         "document that changed anyway would be worse than no refusal.",
         applied=refused["applied"], refused=refused["refused"])
    print(f"  locked edit refused: {refused['refused']}")

    # ── Reroll ──────────────────────────────────────────────────────────────
    before_doc = json.loads(json.dumps(job.doc))
    held = {bid: beat_of(before_doc, bid)["end"] - beat_of(before_doc, bid)["start"]
            for bid in locked_ids}
    thumbs_pre = {b["id"]: b["thumb_url"] for b in job.state()["beats"]}
    rerolled = job.reroll()
    failures += check_locks_held(before_doc, job.doc, locked_ids)
    failures += check_held_length(rerolled, held, BRIEF["seconds"])
    failures += check_thumbs_held(rerolled, thumbs_pre, locked_ids)
    if sorted(rerolled["kept"]) != sorted(locked_ids):
        failures.append(f"the reroll reported keeping {rerolled['kept']}, not {locked_ids}")
    step("Reroll, two beats locked",
         f"Everything but {', '.join(locked_ids)} was re-derived from the same copy. "
         f"The locked beats came back byte-identical, {edited} kept the 5.2s it was "
         f"nudged to, and the total is still {rerolled['duration']:.1f}s.",
         state=rerolled, before=before_doc)
    print(f"  reroll: kept {rerolled['kept']}, total {rerolled['duration']:.2f}s")

    failures += check_roundtrip(job)

    # ── A lock that no longer applies ───────────────────────────────────────
    # Three proof blocks make proof_1..proof_3. Lock the third, then cut the brief
    # back to one proof block: the next cast numbers that single beat `proof`, so
    # the lock names a beat this cast does not produce. Dropping it silently is a
    # lock that stopped holding without saying so.
    stale_job = job_mod.create(BRIEF)
    stale_job.set_lock("proof_3", True)
    thin = json.loads(json.dumps(BRIEF))
    thin["copy"]["proof"] = thin["copy"]["proof"][:1]
    stale_job.sheet = thin
    stale_job.save()
    stale = stale_job.reroll()
    if not any("lock" in n for n in stale["notes"]):
        failures.append("a lock naming a beat this cast does not produce was dropped "
                        f"without a note: {stale['notes']}")
    step("A lock that no longer applies",
         "The brief changed under a locked beat, so the lock names a beat this cast "
         "does not produce. It is reported rather than dropped.",
         state=stale)
    print(f"  stale lock: {[n for n in stale['notes'] if 'lock' in n]}")

    if not keep_kit:
        pass    # kits are removed by the caller, after the review page is written
    return failures, steps


# ── Review page ─────────────────────────────────────────────────────────────

def review_page(steps: list[dict], failures: list[str]) -> Path:
    def esc(text) -> str:
        return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    def notes(items, cls="") -> str:
        if not items:
            return '<ul class="notes"><li class="pass">nothing reported</li></ul>'
        return ('<ul class="notes">'
                + "".join(f'<li class="{cls}">{esc(i)}</li>' for i in items) + "</ul>")

    def grid(state) -> str:
        tiles = []
        for beat in state["beats"]:
            flags = "".join(
                f'<span class="tag {i["severity"]}">{esc(i["kind"])}</span>'
                for i in beat["issues"])
            lock = '<span class="tag ok">locked</span>' if beat["locked"] else ""
            tiles.append(
                f'<figure class="tile"><img src="{cast_demo.rel(beat["thumb_url"])}">'
                f'<figcaption><b>{esc(beat["id"])}</b> {lock}<br>'
                f'{esc(beat["label"])} &middot; {beat["duration"]:.2f}s<br>{flags}'
                f'</figcaption></figure>')
        return f'<div class="grid">{"".join(tiles)}</div>'

    parts = [
        "<!doctype html><meta charset='utf-8'><title>Brand UI review</title>",
        f"<style>{cast_demo.REVIEW_CSS}{EXTRA_CSS}</style>",
        "<h1>The light table, the loupe and the reroll</h1>",
        "<p class='lede'>Phase 4 turned a brief into a document. This is the layer "
        "that lets a person change it &mdash; the same six-key edit vocabulary a "
        "model gets, plus the one affordance that turns generation into a tool: "
        "lock a beat and reroll the rest. Every panel below is a state the job "
        "layer actually produced; the checks are assertions, and a failure here "
        "exits non-zero.</p>",
    ]
    if failures:
        parts.append("<section><h2>Gate failures</h2>" + notes(failures, "error") + "</section>")
    else:
        parts.append("<section><h2><span class='tag ok'>gate passed</span></h2>"
                     "<p class='blurb'>Locked beats survived the reroll byte for byte "
                     "and kept their hand-set length, every rerollable beat moved, the "
                     "locked edit was refused without touching the document, the job "
                     "reloaded from disk with no repairs, one edit cost one thumbnail, "
                     "and the stale lock reported.</p></section>")

    for s in steps:
        parts.append(f"<section><h2>{esc(s['title'])}</h2>"
                     f"<p class='blurb'>{esc(s['blurb'])}</p>")
        if s.get("state"):
            parts.append(grid(s["state"]))
            if s["state"].get("notes"):
                parts.append("<h3>Cast notes</h3>" + notes(s["state"]["notes"], "warning"))
            if s["state"].get("issues"):
                parts.append("<h3>Document issues</h3>"
                             + notes([f'{i["element"]}: {i["message"]}'
                                      for i in s["state"]["issues"]], "warning"))
        if s.get("applied") is not None:
            parts.append("<h3>Applied</h3>" + notes(s["applied"]))
        if s.get("refused"):
            parts.append("<h3>Refused</h3>" + notes(s["refused"], "warning"))
        parts.append("</section>")

    path = OUT_DIR / "review.html"
    path.write_text("\n".join(parts), encoding="utf-8")
    return path


EXTRA_CSS = """
.grid { display:flex; flex-wrap:wrap; gap:14px; margin:16px 0; }
.tile { margin:0; width:150px; }
.tile img { width:100%; border-radius:6px; border:1px solid #26262c; display:block; }
.tile figcaption { font-size:11px; color:#9a9aa4; padding-top:6px; line-height:1.5; }
.tile b { color:#e8e8ec; font-size:12px; }
.tag.error { background:#3a1d1a; color:#e6a094; }
.tag.warning { background:#3a301a; color:#e6cf94; }
"""


# ── Entry point ─────────────────────────────────────────────────────────────

def main() -> int:
    ap = argparse.ArgumentParser(description="Brand UI / job-layer gate")
    ap.add_argument("--keep-kit", action="store_true",
                    help="leave the stand-in kit in assets/brands/ afterwards")
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cast_demo.OUT_DIR.mkdir(parents=True, exist_ok=True)
    cast_demo.build_kits()

    try:
        failures, steps = run(args.keep_kit)
        page = review_page(steps, failures)
        # Written, then read back and checked. This page addressed its
        # thumbnails one directory too deep for a while and nothing here could
        # tell — a review page is the half a person reads, so nothing in it is
        # asserted and a grid of broken images passes as loudly as a good one.
        broken = cast_demo.check_page_media(page)
        if broken:
            failures += broken
            page = review_page(steps, failures)
    finally:
        if not args.keep_kit:
            # `assets/brands/` is where real client kits live and is not
            # gitignored, so the stand-ins do not get to stay by default.
            for slug in (cast_demo.KIT_SLUG, cast_demo.THIN_SLUG):
                shutil.rmtree(kit_mod.BRANDS_DIR / slug, ignore_errors=True)

    print(f"\nreview: {page}")
    if failures:
        print("\nFAILED:")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("\nOK: locks held through a reroll, refusals held, job round-tripped, "
          "one edit cost one thumbnail")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
