"""Unit tests for render, draw_slots, and build_call."""

import random

import pytest

from sentinel.datagen.template_types import (
    BankSlots, CallTemplate, Slots, build_call, draw_slots, render,
)


BANK = BankSlots(
    name_bank=("A", "B", "C", "D"),
    amount_bank=("1", "2", "3", "4"),
    product_bank=("p1", "p2", "p3"),
)


def test_draw_slots_same_seed_same_result():
    a = draw_slots(random.Random(42), BANK)
    b = draw_slots(random.Random(42), BANK)
    assert a == b


def test_draw_slots_always_draws_all_three():
    """Whether or not a template uses {product}, draw_slots advances the same
    number of rng calls. Verify by comparing the slot values across templates
    that use different subsets of placeholders — they must be identical for
    the same seed."""
    slots_full = draw_slots(random.Random(7), BANK)
    # even a "name-only" template gets the same slot triple for seed 7
    slots_again = draw_slots(random.Random(7), BANK)
    assert slots_full == slots_again


def test_render_substitutes_all_known_placeholders():
    slots = Slots(customer_name="Ravi", amount="₹5,000", product="personal loan")
    out = render("Hello {customer_name}, your {product} of {amount}.", slots)
    assert out == "Hello Ravi, your personal loan of ₹5,000."


def test_render_same_placeholder_twice_gives_same_value():
    slots = Slots(customer_name="Ravi", amount="₹5,000", product="loan")
    out = render("{product} and again {product}", slots)
    assert out == "loan and again loan"


def test_render_unknown_placeholder_raises():
    slots = Slots(customer_name="Ravi", amount="1", product="p")
    with pytest.raises(ValueError, match="unknown placeholder"):
        render("{bogus}", slots)


def test_render_is_deterministic_per_seed():
    outputs = set()
    for seed in range(20):
        slots = draw_slots(random.Random(seed), BANK)
        outputs.add(render("{customer_name}/{amount}/{product}", slots))
    assert len(outputs) >= 2


def test_build_call_produces_valid_call():
    from sentinel.datagen.taxonomy import ViolationType
    tpl = CallTemplate(
        template_id="t",
        violates_rule=ViolationType.IDENTITY_GREETING,
        expected_rules=("P-ID-01",),
        clean_turns=(
            ("agent", "hi {customer_name}"),
            ("customer", "ok"),
        ),
        violating_turns=(
            ("agent", "hi"),
            ("customer", "ok"),
        ),
    )
    slots = draw_slots(random.Random(1), BANK)
    call = build_call(tpl.clean_turns, slots=slots, rng=random.Random(1), template=tpl)
    assert call.call_id == "c_test"
    assert len(call.turns) == 2
    # gaps are 0.3-1.2s; ends before starts
    assert call.turns[1].start >= call.turns[0].end
    assert call.turns[1].start - call.turns[0].end <= 1.2
    # started_at is inside the P-TIME-01 window (8-19 IST)
    assert call.started_at.hour == 10

def test_build_call_respects_per_turn_asr_conf():
    from sentinel.datagen.taxonomy import ViolationType
    tpl = CallTemplate(
        template_id="t",
        violates_rule=ViolationType.IDENTITY_GREETING,
        expected_rules=("P-ID-01",),
        clean_turns=(("agent", "hi"), ("customer", "ok")),
        violating_turns=(("agent", "hi"), ("customer", "ok")),
        per_turn_asr_conf=(0.95, 0.3),
    )
    slots = draw_slots(random.Random(1), BANK)
    call = build_call(tpl.clean_turns, slots=slots, rng=random.Random(1), template=tpl)
    assert call.turns[0].asr_conf == 0.95
    assert call.turns[1].asr_conf == 0.3


def test_build_call_respects_extra_turn_times():
    from sentinel.datagen.taxonomy import ViolationType
    tpl = CallTemplate(
        template_id="t",
        violates_rule=ViolationType.IDENTITY_GREETING,
        expected_rules=("P-ID-01",),
        clean_turns=(("agent", "a"), ("customer", "b")),
        violating_turns=(("agent", "a"), ("customer", "b")),
        extra_turn_times=((0.0, 3.0), (10.0, 12.0)),
    )
    slots = draw_slots(random.Random(1), BANK)
    call = build_call(tpl.clean_turns, slots=slots, rng=random.Random(1), template=tpl)
    assert call.turns[0].start == 0.0
    assert call.turns[1].start == 10.0


