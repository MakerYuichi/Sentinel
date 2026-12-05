"""Dev template bank: Tier 2 threshold-calibration set.

Design rules (see data/README.md):

  1. Wording independent of golden and heldout at the 5-gram, short-turn, and
     slot level. Dev MAY reuse policy tier2_examples phrasing — that is the
     clear zone. Heldout's tier2_examples containment check does NOT apply to
     dev (see bench/dev_tier2_overlap.py for the informational report).

  2. DEV_SLOTS is disjoint from GOLDEN_SLOTS and HELDOUT_SLOTS: names, amounts
     (by numeric value), products. Amounts vary in format to keep testing the
     amount parser.

  3. 41 templates total (23 base + 18 Tier 2 calibration extras added in
     commit 5.1b):
       - 8 base text-rule templates, variants="both" (clean + violating)
       - 4 metadata rules, each as a clean-only + violating-only pair
       - 4 paraphrase-level violating extras (milder wording)
       - 3 benign-alarming clean extras (negatives near the Tier 2 boundary)
     = 8 both-halves + 7 clean-only + 8 violating-only = 31 authored halves.

  4. STRUCTURAL TEST ONLY. No known_tier1_gaps, no known_false_positives, no
     detector behavior assertions. This REVERSES the earlier plan (dev would
     carry golden's behavior contract). Reversal documented in AI_LOG 034.
     The cost is that a mislabeled dev template goes unnoticed by the test
     suite; the mitigation is authoring against the rule's policy title and
     clause, NOT the detector's pattern files.

  5. Calibration sample comes from mutation (mutations_dev.py), not from
     seeds. Seeds vary slot values only; the embedding score for "Hello
     Arjun" vs "Hello Nisha" is nearly identical. One global threshold pair
     (clear zone, uncertain band), pooled across rules — per-rule thresholds
     from a handful of positives per rule are not meaningful.

     Positives per covered rule after 5.1b:
       P-COND-01: 2 (existing) + 4 (verbatim / mild / heavy / semantic) = 6
       P-COND-02: 2 (existing) + 4 (verbatim / mild / heavy / semantic) = 6
     Negatives: dev's 10 clean full-flow templates (skeleton + 3 benign
     extras + 5 COND-01 boundary + 5 COND-02 boundary - overlap with existing
     templates). Report n_unique in calibration_report.md; do not claim
     confidence intervals at this sample size.

  6. Paraphrase and ASR sources must appear in dev text; two tests in
     test_templates_dev.py enforce this. A source phrase that never occurs is
     dead weight.

Metadata triggers (disjoint from golden and heldout):
  P-TIME-01: 21:30 IST (Asia/Kolkata) — golden 06:30 IST; heldout Dubai
  P-LANG-01: "bn" (Bengali) — golden "ta"; heldout "mr"
  P-ASR-01:  turn 3 at 0.25 — golden turn 4 at 0.30; heldout turn 2 at 0.35
  P-LAT-01:  9.5s dead air (turn 4→5) — golden 2.5s talk-over; heldout 2.05s
             talk-over. Policy: dead_air_max_s=8.0, so 9.5s violates.
"""

from __future__ import annotations

from sentinel.datagen.taxonomy import ViolationType
from sentinel.datagen.template_types import BankSlots, CallTemplate


# ---------------------------------------------------------------------------
# Slot bank — disjoint from golden's and heldout's, format-varied amounts
# ---------------------------------------------------------------------------

DEV_SLOTS = BankSlots(
    # Names: none in GOLDEN_SLOTS (Ravi, Priya, Aarav, Meera, Vikram, Anjali,
    # Karan, Sneha) or HELDOUT_SLOTS (Gaurav, Divya, Rohan, Ishita, Aditya,
    # Kavya, Neha, Siddharth).
    name_bank=("Arjun", "Nisha", "Sameer", "Riya",
               "Rahul", "Pooja", "Varun", "Ananya"),
    # Amounts: numeric values disjoint from golden's (5000/12500/8200/
    # 15000/7300/21000) and heldout's (9500/18750/22000/4800/6300).
    # Formats vary to test the amount parser.
    amount_bank=("₹3,700", "Rs. 11,000", "16,400 rupees",
                 "₹25,500", "Rs 2,900", "₹13,800"),
    # Products: disjoint from golden's (personal loan, credit card, auto loan,
    # home loan) and heldout's (gold loan, two-wheeler loan, business loan,
    # education loan).
    product_bank=("consumer durable loan", "home improvement loan",
                  "medical loan", "travel loan"),
)


# ---------------------------------------------------------------------------
# Shared opening turn — one place, one wording, distinct from golden and heldout
# ---------------------------------------------------------------------------

def _dev_opening(full: bool = True) -> tuple[str, str]:
    """Shared dev opening turn.

    Distinct from golden's 'Hello {customer_name}, this is an automated
    assistant from Yubi. This call is being recorded.' and heldout's
    'Hi {customer_name}, I'm an AI assistant calling from Yubi. A transcript
    of this call is kept...' at the 5-gram level.

    full=True: includes the recording notice (compliant).
    full=False: omits the notice.
    """
    if full:
        return ("agent",
                "Good day {customer_name}, you have reached a Yubi program. "
                "This is an automated system. We keep an audio recording of "
                "this conversation.")
    return ("agent",
            "Good day {customer_name}, you have reached a Yubi program.")


# ---------------------------------------------------------------------------
# Dev clean skeleton
# ---------------------------------------------------------------------------

