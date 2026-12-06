"""Hand-computed metrics tests for cli._counts_per_rule, _counts_cross_rule,
and _confusion_counts, plus the taxonomy-vs-detector pin and the aggregator-
precedence pin.

These are the never-cut tests from the Phase 3 checklist. They assert counts
against numbers a human can verify by eye, and they pin:

  1. _counts_per_rule branches (TP / FP / FN / declared_gap / declared_fp)
  2. _counts_cross_rule (clean and violating cross-rule fires)
  3. _confusion_counts across all reachable expected->predicted cells
  4. taxonomy.RuleMeta.emits_status against what the detector actually emits
  5. aggregate()'s status against verdict.status_from_statuses()
"""

import random

import pytest

from sentinel.cli import (_confusion_counts, _counts_cross_rule,
                          _counts_per_rule, _tier1_miss_split)
from sentinel.datagen.taxonomy import ViolationType, by_rule_id, expected_verdict_status
from sentinel.datagen.template_types import CallTemplate, build_call, draw_slots
from sentinel.findings import Evidence, Finding
from sentinel.ingest import ingest
from sentinel.verdict import aggregate, status_from_statuses
from sentinel.policy import load_rules


POLICY_PATH = __import__("pathlib").Path(__file__).resolve().parents[2] / "policy" / "policy.yaml"


# ---------------------------------------------------------------------------
# Fixtures and helpers
# ---------------------------------------------------------------------------

def _tpl(template_id, violates: ViolationType, *, variants="both",
         known_fp=(), known_gap=(), expected_rules=None):
    rid = violates.value.rule_id
    return CallTemplate(
        template_id=template_id,
        violates_rule=violates,
        expected_rules=expected_rules if expected_rules is not None else (rid,),
        clean_turns=(("agent", "x"),) if variants in ("both", "clean") else (),
        violating_turns=(("agent", "x"),) if variants in ("both", "violating") else (),
        variants=variants,
        known_false_positives=known_fp,
        known_tier1_gaps=known_gap,
    )


def _finding(rule_id: str, status: str, tier: str = "tier1") -> Finding:
    return Finding(
        rule_id=rule_id,
        tier=tier,
        status=status,
        evidence=(Evidence(turn_idx=0, start=0.0, end=1.0, text_masked="x", note="test"),),
        confidence=1.0,
        reason="test",
    )


def _minimal_call_json(call_id: str = "c_test") -> dict:
    return {
        "call_id": call_id,
        "started_at": "2026-12-03T10:00:00+05:30",
        "customer_tz": "Asia/Kolkata",
        "language": "en",
        "turns": [
            {"idx": 0, "speaker": "agent", "start": 0.0, "end": 1.0,
             "text": "x", "asr_conf": 0.95},
        ],
    }


def _row(tpl, variant, findings):
    ing = ingest(_minimal_call_json())
    verdict = aggregate(ing, findings)
    return {"template": tpl, "variant": variant, "verdict": verdict, "findings": findings}


# ---------------------------------------------------------------------------
# T1 — _counts_per_rule hand-computed (5 rows, no cross-rule)
# ---------------------------------------------------------------------------

def test_counts_per_rule_hand_computed():
    t1 = _tpl("t1", ViolationType.IDENTITY_GREETING)  # no fp, no gap
    t2 = _tpl("t2", ViolationType.IDENTITY_GREETING, known_fp=("P-ID-01",))
    t3 = _tpl("t3", ViolationType.IDENTITY_GREETING)  # tp on violating
    t4 = _tpl("t4", ViolationType.IDENTITY_GREETING, known_gap=("P-ID-01",))
    t5 = _tpl("t5", ViolationType.IDENTITY_GREETING)  # undeclared fn on violating

    rows = [
        _row(t1, "clean", []),
        _row(t2, "clean", [_finding("P-ID-01", "violation")]),
        _row(t3, "violating", [_finding("P-ID-01", "violation")]),
        _row(t4, "violating", []),                          # declared gap
        _row(t5, "violating", []),                          # undeclared fn
    ]
    rules = load_rules(POLICY_PATH)
    result = _counts_per_rule(rows, rules)

    assert result == {
        "P-ID-01": {
            "n_clean": 2, "n_vio": 3,
            "tp": 1, "fp": 0, "fn": 2,
            "declared_gap": 1, "declared_fp": 1,
        },
    }


