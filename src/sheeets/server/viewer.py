"""The viewer's routes: pages to play from, markings, and set lists.

Installed into the API by one line in `app.create_app`, like the editor's.

Three things, and one rule each:

- **Pages.**  A version is drawn per *profile* (a page size: upright, large
  print, a screenful in landscape) with every bar carrying its place in the
  file, and with the pages goes an index of where each bar's staff sits on
  its page.  The device draws nothing itself; it asks for pictures.
- **Markings** (pen strokes, stamps, text).  Never written into the MusicXML.
  A marking is added or removed, never changed: a move is a removal and an
  addition.  So two devices cannot disagree about one, and the log of what
  happened (`annotation_ops`) is what a device pulls from.  A removed marking
  stays in the table.  A marking on the engraving names the version and the
  bar it was drawn on; shown on another version it goes where
  `notes.pair_bars` puts that bar, and where the bar has no partner it is
  listed as unplaced, never dropped.  A marking on a scan page names the page.
- **Set lists.**  An ordered list of pieces with a note on each.  The last
  writer wins, whole list at a time.
- **How the viewer behaves** (`viewer_settings`).  Three levels: common to
  the account, one set list, one piece.  A level holds only the settings set
  *there*; a setting it does not hold is inherited, and which level wins is
  the device's business (`app/src/lib/prefs.ts`).  The last writer wins, one
  level at a time.
"""

from __future__ import annotations

import json
import re
import threading
import time
from collections import OrderedDict
from xml.etree import ElementTree as ET

from fastapi import Body, Depends, FastAPI, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from .. import notes as notes_mod
from . import auth, render
from .store import Store

# Page sizes a version is drawn at, in Verovio's units (a tenth of a
# millimetre at scale 100).  The staff is the same size in each, so a smaller
# page is larger print on the same screen.
PROFILES = {
    "page": (2100, 2970),    # an upright sheet
    "large": (1500, 2121),   # the same sheet, print 1.4 times the size
    "wide": (2100, 1312),    # a screenful on a 16:10 tablet lying down
}
# Part of the cache key, with `render.LAYOUT`: change it when the index or
# the ids change.
VIEW = "2"

SURFACES = ("scan", "score")
KINDS = ("ink", "stamp", "span", "text")
MAX_BODY = 400_000          # one marking, as JSON
MAX_OPS = 2000              # one push
_ID = re.compile(r"^[A-Za-z0-9_-]{6,40}$")
_SVG = "{http://www.w3.org/2000/svg}"
_LINE = re.compile(r"M\s*(-?[\d.]+)[ ,]+(-?[\d.]+)\s*L\s*(-?[\d.]+)[ ,]+(-?[\d.]+)")
_MEASURE = re.compile(r"^m-(\d+)-(\d+)$")
_TRANSLATE = re.compile(r"translate\(\s*(-?[\d.]+)[ ,]+(-?[\d.]+)")


# ------------------------------------------------------------------ pages

def with_bar_ids(tree: ET.ElementTree) -> ET.ElementTree:
    """The file with `m-<part>-<bar>` on every bar, counted from 0 in file
    order (the editor's ids, `edits.measure_id`); Verovio keeps them."""
    for p, part in enumerate(tree.getroot().findall("part")):
        for m, measure in enumerate(part.findall("measure")):
            measure.set("id", f"m-{p}-{m}")
    return tree


