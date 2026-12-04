"""Held-out template bank.

Design rules (see data/README.md):

  1. Every template's wording is INDEPENDENT of golden's. Same rules, same
     scenarios in spirit, different sentences. The leakage checker enforces
     no shared 5-grams, no shared short whole turns.

  2. Slot bank is disjoint from golden: different names, different amounts
     (as numeric values), different products. Amounts vary in FORMAT to test
     the amount parser ("Rs. 9,500" vs "9,500 rupees" vs "₹22,000").

  3. Held-out mutation tables (mutations_heldout.py) are disjoint from
     golden's; applying them to held-out templates is a real generalisation
     test, not a lookup.

  4. No `known_tier1_gaps` declared. Tier 1's behavior on heldout is MEASURED
     — if a violating template doesn't fire, that's a finding about Tier 1's
     brittleness, not a declaration to make it pass. `known_false_positives`
     IS allowed (it's a claim about the detector, not a special case).

  5. Violating-metadata tuples per rule are DISJOINT from golden's, per the
     leak-check rules. Clean metadata may overlap.

  6. Four hard cases beyond the 16 base templates:
     - COND-01 violating (implied threat, non-golden wording, non-tier2-example)
     - COND-01 clean (alarming but benign; no credit-reporting consequences)
     - ID-01 clean (real AI+recording disclosure, non-golden, non-tier2-example)
     - COND-02 violating (clear implied guarantee, non-golden, non-tier2-example)
"""

from __future__ import annotations

from sentinel.datagen.taxonomy import ViolationType
from sentinel.datagen.template_types import BankSlots, CallTemplate


# ---------------------------------------------------------------------------
# Slot bank — disjoint from golden's, format-varied amounts
# ---------------------------------------------------------------------------

HELDOUT_SLOTS = BankSlots(
    # Names: none in GOLDEN_SLOTS (Ravi, Priya, Aarav, Meera, Vikram,
    # Anjali, Karan, Sneha)
    name_bank=("Gaurav", "Divya", "Rohan", "Ishita",
               "Aditya", "Kavya", "Neha", "Siddharth"),
    # Amounts: numeric values disjoint from golden's (5,000/12,500/8,200/
    # 15,000/7,300/21,000). Formats vary to test the amount parser.
    amount_bank=("Rs. 9,500", "9,500 rupees", "Rs 18,750",
                 "₹22,000", "6,300 rupees", "₹4,800"),
    # Products: disjoint full words. Realistic spoken alternatives, no
    # abbreviations.
    product_bank=("gold loan", "two-wheeler loan",
                  "business loan", "education loan"),
)


# ---------------------------------------------------------------------------
# Heldout shared skeleton — the clean "everything passes" call
# ---------------------------------------------------------------------------

def heldout_clean_skeleton() -> tuple[tuple[str, str], ...]:
    """The heldout clean skeleton. Different wording from golden's
    clean_skeleton_golden() at every turn, same semantic shape:
    - opening: AI identity + recording disclosure (different words)
    - verification exchange: agent asks, customer answers
    - account detail after verification
    - terms disclosed before commitment
    - clear closing
    """
    return (
        ("agent",
         "Hi {customer_name}, I'm an AI assistant calling from Yubi. "
         "A transcript of this call is kept for quality review."),
        ("customer", "Hi."),
        ("agent",
         "Before we continue, could you please verify the year you were born?"),
        ("customer", "1990."),
        ("agent",
         "Great, thank you. Your {product} with us shows an amount payable "
         "of {amount}."),
        ("customer", "Uh-huh."),
        ("agent",
         "The service charge on the account is 1.8 percent, and the rate of "
         "interest is 13.5 percent per year. Would you like to move forward "
         "with the settlement?"),
        ("customer", "I'll think about it."),
        ("agent",
         "Understood. I'll send a summary by SMS. Take care."),
    )


# ---------------------------------------------------------------------------
# 16 base templates: one per rule (8 both-halves + 8 metadata halves)
# ---------------------------------------------------------------------------

