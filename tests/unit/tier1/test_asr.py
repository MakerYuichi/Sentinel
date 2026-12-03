"""ASR-confidence guard tests."""

import pytest

from sentinel.policy import AsrGuardParams
from sentinel.tier1.asr import low_confidence_guard
from tests.helpers.builders import make_call, make_turn


PARAMS = AsrGuardParams(confidence_floor=0.6)


@pytest.mark.rule("P-ASR-01", case="pass")
def test_all_turns_high_confidence_passes():
    call = make_call(turns=[
        make_turn(0, speaker="agent", text="hello", asr_conf=0.95),
        make_turn(1, speaker="customer", start=2.0, end=3.0, text="hi", asr_conf=0.92),
    ])
    assert low_confidence_guard(call, PARAMS) == []


@pytest.mark.rule("P-ASR-01", case="fail")
def test_one_low_confidence_turn_produces_uncertain():
    call = make_call(turns=[
        make_turn(0, speaker="agent", text="hello", asr_conf=0.95),
        make_turn(1, speaker="customer", start=2.0, end=3.0, text="??", asr_conf=0.4),
    ])
    findings = low_confidence_guard(call, PARAMS)
    assert len(findings) == 1
    assert findings[0].rule_id == "P-ASR-01"
    # Critical: this is uncertain, not violation
    assert findings[0].status == "uncertain"
    assert findings[0].evidence[0].turn_idx == 1


@pytest.mark.rule("P-ASR-01", case="fail")
def test_multiple_low_confidence_turns_all_reported():
    call = make_call(turns=[
        make_turn(0, speaker="agent", text="a", asr_conf=0.4),
        make_turn(1, speaker="customer", start=2.0, end=3.0, text="b", asr_conf=0.3),
        make_turn(2, speaker="agent", start=4.0, end=5.0, text="c", asr_conf=0.95),
    ])
    findings = low_confidence_guard(call, PARAMS)
    assert len(findings) == 2
    assert all(f.status == "uncertain" for f in findings)
    assert [f.evidence[0].turn_idx for f in findings] == [0, 1]


def test_exactly_at_floor_passes():
    """At-floor is *not* low — the guard fires only for strictly-below turns."""
    call = make_call(turns=[
        make_turn(0, speaker="agent", text="hello", asr_conf=0.6),
    ])
    assert low_confidence_guard(call, PARAMS) == []


def test_confidence_reflected_in_finding():
    call = make_call(turns=[
        make_turn(0, speaker="agent", text="x", asr_conf=0.35),
    ])
    findings = low_confidence_guard(call, PARAMS)
    assert findings[0].confidence == 0.35


def test_evidence_carries_masked_text_not_raw():
    """The evidence for a low-confidence turn must not leak raw text."""
    call = make_call(turns=[
        make_turn(0, speaker="agent", text="my PAN is ABCDE1234F", asr_conf=0.3),
    ])
    findings = low_confidence_guard(call, PARAMS)
    # Evidence.text_masked should not contain the raw PAN
    assert "ABCDE1234F" not in findings[0].evidence[0].text_masked
    assert "<PAN>" in findings[0].evidence[0].text_masked
