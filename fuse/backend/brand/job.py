"""A brand job on disk — the state the light table and the loupe read and write.

Phase 5's whole job is to put a person between the cast and the render, so this
module is the thing that survives between their edits. It holds three files in
`outputs/<job_id>/`, and the split between them is the design:

    sheet.json     the cast sheet — copy, format, target length. What was asked for.
    timeline.json  the document as it now stands, edits included. What will render.
    cast.json      what the last cast could not honour, plus the reroll variant.

The **document is the artifact** and the sheet is kept beside it rather than
regenerated from it. A reroll needs the copy in role form, which a timeline has
already dissolved into beats; and once an operator has edited a beat, the sheet
and the document have genuinely diverged, which is information rather than a
problem to reconcile. Nothing here ever writes the sheet back from the document.

### A human edit is applied, not judged

Beat revision goes through `critique.apply()` — the same six-key vocabulary a
model gets, so a locked beat is refused by one code path rather than two — but
never through `critique.review()`. The verdict exists because the model cannot
see what it changed and a plausible-looking revision may be worse. A person
clicked that control while looking at the frame. Discarding their edit because
the linter scored it worse would be the tool overruling the operator, and it
would do it silently at the exact moment they were trying something. The linter
still runs and still reports; it just does not get a veto here.

### Thumbnails are cached by what the beat is, not by when it changed

The light table wants a frame per beat and an edit changes one of them. Cache
files are named for a hash of the beat entry plus the document header that
affects how it draws, so editing beat 4 re-renders beat 4 and the other eleven
are served from disk. It also means the URL changes when the picture changes,
which is the cache-busting problem the Studio lane solved with `?t=` timestamps
after a stale audio duration cost an afternoon.
"""
from __future__ import annotations

import copy as copy_mod
import hashlib
import shutil
import json
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from config import OUTPUTS_DIR

from brand import canvas as canvas_mod
from brand import cast as cast_mod
from brand import compose, critique, formats as formats_mod, gallery as gallery_mod, lint, preview
from brand import timeline as timeline_mod

# The light table's grid, and small on purpose: a contact sheet is for judging
# structure and rhythm, and a beat that only reads at full size is a beat that
# will not read on a phone either.
THUMB_DIVISOR = 5
# The loupe. Big enough to read the type, small enough that a scrub feels like a
# scrub — this is the "iteration is seconds, not a full compose" promise.
LOUPE_DIVISOR = 2
# Late in the beat, for the same reason `compose.beat_stills` samples there: the
# staggered elements have all arrived, so the still shows the finished pose.
THUMB_AT = 0.9

SHEET_FILE = "sheet.json"
DOC_FILE = "timeline.json"
CAST_FILE = "cast.json"
THUMB_DIR = "thumbs"
# Motion, cached the same way stills are and for the same reason: the loupe asks
# for the same clip every time it opens, and an option grid asks for eight.
CLIP_DIR = "clips"
# Candidates, one folder each: `gallery/<key>/timeline.json` plus the sheet and
# direction it was cast from, its contact sheet and, once anybody asks to watch
# it, its preview. A folder per candidate rather than a shared cache keyed by
# beat, because two candidates regularly hold the *same* beat — every locked one,
# by construction — and the thumbnail sweep that keeps `thumbs/` from growing
# would then have each candidate delete the one before it. The key is the
# document's hash (`gallery.key_of`), never the step that produced it.
GALLERY_DIR = "gallery"
# Copy the model rewrote for another structure, cached by what it was asked
# (`_restructure`). Inside `gallery/` but underscored, so the candidate sweep —
# which removes every folder not in the current line-up — leaves it alone:
# toggling the trend axis must not cost the structure axis its model calls again.
STRUCTURE_DIR = "_structures"
DIRECTION_FILE = "direction.json"
NOTES_FILE = "notes.json"
# One folder per ratio under `exports/`, each holding that ratio's render, its
# poster and a note of which document it rendered (Phase 16).
EXPORT_DIR = "exports"
EXPORT_META = "export.json"


class JobError(ValueError):
    """A job that cannot be loaded or an edit that cannot be made."""


