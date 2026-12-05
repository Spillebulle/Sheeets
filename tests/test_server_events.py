"""The history of a piece: its table, the one-time backfill and the paged read.

No engine and no network.  What is held down is that a row once written is
never changed, that a piece read before the history existed reads the same as
one with a live history, and that the words are the same either way.
"""

import re
import sqlite3
import time
from pathlib import Path

from sheeets.server import auth, events
from sheeets.server.events import bars_named, proofread_line, remark_line, where
from tests.test_feedback import doubt, version
from tests.test_server_actions import finish
from tests.test_server_api import (client, settings, signed_in, upload,  # noqa: F401
                                   worker)


def read_piece(client, worker, doubts=None):
    """A piece uploaded and read: (piece id, version id)."""
    piece = upload(client).json()["piece"]["id"]
    listed = [doubt(1), doubt(2)] if doubts is None else doubts
    return piece, finish(client, worker, version("CDEF", "GGGG", "CCCC"), listed)


def forget_events(client):
    """As if the piece had been read before the history existed."""
    with sqlite3.connect(client.app.state.store.path) as db:
        db.execute("DELETE FROM piece_events")
        db.execute("DELETE FROM piece_events_filled")


def lines(client, piece, **params):
    return [e["line"] for e in client.get(f"/api/pieces/{piece}/events", params=params)
            .json()["events"]]


def test_a_piece_read_before_the_history_existed_is_filled_in_once(signed_in, worker):
    piece, made = read_piece(signed_in, worker)
    signed_in.put(f"/api/versions/{made}/doubts/0", json={"state": "wrong"})
    forget_events(signed_in)
    first, again = (signed_in.get(f"/api/pieces/{piece}/events").json()["events"]
                    for _ in range(2))
    assert [e["line"] for e in first] == [e["line"] for e in again]
    assert any(e["line"].endswith("answer as it stands: wrong") and e["backfilled"]
               for e in first)
    assert any(e["kind"] == "reading" and e["version_id"] == made for e in first)


def test_a_backfilled_proofread_mark_and_remark_say_it_in_the_live_words(signed_in, worker):
    piece, made = read_piece(signed_in, worker)
    signed_in.post(f"/api/versions/{made}/proofread", json={"first": 0, "last": 1})
    gone = signed_in.post(f"/api/versions/{made}/remarks", json={
        "kind": "missing", "what": "roll", "part": "P1", "measure": 2, "number": "3"}).json()
    signed_in.post(f"/api/versions/{made}/remarks", json={
        "kind": "wrong", "part": "P1", "measure": 0})
    signed_in.delete(f"/api/remarks/{gone['id']}")
    forget_events(signed_in)
    shown = lines(signed_in, piece)
    assert "Marked bars 1-2 proofread" in shown
    assert "Bar 1: marked wrong" in shown
    assert "Bar 3: missing roll (since taken back)" in shown


def test_the_history_is_newest_first_and_paged_by_its_cursor(signed_in, worker):
    piece, _ = read_piece(signed_in, worker)
    store = signed_in.app.state.store
    base = time.time() + 1000
    with store.db() as db:
        for i in range(120):
            events.record(db, piece, None, "edit", f"row {i}")
            db.execute("UPDATE piece_events SET at = ? WHERE line = ?",
                       (base + i, f"row {i}"))
    one = signed_in.get(f"/api/pieces/{piece}/events").json()
    assert len(one["events"]) == 50 and one["events"][0]["line"] == "row 119"
    assert one["next"]
    two = signed_in.get(f"/api/pieces/{piece}/events", params={"before": one["next"]}).json()
    assert two["events"][0]["line"] == "row 69"
    assert not {e["id"] for e in one["events"]} & {e["id"] for e in two["events"]}
    everything = signed_in.get(f"/api/pieces/{piece}/events", params={"limit": 5000}).json()
    assert len(everything["events"]) == 121 and everything["next"] is None
    short = signed_in.get(f"/api/pieces/{piece}/events", params={"limit": 3}).json()
    assert [e["line"] for e in short["events"]] == ["row 119", "row 118", "row 117"]


