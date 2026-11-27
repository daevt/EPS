"""Resource ownership checks (T033; spec FR-006, FR-081, analysis M2).

``assert_escrow_visible`` must be called BEFORE the command opens its state-changing
transaction: on denial it commits an ``ACCESS_DENIED`` audit row and raises ``NotFound``
(404, so the escrow's existence is not disclosed).

The escrow argument only needs ``id``, ``buyer_id``, ``seller_id`` and
``merchant_client_id`` attributes, so this core module does not import the escrow module.
"""

import uuid
from typing import Protocol

from sqlalchemy.orm import Session

from app.core.errors import NotFound
from app.core.principals import HumanPrincipal, MerchantPrincipal
from app.db import transaction


class EscrowLike(Protocol):
    id: uuid.UUID
    buyer_id: uuid.UUID
    seller_id: uuid.UUID
    merchant_client_id: uuid.UUID | None


Principal = HumanPrincipal | MerchantPrincipal


def party_role(escrow: EscrowLike, user_id: uuid.UUID) -> str | None:
    if user_id == escrow.buyer_id:
        return "BUYER"
    if user_id == escrow.seller_id:
        return "SELLER"
    return None


def is_visible(escrow: EscrowLike, principal: Principal) -> bool:
    if isinstance(principal, MerchantPrincipal):
        return escrow.merchant_client_id == principal.merchant_client_pk
    return not principal.is_admin and party_role(escrow, principal.user_id) is not None


def assert_escrow_visible(
    session: Session, escrow: EscrowLike, principal: Principal, operation: str
) -> None:
    if is_visible(escrow, principal):
        return
    # Imported lazily: core must not depend on modules at import time.
    from app.modules.audit import service as audit

    actor_id = (principal.merchant_client_pk if isinstance(principal, MerchantPrincipal)
                else principal.user_id)
    with transaction(session):
        audit.record(
            session,
            actor_type=principal.audit_actor_type,
            actor_id=actor_id,
            event_type="ACCESS_DENIED",
            escrow_id=escrow.id,
            entity_type="escrow",
            entity_id=escrow.id,
            reason="not a participant or owner",
            details={"operation": operation},
        )
    raise NotFound("Escrow not found")
