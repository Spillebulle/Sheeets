"""The history of a piece: its table, the one-time backfill and the paged read.

No engine and no network.  What is held down is that a row once written is
never changed, that a piece read before the history existed reads the same as
one with a live history, and that the words are the same either way.
"""

import re
import sqlite3
from xml.etree import ElementTree as ET
import time
from pathlib import Path

from sheeets.server import auth, events
from sheeets.server.events import bars_named, proofread_line, remark_line, where
from dataclasses import asdict

from sheeets.transcribe import Doubt
from tests.test_dropped_bars import A, B, C, D, lines as line_set, put_in, score as bars_of
from tests.test_edits import FOUR
from tests.test_feedback import doubt, version
from tests.test_instrument_doubts import part as bells_part
from sheeets import instrument_doubts
from tests.test_server_actions import current, finish, music
from tests.test_server_editing import doubt as bar_doubt
from tests.test_server_editing import plain, send, xml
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


# ------------------------------------------- what the routes write as they go


def long_piece(client, worker, doubts=None):
    """A piece read as twenty-four bars of four quarters: (piece, version)."""
    piece = upload(client).json()["piece"]["id"]
    return piece, finish(client, worker, plain(*[FOUR] * 24), doubts or [])


def ops_in_bar(number, count):
    """`count` operations on the bar printed `number`."""
    return [{"op": "move", "part": "P1", "measure": number - 1, "notes": [0], "steps": 1}
            for _ in range(count)]


def history(client, piece):
    return client.get(f"/api/pieces/{piece}/events", params={"limit": 200}).json()["events"]


def save(client, version, ops, **fields):
    return client.post(f"/api/versions/{version}/edits", json={"ops": ops, **fields})


def test_a_batch_names_only_its_own_changes(signed_in, worker):
    piece, v0 = long_piece(signed_in, worker)
    v1 = save(signed_in, v0, ops_in_bar(12, 2), previous=v0, since=0).json()["version"]
    save(signed_in, v0, ops_in_bar(12, 2) + ops_in_bar(14, 1), previous=v1, since=2)
    shown = [e["line"] for e in history(signed_in, piece) if e["kind"] == "edit"]
    assert shown[:2] == ["Saved 1 change in bar 14 as a new version",
                         "Saved 2 changes in bar 12 as a new version"]


def test_a_batch_after_another_devices_save_is_refused_and_stores_nothing(signed_in, worker):
    piece, v0 = long_piece(signed_in, worker)
    other = save(signed_in, v0, ops_in_bar(3, 1)).json()["version"]
    refused = save(signed_in, v0, ops_in_bar(12, 1), previous=v0, since=0)
    assert refused.status_code == 409 and refused.json()["detail"]["moved"] == other
    assert refused.json()["detail"]["message"] == "Another device saved this piece since."
    assert current(signed_in, piece) == other
    assert len(signed_in.get(f"/api/pieces/{piece}/versions").json()) == 2


def test_a_changed_answer_is_a_second_row_and_names_both_answers(signed_in, worker):
    piece, v0 = long_piece(signed_in, worker, [bar_doubt(8, "9")])
    for state in ("right", "right", "wrong"):    # the same again makes no row
        signed_in.put(f"/api/versions/{v0}/doubts/0", json={"state": state})
    shown = [e["line"] for e in history(signed_in, piece) if e["kind"] == "doubt"]
    assert shown == ["Bar 9: answer changed from right to wrong", "Bar 9: answered right"]


def test_a_choice_taken_names_what_was_taken_and_opens_its_version(signed_in, worker):
    piece = upload(signed_in).json()["piece"]["id"]
    tree, other = bars_of([A, B, D], [C, A]), bars_of([A, B, C, D], [C, A])
    listed = [Doubt("bar-length", "bar 2 is short", part="P1", measure=1, number="2")]
    put_in(tree, other, line_set(4, 2), settled=set(), doubts=listed)
    first = finish(signed_in, worker, tree, [asdict(d) for d in listed], second=other)
    index = next(i for i, d in enumerate(signed_in.get(f"/api/versions/{first}").json()["doubts"])
                 if d["take"])
    took = signed_in.post(f"/api/versions/{first}/doubts/{index}/take")
    assert took.status_code == 200, took.text
    top = history(signed_in, piece)[0]
    assert top["kind"] == "doubt" and top["version_id"] == took.json()["version"]
    assert top["line"].split(": took ")[1] == "a bar put in"


