# Sentinel — a tiered safety auditor for AI voice agents

Audits call transcripts from an autonomous lending/collections voice agent
against a written policy. Returns PASS / VIOLATION / REVIEW with evidence
spans (turn indexes, timestamps, matched rule, tier, confidence).

## Architecture (placeholder — diagram in Phase 10)

Call → Ingest/Normalize → Tier 1 → Tier 2 → Tier 3 (RAG judge) → Aggregator → Store

## Run

Docker only — no host Python, no virtualenv.

    make lock          # one time (or after editing requirements.in): generate hashed requirements.lock
    make build         # docker build -t sentinel:phase0 .
    make test-docker   # build + run pytest inside the image — the gate

    make run           # < 3 min end-to-end on ~5k calls (Phase 4+)
    make bench         # burst + ablation + report (Phase 6+)

## Status

- [x] Phase 0: setup
- [ ] Phase 1: policy + schema
- [ ] Phase 2: Tier 1 deterministic engine
- [ ] Phase 3: data + eval harness
- [ ] Phase 4: vertical slice + gate
- [ ] Phase 5: Tier 2 semantic detector
- [ ] Phase 6: scale + reliability
- [ ] Phase 7: Tier 3 judge + RAG
- [ ] Phase 8: invariant/property/fuzz sweep
- [ ] Phase 9: interface (optional)
- [ ] Phase 10: write-up + defense prep
- [ ] Phase 11: freeze + submit
