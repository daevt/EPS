"""Escrow request/response schemas (contracts/openapi.yaml `escrows`). Unknown fields are
rejected; amounts must be strict integers (no 1.5, no "1000", no booleans)."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt

EscrowState = Literal[
    "AWAITING_SELLER", "AWAITING_FUNDING", "FUNDING_PENDING", "HELD", "DELIVERED",
    "RELEASE_PENDING", "REFUND_PENDING", "RELEASED", "REFUNDED", "CANCELLED",
]
AllowedAction = Literal[
    "ACCEPT_TERMS", "REJECT_TERMS", "CANCEL", "FUND", "RECORD_DELIVERY", "CONFIRM_RELEASE",
    "PROPOSE_REFUND", "WITHDRAW_REFUND", "RESPOND_REFUND", "OPEN_DISPUTE", "SUBMIT_EVIDENCE",
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateEscrowRequest(_Strict):
    seller_login_identifier: str = Field(min_length=1, max_length=254)
    transaction_type: Literal["GOODS", "SERVICES"]
    amount_vnd: StrictInt = Field(gt=0, description="Whole VND")
    deliverable_description: str = Field(min_length=1, max_length=4000)
    acceptance_criteria: str = Field(min_length=1, max_length=4000)


class SellerResponseRequest(_Strict):
    decision: Literal["ACCEPT", "REJECT"]
    reason: str | None = Field(default=None, max_length=1000)


class FundRequest(_Strict):
    provider: Literal["BANK", "GATEWAY"]
    terms_confirmed: StrictBool


class ReasonRequest(_Strict):
    reason: str = Field(min_length=1, max_length=1000)


class PartyRef(BaseModel):
    id: uuid.UUID
    display_name: str


class PolicySnapshotOut(BaseModel):
    version: int
    evidence_required: bool


class PaymentAttemptOut(BaseModel):
    id: uuid.UUID
    reference: str
    escrow_reference: str | None
    kind: Literal["FUNDING", "RELEASE", "REFUND"]
    provider: Literal["BANK", "GATEWAY"]
    amount_vnd: int
    status: Literal["PENDING", "UNKNOWN", "SUCCEEDED", "FAILED"]
    retry_of: uuid.UUID | None
    created_at: datetime
    finalized_at: datetime | None


class PaymentStatusOut(BaseModel):
    """PENDING/UNKNOWN is shown as pending with its query reference, never as paid."""

    current_attempt: PaymentAttemptOut | None = None
    is_pending: bool = False


class EvidenceFileRef(BaseModel):
    id: uuid.UUID
    filename: str
    media_type: str
    size_bytes: int
    download_url: str


class DeliveryOut(BaseModel):
    id: uuid.UUID
    description: str
    recorded_at: datetime
    files: list[EvidenceFileRef]


class RefundProposalSummary(BaseModel):
    id: uuid.UUID
    proposer_role: Literal["BUYER", "SELLER"]
    reason: str
    status: Literal["PENDING", "WITHDRAWN", "REJECTED", "APPROVED", "INVALIDATED"]
    created_at: datetime


class DisputeSummary(BaseModel):
    id: uuid.UUID
    status: Literal["OPEN", "RESOLVED"]


class EscrowSummary(BaseModel):
    id: uuid.UUID
    reference: str
    my_role: Literal["BUYER", "SELLER"] | None
    counterparty: PartyRef
    transaction_type: Literal["GOODS", "SERVICES"]
    amount_vnd: int
    state: EscrowState
    has_open_dispute: bool
    has_pending_refund_proposal: bool
    allowed_actions: list[AllowedAction]
    updated_at: datetime


class EscrowSummaryPage(BaseModel):
    items: list[EscrowSummary]
    next_cursor: str | None


class EscrowDetail(EscrowSummary):
    buyer: PartyRef
    seller: PartyRef
    deliverable_description: str
    acceptance_criteria: str
    terms_locked_at: datetime | None
    policy_snapshot: PolicySnapshotOut | None
    funding_provider: Literal["BANK", "GATEWAY"] | None
    payment_status: PaymentStatusOut
    delivery: DeliveryOut | None
    refund_proposal: RefundProposalSummary | None
    dispute: DisputeSummary | None
    simulated: Literal[True] = True
