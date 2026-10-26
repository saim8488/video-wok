"""Narration: a line per beat, voiced once, fitted, and placed where its beat is — Phase 12's gate.

Every check here is about *where a voice lands in time*, because that is the
failure narration invites and nothing else in the suite would see: a video can
be exactly as long as its narration while beat 3's line talks straight over beat
4's picture, and a render of that exits 0 at the right length with an audio
stream in it.

The synthesiser is replaced by a stand-in that writes a tone of a length
proportional to the words, at a sample rate that is *not* the lane's, so the
normaliser is exercised too. That makes every length exact and every onset
findable, and it means the gate needs no key and no network. `--live` adds one
real Orpheus call on top.

Exits non-zero on any failure. Checks:

- **The document.** `say` round-trips with zero new repairs; a line that is not
  text, or is too long, is repaired by name; an unknown voice falls back to the
  kit's, and a kit's voice is never written into a document that did not name it.
- **Casting.** A block's `say` reaches its beat and is never mistaken for a slot.
- **Editing.** `say` is an edit key: applied, blanked, refused on a locked beat
  and refused when it is not text. A reworded line costs no thumbnail.
- **Voicing.** Only lines not on disk cost a call; one edit costs one call; a
  line that fails is named and the rest still land.
- **Fitting.** A voiced beat runs as long as its line plus a lead and a tail; a
  locked beat keeps its length and is reported; a beat with no line is untouched.
- **Placement.** Every line starts at its beat's start plus the lead, to the
  millisecond, and after a beat is lengthened every later line moves with it.
- **The linter.** An unvoiced line, a line spilling into the next beat, a line
  running off the end of the video, and an upload competing with the lines are
  each reported, at the right severity.
- **The render.** A preview carries the voice, the track is exactly as long as
  the video, and it is written under the preview's own name.
- **Reroll** refits from the cache without a single call.
- **The brief writer** asks for lines only when told to, and the sheet carries them.

    .venv\\python.exe backend\\scripts\\brand_voice_demo.py
    .venv\\python.exe backend\\scripts\\brand_voice_demo.py --live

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

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import FFMPEG_EXE, OUTPUTS_DIR                          # noqa: E402
from brand import author, cast, compose, critique, formats, lint   # noqa: E402
from brand import job as job_mod                                   # noqa: E402
from brand import kit as kit_mod                                   # noqa: E402
from brand import preview                                          # noqa: E402
from brand import timeline as timeline_mod                         # noqa: E402
from brand import voice as voice_mod                               # noqa: E402

import brand_cast_demo as cast_demo                                # noqa: E402
import brand_format_demo as format_demo                            # noqa: E402

OUT_DIR = Path(__file__).resolve().parent.parent / "outputs" / "_brand_voice"
KIT_SLUG = "_demo_voice"
JOB_ID = "_brand_voice_job"
KIT_VOICE = "troy"
FORMAT = "problem-proof-offer"

# The stand-in's reading speed, and a rate deliberately unlike the lane's so a
# line that skipped the normaliser would measure the wrong length.
STUB_SECONDS_PER_WORD = 0.32
STUB_RATE = 22050
# How close an onset has to be to where the beat says it should be. One 24kHz
# sample is 0.04ms; this is generous enough for the envelope search below and an
# order of magnitude tighter than a frame at 30fps.
ONSET_TOLERANCE = 0.004
# A line the stand-in refuses, so a failure has a live case.
POISON = "this line always fails to voice"


class Stub:
    """Counts calls, and writes a tone whose length follows the word count."""

    def __init__(self):
        self.calls: list[str] = []

    def __call__(self, text: str, voice: str, out: Path) -> None:
        self.calls.append(text)
        if POISON in text:
            raise voice_mod.VoiceError("the stand-in refuses this line on purpose")
        seconds = STUB_SECONDS_PER_WORD * len(text.split()) + 0.2
        hz = 180 + (sum(map(ord, voice)) % 7) * 20
        n = int(STUB_RATE * seconds)
        t = np.arange(n) / STUB_RATE
        samples = (9000 * np.sin(2 * math.pi * hz * t)).astype(np.int16)
        with wave.open(str(out), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(STUB_RATE)
            w.writeframes(samples.tobytes())


def expected_line(text: str) -> float:
    return STUB_SECONDS_PER_WORD * len(voice_mod.clean(text).split()) + 0.2


def expected_fit(line: float) -> float:
    """The fitting rule written out here rather than borrowed from `voice.fitted_seconds`.

    A check that asks the function under test what the answer should be agrees
    with it however wrong it is — the pack gate's first version made exactly
    that mistake. The constants are shared; the arithmetic is not.
    """
    return max(voice_mod.MIN_FIT_SECONDS,
               voice_mod.LEAD_SECONDS + line + voice_mod.TAIL_SECONDS)


def expected_starts(tl) -> list[tuple[str, float]]:
    """Where each voiced line must begin: its beat's start as loaded, plus the lead."""
    return [(b.id, b.start + voice_mod.LEAD_SECONDS) for b in tl.beats if b.line is not None]


