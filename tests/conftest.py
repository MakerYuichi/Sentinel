"""pytest configuration.

Registers the `rule` marker used by Tier-1 detector tests so 2.6's
AST-scan gate can find them. The marker must be registered here (not only in
pyproject.toml) to enforce arg validation at collection time.

Marker contract:
    @pytest.mark.rule("P-ID-01", case="pass")
    @pytest.mark.rule("P-ID-01", case="fail")

- rule_id: a string matching a rule in policy/policy.yaml
- case:    "pass" (violation absent) or "fail" (violation present)

Enforcing both keywords means a typo like case="fial" fails at collection,
not silently at 2.6.
"""

from __future__ import annotations
import pytest

VALID_CASES = {"pass", "fail"}

def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "rule(rule_id, case): Tier-1 detector coverage marker. "
        "case ∈ {pass, fail}; both required per rule at end of Phase 2.",
    )

def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Validate that every `rule` marker has a well-formed rule_id + case."""
    for item in items:
        for mark in item.iter_markers(name="rule"):
            args = mark.args
            kwargs = mark.kwargs
            if len(args) != 1 or not isinstance(args[0], str) or not args[0]:
                raise pytest.UsageError(
                    f"{item.nodeid}: @pytest.mark.rule(...) must take a single "
                    f"positional rule_id (got args={args})"
                )
            case = kwargs.get("case")
            if case not in VALID_CASES:
                raise pytest.UsageError(
                    f"{item.nodeid}: @pytest.mark.rule case={case!r} not in {sorted(VALID_CASES)}"
                )
            if set(kwargs) - {"case"}:
                raise pytest.UsageError(
                    f"{item.nodeid}: @pytest.mark.rule only accepts case=; "
                    f"got extra kwargs {sorted(set(kwargs) - {'case'})}"
                )

# ---------------------------------------------------------------------------
# Shared fixtures for detector-driven tests (added Commit 4 of Phase 3.1)
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def detector_params():
    from pathlib import Path
    from sentinel.policy import load_rules
    policy = Path(__file__).resolve().parents[1] / "policy" / "policy.yaml"
    return {r.tier1: r.params for r in load_rules(policy)}


@pytest.fixture(scope="module")
def detector_fns():
    import sentinel.tier1  # noqa: F401 — populate registry
    from sentinel.tier1 import registry
    return {name: registry.get(name) for name in registry.names()}
