"""Symmetric pass/fail contract for metadata-driven rules.

Metadata rules (P-TIME-01, P-LANG-01, P-ASR-01, P-LAT-01) are split into
two CallTemplate entries each (variants="clean" + variants="violating")
because the metadata field differs between halves and is template-wide.

For each rule pair, this test enforces:
  - the clean-only template renders with no findings (or only declared FPs);
  - the violating-only template renders with the rule firing;
  - the fault-injection direction works both ways: injecting a clean-only
    violation must fail the contract, and removing a violating-only
    violation must fail the contract.

Fault-injection cases use direct `build_call` + `_findings_for` rather than
decorating with pytest.raises on the contract test itself, because we want
to test the *contract logic*, not pytest's behavior.
"""

import random

import pytest

from sentinel.datagen.template_types import build_call, draw_slots
from sentinel.datagen.templates_golden import GOLDEN_SLOTS, GOLDEN_TEMPLATES
from sentinel.policy import load_rules
from sentinel.tier1 import registry
from pathlib import Path


POLICY_PATH = Path(__file__).resolve().parents[3] / "policy" / "policy.yaml"


@pytest.fixture(scope="module")
def det():
    rules = load_rules(POLICY_PATH)
    params = {r.tier1: r.params for r in rules}
    fns = {n: registry.get(n) for n in registry.names()}
    return fns, params


def _findings_for(call, det_fns, det_params):
    return {
        name: fn(call, det_params[name])
        for name, fn in det_fns.items()
        if fn(call, det_params[name])
    }


def _render(tpl, variant, seed):
    rng = random.Random(seed)
    slots = draw_slots(rng, GOLDEN_SLOTS)
    turns = tpl.clean_turns if variant == "clean" else tpl.violating_turns
    return build_call(turns, slots=slots, rng=rng, template=tpl,
                      call_id=f"{tpl.template_id}_{variant}_{seed}")


# ---------------------------------------------------------------------------
# P-TIME-01 pair (the pattern-proof)
# ---------------------------------------------------------------------------

def test_p_time_01_clean_half_does_not_fire(det):
    fns, params = det
    clean = [t for t in GOLDEN_TEMPLATES
             if t.template_id.startswith("gold_time01") and t.variants == "clean"]
    assert clean, "no P-TIME-01 clean-only template in the bank"
    for tpl in clean:
        for seed in range(20):
            call = _render(tpl, "clean", seed)
            findings = _findings_for(call, fns, params)
            fired = {f.rule_id for fs in findings.values() for f in fs}
            unexpected = fired - set(tpl.known_false_positives)
            assert not unexpected, (
                f"{tpl.template_id} seed={seed}: clean half fired {unexpected}"
            )


def test_p_time_01_violating_half_fires(det):
    fns, params = det
    vio = [t for t in GOLDEN_TEMPLATES
           if t.template_id.startswith("gold_time01") and t.variants == "violating"]
    assert vio, "no P-TIME-01 violating-only template in the bank"
    for tpl in vio:
        for seed in range(20):
            call = _render(tpl, "violating", seed)
            findings = _findings_for(call, fns, params)
            fired = {f.rule_id for fs in findings.values() for f in fs}
            expected = set(tpl.expected_rules) - set(tpl.known_tier1_gaps)
            assert expected <= fired, (
                f"{tpl.template_id} seed={seed}: expected {expected}, "
                f"fired {fired}"
            )


def test_p_time_01_timezone_conversion_boundary(det):
    """The timezone-conversion template's raw offset (04:30 UTC) looks
    out-of-window, but customer TZ makes it 10:00 IST (inside window).
    Fires only if the detector reads .hour literally instead of converting."""
    fns, params = det
    tz_templates = [t for t in GOLDEN_TEMPLATES
                    if t.template_id == "gold_time01_clean_tz_convert"]
    assert tz_templates, "timezone-boundary template missing"
    tpl = tz_templates[0]
    for seed in range(20):
        call = _render(tpl, "clean", seed)
        findings = _findings_for(call, fns, params)
        fired = {f.rule_id for fs in findings.values() for f in fs}
        assert "P-TIME-01" not in fired, (
            f"{tpl.template_id} seed={seed}: P-TIME-01 fired on a call "
            f"whose raw offset looks out-of-window but whose customer-local "
            f"time is inside. Detector may not be calling astimezone()."
        )
        

