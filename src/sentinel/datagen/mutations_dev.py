"""Dev mutation tables: Tier 2 threshold-calibration set.

Dev is the set Tier 2 tunes on. Where golden and heldout mutations are
corruption tests (does the detector still catch it after noise?), dev
mutations are calibration tests (what score does a paraphrased violation get?).

Three tables, all disjoint from golden's and heldout's:
  - DEV_PARAPHRASE_MAP: word/phrase substitutions (meaning-preserving)
  - DEV_ASR_SUBSTITUTIONS: bidirectional homophone pairs, non-numeric
  - DEV_DISFLUENCY_PREFIXES: prefix set used only for dev calibration

Sources must appear in dev template text. Two tests enforce this:
  - test_dev_paraphrase_sources_appear_in_dev_turns
  - test_dev_asr_sources_appear_in_dev_turns
A table entry whose source never occurs is dead weight.

Heldout shares golden's disfluency prefixes (mutations.py's default). Dev
does not.

Dev is ALLOWED to reuse policy tier2_examples phrasing. That's the clear
zone; heldout's tier2_examples containment check does not apply to dev.
"""

from __future__ import annotations


DEV_PARAPHRASE_MAP: dict[str, str] = {
    # Account-detail vocabulary (golden: outstanding amount / unpaid amount;
    # heldout: amount payable / amount owed / dues / arrears)
    "balance due": "pending amount",
    "pending amount": "balance due",
    "settlement amount": "closing amount",
    "closing amount": "settlement amount",
    # Fee vocabulary (golden: processing fee / processing charge;
    # heldout: service charge / handling charge)
    "transaction fee": "administrative fee",
    "administrative fee": "transaction fee",
    "all-in cost": "total cost",
    "total cost": "all-in cost",
    # Verification vocabulary (golden: date of birth / DOB;
    # heldout: birth date / month and year of birth)
    "year of birth": "birth year",
    "birth year": "year of birth",
    # Escalation vocabulary (golden: speak to a person / talk to a human;
    # heldout: live representative / supervisor callback)
    "account specialist": "human colleague",
    "human colleague": "account specialist",
    "manager on duty": "supervisor on shift",
    # Reverse direction dropped: "supervisor on shift" does not appear in
    # any dev turn, so it would be dead weight (test_dev_paraphrase_sources_
    # appear_in_dev_turns). The mutation family applies one direction; the
    # calibration set only needs the source→target map.
}


DEV_ASR_SUBSTITUTIONS: dict[str, str] = {
    # Non-numeric homophone pairs, bidirectional. Golden's and heldout's
    # tables are disjoint from these. Only pairs where at least one side
    # appears as a whole word in some dev turn; each pair is tested by
    # test_dev_asr_pairs_have_at_least_one_side_in_dev_turns. Pairs that
    # would be dead weight (neither side in dev text) are omitted — see
    # AI_LOG 034.
    "by": "buy",
    "buy": "by",
    "see": "sea",
    "sea": "see",
}


DEV_DISFLUENCY_PREFIXES: tuple[str, ...] = ("Right, ", "Okay, so ", "Hmm, ")