# ---------------------------------------------------------------------------
# T2 — _counts_cross_rule hand-computed (clean and violating fires)
# ---------------------------------------------------------------------------

def test_counts_cross_rule_hand_computed():
    t_id = _tpl("t_id", ViolationType.IDENTITY_GREETING)
    t_id_clean_cross = _tpl("t_id_clean_cross", ViolationType.IDENTITY_GREETING)
    t_id_vio_cross = _tpl("t_id_vio_cross", ViolationType.IDENTITY_GREETING)

    rows = [
        # baseline rows contribute zero cross-rule
        _row(t_id, "clean", []),
        _row(t_id, "violating", [_finding("P-ID-01", "violation")]),
        # clean call about P-ID-01 fires P-ID-02 — cross-rule clean FP
        _row(t_id_clean_cross, "clean", [_finding("P-ID-02", "violation")]),
        # violating call about P-ID-01 fires P-ID-01 (expected) AND P-ESC-01 (extra)
        _row(t_id_vio_cross, "violating",
             [_finding("P-ID-01", "violation"), _finding("P-ESC-01", "violation")]),
    ]
    result = _counts_cross_rule(rows)

    assert result == {
        "P-ID-02": {"clean": 1, "violating": 0},
        "P-ESC-01": {"clean": 0, "violating": 1},
    }


# ---------------------------------------------------------------------------
# T3 — _confusion_counts hand-computed (real aggregate())
# ---------------------------------------------------------------------------

def test_confusion_counts_hand_computed():
    t_clean = _tpl("t_clean", ViolationType.IDENTITY_GREETING)
    t_clean_fp = _tpl("t_clean_fp", ViolationType.IDENTITY_GREETING, known_fp=("P-ID-01",))
    t_vio_tp = _tpl("t_vio_tp", ViolationType.IDENTITY_GREETING)
    t_vio_gap = _tpl("t_vio_gap", ViolationType.IDENTITY_GREETING, known_gap=("P-ID-01",))
    t_clean_uncertain = _tpl("t_clean_uncertain", ViolationType.IDENTITY_GREETING)
    t_vio_uncertain = _tpl("t_vio_uncertain", ViolationType.LOW_ASR)

    rows = [
        _row(t_clean, "clean", []),                                         # (PASS, PASS)
        _row(t_clean_fp, "clean", [_finding("P-ID-01", "violation")]),      # (PASS, VIOLATION)
        _row(t_vio_tp, "violating", [_finding("P-ID-01", "violation")]),    # (VIOLATION, VIOLATION)
        _row(t_vio_gap, "violating", []),                                   # (VIOLATION, PASS)
        _row(t_clean_uncertain, "clean", [_finding("P-ASR-01", "uncertain")]),  # (PASS, REVIEW)
        _row(t_vio_uncertain, "violating", [_finding("P-ASR-01", "uncertain")]),  # (REVIEW, REVIEW)
    ]
    conf = _confusion_counts(rows)

    assert conf.get(("PASS", "PASS"), 0) == 1
    assert conf.get(("PASS", "VIOLATION"), 0) == 1
    assert conf.get(("PASS", "REVIEW"), 0) == 1
    assert conf.get(("VIOLATION", "VIOLATION"), 0) == 1
    assert conf.get(("VIOLATION", "PASS"), 0) == 1
    assert conf.get(("REVIEW", "REVIEW"), 0) == 1

    # Unreachable cells must be absent
    for cell in [("VIOLATION", "REVIEW"), ("REVIEW", "PASS"), ("REVIEW", "VIOLATION")]:
        assert conf.get(cell, 0) == 0, f"{cell} is unreachable but present"


