"""Phase 16's gate: the library you can see move, where formats come from, and export.

What it asserts:

- **Every card is a real, clean cast.** Every shipped format and pack comes back
  as a card with no error, a strip of stills on disk, and a preview cast that
  loaded with zero repairs — against the sample brand when one is built.
- **A preview is rendered once and redone only when its file changes.** Listing
  twice writes nothing new; editing a format's file makes a new preview folder
  and sweeps the old one; a clip asked for twice is rendered once.
- **A pack card shows only the pack.** Each pack's preview has exactly the
  templates and copy of the same brief cast bare, and the three packs' cuts
  differ from each other — worked out here from the documents, not by asking
  `library` or `packs`.
- **A format knows where it came from.** The eleven shipped files read as
  `stock`; one saved from a video is written `video`, one derived from a reel
  `reference`, and the library files each under its origin.
- **Export renders the same document at another ratio and changes nothing.**
  The plan has a poster and a report for all four ratios; exporting 1:1 writes
  a 1080x1080 file into its own folder and leaves `timeline.json` byte for
  byte; an edit makes that file stale, while switching the video's own ratio
  does not.
- **The router refuses by name**: an unknown library, format, ratio, or an
  empty export.

    .venv\\python.exe backend\\scripts\\brand_library_demo.py

Exits non-zero on any failure. Console output is ASCII only.
"""
from __future__ import annotations

import copy
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from brand import cast as cast_mod                   # noqa: E402
from brand import extract                            # noqa: E402
from brand import formats as formats_mod             # noqa: E402
from brand import job as job_mod                     # noqa: E402
from brand import library as library_mod             # noqa: E402
from brand import packs as packs_mod                 # noqa: E402
from brand import timeline as timeline_mod           # noqa: E402

JOB_ID = "_brand_library_job"
# No underscore: the library skips `_` formats, and this one has to be listed.
TEMP_FORMAT = "gate-library-temp"
SAVED_FORMAT = "gate-library-saved"
REEL_FORMAT = "gate-library-reel"

SHEET = {
    "format": "quick-tip", "seconds": 7,
    "copy": {
        "hook": {"kicker": "thirty seconds", "line": "keep your beans fresh"},
        "tip": {"title": "keep them away from", "items": ["light", "air", "heat"]},
        "signoff": {"name": "NORTHBOUND"},
    },
}


def _folders(kind: str, slug: str) -> list[Path]:
    root = library_mod.LIBRARY_DIR / kind / slug
    return sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []


# ── The library ─────────────────────────────────────────────────────────────

def check_cards() -> tuple[list[str], list[str]]:
    bad: list[str] = []
    kit = library_mod.sample_kit()
    start = time.perf_counter()
    cards = {"formats": library_mod.formats(), "packs": library_mod.packs()}
    first = time.perf_counter() - start

    want = {"formats": sorted(s for s in formats_mod.names() if not s.startswith("_")),
            "packs": sorted(s for s in packs_mod.names() if not s.startswith("_"))}
    for kind, rows in cards.items():
        got = sorted(c["id"] for c in rows)
        if got != want[kind]:
            bad.append(f"{kind}: listed {got}, on disk {want[kind]}")
        for card in rows:
            where = f"{kind}/{card['id']}"
            if card.get("error"):
                bad.append(f"{where}: the preview could not be cast: {card['error']}")
                continue
            if len(card["strip"]) != min(library_mod.STRIP, card["preview"]["beats"]):
                bad.append(f"{where}: {len(card['strip'])} stills for {card['preview']['beats']} beats")
            for still in card["strip"]:
                if not (library_mod.OUTPUTS_DIR / still["url"].removeprefix("/outputs/")).exists():
                    bad.append(f"{where}: still {still['url']} is not on disk")
            folder = _folders(kind, card["id"])
            meta = json.loads((folder[-1] / "card.json").read_text(encoding="utf-8")) if folder else {}
            if meta.get("repairs"):
                bad.append(f"{where}: the preview cast needed {meta['repairs']} loader repair(s)")
            if len(folder) != 1:
                bad.append(f"{where}: {len(folder)} preview folders, expected exactly one")
            if kit is not None and card["preview"]["kit"] != kit.slug:
                bad.append(f"{where}: cast against {card['preview']['kit']!r}, not the sample brand")

    before = {k: [p for c in rows for p in _folders(k, c["id"])] for k, rows in cards.items()}
    start = time.perf_counter()
    library_mod.formats(); library_mod.packs()
    second = time.perf_counter() - start
    after = {k: [p for c in rows for p in _folders(k, c["id"])] for k, rows in cards.items()}
    if before != after:
        bad.append("listing the library a second time made new preview folders")
    notes = [f"{len(cards['formats'])} formats and {len(cards['packs'])} packs, cast against "
             f"{kit.slug if kit else 'no kit (the sample brand is not built)'}; first listing "
             f"{first:.1f}s, second {second:.2f}s"]
    return bad, notes


