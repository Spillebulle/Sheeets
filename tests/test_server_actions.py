"""The offers a reading carries, taken on a person's choice through the API.

No engine: the files, the sidecars and the page's reading are built here, the
sidecars by the same functions the ingest lists the offers with.  Every action
is a new version; one that is refused leaves the piece as it was.
"""

import copy
import json
from dataclasses import asdict
from fractions import Fraction as F
from xml.etree import ElementTree as ET

from sheeets import dropped_bars, notes, repeat_signs, rhythm
from sheeets.transcribe import Doubt
from tests import test_rhythm as r
from tests.test_dropped_bars import A, B, C, D, every, lines, put_in, score
from tests.test_server_api import (client, settings, signed_in, upload,  # noqa: F401
                                   worker)


def text(tree):
    return ET.tostring(tree.getroot(), encoding="unicode")


def finish(client, worker, music, doubts, second=None, readings=None, pages=None,
           again=None):
    """A worker's result for the piece waiting: the version's id."""
    job = client.post("/api/worker/claim", headers=worker).json()["job"]["id"]
    report = {"doubts": doubts, "measures": len(list(music.getroot().iter("measure"))),
              "pages": pages or [{"page": 1, "first_measure": 0, "parts": 1, "readings": 1,
                                  "measures": len(list(music.getroot().iter("measure")))}]}
    files = {"musicxml": ("score.musicxml", text(music).encode(), "application/xml"),
             "doubts": ("score.doubts.json", json.dumps(report).encode(), "application/json"),
             "provenance": ("provenance.json", b'{"engines": "copisteria, checked by audiveris"}',
                            "application/json")}
    if second is not None:
        files["second"] = ("second.musicxml", text(second).encode(), "application/xml")
    if again is not None:
        files["again"] = ("again.musicxml", text(again).encode(), "application/xml")
    if readings is not None:
        files["page_readings"] = ("page-readings.json", json.dumps(readings).encode(),
                                  "application/json")
    done = client.post(f"/api/worker/jobs/{job}/result", headers=worker, files=files)
    assert done.status_code == 200, done.text
    return done.json()["id"]


def shown(client, version):
    return client.get(f"/api/versions/{version}").json()


def music(client, version):
    return ET.ElementTree(ET.fromstring(
        client.get(f"/api/versions/{version}/files/score.musicxml").content))


def sidecar(client, version):
    return client.get(f"/api/versions/{version}/files/doubts.json").json()


def numbers(tree):
    return [m.get("number") for m in tree.getroot().iter("measure")]


def pitches(tree):
    return [[e.pitch for e in bar.notes] for bar in notes.staves(tree)[0].bars]


def current(client, piece):
    return client.get(f"/api/pieces/{piece}").json()["current_version_id"]


# ------------------------------------------------- a bar put in and taken out


def a_bar_short():
    """The file a bar short in the middle, the second engine's with it, and a
    sidecar that offers the bar between a doubt before it and one after."""
    tree, other = score([A, B, D], [C, A]), score([A, B, C, D], [C, A])
    doubts = [Doubt("bar-length", "bar 2 is short", part="P1", measure=1, number="2"),
              Doubt("bar-length", "bar 4 is short", part="P1", measure=3, number="4")]
    put_in(tree, other, lines(4, 2), settled=every(other) - {("P1", 2)}, doubts=doubts)
    return tree, other, [asdict(d) for d in doubts]


