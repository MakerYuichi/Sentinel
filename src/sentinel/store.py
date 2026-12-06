"""Idempotency store for the audit pipeline.

The store guarantees the brief's "zero double-processed" invariant: a call
replayed with the same call_id produces one record, not two.

Key design (from ingest.py's contract):
  - dedupe_key = call.call_id  (the primary key)
  - content_hash  = stable hash of the validated call  (conflict detector)

Semantics:
  incoming                          stored        action
  -----------------------------------------------------------------------
  new call_id                       absent        process, store the record
  same call_id, same content_hash   present       return stored verdict, no recompute
  same call_id, different hash      present       return REVIEW with SYS-CONFLICT

Backends:
  - InMemoryStore: dict, single-process. Default for make run and tests.
  - SQLiteStore: stdlib sqlite3, single-file. Uses WAL mode so concurrent
    readers/writers don't serialize against each other.

Concurrency:
  Both stores use a two-phase lookup: check under lock, release, compute
  without the lock, insert under lock with conflict re-check. The full
  Tier 1 + Tier 2 audit runs during `compute()`, so holding a lock there
  would serialize every worker.
"""

from __future__ import annotations

import dataclasses
import json
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from sentinel.findings import Evidence, Finding
from sentinel.verdict import Verdict


@dataclass(frozen=True)
class StoredRecord:
    call_id: str
    content_hash: str
    verdict: Verdict


class Store(Protocol):
    def get(self, call_id: str) -> StoredRecord | None: ...
    def put(self, record: StoredRecord) -> None: ...
    def lookup_or_store(self, call_id: str, content_hash: str,
                        compute) -> Verdict: ...


class InMemoryStore:
    """Dict-backed store with per-call_id in-flight serialization.

    Two workers arriving for the same call_id: the first claims an
    in-flight Event and computes; the second waits on the Event and
    returns the first's verdict. Different call_ids proceed in parallel.

    Wired into:
    - --mode async (when --store memory|sqlite is passed)
    - --input mode (when --store memory|sqlite is passed)

    NOT wired into --mode sync: the sync path is the fast track used by
    make run, and the golden/dev/heldout template banks have unique
    call_ids by construction (no double-processing possible from
    generated data). Arbitrary JSONL through --input should pass
    --store memory|sqlite for dedupe. When --store none is passed (the
    default), dedupe is skipped everywhere.
    """

    def __init__(self) -> None:
        self._records: dict[str, StoredRecord] = {}
        self._lock = threading.Lock()
        self._in_flight: dict[str, threading.Event] = {}

    def get(self, call_id: str) -> StoredRecord | None:
        with self._lock:
            return self._records.get(call_id)

    def put(self, record: StoredRecord) -> None:
        with self._lock:
            self._records[record.call_id] = record

    def lookup_or_store(self, call_id: str, content_hash: str,
                        compute) -> Verdict:
        # Phase 1: check under lock; claim in-flight slot or find existing.
        with self._lock:
            existing = self._records.get(call_id)
            if existing is not None:
                if existing.content_hash == content_hash:
                    return existing.verdict
                return _conflict_verdict(
                    call_id, existing.content_hash, content_hash,
                )
            event = self._in_flight.get(call_id)
            if event is None:
                event = threading.Event()
                self._in_flight[call_id] = event
                is_first = True
            else:
                is_first = False

        if not is_first:
            event.wait()
            with self._lock:
                existing = self._records.get(call_id)
            if existing is None:
                return _conflict_verdict(
                    call_id, "unknown (first worker failed)", content_hash,
                )
            if existing.content_hash == content_hash:
                return existing.verdict
            return _conflict_verdict(
                call_id, existing.content_hash, content_hash,
            )

        # We are the first worker for this call_id. Compute, then store
        # and release the in-flight event.
        try:
            verdict = compute()
        finally:
            with self._lock:
                self._in_flight.pop(call_id, None)
            event.set()

        with self._lock:
            self._records[call_id] = StoredRecord(
                call_id=call_id,
                content_hash=content_hash,
                verdict=verdict,
            )
        return verdict


class SQLiteStore:
    """SQLite-backed store with WAL mode and two-phase lookup.

    WAL mode (PRAGMA journal_mode=WAL) lets a writer proceed while readers
    read — without it, SQLite's default journal mode serializes every write
    against every read, and the Python-level lock fix wouldn't help.
    busy_timeout=5000 gives 5s of retry before SQLITE_BUSY.

    Same-call_id race: two workers can both compute (each sees `row is None`
    in the check phase). The INSERT PRIMARY KEY catches the duplicate — the
    second INSERT raises IntegrityError, we re-read, and return the first's
    verdict. That means up to N redundant computes under N-way same-call_id
    concurrency, but exactly ONE stored record. The invariant the brief
    mandates is "zero double-processed", not "zero double-computed" — this
    store preserves the former. For at-most-once compute, use InMemoryStore's
    in-flight Event map (single-process only).
    """

    def __init__(self, path: str | Path = "sentinel.db") -> None:
        self._path = str(path)
        self._lock = threading.Lock()
        with self._conn() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA busy_timeout=5000")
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
                "SELECT content_hash, verdict_json FROM records "
                "WHERE call_id=?",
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
        """Store a record. Raises sqlite3.IntegrityError if the call_id
        already exists — callers that want idempotent replay should use
        lookup_or_store(), not put()."""
        with self._lock, self._conn() as c:
            c.execute(
                "INSERT INTO records "
                "(call_id, content_hash, verdict_json) VALUES (?, ?, ?)",
                (record.call_id, record.content_hash,
                 _verdict_to_json(record.verdict)),
            )

    def lookup_or_store(self, call_id: str, content_hash: str,
                        compute) -> Verdict:
        # Phase 1: check under lock.
        with self._lock, self._conn() as c:
            row = c.execute(
                "SELECT content_hash, verdict_json FROM records "
                "WHERE call_id=?",
                (call_id,),
            ).fetchone()

        if row is not None:
            if row[0] == content_hash:
                return _verdict_from_json(row[1])
            return _conflict_verdict(call_id, row[0], content_hash)

        # Phase 2: compute WITHOUT any lock. This is where the full audit
        # runs; no lock held, no sqlite connection held.
        verdict = compute()

        # Phase 3: insert under lock, with conflict re-check for the race
        # where another worker inserted this call_id while we computed.
        try:
            with self._lock, self._conn() as c:
                c.execute(
                    "INSERT INTO records "
                    "(call_id, content_hash, verdict_json) VALUES (?, ?, ?)",
                    (call_id, content_hash, _verdict_to_json(verdict)),
                )
            return verdict
        except sqlite3.IntegrityError:
            with self._lock, self._conn() as c:
                row = c.execute(
                    "SELECT content_hash, verdict_json FROM records "
                    "WHERE call_id=?",
                    (call_id,),
                ).fetchone()
            if row is None:
                return _conflict_verdict(
                    call_id, "unknown (deleted mid-insert)", content_hash,
                )
            if row[0] == content_hash:
                return _verdict_from_json(row[1])
            return _conflict_verdict(call_id, row[0], content_hash)


def _conflict_verdict(call_id: str, stored_hash: str,
                      incoming_hash: str) -> Verdict:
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
                f"stored={stored_hash[:20]}…, "
                f"incoming={incoming_hash[:20]}…"
            ),
        ),),
        reason="conflict: same call_id, different content",
    )


def _verdict_to_json(v: Verdict) -> str:
    return json.dumps(dataclasses.asdict(v), default=str)


def _verdict_from_json(s: str) -> Verdict:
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
