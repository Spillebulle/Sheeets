"""`sheeets worker`: take a queued piece from the server, read it, send it back.

The same reading `sheeets transcribe` does — two engines when both are
installed, otherwise the one there is — so a piece read through the server and
one read on the command line are the same file.  A worker holds a job on a
lease; if the server says the job is no longer ours (409), the reading stops
and nothing is sent.

A worker told to read on a graphics card (`COPISTERIA_DEVICE=cuda`) reads on
the card or not at all.  It asks for the card when it starts, once a minute,
before each piece and before each page; where the card is gone it gives the
piece back, tells the server, which shows it, and stops, because a restarted
container has its card again (NOTES.md, "The card that went away").
"""

from __future__ import annotations

import inspect
import json
import shutil
import socket
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import httpx

from .. import __version__
from ..recognize import card
from .progress import Tracker

READINGS = 3
CARD_EVERY = 60          # seconds between two looks at the graphics card while waiting for work
# Docker restarts at once a container that had run for ten seconds, and waits
# ever longer for one that keeps stopping sooner.
STOP_AFTER = 15
NO_CARD = 75             # the exit status of a worker whose card is gone
EXTENSIONS = {"image/png": ".png", "image/jpeg": ".jpg", "image/tiff": ".tif"}


class LostJob(BaseException):
    """The server gave the job to another worker.

    A BaseException, not an Exception: the engines catch Exception broadly
    (the second engine's failure is only a warning), and losing the job must
    stop the reading, not be swallowed as one more warning.
    """


def default_read(source: Path, out: Path, workdir: Path, title: str,
                 progress: Callable[[str], None], jobs: int, name: str = "",
                 thorough: bool = False):
    """`thorough`: the second engine reads the piece too (`two_engines`).  `name`
    is the upload's file name without its ending: a second witness
    for a title the page's type hides (`front_read.in_name`), never a title."""
    from .. import several_parts, two_engines
    from ..transcribe import transcribe

    options = dict(readings=READINGS, workdir=workdir, jobs=jobs, preview=True, title=title,
                   progress=progress, name=name)
    if two_engines.both_available():
        return several_parts.read(source, two_engines.read_with_two_engines, out=out,
                                  thorough=thorough, **options)
    return several_parts.read(source, transcribe, out=out, **options)


def default_front(source: Path, progress: Callable[[int, int], None], name: str = "") -> dict:
    """A titles-only reading: the words round the music (`front_read`), no
    engine.  What the server's `/front` route takes: the roles surely read,
    those only offered, and the movements' headings by page and line."""
    from .. import front_read

    reading = front_read.read(source, progress=progress)
    sure: dict[str, str] = {}
    offered: dict[str, str] = {}
    for item in reading.items:
        text = (item.name or item.text).strip()
        if item.role == "title" and not item.sure and name:
            text = front_read.in_name(item.text, name) or text
        if not text or item.role in ("tempo", "other", "movement"):
            continue
        (sure if item.sure else offered).setdefault(item.role, text)
    movements = [{"page": m.page, "system": m.system, "number": m.number, "title": m.title}
                 for m in reading.movements if m.sure and (m.title or m.number)]
    return {"fields": sure, "offered": {k: v for k, v in offered.items() if k not in sure},
            "movements": movements, "warnings": reading.warnings[:20]}


def page_readings(reading: Path, report: bytes) -> bytes | None:
    """What the first engine saw on each page -- its reading with the boxes of
    its detections, as `rhythm.load` gives them -- for the pages the sidecar
    lists: {"<page>": reading}.  None where there is none (one engine, or a
    first engine that leaves no reading), and never a reason to fail a job."""
    from types import SimpleNamespace

    try:
        from .. import rhythm

        spans = [SimpleNamespace(page=int(span["page"]))
                 for span in json.loads(report).get("pages") or []]
        found = rhythm.load(reading / "first" / "xml", reading / "first" / "pages", spans)
    except Exception as exc:
        print(f"worker: the pages' readings were not kept ({exc})", file=sys.stderr)
        return None
    if not found:
        return None
    return json.dumps({str(page): seen for page, seen in found.items()},
                      separators=(",", ":")).encode()


def _first_line(error: BaseException) -> str:
    text = str(error).strip() or type(error).__name__
    return text.splitlines()[0][:300]


