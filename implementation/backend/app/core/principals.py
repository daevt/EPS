"""Authenticated principals. Each endpoint group accepts exactly one kind (research.md R8)."""

import uuid
from dataclasses import dataclass, field


@dataclass(frozen=True)
class HumanPrincipal:
    user_id: uuid.UUID
    role: str  # USER | ADMIN
    login_identifier: str
    display_name: str
    session_id: uuid.UUID
    permissions: frozenset[str] = field(default_factory=frozenset)

    @property
    def is_admin(self) -> bool:
        return self.role == "ADMIN"

    @property
    def audit_actor_type(self) -> str:
        return "ADMIN" if self.is_admin else "USER"


@dataclass(frozen=True)
class MerchantPrincipal:
    merchant_client_pk: uuid.UUID
    client_id: str
    bound_seller_id: uuid.UUID

    @property
    def audit_actor_type(self) -> str:
        return "MERCHANT"
