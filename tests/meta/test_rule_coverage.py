"""AST-scan coverage gate.

Reads policy.yaml, then scans every test file's SOURCE for `@pytest.mark.rule`
decorators. Every rule must have both a `case="pass"` and a `case="fail"`
marker.

Why AST and not pytest collection: if a test file is deselected (via -k,
--deselect, or running the file alone), pytest's collection would miss it and
this gate would falsely report missing markers. AST-scanning the source is
collection-independent.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest

from sentinel.policy import load_rules


ROOT = Path(__file__).resolve().parents[2]
POLICY = ROOT / "policy" / "policy.yaml"
TESTS = ROOT / "tests"


def _iter_rule_markers(node: ast.AST) -> list[tuple[str, str]]:
    """For a FunctionDef/AsyncFunctionDef, return [(rule_id, case), ...] found
    in its decorator_list. Decorators are Call nodes whose `func` is an
    Attribute `pytest.mark.rule`."""
    out: list[tuple[str, str]] = []
    for dec in getattr(node, "decorator_list", []):
        if not isinstance(dec, ast.Call):
            continue
        func = dec.func
        if not (isinstance(func, ast.Attribute) and func.attr == "rule"):
            continue
        # First positional arg is the rule_id
        if not dec.args:
            continue
        arg0 = dec.args[0]
        if not (isinstance(arg0, ast.Constant) and isinstance(arg0.value, str)):
            continue
        rule_id = arg0.value
        # case= keyword (required by our conftest validation, but be defensive)
        case = None
        for kw in dec.keywords:
            if kw.arg == "case" and isinstance(kw.value, ast.Constant):
                case = kw.value.value
                break
        if case is not None:
            out.append((rule_id, case))
    return out


def _scan_tests(tests_dir: Path) -> dict[str, set[str]]:
    """Return {rule_id: {case, ...}} across all test source files."""
    coverage: dict[str, set[str]] = {}
    for path in tests_dir.rglob("test_*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for rule_id, case in _iter_rule_markers(node):
                coverage.setdefault(rule_id, set()).add(case)
    return coverage


def test_every_rule_has_pass_and_fail_marker():
    """Every rule in policy.yaml has at least one case="pass" and one case="fail"."""
    rules = load_rules(POLICY)
    coverage = _scan_tests(TESTS)

    missing: list[tuple[str, set[str]]] = []
    for r in rules:
        cases = coverage.get(r.id, set())
        if {"pass", "fail"} - cases:
            missing.append((r.id, cases))

    assert not missing, (
        f"rules missing pass or fail marker: {missing}. "
        f"Add @pytest.mark.rule('<rule-id>', case='pass'|'fail') to a test."
    )


def test_no_marker_for_unknown_rule():
    """No test may reference a rule_id that doesn't exist in policy.yaml."""
    rules = {r.id for r in load_rules(POLICY)}
    coverage = _scan_tests(TESTS)
    orphans = set(coverage) - rules
    assert not orphans, f"tests reference unknown rule ids: {sorted(orphans)}"
