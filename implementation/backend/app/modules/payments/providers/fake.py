"""In-memory adapter for unit/service tests (same port as the HTTP adapters)."""

from collections.abc import Mapping
from dataclasses import dataclass, field

from app.modules.payments.providers.base import (
    DispatchOutcome,
    PaymentInstruction,
    ProviderKind,
    ProviderName,
    QueryUnavailable,
    UnsupportedKind,
    VerifiedProviderResult,
)

ALL_KINDS = frozenset(ProviderKind)


@dataclass
class FakeProviderAdapter:
    provider: ProviderName
    supported_kinds: frozenset[ProviderKind] = ALL_KINDS
    next_dispatch: str = "ACCEPT"  # ACCEPT | UNKNOWN | RAISE
    dispatched: list[PaymentInstruction] = field(default_factory=list)
    query_results: dict[str, VerifiedProviderResult | QueryUnavailable] = field(
        default_factory=dict)

    def dispatch(self, instruction: PaymentInstruction) -> DispatchOutcome:
        if instruction.kind not in self.supported_kinds:
            raise UnsupportedKind(f"{self.provider} cannot execute {instruction.kind}")
        if self.next_dispatch == "RAISE":
            raise RuntimeError("simulated crash during dispatch")
        self.dispatched.append(instruction)
        if self.next_dispatch == "UNKNOWN":
            return DispatchOutcome("UNKNOWN", detail="simulated timeout")
        return DispatchOutcome("ACCEPTED", provider_ref=f"FAKE-{instruction.eps_reference}")

    def query_status(self, eps_reference: str) -> VerifiedProviderResult | QueryUnavailable:
        return self.query_results.get(eps_reference, QueryUnavailable("no scripted result"))

    def verify_callback(self, headers: Mapping[str, str],
                        raw_body: bytes) -> VerifiedProviderResult:  # pragma: no cover
        raise NotImplementedError("fake adapter receives results directly in tests")
