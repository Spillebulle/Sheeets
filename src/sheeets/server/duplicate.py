"""A copy of a piece, made in one transaction (`POST /api/pieces/<id>/duplicate`).

No byte is copied: uploads and versions name their blobs by hash, so a copy
is new rows naming the same files, and deleting either piece leaves the
other's files where they are (`Store.forget_unused` counts rows, not pieces).

What goes with it:

* the uploads, and **every version**, each under a new id, with its parent,
  its files, the answers on its doubts, its proofread marks and remarks, and
  the job that read it (a version is a reading only where a job names it).
  The whole history and not just the current version, because a marking on
  the engraving is anchored to a bar of the version it was drawn on and is
  placed on another through `notes.pair_bars`: without that version it could
  not be placed.  It also lets the copy go back to an earlier version as the
  original can, and costs rows only.
* the details (composer, instrument, movements ...) and the viewer's
  settings for the piece: a copy plays as the piece it was copied from does,
  as a set list's copy does.
* the piece's history, with one line more saying where the copy came from.
* the markings, only when asked for: each live marking under a new id, on the
  copy's version of the one it was drawn on.  Their undo list is not copied:
  undoing in the copy must not take off something drawn on the original.

What does not: a reading waiting or running (it becomes the original's
version, not the copy's), what was sent to the developers, the drawings kept
of each version (they are made again under the copy's title), and set lists:
a copy is in none.
"""

from __future__ import annotations

import json
import time

from . import details, events
from .store import Store

SUFFIX = " (copy)"
TITLE_MOST = 200


def copy_title(title: str) -> str:
    """"<title> (copy)", kept within a title's length."""
    return title[:TITLE_MOST - len(SUFFIX)] + SUFFIX


def live_markings(db, piece_id: str) -> int:
    return db.execute("SELECT COUNT(*) FROM annotations WHERE piece_id = ? AND removed = 0",
                      (piece_id,)).fetchone()[0]


def live_markings_of(db, piece_ids: list[str]) -> dict[str, int]:
    """`live_markings` of many pieces in one query; a piece with none is left out."""
    marks = ",".join("?" * len(piece_ids))
    return {row[0]: row[1] for row in db.execute(
        f"SELECT piece_id, COUNT(*) FROM annotations WHERE piece_id IN ({marks}) AND removed = 0 "
        "GROUP BY piece_id", piece_ids)}


def _copy(db, table: str, where: str, args: tuple, change) -> int:
    """Insert a changed copy of each row the query finds; `change` returns
    the columns to change, or None to leave the row out.  Every column is
    carried over, so a column added later is copied too."""
    rows = db.execute(f"SELECT * FROM {table} WHERE {where}", args).fetchall()
    for row in rows:
        new = change(row)
        if new is None:
            continue
        values = {**dict(row), **new}
        db.execute(f"INSERT INTO {table} ({', '.join(values)}) VALUES "
                   f"({', '.join('?' * len(values))})", tuple(values.values()))
    return len(rows)


def _moved(marking: dict, versions: dict[str, str], fresh: str) -> dict | None:
    """A marking for the copy: its own id, on the copy's version."""
    out = {**marking, "id": fresh}
    for end in ("anchor", "to"):
        anchor = marking.get(end)
        if isinstance(anchor, dict) and anchor.get("surface") == "score":
            if anchor.get("version") not in versions:
                return None
            out[end] = {**anchor, "version": versions[anchor["version"]]}
    return out


