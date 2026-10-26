"""Play the score: a whole timeline out to one MP4.

The video is a **single continuous frame stream**. There is no per-beat MP4 and
no concat step — for every frame the composer works out which beat owns it,
renders that beat at its own local time, and if the frame falls in a transition
window renders the neighbour too and mixes them. One generator, one encode.

That falls out of authoring transitions in Pillow (see `transitions.py` for why
`xfade` was rejected) and it buys three things worth having: the total duration
is exactly the last beat's end time and cannot drift, any frame in the video can
be produced on its own for a preview or a contact sheet, and a wrong frame can be
saved as a PNG rather than reasoned about through an intermediate file.

**Audio is a second pass with `-c:v copy`.** It could go into the first pass as
another input, and that would save a few seconds. It is separate on purpose:
`video.mp4` and `final.mp4` both land in the job folder, so a mix problem is
diagnosed by playing the silent video rather than by re-rendering every frame,
and the ffmpeg command that failed is short enough to read. Same convention as
every other step in this repo — each artifact independently re-runnable.

Progress goes out through a callback rather than `progress_service`: the brand
lane deliberately shares nothing with Studio but `config`, so wiring the progress
bus is the router's job, not this module's.
"""
from __future__ import annotations

import bisect
import dataclasses
import re
import subprocess
import tempfile
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator

from PIL import Image

from config import FFMPEG_EXE
from brand import render
from brand.canvas import Canvas
from brand.timeline import BED_GAIN_DB, DUCKED_BED_GAIN_DB, Audio, Timeline

Progress = Callable[[str, float, str], None]


@dataclass(frozen=True)
class Cut:
    """A boundary between two beats and the window its transition occupies.

    The window is centred on the boundary: half is taken from the end of the
    outgoing beat and half from the start of the incoming one, which is the
    conventional editorial model and keeps beat times authoritative.

    One consequence is worth stating because it looks like a bug and is not: for
    the first half of the window the incoming beat is asked for a *negative*
    local time. `BeatTemplate.frame` clamps at zero, so it renders its opening
    pose and holds it until the cut passes. That is right for a whip or a push —
    the incoming shot should be sitting still as it slides in — and for a
    dissolve it means the incoming action starts as the mix completes, which is
    also how a dissolve normally cuts.
    """

    index: int          # the outgoing beat's index
    at: float           # boundary time in seconds
    start: float        # window start
    end: float          # window end

    @property
    def length(self) -> float:
        return self.end - self.start

    def progress(self, t: float) -> float:
        return 0.0 if self.length <= 0 else (t - self.start) / self.length


def cuts(tl: Timeline) -> list[Cut]:
    """Every non-cut boundary in the timeline, with its window resolved.

    A window is clamped so it can never eat past the far edge of either
    neighbouring beat. Without that a 0.44s dip either side of a 0.3s beat would
    reach into the beat beyond it, and the composer would need three beats mixed
    at once to be correct — for a transition length nobody chose.
    """
    out: list[Cut] = []
    for i, beat in enumerate(tl.beats[:-1]):
        transition = beat.transition
        if transition.is_cut:
            continue
        nxt = tl.beats[i + 1]
        half = transition.seconds / 2
        half = min(half, beat.duration / 2, nxt.duration / 2)
        if half <= 0:
            continue
        out.append(Cut(i, beat.end, beat.end - half, beat.end + half))
    return out


def _beat_index(starts: list[float], t: float) -> int:
    """Which beat owns time `t`. Binary search — this runs once per frame."""
    return max(0, bisect.bisect_right(starts, t) - 1)


def frame_at(tl: Timeline, t: float, canvas: Canvas | None = None) -> Image.Image:
    """The composed frame at `t` seconds, transitions included.

    Public because every preview surface in the plan needs exactly this: a beat
    thumbnail, a scrub position, a contact sheet, the linter's frame hashes.
    """
    c = canvas or tl.canvas
    instances = tl.instances(c)
    starts = [b.start for b in tl.beats]
    index = _beat_index(starts, t)

    for cut in cuts(tl):
        if cut.start <= t < cut.end:
            a = instances[cut.index].frame(t - tl.beats[cut.index].start)
            b = instances[cut.index + 1].frame(t - tl.beats[cut.index + 1].start)
            return tl.beats[cut.index].transition.apply(a, b, cut.progress(t))

    return instances[index].frame(t - tl.beats[index].start)


