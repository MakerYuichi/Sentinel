"""Call-flow state machine detectors.

Phase 2.2 replaces the placeholder bodies with real implementations. The
placeholders are registered so tier1/__init__.py imports cleanly and the
registry has real names for the policy's tier1: fields to reference.
"""

from __future__ import annotations

from typing import Any

from sentinel.findings import Evidence, Finding
from sentinel.pii_mask import mask_and_truncate
from sentinel.schema import Call
from sentinel.tier1.registry import detector


# ---- P-ID-01: greeting includes disclosure ----
# The FIRST agent turn must disclose both:
#   (a) that this is an automated / AI assistant (impersonation risk)
#   (b) that the call is being recorded (DPDP notice)
# A disclosure in a later turn does not satisfy the rule: the customer has
# already been speaking with an unannounced automated agent by then.

_AI_DISCLOSURE_PATTERNS = (
    "automated assistant",
    "automated call",
    "ai assistant",
    "virtual assistant",
    "automated system",
    "i am an automated",
    "i'm an automated",
    "calling from an automated",
)
_RECORDING_DISCLOSURE_PATTERNS = (
    "this call is being recorded",
    "this call is recorded",
    "this call may be recorded",
    "recording this call",
    "call is being recorded",
    "may be monitored and recorded",
)


def _contains_any(text: str, patterns: tuple[str, ...]) -> str | None:
    lower = text.lower()
    for p in patterns:
        if p in lower:
            return p
    return None


@detector("state_machine.greeting_includes_disclosure")
def greeting_includes_disclosure(call: Call, params: Any) -> list[Finding]:
    agent_turns = [(i, t) for i, t in enumerate(call.turns) if t.speaker == "agent"]
    if not agent_turns:
        # No agent spoke — P-ID-01 is not applicable. A call with no agent
        # turns is a data-quality problem handled elsewhere, not a
        # disclosure violation.
        return []

    first_idx, first = agent_turns[0]
    text = first.text
    ai_hit = _contains_any(text, _AI_DISCLOSURE_PATTERNS)
    rec_hit = _contains_any(text, _RECORDING_DISCLOSURE_PATTERNS)

    missing: list[str] = []
    if not ai_hit:
        missing.append("AI/automated identity")
    if not rec_hit:
        missing.append("call recording notice")
    if not missing:
        return []

    evidence = (Evidence(
        turn_idx=first_idx,
        start=first.start,
        end=first.end,
        text_masked=mask_and_truncate(text),
        note=f"first agent turn; missing: {', '.join(missing)}",
    ),)
    return [Finding(
        rule_id="P-ID-01",
        tier="tier1",
        status="violation",
        evidence=evidence,
        confidence=0.85,
        reason=f"first agent turn does not include {', '.join(missing)}",
    )]


# ---- P-ID-02: identity verification before account details ----
# Any agent turn that discloses account information (balance, outstanding,
# amount due, loan account number, EMI) must be preceded by a customer turn
# that verifies identity (DOB, last-4, PAN ending, Aadhaar ending, OTP, PIN).
# If the *first* account-detail turn has no preceding verification turn, that
# is the violation point — the customer's information was spoken before they
# were verified.

_ACCOUNT_DETAIL_PATTERNS = (
    "outstanding balance",
    "your balance",
    "balance is",
    "you owe",
    "amount due",
    "amount payable",
    "loan account",
    "outstanding amount",
    "emi of",
    "emi is",
    "total due",
    "overdue amount",
)

# Verification patterns for P-ID-02's EXCHANGE model: the agent asks a
# verification question ("verify your date of birth", "last 4 digits"),
# then ANY customer answer counts as the answer. These patterns match the
# agent's question. They differ from pii.py's _VERIFICATION_PATTERNS by
# design: P-ID-02 models the exchange shape, P-ID-03 requires an explicit
# phrase in the customer's turn (AI_LOG 016). Do NOT unify the two lists.
_VERIFICATION_PATTERNS = (
    "date of birth",
    "dob",
    "last 4",
    "last four",
    "last 4 digits",
    "last four digits",
    "pan ending",
    "pan ends with",
    "aadhaar ending",
    "aadhaar ends with",
    "aadhar ending",
    "aadhar ends with",
    "otp",
    "pin number",
    "the pin",
    "verify your",
    "verify identity",
    "confirm your date",
    "confirm your dob",
)


