"""Narration in the brand lane: one spoken line per beat, voiced once, placed at render.

Until Phase 12 the brand lane had no voice. A document could *name* a narration
file, and the linter's audio-drift check had something to measure only when
somebody supplied one by hand. This module gives a beat its own line — the
`say` field — and voices it.

### Per beat, not per video

The Studio lane voices a whole script and then force-aligns it to find where
each word landed. That is the right shape for a script and the wrong one here,
for three reasons that all point the same way:

- **The beat already knows where its words go.** A line belongs to one beat, so
  it starts where that beat starts. Nothing needs *finding*, so there is no
  forced alignment, no WhisperX, and no GPU — the brand lane keeps the promise
  BRANDS.md § *This version needs no GPU* makes.
- **An edit costs one line.** Changing beat 4's line re-voices beat 4. A single
  narration file would re-voice all of them, and every re-voice of a TTS model
  is a slightly different read of the lines nobody touched.
- **The mix follows the edit.** Lines are cached as files and **placed at render
  time**, against each beat's start as it stands. Nudge a beat longer after
  voicing it and every later line moves with its beat. A narration file baked at
  voice time would be the `xfade` offset problem again — one number per beat,
  each depending on every duration before it, and a plausible video of the wrong
  thing when one of them goes stale.

### What is derived and what is not

A line's *text* is copy: the model writes it, the operator edits it, a revision
may change it. Its *length* is a measurement — nobody writes it down. `fit()`
turns measurements into beat lengths: a beat with a line runs as long as its
line plus a lead and a tail. That is the brand lane's "the narration sets the
target" (`cast._asked_seconds`) carried down to the beat. A **locked** beat
keeps its length, the standing a lock has everywhere else, and if its line no
longer fits, the linter says so rather than this module overruling the lock.

The voice is a closed vocabulary — `config.ORPHEUS_VOICES` — and it is the
kit's (`brand.json` `voice`) unless the document names one. Levels, lead, tail
and sample rate are constants for the reason transition lengths are: they are
engineering, and a knob a model could turn is a way to be wrong.

### Only config is shared with Studio

The call goes to the same Orpheus-on-Groq endpoint Studio's `tts_service` uses,
through its own ten lines rather than an import: `tts_service` loads torch and
F5-TTS at import time, and the brand lane shares nothing with Studio but
`config`. `SYNTH` is the seam a gate replaces with a deterministic stand-in, so
the suite never needs a key or a network to check placement, fitting and mixing.
"""
from __future__ import annotations

import hashlib
import re
import subprocess
import tempfile
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np

from config import FFMPEG_EXE, GROQ_API_KEY_2, ORPHEUS_MAX_CHARS, ORPHEUS_MODEL, ORPHEUS_VOICES

# Where a job keeps its voiced lines: `outputs/<job>/voice/<hash>.wav`. Named by
# what the line *is* — the voice and the words — so an edit produces a new file
# and an undo finds the old one still there, the same identity rule thumbnails use.
LINE_DIR = "voice"

# Every line is normalised to this before it is measured or mixed, so a mix is
# sample arithmetic and a length is a frame count. Orpheus answers at 24kHz.
RATE = 24000

DEFAULT_VOICE = ORPHEUS_VOICES[0] if ORPHEUS_VOICES else "autumn"

# Silence before a line starts, measured from its beat's start. Half the longest
# transition (a 0.44s dip) plus a breath: the incoming beat is only fully on
# screen once the window centred on its cut has passed, and a voice that starts
# while the previous picture is still dissolving away reads as early.
LEAD_SECONDS = 0.25
# Room after a line before the next beat's cut. Without it the next beat arrives
# on the last syllable, which reads as a jump cut through the sentence.
TAIL_SECONDS = 0.30
# `fit()` never makes a beat shorter than a beat can be (`formats.MIN_BEAT_SECONDS`
# — the template's entry has to finish). A two-word line still gets a whole beat.
MIN_FIT_SECONDS = 1.35
# Past this a line is not a line, it is a paragraph under one picture. Measured,
# not refused: `fit()` notes it and the beat still holds the whole line, because
# cutting the voice off to honour a pacing opinion loses words somebody wrote.
LONG_LINE_SECONDS = 6.0

# A line is a sentence or two. Longer text still voices (it is chunked like
# Studio's scripts, since the API rejects inputs over ~200 characters), but it is
# capped so a pasted paragraph cannot turn one beat into a minute of audio.
MAX_LINE_CHARS = 320


class VoiceError(RuntimeError):
    """A line that could not be voiced. The message is shown to the operator."""


Synth = Callable[[str, str, Path], None]


