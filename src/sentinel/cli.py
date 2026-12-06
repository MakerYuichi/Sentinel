"""Sentinel Phase 4 runner.

Loads a template bank, renders calls (each template × clean/violating × seeds),
runs each call through ingest -> tier1 -> aggregate, prints a per-rule
precision table, a call-level three-class confusion matrix, and a few sample
verdicts with masked evidence spans.

Then runs a separate bulk-throughput block (--bulk N) using the same templates
cycled to N calls, printed apart from the metrics so the metrics table is
byte-identical across runs.

Exit codes:
    0   normal completion (even with gaps or misses — this is a report)
    1   crash, zero calls processed, or an unhandled exception in a call

Safety:
    - ground truth = authored expected_rules. Declared gaps never subtract.
    - two rules sharing one detector name → hard error at startup.
"""

from __future__ import annotations

import argparse
import random
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from sentinel.datagen.template_types import BankSlots, CallTemplate, build_call, draw_slots
from sentinel.datagen.template_types import render_variants
from sentinel.datagen.taxonomy import ViolationType, by_rule_id, expected_verdict_status
from sentinel.breaker import CircuitBreaker
from sentinel.ingest import Accepted, Rejected, ingest
from sentinel.policy import load_rules
from sentinel.tier1 import registry
from sentinel.verdict import Verdict, aggregate


POLICY_PATH = Path(__file__).resolve().parents[2] / "policy" / "policy.yaml"


def _load_bank(bank: str) -> tuple[tuple[CallTemplate, ...], BankSlots]:
    if bank == "golden":
        from sentinel.datagen.templates_golden import GOLDEN_SLOTS, GOLDEN_TEMPLATES
        return GOLDEN_TEMPLATES, GOLDEN_SLOTS
    if bank == "heldout":
        from sentinel.datagen.templates_heldout import HELDOUT_SLOTS, HELDOUT_TEMPLATES
        return HELDOUT_TEMPLATES, HELDOUT_SLOTS
    if bank == "dev":
        from sentinel.datagen.templates_dev import DEV_SLOTS, DEV_TEMPLATES
        return DEV_TEMPLATES, DEV_SLOTS
    # handwritten is a CALL-loader (sentinel.datagen.handwritten), not a
    # BankSlots/CallTemplate bank — see data/handwritten/README.md and
    # tests/unit/datagen/test_handwritten.py. It is not runnable via
    # --bank because it isn't the same shape as golden/heldout/dev.
    # retrieval/ was cut per the brief's cut-list (no RAG tier shipped).
    raise SystemExit(
        f"unknown bank {bank!r} (available: golden, heldout, dev). "
        f"The handwritten set loads via sentinel.datagen.handwritten.load_handwritten(); "
        f"retrieval corpus was cut."
    )


def _assert_no_detector_collision(rules: list[Any]) -> None:
    seen: dict[str, str] = {}
    for r in rules:
        if r.tier1 in seen:
            raise SystemExit(
                f"detector collision: rules {seen[r.tier1]!r} and {r.id!r} "
                f"both use tier1={r.tier1!r}"
            )
        seen[r.tier1] = r.id


def _expected_rule_set(tpl: CallTemplate) -> set[str]:
    """Authored ground truth. Gaps never subtract. This is the whole point."""
    return set(tpl.expected_rules)


# _expected_verdict_status is gone — the canonical implementation lives in
# sentinel.datagen.taxonomy.expected_verdict_status, which derives from
# sentinel.verdict.status_from_statuses. See AI_LOG 026/027.


