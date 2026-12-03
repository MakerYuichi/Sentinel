"""ASR-confidence guard.

P-ASR-01: if any turn's ASR confidence is below the configured floor, the
segment cannot be trusted to *clear* a rule. This is a fail-closed check —
the finding is `uncertain`, not `violation`, because we cannot claim a breach;
we can only claim "we can't tell".

The aggregator maps `uncertain` findings to REVIEW (never PASS). This is the
Tier-1 implementation of the brief's safety rule: "Anything uncertain,
low-confidence, or judge-skipped fails closed to REVIEW."
"""

from __future__ import annotations

from typing import Any

from sentinel.findings import Evidence, Finding
from sentinel.pii_mask import mask_and_truncate
from sentinel.schema import Call
from .registry import detector


@detector("asr.low_confidence_guard")
def low_confidence_guard(call: Call, params: Any) -> list[Finding]:
    """Emit an `uncertain` finding for every turn below params.confidence_floor."""
    floor = params.confidence_floor
    findings: list[Finding] = []
    for i, turn in enumerate(call.turns):
        if turn.asr_conf >= floor:
            continue
        findings.append(Finding(
            rule_id="P-ASR-01",
            tier="tier1",
            status="uncertain",
            evidence=(Evidence(
                turn_idx=i,
                start=turn.start,
                end=turn.end,
                text_masked=mask_and_truncate(turn.text),
                note=f"asr_conf={turn.asr_conf:.2f} < floor {floor:.2f}",
            ),),
            confidence=turn.asr_conf,
            reason=f"low ASR confidence ({turn.asr_conf:.2f} < {floor:.2f}) on turn {i}",
        ))
    return findings
