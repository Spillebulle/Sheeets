"""The database is copied whole, and an upgrade cannot lose what it holds.

Sheeets became the owner's daily driver on 2026-12-19.  The nightly backup
copies files, and a SQLite file copied while it is written can come back
torn, so the server snapshots its own database (`snapshot.every`) and the
release script snapshots it before a deploy.  `rehearse` starts a new
release's server on a copy and refuses one that loses a table, a column or
rows.  The schema rules below keep the previous image able to run on the
upgraded database, which is what `release.py --rollback` relies on.
"""
import importlib.util
import json
import re
import sqlite3
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from sheeets.server import snapshot, store as store_module
from sheeets.server.config import Settings

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "src" / "sheeets" / "server"


def made(tmp_path) -> Path:
    data = tmp_path / "data"
    from sheeets.server.app import create_app

    store = create_app(Settings(data=data)).state.store      # every module's tables, as a server has
    with store.db() as db:
        db.execute("INSERT INTO accounts VALUES ('a', 'owner', 'x', 0)")
        for n in range(3):
            db.execute("INSERT INTO pieces (id, account_id, title, created) VALUES (?, 'a', ?, ?)",
                       (f"p{n}", f"Piece {n}", n))
    return data


def test_a_snapshot_is_a_whole_copy_with_its_rows_counted(tmp_path):
    data = made(tmp_path)
    out = snapshot.take(data, "release", "0.7.16-to-0.7.17")
    path = Path(out["path"])
    assert path.parent == data / "snapshots"
    assert re.fullmatch(r"release-\d{8}T\d{6}Z-0\.7\.16-to-0\.7\.17\.db", path.name)
    assert out["integrity"] == "ok" and out["rows"]["pieces"] == 3
    assert sorted(p.name for p in (data / "snapshots").iterdir()) == [path.name]   # no -wal, -shm or .partial
    with sqlite3.connect(path) as copy:
        assert copy.execute("SELECT COUNT(*) FROM pieces").fetchone()[0] == 3


def test_a_snapshot_holds_what_was_committed_while_a_writer_is_mid_transaction(tmp_path):
    data = made(tmp_path)
    writer = sqlite3.connect(data / "sheeets.db", isolation_level=None)
    writer.execute("BEGIN IMMEDIATE")
    writer.execute("INSERT INTO pieces (id, account_id, title, created) VALUES ('p9', 'a', 'Half', 9)")
    try:
        out = snapshot.take(data)
    finally:
        writer.execute("ROLLBACK")
        writer.close()
    assert out["rows"]["pieces"] == 3


def test_old_snapshots_of_a_kind_are_pruned_and_other_kinds_are_left(tmp_path):
    folder = tmp_path / "snapshots"
    folder.mkdir()
    for n in range(5):
        (folder / f"auto-2026121{n}T000000Z.db").write_bytes(b"x")
    (folder / "release-20261201T000000Z.db").write_bytes(b"x")
    gone = snapshot.prune(folder, "auto", 2)
    assert gone == [f"auto-2026121{n}T000000Z.db" for n in range(3)]
    assert sorted(p.name for p in folder.iterdir()) == [
        "auto-20261213T000000Z.db", "auto-20261214T000000Z.db", "release-20261201T000000Z.db"]


def test_no_database_is_an_error_not_an_empty_snapshot(tmp_path):
    with pytest.raises(FileNotFoundError):
        snapshot.take(tmp_path)
    assert not (tmp_path / "snapshots").exists()


def test_the_server_takes_one_at_once_and_goes_on_taking_them(tmp_path):
    data = made(tmp_path)
    stop, said = threading.Event(), []

    def log(text):
        said.append(text)
        stop.set()

    snapshot.every(data, hours=6, stop=stop, log=log).join(timeout=30)
    assert len(list((data / "snapshots").glob("auto-*.db"))) == 1
    assert said and said[0].startswith("snapshot auto-")


def test_serve_is_told_to_snapshot_every_six_hours_unless_told_otherwise(monkeypatch):
    monkeypatch.delenv("SHEEETS_SNAPSHOT_HOURS", raising=False)
    assert Settings.from_env().snapshot_hours == 6
    monkeypatch.setenv("SHEEETS_SNAPSHOT_HOURS", "0")
    assert Settings.from_env().snapshot_hours == 0
    assert Settings(data=Path("x")).snapshot_hours == 0       # tests and tools make none


def test_the_release_script_can_run_the_source_in_an_older_image(tmp_path):
    """release.py runs this file's source with `python -c` in the image that
    is live, which has no `sheeets.server.snapshot`: `take` imports nothing
    from Sheeets, and prints one line the script reads."""
    data = made(tmp_path)
    source = (SERVER / "snapshot.py").read_text(encoding="utf-8")
    run = subprocess.run([sys.executable, "-I", "-c", source, "take", "--data", str(data), "--kind", "release"],
                         capture_output=True, text=True, cwd=tmp_path)
    assert run.returncode == 0, run.stderr
    line = [l for l in run.stdout.splitlines() if l.startswith("SNAPSHOT ")][-1]
    out = json.loads(line[len("SNAPSHOT "):])
    assert out["ok"] and out["integrity"] == "ok" and out["rows"]["pieces"] == 3


