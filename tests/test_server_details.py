"""A piece's details through the API: filled by a reading, set by a person,
and a person's never overwritten.

No engine: a worker's result is posted by hand, its file carrying the front
matter the way `front_matter.apply` leaves it.
"""

import json
import sqlite3

from sheeets import front_matter
from sheeets.server import details
from sheeets.server.config import Settings
from sheeets.server.store import SCHEMA, Store
from tests.test_edits import FOUR, score
from tests.test_server_actions import current, finish, music, sidecar
from tests.test_server_api import (_pdf, client, settings, signed_in, upload,  # noqa: F401
                                   worker)
from sheeets import edits


def read_file(**stated):
    tree = edits.finish(score(FOUR, FOUR, FOUR))
    for role, words in stated.items():
        front_matter.set_field(tree, role, words)
    return tree


def piece_of(client, piece):
    return client.get(f"/api/pieces/{piece}").json()


def test_a_reading_fills_the_details_nobody_set_and_offers_its_title(signed_in, worker):
    piece = upload(signed_in, title="").json()["piece"]
    assert piece["title"] == "scan" and piece["composer"] == "" and piece["edited"] == []
    finish(signed_in, worker, read_file(title="Nocturne", composer="Edvard Solheim",
                                        arranger="J. P. Whitcombe", part="Clarinet in Bb 1",
                                        subtitle="for band"), [])
    told = piece_of(signed_in, piece["id"])
    assert told["title"] == "scan"                      # not renamed behind anyone's back
    assert told["read"]["title"] == "Nocturne"          # offered
    assert (told["composer"], told["arranger"], told["part"], told["subtitle"]) == (
        "Edvard Solheim", "J. P. Whitcombe", "Clarinet in Bb 1", "for band")
    assert told["instrument"] == ""                     # a part's name lists no instruments
    listed = signed_in.get("/api/pieces").json()[0]
    assert listed["composer"] == "Edvard Solheim" and listed["read"]["title"] == "Nocturne"


def test_the_worker_is_told_whether_a_person_named_the_piece(signed_in, worker):
    upload(signed_in, title="")
    claimed = signed_in.post("/api/worker/claim", headers=worker).json()
    assert claimed["piece"] == {"id": claimed["piece"]["id"], "title": "scan", "named": False}
    job = claimed["job"]["id"]
    signed_in.post(f"/api/worker/jobs/{job}/failure", headers=worker, json={"error": "x"})
    upload(signed_in, title="Radetzky")
    claimed = None
    for _ in range(4):
        answer = signed_in.post("/api/worker/claim", headers=worker)
        if answer.status_code == 200 and answer.json()["piece"]["title"] == "Radetzky":
            claimed = answer.json()
            break
    assert claimed and claimed["piece"]["named"] is True


def test_a_detail_a_person_sets_goes_into_the_file_as_a_new_version_and_is_on_record(
        signed_in, worker):
    piece = upload(signed_in, title="").json()["piece"]["id"]
    first = finish(signed_in, worker, read_file(composer="Mikhail Gum"), [])
    done = signed_in.put(f"/api/pieces/{piece}", json={"composer": "Mikhail Glinka",
                                                       "part": "Timpani"})
    assert done.status_code == 200, done.text
    told = done.json()
    assert told["composer"] == "Mikhail Glinka" and told["part"] == "Timpani"
    assert told["edited"] == ["composer", "part"]
    second = told["version"]
    assert second and second != first and current(signed_in, piece) == second
    assert front_matter.fields(music(signed_in, second)) == {
        "composer": "Mikhail Glinka", "part": "Timpani"}
    assert front_matter.fields(music(signed_in, first)) == {"composer": "Mikhail Gum"}
    record = signed_in.get(f"/api/versions/{second}/edits").json()
    assert [(op["op"], op["field"], op["said"]) for op in record["ops"]] == [
        ("front", "composer", "the composer set to “Mikhail Glinka”"),
        ("front", "part", "the part name set to “Timpani”")]


