"""The brand lane's HTTP surface — Phase 5's half of the light table and loupe.

Thin, like every other router here: it translates `brand.job` exceptions into
status codes and does no work of its own. The lane keeps its own package and
shares nothing with Studio's services, so the only imports below are `brand.*`,
plus `progress_service`, which is generic infrastructure rather than a Studio
concern — a render that reports a real frame count through the same registry the
Studio bars already poll is the whole reason that registry is not per-pipeline.

One shape worth noting: almost every mutating endpoint answers with the **whole
job state** rather than with what it changed. An edit moves a beat's copy, which
moves its layout, which can move the lint report and the total duration, and a
UI patching its own model from a delta would drift from the document within a
few edits. The state is a few kilobytes and the render is the expensive thing.
"""
import uuid
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from config import ASSETS_DIR

from brand import author
from brand import extract
from brand import formats as formats_mod
from brand import job as job_mod
from brand import kit as kit_mod
from brand import library as library_mod
from brand import lint
from brand import mark as mark_mod
from brand import overlay as overlay_mod
from brand import packs as packs_mod
from brand import voice as voice_mod
from services import progress_service

router = APIRouter()


# ── Requests ────────────────────────────────────────────────────────────────

class CastRequest(BaseModel):
    # The cast sheet, verbatim. Not modelled field by field on purpose: `copy` is
    # role → blocks → whatever slots a template reads, and pinning that shape in
    # pydantic would make adding a template a two-file change. `cast()` already
    # validates it and answers with notes, which is a better error than a 422.
    sheet: dict


class EditRequest(BaseModel):
    # The same keys `critique.apply` accepts from a model — beat, copy, template,
    # bg, assets, transition_out, seconds, drop. One vocabulary, one enforcement
    # point, whether the caller is a model, the loupe, or an asset dropped on a
    # beat from the workspace rail.
    edits: list[dict]


class TagRequest(BaseModel):
    """Draw a box on a clip and give the region a name.

    The box is in **fractions of the frame**, never pixels, because the caller is
    looking at a scaled-down still and the clip is decoded at three different
    sizes downstream. `kind` is the only thing a tagger has to decide that the
    pixels cannot answer: a surface gets a homography and a subject gets a
    similarity, and picking the wrong one shears the mark off a face.
    """

    target: str
    box: list[float]
    kind: str = "surface"
    finish: str | None = None
    start: int = 0
    frames: int = mark_mod.TRACK_FRAMES


class MarkStillRequest(BaseModel):
    # The draft mark, or None for the beat without one. Not applied — see
    # `Job.mark_still`.
    mark: dict | None = None
    # The drafted backdrop, when the loupe is drafting one. A mark is stuck to a
    # region of the beat's own footage, so previewing one against a plate that is
    # still being chosen means previewing both.
    bg: str | None = None
    at: float = 0.9
    divisor: int = 2


class LockRequest(BaseModel):
    beat: str
    locked: bool = True


class ExportRequest(BaseModel):
    # The ratios to render, each from the same document into its own folder.
    ratios: list[str]
    crf: int | None = None
    preset: str | None = None


class RenderRequest(BaseModel):
    # None keeps `preview.FINAL`'s numbers. Spelling them out here would be a
    # second place they live, and the one that drifts.
    crf: int | None = None
    preset: str | None = None


class PreviewRequest(BaseModel):
    # Which preview profile, from `vocabulary().preview_profiles`. Not the crf
    # and the size separately: those only make sense together, which is what a
    # profile is.
    profile: str = "preview"


class BriefRequest(BaseModel):
    topic: str
    # Empty means "you choose": the model picks a structure as well as writing
    # the copy, and answers with which one and why. Still one model call — the
    # format is the brief with one more thing left open, not a new decision — and
    # it arrives as a *suggestion* the picker shows preselected, because a
    # structure is the most consequential thing about a video and the cheapest
    # thing for a person to overrule.
    format: str = ""
    brand: str = ""
    ratio: str = "9:16"
    seconds: float = 20.0
    # The trend whose text cadence the copy is written in. Its cuts, moves and
    # bed are the caster's business, not the model's — they reach the video
    # through `sheet["trend_pack"]`, which `write_brief` sets from this.
    trend_pack: str = ""
    # Ask for a spoken line per block as well as the on-screen copy (Phase 12).
    narrate: bool = False
    # Home only: the reply may instead be an overlay — an image stuck to
    # something in one of the kit's clips (`overlay.py`). `attached` is the clip
    # the person attached in the composer for this request, if any.
    overlay: bool = False
    attached: str = ""


class OverlayCreateRequest(BaseModel):
    brand: str
    clip: str = ""
    image: str = ""
    object: str = ""
    placement: str = "on"
    prompt: str = ""


class OverlayTrackRequest(BaseModel):
    # Fractions of the frame, drawn on the still whose index came back in
    # `X-Frame` — that index, not the slider's, is `start`.
    box: list[float]
    start: int = 0
    kind: str = "surface"
    # "Track it anyway": below the lane's feature floor but above what the
    # tracker can hold at all. Only ever sent by a person who read the refusal.
    force: bool = False


