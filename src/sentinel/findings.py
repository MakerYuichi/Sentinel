"""Verdict evidence primitives.

A Finding is the unit every tier emits. Two statuses:
  - "violation": the detector found a breach (must carry evidence unless system)
  - "uncertain": the detector cannot trust the segment (fail closed to REVIEW)

Evidence stores a *masked, truncated* copy of the text so it is safe to log and
persist. Raw text never leaves Accepted.call and never enters Evidence.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Status = Literal["violation", "uncertain"]
Tier = Literal["tier1", "tier2", "tier3", "system"]

_EVIDENCE_TEXT_MAX = 200


@dataclass(frozen=True)
class Evidence:
    turn_idx: int
    start: float
    end: float
    text_masked: str
    note: str = ""

    def __post_init__(self) -> None:
        if self.turn_idx < 0:
            raise ValueError(f"turn_idx must be >= 0, got {self.turn_idx}")
        if self.start < 0 or self.end < self.start:
            raise ValueError(f"bad span: start={self.start} end={self.end}")
        if len(self.text_masked) > _EVIDENCE_TEXT_MAX:
            raise ValueError(
                f"text_masked exceeds {_EVIDENCE_TEXT_MAX} chars "
                f"({len(self.text_masked)}); truncate before constructing Evidence"
            )


@dataclass(frozen=True)
class Finding:
    rule_id: str
    tier: Tier
    status: Status
    evidence: tuple[Evidence, ...]
    confidence: float
    reason: str

    def __post_init__(self) -> None:
        if not (0.0 <= self.confidence <= 1.0):
            raise ValueError(f"confidence out of range: {self.confidence}")
        if self.status == "violation" and self.tier != "system" and not self.evidence:
            raise ValueError(
                f"violation finding {self.rule_id} (tier={self.tier}) has no evidence"
            )
        # tuple, not list — reject anything mutable
        if not isinstance(self.evidence, tuple):
            raise TypeError("evidence must be a tuple[Evidence, ...]")
