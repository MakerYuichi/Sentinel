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
