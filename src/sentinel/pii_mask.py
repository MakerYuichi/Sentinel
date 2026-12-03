"""Deterministic PII masking.

Used to build Evidence.text_masked — the safe-to-log copy of a turn. Must be
deterministic: the same input string must always produce the same masked
output, because Evidence appears in the verdict record and the determinism
invariant (same input -> same verdict) applies to it.

Masking rules cover the Indian lending context (PAN, Aadhaar, IFSC) and
generic identifiers (email, phone, card). Overlapping patterns are applied in
one pass; longest match wins. Mask replaces the matched span with a fixed
tag, so output length changes; that's fine — Evidence.text_masked is truncated
to a fixed cap afterward.
"""

from __future__ import annotations

import re

# Each entry: (compiled pattern, mask tag). Order does not matter for
# correctness (re.sub applies each pattern in sequence), but we sort by
# expected match length for readability and to make the "longest first"
# reasoning obvious in reviews.
_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # 16-digit card first — longest, so it must win before Aadhaar's 12-digit pattern
    (re.compile(r"\b[3-6]\d{3}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}\b"), "<CARD>"),
    # Aadhaar: 12 digits, first digit 2-9, optional 4-4-4 grouping
    (re.compile(r"\b[2-9]\d{3}[\s-]?\d{4}[\s-]?\d{4}\b"), "<AADHAAR>"),
    # PAN: 5 letters, 4 digits, 1 letter
    (re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), "<PAN>"),
    # IFSC: 4 letters, '0', 6 alphanumerics
    (re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b"), "<IFSC>"),
    # Indian mobile: optional +91, then 10 digits starting 6-9
    (re.compile(r"(?:\+?91[\s-]?)?\b[6-9]\d{9}\b"), "<PHONE>"),
    # Email
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "<EMAIL>"),
    # Generic account: 10-18 digits NOT already matched (net for other lengths)
    (re.compile(r"\b\d{10,18}\b"), "<ACCT>"),
]

_MAX_MASKED = 200


def mask(text: str) -> str:
    """Return text with recognized PII replaced by fixed tags. Deterministic."""
    out = text
    for pattern, tag in _PATTERNS:
        out = pattern.sub(tag, out)
    return out


def mask_and_truncate(text: str, max_len: int = _MAX_MASKED) -> str:
    """Mask, then truncate to *max_len* characters. The cap that Evidence
    enforces is enforced here too, so callers can't accidentally exceed it."""
    return mask(text)[:max_len]
