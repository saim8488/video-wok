"""
Manim environment verification — the Manim half of check_setup.py.

Run from the backend directory with the project env's Python:
    ..\\.venv\\python.exe scripts/manim_probe.py          # checks + a real smoke render
    ..\\.venv\\python.exe scripts/manim_probe.py --quick  # checks only, no render

Exits non-zero if any check fails. A missing LaTeX toolchain is a WARN, not a
FAIL: text/plot/diagram scenes render fine without it, only MathTex and Tex do not.
"""
import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BACKEND_DIR = Path(__file__).parent.parent
sys.path.insert(0, str(BACKEND_DIR))

PASS = "  [PASS]"
FAIL = "  [FAIL]"
WARN = "  [WARN]"
SKIP = "  [SKIP]"

results = {"pass": 0, "fail": 0, "warn": 0}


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


# ── 1. Install ───────────────────────────────────────────────────────────────

def check_install():
    section("Manim install")
    from services import manim_service

    avail = manim_service.availability()
    if not report(avail["available"], "manim installed", avail["version"] or avail["reason"]):
        return False

    # The render backends. pycairo draws the frames, manimpango lays out every
    # Text/MarkupText, av muxes the mp4 (manim 0.20 has no ffmpeg subprocess).
    for mod, why in [("cairo", "frame rasteriser"),
                     ("manimpango", "text layout"),
                     ("av", "mp4 writer")]:
        try:
            m = __import__(mod)
            ver = getattr(m, "__version__", "")
            report(True, f"import {mod}", f"{ver} ({why})" if ver else why)
        except ImportError as e:
            report(False, f"import {mod}", str(e))
    return True


def check_no_regression():
    """Manim drags in numpy/pillow/scipy peers — this env's numpy history is
    delicate enough (see CLAUDE.md) that a silent downgrade must be caught here."""
    section("Dependency regression")
    expected = {"numpy": 2, "scipy": 1}
    for pkg, min_major in expected.items():
        try:
            mod = __import__(pkg)
            major = int(mod.__version__.split(".")[0])
            report(major >= min_major, f"{pkg} {mod.__version__}",
                   f"expected major >= {min_major}")
        except Exception as e:
            report(False, f"import {pkg}", repr(e))


# ── 2. Fonts & LaTeX ─────────────────────────────────────────────────────────

def check_fonts():
    section("Fonts (Pango)")
    try:
        import manimpango
        fonts = manimpango.list_fonts()
        report(len(fonts) > 0, f"{len(fonts)} system fonts visible to Pango")
        # The caption font is burned in by libass downstream, but templates that
        # want to match it need Pango to see it too.
        from config import CAPTION_FONT
        report(CAPTION_FONT in fonts, f"caption font '{CAPTION_FONT}' available to Manim",
               "templates cannot match the caption typeface" if CAPTION_FONT not in fonts else "",
               warn_only=True)
    except Exception as e:
        report(False, "manimpango font enumeration", repr(e))


def check_latex():
    """Returns True when the full Tex path is usable."""
    section("LaTeX (MathTex / Tex only)")
    from services import manim_service
    avail = manim_service.availability()

    latex_exe = shutil.which("latex") or shutil.which("pdflatex")
    report(bool(latex_exe), "latex on PATH",
           latex_exe or "install MiKTeX (miktex.org) - MathTex/Tex unavailable without it",
           warn_only=True)
    dvisvgm = shutil.which("dvisvgm")
    report(bool(dvisvgm), "dvisvgm on PATH",
           dvisvgm or "ships with MiKTeX; Manim converts dvi->svg with it",
           warn_only=True)
    return bool(avail["latex"] and avail["dvisvgm"])


# ── 3. Geometry contract ─────────────────────────────────────────────────────

def check_geometry():
    """
    Manim's world units do not follow the pixel dimensions, so the vertical
    config is a contract that has to be asserted, not assumed. A wrong ratio
    here renders anamorphic video that still passes a dimensions check.
    """
    section("9:16 geometry")
    code = (
        "import sys; sys.path.insert(0, r'%s')\n"
        "import vertical as V\n"
        "from manim import config\n"
        "print(V.FRAME_WIDTH, V.FRAME_HEIGHT, config.frame_width, config.frame_height)\n"
        % (BACKEND_DIR / "manim_scenes")
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         encoding="utf-8", errors="replace")
    if not report(out.returncode == 0, "manim_scenes/vertical.py imports",
                  (out.stderr or "")[-300:]):
        return
    fw, fh, cfw, cfh = (float(x) for x in out.stdout.split())
    report(abs(fw - cfw) < 1e-6 and abs(fh - cfh) < 1e-6,
           "vertical.py applies its geometry to manim config",
           f"frame {cfw:.3f} x {cfh:.3f}")
    ratio = fw / fh
    report(abs(ratio - 9 / 16) < 1e-4, "world-unit aspect is 9:16",
           f"{ratio:.5f} vs {9/16:.5f}")


