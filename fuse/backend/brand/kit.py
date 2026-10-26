"""A BrandKit: one client's assets, discovered from folders.

BRANDS.md's whole retention argument is that the unit of work stops being *a
video* and becomes *a brand* — set up once, then N videos a week against that
setup. This is the setup. It has to be cheap or the argument does not hold, so
it is a folder:

    backend/assets/brands/<slug>/
        logo/      logo_primary.png, logo_white.png
        product/   tin_hero.png
        broll/     kitchen.png, shelf.png
        brand.json (optional)

**Role comes from the folder and the id comes from the filename.** Adding an
asset is a file copy. `preset_service` already proved this shape works — every
folder under `assets/presets/` automatically becomes a selectable category — and
the alternative, a manifest listing every file, is a second thing to keep in sync
that will drift the first time someone drags a PNG in.

**`brand.json` holds only what a folder cannot express**: a display name, tone
words, do-nots, a locked accent, and the rights affirmation. It never lists
assets. If it did, the folder and the manifest would eventually disagree and
there would be no correct answer about which one wins.

**There is still no stored palette.** Colour is sampled per beat from the asset
on screen — see `palette.py`. `accent` here exists only for the brand whose
guidelines genuinely pin one down, and it is an override, not a setup step.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

from config import ASSETS_DIR
from brand import clip as clip_mod
from brand import ingest

BRANDS_DIR = ASSETS_DIR / "brands"

# Folder name → what the assets inside it are. A folder outside this set is
# ignored with a note rather than guessed at: `brand.json`'s siblings might one
# day include `fonts/` or `audio/`, and silently treating an unknown folder as
# b-roll would put a client's typeface behind their headline.
ROLE_DIRS = ("logo", "product", "broll")

MANIFEST = "brand.json"

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv"}


@dataclass
class Asset:
    """One file in a kit, plus what ingest measured about it."""

    id: str
    role: str
    path: Path
    kind: str = "image"                       # "image" | "video"
    record: "ingest.ImageRecord | ingest.ClipRecord | None" = None

    @property
    def usable(self) -> bool:
        # No record means nobody measured it — `load(analyse=False)`, which a
        # listing uses. Optimistic on purpose: a picker that greyed out every
        # asset because it had not opened them would be reporting its own
        # laziness as a fault in the client's folder.
        return self.record.usable if self.record else True

    @property
    def problems(self) -> list[str]:
        return self.record.problems if self.record else []

    @property
    def duration(self) -> float:
        """How long a clip runs, 0 for a still. What a beat's length is checked against."""
        return getattr(self.record, "duration", 0.0) if self.kind == "video" else 0.0

    @property
    def info(self) -> "clip_mod.ClipInfo | None":
        """The decoder's handle on a clip, or None for anything else."""
        return getattr(self.record, "info", None) if self.kind == "video" else None

    def open(self) -> Image.Image:
        with Image.open(self.path) as img:
            return img.convert("RGBA")


