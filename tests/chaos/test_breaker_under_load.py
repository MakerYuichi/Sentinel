"""Chaos test: slow Tier 2 under async-queue load — the breaker's real claim.

The claim under test: "slow Tier 2 never loses or clears a call." Concretely:

  1. While Tier 2 inference is slow, the breaker opens and affected calls
     degrade to REVIEW (tier2_skipped), never PASS.
  2. After the reset timeout the breaker half-opens, the probe succeeds,
     and the breaker closes — later calls audit normally again.
  3. Every enqueued call produces exactly one outcome (zero dropped work).

Unit tests cover the breaker state machine; this test covers the claim
end-to-end through AuditQueue + _run_one + CircuitBreaker, which is what
the 35-point correctness pillar actually rests on.
"""

import asyncio
import random
import time

import pytest

import sentinel.tier2.detector as tier2_detector
from sentinel.breaker import CircuitBreaker
from sentinel.cli import _run_one
from sentinel.datagen.template_types import build_call, draw_slots, render_variants
from sentinel.datagen.templates_golden import GOLDEN_SLOTS, GOLDEN_TEMPLATES
from sentinel.policy import load_rules
from sentinel.queue import AuditQueue
from sentinel.tier1 import registry
from pathlib import Path


POLICY_PATH = Path(__file__).resolve().parents[2] / "policy" / "policy.yaml"

# Timing budget: fake "slow" inference sleeps 0.12s against a 0.05s slow
# threshold, so every slow call records a failure. Three consecutive
# failures open the breaker. reset_timeout is 1.0s so the open window is
# wide enough to observe deterministically, then we wait it out.
SLOW_SLEEP_S = 0.12
SLOW_THRESHOLD_S = 0.05
FAIL_THRESHOLD = 3
RESET_TIMEOUT_S = 1.0
N_SLOW_CALLS = 10
N_RECOVERY_CALLS = 4


@pytest.fixture(scope="module")
def det():
    rules = load_rules(POLICY_PATH)
    params = {r.tier1: r.params for r in rules}
    fns = {n: registry.get(n) for n in registry.names()}
    return fns, params


def _clean_payloads(n: int) -> list[dict]:
    """n clean-call payloads that PASS when Tier 2 returns no findings."""
    tpl = next(t for t in GOLDEN_TEMPLATES if t.variants in ("both", "clean"))
    turns = dict(render_variants(tpl))["clean"]
    out = []
    for i in range(n):
        rng = random.Random(1000 + i)
        slots = draw_slots(rng, GOLDEN_SLOTS)
        call = build_call(turns, slots=slots, rng=rng, template=tpl,
                          call_id=f"breaker_{i}")
        out.append(call.model_dump(mode="json"))
    return out


async def _wait_outcomes(aq: AuditQueue, n: int, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while len(aq.results_in_order()) < n:
        if time.monotonic() > deadline:
            raise AssertionError(
                f"timed out waiting for {n} outcomes, have "
                f"{len(aq.results_in_order())}"
            )
        await asyncio.sleep(0.01)


async def test_slow_tier2_opens_breaker_and_recovers(det, monkeypatch):
    fns, params = det
    state = {"slow": True}

    def fake_detect_semantic(call, **kwargs):
        if state["slow"]:
            time.sleep(SLOW_SLEEP_S)
        return []

    monkeypatch.setattr(tier2_detector, "detect_semantic", fake_detect_semantic)

    breaker = CircuitBreaker(
        fail_threshold=FAIL_THRESHOLD,
        reset_timeout_s=RESET_TIMEOUT_S,
        slow_threshold_s=SLOW_THRESHOLD_S,
    )

    aq = AuditQueue(maxsize=16, n_workers=2)

    def process_one(payload):
        return _run_one(payload, fns, params,
                        tier2_enabled=True, breaker=breaker)[0]

    aq.start_workers(process_one)

    # Phase 1: all Tier 2 calls are slow. The first few complete (PASS —
    # they ran Tier 2 and got no findings); once 3 consecutive slow records
    # land, the breaker opens and the rest degrade to REVIEW.
    for i, payload in enumerate(_clean_payloads(N_SLOW_CALLS)):
        aq.put_or_shed(f"slow_{i}", payload)
    await _wait_outcomes(aq, N_SLOW_CALLS)

    phase1 = aq.results_in_order()
    assert all(o.reason == "completed" for o in phase1), (
        "no call may be dropped or worker-failed under breaker load"
    )
    skipped = [o for o in phase1 if o.verdict.tier2_skipped]
    assert skipped, "breaker never opened — slow Tier 2 was not detected"
    for o in skipped:
        assert o.verdict.status != "PASS", (
            f"call {o.verdict.call_id} PASSED with Tier 2 skipped — "
            "fail-closed violated"
        )
    assert breaker.state.value == "open", (
        f"expected breaker open after slow phase, got {breaker.state.value}"
    )

    # Phase 2: Tier 2 is fast again. Wait out the reset timeout so the
    # breaker half-opens; the single probe succeeds and closes it.
    state["slow"] = False
    await asyncio.sleep(RESET_TIMEOUT_S + 0.2)

    for i, payload in enumerate(_clean_payloads(N_RECOVERY_CALLS)):
        aq.put_or_shed(f"fast_{i}", payload)
    await _wait_outcomes(aq, N_SLOW_CALLS + N_RECOVERY_CALLS)
    await aq.close(timeout=10.0)

    all_outcomes = aq.results_in_order()
    assert len(all_outcomes) == N_SLOW_CALLS + N_RECOVERY_CALLS
    assert all(o.reason == "completed" for o in all_outcomes)

    # The probe + subsequent calls ran Tier 2 normally: clean calls PASS
    # again and nothing is tier2_skipped after recovery.
    tail = all_outcomes[N_SLOW_CALLS:]
    assert all(o.verdict.status == "PASS" for o in tail), (
        f"post-recovery calls did not return to PASS: "
        f"{[o.verdict.status for o in tail]}"
    )
    assert not any(o.verdict.tier2_skipped for o in tail)
    assert breaker.state.value == "closed", (
        f"breaker did not recover to closed, got {breaker.state.value}"
    )
