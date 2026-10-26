"""Formats: the structure layer, authored by humans and stretched by machine.

BRANDS.md's four layers put **Format** between the BrandKit and the Timeline. A
format owns *structure* — how many beats, in what order, which template draws
each, how the runtime is shared out, where the copy goes. It owns no pixels, no
assets and no words. A human authors one; the model only ever names one.

That division is the whole point of the layer. Casting a brief straight to a
timeline would hand a model beat counts, durations, template ids, transitions and
asset placement all at once — five ways to produce a plausible video of the wrong
shape. With a format in between, the model writes copy and picks a name, and
every one of those five decisions is either declared once by a human or derived.

### Elastic, and what that actually means

A fixed format is useless in practice: the same "problem, proof, offer" structure
has to carry a 12-second cutdown and a 30-second spot, and the proof section is
one stat in one brief and three in the next. So a format stretches on two
independent axes, and they are independent on purpose:

- **Count.** Each role declares how many times it may appear (`min`..`max`). The
  copy decides where in that range it lands — three proof blocks make three proof
  beats. `min: 0` marks a role that drops out when the brief has nothing for it.
- **Time.** Roles carry a `weight`, not a duration. `pace()` divides a target
  length by weight and then clamps each beat into the range a beat can actually
  live in, redistributing what the clamp took. Nobody writes a number of seconds
  into a format, because the right number depends on the length of the video the
  format is being asked to fill.

`pace()` reports when the target is outside the range the beats can reach rather
than silently producing 0.4s beats or a 20-second hold. `span()` gives that range
up front, which is the useful half of the message: *this format spans 9-32s at
this beat count*.

### Discovery

Formats live in `backend/assets/formats/<slug>.json` and are discovered by glob,
the way `assets/presets/<category>/` already works — drop a file in, it appears.
A *file* rather than a folder, unlike a BrandKit: a kit is a folder because it
holds assets, while a format is only a document, and making somebody create a
directory to hold one JSON file adds a step to the thing this design wants
authored weekly.

### Where the error/repair line sits, again

Same split as `timeline.py`, applied to format authoring. A candidate template id
that does not exist is a *preference* that cannot be honoured, so it is dropped
with a note and the next candidate is used. A role left with no valid template at
all decides *what appears* and raises, because a format that cannot draw one of
its own beats is not a format.

### Save-as-format, the other direction — `from_timeline()`

BRANDS.md's flywheel: any timeline an operator hand-builds can be saved as a
format, so one-off creative for one client becomes stock for every client. That
is Tier 1 of the escalation ladder, and it is a *derivation*, not a copy — the
whole job is deciding what travels and what stays with the client.

What travels is structure: which roles exist and in what order, which templates
drew them, how many times each repeated, what share of the runtime each took,
where the backdrop and the foreground came from, and which cut led out. What
stays behind is everything that makes the document *that video*: the copy, the
asset references, the marks, the ratio, the accent, the frame rate, the absolute
times. A format holding any of those would be a format that only makes the video
it came from.

**Durations become weights, and that is the only lossy step that matters.** A
document says "2.9 seconds"; a format says "1.2 as much as the others", because
the format has to carry a twelve-second cutdown as well as the thirty-second spot
it was derived from. `pace()` run over the derived weights at the document's own
length reproduces its durations, which is the testable half of that claim.

**Nothing is invented.** A single-beat role comes back as `min: 1, max: 1` rather
than as a guessed range, and no role comes back optional, because a document
records what happened and never what could have been left out. The derivation
says so in a note: making a role optional and widening a repeat are exactly the
two edits an operator makes to the file afterwards, and that is the hour Tier 1
budgets for.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from config import ASSETS_DIR
from brand import templates as templates_mod
from brand import transitions as transitions_mod

FORMATS_DIR = ASSETS_DIR / "formats"

# What a role wants behind it and on top of it. Both are *pools*, not assets:
# the format says "a b-roll plate here", the caster picks which one, because only
# the caster knows what the client's kit actually contains and what the previous
# beat already used.
BG_SOURCES = ("broll", "product", "none")
FG_SOURCES = ("product", "logo", "none")

# The window a beat can live in. The floor is `lint.SHORT_BEAT_SECONDS` plus a
# little air — a paced beat that lands exactly on the lint threshold trips it on
# the next rounding — and the ceiling is the point at which a static composition
# stops being a beat and becomes a hold the viewer scrolls past.
MIN_BEAT_SECONDS = 1.35
MAX_BEAT_SECONDS = 6.0

# A format with no target length paces to this many seconds per unit of weight,
# so `weight: 1.0` is roughly one short sentence of narration. Only used when
# neither the sheet nor a narration track says how long the video should be.
SECONDS_PER_WEIGHT = 2.6


class FormatError(ValueError):
    """A format document that cannot produce beats as written."""


@dataclass
class Note:
    """Something a format or a fit corrected, on the record. Never swallowed."""

    where: str
    what: str

    def __str__(self) -> str:
        return f"{self.where}: {self.what}"


@dataclass
class Role:
    """One structural position in a format, and how many beats it may become."""

    id: str
    # Candidate templates in preference order. The caster picks the first whose
    # required slots the copy block actually fills, which is how one role draws a
    # stat card for `{value, label}` and a bullet build for `{items}` without the
    # model ever naming either.
    templates: list[str] = field(default_factory=list)
    bg: str = "broll"
    fg: str = "none"
    weight: float = 1.0
    min: int = 1
    max: int = 1
    # "" means the caster rotates the backdrop move, which is what keeps two
    # repeats of the same role from rendering near-identical frames. A format
    # names one only when the move is part of the structure.
    motion: str = ""
    transition_out: str = transitions_mod.DEFAULT

    @property
    def optional(self) -> bool:
        return self.min <= 0

    @property
    def repeatable(self) -> bool:
        return self.max > 1

    def beat_id(self, index: int, total: int) -> str:
        """`hook`, or `proof_2` when the role repeats.

        Role-derived ids are deliberate: they are the only place the role
        survives into the timeline, and they cost nothing. A `role` field on the
        beat would be a second source of truth that a hand edit could contradict,
        while an id is already understood to be a label an operator may change.
        """
        return self.id if total <= 1 else f"{self.id}_{index + 1}"


@dataclass
class Placement:
    """One concrete beat position, after a format has been fitted to some copy."""

    role: Role
    index: int
    total: int

    @property
    def beat_id(self) -> str:
        return self.role.beat_id(self.index, self.total)


@dataclass
class Format:
    """A named structure. Holds no assets, no copy and no durations."""

    slug: str
    label: str = ""
    description: str = ""
    roles: list[Role] = field(default_factory=list)
    # Skin defaults the trend-pack layer will eventually override. Recorded here
    # so a format can carry its own feel without a pack existing yet.
    caption_band: str = ""
    notes: list[Note] = field(default_factory=list)
    source: Path | None = None
    # Where the file came from (Phase 16): "stock" for the shipped library,
    # "video" for one saved from a finished video, "reference" for one measured
    # off a reel. The Formats page files them apart. Written by the two savers;
    # absent means stock, so the eleven shipped files need no edit.
    origin: str = "stock"

    @property
    def role_ids(self) -> list[str]:
        return [r.id for r in self.roles]

    def role(self, role_id: str) -> Role | None:
        return next((r for r in self.roles if r.id == role_id), None)

    @property
    def required_roles(self) -> list[str]:
        return [r.id for r in self.roles if not r.optional]

    def summary(self) -> dict:
        """What a model is shown when it picks a format. Names and counts only."""
        # Spanned at *maximum* copy, not minimum. A model reads this list to
        # choose a format for a target length, so the useful number is how far
        # the format can reach when it is given everything it will take —
        # spanning it at the minimum would advertise a ceiling the format beats.
        widest = {r.id: r.max for r in self.roles}
        return {
            "id": self.slug,
            "label": self.label,
            "description": self.description,
            "seconds": [round(s, 1) for s in self.span(widest)],
            "origin": self.origin,
            "roles": [
                {
                    "id": r.id,
                    "min": r.min,
                    "max": r.max,
                    # The union of every candidate's slots: the copy keys this
                    # role can accept. Which template gets used is derived from
                    # which of them the block fills, so the model is never told
                    # a template id at all.
                    "copy": _role_slots(r),
                    # The candidates behind that union, in preference order.
                    # A *model* should ignore this and write copy — the union is
                    # its surface. It is here for the brief form, which cannot
                    # ask a person to fill seven boxes belonging to three
                    # different drawings and hope they pick a consistent subset;
                    # it offers the shapes and shows one shape's slots. That is
                    # a filter on the form, not a field in the sheet: the caster
                    # still derives the template from the copy it receives.
                    "templates": list(r.templates),
                }
                for r in self.roles
            ],
        }

    # ── Elasticity ──────────────────────────────────────────────────────────

    def fit(self, counts: dict[str, int] | None = None,
            notes: list[Note] | None = None,
            seconds: float | None = None) -> list[Placement]:
        """Concrete beat positions for a given number of copy blocks per role.

        `counts` is what the brief supplied. Roles absent from it fall back to
        their minimum, so a format still produces its required spine from an
        empty brief. Counts outside `min`..`max` are clamped and reported —
        over-supply especially, because the extra blocks are copy somebody wrote
        that will not appear anywhere.

        `seconds` engages the second half of the elasticity: a cutdown shorter
        than the beats can hold **sheds beats** rather than pinning all of them
        at the floor. Ten beats squeezed into eight seconds is ten beats that
        each cut off their own entry animation, which is a worse video than six
        beats that land. Shedding is the difference between a format that
        stretches and one that merely scales.
        """
        notes = notes if notes is not None else []
        counts = counts or {}
        picked: list[tuple[Role, int]] = []

        for role in self.roles:
            asked = counts.get(role.id, role.min)
            n = max(role.min, min(role.max, asked))
            if asked > role.max:
                notes.append(Note(f"role {role.id}",
                                  f"{asked} copy blocks but the format takes at most "
                                  f"{role.max} — {asked - role.max} dropped"))
            elif asked < role.min:
                notes.append(Note(f"role {role.id}",
                                  f"{asked} copy blocks but the format needs {role.min} — "
                                  f"the missing beat renders with no copy"))
            picked.extend((role, i) for i in range(n))

        if seconds is not None:
            picked = self._shed(picked, seconds, notes)

        if not picked:
            raise FormatError(f"format {self.slug!r} fitted to no beats at all")
        return _renumber(picked)

    def _shed(self, picked: list[tuple[Role, int]], seconds: float,
              notes: list[Note]) -> list[tuple[Role, int]]:
        """Drop beats until the target length is reachable.

        **One rule: from the back, the last beat that is above what its role
        requires.** Formats are written front-loaded — the hook and the argument
        come first, and the sign-off is what a ten-second cutdown loses — so the
        latest beat the format did not insist on is the cheapest one to lose.
        The rule stops on its own at the required spine, because a role at its
        `min` is never a candidate.

        It was briefly two rules, repeats-above-min before optional roles, and
        the second could never fire: a role with `min: 0` and one beat is already
        above its minimum, so the single rule had matched it first. Two rules
        that select the same beat are one rule and a comment claiming otherwise.

        Every drop is a note, because every drop is copy somebody wrote that will
        not appear in the video. A cutdown that silently loses the CTA is the
        failure this reports its way out of.
        """
        counted: dict[str, int] = {}
        for role, _ in picked:
            counted[role.id] = counted.get(role.id, 0) + 1

        while len(picked) * MIN_BEAT_SECONDS > seconds + 1e-6:
            index = next((i for i in range(len(picked) - 1, -1, -1)
                          if counted[picked[i][0].id] > picked[i][0].min), None)
            if index is None:
                # Everything left is the format's required spine. `pace` reports
                # the shortfall; shedding one of these would be answering "make
                # it shorter" by deleting the offer.
                notes.append(Note("pacing",
                                  f"{seconds:.1f}s is shorter than what {self.slug}'s required "
                                  f"{len(picked)} beats can be — nothing left to drop"))
                break
            role = picked.pop(index)[0]
            counted[role.id] -= 1
            notes.append(Note(f"role {role.id}",
                              f"dropped a beat and its copy to reach {seconds:.1f}s — "
                              f"{len(picked)} beats left"))
        return picked

    def span(self, counts: dict[str, int] | None = None) -> tuple[float, float]:
        """Shortest and longest video this format can make from this much copy.

        The honest answer to "can this format be 45 seconds long", and the thing
        worth telling somebody instead of a shrug. The floor is the format shed
        to its required spine, the ceiling is every beat the copy asked for held
        as long as a beat can be held.
        """
        full = len(self.fit(counts, notes=[]))
        spine = max(1, sum(r.min for r in self.roles))
        return (spine * MIN_BEAT_SECONDS, full * MAX_BEAT_SECONDS)


def _renumber(picked: list[tuple[Role, int]]) -> list[Placement]:
    """Index each role's surviving beats from 1 again.

    After shedding, the third proof beat may be gone while the fourth survives,
    and `proof_1, proof_4` is a beat id an operator has to decode. Numbering is
    a label, not an identity, so it is assigned last from what actually remains.
    """
    totals: dict[str, int] = {}
    for role, _ in picked:
        totals[role.id] = totals.get(role.id, 0) + 1
    seen: dict[str, int] = {}
    out: list[Placement] = []
    for role, _ in picked:
        index = seen.get(role.id, 0)
        seen[role.id] = index + 1
        out.append(Placement(role=role, index=index, total=totals[role.id]))
    return out


def pace(weights: list[float], seconds: float,
         notes: list[Note] | None = None,
         held: dict[int, float] | None = None) -> list[float]:
    """Share `seconds` out by weight, clamped into the range a beat can live in.

    Straight proportional division is wrong at both ends: a ten-beat 12-second
    video gives every beat 1.2s, which is under the length a template needs to
    finish arriving, and a three-beat 30-second video gives each one ten seconds
    of held frame. So beats that hit a bound are pinned there and *removed from
    the division*, and the remaining time is re-divided over whatever is still
    free. Repeating that to a fixed point is what keeps the total exact.

    When everything is pinned and the total still misses the target, the target
    is outside what this many beats can express. The returned durations are the
    closest reachable ones and a note says so — the alternative is a video whose
    length silently disagrees with the narration it was cut to.

    `held` is index → a length that is not this function's to decide: a beat an
    operator locked, whose duration they either chose or looked at and kept. It
    is honoured **verbatim**, not clamped into `MIN..MAX` like a free beat,
    because clamping it back into the format's range is exactly the silent undo
    that locking exists to prevent. Held time comes off the target first and the
    free beats divide what is left, which is the same fixed-point loop with a
    smaller pot — so a reroll around a locked beat still totals the target.
    """
    notes = notes if notes is not None else []
    n = len(weights)
    if n == 0:
        return []

    weights = [w if w and w > 0 else 1.0 for w in weights]
    target = max(0.0, float(seconds))

    out = [0.0] * n
    free = set(range(n))
    remaining = target

    for i, length in (held or {}).items():
        if not 0 <= i < n:
            continue
        out[i] = max(0.0, float(length))
        free.discard(i)
        remaining -= out[i]
    # Held beats can outlast the whole target. Every free beat then pins at the
    # floor and the shortfall note below fires, which is the honest outcome: the
    # locks and the target disagree and only a person can say which gives.
    remaining = max(0.0, remaining)

    while free:
        total_w = sum(weights[i] for i in free)
        if total_w <= 0:
            break
        scale = remaining / total_w
        at_bound = []
        for i in sorted(free):
            d = weights[i] * scale
            if d < MIN_BEAT_SECONDS:
                out[i] = MIN_BEAT_SECONDS
                at_bound.append(i)
            elif d > MAX_BEAT_SECONDS:
                out[i] = MAX_BEAT_SECONDS
                at_bound.append(i)
        if not at_bound:
            for i in free:
                out[i] = weights[i] * scale
            break
        for i in at_bound:
            free.discard(i)
            remaining -= out[i]

    total = sum(out)
    if abs(total - target) > 0.05:
        loose = n - len([i for i in (held or {}) if 0 <= i < n])
        fixed = sum(out[i] for i in (held or {}) if 0 <= i < n)
        low = fixed + loose * MIN_BEAT_SECONDS
        high = fixed + loose * MAX_BEAT_SECONDS
        held_note = f" with {n - loose} of them held" if loose != n else ""
        notes.append(Note(
            "pacing",
            f"{target:.1f}s asked of {n} beats{held_note}, which span "
            f"{low:.1f}-{high:.1f}s — paced to {total:.1f}s instead"))
    return [round(d, 3) for d in out]


def natural_seconds(placements: list[Placement]) -> float:
    """How long this fit wants to be when nothing says otherwise."""
    return sum(p.role.weight * SECONDS_PER_WEIGHT for p in placements)


def _role_slots(role: Role) -> list[str]:
    """Every copy key any of a role's candidate templates would read."""
    seen: list[str] = []
    for tid in role.templates:
        entry = templates_mod.spec(tid)
        if entry is None:
            continue
        for slot in entry["slots"]:
            if slot not in seen:
                seen.append(slot)
    return seen