@dataclass
class BrandKit:
    """Everything set up once per client."""

    slug: str
    root: Path
    name: str = ""
    tone: list[str] = field(default_factory=list)
    do_not: list[str] = field(default_factory=list)
    accent: str | None = None
    # The Orpheus voice this client's lines are read in (Phase 12). A manifest
    # field, not a folder, because it is a name rather than a file — the same
    # standing `accent` has. Empty means the lane's default.
    voice: str = ""
    # Mirrors the voice-clone consent checkbox that already exists on the Studio
    # side. False is the default on purpose: a kit somebody dropped files into
    # without answering the question has not answered the question.
    rights_confirmed: bool = False
    # A kit Fuse ships so a first run has real pictures in it (Phase 13). Only a
    # label: a sample kit is a kit, and treating it differently anywhere but the
    # UI badge would be a second code path the gates never cover.
    sample: bool = False
    assets: dict[str, Asset] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def by_role(self, role: str) -> list[Asset]:
        return [a for a in self.assets.values() if a.role == role]

    @property
    def logos(self) -> list[Asset]:
        return self.by_role("logo")

    @property
    def products(self) -> list[Asset]:
        return self.by_role("product")

    @property
    def broll(self) -> list[Asset]:
        return self.by_role("broll")

    def get(self, asset_id: str) -> Asset | None:
        return self.assets.get(asset_id)

    def image(self, asset_id: str) -> Image.Image | None:
        """A loaded image by id, or None. The lookup a timeline actually makes."""
        asset = self.assets.get(asset_id)
        if asset is None or asset.kind != "image" or not asset.usable:
            return None
        return asset.open()

    def clip(self, asset_id: str) -> "clip_mod.ClipInfo | None":
        """A clip's decoder handle by id, or None.

        Separate from `image()` rather than one polymorphic `media()` because the
        two are not interchangeable at the call site: a backdrop can be either, a
        product overlay can only be a still, and a lookup that returned "some
        media" would push that distinction into every caller.
        """
        asset = self.assets.get(asset_id)
        if asset is None or asset.kind != "video" or not asset.usable:
            return None
        return asset.info

    @property
    def usable_assets(self) -> list[Asset]:
        return [a for a in self.assets.values() if a.usable]

    def summary(self) -> dict:
        return {
            "slug": self.slug,
            "name": self.name or self.slug,
            "tone": self.tone,
            "do_not": self.do_not,
            "accent": self.accent,
            "voice": self.voice,
            "rights_confirmed": self.rights_confirmed,
            "sample": self.sample,
            "assets": {role: len(self.by_role(role)) for role in ROLE_DIRS},
            "unusable": [a.id for a in self.assets.values() if not a.usable],
            # Still listed separately after Phase 6b made them renderable. A clip
            # is a different kind of material rather than a broken still — it has
            # a length, it can be outlasted by the beat it sits under, and it
            # brings its own move — so a report that folded it into the asset
            # counts would hide the one fact somebody looking at the kit needs.
            "clips": sorted(a.id for a in self.assets.values() if a.kind == "video"),
            "clip_seconds": {a.id: round(a.duration, 2)
                             for a in self.assets.values()
                             if a.kind == "video" and a.duration},
        }


def _read_manifest(root: Path, notes: list[str]) -> dict:
    path = root / MANIFEST
    if not path.exists():
        # Not an error. A kit that is only a folder of images is a valid kit —
        # requiring a manifest before anything works would reintroduce the setup
        # step this whole design exists to avoid.
        return {}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        notes.append(f"{MANIFEST} is not valid JSON ({exc}); ignoring it")
        return {}
    if not isinstance(doc, dict):
        notes.append(f"{MANIFEST} is not an object; ignoring it")
        return {}
    return doc


def _strings(value) -> list[str]:
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value if str(v).strip()]
    return []


def _voice(value, notes: list[str]) -> str:
    """A voice name from the manifest, or "" with a note if it is not one we have."""
    if value in (None, ""):
        return ""
    from config import ORPHEUS_VOICES

    if isinstance(value, str) and value in ORPHEUS_VOICES:
        return value
    notes.append(f"voice {value!r} is not one of {', '.join(ORPHEUS_VOICES)}; "
                 f"the lane's default is used")
    return ""


def load(slug: str, *, analyse: bool = True) -> BrandKit:
    """Load one kit by folder name.

    `analyse=False` skips opening every image, which is what a listing wants —
    `list_kits()` on a machine with a dozen clients should not decode a hundred
    product shots to draw a menu.
    """
    root = BRANDS_DIR / slug
    if not root.is_dir():
        available = ", ".join(names()) or "none"
        raise FileNotFoundError(f"No brand kit {slug!r} in {BRANDS_DIR}. Available: {available}")

    notes: list[str] = []
    doc = _read_manifest(root, notes)

    kit = BrandKit(
        slug=slug,
        root=root,
        name=str(doc.get("name") or slug),
        tone=_strings(doc.get("tone")),
        do_not=_strings(doc.get("do_not") or doc.get("do_nots")),
        accent=doc.get("accent") if isinstance(doc.get("accent"), str) else None,
        rights_confirmed=bool(doc.get("rights_confirmed")),
        voice=_voice(doc.get("voice"), notes),
        sample=bool(doc.get("sample")),
        notes=notes,
    )

    for child in sorted(root.iterdir()):
        if child.name.startswith("."):
            continue                  # `.trash/`, and anything else a tool hides
        if not child.is_dir():
            if child.name != MANIFEST:
                notes.append(f"{child.name} sits at the kit root and was ignored — "
                             f"assets go in {'/, '.join(ROLE_DIRS)}/")
            continue
        if child.name not in ROLE_DIRS:
            notes.append(f"folder {child.name}/ is not a known role "
                         f"({', '.join(ROLE_DIRS)}) and was ignored")
            continue

        for file in sorted(child.iterdir()):
            suffix = file.suffix.lower()
            if suffix in IMAGE_EXTS:
                kind = "image"
            elif suffix in VIDEO_EXTS:
                kind = "video"
            else:
                continue

            asset_id = file.stem
            if asset_id in kit.assets:
                # Ids are filenames, so two roles can collide. Reported rather
                # than silently overwritten: a timeline referring to `hero` when
                # there are two would otherwise get whichever sorted last.
                notes.append(f"duplicate asset id {asset_id!r} "
                             f"({kit.assets[asset_id].role}/ and {child.name}/) — "
                             f"the {child.name}/ one was ignored")
                continue

            kit.assets[asset_id] = Asset(
                id=asset_id, role=child.name, path=file, kind=kind,
                record=(ingest.describe_image(file, asset_id) if kind == "image"
                        else ingest.describe_clip(file, asset_id)) if analyse else None,
            )

    return kit


