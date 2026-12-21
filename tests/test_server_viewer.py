"""The viewer through the API: pages with their bars' boxes, markings that are
only ever added or removed and follow their bar into a new version, and set
lists.  No engine: a worker's result is posted by hand."""

import json
import re
import sqlite3
from pathlib import Path

import pytest
import copy
from xml.etree import ElementTree as ET

from sheeets import edits
from sheeets.server import auth, viewer
from sheeets.server.config import Settings
from sheeets.server.store import Store
from tests.test_edits import FOUR, note, score
from tests.test_server_actions import finish
from tests.test_server_api import (client, settings, signed_in, upload,  # noqa: F401
                                   worker)

A = note("C4") + note("C4") + note("C4") + note("C4")
B = note("D4", "half", 8) + note("E4", "half", 8)
C = note("G4") + note("A4") + note("B4") + note("C5")
D = note("F4", "eighth", 2) * 8
E = note("E5", "half", 8) + note("C5", "half", 8)


def plain(*bars, **how):
    return edits.finish(score(*bars, **how))


@pytest.fixture
def read(signed_in, worker):
    """A piece read as five bars, each different from its neighbours."""
    piece = upload(signed_in).json()["piece"]["id"]
    version = finish(signed_in, worker, plain(A, B, C, D, E), [])
    return signed_in, piece, version


def ink(ident, version, measure, layer="mine", **more):
    return {"id": ident, "kind": "ink", "layer": layer,
            "anchor": {"surface": "score", "version": version, "measure": measure, "staff": 0,
                       "fx": 0.5, "sy": -0.4},
            "tool": "pen", "colour": "red", "width": 0.06, "points": [0, 0, 0.5, 0.2, 0.1, 0.5],
            **more}


def on_scan(ident, page=1):
    return {"id": ident, "kind": "stamp", "layer": "mine", "stamp": "breath",
            "anchor": {"surface": "scan", "page": page, "x": 0.4, "y": 0.7}, "size": 0.03}


def push(client, piece, *ops, **more):
    return client.post(f"/api/pieces/{piece}/annotations", json={"ops": list(ops), **more})


def add(marking):
    return {"op": "add", "annotation": marking}


def remove(ident):
    return {"op": "remove", "id": ident}


# -------------------------------------------------------------------- pages


def test_a_version_is_drawn_with_an_index_of_where_every_bar_is(read):
    client, _, version = read
    index = client.get(f"/api/versions/{version}/view/page").json()
    assert index["pages"] == 1 and index["numbers"] == ["1", "2", "3", "4", "5"]
    assert index["width"] == 21000 and index["height"] == 29700
    bars = [b[1] for b in index["boxes"]]
    assert bars == [0, 1, 2, 3, 4]
    for page, _, staff, left, right, top, bottom in index["boxes"]:
        assert page == 1 and staff == 0
        assert 0 < left < right < 1
        # a five-line staff: the unit every marking is sized in
        assert bottom - top == pytest.approx(index["unit"], abs=1e-4)
    lefts = [b[3] for b in index["boxes"]]
    assert lefts == sorted(lefts)
    page = client.get(f"/api/versions/{version}/view/page/1.svg")
    assert page.status_code == 200 and 'id="m-0-3"' in page.text
    assert "immutable" in page.headers["cache-control"]
    assert client.get(f"/api/versions/{version}/view/page/2.svg").status_code == 404
    assert client.get(f"/api/versions/{version}/view/page/0.svg").status_code == 404


def test_a_page_size_is_a_profile_and_an_unknown_one_is_refused(read):
    client, _, version = read
    wide = client.get(f"/api/versions/{version}/view/wide").json()
    assert wide["height"] / wide["width"] == pytest.approx(1312 / 2100)
    large = client.get(f"/api/versions/{version}/view/large").json()
    upright = client.get(f"/api/versions/{version}/view/page").json()
    # the staff is the same size on a smaller page: larger print
    assert large["unit"] > upright["unit"] * 1.3
    assert client.get(f"/api/versions/{version}/view/poster").status_code == 404
    assert client.get("/api/versions/nope/view/page").status_code == 404


def test_the_stored_file_never_carries_the_ids_the_pages_are_drawn_with(read):
    client, _, version = read
    client.get(f"/api/versions/{version}/view/page")
    stored = client.get(f"/api/versions/{version}/files/score.musicxml").text
    assert "m-0-" not in stored


def test_a_staff_of_two_parts_is_boxed_per_staff():
    from sheeets.server import render
    from xml.etree import ElementTree as ET

    tree = viewer.with_bar_ids(plain(A, B, parts=2))
    pages = render.draw_pages(ET.tostring(tree.getroot(), encoding="unicode"))
    index = viewer.index_of(pages, tree)
    assert sorted((b[1], b[2]) for b in index["boxes"]) == [(0, 0), (0, 1), (1, 0), (1, 1)]
    upper = next(b for b in index["boxes"] if (b[1], b[2]) == (0, 0))
    lower = next(b for b in index["boxes"] if (b[1], b[2]) == (0, 1))
    assert lower[5] > upper[6]


# ----------------------------------------------------------------- markings


def test_a_marking_is_kept_and_comes_back_to_any_device(read):
    client, piece, version = read
    done = push(client, piece, add(ink("stroke-01", version, 2)), add(on_scan("stamp-01")))
    assert done.status_code == 200, done.text
    assert done.json()["cursor"] == 2
    held = client.get(f"/api/pieces/{piece}/annotations").json()
    assert [m["id"] for m in held["added"]] == ["stroke-01", "stamp-01"]
    assert held["added"][0]["points"] == [0, 0, 0.5, 0.2, 0.1, 0.5]     # kept as sent
    assert held["removed"] == []


def test_sending_the_same_marking_twice_keeps_one(read):
    client, piece, version = read
    push(client, piece, add(ink("stroke-01", version, 2)))
    again = push(client, piece, add(ink("stroke-01", version, 2)), remove("never-was"))
    assert again.status_code == 200 and again.json()["cursor"] == 1
    assert len(client.get(f"/api/pieces/{piece}/annotations").json()["added"]) == 1


def test_a_removed_marking_is_a_tombstone_and_the_row_is_kept(read, settings):
    client, piece, version = read
    push(client, piece, add(ink("stroke-01", version, 2)), add(ink("stroke-02", version, 3)))
    push(client, piece, remove("stroke-01"))
    push(client, piece, remove("stroke-01"))            # said twice: once
    held = client.get(f"/api/pieces/{piece}/annotations").json()
    assert [m["id"] for m in held["added"]] == ["stroke-02"] and held["cursor"] == 3
    with sqlite3.connect(settings.data / "sheeets.db") as db:
        rows = db.execute("SELECT id, removed FROM annotations ORDER BY id").fetchall()
    assert rows == [("stroke-01", 1), ("stroke-02", 0)]
    # a removed id is never used again: adding it does not bring it back
    push(client, piece, add(ink("stroke-01", version, 2)))
    assert len(client.get(f"/api/pieces/{piece}/annotations").json()["added"]) == 1


def test_a_device_pulls_only_what_happened_since_its_cursor(read):
    client, piece, version = read
    first = push(client, piece, add(ink("stroke-01", version, 0))).json()["cursor"]
    push(client, piece, add(ink("stroke-02", version, 1)), remove("stroke-01"))
    since = client.get(f"/api/pieces/{piece}/annotations", params={"after": first}).json()
    assert [m["id"] for m in since["added"]] == ["stroke-02"]
    assert since["removed"] == ["stroke-01"]
    nothing = client.get(f"/api/pieces/{piece}/annotations",
                         params={"after": since["cursor"]}).json()
    assert nothing["added"] == [] and nothing["removed"] == []
    # a push answers with what the pusher lacks, so one round trip is a sync
    back = push(client, piece, add(ink("stroke-03", version, 1)), after=first).json()
    assert [m["id"] for m in back["added"]] == ["stroke-02", "stroke-03"]


def test_a_marking_that_is_not_one_is_refused_and_nothing_of_the_push_is_kept(read):
    client, piece, version = read
    cases = [
        {**ink("stroke-01", version, 0), "kind": "scribble"},
        {**ink("stroke-01", version, 0), "id": "x"},
        {**ink("stroke-01", version, 0), "anchor": {"surface": "score", "measure": 0}},
        {**ink("stroke-01", version, 0), "anchor": {"surface": "scan"}},
        {**ink("stroke-01", version, 0), "layer": ""},
        ink("stroke-01", "another-version", 0),
        {**ink("stroke-01", version, 0),
         "to": {"surface": "scan", "page": 1, "x": 0, "y": 0}},
    ]
    for bad in cases:
        refused = push(client, piece, add(ink("stroke-00", version, 0)), add(bad))
        assert refused.status_code == 422, bad
    assert push(client, piece, {"op": "change", "id": "stroke-00"}).status_code == 422
    assert client.get(f"/api/pieces/{piece}/annotations").json()["added"] == []
    assert push(client, "nope", add(ink("stroke-01", version, 0))).status_code == 404


