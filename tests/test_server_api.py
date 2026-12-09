"""The HTTP API, through FastAPI's test client.  No engine, no network."""

import io
import json

import fitz
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from sheeets.server import auth
from sheeets.server.app import create_app
from sheeets.server.config import Settings

PASSWORD = "a long password"
SCORE = ('<score-partwise><part-list><score-part id="P1"><part-name>Snare</part-name>'
         '</score-part></part-list><part id="P1"><measure number="1"><attributes>'
         "<divisions>4</divisions><time><beats>4</beats><beat-type>4</beat-type></time>"
         "<clef><sign>G</sign><line>2</line></clef></attributes>"
         + "".join(f"<note><pitch><step>{s}</step><octave>4</octave></pitch><duration>4</duration>"
                   "<voice>1</voice><type>quarter</type></note>" for s in "CDEF") +
         "</measure></part></score-partwise>")
DOUBTS = {"doubts": [
    {"kind": "missing-bars", "detail": "two bars the page numbers were not read", "page": None,
     "part": None, "staff": None, "measure": None, "number": None, "suggestions": [],
     "resolved": ""},
    {"kind": "engines-differ", "detail": "the engines read bar 1 differently", "page": 1,
     "part": "P1", "staff": 1, "measure": 0, "number": "1", "suggestions": ["audiveris: …"],
     "resolved": ""}]}


def _pdf(pages=1):
    doc = fitz.open()
    for _ in range(pages):
        doc.new_page().insert_text((72, 72), "music")
    return doc.tobytes()


def _png():
    out = io.BytesIO()
    Image.new("L", (40, 40), 255).save(out, "PNG")
    return out.getvalue()


@pytest.fixture
def settings(tmp_path):
    return Settings(data=tmp_path, max_upload_bytes=2 * 2**20)


@pytest.fixture
def client(settings):
    return TestClient(create_app(settings))


@pytest.fixture
def signed_in(client):
    token = client.post("/api/setup", json={"name": "me", "password": PASSWORD, "label": "laptop",
                                            "code": client.app.state.setup_code}).json()["token"]
    client.headers["Authorization"] = f"Bearer {token}"
    return client


@pytest.fixture
def worker(client, signed_in):
    store = client.app.state.store
    with store.db() as db:
        account = db.execute("SELECT id FROM accounts").fetchone()[0]
    token = auth.new_token(store, account, "fridge", kind="worker")
    return {"Authorization": f"Bearer {token}"}


def upload(client, files=None, title="Prismatic"):
    files = files or [("files", ("scan.pdf", _pdf(), "application/pdf"))]
    return client.post("/api/pieces", files=files, data={"title": title})


def test_everything_but_health_setup_and_sign_in_needs_a_token(client):
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/setup").json() == {"needed": True}
    for path in ["/api/pieces", "/api/devices", "/api/jobs/x", "/api/versions/x"]:
        assert client.get(path).status_code == 401
    assert client.post("/api/worker/claim").status_code == 401


def test_setup_is_refused_once_an_account_exists(client, signed_in):
    again = client.post("/api/setup", json={"name": "you", "password": PASSWORD,
                                            "code": client.app.state.setup_code})
    assert again.status_code == 409
    assert client.get("/api/setup").json() == {"needed": False}


def test_sign_in_gives_a_token_and_a_wrong_password_a_sentence(client, signed_in):
    good = client.post("/api/sessions", json={"name": "me", "password": PASSWORD,
                                              "label": "tablet"})
    assert good.status_code == 200 and good.json()["token"]
    bad = client.post("/api/sessions", json={"name": "me", "password": "wrong one!!",
                                             "label": "tablet"})
    assert bad.status_code == 401 and bad.json()["detail"].endswith(".")


def test_sign_in_is_slowed_after_five_failures(client, signed_in):
    for _ in range(5):
        client.post("/api/sessions", json={"name": "me", "password": "wrong one!!"})
    late = client.post("/api/sessions", json={"name": "me", "password": PASSWORD})
    assert late.status_code == 429


