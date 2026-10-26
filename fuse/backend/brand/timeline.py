"""The timeline: one validated JSON document describing one video.

The model writes a score and a deterministic renderer plays it. This module is
the score's grammar — the only surface a model ever writes to. It parses, it
validates, and where it can it *repairs*, so a document that is nearly right
renders instead of failing.

**Where the line between an error and a repair sits.** Two tiers, and the split
is not arbitrary:

- A name that only affects how something *feels* — a transition, a curve, a
  backdrop move — degrades to the default and is recorded as a repair. Getting
  `"swoosh"` instead of `"whip_left"` should cost a cut, not a render.
- A name that decides *what appears* — a ratio, a template id — raises. Silently
  substituting a template would produce a beat whose slots belong to a different
  template, which is a plausible-looking video of the wrong thing. That is the
  exact failure class this pipeline exists to avoid, so it fails loudly instead.

Every repair is reported, never swallowed. `Timeline.repairs` is folded into the
lint report so one call tells you everything that was wrong with the document
*and* everything that was wrong with the frames it produces.

**No escape hatch, deliberately.** There is no field here for an ffmpeg argument,
a pixel coordinate, a font size, a colour other than a single accent, a scrim
strength or a transition length. Each of those was considered and left out: if
the schema exposes a knob, that knob eventually gets turned, and every wrong turn
costs a full render to discover. `TitleBeat` was deleted from the Manim library
rather than discouraged in a prompt for the same reason.

### What the document looks like

```json
{
  "brand": "northbound", "format": "unboxing", "trend_pack": "kachow-2026-08",
  "ratio": "9:16", "fps": 30,
  "accent": "#C43E2A",
  "assets": { "broll_01": "shots/kitchen.jpg", "logo": "brand/logo.png" },
  "audio": { "narration": "audio.wav", "bed": "bed.mp3", "duck": true },
  "captions": { "band": "bottom" },
  "beats": [
    { "id": "b1", "template": "hook_slam", "duration": 2.6,
      "slots": { "kicker": "nobody tells you", "line": "you store coffee wrong" },
      "bg": { "asset": "broll_01", "fit": "cover", "motion": "push_in" },
      "transition_out": "whip_left" }
  ]
}
```

Two departures from the sketch in BRANDS.md, both narrowing:

`"canvas": {"w": 1080, "h": 1920}` became `"ratio": "9:16"`, because the pipeline
is ratio-native and an arbitrary w/h pair permits sizes no safe area is defined
for. A literal `canvas` block is still accepted and reverse-looked-up, so the
document in the doc loads — anything that does not match a known ratio raises.

The sketch's `layers` array is not implemented. It existed for the mascot rig,
which is deferred; a layer type that nothing renders is precisely the
"a template that exists eventually gets picked" trap.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

from brand import canvas as canvas_mod
from brand import clip as clip_mod
from brand import mark as mark_mod
from brand import palette as palette_mod
from brand import templates as templates_mod
from brand import transitions as transitions_mod
from brand.canvas import Canvas

# A beat with no duration and no end time. 2.5s is roughly one short sentence of
# narration, which is the unit a beat corresponds to in practice.
DEFAULT_BEAT_SECONDS = 2.5

# Hard floor. Below this a beat is fewer than a handful of frames and cannot be
# what the author meant. The *soft* floor — the length at which a beat's entry
# animation can actually finish — is a lint warning, not a repair, and lives in
# `lint.SHORT_BEAT_SECONDS`.
MIN_BEAT_SECONDS = 0.2

# Roles a beat may attach a foreground asset to. The template reads these under
# the private `_product_image` / `_logo_image` spec keys; the document says
# `product` and `logo` and never sees the underscore.
ASSET_ROLES = {"product": "_product_image", "logo": "_logo_image"}

# Namespaces an asset reference may carry. `brand:` is the client's kit and
# `pack:` the document's trend pack — today only a sound bed lives there, see
# `_resolve_audio`. `asset:` is accepted and stripped, as the sketch had it.
ASSET_NAMESPACES = ("brand:", "pack:", "asset:")

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv", ".avi"}

# The move a clip backdrop always carries. Not a choice: see `_resolve_background`
# for why a moving backdrop's move is derived rather than picked, and
# `templates.BeatTemplate._backdrop_frame` for what the renderer does with it.
CLIP_MOTION = "hold"

# Where burned captions will sit, as (top, bottom) fractions of the frame. The
# band is reserved and linted against now even though nothing burns captions in
# this lane yet — reserving the space is the cheap half, and a template library
# that composes through the caption band is expensive to discover later.
CAPTION_BANDS: dict[str, tuple[float, float]] = {
    "none":   (0.0, 0.0),
    "top":    (0.10, 0.26),
    "middle": (0.42, 0.58),
    "bottom": (0.62, 0.78),
}
DEFAULT_CAPTION_BAND = "none"

# Bed level and ducking response are fixed for the same reason transition lengths
# are: they are mix engineering, not creative choices, and a model has no way to
# pick them. `duck` is a boolean because that is the only part of the decision
# that belongs to the document.
BED_GAIN_DB = -20.0
DUCKED_BED_GAIN_DB = -14.0


class TimelineError(ValueError):
    """A document that cannot be rendered as written."""


@dataclass(frozen=True)
class Repair:
    """Something the loader silently corrected, on the record."""

    where: str
    what: str

    def __str__(self) -> str:
        return f"{self.where}: {self.what}"


@dataclass
class Background:
    """What sits behind a beat's graphics, and how it moves.

    A backdrop is a still *or* a clip, and both are carried at once when it is a
    clip: `clip` is what the renderer decodes, and `image` is a poster frame off
    the same footage. The poster is not a fallback — it is what every surface
    that legitimately wants a picture uses, from `palette.from_image` sampling
    the colour the type harmonises to, to the linter measuring contrast against
    the ground, to a contact-sheet thumbnail. Making them ask a decoder for a
    frame would put a video codec behind a colour lookup.
    """

    asset: str | None = None
    fit: str = "cover"
    motion: str = templates_mod.DEFAULT_BG_MOTION
    image: Image.Image | None = None
    clip: object | None = None            # clip.ClipInfo when the backdrop moves

    @property
    def is_clip(self) -> bool:
        return self.clip is not None


@dataclass
class Mark:
    """A brand's mark stuck to something moving in the beat's own footage.

    Everything numeric about it is derived: the quad from the tracked target, the
    blend from the target's finish, the size and position from `placement`. The
    two exceptions — `offset` and `scale` — are an **operator's** drift
    correction, bounded in `mark.py` and stripped from anything a model sends,
    the same way `locked` is a person's word and not the model's.

    `image` and `spec` are None whenever the mark cannot be drawn — no footage
    under it, no such target, a target the trackability gate rejected. The
    references stay, so `to_dict` writes back what the author wrote and a fixed
    tag simply starts working on the next render, which is the same contract a
    background asset that failed to load already has.
    """

    asset: str | None = None            # reference as written, namespace intact
    target: str = ""
    placement: str = mark_mod.DEFAULT_PLACEMENT
    offset: tuple[float, float] = (0.0, 0.0)
    scale: float = 1.0
    image: Image.Image | None = None
    spec: "mark_mod.Target | None" = None

    @property
    def named(self) -> bool:
        """Whether the document asked for a mark at all, drawable or not."""
        return bool(self.asset and self.target)

    @property
    def usable(self) -> bool:
        return (self.image is not None and self.spec is not None
                and self.spec.usable and bool(self.spec.fps))


@dataclass
class Audio:
    """The mix. Paths are resolved; levels are not the document's business."""

    narration: Path | None = None
    bed: Path | None = None
    duck: bool = True
    # The strings the document used, kept verbatim so `to_dict` writes back what
    # was written in — a resolved absolute path serialised as its bare filename
    # is a document that will not load from anywhere else.
    refs: dict[str, str] = field(default_factory=dict)

    @property
    def empty(self) -> bool:
        return self.narration is None and self.bed is None


