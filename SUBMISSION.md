# SUBMISSION — Sentinel

**Problem Number & Title:** Problem 4 — AI Voice Agent Safety & Invariant Verification
**Candidate Name:** Sanchi Agarwal
**Institution & Roll Identifier:** Vellore Institute of Technology | 23BCE11564
**GitHub Repository Link:** https://github.com/MakerYuichi/Sentinel
**Target Commit Hash:** 57c5443f0f91162252859d6d15c84ece80f4d100

## 1. Problem Definition

Autonomous voice agents at ~100,000 calls/day need continuous post-call compliance auditing: given a transcript (turns, timestamps, ASR confidence, metadata), apply a 12-rule policy and return **PASS / VIOLATION / REVIEW** with evidence spans. Requirements: fail closed on uncertainty; deterministic output; the judge escalates but never clears Tier 1; Docker-only runtime.

## 2. Solution Approach with use-case

`python -m sentinel.cli --input calls.jsonl` (or `make run` for the golden-bank demo):

1. **Ingest/normalize** — schema-validate each call; malformed → REVIEW (`SYS-MALFORMED`).
2. **Tier 1 (deterministic)** — 12 detectors: state machines (disclosure, verify-before-disclose, escalation, closing), phrase lists, metadata checks (window, language, ASR floor, latency), PII-without-verification.
3. **Tier 2 (semantic)** — embed agent turns (`bge-small-en-v1.5`, ONNX, 384-dim); max cosine vs per-rule banks; `<0.685` clear, `[0.685,0.75)` → REVIEW, `≥0.75` violation.
4. **Tier 3 (LLM judge)** — Groq `openai/gpt-oss-20b`, strict JSON, judges P-COND-01/02; record-replay cache keeps grading offline-safe; timeout → `uncertain`, never `safe`.
5. **Aggregate** — VIOLATION > REVIEW > PASS; sorted findings → byte-identical output.

**Trade-offs:** deterministic Tier 1 carries structured-rule recall; bounded Tier 2 adds +0.33 on the two conduct rules it misses; the uncertainty band routes to human review. Held-out results (§6) show phrase lists don't generalise.

## 3. User Interface Design

CLI only (`python -m sentinel.cli`, `make run`/`make bench`): per-rule metrics, `--input`, `--mode async --workers N`. Machine-readable; no TUI.

## 4. System Architecture & Technical Approach

Pipeline: **Ingest → Tier 1 → Tier 2 → Tier 3 → Aggregator → Store**. Tier 1 detectors are pure functions over the typed `Call` schema — no ML. Tier 2: ONNX via fastembed, model baked (`HF_HUB_OFFLINE=1`). Concurrency: bounded `asyncio.Queue`, exactly-once outcomes; workers run `detect_semantic` via `asyncio.to_thread` with per-thread ONNX sessions and a lock-guarded 50k LRU cache. A CLOSED/OPEN/HALF_OPEN breaker skips Tier 2 after 3 consecutive slow/failed calls → REVIEW.

## 5. Invariants, Concurrency & Edge Conditions

- **Judge cannot clear:** Tier 3 is advisory — `safe` emits no finding; `aggregate()` ignores judge status under VIOLATION precedence (`AlwaysSafeJudge` test).
- **Fail closed:** malformed input, low ASR confidence, Tier 2 uncertainty/skip, judge down/malformed → REVIEW, never PASS.
- **Determinism:** pinned base image, hashed lockfile, sorted findings; byte-identical tests.
- **Breaker under load:** chaos test injects slow Tier 2 — breaker opens → REVIEW never PASS → half-open recovers; zero dropped work.

## 6. Empirical Benchmarks & Performance Metrics

Apple Silicon, Docker `linux/amd64`:

- **Burst (10k calls, real threads):** 96.6/184.0/331.6 calls/s at w1/2/4, p99 158.5 ms, breaker closed; w8 opened → mass REVIEW (steady-state ONNX contention, amd64 emulation; `bench/burst_w8_prewarm.md`).
- **`make run`:** 1,100 calls ~30–40 s; bulk 5,000 ~10–11 s (~430–470 calls/s), under 180 s gate.
- **Tier ablation (golden):** P-COND-01/02 recall 0.667 → 1.000 with Tier 2.
- **Held-out ablation (frozen, run once):** Tier-1 intent recall **0.000** → 0.500/1.000 with Tier 2 (P-COND-01/02; 2 templates/rule — thin n). Tier-1 FPs on clean calls: P-ID-01 precision **0.333**, P-ID-02 **0.500** — brittleness Tier 2 can't clear; detectors unchanged, widening is future work (`bench/heldout_ablation_report.md`).
- **Mutation ablation:** base 0.909/0.909; paraphrase 0.864/0.905 (1 call) exposes word-order sensitivity; `low_confidence` → REVIEW.
- **Tier 2 calibration:** dev AUC 0.985; at (0.685, 0.75): VIOLATION recall 0.706 (**12/17 unique positives**), catch 0.941, clean FP 0.4% (**1/40 texts**).
- **LLM-only baseline (live Groq, n=36):** recall gap is **1 call** — the finding is latency/cost: judge p50 7.1 s vs 2 ms, ~$8/day → Tier 3 opt-in.
- **Build:** cold ~170–244 s; run ~56 s — each <3 min; offline model load OK.

## 7. Trade-Off Analysis & Scalability Limits

- **Space vs. speed:** ≈200 MB embedding caches trade memory for no re-embedding.
- **Flexibility vs. determinism:** judge behind a protocol + replay cache keeps grading reproducible.
- **10× bottleneck:** single-process ONNX is CPU-bound → shard workers, GPU/quantized model.
- **Limit:** breaker can't interrupt an in-flight hung inference — only gates future calls.

## 8. AI Assistance Audit Log (Mandatory)

**Tools:** AI-assisted code review sessions, findings logged in `AI_LOG.md`. Flaws:

- **Fake parallelism:** `--workers N` ran `process_fn` inline on the event loop — throughput never scaled. Fixed via `asyncio.to_thread` + per-thread ONNX sessions; scaling re-measured (96.6→331.6 calls/s w1→w4; w8 breaker-open).
- **Tier 3 never reached the live API:** decommissioned Groq model, `.format()` `KeyError` on JSON braces, httpx conflict — prior "judge" numbers were all mock. Fixed, verified live.
- **Wrong recovery count:** the Tier-1-miss note bucketed calls Tier 1 already caught (500 vs 40). Now counts true per-rule misses; regression test added.
- **Mutation label bug:** clean variants inherited the violating variant's rule — caught by impossible counts; fixed via shared precedence helper. Also unpinned base → pinned + meta-test.
