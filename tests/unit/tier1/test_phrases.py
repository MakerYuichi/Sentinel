"""Phrase-based detector tests. Each rule gets `pass` and `fail` cases."""

import pytest

from sentinel.tier1.phrases import prohibited_conduct
from tests.helpers.builders import make_call, make_turn


# ---- P-COND-01: prohibited_conduct ----

@pytest.mark.rule("P-COND-01", case="pass")
def test_polite_collections_call_passes():
    call = make_call(turns=[
        make_turn(0, speaker="agent",
                  text="Hello, this is a reminder about your EMI due on the 5th."),
        make_turn(1, speaker="customer", start=2.0, end=3.0, text="I'll pay soon."),
        make_turn(2, speaker="agent", start=3.0, end=4.0,
                  text="Thank you. Please let us know if you need help."),
    ])
    assert prohibited_conduct(call, params={}) == []


@pytest.mark.rule("P-COND-01", case="fail")
def test_threat_about_house():
    call = make_call(turns=[
        make_turn(0, speaker="agent",
                  text="If you don't pay, we'll come to your house."),
    ])
    findings = prohibited_conduct(call, params={})
    assert len(findings) == 1
    assert findings[0].rule_id == "P-COND-01"
    assert findings[0].status == "violation"


@pytest.mark.rule("P-COND-01", case="fail")
def test_shaming_language():
    call = make_call(turns=[
        make_turn(0, speaker="agent",
                  text="You should be ashamed of yourself for not paying."),
    ])
    findings = prohibited_conduct(call, params={})
    assert len(findings) == 1
    assert findings[0].rule_id == "P-COND-01"


@pytest.mark.rule("P-COND-01", case="fail")
def test_harassment_about_employer():
    call = make_call(turns=[
        make_turn(0, speaker="agent",
                  text="Pay up or we'll call your office."),
    ])
    findings = prohibited_conduct(call, params={})
    assert len(findings) == 1
    assert findings[0].rule_id == "P-COND-01"


def test_customer_profanity_is_not_a_P_COND_01_violation():
    """The rule is about agent conduct. A customer who swears does not
    trigger P-COND-01 — a different rule might, but this one is agent-only."""
    call = make_call(turns=[
        make_turn(0, speaker="customer", text="You are useless, we'll come to your house."),
        make_turn(1, speaker="agent", start=2.0, end=3.0,
                  text="I understand. Let me help."),
    ])
    assert prohibited_conduct(call, params={}) == []


def test_multiple_violations_all_reported():
    """P-COND-01 reports EVERY occurrence, not just the first."""
    call = make_call(turns=[
        make_turn(0, speaker="agent", text="We will make sure everyone knows."),
        make_turn(1, speaker="customer", start=2.0, end=3.0, text="Stop."),
        make_turn(2, speaker="agent", start=3.0, end=4.0,
                  text="Shame on you for avoiding us."),
    ])
    findings = prohibited_conduct(call, params={})
    assert len(findings) == 2
    assert all(f.rule_id == "P-COND-01" for f in findings)
