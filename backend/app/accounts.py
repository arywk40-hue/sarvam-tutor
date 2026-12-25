"""Optional accounts: Sign in with Google, and one private shelf for each person in Postgres.

A shelf holds the same records as the browser's own storage (chats, PDFs, progress), so an account only adds syncing. Without
GOOGLE_CLIENT_ID and DATABASE_URL the app works as before, with everything in the browser.
"""

import hashlib
import secrets
import threading
from collections.abc import Callable
from dataclasses import dataclass

import psycopg
from google.auth import exceptions as google_errors
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token
from psycopg_pool import ConnectionPool, PoolTimeout

from app.errors import AppError
from app.store import new_id

DAYS = 30  # a sign-in lasts this long
SHELF_BYTES = 60_000_000  # for one person; the free database holds 1 GB for everyone
TABLES = """
CREATE TABLE IF NOT EXISTS people (id text PRIMARY KEY, google_id text UNIQUE NOT NULL, name text NOT NULL);
CREATE TABLE IF NOT EXISTS sign_ins (token_hash text PRIMARY KEY, person text NOT NULL REFERENCES people ON DELETE CASCADE, until timestamptz NOT NULL);
CREATE TABLE IF NOT EXISTS shelf (person text NOT NULL REFERENCES people ON DELETE CASCADE, key text NOT NULL, at bigint NOT NULL,
  data bytea, PRIMARY KEY (person, key));
ALTER TABLE shelf ALTER COLUMN data SET STORAGE EXTERNAL;
"""  # data is null for something that was deleted, so that other devices delete it too


@dataclass(frozen=True)
class Person:
    id: str
    name: str


def google_identity(credential: str, client_id: str) -> tuple[str, str]:
    """Google's id for the person and their first name. The library checks the signature, the audience, the issuer and the time."""
    try:
        claims = id_token.verify_oauth2_token(credential, google_requests.Request(), client_id, clock_skew_in_seconds=10)
    except google_errors.TransportError as e:
        raise AppError(503, "google_away", "Google could not be reached. Try again.") from e
    except (ValueError, google_errors.GoogleAuthError) as e:
        raise AppError(401, "bad_sign_in", "Google did not confirm this sign-in. Try again.") from e
    return claims["sub"], (claims.get("given_name") or claims.get("name") or "Student")[:60]


def hashed(token: str) -> str:
    """Only this is stored, so a copy of the database cannot be used to sign in."""
    return hashlib.sha256(token.encode()).hexdigest()


class Accounts:
    def __init__(self, database_url: str, client_id: str, identify: Callable[[str, str], tuple[str, str]] = google_identity) -> None:
        self.client_id, self._identify = client_id, identify
        self.on = bool(database_url and client_id)
        self._ready, self._lock = False, threading.Lock()
        # No connection is kept when nobody needs one, so that a free database can sleep.
        self._pool = ConnectionPool(database_url, min_size=0, max_size=5, max_idle=60, timeout=12, open=False,
                                    check=ConnectionPool.check_connection, kwargs={"connect_timeout": 10}) if self.on else None

    def _run[T](self, job: Callable[[psycopg.Connection], T]) -> T:
        if not self._pool:
            raise AppError(404, "no_accounts", "Accounts are not set up on this server.")
        try:
            with self._lock:
                if not self._ready:
                    self._pool.open()
                    with self._pool.connection() as c:
                        c.execute(TABLES)
                    self._ready = True
            with self._pool.connection() as c:
                return job(c)
        except (psycopg.Error, PoolTimeout) as e:
            raise AppError(503, "accounts_away", "Your account can't be reached right now. Your work is still saved in this browser.") from e

    def close(self) -> None:
        if self._pool and self._ready:
            self._pool.close()

    def sign_in(self, credential: str) -> tuple[Person, str]:
        if not self.on:
            raise AppError(404, "no_accounts", "Accounts are not set up on this server.")
        google_id, name = self._identify(credential, self.client_id)
        token = secrets.token_urlsafe(32)

        def job(c: psycopg.Connection) -> Person:
            who = c.execute("INSERT INTO people VALUES (%s, %s, %s) ON CONFLICT (google_id) DO UPDATE SET name = excluded.name RETURNING id, name",
                            (new_id(), google_id, name)).fetchone()
            c.execute("DELETE FROM sign_ins WHERE until < now()")
            c.execute("INSERT INTO sign_ins VALUES (%s, %s, now() + make_interval(days => %s))", (hashed(token), who[0], DAYS))
            return Person(*who)
        return self._run(job), token

    def who(self, token: str | None) -> Person | None:
        if not token or not self.on:
            return None
        found = self._run(lambda c: c.execute("SELECT p.id, p.name FROM sign_ins s JOIN people p ON p.id = s.person WHERE s.token_hash = %s AND s.until > now()",
                                              (hashed(token),)).fetchone())
        return Person(*found) if found else None

    def sign_out(self, token: str | None) -> None:
        if token and self.on:
            self._run(lambda c: c.execute("DELETE FROM sign_ins WHERE token_hash = %s", (hashed(token),)) and None)

    def delete(self, person: Person) -> None:
        """Everything about this person goes, on every device."""
        self._run(lambda c: c.execute("DELETE FROM people WHERE id = %s", (person.id,)) and None)

    # --- The shelf. Every query names the person, so nobody can reach another shelf. ---

    def shelf(self, person: Person) -> dict[str, dict]:
        rows = self._run(lambda c: c.execute("SELECT key, at, data IS NULL FROM shelf WHERE person = %s", (person.id,)).fetchall())
        return {key: {"at": at, "gone": gone} for key, at, gone in rows}

    def take(self, person: Person, key: str) -> bytes:
        row = self._run(lambda c: c.execute("SELECT data FROM shelf WHERE person = %s AND key = %s AND data IS NOT NULL", (person.id, key), binary=True).fetchone())
        if not row:
            raise AppError(404, "not_saved", "This is not in your account.")
        return bytes(row[0])

    def put(self, person: Person, key: str, at: int, data: bytes | None) -> None:
        """The newest version stays, whatever order two devices send theirs in. None marks it as deleted."""
        def job(c: psycopg.Connection) -> None:
            c.execute("SELECT 1 FROM people WHERE id = %s FOR UPDATE", (person.id,))  # one save at a time, so the sum below is right
            if data is not None:
                used, count = c.execute("SELECT coalesce(sum(length(data)), 0), count(*) FROM shelf WHERE person = %s AND key <> %s", (person.id, key)).fetchone()
                if used + len(data) > SHELF_BYTES or count > 2000:
                    raise AppError(413, "account_full", "Your account is full. Forget some old notes to make room.")
            c.execute("INSERT INTO shelf VALUES (%s, %s, %s, %s) ON CONFLICT (person, key) DO UPDATE SET at = excluded.at, data = excluded.data "
                      "WHERE shelf.at <= excluded.at", (person.id, key, at, data))
        self._run(job)
