"""Sample libraries and variants kept on the server for every device of an
account (`server/sounds.py`): files sent in pieces and resumed, a set's record
taken only once its files are here, files served only to their account, a
set deleted taking its unshared files with it, and variants saved over the
revision a device last had."""

import hashlib
import sqlite3

from fastapi.testclient import TestClient

from sheeets.server import auth, sounds
from tests.test_server_api import client, settings, signed_in  # noqa: F401


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def send(client, data: bytes, first: int = 0, last: int | None = None):
    last = len(data) - 1 if last is None else last
    return client.put(f"/api/sounds/files/{sha(data)}", content=data[first:last + 1],
                      headers={"Content-Range": f"bytes {first}-{last}/{len(data)}"})


def a_set(set_id="s1", files=(("a.wav", b"one"),), name="Bells"):
    return {"id": set_id, "name": name, "format": "sfz", "record": {"instruments": [{"name": name}]},
            "files": [{"path": p, "sha": sha(d), "size": len(d)} for p, d in files]}


def other_account(client) -> TestClient:
    store = client.app.state.store
    account = "other"            # one account is all `create_account` makes on a server
    with store.db() as db:
        db.execute("INSERT INTO accounts (id, name, password_hash, created) VALUES ('other', 'other', 'x', 0)")
    other = TestClient(client.app)
    other.headers["Authorization"] = f"Bearer {auth.new_token(store, account, 'phone')}"
    return other


def test_a_set_is_kept_once_its_files_are_here_and_listed_with_its_record(signed_in):
    body = a_set(files=(("a.wav", b"one"), ("b.wav", b"two")))
    refused = signed_in.put("/api/sounds/sets/s1", json=body)
    assert refused.status_code == 409 and refused.json()["detail"]["missing"] == ["a.wav", "b.wav"]
    assert send(signed_in, b"one").json() == {"have": True, "received": 3}
    assert send(signed_in, b"two").json()["have"]
    assert signed_in.put("/api/sounds/sets/s1", json=body).status_code == 200
    listed = signed_in.get("/api/sounds").json()
    assert [s["name"] for s in listed["sets"]] == ["Bells"] and listed["bytes"] == 6
    assert listed["sets"][0]["record"] == {"instruments": [{"name": "Bells"}]}
    whole = signed_in.get("/api/sounds/sets/s1").json()
    assert [(f["path"], f["size"]) for f in whole["files"]] == [("a.wav", 3), ("b.wav", 3)]
    assert signed_in.get(f"/api/sounds/files/{sha(b'two')}").content == b"two"


def test_a_file_sent_in_pieces_is_resumed_from_what_arrived(signed_in):
    data = bytes(range(256)) * 40
    assert send(signed_in, data, 0, 4095).json() == {"have": False, "received": 4096}
    assert signed_in.post("/api/sounds/have", json=[sha(data)]).json() == {sha(data): 4096}
    skipped = send(signed_in, data, 8192)
    assert skipped.status_code == 409 and skipped.json()["detail"]["received"] == 4096
    assert send(signed_in, data, 4096, 8191).json()["received"] == 8192
    assert send(signed_in, data, 8192).json() == {"have": True, "received": len(data)}
    assert signed_in.post("/api/sounds/have", json=[sha(data)]).json() == {sha(data): "have"}


def test_a_file_that_is_not_its_name_is_thrown_away(signed_in):
    wrong = signed_in.put(f"/api/sounds/files/{sha(b'right')}", content=b"wrong",
                          headers={"Content-Range": "bytes 0-4/5"})
    assert wrong.status_code == 422
    assert signed_in.post("/api/sounds/have", json=[sha(b"right")]).json() == {sha(b"right"): 0}
    store = signed_in.app.state.store
    assert not store.blob_path(sha(b"right")).exists()


def test_a_piece_larger_than_the_limit_or_its_range_is_refused(signed_in):
    big = sounds.CHUNK + 1
    assert signed_in.put(f"/api/sounds/files/{'0' * 64}", content=b"x",
                         headers={"Content-Range": f"bytes 0-{big - 1}/{big}"}).status_code == 422
    assert signed_in.put(f"/api/sounds/files/{'0' * 64}", content=b"xx",
                         headers={"Content-Range": "bytes 0-0/1"}).status_code == 422
    assert signed_in.put(f"/api/sounds/files/{'0' * 64}", content=b"x").status_code == 422


def test_the_library_may_not_pass_the_accounts_limit(signed_in):
    signed_in.app.state.store.settings.sounds_bytes = 6
    send(signed_in, b"one")
    signed_in.put("/api/sounds/sets/s1", json=a_set())
    assert send(signed_in, b"three").status_code == 413
    assert send(signed_in, b"two").json()["have"]


