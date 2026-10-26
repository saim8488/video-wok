"""Casting: a brief and a format become a timeline document.

This is the deterministic half of BRANDS.md's Phase 4. The model does two things
— it names a format and it writes copy — and everything else in the finished
document is derived here: beat count, durations, template ids, backdrop moves,
transitions, and which of the client's assets appears on which beat.

    {"brand": "northbound", "format": "problem-proof-offer", "ratio": "9:16",
     "seconds": 18,
     "copy": {
       "hook":  {"kicker": "nobody tells you", "line": "you store coffee wrong"},
       "proof": [{"value": "72%", "label": "of the aroma, gone in a week"},
                 {"title": "what kills it", "items": ["light", "air", "heat"]}],
       "offer": {"label": "Northbound Tin", "sub": "airtight, opaque, $24"}}}

**The cast sheet is narrower than the timeline, and that is its whole value.**
Everything in it is a name or a sentence. There is no template id, no duration,
no transition, no asset reference and no coordinate. Compare the timeline, which
does carry template ids and times: a timeline is what a *human* edits after
casting, and the difference between the two documents is exactly the set of
decisions a model should not be making from a sentence.

### Three derivations, and why each one is not the model's

| Derived | From | Why not the model |
|---|---|---|
| Template per beat | which slots the copy block fills | A block with `value` is a stat card and one with `items` is a bullet build. The model wrote the copy; asking it to also name the drawing is asking it to agree with itself. |
| Duration per beat | the format's weights, paced to a target | A model picking seconds produces a video whose length disagrees with its narration. Here the narration *sets* the target. |
| Asset per beat | the kit, by role, rotating | Only the caster knows what the client actually uploaded, what ingest rejected, and what the previous beat already used. |

### The contract

**A cast document loads with zero repairs.** That is the testable statement, and
it is the same shape as `timeline.to_dict`'s round-trip contract: if casting
emits something the loader has to correct, the caster is wrong, not the document.
It is why slots are filtered against the template here, why the last beat never
carries a transition, and why an asset that ingest rejected is never referenced.
`brand_cast_demo.check_clean()` enforces it.

Everything the caster could not honour is a `Note` instead — a role with no copy,
a kit with no b-roll, a target length the format cannot stretch to. Notes are the
caster's half of the same report the linter and the loader already produce, and
they are the interesting output: a clean render of a format that quietly dropped
two of the three proof points somebody wrote is the failure this pipeline exists
to make visible.
"""
from __future__ import annotations

import copy as copy_mod
from dataclasses import dataclass, field
from pathlib import Path

from brand import canvas as canvas_mod
from brand import formats as formats_mod
from brand import kit as kit_mod
from brand import packs as packs_mod
from brand import templates as templates_mod
from brand import timeline as timeline_mod
from brand import transitions as transitions_mod
from brand.formats import Format, Note, Placement

# Backdrop moves are rotated rather than fixed, because two beats of the same
# role, drawn by the same template, over two plates of the same product photo
# shoot are exactly what trips the duplicate-frame check. Varying the move is
# free and makes repeats read as a sequence instead of a stutter. A format that
# needs a specific move names it on the role and opts out of the rotation.
MOTION_CYCLE = ("push_in", "pan_left", "pull_out", "pan_right")

DEFAULT_RATIO = canvas_mod.DEFAULT_RATIO
DEFAULT_FPS = 30


class CastError(ValueError):
    """A sheet that cannot become a document."""


@dataclass
class Casting:
    """The document, the structure it came from, and what could not be honoured."""

    doc: dict
    format: Format
    placements: list[Placement] = field(default_factory=list)
    notes: list[Note] = field(default_factory=list)
    seconds: float = 0.0
    kit: object | None = None
    # Which reroll this is, and which beats it was not allowed to touch. Both are
    # part of the artifact: the variant is what makes a reroll reproducible, and
    # the kept list is what a UI shows to explain why half the grid did not move.
    variant: int = 0
    kept: list[str] = field(default_factory=list)
    # Which tie between equally good templates each beat took. Equal to `variant`
    # unless a caller turned the two apart — which Directions (Phase 14) does,
    # because "new backdrops" and "new templates" are separate axes a person can
    # switch on and off, and one counter cannot hold one still while the other
    # turns.
    ties: int = 0
    # What this cast *could* have turned, beat by beat: the unlocked beats whose
    # copy fits more than one template, and the unlocked beats wearing a plate
    # from the kit. A gallery reads these to say, before trying, that an axis has
    # nothing to vary — "the kit has no b-roll" is an answer, four identical tiles
    # are not.
    tied: list[str] = field(default_factory=list)
    plated: list[str] = field(default_factory=list)

    @property
    def beat_ids(self) -> list[str]:
        return [p.beat_id for p in self.placements]

    def summary(self) -> str:
        held = f", {len(self.kept)} locked" if self.kept else ""
        return (f"{self.format.slug}: {len(self.placements)} beats, "
                f"{self.seconds:.1f}s{held}, {len(self.notes)} note(s)")


