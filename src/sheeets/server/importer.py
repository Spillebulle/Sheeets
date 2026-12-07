"""Bringing a library in from another app: pieces, set lists and markings.

`POST /api/imports` takes the app's backup as the request's body and writes
it to disk as it arrives (a library is gigabytes; nothing is held in
memory), then a thread of the server's own works through it, one song at a
time, while the API goes on answering.  Its progress is the import's row,
streamed like a reading's (`/api/imports/{id}/events`).

For each song:

*   **A piece** whose original is the song's files: a single PDF shown whole
    is kept byte for byte; pictures stay pictures; anything else (several
    files, or a page order that leaves out or moves pages) becomes one PDF of
    exactly the pages the app showed, in its order.  The title and composer
    are the person's (they typed them in the other app), so a reading never
    overwrites them.
*   **Its annotations as markings** on the original's pages
    (`import_marks`), in the layer "My markings".
*   **A reading, or not**: the same three choices as an upload (the music,
    the titles only, or nothing), queued as ordinary jobs.

Then **the set lists**, in their order, with each entry's note.  Whatever
had no equivalent is counted with its reason in the import's summary, never
dropped quietly.

An import can be sent again: a song brought in before (same title and same
first file) is left as it is, as is a set list of the same name, unless its
piece or list has since been deleted.  So a server restarted part way
through simply starts the import again.

Wiring, like `app.py`; the format is `sheeets.imports`, the markings
`import_marks`.
"""

from __future__ import annotations

import hashlib
import io
import json
import threading
import time
from collections import Counter
from pathlib import Path

import fitz
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from PIL import Image

from ..imports import mobilesheets as ms
from . import details, jobs, render
from . import events as events_routes
from .import_marks import Page, convert, new_id
from .store import Store

APPS = {"mobilesheets": "MobileSheets"}
READS = {"1": "full", "full": "full", "0": None, "keep": None, "": None, "front": "front"}
STATES = ("receiving", "queued", "running", "done", "failed")


def _key(*parts) -> str:
    return hashlib.sha256("\0".join(str(p) for p in parts).encode()).hexdigest()[:32]


class Summary:
    """What an import did, counted as it goes."""

    def __init__(self) -> None:
        self.songs = self.pieces = self.already = self.jobs = 0
        self.setlists = self.setlists_already = self.entries = self.entries_left_out = 0
        self.annotations = self.placed = self.markings = 0
        self.kinds: Counter = Counter()          # annotations brought over, by kind
        self.left: Counter = Counter()           # (what, why) -> count
        self.skipped: list[dict] = []            # songs not made, with why
        self.warnings: list[str] = []

    def leave(self, what: str, why: str, count: int = 1) -> None:
        if count:
            self.left[(what, why)] += count

    def as_dict(self) -> dict:
        return {"songs": self.songs, "pieces": self.pieces, "already": self.already,
                "jobs": self.jobs, "setlists": self.setlists,
                "setlists_already": self.setlists_already, "entries": self.entries,
                "entries_left_out": self.entries_left_out,
                "annotations": self.annotations, "placed": self.placed,
                "markings": self.markings, "kinds": dict(self.kinds),
                "not_brought": [{"what": what, "why": why, "count": n}
                                for (what, why), n in sorted(self.left.items(), key=lambda kv: -kv[1])],
                "skipped": self.skipped[:200], "warnings": self.warnings[:50]}


# ---------------------------------------------------------------- one song


class Original:
    """A song's files as one piece's original: the uploads, and the size
    of every page in song order."""

    def __init__(self, uploads: list[tuple[str, bytes, str]], pages: list[tuple[float, float]]):
        self.uploads, self.pages = uploads, pages
        self.source = ""            # the song's own files and page orders, hashed


def original_of(song: ms.Song, read, max_pages: int) -> tuple[Original | None, str]:
    """`read(part) -> bytes`.  None and why, where nothing can be made."""
    shown = [f for f in song.files if not f.audio and f.kind not in ("placeholder",)]
    usable = [f for f in shown if f.kind in ("pdf", "image") and f.part is not None]
    if not usable:
        kinds = {f.kind for f in shown}
        if not shown:
            return None, "it has no original"
        if kinds & {"text", "chordpro"} and not kinds & {"pdf", "image"}:
            return None, "it is a text or ChordPro file, which Sheeets cannot show"
        return None, "its original is not in the backup"
    loaded = []
    for f in usable:
        data = read(f.part)
        kind = render.sniff(data)
        if kind is None:
            continue
        loaded.append((f, data, kind))
    if not loaded:
        return None, "its original is not a PDF or a picture Sheeets can open"
    source = hashlib.sha256()
    for f, data, _ in loaded:
        source.update(hashlib.sha256(data).digest() + f.page_order.encode() + b"|")
    made, why = _original(song, loaded, max_pages)
    if made is not None:
        made.source = source.hexdigest()
    return made, why


