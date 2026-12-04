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
)
