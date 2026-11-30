"""Accounts, sign-in and device tokens."""

import pytest

from sheeets.server import auth
from sheeets.server.config import Settings
from sheeets.server.store import Store


@pytest.fixture
def store(tmp_path):
    return Store(Settings(data=tmp_path))


def test_only_a_hash_of_the_token_is_stored(store):
    auth.create_account(store, "me", "a long password")
    token = auth.sign_in(store, "me", "a long password", label="tablet")
    with store.db() as db:
        rows = [tuple(r) for r in db.execute("SELECT * FROM devices")]
    assert rows and not any(token in str(value) for row in rows for value in row)
    assert auth.device_for(store, token).label == "tablet"


def test_a_revoked_device_is_no_longer_signed_in(store):
    account = auth.create_account(store, "me", "a long password")
    token = auth.sign_in(store, "me", "a long password", label="tablet")
    device = auth.device_for(store, token)
    auth.revoke(store, account, device.id)
    assert auth.device_for(store, token) is None


def test_a_wrong_password_is_refused(store):
    auth.create_account(store, "me", "a long password")
    with pytest.raises(auth.BadCredentials):
        auth.sign_in(store, "me", "not the password", label="x")
    with pytest.raises(auth.BadCredentials):
        auth.sign_in(store, "nobody", "a long password", label="x")


def test_a_second_account_is_refused_in_milestone_one(store):
    auth.create_account(store, "me", "a long password")
    with pytest.raises(auth.AccountExists):
        auth.create_account(store, "you", "another long password")


def test_a_short_password_is_refused_with_a_sentence(store):
    with pytest.raises(ValueError, match="Use at least 10 characters."):
        auth.create_account(store, "me", "short")


def test_the_sixth_failed_sign_in_in_five_minutes_is_refused():
    clock = [1000.0]
    limiter = auth.RateLimiter(attempts=5, window=300, clock=lambda: clock[0])
    for _ in range(5):
        limiter.check("1.2.3.4")
        limiter.fail("1.2.3.4")
    with pytest.raises(auth.TooManyAttempts):
        limiter.check("1.2.3.4")
    limiter.check("5.6.7.8")
    clock[0] += 301
    limiter.check("1.2.3.4")


def test_a_worker_token_cannot_act_as_a_device(store):
    account = auth.create_account(store, "me", "a long password")
    token = auth.new_token(store, account, label="fridge", kind="worker")
    assert auth.device_for(store, token, kind="device") is None
    assert auth.device_for(store, token, kind="worker").label == "fridge"


def test_devices_are_listed_for_their_account(store):
    account = auth.create_account(store, "me", "a long password")
    auth.sign_in(store, "me", "a long password", label="tablet")
    auth.sign_in(store, "me", "a long password", label="laptop")
    assert sorted(d.label for d in auth.list_devices(store, account)) == ["laptop", "tablet"]


def test_failed_sign_ins_from_many_addresses_are_capped_overall():
    """Rotating the address a client claims got round a per-address limit
    (review finding C1); a cap over all addresses still stops the guessing."""
    clock = [0.0]
    limiter = auth.RateLimiter(attempts=5, window=300, overall=20, clock=lambda: clock[0])
    for n in range(20):
        limiter.check(f"10.0.0.{n}")
        limiter.fail(f"10.0.0.{n}")
    with pytest.raises(auth.TooManyAttempts):
        limiter.check("10.0.0.99")


def test_addresses_with_no_recent_failures_are_forgotten():
    clock = [0.0]
    limiter = auth.RateLimiter(attempts=5, window=300, clock=lambda: clock[0])
    for n in range(100):
        limiter.fail(f"10.0.0.{n}")
    clock[0] += 301
    limiter.check("1.1.1.1")
    assert len(limiter._failures) <= 1


def test_only_the_named_proxies_are_trusted_for_the_client_address(monkeypatch):
    """With every address trusted, uvicorn took the leftmost X-Forwarded-For
    entry, which the client writes itself (review finding C1)."""
    from sheeets.server.app import proxy_options

    monkeypatch.delenv("SHEEETS_TRUSTED_PROXIES", raising=False)
    assert proxy_options()["forwarded_allow_ips"] == "127.0.0.1"
    monkeypatch.setenv("SHEEETS_TRUSTED_PROXIES", "172.18.0.0/16")
    assert proxy_options() == {"proxy_headers": True, "forwarded_allow_ips": "172.18.0.0/16"}
    monkeypatch.setenv("SHEEETS_TRUSTED_PROXIES", "*")
    with pytest.raises(ValueError):
        proxy_options()
