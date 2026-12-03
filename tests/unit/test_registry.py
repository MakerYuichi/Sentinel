import pytest

from sentinel.tier1 import registry


def test_registry_has_all_state_machine_detectors():
    names = set(registry.names())
    for name in [
        "state_machine.greeting_includes_disclosure",
        "state_machine.verify_before_disclose",
        "state_machine.disclose_terms_before_commit",
        "state_machine.escalation_on_request_or_distress",
        "state_machine.closing_present",
    ]:
        assert name in names, f"missing detector: {name}"


def test_get_returns_callable():
    fn = registry.get("state_machine.greeting_includes_disclosure")
    assert callable(fn)


def test_get_unknown_raises_with_helpful_message():
    with pytest.raises(KeyError) as exc:
        registry.get("does.not.exist")
    msg = str(exc.value)
    assert "unknown detector" in msg
    assert "registered:" in msg


def test_duplicate_registration_raises():
    with pytest.raises(ValueError):
        @registry.detector("state_machine.greeting_includes_disclosure")
        def dup(call, params):
            return []
