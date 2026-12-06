"""--input mode: audit arbitrary JSONL calls."""

import io
import contextlib
from pathlib import Path

import pytest

from sentinel import cli


EXAMPLE = Path(__file__).resolve().parents[2] / "data" / "example_calls.jsonl"


def _capture(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = cli.main(argv)
    return rc, out.getvalue(), err.getvalue()


def test_input_mode_reads_example_file():
    rc, out, _ = _capture(["--input", str(EXAMPLE), "--tier2", "off"])
    assert rc == 0
    assert "INPUT MODE" in out
    assert "ex_clean_01" in out
    assert "ex_violation_01" in out
    assert "ex_malformed_01" in out


def test_input_mode_clean_call_is_pass():
    rc, out, _ = _capture(["--input", str(EXAMPLE), "--tier2", "off"])
    assert rc == 0
    # Find the line for ex_clean_01 and assert its status
    for line in out.splitlines():
        if line.startswith("ex_clean_01\t"):
            assert "\tPASS\t" in line, f"expected PASS, got: {line}"
            return
    pytest.fail("ex_clean_01 not in output")


def test_input_mode_violation_call_is_violation():
    rc, out, _ = _capture(["--input", str(EXAMPLE), "--tier2", "off"])
    for line in out.splitlines():
        if line.startswith("ex_violation_01\t"):
            assert "\tVIOLATION\t" in line, f"expected VIOLATION, got: {line}"
            return
    pytest.fail("ex_violation_01 not in output")


def test_input_mode_malformed_is_review_not_crash():
    rc, out, _ = _capture(["--input", str(EXAMPLE), "--tier2", "off"])
    for line in out.splitlines():
        if line.startswith("ex_malformed_01\t"):
            assert "\tREVIEW\t" in line, f"expected REVIEW, got: {line}"
            return
    pytest.fail("ex_malformed_01 not in output")


def test_input_mode_missing_file_errors_cleanly():
    rc, out, err = _capture(["--input", "/nonexistent/path.jsonl"])
    assert rc == 1
    assert "input file not found" in err
