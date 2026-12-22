"""The app's own sounds (`tools/make_sounds.py`), kept on the server and served
by their sha256.

The owner, 2026-12-22: lossless recordings, "On demand, kept".  The set is 1-2
GB of FLAC, too much for the repository, the image or the app, so the app
ships only the index (`app/src/lib/sounds.json`, with each file's sha256) and a
device fetches a sound from here the first time it is played and keeps it
(`app/src/lib/soundfiles.ts`); the offline copy fetches those its library's
pieces use.

The files are `<data>/builtin-sounds/<sha256>.flac`, apart from the blob store,
whose sweep lets go of any blob no row names.  They get there by `sheeets
sounds-upload <folder> --server <address>` (`sounds_upload.py`), which sends
each file of the index the server does not have, in pieces of `CHUNK` bytes,
resumed where they stopped.  A file is kept only when what arrived is the
sha256 it was sent as and is a FLAC file, so a device can trust any of them;
the same sha is the same sound for every account.  Old sounds stay (a device
on an older app may still ask for them) until removed by hand.

Limits: `MAX_FILE` a file, `Settings.builtin_sounds_bytes`
(`SHEEETS_BUILTIN_SOUNDS_GB`, 5 GB) in all.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from . import auth
from .sounds import CHUNK, RANGE, _hash, _sha
from .store import Store

MAX_FILE = 512 * 2**20          # the largest sound made is about 30 MB
STALE = 7 * 24 * 3600           # a piece left this long is thrown away
FOLDER = "builtin-sounds"


def folder(store: Store) -> Path:
    return store.root / FOLDER


def path_of(store: Store, sha: str) -> Path:
    return folder(store) / f"{sha}.flac"


def _partial(store: Store, sha: str) -> Path:
    return folder(store) / ".partial" / sha


def held_bytes(store: Store) -> int:
    """What the kept sounds take, whole files only."""
    there = folder(store)
    return sum(f.stat().st_size for f in there.glob("*.flac")) if there.is_dir() else 0


def install(app: FastAPI, store: Store, require_device) -> None:
    """Add the built-in sound routes.  Called once from `create_app`, before
    the web interface's catch-all route."""

    def sweep() -> None:
        parts = folder(store) / ".partial"
        if parts.is_dir():
            for f in parts.iterdir():
                if f.stat().st_mtime < time.time() - STALE:
                    f.unlink(missing_ok=True)

    @app.get("/api/sounds/builtin/{sha}")
    def sound(sha: str, device: auth.Device = Depends(require_device)):
        """A sound by its sha256: the same for good, so kept by the browser."""
        target = path_of(store, _sha(sha))
        if not target.is_file():
            raise HTTPException(404, "This sound is not on the server: it has to be sent there (sheeets sounds-upload).")
        return FileResponse(target, media_type="audio/flac",
                            headers={"Cache-Control": "private, max-age=31536000, immutable"})

    @app.post("/api/sounds/builtin/have")
    def have(shas: list[str], device: auth.Device = Depends(require_device)):
        """Which of these the server holds, and how far each unfinished one
        has come: `{sha: "have" | <bytes received>}`."""
        out: dict[str, object] = {}
        for sha in shas[:10_000]:
            _sha(sha)
            if path_of(store, sha).is_file():
                out[sha] = "have"
            else:
                part = _partial(store, sha)
                out[sha] = part.stat().st_size if part.is_file() else 0
        return out

    @app.put("/api/sounds/builtin/{sha}")
    async def piece(sha: str, request: Request, device: auth.Device = Depends(require_device)):
        """A piece of a sound, `Content-Range: bytes <first>-<last>/<size>`,
        in order; one past what has arrived is refused with what has (409).
        The last piece checks the sha256 and that it is FLAC, and keeps it."""
        _sha(sha)
        got = RANGE.fullmatch(request.headers.get("content-range", ""))
        if got is None:
            raise HTTPException(422, "Send Content-Range: bytes <first>-<last>/<size>.")
        first, last, size = (int(g) for g in got.groups())
        if size > MAX_FILE:
            raise HTTPException(413, f"A sound may be at most {MAX_FILE // 2**20} MB.")
        if last < first - 1 or last >= size or last - first + 1 > CHUNK:
            raise HTTPException(422, f"A piece is at most {CHUNK // 2**20} MB, and inside its whole.")
        data = bytearray()
        async for block in request.stream():
            data.extend(block)
            if len(data) > last - first + 1:
                raise HTTPException(422, "The piece is longer than its range says.")
        if len(data) != last - first + 1:
            raise HTTPException(422, "The piece is shorter than its range says.")
        return await run_in_threadpool(kept_piece, sha, first, last, size, bytes(data))

    def kept_piece(sha: str, first: int, last: int, size: int, data: bytes) -> dict:
        whole = path_of(store, sha)
        if whole.is_file():
            return {"have": True, "received": size}
        part = _partial(store, sha)
        if first == 0:
            sweep()
            limit = store.settings.builtin_sounds_bytes
            if held_bytes(store) + size > limit:
                raise HTTPException(413, f"The built-in sounds would pass their limit of {limit / 10**9:g} GB "
                                         "(SHEEETS_BUILTIN_SOUNDS_GB).")
        received = part.stat().st_size if part.is_file() and first else 0
        if first > received:
            raise HTTPException(409, {"message": "A piece before this one has not arrived.", "received": received})
        part.parent.mkdir(parents=True, exist_ok=True)
        with part.open("r+b" if first else "wb") as f:
            f.seek(first)
            f.write(data)
            f.truncate(last + 1)
        if last + 1 < size:
            return {"have": False, "received": last + 1}
        with part.open("rb") as f:
            magic = f.read(4)
        if _hash(part) != sha or magic != b"fLaC":
            part.unlink(missing_ok=True)
            raise HTTPException(422, "What arrived is not the FLAC file it was named as: send it again.")
        os.replace(part, whole)
        return {"have": True, "received": size}
