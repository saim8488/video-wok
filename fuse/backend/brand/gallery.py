"""Directions: several finished candidates, each different in a way you chose.

Phase 5 built a reroll: press it and the document you were looking at becomes a
different document. It is a good tool and it has one bad property — you cannot
see the thing you gave up. Phase 10 made a gallery **the same reroll shown
N-up**: every candidate is `cast(sheet, variant=n, keep=<locked>)`, so a
candidate inherits every guarantee the reroll already has. Locked beats come
back identical across all of them, which makes "lock the hook, show me four
endings" the natural way to use it rather than a feature anybody had to add.

**Candidate 0 is the document you already have**, edits included, rather than a
re-cast at the current variant. Two reasons and the second is the real one: a
document that has been hand-edited cannot be reproduced by casting, so re-casting
it would quietly show you something that is not what is on screen; and choosing
is comparing, so the incumbent has to be in the line-up or the gallery is asking
you to leave what you have without showing it.

**Nothing here is applied to be shown.** Candidates are built in memory and
written under `gallery/<key>/`; the job's own document is untouched until
somebody adopts one, and adopting goes through the same `_replace` every other
change does. Same rule as the option grids, one level up — a surface that
half-applied a candidate in order to render it would be a second apply path with
none of the first one's refusals.

### Phase 14: why four options came back identical, and what varies now

A variant turns exactly two things: which plate sits behind each beat, and which
of two *equally good* templates draws it. Cast with no kit there are no plates,
and most copy fits exactly one template, so four variants of one brief were four
copies of one video — correct by every rule above and indistinguishable from a
broken button. So a candidate is now a **`Direction`**: a point on five axes,
each of which a person can switch on or off.

| Axis | What turns | Costs |
|---|---|---|
| `trend` | the trend pack: cuts, moves over stills, band, bed | nothing |
| `templates` | ties between templates that read the same copy | nothing |
| `plates` | which plate is behind each beat, and its move | nothing |
| `voice` | who speaks the lines | nothing until voiced |
| `structure` | the format, with the copy rewritten for it | one model call per format |

Trend and templates are on by default because they are the two that differ
with no kit at all (decided 2026-09-24). **Vary subtle** is `plates` alone, the
same video on different footage; **Vary strong** is `trend` + `templates`. Both
are presets over the same axes rather than new vocabulary.

**No two candidates are the same video.** Each is compared by `fingerprint()`
against everything already in the line-up, and a repeat is discarded and the
next step tried. Identity ignores labels — two documents that differ only in
which pack they *name* while wearing identical cuts are one video — and it
ignores the voice when nobody speaks. When the axes run out before the count
does, the gallery comes back short and says which axis would give more, rather
than padding the grid with something already on screen.

**What cannot vary is said before trying.** `available()` reads the probe cast's
`tied` and `plated` lists: an axis with nothing to turn comes back with the
reason ("the kit has no b-roll to rotate") so the UI can grey the switch out and
say why, instead of producing tiles that differ only in their captions.
"""
from __future__ import annotations

import copy as copy_mod
import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from brand import cast as cast_mod
from brand import timeline as timeline_mod
from brand import transitions as transitions_mod

# How many tiles a generate produces, the incumbent included. Four is the number
# the ask named, and the cost measurements are for four: casting is 0.18s each
# and a contact sheet 0.32s each at preview size, so a generate is a couple of
# seconds. It is a default rather than a constant because the caller decides.
DEFAULT_COUNT = 4

# The most anybody can ask for at once. Not a resource limit — a design one: a
# grid of twelve is a slot machine with a longer lever, and the affordance this
# lane is built around is choosing between things you can actually look at.
MAX_COUNT = 8

AXES = ("trend", "templates", "plates", "voice", "structure")
DEFAULT_AXES = ("trend", "templates")
PRESETS = {
    # The same video on different footage: plates and the moves over them.
    "subtle": ("plates",),
    # A different feel and different drawings for the same copy.
    "strong": ("trend", "templates"),
}
AXIS_LABELS = {
    "trend": "Trend",
    "templates": "Templates",
    "plates": "Backgrounds",
    "voice": "Voice",
    "structure": "Structure",
}