@dataclass
class Job:
    """One video being worked on, as it exists between requests."""

    id: str
    dir: Path
    sheet: dict
    doc: dict
    variant: int = 0
    notes: list[str] = field(default_factory=list)
    # The template-tie rotation, separate from `variant` since Phase 14 (see
    # `cast.cast`'s `ties`). A reroll turns both; a Direction may turn either.
    # None until a cast sets it, and then it follows `variant` — which is what
    # every job saved before the split was doing anyway.
    ties: int | None = None
    # Which beats have been hand-edited since the cast that produced `notes`,
    # which answers two different questions with one list.
    #
    # It marks the cast notes as partly historical: the linter's issues are
    # measured from the document in front of you, while a note describes a
    # decision made before anyone touched it. Fix the beat a note complains about
    # and the note stays true about the cast and false about the video, which
    # reads as a checker that stopped working unless the report says which it is.
    #
    # And it is what lets a reroll say what it is about to cost. A reroll
    # re-derives every unlocked beat, so hand work on one is lost — that is the
    # design, locking is how you keep work, but losing it *silently* is the part
    # worth a confirm.
    edited_beats: list[str] = field(default_factory=list)
    _timeline: object | None = field(default=None, init=False, repr=False)

    # ── Persistence ─────────────────────────────────────────────────────────

    def save(self) -> "Job":
        self.dir.mkdir(parents=True, exist_ok=True)
        _write(self.dir / SHEET_FILE, self.sheet)
        _write(self.dir / DOC_FILE, self.doc)
        _write(self.dir / CAST_FILE, {"variant": self.variant, "ties": self.tie,
                                      "notes": self.notes,
                                      "edited_beats": self.edited_beats})
        return self

    @property
    def tie(self) -> int:
        return self.variant if self.ties is None else int(self.ties)

    def direction(self):
        """Where this job sits on the Directions axes: its sheet, variant and tie."""
        return gallery_mod.direction_of(self.sheet, variant=self.variant, ties=self.tie)

    def timeline(self):
        """The loaded document, rebuilt whenever the dict changes.

        Cached against the document itself rather than invalidated by hand:
        every mutation here goes through `_replace`, and a cache keyed on
        anything else eventually serves a timeline for a document that no longer
        exists. Loading is also where repairs come from, and a stale timeline
        would report repairs for an edit that has been superseded.
        """
        if self._timeline is None:
            try:
                self._timeline = timeline_mod.from_dict(self.doc, base_dir=self.dir)
            except timeline_mod.TimelineError as exc:
                raise JobError(str(exc)) from exc
        return self._timeline

    def _replace(self, doc: dict) -> None:
        # The old timeline may be holding open decoders for this job's clip
        # backdrops. Dropping the reference would close them eventually; closing
        # them here means "eventually" is not a Windows file lock on a client's
        # asset for as long as a request handler happens to live.
        if self._timeline is not None:
            self._timeline.release()
        self.doc = doc
        self._timeline = None

    # ── What a UI reads ─────────────────────────────────────────────────────

    def state(self, *, render_frames: bool = True) -> dict:
        """Everything the light table draws in one response.

        `render_frames=False` skips both the duplicate-beat check and the
        thumbnails, which are the two things here that cost pixels. They are one
        question — is this call paying for a picture — so they are one flag: a UI
        linting on keystroke passes False, and anything about to show the grid
        passes True and gets frames on disk by the time it reads the URLs.
        """
        tl = self.timeline()
        if render_frames:
            self.thumbs()
        issues = lint.check_timeline(tl, render_frames=render_frames)
        by_beat = {b.id: b for b in tl.beats}
        entries = {b.get("id"): b for b in self.doc.get("beats") or [] if isinstance(b, dict)}

        beats = []
        for beat in tl.beats:
            entry = entries.get(beat.id) or {}
            spec = templates_spec(beat.template)
            beats.append({
                "id": beat.id,
                "template": beat.template,
                "label": (spec or {}).get("label", beat.template),
                "slots": dict(beat.slots),
                # What this template *could* be given, so the loupe can offer the
                # empty ones rather than only the filled ones. A slot nobody
                # filled is exactly the one worth showing a person.
                "accepts": (spec or {}).get("slots", []),
                "needs": (spec or {}).get("needs", []),
                "start": round(beat.start, 3),
                "end": round(beat.end, 3),
                "duration": round(beat.duration, 3),
                "bg": ({"asset": beat.bg.asset, "fit": beat.bg.fit, "motion": beat.bg.motion}
                       if beat.bg.asset else None),
                "assets": dict(beat.asset_refs),
                # The mark and, when this beat sits on footage, what that footage
                # has been tagged with. Both, because the loupe's question is
                # "what can I stick something to here", and a control that
                # offered a free-text target box would be offering a name only
                # the sidecar can confirm. `drawable` is False for a mark the
                # document names and the renderer will not draw — the reason is
                # already in this beat's issues, as a loader repair.
                "mark": ({"asset": beat.mark.asset, "target": beat.mark.target,
                          "placement": beat.mark.placement,
                          "offset": list(beat.mark.offset), "scale": beat.mark.scale,
                          "drawable": beat.mark.usable}
                         if beat.mark.named else None),
                "targets": self._targets_for(beat),
                "transition_out": beat.transition_out,
                # The spoken line and whether it has been voiced in the current
                # voice. `line_seconds` is measured, so a UI can say "needs 3.1s"
                # beside a beat lasting 2.4 without a request of its own.
                "say": beat.say,
                "voiced": beat.line is not None,
                "line_seconds": beat.line_seconds,
                "line_url": (f"/outputs/{self.id}/{beat.line.parent.name}/{beat.line.name}"
                             if beat.line is not None else None),
                "locked": bool(entry.get("locked") or beat.locked),
                "issues": [_issue(i) for i in issues if i.element.split("/")[0] == beat.id],
                "thumb_url": self.thumb_url(beat.id),
            })

        canvas = tl.canvas
        return {
            "job_id": self.id,
            # The name the editor's header shows, derived the way the Videos list
            # derives it so the two never call one video two things.
            "title": _title(self.doc),
            "brand": tl.brand,
            "format": tl.format,
            "ratio": canvas.name,
            "fps": canvas.fps,
            "size": [canvas.width, canvas.height],
            "duration": round(tl.duration, 3),
            "accent": tl.accent,
            "caption_band": tl.caption_band,
            "trend_pack": tl.trend_pack,
            "voice": tl.voice,
            "narration": {
                "lines": sum(1 for b in tl.beats if b.say),
                "voiced": sum(1 for b in tl.beats if b.say and b.line is not None),
                # An uploaded file wins over the lines; say so rather than show
                # a count of lines that will not be heard.
                "uploaded": tl.audio.narration is not None,
                # Where in its beat a line starts, and the breath after it, so
                # the editor's voice lane draws each line where `compose.narrated`
                # will put it rather than at the beat's first frame (Phase 15).
                "lead": _voice_mod().LEAD_SECONDS,
                "tail": _voice_mod().TAIL_SECONDS,
            },
            # The sound bed, by the name the document used for it. The voice lane
            # sits on top of it in the editor's timeline.
            "audio": {"bed": tl.audio.refs.get("bed") or (tl.audio.bed.name if tl.audio.bed else ""),
                      "duck": tl.audio.duck},
            # What the player's overlays draw, in fractions of the frame so they
            # sit right at any size the player is shown at (Phase 15). The same
            # boxes the linter measures against — `canvas.safe_box` for platform
            # chrome, the content box templates compose in, and the caption band
            # — rather than a UI's own idea of where TikTok's buttons are. Every
            # band is sent so the settings can preview one before it is chosen.
            "frame": _frame(tl),
            "variant": self.variant,
            "ties": self.tie,
            "beats": beats,
            "notes": list(self.notes),
            "edited": bool(self.edited_beats),
            "edited_beats": list(self.edited_beats),
            # The document-level issues, which is everything not filed against a
            # beat: loader repairs, audio drift, the rights affirmation, a
            # duplicate pair. They have no thumbnail to sit under.
            "issues": [_issue(i) for i in issues if i.element.split("/")[0] not in by_beat],
            "counts": {
                "errors": sum(1 for i in issues if i.severity == "error"),
                "warnings": sum(1 for i in issues if i.severity == "warning"),
            },
        }

    @staticmethod
    def _targets_for(beat) -> list[dict]:
        """What this beat's own footage has been tagged with, for the loupe.

        Empty for a still — a mark needs something moving under it, and a picker
        that listed targets from some other clip would be offering to composite a
        mark onto a plate it was never measured against.

        Rejected tags are listed rather than filtered out. Somebody looking for
        the target they tagged an hour ago and not finding it will tag it again;
        seeing it greyed out with the reason is what sends them to enlarge the
        box instead.
        """
        if beat.bg.clip is None:
            return []
        from brand import mark as mark_mod
        # `mark.describe` rather than a dict built here: the kit endpoint answers
        # the same question for a plate that is drafted but not applied, and two
        # hand-built shapes for one thing is how a picker greys out targets that
        # tracked perfectly.
        return [mark_mod.describe(t) for t in mark_mod.targets(beat.bg.clip.path)]

    # ── Editing ─────────────────────────────────────────────────────────────

    def edit(self, edits: list[dict]) -> dict:
        """Apply beat edits and keep them. See the module header on the verdict.

        The whole batch is rejected if the result does not load, because half an
        edit applied is a document an operator did not ask for and cannot see
        the shape of. Refusals — an unknown template, a locked beat, a key that
        is not an edit — come back by name and change nothing.
        """
        before = self.doc
        revised, applied, refused = critique.apply(
            before, {"edits": edits}, clips=self.timeline().clip_refs())
        if not applied:
            return {"applied": [], "refused": refused, **self.state()}

        try:
            timeline_mod.from_dict(revised, base_dir=self.dir)
        except timeline_mod.TimelineError as exc:
            return {"applied": [], "refused": refused + [f"the edit does not load: {exc}"],
                    **self.state()}

        # Re-serialised rather than stored as the patched dict: `apply` works in
        # durations and the saved document is the absolute-time form everything
        # else reads. Round-tripping here is also what keeps the saved file in
        # the one shape `to_dict`'s zero-new-repairs contract covers.
        self._replace(timeline_mod.to_dict(timeline_mod.from_dict(revised, base_dir=self.dir)))
        for line in applied:
            # `apply` reports as "beat <id>: what changed", which is the only
            # place the ids actually touched exist — the edit list can name beats
            # whose edits were refused.
            bid = line.split(":", 1)[0].removeprefix("beat ").strip()
            if bid and bid not in self.edited_beats:
                self.edited_beats.append(bid)
        self.save()
        return {"applied": applied, "refused": refused, **self.state()}

    def set_document(self, patch: dict) -> dict:
        """Change what belongs to the whole video: ratio, accent, caption band.

        These were fixed at cast time, which made the ratio a decision you could
        only revisit by starting over — and the ratio is precisely the thing an
        operator wants to try three of. They are document keys rather than beat
        keys, so they are not `critique.EDIT_KEYS` and never will be: a model
        changing the aspect ratio of a video it was asked to improve the copy of
        is not a revision.

        Every thumbnail changes when the ratio does, and that falls out of the
        cache key rather than needing to be handled — the header is hashed.
        """
        doc = copy_mod.deepcopy(self.doc)
        changed = []
        for field_name in ("ratio", "accent", "captions", "fps", "voice"):
            if field_name not in patch:
                continue
            value = patch[field_name]
            if value in (None, ""):
                doc.pop(field_name, None)
            else:
                doc[field_name] = value
            changed.append(field_name)
        if not changed:
            return self.state()

        try:
            tl = timeline_mod.from_dict(doc, base_dir=self.dir)
        except timeline_mod.TimelineError as exc:
            raise JobError(str(exc)) from exc
        self._replace(timeline_mod.to_dict(tl))
        self.save()
        return self.state()

    def save_format(self, slug: str, *, label: str = "", description: str = "",
                    overwrite: bool = False, dry_run: bool = False) -> dict:
        """Turn this video's structure into a reusable format. BRANDS.md's flywheel.

        The derivation lives in `formats.from_timeline`; what this adds is the
        kit — the one question a document cannot answer about itself, which is
        whether `brand:kitchen` is b-roll, a product shot or footage.

        `dry_run` derives and writes nothing, and it is what the UI shows before
        anybody presses save. **One endpoint with a flag rather than two**, for
        the reason the option grids are built the way they are: a preview that
        went down a second derivation path would be a preview of something other
        than what saving produces, and the divergence would show up as a format
        that reads differently on disk from the panel that offered it.

        Saving is the only thing in this lane that writes outside the job's own
        directory, which is why the overwrite refusal sits in `formats.save` next
        to the write and not here — a second caller would otherwise get the write
        without the guard.
        """
        try:
            kit = getattr(self.timeline(), "kit", None)
        except JobError:
            # A document that will not load still has a structure worth keeping,
            # and refusing to save one is refusing at the moment the operator has
            # most reason to want the shape out of a broken job.
            kit = None

        try:
            derived = formats_mod.from_timeline(self.doc, slug=slug, label=label,
                                                description=description, kit=kit)
        except formats_mod.FormatError as exc:
            raise JobError(str(exc)) from exc

        path = formats_mod.FORMATS_DIR / f"{derived.doc['id']}.json"
        exists = path.exists()
        written = None
        derived.doc["origin"] = "video"
        if not dry_run:
            try:
                written = formats_mod.save(derived.doc, overwrite=overwrite)
            except formats_mod.FormatError as exc:
                raise JobError(str(exc)) from exc

        return {
            "format": derived.doc,
            # What the picker will show once this is on disk: the spans, the
            # roles, and the copy keys each one takes. Generated from the parsed
            # format rather than from the document, so a panel cannot promise a
            # shape the loader would not produce.
            "summary": derived.format.summary(),
            "notes": [str(n) for n in derived.notes],
            "counts": derived.counts,
            "saved": written is not None,
            "existed": exists,
            "path": str(written) if written else None,
        }

    def set_lock(self, beat_id: str, locked: bool) -> dict:
        """Lock or unlock one beat. The affordance the reroll is built around."""
        for beat in self.doc.get("beats") or []:
            if isinstance(beat, dict) and beat.get("id") == beat_id:
                if locked:
                    beat["locked"] = True
                else:
                    beat.pop("locked", None)
                self._replace(self.doc)
                self.save()
                return self.state()
        raise JobError(f"no beat {beat_id!r} in this timeline")

    def reroll(self) -> dict:
        """Re-cast the unlocked beats from the same sheet.

        The single affordance BRANDS.md says turns generation from a slot machine
        into a tool, and it is only a tool because of what it refuses to touch:
        locked beats come back byte-identical, including any hand edits made to
        them, because `cast()` splices them in rather than re-deriving them.

        An unlocked beat that was hand-edited **is** overwritten, and that is the
        contract rather than an oversight — rerolling is asking for different
        work, and locking is how you say which work to keep. The UI says so on
        the button.
        """
        keep = {b["id"]: b for b in self.doc.get("beats") or []
                if isinstance(b, dict) and b.get("id") and b.get("locked")}
        variant = self.variant + 1
        try:
            casting = cast_mod.cast(self.sheet, base_dir=self.dir, variant=variant, keep=keep,
                                    ties=self.tie + 1)
        except cast_mod.CastError as exc:
            raise JobError(str(exc)) from exc

        self.variant = casting.variant
        self.ties = casting.ties
        self.notes = [str(n) for n in casting.notes]
        # Only the rerolled beats stop being edited. A locked beat kept its hand
        # work through the splice, so it is still an edited beat and the notes
        # are still partly historical because of it.
        self.edited_beats = [b for b in self.edited_beats if b in casting.kept]
        self._replace(self._fitted(casting.doc))
        self.save()
        return {"kept": casting.kept, **self.state()}

    def restyle(self, pack: str) -> dict:
        """Dress this video in another trend pack. **A reroll that holds the variant.**

        The pack is written into the sheet and the sheet is re-cast at the
        *current* variant, with the locked beats spliced back. That re-runs the
        same derivations casting owns, and holding the variant is what makes it
        a restyle rather than a reroll: which template draws a block, which plate
        sits behind it and how the seconds divide all depend on the variant and
        the copy and not on the pack, so they come back as they were. What the
        pack owns — the cuts, the moves over stills, the caption band, the bed —
        is all that changes. `brand_pack_demo.check_restyle()` holds it to that.

        Rejected: re-dressing the document in place. A document has already
        dissolved the format's cuts into the previous pack's, so re-mapping them
        means recovering each beat's role and the format's original cut, then
        re-running the backdrop-move pairing by hand — a second implementation of
        the caster's rules that would drift from the first. The cost of going
        through the caster is the reroll's cost: an unlocked beat that was
        hand-edited is re-derived, and the response names those beats, as the
        gallery's does, so the UI can say so before anybody presses it.
        """
        slug = str(pack or "").strip()
        if slug:
            from brand import packs as packs_mod

            if slug not in packs_mod.names():
                # Refused here, unlike in a cast sheet where an unknown pack is a
                # note. There, a model wrote the name; here, a person picked it
                # from a list, and a pick that silently did nothing is a control
                # that lies.
                raise JobError(f"no trend pack {slug!r} is installed")
        sheet = dict(self.sheet)
        if slug:
            sheet["trend_pack"] = slug
        else:
            sheet.pop("trend_pack", None)

        keep = {b["id"]: b for b in self.doc.get("beats") or []
                if isinstance(b, dict) and b.get("id") and b.get("locked")}
        try:
            casting = cast_mod.cast(sheet, base_dir=self.dir, variant=self.variant, keep=keep,
                                    ties=self.tie)
        except cast_mod.CastError as exc:
            raise JobError(str(exc)) from exc

        overwritten = [b for b in self.edited_beats if b not in casting.kept]
        self.sheet = sheet
        self.notes = [str(n) for n in casting.notes]
        self.edited_beats = [b for b in self.edited_beats if b in casting.kept]
        self._replace(self._fitted(casting.doc))
        self.save()
        return {"kept": casting.kept, "overwritten": overwritten, **self.state()}

    # ── Narration (Phase 12) ────────────────────────────────────────────────

    def voice(self, *, fit: bool = True, on_progress=None) -> dict:
        """Voice every line that is not on disk yet, then fit the beats to them.

        Costs one model call per *new* line and nothing for the rest: lines are
        cached by voice and text, so pressing this twice voices nothing the
        second time, and changing one line re-voices one. A line that fails is
        reported by beat and the others still land.

        `fit` is the narration setting the beat lengths — see `voice.fit`. It is
        a hand edit in every sense but the name: the operator pressed the
        button while looking at the beats, so it goes straight to the document
        without a verdict, and a locked beat keeps its length and is reported
        instead. It is on by default because a voiced line in a beat that is
        too short for it is a line that talks over the next picture.
        """
        from brand import voice as voice_mod

        tl = self.timeline()
        lines = [(b.id, b.say) for b in tl.beats if b.say]
        if not lines:
            raise JobError("no beat has a line to voice — write one in the loupe first")
        report = voice_mod.voice_lines(
            lines, tl.voice, self.dir,
            on_progress=(lambda n, total, bid: on_progress(
                n / max(total, 1) * 100, f"Voicing {bid} ({n}/{total})"))
            if on_progress else None)

        notes: list[str] = []
        if fit and report.seconds:
            fitted, notes = voice_mod.fit(self.doc, report.seconds)
            try:
                self._replace(timeline_mod.to_dict(
                    timeline_mod.from_dict(fitted, base_dir=self.dir)))
            except timeline_mod.TimelineError as exc:
                raise JobError(str(exc)) from exc
            self.save()
        else:
            # The lines are new files, so the loaded timeline has stale `line`s.
            self._replace(self.doc)
        return {"voiced": report.to_dict(), "fit_notes": notes, **self.state()}

    def _fitted(self, doc: dict) -> dict:
        """A freshly cast document, refitted to whatever lines are already voiced.

        Casting paces beats by the format's weights, which knows nothing about
        the lines — so every reroll, restyle and adopt would otherwise put the
        beats back to lengths the voice does not fit. Only the *cache* is read:
        this never calls the model, so a line that was never voiced simply stays
        unfitted and the linter says so.
        """
        tl = timeline_mod.from_dict(doc, base_dir=self.dir)
        try:
            lengths = {b.id: b.line_seconds for b in tl.beats if b.line_seconds}
        finally:
            tl.release()
        if lengths:
            from brand import voice as voice_mod

            doc, _ = voice_mod.fit(doc, lengths)
        return timeline_mod.to_dict(timeline_mod.from_dict(doc, base_dir=self.dir))

    # ── Directions: the reroll, N-up, on axes (Phases 10 and 14) ────────────

    def gallery(self, count: int = gallery_mod.DEFAULT_COUNT, *, axes=None,
                mode: str | None = None, base: str | None = None) -> dict:
        """`count` candidates from this job's sheet, the first being the current one.

        The same call `reroll()` makes, made N times and applied none of them,
        each at a different point on the axes switched on (`gallery.AXES`;
        trend and templates by default). `mode` is a preset instead of a list —
        `"subtle"` or `"strong"` — and `base` is a candidate key to vary from,
        which then sits second in the line-up beside its own variations.

        Locked beats are passed through, so they are identical in every
        candidate and the comparison is about the parts nobody pinned — which is
        what makes "lock the hook, show me four endings" the natural way to use
        this rather than something anybody had to build.

        **Nothing here touches the document.** Candidates are written under
        `gallery/<key>/` and the job's own `timeline.json` is unchanged until
        `adopt()`. Same rule as an option grid, one level out.
        """
        started = time.time()
        keep = {b["id"]: b for b in self.doc.get("beats") or []
                if isinstance(b, dict) and b.get("id") and b.get("locked")}
        try:
            chosen = gallery_mod.axes_for(axes, mode)
        except gallery_mod.GalleryError as exc:
            raise JobError(str(exc)) from exc
        pinned = self._candidate(base) if base else None
        if pinned is not None and pinned.current:
            pinned = None                  # varying the incumbent is a fresh generate

        from brand import author

        try:
            result = gallery_mod.build(
                self.sheet, self.dir, current=copy_mod.deepcopy(self.doc),
                origin=self.direction(), pinned=pinned, axes=chosen, count=count,
                keep=keep, restructure=self._restructure if author.available() else None)
        except cast_mod.CastError as exc:
            raise JobError(str(exc)) from exc

        folder = self.dir / GALLERY_DIR
        folder.mkdir(parents=True, exist_ok=True)

        differences = gallery_mod.differences(result.candidates)
        tiles = []
        for index, cand in enumerate(result.candidates):
            tiles.append({
                **self._candidate_tile(cand, folder),
                # A letter per tile rather than the step that produced it, which
                # means nothing to anybody: "Current", then A, B, C.
                "letter": "" if cand.current else chr(ord("A") + index - 1),
                "pinned": pinned is not None and cand.key == pinned.key,
                "differences": differences.get(cand.key, []),
            })

        # Stale candidates go **after** the new ones are written, never before.
        # Deleting the folder up front reads as the tidier order and opens a
        # window in which the browser is still fetching contact-sheet frames from
        # URLs that no longer exist — an `<img>` that 404s does not retry, so a
        # regenerate produced a grid of broken tiles with a successful response
        # above it. Writing first means a request landing mid-generate gets
        # either the old bytes or the new ones.
        #
        # A stale candidate is worth removing rather than leaving: it is a
        # document somebody can still press Use on, and it was cast from a lock
        # state that no longer exists. Underscored folders are caches, not
        # candidates (`STRUCTURE_DIR`).
        #
        # **Only folders written before this generate started.** Two generates
        # can be in flight at once — a slow Structure one and the Subtle click
        # after it — and each used to sweep everything outside its own line-up,
        # so whichever finished last deleted the other's candidates, and the page
        # showing the newer line-up answered "no candidate ... generate it first"
        # to every button on it. A folder written since this call began belongs
        # to a generate that started later, and the page shows that one.
        current = {c.key for c in result.candidates}
        for child in folder.iterdir():
            if not child.is_dir() or child.name in current or child.name.startswith("_"):
                continue
            stamp = child / DOC_FILE
            if stamp.exists() and stamp.stat().st_mtime >= started:
                continue
            shutil.rmtree(child, ignore_errors=True)
        return {
            "count": len(tiles),
            "asked": max(1, min(int(count), gallery_mod.MAX_COUNT)),
            "axes": list(result.axes),
            "mode": mode or "",
            "base": pinned.key if pinned is not None else "",
            # Per axis, whether it can vary this video at all and why not — so a
            # switch can be greyed out with its reason instead of producing tiles
            # that differ only in their captions.
            "available": {axis: {"label": gallery_mod.AXIS_LABELS[axis], **info}
                          for axis, info in result.available.items()},
            "short": list(result.short),
            "locked": sorted(keep),
            # Which beats an adopt would overwrite. The reroll's contract, said
            # before it costs anything rather than after: an unlocked beat that
            # was hand-edited *is* replaced, because asking for a different
            # casting is asking for different work.
            "edited_beats": [b for b in self.edited_beats if b not in keep],
            "candidates": tiles,
        }

    def _candidate(self, key: str):
        """A candidate back off disk: its document, sheet and direction."""
        home = self._candidate_home(key)
        doc = _read(home / DOC_FILE)
        if not doc:
            raise JobError(f"no candidate {key!r} in this gallery — generate it first")
        return gallery_mod.Candidate(
            direction=gallery_mod.Direction.from_dict(_read(home / DIRECTION_FILE)),
            sheet=_read(home / SHEET_FILE) or dict(self.sheet),
            doc=doc, notes=[str(n) for n in (_read(home / NOTES_FILE) or [])],
            current=doc == self.doc)

    def _candidate_home(self, key) -> Path:
        # The key reaches a filesystem path from a URL, so it is held to the one
        # shape `gallery.key_of` produces. Anything else is not a candidate.
        key = str(key or "")
        if len(key) != 12 or any(c not in "0123456789abcdef" for c in key):
            raise JobError(f"no candidate {key!r} in this gallery — generate it first")
        return self.dir / GALLERY_DIR / key

    def _restructure(self, sheet: dict, slug: str) -> dict:
        """This video's copy rewritten for another format. One model call, cached.

        The structure axis is the one axis that cannot be derived: a format
        decides which roles exist, and copy written for `problem-proof-offer`
        has no `contrast` block for `before-after` to cast. So it goes back to
        the brief writer — `author.write_brief`, the call Home already makes,
        with the existing copy as the brief — rather than a new kind of call.
        Cached by what was asked, so regenerating with other axes switched is
        free, and it proposes: nothing is applied until somebody adopts it.
        """
        from brand import author
        from brand import kit as kit_mod
        from brand import packs as packs_mod

        topic = gallery_mod.restructure_topic(sheet)
        pack_slug = str(sheet.get("trend_pack") or "")
        narrate = any(isinstance(b, dict) and b.get("say")
                      for v in (sheet.get("copy") or {}).values()
                      for b in (v if isinstance(v, list) else [v]))
        digest = hashlib.sha1(json.dumps([topic, slug, pack_slug, narrate], sort_keys=True)
                              .encode("utf-8")).hexdigest()[:16]
        cache = self.dir / GALLERY_DIR / STRUCTURE_DIR / f"{digest}.json"
        hit = _read(cache)
        if isinstance(hit, dict) and hit.get("copy"):
            return {**sheet, "format": hit.get("format") or slug, "copy": hit["copy"]}

        try:
            fmt = formats_mod.load(slug)
        except formats_mod.FormatError as exc:
            raise JobError(str(exc)) from exc
        kit = None
        if sheet.get("brand"):
            try:
                kit = kit_mod.load(str(sheet["brand"]))
            except FileNotFoundError:
                kit = None
        pack = None
        if pack_slug:
            try:
                pack = packs_mod.load(pack_slug)
            except packs_mod.PackError:
                pack = None
        try:
            seconds = float(sheet.get("seconds") or 20)
        except (TypeError, ValueError):
            seconds = 20.0
        written, _ = author.write_brief(topic, fmt, kit=kit, seconds=seconds,
                                        ratio=str(sheet.get("ratio") or "9:16"),
                                        pack=pack, narrate=narrate)
        cache.parent.mkdir(parents=True, exist_ok=True)
        _write(cache, {"format": written["format"], "copy": written["copy"]})
        return {**sheet, "format": written["format"], "copy": written["copy"]}

    def _candidate_tile(self, cand, folder: Path) -> dict:
        """One candidate written to disk, with a contact sheet a UI can show."""
        home = folder / cand.key
        home.mkdir(parents=True, exist_ok=True)
        _write(home / DOC_FILE, cand.doc)
        _write(home / SHEET_FILE, cand.sheet)
        _write(home / DIRECTION_FILE, cand.direction.to_dict())
        _write(home / NOTES_FILE, cand.notes)

        tl = timeline_mod.from_dict(cand.doc, base_dir=self.dir)
        try:
            canvas = tl.canvas.preview(THUMB_DIVISOR)
            instances = tl.instances(canvas)
            frames = []
            for index, beat in enumerate(tl.beats):
                name = f"{_safe(beat.id)}.jpg"
                if not (home / name).exists():
                    # The folder is the document's hash, so a frame already here
                    # is a frame of this exact beat in this exact document.
                    instances[index].frame(beat.duration * THUMB_AT).convert("RGB").save(
                        home / name, quality=82)
                frames.append({
                    "beat": beat.id,
                    "template": beat.template,
                    "seconds": round(beat.duration, 2),
                    "locked": bool(beat.locked),
                    "transition_out": beat.transition_out,
                    # Which asset roles this beat's template actually draws, so a
                    # drop target can offer `product` only where the picture
                    # would appear. The alternative is a UI with its own copy of
                    # the catalog, which is the second source of truth that makes
                    # a drop accepted here and dropped by the linter there.
                    "draws": templates_draws(beat.template),
                    "url": f"/outputs/{self.id}/{GALLERY_DIR}/{cand.key}/{name}",
                })
            issues = lint.check_timeline(tl, render_frames=False)
            return {
                "key": cand.key,
                "variant": cand.variant,
                "current": cand.current,
                "seconds": round(tl.duration, 2),
                "beats": frames,
                "notes": cand.notes,
                **gallery_mod.describe(cand),
                # The voice actually heard, which a document naming none still has.
                "voice": tl.voice,
                "clip_url": self.gallery_clip_url(cand.key),
                "issues": [_issue(i) for i in issues],
                "counts": {"errors": sum(1 for i in issues if i.severity == "error"),
                           "warnings": sum(1 for i in issues if i.severity == "warning")},
            }
        finally:
            tl.release()

    def gallery_clip(self, key: str, *, profile: str | None = None) -> Path:
        """One candidate as a video, rendered on demand and kept.

        On demand rather than with the contact sheets, and the numbers are why:
        casting four candidates costs 0.7s and their contact sheets 1.3s, while
        four preview renders of a sixteen-second spot cost 15.8s. A generate that
        took twenty seconds to answer would be a generate nobody presses twice.
        Playing one costs about four seconds the first time and nothing after,
        which is the trade this lane keeps making — pay for pixels when somebody
        asks to look at them. Hovering a card is "asking" (Phase 14); the folder
        is the document's hash, so a clip found here is always this document's.
        """
        p = preview.get(profile)
        home = self._candidate_home(key)
        doc_path = home / DOC_FILE
        if not doc_path.exists():
            raise JobError(f"no candidate {key!r} in this gallery — generate it first")

        out = home / f"{p.stem}.mp4"
        if out.exists():
            return out
        tl = timeline_mod.from_dict(_read(doc_path) or {}, base_dir=self.dir)
        try:
            preview.render_preview(tl, home, profile=p)
        finally:
            tl.release()
        return out

    def gallery_clip_url(self, key: str, *, profile: str | None = None) -> str | None:
        p = preview.get(profile)
        path = self._candidate_home(key) / f"{p.stem}.mp4"
        return (f"/outputs/{self.id}/{GALLERY_DIR}/{key}/{p.stem}.mp4"
                if path.exists() else None)

    def adopt(self, key: str) -> dict:
        """Take one candidate as the document. The gallery's only apply.

        The candidate's **sheet and direction come with it**. A direction in
        another trend, voice or structure changed the sheet it was cast from, and
        the sheet is what the next reroll re-casts — adopt the document alone and
        the first reroll after it quietly takes the video back to the old pack.

        Adopting the current one is a no-op rather than an error: it is the
        answer "keep what I have", and a control that refuses the option it
        offered is a control that has to be explained.
        """
        cand = self._candidate(key)
        if cand.doc == self.doc:
            return {"adopted": key, "changed": False, **self.state()}

        try:
            tl = timeline_mod.from_dict(cand.doc, base_dir=self.dir)
        except timeline_mod.TimelineError as exc:
            raise JobError(f"candidate {key} does not load: {exc}") from exc
        tl.release()

        kept = [b.get("id") for b in cand.doc.get("beats") or []
                if isinstance(b, dict) and b.get("locked")]
        self.sheet = dict(cand.sheet)
        self.variant = cand.direction.variant
        self.ties = cand.direction.ties
        self.notes = list(cand.notes)
        # Same rule as a reroll: a locked beat carried its hand work through the
        # splice, so it is still edited. Everything else in this document was
        # derived by the caster just now and has never been touched.
        self.edited_beats = [b for b in self.edited_beats if b in kept]
        self._replace(self._fitted(cand.doc))
        self.save()
        return {"adopted": key, "changed": True, **self.state()}

    def critique(self) -> dict:
        """Ask the model to review the document. **Applies nothing.**

        Returns the edits it proposed and what the linter says would happen if
        they landed, so the operator decides. That is a third gate on top of the
        two `critique.review()` already provides, and each catches something the
        others cannot: `apply` refuses an edit that is not in the vocabulary, the
        verdict discards a patch that measures worse, and the person catches the
        patch that measures the same and reads worse — which is most of them,
        because the things a critique improves are exactly the ones no mechanical
        check scores.

        Accepting is a normal `edit()` call with the edits the operator kept, so
        an accepted critique goes through the same path as a hand edit and gets
        the same locked-beat refusals. There is no separate apply.
        """
        from brand import author

        tl = self.timeline()
        issues = lint.check_timeline(tl)
        revision, notes = author.suggest_revision(critique.packet(tl, issues=issues))

        # Linted as a preview against a copy. The verdict is advice here rather
        # than a gate — the operator is the gate — but "this would add two errors"
        # is the single most useful thing to put next to an Accept button.
        verdict = critique.review(self.doc, revision, base_dir=self.dir)

        # What the video would end up *lasting*, surfaced next to the Accept
        # button. The first real critique run quietly retimed all five beats to
        # take a 20-second video to 15 "for better phone viewing" — a defensible
        # opinion and completely not its call, since the length is the operator's
        # and, once there is narration, the thing the beats were cut to. The
        # prompt forbids it now; this is what catches the next model that does it
        # anyway, because no lint check can: every beat was still legal.
        seconds_after = None
        if revision["edits"]:
            preview, _, _ = critique.apply(self.doc, revision,
                                           clips=self.timeline().clip_refs())
            try:
                seconds_after = round(
                    timeline_mod.from_dict(preview, base_dir=self.dir).duration, 2)
            except timeline_mod.TimelineError:
                seconds_after = None

        return {
            "edits": revision["edits"],
            "summary": revision.get("notes", ""),
            "notes": [str(n) for n in notes],
            "applied": verdict.applied,
            "refused": verdict.refused,
            "would_improve": verdict.accepted,
            "verdict": verdict.summary(),
            "seconds_before": round(tl.duration, 2),
            "seconds_after": seconds_after,
            "issues_after": [_issue(i) for i in verdict.issues_after],
        }

    # ── Pixels ──────────────────────────────────────────────────────────────

    def thumb_url(self, beat_id: str) -> str:
        return f"/outputs/{self.id}/{THUMB_DIR}/{self._thumb_name(beat_id)}"

    def clip_url(self, beat_id: str, *, profile: str | None = None) -> str:
        """Where this beat's clip lives, whether or not it has been rendered.

        Derived from the same hash the file is named for, so the URL changes when
        the beat does — the cache-busting the thumbnails get for free, and for
        the same reason: a browser holding a `<video>` from before an edit will
        keep it otherwise.
        """
        return f"/outputs/{self.id}/{CLIP_DIR}/{self._clip_name(beat_id, profile)}"

    def _clip_name(self, beat_id: str, profile: str | None) -> str:
        p = preview.get(profile)
        return f"{_clip_prefix(beat_id)}{self._hash([beat_id], profile=p.id)}.mp4"

    def thumbs(self) -> dict[str, str]:
        """Render every beat's contact-sheet frame that is not already on disk."""
        folder = self.dir / THUMB_DIR
        folder.mkdir(parents=True, exist_ok=True)
        tl = self.timeline()
        canvas = tl.canvas.preview(THUMB_DIVISOR)
        instances = None
        for index, beat in enumerate(tl.beats):
            path = folder / self._thumb_name(beat.id)
            if path.exists():
                continue
            # Built lazily: on the common path — one beat edited, eleven cached —
            # nothing needs building at all, and `instances()` lays out every
            # template in the document.
            if instances is None:
                instances = tl.instances(canvas)
            instances[index].frame(beat.duration * THUMB_AT).convert("RGB").save(path)
            self._sweep(folder, f"{_safe(beat.id)}-", path.name)
        return {b.id: self.thumb_url(b.id) for b in tl.beats}

    def still(self, beat_id: str, at: float = THUMB_AT, divisor: int = LOUPE_DIVISOR):
        """One frame of one beat, by fraction through it. The loupe's scrubber.

        Beat-local rather than `compose.frame_at`'s absolute time: the loupe is
        looking at *this beat*, and a frame sampled from the whole video shows
        whatever transition happens to straddle that moment instead.
        """
        tl = self.timeline()
        index = next((i for i, b in enumerate(tl.beats) if b.id == beat_id), None)
        if index is None:
            raise JobError(f"no beat {beat_id!r} in this timeline")
        beat = tl.beats[index]
        canvas = tl.canvas.preview(max(1, int(divisor)))
        local = max(0.0, min(1.0, float(at))) * beat.duration
        return tl.instances(canvas)[index].frame(local)

    def mark_still(self, beat_id: str, mark: dict | None, *, bg: str | None = None,
                   at: float = THUMB_AT, divisor: int = LOUPE_DIVISOR):
        """One frame of one beat with a *draft* mark on it. Applies nothing.

        The drift correction is the one edit in this lane whose value cannot be
        judged from a list — "0.1 to the left" means nothing until you see the
        badge move — so the loupe has to be able to render a nudge it has not
        committed. It goes through `preview.draft_timeline`, which loads a deep
        copy: the same rule the option grids follow, for the same reason.

        The throwaway timeline is released rather than dropped, because a clip
        beat opens a decoder and on Windows that locks the client's file.
        """
        index = next((i for i, b in enumerate(self.timeline().beats) if b.id == beat_id), None)
        if index is None:
            raise JobError(f"no beat {beat_id!r} in this timeline")
        try:
            tl = preview.draft_timeline(self.doc, self.dir, beat_id, mark, bg)
        except (ValueError, timeline_mod.TimelineError) as exc:
            raise JobError(str(exc)) from exc
        try:
            beat = tl.beats[index]
            canvas = tl.canvas.preview(max(1, int(divisor)))
            local = max(0.0, min(1.0, float(at))) * beat.duration
            return tl.instances(canvas)[index].frame(local)
        finally:
            tl.release()

    def render(self, *, on_progress=None, crf: int | None = None,
               preset: str | None = None) -> dict:
        """Full render into the job folder. Deterministic; no model in the loop.

        The numbers come from `preview.FINAL` rather than being repeated here, so
        the full render and the previews are described by one set of objects and
        the final render's file names are the profile's, not this function's.
        """
        profile = preview.FINAL
        result = compose.render_timeline(
            self.timeline(), self.dir,
            crf=profile.crf if crf is None else crf,
            preset=profile.x264 if preset is None else preset,
            stem=profile.stem, mixed_stem=profile.mixed_stem,
            on_progress=on_progress)
        return {**result, "profile": profile.id, "url": f"/outputs/{self.id}/{result['file']}"}

    # ── Export: every ratio from one document (Phase 16) ───────────────────

    def _at_ratio(self, ratio: str):
        """This document at another ratio, loaded. The job's own ratio is untouched.

        A copy with `ratio` replaced, never a `set_document`: exporting a 4:5 cut
        of a 9:16 video must not turn the video into a 4:5 one. Every template
        lays out in fractions, so the same document is a native layout at each
        ratio rather than a crop — which is the whole reason this lane can offer
        "every ratio at once" and a crop-and-pray tool cannot.
        """
        if ratio not in canvas_mod.names():
            raise JobError(f"unknown ratio {ratio!r} (have: {', '.join(canvas_mod.names())})")
        doc = copy_mod.deepcopy(self.doc)
        doc["ratio"] = ratio
        try:
            return timeline_mod.from_dict(doc, base_dir=self.dir)
        except timeline_mod.TimelineError as exc:
            raise JobError(str(exc)) from exc

    def _export_dir(self, ratio: str) -> Path:
        return self.dir / EXPORT_DIR / ratio.replace(":", "x")

    def export_plan(self) -> dict:
        """What exporting each ratio would give: a poster, the report, any file already made.

        The linter runs per ratio because layout does: a headline that fits a
        9:16 frame can run under the safe area at 16:9, and that is found here,
        before the render rather than in it. A file already rendered is offered
        only while it is still of this document — the folder remembers which
        document it rendered, the same identity rule the thumbnails follow.
        """
        digest = self._export_hash()
        out = []
        for ratio in canvas_mod.names():
            tl = self._at_ratio(ratio)
            try:
                folder = self._export_dir(ratio)
                folder.mkdir(parents=True, exist_ok=True)
                poster = folder / f"poster-{digest}.jpg"
                if not poster.exists() and tl.beats:
                    first = tl.beats[0]
                    tl.instances(tl.canvas.preview(4))[0].frame(first.duration * THUMB_AT)                         .convert("RGB").save(poster, quality=84)
                    self._sweep(folder, "poster-", poster.name)
                issues = lint.check_timeline(tl, render_frames=False)
                meta = _read(folder / EXPORT_META) or {}
                current = meta.get("doc") == digest and (folder / str(meta.get("file", ""))).is_file()
                out.append({
                    "ratio": ratio,
                    "size": [tl.canvas.width, tl.canvas.height],
                    "current": ratio == self.doc.get("ratio"),
                    "poster_url": f"/outputs/{self.id}/{EXPORT_DIR}/{folder.name}/{poster.name}",
                    "counts": {"errors": sum(1 for i in issues if i.severity == "error"),
                               "warnings": sum(1 for i in issues if i.severity == "warning")},
                    "issues": [_issue(i) for i in issues][:12],
                    "file": ({"url": f"/outputs/{self.id}/{EXPORT_DIR}/{folder.name}/{meta['file']}",
                              "size_mb": meta.get("size_mb"), "duration": meta.get("duration")}
                             if current else None),
                })
            finally:
                tl.release()
        return {"duration": round(max((float(b.get("end") or 0) for b in self.doc.get("beats") or []),
                                      default=0.0), 2),
                "ratios": out}

    def export(self, ratios, *, on_progress=None, crf: int | None = None,
               preset: str | None = None) -> dict:
        """Render the document at each ratio asked for, each into its own folder.

        Sequential, and one progress bar across all of them: the encoder already
        uses every core, so two ratios at once would each take twice as long and
        report two half-truths. A ratio that fails is reported by name and the
        rest still render — three good files and a reason are worth more than an
        exception and none.
        """
        asked = [r for r in dict.fromkeys(ratios or []) if r]
        if not asked:
            raise JobError("pick at least one ratio to export")
        for ratio in asked:
            if ratio not in canvas_mod.names():
                raise JobError(f"unknown ratio {ratio!r} (have: {', '.join(canvas_mod.names())})")
        profile = preview.FINAL
        digest = self._export_hash()
        done, failed = [], {}
        for n, ratio in enumerate(asked):
            def report(stage, pct, message, n=n, ratio=ratio):
                if on_progress:
                    on_progress(stage, (n + pct / 100) / len(asked) * 100, f"{ratio}: {message}")
            tl = self._at_ratio(ratio)
            folder = self._export_dir(ratio)
            try:
                result = compose.render_timeline(
                    tl, folder, crf=profile.crf if crf is None else crf,
                    preset=profile.x264 if preset is None else preset,
                    stem=profile.stem, mixed_stem=profile.mixed_stem, on_progress=report)
            except (RuntimeError, ValueError, OSError) as exc:
                failed[ratio] = str(exc)
                continue
            finally:
                tl.release()
            _write(folder / EXPORT_META, {"doc": digest, "file": result["file"],
                                          "size_mb": result["size_mb"],
                                          "duration": result["duration"]})
            done.append({"ratio": ratio, "size": result["size"], "size_mb": result["size_mb"],
                         "duration": result["duration"], "frames": result["frames"],
                         "url": f"/outputs/{self.id}/{EXPORT_DIR}/{folder.name}/{result['file']}"})
        return {"rendered": done, "failed": failed, **self.export_plan()}

    def preview(self, *, profile: str | None = None, on_progress=None) -> dict:
        """The whole video, small and fast, into its own files.

        The point of it is the one question a contact sheet cannot answer: does
        this thing *play*. Twelve stills say nothing about whether beat 4 lands
        before its line is readable or whether three whips in a row are two too
        many.

        Its own files, and that is the load-bearing part rather than a detail.
        `preview.Profile` carries the stem, so a preview physically cannot land
        on `video.mp4` or `final.mp4` — which matters because this is a button
        somebody presses while a finished render is sitting in the same folder,
        and destroying it to check the pacing would be an expensive way to find
        out.

        The URL carries a hash of the document rather than a timestamp: the file
        name is fixed, so a browser that cached the last preview would keep
        serving it. Same problem `?t=` solves in the Studio lane, answered with
        the thing the picture actually depends on.
        """
        p = preview.get(profile)
        if p is preview.FINAL:
            # Not reachable through `preview.catalog()`, which does not offer it.
            # Reachable through the query string, which is why it is refused here
            # rather than left to work: a "preview" writing the final render's
            # files is exactly what the profile split exists to prevent.
            raise JobError("'final' is not a preview profile — use the render endpoint")
        result = preview.render_preview(self.timeline(), self.dir, profile=p,
                                        on_progress=on_progress)
        return {**result,
                "url": f"/outputs/{self.id}/{result['file']}?v={self._doc_hash()}"}

    def beat_clip(self, beat_id: str, *, profile: str | None = None) -> Path:
        """This beat, moving, on disk. Cached by what the beat is.

        The loupe's still and this clip answer different questions and both are
        worth having: a still is scrubabble and instant, a clip is the only way
        to see an entry animation arrive — or fail to, on a beat nudged below the
        1.2s floor the linter warns about. The warning says the number; the clip
        shows the headline still sliding when the beat ends.
        """
        p = preview.get(profile)
        tl = self.timeline()
        if not any(b.id == beat_id for b in tl.beats):
            raise JobError(f"no beat {beat_id!r} in this timeline")

        folder = self.dir / CLIP_DIR
        folder.mkdir(parents=True, exist_ok=True)
        name = self._clip_name(beat_id, p.id)
        path = folder / name
        if not path.exists():
            preview.beat_clip(tl, beat_id, path, profile=p)
            self._sweep(folder, _clip_prefix(beat_id), name)
        return path

    def options(self, beat_id: str, kind: str, *, profile: str | None = None) -> list[dict]:
        """Every candidate for one choice on one beat, each as a clip.

        This is the surface that turns a dropdown of eight words into eight
        pictures. `transition_out` is the clearest case — nobody knows what
        `push_up` looks like against *this* pair of beats until they see it, and
        the alternative today is to apply one, look, and apply another.

        **Nothing here changes the document.** Each tile renders from a private
        copy loaded for the purpose; the operator picks one and the pick goes
        through the ordinary edit endpoint, which is the same single apply path a
        model's accepted critique takes. An option grid that half-applied a
        candidate in order to render it would be a second way to change a beat,
        with the locked-beat refusal on only one of them.
        """
        p = preview.get(profile)
        tl = self.timeline()
        index = next((i for i, b in enumerate(tl.beats) if b.id == beat_id), None)
        if index is None:
            raise JobError(f"no beat {beat_id!r} in this timeline")

        try:
            values = preview.option_values(kind)
        except ValueError as exc:
            raise JobError(str(exc)) from exc

        # A transition clip shows the boundary, so it is a picture of two beats
        # and goes stale when either changes. See `_hash`.
        covers = [beat_id]
        if kind == "transition":
            if index >= len(tl.beats) - 1:
                raise JobError(f"beat {beat_id!r} is last, so it has no cut to preview")
            covers.append(tl.beats[index + 1].id)
        if kind == "motion" and tl.beats[index].bg.is_clip:
            # Checked here as well as in `preview.variant_timeline`, and not only
            # for the error message: the grid would otherwise render its first
            # tile before finding out, which is a second of work to produce a
            # refusal.
            raise JobError(f"beat {beat_id!r} sits on a clip, which supplies its own "
                           f"move — there is no move to choose")

        folder = self.dir / CLIP_DIR
        folder.mkdir(parents=True, exist_ok=True)
        digest = self._hash(covers, profile=p.id, kind=kind)

        out = []
        for value in values:
            prefix = f"{_safe(beat_id)}-{_safe(kind)}-{_safe(value['id'])}-"
            name = f"{prefix}{digest}.mp4"
            path = folder / name
            if not path.exists():
                try:
                    preview.option_clip(self.doc, self.dir, beat_id, kind, value["id"],
                                        path, profile=p)
                except ValueError as exc:
                    raise JobError(str(exc)) from exc
                self._sweep(folder, prefix, name)
            out.append({**value,
                        "current": _current_option(tl.beats[index], kind) == value["id"],
                        "url": f"/outputs/{self.id}/{CLIP_DIR}/{name}"})
        return out

    def _export_hash(self) -> str:
        """The document minus its own ratio: what every exported file depends on.

        An export renders the document at a ratio it names itself, so switching
        the video from 9:16 to 4:5 changes nothing in an already rendered 1:1
        file, and must not mark it stale.
        """
        doc = {k: v for k, v in self.doc.items() if k != "ratio"}
        return hashlib.sha1(json.dumps(doc, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:12]

    def _doc_hash(self) -> str:
        """The whole document, hashed. Cache-busts artifacts with fixed names."""
        blob = json.dumps(self.doc, sort_keys=True, default=str)
        return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:12]

    # ── Thumbnail identity ──────────────────────────────────────────────────

    def _thumb_name(self, beat_id: str) -> str:
        return f"{_safe(beat_id)}-{self._hash([beat_id], at=THUMB_AT, divisor=THUMB_DIVISOR)}.png"

    def _entry(self, beat_id: str) -> dict:
        """One beat as the document stores it, with its position taken out.

        `start` and `end` are dropped and replaced by the length. A beat's
        picture does not depend on where the beat sits in the video; only its
        duration matters, because that is what the entry animations are timed
        against. Hashing absolute times meant nudging beat 2 re-rendered every
        thumbnail after it, and a locked beat — whose whole promise is that it
        came back unchanged — re-rendered on every reroll, because the beats
        before it had re-timed around it.
        """
        entry = dict(next((b for b in self.doc.get("beats") or []
                           if isinstance(b, dict) and b.get("id") == beat_id), {}))
        start, end = entry.pop("start", 0), entry.pop("end", 0)
        entry["duration"] = round(float(end) - float(start), 3)
        # The spoken line changes what a beat *sounds* like and not one pixel of
        # it, so rewording it must not cost a thumbnail. Everything that does
        # draw stays in: the thumbnail rule is "hash what the picture depends on".
        entry.pop("say", None)
        return entry

    def _hash(self, beat_ids: list[str], **extra) -> str:
        """What a picture of these beats depends on, hashed.

        Three things are easy to get wrong here and all three were.

        The beat entry is not enough on its own. A beat draws against the
        document's ratio, its accent and its brand — the ratio decides the whole
        layout, the accent overrides the sampled palette, and the brand decides
        which pool `brand:tin` resolves in. Leaving any of them out produces the
        classic cache fault: change the ratio, get the old picture back.

        The entry is also too much, which `_entry` handles.

        And **some pictures are of more than one beat**, which is why this takes
        a list. A transition option clip shows the boundary between two beats, so
        it goes stale when the *incoming* beat is edited just as surely as when
        the outgoing one is. Hashing only the beat whose transition it is would
        serve the old cut back after the next beat's copy changed — the same
        fault as the ratio one, arriving from the side.

        `extra` is everything about the request rather than about the document:
        the size it was rendered at, the profile, the candidate value being
        previewed. Two option tiles differ *only* by that, so it cannot be left
        out either.
        """
        header = {k: self.doc.get(k) for k in ("ratio", "fps", "accent", "brand", "assets")}
        blob = json.dumps({"beats": [self._entry(b) for b in beat_ids],
                           "doc": header, "tags": self._mark_tags(beat_ids), **extra},
                          sort_keys=True, default=str)
        return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:12]

    def _mark_tags(self, beat_ids: list[str]) -> dict:
        """What each beat's mark resolves to *today*, for the ones that have one.

        A fourth way the picture can change while the document does not, after
        the ratio, the incoming beat and the request. A mark draws where a tagged
        target says, and that tag lives in a sidecar beside the client's clip —
        re-tag `van_side` with a bigger box, keep the same name, and every byte of
        the document is identical while every frame of that beat is different.

        Taken off the loaded timeline rather than by stat-ing the sidecar,
        because the timeline is already loaded on every path that reaches here
        and it holds the resolved tag. A tag that will not load contributes
        nothing, which is correct: the mark does not draw either.
        """
        try:
            tl = self.timeline()
        except Exception:
            return {}
        wanted = set(beat_ids)
        return {b.id: b.mark.spec.to_dict() for b in tl.beats
                if b.id in wanted and b.mark.spec is not None}

    @staticmethod
    def _sweep(folder: Path, prefix: str, keep: str) -> None:
        """Drop superseded files sharing a prefix. Ten edits are not ten files.

        Matched on the prefix rather than on the beat id alone: an option grid
        writes eight current files for one beat, and a sweep that took the beat
        id would delete seven of them on the way to writing the eighth.
        """
        for old in folder.glob(f"{prefix}*"):
            if old.name != keep:
                old.unlink(missing_ok=True)


