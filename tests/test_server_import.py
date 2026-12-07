"""Bringing a MobileSheets library in through the API: pieces, set lists,
markings and readings, from a backup made in code."""

import json
import time

import fitz
import pytest
from fastapi.testclient import TestClient

from sheeets.server.app import create_app
from sheeets.server.config import Settings
from tests import msb_fixture as fx
from tests.test_server_api import PASSWORD

# Made once: a PDF made again differs in its dates, and would be another file.
SHARED = fx.pdf(1, words="shared")
FIRST, OTHER = fx.pdf(2), fx.pdf(3, words="other")


def library():
    return [
        {"title": "First Light", "composers": ["A. Writer"], "files": [(1, FIRST, "")],
         "bookmarks": [("Coda", 1)], "crops": [(1, 20, 30)],
         "annotations": [
             {"type": 1, "page": 1, "strokes": [[(297.5, 421.0), (357.0, 421.0)]], "width": 1.4},
             {"type": 3, "page": 0, "values": [100.0, 200.0], "symbol": "F", "stamp_size": 19.04},
             {"type": 3, "page": 0, "values": [100.0, 300.0], "symbol": "/", "stamp_size": 18.0},
             {"type": 1, "page": 5, "strokes": [[(1, 1), (2, 2)]]},
         ]},
        {"title": "Second Wind", "artists": ["Some Band"],
         "files": [(1, OTHER, "3,1"), ("audio", None, "")],
         "annotations": [{"type": 6, "page": 0, "mode": 4, "values": [100.0, 50.0, 200.0, 50.0, 4.0]}]},
        {"title": "Words Only", "files": [(2, b"just words", "")]},
        {"title": "Two Pictures", "files": [(0, fx.png(400, 600), ""), (0, fx.png(400, 601), "")]},
        {"title": "Shared A", "path": "shared.pdf", "files": [(1, SHARED, "")]},
        {"title": "Shared B", "path": "shared.pdf", "files": [(1, SHARED, "")]},
    ]


SETLISTS = [("Concert", [1, 0, 2, 3], {0: "start soft"}), ("Empty", [], None)]


@pytest.fixture
def server(tmp_path):
    app = create_app(Settings(data=tmp_path / "data", max_import_bytes=50 * 2**20))
    client = TestClient(app)
    token = client.post("/api/setup", json={"name": "me", "password": PASSWORD,
                                             "code": app.state.setup_code}).json()["token"]
    client.headers["Authorization"] = f"Bearer {token}"
    return client


def send(client, path, read="0", source="mobilesheets"):
    return client.post("/api/imports", params={"source": source, "read": read, "name": path.name},
                       content=path.read_bytes(), headers={"Content-Type": "application/octet-stream"})


def finished(client, made, wait=30.0):
    end = time.time() + wait
    while time.time() < end:
        found = client.get(f"/api/imports/{made['id']}").json()
        if found["state"] in ("done", "failed"):
            return found
        time.sleep(0.05)
    raise AssertionError("the import did not finish")


@pytest.fixture
def imported(server, tmp_path):
    path = fx.backup(tmp_path / "MobileSheets.msb", library(), SETLISTS)
    answer = send(server, path)
    assert answer.status_code == 200, answer.text
    return server, finished(server, answer.json())


def pieces_by_title(client):
    return {p["title"]: p for p in client.get("/api/pieces").json()}


def test_each_song_with_a_page_to_show_becomes_a_piece_and_the_rest_are_said(imported):
    client, done = imported
    assert done["state"] == "done", done["error"]
    s = done["summary"]
    assert (s["songs"], s["pieces"]) == (6, 5)
    assert s["skipped"] == [{"title": "Words Only",
                             "why": "it is a text or ChordPro file, which Sheeets cannot show"}]
    by = pieces_by_title(client)
    assert set(by) == {"First Light", "Second Wind", "Two Pictures", "Shared A", "Shared B"}
    assert by["First Light"]["composer"] == "A. Writer"
    assert by["Second Wind"]["composer"] == "Some Band"
    assert {"title", "composer"} <= set(by["First Light"]["edited"])     # the person's, kept over a reading
    assert by["First Light"]["job"] is None                              # kept, not read