def _original(song: ms.Song, loaded: list, max_pages: int) -> tuple[Original | None, str]:
    if all(kind != render.PDF for _, _, kind in loaded):
        uploads, pages = [], []
        for f, data, kind in loaded:
            try:
                with Image.open(io.BytesIO(data)) as image:
                    pages.append((float(image.width), float(image.height)))
            except Exception:
                return None, "one of its pictures is damaged"
            uploads.append((Path(f.path).name or f"page{len(uploads) + 1}.png", data, kind))
        return Original(uploads, pages), ""
    if len(loaded) == 1:
        f, data, _ = loaded[0]
        try:
            with fitz.open(stream=data, filetype="pdf") as doc:
                if doc.needs_pass:
                    return None, "its original is locked with a password"
                count = doc.page_count
                order = ms.expand_pages(f.page_order, count)
                if order == list(range(1, count + 1)):
                    sizes = [(doc.load_page(i).rect.width, doc.load_page(i).rect.height) for i in range(count)]
                    return Original([(_pdf_name(f, song), data, render.PDF)], sizes), ""
        except Exception:
            return None, "its original is damaged and cannot be opened"
    # Several files, or pages left out or moved: one PDF of what was shown.
    out = fitz.open()
    pages = []
    try:
        for f, data, kind in loaded:
            if kind == render.PDF:
                with fitz.open(stream=data, filetype="pdf") as doc:
                    if doc.needs_pass:
                        return None, "its original is locked with a password"
                    for number in ms.expand_pages(f.page_order, doc.page_count):
                        out.insert_pdf(doc, from_page=number - 1, to_page=number - 1)
                        rect = out.load_page(out.page_count - 1).rect
                        pages.append((rect.width, rect.height))
            else:
                with Image.open(io.BytesIO(data)) as image:
                    width, height = image.size
                sheet = out.new_page(width=width * 72 / 150, height=height * 72 / 150)
                sheet.insert_image(sheet.rect, stream=data)
                pages.append((float(width), float(height)))
            if out.page_count > max_pages:
                return None, f"it has more than {max_pages} pages"
        if not out.page_count:
            return None, "its page order leaves no page"
        return Original([(_pdf_name(loaded[0][0], song), out.tobytes(garbage=3, deflate=True),
                          render.PDF)], pages), ""
    except Exception:
        return None, "its original is damaged and cannot be opened"
    finally:
        out.close()


def _pdf_name(f: ms.SongFile, song: ms.Song) -> str:
    name = Path(f.path.replace("\\", "/")).name
    return name if name.lower().endswith(".pdf") else f"{song.title or 'piece'}.pdf"


def markings_of(song: ms.Song, original: Original, summary: Summary,
                app: str) -> list[dict]:
    """The song's annotations as markings on the original's pages."""
    out: list[dict] = []
    for a in song.annotations:
        summary.annotations += 1
        if not 0 <= a.page < len(original.pages):
            summary.leave("annotation", "on a page the original does not have")
            continue
        width, height = original.pages[a.page]
        made = convert(a, Page(width, height, a.page + 1), app=app)
        if made.markings:
            summary.placed += 1
            summary.markings += len(made.markings)
            summary.kinds[a.kind] += 1
            if made.left_out:
                summary.leave(a.kind, made.left_out)
            out.extend(made.markings)
        else:
            summary.leave(a.kind, made.left_out or "nothing could be drawn")
    return out


# ------------------------------------------------------------- the import


