# SUBMISSION — Sentinel

**Problem Number & Title:** Problem 4 — AI Voice Agent Safety & Invariant Verification
**Candidate Name:** Sanchi Agarwal
**Institution & Roll Identifier:** Vellore Institute of Technology | 23BCE11564
**GitHub Repository Link:** https://github.com/MakerYuichi/Sentinel
**Target Commit Hash:** 762ffd4ac9cbb1ae6ebccb4ff61fb75f45a5a62f

## 1. Problem Definition

Autonomous voice agents at ~100,000 calls/day need continuous post-call compliance auditing: given a transcript (turns, timestamps, ASR confidence, language, calling-window metadata), apply a 12-rule policy and return **PASS / VIOLATION / REVIEW** with evidence spans. Requirements: fail closed on uncertainty; deterministic output; the judge may escalate but never clear a Tier 1 violation; Docker-only runtime.

## 2. Solution Approach with use-case

`python -m sentinel.cli --input calls.jsonl` (or `make run` for the golden-bank demo):

1. **Ingest/normalize** — schema-validate each call; malformed → REVIEW (`SYS-MALFORMED`).
2. **Tier 1 (deterministic)** — 12 detectors: state machines (disclosure, verify-before-disclose, escalation, closing), phrase lists, metadata checks (window, language, ASR floor, latency), PII-without-verification.
3. **Tier 2 (semantic)** — embed agent turns (`bge-small-en-v1.5`, ONNX, 384-dim); max cosine vs per-rule banks; `<0.685` clear, `[0.685,0.75)` → REVIEW, `≥0.75` violation.
4. **Tier 3 (LLM judge)** — Groq `openai/gpt-oss-20b`, strict JSON, judges P-COND-01/02; record-replay cache keeps grading offline-safe; timeout → `uncertain`, never `safe`.
5. **Aggregate** — VIOLATION > REVIEW > PASS; sorted findings → byte-identical output.

**Trade-offs:** deterministic, cheap Tier 1 carries recall on structured rules; a bounded semantic layer adds +0.33 recall on the two conduct rules Tier 1 misses. The two-threshold band converts embedding uncertainty into human review. Held-out results (§6) show Tier 1 phrase lists do not generalise — see the caveat there.

## 3. User Interface Design

CLI only (`python -m sentinel.cli`, `make run`/`make bench`): per-rule metrics, `--input calls.jsonl`, `--mode async --workers N`. Machine-readable output; no TUI.

## 4. System Architecture & Technical Approach

Pipeline: **Ingest → Tier 1 → Tier 2 → Tier 3 → Aggregator → Store**. Tier 1 detectors are pure functions over the typed `Call` schema — no ML. Tier 2 uses ONNX via fastembed; model baked into the image (`HF_HUB_OFFLINE=1`). Concurrency: bounded `asyncio.Queue`, sequence-numbered exactly-once outcomes (async ≡ sync); workers run `detect_semantic` via `asyncio.to_thread` with per-thread ONNX sessions plus a lock-guarded 50k-entry LRU cache. A CLOSED/OPEN/HALF_OPEN breaker skips Tier 2 after 3 consecutive slow/failed calls → REVIEW.

## 5. Invariants, Concurrency & Edge Conditions

- **Judge cannot clear:** Tier 3 verdicts are advisory — `safe` emits no finding and `aggregate()` ignores judge status under VIOLATION precedence (`AlwaysSafeJudge` adversarial test).
- **Fail closed:** malformed input, low ASR confidence, Tier 2 uncertainty/skip, judge unavailable/malformed JSON → REVIEW, never PASS.
- **Determinism:** pinned base image, hashed lockfile, sorted findings; byte-identical tests.
- **Queue:** zero dropped work under burst; transient-only retries; poison → REVIEW.
- **Edges tested:** speaker-swap chaos, Hinglish, disfluencies, ASR homophones, empty turns, zero-norm embeddings, breaker mid-flight.

## 6. Empirical Benchmarks & Performance Metrics

Apple Silicon, Docker `linux/amd64`:

- **Burst (10k calls, real threads):** 96.6 / 184.0 / 331.6 calls/s at workers 1/2/4, p99 158.5 ms, 0 failures, breaker closed; at w8 the breaker opened mid-run → mass REVIEW, cause not isolated (`bench/burst_w8.md`).
- **`make run`:** 1,100 calls in ~30–40 s; bulk 5,000 ~10–11 s (~430–470 calls/s), under the 180 s gate.
- **Tier ablation (golden):** P-COND-01/02 recall 0.667 → 1.000 with Tier 2.
- **Held-out ablation (frozen thresholds, run once):** Tier 1 intent recall = **0.000** → Tier 1+2 = 0.500/1.000 (P-COND-01/02; only 2 distinct violating templates/rule — thin n). Tier 1 also false-positives on heldout clean calls: P-ID-01 precision **0.333**, P-ID-02 **0.500** — phrase-list brittleness Tier 2 cannot clear (VIOLATION precedence). Detectors unchanged since; widening is future work (`bench/heldout_ablation_report.md`).
- **Mutation ablation:** base 0.909/0.909; paraphrase 0.864/0.905 exposes Tier 1 word-order brittleness; `low_confidence` → REVIEW.
- **Tier 2 calibration:** dev AUC 0.985; at (0.685, 0.75): VIOLATION recall 0.706 (**12/17 unique positives**), catch 0.941, clean FP 0.4% (**1/40 unique texts**, seed-weighted).
- **LLM-only baseline (live Groq, n=36):** recall gap vs pipeline is **1 call** — the finding is latency/cost: judge p50 7.1 s vs 2 ms, ~$8/day → Tier 3 stays opt-in.
- **Build:** cold 243.8 s; offline model load OK.

## 7. Trade-Off Analysis & Scalability Limits

- **Space vs. speed:** embedding caches (≈200 MB cap) trade memory for no re-embedding.
- **Flexibility vs. determinism:** the judge sits behind a protocol + replay cache so grading is reproducible.
- **10× bottleneck:** single-process ONNX is CPU-bound → shard workers, GPU/quantized model.
- **Limit:** the breaker cannot interrupt an in-flight hung inference — only gates future calls.

## 8. AI Assistance Audit Log (Mandatory)

**Tools:** AI-assisted sessions for implementation, tests, benchmarks; 65+ logged entries in `AI_LOG.md`.

**Flawed-logic instance:** the mutation engine labeled *clean* variants with the rule the *violating* variant violated — caught by impossible per-row counts. Fix: label clean variants from their own rules via shared `status_from_statuses()` precedence. Also logged: unpinned `FROM python:slim` → pinned base with an enforcing meta-test.
