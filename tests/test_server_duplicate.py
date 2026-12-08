"""A piece duplicated through the API: a new piece naming the same files,
with every version, its doubts and answers, its details and settings; the
markings only when asked for, on the copy's own versions; in no set list."""

from tests.test_server_actions import finish
from tests.test_server_api import client, settings, signed_in, upload, worker  # noqa: F401
from tests.test_server_viewer import A, B, C, D, E, add, ink, on_scan, plain, push, remove

DOUBT = {"kind": "bar-length", "detail": "short", "page": 1, "part": "P1", "staff": None,
         "measure": 1, "number": "2", "suggestions": [], "resolved": ""}


def read_piece(client, worker, title="Prismatic"):
    piece = upload(client, title=title).json()["piece"]["id"]
    version = finish(client, worker, plain(A, B, C, D, E), [DOUBT])
    return piece, version


def copy(client, piece, **body):
    answer = client.post(f"/api/pieces/{piece}/duplicate", json=body)
    assert answer.status_code == 200, answer.text
    return answer.json()


def rows(client, sql, *args):
    with client.app.state.store.db(write=False) as db:
        return [tuple(r) for r in db.execute(sql, args).fetchall()]


def test_a_copy_is_a_new_piece_called_a_copy_with_the_same_originals(signed_in, worker):
    piece, _ = read_piece(signed_in, worker)
    made = copy(signed_in, piece)
    assert made["id"] != piece and made["title"] == "Prismatic (copy)"
    assert made["uploads"] == signed_in.get(f"/api/pieces/{piece}").json()["uploads"]
    assert made["scan_pages"] == 1
    # the same files by hash, not copies of the bytes
    assert (rows(signed_in, "SELECT position, sha FROM uploads WHERE piece_id = ?", made["id"])
            == rows(signed_in, "SELECT position, sha FROM uploads WHERE piece_id = ?", piece))
    assert signed_in.get(f"/api/pieces/{made['id']}/scan/1.png").status_code == 200
    # a person called it that: a reading does not rename it
    assert "title" in made["edited"]
    assert [p["id"] for p in signed_in.get("/api/pieces").json()].count(made["id"]) == 1


def test_a_copy_has_every_version_with_its_answers_and_the_current_one_current(signed_in, worker):
    piece, first = read_piece(signed_in, worker)
    signed_in.put(f"/api/versions/{first}/doubts/0", json={"state": "wrong"})
    signed_in.post(f"/api/pieces/{piece}/rescan")
    second = finish(signed_in, worker, plain(A, B, C, D, A), [DOUBT])
    signed_in.put(f"/api/versions/{second}/doubts/0", json={"state": "right"})
    made = copy(signed_in, piece)
    old = signed_in.get(f"/api/pieces/{piece}/versions").json()
    new = signed_in.get(f"/api/pieces/{made['id']}/versions").json()
    assert len(new) == len(old) == 2
    assert not {v["id"] for v in new} & {v["id"] for v in old}
    # read by the engines still: a job names each of them in the copy too
    assert [(v["what"], v["current"]) for v in new] == [(v["what"], v["current"]) for v in old]
    assert made["current_version_id"] == new[1]["id"]
    assert made["versions"][1]["parent_id"] == made["versions"][0]["id"]
    assert signed_in.get(f"/api/versions/{new[0]['id']}").json()["doubts"][0]["state"] == "wrong"
    assert signed_in.get(f"/api/versions/{new[1]['id']}").json()["doubts"][0]["state"] == "right"
    assert (signed_in.get(f"/api/versions/{new[1]['id']}/files/score.musicxml").text
            == signed_in.get(f"/api/versions/{second}/files/score.musicxml").text)


def test_answering_a_doubt_in_the_copy_leaves_the_original_alone(signed_in, worker):
    piece, version = read_piece(signed_in, worker)
    made = copy(signed_in, piece)
    signed_in.put(f"/api/versions/{made['current_version_id']}/doubts/0", json={"state": "wrong"})
    assert signed_in.get(f"/api/versions/{version}").json()["doubts"][0]["state"] == "open"


def test_the_markings_go_with_it_only_when_asked_and_land_on_the_copys_versions(signed_in, worker):
    piece, version = read_piece(signed_in, worker)
    push(signed_in, piece, add(ink("ink-on-bar-two", version, 1)), add(on_scan("stamp-on-page")),
         add(ink("taken-off-again", version, 2)))
    push(signed_in, piece, remove("taken-off-again"))
    assert signed_in.get(f"/api/pieces/{piece}").json()["markings"] == 2

    without = copy(signed_in, piece)
    assert without["markings"] == 0
    assert signed_in.get(f"/api/pieces/{without['id']}/annotations").json()["added"] == []

    marked = copy(signed_in, piece, markings=True)
    assert marked["markings"] == 2
    added = signed_in.get(f"/api/pieces/{marked['id']}/annotations?history=0").json()
    by_kind = {m["kind"]: m for m in added["added"]}
    assert set(by_kind) == {"ink", "stamp"}
    assert by_kind["ink"]["anchor"]["version"] == marked["current_version_id"]
    assert by_kind["ink"]["anchor"]["measure"] == 1
    assert by_kind["stamp"]["anchor"] == on_scan("x")["anchor"]
    assert not {m["id"] for m in added["added"]} & {"ink-on-bar-two", "stamp-on-page"}
    # the undo list starts empty: undoing here must not reach the original
    assert added["history"]["actions"] == []
    # and taking one off the copy leaves the original's
    push(signed_in, marked["id"], remove(by_kind["ink"]["id"]))
    assert signed_in.get(f"/api/pieces/{piece}").json()["markings"] == 2