def test_a_single_pdf_shown_whole_is_kept_as_it_was_and_a_page_order_makes_a_pdf_of_those_pages(imported):
    client, _ = imported
    store = client.app.state.store
    by = pieces_by_title(client)
    with store.db(write=False) as db:
        def upload(title):
            return db.execute("SELECT * FROM uploads WHERE piece_id = ?", (by[title]["id"],)).fetchall()
        first, second, pictures = upload("First Light"), upload("Second Wind"), upload("Two Pictures")
        shared_a, shared_b = upload("Shared A"), upload("Shared B")
    data = store.blob_path(first[0]["sha"]).read_bytes()
    assert fitz.open(stream=data, filetype="pdf").page_count == 2
    with fitz.open(stream=store.blob_path(second[0]["sha"]).read_bytes(), filetype="pdf") as doc:
        assert [doc.load_page(i).get_text().strip() for i in range(doc.page_count)] == ["other 3", "other 1"]
    assert [u["media_type"] for u in pictures] == ["image/png", "image/png"]
    # a file MobileSheets kept once for two songs is the original of both
    assert shared_a[0]["sha"] == shared_b[0]["sha"]


def test_annotations_become_markings_on_the_originals_pages(imported):
    client, done = imported
    by = pieces_by_title(client)
    marks = client.get(f"/api/pieces/{by['First Light']['id']}/annotations").json()["added"]
    kinds = sorted((m["kind"], m["anchor"]["page"]) for m in marks)
    assert kinds == [("ink", 2), ("stamp", 1), ("text", 1)]
    ink = next(m for m in marks if m["kind"] == "ink")
    assert ink["anchor"]["x"] == pytest.approx(0.55, abs=1e-4)
    assert ink["anchor"]["y"] == pytest.approx(421 / 595, abs=1e-4)
    stamp = next(m for m in marks if m["kind"] == "stamp")
    assert stamp["stamp"] == "dyn-mf"
    hairpin = client.get(f"/api/pieces/{by['Second Wind']['id']}/annotations").json()["added"]
    assert hairpin[0]["anchor"]["page"] == 1 and hairpin[0]["from"]["shape"] == "crescendo"
    s = done["summary"]
    assert s["annotations"] == 5 and s["placed"] == 4 and s["markings"] == 4
    left = {(n["what"], n["why"]): n["count"] for n in s["not_brought"]}
    assert left[("annotation", "on a page the original does not have")] == 1
    assert left[("stamp", "a stamp whose sign Sheeets does not have, kept as its character")] == 1
    assert left[("recording", "Sheeets keeps no recordings")] == 1
    assert left[("bookmark", "Sheeets has no bookmarks on an original yet")] == 1
    assert left[("cropped page", "shown whole: Sheeets does not crop an original")] == 1


def test_set_lists_keep_their_order_and_notes_and_say_what_was_left_out(imported):
    client, done = imported
    by = {p["id"]: p["title"] for p in client.get("/api/pieces").json()}
    lists = {l["name"]: l for l in client.get("/api/setlists").json()}
    concert = lists["Concert"]
    assert [by[i["piece_id"]] for i in concert["items"]] == ["Second Wind", "First Light", "Two Pictures"]
    assert concert["items"][1]["note"] == "start soft"
    assert lists["Empty"]["items"] == []
    assert done["summary"]["setlists"] == 2 and done["summary"]["entries_left_out"] == 1


def test_the_same_backup_sent_again_brings_nothing_in_twice(imported, tmp_path):
    client, _ = imported
    path = fx.backup(tmp_path / "again.msb", library(), SETLISTS)
    again = finished(client, send(client, path).json())
    assert again["summary"]["pieces"] == 0 and again["summary"]["already"] == 5
    assert again["summary"]["setlists_already"] == 2
    assert len(client.get("/api/pieces").json()) == 5 and len(client.get("/api/setlists").json()) == 2


