"""Provider port and data shapes (contracts/payment-providers.md §2).

Adapters translate HTTP <-> these objects only. They hold no database session and can never
change escrow or attempt state (architecture test).
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal, Protocol

ProviderName = Literal["BANK", "GATEWAY"]


class ProviderKind(StrEnum):
    FUNDING = "FUNDING"
    RELEASE = "RELEASE"
    REFUND = "REFUND"


class UnsupportedKind(ValueError):
    """Raised before any HTTP call when a provider cannot execute a kind (FR-022)."""


@dataclass(frozen=True)
class PaymentInstruction:
    eps_reference: str
    kind: ProviderKind
    amount_vnd: int
    currency: Literal["VND"]
    counterparty_ref: str | None
    callback_url: str


@dataclass(frozen=True)
class DispatchOutcome:
    status: Literal["ACCEPTED", "UNKNOWN"]
    provider_ref: str | None = None
    detail: str | None = None


@dataclass(frozen=True)
class VerifiedProviderResult:
    provider: ProviderName
    channel: Literal["CALLBACK", "STATUS_QUERY"]
    provider_message_id: str | None
    signature_valid: bool
    eps_reference: str
    provider_ref: str | None
    kind: str | None
    status: Literal["PENDING", "SUCCEEDED", "FAILED", "NOT_FOUND"] | None
    amount_vnd: int | None
    currency: str | None
    counterparty_ref: str | None
    source_ref: str | None
    failure_code: str | None = None
    raw_payload: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class QueryUnavailable:
    detail: str


class PaymentProviderPort(Protocol):
    provider: ProviderName
    supported_kinds: frozenset[ProviderKind]

    def dispatch(self, instruction: PaymentInstruction) -> DispatchOutcome: ...

    def query_status(self, eps_reference: str) -> VerifiedProviderResult | QueryUnavailable: ...

    def verify_callback(self, headers: Mapping[str, str],
                        raw_body: bytes) -> VerifiedProviderResult: ...
