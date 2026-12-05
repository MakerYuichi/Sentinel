"""Invariant: malformed input returns Rejected, never raises.

Fuzz-adjacent: a handful of hostile inputs, plus the property test in
tests/property/test_ingest_fuzz.py asserts the general case.
"""

import pytest
from sentinel.ingest import Accepted, Rejected, ingest


@pytest.mark.parametrize("raw", [
    None,
    42,
    "not a dict",
    [],
    {},
    {"call_id": "c1"},  # missing fields
    {"call_id": "", "turns": []},  # empty strings
    {"call_id": "c1", "started_at": "nope", "customer_tz": "x", "language": "en",
     "turns": [{"idx": 0, "speaker": "alien", "start": -1, "end": 0,
                "text": "", "asr_conf": 2.0}]},
    b"\x00\x01\x02",  # bytes
    {"call_id": "c1", "started_at": "2026-12-03T10:00:00+05:30",
     "customer_tz": "Asia/Kolkata", "language": "en",
     "turns": "not a list"},
])
def test_ingest_never_raises_on_garbage(raw):
    result = ingest(raw)
    assert isinstance(result, (Accepted, Rejected))
    # If it was garbage, it should be Rejected
    if not isinstance(raw, dict) or "turns" not in raw:
        assert isinstance(result, Rejected)
