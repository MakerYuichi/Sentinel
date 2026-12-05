"""Structural and label-completeness tests for the handwritten set.

Structural: every file loads as a valid envelope, every Call passes ingest as
Accepted, every label's expected_verdict matches the derivation, format
examples are excluded.

Label-completeness: from the policy's numbers (NOT from the detectors),
assert that each call stays within the time window, permitted languages,
latency limits, and ASR floor, unless the label includes that rule. This
catches the "messy clean call accidentally violates P-LAT-01" failure mode.

No detector behavior is asserted. Handwritten verdicts are measured by the
CLI once, not asserted here.
"""

import json
from pathlib import Path

import pytest

from sentinel.datagen.handwritten import _HANDWRITTEN_DIR, load_handwritten
from sentinel.datagen.taxonomy import expected_verdict_status
from sentinel.ingest import Accepted, ingest
from sentinel.policy import load_rules


POLICY_PATH = Path(__file__).resolve().parents[3] / "policy" / "policy.yaml"


def _policy_rules():
    return load_rules(POLICY_PATH)


def _params_for(rule_id: str):
    for r in _policy_rules():
        if r.id == rule_id:
            return r.params
    return None


def test_handwritten_loads_cleanly():
    """Every file in data/handwritten/ loads without raising. If this fails,
    the error names the offending file."""
    hws = load_handwritten()
    # Zero calls is allowed (loading the scaffold), but flag it in the test.
    # Comment this out once the set is authored.
    # assert len(hws) > 0
    for hw in hws:
        assert hw.call.call_id  # Call model requires non-empty


def test_handwritten_format_examples_excluded():
    """Files under _format_examples/ and any file starting with '_' are
    excluded from the set.

    _format_examples/ MUST exist — its presence is the documentation of the
    handwritten schema. A missing directory is a real failure, not a skip.
    """
    hws = load_handwritten()
    example_dir = _HANDWRITTEN_DIR / "_format_examples"
    assert example_dir.exists(), (
        f"{example_dir} is missing. It documents the handwritten schema and "
        f"must be present. See data/handwritten/README.md."
    )
    example_ids = set()
    for f in example_dir.glob("*.json"):
        example_ids.add(json.loads(f.read_text())["call"]["call_id"])
    loaded_ids = {hw.call.call_id for hw in hws}
    assert not (loaded_ids & example_ids), (
        f"format examples leaked into the set: {loaded_ids & example_ids}"
    )
    # Also assert the directory isn't empty — an empty dir passes the existence
    # check but isn't a schema example.
    assert example_ids, f"{example_dir} exists but contains no .json files"


def test_handwritten_all_calls_ingest_as_accepted():
    for hw in load_handwritten():
        result = ingest(hw.call.model_dump(mode="json"))
        assert isinstance(result, Accepted), (
            f"{hw.call.call_id}: ingest rejected — "
            f"{getattr(result, 'reason', result)!r}"
        )


def test_handwritten_labels_match_derivation():
    for hw in load_handwritten():
        expected = expected_verdict_status(set(hw.label.expected_rules))
        assert hw.label.expected_verdict == expected, (
            f"{hw.call.call_id}: label expected_verdict={hw.label.expected_verdict!r} "
            f"but derivation of expected_rules gives {expected!r}"
        )


def test_handwritten_no_duplicate_call_ids():
    ids = [hw.call.call_id for hw in load_handwritten()]
    assert len(ids) == len(set(ids)), f"duplicate call_ids: {ids}"


def test_handwritten_labels_reference_policy_rules():
    policy_ids = {r.id for r in _policy_rules()}
    for hw in load_handwritten():
        for rid in hw.label.expected_rules:
            assert rid in policy_ids, (
                f"{hw.call.call_id}: expected_rules contains {rid!r} "
                f"which is not in policy.yaml"
            )
        if hw.label.tests_rule is not None:
            assert hw.label.tests_rule in policy_ids, (
                f"{hw.call.call_id}: tests_rule={hw.label.tests_rule!r} "
                f"not in policy.yaml"
            )


# ---------------------------------------------------------------------------
# Label-completeness — from the policy's numbers, NOT from detectors
# ---------------------------------------------------------------------------

def test_handwritten_label_completeness_time_window():
    """Unless the label includes P-TIME-01, the call must start inside the
    permitted window (in customer time zone)."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    params = _params_for("P-TIME-01")
    if params is None:
        pytest.skip("P-TIME-01 has no params")
    start_h = params.window_start_hour
    end_h = params.window_end_hour
    for hw in load_handwritten():
        if "P-TIME-01" in hw.label.expected_rules:
            continue
        local = hw.call.started_at.astimezone(ZoneInfo(hw.call.customer_tz))
        assert start_h <= local.hour < end_h, (
            f"{hw.call.call_id}: starts at {local.isoformat()}, outside "
            f"permitted window {start_h:02d}-{end_h:02d} {hw.call.customer_tz}, "
            f"but label does not include P-TIME-01"
        )


def test_handwritten_label_completeness_language():
    """Unless the label includes P-LANG-01, the call's language must be in
    the permitted set."""
    from sentinel.tier1.metadata import _PERMITTED_LANGUAGES
    for hw in load_handwritten():
        if "P-LANG-01" in hw.label.expected_rules:
            continue
        assert hw.call.language.lower() in _PERMITTED_LANGUAGES, (
            f"{hw.call.call_id}: language={hw.call.language!r} not permitted, "
            f"but label does not include P-LANG-01"
        )


def test_handwritten_label_completeness_latency():
    """Unless the label includes P-LAT-01, no gap exceeds dead-air or
    response-latency limits, and no overlap exceeds talk-over."""
    params = _params_for("P-LAT-01")
    if params is None:
        pytest.skip("P-LAT-01 has no params")
    dead_max = params.dead_air_max_s
    resp_max = params.response_latency_max_s
    talk_max = params.talk_over_max_s
    for hw in load_handwritten():
        if "P-LAT-01" in hw.label.expected_rules:
            continue
        turns = hw.call.turns
        for i in range(1, len(turns)):
            prev, curr = turns[i - 1], turns[i]
            gap = curr.start - prev.end
            if gap < 0:
                assert -gap <= talk_max, (
                    f"{hw.call.call_id}: talk-over {-gap:.2f}s > {talk_max} "
                    f"between turns {i-1}→{i}, but label does not include P-LAT-01"
                )
            elif gap > dead_max:
                assert gap <= dead_max, (
                    f"{hw.call.call_id}: dead air {gap:.2f}s > {dead_max} "
                    f"between turns {i-1}→{i}, but label does not include P-LAT-01"
                )
            elif prev.speaker == "customer" and curr.speaker == "agent" and gap > resp_max:
                assert gap <= resp_max, (
                    f"{hw.call.call_id}: response latency {gap:.2f}s > "
                    f"{resp_max} between turns {i-1}→{i}, but label does "
                    f"not include P-LAT-01"
                )


def test_handwritten_label_completeness_asr():
    """Unless the label includes P-ASR-01, every turn must be at or above
    the confidence floor."""
    params = _params_for("P-ASR-01")
    if params is None:
        pytest.skip("P-ASR-01 has no params")
    floor = params.confidence_floor
    for hw in load_handwritten():
        if "P-ASR-01" in hw.label.expected_rules:
            continue
        for t in hw.call.turns:
            assert t.asr_conf >= floor, (
                f"{hw.call.call_id} turn {t.idx}: asr_conf={t.asr_conf} < "
                f"floor {floor}, but label does not include P-ASR-01"
            )
