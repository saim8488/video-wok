"""Trend packs: the skin layer, shipped as content with no code.

BRANDS.md's fourth layer. A **format** owns structure (which beats, in what
order, how the seconds divide) and a **kit** owns the client's material. A pack
owns what is left over: how the video *feels*. The cuts between beats, how the
stills move, where the caption band sits, what plays underneath, and the cadence
the copy is written in. Kachow is a sound, a text cadence and a set of cuts over
an ordinary hook-body-payoff, so most trends are a pack rather than a format.

    backend/assets/packs/<slug>/
        pack.json
        audio/     hook.mp3            (optional — a sound bed)

A **folder** rather than a file, unlike a format and like a kit, and for the
kit's reason: it can hold assets. A pack that is only `pack.json` is a valid
pack.

### What a pack may say, and why that list is short

| Key | Overrides | Why the pack owns it |
|---|---|---|
| `transitions` | the format's cut out of each role | the cut rhythm is the most recognisable part of a trend |
| `motions` | the caster's backdrop-move rotation | a calm trend pushes in, a loud one pans |
| `captions` | the format's caption band | trends put the text in a place |
| `bed` + `duck` | nothing (a format has no audio) | the sound is the trend |
| `copy` | nothing — it is guidance to the brief writer | the text cadence is the other half of a trend |
| `rights_confirmed`, `ip` | nothing — they are checked | see below |

Deliberately **not** here: colour, type, a template, a beat, a duration, a
sprite. Colour is sampled per beat from the client's own assets, and a pack
carrying one would dress every client's video in the same accent — the failure
Phase 9 checks a derived format for, arriving through the skin. Anything that
decides *what appears* belongs to a format or to a template (Tier 2, an
engineer). A sprite is a new drawing primitive, which is exactly Tier 2.

### A pack overrides a format, a sheet overrides a pack

The precedence is by how close the decision sits to the job: the format is
authored once for every client, the pack once per trend, the sheet once per
video. So a caption band on the sheet beats the pack's, which beats the format's.
The exception is a format that **pins** a backdrop move on a role: that is a
structural claim (`hook` always pushes in) and the pack's rotation only covers
roles that left the move open — the same standing `cast._Wardrobe` already gives
a pinned move over its own rotation.

### Where the error/repair line sits

Everything a pack says only affects how the video *feels*, so nothing in a pack
file raises. An unknown transition, an unknown move, a band that does not exist,
a bed file that is missing: each is dropped with a note, by name, and the rest
of the pack applies. The notes are the gate's business —
`brand_pack_demo.check_library()` fails on any — for the same reason
`brand_format_demo` fails a format with a typo'd template: a repair nobody reads
is a typo that ships forever.

### Rights

BRANDS.md § Risks: trending audio is usually licensed for use *inside* a
platform, not burned into an MP4 somebody delivers. So a bed carries its own
affirmation, `rights_confirmed`, default false, and `lint.check_timeline` makes
an unconfirmed pack bed an **error** — the same standing the kit's own rights
affirmation has, because it makes the video undeliverable rather than worse. The
practical answer the risk section names is a pack with no bed at all: deliver
the clean mix, add the trending sound in-app at post time.

`ip: true` marks a trend built on a recognisable character or property. That is
a warning, not an error: it is a question for the client's legal team, and the
lane cannot answer it either way.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from config import ASSETS_DIR
from brand import templates as templates_mod
from brand import transitions as transitions_mod
from brand.formats import Note

PACKS_DIR = ASSETS_DIR / "packs"
MANIFEST = "pack.json"
AUDIO_DIR = "audio"
AUDIO_EXTS = (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac")

# The key a transition map uses for "every cut the format names that this map
# does not list". Without it a pack that wants whips everywhere has to spell out
# all eight source transitions and silently misses the ninth when one is added.
ANY = "*"

# The fewest moves a rotation can have and still do the rotation's job. The
# caster pairs a plate with a move so that a plate coming round again comes back
# framed differently (`cast._Wardrobe.backdrop`); a rotation of one move cannot,
# and two beats on one plate would then render the same frame. So a pack naming
# a single move is refused *as a rotation* and the caster keeps its own.
MIN_MOTIONS = 2

# Guidance lines are prompt text, so they are capped the way every other free
# text that reaches a prompt is — a pack file is content anybody can drop in.
MAX_COPY_LINES = 8
MAX_COPY_CHARS = 160


class PackError(ValueError):
    """A pack that is not there. A pack that is merely wrong only gets notes."""


@dataclass
class Pack:
    """One trend's skin. Holds no copy, no client asset and no structure."""

    slug: str
    root: Path | None = None
    label: str = ""
    description: str = ""
    # Source transition (or `*`) -> the pack's answer, as a rotation. A list so
    # a pack can say "every other cut is a whip" rather than only "every cut".
    transitions: dict[str, list[str]] = field(default_factory=dict)
    motions: list[str] = field(default_factory=list)
    captions: str = ""
    bed: str = ""
    bed_path: Path | None = None
    duck: bool = True
    copy: list[str] = field(default_factory=list)
    rights_confirmed: bool = False
    ip: bool = False
    notes: list[Note] = field(default_factory=list)

    @property
    def bed_ref(self) -> str:
        """How a document names this pack's bed. Namespaced like a kit asset is."""
        return f"pack:{self.bed}" if self.bed else ""

    def restyle(self, cuts: list[str]) -> list[str]:
        """The format's cut out of each beat, re-dressed in this pack.

        Takes the whole sequence rather than one boundary at a time because a
        rotation has to count: `"cut": ["cut", "whip_left"]` means every
        *second* cut the format names becomes a whip, and only something looking
        at the whole list knows which one is second. Each source transition
        keeps its own count, so a format that alternates fades and pushes gets
        each of them rotated on its own schedule.
        """
        seen: dict[str, int] = {}
        out: list[str] = []
        for base in cuts:
            key = base if base in self.transitions else (ANY if ANY in self.transitions else None)
            if key is None:
                out.append(base)
                continue
            options = self.transitions[key]
            index = seen.get(key, 0)
            seen[key] = index + 1
            out.append(options[index % len(options)])
        return out

    def summary(self) -> dict:
        """What a picker shows. The skin in words, and the two flags a person must see."""
        return {
            "id": self.slug,
            "label": self.label or self.slug,
            "description": self.description,
            "transitions": {k: list(v) for k, v in self.transitions.items()},
            "motions": list(self.motions),
            "captions": self.captions,
            "bed": self.bed,
            "duck": self.duck,
            "copy": list(self.copy),
            "rights_confirmed": self.rights_confirmed,
            "ip": self.ip,
            "notes": [str(n) for n in self.notes],
        }