def test_an_offered_bar_goes_in_and_comes_out_and_the_doubts_stay_on_their_bars(
        signed_in, worker):
    piece = upload(signed_in).json()["piece"]["id"]
    tree, other, doubts = a_bar_short()
    first = finish(signed_in, worker, tree, doubts, second=other)
    listed = shown(signed_in, first)["doubts"]
    assert [d["take"] for d in listed] == [None, None, "put-bar-in"]
    assert [d["can_take"] for d in listed] == [False, False, True]
    signed_in.put(f"/api/versions/{first}/doubts/0", json={"state": "wrong"})

    put = signed_in.post(f"/api/versions/{first}/doubts/2/take")
    assert put.status_code == 200, put.text
    second = put.json()["version"]
    assert "bar 3" in put.json()["said"] and current(signed_in, piece) == second
    assert numbers(music(signed_in, second)) == list("123456")
    assert pitches(music(signed_in, second)) == pitches(other)
    now = shown(signed_in, second)["doubts"]
    assert [(d["measure"], d["number"]) for d in now] == [(1, "2"), (4, "5"), (2, "3"), (2, "3")]
    assert [d["detail"] for d in now[:2]] == ["bar 2 is short", "bar 5 is short"]
    assert [d["state"] for d in now] == ["wrong", "open", "taken", "open"]
    assert [d["take"] for d in now] == [None, None, None, "take-bar-out"]
    assert "you chose" in now[2]["resolved"]
    stored = sidecar(signed_in, second)
    assert stored["measures"] == 6 and stored["pages"][0]["measures"] == 6
    # the version before is as it was
    assert numbers(music(signed_in, first)) == list("12345")
    assert [(d["measure"], d["number"]) for d in shown(signed_in, first)["doubts"][:2]] == [
        (1, "2"), (3, "4")]

    out = signed_in.post(f"/api/versions/{second}/doubts/3/take")
    assert out.status_code == 200, out.text
    third = out.json()["version"]
    assert numbers(music(signed_in, third)) == list("12345")
    assert pitches(music(signed_in, third)) == pitches(tree)
    back = shown(signed_in, third)["doubts"]
    assert [(d["measure"], d["number"]) for d in back] == [
        (1, "2"), (3, "4"), (None, None), (None, None)]
    assert [d["detail"] for d in back[:2]] == ["bar 2 is short", "bar 4 is short"]
    assert [d["state"] for d in back] == ["wrong", "open", "taken", "taken"]
    assert all(d["take"] is None for d in back)
    assert sidecar(signed_in, third)["pages"][0]["measures"] == 5

    # neither can be done a second time: nothing is made and the piece stays
    for index in (2, 3):
        refused = signed_in.post(f"/api/versions/{third}/doubts/{index}/take")
        assert refused.status_code == 409, refused.text
    assert current(signed_in, piece) == third


def test_a_bar_the_ingest_put_in_is_taken_out_on_a_choice(signed_in, worker):
    upload(signed_in)
    tree, other = score([A, B, D], [C, A]), score([A, B, C, D], [C, A])
    doubts = [Doubt("bar-length", "after", part="P1", measure=3, number="4")]
    put_in(tree, other, lines(4, 2), doubts=doubts)
    first = finish(signed_in, worker, tree, [asdict(d) for d in doubts])   # no second reading
    listed = shown(signed_in, first)["doubts"]
    assert [(d["kind"], d["take"]) for d in listed] == [
        ("bar-length", None), ("bar-put-in", "take-bar-out")]
    out = signed_in.post(f"/api/versions/{first}/doubts/1/take")
    assert out.status_code == 200, out.text
    fresh = out.json()["version"]
    assert numbers(music(signed_in, fresh)) == list("12345")
    assert [(d["measure"], d["number"]) for d in shown(signed_in, fresh)["doubts"]] == [
        (3, "4"), (None, None)]


def test_a_bar_changed_since_it_was_put_in_is_not_taken_out(signed_in, worker):
    piece = upload(signed_in).json()["piece"]["id"]
    tree, other = score([A, B, D], [C, A]), score([A, B, C, D], [C, A])
    doubts = []
    put_in(tree, other, lines(4, 2), doubts=doubts)
    tree.getroot().find("part").findall("measure")[2].find("note/pitch/step").text = "B"
    first = finish(signed_in, worker, tree, [asdict(d) for d in doubts])
    refused = signed_in.post(f"/api/versions/{first}/doubts/0/take")
    assert refused.status_code == 409 and "changed" in refused.json()["detail"]
    assert current(signed_in, piece) == first
    assert len(signed_in.get(f"/api/pieces/{piece}").json()["versions"]) == 1


