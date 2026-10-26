"""Phase 14's gate: Directions that differ, and say how.

The screenshot that started Phase 13 was four "options" that were the same video.
That was not a bug: a gallery was `cast(variant=n)` four times, a variant turns
only the plate rotation and ties between equally good templates, and with no kit
there was nothing to turn. So the claim this gate holds the gallery to is the
negative one, **no two candidates are the same video**, and it is checked with an
identity this script writes out itself rather than with `gallery.fingerprint`:
Phase 11 found that a gate asking the function under test for the expected
answer passes a mutation that breaks it.

What it asserts:

- **No duplicates, with or without a kit.** Every pair of candidates in every
  generate differs by the gate's own identity (the document minus the labels
  `trend_pack` and `format`, minus the voice when nobody speaks).
- **A short line-up is honest.** With no kit, fewer than four directions come
  back; every pack left out is shown, by casting it directly, to be the same
  video as one already on screen. And the response says which switched-on axis
  could not vary and why, and names an axis that could.
- **Each axis turns only itself.** Backgrounds keeps every template and the
  pack; Templates keeps every plate and the pack; Trend keeps every template and
  plate; Voice changes nothing but the voice.
- **Subtle and Strong are presets**, and varying from a candidate keeps it in the
  line-up, second, with its variations holding what the preset holds.
- **Locks hold across every axis**, byte for byte.
- **Adopting takes the sheet with the document**: a Snap cut direction is still
  Snap cut after a reroll, and a Templates direction keeps its drawings through a
  restyle, because the tie counter came with it.
- **A candidate's folder is its document's hash**, so a cached clip can never be
  served for a different document; the gate computes the hash itself.
- **Structure goes through the brief writer once per format**, cached, with a
  stub standing in for the model; without a key the axis is off, with a reason.
- **Every candidate loads with zero repairs and no lint errors.**
- **A slow generate finishing late does not sweep a newer line-up**, which
  was found by clicking in the app and is forced here with a stub that sleeps.
- **The router refuses by name**: an unknown axis, an unknown preset, a key that
  is not a key.

    .venv\\python.exe backend\\scripts\\brand_directions_demo.py
    .venv\\python.exe backend\\scripts\\brand_directions_demo.py --keep-kit

Exits non-zero on any failure. Console output is ASCII only — these scripts run
directly, without start_backend.bat, so stdout is cp1252.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from brand import author                            # noqa: E402
from brand import cast as cast_mod                  # noqa: E402
from brand import formats as formats_mod            # noqa: E402
from brand import job as job_mod                    # noqa: E402
from brand import kit as kit_mod                    # noqa: E402
from brand import lint                              # noqa: E402
from brand import packs as packs_mod                # noqa: E402
from brand import templates as templates_mod        # noqa: E402
from brand import timeline as timeline_mod          # noqa: E402

import brand_cast_demo as cast_demo                 # noqa: E402

OUT_DIR = Path(__file__).resolve().parent.parent / "outputs" / "_brand_directions"
JOB = "_brand_directions_{}"

# The problem-proof-offer brief with no brand. Every block fits exactly one
# template, so Templates has nothing to turn and there are no plates: the case
# the screenshot was.
BARE = {k: v for k, v in copy.deepcopy(cast_demo.BRIEF).items() if k != "brand"}
BARE["seconds"] = 16

# A brief on which Snap cut's cuts are exactly the format's own, so with no kit
# (no moves to see) it is the same video as no pack at all. It is the live case
# for a line-up that comes back short, and the gate fails if it stops being one:
# a branch no fixture reaches is a branch nothing checks.
SHORT = {
    "format": "problem-proof-offer",
    "seconds": 18,
    "copy": {
        "hook": {"kicker": "nobody tells you", "line": "you store coffee wrong"},
        "proof": [{"value": "72%", "label": "of the aroma, gone in a week"},
                  {"title": "what kills it", "items": ["light", "air", "heat"]}],
        "offer": {"label": "Northbound Tin", "sub": "airtight, opaque, $24"},
    },
}

# quick-tip's `tip` role lists bullet_build and ranked_list, which read the same
# {title, items} — a real tie — so Templates has something to turn here.
TIED = {
    "brand": cast_demo.KIT_SLUG,
    "format": "quick-tip",
    "seconds": 14,
    "copy": {
        "hook": {"kicker": "thirty seconds", "line": "stop your beans going stale"},
        "tip": [{"title": "keep them away from", "items": ["light", "air", "heat"]},
                {"title": "and never", "items": ["the fridge", "a clear jar"]}],
        "signoff": {"name": "NORTHBOUND", "tagline": "coffee that stays coffee"},
    },
}


# ── The gate's own identity ─────────────────────────────────────────────────

def identity(doc: dict) -> str:
    """What a viewer sees and hears, written out here rather than imported."""
    doc = copy.deepcopy(doc)
    doc.pop("trend_pack", None)
    doc.pop("format", None)
    if not any(b.get("say") for b in doc.get("beats") or []):
        doc.pop("voice", None)
    return json.dumps(doc, sort_keys=True)


def on_disk(job, key: str, name: str = "timeline.json"):
    return json.loads((job.dir / "gallery" / key / name).read_text(encoding="utf-8"))


def beats_by_id(doc: dict) -> dict:
    return {b["id"]: b for b in doc.get("beats") or []}


def plate(beat: dict) -> str:
    bg = beat.get("bg") or {}
    return str(bg.get("asset") or "")


def fresh(name: str, sheet: dict):
    shutil.rmtree(job_mod.OUTPUTS_DIR / JOB.format(name), ignore_errors=True)
    return job_mod.create(copy.deepcopy(sheet), job_id=JOB.format(name))


def check_distinct(job, result: dict, label: str) -> list[str]:
    """No two candidates are one video, and each says how it differs."""
    bad = []
    seen: dict[str, str] = {}
    for cand in result["candidates"]:
        doc = on_disk(job, cand["key"])
        mark = identity(doc)
        if mark in seen:
            bad.append(f"{label}: candidates {seen[mark]} and {cand['key']} are the same "
                       f"video - the gallery showed a duplicate")
        seen[mark] = cand["key"]
        if not cand["current"] and not cand["differences"]:
            bad.append(f"{label}: candidate {cand['key']} says nothing about how it differs")
        if any("identical" in d for d in cand["differences"]):
            bad.append(f"{label}: candidate {cand['key']} admits it is identical")
    if len(result["candidates"]) < result["asked"] and not result["short"]:
        bad.append(f"{label}: came back with {len(result['candidates'])} of "
                   f"{result['asked']} and no reason")
    return bad


def check_clean(job, result: dict, label: str) -> list[str]:
    """Every candidate loads with zero repairs and lints without errors."""
    bad = []
    for cand in result["candidates"]:
        if cand["current"]:
            continue
        tl = timeline_mod.from_dict(on_disk(job, cand["key"]), base_dir=job.dir)
        try:
            if tl.repairs:
                bad.append(f"{label}: candidate {cand['key']} needed repairs: "
                           f"{[str(r) for r in tl.repairs][:3]}")
            errors = [i for i in lint.check_timeline(tl, render_frames=False)
                      if i.severity == "error"]
            if errors:
                bad.append(f"{label}: candidate {cand['key']} has lint errors: "
                           f"{[str(e) for e in errors][:3]}")
        finally:
            tl.release()
    return bad


# ── Checks ──────────────────────────────────────────────────────────────────

def check_no_kit(name: str, sheet: dict, *, must_be_short: bool) -> tuple[list[str], dict]:
    """The screenshot's case: no kit, copy with no ties. Distinct, or honestly short."""
    bad: list[str] = []
    job = fresh(name, sheet)
    result = job.gallery(4)
    bad += check_distinct(job, result, "no kit")
    bad += check_clean(job, result, "no kit")

    if result["axes"] != ["trend", "templates"]:
        bad.append(f"the default axes are {result['axes']}, not trend + templates")
    if result["available"]["templates"]["available"]:
        bad.append("Templates claims it can vary copy whose every block fits one template")
    if result["available"]["plates"]["available"] or \
            "kit" not in result["available"]["plates"]["why"]:
        bad.append(f"Backgrounds without a kit did not say so: {result['available']['plates']}")
    if len(result["candidates"]) < 2:
        bad.append("with trend packs installed, not even one other direction came back")

    # Every pack that is not in the line-up must be a duplicate of something that
    # is. Cast directly, outside the gallery, so a gallery that dropped a good
    # direction cannot hide behind its own fingerprint.
    shown = {c["trend"]["id"] for c in result["candidates"]}
    marks = {identity(on_disk(job, c["key"])) for c in result["candidates"]}
    missing = [p for p in [""] + [p for p in packs_mod.names() if not p.startswith("_")]
               if p not in shown]
    for pack in missing:
        sheet = dict(job.sheet, trend_pack=pack) if pack else \
            {k: v for k, v in job.sheet.items() if k != "trend_pack"}
        casting = cast_mod.cast(sheet, base_dir=job.dir, variant=job.variant, ties=job.tie)
        doc = timeline_mod.to_dict(timeline_mod.from_dict(casting.doc, base_dir=job.dir))
        if identity(doc) not in marks:
            bad.append(f"pack {pack or 'none'!r} was left out of the line-up but is a "
                       f"different video from everything shown")
    if must_be_short and not missing:
        bad.append(f"{name}: the fixture for a short line-up came back full, so the "
                   f"short path is no longer exercised - find a brief that reaches it")
    if missing and not any("Templates" in s for s in result["short"]):
        bad.append(f"a short line-up did not name the axis that could not vary: {result['short']}")
    if missing and not any(s.startswith("Turn on") for s in result["short"]):
        bad.append(f"a short line-up did not offer an axis that could: {result['short']}")
    return bad, {"job": job, "result": result, "missing": missing}


