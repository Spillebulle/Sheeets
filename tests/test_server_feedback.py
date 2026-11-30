"""Feedback through the API, and the way it reaches the developers.

No engine and no network: a worker's result is posted by hand, a corrected
version is put straight into the store (the editor and the importer that make
them are another module's), and `sheeets feedback pull` talks to the test
client.  What is held down here is mostly what must *not* happen: nothing
leaves without being sent, a feedback token reads nothing else, nothing said
changes a file, and nothing pulled can land where git would track it.
"""

import json
import time
from xml.etree import ElementTree as ET

import pytest

from sheeets.cli import main
from sheeets.server import auth, feedback_cli
from tests.test_feedback import doubt, version
from tests.test_server_actions import finish, text
from tests.test_server_api import (client, settings, signed_in, upload,  # noqa: F401
                                   worker)

READING = ("CDEF", "GGGG", "CCCC")
FIXED = ("CDEF", "GAGG", "CCCC")


def read(client, worker, bars=READING, doubts=None):
    """A piece uploaded and read: (piece id, version id)."""
    piece = upload(client).json()["piece"]["id"]
    listed = [doubt(1)] if doubts is None else doubts
    return piece, finish(client, worker, version(*bars), listed)


def corrected(client, piece, parent, tree, provenance=None):
    """A version a person made from `parent`, as the editor or the importer
    stores one: its parent set, no job naming it, and made current."""
    store = client.app.state.store
    made = store.new_id()
    with store.db() as db:
        db.execute("INSERT INTO versions VALUES (?,?,?,?,?,?,?,?)", (
            made, piece, parent, time.time(),
            json.dumps(provenance or {"edited": {"ops": 1, "bars": 1},
                                      "decision": "edited: 1 change"}),
            store.put_blob(text(tree).encode()), store.put_blob(b'{"doubts": []}'), None))
        db.execute("UPDATE pieces SET current_version_id = ? WHERE id = ?", (made, piece))
    return made


def said(client, piece, **params):
    return client.get(f"/api/pieces/{piece}/feedback", params=params).json()


def reader(client):
    token = client.post("/api/feedback/tokens", json={"label": "claude"}).json()["token"]
    return {"Authorization": f"Bearer {token}"}


# ------------------------------------------------------------ what is said


def test_a_doubt_can_be_answered_that_its_suggestion_was_right_or_the_page_unclear(
        signed_in, worker):
    """Right and wrong could not say *which* was right where a doubt offers
    another reading, so nothing could be learned about whether offers are
    worth taking; and a bar the page itself smudges was forced into one."""
    _, made = read(signed_in, worker, doubts=[doubt(0), doubt(1)])
    for index, state in enumerate(["suggestion", "unclear"]):
        put = signed_in.put(f"/api/versions/{made}/doubts/{index}", json={"state": state})
        assert put.status_code == 200 and put.json()["state"] == state
    shown = signed_in.get(f"/api/versions/{made}").json()["doubts"]
    assert [d["state"] for d in shown] == ["suggestion", "unclear"]
    assert signed_in.put(f"/api/versions/{made}/doubts/0",
                         json={"state": "noise"}).status_code == 422


def test_a_remark_names_a_bar_and_what_is_missing_from_it(signed_in, worker):
    piece, made = read(signed_in, worker)
    sent = signed_in.post(f"/api/versions/{made}/remarks", json={
        "kind": "missing", "what": "roll", "part": "P1", "measure": 2, "number": "3"})
    assert sent.status_code == 200
    listed = said(signed_in, piece)["remarks"]
    assert [(r["kind"], r["what"], r["measure"]) for r in listed] == [("missing", "roll", 2)]


def test_a_remark_can_sit_on_a_place_on_the_scan_with_no_bar_at_all(signed_in, worker):
    """What the reading dropped altogether has no bar to hang on: a rehearsal
    letter, a line of the page.  The scan is the only place it exists."""
    piece, made = read(signed_in, worker)
    sent = signed_in.post(f"/api/versions/{made}/remarks", json={
        "kind": "missing", "what": "rehearsal-mark", "page": 1, "x": 0.25, "y": 0.4,
        "text": "letter C over this line"})
    assert sent.status_code == 200
    assert said(signed_in, piece)["remarks"][0]["x"] == 0.25


def test_a_remark_is_refused_with_a_sentence_when_it_says_nothing(signed_in, worker):
    _, made = read(signed_in, worker)
    for body in [{"kind": "noise"}, {"kind": "missing", "what": "everything"},
                 {"kind": "note", "text": "  "},
                 {"kind": "wrong", "part": "P1", "measure": 9},
                 {"kind": "note", "text": "here", "x": 0.5, "y": 0.5},
                 {"kind": "note", "text": "here", "page": 1, "x": 1.5, "y": 0.5}]:
        refused = signed_in.post(f"/api/versions/{made}/remarks", json=body)
        assert refused.status_code == 422 and refused.json()["detail"].endswith(".")


