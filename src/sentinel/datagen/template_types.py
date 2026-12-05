"""Template types and rendering.

Design:
  - Slots are drawn ONCE per call (draw_slots), in fixed order (name, amount,
    product). A template may use `{customer_name}` multiple times; it always
    resolves to the same value within one call.
  - render() is a strict placeholder substituter: it raises on unknown keys
    and never uses str.format (so literal braces in text are safe).
  - CallTemplate declares expected_rules (authored, not observed) and
    known_tier1_gaps / known_false_positives for the detector behavior that
    Tier 1 is *known* to miss or flag on purpose. The contract test asserts
    those gaps are real — if Tier 1 starts catching a declared gap, the test
    fails and forces the entry to be updated.
  - No skeletons and no banks live here. Those are per-bank, in their own
    modules, so held-out's wording can't accidentally share golden's.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass

from sentinel.datagen.taxonomy import ViolationType
from sentinel.schema import Call, Turn
from typing import Literal


_PLACEHOLDER_RE = re.compile(r"\{([a-z_]+)\}")


@dataclass(frozen=True)
class BankSlots:
    name_bank: tuple[str, ...]
    amount_bank: tuple[str, ...]
    product_bank: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.name_bank or not self.amount_bank or not self.product_bank:
            raise ValueError("all banks must be non-empty")


@dataclass(frozen=True)
class Slots:
    customer_name: str
    amount: str
    product: str


def draw_slots(rng: random.Random, bank: BankSlots) -> Slots:
    """Draw once per call, in fixed order. Always draws all three, so the
    random stream doesn't depend on which placeholders the template uses."""
    name = rng.choice(bank.name_bank)
    amount = rng.choice(bank.amount_bank)
    product = rng.choice(bank.product_bank)
    return Slots(customer_name=name, amount=amount, product=product)


def render(text: str, slots: Slots) -> str:
    """Substitute {customer_name}, {amount}, {product}. Raise on unknown."""
    def sub(m: re.Match[str]) -> str:
        key = m.group(1)
        if key == "customer_name":
            return slots.customer_name
        if key == "amount":
            return slots.amount
        if key == "product":
            return slots.product
        raise ValueError(f"unknown placeholder: {{{key}}}")
    return _PLACEHOLDER_RE.sub(sub, text)