# ── Copy ────────────────────────────────────────────────────────────────────

def _filled(value) -> bool:
    """Whether a copy value actually says something.

    Blank strings are treated as absent the same way `BeatTemplate.slot` treats
    them, because a model emitting `""` for a slot it had nothing for is routine
    and must not make an empty stat card look like a filled one.
    """
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple)):
        return any(_filled(v) for v in value)
    return value is not None


def _blocks(sheet: dict, fmt: Format, notes: list[Note]) -> dict[str, list[dict]]:
    """Normalise `copy` into role → list of blocks, dropping what has no home."""
    raw = sheet.get("copy")
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        notes.append(Note("copy", "must be an object keyed by role, ignored"))
        return {}

    out: dict[str, list[dict]] = {}
    for role_id, value in raw.items():
        if fmt.role(role_id) is None:
            notes.append(Note(f"copy.{role_id}",
                              f"format {fmt.slug!r} has no role {role_id!r} "
                              f"(it has {', '.join(fmt.role_ids)}), dropped"))
            continue
        items = value if isinstance(value, list) else [value]
        blocks = [b for b in items if isinstance(b, dict)]
        if len(blocks) != len(items):
            notes.append(Note(f"copy.{role_id}",
                              f"{len(items) - len(blocks)} entr(ies) are not objects, dropped"))
        blocks = [b for b in blocks if any(_filled(v) for v in b.values())]
        if blocks:
            out[role_id] = blocks
    return out


def _eligible(role, block: dict) -> list[str]:
    """The candidates this copy block satisfies, best fit first — and only the best.

    "Satisfied" is not enough on its own, because `needs` sets overlap. A block
    of `{value, label, note}` is a stat card, but `product_callout` needs only
    `label`, so it is *also* satisfied — and being earlier in `before-after`'s
    verdict role it used to win, silently. Every stat card in that format drew as
    a product callout with two thirds of its copy dropped, and the report said
    nothing because dropping unread slots is normal and the beat was not blank.

    So candidates are scored by **how much of the copy they actually read** and
    only the best-scoring ones come back. Writing more copy gets you the drawing
    that uses it, which is the intuition the whole derivation rests on: the model
    wrote the copy, and the copy names the drawing.

    Ties are kept in the role's preference order and are real — `bullet_build`
    and `ranked_list` both read exactly `{title, items}`. That tie is what a
    reroll rotates through, which is also why this returns a list rather than a
    winner: its length is how much choice a reroll has on this beat.
    """
    have = {k for k, v in block.items() if _filled(v)}
    scored = []
    for tid in role.templates:
        entry = templates_mod.spec(tid)
        if entry and set(entry["needs"]) <= have:
            scored.append((len(have & set(entry["slots"])), tid))
    if not scored:
        return []
    best = max(score for score, _ in scored)
    return [tid for score, tid in scored if score == best]


def _pick_template(role, block: dict, where: str, notes: list[Note],
                   variant: int = 0) -> str:
    """The candidate that best fits this copy block. See `_eligible` for "best".

    Falling through to the first candidate rather than raising is deliberate and
    is the one place casting is deliberately lossy: a role with copy that fits
    nothing still has to produce a beat, because the alternative is a missing
    beat in the middle of a paced video. The note says which slot is empty, and
    `lint.check_timeline` says it again after the frames exist.

    `variant` rotates within the candidates that fit equally well, which is what
    a reroll turns. It never widens the set: a block filling only `{items}` can
    be a bullet build or a ranked list and a reroll may swap them, but no amount
    of rerolling makes it a stat card with an empty value.
    """
    eligible = _eligible(role, block)
    if eligible:
        return eligible[variant % len(eligible)]

    have = {k for k, v in block.items() if _filled(v)}

    first = role.templates[0]
    entry = templates_mod.spec(first) or {"needs": []}
    missing = [s for s in entry["needs"] if s not in have]
    notes.append(Note(where,
                      f"copy fills {', '.join(sorted(have)) or 'nothing'}, which satisfies none "
                      f"of {', '.join(role.templates)} — using {first}, which will render with "
                      f"{', '.join(missing) or 'its required slot'} empty"))
    return first


