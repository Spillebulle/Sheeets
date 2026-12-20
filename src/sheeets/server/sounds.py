"""Sample libraries an account has brought in, and its variants, kept on the
server so every device of the account can play them.

The app reads a library in the browser (`app/src/lib/sampler/`) and keeps it
in the device's IndexedDB.  It then sends it here once: each file as a blob in
the store's blob folder (by sha256, so a file two sets share is kept once), in
pieces of at most `CHUNK` bytes that can be sent again from where they
stopped, and then the set's record — its name, instruments and which blob is
which path.  Another device lists the sets and fetches a set's files only
when one of its instruments is first played, and keeps them itself.  A set
deleted here is gone from every device the next time it lists them.

Everything is the account's own: a device sees only its account's sets, and a
file is served only to an account whose set names it.  Whether a blob is
already on the server is told only for this account's own files, so one
account cannot learn what another has brought in.

The variants (`app/src/lib/variants.ts`) are one JSON document per account,
with a revision so two devices saving at once do not lose each other's.

Limits: `MAX_FILE` per file, `MAX_SET_FILES` files a set, and the account's
whole library at most `Settings.sounds_bytes` (`SHEEETS_SOUNDS_GB`, 20 GB).
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import auth
from .store import Store

SCHEMA = """
CREATE TABLE IF NOT EXISTS sound_sets (
    account_id TEXT NOT NULL, id TEXT NOT NULL, name TEXT NOT NULL DEFAULT '',
    format TEXT NOT NULL DEFAULT '', bytes INTEGER NOT NULL DEFAULT 0,
    record_json TEXT NOT NULL DEFAULT '{}', created REAL NOT NULL DEFAULT 0,
    updated REAL NOT NULL DEFAULT 0, device_id TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (account_id, id));
CREATE TABLE IF NOT EXISTS sound_files (
    account_id TEXT NOT NULL, set_id TEXT NOT NULL, path TEXT NOT NULL,
    sha TEXT NOT NULL, size INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (account_id, set_id, path));
CREATE INDEX IF NOT EXISTS sound_files_sha ON sound_files (sha);
CREATE TABLE IF NOT EXISTS sound_uploads (
    account_id TEXT NOT NULL, sha TEXT NOT NULL, size INTEGER NOT NULL DEFAULT 0,
    received INTEGER NOT NULL DEFAULT 0, done INTEGER NOT NULL DEFAULT 0,
    updated REAL NOT NULL DEFAULT 0, PRIMARY KEY (account_id, sha));
CREATE INDEX IF NOT EXISTS sound_uploads_sha ON sound_uploads (sha);
CREATE TABLE IF NOT EXISTS sound_variants (
    account_id TEXT PRIMARY KEY, kept_json TEXT NOT NULL DEFAULT '{}',
    revision INTEGER NOT NULL DEFAULT 0, updated REAL NOT NULL DEFAULT 0);
"""

CHUNK = 8 * 2**20                # the most one request carries
MAX_FILE = 2 * 2**30             # one file: a large soundfont
MAX_SET_FILES = 50_000           # a set's files (the largest free set seen held about 12,000)
MAX_RECORD = 16 * 2**20          # a set's record as JSON: its instruments' zones
MAX_VARIANTS = 2 * 2**20
STALE = 7 * 24 * 3600            # an upload left this long unfinished is thrown away
SHA = re.compile(r"[0-9a-f]{64}")
SET_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
RANGE = re.compile(r"bytes (\d+)-(\d+)/(\d+)")


class SetFile(BaseModel):
    path: str
    sha: str
    size: int


class SoundSet(BaseModel):
    id: str
    name: str = ""
    format: str = ""
    record: dict = {}
    files: list[SetFile] = []


class Variants(BaseModel):
    kept: dict
    revision: int = 0


def create_tables(store: Store) -> None:
    connection = sqlite3.connect(store.path, timeout=store.settings.busy_seconds)
    try:
        connection.executescript(SCHEMA)
        connection.commit()
    finally:
        connection.close()


def _sha(sha: str) -> str:
    if not SHA.fullmatch(sha):
        raise HTTPException(422, "A file is named by its sha256, in lower-case hex.")
    return sha


def _set_id(set_id: str) -> str:
    if not SET_ID.fullmatch(set_id):
        raise HTTPException(422, "A set's id is letters, digits, - and _, at most 64.")
    return set_id


def _partial(store: Store, account_id: str, sha: str) -> Path:
    return store.root / "sound-uploads" / hashlib.sha256(account_id.encode()).hexdigest()[:16] / f"{sha}.partial"


def _hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(2**20), b""):
            digest.update(block)
    return digest.hexdigest()


def account_bytes(db: sqlite3.Connection, account_id: str) -> int:
    """What the account's library holds on the server, each file once."""
    row = db.execute("SELECT COALESCE(SUM(size), 0) FROM (SELECT DISTINCT sha, size FROM sound_files "
                     "WHERE account_id = ?)", (account_id,)).fetchone()
    return int(row[0])


