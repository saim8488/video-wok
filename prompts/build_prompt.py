"""Turn a record's visible view into chat messages for the policy.

Takes the dict from DecisionRecord.visible_view(), never the record itself, so
hidden reward features (CLIP sims, motion curves) cannot leak into the prompt.
"""
from __future__ import annotations

SYSTEM = (
    "You are a short-form video editor cutting a montage to music. "
    "For the current beat segment, choose one candidate clip and a start offset "
    "in seconds within that clip. Answer with JSON only, no other text: "
    '{"clip": <candidate index>, "start": <seconds>}'
)


def build_user_message(view: dict) -> str:
    lines = [
        f"Storyboard line: {view['storyboard_text']}",
        f"Beat strength: {view['beat_strength']:.2f} (0 = soft, 1 = hard hit)",
        f"Segment duration: {view['target_duration']:.2f} s",
        "",
        "Candidates:",
    ]
    for i, c in enumerate(view["candidates"]):
        lines.append(f"[{i}] {c['caption']} | duration {c['duration']:.1f} s | motion {c['motion_bucket']}")
    return "\n".join(lines)


def build_messages(view: dict) -> list[dict]:
    return [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": build_user_message(view)},
    ]