def page_boxes(svg: str, page: int) -> tuple[list[list], float, float]:
    """Where each bar's staves sit on a drawn page.

    Returns (boxes, width, height): a box is [page, bar, staff, left, right,
    top line, bottom line], lengths as fractions of the page's **width**, so
    a box means the same at any size the page is shown.  `staff` counts the
    staves of the system from 0, top to bottom, over every part.  A staff of
    one line has top = bottom.
    """
    root = ET.fromstring(svg)
    inner = root.find(f"{_SVG}svg")
    view = (inner.get("viewBox") if inner is not None else "") or ""
    size = [float(x) for x in view.split()] if view else []
    if len(size) != 4 or not size[2]:
        return [], 0.0, 0.0
    width, height = size[2], size[3]
    margin = inner.find(f"{_SVG}g[@class='page-margin']")
    shift = _TRANSLATE.search(margin.get("transform", "")) if margin is not None else None
    dx, dy = (float(shift.group(1)), float(shift.group(2))) if shift else (0.0, 0.0)
    boxes = []
    for group in root.iter(f"{_SVG}g"):
        if "measure" not in (group.get("class") or "").split():
            continue
        named = _MEASURE.match(group.get("id") or "")
        if not named:
            continue
        staff = 0
        for child in group:
            if child.tag != f"{_SVG}g" or "staff" not in (child.get("class") or "").split():
                continue
            lines = [m for m in (_LINE.match(path.get("d", "")) for path in child
                                 if path.tag == f"{_SVG}path") if m]
            if lines:
                xs = [float(v) for m in lines for v in (m.group(1), m.group(3))]
                ys = [float(v) for m in lines for v in (m.group(2), m.group(4))]
                boxes.append([page, int(named.group(2)), staff,
                              round((min(xs) + dx) / width, 5), round((max(xs) + dx) / width, 5),
                              round((min(ys) + dy) / width, 5), round((max(ys) + dy) / width, 5)])
            staff += 1
    return boxes, width, height


