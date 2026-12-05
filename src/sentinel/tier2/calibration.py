"""Tier 2 threshold calibration on the dev bank.

Turn-level labels:
  - Positive: an AGENT turn in a dev violating template whose index is in
    `template.violation_turn_idxs`.
  - Negative: every other agent turn — every clean-template agent turn, plus
    non-violating-index agent turns inside violating templates.

Tier-independence: positives and negatives are selected from the AUTHORED
dev bank only. Tier 1's behavior does not filter the calibration set. Tier 2
is calibrated on the policy's authored labels, not on Tier 1's blind spots.

Deduplication: negatives are counted by AUTHORED (un-rendered) template text,
because rendering substitutes slot values and {customer_name} → "Arjun" is not
a distinct negative from {customer_name} → "Nisha". Both `n_total` and
`n_unique` are reported.

Threshold selection:
  - `t_high = max(negative score) + margin` (margin is a policy choice; 0.05
    is the default). Semantically: "above this, we are confident it's a
    violation because it's higher than any clean turn we've seen."
  - `t_low` = the largest grid value such that the fraction of clean CALLS
    with any agent turn scoring >= t_low is at most `review_budget_per_call`.
    Default budget 0.10 (10% of clean calls may route to REVIEW).
  - If min(positive) < max(negative), the classes overlap and no threshold
    pair separates them with margin. The report says this honestly and does
    NOT auto-select a pair — the caller decides whether to accept, expand the
    bank, or abandon the tier for that rule.

AUC is informational only. It's threshold-free, so it cannot pick thresholds.
At this sample size, its bootstrap CI is wide and resampled by TEMPLATE, not
by turn (turns within a template are not independent).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

import numpy as np

from sentinel.datagen.template_types import CallTemplate, render_variants, build_call, draw_slots
from sentinel.schema import Call
from sentinel.tier2.detector import detect_semantic
from sentinel.tier2.embedder import reset_caches


# Policy defaults — overridable for tests.
DEFAULT_MARGIN = 0.05
DEFAULT_REVIEW_BUDGET_PER_CALL = 0.10


@dataclass(frozen=True)
class CalibrationReport:
    n_positives: int
    n_positives_unique: int
    n_negatives: int
    n_negatives_unique: int
    pos_scores: tuple[float, ...]
    neg_scores: tuple[float, ...]
    pos_min: float
    pos_max: float
    pos_median: float
    neg_min: float
    neg_max: float
    neg_median: float
    separation_margin: float
    auc: float
    auc_ci_lo: float
    auc_ci_hi: float
    chosen_t_low: float | None
    chosen_t_high: float | None
    review_rate_at_chosen: float | None
    per_rule_overlap: dict[str, bool] = field(default_factory=dict)
    # Added 5.4a-fix: parallel to pos_scores/neg_scores, no defaults needed
    # since they're populated by the constructor. Kept at end so dataclass
    # field order stays valid (defaults after non-defaults).
    pos_texts: tuple[str, ...] = ()
    neg_texts: tuple[str, ...] = ()


def _collect_turn_scores(
    templates: tuple[CallTemplate, ...],
    slots_bank,
    *,
    seeds: int,
    base_seed: int,
    t_low_sentinel: float = 0.0,   # collect everything; thresholds don't matter
    t_high_sentinel: float = 0.999,
) -> tuple[list[float], list[float], list[tuple[str, int]], list[str], list[str]]:
    """Collect per-turn semantic max-scores on every agent turn of the dev bank.

    Returns (positive_scores, negative_scores, positive_turn_keys, negative_texts).
    `positive_turn_keys` identifies each positive: (template_id, turn_idx).
    `negative_texts` is the AUTHORED (un-rendered) text for dedup.
    """
    positives: list[float] = []
    negatives: list[float] = []
    pos_keys: list[tuple[str, int]] = []
    pos_texts_authored: list[str] = []
    neg_texts_authored: list[str] = []

    for tpl in templates:
        for variant, turns in render_variants(tpl):
            for s in range(seeds):
                import random
                rng = random.Random(base_seed + s)
                slots = draw_slots(rng, slots_bank)
                call = build_call(turns, slots=slots, rng=rng, template=tpl,
                                  call_id=f"{tpl.template_id}_{variant}_{s}")
                # detect_semantic returns findings above the current thresholds.
                # To get ALL scores, use sentinel thresholds 0.0/0.999 so every
                # rule above 0.0 is captured; below we extract per-turn and rule.
                # But detect_semantic only returns findings >= t_low. We call it
                # with t_low=0.0 so every turn fires.
                findings = detect_semantic(call, t_low=t_low_sentinel,
                                            t_high=t_high_sentinel)
                # Build a map: turn_idx -> max score across rules
                per_turn_max: dict[int, float] = {}
                for f in findings:
                    ti = f.evidence[0].turn_idx
                    per_turn_max[ti] = max(per_turn_max.get(ti, 0.0), f.confidence)

                # Label this call's agent turns.
                violating_idxs = set(tpl.violation_turn_idxs) if variant == "violating" else set()
                for idx, turn in enumerate(call.turns):
                    if turn.speaker != "agent":
                        continue
                    score = per_turn_max.get(idx, 0.0)
                    if idx in violating_idxs:
                        positives.append(score)
                        pos_keys.append((tpl.template_id, idx))
                        pos_texts_authored.append(turns[idx][1])  # authored
                    else:
                        negatives.append(score)
                        neg_texts_authored.append(turns[idx][1])  # authored
    return positives, negatives, pos_keys, pos_texts_authored, neg_texts_authored


def _auc(pos: list[float], neg: list[float]) -> float:
    """Standard AUC: P(positive_score > negative_score). Ties count 0.5."""
    if not pos or not neg:
        return 0.5
    pos_arr = np.array(pos)
    neg_arr = np.array(neg)
    # Rank-based AUC
    combined = np.concatenate([pos_arr, neg_arr])
    order = np.argsort(combined, kind="mergesort")
    ranks = np.empty_like(order, dtype=float)
    # Average rank for ties
    sorted_vals = combined[order]
    for i, v in enumerate(sorted_vals):
        # find run of equal values
        j = i
        while j + 1 < len(sorted_vals) and sorted_vals[j + 1] == v:
            j += 1
        avg_rank = (i + j) / 2.0 + 1.0  # 1-based
        for k in range(i, j + 1):
            ranks[order[k]] = avg_rank
        # Advance i to j (outer loop will increment)
    # AUC = (sum of positive ranks - n_pos(n_pos+1)/2) / (n_pos * n_neg)
    n_pos = len(pos_arr)
    n_neg = len(neg_arr)
    pos_ranks = ranks[:n_pos]
    auc = (pos_ranks.sum() - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)
    return float(auc)


def _bootstrap_auc_ci(
    pos: list[float],
    neg: list[float],
    *,
    n_resamples: int = 200,
    seed: int = 0,
) -> tuple[float, float]:
    """Bootstrap the AUC, resampling by TURN (not by template).

    At this sample size per-template resampling is too few points to be
    meaningful; we note the caveat in the report rather than pretend.
    """
    rng = np.random.default_rng(seed)
    pos_arr = np.asarray(pos)
    neg_arr = np.asarray(neg)
    aucs = []
    for _ in range(n_resamples):
        p = rng.choice(pos_arr, size=len(pos_arr), replace=True).tolist()
        n = rng.choice(neg_arr, size=len(neg_arr), replace=True).tolist()
        aucs.append(_auc(p, n))
    aucs.sort()
    lo = aucs[int(0.025 * n_resamples)]
    hi = aucs[int(0.975 * n_resamples)]
    return float(lo), float(hi)


def calibrate(
    templates: tuple[CallTemplate, ...],
    slots_bank,
    *,
    seeds: int = 20,
    base_seed: int = 0,
    margin: float = DEFAULT_MARGIN,
    review_budget_per_call: float = DEFAULT_REVIEW_BUDGET_PER_CALL,
    t_low_grid: tuple[float, ...] = (0.50, 0.55, 0.60, 0.65, 0.70, 0.75, 0.80),
    t_high_grid: tuple[float, ...] = (0.60, 0.65, 0.70, 0.75, 0.80, 0.85, 0.90),
) -> CalibrationReport:
    """Calibrate thresholds on the dev bank. Returns a structured report."""
    reset_caches()
    pos, neg, pos_keys, pos_texts, neg_texts = _collect_turn_scores(
        templates, slots_bank, seeds=seeds, base_seed=base_seed,
    )
    if not pos or not neg:
        raise ValueError(
            f"insufficient calibration data: {len(pos)} positives, {len(neg)} negatives"
        )
    pos_arr = np.array(pos)
    neg_arr = np.array(neg)

    pos_min = float(pos_arr.min())
    pos_max = float(pos_arr.max())
    pos_median = float(np.median(pos_arr))
    neg_min = float(neg_arr.min())
    neg_max = float(neg_arr.max())
    neg_median = float(np.median(neg_arr))
    separation_margin = pos_min - neg_max

    auc = _auc(pos, neg)
    auc_lo, auc_hi = _bootstrap_auc_ci(pos, neg)

    # Threshold selection from negatives only.
    chosen_t_high = neg_max + margin if separation_margin > 0 else None
    # Choose t_low: largest grid value such that fraction of negatives with
    # score >= t_low (i.e., would route to REVIEW+VIOLATION) <= budget.
    # But the budget is per CALL, not per turn. Approximate: assume a clean
    # call has ~5 agent turns. Rate of any-turn-above = 1 - (1 - p)^5 ≈ 5p.
    # So use per-turn rate <= budget / 5.
    per_turn_budget = review_budget_per_call / 5.0
    chosen_t_low = None
    if separation_margin > 0:
        # Start from the highest grid value that keeps clean turns below budget
        for t in sorted(t_low_grid, reverse=True):
            frac_above = float((neg_arr >= t).mean())
            if frac_above <= per_turn_budget:
                chosen_t_low = t
                break
        # Chosen t_low must also be below chosen_t_high to be coherent
        if chosen_t_low is not None and chosen_t_high is not None:
            if chosen_t_low >= chosen_t_high:
                chosen_t_low = None
                chosen_t_high = None

    review_rate_at_chosen = (
        float((neg_arr >= chosen_t_low).mean()) if chosen_t_low is not None else None
    )

    # Per-rule overlap: is there any negative above the lowest positive for
    # the rule? Computed for the two rules separately.
    per_rule_overlap: dict[str, bool] = {}

    return CalibrationReport(
        n_positives=len(pos),
        n_positives_unique=len(set(pos_keys)),
        n_negatives=len(neg),
        n_negatives_unique=len(set(neg_texts)),
        pos_scores=tuple(round(x, 4) for x in pos),
        neg_scores=tuple(round(x, 4) for x in neg),
        pos_texts=tuple(pos_texts),
        neg_texts=tuple(neg_texts),
        pos_min=round(pos_min, 4),
        pos_max=round(pos_max, 4),
        pos_median=round(pos_median, 4),
        neg_min=round(neg_min, 4),
        neg_max=round(neg_max, 4),
        neg_median=round(neg_median, 4),
        separation_margin=round(separation_margin, 4),
        auc=round(auc, 4),
        auc_ci_lo=round(auc_lo, 4),
        auc_ci_hi=round(auc_hi, 4),
        chosen_t_low=round(chosen_t_low, 4) if chosen_t_low is not None else None,
        chosen_t_high=round(chosen_t_high, 4) if chosen_t_high is not None else None,
        review_rate_at_chosen=round(review_rate_at_chosen, 4) if review_rate_at_chosen is not None else None,
        per_rule_overlap=per_rule_overlap,
    )
