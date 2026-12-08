# Help Desk Backend — PostgreSQL & Async Python

A relational help desk backend built with **PostgreSQL 15 (Docker)** and **async Python (`asyncpg`, `asyncio`)**, focusing on 3NF schema design, query execution plan analysis, atomic transactions, and concurrent multi-channel ticket intake.

---

## 1. Database Normalization & ER Diagram

Starting from an unnormalized flat ticket log (with comma-separated tags, repeated customer/agent details, and team names on every row), the schema was normalized to **3NF**:

* **1NF (Atomic Values & Primary Keys):** Split multi-valued tags out of the tickets table into a `tags` table and a `ticket_tags` junction table; gave every table a primary key.
* **2NF (No Partial Dependencies):** Moved entity-specific attributes (`customers.name/email`, `agents.name`, `tags.name`) into their own tables so non-key columns depend on the entire primary key.
* **3NF (No Transitive Dependencies):** Extracted `teams` out of `agents` (`ticket → agent → team` became `agents.team_id → teams.id`) and isolated audit history into `ticket_events`.

```mermaid
erDiagram
    teams ||--o{ agents : contains
    customers ||--o{ tickets : submits
    agents ||--o{ tickets : handles
    tickets ||--o{ ticket_tags : has
    tags ||--o{ ticket_tags : applied_to
    tickets ||--o{ ticket_events : tracks
    agents ||--o{ ticket_events : triggers

    teams {
        int id PK
        varchar name
    }
    agents {
        int id PK
        int team_id FK
        varchar name
    }
    customers {
        int id PK
        varchar name
        varchar email
    }
    tickets {
        int id PK
        int customer_id FK
        int agent_id FK
        text issue
        varchar status
        timestamptz created_at
        timestamptz resolved_at
    }
    tags {
        int id PK
        varchar name
    }
    ticket_tags {
        int ticket_id PK,FK
        int tag_id PK,FK
    }
    ticket_events {
        int id PK
        int ticket_id FK
        int agent_id FK
        varchar event_type
        timestamptz created_at
    }
```

---

## 2. `EXPLAIN ANALYZE` Index Benchmarks (50,000 Seeded Tickets)

Seed distribution: `2,510` open (~5%), `7,414` in progress (~15%), `40,076` resolved (~80%).

**Indexes added:**
```sql
CREATE INDEX idx_tickets_status_agent ON tickets (status, agent_id);
CREATE INDEX idx_tickets_customer_status ON tickets (customer_id, status);
```

| Query | Filter Selectivity | Scan Type (Before → After) | `tickets` Scan Time | Total Execution Time | Index Used? |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Query 1** (Open tickets + customer, agent, tags) | ~5% (`2,510` rows) | `Seq Scan` → `Bitmap Index Scan` (`idx_tickets_status_agent`) | `37.55 ms` → `4.37 ms` | `69.90 ms` → **`33.91 ms`** | **Yes** |
| **Query 3** (Avg resolution time per team) | ~80% (`40,076` rows) | `Seq Scan` → `Seq Scan` | `26.39 ms` → `9.43 ms` | `55.13 ms` → `36.55 ms` | **No** |

### Why the Index Helped Query 1 but Not Query 3
* **Query 1 (High Selectivity):** Only ~5% of tickets are `'open'`. Before indexing, Postgres read all 50,000 rows and discarded 47,490. With `idx_tickets_status_agent`, it jumped straight to the 2,510 matching rows via a `Bitmap Index Scan`, cutting the table scan by ~8.5x and halving total execution time.
* **Query 3 (Low Selectivity):** ~80% of tickets are `'resolved'`. Fetching 40,076 rows through an index requires thousands of random heap lookups, which is more expensive than reading the table sequentially. PostgreSQL's cost-based planner intentionally ignored the index and kept the `Seq Scan`. *(The drop from `55.13 ms` to `36.55 ms` was due to shared-buffer cache warming from the earlier runs, not the index.)*

### Atomic Resolution Transaction
Resolving a ticket in `db/queries.sql` wraps `UPDATE tickets` and `INSERT INTO ticket_events` inside a `BEGIN ... COMMIT` block. If either statement fails, Postgres rolls back the entire transaction so a ticket can never be marked `'resolved'` without a matching `'resolve'` audit entry.

---

## 3. Async Multi-Channel Intake (`app/intake/`, `app/services/intake_service.py`)

Simulates ingesting tickets from three external channels (`email`: 1.0s, `chat`: 0.8s, `phone`: 1.2s), writes them to PostgreSQL using an `asyncpg` connection pool capped by `asyncio.Semaphore(5)`, and isolates channel failures via `asyncio.gather(..., return_exceptions=True)`.

