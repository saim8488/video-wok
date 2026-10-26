"""Every place a model touches the brand lane, and nothing else.

Phase 4 built both model-facing surfaces and deliberately called neither: `cast()`
took the sheet a model *would* emit and `critique.review()` took the patch it
*would* send back, so that a bad video was unambiguously the pipeline's fault
before a model was ever in the loop. That held, so this is the module that
finally makes the calls.

    write_brief()      a sentence about the video  ->  a cast sheet
    suggest_revision() a rendered document          ->  a patch against it
    read_reference()   a contact sheet of a reel    ->  labels for measured beats

**Two calls author a video, and there is still no third that does.** The rule
was first written as "no third function", and its reason was the whole
architecture: the model writes a score and the renderer plays it.
`read_reference` (Phase 8) writes neither a score nor any part of one — it names
the job and the drawing of beats `extract.py` already measured, for a *format* a
person tidies and saves. It sits at the ingest edge the architecture table always
called agentic, it cannot touch a time, a beat count or a document, and its reply
goes through the same filter an operator's edits do. The reason still holds; the
wording described the only calls that existed when it was written.

### The model's output is never trusted, it is filtered

Both functions parse JSON out of a reply and then **rebuild it from the closed
vocabulary** rather than passing it along. A brief comes back filtered to the
format's actual roles and each template's actual slots; a revision comes back
filtered to `critique.EDIT_KEYS` and to beats that exist. Anything else is
dropped with a note.

That is not defensive habit, it is the same rule the rest of the lane runs on: a
name that decides *what appears* is never taken on faith. `cast()` and
`critique.apply()` would both reject the junk anyway — they are the real gate —
but they would reject it as a repair or a refusal several steps later, where it
reads as the pipeline malfunctioning rather than as the model having said
something it was not allowed to say.

### Why the critique gets no pictures

`critique.packet()` describes the document in words and includes the linter's
findings. That is what a text model can act on: copy, pacing, repetition. The
keyframes exist for a *human* to look at — `contact_sheet()` renders the same
frames the packet describes, so a disagreement about the critique is resolvable.
Handing images to a vision model is a real upgrade and it changes nothing here
but the message payload; it is not done because the model configured for this
project is a text model, and pretending otherwise would produce confident
critiques of frames nobody looked at. Phase 8 added a vision model
(`config.GROQ_VISION_MODEL`) for `read_reference` only; moving the critique onto
it is still open, and on the current tier it would share a 1000-token-a-minute
output cap with reference reading.
"""
from __future__ import annotations

import json
import re

from brand import critique as critique_mod
from brand import formats as formats_mod
from brand import templates as templates_mod
from brand.formats import Note

# Low rather than creative. A brief is copy for a structure that already exists,
# and the failure mode at high temperature is not a duller video — it is copy
# that ignores the slot it was asked for.
BRIEF_TEMP = 0.8
# Lower still. A critique that invents a beat id or a template is a refusal, and
# refusals are the one output of this module nobody can use.
REVISION_TEMP = 0.4


class AuthorError(RuntimeError):
    """The model could not be reached, or said nothing usable."""


# ── Brief ───────────────────────────────────────────────────────────────────

def _inventory(kit) -> list[str]:
    """What the client actually sent, as a list of names by role.

    The brief writer used to get the brand name, its tone words and its do-nots,
    and then wrote copy about a product it had no description of — "sleek",
    "premium", the vocabulary of somebody who has not seen the thing. The asset
    ids are the cheapest available description of it: a kit holding
    `product/tin_hero` and `broll/kitchen, shelf, pour` says the product is a tin
    and the footage is domestic, which is enough to stop the copy floating free.

    **It is told what the client has, never where anything goes.** Asset
    placement is one of the three derivations casting owns — only the caster
    knows what ingest rejected and what the previous beat already used — and this
    list is deliberately phrased as inventory rather than as available slots, so
    that nothing invites the model to write an asset reference into copy that has
    no field for one. The filter downstream would drop it either way; the point
    is not to ask for something and then throw it away.

    Clips are listed and marked as clips. A model that knows there is footage of
    a pour can write copy that suits it, and a kit that is mostly video is
    exactly the kit whose brief reads thinnest. They are still marked rather than
    folded in with the stills, because since Phase 6b a clip is usable *as a
    backdrop* and not as a product shot — the distinction survives into what the
    caster can do with it.
    """
    usable: dict[str, list[str]] = {}
    clips: list[str] = []
    for asset in getattr(kit, "assets", {}).values():
        if getattr(asset, "kind", "image") == "video":
            if asset.usable:
                clips.append(asset.id)
        elif asset.usable:
            usable.setdefault(asset.role, []).append(asset.id)
    if not usable and not clips:
        return []

    lines = ["", "The client's assets, so the copy is about the thing they actually sent. "
                 "This is an inventory, not a set of slots — where each one appears is "
                 "decided after you write:"]
    for role in sorted(usable):
        lines.append(f"- {role}: {', '.join(sorted(usable[role]))}")
    if clips:
        lines.append(f"- clips, which can sit behind a beat as moving footage: "
                     f"{', '.join(sorted(clips))}")
    return lines