def check_axes(job) -> tuple[list[str], dict]:
    """Each axis turns only itself."""
    bad: list[str] = []
    base = job.doc
    base_beats = beats_by_id(base)
    out = {}

    for axis in ("plates", "templates", "trend"):
        result = job.gallery(4, axes=[axis])
        # Frames copied now: the next generate sweeps these folders away, which
        # is the review-page trap `brand_ui_demo` recorded.
        out[axis] = (result, _tiles(job, result, axis))
        bad += check_distinct(job, result, axis)
        bad += check_clean(job, result, axis)
        others = [c for c in result["candidates"] if not c["current"]]
        if not others:
            bad.append(f"{axis}: nothing came back against a kit with seven plates and a tie")
        for cand in others:
            doc = on_disk(job, cand["key"])
            beats = beats_by_id(doc)
            same_templates = all(beats[b]["template"] == base_beats[b]["template"] for b in beats)
            same_plates = all(plate(beats[b]) == plate(base_beats[b]) for b in beats)
            same_pack = doc.get("trend_pack", "") == base.get("trend_pack", "")
            if axis == "plates" and not (same_templates and same_pack and not same_plates):
                bad.append(f"plates: candidate {cand['key']} templates same={same_templates} "
                           f"pack same={same_pack} plates same={same_plates}")
            if axis == "templates" and not (same_plates and same_pack and not same_templates):
                bad.append(f"templates: candidate {cand['key']} plates same={same_plates} "
                           f"pack same={same_pack} templates same={same_templates}")
            if axis == "trend" and not (same_plates and same_templates and not same_pack):
                bad.append(f"trend: candidate {cand['key']} plates same={same_plates} "
                           f"templates same={same_templates} pack same={same_pack}")

    # Voice: off with a reason while nobody speaks, and then only the voice turns.
    result = job.gallery(4, axes=["voice"])
    if result["available"]["voice"]["available"] or len(result["candidates"]) != 1:
        bad.append("voice varied a video in which no beat speaks")
    spoken = copy.deepcopy(job.sheet)
    spoken["copy"]["hook"]["say"] = "Stop your beans going stale."
    talk = fresh("voice", spoken)
    result = talk.gallery(4, axes=["voice"])
    out["voice"] = (result, _tiles(talk, result, "voice"))
    bad += check_distinct(talk, result, "voice")
    voices = [c["voice"] for c in result["candidates"]]
    if len(set(voices)) != len(voices):
        bad.append(f"voice: two candidates speak in the same voice: {voices}")
    for cand in result["candidates"][1:]:
        a, b = on_disk(talk, cand["key"]), copy.deepcopy(talk.doc)
        a.pop("voice", None)
        b.pop("voice", None)
        if a != b:
            bad.append(f"voice: candidate {cand['key']} changed more than the voice")
    return bad, out


