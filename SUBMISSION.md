# SUBMISSION — Sentinel

**Problem Number & Title:** Problem 4 — AI Voice Agent Safety & Invariant Verification
**Candidate Name:** Sanchi Agarwal
**Institution & Roll Identifier:** Vellore Institute of Technology | 23BCE11564
**GitHub Repository Link:** https://github.com/MakerYuichi/Sentinel
**Target Commit Hash:** bbfb32d445c7734b8e27ae0e3396597da3e1a938

## 1. Problem Definition

Autonomous voice agents operating at ~100,000 calls/day need continuous post-call compliance auditing: given a transcript (turns, timestamps, ASR confidence, language, calling-window metadata), apply a 12-rule policy (`policy/policy.yaml`) and return **PASS / VIOLATION / REVIEW** with evidence spans (turn index, timestamps, rule, tier, confidence). Requirements: fail closed on uncertainty; deterministic output; the LLM judge may escalate but never clear a Tier 1 violation; Docker-only, offline runtime.

## 2. Solution Approach with use-case

`python -m sentinel.cli --input calls.jsonl` (or `make run` for the golden-bank demo):

1. **Ingest/normalize** — schema-validate each call; malformed input → REVIEW with `SYS-MALFORMED`.
2. **Tier 1 (deterministic)** — 12 detectors: state machines (greeting disclosure, verify-before-disclose, escalation, closing), phrase lists (threats, guaranteed approval), metadata checks (08:00–19:00 customer-TZ window, language match, ASR floor 0.6, latency bounds), PII-spoken-without-verification.
3. **Tier 2 (semantic)** — embed agent turns with `BAAI/bge-small-en-v1.5` (fastembed/ONNX, 384-dim, L2-normalized); max cosine vs per-rule example banks; bands `<0.685` clear, `[0.685,0.75)` uncertain→REVIEW, `≥0.75` violation.
4. **Tier 3 (LLM judge)** — Groq `llama-3.1-8b-instant`, strict JSON, judges P-COND-01/02; record-replay cache keeps grading offline-safe; timeout/rate-limit → `uncertain`, never `safe`.
5. **Aggregate** — VIOLATION > REVIEW > PASS; sorted findings → byte-identical output; store verdicts.

**Trade-offs:** precision-first Tier 1, plus a bounded semantic layer buying +0.33 recall on the two conduct rules Tier 1 misses, at Tier 2 latency cost. The two-threshold band converts embedding uncertainty into human review rather than guessing.

## 3. User Interface Design

CLI only (`python -m sentinel.cli`, or `make run` / `make bench` in the Makefile): per-rule metrics table, `--input calls.jsonl` for auditing arbitrary calls, `--mode async --workers N` for concurrent runs. Verdict output is machine-readable; no TUI.

## 4. System Architecture & Technical Approach

Pipeline: **Ingest → Tier 1 → Tier 2 → Tier 3 → Aggregator → Store**. Tier 1 detectors are pure functions over the typed `Call` schema — no ML. Tier 2 uses ONNX via fastembed (no torch); model baked into the image at `/opt/fastembed` with `HF_HUB_OFFLINE=1`. Concurrency: bounded `asyncio.Queue` (blocking `put` backpressure, `put_or_shed` for API producers), sequence-numbered exactly-once outcomes so async output matches sync byte-for-byte; workers run `detect_semantic` via `asyncio.to_thread` under a lock plus a lock-guarded 50k-entry LRU cache. A CLOSED/OPEN/HALF_OPEN breaker skips Tier 2 after 3 consecutive slow/failed calls → REVIEW. Bank matrices precomputed per rule; confidences rounded to 3 decimals for determinism.

## 5. Invariants, Concurrency & Edge Conditions

- **Judge cannot clear:** Tier 3 verdicts are advisory; `safe` emits no finding and `aggregate()` ignores judge status under VIOLATION precedence — proved by an `AlwaysSafeJudge` adversarial test.
- **Fail closed:** malformed input, low ASR confidence, Tier 2 uncertainty/skip, judge unavailable/malformed JSON → REVIEW, never PASS. `Verdict.__post_init__` rejects PASS-with-findings and VIOLATION-without-violation.
- **Determinism:** pinned base `python:3.11.9-slim-bookworm`, hashed `requirements.lock`, sorted findings; byte-identical-output tests.
- **Queue:** zero dropped work under burst; retries only transient errors; poison calls → REVIEW after 3 attempts.
- **Edges tested:** speaker-swap chaos, Hinglish (heldout-only), disfluencies, ASR homophones, empty agent turns, zero-norm embeddings, breaker mid-flight.
- **Tier 3 evidence anchor:** Tier 3 violation evidence spans anchor to the first agent turn, not the actual violation turn — Groq returns a call-level verdict, not a turn index. The note field says *"tier3 judge flagged X"* so a reviewer knows the span is the anchor, not the source. A turn-indexed judge output would tighten this; not implemented for time.

## 6. Empirical Benchmarks & Performance Metrics

Apple Silicon, Docker `linux/amd64`:

- **Burst:** 10,000 calls / 4 workers → 102.9 calls/s, p50 0.2 ms, p95 92 ms, p99 144 ms, 0 failures, breaker closed.
- **`make run`:** 1,100 calls in 37 s; bulk 5,000 calls in 10.6 s (~473 calls/s) — 4.8× under the 180 s gate.
- **Tier ablation (golden, 1,100 calls):** P-COND-01/02 recall 0.667 → 1.000 (+0.333); other rules identical.
- **Mutation ablation:** base 0.909/0.909 recall/precision; paraphrase 0.864/0.905 exposing Tier 1 word-order brittleness (`"outstanding amount"` → `"amount outstanding"`) — the documented Tier 2 target; `asr_error`/`disfluency` preserve; `low_confidence` correctly yields REVIEW via precedence.
- **Tier 2 calibration:** dev AUC 0.985; at (0.685, 0.75): VIOLATION recall 0.706, catch rate 0.941, clean FP 0.4%, clean REVIEW 1.1%.
- **Build:** cold 243.8 s (170.7 s pip, 65.6 s model bake); offline load under `--network none` OK.

## 7. Trade-Off Analysis & Scalability Limits

- **Space vs. speed:** embedding caches (≈200 MB cap) trade memory for no re-embedding; bank matrices precomputed per rule.
- **Flexibility vs. determinism:** the judge sits behind a protocol + replay cache so grading is reproducible; cost is an 8 s timeout risk per rule.
- **10× bottleneck:** single-process ONNX is CPU-bound. Remediation: shard across worker processes (model load is 1–2 s), batch turns globally, GPU/quantized model.
- **Limit:** the breaker cannot interrupt an in-flight hung inference — it only gates future calls.

## 8. AI Assistance Audit Log (Mandatory)

**Tools:** AI-assisted agent sessions for implementation, tests, benchmarks; 57 logged entries in `AI_LOG.md`.

**Flawed-logic instance:** the mutation engine derived `expected_verdict_status` for *clean* variants using the rule the *violating* variant violated — misattributing violations in the ablation matrix. Caught by impossible per-row counts. Fix: label clean variants from their own rules via shared `status_from_statuses()` precedence; added a byte-identical-metrics regression test. Also logged: unpinned `FROM python:slim` broke reproducibility → pinned `3.11.9-slim-bookworm` with an enforcing meta-test.
