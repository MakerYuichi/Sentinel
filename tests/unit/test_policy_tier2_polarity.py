"""Policy tier2_polarity field: values, defaults, and the example-bank gate.

Only rules with tier2_polarity == "violation" enter the Tier 2 semantic
example bank. Every other rule's tier2_examples are ignored by the detector
(either disclosure-phrased, or empty).

This test enforces:
  1. tier2_polarity is one of {violation, disclosure, none} or omitted.
  2. The current policy has exactly two "violation" rules: P-COND-01, P-COND-02.
  3. P-ID-01 is the only "disclosure" rule.
  4. The two violation-polarity rules each have >= 10 tier2_examples (bank
     size needed for meaningful max-similarity).
  5. Rules with polarity "none" either have empty tier2_examples, or their
     examples are documented as out-of-scope (they're not in the semantic
     bank by construction).
"""

from pathlib import Path

import pytest

from sentinel.policy import load_rules


POLICY_PATH = Path(__file__).resolve().parents[2] / "policy" / "policy.yaml"


@pytest.fixture(scope="module")
def rules():
    return load_rules(POLICY_PATH)


def test_polarity_values_are_valid(rules):
    for r in rules:
        assert r.tier2_polarity in ("violation", "disclosure", "none"), (
            f"{r.id}: invalid polarity {r.tier2_polarity!r}"
        )


def test_exactly_two_violation_polarity_rules(rules):
    violation = {r.id for r in rules if r.tier2_polarity == "violation"}
    assert violation == {"P-COND-01", "P-COND-02"}, (
        f"expected P-COND-01 and P-COND-02 only, got {sorted(violation)}"
    )


def test_p_id_01_is_disclosure_polarity(rules):
    p_id_01 = next(r for r in rules if r.id == "P-ID-01")
    assert p_id_01.tier2_polarity == "disclosure"


def test_violation_rules_have_at_least_10_examples(rules):
    for r in rules:
        if r.tier2_polarity != "violation":
            continue
        assert len(r.tier2_examples) >= 10, (
            f"{r.id}: violation-polarity rule has only "
            f"{len(r.tier2_examples)} tier2_examples (need >= 10)"
        )


def test_examples_at_disclosure_polarity_are_documented(rules):
    """The semantic detector's example bank is defined as
    {r.id: r.tier2_examples for r in rules if r.tier2_polarity == 'violation'}.

    Any non-violation rule that carries tier2_examples MUST have polarity
    'disclosure' (not 'none'). 'none' means "no examples at all"; carrying
    examples at 'none' is a documentation drift — either the polarity is
    wrong or the examples should be deleted.

    This is the real rule, not a snapshot allowlist. The allowlist of
    specific rule IDs would be brittle (adding a new disclosure-polarity
    rule would trip it); the rule here is polarity-consistency.
    """
    for r in rules:
        if r.tier2_polarity != "violation" and r.tier2_examples:
            assert r.tier2_polarity == "disclosure", (
                f"{r.id} has {len(r.tier2_examples)} tier2_examples but "
                f"polarity {r.tier2_polarity!r} — must be 'disclosure' "
                f"(examples exist for evidence, not for bank scoring)"
            )


def test_none_polarity_rules_have_empty_examples(rules):
    """Conversely: if a rule has tier2_polarity == 'none', it must have no
    tier2_examples. Rules without examples have nothing to score against, and
    'none' as a label is only honest when the examples are truly absent.
    """
    for r in rules:
        if r.tier2_polarity == "none":
            assert not r.tier2_examples, (
                f"{r.id} has tier2_polarity='none' but "
                f"{len(r.tier2_examples)} tier2_examples — "
                f"set polarity='disclosure' or delete examples"
            )
