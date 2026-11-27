"""Operator commands for pre-provisioning (spec ACT-2, ACT-3, FR-002).

    python -m app.cli seed-admin --login admin@eps.local --name "Admin One" [--password ...]
    python -m app.cli reset-mfa --login someone@example.com
    python -m app.cli seed-merchant --name "Demo Marketplace" --seller-login seller@demo.local
    python -m app.cli rotate-merchant-secret --client-id mc_...
    python -m app.cli disable-merchant --client-id mc_...
    python -m app.cli list-merchants

Secrets (Admin password and TOTP secret, Merchant client secret, enrollment token) are
printed ONCE and never stored in plain text.
"""

import argparse
import sys
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

# Register EVERY model before any flush: audit rows reference escrows (FK), so the CLI must
# see the whole metadata even though it never touches escrows itself.
import app.models_registry  # noqa: F401
from app.core import security
from app.db import get_sessionmaker, transaction
from app.modules.audit import service as audit
from app.modules.auth import passwords
from app.modules.auth import service as auth_service
from app.modules.merchant.models import MerchantClient
from app.modules.users import service as users
from app.modules.users.models import PERMISSIONS


class CliError(Exception):
    """Operator-facing error (printed without a traceback)."""


def seed_admin(session: Session, *, login: str, name: str,
               password: str | None = None) -> dict[str, Any]:
    with transaction(session):
        if users.get_by_login(session, login) is not None:
            raise CliError(f"an account with login {login!r} already exists")
        plain = password or security.new_token(18)
        admin = users.create_admin(session, login_identifier=login, display_name=name,
                                   password_hash=passwords.hash_password(plain))
        users.grant_permissions(session, admin, PERMISSIONS)
        secret, uri = auth_service.provision_active_totp(session, admin)
        audit.record(session, actor_type="SYSTEM", event_type="ADMIN_PROVISIONED",
                     entity_type="user", entity_id=admin.id,
                     details={"permissions": list(PERMISSIONS)})
    return {"user_id": str(admin.id), "login": admin.login_identifier, "password": plain,
            "totp_secret": secret, "otpauth_uri": uri, "permissions": list(PERMISSIONS)}


def reset_mfa(session: Session, *, login: str) -> dict[str, Any]:
    """Lost factor recovery (FR-002, analysis L3). Revokes all sessions."""
    with transaction(session):
        found = users.get_by_login(session, login)
        user = users.get_for_update(session, found.id) if found else None
        if user is None:
            raise CliError(f"no account with login {login!r}")
        revoked = auth_service.revoke_all_sessions(session, user.id)
        if users.is_admin(user):
            secret, uri = auth_service.provision_active_totp(session, user)
            result: dict[str, Any] = {"login": user.login_identifier, "totp_secret": secret,
                                      "otpauth_uri": uri}
        else:
            started = auth_service.start_reenrollment(session, user)
            result = {"login": user.login_identifier,
                      "enrollment_token": started.enrollment_token,
                      "otpauth_uri": started.otpauth_uri,
                      "expires_at": started.expires_at.isoformat(),
                      "next_step": "user completes POST /api/v1/auth/register/verify-mfa"}
        audit.record(session, actor_type="SYSTEM", event_type="MFA_RESET",
                     entity_type="user", entity_id=user.id, new_state=user.status,
                     details={"sessions_revoked": revoked})
    result["sessions_revoked"] = revoked
    return result


def seed_merchant(session: Session, *, name: str, seller_login: str) -> dict[str, Any]:
    with transaction(session):
        seller = users.get_by_login(session, seller_login)
        if seller is None or seller.status != "ACTIVE" or users.is_admin(seller):
            raise CliError("the bound Seller must be an existing ACTIVE ordinary account")
        client_id = "mc_" + security.new_token(12)
        secret = security.new_token(32)
        client = MerchantClient(client_id=client_id, secret_hash=security.hash_secret(secret),
                                name=name.strip(), bound_seller_id=seller.id, status="ACTIVE")
        session.add(client)
        session.flush()
        audit.record(session, actor_type="SYSTEM", event_type="MERCHANT_PROVISIONED",
                     entity_type="merchant_client", entity_id=client.id,
                     details={"client_id": client_id, "bound_seller_id": str(seller.id)})
    return {"client_id": client_id, "client_secret": secret, "name": client.name,
            "bound_seller": seller.login_identifier}


