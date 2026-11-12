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


def test_cut_is_relative_to_other_starts_in_the_clip():
    r = make_record()
    # candidate 0 has one onset at 1.0 s; the raw score is high anywhere near it
    near = Decision(0, 1.4)
    raw = cut_alignment_reward(near, r, relative=False)
    rel = cut_alignment_reward(near, r)
    assert 0.0 < rel < raw < 1.0
    # the average start in a clip earns nothing, so blind offsets average out lower
    starts = [float(s) for s in np.arange(0.0, 4.0 + 1e-9, 0.1)]
    mean_rel = np.mean([cut_alignment_reward(Decision(0, s), r) for s in starts])
    mean_raw = np.mean([cut_alignment_reward(Decision(0, s), r, relative=False) for s in starts])
    assert mean_rel < mean_raw
    # no room to move the start: nothing to earn
    assert cut_alignment_reward(Decision(0, 0.0), make_record(target=6.0)) == 0.0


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


# --- contract errors ----------------------------------------------------------

def test_store_rejects_duplicate_ids_and_explains_missing_id():
    with pytest.raises(ValueError, match="duplicate record_id"):
        RecordStore([make_record(), make_record()])
    store = RecordStore([make_record()])
    assert "r0" in store
    with pytest.raises(KeyError, match="not in this store"):
        store["missing"]


def test_store_missing_pickle_names_the_file(tmp_path):
    with pytest.raises(FileNotFoundError, match="record store not found"):
        RecordStore.from_pickle(tmp_path / "nope.pkl")


@pytest.mark.parametrize("fn, kwargs, match", [
    (duration_reward, {"power": 0}, "power must be positive"),
])
def test_duration_rejects_invalid_parameters(fn, kwargs, match):
    with pytest.raises(ValueError, match=match):
        fn(Decision(0, 0.0), make_record(), **kwargs)


def test_duration_rejects_nonpositive_target():
    r = make_record()
    r.target_duration = 0.0
    with pytest.raises(ValueError, match="target_duration must be positive"):
        duration_reward(Decision(0, 0.0), r)


def test_energy_and_cut_reject_invalid_fps():
    r = make_record()
    r.candidates[0].motion_fps = 0.0
    with pytest.raises(ValueError, match="invalid motion_fps"):
        energy_reward(Decision(0, 0.0), r)
    with pytest.raises(ValueError, match="invalid motion_fps"):
        cut_alignment_reward(Decision(0, 0.0), r)


def test_cut_rejects_invalid_sigma():
    with pytest.raises(ValueError, match="sigma must be positive"):
        cut_alignment_reward(Decision(0, 0.0), make_record(), sigma=0)


def test_semantic_rejects_empty_candidates_and_dim_mismatch():
    r = make_record()
    r.candidates = []
    with pytest.raises(ValueError, match="no candidates"):
        semantic_reward(Decision(0, 0.0), r)
    r = make_record()
    r.candidates[1].clip_emb = np.ones(3)
    with pytest.raises(ValueError, match="does not match"):
        semantic_reward(Decision(0, 0.0), r)


def test_validate_weights_rejects_config_typos():
    from rewards.combine import validate_weights

    base = {"semantic": 1.0, "format": 0.1}
    assert validate_weights(base) == base
    for bad, match in [
        ({"semantic": 1.0, "semanticc": 0.5}, "unknown reward weight"),
        ({"semantic": -1.0}, "finite and >= 0"),
        ({"semantic": float("nan")}, "finite and >= 0"),
        ({"semantic": 0.0, "format": 0.0}, "at least one"),
        ({}, "non-empty dict"),
    ]:
        with pytest.raises(ValueError, match=match):
            validate_weights(bad)


def test_total_reward_accepts_explicit_weights():
    r = make_record()
    only_semantic = {"semantic": 1.0}
    good = total_reward('{"clip": 0, "start": 1.0}', r, only_semantic)
    assert good == pytest.approx(1.0)
    with pytest.raises(ValueError, match="unknown reward weight"):
        total_reward('{"clip": 0}', r, {"semantic": 1.0, "typo": 1.0})


def test_trl_adapter_validates_names_records_and_alignment():
    store = RecordStore([make_record()])
    with pytest.raises(ValueError, match="unknown reward component"):
        make_reward_funcs(store, ["semantic", "nope"])
    with pytest.raises(ValueError, match="at least one"):
        make_reward_funcs(store, [])
    with pytest.raises(ValueError, match="duplicate reward component"):
        make_reward_funcs(store, ["semantic", "semantic"])
    fn = make_reward_funcs(store, ["semantic"])[0]
    with pytest.raises(KeyError, match="not in the reward store"):
        fn(prompts=[None], completions=['{"clip": 0, "start": 0}'], record_id=["other"])
    with pytest.raises(ValueError, match="misaligned"):
        fn(prompts=[None], completions=['{"clip": 0, "start": 0}'], record_id=["r0", "r0"])
    with pytest.raises(TypeError, match="completion must be str"):
        fn(prompts=[None], completions=[None], record_id=["r0"])


def test_format_rejects_nonpositive_candidate_count():
    with pytest.raises(ValueError, match="num_candidates must be positive"):
        parse_decision('{"clip": 0, "start": 0}', 0)
    with pytest.raises(TypeError, match="completion must be str"):
        format_reward(None, 4)