def test_a_refused_take_leaves_no_row(signed_in, worker):
    piece, v0 = long_piece(signed_in, worker, [bar_doubt(1, "2")])
    before = len(history(signed_in, piece))
    assert signed_in.post(f"/api/versions/{v0}/doubts/0/take").status_code == 409
    assert len(history(signed_in, piece)) == before


def test_undoing_across_a_batch_is_a_version_that_says_so(signed_in, worker):
    piece, v0 = long_piece(signed_in, worker)
    sent = ops_in_bar(12, 1) + ops_in_bar(13, 1) + ops_in_bar(14, 1)
    v1 = save(signed_in, v0, sent, previous=v0, since=0).json()["version"]
    assert save(signed_in, v0, sent[:1], previous=v1, since=3).status_code == 200
    assert history(signed_in, piece)[0]["line"] == "Undid 2 changes as a new version"


def test_undoing_everything_sent_is_accepted_as_a_version_like_the_base(signed_in, worker):
    piece, v0 = long_piece(signed_in, worker)
    v1 = save(signed_in, v0, ops_in_bar(12, 2), previous=v0, since=0).json()["version"]
    undone = save(signed_in, v0, [], previous=v1, since=2)
    assert undone.status_code == 200, undone.text
    same = lambda v: ET.tostring(music(signed_in, v).getroot())          # noqa: E731
    assert same(undone.json()["version"]) == same(v0)
    top = history(signed_in, piece)[0]
    assert top["line"] == "Undid 2 changes as a new version"
    assert top["version_id"] == undone.json()["version"]
    assert save(signed_in, v0, []).status_code == 422
    assert save(signed_in, v0, [], previous=v0, since=0).status_code == 422


def test_undoing_then_writing_across_a_batch_names_both(signed_in, worker):
    piece, v0 = long_piece(signed_in, worker)
    sent = ops_in_bar(12, 1) + ops_in_bar(13, 1) + ops_in_bar(14, 1)
    v1 = save(signed_in, v0, sent, previous=v0, since=0).json()["version"]
    save(signed_in, v0, sent[:1] + ops_in_bar(20, 3), previous=v1, since=3)
    top = history(signed_in, piece)[0]
    assert top["line"] == "Undid 2 and saved 3 changes in bar 20 as a new version"
    assert len(top["detail"]["said"]) == 3


def test_a_rebased_batch_says_it_went_on_top_of_another_devices_save(signed_in, worker):
    piece, v0 = long_piece(signed_in, worker)
    moved = save(signed_in, v0, ops_in_bar(3, 1)).json()["version"]
    done = save(signed_in, moved, ops_in_bar(12, 2), previous=moved, since=0, base=v0)
    assert done.status_code == 200, done.text
    assert history(signed_in, piece)[0]["line"] == (
        "Saved 2 changes in bar 12 on top of a version saved on another device")


def test_a_rebased_batch_is_made_on_the_other_devices_version_and_keeps_its_change(signed_in, worker):
    piece, v0 = long_piece(signed_in, worker)
    moved = save(signed_in, v0, ops_in_bar(3, 1)).json()["version"]
    done = save(signed_in, moved, ops_in_bar(12, 2), previous=moved, since=0, base=v0).json()["version"]
    assert signed_in.get(f"/api/versions/{done}").json()["parent_id"] == moved
    # bar 3 as the other device left it, under this device's bar 12
    expected = save(signed_in, v0, ops_in_bar(3, 1) + ops_in_bar(12, 2)).json()["version"]
    same = lambda v: ET.tostring(music(signed_in, v).getroot())          # noqa: E731
    assert same(done) == same(expected)


def test_a_rebased_batch_posted_to_its_old_base_is_refused_so_the_other_save_is_not_lost(signed_in, worker):
    """Made on `base` with `previous` = the other device's version, the new
    version would be the old base plus these edits: the other device's save
    would be gone from the current version and nothing would say so."""
    piece, v0 = long_piece(signed_in, worker)
    moved = save(signed_in, v0, ops_in_bar(3, 1)).json()["version"]
    refused = save(signed_in, v0, ops_in_bar(12, 2), previous=moved, since=0, base=v0)
    assert refused.status_code == 422
    assert current(signed_in, piece) == moved


