# Week 3 – Changes Needed for the Help Desk Project

**Starting point:** a CLI app (`main.py`) with raw `asyncpg` queries, `async_intake.py`, a Postgres compose file in `db/`, and tests that need a live seeded DB. There is no HTTP API, no users, no auth, no CI and no app container.

**Goal:** turn it into a layered FastAPI service with auth, roles, ownership checks, tests, Docker and CI. Reuse the existing SQL and the async intake logic.

---

## 0. Decisions to make first
- [x] Web framework: **FastAPI** (keeps `asyncpg` and async intake working)
- [x] Roles: `admin` (everything, including serve/assign and team stats) and `member` (create tickets, see and resolve only their own)
- [x] Ownership rule: a ticket belongs to the user who created it (`tickets.created_by`)
- [x] Keep `main.py` CLI? Either delete it or keep it as a thin client. Recommended: delete it and move its logic into services. Done: kept as a thin operator CLI in `app/cli.py`.

---

## 1. Restructure into layers (SOLID, repository, service, DI)

Target layout:
```
help_desk_app/
├── app/
│   ├── main.py              # FastAPI app, router registration, CORS, rate limiter
│   ├── core/                # config.py (env settings), security.py (hash + JWT), deps.py (DI)
│   ├── routers/             # auth.py, tickets.py, admin.py  (HTTP only)
│   ├── services/            # auth_service.py, ticket_service.py, intake_service.py  (business rules)
│   ├── repositories/        # user_repo.py, ticket_repo.py, event_repo.py  (SQL only)
│   ├── schemas/             # Pydantic request/response models
│   └── intake/              # channel fetchers (strategy pattern)
├── db/                      # schema.sql, seed.sql, migrations
├── tests/{unit,integration}/
├── Dockerfile
├── docker-compose.yml       # moved to the project root
├── .github/workflows/ci.yml
└── .env.example
```

- [x] Create the folders above and move code out of `main.py` and `async_intake.py`
- [x] **Repositories:** move every SQL string from `main.py` into `ticket_repo`, `event_repo` and `user_repo` (they take a connection and return plain data)
- [x] **Services:** move the rules into `ticket_service` (create, serve, resolve, list, stats). These include the "only open tickets can be served" and "audit event written in the same transaction" rules.
- [x] **Routers:** thin handlers that parse input, call a service and return a schema. They hold no SQL and no business rules.
- [x] **Dependency injection:** provide the pool, repos and services through `Depends()` (no global pool, no `DB_DSN` import inside functions)
- [x] **Strategy pattern:** turn the email/chat/phone fetchers in `async_intake.py` into interchangeable `ChannelFetcher` classes behind one interface
- [x] **Factory:** a `build_fetchers()` or `get_service()` factory that wires the strategies and services
- [x] **Transaction handling:** services own the transaction boundary (create, serve and resolve each run in one transaction with their audit event)
- [x] Fix the **duplicate `undo_stack.append`** in `system.py` (`resolve_ticket` appends the record twice). Cover it with a test, or delete the in-memory class if it is no longer used.
- [x] **Lab 1 write-up:** a `REFACTOR_NOTES.md` listing each change as before → after → SOLID principle

---

## 2. Database changes

- [x] Add `users` table: `id`, `email` (unique), `password_hash`, `role` (`CHECK role IN ('admin','member')`), `is_active`, `created_at`
- [x] Add `tickets.created_by INTEGER REFERENCES users(id)` and index it
- [x] Add `refresh_tokens` (or a stored token-jti) table: `id`, `user_id`, `token_hash`, `expires_at`, `revoked_at`
- [x] Update `ticket_events.event_type` CHECK if you add new events Not needed: no new event types.
- [ ] Seed one admin and two members for dev and tests (never ship default passwords to prod)
- [x] Put changes in `schema.sql` (or numbered migrations) so a fresh `docker compose up` builds everything
- [x] Backfill existing seeded tickets (`created_by` NULL for legacy rows, or assign to the seed admin) Done: legacy rows stay NULL, visible to admins only.

---

## 3. Authentication

- [x] Hash passwords with bcrypt or argon2 (`passlib` or `argon2-cffi`). Never store plain text.
- [x] `POST /auth/signup`: validate email and password strength, reject duplicates, default role `member`
- [x] `POST /auth/login`: return an access token (about 15 min) and a refresh token (about 7 days)
- [x] `POST /auth/refresh`: rotate the refresh token and revoke the old one
- [x] `POST /auth/logout`: revoke the refresh token
- [x] `get_current_user` dependency: decode the JWT, check expiry and signature, and return **401** for a missing, invalid or expired token
- [x] `GET /users/me`
- [x] Secrets (`JWT_SECRET`, token lifetimes, DB URL) come from env vars via `core/config.py`. No hardcoded `postgres:password` in code.
- [x] Use identical error messages for "wrong email" and "wrong password" (no user enumeration)

---

## 4. Authorization and API security

**Endpoint plan**

| Endpoint | Anonymous | Member | Admin |
| :--- | :--- | :--- | :--- |
| `POST /auth/signup`, `/auth/login` | allow | allow | allow |
| `GET /tickets` (list) | 401 | own only | all |
| `POST /tickets` | 401 | allow | allow |
| `GET /tickets/{id}` | 401 | own only (else **404**) | any |
| `POST /tickets/{id}/resolve` | 401 | own only | any |
| `POST /tickets/{id}/serve` (assign agent) | 401 | 403 | allow |
| `GET /tickets/{id}/events` | 401 | own only | any |
| `POST /admin/intake/run` | 401 | 403 | allow |
| `GET /admin/team-stats` | 401 | 403 | allow |

