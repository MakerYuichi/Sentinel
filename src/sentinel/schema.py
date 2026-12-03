"""Call schema for Sentinel.

Mirrors the call JSON in the brief (section 2). Validation is strict:
malformed input is turned into a REVIEW verdict upstream (ingest), never a
crash, so these models are the *shape* of a well-formed call. Ingest wraps
them and catches pydantic.ValidationError.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

Speaker = Literal["agent", "customer"]


class Turn(BaseModel):
    idx: int = Field(ge=0)
    speaker: Speaker
    start: float = Field(ge=0.0)
    end: float = Field(ge=0.0)
    text: str = Field(repr=False)
    asr_conf: float = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _end_after_start(self) -> "Turn":
        if self.end < self.start:
            raise ValueError(f"turn {self.idx}: end ({self.end}) < start ({self.start})")
        return self


class Call(BaseModel):
    call_id: str = Field(min_length=1)
    started_at: datetime
    customer_tz: str = Field(min_length=1)
    language: str = Field(min_length=1)
    turns: list[Turn] = Field(min_length=1)

    @field_validator("started_at")
    @classmethod
    def _started_at_has_tz(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("started_at must carry a timezone offset")
        return v

    @model_validator(mode="after")
    def _turns_ordered_by_idx(self) -> "Call":
        idxs = [t.idx for t in self.turns]
        if idxs != sorted(idxs):
            raise ValueError("turns must be ordered by idx")
        if len(idxs) != len(set(idxs)):
            raise ValueError("turn idx values must be unique")
        return self

    @property
    def duration_s(self) -> float:
        return max((t.end for t in self.turns), default=0.0)
    
    def __repr__(self) -> str:
        n = len(self.turns)
        return f"Call(call_id={self.call_id!r}, started_at={self.started_at.isoformat()!r}, turns=<{n} redacted>)"