# ── Parsing and discovery ───────────────────────────────────────────────────

def _int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _float(value, default: float) -> float:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return default
    return f if f == f and abs(f) != float("inf") else default


def _parse_role(raw: dict, index: int, notes: list[Note]) -> Role:
    rid = str(raw.get("id") or f"beat{index + 1}").strip()
    where = f"role {rid}"

    raw_templates = raw.get("templates") or raw.get("template") or []
    if isinstance(raw_templates, str):
        raw_templates = [raw_templates]
    candidates: list[str] = []
    for tid in raw_templates:
        tid = str(tid)
        if tid not in templates_mod.REGISTRY:
            notes.append(Note(where, f"unknown template {tid!r}, dropped from the candidates"))
            continue
        if tid not in candidates:
            candidates.append(tid)
    if not candidates:
        # Unlike a bad candidate, this decides what appears. Substituting some
        # other template here would draw a beat whose copy belongs to a
        # different one, which is exactly what `timeline._resolve_beats` raises
        # over rather than repairs.
        raise FormatError(f"{where} has no usable template — "
                          f"had {list(raw_templates) or 'none'}")

    bg = str(raw.get("bg") or "broll")
    if bg not in BG_SOURCES:
        notes.append(Note(where, f"unknown bg source {bg!r}, using broll"))
        bg = "broll"

    fg = str(raw.get("fg") or "none")
    if fg not in FG_SOURCES:
        notes.append(Note(where, f"unknown fg source {fg!r}, using none"))
        fg = "none"

    motion = str(raw.get("motion") or "")
    if motion and motion not in templates_mod.BG_MOTIONS:
        notes.append(Note(where, f"unknown bg motion {motion!r}, letting the caster rotate"))
        motion = ""

    transition = str(raw.get("transition_out") or transitions_mod.DEFAULT)
    if not transitions_mod.known(transition):
        notes.append(Note(where, f"unknown transition {transition!r}, using a cut"))
        transition = transitions_mod.DEFAULT

    lo = max(0, _int(raw.get("min"), 1))
    hi = max(lo, _int(raw.get("max"), max(1, lo)))

    return Role(
        id=rid,
        templates=candidates,
        bg=bg,
        fg=fg,
        weight=max(0.05, _float(raw.get("weight"), 1.0)),
        min=lo,
        max=hi,
        motion=motion,
        transition_out=transition,
    )


