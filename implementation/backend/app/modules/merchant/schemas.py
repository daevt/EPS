"""Merchant API schemas (contracts/openapi.yaml `merchant`; spec UQ-10).

The request forbids unknown fields, so a client can never assert Seller consent, funding,
delivery, release, refund, dispute or any privileged flag (B1.API-AC5, AC6).
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from app.modules.escrow.schemas import EscrowState


class MerchantCreateEscrowRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    buyer_login_identifier: str = Field(min_length=1, max_length=254)
    seller_login_identifier: str | None = Field(default=None, min_length=1, max_length=254)
    transaction_type: Literal["GOODS", "SERVICES"]
    amount_vnd: StrictInt = Field(gt=0, description="Whole VND")
    deliverable_description: str = Field(min_length=1, max_length=4000)
    acceptance_criteria: str = Field(min_length=1, max_length=4000)


class MerchantEscrowStatus(BaseModel):
    """Deliberately minimal: no evidence, audit data or personal data beyond references."""

    model_config = ConfigDict(extra="forbid")

    reference: str
    state: EscrowState
    transaction_type: Literal["GOODS", "SERVICES"]
    amount_vnd: int
    pending_query_reference: str | None
    created_at: datetime
    updated_at: datetime
    simulated: Literal[True] = True
