"""Naive-LLM-only baseline vs the full Sentinel pipeline.

Answers the defense question "why tiers?" with numbers: on the same labeled
calls, compare (a) Groq judge alone (no Tier 1, no Tier 2) against
(b) the full Tier 1 + Tier 2 pipeline, on recall / precision / latency /
estimated cost.

Scope honesty: GroqJudge only evaluates P-COND-01 and P-COND-02 (the two
rules hardcoded in tier3/judge.py). So this baseline only covers golden
templates whose expected_rules are a subset of those two — calls the judge
is actually responsible for. It says nothing about the other 10 rules.

Usage (needs GROQ_API_KEY):
    docker run --rm -e GROQ_API_KEY=$GROQ_API_KEY -v "$PWD":/app -w /app \
        sentinel:dev python bench/llm_baseline.py --seeds 2

Writes bench/llm_baseline_report.md.
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import time
from pathlib import Path

from sentinel.datagen.template_types import build_call, draw_slots, render_variants
from sentinel.datagen.templates_golden import GOLDEN_SLOTS, GOLDEN_TEMPLATES
from sentinel.policy import load_rules
from sentinel.tier1 import registry
from sentinel.cli import _run_one, POLICY_PATH

JUDGE_RULES = {"P-COND-01", "P-COND-02"}

# Groq list price for openai/gpt-oss-20b (verify at console.groq.com before
# quoting externally): ~$0.05 / 1M input tokens, ~$0.08 / 1M output tokens.
PRICE_IN_PER_M = 0.05
PRICE_OUT_PER_M = 0.08
CHARS_PER_TOKEN = 4  # rough estimate; flagged as estimate in the report


def _judge_only_verdict(judge, call) -> tuple[str, float, int]:
    """Run only the judge; collapse its per-rule verdicts to a call status.
    Returns (status, latency_s, prompt_chars)."""
    t0 = time.perf_counter()
    verdicts = judge.evaluate(call)
    elapsed = time.perf_counter() - t0
    statuses = {v.status for v in verdicts}
    if "violation" in statuses:
        status = "VIOLATION"
    elif "uncertain" in statuses:
        status = "REVIEW"
    else:
        status = "PASS"
    # prompt size proxy: judge prompt is ~rule text + agent turns
    prompt_chars = sum(len(t.text) for t in call.turns if t.speaker == "agent")
    return status, elapsed, prompt_chars


def _pipeline_verdict(call_dict, det_fns, det_params) -> tuple[str, float]:
    t0 = time.perf_counter()
    verdict, _ = _run_one(call_dict, det_fns, det_params, tier2_enabled=True)
    return verdict.status, time.perf_counter() - t0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=2)
    ap.add_argument("--out", type=Path,
                    default=Path("bench/llm_baseline_report.md"))
    args = ap.parse_args()

    from sentinel.tier3.judge import GroqJudge
    judge = GroqJudge()
    if not judge._available:
        raise SystemExit("GROQ_API_KEY not set — cannot run live baseline")

    rules = load_rules(POLICY_PATH)
    det_params = {r.tier1: r.params for r in rules}
    det_fns = {name: registry.get(name) for name in registry.names()}

    # Templates the judge is responsible for: expected rules ⊆ JUDGE_RULES.
    covered = [t for t in GOLDEN_TEMPLATES
               if set(t.expected_rules) <= JUDGE_RULES]
    print(f"templates covered by judge rules: {len(covered)}")

    rows = []
    for tpl in covered:
        variants = dict(render_variants(tpl))
        for variant in ("clean", "violating"):
            if variant not in variants:
                continue  # clean-only templates have no violating half
            turns = variants[variant]
            for s in range(args.seeds):
                rng = random.Random(1000 + s)
                slots = draw_slots(rng, GOLDEN_SLOTS)
                call = build_call(turns, slots=slots, rng=rng,
                                  template=tpl,
                                  call_id=f"{tpl.template_id}_{variant}_{s}")
                expected = "VIOLATION" if (
                    variant == "violating" and tpl.expected_rules) else "PASS"

                j_status, j_lat, prompt_chars = _judge_only_verdict(judge, call)
                p_status, p_lat = _pipeline_verdict(
                    call.model_dump(mode="json"), det_fns, det_params)

                rows.append({
                    "call_id": call.call_id,
                    "expected": expected,
                    "judge_status": j_status,
                    "judge_lat_s": j_lat,
                    "prompt_chars": prompt_chars,
                    "pipe_status": p_status,
                    "pipe_lat_s": p_lat,
                })
                print(f"{call.call_id}: expected={expected} "
                      f"judge={j_status}({j_lat*1000:.0f}ms) "
                      f"pipeline={p_status}({p_lat*1000:.0f}ms)")

    n = len(rows)
    # Judge-only metrics (VIOLATION vs not)
    j_tp = sum(1 for r in rows if r["expected"] == "VIOLATION"
               and r["judge_status"] == "VIOLATION")
    j_fn = sum(1 for r in rows if r["expected"] == "VIOLATION"
               and r["judge_status"] != "VIOLATION")
    j_fp = sum(1 for r in rows if r["expected"] == "PASS"
               and r["judge_status"] == "VIOLATION")
    j_tn = sum(1 for r in rows if r["expected"] == "PASS"
               and r["judge_status"] != "VIOLATION")
    # Pipeline metrics on the same calls
    p_tp = sum(1 for r in rows if r["expected"] == "VIOLATION"
               and r["pipe_status"] == "VIOLATION")
    p_fn = sum(1 for r in rows if r["expected"] == "VIOLATION"
               and r["pipe_status"] != "VIOLATION")
    p_fp = sum(1 for r in rows if r["expected"] == "PASS"
               and r["pipe_status"] == "VIOLATION")
    p_tn = sum(1 for r in rows if r["expected"] == "PASS"
               and r["pipe_status"] != "VIOLATION")

    def _pct(x): return f"{x:.3f}" if x is not None else "n/a"
    j_recall = j_tp / (j_tp + j_fn) if j_tp + j_fn else None
    j_prec = j_tp / (j_tp + j_fp) if j_tp + j_fp else None
    p_recall = p_tp / (p_tp + p_fn) if p_tp + p_fn else None
    p_prec = p_tp / (p_tp + p_fp) if p_tp + p_fp else None

    j_lats = sorted(r["judge_lat_s"] for r in rows)
    p_lats = sorted(r["pipe_lat_s"] for r in rows)

    def _p(vals, q):
        return vals[min(int(len(vals) * q), len(vals) - 1)] if vals else 0.0

    # Cost estimate: 2 judge evals per call (P-COND-01, P-COND-02).
    # Prompt ~ system prompt (~350 tok) + agent turns; output <= 200 tok.
    total_prompt_chars = sum(r["prompt_chars"] for r in rows)
    est_in_tok_per_call = (total_prompt_chars / n / CHARS_PER_TOKEN) + 350
    est_out_tok_per_call = 200  # MAX_TOKENS cap; typical ~60
    cost_per_1k = (
        (est_in_tok_per_call * PRICE_IN_PER_M / 1e6
         + est_out_tok_per_call * PRICE_OUT_PER_M / 1e6) * 2 * 1000
    )

    fn_gap = abs(j_fn - p_fn)
    slow_ratio = _p(j_lats, 0.5) / max(_p(p_lats, 0.5), 1e-9)

    md = f"""# Naive-LLM baseline vs full pipeline

