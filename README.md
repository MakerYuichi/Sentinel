# Sentinel — tiered safety auditor for AI voice agents

**Problem 4 — AI Voice Agent Safety & Invariant Verification:** a validation
framework that continuously audits autonomous voice agents operating at
**100,000 calls/day** against policy violations and safety breaches.

Sentinel is that framework for an autonomous lending/collections voice agent.
It reads call transcripts (speaker turns, timestamps, ASR confidence, language,
calling-window metadata), applies a 12-rule policy, and returns
**PASS / VIOLATION / REVIEW** with evidence spans — turn index, timestamps,
matched rule, tier, and confidence.

```mermaid
flowchart LR
    subgraph Ingest
        A["Call JSONL<br/>(turns · timestamps · ASR conf · tz · language)"] --> B["Ingest / Normalize<br/>schema validate"]
    end

    subgraph Pipeline["Audit pipeline (per call)"]
        B --> C["Tier 1 — deterministic<br/>state machines · phrase lists<br/>metadata · PII guard"]
        C --> D{"Tier 2 — semantic<br/>bge-small-en-v1.5 (ONNX)<br/>cosine vs rule banks"}
        D -- "score ≥ 0.75" --> E["VIOLATION finding"]
        D -- "0.685–0.75" --> F["uncertain → REVIEW"]
        D -- "< 0.685" --> G["clear"]
        E --> H["Tier 3 — Groq judge<br/>gpt-oss-20b · strict JSON<br/>record-replay cache"]
        F --> H
        G --> H
    end

    subgraph Guardrails
        I["Circuit breaker<br/>3 slow/fail → skip Tier 2 → REVIEW"] -.protects.-> D
        J["Aggregate<br/>VIOLATION > REVIEW > PASS<br/>fail closed"] --> K[("Store<br/>verdicts + findings")]
        H -."advisory only —<br/>cannot clear Tier 1" .-> J
    end

    L["Async mode: bounded queue +<br/>N workers · seq-ordered<br/>exactly-once outcomes"] -.-> Pipeline
```

At 100k calls/day the sustained rate is ~1.2 calls/s; the measured burst
capacity is ~332 calls/s (10k calls, 4 real worker threads via
`asyncio.to_thread` + per-thread ONNX sessions), which is ~285× the
sustained requirement. Scaling is near-linear to w4 (96.6 → 184.0 →
331.6 calls/s at w1/w2/w4). At w8 the circuit breaker opened mid-run and
calls degraded to REVIEW rather than dropping. Cause isolated by
`bench/burst_w8_prewarm.md`: pre-warming all 8 ONNX sessions did not
prevent the trip, so it's steady-state ONNX contention under
linux/amd64-on-arm64 emulation pushing Tier-2 calls past the breaker's
2 s threshold — not cold-start model load.

Verdicts fail closed: anything uncertain, low-confidence, malformed, or
judge-skipped routes to **REVIEW**, never PASS. The Tier 3 judge may escalate
a verdict but can never clear a Tier 1 violation.

## Quick start (Docker only — no host Python)

```bash
make lock        # one-time: generate hashed requirements.lock
make build       # docker build -t sentinel:dev .
make gate        # build + pytest inside the image — the gate
make run         # end-to-end audit of the golden bank (~37s)
make bench       # burst + ablation + reports
```

## Auditing your own calls (`--input`)

Feed any JSONL file — one call per line, matching the call schema
(`call_id`, `started_at`, `customer_tz`, `language`, `turns[]`):

```bash
./dev.sh python -m sentinel.cli --input calls.jsonl
# or against the built image directly (repo mounted at /app):
docker run --rm -v "$PWD":/app -w /app sentinel:dev \
  python -m sentinel.cli --input calls.jsonl --tier2 on
```

Output is one verdict block per call — `<call_id> <STATUS> findings=N <reason>`
followed by per-finding `rule_id / tier / status / turn` lines. Malformed lines
print `REJECTED` with the error; they are never silently dropped. Useful flags:
`--tier2 off` (Tier 1 only), `--tier3 on` (Groq judge, needs `GROQ_API_KEY`),
`--mode async --workers N --store sqlite` for concurrent runs.

## The three tiers

| Tier | What | Cost | Role |
|---|---|---|---|
| 1 | Deterministic detectors: state machines, phrase lists, metadata rules (calling hours, language, ASR floor, latency), PII guard | ~free | Fast baseline covering all 12 rules; phrase lists are brittle on unseen wording (see held-out results) |
| 2 | `bge-small-en-v1.5` embeddings (fastembed/ONNX, baked into image, offline) vs per-rule example banks; cosine bands `<0.685` clear / `[0.685,0.75)` REVIEW / `≥0.75` violation | ~ms/turn | Recovers paraphrased violations Tier 1 misses (+0.33 recall on P-COND-01/02) |
| 3 | Groq `openai/gpt-oss-20b`, strict JSON, record-replay cache (`data/judge_cache.jsonl`) | ~s/call | Advisory escalation on P-COND-01/02; cannot clear |