def test_a_marking_follows_its_bar_into_an_edited_version(read):
    """A bar is put in before bar 3: the marking on bar 3 is on bar 4 of the
    new version, by lining the two versions up and not by counting."""
    client, piece, version = read
    push(client, piece, add(ink("stroke-01", version, 2)), add(ink("stroke-02", version, 0)),
         add(on_scan("stamp-01")))
    saved = client.post(f"/api/versions/{version}/edits", json={"ops": [
        {"op": "insert-bar", "measure": 1},
        {"op": "move", "part": "P1", "measure": 0, "notes": [0], "steps": 1}]})
    assert saved.status_code == 200, saved.text
    fresh = saved.json()["version"]
    held = client.get(f"/api/pieces/{piece}/annotations", params={"version": fresh}).json()
    # nothing was lost by the edit, and nothing was rewritten
    assert sorted(m["id"] for m in held["added"]) == ["stamp-01", "stroke-01", "stroke-02"]
    assert all(m["anchor"].get("version", version) == version for m in held["added"])
    where = held["maps"][version]
    assert where[2] == 3 and where[3] == 4 and where[4] == 5
    assert where[0] == 0          # an edited bar is still its bar
    # shown on the version they were drawn on, no map is needed
    assert client.get(f"/api/pieces/{piece}/annotations",
                      params={"version": version}).json()["maps"] == {}


def test_a_marking_whose_bar_is_gone_is_kept_and_has_no_place(read):
    client, piece, version = read
    push(client, piece, add(ink("stroke-01", version, 3)), add(ink("stroke-02", version, 4)))
    fresh = client.post(f"/api/versions/{version}/edits", json={"ops": [
        {"op": "delete-bar", "measure": 3}]}).json()["version"]
    held = client.get(f"/api/pieces/{piece}/annotations", params={"version": fresh}).json()
    assert len(held["added"]) == 2
    assert held["maps"][version][3] is None and held["maps"][version][4] == 3
    # and back on the version it was drawn on it is where it was
    back = client.get(f"/api/pieces/{piece}/annotations", params={"version": version}).json()
    assert back["maps"] == {} and len(back["added"]) == 2


def test_markings_survive_a_piece_being_read_again(read, worker):
    client, piece, version = read
    push(client, piece, add(ink("stroke-01", version, 2)), add(on_scan("stamp-01")))
    assert client.post(f"/api/pieces/{piece}/rescan").status_code == 200
    # the engines read one bar fewer this time: the second is missing
    again = finish(client, worker, plain(A, C, D, E), [])
    held = client.get(f"/api/pieces/{piece}/annotations", params={"version": again}).json()
    assert sorted(m["id"] for m in held["added"]) == ["stamp-01", "stroke-01"]
    assert held["maps"][version] == [0, None, 1, 2, 3]


def test_the_bars_of_two_files_are_lined_up_by_their_music():
    old, new = plain(A, B, C, D, E), plain(A, B, FOUR, C, D, E)
    assert viewer.bar_map(old, new) == [0, 1, 3, 4, 5]
    assert viewer.bar_map(new, old) == [0, 1, None, 2, 3, 4]
    assert viewer.bar_map(old, old) == [0, 1, 2, 3, 4]


def test_markings_go_with_their_piece_and_only_then(read):
    client, piece, version = read
    other = upload(client, title="Other").json()["piece"]["id"]
    push(client, piece, add(ink("stroke-01", version, 2)))
    push(client, other, add(on_scan("stamp-01")))
    assert client.delete(f"/api/pieces/{piece}").status_code == 204
    assert len(client.get(f"/api/pieces/{other}/annotations").json()["added"]) == 1
    with sqlite3.connect(client.app.state.store.path) as db:
        assert db.execute("SELECT COUNT(*) FROM annotations").fetchone()[0] == 1


def test_markings_and_set_lists_need_a_token(client, read):
    signed, piece, _ = read
    del signed.headers["Authorization"]
    assert signed.get(f"/api/pieces/{piece}/annotations").status_code == 401
    assert signed.post(f"/api/pieces/{piece}/annotations", json={"ops": []}).status_code == 401
    assert signed.get("/api/setlists").status_code == 401


# ------------------------------------------------------------------ history


def did(ident, added=(), removed=(), label="Pen stroke", kind="pen", page=1):
    return {"op": "action", "action": {"id": ident, "kind": kind, "label": label, "surface": "score",
                                       "page": page, "added": list(added), "removed": list(removed)}}


def restore(ident):
    return {"op": "restore", "id": ident}


def now(ident, state):
    return {"op": "state", "id": ident, "state": state}


def tablet(client):
    """A second device of the same account, as headers."""
    store = client.app.state.store
    with store.db() as db:
        account = db.execute("SELECT id FROM accounts").fetchone()[0]
    return {"Authorization": f"Bearer {auth.new_token(store, account, 'tablet')}"}


def rows(answer):
    return [f"{a['label']}:{a['state']}" for a in answer["history"]["actions"]]


def on_page(client, piece):
    return sorted(m["id"] for m in client.get(f"/api/pieces/{piece}/annotations").json()["added"])


def test_what_was_done_is_kept_with_the_piece_and_given_to_any_device(read):
    client, piece, version = read
    push(client, piece, add(ink("stroke-01", version, 1)), did("action-01", ["stroke-01"]))
    push(client, piece, add(ink("stroke-02", version, 2)),
         did("action-02", ["stroke-02"], label="Stamp: accent", kind="stamp"))
    mine = client.get(f"/api/pieces/{piece}/annotations?history=0").json()
    assert rows(mine) == ["Pen stroke:done", "Stamp: accent:done"]
    first = mine["history"]["actions"][0]
    assert first["added"] == ["stroke-01"] and first["removed"] == [] and first["mine"] is True
    assert first["page"] == 1 and first["surface"] == "score" and first["seq"] < mine["history"]["actions"][1]["seq"]
    other = client.get(f"/api/pieces/{piece}/annotations?history=0", headers=tablet(client)).json()
    assert rows(other) == rows(mine) and [a["mine"] for a in other["history"]["actions"]] == [False, False]
    # a device that does not ask for the history is not sent it
    assert "history" not in client.get(f"/api/pieces/{piece}/annotations").json()


def test_undoing_a_row_takes_its_marking_off_and_redoing_puts_the_same_one_back(read, settings):
    client, piece, version = read
    push(client, piece, add(ink("stroke-01", version, 1)), did("action-01", ["stroke-01"]))
    at = client.get(f"/api/pieces/{piece}/annotations?history=0").json()
    undone = push(client, piece, remove("stroke-01"), now("action-01", "undone"),
                  after=at["cursor"], history=at["history"]["cursor"]).json()
    assert undone["removed"] == ["stroke-01"] and rows(undone) == ["Pen stroke:undone"]
    # what a row names that is off the page comes with the row, so it can be shown again offline
    assert list(undone["history"]["held"]) == ["stroke-01"]
    again = push(client, piece, restore("stroke-01"), now("action-01", "done"),
                 after=undone["cursor"], history=undone["history"]["cursor"]).json()
    assert [m["id"] for m in again["added"]] == ["stroke-01"] and again["removed"] == []
    assert rows(again) == ["Pen stroke:done"] and again["history"]["held"] == {}
    assert on_page(client, piece) == ["stroke-01"]
    with sqlite3.connect(Store(settings).path) as db:
        assert db.execute("SELECT COUNT(*) FROM annotations").fetchone()[0] == 1
        assert [r[0] for r in db.execute("SELECT op FROM annotation_ops ORDER BY seq")] == [
            "add", "remove", "restore"]


def test_a_device_that_was_away_is_told_how_each_marking_stands_now_not_every_step(read):
    client, piece, version = read
    push(client, piece, add(ink("stroke-01", version, 1)), add(ink("stroke-02", version, 2)))
    seen = client.get(f"/api/pieces/{piece}/annotations").json()["cursor"]
    push(client, piece, remove("stroke-01"), restore("stroke-01"), remove("stroke-02"))
    since = client.get(f"/api/pieces/{piece}/annotations?after={seen}").json()
    assert [m["id"] for m in since["added"]] == ["stroke-01"] and since["removed"] == ["stroke-02"]


def test_putting_back_and_sending_twice_change_nothing_more(read):
    client, piece, version = read
    push(client, piece, add(ink("stroke-01", version, 1)), did("action-01", ["stroke-01"]))
    assert push(client, piece, restore("stroke-01")).status_code == 200      # it is on the page: nothing to put back
    assert push(client, piece, restore("no-such-marking")).status_code == 200
    for _ in range(2):
        push(client, piece, remove("stroke-01"), now("action-01", "undone"))
        push(client, piece, did("action-01", ["other-id"], label="Not this"))    # a row is made once
    answer = client.get(f"/api/pieces/{piece}/annotations?history=0").json()
    assert rows(answer) == ["Pen stroke:undone"] and answer["history"]["actions"][0]["added"] == ["stroke-01"]


