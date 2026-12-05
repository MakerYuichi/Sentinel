"""Authoring scaffold for the handwritten set.

Reads a plain-text draft (A:/C: turns, optional [gap=N] and [asr=N] tags),
emits the envelope JSON. NOT a replacement for writing the calls — it just
saves the JSON-formatting error class.

Usage:
    ./dev.sh python -m bench.scaffold_handwritten data/handwritten/_drafts/hw_critical_vio_01.txt

The draft file format:

    === <call_id> ===
    started: <ISO datetime with offset>
    tz: <customer_tz>
    lang: <language>
    expected: <rule id>  |  comma-separated for multi-rule
    tests: <rule id or empty>
    clause: <policy clause citation>
    rationale: <one-line rationale>
    labeled_by: <author name>

    A: <agent turn text>
    C: <customer turn text>
    [gap=2.0]  # optional: extend the gap before the NEXT turn
    A: <agent turn text>
    [asr=0.3]  # optional: set asr_conf for the NEXT turn
    C: <customer turn text>

Writes data/handwritten/<call_id>.json.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


_DEFAULT_AGENT_DURATION = 3.0
_DEFAULT_CUSTOMER_DURATION = 2.0
_DEFAULT_GAP = 0.5
_DEFAULT_ASR = 0.95


def parse_draft(text: str) -> dict:
    """Parse a draft file into an envelope. Returns the envelope as a dict."""
    lines = [ln.rstrip() for ln in text.splitlines() if ln.strip()]
    if not lines[0].startswith("===") or not lines[0].endswith("==="):
        raise ValueError("first line must be '=== <call_id> ==='")
    call_id = lines[0].strip("= ").strip()
    header: dict[str, str] = {"call_id": call_id}
    idx = 1
    while idx < len(lines) and ":" in lines[idx] and not lines[idx].startswith(("A:", "C:")):
        k, _, v = lines[idx].partition(":")
        header[k.strip().lower()] = v.strip()
        idx += 1

    turns_raw: list[dict] = []
    pending_gap: float | None = None
    pending_asr: float | None = None
    cursor = 0.0
    for line in lines[idx:]:
        if line.startswith("[gap="):
            pending_gap = float(line[len("[gap="):-1])
            continue
        if line.startswith("[asr="):
            pending_asr = float(line[len("[asr="):-1])
            continue
        if not (line.startswith("A:") or line.startswith("C:")):
            raise ValueError(f"unexpected line: {line!r}")
        speaker = "agent" if line.startswith("A:") else "customer"
        text = line[2:].strip()
        duration = _DEFAULT_AGENT_DURATION if speaker == "agent" else _DEFAULT_CUSTOMER_DURATION
        start = cursor + (pending_gap if pending_gap is not None else (0.0 if not turns_raw else _DEFAULT_GAP))
        end = start + duration
        asr = pending_asr if pending_asr is not None else _DEFAULT_ASR
        turns_raw.append({
            "idx": len(turns_raw),
            "speaker": speaker,
            "start": round(start, 2),
            "end": round(end, 2),
            "text": text,
            "asr_conf": round(asr, 2),
        })
        cursor = end
        pending_gap = None
        pending_asr = None

    expected_raw = header.get("expected", "")
    expected = [r.strip() for r in expected_raw.split(",") if r.strip()]
    tests_rule = header.get("tests", "").strip() or None

    return {
        "label": {
            "expected_rules": expected,
            "tests_rule": tests_rule,
            "rule_clause": header["clause"],
            "rationale": header["rationale"],
            "labeled_by": header["labeled_by"],
        },
        "call": {
            "call_id": call_id,
            "started_at": header["started"],
            "customer_tz": header["tz"],
            "language": header["lang"],
            "turns": turns_raw,
        },
    }


def main() -> None:
    p = argparse.ArgumentParser(prog="scaffold_handwritten")
    p.add_argument("draft", type=Path)
    p.add_argument("--out-dir", type=Path,
                   default=Path("data/handwritten"))
    args = p.parse_args()

    text = args.draft.read_text(encoding="utf-8")
    envelope = parse_draft(text)
    out = args.out_dir / f"{envelope['call']['call_id']}.json"
    out.write_text(json.dumps(envelope, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