def test_the_instruments_are_the_library_s_and_make_no_version(signed_in, worker):
    piece = upload(signed_in, title="").json()["piece"]["id"]
    first = finish(signed_in, worker, read_file(part="Percussion 2"), [])
    told = signed_in.put(f"/api/pieces/{piece}",
                         json={"instrument": "Marimba, Tam-tam"}).json()
    assert (told["instrument"], told["part"]) == ("Marimba, Tam-tam", "Percussion 2")
    assert told["edited"] == ["instrument"] and told["version"] is None
    assert current(signed_in, piece) == first
    # and a later reading leaves them as the person set them
    signed_in.post(f"/api/pieces/{piece}/rescan")
    again = finish(signed_in, worker, read_file(part="Glockenspiel, Snare Drum"), [])
    told = piece_of(signed_in, piece)
    assert (told["instrument"], told["part"]) == ("Marimba, Tam-tam", "Percussion 2")
    assert front_matter.fields(music(signed_in, again))["part"] == "Glockenspiel, Snare Drum"
    assert sidecar(signed_in, again)["doubts"] == []    # nothing of the file's was overridden


def test_setting_a_detail_to_what_it_is_makes_no_version(signed_in, worker):
    piece = upload(signed_in, title="").json()["piece"]["id"]
    first = finish(signed_in, worker, read_file(composer="A. B."), [])
    told = signed_in.put(f"/api/pieces/{piece}", json={"composer": "A. B."}).json()
    assert told["version"] is None and current(signed_in, piece) == first


def test_a_later_reading_does_not_overwrite_what_a_person_set_and_says_what_it_read(
        signed_in, worker):
    piece = upload(signed_in, title="").json()["piece"]["id"]
    finish(signed_in, worker, read_file(composer="Mikhail Gum", arranger="X. Y."), [])
    signed_in.put(f"/api/pieces/{piece}", json={"composer": "Mikhail Glinka"})
    assert signed_in.post(f"/api/pieces/{piece}/rescan").status_code == 200
    again = finish(signed_in, worker, read_file(composer="Mikhail Gum", arranger="X. Z."), [])
    told = piece_of(signed_in, piece)
    assert told["composer"] == "Mikhail Glinka"         # the person's
    assert told["arranger"] == "X. Z."                  # nobody set it: the reading's
    assert front_matter.fields(music(signed_in, again))["composer"] == "Mikhail Glinka"
    said = sidecar(signed_in, again)["doubts"]
    assert [(d["kind"], d["resolved"]) for d in said] == [("front-matter", "kept as you set it")]
    assert "this reading had “Mikhail Gum”" in said[0]["detail"]
    assert told["read"]["composer"] == "Mikhail Glinka"


def test_a_detail_set_before_the_piece_is_read_is_waiting_for_the_reading(signed_in, worker):
    piece = upload(signed_in, title="").json()["piece"]["id"]
    told = signed_in.put(f"/api/pieces/{piece}", json={"composer": "Clara Lindqvist"}).json()
    assert told["version"] is None and told["composer"] == "Clara Lindqvist"
    version = finish(signed_in, worker, read_file(), [])
    assert front_matter.fields(music(signed_in, version))["composer"] == "Clara Lindqvist"
    assert sidecar(signed_in, version)["doubts"] == []  # the reading had nothing to differ from


def test_a_rename_is_the_person_s_title_from_then_on_and_goes_into_the_file(signed_in, worker):
    piece = upload(signed_in, title="").json()["piece"]["id"]
    finish(signed_in, worker, read_file(title="Nocturne"), [])
    told = signed_in.put(f"/api/pieces/{piece}", json={"title": "Nocturne (clarinet)"}).json()
    assert told["title"] == "Nocturne (clarinet)" and "title" in told["edited"]
    assert front_matter.fields(music(signed_in, told["version"]))["title"] == \
        "Nocturne (clarinet)"
    assert told["read"]["title"] == "Nocturne"          # what the page prints is still shown


