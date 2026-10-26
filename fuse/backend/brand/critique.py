"""The critique pass: show the model six frames, take a patch, keep the better one.

BRANDS.md puts this at the agentic edge of a deterministic middle — *"render 6
keyframes at 270x480, show the model, let it revise the document. A bad revision
is discarded and the original kept — impossible in an agent loop."* That last
clause is the entire reason this module exists, and it is a claim about control
flow, not about prompting.

In an agent loop the model's action *is* the state change: by the time you can
see that beat 7 got worse, beat 7 is already worse and the only way back is
another action. Here the model emits a patch, the patch is applied to a copy, and
both documents are linted. The winner is chosen by a rule, in Python, after the
fact. A revision that adds errors never reaches the render.

### The vocabulary is deliberately smaller than the timeline's

An edit may change copy, swap the template, swap the backdrop, change the
transition, retime a beat, or drop one. It may not introduce a beat, reorder
beats, touch the audio mix, or set anything the timeline schema does not already
expose. Those are omissions with reasons: a new beat has no copy, no assets and
no place in the pacing the format computed, and reordering is a structural
decision that belongs to the format layer, one level up.

### Retiming rewrites the whole sequence as durations

`to_dict` emits absolute `start`/`end` per beat. Editing one beat's length in
that form means editing every subsequent pair by hand, and getting one wrong
produces a video of a plausible but incorrect length — the failure the `xfade`
chain was rejected over in BRANDS.md. So `apply()` converts the beat list to
durations first and lets the loader lay them end to end. It is the same reason
`cast` emits durations and never times.

### Locked beats

`locked` is Phase 5's lock-and-reroll affordance, and this is where it acquires
teeth: an edit against a locked beat is refused and reported rather than applied.
An operator who locked their hook and asked for a revision meant it.
"""
from __future__ import annotations

import copy as copy_mod
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw

from brand import compose, draw, lint
from brand import mark as mark_mod
from brand import templates as templates_mod
from brand import timeline as timeline_mod
from brand import transitions as transitions_mod

# Keyframes shown to the model. Six is BRANDS.md's number: enough to judge
# structure and pacing, cheap enough to be worth doing before a full render.
STILL_COUNT = 6

# Every field an edit may touch. Anything else in an edit object is refused by
# name, because a silently ignored key is a revision the model believes it made.
#
# `assets` arrived with the workspace, where the client's kit is a rail you drag
# from rather than a dropdown. Dropping a plate on a beat was always expressible
# — that is a `bg` edit — but dropping the *product* on one had no vocabulary at
# all, so the drop either had to be refused everywhere or invented on the spot in
# the UI. It is here instead, which keeps the one apply path and the locked-beat
# refusal that comes with it.
# `mark` arrived with match-move, and it is the second key after `assets` whose
# whole difficulty is that the edit is legal or not depending on what the beat
# *will* have: a mark needs footage under it, and the plate it sticks to often
# arrives in the same edit object.
# `say` arrived with narration (Phase 12). It is copy — the line spoken over the
# beat — so it is as editable as a slot, by an operator and by a revision, and
# refused on a locked beat by the same one check.
EDIT_KEYS = ("beat", "copy", "template", "bg", "assets", "mark", "transition_out",
             "seconds", "say", "drop")

# What an edit may say about a mark. `offset` and `scale` are in here because a
# drift correction is a person looking at the frame and saying "down a bit" —
# the one numeric thing in this vocabulary, bounded, and dropped from anything a
# model sends by `author.filter_revision`.
MARK_KEYS = ("asset", "target", "placement", "offset", "scale")


@dataclass
class Score:
    """What the linter found, reduced to something two documents can be sorted by."""

    errors: int = 0
    warnings: int = 0
    # Loader repairs are a subset of the warnings — they are reported as
    # warnings by `check_timeline` — and are counted separately only so a report
    # can say "the revision introduced four repairs" rather than "four warnings".
    repairs: int = 0

    @property
    def key(self) -> tuple[int, int]:
        return (self.errors, self.warnings)

    def worse_than(self, other: "Score") -> bool:
        return self.key > other.key

    def __str__(self) -> str:
        return f"{self.errors} error(s), {self.warnings} warning(s)"