# ── Module surface ──────────────────────────────────────────────────────────

def create(sheet: dict, *, job_id: str | None = None, kit=None) -> Job:
    """Cast a sheet into a new job folder.

    Casting can fail on a sheet naming no format, and it should fail here rather
    than produce an empty job — a job folder that exists but holds nothing is a
    thing a UI then has to have a state for.
    """
    jid = job_id or str(uuid.uuid4())
    folder = OUTPUTS_DIR / jid
    folder.mkdir(parents=True, exist_ok=True)
    try:
        casting = cast_mod.cast(sheet, kit=kit, base_dir=folder)
    except cast_mod.CastError as exc:
        raise JobError(str(exc)) from exc

    # Stored in loaded-and-reserialised form, not as the caster emitted it. The
    # two are the same document — that is the zero-repair contract — but only one
    # of them carries absolute times, and every later read expects those.
    doc = timeline_mod.to_dict(timeline_mod.from_dict(casting.doc, base_dir=folder))
    job = Job(id=jid, dir=folder, sheet=dict(sheet), doc=doc,
              variant=casting.variant, ties=casting.ties,
              notes=[str(n) for n in casting.notes])
    return job.save()


def load(job_id: str) -> Job:
    folder = OUTPUTS_DIR / job_id
    doc_path = folder / DOC_FILE
    if not doc_path.exists():
        raise JobError(f"no brand job {job_id!r}")
    meta = _read(folder / CAST_FILE) or {}
    return Job(
        id=job_id,
        dir=folder,
        sheet=_read(folder / SHEET_FILE) or {},
        doc=_read(doc_path) or {},
        variant=int(meta.get("variant") or 0),
        ties=int(meta["ties"]) if isinstance(meta.get("ties"), int) else None,
        notes=[str(n) for n in (meta.get("notes") or [])],
        edited_beats=[str(b) for b in (meta.get("edited_beats") or [])],
    )


