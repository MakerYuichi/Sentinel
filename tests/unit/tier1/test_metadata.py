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