def check_presets(job) -> tuple[list[str], dict]:
    """Subtle and Strong are presets; varying from a candidate keeps it, second."""
    bad: list[str] = []
    subtle = job.gallery(4, mode="subtle")
    strong = job.gallery(4, mode="strong")
    if subtle["axes"] != ["plates"] or strong["axes"] != ["trend", "templates"]:
        bad.append(f"presets resolved to {subtle['axes']} and {strong['axes']}")

    pick = next((c for c in strong["candidates"] if not c["current"] and c["trend"]["id"]), None)
    if pick is None:
        return bad + ["Strong produced no direction in a trend to vary from"], {"varied": strong, "pick": None, "tiles": []}
    varied = job.gallery(5, mode="subtle", base=pick["key"])
    tiles = _tiles(job, varied, "subtle")
    if varied["base"] != pick["key"] or len(varied["candidates"]) < 2 \
            or varied["candidates"][1]["key"] != pick["key"] \
            or not varied["candidates"][1]["pinned"]:
        bad.append("varying from a candidate did not keep it second in the line-up")
    bad += check_distinct(job, varied, "vary subtle")
    base_doc = on_disk(job, pick["key"])
    base_beats = beats_by_id(base_doc)
    for cand in varied["candidates"][2:]:
        doc = on_disk(job, cand["key"])
        if doc.get("trend_pack") != base_doc.get("trend_pack"):
            bad.append(f"vary subtle: {cand['key']} left its base's trend")
        if any(b["template"] != base_beats[b["id"]]["template"] for b in doc["beats"]):
            bad.append(f"vary subtle: {cand['key']} changed a template")
    if len(varied["candidates"]) < 3:
        bad.append("vary subtle from a candidate produced no variations against a full kit")

    loud = job.gallery(5, mode="strong", base=pick["key"])
    for cand in loud["candidates"][2:]:
        doc = on_disk(job, cand["key"])
        if all(plate(b) == plate(base_beats[b["id"]]) for b in doc["beats"]) is False:
            bad.append(f"vary strong: {cand['key']} changed a plate, which strong does not turn")
        if doc.get("trend_pack") == base_doc.get("trend_pack"):
            bad.append(f"vary strong: {cand['key']} kept its base's trend")
    return bad, {"varied": varied, "pick": pick, "tiles": tiles}