class Importer:
    def __init__(self, store: Store, settings) -> None:
        self.store, self.settings = store, settings
        self.folder = store.root / "imports"
        self.folder.mkdir(parents=True, exist_ok=True)
        self.running: dict[str, threading.Thread] = {}
        self.lock = threading.Lock()

    def path_of(self, import_id: str) -> Path:
        return self.folder / f"{import_id}.backup"

    def start(self, import_id: str) -> None:
        with self.lock:
            if import_id in self.running and self.running[import_id].is_alive():
                return
            thread = threading.Thread(target=self.run, args=(import_id,), daemon=True,
                                      name=f"import-{import_id}")
            self.running[import_id] = thread
            thread.start()

    def resume(self) -> None:
        """At start: an import the server was working through is begun
        again (what was brought in is not brought in twice); one whose file
        did not arrive whole is failed."""
        with self.store.db() as db:
            rows = db.execute("SELECT id, state FROM imports WHERE state IN "
                              "('receiving', 'queued', 'running')").fetchall()
            for row in rows:
                if row["state"] == "receiving" or not self.path_of(row["id"]).exists():
                    db.execute("UPDATE imports SET state = 'failed', error = ?, finished = ? "
                               "WHERE id = ?", ("The server restarted before the backup had "
                                                "arrived whole. Send it again.", time.time(), row["id"]))
        for row in rows:
            if row["state"] != "receiving" and self.path_of(row["id"]).exists():
                self.start(row["id"])

    def progress(self, import_id: str, stage: str, done: int | None = None,
                 total: int | None = None, summary: Summary | None = None) -> None:
        with self.store.db() as db:
            db.execute("UPDATE imports SET stage = ?, done = ?, total = ?, summary_json = "
                       "COALESCE(?, summary_json) WHERE id = ?",
                       (stage, done, total, json.dumps(summary.as_dict()) if summary else None,
                        import_id))

    def run(self, import_id: str) -> None:
        store = self.store
        with store.db(write=False) as db:
            row = db.execute("SELECT * FROM imports WHERE id = ?", (import_id,)).fetchone()
        if row is None:
            return
        summary = Summary()
        try:
            with store.db() as db:
                db.execute("UPDATE imports SET state = 'running', stage = ? WHERE id = ?",
                           ("Reading the backup", import_id))
            path = self.path_of(import_id)
            library, _ = ms.read_library(path, workdir=self.folder)
            summary.warnings += library.warnings
            self.bring_in(row, library, path, summary)
            with store.db() as db:
                db.execute("UPDATE imports SET state = 'done', stage = 'Done', finished = ?, "
                           "summary_json = ? WHERE id = ?",
                           (time.time(), json.dumps(summary.as_dict()), import_id))
            path.unlink(missing_ok=True)
        except ms.NotABackup as exc:
            self.fail(import_id, str(exc), summary)
        except Exception as exc:    # the import's failure, not the server's
            self.fail(import_id, f"The import stopped: {exc}", summary)

    def fail(self, import_id: str, error: str, summary: Summary) -> None:
        with self.store.db() as db:
            db.execute("UPDATE imports SET state = 'failed', error = ?, finished = ?, "
                       "summary_json = ? WHERE id = ?",
                       (error[:500], time.time(), json.dumps(summary.as_dict()), import_id))
        self.path_of(import_id).unlink(missing_ok=True)

    def bring_in(self, row, library: ms.Library, path: Path, summary: Summary) -> None:
        store, app = self.store, row["app"]
        account, device, read = row["account_id"], row["device_id"], READS.get(row["read"])
        name = APPS.get(app, app)
        total = len(library.songs) + len(library.setlists)
        pieces: dict[int, str] = {}
        with open(path, "rb") as backup:
            for done, song in enumerate(library.songs):
                summary.songs += 1
                self.progress(row["id"], "Bringing in the pieces", done, total, summary)
                try:
                    made = self.one_song(backup, song, account, device, app, name, read, summary,
                                         row["id"])
                except Exception as exc:     # one song never stops the rest
                    summary.skipped.append({"title": song.title, "why": f"it could not be read ({exc})"})
                    continue
                if made:
                    pieces[song.id] = made
                time.sleep(0)                # let the API's own threads in
        for k, setlist in enumerate(library.setlists):
            self.progress(row["id"], "Bringing in the set lists", len(library.songs) + k, total, summary)
            self.one_setlist(setlist, pieces, account, app, row["id"], summary)
        self.progress(row["id"], "Done", total, total, summary)

    def _known(self, db, account: str, app: str, kind: str, key: str) -> str | None:
        found = db.execute("SELECT target_id FROM imported WHERE account_id = ? AND app = ? AND "
                           "kind = ? AND source_key = ?", (account, app, kind, key)).fetchone()
        if found is None:
            return None
        table = "pieces" if kind == "song" else "setlists"
        there = db.execute(f"SELECT 1 FROM {table} WHERE id = ? AND account_id = ?",
                           (found[0], account)).fetchone()
        return found[0] if there else None

    def one_song(self, backup, song: ms.Song, account: str, device: str | None, app: str,
                 name: str, read: str | None, summary: Summary, import_id: str = "") -> str | None:
        store = self.store
        original, why = original_of(song, lambda part: ms.read_part(backup, part),
                                    self.settings.max_pages)
        summary.leave("recording", "Sheeets keeps no recordings", song.audio)
        if original is None:
            summary.skipped.append({"title": song.title, "why": why})
            summary.leave("annotation", "its song could not be brought in", len(song.annotations))
            return None
        key = _key(song.title, original.source)
        with store.db(write=False) as db:
            there = self._known(db, account, app, "song", key)
        if there:
            summary.already += 1
            return there
        for upload_name, data, kind in original.uploads:
            try:
                render.validate_upload(data, self.settings.max_pages)
            except render.UnreadableUpload as exc:
                summary.skipped.append({"title": song.title, "why": str(exc)})
                return None
        markings = markings_of(song, original, summary, name)
        summary.leave("bookmark", "Sheeets has no bookmarks on an original yet", len(song.bookmarks))
        summary.leave("cropped page", "shown whole, as Sheeets does not crop an original", song.cropped)
        title = (song.title or Path(original.uploads[0][0]).stem)[:200]
        composer = ", ".join(song.composers or song.artists)[:300]
        piece, now = store.new_id(), time.time()
        shas = [(n, store.put_blob(data), kind) for n, data, kind in original.uploads]
        with store.db() as db:
            db.execute("INSERT INTO pieces (id, account_id, title, created) VALUES (?,?,?,?)",
                       (piece, account, title, now))
            events_routes.mark_filled(db, piece)
            details.mark_edited(db, piece, ["title"] + (["composer"] if composer else []))
            if composer:
                db.execute("UPDATE pieces SET composer = ? WHERE id = ?", (composer, piece))
            for position, (upload_name, sha, kind) in enumerate(shas):
                db.execute("INSERT INTO uploads VALUES (?,?,?,?,?)",
                           (piece, position, sha, upload_name[:200], kind))
            for marking in markings:
                db.execute("INSERT INTO annotations (id, piece_id, account_id, surface, version_id, "
                           "layer, body_json, device_id, created) VALUES (?,?,?,?,?,?,?,?,?)",
                           (marking["id"], piece, account, "scan", None, marking["layer"],
                            json.dumps(marking), device, now))
                db.execute("INSERT INTO annotation_ops (piece_id, annotation_id, op, at) "
                           "VALUES (?,?,?,?)", (piece, marking["id"], "add", now))
            db.execute("INSERT OR REPLACE INTO imported VALUES (?,?,?,?,?,?)",
                       (account, app, "song", key, piece, import_id))
            line = f"Brought in from {name}"
            if markings:
                line += f", with {len(markings)} marking{'s' if len(markings) != 1 else ''}"
            events_routes.record(db, piece, device, "piece", line)
            if read:
                jobs.enqueue(store, piece, now=now, mode=read, db=db)
                summary.jobs += 1
        summary.pieces += 1
        return piece

    def one_setlist(self, setlist: ms.Setlist, pieces: dict[int, str], account: str, app: str,
                    import_id: str, summary: Summary) -> None:
        store = self.store
        listname = (setlist.name or "Set list")[:200]
        key = _key("setlist", listname)
        with store.db(write=False) as db:
            if self._known(db, account, app, "setlist", key):
                summary.setlists_already += 1
                return
        items = []
        for song_id in setlist.songs:
            piece = pieces.get(song_id)
            if piece is None:
                summary.entries_left_out += 1
                continue
            items.append({"id": store.new_id(), "piece_id": piece,
                          "note": setlist.notes.get(song_id, "")[:2000]})
        if len(items) > 500:
            summary.leave("set list entry", "a set list holds at most 500", len(items) - 500)
            items = items[:500]
        made, now = store.new_id(), time.time()
        with store.db() as db:
            db.execute("INSERT INTO setlists (id, account_id, name, items_json, created, updated) "
                       "VALUES (?,?,?,?,?,?)", (made, account, listname, json.dumps(items), now, now))
            db.execute("INSERT OR REPLACE INTO imported VALUES (?,?,?,?,?,?)",
                       (account, app, "setlist", key, made, import_id))
        summary.setlists += 1
        summary.entries += len(items)