def _shapes_block(template_ids) -> list[str]:
    """The copy shapes, once, by template id — not repeated inside every role.

    Shown **by example** rather than by slot name, which the first real run
    settled: handed `price_slash` as "needs old, new" the model wrote
    `old: "Coffee loses flavor in a week"` — prose in a slot that draws a
    struck-out price. One line of `{"old": "$48", "new": "$29"}` says what a
    paragraph would not, and it comes from the same `templates.CATALOG.example`
    the gallery renders, so it can never describe a shape the library does not
    draw.

    Factored out of the role list when the prompt learned to pick a format. Ten
    templates shown once is about the size of one format's roles shown inline;
    three formats' roles with their shapes inline was three times that, and it
    would have grown with every format Phase 9 adds. The shapes do not grow: the
    catalog is ten and a new one is a Tier 2 change.
    """
    lines = ["", "The copy shapes. Each block below uses exactly one of these:"]
    for tid in template_ids:
        entry = templates_mod.spec(tid)
        if not entry:
            continue
        example = {s: entry["example"][s] for s in entry["slots"]
                   if s in entry.get("example", {})}
        optional = [s for s in entry["slots"] if s not in entry["needs"]]
        lines.append(
            f"- {tid}: {json.dumps(example, ensure_ascii=False)}"
            f"   (required: {', '.join(entry['needs'])}"
            + (f"; optional: {', '.join(optional)}" if optional else "") + ")")
    return lines


def _choose_system(formats, kit, seconds: float, pack=None) -> str:
    """The prompt that picks a format *and* writes for it, in one call.

    One call rather than two, and that is a decision rather than an economy:
    BRANDS.md records that this lane makes exactly two model calls and will not
    make a third. Choosing a format is not a new *kind* of decision — it is the
    brief being written with one more thing left open — so it belongs in the
    brief call.

    The choice arrives as a **suggestion**. `write_brief` returns which format
    was picked and why, and the picker shows it preselected rather than casting
    it: a structure is the most consequential thing about a video and the
    cheapest thing for a person to overrule.
    """
    lines = [
        "You write copy for short-form brand videos.",
        "",
        f"First choose the structure that suits the subject, then write its copy. "
        f"The video should run about {seconds:.0f} seconds.",
        "",
        "The structures:",
    ]
    used: list[str] = []
    for fmt in formats:
        summary = fmt.summary()
        low, high = summary["seconds"]
        lines.append(f"- {summary['id']}: {summary.get('description') or summary['label']} "
                     f"(runs {low:g}-{high:g}s)")
        for role in summary["roles"]:
            count = (f"exactly {role['min']}" if role["min"] == role["max"]
                     else f"{role['min']}-{role['max']}")
            shapes = [t for t in role.get("templates", [])]
            used += [t for t in shapes if t not in used]
            lines.append(f"    {role['id']}: {count} block(s), shaped as "
                         f"{' or '.join(shapes)}")

    lines += _shapes_block(used)
    lines += _brand_block(kit)
    lines += _pack_block(pack)
    lines += [
        "",
        "Rules:",
        "- Reply with ONE JSON object and nothing else. No prose, no code fence.",
        '- Include "format": the id of the structure you chose, and "why": one '
        "short sentence saying why it suits this subject.",
        "- Every other key is a ROLE of THAT structure. Do not write roles "
        "belonging to a structure you did not choose.",
        "- Values map SLOT names straight to text — there is no level in between, "
        "and never a template name:",
        '    {"format": "problem-proof-offer", "why": "...",',
        '     "hook": {"line": "...", "kicker": "..."},',
        '     "proof": [{"value": "72%", "label": "..."}, {"items": ["a", "b"]}]}',
        "- A role taking more than one block is a list; a role taking one is an object.",
        "- Every block must fill all of one shape's required slots. Do not mix "
        "slots from two shapes in one block.",
        '- "items" is a list of short strings. Everything else is a string.',
        "- Plain ASCII punctuation only. No non-breaking hyphens, no curly quotes.",
        "- Copy is for a phone screen. A hook line is under ten words; a label is "
        "under eight; a stat value is a number or short phrase like \"72%\".",
        "- Write real specifics, not placeholders. No lorem ipsum, no [brackets].",
        "- The examples show STYLE AND LENGTH ONLY. Never reuse their words, names, "
        "numbers, prices or brands. Write copy for the subject you were given.",
    ]
    return "\n".join(lines)


