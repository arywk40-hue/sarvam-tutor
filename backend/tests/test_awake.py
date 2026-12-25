import asyncio

import httpx
from fastapi.testclient import TestClient

from app import main
from app.awake import keep_awake
from app.config import Settings, load_settings
from tests.fakes import FakeSarvam


def test_it_goes_on_visiting_after_a_failed_visit():
    visits = []

    def answer(request: httpx.Request) -> httpx.Response:
        visits.append(str(request.url))
        if len(visits) == 1:
            raise httpx.ConnectError("no network")
        return httpx.Response(200)

    async def run():
        task = asyncio.create_task(keep_awake("https://tutor.example", 0.001, httpx.MockTransport(answer)))
        async with asyncio.timeout(5):
            while len(visits) < 3:
                await asyncio.sleep(0.001)
        task.cancel()

    asyncio.run(run())
    assert set(visits) == {"https://tutor.example/api/health"}


def test_it_runs_only_where_there_is_a_public_address_and_stops_with_the_app(monkeypatch):
    seen = []

    async def pretend(address):
        seen.append(address)
        try:
            await asyncio.sleep(60)
        finally:
            seen.append("stopped")

    monkeypatch.setattr(main, "keep_awake", pretend)
    with TestClient(main.create_app(Settings(), FakeSarvam())) as c:
        c.get("/api/health")
    assert seen == []
    with TestClient(main.create_app(Settings(public_url="https://tutor.example"), FakeSarvam())) as c:
        c.get("/api/health")
    assert seen == ["https://tutor.example", "stopped"]


def test_render_gives_the_address(monkeypatch):
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://tutor.example/")
    assert load_settings().public_url == "https://tutor.example"
