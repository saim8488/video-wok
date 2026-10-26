"""Mechanical checks on a laid-out beat, and on a whole timeline. No model.

This is the part that separates "usually good" from "never embarrassing", and
never-embarrassing is what a brand is actually paying for. Every check here
answers a question with one correct answer — does the text fit, is it readable,
is it under the platform's UI — so none of them need judgement and all of them
can run before a frame is encoded.

The standing lesson from the explainer pipeline is that a render exiting 0 at
the right resolution and duration proves very little: the `zoompan` bug shipped
output that passed duration, resolution and single-frame checks while being
completely broken. Checks have to look at what a viewer would look at.

Two levels:

- `check_layout(template, canvas)` — one beat, measured, no pixels rendered.
- `check_timeline(timeline)` — the whole document, including four things that
  cannot be seen one beat at a time: two beats that render the same frames, copy
  that outlasts the video, a video that never legibly shows the logo, and
  graphics sitting where the caption band will go. It also folds in the loader's
  repairs, so a single call reports everything wrong with the document *and*
  everything wrong with the frames it produces.
"""
from __future__ import annotations

from dataclasses import dataclass

from brand import clip as clip_mod
from brand import ingest
from brand import templates as templates_mod
from brand.canvas import Canvas
from brand.draw import contrast_ratio
from brand.templates import IDLE_FLOAT, spec as template_spec

# WCAG AA is 4.5 for body text and 3.0 for large text. Beat copy is display
# type almost by definition, so 3.0 is the bar, with 4.5 applied to anything
# small enough to be read rather than glanced at.
LARGE_TEXT_CONTRAST = 3.0
BODY_TEXT_CONTRAST = 4.5
LARGE_TEXT_FRACTION = 0.055    # of the canvas short edge

# Two text boxes closer than this (as a fraction of the short edge) read as
# colliding even when they do not strictly overlap.
MIN_TEXT_GAP = 0.004

# Percentage-point difference between the dead space above a beat's content and
# the dead space below it, past which the composition reads as off-centre.
# Templates that are deliberately anchored (a lower third belongs at the bottom)
# set `anchored = True` and are exempt.
MAX_BALANCE_SKEW = 12.0

# How far the horizontal centre of a beat's content may sit from the frame
# centre, as a percentage of frame width, before it reads as off to one side.
# Templates that are deliberately left- or right-aligned set `anchored_x`.
MAX_OFFSET_X = 3.0

# ── Timeline-level thresholds ───────────────────────────────────────────────

# Shortest beat whose entry animation can actually finish. Measured, not guessed:
# `logo_sting` starts its CTA chip at 0.75s over a 0.35s curve, and `hook_slam`
# with a ten-word line reaches 0.18 + 9x0.075 + 0.28. Both land at ~1.14s, so a
# beat under this cuts off its own arrival and the viewer sees a half-built frame
# swapped out. A warning rather than a repair — a deliberate 0.6s flash cut is a
# real editorial choice, it just needs to be one somebody made.
SHORT_BEAT_SECONDS = 1.2

# Perceptual-hash distance below which two beats are "the same frame". Compared
# as a 64-bit dHash over a downscaled still; a handful of bits of slack absorbs
# resampling noise without letting two genuinely different compositions pass as
# duplicates.
DUPLICATE_HASH_DISTANCE = 3

# How far the video and the narration may disagree, in seconds, before it is
# worth reporting. Narration running past the last beat is the serious direction:
# the mux trims it and the copy is simply gone.
MAX_AUDIO_DRIFT = 0.35

# Smallest share of the frame a logo can occupy and still be a logo rather than a
# smudge. `logo_sting` draws its mark at 30% of the short edge, which is ~5% of
# the frame at 9:16 — so 2% is a floor, not a target.
MIN_LOGO_AREA = 0.02