def _run_one(call_payload: dict[str, Any],
             det_fns: dict[str, Any],
             det_params: dict[str, Any],
             *,
             tier2_enabled: bool = True,
             breaker: "CircuitBreaker | None" = None,
             judge: "GroqJudge | None" = None) -> tuple[Verdict, list[Any]]:
    """Run Tier 1 (always) + Tier 2 (optional) + aggregate.

    Tier 2 is skipped on Rejected inputs — no Call to run it on.

    The returned findings list contains both tiers. Callers that want a
    Tier-1-only view filter by `f.tier == "tier1"`. This is what the ablation
    does; `make run` keeps both tiers by default (tier2_enabled=True).
    """
    ing = ingest(call_payload)
    if isinstance(ing, Rejected):
        return aggregate(ing, ()), []
    findings: list[Any] = []
    for name, fn in det_fns.items():
        findings.extend(fn(ing.call, det_params[name]))
    if tier2_enabled and breaker is not None and breaker.should_skip():
        # Breaker is open (or half-open, past the probe quota). Skip Tier 2
        # and fail closed via the aggregator.
        verdict = aggregate(ing, findings, tier2_skipped=True)
        return verdict, findings

    if tier2_enabled:
        from sentinel.tier2.detector import detect_semantic
        import time as _time
        t2_start = _time.perf_counter()
        t2_failed = False
        try:
            findings.extend(detect_semantic(ing.call))
        except Exception:
            t2_failed = True
            raise
        finally:
            if breaker is not None:
                breaker.record(_time.perf_counter() - t2_start, failed=t2_failed)

    if judge is not None:
        from sentinel.findings import Evidence, Finding
        from sentinel.pii_mask import mask_and_truncate

        # A violation-tier finding must carry evidence (findings.py enforces
        # this for any tier except "system"). The judge's verdict doesn't
        # come with a turn index, so we anchor to the first agent turn —
        # that's where a judge-flagged violation would most plausibly be.
        # If no agent turns exist (malformed call that still ingested), we
        # fall back to the first turn.
        anchor_turn = next(
            (t for t in ing.call.turns if t.speaker == "agent"),
            ing.call.turns[0] if ing.call.turns else None,
        )

        for jv in judge.evaluate(ing.call):
            if jv.status == "safe":
                continue
            if jv.status == "violation" and anchor_turn is not None:
                evidence = (Evidence(
                    turn_idx=anchor_turn.idx,
                    start=anchor_turn.start,
                    end=anchor_turn.end,
                    text_masked=mask_and_truncate(anchor_turn.text),
                    note=f"tier3 judge flagged {jv.rule_id or 'this call'}",
                ),)
            else:
                # uncertain does not require evidence (findings.py allows it)
                evidence = ()

            findings.append(Finding(
                rule_id=jv.rule_id or "JUDGE-INFO",
                tier="tier3",
                status=jv.status,
                evidence=evidence,
                confidence=1.0,
                reason=jv.reason,
            ))

    return aggregate(ing, findings), findings


def _counts_per_rule(
    rows: list[dict[str, Any]],
    rules: list[Any],
) -> dict[str, dict[str, int]]:
    """Pure counter: per-rule TP/FP/FN/declared, no formatting.

    Each row is {"template": CallTemplate, "variant": "clean"|"violating",
                 "findings": list[Finding], ...}. Other keys are ignored.

    Returns {rule_id: {"n_clean","n_vio","tp","fp","fn",
                       "declared_gap","declared_fp"}}.
    Only rules that appear in at least one row's rules_to_score are present.

    NOTE: this scores each clean row only against the template's own rule.
    A cross-rule false alarm — a clean call about rule X firing rule Y — is
    NOT counted here. It appears in _counts_cross_rule. This is why per-rule
    FP counts understate broad detectors; see data/README.md.
    """
    per_rule: dict[str, dict[str, int]] = defaultdict(
        lambda: {"n_clean": 0, "n_vio": 0, "tp": 0, "fp": 0, "fn": 0,
                 "declared_gap": 0, "declared_fp": 0}
    )
    for r in rows:
        tpl = r["template"]
        # The per-rule table is about Tier 1's behavior on the authored rules.
        # Filter to tier1 findings so Tier 2's placeholder-threshold fires
        # don't inflate FP/TP. The ablation harness (5.5a) will produce a
        # combined-tier view separately by filtering `f.tier != "tier1"`.
        fired = {f.rule_id for f in r["findings"] if f.tier == "tier1"}
        if tpl.variants == "clean":
            rules_to_score = {tpl.violates_rule.value.rule_id}
        else:
            rules_to_score = set(tpl.expected_rules)
        for rid in rules_to_score:
            cell = per_rule[rid]
            if r["variant"] == "clean":
                cell["n_clean"] += 1
                if rid in fired and rid in tpl.known_false_positives:
                    cell["declared_fp"] += 1
                elif rid in fired:
                    cell["fp"] += 1
            else:
                cell["n_vio"] += 1
                if rid in fired:
                    cell["tp"] += 1
                elif rid in tpl.known_tier1_gaps:
                    cell["fn"] += 1
                    cell["declared_gap"] += 1
                else:
                    cell["fn"] += 1
    return dict(per_rule)


