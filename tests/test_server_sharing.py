"""Some of the instruments on one staff as a piece of its own (`server/sharing`): what the app
is told there is to choose from, and the piece that is made of what was chosen."""

import json
from xml.etree import ElementTree as ET

import pytest

from sheeets import share
from sheeets.server import sharing
from tests.test_server_actions import finish
from tests.test_server_api import client, settings, signed_in, upload, worker  # noqa: F401
from tests.test_server_split import doubt, paper
from tests.test_server_viewer import add, ink, on_scan, push
from tests.test_share import part, text

# The page names the snare drum and the bass drum together; then the tambourine alone.
BARS = [[text("S.D. + B.D.", "instrument"), "q:s", "q:b", "q:s", "q:b"], ["q:b", "q", "h"], ["q:s", "q", "h"], ["w"],
        [text("Tambourine", "instrument"), "q:s", "q", "h"], ["q:s", "q", "h"]]
PAGES = [{"page": 1, "first_measure": 0, "measures": 3, "parts": 1}, {"page": 2, "first_measure": 3, "measures": 3, "parts": 1}]
DOUBTS = [doubt("P1", 0, 1, kind="engines-differ", suggestions=["another reading"]), doubt("P1", 1, 1, detail="a note may be missing"),
          doubt("P1", 1, 1, resolved="written as printed"), doubt("P1", 2, 1, kind="engines-differ", suggestions=["another reading"]),
          doubt("P1", 4, 2, kind="instrument", text="Tambourine", written=True), doubt(None, None, None, kind="text")]


@pytest.fixture
def piece(signed_in, worker):
    made = upload(signed_in, [("files", ("part.pdf", paper(2), "application/pdf"))], "Invented").json()["piece"]["id"]
    return made, finish(signed_in, worker, part(*BARS), DOUBTS, second=part(*BARS), pages=PAGES)


def rows_of(client, piece):
    answer = client.get(f"/api/pieces/{piece}/split/instruments")
    assert answer.status_code == 200, answer.text
    return answer.json()


def keys(said, *names):
    return [row["key"] for row in said["rows"] if row["name"] in names]


def make(client, piece, leave, **more):
    return client.post(f"/api/pieces/{piece}/split", json={"part": "P1", "leave": leave, **more})


def opened(client, answer):
    assert answer.status_code == 200, answer.text
    made = client.get(f"/api/pieces/{answer.json()['piece']}").json()
    version = made["current_version_id"]
    return made, client.get(f"/api/versions/{version}").json(), ET.fromstring(client.get(f"/api/versions/{version}/files/score.musicxml").content)


def test_what_there_is_to_choose_from(signed_in, piece):
    said = rows_of(signed_in, piece[0])
    assert (said["version"], said["part"], said["bars"]) == (piece[1], "P1", 6)
    assert sum(row["notes"] for row in said["rows"]) == 8
    tambourine = next(row for row in said["rows"] if row["name"] == "Tambourine")
    assert (tambourine["sure"], tambourine["bars"], tambourine["from"], tambourine["to"], tambourine["notes"]) == (True, [[4, 5]], "5", "6", 2)
    assert {row["name"] for row in said["rows"]} == {"Snare drum", "Bass drum", "Tambourine"}


def test_the_piece_has_what_was_chosen_and_every_bar(signed_in, piece):
    said = rows_of(signed_in, piece[0])
    answer = make(signed_in, piece[0], keys(said, "Bass drum", "Tambourine"), version=said["version"])
    made, _, music = opened(signed_in, answer)
    assert (made["title"], made["instrument"], made["scan_pages"]) == ("Invented: Snare drum", "Snare drum", 2)
    assert {k: answer.json()[k] for k in ("kept", "left", "rests")} == {"kept": 3, "left": 5, "rests": 3}
    bars = music.find("part").findall("measure")
    assert [bar.get("number") for bar in bars] == ["1", "2", "3", "4", "5", "6"]
    assert [sum(n.find("rest") is None for n in bar.findall("note")) for bar in bars] == [2, 0, 1, 0, 0, 0]
    assert next(c.findtext("credit-words") for c in music.findall("credit") if c.findtext("credit-type") == "part name") == "Snare drum"


