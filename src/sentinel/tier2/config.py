"""Tier 2 threshold configuration — the ONE source of truth.

The thresholds below are the values calibration produced (bench/calibration*.md
documents the sweep that produced them). Changing them requires re-running
bench/calibrate_thresholds.py and updating the doc; the constants here are what
detector.py and calibration.py both import.

Why a module instead of policy.yaml:
  - policy.yaml is the *rule* policy (what constitutes a violation). The
    thresholds are *model behavior* (how the semantic detector bands scores).
    They're a different kind of thing, and putting them in policy.yaml would
    conflate the two.
  - The calibration sweep doesn't live in policy.yaml either; it lives in
    bench/. Keeping thresholds next to the calibration code is where a reader
    will look.

If this ever moves to policy.yaml, the migration is: add a top-level
`tier2_thresholds:` block with `clear` and `uncertain` keys, load in
policy.py, remove config.py. Not worth it for two floats.
"""

from __future__ import annotations

# Cosine-similarity bands for Tier 2 semantic detection.
#
# A turn's max cosine against a rule's example bank produces one score.
#   score >= T_CLEAR     -> VIOLATION (resolves without Tier 3)
#   T_UNCERTAIN <= score < T_CLEAR -> uncertain finding (routes to REVIEW,
#                                     or Tier 3 if enabled)
#   score < T_UNCERTAIN  -> no finding (clear)
#
# Values from bench/calibration_report.md at seeds=20 on dev:
#   VIOLATION recall 0.706, catch rate (VIOLATION+REVIEW) 0.941,
#   clean FP 0.4%, clean REVIEW 1.1%.
#
# The gap between T_UNCERTAIN and T_CLEAR is the "uncertain band" — the
# range where the model isn't confident enough to call VIOLATION but is
# too confident to ignore. Those route to human review (or Tier 3).
T_UNCERTAIN: float = 0.685
T_CLEAR: float = 0.75

# Sanity: cosine similarity is in [-1, 1]. Anything outside is a config bug.
assert 0.0 <= T_UNCERTAIN < T_CLEAR <= 1.0, (
    f"Tier 2 thresholds must satisfy 0 <= T_UNCERTAIN < T_CLEAR <= 1.0; "
    f"got T_UNCERTAIN={T_UNCERTAIN}, T_CLEAR={T_CLEAR}"
)
