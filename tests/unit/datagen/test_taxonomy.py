"""Taxonomy must match policy.yaml exactly. This is the join between the
hand-curated policy and the generated data."""

from pathlib import Path

import pytest

from sentinel.datagen.taxonomy import (
    ALL_RULE_IDS, RuleMeta, ViolationType, by_rule_id,
)
from sentinel.policy import load_rules


POLICY = Path(__file__).resolve().parents[3] / "policy" / "policy.yaml"


def test_twelve_violation_types():
    assert len(ViolationType) == 12


def test_rule_ids_match_policy():
    policy_ids = {r.id for r in load_rules(POLICY)}
    taxonomy_ids = set(ALL_RULE_IDS)
    assert taxonomy_ids == policy_ids, (
        f"taxonomy/policy mismatch: taxonomy-only={taxonomy_ids - policy_ids}, "
        f"policy-only={policy_ids - taxonomy_ids}"
    )


def test_severities_match_policy():
    policy_by_id = {r.id: r for r in load_rules(POLICY)}
    for v in ViolationType:
        meta = v.value
        assert meta.severity == policy_by_id[meta.rule_id].severity, (
            f"{meta.rule_id}: taxonomy={meta.severity!r}, "
            f"policy={policy_by_id[meta.rule_id].severity!r}"
        )


def test_detectors_match_policy():
    policy_by_id = {r.id: r for r in load_rules(POLICY)}
    for v in ViolationType:
        meta = v.value
        assert meta.tier1_detector == policy_by_id[meta.rule_id].tier1, (
            f"{meta.rule_id}: taxonomy={meta.tier1_detector!r}, "
            f"policy={policy_by_id[meta.rule_id].tier1!r}"
        )


def test_only_asr_rule_is_uncertain():
    uncertain = [v.value.rule_id for v in ViolationType if v.value.emits_status == "uncertain"]
    assert uncertain == ["P-ASR-01"], f"unexpected uncertain rules: {uncertain}"


def test_by_rule_id_round_trips():
    for v in ViolationType:
        meta = by_rule_id(v.value.rule_id)
        assert meta == v.value


def test_by_rule_id_unknown_raises():
    with pytest.raises(KeyError, match="no ViolationType"):
        by_rule_id("P-NONEXISTENT")