Policy lives in `policy/policy.yaml` — one rule per entry with severity, tier-1
detector, tier-2 polarity/examples, and an honest citation (real RBI/DPDP/TRAI
clauses where they exist; "internal policy" where they don't).

## Layout

```
src/sentinel/     pipeline: ingest, verdict, queue, breaker, store, cli
  tier1/          deterministic detectors (phrases, state_machine, metadata, asr, pii)
  tier2/          embedder (ONNX), example_bank, detector, calibration
  tier3/          Groq judge + replay cache + mock fallback
data/             golden / heldout / dev / handwritten banks, judge cache
bench/            ablation, burst, calibration, tier-ablation + reports
tests/            unit, property (hypothesis), invariants, integration, chaos, meta
policy/policy.yaml
```

## Measured results

| Metric | Value |
|---|---|
| Gate | full pytest suite passes in-image (`make test-docker`) |
| `make run` | 1,100 calls audited in ~30–40 s; bulk 5,000 in ~10–11 s (~430–470 calls/s; sync-mode timing is noisy) |
| Burst | 10,000 calls: 96.6 / 184.0 / 331.6 calls/s at 1 / 2 / 4 workers (breaker closed, `tier2_skipped`=0); p99 158.5 ms at w4, 0 dropped |
| Tier ablation (golden, in-sample) | P-COND-01/02 recall 0.667 → 1.000 with Tier 2; other rules unchanged |
| **Held-out ablation** (frozen thresholds, run once) | Tier 1 intent recall **0.000** → Tier 1+2 **0.500 / 1.000** (P-COND-01/02; only 2 distinct violating templates/rule). Tier 1 FPs on heldout clean calls: P-ID-01 precision **0.333**, P-ID-02 **0.500** — phrase-list brittleness Tier 2 cannot clear |
| LLM-only baseline | live Groq `gpt-oss-20b` judge alone vs pipeline (n=36, P-COND-01/02 only): recall gap is **1 call** — the finding is latency/cost: judge p50 7.1 s vs 2 ms, ~$8/day at 100k calls → Tier 3 stays opt-in |
| Mutation ablation | base recall/precision 0.909/0.909; paraphrase 0.864/0.905 (exposed word-order brittleness → Tier 2's target) |
| Tier 2 calibration | dev AUC 0.985; at (0.685, 0.75): VIOLATION recall 0.706 (**12/17 unique positives**), catch rate 0.941, clean FP 0.4% (**1/40 unique texts**, seed-weighted) |
| Build | cold `docker build --no-cache` ~170–244 s across two runs (pip 90–171 s + model bake ~65 s — network variance); run ~56 s; each step <3 min; model loads offline; warm <2 s |

Full reports: `bench/burst_w{1,2,4,8}.md` (worker scaling sweep),
`bench/llm_baseline_report.md` (live Groq judge vs pipeline),
`bench/tier_ablation_report.md`, `bench/heldout_ablation_report.md`
(out-of-sample, run once at frozen thresholds),
`bench/calibration_report.md`, `bench/cold_build.md`.

## Honest caveats

- **Paraphrase table is hand-curated.** Mutations preserve ground truth by
  authorship, not proof — only human review validates equivalence (`data/README.md`).
- **`n_applied` is the effective sample size**, not `n_calls`; mutations multiply
  calls, not distinct scenarios. Read per-family recall with that column.
- **`disfluency` is a negative control** (prefix-robustness check), not a signal.
- **P-LANG-01** checks `call.language` against a permitted set — weaker than the
  policy title's "customer preference" (documented in `policy.yaml`).
- **The circuit breaker can't interrupt** an in-flight hung ONNX call; it only
  gates future calls. Its 2 s slow threshold is also environment-sensitive:
  under CPU contention (e.g. emulated amd64) steady-state Tier-2 latency can
  exceed it and open the breaker — fail-closed by design, but it means
  "degraded REVIEW" is a real operating mode, not just a hang safeguard.
- **Speaker-swap** (diarization failure) is chaos-tested, not a text mutation —
  embeddings can't repair speaker labels.
- **Golden-bank numbers are in-sample.** The held-out run shows Tier 1
  intent-rule recall of 0.000 on unseen wording (Tier 2 recovers 0.500/1.000)
  and poor disclosure-rule precision (P-ID-01 0.333, P-ID-02 0.500) that
  Tier 2 cannot clear — phrase-list widening is documented future work.
- **Effective n is small.** Calibration recall 0.706 = 12/17 unique
  positives; clean FP 0.4% = 1/40 unique texts (seed-weighted). Held-out
  Tier-2 deltas rest on 2 distinct violating templates per rule.
- **Tier 2 matches topic, not intent.** A benign greeting ("This is a call
  about your personal loan.") scored 0.731 against the P-COND-01 bank —
  inside the uncertain band. Harmless when other findings decide the
  verdict, but in a clean call it would send the call to REVIEW. This is
  the concrete face of the embedding-similarity limit.

## Status

- [x] Phase 0–4: setup, policy/schema, Tier 1, data+eval harness, vertical slice + gate
- [x] Phase 5–7: Tier 2 semantic detector, scale + reliability, Tier 3 judge (mock invariant; real Groq integration optional, off by default)
- [x] Phase 8: invariant/property/fuzz sweep (7 invariant tests, 5 Hypothesis properties)
- [ ] Phase 9: interface (cut — CLI is the interface)
- [x] Phase 10: write-up (`SUBMISSION.md`)
- [x] Phase 11: freeze + submit
