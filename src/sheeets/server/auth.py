"""Accounts, sign-in and the tokens devices and workers carry.

The server is reachable from the internet (the owner's tablet on LTE), so
nothing here is a placeholder: passwords are argon2id hashes, a token is 32
random bytes of which only the sha256 is stored, and every device has its own
token that can be revoked without signing the others out.
"""

from __future__ import annotations

import hashlib
import secrets
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, VerifyMismatchError, InvalidHashError

from .store import Store

_hasher = PasswordHasher()
# Checked against when the name is unknown, so a wrong name takes as long as a
# wrong password and the timing says nothing about which names exist.
_DUMMY = _hasher.hash("not a password anyone has")


class AccountExists(Exception):
    pass


class BadCredentials(Exception):
    pass


class TooManyAttempts(Exception):
    pass


@dataclass
class Device:
    id: str
    account_id: str
    label: str
    kind: str
    created: float
    last_seen: float | None


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def accounts_exist(store: Store) -> bool:
    with store.db() as db:
        return db.execute("SELECT 1 FROM accounts LIMIT 1").fetchone() is not None


def create_account(store: Store, name: str, password: str) -> str:
    """The one account of milestone 1.  Returns its id."""
    name = name.strip()
    if not name:
        raise ValueError("Give the account a name.")
    if len(password) < 10:
        raise ValueError("Use at least 10 characters.")
    account = store.new_id()
    with store.db() as db:
        if db.execute("SELECT 1 FROM accounts LIMIT 1").fetchone():
            raise AccountExists("An account already exists on this server.")
        db.execute("INSERT INTO accounts (id, name, password_hash, created) VALUES (?,?,?,?)",
                   (account, name, _hasher.hash(password), time.time()))
    return account


def new_token(store: Store, account_id: str, label: str, kind: str = "device") -> str:
    token = secrets.token_urlsafe(32)
    with store.db() as db:
        db.execute("INSERT INTO devices (id, account_id, label, token_hash, kind, created) "
                   "VALUES (?,?,?,?,?,?)",
                   (store.new_id(), account_id, label.strip() or "Unnamed device",
                    _digest(token), kind, time.time()))
    return token


def sign_in(store: Store, name: str, password: str, label: str, kind: str = "device") -> str:
    with store.db() as db:
        row = db.execute("SELECT id, password_hash FROM accounts WHERE name = ?",
                         (name.strip(),)).fetchone()
    try:
        _hasher.verify(row["password_hash"] if row else _DUMMY, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        raise BadCredentials("That name and password do not match.") from None
    if row is None:
        raise BadCredentials("That name and password do not match.")
    return new_token(store, row["id"], label, kind)


def device_for(store: Store, token: str, kind: str | None = None) -> Device | None:
    """The device a token belongs to, or None if unknown, revoked or the wrong kind."""
    if not token:
        return None
    with store.db(write=False) as db:
        row = db.execute("SELECT * FROM devices WHERE token_hash = ? AND revoked = 0",
                         (_digest(token),)).fetchone()
    if row is None or (kind is not None and row["kind"] != kind):
        return None
    # Written once a minute and not for every request: each one had to wait
    # for whatever was being stored, and for the disk.
    now = time.time()
    if now - (row["last_seen"] or 0) > 60:
        with store.db() as db:
            db.execute("UPDATE devices SET last_seen = ? WHERE id = ?", (now, row["id"]))
    return Device(row["id"], row["account_id"], row["label"], row["kind"], row["created"], now)


def list_devices(store: Store, account_id: str) -> list[Device]:
    with store.db() as db:
        rows = db.execute("SELECT * FROM devices WHERE account_id = ? AND revoked = 0 "
                          "ORDER BY created", (account_id,)).fetchall()
    return [Device(r["id"], r["account_id"], r["label"], r["kind"], r["created"], r["last_seen"])
            for r in rows]


def revoke(store: Store, account_id: str, device_id: str) -> bool:
    with store.db() as db:
        changed = db.execute("UPDATE devices SET revoked = 1 WHERE id = ? AND account_id = ?",
                             (device_id, account_id)).rowcount
    return bool(changed)


class RateLimiter:
    """At most `attempts` failures per `window` seconds for one address, and at
    most `overall` failures in that window across every address.

    The per-address limit alone can be dodged by anyone who can make their
    address look different; the overall cap is what still stops guessing.
    Addresses with no failure inside the window are forgotten, so a stream of
    made-up addresses cannot grow the table without bound.
    """

    OVERALL = "*overall"

    def __init__(self, attempts: int = 5, window: float = 300, overall: int = 50,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.attempts, self.window, self.overall, self.clock = attempts, window, overall, clock
        self._failures: dict[str, deque[float]] = {}

    def _prune(self) -> None:
        cutoff = self.clock() - self.window
        for key in list(self._failures):
            failures = self._failures[key]
            while failures and failures[0] <= cutoff:
                failures.popleft()
            if not failures:
                del self._failures[key]

    def check(self, key: str) -> None:
        self._prune()
        if (len(self._failures.get(key, ())) >= self.attempts
                or len(self._failures.get(self.OVERALL, ())) >= self.overall):
            raise TooManyAttempts("Too many failed sign-ins. Wait five minutes and try again.")

    def fail(self, key: str) -> None:
        now = self.clock()
        for name in (key, self.OVERALL):
            self._failures.setdefault(name, deque()).append(now)

    def clear(self, key: str) -> None:
        self._failures.pop(key, None)
