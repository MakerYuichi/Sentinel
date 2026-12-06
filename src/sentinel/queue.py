"""Bounded async queue for the audit pipeline.

The queue is the boundary between "calls coming in" and "workers processing
them." It has three responsibilities:

  1. Bounded buffering: `asyncio.Queue(maxsize=N)`. When full, `put()`
     blocks (backpressure propagates to the producer). `put_or_shed()`
     raises QueueFull immediately — the API-producer policy.
  2. Ordered completion: each put() is assigned a monotonically increasing
     sequence number. Outcomes are keyed by sequence, so the output list is
     sorted by input order regardless of which worker finishes first. This
     is what makes async mode produce byte-identical output to sync mode.
  3. Exactly-once outcome recording: `outcomes[seq] = verdict` is done under
     a lock, first-write-wins. A worker that completes after shutdown has
     already marked REVIEW is dropped (see close()).

This module does NOT include the pipeline. The process_fn is injected. That
keeps the queue testable without spinning up ONNX, and it keeps the store
(6.2) and breaker (6.3) as separate concerns that plug into the same interface.

Threading:
  - The queue itself is asyncio-only (single event loop).
  - `outcomes` is guarded by a `threading.Lock` because `process_fn` may run
    under `asyncio.to_thread` (Tier 2 inference), and the worker records the
    outcome from the thread that finishes.
"""

from __future__ import annotations

import asyncio
import threading
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from sentinel.verdict import Verdict


# Errors the queue retries. Anything outside this set is deterministic and
# goes straight to REVIEW. ValueErrors / KeyErrors / ValidationErrors are
# not transient; retrying them wastes work and delays the REVIEW.
_RETRIABLE = (OSError, ConnectionError, RuntimeError, asyncio.TimeoutError)

# After N attempts, a poison call is marked REVIEW with SYS-WORKER-FAILED.
_MAX_ATTEMPTS = 3


@dataclass(frozen=True)
class QueueItem:
    seq: int
    call_id: str
    payload: Any


@dataclass(frozen=True)
class _Outcome:
    seq: int
    verdict: Verdict
    reason: str  # "completed" | "shutdown" | "worker_failed"


class QueueFull(Exception):
    """put_or_shed() raised this when the queue was full."""


class QueueClosed(Exception):
    """put() raised this after close() started."""


ProcessFn = Callable[[Any], Verdict]