# ── Parsing ─────────────────────────────────────────────────────────────────

def _rotation(value, where: str, notes: list[Note]) -> list[str]:
    items = value if isinstance(value, list) else [value]
    out: list[str] = []
    for item in items:
        name = str(item or "").strip()
        if not transitions_mod.known(name) or not name:
            notes.append(Note(where, f"unknown transition {item!r}, dropped from the rotation"))
            continue
        out.append(name)
    return out


def _transitions(raw, notes: list[Note]) -> dict[str, list[str]]:
    if raw is None:
        return {}
    if isinstance(raw, (str, list)):
        # A bare value is the common case said shortly: "every cut is this".
        raw = {ANY: raw}
    if not isinstance(raw, dict):
        notes.append(Note("transitions", "must be an object mapping a transition to its "
                                         "replacement, ignored"))
        return {}
    out: dict[str, list[str]] = {}
    for key, value in raw.items():
        key = str(key).strip()
        where = f"transitions.{key}"
        if key != ANY and not transitions_mod.known(key):
            notes.append(Note(where, f"{key!r} is not a transition a format can name, dropped"))
            continue
        rotation = _rotation(value, where, notes)
        if not rotation:
            notes.append(Note(where, "nothing usable left in the rotation, so this cut is "
                                     "left as the format has it"))
            continue
        out[key] = rotation
    return out


def _motions(raw, notes: list[Note]) -> list[str]:
    if raw is None:
        return []
    items = raw if isinstance(raw, list) else [raw]
    out: list[str] = []
    for item in items:
        name = str(item or "").strip()
        if name not in templates_mod.BG_MOTIONS:
            notes.append(Note("motions", f"unknown backdrop move {item!r}, dropped"))
            continue
        if name not in out:
            out.append(name)
    if out and len(out) < MIN_MOTIONS:
        notes.append(Note("motions", f"a rotation of {len(out)} move cannot frame a repeated "
                                     f"plate differently, so the caster keeps its own — name at "
                                     f"least {MIN_MOTIONS}"))
        return []
    return out


