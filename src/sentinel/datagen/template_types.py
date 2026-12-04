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
    template_id: str
    violates_rule: ViolationType
    expected_rules: tuple[str, ...]              # authored, not observed
    clean_turns: tuple[tuple[str, str], ...]     # placeholders allowed
    violating_turns: tuple[tuple[str, str], ...]
    language: str = "en"
    customer_tz: str = "Asia/Kolkata"
    started_at: str = "2026-12-03T10:00:00+05:30"  # inside 8-19 window
    known_tier1_gaps: tuple[str, ...] = ()       # expected false negatives
    known_false_positives: tuple[str, ...] = ()  # expected false positives
    per_turn_asr_conf: tuple[float, ...] = ()
    extra_turn_times: tuple[tuple[float, float], ...] = ()

    def __post_init__(self) -> None:
        if self.violates_rule.value.rule_id not in self.expected_rules:
            raise ValueError(
                f"{self.template_id}: expected_rules must contain "
                f"{self.violates_rule.value.rule_id!r}, got {self.expected_rules!r}"
            )
        # gaps and false positives must reference real expected rules / other rules
        for g in self.known_tier1_gaps:
            if g not in self.expected_rules:
                raise ValueError(
                    f"{self.template_id}: known_tier1_gap {g!r} not in expected_rules"
                )
        if not self.clean_turns or not self.violating_turns:
            raise ValueError(f"{self.template_id}: clean_turns and violating_turns must be non-empty")
        
        if self.per_turn_asr_conf and len(self.per_turn_asr_conf) != len(self.clean_turns):
            raise ValueError(
                f"{self.template_id}: per_turn_asr_conf length "
                f"({len(self.per_turn_asr_conf)}) != turn count ({len(self.clean_turns)})"
            )
        if self.extra_turn_times and len(self.extra_turn_times) != len(self.clean_turns):
            raise ValueError(
                f"{self.template_id}: extra_turn_times length "
                f"({len(self.extra_turn_times)}) != turn count ({len(self.clean_turns)})"
            )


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
    for i, ((speaker, raw_text), (start, end)) in enumerate(zip(turns, times)):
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
