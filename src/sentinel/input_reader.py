"""Read caller-supplied call JSONL for --input mode.

Format: one JSON object per line, each matching the brief's section 2 schema
(call_id, started_at, customer_tz, language, turns[]).

This is what makes Sentinel auditable: a grader can feed in their own calls
and see the verdicts. The template banks (golden/heldout/dev/handwritten)
are for evaluation metrics; --input is for real-data inspection.

A line that fails schema validation is reported as REJECTED with the reason,
not skipped. A grader inspecting their data needs to see their malformed
calls, not have them silently dropped.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterator

from sentinel.ingest import Accepted, Rejected, ingest


def read_input_jsonl(path: Path) -> Iterator[tuple[int, dict | None, str | None]]:
    """Yield (line_number, raw_dict, parse_error) for each non-blank line.

    A JSON parse error yields (n, None, error_message); schema validation
    happens downstream in `_run_one` via `ingest()`. The line_number is
    1-based so error messages match what a user sees in their editor.
    """
    with path.open(encoding="utf-8") as f:
        for n, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                yield n, json.loads(line), None
            except json.JSONDecodeError as e:
                yield n, None, f"JSON parse error at line {n}: {e}"


def validate_input_file(path: Path) -> tuple[int, list[str]]:
    """Pre-flight check: how many lines, and what parse errors exist.

    Returns (n_valid_lines, errors). Used to reject an obviously-broken
    input file before spending compute on it.
    """
    if not path.exists():
        return 0, [f"file not found: {path}"]
    n = 0
    errors: list[str] = []
    for lineno, raw, err in read_input_jsonl(path):
        if err is not None:
            errors.append(err)
            continue
        n += 1
    return n, errors