def test_movements_are_listed_follow_an_edit_and_are_the_person_s_once_touched(
        signed_in, worker):
    piece = upload(signed_in, title="").json()["piece"]["id"]
    tree = read_file()
    front_matter.set_movement(tree, 2, "II", "II. Andante")
    first = finish(signed_in, worker, tree, [])
    assert piece_of(signed_in, piece)["movements"] == [
        {"measure": 2, "number": "II", "title": "II. Andante"}]
    seen = signed_in.post(f"/api/versions/{first}/edit/preview", json={"ops": [
        {"op": "movement", "measure": 2, "to": 1}]}).json()
    assert seen["front"]["movements"] == [{"measure": 1, "number": "II", "title": "II. Andante"}]
    saved = signed_in.post(f"/api/versions/{first}/edits", json={"ops": [
        {"op": "movement", "measure": 2, "to": 1},
        {"op": "front", "field": "subtitle", "text": "Two pieces"}]})
    assert saved.status_code == 200, saved.text
    told = piece_of(signed_in, piece)
    assert told["movements"] == [{"measure": 1, "number": "II", "title": "II. Andante"}]
    assert told["subtitle"] == "Two pieces" and told["edited"] == ["movements", "subtitle"]
    # read again, the same number of bars: the person's start stands
    signed_in.post(f"/api/pieces/{piece}/rescan")
    fresh = read_file()
    front_matter.set_movement(fresh, 2, "II", "II. Andante")
    again = finish(signed_in, worker, fresh, [])
    assert [m["measure"] for m in front_matter.movements(music(signed_in, again))] == [1]
    assert piece_of(signed_in, piece)["subtitle"] == "Two pieces"


def test_a_version_says_what_was_read_off_the_page(signed_in, worker):
    upload(signed_in, title="")
    version = finish(signed_in, worker, read_file(), [])
    assert signed_in.get(f"/api/versions/{version}").json()["front_matter"] is None


def test_an_imported_file_s_own_details_are_the_piece_s(signed_in):
    tree = read_file(title="Aubade", composer="Louis Carpentier")
    from xml.etree import ElementTree as ET
    data = ET.tostring(tree.getroot(), encoding="UTF-8", xml_declaration=True)
    made = signed_in.post("/api/pieces/import",
                          files={"file": ("aubade.musicxml", data, "application/xml")})
    assert made.status_code == 200, made.text
    told = piece_of(signed_in, made.json()["piece"])
    assert told["title"] == "aubade" and told["read"]["title"] == "Aubade"
    assert told["composer"] == "Louis Carpentier"


def test_a_data_folder_from_before_the_details_gains_the_columns_and_keeps_its_pieces(tmp_path):
    """The deployed database holds real pieces: the columns are added, nothing
    else is touched, and an old piece answers with empty details."""
    old = SCHEMA.replace("CREATE TABLE IF NOT EXISTS pieces", "CREATE TABLE pieces")
    connection = sqlite3.connect(tmp_path / "sheeets.db")
    connection.executescript(old)
    connection.execute("INSERT INTO accounts VALUES ('a', 'me', 'x', 1.0)")
    connection.execute("INSERT INTO pieces (id, account_id, title, created) "
                       "VALUES ('p', 'a', 'Old piece', 2.0)")
    connection.commit()
    connection.close()
    store = Store(Settings(data=tmp_path))
    Store(Settings(data=tmp_path))      # and opening it twice adds nothing twice
    with store.db(write=False) as db:
        row = db.execute("SELECT * FROM pieces WHERE id = 'p'").fetchone()
    assert row["title"] == "Old piece" and row["composer"] == "" and row["edited_json"] == "{}"
    assert row["movements_json"] == "[]"


# ----------------------------------------------------------- the part's name

def test_the_line_heading_a_part_is_its_name_its_instruments_or_both():
    assert details.split_part("Percussion 2") == ("Percussion 2", "")
    assert details.split_part("Horn in F 3") == ("Horn in F 3", "")
    assert details.split_part("Percussion II") == ("Percussion II", "")
    assert details.split_part("Percussion") == ("Percussion", "")      # the mixed setup
    assert details.split_part("Tubular Bells, Percussion, Tam-tam, Marimba") == (
        "", "Tubular Bells, Percussion, Tam-tam, Marimba")
    assert details.split_part("Timpani") == ("Timpani", "Timpani")
    assert details.split_part("  ") == ("", "")