def test_a_new_action_drops_the_undone_rows_and_they_stay_dropped(read):
    client, piece, version = read
    for n in (1, 2, 3):
        push(client, piece, add(ink(f"stroke-0{n}", version, n)), did(f"action-0{n}", [f"stroke-0{n}"],
                                                                         label=f"Row {n}"))
    at = client.get(f"/api/pieces/{piece}/annotations?history=0").json()["history"]["cursor"]
    changed = push(client, piece, remove("stroke-03"), now("action-03", "undone"),
                   remove("stroke-02"), now("action-02", "undone"), history=at).json()
    assert rows(changed) == ["Row 2:undone", "Row 3:undone"]      # only the rows that changed
    push(client, piece, now("action-02", "dropped"), now("action-03", "dropped"),
         add(ink("stroke-04", version, 4)), did("action-04", ["stroke-04"], label="Row 4"))
    push(client, piece, now("action-03", "done"))                  # too late: it was dropped
    fresh = client.get(f"/api/pieces/{piece}/annotations?history=0").json()
    assert rows(fresh) == ["Row 1:done", "Row 4:done"]
    assert on_page(client, piece) == ["stroke-01", "stroke-04"]
    # a device that held the dropped rows is told they were dropped
    told = client.get(f"/api/pieces/{piece}/annotations?history={changed['history']['cursor']}").json()
    assert rows(told) == ["Row 2:dropped", "Row 3:dropped", "Row 4:done"]
    assert told["history"]["held"] == {}


def test_two_devices_write_one_history_and_either_undoes_the_others_row(read):
    client, piece, version = read
    pad = tablet(client)
    send = lambda headers, *ops, **more: client.post(  # noqa: E731
        f"/api/pieces/{piece}/annotations", json={"ops": list(ops), **more}, headers=headers).json()
    send(None, add(ink("laptop-01", version, 1)), did("action-l1", ["laptop-01"], label="On the laptop"))
    send(pad, add(ink("tablet-01", version, 2)), did("action-t1", ["tablet-01"], label="On the tablet"))
    send(None, add(ink("laptop-02", version, 3)), remove("tablet-01"),
         did("action-l2", ["laptop-02"], ["tablet-01"], label="Moved on the laptop", kind="move"))
    seen = send(pad, history=0)
    assert rows(seen) == ["On the laptop:done", "On the tablet:done", "Moved on the laptop:done"]
    assert [a["mine"] for a in seen["history"]["actions"]] == [False, True, False]
    assert list(seen["history"]["held"]) == ["tablet-01"]
    # the tablet takes back the laptop's move: what the move took off is put back as it was
    send(pad, remove("laptop-02"), restore("tablet-01"), now("action-l2", "undone"))
    assert on_page(client, piece) == ["laptop-01", "tablet-01"]
    back = send(None, history=seen["history"]["cursor"])
    assert rows(back) == ["Moved on the laptop:undone"]
    assert back["history"]["actions"][0]["mine"] is True


def test_a_long_history_comes_a_page_at_a_time(read, monkeypatch):
    client, piece, version = read
    monkeypatch.setattr(viewer, "HISTORY_PAGE", 3)
    for n in range(1, 8):
        push(client, piece, add(ink(f"stroke-0{n}", version, 1)), did(f"action-0{n}", [f"stroke-0{n}"],
                                                                         label=f"Row {n}"))
    newest = client.get(f"/api/pieces/{piece}/annotations?history=0").json()["history"]
    assert [a["label"] for a in newest["actions"]] == ["Row 5", "Row 6", "Row 7"] and newest["more"] is True
    older = client.get(f"/api/pieces/{piece}/history?before={newest['actions'][0]['seq']}").json()
    assert [a["label"] for a in older["actions"]] == ["Row 2", "Row 3", "Row 4"] and older["more"] is True
    oldest = client.get(f"/api/pieces/{piece}/history?before={older['actions'][0]['seq']}").json()
    assert [a["label"] for a in oldest["actions"]] == ["Row 1"] and oldest["more"] is False


def test_a_row_that_is_not_one_is_refused_with_everything_sent_with_it(read):
    client, piece, version = read
    good = did("action-01", ["stroke-01"])
    for bad in [did("x"), {**good, "action": {**good["action"], "kind": "magic"}},
                {**good, "action": {**good["action"], "label": ""}},
                {**good, "action": {**good["action"], "page": 0}},
                {**good, "action": {**good["action"], "added": "stroke-01"}},
                now("action-01", "forgotten"), {"op": "restore"}]:
        assert push(client, piece, add(ink("stroke-01", version, 1)), bad).status_code == 422, bad
    assert on_page(client, piece) == []
    assert client.get(f"/api/pieces/{piece}/history?before=5", headers={"Authorization": "Bearer x"}
                      ).status_code == 401


def test_the_history_goes_with_its_piece(read):
    client, piece, version = read
    push(client, piece, add(ink("stroke-01", version, 1)), did("action-01", ["stroke-01"]))
    client.delete(f"/api/pieces/{piece}")
    with sqlite3.connect(client.app.state.store.path) as db:
        assert db.execute("SELECT COUNT(*) FROM annotation_actions").fetchone()[0] == 0


# ---------------------------------------------------------------- set lists


def test_a_set_list_is_made_ordered_noted_renamed_copied_and_deleted(read):
    client, piece, _ = read
    other = upload(client, title="Encore").json()["piece"]["id"]
    made = client.post("/api/setlists", json={"name": "  Spring concert "}).json()
    assert made["name"] == "Spring concert" and made["items"] == []
    full = client.put(f"/api/setlists/{made['id']}", json={"items": [
        {"piece_id": piece, "note": "sticks"}, {"piece_id": other}, {"piece_id": piece}]}).json()
    assert [i["title"] for i in full["items"]] == ["Prismatic", "Encore", "Prismatic"]
    assert full["items"][0]["note"] == "sticks" and full["revision"] == 2
    assert len({i["id"] for i in full["items"]}) == 3          # a piece twice is two entries
    turned = client.put(f"/api/setlists/{made['id']}", json={
        "name": "Summer", "items": list(reversed(full["items"]))}).json()
    assert turned["name"] == "Summer"
    assert [i["id"] for i in turned["items"]] == [i["id"] for i in reversed(full["items"])]
    copy = client.post(f"/api/setlists/{made['id']}/duplicate").json()
    assert copy["name"] == "Summer (copy)" and copy["id"] != made["id"]
    assert [i["piece_id"] for i in copy["items"]] == [i["piece_id"] for i in turned["items"]]
    assert {i["id"] for i in copy["items"]}.isdisjoint(i["id"] for i in turned["items"])
    assert len(client.get("/api/setlists").json()) == 2
    assert client.delete(f"/api/setlists/{made['id']}").status_code == 204
    assert client.get(f"/api/setlists/{made['id']}").status_code == 404
    assert [s["id"] for s in client.get("/api/setlists").json()] == [copy["id"]]


def test_a_set_list_refuses_no_name_and_a_piece_that_is_not_there(read):
    client, piece, _ = read
    assert client.post("/api/setlists", json={"name": " "}).status_code == 422
    made = client.post("/api/setlists", json={"name": "Gig"}).json()
    assert client.put(f"/api/setlists/{made['id']}",
                      json={"items": [{"piece_id": "nope"}]}).status_code == 422
    assert client.put(f"/api/setlists/{made['id']}",
                      json={"items": [{"note": "x"}]}).status_code == 422
    assert client.put(f"/api/setlists/{made['id']}", json={"name": ""}).status_code == 422
    assert client.put("/api/setlists/nope", json={"name": "x"}).status_code == 404


def test_a_deleted_piece_leaves_every_set_list(read):
    client, piece, _ = read
    other = upload(client, title="Encore").json()["piece"]["id"]
    made = client.post("/api/setlists", json={"name": "Gig", "items": [
        {"piece_id": piece}, {"piece_id": other}, {"piece_id": piece}]}).json()
    client.delete(f"/api/pieces/{piece}")
    left = client.get(f"/api/setlists/{made['id']}").json()
    assert [i["title"] for i in left["items"]] == ["Encore"]


# ------------------------------------- what is printed round the music


HEAD = """<work><work-title>Grand Title</work-title></work>
<movement-title>Allegro</movement-title>
<credit page="1"><credit-type>title</credit-type><credit-words>Grand Title</credit-words></credit>
<credit page="1"><credit-type>subtitle</credit-type><credit-words>for the test</credit-words></credit>
<credit page="1"><credit-type>composer</credit-type><credit-words>A. Composer</credit-words></credit>
<credit page="1"><credit-type>arranger</credit-type><credit-words>arr. B. Arranger</credit-words></credit>
<credit page="1"><credit-type>part name</credit-type><credit-words>Timpani in D</credit-words></credit>"""
FINAL = "<barline location=\"right\"><bar-style>light-heavy</bar-style></barline>"


def two_movements(new_page=False, head=HEAD):
    """Five bars in two flats and a bass clef: bars 1 and 2 are a movement
    (a final barline ends it), bars 3 to 5 the next."""
    tree = plain(A, B, C, D, E, clef="F", key=-2)
    root = tree.getroot()
    for element in reversed(ET.fromstring(f"<x>{head}</x>")):
        root.insert(0, element)
    bars = root.find("part").findall("measure")
    bars[1].append(ET.fromstring(FINAL))
    bars[4].append(ET.fromstring(FINAL))
    if new_page:
        bars[2].insert(0, ET.fromstring('<print new-page="yes"/>'))
    return tree


