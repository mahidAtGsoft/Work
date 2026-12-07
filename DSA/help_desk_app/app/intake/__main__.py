"""Benchmark demo: python -m app.intake"""
import asyncio

from app.core.db import create_pool
from app.services.intake_service import IntakeService
from app.services.ticket_service import TicketService


async def main() -> None:
    pool = await create_pool()
    try:
        intake = IntakeService(TicketService(pool))

        seq_tickets, seq_time = await intake.run_sequential()
        print(f"Sequential: {len(seq_tickets)} tickets in {seq_time:.2f}s")

        conc_tickets, errors, conc_time = await intake.run_concurrent()
        print(f"Concurrent: {len(conc_tickets)} tickets in {conc_time:.2f}s (errors: {len(errors)})")

        partial, partial_errors, partial_time = await intake.run_concurrent(frozenset({"phone"}))
        print(
            f"Fault-isolated: {len(partial)} tickets in {partial_time:.2f}s "
            f"| failed -> {partial_errors}"
        )

        saved_ids = await intake.save_tickets(conc_tickets, max_concurrent=5)
        print(f"Saved {len(saved_ids)} tickets to Postgres (IDs: {saved_ids[0]}..{saved_ids[-1]})")
    finally:
        await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
