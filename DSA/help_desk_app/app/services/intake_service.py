import asyncio
import time

from app.intake.channels import ChannelFetcher, build_fetchers
from app.services.ticket_service import TicketService


class IntakeService:
    def __init__(self, ticket_service: TicketService, fetchers: list[ChannelFetcher] | None = None):
        self._tickets = ticket_service
        self._fetchers = fetchers if fetchers is not None else build_fetchers()

    async def run_sequential(self) -> tuple[list[dict], float]:
        start = time.perf_counter()
        tickets: list[dict] = []
        for fetcher in self._fetchers:
            tickets.extend(await fetcher.fetch())
        return tickets, time.perf_counter() - start

    async def run_concurrent(
        self, fail_channels: frozenset[str] = frozenset()
    ) -> tuple[list[dict], list[str], float]:
        start = time.perf_counter()
        # return_exceptions=True keeps one broken channel from cancelling the rest
        results = await asyncio.gather(
            *(f.fetch(fail=f.name in fail_channels) for f in self._fetchers),
            return_exceptions=True,
        )

        tickets: list[dict] = []
        errors: list[str] = []
        for fetcher, result in zip(self._fetchers, results):
            if isinstance(result, Exception):
                errors.append(f"{fetcher.name}: {result}")
            else:
                tickets.extend(result)
        return tickets, errors, time.perf_counter() - start

    async def save_tickets(self, tickets: list[dict], max_concurrent: int = 5) -> list[int]:
        # cap active db writes at max_concurrent at a time
        sem = asyncio.Semaphore(max_concurrent)

        async def save_one(ticket: dict) -> int:
            async with sem:
                return await self._tickets.create_ticket(ticket["customer_id"], ticket["issue"])

        return list(await asyncio.gather(*(save_one(t) for t in tickets)))