def check_locks(job) -> list[str]:
    bad: list[str] = []
    job.set_lock("hook", True)
    for kw in ({}, {"axes": ["plates"]}, {"axes": ["templates"]}, {"mode": "strong"}):
        result = job.gallery(4, **kw)
        shapes = set()
        for cand in result["candidates"]:
            beat = beats_by_id(on_disk(job, cand["key"]))["hook"]
            shapes.add(json.dumps({k: v for k, v in beat.items() if k not in ("start", "end")},
                                  sort_keys=True))
        if len(shapes) != 1:
            bad.append(f"the locked hook differs across candidates on {kw or 'the defaults'}")
    job.set_lock("hook", False)
    return bad


def check_adopt(job) -> tuple[list[str], list[str]]:
    """The sheet and the tie counter travel with an adopted document."""
    bad: list[str] = []
    notes: list[str] = []
    result = job.gallery(4, axes=["trend"])
    pick = next((c for c in result["candidates"] if c["trend"]["id"]), None)
    if pick is None:
        return bad + ["no trend direction came back to adopt"], notes
    job.adopt(pick["key"])
    if job.sheet.get("trend_pack") != pick["trend"]["id"]:
        bad.append("adopting a trend direction did not write its pack into the sheet")
    job.reroll()
    if job.doc.get("trend_pack") != pick["trend"]["id"]:
        bad.append(f"a reroll after adopting {pick['trend']['id']} went back to "
                   f"{job.doc.get('trend_pack')!r}")
    notes.append(f"adopted {pick['trend']['label']}; a reroll kept it")

    result = job.gallery(4, axes=["templates"])
    pick = next((c for c in result["candidates"] if not c["current"]), None)
    if pick is None:
        return bad + ["no templates direction came back to adopt - the tie did not turn"], notes
    job.adopt(pick["key"])
    if job.tie != pick["direction"]["ties"]:
        bad.append(f"adopting a templates direction left the tie at {job.tie}, "
                   f"not {pick['direction']['ties']}")
    drawn = {b["id"]: b["template"] for b in job.doc["beats"]}
    other = next(p for p in packs_mod.names()
                 if not p.startswith("_") and p != job.sheet.get("trend_pack"))
    job.restyle(other)
    after = {b["id"]: b["template"] for b in job.doc["beats"]}
    if after != drawn:
        bad.append(f"a restyle after adopting a templates direction changed the drawings: "
                   f"{drawn} -> {after}")
    notes.append(f"adopted tie {job.tie}; a restyle into {other} kept every template")

    result = job.gallery(4)
    current = result["candidates"][0]
    if job.adopt(current["key"])["changed"]:
        bad.append("adopting the current candidate reported a change")
    return bad, notes