def from_dict(doc: dict, *, slug: str = "", source: Path | None = None) -> Format:
    if not isinstance(doc, dict):
        raise FormatError("a format document must be an object")

    notes: list[Note] = []
    raw_roles = doc.get("roles") or doc.get("beats")
    if not isinstance(raw_roles, list) or not raw_roles:
        raise FormatError("a format needs a non-empty \"roles\" array")

    roles: list[Role] = []
    seen: set[str] = set()
    for index, raw in enumerate(raw_roles):
        if not isinstance(raw, dict):
            raise FormatError(f"role {index} is not an object")
        role = _parse_role(raw, index, notes)
        if role.id in seen:
            # Two roles with one id makes the beat ids collide and — worse — the
            # copy for one land on the other. A repeatable role is how a format
            # says "this happens twice".
            raise FormatError(f"duplicate role id {role.id!r}; "
                              f"use min/max to repeat a role instead")
        seen.add(role.id)
        roles.append(role)

    band = str(doc.get("captions") or doc.get("caption_band") or "")

    return Format(
        slug=slug or str(doc.get("id") or "unnamed"),
        label=str(doc.get("label") or slug or "Unnamed"),
        description=str(doc.get("description") or ""),
        roles=roles,
        caption_band=band,
        notes=notes,
        source=source,
        origin=str(doc.get("origin") or "stock") if doc.get("origin") in ORIGINS else "stock",
    )