| Mode | Tickets Fetched | Elapsed Time | Notes |
| :--- | :--- | :--- | :--- |
| **Sequential** | 8 | `3.00s` | Sum of all channel waits (`1.0 + 0.8 + 1.2`) |
| **Concurrent (`asyncio.gather`)** | 8 | **`1.19s`** | Bounded by slowest single channel (~2.5x speedup) |
| **Fault-Isolated (`phone` fails)** | 6 | `1.21s` | `email` & `chat` succeed; error logged (`phone webhook returned 503`) |

### Why `asyncio` Helps Here (and When It Doesn't)
* **I/O-bound work (helps):** Network calls, webhooks, and database queries spend most of their time waiting for external responses. While one coroutine awaits I/O, the event loop switches to other coroutines, overlapping the wait times.
* **CPU-bound work (does not help):** `asyncio` runs on a single thread (and Python is bound by the GIL). Heavy computation like image processing, encryption, or matrix math blocks the event loop and runs no faster—or slightly slower—than synchronous code; CPU-bound workloads require `multiprocessing` or native extensions instead.

---

## Architecture (Week 3)

```mermaid
flowchart TD
    client["HTTP client"] --> routers["Routers<br/>auth, users, tickets, admin"]
    cli["Operator CLI"] --> services
    routers -. "Depends()" .-> deps["core/deps<br/>current user, role check, wiring"]
    deps --> services
    routers --> services["Services<br/>auth, ticket, intake<br/>rules, ownership, transactions"]
    services --> repos["Repositories<br/>SQL only"]
    repos --> db[("PostgreSQL")]
    services --> channels["Intake channels<br/>email, chat, phone"]
```

Each layer only calls downwards. Services raise domain errors and know nothing about HTTP; `app/main.py` turns
those errors into status codes. The reasoning behind the split is in [REFACTOR_NOTES.md](REFACTOR_NOTES.md).

```
app/
  routers/       HTTP only: parse input, call a service, return a schema
  schemas/       request and response models
  services/      business rules, ownership checks, transactions
  repositories/  SQL only
  core/          config, db pool, security, dependencies, rate limit, errors
  intake/        channel strategies + factory
  main.py        app factory, error mapping, CORS
  cli.py         operator CLI over the same services
db/              schema.sql, seed.sql, migrations/
tests/{unit,api,integration}/
```

## Authentication flow

```mermaid
sequenceDiagram
    actor U as Client
    participant A as API
    participant D as Database

    U->>A: POST /auth/signup (email, password)
    A->>D: store argon2id hash, role = member
    A-->>U: 201 (409 if the email is taken)

    U->>A: POST /auth/login
    A->>D: load user, verify password
    A->>D: store SHA-256 of a new refresh token
    A-->>U: access token (JWT, 15 min) + refresh token (7 days)

    U->>A: request with Authorization: Bearer access token
    A->>A: check signature and expiry
    A->>D: reload user (active? current role?)
    A-->>U: 200, or 401 (bad token), or 403 (wrong role)

    Note over U,A: access token expires, next request gets 401
    U->>A: POST /auth/refresh (refresh token)
    A->>D: lock the token row, revoke it, store a new one
    A-->>U: new access token + new refresh token

    Note over U,D: if a revoked refresh token is sent again, all of that user's tokens are revoked

    U->>A: POST /auth/logout (refresh token)
    A->>D: revoke it
    A-->>U: 204
```

* The access token is not stored on the server. After logout it keeps working until it expires (15 minutes at most),
  unless the account is disabled.
* The refresh token is random, not a JWT. Only its hash is stored, so a leaked database can't be used to log in with it.

## Access control

| Endpoint | Anonymous | Member | Admin |
| :--- | :--- | :--- | :--- |
| `POST /auth/signup`, `/auth/login`, `/auth/refresh`, `/auth/logout` | allow | allow | allow |
| `GET /users/me` | 401 | own | own |
| `GET /tickets`, `GET /tickets/{id}`, `GET /tickets/{id}/events` | 401 | own tickets only | all |
| `POST /tickets` | 401 | allow (owner = caller) | allow |
| `POST /tickets/{id}/resolve` | 401 | own tickets only | any |
| `POST /tickets/{id}/serve` | 401 | 403 | allow |
| `GET /admin/team-stats`, `POST /admin/intake/run` | 401 | 403 | allow |

* **401** = missing/invalid/expired token. **403** = logged in, wrong role.
* Another member's ticket returns **404**, not 403, so ticket IDs can't be probed for existence.
* Ownership is enforced in `TicketService` (not the routers), so no endpoint can forget it.