@pytest.fixture
def suite(signed_in, worker):
    # no title given at upload: a given one would be kept over the page's own
    piece = upload(signed_in, title="").json()["piece"]["id"]
    return signed_in, piece, finish(signed_in, worker, two_movements(), [])


def words(svg):
    return re.findall(r"<tspan[^>]*>([^<]+)</tspan>", svg)


def test_a_movement_starts_after_a_final_barline_that_is_not_the_last():
    assert viewer.movement_starts(two_movements()) == [2]
    assert viewer.movement_starts(plain(A, B, C)) == []
    # the end of a repeat is not the end of a movement
    again = plain(A, B, C)
    again.getroot().find("part").findall("measure")[0].append(ET.fromstring(
        '<barline location="right"><bar-style>light-heavy</bar-style>'
        '<repeat direction="backward"/></barline>'))
    assert viewer.movement_starts(again) == []


def test_a_movement_is_put_on_a_new_page_or_not_as_asked_and_every_bar_is_still_found(suite):
    client, _, version = suite
    as_is = client.get(f"/api/versions/{version}/view/page").json()
    apart = client.get(f"/api/versions/{version}/view/page?movements=page").json()
    assert as_is["pages"] == 1 and apart["pages"] == 2
    where = {b[1]: b[0] for b in apart["boxes"]}
    assert where == {0: 1, 1: 1, 2: 2, 3: 2, 4: 2}
    # the same bars under the same numbers either way: a marking is on a bar
    assert sorted({b[1] for b in as_is["boxes"]}) == sorted(where)
    assert as_is["numbers"] == apart["numbers"]
    assert client.get(f"/api/versions/{version}/view/page/2.svg").status_code == 404
    second = client.get(f"/api/versions/{version}/view/page/2.svg?movements=page")
    assert second.status_code == 200
    # the second movement opens with the clef and the key that stand there
    assert 'class="clef"' in second.text and 'class="keySig"' in second.text
    # and the title is printed once, on the first
    assert "Grand Title" not in words(second.text)
    assert client.get(f"/api/versions/{version}/view/page?movements=sideways").status_code == 422


def test_a_page_break_the_piece_itself_makes_is_kept_or_run_through(signed_in, worker):
    upload(signed_in)
    version = finish(signed_in, worker, two_movements(new_page=True), [])
    pages = lambda how: signed_in.get(f"/api/versions/{version}/view/page{how}").json()["pages"]  # noqa: E731
    assert pages("") == 2                      # as in the piece
    assert pages("?movements=run") == 1        # the opposite of what it did
    assert pages("?movements=page") == 2


def test_a_marking_on_a_bar_is_untouched_by_how_the_piece_is_printed(suite):
    client, piece, version = suite
    push(client, piece, add(ink("stroke-01", version, 3)))
    before = client.get(f"/api/pieces/{piece}/annotations?version={version}").json()["added"]
    client.get(f"/api/versions/{version}/view/page?movements=page&hide=title")
    after = client.get(f"/api/pieces/{piece}/annotations?version={version}").json()["added"]
    assert before == after and after[0]["anchor"]["measure"] == 3


def test_headings_are_left_off_the_page_one_kind_at_a_time(suite):
    client, _, version = suite
    page = lambda how="": words(client.get(  # noqa: E731
        f"/api/versions/{version}/view/page/1.svg{how}").text)
    everything = page()
    for said in ["Grand Title", "for the test", "A. Composer", "arr. B. Arranger", "Timpani in D"]:
        assert said in everything
    assert "A. Composer" not in page("?hide=composer") and "Grand Title" in page("?hide=composer")
    left = page("?hide=title,subtitle,arranger,part")
    assert "A. Composer" in left
    for said in ["Grand Title", "for the test", "arr. B. Arranger", "Timpani in D"]:
        assert said not in left
    assert "Part 1" in left                    # the name beside the staff is notation, and stays
    assert client.get(f"/api/versions/{version}/view/page?hide=notes").status_code == 422
    # the stored file is as it was
    assert "Grand Title" in client.get(f"/api/versions/{version}/files/score.musicxml").text


def test_a_file_with_no_credits_has_its_one_title_hidden_as_the_title():
    """Most files with a single title have it as `movement-title`."""
    alone = viewer.without(two_movements(head="<movement-title>Polka</movement-title>"), ["title"])
    assert alone.getroot().find("movement-title") is None
    both = two_movements(head="<work><work-title>Suite</work-title></work>"
                              "<movement-title>Polka</movement-title>")
    kept = viewer.without(both, ["title"]).getroot()
    assert kept.find("work/work-title") is None and kept.findtext("movement-title") == "Polka"
    gone = viewer.without(two_movements(head="<work><work-title>Suite</work-title></work>"
                                             "<movement-title>Polka</movement-title>"),
                          ["movement"]).getroot()
    assert gone.findtext("work/work-title") == "Suite" and gone.find("movement-title") is None


def test_a_piece_cut_into_movements_opens_each_with_what_stands_there():
    tree = viewer.with_bar_ids(two_movements())
    # the key changes in bar 2, before the cut
    bars = tree.getroot().find("part").findall("measure")
    bars[1].insert(0, ET.fromstring("<attributes><key><fifths>3</fifths></key></attributes>"))
    first, second = viewer.in_movements(tree, [2])
    assert [m.get("id") for m in first.getroot().iter("measure")] == ["m-0-0", "m-0-1"]
    assert [m.get("id") for m in second.getroot().iter("measure")] == ["m-0-2", "m-0-3", "m-0-4"]
    opens = second.getroot().find("part/measure/attributes")
    assert opens.findtext("key/fifths") == "3" and opens.findtext("clef/sign") == "F"
    assert opens.findtext("divisions") == "4" and opens.findtext("time/beats") == "4"
    assert second.getroot().find("credit") is None and first.getroot().find("credit") is not None
    assert viewer.in_movements(tree, []) == [tree]
    # the whole file was not changed by being cut
    assert tree.getroot().find("part").findall("measure")[2].find("attributes") is None


# ------------------------------------------------- how the viewer behaves


def test_each_level_keeps_only_what_was_set_there(read):
    client, piece, _ = read
    assert client.get("/api/viewer-settings").json() == {"common": {}, "setlists": {}, "pieces": {}}
    made = client.post("/api/setlists", json={"name": "Gig", "items": [{"piece_id": piece}]}).json()
    assert client.put("/api/viewer-settings/common",
                      json={"paper": "warm", "animation": "slide", "two": False}).json() == {
        "paper": "warm", "animation": "slide", "two": False}
    client.put(f"/api/viewer-settings/setlist/{made['id']}", json={"card": False, "part": 40})
    client.put(f"/api/viewer-settings/piece/{piece}", json={"paper": "night"})
    assert client.get("/api/viewer-settings").json() == {
        "common": {"paper": "warm", "animation": "slide", "two": False},
        "setlists": {made["id"]: {"card": False, "part": 40}},
        "pieces": {piece: {"paper": "night"}}}


def test_a_level_is_sent_whole_and_what_is_left_out_is_inherited_again(read):
    """An inherit button sends the level without that setting; a level
    with nothing left in it is no row at all."""
    client, piece, _ = read
    client.put(f"/api/viewer-settings/piece/{piece}", json={"paper": "night", "fit": "width"})
    client.put(f"/api/viewer-settings/piece/{piece}", json={"fit": "width", "paper": None})
    assert client.get("/api/viewer-settings").json()["pieces"] == {piece: {"fit": "width"}}
    assert client.put(f"/api/viewer-settings/piece/{piece}", json={}).json() == {}
    assert client.get("/api/viewer-settings").json()["pieces"] == {}
    with sqlite3.connect(client.app.state.store.path) as db:
        assert db.execute("SELECT COUNT(*) FROM viewer_settings").fetchone()[0] == 0


def test_a_setting_that_is_not_one_is_refused_and_the_level_stays_as_it_was(read):
    client, piece, _ = read
    client.put("/api/viewer-settings/common", json={"paper": "warm"})
    for bad in [{"paper": "sepia"}, {"part": 20}, {"part": 71}, {"part": 50.5}, {"part": True},
                {"snap": "yes"}, {"two": 1}, {"surroundColour": "red"}, {"nonsense": 1},
                {"paper": "night", "zones": "top"}]:
        assert client.put("/api/viewer-settings/common", json=bad).status_code == 422, bad
    assert client.put("/api/viewer-settings/common", json=["paper"]).status_code == 422
    assert client.get("/api/viewer-settings").json()["common"] == {"paper": "warm"}
    assert client.put("/api/viewer-settings/common",
                      json={"part": 30, "surroundColour": "#1A2b3C", "snap": False}).status_code == 200


def test_an_older_app_says_shape_and_large_print_in_one_setting_and_it_is_kept_as_two(read):
    client, _, _ = read
    for said, shape in (("large", "page"), ("screenlarge", "screen")):
        assert client.put("/api/viewer-settings/common", json={"profile": said}).json() == {
            "profile": shape, "print": 140}
    assert client.put("/api/viewer-settings/common", json={"profile": ["large"]}).status_code == 422


