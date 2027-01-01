"""A piece of several printed parts split into pieces of their own, each with
its pages of the original, its doubts and its markings; the piece itself as it was."""

import json
from xml.etree import ElementTree as ET

import fitz
import pytest

from tests.test_papers import marked
from tests.test_server_actions import finish
from tests.test_server_api import client, settings, signed_in, upload, worker  # noqa: F401
from tests.test_server_duplicate import rows
from tests.test_server_viewer import add, ink, on_scan, push


def paper(pages):
    """An original whose every page says which it is."""
    out = fitz.open()
    for k in range(pages):
        out.new_page(width=300, height=400).insert_text((40, 60), f"sheet {k + 1}")
    return out.tobytes()


def doubt(part, measure, page, **more):
    return {"kind": "bar-length", "detail": "short", "page": page, "part": part, "staff": None, "measure": measure,
            "number": None if measure is None else str(measure + 1), "suggestions": [], "resolved": "", **more}


# Timpani on pages 1 and 2, a marimba of two staves on page 3, drums on pages 3 and 4 from its bar 5 on.
LENGTHS, LEADS = [14, 9, 9, 7], [0, 0, 0, 4]
GROUPS = [["P1"], ["P2", "P3"], ["P4"]]
PAGES = [{"page": 1, "first_measure": 0, "measures": 8, "parts": 1, "part": "P1"},
         {"page": 2, "first_measure": 8, "measures": 6, "parts": 1, "part": "P1"},
         {"page": 3, "first_measure": 0, "measures": 9, "parts": 2, "part": "P2"},
         {"page": 3, "first_measure": 4, "measures": 3, "parts": 1, "part": "P4"},
         {"page": 4, "first_measure": 7, "measures": 4, "parts": 1, "part": "P4"}]
DOUBTS = [doubt(None, None, 1, kind="several-parts"), doubt("P1", 9, 2), doubt("P3", 2, 3), doubt("P4", 8, 4, detail="see page 4"),
          doubt(None, None, 3, kind="sheet"), doubt(None, None, None, kind="text")]


def the_file(titles=None):
    tree = marked(LENGTHS, GROUPS, LEADS, titles)
    for entry, name in zip(tree.getroot().iter("score-part"), ["Timpani", "Marimba", "Marimba", "Drums"]):
        entry.find("part-name").text = name
    return tree


@pytest.fixture
def piece(signed_in, worker):
    made = upload(signed_in, [("files", ("book.pdf", paper(4), "application/pdf"))], "Invented").json()["piece"]["id"]
    return made, finish(signed_in, worker, the_file(), DOUBTS, second=the_file(), pages=PAGES,
                        readings={str(n): {"seen": n} for n in range(1, 5)})


def split(client, whole, part, **more):
    answer = client.post(f"/api/pieces/{whole}/split", json={"part": part, **more})
    assert answer.status_code == 200, answer.text
    made = client.get(f"/api/pieces/{answer.json()['piece']}").json()
    version = made["current_version_id"]
    return made, version, client.get(f"/api/versions/{version}").json(), \
        ET.fromstring(client.get(f"/api/versions/{version}/files/score.musicxml").content)


def sheets(client, made):
    sha, = rows(client, "SELECT sha FROM uploads WHERE piece_id = ?", made["id"])[0]
    with fitz.open(client.app.state.store.blob_path(sha)) as pdf:
        return [page.get_text().strip() for page in pdf]


def test_what_splitting_would_make_is_said_beforehand(signed_in, piece):
    said = signed_in.get(f"/api/pieces/{piece[0]}/split").json()
    assert [(p["part"], p["name"], p["title"], p["bars"], p["pages"], p["piece"]) for p in said["parts"]] == [
        ("P1", "Timpani", "Invented: Timpani", 14, [1, 2], None), ("P2", "Marimba", "Invented: Marimba", 9, [3], None),
        ("P4", "Drums", "Invented: Drums", 7, [3, 4], None)]


