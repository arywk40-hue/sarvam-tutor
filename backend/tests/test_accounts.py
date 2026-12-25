"""Accounts, on a real Postgres that this file starts and stops. Without Postgres on the computer, those tests are skipped."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import accounts as module
from app.accounts import Accounts, google_identity
from app.config import Settings
from app.errors import AppError
from app.main import COOKIE, create_app
from tests.fakes import FakeSarvam

PLACES = [shutil.which("postgres"), *Path("/opt/homebrew/opt").glob("postgresql@*/bin/postgres"), *Path("/usr/lib/postgresql").glob("*/bin/postgres")]
BIN = next((Path(p).parent for p in PLACES if p), None)
GOOD = "x" * 30


@pytest.fixture(scope="module")
def database():
    if not BIN:
        pytest.skip("Postgres is not installed")
    folder = tempfile.mkdtemp(prefix="pg", dir="/tmp")  # a socket path must be short
    env = {**os.environ, "LC_ALL": "C"}
    subprocess.run([BIN / "initdb", "-D", f"{folder}/data", "-U", "tutor", "-A", "trust", "-E", "UTF8", "--no-sync"], check=True, capture_output=True, env=env)
    control = [BIN / "pg_ctl", "-D", f"{folder}/data", "-w", "-l", f"{folder}/log"]
    subprocess.run([*control, "-o", f"-c listen_addresses='' -k {folder} -F", "start"], check=True, capture_output=True, env=env)
    yield f"host={folder} user=tutor dbname=postgres"
    subprocess.run([*control, "-m", "immediate", "stop"], capture_output=True, env=env)
    shutil.rmtree(folder)


@pytest.fixture
def server(database):
    made = []

    def make(name="Asha", google_id=None):
        accounts = Accounts(database, "client", lambda credential, _: (google_id or name, name))
        made.append(accounts)
        return TestClient(create_app(Settings(), FakeSarvam(), accounts))
    yield make
    for a in made:
        a.close()
    with psycopg.connect(database) as c:
        c.execute("DROP TABLE IF EXISTS shelf, sign_ins, people")


def enter(c):
    r = c.post("/api/sign-in", json={"credential": GOOD})
    assert r.status_code == 200
    return r


def test_without_a_database_the_app_works_and_offers_no_sign_in():
    c = TestClient(create_app(Settings(google_client_id="only this"), FakeSarvam()))
    assert c.get("/api/me").json() == {"client_id": "", "calls": False, "person": None}
    assert c.post("/api/sign-in", json={"credential": GOOD}).status_code == 404
    assert c.get("/api/saved").status_code == 401


def test_signing_in_and_out(server):
    c = server()
    assert c.get("/api/me").json() == {"client_id": "client", "calls": False, "person": None}
    cookie = enter(c).headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie and "Path=/api" in cookie
    assert c.get("/api/me").json()["person"]["name"] == "Asha"
    token = c.cookies[COOKIE]
    c.post("/api/sign-out")
    assert c.get("/api/me").json()["person"] is None
    assert c.get("/api/saved", headers={"Cookie": f"{COOKIE}={token}"}).status_code == 401  # an old copy of the cookie is worthless


def test_the_cookie_is_only_sent_over_https_on_a_public_site(server):
    c = server()
    c.base_url = "https://tutor.example"
    assert "Secure" in enter(c).headers["set-cookie"]


def test_the_same_person_finds_the_same_shelf_on_another_device(server):
    phone, laptop = server(), server()
    enter(phone), enter(laptop)
    assert phone.put("/api/saved/chat:a-1?at=5", content=b'{"q": 1}').status_code == 204
    assert laptop.get("/api/saved").json() == {"chat:a-1": {"at": 5, "gone": False}}
    assert laptop.get("/api/saved/chat:a-1").content == b'{"q": 1}'


def test_nobody_reaches_another_shelf(server):
    asha, ravi = server("Asha"), server("Ravi")
    enter(asha), enter(ravi)
    asha.put("/api/saved/pdf:1?at=5", content=b"private")
    assert ravi.get("/api/saved").json() == {} and ravi.get("/api/saved/pdf:1").status_code == 404
    ravi.delete("/api/saved/pdf:1?at=9")
    ravi.put("/api/saved/pdf:1?at=9", content=b"mine")
    assert asha.get("/api/saved/pdf:1").content == b"private"
    ravi.delete("/api/me")
    assert asha.get("/api/saved/pdf:1").content == b"private" and ravi.get("/api/me").json()["person"] is None


def test_an_older_version_never_replaces_a_newer_one(server):
    c = server()
    enter(c)
    c.put("/api/saved/chat:1?at=9", content=b"new")
    c.put("/api/saved/chat:1?at=5", content=b"old")
    assert c.get("/api/saved/chat:1").content == b"new"
    c.delete("/api/saved/chat:1?at=10")
    c.put("/api/saved/chat:1?at=9", content=b"late")
    assert c.get("/api/saved").json() == {"chat:1": {"at": 10, "gone": True}} and c.get("/api/saved/chat:1").status_code == 404


def test_a_shelf_has_a_size(server, monkeypatch):
    c = server()
    enter(c)
    monkeypatch.setattr(module, "SHELF_BYTES", 100)
    assert c.put("/api/saved/pdf:1?at=1", content=b"x" * 80).status_code == 204
    assert c.put("/api/saved/pdf:1?at=2", content=b"x" * 90).status_code == 204  # it replaces itself
    assert c.put("/api/saved/pdf:2?at=1", content=b"x" * 80).json()["error"]["code"] == "account_full"
    assert c.put("/api/saved/chat:2?at=1", content=b"x" * 2_000_001).status_code == 413
    assert c.put("/api/saved/other:2?at=1", content=b"x").status_code == 422


def test_a_sign_in_ends_and_deleting_the_account_removes_everything(server, database):
    c = server()
    enter(c)
    c.put("/api/saved/chat:1?at=1", content=b"x")
    with psycopg.connect(database) as db:
        assert c.cookies[COOKIE] not in str(db.execute("SELECT * FROM sign_ins").fetchall())
        db.execute("UPDATE sign_ins SET until = now() - interval '1 second'")
    assert c.get("/api/me").json()["person"] is None
    c.cookies.clear()
    enter(c)
    assert c.delete("/api/me").status_code == 204
    with psycopg.connect(database) as db:
        assert [db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("people", "sign_ins", "shelf")] == [0, 0, 0]


def test_studying_goes_on_when_the_database_is_away(monkeypatch):
    accounts = Accounts("host=/nowhere dbname=x", "client", lambda *_: ("a", "A"))
    accounts._pool.timeout = 0.3
    c = TestClient(create_app(Settings(), FakeSarvam(), accounts))
    assert c.get("/api/me").status_code == 200  # a guest never needs the database
    assert c.post("/api/sign-in", json={"credential": GOOD}).json()["error"]["code"] == "accounts_away"


def test_a_made_up_credential_is_refused(monkeypatch):
    with pytest.raises(AppError) as e:
        google_identity("not.a.token", "client")
    assert e.value.code == "bad_sign_in"


def test_only_a_token_for_this_app_counts(monkeypatch):
    asked = {}

    def verify(credential, request, audience, clock_skew_in_seconds):
        asked["audience"] = audience
        return {"sub": "123", "given_name": "Asha", "email": "a@example.com"}
    monkeypatch.setattr(module.id_token, "verify_oauth2_token", verify)
    assert google_identity(GOOD, "our-client") == ("123", "Asha") and asked["audience"] == "our-client"
