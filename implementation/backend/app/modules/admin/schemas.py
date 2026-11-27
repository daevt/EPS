"""Admin request/response schemas (contracts/openapi.yaml `admin`).

Request bodies forbid unknown fields, so fees, currency, automatic release, milestones,
splits or amounts can never be configured (A2-AC4, A1-AC5).
"""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt

from app.modules.disputes.schemas import DisputeOut
from app.modules.escrow.schemas import EscrowDetail, EscrowState, PaymentAttemptOut


class AdminDisputeReview(BaseModel):
    dispute: DisputeOut
    escrow: EscrowDetail
    attempts: list[PaymentAttemptOut]


class PolicyVersionOut(BaseModel):
    version: int
    goods_evidence_required: bool
    services_evidence_required: bool
    change_reason: str
    created_at: datetime


class PolicyUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_version: StrictInt = Field(ge=1)
    goods_evidence_required: StrictBool
    services_evidence_required: StrictBool
    change_reason: str = Field(min_length=1, max_length=1000)


class StateTotal(BaseModel):
    state: EscrowState
    count: int
    amount_vnd: int


class AnalyticsOut(BaseModel):
    observed_at: datetime
    simulated: Literal[True] = True
    filters: dict[str, Any]
    by_state: list[StateTotal]
    held_amount_vnd: int
    pending_funding_amount_vnd: int
    released_amount_vnd: int
    refunded_amount_vnd: int


class AuditEventOut(BaseModel):
    id: int
    occurred_at: datetime
    actor_type: str
    actor_display: str
    event_type: str
    escrow_reference: str | None
    entity_type: str | None
    previous_state: str | None
    new_state: str | None
    reason: str | None
    correlation_id: str
    details: dict[str, Any]


class AuditEventPage(BaseModel):
    items: list[AuditEventOut]
    next_cursor: str | None


class ReconciliationResultOut(BaseModel):
    attempt: PaymentAttemptOut
    provider_reported_status: Literal["PENDING", "SUCCEEDED", "FAILED", "NOT_FOUND",
                                      "TIMEOUT", "MISMATCH"] | None
    outcome: Literal["APPLIED", "DUPLICATE", "NON_FINAL", "MISMATCH", "CONTRADICTION",
                     "UNAVAILABLE", "STALE_IGNORED"]
    escrow_state: EscrowState
    retry_allowed: bool


class RetryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=1000)


class ReconciliationFlagOut(BaseModel):
    id: uuid.UUID
    provider: str
    attempt_reference: str | None
    reason: Literal["MISMATCH", "CONTRADICTION", "UNAUTHENTICATED", "UNKNOWN_ATTEMPT"]
    status: Literal["OPEN", "CLOSED"]
    occurrence_count: int
    created_at: datetime
    last_seen_at: datetime
    closed_at: datetime | None
