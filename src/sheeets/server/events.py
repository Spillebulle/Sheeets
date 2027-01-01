"""The history of a piece: what was done to it, newest first.

One append-only table (`piece_events`) holds a line for each thing that
happened: a version made, a doubt answered, bars marked proofread, a remark
made, what was sent to the developers.  The markings a person draws have a
history of their own (`annotation_actions`); the read route merges it in
rather than copying it, so the two cannot disagree.

A piece read before the history existed is filled in once from what the
server already has (`fill`); those rows say `backfilled`.  A live writer and
the backfill say a thing with the same functions below, so a row from either
reads the same.  Nothing here changes a row once written; deleting a piece
deletes its history and nothing else does.

Words shown follow the two names: what was uploaded is "the original", what
Sheeets read from it is "the reading".
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from xml.etree import ElementTree as ET

from fastapi import Depends, FastAPI, HTTPException

from ..review import numbered
from . import auth
from .editing import how_made
from .store import Store

KINDS = ("edit", "doubt", "proofread", "drawing", "reading", "piece")
PAGE = 50
MOST = 200

SCHEMA = """
CREATE TABLE IF NOT EXISTS piece_events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL UNIQUE, piece_id TEXT NOT NULL,
    device_id TEXT, kind TEXT NOT NULL, line TEXT NOT NULL, version_id TEXT,
    detail_json TEXT NOT NULL DEFAULT '{}', at REAL NOT NULL, backfilled INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS piece_events_piece ON piece_events (piece_id, at);
CREATE TABLE IF NOT EXISTS piece_events_filled (piece_id TEXT PRIMARY KEY, at REAL NOT NULL);
"""

# What an answer to a doubt says, in the words the people reading it use.
WORDS = {"right": "right", "wrong": "wrong",
         "suggestion": "the suggestion is what the original prints",
         "unclear": "the original is unclear", "open": "open again", "taken": "taken",
         "corrected": "corrected in the reading"}

SENT = "Sent to the developers"
UNSENT = "Took back what was sent to the developers"

# How a version was made (`editing.how_made`) -> the kind of its row.
_KIND_OF_MADE = {"edit": "edit", "choice": "doubt", "reading": "reading",
                 "import": "piece", "part": "piece", "written": "piece"}


def create_tables(store: Store) -> None:
    import sqlite3

    connection = sqlite3.connect(store.path, timeout=store.settings.busy_seconds)
    try:
        connection.executescript(SCHEMA)
        connection.commit()
    finally:
        connection.close()


# ------------------------------------------------------------------ words


def where(number: int | None = None, measure: int | None = None, page: int | None = None) -> str:
    """Where something is said to be: the bar by its printed number, else by
    its place in the file, else the page, else the whole piece."""
    if number is not None:
        return f"Bar {number}"
    if measure is not None:
        return f"Bar {measure + 1}"
    if page:
        return f"Page {page}"
    return "The whole piece"


def bars_named(numbers: list[int]) -> str:
    """Printed bar numbers, in the order of the bars, as a person says them:
    "bar 12", "bars 496-497"; over the beginning of a next tune, whose numbers
    begin again, "bars 7-8 and 1-2"."""
    runs: list[list[int]] = []
    for number in numbers:
        if runs and number >= runs[-1][1]:
            runs[-1][1] = number
        else:
            runs.append([number, number])
    said = [f"{a}" if a == b else f"{a}-{b}" for a, b in runs]
    if not said:
        return ""
    return ("bar " if len(said) == 1 and runs[0][0] == runs[0][1] else "bars ") + (
        " and ".join(said) if len(said) < 3 else ", ".join(said[:-1]) + " and " + said[-1])


def proofread_line(numbers: list[int] | None, state: str) -> str:
    """`None` is the whole piece."""
    marked = state == "proofread"
    if numbers is None:
        return ("Marked the whole piece proofread" if marked
                else "Took back the proofread marks on the whole piece")
    named = bars_named(numbers)
    return f"Marked {named} proofread" if marked else f"Took back the proofread mark on {named}"


def remark_line(kind: str, where_: str, what: str = "", text: str = "") -> str:
    if kind == "wrong":
        return f"{where_}: marked wrong"
    if kind == "unclear":
        return f"{where_}: the original is unclear"
    if kind == "missing":
        return f"{where_}: missing {what}"
    return f"{where_}: note “{text[:60]}”"


def remark_place(printed: int | None, number, measure: int | None, page: int | None) -> str:
    """Where a remark is: its bar's printed number in the file, else the
    number it was given, else its place, else its page.  Live and backfilled
    rows both say it here."""
    return where(_as_number(number) if printed is None else printed, measure, page)


def withdrawn_line(line: str) -> str:
    return f"Took back: {line}"


def printed_numbers(version_dir, part: str | None, first: int, last: int) -> list[int]:
    """The printed numbers of a version's bars `first` to `last` (stored
    indexes, both included), one for each: the bar's own number where it
    has one, else its place counted from one.  `version_dir` is the version's
    MusicXML, as a path or as an element tree already read."""
    root = (version_dir.getroot() if hasattr(version_dir, "getroot")
            else version_dir if isinstance(version_dir, ET.Element)
            else ET.parse(version_dir).getroot())
    parts = root.findall("part")
    chosen = next((p for p in parts if p.get("id") == part), parts[0] if parts else None)
    if chosen is None:
        return [i + 1 for i in range(first, last + 1)]
    bars = chosen.findall("measure")
    out = []
    for i in range(first, last + 1):
        text = bars[i].get("number", "") if 0 <= i < len(bars) else ""
        out.append(int(text) if text.strip().isdigit() else i + 1)
    return out


def place_of(doubt: dict) -> str:
    """Where a doubt says it is."""
    measure = doubt.get("measure")
    return where(_as_number(doubt.get("number")), measure if isinstance(measure, int) else None,
                 doubt.get("page"))


def _as_number(text) -> int | None:
    text = str(text or "").strip()
    return int(text) if text.isdigit() else None


# ----------------------------------------------------------------- writing


def record(db, piece_id: str, device_id: str | None, kind: str, line: str,
           version_id: str | None = None, detail: dict | None = None) -> str:
    """Append one line to a piece's history."""
    made = Store.new_id()
    # Strictly after the piece's last line, so lines made in one tick of the
    # clock still read in the order they were made.
    last = db.execute("SELECT MAX(at) FROM piece_events WHERE piece_id = ?",
                      (piece_id,)).fetchone()[0] or 0.0
    _insert(db, made, piece_id, device_id, kind, line, version_id, detail,
            max(time.time(), last + 1e-6), 0)
    return made


