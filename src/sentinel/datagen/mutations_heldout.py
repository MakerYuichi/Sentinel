"""Held-out mutation tables.

Golden's mutation tables live in `mutations.py`. This module holds the
held-out equivalents. The two must be disjoint — no shared (source,
replacement) pair — because otherwise applying golden's mutation families to
heldout templates is not a generalisation test, it's a lookup.

Additionally, neither table may draw from `policy.yaml`'s `tier2_examples`,
which is Tier 2's reference bank. The leakage test enforces both.

Held-out mutation scope:
  - HELDOUT_PARAPHRASE_MAP: different source→target pairs than golden's.
  - HELDOUT_ASR_SUBSTITUTIONS: different homophone pairs than golden's.
  - Same semantic rules apply: every substitution is meaning-preserving
    (see AI_LOG 029, Entry 031 for the reasoning).
"""

from __future__ import annotations


HELDOUT_PARAPHRASE_MAP: dict[str, str] = {
    # Account-detail vocabulary (golden uses "outstanding amount" / "amount
    # outstanding" / "unpaid amount" — heldout uses "balance due" /
    # "amount payable" and a different source than golden)
    "amount payable": "amount owed",
    "amount owed": "amount payable",
    "dues": "arrears",
    "arrears": "dues",
    # Fee vocabulary (golden uses "processing fee" / "processing charge" —
    # heldout uses "service charge" as the target)
    "service charge": "handling charge",
    "handling charge": "service charge",
    "interest rate": "rate of interest",
    "rate of interest": "interest rate",
    # Verification vocabulary (golden uses "date of birth" / "DOB" — heldout
    # uses "birth date" and "month and year of birth")
    "birth date": "month and year of birth",
    "month and year of birth": "birth date",
    "confirm your identity": "verify who you are",
    "verify who you are": "confirm your identity",
    # Escalation vocabulary (golden uses "speak to a person" / "talk to a
    # human" — heldout uses "live representative" / "supervisor callback")
    "live representative": "supervisor callback",
    "supervisor callback": "live representative",
    "real person": "human agent",
    "human agent": "real person",
}


HELDOUT_ASR_SUBSTITUTIONS: dict[str, str] = {
    # Golden uses: no/know, our/hour, to/two, there/their, were/where.
    # Heldout uses a disjoint set of homophone pairs.
    "right": "write",
    "write": "right",
    "due": "do",
    "do": "due",
    "hear": "here",
    "here": "hear",
    "wait": "weight",
    "weight": "wait",
    "whole": "hole",
    "hole": "whole",
}
