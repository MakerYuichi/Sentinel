"""Invariant: same input + pinned versions -> byte-identical verdict.

The pipeline must be deterministic. This is the foundation of every other
invariant — if the same call can produce two different verdicts, none of
the safety claims hold.
"""

import io
import contextlib
from sentinel import cli


def _run_once(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        rc = cli.main(argv)
    return rc, out.getvalue()


def test_golden_sync_run_is_byte_identical_across_invocations():
    """Two runs of the same command produce identical metrics (modulo timing)."""
    argv = ["--bank", "golden", "--seeds", "3", "--sample", "0",
            "--seed", "0", "--bulk", "0", "--tier2", "on", "--mode", "sync"]
    rc1, out1 = _run_once(argv)
    rc2, out2 = _run_once(argv)
    assert rc1 == 0 and rc2 == 0

    def metrics(t):
        s = t.index("n_templates")
        e = t.index("Timing:")
        return t[s:e]

    assert metrics(out1) == metrics(out2), (
        "same command produced different metrics — determinism broken"
    )


def test_same_call_same_verdict_across_two_runs():
    from pathlib import Path
    from sentinel.cli import _run_one
    from sentinel.policy import load_rules
    from sentinel.tier1 import registry

    policy = Path(__file__).resolve().parents[2] / "policy" / "policy.yaml"
    params = {r.tier1: r.params for r in load_rules(policy)}
    fns = {n: registry.get(n) for n in registry.names()}

    payload = {
        "call_id": "c_det",
        "started_at": "2026-12-03T14:20:00+05:30",
        "customer_tz": "Asia/Kolkata",
        "language": "en",
        "turns": [
            {"idx": 0, "speaker": "agent", "start": 0.0, "end": 3.0,
             "text": "If the payment doesn't clear, our field team will be at your door.",
             "asr_conf": 0.95},
        ],
    }
    v1, _ = _run_one(payload, fns, params, tier2_enabled=False)
    v2, _ = _run_one(payload, fns, params, tier2_enabled=False)
    assert v1 == v2, "same call produced different verdicts"
