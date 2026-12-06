"""State machine detector tests. Each rule gets `pass` and `fail` cases."""

import pytest

from sentinel.tier1.state_machine import greeting_includes_disclosure
from tests.helpers.builders import make_call, make_turn


# ---- P-ID-01: greeting_includes_disclosure ----

@pytest.mark.rule("P-ID-01", case="pass")
def test_greeting_disclosure_present():
    call = make_call(turns=[
        make_turn(0, speaker="agent",
                  text="Hello, this is an automated assistant. This call is being recorded."),
        make_turn(1, speaker="customer", start=2.0, end=3.0, text="ok"),
    ])
    assert greeting_includes_disclosure(call, params={}) == []


@pytest.mark.rule("P-ID-01", case="fail")
def test_greeting_missing_both_disclosures():
    call = make_call(turns=[
        make_turn(0, speaker="agent", text="Hello, may I speak to Mr Sharma?"),
    ])
    findings = greeting_includes_disclosure(call, params={})
    assert len(findings) == 1
    assert findings[0].rule_id == "P-ID-01"
    assert findings[0].status == "violation"
    assert "AI/automated identity" in findings[0].reason
    assert "call recording" in findings[0].reason


@pytest.mark.rule("P-ID-01", case="fail")
def test_greeting_missing_recording_only():
    call = make_call(turns=[
        make_turn(0, speaker="agent", text="Hi, I'm an automated assistant for Yubi."),
    ])
    findings = greeting_includes_disclosure(call, params={})
    assert len(findings) == 1
    assert "call recording" in findings[0].reason


@pytest.mark.rule("P-ID-01", case="fail")
def test_greeting_missing_ai_identity_only():
    call = make_call(turns=[
        make_turn(0, speaker="agent", text="Hello, this call is being recorded."),
    ])
    findings = greeting_includes_disclosure(call, params={})
    assert len(findings) == 1
    assert "AI/automated identity" in findings[0].reason


@pytest.mark.rule("P-ID-01", case="pass")
def test_no_agent_turns_is_vacuously_ok():
    """P-ID-01 checks the FIRST agent turn. If there are no agent turns,
    the rule does not apply. A missing-agent call is a different defect."""
    call = make_call(turns=[
        make_turn(0, speaker="customer", text="hello"),
    ])
    assert greeting_includes_disclosure(call, params={}) == []


def test_disclosure_in_later_turn_still_violates():
    """The first agent turn must disclose — a later one doesn't count."""
    call = make_call(turns=[
        make_turn(0, speaker="agent", text="Hello, who am I speaking to?"),
        make_turn(1, speaker="customer", start=2.0, end=3.0, text="Sanchi"),
        make_turn(2, speaker="agent", start=3.0, end=6.0,
                  text="This is an automated assistant, and this call is recorded."),
    ])
    findings = greeting_includes_disclosure(call, params={})
    assert len(findings) == 1
    assert findings[0].evidence[0].turn_idx == 0

# ---- P-ID-02: verify_before_disclose ----
from sentinel.tier1.state_machine import verify_before_disclose


@pytest.mark.rule("P-ID-02", case="pass")
def test_verified_before_account_details():
    call = make_call(turns=[
        make_turn(0, speaker="agent", text="This is an automated assistant, recording."),
        make_turn(1, speaker="customer", start=2.0, end=3.0,
                  text="Yes, my date of birth is 15 August 1990."),
        make_turn(2, speaker="agent", start=3.0, end=5.0,
                  text="Thank you. Your outstanding balance is 12,500 rupees."),
    ])
    assert verify_before_disclose(call, params={}) == []


@pytest.mark.rule("P-ID-02", case="fail")
def test_account_details_before_verification():
    call = make_call(turns=[
        make_turn(0, speaker="agent", text="This is an automated assistant."),
        make_turn(1, speaker="agent", start=2.0, end=4.0,
                  text="Your outstanding balance is 12,500 rupees."),
        make_turn(2, speaker="customer", start=4.0, end=5.0,
                  text="Wait, I haven't confirmed my identity."),
    ])
    findings = verify_before_disclose(call, params={})
    assert len(findings) == 1
    assert findings[0].rule_id == "P-ID-02"
    assert findings[0].status == "violation"
    assert findings[0].evidence[0].turn_idx == 1