@dataclass(frozen=True)
class Issue:
    element: str
    # Beat-level: overflow | safe_area | contrast | collision | balance |
    # off_centre | empty. Timeline-level: repair | too_short | missing_asset |
    # caption_band | logo | audio | duplicate.
    kind: str
    message: str
    severity: str    # "error" — do not ship | "warning" — look at it

    def __str__(self) -> str:
        return f"[{self.severity}] {self.element}: {self.message}"


def _overlap(a: tuple[int, int, int, int], b: tuple[int, int, int, int], slack: int) -> bool:
    al, at, ar, ab = a
    bl, bt, br, bb = b
    return not (ar + slack <= bl or br + slack <= al or ab + slack <= bt or bb + slack <= at)


def check_layout(template, canvas: Canvas) -> list[Issue]:
    """Every issue in one beat's layout, worst first."""
    elements = template.layout()
    issues: list[Issue] = []

    if not elements:
        issues.append(Issue("beat", "empty", "template laid out no elements", "error"))
        return issues

    for el in elements:
        if el.overflow:
            issues.append(Issue(el.name, "overflow",
                                "text does not fit its box even at minimum size", "error"))

        # Boxes are inflated by the idle float before the safe-area check, so
        # an element that rests just inside the edge cannot be carried under
        # platform chrome by the float itself.
        float_px = canvas.unit(getattr(template, "idle_float", False) and IDLE_FLOAT or 0.0)
        drifted = (el.box[0], el.box[1] - float_px, el.box[2], el.box[3] + float_px)

        if el.display and not canvas.in_safe_area(drifted):
            sl, st, sr, sb = canvas.safe_box
            l, t, r, b = drifted
            sides = []
            if l < sl: sides.append("left")
            if t < st: sides.append("top")
            if r > sr: sides.append("right")
            if b > sb: sides.append("bottom")
            issues.append(Issue(el.name, "safe_area",
                                f"crosses the {'/'.join(sides)} safe edge — platform UI sits there",
                                "error"))

        if el.kind == "text" and el.on and el.color:
            ratio = contrast_ratio(el.color, el.on)
            height = el.box[3] - el.box[1]
            large = height >= canvas.unit(LARGE_TEXT_FRACTION)
            floor = LARGE_TEXT_CONTRAST if large else BODY_TEXT_CONTRAST
            if ratio < floor:
                issues.append(Issue(el.name, "contrast",
                                    f"contrast {ratio:.1f}:1 against {el.on} (needs {floor})",
                                    "error" if ratio < 2.0 else "warning"))

    # Collisions between text boxes. This is the check that was missing when a
    # two-line tagline ran straight through the CTA chip beneath it — every
    # individual element was inside the safe area and fitted its own box, so
    # nothing else here would have caught it.
    slack = canvas.unit(MIN_TEXT_GAP)
    text_els = [e for e in elements if e.kind == "text" and e.display]
    for i, a in enumerate(text_els):
        for b in text_els[i + 1:]:
            if _overlap(a.box, b.box, slack):
                issues.append(Issue(f"{a.name}+{b.name}", "collision",
                                    "text boxes overlap", "error"))

    # Vertical balance. Every element can sit exactly where it was asked to and
    # the composition still read as "not centred", because templates anchor one
    # element on the centre and stack the rest off it. Measuring the dead space
    # above the group against the dead space below is what catches that; it
    # found seven of ten templates skewed, in both directions.
    if not getattr(template, "anchored", False):
        visible = [e for e in elements if e.display]
        if visible:
            _, top, _, bottom = template.content_box
            height = bottom - top
            if height > 0:
                above = (min(e.box[1] for e in visible) - top) / height * 100
                below = (bottom - max(e.box[3] for e in visible)) / height * 100
                skew = abs(above - below)
                if skew > MAX_BALANCE_SKEW:
                    issues.append(Issue(
                        "beat", "balance",
                        f"content sits {'high' if below > above else 'low'} — "
                        f"{above:.0f}% dead space above vs {below:.0f}% below",
                        "warning"))

    # Horizontal balance is measured against the FRAME centre, not the content
    # box. The 9:16 safe area is asymmetric (4% left, 14% right for the action
    # rail), so a template can be perfectly centred inside its own box and
    # still sit visibly off to one side of the video. Every template failed
    # this at 9:16 before the content box was made symmetric.
    if not getattr(template, "anchored_x", False):
        spanning = [e for e in elements if e.display]
        if spanning:
            frame_cx = canvas.width / 2
            left = min(e.box[0] for e in spanning)
            right = max(e.box[2] for e in spanning)
            offset = ((left + right) / 2 - frame_cx) / canvas.width * 100
            if abs(offset) > MAX_OFFSET_X:
                issues.append(Issue(
                    "beat", "off_centre",
                    f"content centre sits {abs(offset):.1f}% of frame width "
                    f"{'right' if offset > 0 else 'left'} of the frame centre",
                    "warning"))

    order = {"error": 0, "warning": 1}
    return sorted(issues, key=lambda i: order.get(i.severity, 2))