@dataclass
class Beat:
    """One beat: a template, its copy, its assets, and its place in time."""

    id: str
    template: str
    start: float
    end: float
    slots: dict = field(default_factory=dict)
    bg: Background = field(default_factory=Background)
    mark: Mark = field(default_factory=Mark)
    assets: dict[str, Image.Image] = field(default_factory=dict)
    # Role → the name the document used, kept alongside the loaded image so an
    # edited timeline can be written back out referring to the same assets.
    asset_refs: dict[str, str] = field(default_factory=dict)
    accent: str | None = None
    transition_out: str = transitions_mod.DEFAULT
    locked: bool = False
    # The line spoken over this beat (Phase 12). Copy, not a slot: nothing draws
    # it, so `_resolve_slots` never sees it and no template has to declare it.
    say: str = ""
    # The voiced file for `say` in the document's voice, when one is on disk,
    # and its measured length. Resolved at load, never written back — a line's
    # audio is an artifact named by what it says, not a field anybody edits.
    line: Path | None = None
    line_seconds: float | None = None

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)

    @property
    def transition(self) -> transitions_mod.Transition:
        return transitions_mod.get(self.transition_out)


@dataclass
class Timeline:
    """A whole video. `repairs` is part of the artifact, not a side channel."""

    canvas: Canvas
    beats: list[Beat]
    brand: str = ""
    # The client's BrandKit, when `brand` names one that exists on disk. None is
    # normal: a document can supply every asset locally and still name a brand.
    kit: object | None = None
    format: str = ""
    trend_pack: str = ""
    # The loaded pack, when `trend_pack` names one that is installed. None is
    # normal and silent, the same as a kit: the pack's cuts and moves are already
    # written into the beats, so a missing pack only matters to a `pack:` bed,
    # which reports itself. The linter reads the rights and IP flags off this.
    pack: object | None = None
    accent: str | None = None
    audio: Audio = field(default_factory=Audio)
    # The Orpheus voice the lines are read in, resolved (document, else kit,
    # else the default), and the string the document itself used, if any — kept
    # apart so `to_dict` does not promote a kit default into the document.
    voice: str = ""
    voice_ref: str = ""
    caption_band: str = DEFAULT_CAPTION_BAND
    repairs: list[Repair] = field(default_factory=list)
    source: Path | None = None
    base_dir: Path | None = None
    # Asset name → the path string the document gave, kept verbatim alongside the
    # loaded images. Without it a serialised timeline has references but no map to
    # resolve them against, and every one of them comes back as a repair.
    asset_paths: dict[str, str] = field(default_factory=dict)
    # Local asset name -> the clip it names, for the ones that are footage. Kept
    # beside `asset_paths` for the same reason that exists: the loaded objects
    # answer what a beat draws, and these two answer what the *document* said.
    asset_clips: dict[str, object] = field(default_factory=dict)

    _instances: dict = field(default_factory=dict, init=False, repr=False)

    @property
    def duration(self) -> float:
        """Wall-clock length. Transitions overlap the cut, so they never add to it."""
        return max((b.end for b in self.beats), default=0.0)

    @property
    def frame_count(self) -> int:
        return max(1, round(self.duration * self.canvas.fps))

    def caption_box(self, canvas: Canvas | None = None) -> tuple[int, int, int, int] | None:
        """Pixel box reserved for burned captions, or None when there are none."""
        c = canvas or self.canvas
        top, bottom = CAPTION_BANDS.get(self.caption_band, (0.0, 0.0))
        if bottom <= top:
            return None
        return (0, round(top * c.height), c.width, round(bottom * c.height))

    def instances(self, canvas: Canvas | None = None) -> list[templates_mod.BeatTemplate]:
        """Built template objects, one per beat, cached per canvas.

        Cached because `_layout()` runs once per instance and every frame of a
        beat reads the state it left behind. Rebuilding per frame would be both
        slow and — for anything the layout stashed on `self` — wrong.

        Keyed by canvas dimensions so a preview render and a full render can
        coexist: previews share the fractional geometry but not the pixel boxes.
        """
        c = canvas or self.canvas
        key = (c.width, c.height, c.fps)
        if key not in self._instances:
            self._instances[key] = [self._build(b, c) for b in self.beats]
        return self._instances[key]

    def clip_refs(self) -> set[str]:
        """Every reference in reach that would resolve to footage, namespace intact.

        Not "every clip a beat currently uses" — the caller is an editor deciding
        whether the asset somebody is *switching to* is a clip, and a reference
        nobody has used yet is exactly the interesting case. Both pools are
        covered, and each keeps its own namespace, because `brand:tin` and `tin`
        are different assets and an editor comparing against the stripped name
        would answer for the wrong one.
        """
        refs = {f"brand:{a.id}" for a in getattr(self.kit, "assets", {}).values()
                if getattr(a, "kind", "image") == "video"}
        return refs | set(self.asset_clips)

    def release(self) -> None:
        """Close every decoder this timeline's beats opened.

        A clip backdrop holds an open file for as long as its beat instance
        lives, and instances are cached per canvas — so a job that rendered a
        preview and a final holds two per clip. Nothing breaks on POSIX, where a
        deleted file simply stays readable until closed; on Windows the asset
        stays locked, and a harness that builds a kit and removes it in a
        `finally` then fails on a permission error nowhere near the cause.

        Safe to call more than once and safe to call mid-life: the next frame
        reopens what it needs.
        """
        for built in self._instances.values():
            for instance in built:
                instance.close()

    def _build(self, beat: Beat, canvas: Canvas) -> templates_mod.BeatTemplate:
        cls = templates_mod.get(beat.template)
        spec = dict(beat.slots)
        for role, key in ASSET_ROLES.items():
            if role in beat.assets:
                spec[key] = beat.assets[role]
        return cls(
            spec=spec,
            canvas=canvas,
            duration=beat.duration,
            palette=self._palette(beat),
            # Both, when the backdrop moves: the clip is what gets decoded and
            # the poster is what everything that wants a picture reads. See
            # `Background` for why they travel together rather than in turn.
            backdrop=beat.bg.image,
            backdrop_clip=beat.bg.clip,
            bg_fit=beat.bg.fit,
            bg_motion=beat.bg.motion,
            mark=self._mark_plan(beat),
        )

    def _mark_plan(self, beat: Beat):
        """Solve this beat's mark once, at instance-build time.

        Built here rather than per frame for the same reason the decoder and the
        laid-out template are: it holds a solved track, which is a disk read and
        — the first time a tag is seen after its cache was cleaned — a tracking
        run over ninety frames. Per frame that would be the whole render.

        A mark that will not draw resolves to None rather than to an object that
        draws nothing, so the renderer's question is `is there a mark` and not
        `is this mark real`.
        """
        if not beat.mark.usable or beat.bg.clip is None:
            return None
        scale, offset = mark_mod.geometry(beat.mark.placement, beat.mark.offset, beat.mark.scale)
        try:
            track = mark_mod.solve(beat.bg.clip.path, beat.mark.spec)
        except Exception as exc:                      # a cache miss on a moved file
            self.repairs.append(Repair(f"beat {beat.id}",
                                       f"mark target {beat.mark.target!r} could not be "
                                       f"solved ({type(exc).__name__}: {exc})"))
            return None
        if not track.quads:
            return None
        return mark_mod.Plan(logo=beat.mark.image, track=track, scale=scale,
                             offset=offset, blend=beat.mark.spec.blend)

    def _palette(self, beat: Beat):
        """Colour sampled from the asset this beat actually shows.

        Order matters: the backdrop wins because it is the largest coloured thing
        on screen and the type has to live on it. Falling through to the product
        and then the logo means a graphics-only beat between two photographic
        ones still picks up the same family of colour rather than snapping back
        to neutral grey mid-video.

        An accent — per beat, else the timeline's — is applied *over* the sampled
        result via `with_accent`, keeping the sampled ground and overriding only
        the one colour a brand's guidelines actually pin down. Handing the locked
        accent to `from_image` instead would discard the sampled ground entirely.
        """
        accent = beat.accent or self.accent
        source = beat.bg.image or beat.assets.get("product") or beat.assets.get("logo")
        base = palette_mod.from_image(source) if source is not None else palette_mod.default()
        return base.with_accent(accent) if accent else base


