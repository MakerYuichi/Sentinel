"""Chaos test: a worker that raises on every call must NOT crash the pipeline.

Fail-closed design: worker exceptions after the retry cap become REVIEW
with SYS-WORKER-FAILED. The queue keeps going; the other calls complete.
"""

import asyncio
import pytest
from sentinel.queue import AuditQueue
from sentinel.verdict import Verdict


@pytest.mark.asyncio
async def test_worker_exception_marks_review_after_retry_cap():
    calls = {"n": 0}
    def always_raises(payload):
        calls["n"] += 1
        raise RuntimeError("simulated worker crash")

    aq = AuditQueue(maxsize=10, n_workers=1)
    aq.start_workers(always_raises)
    aq.put_or_shed("c_1", {"call_id": "c_1"})
    await aq.close(timeout=5.0)

    outcomes = aq.results_in_order()
    assert len(outcomes) == 1
    assert outcomes[0].verdict.status == "REVIEW"
    assert any(f.rule_id == "SYS-WORKER-FAILED"
               for f in outcomes[0].verdict.findings), (
        f"expected SYS-WORKER-FAILED; got findings="
        f"{[f.rule_id for f in outcomes[0].verdict.findings]}"
    )
    # Retry cap: at most 3 attempts
    assert calls["n"] <= 3, f"attempts={calls['n']} > retry cap 3"


@pytest.mark.asyncio
async def test_worker_failure_does_not_block_other_calls():
    """One failing call, one successful call — the successful one still
    completes."""
    def fail_on_first(payload):
        if payload.get("call_id") == "bad":
            raise RuntimeError("boom")
        return Verdict(call_id=payload["call_id"], status="PASS",
                       findings=(), reason="")

    aq = AuditQueue(maxsize=10, n_workers=2)
    aq.start_workers(fail_on_first)
    aq.put_or_shed("bad", {"call_id": "bad"})
    aq.put_or_shed("good", {"call_id": "good"})
    await aq.close(timeout=5.0)

    outcomes = aq.results_in_order()
    statuses = {o.verdict.call_id: o.verdict.status for o in outcomes}
    assert statuses.get("good") == "PASS"
    assert statuses.get("bad") == "REVIEW"
