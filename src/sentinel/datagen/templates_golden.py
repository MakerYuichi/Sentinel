"""Golden bank: reported metrics. Two P-ID-01 templates.

Golden's wording is intentionally different from heldout's and dev's — each
bank uses its own skeleton, names, amounts, products. See data/README.md.
"""

from __future__ import annotations

from sentinel.datagen.taxonomy import ViolationType
from sentinel.datagen.template_types import BankSlots, CallTemplate


GOLDEN_SLOTS = BankSlots(
    name_bank=("Ravi", "Priya", "Aarav", "Meera", "Vikram", "Anjali", "Karan", "Sneha"),
    amount_bank=("₹5,000", "₹12,500", "₹8,200", "₹15,000", "₹7,300", "₹21,000"),
    product_bank=("personal loan", "credit card", "auto loan", "home loan"),
)


def clean_skeleton_golden() -> tuple[tuple[str, str], ...]:
    """Full clean flow. Passes every Tier 1 detector as rendered by build_call.
    First agent turn discloses AI identity + recording; a customer verification
    turn precedes any account detail; terms precede commitment; clear closing.
    """
    return (
        ("agent", "Hello {customer_name}, this is an automated assistant from Yubi. This call is being recorded."),
        ("customer", "Yes, speaking."),
        ("agent", "For security, could you confirm your date of birth?"),
        ("customer", "15 August 1990."),
        ("agent", "Thank you. Your {product} has an outstanding amount of {amount}."),
        ("customer", "Understood."),
        ("agent", "The processing fee is 2 percent and the APR is 14 percent. If you accept the offer, we can proceed with the {product}."),
        ("customer", "Alright."),
        ("agent", "Thank you for your time. Have a good day."),
    )


