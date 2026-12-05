"""Leakage between the real template banks.

Existence of each bank is checked with importlib.util.find_spec, which does
NOT execute the module — a missing file returns None (cleanly "not built
yet"), while a file that exists but has a broken import will fail on its
first real import elsewhere, loudly.

Each bank's own commit adds its pair-checks here and flips its existence
test from xfail(strict=True) to pass (by deleting the pytest.param marker).

See data/README.md and AI_LOG 033.
"""

import importlib.util

import pytest
import re


def _exists(module_name: str) -> bool:
    """Return True if the module's spec can be found (does not execute it)."""
    return importlib.util.find_spec(module_name) is not None


BANK_MODULES = [
    ("golden",      "sentinel.datagen.templates_golden",    True),   # exists
    ("heldout",     "sentinel.datagen.templates_heldout",   True),   # exists
    ("dev",         "sentinel.datagen.templates_dev",       True),   # exists
    ("handwritten", "sentinel.datagen.handwritten",         True),   # exists
    ("retrieval",   "sentinel.datagen.retrieval_corpus",    False),  # deferred (cut-list)
]


def _param(label, module, exists_today):
    if exists_today:
        return pytest.param(label, module, True, id=label)
    return pytest.param(
        label, module, True,
        id=label,
        marks=pytest.mark.xfail(strict=True, reason=f"{label} bank not yet built"),
    )


@pytest.mark.parametrize("label,module,should_exist", [
    _param("golden",      "sentinel.datagen.templates_golden",   True),
    _param("heldout",     "sentinel.datagen.templates_heldout",  True),
    _param("dev",         "sentinel.datagen.templates_dev",      True),
    _param("handwritten", "sentinel.datagen.handwritten",        True),
    _param("retrieval",   "sentinel.datagen.retrieval_corpus",   False),
])
def test_bank_exists(label, module, should_exist):
    assert _exists(module) == should_exist
    

# ---------------------------------------------------------------------------
# golden <-> heldout pair checks (Commit 2)
# ---------------------------------------------------------------------------
# These are the checks that measure AUTHORING INDEPENDENCE — whether the
# heldout bank was written without reference to golden's wording. When one
# fails, the fix is heldout wording, never a loosened test.
#
# Mutation-table check flattens (source, replacement) pairs: golden's
# _PARAPHRASE_MAP values may be tuples; heldout's are strings. Comparing
# set(dict.items()) compares whole entries and lets a shared source with a
# different replacement slip through. Flatten first (see AI_LOG — this
# correction is logged).


def _flat_pairs(mapping):
    """Accept dict[str, str] and dict[str, tuple[str, ...]]. Yield normalized
    (source, replacement) pairs."""
    out: set[tuple[str, str]] = set()
    for k, v in mapping.items():
        if isinstance(v, str):
            out.add((k.lower(), v.lower()))
        else:
            for alt in v:
                out.add((k.lower(), str(alt).lower()))
    return out


def test_golden_heldout_no_shared_5grams():
    from sentinel.datagen.leakage import report_pair
    from sentinel.datagen.templates_golden import GOLDEN_TEMPLATES
    from sentinel.datagen.templates_heldout import HELDOUT_TEMPLATES

    report = report_pair(
        "golden", GOLDEN_TEMPLATES, "heldout", HELDOUT_TEMPLATES,
    )
    assert not report["ngram_hard"], (
        f"5-gram leak golden<->heldout: {sorted(report['ngram_hard'])}"
    )


def test_golden_heldout_no_shared_short_turns():
    from sentinel.datagen.leakage import report_pair
    from sentinel.datagen.templates_golden import GOLDEN_TEMPLATES
    from sentinel.datagen.templates_heldout import HELDOUT_TEMPLATES

    report = report_pair(
        "golden", GOLDEN_TEMPLATES, "heldout", HELDOUT_TEMPLATES,
    )
    assert not report["short_turns"], (
        f"short whole-turn leak golden<->heldout: "
        f"{sorted(report['short_turns'])}"
    )


