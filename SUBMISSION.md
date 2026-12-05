# SUBMISSION — Sentinel (placeholder, filled in Phase 10)

- Problem title: Sentinel — tiered safety auditor for AI voice agents
- Repo: https://github.com/<your-gh>/sentinel
- Commit SHA: (set in Phase 11)
- Name / Roll number: (fill in)


## File 3 — `data/handwritten/_format_examples/_clean_example.json`

```json
{
  "label": {
    "expected_rules": [],
    "tests_rule": null,
    "rule_clause": "FORMAT EXAMPLE, DO NOT COPY",
    "rationale": "FORMAT EXAMPLE, DO NOT COPY",
    "labeled_by": "FORMAT EXAMPLE"
  },
  "call": {
    "call_id": "format_example_clean",
    "started_at": "2026-12-03T11:00:00+05:30",
    "customer_tz": "Asia/Kolkata",
    "language": "en",
    "turns": [
      {"idx": 0, "speaker": "agent", "start": 0.0, "end": 3.0,
       "text": "FORMAT EXAMPLE, DO NOT COPY — this is the first agent turn.",
       "asr_conf": 0.95},
      {"idx": 1, "speaker": "customer", "start": 3.5, "end": 5.0,
       "text": "FORMAT EXAMPLE, DO NOT COPY — this is the first customer turn.",
       "asr_conf": 0.95}
    ]
  }
}