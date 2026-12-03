"""Rule-to-test traceability.

Every rule in policy.yaml must map to at least one test in tests/. This module
is the stub used by the meta-test; Phase 2 onwards extends the rule-to-test
mapping as detectors are written.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    severity: str
    tier1: str


def load_rules(policy_path: Path) -> list[Rule]:
    raw = yaml.safe_load(policy_path.read_text())["rules"]
    return [Rule(id=r["id"], title=r["title"], severity=r["severity"], tier1=r["tier1"])
            for r in raw]


def rules_without_tests(policy_path: Path, tests_dir: Path) -> list[str]:
    """Return rule IDs that no test file mentions. Phase 2 fills tests; the stub
    returns every rule as untested until a test file references its ID."""
    rules = load_rules(policy_path)
    corpus = "\n".join(p.read_text(errors="ignore") for p in tests_dir.rglob("*.py"))
    return [r.id for r in rules if r.id not in corpus]