def score(issues: list[lint.Issue]) -> Score:
    return Score(
        errors=sum(1 for i in issues if i.severity == "error"),
        warnings=sum(1 for i in issues if i.severity == "warning"),
        repairs=sum(1 for i in issues if i.kind == "repair"),
    )


@dataclass
class Verdict:
    """The outcome of one critique round. `doc` is always the document to keep."""

    accepted: bool
    reason: str
    doc: dict
    timeline: object
    before: Score
    after: Score | None = None
    applied: list[str] = field(default_factory=list)
    refused: list[str] = field(default_factory=list)
    issues_before: list[lint.Issue] = field(default_factory=list)
    issues_after: list[lint.Issue] = field(default_factory=list)

    def summary(self) -> str:
        verb = "accepted" if self.accepted else "discarded"
        tail = f" -> {self.after}" if self.after is not None else ""
        return (f"revision {verb}: {len(self.applied)} edit(s) applied, "
                f"{len(self.refused)} refused, {self.before}{tail}. {self.reason}")


# ── What the model is shown ─────────────────────────────────────────────────

def packet(tl, *, issues: list[lint.Issue] | None = None) -> dict:
    """Everything the model needs to critique a document, and nothing else.

    Copy, timing and asset *names* — never paths, never pixel geometry. A model
    asked to fix a layout it cannot measure invents coordinates, which is the
    failure the whole template library exists to prevent. What it can usefully
    judge from six frames is copy, pacing and repetition, so that is what it is
    given, alongside the linter's findings so it is not re-deriving mechanical
    facts by eye.
    """
    found = lint.check_timeline(tl) if issues is None else issues
    return {
        "format": tl.format,
        "brand": tl.brand,
        "ratio": tl.canvas.name,
        "seconds": round(tl.duration, 2),
        "beats": [
            {
                "id": b.id,
                "template": b.template,
                "seconds": round(b.duration, 2),
                "copy": dict(b.slots),
                # The spoken line, beside the copy it has to agree with. A
                # revision may rewrite it with a `say` edit; its measured length
                # is the operator's to fit, so only the text is shown.
                "say": b.say,
                "bg": b.bg.asset,
                # Named because it changes what an edit to this beat may say: a
                # clip supplies its own move, so a revision proposing one would
                # be rewritten by the loader and reported as a repair — a
                # revision the model believes it made, which is the thing the
                # closed vocabulary exists to prevent.
                "bg_is_clip": b.bg.is_clip,
                "assets": dict(b.asset_refs),
                "transition_out": b.transition_out,
                "locked": b.locked,
            }
            for b in tl.beats
        ],
        "findings": [
            {"beat": i.element, "kind": i.kind, "severity": i.severity, "message": i.message}
            for i in found
        ],
        # The closed vocabularies, restated in the packet rather than in a
        # prompt. A model told what it may say cannot invent a template id, and
        # the list is generated from the registry, so it cannot go stale.
        "vocabulary": {
            "templates": [
                {"id": t["id"], "copy": t["slots"], "needs": t["needs"]}
                for t in templates_mod.CATALOG
            ],
            "transitions": transitions_mod.names(),
            "edits": list(EDIT_KEYS),
        },
    }


