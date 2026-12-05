"""Idempotency store tests.

The store's job is the brief's "zero double-processed" invariant. Three
tests are load-bearing:

  test_duplicate_call_processed_once: same call_id, same content -> one record,
      compute called once. This is the "no double-process" proof.
  test_conflicting_call_id_returns_review: same call_id, different content ->
      REVIEW with SYS-CONFLICT, compute NOT called a second time.
  test_sqlite_round_trip: a stored verdict survives serialization with its
      findings and evidence intact. Guards the JSON serializer.
"""

import pytest
from sentinel.findings import Evidence, Finding
from sentinel.store import InMemoryStore, SQLiteStore, StoredRecord
from sentinel.verdict import Verdict


def _verdict(call_id: str, status: str = "PASS") -> Verdict:
    if status == "PASS":
        return Verdict(call_id=call_id, status="PASS", findings=(), reason="")
    return Verdict(
        call_id=call_id,
        status="VIOLATION",
        findings=(Finding(
            rule_id="P-ID-01", tier="tier1", status="violation",
            evidence=(Evidence(turn_idx=0, start=0.0, end=1.0,
                               text_masked="x", note="test"),),
            confidence=1.0, reason="test",
        ),),
        reason="violations: P-ID-01",
    )


def test_duplicate_call_processed_once():
    """The brief's invariant: two puts with the same call_id -> one record,
    one compute()."""
    store = InMemoryStore()
    calls = 0
    def compute():
        nonlocal calls
        calls += 1
        return _verdict("c_1", "VIOLATION")

    v1 = store.lookup_or_store("c_1", "hash_a", compute)
    v2 = store.lookup_or_store("c_1", "hash_a", compute)

    assert calls == 1, f"compute called {calls} times; expected 1"
    assert v1 == v2, "two lookups returned different verdicts"
    assert store.get("c_1") is not None


def test_conflicting_call_id_returns_review():
    """Same call_id, different content -> REVIEW with SYS-CONFLICT; the
    stored verdict is preserved; compute is NOT called again."""
    store = InMemoryStore()
    calls = 0
    def compute():
        nonlocal calls
        calls += 1
        return _verdict("c_1", "VIOLATION")

    v1 = store.lookup_or_store("c_1", "hash_a", compute)
    assert v1.status == "VIOLATION"

    v2 = store.lookup_or_store("c_1", "hash_b", compute)
    assert calls == 1, "compute called again on conflict — should not happen"
    assert v2.status == "REVIEW"
    assert v2.reason.startswith("conflict:")
    assert any(f.rule_id == "SYS-CONFLICT" for f in v2.findings)

    # The stored record still has the ORIGINAL verdict, not the conflict one.
    stored = store.get("c_1")
    assert stored is not None
    assert stored.verdict.status == "VIOLATION"
    assert stored.content_hash == "hash_a"


def test_different_call_ids_produce_separate_records():
    store = InMemoryStore()
    calls = 0
    def compute():
        nonlocal calls
        calls += 1
        return _verdict("c", "PASS")
    store.lookup_or_store("c_1", "hash_a", compute)
    store.lookup_or_store("c_2", "hash_b", compute)
    assert calls == 2
    assert store.get("c_1") is not None
    assert store.get("c_2") is not None


def test_sqlite_round_trip(tmp_path):
    """The stored verdict survives JSON serialization with its findings and
    evidence intact."""
    db = tmp_path / "test.db"
    store = SQLiteStore(db)

    v = _verdict("c_1", "VIOLATION")
    store.put(StoredRecord(call_id="c_1", content_hash="hash_a", verdict=v))
    loaded = store.get("c_1")

    assert loaded is not None
    assert loaded.verdict.call_id == v.call_id
    assert loaded.verdict.status == v.status
    assert len(loaded.verdict.findings) == 1
    f = loaded.verdict.findings[0]
    assert f.rule_id == "P-ID-01"
    assert len(f.evidence) == 1
    assert f.evidence[0].text_masked == "x"


def test_sqlite_conflict_returns_review(tmp_path):
    db = tmp_path / "test.db"
    store = SQLiteStore(db)
    calls = 0
    def compute():
        nonlocal calls
        calls += 1
        return _verdict("c_1", "VIOLATION")

    v1 = store.lookup_or_store("c_1", "hash_a", compute)
    assert v1.status == "VIOLATION"
    v2 = store.lookup_or_store("c_1", "hash_b", compute)
    assert calls == 1
    assert v2.status == "REVIEW"
    assert any(f.rule_id == "SYS-CONFLICT" for f in v2.findings)
