# Architecture

## Layers

```
HTTP request
   │
   ▼
app/api/v1/*        Routers: parse/validate input (Pydantic), call one service method,
   │                 shape the response. No SQL, no business rules.
   ▼
app/services/*      Use cases. One method = one transaction (service commits).
   │                 Business rules, optimistic locking, audit logging.
   ▼
app/models/*        SQLAlchemy 2.0 ORM models (async, asyncpg) ──► PostgreSQL 16
```

Cross-cutting: `app/core/exceptions.py` (domain errors + handlers → one JSON error shape),
`app/core/database.py` (engine, `AsyncSession` factory with `expire_on_commit=False`, `get_db`),
`app/api/deps.py` (service providers, pagination, `X-Actor-Id`).

## ER diagram

```mermaid
erDiagram
    users ||--o{ projects : "owns (RESTRICT)"
    users ||--o{ project_members : "joins (CASCADE)"
    projects ||--o{ project_members : "has (CASCADE)"
    projects ||--o{ tasks : "contains (CASCADE)"
    users |o--o{ tasks : "assigned to (SET NULL)"
    tasks |o--o{ task_audit_logs : "logged in (SET NULL)"
    users |o--o{ task_audit_logs : "acted in (SET NULL)"

    users {
        bigint id PK
        varchar email UK
        varchar name
        timestamptz created_at
        timestamptz updated_at
    }
    projects {
        bigint id PK
        bigint owner_id FK
        varchar name
        text description
        bool is_archived
        timestamptz created_at
        timestamptz updated_at
    }
    project_members {
        bigint project_id PK, FK
        bigint user_id PK, FK
        varchar role "admin|member|viewer"
        timestamptz joined_at
    }
    tasks {
        bigint id PK
        bigint project_id FK
        bigint assignee_id FK "nullable"
        varchar title
        text description
        varchar status "todo|in_progress|done|cancelled"
        varchar priority "low|medium|high"
        timestamptz due_date
        int version "optimistic lock"
        timestamptz created_at
        timestamptz updated_at
    }
    task_audit_logs {
        bigint id PK
        bigint task_id FK "nullable"
        bigint actor_id FK "nullable"
        varchar action
        jsonb old_value
        jsonb new_value
        timestamptz created_at
    }
```

The original draw.io source is [`Task_Management_Api_Schema.drawio`](../Task_Management_Api_Schema.drawio).

### Indexes

| Index | Purpose |
|---|---|
| `ix_tasks_project_status_created (project_id, status, created_at DESC)` | Main task listing: filter by project (+ status), newest first |
| `ix_tasks_assignee_not_null (assignee_id) WHERE assignee_id IS NOT NULL` | "My tasks" lookups; skips unassigned rows |
| `ix_tasks_status`, `ix_users_email` (unique), `ix_projects_owner_id`, `ix_task_audit_logs_task_id / actor_id` | FK / lookup columns |

## Key design decisions

**Transactions.** Services own the transaction: each public method does its reads, writes and a
single `commit()`. A task change and its audit row therefore succeed or fail together
(`test_audit_row_rolls_back_with_failed_task_change`). After commit, objects are `refresh`ed so
server-generated values (`updated_at`) are loaded while still inside the async context
(no lazy-load `MissingGreenlet` during serialisation).

**Optimistic locking.** `PATCH /tasks/{id}` requires the `version` the client last read.
1. Early check: `task.version != body.version` → `409 version_conflict` with expected/current versions.
2. Guarded write: `UPDATE tasks SET …, version = version + 1 WHERE id = :id AND version = :version RETURNING *`.
   If a concurrent writer got in between, zero rows match → `409`.
`test_concurrent_updates_exactly_one_wins` fires 8 simultaneous patches: exactly one wins and the
version moves 1 → 2 once. A patch that changes nothing is a no-op (no version bump, no audit row).
`DELETE /tasks/{id}?version=N` can opt into the same check.

**Audit log.** `task.created` (old = null), `task.updated` (only changed fields, before/after, plus
`version`), `task.deleted` (old = full snapshot). `actor_id` comes from the optional `X-Actor-Id`
header (there is no authentication yet). Every snapshot includes the task `id` because the schema
specifies `task_id … ON DELETE SET NULL`: when a task is deleted, **all** of its audit rows lose
`task_id` (the history is kept, but detached). The JSON payload is then the only link.

**Error handling.** Every error uses `{"error": {"code", "message", "details"}}`:

| Situation | Status | `code` |
|---|---|---|
| Missing resource / unknown route | 404 | `not_found` |
| Stale task version | 409 | `version_conflict` |
| Owner/duplicate-member rules, other conflicts | 409 | `conflict` |
| Unique / FK violation reaching the DB | 409 | `unique_violation` / `foreign_key_violation` |
| Pydantic validation (body, query, enums) | 422 | `validation_error` |
| Domain rule (assignee not in project) | 422 | `business_rule_violation` |
| DB check / not-null violation | 422 | `check_violation` / `not_null_violation` |

`IntegrityError` is mapped from the PostgreSQL SQLSTATE (`23505`, `23503`, `23514`, `23502`) and
includes the constraint name when available. Unique races are therefore reported correctly
without a racy "check then insert".

**Business rules added beyond the schema:** the project owner is auto-added as `admin` and cannot be
removed or demoted; a task assignee must be a member of the task's project; deleting a user who owns
a project is refused (`RESTRICT` → 409).

## Known limitations / next steps
- No authentication/authorisation: roles (`admin|member|viewer`) are stored but not yet enforced.
- Project deletion cascades tasks at the DB level without writing per-task `task.deleted` audit rows.
- Tests build the schema with `metadata.create_all`; migrations are verified separately with
  `alembic upgrade head` / `downgrade base` / `alembic check`.
