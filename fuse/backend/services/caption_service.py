"""Build ASS subtitle files from WhisperX word-level timestamps.

ASS (rendered by libass, which is compiled into the env's FFmpeg) replaces
the old drawtext filter chains. It supports per-word karaoke fills, inline
color/scale overrides, and fades — and keeps the ffmpeg command length
constant no matter how long the script is.
"""
import shutil
from pathlib import Path

from config import FONTS_DIR, CAPTION_FONT, VIDEO_WIDTH, VIDEO_HEIGHT

# ASS colors are &HAABBGGRR (alpha 00 = opaque, FF = invisible)
WHITE  = "&H00FFFFFF"
BLACK  = "&H00000000"
GREEN  = "&H0014FF39"   # #39FF14 spring green (Hormozi highlight)
YELLOW = "&H0000FFFF"   # #FFFF00
BOX    = "&H8C000000"   # ~45% opaque black background box

# Start a new caption group when the speaker pauses this long (seconds)
MAX_CHUNK_GAP = 0.6

_STYLE_FIELDS = (
    "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
    "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
    "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
    "Alignment, MarginL, MarginR, MarginV, Encoding"
)

# Base parameters per style; Alignment/MarginV and Fontsize are filled from
# the user's caption options (position + size) at build time.
_STYLE_PARAMS = {
    #            fontsize primary secondary outline_c back_c border outline shadow
    "hormozi":  (84,      WHITE,  WHITE,    BLACK,    BLACK, 1,     7,      3),
    "karaoke":  (76,      YELLOW, WHITE,    BLACK,    BLACK, 1,     6,      2),
    "pop":      (104,     WHITE,  WHITE,    BLACK,    BLACK, 1,     8,      3),
    "two_word": (80,      WHITE,  WHITE,    BOX,      BOX,   3,     16,     0),
}

# Vertical placement: (Alignment, MarginV). Bottom = ~82% height as before;
# middle centers vertically; top sits clear of platform UI at the top edge.
_POSITIONS = {
    "bottom": (2, 350),
    "middle": (5, 0),
    "top":    (8, 250),
}

_SIZES = {"small": 0.85, "normal": 1.0, "large": 1.15}

# uppercase: timestamps keep the words' own case; the burned-in styles have
# always been ALL CAPS, so that stays the default and plain-case is opt-in.
DEFAULT_OPTIONS = {"position": "bottom", "size": "normal", "highlight": None, "uppercase": True}

# Every number above is tuned for Studio's 1080x1920 frame. A captioned upload
# can be any shape, so build_ass() scales them: type and strokes by the frame's
# AREA (a landscape 1080p frame keeps the same type size as a vertical one —
# scaling by height alone made it unreadably small), margins by their own axis.
BASE_CANVAS = (VIDEO_WIDTH, VIDEO_HEIGHT)


def _hex_to_ass(hex_color: str) -> str:
    """#RRGGBB → ASS &H00BBGGRR."""
    h = hex_color.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H00{b}{g}{r}".upper()


def _resolve_options(options: dict | None) -> dict:
    opts = {**DEFAULT_OPTIONS, **(options or {})}
    if opts["position"] not in _POSITIONS:
        opts["position"] = "bottom"
    if opts["size"] not in _SIZES:
        opts["size"] = "normal"
    if opts["highlight"] and not str(opts["highlight"]).startswith("#"):
        opts["highlight"] = None
    opts["uppercase"] = bool(opts.get("uppercase", True))
    return opts


def _style_line(style: str, opts: dict, canvas: tuple[int, int] = BASE_CANVAS) -> str:
    size, primary, secondary, outline_c, back_c, border, outline, shadow = _STYLE_PARAMS[style]
    w, h = canvas
    k = ((w * h) / (BASE_CANVAS[0] * BASE_CANVAS[1])) ** 0.5
    fontsize = int(round(size * _SIZES[opts["size"]] * k))
    align, margin_v = _POSITIONS[opts["position"]]
    margin_v = int(round(margin_v * h / BASE_CANVAS[1]))
    margin_lr = int(round(60 * w / BASE_CANVAS[0]))
    outline = round(outline * k, 1)
    shadow = round(shadow * k, 1)
    # Karaoke fills toward PrimaryColour, so the highlight IS the primary there
    if style == "karaoke" and opts["highlight"]:
        primary = _hex_to_ass(opts["highlight"])
    return (
        f"Style: Cap,{CAPTION_FONT},{fontsize},{primary},{secondary},{outline_c},{back_c},"
        f"-1,0,0,0,100,100,0,0,{border},{outline},{shadow},{align},{margin_lr},{margin_lr},{margin_v},1"
    )


