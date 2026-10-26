"""Decode a client's video so a beat can sit on moving footage.

Phase 6 named clips everywhere a person would look for them and still could not
draw one. This is the other half: the decoder the compositor asks for a frame.

**PyAV, in process, not a fourth ffmpeg.** The alternative was a rawvideo pipe
per beat, which would have meant a fourth binary in a repo that already
documents three, a pipe whose buffer is the deadlock `ffmpeg_service` learned
about the expensive way, and no random access — and random access is not
optional here. `frame_at(t)` is called by contact sheets, by the scrub still, by
the duplicate-beat hash and by every option tile, none of which start at zero.
Manim already writes its video through PyAV in this env, so nothing new lands on
disk; `av` is pinned in requirements anyway so this lane does not inherit a
decoder from the explainer lane by accident.

**A still is pre-scaled once and cropped per frame; a clip cannot be.** That
trick (`templates._backdrop_source`) is what took the renderer from 0.26x to
0.70x realtime, and it does not transfer — there is no single image to scale.
What replaces it is that a clip needs no overscan at all: the footage already
moves, so there is no pan to leave slack for, and the scaling can therefore be
done *in the decoder* at exactly the size the frame needs. libswscale does it in
C on the way out of the decode, and the only Pillow work left per frame is a
crop, which copies rather than resamples.

**Reads are sequential and the decoder assumes it.** A render walks time
forward, so the common call is "the next frame", which costs one decode. Going
backwards or skipping far ahead re-seeks to the nearest keyframe and decodes
forward, which is what a preview still or a contact sheet pays — once, not per
frame.

**Past the end of the clip the last frame freezes, and something reports it.**
The three candidate answers were loop, freeze and shed the beat. A loop is the
one this lane refuses on principle: it looks deliberate, so nobody ever finds
out the client's four-second plate was asked to cover six seconds. Shedding
throws away copy somebody wrote. A freeze is visible as a freeze, costs nothing
to render, and — because it is *predictable from the document* — is caught by
`lint.check_timeline` before anybody watches the render. The renderer is
therefore allowed to be dumb here on purpose: it holds the last frame, and the
checker is what says so.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PIL import Image

# Times inside a decoder are compared with a tolerance rather than for equality:
# a frame's presentation time is a rational in the stream's own time base and
# `i / fps` is a float, so `0.4` and `0.39999996` are the same frame and `==`
# would step past it.
EPS = 1e-4

# A clip this short cannot cover any beat the format layer will produce: `pace`
# clamps a beat to 1.35s at the shortest, and `lint.SHORT_BEAT_SECONDS` is the
# 1.2s a template needs just to finish arriving. So it would freeze under every
# beat it was ever put behind. Rejected at ingest with the reason, rather than
# accepted and then reported once per video for the life of the account.
MIN_CLIP_SECONDS = 1.2

# Below this the footage is visibly soft blown up to a 1080 short edge, same
# argument and same number as `ingest.MIN_ASSET_EDGE` for stills.
MIN_CLIP_EDGE = 400


class ClipError(RuntimeError):
    """A clip that cannot be read at all."""


def available() -> bool:
    """Whether this environment can decode video.

    Checked rather than assumed, and the answer is load-bearing: without a
    decoder a clip backdrop has to come back as the same reported repair it was
    before this module existed, not as a stack trace three layers into a render.
    """
    try:
        import av  # noqa: F401
    except Exception:
        return False
    return True


@dataclass(frozen=True)
class ClipInfo:
    """What is true about one clip. Cheap enough to take at kit-load time."""

    path: Path
    duration: float = 0.0
    fps: float = 0.0
    width: int = 0
    height: int = 0

    @property
    def size(self) -> tuple[int, int]:
        return (self.width, self.height)

    @property
    def aspect(self) -> float:
        return self.width / self.height if self.height else 0.0

    def describe(self) -> str:
        return (f"{self.width}x{self.height}, {self.duration:.2f}s "
                f"at {self.fps:.0f}fps")


def probe(path: Path | str) -> ClipInfo:
    """Read a clip's header. Raises `ClipError` if it cannot be read.

    Duration comes from the container and is corrected by the stream where the
    container has none — a raw stream in a `.mkv` regularly reports no duration
    at the container level, and a clip whose length is unknown is one the linter
    cannot check a beat against.
    """
    import av

    path = Path(path)
    if not path.exists():
        # Named separately from a decode failure. "Not on disk" and "on disk and
        # unreadable" send somebody to two different places, and wrapping the
        # first in a codec exception buries which one it is under a stack of
        # words about containers.
        raise ClipError(f"{path.name} does not exist")
    try:
        with av.open(str(path)) as container:
            stream = next((s for s in container.streams if s.type == "video"), None)
            if stream is None:
                raise ClipError(f"{path.name} has no video stream")

            fps = float(stream.average_rate or stream.guessed_rate or 0) or 0.0
            duration = 0.0
            if stream.duration is not None and stream.time_base:
                duration = float(stream.duration * stream.time_base)
            elif container.duration:
                duration = container.duration / 1_000_000.0
            return ClipInfo(
                path=path,
                duration=round(duration, 3),
                fps=round(fps, 3),
                width=int(stream.codec_context.width or 0),
                height=int(stream.codec_context.height or 0),
            )
    except ClipError:
        raise
    except Exception as exc:                       # av raises a family of these
        raise ClipError(f"{path.name} could not be read ({type(exc).__name__})") from exc


def problems(info: ClipInfo) -> list[str]:
    """Everything wrong with a clip, in the shape `ingest` reports stills in.

    Same contract as `ImageRecord.problems`: a list, never an exception, because
    one bad export in a client folder should produce a line in a report rather
    than take the kit down with it.
    """
    out: list[str] = []
    if info.duration < MIN_CLIP_SECONDS:
        out.append(
            f"{info.duration:.2f}s is below the {MIN_CLIP_SECONDS}s floor — it is "
            f"shorter than the shortest beat, so it would freeze on every one")
    if info.width and min(info.width, info.height) < MIN_CLIP_EDGE:
        out.append(
            f"{info.width}x{info.height} is below the {MIN_CLIP_EDGE}px floor — "
            f"it will be visibly soft when composed at 1080")
    if not info.fps:
        out.append("no frame rate in the header — it may not decode at all")
    return out


class Decoder:
    """One clip, sized to one canvas. Built per beat instance, never per frame.

    The same rule `Timeline.instances()` follows and for a sharper reason: this
    object holds a decode position, so rebuilding it per frame would re-seek and
    re-decode from a keyframe for every single frame of the beat.
    """

    def __init__(self, info: ClipInfo, size: tuple[int, int], fit: str = "cover"):
        self.info = info
        self.size = (max(1, int(size[0])), max(1, int(size[1])))
        self.fit = fit if fit in ("cover", "contain") else "cover"
        self._container = None
        self._stream = None
        self._frames = None          # the decode generator
        self._pending = None         # decoded, not yet ours: it belongs to a later t
        self._image: Image.Image | None = None
        self._image_time = -1.0
        self._scaled, self._offset = self._geometry()
        # One decode step in seconds, used to tell "the next frame" from "a seek
        # backwards". A clip with no frame rate in its header gets a generous
        # value rather than zero, which would make every call look like a seek.
        self._step = 1.0 / info.fps if info.fps else 0.05

    # ── Geometry ────────────────────────────────────────────────────────────
    def _geometry(self) -> tuple[tuple[int, int], tuple[int, int]]:
        """The size to ask the decoder for, and where the frame lands.

        Cover scales so both edges reach the canvas and the overflow is cropped
        centrally; contain fits the whole frame inside and leaves the palette
        ground showing. Both are computed once — they are identical on every
        frame, and this is the same reason `_scrim_layer` is cached.
        """
        cw, ch = self.size
        vw, vh = self.info.width or cw, self.info.height or ch
        scale = max(cw / vw, ch / vh) if self.fit == "cover" else min(cw / vw, ch / vh)
        sw, sh = max(1, round(vw * scale)), max(1, round(vh * scale))
        return (sw, sh), ((cw - sw) // 2, (ch - sh) // 2)

    def project(self, points):
        """Points in fractions of the source frame -> pixels on the rendered frame.

        The fit is the decoder's own arithmetic — how the footage was scaled and
        where the crop landed — and this is the only way to ask for it. A caller
        that recomputed `max(cw/vw, ch/vh)` for itself would agree until the day
        the fit changed, and then a mark tracked on the plate would sit half a
        crop away from the thing it was tracked on. It is the same "derived in
        one place" rule the clip's *move* is held to, applied to its geometry.
        """
        import numpy as np

        (sw, sh), (ox, oy) = self._scaled, self._offset
        pts = np.asarray(points, dtype=np.float32).reshape(-1, 2)
        return np.column_stack((pts[:, 0] * sw + ox, pts[:, 1] * sh + oy)).astype(np.float32)

    @property
    def shown_time(self) -> float:
        """The presentation time of the frame `frame_at` last returned.

        What anything drawn *on* the footage has to index by. Asking the clock
        instead — turning a beat's `t` into a frame number with the header's fps
        — is a second answer to "which frame is this", and the two disagree by
        one frame often enough that a mark visibly lags the surface it is stuck
        to. Held frames past the end of the clip keep the last real time, which
        is correct: the picture has not changed either.
        """
        return self._image_time if self._image_time >= 0 else 0.0

    # ── Decoding ────────────────────────────────────────────────────────────
    def _open(self, at: float = 0.0) -> None:
        import av

        self.close()
        try:
            self._container = av.open(str(self.info.path))
            self._stream = next(s for s in self._container.streams if s.type == "video")
            # Frame-level threading: decode is the whole cost here and it is the
            # one part of this renderer that is not already Python-bound.
            self._stream.thread_type = "AUTO"
            if at > EPS and self._stream.time_base:
                # Seeks land on a keyframe at or before the target; the take-loop
                # in `frame_at` then walks forward to the frame actually wanted.
                offset = int(at / self._stream.time_base)
                start = self._stream.start_time or 0
                self._container.seek(offset + start, stream=self._stream, backward=True)
            self._frames = self._container.decode(self._stream)
        except Exception as exc:
            self.close()
            raise ClipError(f"{self.info.path.name} failed to decode "
                            f"({type(exc).__name__}: {exc})") from exc
        self._pending = None
        self._image = None
        self._image_time = -1.0

    def _peek(self):
        """The next decoded frame, or None at end of stream."""
        if self._pending is None:
            if self._frames is None:
                return None
            try:
                self._pending = next(self._frames)
            except StopIteration:
                return None
            except Exception as exc:
                raise ClipError(f"{self.info.path.name} failed mid-decode "
                                f"({type(exc).__name__}: {exc})") from exc
        return self._pending

    def _convert(self, frame) -> Image.Image:
        """One decoded frame as a canvas-sized RGBA image.

        Three deliberate choices, each measured on a 720x1280 clip scaled to
        1080x1920 (per frame: decode alone 0.7ms):

        - **The scale happens inside `reformat`** — libswscale, in C, on the way
          out of the decoder (6.5ms). Decoding at full size and calling
          `draw.fit_image` per frame instead is exactly the per-frame Pillow
          resample that cost two thirds of the render time on stills.
        - **RGBA out of the decoder, not RGB.** Everything downstream composites
          in RGBA, and letting swscale add the channel beats `convert("RGBA")`
          in Pillow afterwards.
        - **`frombuffer` rather than `to_image()`** — 8.9ms against 17.7ms, and
          `to_ndarray()` is worse than either at 22.5ms. What is left for Pillow
          is a crop, which copies pixels rather than resampling them.

        The buffer's stride is not the frame width: swscale aligns each row, so a
        180px-wide preview comes back 184px wide. The image is built at the
        stride width and the crop takes it back down — folded into the same crop
        the cover fit needs, so it costs nothing extra.
        """
        sw, sh = self._scaled
        plane = frame.reformat(width=sw, height=sh, format="rgba").planes[0]
        stride = plane.line_size // 4
        img = Image.frombuffer("RGBA", (stride, sh), bytes(plane), "raw", "RGBA", 0, 1)

        cw, ch = self.size
        ox, oy = self._offset
        if self.fit == "cover":
            return img.crop((-ox, -oy, -ox + cw, -oy + ch))
        out = Image.new("RGBA", self.size, (0, 0, 0, 0))
        out.paste(img.crop((0, 0, sw, sh)), (ox, oy))
        return out

    def frame_at(self, t: float) -> Image.Image:
        """The clip's frame at `t` seconds from the start of the beat.

        Past the end of the clip the last frame is held — see the module header
        for why a freeze rather than a loop, and why the *linter* is what tells
        anybody it is going to happen.
        """
        target = max(0.0, float(t))
        if self._container is None:
            self._open(target)
        elif target < self._image_time - self._step:
            self._open(target)                    # backwards: seek and re-decode

        chosen = None
        while True:
            frame = self._peek()
            if frame is None:
                break                             # end of stream: hold what we have
            ft = float(frame.time) if frame.time is not None else 0.0
            # The first frame is taken unconditionally: a stream whose first
            # presentation time is after `target` (a seek that overshot, a clip
            # with a start offset) must still show something rather than nothing.
            if ft > target + EPS and (chosen is not None or self._image is not None):
                break
            chosen, self._pending = frame, None
            if ft > target + EPS:
                break

        if chosen is not None:
            self._image = self._convert(chosen)
            self._image_time = float(chosen.time) if chosen.time is not None else target
        if self._image is None:
            self._image = Image.new("RGBA", self.size, (0, 0, 0, 255))
        return self._image

    def close(self) -> None:
        """Release the file handle.

        Worth an explicit call rather than leaving it to the collector: on
        Windows an open container keeps the file locked, and the demo harnesses
        build a kit and delete it in a `finally`. A held clip would fail that
        cleanup as a permission error three layers away from the cause.
        """
        self._frames = self._pending = None
        if self._container is not None:
            try:
                self._container.close()
            except Exception:
                pass
        self._container = self._stream = None

    def __del__(self):                            # backstop, not the mechanism
        self.close()


# A poster is sampled, not displayed, so it is taken small. `palette.from_image`
# quantises it and the linter only asks what colour is behind the type; decoding
# a 4K plate at full size on every document load to answer that would be paying
# for a picture nobody looks at.
POSTER_EDGE = 480


def poster(info: ClipInfo, max_edge: int = POSTER_EDGE, at: float = 0.0) -> Image.Image:
    """One frame of a clip as a still, at its own aspect ratio.

    Everything in this lane that is not the renderer wants a picture rather than
    a decoder: `palette.from_image` samples the colour a beat harmonises to, the
    linter measures contrast against the ground, and a thumbnail is one frame by
    definition. Taking it off the clip's own first frame keeps all of them
    reading the footage the render will actually show.
    """
    w, h = info.width or 640, info.height or 360
    scale = min(1.0, max_edge / max(w, h))
    dec = Decoder(info, (max(1, round(w * scale)), max(1, round(h * scale))))
    try:
        return dec.frame_at(at)
    finally:
        dec.close()
