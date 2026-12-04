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
)
