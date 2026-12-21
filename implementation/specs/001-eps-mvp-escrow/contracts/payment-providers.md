# Contract: Payment Provider Adapters and Mock Providers

**Feature**: `001-eps-mvp-escrow` | Related: [data-model.md §8.3](../data-model.md),
[research.md R3–R5](../research.md), spec FR-020 – FR-031

All providers are **simulated**. No real bank or gateway is ever called.

---

## 1. Component diagram

```mermaid
flowchart LR
    subgraph EPS["EPS backend (app)"]
        PS[payments.service<br/>initiate funding / release / refund / retry]
        CS[payments.confirmation<br/>PaymentConfirmationService]
        CB[provider-callbacks router<br/>HMAC verify]
        A5[admin A5 router<br/>status-query]
        BA[BankAdapter]
        GA[GatewayAdapter]
        ESM[escrow.EscrowStateMachine]
        PS --> BA & GA
        A5 --> BA & GA
        BA & GA -->|VerifiedProviderResult| CS
        CB -->|VerifiedProviderResult| CS
        CS --> ESM
    end
    subgraph MOCK["mock-providers service"]
        MB[Bank mock API]
        MG[Gateway mock API]
        MC[Control API]
        MS[(eps_mock DB)]
        MB & MG & MC --> MS
    end
    SIM[Simulator UI<br/>simulator.html] --> MC
    BA -- "POST /bank/instructions<br/>GET /bank/instructions/{ref}" --> MB
    GA -- "POST /gateway/instructions<br/>GET /gateway/instructions/{ref}" --> MG
    MB & MG -- "signed callback" --> CB
```

Rules:

- Adapters verify signatures **before** handing a result to the confirmation service;
  only authenticated messages participate in message-id deduplication.
- Adapters translate HTTP ↔ domain objects only. They have **no database session** and cannot
  read or write any EPS table.
- `PaymentConfirmationService` is the only component that finalizes attempts and calls the
  escrow state machine for T7, T8, T14 and T15.
- Release instructions are only ever sent through `BankAdapter`. Refund instructions use the
  adapter of the escrow's `funding_provider`.

---

## 2. Adapter interface (Python, backend `app/modules/payments/providers/base.py`)

```python
class ProviderKind(StrEnum): FUNDING = "FUNDING"; RELEASE = "RELEASE"; REFUND = "REFUND"

@dataclass(frozen=True)
class PaymentInstruction:
    eps_reference: str            # payment_attempts.reference — provider-side idempotency key
    kind: ProviderKind
    amount_vnd: int
    currency: Literal["VND"]
    counterparty_ref: str | None  # see data-model payment_attempts.counterparty_ref
    callback_url: str

@dataclass(frozen=True)
class DispatchOutcome:
    status: Literal["ACCEPTED", "UNKNOWN"]   # UNKNOWN on timeout / connection error / 5xx / bad reply
    provider_ref: str | None
    detail: str | None

@dataclass(frozen=True)
class VerifiedProviderResult:
    provider: Literal["BANK", "GATEWAY"]
    channel: Literal["CALLBACK", "STATUS_QUERY"]
    provider_message_id: str | None
    signature_valid: bool
    eps_reference: str
    provider_ref: str | None
    kind: ProviderKind
    status: Literal["PENDING", "SUCCEEDED", "FAILED", "NOT_FOUND"]
    amount_vnd: int | None
    currency: str | None
    counterparty_ref: str | None
    source_ref: str | None
    raw_payload: dict

class PaymentProviderPort(Protocol):
    provider: Literal["BANK", "GATEWAY"]
    supported_kinds: frozenset[ProviderKind]     # Bank: all three; Gateway: FUNDING, REFUND
    def dispatch(self, instruction: PaymentInstruction) -> DispatchOutcome: ...
    def query_status(self, eps_reference: str) -> VerifiedProviderResult | QueryUnavailable: ...
    def verify_callback(self, headers: Mapping[str, str], raw_body: bytes) -> VerifiedProviderResult: ...
```

`BankAdapter` and `GatewayAdapter` are separate classes implementing the port (separate base
URLs, separate HMAC secrets). `FakeProviderAdapter` implements the same port in memory for unit
tests. Calling `dispatch` with an unsupported kind raises before any HTTP call.

---

## 3. Mock provider HTTP API (`mock-providers` service, port 8100)

Base paths: `/bank` and `/gateway` (identical shapes).

| Method | Path | Purpose |
|---|---|---|
| POST | `/{provider}/instructions` | Receive instruction. Idempotent on `eps_reference` (a repeat returns the same `provider_ref`). Normally replies `202 {provider_ref, status: "PENDING"}`; in `TIMEOUT` dispatch mode it stores the instruction then sleeps past EPS's timeout. |
| GET | `/{provider}/instructions/{eps_reference}` | Authoritative status (signed body): `PENDING`, `SUCCEEDED`, `FAILED`, or signed `404 NOT_FOUND`. Answering `NOT_FOUND` **records a tombstone**: any later `POST …/instructions` with that `eps_reference` returns `409 REFERENCE_VOIDED` and is never executed (spec FR-032). |

