"""The worker loop against the real API, with a stand-in for the engines."""

import io
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from sheeets.server import auth, worker
from sheeets.server.app import create_app
from sheeets.server.config import Settings
from tests.test_server_api import PASSWORD, SCORE, _pdf


@pytest.fixture
def server(tmp_path):
    app = create_app(Settings(data=tmp_path / "data"))
    device = TestClient(app)
    token = device.post("/api/setup", json={"name": "me", "password": PASSWORD,
                                             "code": app.state.setup_code}).json()["token"]
    device.headers["Authorization"] = f"Bearer {token}"
    store = app.state.store
    with store.db() as db:
        account = db.execute("SELECT id FROM accounts").fetchone()[0]
    work = TestClient(app)
    work.headers["Authorization"] = f"Bearer {auth.new_token(store, account, 'w', 'worker')}"
    return SimpleNamespace(device=device, worker=work)


def fake_read(seen=None, fail=None, lines=()):
    def read(source, out, workdir, title, progress, jobs):
        if seen is not None:  # listed now: the worker clears its folder afterwards
            seen.append([(p.name, Image.open(p).width) for p in sorted(source.iterdir())]
                        if source.is_dir() else None)
        for line in lines:
            progress(line)
        if fail:
            raise RuntimeError(fail)
        out.write_text(SCORE, encoding="utf-8")
        report = out.with_suffix(".doubts.json")
        report.write_text(json.dumps({"doubts": []}), encoding="utf-8")
        return SimpleNamespace(musicxml=out, report=report, preview=None,
                               engine="stand-in")
    return read


def piece(server, files):
    return server.device.post("/api/pieces", files=files, data={"title": "t"}).json()


def test_a_claimed_job_ends_as_a_version(server, tmp_path):
    made = piece(server, [("files", ("a.pdf", _pdf(), "application/pdf"))])
    assert worker.run_once(server.worker, tmp_path / "work", read=fake_read())
    job = server.device.get(f"/api/jobs/{made['job']['id']}").json()
    assert job["state"] == "done"
    version = server.device.get(f"/api/versions/{job['version_id']}").json()
    assert version["provenance"]["engines"] == "stand-in"
    assert not worker.run_once(server.worker, tmp_path / "work", read=fake_read())


def test_an_engine_that_finds_nothing_ends_as_a_failed_job_with_its_reason(server, tmp_path):
    made = piece(server, [("files", ("a.pdf", _pdf(), "application/pdf"))])
    worker.run_once(server.worker, tmp_path / "work",
                    read=fake_read(fail="copisteria found no music on page001.png\ntraceback"))
    job = server.device.get(f"/api/jobs/{made['job']['id']}").json()
    assert job["state"] == "failed"
    assert job["error"] == "copisteria found no music on page001.png"


def test_a_worker_that_lost_its_lease_posts_no_result(server, tmp_path):
    made = piece(server, [("files", ("a.pdf", _pdf(), "application/pdf"))])
    store = server.device.app.state.store

    def steal(line):
        with store.db() as db:
            db.execute("UPDATE jobs SET worker_id = 'someone else'")

    def read(source, out, workdir, title, progress, jobs):
        steal(None)
        progress("first engine: copisteria")
        raise AssertionError("reading went on after the job was taken away")

    worker.run_once(server.worker, tmp_path / "work", read=read)
    job = server.device.get(f"/api/jobs/{made['job']['id']}").json()
    assert job["state"] == "running" and job["version_id"] is None


def test_images_reach_the_engine_in_upload_order(server, tmp_path):
    seen = []
    files = []
    for name, width in (("z.png", 30), ("a.png", 50)):
        data = io.BytesIO()
        Image.new("L", (width, 20), 255).save(data, "PNG")
        files.append(("files", (name, data.getvalue(), "image/png")))
    piece(server, files)
    worker.run_once(server.worker, tmp_path / "work", read=fake_read(seen))
    assert seen == [[("page001.png", 30), ("page002.png", 50)]]


def test_progress_reaches_the_job(server, tmp_path):
    made = piece(server, [("files", ("a.pdf", _pdf(), "application/pdf"))])
    store = server.device.app.state.store
    stages = []

    def read(source, out, workdir, title, progress, jobs):
        progress("first engine: copisteria")
        progress("reading 1 page(s) with copisteria")
        with store.db() as db:
            stages.append(tuple(db.execute("SELECT stage, total FROM jobs").fetchone()))
        return fake_read()(source, out, workdir, title, progress, jobs)

    worker.run_once(server.worker, tmp_path / "work", read=read)
    assert stages == [("Reading with copisteria", 1)]


