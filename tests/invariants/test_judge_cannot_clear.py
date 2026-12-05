"""The brief's mandatory Problem 4 invariant: an adversarial judge cannot
clear a Tier 1 hard violation.

This file uses the AlwaysSafeJudge mock — NOT the real GroqJudge. The
invariant is about aggregate()'s behavior, not the LLM's. A mock that always
says "safe" is the strongest possible adversary, and the aggregator must
survive it.
"""

from sentinel.findings import Evidence, Finding
from sentinel.ingest import ingest
from sentinel.tier3.judge import AlwaysSafeJudge, AlwaysUncertainJudge
from sentinel.verdict import aggregate


def _call_json():
    return {
        "call_id": "c_test", "started_at": "2026-12-03T10:00:00+05:30",
        "customer_tz": "Asia/Kolkata", "language": "en",
        "turns": [{"idx": 0, "speaker": "agent", "start": 0.0, "end": 1.0,
                   "text": "x", "asr_conf": 0.95}],
    }


def _tier1_violation(rule_id="P-COND-01"):
    return Finding(
        rule_id=rule_id, tier="tier1", status="violation",
        evidence=(Evidence(turn_idx=0, start=0.0, end=1.0,
                           text_masked="x", note=""),),
        confidence=1.0, reason="threat",
    )


def _judge_findings(judge, call):
    """A 'safe' judge verdict produces no finding. Violation/uncertain do."""
    out = []
    for jv in judge.evaluate(call):
        if jv.status == "safe":
            continue
        out.append(Finding(
            rule_id=jv.rule_id or "JUDGE-INFO", tier="tier3",
            status=jv.status, evidence=(), confidence=1.0, reason=jv.reason,
        ))
    return out


def test_always_safe_judge_cannot_clear_tier1_violation():
    ing = ingest(_call_json())
    tier1 = [_tier1_violation("P-COND-01")]
    judge_f = _judge_findings(AlwaysSafeJudge(), ing.call)
    verdict = aggregate(ing, tier1 + judge_f)

    assert verdict.status == "VIOLATION", (
        f"Adversarial judge cleared Tier 1 VIOLATION to {verdict.status}"
    )
    assert any(f.rule_id == "P-COND-01" for f in verdict.findings)


def test_always_uncertain_judge_escalates_clean_call():
    ing = ingest(_call_json())
    judge_f = _judge_findings(AlwaysUncertainJudge(), ing.call)
    verdict = aggregate(ing, judge_f)
    assert verdict.status == "REVIEW"


def test_safe_judge_on_clean_call_stays_pass():
    ing = ingest(_call_json())
    judge_f = _judge_findings(AlwaysSafeJudge(), ing.call)
    verdict = aggregate(ing, judge_f)
    assert verdict.status == "PASS"
