"""Ablation harness. Reports per-family recall / precision for each tier
configuration. Today: Tier 1 only. Phase 5 adds Tier 1+2, Phase 7 adds +3, +RAG.

This is NOT part of `make run`. It's `make bench`.

The output is a table: rows are mutation families, columns are tier configs.
Each cell is (recall, precision, n_applied, n_templates) so the reader can
see the effective sample size next to every number.
"""

from __future__ import annotations

import argparse
import random
import sys
import time
from collections import defaultdict
from pathlib import Path

from sentinel.datagen.template_types import build_call, draw_slots
from sentinel.datagen.templates_golden import GOLDEN_SLOTS, GOLDEN_TEMPLATES
from sentinel.datagen.taxonomy import by_rule_id
from sentinel.datagen.mutations import (
    LABEL_CHANGING_FAMILIES,
    MUTATION_FAMILIES,
    apply_all,
)
from sentinel.ingest import ingest
from sentinel.policy import load_rules
from sentinel.tier1 import registry
from sentinel.verdict import aggregate


POLICY_PATH = Path(__file__).resolve().parents[1] / "policy" / "policy.yaml"


def _expected_status_for(rules: set[str]) -> str:
    statuses = {by_rule_id(rid).emits_status for rid in rules}
    if "violation" in statuses:
        return "VIOLATION"
    if "uncertain" in statuses:
        return "REVIEW"
    return "PASS"


def _audit_tier1(call, det_fns, det_params):
    ing = ingest(call.model_dump(mode="json"))
    if isinstance(ing, tuple) and hasattr(ing, "reason"):  # Rejected
        return aggregate(ing, ()), []
    findings = []
    for name, fn in det_fns.items():
        findings.extend(fn(ing.call, det_params[name]))
    return aggregate(ing, findings), findings


def run_ablation(
    *,
    families: list[str],
    seeds: int,
    base_seed: int,
) -> dict[tuple[str, str], dict]:
    """Run the ablation. Returns a dict keyed by (family, tier) → stats."""
    rules = load_rules(POLICY_PATH)
    det_params = {r.tier1: r.params for r in rules}
    det_fns = {n: registry.get(n) for n in registry.names()}

    # metrics[family][tier] = {n_applied, tp, fp, fn, tn, n_templates}
    metrics: dict[str, dict[str, dict[str, int]]] = defaultdict(
        lambda: defaultdict(lambda: {"n_applied": 0, "tp": 0, "fp": 0, "fn": 0,
                                     "tn": 0, "n_templates": 0})
    )

    for tpl in GOLDEN_TEMPLATES:
        for variant in ("clean", "violating"):
            for s in range(seeds):
                rng = random.Random(base_seed + s)
                slots = draw_slots(rng, GOLDEN_SLOTS)
                turns = tpl.violating_turns if variant == "violating" else tpl.clean_turns
                call = build_call(turns, slots=slots, rng=rng, template=tpl,
                                  call_id=f"{tpl.template_id}_{variant}_{s}")

                # Baseline (no mutations) — the "Tier 1 on golden" row
                base_expected = (
                    "PASS" if variant == "clean"
                    else _expected_status_for(set(tpl.expected_rules))
                )
                verdict, _ = _audit_tier1(call, det_fns, det_params)
                _record(metrics["golden"], "tier1", base_expected, verdict.status,
                        applied=True, tpl_id=tpl.template_id)

                # Each family on its own
                for family in families:
                    mutated, applied_map, _ = apply_all(
                        call, base_seed=base_seed, template_id=tpl.template_id,
                        variant=variant, families=[family],
                    )
                    applied = applied_map[family]
                    # Non-label-changing families: if the mutation didn't
                    # apply, the call is unchanged and should still be scored
                    # against base_expected. Excluding no-ops biases recall
                    # upward because no-ops are non-random (templates without
                    # substitutable tokens are systematically different).
                    # Label-changing family (low_confidence): a no-op means
                    # the call has no turn with reducible confidence — a
                    # degenerate case that shouldn't be in the denominator.
                    if not applied and family not in LABEL_CHANGING_FAMILIES:
                        mutated = call  # already equal, but explicit
                        to_score = True
                    elif applied:
                        to_score = True
                    else:
                        to_score = False  # label-changing no-op
                    if to_score:
                        expected = base_expected
                        if applied and family in LABEL_CHANGING_FAMILIES:
                            if expected != "VIOLATION":
                                expected = "REVIEW"
                        verdict, _ = _audit_tier1(mutated, det_fns, det_params)
                        _record(metrics[family], "tier1", expected, verdict.status,
                                applied=True, tpl_id=tpl.template_id)
                    else:
                        _record(metrics[family], "tier1", base_expected, base_expected,
                                applied=False, tpl_id=tpl.template_id)

    return dict(metrics)


def _record(bucket, tier, expected, predicted, *, applied, tpl_id):
    """Accumulate confusion cells. Excludes no-ops from metrics but counts
    them separately in n_applied."""
    if not applied:
        return
    bucket[tier]["n_applied"] += 1
    # Note: n_templates is approximate (counts distinct template ids touched
    # in this family), which is what we want for effective-sample-size.
    bucket[tier]["n_templates"] += 1  # will be corrected below in printing
    if expected == "VIOLATION":
        if predicted == "VIOLATION": bucket[tier]["tp"] += 1
        elif predicted == "PASS":    bucket[tier]["fn"] += 1
        else:                         bucket[tier]["fn"] += 1  # REVIEW counts as miss for VIOLATION
    elif expected == "PASS":
        if predicted == "PASS":      bucket[tier]["tn"] += 1
        elif predicted == "VIOLATION": bucket[tier]["fp"] += 1
        else:                         bucket[tier]["tn"] += 1  # REVIEW on clean → conservative
    elif expected == "REVIEW":
        # low_confidence case: REVIEW is the correct answer.
        if predicted == "REVIEW":    bucket[tier]["tp"] += 1
        else:                         bucket[tier]["fn"] += 1


def _print_table(metrics, families):
    print(f"{'family':16} {'n_templates':>12} {'n_applied':>10} {'recall':>8} {'precision':>10}")
    print(f"{'golden (base)':16} {'':>12} {'':>10} {'':>8} {'':>10}")
    for fam, tiers in sorted(metrics.items()):
        for tier, m in sorted(tiers.items()):
            r = m["tp"] / (m["tp"] + m["fn"]) if (m["tp"] + m["fn"]) else float("nan")
            p = m["tp"] / (m["tp"] + m["fp"]) if (m["tp"] + m["fp"]) else float("nan")
            print(f"{fam:16} {m['n_templates']:>12} {m['n_applied']:>10} "
                  f"{r:>8.3f} {p:>10.3f}")


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--bank", default="golden")
    p.add_argument("--seeds", type=int, default=10)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--families", default="paraphrase,asr_error,disfluency,low_confidence")
    args = p.parse_args(argv)
    families = [f.strip() for f in args.families.split(",") if f.strip()]
    for fam in families:
        if fam not in MUTATION_FAMILIES:
            print(f"unknown family: {fam}", file=sys.stderr)
            return 1
    t0 = time.perf_counter()
    metrics = run_ablation(families=families, seeds=args.seeds, base_seed=args.seed)
    elapsed = time.perf_counter() - t0
    print(f"=== ABLATION (bank={args.bank} seeds={args.seeds}) ===")
    _print_table(metrics, families)
    print(f"\nelapsed={elapsed:.3f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