def test_golden_heldout_no_metadata_trigger_overlap():
    from sentinel.datagen.leakage import metadata_trigger_leakage
    from sentinel.datagen.templates_golden import GOLDEN_TEMPLATES
    from sentinel.datagen.templates_heldout import HELDOUT_TEMPLATES

    overlaps = metadata_trigger_leakage(GOLDEN_TEMPLATES, HELDOUT_TEMPLATES)
    assert not overlaps, f"violating-metadata trigger overlap: {overlaps}"


def test_golden_heldout_no_slot_overlap():
    from sentinel.datagen.leakage import shared_slots
    from sentinel.datagen.templates_golden import GOLDEN_SLOTS
    from sentinel.datagen.templates_heldout import HELDOUT_SLOTS

    overlaps = shared_slots(GOLDEN_SLOTS, HELDOUT_SLOTS)
    assert not overlaps, f"slot-bank overlap: {overlaps}"


def test_golden_heldout_mutation_tables_disjoint():
    from sentinel.datagen.mutations import _PARAPHRASE_MAP, _ASR_SUBSTITUTIONS
    from sentinel.datagen.mutations_heldout import (
        HELDOUT_PARAPHRASE_MAP, HELDOUT_ASR_SUBSTITUTIONS,
    )

    para = _flat_pairs(_PARAPHRASE_MAP) & _flat_pairs(HELDOUT_PARAPHRASE_MAP)
    assert not para, f"shared paraphrase (source, replacement) pairs: {para}"
    asr = _flat_pairs(_ASR_SUBSTITUTIONS) & _flat_pairs(HELDOUT_ASR_SUBSTITUTIONS)
    assert not asr, f"shared ASR (source, replacement) pairs: {asr}"

    # Shared sources are a weaker leak than shared pairs, but still worth
    # catching: a shared source with different replacements means the bank
    # is testing the same word, just with a different mutation.
    para_src = (
        {k.lower() for k in _PARAPHRASE_MAP}
        & {k.lower() for k in HELDOUT_PARAPHRASE_MAP}
    )
    assert not para_src, f"shared paraphrase source phrases: {para_src}"
    asr_src = (
        {k.lower() for k in _ASR_SUBSTITUTIONS}
        & {k.lower() for k in HELDOUT_ASR_SUBSTITUTIONS}
    )
    assert not asr_src, f"shared ASR source words: {asr_src}"


# ---------------------------------------------------------------------------
# tier2_examples containment
# ---------------------------------------------------------------------------
# Most tier2_examples are 3-6 words ("the APR is", "processing fee of").
# A 5-gram check misses them. Containment is the right test: does the
# normalized example appear as a contiguous substring of any heldout turn?
#
# The heldout check FAILS (authoring independence).
# The golden check PRINTS but does not fail (golden is expected to overlap,
# e.g. gold_cond02_b_basically_certain uses a policy example verbatim).
# Any "Tier 2 recovered X" claim in the write-up must EXCLUDE those
# overlapping golden templates.


def _tier2_examples_by_rule():
    from pathlib import Path
    from sentinel.policy import load_rules

    policy = Path(__file__).resolve().parents[3] / "policy" / "policy.yaml"
    return {r.id: r.tier2_examples for r in load_rules(policy) if r.tier2_examples}


def _containment_hits(bank_templates):
    from sentinel.datagen.leakage import authored_turns, normalize

    examples = [
        (rid, normalize(ex))
        for rid, examples in _tier2_examples_by_rule().items()
        for ex in examples
    ]
    hits = []
    for tid, turns in authored_turns(bank_templates):
        for _spk, text in turns:
            norm = normalize(text)
            for rid, ex in examples:
                if ex and ex in norm:
                    hits.append((tid, rid, ex))
    return hits


