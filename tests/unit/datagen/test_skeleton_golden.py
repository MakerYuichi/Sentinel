"""The golden clean skeleton, on its own, must pass every Tier 1 detector."""

import random

import pytest

from sentinel.datagen.template_types import build_call, draw_slots
from sentinel.datagen.templates_golden import (
    GOLDEN_SLOTS, GOLDEN_TEMPLATES, clean_skeleton_golden,
)
from sentinel.tier1 import registry
from sentinel.policy import PARAM_MODELS


# Map detector -> param instance by loading the real policy.
# Simpler: use the identity template (gold_id01_a) whose clean_turns == skeleton
IDENTITY_TPL = next(t for t in GOLDEN_TEMPLATES if t.template_id == "gold_id01_a")


def _load_policy_params():
    from pathlib import Path
    from sentinel.policy import load_rules
    POLICY = Path(__file__).resolve().parents[3] / "policy" / "policy.yaml"
    return {r.tier1: r.params for r in load_rules(POLICY)}


@pytest.mark.parametrize("seed", [0, 1, 7, 42])
def test_skeleton_passes_all_tier1_detectors(seed):
    params_by_detector = _load_policy_params()
    rng = random.Random(seed)
    slots = draw_slots(rng, GOLDEN_SLOTS)
    call = build_call(
        IDENTITY_TPL.clean_turns, slots=slots, rng=rng, template=IDENTITY_TPL,
        call_id=f"c_skeleton_{seed}",
    )

    unexpected = []
    for name in registry.names():
        detector = registry.get(name)
        params = params_by_detector[name]
        findings = detector(call, params)
        if findings:
            unexpected.append((name, [f.rule_id for f in findings]))

    assert not unexpected, f"skeleton produced findings on Tier 1: {unexpected}"
