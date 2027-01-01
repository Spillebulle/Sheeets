"""What a build or a release takes away afterwards, and what it must never touch.
No server: Docker is a stand-in that keeps images and refuses what Docker refuses."""

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _tool(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


left = _tool("leftovers")
NOW = 1_800_000_000.0
ENV = '/bin/sh -c #(nop)  ENV PYTHONUTF8=1 SHEEETS_AUDIVERIS=/opt/audiveris/bin/Audiveris SHEEETS_DATA=/data'
CMD = '/bin/sh -c #(nop)  CMD ["sheeets" "serve" "--data" "/data" "--port" "8080"]'
BUILT = [CMD, "COPY src/ /src/src/", ENV, "ADD file:ubuntu in /"]


def image(ident, *names, age=3600, steps=BUILT, digests=()):
    return {"Id": ident, "RepoTags": list(names) or None, "RepoDigests": list(digests),
            "Created": NOW - age, "steps": steps}


class Reply:
    def __init__(self, status, body=None):
        self.status_code, self.body = status, body

    def json(self):
        return self.body


class Docker:
    def __init__(self, images, containers=(), volumes=()):
        self.images = {i["Id"]: i for i in images}
        self.containers, self.volumes, self.asked = list(containers), set(volumes), []

    def __call__(self, method, path, params=None):
        self.asked.append((method, path, params))
        if path == "/images/json":
            return Reply(200, list(self.images.values()))
        if path == "/containers/json":
            assert params == {"all": 1}, "a stopped container counts as use"
            return Reply(200, [{"ImageID": i, "Names": [f"/{n}"]} for n, i in self.containers])
        if path == "/system/df":
            return Reply(200, {"LayersSize": 10**9 * len(self.images)})
        kind, _, rest = path[1:].partition("/")
        if kind == "volumes":
            there = rest in self.volumes
            self.volumes.discard(rest)
            return Reply(204 if there else 404, {})
        rest = rest.removesuffix("/json").removesuffix("/history")
        found = next((i for i in self.images.values() if i["Id"] == rest or rest in left.names_of(i)), None)
        if found is None:
            return Reply(404, {"message": "No such image"})
        if path.endswith("/history"):
            return Reply(200, [{"CreatedBy": step} for step in found["steps"]])
        if method == "GET":
            return Reply(200, {**found, "Created": "2026-12-22T10:00:00Z"})
        if any(i == found["Id"] for _, i in self.containers):
            return Reply(409, {"message": "image is being used by a container"})
        if rest != found["Id"] and len(left.names_of(found)) > 1:
            found["RepoTags"].remove(rest)
        else:
            del self.images[found["Id"]]
        return Reply(200, [])

    @property
    def deleted(self):
        return [(path, params) for method, path, params in self.asked if method == "DELETE"]


def chosen(images, used=None):
    return left.choose(images, used or {}, {i["Id"]: i["steps"] for i in images}, NOW)


def test_the_builds_that_lost_their_name_go_and_the_running_one_and_the_way_back_stay():
    images = [image("now", "sheeets:latest"), image("before", "sheeets:previous"),
              image("old1"), image("old2", age=40 * 86400)]
    go, stay = chosen(images, {"now": ["sheeets-api-1"]})
    assert go == ["old1", "old2"] and stay == {}


def test_an_unnamed_image_that_a_container_was_made_from_stays_even_if_the_container_is_stopped():
    """After a failed deploy the running image is the one without a name."""
    go, stay = chosen([image("running")], {"running": ["sheeets-api-1"]})
    assert go == [] and "sheeets-api-1" in stay["running"]


def test_another_program_s_unnamed_image_is_never_ours():
    """Immich's database and its valkey stand unnamed on fridge, known by their digest."""
    images = [image("valkey", steps=['CMD ["valkey-server"]'], digests=["valkey/valkey@sha256:49"]),
              image("other", steps=['CMD ["python" "app.py"]', "COPY sheeets.txt /x"]),
              image("fetched", digests=["somewhere/sheeets@sha256:1"]),
              image("unread", steps=[])]
    go, stay = chosen(images)
    assert go == [] and set(stay) == {"valkey", "other", "fetched", "unread"}


def test_a_build_under_way_is_left_and_one_that_stopped_halfway_goes_after_a_day():
    half = ["RUN apt-get install", ENV, "ADD file:ubuntu in /"]
    go, stay = chosen([image("fresh", steps=half), image("stopped", steps=half, age=2 * 86400)])
    assert go == ["stopped"] and "unfinished" in stay["fresh"]


def test_docker_s_own_word_for_no_name_is_not_a_name():
    it = {**image("x"), "RepoTags": ["<none>:<none>"], "RepoDigests": ["<none>@<none>"]}
    assert chosen([it])[0] == ["x"]


def test_a_sweep_takes_them_one_by_one_by_id_and_says_what_went():
    docker = Docker([image("now", "sheeets:latest"), image("a"), image("b"), image("kept", steps=["CMD x"])],
                    [("sheeets-api-1", "now")])
    said = []
    assert left.sweep(docker, said.append, now=NOW) == []
    assert docker.deleted == [("/images/a", None), ("/images/b", None)]     # no force, no prune
    assert set(docker.images) == {"now", "kept"}
    assert "2 unnamed Sheeets image(s) taken away, 2.0 GB free again" in said[-1]
    assert not any("prune" in path for _, path, _ in docker.asked)


def test_a_name_no_longer_wanted_goes_and_a_used_image_keeps_even_that():
    docker = Docker([image("now", "sheeets:latest", "sheeets:fasttest"), image("back", "sheeets:rolled-back"),
                     image("busy", "sheeets:trial")], [("x", "busy"), ("api", "now")])
    docker.containers = [("x", "busy")]
    left.sweep(docker, lambda _: None, names=["sheeets:rolled-back", "sheeets:fasttest", "sheeets:trial",
                                              "sheeets:never-was"], now=NOW)
    assert left.names_of(docker.images["now"]) == ["sheeets:latest"]
    assert set(docker.images) == {"now", "busy"}


def test_an_image_that_was_given_a_name_since_it_was_chosen_is_left():
    docker = Docker([image("a")])
    plain = docker.__call__

    def call(method, path, params=None):
        if method == "GET" and path == "/images/a/json":
            docker.images["a"]["RepoTags"] = ["sheeets:previous"]
        return plain(method, path, params)

    said = []
    left.sweep(call, said.append, now=NOW)
    assert "a" in docker.images and any("left alone" in line for line in said)


def test_what_docker_refuses_is_said_and_counted_as_left_behind():
    docker = Docker([image("a")])
    plain = docker.__call__
    said = []
    call = lambda method, path, params=None: (Reply(409, {"message": "image has dependent child images"})
                                              if method == "DELETE" else plain(method, path, params))
    assert left.sweep(call, said.append, now=NOW) == ["a"]
    assert any("dependent child images" in line for line in said)


def test_a_sweep_kept_to_some_ids_touches_no_other():
    docker = Docker([image("a"), image("b")])
    assert left.sweep(docker, lambda _: None, only=["a"], now=NOW) == []
    assert set(docker.images) == {"b"}


@pytest.mark.parametrize("name,folder,full,spare", [
    ("f" * 64, "/data", False, True),                  # declared by the image, given nothing by the stack
    ("f" * 64, "/data", True, False),                  # something is in it: never
    ("sheeets_sheeets-data", "/data", False, False),   # the live data, by name
    ("f" * 64, "/var/lib/postgresql", False, False)])  # not a folder of ours
def test_only_an_empty_unnamed_volume_of_our_own_folders_is_spare(name, folder, full, spare):
    made = {"Mounts": [{"Type": "volume", "Name": name, "Destination": folder},
                       {"Type": "bind", "Source": "/mnt", "Destination": "/work"}]}
    assert left.spare_volumes(made, lambda _: full) == ([name] if spare else [])


def test_a_container_a_stopped_script_left_goes_after_a_day_and_lets_its_image_go():
    """One of 19 December stood on pancake, made and never started, and held its image."""
    mark = {left.THROWAWAY: "1"}
    made = [{"Id": "old", "State": "created", "Created": NOW - 2 * 86400, "Labels": mark},
            {"Id": "busy", "State": "running", "Created": NOW - 2 * 86400, "Labels": mark},
            {"Id": "fresh", "State": "exited", "Created": NOW - 60, "Labels": mark},
            {"Id": "other", "State": "exited", "Created": NOW - 9 * 86400, "Labels": {}},
            {"Id": "bare", "State": "exited", "Created": NOW - 9 * 86400, "Labels": None}]
    assert [c["Id"] for c in left.strays(made, NOW)] == ["old"]