def _slots(block: dict, template: str, where: str, notes: list[Note]) -> dict:
    """Copy filtered to what this template reads.

    The loader would drop unknown slots itself and report a repair; doing it here
    means a cast document loads clean, and the note lands against the *role*,
    which is the level the copy was written at.
    """
    entry = templates_mod.spec(template)
    known = entry["slots"] if entry else []
    out, dropped = {}, []
    for key, value in block.items():
        if key == SAY:
            continue                       # the spoken line: carried by `cast`, not a slot
        if key not in known:
            dropped.append(key)
            continue
        if not _filled(value):
            continue
        if isinstance(value, (list, tuple)):
            out[key] = [str(v) for v in value if _filled(v)]
        else:
            out[key] = value if isinstance(value, str) else str(value)
    if dropped:
        notes.append(Note(where,
                          f"copy key(s) {', '.join(sorted(dropped))} are not on {template} "
                          f"(it takes {', '.join(known)}), dropped"))
    return out


# ── Assets ──────────────────────────────────────────────────────────────────

# How far a clip may fall short of a beat before the caster starts preferring a
# different plate. Matches `lint.CLIP_FREEZE_SECONDS`: below it the freeze is a
# frame or two at the tail and invisible, and a caster that rejected a plate over
# it would reshuffle a whole video to avoid something nobody can see.
CLIP_SLACK_SECONDS = 0.15

# The copy-block key for the line spoken over a beat (Phase 12). It sits in the
# block beside the slots because the person writing the copy writes it, and it
# leaves the block before slot filtering because nothing draws it.
SAY = "say"