class SaveFormatRequest(BaseModel):
    """Save this video's structure as a format. See `Job.save_format`."""

    slug: str
    label: str = ""
    description: str = ""
    # A format already on disk is never replaced by accident: the shipped
    # structures live in the same folder as anything an operator saves, and
    # "save as" is one keystroke from replacing the workhorse.
    overwrite: bool = False
    # Derive and return, write nothing. The panel's preview and the save go down
    # one derivation path so the panel cannot describe a different format from
    # the one that lands on disk.
    dry_run: bool = False


class ReadRequest(BaseModel):
    # The operator's optional steer — "it is a countdown; the last beat is the
    # product". A hint about what to look for, never a way to widen what a reply
    # may contain: the filter is the same whatever this says.
    guidance: str = ""


class DeriveRequest(BaseModel):
    """A read reference as a format. See `extract.Reference.derive`."""

    slug: str
    label: str = ""
    description: str = ""
    # The operator's labels, one per measured beat. None derives from the labels
    # stored with the reference — measured defaults, or the model's last read.
    # Either way they go through `extract.filter_labels`, the same door a model's
    # reply comes through.
    labels: dict | None = None
    overwrite: bool = False
    dry_run: bool = False


class KitCreateRequest(BaseModel):
    name: str
    slug: str = ""


class KitPatchRequest(BaseModel):
    # The `brand.json` fields a page may set. `None` means "not in this patch";
    # an empty string or list clears the field.
    name: str | None = None
    tone: list[str] | None = None
    do_not: list[str] | None = None
    accent: str | None = None
    voice: str | None = None
    rights_confirmed: bool | None = None


class MoveRequest(BaseModel):
    role: str


class RestyleRequest(BaseModel):
    """Which trend pack to dress the video in. Empty means none: the format's own."""
    pack: str = ""


class GalleryRequest(BaseModel):
    # How many candidates. The first is always the document you already have, so
    # four means three alternatives beside the incumbent.
    count: int = 4
    # Which axes may vary (Phase 14): trend, templates, plates, voice, structure.
    # None is the default pair, trend + templates. An unknown name is refused.
    axes: list[str] | None = None
    # A preset instead of a list: "subtle" (plates) or "strong" (trend +
    # templates). Wins over `axes` when both are sent.
    mode: str | None = None
    # A candidate key to vary from, which then sits second in the line-up.
    base: str | None = None


class DocumentRequest(BaseModel):
    # Whole-video settings, deliberately not in the beat edit vocabulary: a model
    # changing the aspect ratio of a video it was asked to improve the copy of is
    # not a revision. Only a person sets these.
    ratio: str | None = None
    accent: str | None = None
    captions: dict | None = None
    # Which Orpheus voice reads the lines (Phase 12). Changing it makes every
    # line unvoiced in the new voice until Voice is pressed again — the cache is
    # keyed by voice, so switching back is free.
    voice: str | None = None


# ── Setup surfaces ──────────────────────────────────────────────────────────

@router.get("/vocabulary")
def vocabulary():
    """Every closed list the editor offers a choice from, plus whether AI is on.

    `ai` gates the two model buttons. It is a fact about the environment (a Groq
    key in `.env`), not a feature flag — every other thing in this lane works
    without one, and a button that only ever errors is worse than no button.
    """
    return {**job_mod.vocabulary(), "ai": author.available()}


@router.get("/kits")
def list_kits():
    """Client kits on disk. Does not decode images, so it stays instant."""
    return {"kits": kit_mod.list_kits()}


@router.get("/kits/{slug}")
def get_kit(slug: str):
    """One kit with its assets measured — the setup report, not the video's.

    `check_kit` rather than `check_timeline`: everything here is a question about
    the client's folder. The one kit fault that makes a *video* undeliverable —
    the missing rights affirmation — is pulled into the timeline report too, and
    deliberately appears in both places.
    """
    try:
        kit = kit_mod.load(slug)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    assets = []
    for asset in sorted(kit.assets.values(), key=lambda a: (a.role, a.id)):
        try:
            url = f"/assets/{asset.path.relative_to(ASSETS_DIR).as_posix()}"
        except ValueError:
            url = None
        assets.append({
            "id": asset.id,
            "role": asset.role,
            "kind": asset.kind,
            "url": url,
            "usable": asset.usable,
            "problems": asset.problems,
            "size": [asset.record.width, asset.record.height] if asset.record else None,
            # Zero for a still. A clip's length is what decides whether it can
            # cover the beat it is dropped on, so the picker that offers it has
            # to be able to say so.
            "seconds": round(asset.duration, 2) if asset.kind == "video" else 0,
            # A clip's frame rate and frame count, for the tagger's scrubber. A
            # tag is recorded against a frame index, so the scrubber moves in
            # frames rather than seconds and never asks for one that is not there.
            **({"fps": round(asset.info.fps, 3),
                "frames": max(1, int(round(asset.duration * asset.info.fps)))}
               if asset.kind == "video" and asset.info is not None and asset.info.fps else {}),
        })
    return {
        **kit.summary(),
        "assets_detail": assets,
        # The setup report as a checklist a person reads (Phase 13). Built from
        # the same measurements as `issues`, never from anything new.
        "health": kit_mod.health(kit),
        "notes": kit.notes,
        "issues": [{"element": i.element, "kind": i.kind,
                    "message": i.message, "severity": i.severity}
                   for i in lint.check_kit(kit)],
    }