def check_keys(job) -> tuple[list[str], list[str]]:
    """The folder is the document's hash, so a clip cannot outlive its document."""
    bad: list[str] = []
    notes: list[str] = []
    first = job.gallery(4, axes=["plates"])
    again = job.gallery(4, axes=["plates"])
    if [c["key"] for c in first["candidates"]] != [c["key"] for c in again["candidates"]]:
        bad.append("the same generate twice produced different keys")
    for cand in first["candidates"]:
        raw = (job.dir / "gallery" / cand["key"] / "timeline.json").read_bytes()
        doc = json.loads(raw)
        digest = hashlib.sha1(json.dumps(doc, sort_keys=True, ensure_ascii=False)
                              .encode("utf-8")).hexdigest()[:12]
        if digest != cand["key"]:
            bad.append(f"candidate {cand['key']} lives in a folder that is not its hash")

    other = next((c for c in first["candidates"] if not c["current"]), None)
    if other is None:
        return bad + ["Backgrounds produced no direction against a seven-plate kit"], notes
    start = time.perf_counter()
    job.gallery_clip(other["key"])
    elapsed = time.perf_counter() - start
    job.set_lock("hook", True)
    locked = job.gallery(4, axes=["plates"])
    for cand in locked["candidates"]:
        if cand["key"] != other["key"] and cand["clip_url"]:
            bad.append(f"candidate {cand['key']} arrived with a clip nobody rendered for it")
    job.set_lock("hook", False)

    for key in ("../../evil", "ZZZZZZZZZZZZ", ""):
        try:
            job.adopt(key)
            bad.append(f"adopt accepted the key {key!r}")
        except job_mod.JobError:
            pass
    notes.append(f"clip rendered in {elapsed:.1f}s; after a lock no other candidate "
                 f"claimed one")
    return bad, notes