def test_the_copy_plays_as_the_piece_did_and_is_in_no_set_list(signed_in, worker):
    piece, _ = read_piece(signed_in, worker)
    signed_in.put(f"/api/viewer-settings/piece/{piece}", json={"paper": "night"})
    listed = signed_in.post("/api/setlists", json={"name": "Gig", "items": [{"piece_id": piece}]}).json()
    made = copy(signed_in, piece)
    assert signed_in.get("/api/viewer-settings").json()["pieces"][made["id"]] == {"paper": "night"}
    for one in [listed, *signed_in.get("/api/setlists").json()]:
        items = signed_in.get(f"/api/setlists/{one['id']}").json()["items"]
        assert [i["piece_id"] for i in items] == [piece]


def test_sent_twice_under_one_id_it_is_one_copy(signed_in, worker):
    piece, _ = read_piece(signed_in, worker)
    first = copy(signed_in, piece, id="copy-of-the-piece")
    again = copy(signed_in, piece, id="copy-of-the-piece")
    assert first["id"] == again["id"] == "copy-of-the-piece"
    titles = [p["title"] for p in signed_in.get("/api/pieces").json()]
    assert titles.count("Prismatic (copy)") == 1
    assert signed_in.post(f"/api/pieces/{piece}/duplicate", json={"id": "no!"}).status_code == 422


def test_deleting_the_original_leaves_the_copy_whole(signed_in, worker):
    piece, version = read_piece(signed_in, worker)
    music = signed_in.get(f"/api/versions/{version}/files/score.musicxml").text
    made = copy(signed_in, piece)
    assert signed_in.delete(f"/api/pieces/{piece}").status_code == 204
    assert signed_in.get(f"/api/pieces/{made['id']}/scan/1.png").status_code == 200
    kept = signed_in.get(f"/api/versions/{made['current_version_id']}/files/score.musicxml")
    assert kept.status_code == 200 and kept.text == music


def test_the_copys_history_is_the_originals_and_says_where_it_came_from(signed_in, worker):
    piece, version = read_piece(signed_in, worker)
    signed_in.put(f"/api/versions/{version}/doubts/0", json={"state": "wrong"})
    push(signed_in, piece, add(ink("ink-on-bar-two", version, 1)))
    made = copy(signed_in, piece, markings=True)
    lines = [e["line"] for e in signed_in.get(f"/api/pieces/{made['id']}/events").json()["events"]]
    assert lines[0] == "Made as a copy of Prismatic, with its markings"
    original = [e["line"] for e in signed_in.get(f"/api/pieces/{piece}/events").json()["events"]
                if e["kind"] != "drawing"]
    assert lines[1:] == original
    plain_copy = copy(signed_in, piece)
    said = signed_in.get(f"/api/pieces/{plain_copy['id']}/events").json()["events"][0]["line"]
    assert said == "Made as a copy of Prismatic, without its markings"


def test_a_piece_with_no_reading_is_copied_as_its_original(signed_in):
    piece = upload(signed_in).json()["piece"]["id"]
    made = copy(signed_in, piece)
    assert made["current_version_id"] is None and made["versions"] == []
    # the reading waiting is the original's, not the copy's
    assert made["job"] is None
    assert signed_in.get(f"/api/pieces/{piece}").json()["job"]["state"] == "queued"


def test_a_copy_of_a_written_out_part_is_not_taken_for_the_part(signed_in):
    flute, snare = {"name": "Flute"}, {"name": "Snare drum", "clefs": ["percussion"], "lines": 1}
    score = signed_in.post("/api/pieces/new", json={"title": "Duo", "instruments": [flute, snare],
                                                    "bars": 3}).json()
    at = f"/api/pieces/{score['piece']}/parts"
    part = signed_in.post(at, json={"parts": ["P1"]}).json()[0]["piece"]
    made = copy(signed_in, part)
    assert made["title"] == "Duo (copy)"
    assert signed_in.get(at).json()[0]["piece"] == part


def test_the_part_name_goes_with_it_and_a_measuring_piece_s_copy_is_listed(signed_in):
    run = signed_in.post("/api/pieces/new", json={"title": "Run", "bars": 2, "measuring": True,
                                                  "instruments": [{"name": "Flute"}]}).json()["piece"]
    signed_in.put(f"/api/pieces/{run}", json={"part": "Percussion 2"})
    made = copy(signed_in, run)
    assert made["part"] == "Percussion 2" and "part" in made["edited"]
    assert signed_in.get(f"/api/pieces/{run}").json()["measuring"] is True
    assert made["measuring"] is False


def test_a_piece_that_is_not_there_cannot_be_copied(signed_in):
    assert signed_in.post("/api/pieces/nothing-here/duplicate", json={}).status_code == 404
