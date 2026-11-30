"""The HTTP API: the one contract every client uses.

The browser UI, the desktop app and the Android app all go through these
routes and nothing else; FastAPI publishes them at `/api/openapi.json`.
Workers have their own routes under `/api/worker/` and their own kind of
token, so a stolen worker token cannot read the library and a device token
cannot pretend to have read a page.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import os
import re
import secrets
import time
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree as ET

from fastapi import Depends, FastAPI, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse
from pydantic import BaseModel

from .. import __version__, decisions, dropped_bars, repeat_signs
from ..review import order as reading_order
from . import auth, details, editing, jobs, render
from . import feedback as feedback_routes
from . import viewer as viewer_routes
from .config import Settings
from .progress import ProgressEvent
from .store import Store

WEB = Path(__file__).parent / "web"

# The second engine's reading, kept beside a version so that a person can take
# its version of a bar the engines read differently.
SECOND_READING = "second.musicxml"
# What the first engine saw on each page (its reading, with the boxes of what
# it detected), kept so that a bar's rhythm can be read from it again when a
# person takes that offer: {"<page>": reading}, as `rhythm.load` returns them.
PAGE_READINGS = "page-readings.json"


def shown_state(stored: str) -> str:
    """What a stored review state means now: "checked" is the first
    interface's word for "right"."""
    return "right" if stored == "checked" else stored


def takeable(doubt: dict) -> bool:
    """A doubt about one bar the two engines read differently, where the
    second engine has a version of it: that version is its suggestion, and a
    doubt with none ("the reading at audiveris has no bar here at all") has
    nothing to take."""
    return (doubt.get("kind") == "engines-differ" and doubt.get("measure") is not None
            and bool(doubt.get("part")) and bool(doubt.get("suggestions"))
            and not doubt.get("resolved"))   # settled by the ingest, or taken already


# What a person can take, and the file kept beside the version that it needs.
OFFERS = {"second-engine-bar": SECOND_READING, "rhythm-as-printed": PAGE_READINGS,
          "take-bar-out": None, "put-bar-in": SECOND_READING, "repeat-previous-bar": None}
_REPEAT = re.compile(r"^repeat the previous bar \(bar (\S+)\)")


def offered(doubt: dict) -> str | None:
    """Which of `OFFERS` a doubt's candidate is, from the doubt alone; None
    where it has nothing a person can take, or it has been taken."""
    if takeable(doubt):
        return "second-engine-bar"
    if doubt.get("measure") is None or not doubt.get("part"):
        return None
    if dropped_bars.still_put_in(doubt):
        return "take-bar-out"
    if doubt.get("resolved"):
        return None
    if doubt.get("kind") == "rhythm-as-printed" and doubt.get("suggestions"):
        return "rhythm-as-printed"
    if dropped_bars.offer(doubt):
        return "put-bar-in"
    if doubt.get("kind") == repeat_signs.UNREAD and _repeated(doubt):
        return "repeat-previous-bar"
    return None


def _repeated(doubt: dict) -> str | None:
    """The number of the bar an unread sign's doubt offers to repeat."""
    found = next((m for m in map(_REPEAT.match, doubt.get("suggestions") or []) if m), None)
    return found.group(1) if found else None


class Setup(BaseModel):
    name: str
    password: str
    label: str = "First device"
    code: str = ""


class SignIn(BaseModel):
    name: str
    password: str
    label: str = "Unnamed device"


class ReviewState(BaseModel):
    state: str


