"""Concurrency and fault isolation of the intake channels (no database needed)."""
from app.services.intake_service import IntakeService


async def test_async_intake_concurrency_and_fault_isolation():
    intake = IntakeService(ticket_service=None)
    seq_tickets, seq_time = await intake.run_sequential()
    conc_tickets, errors, conc_time = await intake.run_concurrent()

    assert len(seq_tickets) == len(conc_tickets) == 8
    assert errors == []
    assert conc_time < seq_time

    # phone fails, email + chat still return their 6 tickets
    partial, partial_errors, _ = await intake.run_concurrent(frozenset({"phone"}))
    assert len(partial) == 6
    assert len(partial_errors) == 1 and "phone" in partial_errors[0]
