"""Tier 1 vs Tier 1+2 ablation harness.

For every call in a bank, run the full pipeline twice on the same call:

  - Tier 1 only:  aggregate(ingest, tier1_findings)
  - Tier 1+2:     aggregate(ingest, tier1_findings + tier2_findings)

Then compute per-rule TP/FP/FN for each configuration and print the delta.
The delta column is the submission's headline: "for the two rules Tier 2
covers, recall went from X to Y; for the other ten, unchanged."

This is distinct from bench/ablation.py, which measures Tier 1's robustness
under mutation families (paraphrase, ASR, disfluency). That report answers
"is Tier 1 robust?"; this one answers "did Tier 2 add value?"

Both reports live in the submission; they answer different questions.

Usage:
    python -m bench.tier_ablation --bank golden --seeds 20
    python -m bench.tier_ablation --bank heldout --seeds 20  # only after freeze

Runs Tier 2 on every call, so it's slow (~0.09s/call from the calibration
runs). At 1100 calls, ~100s. That's fine for bench — the 180s gate is on
`make run`, not `make bench`.
"""

from __future__ import annotations

import argparse
import random
import sys
import time
from collections import defaultdict
from pathlib import Path

from sentinel.datagen.template_types import (
    BankSlots, CallTemplate, build_call, draw_slots, render_variants,
)
from sentinel.datagen.taxonomy import expected_verdict_status
from sentinel.ingest import Accepted, Rejected, ingest
from sentinel.policy import load_rules
from sentinel.tier1 import registry
from sentinel.verdict import Verdict, aggregate


POLICY_PATH = Path(__file__).resolve().parents[1] / "policy" / "policy.yaml"
REPORT_PATH = Path(__file__).resolve().parent / "tier_ablation_report.md"


def _load_bank(name: str) -> tuple[tuple[CallTemplate, ...], BankSlots]:
    if name == "golden":
        from sentinel.datagen.templates_golden import GOLDEN_SLOTS, GOLDEN_TEMPLATES
        return GOLDEN_TEMPLATES, GOLDEN_SLOTS
    if name == "heldout":
        from sentinel.datagen.templates_heldout import HELDOUT_SLOTS, HELDOUT_TEMPLATES
        return HELDOUT_TEMPLATES, HELDOUT_SLOTS
    if name == "dev":
        from sentinel.datagen.templates_dev import DEV_SLOTS, DEV_TEMPLATES
        return DEV_TEMPLATES, DEV_SLOTS
    raise SystemExit(f"unknown bank {name!r} (available: golden, heldout, dev)")


def _run_two_verdicts(call_payload, det_fns, det_params):
    """Run the pipeline once, compute two verdicts.

    Returns (tier1_verdict, tier1_findings, combined_verdict, combined_findings)
    or None if the call was Rejected.
    """
    ing = ingest(call_payload)
    if isinstance(ing, Rejected):
        return None
    tier1_findings = []
    for name, fn in det_fns.items():
        tier1_findings.extend(fn(ing.call, det_params[name]))
    # Import Tier 2 lazily so the module loads even if the model isn't cached
    from sentinel.tier2.detector import detect_semantic
    tier2_findings = detect_semantic(ing.call)
    combined = tier1_findings + tier2_findings
    return (
        aggregate(ing, tier1_findings), tier1_findings,
        aggregate(ing, combined), combined,
    )


def _expected_for_row(tpl: CallTemplate, variant: str) -> str:
    if variant == "clean":
        return "PASS"
    return expected_verdict_status(set(tpl.expected_rules))


def _score_per_rule(
    rows: list[dict],
    rules: list,
    *,
    verdict_key: str,
    findings_key: str,
) -> dict[str, dict[str, int]]:
    """Per-rule TP/FP/FN for one configuration (tier1 or combined).

    Mirrors the Tier-1-only counter from cli.py, but reads
    row[verdict_key] / row[findings_key] instead of the combined verdict.
    """
    per_rule: dict[str, dict[str, int]] = defaultdict(
        lambda: {"n_clean": 0, "n_vio": 0, "tp": 0, "fp": 0, "fn": 0,
                 "declared_gap": 0, "declared_fp": 0}
    )
    for r in rows:
        tpl = r["template"]
        fired = {f.rule_id for f in r[findings_key]}
        if tpl.variants == "clean":
            rules_to_score = {tpl.violates_rule.value.rule_id}
        else:
            rules_to_score = set(tpl.expected_rules)
        for rid in rules_to_score:
            cell = per_rule[rid]
            if r["variant"] == "clean":
                cell["n_clean"] += 1
                if rid in fired and rid in tpl.known_false_positives:
                    cell["declared_fp"] += 1
                elif rid in fired:
                    cell["fp"] += 1
            else:
                cell["n_vio"] += 1
                if rid in fired:
                    cell["tp"] += 1
                elif rid in tpl.known_tier1_gaps:
                    cell["fn"] += 1
                    cell["declared_gap"] += 1
                else:
                    cell["fn"] += 1
    return dict(per_rule)


def _recall(cell: dict) -> float:
    denom = cell["tp"] + cell["fn"]
    return cell["tp"] / denom if denom else float("nan")


def _precision(cell: dict) -> float:
    denom = cell["tp"] + cell["fp"]
    return cell["tp"] / denom if denom else float("nan")


