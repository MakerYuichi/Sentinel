"""Run Tier 2 threshold calibration on the dev bank.

Writes bench/calibration_report.md. Does NOT modify detector.py — the
threshold update is a separate, deliberate commit (5.4b) that references
this report's SHA.

Usage:
    python -m bench.calibrate_thresholds
    python -m bench.calibrate_thresholds --seeds 30 --margin 0.05
"""

from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from sentinel.datagen.templates_dev import DEV_SLOTS, DEV_TEMPLATES
from sentinel.tier2.calibration import (
    DEFAULT_MARGIN,
    DEFAULT_REVIEW_BUDGET_PER_CALL,
    calibrate,
)


REPORT_PATH = Path(__file__).resolve().parent / "calibration_report.md"


def _git_sha() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True,
        ).strip()
    except Exception:
        return "<unknown>"
    

def _write_report(report, *, margin: float, budget: float, seeds: int, sha: str) -> None:
    lines = [
        "# Tier 2 calibration report",
        "",
        f"**Generated:** {datetime.now(timezone.utc).isoformat()}",
        f"**Git SHA at run:** `{sha}`",
        f"**Dev bank:** seeds={seeds}, margin={margin}, review_budget_per_call={budget}",
        "",
        "## Sample sizes",
        "",
        f"- Positives: **{report.n_positives}** turns ({report.n_positives_unique} unique template-turn keys)",
        f"- Negatives: **{report.n_negatives}** turns ({report.n_negatives_unique} unique authored texts)",
        "",
        "## Score distributions",
        "",
        "| | min | median | max |",
        "|---|---|---|---|",
        f"| Positive | {report.pos_min} | {report.pos_median} | {report.pos_max} |",
        f"| Negative | {report.neg_min} | {report.neg_median} | {report.neg_max} |",
        "",
        f"**Separation margin (pos_min - neg_max):** **{report.separation_margin}**",
        "",
        f"**AUC (informational):** {report.auc} [{report.auc_ci_lo}, {report.auc_ci_hi}]",
        "(bootstrap by turn, not template — at this sample size the CI is wide "
        "and pairs within a template are not independent; treat as indicative only)",
        "",
        "## Threshold selection",
        "",
    ]
    if report.chosen_t_low is None or report.chosen_t_high is None:
        lines += [
            "**No threshold pair selected.** The score distributions overlap "
            "(pos_min < neg_max). This means the example bank does not separate "
            "violating from clean agent turns on the dev set. Options:",
            "",
            "1. Expand the bank entries from bare phrases to full sentences in "
            "`policy.yaml` and re-run.",
            "2. Accept the overlap; set `t_high = neg_max + margin` and accept that "
            "many clean turns will also fire as VIOLATION.",
            "3. Abandon Tier 2 for these rules; report the overlap as a finding.",
            "",
            "The choice belongs to the human, not to the calibration script.",
        ]
    else:
        lines += [
            f"**Chosen `t_low = {report.chosen_t_low}`**",
            f"**Chosen `t_high = {report.chosen_t_high}`**",
            "",
            f"Rationale:",
            f"- `t_high = neg_max + margin = {report.neg_max} + {margin} = {report.chosen_t_high}`",
            f"  (above this, we are confident it's a violation)",
            f"- `t_low` is the largest grid value such that the fraction of clean",
            f"  agent turns above it is at most {budget:.2f} / 5 ≈ {budget/5:.3f}",
            f"  per turn (approximating 5 agent turns per clean call).",
            f"- Fraction of clean agent turns above `t_low`: {report.review_rate_at_chosen}",
            "",
            "## What this means",
            "",
        ]
        if report.separation_margin > 0.05:
            lines.append(
                f"Clean separation (margin {report.separation_margin} > 0.05). "
                f"Tier 2 has room to operate at these thresholds."
            )
        elif report.separation_margin > 0:
            lines.append(
                f"**Narrow separation (margin {report.separation_margin}).** "
                f"Thresholds fit but with little margin. Full-sentence bank "
                f"entries would widen it."
            )
        else:
            lines.append(
                f"**Overlapping distributions (margin {report.separation_margin}).** "
                f"See options above."
            )
    lines.append("")
    lines.append("## Positive and negative score samples")
    lines.append("")
    lines.append("Positives: " + ", ".join(f"{s}" for s in report.pos_scores[:20])
                 + ("..." if len(report.pos_scores) > 20 else ""))
    lines.append("")
    lines.append("Negatives: " + ", ".join(f"{s}" for s in report.neg_scores[:20])
                 + ("..." if len(report.neg_scores) > 20 else ""))
    lines.append("")
    REPORT_PATH.write_text("\n".join(lines))
    print(f"Wrote {REPORT_PATH}")