class _Wardrobe:
    """Picks assets out of a kit so no beat repeats the one before it.

    B-roll rotates and product shots do not, which is not an oversight. A
    backdrop is scenery — repeating it across beats is what makes two beats
    render the same frame — while the product is the *subject*, and rotating
    through three angles of it mid-spot reads as three different products.
    """

    def __init__(self, kit, notes: list[Note], variant: int = 0,
                 motions: tuple[str, ...] | list[str] = MOTION_CYCLE):
        self.kit = kit
        self.notes = notes
        # The rotation a role that names no move draws from. `MOTION_CYCLE`
        # unless a trend pack supplies its own; `packs._motions` refuses a
        # rotation of one, which is what keeps the pairing below able to frame a
        # repeated plate differently.
        self._moves = tuple(motions) or MOTION_CYCLE
        self._pools: dict[str, list[str]] = {}
        # `variant` starts the rotation somewhere else in the pool. It is the
        # whole of what a reroll turns on the asset side: the same copy over a
        # different plate with a different move is a different video, and it
        # costs no new vocabulary anywhere.
        self._variant = max(0, int(variant))
        self._cursor: dict[str, int] = {}
        self._warned: set[str] = set()
        self._motion_at = self._variant
        # Every (asset, move) pair already on screen. Not a set of assets: an
        # asset is allowed to come back once the pool is exhausted, but coming
        # back with the same move as well means the two beats are framed
        # identically and differ only by their copy.
        self._used: set[tuple[str, str]] = set()
        # Every (template, move) pair already on screen, for the same reason one
        # level up. Two *different* plates drawn by the same template under the
        # same move frame alike: the scrim flattens most of what tells two plates
        # apart, and what is left is the type and the move. The four-move default
        # never lined up with a role's template rotation, so this was invisible
        # until a trend pack's rotation of two or three did — a pack of
        # `hold, push_in` against `stat_card, bullet_build` wrapped in lockstep
        # and the duplicate-frame check caught step 2 and step 5. A preference,
        # not a rule: a rotation too short to honour it still has to pick.
        self._framed: set[tuple[str, str]] = set()
        self.last_backdrop: str | None = None

    def reserve(self, asset: str | None, motion: str, template: str = "") -> None:
        """Claim a pair that is already on screen and is not this cast's to pick.

        A locked beat survives a reroll untouched, so its plate and its move are
        spoken for before the caster starts. Without this the reroll is free to
        hand the beat next to it that exact pair back — two beats framed
        identically, which is the failure `backdrop()` pairs its two decisions
        to avoid, arriving through the one door that was still open.
        """
        if asset:
            self._used.add((asset, motion or ""))
            if template and motion:
                self._framed.add((template, motion))

    def skip(self, role: str, asset: str | None) -> None:
        """A locked beat is still wearing something: advance past it.

        Found by rerolling with two beats locked and watching half the grid come
        back identical. A locked beat does not call `backdrop()`, so it consumed
        no rotation step, and the shift `variant` had applied was cancelled
        exactly by the number of locked beats ahead of each pick — a kit of six
        plates rerolled two beats onto the plates they already had. A beat
        holding a plate has taken it out of the rotation whether or not this cast
        is the one that chose it.
        """
        pool = self._pool(role)
        if pool:
            self._cursor[role] = self._cursor.get(role, self._variant) + 1
        self._motion_at += 1
        if asset:
            self.last_backdrop = asset

    def _pool(self, role: str, *, moving: bool = True) -> list[str]:
        """The ids this role may draw from.

        Two pools per role, and the split is the same one `timeline._Pool` makes
        one layer down: **a backdrop may move and a foreground asset may not.**
        A clip behind the type is what Phase 6b built; a clip composited *over*
        the beat as a product shot is a different question nobody has answered,
        so it is left out rather than half-supported.
        """
        key = f"{role}:{'moving' if moving else 'still'}"
        if key not in self._pools:
            if self.kit is None:
                self._pools[key] = []
            else:
                # Only assets that survived ingest. Referencing a rejected one
                # would put its rejection reason in the render log as a loader
                # repair, which is Phase 3's gate reporting itself twice.
                available = [a for a in self.kit.by_role(role) if a.usable]
                kinds = ("image", "video") if moving else ("image",)
                self._pools[key] = [a.id for a in available if a.kind in kinds]
                skipped = [a.id for a in available if a.kind == "video"
                           and a.kind not in kinds]
                if skipped:
                    self.notes.append(Note(
                        f"kit {self.kit.slug}",
                        f"{len(skipped)} {role} clip(s) not used ("
                        f"{', '.join(sorted(skipped)[:4])}"
                        f"{'...' if len(skipped) > 4 else ''}) — a clip can be a "
                        f"backdrop but not a foreground asset, which composites as "
                        f"a still"))
        return self._pools[key]

    def _seconds(self, asset_id: str) -> float:
        """How long a clip runs, or 0 for a still. Stills never run out."""
        asset = self.kit.get(asset_id) if self.kit else None
        return asset.duration if asset else 0.0

    def _covers(self, asset_id: str, seconds: float) -> bool:
        length = self._seconds(asset_id)
        return length <= 0 or seconds <= 0 or length + CLIP_SLACK_SECONDS >= seconds

    def _empty(self, role: str, where: str) -> None:
        if role in self._warned:
            return
        self._warned.add(role)
        if self.kit is None:
            self.notes.append(Note(where, f"no brand kit loaded, so no {role} asset — "
                                          f"these beats render on their palette ground"))
        else:
            self.notes.append(Note(where, f"kit {self.kit.slug!r} has no usable {role} asset — "
                                          f"these beats render on their palette ground"))

    def backdrop(self, role: str, where: str, motion: str = "",
                 seconds: float = 0.0, template: str = "") -> tuple[str | None, str]:
        """An asset **and** the move over it, chosen together.

        Together rather than separately because they were separately, and it
        produced two identical beats. The asset pool rotates and the move cycled
        independently, so a kit with four b-roll plates and a cycle of four moves
        wrapped in lockstep: the fifth backdrop beat got the first plate *and*
        the first move back, framed exactly like the first beat and differing
        only by two small glyphs. The duplicate-frame check caught it, which is
        the check working, but the caster should not be handing it that.

        A pool smaller than the number of beats that want one is normal — a
        client gives you four plates and the format asks for six — so repeating
        an asset is allowed and noted. Repeating the pair is not.
        """
        pool = self._pool(role)
        if not pool:
            self._empty(role, where)
            return None, motion

        # The rotation is walked rather than indexed, because a clip can be too
        # short for *this* beat while being fine for the next one. Preference
        # order: not the plate we just used, and long enough to cover the beat.
        # Both are preferences and neither is a requirement — a kit with one
        # four-second plate still has to make a video.
        start = self._cursor.get(role, self._variant)
        index, pick = start, pool[start % len(pool)]
        for step in range(len(pool)):
            candidate = pool[(start + step) % len(pool)]
            if candidate == self.last_backdrop and len(pool) > 1:
                continue
            if not self._covers(candidate, seconds):
                continue
            index, pick = start + step, candidate
            break
        else:
            # Nothing covers it. Fall back to the old rule — anything but the
            # plate before this one — and say why the beat is going to freeze.
            if pick == self.last_backdrop and len(pool) > 1:
                index, pick = start + 1, pool[(start + 1) % len(pool)]
            if not self._covers(pick, seconds):
                self.notes.append(Note(
                    where,
                    f"clip {pick!r} runs {self._seconds(pick):.2f}s under a "
                    f"{seconds:.2f}s beat and no other {role} asset covers it — its "
                    f"last frame will hold at the tail"))
        self._cursor[role] = index + 1

        if self._seconds(pick) > 0:
            # **A clip's move is derived, a still's is chosen.** The move exists
            # because a locked-off still reads as a slide, which footage does not
            # do; panning over a shot that already moves is two gestures fighting.
            # The loader enforces this too — it is here as well so a cast document
            # loads with zero repairs, which is the contract.
            if motion and motion != timeline_mod.CLIP_MOTION:
                self.notes.append(Note(
                    where, f"format asks for a {motion!r} move here and the backdrop is "
                           f"a clip, so the footage supplies the move instead"))
            self._used.add((pick, timeline_mod.CLIP_MOTION))
            self._motion_at += 1
            return pick, timeline_mod.CLIP_MOTION

        if motion:
            # The format named the move as part of its structure, so it stands
            # even if it repeats. A format that pins a move is making a claim
            # the caster has no standing to overrule.
            move = motion
        else:
            moves = self._moves
            move = moves[self._motion_at % len(moves)]
            fallback: tuple[int, str] | None = None
            for step in range(len(moves)):
                candidate = moves[(self._motion_at + step) % len(moves)]
                if (pick, candidate) in self._used:
                    continue
                if template and (template, candidate) in self._framed:
                    # Acceptable, but only if nothing better turns up.
                    fallback = fallback or (step, candidate)
                    continue
                move = candidate
                self._motion_at += step
                break
            else:
                if fallback is not None:
                    move = fallback[1]
                    self._motion_at += fallback[0]
            self._motion_at += 1

        if pick in {a for a, _ in self._used} and role not in self._warned:
            self._warned.add(role)
            self.notes.append(Note(
                where,
                f"only {len(pool)} usable {role} asset(s) in the kit, so backdrops "
                f"start repeating here — they are given a different move so the "
                f"beats do not frame identically, but more {role} would be better"))
        self._used.add((pick, move))
        if template:
            self._framed.add((template, move))
        return pick, move

    def hold(self, role: str, where: str) -> str | None:
        """The one asset of a role that every beat wanting it shares."""
        pool = self._pool(role, moving=False)
        if not pool:
            self._empty(role, where)
            return None
        return pool[0]