def test_the_print_size_is_a_percentage_in_steps_and_the_old_words_are_two_of_them(read):
    client, _, _ = read
    put = lambda body: client.put("/api/viewer-settings/common", json=body)  # noqa: E731
    assert put({"print": 105}).json() == {"print": 105}
    assert put({"print": "normal"}).json() == {"print": 100}
    assert put({"print": "large"}).json() == {"print": 140}
    for bad in (102, 70, 205, True, 100.5, "huge", ["large"]):
        assert put({"print": bad}).status_code == 422, bad


def test_every_print_size_has_its_own_page_width_and_no_other_width_is_drawn():
    assert [viewer.print_width(p) for p in (75, 100, 105, 120, 140, 200)] == [2800, 2100, 2000, 1750, 1500, 1050]
    assert len(viewer.PRINT_WIDTHS) == 26
    assert viewer.page_size("s1750x2450") == (1750, 2450)
    assert viewer.page_size("s1051x2450") is None
    assert viewer.page_size("s1050x650") == (1050, 650)


def test_settings_are_for_a_piece_and_a_set_list_that_exist_and_go_with_them(read):
    client, piece, _ = read
    other = upload(client, title="Encore").json()["piece"]["id"]
    assert client.put("/api/viewer-settings/piece/nope", json={"paper": "night"}).status_code == 404
    assert client.put("/api/viewer-settings/setlist/nope", json={"card": False}).status_code == 404
    made = client.post("/api/setlists", json={"name": "Gig", "items": [{"piece_id": piece}]}).json()
    client.put(f"/api/viewer-settings/setlist/{made['id']}", json={"card": False})
    client.put(f"/api/viewer-settings/piece/{piece}", json={"paper": "night"})
    client.put(f"/api/viewer-settings/piece/{other}", json={"paper": "warm"})
    # a copy of a set list plays as the one it was copied from
    copy = client.post(f"/api/setlists/{made['id']}/duplicate").json()
    assert client.get("/api/viewer-settings").json()["setlists"] == {
        made["id"]: {"card": False}, copy["id"]: {"card": False}}
    client.delete(f"/api/setlists/{made['id']}")
    client.delete(f"/api/pieces/{piece}")
    assert client.get("/api/viewer-settings").json() == {
        "common": {}, "setlists": {copy["id"]: {"card": False}}, "pieces": {other: {"paper": "warm"}}}


def test_the_settings_need_a_token(read):
    signed, piece, _ = read
    del signed.headers["Authorization"]
    assert signed.get("/api/viewer-settings").status_code == 401
    assert signed.put("/api/viewer-settings/common", json={}).status_code == 401
    assert signed.put(f"/api/viewer-settings/piece/{piece}", json={}).status_code == 401


def test_the_server_and_the_app_list_the_same_settings_and_values():
    """The app resolves the levels and the server only keeps them, so each
    has its own list of what a setting may be.  A setting added to one and
    not the other would be refused by the server or dropped by the app,
    quietly; this reads the app's list out of its source."""
    source = (Path(__file__).parent.parent / "app" / "src" / "lib" / "prefs.ts").read_text("utf-8")
    block = source[source.index("export const CHOICES = {"):]
    block = block[:block.index("} as const;")]
    listed = {}
    for key, value in re.findall(r"^\s+(\w+): (\[.*?\]|\"\w+\"),", block, re.M):
        if value.startswith("["):
            items = [v.strip() for v in value[1:-1].split(",")]
            listed[key] = (tuple(int(v) for v in items) if items[0].isdigit()
                           else tuple(v.strip('"') for v in items))
        else:
            listed[key] = value.strip('"')
    served = {}
    for key, allowed in viewer.SETTINGS.items():
        served[key] = ("bool" if allowed is bool else "colour" if isinstance(allowed, re.Pattern)
                       else tuple(allowed))
    assert listed == served


# ----------------------------------------------------------- the data folder


def test_the_new_tables_are_added_to_a_data_folder_that_was_there_before(tmp_path):
    """The deployed database holds real pieces: the viewer's tables are made
    beside them and nothing that was there is touched."""
    old = sqlite3.connect(tmp_path / "sheeets.db")
    old.executescript("""
        CREATE TABLE accounts (id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL, created REAL NOT NULL);
        CREATE TABLE pieces (id TEXT PRIMARY KEY, account_id TEXT NOT NULL,
            title TEXT NOT NULL, created REAL NOT NULL, current_version_id TEXT);
        INSERT INTO accounts VALUES ('a', 'me', 'hash', 1);
        INSERT INTO pieces VALUES ('p', 'a', 'Radetzky', 2, NULL);
    """)
    old.commit()
    old.close()
    store = Store(Settings(data=tmp_path))
    Store(Settings(data=tmp_path))                      # and a second start changes nothing
    with store.db(write=False) as db:
        assert db.execute("SELECT title FROM pieces").fetchone()[0] == "Radetzky"
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"annotations", "annotation_ops", "annotation_actions", "setlists",
            "viewer_settings"} <= tables


# ------------------------------------------------------- where the head is put


def head_of(svg):
    """{kind: (text, x, y, anchor, size)} of a head this module wrote."""
    found = re.findall(r'data-head="(\w+)" x="(\d+)" y="(\d+)" text-anchor="(\w+)">'
                       r'<tspan class="text"><tspan font-size="(\d+)px">([^<]+)', svg)
    return {k: (text, int(x), int(y), anchor, int(size)) for k, x, y, anchor, size, text in found}


def test_a_placing_is_three_letters_a_kind_and_anything_else_is_refused():
    assert viewer.head_plan("title.l.1.s,composer.r.2.n") == {
        "title": ("l", "1", "s"), "composer": ("r", "2", "n")}
    assert viewer.head_plan("") == {} and viewer.head_plan("title.p.p.n") == {}   # as printed is no plan
    for bad in ["title", "title.l.1", "notes.l.1.s", "title.x.1.s", "title.l.3.s", "title.l.1.x",
                "title.l.1.s,title.r.1.s"]:
        with pytest.raises(ValueError):
            viewer.head_plan(bad)


def test_a_head_is_laid_out_in_rows_and_what_shares_a_place_is_stacked():
    texts = viewer.head_texts(two_movements())
    assert [(t["kind"], t["text"]) for t in texts] == [
        ("title", "Grand Title"), ("subtitle", "for the test"), ("composer", "A. Composer"),
        ("arranger", "arr. B. Arranger"), ("part", "Timpani in D")]
    rows = viewer.head_rows(texts, viewer.head_plan("part.l.1.n"))
    first, second = [{i["kind"]: i for i in row} for row in rows]
    assert set(first) == {"title", "part"} and set(second) == {"subtitle", "composer", "arranger"}
    assert first["title"]["column"] == "center" and first["part"]["column"] == "left"
    assert first["part"]["top"] == 0 and second["composer"]["top"] == first["title"]["lines"]
    # the arranger is under the composer, both on the right
    assert second["arranger"]["column"] == "right"
    assert second["arranger"]["top"] == second["composer"]["top"] + second["composer"]["lines"]
    # everything on one line
    one = viewer.head_rows(texts, viewer.head_plan(
        "title.c.1.s,subtitle.c.1.s,composer.r.1.s,arranger.r.1.s,part.l.1.s"))
    assert len(one) == 1


def test_a_file_with_no_credits_has_a_head_made_of_its_titles_and_names():
    bare = two_movements(head="<work><work-title>Suite</work-title></work>"
                              "<movement-title>Polka</movement-title>"
                              "<identification><creator type=\"composer\">C. Poser</creator></identification>")
    assert [(t["kind"], t["text"]) for t in viewer.head_texts(bare)] == [
        ("title", "Suite"), ("composer", "C. Poser"), ("movement", "Polka")]
    # the one part's name is a heading only where it was placed, which is asking for it
    assert [t["kind"] for t in viewer.head_texts(bare, part_too=True)] == ["title", "composer", "part", "movement"]
    assert viewer.head_texts(plain(A, B)) == []
    assert viewer.with_head(plain(A, B), viewer.head_plan("title.l.1.l"))[1] == []
    _, rows = viewer.with_head(plain(A, B), viewer.head_plan("part.l.1.n"))
    assert [(i["kind"], i["text"], i["column"]) for i in rows[0]] == [("part", "Part 1", "left")]
    # nothing planned: the file is not touched and Verovio prints its own head
    tree = two_movements()
    assert viewer.with_head(tree, {}) == (tree, []) and len(tree.getroot().findall("credit")) == 5


