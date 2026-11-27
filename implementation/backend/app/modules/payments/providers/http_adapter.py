"""Shared HTTP adapter for the simulated Bank and Gateway (contracts/payment-providers.md §3).

Error mapping (spec FR-026): timeouts, connection errors, 5xx, 4xx and malformed replies on
dispatch are UNKNOWN — never FAILED. Only a signed, matched provider result can finalize.
"""

from collections.abc import Mapping
from typing import Any

import httpx

from app.modules.payments.providers import signing
from app.modules.payments.providers.base import (
    DispatchOutcome,
    PaymentInstruction,
    ProviderKind,
    ProviderName,
    QueryUnavailable,
    UnsupportedKind,
    VerifiedProviderResult,
)


def _as_int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


class HttpProviderAdapter:
    provider: ProviderName
    supported_kinds: frozenset[ProviderKind]

    def __init__(self, *, base_url: str, secret: str, timeout: float, max_age: int,
                 client: httpx.Client | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.secret = secret
        self.timeout = timeout
        self.max_age = max_age
        self.client = client or httpx.Client()

    # ------------------------------------------------------------------ dispatch
    def dispatch(self, instruction: PaymentInstruction) -> DispatchOutcome:
        if instruction.kind not in self.supported_kinds:
            raise UnsupportedKind(f"{self.provider} cannot execute {instruction.kind}")
        payload = {
            "eps_reference": instruction.eps_reference,
            "kind": str(instruction.kind),
            "amount_vnd": instruction.amount_vnd,
            "currency": instruction.currency,
            "counterparty_ref": instruction.counterparty_ref,
            "callback_url": instruction.callback_url,
        }
        try:
            resp = self.client.post(f"{self.base_url}/instructions", json=payload,
                                    timeout=self.timeout)
        except httpx.HTTPError as exc:  # timeout, connection refused, protocol error
            return DispatchOutcome("UNKNOWN", detail=f"{type(exc).__name__}")
        if resp.status_code in (200, 202):
            try:
                provider_ref = resp.json().get("provider_ref")
            except ValueError:
                provider_ref = None
            if isinstance(provider_ref, str) and provider_ref:
                return DispatchOutcome("ACCEPTED", provider_ref=provider_ref)
            return DispatchOutcome("UNKNOWN", detail="malformed provider reply")
        return DispatchOutcome("UNKNOWN", detail=f"provider HTTP {resp.status_code}")

    # ------------------------------------------------------------------ results
    def _result(self, channel: str, headers: Mapping[str, str], raw_body: bytes,
                fallback_reference: str = "") -> VerifiedProviderResult:
        valid = signing.verify(self.secret, headers, raw_body, self.max_age)
        data = signing.parse_json(raw_body)
        if data is None:
            valid = False
            data = {"unparseable_body": raw_body[:2000].decode("utf-8", "replace")}
        status = data.get("status")
        return VerifiedProviderResult(
            provider=self.provider,
            channel=channel,  # type: ignore[arg-type]
            provider_message_id=signing.message_id(headers),
            signature_valid=valid,
            eps_reference=str(data.get("eps_reference") or fallback_reference),
            provider_ref=data.get("provider_ref"),
            kind=data.get("kind"),
            status=status if status in ("PENDING", "SUCCEEDED", "FAILED", "NOT_FOUND")
            else None,
            amount_vnd=_as_int(data.get("amount_vnd")),
            currency=data.get("currency"),
            counterparty_ref=data.get("counterparty_ref"),
            source_ref=data.get("source_ref"),
            failure_code=data.get("failure_code"),
            raw_payload=data,
        )

    def verify_callback(self, headers: Mapping[str, str],
                        raw_body: bytes) -> VerifiedProviderResult:
        return self._result("CALLBACK", headers, raw_body)

    def query_status(self, eps_reference: str) -> VerifiedProviderResult | QueryUnavailable:
        try:
            resp = self.client.get(f"{self.base_url}/instructions/{eps_reference}",
                                   timeout=self.timeout)
        except httpx.HTTPError as exc:
            return QueryUnavailable(f"{type(exc).__name__}")
        if resp.status_code not in (200, 404):
            return QueryUnavailable(f"provider HTTP {resp.status_code}")
        return self._result("STATUS_QUERY", resp.headers, resp.content, eps_reference)
