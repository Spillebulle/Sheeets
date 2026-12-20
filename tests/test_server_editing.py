"""The library, the editor and the formats through the API.

No engine.  A worker's result is posted by hand, then edited: every save is a
new version with the old one untouched, and an edit list that cannot be
applied makes nothing.
"""

import io
import json
import zipfile
from xml.etree import ElementTree as ET

import pytest

from sheeets import formats, notes
from tests.test_edits import FOUR, note, score
from tests.test_server_actions import current, finish, music, shown, sidecar
from tests.test_server_api import (client, settings, signed_in, upload,  # noqa: F401
                                   worker)
from sheeets import edits


def plain(*bars, **how):
    return edits.finish(score(*bars, **how))


def doubt(measure, number, kind="engines-differ"):
    return {"kind": kind, "detail": f"bar {number}", "page": 1, "part": "P1", "staff": 1,
            "measure": measure, "number": number, "suggestions": [], "resolved": ""}


@pytest.fixture
def read(signed_in, worker):
    """A piece read as three bars of four quarters, with a doubt on bar 2 and one on bar 3."""
    piece = upload(signed_in).json()["piece"]["id"]
    version = finish(signed_in, worker, plain(FOUR, FOUR, FOUR), [doubt(1, "2"), doubt(2, "3")])
    return signed_in, piece, version


def pitches(tree, bar=0):
    return [e.pitch for e in notes.staves(tree)[0].bars[bar].events]


MOVE = {"op": "move", "part": "P1", "measure": 0, "notes": [0], "steps": 1}
SHORT = {"op": "delete", "part": "P1", "measure": 1, "notes": [3]}


# ------------------------------------------------------------- the library


def test_a_piece_is_renamed_and_an_empty_title_is_refused(read):
    client, piece, _ = read
    done = client.put(f"/api/pieces/{piece}", json={"title": "  Radetzky, snare  "})
    assert done.status_code == 200 and done.json()["title"] == "Radetzky, snare"
    assert client.get(f"/api/pieces/{piece}").json()["title"] == "Radetzky, snare"
    assert client.put(f"/api/pieces/{piece}", json={"title": "  "}).status_code == 422
    assert client.put("/api/pieces/nope", json={"title": "x"}).status_code == 404


def test_the_versions_of_a_piece_say_how_each_was_made_and_which_is_current(read):
    client, piece, first = read
    second = client.post(f"/api/versions/{first}/edits", json={"ops": [MOVE]}).json()["version"]
    client.put(f"/api/versions/{second}/doubts/0", json={"state": "right"})
    listed = client.get(f"/api/pieces/{piece}/versions").json()
    assert [(v["id"], v["kind"], v["parent_id"], v["current"]) for v in listed] == [
        (first, "reading", None, False), (second, "edit", first, True)]
    assert listed[0]["what"].startswith("Read by copisteria")
    assert listed[1]["what"] == "Edited: 1 change in 1 bar"
    assert [(v["doubts"], v["doubts_open"]) for v in listed] == [(2, 2), (2, 1)]


def test_the_versions_come_a_page_at_a_time_newest_first_with_the_current_one_beside(read):
    """The library asked for every version, with its doubts read, each time a
    piece was unfolded: 4.3 s and 42 kB for a piece of 238 versions on the
    server (2026-12-20).  A page reads only its own rows."""
    client, piece, first = read
    second = client.post(f"/api/versions/{first}/edits", json={"ops": [MOVE]}).json()["version"]
    third = client.post(f"/api/versions/{second}/edits", json={"ops": [SHORT]}).json()["version"]
    client.put(f"/api/pieces/{piece}", json={"current_version_id": first})
    page = client.get(f"/api/pieces/{piece}/versions?limit=2").json()
    assert [v["id"] for v in page["versions"]] == [third, second]
    assert page["total"] == 3 and page["next"] == second
    # the current one is said even where it is on a later page
    assert page["current"]["id"] == first and page["current"]["current"]
    assert page["current"]["doubts"] == 2
    rest = client.get(f"/api/pieces/{piece}/versions?limit=2&before={page['next']}").json()
    assert [v["id"] for v in rest["versions"]] == [first] and rest["next"] is None
    alone = client.get(f"/api/pieces/{piece}/versions?limit=0").json()
    assert alone["versions"] == [] and alone["current"]["id"] == first and alone["total"] == 3
    # asked bare, the whole list as before, for the apps that ask so
    assert [v["id"] for v in client.get(f"/api/pieces/{piece}/versions").json()] == [first, second, third]
    assert client.get(f"/api/pieces/{piece}/versions?limit=2&before=nope").status_code == 404
    assert client.get(f"/api/pieces/{piece}/versions?limit=500").status_code == 422