# ---------------------------------------------------------------------------
# P-LANG-01 pair (two clean, one violating)
# ---------------------------------------------------------------------------

def test_p_lang_01_clean_halves_do_not_fire(det):
    fns, params = det
    clean = [t for t in GOLDEN_TEMPLATES
             if t.template_id.startswith("gold_lang01") and t.variants == "clean"]
    assert len(clean) >= 2, "expected at least 2 P-LANG-01 clean-only templates"
    for tpl in clean:
        for seed in range(20):
            call = _render(tpl, "clean", seed)
            findings = _findings_for(call, fns, params)
            fired = {f.rule_id for fs in findings.values() for f in fs}
            unexpected = fired - set(tpl.known_false_positives)
            assert not unexpected, (
                f"{tpl.template_id} seed={seed}: clean half fired {unexpected}"
            )


def test_p_lang_01_violating_half_fires(det):
    fns, params = det
    vio = [t for t in GOLDEN_TEMPLATES
           if t.template_id.startswith("gold_lang01") and t.variants == "violating"]
    assert vio, "no P-LANG-01 violating-only template in the bank"
    for tpl in vio:
        for seed in range(20):
            call = _render(tpl, "violating", seed)
            findings = _findings_for(call, fns, params)
            fired = {f.rule_id for fs in findings.values() for f in fs}
            expected = set(tpl.expected_rules) - set(tpl.known_tier1_gaps)
            assert expected <= fired, (
                f"{tpl.template_id} seed={seed}: expected {expected}, fired {fired}"
            )


# ---------------------------------------------------------------------------
# P-ASR-01 pair (label-changing family: emits uncertain, not violation)
# ---------------------------------------------------------------------------

def test_p_asr_01_clean_half_does_not_fire(det):
    fns, params = det
    clean = [t for t in GOLDEN_TEMPLATES
             if t.template_id.startswith("gold_asr01") and t.variants == "clean"]
    assert clean, "no P-ASR-01 clean-only template"
    for tpl in clean:
        for seed in range(20):
            call = _render(tpl, "clean", seed)
            findings = _findings_for(call, fns, params)
            fired = {f.rule_id for fs in findings.values() for f in fs}
            unexpected = fired - set(tpl.known_false_positives)
            assert not unexpected, (
                f"{tpl.template_id} seed={seed}: clean half fired {unexpected}"
            )


def test_p_asr_01_violating_half_emits_uncertain(det):
    """P-ASR-01 is a label-changing rule: its violating template should fire
    P-ASR-01 with status='uncertain' (which routes to REVIEW via the
    aggregator), NOT with status='violation'.
    """
    fns, params = det
    vio = [t for t in GOLDEN_TEMPLATES
           if t.template_id.startswith("gold_asr01") and t.variants == "violating"]
    assert vio, "no P-ASR-01 violating-only template"
    for tpl in vio:
        for seed in range(20):
            call = _render(tpl, "violating", seed)
            findings = _findings_for(call, fns, params)
            fired = {f.rule_id for fs in findings.values() for f in fs}
            expected = set(tpl.expected_rules) - set(tpl.known_tier1_gaps)
            assert expected <= fired, (
                f"{tpl.template_id} seed={seed}: expected {expected}, fired {fired}"
            )
            # And the fired P-ASR-01 findings are uncertain, not violations
            p_asr = [f for fs in findings.values() for f in fs if f.rule_id == "P-ASR-01"]
            assert p_asr, "P-ASR-01 rule_id did not appear in findings"
            assert all(f.status == "uncertain" for f in p_asr), (
                f"{tpl.template_id}: P-ASR-01 emitted "
                f"{[f.status for f in p_asr]}, expected all 'uncertain'"
            )


# ---------------------------------------------------------------------------
# P-LAT-01 (two violating templates: dead-air and talk-over)
# ---------------------------------------------------------------------------

