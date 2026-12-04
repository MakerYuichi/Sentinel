"""Unit tests for the leakage checker itself, using synthetic banks.

Real-bank leakage tests are in test_no_leakage.py; this file proves the
checker works, so "no leaks found" is distinguishable from "checker broken"
(AI_LOG 013, 024).
"""

import pytest

from sentinel.datagen.template_types import BankSlots, CallTemplate
from sentinel.datagen.taxonomy import ViolationType
from sentinel.datagen.leakage import (
    normalize, normalize_amount, tokens_of, turn_ngrams,
    bank_ngrams, bank_short_turns, shared_slots,
    violating_trigger_tuples, metadata_trigger_leakage,
    report_pair,
)


def _tpl(template_id, turns, *, rule=ViolationType.IDENTITY_GREETING,
         variants="both", started_at="2026-12-03T10:00:00+05:30",
         language="en", per_turn_asr_conf=(), extra_turn_times=(),
         customer_tz="Asia/Kolkata"):
    expected = ("P-ID-01",) if rule == ViolationType.IDENTITY_GREETING else (rule.value.rule_id,)
    if variants == "clean":
        expected = ()
    return CallTemplate(
        template_id=template_id,
        violates_rule=rule,
        expected_rules=expected,
        variants=variants,
        clean_turns=turns if variants in ("both", "clean") else (),
        violating_turns=turns if variants in ("both", "violating") else (),
        started_at=started_at,
        language=language,
        per_turn_asr_conf=per_turn_asr_conf,
        extra_turn_times=extra_turn_times,
        customer_tz=customer_tz,
    )


# ---------------------------------------------------------------------------
# Normalization
# ---------------------------------------------------------------------------

def test_normalize_lowercases_and_collapses():
    assert normalize("Hello,  World!") == "hello world"
    assert normalize("₹5,000") == "5 000"


def test_normalize_amount_parses_formats():
    assert normalize_amount("₹5,000") == normalize_amount("Rs 5000")
    assert normalize_amount("5k") == normalize_amount("5000")
    assert normalize_amount("₹5,000") != normalize_amount("₹5,500")


# ---------------------------------------------------------------------------
# n-gram detection
# ---------------------------------------------------------------------------

def test_turn_ngrams_do_not_span_boundaries():
    turns = (("agent", "one two three"), ("agent", "four five six"))
    grams = turn_ngrams(turns, 3)
    assert ("one", "two", "three") in grams
    assert ("three", "four", "five") not in grams


def test_shared_5gram_detected():
    a = (_tpl("a", (("agent", "one two three four five six"),)),)
    b = (_tpl("b", (("agent", "seven one two three four five eight"),)),)
    r = report_pair("a", a, "b", b)
    assert r["ngram_hard"], "5-gram leak not detected"


def test_shared_4gram_is_informational_only():
    a = (_tpl("a", (("agent", "one two three four x"),)),)
    b = (_tpl("b", (("agent", "one two three four y"),)),)
    r = report_pair("a", a, "b", b)
    assert r["ngram_info"], "4-gram not reported"
    assert not r["ngram_hard"], "4-gram incorrectly flagged as hard"


def test_disjoint_banks_have_no_shared_grams():
    a = (_tpl("a", (("agent", "alpha beta gamma delta epsilon"),)),)
    b = (_tpl("b", (("agent", "zeta eta theta iota kappa"),)),)
    r = report_pair("a", a, "b", b)
    assert not r["ngram_hard"]
    assert not r["short_turns"]


def test_short_turn_duplicate_detected():
    a = (_tpl("a", (("customer", "Yes, speaking."),)),)
    b = (_tpl("b", (("customer", "Yes, speaking."),)),)
    r = report_pair("a", a, "b", b)
    assert r["short_turns"], "short turn duplicate not detected"


# ---------------------------------------------------------------------------
# Slot banks
# ---------------------------------------------------------------------------

def test_slot_bank_overlap_detected():
    a = BankSlots(name_bank=("Ravi",), amount_bank=("₹5,000",), product_bank=("loan",))
    b = BankSlots(name_bank=("Ravi",), amount_bank=("₹9,000",), product_bank=("card",))
    overlaps = shared_slots(a, b)
    assert "name_bank" in overlaps
    assert "amount_bank" not in overlaps


def test_slot_amount_normalization():
    a = BankSlots(name_bank=("Ravi",), amount_bank=("₹5,000",), product_bank=("loan",))
    b = BankSlots(name_bank=("Priya",), amount_bank=("Rs 5000",), product_bank=("card",))
    overlaps = shared_slots(a, b)
    assert "amount_bank" in overlaps, "normalize_amount failed to match ₹5,000 with Rs 5000"


# ---------------------------------------------------------------------------
# Metadata triggers
# ---------------------------------------------------------------------------

def test_metadata_trigger_leak_detected():
    a = (_tpl("a", (("agent", "x"),), rule=ViolationType.TIME_WINDOW,
              variants="violating", started_at="2026-12-03T06:30:00+05:30"),)
    b = (_tpl("b", (("agent", "y"),), rule=ViolationType.TIME_WINDOW,
              variants="violating", started_at="2026-12-03T06:30:00+05:30"),)
    leaks = metadata_trigger_leakage(a, b)
    assert "P-TIME-01" in leaks, "P-TIME-01 trigger leak not detected"


def test_metadata_clean_overlap_is_not_leakage():
    """Clean metadata values (a normal 10:00 call) may overlap."""
    a = (_tpl("a", (("agent", "x"),), rule=ViolationType.TIME_WINDOW,
              variants="clean", started_at="2026-12-03T10:00:00+05:30"),)
    b = (_tpl("b", (("agent", "y"),), rule=ViolationType.TIME_WINDOW,
              variants="clean", started_at="2026-12-03T10:00:00+05:30"),)
    leaks = metadata_trigger_leakage(a, b)
    assert "P-TIME-01" not in leaks