def _orpheus(text: str, voice: str, out: Path) -> None:
    """One request to Orpheus, written to `out` as WAV. The live `SYNTH`."""
    if not GROQ_API_KEY_2:
        raise VoiceError("voicing needs GROQ_API_KEY_2 (or GROQ_API_KEY) in .env — "
                         "everything else in this lane works without it")
    from groq import Groq

    try:
        response = Groq(api_key=GROQ_API_KEY_2).audio.speech.create(
            model=ORPHEUS_MODEL, voice=voice, input=text, response_format="wav")
        response.write_to_file(str(out))
    except Exception as exc:                          # network, quota, bad key
        raise VoiceError(f"the voice call failed: {exc}") from exc


# The synthesiser. Module-level so a gate can swap in a stand-in; nothing else
# should assign it.
SYNTH: Synth = _orpheus


# ── Identity ────────────────────────────────────────────────────────────────

def clean(text) -> str:
    """A line as it is voiced and hashed: whitespace collapsed, capped."""
    return " ".join(str(text or "").split())[:MAX_LINE_CHARS]


def line_name(voice: str, text: str) -> str:
    digest = hashlib.sha1(f"{voice}\n{clean(text)}".encode("utf-8")).hexdigest()[:16]
    return f"{digest}.wav"


def line_path(base_dir: Path, voice: str, text: str) -> Path:
    return Path(base_dir) / LINE_DIR / line_name(voice, text)


def known_voice(voice) -> bool:
    return isinstance(voice, str) and voice in ORPHEUS_VOICES


def seconds(path: Path) -> float | None:
    """A voiced line's length, from its header. None if it is not a readable WAV."""
    try:
        with wave.open(str(path), "rb") as w:
            return round(w.getnframes() / float(w.getframerate()), 3)
    except (OSError, wave.Error, EOFError):
        return None


# ── Voicing ─────────────────────────────────────────────────────────────────

def _chunks(text: str, limit: int = ORPHEUS_MAX_CHARS) -> list[str]:
    """Sentence-then-word split under the API's length limit. Studio's rule, restated."""
    out: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+", text.strip()):
        while len(sentence) > limit:
            cut = sentence.rfind(" ", 0, limit)
            cut = cut if cut > 0 else limit
            out.append(sentence[:cut])
            sentence = sentence[cut:].lstrip()
        if not sentence:
            continue
        if out and len(out[-1]) + 1 + len(sentence) <= limit:
            out[-1] = f"{out[-1]} {sentence}"
        else:
            out.append(sentence)
    return out


def _normalise(src: Path, dst: Path) -> None:
    """Any WAV the synthesiser wrote -> mono 16-bit at `RATE`.

    Through ffmpeg rather than `wave` because the synthesiser owns its format and
    the mix must not care. stderr to a temp file, never a pipe — see CLAUDE.md.
    """
    cmd = [FFMPEG_EXE, "-y", "-hide_banner", "-i", str(src),
           "-ac", "1", "-ar", str(RATE), "-sample_fmt", "s16", str(dst)]
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as errf:
        proc = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=errf)
        if proc.returncode != 0:
            errf.seek(0)
            raise VoiceError(f"could not read the voiced audio: {errf.read()[-600:]}")


def _read(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)


def _write(path: Path, samples: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(samples.astype(np.int16).tobytes())


def synthesize(text: str, voice: str, out: Path) -> Path:
    """Voice one line into `out`. Chunked under the API limit, joined, normalised."""
    text = clean(text)
    if not text:
        raise VoiceError("there is no line to voice")
    out.parent.mkdir(parents=True, exist_ok=True)
    gap = np.zeros(int(RATE * 0.12), dtype=np.int16)      # a breath between chunks
    parts: list[np.ndarray] = []
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        for i, chunk in enumerate(_chunks(text)):
            raw = Path(tmp) / f"raw{i}.wav"
            norm = Path(tmp) / f"norm{i}.wav"
            SYNTH(chunk, voice, raw)
            _normalise(raw, norm)
            if parts:
                parts.append(gap)
            parts.append(_read(norm))
        # Written under a temporary name and renamed, so a render reading the
        # cache mid-voice finds either the whole line or no line — never half.
        partial = out.with_suffix(".part")
        _write(partial, np.concatenate(parts) if parts else np.zeros(0, np.int16))
        partial.replace(out)
    return out


@dataclass
class Report:
    """What a voicing pass did. Every beat with a line is in exactly one list."""

    voiced: list[str] = field(default_factory=list)      # new files made
    cached: list[str] = field(default_factory=list)      # already on disk
    failed: dict[str, str] = field(default_factory=dict)
    seconds: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"voiced": self.voiced, "cached": self.cached, "failed": self.failed,
                "seconds": self.seconds}


