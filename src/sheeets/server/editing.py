"""The library's, the editor's and the formats' routes.

Installed into the API by one line in `app.create_app`.  Like the rest of the
server it is wiring: what an edit does to a file is `sheeets.edits`, what a
format is is `sheeets.formats`.

An edit is never kept half made on the server.  The editor holds a list of
operations; `preview` replays it over the version being edited and sends back
the page drawn again, and `edits` replays it once more and stores the result
as a new version whose parent is the version edited.  The old version is as
it was.  With the new version goes `edits.json` (`edits.record`): the
operations and every bar a person touched, before and after.
"""

from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree as ET

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel

from .. import __version__, blank, edits, formats, front_matter, instruments, many_bars, one_part, page_spans, papers, part_maps, passages
from .. import record, sounding, streams, texts
from .. import notes as notes_mod
from ..review import numbered
from ..review import order as reading_order
from . import auth, desk, details, render, viewer
from .drawings import Drawings
from .store import Store

# Formats that are pictures of the pages: written from the pages the player sees.
PAGES = ("pdf", "svg", "png")
# The record of an edit, kept beside the version it made and never copied to
# a version made from that one.
EDITS = "edits.json"
NOT_READ = ("This piece was imported, not read from an original: no engine checked it, so it "
            "has no doubts of its own.")


def made_by(*modules) -> str:
    """A word that changes whenever the code of any of these modules does."""
    digest = hashlib.sha256()
    for module in modules:
        try:
            digest.update(Path(module.__file__).read_bytes())
        except (OSError, TypeError, AttributeError):
            digest.update(__version__.encode())
    return digest.hexdigest()[:12]


# What a version's times are kept under (`version_sound`).  `sounding.sound`
# changed ten times in its first eight days, so the key is made from its code
# and the modules it names rather than a number to remember to change.  It is
# 0.2 to 0.3 s of Python's lock for a part of 400 bars on this PC, asked for
# every piece by every device's offline copy, and was worked out every time.
SOUND = "sound." + made_by(sounding, edits, front_matter, instruments, papers, streams, texts)


