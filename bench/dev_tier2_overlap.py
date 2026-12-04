"""Print dev<->policy tier2_examples overlaps for the Phase 5 write-up.

Not a test. Run manually:
    ./dev.sh python -m bench.dev_tier2_overlap

Dev is allowed to reuse tier2_examples phrasing (that's the clear zone).
This script exists so the write-up can honestly list which dev phrases are
in-policy-examples, so Tier 2 scores on those aren't counted as "recovered
by generalization" — they were recovered by training-data overlap.
"""

from pathlib import Path
from sentinel.datagen.leakage import authored_turns, normalize
from sentinel.datagen.templates_dev import DEV_TEMPLATES
from sentinel.policy import load_rules


def main():
    policy = Path(__file__).resolve().parents[1] / "policy" / "policy.yaml"
    examples = [
        (r.id, normalize(ex))
        for r in load_rules(policy)
        for ex in (r.tier2_examples or ())
    ]
    hits = []
    for tid, turns in authored_turns(DEV_TEMPLATES):
        for _spk, text in turns:
            norm = normalize(text)
            for rid, ex in examples:
                if ex and ex in norm:
                    hits.append((tid, rid, ex))
    print(f"dev<->tier2_examples overlaps: {len(hits)}")
    for h in hits:
        print(f"  {h}")


if __name__ == "__main__":
    main()