# ── Fixtures ────────────────────────────────────────────────────────────────

def build_kit() -> Path:
    root = kit_mod.BRANDS_DIR / KIT_SLUG
    shutil.rmtree(root, ignore_errors=True)
    for role, asset, size, hues, cutout in format_demo.PLATES:
        folder = root / role
        folder.mkdir(parents=True, exist_ok=True)
        cast_demo._plate(size, hues, cutout).save(folder / f"{asset}.png")
    (root / "brand.json").write_text(json.dumps({
        "name": "Northbound Coffee (voice)", "tone": ["dry"], "voice": KIT_VOICE,
        "rights_confirmed": True,
    }, indent=2), encoding="utf-8")
    return root


LINES = [
    "Your coffee is going stale faster than you think.",
    "Light and air get to it within a week.",
    "Most of the aroma is gone in seven days.",
    "Three things kill it: light, air and heat.",
    "Ours keeps it sealed and dark for two months.",
    "Northbound. Coffee that stays coffee.",
]


def sheet() -> dict:
    """The workhorse brief, every block carrying a line."""
    fmt = formats.load(FORMAT)
    out = format_demo.brief(fmt)
    out["brand"] = KIT_SLUG
    out["seconds"] = 18
    index = 0
    for role in fmt.roles:
        blocks = out["copy"][role.id]
        for block in (blocks if isinstance(blocks, list) else [blocks]):
            block["say"] = LINES[index % len(LINES)] + (f" Part {index}." if index >= len(LINES) else "")
            index += 1
    return out


# ── Checks ──────────────────────────────────────────────────────────────────

def check_document() -> list[str]:
    failures: list[str] = []
    base = {"brand": KIT_SLUG, "ratio": "9:16",
            "beats": [{"id": "a", "template": "hook_slam", "slots": {"line": "hi"},
                       "say": "  hello   there  "},
                      {"id": "b", "template": "hook_slam", "slots": {"line": "yo"}}]}

    tl = timeline_mod.from_dict(base, base_dir=OUT_DIR)
    if tl.beats[0].say != "hello there":
        failures.append(f"a line was not normalised: {tl.beats[0].say!r}")
    if tl.voice != KIT_VOICE:
        failures.append(f"the kit's voice was not the default: {tl.voice!r}")
    doc = timeline_mod.to_dict(tl)
    if "voice" in doc:
        failures.append("the kit's voice was written into a document that did not name one")
    again = timeline_mod.from_dict(doc, base_dir=OUT_DIR)
    if again.repairs or again.beats[0].say != "hello there":
        failures.append(f"a line does not round-trip: {again.repairs}")
    tl.release(); again.release()

    for label, patch, needle in (
        ("not text", {"say": ["a", "b"]}, "say must be the text"),
        ("too long", {"say": "word " * 200}, "cut short"),
    ):
        bad = json.loads(json.dumps(base))
        bad["beats"][0].update(patch)
        tl = timeline_mod.from_dict(bad, base_dir=OUT_DIR)
        if not any(needle in r.what for r in tl.repairs):
            failures.append(f"a line that is {label} was not repaired by name")
        tl.release()

    tl = timeline_mod.from_dict({**base, "voice": "gravel"}, base_dir=OUT_DIR)
    if not any("unknown voice 'gravel'" in r.what for r in tl.repairs) or tl.voice != KIT_VOICE:
        failures.append("an unknown voice did not fall back to the kit's with a repair")
    tl.release()
    tl = timeline_mod.from_dict({**base, "voice": "diana"}, base_dir=OUT_DIR)
    if tl.voice != "diana" or timeline_mod.to_dict(tl).get("voice") != "diana":
        failures.append("a document's own voice did not win over the kit's, or was not written back")
    tl.release()
    return failures


