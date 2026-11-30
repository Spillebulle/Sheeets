"""The server's storage: a SQLite file and content-addressed blobs.  No engine."""

import sqlite3

from sheeets.server.config import Settings
from sheeets.server.store import Store


def test_the_same_bytes_are_stored_once(tmp_path):
    store = Store(Settings(data=tmp_path))
    first = store.put_blob(b"a page")
    second = store.put_blob(b"a page")
    assert first == second
    assert store.blob_path(first).read_bytes() == b"a page"
    assert len([p for p in (tmp_path / "blobs").rglob("*") if p.is_file()]) == 1


def test_a_fresh_data_folder_gets_the_schema(tmp_path):
    Store(Settings(data=tmp_path))
    columns = {row[1] for row in sqlite3.connect(tmp_path / "sheeets.db").execute(
        "PRAGMA table_info(jobs)")}
    assert {"state", "lease_until", "worker_id", "done", "total"} <= columns


def test_the_store_reopens_without_losing_rows(tmp_path):
    store = Store(Settings(data=tmp_path))
    with store.db() as db:
        db.execute("INSERT INTO accounts (id, name, password_hash, created) VALUES (?,?,?,?)",
                   ("a1", "me", "x", 0))
    again = Store(Settings(data=tmp_path))
    with again.db() as db:
        assert db.execute("SELECT name FROM accounts").fetchone()[0] == "me"


def test_ids_are_random_strings_not_counters(tmp_path):
    store = Store(Settings(data=tmp_path))
    ids = {store.new_id() for _ in range(50)}
    assert len(ids) == 50 and all(isinstance(i, str) and len(i) >= 12 for i in ids)


def test_settings_read_the_data_folder_from_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("SHEEETS_DATA", str(tmp_path))
    monkeypatch.setenv("SHEEETS_MAX_UPLOAD_MB", "5")
    settings = Settings.from_env()
    assert settings.data == tmp_path and settings.max_upload_bytes == 5 * 2**20


def test_a_read_does_not_wait_for_a_write_in_progress(tmp_path):
    """A finished reading being stored held the write lock while every progress
    stream's read waited on it, freezing the server (review finding I2)."""
    import threading

    store = Store(Settings(data=tmp_path, busy_seconds=1))
    holding, release = threading.Event(), threading.Event()

    def writer():
        with store.db() as db:
            db.execute("INSERT INTO accounts VALUES ('a', 'me', 'x', 0)")
            holding.set()
            release.wait(5)

    thread = threading.Thread(target=writer)
    thread.start()
    holding.wait(5)
    try:
        with store.db(write=False) as db:
            assert db.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] == 0
    finally:
        release.set()
        thread.join()


def test_an_older_data_folder_gains_new_columns(tmp_path):
    import sqlite3 as sq

    Store(Settings(data=tmp_path))
    with sq.connect(tmp_path / "sheeets.db") as db:
        db.execute("ALTER TABLE jobs DROP COLUMN attempts")
    Store(Settings(data=tmp_path))
    columns = {row[1] for row in sq.connect(tmp_path / "sheeets.db").execute("PRAGMA table_info(jobs)")}
    assert "attempts" in columns