def _stub_brief(calls: list[str]):
    """Stands in for the model: copy from each template's catalog example."""
    def write_brief(topic, fmt=None, *, kit=None, seconds=20.0, ratio="9:16",
                    formats=None, pack=None, narrate=False):
        calls.append(fmt.slug)
        copy_out = {}
        for role in fmt.roles:
            n = max(role.min, 1)
            blocks = []
            for i in range(n):
                spec = templates_mod.spec(role.templates[i % len(role.templates)])
                block = copy.deepcopy(spec["example"])
                first = next(k for k in spec["needs"])
                if isinstance(block.get(first), str):
                    block[first] = f"{block[first]} {i + 1}" if n > 1 else block[first]
                blocks.append(block)
            copy_out[role.id] = blocks if n > 1 else blocks[0]
        sheet = {"format": fmt.slug, "ratio": ratio, "seconds": seconds, "copy": copy_out}
        return sheet, []
    return write_brief


def check_structure() -> tuple[list[str], dict]:
    bad: list[str] = []
    job = fresh("structure", dict(TIED))
    calls: list[str] = []
    real = (author.available, author.write_brief)

    author.available = lambda: False
    try:
        off = job.gallery(4, axes=["structure"])
    finally:
        author.available, author.write_brief = real
    if off["available"]["structure"]["available"] or "AI key" not in \
            off["available"]["structure"]["why"]:
        bad.append(f"structure without a key did not say so: {off['available']['structure']}")

    author.available = lambda: True
    author.write_brief = _stub_brief(calls)
    try:
        result = job.gallery(4, axes=["structure"])
        first_calls = len(calls)
        again = job.gallery(4, axes=["structure"])
    finally:
        author.available, author.write_brief = real

    bad += check_distinct(job, result, "structure")
    bad += check_clean(job, result, "structure")
    formats = [c["format"]["id"] for c in result["candidates"]]
    if len(set(formats)) != len(formats) or len(formats) < 2:
        bad.append(f"structure directions do not each have their own format: {formats}")
    if first_calls > result["asked"]:
        bad.append(f"structure made {first_calls} model calls for {result['asked']} tiles")
    if len(calls) != first_calls:
        bad.append(f"regenerating structure called the model again "
                   f"({len(calls) - first_calls} calls) instead of reading the cache")
    if [c["key"] for c in again["candidates"]] != [c["key"] for c in result["candidates"]]:
        bad.append("the same structure generate twice produced different candidates")
    return bad, {"job": job, "result": result, "calls": first_calls}


def check_race() -> list[str]:
    """Two generates in flight: the newer one's candidates must survive the older's sweep.

    Found in the app, not by this gate: a slow Structure generate finished after
    the Subtle click that followed it, swept everything outside its own line-up,
    and every button on the page (showing the newer line-up) answered "no
    candidate". The slow one is forced here with a stub that sleeps.
    """
    import threading

    bad: list[str] = []
    fresh("race", TIED)
    slow_job = job_mod.load(JOB.format("race"))
    quick_job = job_mod.load(JOB.format("race"))
    real = (author.available, author.write_brief)
    stub = _stub_brief([])

    def slow_brief(*args, **kwargs):
        time.sleep(3)
        return stub(*args, **kwargs)

    author.available = lambda: True
    author.write_brief = slow_brief
    errors: list[str] = []

    def slow():
        try:
            slow_job.gallery(4, axes=["structure"])
        except Exception as exc:          # noqa: BLE001 — reported below
            errors.append(repr(exc))

    try:
        worker = threading.Thread(target=slow)
        worker.start()
        time.sleep(0.5)
        quick = quick_job.gallery(4, axes=["plates"])
        worker.join()
    finally:
        author.available, author.write_brief = real
    if errors:
        bad.append(f"the slow generate raised: {errors[0]}")
    gone = [c["key"] for c in quick["candidates"]
            if not (quick_job.dir / "gallery" / c["key"] / "timeline.json").exists()]
    if gone:
        bad.append(f"an older generate finishing late swept {len(gone)} candidate(s) of the "
                   f"newer line-up - every button on that page would answer 'no candidate'")
    return bad


