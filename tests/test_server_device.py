"""What a device on a stand asks of the server: pages in the shape of its own
screen, a scan kept without being read, and things made with no network, sent
later and perhaps twice."""

import pytest
from xml.etree import ElementTree as ET

from tests.test_server_actions import finish
from tests.test_server_api import _pdf, client, settings, signed_in, worker  # noqa: F401
from tests.test_server_viewer import A, B, plain

from sheeets.server import render, viewer


def put(client, **fields):
    return client.post("/api/pieces", files=[("files", ("part.pdf", _pdf(), "application/pdf"))],
                       data=fields)


# -------------------------------------------------------- the screen's shape


def test_a_page_is_drawn_in_the_shape_of_the_screen_and_holds_more_lines(signed_in, worker):
    put(signed_in)
    version = finish(signed_in, worker, plain(*[A, B] * 90), [])
    sheet = signed_in.get(f"/api/versions/{version}/view/page").json()
    tall = signed_in.get(f"/api/versions/{version}/view/s2100x3350").json()
    assert tall["height"] / tall["width"] == pytest.approx(3350 / 2100)
    assert tall["unit"] == pytest.approx(sheet["unit"], abs=1e-4)      # print of the same size
    first = [sum(b[0] == 1 for b in index["boxes"]) for index in (sheet, tall)]
    assert first[1] > first[0]
    assert signed_in.get(f"/api/versions/{version}/view/s2100x3350/1.svg").status_code == 200


@pytest.mark.parametrize("shape", ["s2100x3333", "s2000x3350", "s2100x100", "s2100x9950", "s2100x"])
def test_only_shapes_in_steps_are_drawn(signed_in, worker, shape):
    put(signed_in)
    version = finish(signed_in, worker, plain(A, B), [])
    assert signed_in.get(f"/api/versions/{version}/view/{shape}").status_code == 404


def test_the_lines_are_spread_over_a_full_page_in_the_shape_of_a_screen():
    tree = viewer.with_bar_ids(plain(*[A, B] * 90))
    music = ET.tostring(tree.getroot(), encoding="unicode")

    def lowest(options):
        pages = render.draw_pages(music, 2100, 3350, options)
        boxes, width, height = viewer.page_boxes(pages[0], 1)
        return max(b[6] for b in boxes) * width / height

    assert lowest({**viewer.LINES, **viewer.FILLED}) > max(0.93, lowest(viewer.LINES))


def test_a_system_taller_than_the_page_is_drawn_whole():
    """Nineteen staves on an upright sheet: the last four were off its bottom edge."""
    tree = viewer.with_bar_ids(plain(A, B, parts=19))
    pages = render.draw_pages(ET.tostring(tree.getroot(), encoding="unicode"), 2100, 2970, viewer.LINES)
    boxes, width, height = viewer.page_boxes(pages[0], 1)
    assert len({b[2] for b in boxes}) == 19
    assert max(b[6] for b in boxes) * width < height


# ------------------------------------------------------- kept, and not read


def test_a_scan_can_be_kept_without_being_read_and_read_later(signed_in, worker):
    made = put(signed_in, read="0").json()
    assert made["job"] is None and made["piece"]["job"] is None
    piece = made["piece"]["id"]
    assert signed_in.get(f"/api/pieces/{piece}").json()["scan_pages"] >= 1
    assert signed_in.get(f"/api/pieces/{piece}/scan/1.png").status_code == 200
    assert signed_in.post("/api/worker/claim", headers=worker).status_code == 204
    assert signed_in.post(f"/api/pieces/{piece}/rescan").json()["job"]["state"] == "queued"


def test_an_upload_is_read_unless_it_says_not_to_be(signed_in):
    assert put(signed_in).json()["job"]["state"] == "queued"
    assert put(signed_in, read="1").json()["job"]["state"] == "queued"


# ------------------------------------------- made with no network, sent later


def test_what_a_device_named_is_one_thing_however_often_it_is_sent(signed_in, worker):
    piece = [put(signed_in, id="piece-of-mine").json()["piece"]["id"] for _ in range(2)]
    assert piece == ["piece-of-mine"] * 2
    assert len(signed_in.get("/api/pieces").json()) == 1

    body = {"id": "list-of-mine", "name": "Saturday"}
    assert [signed_in.post("/api/setlists", json=body).json()["id"] for _ in range(2)] == ["list-of-mine"] * 2
    copy = [signed_in.post("/api/setlists/list-of-mine/duplicate", json={"id": "copy-of-it"}) for _ in range(2)]
    assert {c.json()["name"] for c in copy} == {"Saturday (copy)"}
    assert len(signed_in.get("/api/setlists").json()) == 2

    version = finish(signed_in, worker, plain(A, B), [])
    remark = {"id": "remark-of-mine", "kind": "note", "text": "Look here"}
    for _ in range(2):
        assert signed_in.post(f"/api/versions/{version}/remarks", json=remark).json()["id"] == "remark-of-mine"
    said = signed_in.get("/api/pieces/piece-of-mine/feedback").json()
    assert [r["id"] for r in said["remarks"]] == ["remark-of-mine"]


def test_an_id_that_could_not_be_one_is_refused(signed_in):
    assert put(signed_in, id="../x").status_code == 422
    assert signed_in.post("/api/setlists", json={"id": "a b", "name": "x"}).status_code == 422


def test_a_new_version_is_drawn_for_the_screens_that_asked_before(signed_in, worker):
    put(signed_in)
    first = finish(signed_in, worker, plain(A, B), [])
    assert signed_in.get(f"/api/versions/{first}/view/s2100x3350?instruments=lines").status_code == 200
    put(signed_in)
    second = finish(signed_in, worker, plain(A, B), [])
    store = signed_in.app.state.store
    with store.db() as db:
        db.execute("DELETE FROM renders WHERE version_id = ?", (second,))
        row = db.execute("SELECT * FROM versions WHERE id = ?", (second,)).fetchone()
    signed_in.app.state.view_ready(row)
    with store.db(write=False) as db:
        kinds = {r["kind"] for r in db.execute("SELECT kind FROM renders WHERE version_id = ?", (second,))}
    assert any("s2100x3350" in kind and "i.lines" in kind for kind in kinds)