def names() -> list[str]:
    """Every kit slug on disk. Discovery by scan, the same as preset categories."""
    if not BRANDS_DIR.is_dir():
        return []
    return sorted(p.name for p in BRANDS_DIR.iterdir() if p.is_dir())


def list_kits() -> list[dict]:
    """Summaries for a picker. Does not decode images."""
    out = []
    for slug in names():
        try:
            out.append(load(slug, analyse=False).summary())
        except Exception as exc:      # a broken kit must not hide the working ones
            out.append({"slug": slug, "name": slug, "error": f"{type(exc).__name__}: {exc}"})
    return out


def ensure_dir() -> Path:
    BRANDS_DIR.mkdir(parents=True, exist_ok=True)
    return BRANDS_DIR


# ── Setup from the UI (Phase 13) ────────────────────────────────────────────
# Until Phase 13 a kit was set up by hand in a file manager, which is honest and
# is also why the Brand lane read as an app with nothing in it. These functions
# are that file manager and nothing more: a kit is still a folder, a role is
# still a subfolder, an id is still a filename. The UI and a person dragging
# files around in Explorer produce the same kit, and `load()` cannot tell which
# one did it — which is what keeps there being one source of truth.

import re as _re

SLUG_RE = _re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MAX_SLUG = 48
# An upload's id is its filename stem, normalised so it can sit in a document as
# `brand:<id>` and in a URL without escaping.
_ID_CLEAN = _re.compile(r"[^a-z0-9_-]+")
MAX_IMAGE_BYTES = 40 * 1024 * 1024
MAX_VIDEO_BYTES = 400 * 1024 * 1024
TRASH = ".trash"

# The manifest fields the UI may write. Everything else in `brand.json` is left
# exactly as it was, so a hand-added key is never lost to a save from the page.
MANIFEST_FIELDS = ("name", "tone", "do_not", "accent", "voice", "rights_confirmed")


class KitError(ValueError):
    """A setup request that cannot be honoured. The message is shown to a person."""


def check_slug(slug: str) -> str:
    """A kit's folder name. Same rules as a format's file name, for the same reason."""
    slug = str(slug or "").strip().lower()
    if not slug:
        raise KitError("a brand needs a short name to be stored under")
    if len(slug) > MAX_SLUG or not SLUG_RE.match(slug):
        raise KitError(f"{slug!r} is not a usable name: lowercase letters, digits and "
                       f"single hyphens, as in 'northbound-coffee'")
    return slug


def slug_for(name: str) -> str:
    """A folder name from a display name: `Northbound Coffee` -> `northbound-coffee`."""
    return _re.sub(r"-+", "-", _re.sub(r"[^a-z0-9]+", "-", str(name).lower())).strip("-")[:MAX_SLUG]


def _asset_id(filename: str) -> str:
    stem = Path(str(filename or "")).stem.lower().replace(" ", "_")
    return _ID_CLEAN.sub("", stem).strip("_-")[:60] or "asset"


def _write_manifest(root: Path, doc: dict) -> None:
    (root / MANIFEST).write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n",
                                 encoding="utf-8")


def create(name: str, slug: str = "") -> BrandKit:
    """A new, empty kit: the three role folders and a manifest with its name.

    `rights_confirmed` starts false on purpose. Creating a brand is not the
    moment anybody answered the rights question, and a kit that starts affirmed
    is a kit nobody affirmed.
    """
    display = " ".join(str(name or "").split())
    if not display:
        raise KitError("give the brand a name")
    slug = check_slug(slug or slug_for(display))
    root = BRANDS_DIR / slug
    if root.exists():
        raise KitError(f"a brand called {slug!r} already exists")
    for role in ROLE_DIRS:
        (root / role).mkdir(parents=True, exist_ok=True)
    _write_manifest(root, {"name": display, "rights_confirmed": False})
    return load(slug)


