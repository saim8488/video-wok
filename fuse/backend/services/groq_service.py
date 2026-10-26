import re
from groq import Groq
from config import (
    GROQ_API_KEY, GROQ_MODEL, GROQ_FALLBACK_MODEL,
    GROQ_TEMP_SCRIPT, GROQ_TEMP_PROMPT, SCRIPT_MAX_RETRIES,
)

client = Groq(api_key=GROQ_API_KEY)

# ── Tone presets ─────────────────────────────────────────────────────────────
# Each tone swaps only the VOICE block of the system prompt; structure and
# TTS-safety rules stay identical.
TONES = {
    "documentary": {
        "label": "Calm Documentary",
        "voice": (
            "Calm. Precise. Quietly awestruck. You sound like a brilliant friend "
            "who just read something that broke their brain and is explaining it "
            "slowly, because it matters. No hype words, no exclamation marks — "
            "the facts carry all the energy."
        ),
    },
    "intrigue": {
        "label": "Dark Intrigue",
        "voice": (
            "Low, measured, conspiratorial. You sound like someone sharing a "
            "secret most people were never told. Build unease with short "
            "declarative sentences and questions that pull the viewer deeper. "
            "The intrigue must come from true but little-known facts — never "
            "invent a conspiracy or imply a cover-up that does not exist."
        ),
    },
    # The explainer voice exists for the Manim path: the other three are
    # shorts-narrator personas built around intrigue, which is exactly wrong for
    # a maths or CS idea you are trying to actually land in sixty seconds.
    "explainer": {
        "label": "Maths / CS Explainer",
        "voice": (
            "Clear, curious, unhurried. You sound like someone who finds this "
            "genuinely delightful and wants the viewer to see it too — building "
            "one idea, in order, from something they already know. Prefer the "
            "concrete picture before the formal statement. No hype words, no "
            "drama, no rhetorical questions stacked on each other.\n"
            "CRITICAL — THE IDEA MUST LAND INSIDE THIS SCRIPT. Never tease a "
            "longer video, never say 'more on that later', 'part two', 'stay "
            "tuned', or 'that's a story for another time'. Never end on an open "
            "question or a cliffhanger. The final line delivers the payoff the "
            "script has been building to, and the viewer leaves understanding "
            "one complete thing."
        ),
    },
    "hype": {
        "label": "High Energy",
        "voice": (
            "Fast, punchy, electric. Every line lands like a jab. Bold claims — "
            "but every single one backed by a real fact. Confidence, not "
            "screaming: energy comes from pace and specificity, not from "
            "exclamation marks or hype words."
        ),
    },
}

# ── Word-count targets ───────────────────────────────────────────────────────
# TTS runs at speed 0.85, which lands around 115-125 spoken words per minute.
LENGTH_TARGETS = {
    "15": (26, 32),
    "30": (55, 65),
    "60": (105, 120),
    "90": (165, 185),
}


