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

import copy
import hashlib
import json
import re
import threading
import time
from collections import OrderedDict
from pathlib import Path
from xml.etree import ElementTree as ET

from fastapi import Depends, FastAPI, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel

from .. import blank, edits, formats, front_matter, one_part, passages, sounding
from .. import notes as notes_mod
from ..review import order as reading_order
from . import auth, details, one_page, viewer
from .drawings import Drawings
from .store import Store

# The record of an edit, kept beside the version it made and never copied to
# a version made from that one.
EDITS = "edits.json"
_MEASURE_ID = re.compile(r'id="(m-\d+-\d+)"')
NOT_READ = ("This file was imported, not read from a scan: no engine checked it, so it "
            "has no doubts of its own.")


class PieceChange(BaseModel):
    title: str | None = None
    current_version_id: str | None = None
    # The piece's other details (`server/details.py`); "" takes one out.
    subtitle: str | None = None
    composer: str | None = None
    arranger: str | None = None
    lyricist: str | None = None
    instrument: str | None = None


class Focus(BaseModel):
    part: int = 0          # the part's place in the file, as the ids on the page count it
    measure: int = 0


class Preview(BaseModel):
    ops: list[dict] = []
    page: int | None = None
    focus: Focus | None = None
    # How the viewer draws it: {"profile", "hide", "movements", "head",
    # "texts", "instruments", "rests"} (`viewer.Print.of`).
    view: dict[str, str] = {}


class Edit(BaseModel):
    ops: list[dict]


class Copy(BaseModel):
    ops: list[dict] = []
    # {"part", "staff", "to_part", "to_staff", "measure", "onset", "to_measure", "to_onset"}
    range: dict


class Sounded(BaseModel):
    ops: list[dict] = []


class PartsWanted(BaseModel):
    parts: list[str]


class _Sessions:
    """The last few lists of edits replayed, so that one more edit, or one
    undone, does not replay the whole list and lay the score out again."""

    def __init__(self, keep: int = 24) -> None:
        self.keep = keep
        self.held: OrderedDict[str, dict] = OrderedDict()
        self.lock = threading.Lock()

    @staticmethod
    def key(version_id: str, ops: list[dict]) -> str:
        return hashlib.sha256((version_id + json.dumps(ops, sort_keys=True)).encode()).hexdigest()

    def get(self, key: str) -> dict | None:
        with self.lock:
            found = self.held.get(key)
            if found is not None:
                self.held.move_to_end(key)
            return found

    def put(self, key: str, value: dict) -> dict:
        with self.lock:
            self.held[key] = value
            while len(self.held) > self.keep:
                self.held.popitem(last=False)
        return value


def replay(sessions: _Sessions | None, version_id: str, source: Path, ops: list[dict]) -> dict:
    """The version with `ops` applied: {"tree" (marked), "said", "select"}.
    Raises HTTPException 409 naming the operation that was refused."""
    key = _Sessions.key(version_id, ops)
    found = sessions.get(key) if sessions else None
    if found is not None:
        return found
    start, state = 0, None
    if sessions and ops:
        state = sessions.get(_Sessions.key(version_id, ops[:-1]))
        start = len(ops) - 1 if state is not None else 0
    if state is None:
        tree = edits.begin(ET.parse(source))
        state = {"tree": tree, "origin": tree, "said": [], "select": []}
    tree = copy.deepcopy(state["tree"])
    said, select = list(state["said"]), list(state["select"])
    for at in range(start, len(ops)):
        try:
            done = edits.apply(tree, ops[at])
        except edits.Refused as refused:
            raise HTTPException(409, {"message": str(refused), "op": at}) from None
        said.append(done.said)
        select = done.select
    made = {"tree": tree, "origin": state["origin"], "said": said, "select": select}
    if "views" in state:
        was, now = edits.origins(state["tree"]), edits.origins(tree)
        made["views"] = {how: {"starts": one_page.moved(view["starts"], was, now), "pages": {},
                               "lines": one_page.moved(view["lines"], was, now), "was": view["was"]}
                         for how, view in state["views"].items()}
    return sessions.put(key, made) if sessions else made


