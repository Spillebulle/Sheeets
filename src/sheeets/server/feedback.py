"""Feedback: what a person says about a reading, and the way it reaches the
developers.

Four things are kept, and none of them changes a file ("ingest as is"):

* the answer on a doubt, in `doubt_reviews` as before, with two more answers
  (`sheeets.feedback.VERDICTS`);
* **remarks**: a sentence, or one of a few closed kinds, on a bar or on a
  place on the scan -- the only way to say that something printed is *absent*
  from the file, which no doubt can point at;
* **proofread marks**: "these bars of this version are what the page prints",
  appended, never edited, so a half-checked piece is a usable partial key;
* **what was sent**: a person chooses, piece by piece, to send a piece's
  feedback to the developers.  Sending freezes a manifest; nothing made after
  it leaves until it is sent again, and deleting the piece withdraws it.

The developers read what was sent with a token of its own kind ("feedback"),
which can read nothing else: not the library, not a piece that was not sent.
`sheeets feedback pull` is the client (`feedback_cli.py`).

Wiring, like the rest of `server/`: the arithmetic is `sheeets.feedback`.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from functools import lru_cache
from xml.etree import ElementTree as ET

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from .. import __version__
from .. import feedback as rules
from . import auth
from .store import Store

SCHEMA = """
CREATE TABLE IF NOT EXISTS feedback_remarks (
    id TEXT PRIMARY KEY, piece_id TEXT NOT NULL, version_id TEXT NOT NULL,
    kind TEXT NOT NULL, what TEXT NOT NULL DEFAULT '', text TEXT NOT NULL DEFAULT '',
    part TEXT, staff INTEGER, measure INTEGER, number TEXT,
    page INTEGER, x REAL, y REAL, device_id TEXT, at REAL NOT NULL,
    deleted INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS feedback_proofread (
    id TEXT PRIMARY KEY, version_id TEXT NOT NULL, part TEXT,
    first INTEGER, last INTEGER, state TEXT NOT NULL, device_id TEXT, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS feedback_sent (
    id TEXT PRIMARY KEY, piece_id TEXT NOT NULL, account_id TEXT NOT NULL,
    sent REAL NOT NULL, device_id TEXT, note TEXT NOT NULL DEFAULT '',
    digest TEXT NOT NULL, manifest_json TEXT NOT NULL);
"""

FORMAT = 1
# A version file that describes one version only and is not copied to the
# versions made from it (the editor's record of its operations).
EDITS = "edits.json"


REMARK_ID = re.compile(r"^[A-Za-z0-9_-]{6,40}$")


class Remark(BaseModel):
    id: str | None = None
    kind: str
    what: str = ""
    text: str = ""
    part: str | None = None
    staff: int | None = None
    measure: int | None = None
    number: str | None = None
    page: int | None = None
    x: float | None = None
    y: float | None = None


class Proofread(BaseModel):
    part: str | None = None
    first: int | None = None
    last: int | None = None
    state: str = "proofread"


class Send(BaseModel):
    note: str = ""


class NewToken(BaseModel):
    label: str = "Developer"


def _bearer(request: Request) -> str:
    header = request.headers.get("authorization", "")
    return header[7:].strip() if header.lower().startswith("bearer ") else ""


def require_reader(request: Request) -> auth.Device:
    """A feedback token, or a signed-in device (which can read everything
    anyway).  A worker's token reads no feedback."""
    device = auth.device_for(request.app.state.store, _bearer(request))
    if device is None or device.kind not in ("feedback", "device"):
        raise HTTPException(401, "This needs a feedback token.")
    return device


def create_tables(store: Store) -> None:
    import sqlite3

    connection = sqlite3.connect(store.path, timeout=store.settings.busy_seconds)
    try:
        connection.executescript(SCHEMA)
        connection.commit()
    finally:
        connection.close()


def forget_piece(db, piece_id: str, versions: list[str]) -> None:
    """Everything said about a piece goes when the piece does, and what was
    sent of it is withdrawn: the developers' next pull no longer lists it."""
    db.execute("DELETE FROM feedback_remarks WHERE piece_id = ?", (piece_id,))
    db.execute("DELETE FROM feedback_sent WHERE piece_id = ?", (piece_id,))
    forget(db, versions)


def forget(db, versions: list[str]) -> None:
    """The marks and remarks on these versions (for whoever deletes a version)."""
    for version in versions:
        db.execute("DELETE FROM feedback_proofread WHERE version_id = ?", (version,))
        db.execute("DELETE FROM feedback_remarks WHERE version_id = ?", (version,))


def mark_proofread(db, version_id: str, device_id: str | None, part: str | None = None,
                   first: int | None = None, last: int | None = None,
                   state: str = "proofread") -> str:
    """Append one proofread mark; with no range, the whole version.  For a
    corrected file brought in as "this is the page"."""
    mark = Store.new_id()
    db.execute("INSERT INTO feedback_proofread VALUES (?,?,?,?,?,?,?,?)",
               (mark, version_id, part, first, last, state, device_id, time.time()))
    return mark


def install(app: FastAPI, store: Store, require_device) -> None:
    """Add the feedback routes to the API.  Called once from `create_app`,
    before the web interface's catch-all route."""
    from . import events      # here, not above: `events` imports the editor
    create_tables(store)

    # ------------------------------------------------------------ helpers

    def piece_row(device: auth.Device, piece_id: str):
        with store.db(write=False) as db:
            row = db.execute("SELECT * FROM pieces WHERE id = ? AND account_id = ?",
                             (piece_id, device.account_id)).fetchone()
        if row is None:
            raise HTTPException(404, "There is no such piece.")
        return row

    def version_row(device: auth.Device, version_id: str):
        with store.db(write=False) as db:
            row = db.execute(
                "SELECT v.* FROM versions v JOIN pieces p ON p.id = v.piece_id "
                "WHERE v.id = ? AND p.account_id = ?", (version_id, device.account_id)).fetchone()
        if row is None:
            raise HTTPException(404, "There is no such version.")
        return row

    def tree_of(row) -> ET.ElementTree:
        return ET.parse(store.blob_path(row["musicxml_sha"]))

    def doubts_of(row) -> list[dict]:
        try:
            report = json.loads(store.blob_path(row["doubts_sha"]).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return list(report.get("doubts", [])) if isinstance(report, dict) else []

    # What a blob holds never changes, and everything below is asked again
    # after every mark a person makes: on a piece edited twice each mark took
    # a second, nearly all of it parsing and comparing the same three files.
    @lru_cache(maxsize=256)
    def bars_in(sha: str) -> list[dict]:
        root = ET.parse(store.blob_path(sha)).getroot()
        return [{"part": part.get("id", ""),
                 "staves": max([1] + [int(n.text) for n in part.iter("staves")
                                      if (n.text or "").strip().isdigit()]),
                 "numbers": [m.get("number", "") for m in part.findall("measure")]}
                for part in root.findall("part")]

    def sizes_of(row) -> dict[str, int]:
        return {b["part"]: len(b["numbers"]) for b in bars_in(row["musicxml_sha"])}

    @lru_cache(maxsize=256)
    def between(old: str, new: str) -> rules.Diff:
        return rules.diff(ET.parse(store.blob_path(old)), ET.parse(store.blob_path(new)))

    @lru_cache(maxsize=64)
    def doubt_bars(sha: str) -> list[dict]:
        """Where each doubt is, which is all that the truth asks of it."""
        return [{"part": d.get("part"), "measure": d.get("measure"), **({"bars": d["bars"]} if d.get("bars") else {})}
                for d in doubts_of({"doubts_sha": sha})]

    def facts(piece_id: str) -> dict:
        """Every version of a piece with what was said on it, by id."""
        with store.db(write=False) as db:
            versions = db.execute("SELECT * FROM versions WHERE piece_id = ? ORDER BY created",
                                  (piece_id,)).fetchall()
            read = {r[0] for r in db.execute(
                "SELECT version_id FROM jobs WHERE piece_id = ? AND version_id IS NOT NULL",
                (piece_id,))}
            out = {}
            for row in versions:
                provenance = json.loads(row["provenance_json"])
                # A reading is what a job made.  Anything else a person made:
                # by taking an offer, in the editor, or by bringing a file in.
                if row["id"] in read:
                    made = "reading"
                elif "imported" in provenance or "edited" in provenance:
                    made = "edited"
                else:
                    made = "taken" if "decision" in provenance else "edited"
                out[row["id"]] = {
                    "row": row, "made": made, "provenance": provenance,
                    "reviews": {r["doubt_index"]: ("right" if r["state"] == "checked"
                                                   else r["state"])
                                for r in db.execute(
                                    "SELECT doubt_index, state FROM doubt_reviews "
                                    "WHERE version_id = ?", (row["id"],))},
                    "proofread": [dict(r) for r in db.execute(
                        "SELECT id, part, first, last, state, at FROM feedback_proofread "
                        "WHERE version_id = ? ORDER BY at, rowid", (row["id"],))],
                    "files": {r["name"]: r["sha"] for r in db.execute(
                        "SELECT name, sha FROM version_files WHERE version_id = ?",
                        (row["id"],))},
                }
            remarks = [dict(r) for r in db.execute(
                "SELECT id, version_id, kind, what, text, part, staff, measure, number, page, "
                "x, y, at FROM feedback_remarks WHERE piece_id = ? AND deleted = 0 "
                "ORDER BY at, rowid", (piece_id,))]
        return {"versions": out, "remarks": remarks}

    def lineage(known: dict, version_id: str) -> list[str]:
        """From the reading a version was made from, to the version."""
        line, at, seen = [], version_id, set()
        while at in known["versions"] and at not in seen:
            seen.add(at)
            line.append(at)
            if known["versions"][at]["made"] == "reading":
                break
            at = known["versions"][at]["row"]["parent_id"]
        return line[::-1]

    def chain(known: dict, version_id: str) -> list[rules.Said]:
        """What was said on each version of the line; `tree` is the file's blob."""
        out = []
        for one in lineage(known, version_id):
            entry = known["versions"][one]
            out.append(rules.Said(
                tree=entry["row"]["musicxml_sha"], made=entry["made"],
                statements=entry["proofread"], doubts=doubt_bars(entry["row"]["doubts_sha"]),
                reviews=entry["reviews"],
                remarks=[r for r in known["remarks"] if r["version_id"] == one], id=one))
        return out

    def manifest(piece, known: dict) -> dict:
        with store.db(write=False) as db:
            uploads = [dict(u) for u in db.execute(
                "SELECT position, filename, media_type, sha FROM uploads WHERE piece_id = ? "
                "ORDER BY position", (piece["id"],))]
        versions = []
        for one, entry in known["versions"].items():
            row = entry["row"]
            versions.append({
                "id": one, "parent_id": row["parent_id"], "created": row["created"],
                "made": entry["made"], "provenance": entry["provenance"],
                "musicxml": row["musicxml_sha"], "doubts": row["doubts_sha"],
                "files": entry["files"],
                "reviews": {str(k): v for k, v in sorted(entry["reviews"].items())},
                "proofread": [{k: mark[k] for k in ("part", "first", "last", "state", "at")}
                              for mark in entry["proofread"]]})
        return {"format": FORMAT, "sheeets": __version__,
                "piece": {"id": piece["id"], "title": piece["title"], "created": piece["created"],
                          "current_version_id": piece["current_version_id"]},
                "uploads": uploads, "versions": versions,
                "remarks": [{k: v for k, v in r.items()} for r in known["remarks"]]}

    def digest(content: dict) -> str:
        return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()

    def blobs_in(content: dict) -> set[str]:
        shas = {u["sha"] for u in content["uploads"]}
        for version in content["versions"]:
            shas.update((version["musicxml"], version["doubts"]))
            shas.update(version["files"].values())
        return shas

    # ---------------------------------------------- what a person can say

    @app.get("/api/pieces/{piece_id}/feedback")
    def piece_feedback(piece_id: str, version: str | None = None,
                       device: auth.Device = Depends(require_device)):
        """Everything said about a piece, and what it amounts to for one
        version (the current one unless `version` names another): which bars
        are vouched for and how, which are known wrong, and what changed
        since the reading it was made from."""
        piece = piece_row(device, piece_id)
        known = facts(piece_id)
        shown = version or piece["current_version_id"]
        if shown is not None and shown not in known["versions"]:
            raise HTTPException(404, "There is no such version.")
        out = {
            "piece_id": piece_id, "version_id": shown, "reading_id": None,
            "versions": [{"id": one, "parent_id": e["row"]["parent_id"],
                          "created": e["row"]["created"], "made": e["made"],
                          "decision": str(e["provenance"].get("decision", ""))}
                         for one, e in known["versions"].items()],
            "remarks": known["remarks"], "proofread": [], "truth": rules.Truth().as_dict(),
            "bars": [], "changes": [], "sent": [], "unsent": False,
        }
        if shown is not None:
            line = chain(known, shown)
            out["reading_id"] = line[0].id if known["versions"][line[0].id]["made"] == "reading" \
                else None
            out["proofread"] = known["versions"][shown]["proofread"]
            out["truth"] = rules.truth(
                line, compare=lambda a, b: between(a.tree, b.tree),
                bars_of=lambda said: {b["part"]: len(b["numbers"]) for b in bars_in(said.tree)}
            ).as_dict()
            out["bars"] = bars_in(line[-1].tree)
            if len(line) > 1:
                out["changes"] = between(line[0].tree, line[-1].tree).as_dict()["changes"]
        with store.db(write=False) as db:
            sent = db.execute("SELECT id, sent, note, digest FROM feedback_sent "
                              "WHERE piece_id = ? ORDER BY sent", (piece_id,)).fetchall()
        out["sent"] = [{"id": s["id"], "sent": s["sent"], "note": s["note"]} for s in sent]
        # Whether anything was said or made since the last time it was sent.
        out["unsent"] = not sent or sent[-1]["digest"] != digest(manifest(piece, known))
        return out

    @app.get("/api/versions/{version_id}/feedback")
    def version_feedback(version_id: str, device: auth.Device = Depends(require_device)):
        """The same, asked for by a version alone (the editor's bar panel
        knows the version it shows and nothing else)."""
        row = version_row(device, version_id)
        return piece_feedback(row["piece_id"], version_id, device)

    @app.get("/api/versions/{old}/diff/{new}")
    def version_diff(old: str, new: str, device: auth.Device = Depends(require_device)):
        """Two versions of one piece, bar by bar: what `new` has that `old`
        has not.  Any two: a reading and its correction, two readings."""
        a, b = version_row(device, old), version_row(device, new)
        if a["piece_id"] != b["piece_id"]:
            raise HTTPException(422, "These are versions of different pieces.")
        return {"old": old, "new": new, **rules.diff(tree_of(a), tree_of(b)).as_dict()}

    @app.post("/api/versions/{version_id}/remarks")
    def add_remark(version_id: str, body: Remark,
                   device: auth.Device = Depends(require_device)):
        row = version_row(device, version_id)
        if body.kind not in rules.REMARKS:
            raise HTTPException(422, "A remark is wrong, missing, unclear or a note.")
        if body.kind == "missing" and body.what not in rules.MISSING_THINGS:
            raise HTTPException(422, "Say what is missing: "
                                     + ", ".join(rules.MISSING_THINGS) + ".")
        text = body.text.strip()[:2000]
        if body.kind == "note" and not text:
            raise HTTPException(422, "Write the note.")
        if body.measure is not None:
            sizes = sizes_of(row)
            if not body.part or not 0 <= body.measure < sizes.get(body.part, 0):
                raise HTTPException(422, "There is no such bar in this version.")
        if (body.x is None) != (body.y is None) or (body.x is not None and body.page is None):
            raise HTTPException(422, "A place on the original is a page, x and y.")
        if body.x is not None and not (0 <= body.x <= 1 and 0 <= body.y <= 1):
            raise HTTPException(422, "x and y are fractions of a page's width and height, 0 to 1.")
        # Named by the device where it was made with no network; sent twice
        # it is one remark.
        if body.id is not None and not REMARK_ID.match(body.id):
            raise HTTPException(422, "That is not an id a remark can have.")
        remark = body.id or store.new_id()
        now = time.time()
        printed = None
        if body.measure is not None:
            printed = events.printed_numbers(store.blob_path(row["musicxml_sha"]), body.part,
                                             body.measure, body.measure)[0]
        with store.db() as db:
            events.fill(db, row["piece_id"], store)
            made = db.execute(
                "INSERT OR IGNORE INTO feedback_remarks VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0)",
                (remark, row["piece_id"], version_id, body.kind,
                 body.what if body.kind == "missing" else "", text, body.part, body.staff,
                 body.measure, body.number, body.page, body.x, body.y, device.id, now)).rowcount
            if made:
                events.record(db, row["piece_id"], device.id, "proofread",
                              events.remark_line(body.kind, events.remark_place(
                                  printed, body.number, body.measure, body.page),
                                  body.what if body.kind == "missing" else "", text),
                              version_id)
        return {**body.model_dump(), "id": remark, "version_id": version_id, "at": now,
                "text": text}

    @app.delete("/api/remarks/{remark_id}", status_code=204)
    def withdraw_remark(remark_id: str, device: auth.Device = Depends(require_device)):
        with store.db() as db:
            found = db.execute(
                "SELECT r.*, v.musicxml_sha FROM feedback_remarks r JOIN versions v "
                "ON v.id = r.version_id WHERE r.id = ? AND r.piece_id IN "
                "(SELECT id FROM pieces WHERE account_id = ?)",
                (remark_id, device.account_id)).fetchone()
            changed = 0
            if found is not None:
                events.fill(db, found["piece_id"], store)
                changed = db.execute("UPDATE feedback_remarks SET deleted = 1 WHERE id = ? "
                                     "AND deleted = 0", (remark_id,)).rowcount
                if changed:
                    printed = None
                    if found["measure"] is not None:
                        printed = events.printed_numbers(
                            store.blob_path(found["musicxml_sha"]), found["part"],
                            found["measure"], found["measure"])[0]
                    events.record(db, found["piece_id"], device.id, "proofread",
                                  events.withdrawn_line(events.remark_line(
                                      found["kind"], events.remark_place(
                                          printed, found["number"], found["measure"],
                                          found["page"]), found["what"], found["text"])),
                                  found["version_id"])
        if found is None:
            raise HTTPException(404, "There is no such remark.")
        return Response(status_code=204)

    @app.post("/api/versions/{version_id}/proofread")
    def proofread(version_id: str, body: Proofread,
                  device: auth.Device = Depends(require_device)):
        """Say that bars of this version are what the page prints (or, with
        state "not", take that back).  No range: the whole version.  A bar
        remarked wrong inside the range stays wrong."""
        row = version_row(device, version_id)
        if body.state not in ("proofread", "not"):
            raise HTTPException(422, "A mark is proofread or not.")
        if (body.first is None) != (body.last is None):
            raise HTTPException(422, "Give the first and the last bar, or neither.")
        sizes = sizes_of(row)
        if body.part is not None and body.part not in sizes:
            raise HTTPException(422, "There is no such part in this version.")
        if body.first is not None:
            most = sizes[body.part] if body.part else max(sizes.values(), default=0)
            if not 0 <= body.first <= body.last < most:
                raise HTTPException(422, "There are no such bars in this version.")
        numbers = None
        if body.first is not None:
            numbers = events.printed_numbers(store.blob_path(row["musicxml_sha"]), body.part,
                                             body.first, body.last)
        with store.db() as db:
            events.fill(db, row["piece_id"], store)
            # What each bar of this version is now, from the marks so far: an
            # act that changes no bar is neither stored nor listed, so a press
            # sent twice is one line.
            marked: set = set()
            for old in db.execute("SELECT part, first, last, state FROM feedback_proofread "
                                  "WHERE version_id = ? ORDER BY at, rowid", (version_id,)):
                bars = rules.bars_covered(dict(old), sizes)
                marked = marked - bars if old["state"] == "not" else marked | bars
            wanted = rules.bars_covered({"part": body.part, "first": body.first, "last": body.last},
                                    sizes)
            if (body.state == "proofread" and wanted <= marked) or (
                    body.state == "not" and not wanted & marked):
                return {"id": None, **body.model_dump()}
            mark = mark_proofread(db, version_id, device.id, body.part, body.first, body.last,
                                  body.state)
            events.record(db, row["piece_id"], device.id, "proofread",
                          events.proofread_line(numbers, body.state), version_id)
        return {"id": mark, **body.model_dump()}

    # ----------------------------------------------- sending it, by choice

    @app.post("/api/pieces/{piece_id}/feedback/send")
    def send(piece_id: str, body: Send, device: auth.Device = Depends(require_device)):
        """Send this piece's feedback to the developers: the scan, every
        version, the answers, the remarks and the proofread marks, as they
        are now.  Nothing leaves the library except by this, and what is made
        afterwards is not sent until it is pressed again."""
        piece = piece_row(device, piece_id)
        known = facts(piece_id)
        if not known["versions"]:
            raise HTTPException(409, "This piece has not been read yet.")
        content = manifest(piece, known)
        sent, now = store.new_id(), time.time()
        with store.db() as db:
            events.fill(db, piece_id, store)
            db.execute("INSERT INTO feedback_sent VALUES (?,?,?,?,?,?,?,?)",
                       (sent, piece_id, device.account_id, now, device.id,
                        body.note.strip()[:2000], digest(content), json.dumps(content)))
            events.record(db, piece_id, device.id, "piece", events.SENT)
        return {"id": sent, "sent": now, "note": body.note.strip()[:2000]}

    @app.delete("/api/feedback/sent/{sent_id}", status_code=204)
    def withdraw(sent_id: str, device: auth.Device = Depends(require_device)):
        with store.db() as db:
            found = db.execute("SELECT piece_id FROM feedback_sent WHERE id = ? AND "
                               "account_id = ?", (sent_id, device.account_id)).fetchone()
            changed = 0
            if found is not None:
                events.fill(db, found["piece_id"], store)
                changed = db.execute("DELETE FROM feedback_sent WHERE id = ?",
                                     (sent_id,)).rowcount
                if changed:
                    events.record(db, found["piece_id"], device.id, "piece", events.UNSENT)
        if not changed:
            raise HTTPException(404, "Nothing was sent under that name.")
        return Response(status_code=204)

    @app.post("/api/feedback/tokens")
    def new_reader(body: NewToken, device: auth.Device = Depends(require_device)):
        """A token that can read what was sent and nothing else; shown once."""
        return {"token": auth.new_token(store, device.account_id, body.label, kind="feedback")}

    # -------------------------------------------- the developers' reading

    def sent_row(reader: auth.Device, sent_id: str):
        with store.db(write=False) as db:
            row = db.execute("SELECT * FROM feedback_sent WHERE id = ? AND account_id = ?",
                             (sent_id, reader.account_id)).fetchone()
        if row is None:
            raise HTTPException(404, "Nothing was sent under that name.")
        return row

    @app.get("/api/feedback/export")
    def export_list(reader: auth.Device = Depends(require_reader)):
        """What was sent, newest last.  A piece sent several times is listed
        each time; `latest` marks the one to use."""
        with store.db(write=False) as db:
            rows = db.execute("SELECT id, piece_id, sent, note, manifest_json FROM feedback_sent "
                              "WHERE account_id = ? ORDER BY sent", (reader.account_id,)
                              ).fetchall()
        newest = {row["piece_id"]: row["id"] for row in rows}
        return [{"id": row["id"], "piece_id": row["piece_id"], "sent": row["sent"],
                 "note": row["note"], "latest": newest[row["piece_id"]] == row["id"],
                 "title": json.loads(row["manifest_json"])["piece"]["title"]} for row in rows]

    @app.get("/api/feedback/export/{sent_id}")
    def export_one(sent_id: str, reader: auth.Device = Depends(require_reader)):
        row = sent_row(reader, sent_id)
        return {"id": row["id"], "sent": row["sent"], "note": row["note"],
                **json.loads(row["manifest_json"])}

    @app.get("/api/feedback/export/{sent_id}/blobs/{sha}")
    def export_blob(sent_id: str, sha: str, reader: auth.Device = Depends(require_reader)):
        """One file of what was sent, by its hash: only a file that sending
        named."""
        row = sent_row(reader, sent_id)
        if sha not in blobs_in(json.loads(row["manifest_json"])):
            raise HTTPException(404, "That file was not sent.")
        path = store.blob_path(sha)
        if not path.exists():
            raise HTTPException(404, "That file is no longer kept.")
        return FileResponse(path, media_type="application/octet-stream")