def check_cast() -> list[str]:
    failures: list[str] = []
    tl, casting = cast.build(sheet(), base_dir=OUT_DIR)
    try:
        failures += [f"a narrated cast needed a repair: {r}" for r in tl.repairs]
        if any("'say'" in str(n) or "say" in str(n).split(" (")[0].split(": ")[-1]
               for n in casting.notes if "not on" in str(n)):
            failures.append("a line was treated as a slot")
        lined = [b for b in tl.beats if b.say]
        if len(lined) != len(tl.beats):
            failures.append(f"{len(tl.beats) - len(lined)} beat(s) lost their line in casting")
    finally:
        tl.release()
    bad = cast.cast({**sheet(), "voice": "gravel"}, base_dir=OUT_DIR)
    if "voice" in bad.doc or not any("unknown voice" in str(n) for n in bad.notes):
        failures.append("an unknown sheet voice reached the document or went unnoted")
    return failures


def check_edit(job: job_mod.Job) -> list[str]:
    failures: list[str] = []
    bid = job.doc["beats"][0]["id"]

    before = job._thumb_name(bid)
    res = job.edit([{"beat": bid, "say": "A different line entirely."}])
    if not any("line" in a for a in res["applied"]):
        failures.append(f"a say edit was not applied: {res['refused']}")
    if job._thumb_name(bid) != before:
        failures.append("rewording a line changed the beat's thumbnail name — it costs a render")

    doc, applied, refused = critique.apply(job.doc, {"edits": [{"beat": bid, "say": 42}]})
    if not any("say must be the text" in r for r in refused):
        failures.append("a non-text line was not refused")
    doc, applied, refused = critique.apply(job.doc, {"edits": [{"beat": bid, "say": ""}]})
    if not any("line removed" in a for a in applied) or any(
            b.get("say") for b in doc["beats"] if b["id"] == bid):
        failures.append("blanking a line did not remove it")
    locked = json.loads(json.dumps(job.doc))
    locked["beats"][0]["locked"] = True
    _, applied, refused = critique.apply(locked, {"edits": [{"beat": bid, "say": "x"}]})
    if applied or not any("locked" in r for r in refused):
        failures.append("a line edit on a locked beat was not refused")

    # A model's revision may carry a line; it is cleaned like copy.
    raw = json.dumps({"notes": "", "edits": [{"beat": bid, "say": "It’s “fresh”."}]})
    real = author._ask
    author._ask = lambda *a, **k: raw
    try:
        revision, _ = author.suggest_revision(critique.packet(job.timeline()))
    finally:
        author._ask = real
    got = (revision["edits"] or [{}])[0].get("say")
    if got != "It's \"fresh\".":
        failures.append(f"a revised line was not kept and cleaned: {got!r}")
    if "say" not in author._REVISION_SYSTEM:
        failures.append("the revision prompt does not offer the say edit")
    if "say" not in critique.packet(job.timeline())["beats"][0]:
        failures.append("the critique packet does not show the line")
    return failures