def copy_piece(db, piece_id: str, fresh: str, device_id: str, markings: bool,
               store: Store) -> dict:
    """Copy a piece under the id `fresh`.  Runs inside the caller's write
    transaction.  Returns what was copied, counted."""
    now = time.time()
    piece = db.execute("SELECT * FROM pieces WHERE id = ?", (piece_id,)).fetchone()
    # The original's history as it stands, so that the copy's begins with it.
    events.fill(db, piece_id, store)
    versions = {row["id"]: Store.new_id() for row in db.execute(
        "SELECT id FROM versions WHERE piece_id = ? ORDER BY created", (piece_id,))}
    in_copy = lambda v: versions.get(v)       # noqa: E731

    # Every column goes (the part's name among them), but a copy is a person's
    # piece and is listed, whatever the original was made for.
    _copy(db, "pieces", "id = ?", (piece_id,), lambda row: {
        "id": fresh, "title": copy_title(row["title"]), "created": now,
        "current_version_id": None, "measuring": 0})
    details.mark_edited(db, fresh, ["title"])
    _copy(db, "uploads", "piece_id = ?", (piece_id,), lambda row: {"piece_id": fresh})

    def version(row):
        provenance = json.loads(row["provenance_json"])
        # Said, so that the copy of a written-out part is not taken for the
        # part itself when the score's parts are written out again.
        provenance["copied_from"] = {"piece": piece_id, "version": row["id"]}
        return {"id": versions[row["id"]], "piece_id": fresh, "parent_id": in_copy(row["parent_id"]),
                "provenance_json": json.dumps(provenance)}

    _copy(db, "versions", "piece_id = ? ORDER BY created", (piece_id,), version)
    db.execute("UPDATE pieces SET current_version_id = ? WHERE id = ?",
               (in_copy(piece["current_version_id"]), fresh))
    marks = ",".join("?" * len(versions))
    old = tuple(versions)
    if versions:
        for table in ("version_files", "doubt_reviews"):
            _copy(db, table, f"version_id IN ({marks})", old,
                  lambda row: {"version_id": versions[row["version_id"]]})
        _copy(db, "feedback_proofread", f"version_id IN ({marks})", old,
              lambda row: {"id": Store.new_id(), "version_id": versions[row["version_id"]]})
    _copy(db, "feedback_remarks", "piece_id = ?", (piece_id,), lambda row: (
        {"id": Store.new_id(), "piece_id": fresh, "version_id": versions[row["version_id"]]}
        if row["version_id"] in versions else None))
    # Finished jobs only: one waiting or running ends on the original.
    _copy(db, "jobs", "piece_id = ? AND state IN ('done', 'failed')", (piece_id,), lambda row: {
        "id": Store.new_id(), "piece_id": fresh, "version_id": in_copy(row["version_id"]),
        "worker_id": None, "lease_until": None})
    _copy(db, "viewer_settings", "scope = 'piece' AND target = ?", (piece_id,),
          lambda row: {"target": fresh, "updated": now})
    _copy(db, "piece_events", "piece_id = ? ORDER BY at, seq", (piece_id,), lambda row: {
        "seq": None, "id": Store.new_id(), "piece_id": fresh,
        "version_id": in_copy(row["version_id"]) if row["version_id"] else None})
    events.mark_filled(db, fresh)

    copied = 0
    if markings:
        for row in db.execute("SELECT * FROM annotations WHERE piece_id = ? AND removed = 0 "
                              "ORDER BY created", (piece_id,)).fetchall():
            ident = Store.new_id()
            body = _moved(json.loads(row["body_json"]), versions, ident)
            if body is None:
                continue
            db.execute("INSERT INTO annotations (id, piece_id, account_id, surface, version_id, "
                       "layer, body_json, device_id, created) VALUES (?,?,?,?,?,?,?,?,?)",
                       (ident, fresh, row["account_id"], row["surface"],
                        in_copy(row["version_id"]) if row["version_id"] else None,
                        row["layer"], json.dumps(body), row["device_id"], row["created"]))
            db.execute("INSERT INTO annotation_ops (piece_id, annotation_id, op, at) "
                       "VALUES (?,?,?,?)", (fresh, ident, "add", now))
            copied += 1
    had = live_markings(db, piece_id)
    line = f"Made as a copy of {piece['title']}"
    if had:
        line += ", with its markings" if markings else ", without its markings"
    events.record(db, fresh, device_id, "piece", line, in_copy(piece["current_version_id"]))
    return {"versions": len(versions), "markings": copied}