def test_a_file_s_name_gives_the_part_s_name_after_its_last_dash():
    assert details.part_of_name("Moon Dances - Percussion 2.pdf") == "Percussion 2"
    assert details.part_of_name("Moon Dances - Timpani.pdf") == "Timpani"
    assert details.part_of_name("Moon Dances - Percussion 1 (1).pdf") == "Percussion 1"
    assert details.part_of_name("Moon_Dances_-_Horn in F 1.pdf") == "Horn in F 1"
    assert details.part_of_name("Moon Dances - Allegro.pdf") == ""     # no instrument
    assert details.part_of_name("Percussion 2.pdf") == ""             # no dash: maybe the title
    assert details.part_of_name("scan.pdf") == ""


def test_an_upload_takes_its_part_s_name_from_its_file_name_and_a_reading_its_instruments(
        signed_in, worker):
    files = [("files", ("Moon Dances - Percussion 2.pdf", _pdf(), "application/pdf"))]
    piece = upload(signed_in, files=files, title="").json()["piece"]
    assert (piece["title"], piece["part"], piece["instrument"]) == (
        "Moon Dances - Percussion 2", "Percussion 2", "")
    finish(signed_in, worker, read_file(part="Tubular Bells, Tam-tam, Marimba"), [])
    told = piece_of(signed_in, piece["id"])
    assert (told["part"], told["instrument"]) == ("Percussion 2", "Tubular Bells, Tam-tam, Marimba")
    assert told["read"]["instrument"] == "Tubular Bells, Tam-tam, Marimba"
    assert "part" not in told["read"]                   # the page named no part


def test_keeping_the_title_stops_the_original_s_being_offered_for_good(signed_in, worker):
    piece = upload(signed_in, title="").json()["piece"]["id"]
    first = finish(signed_in, worker, read_file(title="Nocturne"), [])
    assert piece_of(signed_in, piece)["edited"] == []
    told = signed_in.put(f"/api/pieces/{piece}", json={"keep_title": True}).json()
    assert told["title"] == "scan" and told["edited"] == ["title"]
    assert told["version"] is None and current(signed_in, piece) == first
    assert told["read"]["title"] == "Nocturne"          # still known, no longer offered
    lines = [e["line"] for e in signed_in.get(f"/api/pieces/{piece}/events").json()["events"]]
    assert "Kept the title “scan”" in lines
    # read again: it is the person's title, and the worker is told so
    signed_in.post(f"/api/pieces/{piece}/rescan")
    claimed = signed_in.post("/api/worker/claim", headers=worker).json()
    assert claimed["piece"]["named"] is True
    finish_claimed = signed_in.post(f"/api/worker/jobs/{claimed['job']['id']}/failure",
                                    headers=worker, json={"error": "x"})
    assert finish_claimed.status_code == 200
    assert "title" in piece_of(signed_in, piece)["edited"]


