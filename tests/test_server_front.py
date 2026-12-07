"""A titles-only reading: the words round the music, no notes, no version."""

from sheeets.server import worker
from tests.test_server_api import _pdf
from tests.test_server_worker import fake_read, server  # noqa: F401  (a fixture)


def fake_front(found=None, seen=None):
    def front(source, progress, name=""):
        if seen is not None:
            seen.append(name)
        progress(0, 2)
        progress(1, 2)
        return found or {"fields": {"composer": "A. Writer", "subtitle": "for band", "part": "Timpani"},
                         "offered": {"title": "Moon Over Nowhere"},
                         "movements": [{"page": 1, "system": 0, "number": "I", "title": "I. Dawn"},
                                       {"page": 2, "system": 3, "number": "II", "title": "II. Dusk"}],
                         "warnings": []}
    return front


def upload(server, read, title=""):
    data = {"read": read}
    if title:
        data["title"] = title
    return server.device.post("/api/pieces", files=[("files", ("night-march.pdf", _pdf(2), "application/pdf"))],
                              data=data)


def test_the_upload_takes_three_choices_and_refuses_a_fourth(server):
    assert upload(server, "1").json()["job"]["mode"] == "full"
    assert upload(server, "0").json()["job"] is None
    assert upload(server, "front").json()["job"]["mode"] == "front"
    assert upload(server, "maybe").status_code == 422


def test_a_titles_only_job_fills_the_details_and_offers_the_title_without_making_a_version(server, tmp_path):
    made = upload(server, "front").json()
    names = []
    assert worker.run_once(server.worker, tmp_path / "w", read=fake_read(), front=fake_front(seen=names))
    assert names == ["night-march"]
    piece = server.device.get(f"/api/pieces/{made['piece']['id']}").json()
    assert piece["job"]["state"] == "done" and piece["job"]["version_id"] is None
    assert piece["current_version_id"] is None
    assert (piece["composer"], piece["subtitle"], piece["instrument"]) == ("A. Writer", "for band", "Timpani")
    # the title stays the file's name; what the page prints is offered
    assert piece["title"] == "night-march"
    assert piece["read"]["title"] == "Moon Over Nowhere"
    assert [m["title"] for m in piece["movements"]] == ["I. Dawn", "II. Dusk"]
    assert all(m["measure"] is None for m in piece["movements"])


def test_a_titles_only_job_leaves_what_a_person_set(server, tmp_path):
    made = upload(server, "front", title="My title").json()
    pid = made["piece"]["id"]
    assert server.device.put(f"/api/pieces/{pid}", json={"composer": "Mine"}).status_code == 200
    worker.run_once(server.worker, tmp_path / "w", read=fake_read(), front=fake_front())
    piece = server.device.get(f"/api/pieces/{pid}").json()
    assert piece["title"] == "My title" and piece["composer"] == "Mine"
    assert piece["read"]["composer"] == "A. Writer"      # offered beside it


def test_a_piece_read_for_its_titles_can_be_read_in_full_later(server, tmp_path):
    made = upload(server, "front").json()
    pid = made["piece"]["id"]
    worker.run_once(server.worker, tmp_path / "w", read=fake_read(), front=fake_front())
    job = server.device.post(f"/api/pieces/{pid}/rescan").json()["job"]
    assert job["mode"] == "full"
    worker.run_once(server.worker, tmp_path / "w", read=fake_read(), front=fake_front())
    piece = server.device.get(f"/api/pieces/{pid}").json()
    assert piece["current_version_id"]
    # the reading's own movements replace the ones kept by page
    assert all(m["measure"] is not None for m in piece["movements"])


def test_a_kept_piece_can_be_read_for_its_titles_later(server, tmp_path):
    pid = upload(server, "0").json()["piece"]["id"]
    job = server.device.post(f"/api/pieces/{pid}/rescan", json={"front": True}).json()["job"]
    assert job["mode"] == "front"
    worker.run_once(server.worker, tmp_path / "w", read=fake_read(), front=fake_front())
    assert server.device.get(f"/api/pieces/{pid}").json()["composer"] == "A. Writer"


def test_a_worker_that_does_not_say_it_reads_titles_is_not_given_a_titles_only_job(server):
    upload(server, "front")
    assert server.worker.post("/api/worker/claim").status_code == 204
    assert server.worker.post("/api/worker/claim", params={"modes": "full,front"}).json()["job"]["mode"] == "front"


def test_a_titles_only_job_reports_its_pages_as_progress(server, tmp_path):
    made = upload(server, "front").json()
    seen = []

    def front(source, progress, name=""):
        progress(0, 2)
        seen.append(server.device.get(f"/api/jobs/{made['job']['id']}").json())
        return {"fields": {}, "offered": {}, "movements": []}

    worker.run_once(server.worker, tmp_path / "w", read=fake_read(), front=front)
    assert seen[0]["stage"] == "Reading the titles" and seen[0]["total"] == 2


def test_the_titles_reading_sends_each_role_once_sure_before_offered(monkeypatch, tmp_path):
    from sheeets import front_read
    from sheeets.front_read import Item, Movement, Reading

    def read(source, progress=None):
        progress(0, 1)
        return Reading(items=[
            Item("title", "Moon Over Nowhere", 1, (0, 0, 1, 0.1), 0.6, "ocr", sure=False),
            Item("composer", "Music by A. Writer", 1, (0, 0, 1, 0.1), 0.9, "ocr", name="A. Writer"),
            Item("composer", "B. Other", 2, (0, 0, 1, 0.1), 0.9, "ocr"),
            Item("tempo", "Allegro", 1, (0, 0, 1, 0.1), 0.9, "ocr")],
            movements=[Movement(1, 0, "I", "I. Dawn", first=True), Movement(2, 1, "II", "II", sure=False)])

    monkeypatch.setattr(front_read, "read", read)
    told = []
    found = worker.default_front(tmp_path, lambda d, t: told.append((d, t)))
    assert told == [(0, 1)]
    assert found["fields"] == {"composer": "A. Writer"}
    assert found["offered"] == {"title": "Moon Over Nowhere"}
    assert [m["title"] for m in found["movements"]] == ["I. Dawn"]