def test_asking_for_a_reading_again_is_in_the_history(signed_in, worker):
    piece, _ = long_piece(signed_in, worker)
    signed_in.post(f"/api/pieces/{piece}/rescan")
    finish(signed_in, worker, plain(*[FOUR] * 24), [])
    signed_in.post(f"/api/pieces/{piece}/rescan", json={"thorough": True})
    shown = [e["line"] for e in history(signed_in, piece) if e["kind"] == "reading"]
    assert shown[:3] == ["Asked for the original to be read again, more thoroughly",
                         "Read by copisteria, checked by audiveris",
                         "Asked for the original to be read again"]
    assert shown[-1] == "Read by copisteria, checked by audiveris"


def test_a_rename_a_detail_and_making_a_version_current_are_in_the_history(signed_in, worker):
    piece, v0 = long_piece(signed_in, worker)
    signed_in.put(f"/api/pieces/{piece}", json={"title": "Radetzky"})
    signed_in.put(f"/api/pieces/{piece}", json={"composer": "Strauss", "arranger": "Me"})
    signed_in.put(f"/api/pieces/{piece}", json={"current_version_id": v0})
    shown = [e["line"] for e in history(signed_in, piece) if e["kind"] == "piece"]
    assert shown[0].startswith("Made the version of ") and shown[0].endswith(" current")
    assert shown[1] == "Changed the details: composer, arranger"
    assert shown[2] == "Renamed to “Radetzky”"


def test_a_piece_made_here_has_nothing_filled_in_twice(signed_in):
    made = signed_in.post("/api/pieces/new", json={
        "title": "March", "instruments": [{"name": "Snare drum", "clefs": ["percussion"]}],
        "bars": 4}).json()
    first = history(signed_in, made["piece"])
    assert [e["line"] for e in first] == ["Begun as an empty piece"]
    assert history(signed_in, made["piece"]) == first
    assert not first[0]["backfilled"]


def test_a_piece_that_existed_before_the_history_gets_no_copy_of_a_live_act(signed_in, worker):
    # `fill` runs before `record`: were it to run after the answer was stored,
    # the backfill would list that same answer a second time.
    piece, v0 = long_piece(signed_in, worker, [bar_doubt(8, "9")])
    forget_events(signed_in)
    signed_in.put(f"/api/versions/{v0}/doubts/0", json={"state": "wrong"})
    shown = history(signed_in, piece)
    assert [e["line"] for e in shown if e["kind"] == "doubt"] == ["Bar 9: answered wrong"]
    assert [e["backfilled"] for e in shown if e["kind"] == "reading"] == [True]
    assert signed_in.get(f"/api/pieces/{piece}/events").json()["events"] == shown[:50]


def test_a_piece_with_an_earlier_sent_row_backfills_the_line(signed_in, worker):
    piece, _ = read_piece(signed_in, worker)
    assert signed_in.post(f"/api/pieces/{piece}/feedback/send", json={}).status_code == 200
    forget_events(signed_in)
    sent = [e for e in history(signed_in, piece) if e["line"] == events.SENT]
    assert len(sent) == 1 and sent[0]["backfilled"] and sent[0]["kind"] == "piece"


def test_a_piece_whose_history_is_filled_without_a_store_is_refused(signed_in, worker):
    piece, v0 = read_piece(signed_in, worker)
    signed_in.put(f"/api/versions/{v0}/doubts/0", json={"state": "wrong"})
    forget_events(signed_in)
    with signed_in.app.state.store.db() as db:
        try:
            events.fill(db, piece)
        except TypeError:
            return
    raise AssertionError("fill without a store was allowed")


def test_a_batch_that_repeats_what_was_sent_makes_no_version_and_no_row(signed_in, worker):
    piece, v0 = long_piece(signed_in, worker)
    sent = ops_in_bar(12, 2)
    v1 = save(signed_in, v0, sent, previous=v0, since=0).json()["version"]
    before = history(signed_in, piece)
    again = save(signed_in, v0, sent, previous=v1, since=2)
    assert again.status_code == 200 and again.json()["version"] == v1
    assert history(signed_in, piece) == before
    assert len(signed_in.get(f"/api/pieces/{piece}/versions").json()) == 2


