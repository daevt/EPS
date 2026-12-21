"""Merchant client authentication (T038; spec FR-005, research.md R9).

HTTP Basic ``client_id:client_secret`` on Merchant routes only. Human session cookies are
not accepted here, and these credentials do not exist as human accounts.
"""

from fastapi import Depends
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import security
from app.core.errors import Unauthorized
from app.core.principals import MerchantPrincipal
from app.db import get_session
from app.modules.merchant.models import MerchantClient

merchant_basic = HTTPBasic(
    scheme_name="merchantBasic",
    description="Merchant client_id / client_secret. Not accepted by human login.",
    auto_error=False,
)

_DUMMY_SECRET_HASH = security.hash_secret("dummy-merchant-secret")


def _unauthorized() -> Unauthorized:
    return Unauthorized(
        "Invalid or missing Merchant client credentials",
        code="MERCHANT_UNAUTHENTICATED",
        headers={"WWW-Authenticate": 'Basic realm="eps-merchant"'},
    )


def current_merchant(
    credentials: HTTPBasicCredentials | None = Depends(merchant_basic),
    session: Session = Depends(get_session),
) -> MerchantPrincipal:
    if credentials is None:
        raise _unauthorized()
    client = session.execute(
        select(MerchantClient).where(MerchantClient.client_id == credentials.username)
    ).scalar_one_or_none()
    if client is None:
        security.verify_secret(_DUMMY_SECRET_HASH, credentials.password)  # equalize timing
        raise _unauthorized()
    if not security.verify_secret(client.secret_hash, credentials.password):
        raise _unauthorized()
    if client.status != "ACTIVE":
        raise _unauthorized()
    return MerchantPrincipal(
        merchant_client_pk=client.id,
        client_id=client.client_id,
        bound_seller_id=client.bound_seller_id,
    )