@dataclass(frozen=True)
class CallTemplate:
    """A call scenario. See `variants` for which half(s) this template authors.

    Field notes:
      - violates_rule: the rule whose behavior this scenario *tests*. For a
        variants="both" template it names the rule the violating half breaches
        and the clean half avoids. For a variants="clean" or "violating"
        template it names the rule the *pair* is about.
      - expected_rules: the rules expected to fire on the violating half. Empty
        for variants="clean" (nothing should fire on a clean call).
      - variants: which turn halves this template authors. "both" authors
        clean_turns and violating_turns; "clean" authors only clean_turns
        (violating_turns must be empty); "violating" authors only
        violating_turns (clean_turns must be empty). The missing half is
        validated as empty in __post_init__ so stale data can't hide.
      - started_at, language, customer_tz, per_turn_asr_conf, extra_turn_times:
        template-wide. They apply to whichever half exists. A metadata rule
        whose clean and violating cases differ in these fields needs two
        templates, one variants="clean" and one variants="violating".
      - known_tier1_gaps: declared false negatives on the violating half.
        Empty for variants="clean".
      - known_false_positives: declared false positives on the clean half.
        Each must equal violates_rule's ID. Empty for variants="violating".
    """
    template_id: str
    violates_rule: ViolationType
    expected_rules: tuple[str, ...]
    clean_turns: tuple[tuple[str, str], ...]
    violating_turns: tuple[tuple[str, str], ...]
    language: str = "en"
    customer_tz: str = "Asia/Kolkata"
    started_at: str = "2026-12-03T10:00:00+05:30"  # inside 8-19 window
    known_tier1_gaps: tuple[str, ...] = ()          # expected false negatives
    known_false_positives: tuple[str, ...] = ()     # expected false positives
    per_turn_asr_conf: tuple[float, ...] = ()
    extra_turn_times: tuple[tuple[float, float], ...] = ()
    variants: Literal["both", "clean", "violating"] = "both"
    violation_turn_idxs: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        # 1. variants literal check (defensive; type checker also catches)
        if self.variants not in ("both", "clean", "violating"):
            raise ValueError(
                f"{self.template_id}: invalid variants {self.variants!r}"
            )

        # 2. variants vs expected_rules
        if self.variants == "clean":
            if self.expected_rules:
                raise ValueError(
                    f"{self.template_id}: variants='clean' requires "
                    f"expected_rules=(), got {self.expected_rules!r}"
                )
            if self.known_tier1_gaps:
                raise ValueError(
                    f"{self.template_id}: variants='clean' must not declare "
                    f"known_tier1_gaps"
                )
        else:
            if self.violates_rule.value.rule_id not in self.expected_rules:
                raise ValueError(
                    f"{self.template_id}: expected_rules must contain "
                    f"{self.violates_rule.value.rule_id!r}, "
                    f"got {self.expected_rules!r}"
                )

        # 3. known_false_positives: each must equal violates_rule
        for fp in self.known_false_positives:
            if fp != self.violates_rule.value.rule_id:
                raise ValueError(
                    f"{self.template_id}: known_false_positive {fp!r} must "
                    f"equal violates_rule ({self.violates_rule.value.rule_id!r}). "
                    f"Cross-rule false alarms are template bugs, not "
                    f"declarations."
                )

        # 4. violating-only: no known_false_positives
        if self.variants == "violating" and self.known_false_positives:
            raise ValueError(
                f"{self.template_id}: variants='violating' must not declare "
                f"known_false_positives (no clean half exists)"
            )

        # 5. known_tier1_gaps must be subset of expected_rules
        for g in self.known_tier1_gaps:
            if g not in self.expected_rules:
                raise ValueError(
                    f"{self.template_id}: known_tier1_gap {g!r} not in "
                    f"expected_rules"
                )

        # 6. Turn halves: symmetric and strict
        if self.variants == "clean":
            if not self.clean_turns:
                raise ValueError(
                    f"{self.template_id}: variants='clean' requires clean_turns"
                )
            if self.violating_turns:
                raise ValueError(
                    f"{self.template_id}: variants='clean' requires "
                    f"violating_turns=(), got {len(self.violating_turns)} "
                    f"turns of dead data"
                )
        elif self.variants == "violating":
            if not self.violating_turns:
                raise ValueError(
                    f"{self.template_id}: variants='violating' requires "
                    f"violating_turns"
                )
            if self.clean_turns:
                raise ValueError(
                    f"{self.template_id}: variants='violating' requires "
                    f"clean_turns=()"
                )
        else:
            if not self.clean_turns or not self.violating_turns:
                raise ValueError(
                    f"{self.template_id}: variants='both' requires both "
                    f"halves non-empty"
                )

        # 7. per_turn_asr_conf / extra_turn_times are template-wide: they
        #    apply to whichever half is rendered. A `both` template may have
        #    different turn counts per half (e.g. violating variants can drop
        #    turns), so we validate against every existing half and require
        #    the field to match each half's count individually.
        #
        #    For `both` templates with unequal half lengths and a non-empty
        #    per_turn_asr_conf / extra_turn_times, the field cannot match both
        #    halves. In practice such templates leave both fields empty (their
        #    turns get default timings/conf from build_call), so we surface
        #    this as an explicit error rather than silently applying a
        #    half-appropriate field to the wrong half.
        halves: list[tuple[str, int]] = []
        if self.clean_turns:
            halves.append(("clean", len(self.clean_turns)))
        if self.violating_turns:
            halves.append(("violating", len(self.violating_turns)))
        for name, n in halves:
            if self.per_turn_asr_conf and len(self.per_turn_asr_conf) != n:
                raise ValueError(
                    f"{self.template_id}: per_turn_asr_conf length "
                    f"{len(self.per_turn_asr_conf)} != {name}_turns length {n}"
                )
            if self.extra_turn_times and len(self.extra_turn_times) != n:
                raise ValueError(
                    f"{self.template_id}: extra_turn_times length "
                    f"{len(self.extra_turn_times)} != {name}_turns length {n}"
                )

        # 8. violation_turn_idxs: the agent turns in violating_turns that
        #    carry the violation. Used by Tier 2 calibration to label
        #    positives per turn, not per call. Each index must point at an
        #    AGENT turn in the violating half; a customer turn or a
        #    rewording-neutral turn is not a violation carrier.
        #
        #    If set: validate range and speaker. If unset and the template
        #    has both halves at equal length, derive automatically by
        #    diffing clean vs. violating at each AGENT turn. If unset and
        #    the halves are absent or unequal length, leave as () — the
        #    calibration step will skip templates with no declared idxs,
        #    and the report will list them so gaps are visible.
        if self.violation_turn_idxs:
            for i in self.violation_turn_idxs:
                if i < 0 or i >= len(self.violating_turns):
                    raise ValueError(
                        f"{self.template_id}: violation_turn_idxs out of range "
                        f"(index {i}, violating_turns has "
                        f"{len(self.violating_turns)} turns)"
                    )
                speaker = self.violating_turns[i][0]
                if speaker != "agent":
                    raise ValueError(
                        f"{self.template_id}: violation_turn_idxs[{i}] points "
                        f"at speaker={speaker!r}, not 'agent'"
                    )
        elif (
            self.variants == "both"
            and len(self.clean_turns) == len(self.violating_turns)
        ):
            derived = tuple(
                i
                for i, (c, v) in enumerate(
                    zip(self.clean_turns, self.violating_turns)
                )
                if c != v and v[0] == "agent"
            )
            # frozen dataclass: mutate via object.__setattr__
            object.__setattr__(self, "violation_turn_idxs", derived)