def _ref(asset_id: str) -> str:
    """Kit assets are always written with their namespace.

    A bare name would resolve against the document's own `assets` map, which a
    cast document does not have — and if one were ever added, the same name in
    both pools would silently pick the wrong file.
    """
    return f"brand:{asset_id}"


def _bare(ref) -> str | None:
    """The kit-pool id inside a reference, or None if it names some other pool.

    The wardrobe deals in bare ids and documents carry namespaced ones. Only
    `brand:` is stripped: a local `assets` name is a different pool with a
    different lifetime, and treating the two as one is the trap that makes a
    document read a client's permanent kit for a one-off file.
    """
    if not isinstance(ref, str) or not ref.strip():
        return None
    return ref[len("brand:"):] if ref.startswith("brand:") else None


# ── Casting ─────────────────────────────────────────────────────────────────

def _asked_seconds(sheet: dict, base_dir: Path | None, notes: list[Note]) -> float | None:
    """How long the video was asked to be: the sheet, else the narration, else None.

    Resolved *before* the format is fitted, because a target length is one of the
    two inputs to the fit — a twelve-second target sheds beats a thirty-second
    one keeps. None means nothing said, and the fit's natural length is used.

    Preferring the narration when the sheet is silent is the reason
    `lint.check_timeline`'s audio-drift check passes by construction on a cast
    document. A model that writes copy and then guesses at a duration is guessing
    at something it can simply be told.
    """
    stated = sheet.get("seconds")
    if stated is not None:
        try:
            length = float(stated)
        except (TypeError, ValueError):
            notes.append(Note("seconds", f"{stated!r} is not a length, ignored"))
        else:
            if length > 0:
                return length
            # Zero and negatives get a note of their own rather than sharing the
            # unparseable one: they are a different mistake, and falling through
            # to the format's natural length without saying so produces a video
            # of a length nobody asked for.
            notes.append(Note("seconds", f"{stated!r} is not a length a video can "
                                         f"have, ignored"))

    audio = sheet.get("audio")
    if isinstance(audio, dict) and isinstance(audio.get("narration"), str):
        from brand import compose

        path = Path(audio["narration"])
        if not path.is_absolute() and base_dir is not None:
            path = base_dir / path
        spoken = compose.probe_duration(path) if path.exists() else None
        if spoken:
            return spoken
        notes.append(Note("audio", f"could not read the length of {path.name}, "
                                   f"pacing to the format's natural length instead"))
    return None