def test_an_upload_makes_a_piece_and_a_queued_job(signed_in):
    made = upload(signed_in).json()
    assert made["piece"]["title"] == "Prismatic"
    assert signed_in.get(f"/api/jobs/{made['job']['id']}").json()["state"] == "queued"
    pieces = signed_in.get("/api/pieces").json()
    assert [p["id"] for p in pieces] == [made["piece"]["id"]]
    assert pieces[0]["job"]["state"] == "queued"


def test_an_unreadable_upload_is_refused_with_its_sentence(signed_in):
    refused = upload(signed_in, [("files", ("cat.pdf", b"meow", "application/pdf"))])
    assert refused.status_code == 422
    assert refused.json()["detail"] == ("cat.pdf: This file is not a PDF or an image "
                                        "Sheeets can read.")


def test_an_upload_over_the_limit_is_refused_while_it_arrives(signed_in):
    big = b"%PDF" + b"0" * (3 * 2**20)
    refused = upload(signed_in, [("files", ("big.pdf", big, "application/pdf"))])
    assert refused.status_code == 413
    assert "200" not in refused.json()["detail"] and "2 MB" in refused.json()["detail"]


def test_a_pdf_and_images_together_are_refused_with_a_sentence(signed_in):
    mixed = upload(signed_in, [("files", ("a.pdf", _pdf(), "application/pdf")),
                               ("files", ("b.png", _png(), "image/png"))])
    assert mixed.status_code == 422
    assert mixed.json()["detail"] == "Upload either one PDF or images, not both."
    two = upload(signed_in, [("files", ("a.pdf", _pdf(), "application/pdf")),
                             ("files", ("b.pdf", _pdf(), "application/pdf"))])
    assert two.status_code == 422


def test_a_revoked_token_gets_401_on_its_next_request(client, signed_in):
    devices = signed_in.get("/api/devices").json()
    assert signed_in.delete(f"/api/devices/{devices[0]['id']}").status_code == 204
    assert signed_in.get("/api/pieces").status_code == 401


def _claim_and_finish(client, worker, doubts=DOUBTS, second=None):
    claimed = client.post("/api/worker/claim", headers=worker).json()
    job = claimed["job"]["id"]
    source = client.get(claimed["uploads"][0]["url"], headers=worker)
    assert source.content.startswith(b"%PDF")
    files = {
        "musicxml": ("score.musicxml", SCORE.encode(), "application/xml"),
        "doubts": ("score.doubts.json", json.dumps(doubts).encode(), "application/json"),
        "provenance": ("provenance.json", b'{"engines": "copisteria, checked by audiveris"}',
                       "application/json")}
    if second is not None:
        files["second"] = ("second.musicxml", second.encode(), "application/xml")
    done = client.post(f"/api/worker/jobs/{job}/result", headers=worker, files=files)
    assert done.status_code == 200, done.text
    return done.json()


def test_a_worker_result_becomes_the_pieces_first_version(signed_in, worker):
    made = upload(signed_in).json()
    version = _claim_and_finish(signed_in, worker)
    piece = signed_in.get(f"/api/pieces/{made['piece']['id']}").json()
    assert piece["current_version_id"] == version["id"]
    assert signed_in.get(f"/api/jobs/{made['job']['id']}").json()["state"] == "done"
    shown = signed_in.get(f"/api/versions/{version['id']}").json()
    assert [d["state"] for d in shown["doubts"]] == ["open", "open"]
    assert shown["doubts"][0]["measure"] is None
    assert shown["provenance"]["engines"] == "copisteria, checked by audiveris"
    music = signed_in.get(f"/api/versions/{version['id']}/files/score.musicxml")
    assert music.text == SCORE


def test_a_doubt_is_marked_right_or_wrong_and_open_again(signed_in, worker):
    """The owner could only mark a doubt checked, which says nothing about
    whether the reading was right (2026-11-11)."""
    upload(signed_in)
    version = _claim_and_finish(signed_in, worker)["id"]
    assert signed_in.put(f"/api/versions/{version}/doubts/1",
                         json={"state": "wrong"}).status_code == 200
    assert signed_in.put(f"/api/versions/{version}/doubts/0",
                         json={"state": "right"}).status_code == 200
    states = [d["state"] for d in signed_in.get(f"/api/versions/{version}").json()["doubts"]]
    assert states == ["right", "wrong"]
    assert signed_in.put(f"/api/versions/{version}/doubts/1",
                         json={"state": "open"}).status_code == 200
    assert signed_in.put(f"/api/versions/{version}/doubts/0",
                         json={"state": "maybe"}).status_code == 422
    assert signed_in.put(f"/api/versions/{version}/doubts/9",
                         json={"state": "right"}).status_code == 404


