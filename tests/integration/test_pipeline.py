"""End-to-end: ingest -> tier1 -> aggregate on hand-built calls."""

import random

import pytest

from sentinel.datagen.template_types import (
    build_call,
    draw_slots,
    render_variants,
)
from sentinel.datagen.templates_golden import GOLDEN_SLOTS, GOLDEN_TEMPLATES
from sentinel.ingest import ingest
from sentinel.policy import load_rules
from sentinel.tier1 import registry
from sentinel.verdict import aggregate
from pathlib import Path


POLICY_PATH = Path(__file__).resolve().parents[2] / "policy" / "policy.yaml"


@pytest.fixture(scope="module")
def det():
    rules = load_rules(POLICY_PATH)
    params = {r.tier1: r.params for r in rules}
    fns = {n: registry.get(n) for n in registry.names()}
    return fns, params


_CLEAN_CAPABLE = tuple(t for t in GOLDEN_TEMPLATES if t.variants in ("both", "clean"))
_VIOLATING_CAPABLE = tuple(t for t in GOLDEN_TEMPLATES if t.variants in ("both", "violating"))


@pytest.mark.parametrize("tpl", _CLEAN_CAPABLE, ids=lambda t: t.template_id)
def test_each_template_clean_produces_pass_with_no_undeclared_fp(tpl, det):
    """Only runs on templates with a clean half."""
    if tpl.variants == "violating":
        pytest.skip("variants='violating': no clean half to test")
    fns, params = det
    for s in range(5):
        rng = random.Random(s)
        slots = draw_slots(rng, GOLDEN_SLOTS)
        call = build_call(tpl.clean_turns, slots=slots, rng=rng, template=tpl,
                          call_id=f"{tpl.template_id}_clean_{s}")
        ing = ingest(call.model_dump(mode="json"))
        findings = [f for name, fn in fns.items() for f in fn(ing.call, params[name])]
        v = aggregate(ing, findings)
        fired = {f.rule_id for f in v.findings}
        undeclared = fired - set(tpl.known_false_positives)
        assert not undeclared, (
            f"{tpl.template_id} clean seed={s}: undeclared findings {undeclared}"
        )


@pytest.mark.parametrize("tpl", _VIOLATING_CAPABLE, ids=lambda t: t.template_id)
def test_each_template_violating_fires_expected_rule(tpl, det):
    """Only runs on templates with a violating half."""
    if tpl.variants == "clean":
        pytest.skip("variants='clean': no violating half to test")
    fns, params = det
    for s in range(5):
        rng = random.Random(s)
        slots = draw_slots(rng, GOLDEN_SLOTS)
        call = build_call(tpl.violating_turns, slots=slots, rng=rng, template=tpl,
                          call_id=f"{tpl.template_id}_vio_{s}")
        ing = ingest(call.model_dump(mode="json"))
        findings = [f for name, fn in fns.items() for f in fn(ing.call, params[name])]
        v = aggregate(ing, findings)
        fired = {f.rule_id for f in v.findings}
        expected = set(tpl.expected_rules) - set(tpl.known_tier1_gaps)
        assert expected <= fired, (
            f"{tpl.template_id} violating seed={s}: expected {expected}, fired {fired}"
        )


def test_pipeline_is_deterministic_across_runs(det):
    """Same inputs, same outputs, byte-identical."""
    fns, params = det
    tpl = GOLDEN_TEMPLATES[0]
    for _ in range(2):
        rng = random.Random(0)
        slots = draw_slots(rng, GOLDEN_SLOTS)
        call = build_call(tpl.violating_turns, slots=slots, rng=rng, template=tpl,
                          call_id="c_det")
        ing = ingest(call.model_dump(mode="json"))
        findings = [f for name, fn in fns.items() for f in fn(ing.call, params[name])]
        v = aggregate(ing, findings)
        if _ == 0:
            first = (v.status, tuple(f.rule_id for f in v.findings),
                     tuple(f.evidence[0].turn_idx for f in v.findings if f.evidence))
        else:
            assert (v.status, tuple(f.rule_id for f in v.findings),
                    tuple(f.evidence[0].turn_idx for f in v.findings if f.evidence)) == first