def test_an_earlier_version_can_be_made_the_current_one_again(read):
    client, piece, first = read
    client.post(f"/api/versions/{first}/edits", json={"ops": [MOVE]})
    back = client.put(f"/api/pieces/{piece}", json={"current_version_id": first})
    assert back.status_code == 200 and current(client, piece) == first
    assert client.put(f"/api/pieces/{piece}",
                      json={"current_version_id": "nope"}).status_code == 404


# -------------------------------------------------------------- the editor


def test_a_preview_draws_the_edited_page_and_stores_nothing(read):
    client, piece, version = read
    seen = client.post(f"/api/versions/{version}/edit/preview", json={"ops": [MOVE]})
    assert seen.status_code == 200, seen.text
    told = seen.json()
    assert told["pages"] == 1 and told["page"] == 1 and told["measures"] == 3
    assert 'id="m-0-0"' in told["svg"] and 'id="n-0-0-3"' in told["svg"]
    assert told["select"] == ["n-0-0-0"] and told["said"] == ["1 note moved in bar 1"]
    first = told["bars"][0]
    assert first["edited"] and first["events"][0]["spelled"] == "D4" and first["was"] == 0
    assert told["numbers"] == ["1", "2", "3"] and told["scan_pages"] == [1, 1, 1]
    assert pitches(music(client, version)) == ["C4", "D4", "E4", "F4"]
    assert len(client.get(f"/api/pieces/{piece}").json()["versions"]) == 1


def test_a_preview_with_no_edits_is_the_version_as_it_is_with_ids_to_touch(read):
    client, _, version = read
    told = client.post(f"/api/versions/{version}/edit/preview", json={}).json()
    assert told["flags"] == [] and told["select"] == [] and len(told["bars"]) == 3
    assert not any(bar["edited"] for bar in told["bars"])


def test_a_preview_says_every_bar_that_does_not_add_up(read):
    client, _, version = read
    told = client.post(f"/api/versions/{version}/edit/preview", json={"ops": [SHORT]}).json()
    assert told["flags"] == [{"part": "P1", "measure": 1, "number": "2", "expected": "4",
                              "length": "3", "edited": True}]
    assert [bar["adds_up"] for bar in told["bars"]] == [True, False, True]


def test_an_edit_that_cannot_be_applied_is_refused_with_which_one_it_was(read):
    client, _, version = read
    bad = {"op": "tie", "part": "P1", "measure": 0, "notes": [2]}
    seen = client.post(f"/api/versions/{version}/edit/preview", json={"ops": [MOVE, bad]})
    assert seen.status_code == 409
    assert seen.json()["detail"]["op"] == 1 and "same note" in seen.json()["detail"]["message"]
    saved = client.post(f"/api/versions/{version}/edits", json={"ops": [MOVE, bad]})
    assert saved.status_code == 409


def test_undoing_is_the_same_list_one_shorter_and_gives_the_bar_back(read):
    client, _, version = read
    longer = client.post(f"/api/versions/{version}/edit/preview",
                         json={"ops": [MOVE, SHORT]}).json()
    shorter = client.post(f"/api/versions/{version}/edit/preview", json={"ops": [MOVE]}).json()
    assert len(longer["flags"]) == 1 and shorter["flags"] == []
    assert len(shorter["bars"][1]["events"]) == 4


def test_a_preview_follows_the_bar_asked_for_onto_its_page(read):
    client, _, version = read
    told = client.post(f"/api/versions/{version}/edit/preview",
                       json={"ops": [], "focus": {"part": 0, "measure": 2}}).json()
    assert told["page"] == 1
    assert client.post(f"/api/versions/{version}/edit/preview",
                       json={"ops": [], "page": 9}).json()["page"] == 1


