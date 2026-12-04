"""Structural contract test for the heldout bank.

Structural ONLY. This file asserts that every heldout template is
well-formed and renders through ingest as Accepted. It makes NO assertion
about whether any Tier 1 detector fires or stays silent.

Per the design decision: Tier 1's behavior on heldout is MEASURED once by
the metrics harness, not asserted here. If a violating template misses, that
is a finding about Tier 1 brittleness, recorded in the metrics table — not
a test failure. `known_tier1_gaps` is deliberately absent from heldout.

Why: asserting detector behavior on heldout turns heldout into a regression
fixture locked to Tier 1's current output. A legitimate Tier 1 fix would then
fail the test, pushing you to avoid fixing things. See AI_LOG 031 and the
"structural-only" decision recorded in data/README.md.
"""

import random

import pytest

from sentinel.datagen.template_types import (
    build_call, draw_slots, render_variants,
)
from sentinel.datagen.templates_heldout import HELDOUT_SLOTS, HELDOUT_TEMPLATES
from sentinel.ingest import Accepted, ingest


@pytest.mark.parametrize(
    "tpl", HELDOUT_TEMPLATES, ids=lambda t: t.template_id,
)
def test_heldout_template_renders_as_accepted(tpl):
    """Every authored half renders to a valid Call that ingest accepts.

    Runs multiple seeds to exercise slot variation (different name/amount/
    product per draw). No detector is called.
    """
    pairs = render_variants(tpl)
    assert pairs, f"{tpl.template_id}: render_variants returned no halves"

    for variant, turns in pairs:
        for seed in (0, 1, 7):
            rng = random.Random(seed)
            slots = draw_slots(rng, HELDOUT_SLOTS)
            call = build_call(
                turns,
                slots=slots,
                rng=random.Random(seed),
                template=tpl,
                call_id=f"{tpl.template_id}_{variant}_{seed}",
            )
            result = ingest(call.model_dump(mode="json"))
            assert isinstance(result, Accepted), (
                f"{tpl.template_id} {variant} seed={seed}: ingest rejected — "
                f"{getattr(result, 'reason', result)!r}"
            )


@pytest.mark.parametrize(
    "tpl", HELDOUT_TEMPLATES, ids=lambda t: t.template_id,
)
def test_heldout_template_turn_counts_match_authored_halves(tpl):
    """build_call renders exactly the turns the template authors, no more."""
    for variant, turns in render_variants(tpl):
        rng = random.Random(0)
        slots = draw_slots(rng, HELDOUT_SLOTS)
        call = build_call(
            turns,
            slots=slots,
            rng=random.Random(0),
            template=tpl,
            call_id=f"{tpl.template_id}_{variant}_0",
        )
        assert len(call.turns) == len(turns), (
            f"{tpl.template_id} {variant}: rendered {len(call.turns)} turns, "
            f"authored {len(turns)}"
        )
        # idx must be sequential from 0
        assert [t.idx for t in call.turns] == list(range(len(turns)))


def test_heldout_bank_covers_every_rule_in_policy():
    """Every rule in policy.yaml must appear as violates_rule on at least
    one heldout template. This is a coverage invariant, not a detector
    assertion: it says the bank *addresses* every rule, not that Tier 1
    catches every instance."""
    from pathlib import Path
    from sentinel.policy import load_rules

    policy = Path(__file__).resolve().parents[3] / "policy" / "policy.yaml"
    policy_rule_ids = {r.id for r in load_rules(policy)}
    heldout_rule_ids = {t.violates_rule.value.rule_id for t in HELDOUT_TEMPLATES}
    missing = policy_rule_ids - heldout_rule_ids
    assert not missing, (
        f"rules in policy with no heldout template: {sorted(missing)}"
    )


def test_heldout_no_known_tier1_gaps_declared():
    """Heldout must not declare known_tier1_gaps. If Tier 1 misses, that's
    a measurement, not a declaration. Declaring a gap would turn heldout
    into a regression fixture locked to Tier 1's current output."""
    for tpl in HELDOUT_TEMPLATES:
        assert not tpl.known_tier1_gaps, (
            f"{tpl.template_id}: heldout must not declare known_tier1_gaps "
            f"(got {tpl.known_tier1_gaps!r}). Tier 1 misses are recorded in "
            f"the metrics table, not declared here."
        )
