from httpx import AsyncClient

from tests.conftest import make_project, make_task, make_user


async def test_health(client: AsyncClient) -> None:
    r = await client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


# ---- users -----------------------------------------------------------------
async def test_user_crud_and_pagination(client: AsyncClient) -> None:
    for n in ("Ada", "Bob", "Cy"):
        await make_user(client, n)

    page = (await client.get("/api/v1/users", params={"limit": 2, "offset": 1})).json()
    assert page["total"] == 3
    assert [u["name"] for u in page["items"]] == ["Bob", "Cy"]
    assert (page["limit"], page["offset"]) == (2, 1)

    uid = page["items"][0]["id"]
    r = await client.patch(f"/api/v1/users/{uid}", json={"name": "Bobby"})
    assert r.status_code == 200 and r.json()["name"] == "Bobby"
    assert r.json()["updated_at"] >= r.json()["created_at"]

    assert (await client.delete(f"/api/v1/users/{uid}")).status_code == 204
    assert (await client.get(f"/api/v1/users/{uid}")).status_code == 404


async def test_duplicate_email_is_409_unique_violation(client: AsyncClient) -> None:
    await make_user(client, "Ada", "ada@example.com")
    r = await client.post("/api/v1/users", json={"email": "ADA@example.com", "name": "Other"})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "unique_violation"
    assert r.json()["error"]["details"]["constraint"] == "ix_users_email"


async def test_validation_error_shape(client: AsyncClient) -> None:
    r = await client.post("/api/v1/users", json={"email": "not-an-email", "name": ""})
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "validation_error"
    assert {tuple(d["loc"]) for d in err["details"]} >= {("body", "email"), ("body", "name")}


async def test_not_found_error_shape_and_unknown_route(client: AsyncClient) -> None:
    r = await client.get("/api/v1/users/999")
    assert r.status_code == 404
    assert r.json() == {
        "error": {
            "code": "not_found",
            "message": "User 999 not found",
            "details": {"resource": "User", "id": 999},
        }
    }
    r = await client.get("/api/v1/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


async def test_patch_null_for_required_field_is_422(client: AsyncClient) -> None:
    u = await make_user(client)
    r = await client.patch(f"/api/v1/users/{u['id']}", json={"name": None})
    assert r.status_code == 422


async def test_cannot_delete_user_who_owns_a_project(client: AsyncClient) -> None:
    """projects.owner_id is ON DELETE RESTRICT -> foreign_key_violation -> 409."""
    owner = await make_user(client)
    await make_project(client, owner["id"])
    r = await client.delete(f"/api/v1/users/{owner['id']}")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "foreign_key_violation"
    assert (await client.get(f"/api/v1/users/{owner['id']}")).status_code == 200


# ---- projects & members ---------------------------------------------------------
async def test_project_creation_makes_owner_admin_member(client: AsyncClient) -> None:
    owner = await make_user(client)
    p = await make_project(client, owner["id"])
    assert p["is_archived"] is False

    members = (await client.get(f"/api/v1/projects/{p['id']}/members")).json()
    assert members["total"] == 1
    assert members["items"][0]["user_id"] == owner["id"]
    assert members["items"][0]["role"] == "admin"


async def test_project_for_unknown_owner_is_404(client: AsyncClient) -> None:
    r = await client.post("/api/v1/projects", json={"owner_id": 42, "name": "X"})
    assert r.status_code == 404


async def test_project_update_filters_and_delete_cascades(client: AsyncClient) -> None:
    owner = await make_user(client)
    p1 = await make_project(client, owner["id"], "One")
    await make_project(client, owner["id"], "Two")
    task = await make_task(client, p1["id"])

    r = await client.patch(f"/api/v1/projects/{p1['id']}", json={"is_archived": True})
    assert r.json()["is_archived"] is True
    archived = (await client.get("/api/v1/projects", params={"is_archived": True})).json()
    assert [p["name"] for p in archived["items"]] == ["One"]
    mine = (await client.get("/api/v1/projects", params={"member_id": owner["id"]})).json()
    assert mine["total"] == 2

    assert (await client.delete(f"/api/v1/projects/{p1['id']}")).status_code == 204
    # ON DELETE CASCADE removed the task
    assert (await client.get(f"/api/v1/tasks/{task['id']}")).status_code == 404


async def test_member_lifecycle_and_constraints(client: AsyncClient) -> None:
    owner, bob = await make_user(client, "Ada"), await make_user(client, "Bob")
    p = await make_project(client, owner["id"])
    base = f"/api/v1/projects/{p['id']}/members"

    r = await client.post(base, json={"user_id": bob["id"], "role": "viewer"})
    assert r.status_code == 201 and r.json()["role"] == "viewer"

    dup = await client.post(base, json={"user_id": bob["id"]})
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "unique_violation"

    bad_role = await client.post(base, json={"user_id": bob["id"], "role": "boss"})
    assert bad_role.status_code == 422

    assert (await client.post(base, json={"user_id": 999})).status_code == 404

    r = await client.patch(f"{base}/{bob['id']}", json={"role": "admin"})
    assert r.json()["role"] == "admin"

    # owner protections
    assert (await client.patch(f"{base}/{owner['id']}", json={"role": "viewer"})).status_code == 409
    assert (await client.delete(f"{base}/{owner['id']}")).status_code == 409

    assert (await client.delete(f"{base}/{bob['id']}")).status_code == 204
    assert (await client.get(f"{base}/{bob['id']}")).status_code == 404