def _write_rows_report(report, *, sha: str) -> None:
    """Write one row per unique text, sorted by score descending.

    Positives and negatives separately. Score + authored text + (for positives)
    the template+turn key.
    """
    path = Path(__file__).resolve().parent / "calibration_rows.md"
    lines = [
        "# Calibration: one row per unique text",
        "",
        f"**Generated:** {datetime.now(timezone.utc).isoformat()}",
        f"**Git SHA at run:** `{sha}`",
        "",
        "## Positives (sorted by score descending)",
        "",
        "| score | template | turn | text (authored) |",
        "|---|---|---|---|",
    ]
    # Deduplicate pos rows by (score, text); keep the highest score per text.
    # pos_scores and pos_texts are parallel; group by text.
    pos_by_text: dict[str, float] = {}
    for s, t in zip(report.pos_scores, report.pos_texts):
        if t not in pos_by_text or s > pos_by_text[t]:
            pos_by_text[t] = s
    for text, score in sorted(pos_by_text.items(), key=lambda kv: -kv[1]):
        esc = text.replace("|", "\\|")
        lines.append(f"| {score:.4f} | — | — | {esc} |")
    lines.append("")
    lines.append("## Negatives (sorted by score descending)")
    lines.append("")
    lines.append("| score | text (authored) |")
    lines.append("|---|---|")
    neg_by_text: dict[str, float] = {}
    for s, t in zip(report.neg_scores, report.neg_texts):
        if t not in neg_by_text or s > neg_by_text[t]:
            neg_by_text[t] = s
    for text, score in sorted(neg_by_text.items(), key=lambda kv: -kv[1]):
        esc = text.replace("|", "\\|")
        lines.append(f"| {score:.4f} | {esc} |")
    path.write_text("\n".join(lines))
    print(f"Wrote {path}")