def _brand_block(kit) -> list[str]:
    """Who the video is for, and what it may not say. Shared by both prompts."""
    if kit is None:
        return []
    lines: list[str] = []
    name = getattr(kit, "name", "") or getattr(kit, "slug", "")
    if name:
        lines += ["", f"The brand is {name}."]
    tone = getattr(kit, "tone", None)
    if tone:
        lines.append(f"Tone: {', '.join(tone)}.")
    # The do-nots are the one part of a kit that is a hard instruction rather
    # than a hint, so they are stated last and as prohibitions.
    do_not = getattr(kit, "do_not", None)
    if do_not:
        lines.append("Never: " + "; ".join(do_not) + ".")
    return lines + _inventory(kit)


def _pack_block(pack) -> list[str]:
    """The trend's text cadence, as guidance. Shared by both brief prompts.

    Stated *after* the brand block and phrased as style rather than rule, because
    the two can disagree and the brand has to win: a trend that shouts in caps
    does not get to override a client's "no exclamation marks". The do-nots are
    prohibitions; this is a voice to borrow where it does not collide with them.
    """
    lines = list(getattr(pack, "copy", None) or [])
    if not lines:
        return []
    label = getattr(pack, "label", "") or getattr(pack, "slug", "")
    return (["", f"Write in the cadence of the {label!r} trend, where it does not conflict "
                 f"with the brand's rules above:"]
            + [f"- {line}" for line in lines])


# The rule a narrated brief adds. Stated once and shared by both brief prompts.
# The line is allowed to say more than the screen — that is what a voiceover is
# for — but never something else, because a viewer reads and hears at once and a
# disagreement between the two reads as an error in the video.
# The first live run ignored a one-line version of this: every example above it
# shows blocks of slots only, and the rules say values map *slot* names, so the
# model reasonably left "say" out of all seven blocks. It now arrives as its own
# section, says it is required, and shows a block carrying it.
_SAY_RULES = [
    "",
    "NARRATION IS ON. Every block MUST also carry a \"say\" key, next to its slots:",
    '    {"line": "you store coffee wrong", "say": "You have been storing your coffee wrong this whole time."}',
    '- "say" is the one sentence a narrator reads aloud over that beat. It is not '
    "a slot and does not count against the shape's slots.",
    "- Spoken and conversational, 6 to 16 words. It may say more than the screen "
    "does, never something different. Write numbers the way they are said aloud.",
    '- A block without "say" is incomplete.',
]


def _brief_system(fmt, kit, seconds: float, pack=None) -> str:
    """The format's own role list, restated as the only thing that may be filled.

    Generated from `fmt.summary()` rather than written out, so a new format is a
    new prompt for free and a stale prompt is impossible. This is the same reason
    `critique.packet` carries its vocabulary instead of the prompt carrying it.
    """
    summary = fmt.summary()
    lines = [
        "You write copy for short-form brand videos.",
        "",
        f"The video uses the format {summary['id']!r}: {summary.get('description') or ''}".rstrip(),
        f"It should run about {seconds:.0f} seconds.",
        "",
        "Write copy for these roles. Each role becomes one or more beats:",
    ]
    for role in summary["roles"]:
        count = (f"exactly {role['min']}" if role["min"] == role["max"]
                 else f"{role['min']} to {role['max']}")
        shapes = []
        for tid in role.get("templates", []):
            entry = templates_mod.spec(tid)
            if not entry:
                continue
            # Shown *by example* rather than by slot name. Slot names are
            # ambiguous on their own and the first run proved it: handed
            # `price_slash` as "needs old, new" the model wrote `old: "Coffee
            # loses flavor in a week"` — prose in a slot that draws a struck-out
            # price. One line of `{"old": "$48", "new": "$29"}` says what a
            # paragraph of description would not, and it comes from the same
            # catalog entry the gallery renders, so it cannot describe a shape
            # the library does not draw.
            example = {s: entry["example"][s] for s in entry["slots"]
                       if s in entry.get("example", {})}
            optional = [s for s in entry["slots"] if s not in entry["needs"]]
            shapes.append(
                f"\n    {json.dumps(example, ensure_ascii=False)}"
                f"   (required: {', '.join(entry['needs'])}"
                + (f"; optional: {', '.join(optional)}" if optional else "") + ")")
        lines.append(f"- {role['id']}: {count} block(s). Use ONE of these shapes per block, "
                     f"following the example's style:" + "".join(shapes))

    lines += _brand_block(kit)
    lines += _pack_block(pack)

    lines += [
        "",
        "Rules:",
        "- Reply with ONE JSON object and nothing else. No prose, no code fence.",
        "- Keys are ROLE names. Values map SLOT names straight to text — there is no "
        "level in between, and never a template name:",
        '    {"hook": {"line": "...", "kicker": "..."},',
        '     "proof": [{"value": "72%", "label": "..."}, {"items": ["a", "b"]}]}',
        "- A role taking more than one block is a list; a role taking one is an object.",
        "- Every block must fill all of one slot set's required slots. Do not mix "
        "slots from two sets in one block.",
        '- "items" is a list of short strings. Everything else is a string.',
        "- Plain ASCII punctuation only. No non-breaking hyphens, no curly quotes.",
        "- Copy is for a phone screen. A hook line is under ten words; a label is "
        "under eight; a stat value is a number or short phrase like \"72%\".",
        "- Write real specifics, not placeholders. No lorem ipsum, no [brackets].",
        # Examples teach shape and they also invite copying: the first run with
        # them in came back with the example's own "$48 -> $29" and a presenter
        # called Dana Whitlock. Showing the shape is worth the risk; the risk
        # needs saying out loud.
        "- The examples above show STYLE AND LENGTH ONLY. Never reuse their words, "
        "names, numbers, prices or brands. Write copy for the subject you were given.",
    ]
    return "\n".join(lines)


