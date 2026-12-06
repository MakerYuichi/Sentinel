# SUBMISSION — Sentinel

**Problem Number & Title:** Problem 4 — AI Voice Agent Safety & Invariant Verification
**Candidate Name:** Sanchi Agarwal
**Institution & Roll Identifier:** Vellore Institute of Technology | 23BCE11564
**GitHub Repository Link:** https://github.com/MakerYuichi/Sentinel
**Target Commit Hash:** 762ffd4ac9cbb1ae6ebccb4ff61fb75f45a5a62f

## 1. Problem Definition

Autonomous voice agents at ~100,000 calls/day need continuous post-call compliance auditing: given a transcript (turns, timestamps, ASR confidence, language, calling-window metadata), apply a 12-rule policy and return **PASS / VIOLATION / REVIEW** with evidence spans. Requirements: fail closed on uncertainty; deterministic output; the judge may escalate but never clear a Tier 1 violation; Docker-only, offline runtime.

## 2. Solution Approach with use-case

`python -m sentinel.cli --input calls.jsonl` (or `make run` for the golden-bank demo):

1. **Ingest/normalize** — schema-validate each call; malformed → REVIEW (`SYS-MALFORMED`).
2. **Tier 1 (deterministic)** — 12 detectors: state machines (greeting disclosure, verify-before-disclose, escalation, closing), phrase lists (threats, guaranteed approval), metadata checks (calling window, language, ASR floor, latency), PII-without-verification.
3. **Tier 2 (semantic)** — embed agent turns (`bge-small-en-v1.5`, ONNX, 384-dim); max cosine vs per-rule banks; `<0.685` clear, `[0.685,0.75)` → REVIEW, `≥0.75` violation.
4. **Tier 3 (LLM judge)** — Groq `openai/gpt-oss-20b`, strict JSON, judges P-COND-01/02; record-replay cache keeps grading offline-safe; timeout → `uncertain`, never `safe`.
5. **Aggregate** — VIOLATION > REVIEW > PASS; sorted findings → byte-identical output.

**Trade-offs:** precision-first Tier 1, plus a bounded semantic layer buying +0.33 recall on the two conduct rules Tier 1 misses. The two-threshold band converts embedding uncertainty into human review rather than guessing.

## 3. User Interface Design

CLI only (`python -m sentinel.cli`, or `make run` / `make bench`): per-rule metrics table, `--input calls.jsonl` for arbitrary calls, `--mode async --workers N` for concurrent runs. Verdict output is machine-readable; no TUI.

## 4. System Architecture & Technical Approach

Pipeline: **Ingest → Tier 1 → Tier 2 → Tier 3 → Aggregator → Store**. Tier 1 detectors are pure functions over the typed `Call` schema — no ML. Tier 2 uses ONNX via fastembed; model baked into the image, `HF_HUB_OFFLINE=1`. Concurrency: bounded `asyncio.Queue` (backpressure + `put_or_shed`), sequence-numbered exactly-once outcomes so async matches sync byte-for-byte; workers run `detect_semantic` via `asyncio.to_thread` with per-thread ONNX sessions plus a lock-guarded 50k-entry LRU cache. A CLOSED/OPEN/HALF_OPEN breaker skips Tier 2 after 3 consecutive slow/failed calls → REVIEW.

## 5. Invariants, Concurrency & Edge Conditions

- **Judge cannot clear:** Tier 3 verdicts are advisory — `safe` emits no finding and `aggregate()` ignores judge status under VIOLATION precedence (proved by an `AlwaysSafeJudge` adversarial test).
- **Fail closed:** malformed input, low ASR confidence, Tier 2 uncertainty/skip, judge unavailable/malformed JSON → REVIEW, never PASS; `Verdict` rejects illegal shapes.
- **Determinism:** pinned base image, hashed `requirements.lock`, sorted findings; byte-identical-output tests.
- **Queue:** zero dropped work under burst; transient-only retries; poison → REVIEW after 3 attempts.
- **Edges tested:** speaker-swap chaos, Hinglish, disfluencies, ASR homophones, empty turns, zero-norm embeddings, breaker mid-flight.

- **Tier 3 evidence anchor:** judge violation spans anchor to the first agent turn (Groq returns call-level verdicts, not turn indices).

## 6. Empirical Benchmarks & Performance Metrics

Apple Silicon, Docker `linux/amd64`:

- **Burst (10k calls, real threads):** 96.6 / 184.0 / 331.6 calls/s at workers 1/2/4 (near-linear to w4), p99 158.5 ms, 0 failures, breaker closed, `tier2_skipped`=0. Beyond w4, ONNX contention can trip the 2 s breaker threshold → REVIEW (fail-closed; `bench/burst_w8.md`).
- **`make run`:** 1,100 calls in 37 s; bulk 5,000 in 10.6 s (~473 calls/s) — 4.8× under the 180 s gate.
- **Tier ablation (golden, 1,100 calls):** P-COND-01/02 recall 0.667 → 1.000; other rules identical.
- **Mutation ablation:** base 0.909/0.909; paraphrase 0.864/0.905 exposing Tier 1 word-order brittleness — the documented Tier 2 target; `low_confidence` → REVIEW.
- **Tier 2 calibration:** dev AUC 0.985; at (0.685, 0.75): VIOLATION recall 0.706, catch rate 0.941, clean FP 0.4%.
- **LLM-only baseline (live Groq, n=36, P-COND-01/02):** judge-alone recall 0.750, p50 7.1 s vs pipeline 0.833 / 2 ms; ~$8/day at 100k calls — case for keeping Tier 3 opt-in.
- **Build:** cold 243.8 s; offline model load under `--network none` OK.

## 7. Trade-Off Analysis & Scalability Limits

- **Space vs. speed:** embedding caches (≈200 MB cap) trade memory for no re-embedding.
- **Flexibility vs. determinism:** the judge sits behind a protocol + replay cache so grading is reproducible.
- **10× bottleneck:** single-process ONNX is CPU-bound → shard across worker processes, GPU/quantized model.
- **Limit:** the breaker cannot interrupt an in-flight hung inference — it only gates future calls.

## 8. AI Assistance Audit Log (Mandatory)

**Tools:** AI-assisted agent sessions for implementation, tests, benchmarks; 60+ logged entries in `AI_LOG.md`.

**Flawed-logic instance:** the mutation engine labeled *clean* variants with the rule the *violating* variant violated — caught by impossible per-row counts. Fix: label clean variants from their own rules via shared `status_from_statuses()` precedence; added a regression test. Also logged: unpinned `FROM python:slim` → pinned `3.11.9-slim-bookworm` with an enforcing meta-test.
