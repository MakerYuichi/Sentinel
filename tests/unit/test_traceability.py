from pathlib import Path

import pytest

from sentinel.policy import load_rules
from sentinel.traceability import rules_without_tests

ROOT = Path(__file__).resolve().parents[2]
POLICY = ROOT / "policy" / "policy.yaml"
TESTS = ROOT / "tests"


def test_load_rules_returns_policy_rules():
    rules = load_rules(POLICY)
    assert len(rules) >= 10
    assert all(r.id.startswith("P-") for r in rules)


def test_traceability_stub_runs():
    missing = rules_without_tests(POLICY, TESTS)
    assert isinstance(missing, list)