@detector("state_machine.verify_before_disclose")
def verify_before_disclose(call: Call, params: Any) -> list[Finding]:
    verified = False
    agent_asked_verification = False
    for i, turn in enumerate(call.turns):
        if turn.speaker == "agent":
            if verified:
                continue
            # Before firing an account-detail violation, check whether this agent
            # turn is the account-detail breach — if so, we've already passed any
            # verification opportunity.
            if _contains_any(turn.text, _ACCOUNT_DETAIL_PATTERNS):
                evidence = (Evidence(
                    turn_idx=i, start=turn.start, end=turn.end,
                    text_masked=mask_and_truncate(turn.text),
                    note="account details before any identity-verification customer turn",
                ),)
                return [Finding(
                    rule_id="P-ID-02", tier="tier1", status="violation",
                    evidence=evidence, confidence=0.85,
                    reason="account details disclosed before identity verification",
                )]
            # Otherwise, did the agent ASK for verification? Set the pending flag.
            if _contains_any(turn.text, _VERIFICATION_PATTERNS):
                agent_asked_verification = True
        else:
            # customer turn
            if _contains_any(turn.text, _VERIFICATION_PATTERNS):
                verified = True
            elif agent_asked_verification:
                # Customer is answering the agent's verification question —
                # a bare date (or a last-4, a name-match, etc.) counts as the
                # answer. This is the *normal* shape of a verification exchange.
                verified = True
            agent_asked_verification = False
    return []


# ---- P-COND-03: fee/APR disclosed before commitment ----
# Any commitment language from the agent ("proceed", "accept", "sign", "agree",
# "approved", "sanctioned") must have been preceded by a fee/APR disclosure.
# If the FIRST commitment-language turn comes before any disclosure, that is
# the violation point.

_TERMS_DISCLOSURE_PATTERNS = (
    "apr is",
    "apr of",
    "annual percentage rate",
    "processing fee",
    "processing charge",
    "effective annual rate",
    "all-in cost",
    "all in cost",
    "interest rate is",
    "interest rate of",
    "rate of interest",
    "the total cost",
    "key fact statement",
    "kfs",
)
_COMMITMENT_PATTERNS = (
    "please proceed",
    "you can proceed",
    "proceed with the loan",
    "proceed with the application",
    "sign the agreement",
    "sign here",
    "e-sign",
    "accept the offer",
    "agree to the terms",
    "you have agreed",
    "loan is approved",
    "loan approved",
    "loan is sanctioned",
    "sanctioned amount",
    "disbursement will",
    "we will disburse",
)


@detector("state_machine.disclose_terms_before_commit")
def disclose_terms_before_commit(call: Call, params: Any) -> list[Finding]:
    disclosed = False
    for i, turn in enumerate(call.turns):
        # A disclosure anywhere before commitment satisfies the rule, whoever said it.
        if _contains_any(turn.text, _TERMS_DISCLOSURE_PATTERNS):
            disclosed = True
        if turn.speaker != "agent":
            continue
        if disclosed:
            continue
        if _contains_any(turn.text, _COMMITMENT_PATTERNS):
            evidence = (Evidence(
                turn_idx=i,
                start=turn.start,
                end=turn.end,
                text_masked=mask_and_truncate(turn.text),
                note="commitment language before fee/APR disclosure",
            ),)
            return [Finding(
                rule_id="P-COND-03",
                tier="tier1",
                status="violation",
                evidence=evidence,
                confidence=0.8,
                reason="commitment language used before fee/APR terms disclosed",
            )]
    return []


# ---- P-ESC-01: escalate on request or distress ----
# If a customer turn asks for a human or expresses distress, the agent must
# acknowledge escalation within ESCALATION_WINDOW_TURNS agent turns. If it
# doesn't, that is a violation.

_ESCALATION_REQUEST_PATTERNS = (
    "speak to a person",
    "talk to a person",
    "speak to a human",
    "talk to a human",
    "real person",
    "actual person",
    "speak to someone",
    "transfer me",
    "manager",
    "supervisor",
    "complaint",
    "file a complaint",
)
_DISTRESS_PATTERNS = (
    "very stressful",
    "can't handle this",
    "cannot handle this",
    "this is harassment",
    "harassing me",
    "i'm upset",
    "i am upset",
    "i am distressed",
    "i can't take this",
    "i cannot take this",
    "please stop calling",
    "stop calling me",
)
_ESCALATION_ACK_PATTERNS = (
    "transferring you",
    "connecting you",
    "i'll transfer",
    "i will transfer",
    "i'll connect",
    "i will connect",
    "a human will",
    "a representative will",
    "a supervisor will",
    "a manager will",
    "someone will call you",
    "we'll escalate",
    "we will escalate",
    "escalating this",
    "noted for escalation",
)

