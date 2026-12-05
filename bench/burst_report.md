# Burst benchmark

- **n calls**: 100000
- **workers**: 4
- **wall clock**: 203.7s
- **throughput**: 490.9 calls/sec
- **p50 latency**: 0.2ms
- **p95 latency**: 0.3ms
- **p99 latency**: 89.6ms
- **peak queue depth**: 64
- **worker failures**: 0
- **shutdown outcomes**: 0
- **outcomes recorded**: 100000
- **breaker final state**: closed

## Effective sample size

n=100000 calls cycled from the golden bank's 33 templates × 4 mutation families. Effective distinct scenarios = 33 × 4 = 132.

## What the numbers mean

- **Wall clock** includes all 100000 audits end to end (queue put, Tier 1, Tier 2, aggregate, store-not-used here).
- **p99 latency** is the 99th percentile of per-call audit time. A high p99 with low p50 means the tail is dominated by contention or slow Tier 2 inference, not average load.
- **Worker failures == 0** and **shutdown outcomes == 0** are the must-pass invariants for the burst run. If either is nonzero, the queue dropped work and the numbers are invalid.
- **Peak queue depth** up to maxsize means backpressure propagated correctly; if it sits at 0, the producer never caught up to the workers (fine) or maxsize is too large.