def _ts(seconds: float) -> str:
    """Format seconds as ASS timestamp h:mm:ss.cs."""
    total_cs = max(int(round(seconds * 100)), 0)
    h, rem = divmod(total_cs, 360000)
    m, rem = divmod(rem, 6000)
    s, cs = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _esc(text: str) -> str:
    """Neutralize characters that ASS treats as markup."""
    return text.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")


def _chunks(words: list[dict], max_words: int, max_chars: int) -> list[list[dict]]:
    """Group words into caption lines, breaking on count, width, or long pauses."""
    chunks, cur, cur_len = [], [], 0
    for w in words:
        too_many  = len(cur) >= max_words
        too_wide  = cur_len + 1 + len(w["word"]) > max_chars
        big_pause = bool(cur) and (w["start"] - cur[-1]["end"] > MAX_CHUNK_GAP)
        if cur and (too_many or too_wide or big_pause):
            chunks.append(cur)
            cur, cur_len = [], 0
        cur.append(w)
        cur_len += len(w["word"]) + (1 if cur_len else 0)
    if cur:
        chunks.append(cur)
    return chunks


def _display_ends(chunks: list[list[dict]]) -> list[float]:
    """Keep each caption on screen until the next one appears (unless a long pause)."""
    ends = []
    for i, chunk in enumerate(chunks):
        end = chunk[-1]["end"]
        if i + 1 < len(chunks) and chunks[i + 1][0]["start"] - end <= MAX_CHUNK_GAP:
            end = chunks[i + 1][0]["start"]
        ends.append(end)
    return ends


def _dialogue(start: float, end: float, text: str) -> str:
    return f"Dialogue: 0,{_ts(start)},{_ts(end)},Cap,,0,0,0,,{text}"


def _events_hormozi(words: list[dict], opts: dict) -> list[str]:
    """3-word groups; the currently spoken word is highlighted and slightly enlarged."""
    highlight = _hex_to_ass(opts["highlight"]) if opts["highlight"] else GREEN
    events = []
    chunks = _chunks(words, max_words=3, max_chars=16)
    ends = _display_ends(chunks)
    for chunk, chunk_end in zip(chunks, ends):
        for i, w in enumerate(chunk):
            start = w["start"]
            end   = chunk[i + 1]["start"] if i + 1 < len(chunk) else chunk_end
            if end <= start:
                continue
            parts = []
            for j, cw in enumerate(chunk):
                t = _esc(cw["word"])
                if j == i:
                    parts.append(rf"{{\1c{highlight}&\fscx112\fscy112}}{t}{{\r}}")
                else:
                    parts.append(t)
            fade = r"{\fad(50,0)}" if i == 0 else ""
            events.append(_dialogue(start, end, fade + " ".join(parts)))
    return events


def _events_karaoke(words: list[dict], opts: dict) -> list[str]:
    """4-word groups; words fill from white to yellow as they are spoken."""
    events = []
    chunks = _chunks(words, max_words=4, max_chars=22)
    ends = _display_ends(chunks)
    for chunk, chunk_end in zip(chunks, ends):
        parts = []
        for i, w in enumerate(chunk):
            until = chunk[i + 1]["start"] if i + 1 < len(chunk) else chunk[-1]["end"]
            dur_cs = max(int(round((until - w["start"]) * 100)), 1)
            parts.append(rf"{{\k{dur_cs}}}{_esc(w['word'])}")
        text = r"{\fad(50,0)}" + " ".join(parts)
        events.append(_dialogue(chunk[0]["start"], chunk_end, text))
    return events


def _events_pop(words: list[dict], opts: dict) -> list[str]:
    """One word at a time with a scale-up bounce on entry."""
    events = []
    anim = r"{\fscx70\fscy70\t(0,90,\fscx112\fscy112)\t(90,150,\fscx100\fscy100)}"
    for i, w in enumerate(words):
        start, end = w["start"], w["end"]
        if i + 1 < len(words) and words[i + 1]["start"] - end <= MAX_CHUNK_GAP:
            end = words[i + 1]["start"]
        if end <= start:
            continue
        events.append(_dialogue(start, end, anim + _esc(w["word"])))
    return events


def _events_two_word(words: list[dict], opts: dict) -> list[str]:
    """Two-word groups on a soft black box — the clean/readable option."""
    events = []
    chunks = _chunks(words, max_words=2, max_chars=24)
    ends = _display_ends(chunks)
    for chunk, chunk_end in zip(chunks, ends):
        text = r"{\fad(40,0)}" + " ".join(_esc(w["word"]) for w in chunk)
        events.append(_dialogue(chunk[0]["start"], chunk_end, text))
    return events