# ── The other kind of request: an image on something in a clip ──────────────
# Home's prompt box is the front door, and "put our logo on the cake in my
# video" is a sentence somebody types into it. That is not an ad — no beats, no
# copy — but it is still a sentence turned into a *named* request, so it is the
# same call with one more thing left open, as choosing the format was. What it
# can name is closed: a clip and an image from this kit, a placement from
# `overlay.PLACEMENTS`, and the object in words. Never a box: where the cake IS
# is drawn by the person looking at the frame (`overlay.py` says why).

OVERLAY_OBJECT_CHARS = 60


def _overlay_stills(kit) -> dict[str, str]:
    """Usable stills by id, with their role — what an image may be."""
    return {a.id: a.role for a in getattr(kit, "assets", {}).values()
            if getattr(a, "kind", "image") != "video" and a.usable}


def _overlay_clips(kit) -> list[str]:
    return sorted(a.id for a in getattr(kit, "assets", {}).values()
                  if getattr(a, "kind", "image") == "video" and a.usable)


def overlay_possible(kit, attached: str = "") -> bool:
    """Whether the prompt may offer the overlay reply at all: a clip, and an image to put on it."""
    clips = _overlay_clips(kit) if kit is not None else []
    return bool((clips or attached) and kit is not None and _overlay_stills(kit))


def _overlay_block(kit, attached: str = "") -> list[str]:
    """The second reply shape, as its own section with its own example.

    Its own section for the reason `_SAY_RULES` is one: a rule stated once after
    examples that contradict it is ignored, and every example above this shows
    a format and roles.
    """
    from brand import overlay as overlay_mod

    clips = _overlay_clips(kit)
    if attached and attached not in clips:
        clips.append(attached)
    stills = _overlay_stills(kit)
    lines = [
        "",
        "A DIFFERENT KIND OF REQUEST. Sometimes the person is not asking for an ad at all: "
        "they want an image stuck onto something that appears in one of their videos, and "
        "the video otherwise left exactly as it is (\"put our logo on the cake in my video\", "
        "\"stick the badge on his shirt\"). For that, reply with ONLY this object and none "
        "of the keys above:",
        '    {"overlay": {"clip": "kitchen_pour", "image": "logo_round", '
        '"object": "the cake", "placement": "on"}}',
        f"- clip: one of {', '.join(clips)}.",
        "- image: one of " + ", ".join(f"{i} ({r})" for i, r in sorted(stills.items())) + ".",
        "- object: the thing the image goes on, in the person's words, under six words.",
        f"- placement: {', '.join(overlay_mod.PLACEMENTS)}. 'on' sits it on the object, "
        "'above' and 'beside' next to it, 'fill' covers the whole object (replacing what "
        "is on a screen or a sign).",
        "- Only when the request is clearly that. Anything that wants a video MADE - copy, "
        "a hook, an offer, an ad - is the ad reply above.",
    ]
    if attached:
        lines.append(f"- The person attached the clip {attached} with this request.")
    return lines


def _overlay_reply(value, kit, attached: str, notes: list[Note]) -> dict:
    """Rebuild an overlay reply from the kit's names. Same rule as `_filter_copy`.

    An unknown clip falls back to the attached one, an unknown image to none (the
    page then asks), with a note each time. A wrong image is a visible mistake on
    a page that offers every image; a wrong clip is the whole request on the wrong
    video, so it is only ever replaced by the one the person handed over.
    """
    from brand import overlay as overlay_mod

    value = value if isinstance(value, dict) else {}
    clips = set(_overlay_clips(kit))
    if attached:
        clips.add(attached)
    stills = _overlay_stills(kit)

    clip = str(value.get("clip") or "").strip()
    if clip not in clips:
        fallback = attached or (next(iter(sorted(clips))) if len(clips) == 1 else "")
        notes.append(Note("overlay", f"the model named the clip {clip!r}, which is not in this "
                                     f"brand" + (f"; using {fallback!r}" if fallback else
                                                 "; choose one on the page")))
        clip = fallback
    image = str(value.get("image") or "").strip()
    if image not in stills:
        if image:
            notes.append(Note("overlay", f"the model named the image {image!r}, which is not in "
                                         f"this brand; choose one on the page"))
        image = ""
    placement = str(value.get("placement") or "on").strip().lower()
    if placement not in overlay_mod.PLACEMENTS:
        notes.append(Note("overlay", f"unknown placement {placement!r}; using 'on'"))
        placement = "on"
    obj = _clean_text(value.get("object") or "")[:OVERLAY_OBJECT_CHARS]
    return {"clip": clip, "image": image, "object": obj, "placement": placement}


