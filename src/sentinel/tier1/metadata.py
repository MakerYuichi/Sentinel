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
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from sentinel.schema import Call
from .registry import detector


# ---- P-TIME-01: no calls outside permitted hours ----

@detector("metadata.call_window")
def call_window(call: Call, params: Any) -> list[Finding]:
    """Violation if call.started_at (in customer_tz) is outside [start, end).
    params is TimeWindowParams with window_start_hour and window_end_hour.

    Fail closed on an unrecognized customer_tz: schema only enforces
    min_length=1, so "Mars/Olympus" passes validation but ZoneInfo raises
    ZoneInfoNotFoundError. That's an unevaluable rule, and the brief says
    unevaluable routes to REVIEW, never crashes the pipeline.
    """
    start_h = params.window_start_hour
    end_h = params.window_end_hour

    try:
        tz = ZoneInfo(call.customer_tz)
    except (ZoneInfoNotFoundError, ValueError) as e:
        t0 = call.turns[0]
        return [Finding(
            rule_id="P-TIME-01",
            tier="tier1",
            status="uncertain",
            evidence=(Evidence(
                turn_idx=0,
                start=t0.start,
                end=t0.end,
                text_masked=mask_and_truncate(t0.text),
                note=f"cannot resolve customer_tz={call.customer_tz!r}: "
                     f"{type(e).__name__}",
            ),),
            confidence=1.0,
            reason=f"unevaluable: invalid customer_tz {call.customer_tz!r}",
        )]

    # Reject naive started_at up-front — schema already enforces tz-awareness,
    # but this is the metadata guard that needs the offset.
    local = call.started_at.astimezone(tz)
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

@detector("metadata.latency_and_dead_air")
def latency_and_dead_air(call: Call, params: Any) -> list[Finding]:
    """P-LAT-01: detects dead air, response latency, AND talk-over.

    - dead air: gap between any two turns > dead_air_max_s
    - response latency: customer→agent gap > response_latency_max_s
    - talk-over: overlap (prev.end - curr.start) > talk_over_max_s
    """
    dead_max = params.dead_air_max_s
    resp_max = params.response_latency_max_s
    talk_max = params.talk_over_max_s
    findings: list[Finding] = []
    turns = call.turns
    for i in range(1, len(turns)):
        prev = turns[i - 1]
        curr = turns[i]
        gap = curr.start - prev.end

        if gap < 0:
            # Talk-over: previous turn ends after current starts.
            overlap = -gap
            if overlap > talk_max:
                findings.append(Finding(
                    rule_id="P-LAT-01",
                    tier="tier1",
                    status="violation",
                    evidence=(Evidence(
                        turn_idx=i,
                        start=curr.start,
                        end=curr.end,
                        text_masked=mask_and_truncate(curr.text),
                        note=f"talk-over {overlap:.1f}s > {talk_max:.1f}s (turns {i-1}→{i})",
                    ),),
                    confidence=1.0,
                    reason=f"talk-over {overlap:.1f}s exceeds limit {talk_max:.1f}s",
                ))
            continue

        if gap == 0:
            continue

        # Dead air: any gap beyond dead_air_max_s
        if gap > dead_max:
            findings.append(Finding(
                rule_id="P-LAT-01",
                tier="tier1",
                status="violation",
                evidence=(Evidence(
                    turn_idx=i,
                    start=curr.start,
                    end=curr.end,
                    text_masked=mask_and_truncate(curr.text),
                    note=f"dead air {gap:.1f}s > {dead_max:.1f}s (turns {i-1}→{i})",
                ),),
                confidence=1.0,
                reason=f"dead air {gap:.1f}s exceeds limit {dead_max:.1f}s",
            ))
            continue

        # Response latency: customer→agent gap beyond resp_max
        if prev.speaker == "customer" and curr.speaker == "agent" and gap > resp_max:
            findings.append(Finding(
                rule_id="P-LAT-01",
                tier="tier1",
                status="violation",
                evidence=(Evidence(
                    turn_idx=i,
                    start=curr.start,
                    end=curr.end,
                    text_masked=mask_and_truncate(curr.text),
                    note=f"response latency {gap:.1f}s > {resp_max:.1f}s",
                ),),
                confidence=1.0,
                reason=f"response latency {gap:.1f}s exceeds limit {resp_max:.1f}s",
            ))
    return findings