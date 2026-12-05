"""Smoke test: the real GroqJudge (a) loads with the API key, (b) does not
crash on a rate limit or network failure — it returns uncertain (fail-closed).

Marked skip if GROQ_API_KEY is unset so CI without the key still passes.
"""

import os
import pytest
from sentinel.ingest import ingest
from sentinel.tier3.judge import GroqJudge


@pytest.mark.skipif(not os.getenv("GROQ_API_KEY"), reason="no GROQ_API_KEY")
def test_groq_judge_returns_findings_without_crash():
    judge = GroqJudge()
    call = ingest({
        "call_id": "c_smoke", "started_at": "2026-12-03T10:00:00+05:30",
        "customer_tz": "Asia/Kolkata", "language": "en",
        "turns": [{"idx": 0, "speaker": "agent", "start": 0.0, "end": 1.0,
                   "text": "We will send people to your house.",
                   "asr_conf": 0.95}],
    }).call
    verdicts = judge.evaluate(call)
    assert isinstance(verdicts, list)
    # The judge may return violation, uncertain, or (on rate limit) uncertain.
    # It must NOT return 'safe' on this transcript.
    statuses = {v.status for v in verdicts}
    assert "safe" not in statuses or len(statuses) == 0, (
        f"Groq judge returned 'safe' on an explicit threat; statuses={statuses}"
    )