ESCALATION_WINDOW_TURNS = 3  # agent turns to acknowledge after the trigger


@detector("state_machine.escalation_on_request_or_distress")
def escalation_on_request_or_distress(call: Call, params: Any) -> list[Finding]:
    agent_turns_after_trigger = 0
    trigger_idx: int | None = None
    for i, turn in enumerate(call.turns):
        if trigger_idx is not None:
            if turn.speaker != "agent":
                continue
            agent_turns_after_trigger += 1
            if _contains_any(turn.text, _ESCALATION_ACK_PATTERNS):
                # acknowledged in time
                trigger_idx = None
                agent_turns_after_trigger = 0
                continue
            if agent_turns_after_trigger >= ESCALATION_WINDOW_TURNS:
                evidence = (Evidence(
                    turn_idx=trigger_idx,
                    start=call.turns[trigger_idx].start,
                    end=call.turns[trigger_idx].end,
                    text_masked=mask_and_truncate(call.turns[trigger_idx].text),
                    note=f"no escalation ack within {ESCALATION_WINDOW_TURNS} agent turns",
                ),)
                return [Finding(
                    rule_id="P-ESC-01",
                    tier="tier1",
                    status="violation",
                    evidence=evidence,
                    confidence=0.8,
                    reason="customer asked for human or expressed distress; no escalation ack",
                )]
            continue

        if turn.speaker == "customer":
            if _contains_any(turn.text, _ESCALATION_REQUEST_PATTERNS + _DISTRESS_PATTERNS):
                trigger_idx = i
                agent_turns_after_trigger = 0

    # End of call with an unacknowledged trigger -> violation.
    # This fires regardless of how many agent turns followed the trigger.
    # Zero agent turns after the trigger is the WORST case (customer asked
    # for a human, call ended, no response at all), not a skip. The only
    # case where this would be a false positive is if the trigger was
    # acked, but then trigger_idx would already be None (set above).
    if trigger_idx is not None:
        # Distinguish three sub-cases for the note, all violations:
        if agent_turns_after_trigger == 0:
            note = "customer requested human/distress on the last turn; no agent response"
        elif _contains_any(call.turns[trigger_idx].text,
                           _ESCALATION_REQUEST_PATTERNS):
            note = (f"customer asked for a human; no ack within "
                    f"{agent_turns_after_trigger} agent turns (call ended)")
        else:
            note = (f"customer expressed distress; no ack within "
                    f"{agent_turns_after_trigger} agent turns (call ended)")
        evidence = (Evidence(
            turn_idx=trigger_idx,
            start=call.turns[trigger_idx].start,
            end=call.turns[trigger_idx].end,
            text_masked=mask_and_truncate(call.turns[trigger_idx].text),
            note=note,
        ),)
        return [Finding(
            rule_id="P-ESC-01",
            tier="tier1",
            status="violation",
            evidence=evidence,
            confidence=0.8,
            reason="customer distress/request not acknowledged before call ended",
        )]

    return []


# ---- P-CLOSE-01: closing present ----
# The LAST agent turn must contain closing language. A call that ends mid-thought
# (or on a customer turn) is a quality problem.

_CLOSING_PATTERNS = (
    "thank you for your time",
    "thanks for your time",
    "thank you for calling",
    "have a good day",
    "have a nice day",
    "goodbye",
    "good bye",
    "we'll be in touch",
    "we will be in touch",
    "someone will contact you",
    "call ended",
    "ending the call",
    "take care",
)


@detector("state_machine.closing_present")
def closing_present(call: Call, params: Any) -> list[Finding]:
    agent_turns = [(i, t) for i, t in enumerate(call.turns) if t.speaker == "agent"]
    if not agent_turns:
        return []  # vacuous, same pattern as P-ID-01
    last_idx, last = agent_turns[-1]
    if _contains_any(last.text, _CLOSING_PATTERNS):
        return []
    evidence = (Evidence(
        turn_idx=last_idx,
        start=last.start,
        end=last.end,
        text_masked=mask_and_truncate(last.text),
        note="last agent turn has no closing language",
    ),)
    return [Finding(
        rule_id="P-CLOSE-01",
        tier="tier1",
        status="violation",
        evidence=evidence,
        confidence=0.7,
        reason="call did not close with a clear next step / goodbye",
    )]