_BUILDERS = {
    "hormozi":  _events_hormozi,
    "karaoke":  _events_karaoke,
    "pop":      _events_pop,
    "two_word": _events_two_word,
}


def build_ass(words: list[dict], style: str, out_path: Path, options: dict | None = None,
              canvas: tuple[int, int] = BASE_CANVAS) -> Path:
    """Write the .ass subtitle file for the given style, timestamps, and options.

    options: { position: bottom|middle|top, size: small|normal|large,
               highlight: '#RRGGBB' or None, uppercase: bool } — all optional.
    canvas: the frame the captions burn into, (width, height). PlayRes must
    match it, or libass stretches the text to the video's aspect.
    """
    if style not in _BUILDERS:
        raise ValueError(f"Unknown caption style: {style}")
    opts = _resolve_options(options)
    if opts["uppercase"]:
        words = [{**w, "word": w["word"].upper()} for w in words]

    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {canvas[0]}\n"
        f"PlayResY: {canvas[1]}\n"
        "WrapStyle: 2\n"
        "ScaledBorderAndShadow: yes\n"
        "\n"
        "[V4+ Styles]\n"
        f"{_STYLE_FIELDS}\n"
        f"{_style_line(style, opts, canvas)}\n"
        "\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    events = _BUILDERS[style](words, opts)
    out_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return out_path


# ── Caption files (SRT / WebVTT) ─────────────────────────────────────────────
# Uploaded to YouTube/TikTok or dropped into an editor, so they follow ordinary
# subtitle conventions rather than a burned-in style's 1-3 word groups: phrases
# of up to ~42 characters, broken at sentence ends and at the speaker's pauses.
SUB_MAX_WORDS = 8
SUB_MAX_CHARS = 42
_SENTENCE_END = (".", "?", "!", "…")


def subtitle_lines(words: list[dict]) -> list[dict]:
    """Group words into readable subtitle phrases: [{start, end, text}]."""
    lines, cur = [], []
    for w in words:
        if cur:
            width = len(" ".join(x["word"] for x in cur)) + 1 + len(w["word"])
            if (len(cur) >= SUB_MAX_WORDS or width > SUB_MAX_CHARS
                    or w["start"] - cur[-1]["end"] > MAX_CHUNK_GAP
                    or cur[-1]["word"].endswith(_SENTENCE_END)):
                lines.append(cur)
                cur = []
        cur.append(w)
    if cur:
        lines.append(cur)
    out = []
    for i, line in enumerate(lines):
        end = line[-1]["end"]
        # Hold to the next line across a short gap, like the burned-in styles
        if i + 1 < len(lines) and lines[i + 1][0]["start"] - end <= MAX_CHUNK_GAP:
            end = lines[i + 1][0]["start"]
        out.append({
            "start": line[0]["start"],
            "end":   max(end, line[0]["start"] + 0.2),
            "text":  " ".join(w["word"] for w in line),
        })
    return out


def _clock(seconds: float, sep: str) -> str:
    ms = max(int(round(seconds * 1000)), 0)
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def build_srt(words: list[dict], uppercase: bool = False) -> str:
    rows = []
    for i, ln in enumerate(subtitle_lines(words), 1):
        text = ln["text"].upper() if uppercase else ln["text"]
        rows.append(f"{i}\n{_clock(ln['start'], ',')} --> {_clock(ln['end'], ',')}\n{text}\n")
    return "\n".join(rows)


def build_vtt(words: list[dict], uppercase: bool = False) -> str:
    rows = ["WEBVTT", ""]
    for ln in subtitle_lines(words):
        text = ln["text"].upper() if uppercase else ln["text"]
        rows.append(f"{_clock(ln['start'], '.')} --> {_clock(ln['end'], '.')}\n{text}\n")
    return "\n".join(rows)


def ensure_fonts() -> Path:
    """Make sure assets/fonts has at least one usable font; returns the fonts dir.

    Falls back to copying Arial Black / Arial Bold from the Windows fonts
    folder so captions render even before the user drops in a custom font.
    """
    FONTS_DIR.mkdir(parents=True, exist_ok=True)
    has_font = any(FONTS_DIR.glob("*.ttf")) or any(FONTS_DIR.glob("*.otf"))
    if not has_font:
        win_fonts = Path("C:/Windows/Fonts")
        for name in ("ariblk.ttf", "arialbd.ttf"):
            src = win_fonts / name
            if src.exists():
                shutil.copy2(src, FONTS_DIR / name)
    return FONTS_DIR
