"""Test data factories and login helpers. Extended with each new model."""

import itertools
import uuid
from dataclasses import dataclass

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core import security
from app.modules.auth import mfa, passwords
from app.modules.auth.models import MfaMethod
from app.modules.escrow import repository as escrow_repository
from app.modules.escrow import service as escrow_service
from app.modules.escrow.models import FUNDED_STATES, Escrow
from app.modules.merchant.models import MerchantClient
from app.modules.notifications import service as notification_service
from app.modules.notifications.models import Notification
from app.modules.users import service as users
from app.modules.users.models import PERMISSIONS, User

DEFAULT_PASSWORD = "Correct-Horse-9"
_seq = itertools.count(1)


@dataclass
class TestUser:
    user: User
    password: str
    totp_secret: str

    @property
    def id(self) -> uuid.UUID:
        return self.user.id

    @property
    def login(self) -> str:
        return self.user.login_identifier


def _unique_login(prefix: str) -> str:
    return f"{prefix}{next(_seq)}-{uuid.uuid4().hex[:6]}@example.test"


def _attach_totp(session: Session, user: User) -> str:
    secret = mfa.generate_secret()
    session.add(MfaMethod(user_id=user.id, type="TOTP", status="ACTIVE",
                          secret_encrypted=mfa.encrypt_secret(secret)))
    session.flush()
    return secret


def make_user(session: Session, *, login: str | None = None, password: str = DEFAULT_PASSWORD,
              display_name: str = "Test User", status: str = "ACTIVE") -> TestUser:
    """An ordinary account (ACTIVE with TOTP + payout destination by default)."""
    user = users.create_pending_user(
        session, login_identifier=login or _unique_login("user"), display_name=display_name,
        password_hash=passwords.hash_password(password),
    )
    secret = _attach_totp(session, user)
    if status == "ACTIVE":
        users.activate(session, user)
    else:
        user.status = status
        session.flush()
    return TestUser(user, password, secret)


def make_admin(session: Session, *, permissions: tuple[str, ...] = PERMISSIONS,
               login: str | None = None, password: str = DEFAULT_PASSWORD) -> TestUser:
    admin = users.create_admin(
        session, login_identifier=login or _unique_login("admin"), display_name="Test Admin",
        password_hash=passwords.hash_password(password),
    )
    if permissions:
        users.grant_permissions(session, admin, permissions)
    secret = _attach_totp(session, admin)
    return TestUser(admin, password, secret)


def make_merchant_client(session: Session, *, seller: User,
                         status: str = "ACTIVE") -> tuple[MerchantClient, str]:
    secret = security.new_token(32)
    client = MerchantClient(client_id=f"mc_test_{uuid.uuid4().hex[:10]}",
                            secret_hash=security.hash_secret(secret), name="Test Merchant",
                            bound_seller_id=seller.id, status=status)
    session.add(client)
    session.flush()
    return client, secret


def make_escrow(
    session: Session,
    *,
    buyer: TestUser | None = None,
    seller: TestUser | None = None,
    state: str = "AWAITING_SELLER",
    transaction_type: str = "GOODS",
    amount_vnd: int = 1_500_000,
    merchant_client: MerchantClient | None = None,
    funding_provider: str = "BANK",
) -> Escrow:
    """Create an escrow through B1, then (test-only) move it straight to ``state``.

    Forcing the state bypasses the state machine on purpose so later phases can set up
    preconditions; the production code path never does this (architecture test).
    """
    buyer = buyer or make_user(session, display_name="Buyer")
    seller = seller or make_user(session, display_name="Seller")
    escrow = escrow_service.create_escrow(
        session, buyer_id=buyer.id, seller_login=seller.login,
        transaction_type=transaction_type, amount_vnd=amount_vnd,
        deliverable_description="Deliver 10 handmade ceramic cups",
        acceptance_criteria="All cups intact and matching the photos",
        actor_type="MERCHANT" if merchant_client else "USER",
        actor_id=merchant_client.id if merchant_client else buyer.id,
        merchant_client_id=merchant_client.id if merchant_client else None,
    )
    if state != "AWAITING_SELLER":
        force_state(session, escrow, state, funding_provider=funding_provider)
    return escrow


def force_state(session: Session, escrow: Escrow, state: str, *,
                funding_provider: str = "BANK") -> Escrow:
    """Test-only precondition setup (see make_escrow)."""
    from app.core import clock

    if state != "AWAITING_SELLER":
        terms = escrow_repository.terms_of(session, escrow.id)
        if terms is not None and terms.locked_at is None:
            terms.locked_at = clock.now()
    if state in FUNDED_STATES and escrow.funding_source_ref is None:
        escrow.funding_provider = funding_provider
        if funding_provider == "BANK":
            escrow.funding_source_ref = users.payout_destination(session, escrow.buyer_id
                                                                 ).account_ref
        else:
            escrow.funding_source_ref = "SIM-GW-TOK-" + uuid.uuid4().hex[:16]
    if state == "CANCELLED":
        escrow.cancel_reason = escrow.cancel_reason or "test cancellation"
    escrow.state = state
    session.flush()
    return escrow