def test_an_offered_bar_needs_the_second_reading(signed_in, worker):
    upload(signed_in)
    tree, _other, doubts = a_bar_short()
    first = finish(signed_in, worker, tree, doubts)
    assert shown(signed_in, first)["doubts"][2]["can_take"] is False
    refused = signed_in.post(f"/api/versions/{first}/doubts/2/take")
    assert refused.status_code == 409 and "second engine" in refused.json()["detail"]


def test_a_doubt_whose_bar_has_moved_is_refused(signed_in, worker):
    """A sidecar whose indexes are stale: the doubt names a bar by index that
    does not carry the number it was listed with."""
    piece = upload(signed_in).json()["piece"]["id"]
    tree, other, doubts = a_bar_short()
    doubts[2]["measure"] = 1
    first = finish(signed_in, worker, tree, doubts, second=other)
    refused = signed_in.post(f"/api/versions/{first}/doubts/2/take")
    assert refused.status_code == 409 and "moved" in refused.json()["detail"]
    assert current(signed_in, piece) == first


# -------------------------------------------------------- the bar before again


def an_empty_bar():
    tree = score([A, B, "", C])
    pages = [type("Span", (), {"page": 1, "first_measure": 0, "measures": 4})()]
    doubts = repeat_signs.unread_doubts(tree, pages, {(0, 2): repeat_signs.Sign("mRpt", 0.9, True)})
    return tree, doubts


def test_an_empty_bar_is_written_out_as_the_bar_before_on_a_choice(signed_in, worker):
    piece = upload(signed_in).json()["piece"]["id"]
    tree, doubts = an_empty_bar()
    assert doubts[0]["suggestions"][0].startswith("repeat the previous bar (bar 2)")
    first = finish(signed_in, worker, tree, doubts)
    assert shown(signed_in, first)["doubts"][0]["take"] == "repeat-previous-bar"
    done = signed_in.post(f"/api/versions/{first}/doubts/0/take")
    assert done.status_code == 200, done.text
    fresh = done.json()["version"]
    held = pitches(music(signed_in, fresh))
    assert held[2] == held[1] != [] and numbers(music(signed_in, fresh)) == list("1234")
    now = shown(signed_in, fresh)["doubts"][0]
    assert now["state"] == "taken" and "you chose" in now["resolved"] and now["take"] is None
    assert signed_in.post(f"/api/versions/{fresh}/doubts/0/take").status_code == 409
    assert current(signed_in, piece) == fresh


def test_a_bar_that_is_no_longer_empty_is_not_written_over(signed_in, worker):
    piece = upload(signed_in).json()["piece"]["id"]
    tree, doubts = an_empty_bar()
    first = finish(signed_in, worker, score([A, B, D, C]), doubts)
    refused = signed_in.post(f"/api/versions/{first}/doubts/0/take")
    assert refused.status_code == 409 and "empty" in refused.json()["detail"]
    assert current(signed_in, piece) == first


# ------------------------------------------------------ the rhythm as printed


def a_rhythm_offered():
    """Two bars alike, six notes each, whose heads spell a triplet and three
    quarters; the file has them otherwise, and the sidecar offers bar 2."""
    tokens = [r._figure(r.STEP)] + r._run(3) + [r._head(3 * r.STEP + k * r.STEP, "quarter")
                                                 for k in range(3)]
    bar = "".join(r._note() for _ in range(3)) \
        + "".join(r._note(value="quarter", duration=2) for _ in range(3))
    tree = r._score(bar, bar)
    reading = r._reading([tokens, copy.deepcopy(tokens)])
    doubt = {"kind": rhythm.KIND, "detail": "the heads spell another rhythm", "page": 1,
             "part": "P1", "staff": None, "measure": 1, "number": "2",
             "suggestions": ["as the heads stand: …"], "resolved": ""}
    return tree, {"1": reading}, [doubt]