def test_checked_from_an_older_client_counts_as_right(signed_in, worker):
    upload(signed_in)
    version = _claim_and_finish(signed_in, worker)["id"]
    signed_in.put(f"/api/versions/{version}/doubts/1", json={"state": "checked"})
    assert signed_in.get(f"/api/versions/{version}").json()["doubts"][1]["state"] == "right"


OTHER = SCORE.replace("<step>C</step>", "<step>G</step>", 1)


def test_choosing_the_second_engines_bar_makes_a_new_current_version(signed_in, worker):
    made = upload(signed_in).json()
    first = _claim_and_finish(signed_in, worker, second=OTHER)["id"]
    shown = signed_in.get(f"/api/versions/{first}").json()
    assert [d["can_take"] for d in shown["doubts"]] == [False, True]
    signed_in.put(f"/api/versions/{first}/doubts/0", json={"state": "right"})
    taken = signed_in.post(f"/api/versions/{first}/doubts/1/take")
    assert taken.status_code == 200, taken.text
    fresh = taken.json()["version"]
    assert fresh != first
    piece = signed_in.get(f"/api/pieces/{made['piece']['id']}").json()
    assert piece["current_version_id"] == fresh
    music = signed_in.get(f"/api/versions/{fresh}/files/score.musicxml").text
    assert "<step>G</step>" in music
    assert signed_in.get(f"/api/versions/{first}/files/score.musicxml").text == SCORE
    now = signed_in.get(f"/api/versions/{fresh}").json()
    assert now["parent_id"] == first
    assert [d["state"] for d in now["doubts"]] == ["right", "taken"]
    assert "you chose" in now["doubts"][1]["resolved"]


def test_a_bar_cannot_be_taken_without_the_second_reading(signed_in, worker):
    upload(signed_in)
    version = _claim_and_finish(signed_in, worker)["id"]
    refused = signed_in.post(f"/api/versions/{version}/doubts/1/take")
    assert refused.status_code == 409 and "second engine" in refused.json()["detail"]


def test_the_scan_and_the_reading_can_be_drawn(signed_in, worker):
    pytest.importorskip("verovio")
    made = upload(signed_in).json()
    version = _claim_and_finish(signed_in, worker)["id"]
    png = signed_in.get(f"/api/pieces/{made['piece']['id']}/scan/1.png?width=400")
    assert png.headers["content-type"] == "image/png"
    assert Image.open(io.BytesIO(png.content)).width == 400
    assert signed_in.get(f"/api/pieces/{made['piece']['id']}/scan/2.png").status_code == 404
    assert signed_in.get(f"/api/pieces/{made['piece']['id']}").json()["scan_pages"] == 1
    svg = signed_in.get(f"/api/versions/{version}/score/1.svg")
    assert svg.headers["content-type"].startswith("image/svg+xml") and 'data-n="1"' in svg.text


def test_a_job_reported_by_a_worker_that_lost_its_lease_is_409(client, signed_in, worker):
    made = upload(signed_in).json()
    client.post("/api/worker/claim", headers=worker)
    store = client.app.state.store
    with store.db() as db:
        db.execute("UPDATE jobs SET worker_id = 'someone else'")
    late = client.post(f"/api/worker/jobs/{made['job']['id']}/progress", headers=worker,
                       json={"stage": "Reading", "done": 1, "total": 2, "line": "x"})
    assert late.status_code == 409


def test_a_failure_reaches_the_job(signed_in, worker):
    made = upload(signed_in).json()
    signed_in.post("/api/worker/claim", headers=worker)
    signed_in.post(f"/api/worker/jobs/{made['job']['id']}/failure", headers=worker,
                   json={"error": "copisteria found no music on page001.png"})
    job = signed_in.get(f"/api/jobs/{made['job']['id']}").json()
    assert job["state"] == "failed" and "no music" in job["error"]


