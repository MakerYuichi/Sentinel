"""Invariant: queue shutdown loses nothing. Every enqueued call gets an
outcome — completed, worker_failed, or shutdown. None vanish.
"""

import asyncio
import pytest
from sentinel.queue import AuditQueue
from sentinel.verdict import Verdict


@pytest.mark.asyncio
async def test_shutdown_records_every_enqueued_call():
    aq = AuditQueue(maxsize=100, n_workers=2)
    def fast(payload):
        return Verdict(call_id=payload["id"], status="PASS", findings=(), reason="")
    aq.start_workers(fast)

    n = 50
    for i in range(n):
        aq.put(f"c_{i}", {"id": f"c_{i}"})
    await aq.close(timeout=10.0)

    outcomes = aq.results_in_order()
    assert len(outcomes) == n, (
        f"expected {n} outcomes, got {len(outcomes)} — {n - len(outcomes)} "
        f"calls were dropped on shutdown"
    )
    for o in outcomes:
        assert o.reason in ("completed", "worker_failed", "shutdown")


@pytest.mark.asyncio
async def test_immediate_shutdown_still_records_everything():
    """Close immediately after puts — workers may not have started.
    Every call must still have an outcome (likely SYS-SHUTDOWN)."""
    aq = AuditQueue(maxsize=100, n_workers=0)  # no workers at all
    for i in range(10):
        aq.put_or_shed(f"c_{i}", {"id": f"c_{i}"})
    await aq.close(timeout=0.1)
    outcomes = aq.results_in_order()
    assert len(outcomes) == 10
    assert all(o.reason == "shutdown" for o in outcomes)