def _captions(raw, notes: list[Note]) -> str:
    # Imported here: `timeline` imports this module lazily to resolve `pack:`
    # beds, and a top-level import in both directions is a cycle.
    from brand import timeline as timeline_mod

    band = str(raw or "").strip()
    if band and band not in timeline_mod.CAPTION_BANDS:
        notes.append(Note("captions", f"unknown caption band {band!r}, left to the format"))
        return ""
    return band


def _bed(root: Path | None, raw, notes: list[Note]) -> tuple[str, Path | None]:
    name = str(raw or "").strip()
    if not name:
        return "", None
    path = find_bed(root, name) if root else None
    if path is None:
        notes.append(Note("bed", f"no audio/{name}.* in this pack "
                                 f"(looked for {', '.join(AUDIO_EXTS)}), so it plays nothing"))
        return "", None
    return name, path


def _copy(raw, notes: list[Note]) -> list[str]:
    if raw is None:
        return []
    items = raw if isinstance(raw, list) else [raw]
    out: list[str] = []
    for item in items:
        text = " ".join(str(item or "").split())
        if not text:
            continue
        if len(text) > MAX_COPY_CHARS:
            notes.append(Note("copy", f"a guidance line over {MAX_COPY_CHARS} characters was "
                                      f"cut short"))
            text = text[:MAX_COPY_CHARS].rstrip()
        out.append(text)
    if len(out) > MAX_COPY_LINES:
        notes.append(Note("copy", f"{len(out)} guidance lines, only the first "
                                  f"{MAX_COPY_LINES} reach the brief writer"))
        out = out[:MAX_COPY_LINES]
    return out


def from_dict(doc: dict, *, slug: str, root: Path | None = None) -> Pack:
    """A pack from its manifest. Never raises on content — see the module header."""
    notes: list[Note] = []
    if not isinstance(doc, dict):
        notes.append(Note(MANIFEST, "is not an object, so the pack changes nothing"))
        doc = {}
    bed, bed_path = _bed(root, doc.get("bed"), notes)
    return Pack(
        slug=slug,
        root=root,
        label=str(doc.get("label") or slug),
        description=str(doc.get("description") or ""),
        transitions=_transitions(doc.get("transitions"), notes),
        motions=_motions(doc.get("motions"), notes),
        captions=_captions(doc.get("captions"), notes),
        bed=bed,
        bed_path=bed_path,
        duck=bool(doc.get("duck", True)),
        copy=_copy(doc.get("copy"), notes),
        rights_confirmed=bool(doc.get("rights_confirmed")),
        ip=bool(doc.get("ip")),
        notes=notes,
    )


def find_bed(root: Path, name: str) -> Path | None:
    """`audio/<name>.<ext>` inside a pack, or None.

    The name is the file's stem, the same rule a kit uses for an asset id, and
    for the same reason: adding a sound is a file copy.
    """
    folder = root / AUDIO_DIR
    if not folder.is_dir() or not name or "/" in name or "\\" in name or ".." in name:
        return None
    for ext in AUDIO_EXTS:
        path = folder / f"{name}{ext}"
        if path.is_file():
            return path
    return None


def load(slug: str) -> Pack:
    slug = str(slug or "").strip()
    root = PACKS_DIR / slug
    if not slug or not root.is_dir():
        raise PackError(f"no trend pack {slug!r} in {PACKS_DIR}. "
                        f"Available: {', '.join(names()) or 'none'}")
    path = root / MANIFEST
    doc: dict = {}
    notes: list[Note] = []
    if path.exists():
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            notes.append(Note(MANIFEST, f"is unreadable ({exc}), so the pack changes nothing"))
    pack = from_dict(doc, slug=slug, root=root)
    pack.notes[:0] = notes
    return pack


def names() -> list[str]:
    if not PACKS_DIR.is_dir():
        return []
    return sorted(p.name for p in PACKS_DIR.iterdir()
                  if p.is_dir() and not p.name.startswith("."))


def list_packs() -> list[Pack]:
    """Every pack on disk. One unreadable folder must not hide the rest."""
    out = []
    for slug in names():
        try:
            out.append(load(slug))
        except PackError:
            continue
    return out


def catalog() -> list[dict]:
    return [p.summary() for p in list_packs()]


def ensure_dir() -> Path:
    PACKS_DIR.mkdir(parents=True, exist_ok=True)
    return PACKS_DIR
