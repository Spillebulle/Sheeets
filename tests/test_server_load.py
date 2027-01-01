"""The server answering while it draws: whole layouts and the times a version
sounds at worked out in processes of their own, once each, and kept."""

import os
import threading
import time
from xml.etree import ElementTree as ET

import pytest
from fastapi.testclient import TestClient

from sheeets import sounding
from sheeets.server import auth, choices, editing, render, viewer
from sheeets.server.app import create_app
from sheeets.server.config import Settings
from tests.test_server_actions import finish
from tests.test_server_api import PASSWORD, client, settings, signed_in, upload, worker  # noqa: F401
from tests.test_server_viewer import A, B, C, D, E, plain


@pytest.fixture
def read(signed_in, worker):
    piece = upload(signed_in).json()["piece"]["id"]
    return signed_in, finish(signed_in, worker, plain(A, B, C, D, E), [])


@pytest.fixture
def apart(tmp_path):
    """A server that lays out in one process of its own, as `sheeets serve` does."""
    made = TestClient(create_app(Settings(data=tmp_path / "apart", layout_processes=1)))
    token = made.post("/api/setup", json={"name": "me", "password": PASSWORD, "label": "laptop",
                                          "code": made.app.state.setup_code}).json()["token"]
    made.headers["Authorization"] = f"Bearer {token}"
    store = made.app.state.store
    with store.db() as db:
        account = db.execute("SELECT id FROM accounts").fetchone()[0]
    hand = {"Authorization": f"Bearer {auth.new_token(store, account, 'fridge', kind='worker')}"}
    upload(made)
    yield made, finish(made, hand, plain(A, B, C, D, E), [])
    render.lay_out_apart(0)


def test_a_whole_layout_is_made_in_a_process_of_its_own():
    render.lay_out_apart(1, os.getpid)
    try:
        assert render.lay_out(os.getpid) != os.getpid()
    finally:
        render.lay_out_apart(0)
    assert render.lay_out(os.getpid) == os.getpid()


def test_a_light_request_is_answered_while_a_piece_is_drawn(read, apart, monkeypatch):
    # (`apart` after `read`: the processes are the module's, and the last
    # server made says how many)
    """On the live server after a release that changed `render.LAYOUT`
    (2026-12-11) every device asked for every piece again, and the health
    check took 3.5 to 6.8 s for ten minutes: Verovio drew elsewhere, but the
    file was dressed, every page's boxes read back and the times worked out
    in the server's own process, holding Python's lock.  Locally, six lanes
    of uncached pages took the health check from 4.5 ms to 70 (worst 689);
    with this, 5 ms (worst 31).  So none of that may happen in this process."""
    made, version = apart

    def here(*args, **kwargs):
        raise AssertionError("worked out in the server's own process")

    monkeypatch.setattr(viewer.Print, "pages", here)
    monkeypatch.setattr(viewer, "index_of", here)
    monkeypatch.setattr(sounding, "sound", here)
    index = made.get(f"/api/versions/{version}/view/page")
    assert index.status_code == 200, index.text
    assert made.get(f"/api/versions/{version}/view/page/1.svg").status_code == 200
    assert made.get(f"/api/versions/{version}/sound").status_code == 200
    monkeypatch.undo()
    # the whole score for Review and Proofread, drawn there too
    assert 'id="m-0-4"' in made.get(f"/api/versions/{version}/score/1.svg").text
    # and it is what this process would have made
    client, mine = read
    here_too = client.get(f"/api/versions/{mine}/view/page").json()
    assert {k: v for k, v in index.json().items() if k != "drawn"} == \
        {k: v for k, v in here_too.items() if k != "drawn"}
    assert made.get(f"/api/versions/{version}/sound").json() == \
        client.get(f"/api/versions/{mine}/sound").json()


def test_two_devices_asking_for_one_drawing_wait_for_one(read, monkeypatch):
    """Each device's offline copy asks for every piece in two lanes; a
    second device asking for the same pages meanwhile drew them again."""
    client, version = read
    calls, inside = [], threading.Event()
    real = render.lay_out

    def slow(work, *args):
        calls.append(work)
        inside.set()
        time.sleep(0.3)
        return real(work, *args)

    monkeypatch.setattr(render, "lay_out", slow)
    answers = []
    first = threading.Thread(target=lambda: answers.append(client.get(f"/api/versions/{version}/view/wide")))
    first.start()
    assert inside.wait(5)
    second = client.get(f"/api/versions/{version}/view/wide")
    first.join()
    assert second.status_code == answers[0].status_code == 200
    assert second.json() == answers[0].json()
    assert calls == [viewer.laid_out]


def test_a_versions_sound_is_worked_out_once_and_again_when_its_code_changes(read, monkeypatch):
    """It was worked out on every call: 0.2 to 0.3 s of Python's lock for a
    part of 400 bars, asked for every piece by every device's offline copy."""
    client, version = read
    counted, real = [], sounding.sound
    monkeypatch.setattr(sounding, "sound", lambda tree: counted.append(1) or real(tree))
    one = client.get(f"/api/versions/{version}/sound")
    two = client.get(f"/api/versions/{version}/sound")
    assert one.status_code == two.status_code == 200 and len(counted) == 1
    assert one.json() == two.json() == real(ET.ElementTree(ET.fromstring(
        client.get(f"/api/versions/{version}/files/score.musicxml").content)))
    monkeypatch.setattr(editing, "SOUND", "sound.other")
    client.get(f"/api/versions/{version}/sound")
    assert len(counted) == 2


def test_the_sound_key_follows_the_code_of_sounding():
    assert editing.SOUND == "sound." + editing.made_by(
        sounding, editing.edits, editing.front_matter, editing.instruments, editing.papers,
        editing.streams, editing.texts)
    assert editing.made_by(sounding) != editing.made_by(editing.edits)


def test_where_the_bars_are_is_kept_over_a_change_to_how_pages_are_drawn(read, monkeypatch):
    """Its key carried `render.LAYOUT`, so a release that drew pages anew
    worked every piece's boxes out again while every device asked for them."""
    client, version = read
    assert client.get(f"/api/versions/{version}/bars").json() == {}
    monkeypatch.setattr(render, "LAYOUT", "later")
    monkeypatch.setattr(choices, "DRAWN", "6.later")
    assert client.get(f"/api/versions/{version}/bars").json() == {}
    with client.app.state.store.db(write=False) as db:
        kept = db.execute("SELECT kind FROM renders WHERE version_id = ? AND kind LIKE 'boxes%'",
                          (version,)).fetchall()
    assert [k[0] for k in kept] == [f"boxes{choices.BOXES}"]


def test_a_drawing_that_failed_is_refused_at_once_the_next_time(read, monkeypatch):
    """A 90-page part whose reading Verovio cannot load was laid out again
    on every open, 14-20 s on the live server each time, for the same 422
    ("The reading could not be drawn."), and the original and the editor's
    preview both waited for it (2026-12-11).  The failure is kept with the
    drawing's kind, so a release that draws differently tries again."""
    client, version = read
    calls = []

    def broken(work, *args):
        calls.append(work)
        raise ValueError("The reading could not be drawn.")

    monkeypatch.setattr(render, "lay_out", broken)
    for _ in range(3):
        answer = client.get(f"/api/versions/{version}/view/wide")
        assert answer.status_code == 422
        assert answer.json()["detail"] == "The reading could not be drawn."
    assert len(calls) == 1
    # another way of drawing it is tried on its own
    assert client.get(f"/api/versions/{version}/view/page").status_code == 422
    assert len(calls) == 2
