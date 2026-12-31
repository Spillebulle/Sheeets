"""Where the server keeps things: one SQLite file and a folder of blobs.

A blob is named by the sha256 of its bytes, so the same scan uploaded twice is
stored once and a version's files can be fetched by any device that knows the
hash.  Row ids are random strings, not counters: later, records made on
different devices must not collide.
"""

from __future__ import annotations

import hashlib
import secrets
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .config import Settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL,
    created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS devices (
    id TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id),
    label TEXT NOT NULL, token_hash TEXT NOT NULL UNIQUE, kind TEXT NOT NULL,
    created REAL NOT NULL, last_seen REAL, revoked INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS pieces (
    id TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id),
    title TEXT NOT NULL, created REAL NOT NULL, current_version_id TEXT);
CREATE TABLE IF NOT EXISTS uploads (
    piece_id TEXT NOT NULL REFERENCES pieces(id), position INTEGER NOT NULL,
    sha TEXT NOT NULL, filename TEXT NOT NULL, media_type TEXT NOT NULL,
    PRIMARY KEY (piece_id, position));
CREATE TABLE IF NOT EXISTS versions (
    id TEXT PRIMARY KEY, piece_id TEXT NOT NULL REFERENCES pieces(id),
    parent_id TEXT, created REAL NOT NULL, provenance_json TEXT NOT NULL,
    musicxml_sha TEXT NOT NULL, doubts_sha TEXT NOT NULL, preview_sha TEXT);
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY, piece_id TEXT NOT NULL REFERENCES pieces(id),
    state TEXT NOT NULL, worker_id TEXT, lease_until REAL,
    stage TEXT NOT NULL DEFAULT '', done INTEGER, total INTEGER,
    last_line TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '',
    version_id TEXT, created REAL NOT NULL, finished REAL,
    attempts INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS doubt_reviews (
    version_id TEXT NOT NULL REFERENCES versions(id), doubt_index INTEGER NOT NULL,
    state TEXT NOT NULL, device_id TEXT, at REAL NOT NULL,
    PRIMARY KEY (version_id, doubt_index));
CREATE TABLE IF NOT EXISTS version_files (
    version_id TEXT NOT NULL REFERENCES versions(id), name TEXT NOT NULL,
    sha TEXT NOT NULL, PRIMARY KEY (version_id, name));
CREATE TABLE IF NOT EXISTS renders (
    version_id TEXT NOT NULL, kind TEXT NOT NULL, page INTEGER NOT NULL,
    width INTEGER NOT NULL, sha TEXT NOT NULL,
    PRIMARY KEY (version_id, kind, page, width));
CREATE TABLE IF NOT EXISTS annotations (
    id TEXT PRIMARY KEY, piece_id TEXT NOT NULL, account_id TEXT NOT NULL,
    surface TEXT NOT NULL, version_id TEXT, layer TEXT NOT NULL,
    body_json TEXT NOT NULL, device_id TEXT, created REAL NOT NULL,
    removed INTEGER NOT NULL DEFAULT 0, removed_at REAL, removed_by TEXT);