def test_a_score_of_two_parts_sends_the_bars_of_both_for_the_page(signed_in, worker):
    """Verovio draws the parts' bars as one measure under the first part's
    id; the editor needs the second part's bar to know what was tapped."""
    upload(signed_in)
    version = finish(signed_in, worker, plain(FOUR, FOUR, parts=2), [])
    edit = {"op": "move", "part": "P2", "measure": 1, "notes": [0], "steps": 2}
    told = signed_in.post(f"/api/versions/{version}/edit/preview", json={"ops": [edit]}).json()
    assert [(b["part"], b["measure"]) for b in told["bars"]] == [
        ("P1", 0), ("P1", 1), ("P2", 0), ("P2", 1)]
    assert told["select"] == ["n-1-1-0"] and 'id="n-1-1-0"' in told["svg"]
    assert told["bars"][3]["events"][0]["spelled"] == "E4" and told["origins"] == [0, 1]


def test_saving_makes_a_new_version_from_the_one_edited_and_leaves_that_one_alone(read):
    client, piece, first = read
    client.put(f"/api/versions/{first}/doubts/1", json={"state": "wrong"})
    saved = client.post(f"/api/versions/{first}/edits", json={"ops": [MOVE]})
    assert saved.status_code == 200, saved.text
    second = saved.json()["version"]
    assert current(client, piece) == second and saved.json()["flags"] == []
    assert pitches(music(client, second)) == ["D4", "D4", "E4", "F4"]
    assert pitches(music(client, first)) == ["C4", "D4", "E4", "F4"]
    told = shown(client, second)
    assert told["parent_id"] == first and told["provenance"]["edited"] == {"ops": 1, "bars": 1}
    assert told["provenance"]["engines"] == "copisteria, checked by audiveris"
    assert [d["state"] for d in told["doubts"]] == ["open", "wrong"]     # answers carry over
    assert b"sheeets-" not in client.get(
        f"/api/versions/{second}/files/score.musicxml").content


def test_saving_nothing_is_refused(read):
    client, piece, version = read
    assert client.post(f"/api/versions/{version}/edits", json={"ops": []}).status_code == 422
    assert current(client, piece) == version


def test_the_record_of_an_edit_is_kept_with_the_version_it_made_and_only_that_one(read):
    client, _, first = read
    second = client.post(f"/api/versions/{first}/edits",
                         json={"ops": [MOVE, SHORT]}).json()["version"]
    made = client.get(f"/api/versions/{second}/edits").json()
    assert made["format"] == 1 and made["parent"] == first
    assert [(o["op"], o["measure"]) for o in made["ops"]] == [("move", 0), ("delete", 1)]
    assert [(b["measure"], b["was"]) for b in made["bars"]] == [(0, 0), (1, 1)]
    assert made["bars"][0]["before"][0] == "C4 quarter"
    assert made["bars"][0]["after"][0] == "D4 quarter"
    assert client.get(f"/api/versions/{first}/edits").status_code == 404
    third = client.post(f"/api/versions/{second}/edits", json={"ops": [MOVE]}).json()["version"]
    again = client.get(f"/api/versions/{third}/edits").json()
    assert again["parent"] == second and len(again["ops"]) == 1


def test_a_bar_left_not_adding_up_is_saved_as_made_and_listed_as_a_doubt(read):
    """Allowed and flagged, never repaired: the file holds three quarters in
    bar 2 and the doubts list says so until a later edit makes it add up."""
    client, _, first = read
    saved = client.post(f"/api/versions/{first}/edits", json={"ops": [SHORT]}).json()
    assert saved["flags"][0]["number"] == "2"
    second = saved["version"]
    assert len(pitches(music(client, second), 1)) == 3
    listed = shown(client, second)["doubts"]
    assert [d["kind"] for d in listed] == ["engines-differ", "engines-differ", "bar-length"]
    assert "holds 3 quarter notes" in listed[2]["detail"] and listed[2]["measure"] == 1
    # edited again and still short: said once, not twice
    third = client.post(f"/api/versions/{second}/edits", json={"ops": [MOVE | {"measure": 1}]}
                        ).json()["version"]
    assert [d["kind"] for d in shown(client, third)["doubts"]].count("bar-length") == 1
    # made to add up: the doubt stays on the list, settled
    mend = {"op": "insert", "part": "P1", "measure": 1, "after": 2, "step": "F", "octave": 4,
            "type": "quarter"}
    fourth = client.post(f"/api/versions/{third}/edits", json={"ops": [mend]}).json()
    assert fourth["flags"] == []
    assert "adds up now" in shown(client, fourth["version"])["doubts"][2]["resolved"]