def _root(slug: str) -> Path:
    root = BRANDS_DIR / check_slug(slug)
    if not root.is_dir():
        raise FileNotFoundError(f"No brand kit {slug!r}")
    return root


def add_asset(slug: str, filename: str, data: bytes, role: str = "") -> Asset:
    """Store one uploaded file in a kit and measure it. Returns the loaded asset.

    **The role is a guess when nobody names one.** `ingest.suggest_role` reads
    the pixels (a wide cutout is a logo, a cutout is a product, an opaque
    landscape is b-roll) and footage is always b-roll. It is the same guess the
    ingest report has always offered; here it decides which folder the file
    lands in, so the UI shows the role on the tile and offers a move.

    Names are never overwritten: a second `tin.png` becomes `tin_2`. An upload
    silently replacing an asset three videos use would change those videos.
    """
    root = _root(slug)
    suffix = Path(str(filename or "")).suffix.lower()
    if suffix in IMAGE_EXTS:
        kind, limit = "image", MAX_IMAGE_BYTES
    elif suffix in VIDEO_EXTS:
        kind, limit = "video", MAX_VIDEO_BYTES
    else:
        raise KitError(f"{filename!r} is not an image or a video this lane can use "
                       f"({', '.join(sorted(IMAGE_EXTS | VIDEO_EXTS))})")
    if not data:
        raise KitError(f"{filename!r} is empty")
    if len(data) > limit:
        raise KitError(f"{filename!r} is {len(data) / 1e6:.0f}MB; the limit for a "
                       f"{kind} is {limit / 1e6:.0f}MB")
    if role and role not in ROLE_DIRS:
        raise KitError(f"{role!r} is not a role ({', '.join(ROLE_DIRS)})")

    base = _asset_id(filename)
    taken = {p.stem.lower() for d in ROLE_DIRS if (root / d).is_dir()
             for p in (root / d).iterdir() if p.is_file()}
    asset_id, n = base, 1
    while asset_id in taken:
        n += 1
        asset_id = f"{base}_{n}"

    # Written into b-roll first when the role is a guess, measured, then moved:
    # the guess needs the measurement and the measurement needs a file.
    folder = root / (role or "broll")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{asset_id}{suffix}"
    path.write_bytes(data)

    if not role and kind == "image":
        guess = ingest.suggest_role(ingest.describe_image(path, asset_id))
        if guess != "broll":
            target = root / guess
            target.mkdir(parents=True, exist_ok=True)
            path = path.replace(target / path.name)

    asset = load(slug).get(asset_id)
    if asset is None:
        raise KitError(f"{filename!r} was stored but did not load back")
    return asset


def _files(root: Path, asset_id: str) -> tuple[Path, list[Path]]:
    """An asset's file and everything that belongs to it (a clip's tag sidecar)."""
    for role in ROLE_DIRS:
        folder = root / role
        if not folder.is_dir():
            continue
        for file in folder.iterdir():
            if (file.is_file() and file.stem == asset_id
                    and file.suffix.lower() in IMAGE_EXTS | VIDEO_EXTS):
                extras = [p for p in folder.glob(f"{file.name}.*") if p.is_file()]
                return file, extras
    raise KitError(f"no asset {asset_id!r} in this kit")


def move_asset(slug: str, asset_id: str, role: str) -> Asset:
    """Put an asset in another role. Its id, and so every `brand:` reference, survives."""
    if role not in ROLE_DIRS:
        raise KitError(f"{role!r} is not a role ({', '.join(ROLE_DIRS)})")
    root = _root(slug)
    file, extras = _files(root, asset_id)
    target = root / role
    target.mkdir(parents=True, exist_ok=True)
    if file.parent != target:
        for extra in extras:
            extra.replace(target / extra.name)
        file.replace(target / file.name)
    return load(slug).get(asset_id)


def remove_asset(slug: str, asset_id: str) -> str:
    """Move an asset into the kit's `.trash/`. Never a delete.

    Videos already made may reference it as `brand:<id>`; they report it missing
    on their next load, and the file is still there to put back. A permanent
    delete from a web page is one mis-click away from a client's only copy of
    their packshot.
    """
    root = _root(slug)
    file, extras = _files(root, asset_id)
    trash = root / TRASH
    trash.mkdir(exist_ok=True)
    for extra in extras:
        extra.replace(trash / extra.name)
    file.replace(trash / file.name)
    return f"{asset_id} moved to {TRASH}/; put it back in a role folder to restore it"