# Where a format file came from. Anything else in the file reads as stock: the
# field only files a format on the Formats page and decides nothing about casting.
ORIGINS = ("stock", "video", "reference")


def load(slug: str) -> Format:
    path = FORMATS_DIR / f"{slug}.json"
    if not path.exists():
        raise FormatError(f"no format {slug!r} in {FORMATS_DIR}. "
                          f"Available: {', '.join(names()) or 'none'}")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise FormatError(f"format {slug!r} is unreadable: {exc}") from exc
    return from_dict(doc, slug=slug, source=path)


def names() -> list[str]:
    if not FORMATS_DIR.exists():
        return []
    return sorted(p.stem for p in FORMATS_DIR.glob("*.json"))


def list_formats() -> list[Format]:
    """Every format that loads. A broken one is skipped, not fatal.

    One unreadable file must not take the catalog down with it — the operator
    editing it is the same person about to cast a video with a different one.
    """
    out: list[Format] = []
    for slug in names():
        try:
            out.append(load(slug))
        except FormatError:
            continue
    return out


def catalog() -> list[dict]:
    """The model-facing list: pick one of these by id. No pixels, no templates."""
    return [f.summary() for f in list_formats()]


def ensure_dir() -> Path:
    FORMATS_DIR.mkdir(parents=True, exist_ok=True)
    return FORMATS_DIR