# ── Parsing ─────────────────────────────────────────────────────────────────

def _num(value, default: float | None = None) -> float | None:
    """A finite float, or `default`. Strings are accepted; models emit them."""
    if isinstance(value, bool) or value is None:
        return default
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if out == out and abs(out) != float("inf") else default


def _resolve_canvas(doc: dict, repairs: list[Repair]) -> Canvas:
    """Ratio name, or a literal w/h reverse-looked-up against the known ratios."""
    ratio = doc.get("ratio")
    block = doc.get("canvas") if isinstance(doc.get("canvas"), dict) else {}

    if not ratio and block:
        w, h = _num(block.get("w")), _num(block.get("h"))
        match = next((n for n, c in canvas_mod.RATIOS.items()
                      if (w, h) == (float(c.width), float(c.height))), None)
        if match is None:
            raise TimelineError(
                f"canvas {w}x{h} is not one of the offered ratios "
                f"({', '.join(canvas_mod.names())}). Use \"ratio\" instead."
            )
        repairs.append(Repair("canvas", f"literal {int(w)}x{int(h)} read as ratio {match}"))
        ratio = match

    if not ratio:
        repairs.append(Repair("canvas", f"no ratio given, using {canvas_mod.DEFAULT_RATIO}"))

    fps = _num((block or {}).get("fps") or doc.get("fps"))
    if fps is not None and not (1 <= fps <= 120):
        repairs.append(Repair("canvas", f"fps {fps:g} out of range, using the ratio default"))
        fps = None

    # An unknown ratio raises inside canvas.get — deliberately, since a typo
    # would otherwise produce a plausible video at the wrong aspect.
    return canvas_mod.get(ratio, int(fps) if fps else None)


