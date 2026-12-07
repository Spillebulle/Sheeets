"""The device's measuring runs, kept on the server, and the piece they measure.

The measuring page in the app (`app/src/lib/measure.svelte.ts`) times a
device's page turns, mode changes, writes and so on.  Every run, from the
button or started by an address, is posted here as it goes: a row is made
when it starts (`running`), its last line is updated between steps, and its
results (the text the page shows and the full detail as JSON) are put when
it ends.  So a developer reads a tablet's figures over HTTP instead of the
owner pasting them: a signed-in device or a feedback token (the developers'
reading token, `feedback.require_reader`) may list and read them; only a
signed-in device may post.

The pieces it measures are served from here too: one percussionist's part
(`sheeets.stress_part`, `part`) and an eleven-part score (`sheeets.stress`,
`score`), each with an original whose pages are the piece's own drawn pages,
so the run can enter Check on it.  Each is made once per process and kept.
"""

from __future__ import annotations

import json
import threading
import time

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from pydantic import BaseModel

from .. import stress, stress_part
from . import auth
from .feedback import require_reader
from .store import Store

SCHEMA = """
CREATE TABLE IF NOT EXISTS measurements (
    id TEXT PRIMARY KEY, account_id TEXT NOT NULL, device_id TEXT,
    created REAL NOT NULL, updated REAL NOT NULL, state TEXT NOT NULL,
    tag TEXT NOT NULL DEFAULT '', app_version TEXT NOT NULL DEFAULT '',
    options_json TEXT NOT NULL DEFAULT '{}', facts_json TEXT NOT NULL DEFAULT '{}',
    line TEXT NOT NULL DEFAULT '', text TEXT NOT NULL DEFAULT '',
    detail_json TEXT NOT NULL DEFAULT 'null');
CREATE INDEX IF NOT EXISTS measurements_account ON measurements (account_id, created);
"""

STATES = ("running", "done", "stopped", "failed")
KEEP = 200                      # runs kept per account; the oldest go first
MAX_TEXT = 1_000_000            # the results as text
MAX_DETAIL = 16 * 2**20         # the results as JSON
MAX_SMALL = 64_000              # options, facts
PIECES = {"part": stress_part.musicxml, "score": stress.musicxml}    # the made-up pieces, by name


class Run(BaseModel):
    state: str = "running"
    tag: str = ""
    options: dict = {}
    facts: dict = {}
    line: str = ""
    text: str = ""
    detail: object = None


class RunUpdate(BaseModel):
    state: str | None = None
    line: str | None = None
    text: str | None = None
    detail: object = None


def create_tables(store: Store) -> None:
    import sqlite3

    connection = sqlite3.connect(store.path, timeout=store.settings.busy_seconds)
    try:
        connection.executescript(SCHEMA)
        connection.commit()
    finally:
        connection.close()


def _sized(value, limit: int, what: str) -> str:
    shown = value if isinstance(value, str) else json.dumps(value)
    if len(shown) > limit:
        raise HTTPException(413, f"The run's {what} is larger than {limit // 1000} KB.")
    return shown


def _state(state: str) -> str:
    if state not in STATES:
        raise HTTPException(422, f"A run is one of: {', '.join(STATES)}.")
    return state


def listed(row, labels: dict[str, str]) -> dict:
    options = json.loads(row["options_json"])
    return {"id": row["id"], "created": row["created"], "updated": row["updated"],
            "state": row["state"], "tag": row["tag"], "app_version": row["app_version"],
            "device": labels.get(row["device_id"] or "", ""), "options": options,
            "line": row["line"]}


class Originals:
    """The pieces to measure and their originals, each made once."""

    def __init__(self) -> None:
        self.lock = threading.RLock()        # the original is made from the piece, inside
        self.made: dict[str, bytes] = {}

    def get(self, name: str, make) -> bytes:
        with self.lock:
            if name not in self.made:
                self.made[name] = make()
            return self.made[name]