# ── Save as format ──────────────────────────────────────────────────────────
# The inverse of casting, and deliberately not in `cast.py`: casting needs a kit,
# a wardrobe and a copy sheet, while this needs none of them — it reads a
# document and writes a structure. The kit is optional here and only ever
# consulted to answer one question a document cannot ("is `brand:kitchen` b-roll
# or a product shot?"), which is why it arrives duck-typed rather than imported.

# A format lands on disk as `<slug>.json`, so the slug is a filename and is held
# to filename rules: lowercase, digits, single hyphens, no leading or trailing
# one. Not a cosmetic rule — `../x` and `CON` are both things an operator could
# type into a "save as" box.
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MAX_SLUG = 48

# Everything a beat carries that belongs to one video and never to a structure.
# Listed rather than left implicit because the failure it prevents is silent: a
# format that quietly kept `accent` or an asset id makes every video cast from it
# wear another client's colour.
PER_VIDEO_KEYS = ("slots", "assets", "mark", "accent", "locked", "start", "end", "duration")


@dataclass
class Derivation:
    """A format derived from one video, plus everything that did not travel."""

    doc: dict
    format: Format
    notes: list[Note]
    # role id -> how many beats it produced in the document it came from. What a
    # caller needs to re-fit the derived format and check it reproduces the
    # thing it was derived from, which is this derivation's only hard contract.
    counts: dict[str, int] = field(default_factory=dict)


def _role_of(beat_id: str) -> str:
    """`proof_2` -> `proof`. The inverse of `Role.beat_id`, and its only one.

    The role survives into a cast document as the beat id and nowhere else — see
    "Rejected: a `role` field on the beat" — so recovering it means undoing that
    one naming rule. An id that never went through it (`b1`, or something an
    operator typed) simply becomes a role of its own, which is the honest answer:
    a document of seven unrelated ids is a seven-role format.
    """
    match = re.match(r"^(.*?)_(\d+)$", beat_id.strip())
    return (match.group(1) or beat_id).strip() if match else beat_id.strip()


def _num_or_none(value) -> float | None:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if f == f and abs(f) != float("inf") else None


def _beat_seconds(raw: dict) -> float:
    """A beat's length from either spelling. `to_dict` writes start/end, `cast` duration."""
    duration = _num_or_none(raw.get("duration"))
    if duration is not None and duration > 0:
        return duration
    start, end = _num_or_none(raw.get("start")), _num_or_none(raw.get("end"))
    if start is not None and end is not None and end > start:
        return end - start
    return 0.0


def _bare_asset(ref) -> str | None:
    """A kit reference with its namespace stripped, or None for any other pool.

    Only `brand:` names the client's kit. A bare id addresses the document's own
    `assets` map — a different pool with a different lifetime — and a format has
    no business asking that pool what role something is, because the map goes
    away with the document.
    """
    if not isinstance(ref, str) or not ref.strip():
        return None
    ref = ref.strip()
    return ref[len("brand:"):] if ref.startswith("brand:") else None


def _asset_role(kit, ref) -> tuple[str, bool]:
    """(kit role, is a clip) for a backdrop reference. ("", False) when unknown."""
    asset_id = _bare_asset(ref)
    if not asset_id or kit is None:
        return "", False
    asset = getattr(kit, "assets", {}).get(asset_id)
    if asset is None:
        return "", False
    return str(getattr(asset, "role", "")), getattr(asset, "kind", "") == "video"