# ── Kit setup (Phase 13) ────────────────────────────────────────────────────
# A kit is still a folder; these are the file-manager moves a page needs. Every
# one answers with the kit as `get_kit` describes it, so the Brands page never
# patches its own copy of what the folder holds.

def _kit_error(exc: Exception) -> HTTPException:
    if isinstance(exc, FileNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    return HTTPException(status_code=400, detail=str(exc))


@router.post("/kits")
def create_kit(req: KitCreateRequest):
    try:
        kit = kit_mod.create(req.name, req.slug)
    except (kit_mod.KitError, FileNotFoundError) as exc:
        raise _kit_error(exc)
    return get_kit(kit.slug)


@router.patch("/kits/{slug}")
def patch_kit(slug: str, req: KitPatchRequest):
    patch = {k: v for k, v in req.model_dump().items() if v is not None}
    try:
        kit_mod.update_manifest(slug, patch)
    except (kit_mod.KitError, FileNotFoundError) as exc:
        raise _kit_error(exc)
    return get_kit(slug)


@router.post("/kits/{slug}/assets")
def upload_assets(slug: str, files: list[UploadFile] = File(...), role: str = Form("")):
    """Add files to a kit. Each is sorted into a role, measured, and reported on.

    One bad file does not fail the batch: a person who dropped twelve files and
    got one error back for a `.psd` should find the other eleven in the kit.
    """
    added, refused = [], []
    for upload in files:
        name = Path(upload.filename or "upload").name
        data = upload.file.read(kit_mod.MAX_VIDEO_BYTES + 1)
        try:
            asset = kit_mod.add_asset(slug, name, data, role=role)
        except FileNotFoundError as exc:
            raise _kit_error(exc)
        except kit_mod.KitError as exc:
            refused.append({"file": name, "reason": str(exc)})
            continue
        added.append({"file": name, "id": asset.id, "role": asset.role,
                      "kind": asset.kind, "usable": asset.usable, "problems": asset.problems})
    return {"added": added, "refused": refused, "kit": get_kit(slug)}


@router.post("/kits/{slug}/assets/{asset_id}/move")
def move_asset(slug: str, asset_id: str, req: MoveRequest):
    try:
        kit_mod.move_asset(slug, asset_id, req.role)
    except (kit_mod.KitError, FileNotFoundError) as exc:
        raise _kit_error(exc)
    return get_kit(slug)


@router.delete("/kits/{slug}/assets/{asset_id}")
def remove_asset(slug: str, asset_id: str):
    try:
        note = kit_mod.remove_asset(slug, asset_id)
    except (kit_mod.KitError, FileNotFoundError) as exc:
        raise _kit_error(exc)
    return {"note": note, "kit": get_kit(slug)}


@router.get("/voices")
def list_voices():
    """The voices a line may be read in, with a sample URL for each one already made."""
    out = []
    for voice in job_mod.vocabulary()["voices"]:
        path = voice_mod.sample_path(voice)
        out.append({"id": voice,
                    "sample_url": f"/outputs/{path.parent.name}/{path.name}" if path.exists() else None})
    return {"voices": out}


@router.post("/voices/{voice}/sample")
def voice_sample(voice: str):
    """Make (once) and return one voice's sample. One Orpheus call per voice, ever."""
    try:
        path = voice_mod.sample(voice)
    except voice_mod.VoiceError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"id": voice, "sample_url": f"/outputs/{path.parent.name}/{path.name}"}


@router.get("/jobs")
def list_jobs(limit: int = 60):
    """Every brand video on disk, newest edit first. JSON only, no rendering.

    Overlays are listed beside timeline jobs with `kind: "overlay"`: to the
    person they are videos like any other, and a second list would be a second
    place to look for something they made.
    """
    jobs = [{"kind": "timeline", **j} for j in job_mod.list_jobs(limit)]
    jobs += overlay_mod.list_overlays(limit)
    jobs.sort(key=lambda j: float(j.get("updated") or 0), reverse=True)
    return {"jobs": jobs[:limit]}


@router.get("/kits/{slug}/clips/{asset_id}/targets")
def list_targets(slug: str, asset_id: str):
    """Every region tagged on one clip, with the verdict each one was given.

    Read straight from the sidecar rather than re-tracked: tagging is when the
    tracking happens, and a picker that re-ran a ninety-frame track to draw a
    dropdown would be unusable on a kit with five clips in it.
    """
    clip_path = _clip_path(slug, asset_id)
    return {"clip": asset_id,
            "targets": [mark_mod.describe(t) for t in mark_mod.targets(clip_path)]}


@router.get("/kits/{slug}/clips/{asset_id}/frame.jpg")
def clip_frame(slug: str, asset_id: str, frame: int = 0):
    """One frame of a kit clip, for the tagger to draw a box on.

    The frame the decoder actually drew comes back in `X-Frame`, and the tagger
    tags *that* index rather than the one it asked for — see `mark.still`.
    """
    clip_path = _clip_path(slug, asset_id)
    try:
        image, shown = mark_mod.still(clip_path, frame)
    except Exception as exc:                       # a clip that will not decode
        raise HTTPException(status_code=400, detail=f"{type(exc).__name__}: {exc}")
    return Response(content=_jpeg(image), media_type="image/jpeg",
                    headers={"X-Frame": str(shown), "Cache-Control": "no-store"})