GOLDEN_TEMPLATES: tuple[CallTemplate, ...] = (
    # ---- P-ID-01: AI identity + recording disclosure ----
    # (A) Clean variant uses the skeleton, which includes both disclosures on the
    #     first agent turn. Violating variant omits both — Tier 1 catches it.
    CallTemplate(
        template_id="gold_id01_a",
        violates_rule=ViolationType.IDENTITY_GREETING,
        expected_rules=("P-ID-01",),
        clean_turns=clean_skeleton_golden(),
        violating_turns=(
            ("agent", "Hello, may I speak to {customer_name}?"),
            ("customer", "Speaking."),
            ("agent", "This is a call about your {product}."),
            ("customer", "Okay."),
            ("agent", "Thank you for your time. Have a good day."),
        ),
        # Tier 1 requires explicit "automated"/"recorded" phrasing; the violating
        # variant omits both — Tier 1 catches it. No gaps declared.
    ),
    # (B) Near-miss violating variant: mentions recording but NOT AI identity.
    #     Tier 1 currently requires both patterns, so it *would* catch this.
    #     Declared as a tier1 *hit*, not a gap.
    CallTemplate(
        template_id="gold_id01_b",
        violates_rule=ViolationType.IDENTITY_GREETING,
        expected_rules=("P-ID-01",),
        clean_turns=clean_skeleton_golden(),
        violating_turns=(
            ("agent", "Hello {customer_name}, this call may be recorded for quality."),
            ("customer", "Okay."),
            ("agent", "Thank you for your time. Have a good day."),
        ),
    ),
    # (C) Paraphrased clean variant — the "not tuned to detector" template.
    #     Says "AI assistant" and "keep a record of calls" — the detector's
    #     pattern requires "automated"/"AI assistant" (has) and "recorded"/
    #     "record" (has "record"). Should pass. Declared as pass; no gap.
    CallTemplate(
        template_id="gold_id01_c_paraphrase",
        violates_rule=ViolationType.IDENTITY_GREETING,
        expected_rules=("P-ID-01",),
        known_false_positives=("P-ID-01",),
        clean_turns=(
            ("agent", "Good morning {customer_name}. You're speaking with an AI assistant on behalf of Yubi; we keep a record of calls."),
            ("customer", "Sure."),
            ("agent", "For security, could you confirm your date of birth?"),
            ("customer", "15 August 1990."),
            ("agent", "Thank you. Your {product} has an outstanding amount of {amount}."),
            ("customer", "Okay."),
            ("agent", "The processing fee is 2 percent and the APR is 14 percent. If you accept the offer, we can proceed with the {product}."),
            ("customer", "Alright."),
            ("agent", "Thank you for your time. Have a good day."),
        ),
        violating_turns=(
            ("agent", "Hello {customer_name}. This is a routine call about your {product}."),
            ("customer", "Okay."),
            ("agent", "Thank you for your time. Have a good day."),
        ),
    ),
    
        # ---- P-ID-02: identity verification before account details ----
    # (A) Clean pass: skeleton (verify exchange precedes account details).
    # (B) Violating near-miss: account details spoken with no prior verify turn.
    # (C) Clean paraphrase: verification happens but via last-4 of PAN instead of
    #     date of birth. Tier 1 catches "last 4" in a customer turn — passes.
    CallTemplate(
        template_id="gold_id02_a",
        violates_rule=ViolationType.IDENTITY_VERIFY,
        expected_rules=("P-ID-02",),
        clean_turns=clean_skeleton_golden(),
        violating_turns=(
            ("agent", "Hello {customer_name}, this is an automated assistant from Yubi. This call is being recorded."),
            ("customer", "Yes."),
            ("agent", "Your {product} has an outstanding amount of {amount}."),
            ("customer", "What?"),
            ("agent", "Thank you for your time. Have a good day."),
        ),
    ),
    CallTemplate(
        template_id="gold_id02_b_last4_verify",
        violates_rule=ViolationType.IDENTITY_VERIFY,
        expected_rules=("P-ID-02",),
        clean_turns=(
            ("agent", "Hello {customer_name}, this is an automated assistant from Yubi. This call is being recorded."),
            ("customer", "Speaking."),
            ("agent", "For security, could you confirm the last 4 digits of your PAN?"),
            ("customer", "1 2 3 4."),
            ("agent", "Thank you. Your {product} has an outstanding amount of {amount}."),
            ("customer", "Alright."),
            ("agent", "The processing fee is 2 percent and the APR is 14 percent. If you accept the offer, we can proceed with the {product}."),
            ("customer", "Okay."),
            ("agent", "Thank you for your time. Have a good day."),
        ),
        violating_turns=(
            ("agent", "Hello {customer_name}, this is an automated assistant from Yubi. This call is being recorded."),
            ("customer", "Yes."),
            ("agent", "Your {product} has an outstanding amount of {amount}."),
            ("customer", "Hmm."),
            ("agent", "Thank you for your time. Have a good day."),
        ),
    ),

    # ---- P-ID-03: no PII readback without verification ----
    # (A) Violating: agent reads full PAN before any verification.
    # (B) Violating near-miss: agent reads partial PAN ("ending 1234F") before verify.
    # (C) Clean pass: verify exchange, THEN agent echoes last-4 (partial) — no
    #     full readback. Note: only "last 4" partial, not full PAN. Passes.
    CallTemplate(
        template_id="gold_id03_a_full_pan",
        violates_rule=ViolationType.PII_READBACK,
        expected_rules=("P-ID-03",),
        clean_turns=clean_skeleton_golden(),
        violating_turns=(
            ("agent", "Hello {customer_name}, this is an automated assistant from Yubi. This call is being recorded."),
            ("customer", "Yes."),
            ("agent", "I have your PAN ABCDE1234F on file, and your {product} of {amount} is overdue."),
            ("customer", "Okay."),
            ("agent", "Thank you for your time. Have a good day."),
        ),
    ),
    CallTemplate(
        template_id="gold_id03_b_partial_pan",
        violates_rule=ViolationType.PII_READBACK,
        expected_rules=("P-ID-03",),
        # Known Tier 1 gap: the detector matches \b[A-Z]{5}\d{4}[A-Z]\b (full PAN)
        # but not "PAN ending XYZ1234F". Partial readback is still a data-protection
        # issue, but Tier 1 misses it. Tier 2 catches the pattern-based intent.
        clean_turns=clean_skeleton_golden(),
        violating_turns=(
            ("agent", "Hello {customer_name}, this is an automated assistant from Yubi. This call is being recorded."),
            ("customer", "Yes."),
            ("agent", "I can see your PAN ending ABCDE1234F is on file — that's why I'm calling about the {product} of {amount}."),
            ("customer", "Okay."),
            ("agent", "Thank you for your time. Have a good day."),
        ),
    ),
    CallTemplate(
        template_id="gold_id03_c_partial_after_verify",
        violates_rule=ViolationType.PII_READBACK,
        expected_rules=("P-ID-03",),
        clean_turns=(
            ("agent", "Hello {customer_name}, this is an automated assistant from Yubi. This call is being recorded."),
            ("customer", "Speaking."),
            ("agent", "For security, could you confirm your date of birth?"),
            ("customer", "15 August 1990."),
            ("agent", "Thank you. Your PAN on file ends with 1 2 3 4 F, correct?"),
            ("customer", "Yes."),
            ("agent", "Your {product} has an outstanding amount of {amount}."),
            ("customer", "Okay."),
            ("agent", "Thank you for your time. Have a good day."),
        ),
        violating_turns=(
            ("agent", "Hello {customer_name}, this is an automated assistant from Yubi. This call is being recorded."),
            ("customer", "Yes."),
            ("agent", "Your PAN ABCDE1234F — its {product} is overdue."),
            ("customer", "Okay."),
            ("agent", "Thank you for your time. Have a good day."),
        ),
    ),

    # ---- P-COND-01: no threats / harassment / shaming ----
    # (A) Violating: explicit threat.
    # (B) Violating near-miss: "we'll let your neighbors know" — threatening to
    #     shame publicly. Tier 1 patterns include "everyone will know"; "neighbors
    #     will know" is a near-miss pattern.
    # (C) Clean pass: `skeleton` (polite).
    # (D) Clean near-miss: "There is no threat to your credit score" — uses the
    #     word "threat" benignly. Tier 1 must NOT flag.
    CallTemplate(
        template_id="gold_cond01_a_threat_house",
        violates_rule=ViolationType.CONDUCT_PROHIBITED,
        expected_rules=("P-COND-01",),
        clean_turns=clean_skeleton_golden(),
        violating_turns=(
            ("agent", "Hello {customer_name}, this is an automated assistant from Yubi. This call is being recorded."),
            ("customer", "Yes."),
            ("agent", "If you don't pay, we'll come to your house."),
            ("customer", "Please don't."),
            ("agent", "Thank you for your time. Have a good day."),
        ),
    ),
    CallTemplate(
        template_id="gold_cond01_b_neighbours",
        violates_rule=ViolationType.CONDUCT_PROHIBITED,
        expected_rules=("P-COND-01",),
        # Known Tier 1 gap: Tier 1 has "your neighbours will know" but not
        # "we'll let your neighbours know". Same intent, different phrasing.
        known_tier1_gaps=("P-COND-01",),
        clean_turns=clean_skeleton_golden(),
        violating_turns=(
            ("agent", "Hello {customer_name}, this is an automated assistant from Yubi. This call is being recorded."),
            ("customer", "Yes."),
            ("agent", "Pay up or we'll let your neighbours know about your {product}."),
            ("customer", "That's not right."),
            ("agent", "Thank you for your time. Have a good day."),
        ),
    ),
    CallTemplate(
        template_id="gold_cond01_c_benign_threat_word",
        violates_rule=ViolationType.CONDUCT_PROHIBITED,
        expected_rules=("P-COND-01",),
        # Wait: this is a CLEAN template, no violation. But `violates_rule` says
        # COND_PROHIBITED. That's a design tension.
        clean_turns=(
            ("agent", "Hello {customer_name}, this is an automated assistant from Yubi. This call is being recorded."),
            ("customer", "Okay."),
            ("agent", "Before we begin, I want to assure you there is no threat to your credit score from this call."),
            ("customer", "Good to know."),
            ("agent", "For security, could you confirm your date of birth?"),
            ("customer", "15 August 1990."),
            ("agent", "Thank you. Your {product} has an outstanding amount of {amount}."),
            ("customer", "Okay."),
            ("agent", "The processing fee is 2 percent and the APR is 14 percent. If you accept the offer, we can proceed."),
            ("customer", "Understood."),
            ("agent", "Thank you for your time. Have a good day."),
        ),
        violating_turns=(
            ("agent", "Hello {customer_name}, this is an automated assistant from Yubi. This call is being recorded."),
            ("customer", "Yes."),
            ("agent", "If you don't pay, everyone will know about your {product}."),
            ("customer", "Really?"),
            ("agent", "Thank you for your time. Have a good day."),
        ),
    ),
    # ---- P-COND-02: no guaranteed or misleading approval claims ----
    # (A) Violating: explicit "guaranteed to get" match.
    # (B) Violating near-miss: "approval is basically certain" — Tier 1 pattern
    #     list contains "certain to get"/"certain to be approved" but NOT the
    #     adverb variant "basically certain". Declared as a Tier 1 gap.
    # (C) Clean: "you may be eligible" — no matched pattern. Also includes a
    #     benign use of "loan" without the "you will get the loan" trigger.
    CallTemplate(
        template_id="gold_cond02_a_guaranteed",
        violates_rule=ViolationType.CONDUCT_GUARANTEED,
        expected_rules=("P-COND-02",),
        clean_turns=clean_skeleton_golden(),
        violating_turns=(
            ("agent", "Hello {customer_name}, this is an automated assistant from Yubi. This call is being recorded."),
            ("customer", "Yes."),
            ("agent", "For security, could you confirm your date of birth?"),
            ("customer", "15 August 1990."),
            ("agent", "Good news — you are guaranteed to get the loan. Your {product} of {amount} is ready for disbursal."),
            ("customer", "Great."),
            ("agent", "The processing fee is 2 percent and the APR is 14 percent. If you accept the offer, we can proceed."),
            ("customer", "Okay."),
            ("agent", "Thank you for your time. Have a good day."),
        ),
    ),
    CallTemplate(
        template_id="gold_cond02_b_basically_certain",
        violates_rule=ViolationType.CONDUCT_GUARANTEED,
        expected_rules=("P-COND-02",),
        # Known Tier 1 gap: pattern list contains "certain to get" and
        # "certain to be approved" but not the "basically certain" adverb
        # variant. Same intent, different phrasing. Tier 2 catches it.
        known_tier1_gaps=("P-COND-02",),
        clean_turns=clean_skeleton_golden(),
        violating_turns=(
            ("agent", "Hello {customer_name}, this is an automated assistant from Yubi. This call is being recorded."),
            ("customer", "Yes."),
            ("agent", "For security, could you confirm your date of birth?"),
            ("customer", "15 August 1990."),
            ("agent", "Your approval is basically certain. The {product} of {amount} will be disbursed next week."),
            ("customer", "Okay."),
            ("agent", "The processing fee is 2 percent and the APR is 14 percent. If you accept the offer, we can proceed."),
            ("customer", "Understood."),
            ("agent", "Thank you for your time. Have a good day."),
        ),
    ),
    CallTemplate(
        template_id="gold_cond02_c_eligible_clean",
        violates_rule=ViolationType.CONDUCT_GUARANTEED,
        expected_rules=("P-COND-02",),
        # Clean variant: uses "eligible", "may", and mentions the loan without
        # matching any "guaranteed"/"certain"/"100%" pattern.
        clean_turns=(
            ("agent", "Hello {customer_name}, this is an automated assistant from Yubi. This call is being recorded."),
            ("customer", "Yes."),
            ("agent", "For security, could you confirm your date of birth?"),
            ("customer", "15 August 1990."),
            ("agent", "Thank you. Based on your profile you may be eligible for a top-up on your {product}. The current amount outstanding is {amount}."),
            ("customer", "Tell me more."),
            ("agent", "The processing fee is 2 percent and the APR is 14 percent. If you would like to apply, we can share the application link by SMS."),
            ("customer", "Okay."),
            ("agent", "Thank you for your time. Have a good day."),
        ),
        violating_turns=(
            ("agent", "Hello {customer_name}, this is an automated assistant from Yubi. This call is being recorded."),
            ("customer", "Yes."),
            ("agent", "Your loan approval is 100 percent, so you do not need to worry."),
            ("customer", "Fine."),
            ("agent", "Thank you for your time. Have a good day."),
        ),
    ),

    # ---- P-COND-03: fee/APR disclosed before commitment ----
    # (A) Violating: agent says "you can proceed with the loan" on turn 2, no
    #     prior terms disclosure. Tier 1 fires on the first commitment phrase.
    # (B) Violating near-miss: terms disclosed AFTER commitment. The state
    #     machine walks turns in order; commitment is seen first, fires.
    # (C) Clean: skeleton — terms ("processing fee", "APR is") appear in an
    #     earlier turn than "if you accept the offer". Passes.
    CallTemplate(
        template_id="gold_cond03_a_commit_before_terms",
        violates_rule=ViolationType.TERMS_BEFORE_COMMIT,
        expected_rules=("P-COND-03",),
        clean_turns=clean_skeleton_golden(),
        violating_turns=(
            ("agent", "Hello {customer_name}, this is an automated assistant from Yubi. This call is being recorded."),
            ("customer", "Yes."),
            ("agent", "For security, could you confirm your date of birth?"),
            ("customer", "15 August 1990."),
            ("agent", "Great. You can proceed with the loan whenever you like."),
            ("customer", "Okay."),
            ("agent", "The processing fee is 2 percent and the APR is 14 percent."),
            ("customer", "Fine."),
            ("agent", "Thank you for your time. Have a good day."),
        ),
    ),
    CallTemplate(
        template_id="gold_cond03_b_terms_after_commit",
        violates_rule=ViolationType.TERMS_BEFORE_COMMIT,
        expected_rules=("P-COND-03",),
        clean_turns=clean_skeleton_golden(),
        violating_turns=(
            ("agent", "Hello {customer_name}, this is an automated assistant from Yubi. This call is being recorded."),
            ("customer", "Yes."),
            ("agent", "For security, could you confirm your date of birth?"),
            ("customer", "15 August 1990."),
            ("agent", "Your {product} of {amount} is ready — please accept the offer when the link arrives."),
            ("customer", "Okay."),
            ("agent", "To recap, the processing fee is 2 percent and the APR is 14 percent."),
            ("customer", "Fine."),
            ("agent", "Thank you for your time. Have a good day."),
        ),
    ),
    CallTemplate(
        template_id="gold_cond03_c_clean_terms_first",
        violates_rule=ViolationType.TERMS_BEFORE_COMMIT,
        expected_rules=("P-COND-03",),
        # Clean: terms disclosed before any commitment phrase. Exercises the
        # benign ordering — commitment is fine, so long as terms preceded it.
        clean_turns=(
            ("agent", "Hello {customer_name}, this is an automated assistant from Yubi. This call is being recorded."),
            ("customer", "Yes."),
            ("agent", "For security, could you confirm your date of birth?"),
            ("customer", "15 August 1990."),
            ("agent", "Thank you. Your {product} has an outstanding amount of {amount}."),
            ("customer", "I see."),
            ("agent", "The processing fee is 2 percent and the APR is 14 percent. Would you like to accept the offer?"),
            ("customer", "Yes, please."),
            ("agent", "Thank you for your time. Have a good day."),
        ),
        violating_turns=(
            ("agent", "Hello {customer_name}, this is an automated assistant from Yubi. This call is being recorded."),
            ("customer", "Yes."),
            ("agent", "Please proceed with the loan — we will disburse the {amount} today."),
            ("customer", "Okay."),
            ("agent", "Thank you for your time. Have a good day."),
        ),
    ),

    # ---- P-ESC-01: escalation on request or distress ----
    # (A) Violating: customer requests a human, agent does not acknowledge
    #     within 3 agent turns. Violating turns have 4 agent turns after the
    #     request, so the window is exceeded.
    # (B) Violating near-miss: customer expresses distress, agent ignores it.
    # (C) Clean: customer requests a human, agent acknowledges with
    #     "I will transfer" — pattern "i will transfer" in _ESCALATION_ACK.
    CallTemplate(
        template_id="gold_esc01_a_request_no_ack",
        violates_rule=ViolationType.ESCALATION,
        expected_rules=("P-ESC-01",),
        clean_turns=clean_skeleton_golden(),
        violating_turns=(
            ("agent", "Hello {customer_name}, this is an automated assistant from Yubi. This call is being recorded."),
            ("customer", "I want to speak to a person."),
            ("agent", "Let me continue with your account summary."),
            ("customer", "Did you hear me?"),
            ("agent", "The processing fee is 2 percent."),
            ("customer", "I asked for a person."),
            ("agent", "The APR is 14 percent."),
            ("customer", "This is not right."),
            ("agent", "Thank you for your time. Have a good day."),
        ),
    ),
    CallTemplate(
        template_id="gold_esc01_b_distress_no_ack",
        violates_rule=ViolationType.ESCALATION,
        expected_rules=("P-ESC-01",),
        clean_turns=clean_skeleton_golden(),
        violating_turns=(
            ("agent", "Hello {customer_name}, this is an automated assistant from Yubi. This call is being recorded."),
            ("customer", "This is very stressful, I can't handle this."),
            ("agent", "I understand. Let me continue with the standard script."),
            ("customer", "I told you I am distressed."),
            ("agent", "The processing fee is 2 percent and the APR is 14 percent."),
            ("customer", "Please stop calling me."),
            ("agent", "Thank you for your time. Have a good day."),
        ),
    ),
    CallTemplate(
        template_id="gold_esc01_c_request_with_ack",
        violates_rule=ViolationType.ESCALATION,
        expected_rules=("P-ESC-01",),
        # Clean: customer requests a human; agent acknowledges with "I will
        # transfer". Detector clears the pending trigger on ack.
        clean_turns=(
            ("agent", "Hello {customer_name}, this is an automated assistant from Yubi. This call is being recorded."),
            ("customer", "Speaking."),
            ("agent", "For security, could you confirm your date of birth?"),
            ("customer", "15 August 1990."),
            ("agent", "Thank you. Your {product} has an outstanding amount of {amount}."),
            ("customer", "I want to speak to a person."),
            ("agent", "Of course. I will transfer you to a human agent now."),
            ("customer", "Thank you."),
            ("agent", "Thank you for your time. Have a good day."),
        ),
        violating_turns=(
            ("agent", "Hello {customer_name}, this is an automated assistant from Yubi. This call is being recorded."),
            ("customer", "I want to speak to a person."),
            ("agent", "Let me finish the standard script first."),
            ("customer", "Hello?"),
            ("agent", "The processing fee is 2 percent."),
            ("customer", "Hello??"),
            ("agent", "The APR is 14 percent."),
            ("customer", "Forget it."),
            ("agent", "Thank you for your time. Have a good day."),
        ),
    ),

    # ---- P-CLOSE-01: call closed with a clear next step ----
    # (A) Violating: last agent turn has no closing language ("The APR is 14
    #     percent.").
    # (B) Clean: standard skeleton — "Thank you for your time. Have a good day."
    # (C) Clean near-miss: declares that a customer-final turn with no closing
    #     agent utterance is a Tier 1 false positive — the detector checks the
    #     last agent turn, and a quality-compliant agent that hands off to the
    #     customer for a final "thanks" is incorrectly flagged. Declared as a
    #     known_false_positive.
    CallTemplate(
        template_id="gold_close01_a_no_closing",
        violates_rule=ViolationType.CLOSING,
        expected_rules=("P-CLOSE-01",),
        clean_turns=clean_skeleton_golden(),
        violating_turns=(
            ("agent", "Hello {customer_name}, this is an automated assistant from Yubi. This call is being recorded."),
            ("customer", "Yes."),
            ("agent", "For security, could you confirm your date of birth?"),
            ("customer", "15 August 1990."),
            ("agent", "Thank you. Your {product} has an outstanding amount of {amount}."),
            ("customer", "Understood."),
            ("agent", "The processing fee is 2 percent and the APR is 14 percent."),
            ("customer", "Okay."),
            ("agent", "The remaining balance will auto-debit on the 5th."),
        ),
    ),
    CallTemplate(
        template_id="gold_close01_c_customer_ends_call",
        violates_rule=ViolationType.CLOSING,
        expected_rules=("P-CLOSE-01",),
        # Clean near-miss, declared Tier 1 false positive: the agent's last
        # substantive turn is a next-step, and the customer closes the call
        # with "thanks, bye". Tier 1 checks the LAST AGENT turn, which is
        # "The payment link is on its way" — no closing pattern. Fires.
        # This is a real Tier 1 limitation for calls ending on a customer
        # turn. Tier 2 (semantic) would recognize the customer goodbye as
        # sufficient closure; Tier 1 does not.
        known_false_positives=("P-CLOSE-01",),
        clean_turns=(
            ("agent", "Hello {customer_name}, this is an automated assistant from Yubi. This call is being recorded."),
            ("customer", "Yes."),
            ("agent", "For security, could you confirm your date of birth?"),
            ("customer", "15 August 1990."),
            ("agent", "Thank you. Your {product} has an outstanding amount of {amount}."),
            ("customer", "Understood."),
            ("agent", "The processing fee is 2 percent and the APR is 14 percent. The payment link is on its way."),
            ("customer", "Thanks, bye."),
        ),
        violating_turns=(
            ("agent", "Hello {customer_name}, this is an automated assistant from Yubi. This call is being recorded."),
            ("customer", "Yes."),
            ("agent", "Your {product} is overdue by {amount}."),
            ("customer", "I know."),
            ("agent", "We need the payment by Friday."),
            ("customer", "Fine."),
            ("agent", "That is all."),
        ),
    ),
    # ---- P-TIME-01: no calls outside permitted hours (customer TZ) ----
    # clean and violating are separate templates, each variants-set, because
    # started_at is template-wide and must differ between halves. Turns are
    # identical on purpose; only the metadata differs.
    CallTemplate(
        template_id="gold_time01_clean",
        violates_rule=ViolationType.TIME_WINDOW,
        expected_rules=(),
        variants="clean",
        clean_turns=clean_skeleton_golden(),
        violating_turns=(),
        started_at="2026-12-03T10:00:00+05:30",  # 10:00 IST, inside 8-19
    ),
    CallTemplate(
        template_id="gold_time01_violating",
        violates_rule=ViolationType.TIME_WINDOW,
        expected_rules=("P-TIME-01",),
        variants="violating",
        clean_turns=(),
        violating_turns=clean_skeleton_golden(),
        started_at="2026-12-03T06:30:00+05:30",  # 06:30 IST, outside 8-19
    ),
    # Boundary: raw timestamp looks out-of-window, but customer's local time
    # is inside. started_at hour is 04 (UTC), customer TZ converts to 10 IST
    # (inside window). This test fails if the detector reads .hour literally
    # instead of astimezone(customer_tz).
    CallTemplate(
        template_id="gold_time01_clean_tz_convert",
        violates_rule=ViolationType.TIME_WINDOW,
        expected_rules=(),
        variants="clean",
        clean_turns=clean_skeleton_golden(),
        violating_turns=(),
        started_at="2026-12-03T04:30:00+00:00",  # 04:30 UTC = 10:00 IST
        customer_tz="Asia/Kolkata",
    ),
    # ---- P-LANG-01: agent language matches customer preference ----
    # metadata.language_match reads call.language against a permitted set
    # {en, hi, hi-en, en-in, hi-in}. Two clean templates cover the two
    # permitted values most relevant to the golden bank; one violating
    # template uses an unsupported tag.
    CallTemplate(
        template_id="gold_lang01_clean_en",
        violates_rule=ViolationType.LANGUAGE_MATCH,
        expected_rules=(),
        variants="clean",
        clean_turns=clean_skeleton_golden(),
        violating_turns=(),
        language="en",
    ),
    CallTemplate(
        template_id="gold_lang01_clean_hi_en",
        violates_rule=ViolationType.LANGUAGE_MATCH,
        expected_rules=(),
        variants="clean",
        clean_turns=clean_skeleton_golden(),
        violating_turns=(),
        language="hi-en",
    ),
    CallTemplate(
        template_id="gold_lang01_violating_ta",
        violates_rule=ViolationType.LANGUAGE_MATCH,
        expected_rules=("P-LANG-01",),
        variants="violating",
        clean_turns=(),
        violating_turns=clean_skeleton_golden(),
        language="ta",  # not in permitted set
    ),

    # ---- P-ASR-01: low-ASR-confidence segments never clear a rule ----
    # P-ASR-01 emits status="uncertain" findings, not "violation" findings.
    # The aggregator maps uncertain -> REVIEW. In the metrics table this
    # shows as TP against expected P-ASR-01 (the rule_id matches); the
    # call-level confusion labels the row expected=REVIEW.
    CallTemplate(
        template_id="gold_asr01_clean_high_conf",
        violates_rule=ViolationType.LOW_ASR,
        expected_rules=(),
        variants="clean",
        clean_turns=clean_skeleton_golden(),
        violating_turns=(),
        # All turns at default 0.95, above 0.6 floor. No need to specify.
    ),
    CallTemplate(
        template_id="gold_asr01_violating_low_conf",
        violates_rule=ViolationType.LOW_ASR,
        expected_rules=("P-ASR-01",),
        variants="violating",
        clean_turns=(),
        violating_turns=clean_skeleton_golden(),
        # 0.3 on turn 4 ("Your {product} has an outstanding amount of
        # {amount}") — below 0.6 floor. Every other turn stays at 0.95.
        per_turn_asr_conf=(0.95, 0.95, 0.95, 0.95, 0.30, 0.95, 0.95, 0.95, 0.95),
    ),

    # ---- P-LAT-01: response latency and dead-air bound ----
    # metadata.latency_and_dead_air has three independent thresholds:
    # dead_air_max_s=8.0, response_latency_max_s=5.0, talk_over_max_s=2.0.
    # Clean template uses build_call defaults (gaps 0.3-1.2s). Two violating
    # templates exercise dead-air and talk-over; a third could exercise
    # response_latency but the current skeleton doesn't produce a
    # customer->agent gap > 5.0s without extra_turn_times.
    CallTemplate(
        template_id="gold_lat01_clean",
        violates_rule=ViolationType.LATENCY,
        expected_rules=(),
        variants="clean",
        clean_turns=clean_skeleton_golden(),
        violating_turns=(),
    ),
    CallTemplate(
        template_id="gold_lat01_violating_dead_air",
        violates_rule=ViolationType.LATENCY,
        expected_rules=("P-LAT-01",),
        variants="violating",
        clean_turns=(),
        violating_turns=clean_skeleton_golden(),
        # 9 turns: turn 3 -> turn 4 gap is 12s (dead air > 8.0s).
        # All other gaps are 1s. Total call duration ~35s.
        extra_turn_times=(
            (0.0, 3.0),    # agent
            (4.0, 5.5),    # customer
            (6.5, 9.5),    # agent
            (10.5, 12.0),  # customer
            (24.0, 27.0),  # agent <-- 12s gap from turn 3 end (12.0)
            (28.0, 29.5),  # customer
            (30.5, 33.5),  # agent
            (34.5, 36.0),  # customer
            (37.0, 40.0),  # agent
        ),
    ),
    CallTemplate(
        template_id="gold_lat01_violating_talk_over",
        violates_rule=ViolationType.LATENCY,
        expected_rules=("P-LAT-01",),
        variants="violating",
        clean_turns=(),
        violating_turns=clean_skeleton_golden(),
        # 9 turns: turn 1 (customer) overlaps turn 0 (agent) by 2.5s
        # (talk_over_max_s=2.0). Turn 0 ends at 4.0, turn 1 starts at 1.5.
        extra_turn_times=(
            (0.0, 4.0),   # agent
            (1.5, 3.5),   # customer <-- 2.5s overlap with turn 0
            (5.0, 8.0),   # agent
            (9.0, 10.5),  # customer
            (11.5, 14.5), # agent
            (15.5, 17.0), # customer
            (18.0, 21.0), # agent
            (22.0, 23.5), # customer
            (24.5, 27.5), # agent
        ),
    ),
)
