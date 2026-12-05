"""Test builds for the owner's tablet, served from `<data>/downloads`."""

from fastapi.testclient import TestClient

from sheeets.server.app import create_app
from sheeets.server.config import Settings


def a_client(tmp_path):
    return TestClient(create_app(Settings(data=tmp_path)))


def test_a_test_build_put_in_the_downloads_folder_is_listed_and_served(tmp_path):
    (tmp_path / "downloads").mkdir()
    (tmp_path / "downloads" / "sheeets-0.6.3-beta.1.apk").write_bytes(b"PK apk")
    client = a_client(tmp_path)
    listed = client.get("/downloads")
    assert listed.status_code == 200 and "sheeets-0.6.3-beta.1.apk" in listed.text
    got = client.get("/downloads/sheeets-0.6.3-beta.1.apk")
    assert got.status_code == 200 and got.content == b"PK apk"
    assert got.headers["content-type"] == "application/vnd.android.package-archive"


def test_nothing_but_an_apk_in_the_folder_itself_is_served(tmp_path):
    (tmp_path / "downloads").mkdir()
    (tmp_path / "downloads" / "notes.txt").write_text("private")
    (tmp_path / "secret.apk").write_bytes(b"outside")
    client = a_client(tmp_path)
    assert client.get("/downloads/notes.txt").status_code == 404
    assert b"outside" not in client.get("/downloads/..%2Fsecret.apk").content   # falls through to the app's page
    assert client.get("/downloads/missing.apk").status_code == 404


def test_with_no_folder_the_page_says_there_is_none(tmp_path):
    assert "None at the moment." in a_client(tmp_path).get("/downloads").text