def check_voicing(job: job_mod.Job, stub: Stub) -> list[str]:
    failures: list[str] = []
    lined = [b for b in job.doc["beats"] if b.get("say")]

    stub.calls.clear()
    res = job.voice()
    if len(stub.calls) != len(lined):
        failures.append(f"first voicing made {len(stub.calls)} calls for {len(lined)} lines")
    if res["narration"]["voiced"] != len(lined):
        failures.append(f"state reports {res['narration']['voiced']} of {len(lined)} voiced")

    stub.calls.clear()
    job.voice()
    if stub.calls:
        failures.append(f"voicing again made {len(stub.calls)} call(s) for lines already on disk")

    target = lined[1]["id"]
    job.edit([{"beat": target, "say": "One new line for this beat."}])
    stub.calls.clear()
    job.voice()
    if stub.calls != ["One new line for this beat."]:
        failures.append(f"one edited line cost {len(stub.calls)} call(s): {stub.calls}")

    # Measured lengths are the stand-in's, through the normaliser's resample.
    for beat in job.timeline().beats:
        if beat.say and beat.line_seconds is not None:
            want = expected_line(beat.say)
            if abs(beat.line_seconds - want) > 0.01:
                failures.append(f"beat {beat.id}: line measures {beat.line_seconds:.3f}s, "
                                f"the stand-in wrote {want:.3f}s")

    job.edit([{"beat": lined[2]["id"], "say": POISON}])
    stub.calls.clear()
    res = job.voice()
    failed = res["voiced"]["failed"]
    if lined[2]["id"] not in failed:
        failures.append(f"a failed line was not named: {failed}")
    if any(b["voiced"] is False and b["id"] != lined[2]["id"] and b["say"]
           for b in res["beats"]):
        failures.append("one failed line stopped the others being voiced")
    job.edit([{"beat": lined[2]["id"], "say": "Back to a line that voices."}])
    job.voice()
    return failures


def check_fit(job: job_mod.Job) -> list[str]:
    failures: list[str] = []
    tl = job.timeline()
    locked_id = tl.beats[3].id
    for beat in tl.beats:
        if beat.line_seconds is None:
            continue
        want = expected_fit(beat.line_seconds)
        if abs(beat.duration - want) > 0.01:
            failures.append(f"beat {beat.id}: {beat.duration:.3f}s, fitted should be {want:.3f}s")

    # A locked beat keeps its length and is reported when its line outgrows it.
    job.set_lock(locked_id, False)
    job.edit([{"beat": locked_id, "seconds": 1.5}])
    job.set_lock(locked_id, True)
    res = job.voice()
    after = [b for b in job.doc["beats"] if b["id"] == locked_id][0]
    if abs((after["end"] - after["start"]) - 1.5) > 0.01:
        failures.append(f"voicing re-fitted locked beat {locked_id}")
    if not any(locked_id in n and "locked" in n for n in res["fit_notes"]):
        failures.append(f"a locked beat too short for its line was not reported: {res['fit_notes']}")
    if not any(i["kind"] == "voice" for i in
               next(b for b in res["beats"] if b["id"] == locked_id)["issues"]):
        failures.append("the linter did not flag the locked beat's spilling line")
    job.set_lock(locked_id, False)
    job.voice()
    issues = lint.check_timeline(job.timeline(), render_frames=False)
    voice_issues = [i for i in issues if i.kind in ("voice", "narration", "audio")]
    if voice_issues:
        failures.append(f"a fitted document still has voice issues: {[str(i) for i in voice_issues]}")
    return failures


def _onsets(track: np.ndarray, starts: list[float]) -> list[float]:
    """Where sound actually begins near each expected start, from the samples."""
    found = []
    for at in starts:
        lo = max(0, int((at - 0.2) * voice_mod.RATE))
        hi = int((at + 0.2) * voice_mod.RATE)
        window = np.abs(track[lo:hi].astype(np.int32))
        loud = np.nonzero(window > 200)[0]
        found.append((lo + int(loud[0])) / voice_mod.RATE if len(loud) else float("nan"))
    return found


