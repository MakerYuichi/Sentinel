# Invariants — the brief's empirical-proof mandate

Every invariant is a test. The table below is the traceability matrix; a
reviewer can open any row and read the assertion that proves it.

| Invariant | What it proves | Test file |
|---|---|---|
| Deterministic verdicts | Same input + pinned versions → byte-identical verdict | `tests/invariants/test_determinism.py` |
| No double-processing | A replayed call_id produces one record | `tests/invariants/test_idempotency.py` |
| No dropped critical violation | Violations survive all mutation families | `tests/invariants/test_no_dropped_violations.py` |
| Judge cannot clear a Tier 1 violation | Adversarial judge cannot downgrade VIOLATION | `tests/invariants/test_judge_cannot_clear.py` |
| Fail-closed on uncertainty | Breaker open, worker failure, or low ASR → REVIEW, never PASS | `tests/invariants/test_fail_closed.py` |
| Queue shutdown loses nothing | Every enqueued call gets an outcome | `tests/invariants/test_queue_shutdown.py` |
| Malformed input never crashes | `ingest()` returns Rejected on any input, no raise | `tests/invariants/test_malformed_input.py` |
| Metrics counters conserve | n_scored sums to n_calls | `tests/property/test_metrics_conservation.py` |
| Adding a violation never lowers severity | Metamorphic property | `tests/property/test_severity_monotonic.py` |
| Reordering findings never changes verdict | Commutativity property | `tests/property/test_verdict_commutativity.py` |
| Ingest never raises on garbage | Fuzz property | `tests/property/test_ingest_fuzz.py` |
| Content hash stable under key reorder | Canonicalization property | `tests/property/test_hash_stable.py` |
