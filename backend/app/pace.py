"""A queue in front of Sarvam. Its limits count calls per minute for the whole account, so when many students ask at once,
later calls wait for their turn instead of failing.

A burst uses up the whole minute at once, so the longest wait has to be a little more than a minute to be of any use."""

import threading
import time
from collections import deque
from collections.abc import Callable

from app.errors import AppError


class Pace:
    def __init__(self, per_minute: dict[str, int], window: float = 60, max_wait: float = 70,
                 clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep):
        self._window, self._max_wait, self._clock, self._sleep = window, max_wait, clock, sleep
        self._turns: dict[str, deque[float]] = {k: deque(maxlen=n) for k, n in per_minute.items() if n}
        self._lock = threading.Lock()

    def wait(self, kind: str) -> None:
        """Return when this call may be sent. Calls go in the order they came. Too long a queue is refused at once."""
        if kind not in self._turns:
            return
        with self._lock:
            turns, now = self._turns[kind], self._clock()
            # A full deque holds the last N turns, so this call may go one window after the oldest of them.
            at = max(now, turns[0] + self._window) if len(turns) == turns.maxlen else now
            if at - now > self._max_wait:
                raise AppError(503, "busy", "Many students are asking right now. Try again in about a minute.")
            turns.append(at)
        if at > now:
            self._sleep(at - now)