def test_a_batch_sent_again_after_its_answer_was_lost_is_answered_with_the_version_it_made(
        signed_in, worker):
    """The answer to a batch can be lost after the server made its version; the
    app sends the same body again, still following the old version.  It was
    refused as another device's save, and putting "mine on top" applied every
    operation that adds something a second time."""
    piece, v0 = long_piece(signed_in, worker)
    sent = ops_in_bar(12, 2)
    v1 = save(signed_in, v0, sent, previous=v0, since=0)
    before = history(signed_in, piece)
    again = save(signed_in, v0, sent, previous=v0, since=0)
    assert again.status_code == 200, again.text
    assert again.json()["version"] == v1.json()["version"]
    assert again.json()["bars"] == v1.json()["bars"] and again.json()["said"] == v1.json()["said"]
    assert history(signed_in, piece) == before
    assert len(signed_in.get(f"/api/pieces/{piece}/versions").json()) == 2
    # and the next batch in the chain, lost the same way
    more = sent + ops_in_bar(14, 1)
    v2 = save(signed_in, v0, more, previous=v1.json()["version"], since=2).json()["version"]
    repeat = save(signed_in, v0, more, previous=v1.json()["version"], since=2)
    assert repeat.status_code == 200 and repeat.json()["version"] == v2
    assert len(signed_in.get(f"/api/pieces/{piece}/versions").json()) == 3


def test_a_different_batch_on_the_old_version_is_still_refused(signed_in, worker):
    piece, v0 = long_piece(signed_in, worker)
    v1 = save(signed_in, v0, ops_in_bar(12, 2), previous=v0, since=0).json()["version"]
    refused = save(signed_in, v0, ops_in_bar(12, 1), previous=v0, since=0)
    assert refused.status_code == 409 and refused.json()["detail"]["moved"] == v1


def test_a_backfilled_and_a_live_imported_version_say_the_same(signed_in, worker):
    piece, v0 = long_piece(signed_in, worker)
    fixed = xml(plain(*[FOUR] * 24))
    made = send(signed_in, f"/api/pieces/{piece}/versions/import", "fixed.musicxml", fixed)
    assert made.status_code == 200, made.text
    live = [(e["kind"], e["line"]) for e in history(signed_in, piece)
            if e["version_id"] == made.json()["version"]]
    forget_events(signed_in)
    filled = [(e["kind"], e["line"]) for e in history(signed_in, piece)
              if e["version_id"] == made.json()["version"]]
    assert live == filled == [("edit", "Imported fixed.musicxml as a new version")]
    fresh = send(signed_in, "/api/pieces/import", "tune.musicxml", fixed).json()["piece"]
    liveone = [(e["kind"], e["line"]) for e in history(signed_in, fresh)]
    forget_events(signed_in)
    assert liveone == [(e["kind"], e["line"]) for e in history(signed_in, fresh)] == [
        ("piece", "Imported from tune.musicxml")]


def test_a_missing_instrument_is_refused_and_a_chosen_one_is_named(signed_in, worker):
    piece = upload(signed_in).json()["piece"]["id"]
    tree = bells_part((1, "To Bells"))
    first = finish(signed_in, worker, tree, instrument_doubts.written(tree))
    url = f"/api/versions/{first}/doubts/0/take"
    assert signed_in.post(url).status_code == 422
    assert signed_in.post(url, json={}).status_code == 422
    before = len(history(signed_in, piece))
    assert signed_in.post(url, json={"instrument": "kazoo"}).status_code == 409
    assert len(history(signed_in, piece)) == before
    made = signed_in.post(url, json={"instrument": "chimes"})
    top = history(signed_in, piece)[0]
    assert top["version_id"] == made.json()["version"]
    assert top["line"].endswith(": chose the instrument Tubular bells")


def test_a_rename_to_the_same_title_and_the_current_version_again_write_no_row(signed_in, worker):
    piece, v0 = long_piece(signed_in, worker)
    title = signed_in.get(f"/api/pieces/{piece}").json()["title"]
    signed_in.put(f"/api/pieces/{piece}", json={"title": f"  {title} "})
    # the file's title may differ from the library's, and then a version is made and says so
    assert not [e for e in history(signed_in, piece) if e["line"].startswith("Renamed")]
    before = len(history(signed_in, piece))
    signed_in.put(f"/api/pieces/{piece}", json={"current_version_id": current(signed_in, piece)})
    assert len(history(signed_in, piece)) == before