def test_its_doubts_go_along_and_offer_nobody_elses_notes(signed_in, piece):
    signed_in.put(f"/api/versions/{piece[1]}/doubts/3", json={"state": "right"})
    said = rows_of(signed_in, piece[0])
    _, shown, _ = opened(signed_in, make(signed_in, piece[0], keys(said, "Bass drum", "Tambourine")))
    got = [(d["kind"], d["measure"], d["state"], bool(d.get("others")), bool(d["suggestions"])) for d in shown["doubts"]]
    assert got == [("engines-differ", 0, "open", True, False),      # the other reading of bar 1 has the bass drum too
                   ("bar-length", 1, "open", True, False),          # a rest now, and a note of this player may be what is missing
                   ("engines-differ", 2, "right", False, True),     # nothing was taken out here
                   ("text", None, "open", False, False)]


def test_another_reading_is_offered_as_it_reads_for_this_player(signed_in, worker):
    """Bar 1: the other reading has the bass drum otherwise, which is no question here.  Bar 2: it has a stroke of the snare drum that this one
    lacks.  Bar 4, which does not add up: the first engine's own second reading has it otherwise."""
    bars, other, again = ([list(bar) for bar in BARS] for _ in range(3))
    other[0][4] = "q"
    other[1][1] = "q:s"
    bars[3], again[3] = ["h:s", "q:b"], ["h:s", "q:b", "q:s"]
    made = upload(signed_in, [("files", ("part.pdf", paper(2), "application/pdf"))], "Invented").json()["piece"]["id"]
    asked = [doubt("P1", 0, 1, kind="engines-differ", suggestions=["the other"], staff=1), doubt("P1", 1, 1, kind="engines-differ", suggestions=["the other"], staff=1),
             doubt("P1", 3, 2, staff=1)]
    finish(signed_in, worker, part(*bars), asked, second=part(*other), again=part(*again), pages=PAGES)
    _, shown, _ = opened(signed_in, make(signed_in, made, keys(rows_of(signed_in, made), "Bass drum", "Tambourine")))
    first, second, third, hole = shown["doubts"]
    assert (hole["kind"], hole["measure"]) == ("left-out", 3) and "nothing was read" in hole["detail"]
    assert "the others' notes" in first["resolved"] and first["suggestions"] == [] and first["take"] is None
    assert second["detail"].startswith("read twice and the two differ: main reading has (empty) where") and second["take"] == "second-engine-bar"
    assert second["at_rest"] and [d["rank"] for d in shown["doubts"]].index(min(d["rank"] for d in shown["doubts"])) == 1
    version = shown["id"]
    cards = [[(c["id"], c["take"]) for c in signed_in.get(f"/api/versions/{version}/doubts/{at}/choices").json()["choices"]] for at in (1, 2)]
    assert cards == [[("file", False), ("second-engine-bar", True)], [("file", False), ("second-reading-bar", True)]]
    # taken, the bar has this player's stroke and nothing of the other's
    answer = signed_in.post(f"/api/versions/{version}/doubts/1/take", json={})
    assert answer.status_code == 200, answer.text
    now = signed_in.get(f"/api/pieces/{shown['piece_id']}").json()["current_version_id"]
    bar = ET.fromstring(signed_in.get(f"/api/versions/{now}/files/score.musicxml").content).find("part").findall("measure")[1]
    assert [n.findtext("unpitched/display-step") for n in bar.findall("note") if n.find("rest") is None] == ["C"]


def test_what_was_not_decided_stays_with_one_doubt(signed_in, piece):
    said = rows_of(signed_in, piece[0])
    answer = make(signed_in, piece[0], keys(said, "Bass drum"), undecided=keys(said, "Tambourine"))
    _, shown, music = opened(signed_in, answer)
    assert (answer.json()["kept"], answer.json()["asked"]) == (5, 1)
    asked, = [d for d in shown["doubts"] if d["kind"] == "not-decided"]
    assert (asked["measure"], asked["number"], asked["bars"], asked["page"]) == (4, "5", [4, 5], 2)
    assert "Tambourine" in ET.tostring(music, encoding="unicode")


