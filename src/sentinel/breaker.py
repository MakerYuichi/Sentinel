"""Circuit breaker for the Tier 2 semantic detector.

Tier 2 inference is CPU-bound, synchronous ONNX. It cannot be interrupted
from outside. The breaker's protection is therefore **forward-looking**: it
measures the latency and error rate of *completed* Tier 2 calls, and once
enough of them are slow or failing, it opens and skips Tier 2 on *subsequent*
calls.

States:

    CLOSED    -> normal. Tier 2 runs on every call. Slow/failed calls count
                 toward the fail_threshold.
    OPEN      -> Tier 2 is skipped. Verdict gets tier2_skipped=True, forcing
                 aggregate() to fail closed to REVIEW. After reset_timeout
                 seconds, transitions to HALF_OPEN.
    HALF_OPEN -> one probe call runs Tier 2. Success -> CLOSED. Failure ->
                 back to OPEN, reset_timeout restarts.

What counts as a failure:
  - A call whose Tier 2 latency exceeds `slow_threshold_s` (default 2.0s)
  - An exception raised by detect_semantic

Both are recorded through `record(elapsed, failed=...)`. The breaker opens
after `fail_threshold` consecutive failures.

What the breaker cannot do (documented limit):
  - Interrupt an in-progress call. A hung ONNX inference still burns CPU
    until it completes. The breaker only stops *future* calls from
    running Tier 2.

Thread-safety:
  All state transitions are under a `threading.Lock`. `record()` and
  `should_skip()` are called from worker threads (asyncio.to_thread), so
  the lock is required.
"""

from __future__ import annotations

import threading
import time
from enum import Enum


class State(str, Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreaker:
    """Tier 2 circuit breaker with measure-after-call semantics."""

    def __init__(
        self,
        *,
        fail_threshold: int = 3,
        reset_timeout_s: float = 30.0,
        slow_threshold_s: float = 2.0,
        half_open_max_calls: int = 1,
    ) -> None:
        self._fail_threshold = fail_threshold
        self._reset_timeout = reset_timeout_s
        self._slow_threshold = slow_threshold_s
        self._half_open_max = half_open_max_calls
        self._lock = threading.Lock()
        self._state = State.CLOSED
        self._consecutive_fails = 0
        self._opened_at: float = 0.0
        self._half_open_attempts = 0

    @property
    def state(self) -> State:
        with self._lock:
            self._maybe_half_open_locked()
            return self._state

    @property
    def slow_threshold_s(self) -> float:
        return self._slow_threshold

    def should_skip(self) -> bool:
        """Return True if the caller should NOT run Tier 2 on this call.

        Called before invoking detect_semantic. In OPEN: skip.
        In HALF_OPEN: allow one probe (returns False once), then skip until
        the probe records.
        """
        with self._lock:
            self._maybe_half_open_locked()
            if self._state is State.OPEN:
                return True
            if self._state is State.HALF_OPEN:
                if self._half_open_attempts < self._half_open_max:
                    self._half_open_attempts += 1
                    return False
                return True
            return False

    def record(self, elapsed_s: float, *, failed: bool = False) -> None:
        """Record the outcome of one Tier 2 call.

        `failed=True` is set when detect_semantic raised. Slow calls
        (elapsed > slow_threshold) count as failures even if the call
        returned normally.
        """
        with self._lock:
            self._maybe_half_open_locked()

            if self._state is State.HALF_OPEN:
                # Probe outcome: success closes, failure re-opens.
                if failed or elapsed_s > self._slow_threshold:
                    self._open_locked()
                else:
                    self._close_locked()
                return

            if self._state is State.OPEN:
                # Should not happen — should_skip() should have prevented
                # the call. Ignore to be safe.
                return

            # CLOSED
            if failed or elapsed_s > self._slow_threshold:
                self._consecutive_fails += 1
                if self._consecutive_fails >= self._fail_threshold:
                    self._open_locked()
            else:
                # Reset on success.
                self._consecutive_fails = 0

    def _maybe_half_open_locked(self) -> None:
        if (self._state is State.OPEN
                and time.monotonic() - self._opened_at >= self._reset_timeout):
            self._state = State.HALF_OPEN
            self._half_open_attempts = 0

    def _open_locked(self) -> None:
        self._state = State.OPEN
        self._opened_at = time.monotonic()
        self._consecutive_fails = 0
        self._half_open_attempts = 0

    def _close_locked(self) -> None:
        self._state = State.CLOSED
        self._consecutive_fails = 0
        self._half_open_attempts = 0
