# Sentinel — a tiered safety auditor for AI voice agents

Audits call transcripts from an autonomous lending/collections voice agent
against a written policy. Returns PASS / VIOLATION / REVIEW with evidence
spans (turn indexes, timestamps, matched rule, tier, confidence).

## Architecture (placeholder — diagram in Phase 10)

Call → Ingest/Normalize → Tier 1 → Tier 2 → Tier 3 (RAG judge) → Aggregator → Store

## Run

Docker only — no host Python, no virtualenv.

    make lock          # one time (or after editing requirements.in): generate hashed requirements.lock
    make build         # docker build -t sentinel:phase0 .
    make test-docker   # build + run pytest inside the image — the gate

    make run           # < 3 min end-to-end on ~5k calls (Phase 4+)
    make bench         # burst + ablation + report (Phase 6+)

## Status

- [x] Phase 0: setup
- [x] Phase 1: policy + schema
- [x] Phase 2: Tier 1 deterministic engine
- [x] Phase 3: data + eval harness (golden, heldout, dev, handwritten; mutation engine; ablation; leakage; metrics test)
- [x] Phase 4: vertical slice + gate (make run 16s, offline model load, gate 589 passed)
- [ ] Phase 5: Tier 2 semantic detector
- [ ] Phase 6: scale + reliability
- [ ] Phase 7: Tier 3 judge + RAG
- [ ] Phase 8: invariant/property/fuzz sweep
- [ ] Phase 9: interface (optional)
- [ ] Phase 10: write-up + defense prep
- [ ] Phase 11: freeze + submit

## Mutations and the ablation

`make bench` runs `bench/ablation.py`, which measures Tier 1 recall and
precision on mutated golden calls across four mutation families:
`paraphrase`, `asr_error`, `disfluency`, `low_confidence`.

- `asr_error`, `paraphrase`, `disfluency` preserve ground truth by
  **authorship, not by test**. The paraphrase table is hand-curated for
  meaning; there is no way to prove semantic equivalence offline. Only human
  review of the table can validate it. See `data/README.md`.
- `low_confidence` is a **label-changing** family: it lowers ASR confidence on
  selected turns, which triggers P-ASR-01 and forces the expected verdict to
  REVIEW. It is scored separately and does not appear in the "recall on
  clean violations" denominator.
- Speaker-swap (simulated diarization failure) is deferred to Phase 6 chaos
  testing. Hinglish is held out of golden and dev; it appears only in the
  heldout bank, so its measured effect is out-of-sample.

Do not read a per-family recall figure without the `n_templates` and
`n_applied` columns next to it. Mutations multiply calls, not distinct
scenarios.

### Reading the ablation table honestly

- **`n_applied` is the effective sample size, not `n_calls`.** The recall
  column is `TP / (TP + FN)` on the *applied* population. `paraphrase` applied
  to 170/440 calls (substitution keys only present in some templates); its
  recall is a 170-call number. Do not read `recall=0.800` as "recall on 440
  calls."
- **`disfluency` is a negative control.** Tier 1 uses substring matching;
  `"Uh, " + text` preserves every substring. Disfluency recall == base recall
  is expected, not evidence the mutation engine is broken. It says Tier 1 is
  prefix-robust.
- **`asr_error` improves recall slightly over base.** Under this specific
  substitution table, some violating templates become matchable that weren't
  before. This is an observed property of *this table*, not a general
  property of ASR noise. Precision drops from 0.909 to 0.636 — the homophone
  substitutions introduce false positives on clean calls. This is what
  Tier 2 exists to fix.
- **`low_confidence` is the label-changing family.** It lowers ASR confidence,
  which fires P-ASR-01 (`status=uncertain`). Under `aggregate()`'s
  VIOLATION > REVIEW > PASS precedence, a violating call stays VIOLATION and
  a clean call becomes REVIEW. The expected status is derived from that
  precedence rule, not set to `REVIEW` unconditionally. See AI_LOG 027.

### What the ablation actually shows

At the current golden bank (440 calls, 8 rules covered):

| family | recall | precision | interpretation |
|---|---|---|---|
| base | 0.909 | 0.909 | baseline |
| asr_error | 0.909 | 0.909 | ASR homophones do not hit pattern-critical words in this bank |
| disfluency | 0.909 | 0.909 | `"Uh, " + text` preserves every substring — negative control |
| low_confidence | 0.909 | 1.000 | label-changing family; matches base after aggregate precedence |
| paraphrase | **0.864** | **0.905** | **Tier 1 brittleness on `"outstanding amount"` → `"amount outstanding"`** |

The paraphrase flip table shows all 8 violating→pass flips are the same
substitution: `"outstanding amount"` → `"amount outstanding"` on P-ID-02.
`_ACCOUNT_DETAIL_PATTERNS` contains the first phrase but not the second,
despite being semantically identical. **This is Tier 2's target.**

## Leakage

Every pair of template banks (golden, heldout, dev, handwritten, retrieval)
is checked for leakage by `tests/unit/datagen/test_no_leakage.py`. A leak is:

- Any 5-gram shared between the two banks' turns (hard fail).
- Any whole short turn (<5 tokens) shared between the two banks (hard fail;
  short turns can't produce 5-grams, so this catches "Yes, speaking." dupes).
- Any slot value (name / amount / product) shared, with amount compared by
  numeric value ("₹5,000" == "Rs 5000" == "5k").
- Any violating-metadata trigger tuple per rule: `started_at + customer_tz`
  for P-TIME-01, `language` for P-LANG-01, `per_turn_asr_conf` for P-ASR-01,
  `extra_turn_times` for P-LAT-01. **Clean metadata may overlap** — a normal
  10:00 IST call is the same valid case in every bank.

Shared 4-grams are reported (for review) but do not fail — policy-required
vocabulary ("outstanding amount of", "your date of birth") will naturally
appear in every bank's violating templates, and banning it would force
unnatural held-out wording without testing anything.

Handwritten calls have no `BankSlots`; instead, `test_handwritten_no_slot_overlap`
asserts that no slot value from any bank appears in handwritten text
(case-insensitive, word-boundary match). Write handwritten calls with names,
amounts, and products that appear in no bank.