def test_each_text_of_the_head_is_put_where_it_was_asked_at_the_size_asked(suite):
    client, _, version = suite
    as_printed = client.get(f"/api/versions/{version}/view/page/1.svg").text
    assert head_of(as_printed) == {}                       # Verovio's own head
    placed = client.get(f"/api/versions/{version}/view/page/1.svg"
                        "?head=title.l.1.l,composer.c.2.s,part.r.1.n").text
    head = head_of(placed)
    assert {k: v[0] for k, v in head.items()} == {
        "title": "Grand Title", "subtitle": "for the test", "composer": "A. Composer",
        "arranger": "arr. B. Arranger", "part": "Timpani in D"}
    right = head["part"][1]
    assert head["title"][1] == 0 and head["title"][3] == "start"
    assert head["part"][3] == "end" and right > 10000
    assert head["composer"][1] == right // 2 and head["composer"][3] == "middle"
    assert head["title"][2] < head["composer"][2] and head["part"][2] < head["subtitle"][2]
    assert head["title"][4] > head["part"][4] > head["composer"][4]      # large, normal, small
    assert viewer._PLACE_HOLDER not in placed and words(placed).count("Grand Title") == 1
    # only the first page has the head, and a hidden text is not placed
    hidden = client.get(f"/api/versions/{version}/view/page/1.svg?head=title.l.1.l&hide=title").text
    assert "title" not in head_of(hidden) and "composer" in head_of(hidden)
    second = client.get(f"/api/versions/{version}/view/page/2.svg?head=title.l.1.l&movements=page").text
    assert head_of(second) == {}
    assert client.get(f"/api/versions/{version}/view/page?head=title.left").status_code == 422
    # the file that is kept says what it said
    kept = client.get(f"/api/versions/{version}/files/score.musicxml").text
    assert kept.count("<credit ") == 5 and viewer._PLACE_HOLDER not in kept


def test_a_taller_head_moves_the_music_down_and_every_bar_and_marking_stays_its_own(suite):
    client, piece, version = suite
    push(client, piece, add(ink("stroke-01", version, 3)))
    before = client.get(f"/api/pieces/{piece}/annotations?version={version}").json()["added"]
    low = client.get(f"/api/versions/{version}/view/page"
                     "?head=title.c.1.s,subtitle.c.1.s,composer.r.1.s,arranger.r.1.s,part.l.1.s").json()
    # five texts under each other in the middle: five lines and more
    high = client.get(f"/api/versions/{version}/view/page"
                      "?head=title.c.1.l,subtitle.c.1.l,composer.c.1.l,arranger.c.1.l,part.c.1.l").json()
    top = lambda index: min(b[5] for b in index["boxes"])  # noqa: E731
    assert top(high) > top(low) + 0.05                     # of the page's width
    assert [b[:3] for b in high["boxes"]] == [b[:3] for b in low["boxes"]]
    assert high["numbers"] == low["numbers"]
    after = client.get(f"/api/pieces/{piece}/annotations?version={version}").json()["added"]
    assert after == before and after[0]["anchor"]["measure"] == 3


def test_a_long_piece_whose_head_grows_goes_onto_more_pages_with_the_same_bars(signed_in, worker):
    upload(signed_in)
    tree = plain(*([A, B, C, D, E] * 50))
    root = tree.getroot()
    for element in reversed(ET.fromstring(f"<x>{HEAD}</x>")):
        root.insert(0, element)
    version = finish(signed_in, worker, tree, [])
    small = signed_in.get(f"/api/versions/{version}/view/page").json()
    tall = signed_in.get(f"/api/versions/{version}/view/page"
                         "?head=title.c.1.l,subtitle.c.1.l,composer.c.1.l,arranger.c.1.l,part.c.1.l").json()
    assert sorted({b[1] for b in tall["boxes"]}) == sorted({b[1] for b in small["boxes"]}) == list(range(250))
    moved = sum(1 for a, b in zip(small["boxes"], tall["boxes"]) if a[0] != b[0] or abs(a[5] - b[5]) > 0.01)
    assert moved > 0 and tall["pages"] >= small["pages"]


def test_a_movement_the_ingest_marked_is_where_the_viewer_breaks_and_its_heading_can_be_hidden():
    """The two were built on separate branches against `docs/front-matter.md`;
    this holds them together.  A final barline elsewhere in a marked file is
    not a second opinion: the marks are the whole answer."""
    from sheeets import front_matter
    from sheeets.server import viewer

    bars = "".join(
        f'<measure number="{n}">'
        + ('<attributes><divisions>1</divisions></attributes>' if n == 1 else "")
        + '<note><rest/><duration>4</duration></note>'
        + ('<barline location="right"><bar-style>light-heavy</bar-style></barline>' if n == 2 else "")
        + "</measure>" for n in range(1, 7))
    tree = ET.ElementTree(ET.fromstring(
        '<score-partwise><part-list><score-part id="P1"><part-name>P</part-name></score-part>'
        f'</part-list><part id="P1">{bars}</part></score-partwise>'))
    assert viewer.movement_starts(tree) == [2]              # unmarked: the barline speaks
    front_matter.set_movement(tree, 4, number="II", title="II. Andante")
    assert viewer.movement_starts(tree) == [4]
    assert viewer.page_breaks(tree, [4], "page") == [4]
    shown = ET.tostring(tree.getroot(), encoding="unicode")
    hidden = ET.tostring(viewer.without(copy.deepcopy(tree), ["movement"]).getroot(), encoding="unicode")
    assert "movement-title-" in shown and "movement-title-" not in hidden
    assert viewer.movement_starts(ET.ElementTree(ET.fromstring(hidden))) == [4]   # the mark stays


# ------------------------------------------------- the words beside the staff


def _texts():
    def said(text, ident="", placement="above", kind="<words>{}</words>"):
        name = f' id="{ident}"' if ident else ""
        return (f'<direction placement="{placement}"{name}><direction-type>{kind.format(text)}'
                "</direction-type></direction>")
    tree = two_movements()
    bars = tree.getroot().find("part").findall("measure")
    first = [said("Grave", "movement-tempo-1"), said("II. Polka", "movement-title-1"),
             said("Con moto", "text-tempo-1"), said("sim.", "text-expression-2", "below"),
             said("(h/m/l)", "text-instrument-3"), said("To toms.", "text-instrument-4"),
             said("D.C. al Fine", "text-expression-5"),
             said("A", kind="<rehearsal>{}</rehearsal>"), said("", kind="<dynamics><pp/></dynamics>")]
    # what an engine read off the picture, and any file from elsewhere, has no id
    second = [said("dolce"), said("", kind="<metronome><beat-unit>quarter</beat-unit>"
                                          "<per-minute>152</per-minute></metronome>")]
    for bar, made in ((bars[0], first), (bars[1], second)):
        at = sum(1 for c in bar if c.tag in ("print", "attributes"))
        for k, text in enumerate(made):
            bar.insert(at + k, ET.fromstring(text))
    return tree


def _said(tree):
    return ["".join(d.itertext()) or next(d.iter()).find("direction-type")[0].tag
            for d in tree.getroot().iter("direction")]


def test_the_words_beside_the_staff_are_left_off_one_kind_at_a_time():
    assert _said(viewer.without(_texts(), ["tempo"])) == [
        "II. Polka", "sim.", "(h/m/l)", "To toms.", "D.C. al Fine", "A", "dynamics", "dolce"]
    assert _said(viewer.without(_texts(), ["instrument"])) == [
        "Grave", "II. Polka", "Con moto", "sim.", "D.C. al Fine", "A", "dynamics", "dolce", "quarter152"]
    # A player who hides every word still has to know where to go next, and
    # letters and dynamics are not words.
    assert _said(viewer.without(_texts(), viewer.TEXTS)) == [
        "II. Polka", "D.C. al Fine", "A", "dynamics"]
    assert "II. Polka" not in _said(viewer.without(_texts(), ["movement"]))


def test_the_words_that_are_not_tempos_stand_on_the_side_that_is_chosen():
    below = {("".join(d.itertext())): d.get("placement")
             for d in viewer.on_side(_texts(), "below").getroot().iter("direction")}
    assert {below[t] for t in ("sim.", "(h/m/l)", "To toms.", "dolce")} == {"below"}
    assert {below[t] for t in ("Grave", "Con moto", "A", "II. Polka", "quarter152")} == {"above"}
    # two lines of one text are read from the top on either side
    order = _said(viewer.on_side(_texts(), "below"))
    assert order.index("To toms.") < order.index("(h/m/l)")
    order = _said(viewer.on_side(_texts(), "printed"))
    assert order.index("(h/m/l)") < order.index("To toms.")


def test_a_page_is_drawn_without_the_words_and_kept_apart_from_the_one_with_them(signed_in, worker):
    upload(signed_in)
    version = finish(signed_in, worker, _texts(), [])
    page = lambda how="": words(signed_in.get(  # noqa: E731
        f"/api/versions/{version}/view/page/1.svg{how}").text)
    assert "Con moto" in page() and "To toms." in page()
    assert "Con moto" not in page("?hide=tempo") and "To toms." in page("?hide=tempo")
    assert "To toms." in page("?texts=below") and page("?texts=below") != page("?texts=above")
    assert signed_in.get(f"/api/versions/{version}/view/page?texts=left").status_code == 422
    # a kind of words has no place in the head of the page
    assert signed_in.get(f"/api/versions/{version}/view/page?head=tempo.l.1.l").status_code == 422
    assert "Con moto" in signed_in.get(f"/api/versions/{version}/files/score.musicxml").text


# ------------------------------------------- how a multi-bar rest is drawn

def _rests():
    """A bar, a rest of three bars, a bar, a rest of eight, a bar."""
    rest = note("bar", "whole", 16)
    many = lambda n: f"<attributes><measure-style><multiple-rest>{n}</multiple-rest></measure-style></attributes>"  # noqa: E731
    return plain(A, many(3) + rest, rest, rest, A, many(8) + rest, *[rest] * 7, A)


