import numpy as np
import pytest

from rewards.combine import INVALID_PENALTY, total_reward
from rewards.cut_alignment import cut_alignment_reward
from rewards.duration import duration_reward
from rewards.energy import energy_reward
from rewards.format import format_reward, parse_decision
from rewards.schema import Decision, RecordStore
from rewards.semantic import semantic_reward
from rewards.trl_adapter import make_reward_funcs
from tests.fixtures import make_record


# --- format -----------------------------------------------------------------

@pytest.mark.parametrize("text", ['{"clip": 2, "start": 1.5}', ' {"start": 0, "clip": 0}\n'])
def test_bare_json_is_fully_valid(text):
    assert format_reward(text, 4) == 1.0


def test_wrapped_json_gets_partial_credit():
    assert format_reward('Sure! {"clip": 1, "start": 0.5} hope that helps', 4) == 0.5


def test_think_block_is_ignored():
    assert format_reward('<think>hmm {"clip": 9}</think>{"clip": 1, "start": 0}', 4) == 1.0


@pytest.mark.parametrize("text", [
    "clip 2",
    '{"clip": 4, "start": 0}',      # index out of range
    '{"clip": -1, "start": 0}',
    '{"clip": 1.0, "start": 0}',    # float index
    '{"clip": true, "start": 0}',   # bool index
    '{"clip": 1, "start": -2}',
    '{"clip": 1, "start": "1.5"}',
    '{"clip": 1}',
    '{"clip": 1, "start": NaN}',
])
def test_invalid_outputs(text):
    assert parse_decision(text, 4) is None
    assert format_reward(text, 4) == 0.0


def test_parse_skips_invalid_and_takes_first_valid():
    d = parse_decision('{"clip": 7, "start": 0} then {"clip": 2, "start": 1.25}', 4)
    assert d == Decision(clip=2, start=1.25)


# --- semantic ---------------------------------------------------------------

def test_semantic_ranks_matching_clip_highest():
    r = make_record()
    scores = [semantic_reward(Decision(i, 0.0), r) for i in range(4)]
    assert scores[0] == 1.0
    assert scores[1] == 0.0
    assert scores[0] > scores[3] > scores[1]  # hard distractor sits in between


def test_semantic_ties_are_neutral():
    r = make_record()
    for c in r.candidates:
        c.clip_emb = r.text_emb.copy()
    assert semantic_reward(Decision(2, 0.0), r) == 0.5


# --- energy -----------------------------------------------------------------

def test_energy_prefers_high_motion_on_strong_beat():
    r = make_record(beat_strength=0.9)
    assert energy_reward(Decision(0, 1.0), r) > 0.9
    assert energy_reward(Decision(1, 1.0), r) < 0.2


def test_energy_prefers_low_motion_on_soft_beat():
    r = make_record(beat_strength=0.05)
    assert energy_reward(Decision(1, 0.0), r) > energy_reward(Decision(0, 1.0), r)


def test_energy_window_past_end_is_zero():
    assert energy_reward(Decision(0, 100.0), make_record()) == 0.0


# --- duration ---------------------------------------------------------------

def test_duration_full_credit_when_enough_footage():
    assert duration_reward(Decision(0, 3.0), make_record(target=2.0)) == 1.0


def test_duration_penalises_short_clip_and_late_start():
    r = make_record(target=2.0)
    assert duration_reward(Decision(2, 0.0), r) == pytest.approx(0.25)  # 1 s of 2 s, squared
    assert duration_reward(Decision(0, 5.5), r) == pytest.approx(0.0625)
    assert duration_reward(Decision(0, 6.0), r) == 0.0


# --- cut alignment ----------------------------------------------------------

def test_cut_on_onset_scores_best():
    r = make_record()
    on = cut_alignment_reward(Decision(0, 1.0), r)
    off = cut_alignment_reward(Decision(0, 3.0), r)
    assert on == pytest.approx(1.0)
    assert off < 0.01


def test_static_clip_has_no_cut_reward():
    assert cut_alignment_reward(Decision(1, 0.0), make_record()) == 0.0


# --- combined + TRL adapter -------------------------------------------------

def test_total_prefers_good_decision_over_each_bad_one():
    r = make_record()
    good = total_reward('{"clip": 0, "start": 1.0}', r)
    for bad in ['{"clip": 1, "start": 0}', '{"clip": 2, "start": 0}',
                '{"clip": 3, "start": 0}', '{"clip": 0, "start": 5.5}']:
        assert good > total_reward(bad, r), bad
    assert total_reward("no idea", r) == INVALID_PENALTY


def test_hard_distractor_beats_static_only_on_semantics():
    r = make_record()
    assert semantic_reward(Decision(3, 0), r) > semantic_reward(Decision(1, 0), r)


def test_trl_adapter_shapes_and_names():
    store = RecordStore([make_record()])
    funcs = make_reward_funcs(store, ["semantic", "format"])
    assert [f.__name__ for f in funcs] == ["reward_semantic", "reward_format"]
    completions = [[{"role": "assistant", "content": '{"clip": 0, "start": 1}'}],
                   [{"role": "assistant", "content": "garbage"}]]
    sem = funcs[0](prompts=[None, None], completions=completions, record_id=["r0", "r0"])
    fmt = funcs[1](prompts=[None, None], completions=completions, record_id=["r0", "r0"])
    assert sem == [1.0, INVALID_PENALTY]
    assert fmt == [1.0, 0.0]


def test_store_roundtrip(tmp_path):
    store = RecordStore([make_record()])
    store.to_pickle(tmp_path / "s.pkl")
    loaded = RecordStore.from_pickle(tmp_path / "s.pkl")
    assert np.allclose(loaded["r0"].text_emb, store["r0"].text_emb)
