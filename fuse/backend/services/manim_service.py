"""
Manim explainer scenes — render primitives shared by the pipeline and the harness.

WHY THIS DOESN'T TOUCH gpu_service: Manim renders on the CPU (cairo), so unlike
image_service it never contends for the 8GB card. It is the one stage that can
safely overlap a GPU stage instead of queueing behind it, and registering it as
a VRAM owner would be a lie.

WHY SUBPROCESS AND NOT IN-PROCESS: Manim's config is process-global (see
manim_scenes/vertical.py), it installs its own logging, and Phase 3's
LLM-written scenes need a hard timeout and a bounded blast radius. Rendering
out-of-process costs ~1s of interpreter startup per scene, which is noise next
to the render itself, and buys determinism between jobs.

NO FOURTH FFMPEG: manim 0.20 writes video through PyAV in-process — it dropped
the ffmpeg subprocess in 0.19. This stage adds nothing to the three-binary
situation in SYSTEM.md. The conforming/concat pass afterwards still goes through
config.FFMPEG_EXE like every other stage.
"""
import hashlib
import os
import subprocess
import sys
import time
from pathlib import Path

from config import BASE_DIR, FFMPEG_EXE, OUTPUTS_DIR, VIDEO_WIDTH, VIDEO_HEIGHT

SCENES_DIR = BASE_DIR / "manim_scenes"
TEMPLATES_FILE = SCENES_DIR / "templates.py"

# Every other stage renders at 30fps (preset stitching, Ken Burns, compose).
# Manim's own default is 60 — matching 30 here avoids a resample in compose.
RENDER_FPS = 30

# Preview renders keep the 9:16 aspect exactly (world units are fixed in
# vertical.py, so coordinates are identical) at 1/16th the pixels.
PREVIEW_WIDTH, PREVIEW_HEIGHT = 270, 480

# Where in a beat to sample its representative frame — late enough that the
# animations have finished, early enough to be safely inside the span.
SETTLED_FRACTION = 0.75


def availability() -> dict:
    """
    What this machine can actually render, without importing manim.

    Returns {available, version, latex, dvisvgm, reason}. `latex` False means
    Text/MarkupText/Axes/code work but MathTex and Tex do not — a real
    limitation to surface in the UI rather than discover at render time.
    """
    import shutil
    from importlib.metadata import PackageNotFoundError, version

    try:
        ver = version("manim")
    except PackageNotFoundError:
        return {
            "available": False, "version": None, "latex": False, "dvisvgm": False,
            "reason": "manim is not installed — pip install manim",
        }

    latex = shutil.which("latex") or shutil.which("pdflatex")
    # Manim's Tex path is latex -> dvi -> dvisvgm -> svg; a TeX install without
    # dvisvgm on PATH fails at the last hop with a confusing error.
    dvisvgm = shutil.which("dvisvgm")

    return {
        "available": True,
        "version": ver,
        "latex": bool(latex),
        "dvisvgm": bool(dvisvgm),
        "reason": "" if latex and dvisvgm else
                  "No LaTeX toolchain — MathTex/Tex unavailable, text scenes still work",
    }


def probe_video(path) -> dict:
    """
    {width, height, fps, duration, frames} for a rendered file, via PyAV.

    There is no ffprobe in this environment (preset_service parses durations out
    of ffmpeg stderr for that reason), but PyAV is a hard dependency of manim, so
    the Manim path gets exact container metadata for free — which is what the
    duration and dimension contracts are asserted against.
    """
    import av

    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        if container.duration:
            duration = container.duration / av.time_base
        elif stream.duration and stream.time_base:
            duration = float(stream.duration * stream.time_base)
        else:
            duration = 0.0
        return {
            "width": stream.width,
            "height": stream.height,
            "fps": float(stream.average_rate) if stream.average_rate else 0.0,
            "duration": round(float(duration), 3),
            "frames": stream.frames,
        }


