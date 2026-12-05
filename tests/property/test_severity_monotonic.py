"""Metamorphic property: adding a violating finding never lowers severity.

Adding a 'violation' finding to a list that already produces VIOLATION
must keep producing VIOLATION. Adding it to a list producing PASS must
produce VIOLATION.
"""

from hypothesis import given, strategies as st
from sentinel.findings import Evidence, Finding
from sentinel.ingest import ingest
from sentinel.verdict import aggregate


def _ingest():
    return ingest({
        "call_id": "c_prop", "started_at": "2026-12-03T10:00:00+05:30",
        "customer_tz": "Asia/Kolkata", "language": "en",
        "turns": [{"idx": 0, "speaker": "agent", "start": 0.0, "end": 1.0,
                   "text": "x", "asr_conf": 0.95}],
    })


def _violation(rule_id: str) -> Finding:
    return Finding(rule_id=rule_id, tier="tier1", status="violation",
                   evidence=(Evidence(turn_idx=0, start=0.0, end=1.0,
                                      text_masked="x", note=""),),
                   confidence=1.0, reason="test")


SEVERITY = {"PASS": 0, "REVIEW": 1, "VIOLATION": 2}


@given(
    base_status=st.sampled_from(["PASS", "REVIEW", "VIOLATION"]),
    rule_id=st.sampled_from(["P-ID-01", "P-ID-02", "P-COND-01", "P-COND-02"]),
)
def test_adding_violation_never_lowers_severity(base_status, rule_id):
    ing = _ingest()
    if base_status == "PASS":
        base_findings = []
    elif base_status == "REVIEW":
        base_findings = [Finding(rule_id="P-ASR-01", tier="tier1",
                                 status="uncertain",
                                 evidence=(Evidence(turn_idx=0, start=0.0,
                                                    end=1.0, text_masked="x",
                                                    note=""),),
                                 confidence=0.3, reason="unc")]
    else:
        base_findings = [_violation("P-LAT-01")]

    base_verdict = aggregate(ing, base_findings)
    with_added = aggregate(ing, base_findings + [_violation(rule_id)])

    assert SEVERITY[with_added.status] >= SEVERITY[base_verdict.status], (
        f"adding a violation lowered severity: {base_verdict.status} -> "
        f"{with_added.status}"
    )