def _resolve_assets(doc: dict, base_dir: Path, repairs: list[Repair]) -> tuple[
        dict[str, Image.Image], dict[str, "clip_mod.ClipInfo"], dict[str, str]]:
    """Load the `assets` map, name → image, dropping whatever will not open.

    A missing or unopenable asset is a repair rather than an error because every
    template slot is optional by design: a beat whose product shot failed to load
    renders its empty state, which is a worse video but a shippable one. The
    linter reports it, so it cannot pass unnoticed.

    The path *strings* come back too, unmodified. They are what `to_dict` writes,
    so a document that round-trips keeps referring to the same files whether it
    was loaded from its own folder or from somewhere else.
    """
    raw = doc.get("assets")
    if not isinstance(raw, dict):
        return {}, {}, {}

    loaded: dict[str, Image.Image] = {}
    clips: dict[str, clip_mod.ClipInfo] = {}
    paths: dict[str, str] = {}
    for name, value in raw.items():
        if not isinstance(value, str) or not value.strip():
            repairs.append(Repair(f"asset {name}", "no path given, dropped"))
            continue
        paths[name] = value
        path = Path(value)
        if not path.is_absolute():
            path = base_dir / path
        suffix = path.suffix.lower()
        if suffix in VIDEO_EXTS:
            # A clip is measured here and decoded per frame at render time. Only
            # the header is read: this runs on every load, and every load is not
            # a render — the linter, an option tile and a thumbnail all get here.
            if not clip_mod.available():
                repairs.append(Repair(f"asset {name}",
                                      "no video decoder in this environment "
                                      "(PyAV is not importable), dropped"))
                continue
            try:
                clips[name] = clip_mod.probe(path)
            except clip_mod.ClipError as exc:
                repairs.append(Repair(f"asset {name}", f"{exc}, dropped"))
            continue
        if suffix not in IMAGE_EXTS:
            repairs.append(Repair(f"asset {name}", f"unsupported file type {suffix or '(none)'}, dropped"))
            continue
        try:
            with Image.open(path) as img:
                loaded[name] = img.convert("RGBA")
        except Exception as exc:
            repairs.append(Repair(f"asset {name}", f"could not be opened ({type(exc).__name__}), dropped"))
    return loaded, clips, paths


def _asset_ref(value) -> str | None:
    """Strip a known namespace prefix from an asset reference.

    Only the *known* prefixes are stripped, never "everything before the first
    colon". On Windows a path like `E:/shots/hero.png` has a colon in it, and
    splitting blindly turns it into `/shots/hero.png`.
    """
    if not isinstance(value, str) or not value.strip():
        return None
    ref = value.strip()
    for prefix in ASSET_NAMESPACES:
        if ref.lower().startswith(prefix):
            return ref[len(prefix):]
    return ref


def _namespace_of(value) -> str:
    """Which pool a reference names: `brand` (the client's kit) or `local`.

    `brand:tin` reaches into the BrandKit; a bare `tin` comes from the
    document's own `assets` map. The distinction matters because the two have
    different lifetimes — a kit is set up once and reused across every video,
    while the local map belongs to this document. A one-off asset should not be
    silently promoted into a client's permanent kit, and a kit asset should not
    have to be re-declared in every timeline that uses it.
    """
    if isinstance(value, str) and value.strip().lower().startswith("brand:"):
        return "brand"
    return "local"


@dataclass
class _Pool:
    """Everything a reference in this document could be pointing at.

    Two pools with different lifetimes, kept separate on purpose: the client's
    kit, set up once and reused by every video they ever get, and the document's
    own `assets` map, which belongs to this job alone.
    """

    local: dict[str, Image.Image] = field(default_factory=dict)
    local_clips: dict[str, "clip_mod.ClipInfo"] = field(default_factory=dict)
    kit: object | None = None
    kit_slug: str = ""

    def resolve(self, value, where: str, what: str,
                repairs: list[Repair]) -> tuple[str | None, Image.Image | None]:
        """A reference to a still. Anything moving is refused here, by design.

        Foreground roles come through this one: a product shot or a logo is drawn
        *over* the beat, and a moving overlay is a compositing question this lane
        has not answered. A backdrop calls `resolve_media` instead, and that is
        the only place a clip is accepted.
        """
        ref, image, _ = self.resolve_media(value, where, what, repairs, video=False)
        return ref, image

    def resolve_media(self, value, where: str, what: str, repairs: list[Repair],
                      *, video: bool) -> tuple[str | None, Image.Image | None, object | None]:
        """Resolve a reference to (ref, still, clip). At most one of the last two."""
        ref = _asset_ref(value)
        if ref is None:
            return None, None, None

        if _namespace_of(value) == "brand":
            if self.kit is None:
                named = f"kit {self.kit_slug!r}" if self.kit_slug else "a brand kit"
                repairs.append(Repair(
                    where, f"{what} {ref!r} needs {named}, which is not loaded — dropped"))
                return ref, None, None
            asset = self.kit.get(ref)
            if asset is not None and asset.kind == "video":
                poster, info = self._clip(self.kit.clip(ref), asset, ref, where,
                                          what, repairs, video=video)
                return ref, poster, info
            image = self.kit.image(ref)
            if image is None:
                if asset and asset.problems:
                    reason = "; ".join(asset.problems)
                else:
                    reason = f"no asset {ref!r} in kit {self.kit.slug!r}"
                repairs.append(Repair(where, f"{what} {ref!r} unusable from the kit ({reason}), dropped"))
            return ref, image, None

        if ref in self.local_clips:
            poster, info = self._clip(self.local_clips[ref], None, ref, where,
                                      what, repairs, video=video)
            return ref, poster, info

        image = self.local.get(ref)
        if image is None:
            repairs.append(Repair(where, f"{what} {ref!r} is not in the assets map, dropped"))
        return ref, image, None

    def _clip(self, info, asset, ref: str, where: str, what: str,
              repairs: list[Repair], *, video: bool):
        """A clip as (poster, info) — or refused, with the reason it was refused.

        The two refusals say different things and both are worth saying. A clip
        in a foreground role is a request this lane will not honour at all. A
        clip that failed ingest is one it would have honoured, and the fault is
        in the file: a client told only that their asset was "dropped" re-exports
        one that was already fine.
        """
        if not video:
            repairs.append(Repair(
                where, f"{what} {ref!r} is a clip, and only a backdrop can move — "
                       f"a foreground asset is composited as a still, dropped"))
            return None, None
        if info is None:
            reason = "; ".join(asset.problems) if asset and asset.problems else "it did not probe"
            repairs.append(Repair(
                where, f"{what} {ref!r} is a clip that cannot be used ({reason}), dropped"))
            return None, None
        try:
            # The poster is taken here, once per load, rather than by each of the
            # four surfaces that need a picture of this backdrop.
            return clip_mod.poster(info), info
        except clip_mod.ClipError as exc:
            repairs.append(Repair(where, f"{what} {ref!r} would not decode ({exc}), dropped"))
            return None, None


