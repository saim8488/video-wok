"""
Turning a narrated script into timed beats.

A beat is one chunk of narration plus the visual that accompanies it. The
narration is authoritative: word timings come from WhisperX forced alignment,
so a beat's span is measured, not guessed, and the animation lands on the words
it illustrates.

WHY THE SPLIT IS DETERMINISTIC: the obvious design is to ask the LLM to return
beats with their narration text, but then the text has to be matched back
against the script to find its timing — and a model that paraphrases by one word
breaks the mapping. Instead the script is split here, by sentence, and the model
only ever chooses a template and fills its slots for a beat it is handed. The
timing path never depends on the model reproducing anything verbatim.
"""
import math
import re

# A beat shorter than this reads as a flash; longer and one visual has to carry
# too much narration. Sentences are grouped until they clear the minimum.
MIN_BEAT_SECONDS = 3.0
MAX_BEAT_SECONDS = 9.0

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


def split_sentences(script: str) -> list[str]:
    return [s.strip() for s in _SENTENCE_SPLIT.split(script.strip()) if s.strip()]


def _normalise(token: str) -> str:
    """Compare form for a word: case- and punctuation-insensitive."""
    return re.sub(r"[^A-Z0-9']", "", token.upper())


def sentence_spans(sentences: list[str], words: list[dict]) -> list[tuple[float, float]]:
    """
    (start, end) for each sentence, from the aligned word list.

    timestamps.json holds one entry per script token in script order (that is
    what forced alignment produces, and merge_alignment collapses number spans
    back to display tokens), so the mapping is positional. A cursor walks the
    word list and tolerates the odd token that does not match — resynchronising
    on the next agreement — because a hard requirement of exact equality would
    turn one stray token into a total failure.
    """
    spans: list[tuple[float, float]] = []
    cursor = 0
    total = len(words)

    for sentence in sentences:
        tokens = sentence.split()
        if cursor >= total:
            # Ran out of alignment before running out of script: pin the
            # remaining sentences to the end rather than inventing times.
            last = words[-1]["end"] if words else 0.0
            spans.append((last, last))
            continue

        start = float(words[cursor]["start"])
        end = start
        for token in tokens:
            if cursor >= total:
                break
            # Resync: if the expected token does not match, look a little way
            # ahead before giving up on it.
            if _normalise(words[cursor]["word"]) != _normalise(token):
                for lookahead in range(1, min(4, total - cursor)):
                    if _normalise(words[cursor + lookahead]["word"]) == _normalise(token):
                        cursor += lookahead
                        break
            end = float(words[cursor]["end"])
            cursor += 1
        spans.append((start, max(end, start)))

    return spans


def build_beats(script: str, words: list[dict], duration: float,
                tail: float = 1.5,
                min_seconds: float = MIN_BEAT_SECONDS,
                max_seconds: float = MAX_BEAT_SECONDS) -> list[dict]:
    """
    Group the script into timed beats covering the whole video.

    Beats are contiguous and gapless: each one ends where the next begins, the
    first starts at 0.0, and the last runs to duration + tail. Anything else
    leaves a hole in the background, and a hole in the background is a black
    frame in the finished video.

    Returns [{index, text, start, end, duration}].
    """
    sentences = split_sentences(script)
    if not sentences:
        return []
    if not words:
        # No alignment (shouldn't happen in the pipeline, but the harness and
        # any re-run before step 4 can hit it): fall back to an even split.
        per = duration / len(sentences)
        spans = [(i * per, (i + 1) * per) for i in range(len(sentences))]
    else:
        spans = sentence_spans(sentences, words)

    groups: list[dict] = []
    current: dict | None = None
    for sentence, (start, end) in zip(sentences, spans):
        if current is None:
            current = {"text": sentence, "start": start, "end": end}
        else:
            # Starting a new group instead would produce a beat shorter than the
            # minimum; extending past the maximum is the lesser evil, and the
            # flush below keeps that rare.
            current["text"] += " " + sentence
            current["end"] = end
        if (current["end"] - current["start"]) >= min_seconds:
            groups.append(current)
            current = None

    if current is not None:
        # A trailing remainder too short to stand alone joins the previous beat.
        if groups:
            groups[-1]["text"] += " " + current["text"]
            groups[-1]["end"] = current["end"]
        else:
            groups.append(current)

    # Close the gaps: each beat starts exactly where the previous ended, the
    # first at zero, and the last covers the tail the compose step expects.
    total = duration + tail
    for i, group in enumerate(groups):
        group["start"] = 0.0 if i == 0 else groups[i - 1]["end"]
    for i, group in enumerate(groups[:-1]):
        group["end"] = max(group["end"], group["start"] + 0.5)
    groups[-1]["end"] = total

    beats = []
    for i, group in enumerate(groups):
        length = round(group["end"] - group["start"], 3)
        beats.append({
            "index": i,
            "text": group["text"],
            "start": round(group["start"], 3),
            "end": round(group["end"], 3),
            "duration": length,
        })
    return beats


