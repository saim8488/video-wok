"""The Brand Studio's setup surfaces, held to "a kit is still a folder" — Phase 13's gate.

Phase 13 put a file manager in the page: create a brand, drop files into it,
move and remove them, set its voice and tone, and list every video. None of
that may become a second source of truth. A kit built through these calls must
be exactly the kit a person would have built in Explorer — `kit.load()` cannot
tell the difference — and a video cast against it must load with zero repairs,
the same contract every cast has.

Exits non-zero on any failure. Checks:

- **Setup.** A brand is created from a display name with a derived slug; a
  taken name, an unusable slug and a traversal are refused by name.
- **Uploads are sorted by what they are.** An opaque landscape photo lands in
  b-roll, a wide cutout in logo, a tall cutout in product, a clip in b-roll.
  Ids are normalised from filenames and never overwrite: a second upload of the
  same name gets `_2`. A file that is not an image or a video, an empty file and
  an oversized file are each refused by name.
- **Moves keep identity.** Moving an asset keeps its id, so every `brand:<id>`
  reference survives, and a clip carries its tag sidecar with it.
- **Removal is a move to `.trash/`**, and the loader does not notice the trash.
- **The manifest.** Only its own fields are written; a key the page does not
  know about survives a save. A bad voice and a bad colour are refused.
- **Health** is 0 for an empty, unaffirmed kit with the rights line an error,
  gives partial credit for a partial pool, and is 100 for a complete kit.
- **The kit casts.** A brief cast against the kit built here loads with zero
  loader repairs and no lint errors.
- **Videos.** A job shows up in the list with a derived title and its
  thumbnail; a job cast against a gate's `_demo` kit does not.
- **The router** answers all of it, including a multipart upload with one bad
  file in the batch, and voice samples through a stand-in synthesiser that is
  called once per voice however often the sample is asked for.
- **The sample brand**, when it has been built, loads complete: every asset
  usable and health 100.

    .venv\\python.exe backend\\scripts\\brand_studio_demo.py

Console output is ASCII only — these scripts run directly, without
start_backend.bat, so stdout is cp1252.
"""
from __future__ import annotations

import io
import json
import math
import shutil
import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image, ImageDraw                       # noqa: E402

from config import OUTPUTS_DIR                          # noqa: E402
from brand import cast, formats, lint                   # noqa: E402
from brand import job as job_mod                        # noqa: E402
from brand import kit as kit_mod                        # noqa: E402
from brand import timeline as timeline_mod              # noqa: E402
from brand import voice as voice_mod                    # noqa: E402

import brand_cast_demo as cast_demo                     # noqa: E402
import brand_format_demo as format_demo                 # noqa: E402

# No leading underscore on purpose: the Videos list hides jobs cast against an
# underscore kit, and one check here is that a real job is *listed*. Removed in
# a `finally`, like every other gate's kit.
KIT_NAME = "Gate Studio Roasters"
KIT_SLUG = "gate-studio-roasters"
API_NAME = "Gate Studio Api"
API_SLUG = "gate-studio-api"
JOB_ID = "gate-studio-job"
HIDDEN_JOB = "gate-studio-hidden-job"
SAMPLE = "sample-northbound"


# ── Fixture files, as bytes ─────────────────────────────────────────────────

def _png(size, *, cutout: bool, hues=((150, 60, 40), (40, 30, 30))) -> bytes:
    img = cast_demo._plate(size, hues, cutout)
    buf = io.BytesIO()
    (img if cutout else img.convert("RGB")).save(buf, "PNG")
    return buf.getvalue()


def _jpg(size) -> bytes:
    buf = io.BytesIO()
    cast_demo._plate(size, ((60, 80, 90), (20, 25, 30)), False).convert("RGB").save(buf, "JPEG", quality=88)
    return buf.getvalue()


def _clip_bytes(tmp: Path) -> bytes:
    path = cast_demo._clip(tmp / "fixture_clip.mp4", (960, 540), ((22, 34, 30), (96, 64, 40)), 4.0)
    return path.read_bytes()


# ── Checks ──────────────────────────────────────────────────────────────────