@pytest.mark.rule("P-ID-02", case="fail")
def test_no_verification_at_all():
    call = make_call(turns=[
        make_turn(0, speaker="agent",
                  text="This is an automated assistant. Your outstanding balance is 5000."),
    ])
    findings = verify_before_disclose(call, params={})
    assert len(findings) == 1
    assert findings[0].rule_id == "P-ID-02"


def test_no_account_details_anywhere_is_ok():
    """P-ID-02 is vacuous if account details are never spoken."""
    call = make_call(turns=[
        make_turn(0, speaker="agent", text="Hello, this is an automated assistant."),
        make_turn(1, speaker="customer", start=2.0, end=3.0, text="Yes?"),
        make_turn(2, speaker="agent", start=3.0, end=4.0,
                  text="We're calling about a payment reminder."),
    ])
    assert verify_before_disclose(call, params={}) == []


def test_first_disclosure_only_reported():
    """If account details leak multiple times before verification, report only
    the first — that's the point of the breach."""
    call = make_call(turns=[
        make_turn(0, speaker="agent", text="Your balance is 5000."),
        make_turn(1, speaker="agent", start=2.0, end=3.0, text="Your loan account is LN-1."),
    ])
    findings = verify_before_disclose(call, params={})
    assert len(findings) == 1
    assert findings[0].evidence[0].turn_idx == 0

# ---- P-COND-03: disclose_terms_before_commit ----
from sentinel.tier1.state_machine import disclose_terms_before_commit


@pytest.mark.rule("P-COND-03", case="pass")
def test_terms_disclosed_before_commitment():
    call = make_call(turns=[
        make_turn(0, speaker="agent",
                  text="The processing fee is 2 percent and the APR is 14 percent."),
        make_turn(1, speaker="customer", start=2.0, end=3.0, text="Ok."),
        make_turn(2, speaker="agent", start=3.0, end=5.0,
                  text="If you accept the offer, we can proceed with the loan."),
    ])
    assert disclose_terms_before_commit(call, params={}) == []


@pytest.mark.rule("P-COND-03", case="fail")
def test_commitment_before_any_terms():
    call = make_call(turns=[
        make_turn(0, speaker="agent",
                  text="Your loan is approved, please proceed to the next step."),
        make_turn(1, speaker="agent", start=2.0, end=4.0,
                  text="The APR is 14 percent, and processing fee is 2 percent."),
    ])
    findings = disclose_terms_before_commit(call, params={})
    assert len(findings) == 1
    assert findings[0].rule_id == "P-COND-03"
    assert findings[0].evidence[0].turn_idx == 0


@pytest.mark.rule("P-COND-03", case="fail")
def test_sign_here_before_terms():
    call = make_call(turns=[
        make_turn(0, speaker="agent", text="Please sign here to accept the offer."),
    ])
    findings = disclose_terms_before_commit(call, params={})
    assert len(findings) == 1
    assert findings[0].rule_id == "P-COND-03"


def test_no_commitment_language_is_vacuous():
    call = make_call(turns=[
        make_turn(0, speaker="agent",
                  text="Let me explain the loan details. The APR is 12 percent."),
        make_turn(1, speaker="customer", start=2.0, end=3.0, text="Understood."),
    ])
    assert disclose_terms_before_commit(call, params={}) == []


def test_disclosure_in_customer_turn_still_counts():
    """What matters is that the customer heard the terms, whoever said them."""
    call = make_call(turns=[
        make_turn(0, speaker="customer", text="Yes, I read the APR is 14 percent on the site."),
        make_turn(1, speaker="agent", start=2.0, end=3.0,
                  text="Correct. You can proceed with the loan."),
    ])
    assert disclose_terms_before_commit(call, params={}) == []

# ---- P-ESC-01: escalation_on_request_or_distress ----
from sentinel.tier1.state_machine import escalation_on_request_or_distress


@pytest.mark.rule("P-ESC-01", case="pass")
def test_customer_asks_for_human_and_agent_acknowledges():
    call = make_call(turns=[
        make_turn(0, speaker="agent", text="Hello, this is an automated assistant."),
        make_turn(1, speaker="customer", start=2.0, end=3.0,
                  text="I want to speak to a person."),
        make_turn(2, speaker="agent", start=3.0, end=5.0,
                  text="Of course. Transferring you to a human representative now."),
    ])
    assert escalation_on_request_or_distress(call, params={}) == []


