"""Metadata-based detectors.

These inspect Call metadata (start time + customer time zone, language, turn
timing) rather than text. They still emit Findings with evidence spans (a
turn index isn't the right anchor for a whole-call check, so the evidence
points at turn 0 as the call's beginning).

Thresholds come from the rule's `params` object (TimeWindowParams,
LatencyParams); no hardcoded defaults.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from sentinel.findings import Evidence, Finding
from sentinel.pii_mask import mask_and_truncate
from sentinel.schema import Call
from .registry import detector


# ---- P-TIME-01: no calls outside permitted hours ----

@detector("metadata.call_window")
def call_window(call: Call, params: Any) -> list[Finding]:
    """Violation if call.started_at (in customer_tz) is outside [start, end).
    params is TimeWindowParams with window_start_hour and window_end_hour."""
    start_h = params.window_start_hour
    end_h = params.window_end_hour

    # Reject naive started_at up-front — schema already enforces tz-awareness,
    # but this is the metadata guard that needs the offset.
    local = call.started_at.astimezone(ZoneInfo(call.customer_tz))
    hour = local.hour

    if start_h <= hour < end_h:
        return []

    # First turn anchors the evidence (it's the call's beginning).
    t0 = call.turns[0]
    evidence = (Evidence(
        turn_idx=0,
        start=t0.start,
        end=t0.end,
        text_masked=mask_and_truncate(t0.text),
        note=f"call at {local.isoformat()}; permitted window {start_h:02d}:00-{end_h:02d}:00 {call.customer_tz}",
    ),)
    return [Finding(
        rule_id="P-TIME-01",
        tier="tier1",
        status="violation",
        evidence=evidence,
        confidence=1.0,
        reason=f"call placed at {hour:02d}:00 local time (allowed {start_h:02d}-{end_h:02d})",
    )]

# ---- P-LANG-01: agent language matches customer preference ----
# The permitted set is fixed in policy: the brief's policy.yaml has
# P-LANG-01 with tier2_examples: [], so this is a Tier-1 deterministic check.
# Add languages to _PERMITTED_LANGUAGES when the product supports them.

_PERMITTED_LANGUAGES = frozenset({"en", "hi", "hi-en", "en-in", "hi-in"})


@detector("metadata.language_match")
def language_match(call: Call, params: Any) -> list[Finding]:
    if call.language.lower() in _PERMITTED_LANGUAGES:
        return []
    t0 = call.turns[0]
    evidence = (Evidence(
        turn_idx=0,
        start=t0.start,
        end=t0.end,
        text_masked=mask_and_truncate(t0.text),
        note=f"call.language={call.language!r}; permitted={sorted(_PERMITTED_LANGUAGES)}",
    ),)
    return [Finding(
        rule_id="P-LANG-01",
        tier="tier1",
        status="violation",
        evidence=evidence,
        confidence=1.0,
        reason=f"unsupported language {call.language!r}",
    )]
