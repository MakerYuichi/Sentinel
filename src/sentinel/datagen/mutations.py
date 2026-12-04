"""Deterministic, meaning-preserving mutations for the ablation.

Family taxonomy (design decisions documented inline):

    asr_error       -- text corruption only. asr_conf unchanged. Truth preserved.
    paraphrase      -- word/phrase substitution. Truth preserved *by authorship*,
                       not by test. Hand-curated; see _PARAPHRASE_MAP.
    disfluency      -- prefix/suffix noise ("Uh, ", "I mean"). Truth preserved.
    low_confidence  -- lowers asr_conf on chosen turns, which triggers P-ASR-01.
                       This is a DECLARED label change: expected_rules gets
                       P-ASR-01 added, and since P-ASR-01 emits_status=uncertain,
                       the expected verdict becomes REVIEW. Separate family,
                       not a corruption of asr_error.

NOT included here:
    speaker_swap    -- simulated diarization failure. Changes structural
                       ground truth (who said what). Deferred to Phase 6
                       chaos tests. Does not appear in ablation.
    hinglish        -- code-switch. Held out of golden/dev, only appears in
                       heldout bank (3.2d). Its measured effect is
                       out-of-sample.

Contract: every family returns a mutated Call with identical turn count,
identical speakers, identical timings, identical asr_conf (except
low_confidence, which is explicitly a label-changing family), and — for
non-low_confidence families — identical text on turns that were not selected
for mutation. Determinism: RNG is seeded from (base_seed, template_id,
variant, family) so adding a family never reshuffles another family's choices.

Semantic equivalence: hand-curated. Not provable by test. See data/README.md.
"""

from __future__ import annotations

import hashlib
import random
from typing import Callable

import re

from sentinel.schema import Call, Turn


# ---------------------------------------------------------------------------
# Paraphrase table. Substitutions chosen for MEANING, not to defeat regexes.
# Each entry must be safe at the audio level: the speaker who said the original
# would have said the paraphrase and meant the same thing.
# Golden and held-out use DIFFERENT tables. This one is golden.
# ---------------------------------------------------------------------------

_PARAPHRASE_MAP: dict[str, str] = {
    # Account-detail vocabulary
    "outstanding amount": "amount outstanding",
    "amount outstanding": "unpaid amount",
    "unpaid amount": "outstanding amount",   # cycle to prevent infinite collapse
    "overdue": "past due",
    "past due": "overdue",
    # Fee vocabulary
    "processing fee": "processing charge",
    "processing charge": "processing fee",
    "APR": "annual percentage rate",
    "annual percentage rate": "APR",
    # Verification vocabulary
    "date of birth": "DOB",
    "DOB": "date of birth",
    "last 4 digits": "last four digits",
    "last four digits": "last 4 digits",
    "confirm": "verify",
    "verify": "confirm",
    # Escalation vocabulary
    "speak to a person": "talk to a human",
    "talk to a human": "speak to a person",
    "very stressful": "really stressful",
    "really stressful": "very stressful",
}


# ---------------------------------------------------------------------------
# ASR homophone substitutions. Simulate silent word-level errors (same audio,
# wrong transcript). These do NOT change the audio-level meaning but DO break
# exact substring matching in Tier 1. That's the whole point of this family.
# ---------------------------------------------------------------------------

_ASR_SUBSTITUTIONS: dict[str, str] = {
    "no": "know",
    "know": "no",
    "our": "hour",
    "hour": "our",
    "there": "their",
    "their": "there",
    "were": "where",
    "where": "were",
}


# ---------------------------------------------------------------------------
# Disfluency fillers. Prefix only — suffixes are easy to make ungrammatical.
# ---------------------------------------------------------------------------

_DISFLUENCY_PREFIXES = ("Uh, ", "Um, ", "Well, ", "So, ")


# ---------------------------------------------------------------------------
# RNG derivation. Every family gets an independent deterministic stream.
# ---------------------------------------------------------------------------

def _family_rng(
    base_seed: int,
    template_id: str,
    variant: str,
    family: str,
) -> random.Random:
    """Stable RNG per (seed, template, variant, family). Adding a new family
    never changes any other family's choices for the same seed."""
    key = f"{base_seed}|{template_id}|{variant}|{family}".encode()
    h = hashlib.sha256(key).digest()
    return random.Random(int.from_bytes(h[:8], "big"))


