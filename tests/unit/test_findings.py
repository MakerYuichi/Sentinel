import hashlib

import pytest

from sentinel.findings import Evidence, Finding
from sentinel.schema import Call, Turn


# ---------- Evidence ----------

def _ev(turn_idx=0, start=0.0, end=1.0, text_masked="hi", note=""):
    return Evidence(turn_idx=turn_idx, start=start, end=end,
                    text_masked=text_masked, note=note)


def test_evidence_happy_path():
    ev = _ev()
    assert ev.turn_idx == 0


def test_evidence_negative_turn_idx_rejected():
    with pytest.raises(ValueError):
        _ev(turn_idx=-1)


def test_evidence_end_before_start_rejected():
    with pytest.raises(ValueError):
        _ev(start=2.0, end=1.0)


def test_evidence_text_truncation_enforced():
    with pytest.raises(ValueError):
        _ev(text_masked="x" * 201)


def test_evidence_is_hashable():
    assert hash(_ev()) == hash(_ev())


# ---------- Finding ----------

def _f(**over):
    base = dict(
        rule_id="P-ID-01", tier="tier1", status="violation",
        evidence=(_ev(),), confidence=0.9, reason="missing disclosure",
    )
    base.update(over)
    return Finding(**base)


def test_finding_happy_path():
    f = _f()
    assert f.status == "violation"


def test_finding_rejects_list_evidence():
    with pytest.raises(TypeError):
        _f(evidence=[_ev()])


def test_finding_confidence_high_rejected():
    with pytest.raises(ValueError):
        _f(confidence=1.1)


def test_finding_confidence_low_rejected():
    with pytest.raises(ValueError):
        _f(confidence=-0.01)


def test_violation_without_evidence_rejected():
    with pytest.raises(ValueError):
        _f(evidence=())


def test_system_violation_without_evidence_allowed():
    # SYS-MALFORMED has no turns to point at
    f = Finding(rule_id="SYS-MALFORMED", tier="system", status="violation",
                evidence=(), confidence=1.0, reason="unparseable input")
    assert f.evidence == ()


def test_uncertain_without_evidence_allowed():
    f = _f(status="uncertain", evidence=())
    assert f.status == "uncertain"


def test_finding_is_hashable():
    assert hash(_f()) == hash(_f())


def test_finding_is_frozen():
    f = _f()
    with pytest.raises(Exception):
        f.rule_id = "P-OTHER"   # type: ignore[misc]


# ---------- Schema redaction ----------

def test_turn_repr_excludes_text():
    t = Turn(idx=0, speaker="agent", start=0.0, end=1.0,
             text="SECRET-RAW-TEXT", asr_conf=0.95)
    assert "SECRET-RAW-TEXT" not in repr(t)


def test_call_repr_redacts_turns():
    t = Turn(idx=0, speaker="agent", start=0.0, end=1.0,
             text="SECRET-RAW-TEXT", asr_conf=0.95)
    c = Call(call_id="c_1", started_at="2026-12-03T21:40:00+05:30",
             customer_tz="Asia/Kolkata", language="hi-en", turns=[t])
    r = repr(c)
    assert "SECRET-RAW-TEXT" not in r
    assert "redacted" in r
    assert "c_1" in r