def index_of(pages: list[str], tree: ET.ElementTree) -> dict:
    """What a device needs to know about a version's pages besides the
    pictures: how many, their shape, every bar's box, and the printed number
    of every bar (for "go to bar")."""
    boxes, width, height = [], 0.0, 0.0
    for number, svg in enumerate(pages, start=1):
        found, w, h = page_boxes(svg, number)
        boxes += found
        width, height = (w, h) if w else (width, height)
    heights = sorted(b[6] - b[5] for b in boxes if b[6] > b[5])
    # The distance from a staff's top line to its bottom line: what a
    # marking's size and height are counted in.  Four spaces of 180 where no
    # five-line staff is on any page.
    unit = heights[len(heights) // 2] if heights else (720.0 / width if width else 0.034)
    part = tree.getroot().find("part")
    numbers = [m.get("number") or "" for m in part.findall("measure")] if part is not None else []
    return {"pages": len(pages), "width": width, "height": height, "unit": round(unit, 5),
            "boxes": boxes, "numbers": numbers}


# ---------------------------------------------------------------- markings

def bar_map(old: ET.ElementTree, new: ET.ElementTree) -> list[int | None]:
    """For each bar of `old`, the bar of `new` that is the same music, or
    None where it has no partner.  The two files are lined up the way two
    readings are (`notes.pair_bars`), not by counting, so a bar put in does
    not move every marking after it."""
    mine, theirs = notes_mod.staves(old), notes_mod.staves(new)
    count = len(mine[0].bars) if mine else 0
    if not mine or not theirs:
        return [None] * count
    pairs = notes_mod.pair_bars(notes_mod.unpitched_as_pitches([s.bars for s in mine]),
                                notes_mod.unpitched_as_pitches([s.bars for s in theirs]))
    where: list[int | None] = [None] * count
    for i, j in pairs:
        if i is not None and j is not None and i < count:
            where[i] = j
    return where


class _Maps:
    """Bar maps between pairs of versions.  Versions never change, so a map
    is good for as long as it is kept."""

    def __init__(self, keep: int = 64) -> None:
        self.keep, self.held, self.lock = keep, OrderedDict(), threading.Lock()

    def get(self, key, make):
        with self.lock:
            if key in self.held:
                self.held.move_to_end(key)
                return self.held[key]
        made = make()
        with self.lock:
            self.held[key] = made
            while len(self.held) > self.keep:
                self.held.popitem(last=False)
        return made


def checked(body: dict) -> dict:
    """A marking as a device sent it, or ValueError with a sentence.

    The server needs to understand only where a marking is anchored; what it
    looks like is the interface's business and is kept as sent.
    """
    if not isinstance(body, dict):
        raise ValueError("A marking is an object.")
    if not isinstance(body.get("id"), str) or not _ID.match(body["id"]):
        raise ValueError("A marking needs an id of 6 to 40 letters, digits, - or _.")
    if body.get("kind") not in KINDS:
        raise ValueError(f"A marking is one of: {', '.join(KINDS)}.")
    layer = body.get("layer")
    if not isinstance(layer, str) or not 0 < len(layer) <= 40:
        raise ValueError("A marking names its layer.")
    anchors = [body.get("anchor")] + ([body["to"]] if body.get("to") is not None else [])
    for anchor in anchors:
        if not isinstance(anchor, dict) or anchor.get("surface") not in SURFACES:
            raise ValueError("A marking is anchored to a scan page or to a bar of the engraving.")
        if anchor["surface"] != anchors[0]["surface"]:
            raise ValueError("A marking's two ends are on the same kind of page.")
        if anchor["surface"] == "scan":
            if not isinstance(anchor.get("page"), int) or anchor["page"] < 1:
                raise ValueError("A marking on a scan names its page.")
        else:
            if not isinstance(anchor.get("version"), str) or not anchor["version"]:
                raise ValueError("A marking on the engraving names the version it was drawn on.")
            if anchor["version"] != anchors[0]["version"]:
                raise ValueError("A marking's two ends are on the same version.")
            if not isinstance(anchor.get("measure"), int) or anchor["measure"] < 0:
                raise ValueError("A marking on the engraving names its bar.")
    if len(json.dumps(body)) > MAX_BODY:
        raise ValueError("This marking is too large to keep.")
    return body


# What can be set about how the viewer behaves, and the values each takes.
# `app/src/lib/prefs.ts` holds the same list (a test reads both); a setting is
# added in both places or the server refuses it.
_COLOUR = re.compile(r"^#[0-9a-fA-F]{6}$")
SETTINGS: dict[str, object] = {
    "turnBy": ("both", "tap", "drag"),
    "zones": ("edges", "right", "bottom"),
    "step": ("page", "part", "one"),
    "part": (30, 70),
    "snap": bool,
    "animation": ("none", "slide", "fade"),
    "surround": ("theme", "black", "paper", "custom"),
    "surroundColour": _COLOUR,
    "paper": ("white", "warm", "night"),
    "margin": ("none", "small", "large"),
    "surface": ("last", "score", "scan"),
    "two": bool,
    "fit": ("page", "width"),
    "profile": tuple(PROFILES),
    "doubts": bool,
    "card": bool,
    "keys": ("all", "pages", "sideways", "updown", "space"),
    "keysSwap": bool,
    "awake": bool,
}
SCOPES = ("common", "setlist", "piece")


def clean_settings(body) -> dict:
    """One level's settings as kept: only what is set there, each a value
    its setting takes.  Anything else is refused, not dropped: a device that
    sends a setting this server does not know is told so."""
    if not isinstance(body, dict):
        raise ValueError("Settings are sent as one object.")
    out = {}
    for key, value in body.items():
        if value is None:
            continue                       # "not set here"
        allowed = SETTINGS.get(key)
        if allowed is None:
            raise ValueError(f"There is no viewer setting called {key!r}.")
        if allowed is bool:
            good = isinstance(value, bool)
        elif isinstance(allowed, re.Pattern):
            good = isinstance(value, str) and bool(allowed.match(value))
        elif isinstance(allowed[0], int):
            good = (isinstance(value, int) and not isinstance(value, bool)
                    and allowed[0] <= value <= allowed[1])
        else:
            good = isinstance(value, str) and value in allowed
        if not good:
            raise ValueError(f"The viewer setting {key!r} cannot be {value!r}.")
        out[key] = value
    return out


def forget_piece(db, piece_id: str) -> None:
    """A piece's markings go when the piece does, and it leaves every set list."""
    db.execute("DELETE FROM annotations WHERE piece_id = ?", (piece_id,))
    db.execute("DELETE FROM viewer_settings WHERE scope = 'piece' AND target = ?", (piece_id,))
    db.execute("DELETE FROM annotation_ops WHERE piece_id = ?", (piece_id,))
    for row in db.execute("SELECT id, items_json FROM setlists WHERE items_json LIKE ?",
                          (f'%"{piece_id}"%',)).fetchall():
        items = json.loads(row["items_json"])
        kept = [item for item in items if item.get("piece_id") != piece_id]
        if len(kept) != len(items):
            db.execute("UPDATE setlists SET items_json = ?, updated = ?, revision = revision + 1 "
                       "WHERE id = ?", (json.dumps(kept), time.time(), row["id"]))


class Push(BaseModel):
    ops: list[dict] = []
    after: int = 0
    version: str | None = None


class SetlistBody(BaseModel):
    name: str | None = None
    items: list[dict] | None = None


def clean_items(items: list[dict]) -> list[dict]:
    """A set list's entries as kept: an id, the piece, and a note."""
    out, seen = [], set()
    if len(items) > 500:
        raise ValueError("A set list holds at most 500 entries.")
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("piece_id"), str):
            raise ValueError("Every entry of a set list names a piece.")
        entry = str(item.get("id") or "")
        if not _ID.match(entry) or entry in seen:
            entry = Store.new_id()
        seen.add(entry)
        note = str(item.get("note") or "")
        if len(note) > 2000:
            raise ValueError("That note is too long.")
        out.append({"id": entry, "piece_id": item["piece_id"], "note": note})
    return out