@router.get("/kits/{slug}/clips/{asset_id}/targets/{target_id}/track.jpg")
def target_track(slug: str, asset_id: str, target_id: str):
    """A strip of frames with the solved quad drawn on each. Does it stick?

    Not cached: the quads come from the track cache, so this is six decodes, and
    a picture cached under the target's name would be served back after a re-tag
    moved the box — the stale-from-outside failure `Job._mark_tags` exists for.
    """
    clip_path = _clip_path(slug, asset_id)
    target = mark_mod.find(clip_path, target_id)
    if target is None:
        raise HTTPException(status_code=404, detail=f"no target {target_id!r} on {asset_id!r}")
    try:
        image = mark_mod.track_strip(clip_path, target)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"{type(exc).__name__}: {exc}")
    return Response(content=_jpeg(image), media_type="image/jpeg",
                    headers={"Cache-Control": "no-store"})


@router.post("/kits/{slug}/clips/{asset_id}/targets")
def tag_target(slug: str, asset_id: str, req: TagRequest):
    """Tag a region and run the trackability gate over it.

    **The expensive call, and the only one.** It decodes frames, tracks them and
    writes both halves — the tag with its verdict beside the clip, the quads into
    the cache — so every later request is a file read.

    A rejected target answers 200 with the reason in it, not a 4xx. The tag was
    made, it is on disk, and the reason is a thing to act on ("enlarge the box")
    rather than a thing that failed; an error status would invite a UI to discard
    the one piece of information the tagger needs.
    """
    clip_path = _clip_path(slug, asset_id)
    if len(req.box) != 4:
        raise HTTPException(status_code=400,
                            detail="box must be [left, top, right, bottom] in fractions of the frame")
    try:
        target = mark_mod.tag(clip_path, tuple(req.box), target_id=req.target,
                              kind=req.kind, finish=req.finish,
                              start=req.start, frames=req.frames)
    except mark_mod.MarkError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:                       # a clip that will not decode
        raise HTTPException(status_code=400, detail=f"{type(exc).__name__}: {exc}")
    return {"clip": asset_id, "target": mark_mod.describe(target)}


@router.delete("/kits/{slug}/clips/{asset_id}/targets/{target_id}")
def delete_target(slug: str, asset_id: str, target_id: str):
    """Forget a tag and its cached track."""
    clip_path = _clip_path(slug, asset_id)
    return {"removed": mark_mod.remove(clip_path, target_id)}


@router.get("/formats")
def list_formats():
    """The structures a brief can be cast into, with the copy each role takes."""
    return {"formats": [f.summary() for f in formats_mod.list_formats()]}


@router.get("/packs")
def list_packs():
    """The trend packs installed, each as its skin in words plus the two flags."""
    return {"packs": packs_mod.catalog()}


# ── The library (Phase 16) ──────────────────────────────────────────────────
# Every format and pack as a card with a strip of stills and, on hover, a clip:
# cast against the sample brand, rendered once, kept until the file changes.

@router.get("/library/{kind}")
def library_cards(kind: str):
    """`formats` or `packs`, each as a card. Stills are made on the first listing."""
    if kind == "formats":
        return {"formats": library_mod.formats()}
    if kind == "packs":
        return {"packs": library_mod.packs()}
    raise HTTPException(status_code=404, detail=f"no library {kind!r} (have: formats, packs)")


@router.get("/library/{kind}/{slug}/clip.mp4")
def library_clip(kind: str, slug: str):
    """One card, moving. Rendered on the first ask and kept; a 302 so it can scrub."""
    try:
        url = library_mod.clip_url(kind, slug)
    except library_mod.LibraryError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return RedirectResponse(url=url, status_code=302)


# ── References (Phase 8) ────────────────────────────────────────────────────
# A reel in, a draft format out. Four endpoints because there are four moments:
# the upload is measured once, the frames are read (optionally, by a model), the
# labels are tidied with a live preview, and the format is saved. Only the last
# writes into the library, and it goes through `formats.save`'s overwrite
# refusal like every other save.

@router.post("/references")
def upload_reference(file: UploadFile = File(...)):
    """Measure an uploaded reel. The file itself is deleted once it is measured.

    Spooled to a folder of our own rather than a system temp file so a failed
    measure cannot leave somebody else's footage behind somewhere nobody looks;
    `extract.ingest(consume=True)` removes it on success and on failure alike.
    """
    incoming = extract.REFERENCES_DIR / "_incoming"
    incoming.mkdir(parents=True, exist_ok=True)
    suffix = Path(file.filename or "reel").suffix.lower()[:8] or ".mp4"
    path = incoming / f"{uuid.uuid4().hex}{suffix}"
    size = 0
    try:
        with path.open("wb") as out:
            while chunk := file.file.read(1 << 20):
                size += len(chunk)
                if size > extract.MAX_UPLOAD_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail=f"over {extract.MAX_UPLOAD_BYTES // (1 << 20)}MB — a reference "
                               f"is a short, not a whole video")
                out.write(chunk)
    except HTTPException:
        path.unlink(missing_ok=True)
        raise
    try:
        ref = extract.ingest(path, name=Path(file.filename or "reel").name, consume=True)
    except extract.ExtractError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return _reference_state(ref)