def test_another_account_neither_sees_nor_learns_of_a_set_or_its_files(signed_in):
    send(signed_in, b"one")
    signed_in.put("/api/sounds/sets/s1", json=a_set())
    other = other_account(signed_in)
    assert other.get("/api/sounds").json()["sets"] == []
    assert other.get("/api/sounds/sets/s1").status_code == 404
    assert other.get(f"/api/sounds/files/{sha(b'one')}").status_code == 404
    assert other.post("/api/sounds/have", json=[sha(b"one")]).json() == {sha(b"one"): 0}
    refused = other.put("/api/sounds/sets/s1", json=a_set())
    assert refused.status_code == 409
    assert send(other, b"one").json()["have"]                 # sent whole, then it is its own
    assert other.put("/api/sounds/sets/s1", json=a_set(name="Mine")).status_code == 200
    assert signed_in.get("/api/sounds/sets/s1").json()["name"] == "Bells"
    assert other.delete("/api/sounds/sets/s1").status_code == 204
    assert signed_in.get(f"/api/sounds/files/{sha(b'one')}").content == b"one"


def test_a_deleted_set_takes_the_files_no_other_set_names(signed_in):
    for d in (b"one", b"two"):
        send(signed_in, d)
    signed_in.put("/api/sounds/sets/s1", json=a_set("s1", (("a.wav", b"one"), ("b.wav", b"two"))))
    signed_in.put("/api/sounds/sets/s2", json=a_set("s2", (("x.wav", b"two"),)))
    store = signed_in.app.state.store
    assert signed_in.delete("/api/sounds/sets/s1").status_code == 204
    assert not store.blob_path(sha(b"one")).exists() and store.blob_path(sha(b"two")).exists()
    assert [s["id"] for s in signed_in.get("/api/sounds").json()["sets"]] == ["s2"]
    assert signed_in.get("/api/sounds").json()["bytes"] == 3
    assert signed_in.delete("/api/sounds/sets/s1").status_code == 404


def test_a_set_sent_again_replaces_its_files_and_lets_go_of_the_old_ones(signed_in):
    for d in (b"one", b"two"):
        send(signed_in, d)
    signed_in.put("/api/sounds/sets/s1", json=a_set(files=(("a.wav", b"one"),)))
    created = signed_in.get("/api/sounds").json()["sets"][0]["created"]
    signed_in.put("/api/sounds/sets/s1", json=a_set(files=(("a.wav", b"two"),)))
    assert not signed_in.app.state.store.blob_path(sha(b"one")).exists()
    assert signed_in.get("/api/sounds").json()["sets"][0]["created"] == created


def test_a_piece_and_a_sound_file_share_a_blob_without_either_deleting_it(signed_in):
    """`forget_unused` counts the sound tables: deleting a piece whose upload
    is the same bytes as a sound file leaves the file."""
    store = signed_in.app.state.store
    send(signed_in, b"one")
    signed_in.put("/api/sounds/sets/s1", json=a_set())
    with store.db() as db:
        assert store.forget_unused(db, {sha(b"one")}) == 0
    assert store.blob_path(sha(b"one")).exists()


def test_variants_are_saved_over_the_revision_a_device_last_had(signed_in):
    assert signed_in.get("/api/sounds/variants").json() == {"kept": None, "revision": 0}
    kept = {"list": [{"id": "v1", "name": "Soft"}], "live": {}, "score": {}}
    assert signed_in.put("/api/sounds/variants", json={"kept": kept, "revision": 0}).json() == {"revision": 1}
    late = signed_in.put("/api/sounds/variants", json={"kept": {"list": []}, "revision": 0})
    assert late.status_code == 409 and late.json()["detail"]["kept"] == kept
    assert late.json()["detail"]["revision"] == 1
    assert signed_in.get("/api/sounds/variants").json() == {"kept": kept, "revision": 1}
    assert other_account(signed_in).get("/api/sounds/variants").json()["kept"] is None


def test_the_tables_follow_the_rules_an_older_server_relies_on(tmp_path):
    """Made only if missing, no column without a default but the keys, and
    nothing dropped or renamed (`tests/test_snapshot.py` on the release side)."""
    import re
    assert not re.search(r"\b(DROP|RENAME)\b", sounds.SCHEMA)
    for statement in re.findall(r"CREATE (?:TABLE|INDEX)\b[^(]*", sounds.SCHEMA):
        assert "IF NOT EXISTS" in statement
    db = sqlite3.connect(tmp_path / "t.db")
    db.executescript(sounds.SCHEMA)
    db.executescript(sounds.SCHEMA)
    source = (sounds.__file__ and open(sounds.__file__, encoding="utf-8").read())
    assert not re.findall(r"INSERT (?:OR \w+ )?INTO (\w+) VALUES", source)