def run(*, bank: str, seeds: int, base_seed: int) -> tuple[list, list, float]:
    """Run the ablation. Returns (rows, rules, elapsed)."""
    t0 = time.perf_counter()
    rules = load_rules(POLICY_PATH)
    det_params = {r.tier1: r.params for r in rules}
    det_fns = {n: registry.get(n) for n in registry.names()}
    templates, slots_bank = _load_bank(bank)

    rows: list[dict] = []
    for tpl in templates:
        for variant, turns in render_variants(tpl):
            for s in range(seeds):
                rng = random.Random(base_seed + s)
                slots = draw_slots(rng, slots_bank)
                call = build_call(turns, slots=slots, rng=rng, template=tpl,
                                  call_id=f"{tpl.template_id}_{variant}_{s}")
                result = _run_two_verdicts(
                    call.model_dump(mode="json"), det_fns, det_params,
                )
                if result is None:
                    continue
                t1_verdict, t1_findings, t12_verdict, t12_findings = result
                rows.append({
                    "template": tpl, "variant": variant, "seed": s,
                    "t1_verdict": t1_verdict, "t1_findings": t1_findings,
                    "t12_verdict": t12_verdict, "t12_findings": t12_findings,
                })
    elapsed = time.perf_counter() - t0
    return rows, rules, elapsed


def _write_report(
    *, bank: str, seeds: int, base_seed: int,
    rows: list, rules: list, elapsed: float,
) -> None:
    t1 = _score_per_rule(rows, rules, verdict_key="t1_verdict", findings_key="t1_findings")
    t12 = _score_per_rule(rows, rules, verdict_key="t12_verdict", findings_key="t12_findings")

    lines = [
        f"# Tier 1 vs Tier 1+2 ablation — bank={bank}",
        "",
        f"**Generated by:** `python -m bench.tier_ablation --bank {bank} "
        f"--seeds {seeds} --seed {base_seed}`",
        f"**Calls processed:** {len(rows)}",
        f"**Wall time:** {elapsed:.1f}s",
        "",
        "## Per-rule table",
        "",
        "`recall = TP / (TP + FN)`, `precision = TP / (TP + FP)`. "
        "Rules not covered by Tier 2 (`tier2_polarity != violation`) will show "
        "identical numbers in both columns; that's the honest 'no delta' row.",
        "",
        "| rule | n_clean | n_vio | t1_TP | t1_FP | t1_FN | t1_recall | "
        "t12_TP | t12_FP | t12_FN | t12_recall | Δ recall |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rules:
        c1 = t1.get(r.id)
        c12 = t12.get(r.id)
        if c1 is None and c12 is None:
            lines.append(f"| {r.id} | — | — | — | — | — | n/a | — | — | — | n/a | — |")
            continue
        c1 = c1 or {"n_clean": 0, "n_vio": 0, "tp": 0, "fp": 0, "fn": 0}
        c12 = c12 or {"n_clean": 0, "n_vio": 0, "tp": 0, "fp": 0, "fn": 0}
        r1 = _recall(c1)
        r12 = _recall(c12)
        dr = r12 - r1
        marker = " ←" if abs(dr) > 1e-6 else ""
        lines.append(
            f"| {r.id} | {c1['n_clean']} | {c1['n_vio']} | "
            f"{c1['tp']} | {c1['fp']} | {c1['fn']} | {r1:.3f} | "
            f"{c12['tp']} | {c12['fp']} | {c12['fn']} | {r12:.3f} | "
            f"{dr:+.3f}{marker} |"
        )

    lines += [
        "",
        "## Interpretation",
        "",
        "- **Δ recall > 0** on a rule means Tier 2 caught violations Tier 1 missed.",
        "- **Δ recall == 0** means Tier 2 did not change the outcome for that rule.",
        "- **FP increase** in the Tier 1+2 column means Tier 2 fires on a clean "
        "turn — at the calibrated thresholds this should be near-zero.",
        "",
        "## What this report does NOT measure",
        "",
        "- **Mutation robustness** — see `bench/ablation.py`, which measures "
        "Tier 1's performance under paraphrase, ASR, disfluency, and "
        "low-confidence mutations.",
        "- **Held-out generalisation** — this report covers the specified bank "
        "only. Run with `--bank heldout` after thresholds are frozen to "
        "produce the out-of-sample number.",
    ]
    REPORT_PATH.write_text("\n".join(lines))
    print(f"Wrote {REPORT_PATH}")


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--bank", default="golden", choices=("golden", "heldout", "dev"))
    p.add_argument("--seeds", type=int, default=20)
    p.add_argument("--seed", type=int, default=0)
    args = p.parse_args(argv)

    print(f"Running tier ablation: bank={args.bank} seeds={args.seeds}...")
    rows, rules, elapsed = run(
        bank=args.bank, seeds=args.seeds, base_seed=args.seed,
    )
    _write_report(
        bank=args.bank, seeds=args.seeds, base_seed=args.seed,
        rows=rows, rules=rules, elapsed=elapsed,
    )

    # Print the delta rows for the two covered rules so the terminal shows it
    t1 = _score_per_rule(rows, rules, verdict_key="t1_verdict", findings_key="t1_findings")
    t12 = _score_per_rule(rows, rules, verdict_key="t12_verdict", findings_key="t12_findings")
    for rid in ("P-COND-01", "P-COND-02"):
        c1 = t1.get(rid, {"tp": 0, "fp": 0, "fn": 0})
        c12 = t12.get(rid, {"tp": 0, "fp": 0, "fn": 0})
        r1 = _recall({**c1, "n_clean": 0, "n_vio": 0, "declared_gap": 0, "declared_fp": 0})
        r12 = _recall({**c12, "n_clean": 0, "n_vio": 0, "declared_gap": 0, "declared_fp": 0})
        print(f"{rid}: tier1 recall={r1:.3f}, tier1+2 recall={r12:.3f}, delta={r12-r1:+.3f}")
    print(f"Elapsed: {elapsed:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