def test_a_device_cannot_use_the_worker_routes(signed_in):
    assert signed_in.post("/api/worker/claim").status_code == 401


def test_the_events_stream_ends_when_the_job_does(signed_in, worker):
    made = upload(signed_in).json()
    signed_in.post("/api/worker/claim", headers=worker)
    signed_in.post(f"/api/worker/jobs/{made['job']['id']}/failure", headers=worker,
                   json={"error": "nothing read"})
    with signed_in.stream("GET", f"/api/jobs/{made['job']['id']}/events") as stream:
        body = "".join(stream.iter_text())
    assert "event: failed" in body


def test_a_worker_token_is_made_from_the_command_line(tmp_path, capsys):
    from sheeets.cli import main

    client = TestClient(create_app(Settings(data=tmp_path)))
    client.post("/api/setup", json={"name": "me", "password": PASSWORD,
                                    "code": client.app.state.setup_code})
    assert main(["add-worker", "--data", str(tmp_path), "--label", "fridge"]) == 0
    token = capsys.readouterr().out.strip().splitlines()[-1]
    assert client.post("/api/worker/claim",
                       headers={"Authorization": f"Bearer {token}"}).status_code == 204


def test_a_worker_token_needs_an_account_first(tmp_path, capsys):
    from sheeets.cli import main

    assert main(["add-worker", "--data", str(tmp_path), "--label", "fridge"]) == 1
    assert "Create the account" in capsys.readouterr().err


def test_setup_needs_the_code_the_server_printed(client):
    """Whoever reached a fresh server first could make the account and own it
    (review finding I1)."""
    assert client.post("/api/setup", json={"name": "me", "password": PASSWORD}).status_code == 403
    wrong = client.post("/api/setup", json={"name": "me", "password": PASSWORD, "code": "nope"})
    assert wrong.status_code == 403 and "server's log" in wrong.json()["detail"]
    code = client.app.state.setup_code
    assert client.post("/api/setup", json={"name": "me", "password": PASSWORD,
                                           "code": code}).status_code == 200


def test_a_job_whose_worker_went_quiet_reads_as_queued(client, signed_in, worker):
    made = upload(signed_in).json()
    client.post("/api/worker/claim", headers=worker)
    with client.app.state.store.db() as db:
        db.execute("UPDATE jobs SET lease_until = 1")
    assert signed_in.get(f"/api/jobs/{made['job']['id']}").json()["state"] == "queued"
    assert signed_in.get("/api/pieces").json()[0]["job"]["stage"] == "Waiting for a worker"


def test_a_worker_cannot_fetch_another_accounts_upload(client, signed_in, worker):
    store = client.app.state.store
    with store.db() as db:
        db.execute("INSERT INTO accounts VALUES ('b', 'you', 'x', 0)")
        db.execute("INSERT INTO pieces (id, account_id, title, created) VALUES ('q', 'b', 't', 0)")
        db.execute("INSERT INTO uploads VALUES ('q', 0, ?, 'x.pdf', 'application/pdf')",
                   (store.put_blob(_pdf()),))
    with store.db() as db:
        sha = db.execute("SELECT sha FROM uploads WHERE piece_id = 'q'").fetchone()[0]
    db_job = __import__("sheeets.server.jobs", fromlist=["enqueue"]).enqueue(store, "q")
    assert client.post("/api/worker/claim", headers=worker).status_code == 204
    assert client.get(f"/api/worker/uploads/{sha}", headers=worker).status_code == 404
    assert db_job


def test_a_version_shows_the_readings_warnings_and_what_was_compared(signed_in, worker):
    """A reading the second engine never checked looked checked: its warnings
    were not shown (review finding I6)."""
    upload(signed_in)
    report = {**DOUBTS, "warnings": ["the second engine read nothing (x); no bar has been "
                                     "checked against it"],
              "readings": {"bars_compared": 0, "bars_agreed": 0}}
    version = _claim_and_finish(signed_in, worker, doubts=report)["id"]
    shown = signed_in.get(f"/api/versions/{version}").json()
    assert shown["warnings"] == report["warnings"]
    assert shown["readings"] == {"bars_compared": 0, "bars_agreed": 0}