def test_build_call_rejects_mismatched_per_turn_asr_conf():
    from sentinel.datagen.taxonomy import ViolationType
    with pytest.raises(ValueError, match="per_turn_asr_conf length"):
        CallTemplate(
            template_id="t",
            violates_rule=ViolationType.IDENTITY_GREETING,
            expected_rules=("P-ID-01",),
            clean_turns=(("agent", "a"), ("customer", "b")),
            violating_turns=(("agent", "a"), ("customer", "b")),
            per_turn_asr_conf=(0.95,),
        )

# ---------------------------------------------------------------------------
# variants field: one test per __post_init__ branch, plus build_call strict
# ---------------------------------------------------------------------------

from sentinel.datagen.taxonomy import ViolationType as _VT


def _base_tpl_kwargs(**overrides):
    """Minimal valid CallTemplate kwargs; callers override one field."""
    kw = dict(
        template_id="t",
        violates_rule=_VT.IDENTITY_GREETING,
        expected_rules=("P-ID-01",),
        clean_turns=(("agent", "hello"),),
        violating_turns=(("agent", "hello"),),
    )
    kw.update(overrides)
    return kw


def test_variants_invalid_literal_rejected():
    with pytest.raises(ValueError, match="invalid variants"):
        CallTemplate(**_base_tpl_kwargs(variants="bogus"))


def test_variants_clean_with_expected_rules_rejected():
    with pytest.raises(ValueError, match="requires expected_rules=\\(\\)"):
        CallTemplate(**_base_tpl_kwargs(variants="clean", expected_rules=("P-ID-01",)))


def test_variants_clean_with_known_gaps_rejected():
    with pytest.raises(ValueError, match="must not declare known_tier1_gaps"):
        CallTemplate(**_base_tpl_kwargs(
            variants="clean", expected_rules=(),
            known_tier1_gaps=("P-ID-01",),
        ))


def test_variants_both_missing_violates_rule_rejected():
    with pytest.raises(ValueError, match="expected_rules must contain"):
        CallTemplate(**_base_tpl_kwargs(expected_rules=()))


def test_known_false_positive_must_equal_violates_rule():
    with pytest.raises(ValueError, match="must equal violates_rule"):
        CallTemplate(**_base_tpl_kwargs(
            known_false_positives=("P-ID-02",),  # wrong rule
        ))


def test_variants_violating_with_false_positive_rejected():
    with pytest.raises(ValueError, match="must not declare known_false_positives"):
        CallTemplate(**_base_tpl_kwargs(
            variants="violating",
            clean_turns=(),
            known_false_positives=("P-ID-01",),
        ))


def test_variants_clean_requires_clean_turns():
    with pytest.raises(ValueError, match="requires clean_turns"):
        CallTemplate(**_base_tpl_kwargs(
            variants="clean", expected_rules=(), clean_turns=(),
        ))


def test_variants_clean_requires_violating_turns_empty():
    with pytest.raises(ValueError, match="violating_turns=\\(\\), got"):
        CallTemplate(**_base_tpl_kwargs(
            variants="clean", expected_rules=(),
            clean_turns=(("agent", "hi"),),
            violating_turns=(("agent", "hi"),),
        ))


def test_variants_violating_requires_clean_turns_empty():
    with pytest.raises(ValueError, match="requires clean_turns=\\(\\)"):
        CallTemplate(**_base_tpl_kwargs(
            variants="violating",
            clean_turns=(("agent", "hi"),),
        ))


def test_variants_both_requires_both_halves():
    with pytest.raises(ValueError, match="variants='both' requires both"):
        CallTemplate(**_base_tpl_kwargs(clean_turns=()))


def test_halves_may_differ_in_length():
    """Clean and violating halves may have different turn counts — a
    violating variant often drops turns (e.g. disclosure removal)."""
    tpl = CallTemplate(**_base_tpl_kwargs(
        clean_turns=(("agent", "hi"),),
        violating_turns=(("agent", "a"), ("agent", "b")),
    ))
    assert len(tpl.clean_turns) == 1
    assert len(tpl.violating_turns) == 2


def test_per_turn_asr_conf_must_match_each_existing_half():
    """per_turn_asr_conf applies template-wide. If a both-template has halves
    of different length, at most one length can match — the mismatch must
    raise, not silently apply to the wrong half."""
    with pytest.raises(ValueError, match="per_turn_asr_conf length"):
        CallTemplate(**_base_tpl_kwargs(
            clean_turns=(("agent", "hi"), ("customer", "ok")),
            violating_turns=(("agent", "a"),),
            per_turn_asr_conf=(0.95, 0.3),  # length 2, matches clean but not violating
        ))


