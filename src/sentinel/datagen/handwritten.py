"""Handwritten call loader.

The handwritten set: 10-15 calls authored by the project owner, one JSON
file per call under data/handwritten/. Each file is an envelope:

    {"label": {...}, "call": {...}}

The label carries:
  expected_rules : tuple of rule IDs the call is expected to violate (empty
                   for a clean call).
  tests_rule     : the rule the call is a near-miss for. Present for a
                   violating call (equals its sole expected rule, unless it
                   is a multi-rule call, in which case leave empty) and for
                   a near-boundary clean call (the rule the clean call is a
                   near miss for). Absent for a fully generic clean call.
  rule_clause    : the policy clause the label rests on.
  rationale      : one-line rationale.
  labeled_by     : the author's name.

The expected *verdict* is derived from expected_rules via
expected_verdict_status — never hand-written. One source of truth.

Coverage is partial by design. Violating calls for P-TIME-01, P-LANG-01, and
P-LAT-01 are not authored: those are metadata thresholds with unit-test
coverage, and a hand-written example adds no evidence. See
data/handwritten/README.md.

Not AI-written: an AI-suggested call would mirror the generator's phrasing
and inflate the numbers. Files under _format_examples/ are format examples
only and are excluded from the glob by the leading underscore.

Lazy load: load_handwritten() does the I/O, not import. One bad file cannot
break every module that imports this one.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from sentinel.datagen.taxonomy import expected_verdict_status
from sentinel.schema import Call


_HANDWRITTEN_DIR = Path(__file__).resolve().parents[3] / "data" / "handwritten"


@dataclass(frozen=True)
class HandwrittenLabel:
    """Minimal label type for handwritten calls.

    expected_rules: rule IDs expected to fire (empty for a clean call).
    tests_rule: the rule the call is *about*. Present for violating calls
        (unless multi-rule, in which case it's empty) and for near-boundary
        clean calls (the rule the clean call is a near miss for). Absent for
        fully generic clean calls. Used by the per-rule counters to score
        clean rows — a clean call with tests_rule="P-ID-03" is scored against
        P-ID-03 as a true negative; a clean call with no tests_rule is not
        scored per rule at all (its findings go to the cross-rule block).

    No known_tier1_gaps or known_false_positives — a handwritten call is a
    claim about what *should* happen, not a claim about what Tier 1 currently
    does. Declaring a gap would turn the set into a regression fixture.
    """
    expected_rules: tuple[str, ...]
    tests_rule: str | None
    rule_clause: str
    rationale: str
    labeled_by: str
    expected_verdict: str  # derived


@dataclass(frozen=True)
class HandwrittenCall:
    call: Call
    label: HandwrittenLabel


def _load_one(path: Path) -> HandwrittenCall:
    try:
        with path.open() as fh:
            payload = json.load(fh)
    except json.JSONDecodeError as e:
        raise ValueError(f"{path.name}: invalid JSON: {e}") from e

    if "label" not in payload or "call" not in payload:
        raise ValueError(
            f"{path.name}: missing 'label' or 'call' (envelope required)"
        )
    label_raw = payload["label"]
    required = {"expected_rules", "rule_clause", "rationale", "labeled_by"}
    missing = required - set(label_raw)
    if missing:
        raise ValueError(f"{path.name}: label missing fields {sorted(missing)}")

    expected_rules = tuple(label_raw["expected_rules"])
    tests_rule = label_raw.get("tests_rule")
    # Consistency: violating calls have tests_rule == sole expected rule,
    # or empty for multi-rule. Clean calls may carry tests_rule (near-miss).
    if expected_rules and tests_rule and tests_rule not in expected_rules:
        raise ValueError(
            f"{path.name}: tests_rule={tests_rule!r} not in expected_rules="
            f"{list(expected_rules)!r}"
        )

    label = HandwrittenLabel(
        expected_rules=expected_rules,
        tests_rule=tests_rule,
        rule_clause=label_raw["rule_clause"],
        rationale=label_raw["rationale"],
        labeled_by=label_raw["labeled_by"],
        expected_verdict=expected_verdict_status(set(expected_rules)),
    )
    try:
        call = Call.model_validate(payload["call"])
    except ValidationError as e:
        raise ValueError(f"{path.name}: invalid call: {e}") from e
    return HandwrittenCall(call=call, label=label)


def load_handwritten() -> tuple[HandwrittenCall, ...]:
    """Load all handwritten calls. Raises on any malformed file, naming it.

    Skips files whose name starts with '_' (so _format_examples/ and any
    scratch files are excluded).
    """
    if not _HANDWRITTEN_DIR.exists():
        return ()
    out = []
    for path in sorted(_HANDWRITTEN_DIR.glob("*.json")):
        if path.name.startswith("_"):
            continue
        out.append(_load_one(path))
    return tuple(out)


# ---------------------------------------------------------------------------
# Adapter to the leakage machinery
# ---------------------------------------------------------------------------
# Leakage functions operate on `authored_turns(templates)` which yields
# (template_id, turns) pairs where turns is a list of (speaker, text).
# Handwritten needs a one-line adapter to yield the same shape.

def authored_turns(hws: tuple[HandwrittenCall, ...]):
    """Adapter: yield (call_id, turns) for each handwritten call.

    Reuses the same shape as templates_golden's authored_turns, so the
    leakage functions work on both banks without a second n-gram
    implementation.
    """
    for hw in hws:
        yield (
            hw.call.call_id,
            tuple((t.speaker, t.text) for t in hw.call.turns),
        )