@router.get("/references")
def list_references(limit: int = 24):
    """Reels measured before, newest first. Only their measurements: the files are gone."""
    return {"references": extract.list_references(limit)}


@router.get("/references/{ref_id}")
def get_reference(ref_id: str):
    return _reference_state(_reference(ref_id))


@router.post("/references/{ref_id}/read")
def read_reference(ref_id: str, req: ReadRequest):
    """Ask the vision model to label the measured beats. Replaces the labels.

    Proposes, like the other two model calls: the labels fill the panel's table
    and nothing is derived or saved until the operator says so.
    """
    ref = _reference(ref_id)
    try:
        ref.read(req.guidance)
    except author.AuthorError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return _reference_state(ref)


@router.post("/references/{ref_id}/derive")
def derive_reference(ref_id: str, req: DeriveRequest):
    """The draft format — and, unless `dry_run`, the file in the library.

    One endpoint with a flag rather than a preview and a save, for the reason
    `save_format` gives: a preview down a second path is a preview of something
    other than what saving writes.
    """
    ref = _reference(ref_id)
    try:
        return ref.derive(req.slug, labels=req.labels, label=req.label,
                          description=req.description, overwrite=req.overwrite,
                          dry_run=req.dry_run)
    except formats_mod.FormatError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# ── The job ─────────────────────────────────────────────────────────────────

@router.post("/cast")
def cast(req: CastRequest):
    """A cast sheet becomes a job: a document, its notes, and a contact sheet."""
    try:
        job = job_mod.create(req.sheet)
    except job_mod.JobError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return _state(job)


@router.get("/jobs/{job_id}")
def get_job(job_id: str, lint_only: bool = False):
    """The whole state. `lint_only=true` skips every check that costs a frame."""
    return _state(_job(job_id), render_frames=not lint_only)


@router.post("/jobs/{job_id}/edit")
def edit_job(job_id: str, req: EditRequest):
    """Apply beat edits. Refusals come back by name and change nothing."""
    job = _job(job_id)
    try:
        return job.edit(req.edits)
    except job_mod.JobError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/jobs/{job_id}/lock")
def lock_beat(job_id: str, req: LockRequest):
    job = _job(job_id)
    try:
        return job.set_lock(req.beat, req.locked)
    except job_mod.JobError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/author/brief")
def author_brief(req: BriefRequest):
    """A sentence becomes a draft cast sheet for the operator to edit.

    Deliberately not a cast: it answers with the sheet, the brief form fills
    itself in from it, and the person changes the half they disagree with. A
    button that went from a sentence to a rendered timeline would put them back
    outside the machine, which is the thing this lane is built to avoid.
    """
    fmt, choices = None, None
    if req.format:
        try:
            fmt = formats_mod.load(req.format)
        except formats_mod.FormatError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    else:
        choices = formats_mod.list_formats()
        if not choices:
            raise HTTPException(status_code=400, detail="no formats on disk to choose from")

    kit = None
    if req.brand:
        try:
            kit = kit_mod.load(req.brand)
        except FileNotFoundError:
            kit = None      # a brief without a kit is fine; tone is just absent

    pack = None
    if req.trend_pack:
        try:
            pack = packs_mod.load(req.trend_pack)
        except packs_mod.PackError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    try:
        sheet, notes = author.write_brief(req.topic, fmt, kit=kit, formats=choices,
                                          seconds=req.seconds, ratio=req.ratio, pack=pack,
                                          narrate=req.narrate, overlay=req.overlay,
                                          attached=req.attached)
    except author.AuthorError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if "overlay" in sheet:
        # Names only; the page that opens next is where the box is drawn.
        return {"overlay": sheet["overlay"], "brand": sheet.get("brand", ""),
                "notes": [str(n) for n in notes]}
    # `suggested` is separate from the notes rather than parsed back out of them:
    # the form preselects the format and shows the reason next to the picker, and
    # a UI reading that out of a prose line is a UI that breaks when the wording
    # changes.
    suggested = next((str(n) for n in notes if n.where == "suggested format"), "")
    return {"sheet": sheet, "notes": [str(n) for n in notes],
            "chose_format": bool(choices), "suggested": suggested}


@router.post("/jobs/{job_id}/critique")
def critique_job(job_id: str):
    """Ask the model to review the document. Proposes; applies nothing.

    The operator accepts what they want through the ordinary edit endpoint, so an
    accepted critique takes the same path as a hand edit — including the refusal
    on a locked beat.
    """
    job = _job(job_id)
    try:
        return job.critique()
    except author.AuthorError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except job_mod.JobError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/jobs/{job_id}/contact_sheet.png")
def contact_sheet(job_id: str):
    """The six keyframes the critique describes — what a person reviews.

    The same frames, on purpose: a contact sheet that does not match what the
    model was shown makes every disagreement about the critique unresolvable.
    """
    job = _job(job_id)
    import io

    from brand import critique as critique_mod

    sheet = critique_mod.contact_sheet(job.timeline())
    buf = io.BytesIO()
    sheet.save(buf, format="PNG")
    return Response(content=buf.getvalue(), media_type="image/png",
                    headers={"Cache-Control": "no-store"})


