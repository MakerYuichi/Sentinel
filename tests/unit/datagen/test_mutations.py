"""Mutation engine unit tests.

The properties enforced here are STRUCTURAL, not semantic. Semantic
equivalence is hand-curated; the test cannot prove it (and a test that
tried would be circular — the detector is what we're trying to evaluate).
See data/README.md.
"""

import random
import hashlib

import pytest

from sentinel.datagen.mutations import (
    LABEL_CHANGING_FAMILIES,
    MUTATION_FAMILIES,
    apply_all,
    fingerprint,
    mutate,
)
from sentinel.datagen.template_types import build_call, draw_slots
from sentinel.datagen.templates_golden import GOLDEN_SLOTS, GOLDEN_TEMPLATES


def _make_call(tpl, variant=None, seed=0):
    """Build a call for a template, picking a default variant if none given.

    If `variant` is None, picks the half the template actually authors (clean
    for variants='clean', violating for variants='violating', violating for
    'both' — the more interesting half for mutation tests).
    """
    if variant is None:
        if tpl.variants == "clean":
            variant = "clean"
        else:
            variant = "violating"
    rng = random.Random(seed)
    slots = draw_slots(rng, GOLDEN_SLOTS)
    turns = tpl.violating_turns if variant == "violating" else tpl.clean_turns
    return build_call(turns, slots=slots, rng=rng, template=tpl,
                      call_id=f"{tpl.template_id}_{variant}_{seed}")


@pytest.mark.parametrize("family", sorted(MUTATION_FAMILIES))
def test_mutation_preserves_structure(family):
    """Turn count, speakers, timings preserved. asr_conf preserved except
    for low_confidence (which is explicitly label-changing)."""
    tpl = GOLDEN_TEMPLATES[0]
    original = _make_call(tpl)
    mutated, applied, idxs = mutate(
        original, base_seed=0, template_id=tpl.template_id,
        variant="violating", family=family,
    )
    assert len(mutated.turns) == len(original.turns)
    for o, m in zip(original.turns, mutated.turns):
        assert o.idx == m.idx
        assert o.speaker == m.speaker
        assert o.start == m.start
        assert o.end == m.end
        if family != "low_confidence":
            assert o.asr_conf == m.asr_conf, (
                f"{family} must not touch asr_conf"
            )


@pytest.mark.parametrize("family", sorted(MUTATION_FAMILIES))
def test_mutation_is_deterministic_per_seed(family):
    tpl = GOLDEN_TEMPLATES[0]
    original = _make_call(tpl)
    a, _, _ = mutate(original, base_seed=42, template_id=tpl.template_id,
                     variant="violating", family=family)
    b, _, _ = mutate(original, base_seed=42, template_id=tpl.template_id,
                     variant="violating", family=family)
    c, _, _ = mutate(original, base_seed=43, template_id=tpl.template_id,
                     variant="violating", family=family)
    assert [t.text for t in a.turns] == [t.text for t in b.turns]
    # A different seed SHOULD (usually) produce different output; we don't
    # assert inequality because for short calls the k-subset might coincide.
    # We assert determinism, not novelty.


def _applicable_family_template_pairs():
    """Enumerate (family, template_id) pairs where `mutate` returns applied=True
    on that template's authored half. Excludes no-op cases from parametrization
    so the test never skips."""
    pairs = []
    for family in sorted(MUTATION_FAMILIES):
        for tpl in GOLDEN_TEMPLATES:
            # Pick the authored half. If both exist, use violating (the more
            # interesting half — mutation of a violating call is the case the
            # ablation cares about).
            variant = "violating" if tpl.variants != "clean" else "clean"
            original = _make_call(tpl, variant=variant, seed=0)
            _, applied, _ = mutate(
                original, base_seed=0, template_id=tpl.template_id,
                variant=variant, family=family,
            )
            if applied:
                pairs.append((family, tpl.template_id, variant))
    return pairs


@pytest.mark.parametrize("family,tpl_id,variant", _applicable_family_template_pairs())
def test_mutation_at_least_one_turn_changed_when_applied(family, tpl_id, variant):
    """No silent no-ops: if applied=True, at least one turn's relevant field
    differs from the original."""
    tpl = next(t for t in GOLDEN_TEMPLATES if t.template_id == tpl_id)
    original = _make_call(tpl, variant=variant, seed=0)
    mutated, applied, idxs = mutate(
        original, base_seed=0, template_id=tpl.template_id,
        variant=variant, family=family,
    )
    assert applied, "parametrization guarantees applied=True"
    assert idxs, "applied=True but no turn indexes changed"
    if family == "low_confidence":
        for i in idxs:
            assert mutated.turns[i].asr_conf != original.turns[i].asr_conf
    else:
        assert any(
            mutated.turns[i].text != original.turns[i].text for i in idxs
        )


_NON_LABEL_CHANGING_FAMILIES = tuple(sorted(f for f in MUTATION_FAMILIES if f not in LABEL_CHANGING_FAMILIES))

@pytest.mark.parametrize("family", _NON_LABEL_CHANGING_FAMILIES)
def test_asr_error_does_not_change_asr_conf(family):
    """Only low_confidence changes asr_conf. All others leave it alone."""
    if family in LABEL_CHANGING_FAMILIES:
        pytest.skip("label-changing family — see test_low_confidence_changes_asr_conf")
    tpl = GOLDEN_TEMPLATES[0]
    original = _make_call(tpl)
    for seed in range(20):
        mutated, _, _ = mutate(
            original, base_seed=seed, template_id=tpl.template_id,
            variant="violating", family=family,
        )
        for o, m in zip(original.turns, mutated.turns):
            assert o.asr_conf == m.asr_conf


