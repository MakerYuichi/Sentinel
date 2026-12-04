"""Leakage between the real template banks.

Existence of each bank is checked with importlib.util.find_spec, which does
NOT execute the module — a missing file returns None (cleanly "not built
yet"), while a file that exists but has a broken import will fail on its
first real import elsewhere, loudly.

Each bank's own commit adds its pair-checks here and flips its existence
test from xfail(strict=True) to pass (by deleting the pytest.param marker).

See data/README.md and AI_LOG 033.
"""

import importlib.util

import pytest


def _exists(module_name: str) -> bool:
    """Return True if the module's spec can be found (does not execute it)."""
    return importlib.util.find_spec(module_name) is not None


BANK_MODULES = [
    ("golden",      "sentinel.datagen.templates_golden",    True),   # exists
    ("heldout",     "sentinel.datagen.templates_heldout",   False),  # not yet
    ("dev",         "sentinel.datagen.templates_dev",       False),  # not yet
    ("handwritten", "sentinel.datagen.handwritten",         False),  # not yet
    ("retrieval",   "sentinel.datagen.retrieval_corpus",    False),  # not yet
]


def _param(label, module, exists_today):
    if exists_today:
        return pytest.param(label, module, True, id=label)
    return pytest.param(
        label, module, True,
        id=label,
        marks=pytest.mark.xfail(strict=True, reason=f"{label} bank not yet built"),
    )


@pytest.mark.parametrize("label,module,should_exist", [
    _param("golden",      "sentinel.datagen.templates_golden",   True),
    _param("heldout",     "sentinel.datagen.templates_heldout",  False),
    _param("dev",         "sentinel.datagen.templates_dev",      False),
    _param("handwritten", "sentinel.datagen.handwritten",        False),
    _param("retrieval",   "sentinel.datagen.retrieval_corpus",   False),
])
def test_bank_exists(label, module, should_exist):
    assert _exists(module) == should_exist