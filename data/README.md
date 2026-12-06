## Mutation semantics

**The mutation engine preserves ground truth by authorship, not by test.**
Detectors cannot prove it — the detector is what we're evaluating, and using
it to validate the mutations would be circular.

Rules:

- A mutation may only change text that a human reviewer would agree has the
  same *meaning* in the audio. The `_PARAPHRASE_MAP` table was curated under
  this rule. If a substitution changes meaning, it does not belong in the
  table, even if it would test the detector usefully.
- **ASR errors do not change ASR confidence.** Silent ASR errors — wrong
  words, right audio — are the dangerous case. `low_confidence` is a
  separate family that lowers confidence and has a declared label effect
  (adds P-ASR-01 → REVIEW). Do not conflate them.
- **Speaker-swap is not a text mutation.** At audio level it is unchanged
  truth, but the transcript's structure is corrupted. It generates FPs and
  FNs that Tier 2 cannot recover, because embeddings don't repair speaker
  labels. Deferred to Phase 6 chaos.
- **Hinglish does not test P-LANG-01.** `language_match` only reads
  `call.language`, never text. Hinglish tests English-only patterns in the
  other detectors. Held out of golden and dev by design — it is the heldout
  bank's out-of-sample family.
- **P-LANG-01 does not compare against the customer's preference.** The
  detector checks `call.language` against a global permitted set. The policy
  title says "matches customer preference"; the implementation is weaker.
  Documented honestly.
- **No probabilistic no-ops.** Each family selects exactly k turns (k ∈
  [1, 3]), never zero. The report prints `n_applied` per family; if a family
  has zero applied calls in a run, its row prints `n/a`.
- **Effective sample size.** 12–22 templates mutated to N calls is N samples
  of 12–22 distinct scenarios. Always print `n_templates` next to `n_applied`.
- **The current ASR table is deliberately conservative.** It contains only
  meaning-preserving homophones (`no`/`know`, `our`/`hour`,
  `there`/`their`, `were`/`where`). Numeric homophones
  (`fifteen`/`fifty`, `four`/`for`, `to`/`two`) are excluded because
  substituting them can change the meaning of a fee/rate disclosure, which
  would make the mutation a truth-change, not a noise-injection. As a result,
  `asr_error` does not degrade Tier 1 on the current golden bank — an honest
  finding, not a defect.

## Reading the per-rule table

The per-rule FP column counts only each rule's own templates. A clean call
about rule X that fires rule Y is NOT counted in rule Y's FP column — it
appears in the "Cross-rule fires" block directly under the per-rule table.
This means per-rule precision understates broad detectors; cross-rule fires
are the honest view of "how often does this rule fire on calls that aren't
about it."

## Dev bank (Tier 2 calibration set)

Dev is the set Phase 5 tunes the Tier 2 threshold pair on. Not out-of-sample;
heldout is. Dev MAY reuse policy `tier2_examples` phrasing (that's the clear
zone). The heldout tier2_examples containment check does NOT apply to dev.

**Calibration sample comes from mutation, not seeds.** Seeds vary slot values
only; the embedding score for "Hello Arjun" and "Hello Nisha" is nearly
identical. Dev is rendered, then mutated with `mutations_dev.py` tables
(paraphrase, ASR, disfluency) at many seeds — the mutation output is the
calibration sample. One global threshold pair (clear zone, uncertain band),
pooled across rules. Per-rule thresholds from 1 positive + 1 negative per
rule are not meaningful.

**Dev structural-only — reversal of an earlier plan.** The Phase 3 plan
originally gave dev golden's behavior contract (expected_rules firing
assertions). Changed in Phase 3.2: Tier 2 calibration needs authored labels,
not Tier 1 assertions. Recorded in AI_LOG 034. The cost is that a mislabeled
dev template goes unnoticed by the test suite; mitigation is authoring against
the rule title and policy clause, not the detector pattern files.

## Known limitation: permitted language set

`_PERMITTED_LANGUAGES` is hardcoded in `src/sentinel/tier1/metadata.py` as
`{en, hi, hi-en, en-in, hi-in}` despite its comment saying "fixed in policy".
It is not in `policy.yaml`. This conflicts with the thresholds-in-YAML rule
and is a likely defense question. Move to a policy config key
(`permitted_languages`) in Phase 4 or note as known limitation. Dev's
P-LANG-01 violating template uses `"bn"` (Bengali), which is correctly
outside the permitted set.

## Bank layout — what's a bank vs. what isn't

| Directory | Contents | Loader |
|---|---|---|
| `data/handwritten/` | 15 hand-written call JSONL envelopes with labels | `sentinel.datagen.handwritten.load_handwritten()` |
| `data/heldout/` | Baseline measurements (`before_tier2.txt`) | N/A (output artifact) |
| `data/dev/` | Baseline measurements, if present | N/A (output artifact) |
| `data/golden/` | *(removed — templates live in `src/sentinel/datagen/templates_golden.py`)* | N/A |

`golden`, `heldout`, and `dev` are `BankSlots`/`CallTemplate` banks that render via `render_variants(tpl)`. Handwritten is a different data shape (literal JSON call envelopes with labels) and loads via `load_handwritten()`, not `_load_bank`. The `--bank` flag on the CLI only accepts the three template banks; handwritten is exercised via `tests/unit/datagen/test_handwritten.py` and is the source of the "leakage-clean, label-complete" claim in the submission.