def check_setup(tmp: Path, failures: list[str]) -> kit_mod.BrandKit:
    """Appends to the caller's list as it goes, so a later raise loses nothing."""
    kit = kit_mod.create(KIT_NAME)
    if kit.slug != KIT_SLUG:
        failures.append(f"slug derived as {kit.slug!r}, expected {KIT_SLUG!r}")
    if kit.rights_confirmed:
        failures.append("a new brand starts with its rights affirmed — nobody affirmed them")

    for label, call, needle in (
        ("taken name", lambda: kit_mod.create(KIT_NAME), "already exists"),
        ("traversal slug", lambda: kit_mod.create("x", "../evil"), "not a usable name"),
        ("empty name", lambda: kit_mod.create("   "), "give the brand a name"),
    ):
        try:
            call()
            failures.append(f"create with a {label} was accepted")
        except kit_mod.KitError as exc:
            if needle not in str(exc):
                failures.append(f"create with a {label} refused without naming why: {exc}")

    # Sorting by what the file is.
    cases = [
        ("Kitchen Plate.JPG", _jpg((1400, 900)), "broll", "kitchen_plate"),
        ("wordmark.png", _png((1500, 500), cutout=True), "logo", "wordmark"),
        ("tin hero.png", _png((700, 1100), cutout=True), "product", "tin_hero"),
        ("pour.mp4", _clip_bytes(tmp), "broll", "pour"),
        ("Kitchen Plate.jpg", _jpg((1400, 900)), "broll", "kitchen_plate_2"),
    ]
    for filename, data, role, want_id in cases:
        asset = kit_mod.add_asset(KIT_SLUG, filename, data)
        if asset.id != want_id:
            failures.append(f"{filename!r} stored as {asset.id!r}, expected {want_id!r}")
        if asset.role != role:
            failures.append(f"{filename!r} sorted into {asset.role!r}, expected {role!r}")
        if not asset.usable:
            failures.append(f"{filename!r} came back unusable: {asset.problems}")
    explicit = kit_mod.add_asset(KIT_SLUG, "forced.jpg", _jpg((1400, 900)), role="product")
    if explicit.role != "product":
        failures.append("a named role was overridden by the guess")

    for label, name, data, needle in (
        ("text file", "notes.txt", b"hello", "not an image or a video"),
        ("empty file", "blank.png", b"", "is empty"),
    ):
        try:
            kit_mod.add_asset(KIT_SLUG, name, data)
            failures.append(f"a {label} was accepted as an asset")
        except kit_mod.KitError as exc:
            if needle not in str(exc):
                failures.append(f"a {label} was refused without naming why: {exc}")
    limit = kit_mod.MAX_IMAGE_BYTES
    kit_mod.MAX_IMAGE_BYTES = 10
    try:
        kit_mod.add_asset(KIT_SLUG, "huge.png", _png((500, 500), cutout=False))
        failures.append("an oversized file was accepted")
    except kit_mod.KitError as exc:
        if "limit" not in str(exc):
            failures.append(f"an oversized file was refused without naming the limit: {exc}")
    finally:
        kit_mod.MAX_IMAGE_BYTES = limit

    # Moves keep identity, and a clip's sidecar travels with it.
    clip_path = kit_mod.load(KIT_SLUG).get("pour").path
    sidecar = clip_path.with_suffix(clip_path.suffix + ".targets.json")
    sidecar.write_text('{"targets": []}', encoding="utf-8")
    moved = kit_mod.move_asset(KIT_SLUG, "forced", "broll")
    if moved.id != "forced" or moved.role != "broll":
        failures.append(f"a move changed the asset's identity: {moved.id}/{moved.role}")
    # Checked while the clip is AWAY from its old folder. The first version moved
    # it there and back before looking, which put the clip beside the sidecar it
    # had left behind, and a mutation dropping the sidecar move passed.
    away = kit_mod.move_asset(KIT_SLUG, "pour", "product")
    if not away.path.with_suffix(away.path.suffix + ".targets.json").exists():
        failures.append("a clip's tag sidecar did not travel with it")
    if sidecar.exists():
        failures.append("a clip's tag sidecar was left behind in the old folder")
    kit_mod.move_asset(KIT_SLUG, "pour", "broll")
    try:
        kit_mod.move_asset(KIT_SLUG, "pour", "hero")
        failures.append("a move to a role that does not exist was accepted")
    except kit_mod.KitError:
        pass

    # Removal is a move to the trash, and the loader does not see the trash.
    kit_mod.remove_asset(KIT_SLUG, "kitchen_plate_2")
    reloaded = kit_mod.load(KIT_SLUG)
    if "kitchen_plate_2" in reloaded.assets:
        failures.append("a removed asset still loads")
    if not (reloaded.root / kit_mod.TRASH / "kitchen_plate_2.jpg").exists():
        failures.append("a removed asset was deleted rather than moved to the trash")
    if reloaded.notes:
        failures.append(f"the trash folder produced loader notes: {reloaded.notes}")

    # The manifest: its own fields only, the rest kept.
    manifest = reloaded.root / kit_mod.MANIFEST
    doc = json.loads(manifest.read_text(encoding="utf-8"))
    doc["hand_added"] = "keep me"
    manifest.write_text(json.dumps(doc), encoding="utf-8")
    kit_mod.update_manifest(KIT_SLUG, {"tone": ["warm", "plain"], "voice": "diana",
                                       "rights_confirmed": True, "do_not": ["no puns"]})
    doc = json.loads(manifest.read_text(encoding="utf-8"))
    if doc.get("hand_added") != "keep me":
        failures.append("a save from the page dropped a hand-added manifest key")
    for label, patch, needle in (
        ("bad voice", {"voice": "gravel"}, "not a voice"),
        ("bad colour", {"accent": "reddish"}, "not a colour"),
        ("unknown field", {"assets": ["x"]}, "not something"),
    ):
        try:
            kit_mod.update_manifest(KIT_SLUG, patch)
            failures.append(f"a manifest patch with a {label} was accepted")
        except kit_mod.KitError as exc:
            if needle not in str(exc):
                failures.append(f"a {label} was refused without naming why: {exc}")
    return kit_mod.load(KIT_SLUG)


