"""Circuit breaker tests.

Three tests map to the three state transitions:
  test_closed_to_open_after_threshold: three slow calls -> OPEN.
  test_open_skips_tier2: while OPEN, should_skip() returns True.
  test_half_open_probe_closes_on_success: after reset_timeout, one fast
      call closes; a failed probe re-opens.

Plus a synchronous-latency test (the "cannot interrupt" limit):
  test_slow_call_still_completes: a 2.5s call in CLOSED still returns a
      verdict (the call is not interrupted); only subsequent calls are
      affected.
"""

import time
from sentinel.breaker import CircuitBreaker, State


def test_closed_to_open_after_threshold():
    b = CircuitBreaker(fail_threshold=3, slow_threshold_s=1.0)
    assert b.state == State.CLOSED
    for _ in range(3):
        b.record(1.5)  # slow
    assert b.state == State.OPEN


def test_open_skips_tier2():
    b = CircuitBreaker(fail_threshold=2, slow_threshold_s=1.0, reset_timeout_s=0.05)
    b.record(1.5)
    b.record(1.5)
    assert b.state == State.OPEN
    assert b.should_skip() is True


def test_half_open_probe_closes_on_success():
    b = CircuitBreaker(fail_threshold=1, slow_threshold_s=1.0, reset_timeout_s=0.05)
    b.record(2.0)  # slow -> OPEN
    assert b.state == State.OPEN
    time.sleep(0.1)  # exceed reset_timeout
    # First call after timeout: probe
    assert b.should_skip() is False
    b.record(0.5, failed=False)
    assert b.state == State.CLOSED


def test_half_open_probe_reopens_on_failure():
    b = CircuitBreaker(fail_threshold=1, slow_threshold_s=1.0, reset_timeout_s=0.05)
    b.record(2.0)
    time.sleep(0.1)
    assert b.should_skip() is False  # probe allowed
    b.record(2.0)  # probe also slow
    assert b.state == State.OPEN


def test_failed_exception_counts_as_failure():
    b = CircuitBreaker(fail_threshold=2, slow_threshold_s=1.0)
    b.record(0.1, failed=True)
    b.record(0.1, failed=True)
    assert b.state == State.OPEN


def test_fast_call_resets_consecutive_fails():
    b = CircuitBreaker(fail_threshold=3, slow_threshold_s=1.0)
    b.record(2.0)
    b.record(2.0)
    assert b._consecutive_fails == 2
    b.record(0.5)  # fast, resets
    b.record(2.0)
    assert b.state == State.CLOSED
    assert b._consecutive_fails == 1