def templates_draws(template_id: str) -> list[str]:
    """`templates.draws` without importing Pillow at the router. See templates.py."""
    from brand import templates as templates_mod

    return templates_mod.draws(template_id)


def templates_spec(template_id: str) -> dict | None:
    """`templates.spec` without importing Pillow at the router. See templates.py."""
    from brand import templates as templates_mod

    return templates_mod.spec(template_id)


def vocabulary() -> dict:
    """Every closed list a UI offers a choice from.

    One endpoint rather than four because they are one thing: the vocabulary the
    document is allowed to contain. A control offering anything outside it is how
    an editor grows an escape hatch.
    """
    from brand import mark as mark_mod
    from brand import templates as templates_mod
    from brand import transitions as transitions_mod

    return {
        "templates": templates_mod.CATALOG,
        "transitions": [{"id": name, "label": transitions_mod.get(name).label}
                        for name in transitions_mod.names()],
        "motions": sorted(templates_mod.BG_MOTIONS),
        "fits": list(templates_mod.BG_FITS),
        "ratios": canvas_mod.names(),
        "beat_seconds": [timeline_mod.MIN_BEAT_SECONDS, 12.0],
        # Which sizes a preview may be asked for, and which choices have an
        # option grid behind them. Both are closed lists for the same reason
        # everything else here is: a control offering a fourth profile or a third
        # option kind would be offering something no endpoint can render.
        "preview_profiles": preview.catalog(),
        "option_kinds": ["transition", "motion"],
        # Where a mark may sit on the thing it is stuck to, and how far a drift
        # correction may go. The bounds are in here rather than typed into the UI
        # because a slider whose range disagrees with `critique.apply`'s check
        # produces a control that refuses its own end stops.
        # The voices a line may be read in (Phase 12). Closed like every other
        # list here: a free-text box would offer a name Orpheus refuses.
        "voices": _voices(),
        "placements": list(mark_mod.PLACEMENTS),
        "mark_nudge": [-mark_mod.MAX_NUDGE, mark_mod.MAX_NUDGE],
        "mark_scale": [mark_mod.MIN_SCALE, mark_mod.MAX_SCALE],
    }