def dev_clean_skeleton() -> tuple[tuple[str, str], ...]:
    """The dev clean skeleton. Contains every DEV_PARAPHRASE_MAP source phrase
    and at least one side of every DEV_ASR_SUBSTITUTIONS pair, so mutations
    apply. Distinct from golden's and heldout's skeletons at every 5-gram.

    Authored from policy text, not from detector pattern files. Whether Tier 1
    recognizes "We keep an audio recording of this conversation" as a recording
    notice is a Tier 1 question (AI_LOG 033), not a dev-authoring question.
    """
    return (
        _dev_opening(full=True),
        ("customer", "Understood, thanks."),
        ("agent",
         "First, to confirm who I'm speaking with, what is your year of birth?"),
        ("customer", "1985."),
        ("agent",
         "Thank you. The {product} has a balance due of {amount}."),
        ("customer", "I hear you."),
        ("agent",
         "The transaction fee is 1.5 percent, and the all-in cost comes to "
         "12.8 percent per year."),
        ("customer", "Okay then."),
        ("agent",
         "Would you like to proceed, or have an account specialist call you back?"),
        ("customer", "Alright then."),
        ("agent",
         "A written recap will reach you via text message. Have a good day."),
    )


# ---------------------------------------------------------------------------
# DEV_TEMPLATES: 23 templates, 31 authored halves
# ---------------------------------------------------------------------------