@router.post("/jobs/{job_id}/document")
def set_document(job_id: str, req: DocumentRequest):
    """Change the ratio, the accent or the caption band after casting."""
    job = _job(job_id)
    patch = {k: v for k, v in req.model_dump().items() if v is not None}
    try:
        return job.set_document(patch)
    except job_mod.JobError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/jobs/{job_id}/save_format")
def save_job_format(job_id: str, req: SaveFormatRequest):
    """Save this video's structure as a format every other client can be cast into.

    BRANDS.md's flywheel and Tier 1 of the escalation ladder: hand-built creative
    becomes library inventory without an engineer. Nothing about *this* video
    travels — no copy, no assets, no ratio, no marks — and the response says so
    line by line, because what did not travel is the interesting half.

    `dry_run` derives the same format and writes nothing, which is what the panel
    shows before anybody commits. **One endpoint rather than two**, so a preview
    cannot describe a different derivation from the one saving performs.

    Answers with the derivation rather than with the whole job state, and this is
    the one mutating call in the lane that does: the document is untouched, so
    there is no state to have moved.
    """
    job = _job(job_id)
    try:
        return job.save_format(req.slug, label=req.label, description=req.description,
                               overwrite=req.overwrite, dry_run=req.dry_run)
    except job_mod.JobError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/jobs/{job_id}/reroll")
def reroll_job(job_id: str):
    """Re-cast the unlocked beats. Locked ones come back untouched."""
    job = _job(job_id)
    try:
        return job.reroll()
    except job_mod.JobError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/jobs/{job_id}/restyle")
def restyle_job(job_id: str, req: RestyleRequest):
    """Dress the video in another trend pack. A reroll that holds the variant."""
    job = _job(job_id)
    try:
        return job.restyle(req.pack)
    except job_mod.JobError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/jobs/{job_id}/gallery")
def job_gallery(job_id: str, req: GalleryRequest):
    """Several finished candidates to choose between. **Applies none of them.**

    The reroll, N-up: every candidate is the same `cast(variant=, keep=)` call
    the reroll makes, so locked beats are identical across all of them and the
    comparison is about the parts nobody pinned. Candidate 0 is the document you
    already have, so choosing means comparing rather than leaving.

    Since Phase 14 each candidate is a direction on the axes asked for (`axes`,
    or a `mode` preset around a `base` candidate), no two are the same video,
    and the answer says per axis whether it could vary and why not. An unknown
    axis or preset is a 400 naming it.

    A POST because it writes the candidates to disk under `gallery/`, not because
    it changes the video — `timeline.json` is untouched until `adopt`.
    """
    job = _job(job_id)
    try:
        return job.gallery(req.count, axes=req.axes, mode=req.mode, base=req.base)
    except job_mod.JobError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/jobs/{job_id}/gallery/{key}/clip.mp4")
def gallery_clip(job_id: str, key: str, profile: str = "preview"):
    """One candidate, moving. Rendered on the first ask and kept.

    On demand rather than with the contact sheets: four candidates cast in 0.7s
    and their contact sheets in 1.3s, while four preview renders cost 15.8s. A
    generate that took twenty seconds is a generate nobody presses twice.

    A 302 to the file for the same reason a beat clip is: the browser then does
    range requests, and a `<video>` with no ranges cannot scrub.
    """
    job = _job(job_id)
    try:
        job.gallery_clip(key, profile=profile)
    except job_mod.JobError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return RedirectResponse(url=job.gallery_clip_url(key, profile=profile),
                            status_code=302)


@router.post("/jobs/{job_id}/gallery/{key}/adopt")
def adopt_candidate(job_id: str, key: str):
    """Take one candidate as the document. The gallery's only apply.

    Everything downstream — the light table, the loupe, every refusal — is
    unchanged by this, which is the whole point of the workspace being a layer in
    front of the editor rather than a replacement for it.
    """
    job = _job(job_id)
    try:
        return job.adopt(key)
    except job_mod.JobError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/jobs/{job_id}/beats/{beat_id}/still.png")
def beat_still(job_id: str, beat_id: str, at: float = 0.9, divisor: int = 2):
    """One frame of one beat, streamed rather than written.

    A scrub is dozens of these and none of them is an artifact — writing each one
    into the job folder would fill it with frames nobody asked to keep. The
    thumbnails are the opposite case and do land on disk, because the light table
    asks for the same twelve pictures on every load.
    """
    job = _job(job_id)
    try:
        img = job.still(beat_id, at=at, divisor=divisor)
    except job_mod.JobError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    import io

    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG")
    return Response(content=buf.getvalue(), media_type="image/png",
                    headers={"Cache-Control": "no-store"})


