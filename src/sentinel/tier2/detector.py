"""Tier 2 semantic detector.

For each agent turn, embed it and compute max cosine similarity against each
`violation`-polarity rule's example bank. Three-band routing:

    score <  T_LOW               -> clear (no finding)
    T_LOW <= score < T_HIGH      -> uncertain (fail closed to REVIEW)
    score >= T_HIGH              -> violation

The threshold pair (T_LOW, T_HIGH) is calibrated on the dev bank's positive
and negative agent turns; see bench/calibration_report.md. It is NOT chosen
from the held-out set.

Confidence is rounded to 3 decimal places before being stored in the Finding.
ONNX float32 outputs differ by small amounts across CPU architectures; a
3-decimal round guarantees byte-identical results across runs on the same
machine, and nearly-identical results across machines.
"""

from __future__ import annotations

import numpy as np

from sentinel.findings import Evidence, Finding
from sentinel.pii_mask import mask_and_truncate
from sentinel.schema import Call
from sentinel.tier2.embedder import bank_matrix, embed_batch
from sentinel.tier2.example_bank import EXAMPLE_BANK


# Thresholds from 5.4 calibration on the dev bank (bench/calibration_report.md,
# bench/calibration_sweep.md, bench/calibration_fine_sweep.md).
#
# The score distributions overlap (pos_min=0.661, neg_max=0.752, margin=-0.091)
# so no threshold pair catches every threat with zero false alarms. The fine
# sweep of t_low at fixed t_high=0.75 shows a clear plateau in [0.685, 0.700]:
#   t_low=0.685: threats_cleared=0.0588, clean_REVIEW=0.0112, recall=0.7059
#   t_low=0.690: threats_cleared=0.0588, clean_REVIEW=0.0110, recall=0.7059
#   t_low=0.695: threats_cleared=0.0588, clean_REVIEW=0.0110, recall=0.7059
#   t_low=0.700: threats_cleared=0.0588, clean_REVIEW=0.0108, recall=0.7059
# Below 0.685, clean_REVIEW climbs steeply (0.680→0.665 costs 17% REVIEW
# for one more threat). Above 0.705, threats_cleared doubles for no saving.
# 0.685 is the knee: 1 step above the REVIEW shoulder, at the plateau's
# cost minimum.
#
# Operating point at (0.685, 0.75):
#   - VIOLATION recall:  0.706  (12/17 dev positives)
#   - catches (VIOLATION + REVIEW): 0.941  (16/17)
#   - clean false-positive rate: 0.004 (0.4% of clean turns)
#   - clean REVIEW rate: 0.011 (1.1% of clean turns routed to human review)
T_LOW = 0.685
T_HIGH = 0.75


def detect_semantic(
    call: Call,
    *,
    t_low: float = T_LOW,
    t_high: float = T_HIGH,
) -> list[Finding]:
    """Run Tier 2 on every agent turn, against every rule in the bank.

    Returns a list of Findings. Empty list if no rule scores above t_low on
    any agent turn.
    """
    if not EXAMPLE_BANK:
        return []

    agent_turns = [(i, t) for i, t in enumerate(call.turns) if t.speaker == "agent"]
    if not agent_turns:
        return []

    # Batch-embed any agent turns not already cached.
    # embed_batch handles the model call; individual hits are handled below.
    # Batch-embed any agent turns not already cached. The cache access is
    # mediated by the embedder's public interface (not by importing the raw
    # dict) so the lock is honored and the LRU position is correct.
    from sentinel.tier2.embedder import _cache_turn, _get_cached
    missing_texts = [t.text for _, t in agent_turns if _get_cached(t.text) is None]
    if missing_texts:
        vectors = embed_batch(missing_texts)
        for text, vec in zip(missing_texts, vectors):
            _cache_turn(text, vec)

    # Every agent turn is now cacheable via _get_cached.
    turn_matrix = np.stack([_get_cached(t.text) for _, t in agent_turns])  # (n_turns, 384)

    findings: list[Finding] = []
    for rule_id, examples in EXAMPLE_BANK.items():
        bank = bank_matrix(rule_id, examples)  # (n_examples, 384), cached
        # Cosine similarity is a dot product because both sides are L2-normalized.
        scores = turn_matrix @ bank.T  # (n_turns, n_examples)
        max_per_turn = scores.max(axis=1)  # (n_turns,)

        for (turn_idx, turn), score_f32 in zip(agent_turns, max_per_turn):
            score = round(float(score_f32), 3)
            if score < t_low:
                continue
            status = "violation" if score >= t_high else "uncertain"
            findings.append(Finding(
                rule_id=rule_id,
                tier="tier2",
                status=status,
                evidence=(Evidence(
                    turn_idx=turn_idx,
                    start=turn.start,
                    end=turn.end,
                    text_masked=mask_and_truncate(turn.text),
                    note=f"semantic score {score:.3f} vs {rule_id} bank",
                ),),
                confidence=score,
                reason=f"semantic similarity {score:.3f}",
            ))
    return findings
