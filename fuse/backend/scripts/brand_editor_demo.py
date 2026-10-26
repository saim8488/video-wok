"""Phase 15's gate: the storyboard editor, and what it must not have lost.

The editor replaced the light table and the loupe. Its phase was planned with
"the existing gates re-run unchanged as the proof", and they are the proof that
the backend under the editor did not move. They cannot say whether the new
screen still *offers* everything the old two did — a control that silently
vanished in a rewrite is invisible to every Python check. So this gate checks
the carry-over directly, as source, plus the two new things the editor reads
from the job state.

What it asserts:

- **Nothing was dropped.** Every `api.*` call, every document setting and every
  edit key the Phase 14 `LightTable.jsx` and `Loupe.jsx` used appears in
  `Editor.jsx` / `Inspector.jsx`, and every panel they opened is still opened.
  The old list is read from git history (the commit before the rewrite) so it
  cannot be edited down to match; a hard-coded copy is the fallback when git is
  unavailable, and the two are compared when both exist.
- **The overlays are the linter's boxes.** At every ratio, `state.frame.safe` is
  the canvas's safe area, `content` is what a real template instance reports
  (the state computes it on a stand-in, so a drift between the two is caught
  here), content is horizontally symmetric and inside the safe area, and every
  caption band comes back as the band `timeline.CAPTION_BANDS` defines — and
  `null` when there is none.
- **The voice lane draws a line where the mixer puts it.** A voiced line's
  start in `voice.placements()` is the beat's start plus `state.narration.lead`.
- **The router carries it**: title, frame, lead and audio on `GET /jobs/{id}`.

    .venv\\python.exe backend\\scripts\\brand_editor_demo.py

Exits non-zero on any failure. Console output is ASCII only.
"""
from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from brand import canvas as canvas_mod               # noqa: E402
from brand import job as job_mod                     # noqa: E402
from brand import timeline as timeline_mod           # noqa: E402
from brand import voice as voice_mod                 # noqa: E402

import brand_cast_demo as cast_demo                  # noqa: E402

JOB_ID = "_brand_editor_job"
UI = ROOT / "frontend" / "src" / "components" / "brand"
NEW = ("Editor.jsx", "Inspector.jsx")

# The commit whose LightTable.jsx and Loupe.jsx are the "before".
BEFORE = "448a14a"
# What those two files called, recorded when they were retired. Used when git is
# not available, and compared with git's answer when it is, so the two cannot
# disagree without the gate saying so.
OLD_API = {
    "brandBeatOptions", "brandClipUrl", "brandMarkStill", "brandStillUrl", "editBrandBeats",
    "getBrandPacks", "getBrandTargets", "lockBrandBeat", "previewBrandJob", "restyleBrandJob",
    "rerollBrandJob", "setBrandDocument", "voiceBrandJob",
}
OLD_PANELS = {"Critique", "SaveFormat", "TargetTagger"}
# Whole-video settings the light table offered, as `setBrandDocument` keys.
OLD_DOC_KEYS = {"voice", "ratio", "accent", "captions"}
# Every key the loupe could put in an edit.
OLD_EDIT_KEYS = {"copy", "template", "transition_out", "say", "seconds", "bg", "mark", "drop"}

SHEET = {k: v for k, v in copy.deepcopy(cast_demo.BRIEF).items() if k != "brand"}
SHEET["seconds"] = 16
SHEET["copy"]["hook"]["say"] = "You have been storing your coffee wrong."


def close(a, b, tol=0.002) -> bool:
    return all(abs(x - y) <= tol for x, y in zip(a, b))


# ── Carry-over ──────────────────────────────────────────────────────────────

def _calls(text: str) -> set[str]:
    return set(re.findall(r"\bapi\.(\w+)\(", text))


def _panels(text: str) -> set[str]:
    return set(re.findall(r"<(Critique|SaveFormat|TargetTagger|Loupe)\b", text))