@router.post("/jobs/{job_id}/beats/{beat_id}/mark_still.png")
def beat_mark_still(job_id: str, beat_id: str, req: MarkStillRequest):
    """One frame with a draft mark on it, applied to nothing.

    A POST because the draft is a body rather than an identifier, and streamed
    for the same reason `still.png` is: a drift correction is dozens of these and
    none of them is an artifact. `mark: null` renders the beat without one, which
    is the "before" half of the comparison.
    """
    job = _job(job_id)
    try:
        img = job.mark_still(beat_id, req.mark, bg=req.bg, at=req.at, divisor=req.divisor)
    except job_mod.JobError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    import io

    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG")
    return Response(content=buf.getvalue(), media_type="image/png",
                    headers={"Cache-Control": "no-store"})


@router.get("/jobs/{job_id}/beats/{beat_id}/clip.mp4")
def beat_clip(job_id: str, beat_id: str, profile: str = "preview"):
    """One beat, moving. Cached on disk, so this answers with a redirect.

    Unlike `still.png`, which is streamed because a scrub is dozens of frames
    nobody wants kept, a beat clip is the *same* few seconds every time the loupe
    opens and is worth writing down. Answering with a 302 to the static file
    means the browser then handles range requests and seeking, which a streamed
    body would not support — a `<video>` element with no ranges cannot scrub.
    """
    job = _job(job_id)
    try:
        job.beat_clip(beat_id, profile=profile)
    except job_mod.JobError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return RedirectResponse(url=job.clip_url(beat_id, profile=profile), status_code=302)


@router.get("/jobs/{job_id}/beats/{beat_id}/options")
def beat_options(job_id: str, beat_id: str, kind: str = "transition",
                 profile: str = "option"):
    """Every candidate for one choice on this beat, each as a clip.

    A GET because it changes nothing: the tiles render from private copies of
    the document and picking one goes through the ordinary edit endpoint. That
    is the same single apply path an accepted critique takes, so the locked-beat
    refusal cannot differ between them.
    """
    job = _job(job_id)
    try:
        return {"kind": kind, "beat": beat_id,
                "options": job.options(beat_id, kind, profile=profile)}
    except job_mod.JobError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/jobs/{job_id}/preview")