def _resolve_background(raw, pool: _Pool, where: str, repairs: list[Repair]) -> Background:
    if isinstance(raw, str):
        raw = {"asset": raw}
    if not isinstance(raw, dict):
        return Background()

    raw_asset = raw.get("asset")
    ref, image, clip_info = pool.resolve_media(
        raw_asset, where, "background asset", repairs, video=True)
    # The reference is stored with its namespace intact. Storing the stripped
    # name would make `to_dict` write `"tin"` for what was `"brand:tin"`, and the
    # reload would then look in the document's own map instead of the kit —
    # a round-trip that quietly changes which pool an asset comes from.
    if ref is not None and isinstance(raw_asset, str):
        ref = raw_asset.strip()

    fit = raw.get("fit") or "cover"
    if fit not in templates_mod.BG_FITS:
        repairs.append(Repair(where, f"unknown bg fit {fit!r}, using cover"))
        fit = "cover"

    asked_motion = raw.get("motion") or ""
    motion = asked_motion or templates_mod.DEFAULT_BG_MOTION
    if motion not in templates_mod.BG_MOTIONS:
        repairs.append(Repair(
            where, f"unknown bg motion {motion!r}, using {templates_mod.DEFAULT_BG_MOTION}"))
        motion = templates_mod.DEFAULT_BG_MOTION

    # **A move is a chosen value for a still and a derived one for a clip.** The
    # move exists because a locked-off still reads as a slide; footage does not
    # have that problem, and a synthetic pan over a shot that is already moving
    # is two gestures fighting. So a clip takes `hold` and the footage supplies
    # the motion. It is written back normalised, which is what keeps the
    # round-trip contract: the second load has nothing left to repair.
    if clip_info is not None and motion != CLIP_MOTION:
        # Only a move the *document* named is worth a repair. `DEFAULT_BG_MOTION`
        # is this loader's own answer to a question the document did not ask, and
        # reporting it back as a correction would put a line in every clip beat's
        # report for something nobody wrote.
        if asked_motion:
            repairs.append(Repair(
                where, f"backdrop is a clip, so its move is the footage's own — "
                       f"{motion!r} ignored and recorded as {CLIP_MOTION!r}"))
        motion = CLIP_MOTION

    return Background(asset=ref, fit=fit, motion=motion, image=image, clip=clip_info)


def _resolve_mark(raw, bg: Background, pool: _Pool, where: str,
                  repairs: list[Repair]) -> Mark:
    """A mark on the beat's footage: the asset, the target it sticks to, where.

    Resolved *after* the background, because everything it needs comes from the
    clip the beat is already sitting on. The document does not name a clip of its
    own — see `mark.py` for why naming one twice is a way for a mark to be
    composited onto a plate it was never tracked against.

    Nothing here raises. A mark that cannot be drawn keeps its references, loses
    its `image` and `spec`, and is reported: the same contract a background asset
    that failed to load has, and for the same reason — the beat renders without
    it, the linter says so, and fixing the tag makes it work on the next render
    rather than requiring the document be rewritten.
    """
    if isinstance(raw, str):
        raw = {"asset": raw}
    if not isinstance(raw, dict) or not raw:
        return Mark()

    asset_ref = raw.get("asset")
    target_id = str(raw.get("target") or "").strip()
    if not asset_ref or not target_id:
        repairs.append(Repair(where, "a mark needs both an asset and a target, dropped"))
        return Mark()

    placement = raw.get("placement") or mark_mod.DEFAULT_PLACEMENT
    if placement not in mark_mod.PLACEMENTS:
        repairs.append(Repair(where, f"unknown mark placement {placement!r}, using "
                                     f"{mark_mod.DEFAULT_PLACEMENT}"))
        placement = mark_mod.DEFAULT_PLACEMENT

    raw_offset = raw.get("offset")
    dx, dy = 0.0, 0.0
    if isinstance(raw_offset, (list, tuple)) and len(raw_offset) == 2:
        dx = _num(raw_offset[0], 0.0) or 0.0
        dy = _num(raw_offset[1], 0.0) or 0.0
    elif raw_offset is not None:
        repairs.append(Repair(where, "mark offset is not a [dx, dy] pair, ignored"))
    scale = _num(raw.get("scale"), 1.0) or 1.0
    # Clamped rather than refused: these are the only numbers in the document,
    # they come from somebody holding an arrow key, and a nudge that ran off the
    # end of its range means the mark sits at the end of its range. What is
    # stored is the nudge itself — the placement's own scale and offset are
    # applied at render time by `mark.geometry`, so a correction survives a
    # change of placement instead of being baked into one.
    (dx, dy), scale, clamped = mark_mod.clamp_nudge((dx, dy), scale)
    if clamped:
        repairs.append(Repair(where, f"mark nudge is outside what a drift correction "
                                     f"may be, clamped to {dx:+.2f}/{dy:+.2f} at {scale:.2f}x"))

    ref, image = pool.resolve(asset_ref, where, "mark asset", repairs)
    stored = asset_ref.strip() if isinstance(asset_ref, str) else ref
    out = Mark(asset=stored, target=target_id, placement=placement,
               offset=(dx, dy), scale=scale)

    if bg.clip is None:
        repairs.append(Repair(
            where, f"mark {stored!r} has no footage to stick to — a mark tracks a "
                   f"target in the beat's own backdrop, and this beat's backdrop "
                   f"is {'a still' if bg.asset else 'the palette ground'}"))
        return out

    spec = mark_mod.find(getattr(bg.clip, "path", ""), target_id)
    if spec is None:
        known = [t.id for t in mark_mod.targets(getattr(bg.clip, "path", ""))]
        repairs.append(Repair(
            where, f"no target {target_id!r} tagged on {bg.asset!r}"
                   + (f" (it has {', '.join(known)})" if known else " (it has none)")))
        return out
    if not spec.usable:
        # Rejected at tag time, never at render time — the principle the whole
        # trackability gate exists for. The reason is carried through verbatim
        # because it is the one that says what to do about it.
        repairs.append(Repair(where, f"target {target_id!r} was rejected: {spec.rejected}"))
        return out

    out.image = image
    out.spec = spec
    return out