# How many steps along the axes to try before concluding they are exhausted.
# Every rotation here is short (four packs, a tie of two, a pool of a few
# plates), so by twenty-four steps every combination has come round several
# times; trying longer only re-finds candidates the fingerprint already refused.
MAX_STEPS = 24


class GalleryError(ValueError):
    """An axis, a preset or a base that does not exist."""


# ── A direction ─────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Direction:
    """One point on the axes. Everything a candidate is, apart from its locks.

    Stored beside each candidate as `direction.json` and adopted with it, so
    the job that takes a candidate can keep turning from where that candidate
    was: a reroll after adopting a Snap cut direction is still a Snap cut
    video, because the pack went into the job's sheet with the document.
    """

    pack: str = ""        # "" is no pack: the format's own cuts
    variant: int = 0      # the plate and move rotation
    ties: int = 0         # the template tie rotation
    voice: str = ""       # "" is the kit's or the lane's default
    format: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw) -> "Direction":
        raw = raw if isinstance(raw, dict) else {}

        def num(key):
            try:
                return max(0, int(raw.get(key) or 0))
            except (TypeError, ValueError):
                return 0

        return cls(pack=str(raw.get("pack") or ""), variant=num("variant"),
                   ties=num("ties"), voice=str(raw.get("voice") or ""),
                   format=str(raw.get("format") or ""))


def direction_of(sheet: dict, *, variant: int = 0, ties: int | None = None) -> Direction:
    """Where a job's sheet sits on the axes right now."""
    sheet = sheet if isinstance(sheet, dict) else {}
    return Direction(pack=str(sheet.get("trend_pack") or "").strip(),
                     variant=max(0, int(variant or 0)),
                     ties=max(0, int(variant if ties is None else ties)),
                     voice=str(sheet.get("voice") or "").strip(),
                     format=str(sheet.get("format") or "").strip())


def axes_for(axes=None, mode: str | None = None) -> tuple[str, ...]:
    """The axes a request asked for, in canonical order. Unknown names refused.

    Refused by name rather than ignored: a switch the server silently drops is
    a switch that lies, and an ignored `"backgrounds"` (the label, not the id)
    would come back as a gallery that varied the wrong thing.
    """
    if mode:
        if mode not in PRESETS:
            raise GalleryError(f"no preset {mode!r} (have: {', '.join(PRESETS)})")
        return PRESETS[mode]
    if axes is None:
        return DEFAULT_AXES
    if isinstance(axes, str):
        axes = [axes]
    asked = [str(a).strip() for a in axes if str(a).strip()]
    unknown = [a for a in asked if a not in AXES]
    if unknown:
        raise GalleryError(f"unknown axis {', '.join(repr(a) for a in unknown)} "
                           f"(have: {', '.join(AXES)})")
    return tuple(a for a in AXES if a in asked)


def _options_pack() -> list[str]:
    """No pack, then every installed pack. `_`-prefixed fixture packs excluded.

    A gate's `_demo_*` pack left on disk is somebody's crash, not a trend, and a
    direction dressed in one would put a fixture in front of a client.
    """
    from brand import packs as packs_mod

    return [""] + [p for p in packs_mod.names() if not p.startswith("_")]


def _options_voice() -> list[str]:
    from brand import voice as voice_mod
    from config import ORPHEUS_VOICES

    return [v for v in ORPHEUS_VOICES if voice_mod.known_voice(v)]


def _options_format(sheet: dict) -> list[str]:
    """Formats that can reach this video's length, fixtures excluded.

    Filtered by span because a structure that cannot stretch to the target is a
    direction that comes back a different length from every other tile, which
    reads as a different brief rather than a different shape for this one.
    """
    from brand import formats as formats_mod

    try:
        seconds = float(sheet.get("seconds") or 0)
    except (TypeError, ValueError):
        seconds = 0.0
    out = []
    for fmt in formats_mod.list_formats():
        if fmt.slug.startswith("_"):
            continue
        if seconds > 0:
            low, high = fmt.span({r.id: r.max for r in fmt.roles})
            if not (low <= seconds <= high):
                continue
        out.append(fmt.slug)
    return out


def _rotate(options: list[str], current: str, step: int) -> str:
    if not options:
        return current
    if current not in options:
        options = [current] + options
    return options[(options.index(current) + step) % len(options)]