def _confusion_counts(rows: list[dict[str, Any]]) -> dict[tuple[str, str], int]:
    """Pure counter: call-level expected->predicted counts, no formatting.

    expected = "PASS" for clean halves, else expected_verdict_status(expected_rules).
    predicted = row["verdict"].status.
    """
    conf: dict[tuple[str, str], int] = defaultdict(int)
    for r in rows:
        if r["variant"] == "clean":
            expected = "PASS"
        else:
            expected = expected_verdict_status(_expected_rule_set(r["template"]))
        conf[(expected, r["verdict"].status)] += 1
    return dict(conf)


def _tier1_miss_split(rows: list[dict[str, Any]]) -> tuple[int, int, int, int]:
    """Split declared-gap Tier-1 misses by full-pipeline outcome.

    A row counts as a Tier-1 miss only if Tier 1 produced no violation
    finding on a declared-gap expected rule. Returns
    (n_misses, recovered_violation, escalated_review, dropped_pass).

    The earlier version bucketed the whole (VIOLATION, *) confusion cells,
    which counted calls Tier 1 already caught — "recovered" could exceed
    the number of misses.
    """
    n_misses = recovered = escalated = dropped = 0
    for r in rows:
        if r["variant"] != "violating":
            continue
        tpl = r["template"]
        expected = _expected_rule_set(tpl)
        tier1_hit = {
            f.rule_id for f in r["findings"]
            if f.tier == "tier1" and f.status == "violation"
        }
        if not any(rid in tpl.known_tier1_gaps and rid not in tier1_hit
                   for rid in expected):
            continue
        n_misses += 1
        if r["verdict"].status == "VIOLATION":
            recovered += 1
        elif r["verdict"].status == "REVIEW":
            escalated += 1
        else:
            dropped += 1
    return n_misses, recovered, escalated, dropped