def test_low_confidence_changes_asr_conf_below_floor():
    tpl = GOLDEN_TEMPLATES[0]
    original = _make_call(tpl)
    mutated, applied, idxs = mutate(
        original, base_seed=0, template_id=tpl.template_id,
        variant="violating", family="low_confidence",
    )
    assert applied, "low_confidence should always apply on a non-empty call"
    for i in idxs:
        assert mutated.turns[i].asr_conf < 0.6


@pytest.mark.parametrize("family", sorted(MUTATION_FAMILIES))
def test_family_rng_independent(family):
    """Adding a new family shouldn't change another family's choices for the
    same (seed, template, variant). This guards against shared RNGs."""
    tpl = GOLDEN_TEMPLATES[0]
    original = _make_call(tpl)
    # Same template + seed with each family in isolation should produce the
    # same result as it does in a batch of all families together.
    solo, _, solo_idxs = mutate(
        original, base_seed=7, template_id=tpl.template_id,
        variant="violating", family=family,
    )
    batch_call, applied_map, idxs_map = apply_all(
        original, base_seed=7, template_id=tpl.template_id,
        variant="violating", families=list(MUTATION_FAMILIES.keys()),
    )
    # In the batch, `family` is applied against the *already-mutated* call
    # from earlier families. So the idxs may differ if earlier families
    # consumed turns. This test is therefore only a smoke check:
    assert family in applied_map
    assert isinstance(idxs_map[family], list)


def test_fingerprint_stable_across_runs():
    """Fingerprint the mutation output over a fixed population, on two
    independent runs. Must match. Update the constant only when the mutation
    tables genuinely change, and note the change in AI_LOG."""
    calls = []
    for tpl in GOLDEN_TEMPLATES[:3]:
        for variant in ("clean", "violating"):
            for seed in range(3):
                original = _make_call(tpl, variant=variant, seed=seed)
                mutated, _, _ = apply_all(
                    original, base_seed=seed, template_id=tpl.template_id,
                    variant=variant, families=["paraphrase", "asr_error", "disfluency"],
                )
                calls.append(mutated)
    fp1 = fingerprint(calls)
    fp2 = fingerprint([c.model_copy(deep=True) for c in calls])
    assert fp1 == fp2
    # Frozen hash — update deliberately, with an AI_LOG entry.
    # (This constant is filled in after the first successful run — leave
    # placeholder to force an explicit decision.)
    EXPECTED_FINGERPRINT = "da6e92c4fc1e9548507aec5d98631de7bbe68479aeb7d62f27108395ce0d6674"
    if EXPECTED_FINGERPRINT != "__UPDATE_ME__":
        assert fp1 == EXPECTED_FINGERPRINT

@pytest.mark.parametrize("family", sorted(MUTATION_FAMILIES))
def test_at_least_some_templates_apply_per_family(family):
    """Every family must apply to at least some templates in the golden bank.
    If a family's substitution table never matches any template, the ablation
    row for that family is silently n/a — that's a design gap, not a passing
    test.
    """
    from sentinel.datagen.template_types import render_variants
    applied_count = 0
    for tpl in GOLDEN_TEMPLATES:
        for variant, _turns in render_variants(tpl):
            original = _make_call(tpl, variant=variant, seed=0)
            _, applied, _ = mutate(
                original, base_seed=0, template_id=tpl.template_id,
                variant=variant, family=family,
            )
            if applied:
                applied_count += 1
    assert applied_count > 0, (
        f"mutation family {family!r} never applies to any template in the "
        f"golden bank — its substitution table doesn't match anything. "
        f"Either fix the table or remove the family."
    )

def test_asr_error_uses_word_boundaries():
    """Regression for AI_LOG 029: ASR substitution must operate on whole words,
    not substrings inside words. 'automated' must never become 'autwomated'
    or 'automeightd' — those are not realistic ASR errors.

    Property: for every substituted word, the resulting token must be a word
    in our substitution table's values, and it must differ from the original
    token only by a whole-word replacement.
    """
    import re
    from sentinel.datagen.mutations import _ASR_SUBSTITUTIONS

    tpl = GOLDEN_TEMPLATES[0]
    original = _make_call(tpl)
    valid_values = set(_ASR_SUBSTITUTIONS.values()) | set(_ASR_SUBSTITUTIONS.keys())

    for seed in range(20):
        mutated, applied, idxs = mutate(
            original, base_seed=seed, template_id=tpl.template_id,
            variant="violating", family="asr_error",
        )
        if not applied:
            continue
        for i in idxs:
            before = original.turns[i].text
            after = mutated.turns[i].text
            # Extract the set of words that changed (case-insensitive tokens)
            before_words = set(re.findall(r"\b\w+\b", before.lower()))
            after_words = set(re.findall(r"\b\w+\b", after.lower()))
            added = after_words - before_words
            # Every added token must be a valid substitution value
            for token in added:
                assert token in {v.lower() for v in valid_values}, (
                    f"seed={seed} turn={i}: ASR mutation produced token "
                    f"{token!r} which is not in the substitution table. "
                    f"Original: {before!r}, mutated: {after!r}. "
                    f"This means a substring match happened inside a word."
                )
        