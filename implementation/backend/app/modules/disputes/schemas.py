"""Dispute schemas (contracts/openapi.yaml `disputes`, `DisputeDecisionRequest`)."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt


class EvidenceFileOut(BaseModel):
    id: uuid.UUID
    filename: str
    media_type: str
    size_bytes: int
    download_url: str


class DisputeEvidenceOut(BaseModel):
    id: uuid.UUID
    revision: int
    author_role: Literal["BUYER", "SELLER"]
    explanation: str
    files: list[EvidenceFileOut]
    created_at: datetime


class DisputeDecisionOut(BaseModel):
    outcome: Literal["RELEASE", "REFUND"]
    reason: str
    reviewed_revision: int
    decided_at: datetime


class DisputeOut(BaseModel):
    id: uuid.UUID
    escrow_id: uuid.UUID
    opener_role: Literal["BUYER", "SELLER"]
    reason: str
    status: Literal["OPEN", "RESOLVED"]
    evidence_revision: int
    opened_at: datetime
    resolved_at: datetime | None
    evidence: list[DisputeEvidenceOut]
    decision: DisputeDecisionOut | None


class DisputeDecisionRequest(BaseModel):
    """Only full release or full refund exists: no split, no amount (A1-AC5)."""

    model_config = ConfigDict(extra="forbid")

    outcome: Literal["RELEASE", "REFUND"]
    reason: str = Field(min_length=1, max_length=2000)
    reviewed_revision: StrictInt = Field(ge=0)