def test_the_rhythm_the_page_spells_is_written_on_a_choice(signed_in, worker):
    piece = upload(signed_in).json()["piece"]["id"]
    tree, readings, doubts = a_rhythm_offered()
    first = finish(signed_in, worker, tree, doubts, readings=readings)
    assert shown(signed_in, first)["doubts"][0]["take"] == "rhythm-as-printed"
    done = signed_in.post(f"/api/versions/{first}/doubts/0/take")
    assert done.status_code == 200, done.text
    fresh = done.json()["version"]
    assert "bar 2" in done.json()["said"]
    now = music(signed_in, fresh)
    assert [e[0] for e in r._events(now, bar=1)] == [0, F(1, 3), F(2, 3), 1, 2, 3]
    assert [e[0] for e in r._events(now, bar=0)] == [0, F(1, 2), 1, F(3, 2), F(5, 2), F(7, 2)]
    said = shown(signed_in, fresh)["doubts"][0]
    assert said["state"] == "taken" and "you chose" in said["resolved"] and said["take"] is None
    # the page's reading stays with the new version, and the bar is as the page spells it now
    assert signed_in.post(f"/api/versions/{fresh}/doubts/0/take").status_code == 409
    assert current(signed_in, piece) == fresh


def test_a_rhythm_is_not_offered_without_the_pages_reading(signed_in, worker):
    upload(signed_in)
    tree, _readings, doubts = a_rhythm_offered()
    first = finish(signed_in, worker, tree, doubts)
    assert shown(signed_in, first)["doubts"][0]["can_take"] is False
    refused = signed_in.post(f"/api/versions/{first}/doubts/0/take")
    assert refused.status_code == 409 and "original" in refused.json()["detail"]


def test_a_rhythm_the_file_already_has_is_refused(signed_in, worker):
    piece = upload(signed_in).json()["piece"]["id"]
    tree, readings, doubts = a_rhythm_offered()
    rhythm.take(tree, r._page(2), {1: readings["1"]}, "P1", 1)
    first = finish(signed_in, worker, tree, doubts, readings=readings)
    refused = signed_in.post(f"/api/versions/{first}/doubts/0/take")
    assert refused.status_code == 409, refused.text
    assert current(signed_in, piece) == first


def test_a_doubt_with_nothing_to_take_is_refused(signed_in, worker):
    upload(signed_in)
    doubts = [{"kind": "bar-length", "detail": "short", "page": 1, "part": "P1", "staff": None,
               "measure": 0, "number": "1", "suggestions": ["something"], "resolved": ""}]
    first = finish(signed_in, worker, score([A, B]), doubts)
    assert shown(signed_in, first)["doubts"][0]["take"] is None
    assert signed_in.post(f"/api/versions/{first}/doubts/0/take").status_code == 409


# ------------------------------------------- the second engine's bar, once only


def engines_differ(**more):
    return {"kind": "engines-differ", "detail": "the engines read bar 2 differently",
            "part": "P1", "measure": 1, "number": "2", "page": 1,
            "suggestions": ["audiveris: C5"], **more}


def test_the_second_engines_bar_is_not_taken_twice(signed_in, worker):
    """It answered 200 a second time and made a version that changed nothing."""
    piece = upload(signed_in).json()["piece"]["id"]
    first = finish(signed_in, worker, score([A, B, D]), [engines_differ()],
                   second=score([A, C, D]))
    assert shown(signed_in, first)["doubts"][0]["take"] == "second-engine-bar"
    fresh = signed_in.post(f"/api/versions/{first}/doubts/0/take").json()["version"]
    assert pitches(music(signed_in, fresh))[1] == pitches(score([A, C, D]))[1]
    assert shown(signed_in, fresh)["doubts"][0]["take"] is None
    assert signed_in.post(f"/api/versions/{fresh}/doubts/0/take").status_code == 409
    assert current(signed_in, piece) == fresh