Instruction body: `{eps_reference, kind, amount_vnd, currency, counterparty_ref, callback_url}`.

Source references produced on FUNDING success:
- Bank: `source_ref` = the instruction's `counterparty_ref` (Buyer's simulated account).
- Gateway: `source_ref` = generated token `SIM-GW-TOK-<16 hex>`, stable per instruction.

### Callback and signed responses

Headers on callbacks and status-query responses:

```text
X-Provider-Message-Id: <uuid, unique per message; a resend reuses the same id>
X-Provider-Timestamp: <unix seconds>
X-Provider-Signature: hex(HMAC_SHA256(secret_for_provider, timestamp + "." + raw_body))
```

EPS rejects timestamps older than 5 minutes (replay window) and records the message with
`outcome = UNAUTHENTICATED`. Body = `ProviderResult` in [openapi.yaml](openapi.yaml).

### Control API (used only by the Simulator UI and tests)

| Method | Path | Effect |
|---|---|---|
| GET | `/control/instructions?provider=&status=` | List instructions awaiting or holding a result |
| PUT | `/control/providers/{provider}/dispatch-mode` | `{mode: "NORMAL" \| "TIMEOUT"}` |
| POST | `/control/instructions/{id}/succeed` | Set SUCCEEDED; send callback now (unless `?hold=true`) |
| POST | `/control/instructions/{id}/fail` | Set FAILED (no money moved); send callback (unless held) |
| POST | `/control/instructions/{id}/keep-pending` | Send a non-final PENDING callback |
| POST | `/control/instructions/{id}/deliver-held` | Send the held callback now (late callback) |
| POST | `/control/instructions/{id}/resend` | Resend the last callback with the same message id (duplicate) |
| POST | `/control/instructions/{id}/resend-new-id` | Resend the same result with a new message id (duplicate at business level) |
| POST | `/control/instructions/{id}/send-mismatch` | Send a SUCCEEDED callback with amount + 1 (mismatch test) |
| POST | `/control/instructions/{id}/send-contradiction` | Send the opposite final status after a final result |

The control API is unauthenticated on the local Docker network and is **not** exposed by the
EPS backend or reachable through EPS endpoints. The Simulator page is labelled
"Simulated Provider Console — not part of EPS".

---

## 4. Outcome → EPS behaviour matrix

| Scenario | Provider behaviour | EPS attempt | EPS escrow | Spec AC |
|---|---|---|---|---|
| Success | `succeed` | SUCCEEDED | FUNDING_PENDING→HELD / RELEASE_PENDING→RELEASED / REFUND_PENDING→REFUNDED | P1-AC1, P2-AC1, P3-AC1 |
| Confirmed failure | `fail` | FAILED | Funding → AWAITING_FUNDING; payout → unchanged (locked) | P1-AC2, P2-AC2 |
| Still processing | `keep-pending` | PENDING (NON_FINAL) | unchanged | AS-11 |
| Timeout | dispatch-mode `TIMEOUT` | UNKNOWN | unchanged; no cancel, no new attempt | P1-AC3, P2-AC3 |
| Late callback | `succeed?hold=true` → `deliver-held` after UNKNOWN | UNKNOWN→SUCCEEDED once | as success | P1-AC4, P2-AC4 |
| Duplicate callback | `resend` / `resend-new-id` | unchanged (DUPLICATE) | unchanged | P1-AC5 |
| Mismatch | `send-mismatch` | unchanged; flag MISMATCH | unchanged | P1-AC6, P2-AC5 |
| Contradiction | `send-contradiction` after final | unchanged; flag CONTRADICTION | unchanged | P1-AC7 |
| Bad signature | callback with wrong secret | n/a; flag UNAUTHENTICATED | unchanged | P1-AC6 |
| Query, never received (attempt older than timeout + grace) | status query → 404, reference voided | FAILED (confirmed no movement) | funding → AWAITING_FUNDING; payout → retry allowed | A5-AC3/AC4, FR-032 |
| Query, never received (attempt younger than timeout + grace) | status query → 404 | unchanged (NON_FINAL) | unchanged | FR-032 |
| Late original instruction after NOT_FOUND | dispatch arrives after tombstone | rejected `409 REFERENCE_VOIDED`; no money moves | unchanged | FR-032 |
| Accepted, never answered | no callback within result-wait period | PENDING → UNKNOWN (sweeper) | unchanged | FR-026, AS-6 |
| Forged callback reusing a real message id | bad signature | real later message still applied (forged one stored with NULL id) | per real result | analysis H1 |
| Query unavailable | mock down / timeout | unchanged | unchanged | A5-AC2 |
| Callback ∥ A5 query | both at once | exactly one APPLIED, other DUPLICATE | one transition | P1-AC9, A5-AC7 |
