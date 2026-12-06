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

def test_sqlite_does_not_serialize_compute(tmp_path):
    """Two different call_ids overlap during compute(), not serialize.

    Before the fix, SQLiteStore.lookup_or_store held self._lock during
    compute(). Two concurrent calls took ~2× the per-call time. After,
    they overlap; total time is ~1× plus contention.

    Measured by elapsed time, not barrier synchronization: a barrier
    couples the threads' success to a timeout, which is itself a race.
    The elapsed-time comparison is the honest signal.
    """
    import threading
    import time
    from sentinel.store import SQLiteStore
    from sentinel.verdict import Verdict

    store = SQLiteStore(tmp_path / "test.db")
    per_call_s = 0.2

    def slow_compute(call_id):
        def _c():
            time.sleep(per_call_s)
            return Verdict(call_id=call_id, status="PASS", findings=(), reason="")
        return _c

    t0 = time.perf_counter()
    threads = [
        threading.Thread(target=lambda cid=cid: store.lookup_or_store(
            cid, f"h{cid}", slow_compute(cid)))
        for cid in ("c1", "c2")
    ]
    for t in threads: t.start()
    for t in threads: t.join(timeout=10.0)
    elapsed = time.perf_counter() - t0

    # Serialized: ~0.4s (2 × 0.2). Parallel: ~0.2s.
    # Allow generous overhead; the key signal is that it's < 1.5× per_call_s,
    # i.e. clearly not serialized.
    assert elapsed < per_call_s * 1.5, (
        f"two computes took {elapsed:.2f}s; serialized would be ~"
        f"{per_call_s * 2:.2f}s. Concurrency is broken."
    )


def test_same_call_id_computes_once_inmemory():
    """Two threads race on the same call_id; compute runs exactly once."""
    import threading
    import time
    from sentinel.store import InMemoryStore
    from sentinel.verdict import Verdict

    store = InMemoryStore()
    calls = {"n": 0}
    lock = threading.Lock()
    results = []

    def compute():
        with lock:
            calls["n"] += 1
        time.sleep(0.05)
        return Verdict(call_id="c1", status="PASS", findings=(), reason="")

    def worker():
        results.append(store.lookup_or_store("c1", "h1", compute))

    threads = [threading.Thread(target=worker) for _ in range(5)]
    for t in threads: t.start()
    for t in threads: t.join()
    assert calls["n"] == 1, f"compute ran {calls['n']} times; expected 1"
    assert len(results) == 5
    assert all(r.status == "PASS" for r in results)


def test_sqlite_same_call_id_stores_one_record(tmp_path):
    """SQLite two-phase design: same call_id under concurrency may compute
    more than once (that's the DB-level tradeoff — see store.py docstring),
    but only ONE record is stored. The invariant is record count, not
    compute count."""
    import threading
    import time
    from sentinel.store import SQLiteStore
    from sentinel.verdict import Verdict

    store = SQLiteStore(tmp_path / "test.db")
    results = []
    results_lock = threading.Lock()

    def compute():
        time.sleep(0.05)
        return Verdict(call_id="c1", status="PASS", findings=(), reason="")

    def worker():
        v = store.lookup_or_store("c1", "h1", compute)
        with results_lock:
            results.append(v)

    threads = [threading.Thread(target=worker) for _ in range(5)]
    for t in threads: t.start()
    for t in threads: t.join()

    # Correctness: every worker gets the same verdict.
    assert len(results) == 5
    assert all(r.status == "PASS" and r.call_id == "c1" for r in results)

    # Idempotency: exactly one record stored.
    row = store._conn().execute(
        "SELECT COUNT(*) FROM records WHERE call_id=?", ("c1",)
    ).fetchone()
    assert row[0] == 1, f"expected 1 record, got {row[0]}"

    # Replay returns the stored verdict without recompute.
    replay = store.lookup_or_store("c1", "h1", lambda: pytest.fail("should not compute"))
    assert replay.status == "PASS"


def test_sqlite_in_flight_optional_docstring():
    """Document the design: InMemoryStore has an in-flight map that
    prevents duplicate compute; SQLiteStore relies on the INSERT PRIMARY
    KEY constraint to prevent duplicate storage. Both preserve the
    'zero double-processed' invariant (one record), but only InMemory
    avoids redundant compute under same-call_id race."""
    # This test is documentation, not assertion. It exists so the tradeoff
    # is visible in the test suite, not just in a docstring.
    import inspect
    from sentinel.store import InMemoryStore, SQLiteStore

    inmem_src = inspect.getsource(InMemoryStore.lookup_or_store)
    sqlite_src = inspect.getsource(SQLiteStore.lookup_or_store)

    assert "_in_flight" in inmem_src, (
        "InMemoryStore should use the in-flight Event map"
    )
    # SQLiteStore doesn't need one — INSERT PRIMARY KEY catches the race.
    # But its docstring must say so honestly.
    sqlite_cls_doc = SQLiteStore.__doc__ or ""
    assert "PRIMARY KEY" in sqlite_cls_doc or "IntegrityError" in sqlite_cls_doc, (
        "SQLiteStore's docstring should explain that duplicate compute is "
        "possible and the PRIMARY KEY constraint catches the duplicate store."
    )