@dataclass
class _Run:
    """One role's beats, gathered while walking the document in order."""

    id: str
    # The role name before de-duplication. `id` may carry a `-b` suffix when the
    # same role comes back after another one; grouping has to compare the name,
    # or a re-appearance would join the run that was already renamed away from it.
    role: str = ""
    seconds: list[float] = field(default_factory=list)
    templates: list[str] = field(default_factory=list)
    bg_sources: list[str] = field(default_factory=list)
    still_motions: list[str] = field(default_factory=list)
    clip_backdrops: int = 0
    unknown_backdrops: int = 0
    no_backdrop: int = 0
    fg_roles: list[str] = field(default_factory=list)
    transitions: list[str] = field(default_factory=list)
    marks: int = 0


def _runs(beats: list[dict], kit, notes: list[Note]) -> list[_Run]:
    """Consecutive beats sharing a role, in document order.

    **Consecutive**, which is the whole subtlety. `from_dict` raises on two roles
    with one id — they would make the beat ids collide and land one role's copy
    on the other — so a document whose roles interleave (`hook, proof_1, offer,
    proof_2`, reachable by renaming a beat in the loupe) cannot become a format
    with two `proof` roles. It becomes `proof` and `proof-b`, with a note: the
    structure is preserved and the second run is visibly a separate position,
    which is what the document actually showed.
    """
    runs: list[_Run] = []
    used: set[str] = set()
    last_index = len(beats) - 1

    for index, raw in enumerate(beats):
        role = _role_of(str(raw.get("id") or "")) or f"beat{index + 1}"
        if runs and runs[-1].role == role:
            run = runs[-1]
        else:
            name = role
            letter = 1
            while name in used:
                letter += 1
                name = f"{role}-{chr(ord('a') + letter - 1)}"
            if name != role:
                # Suffixed rather than merged: merging two runs would reorder the
                # video, and two roles with one id is what `from_dict` raises on.
                notes.append(Note(f"role {role}",
                                  f"comes back later in the video after another role, which one "
                                  f"role cannot express — the second run is {name!r}"))
            used.add(name)
            run = _Run(id=name, role=role)
            runs.append(run)

        run.seconds.append(_beat_seconds(raw))

        template = str(raw.get("template") or "")
        if template and template not in run.templates:
            run.templates.append(template)

        bg = raw.get("bg")
        ref = bg.get("asset") if isinstance(bg, dict) else None
        if ref:
            source, is_clip = _asset_role(kit, ref)
            if source in BG_SOURCES and source != "none":
                run.bg_sources.append(source)
            else:
                # Either a kit role that is not a backdrop pool (a logo used as a
                # plate) or an asset the kit cannot resolve. Both become b-roll:
                # a format cannot say "the logo", and keeping the reference is
                # the one thing a format must never do.
                run.bg_sources.append("broll")
                run.unknown_backdrops += 1
            if is_clip:
                run.clip_backdrops += 1
            else:
                motion = str(bg.get("motion") or "")
                if motion:
                    run.still_motions.append(motion)
        else:
            run.no_backdrop += 1

        for fg_role in (raw.get("assets") or {}):
            if fg_role in FG_SOURCES and fg_role != "none" and fg_role not in run.fg_roles:
                run.fg_roles.append(str(fg_role))

        if isinstance(raw.get("mark"), dict) and raw["mark"].get("target"):
            run.marks += 1

        transition = str(raw.get("transition_out") or "")
        # The last beat of a document never carries one — the loader drops a
        # transition with nothing to cut to. Absence there is not evidence of a
        # cut, so it is not counted as one.
        if transition:
            run.transitions.append(transition)
        elif index != last_index:
            run.transitions.append(transitions_mod.DEFAULT)

    return runs