# ── Timeline checks ─────────────────────────────────────────────────────────

def _has_copy(value) -> bool:
    """Whether a slot value would actually draw. Matches `BeatTemplate.slot`."""
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple)):
        return any(_has_copy(v) for v in value)
    return value is not None


def _dhash(img, size: int = 8) -> int:
    """64-bit difference hash of a frame.

    A dHash compares each pixel to its right-hand neighbour, so it encodes where
    the *edges* are rather than what the average brightness is. That is the right
    property here: two beats with the same layout and different copy differ in
    dozens of bits, while the same beat rendered twice differs in none.
    """
    import numpy as np

    small = img.convert("L").resize((size + 1, size), 3)
    arr = np.asarray(small, dtype=np.int16)
    bits = (arr[:, 1:] > arr[:, :-1]).flatten()
    value = 0
    for bit in bits:
        value = (value << 1) | int(bit)
    return value


def _hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


# How long a clip may fall short of its beat before it is worth saying. A frame
# or two of freeze at the tail is invisible — a clip is a whole number of frames
# and a beat is a float, so an exact fit is the exception rather than the rule —
# and reporting every one of those would teach an operator to skim this list.
CLIP_FREEZE_SECONDS = 0.15

# How much of a beat a mark may be missing from before it is worth a line. A
# tracked range is a whole number of source frames and a beat is a float, so an
# exact fit is the exception — same argument and same order of magnitude as
# CLIP_FREEZE_SECONDS, which is the check this one is the mirror of.
MARK_GAP_SECONDS = 0.2


def _is_cutout(image) -> bool:
    """Whether an image carries real transparency, by `ingest`'s own measure.

    Asked of the loaded image rather than of the kit's `ImageRecord`, because a
    mark can come from the document's own asset map, which nothing ingested. The
    threshold is imported rather than repeated: two numbers for "is this a
    cutout" is how a picker and a linter come to disagree about one file.
    """
    if image is None:
        return False
    try:
        import numpy as np
        alpha = np.asarray(image.convert("RGBA").split()[3], dtype=np.uint8)
    except Exception:
        return True                    # unreadable alpha is not a style finding
    return bool((alpha > 200).mean() < ingest.CUTOUT_COVERAGE)