def owns(db: sqlite3.Connection, account_id: str, sha: str) -> bool:
    """Whether the account has this file: a set of its names it, or it sent
    the file whole."""
    return db.execute("SELECT 1 FROM sound_files WHERE account_id = ?1 AND sha = ?2 UNION ALL "
                      "SELECT 1 FROM sound_uploads WHERE account_id = ?1 AND sha = ?2 AND done = 1 "
                      "LIMIT 1", (account_id, sha)).fetchone() is not None


def listed(row) -> dict:
    record = json.loads(row["record_json"])
    return {"id": row["id"], "name": row["name"], "format": row["format"], "bytes": row["bytes"],
            "created": row["created"], "updated": row["updated"], "record": record}


def install(app: FastAPI, store: Store, require_device) -> None:
    """Add the sound routes.  Called once from `create_app`, before the web
    interface's catch-all route."""
    create_tables(store)

    def sweep(db: sqlite3.Connection) -> None:
        """Uploads nobody finished or used within `STALE`: their pieces and
        any whole file no set took up."""
        old = db.execute("SELECT account_id, sha, done FROM sound_uploads WHERE updated < ?",
                         (time.time() - STALE,)).fetchall()
        for row in old:
            db.execute("DELETE FROM sound_uploads WHERE account_id = ? AND sha = ?", (row["account_id"], row["sha"]))
            _partial(store, row["account_id"], row["sha"]).unlink(missing_ok=True)
        store.forget_unused(db, {row["sha"] for row in old if row["done"]})

    @app.get("/api/sounds")
    def sets(device: auth.Device = Depends(require_device)):
        """The account's sets, newest first, with their records (no files),
        and how much the library holds against its limit."""
        with store.db(write=False) as db:
            rows = db.execute("SELECT * FROM sound_sets WHERE account_id = ? ORDER BY created DESC",
                              (device.account_id,)).fetchall()
            used = account_bytes(db, device.account_id)
        return {"sets": [listed(row) for row in rows], "bytes": used, "limit": store.settings.sounds_bytes,
                "chunk": CHUNK, "max_file": MAX_FILE}

    @app.get("/api/sounds/sets/{set_id}")
    def one(set_id: str, device: auth.Device = Depends(require_device)):
        """A set whole: its record and which file is which path."""
        with store.db(write=False) as db:
            row = db.execute("SELECT * FROM sound_sets WHERE account_id = ? AND id = ?",
                             (device.account_id, _set_id(set_id))).fetchone()
            if row is None:
                raise HTTPException(404, "There is no such set of sounds.")
            files = db.execute("SELECT path, sha, size FROM sound_files WHERE account_id = ? AND set_id = ? "
                               "ORDER BY path", (device.account_id, set_id)).fetchall()
        return {**listed(row), "files": [dict(f) for f in files]}

    @app.post("/api/sounds/have")
    def have(shas: list[str], device: auth.Device = Depends(require_device)):
        """Which of these files the server holds for this account, and how far
        each unfinished one has come: `{sha: "have" | <bytes received>}`."""
        out: dict[str, object] = {}
        with store.db(write=False) as db:
            for sha in shas[:MAX_SET_FILES]:
                _sha(sha)
                if owns(db, device.account_id, sha) and store.blob_path(sha).exists():
                    out[sha] = "have"
                    continue
                row = db.execute("SELECT received FROM sound_uploads WHERE account_id = ? AND sha = ? AND done = 0",
                                 (device.account_id, sha)).fetchone()
                part = _partial(store, device.account_id, sha)
                out[sha] = min(row["received"], part.stat().st_size) if row and part.exists() else 0
        return out

    @app.put("/api/sounds/files/{sha}")
    async def piece(sha: str, request: Request, device: auth.Device = Depends(require_device)):
        """A piece of a file, `Content-Range: bytes <first>-<last>/<size>`.
        Pieces come in order; one that starts past what has arrived is refused
        with what has (409), so a client that lost its place carries on from
        there.  The last piece checks the sha256 and keeps the file."""
        _sha(sha)
        got = RANGE.fullmatch(request.headers.get("content-range", ""))
        if got is None:
            raise HTTPException(422, "Send Content-Range: bytes <first>-<last>/<size>.")
        first, last, size = (int(g) for g in got.groups())
        if size > MAX_FILE:
            raise HTTPException(413, f"A file may be at most {MAX_FILE // 2**30} GB.")
        if last < first - 1 or last >= size or last - first + 1 > CHUNK:
            raise HTTPException(422, f"A piece is at most {CHUNK // 2**20} MB, and inside its whole.")
        declared = request.headers.get("content-length")
        if declared and int(declared) != last - first + 1:
            raise HTTPException(422, "The piece is not as long as its range says.")
        data = bytearray()
        async for block in request.stream():
            data.extend(block)
            if len(data) > last - first + 1:
                raise HTTPException(422, "The piece is longer than its range says.")
        if len(data) != last - first + 1:
            raise HTTPException(422, "The piece is shorter than its range says.")
        return await run_in_threadpool(kept_piece, device, sha, first, last, size, bytes(data))

    def kept_piece(device: auth.Device, sha: str, first: int, last: int, size: int, data: bytes) -> dict:
        """The piece written where it belongs (off the event loop: the last
        piece reads the whole file to check it)."""
        part = _partial(store, device.account_id, sha)
        with store.db() as db:
            if owns(db, device.account_id, sha) and store.blob_path(sha).exists():
                return {"have": True, "received": size}
            if first == 0:
                sweep(db)
                limit = store.settings.sounds_bytes
                if account_bytes(db, device.account_id) + size > limit:
                    raise HTTPException(413, f"The library would pass its limit of {limit / 10**9:g} GB.")
            row = db.execute("SELECT size, received FROM sound_uploads WHERE account_id = ? AND sha = ? AND done = 0",
                             (device.account_id, sha)).fetchone()
            received = row["received"] if row and row["size"] == size and part.exists() else 0
            if first > received:
                raise HTTPException(409, {"message": "A piece before this one has not arrived.", "received": received})
            part.parent.mkdir(parents=True, exist_ok=True)
            with part.open("r+b" if first and part.exists() else "wb") as f:
                f.seek(first)
                f.write(data)
                f.truncate(last + 1)
            received = last + 1
            done = received >= size
            if done:
                if _hash(part) != sha:
                    part.unlink(missing_ok=True)
                    db.execute("DELETE FROM sound_uploads WHERE account_id = ? AND sha = ?", (device.account_id, sha))
                    raise HTTPException(422, "What arrived is not what was named: send it again.")
                blob = store.blob_path(sha)
                if blob.exists():
                    part.unlink()
                else:
                    blob.parent.mkdir(parents=True, exist_ok=True)
                    part.replace(blob)
            db.execute("INSERT OR REPLACE INTO sound_uploads (account_id, sha, size, received, done, updated) "
                       "VALUES (?, ?, ?, ?, ?, ?)", (device.account_id, sha, size, received, int(done), time.time()))
        return {"have": done, "received": received}

    @app.put("/api/sounds/sets/{set_id}")
    def keep(set_id: str, body: SoundSet, device: auth.Device = Depends(require_device)):
        """A set's record, once every file it names is here.  Sent again, it
        replaces the record and its files (an instrument added or renamed)."""
        _set_id(set_id)
        if body.id != set_id:
            raise HTTPException(422, "The set's id is not the one in the address.")
        if len(body.files) > MAX_SET_FILES:
            raise HTTPException(413, f"A set may hold at most {MAX_SET_FILES} files.")
        record = json.dumps(body.record)
        if len(record) > MAX_RECORD:
            raise HTTPException(413, f"A set's record may be at most {MAX_RECORD // 2**20} MB.")
        paths = [f.path for f in body.files]
        if len(set(paths)) != len(paths) or any(not p or len(p) > 1000 for p in paths):
            raise HTTPException(422, "Every file needs a path of its own.")
        now = time.time()
        with store.db() as db:
            missing = [f.path for f in body.files
                       if not (owns(db, device.account_id, _sha(f.sha)) and store.blob_path(f.sha).exists())]
            if missing:
                raise HTTPException(409, {"message": f"{len(missing)} files have not arrived.", "missing": missing[:50]})
            was = db.execute("SELECT created FROM sound_sets WHERE account_id = ? AND id = ?",
                             (device.account_id, set_id)).fetchone()
            before = {r["sha"] for r in db.execute("SELECT sha FROM sound_files WHERE account_id = ? AND set_id = ?",
                                                   (device.account_id, set_id))}
            db.execute("DELETE FROM sound_files WHERE account_id = ? AND set_id = ?", (device.account_id, set_id))
            for f in body.files:
                db.execute("INSERT INTO sound_files (account_id, set_id, path, sha, size) VALUES (?, ?, ?, ?, ?)",
                           (device.account_id, set_id, f.path, f.sha, f.size))
            db.execute("INSERT OR REPLACE INTO sound_sets (account_id, id, name, format, bytes, record_json, "
                       "created, updated, device_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (device.account_id, set_id, body.name[:200], body.format[:20],
                        sum(f.size for f in body.files), record, was["created"] if was else now, now, device.id))
            taken = {f.sha for f in body.files}
            db.executemany("DELETE FROM sound_uploads WHERE account_id = ? AND done = 1 AND sha = ?",
                           [(device.account_id, sha) for sha in taken])
            store.forget_unused(db, before - taken)
        return {"id": set_id, "updated": now}

    @app.delete("/api/sounds/sets/{set_id}")
    def forget(set_id: str, device: auth.Device = Depends(require_device)):
        """A set gone, and each of its files no other row still names."""
        with store.db() as db:
            shas = {r["sha"] for r in db.execute("SELECT sha FROM sound_files WHERE account_id = ? AND set_id = ?",
                                                 (device.account_id, _set_id(set_id)))}
            db.execute("DELETE FROM sound_files WHERE account_id = ? AND set_id = ?", (device.account_id, set_id))
            gone = db.execute("DELETE FROM sound_sets WHERE account_id = ? AND id = ?",
                              (device.account_id, set_id)).rowcount
            store.forget_unused(db, shas)
        if not gone:
            raise HTTPException(404, "There is no such set of sounds.")
        return Response(status_code=204)

    @app.get("/api/sounds/files/{sha}")
    def file(sha: str, device: auth.Device = Depends(require_device)):
        """One of the account's files.  The same name is always the same
        bytes, so the browser may keep it."""
        with store.db(write=False) as db:
            mine = db.execute("SELECT 1 FROM sound_files WHERE account_id = ? AND sha = ? LIMIT 1",
                              (device.account_id, _sha(sha))).fetchone()
        path = store.blob_path(sha)
        if mine is None or not path.exists():
            raise HTTPException(404, "There is no such file of sounds.")
        return FileResponse(path, media_type="application/octet-stream",
                            headers={"Cache-Control": "private, max-age=31536000, immutable"})

    @app.get("/api/sounds/variants")
    def variants(device: auth.Device = Depends(require_device)):
        """The account's variants as last saved, and their revision."""
        with store.db(write=False) as db:
            row = db.execute("SELECT kept_json, revision FROM sound_variants WHERE account_id = ?",
                             (device.account_id,)).fetchone()
        return {"kept": json.loads(row["kept_json"]) if row else None, "revision": row["revision"] if row else 0}

    @app.put("/api/sounds/variants")
    def save_variants(body: Variants, device: auth.Device = Depends(require_device)):
        """The variants saved over the revision the device last had; if
        another device saved since, refused (409) with what it saved."""
        kept = json.dumps(body.kept)
        if len(kept) > MAX_VARIANTS:
            raise HTTPException(413, f"The variants may be at most {MAX_VARIANTS // 2**20} MB.")
        with store.db() as db:
            row = db.execute("SELECT kept_json, revision FROM sound_variants WHERE account_id = ?",
                             (device.account_id,)).fetchone()
            now = row["revision"] if row else 0
            if body.revision != now:
                raise HTTPException(409, {"message": "Another device saved the variants first.",
                                          "kept": json.loads(row["kept_json"]), "revision": now})
            db.execute("INSERT OR REPLACE INTO sound_variants (account_id, kept_json, revision, updated) "
                       "VALUES (?, ?, ?, ?)", (device.account_id, kept, now + 1, time.time()))
        return {"revision": now + 1}
