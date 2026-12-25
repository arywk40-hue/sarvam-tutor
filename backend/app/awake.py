"""Keep a free Render server from falling asleep.

Render stops a free server after 15 minutes without a visitor. Waking takes about a minute, and the notes in memory are gone. So
the app visits its own public address. This cannot wake a server that is already asleep: the next visitor does that.
"""

import asyncio
import logging

import httpx

EVERY_SECONDS = 60
log = logging.getLogger(__name__)


async def keep_awake(address: str, every: float = EVERY_SECONDS, transport: httpx.AsyncBaseTransport | None = None) -> None:
    async with httpx.AsyncClient(timeout=20, transport=transport) as client:
        while True:
            await asyncio.sleep(every)
            try:
                await client.get(f"{address}/api/health")
            except httpx.HTTPError as e:  # one missed visit does no harm
                log.warning("Could not visit %s: %s", address, type(e).__name__)