def make_notification(
    session: Session,
    *,
    recipient_id: uuid.UUID | None = None,
    message: str = "test notification",
    type: str = "ESCROW_STATE_CHANGED",  # noqa: A002
) -> Notification:
    if recipient_id is None:
        recipient_id = make_user(session).id
    return notification_service.create(
        session, recipient_id=recipient_id, type=type, message=message
    )


def current_code(secret: str) -> str:
    return mfa.code_for_step(secret, mfa.current_step())


def login(client: TestClient, test_user: TestUser) -> str:
    """Complete both login steps; returns the CSRF token (cookies stay in ``client``).

    TOTP replay protection allows one login per 30 s step per user; tests that log the
    same user in twice must advance the frozen clock between logins.
    """
    r = client.post("/api/v1/auth/login",
                    json={"login_identifier": test_user.login, "password": test_user.password})
    assert r.status_code == 200, r.text
    r = client.post("/api/v1/auth/login/mfa",
                    json={"challenge_token": r.json()["challenge_token"],
                          "code": current_code(test_user.totp_secret)})
    assert r.status_code == 200, r.text
    return client.cookies["eps_csrf"]


# ----------------------------------------------------------------------------- payments

def principal_for(test_user: TestUser):
    from app.core.principals import HumanPrincipal

    return HumanPrincipal(user_id=test_user.id, role=test_user.user.role,
                          login_identifier=test_user.login, display_name="t",
                          session_id=uuid.uuid4())


def start_funding(session: Session, escrow: Escrow, buyer: TestUser, provider: str = "BANK"):
    """Run B3 through the real service (escrow must be AWAITING_FUNDING). Returns attempt."""
    from app.modules.payments import repository as payments_repository

    _, attempt_id = escrow_service.fund(session, escrow.id, principal_for(buyer), provider, True)
    session.flush()
    return payments_repository.get(session, attempt_id)


def result_for(attempt, status: str, *, channel: str = "CALLBACK", message_id: str | None = None,
               valid: bool = True, **overrides):
    """A provider result that matches ``attempt`` unless overridden."""
    from app.modules.payments.providers.base import VerifiedProviderResult

    source = None
    if attempt.kind == "FUNDING" and status == "SUCCEEDED":
        source = attempt.counterparty_ref or "SIM-GW-TOK-0123456789abcdef"
    values = dict(
        provider=attempt.provider, channel=channel,
        provider_message_id=message_id or str(uuid.uuid4()), signature_valid=valid,
        eps_reference=attempt.reference, provider_ref=f"FAKE-{attempt.reference}",
        kind=attempt.kind, status=status, amount_vnd=attempt.amount_vnd, currency="VND",
        counterparty_ref=attempt.counterparty_ref, source_ref=source,
        failure_code="SIMULATED" if status == "FAILED" else None, raw_payload={"t": 1},
    )
    values.update(overrides)
    return VerifiedProviderResult(**values)


# ----------------------------------------------------------------------------- evidence samples

PDF_BYTES = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\ntrailer << >>\n%%EOF\n"
PNG_BYTES = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
             b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00\x00"
             b"\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82")
JPEG_BYTES = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"
TEXT_BYTES = b"Delivered to the front desk at 10:00. Signed by Ms. Lan."
EXE_BYTES = b"MZ\x90\x00\x03\x00\x00\x00\x04\x00\x00\x00\xff\xff\x00\x00" + b"\x00" * 64


def record_delivery_via_service(session: Session, escrow: Escrow, seller: TestUser,
                                files: list[tuple[str, bytes]] | None = None):
    from app.modules.delivery import service as delivery_service

    description, validated = delivery_service.validate_upload("Delivered as agreed",
                                                              files or [])
    return delivery_service.record_delivery(session, escrow.id, principal_for(seller),
                                            description, validated)


# ----------------------------------------------------------------------------- disputes

def admin_principal(test_user: TestUser, permissions=("DISPUTE_RESOLVE",)):
    from app.core.principals import HumanPrincipal

    return HumanPrincipal(user_id=test_user.id, role=test_user.user.role,
                          login_identifier=test_user.login, display_name="admin",
                          session_id=uuid.uuid4(), permissions=frozenset(permissions))


def open_dispute_via_service(session: Session, escrow: Escrow, opener: TestUser,
                             reason: str = "Not as described",
                             explanation: str | None = None,
                             files: list[tuple[str, bytes]] | None = None):
    from app.modules.disputes import service as disputes_service

    cleaned, text, validated = disputes_service.validate_opening(reason, explanation,
                                                                 files or [])
    dispute = disputes_service.open_dispute(session, escrow.id, principal_for(opener),
                                            cleaned, text, validated)
    session.flush()
    return dispute


def add_dispute_evidence_via_service(session: Session, dispute, author: TestUser,
                                     explanation: str = "More proof",
                                     files: list[tuple[str, bytes]] | None = None):
    from app.modules.disputes import service as disputes_service

    text, validated = disputes_service.validate_evidence(explanation, files or [])
    evidence = disputes_service.add_evidence(session, dispute.id, principal_for(author), text,
                                             validated)
    session.flush()
    return evidence
