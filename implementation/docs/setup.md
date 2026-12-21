# Setup

> Academic simulation: synthetic data only, no real money or providers.

## 1. With Docker (recommended)

**Requirements:** Docker with the compose plugin, `curl`, `python3`.

```bash
scripts/smoke.sh
```

The script does the following, and exits non-zero on the first failure:
1. Creates `backend/.env` and `mock_providers.env` with generated, matching secrets, using
   `scripts/init_env.py` (existing files are never overwritten).
2. Builds and starts `db`, `backend`, `mock-providers` and `frontend`.
3. Waits for the healthchecks and verifies:
   - API readiness;
   - simulated providers' health;
   - frontend and Simulator pages;
   - the API proxy;
   - 401 on protected routes;
   - `alembic current` = head.
4. Seeds an Admin, registers a Seller through the API with real TOTP enrolment, and seeds a
   Merchant client bound to that Seller. The secrets are printed once.

When it passes, these are available:
- EPS app: <http://localhost:5173>
- Simulator console: <http://localhost:5173/simulator.html>
- API docs: <http://localhost:8000/api/docs>

> **Status:** the Docker files and `smoke.sh` were reviewed and corrected but have **not yet
> been run on a machine with Docker**: the development machine has none. Everything else below
> was verified on the native setup. See
> [quickstart-results.md](../specs/001-eps-mvp-escrow/quickstart-results.md).

## 2. Without Docker (native; verified)

**Requirements:** Python 3.12, Node 20+, PostgreSQL 16.

1. **Create the databases:**

   ```bash
   psql -U postgres -f docker/postgres-init/01-create-databases.sql
   ```

2. **Install and configure the backend:**

   ```bash
   cd backend
   python -m venv .venv && .venv/Scripts/pip install -e ".[dev]"   # Linux/macOS: .venv/bin/pip
   ```

   Create `backend/.env` and `mock_providers.env` (for example with
   `python ../scripts/init_env.py`), then change the hostnames from Docker's `db`,
   `mock-providers` and `backend` to `localhost`:
   - `DATABASE_URL`, `TEST_DATABASE_URL`, `MOCK_TEST_DATABASE_URL` → `@localhost:5432/...`
   - `MOCK_BANK_BASE_URL`, `MOCK_GATEWAY_BASE_URL` → `http://localhost:8100/...`
   - `EPS_CALLBACK_BASE_URL` → `http://localhost:8000/api/v1/provider-callbacks`
   - `EVIDENCE_STORAGE_DIR` → a writable local folder, e.g. `../data/evidence`
   - `MOCK_DATABASE_URL` in `mock_providers.env` → `@localhost:5432/eps_mock`

3. **Migrate the database:**

   ```bash
   alembic upgrade head
   ```

4. **Start three processes:**

   ```bash
   uvicorn app.main:app --port 8000                      # EPS backend (in backend/)
   uvicorn mock_providers.main:app --port 8100           # simulated providers (in backend/)
   cd frontend && npm ci && npx vite --port 5173         # EPS app + Simulator console
   ```

## 3. Pre-provisioning (operator CLI)

Privileged identities are never created through the web app.

```bash
python -m app.cli seed-admin --login admin@eps.local --name "Admin One"  # password + TOTP secret, shown once
python -m app.cli seed-merchant --name "Demo Marketplace" --seller-login seller@demo.local
python -m app.cli rotate-merchant-secret --client-id mc_...   # old secret stops working immediately
python -m app.cli disable-merchant --client-id mc_...
python -m app.cli list-merchants                              # never prints secrets
python -m app.cli reset-mfa --login someone@demo.local        # lost authenticator; revokes sessions
```

- **Docker:** prefix the commands with `docker compose exec backend`.
- **Seller first:** the Seller must already be registered and active before you seed a
  Merchant for it.
- **Demo codes:** `scripts/totp.py <secret|otpauth-uri> [--next]` prints the current
  authenticator code, standing in for an authenticator app.

## 4. Configuration (`backend/.env`)

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | — | EPS database (`postgresql+psycopg://…`) |
| `MFA_ENCRYPTION_KEY` | — | Fernet key that encrypts TOTP secrets at rest (**generate, keep secret**) |
| `SESSION_IDLE_MINUTES` / `SESSION_ABSOLUTE_HOURS` | 30 / 8 | Server session lifetime |
| `COOKIE_SECURE` | false | Set **true** behind HTTPS (adds `Secure` to session and CSRF cookies) |
| `CORS_ORIGINS` | `http://localhost:5173` | Comma-separated allowed origins |
| `LOGIN_LOCK_THRESHOLD` / `LOGIN_LOCK_MINUTES` | 5 / 15 | Lockout after consecutive failures |
| `EVIDENCE_STORAGE_DIR` | `/data/evidence` | Evidence files (content-addressed) |
| `EVIDENCE_MAX_FILE_MB` / `EVIDENCE_MAX_FILES` / `EVIDENCE_ALLOWED_TYPES` | 10 / 5 / pdf,png,jpeg,text | Upload limits |
| `MOCK_BANK_BASE_URL` / `MOCK_GATEWAY_BASE_URL` | — | Simulated provider endpoints |
| `PROVIDER_BANK_HMAC_SECRET` / `PROVIDER_GATEWAY_HMAC_SECRET` | — | Callback signing secrets; must equal `mock_providers.env` |
| `PROVIDER_DISPATCH_TIMEOUT_SECONDS` | 5 | A slower dispatch → attempt UNKNOWN |
| `PROVIDER_RESULT_WAIT_SECONDS` | 120 | PENDING with no result → UNKNOWN (sweeper) |
| `PROVIDER_NOT_FOUND_GRACE_SECONDS` | 30 | Extra wait before a NOT_FOUND status answer may mean FAILED |
| `RESULT_SWEEPER_ENABLED` / `RESULT_SWEEPER_INTERVAL_SECONDS` | true / 15 | Background result-wait sweeper |
| `PROVIDER_SIGNATURE_MAX_AGE_SECONDS` | 300 | Callback replay window |
| `EPS_CALLBACK_BASE_URL` | — | Where providers send callbacks |

`mock_providers.env` contains `MOCK_DATABASE_URL`, the two HMAC secrets and
`TIMEOUT_MODE_DELAY_SECONDS`, which is how long "never answer" mode delays a dispatch reply.

## 5. Deployment beyond localhost (TLS)

The stack serves plain HTTP for local demonstration. Any shared deployment must sit behind a
TLS-terminating reverse proxy (for example nginx or Caddy):
- **Proxy routes:** `/` and `/api/` → the services.
- **Cookies:** set `COOKIE_SECURE=true` and the public origin in `CORS_ORIGINS`.
- **Ports:** don't expose ports `8100` (simulated providers) or `5432` publicly.
- **Proxy headers:** the backend already starts with `--proxy-headers`, so the client scheme
  and address come from the proxy.
- **Frontend:** for production, build it (`npm run build`) and serve `dist/` statically
  instead of the dev server.