def preview_job(job_id: str, req: PreviewRequest):
    """The whole video, small and fast. Cannot touch the final render's files.

    Reports through the same progress registry a render does, under its own
    stage name so a UI can tell a two-second preview from a ninety-second
    render.
    """
    job = _job(job_id)

    def on_progress(stage: str, pct: float, message: str) -> None:
        progress_service.report(job_id, stage, pct, message)

    try:
        result = job.preview(profile=req.profile, on_progress=on_progress)
    except (job_mod.JobError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        progress_service.clear(job_id)
    return result


class VoiceRequest(BaseModel):
    # Fit each unlocked beat to its line once voiced. Off is for somebody who
    # wants to hear the lines before letting them move anything.
    fit: bool = True


@router.post("/jobs/{job_id}/voice")
def voice_job(job_id: str, req: VoiceRequest):
    """Voice the lines not on disk yet, then fit the beats to them.

    The only endpoint in this lane besides the AI ones that calls out: one
    Orpheus request per new line. Cached lines cost nothing, so it is safe to
    press after every edit.
    """
    job = _job(job_id)

    def on_progress(pct: float, message: str) -> None:
        progress_service.report(job_id, "voice", pct, message)

    try:
        return job.voice(fit=req.fit, on_progress=on_progress)
    except job_mod.JobError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        progress_service.clear(job_id)


@router.post("/jobs/{job_id}/render")
def render_job(job_id: str, req: RenderRequest):
    """Render the document. Synchronous, like every other step in this app.

    Progress is a real percentage rather than an estimate: the frame count is
    known exactly before the first frame is drawn, which is the one place this
    codebase can report honestly where the Studio stages have to guess.
    """
    job = _job(job_id)

    def on_progress(stage: str, pct: float, message: str) -> None:
        progress_service.report(job_id, stage, pct, message)

    try:
        result = job.render(on_progress=on_progress, crf=req.crf, preset=req.preset)
    except (job_mod.JobError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        progress_service.clear(job_id)

    # `final_url` is `url` under its old name. The light table and the render
    # panel read one key each and renaming the older one is a frontend change
    # for no gain, so both ship.
    return {**result, "final_url": result["url"]}


@router.get("/jobs/{job_id}/exports")
def export_plan(job_id: str):
    """Every ratio this document can be exported at: poster, report, and any current file."""
    job = _job(job_id)
    try:
        return job.export_plan()
    except job_mod.JobError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/jobs/{job_id}/exports")
def export_job(job_id: str, req: ExportRequest):
    """Render the same document at each ratio asked for. The video's own ratio is untouched."""
    job = _job(job_id)

    def on_progress(stage: str, pct: float, message: str) -> None:
        progress_service.report(job_id, stage, pct, message)

    try:
        return job.export(req.ratios, on_progress=on_progress, crf=req.crf, preset=req.preset)
    except job_mod.JobError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        progress_service.clear(job_id)


# ── Overlays: an image stuck to something in the client's own video ──────────
# Not a timeline and not a job: `overlay.py` says why. Same shape as the rest of
# this router — every mutating call answers with the whole overlay state.

def _overlay(overlay_id: str) -> overlay_mod.Overlay:
    try:
        return overlay_mod.load(overlay_id)
    except overlay_mod.OverlayError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/overlays")
def create_overlay(req: OverlayCreateRequest):
    try:
        ov = overlay_mod.create(req.brand, clip=req.clip, image=req.image, object_=req.object,
                                placement=req.placement, prompt=req.prompt)
    except overlay_mod.OverlayError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return overlay_mod.state(ov)


@router.get("/overlays/{overlay_id}")
def get_overlay(overlay_id: str):
    return overlay_mod.state(_overlay(overlay_id))


@router.patch("/overlays/{overlay_id}")
def patch_overlay(overlay_id: str, patch: dict):
    """Clip, image, placement, blend, offset, scale, object. A new clip forgets the box."""
    ov = _overlay(overlay_id)
    try:
        overlay_mod.update(ov, patch)
    except overlay_mod.OverlayError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return overlay_mod.state(ov)


@router.get("/overlays/{overlay_id}/frame.jpg")
def overlay_frame(overlay_id: str, frame: int = 0, mark: bool = True):
    """A frame to draw the box on, or to preview the placement on.

    Decoded by OpenCV, like the track and the render — not `mark.still`'s PyAV —
    so the index in `X-Frame` is the index the tracker counts in. `overlay.py`
    says why that is one decoder.
    """
    ov = _overlay(overlay_id)
    try:
        image, shown = overlay_mod.still(ov, frame, with_mark=mark)
    except overlay_mod.OverlayError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return Response(content=_jpeg(image), media_type="image/jpeg",
                    headers={"X-Frame": str(shown), "Cache-Control": "no-store"})


@router.post("/overlays/{overlay_id}/track")
def track_overlay(overlay_id: str, req: OverlayTrackRequest):
    """Track the box through the whole clip, both ways. The expensive call.

    A box that cannot be tracked answers 200 with the reason in the state, like
    a rejected tag: the reason ("draw it bigger") is the thing to act on.
    """
    ov = _overlay(overlay_id)
    if len(req.box) != 4:
        raise HTTPException(status_code=400,
                            detail="box must be [left, top, right, bottom] in fractions of the frame")

    def on_progress(stage: str, pct: float, message: str) -> None:
        progress_service.report(overlay_id, stage, pct, message)

    try:
        overlay_mod.tag(ov, req.box, req.start, req.kind, force=req.force,
                        on_progress=on_progress)
    except overlay_mod.OverlayError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        progress_service.clear(overlay_id)
    return overlay_mod.state(ov)


@router.delete("/overlays/{overlay_id}/boxes/{index}")
def remove_overlay_box(overlay_id: str, index: int):
    """Forget one shot's box. The image is then not drawn in that shot."""
    ov = _overlay(overlay_id)
    try:
        overlay_mod.remove_box(ov, index)
    except overlay_mod.OverlayError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return overlay_mod.state(ov)


@router.post("/overlays/{overlay_id}/render")
def render_overlay(overlay_id: str):
    ov = _overlay(overlay_id)

    def on_progress(stage: str, pct: float, message: str) -> None:
        progress_service.report(overlay_id, stage, pct, message)

    try:
        overlay_mod.render(ov, on_progress=on_progress)
    except overlay_mod.OverlayError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        progress_service.clear(overlay_id)
    return overlay_mod.state(ov)


# ── Helpers ─────────────────────────────────────────────────────────────────

def _clip_path(slug: str, asset_id: str):
    """The file behind `brand:<asset_id>` in one kit, or a 404 naming which half failed.

    Resolved through the kit rather than by joining paths, for the reason
    `kit.clip()` exists at all: the id is a filename stem, the role is a folder,
    and only the kit knows which folder this stem is in. It also means a target
    can never be tagged against a path outside the kit.
    """
    try:
        kit = kit_mod.load(slug, analyse=False)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    asset = kit.get(asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail=f"no asset {asset_id!r} in kit {slug!r}")
    if asset.kind != "video":
        raise HTTPException(
            status_code=400,
            detail=f"{asset_id!r} is a still — a mark tracks a region of moving footage")
    return asset.path


def _jpeg(image, quality: int = 86) -> bytes:
    import io

    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, "JPEG", quality=quality)
    return buffer.getvalue()


def _reference(ref_id: str) -> extract.Reference:
    try:
        return extract.load(ref_id)
    except extract.ExtractError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


def _reference_state(ref: extract.Reference) -> dict:
    """The reference, plus the closed lists its label table offers.

    The lists travel with the state rather than living in the panel so the panel
    cannot offer a backdrop pool the filter would refuse — the same argument as
    `vocabulary()` carrying the edit vocabulary.
    """
    return {**ref.state(),
            "choices": {"bg": list(formats_mod.BG_SOURCES), "fg": list(formats_mod.FG_SOURCES),
                        "captions": list(extract.CAPTION_BANDS)},
            "ai": author.available()}


def _job(job_id: str) -> job_mod.Job:
    try:
        return job_mod.load(job_id)
    except job_mod.JobError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


def _state(job: job_mod.Job, *, render_frames: bool = True) -> dict:
    try:
        return job.state(render_frames=render_frames)
    except job_mod.JobError as exc:
        # A document that will not load is a 400 rather than a 500: it is a fact
        # about the document, and the operator is the one who can fix it.
        raise HTTPException(status_code=400, detail=str(exc))