def beat_count(duration: float) -> int:
    """Roughly how many beats a video of this length wants — for UI estimates."""
    return max(1, int(duration / ((MIN_BEAT_SECONDS + MAX_BEAT_SECONDS) / 2)))


# ── Template catalog ─────────────────────────────────────────────────────────
# Mirrors manim_scenes/templates.py TEMPLATES, but as plain data: this module is
# imported by the router and the LLM layer, and pulling in manim (and its cairo
# stack) just to read a list of key names would be absurd. manim_probe asserts
# the two stay in sync, since drift here means the model is offered a template
# that no longer exists.
#
# THERE IS NO PROSE TEMPLATE. The pipeline burns word-by-word captions over the
# background, so a card of sentences shows the viewer the same words twice — it
# reads as a broken slide. Text-only beats were removed outright rather than
# discouraged in the prompt, because a template that exists will eventually get
# picked. Short labels on a drawn visual are fine: they name the object, they sit
# at the top, and they are not what the narrator is saying.
TEMPLATE_CATALOG = {
    "FormulaBeat": {
        "required": ["formula"],
        "optional": ["title", "caption", "emphasise"],
        "use": "One equation, revealed. `formula` is LaTeX without dollar signs. "
               "`emphasise` true draws a box around it.",
    },
    "FormulaTransformBeat": {
        "required": ["from", "to"],
        "optional": ["title"],
        "use": "One equation becoming another — a derivation step. Both LaTeX. "
               "Use when the narration describes a rearrangement or substitution.",
    },
    "PlotBeat": {
        "required": ["expression"],
        "optional": ["title", "x_range", "label"],
        "use": "A function drawn on axes. `expression` is Python in one variable x "
               "(e.g. 'exp(x) - 1', 'sin(x)/x'). `x_range` is [min, max]. "
               "`label` is LaTeX shown under the axes.",
    },
    "NumberLineBeat": {
        "required": ["x_range"],
        "optional": ["title", "from", "to", "marks"],
        "use": "A number line with a dot travelling along it. For convergence, "
               "ranges, or counting arguments. `marks` is a list of numbers to dot.",
    },
    "CodeBeat": {
        "required": ["code"],
        "optional": ["title", "language", "highlight_line", "line_numbers"],
        "use": "A short code block, 8 lines maximum. `highlight_line` is 1-based.",
    },
    "DiagramBeat": {
        "required": ["nodes"],
        "optional": ["title"],
        "use": "A strictly linear top-to-bottom chain of boxes — only for genuine "
               "sequential pipelines or stages. Never use it to link abstract "
               "concepts, and never when the beat is about numbers, shapes, "
               "functions or sets. If the structure branches, use GraphBeat.",
    },
    "BarChartBeat": {
        "required": ["values"],
        "optional": ["title", "names"],
        "use": "Magnitude comparison. `values` numbers, `names` their labels.",
    },
    "NumberGridBeat": {
        "required": ["highlight"],
        "optional": ["title", "count", "columns", "start", "label"],
        "use": "Integers laid out in a grid, with `highlight` (a list of numbers) "
               "picked out in colour. THE template for divisibility, primes, "
               "multiples, residues mod n, sieves, and any 'which numbers have this "
               "property' beat. `count` how many, `start` the first (default 1).",
    },
    "AreaUnderCurveBeat": {
        "required": ["expression"],
        "optional": ["title", "x_range", "area_range", "riemann", "label"],
        "use": "A function with the area beneath it shaded — integrals, accumulated "
               "totals, probability under a density. Set `riemann` to a number to "
               "show that many rectangles collapsing into the exact area.",
    },
    "GridTransformBeat": {
        "required": ["matrix"],
        "optional": ["title", "label"],
        "use": "A 2x2 `matrix` [[a,b],[c,d]] applied to the coordinate plane, with the "
               "basis vectors moving. THE template for linear transformations, "
               "shears, rotations, scaling, determinants, eigenvectors.",
    },
    "UnitCircleBeat": {
        "required": ["angle"],
        "optional": ["title", "angle_label", "show_sin", "show_cos"],
        "use": "The unit circle with an angle in degrees and its sine/cosine legs. "
               "For trigonometry, radians, rotation, periodicity.",
    },
    "PolygonBeat": {
        "required": ["vertices"],
        "optional": ["title", "side_labels", "fill"],
        "use": "A shape from `vertices` ([[x,y],...]) with optional LaTeX "
               "`side_labels` per edge. For geometry: triangles, right angles, "
               "Pythagoras, areas, tilings.",
    },
    "GraphBeat": {
        "required": ["nodes", "edges"],
        "optional": ["title", "layout"],
        "use": "Nodes and edges in a real layout — trees, networks, state machines, "
               "anything with branching or cycles. `edges` are pairs of node indices. "
               "`layout` is circular, tree or spring. Use this instead of DiagramBeat "
               "whenever the structure is not a single straight line.",
    },
    "ConvergenceBeat": {
        "required": ["values"],
        "optional": ["title", "limit", "limit_label"],
        "use": "Successive `values` landing on a number line as they close in on "
               "`limit`. For sequences, series partial sums, iteration, "
               "approximations getting better.",
    },
    "VennBeat": {
        "required": ["sets"],
        "optional": ["title", "caption", "highlight_intersection"],
        "use": "Two or three overlapping circles from `sets` (short names), with the "
               "overlap called out. For set theory, logic, conditional probability, "
               "classification, 'both of these at once'.",
    },
    "MatrixBeat": {
        "required": ["matrix"],
        "optional": ["title", "highlight_row", "highlight_column", "label"],
        "use": "An actual matrix or vector written out, with a row or column picked "
               "out (1-based). For systems of equations, transformations written "
               "down, dot products, tables of coefficients.",
    },
    "TimelineBeat": {
        "required": ["steps"],
        "optional": ["title", "marks"],
        "use": "A vertical spine with markers and side labels — algorithm steps, a "
               "process over time, history, stages of a proof. `marks` are optional "
               "short left-hand labels (years, step numbers, complexities).",
    },
    "ComparisonBeat": {
        "required": ["left", "right"],
        "optional": ["title"],
        "use": "Two stacked panels contrasting two things. Each of `left`/`right` is "
               "an object {heading, body, math}: set `math` true when `body` is "
               "LaTeX. For naive vs clever, before vs after, O(n^2) vs O(n log n).",
    },
}


