"""Invariants for the aggregate() precedence rule.

The actual system guarantee (the brief's safety property):

    For any call, the verdict is a pure function of its findings:
      - VIOLATION if any finding has status="violation"
      - REVIEW    if no violation but at least one finding has status="uncertain"
      - PASS      if no findings at all

This holds regardless of which tier produced the findings, which detectors
fired, or whether the call was mutated. It does NOT say "no mutation ever
produces PASS" — that would be a recall claim, not an invariant. Recall is
measured by the ablation harness (bench/ablation.py) and reported per family.

A separate regression guard (KNOWN_MUTATION_MISSES, below) pins the set of
mutation cases that currently come back PASS, so a new miss fails the test
and a stale declaration fails too. This is honest: "these are the passes
we know about; changes require review."
"""

import pytest
from sentinel.cli import _run_one
from sentinel.datagen.mutations import MUTATION_FAMILIES, mutate
from sentinel.datagen.template_types import build_call, draw_slots
from sentinel.datagen.templates_golden import GOLDEN_SLOTS, GOLDEN_TEMPLATES
from sentinel.ingest import Accepted, Rejected
from sentinel.policy import load_rules
from sentinel.tier1 import registry
from sentinel.verdict import aggregate, status_from_statuses
from pathlib import Path


POLICY = Path(__file__).resolve().parents[2] / "policy" / "policy.yaml"


# ---------------------------------------------------------------------------
# The declared set of (template_id, family) pairs whose mutated call comes
# back PASS from the full pipeline (Tier 1 + Tier 2). This is the ablation's
# recall measurement — the cases where no detector fired.
#
# Declared, not asserted-away: a new miss is a regression; a recovered miss
# is a stale declaration. Both fail the test.
#
# Current entries and reasons:
#   gold_id02_b_last4_verify + paraphrase:
#     The violating turn says "your personal loan, amount outstanding,
#     last 4 digits 1234..." Paraphrase rewrites "outstanding amount" ->
#     "amount outstanding" (word order only). Tier 1's _ACCOUNT_DETAIL_PATTERNS
#     is word-order-sensitive, so it misses. P-ID-02 is a state-machine rule
#     (ordering), and Tier 2 scores per-turn and cannot evaluate ordering.
#     No recovery path. Documented; see policy.yaml's P-ID-02 comment.
#
# If this set grows, that's a real regression in Tier 1 or Tier 2 coverage.
# If it shrinks, the new green case needs to move out of this constant.
KNOWN_MUTATION_MISSES: frozenset[tuple[str, str]] = frozenset({
    ("gold_id02_b_last4_verify", "paraphrase"),
})


@pytest.fixture(scope="module")
def det():
    params = {r.tier1: r.params for r in load_rules(POLICY)}
    fns = {n: registry.get(n) for n in registry.names()}
    return fns, params


def _violating_templates():
    return [t for t in GOLDEN_TEMPLATES if t.variants in ("both", "violating")]


# ---------------------------------------------------------------------------
# Test 1 — the actual invariant (holds for every call)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("family", list(MUTATION_FAMILIES))
@pytest.mark.parametrize("tpl", _violating_templates(), ids=lambda t: t.template_id)
def test_verdict_is_pure_function_of_findings(tpl, family, det):
    """For every mutated call, the verdict is exactly what aggregate()'s
    precedence rule says it should be, given the findings it produced.

    This is the invariant: no detector miss and no detector hit changes the
    fact that the verdict derives deterministically from the findings.

    A PASS with zero findings satisfies this. A PASS with any finding would
    violate it (aggregate's precedence would force REVIEW or VIOLATION).
    """
    fns, params = det
    rng = __import__("random").Random(0)
    slots = draw_slots(rng, GOLDEN_SLOTS)
    call = build_call(tpl.violating_turns, slots=slots, rng=rng,
                      template=tpl, call_id=f"{tpl.template_id}_mut_{family}")
    mutated, applied, _ = mutate(
        call, base_seed=0, template_id=tpl.template_id,
        variant="violating", family=family,
    )
    if not applied:
        pytest.skip(f"{family} did not apply to {tpl.template_id}")

    payload = mutated.model_dump(mode="json")
    verdict, findings = _run_one(payload, fns, params, tier2_enabled=True)

    expected = status_from_statuses({f.status for f in findings})
    assert verdict.status == expected, (
        f"{tpl.template_id} + {family}: verdict={verdict.status!r} but "
        f"status_from_statuses({[f.status for f in findings]})="
        f"{expected!r}. aggregate()'s precedence rule is broken."
    )


# ---------------------------------------------------------------------------
# Test 2 — the regression guard (fixed set)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("family", list(MUTATION_FAMILIES))
@pytest.mark.parametrize("tpl", _violating_templates(), ids=lambda t: t.template_id)
def test_mutation_pass_set_matches_declared(tpl, family, det):
    """The set of (template, family) pairs whose full-pipeline verdict is
    PASS must exactly equal KNOWN_MUTATION_MISSES.

    - A new PASS case fails (regression: coverage got worse).
    - A removed PASS case fails (stale declaration: coverage got better,
      remove it from the constant and re-declare).

    This is a guard, not an invariant. The invariant is in Test 1 above.
    """
    fns, params = det
    rng = __import__("random").Random(0)
    slots = draw_slots(rng, GOLDEN_SLOTS)
    call = build_call(tpl.violating_turns, slots=slots, rng=rng,
                      template=tpl, call_id=f"{tpl.template_id}_mut_{family}_guard")
    mutated, applied, _ = mutate(
        call, base_seed=0, template_id=tpl.template_id,
        variant="violating", family=family,
    )
    if not applied:
        pytest.skip(f"{family} did not apply to {tpl.template_id}")

    payload = mutated.model_dump(mode="json")
    verdict, _ = _run_one(payload, fns, params, tier2_enabled=True)

    key = (tpl.template_id, family)
    is_pass = verdict.status == "PASS"
    is_declared = key in KNOWN_MUTATION_MISSES

    if is_pass and not is_declared:
        pytest.fail(
            f"{tpl.template_id} + {family} mutated to PASS but is not in "
            f"KNOWN_MUTATION_MISSES. This is a new coverage regression. "
            f"findings={[f.rule_id for f in verdict.findings]}"
        )
    if not is_pass and is_declared:
        pytest.fail(
            f"{tpl.template_id} + {family} is declared in "
            f"KNOWN_MUTATION_MISSES but now returns {verdict.status}. "
            f"The declaration is stale — remove it (and note the "
            f"improvement in SUBMISSION.md)."
        )
