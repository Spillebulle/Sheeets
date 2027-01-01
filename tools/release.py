"""The release step in one command, every part timed: web, image, smoke, deploy, live check, beta APK, upload.

    python tools/release.py                                  all of it, onto the owner's server
    python tools/release.py --beta 0.6.3-beta.2              the same, and a beta APK offered there
    python tools/release.py --tag sheeets:fasttest           build and smoke-test only, deploy nothing
    python tools/release.py --tag sheeets:fasttest --host 6  the same on lin-fridge-01
    python tools/release.py --no-gpu                         leave the GPU worker on fridge as it is
    python tools/release.py --rollback                       put back the images the last release replaced

The server is the owner's daily driver (CLAUDE.md, "Production").  So a
deploy also, in this order: opens the library and a sample of pieces (every
protected piece among them, read only), tags the running images
`sheeets:previous` and `sheeets:gpu-previous`, takes a consistent snapshot of
the database inside the running server, starts the new image's server on a
copy of that snapshot in a throwaway container (the live data mounted
read-only) and refuses if a table or column went or a table lost rows, and
after the deploy opens the same pieces again and refuses to call it done if
a piece is missing or one that opened before does not.

After a deploy that passed, and only then, it takes away what the release
replaced, on both servers: every unnamed Sheeets image nothing uses stays no
longer than that, and only the running image and `:previous` are left
(`tools/leftovers.py`).  What is left behind all the same is a warning in the
table at the end.  A test image (`--tag`) goes once it has passed; `--keep`
leaves it.

It asks nothing and pushes nothing: no git push, no tag, no GitHub release.
Deploying (Portainer stack 60) happens only for the tag the stack runs,
`sheeets:latest` on pancake, after the smoke test said every test ran and
passed, and only while the server is reading nothing.  The GPU worker on
lin-fridge-01 (`sheeets:gpu`, stack 61) is built, smoke-tested on its card and
updated after it, the same way: without it, pieces it reads would still be
read by the code before the release.  The beta APK is built
from the committed code (`beta.sh` archives HEAD) on this PC while the image
is built and tested on the server, so the two waits overlap.

Each step prints when it starts and ends; whatever a step writes goes to its
log in the folder printed first, and the last lines of a failed step's log are
printed.  The smoke test's verdict is printed as it comes.  (Portainer sends
the build's own log in large pieces, minutes late, so its steps are in the log
and not on the screen.)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class _Remote:
    """docker/remote.py (Portainer's Docker API), loaded when first used: the
    image's tests import this file without it."""

    def __getattr__(self, name):
        sys.path.insert(0, str(ROOT / "docker"))
        import remote as module
        return getattr(module, name)


remote = _Remote()
HOMELAB = Path.home() / ".claude" / "skills" / "homelab" / "scripts" / "homelab.py"
BETA = Path("E:/sheeets-android/beta.sh")
LIVE = "https://sheeets.blarrowtv.com"
STACK, LIVE_TAG, LIVE_HOST = 60, "sheeets:latest", 2
# The GPU worker (docker/README.md, "A GPU worker"): fridge cannot reach Canonical's package servers.
GPU_STACK, GPU_TAG, GPU_HOST = 61, "sheeets:gpu", 6
GPU_ARGS = ["TORCH_INDEX=cu132", "TORCH_PACKAGES=torch==2.15.0 torchvision==0.29.2",
            "APT_MIRROR=http://mirrors.edge.kernel.org/ubuntu"]
PASSED = "smoke: all checks passed"
# Where the running server keeps things, and what is copied for a rollback.
API, GPU_WORKER, VOLUME = "sheeets-api-1", "sheeets-gpu-worker-1", "sheeets_sheeets-data"
PREVIOUS, GPU_PREVIOUS = "sheeets:previous", "sheeets:gpu-previous"
# Names no test image may have when it is taken away.
STANDING = {LIVE_TAG, GPU_TAG, PREVIOUS, GPU_PREVIOUS, "sheeets-camp:cpu", "sheeets-camp:gpu"}
PYTHON = "/opt/sheeets/bin/python"                 # not on PATH in the image
SNAPSHOT = ROOT / "src/sheeets/server/snapshot.py"
# The owner's pieces nothing may change (CLAUDE.md, "Production"): opened, never written.
PROTECTED = re.compile(r"horror\s*show|mnemosyne\s*phrases", re.I)   # some are written without the space
OTHERS = 3                                         # newest other pieces opened before and after

started = time.time()
lock = threading.Lock()
times: list[tuple[str, float, str]] = []


def say(text: str) -> None:
    with lock:
        print(f"{time.time() - started:7.1f} s  {text}", flush=True)


class Failed(Exception):
    pass


def step(name: str, command: list[str], logs: Path, cwd: Path = ROOT, show=lambda line: False,
         env: dict | None = None) -> str:
    """Run one command as the step `name`, its output in `logs/name.log`; lines `show` picks are printed."""
    say(f"[{name}] started")
    began = time.time()
    log = logs / f"{name}.log"
    out = []
    with open(log, "w", encoding="utf-8", errors="replace") as file:
        process = subprocess.Popen(command, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   text=True, encoding="utf-8", errors="replace",
                                   env={**os.environ, **(env or {})})
        for line in process.stdout:
            file.write(line)
            out.append(line)
            if show(line):
                say(f"[{name}] {line.rstrip()[:180]}")
        code = process.wait()
    seconds = time.time() - began
    with lock:
        times.append((name, seconds, "ok" if code == 0 else f"exit {code}"))
    if code != 0:
        tail = "".join(out[-30:])
        say(f"[{name}] FAILED (exit {code}) after {seconds:.0f} s; the end of {log}:\n{tail}")
        raise Failed(name)
    say(f"[{name}] done in {seconds:.0f} s")
    return "".join(out)


def checked(name: str, seconds: float, ok: bool, detail: str) -> None:
    with lock:
        times.append((name, seconds, "ok" if ok else detail))
    if not ok:
        say(f"[{name}] FAILED: {detail}")
        raise Failed(name)
    say(f"[{name}] {detail}")


def fetch(path: str) -> str:
    with urllib.request.urlopen(LIVE + path, timeout=30) as reply:
        return reply.read().decode("utf-8", "replace")


def token() -> str:
    """A device token of the owner's account, for reading the library: $SHEEETS_RELEASE_TOKEN,
    else SHEEETS_DEVICE_TOKEN in ~/.secrets/sheeets.env.  Never printed."""
    if os.environ.get("SHEEETS_RELEASE_TOKEN"):
        return os.environ["SHEEETS_RELEASE_TOKEN"]
    path = Path.home() / ".secrets" / "sheeets.env"
    for line in path.read_text(encoding="utf-8-sig").splitlines() if path.is_file() else []:
        key, eq, value = line.strip().partition("=")
        if eq and key == "SHEEETS_DEVICE_TOKEN":
            return value.strip().strip("\"'")
    raise Failed(f"no SHEEETS_DEVICE_TOKEN in {path}: the deploy cannot check the library")


def read(path: str, key: str, timeout: float = 180) -> tuple[int, bytes]:
    """GET with the owner's token: (status, body).  Only ever GET."""
    request = urllib.request.Request(LIVE + path, headers={"Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as reply:
            return reply.status, reply.read()
    except urllib.error.HTTPError as error:
        return error.code, b""
    except (OSError, ValueError):
        return 0, b""


def library(key: str) -> dict[str, dict]:
    status, body = read("/api/pieces", key)
    if status != 200:
        raise Failed(f"the library did not open: HTTP {status}")
    return {p["id"]: p for p in json.loads(body)}


def sample(pieces: dict[str, dict]) -> list[dict]:
    """Every protected piece, and the newest few others that have a reading."""
    protected = [p for p in pieces.values() if PROTECTED.search(p["title"])]
    others = sorted((p for p in pieces.values() if not PROTECTED.search(p["title"]) and not p["measuring"]
                     and p["current_version_id"]), key=lambda p: p["created"], reverse=True)
    return protected + others[:OTHERS]


def open_piece(piece: dict, key: str) -> dict:
    """What opening a piece answers, as the app asks for it.  GETs only; a
    drawn page or a scan picture may be cached by the server, as when the
    owner opens it."""
    pid, vid = piece["id"], piece["current_version_id"]
    out = {"piece": read(f"/api/pieces/{pid}", key)[0]}
    status, body = read(f"/api/pieces/{pid}/annotations", key)
    out["markings"] = status
    if status == 200:
        state = json.loads(body)
        out["marks"], out["cursor"] = len(state.get("added", [])), state.get("cursor", 0)
    if piece.get("uploads"):
        out["scan"] = read(f"/api/pieces/{pid}/scan/1.png?width=1200", key)[0]
    if vid:
        out["version"] = read(f"/api/versions/{vid}", key)[0]
        if not PROTECTED.search(piece["title"]):
            out["score"] = read(f"/api/versions/{vid}/score/1.svg", key)[0]
    return out


def compare(before_pieces: dict, before: dict, after_pieces: dict, after: dict) -> list[str]:
    """What the deploy broke: a piece gone, a check that answered 200 and no
    longer does, markings fewer with nothing done to them since."""
    faults = [f"piece {pid} ({p['title'][:40]}) is gone" for pid, p in before_pieces.items()
              if pid not in after_pieces]
    for pid, was in before.items():
        now, title = after.get(pid, {}), before_pieces[pid]["title"][:40]
        faults += [f"{title}: {name} answered {was[name]} before and {now.get(name)} after"
                   for name in was if name not in ("marks", "cursor") and was[name] == 200
                   and now.get(name) != 200]
        if "marks" in was and now.get("cursor") == was["cursor"] and now.get("marks") != was["marks"]:
            faults.append(f"{title}: {was['marks']} markings before, {now.get('marks')} after")
    return faults


def opened(pieces: list[dict], results: dict) -> str:
    good = sum(all(v == 200 for k, v in results[p["id"]].items() if k not in ("marks", "cursor"))
               for p in pieces)
    marks = sum(results[p["id"]].get("marks", 0) for p in pieces)
    protected = sum(bool(PROTECTED.search(p["title"])) for p in pieces)
    return (f"{good} of {len(pieces)} pieces open whole ({protected} protected), "
            f"{marks} markings on them")


def payload(output: str) -> dict:
    """The SNAPSHOT line snapshot.py prints last."""
    lines = [line for line in output.splitlines() if line.startswith("SNAPSHOT ")]
    if not lines:
        return {"ok": False, "error": "no verdict; the end of its output: " + output[-600:]}
    return json.loads(lines[-1][len("SNAPSHOT "):])


def assets(index: str) -> set[str]:
    return set(re.findall(r"assets/[\w.-]+", index))


def homelab(*args: str) -> list[str]:
    if not HOMELAB.is_file():
        raise Failed(f"the homelab skill's script is not at {HOMELAB}")
    return [sys.executable, str(HOMELAB), *args]


def aim(target: dict) -> None:
    """Point every step at another stack (a throwaway copy on a port of its own)."""
    global LIVE, STACK, LIVE_TAG, LIVE_HOST, API, VOLUME, PREVIOUS
    LIVE, STACK, LIVE_TAG, LIVE_HOST = target["url"].rstrip("/"), int(target["stack"]), target["tag"], int(target["host"])
    API, VOLUME = target["api"], target["volume"]
    PREVIOUS = LIVE_TAG.rpartition(":")[0] + ":previous"


def tidy(host: int, **what) -> None:
    """Take away what this release left behind on a host.  It comes after the
    checks and never fails a release that passed them: it warns."""
    began = time.time()
    try:
        left = remote.tidy(host, say=lambda text: say(f"[tidy] {text}"), **what)
        result = "ok" if not left else (f"WARNING: {len(left)} unnamed Sheeets image(s) left on environment "
                                        f"{host}: python docker/remote.py tidy {host}")
    except Exception as error:  # noqa: BLE001 -- the release is live and checked
        result = f"WARNING: not tidied ({type(error).__name__}: {str(error)[:120]}): python docker/remote.py tidy {host}"
    if result != "ok":
        say(f"[tidy] {result}")
    with lock:
        times.append((f"tidy {host}", time.time() - began, result))


def spares(host: int, *containers: str) -> list[str]:
    """The empty unnamed volumes the containers about to be made anew leave behind."""
    try:
        return [name for container in containers for name in remote.spare_volumes(host, container)]
    except Exception as error:  # noqa: BLE001 -- no reason not to deploy
        say(f"[tidy] the containers' unnamed volumes were not looked at ({error})")
        return []


def server_half(args, logs: Path, deploy: bool) -> dict:
    py = sys.executable
    if args.no_build:
        say(f"[image] not built: {args.tag} as it is (a --target test)")
        return finish(args, logs, deploy)
    step("image", [py, "docker/remote.py", "build", str(args.host), args.tag, "--keep", *args.build_arg], logs,
         show=lambda line: re.match(r"context |built in|\d+ steps taken|ERROR", line) is not None)
    out = step("smoke", [py, "docker/remote.py", "run", str(args.host), args.tag, "--", "sheeets-smoke"], logs,
               show=lambda line: re.search(r"^(== |MISSING|FAILED|unit tests:|smoke:|\(\d+ processes)|\d+ passed", line)
               is not None)
    # Both: the exit code and the line that is printed only after smoke_check.py read the report.
    if PASSED not in out or "all passed, none skipped" not in out:
        checked("smoke verdict", 0, False, "the smoke test exited 0 but did not say every test ran and passed")
    return finish(args, logs, deploy)


def finish(args, logs: Path, deploy: bool) -> dict:
    if not deploy:
        say("[deploy] skipped: this tag or host is not what the live stack runs, or --no-deploy")
        tidy(args.host, names=[] if args.keep or args.tag in STANDING else [args.tag])
        return {}
    version = re.search(r'__version__ = "([^"]+)"', (ROOT / "src/sheeets/__init__.py").read_text()).group(1)
    idle()
    held = before_deploy(args.tag, version)
    idle()
    unnamed = spares(LIVE_HOST, API, API.replace("-api-", "-worker-"))
    step("deploy", homelab("stack-up", str(STACK)), logs, show=lambda line: True)
    began = time.time()
    want = assets((ROOT / "src/sheeets/server/web/index.html").read_text(encoding="utf-8"))
    seen, live = set(), {}
    for _ in range(36):                          # three minutes for the new container to answer
        try:
            live, seen = json.loads(fetch("/api/health")), assets(fetch("/"))
            if seen == want and live.get("version") == version:
                break
        except (OSError, ValueError):
            pass
        time.sleep(5)
    checked("live", time.time() - began, seen == want and live.get("version") == version,
            f"{LIVE} serves version {live.get('version')} and this build's {len(want)} assets"
            if seen == want and live.get("version") == version else
            f"{LIVE} serves version {live.get('version')} (want {version}) and "
            f"{len(seen & want)} of this build's {len(want)} assets")
    after_deploy(held)
    tidy(LIVE_HOST, names=[PREVIOUS.replace(":previous", ":rolled-back")], volumes=unnamed)
    return held


def idle(name: str = "idle") -> None:
    began = time.time()
    health = json.loads(fetch("/api/health"))
    checked(name, time.time() - began, health.get("running", 1) == 0,
            f"the server is reading {health.get('running')} piece(s); deploy later" if health.get("running")
            else "the server is reading nothing")


def look() -> dict:
    """The library, and a sample of pieces opened: what after_deploy compares with."""
    key = token()
    began = time.time()
    pieces = library(key)
    chosen = sample(pieces)
    results = {p["id"]: open_piece(p, key) for p in chosen}
    if not any(PROTECTED.search(p["title"]) for p in chosen):
        say("[before] WARNING: no protected piece found by title; the check opens only others")
    checked("before", time.time() - began, bool(pieces),
            f"{len(pieces)} pieces in the library; {opened(chosen, results)}")
    return {"key": key, "pieces": pieces, "chosen": chosen, "results": results}


def snapshot_live(label: str) -> str:
    """A consistent copy of the live database, made inside the running server
    by its own Python (snapshot.py's source, so an older image can run it).
    No snapshot, no deploy."""
    began = time.time()
    code, out = remote.exec_in(LIVE_HOST, API, [PYTHON, "-c", SNAPSHOT.read_text(encoding="utf-8"), "take",
                                                "--data", "/data", "--kind", "release", "--label", label])
    made = payload(out)
    checked("snapshot", time.time() - began, code == 0 and made.get("ok") and made.get("integrity") == "ok",
            f"{Path(made['path']).name}, {made['bytes'] / 2**20:.1f} MB, whole, "
            f"{made['rows'].get('pieces')} pieces" if made.get("ok") else
            f"no snapshot, so no deploy: {made.get('error')}")
    return made["path"]


def rehearse(new_image: str, snapshot: str) -> dict:
    """The new image's server started on a copy of the snapshot, in a
    throwaway container with the live data mounted read-only."""
    began = time.time()
    inside = "/live/snapshots/" + Path(snapshot).name
    code, out = remote.run(LIVE_HOST, new_image, [PYTHON, "-m", "sheeets.server.snapshot", "rehearse", inside,
                                                  "--blobs", "/live/blobs"],
                           binds=[f"{VOLUME}:/live:ro"], quiet=True)
    trial = payload(out)
    added = trial.get("added_tables", []) + trial.get("added_columns", [])
    checked("rehearsal", time.time() - began, code == 0 and bool(trial.get("ok")),
            (f"the new server started on the snapshot in {trial['seconds']} s; "
             + (f"it adds {', '.join(added)}" if added else "the schema is unchanged")
             + (f"; rows changed {trial['changed_rows']}" if trial.get("changed_rows") else ""))
            if trial.get("ok") else
            f"the new server would lose data: {'; '.join(trial.get('problems') or [str(trial.get('error'))])}")
    return trial


def before_deploy(new_image: str, version: str) -> dict:
    """Everything that has to be true before the stack is touched."""
    held = look()
    # The running images, kept for --rollback.  A second run for the same
    # version leaves the tag alone: it would otherwise point at itself.
    began = time.time()
    running = json.loads(fetch("/api/health")).get("version")
    moved = running != version
    if moved:
        remote.tag(LIVE_HOST, remote.image_of(LIVE_HOST, API), PREVIOUS)
    checked("previous", time.time() - began, True,
            f"{PREVIOUS} is the running {running}" if moved else
            f"the server already runs {version}; {PREVIOUS} left as it was")
    snapshot = snapshot_live(f"{running}-to-{version}")
    rehearse(new_image, snapshot)
    return {**held, "moved": moved, "snapshot": snapshot, "running": running}


def rollback(args, logs: Path) -> None:
    """Put back the images the last release replaced; the database is left as it is.

    The release's rehearsal said whether that release changed the schema; the
    schema only ever grows (tests/test_snapshot.py), so the older server runs
    on the newer database.  Restoring a snapshot instead loses everything the
    owner did since it was taken, and is done by hand (CLAUDE.md, "Production")."""
    for host, image in [(LIVE_HOST, PREVIOUS)] + ([] if args.no_gpu else [(GPU_HOST, GPU_PREVIOUS)]):
        if not remote.image_exists(host, image):
            raise Failed(f"there is no {image} on environment {host} to roll back to")
    idle()
    held = look()
    running = json.loads(fetch("/api/health")).get("version")
    held["snapshot"] = snapshot_live(f"{running}-before-rollback")
    remote.tag(LIVE_HOST, remote.image_of(LIVE_HOST, API), PREVIOUS.replace(":previous", ":rolled-back"))
    remote.tag(LIVE_HOST, PREVIOUS, LIVE_TAG)
    say(f"[rollback] {LIVE_TAG} is {PREVIOUS} again; the image it replaces is kept as "
        f"{PREVIOUS.replace(':previous', ':rolled-back')}")
    idle()
    step("deploy", homelab("stack-up", str(STACK)), logs, show=lambda line: True)
    began, now = time.time(), running
    for _ in range(36):
        try:
            now = json.loads(fetch("/api/health")).get("version")
            if now != running:
                break
        except (OSError, ValueError):
            pass
        time.sleep(5)
    checked("live", time.time() - began, now != running, f"{LIVE} serves version {now} (was {running})")
    after_deploy(held)
    if not args.no_gpu:
        remote.tag(GPU_HOST, remote.image_of(GPU_HOST, GPU_WORKER), GPU_PREVIOUS.replace(":gpu-previous", ":gpu-rolled-back"))
        remote.tag(GPU_HOST, GPU_PREVIOUS, GPU_TAG)
        step("gpu deploy", homelab("stack-up", str(GPU_STACK)), logs, show=lambda line: True)
        gpu_card()


def after_deploy(held: dict) -> None:
    began = time.time()
    pieces = library(held["key"])
    results = {p["id"]: open_piece(p, held["key"]) for p in held["chosen"] if p["id"] in pieces}
    faults = compare(held["pieces"], held["results"], pieces, results)
    checked("after", time.time() - began, not faults,
            f"{len(pieces)} pieces in the library; {opened([p for p in held['chosen'] if p['id'] in pieces], results)}"
            if not faults else
            f"{len(faults)} fault(s) after the deploy: {'; '.join(faults[:6])}. "
            f"Roll back with: python tools/release.py --rollback  (snapshot {held['snapshot']})")


def gpu_half(logs: Path, moved: bool) -> None:
    py = sys.executable
    build = [py, "docker/remote.py", "build", str(GPU_HOST), GPU_TAG, "--keep", *GPU_ARGS]
    show = lambda line: re.match(r"context |built in|\d+ steps taken|ERROR", line) is not None
    try:
        step("gpu image", build, logs, show=show)
    except Failed:
        # Portainer's build stream can drop (WinError 10054); built again from the cache in about a minute.
        step("gpu image again", build, logs, show=show)
    out = step("gpu smoke", [py, "docker/remote.py", "run", str(GPU_HOST), GPU_TAG, "--gpu", "--", "sheeets-smoke"], logs,
               show=lambda line: re.search(r"^(MISSING|FAILED|unit tests:|smoke:)|\d+ passed", line) is not None)
    if PASSED not in out or "all passed, none skipped" not in out:
        checked("gpu smoke verdict", 0, False, "the GPU smoke test exited 0 but did not say every test ran and passed")
    health = json.loads(fetch("/api/health"))
    checked("gpu idle", 0, health.get("running", 1) == 0,
            f"the server is reading {health.get('running')} piece(s); update the GPU worker later" if health.get("running")
            else "the server is reading nothing")
    if moved:
        remote.tag(GPU_HOST, remote.image_of(GPU_HOST, GPU_WORKER), GPU_PREVIOUS)
        say(f"[gpu previous] {GPU_PREVIOUS} is the worker's image before this release")
    unnamed = spares(GPU_HOST, GPU_WORKER)
    step("gpu deploy", homelab("stack-up", str(GPU_STACK)), logs, show=lambda line: True)
    gpu_card()
    tidy(GPU_HOST, names=[GPU_PREVIOUS.replace(":gpu-previous", ":gpu-rolled-back")], volumes=unnamed)


def gpu_card() -> None:
    """The worker has its card, and will still have it after the host's next
    systemd reload: that needs the card's files named in the stack's own file,
    which Portainer keeps and a release does not change."""
    began, said, named = time.time(), "", False
    while time.time() - began < 90:
        made = remote.container(GPU_HOST, GPU_WORKER)
        named = any(d["PathOnHost"] == "/dev/nvidia0" for d in made.get("HostConfig", {}).get("Devices") or [])
        run = subprocess.run(homelab("exec", "fridge", GPU_WORKER, "nvidia-smi", "-L"),
                             capture_output=True, text=True, encoding="utf-8", errors="replace")
        said = (run.stdout or run.stderr).strip()
        if named and said.startswith("GPU 0:"):
            break
        time.sleep(5)
    checked("gpu card", time.time() - began, named and said.startswith("GPU 0:"),
            "the worker has its card, by name" if named and said.startswith("GPU 0:")
            else f"the worker is up without its card ({said[:120]})" if named
            else f"stack {GPU_STACK}'s file does not name the card's files: put in the devices of docker/compose.gpu.yaml")


def apk_half(args, logs: Path) -> Path:
    bash = r"C:\Program Files\Git\bin\bash.exe" if Path(r"C:\Program Files\Git\bin\bash.exe").is_file() else "bash"
    out = logs / "apk"
    step("apk", [bash, BETA.as_posix(), ROOT.as_posix(), args.beta, out.as_posix()], logs,
         show=lambda line: line.startswith("built "))
    made = out / f"sheeets-{args.beta}.apk"
    if not made.is_file():
        raise Failed(f"beta.sh did not write {made}")
    return made


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tag", default=LIVE_TAG, help="the image tag to build (default sheeets:latest)")
    parser.add_argument("--host", type=int, default=LIVE_HOST, help="Portainer environment: 2 pancake, 6 fridge")
    parser.add_argument("--build-arg", action="append", default=[], help="ARG=VALUE for the Dockerfile")
    parser.add_argument("--beta", help="also build, upload and offer this beta APK, e.g. 0.6.3-beta.2")
    parser.add_argument("--no-deploy", action="store_true", help="build and test the image, change nothing live")
    parser.add_argument("--no-web", action="store_true", help="use the web interface as last built")
    parser.add_argument("--no-gpu", action="store_true", help="leave the GPU worker on fridge as it is")
    parser.add_argument("--keep", action="store_true", help="leave a test image (--tag) on the server once it has passed")
    parser.add_argument("--rollback", action="store_true",
                        help="put back the images the last release replaced (sheeets:previous, sheeets:gpu-previous)")
    parser.add_argument("--target", metavar="FILE.json",
                        help="deploy to a throwaway copy of the stack instead, to test this script: "
                             '{"url", "host", "stack", "tag", "api", "volume"}; no GPU worker')
    parser.add_argument("--no-build", action="store_true",
                        help="with --target only: deploy the image --tag already names, without building it")
    args = parser.parse_args(argv)
    if args.target:
        aim(json.loads(Path(args.target).read_text(encoding="utf-8")))
        args.no_gpu = True
        if args.tag == "sheeets:latest":
            args.tag, args.host = LIVE_TAG, LIVE_HOST
    elif args.no_build:
        parser.error("--no-build skips the smoke test, so it is only for a --target copy")
    deploy = not args.no_deploy and args.tag == LIVE_TAG and args.host == LIVE_HOST
    if args.beta and (not deploy or args.target):
        parser.error("--beta uploads to the owner's server, so it needs the deploy (sheeets:latest on 2)")
    logs = Path(tempfile.mkdtemp(prefix="sheeets-release-"))
    if args.rollback:
        say(f"logs in {logs}; rolls stack {STACK} back to {PREVIOUS}"
            f"{'' if args.no_gpu else f' and stack {GPU_STACK} to {GPU_PREVIOUS}'}")
        try:
            rollback(args, logs)
        except Failed as error:
            say(f"rollback FAILED: {error}")
            return 1
        return 0
    say(f"logs in {logs}; {'deploys stack ' + str(STACK) if deploy else 'deploys nothing'}"
        f"{', beta ' + args.beta if args.beta else ''}")
    failed: list[str] = []
    try:
        if not args.no_web:
            npm = shutil.which("npm") or "npm"
            step("web", [npm, "run", "build"], logs, cwd=ROOT / "app")
        apk: dict[str, Path] = {}

        def apk_thread():
            try:
                apk["file"] = apk_half(args, logs)
            except Failed as error:
                failed.append(str(error))

        side = threading.Thread(target=apk_thread) if args.beta else None
        if side:
            side.start()
        try:
            held = server_half(args, logs, deploy)
            if deploy and not args.no_gpu:
                gpu_half(logs, held.get("moved", False))
        finally:
            if side:
                side.join()
        if failed:
            raise Failed(failed[0])
        if args.beta:
            step("upload", homelab("cp", "pancake", "sheeets-api-1", str(apk["file"]), "/data/downloads"), logs,
                 show=lambda line: line.startswith("copied"))
            listed = step("betas", homelab("exec", "pancake", "sheeets-api-1", "ls", "/data/downloads"), logs)
            new = apk["file"].name
            old = [n for n in listed.split() if re.fullmatch(r"sheeets-[\w.]+-beta\.\d+\.apk", n) and n != new]
            for name in old:
                step(f"remove {name}", homelab("exec", "pancake", "sheeets-api-1", "rm", f"/data/downloads/{name}"), logs)
            if not old:
                say("[betas] no older beta to remove")
            say(f"[betas] {LIVE}/downloads/{new}")
    except Failed as error:
        failed.append(str(error))
    finally:
        warnings = sum(result.startswith("WARNING") for _, _, result in times)
        warned = f", with {warnings} warning(s) above" if warnings else ""
        print("\nstep                       time    result")
        for name, seconds, result in times:
            print(f"{name[:26]:26} {seconds:6.0f} s  {result}")
        print(f"{'whole':26} {time.time() - started:6.0f} s  {'FAILED: ' + failed[0] if failed else 'ok' + warned}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
