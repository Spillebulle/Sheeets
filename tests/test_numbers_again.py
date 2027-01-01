"""Bar numbers that begin again within one part: everything kept with a piece goes by a bar's place, never by its number.

The same music is put through the same presses twice, once numbered through and once from 1 again at its second tune.
Whatever differs besides the numbers is a fault."""

import copy
import random
import re
from xml.etree import ElementTree as ET

import pytest

from sheeets import decisions, edits
from sheeets.server import events
from tests.test_papers import marked
from tests.test_part_maps import bar, file_of
from tests.test_server_actions import finish
from tests.test_server_api import client, settings, signed_in, upload, worker  # noqa: F401
from tests.test_server_viewer import add, ink, push

A, B = 8, 10                            # the bars of the two tunes
THROUGH = [str(k + 1) for k in range(A + B)]
AGAIN = [str(k + 1) for k in range(A)] + [str(k + 1) for k in range(B)]


def repeat(measure, way):
    barline = ET.SubElement(measure, "barline", location="left" if way == "forward" else "right")
    ET.SubElement(barline, "repeat", direction=way)
    if way == "forward":
        measure.remove(barline)
        measure.insert(0, barline)


def tunes(numbers, extra=None):
    """Two tunes in one part, each with a repeat in it, and a heading over the second; `extra`: a bar more there."""
    r = random.Random(5)
    bars = [bar(r, 1) for _ in range(A + B)]
    repeat(bars[2], "forward"), repeat(bars[4], "backward"), repeat(bars[A], "forward"), repeat(bars[A + 3], "backward")
    if extra is not None:
        bars.insert(extra, bar(random.Random(99), 1))
        numbers = [*numbers[:extra], str(int(numbers[extra - 1]) + 1),
                   *(n if k >= A and numbers[A] == "1" else str(int(n) + 1) for k, n in enumerate(numbers) if k >= extra)]
    tree, _ = file_of([bars])
    for measure, number in zip(tree.getroot().find("part"), numbers):
        measure.set("number", number)
    edits.apply(edits.begin(tree), {"op": "movement", "measure": A + (extra is not None and extra <= A), "title": "Second tune"})
    return tree


def numbers_of(tree):
    return [m.get("number") for m in tree.getroot().find("part").findall("measure")]


def doubt(at, numbers):
    return {"kind": "bar-length", "detail": "short", "page": 1 + (at >= A), "part": "P1", "staff": 1, "measure": at, "number": numbers[at],
            "suggestions": [], "resolved": ""}


def pages_of(bars):
    return [{"page": 1, "first_measure": 0, "measures": bars, "parts": 1, "readings": 1}, {"page": 2, "first_measure": bars, "measures": B, "parts": 1, "readings": 1}]


PRESSES = [{"op": "insert-bar", "measure": 2, "where": "after"}, {"op": "insert-bar", "measure": A, "where": "after"},       # in the first tune; behind its last bar
           {"op": "insert-bar", "measure": A + 2, "where": "before"},                                                      # before the second tune's first
           {"op": "delete-bar", "measure": A + 3}, {"op": "duplicate-bar", "measure": A + 5}, {"op": "delete-bar", "measure": 1}]


def unnumbered(name, file):
    """A file in another format without what may differ: the numbers it prints, ids made by chance, the folder it was made in."""
    if name in ("svg", "png"):
        return len(file) > 0                                    # (a picture, its numbers drawn)
    if name == "mei":
        text = re.sub(rb' (?:xml:id|n|label|startid|endid|plist|corresp|facs|isodate)="[^"]*"', b"", file)
        return re.sub(rb"<date.*?(?:/>|</date>)", b"", text, flags=re.S)
    return re.sub(rb"%[^\n]*|\\barNumberCheck #\d+|\|", b"", file).split() if name == "lilypond" else file