def _resolve_slots(raw, template: str, where: str, repairs: list[Repair]) -> dict:
    """Keep the slots this template declares; drop and report the rest.

    Dropping an unknown slot rather than passing it through matters: a slot the
    template ignores is copy the author believed was on screen. Reporting it is
    how `"headline"` on a template whose slot is `"line"` gets noticed before
    somebody watches the render wondering where their hook went.
    """
    if not isinstance(raw, dict):
        return {}
    known = next((t["slots"] for t in templates_mod.CATALOG if t["id"] == template), None)
    if known is None:
        return dict(raw)
    out, unknown = {}, []
    for key, value in raw.items():
        if key in known:
            out[key] = value
        else:
            unknown.append(key)
    if unknown:
        repairs.append(Repair(
            where,
            f"slot(s) {', '.join(sorted(unknown))} are not on template {template!r} "
            f"(it takes {', '.join(known)}), dropped"))
    return out


def _resolve_beat_assets(raw, pool: _Pool, where: str,
                         repairs: list[Repair]) -> tuple[dict[str, Image.Image], dict[str, str]]:
    if not isinstance(raw, dict):
        return {}, {}
    out: dict[str, Image.Image] = {}
    refs: dict[str, str] = {}
    for role, value in raw.items():
        if role not in ASSET_ROLES:
            repairs.append(Repair(
                where, f"unknown asset role {role!r} (roles are {', '.join(ASSET_ROLES)}), dropped"))
            continue
        ref, image = pool.resolve(value, where, f"{role} asset", repairs)
        if ref is None:
            continue
        # The reference is kept even when the image did not load, so `to_dict`
        # writes back what the author wrote and a fixed asset simply starts
        # working on the next render.
        refs[role] = value if isinstance(value, str) else ref
        if image is not None:
            out[role] = image
    return out, refs


def _resolve_beats(doc: dict, pool: _Pool, repairs: list[Repair]) -> list[Beat]:
    raw_beats = doc.get("beats")
    if not isinstance(raw_beats, list) or not raw_beats:
        raise TimelineError("a timeline needs a non-empty \"beats\" array")

    beats: list[Beat] = []
    cursor = 0.0
    seen_ids: set[str] = set()

    for index, raw in enumerate(raw_beats):
        if not isinstance(raw, dict):
            raise TimelineError(f"beat {index} is not an object")

        bid = str(raw.get("id") or f"b{index + 1}")
        if bid in seen_ids:
            bid = f"{bid}_{index + 1}"
            repairs.append(Repair(f"beat {index}", f"duplicate id, renamed to {bid!r}"))
        seen_ids.add(bid)
        where = f"beat {bid}"

        template = raw.get("template")
        if not isinstance(template, str) or template not in templates_mod.REGISTRY:
            # Raises rather than substituting. A different template would render
            # a beat whose copy belongs to something else — a plausible video of
            # the wrong thing, which is worse than no video.
            raise TimelineError(
                f"{where}: unknown template {template!r}. "
                f"Available: {', '.join(templates_mod.REGISTRY)}"
            )

        # ── Timing. Beats are laid end to end from `duration` unless they carry
        # explicit start/end times. Absolute times are honoured and checked; a
        # gap or an overlap is almost always a typo from hand-editing one number,
        # so both are closed against the running cursor and reported.
        start = _num(raw.get("start"))
        end = _num(raw.get("end"))
        length = _num(raw.get("duration"))

        if start is None:
            start = cursor
        elif start < cursor - 1e-6:
            repairs.append(Repair(where, f"starts at {start:.2f}s, inside the previous beat — "
                                         f"moved to {cursor:.2f}s"))
            start = cursor
        elif start > cursor + 1e-6:
            repairs.append(Repair(where, f"starts at {start:.2f}s leaving a "
                                         f"{start - cursor:.2f}s hole — moved to {cursor:.2f}s"))
            start = cursor

        if end is None or end <= start:
            if end is not None:
                repairs.append(Repair(where, f"end {end:.2f}s is not after start {start:.2f}s, ignored"))
            end = start + (length if length and length > 0 else DEFAULT_BEAT_SECONDS)
        elif length and abs((start + length) - end) > 1e-6:
            repairs.append(Repair(where, "duration and end disagree; end wins"))

        if end - start < MIN_BEAT_SECONDS:
            repairs.append(Repair(where, f"{end - start:.2f}s is below the {MIN_BEAT_SECONDS}s "
                                         f"floor, extended"))
            end = start + MIN_BEAT_SECONDS
        cursor = end

        transition = raw.get("transition_out") or transitions_mod.DEFAULT
        if not transitions_mod.known(transition):
            repairs.append(Repair(where, f"unknown transition {transition!r}, using a cut"))
            transition = transitions_mod.DEFAULT

        beat_assets, asset_refs = _resolve_beat_assets(raw.get("assets"), pool, where, repairs)
        bg = _resolve_background(raw.get("bg"), pool, where, repairs)
        beats.append(Beat(
            id=bid,
            template=template,
            start=start,
            end=end,
            slots=_resolve_slots(raw.get("slots"), template, where, repairs),
            bg=bg,
            mark=_resolve_mark(raw.get("mark"), bg, pool, where, repairs),
            assets=beat_assets,
            asset_refs=asset_refs,
            accent=raw.get("accent") if isinstance(raw.get("accent"), str) else None,
            transition_out=transition,
            locked=bool(raw.get("locked")),
            say=_resolve_say(raw.get("say"), where, repairs),
        ))

    # The last beat's transition has nothing to cut to. Silently ignoring it
    # would leave the document claiming a move that never happens.
    if beats and not beats[-1].transition.is_cut:
        repairs.append(Repair(f"beat {beats[-1].id}",
                              "transition_out on the last beat has nothing to cut to, ignored"))
        beats[-1].transition_out = transitions_mod.DEFAULT

    return beats


