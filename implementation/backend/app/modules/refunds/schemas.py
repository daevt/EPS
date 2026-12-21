import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ProposeRefundRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=1, max_length=1000)


class RespondRefundRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["ACCEPT", "REJECT"]


class RefundProposalOut(BaseModel):
    id: uuid.UUID
    proposer_role: Literal["BUYER", "SELLER"]
    reason: str
    status: Literal["PENDING", "WITHDRAWN", "REJECTED", "APPROVED", "INVALIDATED"]
    created_at: datetime
