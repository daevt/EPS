# EPS MVP API Guide

> **Academic simulation.** No real money moves. The Bank and the Payment Gateway are
> simulated providers, and every response from the money-related endpoints says
> `"simulated": true`.

- Base URL: `http://localhost:8000/api/v1`
- Interactive docs (Swagger UI): `http://localhost:8000/api/docs`
- Machine-readable contract: `GET /api/v1/openapi.json`. Its operation IDs and security
  requirements match the design contract in
  `specs/001-eps-mvp-escrow/contracts/openapi.yaml`, and a test
  (`backend/tests/api/test_openapi_contract.py`) fails if the two drift apart.

## 1. Who can call what (principals)

| Principal | How it authenticates | Security scheme | Used for |
|---|---|---|---|
| Buyer, Seller, Admin (people) | Password, then a 6-digit authenticator code (TOTP), which creates a server-side session (`eps_session` cookie) | `humanSession` | Every `/auth`, `/escrows`, `/disputes`, `/files`, `/notifications` and `/admin` route |
| Merchant / marketplace client | HTTP Basic `client_id:client_secret` on **every** request | `merchantBasic` | Only `/merchant/escrows…` |
| Simulated Bank / Gateway | HMAC-SHA256 signature over `timestamp + "." + raw_body` | `providerSignature` | Only `/provider-callbacks/{bank\|gateway}` |

Rules worth knowing:

- **CSRF.** Every human `POST` must send header `X-CSRF-Token` with the value of the
  `eps_csrf` cookie set at login. Otherwise the request fails with 403 `CSRF_INVALID`.
- **Credentials are not interchangeable.** Merchant credentials never work on human routes
  or human login, and a human session never works on `/merchant` routes (401).
- **Admin permissions.** Each Admin route checks its own permission: `DISPUTE_RESOLVE`,
  `POLICY_MANAGE`, `ANALYTICS_VIEW`, `AUDIT_VIEW` or `RECONCILE`. A missing permission gives
  403 `PERMISSION_REQUIRED`, and the denial is audited. Every `/admin` read also writes one
  `ADMIN_VIEWED` audit row.
- **Ownership.** An escrow, dispute or file you are not allowed to see returns **404**
  (never 403), so its existence is not disclosed. The denial is audited as `ACCESS_DENIED`.

### Merchant credential lifecycle (operator CLI; there is no in-app UI)

```bash
python -m app.cli seed-merchant --name "Demo Marketplace" --seller-login seller@demo.local
python -m app.cli rotate-merchant-secret --client-id mc_...   # new secret shown once; old one stops working immediately
python -m app.cli disable-merchant --client-id mc_...         # every later request -> 401
python -m app.cli list-merchants                              # never prints secrets
```

## 2. Idempotency (`Idempotency-Key`)

Every state-changing request needs an `Idempotency-Key` header of 8–128 characters. Generate
one key per user action, and resend the **same** key when you retry that action, for
example after a timeout.

| Situation | Result |
|---|---|
| Header missing or wrong length | 422 `IDEMPOTENCY_KEY_REQUIRED` / `IDEMPOTENCY_KEY_INVALID` |
| First use | The request runs; status and body are stored |
| Same key, same request content | The **stored** status and body are returned, with header `Idempotent-Replayed: true`. Nothing runs again; no second payment is created |
| Same key, different content | 409 `IDEMPOTENCY_KEY_REUSED` |

Keys are scoped per actor and per operation. Each Merchant client has its own key space, so
two clients may use the same key without conflict.

## 3. Pending results (HTTP 202) and payment status

Funding (`POST /escrows/{id}/funding`), release (`POST /escrows/{id}/release`), accepting a
refund, an Admin dispute decision and an Admin retry each work in two steps. First the
payment attempt is saved (and the payout reserved); only after that is the simulated
provider called. These endpoints therefore answer **202**: *accepted, result pending*.

- The escrow then shows `FUNDING_PENDING`, `RELEASE_PENDING` or `REFUND_PENDING`, plus
  `payment_status.current_attempt.reference`. That reference is what an Admin uses to query
  the provider.
- The final result arrives later, through the provider's signed callback or an Admin status
  query.
- A timeout or an unclear answer becomes `UNKNOWN`, **never** a failure. The escrow stays
  pending and the payout stays locked to its direction.
