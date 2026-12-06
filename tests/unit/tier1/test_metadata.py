"""Metadata detector tests."""

import pytest

from sentinel.policy import TimeWindowParams
from sentinel.tier1.metadata import call_window
from tests.helpers.builders import make_call, make_turn


PARAMS = TimeWindowParams(window_start_hour=8, window_end_hour=19)


# ---- P-TIME-01: call_window ----

@pytest.mark.rule("P-TIME-01", case="pass")
def test_call_within_window():
    # 10:00 IST = within 8-19
    call = make_call(
        started_at="2026-12-03T10:00:00+05:30",
        customer_tz="Asia/Kolkata",
        turns=[make_turn(0, speaker="agent", text="hello")],
    )
    assert call_window(call, PARAMS) == []


@pytest.mark.rule("P-TIME-01", case="fail")
def test_call_before_window():
    # 07:00 IST = before 8
    call = make_call(
        started_at="2026-12-03T07:00:00+05:30",
        customer_tz="Asia/Kolkata",
    )
    findings = call_window(call, PARAMS)
    assert len(findings) == 1
    assert findings[0].rule_id == "P-TIME-01"
    assert findings[0].status == "violation"


@pytest.mark.rule("P-TIME-01", case="fail")
def test_call_after_window():
    # 20:00 IST = after 19
    call = make_call(
        started_at="2026-12-03T20:00:00+05:30",
        customer_tz="Asia/Kolkata",
    )
    findings = call_window(call, PARAMS)
    assert len(findings) == 1


def test_call_at_window_boundary_start_is_allowed():
    # 08:00 IST = at lower bound, inclusive
    call = make_call(
        started_at="2026-12-03T08:00:00+05:30",
        customer_tz="Asia/Kolkata",
    )
    assert call_window(call, PARAMS) == []


def test_call_at_window_boundary_end_is_disallowed():
    # 19:00 IST = at upper bound, exclusive -> violation
    call = make_call(
        started_at="2026-12-03T19:00:00+05:30",
        customer_tz="Asia/Kolkata",
    )
    findings = call_window(call, PARAMS)
    assert len(findings) == 1


def test_utc_offset_translates_to_customer_local():
    """A call at 10:00 UTC is 15:30 IST — inside the window."""
    call = make_call(
        started_at="2026-12-03T10:00:00+00:00",
        customer_tz="Asia/Kolkata",
    )
    assert call_window(call, PARAMS) == []


def test_dst_zone_uses_local_hour():
    """America/New_York in winter is UTC-5. 02:00 UTC = 21:00 EST -> outside window."""
    call = make_call(
        started_at="2026-12-03T02:00:00+00:00",
        customer_tz="America/New_York",
    )
    findings = call_window(call, PARAMS)
    assert len(findings) == 1
    assert findings[0].rule_id == "P-TIME-01"

# ---- P-LANG-01: language_match ----
from sentinel.tier1.metadata import language_match


@pytest.mark.rule("P-LANG-01", case="pass")
def test_english_call_passes():
    call = make_call(language="en")
    assert language_match(call, params=None) == []


@pytest.mark.rule("P-LANG-01", case="pass")
def test_hinglish_call_passes():
    call = make_call(language="hi-en")
    assert language_match(call, params=None) == []


@pytest.mark.rule("P-LANG-01", case="fail")
def test_unsupported_language():
    call = make_call(language="ta")
    findings = language_match(call, params=None)
    assert len(findings) == 1
    assert findings[0].rule_id == "P-LANG-01"
    assert findings[0].status == "violation"


def test_case_insensitive_match():
    call = make_call(language="EN")
    assert language_match(call, params=None) == []

# ---- P-LAT-01: latency_and_dead_air ----
from sentinel.policy import LatencyParams
from sentinel.tier1.metadata import latency_and_dead_air


LAT_PARAMS = LatencyParams(
    dead_air_max_s=8.0,
    response_latency_max_s=5.0,
    talk_over_max_s=2.0,
)


@pytest.mark.rule("P-LAT-01", case="pass")
def test_normal_timing_passes():
    call = make_call(turns=[
        make_turn(0, speaker="agent", start=0.0, end=3.0, text="hello"),
        make_turn(1, speaker="customer", start=3.5, end=5.0, text="hi"),
        make_turn(2, speaker="agent", start=6.0, end=9.0, text="ok"),
    ])
    assert latency_and_dead_air(call, LAT_PARAMS) == []


