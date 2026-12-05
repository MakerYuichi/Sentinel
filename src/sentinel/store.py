"""Idempotency store for the audit pipeline.

The store guarantees the brief's "zero double-processed" invariant: a call
replayed with the same call_id produces one record, not two.

Key design (from ingest.py's contract):
  - dedupe_key = call.call_id  (the primary key)
  - content_hash  = stable hash of the validated call  (conflict detector)

The two are different. Keying on content_hash would make conflict detection
impossible: a same-call_id/different-content replay would have a different
hash, appear as a "new record," and both versions would be stored. Keying on
call_id makes the conflict a same-key, different-hash case that we can detect.

Semantics:
  incoming                          stored        action
  -----------------------------------------------------------------------
  new call_id                       absent        process, store the record
  same call_id, same content_hash   present       return stored verdict, no recompute
  same call_id, different hash      present       return REVIEW with SYS-CONFLICT

The store does NOT cache the audit's intermediate state. It stores the
finished record — a Verdict plus its content_hash. A replay returns the stored
verdict, not a recomputation. This is what makes the invariant hold: the second
arrival of a call_id can never produce a second audit.

Backends:
  - InMemoryStore: dict, single-process. Default for make run and tests.
  - SQLiteStore: stdlib sqlite3, single-file. For make bench's burst run.
    No aiosqlite dependency; reads/writes are wrapped in asyncio.to_thread
    by the caller (the async worker), not by the store itself — the store
    stays synchronous, the CLI's async path does the threading.

Write-on-completion only:
  - The store never writes a partial record. A worker that crashes mid-call
    leaves no record; a retry processes cleanly.
  - This is the simpler design from the Phase 6 review. The alternative —
    "in-progress" state — is needed only if you want to distinguish
    "never started" from "started but crashed," and for a demo audit tool
    that distinction doesn't matter.
"""

from __future__ import annotations

import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from sentinel.findings import Finding
from sentinel.verdict import Verdict


@dataclass(frozen=True)
class StoredRecord:
    """What the store returns for a hit. The verdict itself plus the
    content_hash that was stored alongside it, so the caller can
    distinguish a same-hash replay from a conflict."""
    call_id: str
    content_hash: str
    verdict: Verdict


class Store(Protocol):
    def get(self, call_id: str) -> StoredRecord | None: ...
    def put(self, record: StoredRecord) -> None: ...
    def lookup_or_store(self, call_id: str, content_hash: str,
                        compute: "callable[[], Verdict]") -> Verdict: ...


class InMemoryStore:
    """Dict-backed store. Not thread-safe on its own — wrap the call in a
    lock if used from multiple threads. The pipeline's async path uses one
    AuditQueue whose workers already serialize via the embedder lock; the
    store's put() can race two workers writing different call_ids without
    corrupting the dict, and races on the same call_id are impossible by
    construction (the queue's seq numbers are unique)."""

    def __init__(self) -> None:
        self._records: dict[str, StoredRecord] = {}
        self._lock = threading.Lock()

    def get(self, call_id: str) -> StoredRecord | None:
        with self._lock:
            return self._records.get(call_id)

    def put(self, record: StoredRecord) -> None:
        with self._lock:
            self._records[record.call_id] = record

    def lookup_or_store(self, call_id: str, content_hash: str,
                        compute) -> Verdict:
        """The whole point of the store: a two-arrival idempotency check.

        If call_id is unknown: run compute(), store the result, return it.
        If call_id is known with the same hash: return the stored verdict.
        If call_id is known with a different hash: return REVIEW with
        SYS-CONFLICT — do NOT call compute(), do NOT overwrite the record.
        """
        with self._lock:
            existing = self._records.get(call_id)
        if existing is None:
            verdict = compute()
            self.put(StoredRecord(call_id=call_id, content_hash=content_hash,
                                  verdict=verdict))
            return verdict
        if existing.content_hash == content_hash:
            return existing.verdict
        return _conflict_verdict(call_id, existing.content_hash, content_hash)


