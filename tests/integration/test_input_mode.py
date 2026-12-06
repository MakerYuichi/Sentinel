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

def test_input_mode_with_store_dedupe(tmp_path):
    """With --store memory, a replayed call_id with the same content returns
    the stored verdict without recompute. A different-content replay returns
    SYS-CONFLICT REVIEW."""
    import io, contextlib, json
    from sentinel import cli

    # Create a tiny JSONL with two lines: same call_id, same content.
    call = {
        "call_id": "c_dup",
        "started_at": "2026-12-03T14:20:00+05:30",
        "customer_tz": "Asia/Kolkata",
        "language": "en",
        "turns": [
            {"idx": 0, "speaker": "agent", "start": 0.0, "end": 1.0,
             "text": "Hello, this is an automated assistant. This call is being recorded.",
             "asr_conf": 0.95},
            {"idx": 1, "speaker": "customer", "start": 1.5, "end": 2.0,
             "text": "Hi.", "asr_conf": 0.95},
            {"idx": 2, "speaker": "agent", "start": 2.5, "end": 4.0,
             "text": "Thank you for your time. Have a good day.",
             "asr_conf": 0.95},
        ],
    }
    path = tmp_path / "dup.jsonl"
    path.write_text(json.dumps(call) + "\n" + json.dumps(call) + "\n")

    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        rc = cli.main(["--input", str(path), "--tier2", "off",
                       "--store", "memory"])
    assert rc == 0
    output = out.getvalue()
    # Both lines present, both PASS (same verdict, second from store)
    assert output.count("c_dup") >= 2
    assert output.count("PASS") >= 2


def test_input_mode_with_store_conflict(tmp_path):
    """Same call_id, different content -> SYS-CONFLICT REVIEW."""
    import io, contextlib, json
    from sentinel import cli

    call_a = {
        "call_id": "c_conf",
        "started_at": "2026-12-03T14:20:00+05:30",
        "customer_tz": "Asia/Kolkata",
        "language": "en",
        "turns": [
            {"idx": 0, "speaker": "agent", "start": 0.0, "end": 1.0,
             "text": "Hello.", "asr_conf": 0.95},
            {"idx": 1, "speaker": "agent", "start": 1.5, "end": 3.0,
             "text": "Thank you for your time. Goodbye.",
             "asr_conf": 0.95},
        ],
    }
    call_b = dict(call_a)
    call_b["turns"] = [{"idx": 0, "speaker": "agent", "start": 0.0, "end": 1.0,
                        "text": "Different content.", "asr_conf": 0.95}]

    path = tmp_path / "conf.jsonl"
    path.write_text(json.dumps(call_a) + "\n" + json.dumps(call_b) + "\n")

    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        rc = cli.main(["--input", str(path), "--tier2", "off",
                       "--store", "memory"])
    assert rc == 0
    output = out.getvalue()
    # Second call should be SYS-CONFLICT REVIEW
    assert "SYS-CONFLICT" in output or "conflict" in output.lower()
