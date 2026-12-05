"""Invariant: uncertainty yields REVIEW, never PASS.

Three uncertainty paths:
  1. Low-confidence ASR (Tier 1 emits 'uncertain' status).
  2. Breaker open -> tier2_skipped=True -> REVIEW.
  3. No Tier 1 findings + tier2_skipped=True -> REVIEW.
"""

from sentinel.findings import Evidence, Finding
from sentinel.ingest import ingest
from sentinel.verdict import aggregate


def _call_json():
    return {
        "call_id": "c_unc",
        "started_at": "2026-12-03T10:00:00+05:30",
        "customer_tz": "Asia/Kolkata",
        "language": "en",
        "turns": [
            {"idx": 0, "speaker": "agent", "start": 0.0, "end": 1.0,
             "text": "x", "asr_conf": 0.95},
        ],
    }


def _uncertain_finding():
    return Finding(
        rule_id="P-ASR-01", tier="tier1", status="uncertain",
        evidence=(Evidence(turn_idx=0, start=0.0, end=1.0,
                           text_masked="x", note=""),),
        confidence=0.3, reason="low ASR",
    )


def test_uncertain_only_becomes_review_not_pass():
    ing = ingest(_call_json())
    verdict = aggregate(ing, [_uncertain_finding()])
    assert verdict.status == "REVIEW"


def test_tier2_skipped_on_clean_call_becomes_review():
    ing = ingest(_call_json())
    verdict = aggregate(ing, (), tier2_skipped=True)
    assert verdict.status == "REVIEW"
    assert verdict.tier2_skipped is True


def test_tier2_skipped_with_violation_stays_violation():
    """The Phase 7 invariant: skip cannot downgrade."""
    ing = ingest(_call_json())
    violation = Finding(
        rule_id="P-COND-01", tier="tier1", status="violation",
        evidence=(Evidence(turn_idx=0, start=0.0, end=1.0,
                           text_masked="x", note=""),),
        confidence=1.0, reason="threat",
    )
    verdict = aggregate(ing, [violation], tier2_skipped=True)
    assert verdict.status == "VIOLATION"


def test_empty_findings_no_skip_is_pass():
    """Sanity: a clean call with no skip IS pass. Fail-closed means
    'uncertain or skipped', not 'everything is review'."""
    ing = ingest(_call_json())
    verdict = aggregate(ing, ())
    assert verdict.status == "PASS"