## OWASP API Security Top 10 (2023) review

| Risk | Status | What is in place / what is still open |
| :--- | :--- | :--- |
| API1 Broken Object Level Authorization | Covered | Ownership enforced in `TicketService`; tested for read, list, resolve and events. Open: a member may file a ticket under any `customer_id` (customers aren't linked to users). |
| API2 Broken Authentication | Partial | argon2id, short-lived JWTs with pinned algorithm, refresh rotation with reuse detection, rate limit on login/signup. Open: no account lockout or MFA; signup's 409 reveals that an email is registered. |
| API3 Broken Object Property Level Authorization | Covered | Unknown request fields rejected; response models never expose `password_hash`. |
| API4 Unrestricted Resource Consumption | Partial | Pagination capped at 100, field length limits, auth rate limit. Open: no limit on other routes or on request body size. |
| API5 Broken Function Level Authorization | Covered | `require_role("admin")` on admin routes, re-checked in the service. |
| API6 Unrestricted Access to Sensitive Business Flows | Open | A logged-in member can create tickets without limit. |
| API7 Server Side Request Forgery | Not applicable | The API accepts no URLs and makes no outbound requests from user input. |
| API8 Security Misconfiguration | Partial | CORS allowlist, no default JWT secret. Open: `/docs` is public, dev DB password is a default, TLS is left to a proxy. |
| API9 Improper Inventory Management | Partial | OpenAPI generated from code. Open: no API versioning. |
| API10 Unsafe Consumption of APIs | Not applicable | Intake channels are simulated. Real channel payloads would need validation. |

## 4. How to Run

### Quick start (only Docker needed)
```powershell
docker compose up --build
```
Then open <http://localhost:8000/docs>. The first start creates the schema and seeds 50,000 tickets.

Create the first admin (signup only creates members):
```powershell
docker compose exec api python -m app.create_admin admin@example.com
```
Try it in `/docs`: `POST /auth/signup` → `POST /auth/login` → **Authorize** with the `access_token` → `POST /tickets`.

Settings are optional; copy `.env.example` to `.env` to change them. Without `JWT_SECRET`, a random one is generated
on each start, so existing tokens stop working after a restart.

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `JWT_SECRET` | random per start (compose); **required** otherwise | Signs access tokens |
| `ACCESS_TOKEN_MINUTES` / `REFRESH_TOKEN_DAYS` | 15 / 7 | Token lifetimes |
| `CORS_ORIGINS` | empty | Allowed browser origins, comma separated |
| `AUTH_RATE_LIMIT` / `AUTH_RATE_WINDOW_SECONDS` | 10 / 60 | Login and signup attempts per IP |
| `POSTGRES_PASSWORD`, `DB_PORT`, `API_PORT` | `password`, 5433, 8000 | Compose only; ports bind to localhost |
| `DATABASE_URL` | local port 5433 | When running on the host |

Reset the database (deletes its data): `docker compose down -v`

### Development on the host (Python 3.11+)
```powershell
docker compose up -d db
pip install -r requirements-dev.txt
$env:JWT_SECRET = python -c "import secrets; print(secrets.token_urlsafe(48))"
uvicorn app.main:create_app --factory --reload
```
* SQL queries: `Get-Content db\queries.sql | docker compose exec -T db psql -U postgres -d helpdesk`
* Async intake benchmark: `python -m app.intake`
* Interactive operator CLI: `python -m app.cli`
* A database volume created before Week 3 needs the auth schema once:
  `Get-Content db\migrations\001_users_and_ownership.sql | docker compose exec -T db psql -U postgres -d helpdesk`

### Tests (needs the database running)
```powershell
python -m pytest --cov=app/services --cov-fail-under=80
```
* Integration tests drop and rebuild a separate `helpdesk_test` database (override with `TEST_DATABASE_URL`); dev data is not touched.
* Without Docker: `python -m pytest tests/unit tests/api`
* Optional read-only checks of the 50k-row seed: `python -m pytest -m seed`


Time complexity of the diferent functions of help desk class



**Raise Ticket** | O(1) | 

Modifying the tail pointer to append to a linked list takes constant time. Dictionary assignments and set insertions are also average O(1). |


| **Resolve Ticket** | O(1) |

 Updating the head pointer to sever the front node from the linked list takes constant time. Appending to Python lists (history and stack) is O(1). |


| **Undo Action** | O(N) |

 Popping from the stack and inserting at the head of the linked list are O(1). However, removing the ticket from the resolved_history array using .remove() requires iterating through the list, making the overall method O(N) where N is the history size. |

| **ID Lookup** | O(1) | Python dictionaries use hash tables, providing instant lookups by key. |