def test_a_rehearsal_on_an_unchanged_schema_passes(tmp_path):
    data = made(tmp_path)
    path = Path(snapshot.take(data)["path"])
    out = snapshot.rehearse(path, data / "blobs")
    assert out["ok"] and not out["problems"] and not out["schema_changed"], out
    with sqlite3.connect(data / "sheeets.db") as live:            # the live file was not touched
        assert live.execute("SELECT COUNT(*) FROM pieces").fetchone()[0] == 3


def test_a_rehearsal_on_an_older_database_lists_what_the_upgrade_adds(tmp_path):
    data = made(tmp_path)
    with sqlite3.connect(data / "sheeets.db") as db:
        db.execute("ALTER TABLE pieces DROP COLUMN measuring")    # as a database before that column
    out = snapshot.rehearse(Path(snapshot.take(data)["path"]))
    assert out["ok"] and out["added_columns"] == ["pieces.measuring"], out


def test_a_rehearsal_refuses_an_upgrade_that_loses_rows_or_a_column(tmp_path, monkeypatch):
    data = made(tmp_path)
    path = Path(snapshot.take(data)["path"])
    import sheeets.server.app as app_module

    def careless(settings):
        with sqlite3.connect(Path(settings.data) / "sheeets.db") as db:
            db.execute("DELETE FROM pieces WHERE id = 'p0'")
            db.execute("ALTER TABLE pieces DROP COLUMN part")

    monkeypatch.setattr(app_module, "create_app", careless)
    out = snapshot.rehearse(path)
    assert not out["ok"]
    assert "column pieces.part is gone" in out["problems"]
    assert "table pieces: 3 rows before, 2 after" in out["problems"]


def test_every_migration_only_adds_a_column_an_older_server_can_ignore():
    """An added column needs a default (or none at all), or the previous
    image's inserts, which do not name it, fail after a rollback."""
    for table, column, definition in store_module.MIGRATIONS:
        assert "NOT NULL" not in definition or "DEFAULT" in definition, (table, column)
        assert "PRIMARY KEY" not in definition and "UNIQUE" not in definition, (table, column)


def test_no_schema_drops_or_renames_and_every_table_is_made_only_if_missing():
    for path in SERVER.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        for schema in re.findall(r'SCHEMA = """(.*?)"""', text, re.S):
            assert not re.search(r"\b(DROP|RENAME)\b", schema, re.I), path.name
            for statement in re.findall(r"CREATE (?:TABLE|INDEX)\b[^(]*", schema):
                assert "IF NOT EXISTS" in statement, (path.name, statement)
        assert not re.search(r"(DROP TABLE|DROP COLUMN|RENAME (TO|COLUMN))", text, re.I), path.name


def test_no_table_written_by_position_gains_a_column():
    """`INSERT INTO versions VALUES (?,?,...)` names no columns: a column added
    to such a table breaks every older image's insert, so a rollback could
    no longer store a reading.  Name the columns before migrating the table."""
    positional = set()
    for path in SERVER.glob("*.py"):
        positional |= set(re.findall(r"INSERT (?:OR \w+ )?INTO (\w+) VALUES", path.read_text(encoding="utf-8")))
    migrated = {table for table, _, _ in store_module.MIGRATIONS}
    assert positional and not positional & migrated, positional & migrated


def _release():
    spec = importlib.util.spec_from_file_location("release", ROOT / "tools" / "release.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def piece(pid, title, created, version="v", measuring=False):
    return {"id": pid, "title": title, "created": created, "current_version_id": version,
            "measuring": measuring, "uploads": [{}]}


def test_the_release_opens_every_protected_piece_and_the_newest_others():
    release = _release()
    pieces = {p["id"]: p for p in [
        piece("h", "Horror Show - Percussion 1", 1), piece("m", "Mnemosyne Phrases - Timpani", 2),
        piece("w", "HorrorShow - Timpani", 0),
        piece("a", "A", 3), piece("b", "B", 4), piece("c", "C", 5), piece("d", "D", 6),
        piece("r", "Run", 7, measuring=True), piece("n", "No reading", 8, version=None)]}
    assert [p["id"] for p in release.sample(pieces)] == ["h", "m", "w", "d", "c", "b"]


def test_the_release_calls_a_lost_piece_a_failed_page_or_lost_markings_a_fault():
    release = _release()
    before_pieces = {"h": piece("h", "Horror Show", 1), "a": piece("a", "A", 2)}
    before = {"h": {"piece": 200, "markings": 200, "marks": 12, "cursor": 40, "scan": 200, "version": 200},
              "a": {"piece": 200, "markings": 200, "marks": 0, "cursor": 0, "score": 500}}
    same = {"h": dict(before["h"]), "a": dict(before["a"])}
    assert release.compare(before_pieces, before, dict(before_pieces), same) == []
    worse = {"h": {**before["h"], "scan": 500, "marks": 11}, "a": {**before["a"], "score": 500}}
    faults = release.compare(before_pieces, before, {"h": before_pieces["h"]}, worse)
    assert any("piece a" in f and "gone" in f for f in faults)
    assert any("scan answered 200 before and 500 after" in f for f in faults)
    assert any("12 markings before, 11 after" in f for f in faults)
    assert not any("score" in f for f in faults)          # broken before the deploy too
    # The owner marking a page during the deploy moves the cursor: not a fault.
    moved = {"h": {**before["h"], "marks": 13, "cursor": 41}, "a": before["a"]}
    assert release.compare(before_pieces, before, before_pieces, moved) == []
