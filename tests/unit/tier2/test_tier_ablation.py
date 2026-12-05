"""Smoke tests for the tier ablation harness.

Not asserting on the specific recall values — those are 5.5b's number and
depend on the calibrated thresholds. This file asserts the harness wiring:
both verdict types are computed, the report file is written, and the delta
for uncovered rules is exactly zero.
"""

import io
import contextlib
from pathlib import Path

import pytest

from bench import tier_ablation


def _run_small(monkeypatch, tmp_path):
    """Run the harness on 2 seeds with the golden bank."""
    # Redirect the report file to tmp_path so tests don't dirty bench/
    monkeypatch.setattr(tier_ablation, "REPORT_PATH",
                        tmp_path / "tier_ablation_report.md")
    return tier_ablation.run(bank="golden", seeds=2, base_seed=0)


def test_both_verdicts_computed(monkeypatch, tmp_path):
    rows, rules, _ = _run_small(monkeypatch, tmp_path)
    assert rows, "no rows produced"
    for r in rows:
        assert "t1_verdict" in r
        assert "t12_verdict" in r
        assert r["t1_verdict"].call_id == r["t12_verdict"].call_id


def test_uncovered_rule_has_zero_delta(monkeypatch, tmp_path):
    """Rules that aren't in the Tier 2 bank must show identical tier1/tier12
    recall. If they differ, Tier 2 is firing on a rule it shouldn't."""
    rows, rules, _ = _run_small(monkeypatch, tmp_path)
    t1 = tier_ablation._score_per_rule(rows, rules, verdict_key="t1_verdict", findings_key="t1_findings")
    t12 = tier_ablation._score_per_rule(rows, rules, verdict_key="t12_verdict", findings_key="t12_findings")
    # P-ID-01 is disclosure polarity; Tier 2 must not fire on it
    for rid in ("P-ID-01", "P-ID-02", "P-ID-03", "P-COND-03", "P-ESC-01"):
        c1 = t1.get(rid, {"tp": 0, "fn": 0, "fp": 0})
        c12 = t12.get(rid, {"tp": 0, "fn": 0, "fp": 0})
        assert c1["tp"] == c12["tp"], f"{rid}: TP changed despite disclosure polarity"
        assert c1["fp"] == c12["fp"], f"{rid}: FP changed despite disclosure polarity"


def test_report_written(monkeypatch, tmp_path):
    rows, rules, elapsed = _run_small(monkeypatch, tmp_path)
    tier_ablation._write_report(
        bank="golden", seeds=2, base_seed=0,
        rows=rows, rules=rules, elapsed=elapsed,
    )
    report_path = tmp_path / "tier_ablation_report.md"
    assert report_path.exists()
    text = report_path.read_text()
    assert "P-COND-01" in text
    assert "P-COND-02" in text
    assert "Δ recall" in text