def write_brief(topic: str, fmt=None, *, kit=None, seconds: float = 20.0,
                ratio: str = "9:16", formats=None, pack=None,
                narrate: bool = False, overlay: bool = False,
                attached: str = "") -> tuple[dict, list[Note]]:
    """A sentence about the video becomes a cast sheet the caster will accept.

    Returns the sheet and the notes about what had to be dropped from the reply.
    The sheet is a *draft for a person to edit*, which is why this returns it
    rather than casting it: the brief form is where an operator sees what the
    model wrote and changes the half they disagree with, and a button that went
    straight to a rendered timeline would put them back outside the machine.

    **`fmt=None` lets the model choose the structure too**, from `formats`. It is
    still one call — the format is the brief with one more thing left open, not a
    new kind of decision — and the choice comes back as `sheet["format"]` plus a
    `suggested format` note carrying the reason, for a picker to show
    preselected. It is a suggestion because a structure is the most consequential
    thing about a video and the cheapest thing for a person to overrule; nothing
    here casts it.

    **`overlay=True` leaves one more thing open: whether this is an ad at all.**
    Only Home asks it, only with `fmt=None`, and only when the kit has a clip and
    an image. The reply may then be `{"overlay": {...}}` instead of a sheet, and
    this returns `{"overlay": {clip, image, object, placement}, "brand": slug}` —
    names from the kit, never a box. A caller that did not ask never sees it.
    """
    from services import groq_service

    topic = (topic or "").strip()
    if not topic:
        raise AuthorError("say what the video is about first")

    choosing = fmt is None
    if choosing:
        formats = list(formats or [])
        if not formats:
            raise AuthorError("no formats to choose from")
        system = _choose_system(formats, kit, seconds, pack)
    else:
        system = _brief_system(fmt, kit, seconds, pack)
    if narrate:
        system = system + "\n" + "\n".join(_SAY_RULES)
    offer_overlay = bool(overlay and choosing and overlay_possible(kit, attached))
    if offer_overlay:
        system = system + "\n" + "\n".join(_overlay_block(kit, attached))

    reply = _ask([
        {"role": "system", "content": system},
        {"role": "user", "content": topic},
    ], BRIEF_TEMP, groq_service)

    raw = _json_object(reply)
    if not raw:
        raise AuthorError("the model did not return a JSON object")

    notes: list[Note] = []
    if offer_overlay and "overlay" in raw:
        return ({"overlay": _overlay_reply(raw["overlay"], kit, attached, notes),
                 "brand": getattr(kit, "slug", "")}, notes)
    if choosing:
        fmt = _chosen_format(raw, formats, notes)

    copy = _filter_copy(raw, fmt, notes)
    if not copy:
        raise AuthorError("the model returned nothing that fits this format's roles")

    sheet = {"format": fmt.slug, "ratio": ratio, "seconds": round(float(seconds), 2),
             "copy": copy}
    if kit is not None and getattr(kit, "slug", ""):
        sheet["brand"] = kit.slug
    if pack is not None and getattr(pack, "slug", ""):
        sheet["trend_pack"] = pack.slug
    return sheet, notes


def _chosen_format(raw: dict, formats, notes: list[Note]):
    """Which structure the model picked, resolved against the ones that exist.

    An unknown id falls back to the first format **with a note**, rather than
    raising: the copy in the same reply is usually fine, and throwing away a
    written brief over a mistyped structure name is the trade `_unwrap` already
    refused to make on the other axis. The note is what stops the fallback from
    being silent — a person is about to see the picker either way.
    """
    wanted = raw.get("format")
    match = next((f for f in formats if f.slug == wanted), None)
    if match is not None:
        why = str(raw.get("why") or "").strip()
        notes.append(Note("suggested format",
                          f"{match.label} ({match.slug})" + (f" - {why}" if why else "")))
        return match
    if wanted:
        notes.append(Note("format", f"the model chose {str(wanted)!r}, which is not a "
                                    f"format here; using {formats[0].slug!r}"))
    else:
        notes.append(Note("format", f"the model named no format; using {formats[0].slug!r}"))
    return formats[0]