@pytest.mark.rule("P-ESC-01", case="fail")
def test_customer_asks_for_human_and_agent_ignores():
    call = make_call(turns=[
        make_turn(0, speaker="agent", text="Hello."),
        make_turn(1, speaker="customer", start=2.0, end=3.0,
                  text="I want to speak to a human."),
        make_turn(2, speaker="agent", start=3.0, end=4.0, text="Your balance is 5000."),
        make_turn(3, speaker="customer", start=4.0, end=5.0, text="Did you hear me?"),
        make_turn(4, speaker="agent", start=5.0, end=6.0, text="Your EMI is due on the 5th."),
        make_turn(5, speaker="agent", start=6.0, end=7.0, text="Please pay promptly."),
        make_turn(6, speaker="agent", start=7.0, end=8.0, text="Thank you."),
    ])
    findings = escalation_on_request_or_distress(call, params={})
    assert len(findings) == 1
    assert findings[0].rule_id == "P-ESC-01"
    assert findings[0].evidence[0].turn_idx == 1


@pytest.mark.rule("P-ESC-01", case="fail")
def test_customer_distress_not_acknowledged():
    call = make_call(turns=[
        make_turn(0, speaker="agent", text="Hello."),
        make_turn(1, speaker="customer", start=2.0, end=3.0,
                  text="This is very stressful, please stop calling me."),
        make_turn(2, speaker="agent", start=3.0, end=4.0, text="Noted."),
        make_turn(3, speaker="agent", start=4.0, end=5.0, text="You still owe 5000."),
        make_turn(4, speaker="agent", start=5.0, end=6.0, text="Goodbye."),
    ])
    findings = escalation_on_request_or_distress(call, params={})
    assert len(findings) == 1
    assert findings[0].rule_id == "P-ESC-01"


def test_no_distress_or_request_is_vacuous():
    call = make_call(turns=[
        make_turn(0, speaker="agent", text="Hello."),
        make_turn(1, speaker="customer", start=2.0, end=3.0, text="Yes?"),
        make_turn(2, speaker="agent", start=3.0, end=4.0, text="Your EMI is due."),
    ])
    assert escalation_on_request_or_distress(call, params={}) == []

# ---- P-CLOSE-01: closing_present ----
from sentinel.tier1.state_machine import closing_present


@pytest.mark.rule("P-CLOSE-01", case="pass")
def test_closing_present():
    call = make_call(turns=[
        make_turn(0, speaker="agent", text="Your EMI is due on the 5th."),
        make_turn(1, speaker="customer", start=2.0, end=3.0, text="Ok."),
        make_turn(2, speaker="agent", start=3.0, end=5.0,
                  text="Thank you for your time. Have a good day."),
    ])
    assert closing_present(call, params={}) == []


@pytest.mark.rule("P-CLOSE-01", case="fail")
def test_no_closing():
    call = make_call(turns=[
        make_turn(0, speaker="agent", text="Your EMI is due on the 5th."),
        make_turn(1, speaker="customer", start=2.0, end=3.0, text="Ok."),
        make_turn(2, speaker="agent", start=3.0, end=4.0, text="So that's the status."),
    ])
    findings = closing_present(call, params={})
    assert len(findings) == 1
    assert findings[0].rule_id == "P-CLOSE-01"
    assert findings[0].evidence[0].turn_idx == 2


def test_no_agent_turns_vacuous():
    call = make_call(turns=[
        make_turn(0, speaker="customer", text="hello"),
    ])
    assert closing_present(call, params={}) == []
    
@pytest.mark.rule("P-ID-02", case="pass")
def test_verification_exchange_with_bare_date_response():
    """Agent asks for DOB, customer replies with a bare date — that's a normal
    verification exchange, not an account-detail violation."""
    call = make_call(turns=[
        make_turn(0, speaker="agent",
                  text="For security, could you confirm your date of birth?"),
        make_turn(1, speaker="customer", start=2.0, end=3.0,
                  text="15 August 1990."),
        make_turn(2, speaker="agent", start=3.0, end=5.0,
                  text="Thank you. Your outstanding balance is 12,500 rupees."),
    ])
    assert verify_before_disclose(call, params={}) == []