def test_each_takes_its_own_music_its_pages_and_nobody_elses(signed_in, piece):
    timpani, _, _, music = split(signed_in, piece[0], "P1")
    assert (timpani["title"], timpani["part"], timpani["scan_pages"]) == ("Invented: Timpani", "Timpani", 2)
    assert sheets(signed_in, timpani) == ["sheet 1", "sheet 2"]
    assert [len(p.findall("measure")) for p in music.findall("part")] == [14]
    assert music.findtext("work/work-title") == "Invented"       # its name stands beside it on the page, not in it
    marimba, _, _, music = split(signed_in, piece[0], "P2")
    assert sheets(signed_in, marimba) == ["sheet 3"]
    assert [p.get("id") for p in music.findall("part")] == ["P2", "P3"]          # two staves of one system stay together
    assert "printed-parts" not in ET.tostring(music, encoding="unicode")
    assert signed_in.get(f"/api/pieces/{marimba['id']}/scan/1.png").status_code == 200


def test_a_part_that_begins_later_begins_with_its_own_first_bar(signed_in, piece):
    drums, version, shown, music = split(signed_in, piece[0], "P4")
    bars = music.find("part").findall("measure")
    assert [bar.get("number") for bar in bars] == ["5", "6", "7", "8", "9", "10", "11"]
    assert bars[0].findtext("attributes/divisions") == "1" and not [b for b in bars if (b.get("id") or "").startswith("filled")]
    assert sheets(signed_in, drums) == ["sheet 3", "sheet 4"]
    spans = json.loads(signed_in.get(f"/api/versions/{version}/files/doubts.json").content)["pages"]
    assert [(s["page"], s["first_measure"], s["measures"], "part" in s) for s in spans] == [(1, 0, 3, False), (2, 3, 4, False)]
    assert [(d["kind"], d["measure"], d["page"], d["detail"]) for d in shown["doubts"]] == [
        ("bar-length", 4, 2, "see page 2"), ("sheet", None, 1, "short"), ("text", None, None, "short")]
    assert signed_in.get(f"/api/versions/{version}/view/page").json()["pages"] == 1


def test_its_doubts_keep_their_answers_and_what_they_offer(signed_in, piece):
    signed_in.put(f"/api/versions/{piece[1]}/doubts/2", json={"state": "right"})
    signed_in.put(f"/api/versions/{piece[1]}/doubts/1", json={"state": "wrong"})
    _, version, shown, _ = split(signed_in, piece[0], "P2")
    assert [(d["part"], d["measure"], d["state"]) for d in shown["doubts"]] == [("P3", 2, "right"), (None, None, "open"), (None, None, "open")]
    files = dict(rows(signed_in, "SELECT name, sha FROM version_files WHERE version_id = ?", version))
    store = signed_in.app.state.store
    assert json.loads(store.blob_path(files["page-readings.json"]).read_bytes()) == {"1": {"seen": 3}}
    second = ET.parse(store.blob_path(files["second.musicxml"])).getroot()
    assert [p.get("id") for p in second.findall("part")] == ["P2", "P3"]


def test_its_markings_come_along_to_its_own_bars_and_pages(signed_in, piece):
    whole, version = piece
    on = lambda name, measure, staff: {**ink(name, version, measure), "anchor": {**ink(name, version, measure)["anchor"], "staff": staff}}   # noqa: E731
    push(signed_in, whole, add(on("timpani-1", 2, 0)), add(on("marimba-low", 1, 2)), add(on("drums-0001", 6, 3)),
         add(on_scan("sheet-two", 2)), add(on_scan("sheet-three", 3)))
    assert [p["markings"] for p in signed_in.get(f"/api/pieces/{whole}/split").json()["parts"]] == [2, 2, 2]
    made, fresh, _, _ = split(signed_in, whole, "P4")
    got = signed_in.get(f"/api/pieces/{made['id']}/annotations").json()["added"]
    assert [(m["kind"], m["anchor"].get("measure"), m["anchor"].get("staff"), m["anchor"].get("page")) for m in got] == [
        ("ink", 2, 0, None), ("stamp", None, None, 1)]
    assert got[0]["anchor"]["version"] == fresh
    made, _, _, _ = split(signed_in, whole, "P2")
    got = signed_in.get(f"/api/pieces/{made['id']}/annotations").json()["added"]
    assert [(m["anchor"].get("measure"), m["anchor"].get("staff")) for m in got] == [(1, 1), (None, None)]