def sound_of(musicxml: str, paper: int = 0) -> bytes:
    """A version's file (its path) as the times it sounds at, as the JSON
    that is sent.  Done in a laying-out process (`render.lay_out`)."""
    return json.dumps(sounding.sound_of(ET.parse(musicxml), paper), ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode()


def moved_since(db, piece_id: str, previous: str) -> None:
    """A write made on the version `previous` is refused (409, saying the
    version that is current) where another device saved the piece since.
    The edits route's batches (Task 11), the take route and Make current
    (Task 22) all ask it, inside the write that would follow."""
    now = db.execute("SELECT current_version_id FROM pieces WHERE id = ?",
                     (piece_id,)).fetchone()[0]
    if now != previous:
        raise HTTPException(409, {"message": "Another device saved this piece since.",
                                  "moved": now})


class PieceChange(BaseModel):
    title: str | None = None
    current_version_id: str | None = None
    previous: str | None = None   # with `current_version_id`: the version the app shows as current
    # The piece's other details (`server/details.py`); "" takes one out.
    subtitle: str | None = None
    composer: str | None = None
    arranger: str | None = None
    lyricist: str | None = None
    part: str | None = None          # the part's name: "Percussion 2"
    instrument: str | None = None    # the player's instruments, as words; the library's alone
    # Keep the title as it is and stop offering the one the original prints.
    keep_title: bool = False


class Focus(BaseModel):
    part: int = 0          # the part's place in the file, as the ids on the page count it
    measure: int = 0


class Preview(BaseModel):
    ops: list[dict] = []
    page: int | None = None
    focus: Focus | None = None
    # How the viewer draws it: {"profile", "hide", "movements", "head",
    # "texts", "instruments", "rests", "reststyle"} (`viewer.Print.of`).
    view: dict[str, str] = {}


class Edit(BaseModel):
    ops: list[dict]
    previous: str | None = None   # the version this batch follows: the last one this session made, or `id` itself for the first batch
    since: int = 0                # operations the session had already sent into `previous`
    base: str | None = None       # set by a rebase: the version the edits were first made on, before another device's save


class Copy(BaseModel):
    ops: list[dict] = []
    # {"part", "staff", "to_part", "to_staff", "measure", "onset", "to_measure", "to_onset"}
    range: dict


class Sounded(BaseModel):
    ops: list[dict] = []
    paper: int | None = None                 # of several printed parts, the one to be heard


class PartsWanted(BaseModel):
    parts: list[str]


def how_made(provenance: dict, read: bool) -> tuple[str, str]:
    """What kind of version this is and a few words for it."""
    if provenance.get("imported"):
        return "import", f"Imported from {provenance['imported'].get('filename') or 'a file'}"
    if provenance.get("edited"):
        made = provenance["edited"]
        n, bars = made.get("ops", 0), made.get("bars", 0)
        return "edit", (f"Edited: {n} change{'' if n == 1 else 's'} in "
                        f"{bars} bar{'' if bars == 1 else 's'}")
    if provenance.get("part_of"):
        return "part", "Written out from the score"
    if provenance.get("written"):
        return "written", "Begun as an empty piece"
    if provenance.get("decision") and not read:
        return "choice", f"A choice on a doubt: {str(provenance['decision']).split(': ')[-1]}"
    return "reading", f"Read by {provenance.get('engines') or 'the engines'}"


def plural(n: int, word: str = "change") -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def install(app: FastAPI, store: Store, settings, require_device, drawings: Drawings) -> None:
    from . import events      # here, not above: `events` reads `how_made` from this module

    work = desk.Desk()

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

    def report_of(row) -> dict:
        return numbered(json.loads(store.blob_path(row["doubts_sha"]).read_text(encoding="utf-8")))

    def pages_of(report: dict) -> list[dict]:
        pages = report.get("pages")
        return pages if isinstance(pages, list) and all(
            isinstance(p, dict) and "first_measure" in p and "measures" in p for p in pages) else []

    # ------------------------------------------------------------ library

    @app.put("/api/pieces/{piece_id}")
    def change_piece(piece_id: str, body: PieceChange,
                     device: auth.Device = Depends(require_device)):
        """Rename a piece, set its other details, or choose which of its
        versions is the current one.  `keep_title` makes the title the
        person's as it stands, so what the original prints is no longer
        offered beside it; nothing is written into the file for it.

        A detail a person sets is theirs from then on: no later reading
        overwrites it.  Where the piece has a version, the change is also
        made in its file, as an edit that makes a new version (so the file
        that is downloaded says what the library says, and the correction is
        on record like any other).
        """
        piece = piece_row(device, piece_id)
        title = body.title.strip() if body.title is not None else None
        if body.title is not None and not title:
            raise HTTPException(422, "A piece needs a title.")
        if title and len(title) > 200:
            raise HTTPException(422, "That title is too long.")
        wanted: dict[str, str] = {}
        if title:
            wanted["title"] = " ".join(title.split())
        for name, role in details.API_FIELDS.items():
            value = getattr(body, name)
            if name != "title" and value is not None:
                if len(value) > 300:
                    raise HTTPException(422, f"That {name} is too long.")
                wanted[role] = " ".join(value.split())
        said = None
        if wanted:
            changed = [name for name in details.API_FIELDS if getattr(body, name) is not None
                       and not (name == "title" and wanted.get("title") == piece["title"])]
            if changed:
                said = (f"Renamed to “{wanted['title']}”" if changed == ["title"]
                        else f"Changed the details: {', '.join(details.SHOWN.get(n, n) for n in changed)}")
        with store.db() as db:
            events.fill(db, piece_id, store)
            if body.current_version_id is not None:
                if body.previous:
                    moved_since(db, piece_id, body.previous)
                mine = db.execute("SELECT * FROM versions WHERE id = ? AND piece_id = ?",
                                  (body.current_version_id, piece_id)).fetchone()
                if mine is None:
                    raise HTTPException(404, "This piece has no such version.")
                already = db.execute("SELECT current_version_id FROM pieces WHERE id = ?",
                                     (piece_id,)).fetchone()[0] == mine["id"]
                db.execute("UPDATE pieces SET current_version_id = ? WHERE id = ?",
                           (body.current_version_id, piece_id))
                details.sync(db, piece_id, store.blob_path(mine["musicxml_sha"]).read_bytes())
                made = datetime.fromtimestamp(mine["created"])
                if not already:
                    events.record(db, piece_id, device.id, "piece",
                                  f"Made the version of {made.day} {made:%b %Y, %H:%M} current",
                                  mine["id"])
            if wanted:
                for role, text in wanted.items():
                    column = ("title" if role == "title" else
                              details.COLUMNS.get(role) or details.LIBRARY[role])
                    db.execute(f"UPDATE pieces SET {column} = ? WHERE id = ?", (text, piece_id))
                details.mark_edited(db, piece_id, wanted)
            if body.keep_title and not details.named(piece):
                details.mark_edited(db, piece_id, ["title"])
                events.record(db, piece_id, device.id, "piece",
                              f"Kept the title “{piece['title']}”")
            current = db.execute("SELECT current_version_id FROM pieces WHERE id = ?",
                                 (piece_id,)).fetchone()["current_version_id"]
        version = None
        if wanted and current:
            row = version_row(device, current)
            ops = details.ops_for(ET.parse(store.blob_path(row["musicxml_sha"])), wanted)
            if ops:
                version = store_edit(row, ops, device, kind="piece",
                                    line=said or "Wrote the piece's details into the reading")["version"]
        if said and version is None:
            with store.db() as db:
                events.record(db, piece_id, device.id, "piece", said)
        with store.db(write=False) as db:
            row = db.execute("SELECT * FROM pieces WHERE id = ?", (piece_id,)).fetchone()
        return {"id": row["id"], "title": row["title"],
                "current_version_id": row["current_version_id"], **details.of_row(row),
                "version": version}

    @app.get("/api/pieces/{piece_id}/versions")
    def versions(piece_id: str, limit: int | None = None, before: str | None = None,
                 device: auth.Device = Depends(require_device)):
        """The versions of a piece: how each was made, from which, and how
        many of its doubts are still open.

        Asked bare, every one, oldest first, as a list: what the apps before
        2026-12-20 ask, and still answered so.  It reads every version's
        doubts, so it grows with the piece: 4.3 s and 42 kB for a piece of
        238 versions on the server (2026-12-20).

        With `limit`, a page, newest first: `{"versions", "next", "total",
        "current"}`.  `next` is the `before` that asks for the page after
        (null at the end), `current` the current version's row (null while
        unread) whatever page it is on; `limit=0` gives that alone.  Only the
        rows sent are read."""
        piece = piece_row(device, piece_id)
        current_id = piece["current_version_id"]
        if limit is not None and not 0 <= limit <= 200:
            raise HTTPException(422, "A page holds 0 to 200 versions.")
        with store.db(write=False) as db:
            nxt = None
            if limit is None:
                rows = db.execute("SELECT * FROM versions WHERE piece_id = ? ORDER BY created, id",
                                  (piece_id,)).fetchall()
            else:
                after = ()
                where = "piece_id = ?"
                if before:
                    at = db.execute("SELECT created, id FROM versions WHERE id = ? AND piece_id = ?",
                                    (before, piece_id)).fetchone()
                    if at is None:
                        raise HTTPException(404, "There is no such version of this piece.")
                    where += " AND (created < ? OR (created = ? AND id < ?))"
                    after = (at["created"], at["created"], at["id"])
                rows = db.execute(f"SELECT * FROM versions WHERE {where} "
                                  "ORDER BY created DESC, id DESC LIMIT ?",
                                  (piece_id, *after, limit + 1)).fetchall() if limit else []
                if len(rows) > limit:
                    rows = rows[:limit]
                    nxt = rows[-1]["id"]
                total = db.execute("SELECT COUNT(*) FROM versions WHERE piece_id = ?",
                                   (piece_id,)).fetchone()[0]
                now = None
                if current_id:
                    now = next((r for r in rows if r["id"] == current_id), None) or db.execute(
                        "SELECT * FROM versions WHERE id = ?", (current_id,)).fetchone()
            ids = [r["id"] for r in rows] + ([now["id"]] if limit is not None and now else [])
            marks = ",".join("?" * len(ids))
            read, answered = set(), {}
            if ids:
                read = {r[0] for r in db.execute(
                    f"SELECT version_id FROM jobs WHERE version_id IN ({marks})", ids)}
                for r in db.execute(
                        f"SELECT version_id, COUNT(*) FROM doubt_reviews WHERE version_id IN ({marks}) "
                        "AND state != 'open' GROUP BY version_id", ids):
                    answered[r[0]] = r[1]

        def described(row) -> dict:
            provenance = json.loads(row["provenance_json"])
            kind, what = how_made(provenance, row["id"] in read)
            try:
                doubts = len(report_of(row).get("doubts", []))
            except (OSError, ValueError):
                doubts = 0
            return {"id": row["id"], "created": row["created"], "parent_id": row["parent_id"],
                    "kind": kind, "what": what, "doubts": doubts,
                    "doubts_open": max(0, doubts - answered.get(row["id"], 0)),
                    "current": row["id"] == current_id}

        out = [described(row) for row in rows]
        if limit is None:
            return out
        return {"versions": out, "next": nxt, "total": total,
                "current": next((d for d in out if d["current"]), None) or (described(now) if now else None)}

    # ------------------------------------------------------------- editor

    class Shelf:
        """What the editor's desk is handed of the version it works on."""

        def __init__(self, row) -> None:
            self.row, self.id = row, row["id"]

        def source(self) -> ET.ElementTree:
            return ET.parse(store.blob_path(self.row["musicxml_sha"]))

        def spans(self) -> list[dict]:
            return pages_of(report_of(self.row))

        def index(self, how: viewer.Print) -> dict:
            return app.state.view_of(self.row, how)

        def page(self, how: viewer.Print, page: int) -> str:
            return app.state.view_page(self.row, how, page)

        def title(self) -> str:
            return drawings.title(self.row)

    def replayed(row, ops: list[dict]) -> dict:
        try:
            return work.replay(Shelf(row), ops)
        except desk.Stopped as stopped:
            raise HTTPException(409, {"message": str(stopped), "op": stopped.op}) from None

    @app.post("/api/versions/{version_id}/edit/preview")
    def preview(version_id: str, body: Preview, background: BackgroundTasks,
                device: auth.Device = Depends(require_device)):
        """The version with a list of edits applied, drawn: one page of it,
        the bars on that page as the editor needs them, and every bar that
        does not add up (`desk.Desk.preview`).  Nothing is stored.  An edit
        that cannot be applied is refused (409, with which one) and the list
        is to go without it.
        """
        row = version_row(device, version_id)
        state = replayed(row, body.ops)
        try:
            made = work.preview(Shelf(row), body.ops, body.page,
                                body.focus.model_dump() if body.focus else None, body.view)
        except LookupError as exc:
            raise HTTPException(422, str(exc.args[0] if exc.args else exc)) from None
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        # The copy the next edit is made on, while the person looks at this one.
        background.add_task(desk.copy_ahead, state)
        return made

    @app.get("/api/versions/{version_id}/edit/desk")
    def given(version_id: str, device: auth.Device = Depends(require_device)):
        """A version as a device needs it to edit it by itself (`desk`)."""
        shelf = Shelf(version_row(device, version_id))
        return {"music": store.blob_path(shelf.row["musicxml_sha"]).read_text(encoding="utf-8"),
                "title": shelf.title(), "spans": shelf.spans()}

    @app.post("/api/versions/{version_id}/edit/copy")
    def copied(version_id: str, body: Copy, device: auth.Device = Depends(require_device)):
        """A range of the edited file as a passage the device keeps and sends
        back with a `paste`, for this piece or another (`passages.copied`)."""
        row = version_row(device, version_id)
        state = replayed(row, body.ops)
        try:
            return passages.copied(state["tree"], body.range)
        except edits.Refused as refused:
            raise HTTPException(409, str(refused)) from None

    @app.get("/api/versions/{version_id}/sound")
    def version_sound(version_id: str, paper: int = 0, device: auth.Device = Depends(require_device)):
        """A version as times, to be played back (`sounding.sound_of`): worked
        out once, in a laying-out process, and kept (`SOUND`).  `paper`: of
        several printed parts, the one to be heard."""
        if not 0 <= paper < 1000:
            raise HTTPException(422, "There is no such part.")
        row = version_row(device, version_id)
        with store.db(write=False) as db:
            found = db.execute("SELECT sha FROM renders WHERE version_id = ? AND kind = ? AND "
                               "page = ? AND width = 0", (version_id, SOUND, paper)).fetchone()
        if found and store.blob_path(found["sha"]).exists():
            data = store.blob_path(found["sha"]).read_bytes()
        else:
            data = render.lay_out(sound_of, str(store.blob_path(row["musicxml_sha"])), paper)
            with store.db() as db:
                db.execute("INSERT OR REPLACE INTO renders VALUES (?,?,?,?,?)",
                           (version_id, SOUND, paper, 0, store.put_blob(data)))
        return Response(data, media_type="application/json")

    @app.post("/api/versions/{version_id}/edit/sound")
    def sounds(version_id: str, body: Sounded, device: auth.Device = Depends(require_device)):
        """The edited file as times, to be played back (`sounding.sound_of`)."""
        row = version_row(device, version_id)
        state = replayed(row, body.ops)
        kept = state.setdefault("sound", {})
        if body.paper not in kept:
            kept[body.paper] = sounding.sound_of(state["tree"], body.paper)
        return kept[body.paper]

    @app.post("/api/versions/{version_id}/edits")
    def save(version_id: str, body: Edit, device: auth.Device = Depends(require_device)):
        """Store a list of edits as a new version of the piece, made from
        this one, and make it the current one.

        A bar an edit leaves not adding up is kept as the person made it and
        listed, in the answer and as a doubt on the new version.  Every doubt
        follows its bar where bars went in or came out, and every answer
        given to a doubt carries over.
        """
        if not body.ops and not (body.previous and body.since > 0):
            raise HTTPException(422, "There are no edits to save.")
        row = version_row(device, version_id)
        if body.base and body.previous != version_id:
            # A rebase made anywhere but on the version it follows would drop
            # that version's changes from the current one, unsaid.
            raise HTTPException(422, "Edits put on top of another version are made on that version.")
        if body.previous:
            with store.db(write=False) as db:
                made = made_already(db, row, body.ops, body.previous)
                if made is not None:
                    return made
                moved(db, row["piece_id"], body.previous)
        return store_edit(row, body.ops, device, previous=body.previous, since=body.since,
                          base=body.base)

    def moved(db, piece_id: str, previous: str) -> None:
        """A batch is refused where another device saved since the one it follows."""
        moved_since(db, piece_id, previous)

    def made_already(db, row, ops: list[dict], previous: str) -> dict | None:
        """The answer this batch was given before, where the current version is
        the one it made: its answer was lost and the app sent it again.

        Every batch of a session is made on the session's base (`row`), so the
        version it made has that parent and holds exactly these operations.
        Without this the batch sent again was refused as another device's save,
        and putting it on top applied what it adds a second time."""
        now = db.execute("SELECT current_version_id FROM pieces WHERE id = ?",
                         (row["piece_id"],)).fetchone()[0]
        if now == previous:
            return None
        parent = db.execute("SELECT parent_id FROM versions WHERE id = ?", (now,)).fetchone()
        found = db.execute("SELECT sha FROM version_files WHERE version_id = ? AND name = ?",
                           (now, EDITS)).fetchone()
        if parent is None or parent["parent_id"] != row["id"] or found is None:
            return None
        kept = json.loads(store.blob_path(found["sha"]).read_text(encoding="utf-8"))
        if [{k: v for k, v in op.items() if k != "said"} for op in kept.get("ops", [])] != ops:
            return None
        return {"version": now, "said": [op.get("said", "") for op in kept.get("ops", [])],
                "flags": kept.get("flags", []), "bars": len(kept.get("bars", []))}

    def shared(ops: list[dict], previous: str, since: int) -> int:
        """How many of the first `since` operations are the ones `previous` was made from."""
        with store.db(write=False) as db:
            found = db.execute("SELECT sha FROM version_files WHERE version_id = ? AND name = ?",
                               (previous, EDITS)).fetchone()
        if found is None:
            return 0
        kept = json.loads(store.blob_path(found["sha"]).read_text(encoding="utf-8")).get("ops", [])
        count = 0
        for sent, was in zip(ops[:since], kept):
            if sent != {k: v for k, v in was.items() if k != "said"}:
                break
            count += 1
        return count

    def bars_of(ops: list[dict], tree) -> str:
        """The bars these operations name, by their printed numbers."""
        found = []
        placed = [op for op in ops if isinstance(op.get("measure"), int) and not isinstance(op.get("measure"), bool)]
        for op in sorted(placed, key=lambda op: op["measure"]):
            found += events.printed_numbers(tree, op.get("part"), op["measure"], op["measure"])
        return events.bars_named(found)

    def store_edit(row, ops: list[dict], device: auth.Device, *, kind: str = "edit",
                   line: str | None = None, previous: str | None = None, since: int = 0,
                   base: str | None = None) -> dict:
        """Store `ops` as a new version made from `row`.  `kind` "edit" says what the
        batch did in the piece's history (`previous` and `since`: the batch's own
        changes, see `Edit`); another kind is written by the caller, as `line`."""
        version_id = row["id"]
        body = Edit(ops=ops)
        own = shared(ops, previous, since) if previous and previous != version_id else 0
        if kind == "edit":
            undone, saved = max(since - own, 0), len(ops) - own
            if not undone and not saved:
                # What was sent again, as it was: a double submit.  No version
                # and no row; the version the batch follows already is it.
                return {"version": previous, "said": [], "flags": [], "bars": 0}
        source = store.blob_path(row["musicxml_sha"])
        try:
            state = desk.Desk(keep=0).replay(Shelf(row), body.ops)
        except desk.Stopped as stopped:
            raise HTTPException(409, {"message": str(stopped), "op": stopped.op}) from None
        tree = state["tree"]
        parent = ET.parse(source)
        made = edits.record(parent, tree, body.ops, state["said"], version_id)
        report = report_of(row)
        doubts = edits.follow_doubts([dict(d) for d in report.get("doubts", [])], parent, tree)
        short = {(f["part"], f["measure"]): f for f in made["flags"]}
        touched = {(b["part"], b["measure"]) for b in made["bars"]}
        for doubt in doubts:
            where = (doubt.get("part"), doubt.get("measure"))
            if doubt.get("from") == "edit" and not doubt.get("resolved"):
                if where in short:
                    del short[where]            # said already, and still so
                elif where in touched or doubt.get("measure") is None:
                    doubt["resolved"] = "the bar was edited again and adds up now"
        for (part, measure), flag in short.items():
            doubts.append({
                "kind": "bar-length", "from": "edit", "page": None, "part": part, "staff": None,
                "measure": measure, "number": flag["number"], "suggestions": [], "resolved": "",
                "detail": f"after an edit, bar {flag['number'] or measure + 1} holds "
                          f"{flag['length']} quarter notes where its time signature asks for "
                          f"{flag['expected']}; it was left as it was made"})
        # Where a take played on a keyboard was unsure how to write a bar: the
        # other way is offered (`record.unsure_doubts`).
        doubts += record.unsure_doubts(tree)
        spans = pages_of(report)
        fresh_report = {**report, "doubts": doubts, "review_order": reading_order(doubts)}
        if isinstance(report.get("measures"), int):
            fresh_report["measures"] = len(edits.origins(tree))
        if spans:
            fresh_report["pages"] = edits.spans(spans, tree)
        music = ET.tostring(edits.finish(tree).getroot(), encoding="UTF-8", xml_declaration=True)
        provenance = json.loads(row["provenance_json"])
        provenance.pop("imported", None)
        bars = len({b["measure"] for b in made["bars"]} | {f"-{r}" for r in made["removed"]})
        provenance["edited"] = {"ops": len(body.ops), "bars": bars}
        provenance["decision"] = f"edited: {len(body.ops)} changes in {bars} bars"
        if kind == "edit":
            named = bars_of(ops[own:], tree)
            where = f" in {named}" if named else ""
            if base and saved:
                line = (f"Saved {plural(saved)}{where} on top of a version saved on another "
                        "device")
            elif undone and saved:
                line = f"Undid {undone} and saved {plural(saved)}{where} as a new version"
            elif saved:
                line = f"Saved {plural(saved)}{where} as a new version"
            else:
                line = f"Undid {plural(undone)} as a new version"
        fresh = store.new_id()
        with store.db() as db:
            events.fill(db, row["piece_id"], store)
            if previous:
                moved(db, row["piece_id"], previous)
            db.execute("INSERT INTO versions VALUES (?,?,?,?,?,?,?,?)", (
                fresh, row["piece_id"], version_id, time.time(), json.dumps(provenance),
                store.put_blob(music), store.put_blob(json.dumps(fresh_report).encode()), None))
            db.execute("INSERT INTO version_files SELECT ?, name, sha FROM version_files "
                       "WHERE version_id = ? AND name != ?", (fresh, version_id, EDITS))
            db.execute("INSERT INTO version_files VALUES (?,?,?)",
                       (fresh, EDITS, store.put_blob(json.dumps(made).encode())))
            db.execute("INSERT INTO doubt_reviews SELECT ?, doubt_index, state, device_id, at "
                       "FROM doubt_reviews WHERE version_id = ?", (fresh, version_id))
            db.execute("UPDATE pieces SET current_version_id = ? WHERE id = ?",
                       (fresh, row["piece_id"]))
            # A detail or a movement a person set is the library's from now on.
            details.sync(db, row["piece_id"], music, person=details.touched(body.ops))
            if line:
                events.record(db, row["piece_id"], device.id, kind, line, fresh,
                              {"said": state["said"][own:]} if kind == "edit" else None)
        # The editor goes on in the version it just made, at the page it was
        # on, without the whole piece being drawn first.
        before = work.kept(version_id, body.ops)
        if before and ("views" in before or before.get("papers")):
            work.renamed(before, fresh, was=version_id, ops=body.ops)
        drawings.ahead(fresh)
        return {"version": fresh, "said": state["said"], "flags": made["flags"],
                "bars": len(made["bars"])}

    @app.get("/api/versions/{version_id}/edits")
    def edit_record(version_id: str, device: auth.Device = Depends(require_device)):
        """What a person's edit did to make this version (`edits.record`)."""
        version_row(device, version_id)
        with store.db(write=False) as db:
            found = db.execute("SELECT sha FROM version_files WHERE version_id = ? AND name = ?",
                               (version_id, EDITS)).fetchone()
        if found is None:
            raise HTTPException(404, "This version was not made by an edit.")
        return json.loads(store.blob_path(found["sha"]).read_text(encoding="utf-8"))

    # ------------------------------------------------------------ formats

    @app.get("/api/formats")
    def list_formats(device: auth.Device = Depends(require_device)):
        return formats.listing()

    @app.get("/api/versions/{version_id}/export/{name}")
    def export(version_id: str, name: str, device: auth.Device = Depends(require_device)):
        row = version_row(device, version_id)
        exporter = formats.exporter(name)
        if exporter is None:
            raise HTTPException(404, "There is no such format.")
        if not exporter.available():
            raise HTTPException(409, f"{exporter.label} cannot be written on this server: the "
                                     "program that makes it is not installed.")
        music = store.blob_path(row["musicxml_sha"]).read_bytes()
        try:
            if exporter.name in PAGES:
                # The view's own pages on an upright sheet, kept once drawn:
                # what the player reads is what is printed.
                how = viewer.Print.of("page")
                count = app.state.view_of(row, how)["pages"]
                data = exporter.write(music, [app.state.view_page(row, how, n)
                                              for n in range(1, count + 1)])
            else:
                data = exporter.write(music)
        except formats.Unreadable as exc:
            raise HTTPException(422, str(exc)) from None
        return Response(data, media_type=exporter.media_type, headers={
            "Content-Disposition": f'attachment; filename="score{exporter.extension}"'})

    async def arrived(request: Request) -> tuple[str, bytes, dict]:
        limit = settings.max_upload_bytes
        declared = request.headers.get("content-length")
        too_big = f"This file is larger than {limit / 2**20:g} MB."
        if declared and declared.isdigit() and int(declared) > limit:
            raise HTTPException(413, too_big)
        form = await request.form(max_files=1)
        item = form.get("file")
        if not isinstance(item, UploadFile) and not hasattr(item, "read"):
            raise HTTPException(422, "Choose a file.")
        data = await item.read()
        if len(data) > limit:
            raise HTTPException(413, too_big)
        fields = {k: str(v) for k, v in form.items() if isinstance(v, str)}
        return Path(item.filename or "score").name, data, fields

    def converted(name: str, data: bytes) -> tuple[bytes, formats.Importer]:
        importer = formats.importer_for(name, data)
        if importer is None:
            known = ", ".join(sorted({e for i in formats.importers() for e in i.extensions}))
            raise HTTPException(422, f"{name}: this is not a notation file Sheeets can import "
                                     f"({known}). An original to be read, a PDF or a picture, goes through Upload.")
        if not importer.available():
            raise HTTPException(409, f"{importer.label} cannot be read on this server: the "
                                     "program that converts it is not installed.")
        try:
            return importer.read(data), importer
        except formats.Unreadable as exc:
            raise HTTPException(422, f"{name}: {exc}") from None

    def provenance_of(name: str, importer, device: auth.Device, extra: dict | None = None) -> dict:
        return {"imported": {"format": importer.name, "filename": name, "lossy": importer.lossy,
                             **(extra or {})},
                "decision": f"imported {name}", "device": device.label}

    def bar_count(music: bytes) -> int:
        part = ET.fromstring(music).find("part")
        return len(part.findall("measure")) if part is not None else 0

    @app.post("/api/pieces/new")
    def new_piece(body: dict, device: auth.Device = Depends(require_device)):
        """An empty piece to write in (`blank.piece`)."""
        try:
            music = ET.tostring(blank.piece(body).getroot(), encoding="UTF-8", xml_declaration=True)
        except edits.Refused as refused:
            raise HTTPException(422, str(refused)) from None
        title = " ".join(str(body.get("title") or "").split())[:300] or "Untitled"
        return keep_piece(device, title, music, [], {"decision": "written here", "written": True,
                                                     "device": device.label},
                          titled=title != "Untitled", line="Begun as an empty piece",
                          for_run=body.get("measuring") is True)

    def written_out(device, piece_id: str) -> dict[str, tuple[str, str]]:
        """The pieces made of this score's parts: {part: (piece, the sha of the
        part as it was last written out)}."""
        with store.db(write=False) as db:
            rows = db.execute(
                "SELECT v.piece_id, v.musicxml_sha, v.provenance_json FROM versions v JOIN pieces p ON "
                "p.id = v.piece_id WHERE p.account_id = ? AND v.provenance_json LIKE '%\"part_of\"%' "
                "ORDER BY v.created", (device.account_id,)).fetchall()
        out = {}
        for row in rows:
            said = json.loads(row["provenance_json"])
            # (a copy of a part is a piece of its own: `duplicate.copy_piece`)
            if said.get("part_of") == piece_id and not said.get("edited") and not said.get("copied_from"):
                out[said.get("part")] = (row["piece_id"], row["musicxml_sha"])
        return out

    def score_of(device, piece_id: str):
        piece = piece_row(device, piece_id)
        if not piece["current_version_id"]:
            raise HTTPException(409, "This piece has not been read yet.")
        row = version_row(device, piece["current_version_id"])
        return piece, row, ET.parse(store.blob_path(row["musicxml_sha"]))

    @app.get("/api/pieces/{piece_id}/parts")
    def parts_of(piece_id: str, device: auth.Device = Depends(require_device)):
        """The instruments of a score, and for each the piece that was made of
        its part, if one was."""
        _piece, _row, tree = score_of(device, piece_id)
        made = written_out(device, piece_id)
        return [{**one, "piece": made.get(one["part"], (None,))[0]} for one in one_part.listing(tree)]

    @app.post("/api/pieces/{piece_id}/parts")
    def write_parts(piece_id: str, body: PartsWanted, device: auth.Device = Depends(require_device)):
        """Each of these instruments' parts as a piece of its own.

        A part written out before gets a new version, so it stays in its set
        lists and its markings follow their bars; where the score has not
        changed for that player nothing is done, and what was edited in the
        part itself stays."""
        piece, row, tree = score_of(device, piece_id)
        known = {one["part"] for one in one_part.listing(tree)}
        if not body.parts or any(p not in known for p in body.parts):
            raise HTTPException(422, "Choose instruments of this score.")
        if len(known) < 2:
            raise HTTPException(409, "This piece has one instrument: it is a part already.")
        before, out = written_out(device, piece_id), []
        for part in dict.fromkeys(body.parts):
            music = ET.tostring(one_part.single(tree, part).getroot(), encoding="UTF-8", xml_declaration=True)
            name = one_part.name_of(tree, part)
            provenance = {"decision": f"written out from the score: {name}", "part_of": piece_id, "part": part,
                          "score": row["id"], "device": device.label}
            had, sha = before.get(part, (None, None))
            if had is None:
                made, what = keep_piece(device, piece["title"], music, [], provenance, titled=False,
                                        line=f"Written out from {piece['title']}"), "new"
            elif sha == hashlib.sha256(music).hexdigest():
                made, what = {"piece": had, "version": None}, "same"
            else:
                made, what = {"piece": had, "version": add_version(
                    had, music, provenance, device, f"Written out from {piece['title']}")}, "changed"
            out.append({**made, "part": part, "name": name, "done": what})
        return out

    def add_version(piece_id: str, music: bytes, provenance: dict, device, line: str) -> str:
        report = {"doubts": [], "warnings": [], "measures": bar_count(music), "pages": []}
        version = store.new_id()
        with store.db() as db:
            events.fill(db, piece_id, store)
            parent = db.execute("SELECT current_version_id FROM pieces WHERE id = ?", (piece_id,)).fetchone()[0]
            db.execute("INSERT INTO versions VALUES (?,?,?,?,?,?,?,?)", (
                version, piece_id, parent, time.time(), json.dumps(provenance),
                store.put_blob(music), store.put_blob(json.dumps(report).encode()), None))
            db.execute("UPDATE pieces SET current_version_id = ? WHERE id = ?", (version, piece_id))
            details.sync(db, piece_id, music, report)
            events.record(db, piece_id, device.id, "piece", line, version)
        drawings.ahead(version)
        return version

    @app.post("/api/pieces/import")
    async def import_piece(request: Request, device: auth.Device = Depends(require_device)):
        """A notation file as a new piece: no scan, no engines, no doubts."""
        name, data, fields = await arrived(request)
        return await run_in_threadpool(store_import, device, name, data, fields)

    def store_import(device, name, data, fields) -> dict:
        music, importer = converted(name, data)
        title = (fields.get("title") or "").strip() or Path(name).stem
        made = keep_piece(device, title, music, [NOT_READ], provenance_of(name, importer, device),
                          titled=bool((fields.get("title") or "").strip()),
                          line=f"Imported from {name}")
        return {**made, "format": importer.name, "lossy": importer.lossy}

    def keep_piece(device, title: str, music: bytes, warnings: list, provenance: dict, titled: bool,
                   line: str, for_run: bool = False) -> dict:
        report = {"doubts": [], "warnings": warnings, "measures": bar_count(music), "pages": []}
        piece, version, now = store.new_id(), store.new_id(), time.time()
        with store.db() as db:
            db.execute("INSERT INTO pieces (id, account_id, title, created, measuring) "
                       "VALUES (?,?,?,?,?)", (piece, device.account_id, title, now, int(for_run)))
            db.execute("INSERT INTO versions VALUES (?,?,?,?,?,?,?,?)", (
                version, piece, None, now, json.dumps(provenance),
                store.put_blob(music), store.put_blob(json.dumps(report).encode()), None))
            db.execute("UPDATE pieces SET current_version_id = ? WHERE id = ?", (version, piece))
            if titled:
                details.mark_edited(db, piece, ["title"])
            details.sync(db, piece, music, report)     # what the file itself states
            events.mark_filled(db, piece)              # its history begins here
            events.record(db, piece, device.id, "piece", line, version)
        drawings.ahead(version)
        return {"piece": piece, "version": version}

    @app.post("/api/pieces/{piece_id}/versions/import")
    async def import_version(piece_id: str, request: Request,
                             device: auth.Device = Depends(require_device)):
        """A notation file as a new version of a piece: the way a reading
        corrected in another program comes back.  Its parent is the version
        named in `parent` (the current one where none is named); the doubts
        of that version follow their bars into it where the bars can be
        lined up, and it becomes the current version."""
        name, data, fields = await arrived(request)
        return await run_in_threadpool(store_version, device, piece_id, name, data, fields)

    def store_version(device, piece_id, name, data, fields) -> dict:
        piece = piece_row(device, piece_id)
        music, importer = converted(name, data)
        parent_id = fields.get("parent") or piece["current_version_id"]
        extra = {"proofread": "all"} if fields.get("proofread") == "all" else {}
        made = provenance_of(name, importer, device, extra)
        report = {"doubts": [], "warnings": [NOT_READ], "measures": bar_count(music), "pages": []}
        parent = None
        if parent_id:
            parent = version_row(device, parent_id)
            if parent["piece_id"] != piece_id:
                raise HTTPException(404, "This piece has no such version.")
            report = carried(report_of(parent), ET.parse(store.blob_path(parent["musicxml_sha"])),
                             ET.ElementTree(ET.fromstring(music)))
            made = {**{k: v for k, v in json.loads(parent["provenance_json"]).items()
                       if k not in ("edited", "imported", "decision")}, **made}
        version = store.new_id()
        with store.db() as db:
            events.fill(db, piece_id, store)
            db.execute("INSERT INTO versions VALUES (?,?,?,?,?,?,?,?)", (
                version, piece_id, parent_id, time.time(), json.dumps(made),
                store.put_blob(music), store.put_blob(json.dumps(report).encode()), None))
            if parent is not None:
                db.execute("INSERT INTO version_files SELECT ?, name, sha FROM version_files "
                           "WHERE version_id = ? AND name != ?", (version, parent_id, EDITS))
                db.execute("INSERT INTO doubt_reviews SELECT ?, doubt_index, state, device_id, "
                           "at FROM doubt_reviews WHERE version_id = ?", (version, parent_id))
            if fields.get("proofread") == "all":
                # a corrected file brought in as "this is the page"
                from .feedback import mark_proofread
                mark_proofread(db, version, device.id)
            db.execute("UPDATE pieces SET current_version_id = ? WHERE id = ?",
                       (version, piece_id))
            details.sync(db, piece_id, music, report)
            events.record(db, piece_id, device.id, "edit",
                          f"Imported {name} as a new version", version)
        drawings.ahead(version)
        return {"piece": piece_id, "version": version, "parent": parent_id,
                "format": importer.name, "lossy": importer.lossy}


def carried(report: dict, parent: ET.ElementTree, tree: ET.ElementTree) -> dict:
    """The sidecar of a version for a corrected file imported over it: each
    doubt at the bar it was about, by lining the two files' bars up the way
    two readings are (`notes.pair_bars`), not by counting.  A doubt whose bar
    has no partner names no bar any more; nothing is dropped."""
    mine, theirs = notes_mod.staves(parent), notes_mod.staves(tree)
    count = len(theirs[0].bars) if theirs else 0
    where: dict[int, int] = {}
    if mine and len(mine) == len(theirs):
        pairs = notes_mod.pair_bars(notes_mod.unpitched_as_pitches([s.bars for s in mine]),
                                    notes_mod.unpitched_as_pitches([s.bars for s in theirs]))
        where = {i: j for i, j in pairs if i is not None and j is not None}
    elif mine and len(mine[0].bars) == count:
        where = {k: k for k in range(count)}
    printed = report.get("pages") if isinstance(report.get("pages"), list) else []
    apart = part_maps.by_part(parent, tree, printed) if page_spans.apart(printed) else {}
    numbers = {staff.part: [bar.number for bar in staff.bars] for staff in theirs}
    first = theirs[0].part if theirs else None
    doubts = []
    for doubt in report.get("doubts", []):
        doubt = dict(doubt)
        if isinstance(doubt.get("measure"), int):
            here = apart.get(doubt.get("part") or first, {} if apart else where)
            at = doubt["measure"] if many_bars.moved(doubt, here.get) else here.get(doubt["measure"])
            doubt["measure"] = at
            doubt["number"] = numbers.get(doubt.get("part"), numbers[first])[at] if at is not None else None
        doubts.append(doubt)
    out = {**report, "doubts": doubts, "review_order": reading_order(doubts),
           "warnings": list(report.get("warnings", [])) + [
               "This version is a file imported over the reading: the engines did not "
               "check it."]}
    if isinstance(report.get("measures"), int):
        out["measures"] = count
    pages = report.get("pages")
    if isinstance(pages, list) and pages and all(
            isinstance(p, dict) and "first_measure" in p and "measures" in p for p in pages):
        made, start = [], 0
        for k, span in enumerate(pages):
            closes = k == len(pages) - 1 or pages[k + 1].get("part") != span.get("part")
            if k and pages[k - 1].get("part") != span.get("part"):
                start = 0               # another printed part, from its own first bar
            mine = apart.get(span.get("part"), {}) if apart else where
            last = span["first_measure"] + span["measures"]
            ends = [mine[i] for i in range(span["first_measure"], last) if i in mine]
            end = count if closes else (max(ends) + 1 if ends else start)
            end = max(end, start)
            made.append({**span, "first_measure": start, "measures": end - start})
            start = end
        out["pages"] = made
    return out