def test_a_quiet_job_stream_sends_keep_alives_so_the_proxy_keeps_it_open():
    """Nginx closes a response silent for 60 s; Audiveris is silent for minutes
    (review finding I4)."""
    import asyncio

    from sheeets.server.app import job_stream

    states = iter(["running", "running", "running", "running", "done"])

    async def collect():
        out = []
        async for chunk in job_stream(lambda: {"state": next(states)}, poll=0.01, keepalive=0.015):
            out.append(chunk)
        return out

    chunks = asyncio.run(collect())
    assert any(c.startswith(":") for c in chunks)
    assert chunks[-1].startswith("event: done")


def test_a_bar_the_second_engine_did_not_read_is_not_offered(signed_in, worker):
    """On a real part 19 doubts offered the other engine's bar and some of them
    said "the reading at audiveris has no bar here at all": nothing to take."""
    upload(signed_in)
    absent = {"doubts": [{**DOUBTS["doubts"][1], "detail": "the reading at audiveris has no "
                          "bar here at all", "suggestions": []}]}
    version = _claim_and_finish(signed_in, worker, doubts=absent, second=OTHER)["id"]
    assert signed_in.get(f"/api/versions/{version}").json()["doubts"][0]["can_take"] is False


def test_a_piece_is_read_again_and_the_new_reading_becomes_current(signed_in, worker):
    """The owner asked to rescan a piece (2026-11-11): the engines change, and a
    piece read last week should be readable with today's.  The old reading is
    kept as a version; the fresh one is what Review opens."""
    made = upload(signed_in).json()
    piece = made["piece"]["id"]
    first = _claim_and_finish(signed_in, worker)
    again = signed_in.post(f"/api/pieces/{piece}/rescan")
    assert again.status_code == 200, again.text
    assert again.json()["job"]["state"] == "queued"
    second = _claim_and_finish(signed_in, worker)
    shown = signed_in.get(f"/api/pieces/{piece}").json()
    assert shown["current_version_id"] == second["id"]
    assert [v["id"] for v in shown["versions"]] == [first["id"], second["id"]]
    assert shown["versions"][1]["parent_id"] == first["id"]


def test_the_second_engine_is_asked_for_only_on_request(signed_in, worker):
    piece = upload(signed_in).json()["piece"]["id"]
    assert not signed_in.post("/api/worker/claim", headers=worker).json()["job"]["thorough"]
    signed_in.post(f"/api/pieces/{piece}/rescan")
    with_body = {"json": {"thorough": True}}
    assert signed_in.post(f"/api/pieces/{piece}/rescan", **with_body).status_code == 409
    other = upload(signed_in).json()["piece"]["id"]
    _claim_and_finish(signed_in, worker)
    assert signed_in.post(f"/api/pieces/{other}/rescan", **with_body).status_code == 200
    assert signed_in.post("/api/worker/claim", headers=worker).json()["job"]["thorough"]


def test_a_piece_already_waiting_or_being_read_is_not_queued_twice(signed_in, worker):
    made = upload(signed_in).json()
    piece = made["piece"]["id"]
    assert signed_in.post(f"/api/pieces/{piece}/rescan").status_code == 409
    signed_in.post("/api/worker/claim", headers=worker)
    assert signed_in.post(f"/api/pieces/{piece}/rescan").status_code == 409


def test_a_failed_reading_can_be_tried_again(signed_in, worker):
    made = upload(signed_in).json()
    claimed = signed_in.post("/api/worker/claim", headers=worker).json()
    signed_in.post(f"/api/worker/jobs/{claimed['job']['id']}/failure", headers=worker,
                   json={"error": "copisteria stopped"})
    again = signed_in.post(f"/api/pieces/{made['piece']['id']}/rescan")
    assert again.status_code == 200
    assert signed_in.get(f"/api/pieces/{made['piece']['id']}").json()["job"]["state"] == "queued"