def _voices() -> list[str]:
    from config import ORPHEUS_VOICES

    return list(ORPHEUS_VOICES)


def _current_option(beat, kind: str) -> str | None:
    """Which candidate the beat already has, so a grid can mark it.

    Worth the three lines: an option grid with nothing marked makes the operator
    guess which tile is the status quo, and picking the one already applied is a
    no-op edit that reports "applied" and changes nothing.
    """
    if kind == "transition":
        return beat.transition_out or "cut"
    if kind == "motion":
        return beat.bg.motion if beat.bg.asset else None
    return None


def _voice_mod():
    # Imported where it is used, as everywhere else in this module: the job layer
    # loads without the audio stack until something asks about a voice.
    from brand import voice as voice_mod
    return voice_mod


def _frame(tl) -> dict:
    """The overlay boxes for the editor's player, as (l, t, r, b) fractions.

    Read from the same places the linter and the templates read them, never
    restated: `canvas.safe_box`, `BeatTemplate.content_box` (called on a stand-in
    holding only the canvas, so no template is laid out to answer this) and
    `timeline.CAPTION_BANDS`. A second copy of where TikTok's rail sits is how an
    overlay and the linter end up disagreeing about the same headline.
    """
    from types import SimpleNamespace

    from brand import templates as templates_mod

    c = tl.canvas
    w, h = float(c.width), float(c.height)

    def frac(box):
        l, t, r, b = box
        return [round(l / w, 4), round(t / h, 4), round(r / w, 4), round(b / h, 4)]

    content = templates_mod.BeatTemplate.content_box.fget(
        SimpleNamespace(canvas=c, idle_float=True))
    band = tl.caption_box()
    return {
        "safe": frac(c.safe_box),
        "content": frac(content),
        "caption": frac(band) if band else None,
        "bands": {name: [top, bottom] for name, (top, bottom) in timeline_mod.CAPTION_BANDS.items()
                  if bottom > top},
    }


