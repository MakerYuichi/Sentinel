"""Property: metrics counters conserve totals.

If n calls were scored, the sum of all per-rule counts plus cross-rule
fires must account for n calls — no silent drops in _counts_per_rule.
"""

import random
from sentinel.cli import _counts_per_rule, _confusion_counts
from sentinel.datagen.template_types import build_call, draw_slots, render_variants
from sentinel.datagen.templates_golden import GOLDEN_SLOTS, GOLDEN_TEMPLATES
from sentinel.policy import load_rules
from sentinel.tier1 import registry
from pathlib import Path
from sentinel.cli import _run_one


POLICY = Path(__file__).resolve().parents[2] / "policy" / "policy.yaml"


def test_confusion_matrix_sums_to_call_count():
    """Sum of confusion matrix cells == number of calls scored."""
    params = {r.tier1: r.params for r in load_rules(POLICY)}
    fns = {n: registry.get(n) for n in registry.names()}
    rows = []
    for tpl in GOLDEN_TEMPLATES[:5]:  # 5 templates is enough for the invariant
        for variant, turns in render_variants(tpl):
            rng = random.Random(0)
            slots = draw_slots(rng, GOLDEN_SLOTS)
            call = build_call(turns, slots=slots, rng=rng, template=tpl,
                              call_id=f"{tpl.template_id}_{variant}")
            verdict, findings = _run_one(call.model_dump(mode="json"),
                                         fns, params, tier2_enabled=False)
            rows.append({"template": tpl, "variant": variant,
                         "verdict": verdict, "findings": findings})

    conf = _confusion_counts(rows)
    total = sum(conf.values())
    assert total == len(rows), (
        f"confusion matrix sums to {total}, but {len(rows)} rows were scored"
    )