# ----------------------------------------------------------------- routes


def describe(row) -> dict:
    return {"id": row["id"], "app": row["app"], "app_name": APPS.get(row["app"], row["app"]),
            "filename": row["filename"], "read": row["read"], "state": row["state"],
            "stage": row["stage"], "done": row["done"], "total": row["total"],
            "error": row["error"], "created": row["created"], "finished": row["finished"],
            "summary": json.loads(row["summary_json"] or "{}")}


def install(app: FastAPI, store: Store, settings, require_device, job_stream) -> Importer:
    importer = Importer(store, settings)
    app.state.importer = importer

    def row_of(device, import_id: str):
        with store.db(write=False) as db:
            row = db.execute("SELECT * FROM imports WHERE id = ? AND account_id = ?",
                             (import_id, device.account_id)).fetchone()
        if row is None:
            raise HTTPException(404, "There is no such import.")
        return row

    @app.post("/api/imports")
    async def receive(request: Request, source: str = "mobilesheets", read: str = "0",
                      name: str = "", device=Depends(require_device)):
        """Bring in a library: the app's backup file is the request's body
        (`source`: which app made it; `read`: "1" read the music, "front"
        only the titles, "0" keep the originals only)."""
        if source not in APPS:
            raise HTTPException(422, f"Sheeets can bring in a library from: {', '.join(APPS.values())}.")
        choice = read.strip().lower()
        if choice not in READS:
            raise HTTPException(422, "Read the music (1), only the titles (front), or nothing (0).")
        limit = settings.max_import_bytes
        declared = request.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > limit:
            raise HTTPException(413, f"This backup is larger than {limit // 2**20} MB.")
        made = store.new_id()
        filename = (Path(name.replace("\\", "/")).name or "backup")[:200]
        with store.db() as db:
            db.execute("INSERT INTO imports (id, account_id, device_id, app, filename, read, state, "
                       "stage, created) VALUES (?,?,?,?,?,?,?,?,?)",
                       (made, device.account_id, device.id, source, filename,
                        READS[choice] or "", "receiving", "Receiving the backup", time.time()))
        target = importer.path_of(made)
        partial = target.with_suffix(".partial")
        size, head = 0, b""
        try:
            with open(partial, "wb") as out:
                async for chunk in request.stream():
                    if not chunk:
                        continue
                    if len(head) < 4:
                        head += chunk[: 4 - len(head)]
                        if len(head) >= 4 and int.from_bytes(head[:4], "big") not in ms.MAGICS:
                            raise HTTPException(422, "This is not a MobileSheets backup (.msb). "
                                                     "Make one in MobileSheets: Settings, Backup and "
                                                     "Restore, Backup Library.")
                    size += len(chunk)
                    if size > limit:
                        raise HTTPException(413, f"This backup is larger than {limit // 2**20} MB.")
                    out.write(chunk)
            if size < 4:
                raise HTTPException(422, "Nothing arrived: choose the backup file again.")
            partial.replace(target)
        except BaseException as exc:
            partial.unlink(missing_ok=True)
            with store.db() as db:
                db.execute("UPDATE imports SET state = 'failed', error = ?, finished = ? WHERE id = ?",
                           (exc.detail if isinstance(exc, HTTPException) else "The backup did not arrive whole.",
                            time.time(), made))
            raise
        with store.db() as db:
            db.execute("UPDATE imports SET state = 'queued', stage = 'Waiting to start' WHERE id = ?",
                       (made,))
        importer.start(made)
        return describe(row_of(device, made))

    @app.get("/api/imports")
    def imports(device=Depends(require_device)):
        with store.db(write=False) as db:
            rows = db.execute("SELECT * FROM imports WHERE account_id = ? ORDER BY created DESC "
                              "LIMIT 20", (device.account_id,)).fetchall()
        return [describe(row) for row in rows]

    @app.get("/api/imports/{import_id}")
    def one_import(import_id: str, device=Depends(require_device)):
        return describe(row_of(device, import_id))

    @app.get("/api/imports/{import_id}/events")
    def import_events(import_id: str, device=Depends(require_device)):
        row_of(device, import_id)
        return StreamingResponse(job_stream(lambda: describe(row_of(device, import_id))),
                                 media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    return importer