def test_a_withdrawn_remark_is_no_longer_listed(signed_in, worker):
    piece, made = read(signed_in, worker)
    remark = signed_in.post(f"/api/versions/{made}/remarks",
                            json={"kind": "wrong", "part": "P1", "measure": 0}).json()["id"]
    assert signed_in.delete(f"/api/remarks/{remark}").status_code == 204
    assert said(signed_in, piece)["remarks"] == []
    assert signed_in.delete("/api/remarks/nothing").status_code == 404


def test_bars_marked_proofread_are_the_truth_and_a_bar_remarked_wrong_among_them_is_not(
        signed_in, worker):
    piece, made = read(signed_in, worker)
    signed_in.post(f"/api/versions/{made}/remarks",
                   json={"kind": "wrong", "part": "P1", "measure": 1})
    marked = signed_in.post(f"/api/versions/{made}/proofread", json={})
    assert marked.status_code == 200
    truth = said(signed_in, piece)["truth"]
    assert truth["right"] == [["P1", 0, "marked"], ["P1", 2, "marked"]]
    assert truth["wrong"] == [["P1", 1, "remarked wrong"]]


def test_a_proofread_mark_is_taken_back_by_another_mark_not_by_editing_one(signed_in, worker):
    piece, made = read(signed_in, worker)
    signed_in.post(f"/api/versions/{made}/proofread", json={"part": "P1", "first": 0, "last": 2})
    signed_in.post(f"/api/versions/{made}/proofread",
                   json={"part": "P1", "first": 2, "last": 2, "state": "not"})
    found = said(signed_in, piece)
    assert [bar[:2] for bar in found["truth"]["right"]] == [["P1", 0], ["P1", 1]]
    assert [m["state"] for m in found["proofread"]] == ["proofread", "not"]


def test_a_proofread_range_outside_the_version_is_refused(signed_in, worker):
    _, made = read(signed_in, worker)
    for body in [{"first": 0}, {"part": "P9"}, {"part": "P1", "first": 2, "last": 7},
                 {"state": "maybe"}]:
        assert signed_in.post(f"/api/versions/{made}/proofread", json=body).status_code == 422


def test_nothing_said_changes_the_file(signed_in, worker):
    """Ingest as is: feedback is a statement about a file, never an edit."""
    piece, made = read(signed_in, worker)
    before = signed_in.get(f"/api/versions/{made}/files/score.musicxml").content
    signed_in.post(f"/api/versions/{made}/remarks",
                   json={"kind": "wrong", "part": "P1", "measure": 1})
    signed_in.post(f"/api/versions/{made}/proofread", json={})
    signed_in.put(f"/api/versions/{made}/doubts/0", json={"state": "suggestion"})
    signed_in.post(f"/api/pieces/{piece}/feedback/send", json={})
    after = signed_in.get(f"/api/pieces/{piece}").json()
    assert after["current_version_id"] == made and len(after["versions"]) == 1
    assert signed_in.get(f"/api/versions/{made}/files/score.musicxml").content == before


# -------------------------------------------- a corrected version is feedback


def test_a_corrected_version_shows_what_changed_since_its_reading(signed_in, worker):
    piece, made = read(signed_in, worker)
    fixed = corrected(signed_in, piece, made, version(*FIXED))
    found = said(signed_in, piece)
    assert (found["version_id"], found["reading_id"]) == (fixed, made)
    assert [(c["old"], c["new"], c["what"]) for c in found["changes"]] == [(1, 1, ["notes"])]
    assert found["truth"]["right"] == [["P1", 1, "changed"]]
    assert [v["made"] for v in found["versions"]] == ["reading", "edited"]


def test_any_two_versions_of_a_piece_can_be_held_against_each_other(signed_in, worker):
    piece, made = read(signed_in, worker)
    fixed = corrected(signed_in, piece, made, version("CDEF", "AAAA", "GGGG", "CCCC"),
                      {"imported": {"format": "musicxml", "filename": "fixed.musicxml"}})
    found = signed_in.get(f"/api/versions/{made}/diff/{fixed}").json()
    assert (found["bars_old"], found["bars_new"]) == (3, 4)
    assert [(c["old"], c["new"]) for c in found["changes"]] == [(None, 1)]
    other, theirs = read(signed_in, worker)
    assert signed_in.get(f"/api/versions/{made}/diff/{theirs}").status_code == 422


