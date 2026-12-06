# Naive-LLM baseline vs full pipeline

**Generated:** live Groq run, `openai/gpt-oss-20b`
**Calls:** 36 (golden templates whose expected_rules ⊆ {P-COND-01, P-COND-02}, × clean/violating × 2 seeds)
**Scope:** judge covers only P-COND-01/02 — this says nothing about the other 10 rules.

## Headline

| | recall | precision | p50 latency | p95 latency |
|---|---|---|---|---|
| Judge-only (no tiers) | 0.750 (9/12) | 1.000 | 7120ms | 14675ms |
| Full pipeline (T1+T2) | 0.833 (10/12) | 1.000 | 2ms | 360ms |

**Read this correctly:** the recall gap is **1 call** on n=36 — do not read 0.750 vs 0.833 as a real accuracy difference at this sample size. The finding is **latency and cost**: the judge is ~3500× slower at p50 and costs real money per call, while the local pipeline is free and faster. The judge's 3 misses surfaced as REVIEW (uncertain — API timeouts near the 8 s limit), never as confident wrong-"safe" verdicts; all 72 cached judge responses are complete valid JSON (no MAX_TOKENS truncation observed).

Confusion (expected VIOLATION / expected PASS):

| | TP | FN→REVIEW/PASS | FP | TN |
|---|---|---|---|---|
| Judge-only | 9 | 3 | 0 | 24 |
| Pipeline | 10 | 2 | 0 | 24 |

## Cost model (estimates — verify Groq list price)

- Judge calls per audited call: **2** (P-COND-01, P-COND-02)
- Est. tokens/call: ~433 in + ≤200 out (cap; typical far less)
- At list price $0.05/$0.08 per 1M: **~$0.08 per 1,000 calls** judge-only
- At 100k calls/day: **~$8/day** if every call went through the judge
- Pipeline cost: Tier 1+2 are local ONNX — **$0 marginal**; Tier 3 stays opt-in for exactly this reason.

## What this does NOT measure

- The judge's accuracy on the other 10 rules (it isn't asked about them).
- Judge determinism — live API, temperature default; cached replays make
  `make run` reproducible but this baseline is a live measurement.
- Statistical significance — n=36 is a smoke baseline, not a powered study.
