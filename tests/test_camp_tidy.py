"""The campaign's container on the owner's servers, taken down when a round is
over (`tools/remote/camp.py`, `teardown`).  No server: Docker is a stand-in."""

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytest.importorskip("httpx")


class Reply:
    def __init__(self, status, body=None):
        self.status_code, self.body = status, body

    def json(self):
        return self.body


@pytest.fixture
def camp(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "tools"))
    monkeypatch.syspath_prepend(str(ROOT / "tools" / "remote"))
    spec = importlib.util.spec_from_file_location("camp", ROOT / "tools" / "remote" / "camp.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.deleted, module.working = [], ""

    class Docker:
        prefix = ""

        def __init__(self, host, **_):
            self.http = self

        __enter__ = lambda self: self
        __exit__ = lambda self, *_: None

        def container(self, _name):
            return {"State": {"Running": True}}

        def exec(self, *_):
            return 0, module.working

        def get(self, path):
            return Reply(200, {"Id": "sha256:camp"})

        def call(self, method, path, params=None):
            return self.request(method, path, params)

        def request(self, method, path, params=None):
            if method == "DELETE":
                module.deleted.append((path, params))
                return Reply(200, [])
            return Reply(200, {} if path == "/system/df" else {"Id": "sha256:camp"} if path.startswith("/images/sheeets") else [])

    monkeypatch.setattr(module, "Docker", Docker)
    return module


def test_a_round_that_is_over_leaves_its_readings_and_nothing_else(camp):
    camp.teardown("fridge")
    assert camp.deleted == [("/containers/sheeets-camp", {"force": 1, "v": 1}),
                            ("/images/sheeets-camp:gpu", None)]


def test_the_readings_go_only_when_that_is_asked(camp):
    camp.teardown("pancake", volume=True)
    assert camp.deleted[-1] == ("/volumes/sheeets-camp", None)


def test_nothing_goes_while_the_campaign_is_at_work(camp):
    camp.working = "/opt/sheeets/bin/python /camp/bin/camp_server.py read --tag r1"
    with pytest.raises(SystemExit, match="at work"):
        camp.teardown("fridge", volume=True)
    assert camp.deleted == []