def test_what_was_proofread_before_a_correction_is_still_proofread_after_it(signed_in, worker):
    """A person checks page one, then fixes a bar on page two.  The marks
    were made on the version before; losing them at every edit would make
    proofreading something to do once, at the very end, or not at all."""
    piece, made = read(signed_in, worker)
    signed_in.post(f"/api/versions/{made}/proofread", json={"part": "P1", "first": 0, "last": 0})
    corrected(signed_in, piece, made, version(*FIXED))
    assert said(signed_in, piece)["truth"]["right"] == [["P1", 0, "marked"],
                                                        ["P1", 1, "changed"]]


def test_a_version_made_by_taking_an_offer_is_not_called_a_reading(signed_in, worker):
    piece, made = read(signed_in, worker)
    taken = corrected(signed_in, piece, made, version(*FIXED),
                      {"engines": "copisteria", "decision": "doubt 0: the second engine's bar"})
    found = said(signed_in, piece)
    assert found["reading_id"] == made
    assert found["truth"]["right"] == [["P1", 1, "taken"]]
    assert [v["made"] for v in found["versions"]] == ["reading", "taken"]
    assert taken == found["version_id"]


# ------------------------------------------------- sending it, and reading it


def test_nothing_reaches_the_developers_until_a_piece_is_sent(signed_in, worker):
    piece, made = read(signed_in, worker)
    signed_in.post(f"/api/versions/{made}/proofread", json={})
    token = reader(signed_in)
    assert signed_in.get("/api/feedback/export", headers=token).json() == []
    assert said(signed_in, piece)["unsent"] is True
    sent = signed_in.post(f"/api/pieces/{piece}/feedback/send", json={"note": "page 2 is hard"})
    assert sent.status_code == 200
    listed = signed_in.get("/api/feedback/export", headers=token).json()
    assert [(e["piece_id"], e["note"], e["latest"]) for e in listed] == \
        [(piece, "page 2 is hard", True)]
    assert said(signed_in, piece)["unsent"] is False


def test_what_is_said_after_sending_is_not_sent_until_it_is_sent_again(signed_in, worker):
    """Sending is a choice about what exists now.  A remark typed the next
    day on a piece once sent must not leave by itself."""
    piece, made = read(signed_in, worker)
    first = signed_in.post(f"/api/pieces/{piece}/feedback/send", json={}).json()["id"]
    signed_in.post(f"/api/versions/{made}/remarks", json={"kind": "note", "text": "later"})
    token = reader(signed_in)
    assert signed_in.get(f"/api/feedback/export/{first}", headers=token).json()["remarks"] == []
    assert said(signed_in, piece)["unsent"] is True
    second = signed_in.post(f"/api/pieces/{piece}/feedback/send", json={}).json()["id"]
    listed = signed_in.get("/api/feedback/export", headers=token).json()
    assert [(e["id"], e["latest"]) for e in listed] == [(first, False), (second, True)]


def test_a_feedback_token_reads_what_was_sent_and_nothing_else(client, signed_in, worker):
    """The token is given to a developer's session.  It must not be a key to
    the library: one piece was sent, the other was not."""
    piece, made = read(signed_in, worker)
    private, hidden = read(signed_in, worker)
    sent = signed_in.post(f"/api/pieces/{piece}/feedback/send", json={}).json()["id"]
    token = reader(signed_in)
    for path in ["/api/pieces", f"/api/pieces/{private}", f"/api/versions/{hidden}",
                 f"/api/versions/{made}/files/score.musicxml", "/api/devices"]:
        assert client.get(path, headers=token).status_code == 401
    assert client.post("/api/worker/claim", headers=token).status_code == 401
    content = client.get(f"/api/feedback/export/{sent}", headers=token).json()
    assert [v["id"] for v in content["versions"]] == [made]
    music = client.get(f"/api/feedback/export/{sent}/blobs/{content['versions'][0]['musicxml']}",
                       headers=token)
    assert music.status_code == 200 and b"score-partwise" in music.content
    # The two pieces share a scan and a reading here, so ask for a file only
    # the unsent one has.
    unsent = client.app.state.store.put_blob(b"another piece's file")
    assert client.get(f"/api/feedback/export/{sent}/blobs/{unsent}",
                      headers=token).status_code == 404


def test_a_worker_token_reads_no_feedback(client, signed_in, worker):
    piece, _ = read(signed_in, worker)
    signed_in.post(f"/api/pieces/{piece}/feedback/send", json={})
    assert client.get("/api/feedback/export", headers=worker).status_code == 401