def contact_sheet(tl, count: int = STILL_COUNT, columns: int = 3,
                  cell_w: int = 270) -> Image.Image:
    """The keyframes, labelled with their timecode — what a human reviews.

    Deliberately the same frames `packet` describes, at the size BRANDS.md
    specifies. A contact sheet a person looks at that does not match what the
    model was shown makes every disagreement about the critique unresolvable.
    """
    stills = compose.stills(tl, count)
    cell_h = round(cell_w * tl.canvas.height / tl.canvas.width)
    pad, label_h = 10, 26
    rows = (len(stills) + columns - 1) // columns

    sheet = Image.new("RGB",
                      (columns * cell_w + (columns + 1) * pad,
                       rows * (cell_h + label_h) + (rows + 1) * pad),
                      (16, 16, 18))
    d = ImageDraw.Draw(sheet)
    font = draw.load_font(18)

    for index, (t, frame) in enumerate(stills):
        col, row = index % columns, index // columns
        x = pad + col * (cell_w + pad)
        y = pad + row * (cell_h + label_h + pad)
        sheet.paste(frame.convert("RGB").resize((cell_w, cell_h), Image.LANCZOS), (x, y))
        beat = _beat_at(tl, t)
        d.text((x, y + cell_h + 5), f"{t:5.2f}s  {beat}", font=font, fill=(196, 198, 206))
    return sheet


def _beat_at(tl, t: float) -> str:
    for beat in tl.beats:
        if beat.start <= t < beat.end:
            return beat.id
    return tl.beats[-1].id if tl.beats else ""


# ── Applying a revision ─────────────────────────────────────────────────────

def _as_durations(doc: dict) -> dict:
    """Rewrite every beat as a duration, dropping absolute times. See the header."""
    out = copy_mod.deepcopy(doc)
    for beat in out.get("beats") or []:
        if not isinstance(beat, dict):
            continue
        start, end = beat.pop("start", None), beat.pop("end", None)
        if beat.get("duration") is None:
            try:
                length = float(end) - float(start)
            except (TypeError, ValueError):
                length = None
            beat["duration"] = round(length, 3) if length and length > 0 else None
        if beat["duration"] is None:
            beat.pop("duration")
    return out


