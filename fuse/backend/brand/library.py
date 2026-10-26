"""The library you can see move: a preview of every format and every trend pack.

Eleven formats and three packs existed for phases before anybody could look at
one. They were names in a `<select>`, and a structure is exactly the thing a
name does not describe: "problem-proof-offer" says nothing about how long the
proof runs or where the product lands. Phase 16 gives each one a card with a
strip of stills and, on hover, the thing playing.

**Every preview is a real cast, not an illustration.** A format is cast from
copy built out of `templates.CATALOG.example` — the same examples the template
gallery renders and the brief form shows as placeholders, so a preview cannot
promise copy no layout was checked against — against the sample brand when
there is one. A pack is the same `problem-proof-offer` brief cast wearing it, so
four pack cards differ only by the pack, which is the only thing a pack is
allowed to change. What plays is what casting produces.

**Rendered once, kept until the file changes.** A preview folder is named by a
hash of everything the picture depends on: the format or pack file's bytes, the
sample kit's assets, and `VERSION`. Edit a format and its old folder is swept on
the next listing; touch nothing and a preview is never rendered twice. Stills
are made when the library is listed (about half a second a card), clips only
when somebody hovers one (a few seconds, once) — the trade this lane keeps
making, pixels when somebody asks to look.

**Nothing here is a document anybody owns.** The casts live in
`outputs/_library/`, belong to no job, and are never adopted: "Use this format"
fills in Home's composer, and the video is cast from the person's own brief.
"""
from __future__ import annotations

import copy as copy_mod
import hashlib
import json
import shutil
from pathlib import Path

from config import OUTPUTS_DIR

from brand import cast as cast_mod
from brand import formats as formats_mod
from brand import kit as kit_mod
from brand import packs as packs_mod
from brand import preview as preview_mod
from brand import templates as templates_mod
from brand import timeline as timeline_mod

LIBRARY_DIR = OUTPUTS_DIR / "_library"

# Bump when the way a preview is built changes, so every cached one is redone.
VERSION = 2

# The format every pack is shown wearing. Its cuts are varied enough (a whip, a
# push, a fade) that each pack visibly re-dresses them.
PACK_FORMAT = "problem-proof-offer"

# How many stills a card's strip shows, spread across the beats.
STRIP = 5
STRIP_DIVISOR = 6            # 180x320 at 9:16: a strip, not a contact sheet
STRIP_AT = 0.9               # late in the beat, like every other still here


class LibraryError(ValueError):
    """A format or pack that does not exist."""


def sample_kit():
    """The kit previews are cast against: the sample brand, else none.

    Only the sample. A client's kit would put one client's footage on a card
    every other client sees; the sample was painted for exactly this. With no
    sample built the previews still work, on palette grounds.
    """
    for slug in kit_mod.names():
        if slug.startswith("_"):
            continue
        try:
            # Found without analysing every kit, then loaded properly: the
            # caster reads `usable`, which is ingest's verdict.
            if getattr(kit_mod.load(slug, analyse=False), "sample", False):
                return kit_mod.load(slug)
        except (FileNotFoundError, ValueError):
            continue
    return None


def _kit_print(kit) -> list:
    """What about the kit a preview's pixels depend on: its files and their times."""
    if kit is None:
        return []
    root = kit_mod.BRANDS_DIR / kit.slug
    return sorted((str(p.relative_to(root)), int(p.stat().st_mtime))
                  for p in root.rglob("*") if p.is_file() and ".trash" not in p.parts)


# ── The briefs a preview is cast from ───────────────────────────────────────

def _example(template_id: str) -> dict:
    spec = templates_mod.spec(template_id) or {}
    return copy_mod.deepcopy(spec.get("example") or {})


def format_sheet(fmt, kit=None) -> dict:
    """A cast sheet that exercises every role of a format once (repeats at their floor).

    Optional roles are included: a card is a picture of the whole structure, and
    the one role a format marks optional is often the one that makes it that
    format. Repeats cycle their candidate templates so a three-proof role shows
    three drawings rather than one twice.
    """
    copy_out: dict = {}
    for role in fmt.roles:
        n = max(role.min, 1)
        blocks = [_example(role.templates[i % len(role.templates)]) for i in range(n)]
        copy_out[role.id] = blocks if n > 1 else blocks[0]
    sheet = {"format": fmt.slug, "ratio": "9:16", "copy": copy_out}
    if kit is not None:
        sheet["brand"] = kit.slug
    return sheet


def pack_sheet(pack_slug: str, kit=None) -> dict:
    sheet = format_sheet(formats_mod.load(PACK_FORMAT), kit)
    sheet["trend_pack"] = pack_slug
    return sheet


# ── Cards ───────────────────────────────────────────────────────────────────