def check_timeline(tl, *, render_frames: bool = True) -> list[Issue]:
    """Every issue in a whole timeline, worst first.

    `render_frames=False` skips the duplicate-beat check, which is the only one
    here that has to draw anything. Everything else is measurement, so a UI can
    lint on every keystroke and only pay for pixels when it wants to.
    """
    # Imported here, not at module scope: `compose` imports `timeline`, which
    # imports `templates`, which this module already imports. Top-level would be a
    # cycle for the sake of one call site.
    from brand import compose

    issues: list[Issue] = []

    if not tl.beats:
        issues.append(Issue("timeline", "empty", "no beats", "error"))
        return issues

    # Built before the repairs are read, not after. Most of the loader's
    # corrections are made during parsing, but solving a beat's mark happens when
    # its template instance is built — a lazy step, because it reads a track off
    # disk — and a repair recorded there would miss a report that had already
    # copied the list.
    instances = tl.instances()

    # The loader's repairs are part of the report. They were already applied, but
    # a document that needed six of them is a document worth looking at.
    for repair in tl.repairs:
        issues.append(Issue(repair.where, "repair", repair.what, "warning"))

    # Only the rights affirmation is pulled forward from `check_kit`, because it
    # is the one kit fault that makes the *video* unshippable rather than the
    # setup incomplete. Everything else about a kit is a setup question and
    # belongs to `check_kit`, which is where a UI should surface it.
    if tl.kit is not None and not tl.kit.rights_confirmed:
        issues.append(Issue(
            f"brand {tl.kit.slug}", "rights",
            "kit has no rights affirmation — do not deliver this video until the "
            "client has confirmed they own or are licensed for these assets",
            "error"))

    # The trend pack's two flags, for the same reason: both are about whether the
    # video may be *delivered*, which no amount of looking at a frame answers.
    # The bed is an error only when this document actually plays it — a pack
    # whose bed the sheet replaced, or one with no bed at all, owes nothing.
    pack = getattr(tl, "pack", None)
    if pack is not None:
        bed_ref = tl.audio.refs.get("bed", "")
        if (tl.audio.bed is not None and bed_ref.lower().startswith("pack:")
                and not pack.rights_confirmed):
            issues.append(Issue(
                f"pack {pack.slug}", "rights",
                f"the bed {bed_ref!r} is not cleared for export — trending audio is "
                f"usually licensed for use inside a platform, not burned into a file. "
                f"Deliver without the bed and add the sound in-app, or set "
                f"rights_confirmed in the pack once the track is licensed",
                "error"))
        if pack.ip:
            issues.append(Issue(
                f"pack {pack.slug}", "ip",
                "this trend is built on a recognisable character or property — "
                "get the client's legal sign-off before this goes out under their name",
                "warning"))

    # ── Per beat ────────────────────────────────────────────────────────────
    for beat, template in zip(tl.beats, instances):
        for issue in check_layout(template, tl.canvas):
            issues.append(Issue(f"{beat.id}/{issue.element}", issue.kind,
                                issue.message, issue.severity))

        # A template whose required slot is empty still renders, still exits 0,
        # and still produces a frame at the right size — with nothing on it. The
        # layout cannot see this, because an element with no text is simply not
        # drawn, so nothing overflows, collides or fails contrast. It is the
        # exact silent-and-plausible failure this lane is built to refuse, and it
        # only became reachable in bulk once a machine started filling slots.
        entry = template_spec(beat.template)
        empty = [s for s in (entry["needs"] if entry else [])
                 if not _has_copy(beat.slots.get(s))]
        if empty:
            issues.append(Issue(
                beat.id, "empty",
                f"{beat.template} has no copy in {', '.join(empty)} — "
                f"the beat renders blank",
                "error"))

        # An asset the template will not draw. Exactly the empty-slot failure
        # arriving through the assets door, and just as invisible: a `stat_card`
        # handed a product loads with zero repairs, lints clean everywhere else,
        # renders at the right size for the right length, and never shows the
        # product. No layout check can see it, because an element that is never
        # drawn cannot overflow, collide or fail contrast. It became reachable
        # the moment an asset could be dropped onto a beat.
        undrawn = sorted(set(beat.asset_refs) - set(templates_mod.draws(beat.template)))
        if undrawn:
            drawn_by = {role: [t["id"] for t in templates_mod.CATALOG
                               if role in (t.get("assets") or [])]
                        for role in undrawn}
            issues.append(Issue(
                beat.id, "undrawn_asset",
                f"{beat.template} does not draw "
                f"{', '.join(f'{r} ({beat.asset_refs[r]})' for r in undrawn)} — "
                f"the asset is attached and will not appear. "
                + "; ".join(f"{r} needs {' or '.join(drawn_by[r]) or 'a template that draws one'}"
                            for r in undrawn),
                "warning"))

        if beat.duration < SHORT_BEAT_SECONDS:
            issues.append(Issue(
                beat.id, "too_short",
                f"{beat.duration:.2f}s is shorter than the ~{SHORT_BEAT_SECONDS}s a "
                f"template needs to finish arriving",
                "warning"))

        if beat.bg.asset and beat.bg.image is None:
            issues.append(Issue(beat.id, "missing_asset",
                                f"background {beat.bg.asset!r} did not load — "
                                f"the beat renders on its palette ground",
                                "warning"))

        # A beat that outlasts its own footage. The renderer holds the clip's
        # last frame — see `clip.py` for why a freeze rather than a loop — and
        # this is the check that makes that decision honest. It is derivable from
        # the document alone, before a single frame is drawn, which is the whole
        # argument for putting it here: a loop would have been invisible, and a
        # freeze nobody was warned about is only marginally better.
        if beat.bg.is_clip:
            clip_seconds = getattr(beat.bg.clip, "duration", 0.0) or 0.0
            over = beat.duration - clip_seconds
            if over > CLIP_FREEZE_SECONDS:
                issues.append(Issue(
                    beat.id, "clip_short",
                    f"backdrop {beat.bg.asset!r} runs {clip_seconds:.2f}s under a "
                    f"{beat.duration:.2f}s beat — its last frame holds for the final "
                    f"{over:.2f}s. Shorten the beat, or give the client's clip a "
                    f"beat it can cover",
                    "warning"))

        # A mark that is only on the surface for part of its beat. The track
        # starts where the footage first held texture — `first_trackable_frame`
        # walks past a fade-in — and ends where it was told to stop or lost its
        # lock, and a mark outside that window is not drawn at all. That is the
        # honest behaviour (holding the first quad would pin a logo to a place
        # the surface has not reached, over footage visibly moving underneath),
        # and this is what makes it predictable from the document, exactly as
        # the clip freeze above is.
        if beat.mark.usable:
            begins = beat.mark.spec.starts_at
            ends = begins + beat.mark.spec.seconds
            missing = max(0.0, begins) + max(0.0, beat.duration - ends)
            if missing > MARK_GAP_SECONDS:
                issues.append(Issue(
                    beat.id, "mark_gap",
                    f"mark {beat.mark.asset!r} tracks {beat.mark.target!r} from "
                    f"{begins:.2f}s to {ends:.2f}s of the clip, so it is off screen "
                    f"for {missing:.2f}s of this {beat.duration:.2f}s beat — "
                    f"shorten the beat, or re-tag the target over more frames",
                    "warning"))
            if not _is_cutout(beat.mark.image):
                issues.append(Issue(
                    beat.id, "mark_sticker",
                    f"mark {beat.mark.asset!r} has no transparency — a rectangle "
                    f"warped onto a surface reads as a sticker rather than as "
                    f"something printed on it. Use a cutout",
                    "warning"))

    # ── Caption band ────────────────────────────────────────────────────────
    # Nothing in this lane burns captions yet, but the band is reserved, and a
    # template library that composes straight through it is expensive to discover
    # after the fact. Checking now costs one box intersection per element.
    band = tl.caption_box()
    if band is not None:
        slack = tl.canvas.unit(MIN_TEXT_GAP)
        for beat, template in zip(tl.beats, instances):
            hits = [e.name for e in template.layout()
                    if e.display and e.kind == "text" and _overlap(e.box, band, slack)]
            if hits:
                issues.append(Issue(
                    beat.id, "caption_band",
                    f"{', '.join(hits)} sits in the {tl.caption_band} caption band",
                    "warning"))

    # ── Logo presence ───────────────────────────────────────────────────────
    # Only checked when the document actually supplies a logo. Demanding one that
    # was never uploaded is the "format that wants six images from a client who
    # gave two" failure, applied to the linter.
    has_logo_asset = any("logo" in b.assets for b in tl.beats)
    if has_logo_asset:
        frame_area = tl.canvas.width * tl.canvas.height
        best = 0.0
        for template in instances:
            for el in template.layout():
                if el.name == "logo":
                    l, t, r, b = el.box
                    best = max(best, (r - l) * (b - t) / frame_area)
        if best < MIN_LOGO_AREA:
            issues.append(Issue(
                "timeline", "logo",
                f"a logo asset was supplied but the largest it is ever drawn is "
                f"{best * 100:.1f}% of the frame (needs {MIN_LOGO_AREA * 100:.0f}%) — "
                f"is any beat a logo_sting?",
                "warning"))

    # ── Audio against video ─────────────────────────────────────────────────
    if tl.audio.narration is not None:
        spoken = compose.probe_duration(tl.audio.narration)
        if spoken is None:
            issues.append(Issue("audio", "audio",
                                f"could not read the length of {tl.audio.narration.name}",
                                "warning"))
        elif spoken - tl.duration > MAX_AUDIO_DRIFT:
            issues.append(Issue(
                "audio", "audio",
                f"narration runs {spoken - tl.duration:.2f}s past the last beat — "
                f"that copy gets trimmed away, not spoken",
                "error"))
        elif tl.duration - spoken > MAX_AUDIO_DRIFT:
            issues.append(Issue(
                "audio", "audio",
                f"{tl.duration - spoken:.2f}s of video has no narration under it",
                "warning"))

    # ── Spoken lines ────────────────────────────────────────────────────────
    # Checked against the beat the line belongs to, which is the check the
    # whole-track drift above can only approximate: a video can be exactly as
    # long as its narration while beat 3's line talks straight over beat 4.
    from brand import voice as voice_mod

    lines = [b for b in tl.beats if b.say]
    if lines and tl.audio.narration is not None:
        issues.append(Issue(
            "audio", "narration",
            f"the document names a narration file and {len(lines)} beat(s) have their own "
            f"lines — the file is used and the lines are not; remove one",
            "warning"))
    elif lines:
        last = tl.beats[-1].id
        for beat in lines:
            if beat.line is None:
                issues.append(Issue(
                    beat.id, "voice",
                    "this line has not been voiced yet — the beat is silent until it is",
                    "warning"))
                continue
            spill = voice_mod.LEAD_SECONDS + (beat.line_seconds or 0.0) - beat.duration
            if spill > 0.05:
                final = beat.id == last
                issues.append(Issue(
                    beat.id, "voice",
                    (f"its line runs {spill:.2f}s past the end of the video — those words "
                     f"are cut off" if final else
                     f"its line runs {spill:.2f}s into the next beat — fit the beats to "
                     f"the voice, or shorten the line"),
                    "error" if final else "warning"))

    # ── Beats that render identically ───────────────────────────────────────
    # A duplicated beat is the signature failure of a model authoring a document:
    # it repeats a hook or pads to a target length with a beat it already used.
    # Nothing measured from the layout catches it, because both beats are
    # individually perfect. This has to look at pixels.
    if render_frames:
        hashes = [(bid, _dhash(img)) for bid, img in compose.beat_stills(tl)]
        for i, (a_id, a_hash) in enumerate(hashes):
            for b_id, b_hash in hashes[i + 1:]:
                if _hamming(a_hash, b_hash) <= DUPLICATE_HASH_DISTANCE:
                    issues.append(Issue(
                        f"{a_id}+{b_id}", "duplicate",
                        "these two beats render the same frame", "error"))

    order = {"error": 0, "warning": 1}
    return sorted(issues, key=lambda i: order.get(i.severity, 2))