def pressed(client, worker, numbers):
    """Everything a piece of these numbers answers to the same presses, step by step."""
    said = {}

    def look(step, piece, version):
        got = client.get(f"/api/versions/{version}").json()
        said[f"{step}: doubts"] = [(d["kind"], d["measure"], d["state"], d["page"]) for d in got["doubts"]]
        said[f"{step}: doubts' numbers"] = [(d["measure"], d["number"]) for d in got["doubts"] if d["measure"] is not None]
        kept = client.get(f"/api/pieces/{piece}/annotations?version={version}").json()
        said[f"{step}: markings"] = [(m["id"][-2:], m["anchor"]["measure"]) for m in kept["added"]]
        said[f"{step}: maps"] = [kept.get("maps", {}).get(v) for v in versions]
        told = client.get(f"/api/versions/{version}/feedback").json()
        said[f"{step}: feedback"] = [[{key: value for key, value in b.items() if key != "numbers"} for b in told["bars"]], [(r["kind"], r["measure"]) for r in told["remarks"]]]
        index = client.get(f"/api/versions/{version}/view/page").json()
        said[f"{step}: pages"] = {k: v for k, v in index.items() if k not in ("numbers", "version", "key")}
        said[f"{step}: numbers"] = index["numbers"]
        sound = client.get(f"/api/versions/{version}/sound").json()
        said[f"{step}: sound"] = sound
        said[f"{step}: bars played"] = [b[0] for b in sound["bars"]]
        diffs = [client.get(f"/api/versions/{old}/diff/{version}").json() for old in versions]
        said[f"{step}: diff"] = [[(c["old"], c["new"], c["what"], c["was"], c["now"]) for c in d["changes"]] for d in diffs]
        music = ET.fromstring(client.get(f"/api/versions/{version}/files/score.musicxml").content)
        for measure in music.iter("measure"):
            measure.set("number", "-")
        said[f"{step}: music"] = ET.tostring(music, encoding="unicode")

    piece = upload(client, title="Invented").json()["piece"]["id"]
    mine = "again" if numbers == AGAIN else "through"
    marks = [1, A - 1, A, A + 1, A + 6]
    versions = []
    v = finish(client, worker, tunes(numbers), [doubt(k, numbers) for k in marks], pages=pages_of(A))
    push(client, piece, *(add(ink(f"{mine}-{k:02}", v, k)) for k in marks))
    for k in (1, A):
        client.post(f"/api/versions/{v}/remarks", json={"kind": "wrong", "part": "P1", "measure": k, "number": numbers[k]}).raise_for_status()
    client.post(f"/api/versions/{v}/proofread", json={"part": "P1", "first": A - 2, "last": A + 1}).raise_for_status()
    client.put(f"/api/versions/{v}/doubts/2", json={"state": "right"}).raise_for_status()
    look("read", piece, v)
    for one in client.get("/api/formats").json()["export"]:
        if one["available"] and one["name"] not in ("pdf", "musicxml", "mxl"):
            got = client.get(f"/api/versions/{v}/export/{one['name']}")
            said[f"written as {one['name']}"] = (got.status_code, unnumbered(one["name"], got.content))
    for k, press in enumerate(PRESSES):
        versions.append(v)
        shown = client.post(f"/api/versions/{v}/edit/preview", json={"ops": [press], "page": 1}).json()
        said[f"press {k}: shown"] = (shown["origins"], shown["starts"], shown["measures"])
        said[f"press {k}: shown numbers"] = shown["numbers"]
        saved = client.post(f"/api/versions/{v}/edits", json={"ops": [press]})
        assert saved.status_code == 200, saved.text
        v = client.get(f"/api/pieces/{piece}").json()["current_version_id"]
        look(f"press {k}", piece, v)
    versions.append(v)
    client.post(f"/api/pieces/{piece}/rescan").raise_for_status()
    fresh = tunes(numbers, extra=3)
    v = finish(client, worker, fresh, [doubt(k, numbers_of(fresh)) for k in (1, A + 1)], pages=pages_of(A + 1))
    look("read again", piece, v)
    said["numbers in words"] = [e["line"] for e in client.get(f"/api/pieces/{piece}/events").json()["events"]]
    return said


@pytest.fixture
def both(signed_in, worker):
    return tuple(pressed(signed_in, worker, n) for n in (THROUGH, AGAIN))


def test_everything_goes_by_a_bar_s_place(both):
    """Markings, answers, remarks, pages, playback with repeats, the music itself: after a bar put in or taken out before, at and
    behind the new beginning, and on a new reading."""
    through, again = both
    assert list(through) == list(again)
    assert [step for step in through if "number" not in step and through[step] != again[step]] == []
    assert again["read: markings"] == [("01", 1), ("07", 7), ("08", 8), ("09", 9), ("14", 14)]
    assert again["press 0: maps"][0] == [0, 1, 2, *range(4, A + B + 1)] and again["read again: maps"][0] == [0, 1, 2, *range(4, A + B + 1)]
    assert again["read: bars played"] == [0, 1, 2, 3, 4, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17]