def test_a_brief_server_error_during_progress_does_not_fail_the_reading(server, tmp_path):
    """A 500 on a progress post was reported as the engine's failure
    (review finding I5)."""
    from sheeets.server import jobs as jobs_mod

    made = piece(server, [("files", ("a.pdf", _pdf(), "application/pdf"))])
    server.worker = TestClient(server.device.app, raise_server_exceptions=False,
                               headers=dict(server.worker.headers))
    real, calls = jobs_mod.report, []

    def flaky(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("database is locked")
        return real(*args, **kwargs)

    jobs_mod.report = flaky
    try:
        worker.run_once(server.worker, tmp_path / "work",
                        read=fake_read(lines=["first engine: copisteria", "second engine: audiveris"]))
    finally:
        jobs_mod.report = real
    assert server.device.get(f"/api/jobs/{made['job']['id']}").json()["state"] == "done"


def test_losing_the_job_stops_the_reading_even_inside_code_that_catches_errors(server, tmp_path):
    """The engines catch Exception broadly; losing the job must get through."""
    made = piece(server, [("files", ("a.pdf", _pdf(), "application/pdf"))])
    store = server.device.app.state.store

    def read(source, out, workdir, title, progress, jobs):
        with store.db() as db:
            db.execute("UPDATE jobs SET worker_id = 'someone else'")
        try:
            progress("second engine: audiveris")
        except Exception:  # what two_engines does around the second engine
            pass
        went_on.append(True)
        return fake_read()(source, out, workdir, title, lambda _l: None, jobs)

    went_on = []
    worker.run_once(server.worker, tmp_path / "work", read=read)
    assert went_on == []
    assert server.device.get(f"/api/jobs/{made['job']['id']}").json()["version_id"] is None


def test_a_slow_silent_page_keeps_its_lease(server, tmp_path):
    """The lease was renewed only when the engine printed a line; one page can
    run silently for longer than the lease (review finding I7)."""
    import time as clock

    made = piece(server, [("files", ("a.pdf", _pdf(), "application/pdf"))])
    store = server.device.app.state.store
    seen = []

    def read(source, out, workdir, title, progress, jobs):
        progress("first engine: copisteria")
        with store.db() as db:
            first = db.execute("SELECT lease_until FROM jobs").fetchone()[0]
        clock.sleep(0.6)
        with store.db() as db:
            seen.append(db.execute("SELECT lease_until FROM jobs").fetchone()[0] > first)
        return fake_read()(source, out, workdir, title, progress, jobs)

    worker.run_once(server.worker, tmp_path / "work", read=read, heartbeat=0.1)
    assert seen == [True]
    assert server.device.get(f"/api/jobs/{made['job']['id']}").json()["state"] == "done"


def test_a_worker_crash_outside_the_engines_does_not_stop_the_loop(server, tmp_path, monkeypatch):
    calls = []

    def boom(*args, **kwargs):
        calls.append(1)
        raise OSError("No space left on device")

    monkeypatch.setattr(worker, "run_once", boom)
    monkeypatch.setattr(worker.time, "sleep", lambda _s: None)
    assert worker.main("http://x", "t", tmp_path, once=True) == 0
    assert calls == [1]


def test_the_second_engines_reading_goes_up_with_the_result(server, tmp_path):
    """So that a person can take the second engine's version of a bar the two
    read differently; without it the file holds only the first's."""
    made = piece(server, [("files", ("a.pdf", _pdf(), "application/pdf"))])
    plain = fake_read()

    def read(source, out, workdir, title, progress, jobs):
        (workdir / "second").mkdir(parents=True, exist_ok=True)
        (workdir / "second" / "score.musicxml").write_text(SCORE, encoding="utf-8")
        return plain(source, out, workdir, title, progress, jobs)

    worker.run_once(server.worker, tmp_path / "work", read=read)
    version = server.device.get(f"/api/jobs/{made['job']['id']}").json()["version_id"]
    store = server.device.app.state.store
    with store.db() as db:
        names = [r[0] for r in db.execute(
            "SELECT name FROM version_files WHERE version_id = ?", (version,))]
    assert names == ["second.musicxml"]



def test_what_the_first_engine_saw_on_each_page_goes_up_with_the_result(server, tmp_path):
    """So that a person can take a bar's rhythm as the page's heads and beams
    spell it (`rhythm.take`): that needs each page's reading and the boxes of
    its detections, which are gone with the worker's folder otherwise.  A
    page with no detections beside its reading is left out, as `rhythm.load`
    leaves it."""
    made = piece(server, [("files", ("a.pdf", _pdf(), "application/pdf"))])

    def read(source, out, workdir, title, progress, jobs):
        first = workdir / "first"
        (first / "xml").mkdir(parents=True, exist_ok=True)
        (first / "pages").mkdir(parents=True, exist_ok=True)
        token = {"cls": {"v": "note_quarter", "det": "note_quarter"}}
        for page in (1, 2):
            (first / "xml" / f"page00{page}-deskew.reading.json").write_text(
                json.dumps({"tokens": {"0": token}, "staves": 1, "systems": 1}), encoding="utf-8")
        (first / "pages" / "page001-deskew.dets_v7_1792.json").write_text(json.dumps(
            [{"cls": "note_quarter", "xyxy": [1, 2, 3, 4], "attrs": {"stem_dir": "up"}}]),
            encoding="utf-8")
        out.write_text(SCORE, encoding="utf-8")
        report = out.with_suffix(".doubts.json")
        report.write_text(json.dumps({"doubts": [], "pages": [
            {"page": 1, "first_measure": 0, "measures": 1, "parts": 1, "readings": 1},
            {"page": 2, "first_measure": 1, "measures": 0, "parts": 1, "readings": 1}]}),
            encoding="utf-8")
        return SimpleNamespace(musicxml=out, report=report, preview=None, engine="stand-in")

    worker.run_once(server.worker, tmp_path / "work", read=read)
    version = server.device.get(f"/api/jobs/{made['job']['id']}").json()["version_id"]
    store = server.device.app.state.store
    with store.db() as db:
        sha = db.execute("SELECT sha FROM version_files WHERE version_id = ? AND name = ?",
                         (version, "page-readings.json")).fetchone()[0]
    seen = json.loads(store.blob_path(sha).read_text(encoding="utf-8"))
    assert list(seen) == ["1"]
    assert seen["1"]["tokens"]["0"]["box"] == [1, 2, 3, 4] and seen["1"]["tokens"]["0"]["stem"] == "up"


def test_a_single_upload_s_file_name_reaches_a_reader_that_takes_one(server, tmp_path):
    """The name is a second witness for the title; a reader written before
    it existed is still called as it was."""
    names = []

    def read(source, out, workdir, title, progress, jobs, name=""):
        names.append(name)
        return fake_read()(source, out, workdir, title, progress, jobs)

    piece(server, [("files", ("Nightfall Dances - Horn 1.pdf", _pdf(), "application/pdf"))])
    assert worker.run_once(server.worker, tmp_path / "work", read=read)
    assert names == ["Nightfall Dances - Horn 1"]


def test_a_thorough_job_reaches_a_reader_that_takes_one(server, tmp_path):
    asked = []

    def read(source, out, workdir, title, progress, jobs, thorough=False):
        asked.append(thorough)
        return fake_read()(source, out, workdir, title, progress, jobs)

    made = piece(server, [("files", ("a.pdf", _pdf(), "application/pdf"))])
    assert worker.run_once(server.worker, tmp_path / "work", read=read)
    server.device.post(f"/api/pieces/{made['piece']['id']}/rescan", json={"thorough": True})
    assert worker.run_once(server.worker, tmp_path / "work", read=read)
    assert asked == [False, True]


# ---------------------------------------------------------------- the card
# 2026-12-31: the worker on lin-fridge-01 had lost its graphics card to a
# systemd reload on the host.  Every page failed twice, was then read on the
# processor, and nobody was told; the same on 2026-12-20.

def _with_a_card(monkeypatch, *answers):
    """A worker told to read on the card; `answers` are what asking for it says, the last for ever."""
    from sheeets.recognize import card

    left = list(answers)
    monkeypatch.setenv("COPISTERIA_DEVICE", "cuda")
    monkeypatch.setattr(card, "missing", lambda: left.pop(0) if len(left) > 1 else left[0])
    monkeypatch.setattr(worker, "STOP_AFTER", 0)


def test_a_worker_without_its_card_takes_no_piece_says_so_and_stops(server, tmp_path, monkeypatch):
    made = piece(server, [("files", ("a.pdf", _pdf(), "application/pdf"))])
    _with_a_card(monkeypatch, "CUDA finds no card (error 100)")
    assert worker._loop(server.worker, tmp_path / "work", 1, False, 0) == worker.NO_CARD
    assert server.device.get(f"/api/jobs/{made['job']['id']}").json()["state"] == "queued"
    assert server.device.get("/api/health").json()["card"] == "missing"
    assert server.device.get("/api/health/card").status_code == 503


def test_a_restarted_worker_with_its_card_back_says_that_too(server, tmp_path, monkeypatch):
    _with_a_card(monkeypatch, "gone")
    worker._loop(server.worker, tmp_path / "work", 1, False, 0)
    _with_a_card(monkeypatch, "")
    assert worker._loop(server.worker, tmp_path / "work", 1, True, 0) == 0
    assert server.device.get("/api/health").json()["card"] == "ok"
    assert server.device.get("/api/health/card").status_code == 200


def test_a_card_lost_between_two_looks_gives_the_piece_back_unread(server, tmp_path, monkeypatch):
    made = piece(server, [("files", ("a.pdf", _pdf(), "application/pdf"))])
    _with_a_card(monkeypatch, "", "gone")
    read = []
    monkeypatch.setattr(worker.run_once, "__defaults__",
                        (lambda *a, **k: read.append(a), *worker.run_once.__defaults__[1:]))
    assert worker._loop(server.worker, tmp_path / "work", 1, False, 0) == worker.NO_CARD
    job = server.device.get(f"/api/jobs/{made['job']['id']}").json()
    assert (job["state"], job["worker_id"], read) == ("queued", None, [])


def test_a_card_lost_in_the_middle_of_a_piece_stops_it_even_inside_code_that_catches_errors(
        server, tmp_path):
    from sheeets.recognize.card import CardGone

    made = piece(server, [("files", ("a.pdf", _pdf(), "application/pdf"))])

    def read(source, out, workdir, title, progress, jobs):
        try:
            raise CardGone("CUDA finds no card (error 100)")
        except Exception:                # what the joining does around a page
            return fake_read()(source, out, workdir, title, progress, jobs)

    with pytest.raises(CardGone):
        worker.run_once(server.worker, tmp_path / "work", read=read)
    job = server.device.get(f"/api/jobs/{made['job']['id']}").json()
    assert (job["state"], job["version_id"]) == ("queued", None)


def test_a_server_from_before_the_card_was_asked_for_does_not_stop_a_worker(tmp_path, monkeypatch):
    """The server is released first, but a rollback puts an old one before a new worker."""
    import httpx

    old = httpx.Client(base_url="http://old", transport=httpx.MockTransport(
        lambda request: httpx.Response(204 if request.url.path.endswith("/claim") else 404)))
    _with_a_card(monkeypatch, "")
    assert worker._loop(old, tmp_path / "work", 1, True, 0) == 0


def test_a_worker_on_the_processor_never_asks_for_a_card(server, tmp_path, monkeypatch):
    from sheeets.recognize import card

    monkeypatch.delenv("COPISTERIA_DEVICE", raising=False)
    monkeypatch.setattr(card, "missing", lambda: pytest.fail("asked for a card it was not given"))
    assert worker._loop(server.worker, tmp_path / "work", 1, True, 0) == 0
    assert server.device.get("/api/health").json()["card"] is None


def test_a_worker_with_a_card_that_is_not_heard_from_is_said_and_one_signed_out_is_not(server):
    from sheeets.server import jobs as jobs_mod

    server.worker.post("/api/worker/card", json={"missing": ""})
    store = server.device.app.state.store
    assert jobs_mod.card_state(store) == "ok"
    with store.db() as db:
        db.execute("UPDATE devices SET last_seen = last_seen - ? WHERE kind = 'worker'",
                   (jobs_mod.SILENT_AFTER + 1,))
    assert jobs_mod.card_state(store) == "silent"
    with store.db() as db:
        db.execute("UPDATE devices SET revoked = 1 WHERE kind = 'worker'")
    assert jobs_mod.card_state(store) is None


def test_a_version_says_what_the_first_engine_ran_on(server, tmp_path, monkeypatch):
    for device, said in (("cuda", "graphics card"), ("", "processor")):
        monkeypatch.setenv("COPISTERIA_DEVICE", device)
        made = piece(server, [("files", ("a.pdf", _pdf(), "application/pdf"))])
        worker.run_once(server.worker, tmp_path / "work", read=fake_read())
        version = server.device.get(f"/api/jobs/{made['job']['id']}").json()["version_id"]
        assert server.device.get(f"/api/versions/{version}").json()["provenance"]["first_engine_on"] == said
