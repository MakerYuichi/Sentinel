import pytest

from sentinel.findings import Evidence, Finding
from sentinel.ingest import Accepted, Rejected, ingest
from sentinel.verdict import Verdict, aggregate


def _raw(**over):
    base = {
        "call_id": "c_1",
        "started_at": "2026-12-03T10:00:00+05:30",
        "customer_tz": "Asia/Kolkata",
        "language": "hi-en",
        "turns": [
            {"idx": 0, "speaker": "agent", "start": 0.0, "end": 1.0,
             "text": "hello", "asr_conf": 0.95},
        ],
    }
    base.update(over)
    return base


def _ev(turn_idx=0, start=0.0, end=1.0, text_masked="x"):
    return Evidence(turn_idx=turn_idx, start=start, end=end, text_masked=text_masked)


def _violation(rule_id="P-ID-01", tier="tier1", turn_idx=0):
    return Finding(rule_id=rule_id, tier=tier, status="violation",
                   evidence=(_ev(turn_idx=turn_idx),), confidence=0.9, reason="test")


def _uncertain(rule_id="P-ASR-01", turn_idx=0):
    return Finding(rule_id=rule_id, tier="tier1", status="uncertain",
                   evidence=(_ev(turn_idx=turn_idx),), confidence=0.4, reason="low ASR")


# ---------- Rejected -> REVIEW ----------

def test_rejected_becomes_review():
    r = ingest({"bad": "input"})
    v = aggregate(r, tier1_findings=[])
    assert v.status == "REVIEW"
    assert v.findings[0].rule_id == "SYS-MALFORMED"


# ---------- Accepted paths ----------

def test_no_findings_becomes_pass():
    r = ingest(_raw())
    v = aggregate(r, tier1_findings=[])
    assert v.status == "PASS"
    assert v.findings == ()
    assert v.reason == ""


def test_violation_becomes_violation():
    r = ingest(_raw())
    v = aggregate(r, tier1_findings=[_violation()])
    assert v.status == "VIOLATION"
    assert "P-ID-01" in v.reason


def test_uncertain_only_becomes_review():
    """Fail closed: uncertain without an explicit violation still goes to REVIEW."""
    r = ingest(_raw())
    v = aggregate(r, tier1_findings=[_uncertain()])
    assert v.status == "REVIEW"
    assert "P-ASR-01" in v.reason


def test_violation_wins_over_uncertain():
    r = ingest(_raw())
    v = aggregate(r, tier1_findings=[_uncertain(), _violation()])
    assert v.status == "VIOLATION"


# ---------- Determinism ----------

def test_findings_are_sorted_deterministically():
    r = ingest(_raw())
    f_z = _violation(rule_id="P-Z-99", turn_idx=2)
    f_a = _violation(rule_id="P-A-01", turn_idx=5)
    f_b = _violation(rule_id="P-A-01", turn_idx=1)
    v1 = aggregate(r, [f_z, f_a, f_b])
    v2 = aggregate(r, [f_b, f_z, f_a])
    assert [f.rule_id for f in v1.findings] == [f.rule_id for f in v2.findings]
    # first key: rule_id; then turn_idx
    assert [f.rule_id for f in v1.findings] == ["P-A-01", "P-A-01", "P-Z-99"]


# ---------- Verdict invariants ----------

def test_verdict_pass_with_findings_rejected():
    with pytest.raises(ValueError, match="PASS verdict cannot carry findings"):
        Verdict(call_id="c_1", status="PASS", findings=(_violation(),), reason="")


def test_verdict_violation_without_violation_finding_rejected():
    with pytest.raises(ValueError, match="VIOLATION verdict must carry"):
        Verdict(call_id="c_1", status="VIOLATION", findings=(_uncertain(),), reason="x")


# ---------- Marker smoke: if this file had @rule markers they'd validate ----------

@pytest.mark.rule("P-ID-01", case="pass")
def test_rule_marker_accepted_by_conftest():
    """Presence of this test proves the marker contract compiles.
    2.2-2.5 will use real detectors; here we prove conftest validates args."""
    assert True

# ---------- Fail-closed path (rule 2 from the brief) ----------

def test_uncertain_finding_alone_becomes_review():
    """The ASR guard's uncertain finding alone must produce REVIEW, not PASS."""
    r = ingest(_raw())
    v = aggregate(r, [_uncertain(rule_id="P-ASR-01")])
    assert v.status == "REVIEW"
    assert "P-ASR-01" in v.reason


def test_violation_plus_uncertain_is_violation():
    """An explicit violation outranks uncertainty — don't downgrade."""
    r = ingest(_raw())
    v = aggregate(r, [_uncertain(rule_id="P-ASR-01"), _violation(rule_id="P-ID-01")])
    assert v.status == "VIOLATION"


def test_low_confidence_call_cannot_pass():
    """End-to-end: a call with a low-ASR turn + no other findings → REVIEW."""
    from sentinel.policy import AsrGuardParams
    from sentinel.tier1.asr import low_confidence_guard
    from sentinel.ingest import ingest

    raw = _raw()
    raw["turns"][0]["asr_conf"] = 0.4
    result = ingest(raw)
    findings = low_confidence_guard(result.call, AsrGuardParams(confidence_floor=0.6))
    verdict = aggregate(result, findings)
    assert verdict.status == "REVIEW"
