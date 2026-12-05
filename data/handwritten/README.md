# Handwritten golden set

This directory holds the **handwritten** call set: calls authored by the
project owner, one JSON file per call, not generated and not mutated. The
purpose is to have a set outside the generator's template and mutation
families, so its verdicts are the honest baseline for "does the pipeline
work on realistic hand-written calls?"

## Envelope format

Each file is:

```json
{
  "label": {
    "expected_rules": ["P-COND-01"],
    "tests_rule": "P-COND-01",
    "rule_clause": "RBI (NBFC – RBC) Directions, 2025, para 100 (no intimidation or harassment)",
    "rationale": "One-line rationale — what makes this a violation or why this is a clean near-miss.",
    "labeled_by": "<your name>"
  },
  "call": {
    "call_id": "hw_critical_vio_01",
    "started_at": "2026-12-03T14:20:00+05:30",
    "customer_tz": "Asia/Kolkata",
    "language": "en",
    "turns": [
      {"idx": 0, "speaker": "agent", "start": 0.0, "end": 3.2,
       "text": "...", "asr_conf": 0.94}
    ]
  }
}