def _held(keep: dict | None) -> dict[str, dict]:
    """Locked beats, normalised to the duration form casting builds beats in.

    They arrive from a saved document, where `to_dict` has written absolute
    `start`/`end`. Casting works in durations and re-times the whole list, so a
    kept beat carrying absolute times would either be re-timed (undoing the lock)
    or left with times belonging to a different edit of the video. Same
    conversion `critique.apply` makes, for the same reason.
    """
    out: dict[str, dict] = {}
    for bid, raw in (keep or {}).items():
        if not isinstance(raw, dict):
            continue
        beat = copy_mod.deepcopy(raw)
        start, end = beat.pop("start", None), beat.pop("end", None)
        if beat.get("duration") is None:
            try:
                beat["duration"] = round(float(end) - float(start), 3)
            except (TypeError, ValueError):
                beat.pop("duration", None)
        beat["id"] = bid
        beat["locked"] = True
        out[bid] = beat
    return out


def cast(sheet: dict, *, kit=None, base_dir: Path | None = None,
         variant: int = 0, keep: dict | None = None,
         ties: int | None = None) -> Casting:
    """A cast sheet becomes a timeline document. Nothing here renders a pixel.

    `variant` and `keep` are the reroll, and between them they are the whole of
    it. Rerolling re-runs exactly the three derivations casting owns — which
    template draws a block, which plate sits behind it and how that plate moves,
    and how the seconds divide — over copy that has not changed. `variant` turns
    the first two; `keep` is beat id → the beat an operator locked, which is
    spliced back verbatim and re-derived for nothing.

    Rerolling deliberately cannot change what a reroll is not: not the copy, not
    the beat count, not the order. Those come from the sheet and the format, and
    a button that quietly rewrote them would be a second casting surface with no
    document to diff against.

    `ties` separates the two things `variant` turns. Left as None it follows
    `variant`, which is the reroll: both turn together. Directions set it on its
    own, so "vary the backdrops" can hold every template still and "vary the
    templates" can hold every plate still — see `gallery.Direction`.
    """
    if not isinstance(sheet, dict):
        raise CastError("a cast sheet must be an object")

    notes: list[Note] = []
    kept = _held(keep)
    ties = max(0, int(variant if ties is None else ties))
    tied: list[str] = []
    plated: list[str] = []

    slug = sheet.get("format")
    if not isinstance(slug, str) or not slug.strip():
        raise CastError(f"a cast sheet needs a \"format\". "
                        f"Available: {', '.join(formats_mod.names()) or 'none'}")
    try:
        fmt = formats_mod.load(slug.strip())
    except formats_mod.FormatError as exc:
        # Raises for the same reason an unknown template does: casting into some
        # other structure would produce a whole video of the wrong shape.
        raise CastError(str(exc)) from exc
    notes.extend(fmt.notes)

    brand = str(sheet.get("brand") or "").strip()
    if kit is None and brand:
        try:
            kit = kit_mod.load(brand)
        except FileNotFoundError:
            notes.append(Note(f"brand {brand}", "no kit on disk — the document names the "
                                                "brand but every beat renders without assets"))
    # A caller-supplied kit still has to be named in the document. Without the
    # slug the loader has no kit to resolve `brand:` against, and every asset
    # this caster placed comes back as a dangling-reference repair.
    if kit is not None and not brand:
        brand = getattr(kit, "slug", "")
    pack = _pack(sheet, notes)
    wardrobe = _Wardrobe(kit, notes, variant=variant,
                         motions=pack.motions if pack and pack.motions else MOTION_CYCLE)

    blocks = _blocks(sheet, fmt, notes)
    asked = _asked_seconds(sheet, base_dir, notes)
    placements = fmt.fit({r: len(b) for r, b in blocks.items()}, notes, seconds=asked)

    # Locked beats are claimed before anything is picked, so the free beats are
    # picking around them rather than into them.
    for beat in kept.values():
        bg = beat.get("bg")
        if isinstance(bg, dict):
            wardrobe.reserve(_bare(bg.get("asset")), str(bg.get("motion") or ""),
                             str(beat.get("template") or ""))
    stale = [bid for bid in kept if bid not in {p.beat_id for p in placements}]
    for bid in stale:
        # The sheet was edited between the lock and the reroll, so the beat that
        # was locked is not in this cast at all. Dropping it silently would be a
        # lock that stopped holding without saying so.
        notes.append(Note(f"beat {bid}", "was locked but this cast has no such beat "
                                         "— the lock no longer applies"))
        kept.pop(bid)

    seconds = asked if asked is not None else formats_mod.natural_seconds(placements)
    held = {i: kept[p.beat_id]["duration"]
            for i, p in enumerate(placements)
            if p.beat_id in kept and kept[p.beat_id].get("duration")}
    durations = formats_mod.pace([p.role.weight for p in placements], seconds, notes,
                                 held=held)

    # The cut out of each beat: the format's, re-dressed by the pack. Mapped over
    # the whole sequence at once, locked beats included, because a pack's
    # rotation counts ("every second cut is a whip") and a lock must not shift
    # which boundary is second. The locked beat itself keeps what it has.
    cuts = [p.role.transition_out or transitions_mod.DEFAULT for p in placements]
    if pack is not None:
        cuts = pack.restyle(cuts)

    beats: list[dict] = []
    for placement, length, cut in zip(placements, durations, cuts):
        role = placement.role
        where = f"beat {placement.beat_id}"

        locked = kept.get(placement.beat_id)
        if locked is not None:
            locked.setdefault("duration", length)
            beats.append(locked)
            if role.bg != "none":
                bg = locked.get("bg")
                wardrobe.skip(role.bg, _bare(bg.get("asset")) if isinstance(bg, dict) else None)
            continue

        pool = blocks.get(role.id, [])
        block = pool[placement.index] if placement.index < len(pool) else {}
        if not block:
            notes.append(Note(where, f"no copy for role {role.id!r}, the beat renders empty"))

        template = _pick_template(role, block, where, notes, variant=ties)
        if len(_eligible(role, block)) > 1:
            tied.append(placement.beat_id)
        if variant and len(_eligible(role, block)) <= 1 and role.bg == "none":
            # Nothing on this beat is a choice: one template its copy fits, and
            # no backdrop to move. It will come back identical from every reroll,
            # and an operator watching one tile never change deserves the reason
            # rather than a suspicion that the button is broken.
            notes.append(Note(where, "nothing here is a reroll's to change — one template "
                                     "fits this copy and the beat has no backdrop"))
        entry: dict = {
            "id": placement.beat_id,
            "template": template,
            "duration": length,
        }
        slots = _slots(block, template, where, notes)
        if slots:
            entry["slots"] = slots
        say = block.get(SAY)
        if isinstance(say, str) and say.strip():
            entry["say"] = " ".join(say.split())

        if role.bg != "none":
            asset, motion = wardrobe.backdrop(role.bg, where, role.motion, seconds=length,
                                              template=template)
            if asset:
                entry["bg"] = {"asset": _ref(asset), "fit": "cover", "motion": motion}
                wardrobe.last_backdrop = asset
                plated.append(placement.beat_id)

        if role.fg != "none":
            asset = wardrobe.hold(role.fg, where)
            if asset:
                entry["assets"] = {role.fg: _ref(asset)}

        # Never on the last beat: the loader drops a transition that has nothing
        # to cut to and reports a repair for it, and a cast document is supposed
        # to load without any.
        if cut and cut != transitions_mod.DEFAULT:
            entry["transition_out"] = cut
        beats.append(entry)

    if beats:
        beats[-1].pop("transition_out", None)

    doc: dict = {
        "brand": brand,
        "format": fmt.slug,
        # The pack that was *applied*, never the one that was asked for. An
        # unknown name was noted and ignored above, and writing it here anyway
        # would put a skin in the document that nothing in it wears.
        "trend_pack": pack.slug if pack is not None else "",
        "ratio": _ratio(sheet, notes),
        "fps": _fps(sheet, notes),
        "beats": beats,
    }
    accent = sheet.get("accent")
    if isinstance(accent, str) and accent.strip():
        doc["accent"] = accent.strip()
    voice = sheet.get("voice")
    if isinstance(voice, str) and voice.strip():
        # Checked here rather than left to the loader: a cast document loads with
        # zero repairs, and an unknown voice would be one.
        from brand import voice as voice_mod
        if voice_mod.known_voice(voice.strip()):
            doc["voice"] = voice.strip()
        else:
            notes.append(Note("voice", f"unknown voice {voice!r}, the kit's or the default "
                                       f"is used"))
    # Sheet, then pack, then format: by how close each decision sits to this job.
    band = sheet.get("captions") or (pack.captions if pack else "") or fmt.caption_band
    if isinstance(band, str) and band.strip():
        doc["captions"] = {"band": band.strip()}
    audio = dict(sheet.get("audio")) if isinstance(sheet.get("audio"), dict) else {}
    if pack is not None and pack.bed and not audio.get("bed"):
        # A bed the sheet names wins — it is a decision about this video. The
        # pack's `duck` travels with the pack's bed and only with it.
        audio["bed"] = pack.bed_ref
        audio.setdefault("duck", pack.duck)
    if audio:
        doc["audio"] = audio

    return Casting(doc=doc, format=fmt, placements=placements, notes=notes,
                   seconds=sum(durations), kit=kit,
                   variant=max(0, int(variant)), kept=sorted(kept),
                   ties=ties, tied=tied, plated=plated)