def check_pack_cards() -> list[str]:
    """Each pack preview is the bare brief with a different skin, and only that."""
    bad: list[str] = []
    kit = library_mod.sample_kit()
    bare = cast_mod.cast(library_mod.format_sheet(formats_mod.load(library_mod.PACK_FORMAT), kit), kit=kit)
    # Templates, copy AND plates. A pack owns the cuts and the moves over stills;
    # which plate sits behind a beat is the caster's, and a first version of
    # this check that left plates out passed a preview cast at another variant.
    def shape_of(beats):
        return [(b["id"], b["template"], json.dumps(b.get("slots"), sort_keys=True),
                 (b.get("bg") or {}).get("asset")) for b in beats]
    shape = shape_of(bare.doc["beats"])
    cuts = {}
    for card in library_mod.packs():
        doc = json.loads((_folders("packs", card["id"])[-1] / "timeline.json").read_text(encoding="utf-8"))
        if shape_of(doc["beats"]) != shape:
            bad.append(f"pack {card['id']}: its preview changed templates, copy or plates, which a pack must not")
        if doc.get("trend_pack") != card["id"]:
            bad.append(f"pack {card['id']}: the preview is not wearing it ({doc.get('trend_pack')!r})")
        cuts[card["id"]] = tuple(b.get("transition_out") or "cut" for b in doc["beats"][:-1])
    if len(set(cuts.values())) != len(cuts):
        bad.append(f"two pack previews have the same cuts, so their cards show the same video: {cuts}")
    return bad


def check_staleness() -> tuple[list[str], list[str]]:
    """A format's preview is redone when its file changes, and the old one swept."""
    bad: list[str] = []
    src = formats_mod.FORMATS_DIR / "quick-tip.json"
    path = formats_mod.FORMATS_DIR / f"{TEMP_FORMAT}.json"
    doc = json.loads(src.read_text(encoding="utf-8"))
    doc["id"], doc["label"] = TEMP_FORMAT, "Gate temp"
    path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    library_mod.formats()
    was = _folders("formats", TEMP_FORMAT)
    doc["description"] = "edited by the gate"
    path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    library_mod.formats()
    now = _folders("formats", TEMP_FORMAT)
    if len(was) != 1 or len(now) != 1 or was == now:
        bad.append(f"editing a format's file did not replace its preview: before {was}, after {now}")

    start = time.perf_counter()
    library_mod.clip("formats", TEMP_FORMAT)
    cold = time.perf_counter() - start
    start = time.perf_counter()
    library_mod.clip("formats", TEMP_FORMAT)
    warm = time.perf_counter() - start
    if warm > cold / 2:
        bad.append(f"the second clip took {warm:.2f}s against {cold:.2f}s: it was not kept")
    for kind, slug in (("formats", "no-such-format"), ("rugs", "quick-tip"), ("formats", "_hidden")):
        try:
            library_mod.clip(kind, slug)
            bad.append(f"clip({kind!r}, {slug!r}) was not refused")
        except library_mod.LibraryError:
            pass
    return bad, [f"a clip rendered in {cold:.1f}s and was served again in {warm * 1000:.0f}ms"]


# ── Where a format came from ────────────────────────────────────────────────

def check_origin(job) -> tuple[list[str], list[str]]:
    bad: list[str] = []
    stock = [f.slug for f in formats_mod.list_formats()
             if f.slug not in (TEMP_FORMAT, SAVED_FORMAT, REEL_FORMAT) and f.origin != "stock"]
    if stock:
        bad.append(f"shipped formats do not read as stock: {stock}")

    job.save_format(SAVED_FORMAT)
    saved = json.loads((formats_mod.FORMATS_DIR / f"{SAVED_FORMAT}.json").read_text(encoding="utf-8"))
    if saved.get("origin") != "video" or formats_mod.load(SAVED_FORMAT).origin != "video":
        bad.append(f"a format saved from a video has origin {saved.get('origin')!r}")

    # A reel: this job's own 1:1 export, measured like any upload but kept.
    folder = job.dir / job_mod.EXPORT_DIR / "1x1"
    # The file the export recorded: `video.mp4` for a silent video, `final.mp4`
    # once something is mixed in. Asking the record, not guessing the name.
    reel = folder / json.loads((folder / job_mod.EXPORT_META).read_text(encoding="utf-8"))["file"]
    ref = extract.ingest(reel, name="gate-library-reel.mp4", consume=False)
    try:
        ref.derive(REEL_FORMAT)
        if formats_mod.load(REEL_FORMAT).origin != "reference":
            bad.append("a format derived from a reel does not read as origin 'reference'")
        if not any(r["id"] == ref.id for r in extract.list_references()):
            bad.append("the measured reel is not in the references list")
    finally:
        extract.remove(ref.id)

    by_id = {c["id"]: c.get("origin") for c in library_mod.formats()}
    if by_id.get(SAVED_FORMAT) != "video" or by_id.get(REEL_FORMAT) != "reference":
        bad.append(f"the library files them as {by_id.get(SAVED_FORMAT)!r} and {by_id.get(REEL_FORMAT)!r}")
    return bad, ["stock / video / reference each read back from the file and the library"]


# ── Export ──────────────────────────────────────────────────────────────────