def test_a_kind_filter_shows_only_that_kind(signed_in, worker):
    piece, made = read_piece(signed_in, worker)
    signed_in.put(f"/api/versions/{made}/doubts/0", json={"state": "right"})
    forget_events(signed_in)
    only = signed_in.get(f"/api/pieces/{piece}/events", params={"kind": "doubt"}).json()
    assert only["events"] and {e["kind"] for e in only["events"]} == {"doubt"}
    assert signed_in.get(f"/api/pieces/{piece}/events",
                         params={"kind": "nonsense"}).status_code == 422


def test_markings_are_read_from_their_own_history(signed_in, worker):
    piece, _ = read_piece(signed_in, worker)
    action = {"id": "action-01", "kind": "pen", "label": "Pen stroke", "surface": "score",
              "page": 2, "added": [], "removed": []}
    signed_in.post(f"/api/pieces/{piece}/annotations", json={"ops": [
        {"op": "action", "action": action},
        {"op": "action", "action": {**action, "id": "action-02", "label": "Gone"}},
        {"op": "state", "id": "action-02", "state": "dropped"}]})
    shown = signed_in.get(f"/api/pieces/{piece}/events", params={"kind": "drawing"}).json()
    assert [(e["id"], e["line"], e["device"]) for e in shown["events"]] == [
        ("a-action-01", "Pen stroke on page 2", "laptop")]


def test_nothing_updates_or_deletes_a_history_row():
    # word boundaries: the filled marker `piece_events_filled` is not a history row
    for path in Path("src/sheeets/server").glob("*.py"):
        found = re.findall(r"\b(DELETE FROM|UPDATE) piece_events\b",
                           path.read_text(encoding="utf-8"))
        assert found == (["DELETE FROM"] if path.name == "events.py" else [])


def test_the_words_name_bars_by_their_printed_numbers():
    assert bars_named([497, 496]) == "bars 496-497" and bars_named([12]) == "bar 12"
    assert bars_named([]) == ""
    assert proofread_line([1, 2, 3], "proofread") == "Marked bars 1-3 proofread"
    assert proofread_line([12], "not") == "Took back the proofread mark on bar 12"
    assert proofread_line(None, "proofread") == "Marked the whole piece proofread"
    assert where(number=None, measure=4) == "Bar 5" and where(page=2) == "Page 2"
    assert where() == "The whole piece" and where(number=12, measure=4) == "Bar 12"
    assert remark_line("note", "Bar 2", text="x" * 90) == f"Bar 2: note “{'x' * 60}”"
    assert events.withdrawn_line("Bar 2: marked wrong") == "Took back: Bar 2: marked wrong"


def test_a_bar_without_a_printed_number_is_named_by_its_place(tmp_path):
    file = tmp_path / "s.musicxml"
    file.write_text('<score-partwise><part id="P1"><measure number="7"/><measure number="X1"/>'
                    "</part></score-partwise>", encoding="utf-8")
    assert events.printed_numbers(file, "P1", 0, 1) == [7, 2]


def test_deleting_a_piece_deletes_its_history(signed_in, worker):
    piece, _ = read_piece(signed_in, worker)
    other, _ = read_piece(signed_in, worker)
    lines(signed_in, piece), lines(signed_in, other)
    assert signed_in.delete(f"/api/pieces/{piece}").status_code == 204
    with sqlite3.connect(signed_in.app.state.store.path) as db:
        left = {r[0] for r in db.execute("SELECT DISTINCT piece_id FROM piece_events")}
        marked = {r[0] for r in db.execute("SELECT piece_id FROM piece_events_filled")}
    assert left == {other} and marked == {other}


def test_another_accounts_piece_has_no_history_to_read(signed_in, worker):
    piece, _ = read_piece(signed_in, worker)
    store = signed_in.app.state.store
    with store.db() as db:
        db.execute("INSERT INTO accounts (id, name, password_hash, created) "
                   "VALUES ('b', 'you', 'x', 0)")
    stranger = auth.new_token(store, "b", "phone")
    answer = signed_in.get(f"/api/pieces/{piece}/events",
                           headers={"Authorization": f"Bearer {stranger}"})
    assert answer.status_code == 404
