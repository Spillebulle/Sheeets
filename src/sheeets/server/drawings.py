"""The whole score of a version as pages, drawn once and kept.

Review, Proofread and the editor all need it, and drawing it is the slowest
thing the server does for a person, so it is done ahead: as soon as there is a
new version, and before anybody opens it.
"""

from __future__ import annotations

import hashlib
import sys
import threading
from functools import partial
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from . import one_page, render, viewer
from .store import Store


class Drawings:
    def __init__(self, store: Store, ahead: bool) -> None:
        self.store = store
        self._locks: dict[str, threading.Lock] = {}
        self._lock = threading.Lock()
        self._queue = ThreadPoolExecutor(1, thread_name_prefix="ahead") if ahead else None
        # What else to have ready for a version: called with its row.
        self.also: list[Callable] = []

    def _kept(self, version_id: str, kind: str) -> list[str]:
        with self.store.db(write=False) as db:
            rows = db.execute("SELECT page, sha FROM renders WHERE version_id = ? AND kind = ? "
                              "ORDER BY page", (version_id, kind)).fetchall()
        # Page 0 is the count, written with the pages.
        if not rows or rows[0]["page"] != 0:
            return []
        shas = [r["sha"] for r in rows[1:]]
        return shas if all(self.store.blob_path(sha).exists() for sha in shas) else []

    def title(self, row) -> str:
        """What the library calls the piece: printed where its file has no title."""
        with self.store.db(write=False) as db:
            named = db.execute("SELECT title FROM pieces WHERE id = ?", (row["piece_id"],)).fetchone()
        return (named["title"] or "").strip() if named else ""

    def pages(self, row) -> list[str]:
        """The blobs of a version's pages, drawn if they are not kept."""
        title = self.title(row)
        kind = f"svg{render.LAYOUT}.{viewer.VIEW}-{hashlib.sha256(title.encode()).hexdigest()[:12]}"
        shas = self._kept(row["id"], kind)
        if shas:
            return shas
        with self._lock:
            mine = self._locks.setdefault(row["id"], threading.Lock())
        with mine:          # two that ask at once wait for the one drawing
            shas = self._kept(row["id"], kind)
            if shas:
                return shas
            # in a laying-out process: dressing the file holds Python's lock
            svgs = render.lay_out(render.score_pages_svg, str(self.store.blob_path(row["musicxml_sha"])),
                                  2100, 2970, partial(viewer.as_on_the_stand, title=title))
            shas = [self.store.put_blob(svg.encode()) for svg in svgs]
            count = self.store.put_blob(str(len(shas)).encode())
            with self.store.db() as db:
                # Also as they were drawn before, or under the piece's old name.
                db.execute("DELETE FROM renders WHERE version_id = ? AND kind LIKE 'svg%'",
                           (row["id"],))
                db.executemany("INSERT INTO renders VALUES (?,?,?,0,?)",
                               [(row["id"], kind, n, sha) for n, sha in enumerate([count, *shas])])
        return shas

    def starts(self, row) -> list[int]:
        """The bar each page begins with."""
        out = [0]
        for sha in self.pages(row):
            first = one_page.bar_of(self.store.blob_path(sha).read_text(encoding="utf-8"))
            if first is not None and first > out[-1]:
                out.append(first)
        return out

    def ahead(self, version_id: str) -> None:
        """Have a new version ready before it is asked for."""
        if self._queue is not None:
            self._queue.submit(self._ready, version_id)

    def _ready(self, version_id: str) -> None:
        try:
            with self.store.db(write=False) as db:
                row = db.execute("SELECT * FROM versions WHERE id = ?", (version_id,)).fetchone()
            if row is None:
                return
            self.pages(row)
            for work in self.also:
                work(row)
        except Exception as exc:        # it is drawn when it is asked for, and says so then
            print(f"drawing ahead: version {version_id} ({type(exc).__name__}: {exc})",
                  file=sys.stderr)