def test_a_deleted_piece_is_gone_with_its_versions_and_files(client, signed_in, worker):
    made = upload(signed_in).json()
    piece = made["piece"]["id"]
    version = _claim_and_finish(signed_in, worker)
    store = client.app.state.store
    with store.db() as db:
        shas = [r[0] for r in db.execute("SELECT sha FROM uploads UNION SELECT musicxml_sha "
                                         "FROM versions UNION SELECT doubts_sha FROM versions")]
    assert signed_in.delete(f"/api/pieces/{piece}").status_code == 204
    assert signed_in.get(f"/api/pieces/{piece}").status_code == 404
    assert signed_in.get(f"/api/versions/{version['id']}").status_code == 404
    assert signed_in.get("/api/pieces").json() == []
    with store.db() as db:
        for table in ("uploads", "versions", "jobs", "doubt_reviews", "version_files", "renders"):
            assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0, table
    assert not any(store.blob_path(sha).exists() for sha in shas)


def test_a_file_another_piece_still_uses_is_kept_when_one_is_deleted(client, signed_in, worker):
    """Blobs are stored once by their hash, so the same scan uploaded twice is
    one file; deleting one piece must not take the other's scan with it."""
    first = upload(signed_in).json()["piece"]["id"]
    second = upload(signed_in).json()["piece"]["id"]
    store = client.app.state.store
    with store.db() as db:
        sha = db.execute("SELECT sha FROM uploads WHERE piece_id = ?", (second,)).fetchone()[0]
    assert signed_in.delete(f"/api/pieces/{first}").status_code == 204
    assert store.blob_path(sha).exists()
    assert signed_in.get(f"/api/pieces/{second}/scan/1.png").status_code == 200


def test_a_piece_deleted_while_it_is_read_turns_its_worker_away(signed_in, worker):
    made = upload(signed_in).json()
    claimed = signed_in.post("/api/worker/claim", headers=worker).json()
    assert signed_in.delete(f"/api/pieces/{made['piece']['id']}").status_code == 204
    late = signed_in.post(f"/api/worker/jobs/{claimed['job']['id']}/progress", headers=worker,
                          json={"stage": "Reading", "done": 1, "total": 2, "line": "x"})
    assert late.status_code == 409


def test_another_accounts_piece_cannot_be_deleted_or_read_again(client, signed_in):
    made = upload(signed_in).json()
    store = client.app.state.store
    with store.db() as db:
        db.execute("INSERT INTO accounts VALUES ('other', 'them', 'x', 0)")
    stranger = auth.new_token(store, "other", "phone")
    headers = {"Authorization": f"Bearer {stranger}"}
    piece = made["piece"]["id"]
    assert client.delete(f"/api/pieces/{piece}", headers=headers).status_code == 404
    assert client.post(f"/api/pieces/{piece}/rescan", headers=headers).status_code == 404
    assert signed_in.get(f"/api/pieces/{piece}").status_code == 200


# --------------------------------------------------- the desktop and Android apps

APP_ORIGINS = ["http://tauri.localhost", "https://tauri.localhost", "tauri://localhost"]


@pytest.mark.parametrize("origin", APP_ORIGINS)
def test_the_apps_origins_may_read_an_answer(client, origin):
    """The shells load the interface from their own origin, so every call to
    the server is cross-origin: Windows and Android serve it from
    http://tauri.localhost, Linux and macOS from tauri://localhost."""
    answer = client.get("/api/health", headers={"Origin": origin})
    assert answer.status_code == 200
    assert answer.headers["access-control-allow-origin"] == origin


def test_any_other_origin_is_told_nothing(client):
    answer = client.get("/api/health", headers={"Origin": "https://example.com"})
    assert answer.status_code == 200
    assert "access-control-allow-origin" not in answer.headers


def test_no_origin_is_ever_allowed_with_credentials(client):
    """Sign-in is a bearer token the app sends itself, never a cookie, so the
    browser is not asked to attach anything of its own."""
    for origin in APP_ORIGINS:
        answer = client.get("/api/health", headers={"Origin": origin})
        assert "access-control-allow-credentials" not in answer.headers
        assert answer.headers["access-control-allow-origin"] != "*"


def test_a_preflight_for_the_token_header_is_answered(client):
    answer = client.options("/api/pieces", headers={
        "Origin": "http://tauri.localhost", "Access-Control-Request-Method": "PUT",
        "Access-Control-Request-Headers": "authorization,content-type"})
    assert answer.status_code == 200
    assert "authorization" in answer.headers["access-control-allow-headers"].lower()
    assert "PUT" in answer.headers["access-control-allow-methods"]


