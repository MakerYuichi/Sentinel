"""Ingest: validate + normalize + hash. Never calls detectors.

Returns Accepted(call, content_hash, dedupe_key) for well-formed input, or
Rejected(call_id, content_hash, reason, findings) for malformed input. The
pipeline maps Rejected -> REVIEW with rule_id=SYS-MALFORMED.

Idempotency semantics
---------------------
- dedupe key is call_id (not content_hash): a replayed message with the same
  call_id must not be processed twice.
- content_hash detects same-call_id / different-content conflicts: the store
  compares the hash of an incoming Accepted against the stored hash for that
  call_id; mismatch -> REVIEW.
- content_hash is computed over the validated, unnormalized Call, with a
  version prefix. Changing a normalization rule does NOT invalidate hashes.
- For Rejected, content_hash is sha256 of the raw bytes of the input, so
  duplicate malformed input is still deduped.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Union

from pydantic import ValidationError

from .findings import Evidence, Finding
from .pii_mask import mask_and_truncate
from .schema import Call

HASH_VERSION = "v1"


@dataclass(frozen=True)
class Accepted:
    call: Call
    content_hash: str
    dedupe_key: str  # == call.call_id


@dataclass(frozen=True)
class Rejected:
    call_id: str | None
    content_hash: str
    reason: str
    findings: tuple[Finding, ...] = ()


IngestResult = Union[Accepted, Rejected]


def _canonical_json(payload: Any) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def content_hash_of_call(call: Call) -> str:
    """Stable hash of the validated, unnormalized call.

    Volatile fields are excluded by construction: Call has no `ingested_at`,
    no `hash`, no timestamps that vary. started_at is caller-supplied and
    therefore part of identity — a call replayed with a different started_at
    is a different call (or a data-quality problem the store flags)."""
    payload = call.model_dump(mode="json")
    payload.pop("ingested_at", None)  # defensive: Call has no such field today
    digest = hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()
    return f"{HASH_VERSION}:{digest}"


def content_hash_of_raw(raw: dict[str, Any] | str | bytes) -> str:
    """Stable hash for malformed input. Uses raw bytes so two structurally
    different invalid payloads do not collide."""
    if isinstance(raw, (dict, list)):
        body = _canonical_json(raw).encode("utf-8")
    elif isinstance(raw, str):
        body = raw.encode("utf-8")
    elif isinstance(raw, bytes):
        body = raw
    else:
        body = repr(raw).encode("utf-8")
    return f"{HASH_VERSION}:sha256:{hashlib.sha256(body).hexdigest()}"


def _malformed(raw: Any, reason: str, call_id: str | None = None) -> Rejected:
    return Rejected(
        call_id=call_id,
        content_hash=content_hash_of_raw(raw),
        reason=reason,
        findings=(
            Finding(
                rule_id="SYS-MALFORMED",
                tier="system",
                status="violation",
                evidence=(),
                confidence=1.0,
                reason=f"malformed input: {reason}",
            ),
        ),
    )


def ingest(raw: Any) -> IngestResult:
    """Validate and normalize raw input. Never raises.

    On malformed input returns Rejected with a SYS-MALFORMED finding.
    On well-formed input returns Accepted.
    """
    if not isinstance(raw, dict):
        return _malformed(raw, f"input is not a dict, got {type(raw).__name__}")

    call_id = raw.get("call_id")
    call_id_str = call_id if isinstance(call_id, str) and call_id else None

    try:
        call = Call.model_validate(raw)
    except ValidationError as e:
        first = e.errors()[0] if e.errors() else {"loc": (), "msg": "validation failed"}
        loc = ".".join(str(p) for p in first.get("loc", ())) or "<root>"
        return _malformed(raw, f"schema error at {loc}: {first.get('msg', '')}", call_id_str)

    return Accepted(
        call=call,
        content_hash=content_hash_of_call(call),
        dedupe_key=call.call_id,
    )