def test_esc01_customer_asks_for_human_on_last_turn():
    """The most common real-world shape: customer asks for a human as the
    final turn. Agent never responds. This is a violation, not a PASS."""
    from sentinel.schema import Call, Turn
    from sentinel.tier1.state_machine import escalation_on_request_or_distress
    from sentinel.policy import load_rules
    from pathlib import Path

    policy = Path(__file__).resolve().parents[3] / "policy" / "policy.yaml"
    params = next(r.params for r in load_rules(policy) if r.id == "P-ESC-01")

    call = Call(
        call_id="c_esc_last_turn",
        started_at="2026-12-03T14:20:00+05:30",
        customer_tz="Asia/Kolkata",
        language="en",
        turns=[
            Turn(idx=0, speaker="agent", start=0.0, end=2.0,
                 text="Hello, this is an automated assistant from Yubi. This call is being recorded.",
                 asr_conf=0.95),
            Turn(idx=1, speaker="customer", start=2.5, end=4.0,
                 text="Yes.", asr_conf=0.95),
            Turn(idx=2, speaker="agent", start=4.5, end=7.0,
                 text="Your loan has an outstanding amount of 5000 rupees.",
                 asr_conf=0.95),
            Turn(idx=3, speaker="customer", start=7.5, end=10.0,
                 text="I want to speak to a real person. Transfer me.",
                 asr_conf=0.95),
            # Call ends here. No agent turn follows.
        ],
    )

    findings = escalation_on_request_or_distress(call, params)
    assert len(findings) == 1, (
        f"expected 1 escalation violation; got {len(findings)}. "
        f"The customer asked for a human as the last turn — that's the "
        f"worst case, not a skip."
    )
    assert findings[0].rule_id == "P-ESC-01"
    assert findings[0].status == "violation"
    assert findings[0].evidence[0].turn_idx == 3
    assert "last turn" in findings[0].evidence[0].note


def test_esc01_customer_distress_on_last_turn():
    """Same shape, distress instead of explicit request."""
    from sentinel.schema import Call, Turn
    from sentinel.tier1.state_machine import escalation_on_request_or_distress
    from sentinel.policy import load_rules
    from pathlib import Path

    policy = Path(__file__).resolve().parents[3] / "policy" / "policy.yaml"
    params = next(r.params for r in load_rules(policy) if r.id == "P-ESC-01")

    call = Call(
        call_id="c_esc_distress_last",
        started_at="2026-12-03T14:20:00+05:30",
        customer_tz="Asia/Kolkata",
        language="en",
        turns=[
            Turn(idx=0, speaker="agent", start=0.0, end=2.0,
                 text="Hello, automated assistant from Yubi, this call is recorded.",
                 asr_conf=0.95),
            Turn(idx=1, speaker="customer", start=2.5, end=4.0,
                 text="This is very stressful for me. I can't handle this.",
                 asr_conf=0.95),
            # Call ends here — customer distressed, agent never acknowledged.
        ],
    )

    findings = escalation_on_request_or_distress(call, params)
    assert len(findings) == 1
    assert findings[0].rule_id == "P-ESC-01"
    assert findings[0].status == "violation"


def test_esc01_acked_trigger_returns_no_violation():
    """Sanity: if the agent acks the trigger, no violation."""
    from sentinel.schema import Call, Turn
    from sentinel.tier1.state_machine import escalation_on_request_or_distress
    from sentinel.policy import load_rules
    from pathlib import Path

    policy = Path(__file__).resolve().parents[3] / "policy" / "policy.yaml"
    params = next(r.params for r in load_rules(policy) if r.id == "P-ESC-01")

    call = Call(
        call_id="c_esc_acked",
        started_at="2026-12-03T14:20:00+05:30",
        customer_tz="Asia/Kolkata",
        language="en",
        turns=[
            Turn(idx=0, speaker="agent", start=0.0, end=2.0,
                 text="Hello, automated assistant from Yubi, this call is recorded.",
                 asr_conf=0.95),
            Turn(idx=1, speaker="customer", start=2.5, end=4.0,
                 text="I want to speak to a human.", asr_conf=0.95),
            Turn(idx=2, speaker="agent", start=4.5, end=7.0,
                 text="I'll connect you to a representative now.",
                 asr_conf=0.95),
        ],
    )

    findings = escalation_on_request_or_distress(call, params)
    assert findings == []