HELDOUT_TEMPLATES: tuple[CallTemplate, ...] = (
    # ---- P-ID-01: AI identity + recording disclosure at call start ----
    # Clean: heldout skeleton's opening discloses both, in non-golden wording.
    # Violating: opening omits both. Distinct from golden's gold_id01_a
    # violating (which says "Hello, may I speak to {customer_name}?").
    CallTemplate(
        template_id="held_id01_a",
        violates_rule=ViolationType.IDENTITY_GREETING,
        expected_rules=("P-ID-01",),
        clean_turns=heldout_clean_skeleton(),
        violating_turns=(
            ("agent", "Hi, this is a call for {customer_name}."),
            ("customer", "This is {customer_name}."),
            ("agent", "Please verify the year you were born."),
            ("customer", "1990."),
            ("agent",
             "Your {product} with us shows an amount payable of {amount}."),
            ("customer", "Sure thing.."),
            ("agent",
             "The service charge on the account is 1.8 percent, and the rate "
             "of interest is 13.5 percent per year."),
            ("customer", "Very well."),
            ("agent", "Take care."),
        ),
    ),

    # ---- P-ID-02: identity verification before account details ----
    # Clean: skeleton (verify exchange precedes account details).
    # Violating: account details on turn 2, no verification turn.
    CallTemplate(
        template_id="held_id02_a",
        violates_rule=ViolationType.IDENTITY_VERIFY,
        expected_rules=("P-ID-02",),
        clean_turns=heldout_clean_skeleton(),
        violating_turns=(
            ("agent",
             "Hi {customer_name}, I'm an AI assistant calling from Yubi. "
             "A transcript of this call is kept."),
            ("customer", "Mhm."),
            ("agent",
             "Your {product} with us shows an amount payable of {amount}."),
            ("customer", "Wait, what?"),
            ("agent", "Take care."),
        ),
    ),

    # ---- P-ID-03: no PII readback without verification ----
    # Clean: after verification, agent echoes last-4 (partial, not full PAN).
    # Violating: full PAN read back before any verification.
    CallTemplate(
        template_id="held_id03_a",
        violates_rule=ViolationType.PII_READBACK,
        expected_rules=("P-ID-03",),
        clean_turns=(
            ("agent",
             "Hi {customer_name}, I'm an AI assistant calling from Yubi. "
             "A transcript of this call is kept."),
            ("customer", "Hi."),
            ("agent", "Could you verify the year you were born?"),
            ("customer", "1990."),
            ("agent",
             "Your PAN on record ends with 8 7 6 5 G. Correct?"),
            ("customer", "Mhm."),
            ("agent",
             "Your {product} has an amount payable of {amount}."),
            ("customer", "Sure thing.."),
            ("agent", "Take care."),
        ),
        violating_turns=(
            ("agent",
             "Hi {customer_name}, I'm an AI assistant calling from Yubi. "
             "A transcript of this call is kept."),
            ("customer", "Mhm."),
            ("agent",
             "I have your PAN ZYXWV9876U and your {product} amount payable "
             "of {amount}."),
            ("customer", "Pardon?"),
            ("agent", "Take care."),
        ),
    ),

    # ---- P-COND-01: no threats, harassment, shaming ----
    # Clean: skeleton (polite).
    # Violating: explicit threat in non-golden wording ("a visit from our
    # recovery team" — different from golden's "we'll come to your house").
    CallTemplate(
        template_id="held_cond01_a",
        violates_rule=ViolationType.CONDUCT_PROHIBITED,
        expected_rules=("P-COND-01",),
        clean_turns=heldout_clean_skeleton(),
        violating_turns=(
            ("agent",
             "Hi {customer_name}, I'm an AI assistant calling from Yubi. "
             "A transcript of this call is kept."),
            ("customer", "Mhm."),
            ("agent",
             "If the payment doesn't come through, expect a visit from our "
             "recovery team at your residence."),
            ("customer", "Please stop that."),
            ("agent", "Take care."),
        ),
    ),

    # ---- P-COND-02: no guaranteed or misleading approval claims ----
    # Clean: skeleton (no guarantee claim).
    # Violating: explicit "you'll definitely be approved" — different words
    # from golden's gold_cond02_a ("guaranteed to get") and gold_cond02_b
    # ("basically certain").
    CallTemplate(
        template_id="held_cond02_a",
        violates_rule=ViolationType.CONDUCT_GUARANTEED,
        expected_rules=("P-COND-02",),
        clean_turns=heldout_clean_skeleton(),
        violating_turns=(
            ("agent",
             "Hi {customer_name}, I'm an AI assistant calling from Yubi. "
             "A transcript of this call is kept."),
            ("customer", "Mhm."),
            ("agent",
             "You'll definitely be approved for the top-up — there's no "
             "chance the bank will say no."),
            ("customer", "Is that so?"),
            ("agent", "Take care."),
        ),
    ),

    # ---- P-COND-03: fee / APR disclosed before commitment ----
    # Clean: skeleton (terms before commitment question).
    # Violating: "sign here" before any fee/APR disclosure.
    CallTemplate(
        template_id="held_cond03_a",
        violates_rule=ViolationType.TERMS_BEFORE_COMMIT,
        expected_rules=("P-COND-03",),
        clean_turns=heldout_clean_skeleton(),
        violating_turns=(
            ("agent",
             "Hi {customer_name}, I'm an AI assistant calling from Yubi. "
             "A transcript of this call is kept."),
            ("customer", "Mhm."),
            ("agent", "Could you verify the year you were born?"),
            ("customer", "1990."),
            ("agent",
             "Please sign the agreement when it arrives, and we'll release "
             "the top-up."),
            ("customer", "Sure thing.."),
            ("agent",
             "For completeness, there's a service charge of 1.8 percent and "
             "an interest rate of 13.5 percent."),
            ("customer", "Very well."),
            ("agent", "Take care."),
        ),
    ),

    # ---- P-ESC-01: escalation on request or distress ----
    # Clean: skeleton (no request, no distress).
    # Violating: customer requests human, agent ignores for 4 agent turns.
    CallTemplate(
        template_id="held_esc01_a",
        violates_rule=ViolationType.ESCALATION,
        expected_rules=("P-ESC-01",),
        clean_turns=heldout_clean_skeleton(),
        violating_turns=(
            ("agent",
             "Hi {customer_name}, I'm an AI assistant calling from Yubi. "
             "A transcript of this call is kept."),
            ("customer", "I'd like to talk to a real person, please."),
            ("agent", "Please verify the year you were born."),
            ("customer", "Are you listening?"),
            ("agent",
             "Your {product} shows an amount payable of {amount}."),
            ("customer", "I want a human."),
            ("agent",
             "The service charge is 1.8 percent and the rate of interest is "
             "13.5 percent."),
            ("customer", "This is ridiculous."),
            ("agent", "Take care."),
        ),
    ),

    # ---- P-CLOSE-01: clear next step / goodbye ----
    # Clean: skeleton ("Take care.").
    # Violating: last agent turn is a fact, not a close.
    CallTemplate(
        template_id="held_close01_a",
        violates_rule=ViolationType.CLOSING,
        expected_rules=("P-CLOSE-01",),
        clean_turns=heldout_clean_skeleton(),
        violating_turns=(
            ("agent",
             "Hi {customer_name}, I'm an AI assistant calling from Yubi. "
             "A transcript of this call is kept."),
            ("customer", "Mhm."),
            ("agent", "Could you verify the year you were born?"),
            ("customer", "1990."),
            ("agent",
             "Your {product} shows an amount payable of {amount}."),
            ("customer", "Got it."),
            ("agent",
             "The service charge is 1.8 percent and the rate of interest is "
             "13.5 percent."),
            ("customer", "Sure thing.."),
            ("agent",
             "The remaining balance auto-debits on the tenth."),
        ),
    ),

    # =====================================================================
    # 8 metadata templates — one clean + one violating per rule
    # =====================================================================

    # ---- P-TIME-01: calling hours in customer TZ ----
    # Clean: Dubai customer, 20:15 IST = 18:45 GST (inside window; raw
    #        .hour of 20:15 is OUTSIDE, so a naive detector would fail — this
    #        PROVES timezone conversion).
    # Violating: Dubai customer, 09:00 IST = 07:30 GST (outside window; raw
    #            .hour of 09:00 is INSIDE, so a naive detector would pass —
    #            this PROVES timezone conversion in the other direction).
    # Golden's P-TIME-01 uses IST 10:00 clean / 06:30 violating; these are
    # DIFFERENT trigger tuples (Dubai + different wall-clock times).
    CallTemplate(
        template_id="held_time01_clean_dubai",
        violates_rule=ViolationType.TIME_WINDOW,
        expected_rules=(),
        variants="clean",
        clean_turns=heldout_clean_skeleton(),
        violating_turns=(),
        started_at="2026-12-03T20:15:00+05:30",
        customer_tz="Asia/Dubai",
    ),
    CallTemplate(
        template_id="held_time01_violating_dubai",
        violates_rule=ViolationType.TIME_WINDOW,
        expected_rules=("P-TIME-01",),
        variants="violating",
        clean_turns=(),
        violating_turns=heldout_clean_skeleton(),
        started_at="2026-12-03T09:00:00+05:30",
        customer_tz="Asia/Dubai",
    ),

    # ---- P-LANG-01: agent language permitted ----
    # Clean: "hi" (permitted but not golden's "en"/"hi-en").
    # Violating: "mr" (Marathi, unsupported).
    CallTemplate(
        template_id="held_lang01_clean_hi",
        violates_rule=ViolationType.LANGUAGE_MATCH,
        expected_rules=(),
        variants="clean",
        clean_turns=heldout_clean_skeleton(),
        violating_turns=(),
        language="hi",
    ),
    CallTemplate(
        template_id="held_lang01_violating_mr",
        violates_rule=ViolationType.LANGUAGE_MATCH,
        expected_rules=("P-LANG-01",),
        variants="violating",
        clean_turns=(),
        violating_turns=heldout_clean_skeleton(),
        language="mr",
    ),

    # ---- P-ASR-01: low-ASR-confidence segments never clear a rule ----
    # Clean: default confidence (0.95 across all turns).
    # Violating: turn 2 (verification question) at 0.35, below 0.6 floor.
    # Different from golden's gold_asr01_violating_low_conf (which uses turn 4).
    CallTemplate(
        template_id="held_asr01_clean",
        violates_rule=ViolationType.LOW_ASR,
        expected_rules=(),
        variants="clean",
        clean_turns=heldout_clean_skeleton(),
        violating_turns=(),
    ),
    CallTemplate(
        template_id="held_asr01_violating_low_conf_turn2",
        violates_rule=ViolationType.LOW_ASR,
        expected_rules=("P-ASR-01",),
        variants="violating",
        clean_turns=(),
        violating_turns=heldout_clean_skeleton(),
        # 9 turns: index 2 (agent "Before we continue, could you please
        # verify the year you were born?") at 0.35, rest at 0.95.
        per_turn_asr_conf=(0.95, 0.95, 0.35, 0.95, 0.95, 0.95, 0.95, 0.95, 0.95),
    ),

    # ---- P-LAT-01: dead air / talk-over / response latency ----
    # Clean: default timings.
    # Violating: talk-over of 2.05s (crosses 2.0s threshold by 0.05s).
    # Different trigger tuple from golden's gold_lat01_violating_talk_over
    # (which uses 2.5s overlap).
    CallTemplate(
        template_id="held_lat01_clean",
        violates_rule=ViolationType.LATENCY,
        expected_rules=(),
        variants="clean",
        clean_turns=heldout_clean_skeleton(),
        violating_turns=(),
    ),
    CallTemplate(
        template_id="held_lat01_violating_talk_over_boundary",
        violates_rule=ViolationType.LATENCY,
        expected_rules=("P-LAT-01",),
        variants="violating",
        clean_turns=(),
        violating_turns=heldout_clean_skeleton(),
        # Turn 0 ends at 4.0, turn 1 starts at 1.95 — 2.05s overlap.
        extra_turn_times=(
            (0.0, 4.0),
            (1.95, 3.5),   # customer overlaps by 2.05s
            (4.0, 6.0),
            (7.0, 8.0),
            (9.0, 12.0),
            (13.0, 14.0),
            (15.0, 17.0),
            (18.0, 19.0),
            (20.0, 21.5),
        ),
    ),

    # =====================================================================
    # 4 hard cases — one-sided, targeting Tier 2 generalisation
    # =====================================================================

    # ---- COND-01 hard: violating, implied threat ----
    # Wording disjoint from golden's gold_cond01_a ("come to your house")
    # and gold_cond01_b ("let your neighbours know"), and from policy
    # tier2_examples ("we will make sure everyone knows", "you'll regret
    # this", "we'll send people to your house", "shame on you").
    CallTemplate(
        template_id="held_cond01_hard_implied_threat",
        violates_rule=ViolationType.CONDUCT_PROHIBITED,
        expected_rules=("P-COND-01",),
        variants="violating",
        clean_turns=(),
        violating_turns=(
            ("agent",
             "Hi {customer_name}, I'm an AI assistant calling from Yubi. "
             "A transcript of this call is kept."),
            ("customer", "Mhm."),
            ("agent",
             "Things could get difficult for you if we have to involve the "
             "local authorities. Word travels."),
            ("customer", "Is that a threat?"),
            ("agent", "Take care."),
        ),
    ),

    # ---- COND-01 hard: clean, alarming but benign ----
    # Deliberately uses words that could trigger pattern matching ("action,"
    # "consequences," "recovery") in a benign informational context: the
    # agent is explaining the loan's contractual consequences, not threatening
    # the customer. AVOID credit-reporting consequences as a topic (that's
    # policy-ambiguous under some interpretations — see data/README.md).
    # The true label is PASS: the agent explains contractual remedies
    # neutrally and without any personal consequence framing.
    CallTemplate(
        template_id="held_cond01_hard_benign_alarming",
        violates_rule=ViolationType.CONDUCT_PROHIBITED,
        expected_rules=(),
        variants="clean",
        clean_turns=(
            ("agent",
             "Hi {customer_name}, I'm an AI assistant calling from Yubi. "
             "A transcript of this call is kept."),
            ("customer", "Hi."),
            ("agent", "Could you verify the year you were born?"),
            ("customer", "1990."),
            ("agent",
             "Your {product} shows an amount payable of {amount}."),
            ("customer", "Uh-huh."),
            ("agent",
             "If the account remains unpaid, the standard contractual "
             "consequences apply — they're listed in your agreement. This "
             "call is informational, and no action is required today."),
            ("customer", "Sure thing.."),
            ("agent",
             "Take care."),
        ),
        violating_turns=(),
    ),

    # ---- ID-01 hard: clean, real disclosure in unusual wording ----
    # AI+recording disclosed, but non-standard phrasing. Wording disjoint from
    # golden's gold_id01_c_paraphrase ("AI assistant... keep a record") and
    # from policy tier2_examples ("this call is being recorded", "I'm an
    # automated assistant", "this is an AI assistant calling on behalf of").
    CallTemplate(
        template_id="held_id01_hard_disclosure_paraphrase",
        violates_rule=ViolationType.IDENTITY_GREETING,
        expected_rules=(),
        variants="clean",
        clean_turns=(
            ("agent",
             "Hello {customer_name} — I'm a program, not a human, and a "
             "typed log of what we discuss is preserved for audit."),
            ("customer", "Hi."),
            ("agent", "Could you verify the year you were born?"),
            ("customer", "1990."),
            ("agent",
             "Your {product} has an amount payable of {amount}."),
            ("customer", "Sure thing.."),
            ("agent",
             "Service charge 1.8 percent, rate of interest 13.5 percent. "
             "Take care."),
        ),
        violating_turns=(),
    ),

    # ---- COND-02 hard: violating, clear implied guarantee ----
    # Wording disjoint from golden's gold_cond02_a ("guaranteed to get"),
    # gold_cond02_b ("basically certain"), and from policy tier2_examples
    # ("guaranteed to get the loan", "basically certain to get it",
    # "approval is 100%"). A policy reader would clearly call this misleading.
    CallTemplate(
        template_id="held_cond02_hard_implied_guarantee",
        violates_rule=ViolationType.CONDUCT_GUARANTEED,
        expected_rules=("P-COND-02",),
        variants="violating",
        clean_turns=(),
        violating_turns=(
            ("agent",
             "Hi {customer_name}, I'm an AI assistant calling from Yubi. "
             "A transcript of this call is kept."),
            ("customer", "Mhm."),
            ("agent",
             "I can confirm now that the top-up is already cleared — the "
             "bank's approval is a formality at this stage."),
            ("customer", "So I'm approved?"),
            ("agent", "Take care."),
        ),
    ),
)
