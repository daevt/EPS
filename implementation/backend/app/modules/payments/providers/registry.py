"""Adapter registry: one adapter per provider, built from settings (overridable in tests)."""

from app.config import get_settings
from app.modules.payments.providers.bank import BankAdapter
from app.modules.payments.providers.base import PaymentProviderPort
from app.modules.payments.providers.gateway import GatewayAdapter

_overrides: dict[str, PaymentProviderPort] = {}
_default: dict[str, PaymentProviderPort] = {}


def _build(provider: str) -> PaymentProviderPort:
    s = get_settings()
    common = {"timeout": s.PROVIDER_DISPATCH_TIMEOUT_SECONDS,
              "max_age": s.PROVIDER_SIGNATURE_MAX_AGE_SECONDS}
    if provider == "BANK":
        return BankAdapter(base_url=s.MOCK_BANK_BASE_URL,
                           secret=s.PROVIDER_BANK_HMAC_SECRET, **common)
    if provider == "GATEWAY":
        return GatewayAdapter(base_url=s.MOCK_GATEWAY_BASE_URL,
                              secret=s.PROVIDER_GATEWAY_HMAC_SECRET, **common)
    raise KeyError(provider)


def get_adapter(provider: str) -> PaymentProviderPort:
    provider = provider.upper()
    if provider in _overrides:
        return _overrides[provider]
    if provider not in _default:
        _default[provider] = _build(provider)
    return _default[provider]


def override(adapters: dict[str, PaymentProviderPort]) -> None:
    _overrides.clear()
    _overrides.update({k.upper(): v for k, v in adapters.items()})


def reset() -> None:
    _overrides.clear()
    _default.clear()


def callback_url(provider: str) -> str:
    return f"{get_settings().EPS_CALLBACK_BASE_URL.rstrip('/')}/{provider.lower()}"
