"""Test builders.

make_call() builds a valid Call with sensible defaults. 2.2-2.5 tests call
it, override what they care about, and assert on Findings.

Conventions:
  - pass `turns=` as a list of dicts; only the keys you care about need to be set
  - `start` / `end` are auto-offset if omitted (each turn follows the previous)
  - text defaults to "" — tests that don't examine text can omit it
  - `asr_conf` defaults to 0.95 (well above any confidence floor)
"""

from __future__ import annotations

from typing import Any

from sentinel.schema import Call, Turn


def make_turn(
    idx: int,
    *,
    speaker: str = "agent",
    start: float = 0.0,
    end: float | None = None,
    text: str = "",
    asr_conf: float = 0.95,
) -> dict[str, Any]:
    if end is None:
        end = start + 1.0
    return {
        "idx": idx,
        "speaker": speaker,
        "start": start,
        "end": end,
        "text": text,
        "asr_conf": asr_conf,
    }


def make_call(
    *,
    call_id: str = "c_test",
    started_at: str = "2026-12-03T10:00:00+05:30",
    customer_tz: str = "Asia/Kolkata",
    language: str = "hi-en",
    turns: list[dict[str, Any]] | None = None,
    **overrides: Any,
) -> Call:
    """Build a validated Call. Every field has a default; override what you test."""
    if turns is None:
        turns = [make_turn(0, speaker="agent", text="hello")]
    payload = {
        "call_id": call_id,
        "started_at": started_at,
        "customer_tz": customer_tz,
        "language": language,
        "turns": turns,
    }
    payload.update(overrides)
    return Call.model_validate(payload)


def make_agent_customer_dialog(
    *,
    agent_lines: list[str],
    customer_lines: list[str] | None = None,
    asr_conf: float = 0.95,
) -> list[dict[str, Any]]:
    """Alternating agent/customer turns. Useful for state-machine tests.

    If `customer_lines` is None, no customer turns are inserted — the dialog is
    pure agent speech, which is the minimal case for greeting/verification
    checks."""
    turns: list[dict[str, Any]] = []
    idx = 0
    t = 0.0
    n = max(len(agent_lines), len(customer_lines or []))
    for i in range(n):
        if i < len(agent_lines):
            turns.append(make_turn(idx, speaker="agent", start=t, end=t + 2.0,
                                   text=agent_lines[i], asr_conf=asr_conf))
            idx += 1
            t += 2.0
        if customer_lines and i < len(customer_lines):
            turns.append(make_turn(idx, speaker="customer", start=t, end=t + 1.5,
                                   text=customer_lines[i], asr_conf=asr_conf))
            idx += 1
            t += 1.5
    return turns
