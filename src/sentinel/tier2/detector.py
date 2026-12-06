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


from sentinel.tier2.config import T_UNCERTAIN, T_CLEAR

# Backward-compat aliases for code that still uses T_LOW/T_HIGH.
# New code should import T_UNCERTAIN/T_CLEAR from config.py.
T_LOW = T_UNCERTAIN
T_HIGH = T_CLEAR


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