def _filter_copy(raw: dict, fmt, notes: list[Note]) -> dict:
    """Rebuild `copy` from the format's roles and the templates' slots.

    Rebuilt, not validated in place. The difference matters: a validator that
    removes bad keys still passes through anything it did not think to check,
    while starting from the closed vocabulary and copying across what matches
    cannot emit a key no template reads.
    """
    out: dict = {}
    for role in fmt.roles:
        value = raw.get(role.id)
        if value is None:
            if role.min > 0:
                notes.append(Note(f"role {role.id}", "the model wrote no copy for this role"))
            continue

        blocks = value if isinstance(value, list) else [value]
        allowed = set()
        for tid in role.templates:
            entry = templates_mod.spec(tid)
            if entry:
                allowed |= set(entry["slots"])

        clean: list[dict] = []
        for index, block in enumerate(blocks[:role.max]):
            if not isinstance(block, dict):
                notes.append(Note(f"role {role.id}", f"block {index + 1} is not an object, dropped"))
                continue
            block = _unwrap(block, role)
            kept = {}
            for slot, text in block.items():
                if slot == "say":
                    # The spoken line. Not a slot — nothing draws it — so it is
                    # copied across by name rather than checked against a template.
                    if isinstance(text, str) and _clean_text(text):
                        kept["say"] = _clean_text(text)
                    continue
                if slot not in allowed:
                    notes.append(Note(f"role {role.id}",
                                      f"{slot!r} is not a slot any of its templates read, dropped"))
                    continue
                if slot == "items":
                    items = [_clean_text(v) for v in (text if isinstance(text, list) else [text])]
                    items = [v for v in items if v]
                    if items:
                        kept[slot] = items
                elif isinstance(text, (str, int, float)) and _clean_text(text):
                    kept[slot] = _clean_text(text)
            if kept:
                clean.append(kept)

        if len(blocks) > role.max:
            notes.append(Note(f"role {role.id}",
                              f"the model wrote {len(blocks)} blocks but the format takes "
                              f"{role.max} — the extra copy was dropped here"))
        if clean:
            out[role.id] = clean
    return out


def _unwrap(block: dict, role) -> dict:
    """Accept `{"hook_slam": {...}}` as well as `{...}`.

    The first real reply came back with every block nested under its template
    name, which is a *reasonable* reading of a prompt that lists shapes by their
    template id — and the prompt now shows the flat form explicitly. Handling
    both anyway, because the alternative is throwing away an otherwise perfect
    brief over an encoding choice the model was never going to be sure about,
    and because a model that is told "no template names" will still sometimes
    emit one.

    Only unwrapped when *every* key is a candidate template of this role, so a
    block that happens to have a slot called like a template is untouched.
    """
    if block and all(k in role.templates for k in block):
        merged = {}
        for value in block.values():
            if isinstance(value, dict):
                merged.update(value)
        return merged or block
    return block


# Unicode punctuation that Pillow's font fallback draws as a box or drops. The
# Studio lane hit this first — `groq_service._PUNCT_MAP` exists for the TTS and
# caption side — and a model writing "UV‑blocking" produced it here on the
# very first call. Not shared with that map: this lane wants to *keep* the em
# dash and the ellipsis, which read fine in display type and which TTS does not.
_PUNCT = str.maketrans({
    "‑": "-",   # non-breaking hyphen
    "‐": "-", "‒": "-", "–": "-",
    "‘": "'", "’": "'",
    "“": '"', "”": '"',
    " ": " ",   # non-breaking space
})


def _clean_text(value) -> str:
    return str(value).translate(_PUNCT).strip()


# ── Revision ────────────────────────────────────────────────────────────────

_REVISION_SYSTEM = """You are reviewing a short-form brand video before it renders.

You get the document as JSON: its beats, their copy, their timings, and the
linter's findings. Suggest changes that make it read better on a phone.

Reply with ONE JSON object and nothing else:
  {"notes": "one sentence on what you changed and why",
   "edits": [{"beat": "<id>", "copy": {"<slot>": "new text"}}, ...]}

An edit names one beat and may carry ONLY these keys:
  copy            an object of slot -> new text ("" removes that slot's text)
  template        a template id from the vocabulary
  bg              an asset name from the document, or "none"
  transition_out  a transition name from the vocabulary
  seconds         a new length for that beat
  say             new text for the line the narrator speaks over that beat
  drop            true, to remove the beat entirely

Rules:
- Only beat ids that appear in the document. Never invent one.
- Never edit a beat marked "locked": true. Skip it.
- You cannot add a beat or reorder beats. Those are not yours to change.
- Prefer few, high-value edits. An empty "edits" list is a valid answer if the
  document is already good.
- The total length was chosen by a person and is not yours to retarget. Use
  "seconds" only for a beat that is too short to finish arriving or too long to
  hold — never to make the whole video shorter or longer. Re-timing every beat is
  always wrong.
- Fix the linter's findings first: a beat with empty required copy renders blank,
  and two beats that say the same thing are the worst failure here.
- Never write a coordinate, a font size, a colour or a file path."""