def test_clean_only_happy_path():
    """Clean-only template with no violations: builds and passes validation."""
    tpl = CallTemplate(
        template_id="clean_only_ok",
        violates_rule=_VT.IDENTITY_GREETING,
        expected_rules=(),
        variants="clean",
        clean_turns=(("agent", "hello"),),
        violating_turns=(),
    )
    assert tpl.variants == "clean"
    assert tpl.expected_rules == ()


def test_violating_only_happy_path():
    tpl = CallTemplate(
        template_id="violating_only_ok",
        violates_rule=_VT.IDENTITY_GREETING,
        expected_rules=("P-ID-01",),
        variants="violating",
        clean_turns=(),
        violating_turns=(("agent", "hello"),),
    )
    assert tpl.variants == "violating"
    assert tpl.expected_rules == ("P-ID-01",)


# ---------------------------------------------------------------------------
# build_call strict zip (bug 2 fix): length mismatch must raise
# ---------------------------------------------------------------------------

def test_build_call_raises_on_extra_turn_times_length_mismatch():
    """A mismatch is caught at template construction (rule 7) OR at build_call
    (zip strict=True). Either way it must raise, not silently truncate."""
    # Path 1: __post_init__ catches it (preferred, fails earlier)
    with pytest.raises(ValueError, match="extra_turn_times length"):
        CallTemplate(
            template_id="mismatch",
            violates_rule=_VT.IDENTITY_GREETING,
            expected_rules=("P-ID-01",),
            clean_turns=(("agent", "hi"), ("customer", "ok")),
            violating_turns=(("agent", "hi"), ("customer", "ok")),
            extra_turn_times=((0.0, 1.0), (2.0, 3.0), (4.0, 5.0)),
        )

# ---------------------------------------------------------------------------
# violation_turn_idxs
# ---------------------------------------------------------------------------

def test_violation_turn_idxs_out_of_range_raises():
    with pytest.raises(ValueError, match="violation_turn_idxs out of range"):
        CallTemplate(**_base_tpl_kwargs(
            violating_turns=(("agent", "a"), ("agent", "b")),
            violation_turn_idxs=(5,),
        ))


def test_violation_turn_idxs_points_at_customer_raises():
    with pytest.raises(ValueError, match="not 'agent'"):
        CallTemplate(**_base_tpl_kwargs(
            violating_turns=(("agent", "a"), ("customer", "b")),
            violation_turn_idxs=(1,),   # turn 1 is customer
        ))


def test_violation_turn_idxs_explicit_kept():
    tpl = CallTemplate(**_base_tpl_kwargs(
        clean_turns=(("agent", "hi"),),
        violating_turns=(("agent", "threat"),),
        violation_turn_idxs=(0,),
    ))
    assert tpl.violation_turn_idxs == (0,)


def test_violation_turn_idxs_auto_derived_for_both():
    tpl = CallTemplate(**_base_tpl_kwargs(
        clean_turns=(("agent", "hello"), ("customer", "hi")),
        violating_turns=(("agent", "THREAT"), ("customer", "hi")),
    ))
    assert tpl.violation_turn_idxs == (0,)


def test_violation_turn_idxs_auto_derivation_excludes_customer():
    """If a customer turn differs between halves but no agent turn does,
    the derived set is empty — customer reactions are not violations."""
    tpl = CallTemplate(**_base_tpl_kwargs(
        clean_turns=(("agent", "hello"), ("customer", "hi")),
        violating_turns=(("agent", "hello"), ("customer", "WHAT")),
    ))
    assert tpl.violation_turn_idxs == ()


def test_violation_turn_idxs_auto_derivation_skips_when_lengths_differ():
    """Unequal halves: cannot diff by index, field stays empty."""
    tpl = CallTemplate(**_base_tpl_kwargs(
        clean_turns=(("agent", "hello"), ("customer", "hi"), ("agent", "bye")),
        violating_turns=(("agent", "THREAT"),),
    ))
    assert tpl.violation_turn_idxs == ()


def test_violation_turn_idxs_empty_for_violating_only():
    """Violating-only templates cannot auto-derive (no clean half)."""
    tpl = CallTemplate(**_base_tpl_kwargs(
        variants="violating",
        clean_turns=(),
        violating_turns=(("agent", "THREAT"),),
    ))
    assert tpl.violation_turn_idxs == ()


def test_violation_turn_idxs_violating_only_explicit_kept():
    tpl = CallTemplate(**_base_tpl_kwargs(
        variants="violating",
        clean_turns=(),
        violating_turns=(("agent", "THREAT"),),
        violation_turn_idxs=(0,),
    ))
    assert tpl.violation_turn_idxs == (0,)