# The rest signs: E4E2 is the sign of two bars, E4E1 of four.
_SIGNS = re.compile(r'href="#E4E[12]')


def test_a_multi_bar_rest_is_a_bar_with_its_number_unless_the_signs_are_chosen():
    """Verovio's own choice drew a rest of two to four bars as the old rest
    signs and a longer one as a bar with its number, so one part had both
    (the owner: "I want the default to be horizontal bar with number")."""
    bar = "".join(viewer.Print.of("page").pages(_rests(), ""))
    signs = "".join(viewer.Print.of("page", reststyle="signs").pages(_rests(), ""))
    assert 'class="multiRest"' in bar and not _SIGNS.search(bar)
    assert _SIGNS.search(signs)
    # the rest of eight is a bar with its number either way
    assert signs.count('class="multiRest"') == bar.count('class="multiRest"') == 2


def _widths(svg: str) -> list[int]:
    """Each bar's staff width on a drawn page, in order."""
    out = []
    for g in re.finditer(r'<g [^>]*class="measure[^"]*"[^>]*>', svg):
        line = re.search(r'<path d="M(\d+) \d+ L(\d+) \d+"', svg[g.end():g.end() + 3000])
        out.append(int(line.group(2)) - int(line.group(1)))
    return out


def test_a_text_inside_a_bar_of_rest_does_not_make_the_bar_narrow():
    """The owner (2026-12-12): "Bar 188 is really small for some reason".  It
    was read with notes and a tempo after the first sixteenth; the notes were
    made a whole-bar rest and the tempo kept its place, after the rest (a
    backup of 900 of 960).  Verovio then drew the bar 518 wide beside rests
    of 2288; with the tempo at the bar's start, all four were 2088."""
    rest = note("bar", "whole", 16)
    tempo = ('<backup><duration>15</duration></backup><direction placement="above"><direction-type>'
             '<words font-weight="bold">Allegro con fuoco.</words></direction-type></direction>')
    music = plain(A, rest, rest + tempo, rest, rest)
    widths = _widths("".join(viewer.Print.of("page").pages(music, "")))
    assert len(widths) == 5 and min(widths[1:]) > 0.8 * max(widths[1:]), widths
    assert ET.tostring(music.getroot()).count(b"<backup>") == 1     # the file is not changed
    moved = viewer.texts_at_rest_start(ET.ElementTree(copy.deepcopy(music.getroot())))
    bar = moved.getroot().find("part").findall("measure")[2]
    assert [c.tag for c in bar if c.tag in ("note", "backup", "direction")] == ["direction", "note"]


def test_the_rest_signs_are_a_print_of_their_own_and_anything_else_is_refused():
    assert viewer.Print.of("page").reststyle == "bar"
    assert viewer.Print.of("page").kind("") == viewer.Print.of("page", reststyle="bar").kind("")
    assert viewer.Print.of("page", reststyle="signs").kind("") != viewer.Print.of("page").kind("")
    with pytest.raises(ValueError):
        viewer.Print.of("page", reststyle="block")


def test_the_rest_signs_are_asked_for_by_address_and_an_old_app_gets_the_bar(signed_in, worker):
    upload(signed_in)
    version = finish(signed_in, worker, _rests(), [])
    page = lambda how="": signed_in.get(f"/api/versions/{version}/view/page/1.svg{how}").text  # noqa: E731
    assert not _SIGNS.search(page())
    assert _SIGNS.search(page("?reststyle=signs"))
    assert signed_in.get(f"/api/versions/{version}/view/page?reststyle=signs").status_code == 200
    assert signed_in.get(f"/api/versions/{version}/view/page?reststyle=church").status_code == 422


# ------------------------------ a name printed once, and a title for the page


NAMED = ('<credit page="1"><credit-type>part name</credit-type>'
         '<credit-words justify="left" valign="top">Part 1</credit-words></credit>')


def test_a_parts_name_that_heads_the_page_is_not_drawn_again_beside_the_first_staff(
        signed_in, worker):
    """The owner's part came up with its six instruments twice on the first
    page, once as the heading and once as the staff's label, where the label
    was as wide as the page and took the first line of music with it."""
    upload(signed_in, title="")
    version = finish(signed_in, worker, two_movements(head=NAMED), [])
    page = lambda how="": words(signed_in.get(  # noqa: E731
        f"/api/versions/{version}/view/page/1.svg{how}").text)
    assert page().count("Part 1") == 1
    # hiding the instrument hides it: the label does not come back in its place
    assert "Part 1" not in page("?hide=part")
    # and the file that is kept still names its part
    kept = signed_in.get(f"/api/versions/{version}/files/score.musicxml").text
    assert "<part-name>Part 1</part-name>" in kept and "print-object" not in kept


SEVERAL = ('<credit page="1"><credit-type>title</credit-type>'
           '<credit-words justify="center" valign="top">A Title</credit-words></credit>'
           '<credit page="1"><credit-type>part name</credit-type>'
           '<credit-words justify="left" valign="top">Glockenspiel, Tam-tam, Bass Drum'
           '</credit-words></credit>')


def test_a_part_name_is_cut_only_where_every_piece_names_an_instrument():
    assert viewer.instruments_of("Glockenspiel, Tam-tam; Bass  Drum,") == [
        "Glockenspiel", "Tam-tam", "Bass Drum"]
    for one in ["Timpani", "Flute 1, 2", "Horn in F, 1", "Percussion (Triangle, Tambourine)", ""]:
        assert viewer.instruments_of(one) == [one]


def test_several_instruments_stand_under_each_other_where_the_player_wants_them_to(
        signed_in, worker):
    upload(signed_in, title="")
    version = finish(signed_in, worker, two_movements(head=SEVERAL), [])
    get = lambda how="": signed_in.get(f"/api/versions/{version}/view/page/1.svg{how}")  # noqa: E731
    whole = "Glockenspiel, Tam-tam, Bass Drum"
    assert whole in words(get().text) and whole in words(get("?instruments=comma").text)
    apart = words(get("?instruments=lines").text)
    assert whole not in apart
    assert apart.index("Glockenspiel") < apart.index("Tam-tam") < apart.index("Bass Drum")
    # hidden, all of them are; placed, they are stacked where the name was put
    assert "Tam-tam" not in words(get("?instruments=lines&hide=part").text)
    placed = viewer.with_head(two_movements(head=SEVERAL), viewer.head_plan("part.r.1.n"), "lines")[1]
    assert [(i["text"], i["column"], i["top"]) for i in placed[0] if i["kind"] == "part"] == [
        ("Glockenspiel", "right", 0.0), ("Tam-tam", "right", 1.0), ("Bass Drum", "right", 2.0)]
    assert get("?instruments=both").status_code == 422
    assert whole in signed_in.get(f"/api/versions/{version}/files/score.musicxml").text


def test_a_label_is_kept_where_the_head_prints_another_name_or_there_are_several_parts():
    other = viewer.one_name(two_movements())               # headed "Timpani in D"
    assert other.getroot().find("part-list/score-part/part-name").get("print-object") is None
    score_of_two = edits.finish(score(A, B, parts=2))
    root = score_of_two.getroot()
    root.insert(0, ET.fromstring(NAMED))
    names = viewer.one_name(score_of_two).getroot().findall("part-list/score-part/part-name")
    assert [n.get("print-object") for n in names] == [None, None]
    # with no credits at all, the name is a heading only where the player placed it
    bare = lambda: plain(A, B)                              # noqa: E731
    assert viewer.one_name(bare()).getroot().find(
        "part-list/score-part/part-name").get("print-object") is None
    placed = viewer.one_name(bare(), viewer.head_plan("part.l.1.n"))
    assert placed.getroot().find("part-list/score-part/part-name").get("print-object") == "no"


def test_a_file_with_no_title_is_drawn_under_the_pieces_name_and_keeps_none(signed_in, worker):
    """A title drawn as artwork was not read and rightly not written, and the
    page then had no title at all."""
    piece = upload(signed_in, title="").json()["piece"]["id"]      # named by its file: "scan"
    version = finish(signed_in, worker, plain(A, B), [])
    page = lambda how="": words(signed_in.get(  # noqa: E731
        f"/api/versions/{version}/view/page/1.svg{how}").text)
    assert "scan" in page()
    assert "scan" not in page("?hide=title")
    assert "scan" in page("?head=title.l.1.l")                      # and it can be placed
    kept = signed_in.get(f"/api/versions/{version}/files/score.musicxml").text
    assert "scan" not in kept and "<credit" not in kept
    # renamed in the library, it is drawn again under the new name
    signed_in.put(f"/api/pieces/{piece}", json={"title": "Night Music"})
    current = signed_in.get(f"/api/pieces/{piece}").json()["current_version_id"]
    assert "Night Music" in words(signed_in.get(f"/api/versions/{current}/view/page/1.svg").text)