def suggest_revision(packet: dict) -> tuple[dict, list[Note]]:
    """A described document becomes a patch. Nothing is applied here.

    The patch goes to `critique.review()`, which applies it to a *copy*, lints
    both, and keeps the better one — and then to a person, who sees each edit
    before it lands. Two gates rather than one because they catch different
    things: the linter catches a revision that measures worse, and the operator
    catches the one that measures the same and reads worse.
    """
    from services import groq_service

    reply = _ask([
        {"role": "system", "content": _REVISION_SYSTEM},
        {"role": "user", "content": json.dumps(packet, ensure_ascii=False)},
    ], REVISION_TEMP, groq_service)

    raw = _json_object(reply)
    if not raw:
        raise AuthorError("the model did not return a JSON object")

    notes: list[Note] = []
    ids = {b["id"] for b in packet.get("beats") or []}
    edits = []
    for index, edit in enumerate(raw.get("edits") or []):
        if not isinstance(edit, dict):
            notes.append(Note(f"edit {index + 1}", "is not an object, dropped"))
            continue
        bid = edit.get("beat")
        if bid not in ids:
            notes.append(Note(f"edit {index + 1}", f"names beat {bid!r}, which is not in this "
                                                   f"video — dropped"))
            continue
        kept = {k: v for k, v in edit.items() if k in critique_mod.EDIT_KEYS}
        # The same punctuation normalisation the brief gets. It has to be here
        # too rather than only there: the first critique run came back with
        # "UV-blocking" spelled with a non-breaking hyphen, and a revision is
        # copy arriving by a different door into the same fonts.
        if isinstance(kept.get("say"), str):
            kept["say"] = _clean_text(kept["say"])
        if isinstance(kept.get("copy"), dict):
            kept["copy"] = {
                slot: ([_clean_text(v) for v in text] if isinstance(text, list)
                       else _clean_text(text))
                for slot, text in kept["copy"].items()
            }
        # A mark's drift correction is a person's, not a model's. `offset` and
        # `scale` are the only numbers in the whole edit vocabulary and they mean
        # "down a bit" said by somebody looking at the frame; a model has never
        # seen where the mark landed, so a number from it is a guess that costs a
        # render to disprove. The mark itself is fair game — it is three names —
        # so the pair is stripped rather than the key refused.
        if isinstance(kept.get("mark"), dict):
            nudged = sorted(k for k in ("offset", "scale") if k in kept["mark"])
            if nudged:
                kept["mark"] = {k: v for k, v in kept["mark"].items() if k not in nudged}
                notes.append(Note(f"beat {bid}", f"mark {', '.join(nudged)} is a drift "
                                                 f"correction an operator makes while looking "
                                                 f"at the frame, dropped"))

        extra = sorted(set(edit) - set(critique_mod.EDIT_KEYS))
        if extra:
            notes.append(Note(f"beat {bid}", f"{', '.join(extra)} is not something an edit can "
                                             f"change, dropped"))
        if len(kept) > 1:      # "beat" plus at least one actual change
            edits.append(kept)

    return {"edits": edits, "notes": str(raw.get("notes") or "").strip()}, notes


# ── Reference ───────────────────────────────────────────────────────────────

# Lowest of the three. There is no creative latitude in "which of these ten
# drawings is this frame" — variety here is only disagreement with the picture.
REFERENCE_TEMP = 0.2

# What each drawing looks like *from the outside*, for a model looking at a
# frame of somebody else's video rather than writing copy for ours. Keyed by the
# catalog, so a template added without a line here fails the Phase 8 gate rather
# than silently never being offered.
SHAPE_LOOKS = {
    "hook_slam":       "one big bold line of text - an opening statement or question",
    "stat_card":       "one big number or percentage with a small label",
    "price_slash":     "an old price struck through next to a new one",
    "bullet_build":    "a short list of points appearing one after another",
    "comparison":      "two things side by side - this versus that, before and after",
    "product_callout": "the product shown with its name or a short caption",
    "quote_card":      "a quotation, review or testimonial, with who said it",
    "ranked_list":     "a numbered or ranked list - a top three, a countdown",
    "logo_sting":      "an end card: the brand's logo, maybe a call to action",
    "lower_third":     "a person on screen, with their name in a strip low in the frame",
}


