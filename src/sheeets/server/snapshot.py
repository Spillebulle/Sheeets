"""Consistent copies of the server's database, and a rehearsal of an upgrade on one.

The live database is written while the server runs, and the nightly backup
(Duplicati on lin-pancake-01) copies files: a file copied while SQLite
checkpoints its journal into it can come back torn.  A copy made with
SQLite's own backup routine is consistent whatever is being written, so the
server makes one every few hours into ``<data>/snapshots/`` (``every``), and
the release script makes one before it deploys (``take``, kind ``release``).
Blobs need no such care: each is named by its hash and written whole under a
temporary name first (``Store.put_blob``).

``rehearse`` runs a new release's start-up on a copy of a snapshot, in the
new image, before that image is deployed: every table's rows are counted
before and after, and a table or column that went, or a table with fewer
rows, refuses the release.

The top of this file uses the standard library only, and ``take`` imports
nothing from Sheeets: ``tools/release.py`` runs this file's source in the
image that is *live*, which may be older than this file.

    python -m sheeets.server.snapshot take --data /data --kind release --label 0.7.16-to-0.7.17
    python -m sheeets.server.snapshot rehearse /live/snapshots/release-....db --blobs /live/blobs
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
from pathlib import Path

FOLDER = "snapshots"
# How many of each kind are kept; the oldest go first.
KEEP = {"auto": 8, "release": 10}


def counts(connection: sqlite3.Connection) -> dict[str, int]:
    tables = [r[0] for r in connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    return {t: connection.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables}


def columns(connection: sqlite3.Connection) -> dict[str, list[str]]:
    return {t: [r[1] for r in connection.execute(f'PRAGMA table_info("{t}")')] for t in counts(connection)}


def check(path: Path) -> dict:
    """Whether a database file is whole, and what it holds; opened read-only."""
    connection = sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True)
    try:
        verdict = connection.execute("PRAGMA integrity_check").fetchone()[0]
        return {"integrity": verdict, "rows": counts(connection)}
    finally:
        connection.close()


def prune(folder: Path, kind: str, keep: int) -> list[str]:
    """Remove all but the newest `keep` snapshots of this kind; their names."""
    mine = sorted(p for p in folder.glob(f"{kind}-*.db") if p.is_file())
    gone = mine[:-keep] if keep > 0 else mine
    for path in gone:
        path.unlink(missing_ok=True)
    return [p.name for p in gone]


def take(data: Path, kind: str = "auto", label: str = "", keep: int | None = None) -> dict:
    """A consistent copy of `data`/sheeets.db in `data`/snapshots, checked whole.

    Written under a temporary name and renamed when complete, so a snapshot
    that exists is a whole one.  Raises if the copy is not whole."""
    data = Path(data)
    source = data / "sheeets.db"
    if not source.is_file():
        raise FileNotFoundError(f"no database at {source}")
    folder = data / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    tail = "-" + re.sub(r"[^\w.-]+", "_", label)[:60] if label else ""
    final = folder / f"{kind}-{stamp}{tail}.db"
    partial = final.with_suffix(".partial")
    began = time.time()
    live = sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True, timeout=30)
    copy = sqlite3.connect(partial)
    try:
        live.backup(copy)            # one step: a consistent picture of the last commit
        # The copy inherits the live file's WAL mode; a file on its own needs
        # no -wal or -shm beside it, and opening it then makes none.
        copy.execute("PRAGMA journal_mode=DELETE")
    finally:
        copy.close()
        live.close()
    seconds = time.time() - began
    verdict = check(partial)
    if verdict["integrity"] != "ok":
        partial.unlink(missing_ok=True)
        raise RuntimeError(f"the snapshot is not whole: {verdict['integrity']}")
    partial.replace(final)
    removed = prune(folder, kind, KEEP.get(kind, 8) if keep is None else keep)
    return {"path": str(final), "bytes": final.stat().st_size, "seconds": round(seconds, 2),
            "integrity": verdict["integrity"], "rows": verdict["rows"], "removed": removed}


def every(data: Path, hours: float, keep: int = KEEP["auto"], stop: threading.Event | None = None,
          log=lambda text: print(text, file=sys.stderr, flush=True)) -> threading.Thread:
    """A thread that takes an `auto` snapshot now and every `hours` after."""
    stop = stop or threading.Event()

    def loop():
        while not stop.is_set():
            try:
                made = take(data, "auto", keep=keep)
                log(f"snapshot {Path(made['path']).name}: {made['bytes'] / 2**20:.1f} MB "
                    f"in {made['seconds']} s")
            except Exception as error:          # never take the server down with it
                log(f"snapshot failed: {error}")
            stop.wait(hours * 3600)

    thread = threading.Thread(target=loop, name="snapshots", daemon=True)
    thread.start()
    return thread


def rehearse(snapshot: Path, blobs: Path | None = None) -> dict:
    """Start this code's server on a copy of `snapshot` and say what changed.

    The copy is in a temporary folder; `blobs` (the live folder, mounted
    read-only) is linked in so that whatever start-up reads is there and
    nothing can be written to it.  Refused: integrity not ok after, a table
    or column gone, a table with fewer rows."""
    from .config import Settings          # the new code's, in the new image
    from .app import create_app

    work = Path(tempfile.mkdtemp(prefix="sheeets-rehearse-"))
    try:
        shutil.copyfile(snapshot, work / "sheeets.db")
        if blobs is not None:
            os.symlink(blobs, work / "blobs", target_is_directory=True)
        connection = sqlite3.connect(work / "sheeets.db")
        before_rows, before_columns = counts(connection), columns(connection)
        connection.close()
        began = time.time()
        create_app(Settings(data=work, draw_processes=0, layout_processes=0))
        seconds = time.time() - began
        connection = sqlite3.connect(work / "sheeets.db")
        after_rows, after_columns = counts(connection), columns(connection)
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        connection.close()
    finally:
        shutil.rmtree(work, ignore_errors=True)
    problems = [] if integrity == "ok" else [f"integrity: {integrity}"]
    added_tables = sorted(set(after_columns) - set(before_columns))
    added_columns, changed_rows = [], {}
    for table, had in before_columns.items():
        if table not in after_columns:
            problems.append(f"table {table} is gone ({before_rows[table]} rows)")
            continue
        problems += [f"column {table}.{c} is gone" for c in had if c not in after_columns[table]]
        added_columns += [f"{table}.{c}" for c in after_columns[table] if c not in had]
        if after_rows[table] != before_rows[table]:
            changed_rows[table] = [before_rows[table], after_rows[table]]
            if after_rows[table] < before_rows[table]:
                problems.append(f"table {table}: {before_rows[table]} rows before, {after_rows[table]} after")
    return {"ok": not problems, "problems": problems, "added_tables": added_tables,
            "added_columns": added_columns, "changed_rows": changed_rows,
            "schema_changed": bool(added_tables or added_columns), "seconds": round(seconds, 1)}


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="snapshot", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    subs = parser.add_subparsers(dest="command", required=True)
    t = subs.add_parser("take", help="a consistent copy of the database, checked whole")
    t.add_argument("--data", default="/data")
    t.add_argument("--kind", default="auto", choices=sorted(KEEP))
    t.add_argument("--label", default="")
    t.add_argument("--keep", type=int, default=None)
    r = subs.add_parser("rehearse", help="this code's start-up on a copy of a snapshot")
    r.add_argument("snapshot")
    r.add_argument("--blobs", default=None)
    args = parser.parse_args(argv)
    try:
        if args.command == "take":
            out = take(Path(args.data), args.kind, args.label, args.keep)
        else:
            out = rehearse(Path(args.snapshot), Path(args.blobs) if args.blobs else None)
    except Exception as error:
        print("SNAPSHOT " + json.dumps({"ok": False, "error": f"{type(error).__name__}: {error}"}))
        return 1
    # One line the release script reads, after anything start-up printed.
    print("SNAPSHOT " + json.dumps({"ok": out.get("ok", True), **out}))
    return 0 if out.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