def check_router(job) -> list[str]:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from routers import brand as brand_router

    bad: list[str] = []
    app = FastAPI()
    app.include_router(brand_router.router, prefix="/api/brand")
    client = TestClient(app)
    base = f"/api/brand/jobs/{job.id}/gallery"

    r = client.post(base, json={"count": 4, "axes": ["trend", "backgrounds"]})
    if r.status_code != 400 or "backgrounds" not in r.text:
        bad.append(f"an unknown axis was not refused by name: {r.status_code} {r.text[:160]}")
    r = client.post(base, json={"mode": "wild"})
    if r.status_code != 400 or "wild" not in r.text:
        bad.append(f"an unknown preset was not refused by name: {r.status_code}")
    r = client.post(base, json={"base": "not-a-key"})
    if r.status_code != 400:
        bad.append(f"an unknown base was not refused: {r.status_code}")
    r = client.get(f"{base}/..%2F..%2Fsheet/clip.mp4")
    if r.status_code not in (400, 404):
        bad.append(f"a path-shaped key reached the clip endpoint: {r.status_code}")

    r = client.post(base, json={"count": 4, "axes": ["plates", "trend"]})
    if r.status_code != 200:
        return bad + [f"POST gallery with axes: {r.status_code} {r.text[:200]}"]
    body = r.json()
    if body["axes"] != ["trend", "plates"]:
        bad.append(f"axes did not come back in canonical order: {body['axes']}")
    other = next(c for c in body["candidates"] if not c["current"])
    for key in ("letter", "trend", "cuts", "direction", "differences", "key"):
        if key not in other:
            bad.append(f"a candidate tile has no {key!r}")
    r = client.post(f"{base}/{other['key']}/adopt")
    if r.status_code != 200 or not r.json().get("changed"):
        bad.append(f"adopt by key through the router: {r.status_code}")
    return bad


# ── Review page ─────────────────────────────────────────────────────────────

def _tiles(job, result: dict, tag: str) -> list[dict]:
    rows = []
    for cand in result["candidates"]:
        first = cand["beats"][0]
        name = f"{tag}_{cand['key']}.jpg"
        src = job.dir / "gallery" / cand["key"] / Path(first["url"]).name
        if src.exists():
            shutil.copy2(src, OUT_DIR / name)
        rows.append({"name": ("Current" if cand["current"] else cand["letter"]),
                     "trend": cand["trend"]["label"], "format": cand["format"]["label"],
                     "cuts": " > ".join(cand["cuts"]),
                     "differs": "; ".join(cand["differences"]) or "-",
                     "shot": name})
    return rows