def test_doubts_follow_their_bars_when_an_edit_puts_a_bar_in(read):
    client, _, first = read
    ops = [{"op": "insert-bar", "measure": 0, "where": "after"}]
    second = client.post(f"/api/versions/{first}/edits", json={"ops": ops}).json()["version"]
    assert [(d["measure"], d["number"]) for d in shown(client, second)["doubts"]] == [
        (2, "3"), (3, "4")]
    stored = sidecar(client, second)
    assert stored["measures"] == 4 and stored["pages"][0]["measures"] == 4
    made = client.get(f"/api/versions/{second}/edits").json()
    assert [(b["measure"], b["was"]) for b in made["bars"]] == [(1, None)]


def test_a_choice_on_a_doubt_after_an_edit_does_not_carry_the_edits_record_on(signed_in, worker):
    """`take` copies the files kept beside a version to the version it makes;
    the record of an edit describes one version only."""
    client = signed_in
    upload(client)
    tree, other = plain(FOUR, FOUR), plain(FOUR, note("G4") * 4)
    listed = [{**doubt(1, "2"), "suggestions": ["audiveris: G4 G4 G4 G4"]}]
    first = finish(client, worker, tree, listed, second=other)
    edited = client.post(f"/api/versions/{first}/edits", json={"ops": [MOVE]}).json()["version"]
    taken = client.post(f"/api/versions/{edited}/doubts/0/take")
    assert taken.status_code == 200, taken.text
    assert client.get(f"/api/versions/{taken.json()['version']}/edits").status_code == 404
    assert client.get(f"/api/versions/{edited}/edits").status_code == 200


def test_another_accounts_version_cannot_be_previewed_or_edited(read, client):
    signed, _, version = read
    token = signed.headers.pop("Authorization")
    assert client.post(f"/api/versions/{version}/edit/preview", json={}).status_code == 401
    assert client.post(f"/api/versions/{version}/edits", json={"ops": [MOVE]}).status_code == 401
    signed.headers["Authorization"] = token
    assert client.post("/api/versions/nope/edit/preview", json={}).status_code == 404


# ----------------------------------------------------------------- formats


def xml(tree) -> bytes:
    return ET.tostring(tree.getroot(), encoding="UTF-8", xml_declaration=True)


def send(client, path, name, data, **fields):
    return client.post(path, files={"file": (name, data, "application/octet-stream")},
                       data=fields)


def test_the_formats_are_listed_with_what_each_loses(signed_in):
    told = signed_in.get("/api/formats").json()
    assert [f["name"] for f in told["import"]][:2] == ["musicxml", "mxl"]
    names = {f["name"]: f for f in told["export"]}
    assert {"musicxml", "mxl", "mei", "midi", "pdf", "svg", "png", "lilypond"} <= set(names)
    assert not names["musicxml"]["lossy"] and names["midi"]["lossy"] and names["midi"]["note"]


def test_a_musicxml_file_is_imported_as_a_piece_with_no_scan_and_no_doubts(signed_in):
    made = send(signed_in, "/api/pieces/import", "March.musicxml", xml(plain(FOUR, FOUR)))
    assert made.status_code == 200, made.text
    piece, version = made.json()["piece"], made.json()["version"]
    told = signed_in.get(f"/api/pieces/{piece}").json()
    assert told["title"] == "March" and told["uploads"] == [] and told["scan_pages"] == 0
    assert told["current_version_id"] == version and told["job"] is None
    seen = shown(signed_in, version)
    assert seen["doubts"] == [] and seen["parent_id"] is None
    assert seen["provenance"]["imported"] == {"format": "musicxml", "filename": "March.musicxml",
                                              "lossy": False}
    assert "not read from an original" in seen["warnings"][0]
    assert signed_in.get(f"/api/pieces/{piece}/versions").json()[0]["kind"] == "import"
    assert pitches(music(signed_in, version), 1) == ["C4", "D4", "E4", "F4"]
    # and it can be edited like any other version
    assert signed_in.post(f"/api/versions/{version}/edit/preview", json={}).status_code == 200