def _issue(issue) -> dict:
    return {"element": issue.element, "kind": issue.kind,
            "message": issue.message, "severity": issue.severity}


def _clip_prefix(beat_id: str) -> str:
    """Everything before the hash in a beat clip's file name.

    A separate namespace from the option clips (`<beat>-transition-…`) so the
    sweep that drops a superseded beat clip cannot take an option grid's eight
    current files with it. Both live in `clips/`.
    """
    return f"{_safe(beat_id)}-beat-"


def _safe(name: str) -> str:
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in str(name))[:48] or "beat"


def _read(path: Path):
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise JobError(f"{path.name} is unreadable: {exc}") from exc


def _write(path: Path, payload) -> None:
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


# ── The Videos page (Phase 13) ──────────────────────────────────────────────
# Until Phase 13 the only way back to a video was the browser tab it was made
# in: the job lived on disk and nothing listed it. A job folder is recognised by
# its three files, which is also what separates it from a Studio job sharing
# `outputs/` — those never have a `timeline.json`.

_TITLE_SLOTS = ("line", "title", "label", "value", "quote", "name")


def _title(doc: dict) -> str:
    """A video's name: the first thing its first beat says on screen.

    Derived rather than asked for, because a name nobody typed is still better
    than a uuid, and asking for one before the first cast is a form field
    between somebody and their video.
    """
    for beat in doc.get("beats") or []:
        slots = beat.get("slots") if isinstance(beat, dict) else None
        for key in _TITLE_SLOTS:
            value = (slots or {}).get(key)
            if isinstance(value, str) and value.strip():
                text = " ".join(value.split())
                return text[:60] + ("..." if len(text) > 60 else "")
    return "Untitled video"