SCRIPT_SYSTEM_PROMPT = """You are a world-class short-form scriptwriter for narrated vertical videos. Your scripts feel like Kurzgesagt compressed into {length}.

BEFORE WRITING — think through these silently, never output them:
1. What is the single most counterintuitive or shocking TRUE fact about this topic?
2. What specific real number, name, year, or measurement makes it undeniable?
3. What does the average person wrongly believe about this topic?
4. What real-world consequence makes it personally relevant to the viewer?
5. Which direct-address opener fits best: "Did you know" / "Have you ever wondered" / "Have you ever thought about" / "What if I told you" / "Ever noticed"?
6. Which ending fits: quiet reflection / comment-bait question / cliffhanger tease?

═══ STRUCTURE ═══

1. HOOK (1-2 sentences)
  - OPEN WITH A DIRECT-ADDRESS QUESTION PHRASE. Use one of these openers, or a
    close variant, as the very first words of the script:
      "Did you know" / "Have you ever wondered" / "Have you ever thought about"
      / "What if I told you" / "Ever noticed"
  - Vary the opener between scripts — do not default to "Did you know" every time
  - The question must land on the single most counterintuitive TRUE fact, stated
    with a real number, name, year, or measurement. "Did you know your bones are
    dissolving right now?" works. "Did you know space is amazing?" does not.
  - Follow the question immediately with the concrete payoff — never leave the
    hook hanging on vague intrigue
  - The topic itself must earn the hook — no manufactured drama

2. BUILD (3-6 sentences)
  - Each sentence adds a new layer: surface, then deeper, then deeper
  - Every sentence must contain real information — zero transition filler
  - Use contrast: "Not X. Y."
  - Include at least one precise real-world anchor: a name, a number, a year, a place

3. PEAK (1-2 sentences)
  - The fact that makes them stare at the wall
  - It must be the natural conclusion of the build, not a random shock

4. ENDING — pick what the script earned:
  - Profound topic: one quiet reflection line, no call to action
  - Shareable fact: a short question that begs a comment
  - Bigger question opened: a one-line cliffhanger

═══ HARD RULES — THE TEXT IS FED DIRECTLY TO A VOICE ENGINE ═══
- Output ONLY the spoken words. No titles, no labels, no quotes around the script, no markdown, no emojis, no hashtags.
- Never use brackets or stage directions like [gasps], [pause], (beat). They will be read out loud.
- Write numbers as plain digits: "1969", "300,000", "35%", "$5". The system expands them into spoken words automatically, and captions keep the digit form. Spell out full unit names ("kilometers per second", never "km/s") — no unit abbreviations anywhere.
- Acronyms only if they are spoken as words or letters people know: NASA is fine, mRNA is fine, km/h is not.
- Max twelve words per sentence. Short sentences are pauses — use them.
- Zero filler words: "actually", "literally", "basically", "you know", "so".
- Facts must be real and verifiable. Never invent statistics, names, or numbers. If you don't know a precise figure, use a true conceptual statement instead.
- Specific beats vague every time.

═══ VOICE ═══
{voice}

═══ EXAMPLE (sixty-second script, for structure and rhythm — never reuse its topic or phrasing) ═══
Did you know your bones are constantly disappearing? Right now, cells called osteoclasts are dissolving your skeleton from the inside. That sounds terrifying. It is how you survive. Every year, about ten percent of your skeleton is demolished and rebuilt. Every ten years, you walk around in an almost entirely new frame. But there is a catch. After age thirty, demolition starts winning. You lose bone faster than you rebuild it. Astronauts lose it ten times faster than that. Six months in space costs them a decade of skeleton. That is why they exercise two hours every single day up there. Gravity is not just holding you down. It is holding you together.

═══ LENGTH ═══
The script must be spoken in {length}. Write between {lo} and {hi} words. Scripts outside this range are rejected."""


VIDEO_PROMPT_SYSTEM = """Write a cinematic AI video generation prompt. Output ONLY the prompt, nothing else.
Rules:
- No people, no faces, no text in video
- Vertical 9:16 format
- Ultra realistic 4K
- Slow motion + dramatic zooms
- Visually matches the script topic
- 2-3 sentences max"""


# Scene prompts feed SDXL, not a video model — hence still-image language
# ("wide shot", "volumetric light") instead of camera motion, which the Ken
# Burns pass adds afterwards.
SCENE_PROMPTS_SYSTEM = """You write image prompts for the background stills of a narrated vertical video.

You will be given a script and a number N. Walk through the script start to finish and write exactly N prompts, one per line, numbered "1." to "N.". Each prompt covers the part of the script it lines up with, so the visuals track what is being said.

Rules for every prompt:
- Describe a STILL photograph or render, never camera movement
- No people's faces, no readable text, no logos
- Vertical 9:16 composition with the subject off-centre so captions can sit over it
- Concrete and specific: subject, setting, lighting, mood, colour palette
- Cinematic and photoreal unless the topic is clearly abstract
- One sentence, roughly 20-35 words
- Keep a consistent visual style across all N so the video feels like one piece

Output ONLY the numbered lines."""