def check_catalog():
    """
    beat_service's catalog and the actual Scene classes must list the same names.

    They are deliberately separate — beat_service is imported by the router and
    the LLM layer, which have no business importing manim — so nothing but this
    check stops them drifting. Drift means offering the model a template that
    does not exist, and every beat using it degrades to a text card.
    """
    section("Template catalog")
    from services import beat_service

    code = (
        "import sys; sys.path.insert(0, r'%s')\n"
        "import templates\n"
        "print(' '.join(sorted(templates.TEMPLATES)))\n"
        % (BACKEND_DIR / "manim_scenes")
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         encoding="utf-8", errors="replace")
    if not report(out.returncode == 0, "manim_scenes/templates.py imports",
                  (out.stderr or "")[-400:]):
        return

    rendered = set(out.stdout.split())
    # The fallback is intentionally NOT in the catalog — filler must never be
    # something the model can choose — so it is added here for the comparison.
    catalogued = set(beat_service.TEMPLATE_CATALOG) | {beat_service.FALLBACK_TEMPLATE}
    report(rendered == catalogued,
           f"{len(beat_service.TEMPLATE_CATALOG)} offerable templates + "
           f"{beat_service.FALLBACK_TEMPLATE}, matching the scene classes",
           f"only in templates.py: {sorted(rendered - catalogued)}; "
           f"only in beat_service: {sorted(catalogued - rendered)}")

    # A prose template must not creep back in: it is the one thing that cannot
    # coexist with burned-in captions.
    banned = {"TitleBeat", "StatementBeat", "TextBeat"} & rendered
    report(not banned, "no text-only template exists",
           f"{sorted(banned)} would duplicate the captions")


# ── 4. Real renders ──────────────────────────────────────────────────────────

def check_render(scene_name: str, label: str, expect_fail_hint: str = ""):
    from config import VIDEO_WIDTH, VIDEO_HEIGHT
    from services import manim_service

    scene_file = BACKEND_DIR / "manim_scenes" / "smoke.py"
    with tempfile.TemporaryDirectory(prefix="fuse_manim_probe_") as tmp:
        try:
            result = manim_service.render_file(
                scene_file, scene_name, tmp,
                width=VIDEO_WIDTH, height=VIDEO_HEIGHT,
                fps=manim_service.RENDER_FPS, timeout=600,
            )
        except RuntimeError as e:
            report(False, label, f"{str(e)[-600:]}{expect_fail_hint}")
            return

        meta = manim_service.probe_video(result["path"])
        report(True, f"{label} rendered in {result['seconds']}s",
               f"{meta['duration']}s of video, {meta['frames']} frames")
        # Dimensions and fps are the contract the compose step depends on.
        report(meta["width"] == VIDEO_WIDTH and meta["height"] == VIDEO_HEIGHT,
               f"{label} output is {VIDEO_WIDTH}x{VIDEO_HEIGHT}",
               f"got {meta['width']}x{meta['height']}")
        report(abs(meta["fps"] - manim_service.RENDER_FPS) < 0.01,
               f"{label} output is {manim_service.RENDER_FPS}fps", f"got {meta['fps']}")
        print(f"        render speed: {meta['duration'] / max(result['seconds'], 0.01):.2f}x realtime")


def run_renders(latex_ok: bool):
    section("Smoke render - no LaTeX (text, shapes, axes)")
    check_render("SmokeText", "SmokeText")

    section("Smoke render - LaTeX (MathTex)")
    if not latex_ok:
        print(f"{SKIP} SmokeMath - no LaTeX toolchain; install MiKTeX and re-run")
    else:
        check_render("SmokeMath", "SmokeMath",
                     expect_fail_hint="\n        (MiKTeX installs packages on first use - "
                                      "if this is the first MathTex render, allow it and retry)")


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true",
                        help="skip the real renders (checks only)")
    args = parser.parse_args()

    print("Fuse Manim verification")
    print("=" * 66)

    if not check_install():
        print("\nmanim is not installed - nothing else to check.")
        sys.exit(1)
    check_no_regression()
    check_fonts()
    latex_ok = check_latex()
    check_geometry()
    check_catalog()
    if not args.quick:
        run_renders(latex_ok)

    print("\n" + "=" * 66)
    print(f"  {results['pass']} passed, {results['fail']} failed, {results['warn']} warnings")
    if args.quick:
        print("  Run without --quick to do a real render.")
    sys.exit(1 if results["fail"] else 0)


if __name__ == "__main__":
    main()