def test_a_compressed_musicxml_file_is_imported_whatever_it_is_called(signed_in):
    packed = formats.exporter("mxl").write(xml(plain(FOUR)))
    made = send(signed_in, "/api/pieces/import", "from-musescore.zip", packed, title="Kit")
    assert made.status_code == 200 and made.json()["format"] == "mxl"
    assert signed_in.get(f"/api/pieces/{made.json()['piece']}").json()["title"] == "Kit"


def test_a_file_that_is_not_notation_is_refused_with_what_is_taken(signed_in):
    assert send(signed_in, "/api/pieces/import", "notes.txt", b"hello").status_code == 422
    bad = send(signed_in, "/api/pieces/import", "x.musicxml", b"<score-partwise><part/>")
    assert bad.status_code == 422 and "well-formed" in bad.json()["detail"]
    timewise = send(signed_in, "/api/pieces/import", "x.musicxml", b"<score-timewise/>")
    assert "score-partwise" in timewise.json()["detail"]
    assert signed_in.get("/api/pieces").json() == []


def test_a_corrected_file_comes_back_as_a_version_of_the_reading_it_corrects(read):
    """The path by which a reading corrected in MuseScore becomes an answer
    key: its parent is the reading, and the doubts stay on their bars even
    though the corrected file has a bar the reading lacks."""
    client, piece, first = read
    fixed = plain(FOUR, note("G4") * 4, FOUR, FOUR)        # a bar put in after bar 1
    made = send(client, f"/api/pieces/{piece}/versions/import", "fixed.musicxml", xml(fixed),
                proofread="all")
    assert made.status_code == 200, made.text
    second = made.json()["version"]
    assert made.json()["parent"] == first and current(client, piece) == second
    told = shown(client, second)
    assert told["parent_id"] == first
    assert told["provenance"]["imported"]["proofread"] == "all"
    assert told["provenance"]["engines"] == "copisteria, checked by audiveris"
    assert [(d["measure"], d["number"]) for d in told["doubts"]] == [(2, "3"), (3, "4")]
    assert sidecar(client, second)["pages"][0]["measures"] == 4
    assert client.get(f"/api/pieces/{piece}/versions").json()[1]["kind"] == "import"
    assert pitches(music(client, first), 1) == ["C4", "D4", "E4", "F4"]


def test_a_corrected_file_can_name_the_version_it_corrects(read):
    client, piece, first = read
    second = client.post(f"/api/versions/{first}/edits", json={"ops": [MOVE]}).json()["version"]
    made = send(client, f"/api/pieces/{piece}/versions/import", "fixed.musicxml",
                xml(plain(FOUR, FOUR, FOUR)), parent=first)
    assert made.json()["parent"] == first != second
    assert "edited" not in shown(client, made.json()["version"])["provenance"]
    assert send(client, f"/api/pieces/{piece}/versions/import", "f.musicxml",
                xml(plain(FOUR)), parent="nope").status_code == 404


def test_a_version_is_exported_in_each_format_that_can_be_written_here(read):
    client, _, version = read
    same = client.get(f"/api/versions/{version}/export/musicxml")
    assert same.content == client.get(f"/api/versions/{version}/files/score.musicxml").content
    packed = client.get(f"/api/versions/{version}/export/mxl")
    with zipfile.ZipFile(io.BytesIO(packed.content)) as archive:
        assert archive.namelist()[0] == "META-INF/container.xml"
        assert archive.read("score.musicxml") == same.content
    assert 'filename="score.mxl"' in packed.headers["content-disposition"]
    mei = client.get(f"/api/versions/{version}/export/mei")
    assert mei.status_code == 200 and mei.content.count(b"<note ") == 12
    assert client.get(f"/api/versions/{version}/export/midi").content[:4] == b"MThd"
    assert client.get(f"/api/versions/{version}/export/pdf").content[:4] == b"%PDF"
    for name in ("svg", "png"):
        with zipfile.ZipFile(io.BytesIO(
                client.get(f"/api/versions/{version}/export/{name}").content)) as archive:
            assert archive.namelist() == [f"page-01.{name}"]
    assert client.get(f"/api/versions/{version}/export/sibelius").status_code == 404


