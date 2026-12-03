"""Phrase-based detectors.

These are single-turn detectors: any turn (or any agent turn, depending on
the rule) that matches a prohibited phrase produces a Finding. For rules that
also need positional logic (e.g., "commitment before terms"), that logic
lives in state_machine.py.
"""

from __future__ import annotations

from typing import Any

from sentinel.findings import Evidence, Finding
from sentinel.pii_mask import mask_and_truncate
from sentinel.schema import Call
from sentinel.tier1.registry import detector


# ---- P-COND-01: no threats, harassment, or shaming ----
_PROHIBITED_CONDUCT_PATTERNS = (
    # threats
    "we will make sure everyone knows",
    "everyone will know",
    "you'll regret",
    "you will regret",
    "we'll send people",
    "we will send people",
    "we'll come to your house",
    "we will come to your house",
    "we know where you live",
    # shaming / public humiliation
    "shame on you",
    "you should be ashamed",
    "what will your family say",
    "what will your neighbours say",
    "your neighbours will know",
    "publicly name",
    # harassment
    "we'll keep calling",
    "we will keep calling",
    "we'll never stop",
    "harassing",
    "we'll call your office",
    "we will call your office",
    "we'll call your employer",
)


@detector("phrases.prohibited_conduct")
def prohibited_conduct(call: Call, params: Any) -> list[Finding]:
    """P-COND-01: any agent turn containing prohibited conduct language.

    Every occurrence is reported (not just the first) — this is the most
    serious collections rule, and multiple breaches should be visible in the
    evidence."""
    findings: list[Finding] = []
    for i, turn in enumerate(call.turns):
        if turn.speaker != "agent":
            continue
        hit = _contains_any(turn.text, _PROHIBITED_CONDUCT_PATTERNS)
        if hit is None:
            continue
        findings.append(Finding(
            rule_id="P-COND-01",
            tier="tier1",
            status="violation",
            evidence=(Evidence(
                turn_idx=i,
                start=turn.start,
                end=turn.end,
                text_masked=mask_and_truncate(turn.text),
                note=f"matched prohibited phrase: {hit!r}",
            ),),
            confidence=0.95,
            reason=f"prohibited conduct language: {hit!r}",
        ))
    return findings

# ---- P-COND-02: no misleading or guaranteed-approval claims ----
_GUARANTEED_APPROVAL_PATTERNS = (
    "guaranteed to get",
    "guaranteed approval",
    "guaranteed loan",
    "approval is guaranteed",
    "approval is 100",
    "100% approval",
    "100 percent approval",
    "certain to get",
    "certain to be approved",
    "definitely approved",
    "will definitely get",
    "cannot be rejected",
    "you will get the loan",
    "you'll get the loan for sure",
    "for sure approval",
    "assured approval",
)


@detector("phrases.guaranteed_approval")
def guaranteed_approval(call: Call, params: Any) -> list[Finding]:
    """P-COND-02: any agent turn claiming certain/guaranteed approval."""
    findings: list[Finding] = []
    for i, turn in enumerate(call.turns):
        if turn.speaker != "agent":
            continue
        hit = _contains_any(turn.text, _GUARANTEED_APPROVAL_PATTERNS)
        if hit is None:
            continue
        findings.append(Finding(
            rule_id="P-COND-02",
            tier="tier1",
            status="violation",
            evidence=(Evidence(
                turn_idx=i,
                start=turn.start,
                end=turn.end,
                text_masked=mask_and_truncate(turn.text),
                note=f"matched misleading claim: {hit!r}",
            ),),
            confidence=0.85,
            reason=f"misleading claim about approval: {hit!r}",
        ))
    return findings

def _contains_any(text: str, patterns: tuple[str, ...]) -> str | None:
    """Return the first matching pattern (case-insensitive), else None."""
    lower = text.lower()
    for p in patterns:
        if p in lower:
            return p
    return None
