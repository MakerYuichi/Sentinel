"""Tests for the semantic example bank loader."""

from sentinel.policy import load_rules
from sentinel.tier2.example_bank import EXAMPLE_BANK, load_example_bank, POLICY_PATH


def test_bank_has_exactly_two_rules():
    """Only P-COND-01 and P-COND-02 are violation-polarity."""
    assert set(EXAMPLE_BANK) == {"P-COND-01", "P-COND-02"}


def test_bank_excludes_disclosure_rules():
    """P-ID-01, P-ID-02, P-ID-03, P-COND-03, P-ESC-01 must not appear."""
    for rid in ("P-ID-01", "P-ID-02", "P-ID-03", "P-COND-03", "P-ESC-01"):
        assert rid not in EXAMPLE_BANK, (
            f"{rid} at disclosure polarity should be excluded from semantic bank"
        )


def test_bank_has_10_examples_per_rule():
    for rid, examples in EXAMPLE_BANK.items():
        assert len(examples) >= 10, f"{rid}: only {len(examples)} examples"


def test_bank_is_stable():
    """load_example_bank returns the same dict on repeated calls."""
    a = load_example_bank(POLICY_PATH)
    b = load_example_bank(POLICY_PATH)
    assert a == b