def vary(base: Direction, axes, step: int, *, packs: list[str], voices: list[str],
         formats: list[str]) -> Direction:
    """The direction `step` places along the active axes from `base`.

    Every active axis moves by the same step. The rotations have different
    lengths (four packs, a tie of two), so stepping them together walks the
    combinations rather than the diagonal — and whatever repeats is caught by
    the fingerprint, not by arithmetic here.
    """
    return Direction(
        pack=_rotate(packs, base.pack, step) if "trend" in axes else base.pack,
        variant=base.variant + step if "plates" in axes else base.variant,
        ties=base.ties + step if "templates" in axes else base.ties,
        voice=_rotate(voices, base.voice, step) if "voice" in axes and voices else base.voice,
        format=_rotate(formats, base.format, step) if "structure" in axes else base.format,
    )


# ── A candidate ─────────────────────────────────────────────────────────────

@dataclass
class Candidate:
    """One complete document, ready to adopt, and the direction it came from."""

    direction: Direction
    sheet: dict
    doc: dict
    notes: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)
    # True for the one that is already the job's document. It is in the line-up
    # so that choosing means comparing, and it is marked so that adopting it can
    # be a no-op rather than a re-cast of something hand-edited.
    current: bool = False

    @property
    def key(self) -> str:
        return key_of(self.doc)

    @property
    def variant(self) -> int:
        return self.direction.variant

    @property
    def beats(self) -> list[dict]:
        return [b for b in self.doc.get("beats") or [] if isinstance(b, dict)]

    @property
    def seconds(self) -> float:
        return max((float(b.get("end") or 0) for b in self.beats), default=0.0)

    @property
    def cuts(self) -> list[str]:
        """The cut out of every beat but the last, as words. A still cannot show one."""
        return [str(b.get("transition_out") or transitions_mod.DEFAULT)
                for b in self.beats[:-1]]


