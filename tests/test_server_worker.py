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