def test_the_next_tune_s_numbers_stay_when_a_bar_goes_in_or_out_before_it(both):
    def tunes_of(first, second):
        return [str(k + 1) for n in (first, second) for k in range(n)]
    again = both[1]
    sizes = [(A, B), (A + 1, B), (A + 2, B), (A + 3, B), (A + 3, B - 1), (A + 3, B), (A + 2, B), (A + 1, B)]
    steps = ["read", *(f"press {k}" for k in range(len(PRESSES))), "read again"]
    for step, (first, second) in zip(steps, sizes):
        assert again[f"{step}: numbers"] == tunes_of(first, second), step
        for at, number in again[f"{step}: doubts' numbers"]:
            assert number == again[f"{step}: numbers"][at], step
    for k in range(len(PRESSES)):
        assert again[f"press {k}: shown numbers"] == again[f"press {k}: numbers"]


def test_bars_on_both_sides_of_the_new_beginning_are_said_so(both):
    assert "Marked bars 7-10 proofread" in both[0]["numbers in words"]
    assert "Marked bars 7-8 and 1-2 proofread" in both[1]["numbers in words"]           # it said "bars 1-8"
    assert events.bars_named([]) == "" and events.bars_named([4, 4]) == "bar 4" and events.bars_named([8, 1]) == "bars 8 and 1"
    assert events.bars_named([3, 4, 1, 2, 1]) == "bars 3-4, 1-2 and 1"
    assert events.where(0, 8) == "Bar 0"                                                 # a pickup, it said "Bar 9"


def test_a_pickup_taken_out_moves_no_number():
    """Bar 1 became bar 0, in the next tune and at the start of a part."""
    for numbers, at in ((["0", "1", "2", "3"], 0), (["1", "2", "0", "1", "2"], 2)):
        tree, _ = file_of([[bar(random.Random(1), 1) for _ in numbers]])
        for measure, number in zip(tree.getroot().find("part"), numbers):
            measure.set("number", number)
        tree.getroot().find("part")[at].set("implicit", "yes")
        for take in (lambda t: edits.apply(edits.begin(t), {"op": "delete-bar", "measure": at}), lambda t: decisions.remove_bar(t, "P1", at)):
            now = copy.deepcopy(tree)
            take(now)
            assert numbers_of(now) == [n for k, n in enumerate(numbers) if k != at]


def test_of_several_printed_parts_one_has_two_tunes(signed_in, worker):
    """Each part its own pages, edits and sound; the split piece keeps the numbers as printed."""
    tree = marked([A + B, 9])
    part = tree.getroot().find("part")
    for measure, number in zip(part.findall("measure"), AGAIN):
        measure.set("number", number)
    piece = upload(signed_in, title="Invented").json()["piece"]["id"]
    spans = [{"page": 1, "first_measure": 0, "measures": A + B, "parts": 1, "part": "P1"}, {"page": 2, "first_measure": 0, "measures": 9, "parts": 1, "part": "P2"}]
    v = finish(signed_in, worker, tree, [doubt(1, AGAIN), doubt(A + 1, AGAIN)], pages=spans)
    push(signed_in, piece, add(ink("first-tune", v, 1)), add(ink("second-tune", v, A + 1)))
    assert signed_in.get(f"/api/versions/{v}/view/page").json()["sheets"][0]["numbers"] == AGAIN
    signed_in.post(f"/api/versions/{v}/edits", json={"ops": [{"op": "insert-bar", "measure": 3, "where": "after", "alone": ["P1"]}]}).raise_for_status()
    v = signed_in.get(f"/api/pieces/{piece}").json()["current_version_id"]
    now = [*AGAIN[:A], str(A + 1), *AGAIN[A:]]
    assert signed_in.get(f"/api/versions/{v}/view/page").json()["sheets"][0]["numbers"] == now
    made = signed_in.post(f"/api/pieces/{piece}/split", json={"part": "P1"}).json()["piece"]
    fresh = signed_in.get(f"/api/pieces/{made}").json()["current_version_id"]
    assert signed_in.get(f"/api/versions/{fresh}/view/page").json()["numbers"] == now
    assert [(d["measure"], d["number"]) for d in signed_in.get(f"/api/versions/{fresh}").json()["doubts"]] == [(1, "2"), (A + 2, "2")]
    assert [m["anchor"]["measure"] for m in signed_in.get(f"/api/pieces/{made}/annotations").json()["added"]] == [1, A + 2]
    assert [b[0] for b in signed_in.get(f"/api/versions/{fresh}/sound").json()["bars"]] == list(range(A + B + 1))
