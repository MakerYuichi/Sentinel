"""Leakage checks between template banks.

A "bank" is a `tuple[CallTemplate, ...]` plus a `BankSlots`. Two banks leak
if they share:

  - any 5-gram across any turn (HARD fail)
  - any 4-gram (INFORMATIONAL — printed for review, does not fail)
  - any whole turn with fewer than 5 tokens (HARD fail; short turns can't
    produce 5-grams, so "Yes, speaking." duplicates would otherwise slip)
  - any slot value (name / amount / product), normalized
  - any mutation-table (source, replacement) pair between golden and heldout
  - any violating-metadata tuple per rule (see `metadata_trigger_leakage`)

Normalization (applied before all comparisons):
  - lowercase
  - non-alphanumeric runs (including whitespace) collapsed to a single space
  - strip leading/trailing whitespace
  - keep digits as tokens

Placeholders `{customer_name}`, `{amount}`, `{product}` are NOT rendered;
the raw template text is compared. Rendering would inflate distinctness:
"Hello Ravi, this is ..." and "Hello Priya, this is ..." produce different
n-grams even though they share the same opening. The slot bank is checked
separately, and per-turn n-grams never span turn boundaries.

See data/README.md for the design rationale and allowlist policy.
"""

from __future__ import annotations

import itertools
import re
from typing import Iterable, Mapping

from sentinel.datagen.template_types import BankSlots, CallTemplate


_NORM_RE = re.compile(r"[^a-z0-9]+")


# ---------------------------------------------------------------------------
# Normalization
# ---------------------------------------------------------------------------

def normalize(text: str) -> str:
    """Lowercase, collapse non-alphanumeric runs, strip."""
    return _NORM_RE.sub(" ", text.lower()).strip()


def tokens_of(text: str) -> tuple[str, ...]:
    return tuple(normalize(text).split())


def normalize_amount(text: str) -> str:
    """Compare amounts by numeric value, so '₹5,000', 'Rs 5000', '5k' match."""
    # Extract digits; treat trailing 'k' as *1000; strip commas/spaces.
    s = text.lower().replace(",", "").replace(" ", "")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(k|thousand|000)?", s)
    if not m:
        return text.lower()
    val = float(m.group(1))
    if m.group(2) == "k":
        val *= 1000
    elif m.group(2) == "thousand":
        val *= 1000
    return f"{int(val)}"


# ---------------------------------------------------------------------------
# Turns and n-grams
# ---------------------------------------------------------------------------

def authored_turns(
    templates: tuple[CallTemplate, ...],
) -> Iterable[tuple[str, tuple[tuple[str, str], ...]]]:
    """Yield (template_id, turns) for every half each template authors.

    A variants="both" template yields twice (clean and violating).
    """
    for tpl in templates:
        if tpl.variants in ("both", "clean"):
            yield tpl.template_id, tpl.clean_turns
        if tpl.variants in ("both", "violating"):
            yield tpl.template_id, tpl.violating_turns


def turn_ngrams(turns: Iterable[tuple[str, str]], n: int) -> set[tuple[str, ...]]:
    """All n-grams per turn, never across turn boundaries."""
    out: set[tuple[str, ...]] = set()
    for _speaker, text in turns:
        toks = tokens_of(text)
        for i in range(len(toks) - n + 1):
            out.add(toks[i : i + n])
    return out


def bank_ngrams(templates: tuple[CallTemplate, ...], n: int) -> dict[tuple[str, ...], list[str]]:
    """Map from each n-gram to the template IDs that contain it."""
    result: dict[tuple[str, ...], list[str]] = {}
    for tpl_id, turns in authored_turns(templates):
        for gram in turn_ngrams(turns, n):
            result.setdefault(gram, []).append(tpl_id)
    return result


# ---------------------------------------------------------------------------
# Whole-turn (short) matches
# ---------------------------------------------------------------------------

_SHORT_TURN_MAX_TOKENS = 4


def bank_short_turns(templates: tuple[CallTemplate, ...]) -> dict[tuple[str, ...], list[str]]:
    """Map from each short whole turn (<5 tokens) to the template IDs that contain it."""
    result: dict[tuple[str, ...], list[str]] = {}
    for tpl_id, turns in authored_turns(templates):
        for _speaker, text in turns:
            toks = tokens_of(text)
            if 1 <= len(toks) <= _SHORT_TURN_MAX_TOKENS:
                result.setdefault(toks, []).append(tpl_id)
    return result