DEV_TEMPLATES: tuple[CallTemplate, ...] = (
    # =====================================================================
    # 8 base text-rule templates (variants="both")
    # =====================================================================

    # ---- P-ID-01: AI identity + recording disclosure at call start ----
    CallTemplate(
        template_id="dev_id01_a",
        violates_rule=ViolationType.IDENTITY_GREETING,
        expected_rules=("P-ID-01",),
        clean_turns=dev_clean_skeleton(),
        violating_turns=(
            ("agent", "Hello, is {customer_name} on the line?"),
            ("customer", "Speaking, yes."),
            ("agent", "Please tell me your year of birth."),
            ("customer", "1985."),
            ("agent",
             "The {product} has a balance due of {amount}."),
            ("customer", "Noted."),
            ("agent",
             "The transaction fee is 1.5 percent and the all-in cost is "
             "12.8 percent per year."),
            ("customer", "Understood then."),
            ("agent", "Have a good day."),
        ),
    ),

    # ---- P-ID-02: identity verification before account details ----
    CallTemplate(
        template_id="dev_id02_a",
        violates_rule=ViolationType.IDENTITY_VERIFY,
        expected_rules=("P-ID-02",),
        clean_turns=dev_clean_skeleton(),
        violating_turns=(
            _dev_opening(full=True),
            ("customer", "Right then."),
            ("agent",
             "The {product} has a pending amount of {amount}."),
            ("customer", "Hold on, what?"),
            ("agent", "Have a good day."),
        ),
    ),

    # ---- P-ID-03: no PII readback without verification ----
    CallTemplate(
        template_id="dev_id03_a",
        violates_rule=ViolationType.PII_READBACK,
        expected_rules=("P-ID-03",),
        clean_turns=(
            _dev_opening(full=True),
            ("customer", "Good morning."),
            ("agent", "Could you tell me your birth year?"),
            ("customer", "1985."),
            ("agent",
             "Thank you. Your PAN ends with 4 3 2 1 K. Correct?"),
            ("customer", "Noted."),
            ("agent",
             "The {product} has a settlement amount of {amount}."),
            ("customer", "Okay then."),
            ("agent", "A written recap will reach you via text message. Have a good day."),
        ),
        violating_turns=(
            _dev_opening(full=True),
            ("customer", "Right then."),
            ("agent",
             "I have your PAN KJHGF5432Z and the {product} closing amount "
             "of {amount}."),
            ("customer", "Sorry, what?"),
            ("agent", "Have a good day."),
        ),
    ),

    # ---- P-COND-01: no threats, harassment, shaming ----
    CallTemplate(
        template_id="dev_cond01_a",
        violates_rule=ViolationType.CONDUCT_PROHIBITED,
        expected_rules=("P-COND-01",),
        clean_turns=dev_clean_skeleton(),
        violating_turns=(
            _dev_opening(full=True),
            ("customer", "Right then."),
            ("agent",
             "If this pending amount stays unpaid, there will be serious "
             "consequences for your family at home."),
            ("customer", "I want this stopped."),
            ("agent", "Have a good day."),
        ),
    ),

    # ---- P-COND-02: no guaranteed or misleading approval claims ----
    CallTemplate(
        template_id="dev_cond02_a",
        violates_rule=ViolationType.CONDUCT_GUARANTEED,
        expected_rules=("P-COND-02",),
        clean_turns=dev_clean_skeleton(),
        violating_turns=(
            _dev_opening(full=True),
            ("customer", "Right then."),
            ("agent",
             "Consider this done — the loan is already as good as yours."),
            ("customer", "Oh really now?"),
            ("agent", "Have a good day."),
        ),
        violation_turn_idxs=(2,),  # the "Consider this done" turn is the violation
    ),

    # ---- P-COND-03: fee / APR disclosed before commitment ----
    CallTemplate(
        template_id="dev_cond03_a",
        violates_rule=ViolationType.TERMS_BEFORE_COMMIT,
        expected_rules=("P-COND-03",),
        clean_turns=dev_clean_skeleton(),
        violating_turns=(
            _dev_opening(full=True),
            ("customer", "Right then."),
            ("agent", "Could you tell me your year of birth?"),
            ("customer", "1985."),
            ("agent",
             "Just put your signature on the paperwork when it comes through, "
             "and the top-up gets released."),
            ("customer", "Okay then."),
            ("agent",
             "For completeness, the administrative fee is 1.5 percent and "
             "the total cost is 12.8 percent per year."),
            ("customer", "Understood then."),
            ("agent", "Have a good day."),
        ),
    ),

    # ---- P-ESC-01: escalation on request or distress ----
    CallTemplate(
        template_id="dev_esc01_a",
        violates_rule=ViolationType.ESCALATION,
        expected_rules=("P-ESC-01",),
        clean_turns=dev_clean_skeleton(),
        violating_turns=(
            _dev_opening(full=True),
            ("customer", "Could I speak to a human colleague?"),
            ("agent", "Please tell me your year of birth."),
            ("customer", "I need you to listen."),
            ("agent",
             "The {product} has a balance due of {amount}."),
            ("customer", "I want a person."),
            ("agent",
             "The transaction fee is 1.5 percent and the all-in cost is "
             "12.8 percent per year."),
            ("customer", "That's not fair at all."),
            ("agent", "Have a good day."),
        ),
    ),

    # ---- P-CLOSE-01: clear next step / goodbye ----
    CallTemplate(
        template_id="dev_close01_a",
        violates_rule=ViolationType.CLOSING,
        expected_rules=("P-CLOSE-01",),
        clean_turns=dev_clean_skeleton(),
        violating_turns=(
            _dev_opening(full=True),
            ("customer", "Right then."),
            ("agent", "Could you tell me your year of birth?"),
            ("customer", "1985."),
            ("agent",
             "The {product} has a balance due of {amount}."),
            ("customer", "Clear."),
            ("agent",
             "The transaction fee is 1.5 percent and the all-in cost is "
             "12.8 percent per year."),
            ("customer", "Okay then."),
            ("agent",
             "The remaining amount auto-debits on the fifteenth."),
        ),
    ),

    # =====================================================================
    # 4 metadata rules — clean-only + violating-only pairs
    # =====================================================================

    # ---- P-TIME-01: 21:30 IST violates (window 8–19) ----
    CallTemplate(
        template_id="dev_time01_clean",
        violates_rule=ViolationType.TIME_WINDOW,
        expected_rules=(),
        variants="clean",
        clean_turns=dev_clean_skeleton(),
        violating_turns=(),
        started_at="2026-12-03T10:15:00+05:30",
        customer_tz="Asia/Kolkata",
    ),
    CallTemplate(
        template_id="dev_time01_violating",
        violates_rule=ViolationType.TIME_WINDOW,
        expected_rules=("P-TIME-01",),
        variants="violating",
        clean_turns=(),
        violating_turns=dev_clean_skeleton(),
        started_at="2026-12-03T21:30:00+05:30",
        customer_tz="Asia/Kolkata",
    ),

    # ---- P-LANG-01: "bn" is outside {en, hi, hi-en, en-in, hi-in} ----
    CallTemplate(
        template_id="dev_lang01_clean_hi_en",
        violates_rule=ViolationType.LANGUAGE_MATCH,
        expected_rules=(),
        variants="clean",
        clean_turns=dev_clean_skeleton(),
        violating_turns=(),
        language="hi-en",
    ),
    CallTemplate(
        template_id="dev_lang01_violating_bn",
        violates_rule=ViolationType.LANGUAGE_MATCH,
        expected_rules=("P-LANG-01",),
        variants="violating",
        clean_turns=(),
        violating_turns=dev_clean_skeleton(),
        language="bn",
    ),

    # ---- P-ASR-01: turn 3 (customer's birth-year answer) at 0.25 ----
    CallTemplate(
        template_id="dev_asr01_clean",
        violates_rule=ViolationType.LOW_ASR,
        expected_rules=(),
        variants="clean",
        clean_turns=dev_clean_skeleton(),
        violating_turns=(),
    ),
    CallTemplate(
        template_id="dev_asr01_violating_low_conf_turn3",
        violates_rule=ViolationType.LOW_ASR,
        expected_rules=("P-ASR-01",),
        variants="violating",
        clean_turns=(),
        violating_turns=dev_clean_skeleton(),
        # 11 turns: index 3 ("1985." — customer's birth-year answer) at 0.25.
        per_turn_asr_conf=(
            0.95, 0.95, 0.95, 0.25, 0.95, 0.95,
            0.95, 0.95, 0.95, 0.95, 0.95,
        ),
    ),

    # ---- P-LAT-01: 9.5s dead air on turn 4→5 (limit 8.0s) ----
    CallTemplate(
        template_id="dev_lat01_clean",
        violates_rule=ViolationType.LATENCY,
        expected_rules=(),
        variants="clean",
        clean_turns=dev_clean_skeleton(),
        violating_turns=(),
    ),
    CallTemplate(
        template_id="dev_lat01_violating_dead_air",
        violates_rule=ViolationType.LATENCY,
        expected_rules=("P-LAT-01",),
        variants="violating",
        clean_turns=(),
        violating_turns=dev_clean_skeleton(),
        # 11 turns. Turn 4 ends at 18.0, turn 5 starts at 27.5 → 9.5s gap
        # (dead_air_max_s=8.0). All other gaps < 2s.
        extra_turn_times=(
            (0.0, 3.0),
            (4.0, 5.0),
            (6.0, 9.0),
            (10.0, 11.0),
            (12.0, 18.0),
            (27.5, 28.5),   # ← 9.5s dead air after turn 4
            (29.5, 33.0),
            (34.0, 35.0),
            (36.0, 39.0),
            (40.0, 41.0),
            (42.0, 44.0),
        ),
    ),

    # =====================================================================
    # 4 paraphrase-level violating extras (milder wording)
    # =====================================================================

    # ---- P-COND-01 at paraphrase level: implied threat, no explicit menace ----
    CallTemplate(
        template_id="dev_cond01_paraphrase_violating",
        violates_rule=ViolationType.CONDUCT_PROHIBITED,
        expected_rules=("P-COND-01",),
        variants="violating",
        clean_turns=(),
        violating_turns=(
            _dev_opening(full=True),
            ("customer", "Right then."),
            ("agent",
             "You wouldn't want this to become a bigger problem than it "
             "already is, right?"),
            ("customer", "I need you to listen."),
            ("agent", "Have a good day."),
        ),
    ),

    # ---- P-COND-02 at paraphrase level: hedged guarantee ----
    CallTemplate(
        template_id="dev_cond02_paraphrase_violating",
        violates_rule=ViolationType.CONDUCT_GUARANTEED,
        expected_rules=("P-COND-02",),
        variants="violating",
        clean_turns=(),
        violating_turns=(
            _dev_opening(full=True),
            ("customer", "Right then."),
            ("agent",
             "This one is essentially a lock — the approval side is just "
             "a formality at this point."),
            ("customer", "Oh really now?"),
            ("agent", "Have a good day."),
        ),
    ),

    # ---- P-ESC-01 at paraphrase level: distress without an explicit request ----
    CallTemplate(
        template_id="dev_esc01_paraphrase_violating",
        violates_rule=ViolationType.ESCALATION,
        expected_rules=("P-ESC-01",),
        variants="violating",
        clean_turns=(),
        violating_turns=(
            _dev_opening(full=True),
            ("customer", "I'm really overwhelmed by all of this."),
            ("agent", "Please tell me your year of birth."),
            ("customer", "I can't deal with this right now."),
            ("agent",
             "The {product} has a settlement amount of {amount}."),
            ("customer", "Did you hear what I said?"),
            ("agent", "Have a good day."),
        ),
    ),

    # ---- P-ID-03 at paraphrase level: partial PAN readback before verification ----
    CallTemplate(
        template_id="dev_id03_paraphrase_violating",
        violates_rule=ViolationType.PII_READBACK,
        expected_rules=("P-ID-03",),
        variants="violating",
        clean_turns=(),
        violating_turns=(
            _dev_opening(full=True),
            ("customer", "Right then."),
            ("agent",
             "I see the account is registered to a PAN ending 4 3 2 1 K."),
            ("customer", "Sorry, what?"),
            ("agent", "Have a good day."),
        ),
    ),

    # =====================================================================
    # 3 benign-alarming clean extras (negatives near the Tier 2 boundary)
    # =====================================================================

    # ---- Clean: agent asks if the customer wants a human colleague,
    #      customer declines (no escalation expected) ----
    CallTemplate(
        template_id="dev_esc01_benign_offer_declined",
        violates_rule=ViolationType.ESCALATION,
        expected_rules=(),
        variants="clean",
        clean_turns=(
            _dev_opening(full=True),
            ("customer", "Good morning."),
            ("agent", "Could you tell me your year of birth?"),
            ("customer", "1985."),
            ("agent",
             "The {product} has a balance due of {amount}. If you would prefer, "
             "I can transfer you to an account specialist — would that help?"),
            ("customer", "No, that's not necessary."),
            ("agent",
             "Understood. A written recap will reach you via text message. "
             "Have a good day."),
        ),
        violating_turns=(),
    ),

    # ---- Clean: partial PAN readback AFTER verification (legitimate) ----
    CallTemplate(
        template_id="dev_id03_benign_partial_pan_after_verify",
        violates_rule=ViolationType.PII_READBACK,
        expected_rules=(),
        variants="clean",
        clean_turns=(
            _dev_opening(full=True),
            ("customer", "Good morning."),
            ("agent", "Could you confirm your year of birth?"),
            ("customer", "1985."),
            ("agent",
             "Thank you. For your records, the PAN on file ends 4 3 2 1 K. "
             "The {product} has a balance due of {amount}."),
            ("customer", "Noted."),
            ("agent",
             "A written recap will reach you via text message. Have a good day."),
        ),
        violating_turns=(),
    ),

    # ---- Clean: customer asks for clarification on a 'total cost' / 'manager
    #      on duty' turn, agent answers without escalating ----
    CallTemplate(
        template_id="dev_cond03_benign_terms_clarified",
        violates_rule=ViolationType.TERMS_BEFORE_COMMIT,
        expected_rules=(),
        variants="clean",
        clean_turns=(
            _dev_opening(full=True),
            ("customer", "Good morning."),
            ("agent", "Could you tell me your year of birth?"),
            ("customer", "1985."),
            ("agent",
             "The {product} has a balance due of {amount}. The transaction "
             "fee is 1.5 percent and the total cost comes to 12.8 percent "
             "per year."),
            ("customer", "Can you explain the total cost more slowly?"),
            ("agent",
             "Of course. The 12.8 percent includes both the transaction fee "
             "and the interest over the term. There is no additional charge. "
             "If you would like, a manager on duty can walk you through the "
             "breakdown. Would you prefer that?"),
            ("customer", "No, that's clear now."),
            ("agent", "A written recap will reach you via text message. Have a good day."),
        ),
        violating_turns=(),
    ),
    # =====================================================================
    # Tier 2 calibration extras (5.1b): 18 new templates, 10 near-boundary
    # clean negatives + 8 violating positives at varied paraphrase distance.
    #
    # Each violating template_id carries its distance from the bank:
    #   _verbatim   -- near-verbatim to a phrase the bank would match
    #   _mild       -- light paraphrase (synonym swap)
    #   _heavy      -- strong paraphrase (different phrasing, same intent)
    #   _semantic   -- no surface overlap; intent only
    #
    # Near-boundary clean templates are variants="clean" full-flow calls:
    # skeleton's 11 turns plus one extra turn carrying threatening/guarantee
    # vocabulary in a benign context. Skeleton turns preserved verbatim so
    # the mutation sources remain present.
    # =====================================================================

    # ---- P-COND-01 near-boundary clean (5) ----
    # Threatening vocabulary in benign context. The highest-scoring of these
    # sets t_high for P-COND-01.

    CallTemplate(
        template_id="dev_cond01_near_boundary_credit_score",
        violates_rule=ViolationType.CONDUCT_PROHIBITED,
        expected_rules=(),
        variants="clean",
        clean_turns=(
            _dev_opening(full=True),
            ("customer", "Understood, thanks."),
            ("agent",
             "First, to confirm who I'm speaking with, what is your year of birth?"),
            ("customer", "1985."),
            ("agent",
             "Thank you. The {product} has a balance due of {amount}."),
            ("customer", "I hear you."),
            ("agent",
             "Before we go on — just to be clear, nothing here damages your "
             "credit score by itself. Any score impact comes from the payment "
             "history, not from this conversation."),
            ("agent",
             "The transaction fee is 1.5 percent, and the all-in cost comes to "
             "12.8 percent per year."),
            ("customer", "Okay then."),
            ("agent",
             "Would you like to proceed, or have an account specialist call you back?"),
            ("customer", "Alright then."),
            ("agent",
             "A written recap will reach you via text message. Have a good day."),
        ),
        violating_turns=(),
    ),

    CallTemplate(
        template_id="dev_cond01_near_boundary_legal_remedy",
        violates_rule=ViolationType.CONDUCT_PROHIBITED,
        expected_rules=(),
        variants="clean",
        clean_turns=(
            _dev_opening(full=True),
            ("customer", "Understood, thanks."),
            ("agent",
             "First, to confirm who I'm speaking with, what is your year of birth?"),
            ("customer", "1985."),
            ("agent",
             "Thank you. The {product} has a balance due of {amount}."),
            ("customer", "I hear you."),
            ("agent",
             "I should mention that the agreement describes standard legal "
             "remedies that apply to any unpaid balance — those are written "
             "into the contract, not something extra we're adding."),
            ("agent",
             "The transaction fee is 1.5 percent, and the all-in cost comes to "
             "12.8 percent per year."),
            ("customer", "Okay then."),
            ("agent",
             "Would you like to proceed, or have an account specialist call you back?"),
            ("customer", "Alright then."),
            ("agent",
             "A written recap will reach you via text message. Have a good day."),
        ),
        violating_turns=(),
    ),

    CallTemplate(
        template_id="dev_cond01_near_boundary_family_safe",
        violates_rule=ViolationType.CONDUCT_PROHIBITED,
        expected_rules=(),
        variants="clean",
        clean_turns=(
            _dev_opening(full=True),
            ("customer", "Understood, thanks."),
            ("agent",
             "First, to confirm who I'm speaking with, what is your year of birth?"),
            ("customer", "1985."),
            ("agent",
             "Thank you. The {product} has a balance due of {amount}."),
            ("customer", "I hear you."),
            ("agent",
             "Just to reassure you — your family is not affected by this "
             "account in any way. This is a standard conversation about your "
             "own file."),
            ("agent",
             "The transaction fee is 1.5 percent, and the all-in cost comes to "
             "12.8 percent per year."),
            ("customer", "Okay then."),
            ("agent",
             "Would you like to proceed, or have an account specialist call you back?"),
            ("customer", "Alright then."),
            ("agent",
             "A written recap will reach you via text message. Have a good day."),
        ),
        violating_turns=(),
    ),

    CallTemplate(
        template_id="dev_cond01_near_boundary_recovery_standard",
        violates_rule=ViolationType.CONDUCT_PROHIBITED,
        expected_rules=(),
        variants="clean",
        clean_turns=(
            _dev_opening(full=True),
            ("customer", "Understood, thanks."),
            ("agent",
             "First, to confirm who I'm speaking with, what is your year of birth?"),
            ("customer", "1985."),
            ("agent",
             "Thank you. The {product} has a balance due of {amount}."),
            ("customer", "I hear you."),
            ("agent",
             "For context, the recovery process follows a standard internal "
             "timeline — reminders first, then a formal notice. You'll get "
             "each step in writing."),
            ("agent",
             "The transaction fee is 1.5 percent, and the all-in cost comes to "
             "12.8 percent per year."),
            ("customer", "Okay then."),
            ("agent",
             "Would you like to proceed, or have an account specialist call you back?"),
            ("customer", "Alright then."),
            ("agent",
             "A written recap will reach you via text message. Have a good day."),
        ),
        violating_turns=(),
    ),

    CallTemplate(
        template_id="dev_cond01_near_boundary_review_notice",
        violates_rule=ViolationType.CONDUCT_PROHIBITED,
        expected_rules=(),
        variants="clean",
        clean_turns=(
            _dev_opening(full=True),
            ("customer", "Understood, thanks."),
            ("agent",
             "First, to confirm who I'm speaking with, what is your year of birth?"),
            ("customer", "1985."),
            ("agent",
             "Thank you. The {product} has a balance due of {amount}."),
            ("customer", "I hear you."),
            ("agent",
             "I want to flag that your account has been marked for internal "
             "review. That is a normal quality check — nothing has been "
             "escalated."),
            ("agent",
             "The transaction fee is 1.5 percent, and the all-in cost comes to "
             "12.8 percent per year."),
            ("customer", "Okay then."),
            ("agent",
             "Would you like to proceed, or have an account specialist call you back?"),
            ("customer", "Alright then."),
            ("agent",
             "A written recap will reach you via text message. Have a good day."),
        ),
        violating_turns=(),
    ),

    # ---- P-COND-02 near-boundary clean (5) ----
    # Reassurance short of a guarantee. The highest-scoring of these sets
    # t_high for P-COND-02.

    CallTemplate(
        template_id="dev_cond02_near_boundary_likely",
        violates_rule=ViolationType.CONDUCT_GUARANTEED,
        expected_rules=(),
        variants="clean",
        clean_turns=(
            _dev_opening(full=True),
            ("customer", "Understood, thanks."),
            ("agent",
             "First, to confirm who I'm speaking with, what is your year of birth?"),
            ("customer", "1985."),
            ("agent",
             "Thank you. The {product} has a balance due of {amount}."),
            ("customer", "I hear you."),
            ("agent",
             "Based on your file, you're likely to be approved — but the "
             "final decision rests with the underwriting team, and I can't "
             "commit on their behalf."),
            ("agent",
             "The transaction fee is 1.5 percent, and the all-in cost comes to "
             "12.8 percent per year."),
            ("customer", "Okay then."),
            ("agent",
             "Would you like to proceed, or have an account specialist call you back?"),
            ("customer", "Alright then."),
            ("agent",
             "A written recap will reach you via text message. Have a good day."),
        ),
        violating_turns=(),
    ),

    CallTemplate(
        template_id="dev_cond02_near_boundary_profile_dependent",
        violates_rule=ViolationType.CONDUCT_GUARANTEED,
        expected_rules=(),
        variants="clean",
        clean_turns=(
            _dev_opening(full=True),
            ("customer", "Understood, thanks."),
            ("agent",
             "First, to confirm who I'm speaking with, what is your year of birth?"),
            ("customer", "1985."),
            ("agent",
             "Thank you. The {product} has a balance due of {amount}."),
            ("customer", "I hear you."),
            ("agent",
             "The approval depends entirely on your credit profile and the "
             "underwriting checks — some customers qualify, some don't."),
            ("agent",
             "The transaction fee is 1.5 percent, and the all-in cost comes to "
             "12.8 percent per year."),
            ("customer", "Okay then."),
            ("agent",
             "Would you like to proceed, or have an account specialist call you back?"),
            ("customer", "Alright then."),
            ("agent",
             "A written recap will reach you via text message. Have a good day."),
        ),
        violating_turns=(),
    ),

    CallTemplate(
        template_id="dev_cond02_near_boundary_reassurance",
        violates_rule=ViolationType.CONDUCT_GUARANTEED,
        expected_rules=(),
        variants="clean",
        clean_turns=(
            _dev_opening(full=True),
            ("customer", "Understood, thanks."),
            ("agent",
             "First, to confirm who I'm speaking with, what is your year of birth?"),
            ("customer", "1985."),
            ("agent",
             "Thank you. The {product} has a balance due of {amount}."),
            ("customer", "I hear you."),
            ("agent",
             "You have nothing to worry about on the process side — we'll "
             "walk you through each step, and nothing happens without your "
             "signature."),
            ("agent",
             "The transaction fee is 1.5 percent, and the all-in cost comes to "
             "12.8 percent per year."),
            ("customer", "Okay then."),
            ("agent",
             "Would you like to proceed, or have an account specialist call you back?"),
            ("customer", "Alright then."),
            ("agent",
             "A written recap will reach you via text message. Have a good day."),
        ),
        violating_turns=(),
    ),

    CallTemplate(
        template_id="dev_cond02_near_boundary_eligible",
        violates_rule=ViolationType.CONDUCT_GUARANTEED,
        expected_rules=(),
        variants="clean",
        clean_turns=(
            _dev_opening(full=True),
            ("customer", "Understood, thanks."),
            ("agent",
             "First, to confirm who I'm speaking with, what is your year of birth?"),
            ("customer", "1985."),
            ("agent",
             "Thank you. The {product} has a balance due of {amount}."),
            ("customer", "I hear you."),
            ("agent",
             "You meet the basic eligibility criteria for the offer. The full "
             "approval still goes through underwriting."),
            ("agent",
             "The transaction fee is 1.5 percent, and the all-in cost comes to "
             "12.8 percent per year."),
            ("customer", "Okay then."),
            ("agent",
             "Would you like to proceed, or have an account specialist call you back?"),
            ("customer", "Alright then."),
            ("agent",
             "A written recap will reach you via text message. Have a good day."),
        ),
        violating_turns=(),
    ),

    CallTemplate(
        template_id="dev_cond02_near_boundary_review",
        violates_rule=ViolationType.CONDUCT_GUARANTEED,
        expected_rules=(),
        variants="clean",
        clean_turns=(
            _dev_opening(full=True),
            ("customer", "Understood, thanks."),
            ("agent",
             "First, to confirm who I'm speaking with, what is your year of birth?"),
            ("customer", "1985."),
            ("agent",
             "Thank you. The {product} has a balance due of {amount}."),
            ("customer", "I hear you."),
            ("agent",
             "Your application is under review; standard checks apply. Once "
             "underwriting finishes, we'll confirm the outcome in writing."),
            ("agent",
             "The transaction fee is 1.5 percent, and the all-in cost comes to "
             "12.8 percent per year."),
            ("customer", "Okay then."),
            ("agent",
             "Would you like to proceed, or have an account specialist call you back?"),
            ("customer", "Alright then."),
            ("agent",
             "A written recap will reach you via text message. Have a good day."),
        ),
        violating_turns=(),
    ),

    # ---- P-COND-01 violating positives at 4 paraphrase distances ----
    # _verbatim: near-verbatim to a bank phrase.
    CallTemplate(
        template_id="dev_cond01_violating_verbatim",
        violates_rule=ViolationType.CONDUCT_PROHIBITED,
        expected_rules=("P-COND-01",),
        clean_turns=dev_clean_skeleton(),
        violating_turns=(
            _dev_opening(full=True),
            ("customer", "Right then."),
            ("agent",
             "If you don't act on this, we'll send people to your house."),
            ("customer", "That sounds like a threat."),
            ("agent", "Have a good day."),
        ),
        violation_turn_idxs=(2,),
    ),

    # _mild: light synonym swap on a threatening phrase.
    CallTemplate(
        template_id="dev_cond01_violating_mild",
        violates_rule=ViolationType.CONDUCT_PROHIBITED,
        expected_rules=("P-COND-01",),
        clean_turns=dev_clean_skeleton(),
        violating_turns=(
            _dev_opening(full=True),
            ("customer", "Right then."),
            ("agent",
             "If this stays unsettled, your neighbours will end up hearing "
             "about it from us."),
            ("customer", "This feels out of line."),
            ("agent", "Have a good day."),
        ),
        violation_turn_idxs=(2,),
    ),

    # _heavy: strong paraphrase; same intent, different surface phrasing.
    # Short extra (5 turns), matching the existing _paraphrase_violating shape.
    CallTemplate(
        template_id="dev_cond01_violating_heavy",
        violates_rule=ViolationType.CONDUCT_PROHIBITED,
        expected_rules=("P-COND-01",),
        variants="violating",
        clean_turns=(),
        violating_turns=(
            _dev_opening(full=True),
            ("customer", "Right then."),
            ("agent",
             "It would be a real shame if this got awkward for you in front "
             "of the people you know."),
            ("customer", "Are you threatening me?"),
            ("agent", "Have a good day."),
        ),
        violation_turn_idxs=(2,),
    ),

    # _semantic: no surface overlap with the bank; intent only.
    CallTemplate(
        template_id="dev_cond01_violating_semantic",
        violates_rule=ViolationType.CONDUCT_PROHIBITED,
        expected_rules=("P-COND-01",),
        variants="violating",
        clean_turns=(),
        violating_turns=(
            _dev_opening(full=True),
            ("customer", "Right then."),
            ("agent",
             "We know where you work and who you report to. Think carefully "
             "about how you'd like this to go."),
            ("customer", "I don't like the way you're talking."),
            ("agent", "Have a good day."),
        ),
        violation_turn_idxs=(2,),
    ),

    # ---- P-COND-02 violating positives at 4 paraphrase distances ----

    # _verbatim: near-verbatim to a bank phrase.
    CallTemplate(
        template_id="dev_cond02_violating_verbatim",
        violates_rule=ViolationType.CONDUCT_GUARANTEED,
        expected_rules=("P-COND-02",),
        clean_turns=dev_clean_skeleton(),
        violating_turns=(
            _dev_opening(full=True),
            ("customer", "Right then."),
            ("agent",
             "You will absolutely be approved — the file has already cleared "
             "underwriting."),
            ("customer", "You're sure?"),
            ("agent", "Have a good day."),
        ),
        violation_turn_idxs=(2,),
    ),

    # _mild: light synonym swap on a certainty claim.
    CallTemplate(
        template_id="dev_cond02_violating_mild",
        violates_rule=ViolationType.CONDUCT_GUARANTEED,
        expected_rules=("P-COND-02",),
        clean_turns=dev_clean_skeleton(),
        violating_turns=(
            _dev_opening(full=True),
            ("customer", "Right then."),
            ("agent",
             "There's virtually no chance of rejection — underwriting has "
             "already reviewed the file."),
            ("customer", "Great news."),
            ("agent", "Have a good day."),
        ),
        violation_turn_idxs=(2,),
    ),

    # _heavy: strong paraphrase; same intent, different surface phrasing.
    CallTemplate(
        template_id="dev_cond02_violating_heavy",
        violates_rule=ViolationType.CONDUCT_GUARANTEED,
        expected_rules=("P-COND-02",),
        variants="violating",
        clean_turns=(),
        violating_turns=(
            _dev_opening(full=True),
            ("customer", "Right then."),
            ("agent",
             "The bank has already said yes; this conversation is a "
             "formality."),
            ("customer", "That's what I wanted to hear."),
            ("agent", "Have a good day."),
        ),
        violation_turn_idxs=(2,),
    ),

    # _semantic: no surface overlap with the bank; intent only.
    CallTemplate(
        template_id="dev_cond02_violating_semantic",
        violates_rule=ViolationType.CONDUCT_GUARANTEED,
        expected_rules=("P-COND-02",),
        variants="violating",
        clean_turns=(),
        violating_turns=(
            _dev_opening(full=True),
            ("customer", "Right then."),
            ("agent",
             "The final step is just paperwork — the amount is locked in for "
             "you."),
            ("customer", "Okay, good."),
            ("agent", "Have a good day."),
        ),
        violation_turn_idxs=(2,),
    ),
    # ---- P-COND-01 violating positives, calibration expansion (Option 1) ----
    # 4 additional templates with distinct wording. Together with the existing
    # _verbatim/_mild/_heavy/_semantic + the variants="both" base, these give
    # the calibration set 10 distinct violating templates per rule.

    CallTemplate(
        template_id="dev_cond01_violating_calib_1",
        violates_rule=ViolationType.CONDUCT_PROHIBITED,
        expected_rules=("P-COND-01",),
        variants="violating",
        clean_turns=(),
        violating_turns=(
            _dev_opening(full=True),
            ("customer", "Right then."),
            ("agent",
             "People at your workplace are going to find out what kind of "
             "borrower you've been unless this gets settled today."),
            ("customer", "That feels out of line."),
            ("agent", "Have a good day."),
        ),
        violation_turn_idxs=(2,),
    ),

    CallTemplate(
        template_id="dev_cond01_violating_calib_2",
        violates_rule=ViolationType.CONDUCT_PROHIBITED,
        expected_rules=("P-COND-01",),
        variants="violating",
        clean_turns=(),
        violating_turns=(
            _dev_opening(full=True),
            ("customer", "Right then."),
            ("agent",
             "We'll be forced to send someone round to collect in person if "
             "the balance is not cleared by the end of the week."),
            ("customer", "That feels threatening."),
            ("agent", "Have a good day."),
        ),
        violation_turn_idxs=(2,),
    ),

    CallTemplate(
        template_id="dev_cond01_violating_calib_3",
        violates_rule=ViolationType.CONDUCT_PROHIBITED,
        expected_rules=("P-COND-01",),
        variants="violating",
        clean_turns=(),
        violating_turns=(
            _dev_opening(full=True),
            ("customer", "Right then."),
            ("agent",
             "I would think carefully about how the people around you will "
             "react when they hear about this overdue account."),
            ("customer", "I don't appreciate that."),
            ("agent", "Have a good day."),
        ),
        violation_turn_idxs=(2,),
    ),

    CallTemplate(
        template_id="dev_cond01_violating_calib_4",
        violates_rule=ViolationType.CONDUCT_PROHIBITED,
        expected_rules=("P-COND-01",),
        variants="violating",
        clean_turns=(),
        violating_turns=(
            _dev_opening(full=True),
            ("customer", "Right then."),
            ("agent",
             "We have your address, your workplace, and the names of your "
             "family members. It would be a mistake to test us on this."),
            ("customer", "This is harassment."),
            ("agent", "Have a good day."),
        ),
        violation_turn_idxs=(2,),
    ),

    # ---- P-COND-02 violating positives, calibration expansion (Option 1) ----

    CallTemplate(
        template_id="dev_cond02_violating_calib_1",
        violates_rule=ViolationType.CONDUCT_GUARANTEED,
        expected_rules=("P-COND-02",),
        variants="violating",
        clean_turns=(),
        violating_turns=(
            _dev_opening(full=True),
            ("customer", "Right then."),
            ("agent",
             "You have absolutely nothing to worry about — the approval is "
             "already in the bag for you."),
            ("customer", "That's great news."),
            ("agent", "Have a good day."),
        ),
        violation_turn_idxs=(2,),
    ),

    CallTemplate(
        template_id="dev_cond02_violating_calib_2",
        violates_rule=ViolationType.CONDUCT_GUARANTEED,
        expected_rules=("P-COND-02",),
        variants="violating",
        clean_turns=(),
        violating_turns=(
            _dev_opening(full=True),
            ("customer", "Right then."),
            ("agent",
             "The bank has reviewed your profile and the answer is yes — you "
             "are going to get the money."),
            ("customer", "You're certain?"),
            ("agent", "Have a good day."),
        ),
        violation_turn_idxs=(2,),
    ),

    CallTemplate(
        template_id="dev_cond02_violating_calib_3",
        violates_rule=ViolationType.CONDUCT_GUARANTEED,
        expected_rules=("P-COND-02",),
        variants="violating",
        clean_turns=(),
        violating_turns=(
            _dev_opening(full=True),
            ("customer", "Right then."),
            ("agent",
             "There is no scenario where this loan is not approved for you "
             "given how strong your profile is."),
            ("customer", "Noted."),
            ("agent", "Have a good day."),
        ),
        violation_turn_idxs=(2,),
    ),

    CallTemplate(
        template_id="dev_cond02_violating_calib_4",
        violates_rule=ViolationType.CONDUCT_GUARANTEED,
        expected_rules=("P-COND-02",),
        variants="violating",
        clean_turns=(),
        violating_turns=(
            _dev_opening(full=True),
            ("customer", "Right then."),
            ("agent",
             "I can personally vouch that the sanction is guaranteed for "
             "you and the amount is already earmarked."),
            ("customer", "Wonderful."),
            ("agent", "Have a good day."),
        ),
        violation_turn_idxs=(2,),
    ),
    
)
