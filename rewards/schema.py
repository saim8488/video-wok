"""Data model for one editing decision.

A DecisionRecord has two kinds of fields:
  - visible: cheap text inputs the policy sees in its prompt
  - hidden: features computed from the real media, used only by the rewards

The prompt builder only ever receives `visible_view()`. Keeping the reward
signals out of the prompt is what makes this a distillation problem instead
of an argmax over scores the model can read.
"""
from __future__ import annotations

import pickle
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np


@dataclass
class Candidate:
    clip_id: str
    caption: str  # visible
    duration: float  # visible, seconds
    motion_bucket: str  # visible: "low" | "medium" | "high"
    clip_emb: np.ndarray  # hidden: L2-normalised CLIP image embedding (mean over frames)
    motion: np.ndarray  # hidden: per-frame motion energy, normalised to [0, 1] dataset-wide
    motion_fps: float  # hidden: sample rate of `motion`


@dataclass
class DecisionRecord:
    record_id: str
    storyboard_text: str  # visible
    beat_strength: float  # visible, [0, 1]
    target_duration: float  # visible, seconds
    candidates: list[Candidate]
    text_emb: np.ndarray  # hidden: L2-normalised CLIP text embedding of storyboard_text
    meta: dict = field(default_factory=dict)  # source video / track ids, for split checks

    def visible_view(self) -> dict:
        return {
            "storyboard_text": self.storyboard_text,
            "beat_strength": float(self.beat_strength),
            "target_duration": float(self.target_duration),
            "candidates": [
                {
                    "caption": c.caption,
                    "duration": float(c.duration),
                    "motion_bucket": c.motion_bucket,
                }
                for c in self.candidates
            ],
        }


@dataclass
class Decision:
    clip: int
    start: float


class RecordStore:
    """In-memory lookup from record_id to DecisionRecord, backed by a pickle."""

    def __init__(self, records: list[DecisionRecord]):
        self._by_id = {r.record_id: r for r in records}

    def __getitem__(self, record_id: str) -> DecisionRecord:
        return self._by_id[record_id]

    def __len__(self) -> int:
        return len(self._by_id)

    @classmethod
    def from_pickle(cls, path: str | Path) -> RecordStore:
        with open(path, "rb") as f:
            return cls(pickle.load(f))

    def to_pickle(self, path: str | Path) -> None:
        with open(path, "wb") as f:
            pickle.dump(list(self._by_id.values()), f)
