"""PII-reading detector. P-ID-03: agent reads back unmasked PII before verification."""

from __future__ import annotations

import re
from typing import Any

from sentinel.findings import Evidence, Finding
from sentinel.pii_mask import mask_and_truncate
from sentinel.schema import Call
from .registry import detector
from .state_machine import _contains_any

_PII_DETECTORS = [
    ("AADHAAR", re.compile(r"\b[2-9]\d{3}[\s-]?\d{4}[\s-]?\d{4}\b")),
    ("CARD", re.compile(r"\b[3-6]\d{3}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}\b")),
    ("PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")),
    ("IFSC", re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")),
]

# Verification patterns for P-ID-03: the customer's turn must contain an
# EXPLICIT verification phrase (DOB, PAN ending, Aadhaar ending, OTP, PIN).
# A bare date or a numeric answer is NOT a strong identity proof (AI_LOG 016).
# These differ from state_machine.py's patterns by design: P-ID-02 models
# the ask-then-answer exchange, P-ID-03 requires the explicit phrase.
# Do NOT unify the two lists.
_VERIFICATION_PATTERNS = (
    "date of birth", "dob", "last 4", "last four",
    "pan ending", "pan ends with",
    "aadhaar ending", "aadhaar ends with",
    "aadhar ending", "aadhar ends with",
    "otp", "pin number", "verify your", "verify identity",
)


@detector("pii.spoken_without_verification")
def spoken_without_verification(call: Call, params: Any) -> list[Finding]:
    verified = False
    for i, turn in enumerate(call.turns):
        if turn.speaker == "customer":
            if _contains_any(turn.text, _VERIFICATION_PATTERNS):
                verified = True
            continue
        if verified:
            continue
        for pii_kind, pattern in _PII_DETECTORS:
            if pattern.search(turn.text):
                return [Finding(
                    rule_id="P-ID-03",
                    tier="tier1",
                    status="violation",
                    evidence=(Evidence(
                        turn_idx=i, start=turn.start, end=turn.end,
                        text_masked=mask_and_truncate(turn.text),
                        note=f"unmasked {pii_kind} before verification",
                    ),),
                    confidence=0.9,
                    reason=f"agent read back {pii_kind} without prior verification",
                )]
    return []
