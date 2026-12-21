# EPS — Escrow Payment System (Academic MVP)

> **Simulation only.** No real money, bank accounts or payment providers are used.

EPS holds a Buyer's payment until delivery is confirmed:
- **Escrows:** one Buyer, one Seller, one full VND amount, GOODS or SERVICES.
- **Release:** the money is released to the Seller after the Buyer accepts.
- **Refund:** the money is refunded to the original source by mutual agreement or by an Admin
  dispute decision.
- **Providers:** a simulated Partner Bank and Payment Gateway, with a tester console for
  choosing their outcomes.

## Quick start

```bash
scripts/smoke.sh        # Docker: build, start, verify and seed demo accounts
```

Then open the EPS app at <http://localhost:5173>, the Simulator console at
<http://localhost:5173/simulator.html> and the API docs at <http://localhost:8000/api/docs>.
For setup without Docker, see [docs/setup.md](docs/setup.md).

## Documentation

| Document | Contents |
|---|---|
| [docs/setup.md](docs/setup.md) | Docker and native setup, operator CLI, configuration, TLS deployment note |
| [docs/architecture.md](docs/architecture.md) | Containers, modules and dependency rules, command pattern, payment flow |
| [docs/state-transitions.md](docs/state-transitions.md) | Escrow, attempt, proposal, dispute and account state machines; provider outcome matrix |
| [docs/database.md](docs/database.md) | Tables, integrity backstops (indexes, CHECKs, triggers), locking, migration workflow |
| [docs/api.md](docs/api.md) | Principals, idempotency, pending (202) semantics, error codes, Merchant walkthrough, [Postman collection](docs/postman/eps-merchant.postman_collection.json) |
| [docs/testing.md](docs/testing.md) | Test suites, results (coverage, races, p95), requirement → test map |
| [specs/001-eps-mvp-escrow/](specs/001-eps-mvp-escrow/) | Specification, plan, data model, contracts, tasks, [quickstart](specs/001-eps-mvp-escrow/quickstart.md) and [its results](specs/001-eps-mvp-escrow/quickstart-results.md) |
| [docs/EPS_Report.pdf](docs/EPS_Report.pdf) | Original requirements report |
| [.specify/memory/constitution.md](.specify/memory/constitution.md) | Project principles |

## Layout

| Path | Contents |
|---|---|
| `backend/app` | FastAPI modular monolith (EPS API) |
| `backend/mock_providers` | Simulated Bank and Gateway service (separate database) |
| `backend/alembic` | Database migrations |
| `backend/tests` | Pytest suites (real PostgreSQL) |
| `frontend/` | React + TypeScript + Vite: EPS app and Simulator console (separate bundles) |
| `scripts/` | `smoke.sh`, `check.sh` (quality gate), `run_quickstart.py`, `init_env.py`, `totp.py` |
| `docker-compose.yml` | Local stack: db, backend, mock-providers, frontend |

## Quality gate

```bash
scripts/check.sh   # ruff, migration drift, 979 backend tests (99 % coverage, money modules ≥ 90 %),
                   # 1,300-race concurrency suite, 93 frontend tests, typecheck, build
```