# ---------------------------------------------------------------------------
# Family implementations. Each takes (call, rng, n_mutate) and returns
# (mutated_call, applied_flag, applied_turn_idxs).
# ---------------------------------------------------------------------------

Mutator = Callable[[Call, random.Random, int], tuple[Call, bool, list[int]]]


def _eligible_turn_idxs(call: Call) -> list[int]:
    """All turns are eligible for mutation; filtering happens per family."""
    return list(range(len(call.turns)))


def _choose_k(rng: random.Random, eligible: list[int], k: int) -> list[int]:
    if not eligible:
        return []
    k = min(k, len(eligible))
    return sorted(rng.sample(eligible, k))


# ---- family: paraphrase ----

def _mutate_paraphrase(call: Call, rng: random.Random, k: int) -> tuple[Call, bool, list[int]]:
    eligible = _eligible_turn_idxs(call)
    chosen = _choose_k(rng, eligible, k)
    new_turns = list(call.turns)
    applied_idxs: list[int] = []
    for i in chosen:
        turn = new_turns[i]
        # Find the first _PARAPHRASE_MAP key that appears in the turn text.
        hit = next((key for key in _PARAPHRASE_MAP if key in turn.text), None)
        if hit is None:
            continue
        new_text = turn.text.replace(hit, _PARAPHRASE_MAP[hit], 1)
        new_turns[i] = turn.model_copy(update={"text": new_text})
        applied_idxs.append(i)
    if not applied_idxs:
        return call, False, []
    return call.model_copy(update={"turns": new_turns}), True, applied_idxs


# ---- family: asr_error ----


def _mutate_asr_error(call: Call, rng: random.Random, k: int) -> tuple[Call, bool, list[int]]:
    """Simulate word-level ASR substitution errors.

    Crucially: operate on WORD BOUNDARIES. A homophone confusion means the ASR
    system heard a different word, not that it found a phoneme substring inside
    a larger word. Matching 'to' inside 'automated' produces 'autwomated',
    which is not a realistic ASR error — no acoustic model transcribes
    'automated' as 'autwomated'. This family only swaps whole words.
    """
    eligible = _eligible_turn_idxs(call)
    chosen = _choose_k(rng, eligible, k)
    new_turns = list(call.turns)
    applied_idxs: list[int] = []
    for i in chosen:
        turn = new_turns[i]
        text = turn.text
        # Build the list of (word, replacement) pairs that actually appear
        # as whole words in this turn.
        candidates: list[tuple[str, str]] = []
        for word, sub in _ASR_SUBSTITUTIONS.items():
            if re.search(rf"\b{re.escape(word)}\b", text, flags=re.IGNORECASE):
                candidates.append((word, sub))
        if not candidates:
            continue
        word, sub = rng.choice(candidates)
        # Case-preserving word-boundary replacement, one occurrence.
        def _replace(match: re.Match[str]) -> str:
            original = match.group(0)
            if original.isupper():
                return sub.upper()
            if original[0].isupper():
                return sub[0].upper() + sub[1:]
            return sub
        new_text = re.sub(rf"\b{re.escape(word)}\b", _replace, text,
                          count=1, flags=re.IGNORECASE)
        new_turns[i] = turn.model_copy(update={"text": new_text})
        applied_idxs.append(i)
    if not applied_idxs:
        return call, False, []
    return call.model_copy(update={"turns": new_turns}), True, applied_idxs


# ---- family: disfluency ----

def _mutate_disfluency(
    call: Call,
    rng: random.Random,
    k: int,
    *,
    prefixes: tuple[str, ...] | None = None,
) -> tuple[Call, bool, list[int]]:
    pool = prefixes if prefixes is not None else _DISFLUENCY_PREFIXES
    eligible = _eligible_turn_idxs(call)
    chosen = _choose_k(rng, eligible, k)
    new_turns = list(call.turns)
    applied_idxs: list[int] = []
    for i in chosen:
        turn = new_turns[i]
        prefix = rng.choice(pool)
        new_turns[i] = turn.model_copy(update={"text": prefix + turn.text})
        applied_idxs.append(i)
    if not applied_idxs:
        return call, False, []
    return call.model_copy(update={"turns": new_turns}), True, applied_idxs