def render_file(
    scene_file,
    scene_name: str,
    media_dir,
    spec: dict | None = None,
    width: int = VIDEO_WIDTH,
    height: int = VIDEO_HEIGHT,
    fps: int = RENDER_FPS,
    timeout: int = 600,
    disable_caching: bool = True,
) -> dict:
    """
    Render one Scene to mp4. Returns {path, seconds, stderr}.

    Raises RuntimeError with manim's stderr on failure — the traceback is the
    input to Phase 3's repair loop, so it is preserved verbatim rather than
    summarised.

    `disable_caching` defaults True: caching is keyed on mobject hashes, which
    is correct for hand-written scenes but silently reuses partial movies when a
    generated scene changes in ways the hash misses. Determinism beats the
    seconds it saves while iterating.
    """
    # Absolute, because the subprocess runs with cwd=media_dir (see below).
    scene_file = Path(scene_file).resolve()
    media_dir = Path(media_dir).resolve()
    media_dir.mkdir(parents=True, exist_ok=True)

    out_name = f"{scene_name}.mp4"
    cmd = [
        sys.executable, "-m", "manim", "render",
        str(scene_file), scene_name,
        "--media_dir", str(media_dir),
        "--output_file", out_name,
        "--format", "mp4",
        "--resolution", f"{width},{height}",
        "--fps", str(fps),
        "--progress_bar", "none",
        "-v", "WARNING",
    ]
    if disable_caching:
        cmd.append("--disable_caching")

    # Scene files import `vertical` by bare name. PYTHONPATH rather than cwd, so
    # generated scenes living in a job dir resolve it the same way as the
    # built-in templates do.
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        [str(SCENES_DIR)] + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else [])
    )
    env["PYTHONUTF8"] = "1"      # manim's log output is not cp1252-safe

    # Beat parameters travel as a JSON file, not argv: specs carry LaTeX full of
    # backslashes and quotes that a Windows command line mangles, and Manim owns
    # its own argument parser anyway.
    if spec is not None:
        import json
        spec_path = media_dir / f"{scene_name}.spec.json"
        spec_path.write_text(json.dumps(spec), encoding="utf-8")
        env["FUSE_BEAT_SPEC"] = str(spec_path)

    # cwd=media_dir is load-bearing, not cosmetic. MiKTeX's dvisvgm — which
    # Manim shells out to for every MathTex/Tex — dies with "Windows API error
    # 87: The parameter is incorrect" (exit -4, no stdout, no stderr) whenever
    # the .dvi it is converting sits on a DIFFERENT DRIVE from the process cwd.
    # Manim builds those paths itself and always passes them absolute, so the
    # only lever from out here is the working directory. Anchoring it to
    # media_dir puts cwd and the Tex/ subdir on the same drive by construction,
    # whether that is the project on E: or a temp dir on C:.
    t0 = time.time()
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8",
            errors="replace", env=env, timeout=timeout, cwd=str(media_dir),
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(
            f"Manim render of {scene_name} exceeded {timeout}s — "
            f"scene is probably stuck in an unbounded animation"
        )
    seconds = time.time() - t0

    if proc.returncode != 0:
        raise RuntimeError(
            f"Manim render of {scene_name} failed:\n{(proc.stderr or proc.stdout)[-4000:]}"
        )

    matches = sorted(media_dir.rglob(out_name), key=lambda p: p.stat().st_mtime)
    if not matches:
        raise RuntimeError(
            f"Manim reported success but no {out_name} landed under {media_dir}"
        )

    return {"path": matches[-1], "seconds": round(seconds, 2), "stderr": proc.stderr or ""}


# ── Assembly ─────────────────────────────────────────────────────────────────

def conform_segment(source: Path, target: Path, seconds: float) -> None:
    """
    Re-encode one beat to exactly `seconds`, padding or trimming as needed.

    A beat's length is decided by the narration, but a scene's length is decided
    by its animations and their clamped run_times, so the two never agree to the
    frame. Conforming in ffmpeg rather than trusting the scene's arithmetic makes
    the contract absolute: tpad clones the final frame to fill any shortfall, -t
    cuts any overrun, and the segment comes out the length the audio needs.
    """
    pad = max(0.0, seconds - probe_video(source)["duration"]) + 0.5
    subprocess.run(
        [
            FFMPEG_EXE, "-y",
            "-i", str(source),
            "-vf", f"tpad=stop_mode=clone:stop_duration={pad:.3f},fps={RENDER_FPS}",
            "-t", f"{seconds:.3f}",
            "-an",
            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            str(target),
        ],
        check=True, capture_output=True,
    )


def concat_segments(segments: list[Path], target: Path, work_dir: Path) -> None:
    """Join conformed segments. Stream copy — they share an encoder config."""
    listing = work_dir / "segments.txt"
    listing.write_text(
        "".join(f"file '{str(p).replace(chr(92), '/')}'\n" for p in segments),
        encoding="utf-8",
    )
    subprocess.run(
        [FFMPEG_EXE, "-y", "-f", "concat", "-safe", "0", "-i", str(listing),
         "-c", "copy", str(target)],
        check=True, capture_output=True,
    )