def review_page(sections: list[dict], failures: list[str]) -> Path:
    esc = cast_demo._esc
    parts = [
        "<!doctype html><meta charset='utf-8'><title>Brand directions review</title>",
        f"<style>{cast_demo.REVIEW_CSS}"
        ".dirs{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:14px}"
        ".dir{background:#141418;border:1px solid #26262c;border-radius:10px;padding:10px}"
        ".dir img{width:100%;border-radius:6px;display:block}"
        ".dir b{display:block;margin:8px 0 2px}.dir small{color:#9a9aa4;display:block}"
        "</style>",
        "<h1>Directions that differ</h1>",
        "<p class='lede'>Four options used to be four copies of one video whenever the kit "
        "had nothing to rotate. Every line-up below is checked against an identity the "
        "gate writes out itself: no two tiles may be the same video, a short line-up must "
        "say why, and each axis may turn only itself. A failure here exits non-zero.</p>",
    ]
    if failures:
        parts.append("<section><h2>Gate failures</h2>"
                     + cast_demo._notes_html(failures, "error") + "</section>")
    else:
        parts.append("<section><h2><span class='tag ok'>gate passed</span></h2></section>")
    for sec in sections:
        parts.append(f"<section><h2>{esc(sec['title'])}</h2><p class='blurb'>"
                     f"{esc(sec['blurb'])}</p>")
        if sec.get("tiles"):
            parts.append("<div class='dirs'>" + "".join(
                f"<div class='dir'><img src='{esc(t['shot'])}'><b>{esc(t['name'])} &middot; "
                f"{esc(t['trend'])}</b><small>{esc(t['format'])}</small>"
                f"<small>{esc(t['cuts'])}</small><small>{esc(t['differs'])}</small></div>"
                for t in sec["tiles"]) + "</div>")
        if sec.get("notes"):
            parts.append(cast_demo._notes_html(sec["notes"], "warning"))
        parts.append("</section>")
    path = OUT_DIR / "review.html"
    path.write_text("\n".join(parts), encoding="utf-8")
    return path


def run() -> tuple[list[str], list[dict]]:
    failures: list[str] = []
    sections: list[dict] = []

    for name, sheet, short in (("bare", BARE, False), ("short", SHORT, True)):
        bad, bare = check_no_kit(name, sheet, must_be_short=short)
        failures += bad
        print(f"  no kit ({name}): {len(bare['result']['candidates'])} directions, "
              f"left out as duplicates: {bare['missing'] or 'none'}")
        sections.append({"title": f"No kit, no ties ({name}): distinct, or honestly short",
                         "blurb": "The screenshot's case. Every pack missing from the line-up "
                                  "was cast directly and found to be a video already on "
                                  "screen, and the response says what could vary instead.",
                         "tiles": _tiles(bare["job"], bare["result"], name),
                         "notes": bare["result"]["short"]})

    job = fresh("kit", TIED)
    bad, axes = check_axes(job)
    failures += bad
    for axis, (result, tiles) in axes.items():
        print(f"  {axis}: {len(result['candidates'])} directions")
        sections.append({"title": f"Only {axis} turns",
                         "blurb": "Every other axis holds still against the current document.",
                         "tiles": tiles, "notes": result["short"]})

    bad, presets = check_presets(job)
    failures += bad
    sections.append({"title": "Vary subtle from a candidate",
                     "blurb": "The candidate stays second; its variations keep its trend and "
                              "its templates and turn the plates.",
                     "tiles": presets["tiles"]})

    failures += check_locks(job)
    bad, notes = check_adopt(job)
    failures += bad
    sections.append({"title": "Adopting takes the sheet", "blurb": "", "notes": notes})
    bad, notes = check_keys(job)
    failures += bad
    sections.append({"title": "Keys are hashes", "blurb": "", "notes": notes})

    bad, structure = check_structure()
    failures += bad
    print(f"  structure: {len(structure['result']['candidates'])} directions, "
          f"{structure['calls']} stubbed model call(s)")
    sections.append({"title": "Structure, through the brief writer",
                     "blurb": "A stub stands in for the model; each format is asked once.",
                     "tiles": _tiles(structure["job"], structure["result"], "structure")})

    failures += check_race()
    failures += check_router(job)
    return failures, sections


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--keep-kit", action="store_true",
                    help="leave the stand-in kits in assets/brands/ afterwards")
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cast_demo.OUT_DIR.mkdir(parents=True, exist_ok=True)
    cast_demo.build_kits()
    page = None
    try:
        failures, sections = run()
        page = review_page(sections, failures)
        broken = cast_demo.check_page_media(page)
        if broken:
            failures += broken
            page = review_page(sections, failures)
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
    print("\nOK: no two directions are the same video, and each says how it differs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