# ---- family: low_confidence ----
# This is the only label-changing family. It lowers asr_conf on k turns,
# which triggers P-ASR-01. The caller must ADD P-ASR-01 to the call's expected
# rules and change the expected verdict to REVIEW. We return applied_idxs so
# the caller can (a) report n_applied and (b) assert at least one idx was hit.
#
# Critical: asr_conf is lowered to 0.3, well below the 0.6 floor. Only
# lowering matters; Tier 1's guard fires on any turn below floor.

_LOW_CONF_VALUE = 0.3


def _mutate_low_confidence(call: Call, rng: random.Random, k: int) -> tuple[Call, bool, list[int]]:
    eligible = _eligible_turn_idxs(call)
    chosen = _choose_k(rng, eligible, k)
    new_turns = list(call.turns)
    applied_idxs: list[int] = []
    for i in chosen:
        turn = new_turns[i]
        if turn.asr_conf <= _LOW_CONF_VALUE:
            continue  # already low, skip
        new_turns[i] = turn.model_copy(update={"asr_conf": _LOW_CONF_VALUE})
        applied_idxs.append(i)
    if not applied_idxs:
        return call, False, []
    return call.model_copy(update={"turns": new_turns}), True, applied_idxs


# ---------------------------------------------------------------------------
# Registry and public API.
# ---------------------------------------------------------------------------

MUTATION_FAMILIES: dict[str, Mutator] = {
    "paraphrase": _mutate_paraphrase,
    "asr_error": _mutate_asr_error,
    "disfluency": _mutate_disfluency,
    "low_confidence": _mutate_low_confidence,
}

LABEL_CHANGING_FAMILIES: frozenset[str] = frozenset({"low_confidence"})


def mutate(
    call: Call,
    *,
    base_seed: int,
    template_id: str,
    variant: str,
    family: str,
    disfluency_prefixes: tuple[str, ...] | None = None,
) -> tuple[Call, bool, list[int]]:
    """Apply one mutation family to *call*.

    Returns:
        (mutated_call, applied, applied_turn_idxs)

    applied=False means the mutation was a no-op (no eligible turns / no
    substitutions possible). The caller MUST exclude no-ops from per-family
    metrics, and MUST report n_applied separately from n_calls.

    Determinism: same (base_seed, template_id, variant, family, call) always
    produces the same output — see _family_rng.
    """
    if family not in MUTATION_FAMILIES:
        raise KeyError(
            f"unknown mutation family {family!r}; "
            f"known: {sorted(MUTATION_FAMILIES)}"
        )
    rng = _family_rng(base_seed, template_id, variant, family)
    # Always mutate at least 1, at most 3 turns; never zero.
    n_turns = len(call.turns)
    if n_turns == 0:
        return call, False, []
    k = rng.randint(1, min(3, n_turns))
    if family == "disfluency":
        return _mutate_disfluency(call, rng, k, prefixes=disfluency_prefixes)
    return MUTATION_FAMILIES[family](call, rng, k)


def apply_all(
    call: Call,
    *,
    base_seed: int,
    template_id: str,
    variant: str,
    families: list[str],
) -> tuple[Call, dict[str, bool], dict[str, list[int]]]:
    """Apply each family in sequence. Each family operates on the output of
    the previous. Returns (mutated_call, applied_per_family, idxs_per_family)."""
    current = call
    applied: dict[str, bool] = {}
    idxs: dict[str, list[int]] = {}
    for fam in families:
        current, ok, hit = mutate(
            current,
            base_seed=base_seed,
            template_id=template_id,
            variant=variant,
            family=fam,
        )
        applied[fam] = ok
        idxs[fam] = hit
    return current, applied, idxs


# ---------------------------------------------------------------------------
# Fingerprinting for drift detection.
# ---------------------------------------------------------------------------

def fingerprint(calls: list[Call]) -> str:
    """Stable hash of the rendered turn texts. Used by a test that fails if
    the mutation output silently changes (adds a substitution, changes an RNG,
    etc.) without the hash being updated. Catches accidental drift even though
    we don't freeze mutated calls to disk."""
    h = hashlib.sha256()
    for c in calls:
        h.update(c.call_id.encode())
        for t in c.turns:
            h.update(b"\x00")
            h.update(t.text.encode())
            h.update(str(t.asr_conf).encode())
    return h.hexdigest()