def _role_doc(run: _Run, mean_seconds: float, notes: list[Note]) -> dict:
    """One run of beats, as the role that would produce them again."""
    where = f"role {run.id}"
    count = len(run.seconds)

    role_mean = sum(run.seconds) / count if count and sum(run.seconds) else 0.0
    weight = round(role_mean / mean_seconds, 2) if mean_seconds > 0 and role_mean > 0 else 1.0
    doc: dict = {
        "id": run.id,
        "templates": list(run.templates) or [templates_mod.CATALOG[0]["id"]],
        "weight": max(0.05, weight),
    }
    if not run.templates:
        notes.append(Note(where, "no beat here named a template — the role falls back to "
                                 f"{doc['templates'][0]!r} and wants editing"))

    # Backdrop. A role whose beats disagree takes the majority: a format has one
    # pool per role, and a note is a better answer than picking silently.
    if run.bg_sources:
        ranked = Counter(run.bg_sources).most_common()
        doc["bg"] = ranked[0][0]
        if len(ranked) > 1:
            notes.append(Note(where, f"beats drew backdrops from {len(ranked)} pools "
                                     f"({', '.join(k for k, _ in ranked)}) — the role takes "
                                     f"{ranked[0][0]!r}"))
        if run.no_backdrop:
            notes.append(Note(where, f"{run.no_backdrop} of {count} beat(s) had no backdrop, "
                                     f"but the role will always get one"))
        if run.unknown_backdrops:
            notes.append(Note(where, f"{run.unknown_backdrops} backdrop(s) did not resolve to a "
                                     f"b-roll or product asset in the kit — the role asks for "
                                     f"b-roll"))
    else:
        doc["bg"] = "none"

    # The move, and the only derivation here that needs *two* beats to say
    # anything at all.
    #
    # A move on one beat is not evidence of a decision. The caster rotates
    # `cast.MOTION_CYCLE` for any role that does not name one, so a single-beat
    # role always shows exactly one move and always would, whether somebody chose
    # it or the rotation landed there. Recording it turns an arbitrary pick into
    # a structural constant and quietly removes the one thing a reroll had left
    # to change on that beat.
    #
    # Across a **repeat** the same rotation is the signal: consecutive beats of
    # one role get different moves by construction, so all of them sharing one
    # can only mean it was pinned. That is a decision, and it travels.
    #
    # Footage is excluded from the vote outright, on top of all of it: a clip's
    # move is always `timeline.CLIP_MOTION`, derived rather than chosen, so
    # recording it would pin `hold` on a role that gets a still next time and
    # take the movement off a beat nobody asked to be still.
    stills = len(run.still_motions)
    if stills > 1 and stills == count and len(set(run.still_motions)) == 1:
        doc["motion"] = run.still_motions[0]
    elif run.clip_backdrops:
        notes.append(Note(where, f"{run.clip_backdrops} beat(s) sat on footage, whose move is "
                                 f"derived rather than chosen — the role lets the caster pick "
                                 f"the move"))

    # Foreground. Dropped when no candidate template would draw it, because a
    # role declaring `fg: product` that no template draws attaches a picture to
    # every future beat and shows none of them — the invisible-asset failure,
    # manufactured once and inherited by every video cast from this format.
    drawn = {a for tid in doc["templates"] for a in templates_mod.draws(tid)}
    for fg_role in run.fg_roles:
        if fg_role in drawn:
            doc["fg"] = fg_role
            break
        notes.append(Note(where, f"a {fg_role} was attached here but none of "
                                 f"{', '.join(doc['templates'])} draws one — not carried over"))
    if len(run.fg_roles) > 1 and doc.get("fg"):
        notes.append(Note(where, f"beats attached {', '.join(run.fg_roles)} — a role has one "
                                 f"foreground pool, so it takes {doc['fg']!r}"))

    if count > 1:
        doc["min"], doc["max"] = 1, count

    if run.transitions:
        ranked = Counter(run.transitions).most_common()
        if ranked[0][0] != transitions_mod.DEFAULT:
            doc["transition_out"] = ranked[0][0]
        if len(ranked) > 1:
            notes.append(Note(where, f"beats cut out {len(ranked)} different ways "
                                     f"({', '.join(k for k, _ in ranked)}) — the role takes "
                                     f"{ranked[0][0]!r}"))

    if run.marks:
        notes.append(Note(where, f"{run.marks} beat(s) carried a mark stuck to a region of this "
                                 f"client's footage — a tag cannot travel to another client, so "
                                 f"no mark is saved"))
    return doc


def _described(beats: list[dict], seconds: float) -> str:
    """A factual default description. Says what it is, claims nothing about why."""
    length = f"about {seconds:.0f}s" if seconds > 0 else "an unpaced video"
    return (f"Saved from a finished video: {len(beats)} beats, {length}. "
            f"Edit this line to say when to reach for it.")