# ---------------------------------------------------------------------------
# Slot-bank overlap
# ---------------------------------------------------------------------------

def shared_slots(a: BankSlots, b: BankSlots) -> dict[str, set[str]]:
    """Slot values that appear in both banks, per field."""
    overlaps: dict[str, set[str]] = {}
    a_names = {n.lower() for n in a.name_bank}
    b_names = {n.lower() for n in b.name_bank}
    if a_names & b_names:
        overlaps["name_bank"] = a_names & b_names
    a_amounts = {normalize_amount(x) for x in a.amount_bank}
    b_amounts = {normalize_amount(x) for x in b.amount_bank}
    if a_amounts & b_amounts:
        overlaps["amount_bank"] = a_amounts & b_amounts
    a_products = {p.lower() for p in a.product_bank}
    b_products = {p.lower() for p in b.product_bank}
    if a_products & b_products:
        overlaps["product_bank"] = a_products & b_products
    return overlaps


def slot_values_for_handwritten_overlap(
    banks: Mapping[str, BankSlots],
) -> dict[str, set[str]]:
    """Flatten the union of every bank's slot values (name/amount/product),
    normalized per field, for checking against handwritten text."""
    out: dict[str, set[str]] = {
        "name_bank": set(),
        "amount_bank": set(),
        "product_bank": set(),
    }
    for bank in banks.values():
        out["name_bank"] |= {n.lower() for n in bank.name_bank}
        out["amount_bank"] |= {normalize_amount(x) for x in bank.amount_bank}
        out["product_bank"] |= {p.lower() for p in bank.product_bank}
    return out


# ---------------------------------------------------------------------------
# Metadata trigger leakage
# ---------------------------------------------------------------------------
# Only *violating* metadata tuples count as leakage. Clean metadata values
# (a normal 10:00 IST call) can overlap between banks — they test the same
# valid case.
#
# Per rule, the "trigger tuple" is:
#   P-TIME-01: (started_at, customer_tz)
#   P-LANG-01: (language,)
#   P-ASR-01:  (per_turn_asr_conf,)
#   P-LAT-01:  (extra_turn_times,)

_METADATA_RULES = frozenset({"P-TIME-01", "P-LANG-01", "P-ASR-01", "P-LAT-01"})


def _trigger_tuple(tpl: CallTemplate) -> tuple:
    rid = tpl.violates_rule.value.rule_id
    if rid == "P-TIME-01":
        return (tpl.started_at, tpl.customer_tz)
    if rid == "P-LANG-01":
        return (tpl.language,)
    if rid == "P-ASR-01":
        return tuple(tpl.per_turn_asr_conf)
    if rid == "P-LAT-01":
        return tuple(tpl.extra_turn_times)
    return ()


def violating_trigger_tuples(
    templates: tuple[CallTemplate, ...],
) -> dict[str, set[tuple]]:
    """Per rule, the set of violating-template metadata trigger tuples."""
    out: dict[str, set[tuple]] = {rid: set() for rid in _METADATA_RULES}
    for tpl in templates:
        rid = tpl.violates_rule.value.rule_id
        if rid not in _METADATA_RULES:
            continue
        if tpl.variants not in ("both", "violating"):
            continue
        out[rid].add(_trigger_tuple(tpl))
    return out


def metadata_trigger_leakage(
    bank_a: tuple[CallTemplate, ...],
    bank_b: tuple[CallTemplate, ...],
) -> dict[str, set[tuple]]:
    """Shared violating-metadata tuples per rule."""
    a = violating_trigger_tuples(bank_a)
    b = violating_trigger_tuples(bank_b)
    return {rid: a[rid] & b[rid] for rid in _METADATA_RULES if a[rid] & b[rid]}


# ---------------------------------------------------------------------------
# High-level check
# ---------------------------------------------------------------------------

