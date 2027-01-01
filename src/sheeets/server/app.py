"""The HTTP API: the one contract every client uses.

The browser UI, the desktop app and the Android app all go through these
routes and nothing else; FastAPI publishes them at `/api/openapi.json`.
Workers have their own routes under `/api/worker/` and their own kind of
token, so a stolen worker token cannot read the library and a device token
cannot pretend to have read a page.
"""

from __future__ import annotations

import html

import asyncio
import hmac
import json
import os
import re
import secrets
import sys
import threading
import time
from collections import OrderedDict
from pathlib import Path
from xml.etree import ElementTree as ET

from fastapi import Depends, FastAPI, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel

from .. import __version__, decisions, dropped_bars, instruments, page_spans
from ..review import numbered
from ..review import order as reading_order
from . import auth, builtin_sounds, choices, details, duplicate, editing, evidence, importer, jobs, measuring, offers, render, sounds, split
from . import events as events_routes
from . import printing
from . import feedback as feedback_routes
from . import viewer as viewer_routes
from .config import Settings
from .drawings import Drawings
from .offers import OFFERS, OWN_SECOND_READING, PAGE_READINGS, SECOND_READING, offered
from .progress import ProgressEvent
from .store import Store

WEB = Path(__file__).parent / "web"


def shown_state(stored: str) -> str:
    """What a stored review state means now: "checked" is the first
    interface's word for "right"."""
    return "right" if stored == "checked" else stored


class Setup(BaseModel):
    name: str
    password: str
    label: str = "First device"
    code: str = ""


class SignIn(BaseModel):
    name: str
    password: str
    label: str = "Unnamed device"


# The width the interface asks for a scan at (`SCAN_WIDTH` in `lib/pages.ts`).
SCAN_WIDTH = 2200


PIECE_ID = re.compile(r"^[A-Za-z0-9_-]{6,40}$")


class ReviewState(BaseModel):
    state: str


class Taken(BaseModel):
    instrument: str | None = None            # a key of `sheeets.instruments`
    previous: str | None = None              # the version the app shows as current (none from an older app)
    # A text a doubt left out for want of a bar, written at the bar a person
    # picked (`offers.writable`): the bar, and which of the doubt's texts.
    part: str | None = None
    measure: int | None = None
    text: str | None = None
    # The card a person chose where it is not the doubt's own offer: the first
    # engine's other reading of the bar (`offers.chosen_offer`).
    offer: str | None = None


class PrintAsked(BaseModel):
    """A piece as Play shows it (`printing`): which version, the original or
    the reading, the print string the device asks its pages with
    (`app/src/lib/prefs.ts`, `printOf`), the paper, and each page's markings
    as SVG in units `k` across the page."""
    version: str | None = None
    surface: str = "score"
    print: str = "page"
    paper: str = "white"
    marks: dict[str, str] = {}
    # the highlighter's strokes, laid under the music as Play blends them
    under: dict[str, str] = {}
    k: float = 1000.0


_PRINT_WORDS = ("hide", "movements", "head", "texts", "instruments", "rests", "reststyle")


class Rescan(BaseModel):
    thorough: bool = False                   # let the second engine read it too
    front: bool = False                      # read only the title, names and movements


class FrontRead(BaseModel):
    """What a titles-only reading found (`front_read.Reading`, by role)."""
    fields: dict[str, str] = {}              # front_matter role -> text, surely read
    offered: dict[str, str] = {}             # read, not surely: offered only
    movements: list[dict] = []               # {page, system, number, title}
    warnings: list[str] = []


# What the upload form's `read` says: "1" the music, "0" nothing (keep the
# original), "front" only the words round the music.
READ_CHOICES = {"1": "full", "full": "full", "0": None, "keep": None, "front": "front"}


class Duplicate(BaseModel):
    markings: bool = False                   # copy the markings drawn on it too
    id: str | None = None                    # the copy's, chosen by the device: sent twice it is one copy


class Failure(BaseModel):
    error: str


class CardSaid(BaseModel):
    missing: str = ""                        # why the worker cannot use its graphics card; empty: it can


def proxy_options() -> dict:
    """Which proxies may tell the server a client's address.

    Only the proxies named in SHEEETS_TRUSTED_PROXIES (addresses or networks,
    comma-separated); by default only this machine.  Trusting every address
    made uvicorn take the leftmost X-Forwarded-For entry, which the client
    writes itself, and the sign-in limit could be dodged through the proxy.
    """
    trusted = os.environ.get("SHEEETS_TRUSTED_PROXIES", "127.0.0.1").strip()
    if not trusted or "*" in trusted:
        raise ValueError("SHEEETS_TRUSTED_PROXIES must name the proxy's address or network, "
                         "not '*'.")
    return {"proxy_headers": True, "forwarded_allow_ips": trusted}


# Where the desktop and Android apps load the interface from.  The shells
# carry the interface inside themselves, so every call they make to a server
# is cross-origin: WebView2 on Windows and the Android WebView serve it from
# http://tauri.localhost (https where the shell asks for that), WebKit on
# Linux and macOS from tauri://localhost.
APP_ORIGINS = ("http://tauri.localhost", "https://tauri.localhost", "tauri://localhost")


def app_origins() -> list[str]:
    """The origins whose pages may read this server's answers.

    The apps' own, and any more named in SHEEETS_APP_ORIGINS (comma-separated;
    a development server's address, say).  Never every origin: the server is
    told who is asking by a bearer token and not by a cookie, so an allowed
    origin gains nothing it has no token for, but there is no reason for a
    page on some other site to be able to read a sign-in's answer at all.
    """
    more = [o.strip().rstrip("/") for o in os.environ.get("SHEEETS_APP_ORIGINS", "").split(",")]
    if any("*" in o for o in more):
        raise ValueError("SHEEETS_APP_ORIGINS must name each origin, not '*'.")
    return [*APP_ORIGINS, *(o for o in more if o)]


def _bearer(request: Request) -> str:
    header = request.headers.get("authorization", "")
    return header[7:].strip() if header.lower().startswith("bearer ") else ""


def require_device(request: Request) -> auth.Device:
    device = auth.device_for(request.app.state.store, _bearer(request), kind="device")
    if device is None:
        raise HTTPException(401, "Sign in to continue.")
    return device


def require_worker(request: Request) -> auth.Device:
    device = auth.device_for(request.app.state.store, _bearer(request), kind="worker")
    if device is None:
        raise HTTPException(401, "This worker is not signed in.")
    return device


async def job_stream(get, poll: float = 1.0, keepalive: float = 15.0):
    """Server-sent events for one job, until it is done or failed.

    `get` returns the job as a dict and is run off the event loop.  A comment
    line goes out whenever nothing else has for `keepalive` seconds: a proxy
    closes a silent response after a minute, and a page can take longer.
    """
    loop = asyncio.get_running_loop()
    last, sent = None, loop.time()
    while True:
        job = await asyncio.to_thread(get)
        shown = json.dumps(job)
        if shown != last:
            yield f"event: progress\ndata: {shown}\n\n"
            last, sent = shown, loop.time()
        if job["state"] in ("done", "failed"):
            yield f"event: {job['state']}\ndata: {shown}\n\n"
            return
        if loop.time() - sent >= keepalive:
            yield ": keep-alive\n\n"
            sent = loop.time()
        await asyncio.sleep(poll)


def _megabytes(size: int) -> str:
    return f"{size / 2**20:g} MB"