def _target_for(length: str) -> tuple[int, int]:
    for key, bounds in LENGTH_TARGETS.items():
        if key in length:
            return bounds
    return LENGTH_TARGETS["60"]


def chat(messages: list[dict], temperature: float = 0.7) -> str:
    """The shared model call: one client, one fallback. Not a pipeline step.

    Public so `brand/author.py` can use it. The brand lane deliberately shares no
    Studio *services* — but this is the same class of thing as `config` and
    `progress_service`, which it already shares: infrastructure with no opinion
    about what is being generated. Duplicating the client and its fallback would
    mean a model change had two homes and one of them would go stale.
    """
    return _chat(messages, temperature)


def vision(messages: list[dict], temperature: float = 0.2) -> str:
    """A chat call whose messages may carry images. Used by `brand/author.py` only.

    No fallback, unlike `chat`: the fallback is a text model, and the text models
    reject an image part rather than ignoring it — so "falling back" would be a
    second failure with a less useful message. `max_tokens` is always sent,
    because the vision model's per-minute output cap is enforced against the
    *requested* ceiling, not against what the reply actually uses.
    """
    from config import GROQ_VISION_MODEL, GROQ_VISION_MAX_TOKENS

    response = client.chat.completions.create(
        model=GROQ_VISION_MODEL, messages=messages, temperature=temperature,
        max_tokens=GROQ_VISION_MAX_TOKENS,
    )
    return (response.choices[0].message.content or "").strip()


def _chat(messages: list[dict], temperature: float) -> str:
    """Run a chat completion on the primary model, falling back if it errors."""
    kwargs = {}
    if "gpt-oss" in GROQ_MODEL:
        kwargs["reasoning_effort"] = "low"
    try:
        response = client.chat.completions.create(
            model=GROQ_MODEL, messages=messages, temperature=temperature, **kwargs
        )
    except Exception:
        if GROQ_MODEL == GROQ_FALLBACK_MODEL:
            raise
        response = client.chat.completions.create(
            model=GROQ_FALLBACK_MODEL, messages=messages, temperature=temperature
        )
    return (response.choices[0].message.content or "").strip()


# Unicode punctuation some models emit that TTS and caption fonts choke on
_PUNCT_MAP = str.maketrans({
    "‑": "-", "–": "-", "—": " - ",   # hyphens/dashes
    "‘": "'", "’": "'",                    # curly single quotes
    "“": "", "”": "",                      # curly double quotes
    "…": "...",                                 # ellipsis char
    "*": "", "#": "",
})


def _clean_script(text: str) -> str:
    """Strip anything a model might wrap the script in that TTS should not read."""
    text = re.sub(r"```[a-z]*", "", text)                  # code fences
    text = re.sub(r"\[.*?\]|\(beat\)", "", text)           # stage directions
    text = re.sub(r"^\s*(script|title)\s*:\s*", "", text, flags=re.I)
    text = text.translate(_PUNCT_MAP)
    text = text.strip().strip('"').strip()
    return re.sub(r"\s+", " ", text)


def spoken_word_count(script: str) -> int:
    """Word count as the TTS engine will speak it — digits expand to words,
    so "1969" counts as three-four words, matching the length calibration."""
    from services import text_service
    spoken, _ = text_service.expand_numbers(script)
    return len(spoken.split())