def _source_text(kind: str, slug: str) -> str:
    if kind == "formats":
        path = formats_mod.FORMATS_DIR / f"{slug}.json"
    else:
        path = packs_mod.PACKS_DIR / slug / packs_mod.MANIFEST
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _folder(kind: str, slug: str, kit) -> Path:
    digest = hashlib.sha1(json.dumps(
        [VERSION, kind, slug, _source_text(kind, slug), getattr(kit, "slug", ""), _kit_print(kit)],
        sort_keys=True).encode("utf-8")).hexdigest()[:12]
    return LIBRARY_DIR / kind / slug / digest


def _sweep(folder: Path) -> None:
    """Drop this card's older previews. After the new one is written, never before."""
    for sibling in folder.parent.iterdir():
        if sibling.is_dir() and sibling != folder:
            shutil.rmtree(sibling, ignore_errors=True)


def _url(path: Path) -> str:
    return "/outputs/" + path.relative_to(OUTPUTS_DIR).as_posix()


def _built(kind: str, slug: str, kit) -> tuple[Path, dict]:
    """The preview's folder, with its document and strip on disk. Cast on first ask."""
    folder = _folder(kind, slug, kit)
    doc_path = folder / "timeline.json"
    meta_path = folder / "card.json"
    if doc_path.exists() and meta_path.exists():
        return folder, json.loads(meta_path.read_text(encoding="utf-8"))

    sheet = format_sheet(formats_mod.load(slug), kit) if kind == "formats" else pack_sheet(slug, kit)
    casting = cast_mod.cast(sheet, kit=kit, base_dir=folder)
    folder.mkdir(parents=True, exist_ok=True)
    tl = timeline_mod.from_dict(casting.doc, base_dir=folder)
    try:
        doc = timeline_mod.to_dict(tl)
        canvas = tl.canvas.preview(STRIP_DIVISOR)
        instances = tl.instances(canvas)
        count = len(tl.beats)
        # Every beat when there are no more than the strip holds; otherwise STRIP
        # picks spread from the first beat to the last. Spreading min(STRIP,
        # count) picks over `count` beats rounded two onto one beat and dropped
        # another — a four-beat format showed three (brand_library_demo).
        picks = (list(range(count)) if count <= STRIP
                 else sorted({round(i * (count - 1) / (STRIP - 1)) for i in range(STRIP)}))
        strip = []
        for n, index in enumerate(picks):
            beat = tl.beats[index]
            name = f"{n}.jpg"
            instances[index].frame(beat.duration * STRIP_AT).convert("RGB").save(folder / name, quality=80)
            strip.append({"beat": beat.id, "file": name})
        meta = {
            "seconds": round(tl.duration, 2),
            "beats": count,
            "cuts": [b.transition_out or "cut" for b in tl.beats[:-1]],
            "strip": strip,
            "kit": getattr(kit, "slug", ""),
            "repairs": len(tl.repairs),
        }
    finally:
        tl.release()
    doc_path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    _sweep(folder)
    return folder, meta


def _card(kind: str, slug: str, kit, summary: dict) -> dict:
    try:
        folder, meta = _built(kind, slug, kit)
    except (cast_mod.CastError, formats_mod.FormatError, timeline_mod.TimelineError) as exc:
        # One card that cannot be cast must not take the page down with it.
        return {**summary, "error": str(exc), "strip": [], "clip_url": None}
    clip = folder / f"{preview_mod.get(None).stem}.mp4"
    return {
        **summary,
        "preview": {"seconds": meta["seconds"], "beats": meta["beats"], "cuts": meta["cuts"],
                    "kit": meta["kit"]},
        "strip": [{"beat": s["beat"], "url": _url(folder / s["file"])} for s in meta["strip"]],
        "clip_url": _url(clip) if clip.exists() else None,
    }


def formats() -> list[dict]:
    """Every format as a card: its summary, a strip of stills, a clip if one exists."""
    kit = sample_kit()
    return [_card("formats", f.slug, kit, f.summary())
            for f in formats_mod.list_formats() if not f.slug.startswith("_")]


def packs() -> list[dict]:
    kit = sample_kit()
    return [_card("packs", p.slug, kit, p.summary())
            for p in packs_mod.list_packs() if not p.slug.startswith("_")]


def clip(kind: str, slug: str) -> Path:
    """One card, moving. Rendered on the first ask and kept with its stills."""
    if kind not in ("formats", "packs"):
        raise LibraryError(f"no library {kind!r}")
    names = formats_mod.names() if kind == "formats" else packs_mod.names()
    if slug not in names or slug.startswith("_"):
        raise LibraryError(f"no {kind[:-1]} {slug!r}")
    kit = sample_kit()
    folder, _ = _built(kind, slug, kit)
    p = preview_mod.get(None)
    out = folder / f"{p.stem}.mp4"
    if out.exists():
        return out
    doc = json.loads((folder / "timeline.json").read_text(encoding="utf-8"))
    tl = timeline_mod.from_dict(doc, base_dir=folder)
    try:
        preview_mod.render_preview(tl, folder, profile=p)
    finally:
        tl.release()
    return out


def clip_url(kind: str, slug: str) -> str:
    return _url(clip(kind, slug))
