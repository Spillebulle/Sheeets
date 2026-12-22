"""The app's own sounds kept on the server and served by their sha256
(`server/builtin_sounds.py`), and `sheeets sounds-upload` sending them there
(`server/sounds_upload.py`).  The owner, 2026-12-22: lossless, "On demand,
kept": the app ships only the index; a device fetches a sound from here the
first time it is played."""

import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from sheeets.server import builtin_sounds, sounds_upload
from tests.test_server_api import client, settings, signed_in  # noqa: F401

FLAC = b"fLaC" + bytes(range(256)) * 40


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def put(client, data: bytes, first: int = 0, last: int | None = None, name: str | None = None):
    last = len(data) - 1 if last is None else last
    return client.put(f"/api/sounds/builtin/{name or sha(data)}", content=data[first:last + 1],
                      headers={"Content-Range": f"bytes {first}-{last}/{len(data)}"})


def test_a_sound_sent_is_served_by_its_sha_and_kept_by_the_browser_for_good(signed_in):
    assert signed_in.get(f"/api/sounds/builtin/{sha(FLAC)}").status_code == 404
    assert put(signed_in, FLAC).json() == {"have": True, "received": len(FLAC)}
    got = signed_in.get(f"/api/sounds/builtin/{sha(FLAC)}")
    assert got.status_code == 200 and got.content == FLAC
    assert got.headers["content-type"] == "audio/flac"
    assert "immutable" in got.headers["cache-control"]
    assert signed_in.post("/api/sounds/builtin/have", json=[sha(FLAC), sha(b"x")]).json() == {sha(FLAC): "have", sha(b"x"): 0}


def test_only_a_device_of_an_account_may_fetch_or_send_one(signed_in):
    put(signed_in, FLAC)
    stranger = TestClient(signed_in.app)
    assert stranger.get(f"/api/sounds/builtin/{sha(FLAC)}").status_code == 401
    assert put(stranger, b"fLaC other").status_code == 401


def test_a_sound_sent_in_pieces_is_resumed_from_what_arrived(signed_in):
    half = len(FLAC) // 2
    assert put(signed_in, FLAC, 0, half - 1).json() == {"have": False, "received": half}
    assert signed_in.post("/api/sounds/builtin/have", json=[sha(FLAC)]).json() == {sha(FLAC): half}
    late = put(signed_in, FLAC, half + 10)
    assert late.status_code == 409 and late.json()["detail"]["received"] == half
    assert put(signed_in, FLAC, half).json()["have"] is True
    assert signed_in.get(f"/api/sounds/builtin/{sha(FLAC)}").content == FLAC


def test_what_is_not_its_name_or_not_flac_is_thrown_away(signed_in):
    assert put(signed_in, FLAC, name=sha(b"something else")).status_code == 422
    ogg = b"OggS" + bytes(100)
    assert put(signed_in, ogg).status_code == 422
    assert signed_in.get(f"/api/sounds/builtin/{sha(ogg)}").status_code == 404
    assert not list((signed_in.app.state.store.root / "builtin-sounds" / ".partial").iterdir())
    assert signed_in.get("/api/sounds/builtin/not-a-sha").status_code == 422


def test_the_sounds_may_not_pass_their_limit(signed_in):
    signed_in.app.state.store.settings.builtin_sounds_bytes = len(FLAC) + 10
    assert put(signed_in, FLAC).status_code == 200
    other = b"fLaC" + bytes(64)
    assert put(signed_in, other).status_code == 413


def test_the_sounds_are_apart_from_the_blobs_the_sweep_lets_go_of(signed_in):
    put(signed_in, FLAC)
    store = signed_in.app.state.store
    assert builtin_sounds.path_of(store, sha(FLAC)).is_file()
    assert not store.blob_path(sha(FLAC)).exists()


# ------------------------------------------------------------ sounds-upload

def made(tmp_path, sounds: dict[str, bytes]) -> dict:
    # a sound in one part, as `make_sounds.parted` writes a small one; its whole file is not sent
    (tmp_path / "parts").mkdir(exist_ok=True)
    for name, data in sounds.items():
        (tmp_path / "parts" / f"{name}.0.flac").write_bytes(data)
    return {"sounds": {name: {"sum": sha(b"whole " + data), "bytes": len(data) + 6, "parts": [[sha(data), len(data), [[0, 0.0]]]]}
                       for name, data in sounds.items()}}


def test_upload_sends_what_the_server_lacks_and_nothing_twice(signed_in, tmp_path, monkeypatch):
    monkeypatch.setattr(sounds_upload, "CHUNK", 1000)       # pieces, as the 8 MB ones of a real set
    big, small = FLAC * 3, b"fLaC small"
    index = made(tmp_path, {"piano": big, "snare": small})
    put(signed_in, small)
    files = sounds_upload.planned(tmp_path, index)
    said = []
    assert sounds_upload.send(signed_in, files, said.append) == (1, len(big))
    assert said == [f"piano.0: {len(big) / 1e6:.2f} MB sent"]
    assert signed_in.get(f"/api/sounds/builtin/{sha(big)}").content == big
    assert sounds_upload.send(signed_in, files, said.append) == (0, 0)


def test_upload_carries_on_where_an_earlier_run_stopped(signed_in, tmp_path, monkeypatch):
    monkeypatch.setattr(sounds_upload, "CHUNK", 1000)
    big = FLAC * 3
    put(signed_in, big, 0, 999)
    files = sounds_upload.planned(tmp_path, made(tmp_path, {"piano": big}))
    assert sounds_upload.send(signed_in, files, lambda _: None) == (1, len(big) - 1000)
    assert signed_in.get(f"/api/sounds/builtin/{sha(big)}").content == big


def test_upload_refuses_a_folder_that_does_not_fit_the_index_before_sending_anything(tmp_path):
    index = made(tmp_path, {"piano": FLAC})
    index["sounds"]["gong"] = {"sum": sha(b"gong"), "bytes": 4, "parts": [[sha(b"gong"), 4, [[0, 0.0]]]]}
    index["sounds"]["old"] = {"sum": "7e5c6744a3"}
    (tmp_path / "parts" / "piano.0.flac").write_bytes(FLAC + b"changed")
    with pytest.raises(ValueError) as why:
        sounds_upload.planned(tmp_path, index)
    said = str(why.value)
    assert "piano: piano.0.flac has another sha256 than the index says" in said
    assert "gong:" in said and "is not there" in said
    assert "old: the index lists no parts of it" in said


def test_the_command_signs_in_sends_and_lets_go_of_its_device(signed_in, tmp_path, monkeypatch):
    index = made(tmp_path, {"snare": FLAC})
    (tmp_path / "index.json").write_text(json.dumps(index), encoding="utf8")
    # the server under test, as an httpx client the command makes itself
    monkeypatch.setattr(sounds_upload.httpx, "Client", lambda **kw: TestClient(signed_in.app, base_url="http://testserver", headers=kw.get("headers")))
    monkeypatch.setenv("SHEEETS_PASSWORD", "a long password")
    store = signed_in.app.state.store
    with store.db() as db:
        name = db.execute("SELECT name FROM accounts").fetchone()[0]
        before = db.execute("SELECT COUNT(*) FROM devices WHERE revoked = 0").fetchone()[0]
    assert sounds_upload.main(tmp_path, "http://testserver", tmp_path / "index.json", name, None) == 0
    assert builtin_sounds.path_of(store, sha(FLAC)).is_file()
    with store.db() as db:
        assert db.execute("SELECT COUNT(*) FROM devices WHERE revoked = 0").fetchone()[0] == before