def check_placement(job: job_mod.Job) -> list[str]:
    failures: list[str] = []
    tl = job.timeline()
    path = voice_mod.assemble(tl, OUT_DIR / "placement.wav")
    track = voice_mod._read(path)
    if abs(len(track) / voice_mod.RATE - tl.duration) > 1 / voice_mod.RATE * 2:
        failures.append(f"the voice track is {len(track) / voice_mod.RATE:.3f}s for a "
                        f"{tl.duration:.3f}s video")
    placed = expected_starts(tl)
    if len(placed) != len(voice_mod.placements(tl)):
        failures.append("the mix placed a different number of lines than are voiced")
    for (bid, at), got in zip(placed, _onsets(track, [a for _, a in placed])):
        if not abs(got - at) <= ONSET_TOLERANCE:
            failures.append(f"beat {bid}: line starts at {got:.4f}s, beat says {at:.4f}s")

    # Lengthen one beat after voicing. Every later line must move with its beat,
    # which is the whole reason lines are placed at render time.
    moved = tl.beats[1]
    delta = 0.8
    job.edit([{"beat": moved.id, "seconds": moved.duration + delta}])
    tl2 = job.timeline()
    track2 = voice_mod._read(voice_mod.assemble(tl2, OUT_DIR / "placement_moved.wav"))
    placed2 = expected_starts(tl2)
    for (bid, at), got in zip(placed2, _onsets(track2, [a for _, a in placed2])):
        if not abs(got - at) <= ONSET_TOLERANCE:
            failures.append(f"after a retime, beat {bid}'s line starts at {got:.4f}s, "
                            f"beat says {at:.4f}s")
    before = {b: a for b, a in placed}
    after = {b: a for b, a in placed2}
    later = [b.id for b in tl2.beats[2:] if b.id in before]
    if later and not all(abs(after[b] - before[b] - delta) < 0.01 for b in later):
        failures.append("lines after a lengthened beat did not move with it")
    job.voice()                                        # refit back
    return failures


def check_lint(job: job_mod.Job) -> list[str]:
    failures: list[str] = []
    base = job.doc
    mid, last = base["beats"][1]["id"], base["beats"][-1]["id"]

    def issues_for(doc):
        tl = timeline_mod.from_dict(doc, base_dir=job.dir)
        try:
            return lint.check_timeline(tl, render_frames=False)
        finally:
            tl.release()

    squeezed, _, _ = critique.apply(base, {"edits": [{"beat": mid, "seconds": 1.4},
                                                     {"beat": last, "seconds": 1.4}]})
    found = issues_for(squeezed)
    if not any(i.element == mid and i.kind == "voice" and i.severity == "warning"
               and "into the next beat" in i.message for i in found):
        failures.append("a line spilling into the next beat is not a warning")
    if not any(i.element == last and i.kind == "voice" and i.severity == "error"
               for i in found):
        failures.append("a line running off the end of the video is not an error")

    unvoiced, _, _ = critique.apply(base, {"edits": [{"beat": mid, "say": "Never voiced yet."}]})
    if not any(i.element == mid and "not been voiced" in i.message for i in issues_for(unvoiced)):
        failures.append("an unvoiced line is not reported")

    both = json.loads(json.dumps(base))
    tone = cast_demo._tone("upload.wav", 5.0)
    shutil.copy(tone, job.dir / "upload.wav")
    both["audio"] = {"narration": "upload.wav"}
    if not any(i.kind == "narration" for i in issues_for(both)):
        failures.append("an uploaded narration competing with the lines is not reported")
    return failures