def install(app: FastAPI, store: Store, require_device) -> None:
    maps = _Maps()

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

    # -------------------------------------------------------------- pages

    def kept(version_id: str, kind: str, page: int) -> bytes | None:
        with store.db(write=False) as db:
            row = db.execute("SELECT sha FROM renders WHERE version_id = ? AND kind = ? AND "
                             "page = ? AND width = 0", (version_id, kind, page)).fetchone()
        if row and store.blob_path(row["sha"]).exists():
            return store.blob_path(row["sha"]).read_bytes()
        return None

    def drawn(row, profile: str) -> str:
        """Draw a version at a profile, once: every page and the index are
        kept from the one layout.  Returns the cache kind."""
        if profile not in PROFILES:
            raise HTTPException(404, "There is no such page size.")
        kind = f"view{render.LAYOUT}.{VIEW}-{profile}"
        if kept(row["id"], kind, 0) is None:
            tree = with_bar_ids(ET.parse(store.blob_path(row["musicxml_sha"])))
            width, height = PROFILES[profile]
            try:
                pages = render.draw_pages(ET.tostring(tree.getroot(), encoding="unicode"),
                                          width, height)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
            # Verovio's own page header ("– 2 –" from the second page on) came
            # back from the Windows build with its dashes decoded as cp1252 and
            # drew as "â€“ 2 â€“".  Those three characters together are nothing
            # a title holds, so they are put right here.
            pages = [svg.replace("â€“", "–") for svg in pages]
            index = json.dumps(index_of(pages, tree)).encode()
            shas = [store.put_blob(svg.encode()) for svg in pages]
            with store.db() as db:
                for number, sha in enumerate(shas, start=1):
                    db.execute("INSERT OR REPLACE INTO renders VALUES (?,?,?,?,?)",
                               (row["id"], kind, number, 0, sha))
                db.execute("INSERT OR REPLACE INTO renders VALUES (?,?,?,?,?)",
                           (row["id"], kind, 0, 0, store.put_blob(index)))
        return kind

    forever = {"Cache-Control": "private, max-age=31536000, immutable"}

    @app.get("/api/versions/{version_id}/view/{profile}")
    def view_index(version_id: str, profile: str, device: auth.Device = Depends(require_device)):
        """A version's pages at one page size: how many, and where every
        bar's staff is on its page (`index_of`)."""
        row = version_row(device, version_id)
        kind = drawn(row, profile)
        return Response(kept(version_id, kind, 0), media_type="application/json", headers=forever)

    @app.get("/api/versions/{version_id}/view/{profile}/{page}.svg")
    def view_page(version_id: str, profile: str, page: int,
                  device: auth.Device = Depends(require_device)):
        row = version_row(device, version_id)
        kind = drawn(row, profile)
        data = kept(version_id, kind, page) if page >= 1 else None
        if data is None:
            raise HTTPException(404, "There is no such page.")
        return Response(data, media_type="image/svg+xml", headers=forever)

    # ----------------------------------------------------------- markings

    def tree_of(version_id: str):
        with store.db(write=False) as db:
            row = db.execute("SELECT musicxml_sha FROM versions WHERE id = ?",
                             (version_id,)).fetchone()
        return ET.parse(store.blob_path(row["musicxml_sha"])) if row else None

    def map_between(old: str, new: str) -> list[int | None]:
        def make():
            a, b = tree_of(old), tree_of(new)
            return bar_map(a, b) if a is not None and b is not None else []
        return maps.get((old, new), make)

    def state(piece_id: str, after: int, version: str | None) -> dict:
        """What a device that has seen everything up to `after` lacks."""
        with store.db(write=False) as db:
            cursor = db.execute("SELECT COALESCE(MAX(seq), 0) FROM annotation_ops WHERE "
                                "piece_id = ?", (piece_id,)).fetchone()[0]
            if after <= 0:
                rows = db.execute("SELECT body_json FROM annotations WHERE piece_id = ? AND "
                                  "removed = 0 ORDER BY created", (piece_id,)).fetchall()
                removed = []
            else:
                rows = db.execute(
                    "SELECT a.body_json FROM annotation_ops o JOIN annotations a ON "
                    "a.id = o.annotation_id WHERE o.piece_id = ? AND o.seq > ? AND "
                    "o.op = 'add' AND a.removed = 0 ORDER BY o.seq", (piece_id, after)).fetchall()
                removed = [r[0] for r in db.execute(
                    "SELECT annotation_id FROM annotation_ops WHERE piece_id = ? AND seq > ? "
                    "AND op = 'remove' ORDER BY seq", (piece_id, after))]
            others = [r[0] for r in db.execute(
                "SELECT DISTINCT version_id FROM annotations WHERE piece_id = ? AND removed = 0 "
                "AND surface = 'score' AND version_id IS NOT NULL", (piece_id,))]
        out = {"cursor": cursor, "added": [json.loads(r[0]) for r in rows], "removed": removed}
        if version:
            # Where the bars of every version that carries a marking are in
            # the version being shown.
            out["maps"] = {old: map_between(old, version) for old in others if old != version}
        return out

    @app.get("/api/pieces/{piece_id}/annotations")
    def annotations(piece_id: str, after: int = 0, version: str | None = None,
                    device: auth.Device = Depends(require_device)):
        """The markings on a piece: everything (`after` 0) or what has
        happened since a cursor.  With `version`, also where the bars of the
        other versions that carry markings are in that one."""
        piece_row(device, piece_id)
        if version and version_row(device, version)["piece_id"] != piece_id:
            raise HTTPException(404, "This piece has no such version.")
        return state(piece_id, after, version)

    @app.post("/api/pieces/{piece_id}/annotations")
    def push(piece_id: str, body: Push, device: auth.Device = Depends(require_device)):
        """Add and remove markings, and get back what this device lacks.

        Safe to send twice: a marking already there is not added again, and
        one already removed is not removed again, so a device that did not
        hear the answer sends the same list once more.
        """
        piece_row(device, piece_id)
        if len(body.ops) > MAX_OPS:
            raise HTTPException(413, "Too many markings at once; send them in smaller lots.")
        if body.version and version_row(device, body.version)["piece_id"] != piece_id:
            raise HTTPException(404, "This piece has no such version.")
        adds = []
        for op in body.ops:
            if op.get("op") == "add":
                try:
                    adds.append(checked(op.get("annotation")))
                except ValueError as exc:
                    raise HTTPException(422, str(exc)) from None
            elif op.get("op") != "remove" or not isinstance(op.get("id"), str):
                raise HTTPException(422, "A marking is added or removed.")
        now = time.time()
        with store.db() as db:
            mine = {r[0] for r in db.execute("SELECT id FROM versions WHERE piece_id = ?",
                                             (piece_id,))}
            for marking in adds:
                anchor = marking["anchor"]
                if anchor["surface"] == "score" and anchor["version"] not in mine:
                    raise HTTPException(422, "A marking names a version this piece does not have.")
            for op in body.ops:
                if op["op"] == "add":
                    marking = op["annotation"]
                    anchor = marking["anchor"]
                    done = db.execute(
                        "INSERT OR IGNORE INTO annotations (id, piece_id, account_id, surface, "
                        "version_id, layer, body_json, device_id, created) VALUES "
                        "(?,?,?,?,?,?,?,?,?)",
                        (marking["id"], piece_id, device.account_id, anchor["surface"],
                         anchor.get("version"), marking["layer"], json.dumps(marking),
                         device.id, now))
                    if done.rowcount:
                        db.execute("INSERT INTO annotation_ops (piece_id, annotation_id, op, at) "
                                   "VALUES (?,?,?,?)", (piece_id, marking["id"], "add", now))
                else:
                    done = db.execute(
                        "UPDATE annotations SET removed = 1, removed_at = ?, removed_by = ? "
                        "WHERE id = ? AND piece_id = ? AND removed = 0",
                        (now, device.id, op["id"], piece_id))
                    if done.rowcount:
                        db.execute("INSERT INTO annotation_ops (piece_id, annotation_id, op, at) "
                                   "VALUES (?,?,?,?)", (piece_id, op["id"], "remove", now))
        return state(piece_id, body.after, body.version)

    # ---------------------------------------------------------- set lists

    def titles(device: auth.Device) -> dict[str, dict]:
        with store.db(write=False) as db:
            return {r["id"]: {"title": r["title"], "current_version_id": r["current_version_id"]}
                    for r in db.execute("SELECT id, title, current_version_id FROM pieces "
                                        "WHERE account_id = ?", (device.account_id,))}

    def describe(row, known: dict[str, dict]) -> dict:
        items = []
        for item in json.loads(row["items_json"]):
            piece = known.get(item["piece_id"])
            # An entry whose piece is gone is said, not hidden.
            items.append({**item, "title": piece["title"] if piece else None,
                          "current_version_id": piece["current_version_id"] if piece else None,
                          "missing": piece is None})
        return {"id": row["id"], "name": row["name"], "created": row["created"],
                "updated": row["updated"], "revision": row["revision"], "items": items}

    def setlist_row(device: auth.Device, setlist_id: str):
        with store.db(write=False) as db:
            row = db.execute("SELECT * FROM setlists WHERE id = ? AND account_id = ?",
                             (setlist_id, device.account_id)).fetchone()
        if row is None:
            raise HTTPException(404, "There is no such set list.")
        return row

    def named(name: str | None) -> str:
        name = (name or "").strip()
        if not name:
            raise HTTPException(422, "A set list needs a name.")
        if len(name) > 200:
            raise HTTPException(422, "That name is too long.")
        return name

    def entries(device: auth.Device, items: list[dict]) -> str:
        try:
            cleaned = clean_items(items)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        known = titles(device)
        if any(item["piece_id"] not in known for item in cleaned):
            raise HTTPException(422, "A set list names a piece that is not in the library.")
        return json.dumps(cleaned)

    @app.get("/api/setlists")
    def setlists(device: auth.Device = Depends(require_device)):
        with store.db(write=False) as db:
            rows = db.execute("SELECT * FROM setlists WHERE account_id = ? ORDER BY updated DESC",
                              (device.account_id,)).fetchall()
        known = titles(device)
        return [describe(row, known) for row in rows]

    @app.post("/api/setlists")
    def create_setlist(body: SetlistBody, device: auth.Device = Depends(require_device)):
        name, items = named(body.name), entries(device, body.items or [])
        fresh, now = store.new_id(), time.time()
        with store.db() as db:
            db.execute("INSERT INTO setlists (id, account_id, name, items_json, created, updated) "
                       "VALUES (?,?,?,?,?,?)", (fresh, device.account_id, name, items, now, now))
        return describe(setlist_row(device, fresh), titles(device))

    @app.get("/api/setlists/{setlist_id}")
    def get_setlist(setlist_id: str, device: auth.Device = Depends(require_device)):
        return describe(setlist_row(device, setlist_id), titles(device))

    @app.put("/api/setlists/{setlist_id}")
    def change_setlist(setlist_id: str, body: SetlistBody,
                       device: auth.Device = Depends(require_device)):
        """Rename a set list, or replace its entries (order, notes).  The
        whole list is sent and the last one sent stands."""
        setlist_row(device, setlist_id)
        name = named(body.name) if body.name is not None else None
        items = entries(device, body.items) if body.items is not None else None
        with store.db() as db:
            if name is not None:
                db.execute("UPDATE setlists SET name = ? WHERE id = ?", (name, setlist_id))
            if items is not None:
                db.execute("UPDATE setlists SET items_json = ? WHERE id = ?", (items, setlist_id))
            db.execute("UPDATE setlists SET updated = ?, revision = revision + 1 WHERE id = ?",
                       (time.time(), setlist_id))
        return describe(setlist_row(device, setlist_id), titles(device))

    @app.post("/api/setlists/{setlist_id}/duplicate")
    def duplicate_setlist(setlist_id: str, device: auth.Device = Depends(require_device)):
        row = setlist_row(device, setlist_id)
        items = [{**item, "id": store.new_id()} for item in json.loads(row["items_json"])]
        fresh, now = store.new_id(), time.time()
        with store.db() as db:
            db.execute("INSERT INTO setlists (id, account_id, name, items_json, created, updated) "
                       "VALUES (?,?,?,?,?,?)", (fresh, device.account_id,
                                                f"{row['name']} (copy)"[:200], json.dumps(items),
                                                now, now))
            # A copy plays as the list it was copied from does.
            db.execute("INSERT INTO viewer_settings (account_id, scope, target, body_json, "
                       "updated) SELECT account_id, scope, ?, body_json, ? FROM viewer_settings "
                       "WHERE account_id = ? AND scope = 'setlist' AND target = ?",
                       (fresh, now, device.account_id, setlist_id))
        return describe(setlist_row(device, fresh), titles(device))

    @app.delete("/api/setlists/{setlist_id}", status_code=204)
    def delete_setlist(setlist_id: str, device: auth.Device = Depends(require_device)):
        setlist_row(device, setlist_id)
        with store.db() as db:
            db.execute("DELETE FROM setlists WHERE id = ?", (setlist_id,))
            db.execute("DELETE FROM viewer_settings WHERE scope = 'setlist' AND target = ?",
                       (setlist_id,))
        return Response(status_code=204)

    # ------------------------------------------------- how the viewer behaves

    @app.get("/api/viewer-settings")
    def viewer_settings(device: auth.Device = Depends(require_device)):
        """Every level's settings, in one answer: there are few, and a device
        about to play wants them all at once."""
        out: dict = {"common": {}, "setlists": {}, "pieces": {}}
        with store.db(write=False) as db:
            for row in db.execute("SELECT scope, target, body_json FROM viewer_settings "
                                  "WHERE account_id = ?", (device.account_id,)):
                values = json.loads(row["body_json"])
                if row["scope"] == "common":
                    out["common"] = values
                elif row["scope"] in ("setlist", "piece"):
                    out[row["scope"] + "s"][row["target"]] = values
        return out

    def keep_settings(device: auth.Device, scope: str, target: str, body) -> dict:
        try:
            values = clean_settings(body)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        with store.db() as db:
            if values:
                db.execute("INSERT INTO viewer_settings (account_id, scope, target, body_json, "
                           "updated) VALUES (?,?,?,?,?) ON CONFLICT (account_id, scope, target) "
                           "DO UPDATE SET body_json = excluded.body_json, "
                           "updated = excluded.updated",
                           (device.account_id, scope, target, json.dumps(values), time.time()))
            else:
                # Nothing set here: the level inherits everything again.
                db.execute("DELETE FROM viewer_settings WHERE account_id = ? AND scope = ? "
                           "AND target = ?", (device.account_id, scope, target))
        return values

    @app.put("/api/viewer-settings/common")
    def set_common(body: dict = Body(...), device: auth.Device = Depends(require_device)):
        """The settings every piece starts from.  The whole level is sent;
        what is left out goes back to the built-in value."""
        return keep_settings(device, "common", "", body)

    @app.put("/api/viewer-settings/setlist/{setlist_id}")
    def set_for_setlist(setlist_id: str, body: dict = Body(...),
                        device: auth.Device = Depends(require_device)):
        setlist_row(device, setlist_id)
        return keep_settings(device, "setlist", setlist_id, body)

    @app.put("/api/viewer-settings/piece/{piece_id}")
    def set_for_piece(piece_id: str, body: dict = Body(...),
                      device: auth.Device = Depends(require_device)):
        piece_row(device, piece_id)
        return keep_settings(device, "piece", piece_id, body)