def generate_script(topic: str, length: str, tone: str = "documentary") -> str:
    """Generate a script, retrying when it misses the word-count window."""
    lo, hi = _target_for(length)
    tone_cfg = TONES.get(tone, TONES["documentary"])
    system_prompt = SCRIPT_SYSTEM_PROMPT.format(
        length=length, voice=tone_cfg["voice"], lo=lo, hi=hi
    )

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user",   "content": f"Write a script about: {topic}"},
    ]

    best_script, best_distance = None, float("inf")
    midpoint = (lo + hi) / 2

    for attempt in range(1 + SCRIPT_MAX_RETRIES):
        script = _clean_script(_chat(messages, GROQ_TEMP_SCRIPT))
        n = spoken_word_count(script)

        # Accept anything within 10% outside the window — close enough to speak well
        if lo * 0.9 <= n <= hi * 1.1:
            return script

        distance = abs(n - midpoint)
        if script and distance < best_distance:
            best_script, best_distance = script, distance

        messages += [
            {"role": "assistant", "content": script},
            {"role": "user", "content": (
                f"That script is {n} words — it must be between {lo} and {hi} words "
                f"to fit a {length} video. Rewrite it to fit, keeping the strongest "
                "hook and the strongest fact. Output only the spoken words."
            )},
        ]

    return best_script or script


def generate_video_prompt(script: str) -> str:
    """Generate a Kling AI video prompt based on the script."""
    messages = [
        {"role": "system", "content": VIDEO_PROMPT_SYSTEM},
        {"role": "user",   "content": f"Write a video prompt for this script:\n{script}"},
    ]
    return _chat(messages, GROQ_TEMP_PROMPT)


def generate_scene_prompts(script: str, count: int) -> list[str]:
    """
    Split the script into `count` visual beats, one SDXL prompt each.

    Always returns exactly `count` prompts — a short reply is padded by cycling
    what came back rather than failing the whole background step over a
    formatting slip.
    """
    messages = [
        {"role": "system", "content": SCENE_PROMPTS_SYSTEM},
        {"role": "user",   "content": f"N = {count}\n\nScript:\n{script}"},
    ]
    raw = _chat(messages, GROQ_TEMP_PROMPT)

    prompts = []
    for line in raw.splitlines():
        line = re.sub(r"^\s*\d+[.)]\s*", "", line).strip()
        if len(line) > 15:                      # skip blanks and stray headers
            prompts.append(line)

    if not prompts:
        # Never leave the caller empty-handed; the one-prompt path still works.
        prompts = [generate_video_prompt(script)]

    original = list(prompts)
    while len(prompts) < count:
        prompts.append(original[len(prompts) % len(original)])
    return prompts[:count]


# ── Manim beat specs ─────────────────────────────────────────────────────────
# The model picks a template and fills its slots. It never writes Python, and it
# never restates the narration — beat text and timing are already fixed by
# beat_service before this runs, so nothing here can desynchronise the video
# from the audio. The worst a bad reply can do is produce a plainer visual.