def test_the_index_says_when_the_same_pages_are_drawn_another_way(signed_in, worker, monkeypatch):
    """A page is kept by the device for a year under its address.  A better
    drawing of a version already opened was never seen on that device, and
    nor was the new name of a renamed piece (2026-12-02)."""
    from sheeets.server import render

    piece = upload(signed_in, title="").json()["piece"]["id"]
    version = finish(signed_in, worker, plain(A, B), [])
    index = lambda: signed_in.get(f"/api/versions/{version}/view/page")  # noqa: E731
    first = index().json()["drawn"]
    assert first and index().json()["drawn"] == first
    assert "immutable" not in index().headers["cache-control"]
    page = signed_in.get(f"/api/versions/{version}/view/page/1.svg?drawn={first}")
    assert page.status_code == 200 and "immutable" in page.headers["cache-control"]
    signed_in.put(f"/api/pieces/{piece}", json={"title": "Night Music"})
    renamed = index().json()["drawn"]
    monkeypatch.setattr(render, "LAYOUT", "later")
    assert len({first, renamed, index().json()["drawn"]}) == 3


def test_the_index_names_the_drawing_code_as_the_devices_editor_does(read):
    """A device lays a version out by the index it kept only where that was
    made by the code its own editor draws with (`desk.ts`, `indexOf`)."""
    from sheeets.server import render

    client, _, version = read

    index = client.get(f"/api/versions/{version}/view/page").json()
    assert index["by"] == f"{render.LAYOUT}.{viewer.VIEW}"


def test_a_file_that_states_its_title_is_not_given_the_pieces_name():
    stated = viewer.with_title(two_movements(), "scan")
    assert [c.findtext("credit-words") for c in stated.getroot().findall("credit")
            if c.findtext("credit-type") == "title"] == ["Grand Title"]
    alone = viewer.with_title(two_movements(head="<movement-title>Polka</movement-title>"), "scan")
    assert alone.getroot().find("credit") is None


def test_a_title_kept_only_as_the_work_title_is_printed_beside_the_other_credits():
    """Measured on the owner's part, read on the server on 2026-12-02: the
    name given at upload was in the file as its work title, the reader wrote
    credits for the instrument and the composer, and the engraver, which
    draws credits and nothing else once there is one, printed no title."""
    head = ('<work><work-title>Given Name</work-title></work>'
            '<credit page="1"><credit-type>composer</credit-type>'
            '<credit-words justify="right" valign="top">A. Composer</credit-words></credit>')
    drawn = viewer.with_title(two_movements(head=head), "library name")
    assert [c.findtext("credit-words") for c in drawn.getroot().findall("credit")
            if c.findtext("credit-type") == "title"] == ["Given Name"]


def test_a_title_is_given_its_own_line_only_where_a_margin_would_run_through_it():
    long = ('<credit page="1"><credit-type>title</credit-type>'
            '<credit-words justify="center" valign="top">A Title</credit-words></credit>'
            '<credit page="1"><credit-type>part name</credit-type>'
            '<credit-words justify="left" valign="top">Glockenspiel, Percussion, Tam-tam, '
            'Tambourine, Bass Drum, Temple Blocks</credit-words></credit>'
            '<credit page="1"><credit-type>composer</credit-type>'
            '<credit-words justify="right" valign="top">A. Composer</credit-words></credit>')
    rows = [w.get("valign") for w in viewer.head_apart(two_movements(head=long)).getroot()
            .iter("credit-words")]
    assert rows == ["top", "middle", "middle"]
    short = long.replace("Glockenspiel, Percussion, Tam-tam, Tambourine, Bass Drum, "
                         "Temple Blocks", "Timpani")
    assert [w.get("valign") for w in viewer.head_apart(two_movements(head=short)).getroot()
            .iter("credit-words")] == ["top", "top", "top"]


def test_a_bar_that_did_not_fit_its_printed_line_is_not_left_alone_on_the_next():
    """Ten of the 81 systems of the owner's 403-bar part held one stretched
    bar when every printed line break was kept (2026-12-02)."""
    from sheeets.server import render

    bar = "".join("<note><pitch><step>C</step><octave>5</octave></pitch><duration>1</duration>"
                  "<type>16th</type></note>" for _ in range(16))
    bars = "".join(
        f"<measure number='{n}'>" + ("<print new-system='yes'/>" if n in (5, 9) else "")
        + ("<attributes><divisions>4</divisions><time><beats>4</beats><beat-type>4</beat-type>"
           "</time><clef><sign>G</sign><line>2</line></clef></attributes>" if n == 1 else "")
        + bar + "</measure>" for n in range(1, 21))
    music = ("<score-partwise><part-list><score-part id='P1'><part-name/></score-part></part-list>"
             f"<part id='P1'>{bars}</part></score-partwise>")

    def lines(options):
        svg = "".join(render.draw_pages(music, *viewer.PROFILES["page"], options))
        return [part.count('class="measure"') for part in svg.split('class="system"')[1:]]

    as_printed, to_play = lines(None), lines(viewer.LINES)
    assert sum(as_printed) == sum(to_play) == 20
    assert as_printed.count(1) == 2 and to_play.count(1) == 0


def test_the_dashed_line_after_a_hidden_tempo_is_hidden_with_it():
    """An end left alone is drawn from or to the end of the piece."""
    tree = _texts()
    bars = tree.getroot().find("part").findall("measure")
    line = next(d for d in bars[0].findall("direction") if d.get("id") == "text-tempo-1")
    ET.SubElement(ET.SubElement(line, "direction-type"), "dashes", type="start", number="1")
    end = ET.SubElement(bars[1], "direction", id="text-tempo-9", placement="above")
    ET.SubElement(ET.SubElement(end, "direction-type"), "dashes", type="stop", number="1")
    assert len(list(viewer.without(copy.deepcopy(tree), ["expression"]).iter("dashes"))) == 2
    assert list(viewer.without(tree, ["tempo"]).iter("dashes")) == []
    assert "text-tempo-9" not in ET.tostring(tree.getroot(), encoding="unicode")


def test_the_shapes_pages_were_asked_for_in_outlive_a_restart(tmp_path):
    """After a deploy nothing was drawn ahead until each device had asked
    again, and the first to open a piece waited for all of it (2026-12-05)."""
    from sheeets.server.app import create_app
    from sheeets.server.config import Settings
    (tmp_path / "views.json").write_text(json.dumps([{"profile": "s2100x3350", "hide": "part,title"}]), encoding="utf-8")
    asked = create_app(Settings(data=tmp_path)).state.view_asked
    assert [(how.profile, how.hide) for how in asked] == [("s2100x3350", ("part", "title"))]


def _clefs_part(bars: list[tuple[str | None, bool]], rests: dict[int, int] | None = None) -> ET.ElementTree:
    """One staff; each bar (a clef sign it states or None, whether it holds a
    note), and multi-bar rests (first bar: bars)."""
    lines = {"G": "2", "F": "4", "percussion": "2"}
    out = []
    for k, (clef, played) in enumerate(bars):
        attrs = "<divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time>" if k == 0 else ""
        if clef:
            attrs += f"<clef><sign>{clef}</sign><line>{lines[clef]}</line></clef>"
        if k in (rests or {}):
            attrs += f"<measure-style><multiple-rest>{rests[k]}</multiple-rest></measure-style>"
        body = ("<note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration><voice>1</voice></note>"
                if played else "<note><rest measure='yes'/><duration>4</duration><voice>1</voice></note>")
        out.append(f"<measure number='{k + 1}'>" + (f"<attributes>{attrs}</attributes>" if attrs else "")
                   + body + "</measure>")
    return ET.ElementTree(ET.fromstring(
        "<score-partwise version='4.0'><part-list><score-part id='P1'><part-name>Perc.</part-name>"
        "</score-part></part-list><part id='P1'>" + "".join(out) + "</part></score-partwise>"))


def _clefs_drawn(tree: ET.ElementTree) -> list[tuple[int, str]]:
    return [(k, c.findtext("sign")) for k, m in enumerate(tree.getroot().find("part").findall("measure"))
            for c in m.iter("clef")]


def test_a_clef_over_rests_only_and_the_same_clef_after_it_are_not_drawn():
    """The owner, 2026-12-13: a treble clef over another player's bars, now
    rests, and the bass clef after it drawn as a change nobody could see."""
    tree = _clefs_part([("F", True), (None, True), ("G", False), (None, False), ("F", True)])
    assert _clefs_drawn(viewer.clefs_where_seen(tree)) == [(0, "F")]
    assert len(_clefs_drawn(tree)) == 3                     # the file keeps them


def test_a_clef_inside_a_multi_bar_rest_is_not_drawn_and_the_notes_after_keep_the_clef_before():
    """Verovio draws nothing of a bar inside a rest it joins, and placed a
    note after one under the bass clef before it: so the bass clef after
    them is no change."""
    tree = _clefs_part([("F", True), (None, False), ("G", False), (None, False), (None, True), ("F", True)],
                       {1: 3})
    assert _clefs_drawn(viewer.clefs_where_seen(tree)) == [(0, "F")]


def test_a_change_of_clef_with_notes_under_it_is_drawn():
    tree = _clefs_part([("F", True), ("G", False), (None, True), ("F", True), ("percussion", False)])
    assert _clefs_drawn(viewer.clefs_where_seen(tree)) == [(0, "F"), (1, "G"), (3, "F")]
