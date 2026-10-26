"""
End-to-end check of the Manim background: script -> beats -> render -> background.mp4.

    ..\\.venv\\python.exe scripts/manim_beats_check.py           # canned specs, preview size
    ..\\.venv\\python.exe scripts/manim_beats_check.py --llm     # let Groq choose the visuals
    ..\\.venv\\python.exe scripts/manim_beats_check.py --full    # render at 1080x1920

Word timings are SYNTHESISED here rather than taken from a real job, so the
assembly path can be exercised without spending a TTS run and a WhisperX pass on
every iteration. That is the point of the fixture: the parts under test are the
beat splitting, the duration conforming, the concat and the verification — none
of which care whether the timings came from WhisperX or from arithmetic.

The check that matters most is the last one. A background whose first beat
expanded over the whole video passes duration, resolution and single-frame
checks cleanly (this happened once already, recorded in SYSTEM.md), and only
comparing frames sampled from the middle of each beat catches it.
"""
import argparse
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).parent.parent
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(Path(__file__).parent))

PASS = "  [PASS]"
FAIL = "  [FAIL]"
WARN = "  [WARN]"
results = {"pass": 0, "fail": 0, "warn": 0}

FIXTURE_JOB = "_check_beats"

# A real explainer script in the target style: one idea, built in order, landing
# inside the script. Digits are spelled out the way the pipeline's own scripts
# are, so beat splitting sees what it would really see.
FIXTURE_SCRIPT = (
    "Add up one half, one third, one quarter, and keep going forever. "
    "You might expect that sum to settle somewhere. "
    "It does not. It grows without limit. "
    "The trick is to group the terms into blocks that each add up to at least one half. "
    "There are infinitely many such blocks, so the total runs away. "
    "It climbs impossibly slowly, but it never stops climbing."
)

# One canned spec per template family, cycled to match however many beats the
# splitter produces. Includes a MathTex beat so the LaTeX path is exercised
# inside the real assembly, not just in the probe.
CANNED = [
    {"template": "TitleBeat", "title": "The harmonic series",
     "subtitle": "a sum that never settles"},
    {"template": "FormulaBeat", "title": "The sum",
     "formula": r"\sum_{n=1}^{\infty} \frac{1}{n}", "caption": "one over every whole number"},
    {"template": "PlotBeat", "title": "Growing, slowly",
     "expression": "log(x + 1)", "x_range": [0, 12], "label": r"\approx \ln n"},
    {"template": "DiagramBeat", "title": "Grouping the terms",
     "nodes": ["1/2", "1/3 + 1/4", "1/5 ... 1/8", "each at least 1/2"]},
    {"template": "StatementBeat",
     "lines": ["Infinitely many blocks,", "each worth at least a half."]},
    {"template": "TitleBeat", "title": "It never stops", "subtitle": "it only slows down"},
]


def report(ok, label, detail="", warn_only=False):
    if ok:
        results["pass"] += 1
        print(f"{PASS} {label}" + (f" - {detail}" if detail else ""))
    elif warn_only:
        results["warn"] += 1
        print(f"{WARN} {label}" + (f" - {detail}" if detail else ""))
    else:
        results["fail"] += 1
        print(f"{FAIL} {label}" + (f" - {detail}" if detail else ""))
    return ok


def section(title):
    print(f"\n=== {title} " + "=" * max(0, 60 - len(title)))


def synth_words(script: str, wpm: float = 120.0) -> tuple[list[dict], float]:
    """
    Word timings shaped like WhisperX's output: uppercase tokens, start/end.

    Constant pace with a small pause after sentence-ending punctuation — enough
    structure for the beat splitter to behave as it would on real alignment.
    """
    per_word = 60.0 / wpm
    words, t = [], 0.0
    for token in script.split():
        end = t + per_word
        words.append({"word": token.upper(), "start": round(t, 3), "end": round(end, 3)})
        t = end + (0.25 if token[-1] in ".!?" else 0.0)
    return words, round(t, 3)


