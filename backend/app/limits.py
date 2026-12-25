"""Limits for a public link, so that strangers cannot use up the Sarvam credits. Kept in memory: a restart resets them."""

import threading
import time
from collections import defaultdict, deque

from app.errors import AppError

SCAN_COST = 10  # a scan can bill 20 pages
SUMMARY_COST = 5  # one section, one model call
PAPER_COST = 8  # writing a paper takes about as many model calls as eight doubts


class Limits:
    def __init__(self, per_minute: int, per_day: int, clock=time.time):
        self._per_minute, self._per_day, self._clock = per_minute, per_day, clock
        self._recent: dict[str, deque[float]] = defaultdict(deque)
        self._day, self._used = 0, 0
        self._lock = threading.Lock()

    def spend(self, visitor: str, cost: int = 1) -> None:
        """Count one paid request. A limit of 0 means no limit."""
        now = self._clock()
        with self._lock:
            if self._per_minute:
                recent = self._recent[visitor]
                while recent and recent[0] <= now - 60:
                    recent.popleft()
                if len(recent) >= self._per_minute:
                    raise AppError(429, "slow_down", "That was a lot of requests in a minute. Wait a little, then try again.")
            if int(now // 86400) != self._day:
                self._day, self._used = int(now // 86400), 0
            if self._per_day and self._used + cost > self._per_day:
                raise AppError(429, "daily_limit", "This demo has reached its limit for today. Please come back tomorrow.")
            self._used += cost
            if self._per_minute:
                recent.append(now)
                if len(self._recent) > 5000:  # forget visitors who left
                    for v in [v for v, r in self._recent.items() if not r or r[-1] <= now - 60]:
                        del self._recent[v]


def cost(method: str, path: str) -> int:
    """0 for requests that never call Sarvam."""
    if not path.startswith("/api/documents"):
        return 0
    if path.endswith("/scan"):
        return SCAN_COST
    if path.endswith("/summaries"):
        return SUMMARY_COST
    if path.endswith("/papers"):
        return PAPER_COST
    if path.endswith(("/start", "/again", "/read")) or ("/quiz/" in path and path.endswith("/answer")):
        return 0
    return int(method == "POST" or path.endswith(("/speech", "/text")))
