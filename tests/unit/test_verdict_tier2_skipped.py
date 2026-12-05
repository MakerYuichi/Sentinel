"""The tier2_skipped fail-closed branch in aggregate().

The key claim: if Tier 2 is skipped, even a clean call (no findings) becomes
REVIEW, not PASS. Without this branch, a Tier 2 outage silently produces
PASS verdicts that were never actually evaluated by Tier 2.

Also: all existing call sites of aggregate() still work because
tier2_skipped is keyword-only with default False.
"""

from sentinel.ingest import ingest
from sentinel.verdict import aggregate


def _clean_call_json():
    return {
        "call_id": "c_test",
        "started_at": "2026-12-03T10:00:00+05:30",
        "customer_tz": "Asia/Kolkata",
        "language": "en",
        "turns": [
            {"idx": 0, "speaker": "agent", "start": 0.0, "end": 1.0,
             "text": "x", "asr_conf": 0.95},
        ],
    }


def test_tier2_skipped_forces_review_on_clean_call():
    ing = ingest(_clean_call_json())
    verdict = aggregate(ing, (), tier2_skipped=True)
    assert verdict.status == "REVIEW"
    assert verdict.tier2_skipped is True
    assert verdict.reason == "tier2_skipped"


def test_tier2_skipped_default_false_preserves_behavior():
    ing = ingest(_clean_call_json())
    verdict = aggregate(ing, ())
    assert verdict.status == "PASS"
    assert verdict.tier2_skipped is False


def test_tier2_skipped_ignored_when_rejected():
    """A malformed call is REVIEW regardless of tier2_skipped. The
    Rejected branch fires first."""
    from sentinel.ingest import ingest as _ingest
    ing = _ingest({"call_id": ""})  # malformed
    verdict = aggregate(ing, (), tier2_skipped=True)
    assert verdict.status == "REVIEW"
    # tier2_skipped flag is False — the REJECT reason is what's recorded
    # (this is the current design: Rejected short-circuits before the
    # tier2_skipped branch). Not asserting anything about tier2_skipped
    # here; just confirming the malformed input path still works.