def voice_lines(lines: list[tuple[str, str]], voice: str, base_dir: Path,
                on_progress: Callable[[int, int, str], None] | None = None) -> Report:
    """Make sure every (beat id, line) has a file. Only missing ones cost a call.

    A failure on one line does not stop the others: an operator with six of
    seven lines voiced has six beats they can hear, and the seventh's reason is
    in the report by beat id.
    """
    report = Report()
    todo = [(bid, text) for bid, text in lines if clean(text)]
    for n, (bid, text) in enumerate(todo, start=1):
        path = line_path(base_dir, voice, text)
        if path.exists() and seconds(path):
            report.cached.append(bid)
        else:
            if on_progress:
                on_progress(n, len(todo), bid)
            try:
                synthesize(text, voice, path)
            except VoiceError as exc:
                report.failed[bid] = str(exc)
                continue
            report.voiced.append(bid)
        length = seconds(path)
        if length is not None:
            report.seconds[bid] = length
    return report


# ── Fitting ─────────────────────────────────────────────────────────────────

def fitted_seconds(line_seconds: float) -> float:
    """How long a beat has to run to hold a line of this length."""
    return round(max(MIN_FIT_SECONDS, LEAD_SECONDS + line_seconds + TAIL_SECONDS), 3)


def fit(doc: dict, lengths: dict[str, float]) -> tuple[dict, list[str]]:
    """Beat lengths from line lengths. Returns the document in duration form.

    Unlocked beats with a voiced line take `fitted_seconds`; everything else
    keeps what it had. The whole list is rewritten as durations first — the
    same move `critique.apply` makes before a retime — because a document in
    absolute `start`/`end` form cannot have one beat lengthened without hand-
    editing every pair after it.
    """
    from brand import critique

    out = critique._as_durations(doc)
    notes: list[str] = []
    for beat in out.get("beats") or []:
        bid = beat.get("id")
        if bid not in lengths:
            continue
        want = fitted_seconds(lengths[bid])
        if lengths[bid] > LONG_LINE_SECONDS:
            notes.append(f"beat {bid}: its line runs {lengths[bid]:.1f}s — a long hold on one "
                         f"picture; consider splitting it across two beats")
        if beat.get("locked"):
            have = float(beat.get("duration") or 0)
            if want > have + 0.05:
                notes.append(f"beat {bid}: locked at {have:.2f}s but its line needs "
                             f"{want:.2f}s — unlock it or shorten the line")
            continue
        beat["duration"] = want
    return out, notes


# ── Mixing ──────────────────────────────────────────────────────────────────

def placements(tl) -> list[tuple[str, float, Path]]:
    """(beat id, start time, file) for every beat whose line is voiced."""
    return [(b.id, b.start + LEAD_SECONDS, b.line) for b in tl.beats if b.line is not None]


def assemble(tl, out: Path) -> Path | None:
    """The narration track for this timeline as it stands now, or None if silent.

    Exactly the video's length. A line that overruns its beat is not cut — the
    linter has already said so, and chopping words at a cut is worse than one
    beat's voice spilling onto the next — but anything past the last frame is
    trimmed, because the video ends there.
    """
    placed = placements(tl)
    if not placed:
        return None
    total = int(round(tl.duration * RATE))
    track = np.zeros(total, dtype=np.int32)
    for _, at, path in placed:
        samples = _read(path).astype(np.int32)
        start = int(round(at * RATE))
        end = min(total, start + len(samples))
        if end > start:
            track[start:end] += samples[:end - start]
    _write(out, np.clip(track, -32768, 32767))
    return out


# ── Voice samples for the picker (Phase 13) ─────────────────────────────────
# A voice chosen from a list of names is a voice chosen blind. One short clip
# per voice, made the first time somebody presses play and kept, so the picker
# costs one call per voice for the life of the install.

SAMPLE_LINE = "Your coffee is going stale faster than you think. Ours keeps it fresh for two months."


def sample_dir() -> Path:
    from config import OUTPUTS_DIR
    return OUTPUTS_DIR / "_brand_voices"


def sample_path(voice: str) -> Path:
    return sample_dir() / f"{voice}.wav"


def sample(voice: str) -> Path:
    """The cached sample for one voice, voiced now if it is not on disk yet."""
    if not known_voice(voice):
        raise VoiceError(f"{voice!r} is not a voice ({', '.join(ORPHEUS_VOICES)})")
    path = sample_path(voice)
    if not (path.exists() and seconds(path)):
        synthesize(SAMPLE_LINE, voice, path)
    return path