# The length a clip has to reach before it can sit under an ordinary beat. It is
# the top of `formats.pace`'s clamp range rather than an opinion: a plate longer
# than the longest beat a format can produce cannot freeze under any of them.
CLIP_COVER_SECONDS = 6.0


def check_kit(kit) -> list[Issue]:
    """Everything wrong with a client's BrandKit, worst first.

    Run at setup rather than at render. The whole retention argument is that a
    brand is configured once and then produces N videos a week against that
    setup, so a fault here is a fault in all N — which makes it exactly the kind
    of thing worth catching while somebody is still looking at the folder.
    """
    issues: list[Issue] = []

    for note in kit.notes:
        issues.append(Issue(kit.slug, "kit", note, "warning"))

    # The only error in this function. BRANDS.md lists asset rights as a standing
    # risk and asks for an affirmation on upload, mirroring the voice-clone
    # consent checkbox Studio already has. A kit somebody dropped files into
    # without answering that question has not answered it, so it does not ship.
    if not kit.rights_confirmed:
        issues.append(Issue(
            kit.slug, "rights",
            "no rights affirmation — set \"rights_confirmed\": true in brand.json "
            "once the client has confirmed they own or are licensed for these assets",
            "error"))

    for asset in kit.assets.values():
        for problem in asset.problems:
            issues.append(Issue(f"{kit.slug}/{asset.id}", "asset", problem, "warning"))

    if not kit.logos:
        issues.append(Issue(kit.slug, "kit",
                            "no logo/ assets — nothing can close on a logo sting", "warning"))
    if not kit.broll and not kit.products:
        issues.append(Issue(kit.slug, "kit",
                            "no product/ or broll/ assets — every beat will render on a "
                            "flat palette ground", "warning"))

    # Clips render as of Phase 6b, so what a kit report owes somebody about them
    # changed shape rather than going away. Two facts survive. The first is that
    # a clip has a *length*, which a still does not, and a kit whose plates are
    # all shorter than a beat produces a video that freezes repeatedly — the
    # per-beat version of this is in `check_timeline`, but a client can be told
    # at setup, once, instead of once per video for the rest of the relationship.
    clips = [a for a in kit.assets.values() if a.kind == "video"]
    short = sorted(a.id for a in clips if a.usable and 0 < a.duration < CLIP_COVER_SECONDS)
    if short:
        issues.append(Issue(
            kit.slug, "video",
            f"{len(short)} clip(s) run under {CLIP_COVER_SECONDS:g}s "
            f"({', '.join(short[:4])}{'...' if len(short) > 4 else ''}) — they will "
            f"cover the short beats and freeze under the long ones",
            "warning"))

    # The second is the environment. A kit full of clips on a machine with no
    # decoder is not a fault in the kit at all, and saying so per asset — which
    # is what `asset.problems` does — would bury the one sentence that matters.
    if clips and not clip_mod.available():
        issues.append(Issue(
            kit.slug, "video",
            f"{len(clips)} clip(s) here cannot be composited in this environment: "
            f"PyAV is not importable, so no video decodes. Install it (it is in "
            f"requirements.txt) — the files themselves are fine",
            "error"))

    # A cutout is what makes a product sit *in* a composition rather than on a
    # rectangle of someone else's backdrop. Worth saying once per kit, not once
    # per asset, because the fix is one pass through the folder.
    flat = [a.id for a in kit.products if a.record and not a.record.is_cutout]
    if flat and len(flat) == len(kit.products):
        issues.append(Issue(
            kit.slug, "kit",
            f"no product shot has a transparent background ({', '.join(flat[:4])}"
            f"{'...' if len(flat) > 4 else ''}) — they will composite as rectangles",
            "warning"))

    order = {"error": 0, "warning": 1}
    return sorted(issues, key=lambda i: order.get(i.severity, 2))


def summarize(issues: list[Issue]) -> str:
    """One short line for console and contact-sheet captions."""
    if not issues:
        return ""
    errors = sum(1 for i in issues if i.severity == "error")
    warns = len(issues) - errors
    parts = []
    if errors:
        parts.append(f"{errors} error{'s' * (errors != 1)}")
    if warns:
        parts.append(f"{warns} warning{'s' * (warns != 1)}")
    return ", ".join(parts) + ": " + "; ".join(i.message for i in issues[:2])


def ok(issues: list[Issue]) -> bool:
    """True when nothing would stop this beat shipping."""
    return not any(i.severity == "error" for i in issues)
