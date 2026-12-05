"""Unit tests for the calibration pure function.

Synthetic banks: no real model, no real dev bank. Tests prove the algorithm
does what the report claims.
"""

import pytest

from sentinel.tier2.calibration import _auc, calibrate


def test_auc_perfect_separation():
    pos = [0.9, 0.85, 0.88]
    neg = [0.2, 0.3, 0.25]
    assert _auc(pos, neg) == 1.0


def test_auc_inverted():
    pos = [0.2, 0.3, 0.25]
    neg = [0.9, 0.85, 0.88]
    assert _auc(pos, neg) == 0.0


def test_auc_overlap():
    pos = [0.5, 0.6, 0.7]
    neg = [0.4, 0.5, 0.6]
    a = _auc(pos, neg)
    assert 0.5 < a < 1.0


def test_calibrate_requires_both_classes():
    with pytest.raises(ValueError, match="insufficient calibration data"):
        # Empty template tuple -> no positives, no negatives
        calibrate((), None, seeds=1)
