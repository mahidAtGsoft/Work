"""Strategy pattern: each ticket channel is an interchangeable ChannelFetcher."""
import asyncio
from typing import Protocol


class ChannelFetcher(Protocol):
    name: str

    async def fetch(self, fail: bool = False) -> list[dict]: ...


class EmailChannel:
    name = "email"

    async def fetch(self, fail: bool = False) -> list[dict]:
        await asyncio.sleep(1.0)
        if fail:
            raise ConnectionError("email server timed out")
        return [
            {"customer_id": 1, "issue": "[email] cannot reset account password"},
            {"customer_id": 2, "issue": "[email] duplicate charge on invoice"},
            {"customer_id": 3, "issue": "[email] 2fa code not arriving"},
        ]


class ChatChannel:
    name = "chat"

    async def fetch(self, fail: bool = False) -> list[dict]:
        await asyncio.sleep(0.8)
        if fail:
            raise TimeoutError("chat websocket disconnected")
        return [
            {"customer_id": 4, "issue": "[chat] dashboard fails to load"},
            {"customer_id": 5, "issue": "[chat] export button unresponsive"},
            {"customer_id": 6, "issue": "[chat] need help upgrading plan"},
        ]


class PhoneChannel:
    name = "phone"

    async def fetch(self, fail: bool = False) -> list[dict]:
        await asyncio.sleep(1.2)
        if fail:
            raise RuntimeError("phone webhook returned 503")
        return [
            {"customer_id": 7, "issue": "[phone] complete service outage"},
            {"customer_id": 8, "issue": "[phone] locked out after failed logins"},
        ]


def build_fetchers() -> list[ChannelFetcher]:
    """Factory: the one place that decides which channels exist."""
    return [EmailChannel(), ChatChannel(), PhoneChannel()]