def _old_folder(tmp_path, pieces, uploads=()):
    """A data folder from before the part's name, holding these pieces."""
    old = SCHEMA.replace("CREATE TABLE IF NOT EXISTS pieces", "CREATE TABLE pieces")
    connection = sqlite3.connect(tmp_path / "sheeets.db")
    connection.executescript(old)
    for column in ("subtitle", "composer", "arranger", "lyricist", "instrument"):
        connection.execute(f"ALTER TABLE pieces ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
    for column, default in (("movements_json", "[]"), ("read_json", "{}"), ("edited_json", "{}")):
        connection.execute(f"ALTER TABLE pieces ADD COLUMN {column} TEXT NOT NULL "
                           f"DEFAULT '{default}'")
    connection.execute("INSERT INTO accounts VALUES ('a', 'me', 'x', 1.0)")
    for piece, title, instrument, edited in pieces:
        connection.execute("INSERT INTO pieces (id, account_id, title, created, instrument, "
                           "edited_json) VALUES (?, 'a', ?, 2.0, ?, ?)",
                           (piece, title, instrument, edited))
    for piece, name in uploads:
        connection.execute("INSERT INTO uploads VALUES (?, 0, ?, ?, 'pdf')",
                           (piece, "0" * 64, name))
    connection.commit()
    connection.close()


def test_a_data_folder_from_before_the_part_s_name_has_it_moved_out_of_the_instrument(tmp_path):
    """The deployed pieces: an `instrument` that is a part's name becomes the
    part's, a list stays the instruments, a single name is both, the file's
    name fills a part still empty, and who set what stays theirs."""
    _old_folder(tmp_path, [
        ("p1", "Moon Dances - Percussion 3", "Percussion 3", '{"part": true, "title": true}'),
        ("p2", "Moon Dances - Percussion 2", "Tubular Bells, Tam-tam, Marimba", '{"title": true}'),
        ("p3", "Moon Dances - Timpani", "Timpani", '{}'),
        ("p4", "Moon Dances - Percussion 1", "Glockenspiel, Snare Drum", '{"part": true}'),
        ("p5", "Night March", "", '{}'),
    ], uploads=[("p1", "Moon Dances - Percussion 3.pdf"), ("p2", "Moon Dances - Percussion 2.pdf"),
                ("p3", "Moon Dances - Timpani.pdf"), ("p4", "Moon Dances - Percussion 1 (1).pdf"),
                ("p5", "Night March.pdf")])
    store = Store(Settings(data=tmp_path))
    Store(Settings(data=tmp_path))      # opened again: nothing is done twice
    with store.db(write=False) as db:
        rows = {r["id"]: r for r in db.execute("SELECT * FROM pieces")}
    got = {k: (r["part"], r["instrument"], json.loads(r["edited_json"])) for k, r in rows.items()}
    assert got == {
        "p1": ("Percussion 3", "", {"part": True, "title": True}),
        "p2": ("Percussion 2", "Tubular Bells, Tam-tam, Marimba", {"title": True}),
        "p3": ("Timpani", "Timpani", {}),
        "p4": ("Percussion 1", "Glockenspiel, Snare Drum", {"instrument": True}),
        "p5": ("", "", {}),
    }
    assert {r["title"] for r in rows.values()} == {
        "Moon Dances - Percussion 3", "Moon Dances - Percussion 2", "Moon Dances - Timpani",
        "Moon Dances - Percussion 1", "Night March"}       # nothing else touched


def test_the_measuring_run_s_old_pieces_are_marked_by_their_title_and_original(tmp_path):
    _old_folder(tmp_path, [
        ("m1", "Measuring run (part)", "Percussion 1", '{"title": true}'),
        ("m2", "Measuring run (score)", "", '{"title": true}'),
        ("m3", "Measuring run", "", '{"title": true}'),
        ("r1", "Measuring run (part)", "", '{"title": true}'),     # a person's scan, so named
        ("r2", "Nocturne", "", '{}'),
    ], uploads=[("m1", "original.pdf"), ("m2", "original.pdf"), ("r1", "my scan.pdf"),
                ("r2", "original.pdf")])
    store = Store(Settings(data=tmp_path))
    with store.db(write=False) as db:
        marked = {r[0] for r in db.execute("SELECT id FROM pieces WHERE measuring = 1")}
    assert marked == {"m1", "m2", "m3"}


def test_the_measuring_run_marks_the_pieces_it_makes(signed_in):
    files = [("files", ("original.pdf", _pdf(), "application/pdf"))]
    mine = signed_in.post("/api/pieces", files=files, data={"title": "Run", "read": "0",
                                                             "measuring": "1"}).json()["piece"]
    theirs = upload(signed_in).json()["piece"]
    made = signed_in.post("/api/pieces/new", json={"title": "Run", "bars": 2, "measuring": True,
                                                   "instruments": [{"name": "Marimba",
                                                                    "clefs": ["treble"]}]})
    assert made.status_code == 200, made.text
    listed = {p["id"]: p["measuring"] for p in signed_in.get("/api/pieces").json()}
    assert listed == {mine["id"]: True, theirs["id"]: False, made.json()["piece"]: True}
    assert signed_in.get(f"/api/pieces/{mine['id']}").json()["measuring"] is True