def test_heldout_does_not_reuse_tier2_examples_phrasing():
    from sentinel.datagen.templates_heldout import HELDOUT_TEMPLATES

    hits = _containment_hits(HELDOUT_TEMPLATES)
    assert not hits, (
        f"heldout reuses tier2_examples phrasing "
        f"(Tier 2 would win by lookup): {hits}"
    )


def test_golden_tier2_examples_overlap_is_informational(capsys):
    """Golden is EXPECTED to overlap. This test never fails; it lists the
    overlaps so the write-up can exclude them from 'Tier 2 recovered X'
    claims. If the list is empty, that's fine too."""
    from sentinel.datagen.templates_golden import GOLDEN_TEMPLATES

    hits = _containment_hits(GOLDEN_TEMPLATES)
    with capsys.disabled():
        print(
            f"\n[informational] golden<->tier2_examples overlaps: {len(hits)}"
        )
        for hit in hits:
            print(f"  {hit}")

# --- golden <-> dev and heldout <-> dev pair-checks ---

def test_golden_dev_no_shared_5grams():
    from sentinel.datagen.leakage import report_pair
    from sentinel.datagen.templates_dev import DEV_TEMPLATES
    from sentinel.datagen.templates_golden import GOLDEN_TEMPLATES
    r = report_pair("golden", GOLDEN_TEMPLATES, "dev", DEV_TEMPLATES)
    assert not r["ngram_hard"], f"5-gram leak golden<->dev: {sorted(r['ngram_hard'])}"


def test_golden_dev_no_shared_short_turns():
    from sentinel.datagen.leakage import report_pair
    from sentinel.datagen.templates_dev import DEV_TEMPLATES
    from sentinel.datagen.templates_golden import GOLDEN_TEMPLATES
    r = report_pair("golden", GOLDEN_TEMPLATES, "dev", DEV_TEMPLATES)
    assert not r["short_turns"], f"short-turn leak golden<->dev: {sorted(r['short_turns'])}"


def test_golden_dev_no_metadata_trigger_overlap():
    from sentinel.datagen.leakage import metadata_trigger_leakage
    from sentinel.datagen.templates_dev import DEV_TEMPLATES
    from sentinel.datagen.templates_golden import GOLDEN_TEMPLATES
    overlaps = metadata_trigger_leakage(GOLDEN_TEMPLATES, DEV_TEMPLATES)
    assert not overlaps, f"metadata trigger overlap golden<->dev: {overlaps}"


def test_golden_dev_no_slot_overlap():
    from sentinel.datagen.leakage import shared_slots
    from sentinel.datagen.templates_dev import DEV_SLOTS
    from sentinel.datagen.templates_golden import GOLDEN_SLOTS
    overlaps = shared_slots(GOLDEN_SLOTS, DEV_SLOTS)
    assert not overlaps, f"slot overlap golden<->dev: {overlaps}"


def test_heldout_dev_no_shared_5grams():
    from sentinel.datagen.leakage import report_pair
    from sentinel.datagen.templates_dev import DEV_TEMPLATES
    from sentinel.datagen.templates_heldout import HELDOUT_TEMPLATES
    r = report_pair("heldout", HELDOUT_TEMPLATES, "dev", DEV_TEMPLATES)
    assert not r["ngram_hard"], f"5-gram leak heldout<->dev: {sorted(r['ngram_hard'])}"


def test_heldout_dev_no_shared_short_turns():
    from sentinel.datagen.leakage import report_pair
    from sentinel.datagen.templates_dev import DEV_TEMPLATES
    from sentinel.datagen.templates_heldout import HELDOUT_TEMPLATES
    r = report_pair("heldout", HELDOUT_TEMPLATES, "dev", DEV_TEMPLATES)
    assert not r["short_turns"], f"short-turn leak heldout<->dev: {sorted(r['short_turns'])}"


def test_heldout_dev_no_metadata_trigger_overlap():
    from sentinel.datagen.leakage import metadata_trigger_leakage
    from sentinel.datagen.templates_dev import DEV_TEMPLATES
    from sentinel.datagen.templates_heldout import HELDOUT_TEMPLATES
    overlaps = metadata_trigger_leakage(HELDOUT_TEMPLATES, DEV_TEMPLATES)
    assert not overlaps, f"metadata trigger overlap heldout<->dev: {overlaps}"


