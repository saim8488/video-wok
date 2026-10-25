"""Hand-built records with an obvious right answer, for reward unit tests."""
from __future__ import annotations

import numpy as np

from rewards.schema import Candidate, DecisionRecord

FPS = 8.0


def unit(v) -> np.ndarray:
    v = np.asarray(v, dtype=float)
    return v / np.linalg.norm(v)


def make_record(beat_strength: float = 0.9, target: float = 2.0) -> DecisionRecord:
    """Candidate 0 matches the text, is high-motion, long enough, with an onset at 1.0 s.
    Candidate 1 matches poorly and is static. Candidate 2 is too short.
    Candidate 3 is semantically close (hard distractor) but low-motion."""
    text = unit([1, 0, 0, 0])
    cands = [
        Candidate("good", "a dog jumps into a pool", 6.0, "high", unit([1, 0.05, 0, 0]),
                  np.r_[np.full(8, 0.2), np.full(40, 0.9)], FPS),
        Candidate("static", "a man reads a book", 6.0, "low", unit([0, 1, 0, 0]),
                  np.full(48, 0.05), FPS),
        Candidate("short", "a dog runs on grass", 1.0, "high", unit([0.5, 0, 1, 0]),
                  np.full(8, 0.8), FPS),
        Candidate("near", "a dog sits by a pool", 6.0, "low", unit([0.9, 0.3, 0, 0]),
                  np.full(48, 0.1), FPS),
    ]
    return DecisionRecord("r0", "dog leaps into the water", beat_strength, target, cands, text,
                          meta={"video": "v0", "track": "t0"})