class Failure(BaseModel):
    error: str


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
    app = FastAPI(title="Sheeets", version=__version__, openapi_url="/api/openapi.json",
                  docs_url="/api/docs", redoc_url=None)
    app.state.store = store
    app.state.limiter = auth.RateLimiter()
    # Until the account exists, setup needs this code, which `serve` prints to
    # its log: otherwise whoever reached a new server first would own it.
    app.state.setup_code = secrets.token_hex(4)

    # ------------------------------------------------------------ helpers

    def piece_row(device: auth.Device, piece_id: str):
        with store.db() as db:
            row = db.execute("SELECT * FROM pieces WHERE id = ? AND account_id = ?",
                             (piece_id, device.account_id)).fetchone()
        if row is None:
            raise HTTPException(404, "There is no such piece.")
        return row

    def version_row(device: auth.Device, version_id: str):
        with store.db() as db:
            row = db.execute(
                "SELECT v.* FROM versions v JOIN pieces p ON p.id = v.piece_id "
                "WHERE v.id = ? AND p.account_id = ?", (version_id, device.account_id)).fetchone()
        if row is None:
            raise HTTPException(404, "There is no such version.")
        return row

    def uploads_of(piece_id: str):
        with store.db() as db:
            return db.execute("SELECT * FROM uploads WHERE piece_id = ? ORDER BY position",
                              (piece_id,)).fetchall()

    def describe_piece(row) -> dict:
        job = jobs.latest_for(store, row["id"])
        with store.db() as db:
            versions = db.execute("SELECT id, created, parent_id FROM versions WHERE piece_id = ? "
                                  "ORDER BY created", (row["id"],)).fetchall()
        return {
            "id": row["id"], "title": row["title"], "created": row["created"],
            "current_version_id": row["current_version_id"],
            **details.of_row(row),
            "uploads": [{"position": u["position"], "filename": u["filename"],
                         "media_type": u["media_type"]} for u in uploads_of(row["id"])],
            "versions": [dict(v) for v in versions],
            "job": job.as_dict() if job else None,
        }

    def cached(version_id: str, kind: str, page: int, width: int, make) -> bytes:
        with store.db() as db:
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
                "queued": counts.get("queued", 0), "running": counts.get("running", 0)}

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
        # Opening PDFs, hashing and writing are slow; off the event loop, so
        # one upload does not stall every other request.
        return await run_in_threadpool(store_piece, device, arrived, title)

    def store_piece(device: auth.Device, arrived: list[tuple[str, bytes]], title: str) -> dict:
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
        piece = store.new_id()
        now = time.time()
        with store.db() as db:
            db.execute("INSERT INTO pieces (id, account_id, title, created) VALUES (?,?,?,?)",
                       (piece, device.account_id, title, now))
            if chosen:
                details.mark_edited(db, piece, ["title"])
            for position, (name, data, kind) in enumerate(received):
                db.execute("INSERT INTO uploads VALUES (?,?,?,?,?)",
                           (piece, position, store.put_blob(data), name, kind))
        job = jobs.enqueue(store, piece, now=now)
        return {"piece": describe_piece(piece_row(device, piece)),
                "job": jobs.get(store, job).as_dict()}

    @app.get("/api/pieces")
    def list_pieces(device: auth.Device = Depends(require_device)):
        with store.db() as db:
            rows = db.execute("SELECT * FROM pieces WHERE account_id = ? ORDER BY created DESC",
                              (device.account_id,)).fetchall()
        return [describe_piece(row) for row in rows]

    def scan_count(piece_id: str) -> int:
        uploads = uploads_of(piece_id)
        if uploads and uploads[0]["media_type"] == render.PDF:
            return render.scan_pages(store.blob_path(uploads[0]["sha"]), render.PDF)
        return len(uploads)

    @app.get("/api/pieces/{piece_id}")
    def get_piece(piece_id: str, device: auth.Device = Depends(require_device)):
        return {**describe_piece(piece_row(device, piece_id)), "scan_pages": scan_count(piece_id)}

    @app.post("/api/pieces/{piece_id}/rescan")
    def rescan(piece_id: str, device: auth.Device = Depends(require_device)):
        """Read the piece again, with the engines the workers have now.

        The readings made before are kept as versions; the new one becomes
        current when it arrives.  A piece already waiting or being read is not
        queued twice.
        """
        piece_row(device, piece_id)
        latest = jobs.latest_for(store, piece_id)
        if latest is not None and latest.state in ("queued", "running"):
            raise HTTPException(409, "This piece is already waiting to be read, or being read.")
        job = jobs.enqueue(store, piece_id)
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
            db.execute("UPDATE pieces SET current_version_id = NULL WHERE id = ?", (piece_id,))
            for table in ("versions", "uploads", "jobs"):
                db.execute(f"DELETE FROM {table} WHERE piece_id = ?", (piece_id,))
            db.execute("DELETE FROM pieces WHERE id = ?", (piece_id,))
            # Under the same write lock as every insert that names a blob, so a
            # file cannot be taken from under an upload arriving now.
            store.forget_unused(db, shas)

    @app.get("/api/pieces/{piece_id}/scan/{page}.png")
    def scan_page(piece_id: str, page: int, width: int = 1600,
                  device: auth.Device = Depends(require_device)):
        piece_row(device, piece_id)
        width = max(200, min(width, 3000))
        uploads = uploads_of(piece_id)
        pages = scan_count(piece_id)
        if uploads and uploads[0]["media_type"] == render.PDF:
            source, inner = uploads[0], page
        else:
            source, inner = (uploads[page - 1] if 1 <= page <= pages else None), 1
        if source is None or not 1 <= page <= pages:
            raise HTTPException(404, "There is no such page.")
        data = cached(piece_id, "scan", page, width, lambda: render.scan_page_png(
            store.blob_path(source["sha"]), source["media_type"], inner, width))
        return Response(data, media_type="image/png",
                        headers={"Cache-Control": "private, max-age=31536000, immutable"})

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
        return json.loads(store.blob_path(row["doubts_sha"]).read_text(encoding="utf-8"))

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
        with store.db() as db:
            reviews = {r["doubt_index"]: r["state"] for r in db.execute(
                "SELECT doubt_index, state FROM doubt_reviews WHERE version_id = ?",
                (version_id,))}
        report = report_of(row)
        kept = {name: extra_file(version_id, name) is not None
                for name in (SECOND_READING, PAGE_READINGS)}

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
        doubts = [{**d, "index": i, "state": shown_state(reviews.get(i, "open")),
                   "take": take_of(d), "can_take": take_of(d) is not None, "rank": rank[i]}
                  for i, d in enumerate(listed)]
        # The warnings and what was compared go out with the doubts: a reading
        # the second engine never checked must not look checked.
        return {"id": row["id"], "piece_id": row["piece_id"], "parent_id": row["parent_id"],
                "created": row["created"], "provenance": json.loads(row["provenance_json"]),
                "doubts": doubts, "warnings": list(report.get("warnings", [])),
                "readings": report.get("readings", {}),
                "front_matter": report.get("front_matter"),
                "has_preview": bool(row["preview_sha"])}

    @app.get("/api/versions/{version_id}/score/{page}.svg")
    def score_page(version_id: str, page: int, device: auth.Device = Depends(require_device)):
        row = version_row(device, version_id)
        svg_kind = f"svg{render.LAYOUT}"

        def draw_all() -> list[str]:
            return render.score_pages_svg(store.blob_path(row["musicxml_sha"]))

        # Verovio lays the whole score out at once, so every page is cached
        # from the one layout; the count is kept as page 0.
        with store.db() as db:
            count = db.execute("SELECT sha FROM renders WHERE version_id = ? AND kind = ? "
                               "AND page = 0", (version_id, svg_kind)).fetchone()
        if count is None:
            pages = draw_all()
            for number, svg in enumerate(pages, start=1):
                cached(version_id, svg_kind, number, 0, lambda svg=svg: svg.encode())
            cached(version_id, svg_kind, 0, 0, lambda: str(len(pages)).encode())
        total = int(cached(version_id, svg_kind, 0, 0, lambda: b"0"))
        if not 1 <= page <= total:
            raise HTTPException(404, "There is no such page.")
        data = cached(version_id, svg_kind, page, 0, lambda: draw_all()[page - 1].encode())
        return Response(data, media_type="image/svg+xml",
                        headers={"X-Pages": str(total),
                                 "Cache-Control": "private, max-age=31536000, immutable"})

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
        if state not in ("open", "right", "wrong", "suggestion", "unclear"):
            raise HTTPException(422, "A doubt is open, right, wrong, suggestion or unclear.")
        if not 0 <= index < len(doubts_of(row)):
            raise HTTPException(404, "There is no such doubt.")
        with store.db() as db:
            db.execute("INSERT OR REPLACE INTO doubt_reviews VALUES (?,?,?,?,?)",
                       (version_id, index, state, device.id, time.time()))
        return {"index": index, "state": state}

    @app.post("/api/versions/{version_id}/doubts/{index}/take")
    def take(version_id: str, index: int, device: auth.Device = Depends(require_device)):
        """Take what this doubt offers (`OFFERS`): a new version.

        The second engine's reading of a bar, the rhythm the page's heads and
        beams spell, a bar the second engine read put in, a bar put in taken
        out again, or an empty bar written out as the bar before.  The person
        has looked at the bar beside the scan and chosen; the old version is
        kept as it was, and every decision made on it carries over.  Where a
        bar goes in or comes out, every doubt follows its bar.  Refused (409,
        nothing made) where the file is no longer as the doubt found it.
        """
        row = version_row(device, version_id)
        report = report_of(row)
        doubts = [dict(d) for d in report.get("doubts", [])]
        if not 0 <= index < len(doubts):
            raise HTTPException(404, "There is no such doubt.")
        doubt = doubts[index]
        action = offered(doubt)
        needs = OFFERS.get(action or "second-engine-bar")
        kept = extra_file(version_id, needs) if needs else None
        if needs == SECOND_READING and kept is None:
            raise HTTPException(409, "This reading was not kept with the second engine's "
                                     "version, so there is nothing to take the bar from.")
        if action is None:
            raise HTTPException(409, "This doubt offers nothing that can be taken: it is not "
                                     "about one bar with a candidate, or it has been taken.")
        if needs == PAGE_READINGS and kept is None:
            raise HTTPException(409, "This reading was not kept with what the first engine "
                                     "saw on the page, so the bar's rhythm cannot be read "
                                     "from the page again.")
        tree = ET.parse(store.blob_path(row["musicxml_sha"]))
        part, measure = doubt["part"], int(doubt["measure"])
        pages = report.get("pages") if isinstance(report.get("pages"), list) else []
        moved = None    # (measure index, bars put in or, negative, taken out)
        try:
            if action == "second-engine-bar":
                decisions.bar_of(tree, part, measure, doubt.get("number"))
                said = decisions.take_bar(tree, ET.parse(store.blob_path(kept)), part, measure)
                chose, short = "the second engine's reading", "the second engine's bar"
            elif action == "rhythm-as-printed":
                from .. import rhythm

                decisions.bar_of(tree, part, measure, doubt.get("number"))
                seen = json.loads(store.blob_path(kept).read_text(encoding="utf-8"))
                said = rhythm.take(
                    tree, [SimpleNamespace(**span) for span in pages],
                    {int(page): reading for page, reading in seen.items()},
                    part, measure, doubt.get("staff"))
                chose, short = "the rhythm the page spells", "the rhythm as printed"
            elif action == "take-bar-out":
                said, *moved = dropped_bars.take_out(tree, doubts, index)
                chose, short = "to take this bar out again", "a bar taken out again"
            elif action == "put-bar-in":
                said, *moved = dropped_bars.put_in_chosen(
                    tree, ET.parse(store.blob_path(kept)), doubts, index)
                chose, short = "to put in the bar the second engine read", "a bar put in"
            else:
                decisions.bar_of(tree, part, measure, doubt.get("number"))
                said = repeat_signs.repeat_previous(tree, part, measure, _repeated(doubt))
                chose, short = "to repeat the bar before", "the bar before again"
        except decisions.Refused as refused:
            raise HTTPException(409, str(refused)) from None
        doubts[index] = {**doubts[index], "resolved": f"you chose {chose}; {said}"}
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
        with store.db() as db:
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
        return {"version": fresh, "said": said}

    # ------------------------------------------------------------ worker

    @app.post("/api/worker/claim")
    def claim(worker: auth.Device = Depends(require_worker)):
        job = jobs.claim(store, worker.id, account_id=worker.account_id)
        if job is None:
            return Response(status_code=204)
        with store.db() as db:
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
        with store.db() as db:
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

    @app.post("/api/worker/jobs/{job_id}/failure")
    def failure(job_id: str, body: Failure, worker: auth.Device = Depends(require_worker)):
        held(lambda: jobs.fail(store, job_id, worker.id, body.error))
        return {"ok": True}

    @app.post("/api/worker/jobs/{job_id}/result")
    async def result(job_id: str, musicxml: UploadFile, doubts: UploadFile,
                     provenance: UploadFile, preview: UploadFile | None = None,
                     second: UploadFile | None = None,
                     page_readings: UploadFile | None = None,
                     worker: auth.Device = Depends(require_worker)):
        # Every part is read before anything touches the database: a write
        # transaction held across an await blocked every other request.
        music = await musicxml.read()
        report = await doubts.read()
        made = await provenance.read()
        drawn = await preview.read() if preview else None
        checked = await second.read() if second else None
        seen = await page_readings.read() if page_readings else None
        return await run_in_threadpool(store_result, job_id, worker, music, report, made, drawn,
                                       checked, seen)

    def store_result(job_id: str, worker: auth.Device, music: bytes, report: bytes,
                     made: bytes, drawn: bytes | None, checked: bytes | None = None,
                     seen: bytes | None = None) -> dict:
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
        held(lambda: jobs.finish(store, job_id, worker.id, version))
        return {"id": version}

    editing.install(app, store, settings, require_device)
    feedback_routes.install(app, store, require_device)
    viewer_routes.install(app, store, require_device)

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
            return FileResponse(target)
        return FileResponse(WEB / "index.html")

    return app