def test_what_was_sent_can_be_withdrawn_and_goes_when_the_piece_is_deleted(signed_in, worker):
    piece, _ = read(signed_in, worker)
    token = reader(signed_in)
    sent = signed_in.post(f"/api/pieces/{piece}/feedback/send", json={}).json()["id"]
    assert signed_in.delete(f"/api/feedback/sent/{sent}").status_code == 204
    assert signed_in.get("/api/feedback/export", headers=token).json() == []
    signed_in.post(f"/api/pieces/{piece}/feedback/send", json={})
    assert signed_in.delete(f"/api/pieces/{piece}").status_code == 204
    assert signed_in.get("/api/feedback/export", headers=token).json() == []


def test_the_bundle_holds_the_scan_every_version_and_everything_said(signed_in, worker):
    piece, made = read(signed_in, worker)
    signed_in.put(f"/api/versions/{made}/doubts/0", json={"state": "wrong"})
    signed_in.post(f"/api/versions/{made}/proofread", json={"part": "P1", "first": 0, "last": 0})
    fixed = corrected(signed_in, piece, made, version(*FIXED))
    signed_in.post(f"/api/versions/{fixed}/remarks",
                   json={"kind": "missing", "what": "dynamic", "part": "P1", "measure": 2})
    sent = signed_in.post(f"/api/pieces/{piece}/feedback/send", json={}).json()["id"]
    content = signed_in.get(f"/api/feedback/export/{sent}", headers=reader(signed_in)).json()
    assert content["format"] == 1 and content["piece"]["title"] == "Prismatic"
    assert [u["filename"] for u in content["uploads"]] == ["scan.pdf"]
    first, second = content["versions"]
    assert (first["made"], first["reviews"], first["provenance"]["engines"]) == \
        ("reading", {"0": "wrong"}, "copisteria, checked by audiveris")
    assert [(m["first"], m["last"], m["state"]) for m in first["proofread"]] == \
        [(0, 0, "proofread")]
    assert (second["made"], second["parent_id"]) == ("edited", made)
    assert [(r["version_id"], r["what"]) for r in content["remarks"]] == [(fixed, "dynamic")]


# ------------------------------------------------------- sheeets feedback …


class Through:
    """The test client where `pull` expects an httpx client."""

    def __init__(self, client, headers):
        self.client, self.headers = client, headers

    def get(self, path):
        answer = self.client.get(path, headers=self.headers)
        answer.raise_for_status = lambda answer=answer: (
            answer if answer.status_code < 400 else pytest.fail(f"{path}: {answer.status_code}"))
        return answer


def sent_piece(client, worker):
    """A reading with one doubt on a right bar, a wrong bar no doubt names,
    corrected by hand and proofread whole, then sent."""
    piece, made = read(client, worker, doubts=[doubt(0)])
    client.put(f"/api/versions/{made}/doubts/0", json={"state": "right"})
    fixed = corrected(client, piece, made, version(*FIXED))
    client.post(f"/api/versions/{fixed}/proofread", json={})
    client.post(f"/api/pieces/{piece}/feedback/send", json={})
    return piece, made, fixed


def test_pull_writes_a_folder_a_piece_with_the_reading_and_the_key_by_name(
        signed_in, worker, tmp_path, capsys):
    piece, made, fixed = sent_piece(signed_in, worker)
    out = tmp_path / "feedback"
    assert feedback_cli.pull("http://test", None, out,
                             client=Through(signed_in, reader(signed_in))) == 0
    folder = out / f"prismatic--{piece}"
    assert {p.name for p in folder.iterdir()} >= {
        "manifest.json", "feedback.json", "reading.musicxml", "reading.doubts.json",
        "key.musicxml", "scan", "versions"}
    assert (folder / "scan" / "001-scan.pdf").read_bytes().startswith(b"%PDF")
    assert (folder / "key.musicxml").read_bytes() == \
        (folder / "versions" / f"{fixed}.musicxml").read_bytes()
    summary = json.loads((folder / "feedback.json").read_text())
    assert (summary["key_version"], summary["reading_version"]) == (fixed, made)
    assert (summary["score"]["notes_right"], summary["score"]["notes_in_key"]) == (11, 12)
    assert summary["score"]["wrong_bars_no_doubt"] == 1
    assert "notes: 11 right of 12" in capsys.readouterr().out


def test_pulling_again_fetches_only_what_is_new(signed_in, worker, tmp_path, capsys):
    sent_piece(signed_in, worker)
    through = Through(signed_in, reader(signed_in))
    feedback_cli.pull("http://test", None, tmp_path / "fb", client=through)
    capsys.readouterr()
    feedback_cli.pull("http://test", None, tmp_path / "fb", client=through)
    assert "0 file(s) fetched" in capsys.readouterr().out