def list_jobs(limit: int = 60) -> list[dict]:
    """Every brand job on disk, newest edit first. Reads JSON only, never pixels.

    The thumbnail is whichever contact-sheet frame of the first beat is already
    on disk; a job whose thumbnails were never drawn shows none rather than
    paying for a render to decorate a list.
    """
    out = []
    if not OUTPUTS_DIR.is_dir():
        return out
    for folder in OUTPUTS_DIR.iterdir():
        doc_path = folder / DOC_FILE
        if (not folder.is_dir() or folder.name.startswith("_")
                or not doc_path.exists() or not (folder / SHEET_FILE).exists()):
            continue
        try:
            doc = json.loads(doc_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        # A job cast against a gate's stand-in kit (`_demo_cast`, `_demo_format`…)
        # is a test artifact the gates leave in `outputs/` on purpose so their
        # review pages can link to it. Listing them buried the real videos under
        # a hundred copies of the fixture brief, so a kit named with a leading
        # underscore marks a job as not a person's.
        if str(doc.get("brand") or "").startswith("_"):
            continue
        beats = [b for b in doc.get("beats") or [] if isinstance(b, dict)]
        seconds = max((float(b.get("end") or 0) for b in beats), default=0.0)
        thumb = None
        if beats:
            first = _safe(str(beats[0].get("id") or ""))
            frames = sorted((folder / THUMB_DIR).glob(f"{first}-*.png"),
                            key=lambda p: p.stat().st_mtime, reverse=True) \
                if (folder / THUMB_DIR).is_dir() else []
            if frames:
                thumb = f"/outputs/{folder.name}/{THUMB_DIR}/{frames[0].name}"
        rendered = (folder / f"{preview.FINAL.mixed_stem}.mp4").exists() \
            or (folder / f"{preview.FINAL.stem}.mp4").exists()
        out.append({
            "job_id": folder.name,
            "title": _title(doc),
            "brand": doc.get("brand") or "",
            "format": doc.get("format") or "",
            "trend_pack": doc.get("trend_pack") or "",
            "ratio": doc.get("ratio") or "9:16",
            "seconds": round(seconds, 1),
            "beats": len(beats),
            "lines": sum(1 for b in beats if b.get("say")),
            "thumb_url": thumb,
            "rendered": rendered,
            "updated": doc_path.stat().st_mtime,
        })
    out.sort(key=lambda j: j["updated"], reverse=True)
    return out[:max(1, int(limit))]