def update_manifest(slug: str, patch: dict) -> BrandKit:
    """Write the few `brand.json` fields a page may set. Other keys are kept as they were."""
    root = _root(slug)
    notes: list[str] = []
    doc = _read_manifest(root, notes)
    for key, value in (patch or {}).items():
        if key not in MANIFEST_FIELDS:
            raise KitError(f"{key!r} is not something a brand's settings hold")
        if key in ("tone", "do_not"):
            value = _strings(value)
        elif key == "rights_confirmed":
            value = bool(value)
        elif key == "accent":
            value = str(value or "").strip()
            if value and not _re.match(r"^#[0-9a-fA-F]{6}$", value):
                raise KitError(f"{value!r} is not a colour like #C43E2A")
        elif key == "voice":
            from config import ORPHEUS_VOICES
            value = str(value or "").strip()
            if value and value not in ORPHEUS_VOICES:
                raise KitError(f"{value!r} is not a voice ({', '.join(ORPHEUS_VOICES)})")
        elif key == "name":
            value = " ".join(str(value or "").split())
            if not value:
                raise KitError("a brand needs a name")
        if value in ("", None, []) and key != "rights_confirmed":
            doc.pop(key, None)
        else:
            doc[key] = value
    _write_manifest(root, doc)
    return load(slug)


# What a kit needs before its videos stop looking like placeholders. The numbers
# follow the formats rather than taste: the longest format asks for six backdrop
# beats, and three product angles is what stops an offer role repeating one
# shot. Pencil's onboarding asks for 3-5 of each, which agrees.
HEALTH_BROLL = 6
HEALTH_PRODUCTS = 3


def health(kit: BrandKit) -> dict:
    """The kit as one number and a few sentences: the setup report, made readable.

    Every line comes from something already measured, the role counts and the
    per-asset problems ingest recorded. The score is a weighted checklist, not a
    model of quality, and it lists what it counted so nobody has to trust it.
    """
    from brand import lint

    usable = [a for a in kit.assets.values() if a.usable]
    broll = [a for a in usable if a.role == "broll"]
    products = [a for a in usable if a.role == "product"]
    logos = [a for a in usable if a.role == "logo"]
    checks = [
        ("rights", kit.rights_confirmed, 25, "Rights confirmed",
         "Rights not confirmed: videos are not deliverable until the client confirms"),
        ("logo", bool(logos), 15, f"{len(logos)} logo(s)",
         "No logo: nothing can close on a logo sting"),
        ("broll", len(broll) >= HEALTH_BROLL, 25, f"{len(broll)} backdrop plates and clips",
         f"{len(broll)} backdrop(s): add {max(0, HEALTH_BROLL - len(broll))} more so beats stop repeating"),
        ("product", len(products) >= HEALTH_PRODUCTS, 20, f"{len(products)} product shots",
         f"{len(products)} product shot(s): add {max(0, HEALTH_PRODUCTS - len(products))} more angles"),
        ("voice", bool(kit.voice), 5, f"Voice: {kit.voice}",
         "No voice chosen: the default voice reads the lines"),
        ("tone", bool(kit.tone), 10, "Tone: " + ", ".join(kit.tone[:3]),
         "No tone words: the copywriter guesses"),
    ]
    score, lines = 0, []
    for key, ok, weight, good, bad in checks:
        if ok:
            score += weight
        elif key in ("broll", "product"):
            # Partial credit for a partial pool: two plates beat none.
            have = len(broll) if key == "broll" else len(products)
            need = HEALTH_BROLL if key == "broll" else HEALTH_PRODUCTS
            score += round(weight * min(have, need) / need)
        lines.append({"ok": bool(ok), "text": good if ok else bad,
                      "severity": "ok" if ok else ("error" if key == "rights" else "warning")})
    for asset in kit.assets.values():
        for problem in asset.problems:
            lines.append({"ok": False, "text": f"{asset.id}: {problem}", "severity": "warning"})
    issues = lint.check_kit(kit)
    return {"score": max(0, min(100, score)), "lines": lines,
            "errors": sum(1 for i in issues if i.severity == "error"),
            "warnings": sum(1 for i in issues if i.severity == "warning")}
