"""Invariant: a duplicate or replayed call_id is processed exactly once.

This is the brief's "zero double-processed" invariant, tested at the store
layer directly (also covered by test_store.py — this file is the invariant
consolidation).
"""

import pytest
from sentinel.findings import Evidence, Finding
from sentinel.store import InMemoryStore
from sentinel.verdict import Verdict


def _verdict(call_id: str) -> Verdict:
    return Verdict(
        call_id=call_id, status="VIOLATION",
        findings=(Finding(
            rule_id="P-COND-01", tier="tier1", status="violation",
            evidence=(Evidence(turn_idx=0, start=0.0, end=1.0,
                               text_masked="x", note=""),),
            confidence=1.0, reason="test",
        ),),
        reason="violations: P-COND-01",
    )


def test_duplicate_call_id_computes_once():
    store = InMemoryStore()
    calls = {"n": 0}
    def compute():
        calls["n"] += 1
        return _verdict("c_1")

    v1 = store.lookup_or_store("c_1", "hash_a", compute)
    v2 = store.lookup_or_store("c_1", "hash_a", compute)
    v3 = store.lookup_or_store("c_1", "hash_a", compute)

    assert calls["n"] == 1
    assert v1 == v2 == v3


def test_conflicting_replay_returns_review_not_reprocess():
    store = InMemoryStore()
    calls = {"n": 0}
    def compute():
        calls["n"] += 1
        return _verdict("c_1")

    store.lookup_or_store("c_1", "hash_a", compute)
    conflict = store.lookup_or_store("c_1", "hash_b", compute)
    assert calls["n"] == 1
    assert conflict.status == "REVIEW"
    assert any(f.rule_id == "SYS-CONFLICT" for f in conflict.findings)


def test_many_duplicates_one_record():
    """20 duplicate puts -> one compute, one stored record."""
    store = InMemoryStore()
    calls = {"n": 0}
    def compute():
        calls["n"] += 1
        return _verdict("c_1")

    for _ in range(20):
        store.lookup_or_store("c_1", "hash_a", compute)
    assert calls["n"] == 1