CREATE TABLE IF NOT EXISTS annotation_ops (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, piece_id TEXT NOT NULL,
    annotation_id TEXT NOT NULL, op TEXT NOT NULL, at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS annotation_ops_piece ON annotation_ops (piece_id, seq);
CREATE INDEX IF NOT EXISTS annotations_piece ON annotations (piece_id);
CREATE INDEX IF NOT EXISTS versions_piece ON versions (piece_id, created);
CREATE INDEX IF NOT EXISTS jobs_piece ON jobs (piece_id, created);
CREATE TABLE IF NOT EXISTS setlists (
    id TEXT PRIMARY KEY, account_id TEXT NOT NULL, name TEXT NOT NULL,
    items_json TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS annotation_actions (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL UNIQUE, piece_id TEXT NOT NULL,
    account_id TEXT NOT NULL, device_id TEXT, kind TEXT NOT NULL, label TEXT NOT NULL,
    surface TEXT NOT NULL, page INTEGER, added_json TEXT NOT NULL, removed_json TEXT NOT NULL,
    at REAL NOT NULL, state TEXT NOT NULL DEFAULT 'done', rev INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS annotation_actions_piece ON annotation_actions (piece_id, rev);
CREATE TABLE IF NOT EXISTS imports (
    id TEXT PRIMARY KEY, account_id TEXT NOT NULL, device_id TEXT, app TEXT NOT NULL,
    filename TEXT NOT NULL, read TEXT NOT NULL DEFAULT '', state TEXT NOT NULL,
    stage TEXT NOT NULL DEFAULT '', done INTEGER, total INTEGER,
    summary_json TEXT NOT NULL DEFAULT '{}', error TEXT NOT NULL DEFAULT '',
    created REAL NOT NULL, finished REAL);
CREATE TABLE IF NOT EXISTS imported (
    account_id TEXT NOT NULL, app TEXT NOT NULL, kind TEXT NOT NULL, source_key TEXT NOT NULL,
    target_id TEXT NOT NULL, import_id TEXT NOT NULL,
    PRIMARY KEY (account_id, app, kind, source_key));
CREATE TABLE IF NOT EXISTS viewer_settings (
    account_id TEXT NOT NULL, scope TEXT NOT NULL, target TEXT NOT NULL DEFAULT '',
    body_json TEXT NOT NULL, updated REAL NOT NULL,
    PRIMARY KEY (account_id, scope, target));
"""

# Columns added after a data folder may already exist: (table, column, definition).
MIGRATIONS = [
    ("jobs", "attempts", "INTEGER NOT NULL DEFAULT 0"),
    # Read with the second engine too (`two_engines`, `thorough`).
    ("jobs", "thorough", "INTEGER NOT NULL DEFAULT 0"),
    # A titles-only reading (`jobs.MODES`).
    ("jobs", "mode", "TEXT NOT NULL DEFAULT 'full'"),
    # A piece's details (`server/details.py`): the library's copy of what the
    # current version's file states, what the page was read as saying, and
    # which of them a person has set (those a later reading never overwrites).
    ("pieces", "subtitle", "TEXT NOT NULL DEFAULT ''"),
    ("pieces", "composer", "TEXT NOT NULL DEFAULT ''"),
    ("pieces", "arranger", "TEXT NOT NULL DEFAULT ''"),
    ("pieces", "lyricist", "TEXT NOT NULL DEFAULT ''"),
    ("pieces", "instrument", "TEXT NOT NULL DEFAULT ''"),
    ("pieces", "movements_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("pieces", "read_json", "TEXT NOT NULL DEFAULT '{}'"),
    ("pieces", "edited_json", "TEXT NOT NULL DEFAULT '{}'"),
    # The part's name, apart from the instruments (`details.split_part`).
    ("pieces", "part", "TEXT NOT NULL DEFAULT ''"),
    # A piece the app's measuring run made for itself (`app/src/lib/measurepiece.ts`):
    # not shown in the library, and not counted.
    ("pieces", "measuring", "INTEGER NOT NULL DEFAULT 0"),
    # A worker told to read on a graphics card: "ok", or why it cannot use it;
    # empty for a device that never said (`jobs.card_state`).
    ("devices", "card", "TEXT NOT NULL DEFAULT ''"),
]

# The names the measuring run gave its pieces before they were marked.
MEASURING_TITLES = ("Measuring run (part)", "Measuring run (score)", "Measuring run")


def _fill_parts(connection: sqlite3.Connection) -> None:
    from . import details      # details reads the file name with the reader: only when needed
    details.fill_existing(connection)


def _mark_measuring(connection: sqlite3.Connection) -> None:
    """The run's pieces made before the mark: by their title, and only where
    every original they hold is the run's own drawn "original.pdf"."""
    connection.execute(
        f"UPDATE pieces SET measuring = 1 WHERE title IN ({','.join('?' * len(MEASURING_TITLES))}) "
        "AND NOT EXISTS (SELECT 1 FROM uploads u WHERE u.piece_id = pieces.id "
        "AND u.filename != 'original.pdf')", MEASURING_TITLES)


# What is done once, in the same transaction, when a column first arrives.
FILLS = {("pieces", "part"): _fill_parts, ("pieces", "measuring"): _mark_measuring}


class Store:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.root = Path(settings.data)
        (self.root / "blobs").mkdir(parents=True, exist_ok=True)
        self.path = self.root / "sheeets.db"
        # Outside `db()`: executescript commits as it goes, and the journal
        # mode cannot change inside a transaction.
        connection = sqlite3.connect(self.path, timeout=settings.busy_seconds)
        try:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript(SCHEMA)
            connection.execute("BEGIN")
            for table, column, definition in MIGRATIONS:
                have = {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}
                if column not in have:
                    connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
                    if (table, column) in FILLS:
                        FILLS[table, column](connection)
            connection.commit()
        finally:
            connection.close()

    @contextmanager
    def db(self, write: bool = True) -> Iterator[sqlite3.Connection]:
        """A connection that commits on success and rolls back on an error.

        A write takes the write lock at once (BEGIN IMMEDIATE), so two writers
        queue instead of failing half way.  A read does not: under WAL it sees
        the last commit and never waits for a writer, which is what keeps a
        progress stream answering while a finished reading is being stored.
        """
        connection = sqlite3.connect(self.path, timeout=self.settings.busy_seconds,
                                     isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        try:
            connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield connection
            connection.execute("COMMIT")
        except BaseException:
            connection.execute("ROLLBACK")
            raise
        finally:
            connection.close()

    @staticmethod
    def new_id() -> str:
        return secrets.token_urlsafe(9)

    def blob_path(self, sha: str) -> Path:
        if len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
            raise ValueError(f"not a blob name: {sha!r}")
        return self.root / "blobs" / sha[:2] / sha[2:]

    def forget_unused(self, db: sqlite3.Connection, shas) -> int:
        """Remove each of these blobs that no row names any more."""
        removed = 0
        for sha in shas:
            used = db.execute(
                "SELECT 1 FROM uploads WHERE sha = ?1 UNION ALL SELECT 1 FROM versions "
                "WHERE ?1 IN (musicxml_sha, doubts_sha, preview_sha) UNION ALL "
                "SELECT 1 FROM version_files WHERE sha = ?1 UNION ALL "
                "SELECT 1 FROM renders WHERE sha = ?1 UNION ALL "
                "SELECT 1 FROM sound_files WHERE sha = ?1 UNION ALL "
                "SELECT 1 FROM sound_uploads WHERE sha = ?1 AND done = 1 LIMIT 1", (sha,)).fetchone()
            if used is None:
                self.blob_path(sha).unlink(missing_ok=True)
                removed += 1
        return removed

    def put_blob(self, data: bytes) -> str:
        sha = hashlib.sha256(data).hexdigest()
        path = self.blob_path(sha)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            partial = path.with_suffix(".partial")
            partial.write_bytes(data)
            partial.replace(path)
        return sha