class SQLiteStore:
    """SQLite-backed store. One file. Stdlib only.

    Schema:
        records(call_id TEXT PRIMARY KEY, content_hash TEXT, verdict_json TEXT)

    The verdict is stored as JSON. Loading reconstructs a Verdict with its
    findings. Finding and Evidence are dataclasses, not Pydantic, so the
    serialization is via dataclasses.asdict / a manual reconstructor.
    (If Verdict ever gains a non-serializable field, this breaks; the test
    test_sqlite_round_trip catches it.)
    """

    def __init__(self, path: str | Path = "sentinel.db") -> None:
        self._path = str(path)
        self._lock = threading.Lock()
        with self._conn() as c:
            c.execute(
                "CREATE TABLE IF NOT EXISTS records ("
                "  call_id TEXT PRIMARY KEY,"
                "  content_hash TEXT NOT NULL,"
                "  verdict_json TEXT NOT NULL"
                ")"
            )

    def _conn(self) -> sqlite3.Connection:
        return sqlite3.connect(self._path, isolation_level=None)

    def get(self, call_id: str) -> StoredRecord | None:
        with self._lock, self._conn() as c:
            row = c.execute(
                "SELECT content_hash, verdict_json FROM records WHERE call_id=?",
                (call_id,),
            ).fetchone()
        if row is None:
            return None
        return StoredRecord(
            call_id=call_id,
            content_hash=row[0],
            verdict=_verdict_from_json(row[1]),
        )

    def put(self, record: StoredRecord) -> None:
        with self._lock, self._conn() as c:
            c.execute(
                "INSERT OR REPLACE INTO records (call_id, content_hash, verdict_json) "
                "VALUES (?, ?, ?)",
                (record.call_id, record.content_hash, _verdict_to_json(record.verdict)),
            )

    def lookup_or_store(self, call_id: str, content_hash: str,
                        compute) -> Verdict:
        with self._lock, self._conn() as c:
            row = c.execute(
                "SELECT content_hash, verdict_json FROM records WHERE call_id=?",
                (call_id,),
            ).fetchone()
            if row is None:
                verdict = compute()
                c.execute(
                    "INSERT INTO records (call_id, content_hash, verdict_json) "
                    "VALUES (?, ?, ?)",
                    (call_id, content_hash, _verdict_to_json(verdict)),
                )
                return verdict
            if row[0] == content_hash:
                return _verdict_from_json(row[1])
        return _conflict_verdict(call_id, row[0], content_hash)


def _conflict_verdict(call_id: str, stored_hash: str, incoming_hash: str) -> Verdict:
    return Verdict(
        call_id=call_id,
        status="REVIEW",
        findings=(Finding(
            rule_id="SYS-CONFLICT",
            tier="system",
            status="violation",
            evidence=(),
            confidence=1.0,
            reason=(
                f"same call_id, different content: "
                f"stored={stored_hash[:20]}…, incoming={incoming_hash[:20]}…"
            ),
        ),),
        reason="conflict: same call_id, different content",
    )


# -- verdict serialization (dataclass <-> JSON) ----------------------------

def _verdict_to_json(v: Verdict) -> str:
    import dataclasses
    import json
    return json.dumps(dataclasses.asdict(v), default=str)


def _verdict_from_json(s: str) -> Verdict:
    import json
    from sentinel.findings import Evidence

    payload = json.loads(s)
    findings = tuple(
        Finding(
            rule_id=f["rule_id"],
            tier=f["tier"],
            status=f["status"],
            evidence=tuple(Evidence(**e) for e in f["evidence"]),
            confidence=f["confidence"],
            reason=f["reason"],
        )
        for f in payload["findings"]
    )
    # tier2_skipped is added to Verdict in 6.3 (circuit breaker). Forward-
    # compatible: if the field exists in the payload from a future version,
    # pass it through; if not, default False. Once Verdict gains the field,
    # the same line works unchanged.
    kwargs = {}
    if "tier2_skipped" in payload:
        kwargs["tier2_skipped"] = payload["tier2_skipped"]
    return Verdict(
        call_id=payload["call_id"],
        status=payload["status"],
        findings=findings,
        reason=payload["reason"],
        **kwargs,
    )