def check_export(job) -> tuple[list[str], list[str]]:
    bad: list[str] = []
    doc_before = (job.dir / "timeline.json").read_bytes()
    plan = job.export_plan()
    if [r["ratio"] for r in plan["ratios"]] != ["9:16", "4:5", "1:1", "16:9"]:
        bad.append(f"the plan offers {[r['ratio'] for r in plan['ratios']]}")
    for r in plan["ratios"]:
        poster = job_mod.OUTPUTS_DIR / r["poster_url"].removeprefix("/outputs/")
        if not poster.exists():
            bad.append(f"{r['ratio']}: no poster on disk")
        if r["file"] is not None:
            bad.append(f"{r['ratio']}: a file is offered before anything was exported")
    if sum(r["current"] for r in plan["ratios"]) != 1:
        bad.append("the plan does not mark exactly one ratio as the video's own")

    start = time.perf_counter()
    result = job.export(["1:1"])
    took = time.perf_counter() - start
    done = {r["ratio"]: r for r in result["rendered"]}
    if result["failed"] or "1:1" not in done:
        bad.append(f"exporting 1:1 failed: {result['failed']}")
    elif done["1:1"]["size"] != [1080, 1080]:
        bad.append(f"the 1:1 export is {done['1:1']['size']}")
    if (job.dir / "timeline.json").read_bytes() != doc_before or job.doc.get("ratio") != "9:16":
        bad.append("exporting another ratio changed the video's own document")
    square = next(r for r in result["ratios"] if r["ratio"] == "1:1")
    if not square["file"]:
        bad.append("after exporting, the plan does not offer the 1:1 file")

    # The video's own ratio is not part of an export's identity...
    job.set_document({"ratio": "4:5"})
    if not next(r for r in job.export_plan()["ratios"] if r["ratio"] == "1:1")["file"]:
        bad.append("switching the video to 4:5 made the 1:1 export stale; it renders its own ratio")
    job.set_document({"ratio": "9:16"})
    # ...but an edit is.
    job.edit([{"beat": "hook", "copy": {"line": "keep your beans fresher"}}])
    if next(r for r in job.export_plan()["ratios"] if r["ratio"] == "1:1")["file"]:
        bad.append("after an edit the plan still offers the old 1:1 file as current")

    for ratios, why in ((["21:9"], "unknown ratio"), ([], "nothing to export")):
        try:
            job.export(ratios)
            bad.append(f"export({ratios}) was not refused ({why})")
        except job_mod.JobError:
            pass
    return bad, [f"1:1 exported in {took:.1f}s; the document was untouched; an edit staled it, a ratio switch did not"]


def check_router(job) -> list[str]:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from routers import brand as brand_router

    app = FastAPI()
    app.include_router(brand_router.router, prefix="/api/brand")
    client = TestClient(app)
    bad = []
    if client.get("/api/brand/library/rugs").status_code != 404:
        bad.append("an unknown library was not a 404")
    r = client.get("/api/brand/library/formats")
    if r.status_code != 200 or not r.json().get("formats"):
        bad.append(f"GET /library/formats: {r.status_code}")
    if client.get("/api/brand/library/formats/no-such/clip.mp4", follow_redirects=False).status_code != 404:
        bad.append("a clip of an unknown format was not a 404")
    r = client.get(f"/api/brand/library/formats/{TEMP_FORMAT}/clip.mp4", follow_redirects=False)
    if r.status_code != 302:
        bad.append(f"a cached clip was not a 302: {r.status_code}")
    if client.get("/api/brand/references").status_code != 200:
        bad.append("GET /references failed")
    if client.get(f"/api/brand/jobs/{job.id}/exports").status_code != 200:
        bad.append("GET /exports failed")
    r = client.post(f"/api/brand/jobs/{job.id}/exports", json={"ratios": ["21:9"]})
    if r.status_code != 400 or "21:9" not in r.text:
        bad.append(f"an unknown export ratio was not refused by name: {r.status_code}")
    return bad


def main() -> int:
    failures: list[str] = []
    shutil.rmtree(job_mod.OUTPUTS_DIR / JOB_ID, ignore_errors=True)
    try:
        bad, notes = check_cards()
        failures += bad
        print("  library: " + "; ".join(notes))
        failures += check_pack_cards()
        bad, notes = check_staleness()
        failures += bad
        print("  cache: " + "; ".join(notes))

        job = job_mod.create(copy.deepcopy(SHEET), job_id=JOB_ID)
        bad, notes = check_export(job)
        failures += bad
        print("  export: " + "; ".join(notes))
        bad, notes = check_origin(job)
        failures += bad
        print("  origin: " + "; ".join(notes))
        failures += check_router(job)
    finally:
        for slug in (TEMP_FORMAT, SAVED_FORMAT, REEL_FORMAT):
            (formats_mod.FORMATS_DIR / f"{slug}.json").unlink(missing_ok=True)
            shutil.rmtree(library_mod.LIBRARY_DIR / "formats" / slug, ignore_errors=True)

    if failures:
        print("\nFAILED:")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("\nOK: every format and pack plays from a clean cast, knows where it came from, "
          "and every ratio exports from one document")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