def test_a_preflight_from_another_origin_is_refused(client):
    answer = client.options("/api/pieces", headers={
        "Origin": "https://example.com", "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "authorization"})
    assert answer.status_code == 400
    assert "access-control-allow-origin" not in answer.headers


def test_the_page_count_header_can_be_read_across_origins(client):
    """Review and Proofread read X-Pages off a score page's answer; a browser
    hides every header that is not named here from a cross-origin page."""
    answer = client.get("/api/health", headers={"Origin": "http://tauri.localhost"})
    assert "x-pages" in answer.headers["access-control-expose-headers"].lower()


def test_more_origins_can_be_named_and_a_wildcard_cannot(monkeypatch, settings):
    from sheeets.server.app import app_origins
    monkeypatch.setenv("SHEEETS_APP_ORIGINS", "http://localhost:1420, https://stand.example")
    assert app_origins()[-2:] == ["http://localhost:1420", "https://stand.example"]
    assert app_origins()[:3] == APP_ORIGINS
    monkeypatch.setenv("SHEEETS_APP_ORIGINS", "*")
    with pytest.raises(ValueError):
        app_origins()


def test_a_browser_asks_for_the_interface_again_and_keeps_its_named_files(client, monkeypatch, tmp_path):
    """After a deploy the owner's browser went on with the interface from
    before it, and drew the old pages (2026-12-02)."""
    from sheeets.server import app as server

    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<p>here</p>")
    (tmp_path / "assets" / "index-abc.js").write_text("1")
    monkeypatch.setattr(server, "WEB", tmp_path)
    for path in ("/", "/index.html"):
        assert client.get(path).headers["cache-control"] == "no-cache"
    assert "immutable" in client.get("/assets/index-abc.js").headers["cache-control"]


def test_the_library_list_says_of_each_piece_what_the_piece_says_of_itself(signed_in):
    """The list is built from a few queries over every piece (it was five
    queries a piece, 1.2 s for 173 pieces on the server, 2026-12-09); each
    entry must still be exactly what asking for that piece alone gives: its
    latest job, its versions in order, how its first version began, its live
    markings, its uploads."""
    store = signed_in.app.state.store
    ids = [upload(signed_in, title=t).json()["piece"]["id"] for t in ("One", "Two", "Three")]
    with store.db() as db:
        account = db.execute("SELECT id FROM accounts").fetchone()[0]
        for n, (v, piece, at, prov) in enumerate([
                ("v1", ids[0], 10.0, {"part_of": "x"}), ("v2", ids[0], 20.0, {}),
                ("v3", ids[1], 5.0, {"written": True})]):
            db.execute("INSERT INTO versions (id, piece_id, parent_id, created, provenance_json, "
                       "musicxml_sha, doubts_sha) VALUES (?,?,?,?,?,?,?)",
                       (v, piece, None if n != 1 else "v1", at, json.dumps(prov), "m", "d"))
        db.execute("INSERT INTO jobs (id, piece_id, state, created) VALUES ('late', ?, 'done', 1e12)",
                   (ids[1],))
        for k, removed in enumerate([0, 0, 1]):
            db.execute("INSERT INTO annotations (id, piece_id, account_id, surface, layer, body_json, "
                       "created, removed) VALUES (?,?,?,?,?,?,?,?)",
                       (f"a{k}", ids[0], account, "scan", "mine", "{}", 1.0, removed))
    listed = {p["id"]: p for p in signed_in.get("/api/pieces").json()}
    for piece in ids:
        alone = signed_in.get(f"/api/pieces/{piece}").json()
        alone.pop("scan_pages")
        assert listed[piece] == alone
    assert [v["id"] for v in listed[ids[0]]["versions"]] == ["v1", "v2"]
    assert listed[ids[0]]["origin"] == "part" and listed[ids[1]]["origin"] == "written"
    assert listed[ids[2]]["origin"] == "import" and listed[ids[2]]["versions"] == []
    assert listed[ids[1]]["job"]["id"] == "late"
    assert listed[ids[0]]["markings"] == 2 and listed[ids[2]]["markings"] == 0
    assert listed[ids[2]]["uploads"][0]["filename"] == "scan.pdf"
