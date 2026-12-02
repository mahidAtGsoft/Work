# Task Management API

Async REST API for projects, members and tasks, with optimistic locking and an audit trail.

**Stack:** FastAPI · SQLAlchemy 2.0 (async, asyncpg) · PostgreSQL 16 · Alembic · Pydantic v2 · pytest + httpx

Architecture, ER diagram and design decisions: [docs/architecture.md](docs/architecture.md)

## Setup (Windows / PowerShell)

```powershell
# 1. Virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 2. Environment file
Copy-Item .env.example .env        # adjust if needed

# 3. PostgreSQL (Docker Desktop must be running)
docker compose up -d               # creates task_db and task_db_test
```

The compose file publishes PostgreSQL on **host port 5433** (to avoid clashing with a native
PostgreSQL on 5432), so `.env` uses:

```
DATABASE_URL=postgresql+asyncpg://task_user:task_password@localhost:5433/task_db
TEST_DATABASE_URL=postgresql+asyncpg://task_user:task_password@localhost:5433/task_db_test
```

## Migrations

```powershell
alembic upgrade head                                   # create / update schema
alembic downgrade base                                 # drop everything
alembic revision --autogenerate -m "describe change"   # after editing models
alembic check                                          # fails if models and migrations differ
```

## Run

```powershell
uvicorn app.main:app --reload
```

- Interactive docs: http://localhost:8000/docs
- Health check: `GET /health`

## API overview (`/api/v1`)

| Resource | Endpoints |
|---|---|
| Users | `POST/GET /users`, `GET/PATCH/DELETE /users/{id}` |
| Projects | `POST/GET /projects` (filters: `owner_id`, `member_id`, `is_archived`), `GET/PATCH/DELETE /projects/{id}` |
| Members | `POST/GET /projects/{id}/members`, `GET/PATCH/DELETE /projects/{id}/members/{user_id}` |
| Tasks | `POST/GET /tasks` (filters: `project_id`, `assignee_id`, `status`, `priority`), `GET/PATCH/DELETE /tasks/{id}` |
| Audit logs | `GET /audit-logs` (filters: `task_id`, `actor_id`, `action`), `GET /audit-logs/{id}`, `GET /tasks/{id}/audit-logs` |

List endpoints take `limit` (1–100, default 20) and `offset`, and return
`{"items": [...], "total": n, "limit": n, "offset": n}`.

**Optimistic locking:** every task has a `version`. `PATCH /tasks/{id}` must include the version you
read; if someone else changed the task first you get `409 version_conflict`.

```http
PATCH /api/v1/tasks/7
X-Actor-Id: 1
{"version": 3, "status": "done"}
```

**Actor:** there is no auth yet. Send `X-Actor-Id: <user id>` on task writes to record who made the
change in the audit log.

**Errors** always look like `{"error": {"code": "...", "message": "...", "details": ...}}`
(see the table in [docs/architecture.md](docs/architecture.md)).

## Tests

Integration tests run the real app against the **`task_db_test`** database (PostgreSQL must be up).
The schema is created at the start of the session and tables are truncated before every test.
The test fixtures refuse to run unless `TEST_DATABASE_URL` points at a database whose name ends in
`_test` and differs from `DATABASE_URL`.

```powershell
pytest              # all tests
pytest -k version   # e.g. only the optimistic-locking tests
```

## Terminal demo client

A menu-driven terminal UI that drives the running API (no Swagger clicking needed):

```powershell
uvicorn app.main:app                       # terminal 1
python scripts/demo_tui.py                 # terminal 2: menus for users, projects, members, tasks, audit log
python scripts/demo_tui.py --demo          # narrated walkthrough (press Enter between steps)
python scripts/demo_tui.py --demo --auto   # same, no pauses
```

The walkthrough shows project/member setup, an optimistic-lock conflict between two users,
8 simultaneous edits (exactly one wins), the audit trail, and the business-rule/integrity errors.
For a clean start run `alembic downgrade base; alembic upgrade head` first.
Set `API_URL` if the API is not on `http://localhost:8000`.

## Project layout

```
app/
  main.py            FastAPI app, handlers, router registration
  core/              config, database engine/session, exceptions + handlers
  models/            SQLAlchemy models and enums
  schemas/           Pydantic v2 request/response models
  services/          Business logic and transactions
  api/deps.py        Dependency providers
  api/v1/            Routers
scripts/             init_db.sql, demo_tui.py (terminal demo client)
alembic/             Migrations
tests/               Async integration tests
docs/                Architecture and ER diagram
```