def test_a_difference_the_ingest_settled_offers_no_bar_to_take(signed_in, worker):
    """A fuller bar already taken stays listed, resolved; the button on it
    would only take the same bar again."""
    upload(signed_in)
    first = finish(signed_in, worker, score([A, C, D]),
                   [engines_differ(resolved="the second engine's bar was taken")],
                   second=score([A, C, D]))
    assert shown(signed_in, first)["doubts"][0]["take"] is None
    assert signed_in.post(f"/api/versions/{first}/doubts/0/take").status_code == 409


def test_the_second_engines_bar_is_refused_where_the_bar_has_moved(signed_in, worker):
    piece = upload(signed_in).json()["piece"]["id"]
    first = finish(signed_in, worker, score([A, B, D]), [engines_differ(number="7")],
                   second=score([A, C, D]))
    assert signed_in.post(f"/api/versions/{first}/doubts/0/take").status_code == 409
    assert current(signed_in, piece) == first


def test_a_take_after_another_devices_save_is_refused_and_makes_nothing(signed_in, worker):
    """The take route checks `previous` as the edits route does (Task 22): a
    save on another device between the app's look and its take was not
    caught, and the take went on the version the app had shown."""
    piece = upload(signed_in).json()["piece"]["id"]
    first = finish(signed_in, worker, score([A, B, D]), [engines_differ()], second=score([A, C, D]))
    saved = signed_in.post(f"/api/versions/{first}/edits", json={"ops": [
        {"op": "move", "part": "P1", "measure": 0, "notes": [0], "steps": 1}]})
    assert saved.status_code == 200, saved.text
    other = saved.json()["version"]
    # the app still shows `first`; the piece has moved on to `other`
    refused = signed_in.post(f"/api/versions/{first}/doubts/0/take", json={"previous": first})
    assert refused.status_code == 409, refused.text
    assert refused.json()["detail"] == {"message": "Another device saved this piece since.", "moved": other}
    assert current(signed_in, piece) == other
    assert len(signed_in.get(f"/api/pieces/{piece}/versions").json()) == 2


def test_a_take_sent_again_after_its_answer_was_lost_is_answered_with_the_version_it_made(
        signed_in, worker):
    """The answer to a take can be lost after the server made its version; the
    app sends it again, still following the old version.  It was refused as
    another device's save."""
    piece = upload(signed_in).json()["piece"]["id"]
    first = finish(signed_in, worker, score([A, B, D]), [engines_differ()], second=score([A, C, D]))
    taken = signed_in.post(f"/api/versions/{first}/doubts/0/take", json={"previous": first})
    assert taken.status_code == 200, taken.text
    events = len(signed_in.get(f"/api/pieces/{piece}/events").json()["events"])
    again = signed_in.post(f"/api/versions/{first}/doubts/0/take", json={"previous": first})
    assert again.status_code == 200, again.text
    assert again.json() == taken.json()
    assert current(signed_in, piece) == taken.json()["version"]
    assert len(signed_in.get(f"/api/pieces/{piece}/versions").json()) == 2
    assert len(signed_in.get(f"/api/pieces/{piece}/events").json()["events"]) == events


def test_a_take_with_no_previous_is_taken_as_before(signed_in, worker):
    """An app from before Task 22 sends none."""
    piece = upload(signed_in).json()["piece"]["id"]
    first = finish(signed_in, worker, score([A, B, D]), [engines_differ()], second=score([A, C, D]))
    taken = signed_in.post(f"/api/versions/{first}/doubts/0/take")
    assert taken.status_code == 200 and current(signed_in, piece) == taken.json()["version"]