def frame_signature(video: Path, at_seconds: float) -> str:
    """Hash of one heavily downscaled frame — cheap identity for a moment."""
    proc = subprocess.run(
        [FFMPEG_EXE, "-v", "error", "-ss", f"{at_seconds:.3f}", "-i", str(video),
         "-frames:v", "1", "-vf", "scale=32:57", "-f", "rawvideo",
         "-pix_fmt", "gray", "-"],
        capture_output=True,
    )
    return hashlib.sha1(proc.stdout).hexdigest()[:12] if proc.stdout else ""


def verify_segments(background: Path, beats: list[dict]) -> list[str]:
    """
    Check that each beat actually occupies its span. Returns human-readable problems.

    This exists because of the zoompan bug recorded in SYSTEM.md: a background
    where the first segment expanded over the entire video passed duration,
    resolution and single-frame checks cleanly. The check that catches that class
    of failure is comparing frames sampled from the MIDDLE of each span — if two
    adjacent beats hash identically, one of them is not on screen.
    """
    problems = []
    signatures = []
    for beat in beats:
        # 75% through, not the midpoint: a beat's animations can legitimately
        # still be building at half way (a titled diagram on a 9s beat finishes
        # around 55%), and a half-drawn frame is both less distinctive and a
        # misleading thing to eyeball. By three quarters the beat has settled.
        at = beat["start"] + (beat["end"] - beat["start"]) * SETTLED_FRACTION
        signatures.append((beat["index"], frame_signature(background, at)))

    for (index, signature), (prev_index, prev_signature) in zip(signatures[1:], signatures):
        if signature and signature == prev_signature:
            problems.append(
                f"beats {prev_index} and {index} show an identical frame at their "
                f"midpoints — one of them never appears"
            )
    if signatures and len({s for _, s in signatures if s}) == 1 and len(signatures) > 1:
        problems.append("every beat midpoint is the same frame — the background is static")
    return problems


def build_background(job_id: str, beats: list[dict], specs: list[dict],
                     width: int = VIDEO_WIDTH, height: int = VIDEO_HEIGHT,
                     timeout_per_beat: int = 600) -> dict:
    """
    Full Manim background step: render each beat, conform it, concat, verify.

    Mirrors image_service.build_background()'s contract exactly — background.mp4
    at VIDEO_WIDTH x VIDEO_HEIGHT covering the beats' whole span — so the compose
    step cannot tell which background source produced it.

    Returns { background_path, background_url, beats, warnings }.
    """
    from services import beat_service, progress_service

    job_dir = OUTPUTS_DIR / job_id
    work_dir = job_dir / "manim"
    segments_dir = work_dir / "segments"
    segments_dir.mkdir(parents=True, exist_ok=True)
    background = job_dir / "background.mp4"

    segments: list[Path] = []
    warnings: list[str] = []
    total = len(beats)

    for beat, spec in zip(beats, specs):
        index = beat["index"]
        progress_service.report(
            job_id, "background", round(index / max(total, 1) * 85),
            f"Animating beat {index + 1} of {total}…",
        )

        scene_spec = {k: v for k, v in spec.items() if k != "template"}
        scene_spec["duration"] = beat["duration"]
        template = spec.get("template", "StatementBeat")

        # Each beat renders into its own media dir: Manim names the output after
        # the scene, so two beats using the same template would otherwise
        # overwrite each other and the video would repeat a visual.
        beat_media = work_dir / f"beat{index:02d}"
        try:
            result = render_file(TEMPLATES_FILE, template, beat_media,
                                 spec=scene_spec, width=width, height=height,
                                 timeout=timeout_per_beat)
        except RuntimeError as e:
            # A template that cannot render its spec must not sink the video.
            warnings.append(f"beat {index} ({template}) failed, used a text card")
            print(f"⚠ beat {index} {template} failed: {str(e)[-300:]}")
            fallback = beat_service.fallback_spec(beat)
            fallback["duration"] = beat["duration"]
            result = render_file(TEMPLATES_FILE, "StatementBeat",
                                 beat_media / "fallback", spec=fallback,
                                 width=width, height=height,
                                 timeout=timeout_per_beat)

        segment = segments_dir / f"beat{index:02d}.mp4"
        conform_segment(result["path"], segment, beat["duration"])
        segments.append(segment)

    progress_service.report(job_id, "background", 90, "Joining the beats…")
    concat_segments(segments, background, work_dir)

    progress_service.report(job_id, "background", 96, "Checking the timeline…")
    warnings.extend(verify_segments(background, beats))
    for problem in warnings:
        print(f"⚠ {problem}")

    progress_service.clear(job_id)
    meta = probe_video(background)
    return {
        "background_path": str(background),
        "background_url": f"/outputs/{job_id}/background.mp4",
        "beats": beats,
        "duration": meta["duration"],
        "warnings": warnings,
    }