def _doc_keys(text: str) -> set[str]:
    # Both call shapes: `setBrandDocument(id, { key: … })` and the editor's own
    # `setDoc({ key: … })` wrapper around it.
    keys = set()
    for body in re.findall(r"(?:setBrandDocument\([^,]+,|setDoc\()\s*\{([^}]*)\}", text):
        # Top-level keys only: `{ captions: { band: … } }` sets `captions`.
        keys |= set(re.findall(r"(\w+)\s*:", body.split("{")[0]))
    return keys


def _edit_keys(text: str) -> set[str]:
    keys = set(re.findall(r"\bout\.(\w+)\s*=", text))
    if re.search(r"drop:\s*true", text):
        keys.add("drop")
    return keys


def _old_from_git() -> str | None:
    parts = []
    for name in ("LightTable.jsx", "Loupe.jsx"):
        try:
            out = subprocess.run(["git", "show", f"{BEFORE}:frontend/src/components/brand/{name}"],
                                 cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        except OSError:
            return None
        if out.returncode != 0:
            return None
        parts.append(out.stdout)
    return "\n".join(parts)


def check_carryover() -> tuple[list[str], list[str]]:
    bad: list[str] = []
    notes: list[str] = []
    new = "\n".join((UI / n).read_text(encoding="utf-8") for n in NEW)

    old_api, old_panels = set(OLD_API), set(OLD_PANELS)
    old_doc, old_edit = set(OLD_DOC_KEYS), set(OLD_EDIT_KEYS)
    old = _old_from_git()
    if old is None:
        notes.append(f"git history for {BEFORE} is unavailable; checked against the recorded list")
    else:
        found = (_calls(old), _panels(old) - {"Loupe"}, _doc_keys(old), _edit_keys(old))
        for label, recorded, derived in (("api calls", old_api, found[0]), ("panels", old_panels, found[1]),
                                         ("document keys", old_doc, found[2]), ("edit keys", old_edit, found[3])):
            if recorded != derived:
                bad.append(f"the recorded list of old {label} disagrees with git: recorded "
                           f"{sorted(recorded)}, git {sorted(derived)}")
        notes.append(f"old editor read from git {BEFORE}: {len(found[0])} api calls, "
                     f"{len(found[1])} panels, {len(found[2])} document keys, {len(found[3])} edit keys")

    for label, want, have in (("api call", old_api, _calls(new)), ("panel", old_panels, _panels(new)),
                              ("document setting", old_doc, _doc_keys(new)),
                              ("edit key", old_edit, _edit_keys(new))):
        missing = sorted(want - have)
        if missing:
            bad.append(f"the new editor lost {label}(s) the old one had: {', '.join(missing)}")
    if "Loupe" in _panels(new):
        bad.append("the new editor still opens the retired Loupe")
    return bad, notes


# ── The overlays ────────────────────────────────────────────────────────────

def check_frame(job) -> tuple[list[str], list[str]]:
    bad: list[str] = []
    notes: list[str] = []
    for ratio in canvas_mod.names():
        state = job.set_document({"ratio": ratio})
        frame = state["frame"]
        c = canvas_mod.get(ratio)
        want_safe = [c.safe.left, c.safe.top, 1 - c.safe.right, 1 - c.safe.bottom]
        if not close(frame["safe"], want_safe):
            bad.append(f"{ratio}: safe overlay {frame['safe']} is not the canvas's {want_safe}")

        tl = job.timeline()
        box = tl.instances()[0].content_box
        want_content = [box[0] / c.width, box[1] / c.height, box[2] / c.width, box[3] / c.height]
        if not close(frame["content"], want_content):
            bad.append(f"{ratio}: content overlay {frame['content']} is not what a real template "
                       f"reports ({[round(v, 4) for v in want_content]})")
        l, t, r, b = frame["content"]
        if abs(l - (1 - r)) > 0.002:
            bad.append(f"{ratio}: the content box is not centred ({l:.3f} vs {1 - r:.3f})")
        sl, st, sr, sb = frame["safe"]
        if l < sl - 0.001 or t < st - 0.001 or r > sr + 0.001 or b > sb + 0.001:
            bad.append(f"{ratio}: the content box leaves the safe area")
        notes.append(f"{ratio}: safe {[round(v, 3) for v in frame['safe']]}, "
                     f"content {[round(v, 3) for v in frame['content']]}")

    job.set_document({"ratio": "9:16"})
    for band, (top, bottom) in timeline_mod.CAPTION_BANDS.items():
        frame = job.set_document({"captions": {"band": band}})["frame"]
        if bottom <= top:
            if frame["caption"] is not None:
                bad.append(f"band {band!r} has an overlay: {frame['caption']}")
            continue
        if not frame["caption"] or not close(frame["caption"], [0, top, 1, bottom]):
            bad.append(f"band {band!r}: overlay {frame['caption']}, expected [0, {top}, 1, {bottom}]")
        if frame["bands"].get(band) != [top, bottom]:
            bad.append(f"band {band!r} is missing from the bands the settings preview")
    job.set_document({"captions": {"band": "none"}})
    return bad, notes


# ── The voice lane ──────────────────────────────────────────────────────────

def _fake_line(path: Path, seconds: float) -> None:
    """A voiced line on disk without a model: silence of a known length."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(voice_mod.RATE)
        w.writeframes(b"\x00\x00" * int(voice_mod.RATE * seconds))


def check_voice_lane(job) -> tuple[list[str], list[str]]:
    bad: list[str] = []
    tl = job.timeline()
    hook = next(b for b in tl.beats if b.say)
    _fake_line(voice_mod.line_path(job.dir, tl.voice, hook.say), 1.4)
    job._replace(job.doc)                              # the line is a new file on disk
    state = job.state(render_frames=False)
    beat = next(b for b in state["beats"] if b["id"] == hook.id)
    if not beat["voiced"] or abs((beat["line_seconds"] or 0) - 1.4) > 0.02:
        bad.append(f"the fake line did not register: voiced={beat['voiced']} "
                   f"seconds={beat['line_seconds']}")
    placed = {bid: start for bid, start, _ in voice_mod.placements(job.timeline())}
    lead = state["narration"]["lead"]
    if hook.id not in placed:
        bad.append("the mixer places no line for the voiced beat")
    elif abs(placed[hook.id] - (beat["start"] + lead)) > 0.001:
        bad.append(f"the voice lane draws {hook.id}'s line at start+{lead}, the mixer places "
                   f"it at {placed[hook.id] - beat['start']:.3f}s into the beat")
    return bad, [f"{hook.id}: a {beat['line_seconds']}s line placed {lead}s into its beat, "
                 f"where compose.narrated puts it"]


def check_router(job) -> list[str]:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from routers import brand as brand_router

    app = FastAPI()
    app.include_router(brand_router.router, prefix="/api/brand")
    body = TestClient(app).get(f"/api/brand/jobs/{job.id}").json()
    bad = []
    for key in ("title", "frame", "audio"):
        if key not in body:
            bad.append(f"GET /jobs/{{id}} has no {key!r}")
    if "lead" not in (body.get("narration") or {}):
        bad.append("GET /jobs/{id} narration has no 'lead'")
    if body.get("title") in (None, "", "Untitled video"):
        bad.append(f"the title was not derived from the copy: {body.get('title')!r}")
    return bad


def main() -> int:
    failures: list[str] = []
    shutil.rmtree(job_mod.OUTPUTS_DIR / JOB_ID, ignore_errors=True)
    job = job_mod.create(copy.deepcopy(SHEET), job_id=JOB_ID)

    bad, notes = check_carryover()
    failures += bad
    print("  carry-over: " + "; ".join(notes))
    bad, notes = check_frame(job)
    failures += bad
    for n in notes:
        print("  " + n)
    bad, notes = check_voice_lane(job)
    failures += bad
    print("  voice lane: " + "; ".join(notes))
    failures += check_router(job)

    if failures:
        print("\nFAILED:")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("\nOK: the editor offers everything the light table and loupe did, and draws "
          "the linter's boxes and the mixer's timing")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
