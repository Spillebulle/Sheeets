"""The queue of pieces waiting to be read.

A worker claims a job for a lease; each progress report renews it.  A worker
that goes quiet (restarted, switched off) loses the job when the lease runs
out and another worker reads it again.  On server start every running job is
put back in the queue: nothing a worker was doing survives a restart of the
server that would have received its result.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from .progress import ProgressEvent
from .store import Store


class LostLease(Exception):
    """The job now belongs to another worker, or is finished."""


# A piece claimed this many times without finishing is failed rather than
# handed back again: it is what is stopping the worker, and every later upload
# would wait behind it for ever.
MAX_ATTEMPTS = 3


@dataclass
class Job:
    id: str
    piece_id: str
    state: str
    worker_id: str | None
    lease_until: float | None
    stage: str
    done: int | None
    total: int | None
    last_line: str
    error: str
    version_id: str | None
    created: float
    finished: float | None
    attempts: int = 0
    thorough: int = 0
    mode: str = "full"

    def as_dict(self, now: float | None = None) -> dict:
        """The job as a client sees it.

        A running job whose lease has run out has no worker any more: it is
        shown as queued, waiting for one, not as the stage it was at when
        its worker went quiet.
        """
        shown = dict(self.__dict__)
        now = time.time() if now is None else now
        if self.state == "running" and self.lease_until is not None and self.lease_until < now:
            shown.update(state="queued", stage="Waiting for a worker", done=None, total=None)
        return shown


def _job(row) -> Job:
    return Job(**{key: row[key] for key in Job.__dataclass_fields__})


# What a job reads: the music (`full`), or only the words round it, the
# title, the names, the instrument and the movements' headings (`front`,
# `front_read`), in seconds a page and with no engine.
MODES = ("full", "front")


def enqueue(store: Store, piece_id: str, now: float | None = None,
            thorough: bool = False, mode: str = "full", db=None) -> str:
    """Queue a piece.  `db`: inside a write already open (an import makes a
    piece and queues it in one transaction)."""
    if mode not in MODES:
        raise ValueError(f"A job reads one of: {', '.join(MODES)}.")
    job = store.new_id()
    row = (job, piece_id, time.time() if now is None else now, int(thorough), mode)
    sql = ("INSERT INTO jobs (id, piece_id, state, created, thorough, mode) "
           "VALUES (?,?, 'queued', ?, ?, ?)")
    if db is not None:
        db.execute(sql, row)
    else:
        with store.db() as fresh:
            fresh.execute(sql, row)
    return job


def get(store: Store, job_id: str) -> Job | None:
    with store.db(write=False) as db:
        row = db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return _job(row) if row else None


def latest_for(store: Store, piece_id: str) -> Job | None:
    with store.db(write=False) as db:
        row = db.execute("SELECT * FROM jobs WHERE piece_id = ? ORDER BY created DESC LIMIT 1",
                         (piece_id,)).fetchone()
    return _job(row) if row else None


def latest_for_many(db, piece_ids: list[str]) -> dict[str, Job]:
    """`latest_for` of many pieces in one query, inside an open read."""
    marks = ",".join("?" * len(piece_ids))
    rows = db.execute(f"SELECT * FROM jobs AS j WHERE piece_id IN ({marks}) AND id = "
                      "(SELECT id FROM jobs WHERE piece_id = j.piece_id ORDER BY created DESC LIMIT 1)",
                      piece_ids).fetchall()
    return {row["piece_id"]: _job(row) for row in rows}


def counts(store: Store) -> dict[str, int]:
    with store.db(write=False) as db:
        rows = db.execute("SELECT state, COUNT(*) FROM jobs GROUP BY state").fetchall()
    return {row[0]: row[1] for row in rows}


def claim(store: Store, worker_id: str, account_id: str | None = None,
          now: float | None = None, modes: tuple[str, ...] = ("full",)) -> Job | None:
    """The oldest job waiting for a worker of this account, now held by it.

    `modes`: what the worker can do.  A worker from before titles-only
    readings says nothing and is given only full ones: it would read a
    titles-only job's notes as well."""
    now = time.time() if now is None else now
    modes = tuple(m for m in modes if m in MODES) or ("full",)
    scope = "AND piece_id IN (SELECT id FROM pieces WHERE account_id = ?)" if account_id else ""
    scope += f" AND mode IN ({','.join('?' * len(modes))})"
    params = ((now, account_id) if account_id else (now,)) + modes
    with store.db() as db:  # BEGIN IMMEDIATE: one claimer at a time
        while True:
            row = db.execute(
                "SELECT * FROM jobs WHERE (state = 'queued' "
                f"OR (state = 'running' AND lease_until < ?)) {scope} "
                "ORDER BY created LIMIT 1", params).fetchone()
            if row is None:
                return None
            if row["attempts"] >= MAX_ATTEMPTS:
                db.execute("UPDATE jobs SET state = 'failed', error = ?, finished = ?, "
                           "lease_until = NULL WHERE id = ?",
                           (f"The worker stopped while reading this piece {row['attempts']} times.",
                            now, row["id"]))
                continue
            db.execute("UPDATE jobs SET state = 'running', worker_id = ?, lease_until = ?, "
                       "stage = '', done = NULL, total = NULL, last_line = '', "
                       "attempts = attempts + 1 WHERE id = ?",
                       (worker_id, now + store.settings.lease_seconds, row["id"]))
            row = db.execute("SELECT * FROM jobs WHERE id = ?", (row["id"],)).fetchone()
            return _job(row)


def _held(db, job_id: str, worker_id: str, now: float) -> None:
    row = db.execute("SELECT state, worker_id, lease_until FROM jobs WHERE id = ?",
                     (job_id,)).fetchone()
    if (row is None or row["state"] != "running" or row["worker_id"] != worker_id):
        raise LostLease(job_id)


def report(store: Store, job_id: str, worker_id: str, event: ProgressEvent,
           now: float | None = None) -> None:
    now = time.time() if now is None else now
    with store.db() as db:
        _held(db, job_id, worker_id, now)
        db.execute("UPDATE jobs SET lease_until = ?, stage = ?, done = ?, total = ?, "
                   "last_line = ? WHERE id = ?",
                   (now + store.settings.lease_seconds, event.stage, event.done,
                    event.total, event.line[:500], job_id))


def finish(store: Store, job_id: str, worker_id: str, version_id: str | None,
           now: float | None = None) -> None:
    now = time.time() if now is None else now
    with store.db() as db:
        _held(db, job_id, worker_id, now)
        db.execute("UPDATE jobs SET state = 'done', version_id = ?, finished = ?, "
                   "lease_until = NULL WHERE id = ?", (version_id, now, job_id))


def fail(store: Store, job_id: str, worker_id: str, error: str,
         now: float | None = None) -> None:
    now = time.time() if now is None else now
    with store.db() as db:
        _held(db, job_id, worker_id, now)
        db.execute("UPDATE jobs SET state = 'failed', error = ?, finished = ?, "
                   "lease_until = NULL WHERE id = ?", (error[:300], now, job_id))


def recover(store: Store) -> int:
    with store.db() as db:
        return db.execute("UPDATE jobs SET state = 'queued', worker_id = NULL, "
                          "lease_until = NULL WHERE state = 'running'").rowcount
