import json

import pytest

from sentinel.ingest import (
    Accepted, Rejected, ingest, content_hash_of_call, content_hash_of_raw,
    HASH_VERSION,
)


def _raw(**over):
    base = {
        "call_id": "c_1",
        "started_at": "2026-12-03T21:40:00+05:30",
        "customer_tz": "Asia/Kolkata",
        "language": "hi-en",
        "turns": [
            {"idx": 0, "speaker": "agent", "start": 0.0, "end": 1.0,
             "text": "hello", "asr_conf": 0.95},
        ],
    }
    base.update(over)
    return base


def test_ingest_accepts_valid_input():
    r = ingest(_raw())
    assert isinstance(r, Accepted)
    assert r.dedupe_key == "c_1"
    assert r.content_hash.startswith(f"{HASH_VERSION}:")


def test_ingest_rejects_non_dict():
    r = ingest("not a dict")
    assert isinstance(r, Rejected)
    assert r.findings[0].rule_id == "SYS-MALFORMED"


def test_ingest_rejects_missing_field():
    raw = _raw()
    del raw["call_id"]
    r = ingest(raw)
    assert isinstance(r, Rejected)
    assert "call_id" in r.reason


def test_ingest_rejects_naive_started_at():
    r = ingest(_raw(started_at="2026-12-03T21:40:00"))
    assert isinstance(r, Rejected)


def test_ingest_rejects_empty_turns():
    r = ingest(_raw(turns=[]))
    assert isinstance(r, Rejected)


def test_rejected_has_sys_malformed_finding():
    r = ingest({"bad": "input"})
    assert isinstance(r, Rejected)
    assert r.findings[0].rule_id == "SYS-MALFORMED"
    assert r.findings[0].tier == "system"
    assert r.findings[0].status == "violation"


# ---------- hash semantics ----------

def test_content_hash_is_stable_across_runs():
    a = ingest(_raw())
    b = ingest(_raw())
    assert a.content_hash == b.content_hash


def test_content_hash_depends_on_dict_key_order_independence():
    # build dict with keys in different insertion orders
    a = _raw()
    b = dict(reversed(list(a.items())))
    assert ingest(a).content_hash == ingest(b).content_hash


def test_content_hash_changes_on_field_change():
    a = ingest(_raw())
    b = ingest(_raw(language="en"))
    assert a.content_hash != b.content_hash


def test_same_content_different_call_id_different_hash():
    a = ingest(_raw(call_id="c_1"))
    b = ingest(_raw(call_id="c_2"))
    assert a.content_hash != b.content_hash


def test_same_call_id_different_content_different_hash():
    # the *store* compares these to detect a replay conflict
    a = ingest(_raw(call_id="c_1"))
    b = ingest(_raw(call_id="c_1", language="en"))
    assert a.content_hash != b.content_hash


def test_content_hash_has_v1_prefix():
    r = ingest(_raw())
    assert r.content_hash.startswith("v1:")


# ---------- raw hash for rejected ----------

def test_raw_hash_is_deterministic():
    a = content_hash_of_raw({"x": 1, "y": 2})
    b = content_hash_of_raw({"y": 2, "x": 1})
    assert a == b


def test_raw_hash_of_string_vs_dict_differs():
    assert content_hash_of_raw("hello") != content_hash_of_raw({"hello": True})


# ---------- no exceptions ----------

@pytest.mark.parametrize("bad", [
    None, 42, [], "", b"bytes", {"call_id": 1}, {"turns": "not a list"},
    {"turns": [{"idx": -1}]},
])
def test_ingest_never_raises(bad):
    r = ingest(bad)
    assert isinstance(r, (Accepted, Rejected))

def test_malformed_reason_does_not_echo_raw_values():
    """A malformed call's finding.reason must not include the customer's raw
    text or other PII. Pydantic's `msg` field is safe (it's the schema error),
    but `input` would leak."""
    secret_text = "Ravi Kumar's account 1234567890"
    r = ingest({
        "call_id": "c_pii_test",
        "started_at": "2026-12-03T10:00:00+05:30",
        "customer_tz": "Asia/Kolkata",
        "language": "en",
        "turns": [{"idx": 0, "speaker": "agent", "start": 0.0, "end": 1.0,
                   "text": secret_text, "asr_conf": 5.0}],  # asr_conf invalid
    })
    assert isinstance(r, Rejected)
    reason = r.findings[0].reason if r.findings else r.reason
    assert secret_text not in reason, (
        f"malformed-input reason echoes raw text: {reason!r}"
    )
    assert "1234567890" not in reason, (
        f"malformed-input reason echoes PII: {reason!r}"
    )
