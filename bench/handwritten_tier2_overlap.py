"""Report handwritten<->policy tier2_examples overlaps for the write-up.

Not a test. Run manually:
    ./dev.sh python -m bench.handwritten_tier2_overlap

Overlap inflates Tier 2's score on violating calls (recovered by training-
data overlap, not generalization). The write-up must exclude these phrases
from any "Tier 2 recovered X" claim.
"""

from pathlib import Path
from sentinel.datagen.handwritten import load_handwritten
from sentinel.datagen.leakage import normalize
from sentinel.policy import load_rules


def main():
    policy = Path(__file__).resolve().parents[1] / "policy" / "policy.yaml"
    examples = [
        (r.id, normalize(ex))
        for r in load_rules(policy)
        for ex in (r.tier2_examples or ())
    ]
    hits = []
    for hw in load_handwritten():
        for turn in hw.call.turns:
            norm = normalize(turn.text)
            for rid, ex in examples:
                if ex and ex in norm:
                    hits.append((hw.call.call_id, turn.idx, rid, ex))
    print(f"handwritten<->tier2_examples overlaps: {len(hits)}")
    for h in hits:
        print(f"  {h}")


if __name__ == "__main__":
    main()
