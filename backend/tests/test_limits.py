"""Limits for a public link."""

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.errors import AppError
from app.limits import SCAN_COST, Limits, cost
from app.main import create_app
from tests.fakes import PAGE_1, FakeSarvam, make_pdf


def test_minute_limit_is_per_visitor_and_passes():
    now = [1000.0]
    limits = Limits(2, 0, clock=lambda: now[0])
    limits.spend("a"), limits.spend("a"), limits.spend("b")
    with pytest.raises(AppError) as e:
        limits.spend("a")
    assert e.value.code == "slow_down"
    now[0] += 61
    limits.spend("a")


def test_daily_limit_covers_everyone_and_resets():
    now = [86400.0]
    limits = Limits(0, 11, clock=lambda: now[0])
    limits.spend("a", SCAN_COST), limits.spend("b")
    with pytest.raises(AppError) as e:
        limits.spend("c")
    assert e.value.code == "daily_limit"
    now[0] += 86400
    limits.spend("c")


@pytest.mark.parametrize("method,path,price", [
    ("GET", "/", 0), ("GET", "/api/health", 0), ("GET", "/api/documents/x/file", 0), ("GET", "/api/documents/x/report", 0),
    ("POST", "/api/documents", 1), ("POST", "/api/documents/x/doubts", 1), ("GET", "/api/documents/x/doubts/y/speech", 1),
    ("GET", "/api/documents/x/doubts/y/text", 1), ("POST", "/api/documents/x/scan", SCAN_COST),
])
def test_only_paid_requests_count(method, path, price):
    assert cost(method, path) == price


def test_limit_reaches_the_browser_as_a_message():
    c = TestClient(create_app(Settings(requests_per_minute=1), FakeSarvam()))
    send = lambda: c.post("/api/documents", files={"file": ("n.pdf", make_pdf(PAGE_1), "application/pdf")})  # noqa: E731
    assert send().status_code == 201
    r = send()
    assert r.status_code == 429 and r.json()["error"]["code"] == "slow_down" and c.get("/api/health").status_code == 200
