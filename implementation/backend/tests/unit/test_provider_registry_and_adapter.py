"""Adapter registry built from settings; HTTP adapter error mapping (FR-026: never FAILED)."""

import httpx
import pytest

from app.config import get_settings
from app.modules.payments.providers import registry
from app.modules.payments.providers.bank import BankAdapter
from app.modules.payments.providers.base import (
    PaymentInstruction,
    ProviderKind,
    QueryUnavailable,
)
from app.modules.payments.providers.gateway import GatewayAdapter

INSTRUCTION = PaymentInstruction("PAY-1", ProviderKind.FUNDING, 1000, "VND", None, "http://cb")


def test_registry_builds_adapters_from_settings():
    registry.reset()
    s = get_settings()
    bank, gateway = registry.get_adapter("bank"), registry.get_adapter("GATEWAY")
    assert isinstance(bank, BankAdapter) and isinstance(gateway, GatewayAdapter)
    assert bank.base_url == s.MOCK_BANK_BASE_URL.rstrip("/")
    assert bank.timeout == s.PROVIDER_DISPATCH_TIMEOUT_SECONDS
    assert registry.get_adapter("BANK") is bank  # cached
    assert registry.callback_url("GATEWAY").endswith("/provider-callbacks/gateway")
    with pytest.raises(KeyError):
        registry.get_adapter("PAYPAL")


def _adapter(handler) -> BankAdapter:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return BankAdapter(base_url="http://mock/bank", secret="s", timeout=1, max_age=300,
                       client=client)


@pytest.mark.parametrize("response", [
    httpx.Response(202, text="not json"),
    httpx.Response(202, json={"status": "PENDING"}),          # no provider_ref
    httpx.Response(500, json={"error": "boom"}),
    httpx.Response(422, json={"code": "UNSUPPORTED_KIND"}),
])
def test_ambiguous_dispatch_replies_are_unknown(response):
    out = _adapter(lambda req: response).dispatch(INSTRUCTION)
    assert out.status == "UNKNOWN"


def test_timeout_is_unknown():
    def handler(req):
        raise httpx.ReadTimeout("slow", request=req)
    assert _adapter(handler).dispatch(INSTRUCTION).status == "UNKNOWN"


def test_query_5xx_is_unavailable_and_unsigned_body_is_unauthenticated():
    assert isinstance(_adapter(lambda r: httpx.Response(503)).query_status("PAY-1"),
                      QueryUnavailable)
    result = _adapter(lambda r: httpx.Response(200, json={"status": "SUCCEEDED"})
                      ).query_status("PAY-1")
    assert result.signature_valid is False and result.eps_reference == "PAY-1"


def test_unparseable_callback_is_unauthenticated():
    result = _adapter(lambda r: httpx.Response(200)).verify_callback({}, b"\x00not-json")
    assert result.signature_valid is False and "unparseable_body" in result.raw_payload