def test_making_a_version_current_after_another_devices_save_is_refused(signed_in, worker):
    """Make current (the set-back PUT) checks `previous` too (Task 22)."""
    piece = upload(signed_in).json()["piece"]["id"]
    first = finish(signed_in, worker, score([A, B, D]), [engines_differ()], second=score([A, C, D]))
    other = signed_in.post(f"/api/versions/{first}/doubts/0/take").json()["version"]
    events = len(signed_in.get(f"/api/pieces/{piece}/events").json()["events"])
    refused = signed_in.put(f"/api/pieces/{piece}", json={"current_version_id": first, "previous": first})
    assert refused.status_code == 409, refused.text
    assert refused.json()["detail"] == {"message": "Another device saved this piece since.", "moved": other}
    assert current(signed_in, piece) == other
    assert len(signed_in.get(f"/api/pieces/{piece}/events").json()["events"]) == events
    made = signed_in.put(f"/api/pieces/{piece}", json={"current_version_id": first, "previous": other})
    assert made.status_code == 200, made.text
    assert current(signed_in, piece) == first


# ------------------------------------------------------- the order to read in


def test_the_api_says_the_order_to_read_the_doubts_in_and_for_an_old_sidecar_too(signed_in, worker):
    """One place decides (`review.order`), when the version is asked for, so a
    version read before 2026-11-13 is shown in the same order as a new one:
    its sidecar has no `review_order` and needs none.  The doubts keep their
    places and their indices, which reviews and offers are kept by; `rank`
    is where each stands.  Measured on 100 real piano systems: the first
    doubt shown was on a wrong bar 8 times in 100 while the words came first,
    63 this way."""
    upload(signed_in)
    tree, _ = an_empty_bar()
    doubts = [asdict(Doubt("text", "titles and names", resolved="listed, not checked")),
              asdict(Doubt("engines-differ", "bar 3", part="P1", measure=2, number="3", checker_agrees=1)),
              asdict(Doubt("engines-differ", "bar 2", part="P1", measure=1, number="2", confidence=0.4))]
    first = finish(signed_in, worker, tree, doubts)
    assert "review_order" not in sidecar(signed_in, first)
    said = shown(signed_in, first)["doubts"]
    assert [d["index"] for d in said] == [0, 1, 2]
    assert [d["rank"] for d in said] == [2, 1, 0]


def test_a_doubt_whose_offer_was_taken_goes_among_the_records_and_the_new_sidecar_says_so(
        signed_in, worker):
    """The order is of the version: a doubt settled by a choice is a record of
    a change from then on.  A sidecar that carries its order must not carry
    the old version's."""
    upload(signed_in)
    tree, doubts = an_empty_bar()
    doubts = doubts + [asdict(Doubt("bar-length", "bar 4 is short", part="P1", measure=3, number="4"))]
    first = finish(signed_in, worker, tree, doubts)
    assert [d["rank"] for d in shown(signed_in, first)["doubts"]] == [0, 1]
    done = signed_in.post(f"/api/versions/{first}/doubts/0/take")
    assert done.status_code == 200, done.text
    fresh = done.json()["version"]
    assert [d["rank"] for d in shown(signed_in, fresh)["doubts"]] == [1, 0]
    assert sidecar(signed_in, fresh)["review_order"] == [1, 0]


# ------------------------------------------- the first engine's other reading


def test_the_other_reading_of_a_bar_read_two_ways_can_be_taken(signed_in, worker):
    """A reading made without the second engine (2026-12-04) has only this to
    offer.  Seen in the choices too, and not offered where it was not kept."""
    from sheeets import two_engines as two
    from sheeets.transcribe import PageRead

    tree, again = score([A, B, C]), score([A, D, C])
    doubts = [d.as_dict() for d in two.reread_doubts(
        tree, again, [("P1", 1, m) for m in range(3)],
        [PageRead(page=1, first_measure=0, measures=3, parts=1, readings=1)], asked=False)]
    assert [d["measure"] for d in doubts] == [1]
    piece = upload(signed_in).json()["piece"]["id"]
    first = finish(signed_in, worker, tree, doubts, again=again)
    assert shown(signed_in, first)["doubts"][0]["take"] == "second-reading-bar"
    drawn = signed_in.get(f"/api/versions/{first}/doubts/0/choices").json()["choices"]
    assert [(c["id"], c["take"]) for c in drawn] == [("file", False), ("second-reading-bar", True)]
    taken = signed_in.post(f"/api/versions/{first}/doubts/0/take")
    assert taken.status_code == 200, taken.text
    made = current(signed_in, piece)
    assert made != first and pitches(music(signed_in, made)) == pitches(again)
    signed_in.post(f"/api/pieces/{piece}/rescan")
    bare = finish(signed_in, worker, tree, doubts)
    assert shown(signed_in, bare)["doubts"][0]["take"] is None
    assert signed_in.post(f"/api/versions/{bare}/doubts/0/take").status_code == 409