# Rendered when nothing better is available. Not offered to the model — filler
# is never a legitimate choice, only a last resort — so it lives outside the
# catalog, and manim_probe accounts for it when checking the two lists agree.
FALLBACK_TEMPLATE = "AmbientBeat"


def fallback_spec(beat: dict) -> dict:
    """
    A beat that always renders, carrying no text.

    Every path that cannot produce a valid spec ends here rather than failing the
    video. It used to put the narration on screen as prose, which was the worst
    thing in the first real render: the captions were already showing those exact
    words underneath it. Quiet abstract motion says nothing, and saying nothing
    beats saying it twice.

    `variant` comes from the beat index so consecutive fallbacks differ — two
    identical ambient beats would hash the same in verify_segments() and read as
    a beat that never made it to screen.
    """
    return {"template": FALLBACK_TEMPLATE, "variant": int(beat.get("index", 0))}


# Unicode punctuation models like to emit. The script path normalises this in
# groq_service._clean_script, but beat specs never pass through it — and Pango
# and LaTeX disagree about several of these characters.
_PUNCT_MAP = str.maketrans({
    "‑": "-", "–": "-", "—": " - ",
    "‘": "'", "’": "'",
    "“": '"', "”": '"',
    "…": "...",
})


def _sanitise(value):
    """Normalise punctuation in every string a spec carries, at any depth."""
    if isinstance(value, str):
        return value.translate(_PUNCT_MAP)
    if isinstance(value, list):
        return [_sanitise(v) for v in value]
    if isinstance(value, dict):
        return {k: _sanitise(v) for k, v in value.items()}
    return value


