"""Partner Bank (simulated): funding, all releases, refunds of Bank-funded escrows."""

from app.modules.payments.providers.base import ProviderKind
from app.modules.payments.providers.http_adapter import HttpProviderAdapter


class BankAdapter(HttpProviderAdapter):
    provider = "BANK"
    supported_kinds = frozenset({ProviderKind.FUNDING, ProviderKind.RELEASE, ProviderKind.REFUND})
