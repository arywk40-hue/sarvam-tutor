"""How many students can one server help at once? Uses a fake Sarvam with the real rate limits, so it spends no credits.

Run from backend/:  .venv/bin/python ../eval/load_test.py [students ...]
Time runs ten times faster than in life: a minute's limit is counted over 6 seconds and a 2.5 second model call takes 0.25.
Answer times are printed in real-life seconds. They show how this server queues work, not how fast or good Sarvam is.
"""

import multiprocessing
import sys
import threading
import time
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.config import Settings  # noqa: E402
from app.errors import AppError  # noqa: E402
from app.main import create_app  # noqa: E402
from tests.fakes import GOOD_ANSWER, PAGE_1, FakeSarvam, make_pdf  # noqa: E402

try:
    from app.pace import Pace
except ImportError:  # before pacing was added
    Pace = None

SPEED = 10
LIMITS = {"chat": 60, "decisions": 120}
SECONDS = {"chat": 2.5, "decisions": 0.5}


class LimitedSarvam(FakeSarvam):
    """Refuses calls above the limit, like the real API."""

    def __init__(self, paced: bool):
        super().__init__(GOOD_ANSWER)
        self.seen = {k: deque() for k in LIMITS}
        self.lock = threading.Lock()
        self.pace = Pace(LIMITS, window=60 / SPEED, max_wait=70 / SPEED) if paced else None

    def _spend(self, kind: str) -> None:
        if self.pace:
            self.pace.wait(kind)
        with self.lock:
            now, seen = time.monotonic(), self.seen[kind]
            while seen and seen[0] <= now - 60 / SPEED:
                seen.popleft()
            if len(seen) >= LIMITS[kind]:
                raise AppError(429, "rate_limited", "Sarvam is receiving too many requests.")
            seen.append(now)
        time.sleep(SECONDS[kind] / SPEED)

    def json(self, *a):
        self._spend("chat")
        return super().json(*a)

    def probability(self, *a):
        self._spend("decisions")
        return super().probability(*a)

    def choose(self, *a):
        self._spend("decisions")
        return super().choose(*a)


def serve(paced: bool, port: int) -> None:
    uvicorn.run(create_app(Settings(), LimitedSarvam(paced)), port=port, log_level="error")


def run(students: int, paced: bool, port: int) -> None:
    server = multiprocessing.get_context("spawn").Process(target=serve, args=(paced, port), daemon=True)
    server.start()
    base = f"http://127.0.0.1:{port}/api"
    for _ in range(200):
        try:
            httpx.get(f"{base}/health")
            break
        except httpx.TransportError:
            time.sleep(.1)
    pdf = make_pdf(PAGE_1)
    with httpx.Client(timeout=60, limits=httpx.Limits(max_connections=1000)) as c, ThreadPoolExecutor(students + 1) as pool:
        docs = [c.post(f"{base}/documents", files={"file": ("n.pdf", pdf, "application/pdf")}).json()["id"] for _ in range(students)]
        done, quick = threading.Event(), []

        def light() -> None:  # a request that needs no model, such as turning a page
            while not done.is_set():
                t = time.monotonic()
                c.get(f"{base}/documents/{docs[0]}/report")
                quick.append(time.monotonic() - t)
                time.sleep(.02)

        def ask(doc: str) -> tuple[str, float]:
            t = time.monotonic()
            r = c.post(f"{base}/documents/{doc}/doubts", json={"question": "learning rate?"})
            return "ok" if r.status_code == 201 else r.json()["error"]["code"], (time.monotonic() - t) * SPEED

        watch = pool.submit(light)
        out = list(pool.map(ask, docs))
        done.set()
        watch.result()
    server.terminate()
    good = sorted(s for code, s in out if code == "ok")
    errors = {k: n for k, n in Counter(code for code, _ in out).items() if k != "ok"}
    pick = lambda q: good[min(len(good) - 1, int(q * len(good)))] if good else float("nan")  # noqa: E731
    print(f"{students:>4} students  paced={paced!s:<5}  answered {len(good):>3}  median {pick(.5):5.1f}s  slowest {pick(1):5.1f}s  "
          f"page without AI, worst {max(quick) * 1000:4.0f} ms  errors {errors or 'none'}", flush=True)


if __name__ == "__main__":
    port = 8100
    for n in [int(x) for x in sys.argv[1:]] or [10, 50, 100]:
        for paced in ([False, True] if Pace else [False]):
            run(n, paced, port)
            port += 1