def test_a_doubt_on_a_bar_the_other_reading_has_otherwise_is_a_choice_between_the_two(
        signed_in, worker):
    """The owner, 2026-12-10, on doubt 3 of a percussion part ("the original
    draws 1 rest in this bar and the reading has 0", the other reading with the
    rest): "this should be an A or B reading selection, not a yes no, as the two
    readings don't agree".  Any open doubt about the notes of one bar is shown
    the first engine's other reading as a card where that reading differs, and
    choosing it takes that bar; where it has the same there is no card, a doubt
    about words is never offered it, and a take not asked for it is refused."""
    tree, again = score([A, B, C]), score([A, D, C])
    doubts = [asdict(Doubt("drawing-differs", "the original draws 1 rest(s) in this bar and the "
                           "reading has 0", part="P1", measure=1, number="2")),
              asdict(Doubt("drawing-differs", "the original draws 0 rest(s) in this bar and the "
                           "reading has 1", part="P1", measure=2, number="3")),
              asdict(Doubt("staff-text", "words over bar 2", part="P1", measure=1, number="2"))]
    piece = upload(signed_in).json()["piece"]["id"]
    first = finish(signed_in, worker, tree, doubts, again=again)
    cards = lambda n: [(c["id"], c["take"]) for c in signed_in.get(  # noqa: E731
        f"/api/versions/{first}/doubts/{n}/choices").json()["choices"]]
    assert cards(0) == [("file", False), ("second-reading-bar", True)]
    assert cards(1) == [] and cards(2) == []
    assert signed_in.post(f"/api/versions/{first}/doubts/0/take", json={}).status_code == 409
    assert signed_in.post(f"/api/versions/{first}/doubts/2/take",
                          json={"offer": "second-reading-bar"}).status_code == 409
    taken = signed_in.post(f"/api/versions/{first}/doubts/0/take",
                           json={"offer": "second-reading-bar", "previous": first})
    assert taken.status_code == 200, taken.text
    made = current(signed_in, piece)
    assert made != first and pitches(music(signed_in, made)) == pitches(again)
    assert shown(signed_in, made)["doubts"][0]["state"] == "taken"
    # (sent again after its answer was lost: the version it made, not a second one)
    again_sent = signed_in.post(f"/api/versions/{first}/doubts/0/take",
                                json={"offer": "second-reading-bar", "previous": first})
    assert again_sent.json()["version"] == made


# ------------------------------------------- a text with no bar, and a bar corrected


def texts_left_out(*words):
    """A doubt about words beside the staff that no bar of the reading was
    known for, as `staff_text` writes it."""
    listed = "; ".join(repr(w) for w in words)
    return {"kind": "staff-text", "page": 1, "part": None, "measure": None,
            "detail": f"{len(words)} text(s) the original prints beside the staff stand where no "
                      f"bar of the reading is known (a staff that was not found or not read, or "
                      f"bars that could not be lined up with the reading's); left out: {listed}",
            "suggestions": [f"write in {listed}"], "resolved": ""}


def directions(tree, index):
    bar = tree.getroot().find("part").findall("measure")[index]
    return [" ".join("".join(w.itertext()).split()) for w in bar.iter("words")]


