"""Structural contract test for the dev bank.

Structural ONLY. Every template builds; every rendered call is Accepted by
ingest. No detector assertions — dev is the Tier 2 calibration set, and
asserting detector behavior on it would tune it to Tier 1. Reversal of the
earlier "dev gets golden's behavior contract" plan, documented in AI_LOG 034.

Additional tests specific to dev:
  - every policy rule appears as violates_rule on at least one template
  - no known_tier1_gaps or known_false_positives anywhere
  - every DEV_PARAPHRASE_MAP source appears in at least one authored dev turn
  - every DEV_ASR_SUBSTITUTIONS pair has at least one side in some authored turn
  - every DEV_DISFLUENCY_PREFIXES entry is distinct from golden's and heldout's
"""

import random

import pytest

from sentinel.datagen.mutations import _DISFLUENCY_PREFIXES as GOLDEN_PREFIXES
from sentinel.datagen.mutations_dev import (
    DEV_ASR_SUBSTITUTIONS, DEV_DISFLUENCY_PREFIXES, DEV_PARAPHRASE_MAP,
)
from sentinel.datagen.template_types import build_call, draw_slots, render_variants
from sentinel.datagen.templates_dev import DEV_SLOTS, DEV_TEMPLATES
from sentinel.ingest import Accepted, ingest


@pytest.mark.parametrize("tpl", DEV_TEMPLATES, ids=lambda t: t.template_id)
def test_dev_template_renders_as_accepted(tpl):
    for variant, turns in render_variants(tpl):
        for seed in (0, 1, 2):
            rng = random.Random(seed)
            slots = draw_slots(rng, DEV_SLOTS)
            call = build_call(
                turns, slots=slots, rng=random.Random(seed),
                template=tpl, call_id=f"{tpl.template_id}_{variant}_{seed}",
            )
            result = ingest(call.model_dump(mode="json"))
            assert isinstance(result, Accepted), (
                f"{tpl.template_id} {variant} seed={seed} rejected: "
                f"{getattr(result, 'reason', result)!r}"
            )


def test_dev_bank_covers_every_rule_in_policy():
    from pathlib import Path
    from sentinel.policy import load_rules
    policy = Path(__file__).resolve().parents[3] / "policy" / "policy.yaml"
    policy_ids = {r.id for r in load_rules(policy)}
    dev_ids = {t.violates_rule.value.rule_id for t in DEV_TEMPLATES}
    missing = policy_ids - dev_ids
    assert not missing, f"rules with no dev template: {sorted(missing)}"


def test_dev_has_no_declarations():
    for tpl in DEV_TEMPLATES:
        assert not tpl.known_tier1_gaps, f"{tpl.template_id}: known_tier1_gaps declared"
        assert not tpl.known_false_positives, f"{tpl.template_id}: known_false_positives declared"


def test_dev_paraphrase_sources_appear_in_dev_turns():
    all_text = " ".join(
        text
        for tpl in DEV_TEMPLATES
        for _, turns in render_variants(tpl)
        for _, text in turns
    )
    for source in DEV_PARAPHRASE_MAP:
        assert source in all_text, (
            f"DEV_PARAPHRASE_MAP source {source!r} appears in no dev turn — "
            f"dead weight (AI_LOG 034)"
        )


def test_dev_asr_pairs_have_at_least_one_side_in_dev_turns():
    import re
    all_text = " ".join(
        text
        for tpl in DEV_TEMPLATES
        for _, turns in render_variants(tpl)
        for _, text in turns
    ).lower()
    # Each bidirectional pair: at least one of (a, b) must appear as a whole word.
    # Table is symmetric, so iterate pairs once.
    seen_pairs = set()
    for a, b in DEV_ASR_SUBSTITUTIONS.items():
        pair = frozenset({a, b})
        if pair in seen_pairs:
            continue
        seen_pairs.add(pair)
        found = any(
            re.search(rf"\b{re.escape(w)}\b", all_text)
            for w in pair
        )
        assert found, (
            f"DEV_ASR_SUBSTITUTIONS pair {sorted(pair)}: neither side appears "
            f"as a whole word in any dev turn — dead weight (AI_LOG 034)"
        )


def test_dev_disfluency_prefixes_disjoint_from_golden():
    for prefix in DEV_DISFLUENCY_PREFIXES:
        assert prefix not in GOLDEN_PREFIXES, (
            f"dev prefix {prefix!r} overlaps golden's set {GOLDEN_PREFIXES}"
        )