def check_health(kit) -> list[str]:
    failures: list[str] = []
    empty = kit_mod.create("Gate Studio Empty")
    try:
        report = kit_mod.health(empty)
        if report["score"] != 0:
            failures.append(f"an empty, unaffirmed kit scored {report['score']}")
        rights = [l for l in report["lines"] if "Rights" in l["text"]]
        if not rights or rights[0]["severity"] != "error":
            failures.append("an unaffirmed kit's rights line is not an error")
    finally:
        shutil.rmtree(empty.root, ignore_errors=True)

    partial = kit_mod.health(kit)
    if not 0 < partial["score"] < 100:
        failures.append(f"a partial kit scored {partial['score']}, expected partial credit")
    if not any("add" in l["text"] and "backdrop" in l["text"] for l in partial["lines"]):
        failures.append("a kit short of b-roll is not told how many plates to add")
    return failures


def check_casts(kit) -> list[str]:
    fmt = formats.load("problem-proof-offer")
    sheet = format_demo.brief(fmt)
    sheet["brand"] = kit.slug
    tl, casting = cast.build(sheet, base_dir=cast_demo.OUT_DIR)
    try:
        failures = [f"a cast against an uploaded kit needed a repair: {r}" for r in tl.repairs]
        errors = [i for i in lint.check_timeline(tl, render_frames=False)
                  if i.severity == "error"]
        failures += [f"a cast against an uploaded kit has a lint error: {i}" for i in errors]
        used = {b.get("bg", {}).get("asset") for b in casting.doc["beats"] if b.get("bg")}
        if not any(u and u.startswith("brand:") for u in used):
            failures.append("the cast used none of the uploaded plates")
        return failures
    finally:
        tl.release()