def test_a_version_made_from_details_the_reading_lacks_is_in_the_history(signed_in, worker):
    piece, v0 = long_piece(signed_in, worker)
    with sqlite3.connect(signed_in.app.state.store.path) as db:     # stale against the reading
        db.execute("UPDATE pieces SET title = 'Stale title' WHERE id = ?", (piece,))
    before = len(signed_in.get(f"/api/pieces/{piece}/versions").json())
    made = signed_in.put(f"/api/pieces/{piece}", json={"title": "Stale title"}).json()
    assert made["version"] and made["version"] == current(signed_in, piece)
    assert len(signed_in.get(f"/api/pieces/{piece}/versions").json()) == before + 1
    top = history(signed_in, piece)[0]
    assert (top["kind"], top["line"], top["version_id"]) == (
        "piece", "Wrote the piece's details into the reading", made["version"])


def drawn(ident, label, page=2):
    return {"op": "action", "action": {"id": ident, "kind": "pen", "label": label,
                                       "surface": "score", "page": page, "added": [],
                                       "removed": []}}


def test_proofreading_marks_and_remarks_each_appear_once_with_their_words(signed_in, worker):
    piece, v0 = long_piece(signed_in, worker)
    signed_in.post(f"/api/versions/{v0}/proofread", json={"part": "P1", "first": 0, "last": 23})
    remark = signed_in.post(f"/api/versions/{v0}/remarks", json={
        "kind": "wrong", "part": "P1", "measure": 11}).json()
    signed_in.delete(f"/api/remarks/{remark['id']}")
    shown = [e["line"] for e in history(signed_in, piece) if e["kind"] == "proofread"]
    assert shown == ["Took back: Bar 12: marked wrong", "Bar 12: marked wrong",
                     "Marked bars 1-24 proofread"]
    signed_in.delete(f"/api/remarks/{remark['id']}")       # already taken back: no second row
    assert len([e for e in history(signed_in, piece) if e["kind"] == "proofread"]) == 3


def test_a_remark_sent_twice_is_one_row_and_the_whole_piece_is_named(signed_in, worker):
    piece, v0 = long_piece(signed_in, worker)
    body = {"id": "remark-one", "kind": "note", "text": "Check this", "page": 1}
    for _ in range(2):
        signed_in.post(f"/api/versions/{v0}/remarks", json=body)
    signed_in.post(f"/api/versions/{v0}/proofread", json={})
    shown = [e["line"] for e in history(signed_in, piece) if e["kind"] == "proofread"]
    assert shown == ["Marked the whole piece proofread", "Page 1: note “Check this”"]


def test_a_bar_is_named_by_its_printed_number_in_proofreading_as_in_doubts(signed_in, worker):
    # a pickup: the printed numbers start at 0, so stored bar 12 is printed 12
    tree = plain(*[FOUR] * 24)
    for i, bar in enumerate(tree.getroot().iter("measure")):
        bar.set("number", str(i))
    piece = upload(signed_in).json()["piece"]["id"]
    v0 = finish(signed_in, worker, tree, [bar_doubt(12, "12")])
    signed_in.put(f"/api/versions/{v0}/doubts/0", json={"state": "wrong"})
    signed_in.post(f"/api/versions/{v0}/remarks", json={"kind": "wrong", "part": "P1",
                                                        "measure": 12})
    signed_in.post(f"/api/versions/{v0}/proofread", json={"part": "P1", "first": 12, "last": 12})
    shown = [e["line"] for e in history(signed_in, piece)]
    assert {l.split(":")[0] for l in shown if l.startswith("Bar ")} == {"Bar 12"}
    assert "Marked bar 12 proofread" in shown


def test_a_backfilled_and_a_live_proofread_mark_and_remark_give_the_same_line(signed_in, worker):
    piece, v0 = long_piece(signed_in, worker)
    signed_in.post(f"/api/versions/{v0}/proofread", json={"part": "P1", "first": 2, "last": 5})
    signed_in.post(f"/api/versions/{v0}/remarks", json={"kind": "missing", "what": "roll",
                                                        "part": "P1", "measure": 7})
    live = sorted(e["line"] for e in history(signed_in, piece) if e["kind"] == "proofread")
    forget_events(signed_in)
    back = history(signed_in, piece)
    assert sorted(e["line"] for e in back if e["kind"] == "proofread") == live
    assert all(e["backfilled"] for e in back if e["kind"] == "proofread")


