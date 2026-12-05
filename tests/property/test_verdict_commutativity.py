"""Property: reordering findings never changes the verdict.

The aggregate() is order-independent: the verdict depends on the SET of
finding statuses, not their list order.
"""

from hypothesis import given, strategies as st
from sentinel.findings import Evidence, Finding
from sentinel.ingest import ingest
from sentinel.verdict import aggregate


def _ingest():
    return ingest({
        "call_id": "c_comm", "started_at": "2026-12-03T10:00:00+05:30",
        "customer_tz": "Asia/Kolkata", "language": "en",
        "turns": [{"idx": 0, "speaker": "agent", "start": 0.0, "end": 1.0,
                   "text": "x", "asr_conf": 0.95}],
    })


def _finding(rule_id: str, status: str, idx: int) -> Finding:
    return Finding(rule_id=rule_id, tier="tier1", status=status,
                   evidence=(Evidence(turn_idx=idx, start=0.0, end=1.0,
                                      text_masked="x", note=""),),
                   confidence=1.0, reason="test")


@given(
    statuses=st.lists(
        st.tuples(
            st.sampled_from(["P-ID-01", "P-ID-02", "P-COND-01"]),
            st.sampled_from(["violation", "uncertain"]),
        ),
        min_size=1, max_size=5,
    ),
)
def test_finding_order_does_not_change_verdict(statuses):
    ing = _ingest()
    findings = [_finding(rid, status, i) for i, (rid, status) in enumerate(statuses)]

    v1 = aggregate(ing, findings)
    v2 = aggregate(ing, list(reversed(findings)))
    assert v1.status == v2.status