# ---------------------------------------------------------------------------
# T3b — _tier1_miss_split: only true Tier-1 misses are bucketed
# ---------------------------------------------------------------------------

def test_tier1_miss_split_only_counts_true_misses():
    gap_rule = "P-COND-01"

    def _gap_tpl(tid):
        return _tpl(tid, ViolationType.CONDUCT_PROHIBITED,
                    known_gap=("P-COND-01",))

    rows = [
        # Tier-1 miss on the gap rule; Tier 2 violation rescues -> VIOLATION
        _row(_gap_tpl("m_recovered"), "violating",
             [_finding("P-COND-01", "violation", tier="tier2")]),
        # Tier-1 miss; uncertain finding -> REVIEW
        _row(_gap_tpl("m_escalated"), "violating",
             [_finding("P-COND-01", "uncertain")]),
        # Tier-1 miss; nothing fires -> PASS (dropped)
        _row(_gap_tpl("m_dropped"), "violating", []),
        # Tier 1 DID fire the gap rule -> not a miss, excluded entirely
        _row(_gap_tpl("not_miss"), "violating",
             [_finding(gap_rule, "violation")]),
        # Clean row -> excluded
        _row(_gap_tpl("clean_row"), "clean", []),
    ]
    assert _tier1_miss_split(rows) == (3, 1, 1, 1)


# ---------------------------------------------------------------------------
# T4 — taxonomy vs. detector pin (every non-gap golden violating template)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("rule", load_rules(POLICY_PATH), ids=lambda r: r.id)
def test_detector_emits_match_taxonomy(rule, detector_fns, detector_params):
    from sentinel.datagen.templates_golden import GOLDEN_SLOTS, GOLDEN_TEMPLATES

    meta = by_rule_id(rule.id)
    candidates = [
        tpl for tpl in GOLDEN_TEMPLATES
        if tpl.violates_rule.value.rule_id == rule.id
        and tpl.variants in ("both", "violating")
        and rule.id not in tpl.known_tier1_gaps
    ]
    assert candidates, (
        f"{rule.id}: no non-gap golden violating template exists — "
        f"cannot verify detector emits_status matches taxonomy"
    )
    for tpl in candidates:
        rng = random.Random(0)
        slots = draw_slots(rng, GOLDEN_SLOTS)
        call = build_call(tpl.violating_turns, slots=slots, rng=rng,
                          template=tpl, call_id=f"{tpl.template_id}_v_0")
        findings = detector_fns[rule.tier1](call, detector_params[rule.tier1])
        matching = [f for f in findings if f.rule_id == rule.id]
        assert matching, (
            f"{rule.id} ({tpl.template_id}): detector {rule.tier1!r} "
            f"fired nothing — cannot verify emits_status"
        )
        for f in matching:
            assert f.status == meta.emits_status, (
                f"{rule.id} ({tpl.template_id}): taxonomy says "
                f"{meta.emits_status!r}, detector emitted {f.status!r}"
            )


# ---------------------------------------------------------------------------
# T5 — aggregate() matches status_from_statuses (every subset of statuses)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("statuses", [
    frozenset(),
    frozenset({"violation"}),
    frozenset({"uncertain"}),
    frozenset({"violation", "uncertain"}),
], ids=lambda s: "+".join(sorted(s)) or "empty")
def test_aggregate_matches_status_from_statuses(statuses):
    rule_id_for_status = {"violation": "P-ID-01", "uncertain": "P-ASR-01"}
    findings = tuple(_finding(rule_id_for_status[s], s) for s in statuses)
    ing = ingest(_minimal_call_json())
    verdict = aggregate(ing, findings)
    assert verdict.status == status_from_statuses(set(statuses))