def install(app: FastAPI, store: Store, settings, require_device, drawings: Drawings) -> None:
    sessions = _Sessions()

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
        return json.loads(store.blob_path(row["doubts_sha"]).read_text(encoding="utf-8"))

    def pages_of(report: dict) -> list[dict]:
        pages = report.get("pages")
        return pages if isinstance(pages, list) and all(
            isinstance(p, dict) and "first_measure" in p and "measures" in p for p in pages) else []

    # ------------------------------------------------------------ library

    @app.put("/api/pieces/{piece_id}")
    def change_piece(piece_id: str, body: PieceChange,
                     device: auth.Device = Depends(require_device)):
        """Rename a piece, set its other details, or choose which of its
        versions is the current one.

        A detail a person sets is theirs from then on: no later reading
        overwrites it.  Where the piece has a version, the change is also
        made in its file, as an edit that makes a new version (so the file
        that is downloaded says what the library says, and the correction is
        on record like any other).
        """
        piece_row(device, piece_id)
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
        with store.db() as db:
            if body.current_version_id is not None:
                mine = db.execute("SELECT * FROM versions WHERE id = ? AND piece_id = ?",
                                  (body.current_version_id, piece_id)).fetchone()
                if mine is None:
                    raise HTTPException(404, "This piece has no such version.")
                db.execute("UPDATE pieces SET current_version_id = ? WHERE id = ?",
                           (body.current_version_id, piece_id))
                details.sync(db, piece_id, store.blob_path(mine["musicxml_sha"]).read_bytes())
            if wanted:
                for role, text in wanted.items():
                    column = "title" if role == "title" else details.COLUMNS[role]
                    db.execute(f"UPDATE pieces SET {column} = ? WHERE id = ?", (text, piece_id))
                details.mark_edited(db, piece_id, wanted)
            current = db.execute("SELECT current_version_id FROM pieces WHERE id = ?",
                                 (piece_id,)).fetchone()["current_version_id"]
        version = None
        if wanted and current:
            row = version_row(device, current)
            ops = details.ops_for(ET.parse(store.blob_path(row["musicxml_sha"])), wanted)
            if ops:
                version = store_edit(row, ops, device)["version"]
        with store.db(write=False) as db:
            row = db.execute("SELECT * FROM pieces WHERE id = ?", (piece_id,)).fetchone()
        return {"id": row["id"], "title": row["title"],
                "current_version_id": row["current_version_id"], **details.of_row(row),
                "version": version}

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

    @app.get("/api/pieces/{piece_id}/versions")
    def versions(piece_id: str, device: auth.Device = Depends(require_device)):
        """Every version of a piece, oldest first: how each was made, from
        which, and how many of its doubts are still open."""
        piece = piece_row(device, piece_id)
        with store.db(write=False) as db:
            rows = db.execute("SELECT * FROM versions WHERE piece_id = ? ORDER BY created",
                              (piece_id,)).fetchall()
            read = {r[0] for r in db.execute(
                "SELECT version_id FROM jobs WHERE piece_id = ? AND version_id IS NOT NULL",
                (piece_id,))}
            answered = {}
            for r in db.execute(
                    "SELECT r.version_id, COUNT(*) FROM doubt_reviews r JOIN versions v ON "
                    "v.id = r.version_id WHERE v.piece_id = ? AND r.state != 'open' "
                    "GROUP BY r.version_id", (piece_id,)):
                answered[r[0]] = r[1]
        out = []
        for row in rows:
            provenance = json.loads(row["provenance_json"])
            kind, what = how_made(provenance, row["id"] in read)
            try:
                doubts = len(report_of(row).get("doubts", []))
            except (OSError, ValueError):
                doubts = 0
            out.append({"id": row["id"], "created": row["created"], "parent_id": row["parent_id"],
                        "kind": kind, "what": what, "doubts": doubts,
                        "doubts_open": max(0, doubts - answered.get(row["id"], 0)),
                        "current": row["id"] == piece["current_version_id"]})
        return out

    # ------------------------------------------------------------- editor

    def laid_out(row, state: dict, how: viewer.Print) -> dict:
        """Where the pages of the edited file begin, drawn this way, and the
        pages of it drawn so far."""
        views = state.setdefault("views", {})
        if how not in views:
            index = app.state.view_of(row, how)
            starts, lines, seen = {}, [], None
            for page, bar, _staff, left, _right, _top, _bottom in index["boxes"]:
                starts.setdefault(page, bar)
                if bar not in lines and (seen is None or page != seen[0] or left < seen[1] - 1e-6):
                    lines.append(bar)
                seen = (page, left)
            was, now = list(range(len(index["numbers"]))), edits.origins(state["tree"])
            first = sorted(starts.values()) or [0]
            views[how] = {"starts": one_page.moved(first, was, now), "pages": {},
                          "lines": one_page.moved(lines, was, now), "was": first}
        return views[how]

    def drawn(row, state: dict, how: viewer.Print, page: int, measure: int | None
              ) -> tuple[int, str]:
        """The page asked for, or the one a bar is on: its number from 0 and
        the drawing.  Only that page is drawn (`one_page`)."""
        tree = state["tree"]
        if not edits.origins(tree):
            return 0, ""
        try:
            view = laid_out(row, state, how)
            while True:
                starts = view["starts"]
                at = min(max(page if measure is None else one_page.page_of(starts, measure), 0),
                         len(starts) - 1)
                first = starts[at]
                if first not in view["pages"]:
                    bars = len(edits.origins(tree))
                    end = starts[at + 1] if at + 1 < len(starts) else bars
                    before = [*view["was"], len(edits.origins(state["origin"]))]
                    if (first, end) in zip(before, before[1:]) and one_page.same(
                            tree, state["origin"], first, end):
                        view["pages"][first] = app.state.view_page(row, how, before.index(first) + 1)
                        continue
                    # A bar being written into holds one note at first, and
                    # Verovio draws it as narrow as that note: too narrow to
                    # tap the next one in beside it.  The widest minimum
                    # Verovio allows, and only while there is such a bar.
                    short = any(first <= f["measure"] < end and f["edited"]
                                for f in edits.flags(tree, only_edited=True))
                    view["pages"][first], view["starts"] = how.page(
                        tree, drawings.title(row), starts, at, view["lines"],
                        {"measureMinWidth": 30} if short else None)
                # A page that holds less than it was thought to hands its last
                # bars on, and the bar wanted may be one of them.
                if measure is None or one_page.page_of(view["starts"], measure) == at:
                    return at, view["pages"][first]
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    @app.post("/api/versions/{version_id}/edit/preview")
    def preview(version_id: str, body: Preview, device: auth.Device = Depends(require_device)):
        """The version with a list of edits applied, drawn: one page of it,
        the bars on that page as the editor needs them, and every bar that
        does not add up.  Nothing is stored.  An edit that cannot be applied
        is refused (409, with which one) and the list is to go without it.
        """
        row = version_row(device, version_id)
        state = replay(sessions, version_id, store.blob_path(row["musicxml_sha"]), body.ops)
        select = state["select"]
        tree = state["tree"]
        parts = [p.get("id") for p in tree.getroot().findall("part")]
        focus = body.focus
        if focus is None and body.page is None and select:
            focus = Focus(part=parts.index(select[0][0]) if select[0][0] in parts else 0,
                          measure=select[0][1])
        if focus is None and body.page is None and body.ops and parts:
            # An edit that leaves no note to select (a text, a time, a bar
            # taken out) is still at a bar, and that bar's page is the one
            # to show: without this every such press went back to page 1.
            last = body.ops[-1]
            at = last.get("to", last.get("measure"))
            if isinstance(at, int):
                focus = Focus(part=parts.index(last["part"]) if last.get("part") in parts else 0,
                              measure=min(max(at, 0), len(edits.origins(tree)) - 1))
        try:
            how = viewer.Print.of(**{"profile": "page", **body.view})
        except (LookupError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from None
        except TypeError:
            raise HTTPException(422, "A page cannot be drawn that way.") from None
        at, svg = drawn(row, state, how, (body.page or 1) - 1,
                        focus.measure if focus is not None and body.page is None else None)
        # Verovio draws the parts' bars as one measure carrying the first
        # part's id; the bars of every part at those places are sent.
        places = {int(found.split("-")[2]) for found in _MEASURE_ID.findall(svg)}
        bars = edits.model(tree, {edits.measure_id(p, m) for p in range(len(parts))
                                  for m in places})
        counted = edits.origins(tree)
        spans = pages_of(report_of(row))
        spans = edits.spans(spans, tree) if spans else []
        return {
            "pages": len(state["views"][how]["starts"]) if svg else 0, "page": at + 1, "svg": svg, "bars": bars,
            "measures": len(counted), "parts": parts,
            "origins": counted,
            # the first bar after the page, and what the parts are called
            "through": ([*state["views"][how]["starts"], len(counted)][at + 1] if svg else 0),
            "names": [(tree.getroot().findtext(f"part-list//score-part[@id='{p}']/part-name") or "").strip()
                      for p in parts],
            "shorts": [(tree.getroot().findtext(f"part-list//score-part[@id='{p}']/part-abbreviation") or "").strip()
                       for p in parts],
            "numbers": [m.get("number") for m in tree.getroot().find("part").findall("measure")]
            if parts else [],
            "flags": edits.flags(tree), "said": state["said"],
            # the piece's details and its movements as the edits leave them
            "front": front_matter.describe(tree),
            "select": [edits.note_id(parts.index(p), m, n) for p, m, n in select if p in parts],
            "scan_pages": [next((s.get("page") for s in spans if 0 <= k - s["first_measure"]
                                 < s["measures"]), None)
                           for k in range(len(counted))] if spans else [],
        }

    @app.post("/api/versions/{version_id}/edit/copy")
    def copied(version_id: str, body: Copy, device: auth.Device = Depends(require_device)):
        """A range of the edited file as a passage the device keeps and sends
        back with a `paste`, for this piece or another (`passages.copied`)."""
        row = version_row(device, version_id)
        state = replay(sessions, version_id, store.blob_path(row["musicxml_sha"]), body.ops)
        try:
            return passages.copied(state["tree"], body.range)
        except edits.Refused as refused:
            raise HTTPException(409, str(refused)) from None

    @app.get("/api/versions/{version_id}/sound")
    def version_sound(version_id: str, device: auth.Device = Depends(require_device)):
        """A version as times, to be played back (`sounding.sound`)."""
        row = version_row(device, version_id)
        return sounding.sound(ET.parse(store.blob_path(row["musicxml_sha"])))

    @app.post("/api/versions/{version_id}/edit/sound")
    def sounds(version_id: str, body: Sounded, device: auth.Device = Depends(require_device)):
        """The edited file as times, to be played back (`sounding.sound`)."""
        row = version_row(device, version_id)
        state = replay(sessions, version_id, store.blob_path(row["musicxml_sha"]), body.ops)
        if "sound" not in state:
            state["sound"] = sounding.sound(state["tree"])
        return state["sound"]

    @app.post("/api/versions/{version_id}/edits")
    def save(version_id: str, body: Edit, device: auth.Device = Depends(require_device)):
        """Store a list of edits as a new version of the piece, made from
        this one, and make it the current one.

        A bar an edit leaves not adding up is kept as the person made it and
        listed, in the answer and as a doubt on the new version.  Every doubt
        follows its bar where bars went in or came out, and every answer
        given to a doubt carries over.
        """
        if not body.ops:
            raise HTTPException(422, "There are no edits to save.")
        return store_edit(version_row(device, version_id), body.ops, device)

    def store_edit(row, ops: list[dict], device: auth.Device) -> dict:
        version_id = row["id"]
        body = Edit(ops=ops)
        source = store.blob_path(row["musicxml_sha"])
        state = replay(None, version_id, source, body.ops)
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
        fresh = store.new_id()
        with store.db() as db:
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
        # The editor goes on in the version it just made, at the page it was
        # on, without the whole piece being drawn first.
        before = sessions.get(_Sessions.key(version_id, body.ops))
        if before and "views" in before:
            tree = edits.begin(tree)
            # (no page is "as it was": the new version has not been drawn)
            sessions.put(_Sessions.key(fresh, []), {
                "tree": tree, "origin": tree, "said": [], "select": [],
                "views": {how: {**view, "was": []} for how, view in before["views"].items()}})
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
        try:
            data = exporter.write(store.blob_path(row["musicxml_sha"]).read_bytes())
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
                                     f"({known}). A scan or a photo goes through Upload.")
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
                                                     "device": device.label}, titled=title != "Untitled")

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
            if said.get("part_of") == piece_id and not said.get("edited"):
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
                made, what = keep_piece(device, piece["title"], music, [], provenance, titled=False), "new"
            elif sha == hashlib.sha256(music).hexdigest():
                made, what = {"piece": had, "version": None}, "same"
            else:
                made, what = {"piece": had, "version": add_version(had, music, provenance)}, "changed"
            out.append({**made, "part": part, "name": name, "done": what})
        return out

    def add_version(piece_id: str, music: bytes, provenance: dict) -> str:
        report = {"doubts": [], "warnings": [], "measures": bar_count(music), "pages": []}
        version = store.new_id()
        with store.db() as db:
            parent = db.execute("SELECT current_version_id FROM pieces WHERE id = ?", (piece_id,)).fetchone()[0]
            db.execute("INSERT INTO versions VALUES (?,?,?,?,?,?,?,?)", (
                version, piece_id, parent, time.time(), json.dumps(provenance),
                store.put_blob(music), store.put_blob(json.dumps(report).encode()), None))
            db.execute("UPDATE pieces SET current_version_id = ? WHERE id = ?", (version, piece_id))
            details.sync(db, piece_id, music, report)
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
                          titled=bool((fields.get("title") or "").strip()))
        return {**made, "format": importer.name, "lossy": importer.lossy}

    def keep_piece(device, title: str, music: bytes, warnings: list, provenance: dict, titled: bool) -> dict:
        report = {"doubts": [], "warnings": warnings, "measures": bar_count(music), "pages": []}
        piece, version, now = store.new_id(), store.new_id(), time.time()
        with store.db() as db:
            db.execute("INSERT INTO pieces (id, account_id, title, created) VALUES (?,?,?,?)",
                       (piece, device.account_id, title, now))
            db.execute("INSERT INTO versions VALUES (?,?,?,?,?,?,?,?)", (
                version, piece, None, now, json.dumps(provenance),
                store.put_blob(music), store.put_blob(json.dumps(report).encode()), None))
            db.execute("UPDATE pieces SET current_version_id = ? WHERE id = ?", (version, piece))
            if titled:
                details.mark_edited(db, piece, ["title"])
            details.sync(db, piece, music, report)     # what the file itself states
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
    numbers = [bar.number for bar in theirs[0].bars] if theirs else []
    doubts = []
    for doubt in report.get("doubts", []):
        doubt = dict(doubt)
        if isinstance(doubt.get("measure"), int):
            at = where.get(doubt["measure"])
            doubt["measure"] = at
            doubt["number"] = numbers[at] if at is not None else None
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
            last = span["first_measure"] + span["measures"]
            ends = [where[i] for i in range(span["first_measure"], last) if i in where]
            end = count if k == len(pages) - 1 else (max(ends) + 1 if ends else start)
            end = max(end, start)
            made.append({**span, "first_measure": start, "measures": end - start})
            start = end
        out["pages"] = made
    return out