def _merchant(session: Session, client_id: str) -> MerchantClient:
    client = session.execute(select(MerchantClient).where(
        MerchantClient.client_id == client_id).with_for_update()).scalar_one_or_none()
    if client is None:
        raise CliError(f"no Merchant client {client_id!r}")
    return client


def rotate_merchant_secret(session: Session, *, client_id: str) -> dict[str, Any]:
    """New secret shown once; the old one stops working immediately (only the hash is kept)."""
    with transaction(session):
        client = _merchant(session, client_id)
        if client.status != "ACTIVE":
            raise CliError("a DISABLED Merchant client cannot be rotated")
        secret = security.new_token(32)
        client.secret_hash = security.hash_secret(secret)
        session.flush()
        audit.record(session, actor_type="SYSTEM", event_type="MERCHANT_SECRET_ROTATED",
                     entity_type="merchant_client", entity_id=client.id,
                     details={"client_id": client.client_id})
    return {"client_id": client.client_id, "client_secret": secret}


def disable_merchant(session: Session, *, client_id: str) -> dict[str, Any]:
    """Disabled clients are rejected with 401 on every Merchant route (idempotent)."""
    with transaction(session):
        client = _merchant(session, client_id)
        if client.status != "DISABLED":
            client.status = "DISABLED"
            session.flush()
            audit.record(session, actor_type="SYSTEM", event_type="MERCHANT_DISABLED",
                         entity_type="merchant_client", entity_id=client.id,
                         previous_state="ACTIVE", new_state="DISABLED",
                         details={"client_id": client.client_id})
    return {"client_id": client.client_id, "status": "DISABLED"}


def list_merchants(session: Session) -> list[dict[str, Any]]:
    """Client ids, names, bound Seller and status — never secrets or hashes."""
    rows = session.execute(select(MerchantClient).order_by(MerchantClient.created_at)).scalars()
    out = []
    for c in rows:
        seller = users.get(session, c.bound_seller_id)
        out.append({"client_id": c.client_id, "name": c.name, "status": c.status,
                    "bound_seller": seller.login_identifier if seller else None})
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("seed-admin", help="create a pre-provisioned Admin")
    p.add_argument("--login", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--password")
    p = sub.add_parser("reset-mfa", help="reset a lost MFA factor")
    p.add_argument("--login", required=True)
    p = sub.add_parser("seed-merchant", help="create a Merchant client bound to a Seller")
    p.add_argument("--name", required=True)
    p.add_argument("--seller-login", required=True)
    p = sub.add_parser("rotate-merchant-secret", help="issue a new Merchant client secret")
    p.add_argument("--client-id", required=True)
    p = sub.add_parser("disable-merchant", help="disable a Merchant client")
    p.add_argument("--client-id", required=True)
    sub.add_parser("list-merchants", help="list Merchant clients (no secrets)")
    args = parser.parse_args(argv)

    session = get_sessionmaker()()
    try:
        if args.command == "seed-admin":
            out = seed_admin(session, login=args.login, name=args.name, password=args.password)
        elif args.command == "reset-mfa":
            out = reset_mfa(session, login=args.login)
        elif args.command == "seed-merchant":
            out = seed_merchant(session, name=args.name, seller_login=args.seller_login)
        elif args.command == "rotate-merchant-secret":
            out = rotate_merchant_secret(session, client_id=args.client_id)
        elif args.command == "disable-merchant":
            out = disable_merchant(session, client_id=args.client_id)
        else:
            for row in list_merchants(session):
                print("  ".join(f"{k}={v}" for k, v in row.items()))
            return 0
    except CliError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    finally:
        session.close()

    if args.command == "disable-merchant":
        print(f"Merchant client {out['client_id']} is DISABLED.")
        return 0
    print("Store these values now — secrets are shown only once:")
    for key, value in out.items():
        print(f"  {key}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