def test_a_deleted_piece_is_brought_in_again(imported, tmp_path):
    client, _ = imported
    gone = pieces_by_title(client)["Two Pictures"]["id"]
    assert client.delete(f"/api/pieces/{gone}").status_code == 204
    again = finished(client, send(client, fx.backup(tmp_path / "b.msb", library(), SETLISTS)).json())
    assert again["summary"]["pieces"] == 1


@pytest.mark.parametrize("read,mode", [("1", "full"), ("front", "front")])
def test_each_piece_is_queued_for_the_reading_chosen(server, tmp_path, read, mode):
    path = fx.backup(tmp_path / "x.msb", library()[:2])
    done = finished(server, send(server, path, read=read).json())
    assert done["summary"]["jobs"] == 2
    assert {p["job"]["mode"] for p in server.get("/api/pieces").json()} == {mode}


def test_a_file_that_is_not_a_backup_is_refused_at_once(server, tmp_path):
    other = tmp_path / "not.msb"
    other.write_bytes(b"%PDF-1.4 not a backup at all")
    answer = send(server, other)
    assert answer.status_code == 422 and "MobileSheets" in answer.json()["detail"]
    assert server.get("/api/imports").json()[0]["state"] == "failed"


def test_an_app_sheeets_cannot_read_and_a_fourth_choice_are_refused(server, tmp_path):
    path = fx.backup(tmp_path / "x.msb", library()[:1])
    assert send(server, path, source="forscore").status_code == 422
    assert send(server, path, read="maybe").status_code == 422


def test_a_backup_over_the_limit_is_refused(tmp_path):
    app = create_app(Settings(data=tmp_path / "small", max_import_bytes=1000))
    client = TestClient(app)
    token = client.post("/api/setup", json={"name": "me", "password": PASSWORD,
                                             "code": app.state.setup_code}).json()["token"]
    client.headers["Authorization"] = f"Bearer {token}"
    answer = send(client, fx.backup(tmp_path / "x.msb", library()[:1]))
    assert answer.status_code == 413


def test_a_damaged_backup_ends_as_a_failed_import_with_its_reason(server, tmp_path):
    cut = fx.backup(tmp_path / "cut.msb", library(), cut=3000)
    done = finished(server, send(server, cut).json())
    assert done["state"] == "failed" and "part way" in done["error"]


def test_an_import_the_server_was_working_through_is_taken_up_again_after_a_restart(tmp_path):
    settings = Settings(data=tmp_path / "data")
    app = create_app(settings)
    client = TestClient(app)
    token = client.post("/api/setup", json={"name": "me", "password": PASSWORD,
                                             "code": app.state.setup_code}).json()["token"]
    store = app.state.store
    with store.db() as db:
        account = db.execute("SELECT id FROM accounts").fetchone()[0]
        db.execute("INSERT INTO imports (id, account_id, app, filename, read, state, created) "
                   "VALUES ('imp1', ?, 'mobilesheets', 'x.msb', '', 'running', ?)", (account, time.time()))
        db.execute("INSERT INTO imports (id, account_id, app, filename, read, state, created) "
                   "VALUES ('imp2', ?, 'mobilesheets', 'y.msb', '', 'receiving', ?)", (account, time.time()))
    fx.backup(app.state.importer.path_of("imp1"), library()[:1])
    again = TestClient(create_app(settings))
    again.headers["Authorization"] = f"Bearer {token}"
    assert finished(again, {"id": "imp1"})["summary"]["pieces"] == 1
    half = again.get("/api/imports/imp2").json()
    assert half["state"] == "failed" and "arrived whole" in half["error"]


def test_imports_belong_to_their_account(imported):
    client, done = imported
    assert client.get("/api/imports").json()[0]["id"] == done["id"]
    events = client.get(f"/api/imports/{done['id']}/events")
    assert "event: done" in events.text
    assert json.loads(events.text.split("data: ")[1].split("\n")[0])["state"] == "done"