def _reference_system(template_ids) -> str:
    shapes = [f'    "{tid}": {SHAPE_LOOKS[tid]}' for tid in template_ids if tid in SHAPE_LOOKS]
    return "\n".join([
        "You read the STRUCTURE of a short vertical video so it can be rebuilt as a "
        "reusable template for other brands.",
        "",
        "The image is a contact sheet: one tile per beat, in order, labelled B1, B2, ... with "
        "its time span. The beats were measured from the video's cuts. You only label them - "
        "you cannot add, remove, merge or retime a beat.",
        "",
        "For every beat give:",
        '- "role": one or two lowercase words naming the JOB the beat does, e.g. hook, '
        "problem, proof, reason, step, tip, reveal, offer, signoff. Consecutive beats doing "
        "the same job share one role.",
        '- "shape": the drawing closest to what the frame shows, one of:',
        *shapes,
        '- "bg": what fills the frame behind any text: "broll" (footage or a photo of a scene '
        'or a person), "product" (the product itself fills the frame), "none" (a flat colour '
        "or plain card).",
        '- "fg": "product" if the product sits on top of the frame as a cut-out, "logo" if a '
        'logo is the point of the beat, otherwise "none".',
        "",
        'Also give "captions": where running subtitles sit across the video - "top", '
        '"middle", "bottom" or "none" - and "why": one short sentence on the structure.',
        "",
        "Rules:",
        "- Reply with ONE compact JSON object and nothing else. No prose, no code fence:",
        '    {"captions":"bottom","why":"...","beats":[{"beat":1,"role":"hook",'
        '"shape":"hook_slam","bg":"broll","fg":"none"}]}',
        "- Exactly one entry per beat on the sheet, numbered as the sheet numbers them.",
        "- NEVER write down the words that appear on screen, the brand, or any name. Only "
        "the structure travels; the words belong to whoever made the video.",
    ])


def reference_prompt(reading: dict, guidance: str = "") -> tuple[str, str]:
    """(system, user text) for `read_reference`. Split out so the gate can check
    the prompt without a key: every catalog shape offered, every beat listed with
    its measured times, and the guidance placed after the rules as a hint."""
    lines = ["The beats, as measured:"]
    for beat in reading["beats"]:
        tail = beat.get("transition_out") or "end"
        lines.append(f"B{beat['n']}: {beat['start']:.2f}-{beat['end']:.2f}s, "
                     f"{beat['cuts'] + 1} shot(s), then {tail}")
    guidance = _clean_text(guidance or "")
    if guidance:
        lines += ["", "The operator adds this hint about what to look for. It does not "
                      "change the reply format: " + guidance[:400]]
    system = _reference_system(t["id"] for t in templates_mod.CATALOG)
    return system, "\n".join(lines)


def read_reference(sheet, reading: dict, *, guidance: str = ""):
    """A contact sheet of measured beats becomes a label per beat. Nothing is saved.

    The picture is the sheet `extract.contact_sheet` drew and the text beside it
    is the same measurement written out — so the model is *told* the times
    rather than asked for them, and a person looking at the panel sees what it
    saw.

    `guidance` is the operator's optional steer ("it is a countdown; the last
    beat is the product"). It arrives after the rules, as a hint about what to
    look for, and it cannot widen what a reply may contain: the filter below is
    the same whatever the prompt said.
    """
    from services import groq_service
    from brand import extract

    system, text = reference_prompt(reading, guidance)
    content = [{"type": "text", "text": text},
               {"type": "image_url", "image_url": {"url": extract.data_url(sheet)}}]
    reply = _ask([{"role": "system", "content": system},
                  {"role": "user", "content": content}],
                 REFERENCE_TEMP, groq_service, call=groq_service.vision)

    raw = _json_object(reply)
    if not raw:
        raise AuthorError("the model did not return a JSON object")
    notes: list[Note] = []
    labels = extract.filter_labels(raw, reading, notes, who="the model")
    why = _clean_text(raw.get("why") or "")
    if why:
        # A note, never a field of the format. It is prose about somebody else's
        # video, and the only free text that reaches a format file is a role id.
        notes.insert(0, Note("the model's reading", why[:240]))
    return labels, notes


# ── Plumbing ────────────────────────────────────────────────────────────────

def _ask(messages: list[dict], temperature: float, groq_service, call=None) -> str:
    from config import GROQ_API_KEY

    if not GROQ_API_KEY:
        raise AuthorError("no GROQ_API_KEY in .env — the AI buttons need one. "
                          "Everything else in this lane works without it.")
    try:
        reply = (call or groq_service.chat)(messages, temperature)
    except Exception as exc:                     # network, quota, bad key
        raise AuthorError(f"the model call failed: {exc}") from exc
    if not reply.strip():
        raise AuthorError("the model returned an empty reply")
    return reply


def _json_object(raw: str) -> dict:
    """Parse an object out of a reply that may be fenced or wrapped in prose.

    The same shape of leniency as `groq_service._parse_json_array`, and for the
    same reason: models fence JSON no matter how firmly the prompt says not to,
    and failing the whole call over a code fence is a bad trade.
    """
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip()).strip()
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            return {}
        try:
            parsed = json.loads(text[start:end + 1])
        except json.JSONDecodeError:
            return {}
    return parsed if isinstance(parsed, dict) else {}


def available() -> bool:
    """Whether the AI buttons should render at all. See `formats.list_formats`."""
    from config import GROQ_API_KEY

    return bool(GROQ_API_KEY)
