"""Call-flow state machine detectors.

Phase 2.2 replaces the placeholder bodies with real implementations. The
placeholders are registered so tier1/__init__.py imports cleanly and the
registry has real names for the policy's tier1: fields to reference.
"""

from __future__ import annotations

from typing import Any

from sentinel.findings import Finding
from sentinel.schema import Call
from sentinel.tier1.registry import detector


@detector("state_machine.greeting_includes_disclosure")
def greeting_includes_disclosure(call: Call, params: Any) -> list[Finding]:
    """Placeholder — replaced in Phase 2.2."""
    return []


@detector("state_machine.verify_before_disclose")
def verify_before_disclose(call: Call, params: Any) -> list[Finding]:
    """Placeholder — replaced in Phase 2.2."""
    return []


@detector("state_machine.disclose_terms_before_commit")
def disclose_terms_before_commit(call: Call, params: Any) -> list[Finding]:
    """Placeholder — replaced in Phase 2.2."""
    return []


@detector("state_machine.escalation_on_request_or_distress")
def escalation_on_request_or_distress(call: Call, params: Any) -> list[Finding]:
    """Placeholder — replaced in Phase 2.2."""
    return []


@detector("state_machine.closing_present")
def closing_present(call: Call, params: Any) -> list[Finding]:
    """Placeholder — replaced in Phase 2.2."""
    return []