def report_pair(
    label_a: str,
    bank_a: tuple[CallTemplate, ...],
    label_b: str,
    bank_b: tuple[CallTemplate, ...],
    *,
    n_hard: int = 5,
    n_info: int = 4,
) -> dict:
    """Return a structured report of leaks between bank_a and bank_b.

    Includes:
      - ngram_hard: set of shared n_hard-grams (5-grams)
      - ngram_info: set of shared n_info-grams (4-grams)
      - short_turns: set of shared short whole turns
      - metadata_triggers: dict rule_id -> shared trigger tuples
    Slot and mutation-table checks are separate (they need the slot banks /
    mutations module, not just the templates).
    """
    a_grams = bank_ngrams(bank_a, n_hard)
    b_grams = bank_ngrams(bank_b, n_hard)
    ngram_hard = set(a_grams) & set(b_grams)

    a_info = bank_ngrams(bank_a, n_info)
    b_info = bank_ngrams(bank_b, n_info)
    ngram_info = set(a_info) & set(b_info)

    a_short = bank_short_turns(bank_a)
    b_short = bank_short_turns(bank_b)
    short_turns = set(a_short) & set(b_short)

    meta = metadata_trigger_leakage(bank_a, bank_b)

    return {
        "ngram_hard": ngram_hard,
        "ngram_info": ngram_info,
        "short_turns": short_turns,
        "metadata_triggers": meta,
        "a_grams": a_grams,
        "b_grams": b_grams,
        "a_short": a_short,
        "b_short": b_short,
    }

# ---------------------------------------------------------------------------
# tier2_examples leakage
# ---------------------------------------------------------------------------
# The policy's `tier2_examples` field is what Tier 2 will score turns against.
# If a heldout or dev template reuses any example phrasing, Tier 2 "wins by
# lookup." This function extracts every example phrase as an n-gram set so
# the checker can test overlap.

def tier2_example_ngrams(
    tier2_examples_by_rule: dict[str, tuple[str, ...]],
    n: int,
) -> dict[tuple[str, ...], list[str]]:
    """Map n-gram -> list of rule IDs whose example contains it."""
    out: dict[tuple[str, ...], list[str]] = {}
    for rid, examples in tier2_examples_by_rule.items():
        for example in examples:
            toks = tokens_of(example)
            for i in range(len(toks) - n + 1):
                out.setdefault(toks[i : i + n], []).append(rid)
    return out


def tier2_examples_leakage(
    tier2_examples_by_rule: dict[str, tuple[str, ...]],
    bank_templates: tuple[CallTemplate, ...],
    *,
    n: int = 5,
) -> set[tuple[str, ...]]:
    """n-grams in both tier2_examples and the bank's turns."""
    examples = tier2_example_ngrams(tier2_examples_by_rule, n)
    bank = bank_ngrams(bank_templates, n)
    return set(examples) & set(bank)

# ---------------------------------------------------------------------------
# Handwritten adapters
# ---------------------------------------------------------------------------
# Handwritten calls are concrete Calls, not templates. Rather than duplicate
# the n-gram logic, these wrappers reuse turn_ngrams / tokens_of on the
# (call_id, turns) pairs that handwritten.authored_turns yields. Same shape as
# templates_golden's authored_turns — the format is the contract, not the type.

def handwritten_ngrams(
    hw_authored_turns,
    n: int,
) -> dict[tuple[str, ...], list[str]]:
    """Map from each n-gram to the handwritten call IDs that contain it.

    hw_authored_turns is an iterable of (call_id, tuple[(speaker, text), ...])
    — same shape as `authored_turns(HandwrittenCall)` in handwritten.py.
    """
    result: dict[tuple[str, ...], list[str]] = {}
    for call_id, turns in hw_authored_turns:
        for gram in turn_ngrams(turns, n):
            result.setdefault(gram, []).append(call_id)
    return result


def handwritten_short_turns(
    hw_authored_turns,
) -> dict[tuple[str, ...], list[str]]:
    """Map from each short whole turn (<5 tokens) to handwritten call IDs."""
    result: dict[tuple[str, ...], list[str]] = {}
    for call_id, turns in hw_authored_turns:
        for _speaker, text in turns:
            toks = tokens_of(text)
            if 1 <= len(toks) <= _SHORT_TURN_MAX_TOKENS:
                result.setdefault(toks, []).append(call_id)
    return result
