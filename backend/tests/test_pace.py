"""The queue in front of Sarvam, and pages that must stay fast while it is full."""

import threading
import time

import anyio
import httpx
import pytest

from app.config import Settings
from app.errors import AppError
from app.main import create_app
from app.pace import Pace
from app.sarvam import SarvamClient
from tests.fakes import PAGE_1, FakeSarvam, make_pdf


class Clock:
    def __init__(self):
        self.now, self.slept = 0.0, []

    def __call__(self):
        return self.now


def pace(limit, **kw):
    c = Clock()
    return c, Pace({"chat": limit}, clock=c, sleep=c.slept.append, **kw)


def test_calls_over_the_limit_wait_their_turn():
    c, p = pace(2, max_wait=200)
    for _ in range(6):
        p.wait("chat")
    assert c.slept == [60, 60, 120, 120]


def test_a_long_queue_is_refused_and_takes_no_turn():
    c, p = pace(1, max_wait=45)
    p.wait("chat")
    for _ in range(3):
        with pytest.raises(AppError) as e:
            p.wait("chat")
        assert e.value.code == "busy"
    c.now = 20
    p.wait("chat")
    assert c.slept == [40]


def test_no_limit_and_other_calls_pass():
    c, p = pace(0)
    for _ in range(100):
        p.wait("chat"), p.wait("translate")
    assert c.slept == []


def test_never_more_than_the_limit_in_any_window():
    sent, lock, start = [], threading.Lock(), threading.Barrier(30)
    p = Pace({"chat": 10}, window=.3, max_wait=5)

    def call():
        start.wait()
        p.wait("chat")
        with lock:
            sent.append(time.monotonic())
    threads = [threading.Thread(target=call) for _ in range(30)]
    [t.start() for t in threads], [t.join() for t in threads]
    sent.sort()
    assert len(sent) == 30 and all(b - a > .25 for a, b in zip(sent, sent[10:]))


def test_the_client_waits_before_it_calls(monkeypatch):
    s = SarvamClient(Settings(api_key="test"))
    seen = []
    monkeypatch.setattr(s._pace, "wait", seen.append)
    for what in ("chat", "decisions"):
        with s._call(what):
            pass
    assert seen == ["chat", "decisions"]


def test_pages_without_ai_answer_while_every_thread_waits():
    release = threading.Event()

    class Slow(FakeSarvam):
        def transcribe(self, audio, content_type):
            release.wait(10)
            return super().transcribe(audio, content_type)

    app = create_app(Settings(threads=1), Slow())

    async def go():
        async with app.router.lifespan_context(app), httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://t") as c:
            doc = (await c.post("/api/documents", files={"file": ("n.pdf", make_pdf(PAGE_1), "application/pdf")})).json()["id"]
            async with anyio.create_task_group() as tg:
                tg.start_soon(lambda: c.post(f"/api/documents/{doc}/transcribe", files={"audio": ("a", b"x", "audio/webm")}))
                await anyio.sleep(.2)
                with anyio.move_on_after(2) as late:
                    assert (await c.get(f"/api/documents/{doc}/session")).status_code == 200
                    assert (await c.get("/api/health")).status_code == 200
                release.set()
            assert not late.cancelled_caught
    anyio.run(go)