def create_app(settings: Settings) -> FastAPI:
    store = Store(settings)
    drawings = Drawings(store, ahead=settings.draw_processes > 0)
    render.draw_apart(settings.draw_processes)
    render.lay_out_apart(settings.layout_processes, viewer_routes.warm)
    app = FastAPI(title="Sheeets", version=__version__, openapi_url="/api/openapi.json",
                  docs_url="/api/docs", redoc_url=None)
    # No credentials: sign-in is the Authorization header the app writes, and
    # no cookie exists for a browser to attach.  X-Pages is read by Review and
    # Proofread.  A preflight is kept for the two hours Chromium allows.
    app.add_middleware(CORSMiddleware, allow_origins=app_origins(), allow_credentials=False,
                       allow_methods=["GET", "POST", "PUT", "DELETE"],
                       allow_headers=["Authorization", "Content-Type"],
                       expose_headers=["X-Pages"], max_age=7200)
    # A drawn page is 300 to 400 KB and an eighth of that packed, which is what
    # a tablet away from home waits for.  Pictures and the progress stream are
    # left alone by the middleware itself.
    app.add_middleware(GZipMiddleware, minimum_size=2000, compresslevel=4)
    app.state.store = store
    app.state.limiter = auth.RateLimiter()
    # Until the account exists, setup needs this code, which `serve` prints to
    # its log: otherwise whoever reached a new server first would own it.
    app.state.setup_code = secrets.token_hex(4)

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

    def uploads_of(piece_id: str):
        with store.db(write=False) as db:
            return db.execute("SELECT * FROM uploads WHERE piece_id = ? ORDER BY position",
                              (piece_id,)).fetchall()

    def describe_piece(row) -> dict:
        return describe_pieces([row])[0]

    def describe_pieces(rows) -> list[dict]:
        """What the API says of each piece, from a few queries over all of
        them.  The library lists every piece at once: asked piece by piece
        (five queries and four connections each, two of them reading the
        whole versions and jobs tables) it took 1.2 s for 173 pieces on the
        server (2026-12-09)."""
        if not rows:
            return []
        ids = [row["id"] for row in rows]
        marks = ",".join("?" * len(ids))
        with store.db(write=False) as db:
            versions: dict[str, list[dict]] = {i: [] for i in ids}
            for v in db.execute("SELECT id, piece_id, created, parent_id FROM versions "
                                f"WHERE piece_id IN ({marks}) ORDER BY created", ids):
                versions[v["piece_id"]].append({"id": v["id"], "created": v["created"],
                                                "parent_id": v["parent_id"]})
            begun = {v["piece_id"]: v["provenance_json"] for v in db.execute(
                "SELECT piece_id, provenance_json FROM versions AS v "
                f"WHERE piece_id IN ({marks}) AND id = (SELECT id FROM versions "
                "WHERE piece_id = v.piece_id ORDER BY created LIMIT 1)", ids)}
            latest = jobs.latest_for_many(db, ids)
            drawn = duplicate.live_markings_of(db, ids)
            uploads: dict[str, list] = {i: [] for i in ids}
            for u in db.execute(f"SELECT * FROM uploads WHERE piece_id IN ({marks}) "
                                "ORDER BY position", ids):
                uploads[u["piece_id"]].append(u)
        return [_described(row, versions[row["id"]], json.loads(begun[row["id"]])
                           if row["id"] in begun else {}, latest.get(row["id"]),
                           drawn.get(row["id"], 0), uploads[row["id"]]) for row in rows]

    def _described(row, versions: list[dict], begun: dict, job, drawn: int, uploads) -> dict:
        return {
            "id": row["id"], "title": row["title"], "created": row["created"],
            "current_version_id": row["current_version_id"],
            **details.of_row(row),
            "uploads": [{"position": u["position"], "filename": u["filename"],
                         "media_type": u["media_type"]} for u in uploads],
            "versions": versions,
            # how a piece with no scan came to be
            "origin": "part" if begun.get("part_of") else "written" if begun.get("written") else "import",
            # made by the app's measuring run for itself: not listed in the library
            "measuring": bool(row["measuring"]),
            "job": job.as_dict() if job else None,
            # the markings on it now: whether a copy asks about them
            "markings": drawn,
        }

    def cached(version_id: str, kind: str, page: int, width: int, make) -> bytes:
        with store.db(write=False) as db:
            row = db.execute("SELECT sha FROM renders WHERE version_id = ? AND kind = ? "
                             "AND page = ? AND width = ?", (version_id, kind, page, width)
                             ).fetchone()
        if row and store.blob_path(row["sha"]).exists():
            return store.blob_path(row["sha"]).read_bytes()
        data = make()
        sha = store.put_blob(data)
        with store.db() as db:
            db.execute("INSERT OR REPLACE INTO renders VALUES (?,?,?,?,?)",
                       (version_id, kind, page, width, sha))
        return data

    # ------------------------------------------------------- open routes

    @app.get("/api/health")
    def health():
        counts = jobs.counts(store)
        return {"ok": True, "version": __version__,
                "queued": counts.get("queued", 0), "running": counts.get("running", 0),
                "card": jobs.card_state(store)}

    @app.get("/api/health/card")
    def card_health():
        """For a monitor that only looks at the status: 503 while a worker
        with a graphics card cannot use it or is not heard from."""
        card = jobs.card_state(store)
        return JSONResponse({"card": card}, 503 if card in ("missing", "silent") else 200)

    @app.get("/api/setup")
    def setup_needed():
        return {"needed": not auth.accounts_exist(store)}

    @app.post("/api/setup")
    def setup(body: Setup):
        if not hmac.compare_digest(body.code.strip().lower(), app.state.setup_code):
            raise HTTPException(403, "Enter the setup code printed in the server's log.")
        try:
            account = auth.create_account(store, body.name, body.password)
        except auth.AccountExists as exc:
            raise HTTPException(409, str(exc)) from None
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        return {"token": auth.new_token(store, account, body.label)}

    @app.post("/api/sessions")
    def sign_in(body: SignIn, request: Request):
        key = request.client.host if request.client else "unknown"
        try:
            app.state.limiter.check(key)
        except auth.TooManyAttempts as exc:
            raise HTTPException(429, str(exc)) from None
        try:
            token = auth.sign_in(store, body.name, body.password, body.label)
        except auth.BadCredentials as exc:
            app.state.limiter.fail(key)
            raise HTTPException(401, str(exc)) from None
        app.state.limiter.clear(key)
        return {"token": token}

    # ---------------------------------------------------------- devices

    @app.get("/api/devices")
    def devices(device: auth.Device = Depends(require_device)):
        return [{"id": d.id, "label": d.label, "kind": d.kind, "created": d.created,
                 "last_seen": d.last_seen, "this": d.id == device.id}
                for d in auth.list_devices(store, device.account_id)]

    @app.delete("/api/devices/{device_id}", status_code=204)
    def revoke(device_id: str, device: auth.Device = Depends(require_device)):
        if not auth.revoke(store, device.account_id, device_id):
            raise HTTPException(404, "There is no such device.")
        return Response(status_code=204)

    # ----------------------------------------------------------- pieces

    @app.post("/api/pieces")
    async def create_piece(request: Request, device: auth.Device = Depends(require_device)):
        limit = settings.max_upload_bytes
        too_big = f"This upload is larger than {_megabytes(limit)}."
        declared = request.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > limit:
            raise HTTPException(413, too_big)
        form = await request.form(max_files=settings.max_pages)
        files = [f for f in form.getlist("files") if isinstance(f, UploadFile) or
                 hasattr(f, "read")]
        if not files:
            raise HTTPException(422, "Choose at least one file.")
        arrived: list[tuple[str, bytes]] = []
        total = 0
        for item in files:
            data = await item.read()
            total += len(data)
            if total > limit:
                raise HTTPException(413, too_big)
            arrived.append((Path(item.filename or "upload").name, data))
        title = str(form.get("title") or "").strip()
        # "0": keep the scan and do not read it.  It can be read later
        # (`rescan`), and is played from and written on like any other.
        # "front": read only its title, names, instrument and movements.
        choice = str(form.get("read") or "1").strip().lower()
        if choice not in READ_CHOICES:
            raise HTTPException(422, "Read the music (1), keep the original only (0), "
                                     "or read only its titles (front).")
        read = READ_CHOICES[choice]
        # A device that could not hear the first answer sends the piece again
        # under the id it gave it, and it is still one piece.
        wanted = str(form.get("id") or "") or None
        if wanted is not None and not PIECE_ID.match(wanted):
            raise HTTPException(422, "That is not an id a piece can have.")
        for_run = str(form.get("measuring") or "") == "1"     # the measuring run's own
        # Opening PDFs, hashing and writing are slow; off the event loop, so
        # one upload does not stall every other request.
        return await run_in_threadpool(store_piece, device, arrived, title, read, wanted, for_run)

    def store_piece(device: auth.Device, arrived: list[tuple[str, bytes]], title: str,
                    read: str | None, wanted: str | None, for_run: bool = False) -> dict:
        if wanted:
            with store.db(write=False) as db:
                taken = db.execute("SELECT * FROM pieces WHERE id = ?", (wanted,)).fetchone()
            if taken is not None:
                if taken["account_id"] != device.account_id:
                    raise HTTPException(409, "That id is taken.")
                there = describe_piece(taken)
                return {"piece": there, "job": there["job"]}
        received: list[tuple[str, bytes, str]] = []
        for name, data in arrived:
            try:
                kind = render.validate_upload(data, settings.max_pages)
            except render.UnreadableUpload as exc:
                raise HTTPException(422, f"{name}: {exc}") from None
            received.append((name, data, kind))
        pdfs = sum(1 for _, _, kind in received if kind == render.PDF)
        if pdfs and len(received) > 1:
            raise HTTPException(422, "Upload either one PDF or images, not both."
                                if pdfs < len(received) else "Upload one PDF at a time.")
        if len(received) > settings.max_pages:
            raise HTTPException(422, f"This upload has {len(received)} pages; "
                                     f"the limit is {settings.max_pages}.")
        # A title typed at upload is the person's; without one the piece goes
        # by its file's name until someone says otherwise, and what the page
        # prints is offered beside it when the reading arrives.
        chosen = bool(title)
        title = title or Path(received[0][0]).stem
        # the part's name a file's name ends in ("<title> - Percussion 2.pdf"),
        # until a reading of the page or a person says another
        part = details.part_of_name(received[0][0]) if len(received) == 1 else ""
        piece = wanted or store.new_id()
        now = time.time()
        with store.db() as db:
            db.execute("INSERT INTO pieces (id, account_id, title, created, part, measuring) "
                       "VALUES (?,?,?,?,?,?)",
                       (piece, device.account_id, title, now, part, int(for_run)))
            events_routes.mark_filled(db, piece)    # its history begins here
            if chosen:
                details.mark_edited(db, piece, ["title"])
            for position, (name, data, kind) in enumerate(received):
                db.execute("INSERT INTO uploads VALUES (?,?,?,?,?)",
                           (piece, position, store.put_blob(data), name, kind))
        if read:
            jobs.enqueue(store, piece, now=now, mode=read)
        made = describe_piece(piece_row(device, piece))
        return {"piece": made, "job": made["job"]}

    @app.get("/api/pieces")
    def list_pieces(device: auth.Device = Depends(require_device)):
        with store.db(write=False) as db:
            rows = db.execute("SELECT * FROM pieces WHERE account_id = ? ORDER BY created DESC",
                              (device.account_id,)).fetchall()
        return describe_pieces(rows)

    def scan_count(piece_id: str) -> int:
        uploads = uploads_of(piece_id)
        if uploads and uploads[0]["media_type"] == render.PDF:
            return render.scan_pages(store.blob_path(uploads[0]["sha"]), render.PDF)
        return len(uploads)

    @app.get("/api/pieces/{piece_id}")
    def get_piece(piece_id: str, device: auth.Device = Depends(require_device)):
        return {**describe_piece(piece_row(device, piece_id)), "scan_pages": scan_count(piece_id)}

    @app.post("/api/pieces/{piece_id}/rescan")
    def rescan(piece_id: str, body: Rescan | None = None,
               device: auth.Device = Depends(require_device)):
        """Read the piece again, with the engines the workers have now.

        `thorough`: the second engine reads it as well.  It takes about three
        times as long and finds more wrong bars in scanned piano music, at the
        price of many more doubts on right ones.
        The readings made before are kept as versions; the new one becomes
        current when it arrives.  A piece already waiting or being read is not
        queued twice.
        """
        piece_row(device, piece_id)
        latest = jobs.latest_for(store, piece_id)
        if latest is not None and latest.state in ("queued", "running"):
            raise HTTPException(409, "This piece is already waiting to be read, or being read.")
        thorough = bool(body and body.thorough)
        front = bool(body and body.front)
        job = jobs.enqueue(store, piece_id, thorough=thorough and not front,
                           mode="front" if front else "full")
        with store.db() as db:
            events_routes.fill(db, piece_id, store)
            events_routes.record(db, piece_id, device.id, "reading", (
                "Asked for the original's titles to be read" if front else
                "Asked for the original to be read again" + (", more thoroughly" if thorough else "")))
        return {"job": jobs.get(store, job).as_dict()}

    @app.delete("/api/pieces/{piece_id}", status_code=204)
    def delete_piece(piece_id: str, device: auth.Device = Depends(require_device)):
        """The piece, its scans, every version and every decision made on it.

        A worker still reading it is turned away at its next report (its job
        is gone).  A file is removed only when no other piece uses it: files
        are kept once by their hash, so the same scan uploaded twice is one.
        """
        piece_row(device, piece_id)
        with store.db() as db:
            versions = [r[0] for r in db.execute("SELECT id FROM versions WHERE piece_id = ?",
                                                 (piece_id,))]
            marks = ",".join("?" * len(versions))
            shas = {r[0] for r in db.execute("SELECT sha FROM uploads WHERE piece_id = ?",
                                             (piece_id,))}
            if versions:
                for row in db.execute(f"SELECT musicxml_sha, doubts_sha, preview_sha FROM "
                                      f"versions WHERE id IN ({marks})", versions):
                    shas.update(sha for sha in row if sha)
                for table in ("version_files", "renders"):
                    shas.update(r[0] for r in db.execute(
                        f"SELECT sha FROM {table} WHERE version_id IN ({marks})", versions))
                for table in ("doubt_reviews", "version_files", "renders"):
                    db.execute(f"DELETE FROM {table} WHERE version_id IN ({marks})", versions)
            feedback_routes.forget_piece(db, piece_id, versions)
            viewer_routes.forget_piece(db, piece_id)
            events_routes.forget_piece(db, piece_id)
            db.execute("UPDATE pieces SET current_version_id = NULL WHERE id = ?", (piece_id,))
            for table in ("versions", "uploads", "jobs"):
                db.execute(f"DELETE FROM {table} WHERE piece_id = ?", (piece_id,))
            db.execute("DELETE FROM pieces WHERE id = ?", (piece_id,))
            # Under the same write lock as every insert that names a blob, so a
            # file cannot be taken from under an upload arriving now.
            store.forget_unused(db, shas)

    @app.post("/api/pieces/{piece_id}/duplicate")
    def duplicate_piece(piece_id: str, body: Duplicate | None = None,
                        device: auth.Device = Depends(require_device)):
        """A new piece, "<title> (copy)", with the same originals, every
        version with its doubts and answers, and the details; the markings
        only with `markings`.  In no set list.  `duplicate.py` says what is
        copied and why."""
        body = body or Duplicate()
        piece_row(device, piece_id)
        if body.id is not None and not PIECE_ID.match(body.id):
            raise HTTPException(422, "That is not an id a piece can have.")
        fresh = body.id or store.new_id()
        with store.db() as db:
            taken = db.execute("SELECT account_id FROM pieces WHERE id = ?", (fresh,)).fetchone()
            if taken is not None and taken["account_id"] != device.account_id:
                raise HTTPException(409, "That id is taken.")
            if taken is None:
                duplicate.copy_piece(db, piece_id, fresh, device.id, body.markings, store)
        made = piece_row(device, fresh)
        if made["current_version_id"]:
            drawings.ahead(made["current_version_id"])
        return {**describe_piece(made), "scan_pages": scan_count(fresh)}

    @app.get("/api/pieces/{piece_id}/scan/{page}.png")
    def scan_page(piece_id: str, page: int, width: int = 1600,
                  device: auth.Device = Depends(require_device)):
        piece_row(device, piece_id)
        return Response(scan_png(piece_id, page, max(200, min(width, 3000))),
                        media_type="image/png",
                        headers={"Cache-Control": "private, max-age=31536000, immutable"})

    def scan_png(piece_id: str, page: int, width: int) -> bytes:
        uploads = uploads_of(piece_id)
        pages = scan_count(piece_id)
        if uploads and uploads[0]["media_type"] == render.PDF:
            source, inner = uploads[0], page
        else:
            source, inner = (uploads[page - 1] if 1 <= page <= pages else None), 1
        if source is None or not 1 <= page <= pages:
            raise HTTPException(404, "There is no such page.")
        return cached(piece_id, "scan", page, width, lambda: render.scan_page_png(
            store.blob_path(source["sha"]), source["media_type"], inner, width))

    @app.post("/api/pieces/{piece_id}/print")
    def print_piece(piece_id: str, body: PrintAsked, device: auth.Device = Depends(require_device)):
        """The piece as Play shows it, as a PDF (`printing`)."""
        piece_row(device, piece_id)
        if body.paper not in printing.PAPERS or body.surface not in ("score", "scan") or not body.k > 0:
            raise HTTPException(422, "A piece is printed from its reading or its original, on white, warm or night paper.")
        try:
            marks = {int(page): svg for page, svg in body.marks.items()}
            under = {int(page): svg for page, svg in body.under.items()}
        except ValueError:
            raise HTTPException(422, "Markings are given by page number.") from None
        try:
            if body.surface == "scan":
                uploads = uploads_of(piece_id)
                if not uploads:
                    raise HTTPException(404, "This piece has no original.")
                paths = [store.blob_path(u["sha"]) for u in uploads]
                data = printing.scan_pdf(paths[0], uploads[0]["media_type"], paths, body.paper, marks, body.k,
                                         under)
            else:
                row = version_row(device, body.version or "")
                if row["piece_id"] != piece_id:
                    raise HTTPException(404, "There is no such version.")
                profile, _, query = body.print.partition("?")
                asked = {k: v for k, v in (one.split("=", 1) for one in query.split("&") if "=" in one)
                         if k in _PRINT_WORDS}
                try:
                    how = viewer_routes.Print.of(profile, **asked)
                except LookupError as exc:
                    raise HTTPException(404, str(exc)) from None
                except ValueError as exc:
                    raise HTTPException(422, str(exc)) from None
                count = app.state.view_of(row, how)["pages"]
                data = printing.score_pdf([app.state.view_page(row, how, n) for n in range(1, count + 1)],
                                          body.paper, marks, body.k, under)
        except printing.Unprintable as exc:
            raise HTTPException(422, str(exc)) from None
        return Response(data, media_type="application/pdf",
                        headers={"Content-Disposition": 'attachment; filename="score.pdf"'})

    # -------------------------------------------------------------- jobs

    def job_for(device: auth.Device, job_id: str) -> jobs.Job:
        job = jobs.get(store, job_id)
        if job is None:
            raise HTTPException(404, "There is no such job.")
        piece_row(device, job.piece_id)
        return job

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: str, device: auth.Device = Depends(require_device)):
        return job_for(device, job_id).as_dict()

    @app.get("/api/jobs/{job_id}/events")
    def job_events(job_id: str, device: auth.Device = Depends(require_device)):
        job_for(device, job_id)
        return StreamingResponse(
            job_stream(lambda: jobs.get(store, job_id).as_dict()),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    # ---------------------------------------------------------- versions

    def report_of(row) -> dict:
        return numbered(json.loads(store.blob_path(row["doubts_sha"]).read_text(encoding="utf-8")))

    def whose_pages(row, report: dict) -> dict:
        """Of a piece of several printed parts, each one's ids and its own
        pages of the original, [page, first bar, bars]: the app goes from a
        bar to its page by them.  Nothing for any other piece."""
        spans = [s for s in report.get("pages") or [] if isinstance(s, dict)]
        if not page_spans.apart(spans):
            return {}
        ids = page_spans.ids_of(ET.parse(store.blob_path(row["musicxml_sha"])))
        return {"printed": [
            {"parts": mine, "pages": [[s.get("page"), s.get("first_measure"), s.get("measures")]
                                      for s in spans if s.get("part") in mine]}
            for mine in page_spans.printed(spans, ids)]}

    def doubts_of(row) -> list[dict]:
        return list(report_of(row).get("doubts", []))

    def extra_file(version_id: str, name: str) -> str | None:
        with store.db(write=False) as db:
            found = db.execute("SELECT sha FROM version_files WHERE version_id = ? AND name = ?",
                               (version_id, name)).fetchone()
        return found["sha"] if found else None

    @app.get("/api/versions/{version_id}")
    def get_version(version_id: str, device: auth.Device = Depends(require_device)):
        row = version_row(device, version_id)
        with store.db(write=False) as db:
            reviews = {r["doubt_index"]: r["state"] for r in db.execute(
                "SELECT doubt_index, state FROM doubt_reviews WHERE version_id = ?",
                (version_id,))}
        report = report_of(row)
        kept = {name: extra_file(version_id, name) is not None
                for name in (SECOND_READING, OWN_SECOND_READING, PAGE_READINGS)}

        def take_of(doubt: dict) -> str | None:
            action = offered(doubt)
            return action if action and kept.get(OFFERS[action], True) else None

        # `take` names what the doubt offers that can be taken here; `can_take`
        # is the same as a yes or no, as the first interface read it.
        # `rank` is where the doubt stands in the order to read them in
        # (`sheeets.review.order`), worked out here and not read from the sidecar, so
        # a version from before there was one order is shown in it too.  The
        # list itself stays as the sidecar has it: `index` is what a review
        # and an offer are kept by.
        listed = report.get("doubts", [])
        rank = {i: at for at, i in enumerate(reading_order(listed))}
        # `at` is the bar to go to: a doubt about a whole page names none, and
        # the page it means is the scan's, not one of the pages the file is set on.
        opens = {span.get("page"): span.get("first_measure") for span in report.get("pages") or []
                 if isinstance(span, dict)}
        # `write`: the texts a doubt left out for want of a bar, which a
        # person can write at a bar they pick (`take` with `measure`).
        doubts = [{**d, "index": i, "at": d["measure"] if isinstance(d.get("measure"), int) else opens.get(d.get("page")), "state": shown_state(reviews.get(i, "open")),
                   "take": take_of(d), "can_take": take_of(d) is not None, "rank": rank[i],
                   "write": offers.writable(d)}
                  for i, d in enumerate(listed)]
        # The warnings and what was compared go out with the doubts: a reading
        # the second engine never checked must not look checked.
        return {"id": row["id"], "piece_id": row["piece_id"], "parent_id": row["parent_id"],
                "created": row["created"], "provenance": json.loads(row["provenance_json"]),
                "doubts": doubts, "warnings": list(report.get("warnings", [])),
                "readings": report.get("readings", {}),
                "front_matter": report.get("front_matter"),
                **whose_pages(row, report),
                "has_preview": bool(row["preview_sha"])}

    @app.get("/api/versions/{version_id}/score/{page}.svg")
    def score_page(version_id: str, page: int, device: auth.Device = Depends(require_device)):
        row = version_row(device, version_id)
        shas = drawings.pages(row)
        total = len(shas)
        if not 1 <= page <= total:
            raise HTTPException(404, "There is no such page.")
        data = store.blob_path(shas[page - 1]).read_bytes()
        return Response(data, media_type="image/svg+xml",
                        headers={"X-Pages": str(total),
                                 "Cache-Control": "private, no-cache"})

    files = {"score.musicxml": ("musicxml_sha", "application/vnd.recordare.musicxml+xml"),
             "doubts.json": ("doubts_sha", "application/json"),
             "preview.pdf": ("preview_sha", "application/pdf")}

    @app.get("/api/versions/{version_id}/files/{name}")
    def version_file(version_id: str, name: str, device: auth.Device = Depends(require_device)):
        row = version_row(device, version_id)
        if name not in files or not row[files[name][0]]:
            raise HTTPException(404, "There is no such file.")
        return FileResponse(store.blob_path(row[files[name][0]]), media_type=files[name][1],
                            filename=name)

    @app.put("/api/versions/{version_id}/doubts/{index}")
    def review(version_id: str, index: int, body: ReviewState,
               device: auth.Device = Depends(require_device)):
        row = version_row(device, version_id)
        # "checked" is what the first interface sent; it meant "looked at and
        # fine", which is "right".
        state = "right" if body.state == "checked" else body.state
        # "suggestion": the file is wrong and what the doubt offers is what
        # the page prints.  "unclear": the page itself does not settle it.
        # "corrected": the reading was wrong and the person has since
        # rewritten the bar as the page prints it.
        if state not in ("open", "right", "wrong", "suggestion", "unclear", "corrected"):
            raise HTTPException(422, "A doubt is open, right, wrong, suggestion, unclear or corrected.")
        if not 0 <= index < len(doubts_of(row)):
            raise HTTPException(404, "There is no such doubt.")
        where = events_routes.place_of(doubts_of(row)[index])
        with store.db() as db:
            events_routes.fill(db, row["piece_id"], store)
            found = db.execute("SELECT state FROM doubt_reviews WHERE version_id = ? AND "
                               "doubt_index = ?", (version_id, index)).fetchone()
            old = found["state"] if found else "open"
            if old == "checked":
                old = "right"
            db.execute("INSERT OR REPLACE INTO doubt_reviews VALUES (?,?,?,?,?)",
                       (version_id, index, state, device.id, time.time()))
            if old != state:
                words = events_routes.WORDS
                events_routes.record(db, row["piece_id"], device.id, "doubt", (
                    f"{where}: answered {words[state]}" if old == "open" else
                    f"{where}: answer changed from {words.get(old, old)} to {words[state]}"),
                    version_id)
        return {"index": index, "state": state}

    @app.post("/api/versions/{version_id}/doubts/{index}/take")
    def take(version_id: str, index: int, body: Taken | None = None, device: auth.Device = Depends(require_device)):
        """Take what this doubt offers (`OFFERS`): a new version.

        The second engine's reading of a bar, the rhythm the page's heads and
        beams spell, a bar the second engine read put in, a bar put in taken
        out again, or an empty bar written out as the bar before.  The person
        has looked at the bar beside the scan and chosen; the old version is
        kept as it was, and every decision made on it carries over.  Where a
        bar goes in or comes out, every doubt follows its bar.  A doubt about
        which instrument a text means is sent the one chosen (`instrument`, a
        key of `sheeets.instruments`).  Refused (409,
        nothing made) where the file is no longer as the doubt found it, and
        where `previous` is not the piece's current version: another device
        saved since (the edits route's body, `editing.moved_since`).
        """
        row = version_row(device, version_id)
        if body and body.previous:
            with store.db(write=False) as db:
                made = taken_already(db, row, index, body)
                if made is not None:
                    return made
                editing.moved_since(db, row["piece_id"], body.previous)
        report = report_of(row)
        doubts = [dict(d) for d in report.get("doubts", [])]
        if not 0 <= index < len(doubts):
            raise HTTPException(404, "There is no such doubt.")
        doubt = doubts[index]
        action = offers.chosen_offer(doubt, body.offer if body else None) or written_at(doubt, body)
        needs = OFFERS.get(action or "second-engine-bar")
        kept = extra_file(version_id, needs) if needs else None
        if needs in (SECOND_READING, OWN_SECOND_READING) and kept is None:
            whose = "second engine's" if needs == SECOND_READING else "first engine's other"
            raise HTTPException(409, f"This reading was not kept with the {whose} "
                                     "version, so there is nothing to take the bar from.")
        if action is None:
            raise HTTPException(409, "This doubt offers nothing that can be taken: it is not "
                                     "about one bar with a candidate, or it has been taken.")
        if needs == PAGE_READINGS and kept is None:
            raise HTTPException(409, "This reading was not kept with what the first engine "
                                     "saw on the original, so the bar's rhythm cannot be read "
                                     "from the original again.")
        if action == "instrument" and not (body and body.instrument):
            raise HTTPException(422, "Say which instrument it is.")
        tree = ET.parse(store.blob_path(row["musicxml_sha"]))
        pages = report.get("pages") if isinstance(report.get("pages"), list) else []
        try:
            # moved: (measure index, bars put in or, negative, taken out), or None
            said, moved = offers.apply(
                action, tree, doubts, index, pages,
                second=ET.parse(store.blob_path(kept))
                if needs in (SECOND_READING, OWN_SECOND_READING) else None,
                seen=json.loads(store.blob_path(kept).read_text(encoding="utf-8"))
                if needs == PAGE_READINGS else None, instrument=body.instrument if body else None,
                at=(body.part, body.measure, body.text) if action == offers.WRITE and body else None)
        except decisions.Refused as refused:
            raise HTTPException(409, str(refused)) from None
        chose, short = offers.SAID[action]
        doubts[index] = {**doubts[index], "resolved": f"you chose {chose}; {said}"}
        if action == offers.WRITE:
            # The doubt names the bar it was written at now; texts it named
            # that are still to place go on as a doubt of their own, at the end.
            doubts = offers.written(doubts, index, tree, body.part, body.measure, body.text)
        report = {**report, "doubts": doubts, "review_order": reading_order(doubts)}
        if moved:
            # The sidecar counts bars and says which are on which page.
            at, by = moved
            if isinstance(report.get("measures"), int):
                report["measures"] += by
            if pages and all(isinstance(span, dict) for span in pages):
                report["pages"] = dropped_bars.spans_after(pages, at, by, doubt.get("page"))
        music = ET.tostring(tree.getroot(), encoding="UTF-8", xml_declaration=True)
        made = json.loads(row["provenance_json"])
        made["decision"] = f"doubt {index}: {short}"
        fresh = store.new_id()
        line = taken_line(doubt, action, body)
        with store.db() as db:
            if body and body.previous:
                editing.moved_since(db, row["piece_id"], body.previous)   # again, in the write itself
            events_routes.fill(db, row["piece_id"], store)
            db.execute("INSERT INTO versions VALUES (?,?,?,?,?,?,?,?)", (
                fresh, row["piece_id"], version_id, time.time(), json.dumps(made),
                store.put_blob(music), store.put_blob(json.dumps(report).encode()), None))
            db.execute("INSERT INTO version_files SELECT ?, name, sha FROM version_files "
                       "WHERE version_id = ? AND name != ?", (fresh, version_id, editing.EDITS))
            db.execute("INSERT INTO doubt_reviews SELECT ?, doubt_index, state, device_id, at "
                       "FROM doubt_reviews WHERE version_id = ?", (fresh, version_id))
            db.execute("INSERT OR REPLACE INTO doubt_reviews VALUES (?,?,?,?,?)",
                       (fresh, index, "taken", device.id, time.time()))
            db.execute("UPDATE pieces SET current_version_id = ? WHERE id = ?",
                       (fresh, row["piece_id"]))
            details.sync(db, row["piece_id"], music)    # a bar in or out moves a movement
            events_routes.record(db, row["piece_id"], device.id, "doubt", line, fresh)
        drawings.ahead(fresh)
        return {"version": fresh, "said": said}

    def written_at(doubt: dict, body: Taken | None) -> str | None:
        """A text the doubt left out for want of a bar, asked to be written
        at a bar the person picked: the offer to write it."""
        return offers.WRITE if body and body.measure is not None and offers.writable(doubt) else None

    def taken_line(doubt: dict, action: str, body: Taken | None) -> str:
        """The history's line for a doubt's offer taken."""
        where = events_routes.place_of(doubt)
        if action == offers.WRITE:
            text = offers.chosen_text(doubt, body.text if body else None)
            return f"{where}: wrote \u201c{text}\u201d at the bar chosen"
        if action == "instrument":
            chosen = instruments.BY_KEY.get(body.instrument if body else None)
            return (f"{where}: chose the instrument "
                    f"{chosen.name if chosen else (body.instrument if body else None)}")
        return f"{where}: took {offers.SAID[action][1]}"

    def taken_already(db, row, index: int, body: Taken) -> dict | None:
        """The answer this take was given before, where the current version is
        the one it made: its answer was lost and the app sent it again.  It was
        refused as another device's save.  The version a take made has the
        version taken on as its parent, says the doubt in its decision, and
        has the take's line in the history."""
        now = db.execute("SELECT current_version_id FROM pieces WHERE id = ?",
                         (row["piece_id"],)).fetchone()[0]
        if now == body.previous:
            return None
        found = db.execute("SELECT parent_id, provenance_json, doubts_sha FROM versions "
                           "WHERE id = ?", (now,)).fetchone()
        if found is None or found["parent_id"] != row["id"]:
            return None
        doubts = report_of(row).get("doubts", [])
        if not 0 <= index < len(doubts):
            return None
        action = offers.chosen_offer(dict(doubts[index]), body.offer) or written_at(dict(doubts[index]), body)
        if action is None or (action == "instrument" and not body.instrument):
            return None
        if json.loads(found["provenance_json"]).get("decision") !=                 f"doubt {index}: {offers.SAID[action][1]}":
            return None
        if db.execute("SELECT 1 FROM piece_events WHERE version_id = ? AND kind = 'doubt' "
                      "AND line = ?", (now, taken_line(doubts[index], action, body))
                      ).fetchone() is None:
            return None
        made = json.loads(store.blob_path(found["doubts_sha"]).read_text(encoding="utf-8"))
        resolved = (made.get("doubts", [])[index:index + 1] or [{}])[0].get("resolved", "")
        return {"version": now, "said": resolved.split("; ", 1)[1] if "; " in resolved else ""}

    # ---------------------------------------------- what a doubt chooses between

    # The last few versions asked about, opened: the file, the second engine's,
    # what the first engine saw, and how the two readings' bars line up.  A
    # person goes through a version's doubts one after another, and opening
    # these and lining a long piece up takes two seconds each time.  Nothing
    # that uses them changes them (`choices.choices` works on copies).
    open_versions: OrderedDict[str, tuple] = OrderedDict()
    open_lock = threading.Lock()

    def opened(row) -> tuple:
        with open_lock:
            found = open_versions.get(row["id"])
            if found is not None:
                open_versions.move_to_end(row["id"])
                return found

        def kept(name: str):
            sha = extra_file(row["id"], name)
            return store.blob_path(sha) if sha else None

        seen = kept(PAGE_READINGS)
        tree = ET.parse(store.blob_path(row["musicxml_sha"]))

        def lined(name: str) -> tuple:
            path = kept(name)
            other = ET.parse(path) if path else None
            try:
                return other, decisions.pairing(tree, other) if other is not None else None
            except Exception:
                return other, None

        second, paired = lined(SECOND_READING)
        found = (tree, second,
                 json.loads(seen.read_text(encoding="utf-8")) if seen else None, paired,
                 *lined(OWN_SECOND_READING))
        with open_lock:
            open_versions[row["id"]] = found
            while len(open_versions) > 2:
                open_versions.popitem(last=False)
        return found

    def page_source(piece_id: str, page: int):
        """The upload holding a scan page, and the page's number inside it."""
        uploads = uploads_of(piece_id)
        if uploads and uploads[0]["media_type"] == render.PDF:
            return uploads[0], page
        return (uploads[page - 1] if 1 <= page <= len(uploads) else None), 1

    def boxes_of(row) -> dict:
        """{part id: {measure index: [page, left, top, right, bottom]}}: where
        each bar of this version is on its scan page, as fractions of the
        page.  Empty where the first engine's view of the pages was not kept,
        and a page whose boxes cannot be pixels of the scan has none."""
        return json.loads(boxes_kept(row))

    def boxes_kept(row) -> bytes:
        """`boxes_of` as the JSON it is kept as.  It depends on the version's
        files and the scan, not on how pages are drawn, so its key does not
        carry `render.LAYOUT` (`choices.BOXES`)."""
        def make() -> bytes:
            if extra_file(row["id"], PAGE_READINGS) is None:
                return b"{}"
            report = report_of(row)
            pages = report.get("pages") if isinstance(report.get("pages"), list) else []
            try:
                tree, _second, seen, *_lined = opened(row)
                found = choices.bar_boxes(tree, pages, seen or {})
            except Exception:
                found = {}
            by_page: dict[int, list] = {}
            for box in found.values():
                by_page.setdefault(box[0], []).append(box[1:])
            sizes = {}
            for page, boxes in by_page.items():
                source, inner = page_source(row["piece_id"], page)
                try:
                    size = render.scan_page_size(store.blob_path(source["sha"]),
                                                 source["media_type"], inner)
                except Exception:
                    continue
                if choices.fits(boxes, size):
                    sizes[page] = size
            out: dict[str, dict[str, list]] = {}
            for (part, measure), box in found.items():
                placed = choices.on_page(box[1:], sizes[box[0]]) if box[0] in sizes else None
                if placed:
                    out.setdefault(part, {})[str(measure)] = [box[0], *placed]
            return json.dumps(out, separators=(",", ":")).encode()

        return cached(row["id"], f"boxes{choices.BOXES}", 0, 0, make)

    def scan_of(doubt: dict, boxes: dict, wide: bool) -> dict | None:
        """Where a doubt's bar is on the scan: {"page", "box"}; the box is
        None where only the page is known.  `wide`: with the bars either side
        on the same line, for a bar that is missing or was put in."""
        measure = doubt.get("measure")
        found = None
        if measure is not None:
            held = [boxes[doubt["part"]]] if doubt.get("part") in boxes else list(boxes.values())
            for near in ((int(measure) - 1, int(measure), int(measure) + 1) if wide
                         else (int(measure),)):
                for bars in held:
                    box = bars.get(str(near))
                    if box is None:
                        continue
                    if found is None and near != int(measure) and str(int(measure)) in bars:
                        continue    # the bar itself decides the page and the line
                    if found is None:
                        found = list(box)
                    elif box[0] == found[0] and box[2] < found[4] and found[2] < box[4]:
                        found = [found[0], min(found[1], box[1]), min(found[2], box[2]),
                                 max(found[3], box[3]), max(found[4], box[4])]
        if found is not None:
            return {"page": found[0], "box": found[1:]}
        return {"page": doubt["page"], "box": None} if doubt.get("page") else None

    @app.get("/api/versions/{version_id}/bars")
    def bars_on_scan(version_id: str, device: auth.Device = Depends(require_device)):
        """Where every bar is on the scan (`boxes_of`), for showing the bar a
        person has chosen in the reading on the page it was read from.
        Sent as kept, not parsed and written out again."""
        return Response(boxes_kept(version_row(device, version_id)), media_type="application/json")

    @app.get("/api/versions/{version_id}/doubts/{index}/choices")
    def doubt_choices(version_id: str, index: int,
                      device: auth.Device = Depends(require_device)):
        """What this doubt lets a person choose between, each drawn as music,
        and where its bar is on the scan.

        `places` is what the doubt is about, on the page and as both readings
        have it (`evidence.py`), for every doubt but one about the whole piece;
        where there are `choices` they show the readings and it is the page only.

        `choices` is empty for a doubt with no alternative that can be drawn;
        otherwise the first is the bar as the file has it and the others are
        the bar as each offer would leave it (`choices.py`), the notes that
        differ carrying the class `differs`.  Choosing one with `take` true is
        `POST .../doubts/{doubt}/take`; any other is `PUT .../doubts/{index}`
        with its `answer`.  Nothing here changes anything.
        """
        row = version_row(device, version_id)
        report = report_of(row)
        listed = report.get("doubts", [])
        if not 0 <= index < len(listed):
            raise HTTPException(404, "There is no such doubt.")

        doubt = listed[index]
        wide = doubt.get("kind") in ("missing-bars", dropped_bars.KIND)

        def said(found: list, places: list) -> bytes:
            scan = scan_of(doubt, boxes_of(row), wide)
            if places and (scan is None or scan["box"] is None):
                scan = {"page": places[0]["page"],
                        "box": places[0]["box"] if places[0]["box"] != evidence.WHOLE else None}
            return json.dumps({"index": index, "choices": found, "scan": scan,
                               "places": places}).encode()

        def size_of(page: int):
            source, inner = page_source(row["piece_id"], page)
            try:
                return render.scan_page_size(store.blob_path(source["sha"]),
                                             source["media_type"], inner)
            except Exception:
                return None

        def make() -> bytes:
            tree, second, seen, paired, own, own_paired = opened(row)
            found = choices.choices(tree, report, index, second=second, seen=seen,
                                    paired=paired, own=own, own_paired=own_paired)
            try:
                places = evidence.Evidence(tree, report, boxes_of(row), size_of,
                                           own, own_paired).places(doubt)
            except Exception as exc:       # the choices are worth having without it
                print(f"evidence: doubt {index} of version {version_id} could not be shown "
                      f"({type(exc).__name__}: {exc})", file=sys.stderr)
                places = []
            return said(found, places)

        try:
            data = cached(version_id, f"choices{choices.DRAWN}", index, 0, make)
        except Exception as exc:
            # The doubt is still answered right or wrong; the failure is said
            # in the log and not kept, so a repaired server draws it.
            print(f"choices: doubt {index} of version {version_id} could not be drawn "
                  f"({type(exc).__name__}: {exc})", file=sys.stderr)
            data = said([], [])
        return Response(data, media_type="application/json")

    # ------------------------------------------------------------ worker

    @app.post("/api/worker/claim")
    def claim(modes: str = "full", worker: auth.Device = Depends(require_worker)):
        """`modes`: what this worker can read (`jobs.MODES`, comma-separated).
        A worker that does not say is given only full readings."""
        job = jobs.claim(store, worker.id, account_id=worker.account_id,
                         modes=tuple(m.strip() for m in modes.split(",")))
        if job is None:
            return Response(status_code=204)
        with store.db(write=False) as db:
            piece = db.execute("SELECT * FROM pieces WHERE id = ?", (job.piece_id,)).fetchone()
        # `named`: a person chose the title, so it goes into the file as it is;
        # otherwise the title is the upload's file name and stays out of it.
        return {"job": job.as_dict(), "piece": {"id": piece["id"], "title": piece["title"],
                                                "named": details.named(piece)},
                "uploads": [{"position": u["position"], "filename": u["filename"],
                             "media_type": u["media_type"],
                             "url": f"/api/worker/uploads/{u['sha']}"}
                            for u in uploads_of(job.piece_id)]}

    @app.get("/api/worker/uploads/{sha}")
    def worker_upload(sha: str, worker: auth.Device = Depends(require_worker)):
        with store.db(write=False) as db:
            known = db.execute(
                "SELECT u.media_type FROM uploads u JOIN pieces p ON p.id = u.piece_id "
                "WHERE u.sha = ? AND p.account_id = ? LIMIT 1",
                (sha, worker.account_id)).fetchone()
        if known is None:
            raise HTTPException(404, "There is no such upload.")
        return FileResponse(store.blob_path(sha), media_type=known["media_type"])

    def held(call):
        try:
            return call()
        except jobs.LostLease:
            raise HTTPException(409, "This job is no longer yours.") from None

    @app.post("/api/worker/jobs/{job_id}/progress")
    def progress(job_id: str, event: ProgressEvent, worker: auth.Device = Depends(require_worker)):
        held(lambda: jobs.report(store, job_id, worker.id, event))
        return {"ok": True}

    @app.post("/api/worker/card")
    def worker_card(body: CardSaid, worker: auth.Device = Depends(require_worker)):
        jobs.set_card(store, worker.id, body.missing)
        return {"ok": True}

    @app.post("/api/worker/jobs/{job_id}/release")
    def release(job_id: str, worker: auth.Device = Depends(require_worker)):
        held(lambda: jobs.release(store, job_id, worker.id))
        return {"ok": True}

    @app.post("/api/worker/jobs/{job_id}/failure")
    def failure(job_id: str, body: Failure, worker: auth.Device = Depends(require_worker)):
        held(lambda: jobs.fail(store, job_id, worker.id, body.error))
        return {"ok": True}

    @app.post("/api/worker/jobs/{job_id}/result")
    async def result(job_id: str, musicxml: UploadFile, doubts: UploadFile,
                     provenance: UploadFile, preview: UploadFile | None = None,
                     second: UploadFile | None = None, again: UploadFile | None = None,
                     page_readings: UploadFile | None = None,
                     worker: auth.Device = Depends(require_worker)):
        # Every part is read before anything touches the database: a write
        # transaction held across an await blocked every other request.
        music = await musicxml.read()
        report = await doubts.read()
        made = await provenance.read()
        drawn = await preview.read() if preview else None
        checked = await second.read() if second else None
        twice = await again.read() if again else None
        seen = await page_readings.read() if page_readings else None
        return await run_in_threadpool(store_result, job_id, worker, music, report, made, drawn,
                                       checked, seen, twice)

    def store_result(job_id: str, worker: auth.Device, music: bytes, report: bytes,
                     made: bytes, drawn: bytes | None, checked: bytes | None = None,
                     seen: bytes | None = None, twice: bytes | None = None) -> dict:
        job = jobs.get(store, job_id)
        if job is None or job.state != "running" or job.worker_id != worker.id:
            raise HTTPException(409, "This job is no longer yours.")
        try:
            json.loads(report)
            facts = json.loads(made)
            if seen and not isinstance(json.loads(seen), dict):
                raise ValueError
        except ValueError:
            raise HTTPException(422, "The doubts, the provenance and the pages' readings "
                                     "must be JSON.") from None
        facts["worker"] = worker.label
        version = store.new_id()
        with store.db() as db:
            events_routes.fill(db, job.piece_id, store)
            piece = db.execute("SELECT * FROM pieces WHERE id = ?", (job.piece_id,)).fetchone()
            try:    # what a person set stays, also in the new reading's file
                music, report = details.keep_persons(piece, music, report)
            except Exception:   # a reading is never lost to its title
                pass
            db.execute("INSERT INTO versions VALUES (?,?,?,?,?,?,?,?)", (
                version, job.piece_id, piece["current_version_id"], time.time(),
                json.dumps(facts), store.put_blob(music), store.put_blob(report),
                store.put_blob(drawn) if drawn else None))
            if checked:
                db.execute("INSERT INTO version_files VALUES (?,?,?)",
                           (version, SECOND_READING, store.put_blob(checked)))
            if twice:
                db.execute("INSERT INTO version_files VALUES (?,?,?)",
                           (version, OWN_SECOND_READING, store.put_blob(twice)))
            if seen:
                db.execute("INSERT INTO version_files VALUES (?,?,?)",
                           (version, PAGE_READINGS, store.put_blob(seen)))
            # A reading is asked for, first or again, so it is what is shown;
            # the version it replaces is kept as its parent.
            db.execute("UPDATE pieces SET current_version_id = ? WHERE id = ?",
                       (version, job.piece_id))
            try:
                details.sync(db, job.piece_id, music, json.loads(report))
            except Exception:
                pass
            events_routes.record(db, job.piece_id, None, "reading",
                                 f"Read by {facts.get('engines') or 'the engines'}", version)
        held(lambda: jobs.finish(store, job_id, worker.id, version))
        drawings.ahead(version)
        return {"id": version}

    @app.post("/api/worker/jobs/{job_id}/front")
    def front_result(job_id: str, body: FrontRead, worker: auth.Device = Depends(require_worker)):
        """A titles-only reading's answer.  No version is made (there is no
        music): the piece's details are filled where nobody set them, and
        what the page says is kept as read, to be offered (`details.front`)."""
        job = jobs.get(store, job_id)
        if job is None or job.state != "running" or job.worker_id != worker.id:
            raise HTTPException(409, "This job is no longer yours.")
        with store.db() as db:
            events_routes.fill(db, job.piece_id, store)
            details.front(db, job.piece_id, body.fields, body.offered, body.movements)
            found = [details.SAID.get(k, k) for k in details.SAID
                     if body.fields.get(k) or body.offered.get(k)]
            events_routes.record(db, job.piece_id, None, "reading", (
                "Titles read from the original" + (f": {', '.join(found)}" if found
                                                    else "; none were found")))
        held(lambda: jobs.finish(store, job_id, worker.id, None))
        return {"ok": True}

    def scans_ready(row) -> None:
        for page in range(1, scan_count(row["piece_id"]) + 1):
            scan_png(row["piece_id"], page, SCAN_WIDTH)

    drawings.also += [boxes_of, scans_ready]
    editing.install(app, store, settings, require_device, drawings)
    feedback_routes.install(app, store, require_device)
    events_routes.install(app, store, require_device)
    viewer_routes.install(app, store, require_device)
    measuring.install(app, store, require_device)
    sounds.install(app, store, require_device)
    builtin_sounds.install(app, store, require_device)
    drawings.also.append(app.state.view_ready)
    split.install(app, store, require_device, drawings)
    importer.install(app, store, settings, require_device, job_stream).resume()

    # ------------------------------------------------- test downloads
    # Test builds for the owner's tablet, put in `<data>/downloads` by hand
    # (temporary, 2026-12-05: an APK is too large to hand over otherwise).
    # Only a file directly in that folder is served, and only an APK.

    downloads = settings.data / "downloads"

    @app.get("/downloads", include_in_schema=False)
    def download_list():
        found = sorted((f for f in downloads.glob("*.apk") if f.is_file()),
                       key=lambda f: f.stat().st_mtime, reverse=True) if downloads.is_dir() else []
        rows = "".join(f'<li><a href="/downloads/{html.escape(f.name)}">{html.escape(f.name)}</a> '
                       f'({f.stat().st_size / 2**20:.0f} MB)</li>' for f in found)
        return HTMLResponse('<!doctype html><meta name="viewport" content="width=device-width">'
                            '<title>Sheeets test builds</title><h1>Sheeets test builds</h1>'
                            + (f"<ul>{rows}</ul>" if rows else "<p>None at the moment.</p>"))

    @app.get("/downloads/{name}", include_in_schema=False)
    def download_one(name: str):
        target = downloads / name
        if "/" in name or "\\" in name or not name.endswith(".apk") or not target.is_file():
            raise HTTPException(404, "There is no such test build.")
        return FileResponse(target, media_type="application/vnd.android.package-archive", filename=name,
                            headers={"Cache-Control": "no-cache"})

    # --------------------------------------------------------- web UI

    @app.get("/{path:path}", include_in_schema=False)
    def web(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "There is no such route.")
        if not (WEB / "index.html").exists():
            return HTMLResponse("<p>The Sheeets web interface has not been built. "
                                "Run <code>npm run build</code> in <code>app/</code>.</p>")
        target = (WEB / path).resolve()
        if path and target.is_file() and WEB.resolve() in target.parents:
            # The built files have their content in their names; the page that
            # names them has not, and a browser told nothing about it went on
            # with the interface it had after a deploy.
            keep = ("public, max-age=31536000, immutable" if target.parent.name in ("assets", "sounds")
                    or target.parent.name.startswith("pyodide-")
                    else "no-cache")
            return FileResponse(target, headers={"Cache-Control": keep})
        return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})

    return app
