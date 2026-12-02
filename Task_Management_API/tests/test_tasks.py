import asyncio
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.task import Task
from tests.conftest import make_project, make_task, make_user


@pytest.fixture
async def setup(client: AsyncClient) -> dict[str, Any]:
    owner = await make_user(client, "Ada")
    bob = await make_user(client, "Bob")
    project = await make_project(client, owner["id"])
    await client.post(f"/api/v1/projects/{project['id']}/members", json={"user_id": bob["id"]})
    return {"owner": owner, "bob": bob, "project": project}


# ---- CRUD -------------------------------------------------------------------
async def test_create_task_defaults(client: AsyncClient, setup: dict[str, Any]) -> None:
    t = await make_task(client, setup["project"]["id"])
    assert (t["status"], t["priority"], t["version"]) == ("todo", "medium", 1)
    assert t["assignee_id"] is None and t["due_date"] is None


async def test_list_filters_ordering_and_pagination(
    client: AsyncClient, setup: dict[str, Any]
) -> None:
    pid, bob = setup["project"]["id"], setup["bob"]["id"]
    await make_task(client, pid, title="a", priority="low")
    await make_task(client, pid, title="b", status="done", assignee_id=bob)
    await make_task(client, pid, title="c", priority="high", assignee_id=bob)

    everything = (await client.get("/api/v1/tasks", params={"project_id": pid})).json()
    assert [t["title"] for t in everything["items"]] == ["c", "b", "a"]  # newest first

    by = lambda **p: client.get("/api/v1/tasks", params=p)  # noqa: E731
    assert (await by(status="done")).json()["total"] == 1
    assert (await by(priority="high")).json()["items"][0]["title"] == "c"
    assert (await by(assignee_id=bob)).json()["total"] == 2
    page = (await by(project_id=pid, limit=1, offset=2)).json()
    assert page["total"] == 3 and [t["title"] for t in page["items"]] == ["a"]

    assert (await by(status="bogus")).status_code == 422
    assert (await by(limit=0)).status_code == 422


async def test_task_requires_existing_project_and_valid_enums(
    client: AsyncClient, setup: dict[str, Any]
) -> None:
    r = await client.post("/api/v1/tasks", json={"project_id": 999, "title": "x"})
    assert r.status_code == 404
    pid = setup["project"]["id"]
    r = await client.post("/api/v1/tasks", json={"project_id": pid, "title": "x", "status": "nope"})
    assert r.status_code == 422
    r = await client.post("/api/v1/tasks", json={"project_id": pid, "title": "x", "due_date": "2030-01-01T00:00:00"})
    assert r.status_code == 422  # naive datetimes are rejected


async def test_assignee_must_be_project_member(client: AsyncClient, setup: dict[str, Any]) -> None:
    outsider = await make_user(client, "Eve")
    r = await client.post(
        "/api/v1/tasks",
        json={"project_id": setup["project"]["id"], "title": "x", "assignee_id": outsider["id"]},
    )
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "business_rule_violation"

    t = await make_task(client, setup["project"]["id"])
    r = await client.patch(
        f"/api/v1/tasks/{t['id']}", json={"version": 1, "assignee_id": outsider["id"]}
    )
    assert r.status_code == 422


async def test_removing_assignee_user_sets_task_assignee_null(
    client: AsyncClient, setup: dict[str, Any]
) -> None:
    """tasks.assignee_id is ON DELETE SET NULL."""
    bob = setup["bob"]
    t = await make_task(client, setup["project"]["id"], assignee_id=bob["id"])
    assert (await client.delete(f"/api/v1/users/{bob['id']}")).status_code == 204
    assert (await client.get(f"/api/v1/tasks/{t['id']}")).json()["assignee_id"] is None


async def test_db_check_constraints_reject_bad_values(db: AsyncSession, setup: dict[str, Any]) -> None:
    """The DB itself (not just Pydantic) refuses invalid enum values."""
    db.add(Task(project_id=setup["project"]["id"], title="x", status="bogus"))
    with pytest.raises(IntegrityError) as exc:
        await db.commit()
    assert "ck_tasks_status" in str(exc.value)


# ---- optimistic locking ---------------------------------------------------
async def test_update_increments_version_and_patches_only_sent_fields(
    client: AsyncClient, setup: dict[str, Any]
) -> None:
    t = await make_task(client, setup["project"]["id"], description="keep me")
    r = await client.patch(f"/api/v1/tasks/{t['id']}", json={"version": 1, "status": "in_progress"})
    assert r.status_code == 200
    body = r.json()
    assert (body["version"], body["status"], body["description"]) == (2, "in_progress", "keep me")
    assert body["updated_at"] > t["updated_at"]

    # explicit null clears a nullable field
    r = await client.patch(f"/api/v1/tasks/{t['id']}", json={"version": 2, "description": None})
    assert r.json()["description"] is None and r.json()["version"] == 3


async def test_stale_version_is_409_and_leaves_task_untouched(
    client: AsyncClient, setup: dict[str, Any]
) -> None:
    t = await make_task(client, setup["project"]["id"])
    url = f"/api/v1/tasks/{t['id']}"
    assert (await client.patch(url, json={"version": 1, "title": "first"})).status_code == 200

    r = await client.patch(url, json={"version": 1, "title": "second"})  # stale
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "version_conflict"
    assert r.json()["error"]["details"] == {"expected_version": 1, "current_version": 2}

    current = (await client.get(url)).json()
    assert (current["title"], current["version"]) == ("first", 2)


async def test_version_is_required_on_update(client: AsyncClient, setup: dict[str, Any]) -> None:
    t = await make_task(client, setup["project"]["id"])
    r = await client.patch(f"/api/v1/tasks/{t['id']}", json={"title": "x"})
    assert r.status_code == 422


