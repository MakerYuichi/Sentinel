import pytest
from datetime import datetime, timezone, timedelta
from pydantic import ValidationError

from sentinel.schema import Call, Turn


def _turn(idx=0, speaker="agent", start=0.0, end=1.0, text="hi", asr_conf=0.95):
    return {"idx": idx, "speaker": speaker, "start": start, "end": end,
            "text": text, "asr_conf": asr_conf}


def _call(**over):
    base = {
        "call_id": "c_1",
        "started_at": "2026-12-03T21:40:00+05:30",
        "customer_tz": "Asia/Kolkata",
        "language": "hi-en",
        "turns": [_turn()],
    }
    base.update(over)
    return base


# --- valid ---

def test_valid_call_roundtrips():
    c = Call.model_validate(_call())
    assert c.call_id == "c_1"
    assert c.turns[0].speaker == "agent"
    assert c.duration_s == 1.0


def test_started_at_parses_offset():
    c = Call.model_validate(_call())
    assert c.started_at.utcoffset() == timedelta(hours=5, minutes=30)


# --- invalid ---

@pytest.mark.parametrize("field", ["call_id", "started_at", "customer_tz", "language", "turns"])
def test_missing_required_field(field):
    payload = _call()
    del payload[field]
    with pytest.raises(ValidationError):
        Call.model_validate(payload)


def test_naive_started_at_rejected():
    with pytest.raises(ValidationError):
        Call.model_validate(_call(started_at="2026-12-03T21:40:00"))


def test_empty_turns_rejected():
    with pytest.raises(ValidationError):
        Call.model_validate(_call(turns=[]))


def test_negative_start_rejected():
    with pytest.raises(ValidationError):
        Turn.model_validate(_turn(start=-1.0, end=1.0))


def test_end_before_start_rejected():
    with pytest.raises(ValidationError):
        Turn.model_validate(_turn(start=2.0, end=1.0))


def test_asr_conf_out_of_range_rejected():
    with pytest.raises(ValidationError):
        Turn.model_validate(_turn(asr_conf=1.5))


def test_turns_must_be_ordered_by_idx():
    turns = [_turn(idx=1), _turn(idx=0)]
    with pytest.raises(ValidationError):
        Call.model_validate(_call(turns=turns))


def test_duplicate_turn_idx_rejected():
    turns = [_turn(idx=0), _turn(idx=0)]
    with pytest.raises(ValidationError):
        Call.model_validate(_call(turns=turns))


def test_unknown_speaker_rejected():
    with pytest.raises(ValidationError):
        Turn.model_validate(_turn(speaker="narrator"))
