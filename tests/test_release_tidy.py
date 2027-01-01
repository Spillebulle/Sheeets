"""A release takes away what it replaced, after its checks passed and never before.
No server and no build: every step is a stand-in (`tools/release.py`, `tidy`)."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _tool(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Remote:
    """docker/remote.py as the release uses it, writing down what is taken away."""

    def __init__(self, left=(), error=None):
        self.tidied, self.left, self.error = [], list(left), error

    def tidy(self, host, say=print, **what):
        self.tidied.append((host, what))
        if self.error:
            raise self.error
        return self.left

    def spare_volumes(self, host, container):
        return [f"volume of {container}"]

    def image_of(self, host, container):
        return "sha256:before"

    def tag(self, *_):
        pass


@pytest.fixture
def release(monkeypatch, tmp_path):
    module = _tool("release")
    (tmp_path / "src/sheeets/server/web").mkdir(parents=True)
    (tmp_path / "src/sheeets/__init__.py").write_text('__version__ = "9.9.9"')
    (tmp_path / "src/sheeets/server/web/index.html").write_text("assets/a.js")
    monkeypatch.setattr(module, "ROOT", tmp_path)
    monkeypatch.setattr(module, "remote", Remote())
    monkeypatch.setattr(module, "homelab", lambda *a: list(a))
    monkeypatch.setattr(module, "before_deploy", lambda *a: {"moved": True})
    monkeypatch.setattr(module, "after_deploy", lambda held: None)
    monkeypatch.setattr(module, "gpu_card", lambda: None)
    monkeypatch.setattr(module, "fetch", lambda path: '{"version": "9.9.9", "running": 0}'
                        if path == "/api/health" else "assets/a.js")
    monkeypatch.setattr(module, "step", lambda *a, **k: f"{module.PASSED}\nall passed, none skipped")
    return module


def _args(**given):
    from types import SimpleNamespace
    return SimpleNamespace(**{"tag": "sheeets:latest", "host": 2, "keep": False, **given})


def test_a_deploy_that_passed_takes_away_what_it_replaced_on_both_servers(release, tmp_path):
    release.finish(_args(), tmp_path, True)
    release.gpu_half(tmp_path, True)
    assert release.remote.tidied == [
        (2, {"names": ["sheeets:rolled-back"],
             "volumes": ["volume of sheeets-api-1", "volume of sheeets-worker-1"]}),
        (6, {"names": ["sheeets:gpu-rolled-back"], "volumes": ["volume of sheeets-gpu-worker-1"]})]


@pytest.mark.parametrize("breaks", ["before_deploy", "step", "after_deploy"])
def test_a_deploy_that_failed_takes_nothing_away(release, tmp_path, monkeypatch, breaks):
    """What it replaced is what there is to go back to."""
    def fail(*_, **__):
        raise release.Failed(breaks)

    monkeypatch.setattr(release, breaks, fail)
    with pytest.raises(release.Failed):
        release.finish(_args(), tmp_path, True)
    assert release.remote.tidied == []


@pytest.mark.parametrize("breaks", ["step", "gpu_card"])
def test_a_gpu_worker_that_came_up_wrong_takes_nothing_away(release, tmp_path, monkeypatch, breaks):
    def fail(*_, **__):
        raise release.Failed(breaks)

    monkeypatch.setattr(release, breaks, fail)
    with pytest.raises(release.Failed):
        release.gpu_half(tmp_path, True)
    assert release.remote.tidied == []


@pytest.mark.parametrize("remote,said", [
    (Remote(left=["sha256:" + "a" * 64]), "1 unnamed Sheeets image(s) left"),
    (Remote(error=OSError("Portainer is away")), "not tidied")])
def test_images_left_behind_are_a_warning_in_the_release_s_table_and_no_failure(
        release, tmp_path, monkeypatch, remote, said):
    monkeypatch.setattr(release, "remote", remote)
    release.finish(_args(), tmp_path, True)
    name, _, result = release.times[-1]
    assert name == "tidy 2" and result.startswith("WARNING") and said in result


def test_a_test_image_goes_once_it_passed_and_a_standing_name_never(release, tmp_path):
    for args in (_args(tag="sheeets:fasttest"), _args(tag="sheeets:fasttest", keep=True),
                 *(_args(tag=name) for name in sorted(release.STANDING))):
        release.finish(args, tmp_path, False)
    assert [what["names"] for _, what in release.remote.tidied] == [["sheeets:fasttest"]] + [[]] * 7
