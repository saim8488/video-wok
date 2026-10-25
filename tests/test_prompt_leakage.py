"""The whole project rests on the prompt not containing the reward signals."""
from prompts.build_prompt import build_messages
from rewards.semantic import candidate_similarities
from tests.fixtures import make_record

HIDDEN_FIELDS = {"clip_emb", "motion", "motion_fps", "text_emb", "meta", "clip_id"}


def _all_keys(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from _all_keys(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _all_keys(v)


def test_visible_view_has_no_hidden_fields():
    keys = set(_all_keys(make_record().visible_view()))
    assert not keys & HIDDEN_FIELDS


def test_prompt_has_no_similarity_scores():
    r = make_record()
    text = " ".join(m["content"] for m in build_messages(r.visible_view()))
    for s in candidate_similarities(r):
        for fmt in ("{:.2f}", "{:.3f}", "{:.4f}"):
            assert fmt.format(s) not in text


def test_prompt_contains_the_visible_inputs():
    r = make_record()
    user = build_messages(r.visible_view())[1]["content"]
    assert r.storyboard_text in user
    assert "[3]" in user and "motion low" in user
    assert "0.90" in user  # beat strength
