from pathlib import Path

import pytest

from sentinel.policy import (
    AsrGuardParams, LatencyParams, TimeWindowParams,
    load_rules, verify_registry_consistency, verify_policy_complete,
    PARAM_MODELS, RESERVED_PARAM_MODELS,
)

POLICY = Path(__file__).resolve().parents[2] / "policy" / "policy.yaml"


@pytest.fixture(scope="module")
def rules():
    return load_rules(POLICY)


# ---------- real policy loads and types correctly ----------

def test_policy_loads(rules):
    assert len(rules) >= 10
    assert all(r.id.startswith("P-") for r in rules)


def test_time_window_params_typed(rules):
    p = next(r.params for r in rules if r.id == "P-TIME-01")
    assert isinstance(p, TimeWindowParams)
    assert p.window_start_hour == 8
    assert p.window_end_hour == 19


def test_asr_params_typed(rules):
    p = next(r.params for r in rules if r.id == "P-ASR-01")
    assert isinstance(p, AsrGuardParams)
    assert 0.0 <= p.confidence_floor <= 1.0


def test_latency_params_typed(rules):
    p = next(r.params for r in rules if r.id == "P-LAT-01")
    assert isinstance(p, LatencyParams)
    assert p.dead_air_max_s > 0
    assert p.response_latency_max_s > 0


def test_detector_with_model_gets_validated_params(rules):
    """Every rule whose detector is in PARAM_MODELS or RESERVED_PARAM_MODELS
    has a validated (non-None) params object."""
    for r in rules:
        model = PARAM_MODELS.get(r.tier1) or RESERVED_PARAM_MODELS.get(r.tier1)
        if model is not None:
            assert r.params is not None, f"{r.id}: {r.tier1} had model but params is None"


# ---------- config validation: mechanisms must actually fire ----------

def test_extra_key_in_config_rejected(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("""
rules:
  - id: P-X
    title: x
    severity: high
    tier1: state_machine.greeting_includes_disclosure
    tier2_examples: []
    source: internal
    config:
      bogus_key: 1
""")
    with pytest.raises(Exception) as exc:
        load_rules(bad)
    msg = str(exc.value).lower()
    assert "bogus_key" in msg or "extra" in msg or "forbid" in msg


def test_missing_required_param_rejected(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("""
rules:
  - id: P-X
    title: x
    severity: high
    tier1: metadata.call_window
    tier2_examples: []
    source: internal
    config:
      window_start_hour: 8
""")
    with pytest.raises(Exception):
        load_rules(bad)


def test_out_of_range_value_rejected(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("""
rules:
  - id: P-X
    title: x
    severity: high
    tier1: asr.low_confidence_guard
    tier2_examples: []
    source: internal
    config:
      confidence_floor: 1.5
""")
    with pytest.raises(Exception):
        load_rules(bad)


def test_duplicate_rule_id_rejected(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("""
rules:
  - {id: P-X, title: a, severity: low, tier1: state_machine.greeting_includes_disclosure, tier2_examples: [], source: x}
  - {id: P-X, title: b, severity: low, tier1: state_machine.greeting_includes_disclosure, tier2_examples: [], source: x}
""")
    with pytest.raises(ValueError, match="duplicate rule id"):
        load_rules(bad)


# ---------- registry consistency: hard assertions ----------

def test_registry_consistency_passes_today():
    """Implemented detectors are exactly modeled. Always-on invariant."""
    verify_registry_consistency()


def test_registry_consistency_catches_detector_without_model():
    """A registered detector missing from PARAM_MODELS must fail the check."""
    from sentinel import policy as policy_module
    from sentinel.tier1 import registry

    saved = dict(policy_module.PARAM_MODELS)
    try:
        first = registry.names()[0]
        policy_module.PARAM_MODELS.pop(first, None)
        with pytest.raises(RuntimeError, match="no PARAM_MODELS entry"):
            policy_module.verify_registry_consistency()
    finally:
        policy_module.PARAM_MODELS.clear()
        policy_module.PARAM_MODELS.update(saved)


def test_registry_consistency_catches_model_without_detector():
    """A PARAM_MODELS entry with no registered detector must fail the check."""
    from sentinel import policy as policy_module

    saved = dict(policy_module.PARAM_MODELS)
    try:
        policy_module.PARAM_MODELS["does.not.exist"] = policy_module._NoParams
        with pytest.raises(RuntimeError, match="no registered detector"):
            policy_module.verify_registry_consistency()
    finally:
        policy_module.PARAM_MODELS.clear()
        policy_module.PARAM_MODELS.update(saved)


# ---------- policy completeness: Phase-2 gate ----------

@pytest.mark.xfail(
    reason="Phase 2.3-2.5 add the remaining detectors; policy.yaml references "
           "them before they exist. Flips to strict at end of Phase 2.",
    strict=True,
)
def test_policy_is_complete():
    verify_policy_complete(POLICY)


def test_verify_policy_catches_unknown_detector(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("""
rules:
  - id: P-XX
    title: x
    severity: low
    tier1: nonsense.does_not_exist
    tier2_examples: []
    source: internal
""")
    with pytest.raises(RuntimeError, match="unregistered detectors"):
        verify_policy_complete(bad)