def key_of(doc: dict) -> str:
    """A candidate's folder name: what it *is*, not which step produced it.

    Content-addressed for the reason thumbnails are. Candidates used to live in
    `gallery/<variant>/`, and a variant is not a document: lock a beat,
    regenerate, and variant 3 is a different video in the same folder — whose
    cached `preview.mp4` was then served as the new one's clip, because the
    clip cache asks only whether the file exists. A key that is the document's
    hash cannot go stale that way, and the same candidate coming back from a
    later generate finds its clip already rendered.
    """
    raw = json.dumps(doc, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha1(raw).hexdigest()[:12]


def fingerprint(doc: dict, default_voice: str = "") -> str:
    """What a viewer would see and hear. Two candidates with one of these are one video.

    Labels are dropped: `trend_pack` and `format` name decisions whose effects
    are already in the beats (the cuts, the moves, the band, the bed, the beat
    list), and two documents differing only in which pack they *name* are the
    same video wearing different captions. The voice is dropped when no beat
    speaks, because then it is heard nowhere — and when somebody does speak, a
    document naming no voice is read in `default_voice` (the kit's, else the
    lane's), so naming that voice explicitly is not a difference either.
    """
    doc = copy_mod.deepcopy(doc if isinstance(doc, dict) else {})
    doc.pop("trend_pack", None)
    doc.pop("format", None)
    beats = [b for b in doc.get("beats") or [] if isinstance(b, dict)]
    if not any(b.get("say") for b in beats):
        doc.pop("voice", None)
    else:
        doc["voice"] = doc.get("voice") or default_voice
    return json.dumps(doc, sort_keys=True, ensure_ascii=False)


# ── What can vary, before trying ────────────────────────────────────────────

def available(probe: cast_mod.Casting, sheet: dict, *, packs: list[str],
              voices: list[str], formats: list[str], restructure) -> dict[str, dict]:
    """Per axis: can it produce a different video from this sheet, and if not, why.

    Answered from the probe cast rather than discovered by casting N times and
    comparing, because the reason is the useful half. "Nothing varied" tells an
    operator the button is broken; "the kit has no b-roll to rotate" tells them
    what to upload.
    """
    out: dict[str, dict] = {}

    def put(axis: str, ok: bool, why: str = "") -> None:
        out[axis] = {"available": bool(ok), "why": "" if ok else why}

    put("trend", len(packs) > 1, "no trend packs are installed")

    put("templates", bool(probe.tied),
        "every unlocked beat's copy fits exactly one template, so there is no "
        "second drawing to switch to")

    if probe.plated:
        put("plates", True)
    elif probe.kit is None:
        put("plates", False, "this video has no brand kit, so there are no backdrops to "
                             "turn — pick a brand, or add b-roll on the Brands page")
    else:
        put("plates", False, f"no unlocked beat has a backdrop from kit "
                             f"{getattr(probe.kit, 'slug', '')!r} — add b-roll plates "
                             f"on the Brands page")

    speaks = any(isinstance(b, dict) and b.get("say") for b in probe.doc.get("beats") or [])
    if not speaks:
        put("voice", False, "no beat has a spoken line, so a voice would be heard nowhere")
    else:
        put("voice", len(voices) > 1, "only one voice is installed")

    if restructure is None:
        put("structure", False, "a different structure means rewriting the copy for it, "
                                "which needs the AI key")
    else:
        put("structure", len(formats) > 1,
            "no other format can reach this video's length")
    return out


# ── The line-up ─────────────────────────────────────────────────────────────

@dataclass
class Gallery:
    candidates: list[Candidate]
    axes: tuple[str, ...]
    available: dict[str, dict]
    # Why the line-up is shorter than asked, in sentences. Empty when it is not.
    short: list[str] = field(default_factory=list)


def build(sheet: dict, base_dir: Path, *, current: dict | None = None,
          origin: Direction | None = None,
          base: Direction | None = None, pinned: Candidate | None = None,
          axes=DEFAULT_AXES, count: int = DEFAULT_COUNT, keep: dict | None = None,
          kit=None, restructure=None) -> Gallery:
    """`count` candidates, the first being what you already have.

    `origin` is where the job itself sits on the axes (its sheet, variant and
    ties), and `base` is where the variations start from — the origin for a
    fresh generate, or a candidate's direction for Vary subtle/strong, in which
    case that candidate is `pinned` second in the line-up so the thing being
    varied stays on screen beside its variations.

    `keep` is the locked beats, passed straight through to `cast` — so a locked
    beat is byte-identical in every candidate, and the gallery is a comparison of
    the parts you did not pin rather than N unrelated videos.

    `restructure(sheet, format) -> sheet` rewrites the copy for another format.
    It is the only thing here that calls a model, it is passed in so this module
    never does, and None switches the structure axis off with a reason.

    A cast that fails is skipped rather than raised: one bad direction out of
    four is a smaller thing than an empty gallery, and the caller can see how
    many came back.
    """
    count = max(1, min(int(count), MAX_COUNT))
    axes = axes_for(axes)
    origin = origin or direction_of(sheet)
    base_sheet = dict(pinned.sheet if pinned is not None else sheet)
    base = base or (pinned.direction if pinned is not None else origin)
    if not base.format:
        base = Direction(**{**base.to_dict(), "format": str(base_sheet.get("format") or "")})

    packs = _options_pack()
    voices = _options_voice()
    formats = _options_format(base_sheet)

    probe = cast_mod.cast(_dressed(base_sheet, base), kit=kit, base_dir=base_dir,
                          variant=base.variant, ties=base.ties, keep=keep or {})
    avail = available(probe, base_sheet, packs=packs, voices=voices,
                      formats=formats, restructure=restructure)
    active = tuple(a for a in axes if avail[a]["available"])

    from brand import voice as voice_mod
    default_voice = getattr(probe.kit, "voice", "") or voice_mod.DEFAULT_VOICE
    if "voice" in active and not base.voice:
        # Rotate from the voice actually heard, or step one lands on it again.
        base = Direction(**{**base.to_dict(), "voice": default_voice})

    out: list[Candidate] = []
    seen: set[str] = set()
    if current is not None:
        out.append(Candidate(direction=origin, sheet=dict(sheet), doc=current, current=True))
        seen.add(fingerprint(current, default_voice))
    if pinned is not None and fingerprint(pinned.doc, default_voice) not in seen:
        out.append(pinned)
        seen.add(fingerprint(pinned.doc, default_voice))

    short: list[str] = []
    repeats = 0
    rewrites = 0
    step = 0
    while active and len(out) < count and step < MAX_STEPS:
        step += 1
        direction = vary(base, active, step, packs=packs, voices=voices, formats=formats)
        if direction == base:
            continue
        cand_sheet = _dressed(base_sheet, direction)
        if direction.format != base.format:
            # One model call per format, and never more than the line-up needs:
            # a rotation of eleven formats is not permission to make eleven.
            if rewrites >= count:
                continue
            rewrites += 1
            try:
                rewritten = restructure(cand_sheet, direction.format)
            except Exception as exc:          # noqa: BLE001 — a model failure is a note
                short.append(f"could not rewrite the copy as {direction.format}: {exc}")
                continue
            if not rewritten:
                continue
            cand_sheet = _dressed(rewritten, direction)
        try:
            casting = cast_mod.cast(cand_sheet, kit=kit, base_dir=base_dir,
                                    variant=direction.variant, ties=direction.ties,
                                    keep=keep or {})
        except cast_mod.CastError:
            continue
        doc = timeline_mod.to_dict(timeline_mod.from_dict(casting.doc, base_dir=base_dir))
        mark = fingerprint(doc, default_voice)
        if mark in seen:
            repeats += 1
            continue
        seen.add(mark)
        out.append(Candidate(direction=direction, sheet=cand_sheet, doc=doc,
                             notes=[str(n) for n in casting.notes],
                             kept=list(casting.kept)))

    if len(out) < count:
        short[:0] = _why_short(axes, active, avail, len(out), count, repeats)
    return Gallery(candidates=out, axes=axes, available=avail, short=short)


def _dressed(sheet: dict, direction: Direction) -> dict:
    """The sheet a direction casts: its pack and voice written in, nothing else.

    Written into the sheet rather than passed beside it so that adopting a
    candidate adopts them too — the sheet is what a later reroll re-casts, and
    a pack that lived only in the gallery would be undone by the next reroll.
    """
    out = dict(sheet)
    if direction.pack:
        out["trend_pack"] = direction.pack
    else:
        out.pop("trend_pack", None)
    if direction.voice:
        out["voice"] = direction.voice
    return out


def _why_short(axes, active, avail, have: int, count: int, repeats: int) -> list[str]:
    """The sentences for a line-up that came back short. The reason, and the fix."""
    lines: list[str] = []
    off = [a for a in axes if a not in active]
    for axis in off:
        lines.append(f"{AXIS_LABELS[axis]} cannot vary here: {avail[axis]['why']}.")
    if not active:
        lines.append("Nothing switched on can vary, so only what you have is shown.")
    else:
        lines.append(f"Only {have - 1} other direction{'' if have == 2 else 's'} "
                     f"differ{'s' if have == 2 else ''} on "
                     f"{', '.join(AXIS_LABELS[a] for a in active)}"
                     + ("; every other combination was a video already shown"
                        if repeats else "") + ".")
    more = [AXIS_LABELS[a] for a in AXES
            if a not in axes and avail.get(a, {}).get("available")]
    if more:
        lines.append(f"Turn on {' or '.join(more)} for more.")
    return lines


# ── Saying what differs ─────────────────────────────────────────────────────

def differences(candidates: list[Candidate]) -> dict[str, list[str]]:
    """What separates each candidate from the first, as short phrases, per key.

    The chips a card shows. It compares against the **first** candidate rather
    than against all of them pairwise: the first is the incumbent, the question
    an operator is asking is "what would change if I took this one", and an
    answer phrased against a notional average would be true of nothing on screen.

    Locked beats are never mentioned. They are identical by construction, and
    listing them as unchanged would bury the lines that are not.
    """
    if not candidates:
        return {}
    first = candidates[0]
    base = {b.get("id"): b for b in first.beats}
    out: dict[str, list[str]] = {first.key: []}

    for cand in candidates[1:]:
        lines: list[str] = []
        d, was = cand.direction, first.direction
        if d.format and d.format != was.format:
            lines.append(f"Structure: {_format_label(d.format)}")
        if d.pack != was.pack:
            lines.append(f"Trend: {_pack_label(d.pack)}" if d.pack else "No trend")
        voice = cand.doc.get("voice") or ""
        if voice != (first.doc.get("voice") or "") and any(b.get("say") for b in cand.beats):
            lines.append(f"Voice: {voice or 'the default'}")

        templates, plates, moves = [], [], []
        for beat in cand.beats:
            bid = beat.get("id")
            old = base.get(bid)
            if old is None:
                continue
            if beat.get("template") != old.get("template"):
                templates.append((bid, beat.get("template")))
            new_plate, old_plate = _plate(beat), _plate(old)
            if new_plate[0] != old_plate[0]:
                plates.append(bid)
            elif new_plate[1] != old_plate[1] and new_plate[0]:
                moves.append(bid)
        if templates:
            if len(templates) <= 2:
                lines.extend(f"{bid} as {_template_label(t)}" for bid, t in templates)
            else:
                lines.append(f"{len(templates)} templates changed")
        if plates:
            lines.append(f"{len(plates)} new backdrop{'s' if len(plates) != 1 else ''}")
        if moves:
            lines.append(f"{len(moves)} new move{'s' if len(moves) != 1 else ''}")
        if d.pack == was.pack and cand.cuts != first.cuts:
            lines.append("different cuts")
        if abs(cand.seconds - first.seconds) >= 0.05:
            lines.append(f"{cand.seconds:.1f}s")
        if not lines:
            # Unreachable through `build`, which refuses a repeat by fingerprint,
            # and worth saying rather than leaving blank if a caller assembles a
            # line-up by hand: two identical tiles deserve the reason.
            lines.append("identical to the current document")
        out[cand.key] = lines
    return out


def _plate(beat: dict) -> tuple[str, str]:
    """The (asset, move) pair a beat is wearing. The unit a reroll rotates.

    Both, never the asset alone: `_Wardrobe.backdrop` guarantees a repeated plate
    comes back with a different move, so a beat can be genuinely different while
    naming the same file. That is the same reason `brand_ui_demo` compares the
    asset specifically and not the whole beat — from the other direction.
    """
    bg = beat.get("bg")
    if not isinstance(bg, dict):
        return ("", "")
    return (str(bg.get("asset") or ""), str(bg.get("motion") or ""))


def _pack_label(slug: str) -> str:
    from brand import packs as packs_mod

    try:
        return packs_mod.load(slug).label or slug
    except packs_mod.PackError:
        return slug


def _format_label(slug: str) -> str:
    from brand import formats as formats_mod

    try:
        return formats_mod.load(slug).label or slug
    except formats_mod.FormatError:
        return slug


def _template_label(template_id) -> str:
    from brand import templates as templates_mod

    spec = templates_mod.spec(str(template_id or ""))
    return (spec or {}).get("label") or str(template_id)


def describe(cand: Candidate) -> dict:
    """What a card says about its own direction, independent of any other card."""
    return {
        "direction": cand.direction.to_dict(),
        "trend": {"id": cand.direction.pack, "label": _pack_label(cand.direction.pack)
                  if cand.direction.pack else "No trend"},
        "format": {"id": cand.direction.format,
                   "label": _format_label(cand.direction.format)},
        "voice": cand.doc.get("voice") or cand.direction.voice or "",
        "cuts": cand.cuts,
    }


def restructure_topic(sheet: dict) -> str:
    """The existing copy as a brief, for rewriting into another structure.

    The model is given what the video already says rather than the sentence it
    was first written from, because the sentence is gone — a job keeps its sheet
    and not its prompt — and because the copy is what the operator has since
    read and kept. It is asked to keep every fact and invent none: a direction
    is a different shape for this video, not a different video.
    """
    lines = ["Rewrite this short-form video for the structure described above.",
             "Keep every fact, number, product name, price and offer it already has,",
             "and invent no new claims. Only the shape changes.",
             "", "What the video says now, beat by beat:"]
    for role, value in (sheet.get("copy") or {}).items():
        for block in value if isinstance(value, list) else [value]:
            if not isinstance(block, dict):
                continue
            parts = []
            for key, text in block.items():
                if isinstance(text, (list, tuple)):
                    text = ", ".join(str(t) for t in text if str(t).strip())
                if str(text or "").strip():
                    parts.append(f"{key}: {text}")
            if parts:
                lines.append(f"- {role} | " + " | ".join(parts))
    return "\n".join(lines)
