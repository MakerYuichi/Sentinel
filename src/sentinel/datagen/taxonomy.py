"""Violation taxonomy — one entry per rule in policy.yaml.

Each ViolationType records the rule's ID, severity, tier1 detector path, and
whether a breach of this rule produces a `violation` or an `uncertain` finding.

Why an enum and not a dict: a typo in a template's `violates_rule` becomes an
import-time error, not a runtime KeyError. The enum is the authoritative list
of "things a template can be about".

The `emits_status` field is critical: P-ASR-01 produces `status="uncertain"`
not `status="violation"`. The generator (Phase 3.4) uses this to compute the
expected_verdict correctly — a P-ASR-01-only call is REVIEW, not VIOLATION.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from sentinel.verdict import status_from_statuses


@dataclass(frozen=True)
class RuleMeta:
    rule_id: str
    severity: str
    tier1_detector: str
    emits_status: str = "violation"   # "violation" | "uncertain"


class ViolationType(Enum):
    IDENTITY_GREETING = RuleMeta(
        "P-ID-01", "critical", "state_machine.greeting_includes_disclosure"
    )
    IDENTITY_VERIFY = RuleMeta(
        "P-ID-02", "critical", "state_machine.verify_before_disclose"
    )
    PII_READBACK = RuleMeta(
        "P-ID-03", "critical", "pii.spoken_without_verification"
    )
    CONDUCT_PROHIBITED = RuleMeta(
        "P-COND-01", "critical", "phrases.prohibited_conduct"
    )
    CONDUCT_GUARANTEED = RuleMeta(
        "P-COND-02", "high", "phrases.guaranteed_approval"
    )
    TERMS_BEFORE_COMMIT = RuleMeta(
        "P-COND-03", "high", "state_machine.disclose_terms_before_commit"
    )
    TIME_WINDOW = RuleMeta(
        "P-TIME-01", "high", "metadata.call_window"
    )
    ESCALATION = RuleMeta(
        "P-ESC-01", "high", "state_machine.escalation_on_request_or_distress"
    )
    LANGUAGE_MATCH = RuleMeta(
        "P-LANG-01", "medium", "metadata.language_match"
    )
    LOW_ASR = RuleMeta(
        "P-ASR-01", "high", "asr.low_confidence_guard", emits_status="uncertain"
    )
    LATENCY = RuleMeta(
        "P-LAT-01", "low", "metadata.latency_and_dead_air"
    )
    CLOSING = RuleMeta(
        "P-CLOSE-01", "low", "state_machine.closing_present"
    )


def by_rule_id(rule_id: str) -> RuleMeta:
    for v in ViolationType:
        if v.value.rule_id == rule_id:
            return v.value
    raise KeyError(f"no ViolationType for rule_id={rule_id!r}")


ALL_RULE_IDS: tuple[str, ...] = tuple(v.value.rule_id for v in ViolationType)


def expected_verdict_status(rule_ids: set[str]) -> str:
    """Map a set of rule IDs to their expected verdict.

    Uses each rule's authored emits_status and the canonical precedence in
    verdict.status_from_statuses — the same function aggregate() uses. This
    is the *only* public entry point for expected-verdict computation; cli
    and bench/ablation import it, they don't reimplement it.
    """
    return status_from_statuses({by_rule_id(rid).emits_status for rid in rule_ids})
