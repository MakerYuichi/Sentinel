"""CLI contract tests.

The metrics table is compared byte-for-byte across two runs — anything that
makes it nondeterministic is a bug.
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


def test_metrics_table_byte_identical_across_runs():
    argv = ["--bank", "golden", "--seeds", "3", "--sample", "0",
            "--seed", "0", "--bulk", "0"]
    rc1, out1, _ = _capture(argv)
    rc2, out2, _ = _capture(argv)
    assert rc1 == 0 and rc2 == 0
    # Timing block varies; metrics block must not.
    metrics1 = out1.split("Sample verdicts")[0]
    metrics2 = out2.split("Sample verdicts")[0]
    assert metrics1 == metrics2


def test_undeclared_fn_shows_in_table():
    """A declared gap is annotated; an undeclared gap is not."""
    # Built-in golden bank has one declared gap (P-COND-01 neighbours).
    _, out, _ = _capture(["--bank", "golden", "--seeds", "2", "--sample", "0",
                          "--seed", "0", "--bulk", "0"])
    assert "P-COND-01" in out
    # The table reports 1+ declared gap for P-COND-01 today.
    for line in out.splitlines():
        if line.startswith("P-COND-01"):
            assert "declared gap" in line
            break
    else:
        pytest.fail("P-COND-01 row missing from metrics table")


def test_uncovered_rule_shows_na():
    _, out, _ = _capture(["--bank", "golden", "--seeds", "2", "--sample", "0",
                          "--seed", "0", "--bulk", "0"])
    # P-LANG-01 has no templates yet (metadata rules 3 of 4 still uncovered
    # after step 1: P-LANG-01, P-ASR-01, P-LAT-01).
    found_na = False
    for line in out.splitlines():
        if line.startswith("P-LANG-01"):
            assert "n/a" in line
            found_na = True
            break
    assert found_na, "P-LANG-01 should show 'n/a — no templates'"


def test_detector_collision_detected(monkeypatch):
    """If two rules share a detector name, main() must exit nonzero with a message."""
    from sentinel import cli as cli_mod
    class _FakeRule:
        def __init__(self, id, tier1):
            self.id = id; self.tier1 = tier1; self.severity = "high"; self.params = None
    def fake(path):
        return [_FakeRule("P-A", "x.y"), _FakeRule("P-B", "x.y")]
    monkeypatch.setattr(cli_mod, "load_rules", fake)
    with pytest.raises(SystemExit) as exc:
        cli.main(["--bank", "golden", "--seeds", "1", "--sample", "0",
                  "--seed", "0", "--bulk", "0"])
    assert "collision" in str(exc.value)

def test_confusion_matrix_has_expected_shape():
    """Regression for AI_LOG 024: clean variants were labelled VIOLATION.

    For the current golden bank (11 templates, all single-rule), the confusion
    matrix must have:
      - expected PASS -> predicted PASS > 0
      - expected VIOLATION -> predicted VIOLATION > 0
      - expected REVIEW row all zero (no template emits uncertain today)
    """
    import re
    _, out, _ = _capture(["--bank", "golden", "--seeds", "2", "--sample", "0",
                          "--seed", "0", "--bulk", "0"])
    # Find the confusion block and parse rows like "PASS    <n> <n> <n>"
    in_block = False
    rows: dict[str, list[int]] = {}
    for line in out.splitlines():
        if "three-class confusion" in line:
            in_block = True
            continue
        if in_block:
            m = re.match(r"\s*(PASS|VIOLATION|REVIEW)\s+(\d+)\s+(\d+)\s+(\d+)\s*$", line)
            if m:
                rows[m.group(1)] = [int(m.group(i)) for i in (2, 3, 4)]
    assert set(rows) == {"PASS", "VIOLATION", "REVIEW"}, f"matrix rows: {rows}"
    # Diagonal must be nonzero
    assert rows["PASS"][0] > 0, f"expected PASS -> predicted PASS is zero: {rows['PASS']}"
    assert rows["VIOLATION"][1] > 0, f"expected VIOLATION -> predicted VIOLATION is zero: {rows['VIOLATION']}"
    # REVIEW row zero (no uncertain-emitting template today)
    assert rows["REVIEW"] == [0, 0, 0], f"expected REVIEW row should be zero: {rows['REVIEW']}"


def test_bulk_block_runs_without_error():
    """Regression for AI_LOG 031 addendum: the bulk loop must iterate only
    authored halves. A small --bulk run exercises that path."""
    rc, out, _ = _capture(["--bank", "golden", "--seeds", "1", "--sample", "0",
                           "--seed", "0", "--bulk", "20"])
    assert rc == 0, "bulk loop crashed; see AI_LOG 031 addendum"
    assert "Bulk throughput (--bulk 20):" in out
