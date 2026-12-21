"""Payment Gateway (simulated): funding and refunds to the original Gateway source.

Releases are never sent to the Gateway (spec FR-022): ``dispatch`` raises before any HTTP
call for RELEASE.
"""

from app.modules.payments.providers.base import ProviderKind
from app.modules.payments.providers.http_adapter import HttpProviderAdapter


class GatewayAdapter(HttpProviderAdapter):
    provider = "GATEWAY"
    supported_kinds = frozenset({ProviderKind.FUNDING, ProviderKind.REFUND})