def apply(doc: dict, revision: dict, *,
          clips: set[str] | frozenset[str] = frozenset()) -> tuple[dict, list[str], list[str]]:
    """Apply a revision to a copy of a document. Pure dict surgery, no pixels.

    Returns the new document, what was applied, and what was refused with a
    reason. Refusals are never silent: a model that believes it fixed beat 4 and
    a document where beat 4 is untouched is how a critique loop converges on
    nothing while reporting progress.

    `clips` is the set of asset references that name footage rather than a still
    — `Timeline.clip_refs()`. It is passed in rather than derived here because
    only a loaded document knows: `brand:kitchen` says nothing about what
    `kitchen` is, and the answer lives in the kit. Without it this function still
    works and simply cannot tell the difference, which is the right degradation
    for a caller that has no kit to ask.
    """
    out = _as_durations(doc)
    beats = out.get("beats") or []
    by_id = {b.get("id"): b for b in beats if isinstance(b, dict)}
    applied: list[str] = []
    refused: list[str] = []

    edits = revision.get("edits") if isinstance(revision, dict) else None
    if not isinstance(edits, list):
        return out, applied, ["revision has no \"edits\" array"]

    dropping: list[str] = []
    for index, edit in enumerate(edits):
        if not isinstance(edit, dict):
            refused.append(f"edit {index} is not an object")
            continue
        bid = edit.get("beat")
        target = by_id.get(bid)
        if target is None:
            refused.append(f"edit {index}: no beat {bid!r} in this timeline")
            continue
        if target.get("locked"):
            refused.append(f"beat {bid}: locked, left alone")
            continue

        unknown = [k for k in edit if k not in EDIT_KEYS]
        if unknown:
            refused.append(f"beat {bid}: {', '.join(sorted(unknown))} "
                           f"is not something an edit can change")

        if edit.get("drop"):
            dropping.append(bid)
            applied.append(f"beat {bid}: dropped")
            continue

        if "template" in edit:
            tid = edit["template"]
            if tid in templates_mod.REGISTRY:
                # Slots are re-filtered against the new template below by the
                # loader's own rules; carrying copy that the new template does
                # not read would be a repair on the revised document.
                entry = templates_mod.spec(tid)
                kept = {k: v for k, v in (target.get("slots") or {}).items()
                        if k in entry["slots"]}
                target["template"] = tid
                if kept:
                    target["slots"] = kept
                else:
                    target.pop("slots", None)
                applied.append(f"beat {bid}: template -> {tid}")
            else:
                refused.append(f"beat {bid}: unknown template {tid!r}")

        if "copy" in edit:
            # Checked against the template the beat will HAVE rather than the
            # one it had: a `template` edit in the same object has already been
            # written to `target` above, so this reads the post-edit value. The
            # order matters and is the reason the template branch comes first —
            # an edit that switches to `bullet_build` and fills `items` in one
            # object is the ordinary case, not an exotic one.
            #
            # Copy for a slot the template cannot draw used to be accepted here,
            # reported as applied, and then dropped by `_resolve_slots` on the
            # next load — so `apply` answered "beat problem: copy label" with an
            # empty refusal list and a byte-identical document. That is the
            # failure this module refuses unknown *edit keys* by name to avoid,
            # arriving through the slot dimension instead: a revision the model
            # believes it made, and a critique loop that converges on nothing
            # while reporting progress.
            patch = edit["copy"]
            if isinstance(patch, dict):
                entry = templates_mod.spec(target.get("template"))
                # None for a template that is not in the registry, which is
                # already refused above. Nothing is known about its slots, so
                # nothing is refused for not being one.
                legal = set(entry["slots"]) if entry else None
                slots = dict(target.get("slots") or {})
                landed: list[str] = []
                illegal: list[str] = []
                for key, value in patch.items():
                    blank = value in (None, "")
                    if legal is not None and key not in legal and not blank:
                        illegal.append(key)
                        continue
                    # Blanking a slot the template cannot draw stays allowed on
                    # purpose. It is how both the loupe and a model switching
                    # template clear copy carried over from the previous one,
                    # and there is nothing to silently ignore in a request to
                    # remove something that is not there.
                    if blank:
                        if slots.pop(key, None) is not None:
                            landed.append(key)
                    else:
                        slots[key] = value
                        landed.append(key)
                if illegal:
                    refused.append(
                        f"beat {bid}: {', '.join(sorted(illegal))} "
                        f"{'is' if len(illegal) == 1 else 'are'} not a slot "
                        f"{target.get('template')!r} draws")
                # Written only when something landed, so a fully refused copy
                # edit leaves the beat untouched — including not growing an
                # empty `slots` key it did not have.
                if landed:
                    target["slots"] = slots
                    applied.append(f"beat {bid}: copy {', '.join(sorted(landed))}")
            else:
                refused.append(f"beat {bid}: copy must be an object")

        # Remembered across the `bg` branch below: a mark is stuck to a target
        # measured in *this* plate, so swapping the plate takes the mark with it.
        plate_before = (target.get("bg") or {}).get("asset")

        if "bg" in edit:
            # Three forms, and the object one exists because `bg` names a field
            # with three parts. The move over a plate is chosen *with* the plate
            # at cast time, which is right for a caster deciding both — but it
            # left an operator looking at a pan they could not change without
            # swapping the plate, and Phase 6's option grid renders all five
            # moves next to each other, so there has to be a way to take one.
            #
            # Not an escape hatch: `motion` and `fit` are closed vocabularies,
            # checked here by name rather than left to the loader. The loader
            # would degrade an unknown move to the default and report a repair,
            # which is right for a document arriving from disk and wrong for an
            # edit — an edit that silently becomes a different edit is the thing
            # refusing unknown keys by name exists to prevent.
            value = edit["bg"]
            if value in (None, "", "none"):
                target.pop("bg", None)
                applied.append(f"beat {bid}: backdrop removed")
            elif isinstance(value, str):
                bg = dict(target.get("bg") or {})
                bg["asset"] = value
                bg.setdefault("fit", "cover")
                bg.setdefault("motion", templates_mod.DEFAULT_BG_MOTION)
                if value in clips:
                    # Not a refusal: nobody asked for a move here. The default is
                    # this function's own answer to a question the edit did not
                    # pose, and footage answers it better.
                    bg["motion"] = timeline_mod.CLIP_MOTION
                target["bg"] = bg
                applied.append(f"beat {bid}: backdrop -> {value}")
            elif isinstance(value, dict):
                bg = dict(target.get("bg") or {})
                changed, bad = [], []
                for key in ("asset", "motion", "fit"):
                    if key not in value:
                        continue
                    text = value[key]
                    if key == "motion" and text not in templates_mod.BG_MOTIONS:
                        bad.append(f"unknown backdrop move {text!r}")
                        continue
                    if key == "fit" and text not in templates_mod.BG_FITS:
                        bad.append(f"unknown backdrop fit {text!r}")
                        continue
                    bg[key] = text
                    changed.append(f"{key} -> {text}")

                # Checked after the loop because it depends on both keys at once:
                # the move is refused against the plate the beat will *have*,
                # which is usually the one arriving in this same edit. Same
                # ordering rule as copy against a new template.
                #
                # Refused by name rather than quietly rewritten. The loader does
                # rewrite it — that is right for a document arriving from disk —
                # but an edit reporting `motion -> pan_left` as applied, over a
                # clip that will hold still, is an edit that silently became a
                # different edit.
                if bg.get("asset") in clips and "motion" in value:
                    if bg["motion"] != timeline_mod.CLIP_MOTION:
                        bad.append(f"{value['motion']!r} is a move over a clip, and "
                                   f"footage supplies its own")
                        changed = [c for c in changed if not c.startswith("motion ")]
                    bg["motion"] = timeline_mod.CLIP_MOTION
                extra = sorted(k for k in value if k not in ("asset", "motion", "fit"))
                if extra:
                    bad.append(f"{', '.join(extra)} is not part of a backdrop")
                refused += [f"beat {bid}: {b}" for b in bad]
                if not bg.get("asset"):
                    refused.append(f"beat {bid}: a backdrop move needs a backdrop — "
                                   f"this beat has no plate to move over")
                elif changed:
                    bg.setdefault("fit", "cover")
                    bg.setdefault("motion", templates_mod.DEFAULT_BG_MOTION)
                    target["bg"] = bg
                    applied.append(f"beat {bid}: backdrop {', '.join(changed)}")
            else:
                refused.append(f"beat {bid}: bg must be an asset name, an object of "
                               f"asset/motion/fit, or \"none\"")

        # A mark is stuck to a target in *this* plate. Swap the plate and the
        # target it was measured against is not on screen any more, so the mark
        # goes with it — said out loud rather than left behind to report a repair
        # on every load for the rest of the document's life. It is the one place
        # an edit removes something nobody named, and the alternative is a beat
        # carrying a mark that cannot draw and cannot be seen to be the reason.
        if target.get("mark") and (target.get("bg") or {}).get("asset") != plate_before:
            target.pop("mark", None)
            applied.append(f"beat {bid}: mark dropped — its footage changed")

        if "assets" in edit:
            # Which roles exist is the timeline's business; which of them this
            # template actually *draws* is the catalog's, and both are checked
            # against the template the beat will **have** — this branch runs
            # after the `template` one for the same reason the copy branch does.
            # Dropping a product on a beat and switching it to `product_callout`
            # in the same edit is the ordinary case, not an exotic one.
            # An asset attached to a template that ignores it is the empty-slot
            # failure with a picture instead of a sentence: it loads clean, lints
            # clean everywhere else, renders, and never appears.
            value = edit["assets"]
            if not isinstance(value, dict):
                refused.append(f"beat {bid}: assets must be an object of "
                               f"{'/'.join(timeline_mod.ASSET_ROLES)} -> asset name")
            else:
                attached = dict(target.get("assets") or {})
                drawn = templates_mod.draws(target.get("template") or "")
                changed, bad = [], []
                for role, ref in value.items():
                    if role not in timeline_mod.ASSET_ROLES:
                        bad.append(f"{role!r} is not an asset role "
                                   f"({', '.join(timeline_mod.ASSET_ROLES)})")
                        continue
                    if ref in (None, "", "none"):
                        # Removing is always allowed, for the same reason blanking
                        # a slot the template cannot draw is: there is nothing to
                        # silently ignore in a request to take something away, and
                        # it is how a template change clears what it left behind.
                        if attached.pop(role, None) is not None:
                            changed.append(f"{role} removed")
                        continue
                    if role not in drawn:
                        who = [t["id"] for t in templates_mod.CATALOG
                               if role in (t.get("assets") or [])]
                        bad.append(f"{target.get('template')} does not draw a {role} — "
                                   f"{' or '.join(who) or 'no template'} does")
                        continue
                    attached[role] = str(ref)
                    changed.append(f"{role} -> {ref}")
                refused += [f"beat {bid}: {b}" for b in bad]
                if changed:
                    if attached:
                        target["assets"] = attached
                    else:
                        target.pop("assets", None)
                    applied.append(f"beat {bid}: {', '.join(changed)}")

        if "mark" in edit:
            # Refused **here** rather than left to the loader, for the reason the
            # move-over-a-clip check above documents: `job.edit` saves
            # `to_dict(from_dict(revised))`, so a correction the loader makes is
            # gone by the time anything reads the document while the edit still
            # reports the uncorrected version as applied. A mark stuck to a beat
            # with no footage under it is exactly that shape of lie.
            #
            # It runs after `bg` for the same reason `copy` runs after
            # `template`: the plate a mark needs usually arrives in the same
            # object, and the check has to be against the beat the edit produces.
            value = edit["mark"]
            if value in (None, "", "none"):
                # Removing is always allowed, the same as blanking a slot or
                # taking an asset off a beat: there is nothing to silently ignore
                # in a request to take something away.
                target.pop("mark", None)
                applied.append(f"beat {bid}: mark removed")
            elif not isinstance(value, dict):
                refused.append(f"beat {bid}: mark must be an object of "
                               f"{'/'.join(MARK_KEYS)}, or \"none\"")
            else:
                spec = dict(target.get("mark") or {})
                changed, bad = [], []
                for key in MARK_KEYS:
                    if key not in value:
                        continue
                    got = value[key]
                    if key == "placement" and got not in mark_mod.PLACEMENTS:
                        bad.append(f"unknown mark placement {got!r} "
                                   f"({', '.join(mark_mod.PLACEMENTS)})")
                        continue
                    if key == "offset":
                        pair = got if isinstance(got, (list, tuple)) and len(got) == 2 else None
                        if pair is None or any(not isinstance(v, (int, float)) or
                                               abs(v) > mark_mod.MAX_NUDGE for v in pair):
                            bad.append(f"offset must be a [dx, dy] pair within "
                                       f"{mark_mod.MAX_NUDGE:g} of the target")
                            continue
                        got = [float(pair[0]), float(pair[1])]
                    if key == "scale":
                        if (not isinstance(got, (int, float))
                                or not mark_mod.MIN_SCALE <= got <= mark_mod.MAX_SCALE):
                            bad.append(f"scale must be between {mark_mod.MIN_SCALE:g} "
                                       f"and {mark_mod.MAX_SCALE:g}")
                            continue
                        got = float(got)
                    spec[key] = got
                    changed.append(f"{key} -> {got}")
                extra = sorted(k for k in value if k not in MARK_KEYS)
                if extra:
                    bad.append(f"{', '.join(extra)} is not part of a mark")

                plate = (target.get("bg") or {}).get("asset")
                if not spec.get("asset") or not spec.get("target"):
                    bad.append("a mark needs both an asset and a target")
                elif plate not in clips:
                    # `clips` is empty for a caller with no kit to ask, and this
                    # then refuses every mark. That is the right degradation: the
                    # alternative is accepting one against a plate nobody could
                    # confirm is footage, which is the case this check exists for.
                    bad.append(f"a mark needs footage to stick to and "
                               + (f"{plate} is a still" if plate
                                  else "this beat has no backdrop"))
                refused += [f"beat {bid}: {b}" for b in bad]
                if not bad and changed:
                    spec.setdefault("placement", mark_mod.DEFAULT_PLACEMENT)
                    target["mark"] = spec
                    applied.append(f"beat {bid}: mark {', '.join(changed)}")

        if "say" in edit:
            line = edit["say"]
            if line is None or (isinstance(line, str) and not line.strip()):
                if target.pop("say", None) is not None:
                    applied.append(f"beat {bid}: line removed")
            elif isinstance(line, str):
                target["say"] = " ".join(line.split())
                applied.append(f"beat {bid}: line")
            else:
                refused.append(f"beat {bid}: say must be the text of a line")

        if "transition_out" in edit:
            name = edit["transition_out"]
            if transitions_mod.known(name):
                target["transition_out"] = name
                applied.append(f"beat {bid}: transition -> {name}")
            else:
                refused.append(f"beat {bid}: unknown transition {name!r}")

        if "seconds" in edit:
            try:
                length = float(edit["seconds"])
            except (TypeError, ValueError):
                length = 0.0
            if length >= timeline_mod.MIN_BEAT_SECONDS:
                target["duration"] = round(length, 3)
                applied.append(f"beat {bid}: {length:.2f}s")
            else:
                refused.append(f"beat {bid}: {edit['seconds']!r} is below the "
                               f"{timeline_mod.MIN_BEAT_SECONDS}s floor")

    if dropping:
        keep = [b for b in beats if b.get("id") not in dropping]
        if keep:
            out["beats"] = keep
        else:
            # The loader raises on an empty beats array, and a revision that
            # deletes the video is not a revision worth having a verdict about.
            refused.append("refused to drop every beat")
            applied = [a for a in applied if not a.endswith(": dropped")]

    # A transition on what is now the last beat has nothing to cut to and would
    # come back as a repair, which would count against the revision for a fault
    # the revision did not commit.
    if out.get("beats"):
        out["beats"][-1].pop("transition_out", None)
    return out, applied, refused