def frames(tl: Timeline, canvas: Canvas | None = None,
           on_frame: Callable[[int, int], None] | None = None) -> Iterator[Image.Image]:
    """Every frame of the timeline, in order.

    Time comes from the frame index and the canvas fps, never from accumulating
    per-beat durations — so a rounding error cannot creep along the timeline and
    the same document renders identically at 30fps, at 60fps and at preview size.

    The cut list and the beat starts are resolved once here rather than per frame
    inside `frame_at`; over a 30-second video that is a few thousand list builds
    saved for no loss of clarity.
    """
    c = canvas or tl.canvas
    instances = tl.instances(c)
    starts = [b.start for b in tl.beats]
    window = cuts(tl)
    total = max(1, round(tl.duration * c.fps))

    for i in range(total):
        t = i / c.fps
        hit = next((cut for cut in window if cut.start <= t < cut.end), None)
        if hit is not None:
            a = instances[hit.index].frame(t - tl.beats[hit.index].start)
            b = instances[hit.index + 1].frame(t - tl.beats[hit.index + 1].start)
            yield tl.beats[hit.index].transition.apply(a, b, hit.progress(t))
        else:
            index = _beat_index(starts, t)
            yield instances[index].frame(t - tl.beats[index].start)
        if on_frame:
            on_frame(i + 1, total)


# ── Audio ───────────────────────────────────────────────────────────────────

def probe_duration(path: Path) -> float | None:
    """Length of an audio file in seconds, or None if it cannot be read.

    WAV goes through the stdlib, which is exact and costs no subprocess. Anything
    else is parsed out of ffmpeg's stderr, because there is no ffprobe in this
    environment — `preset_service._probe_duration` solves the same problem the
    same way on the Studio side.
    """
    if path.suffix.lower() == ".wav":
        try:
            with wave.open(str(path), "rb") as wav:
                return round(wav.getnframes() / float(wav.getframerate()), 3)
        except Exception:
            pass   # a WAV extension over some other container; fall through

    result = subprocess.run([FFMPEG_EXE, "-hide_banner", "-i", str(path)],
                            capture_output=True, text=True,
                            encoding="utf-8", errors="replace")
    match = re.search(r"Duration:\s*(\d+):(\d\d):(\d\d(?:\.\d+)?)", result.stderr or "")
    if not match:
        return None
    h, m, s = int(match.group(1)), int(match.group(2)), float(match.group(3))
    return round(h * 3600 + m * 60 + s, 3)


def _audio_graph(audio: Audio) -> tuple[list[str], list[str]]:
    """ffmpeg input and mapping arguments for the mix.

    Levels are constants from `timeline`, not document fields. Three shapes:
    narration alone is a straight copy; a bed alone is attenuated; both together
    are mixed, and if `duck` is set the narration side-chains a compressor on the
    bed so the voice pushes the music down instead of fighting it.

    `amix` is given `normalize=0`. Left on, it divides every input by the number
    of inputs, so adding a bed at -20dB would quietly drop the narration 6dB and
    the fix looks like a TTS problem.
    """
    inputs: list[str] = []
    if audio.narration:
        inputs += ["-i", str(audio.narration)]
    if audio.bed:
        # The bed loops to cover the video; a 12-second track under a 30-second
        # video should not leave 18 seconds of silence.
        inputs += ["-stream_loop", "-1", "-i", str(audio.bed)]

    narration_idx = 1 if audio.narration else None
    bed_idx = (2 if audio.narration else 1) if audio.bed else None

    if narration_idx and not bed_idx:
        return inputs, ["-map", "0:v", "-map", f"{narration_idx}:a"]

    if bed_idx and not narration_idx:
        graph = f"[{bed_idx}:a]volume={BED_GAIN_DB}dB[aout]"
        return inputs, ["-filter_complex", graph, "-map", "0:v", "-map", "[aout]"]

    if audio.duck:
        graph = (
            f"[{narration_idx}:a]asplit=2[voice][key];"
            f"[{bed_idx}:a]volume={DUCKED_BED_GAIN_DB}dB[bed];"
            f"[bed][key]sidechaincompress="
            f"threshold=0.03:ratio=8:attack=20:release=350[ducked];"
            f"[voice][ducked]amix=inputs=2:normalize=0:dropout_transition=0[aout]"
        )
    else:
        graph = (
            f"[{bed_idx}:a]volume={BED_GAIN_DB}dB[bed];"
            f"[{narration_idx}:a][bed]amix=inputs=2:normalize=0:dropout_transition=0[aout]"
        )
    return inputs, ["-filter_complex", graph, "-map", "0:v", "-map", "[aout]"]


def narrated(tl: Timeline, voice_path: Path) -> Audio:
    """The mix this render should use: the document's audio, plus its beat lines.

    The lines are laid down **here**, against each beat's start as the document
    stands at the moment of rendering — see `voice.py` for why they are never
    baked into a file at voicing time. The track is written beside the render
    under the profile's own stem, so a preview's narration cannot land on the
    final's, for the same reason the video files cannot.

    A narration file the document names outright wins over the lines. Both at
    once is two voices talking over each other, and the linter reports it; the
    one somebody uploaded on purpose is the one to keep.
    """
    if tl.audio.narration is not None:
        return tl.audio
    from brand import voice as voice_mod

    track = voice_mod.assemble(tl, voice_path)
    if track is None:
        return tl.audio
    return dataclasses.replace(tl.audio, narration=track)