def test_a_marking_drawn_on_an_earlier_reading_goes_to_the_bar_it_is_on_now(signed_in, worker, piece):
    whole, version = piece
    push(signed_in, whole, add(ink("drawn-early", version, 5)))
    signed_in.post(f"/api/pieces/{whole}/rescan")
    later = the_file()
    timpani = later.getroot().find("part")
    first = timpani.find("measure")
    extra = ET.fromstring('<measure number="0"><note><pitch><step>C</step><octave>2</octave></pitch><duration>4</duration></note></measure>')
    timpani.insert(1, extra)                # a bar more behind the first: everything after it one further on
    for other in later.getroot().findall("part")[1:]:
        other.append(ET.fromstring(f'<measure number="99" id="filled-{other.get("id")}-99"><note><rest/><duration>4</duration></note></measure>'))
    assert first is not None
    finish(signed_in, worker, later, DOUBTS, pages=[{**PAGES[0], "measures": 9}, {**PAGES[1], "first_measure": 9}, *PAGES[2:]])
    made, _, _, _ = split(signed_in, whole, "P1")
    got, = signed_in.get(f"/api/pieces/{made['id']}/annotations").json()["added"]
    assert got["anchor"]["measure"] == 6


def test_the_piece_it_came_from_is_as_it_was(signed_in, piece):
    whole, version = piece
    def all_of():
        return [rows(signed_in, f"SELECT * FROM {table} WHERE {key} = ?", ident) for table, key, ident in (
            ("pieces", "id", whole), ("versions", "piece_id", whole), ("uploads", "piece_id", whole), ("version_files", "version_id", version),
            ("annotations", "piece_id", whole), ("piece_events", "piece_id", whole))]
    before = all_of()
    for part in ("P1", "P2", "P4"):
        split(signed_in, whole, part)
    assert all_of() == before
    assert [bool(p["piece"]) for p in signed_in.get(f"/api/pieces/{whole}/split").json()["parts"]] == [True] * 3


def test_sent_twice_it_is_one_piece(signed_in, piece):
    a, b = (split(signed_in, piece[0], "P1", id="chosen-here")[0] for _ in range(2))
    assert a["id"] == b["id"] == "chosen-here"
    assert len([p for p in signed_in.get("/api/pieces").json() if p["title"] == "Invented: Timpani"]) == 1


def test_the_parts_of_a_book_are_called_after_their_own_pieces(signed_in, worker):
    whole = upload(signed_in, [("files", ("book.pdf", paper(4), "application/pdf"))], "A book").json()["piece"]["id"]
    tree = the_file(["March", "March", "Gallop"])
    for entry, title in zip(tree.getroot().iter("score-part"), ["March", "March", "March", "Gallop"]):     # as the reader names them
        entry.find("part-name").text = f"{title}: {entry.findtext('part-name')}"
    finish(signed_in, worker, tree, DOUBTS, pages=PAGES)
    made, _, _, music = split(signed_in, whole, "P4")
    assert (made["title"], made["part"]) == ("Gallop: Drums", "Drums")
    assert music.findtext("work/work-title") == "Gallop" and music.findtext("part-list/score-part/part-name") == "Drums"


def test_photographed_pages_go_along_one_by_one(signed_in, worker):
    import io
    from PIL import Image
    def photo(shade):
        held = io.BytesIO()
        Image.new("L", (60, 80), shade).save(held, "PNG")
        return held.getvalue()
    whole = upload(signed_in, [("files", (f"{k}.png", photo(40 * k), "image/png")) for k in range(1, 5)]).json()["piece"]["id"]
    finish(signed_in, worker, the_file(), DOUBTS, pages=PAGES)
    made, _, _, _ = split(signed_in, whole, "P4")
    assert rows(signed_in, "SELECT position, filename FROM uploads WHERE piece_id = ? ORDER BY position", made["id"]) == [(0, "3.png"), (1, "4.png")]


def test_a_piece_of_one_part_or_one_score_is_not_split(signed_in, worker):
    whole = upload(signed_in).json()["piece"]["id"]
    tree = the_file()
    tree.getroot().remove(tree.getroot().find("identification"))
    finish(signed_in, worker, tree, [])
    assert signed_in.post(f"/api/pieces/{whole}/split", json={"part": "P1"}).status_code == 409