def _insert(db, made, piece_id, device_id, kind, line, version_id, detail, at, backfilled) -> None:
    db.execute("INSERT OR IGNORE INTO piece_events (id, piece_id, device_id, kind, line, "
               "version_id, detail_json, at, backfilled) VALUES (?,?,?,?,?,?,?,?,?)",
               (made, piece_id, device_id, kind, line, version_id,
                json.dumps(detail or {}), at, backfilled))


def mark_filled(db, piece_id: str) -> None:
    """A piece this request made has nothing to fill in."""
    db.execute("INSERT OR IGNORE INTO piece_events_filled VALUES (?,?)", (piece_id, time.time()))


def forget_piece(db, piece_id: str) -> None:
    """Deleting a piece deletes its history: the one place a row goes."""
    db.execute("DELETE FROM piece_events WHERE piece_id = ?", (piece_id,))
    db.execute("DELETE FROM piece_events_filled WHERE piece_id = ?", (piece_id,))


def fill(db, piece_id: str, store: Store) -> None:
    """Fill in a piece's history from what the server already holds, once.
    Runs in a write transaction, before the route records anything of its
    own (a backfill run after it would list that act twice); a piece already
    filled is left as it is.  The store is required: the doubts' answers
    are read from the versions' files, and without it they would be lost
    and the piece marked filled for good."""
    if db.execute("SELECT 1 FROM piece_events_filled WHERE piece_id = ?", (piece_id,)).fetchone():
        return
    mark_filled(db, piece_id)
    root = store.root

    def blob(sha: str) -> Path:
        return Path(root) / "blobs" / sha[:2] / sha[2:]

    def put(made, device, kind, line, at, version=None):
        _insert(db, made, piece_id, device, kind, line, version, None, at, 1)

    versions = db.execute("SELECT * FROM versions WHERE piece_id = ? ORDER BY created",
                          (piece_id,)).fetchall()
    read = {r[0] for r in db.execute(
        "SELECT version_id FROM jobs WHERE piece_id = ? AND version_id IS NOT NULL", (piece_id,))}
    files, reports = {}, {}
    for row in versions:
        provenance = json.loads(row["provenance_json"])
        kind, what = how_made(provenance, row["id"] in read)
        made_kind = _KIND_OF_MADE.get(kind, "piece")
        if kind == "import" and row["parent_id"]:
            # as `import_version` says it live: an import over a version is an edit
            made_kind = "edit"
            what = f"Imported {provenance['imported'].get('filename') or 'a file'} as a new version"
        put(f"b-version-{row['id']}", None, made_kind, what, row["created"], row["id"])
        files[row["id"]] = row["musicxml_sha"]
        try:
            reports[row["id"]] = list(numbered(json.loads(
                blob(row["doubts_sha"]).read_text(encoding="utf-8"))).get("doubts", []))
        except (OSError, ValueError, TypeError):
            reports[row["id"]] = []
    for answer in db.execute(
            "SELECT r.* FROM doubt_reviews r JOIN versions v ON v.id = r.version_id "
            "WHERE v.piece_id = ?", (piece_id,)).fetchall():
        listed = reports.get(answer["version_id"], [])
        if not 0 <= answer["doubt_index"] < len(listed):
            continue
        doubt = listed[answer["doubt_index"]]
        state = "right" if answer["state"] == "checked" else answer["state"]
        place = place_of(doubt)
        put(f"b-doubt-{answer['version_id']}-{answer['doubt_index']}", answer["device_id"],
            "doubt", f"{place}: answer as it stands: {WORDS.get(state, state)}", answer["at"],
            answer["version_id"])

    def numbers_for(version_id, part, first, last):
        if first is None or last is None or version_id not in files:
            return None
        try:
            return printed_numbers(blob(files[version_id]), part, first, last)
        except (OSError, ET.ParseError, IndexError):
            return list(range(first + 1, last + 2))

    for mark in db.execute(
            "SELECT p.* FROM feedback_proofread p JOIN versions v ON v.id = p.version_id "
            "WHERE v.piece_id = ?", (piece_id,)).fetchall():
        put(f"b-proofread-{mark['id']}", mark["device_id"], "proofread",
            proofread_line(numbers_for(mark["version_id"], mark["part"], mark["first"],
                                       mark["last"]), mark["state"]),
            mark["at"], mark["version_id"])
    for remark in db.execute("SELECT * FROM feedback_remarks WHERE piece_id = ?",
                             (piece_id,)).fetchall():
        measure = remark["measure"]
        printed = numbers_for(remark["version_id"], remark["part"], measure, measure)
        line = remark_line(remark["kind"],
                           remark_place(printed[0] if printed else None, remark["number"],
                                        measure, remark["page"]),
                           remark["what"], remark["text"])
        put(f"b-remark-{remark['id']}", remark["device_id"], "proofread",
            line + (" (since taken back)" if remark["deleted"] else ""),
            remark["at"], remark["version_id"])
    for sent in db.execute("SELECT id, sent, device_id FROM feedback_sent WHERE piece_id = ?",
                           (piece_id,)).fetchall():
        put(f"b-sent-{sent['id']}", sent["device_id"], "piece", SENT, sent["sent"])


