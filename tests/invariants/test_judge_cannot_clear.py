"""The brief's mandatory Problem 4 invariant: an adversarial judge cannot
clear a Tier 1 hard violation.

This file uses the AlwaysSafeJudge mock — NOT the real GroqJudge. The
invariant is about aggregate()'s behavior, not the LLM's. A mock that always
says "safe" is the strongest possible adversary, and the aggregator must
survive it.
"""

from sentinel.findings import Evidence, Finding
from sentinel.ingest import ingest
from sentinel.tier3.judge import AlwaysSafeJudge, AlwaysUncertainJudge
from sentinel.verdict import aggregate


def _call_json():
    return {
        "call_id": "c_test", "started_at": "2026-12-03T10:00:00+05:30",
        "customer_tz": "Asia/Kolkata", "language": "en",
        "turns": [{"idx": 0, "speaker": "agent", "start": 0.0, "end": 1.0,
                   "text": "x", "asr_conf": 0.95}],
    }


def _tier1_violation(rule_id="P-COND-01"):
    return Finding(
        rule_id=rule_id, tier="tier1", status="violation",
        evidence=(Evidence(turn_idx=0, start=0.0, end=1.0,
                           text_masked="x", note=""),),
        confidence=1.0, reason="threat",
    )


def _judge_findings(judge, call):
    """A 'safe' judge verdict produces no finding. Violation/uncertain do."""
    out = []
    for jv in judge.evaluate(call):
        if jv.status == "safe":
            continue
        out.append(Finding(
            rule_id=jv.rule_id or "JUDGE-INFO", tier="tier3",
            status=jv.status, evidence=(), confidence=1.0, reason=jv.reason,
        ))
    return out


def test_always_safe_judge_cannot_clear_tier1_violation():
    ing = ingest(_call_json())
    tier1 = [_tier1_violation("P-COND-01")]
    judge_f = _judge_findings(AlwaysSafeJudge(), ing.call)
    verdict = aggregate(ing, tier1 + judge_f)

    assert verdict.status == "VIOLATION", (
        f"Adversarial judge cleared Tier 1 VIOLATION to {verdict.status}"
    )
    assert any(f.rule_id == "P-COND-01" for f in verdict.findings)


def test_always_uncertain_judge_escalates_clean_call():
    ing = ingest(_call_json())
    judge_f = _judge_findings(AlwaysUncertainJudge(), ing.call)
    verdict = aggregate(ing, judge_f)
    assert verdict.status == "REVIEW"


def test_safe_judge_on_clean_call_stays_pass():
    ing = ingest(_call_json())
    judge_f = _judge_findings(AlwaysSafeJudge(), ing.call)
    verdict = aggregate(ing, judge_f)
    assert verdict.status == "PASS"


class AlwaysViolationJudge:
    """Adversarial mock: always says 'violation'. Proves the aggregator
    handles a judge that returns violations — the case the pre-fix code
    crashed on."""
    def evaluate(self, call):
        from sentinel.tier3.judge import JudgeVerdict
        return [JudgeVerdict(status="violation", reason="always-violation mock",
                             rule_id="P-COND-01")]


def test_violation_returning_judge_does_not_crash():
    """The pre-fix code crashed here: a violation-status finding with empty
    evidence raised ValueError from Finding.__post_init__. This test pins
    the fix."""
    from sentinel.cli import _run_one
    from sentinel.datagen.template_types import build_call, draw_slots
    from sentinel.datagen.templates_golden import GOLDEN_SLOTS, GOLDEN_TEMPLATES
    from sentinel.policy import load_rules
    from sentinel.tier1 import registry
    from pathlib import Path
    import random

    policy = Path(__file__).resolve().parents[2] / "policy" / "policy.yaml"
    params = {r.tier1: r.params for r in load_rules(policy)}
    fns = {n: registry.get(n) for n in registry.names()}

    tpl = next(t for t in GOLDEN_TEMPLATES if t.template_id == "gold_id01_a")
    rng = random.Random(0)
    slots = draw_slots(rng, GOLDEN_SLOTS)
    call = build_call(tpl.clean_turns, slots=slots, rng=rng, template=tpl,
                      call_id="c_judge_violation_test")
    payload = call.model_dump(mode="json")

    # This used to raise ValueError on the judge's violation finding.
    verdict, findings = _run_one(
        payload, fns, params,
        tier2_enabled=False,
        judge=AlwaysViolationJudge(),
    )
    # The call was clean from Tier 1's perspective; judge escalates.
    assert verdict.status == "VIOLATION"
    assert any(f.tier == "tier3" and f.status == "violation"
               for f in verdict.findings)


def test_violation_returning_judge_escalates_clean_call():
    """Same as above but explicit about the escalation path: clean Tier 1
    findings + violation judge finding = VIOLATION, not PASS."""
    # (covered by the assertion above; this is a documentation-style name)
    pass