def check_render(job: job_mod.Job) -> tuple[list[str], dict]:
    failures: list[str] = []
    result = job.preview()
    final = Path(result["final_path"])
    probe = subprocess.run([FFMPEG_EXE, "-hide_banner", "-i", str(final)],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace").stderr
    if "Audio:" not in probe:
        failures.append("a narrated preview has no audio stream")
    voice_file = job.dir / f"{preview.PREVIEW.mixed_stem}_voice.wav"
    if not voice_file.exists():
        failures.append(f"the preview's voice track is not under the preview's name: {voice_file.name}")
    if (job.dir / f"{preview.FINAL.mixed_stem}_voice.wav").exists():
        failures.append("a preview wrote the final render's voice track")
    length = voice_mod.seconds(voice_file) if voice_file.exists() else None
    if length is None or abs(length - job.timeline().duration) > 0.01:
        failures.append(f"voice track is {length}s for a {job.timeline().duration:.3f}s video")
    return failures, {"url": result["url"], "file": result["final_path"]}


def check_reroll(job: job_mod.Job, stub: Stub) -> list[str]:
    failures: list[str] = []
    stub.calls.clear()
    job.reroll()
    if stub.calls:
        failures.append(f"a reroll called the voice {len(stub.calls)} time(s)")
    tl = job.timeline()
    for beat in tl.beats:
        if beat.line_seconds and abs(beat.duration - expected_fit(beat.line_seconds)) > 0.01:
            failures.append(f"after a reroll beat {beat.id} is no longer fitted to its line")
    return failures


def check_brief() -> list[str]:
    failures: list[str] = []
    fmt = formats.load(FORMAT)
    reply = {r.id: {**format_demo._block(r.templates[0], 0), "say": f"Spoken line for {r.id}."}
             for r in fmt.roles}
    seen = {}
    real = author._ask
    author._ask = lambda messages, *a, **k: (seen.setdefault("system", messages[0]["content"]),
                                             json.dumps(reply))[1]
    try:
        sheet_out, _ = author.write_brief("storage tins", fmt, narrate=True)
        with_rules = seen.pop("system")
        author.write_brief("storage tins", fmt)
        without = seen.pop("system")
    finally:
        author._ask = real
    if author._SAY_RULES[1] not in with_rules:
        failures.append("a narrated brief did not ask for lines")
    if author._SAY_RULES[1] in without:
        failures.append("a brief without narration asked for lines")
    hook = sheet_out["copy"].get("hook")
    hook = hook[0] if isinstance(hook, list) else hook
    if not hook or hook.get("say") != "Spoken line for hook.":
        failures.append(f"the brief writer dropped the line: {hook!r}")
    return failures


def check_live() -> list[str]:
    """One real Orpheus call. Only with --live; needs the key and the network."""
    voice_mod.SYNTH = voice_mod._orpheus
    out = OUT_DIR / "live.wav"
    out.unlink(missing_ok=True)
    try:
        voice_mod.synthesize("Northbound keeps your coffee fresh for two months.", "troy", out)
    except voice_mod.VoiceError as exc:
        return [f"live voice call failed: {exc}"]
    length = voice_mod.seconds(out)
    print(f"  live line: {length}s -> {out}")
    return [] if length and 1.0 < length < 10.0 else [f"live line measured {length}s"]


def main() -> int:
    ap = argparse.ArgumentParser(description="Narration gate (Phase 12)")
    ap.add_argument("--live", action="store_true", help="also make one real Orpheus call")
    ap.add_argument("--keep-kit", action="store_true", help="leave the kit and job on disk")
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stub = Stub()
    real_synth = voice_mod.SYNTH
    voice_mod.SYNTH = stub
    failures: list[str] = []
    build_kit()
    shutil.rmtree(OUTPUTS_DIR / JOB_ID, ignore_errors=True)
    job = None
    try:
        for name, check in (("document", check_document), ("cast", check_cast),
                            ("brief writer", check_brief)):
            got = check()
            failures += got
            print(f"{name}: {len(got)} failure(s)")

        job = job_mod.create(sheet(), job_id=JOB_ID)
        for name, check in (("edit", lambda: check_edit(job)),
                            ("voicing", lambda: check_voicing(job, stub)),
                            ("fit", lambda: check_fit(job)),
                            ("placement", lambda: check_placement(job)),
                            ("lint", lambda: check_lint(job)),
                            ("reroll", lambda: check_reroll(job, stub))):
            got = check()
            failures += got
            print(f"{name}: {len(got)} failure(s)")

        got, rendered = check_render(job)
        failures += got
        print(f"render: {len(got)} failure(s)  {rendered.get('file')}")
        for beat in job.timeline().beats:
            print(f"    {beat.start:6.2f}-{beat.end:6.2f}s {beat.id:10s} "
                  f"line={beat.line_seconds or 0:5.2f}s  {beat.say[:48]}")

        if args.live:
            got = check_live()
            failures += got
            print(f"live: {len(got)} failure(s)")
    finally:
        voice_mod.SYNTH = real_synth
        if job is not None and job._timeline is not None:
            job._timeline.release()
        if not args.keep_kit:
            shutil.rmtree(kit_mod.BRANDS_DIR / KIT_SLUG, ignore_errors=True)
            shutil.rmtree(OUTPUTS_DIR / JOB_ID, ignore_errors=True)

    if failures:
        print(f"\nFAIL: {len(failures)} problem(s)")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("\nPASS: every line voiced once, fitted to its beat, and placed where its beat is")
    return 0


if __name__ == "__main__":
    sys.exit(main())
