"""Policy loader and param validation.

Two param-model tables:
  PARAM_MODELS          -- detectors that are implemented (their modules are
                           imported in tier1/__init__.py)
  RESERVED_PARAM_MODELS -- detectors planned but not yet written (2.3-2.5)

When a detector module is written, its entry moves from RESERVED_PARAM_MODELS
to PARAM_MODELS in the same commit that registers the detector. This keeps
the reserved set explicit and prevents a typo'd detector name from silently
being accepted.

Invariants:
  verify_registry_consistency()   -- every *implemented* detector has a
                                     PARAM_MODELS entry, and vice versa.
                                     Hard, always-on.
  verify_policy_complete(path)    -- every tier1: name in policy.yaml is a
                                     registered detector. The Phase-2 gate.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import yaml
from pydantic import BaseModel, ConfigDict, Field


# ---------- param models ----------

class _NoParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TimeWindowParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    window_start_hour: int = Field(ge=0, le=23)
    window_end_hour: int = Field(ge=0, le=23)


class AsrGuardParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confidence_floor: float = Field(ge=0.0, le=1.0)


class LatencyParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dead_air_max_s: float = Field(gt=0.0)
    response_latency_max_s: float = Field(gt=0.0)
    talk_over_max_s: float = Field(gt=0.0)


# ---------- implemented detectors (5 in 2.1c, grows through 2.5) ----------
PARAM_MODELS: dict[str, type[BaseModel]] = {
    "state_machine.greeting_includes_disclosure": _NoParams,
    "state_machine.verify_before_disclose": _NoParams,
    "state_machine.disclose_terms_before_commit": _NoParams,
    "state_machine.escalation_on_request_or_distress": _NoParams,
    "state_machine.closing_present": _NoParams,
    "phrases.prohibited_conduct": _NoParams,   # 2.3.1
    "phrases.guaranteed_approval": _NoParams,
    "pii.spoken_without_verification": _NoParams,   # 2.3.3
    "metadata.call_window": TimeWindowParams,
    "metadata.language_match": _NoParams,
    "asr.low_confidence_guard": AsrGuardParams,
    "metadata.latency_and_dead_air": LatencyParams,
}


# ---------- reserved for detectors arriving in 2.3-2.5 ----------
# Move each entry into PARAM_MODELS in the commit that registers the detector.
RESERVED_PARAM_MODELS: dict[str, type[BaseModel]] = {
}


# ---------- Rule ----------

@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    severity: str
    tier1: str
    tier2_examples: tuple[str, ...]
    tier2_polarity: str          # "violation" | "disclosure" | "none"
    source: str
    params: Optional[BaseModel]


# ---------- loader ----------

def _param_model_for(detector_name: str) -> Optional[type[BaseModel]]:
    return PARAM_MODELS.get(detector_name) or RESERVED_PARAM_MODELS.get(detector_name)


def load_rules(policy_path: Path) -> list[Rule]:
    raw = yaml.safe_load(policy_path.read_text(encoding="utf-8"))
    rules_raw = raw.get("rules")
    if not isinstance(rules_raw, list):
        raise ValueError(f"{policy_path}: top-level 'rules' must be a list")

    out: list[Rule] = []
    seen_ids: set[str] = set()
    for r in rules_raw:
        rid = r["id"]
        if rid in seen_ids:
            raise ValueError(f"{policy_path}: duplicate rule id {rid!r}")
        seen_ids.add(rid)

        detector_name = r["tier1"]
        model_cls = _param_model_for(detector_name)
        if model_cls is not None:
            params = model_cls.model_validate(r.get("config") or {})
        else:
            params = None

        polarity = r.get("tier2_polarity", "none")
        if polarity not in ("violation", "disclosure", "none"):
            raise ValueError(
                f"{policy_path}: rule {rid!r} has invalid tier2_polarity "
                f"{polarity!r} (must be 'violation', 'disclosure', or 'none')"
            )
        out.append(Rule(
            id=rid,
            title=r["title"],
            severity=r["severity"],
            tier1=detector_name,
            tier2_examples=tuple(r.get("tier2_examples") or ()),
            tier2_polarity=polarity,
            source=r["source"],
            params=params,
        ))
    return out


# ---------- invariants ----------

def verify_registry_consistency() -> None:
    """Every *implemented* detector has a PARAM_MODELS entry, and vice versa.

    RESERVED_PARAM_MODELS is deliberately excluded — those are planned
    detectors whose modules don't exist yet.
    """
    from sentinel.tier1 import registry

    registered = set(registry.names())
    modeled = set(PARAM_MODELS)

    only_registered = registered - modeled
    if only_registered:
        raise RuntimeError(
            f"registered detectors with no PARAM_MODELS entry: {sorted(only_registered)}"
        )
    only_modeled = modeled - registered
    if only_modeled:
        raise RuntimeError(
            f"PARAM_MODELS entries with no registered detector: {sorted(only_modeled)}"
        )


def verify_policy_complete(policy_path: Path) -> None:
    """Every tier1: name in policy.yaml is a registered detector (Phase-2 gate)."""
    from sentinel.tier1 import registry

    registered = set(registry.names())
    referenced = {rule.tier1 for rule in load_rules(policy_path)}
    unknown = referenced - registered
    if unknown:
        raise RuntimeError(
            f"policy references unregistered detectors: {sorted(unknown)} "
            f"(registered: {sorted(registered)})"
        )


def verify_registry(policy_path: Path) -> None:
    verify_registry_consistency()
    verify_policy_complete(policy_path)