def test_pull_refuses_a_folder_git_would_track(signed_in, worker, tmp_path, capsys, monkeypatch):
    """The fleet's first rule: no score in the repository.  A pull into the
    checkout by a session that mistyped the path would put a scan one
    `git add .` from being published."""
    sent_piece(signed_in, worker)
    monkeypatch.setattr(feedback_cli, "tracked_by_git", lambda folder: True)
    out = tmp_path / "docs"
    assert feedback_cli.pull("http://test", None, out,
                             client=Through(signed_in, reader(signed_in))) == 1
    assert not out.exists() and "must never be committed" in capsys.readouterr().err


def test_git_is_asked_whether_a_folder_is_ignored(tmp_path):
    import subprocess

    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("fleet/\n")
    assert feedback_cli.tracked_by_git(tmp_path / "docs") is True
    assert feedback_cli.tracked_by_git(tmp_path / "fleet" / "feedback") is False


def test_pull_says_how_to_get_a_token_when_it_has_none(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv(feedback_cli.TOKEN_ENV, raising=False)
    monkeypatch.setattr(feedback_cli, "SECRETS", tmp_path / "none.env")
    assert main(["feedback", "pull", "--server", "http://nowhere", "--out",
                 str(tmp_path / "fb")]) == 1
    assert "Developer access" in capsys.readouterr().err


def test_the_token_is_read_from_the_secrets_file(tmp_path, monkeypatch):
    monkeypatch.delenv(feedback_cli.TOKEN_ENV, raising=False)
    secrets = tmp_path / "sheeets.env"
    secrets.write_text("OTHER=1\nSHEEETS_FEEDBACK_TOKEN='abc'\n")
    monkeypatch.setattr(feedback_cli, "SECRETS", secrets)
    assert feedback_cli.find_token(None) == "abc"
    assert feedback_cli.find_token(" given ") == "given"


def test_score_prints_accuracy_the_doubts_record_and_the_bars_no_doubt_named(
        signed_in, worker, tmp_path, capsys):
    sent_piece(signed_in, worker)
    out = tmp_path / "fb"
    feedback_cli.pull("http://test", None, out, client=Through(signed_in, reader(signed_in)))
    capsys.readouterr()
    assert main(["feedback", "score", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "proofread: 3 of 3 staff-bars" in printed
    assert "notes: 11 right of 12 in the proofread bars" in printed
    assert "wrong bars with no doubt at all: 1 of 1" in printed
    assert "engines-differ" in printed and "right=1" in printed
    assert "Real paper" in printed


def test_a_new_reading_of_the_same_scan_is_scored_against_the_pulled_key(
        signed_in, worker, tmp_path, capsys):
    """What the key is for: after a change to the pipeline the scan is read
    again on the developer's machine and held against what the person said."""
    piece, _, _ = sent_piece(signed_in, worker)
    out = tmp_path / "fb"
    feedback_cli.pull("http://test", None, out, client=Through(signed_in, reader(signed_in)))
    better = tmp_path / "new.musicxml"
    better.write_text(text(version(*FIXED)))
    capsys.readouterr()
    assert main(["feedback", "score", str(out / f"prismatic--{piece}"),
                 "--reading", str(better)]) == 0
    assert "notes: 12 right of 12" in capsys.readouterr().out


def test_a_piece_sent_with_nothing_proofread_is_said_to_hold_no_key(
        signed_in, worker, tmp_path, capsys):
    piece, _ = read(signed_in, worker)
    signed_in.post(f"/api/pieces/{piece}/feedback/send", json={})
    out = tmp_path / "fb"
    feedback_cli.pull("http://test", None, out, client=Through(signed_in, reader(signed_in)))
    capsys.readouterr()
    assert main(["feedback", "score", str(out)]) == 0
    assert "no key here" in capsys.readouterr().out


def test_a_feedback_token_is_made_from_the_command_line(tmp_path, capsys):
    from sheeets.server.config import Settings
    from sheeets.server.store import Store

    store = Store(Settings(data=tmp_path))
    assert main(["feedback", "token", "--data", str(tmp_path)]) == 1
    auth.create_account(store, "me", "a long password")
    capsys.readouterr()
    assert main(["feedback", "token", "--data", str(tmp_path), "--label", "claude"]) == 0
    token = capsys.readouterr().out.strip().splitlines()[-1]
    assert auth.device_for(store, token, kind="feedback").label == "claude"
    assert auth.device_for(store, token, kind="device") is None