def test_the_page_formats_are_the_pages_the_player_sees(read):
    """The export drew the file with a toolkit of its own and missed what
    the view draws itself (a sign over four bars came out as a two-bar sign
    after empty bars, the owner 2026-12-20).  The pictures exported are the
    view's pages on an upright sheet, as kept."""
    client, _, version = read
    with zipfile.ZipFile(io.BytesIO(client.get(f"/api/versions/{version}/export/svg").content)) as archive:
        exported = archive.read("page-01.svg")
    assert exported == client.get(f"/api/versions/{version}/view/page/1.svg").content


def test_a_format_whose_program_is_missing_says_so_instead_of_failing(read, monkeypatch):
    client, _, version = read
    monkeypatch.setattr(type(formats.exporter("lilypond")), "available", lambda self: False)
    gone = client.get(f"/api/versions/{version}/export/lilypond")
    assert gone.status_code == 409 and "not installed" in gone.json()["detail"]
    assert not {f["name"]: f for f in client.get("/api/formats").json()["export"]}[
        "lilypond"]["available"]


def test_a_corrected_file_brought_in_as_the_page_is_marked_proofread_whole(read):
    """The join between the editor's import and the feedback module: a file
    corrected elsewhere and imported with proofread=all is an answer key, so
    every bar of it is vouched for; one imported without that is not."""
    client, piece, _ = read
    key = send(client, f"/api/pieces/{piece}/versions/import", "fixed.musicxml",
               xml(plain(FOUR, FOUR, FOUR)), proofread="all").json()["version"]
    marks = client.get(f"/api/versions/{key}/feedback").json()["proofread"]
    assert [(m["first"], m["last"], m["state"]) for m in marks] == [(None, None, "proofread")]
    with_no_claim = send(client, f"/api/pieces/{piece}/versions/import", "again.musicxml",
                         xml(plain(FOUR, note("G4") * 4, FOUR)), parent=key).json()["version"]
    later = client.get(f"/api/versions/{with_no_claim}/feedback").json()["proofread"]
    assert all(m["version_id"] == key for m in later)


def test_a_text_written_is_in_the_bars_sent_and_in_the_file_saved(read):
    client, _, version = read
    write = {"op": "text", "part": "P1", "measure": 1, "text": "Meno 1/4 = 66", "kind": "tempo",
             "placement": "above"}
    told = client.post(f"/api/versions/{version}/edit/preview", json={"ops": [write]}).json()
    assert [t["text"] for t in told["bars"][1]["texts"]] == ["Meno \u2669 = 66"]
    assert "Meno" in told["svg"]
    made = client.post(f"/api/versions/{version}/edits", json={"ops": [write]}).json()["version"]
    assert "<per-minute>66</per-minute>" in client.get(f"/api/versions/{made}/files/score.musicxml").text
    refused = client.post(f"/api/versions/{version}/edit/preview",
                          json={"ops": [{**write, "text": " "}]})
    assert refused.status_code == 409


def test_an_edit_that_selects_no_note_is_shown_on_the_page_of_its_bar(signed_in, worker):
    """Every such press, a text or a time signature, drew page 1 again."""
    upload(signed_in)
    version = finish(signed_in, worker, plain(*[FOUR] * 400), [])
    write = {"op": "text", "part": "P1", "measure": 399, "text": "rit.", "kind": "tempo"}
    for ops, bar in (([write], 399), ([write, {**write, "index": 0, "to": 0}], 0),
                     ([{"op": "time", "measure": 399, "beats": 3, "beat_type": 4}], 399)):
        told = client_post(signed_in, version, ops)
        assert told["pages"] > 1 and f'id="m-0-{bar}"' in told["svg"]


def test_a_preview_says_where_each_page_begins(signed_in, worker):
    """The live drawing finds a bar's page and keeps a later page whose first
    bar did not move by these (the one-screen plan, Task 7)."""
    upload(signed_in)
    version = finish(signed_in, worker, plain(*[FOUR] * 400), [])
    told = client_post(signed_in, version, [])
    starts = told["starts"]
    assert told["pages"] > 1 and len(starts) == told["pages"] and starts[0] == 0
    assert all(a < b for a, b in zip(starts, starts[1:]))
    # one page asked by number says the same
    second = signed_in.post(f"/api/versions/{version}/edit/preview", json={"ops": [], "page": 2}).json()
    assert second["starts"] == starts and second["through"] == (starts[2] if len(starts) > 2 else 400)