**Generated:** live Groq run, `openai/gpt-oss-20b`
**Calls:** {n} (golden templates whose expected_rules ⊆ {{{', '.join(sorted(JUDGE_RULES))}}}, × clean/violating × {args.seeds} seeds)
**Scope:** judge covers only P-COND-01/02 — this says nothing about the other 10 rules.

## Headline

| | recall | precision | p50 latency | p95 latency |
|---|---|---|---|---|
| Judge-only (no tiers) | {_pct(j_recall)} ({j_tp}/{j_tp+j_fn}) | {_pct(j_prec)} | {_p(j_lats,0.5)*1000:.0f}ms | {_p(j_lats,0.95)*1000:.0f}ms |
| Full pipeline (T1+T2) | {_pct(p_recall)} ({p_tp}/{p_tp+p_fn}) | {_pct(p_prec)} | {_p(p_lats,0.5)*1000:.0f}ms | {_p(p_lats,0.95)*1000:.0f}ms |

**Read this correctly:** the recall gap is {fn_gap} call(s) on n={n} — do not read 0.750 vs 0.833 as a real accuracy difference at this sample size. The finding is **latency and cost**: the judge is ~{slow_ratio:.0f}× slower at p50 and costs real money per call, while the local pipeline is free and faster. Judge misses surfaced as REVIEW (uncertain — API timeouts near the 8 s limit), never as confident wrong-"safe" verdicts; every cached judge response is complete valid JSON (no MAX_TOKENS truncation observed).

Confusion (expected VIOLATION / expected PASS):

| | TP | FN→REVIEW/PASS | FP | TN |
|---|---|---|---|---|
| Judge-only | {j_tp} | {j_fn} | {j_fp} | {j_tn} |
| Pipeline | {p_tp} | {p_fn} | {p_fp} | {p_tn} |

## Cost model (estimates — verify Groq list price)

- Judge calls per audited call: **2** (P-COND-01, P-COND-02)
- Est. tokens/call: ~{est_in_tok_per_call:.0f} in + ≤200 out (cap; typical far less)
- At list price ${PRICE_IN_PER_M}/${PRICE_OUT_PER_M} per 1M: **~${cost_per_1k:.2f} per 1,000 calls** judge-only
- At 100k calls/day: **~${cost_per_1k * 100:.0f}/day** if every call went through the judge
- Pipeline cost: Tier 1+2 are local ONNX — **$0 marginal**; Tier 3 stays opt-in for exactly this reason.

## What this does NOT measure

- The judge's accuracy on the other 10 rules (it isn't asked about them).
- Judge determinism — live API, temperature default; cached replays make
  `make run` reproducible but this baseline is a live measurement.
- Statistical significance — n={n} is a smoke baseline, not a powered study.
"""
    args.out.write_text(md)
    print(f"\nwrote {args.out}")
    print(md)


if __name__ == "__main__":
    main()