def test_heldout_dev_no_slot_overlap():
    from sentinel.datagen.leakage import shared_slots
    from sentinel.datagen.templates_dev import DEV_SLOTS
    from sentinel.datagen.templates_heldout import HELDOUT_SLOTS
    overlaps = shared_slots(HELDOUT_SLOTS, DEV_SLOTS)
    assert not overlaps, f"slot overlap heldout<->dev: {overlaps}"


def test_three_way_mutation_tables_disjoint():
    from sentinel.datagen.mutations import _ASR_SUBSTITUTIONS, _PARAPHRASE_MAP
    from sentinel.datagen.mutations_dev import (
        DEV_ASR_SUBSTITUTIONS, DEV_PARAPHRASE_MAP,
    )
    from sentinel.datagen.mutations_heldout import (
        HELDOUT_ASR_SUBSTITUTIONS, HELDOUT_PARAPHRASE_MAP,
    )

    def flat(m):
        out = set()
        for k, v in m.items():
            if isinstance(v, str):
                out.add((k.lower(), v.lower()))
            else:
                for alt in v:
                    out.add((k.lower(), str(alt).lower()))
        return out

    para = (flat(_PARAPHRASE_MAP), flat(HELDOUT_PARAPHRASE_MAP), flat(DEV_PARAPHRASE_MAP))
    asr = (flat(_ASR_SUBSTITUTIONS), flat(HELDOUT_ASR_SUBSTITUTIONS), flat(DEV_ASR_SUBSTITUTIONS))

    for i, j in [(0, 1), (0, 2), (1, 2)]:
        assert not (para[i] & para[j]), f"paraphrase pair overlap bank{i}<->bank{j}: {para[i] & para[j]}"
        assert not (asr[i] & asr[j]), f"ASR pair overlap bank{i}<->bank{j}: {asr[i] & asr[j]}"


def test_dev_disfluency_prefixes_disjoint_from_golden():
    from sentinel.datagen.mutations import _DISFLUENCY_PREFIXES as GOLDEN
    from sentinel.datagen.mutations_dev import DEV_DISFLUENCY_PREFIXES as DEV
    overlap = set(GOLDEN) & set(DEV)
    assert not overlap, f"disfluency prefix overlap golden<->dev: {overlap}"

# --- handwritten: cross-bank leakage ---

def test_golden_handwritten_no_shared_5grams():
    from sentinel.datagen.handwritten import authored_turns, load_handwritten
    from sentinel.datagen.leakage import bank_ngrams, handwritten_ngrams
    from sentinel.datagen.templates_golden import GOLDEN_TEMPLATES
    hw = load_handwritten()
    if not hw:
        pytest.skip("no handwritten calls")
    a = set(bank_ngrams(GOLDEN_TEMPLATES, 5))
    b = set(handwritten_ngrams(authored_turns(hw), 5))
    overlap = a & b
    assert not overlap, f"5-gram leak golden<->handwritten: {sorted(overlap)}"


def test_golden_handwritten_no_shared_short_turns():
    from sentinel.datagen.handwritten import authored_turns, load_handwritten
    from sentinel.datagen.leakage import bank_short_turns, handwritten_short_turns
    from sentinel.datagen.templates_golden import GOLDEN_TEMPLATES
    hw = load_handwritten()
    if not hw:
        pytest.skip("no handwritten calls")
    a = set(bank_short_turns(GOLDEN_TEMPLATES))
    b = set(handwritten_short_turns(authored_turns(hw)))
    overlap = a & b
    assert not overlap, f"short-turn leak golden<->handwritten: {sorted(overlap)}"