def test_proofreading_on_a_piece_older_than_its_history_lists_each_act_once(signed_in, worker):
    piece, v0 = long_piece(signed_in, worker)
    signed_in.post(f"/api/versions/{v0}/proofread", json={"part": "P1", "first": 0, "last": 1})
    forget_events(signed_in)
    signed_in.post(f"/api/versions/{v0}/proofread", json={"part": "P1", "first": 2, "last": 3})
    shown = [e["line"] for e in history(signed_in, piece) if e["kind"] == "proofread"]
    assert sorted(shown) == ["Marked bars 1-2 proofread", "Marked bars 3-4 proofread"]


def test_undoing_a_marking_is_a_row_of_its_own(signed_in, worker):
    piece, _ = read_piece(signed_in, worker)
    url = f"/api/pieces/{piece}/annotations"
    signed_in.post(url, json={"ops": [drawn("action-one", "Pen stroke")]})
    for state in ("undone", "undone", "done", "dropped"):
        signed_in.post(url, json={"ops": [{"op": "state", "id": "action-one", "state": state}]})
    rows = [e for e in history(signed_in, piece) if e["kind"] == "drawing"
            and not e["id"].startswith("a-")]
    assert [e["line"] for e in rows] == ["Did again: Pen stroke", "Undid: Pen stroke"]
    assert all(not e["backfilled"] for e in rows)


def test_sending_to_the_developers_is_in_the_history(signed_in, worker):
    piece, _ = read_piece(signed_in, worker)
    sent = signed_in.post(f"/api/pieces/{piece}/feedback/send", json={}).json()
    signed_in.delete(f"/api/feedback/sent/{sent['id']}")
    signed_in.delete(f"/api/feedback/sent/{sent['id']}")
    rows = [e for e in history(signed_in, piece) if e["kind"] == "piece"
            and e["line"] in (events.SENT, events.UNSENT)]
    assert [e["line"] for e in rows] == [events.UNSENT, events.SENT]
    forget_events(signed_in)
    signed_in.post(f"/api/pieces/{piece}/feedback/send", json={})
    assert [e["line"] for e in history(signed_in, piece) if e["line"] == events.SENT] == \
        [events.SENT]


def test_marking_the_same_bars_twice_is_one_row_and_taking_back_unmarked_bars_is_none(
        signed_in, worker):
    piece, v0 = long_piece(signed_in, worker)
    mark = {"part": "P1", "first": 0, "last": 23}
    never = {"part": "P1", "first": 0, "last": 3, "state": "not"}
    signed_in.post(f"/api/versions/{v0}/proofread", json=never)
    signed_in.post(f"/api/versions/{v0}/proofread", json=mark)
    signed_in.post(f"/api/versions/{v0}/proofread", json=mark)
    signed_in.post(f"/api/versions/{v0}/proofread", json={**mark, "first": 2, "last": 5})
    shown = [e["line"] for e in history(signed_in, piece) if e["kind"] == "proofread"]
    assert shown == ["Marked bars 1-24 proofread"]
    signed_in.post(f"/api/versions/{v0}/proofread", json=never)
    signed_in.post(f"/api/versions/{v0}/proofread", json=never)
    shown = [e["line"] for e in history(signed_in, piece) if e["kind"] == "proofread"]
    assert shown == ["Took back the proofread mark on bars 1-4", "Marked bars 1-24 proofread"]


def test_marking_a_partly_marked_range_is_recorded(signed_in, worker):
    piece, v0 = long_piece(signed_in, worker)
    signed_in.post(f"/api/versions/{v0}/proofread", json={"part": "P1", "first": 0, "last": 3})
    signed_in.post(f"/api/versions/{v0}/proofread", json={"part": "P1", "first": 2, "last": 7})
    shown = [e["line"] for e in history(signed_in, piece) if e["kind"] == "proofread"]
    assert shown == ["Marked bars 3-8 proofread", "Marked bars 1-4 proofread"]
