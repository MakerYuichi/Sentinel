from pathlib import Path
import yaml
import pytest

POLICY = Path(__file__).resolve().parents[2] / "policy" / "policy.yaml"

VALID_SEVERITIES = {"critical", "high", "medium", "low"}


@pytest.fixture(scope="module")
def rules():
    return yaml.safe_load(POLICY.read_text())["rules"]


def test_policy_parses(rules):
    assert isinstance(rules, list) and rules


def test_unique_rule_ids(rules):
    ids = [r["id"] for r in rules]
    assert len(ids) == len(set(ids)), f"duplicate ids: {ids}"


def test_every_rule_has_required_fields(rules):
    required = {"id", "title", "severity", "tier1", "tier2_examples", "source"}
    for r in rules:
        missing = required - set(r)
        assert not missing, f"{r.get('id')} missing {missing}"


def test_severities_valid(rules):
    for r in rules:
        assert r["severity"] in VALID_SEVERITIES, r["id"]


def test_every_rule_names_a_detector(rules):
    for r in rules:
        assert isinstance(r["tier1"], str) and "." in r["tier1"], r["id"]


def test_no_unverified_sources(rules):
    """The brief: verify regulatory citations before citing them."""
    for r in rules:
        assert "[VERIFY]" not in r["source"], (
            f"{r['id']} has an unverified source — verify the citation before commit"
        )