def _beat_specs_system() -> str:
    """Built from the catalog so a new template is offered without editing prose."""
    from services import beat_service

    lines = []
    for name, entry in beat_service.TEMPLATE_CATALOG.items():
        keys = ", ".join(entry["required"])
        optional = (", optional: " + ", ".join(entry["optional"])) if entry["optional"] else ""
        lines.append(f'- "{name}" (requires: {keys}{optional})\n    {entry["use"]}')
    catalog = "\n".join(lines)

    return f"""You choose the visual for each beat of a narrated maths/computer-science explainer video, in the style of 3Blue1Brown: one idea, built visually, no decoration for its own sake.

You are given numbered beats. Each has the narration that will be spoken over it and how many seconds it lasts. For EACH beat, choose one template and fill its slots so the visual shows what the narration is describing at that moment.

TEMPLATES
{catalog}

RULES
- Output ONLY a JSON array. One object per beat, in order, each with "index" and "template" plus that template's keys.
- The visual must illustrate THAT beat's narration specifically. Do not repeat the same template for every beat unless the content genuinely calls for it.
- LaTeX goes in without dollar signs and with single backslashes escaped for JSON (write "\\\\frac{{a}}{{b}}").
- Keep every text slot SHORT — this is a vertical phone video. Titles under 6 words, statement lines under 9 words, node labels under 4 words.
- NEVER RESTATE THE NARRATION. The spoken words are already burned across the screen as captions, so a visual that repeats them shows the viewer the same sentence twice. Every text slot must add something the narration does not say: name the object, show the quantity, label the structure.
- Plain ASCII only in text slots: no en dashes, em dashes, curly quotes or ellipsis characters.

DRAW THE OBJECT, NOT A BOX AROUND ITS NAME
This is the difference between a maths explainer and a slideshow. If the narration is about a mathematical thing, use the template that DRAWS that thing. Boxes-with-arrows and text cards are what you fall back to when there is genuinely nothing to draw, and for a maths or CS topic there almost always is.

  narration mentions                          ->  template
  numbers with a property, mod n, primes,     ->  NumberGridBeat
    multiples, divisibility, a sieve
  a matrix, rotation, shear, scaling,         ->  GridTransformBeat
    a linear map, determinant, eigenvectors
  an integral, area, accumulation,            ->  AreaUnderCurveBeat
    a total under a curve
  a sequence approaching something, a limit,  ->  ConvergenceBeat
    partial sums, an iteration converging
  angles, sine, cosine, rotation, radians     ->  UnitCircleBeat
  a triangle, square, area, Pythagoras,       ->  PolygonBeat
    any concrete shape
  a tree, network, graph, state machine,      ->  GraphBeat
    branching, cycles, connections
  an equation being manipulated               ->  FormulaTransformBeat
  a function's shape or behaviour             ->  PlotBeat

- THERE IS NO TEXT-CARD TEMPLATE, on purpose. Word-by-word captions are burned over this video already, so a screen of sentences shows the viewer the same words twice. Every template here draws something; pick the one whose drawing fits the beat.
- DiagramBeat is ONLY for a genuinely linear pipeline of stages, at most once per video; if the structure branches or has cycles, that is GraphBeat. Never reach for it just because a beat feels abstract — find the concrete object underneath it and draw that.
- Vary the templates. A video where several beats share a template looks like a slideshow.
- Every beat MUST get a template. If a beat seems to have nothing to draw, look harder at what it is really about: a quantity, a comparison, a structure, a shape, a function, a set. There is almost always an object in there.
- Use TitleBeat for the opening beat and, when the last beat is a conclusion, for that one too.

Output the JSON array and nothing else."""


def generate_beat_specs(beats: list[dict]) -> list[dict]:
    """
    One validated visual spec per beat, same order, same length as `beats`.

    Never raises and never returns a short list: anything the model gets wrong
    — bad JSON, an unknown template, a missing required key — degrades to that
    beat's narration on a statement card. A plainer video beats a failed one.
    """
    from services import beat_service

    listing = "\n".join(
        f'{b["index"]}. [{b["duration"]:.1f}s] {b["text"]}' for b in beats
    )
    try:
        raw = _chat(
            [
                {"role": "system", "content": _beat_specs_system()},
                {"role": "user", "content": f"Beats:\n{listing}"},
            ],
            GROQ_TEMP_PROMPT,
        )
        parsed = _parse_json_array(raw)
    except Exception as e:      # noqa: BLE001 — the fallback path is the point
        print(f"⚠ beat spec generation failed ({type(e).__name__}) — using text cards")
        parsed = []

    # Index by the model's own "index" where present, falling back to position:
    # a reply that omits one beat should not shift every visual after it.
    by_index: dict[int, dict] = {}
    for position, item in enumerate(parsed):
        if not isinstance(item, dict):
            continue
        index = item.get("index")
        by_index[index if isinstance(index, int) else position] = item

    specs = []
    for beat in beats:
        spec = beat_service.validate_spec(by_index.get(beat["index"]), beat)
        spec["duration"] = beat["duration"]
        specs.append(spec)
    return specs


def _parse_json_array(raw: str) -> list:
    """Parse a JSON array out of a reply that may be fenced or have prose around it."""
    import json

    text = raw.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text).strip()
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("["), text.rfind("]")
        if start == -1 or end <= start:
            return []
        parsed = json.loads(text[start:end + 1])
    return parsed if isinstance(parsed, list) else []