def install(app: FastAPI, store: Store, require_device) -> None:
    """Add the measuring routes.  Called once from `create_app`, before the
    web interface's catch-all route."""
    create_tables(store)
    kept = Originals()

    def labels(account_id: str) -> dict[str, str]:
        return {d.id: d.label for d in auth.list_devices(store, account_id)}

    def own(device: auth.Device, run_id: str):
        with store.db(write=False) as db:
            row = db.execute("SELECT * FROM measurements WHERE id = ? AND account_id = ?",
                             (run_id, device.account_id)).fetchone()
        if row is None:
            raise HTTPException(404, "There is no such measuring run.")
        return row

    def whole(row, account_id: str) -> dict:
        return {**listed(row, labels(account_id)), "facts": json.loads(row["facts_json"]),
                "text": row["text"], "detail": json.loads(row["detail_json"])}

    @app.post("/api/measurements")
    def begin(body: Run, device: auth.Device = Depends(require_device)):
        """A run begun on this device (or one posted whole, `state` done)."""
        now, run = time.time(), store.new_id()
        values = (run, device.account_id, device.id, now, now, _state(body.state), body.tag[:80],
                  str(body.facts.get("app version", ""))[:40],
                  _sized(body.options, MAX_SMALL, "options"), _sized(body.facts, MAX_SMALL, "facts"),
                  body.line[:500], _sized(body.text, MAX_TEXT, "text"),
                  _sized(body.detail, MAX_DETAIL, "detail"))
        with store.db() as db:
            db.execute("INSERT INTO measurements VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", values)
            old = db.execute("SELECT id FROM measurements WHERE account_id = ? ORDER BY created DESC "
                             "LIMIT -1 OFFSET ?", (device.account_id, KEEP)).fetchall()
            for row in old:
                db.execute("DELETE FROM measurements WHERE id = ?", (row["id"],))
        return {"id": run}

    @app.put("/api/measurements/{run_id}")
    def going(run_id: str, body: RunUpdate, device: auth.Device = Depends(require_device)):
        """What the run is doing now, or its results at the end."""
        own(device, run_id)
        sets, values = ["updated = ?"], [time.time()]
        if body.state is not None:
            sets.append("state = ?"); values.append(_state(body.state))
        if body.line is not None:
            sets.append("line = ?"); values.append(body.line[:500])
        if body.text is not None:
            sets.append("text = ?"); values.append(_sized(body.text, MAX_TEXT, "text"))
        if body.detail is not None:
            sets.append("detail_json = ?"); values.append(_sized(body.detail, MAX_DETAIL, "detail"))
        with store.db() as db:
            db.execute(f"UPDATE measurements SET {', '.join(sets)} WHERE id = ?", (*values, run_id))
        return Response(status_code=204)

    @app.get("/api/measurements")
    def runs(limit: int = 20, tag: str = "", reader: auth.Device = Depends(require_reader)):
        """The runs, newest first: what each measured and how far it got,
        without its results (`/api/measurements/<id>` has them)."""
        limit = max(1, min(limit, KEEP))
        query = "SELECT * FROM measurements WHERE account_id = ?"
        args: list = [reader.account_id]
        if tag:
            query += " AND tag = ?"; args.append(tag)
        with store.db(write=False) as db:
            rows = db.execute(query + " ORDER BY created DESC LIMIT ?", (*args, limit)).fetchall()
        named = labels(reader.account_id)
        return [listed(row, named) for row in rows]

    @app.get("/api/measurements/latest")
    def latest(tag: str = "", reader: auth.Device = Depends(require_reader)):
        """The newest run (with `tag`, the newest of that tag), whole."""
        query = "SELECT * FROM measurements WHERE account_id = ?"
        args: list = [reader.account_id]
        if tag:
            query += " AND tag = ?"; args.append(tag)
        with store.db(write=False) as db:
            row = db.execute(query + " ORDER BY created DESC LIMIT 1", args).fetchone()
        if row is None:
            raise HTTPException(404, "No measuring run has been posted yet.")
        return whole(row, reader.account_id)

    @app.get("/api/measurements/{run_id}")
    def one(run_id: str, request: Request, reader: auth.Device = Depends(require_reader)):
        """One run, whole: its facts, options, the text and the detail.
        `?text=1` gives the text alone, as the page showed it."""
        row = own(reader, run_id)
        if request.query_params.get("text"):
            return Response(row["text"], media_type="text/plain; charset=utf-8")
        return whole(row, reader.account_id)

    @app.delete("/api/measurements/{run_id}", status_code=204)
    def forget(run_id: str, device: auth.Device = Depends(require_device)):
        own(device, run_id)
        with store.db() as db:
            db.execute("DELETE FROM measurements WHERE id = ?", (run_id,))
        return Response(status_code=204)

    # -------------------------------------------------------- the pieces

    def music(name: str) -> bytes:
        if name not in PIECES:
            raise HTTPException(404, "There is no such piece to measure.")
        return kept.get(f"{name}.musicxml", PIECES[name])

    @app.get("/api/measure/{name}.musicxml")
    def piece(name: str, device: auth.Device = Depends(require_device)):
        """A made-up piece to measure (`PIECES`), as MusicXML."""
        return Response(music(name), media_type="application/vnd.recordare.musicxml+xml")

    @app.get("/api/measure/{name}.pdf")
    def original(name: str, device: auth.Device = Depends(require_device)):
        """An original for a piece to measure: its own pages, drawn as the
        server draws them, as a PDF, so that it can be uploaded as a scan and
        Check entered on it."""
        made = music(name)
        return Response(kept.get(f"{name}.pdf", lambda: stress.original(made)), media_type="application/pdf")