# Slots that must hold numbers. A model reaches for prose in them constantly —
# "limit": "∞", "angle": "theta", "count": "all of them" — and a template that
# calls float() on that dies mid-render, costing the whole beat. Coercing here
# costs nothing and turns a failed beat into a slightly plainer one.
_NUMERIC_SCALARS = {"limit", "angle", "count", "columns", "start", "riemann",
                    "highlight_row", "highlight_column"}
_NUMERIC_LISTS = {"values", "highlight", "x_range", "area_range", "marks"}
_NUMERIC_GRIDS = {"vertices", "matrix"}

_EXPR_NAMES = {
    "sin", "cos", "tan", "asin", "acos", "atan", "sinh", "cosh", "tanh",
    "exp", "log", "log2", "log10", "sqrt", "floor", "ceil", "pi", "e",
    "abs", "min", "max", "pow", "x",
}


def _is_number(value) -> bool:
    if isinstance(value, bool):
        return False
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _expression_ok(expression) -> bool:
    """Whether a spec's function string is a real one-variable expression.

    Models write 'sum(1/k)' or '1/n' — valid-looking maths that is not valid
    Python in x, and which raises NameError deep inside Manim's plotting rather
    than anywhere useful. Compiling it and evaluating a few sample points here
    is the cheapest possible place to find that out.
    """
    if not isinstance(expression, str) or not expression.strip():
        return False
    try:
        code = compile(expression, "<beat-expression>", "eval")
    except (SyntaxError, ValueError):
        return False
    if not set(code.co_names) <= _EXPR_NAMES:
        return False
    import math as _math
    namespace = {n: getattr(_math, n) for n in dir(_math) if not n.startswith("_")}
    namespace.update(abs=abs, min=min, max=max, pow=pow)
    for sample in (-1.5, 0.5, 2.0):
        try:
            result = eval(code, {"__builtins__": {}}, {**namespace, "x": sample})
        except (ValueError, ZeroDivisionError, OverflowError):
            continue          # a pole at one sample is fine, not a broken formula
        except Exception:     # noqa: BLE001 — NameError, TypeError, anything else
            return False
        if not isinstance(result, (int, float)):
            return False
    return True


def _coerce_numbers(spec: dict) -> dict:
    """Drop or repair every numeric slot that does not hold a number."""
    out = {}
    for key, value in spec.items():
        if key in _NUMERIC_SCALARS:
            if _is_number(value):
                out[key] = float(value)
            continue                      # drop it; templates all have defaults
        if key in _NUMERIC_LISTS:
            kept = [float(v) for v in value if _is_number(v)] if isinstance(value, list) else []
            if kept:
                out[key] = kept
            continue
        if key in _NUMERIC_GRIDS:
            rows = []
            for row in value if isinstance(value, list) else []:
                if isinstance(row, list) and all(_is_number(v) for v in row) and row:
                    rows.append([float(v) for v in row])
            if rows:
                out[key] = rows
            continue
        out[key] = value
    return out


def validate_spec(spec, beat: dict) -> dict:
    """Return `spec` if it is usable, otherwise the fallback. Never raises."""
    if not isinstance(spec, dict):
        return fallback_spec(beat)
    spec = _sanitise(spec)
    template = spec.get("template")
    entry = TEMPLATE_CATALOG.get(template)
    if entry is None:
        return fallback_spec(beat)

    spec = _coerce_numbers(spec)

    # An unusable function string is worth rejecting outright rather than
    # plotting something wrong — a misleading curve is worse than a text card.
    if "expression" in entry["required"] and not _expression_ok(spec.get("expression")):
        return fallback_spec(beat)

    # Required keys are checked AFTER coercion, so a slot whose only content was
    # unusable ("limit": "∞", "values": ["lots"]) correctly reads as missing.
    for key in entry["required"]:
        value = spec.get(key)
        if value is None or (isinstance(value, (str, list)) and len(value) == 0):
            return fallback_spec(beat)

    allowed = {"template", "duration", "variant",
               *entry["required"], *entry["optional"]}
    return {k: v for k, v in spec.items() if k in allowed}