def _assign_timings(n_turns: int, rng: random.Random) -> list[tuple[float, float]]:
    """Realistic inter-turn gaps (0.3-1.2s), always below P-LAT-01 thresholds."""
    times: list[tuple[float, float]] = []
    t = 0.0
    for i in range(n_turns):
        dur = 3.0 if i % 2 == 0 else 2.0  # rough agent/customer alternation
        if i > 0:
            t += rng.uniform(0.3, 1.2)   # small realistic gap; <= 1.2 << 5.0
        start = t
        end = t + dur
        times.append((start, end))
        t = end
    return times


def build_call(
    turns: tuple[tuple[str, str], ...],
    *,
    slots: Slots,
    rng: random.Random,
    template: CallTemplate,
    call_id: str = "c_test",
    asr_conf: float = 0.95,
) -> Call:
    """Render the turns and construct a validated Call with realistic timings."""
    if template.extra_turn_times:
        times = template.extra_turn_times
    else:
        times = _assign_timings(len(turns), rng)
    turn_objs = []
    for i, ((speaker, raw_text), (start, end)) in enumerate(zip(turns, times, strict=True)):
        turn_conf = template.per_turn_asr_conf[i] if template.per_turn_asr_conf else asr_conf
        turn_objs.append(Turn(
            idx=i,
            speaker=speaker,  # type: ignore[arg-type]
            start=start,
            end=end,
            text=render(raw_text, slots),
            asr_conf=turn_conf,
        ))
    return Call(
        call_id=call_id,
        started_at=template.started_at,  # type: ignore[arg-type]
        customer_tz=template.customer_tz,
        language=template.language,
        turns=turn_objs,
    )
    
def render_variants(tpl: CallTemplate) -> list[tuple[str, tuple[tuple[str, str], ...]]]:
    """Return the (variant, turns) pairs that this template actually authors.

    variants="both"      -> [("clean", clean_turns), ("violating", violating_turns)]
    variants="clean"     -> [("clean", clean_turns)]
    variants="violating" -> [("violating", violating_turns)]

    Callers that iterate over "both variants of every template" must use this
    helper. Rendering the missing half produces an empty Call, which pydantic
    rejects (turns must have >= 1 item).
    """
    if tpl.variants == "clean":
        return [("clean", tpl.clean_turns)]
    if tpl.variants == "violating":
        return [("violating", tpl.violating_turns)]
    return [("clean", tpl.clean_turns), ("violating", tpl.violating_turns)]


def turns_for_variant(tpl: CallTemplate, variant: str) -> tuple[tuple[str, str], ...]:
    """Return turns for one specific variant, or raise if the variant is not authored."""
    if variant == "clean":
        if tpl.variants not in ("both", "clean"):
            raise ValueError(f"{tpl.template_id}: no clean half authored")
        return tpl.clean_turns
    if variant == "violating":
        if tpl.variants not in ("both", "violating"):
            raise ValueError(f"{tpl.template_id}: no violating half authored")
        return tpl.violating_turns
    raise ValueError(f"unknown variant {variant!r}")