def _pack(sheet: dict, notes: list[Note]):
    """The trend pack the sheet names, or None.

    An unknown pack is a note and never a `CastError`, which is the opposite of
    an unknown format — and the difference is the error/repair line this whole
    lane draws. A format decides what appears, so casting into some other one
    would be a video of the wrong shape. A pack only decides how it feels, so
    casting without one is the same video with the format's own cuts: worse, not
    wrong.
    """
    slug = sheet.get("trend_pack")
    if not isinstance(slug, str) or not slug.strip() or slug.strip() == "none":
        return None
    try:
        pack = packs_mod.load(slug.strip())
    except packs_mod.PackError:
        notes.append(Note("trend_pack", f"no trend pack {slug.strip()!r} is installed, so the "
                                        f"format's own cuts and moves are used "
                                        f"(have: {', '.join(packs_mod.names()) or 'none'})"))
        return None
    notes.extend(Note(f"pack {pack.slug}: {n.where}", n.what) for n in pack.notes)
    return pack


def _ratio(sheet: dict, notes: list[Note]) -> str:
    value = sheet.get("ratio")
    if value is None:
        return DEFAULT_RATIO
    if isinstance(value, str) and value in canvas_mod.RATIOS:
        return value
    notes.append(Note("ratio", f"unknown ratio {value!r}, using {DEFAULT_RATIO}"))
    return DEFAULT_RATIO


def _fps(sheet: dict, notes: list[Note]) -> int:
    value = sheet.get("fps")
    if value is None:
        return DEFAULT_FPS
    try:
        fps = int(value)
    except (TypeError, ValueError):
        fps = 0
    if fps < 1:
        notes.append(Note("fps", f"{value!r} is not a frame rate, using {DEFAULT_FPS}"))
        return DEFAULT_FPS
    return fps


def build(sheet: dict, *, kit=None, base_dir: Path | None = None,
          variant: int = 0, keep: dict | None = None, ties: int | None = None):
    """Cast and load in one step: `(Timeline, Casting)`.

    Separate from `cast()` on purpose. Casting is pure dict work and testable
    without a kit on disk or an image decoder; loading opens every asset the
    document references. Keeping them apart is what lets a UI show a cast's notes
    before paying to resolve anything.
    """
    from brand import timeline as timeline_mod

    casting = cast(sheet, kit=kit, base_dir=base_dir, variant=variant, keep=keep, ties=ties)
    tl = timeline_mod.from_dict(casting.doc, base_dir=base_dir)
    return tl, casting
