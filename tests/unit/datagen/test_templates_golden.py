"""Contract test for the golden bank.

For every golden template:
  - rendered clean (20 seeds) either passes every detector, OR fires exactly
    the declared known_false_positives
  - rendered violating (20 seeds) fires every rule in expected_rules -
    known_tier1_gaps, AND does not fire every rule in known_tier1_gaps
  - no rule fires that isn't in expected_rules (plus declared false positives
    on the clean side)
"""

import random
from pathlib import Path

import pytest

from sentinel.datagen.template_types import build_call, draw_slots
from sentinel.datagen.templates_golden import GOLDEN_SLOTS, GOLDEN_TEMPLATES
from sentinel.policy import load_rules
from sentinel.tier1 import registry


POLICY = Path(__file__).resolve().parents[3] / "policy" / "policy.yaml"


@pytest.fixture(scope="module")
def detector_params():
    return {r.tier1: r.params for r in load_rules(POLICY)}


@pytest.fixture(scope="module")
def detector_fns():
    return {name: registry.get(name) for name in registry.names()}


def _findings_for(call, detector_fns, detector_params):
    """Return {detector_name: [rule_ids]} for all firing detectors."""
    out = {}
    for name, fn in detector_fns.items():
        fs = fn(call, detector_params[name])
        if fs:
            out[name] = [f.rule_id for f in fs]
    return out


@pytest.mark.parametrize("tpl", GOLDEN_TEMPLATES, ids=lambda t: t.template_id)
def test_golden_clean_contract(tpl, detector_fns, detector_params):
    for seed in range(20):
        rng = random.Random(seed)
        slots = draw_slots(rng, GOLDEN_SLOTS)
        call = build_call(
            tpl.clean_turns, slots=slots, rng=rng, template=tpl,
            call_id=f"{tpl.template_id}_clean_{seed}",
        )
        fired = _findings_for(call, detector_fns, detector_params)
        fired_rules = {rid for ids in fired.values() for rid in ids}
        # Every fired rule must be declared as a false positive for this template.
        unexpected = fired_rules - set(tpl.known_false_positives)
        assert not unexpected, (
            f"{tpl.template_id} clean seed={seed}: unexpected findings {unexpected} "
            f"(raw: {fired})"
        )
        # Every declared false positive must actually fire.
        missing_fp = set(tpl.known_false_positives) - fired_rules
        assert not missing_fp, (
            f"{tpl.template_id} clean seed={seed}: declared false positives "
            f"{missing_fp} did not fire"
        )


@pytest.mark.parametrize("tpl", GOLDEN_TEMPLATES, ids=lambda t: t.template_id)
def test_golden_violating_contract(tpl, detector_fns, detector_params):
    should_fire = set(tpl.expected_rules) - set(tpl.known_tier1_gaps)
    should_miss = set(tpl.known_tier1_gaps)

    for seed in range(20):
        rng = random.Random(seed)
        slots = draw_slots(rng, GOLDEN_SLOTS)
        call = build_call(
            tpl.violating_turns, slots=slots, rng=rng, template=tpl,
            call_id=f"{tpl.template_id}_vio_{seed}",
        )
        fired = _findings_for(call, detector_fns, detector_params)
        fired_rules = {rid for ids in fired.values() for rid in ids}

        # Rules that should fire, must fire
        missed = should_fire - fired_rules
        assert not missed, (
            f"{tpl.template_id} violating seed={seed}: expected {missed} to fire; "
            f"fired={fired_rules}"
        )
        # Rules declared as tier1 gaps must NOT fire (the gap is real)
        started_firing = should_miss & fired_rules
        assert not started_firing, (
            f"{tpl.template_id} violating seed={seed}: declared gap "
            f"{started_firing} now fires — remove it from known_tier1_gaps"
        )
        # No other rule fires
        unexpected = fired_rules - set(tpl.expected_rules)
        assert not unexpected, (
            f"{tpl.template_id} violating seed={seed}: unexpected {unexpected} "
            f"(raw: {fired})"
        )
    