def _resolve_say(raw, where: str, repairs: list[Repair]) -> str:
    """A beat's spoken line: a string, whitespace collapsed, capped. Anything else goes."""
    if raw is None:
        return ""
    if not isinstance(raw, str):
        repairs.append(Repair(where, f"say must be the text of a line, got {type(raw).__name__} "
                                     f"— dropped"))
        return ""
    from brand import voice as voice_mod

    text = voice_mod.clean(raw)
    if len(" ".join(raw.split())) > voice_mod.MAX_LINE_CHARS:
        repairs.append(Repair(where, f"line is over {voice_mod.MAX_LINE_CHARS} characters, "
                                     f"cut short"))
    return text


def _resolve_voice(doc: dict, kit, repairs: list[Repair]) -> tuple[str, str]:
    """(voice the lines are read in, the document's own string or "").

    Document first, then the kit, then the default — the same order the accent
    takes, for the same reason: the document is closer to the job. An unknown
    voice is a repair and not an error, because it changes how the video
    *sounds* and never what it contains.
    """
    from brand import voice as voice_mod

    fallback = getattr(kit, "voice", "") or voice_mod.DEFAULT_VOICE
    raw = doc.get("voice")
    if raw in (None, ""):
        return fallback, ""
    if not voice_mod.known_voice(raw):
        repairs.append(Repair("voice", f"unknown voice {raw!r}, reading the lines as "
                                       f"{fallback!r}"))
        return fallback, ""
    return raw, raw


def _attach_lines(beats: list[Beat], voice: str, base_dir: Path) -> None:
    """Find each beat's voiced line on disk. A missing one is the linter's to report."""
    from brand import voice as voice_mod

    for beat in beats:
        if not beat.say:
            continue
        path = voice_mod.line_path(base_dir, voice, beat.say)
        length = voice_mod.seconds(path) if path.exists() else None
        if length:
            beat.line, beat.line_seconds = path, length


def _resolve_audio(doc: dict, base_dir: Path, repairs: list[Repair], pack=None) -> Audio:
    raw = doc.get("audio")
    if not isinstance(raw, dict):
        return Audio(duck=True)

    refs: dict[str, str] = {}

    def track(key: str) -> Path | None:
        value = raw.get(key)
        if not isinstance(value, str) or not value.strip():
            return None
        refs[key] = value
        if value.strip().lower().startswith("pack:"):
            return _pack_track(value.strip(), key, doc, pack, repairs)
        path = Path(_asset_ref(value) or value)
        if not path.is_absolute():
            path = base_dir / path
        if not path.exists():
            repairs.append(Repair(f"audio {key}", f"{path.name} does not exist, dropped"))
            return None
        return path

    narration, bed = track("narration"), track("bed")
    return Audio(narration=narration, bed=bed, duck=bool(raw.get("duck", True)), refs=refs)


def _pack_track(value: str, key: str, doc: dict, pack, repairs: list[Repair]) -> Path | None:
    """A `pack:` sound, resolved in the document's own trend pack.

    Only the pack the document names. A `pack:hook` resolved against whichever
    pack happened to have a `hook` would be the pool-crossing trap `brand:` and
    a bare name were kept apart over, one namespace further along.
    """
    name = value[len("pack:"):]
    slug = str(doc.get("trend_pack") or "")
    if not slug:
        repairs.append(Repair(f"audio {key}", f"{value!r} needs a trend pack and the document "
                                              f"names none, dropped"))
        return None
    if pack is None:
        repairs.append(Repair(f"audio {key}", f"{value!r} needs trend pack {slug!r}, which is "
                                              f"not installed, dropped"))
        return None
    from brand import packs as packs_mod

    path = packs_mod.find_bed(pack.root, name) if pack.root else None
    if path is None:
        repairs.append(Repair(f"audio {key}", f"trend pack {slug!r} has no sound {name!r}, "
                                              f"dropped"))
    return path


def _resolve_pack(slug: str):
    """The installed pack a document names, or None. Silent, like `_resolve_kit`."""
    if not slug:
        return None
    from brand import packs as packs_mod

    try:
        return packs_mod.load(slug)
    except packs_mod.PackError:
        return None


def _resolve_kit(slug: str, repairs: list[Repair]):
    """Load the client's BrandKit, if the document names one that exists.

    **A kit that simply is not there is reported by whatever needed it, not
    here.** `brand` is legitimate metadata on a document that supplies every
    asset locally, so announcing a missing folder nobody asked about is noise on
    a perfectly good timeline. When a `brand:` reference does dangle, `_Pool`
    says so and names the slug — "this reference needed kit 'northbound'" is a
    more actionable line than "no kit", because it points at the reference.

    A kit that exists and fails to *load* is different and is reported, because
    that is a fault in something the author did set up.
    """
    if not slug:
        return None
    from brand import kit as kit_mod

    try:
        return kit_mod.load(slug)
    except FileNotFoundError:
        return None
    except Exception as exc:
        repairs.append(Repair("brand", f"kit {slug!r} failed to load "
                                       f"({type(exc).__name__}: {exc})"))
    return None