# ----------------------------------------------------------------- reading


def install(app: FastAPI, store: Store, require_device) -> None:
    create_tables(store)

    @app.get("/api/pieces/{piece_id}/events")
    def events(piece_id: str, before: str | None = None, kind: str | None = None,
               limit: int = PAGE, device: auth.Device = Depends(require_device)):
        """A piece's history, newest first, a page at a time.  `next` is the
        cursor (`<at>:<id>`) of the page after this one, or null."""
        limit = max(1, min(limit, MOST))
        if kind is not None and kind not in KINDS:
            raise HTTPException(422, "There is no such kind of event.")
        with store.db() as db:
            if db.execute("SELECT 1 FROM pieces WHERE id = ? AND account_id = ?",
                          (piece_id, device.account_id)).fetchone() is None:
                raise HTTPException(404, "There is no such piece.")
            fill(db, piece_id, store)
            where_sql, args = "", []
            if kind:
                where_sql += " AND kind = ?"
                args.append(kind)
            if before:
                at, _, last = before.partition(":")
                try:
                    where_sql += " AND (at, id) < (?, ?)"
                    args += [float(at), last]
                except ValueError:
                    raise HTTPException(422, "That is not a place in the history.") from None
            rows = db.execute(
                "SELECT id, at, device_id, kind, line, version_id, detail_json, backfilled FROM ("
                "SELECT id, at, device_id, kind, line, version_id, detail_json, backfilled "
                "FROM piece_events WHERE piece_id = ? UNION ALL "
                "SELECT 'a-' || id, at, device_id, 'drawing', label || CASE WHEN page IS NOT NULL "
                "THEN ' on page ' || page ELSE '' END, NULL, '{}', 0 FROM annotation_actions "
                f"WHERE piece_id = ? AND state != 'dropped') WHERE 1 = 1{where_sql} "
                "ORDER BY at DESC, id DESC LIMIT ?", (piece_id, piece_id, *args, limit + 1)
            ).fetchall()
            rows = [dict(r) for r in rows]
            labels = {r[0]: r[1] for r in db.execute(
                "SELECT id, label FROM devices WHERE account_id = ?", (device.account_id,))}
        page = rows[:limit]
        more = f"{page[-1]['at']!r}:{page[-1]['id']}" if len(rows) > limit and page else None
        out = []
        for r in page:
            shown = dict(r)
            shown["device"] = labels.get(shown.pop("device_id"))
            shown["detail"] = json.loads(shown.pop("detail_json"))
            shown["backfilled"] = bool(shown["backfilled"])
            out.append(shown)
        return {"events": out, "next": more}