@pytest.mark.rule("P-LAT-01", case="fail")
def test_dead_air_exceeded():
    # 10s gap between agent turn 0 end and customer turn 1 start
    call = make_call(turns=[
        make_turn(0, speaker="agent", start=0.0, end=3.0, text="hello"),
        make_turn(1, speaker="customer", start=13.0, end=14.0, text="hi"),
    ])
    findings = latency_and_dead_air(call, LAT_PARAMS)
    assert len(findings) == 1
    assert "dead air" in findings[0].reason


@pytest.mark.rule("P-LAT-01", case="fail")
def test_response_latency_exceeded():
    # 7s gap between customer end and agent start (> 5s resp, < 8s dead air)
    call = make_call(turns=[
        make_turn(0, speaker="customer", start=0.0, end=2.0, text="question"),
        make_turn(1, speaker="agent", start=9.0, end=12.0, text="answer"),
    ])
    findings = latency_and_dead_air(call, LAT_PARAMS)
    assert len(findings) == 1
    assert "response latency" in findings[0].reason


def test_dead_air_at_boundary_passes():
    # exactly 8.0s gap -> dead-air passes (<=)
    call = make_call(turns=[
        make_turn(0, speaker="agent", start=0.0, end=2.0, text="a"),
        make_turn(1, speaker="customer", start=10.0, end=11.0, text="b"),
    ])
    assert latency_and_dead_air(call, LAT_PARAMS) == []


def test_no_turns_vacuous():
    # single turn -> no pairs -> no findings
    call = make_call(turns=[
        make_turn(0, speaker="agent", start=0.0, end=3.0, text="hello"),
    ])
    assert latency_and_dead_air(call, LAT_PARAMS) == []

def test_talk_over_violation():
    """Overlap > talk_over_max_s (2.0) is a violation."""
    call = make_call(turns=[
        make_turn(0, speaker="agent", start=0.0, end=10.0, text="long speech"),
        make_turn(1, speaker="customer", start=5.0, end=8.0, text="interrupt"),
    ])
    findings = latency_and_dead_air(call, LAT_PARAMS)
    assert len(findings) == 1
    assert "talk-over" in findings[0].reason


def test_talk_over_within_limit_passes():
    """Overlap <= talk_over_max_s (2.0) is normal conversational overlap."""
    call = make_call(turns=[
        make_turn(0, speaker="agent", start=0.0, end=5.0, text="a"),
        make_turn(1, speaker="customer", start=4.0, end=6.0, text="b"),
    ])
    assert latency_and_dead_air(call, LAT_PARAMS) == []

def test_invalid_customer_tz_fails_closed():
    """A malformed customer_tz string (passes schema min_length=1 but isn't
    a valid IANA tz) must not crash the pipeline. It must return an uncertain
    finding that routes to REVIEW."""
    from sentinel.schema import Call, Turn
    from sentinel.tier1.metadata import call_window
    from sentinel.policy import load_rules
    from pathlib import Path

    policy = Path(__file__).resolve().parents[3] / "policy" / "policy.yaml"
    params = next(r.params for r in load_rules(policy) if r.id == "P-TIME-01")

    call = Call(
        call_id="c_bad_tz",
        started_at="2026-12-03T14:20:00+05:30",
        customer_tz="Mars/Olympus",  # invalid IANA key
        language="en",
        turns=[Turn(idx=0, speaker="agent", start=0.0, end=1.0,
                    text="hello", asr_conf=0.95)],
    )

    findings = call_window(call, params)
    # Must NOT raise; must return an uncertain finding.
    assert len(findings) == 1
    assert findings[0].rule_id == "P-TIME-01"
    assert findings[0].status == "uncertain"
    assert "Mars/Olympus" in findings[0].reason


def test_invalid_tz_routes_to_review_end_to_end():
    """The full pipeline (aggregate) turns the uncertain finding into REVIEW."""
    from sentinel.ingest import ingest
    from sentinel.tier1.metadata import call_window
    from sentinel.verdict import aggregate
    from sentinel.policy import load_rules
    from pathlib import Path

    policy = Path(__file__).resolve().parents[3] / "policy" / "policy.yaml"
    params = next(r.params for r in load_rules(policy) if r.id == "P-TIME-01")

    payload = {
        "call_id": "c_bad_tz_2",
        "started_at": "2026-12-03T14:20:00+05:30",
        "customer_tz": "Not/AZone",
        "language": "en",
        "turns": [{"idx": 0, "speaker": "agent", "start": 0.0, "end": 1.0,
                   "text": "hello", "asr_conf": 0.95}],
    }
    ing = ingest(payload)
    assert ing.call is not None
    findings = call_window(ing.call, params)
    verdict = aggregate(ing, findings)
    assert verdict.status == "REVIEW", (
        f"invalid customer_tz should route to REVIEW, got {verdict.status}"
    )
