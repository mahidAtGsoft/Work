"""Temporary CLI front-end over the services (replaced by the FastAPI routers).

Run: python -m app.cli
"""
import asyncio

from app.core.db import create_pool
from app.core.errors import AgentNotFound, CustomerNotFound, TicketNotFound
from app.services.intake_service import IntakeService
from app.services.ticket_service import CLI_ADMIN, TicketService


def read_int(prompt: str) -> int | None:
    raw = input(prompt).strip()
    try:
        return int(raw)
    except ValueError:
        print("Please enter a valid number.")
        return None


async def list_open_tickets(tickets: TicketService) -> None:
    rows = await tickets.list_open(10)
    if not rows:
        print("\nNo open tickets.")
        return
    print(f"\nLatest {len(rows)} open tickets:")
    for r in rows:
        print(f"  #{r['id']} | {r['customer']} | Agent: {r['agent']} | {r['issue']}")


async def create_ticket(tickets: TicketService) -> None:
    customer_id = read_int("Customer ID (1-2500): ")
    if customer_id is None:
        return
    issue = input("Issue description: ").strip()
    if not issue:
        print("Issue cannot be empty.")
        return
    try:
        ticket_id = await tickets.create_ticket(customer_id, issue)
        print(f"Created ticket #{ticket_id} (audit event logged).")
    except CustomerNotFound:
        print(f"Customer ID {customer_id} does not exist.")


async def serve_ticket(tickets: TicketService) -> None:
    ticket_id = read_int("Ticket ID to serve: ")
    agent_id = read_int("Agent ID (1-25): ")
    if ticket_id is None or agent_id is None:
        return
    try:
        await tickets.serve_ticket(CLI_ADMIN, ticket_id, agent_id)
        print(f"Ticket #{ticket_id} is now in_progress with agent #{agent_id}.")
    except TicketNotFound:
        print(f"Ticket #{ticket_id} not found or not in 'open' status.")
    except AgentNotFound:
        print(f"Agent ID {agent_id} does not exist.")


async def resolve_ticket(tickets: TicketService) -> None:
    ticket_id = read_int("Ticket ID to resolve: ")
    if ticket_id is None:
        return
    try:
        await tickets.resolve_ticket(CLI_ADMIN, ticket_id)
        print(f"Resolved ticket #{ticket_id} (atomic transaction committed).")
    except TicketNotFound:
        print(f"Ticket #{ticket_id} not found or already resolved.")


async def view_ticket_events(tickets: TicketService) -> None:
    ticket_id = read_int("Ticket ID: ")
    if ticket_id is None:
        return
    rows = await tickets.get_events(CLI_ADMIN, ticket_id)
    if not rows:
        print(f"No events found for ticket #{ticket_id}.")
        return
    print(f"\nAudit trail for ticket #{ticket_id}:")
    for r in rows:
        ts = r["created_at"].strftime("%Y-%m-%d %H:%M:%S")
        print(f"  [{ts}] {r['event_type']} (by {r['agent']})")


async def trigger_async_intake(intake: IntakeService) -> None:
    fail_phone = input("Simulate phone channel failure? (y/n): ").strip().lower() == "y"
    print("Fetching tickets concurrently from email, chat, and phone...")
    fetched, errors, elapsed = await intake.run_concurrent(frozenset({"phone"}) if fail_phone else frozenset())
    saved_ids = await intake.save_tickets(fetched, max_concurrent=5)
    if saved_ids:
        print(f"Fetched & saved {len(saved_ids)} tickets in {elapsed:.2f}s (IDs: {saved_ids[0]}..{saved_ids[-1]})")
    else:
        print("No tickets fetched.")
    if errors:
        print(f"Channel errors isolated -> {errors}")


async def show_team_stats(tickets: TicketService) -> None:
    rows = await tickets.team_stats(CLI_ADMIN)
    print("\nTeam Performance:")
    for r in rows:
        avg_hours = r["avg_time"].total_seconds() / 3600
        print(f"  {r['team']:<20} | Resolved: {r['resolved_count']:<6} | Avg time: {avg_hours:.1f} hrs")


async def main() -> None:
    pool = await create_pool()
    tickets = TicketService(pool)
    intake = IntakeService(tickets)
    try:
        while True:
            print("\n=== Help Desk (PostgreSQL) ===")
            print("1. List latest open tickets")
            print("2. Create ticket")
            print("3. Assign / serve ticket")
            print("4. Resolve ticket")
            print("5. View ticket audit log")
            print("6. Run async multi-channel intake")
            print("7. Team resolution stats")
            print("0. Exit")

            choice = input("Select option: ").strip()
            if choice == "1":
                await list_open_tickets(tickets)
            elif choice == "2":
                await create_ticket(tickets)
            elif choice == "3":
                await serve_ticket(tickets)
            elif choice == "4":
                await resolve_ticket(tickets)
            elif choice == "5":
                await view_ticket_events(tickets)
            elif choice == "6":
                await trigger_async_intake(intake)
            elif choice == "7":
                await show_team_stats(tickets)
            elif choice == "0":
                break
            else:
                print("Invalid option.")
    finally:
        await pool.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nExiting.")