def mux_audio(video: Path, audio: Audio, out_path: Path, duration: float) -> Path:
    """Attach the mix to a finished silent video. Stream-copies the video.

    `-t duration` is the video's length, not the audio's: the timeline decides how
    long the video is, and narration that runs past the last beat is trimmed
    rather than extending the video past its final frame. The linter warns about
    that mismatch before this point, which is where it should be caught.
    """
    if audio.empty:
        return video

    inputs, mapping = _audio_graph(audio)
    cmd = [FFMPEG_EXE, "-y", "-i", str(video), *inputs, *mapping,
           "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
           "-t", f"{duration:.3f}", "-movflags", "+faststart", str(out_path)]

    with tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as errf:
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=errf)
        proc.wait()
        if proc.returncode != 0:
            errf.seek(0)
            raise RuntimeError(f"FFmpeg error muxing audio:\n{errf.read()[-3000:]}")
    return out_path


# ── Rendering ───────────────────────────────────────────────────────────────

def render_timeline(
    tl: Timeline,
    out_dir: Path,
    *,
    canvas: Canvas | None = None,
    crf: int = 18,
    preset: str = "medium",
    stem: str = "video",
    mixed_stem: str = "final",
    on_progress: Progress | None = None,
) -> dict:
    """Render a timeline to `out_dir`, returning the artifacts it produced.

    Everything lands in one folder — `video.mp4` silent, `final.mp4` mixed — so
    each step stays independently re-runnable, the same as every Studio job.

    The two names are arguments rather than constants because a preview pass
    renders the same document through this same function and must not land on
    the final render's files. `preview.Profile` carries the pair, so a caller
    never picks one without the other: a preview that wrote the silent file to
    `preview.mp4` and the mixed one to `final.mp4` would destroy the finished
    render every time somebody asked to check the pacing.
    """
    c = canvas or tl.canvas
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    video = out_dir / f"{stem}.mp4"
    final = out_dir / f"{mixed_stem}.mp4"

    def report(pct: float, message: str, stage: str = "render") -> None:
        if on_progress:
            on_progress(stage, pct, message)

    report(0.0, f"Rendering {len(tl.beats)} beats at {c.width}x{c.height}")

    # A real percentage, not an estimate. The frame count is known exactly before
    # the first frame is drawn, which is the one thing this pipeline can report
    # honestly where the Studio stages cannot.
    total = max(1, round(tl.duration * c.fps))
    render.encode(
        frames(tl, c, on_frame=lambda i, n: report(i / n * 100, f"Frame {i}/{n}")),
        c, video, crf=crf, preset=preset,
    )

    result = {
        "video_path": str(video),
        "duration": round(tl.duration, 3),
        "frames": total,
        "ratio": c.name,
        "size": [c.width, c.height],
        "fps": c.fps,
    }

    audio = narrated(tl, out_dir / f"{mixed_stem}_voice.wav")
    if not audio.empty:
        report(100.0, "Mixing audio", "audio")
        mux_audio(video, audio, final, tl.duration)
        result["final_path"] = str(final)
    else:
        result["final_path"] = str(video)

    # The file name rather than a caller re-deriving it from the path. The router
    # used to test whether the path ended in "final.mp4" to build the URL, which
    # stopped being a safe question the moment the stems became arguments.
    result["file"] = Path(result["final_path"]).name
    result["size_mb"] = round(Path(result["final_path"]).stat().st_size / (1024 * 1024), 2)
    return result


def stills(tl: Timeline, count: int = 6, canvas: Canvas | None = None) -> list[tuple[float, Image.Image]]:
    """Evenly spaced frames across the whole video, for a critique pass.

    Six keyframes at preview size is what BRANDS.md's critique pass shows a
    model: enough to judge structure and pacing, cheap enough to be worth doing
    before a full render rather than after one.
    """
    c = canvas or tl.canvas.preview()
    span = tl.duration
    return [(t, frame_at(tl, t, c))
            for t in (span * (i + 0.5) / count for i in range(max(1, count)))]


def beat_stills(tl: Timeline, canvas: Canvas | None = None,
                at: float = 0.9) -> list[tuple[str, Image.Image]]:
    """One frame per beat, sampled `at` through it — the identity of each beat.

    Late in the beat rather than at its middle: staggered elements have all
    arrived by then, so the frame shows the beat's finished composition, which is
    what both a thumbnail and the duplicate-beat check need to look at.
    """
    c = canvas or tl.canvas.preview()
    instances = tl.instances(c)
    return [(beat.id, instances[i].frame(beat.duration * at))
            for i, beat in enumerate(tl.beats)]