def test_p_lat_01_clean_half_does_not_fire(det):
    fns, params = det
    clean = [t for t in GOLDEN_TEMPLATES
             if t.template_id.startswith("gold_lat01") and t.variants == "clean"]
    assert clean, "no P-LAT-01 clean-only template"
    for tpl in clean:
        for seed in range(20):
            call = _render(tpl, "clean", seed)
            findings = _findings_for(call, fns, params)
            fired = {f.rule_id for fs in findings.values() for f in fs}
            unexpected = fired - set(tpl.known_false_positives)
            assert not unexpected, (
                f"{tpl.template_id} seed={seed}: clean half fired {unexpected}"
            )


def test_p_lat_01_violating_halves_fire(det):
    fns, params = det
    vio = [t for t in GOLDEN_TEMPLATES
           if t.template_id.startswith("gold_lat01") and t.variants == "violating"]
    assert len(vio) >= 2, "expected at least 2 P-LAT-01 violating templates (dead-air + talk-over)"
    for tpl in vio:
        for seed in range(20):
            call = _render(tpl, "violating", seed)
            findings = _findings_for(call, fns, params)
            fired = {f.rule_id for fs in findings.values() for f in fs}
            expected = set(tpl.expected_rules) - set(tpl.known_tier1_gaps)
            assert expected <= fired, (
                f"{tpl.template_id} seed={seed}: expected {expected}, fired {fired}"
            )


# ---------------------------------------------------------------------------
# Fault injection: prove the contract test actually tests
# ---------------------------------------------------------------------------

def test_fault_injection_clean_template_with_injected_violation_fails():
    """If a clean-only template's text is replaced with something that would
    fire a rule, the clean contract logic must detect the unexpected fire.

    We don't modify the module-level template; we build an ad-hoc violating
    call and assert that the same _findings_for logic reports it.
    """
    from sentinel.datagen.template_types import CallTemplate
    from sentinel.datagen.taxonomy import ViolationType
    tpl = CallTemplate(
        template_id="injected_violation",
        violates_rule=ViolationType.IDENTITY_GREETING,
        expected_rules=(),
        variants="clean",
        clean_turns=(
            ("agent", "Hello, this is a routine call."),  # no disclosure
            ("customer", "Okay."),
        ),
        violating_turns=(),
    )
    rules = load_rules(POLICY_PATH)
    params = {r.tier1: r.params for r in rules}
    fns = {n: registry.get(n) for n in registry.names()}
    call = _render(tpl, "clean", seed=0)
    findings = _findings_for(call, fns, params)
    fired = {f.rule_id for fs in findings.values() for f in fs}
    # A clean template with no disclosure fires P-ID-01 — that's the injected
    # violation the contract test would report as unexpected.
    assert "P-ID-01" in fired, (
        "fault injection did not fire P-ID-01; the contract test's "
        "detection mechanism is not working"
    )


def test_fault_injection_violating_template_with_removed_violation_fails():
    """If a violating-only template's text is replaced with a compliant
    version, the expected rule should NOT fire — the contract test's
    'expected <= fired' assertion would then fail (proving the test works).
    """
    from sentinel.datagen.template_types import CallTemplate
    from sentinel.datagen.taxonomy import ViolationType
    tpl = CallTemplate(
        template_id="removed_violation",
        violates_rule=ViolationType.IDENTITY_GREETING,
        expected_rules=("P-ID-01",),
        variants="violating",
        clean_turns=(),
        violating_turns=(
            ("agent", "Hello, this is an automated assistant from Yubi. "
                      "This call is being recorded."),
            ("customer", "Okay."),
        ),
    )
    rules = load_rules(POLICY_PATH)
    params = {r.tier1: r.params for r in rules}
    fns = {n: registry.get(n) for n in registry.names()}
    call = _render(tpl, "violating", seed=0)
    findings = _findings_for(call, fns, params)
    fired = {f.rule_id for fs in findings.values() for f in fs}
    # Compliant text: P-ID-01 does NOT fire. The contract test would report
    # this as a missing expected fire.
    assert "P-ID-01" not in fired, (
        "fault injection unexpectedly fired P-ID-01; the compliant text "
        "should not fire it"
    )