- [x] `require_role("admin")` dependency
- [x] Ownership check inside `ticket_service` (not in the router) so it cannot be skipped
- [x] Decide and document 403 vs 404 for another user's ticket (404 avoids leaking that it exists)
- [x] Pydantic request schemas with `extra="forbid"` (stops mass assignment, e.g. a member sending `role` or `agent_id`)
- [x] Response schemas that never include `password_hash`
- [x] Input validation: length limits on `issue`, positive ints for IDs, email format
- [x] CORS: explicit origin allowlist from config (no `*` with credentials)
- [x] Rate limiting on `/auth/login` and `/auth/signup` (small in-memory limiter)
- [x] Parameterized SQL everywhere (already true, keep it that way)
- [x] **OWASP API Top 10 check:** add a short table in the README (BOLA, broken auth, excessive data exposure, rate limiting, mass assignment, misconfiguration and so on) marking each as covered, not applicable or open

---

## 5. Testing (target ≥80% on `app/services`)

- [x] Add `pytest`, `pytest-asyncio`, `pytest-cov`, `httpx` to `requirements-dev.txt`
- [x] **Test DB:** a separate database (or schema) created from `schema.sql`, with tables truncated or rolled back between tests. Tests must never touch the 50,000-row dev data.
- [x] Remove the hardcoded-count assertions that depend on the seed (`== 2500`, `== 20`) from CI-run tests, or keep them as an optional "seed check" marker
- [x] Fixtures: `db_pool`, `client` (httpx `AsyncClient` with the app), `admin_user`, `member_a`, `member_b`, `auth_headers(user)`
- [x] **Unit tests (services, repos mocked):** create, serve, resolve, already-resolved, not-found, invalid agent, role checks, ownership checks
- [x] **Auth unit tests:** hash and verify, token create and decode, expired token, tampered token, wrong password
- [x] **Integration/API tests:** signup, login, refresh, logout, full ticket lifecycle with audit events
- [x] **Security tests:**
  - [x] no token → 401 on every protected route
  - [x] bad or expired token → 401
  - [x] member hitting admin routes → 403
  - [x] member A reading, resolving or listing member B's ticket → 403/404 and absent from lists
  - [x] member sending `role` or `agent_id` in a body is rejected or ignored
- [x] Keep and adapt the existing transaction rollback test and intake concurrency and fault-isolation tests
- [x] **Lab 2:** seed an ownership bug (remove the owner check in `_check_ownership`): 7 tests fail, restoring it makes all pass
- [ ] Practice finding that bug with the debugger (breakpoint in the dependency and service chain)
- [x] Coverage gate: `pytest --cov=app/services --cov-fail-under=80`

---

## 6. Docker and docker-compose

- [x] `Dockerfile`: `python:3.12-slim`, install requirements first (layer cache), copy the app, run as a non-root user, run `uvicorn`
- [x] `.dockerignore` (`__pycache__`, `.pytest_cache`, `.env`, `.git`)
- [x] Move or extend compose at the project root with two services: `db` (postgres with a healthcheck) and `api` (`depends_on: db: condition: service_healthy`)
- [x] DB credentials and `JWT_SECRET` via `.env` (commit `.env.example` only)
- [x] Auto-apply `schema.sql` (and seed) on first start
- [x] Decide what to do with the 50,000-row seed: kept as the default, since the database is healthy within seconds
- [x] Verify from a **fresh clone**: `cp .env.example .env && docker compose up --build`, then call `/docs`, sign up and log in

---

## 7. CI (GitHub Actions)

_Deferred for now. The Week 3 acceptance list still asks for it._

- [ ] `.github/workflows/ci.yml` on `pull_request` (and push to main)
- [ ] Postgres as a service container, with the schema loaded before tests
- [ ] Steps: checkout → setup-python (with pip cache) → install → **lint** (`ruff check`, optionally `ruff format --check`) → **tests with coverage gate**
- [ ] Add `ruff` config (`pyproject.toml`) and fix existing lint errors
- [ ] Branch protection on `main`: require the CI check, so a PR can't merge red
- [ ] Optional: a Docker build step to catch Dockerfile breakage

---

## 8. Documentation (update `README.md`)

- [x] Keep the existing Week 1 and 2 sections (ER diagram, benchmarks, async), but move the "How to Run" to the Docker-based flow
- [x] Add: architecture diagram (router → service → repository → DB)
- [x] Add: **auth flow diagram** (signup → hash → login → access + refresh → request → 401 → refresh → logout)
- [x] Add: role and endpoint matrix (from section 4)
- [x] Add: env var table, how to run tests and lint, how to run with docker compose
- [x] Add: OWASP API Top 10 table
- [x] Link `REFACTOR_NOTES.md`
- [ ] Add a CI status badge

---

## 9. Review and sign-off

- [ ] **Lab 3:** review two peer PRs with written comments (correctness, security, naming, tests)
- [ ] Open your own work as PRs (one per section above is ideal) so CI actually runs
- [ ] Rehearse the auth flow end to end, without notes
- [ ] Ask a peer to plant a bug and find it using tests and the debugger

---

## Acceptance (copy to your supervisor)

- [x] Signup and login with hashed passwords and JWT access and refresh tokens
- [x] Admin and member roles with ownership checks
- [x] Routers → services → repositories, with DI
- [x] 401 and 403 covered by tests
- [x] ≥80% coverage on the service layer
- [x] `docker compose up` works on a clean machine
- [ ] GitHub Actions runs lint and tests on every PR and is green
- [x] README updated

## Suggested build order
1. Schema changes (section 2)
2. Layers refactor (section 1), with the existing CLI behavior preserved
3. Auth (section 3)
4. Roles and ownership (section 4)
5. Tests alongside each step (section 5)
6. Docker, then CI (sections 6–7)
7. README and reviews (sections 8–9)