def check_videos(kit) -> list[str]:
    failures: list[str] = []
    fmt = formats.load("quick-tip")
    sheet = format_demo.brief(fmt)
    sheet["brand"] = kit.slug
    job = job_mod.create(sheet, job_id=JOB_ID)
    job.state()                       # draws the thumbnails the list will point at
    job.timeline().release()
    hidden = dict(sheet, brand="_demo_hidden")
    job_mod.create(hidden, job_id=HIDDEN_JOB)

    listed = {j["job_id"]: j for j in job_mod.list_jobs(500)}
    entry = listed.get(JOB_ID)
    if entry is None:
        failures.append("a real job is missing from the Videos list")
    else:
        if entry["title"] in ("", "Untitled video"):
            failures.append("a listed job has no derived title")
        if not entry["thumb_url"]:
            failures.append("a listed job with drawn thumbnails has no thumbnail")
        elif not (OUTPUTS_DIR / entry["thumb_url"].removeprefix("/outputs/")).exists():
            failures.append(f"a listed job points at a thumbnail not on disk: {entry['thumb_url']}")
    if HIDDEN_JOB in listed:
        failures.append("a job cast against a gate's underscore kit is listed as a video")
    return failures


class _Stub:
    def __init__(self):
        self.calls = 0

    def __call__(self, text, voice, out):
        self.calls += 1
        rate = 22050
        with wave.open(str(out), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
            w.writeframes(b"".join(int(6000 * math.sin(i / 9)).to_bytes(2, "little", signed=True)
                                   for i in range(rate)))


def check_router(tmp: Path) -> list[str]:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from routers import brand as brand_router

    failures: list[str] = []
    app = FastAPI()
    app.include_router(brand_router.router, prefix="/api/brand")
    client = TestClient(app)

    r = client.post("/api/brand/kits", json={"name": API_NAME})
    if r.status_code != 200 or r.json().get("slug") != API_SLUG:
        failures.append(f"POST /kits: {r.status_code} {r.text[:200]}")
    if client.post("/api/brand/kits", json={"name": API_NAME}).status_code != 400:
        failures.append("POST /kits with a taken name was not a 400")

    files = [("files", ("shelf.jpg", _jpg((1400, 900)), "image/jpeg")),
             ("files", ("readme.txt", b"x", "text/plain"))]
    r = client.post(f"/api/brand/kits/{API_SLUG}/assets", files=files)
    body = r.json() if r.status_code == 200 else {}
    if r.status_code != 200 or [a["id"] for a in body.get("added", [])] != ["shelf"]:
        failures.append(f"upload: {r.status_code} {r.text[:300]}")
    if len(body.get("refused", [])) != 1 or "readme.txt" not in body["refused"][0]["file"]:
        failures.append("one bad file in an upload batch was not refused on its own")
    if "health" not in body.get("kit", {}):
        failures.append("the upload response does not carry the kit's health")
    if client.post("/api/brand/kits/no-such-kit/assets", files=files[:1]).status_code != 404:
        failures.append("upload to a missing kit was not a 404")

    r = client.post(f"/api/brand/kits/{API_SLUG}/assets/shelf/move", json={"role": "product"})
    if r.status_code != 200 or not any(a["id"] == "shelf" and a["role"] == "product"
                                       for a in r.json()["assets_detail"]):
        failures.append(f"move: {r.status_code} {r.text[:200]}")
    r = client.patch(f"/api/brand/kits/{API_SLUG}", json={"tone": ["dry"], "voice": "troy"})
    if r.status_code != 200 or r.json().get("voice") != "troy":
        failures.append(f"patch: {r.status_code} {r.text[:200]}")
    if client.patch(f"/api/brand/kits/{API_SLUG}", json={"voice": "gravel"}).status_code != 400:
        failures.append("patch with a bad voice was not a 400")
    r = client.delete(f"/api/brand/kits/{API_SLUG}/assets/shelf")
    if r.status_code != 200 or r.json()["kit"]["assets_detail"]:
        failures.append(f"delete: {r.status_code} {r.text[:200]}")
    if client.delete(f"/api/brand/kits/{API_SLUG}/assets/shelf").status_code != 400:
        failures.append("removing an asset twice was not a 400")

    r = client.get("/api/brand/jobs")
    if r.status_code != 200 or not any(j["job_id"] == JOB_ID for j in r.json().get("jobs", [])):
        failures.append(f"GET /jobs does not list the gate's job: {r.status_code}")

    # Voice samples through a stand-in, cached after the first ask.
    stub = _Stub()
    real, voice_mod.SYNTH = voice_mod.SYNTH, stub
    sample = voice_mod.sample_path("hannah")
    existed = sample.exists()
    backup = sample.read_bytes() if existed else None
    sample.unlink(missing_ok=True)
    try:
        for _ in range(2):
            r = client.post("/api/brand/voices/hannah/sample")
            if r.status_code != 200 or not r.json().get("sample_url"):
                failures.append(f"voice sample: {r.status_code} {r.text[:200]}")
        if stub.calls != 1:
            failures.append(f"a voice sample was synthesised {stub.calls} times for two asks")
        if client.post("/api/brand/voices/gravel/sample").status_code != 400:
            failures.append("a sample for an unknown voice was not a 400")
        voices = client.get("/api/brand/voices").json()["voices"]
        if not any(v["id"] == "hannah" and v["sample_url"] for v in voices):
            failures.append("GET /voices does not report the cached sample")
    finally:
        voice_mod.SYNTH = real
        sample.unlink(missing_ok=True)
        if backup is not None:
            sample.write_bytes(backup)
    return failures


def check_sample() -> tuple[list[str], str]:
    if not (kit_mod.BRANDS_DIR / SAMPLE).is_dir():
        return [], "sample brand not built on this machine (run brand_sample_kit.py) - skipped"
    kit = kit_mod.load(SAMPLE)
    failures = [f"sample brand asset {a.id} is unusable: {a.problems}"
                for a in kit.assets.values() if not a.usable]
    score = kit_mod.health(kit)["score"]
    if score != 100:
        failures.append(f"the sample brand's health is {score}, not 100")
    if not kit.sample:
        failures.append("the sample brand is not marked as a sample")
    return failures, f"sample brand: {len(kit.assets)} assets, health {score}"


def main() -> int:
    tmp = cast_demo.OUT_DIR / "_studio_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    failures: list[str] = []
    def guarded(name, check):
        # A check that raises is a failure with a name, not a traceback that
        # hides every failure recorded before it: a broken collision rule made
        # the removal step raise, and the "stored as kitchen_plate" line that
        # said why never printed.
        try:
            return check()
        except Exception as exc:                     # noqa: BLE001
            return [f"{name} raised {type(exc).__name__}: {exc}"]

    try:
        setup: list = []

        recorded: list[str] = []

        def run_setup():
            setup.append(check_setup(tmp, recorded))
            return recorded

        got = guarded("setup", run_setup)
        # On a raise `guarded` returns only the exception; what setup had already
        # recorded is still in `recorded`, and is the part that says why.
        got = got if got is recorded else recorded + got
        failures += got
        kit = setup[0] if setup else kit_mod.load(KIT_SLUG)
        print(f"setup: {len(got)} failure(s) - {len(kit.assets)} assets: "
              + ", ".join(f"{a.id}->{a.role}" for a in kit.assets.values()))
        for name, check in (("health", lambda: check_health(kit)),
                            ("casts", lambda: check_casts(kit)),
                            ("videos", lambda: check_videos(kit)),
                            ("router", lambda: check_router(tmp))):
            got = guarded(name, check)
            failures += got
            print(f"{name}: {len(got)} failure(s)")
        got, line = check_sample()
        failures += got
        print(line)
    finally:
        for slug in (KIT_SLUG, API_SLUG):
            shutil.rmtree(kit_mod.BRANDS_DIR / slug, ignore_errors=True)
        for jid in (JOB_ID, HIDDEN_JOB):
            shutil.rmtree(OUTPUTS_DIR / jid, ignore_errors=True)
        shutil.rmtree(tmp, ignore_errors=True)

    if failures:
        print(f"\nFAIL: {len(failures)} problem(s)")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("\nPASS: the studio's setup surfaces make the same kit a file manager would")
    return 0


if __name__ == "__main__":
    sys.exit(main())