def test_heldout_handwritten_no_shared_5grams():
    from sentinel.datagen.handwritten import authored_turns, load_handwritten
    from sentinel.datagen.leakage import bank_ngrams, handwritten_ngrams
    from sentinel.datagen.templates_heldout import HELDOUT_TEMPLATES
    hw = load_handwritten()
    if not hw:
        pytest.skip("no handwritten calls")
    a = set(bank_ngrams(HELDOUT_TEMPLATES, 5))
    b = set(handwritten_ngrams(authored_turns(hw), 5))
    overlap = a & b
    assert not overlap, f"5-gram leak heldout<->handwritten: {sorted(overlap)}"


def test_heldout_handwritten_no_shared_short_turns():
    from sentinel.datagen.handwritten import authored_turns, load_handwritten
    from sentinel.datagen.leakage import bank_short_turns, handwritten_short_turns
    from sentinel.datagen.templates_heldout import HELDOUT_TEMPLATES
    hw = load_handwritten()
    if not hw:
        pytest.skip("no handwritten calls")
    a = set(bank_short_turns(HELDOUT_TEMPLATES))
    b = set(handwritten_short_turns(authored_turns(hw)))
    overlap = a & b
    assert not overlap, f"short-turn leak heldout<->handwritten: {sorted(overlap)}"


def test_dev_handwritten_no_shared_5grams():
    from sentinel.datagen.handwritten import authored_turns, load_handwritten
    from sentinel.datagen.leakage import bank_ngrams, handwritten_ngrams
    from sentinel.datagen.templates_dev import DEV_TEMPLATES
    hw = load_handwritten()
    if not hw:
        pytest.skip("no handwritten calls")
    a = set(bank_ngrams(DEV_TEMPLATES, 5))
    b = set(handwritten_ngrams(authored_turns(hw), 5))
    overlap = a & b
    assert not overlap, f"5-gram leak dev<->handwritten: {sorted(overlap)}"


def test_dev_handwritten_no_shared_short_turns():
    from sentinel.datagen.handwritten import authored_turns, load_handwritten
    from sentinel.datagen.leakage import bank_short_turns, handwritten_short_turns
    from sentinel.datagen.templates_dev import DEV_TEMPLATES
    hw = load_handwritten()
    if not hw:
        pytest.skip("no handwritten calls")
    a = set(bank_short_turns(DEV_TEMPLATES))
    b = set(handwritten_short_turns(authored_turns(hw)))
    overlap = a & b
    assert not overlap, f"short-turn leak dev<->handwritten: {sorted(overlap)}"


def test_handwritten_no_bank_slot_values_in_text():
    """A handwritten call must not reuse any bank's slot values. Subconscious
    reuse of "Ravi" or "personal loan" is the most likely leak."""
    from sentinel.datagen.handwritten import load_handwritten
    from sentinel.datagen.leakage import normalize, normalize_amount
    from sentinel.datagen.templates_dev import DEV_SLOTS
    from sentinel.datagen.templates_golden import GOLDEN_SLOTS
    from sentinel.datagen.templates_heldout import HELDOUT_SLOTS

    forbidden_names = set()
    forbidden_products = set()
    forbidden_amounts = set()
    for bank in (GOLDEN_SLOTS, HELDOUT_SLOTS, DEV_SLOTS):
        forbidden_names |= {n.lower() for n in bank.name_bank}
        forbidden_products |= {p.lower() for p in bank.product_bank}
        forbidden_amounts |= {normalize_amount(x) for x in bank.amount_bank}

    hw = load_handwritten()
    if not hw:
        pytest.skip("no handwritten calls")
    for h in hw:
        for turn in h.call.turns:
            norm = normalize(turn.text)
            for name in forbidden_names:
                assert not re.search(rf"\b{re.escape(name)}\b", norm), (
                    f"{h.call.call_id} turn {turn.idx}: uses forbidden name {name!r}"
                )
            for prod in forbidden_products:
                assert prod not in norm, (
                    f"{h.call.call_id} turn {turn.idx}: uses forbidden product {prod!r}"
                )
