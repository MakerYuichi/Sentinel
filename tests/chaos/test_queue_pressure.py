"""Chaos test: full queue applies backpressure, doesn't lose calls."""

import asyncio
import pytest
from sentinel.queue import AuditQueue, QueueFull
from sentinel.verdict import Verdict


@pytest.mark.asyncio
async def test_full_queue_raises_queuefull():
    aq = AuditQueue(maxsize=2, n_workers=0)  # no workers — nothing drains
    aq.put_or_shed("a", {})
    aq.put_or_shed("b", {})
    with pytest.raises(QueueFull):
        aq.put_or_shed("c", {})


@pytest.mark.asyncio
async def test_put_blocks_until_space():
    """put() (blocking) on a full queue must eventually succeed after a
    worker drains an item."""
    aq = AuditQueue(maxsize=1, n_workers=1)
    processed = []
    async def slow_process(payload):
        await asyncio.sleep(0.05)
        processed.append(payload)
        return Verdict(call_id=payload["id"], status="PASS", findings=(), reason="")

    aq.start_workers(lambda p: slow_process(p))
    aq.put("a", {"id": "a"})
    # Second put blocks; run it in a task to unblock the producer
    put_task = asyncio.create_task(asyncio.to_thread(aq.put, "b", {"id": "b"}))
    await asyncio.sleep(0.1)  # let worker process "a" and free the slot
    await put_task
    await aq.close(timeout=5.0)
    assert len(aq.results_in_order()) == 2
