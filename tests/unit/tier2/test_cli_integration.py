"""Integration tests for Tier 2 wiring in the CLI.

The CLI runs Tier 1 always; Tier 2 runs unless --tier2 off. These tests
assert the wiring, not the semantic scores (which are calibrated in 5.4).
"""

import io
import contextlib

import pytest

from sentinel import cli


def _capture(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = cli.main(argv)
    return rc, out.getvalue(), err.getvalue()


def test_tier2_on_by_default():
    """Without --tier2, the metrics header says Tier 2 is on."""
    rc, out, _ = _capture(["--bank", "golden", "--seeds", "1", "--sample", "0",
                           "--seed", "0", "--bulk", "0"])
    assert rc == 0
    # The header now says "Pipeline: Tier 1 + Tier 2 (on)"
    assert "Tier 1 + Tier 2 (on)" in out
    assert "Tier 1 + Tier 2 (off)" not in out


def test_tier2_off_flag():
    """--tier2 off suppresses the semantic tier."""
    rc, out, _ = _capture(["--bank", "golden", "--seeds", "1", "--sample", "0",
                           "--seed", "0", "--bulk", "0", "--tier2", "off"])
    assert rc == 0
    assert "Tier 1 + Tier 2 (off)" in out
    assert "Tier 1 + Tier 2 (on)" not in out


def test_tier2_does_not_break_rejected_path():
    """Tier 2 is skipped on Rejected input; malformed call still produces
    REVIEW via SYS-MALFORMED, not a crash."""
    from sentinel.ingest import ingest
    from sentinel.verdict import aggregate
    # Direct unit check: Rejected input through the same code path
    r = ingest({"not": "a valid call"})
    v, findings = aggregate(r, ()), []
    assert v.status == "REVIEW"
    assert any(f.rule_id == "SYS-MALFORMED" for f in v.findings)

def test_tier2_off_no_gap_closed_spam():
    """With --tier2 off, declared Tier 1 gaps must remain closed — they
    are claims about Tier 1, and Tier 1 hasn't caught them."""
    rc, out, err = _capture(["--bank", "golden", "--seeds", "2", "--sample", "0",
                              "--seed", "0", "--bulk", "0", "--tier2", "off"])
    assert rc == 0
    assert "gap closed" not in err, (
        f"gap-closed messages fired with --tier2 off, meaning either the flag "
        f"isn't propagating or the gap check is reading Tier 2 findings. "
        f"stderr: {err[:500]}"
    )


def test_tier2_on_does_not_spam_gap_closed():
    """With --tier2 on, Tier 2 may legitimately catch what Tier 1 misses —
    but the gap check must only fire on Tier 1 findings, so no 'gap closed'
    messages should print (the gaps are Tier 1's, and Tier 1 still misses them)."""
    rc, out, err = _capture(["--bank", "golden", "--seeds", "2", "--sample", "0",
                              "--seed", "0", "--bulk", "0", "--tier2", "on"])
    assert rc == 0
    assert "gap closed" not in err, (
        f"gap-closed messages fired with --tier2 on, meaning the gap check is "
        f"reading Tier 2 findings. Tier 1's declared gaps should remain gaps. "
        f"stderr: {err[:500]}"
    )