- No route lets anyone mark a payment as successful or switch a payout's direction.

Merchant clients see the same information in the minimal `pending_query_reference` field.

## 4. Errors (RFC 9457 `application/problem+json`)

Every error has this shape:

```json
{"type": "https://eps.local/problems/payout-reserved", "title": "Conflict", "status": 409,
 "code": "PAYOUT_RESERVED", "correlation_id": "6f1c…", "detail": "…", "errors": [ … ]}
```

Branch on `code`, which is stable; `detail` is human-readable text that may change. Quote
`correlation_id` when reporting a problem, because it is the request id recorded in the
audit trail.

| HTTP | Codes |
|---|---|
| 400 | `MFA_INVALID` (during sign-up enrolment), `ENROLLMENT_INVALID`, `ENROLLMENT_EXPIRED` |
| 401 | `UNAUTHENTICATED`, `INVALID_CREDENTIALS`, `CHALLENGE_INVALID`, `MFA_INVALID` (at login), `MERCHANT_UNAUTHENTICATED` |
| 403 | `CSRF_INVALID`, `ROLE_REQUIRED`, `PERMISSION_REQUIRED`, `ADMIN_NOT_PARTICIPANT`, `NOT_BUYER`, `NOT_SELLER`, `NOT_PROPOSER`, `SELF_APPROVAL`, `SELLER_NOT_BOUND` |
| 404 | `NOT_FOUND`: unknown, or not visible to you |
| 405 | `METHOD_NOT_ALLOWED`, e.g. any attempt to modify audit events |
| 409 | **Lifecycle:** `INVALID_STATE`, `PAYOUT_RESERVED`, `BLOCKED_BY_DISPUTE`, `BLOCKED_BY_PROPOSAL`, `FUNDING_UNRESOLVED`, `EVIDENCE_NOT_SATISFIED`<br>**Payments:** `ATTEMPT_ACTIVE`, `NO_FUNDING_SOURCE`, `RETRY_NOT_ALLOWED`, `FUNDING_ALREADY_SUCCEEDED`, `PAYOUT_ALREADY_SUCCEEDED`<br>**Refunds and disputes:** `PROPOSAL_PENDING`, `PROPOSAL_NOT_PENDING`, `DISPUTE_EXISTS`, `DISPUTE_CLOSED`, `DISPUTE_RESOLVED`, `STALE_EVIDENCE_REVISION`<br>**Admin and other:** `STALE_POLICY_VERSION`, `IDEMPOTENCY_KEY_REUSED`, `IDENTIFIER_UNAVAILABLE` |
| 413 | `FILE_TOO_LARGE`: over 10 MB per file |
| 422 | **Request format:** `VALIDATION_FAILED` (with `errors[]`), `IDEMPOTENCY_KEY_REQUIRED`, `IDEMPOTENCY_KEY_INVALID`, `INVALID_CURSOR`, `INVALID_FILTER`, `INVALID_INTERVAL`<br>**Escrow terms:** `INVALID_AMOUNT`, `INVALID_TRANSACTION_TYPE`, `INVALID_TERMS`, `TERMS_NOT_CONFIRMED`, `INVALID_PROVIDER`, `UNKNOWN_BUYER`, `UNKNOWN_SELLER`, `SELF_TRADE`, `ADMIN_PARTY`<br>**Evidence and reasons:** `EVIDENCE_REQUIRED`, `TOO_MANY_FILES`, `FILE_TYPE_NOT_ALLOWED`, `EMPTY_FILE`, `INVALID_EXPLANATION`, `REASON_REQUIRED`, `INVALID_OUTCOME`<br>**Accounts:** `PASSWORD_TOO_SHORT`, `PASSWORD_TOO_LONG` |
| 423 | `ACCOUNT_LOCKED`: 15 minutes after 5 consecutive failed logins |
| 503 | `TEMPORARILY_UNAVAILABLE`, `DATABASE_UNAVAILABLE`. No data is guessed or invented |

Unknown request fields are rejected with 422. This is how the API rules out fees, partial
amounts, splits, extra roles or any other setting outside the MVP.

## 5. Merchant API walkthrough: B1.API and U4.API (quickstart V14)