def _write_sweep_report(report, *, sha: str, budget: float) -> None:
    """Grid sweep of (t_low, t_high) against the clean-turn false-alarm budget."""
    path = Path(__file__).resolve().parent / "calibration_sweep.md"
    pos_arr = np.asarray(report.pos_scores)
    neg_arr = np.asarray(report.neg_scores)

    t_low_grid = [round(i / 100, 2) for i in range(40, 91, 5)]
    t_high_grid = [round(i / 100, 2) for i in range(45, 96, 5)]

    rows = []
    for t_lo in t_low_grid:
        for t_hi in t_high_grid:
            if t_lo >= t_hi:
                continue
            recall = float((pos_arr >= t_hi).mean())
            clean_violation = float((neg_arr >= t_hi).mean())
            clean_review = float(((neg_arr >= t_lo) & (neg_arr < t_hi)).mean())
            feasible = clean_violation <= budget
            rows.append({
                "t_low": t_lo,
                "t_high": t_hi,
                "recall": recall,
                "clean_violation_rate": clean_violation,
                "clean_review_rate": clean_review,
                "feasible": feasible,
            })
    # Sort: feasible first, then by recall descending
    rows.sort(key=lambda r: (r["feasible"], r["recall"]), reverse=True)

    lines = [
        "# Calibration: threshold sweep",
        "",
        f"**Generated:** {datetime.now(timezone.utc).isoformat()}",
        f"**Git SHA at run:** `{sha}`",
        f"**Clean-turn false-alarm budget:** {budget}",
        "",
        "Sorted by `(feasible, recall)` descending. **Feasible** = `clean_violation_rate <= budget`.",
        "",
        "| t_low | t_high | recall | clean-turn VIOLATION rate | clean-turn REVIEW rate | feasible |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows[:40]:  # top 40 rows
        lines.append(
            f"| {r['t_low']} | {r['t_high']} | "
            f"{r['recall']:.3f} | {r['clean_violation_rate']:.3f} | "
            f"{r['clean_review_rate']:.3f} | {r['feasible']} |"
        )
    path.write_text("\n".join(lines))
    print(f"Wrote {path}")

def _write_fine_sweep_report(report, *, sha: str, budget: float) -> None:
    """Fine sweep of t_low in 0.005 steps from 0.64 to 0.72, t_high fixed at 0.75.

    Why t_low: t_low is where recall is lost (a score below t_low produces
    NO finding). t_high only controls VIOLATION vs REVIEW, both of which get
    human attention. So the fine sweep varies t_low and holds t_high fixed.

    Reports: recall, clean-VIOLATION rate, clean-REVIEW rate at each t_low.
    Goal: look for a plateau where clean-REVIEW stays flat while recall rises.
    Pick the middle of the plateau, not the edge — on 16 positives, an edge
    pick won't hold on held-out.
    """
    path = Path(__file__).resolve().parent / "calibration_fine_sweep.md"
    pos_arr = np.asarray(report.pos_scores)
    neg_arr = np.asarray(report.neg_scores)

    t_high = 0.75
    rows = []
    t_lo = 0.640
    while t_lo <= 0.7201:  # include 0.7200 with float tolerance
        recall = float((pos_arr >= t_high).mean())
        # Note: recall at fixed t_high is invariant to t_low — it only counts
        # threats above t_high. To report recall LOST by t_low, we need:
        #   "threats below t_low" = threats silently cleared (worse than missed)
        cleared = float((pos_arr < t_lo).mean())
        uncertain = float(((pos_arr >= t_lo) & (pos_arr < t_high)).mean())
        clean_violation = float((neg_arr >= t_high).mean())
        clean_review = float(((neg_arr >= t_lo) & (neg_arr < t_high)).mean())
        clean_cleared = float((neg_arr < t_lo).mean())
        rows.append({
            "t_low": round(t_lo, 3),
            "t_high": t_high,
            "recall": recall,                     # invariant across t_low
            "threats_cleared": cleared,           # NEW: threats silently cleared
            "clean_violation_rate": clean_violation,  # invariant
            "clean_review_rate": clean_review,
            "clean_cleared_rate": clean_cleared,
        })
        t_lo = round(t_lo + 0.005, 3)

    lines = [
        "# Calibration: fine sweep of t_low (t_high fixed at 0.75)",
        "",
        f"**Generated:** {datetime.now(timezone.utc).isoformat()}",
        f"**Git SHA at run:** `{sha}`",
        f"**Clean-turn false-alarm budget:** {budget}",
        "",
        "**What to read:**",
        "- `recall`: fraction of positives that FIRE as VIOLATION (>= t_high)."
        " **Invariant** across t_low — depends only on t_high.",
        "- `threats_cleared`: fraction of positives BELOW t_low — silently cleared,"
        " no finding at all. **This is where recall is lost.** Should be low.",
        "- `clean_review_rate`: fraction of clean turns scoring in [t_low, t_high) —"
        " routed to REVIEW. Grows as t_low drops.",
        "- `clean_violation_rate`: fraction of clean turns >= t_high — false positives."
        " **Invariant.**",
        "- `clean_cleared_rate`: fraction of clean turns below t_low — correctly cleared."
        " Grows as t_low drops.",
        "",
        "**Pick point where** `threats_cleared` is small AND `clean_review_rate`"
        " has plateaued. A plateau means more threats caught without proportional"
        " REVIEW cost.",
        "",
        "| t_low | threats_cleared | clean_REVIEW | clean_cleared | recall |",
        "|---|---|---|---|---|",
    ]
    for r in rows:
        marker = " ←" if 0.685 <= r["t_low"] <= 0.700 else ""
        lines.append(
            f"| {r['t_low']:.3f} | {r['threats_cleared']:.4f} | "
            f"{r['clean_review_rate']:.4f} | {r['clean_cleared_rate']:.4f} | "
            f"{r['recall']:.4f}{marker} |"
        )
    path.write_text("\n".join(lines))
    print(f"Wrote {path}")


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--seeds", type=int, default=20)
    p.add_argument("--margin", type=float, default=DEFAULT_MARGIN)
    p.add_argument("--budget", type=float, default=DEFAULT_REVIEW_BUDGET_PER_CALL)
    args = p.parse_args(argv)

    report = calibrate(
        DEV_TEMPLATES, DEV_SLOTS,
        seeds=args.seeds,
        margin=args.margin,
        review_budget_per_call=args.budget,
    )
    sha = _git_sha()
    _write_report(report, margin=args.margin, budget=args.budget,
                  seeds=args.seeds, sha=sha)
    _write_rows_report(report, sha=sha)
    _write_sweep_report(report, sha=sha, budget=args.budget)
    _write_fine_sweep_report(report, sha=sha, budget=args.budget)
    print(f"Positives: {report.n_positives} ({report.n_positives_unique} unique)")
    print(f"Negatives: {report.n_negatives} ({report.n_negatives_unique} unique)")
    print(f"pos_min={report.pos_min} neg_max={report.neg_max} margin={report.separation_margin}")
    print(f"AUC={report.auc} [{report.auc_ci_lo}, {report.auc_ci_hi}]")
    if report.chosen_t_low is not None:
        print(f"Chosen: t_low={report.chosen_t_low} t_high={report.chosen_t_high}")
    else:
        print("No threshold pair selected (overlap)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
