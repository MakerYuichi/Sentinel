"""Tier 2 semantic example bank, loaded from policy.yaml.

The policy file is the single source of truth. Only rules with
`tier2_polarity: violation` enter the semantic bank — their tier2_examples
describe behavior the detector flags. Rules at `disclosure` polarity have
examples that describe *compliant* behavior, so scoring against them would
invert the signal (high similarity = good, not bad). Rules at `none` have
no examples and are silently excluded.

This module exists rather than importing `load_rules` directly at every
call site because the bank's shape (dict rule_id -> tuple) is used by the
detector as a stable interface, and the polarity filter is a correctness
invariant, not a convenience. A test in tests/unit/tier2/test_example_bank.py
asserts the filter.
"""

from __future__ import annotations

from pathlib import Path

from sentinel.policy import load_rules


POLICY_PATH = Path(__file__).resolve().parents[3] / "policy" / "policy.yaml"


def load_example_bank(policy_path: Path = POLICY_PATH) -> dict[str, tuple[str, ...]]:
    """Return {rule_id: tier2_examples} for every `violation`-polarity rule.

    Rules at `disclosure` or `none` polarity are excluded. The returned bank
    is the *only* set of examples the semantic detector scores against.
    """
    rules = load_rules(policy_path)
    return {
        rule.id: rule.tier2_examples
        for rule in rules
        if rule.tier2_polarity == "violation" and rule.tier2_examples
    }


# Load once at import time. The policy file is static per deploy; if it
# changes, the process restarts.
EXAMPLE_BANK: dict[str, tuple[str, ...]] = load_example_bank()