**Before you start:** the stack is running, a Seller `seller@demo.local` and a Buyer
`buyer@demo.local` are active, and a Merchant client is bound to that Seller (see the
`seed-merchant` command in §1).

### 5.1 Swagger

1. Open `http://localhost:8000/api/docs` and click **Authorize**.
2. Under **merchantBasic**, enter the `client_id` as username and the `client_secret` as
   password.
3. Call `POST /api/v1/merchant/escrows` (`merchantCreateEscrow`) with header
   `Idempotency-Key: demo-order-0001` and this body:

   ```json
   {"buyer_login_identifier": "buyer@demo.local", "transaction_type": "GOODS",
    "amount_vnd": 2500000, "deliverable_description": "1 handmade lamp",
    "acceptance_criteria": "Works and matches the photos"}
   ```

   **Expect 201**, with exactly these fields:

   ```json
   {"reference": "ESC-…", "state": "AWAITING_SELLER", "transaction_type": "GOODS",
    "amount_vnd": 2500000, "pending_query_reference": null,
    "created_at": "…", "updated_at": "…", "simulated": true}
   ```

   The Seller is always the client's bound Seller. Sending a different
   `seller_login_identifier` gives 403 `SELLER_NOT_BOUND`. Fields such as `state` or
   `funded` give 422.
4. Send the same request again with the same key. You get the same body and
   `Idempotent-Replayed: true`. Change the amount but keep the key: 409
   `IDEMPOTENCY_KEY_REUSED`.
5. Call `GET /api/v1/merchant/escrows/{reference}` (`merchantGetEscrow`). Expect 200 with the
   same minimal status. It never contains evidence, dispute, audit or personal data.
6. Call `GET` with another client's reference, or with the reference of an escrow the Seller
   joined in the web app. **Expect 404.**
7. Call `GET /api/v1/merchant/escrows?limit=20` (`merchantListEscrows`). It returns only this
   client's escrows, newest first. If more exist, the next page's cursor comes back in the
   `X-Next-Cursor` response header; pass it as `?cursor=`.
8. Try to log in at `POST /api/v1/auth/login` using the client id and secret. **Expect 401**:
   Merchant credentials are not human accounts.

The Merchant only **creates and tracks** escrows. The real Seller accepts the terms (S1), and
the real Buyer funds and releases (B3, B4) with password and authenticator code. Reading
status never triggers a payment or any other action.

### 5.2 Postman

Import `docs/postman/eps-merchant.postman_collection.json`, then set the collection
variables:

- `baseUrl`: `http://localhost:8000/api/v1`
- `clientId`, `clientSecret`: from `seed-merchant`
- `buyerLogin`: the Buyer's login

The collection uses Basic auth and generates a fresh `Idempotency-Key` for each create. The
**Create** request stores the returned `reference` in `escrowReference`, which the **Get**
request then uses.

## 6. Other endpoint groups (see Swagger for request and response schemas)

| Group | Endpoints |
|---|---|
| Accounts | `POST /auth/register`, `/auth/register/verify-mfa`, `/auth/login`, `/auth/login/mfa`, `/auth/logout`, `GET /auth/me` |
| Escrows (U4, B1–B4, S1–S2) | `GET/POST /escrows`, `GET /escrows/{id}`, `POST …/seller-response`, `…/cancel`, `…/funding`, `…/delivery` (multipart), `…/release` |
| Refunds (U7/U8) | `POST /escrows/{id}/refund-proposals`, `…/{pid}/withdraw`, `…/{pid}/response` |
| Disputes (U5/U6) | `POST /escrows/{id}/dispute` (multipart), `GET /disputes/{id}`, `POST /disputes/{id}/evidence` (multipart) |
| Files | `GET /files/{id}`: the escrow's parties, and Admins with `DISPUTE_RESOLVE` |
| Notifications | `GET /notifications`, `POST /notifications/{id}/read` |
| Admin (A1–A5) | `/admin/disputes…`, `/admin/policy…`, `/admin/analytics`, `/admin/audit-events`, `/admin/payment-attempts…`, `/admin/reconciliation-flags` |

**Evidence uploads.** Up to 5 files per submission, each at most 10 MB, of type PDF, PNG,
JPEG or plain text. The type is detected from the file's **content**, not its name. One
invalid file rejects the whole submission.
