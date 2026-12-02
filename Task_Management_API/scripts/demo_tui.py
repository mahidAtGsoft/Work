"""Terminal demo client for the Task Management API.

Talks to the *running* API over HTTP (so it exercises the real stack end to end).

    uvicorn app.main:app            # terminal 1
    python scripts/demo_tui.py      # terminal 2

    python scripts/demo_tui.py --demo          # guided, narrated walkthrough
    python scripts/demo_tui.py --demo --auto   # same, without "press Enter" pauses
    API_URL=http://host:8000 python scripts/demo_tui.py
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx
from rich import box
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.prompt import Confirm, IntPrompt, Prompt
from rich.rule import Rule
from rich.table import Table

API_URL = os.getenv("API_URL", "http://localhost:8000").rstrip("/")
console = Console()

STATUSES = ["todo", "in_progress", "done", "cancelled"]
PRIORITIES = ["low", "medium", "high"]
ROLES = ["admin", "member", "viewer"]
STATUS_COLOR = {"todo": "white", "in_progress": "yellow", "done": "green", "cancelled": "red"}
PRIORITY_COLOR = {"low": "cyan", "medium": "white", "high": "bold red"}


# --------------------------------------------------------------------------- API
class Api:
    def __init__(self) -> None:
        self.client = httpx.Client(base_url=f"{API_URL}/api/v1", timeout=10)
        self.actor: int | None = None

    def call(
        self,
        method: str,
        path: str,
        *,
        body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        quiet: bool = False,
    ) -> httpx.Response:
        headers = {"X-Actor-Id": str(self.actor)} if self.actor else {}
        params = {k: v for k, v in (params or {}).items() if v is not None}
        r = self.client.request(method, path, json=body, params=params or None, headers=headers)
        if not quiet:
            line = f"[bold]{method}[/] /api/v1{path}"
            if params:
                line += "?" + "&".join(f"{k}={v}" for k, v in params.items())
            if body is not None:
                line += "  " + escape(json.dumps(body))
            if headers:
                line += f"  [dim](as user {self.actor})[/]"
            colour = "green" if r.is_success else "red"
            console.print(f"[dim]->[/] {line}  [{colour}]{r.status_code}[/]")
            if not r.is_success:
                show_error(r)
        return r


api = Api()


def show_error(r: httpx.Response) -> None:
    try:
        e = r.json()["error"]
    except Exception:  # noqa: BLE001
        e = {"code": "http_error", "message": r.text, "details": None}
    text = f"[bold]{escape(str(e['code']))}[/]\n{escape(str(e['message']))}"
    if e.get("details"):
        text += f"\n[dim]{escape(json.dumps(e['details']))}[/]"
    console.print(Panel(text, title=f"HTTP {r.status_code}", border_style="red", expand=False))


def items_of(r: httpx.Response) -> list[dict[str, Any]]:
    return r.json()["items"] if r.is_success else []


# ------------------------------------------------------------------- rendering
def _dt(value: str | None) -> str:
    return value[:16].replace("T", " ") if value else "-"


def users_table(users: list[dict[str, Any]]) -> Table:
    t = Table(box=box.SIMPLE_HEAVY, title="Users")
    for c in ("ID", "Name", "Email"):
        t.add_column(c)
    for u in users:
        t.add_row(str(u["id"]), u["name"], u["email"])
    return t


def projects_table(projects: list[dict[str, Any]]) -> Table:
    t = Table(box=box.SIMPLE_HEAVY, title="Projects")
    for c in ("ID", "Name", "Owner", "Archived", "Description"):
        t.add_column(c)
    for p in projects:
        t.add_row(str(p["id"]), p["name"], str(p["owner_id"]), "yes" if p["is_archived"] else "no",
                  p["description"] or "-")
    return t


def members_table(members: list[dict[str, Any]]) -> Table:
    t = Table(box=box.SIMPLE_HEAVY, title="Project members")
    for c in ("User", "Role", "Joined"):
        t.add_column(c)
    for m in members:
        t.add_row(str(m["user_id"]), m["role"], _dt(m["joined_at"]))
    return t


def tasks_table(tasks: list[dict[str, Any]]) -> Table:
    t = Table(box=box.SIMPLE_HEAVY, title="Tasks")
    for c in ("ID", "Title", "Status", "Priority", "Assignee", "Due", "Ver"):
        t.add_column(c)
    for k in tasks:
        t.add_row(
            str(k["id"]),
            k["title"],
            f"[{STATUS_COLOR[k['status']]}]{k['status']}[/]",
            f"[{PRIORITY_COLOR[k['priority']]}]{k['priority']}[/]",
            str(k["assignee_id"] or "-"),
            _dt(k["due_date"]),
            f"[bold]{k['version']}[/]",
        )
    return t


def _changes(entry: dict[str, Any]) -> str:
    old, new = entry["old_value"] or {}, entry["new_value"] or {}
    if entry["action"] == "task.created":
        return f"title={new.get('title')!r} status={new.get('status')} priority={new.get('priority')}"
    if entry["action"] == "task.deleted":
        return f"deleted {old.get('title')!r} (task id {old.get('id')}, v{old.get('version')})"
    keys = [k for k in new if k not in ("id", "version")]
    diff = ", ".join(f"{k}: {old.get(k)} -> {new.get(k)}" for k in keys)
    return f"{diff}  [dim](v{old.get('version')} -> v{new.get('version')})[/]"


def audit_table(entries: list[dict[str, Any]]) -> Table:
    t = Table(box=box.SIMPLE_HEAVY, title="Audit log (newest first)")
    for c in ("ID", "When", "Action", "Actor", "Task", "What changed"):
        t.add_column(c)
    for e in entries:
        t.add_row(str(e["id"]), _dt(e["created_at"]), e["action"], str(e["actor_id"] or "-"),
                  str(e["task_id"] or "-"), _changes(e))
    return t


def show_list(r: httpx.Response, table: Callable[[list[dict[str, Any]]], Table]) -> list[dict[str, Any]]:
    if not r.is_success:
        return []
    page = r.json()
    items = page["items"]
    console.print(table(items) if items else "[dim]nothing here yet[/]")
    if page["total"] > len(items):
        console.print(f"[dim]showing {len(items)} of {page['total']}[/]")
    return items


# ----------------------------------------------------------------------- menus
def menu(title: str, options: list[tuple[str, Callable[[], None]]]) -> None:
    while True:
        console.print()
        console.print(Rule(f"[bold cyan]{title}"))
        actor = f"acting as user {api.actor}" if api.actor else "no actor set"
        console.print(f"[dim]{actor}[/]")
        for i, (label, _) in enumerate(options, 1):
            console.print(f"  [bold]{i}[/]  {label}")
        console.print("  [bold]0[/]  Back / quit")
        choice = Prompt.ask("Choose", choices=[str(i) for i in range(len(options) + 1)], show_choices=False)
        if choice == "0":
            return
        try:
            options[int(choice) - 1][1]()
        except httpx.HTTPError as exc:
            console.print(f"[red]Cannot reach the API:[/] {exc}")


def opt_str(label: str) -> str | None:
    v = Prompt.ask(f"{label} [dim](blank = none)[/]", default="", show_default=False).strip()
    return v or None


def opt_int(label: str) -> int | None:
    v = Prompt.ask(f"{label} [dim](blank = none)[/]", default="", show_default=False).strip()
    return int(v) if v.isdigit() else None


# ---- users
def users_menu() -> None:
    def create() -> None:
        r = api.call("POST", "/users", body={"email": Prompt.ask("Email"), "name": Prompt.ask("Name")})
        if r.is_success:
            console.print(f"[green]Created user {r.json()['id']}[/]")

    def edit() -> None:
        uid = IntPrompt.ask("User id")
        body: dict[str, Any] = {}
        if (n := opt_str("New name")):
            body["name"] = n
        if (e := opt_str("New email")):
            body["email"] = e
        if body:
            api.call("PATCH", f"/users/{uid}", body=body)

    def delete() -> None:
        uid = IntPrompt.ask("User id")
        if Confirm.ask(f"Delete user {uid}?"):
            api.call("DELETE", f"/users/{uid}")

    menu("Users", [
        ("List users", lambda: show_list(api.call("GET", "/users", params={"limit": 100}), users_table)),
        ("Create user", create), ("Edit user", edit), ("Delete user", delete),
    ])


# ---- projects & members
def members_menu() -> None:
    pid = IntPrompt.ask("Project id")

    def add() -> None:
        api.call("POST", f"/projects/{pid}/members",
                 body={"user_id": IntPrompt.ask("User id"), "role": Prompt.ask("Role", choices=ROLES, default="member")})

    def role() -> None:
        api.call("PATCH", f"/projects/{pid}/members/{IntPrompt.ask('User id')}",
                 body={"role": Prompt.ask("New role", choices=ROLES)})

    def remove() -> None:
        api.call("DELETE", f"/projects/{pid}/members/{IntPrompt.ask('User id')}")

    menu(f"Members of project {pid}", [
        ("List members", lambda: show_list(api.call("GET", f"/projects/{pid}/members"), members_table)),
        ("Add member", add), ("Change role", role), ("Remove member", remove),
    ])


def projects_menu() -> None:
    def create() -> None:
        r = api.call("POST", "/projects", body={
            "owner_id": IntPrompt.ask("Owner user id"), "name": Prompt.ask("Project name"),
            "description": opt_str("Description")})
        if r.is_success:
            console.print(f"[green]Created project {r.json()['id']} (owner auto-added as admin)[/]")

    def edit() -> None:
        pid = IntPrompt.ask("Project id")
        body: dict[str, Any] = {}
        if (n := opt_str("New name")):
            body["name"] = n
        body["is_archived"] = Confirm.ask("Archived?", default=False)
        api.call("PATCH", f"/projects/{pid}", body=body)

    def delete() -> None:
        pid = IntPrompt.ask("Project id")
        if Confirm.ask(f"Delete project {pid} and ALL its tasks?"):
            api.call("DELETE", f"/projects/{pid}")

    menu("Projects", [
        ("List projects", lambda: show_list(api.call("GET", "/projects", params={"limit": 100}), projects_table)),
        ("Create project", create), ("Edit / archive project", edit), ("Delete project", delete),
        ("Manage members of a project...", members_menu),
    ])


# ---- tasks
def tasks_menu() -> None:
    def list_tasks() -> None:
        show_list(api.call("GET", "/tasks", params={
            "project_id": opt_int("Filter by project id"),
            "assignee_id": opt_int("Filter by assignee id"),
            "status": opt_str(f"Filter by status {STATUSES}"),
            "limit": 100}), tasks_table)

    def create() -> None:
        body: dict[str, Any] = {
            "project_id": IntPrompt.ask("Project id"), "title": Prompt.ask("Title"),
            "description": opt_str("Description"), "assignee_id": opt_int("Assignee user id"),
            "priority": Prompt.ask("Priority", choices=PRIORITIES, default="medium"),
            "status": Prompt.ask("Status", choices=STATUSES, default="todo"),
        }
        if (d := opt_str("Due date YYYY-MM-DD")):
            body["due_date"] = f"{d}T00:00:00+00:00"
        r = api.call("POST", "/tasks", body=body)
        if r.is_success:
            console.print(f"[green]Created task {r.json()['id']}[/]")

    def update() -> None:
        tid = IntPrompt.ask("Task id")
        cur = api.call("GET", f"/tasks/{tid}", quiet=True)
        if not cur.is_success:
            show_error(cur)
            return
        console.print(tasks_table([cur.json()]))
        console.print("[dim]Tip: type an OLD version number to see the optimistic-lock conflict.[/]")
        body: dict[str, Any] = {"version": IntPrompt.ask("Version you are editing", default=cur.json()["version"])}
        if (t := opt_str("New title")):
            body["title"] = t
        if (s := opt_str(f"New status {STATUSES}")):
            body["status"] = s
        if (p := opt_str(f"New priority {PRIORITIES}")):
            body["priority"] = p
        if (a := opt_int("New assignee id")) is not None:
            body["assignee_id"] = a
        r = api.call("PATCH", f"/tasks/{tid}", body=body)
        if r.is_success:
            console.print(tasks_table([r.json()]))

    def delete() -> None:
        tid = IntPrompt.ask("Task id")
        if Confirm.ask(f"Delete task {tid}?"):
            api.call("DELETE", f"/tasks/{tid}", params={"version": opt_int("Require version (blank = skip)")})

    def history() -> None:
        tid = IntPrompt.ask("Task id")
        show_list(api.call("GET", f"/tasks/{tid}/audit-logs"), audit_table)

    menu("Tasks", [
        ("List / filter tasks", list_tasks), ("Create task", create),
        ("Update task (optimistic lock)", update), ("Delete task", delete), ("Task history", history),
    ])


def audit_menu() -> None:
    menu("Audit log", [
        ("All entries", lambda: show_list(api.call("GET", "/audit-logs", params={"limit": 50}), audit_table)),
        ("Entries by actor", lambda: show_list(
            api.call("GET", "/audit-logs", params={"actor_id": IntPrompt.ask("Actor id"), "limit": 50}), audit_table)),
    ])


def set_actor() -> None:
    v = opt_int("Acting user id (recorded in the audit log)")
    api.actor = v
    console.print(f"[green]Now acting as {v}[/]" if v else "[yellow]Actor cleared[/]")


# ------------------------------------------------------------------ guided demo
class Demo:
    def __init__(self, auto: bool) -> None:
        self.auto = auto
        self.n = 0

    def step(self, title: str, narration: str) -> None:
        self.n += 1
        console.print()
        console.print(Rule(f"[bold cyan]Step {self.n}: {title}"))
        console.print(narration)
        if not self.auto:
            Prompt.ask("[dim]Press Enter to run[/]", default="", show_default=False)
        else:
            time.sleep(0.2)

    def expect(self, r: httpx.Response, status: int) -> dict[str, Any]:
        if r.status_code != status:
            console.print(f"[bold red]Unexpected status {r.status_code} (wanted {status}) - is the database empty/migrated?[/]")
            sys.exit(1)
        return r.json() if r.content else {}

    def run(self) -> None:
        tag = str(int(time.time()))[-6:]
        console.print(Panel.fit("[bold]Task Management API - guided demo[/]\nEvery line starting with -> is a real HTTP call.",
                                border_style="cyan"))
        api.actor = None

        self.step("Create two users", "Users are the people who own projects and get tasks assigned.")
        ada = self.expect(api.call("POST", "/users", body={"email": f"ada{tag}@example.com", "name": "Ada"}), 201)
        bob = self.expect(api.call("POST", "/users", body={"email": f"bob{tag}@example.com", "name": "Bob"}), 201)

        self.step("Create a project", "Ada owns it. The owner is automatically added as an admin member.")
        proj = self.expect(api.call("POST", "/projects", body={
            "owner_id": ada["id"], "name": f"Website redesign {tag}", "description": "Q1 launch"}), 201)
        show_list(api.call("GET", f"/projects/{proj['id']}/members"), members_table)

        self.step("Add Bob to the project", "Only project members can be assigned tasks.")
        self.expect(api.call("POST", f"/projects/{proj['id']}/members", body={"user_id": bob["id"], "role": "member"}), 201)

        self.step("Create a task (as Ada)", "Ada is the 'actor': the audit log will record that she did this.")
        api.actor = ada["id"]
        task = self.expect(api.call("POST", "/tasks", body={
            "project_id": proj["id"], "title": "Design landing page", "assignee_id": bob["id"], "priority": "high"}), 201)
        console.print(tasks_table([task]))

        self.step("Bob and Ada both open the task", "Both of them now see version 1. Bob finishes first and saves.")
        api.actor = bob["id"]
        task = self.expect(api.call("PATCH", f"/tasks/{task['id']}", body={"version": 1, "status": "in_progress"}), 200)
        console.print(tasks_table([task]))
        console.print("[green]Saved. The task moved to version 2.[/]")

        self.step("Ada saves her stale copy -> conflict", "Ada still holds version 1. Instead of silently overwriting Bob's work, the API refuses.")
        api.actor = ada["id"]
        self.expect(api.call("PATCH", f"/tasks/{task['id']}", body={"version": 1, "title": "Ada's rename"}), 409)
        console.print("[yellow]Nothing was overwritten. Ada must reload (version 2) and retry.[/]")
        retry = self.expect(api.call("PATCH", f"/tasks/{task['id']}", body={"version": 2, "title": "Design new landing page"}), 200)
        console.print(tasks_table([retry]))

        self.step("A real race: 8 simultaneous edits", "Eight clients all try to save version 3 at the same moment.")
        v = retry["version"]

        def one(i: int) -> int:
            with httpx.Client(base_url=f"{API_URL}/api/v1", timeout=10) as c:
                return c.patch(f"/tasks/{task['id']}", json={"version": v, "title": f"writer-{i}"}).status_code

        with ThreadPoolExecutor(8) as ex:
            codes = Counter(ex.map(one, range(8)))
        console.print(f"Results: [green]{codes.get(200, 0)} x 200 OK[/], [red]{codes.get(409, 0)} x 409 Conflict[/]")
        final = self.expect(api.call("GET", f"/tasks/{task['id']}", quiet=True), 200)
        console.print(f"Exactly one writer won; version went {v} -> {final['version']}, title = {final['title']!r}")

        self.step("The audit trail", "Every change is recorded with who made it and the before/after values.")
        show_list(api.call("GET", f"/tasks/{task['id']}/audit-logs"), audit_table)

        self.step("Business rule: assignee must be a member", "Eve exists but is not in the project, so assigning her is rejected (422).")
        eve = self.expect(api.call("POST", "/users", body={"email": f"eve{tag}@example.com", "name": "Eve"}), 201)
        self.expect(api.call("PATCH", f"/tasks/{task['id']}", body={"version": final["version"], "assignee_id": eve["id"]}), 422)

        self.step("Data integrity: duplicate email", "The database's unique constraint is reported as a clean 409.")
        self.expect(api.call("POST", "/users", body={"email": f"ADA{tag}@example.com", "name": "Imposter"}), 409)

        self.step("Data integrity: cannot delete a project owner", "Ada owns a project, so deleting her is blocked by the foreign key (RESTRICT).")
        self.expect(api.call("DELETE", f"/users/{ada['id']}"), 409)

        self.step("Delete the task, then read history", "Deletion is audited too. The task id survives inside the log entry.")
        api.actor = ada["id"]
        self.expect(api.call("DELETE", f"/tasks/{task['id']}"), 204)
        show_list(api.call("GET", "/audit-logs", params={"actor_id": ada["id"], "limit": 5}), audit_table)

        console.print(Panel.fit("[bold green]Demo complete[/]", border_style="green"))


# ------------------------------------------------------------------------ main
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--demo", action="store_true", help="run the guided demo then exit")
    ap.add_argument("--auto", action="store_true", help="with --demo: do not pause between steps")
    args = ap.parse_args()

    try:
        health = httpx.get(f"{API_URL}/health", timeout=5).json()
    except httpx.HTTPError:
        console.print(f"[bold red]Cannot reach the API at {API_URL}.[/]\n"
                      "Start it first:  docker compose up -d ; alembic upgrade head ; uvicorn app.main:app")
        sys.exit(1)
    console.print(f"[green]Connected[/] to {API_URL} (env: {health.get('env')})")

    if args.demo:
        Demo(args.auto).run()
        return
    menu("Task Management API", [
        ("Guided demo (narrated walkthrough)", lambda: Demo(False).run()),
        ("Users", users_menu), ("Projects & members", projects_menu), ("Tasks", tasks_menu),
        ("Audit log", audit_menu), ("Set acting user (X-Actor-Id)", set_actor),
    ])


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        console.print("\n[dim]bye[/]")
