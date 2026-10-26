"""Digits-in-captions layer: expand numbers in a display script into spoken words.

The script the user sees — and the captions show — may contain digits
("1969", "35%", "$300,000"). The voice engine and the forced aligner need
spoken words ("nineteen sixty-nine"). expand_numbers() produces the spoken
text plus a token map; merge_alignment() collapses the aligned spoken words
back into display tokens whose timing spans the whole spoken phrase, so a
caption shows "35" exactly while "thirty five" is being said.
"""
import re
from num2words import num2words

_LEAD_PUNCT  = "\"'(["
_TRAIL_PUNCT = "\"')].,!?;:"

_ORDINAL_RE = re.compile(r"^(\d+)(st|nd|rd|th)$", re.I)
_DECIMAL_RE = re.compile(r"^\d+\.\d+$")
_INT_RE     = re.compile(r"^\d+$")


def _words(text: str) -> list[str]:
    """num2words output → clean lowercase word list (no hyphens/commas)."""
    return text.replace("-", " ").replace(",", " ").split()


def _spoken_for(core: str) -> list[str] | None:
    """Spoken words for one token core, or None if it isn't number-like."""
    if not any(ch.isdigit() for ch in core):
        return None

    # $300 / $3.5 / $300,000
    if core.startswith("$"):
        inner = core[1:].replace(",", "")
        try:
            num = float(inner) if "." in inner else int(inner)
        except ValueError:
            return None
        unit = "dollar" if num == 1 else "dollars"
        return _words(num2words(num)) + [unit]

    # 35%
    if core.endswith("%"):
        inner = core[:-1].replace(",", "")
        try:
            num = float(inner) if "." in inner else int(inner)
        except ValueError:
            return None
        return _words(num2words(num)) + ["percent"]

    # 3rd / 21st
    m = _ORDINAL_RE.match(core)
    if m:
        return _words(num2words(int(m.group(1)), to="ordinal"))

    plain = core.replace(",", "")

    # 3.5
    if _DECIMAL_RE.match(plain):
        return _words(num2words(float(plain)))

    # 1969 (years read as "nineteen sixty-nine"), other integers as cardinals
    if _INT_RE.match(plain):
        num = int(plain)
        if 1100 <= num <= 2099 and len(plain) == 4:
            return _words(num2words(num, to="year"))
        return _words(num2words(num))

    # Mixed tokens ("covid-19", "5x"): expand each digit run in place
    def _run(m: re.Match) -> str:
        return " " + " ".join(_words(num2words(int(m.group(0))))) + " "
    expanded = re.sub(r"\d+", _run, plain).split()
    return expanded if expanded else None


def expand_numbers(script: str) -> tuple[str, list[dict]]:
    """Return (spoken_text, token_map).

    token_map has one entry per display token: {"display": str, "n": int}
    where n is how many spoken words the token expanded to. Punctuation
    around a number is kept on the spoken words so sentence chunking
    (Orpheus) and prosody are unaffected.
    """
    spoken_words: list[str] = []
    token_map: list[dict] = []

    for token in script.split():
        core = token
        lead = trail = ""
        while core and core[0] in _LEAD_PUNCT:
            lead += core[0]
            core = core[1:]
        while core and core[-1] in _TRAIL_PUNCT:
            trail = core[-1] + trail
            core = core[:-1]

        expanded = _spoken_for(core) if core else None
        if expanded is None:
            spoken_words.append(token)
            token_map.append({"display": token, "n": 1})
        else:
            expanded = expanded.copy()
            expanded[0] = lead + expanded[0]
            expanded[-1] = expanded[-1] + trail
            spoken_words.extend(expanded)
            token_map.append({"display": token, "n": len(expanded)})

    return " ".join(spoken_words), token_map


def merge_alignment(words: list[dict], token_map: list[dict]) -> list[dict] | None:
    """Collapse aligned spoken words back into display tokens.

    words: [{word, start, end}] from forced alignment of the spoken text.
    Returns merged timestamps, or None when counts don't line up (the
    caller should fall back to the spoken words unmerged).
    """
    if sum(t["n"] for t in token_map) != len(words):
        return None

    merged, i = [], 0
    for t in token_map:
        span = words[i:i + t["n"]]
        i += t["n"]
        merged.append({
            "word":  t["display"].upper(),
            "start": span[0]["start"],
            "end":   span[-1]["end"],
        })
    return merged