def check_beats(beats, duration, tail=1.5):
    section("Beat timeline")
    report(len(beats) >= 2, f"{len(beats)} beats from the script",
           "a one-beat video means the splitter collapsed everything")

    ok_start = abs(beats[0]["start"]) < 1e-6
    report(ok_start, "first beat starts at 0.0", f'got {beats[0]["start"]}')

    expected_end = round(duration + tail, 3)
    report(abs(beats[-1]["end"] - expected_end) < 0.01,
           f"last beat ends at duration + {tail}s",
           f'got {beats[-1]["end"]}, expected {expected_end}')

    gaps = [
        (a["index"], b["index"], round(b["start"] - a["end"], 3))
        for a, b in zip(beats, beats[1:]) if abs(b["start"] - a["end"]) > 1e-6
    ]
    report(not gaps, "beats are contiguous (no gaps or overlaps)",
           f"{len(gaps)} discontinuities: {gaps[:3]}")

    short = [b["index"] for b in beats if b["duration"] < 1.0]
    report(not short, "no beat is shorter than 1s", f"beats {short} are too short",
           warn_only=True)

    for b in beats:
        print(f"        beat {b['index']}: {b['start']:>6.2f} -> {b['end']:>6.2f}s "
              f"({b['duration']:>4.2f}s)  {b['text'][:52]}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--llm", action="store_true",
                        help="ask Groq for the visuals instead of using canned specs")
    parser.add_argument("--full", action="store_true",
                        help="render at 1080x1920 instead of the preview size")
    parser.add_argument("--keep", action="store_true",
                        help="leave the job dir in place afterwards")
    args = parser.parse_args()

    from config import OUTPUTS_DIR, VIDEO_HEIGHT, VIDEO_WIDTH
    from services import beat_service, manim_service
    from manim_preview import contact_sheet, extract_frames

    print("Fuse Manim beat-assembly check")
    print("=" * 66)

    avail = manim_service.availability()
    if not avail["available"]:
        print(f"manim unavailable: {avail['reason']}")
        sys.exit(1)
    if not avail["latex"]:
        print(f"{WARN} no LaTeX - formula beats will fall back to text cards")

    # ── Beats ────────────────────────────────────────────────────────────────
    words, duration = synth_words(FIXTURE_SCRIPT)
    beats = beat_service.build_beats(FIXTURE_SCRIPT, words, duration)
    check_beats(beats, duration)
    if results["fail"]:
        print("\nBeat timeline is wrong — not rendering.")
        sys.exit(1)

    # ── Specs ────────────────────────────────────────────────────────────────
    section("Visual specs")
    if args.llm:
        from services import groq_service
        specs = groq_service.generate_beat_specs(beats)
        chosen = [s.get("template") for s in specs]
        report(len(specs) == len(beats), "one spec per beat", f"got {len(specs)}")
        report(len(set(chosen)) > 1, "the model varied its templates",
               f"all beats got {chosen[0]}" if chosen else "", warn_only=True)
        print(f"        {chosen}")
    else:
        specs = []
        for beat in beats:
            spec = dict(CANNED[beat["index"] % len(CANNED)])
            specs.append(beat_service.validate_spec(spec, beat))
        report(True, f"{len(specs)} canned specs",
               ", ".join(s["template"] for s in specs))

    # ── Render ───────────────────────────────────────────────────────────────
    section("Render + assemble")
    w, h = ((VIDEO_WIDTH, VIDEO_HEIGHT) if args.full
            else (manim_service.PREVIEW_WIDTH, manim_service.PREVIEW_HEIGHT))
    import time
    t0 = time.time()
    try:
        result = manim_service.build_background(FIXTURE_JOB, beats, specs,
                                                width=w, height=h)
    except Exception as e:  # noqa: BLE001
        report(False, "build_background", repr(e)[-400:])
        sys.exit(1)
    elapsed = time.time() - t0

    background = Path(result["background_path"])
    meta = manim_service.probe_video(background)
    report(background.exists(), f"background.mp4 built in {elapsed:.1f}s",
           f"{background.stat().st_size / 1e6:.1f} MB")

    expected = round(duration + 1.5, 3)
    report(abs(meta["duration"] - expected) < 0.2,
           "background covers the whole narration + tail",
           f'{meta["duration"]}s vs {expected}s expected')
    report(meta["width"] == w and meta["height"] == h,
           f"output is {w}x{h}", f'got {meta["width"]}x{meta["height"]}')
    report(abs(meta["fps"] - manim_service.RENDER_FPS) < 0.01,
           f"output is {manim_service.RENDER_FPS}fps", f'got {meta["fps"]}')

    # ── The check that actually catches things ───────────────────────────────
    section("Per-beat frame verification")
    problems = [p for p in result["warnings"] if "identical frame" in p or "static" in p]
    render_warnings = [p for p in result["warnings"] if p not in problems]
    report(not problems, "every beat is visible in its own span",
           "; ".join(problems)[:300])
    if render_warnings:
        for warning in render_warnings:
            report(False, "render fallback", warning, warn_only=True)

    signatures = [
        manim_service.frame_signature(
            background, b["start"] + b["duration"] * manim_service.SETTLED_FRACTION)
        for b in beats
    ]
    report(len(set(signatures)) == len(beats),
           f"{len(set(signatures))}/{len(beats)} beat midpoints are visually distinct",
           "identical frames mean a beat never reached the screen", warn_only=True)

    # A sheet of one frame per beat, so the run can be eyeballed as well as asserted.
    sheet_frames = []
    all_frames = extract_frames(background, min(len(beats) * 4, 24))
    fps = meta["fps"] or 30
    for beat in beats:
        target = (beat["start"] + beat["duration"] * manim_service.SETTLED_FRACTION) * fps
        best = min(all_frames, key=lambda f: abs(f[0] - target))
        sheet_frames.append(best)
    sheet = background.parent / "beats_sheet.png"
    contact_sheet(sheet_frames, fps, sheet, guides=True)
    print(f"\n  background: {background}")
    print(f"  sheet:      {sheet}")

    if not args.keep:
        print(f"  (job dir kept at {OUTPUTS_DIR / FIXTURE_JOB})")

    print("\n" + "=" * 66)
    print(f"  {results['pass']} passed, {results['fail']} failed, {results['warn']} warnings")
    sys.exit(1 if results["fail"] else 0)


if __name__ == "__main__":
    main()