async def test_noop_update_changes_nothing(client: AsyncClient, setup: dict[str, Any]) -> None:
    t = await make_task(client, setup["project"]["id"])
    r = await client.patch(f"/api/v1/tasks/{t['id']}", json={"version": 1, "title": t["title"]})
    assert r.status_code == 200 and r.json()["version"] == 1
    logs = (await client.get("/api/v1/audit-logs", params={"task_id": t["id"]})).json()
    assert [entry["action"] for entry in logs["items"]] == ["task.created"]


async def test_concurrent_updates_exactly_one_wins(
    client: AsyncClient, setup: dict[str, Any]
) -> None:
    t = await make_task(client, setup["project"]["id"])
    url = f"/api/v1/tasks/{t['id']}"
    results = await asyncio.gather(
        *(client.patch(url, json={"version": 1, "title": f"writer-{i}"}) for i in range(8))
    )
    codes = sorted(r.status_code for r in results)
    assert codes == [200] + [409] * 7
    final = (await client.get(url)).json()
    assert final["version"] == 2  # incremented exactly once
    winner = next(r.json() for r in results if r.status_code == 200)
    assert final["title"] == winner["title"]


async def test_delete_with_stale_version_is_409(client: AsyncClient, setup: dict[str, Any]) -> None:
    t = await make_task(client, setup["project"]["id"])
    url = f"/api/v1/tasks/{t['id']}"
    await client.patch(url, json={"version": 1, "title": "changed"})
    assert (await client.delete(url, params={"version": 1})).status_code == 409
    assert (await client.get(url)).status_code == 200
    assert (await client.delete(url, params={"version": 2})).status_code == 204
    assert (await client.get(url)).status_code == 404


# ---- audit log --------------------------------------------------------------
async def test_audit_trail_for_create_update_delete(
    client: AsyncClient, setup: dict[str, Any]
) -> None:
    ada = setup["owner"]["id"]
    h = {"X-Actor-Id": str(ada)}
    t = await make_task(client, setup["project"]["id"], actor_id=ada, title="orig")
    url = f"/api/v1/tasks/{t['id']}"
    await client.patch(url, json={"version": 1, "title": "new", "priority": "high"}, headers=h)
    await client.delete(url, headers=h)

    logs = (await client.get("/api/v1/audit-logs", params={"actor_id": ada})).json()
    assert logs["total"] == 3
    deleted, updated, created = logs["items"]  # newest first

    assert created["action"] == "task.created"
    assert created["old_value"] is None
    assert created["new_value"]["title"] == "orig" and created["new_value"]["version"] == 1
    assert created["actor_id"] == ada and created["new_value"]["id"] == t["id"]

    assert updated["action"] == "task.updated"
    tid = t["id"]
    assert updated["old_value"] == {"id": tid, "title": "orig", "priority": "medium", "version": 1}
    assert updated["new_value"] == {"id": tid, "title": "new", "priority": "high", "version": 2}

    assert deleted["action"] == "task.deleted"
    assert deleted["old_value"]["id"] == tid and deleted["old_value"]["title"] == "new"
    assert deleted["new_value"] is None

    # ON DELETE SET NULL: the whole history of a deleted task is detached from it,
    # but every entry still names the task in its JSON payload.
    assert {e["task_id"] for e in logs["items"]} == {None}


async def test_task_audit_endpoint_and_get_by_id(client: AsyncClient, setup: dict[str, Any]) -> None:
    t = await make_task(client, setup["project"]["id"])
    await client.patch(f"/api/v1/tasks/{t['id']}", json={"version": 1, "status": "done"})
    page = (await client.get(f"/api/v1/tasks/{t['id']}/audit-logs")).json()
    assert [e["action"] for e in page["items"]] == ["task.updated", "task.created"]
    assert page["items"][0]["actor_id"] is None  # no X-Actor-Id header

    one = await client.get(f"/api/v1/audit-logs/{page['items'][0]['id']}")
    assert one.status_code == 200 and one.json()["action"] == "task.updated"
    assert (await client.get("/api/v1/audit-logs/9999")).status_code == 404
    assert (await client.get("/api/v1/tasks/9999/audit-logs")).status_code == 404


async def test_unknown_actor_is_404_and_nothing_is_written(
    client: AsyncClient, setup: dict[str, Any], db: AsyncSession
) -> None:
    r = await client.post(
        "/api/v1/tasks",
        json={"project_id": setup["project"]["id"], "title": "x"},
        headers={"X-Actor-Id": "999"},
    )
    assert r.status_code == 404
    assert (await db.scalars(select(Task))).all() == []


async def test_deleting_actor_user_nulls_actor_id_but_keeps_log(
    client: AsyncClient, setup: dict[str, Any]
) -> None:
    bob = setup["bob"]["id"]
    t = await make_task(client, setup["project"]["id"], actor_id=bob)
    await client.delete(f"/api/v1/projects/{setup['project']['id']}/members/{bob}")
    assert (await client.delete(f"/api/v1/users/{bob}")).status_code == 204
    logs = (await client.get("/api/v1/audit-logs")).json()
    assert logs["total"] == 1 and logs["items"][0]["actor_id"] is None
    assert logs["items"][0]["task_id"] == t["id"]


async def test_audit_row_rolls_back_with_failed_task_change(
    client: AsyncClient, setup: dict[str, Any], db: AsyncSession
) -> None:
    """A failed update must not leave an audit entry behind."""
    t = await make_task(client, setup["project"]["id"])
    await client.patch(f"/api/v1/tasks/{t['id']}", json={"version": 5, "title": "x"})  # 409
    n = (await db.execute(text("select count(*) from task_audit_logs"))).scalar_one()
    assert n == 1  # only the creation entry