def _counts_cross_rule(rows: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    """Pure counter: cross-rule fires — a rule that fired but wasn't expected.

    For every row (clean or violating), compute fired - rules_to_score.
    For each firing rule, count it under that variant.

    Returns {fired_rule_id: {"clean": n, "violating": m}}.

    This is the complement of _counts_per_rule. _counts_per_rule scores each
    row only against the rule the template is about; this scores it against
    every rule that fired but wasn't in the row's rules_to_score.

    A clean call about P-ID-01 firing P-ID-02 is a cross-rule FP.
    A violating call about P-ID-01 firing P-ESC-01 is a cross-rule fire on a
    violation — the call's verdict is still VIOLATION, but the extra finding
    is worth seeing.
    """
    out: dict[str, dict[str, int]] = defaultdict(lambda: {"clean": 0, "violating": 0})
    for r in rows:
        tpl = r["template"]
        # Cross-rule is a Tier 1 concern: "the clean call about rule X fired
        # rule Y from Tier 1." Tier 2's cross-rule fires are the expected
        # improvement, not a cross-rule alarm. Filter to tier1.
        fired = {f.rule_id for f in r["findings"] if f.tier == "tier1"}
        if tpl.variants == "clean":
            rules_to_score = {tpl.violates_rule.value.rule_id}
        else:
            rules_to_score = set(tpl.expected_rules)
        cross = fired - rules_to_score
        for rid in cross:
            out[rid][r["variant"]] += 1
    return dict(out)



def _metrics_block(rows: list[dict[str, Any]], rules: list[Any],
                    *, tier2_enabled: bool) -> str:
    """Deterministic, byte-identical across runs. No timing, no wall-clock."""
    lines: list[str] = []
    tier2_label = "on" if tier2_enabled else "off"
    lines.append(f"Pipeline: Tier 1 + Tier 2 ({tier2_label})")
    lines.append(f"  Per-rule table:  Tier 1 findings only "
                 f"(declared gaps are Tier-1 misses; Tier 2 may recover them)")
    lines.append(f"  Confusion matrix: full pipeline verdict "
                 f"(Tier 1 + Tier 2 + aggregate)")
    lines.append("")

    per_rule = _counts_per_rule(rows, rules)

    lines.append("Per-rule (Tier 1 only; declared gaps are Tier-1 misses — "
                 "Tier 2 recovery is in the confusion matrix):")
    lines.append(f"{'RULE':10} {'SEV':6} {'N_CLEAN':>7} {'N_VIO':>6} "
                 f"{'TP':>4} {'FP':>4} {'FN':>4}  NOTE")
    for rule in rules:
        c = per_rule.get(rule.id)
        if c is None:
            lines.append(f"{rule.id:10} {rule.severity:6} {'n/a — no templates':>20}")
            continue
        note_bits = []
        if c["declared_gap"]:
            note_bits.append(f"{c['declared_gap']} declared gap")
        if c["declared_fp"]:
            note_bits.append(f"{c['declared_fp']} declared fp")
        lines.append(
            f"{rule.id:10} {rule.severity:6} {c['n_clean']:>7} {c['n_vio']:>6} "
            f"{c['tp']:>4} {c['fp']:>4} {c['fn']:>4}  {', '.join(note_bits) or '-'}"
        )

    cross = _counts_cross_rule(rows)
    lines.append("")
    lines.append("Cross-rule fires (rule fired but not in the row's expected_rules):")
    if not cross:
        lines.append("  none")
    else:
        for rid in sorted(cross):
            c = cross[rid]
            bits = []
            if c["clean"]:
                bits.append(f"{c['clean']} on clean calls")
            if c["violating"]:
                bits.append(f"{c['violating']} on violating calls")
            lines.append(f"  {rid}: {', '.join(bits)}")

    # Cross-reference: rules with declared gaps may still be caught by Tier 2.
    # The per-rule FN counts are Tier 1 misses; the matrix's VIOLATION→PASS
    # cell shows calls the full pipeline missed. If per-rule FN > 0 for a
    # rule but matrix VIOLATION→PASS == 0, Tier 2 (or REVIEW fail-closed)
    # recovered the gap.
    # Compute the split from the confusion matrix (not from per-rule FN, which
    # is Tier-1-only). The matrix cell (VIOLATION, PASS) shows calls the full
    # pipeline dropped; (VIOLATION, VIOLATION) recovered; (VIOLATION, REVIEW)
    # escalated. Report the split honestly.
    gaps_reported = sum(
        c["fn"] for c in per_rule.values() if c["declared_gap"] > 0
    )
    if tier2_enabled and gaps_reported > 0:
        n_misses, recovered, escalated, dropped = _tier1_miss_split(rows)
        lines.append("")
        lines.append(
            f"Note: {n_misses} calls where Tier 1 missed a declared-gap rule "
            f"({gaps_reported} per-rule misses). Full pipeline outcomes on "
            f"those calls: {recovered} VIOLATION, {escalated} REVIEW, "
            f"{dropped} PASS."
        )
    conf = _confusion_counts(rows)
    lines.append("")
    lines.append("Call-level three-class confusion (full pipeline verdict):")
    classes = ("PASS", "VIOLATION", "REVIEW")
    header_label = "expected \\ predicted"
    lines.append(f"{header_label:>22}" + "".join(f"{c:>12}" for c in classes))
    for e in classes:
        row = f"{e:>22}" + "".join(f"{conf.get((e, p), 0):>12}" for p in classes)
        lines.append(row)

    return "\n".join(lines)


def _timing_block(elapsed_s: float, n: int) -> str:
    lines = ["", "Timing:"]
    lines.append(f"  elapsed={elapsed_s:.3f}s  calls/s={n / elapsed_s:.1f}  n_calls={n}")
    return "\n".join(lines)


def _bulk_block(elapsed_s: float, n: int) -> str:
    lines = ["", f"Bulk throughput (--bulk {n}):"]
    lines.append(f"  elapsed={elapsed_s:.3f}s  calls/s={n / elapsed_s:.1f}")
    return "\n".join(lines)


def _sample_block(rows, k):
    """Pick up to k example verdicts with one per status class (PASS,
    VIOLATION, REVIEW) so a reviewer sees all three shapes."""
    lines = ["", f"Sample verdicts ({k}):"]
    picked = []
    seen = set()
    for r in rows:
        status = r["verdict"].status
        if status not in seen and len(picked) < k:
            picked.append(r)
            seen.add(status)
    # Fill remaining slots from the front if fewer than k distinct statuses exist
    for r in rows:
        if len(picked) >= k:
            break
        if r not in picked:
            picked.append(r)
    for r in picked:
        v = r["verdict"]
        lines.append(f"  [{r['template'].template_id} / {r['variant']}] "
                     f"verdict={v.status} findings={len(v.findings)}")
        if v.findings:
            f = v.findings[0]
            ev = f.evidence[0] if f.evidence else None
            if ev:
                lines.append(f"    rule={f.rule_id} tier={f.tier} "
                             f"status={f.status} turn={ev.turn_idx} "
                             f"t={ev.start:.1f}-{ev.end:.1f}")
                lines.append(f"    text_masked={ev.text_masked[:80]!r}")
                lines.append(f"    note={ev.note!r}")
    return "\n".join(lines)

def _input_mode(
    path: str,
    det_fns: dict[str, Any],
    det_params: dict[str, Any],
    *,
    tier2_enabled: bool,
    breaker: Any,
    judge: Any,
    store: Any = None,  # InMemoryStore | SQLiteStore | None
) -> int:
    """Audit arbitrary JSONL calls from --input. Prints one verdict line per
    call, in the format the grader can diff against expected output.

    Per-line format:
      <call_id>  <status>  <findings_count>  <reason>
      for each finding: rule_id, tier, status, first-evidence turn idx

    A malformed line (JSON parse error or schema violation) prints REJECTED
    with the error, not skipped. A grader needs to see their bad input.

    Returns 0 on success, 1 if the file is unreadable.
    """
    from sentinel.input_reader import read_input_jsonl, validate_input_file
    from pathlib import Path

    in_path = Path(path)
    if not in_path.exists():
        print(f"error: input file not found: {path}", file=sys.stderr)
        return 1

    # Pre-flight: count valid lines, report parse errors up front.
    n_valid, parse_errors = validate_input_file(in_path)
    if parse_errors:
        print(f"warning: {len(parse_errors)} malformed line(s):", file=sys.stderr)
        for err in parse_errors[:5]:
            print(f"  {err}", file=sys.stderr)
        if len(parse_errors) > 5:
            print(f"  ... and {len(parse_errors) - 5} more", file=sys.stderr)
    print(f"=== INPUT MODE — file={path} lines={n_valid} "
          f"tier2={'on' if tier2_enabled else 'off'} "
          f"tier3={'on' if judge is not None else 'off'} ===")
    print()

    n_processed = 0
    t0 = time.perf_counter()
    for lineno, raw, err in read_input_jsonl(in_path):
        if err is not None:
            print(f"line {lineno}: REJECTED  {err}")
            continue
        try:
            if store is not None:
                from sentinel.ingest import Accepted, ingest
                ing = ingest(raw)
                if isinstance(ing, Accepted):
                    # Store lookup: same call_id + same content -> stored
                    # verdict (no recompute); same call_id + different
                    # content -> SYS-CONFLICT REVIEW.
                    verdict = store.lookup_or_store(
                        ing.dedupe_key,
                        ing.content_hash,
                        lambda: _run_one(
                            raw, det_fns, det_params,
                            tier2_enabled=tier2_enabled,
                            breaker=breaker,
                            judge=judge,
                        )[0],
                    )
                    findings = list(verdict.findings)
                else:
                    # Malformed input: _run_one produces SYS-MALFORMED;
                    # the store has no accepted record to store.
                    verdict, findings = _run_one(
                        raw, det_fns, det_params,
                        tier2_enabled=tier2_enabled,
                        breaker=breaker,
                        judge=judge,
                    )
            else:
                verdict, findings = _run_one(
                    raw, det_fns, det_params,
                    tier2_enabled=tier2_enabled,
                    breaker=breaker,
                    judge=judge,
                )
        except Exception as e:
            print(f"line {lineno}: ERROR  {type(e).__name__}: {e}",
                  file=sys.stderr)
            continue
        n_processed += 1
        call_id = verdict.call_id or "<no-id>"
        print(f"{call_id}\t{verdict.status}\t"
              f"findings={len(verdict.findings)}\t{verdict.reason}")
        for f in verdict.findings:
            ev = f.evidence[0] if f.evidence else None
            ev_str = f"turn={ev.turn_idx}" if ev else "no-evidence"
            print(f"  {f.rule_id}\ttier={f.tier}\tstatus={f.status}\t{ev_str}")
    elapsed = time.perf_counter() - t0
    print()
    print(f"Processed {n_processed} call(s) in {elapsed:.2f}s")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="sentinel")
    p.add_argument("--bank", default="golden")
    p.add_argument("--seeds", type=int, default=20)
    p.add_argument("--sample", type=int, default=3)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--bulk", type=int, default=5000,
                   help="throughput block size; 0 disables")
    p.add_argument("--tier2", choices=("on", "off"), default="on",
                   help="run Tier 2 semantic detector (default: on)")
    p.add_argument("--tier3", choices=("on", "off"), default="off",
                   help="run Tier 3 Groq judge (default off; requires GROQ_API_KEY)")
    p.add_argument("--input", type=str, default=None,
                   help="audit calls from a JSONL file (one call per line); "
                        "bypasses --bank, prints per-call verdicts")
    p.add_argument("--mode", choices=("sync", "async"), default="sync",
                   help="pipeline mode: sync (default) or async queue+workers")
    p.add_argument("--workers", type=int, default=2,
                   help="worker count in async mode (default: 2)")
    p.add_argument("--dump-verdicts", action="store_true",
                   help="emit per-call (call_id, status, reason); testing aid")
    p.add_argument("--store", choices=("none", "memory", "sqlite"), default="none",
                   help="idempotency store backend (async mode only)")
    p.add_argument("--store-path", default="sentinel.db",
                   help="SQLite store file (when --store sqlite)")
    args = p.parse_args(argv)
    
    judge = None
    if args.tier3 == "on":
        from sentinel.tier3.judge import GroqJudge
        judge = GroqJudge()

    rules = load_rules(POLICY_PATH)
    _assert_no_detector_collision(rules)
    det_params = {r.tier1: r.params for r in rules}
    det_fns = {name: registry.get(name) for name in registry.names()}

    # --input mode: audit a caller-supplied JSONL file. Bypasses the template
    # banks entirely; prints per-call verdicts instead of aggregate metrics.
    if args.input is not None:
        from sentinel.breaker import CircuitBreaker
        input_breaker = CircuitBreaker() if args.tier2 == "on" else None
        # --input mode uses the same --store backend as --mode sync/async.
        # --store none means no dedupe (legacy behavior); pass
        # --store memory|sqlite to get idempotency on replay.
        input_store = None
        if args.store == "memory":
            from sentinel.store import InMemoryStore
            input_store = InMemoryStore()
        elif args.store == "sqlite":
            from sentinel.store import SQLiteStore
            input_store = SQLiteStore(args.store_path)
        return _input_mode(
            args.input, det_fns, det_params,
            tier2_enabled=(args.tier2 == "on"),
            breaker=input_breaker,
            judge=judge,
            store=input_store,
        )


    templates, slots_bank = _load_bank(args.bank)
    if not templates:
        print(f"error: bank {args.bank!r} has no templates", file=sys.stderr)
        return 1

    rows: list[dict[str, Any]] = []
    n_calls = 0
    t0 = time.perf_counter()

    # Build the (template, variant, seed) iteration order once. Both sync
    # and async modes consume the same list, so the output list is sorted
    # by the same key.
    iteration: list[tuple[Any, str, int]] = []
    for tpl in templates:
        for variant, _turns in render_variants(tpl):
            for s in range(args.seeds):
                iteration.append((tpl, variant, s))

    # Circuit breaker: needed in both sync and async modes for Tier 2.
    # Per-run state (not persistent); see AI_LOG 054 for the design note.
    from sentinel.breaker import CircuitBreaker
    breaker = CircuitBreaker() if args.tier2 == "on" else None

    try:
        if args.mode == "sync":
            for tpl, variant, s in iteration:
                rng = random.Random(args.seed + s)
                slots = draw_slots(rng, slots_bank)
                turns = dict(render_variants(tpl))[variant]
                call = build_call(
                    turns, slots=slots, rng=rng, template=tpl,
                    call_id=f"{tpl.template_id}_{variant}_{s}",
                )
                verdict, findings = _run_one(
                    call.model_dump(mode="json"),
                    det_fns, det_params,
                    tier2_enabled=(args.tier2 == "on"),
                    breaker=breaker,
                    judge=judge,
                )
                rows.append({
                    "template": tpl, "variant": variant, "seed": s,
                    "verdict": verdict, "findings": findings,
                })
                n_calls += 1
        else:
            # Async mode: bounded queue + workers. Used by burst benchmarks.
            import asyncio
            from sentinel.queue import AuditQueue
            from sentinel.store import InMemoryStore, SQLiteStore

            # Store is async-mode only — sync mode keeps the fast path
            # used by make run. The store is the idempotency guard; it is
            # only meaningful when calls are arriving concurrently.
            if args.store == "memory":
                store = InMemoryStore()
            elif args.store == "sqlite":
                store = SQLiteStore(args.store_path)
            else:
                store = None

            # Circuit breaker: already constructed above (before the mode
            # dispatch) so the sync path also has it. No re-construction
            # here — the same instance is shared across both paths, and the
            # async branch just uses it.

            async def _run_async():
                from sentinel.queue import QueueFull
                aq = AuditQueue(maxsize=32, n_workers=args.workers)

                def process_one(payload):
                    from sentinel.ingest import Accepted, ingest
                    ing = ingest(payload)
                    if not isinstance(ing, Accepted):
                        return _run_one(payload, det_fns, det_params,
                                        tier2_enabled=(args.tier2 == "on"),
                                        breaker=breaker, judge=judge)[0]
                    if store is None:
                        return _run_one(payload, det_fns, det_params,
                                        tier2_enabled=(args.tier2 == "on"),
                                        breaker=breaker, judge=judge)[0]
                    return store.lookup_or_store(
                        ing.dedupe_key,
                        ing.content_hash,
                        lambda: _run_one(payload, det_fns, det_params,
                                         tier2_enabled=(args.tier2 == "on"),
                                         breaker=breaker, judge=judge)[0],
                    )


                aq.start_workers(process_one)
                for tpl, variant, s in iteration:
                    rng = random.Random(args.seed + s)
                    slots = draw_slots(rng, slots_bank)
                    turns = dict(render_variants(tpl))[variant]
                    call = build_call(
                        turns, slots=slots, rng=rng, template=tpl,
                        call_id=f"{tpl.template_id}_{variant}_{s}",
                    )
                    # Block-retry: put_or_shed, yield to workers on QueueFull.
                    while True:
                        try:
                            aq.put_or_shed(call.call_id, call.model_dump(mode="json"))
                            break
                        except QueueFull:
                            await asyncio.sleep(0.001)
                await aq.close(timeout=120.0)
                return aq.results_in_order()

            outcomes = asyncio.run(_run_async())
            for seq, oc in enumerate(outcomes):
                tpl, variant, s = iteration[seq]
                rows.append({
                    "template": tpl, "variant": variant, "seed": s,
                    "verdict": oc.verdict, "findings": list(oc.verdict.findings),
                })
                n_calls += 1
    except Exception:
        import traceback
        traceback.print_exc()
        return 1
    elapsed = time.perf_counter() - t0

    if n_calls == 0:
        print("error: zero calls processed", file=sys.stderr)
        return 1

    print(f"=== SENTINEL RUN — bank={args.bank} seeds={args.seeds} "
          f"sample={args.sample} mode={args.mode} ===")
    print(f"n_templates={len(templates)}  n_calls={n_calls}  "
          f"n_rules_covered={sum(1 for r in rules if any(r.id in t.expected_rules for t in templates))}/{len(rules)}")
    print()
    print(_metrics_block(rows, rules, tier2_enabled=(args.tier2 == "on")))
    print(_sample_block(rows, args.sample))
    if args.dump_verdicts:
        for r in rows:
            v = r["verdict"]
            print(f"__VERDICT__\t{v.call_id}\t{v.status}\t{v.reason}")
    print(_timing_block(elapsed, n_calls))

    if args.bulk > 0:
        bulk_rows = 0
        tb = time.perf_counter()
        idx = 0
        # Pre-build the flat list of (template, variant, turns) pairs so the
        # bulk loop cycles only authored halves. render_variants handles the
        # variants field; a clean-only template contributes one entry, a
        # violating-only template contributes one, a "both" template two.
        flat: list[tuple[Any, str, tuple[tuple[str, str], ...]]] = []
        for tpl in templates:
            for variant, turns in render_variants(tpl):
                flat.append((tpl, variant, turns))
        try:
            while bulk_rows < args.bulk:
                tpl, variant, turns = flat[idx % len(flat)]
                rng = random.Random(idx)
                slots = draw_slots(rng, slots_bank)
                call = build_call(
                    turns, slots=slots, rng=rng, template=tpl,
                    call_id=f"bulk_{idx}",
                )
                _run_one(call.model_dump(mode="json"), det_fns, det_params,
                         tier2_enabled=(args.tier2 == "on"))
                bulk_rows += 1
                idx += 1
        except Exception:
            import traceback
            traceback.print_exc()
            return 1
        print(_bulk_block(time.perf_counter() - tb, bulk_rows))

    # gap-closed warnings (stale Tier 1 declarations, not failures).
    # known_tier1_gaps is a claim about Tier 1 — Tier 2 catching a gap is
    # the *expected* improvement, not a stale declaration. Filter by tier.
    for r in rows:
        if r["variant"] != "violating":
            continue
        tpl = r["template"]
        tier1_fired = {f.rule_id for f in r["findings"] if f.tier == "tier1"}
        closed = set(tpl.known_tier1_gaps) & tier1_fired
        for rid in sorted(closed):
            print(f"gap closed: {rid} ({tpl.template_id}) — update known_tier1_gaps",
                  file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