def _resolve_caption_band(doc: dict, repairs: list[Repair]) -> str:
    raw = doc.get("captions")
    if isinstance(raw, str):
        raw = {"band": raw}
    if not isinstance(raw, dict):
        return DEFAULT_CAPTION_BAND
    band = raw.get("band") or raw.get("position") or DEFAULT_CAPTION_BAND
    if band not in CAPTION_BANDS:
        repairs.append(Repair("captions", f"unknown band {band!r}, reserving none"))
        return DEFAULT_CAPTION_BAND
    return band


def from_dict(doc: dict, *, base_dir: Path | None = None, source: Path | None = None) -> Timeline:
    """Build a Timeline from a parsed document. Repairs travel with the result."""
    if not isinstance(doc, dict):
        raise TimelineError("a timeline must be a JSON object")

    base = base_dir or (source.parent if source else Path.cwd())
    repairs: list[Repair] = []

    canvas = _resolve_canvas(doc, repairs)
    assets, asset_clips, asset_paths = _resolve_assets(doc, base, repairs)

    brand = str(doc.get("brand") or "")
    brand_kit = _resolve_kit(brand, repairs)
    pool = _Pool(local=assets, local_clips=asset_clips, kit=brand_kit, kit_slug=brand)

    accent = doc.get("accent")
    if accent is not None and not isinstance(accent, str):
        repairs.append(Repair("accent", "must be a hex string, ignored"))
        accent = None
    # A kit's locked accent applies only when the document has not named one.
    # The document is closer to the job and wins; the kit is the standing default
    # for the brands whose guidelines actually pin a colour down.
    if accent is None and brand_kit is not None and brand_kit.accent:
        accent = brand_kit.accent

    trend_pack = str(doc.get("trend_pack") or "")
    pack = _resolve_pack(trend_pack)
    beats = _resolve_beats(doc, pool, repairs)
    voice, voice_ref = _resolve_voice(doc, brand_kit, repairs)
    _attach_lines(beats, voice, base)

    return Timeline(
        canvas=canvas,
        beats=beats,
        voice=voice,
        voice_ref=voice_ref,
        brand=brand,
        kit=brand_kit,
        format=str(doc.get("format") or ""),
        trend_pack=trend_pack,
        pack=pack,
        accent=accent,
        asset_clips=asset_clips,
        audio=_resolve_audio(doc, base, repairs, pack),
        caption_band=_resolve_caption_band(doc, repairs),
        repairs=repairs,
        source=source,
        base_dir=base,
        asset_paths=asset_paths,
    )


def load(path: str | Path) -> Timeline:
    """Read and validate a timeline JSON file.

    Relative asset and audio paths resolve against the file's own directory, so a
    job folder holding `timeline.json` next to its assets is self-contained and
    can be moved or re-rendered anywhere.
    """
    path = Path(path)
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise TimelineError(f"{path.name} is not valid JSON: {exc}") from exc
    return from_dict(doc, source=path)


def loads(text: str, *, base_dir: Path | None = None) -> Timeline:
    try:
        doc = json.loads(text)
    except json.JSONDecodeError as exc:
        raise TimelineError(f"not valid JSON: {exc}") from exc
    return from_dict(doc, base_dir=base_dir)


def to_dict(tl: Timeline) -> dict:
    """Serialise back to a document. Reloading the result must be a no-op.

    That is the actual contract, and it is testable: `from_dict(to_dict(tl))`
    produces the same beats, the same duration and — the part that is easy to get
    wrong — *zero* new repairs. Loaded images are dropped and the asset map is
    written back verbatim, because a document carrying `{"asset": "broll_02"}`
    with no map to resolve it against reloads as a video with no backdrops and a
    list of complaints.

    This is what makes the human-in-the-loop story work: an operator edits a beat,
    saves, re-renders, and gets their edit rather than their edit plus whatever
    the serialiser quietly lost.
    """
    doc: dict = {
        "brand": tl.brand,
        "format": tl.format,
        "trend_pack": tl.trend_pack,
        "ratio": tl.canvas.name,
        "fps": tl.canvas.fps,
    }
    if tl.accent:
        doc["accent"] = tl.accent
    if tl.asset_paths:
        doc["assets"] = dict(tl.asset_paths)
    if tl.caption_band != DEFAULT_CAPTION_BAND:
        doc["captions"] = {"band": tl.caption_band}
    if tl.audio.refs:
        doc["audio"] = {"duck": tl.audio.duck, **tl.audio.refs}
    if tl.voice_ref:
        doc["voice"] = tl.voice_ref

    doc["beats"] = []
    for beat in tl.beats:
        entry: dict = {
            "id": beat.id,
            "template": beat.template,
            "start": round(beat.start, 3),
            "end": round(beat.end, 3),
        }
        if beat.slots:
            entry["slots"] = beat.slots
        if beat.bg.asset:
            entry["bg"] = {"asset": beat.bg.asset, "fit": beat.bg.fit, "motion": beat.bg.motion}
        if beat.mark.named:
            # Written back whether or not it resolved, for the same reason an
            # asset reference is: the mark is what the author asked for, and a
            # tag they are in the middle of fixing must not be deleted from
            # their document by a load in between.
            entry["mark"] = {"asset": beat.mark.asset, "target": beat.mark.target,
                             "placement": beat.mark.placement}
            if beat.mark.offset != (0.0, 0.0):
                entry["mark"]["offset"] = [round(beat.mark.offset[0], 4),
                                           round(beat.mark.offset[1], 4)]
            if abs(beat.mark.scale - 1.0) > 1e-6:
                entry["mark"]["scale"] = round(beat.mark.scale, 4)
        if beat.asset_refs:
            entry["assets"] = dict(beat.asset_refs)
        if beat.accent:
            entry["accent"] = beat.accent
        if not beat.transition.is_cut:
            entry["transition_out"] = beat.transition_out
        if beat.locked:
            entry["locked"] = True
        if beat.say:
            entry["say"] = beat.say
        doc["beats"].append(entry)
    return doc