def test_a_text_with_no_bar_is_written_at_the_bar_a_person_picks(signed_in, worker):
    """The owner's case (2026-12-08): "Xyloph." printed where no bar of the
    reading was known, a doubt with nothing to press but yes or no.  Written at
    the bar picked as a change of instrument, the doubt now names that bar."""
    piece = upload(signed_in).json()["piece"]["id"]
    first = finish(signed_in, worker, score([A, B, C]), [texts_left_out("Xyloph.")])
    listed = shown(signed_in, first)["doubts"][0]
    assert (listed["write"], listed["take"], listed["can_take"]) == (["Xyloph."], None, False)
    made = signed_in.post(f"/api/versions/{first}/doubts/0/take",
                          json={"part": "P1", "measure": 1, "previous": first})
    assert made.status_code == 200, made.text
    fresh = current(signed_in, piece)
    assert fresh == made.json()["version"] != first
    assert directions(music(signed_in, fresh), 1) == ["Xyloph."]
    after = shown(signed_in, fresh)["doubts"][0]
    assert (after["state"], after["measure"], after["number"], after["write"]) == ("taken", 1, "2", [])
    assert after["resolved"]


def test_of_several_texts_with_no_bar_one_is_written_and_the_rest_stay_a_doubt(signed_in, worker):
    piece = upload(signed_in).json()["piece"]["id"]
    first = finish(signed_in, worker, score([A, B, C]), [texts_left_out("Xyloph.", "soft mallets")])
    assert signed_in.post(f"/api/versions/{first}/doubts/0/take",
                          json={"part": "P1", "measure": 0}).status_code == 409    # which one?
    made = signed_in.post(f"/api/versions/{first}/doubts/0/take",
                          json={"part": "P1", "measure": 2, "text": "soft mallets"})
    assert made.status_code == 200, made.text
    doubts = shown(signed_in, current(signed_in, piece))["doubts"]
    assert [(d["index"], d["state"], d["write"]) for d in doubts] == [
        (0, "taken", []), (1, "open", ["Xyloph."])]
    assert directions(music(signed_in, current(signed_in, piece)), 2) == ["soft mallets"]


def test_a_text_is_not_written_at_a_bar_the_piece_does_not_have(signed_in, worker):
    piece = upload(signed_in).json()["piece"]["id"]
    first = finish(signed_in, worker, score([A, B]), [texts_left_out("Xyloph.")])
    assert signed_in.post(f"/api/versions/{first}/doubts/0/take",
                          json={"part": "P1", "measure": 9}).status_code == 409
    assert current(signed_in, piece) == first


def test_a_doubt_answered_corrected_puts_its_bar_right_over_an_earlier_wrong(signed_in, worker):
    """"I have corrected bar 3, but there is no way to mark it now as correct"
    (the owner, 2026-12-08): the answer "corrected" says the bar was rewritten
    and is right now, over the "wrong" given before it was."""
    piece = upload(signed_in).json()["piece"]["id"]
    doubts = [{"kind": "bar-length", "detail": "short", "page": 1, "part": "P1", "staff": None,
               "measure": 1, "number": "2", "suggestions": [], "resolved": ""}]
    first = finish(signed_in, worker, score([A, B, C]), doubts)
    signed_in.put(f"/api/versions/{first}/doubts/0", json={"state": "wrong"})
    feedback = signed_in.get(f"/api/pieces/{piece}/feedback").json()
    assert feedback["truth"]["wrong"] == [["P1", 1, "doubt answered wrong"]]
    said = signed_in.put(f"/api/versions/{first}/doubts/0", json={"state": "corrected"})
    assert said.json() == {"index": 0, "state": "corrected"}
    assert shown(signed_in, first)["doubts"][0]["state"] == "corrected"
    truth = signed_in.get(f"/api/pieces/{piece}/feedback").json()["truth"]
    assert (truth["wrong"], truth["right"]) == ([], [["P1", 1, "changed"]])