def from_timeline(doc: dict, *, slug: str, label: str = "", description: str = "",
                  kit=None) -> Derivation:
    """Derive a reusable format from one finished video. BRANDS.md's flywheel.

    `doc` is a timeline document — `job.doc`, or a `timeline.json` off disk. Not
    a loaded `Timeline`, so this costs no decoded pixels and works on a file.

    `kit` is optional and answers exactly one question: whether a backdrop
    reference names b-roll, a product shot or footage. Without it every backdrop
    is recorded as b-roll and said so in a note — which is right far more often
    than not, and is a note rather than a failure because a format derived from a
    kit that has since been deleted is still worth having.

    The returned `Derivation.format` is the document **parsed back through
    `from_dict`**, deliberately: a derivation that produced something the parser
    would complain about is a bug here, and running it through the same door
    every hand-authored file goes through is how that shows up now rather than
    the first time somebody casts against it.
    """
    if not isinstance(doc, dict):
        raise FormatError("a timeline document must be an object")
    slug = check_slug(slug)

    raw_beats = doc.get("beats")
    if not isinstance(raw_beats, list) or not raw_beats:
        raise FormatError("that document has no beats, so there is no structure to save")
    beats = [b for b in raw_beats if isinstance(b, dict)]
    if not beats:
        raise FormatError("that document's beats are not objects")

    notes: list[Note] = []
    if kit is None and any(_bare_asset((b.get("bg") or {}).get("asset"))
                           for b in beats if isinstance(b.get("bg"), dict)):
        notes.append(Note("assets", "no kit was loaded, so every backdrop is recorded as b-roll "
                                    "— check the roles if this video used product shots as "
                                    "plates"))

    runs = _runs(beats, kit, notes)
    lengths = [s for run in runs for s in run.seconds if s > 0]
    mean_seconds = sum(lengths) / len(lengths) if lengths else 0.0
    if not lengths:
        notes.append(Note("pacing", "no beat had a length, so every role weighs the same"))

    roles = [_role_doc(run, mean_seconds, notes) for run in runs]

    # Said once for the whole document rather than once per role, because on an
    # ordinary five-role spot it is true of four of them and five identical notes
    # read as five problems. See `_role_doc` for why one beat cannot say.
    #
    # Only the single-backdrop roles. A repeat whose beats used *different* moves
    # is the rotation doing its job and needs no note — it would fire on almost
    # every document, which is how a report stops being read.
    rotating = [run.id for run, role in zip(runs, roles)
                if len(run.still_motions) == 1 and not role.get("motion")]
    if rotating:
        notes.append(Note("backdrop moves",
                          f"{', '.join(rotating)} each drew one backdrop, which cannot say "
                          f"whether the move was chosen or was the caster's rotation — so they "
                          f"rotate. Add \"motion\" to a role in the file if its move was "
                          f"deliberate"))

    out: dict = {
        "id": slug,
        "label": label.strip() or slug.replace("-", " ").capitalize(),
        "description": description.strip() or _described(beats, sum(lengths)),
        "roles": roles,
    }
    captions = doc.get("captions")
    band = str(captions.get("band") or "") if isinstance(captions, dict) else ""
    if band and band != "none":
        out["captions"] = band

    # A pack's skin is already dissolved into the beats by the time anybody saves
    # — the cuts are the pack's cuts and the band may be the pack's band — and a
    # document cannot say which of them the format chose and which the pack
    # re-dressed. Saved as they stand, because they are what this video did;
    # said out loud, because the next pack applied to the saved format re-dresses
    # cuts that were already a pack's, and the file is where to put them back.
    pack = str(doc.get("trend_pack") or "").strip()
    if pack:
        notes.append(Note("trend pack", f"this video wore the {pack!r} pack, so the cuts and "
                                        f"caption band saved here are that pack's — edit "
                                        f"\"transition_out\" on the roles if the format "
                                        f"should cut its own way"))

    # Said once, plainly, because it is the whole hand-editing brief. A derived
    # format is rigid by construction — it records what one video did — and the
    # two edits that turn it into a *format* are widening a repeat and marking
    # the roles a cutdown may lose.
    notes.append(Note("structure",
                      "every role is required and repeats are capped at what this video used; "
                      "set \"min\": 0 on the roles a cutdown may lose and raise \"max\" on the "
                      "ones that should stretch"))

    dropped = sorted({k for b in beats for k in PER_VIDEO_KEYS if k in b}
                     - {"start", "end", "duration"})
    if dropped:
        notes.append(Note("this video", f"{', '.join(dropped)} stayed with the video — a format "
                                        f"carries structure, never copy or a client's assets"))

    fmt = from_dict(out, slug=slug)
    notes.extend(fmt.notes)
    counts = {run.id: len(run.seconds) for run in runs}

    # The contract, checked here rather than left to the gate: fitted to the
    # counts it was derived from, the format has to produce the beats it was
    # derived from. Anything else means a run was mis-grouped, and the operator
    # would otherwise find out by casting.
    produced = [p.beat_id for p in fmt.fit(counts, notes=[])]
    original = [str(b.get("id") or "") for b in beats]
    if produced != original:
        notes.append(Note("structure",
                          f"re-casting this format gives beats {', '.join(produced)} where the "
                          f"video had {', '.join(original)} — the ids differ, the shape does not"))
    return Derivation(doc=out, format=fmt, notes=notes, counts=counts)


def check_slug(slug: str) -> str:
    """The slug is a filename, so it is held to filename rules.

    Case and surrounding space are **normalised** — `" Before-After "` is the
    same file as `before-after`, and there is no second thing it could have
    meant. Everything else raises. The line is the one this package draws
    everywhere: a difference that changes nothing is repaired, and a difference
    that could mean two things is refused rather than guessed at. `Has Spaces`
    could be `has-spaces` or `has_spaces`, so the operator says which.

    The display name is not at stake either way: `label` carries whatever they
    typed, and the slug is only ever a filename and a picker id.
    """
    slug = str(slug or "").strip().lower()
    if not slug:
        raise FormatError("a format needs a name to save under")
    if len(slug) > MAX_SLUG:
        raise FormatError(f"{slug!r} is longer than {MAX_SLUG} characters")
    if not SLUG_RE.match(slug):
        raise FormatError(f"{slug!r} is not a usable name — lowercase letters, digits and single "
                          f"hyphens only, as in 'before-after'")
    return slug


def save(doc: dict, *, overwrite: bool = False) -> Path:
    """Write a derived format to `assets/formats/<id>.json`.

    Refuses to overwrite by default, and that is not politeness: the formats that
    ship with the repo live in this folder alongside whatever an operator saves,
    and "save as" is one keystroke away from replacing the workhorse every other
    job casts against.
    """
    slug = check_slug(str(doc.get("id") or ""))
    ensure_dir()
    path = FORMATS_DIR / f"{slug}.json"
    if path.exists() and not overwrite:
        raise FormatError(f"a format called {slug!r} already exists — save it under another "
                          f"name, or say to replace it")
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path