class AuditQueue:
    """Bounded queue with retry and shutdown semantics."""

    def __init__(self, *, maxsize: int = 100, n_workers: int = 2):
        self._q: asyncio.Queue[QueueItem] = asyncio.Queue(maxsize=maxsize)
        self._n_workers = n_workers
        self._closed = False
        self._next_seq = 0
        self._attempts: dict[int, int] = {}
        self._outcomes: dict[int, _Outcome] = {}
        self._outcomes_lock = threading.Lock()
        self._workers: list[asyncio.Task] = []
        self._process_fn: ProcessFn | None = None
        # Phase 6 fix (AI_LOG 056): sentinels-in-a-full-queue race.
        # _stop_event signals workers to exit; _drained fires when the last
        # in-flight _process_one returns.
        self._stop_event = asyncio.Event()
        self._in_flight: set[int] = set()
        self._drained = asyncio.Event()
        self._drained.set()  # initially nothing in flight

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def outcomes(self) -> dict[int, _Outcome]:
        with self._outcomes_lock:
            return dict(self._outcomes)

    def put(self, call_id: str, payload: Any) -> int:
        """Non-blocking enqueue. Raises QueueFull if full.

        This is the CLI producer's policy: fail fast and let the caller's
        retry loop (with await asyncio.sleep) apply backpressure. For the
        API-producer policy (shed load immediately), use put_or_shed().

        Raises QueueClosed if close() has started.

        (An earlier version of this docstring said "blocking when full" —
        inaccurate. The body was always put_nowait; the caller's block-retry
        loop is what produces the blocking *behavior*, not this method.)
        """
        if self._closed:
            raise QueueClosed("queue is closed")
        seq = self._next_seq
        self._q.put_nowait(QueueItem(seq=seq, call_id=call_id, payload=payload))
        self._next_seq += 1
        return seq

    def put_or_shed(self, call_id: str, payload: Any) -> int:
        """Non-blocking enqueue. Raises QueueFull if the queue is full.

        This is the API-producer policy: shed load rather than block.

        Note: the sequence number is consumed only on successful enqueue.
        A QueueFull retry does NOT burn a number, so seqs stay contiguous
        and results_in_order()[i] corresponds to iteration[i] — this is
        what makes async mode output byte-identical to sync mode.
        """
        if self._closed:
            raise QueueClosed("queue is closed")
        seq = self._next_seq
        try:
            self._q.put_nowait(QueueItem(seq=seq, call_id=call_id, payload=payload))
        except asyncio.QueueFull:
            raise QueueFull(f"queue is full (maxsize={self._q.maxsize})") from None
        self._next_seq += 1
        return seq

    def start_workers(self, process_fn: ProcessFn) -> None:
        """Spawn n_workers coroutines. Must be called from within an event loop."""
        self._process_fn = process_fn
        self._workers = [
            asyncio.create_task(self._worker_loop(i))
            for i in range(self._n_workers)
        ]

    async def _worker_loop(self, worker_id: int) -> None:
        assert self._process_fn is not None
        while not self._stop_event.is_set():
            try:
                item = self._q.get_nowait()
            except asyncio.QueueEmpty:
                # Yield to other tasks (including the producer in _run_async
                # and other workers) before spinning again.
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=0.005)
                    return  # stop_event fired
                except asyncio.TimeoutError:
                    continue
            try:
                await self._process_one(item)
            finally:
                self._q.task_done()

    async def _process_one(self, item: QueueItem) -> None:
        assert self._process_fn is not None
        self._in_flight.add(item.seq)
        self._drained.clear()
        try:
            attempts = self._attempts.get(item.seq, 0) + 1
            self._attempts[item.seq] = attempts
            try:
                # process_fn is synchronous and CPU-bound (Tier 1 + ONNX
                # Tier 2). Run it in a worker thread so N worker tasks
                # actually overlap; the embedder/breaker/store locks
                # serialize the shared mutable state. Without to_thread
                # the whole audit blocks the event loop and --workers is
                # cosmetic.
                maybe = await asyncio.to_thread(
                    self._process_fn, item.payload,
                )
                if isinstance(maybe, Awaitable):
                    verdict = await maybe
                else:
                    verdict = maybe
                self._record(item.seq, verdict, reason="completed")
            except _RETRIABLE as e:
                if attempts >= _MAX_ATTEMPTS:
                    self._record(
                        item.seq,
                        _failed_verdict(item.call_id, f"{type(e).__name__}: {e}"),
                        reason="worker_failed",
                    )
                else:
                    # Re-enqueue for retry. Bounded retry with a small sleep
                    # loop: if the queue stays full (producer outpaces workers
                    # or we're shutting down), give up after a few attempts
                    # and mark worker_failed rather than crash the worker.
                    requeued = False
                    for _ in range(10):  # 10ms total
                        try:
                            self._q.put_nowait(item)
                            requeued = True
                            break
                        except asyncio.QueueFull:
                            await asyncio.sleep(0.001)
                    if not requeued:
                        self._record(
                            item.seq,
                            _failed_verdict(
                                item.call_id,
                                f"retry requeue failed after {_MAX_ATTEMPTS} "
                                f"attempts: queue full",
                            ),
                            reason="worker_failed",
                        )
            except Exception as e:
                self._record(
                    item.seq,
                    _failed_verdict(item.call_id, f"{type(e).__name__}: {e}"),
                    reason="worker_failed",
                )
        finally:
            self._in_flight.discard(item.seq)
            if not self._in_flight:
                self._drained.set()

    def _record(self, seq: int, verdict: Verdict, *, reason: str) -> None:
        with self._outcomes_lock:
            if seq in self._outcomes:
                # First-write-wins. A late completion after shutdown REVIEW
                # is dropped, so the shutdown verdict stands.
                return
            self._outcomes[seq] = _Outcome(seq=seq, verdict=verdict, reason=reason)

    async def close(self, *, timeout: float = 30.0) -> None:
        """Graceful shutdown.

        1. Stop accepting new puts.
        2. Wait for all enqueued items to be processed (`_q.join()`).
        3. Wait for in-flight work to drain.
        4. Signal workers to stop and cancel any remaining.
        5. For any seq without an outcome, record REVIEW with SYS-SHUTDOWN.

        Phase 6 fix (AI_LOG 056): sentinels dropped when queue full, so
        workers never exit and close() hangs. Replaced with an
        asyncio.Event (`_drained`) that fires when the last in-flight
        _process_one returns, plus explicit cancel of workers afterwards.

        AI_LOG 057 fix: close() previously never drained `_q`, so any item
        still enqueued when close() ran was abandoned and marked
        SYS-SHUTDOWN with call_id=None. That produced 14 spurious REVIEWs
        in async mode. `_q.join()` blocks until every enqueued item has
        been processed (task_done called). Items genuinely still in flight
        at timeout still become SYS-SHUTDOWN, but that's the only case.
        """
        self._closed = True
        # Drain the queue: wait for all enqueued items to be task_done()'d.
        # This is what makes async mode byte-identical to sync — every call
        # the producer enqueued gets a real outcome before shutdown.
        try:
            await asyncio.wait_for(self._q.join(), timeout=timeout)
        except asyncio.TimeoutError:
            pass
        # Wait for any last in-flight work.
        try:
            await asyncio.wait_for(self._drained.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            pass
        # Signal workers to stop and cancel.
        self._stop_event.set()
        for w in self._workers:
            w.cancel()
        if self._workers:
            await asyncio.gather(*self._workers, return_exceptions=True)
        # Anything still unrecorded gets SYS-SHUTDOWN.
        for seq in range(self._next_seq):
            with self._outcomes_lock:
                if seq in self._outcomes:
                    continue
            self._record(
                seq,
                _shutdown_verdict(None, "queue closed before completion"),
                reason="shutdown",
            )

    def results_in_order(self) -> list[_Outcome]:
        """Return outcomes sorted by input sequence. This is what makes
        async mode byte-identical to sync mode."""
        with self._outcomes_lock:
            return sorted(self._outcomes.values(), key=lambda o: o.seq)


def _failed_verdict(call_id: str, reason: str) -> Verdict:
    from sentinel.findings import Finding
    return Verdict(
        call_id=call_id,
        status="REVIEW",
        findings=(Finding(
            rule_id="SYS-WORKER-FAILED",
            tier="system",
            status="violation",
            evidence=(),
            confidence=1.0,
            reason=reason,
        ),),
        reason=f"worker failed: {reason}",
    )


def _shutdown_verdict(call_id: str | None, reason: str) -> Verdict:
    from sentinel.findings import Finding
    return Verdict(
        call_id=call_id,
        status="REVIEW",
        findings=(Finding(
            rule_id="SYS-SHUTDOWN",
            tier="system",
            status="violation",
            evidence=(),
            confidence=1.0,
            reason=reason,
        ),),
        reason=f"shutdown: {reason}",
    )