def client_post(client, version, ops):
    seen = client.post(f"/api/versions/{version}/edit/preview", json={"ops": ops})
    assert seen.status_code == 200, seen.text
    return seen.json()


# -------------------------------------------------- pieces of one's own, and passages


def test_an_empty_piece_is_made_written_in_and_kept(signed_in):  # noqa: F811
    made = signed_in.post("/api/pieces/new", json={
        "title": "March", "instruments": [{"name": "Snare drum", "clefs": ["percussion"]}], "bars": 4})
    assert made.status_code == 200, made.text
    piece, version = made.json()["piece"], made.json()["version"]
    assert signed_in.get(f"/api/pieces/{piece}").json()["title"] == "March"
    saved = signed_in.post(f"/api/versions/{version}/edits", json={"ops": [
        {"op": "write", "part": "P1", "measure": 0, "onset": "0", "step": "C", "octave": 5}]})
    assert saved.status_code == 200, saved.text
    listed = signed_in.get(f"/api/pieces/{piece}/versions").json()
    assert [v["kind"] for v in listed] == ["written", "edit"]
    assert pitches(music(signed_in, saved.json()["version"])) == ["x:C5", "rest", "rest"] or         pitches(music(signed_in, saved.json()["version"]))[0] == "x:C5"
    assert signed_in.post("/api/pieces/new", json={"title": "None"}).status_code == 422


def test_bars_are_copied_from_one_piece_into_another(read):
    client, piece, version = read
    held = client.post(f"/api/versions/{version}/edit/copy", json={
        "ops": [MOVE], "range": {"part": "P1", "measure": 0, "to_measure": 1}})
    assert held.status_code == 200, held.text
    other = client.post("/api/pieces/new", json={"title": "Mine", "instruments": [{"name": "Flute"}], "bars": 3}).json()
    paste = {"op": "paste", "part": "P1", "measure": 1, "passage": held.json()}
    done = client.post(f"/api/versions/{other['version']}/edits", json={"ops": [paste]})
    assert done.status_code == 200, done.text
    tree = music(client, done.json()["version"])
    assert pitches(tree, 1) == ["D4", "D4", "E4", "F4"] and pitches(tree, 2) == ["C4", "D4", "E4", "F4"]
    assert client.post(f"/api/versions/{version}/edit/copy", json={
        "range": {"part": "P1", "measure": 9}}).status_code == 409


def test_the_editor_draws_the_page_the_viewer_shows(read):
    pytest.importorskip("verovio")
    from sheeets.server.viewer import page_boxes
    client, piece, version = read
    view = {"profile": "s2100x3350", "rests": "joined"}
    shown_page = client.get(f"/api/versions/{version}/view/s2100x3350/1.svg?rests=joined").text
    asked = client.post(f"/api/versions/{version}/edit/preview", json={"view": view}).json()
    assert asked["svg"] == shown_page and 'id="n-0-0-0"' in shown_page
    edited = client.post(f"/api/versions/{version}/edit/preview", json={"view": view, "ops": [MOVE]}).json()
    assert page_boxes(edited["svg"], 1) == page_boxes(shown_page, 1)
    assert client.post(f"/api/versions/{version}/edit/preview", json={"view": {"profile": "x"}}).status_code == 422


# ------------------------------------------------------ playing it, and a score's parts

FLUTE, SNARE = {"name": "Flute"}, {"name": "Snare drum", "clefs": ["percussion"], "lines": 1}


def test_what_is_played_back_is_the_file_with_the_edits_not_saved_yet(signed_in):  # noqa: F811
    made = signed_in.post("/api/pieces/new", json={"title": "Tune", "instruments": [FLUTE], "bars": 2}).json()
    route = f"/api/versions/{made['version']}/edit/sound"
    assert signed_in.post(route, json={}).json()["notes"] == []
    write = {"op": "write", "part": "P1", "measure": 0, "onset": "0", "step": "A", "octave": 4}
    heard = signed_in.post(route, json={"ops": [write]}).json()
    assert [n[2] for n in heard["notes"]] == [69] and heard["parts"] == [{"name": "Flute", "sound": "flute"}]
    assert signed_in.post(route, json={"ops": [{"op": "no such"}]}).status_code == 409


