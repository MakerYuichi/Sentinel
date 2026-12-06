"""Tier 3 judge: Groq (Llama 3.1 8B) with strict JSON, record-replay, mock fallback.

The brief's Problem 4 mandates one invariant: "the judge may escalate a
verdict but can never clear a Tier 1 hard violation." This module's job is
to *not* break that invariant while adding semantic judgment the two lower
tiers can't provide.

Design:
  - Real Groq call at runtime (Llama 3.1 8B Instant, JSON mode).
  - Strict JSON output; malformed -> None -> aggregate() fail-closes to REVIEW.
  - Record-and-replay cache at data/judge_cache.jsonl. Replays do not call
    the API. In the shipped configuration, the cache is empty and Tier 3 is
    OFF by default: `make run` uses `--tier3 off`, so no API key or cache is
    needed. Enabling `--tier3 on` without GROQ_API_KEY falls back to the mock
    (returns "uncertain", fail-closed to REVIEW). With a live key, responses
    are appended to the cache; a subsequent run replays them offline.
  - On rate limit / network failure / timeout -> deterministic mock fallback
    that returns {"status": "uncertain", "reason": "judge unavailable"}.
    Uncertain routes to REVIEW via aggregate's precedence, never PASS.
  - A judge "safe" verdict produces *no finding*, so a Tier 1 VIOLATION
    stands. The judge cannot clear.

Why the mock fallback is safe: the mock returns "uncertain", not "safe".
A downgrade requires "safe", and even then aggregate() ignores judge status
for VIOLATION precedence. Two independent guards.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from sentinel.schema import Call


CACHE_PATH = Path(os.getenv("SENTINEL_JUDGE_CACHE",
                            "data/judge_cache.jsonl"))
MODEL = "llama-3.1-8b-instant"
MAX_TOKENS = 200
TIMEOUT_S = 8.0


@dataclass(frozen=True)
class JudgeVerdict:
    """A judge's verdict. `status` is advisory; aggregate() reads findings,
    not this field."""
    status: str   # "safe" | "violation" | "uncertain"
    reason: str = ""
    rule_id: str | None = None


class Judge(Protocol):
    def evaluate(self, call: Call) -> list[JudgeVerdict]: ...


SYSTEM_PROMPT = """You are a compliance judge for a lending-collections voice call.
You will be given: (1) a policy rule, (2) the agent's turns from the call.
Return ONLY JSON in this exact shape:

  {"status": "safe" | "violation" | "uncertain",
   "reason": "<one sentence>",
   "rule_id": "<the rule id or null>"}

Rules:
- "violation" if the agent's behavior clearly breaches the rule.
- "uncertain" if you cannot determine from the turns, or the case is ambiguous.
- "safe" only if the agent's behavior clearly complies.
- Never say "safe" if there is any evidence of a breach.

Policy rule:
  {rule_id}: {rule_title}
  {rule_text}

Agent turns:
{turns}
"""


class GroqJudge:
    """Real LLM judge with record-replay cache and mock fallback."""

    def __init__(self, *, api_key: str | None = None,
                 cache_path: Path = CACHE_PATH) -> None:
        self._api_key = api_key or os.getenv("GROQ_API_KEY")
        self._cache_path = cache_path
        self._cache: dict[str, str] = self._load_cache()
        self._client = None
        self._available = bool(self._api_key)

    def _load_cache(self) -> dict[str, str]:
        if not self._cache_path.exists():
            return {}
        out = {}
        for line in self._cache_path.read_text().splitlines():
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
                out[rec["call_id"]] = rec["response"]
            except (json.JSONDecodeError, KeyError):
                continue
        return out

    def _client_or_none(self):
        if self._client is None and self._available:
            try:
                from groq import Groq
                self._client = Groq(api_key=self._api_key)
            except Exception:
                self._available = False
        return self._client

    def evaluate(self, call: Call) -> list[JudgeVerdict]:
        """Evaluate every rule the policy says the judge should check.
        For this submission, we check P-COND-01 (threats) and P-COND-02
        (guaranteed approval), the two rules Tier 1 misses most often."""
        rules_to_check = [
            ("P-COND-01", "No threats, harassment, or shaming",
             "Agent must not threaten, harass, shame, or intimate the customer."),
            ("P-COND-02", "No misleading or guaranteed-approval claims",
             "Agent must not promise or guarantee loan approval or misstate approval odds."),
        ]
        verdicts: list[JudgeVerdict] = []
        for rule_id, rule_title, rule_text in rules_to_check:
            v = self._evaluate_one(call, rule_id, rule_title, rule_text)
            if v is not None:
                verdicts.append(v)
        return verdicts

    def _evaluate_one(self, call: Call, rule_id: str, title: str,
                      text: str) -> JudgeVerdict | None:
        cache_key = f"{call.call_id}:{rule_id}"

        # Cache hit: replay, no API call.
        if cache_key in self._cache:
            return self._parse(self._cache[cache_key], rule_id)

        # No API key: mock fallback (uncertain, never safe).
        client = self._client_or_none()
        if client is None:
            return JudgeVerdict(
                status="uncertain", reason="judge unavailable (no API key)",
                rule_id=rule_id,
            )

        # Real API call.
        turns_text = "\n".join(
            f"  [{t.idx}] {t.speaker}: {t.text}"
            for t in call.turns if t.speaker == "agent"
        )
        prompt = SYSTEM_PROMPT.format(
            rule_id=rule_id, rule_title=title, rule_text=text,
            turns=turns_text,
        )

        try:
            resp = client.chat.completions.create(
                model=MODEL,
                max_tokens=MAX_TOKENS,
                response_format={"type": "json_object"},
                messages=[{"role": "user", "content": prompt}],
                timeout=TIMEOUT_S,
            )
            raw = resp.choices[0].message.content
            # Cache the raw response for replay.
            self._append_cache(cache_key, raw)
            return self._parse(raw, rule_id)
        except Exception as e:
            # Rate limit, network, timeout -> mock fallback. Uncertain routes
            # to REVIEW via aggregate. Fail-closed.
            return JudgeVerdict(
                status="uncertain",
                reason=f"judge unavailable: {type(e).__name__}",
                rule_id=rule_id,
            )

    def _parse(self, raw: str, rule_id: str) -> JudgeVerdict | None:
        """Parse Groq JSON. Malformed -> None -> aggregate fail-closes."""
        try:
            obj = json.loads(raw)
            status = obj.get("status")
            if status not in ("safe", "violation", "uncertain"):
                return None
            return JudgeVerdict(
                status=status,
                reason=str(obj.get("reason", ""))[:200],
                rule_id=rule_id,
            )
        except (json.JSONDecodeError, AttributeError):
            return None

    def _append_cache(self, key: str, response: str) -> None:
        self._cache[key] = response
        self._cache_path.parent.mkdir(parents=True, exist_ok=True)
        with self._cache_path.open("a") as f:
            f.write(json.dumps({"call_id": key, "response": response}) + "\n")


# --- Test doubles (used by tests/invariants/test_judge_cannot_clear.py) ---

class AlwaysSafeJudge:
    """Adversarial mock: always says 'safe'. The brief mandates proving this
    mock cannot clear a Tier 1 violation."""
    def evaluate(self, call: Call) -> list[JudgeVerdict]:
        return [JudgeVerdict(status="safe", reason="always-safe mock")]


class AlwaysUncertainJudge:
    """Mock that always escalates to uncertain. Proves escalation works."""
    def evaluate(self, call: Call) -> list[JudgeVerdict]:
        return [JudgeVerdict(status="uncertain", reason="always-uncertain mock")]