def review(doc: dict, revision: dict, *, base_dir: Path | None = None,
           render_frames: bool = True) -> Verdict:
    """Lint both documents and keep the better one. The whole point of the module.

    `render_frames=True` by default even though it costs one preview frame per
    beat: the duplicate-beat check is the *only* one that catches a model
    resolving a critique by making two beats say the same thing, and a critique
    pass is precisely when that happens.

    A tie is accepted. The revision was asked for, it did no measurable harm, and
    the things it improves — a clumsy line, a repeated word — are exactly the
    ones no mechanical check scores. Only a document that measures *worse* is
    thrown away.
    """
    before_tl = timeline_mod.from_dict(doc, base_dir=base_dir)
    issues_before = lint.check_timeline(before_tl, render_frames=render_frames)
    before = score(issues_before)

    revised, applied, refused = apply(doc, revision, clips=before_tl.clip_refs())
    if not applied:
        return Verdict(accepted=False, reason="nothing to apply", doc=doc,
                       timeline=before_tl, before=before, applied=applied,
                       refused=refused, issues_before=issues_before)

    try:
        after_tl = timeline_mod.from_dict(revised, base_dir=base_dir)
    except timeline_mod.TimelineError as exc:
        return Verdict(accepted=False, reason=f"the revision does not load: {exc}",
                       doc=doc, timeline=before_tl, before=before, applied=applied,
                       refused=refused, issues_before=issues_before)

    issues_after = lint.check_timeline(after_tl, render_frames=render_frames)
    after = score(issues_after)

    if after.worse_than(before):
        return Verdict(
            accepted=False,
            reason=f"discarded: {before} became {after}",
            doc=doc, timeline=before_tl, before=before, after=after,
            applied=applied, refused=refused,
            issues_before=issues_before, issues_after=issues_after)

    return Verdict(
        accepted=True,
        reason=("no change in what the linter can measure" if after.key == before.key
                else f"improved: {before} became {after}"),
        doc=revised, timeline=after_tl, before=before, after=after,
        applied=applied, refused=refused,
        issues_before=issues_before, issues_after=issues_after)