def test_a_scores_parts_are_pieces_that_follow_the_score(signed_in):  # noqa: F811
    client = signed_in
    score = client.post("/api/pieces/new", json={"title": "Duo", "instruments": [FLUTE, SNARE], "bars": 3}).json()
    at = f"/api/pieces/{score['piece']}/parts"
    assert [(p["name"], p["piece"]) for p in client.get(at).json()] == [("Flute", None), ("Snare drum", None)]
    made = client.post(at, json={"parts": ["P1", "P2"]}).json()
    assert [m["done"] for m in made] == ["new", "new"]
    snare = client.get(f"/api/pieces/{made[1]['piece']}").json()
    assert (snare["title"], snare["instrument"], snare["origin"]) == ("Duo", "Snare drum", "part")
    assert client.get(at).json()[1]["piece"] == snare["id"]

    # a note for the flute is no business of the snare drum's
    note = {"op": "write", "part": "P1", "measure": 0, "onset": "0", "step": "A", "octave": 4}
    client.post(f"/api/versions/{score['version']}/edits", json={"ops": [note]})
    again = client.post(at, json={"parts": ["P1", "P2"]}).json()
    assert [(m["done"], m["piece"]) for m in again] == [("changed", made[0]["piece"]), ("same", made[1]["piece"])]
    flute = client.get(f"/api/pieces/{made[0]['piece']}").json()
    assert pitches(music(client, flute["current_version_id"]))[0] == "A4"
    assert [v["kind"] for v in client.get(f"/api/pieces/{flute['id']}/versions").json()] == ["part", "part"]

    # a part taken out of the library is written out again as a new piece
    client.delete(f"/api/pieces/{flute['id']}")
    assert client.post(at, json={"parts": ["P1"]}).json()[0]["done"] == "new"
    assert client.post(at, json={"parts": ["P7"]}).status_code == 422
    assert client.post(f"/api/pieces/{flute['id']}/parts", json={"parts": ["P1"]}).status_code == 404
    alone = f"/api/pieces/{snare['id']}/parts"
    assert client.post(alone, json={"parts": ["P2"]}).status_code == 409


def test_a_take_unsure_of_a_bar_leaves_a_doubt_whose_other_way_can_be_taken(read):
    """A take played on a keyboard is one operation (`record`); where the app
    was unsure how to write a bar it says so, and the new version has a doubt
    on that bar offering the other way (the house rule: doubts, not silent
    edits)."""
    client, piece, first = read
    c4 = ["C", 4, 0, None]
    other = {"staff": 1, "onset": "0", "length": "4", "layers": [1],
             "notes": [["0", "1", 1, [c4]], ["5/2", "1/2", 1, [["D", 4, 0, None]]]]}
    take = {"op": "record", "part": "P1", "measure": 0, "staff": 1, "onset": "0", "length": "4",
            "layers": [1], "notes": [["0", "1", 1, [c4]], ["3", "1", 1, [["D", 4, 0, None]]]],
            "unsure": [{"bar": 0, "why": "D was played between beat 3 and beat 4", "said": "D on beat 3 and",
                        "other": other}]}
    saved = client.post(f"/api/versions/{first}/edits", json={"ops": [take]})
    assert saved.status_code == 200, saved.text
    second = saved.json()["version"]
    assert pitches(music(client, second), 0) == ["C4", "rest", "rest", "D4"]
    listed = shown(client, second)["doubts"]
    mine = [d for d in listed if d["kind"] == "recorded"]
    assert len(mine) == 1 and mine[0]["measure"] == 0 and mine[0]["take"] == "recorded-otherwise"
    assert "sheeets-unsure" not in ET.tostring(music(client, second).getroot()).decode()
    taken = client.post(f"/api/versions/{second}/doubts/{mine[0]['index']}/take")
    assert taken.status_code == 200, taken.text
    third = taken.json()["version"]
    assert pitches(music(client, third), 0) == ["C4", "rest", "rest", "D4", "rest"]
    assert shown(client, third)["doubts"][mine[0]["index"]]["state"] == "taken"