def _fetch(client: httpx.Client, claimed: dict, folder: Path) -> Path:
    uploads = sorted(claimed["uploads"], key=lambda u: u["position"])
    folder.mkdir(parents=True, exist_ok=True)
    if len(uploads) == 1 and uploads[0]["media_type"] == "application/pdf":
        target = folder / "source.pdf"
        target.write_bytes(client.get(uploads[0]["url"]).raise_for_status().content)
        return target
    pages = folder / "pages"
    pages.mkdir(exist_ok=True)
    for number, upload in enumerate(uploads, start=1):
        name = f"page{number:03d}{EXTENSIONS.get(upload['media_type'], '.png')}"
        (pages / name).write_bytes(client.get(upload["url"]).raise_for_status().content)
    return pages


def run_once(client: httpx.Client, workdir: Path, read=default_read, jobs: int = 3,
             heartbeat: float | None = None, front=default_front,
             card_missing: Callable[[], str] | None = None) -> bool:
    """Read one queued piece.  False if there was nothing to do.
    `card_missing`: asked before the reading, for a worker that reads on a
    graphics card; what it says stops the worker (`card.CardGone`)."""
    answer = client.post("/api/worker/claim", params={"modes": "full,front"})
    if answer.status_code == 204:
        return False
    answer.raise_for_status()
    claimed = answer.json()
    job = claimed["job"]["id"]
    folder = Path(workdir) / job
    tracker = Tracker()
    sent = {"at": 0.0, "stage": None, "total": None}
    lost = threading.Event()
    lock = threading.Lock()

    def post(event) -> None:
        """Best effort: only a 409 matters.  A brief server error or a dropped
        connection must not fail a reading that may be an hour old."""
        try:
            reply = client.post(f"/api/worker/jobs/{job}/progress", json=event.as_dict())
        except httpx.HTTPError as exc:
            print(f"worker: progress not sent ({exc})", file=sys.stderr)
            return
        if reply.status_code == 409:
            lost.set()
        elif reply.status_code >= 400:
            print(f"worker: progress not sent (server answered {reply.status_code})",
                  file=sys.stderr)

    def progress(line: str) -> None:
        if lost.is_set():
            raise LostJob(job)
        with lock:
            event = tracker.feed(line)
            now = time.monotonic()
            if ((event.stage, event.total) == (sent["stage"], sent["total"])
                    and now - sent["at"] < 1):
                return
            post(event)
            sent.update(at=now, stage=event.stage, total=event.total)
        if lost.is_set():
            raise LostJob(job)

    # The lease is renewed by progress, and an engine can be silent on one
    # page for longer than the lease: a heartbeat renews it regardless.
    beat = heartbeat or max(5.0, claimed["job"].get("lease_seconds", 600) / 3)
    stop = threading.Event()

    def heart() -> None:
        while not stop.wait(beat):
            with lock:
                post(tracker.event)

    pulse = threading.Thread(target=heart, daemon=True)
    pulse.start()
    try:
        source = _fetch(client, claimed, folder / "in")
        if claimed["job"].get("mode") == "front":
            return _front_once(client, job, claimed, source, front, tracker, lock, post, lost)
        out = folder / "out" / "score.musicxml"
        out.parent.mkdir(parents=True, exist_ok=True)
        try:
            # The file is titled by what the page prints (`front_read`) unless
            # a person named the piece; a title that is only the upload's file
            # name is not written into the music.
            piece = claimed["piece"]
            uploads = sorted(claimed["uploads"], key=lambda u: u["position"])
            name = Path(uploads[0].get("filename") or "").stem if len(uploads) == 1 else ""
            takes = inspect.signature(read).parameters
            more = {"name": name} if name and "name" in takes else {}
            if "thorough" in takes:
                more["thorough"] = bool(claimed["job"].get("thorough"))
            gone = card_missing() if card_missing else ""
            if gone:
                raise card.CardGone(gone)
            result = read(source, out, folder / "reading",
                          piece["title"] if piece.get("named", True) else "", progress, jobs,
                          **more)
        except LostJob:
            return True
        except card.CardGone:
            stop.set()
            pulse.join(timeout=5)            # a late report would take the piece back
            _give_back(client, job)
            raise
        except Exception as exc:  # the engines' failures are the job's, not the worker's
            reply = client.post(f"/api/worker/jobs/{job}/failure",
                                json={"error": _first_line(exc)})
            if reply.status_code != 409:
                reply.raise_for_status()
            return True
        if lost.is_set():
            return True
        provenance = {"sheeets": __version__, "engines": result.engine, "readings": READINGS,
                      "processed_on": socket.gethostname(),
                      "first_engine_on": "graphics card" if card.wanted() else "processor",
                      "finished": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        files = {
            "musicxml": ("score.musicxml", Path(result.musicxml).read_bytes(), "application/xml"),
            "doubts": ("score.doubts.json", Path(result.report).read_bytes(), "application/json"),
            "provenance": ("provenance.json", json.dumps(provenance).encode(), "application/json"),
        }
        if result.preview and Path(result.preview).exists():
            files["preview"] = ("preview.pdf", Path(result.preview).read_bytes(), "application/pdf")
        # The second engine's reading, which `two_engines` leaves here: kept
        # with the version so a person can take its bar where the two differ.
        second = folder / "reading" / "second" / "score.musicxml"
        if second.exists():
            files["second"] = ("second.musicxml", second.read_bytes(), "application/xml")
        # The first engine's own second reading, as it was held against the file.
        again = folder / "reading" / "again" / "as-compared.musicxml"
        if again.exists():
            files["again"] = ("again.musicxml", again.read_bytes(), "application/xml")
        # What the first engine saw on each page, so that a person can take
        # a bar's rhythm as the page's heads and beams spell it.
        seen = page_readings(folder / "reading", files["doubts"][1])
        if seen:
            files["page_readings"] = ("page-readings.json", seen, "application/json")
        reply = client.post(f"/api/worker/jobs/{job}/result", files=files)
        if reply.status_code != 409:
            reply.raise_for_status()
        return True
    finally:
        stop.set()
        pulse.join(timeout=5)
        shutil.rmtree(folder, ignore_errors=True)


def _give_back(client, job: str) -> None:
    """Best effort: a server from before this route, or one that is away,
    hands the piece on when its lease runs out."""
    try:
        client.post(f"/api/worker/jobs/{job}/release")
    except httpx.HTTPError as exc:
        print(f"worker: the piece was not given back ({exc})", file=sys.stderr)


def _say_card(client, missing: str) -> None:
    try:
        client.post("/api/worker/card", json={"missing": missing})
    except httpx.HTTPError as exc:
        print(f"worker: the server was not told about the card ({exc})", file=sys.stderr)


def _front_once(client, job: str, claimed: dict, source: Path, front, tracker, lock, post,
                lost) -> bool:
    """A titles-only job: read the words, send them to `/front`."""
    from .progress import ProgressEvent

    def progress(done: int, total: int) -> None:
        if lost.is_set():
            raise LostJob(job)
        with lock:
            tracker.event = ProgressEvent(stage="Reading the titles", done=done, total=total,
                                          line=f"page {done + 1} of {total}")
            post(tracker.event)

    uploads = claimed["uploads"]
    name = Path(uploads[0].get("filename") or "").stem if len(uploads) == 1 else ""
    try:
        found = front(source, progress, name=name)
    except LostJob:
        return True
    except Exception as exc:
        reply = client.post(f"/api/worker/jobs/{job}/failure", json={"error": _first_line(exc)})
        if reply.status_code != 409:
            reply.raise_for_status()
        return True
    if lost.is_set():
        return True
    reply = client.post(f"/api/worker/jobs/{job}/front", json=found)
    if reply.status_code != 409:
        reply.raise_for_status()
    return True


def main(server: str, token: str, workdir: Path, jobs: int = 3, once: bool = False,
         idle_seconds: float = 5) -> int:
    headers = {"Authorization": f"Bearer {token}", "User-Agent": f"sheeets-worker/{__version__}"}
    with httpx.Client(base_url=server.rstrip("/"), headers=headers, timeout=120) as client:
        return _loop(client, workdir, jobs, once, idle_seconds)


def _loop(client, workdir: Path, jobs: int, once: bool, idle_seconds: float) -> int:
    looked = None                            # when the card was last asked for
    try:
        while True:
            try:
                if card.wanted() and (looked is None or time.monotonic() - looked >= CARD_EVERY):
                    looked = time.monotonic()
                    gone = card.missing()
                    if gone:
                        raise card.CardGone(gone)
                    _say_card(client, "")
                handled = run_once(client, workdir, jobs=jobs,
                                   card_missing=card.missing if card.wanted() else None)
            except httpx.HTTPError as exc:
                print(f"worker: the server could not be reached ({exc}); trying again",
                      file=sys.stderr)
                handled = False
            except Exception as exc:  # disk full, a missing file: the job's lease
                # runs out and the queue's attempt count stops a piece that
                # does this every time; the worker itself carries on.
                print(f"worker: the reading stopped ({exc})", file=sys.stderr)
                handled = False
            if once:
                return 0
            if not handled:
                time.sleep(idle_seconds)
    except card.CardGone as gone:
        print(f"worker: the graphics card is gone ({gone}); nothing is read without it. "
              "Stopping, so that a restart brings it back", file=sys.stderr, flush=True)
        _say_card(client, str(gone) or "gone")
        time.sleep(STOP_AFTER)
        return NO_CARD