def test_its_markings_all_go_along_and_those_at_rests_are_counted(signed_in, piece):
    whole, version = piece
    push(signed_in, whole, add(ink("over-the-snare", version, 0)), add(ink("over-the-bass", version, 1)), add(on_scan("on-the-page", 2)))
    answer = make(signed_in, whole, keys(rows_of(signed_in, whole), "Bass drum", "Tambourine"))
    assert (answer.json()["markings"], answer.json()["at_rests"]) == (3, 1)
    got = signed_in.get(f"/api/pieces/{answer.json()['piece']}/annotations").json()["added"]
    assert [(m["anchor"].get("measure"), m["anchor"].get("page")) for m in got] == [(0, None), (1, None), (None, 2)]


def test_sent_twice_it_is_one_piece_and_a_split_part_is_not_called_made(signed_in, piece):
    leave = keys(rows_of(signed_in, piece[0]), "Bass drum")
    first, again = (make(signed_in, piece[0], leave, id="chosen-here") for _ in range(2))
    assert first.json()["piece"] == again.json()["piece"] == "chosen-here"
    assert len(signed_in.get("/api/pieces").json()) == 2


def test_it_is_refused_where_it_would_not_be_what_was_chosen(signed_in, piece):
    said = rows_of(signed_in, piece[0])
    every = [row["key"] for row in said["rows"]]
    for more, code in [({"leave": []}, 422), ({"leave": every}, 422), ({"leave": every[1:], "undecided": every[:1]}, 422),
                       ({"leave": ["at:9:1:3:normal"]}, 409), ({"leave": every[:1], "undecided": ["is:gong"]}, 409),
                       ({"leave": every[:1], "version": "an-older-one"}, 409)]:
        assert signed_in.post(f"/api/pieces/{piece[0]}/split", json={"part": "P1", **more}).status_code == code, more
    assert len(signed_in.get("/api/pieces").json()) == 1


def test_a_place_says_of_how_many_of_its_notes_the_heads_are_in_doubt():
    """On a real kit part 406 notes of the hi-hat were read with ordinary heads: they are listed as toms, beside 90 that have their crosses."""
    tree = part(["q:t", "q:tx", "q:t", "q:s"], ["q:t", "q:tx", "h"])
    odd = {"kind": "notehead-differs", "staff": 1, "heads": [[0, "G5", 0.0], [0, "G5", 2.0], [1, "G5", 0.0], [1, "G5", 3.0]]}
    told = lambda *doubts: {(row["place"], row["head"]): row["odd"] for row in sharing.said(share.rows(tree, "P1"), tree.getroot().find("part"), doubts)}     # noqa: E731
    assert told(odd) == {(9, "normal"): 3, (9, "x"): 0, (5, "normal"): 0}
    assert set(told({**odd, "resolved": "written"}).values()) == {0}


def test_an_odd_notehead_is_asked_about_only_where_its_notes_still_are(signed_in, worker):
    made = upload(signed_in, [("files", ("part.pdf", paper(2), "application/pdf"))], "Invented").json()["piece"]["id"]
    odd = {**doubt("P1", 0, 1, kind="notehead-differs", bars=[0, 1, 2], shape="x"), "heads": [[0, "C5", 0.0], [1, "F4", 0.0], [2, "C5", 0.0]], "staff": 1}
    finish(signed_in, worker, part(*BARS), [odd], pages=PAGES)
    _, shown, _ = opened(signed_in, make(signed_in, made, keys(rows_of(signed_in, made), "Bass drum")))
    got, = [d for d in shown["doubts"] if d["kind"] == "notehead-differs"]
    assert (got["measure"], got["bars"], got["heads"], got["shape"]) == (0, [0, 2], [[0, "C5", 0.0], [2, "C5", 0.0]], "x")
