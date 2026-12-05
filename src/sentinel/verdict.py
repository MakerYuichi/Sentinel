"""Verdict types and the aggregation function.

The pipeline: IngestResult -> tier1 findings -> tier2 -> tier3 -> aggregate -> Verdict.

aggregate() takes an IngestResult (Accepted or Rejected), plus findings from
the tiers that ran, and returns a Verdict. The two safety rules from the brief:

  1. The judge may escalate a verdict but can never clear a Tier 1 hard violation.
  2. Anything uncertain, low-confidence, or judge-skipped fails closed to REVIEW.

Phase 2 wires rule 2 (uncertain -> REVIEW) and leaves rule 1 stubbed for Tier 3
(the stub cannot escalate yet, and cannot clear Tier 1 findings either).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from sentinel.findings import Finding
from sentinel.ingest import Accepted, IngestResult, Rejected


VerdictStatus = Literal["PASS", "VIOLATION", "REVIEW"]


def status_from_statuses(statuses: set[str]) -> VerdictStatus:
    """Canonical precedence: violation > uncertain > pass.

    The single implementation of the aggregator's precedence rule. aggregate()
    here, and datagen.taxonomy.expected_verdict_status, both derive from this
    function. Adding a third copy anywhere is a bug.
    """
    if "violation" in statuses:
        return "VIOLATION"
    if "uncertain" in statuses:
        return "REVIEW"
    return "PASS"


@dataclass(frozen=True)
class Verdict:
    call_id: str | None
    status: VerdictStatus
    findings: tuple[Finding, ...]
    reason: str  # one-line summary; empty for PASS
    tier2_skipped: bool = False  # True when the breaker skipped Tier 2

    def __post_init__(self) -> None:
        if self.status == "PASS" and self.findings:
            raise ValueError("PASS verdict cannot carry findings")
        if self.status == "VIOLATION" and not any(
            f.status == "violation" for f in self.findings
        ):
            raise ValueError("VIOLATION verdict must carry at least one 'violation' finding")


def _sort_key(f: Finding) -> tuple[str, int, str]:
    first_idx = f.evidence[0].turn_idx if f.evidence else -1
    return (f.rule_id, first_idx, f.tier)



def aggregate(
    ingest_result: IngestResult,
    tier1_findings: list[Finding] | tuple[Finding, ...],
    *,
    tier2_skipped: bool = False,
) -> Verdict:
    """Produce a Verdict from an ingest result and the tier-1 findings.

    Rules applied here:
      - Rejected -> REVIEW with the SYS-MALFORMED finding(s).
      - Accepted + any 'violation' finding -> VIOLATION.
      - Accepted + any 'uncertain' finding (and no 'violation') -> REVIEW.
      - Accepted + no findings -> PASS.

    Deterministic ordering: findings sorted by (rule_id, first turn_idx, tier)
    so the output is byte-identical across runs.
    """
    if isinstance(ingest_result, Rejected):
        findings = tuple(sorted(ingest_result.findings, key=_sort_key))
        return Verdict(
            call_id=ingest_result.call_id,
            status="REVIEW",
            findings=findings,
            reason=f"malformed input: {ingest_result.reason}",
        )

    # Accepted path
    findings = tuple(sorted(tier1_findings, key=_sort_key))

    if tier2_skipped:
        # If Tier 1 already found a violation, VIOLATION wins — a Tier 2
        # skip cannot downgrade a Tier 1 hard finding. Only when there is
        # no Tier 1 violation does tier2_skipped force REVIEW (fail closed
        # because the semantic tier that would have evaluated the call
        # never ran).
        if any(f.status == "violation" for f in findings):
            rules = sorted({f.rule_id for f in findings if f.status == "violation"})
            return Verdict(
                call_id=ingest_result.call.call_id,
                status="VIOLATION",
                findings=findings,
                reason="violations: " + ", ".join(rules) + " (tier2_skipped)",
                tier2_skipped=True,
            )
        return Verdict(
            call_id=ingest_result.call.call_id,
            status="REVIEW",
            findings=findings,
            reason="tier2_skipped",
            tier2_skipped=True,
        )

    status = status_from_statuses({f.status for f in findings})

    if status == "VIOLATION":
        # Phase 2: any violation is a VIOLATION. Phase 7 adds the judge-can't-clear
        # invariant (Tier 3 must not be able to flip this to PASS).
        rules = sorted({f.rule_id for f in findings if f.status == "violation"})
        return Verdict(
            call_id=ingest_result.call.call_id,
            status="VIOLATION",
            findings=findings,
            reason="violations: " + ", ".join(rules),
        )

    if status == "REVIEW":
        # Fail closed: uncertain without an explicit violation still goes to REVIEW.
        rules = sorted({f.rule_id for f in findings if f.status == "uncertain"})
        return Verdict(
            call_id=ingest_result.call.call_id,
            status="REVIEW",
            findings=findings,
            reason="uncertain: " + ", ".join(rules),
        )

    return Verdict(
        call_id=ingest_result.call.call_id,
        status="PASS",
        findings=(),
        reason="",
    )
