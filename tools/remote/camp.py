"""Sheeets' reading campaign on the owner's servers, driven from the PC.

The PC does no reading, building or testing: everything heavy runs in a
container `sheeets-camp` on lin-fridge-01 (GPU, Copisteria on CUDA, float32)
or lin-pancake-01 (32 threads, Copisteria on the processor), each with its own
volume `sheeets-camp` at /camp.  Neither touches the live stacks (60
`sheeets`, 61 `sheeets-gpu`), their volumes or their job queue.  How to use
it, and the measured figures: D:\\sheeets-work\\remote\\README.md.

    python tools/remote/camp.py setup [--host fridge|pancake|both]
    python tools/remote/camp.py push [--worktree DIR]                  -> prints the snapshot's name
    python tools/remote/camp.py test SNAP [--host pancake] [-n 24] [--wait] [-- pytest args]
    python tools/remote/camp.py read SNAP TAG [--groups finding] [--only ids] [--parallel N] [--score] [--wait]
    python tools/remote/camp.py score TAG [--groups ...] [--wait]
    python tools/remote/camp.py compare TAG_BEFORE TAG_AFTER [--groups ...] [--list 10]
    python tools/remote/camp.py status [TAG] | jobs | log JOB [--tail N] | wait JOB
    python tools/remote/camp.py pause TAG | kill TAG | rm TAG
    python tools/remote/camp.py fetch PATH_ON_SERVER LOCAL_DIR
    python tools/remote/camp.py sh -- COMMAND...
    python tools/remote/camp.py teardown [--host ...] [--volume]   the round is over: container and image go
    python tools/remote/camp.py npm [--worktree DIR] [--test] [--wait]   (web app built on fridge, fetched back)

Every command takes `--host` (default fridge; `test` defaults to pancake).
Run with the sheeets venv's Python (it has httpx).  PORTAINER_* come from
~/.secrets/homelab.env and are never printed.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from docker_api import Docker, tar_of, untar  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import leftovers  # noqa: E402

HERE = Path(__file__).resolve().parent
NAME = "sheeets-camp"
VOLUME = "sheeets-camp"
IMAGE = {"fridge": ("sheeets:gpu", "sheeets-camp:gpu"), "pancake": ("sheeets:latest", "sheeets-camp:cpu")}
# What the container may take.  Fridge's card and memory are shared with
# Plex, Immich, InvokeAI and Viseron, and with the live GPU worker; pancake
# runs about sixty containers and the live API and worker.
LIMITS = {"fridge": {"Memory": 20 * 2**30, # 4 threads for all of Sheeets there (2027-01-01): `CAMP_CPUS` of them here
                     "NanoCpus": int(os.environ.get("CAMP_CPUS", "4")) * 10**9},
          # Half of pancake's threads, and the runs in memory: its disk is what every app there waits
          # for (2027-01-01).  A run made there is gone with the container: fetch it first.
          "pancake": {"Memory": 120 * 2**30, "NanoCpus": int(os.environ.get("CAMP_CPUS", "16")) * 10**9,
                      "Tmpfs": {"/camp/runs": "size=60g,exec", "/camp/tmp": "size=10g,exec", "/tmp": "size=10g,exec"}}}
SNAP_PATHS = ["src", "tools", "tests", "pyproject.toml", "README.md", "LICENSE", "docker", "app/src"]
SERVER_PY = "/opt/sheeets/bin/python"

COPISTERIA_LOGGED = """#!/bin/sh
# Copisteria, with each call written down: a run whose engine readings all
# came from the cache made none, and one that made some says on what device.
echo "$(date +%s) ${COPISTERIA_DEVICE:-cpu} $*" >> "${CAMP_CALLS:-/camp/logs/copisteria-calls.log}"
unset OMP_THREAD_LIMIT     # set to 1 for tesseract's sake, not for torch
# on a processor, four threads a page: twelve pieces at once on pancake's 28
[ "${COPISTERIA_DEVICE:-cpu}" = cuda ] || export OMP_NUM_THREADS="${CAMP_TORCH_THREADS:-4}"
exec copisteria "$@"
"""


def say(msg: str) -> None:
    print(msg, flush=True)


# Where each group of pieces is read.  Their engine readings are in the
# cache (read on the PC's RTX 3080), except the server set's, which g0 made
# (mostly on pancake's processors; 12 scans on fridge's card, copied over).
# Pancake's twelve pieces at a time beat fridge's five cores, card or not:
# a scan's time is Audiveris, on the processor either way.  Raster-scan stays
# on fridge for its 8.5 GB of work and fridge's disk.  A tag's runs, scores and meta
# live on the host that read the group; compare runs there.
HOME = {"drawn": "pancake", "scans": "pancake", "rclean": "pancake", "owner": "pancake", "rscan": "fridge",
        "server": "pancake", "server-scans": "pancake"}
PARALLEL = {"fridge": 4, "pancake": 12}


def split_by_host(groups: str, forced: str = "") -> dict[str, list[str]]:
    from camp_server import groups_of
    out: dict[str, list[str]] = {}
    for g in groups_of(groups):
        out.setdefault(forced or HOME[g], []).append(g)
    return out


# ------------------------------------------------------------------ setup

def caller(d: Docker):
    """This host's Docker as `leftovers.py` asks it."""
    return lambda method, path, params=None: d.http.request(method, d.prefix + path, params=params)


def busy(d: Docker) -> str:
    """What runs in the campaign's container now; empty where nothing does."""
    code, out = d.exec(NAME, ["sh", "-c", "ps -eo args | grep '[c]amp_server.py' | head -3"])
    return out.strip() if code == 0 else f"could not be asked ({out.strip()[:100]})"


def teardown(host: str, volume: bool = False) -> None:
    """The round is over: the container, its unnamed volumes and the image name
    it was made from go.  The campaign's own volume (sets, readings, scores)
    goes only with `--volume`: nothing can bring a reading back."""
    with Docker(host) as d:
        have = d.container(NAME)
        if have and have["State"]["Running"]:
            running = busy(d)
            if running:
                raise SystemExit(f"{host}: {NAME} is at work, nothing was taken away: {running}")
        if have:
            d.call("DELETE", f"/containers/{NAME}", params={"force": 1, "v": 1})   # v: the unnamed volumes only
            say(f"{host}: container {NAME} is gone")
        mine = IMAGE[host][1]
        was = d.http.get(d.prefix + f"/images/{mine}/json")
        leftovers.sweep(caller(d), lambda text: say(f"{host}: {text}"), names=[mine],
                        only=[was.json()["Id"]] if was.status_code == 200 else [])
        if volume:
            d.call("DELETE", f"/volumes/{VOLUME}")
            say(f"{host}: volume {VOLUME} is gone")
        else:
            say(f"{host}: volume {VOLUME} is kept (--volume takes it away)")


def setup(host: str, renew: bool = False) -> None:
    with Docker(host) as d:
        source, mine = IMAGE[host]
        have = d.container(NAME)
        was = d.http.get(d.prefix + f"/images/{mine}/json")
        if have and renew:
            # the volume stays; `v` takes the two unnamed ones the image declares
            d.call("DELETE", f"/containers/{NAME}", params={"force": 1, "v": 1})
            have = None
        if have and not have["State"]["Running"]:
            d.call("POST", f"/containers/{NAME}/start")
            say(f"{host}: container {NAME} started again")
        if not have:
            if renew or d.http.get(d.prefix + f"/images/{mine}/json").status_code == 404:
                repo, tag = mine.split(":")
                d.call("POST", f"/images/{source}/tag", params={"repo": repo, "tag": tag})
                say(f"{host}: tagged {source} as {mine}")
            image_id = d.call("GET", f"/images/{mine}/json").json()["Id"]
            d.call("POST", "/volumes/create", json={"Name": VOLUME, "Labels": {"purpose": "sheeets campaign"}})
            env = {"TZ": "Europe/Oslo", "CAMP_HOST": host, "CAMP_IMAGE": image_id[7:19], "PYTHONUTF8": "1"}
            hc: dict = {"Binds": [f"{VOLUME}:/camp"], "RestartPolicy": {"Name": "unless-stopped"},
                        **LIMITS[host]}
            if host == "fridge":
                env.update(COPISTERIA_DEVICE="cuda", COPISTERIA_PRECISION="float32")
                hc["DeviceRequests"] = [{"Driver": "nvidia", "Count": -1, "Capabilities": [["gpu"]]}]
                # Named as well: without them the container loses the card each time the
                # host's systemd reloads, and Copisteria goes on without a word on the processor.
                hc["Devices"] = [{"PathOnHost": p, "PathInContainer": p, "CgroupPermissions": "rwm"} for p in
                                 ("/dev/nvidiactl", "/dev/nvidia0", "/dev/nvidia-uvm", "/dev/nvidia-uvm-tools")]
            d.call("POST", "/containers/create", params={"name": NAME}, json={
                "Image": mine, "Entrypoint": ["sleep"], "Cmd": ["infinity"], "User": "root",
                "Healthcheck": {"Test": ["NONE"]},
                "Env": [f"{k}={v}" for k, v in env.items()], "HostConfig": hc,
                "Labels": {"com.centurylinklabs.watchtower.enable": "false", "purpose": "sheeets campaign"}})
            d.call("POST", f"/containers/{NAME}/start")
            say(f"{host}: container {NAME} made from {mine} ({image_id[7:19]})")
            if was.status_code == 200 and was.json()["Id"] != image_id:
                leftovers.sweep(caller(d), lambda text: say(f"{host}: {text}"), only=[was.json()["Id"]])
        d.exec(NAME, ["mkdir", "-p", "/camp/bin", "/camp/sets", "/camp/snap", "/camp/runs", "/camp/jobs",
                      "/camp/tmp", "/camp/logs", "/camp/build"])
        put_tools(d)
        code, out = d.exec(NAME, ["sh", "-c", f"{SERVER_PY} /camp/bin/camp_server.py status; "
                                  "/opt/copisteria/.venv/bin/python -c 'import torch; print(\"cuda\", "
                                  "torch.cuda.is_available())'"])
        say(out.strip())


def put_tools(d: Docker) -> None:
    d.put(NAME, "/camp/bin", tar_of({"camp_server.py": HERE / "camp_server.py",
                                     "copisteria-logged": COPISTERIA_LOGGED.encode()}))
    d.exec(NAME, ["chmod", "755", "/camp/bin/copisteria-logged"])
    # How Copisteria is started, as this branch has it: an image made before it finds one staff
    # twice and loses bars.
    root = HERE.parent.parent
    d.put(NAME, "/opt", tar_of({p.name: p.read_bytes().replace(b"\r\n", b"\n") for p in (
        root / "docker/copisteria-safe.py", *(root / "src/sheeets/recognize" / name
                                              for name in ("one_staff.py", "bar_ends.py")))}))


# ------------------------------------------------------------------ push

def files_of(worktree: Path, paths: list[str]) -> list[str]:
    """The tracked and the untracked-not-ignored files under `paths`, as they
    are in the working tree now."""
    out = subprocess.run(["git", "-C", str(worktree), "ls-files", "-co", "--exclude-standard", "--", *paths],
                         capture_output=True, text=True, check=True).stdout.splitlines()
    return sorted(f for f in out if (worktree / f).is_file() and "__pycache__" not in f)


def snapshot(worktree: Path, paths: list[str]) -> tuple[str, bytes]:
    sha = subprocess.run(["git", "-C", str(worktree), "rev-parse", "--short=7", "HEAD"],
                         capture_output=True, text=True, check=True).stdout.strip()
    dirty = subprocess.run(["git", "-C", str(worktree), "status", "--porcelain", "--", *paths],
                           capture_output=True, text=True, check=True).stdout.strip()
    files = files_of(worktree, paths)
    held, h = io.BytesIO(), hashlib.sha1()
    with tarfile.open(fileobj=held, mode="w") as tar:
        for f in files:
            data = (worktree / f).read_bytes()
            h.update(f.encode() + b"\0" + data)
            info = tarfile.TarInfo(f)
            info.size, info.mode = len(data), 0o644
            tar.addfile(info, io.BytesIO(data))
    name = sha if not dirty else f"{sha}-w{h.hexdigest()[:6]}"
    return name, held.getvalue()


def push(worktree: Path, hosts: list[str]) -> str:
    name, data = snapshot(worktree, SNAP_PATHS)
    raw = data                   # uncompressed: the PC is not to compute
    for host in hosts:
        with Docker(host) as d:
            code, _ = d.exec(NAME, ["test", "-e", f"/camp/snap/{name}/tools/backup_set.py"])
            if code == 0:
                say(f"{host}: snapshot {name} is there already")
            else:
                d.exec(NAME, ["mkdir", "-p", f"/camp/snap/{name}.part"])
                d.put(NAME, f"/camp/snap/{name}.part", raw)
                d.exec(NAME, ["mv", f"/camp/snap/{name}.part", f"/camp/snap/{name}"])
                say(f"{host}: snapshot {name} pushed ({len(data) / 1e6:.1f} MB)")
            put_tools(d)
    print(name)
    return name


def upload_set(local: Path, name: str, host: str, ids: list[str] | None = None) -> None:
    """A measuring set from D: to /camp/sets/<name>: manifest.json, names.json,
    pdf/ and work/ (the cached engine readings), piece by piece so that a cut
    connection costs one piece.  Pieces already there are skipped.  A plain
    folder (no manifest, e.g. a frozen scorer) goes whole."""
    with Docker(host, timeout=None) as d:
        dest = f"/camp/sets/{name}" if (local / "manifest.json").exists() else f"/camp/snap/{name}"
        d.exec(NAME, ["mkdir", "-p", f"{dest}/pdf", f"{dest}/work"])
        if not (local / "manifest.json").exists():
            d.put(NAME, dest, tar_dir(local, local))
            say(f"{host}: {local} -> {dest}")
            return
        top = {f: local / f for f in ("manifest.json", "names.json") if (local / f).exists()}
        d.put(NAME, dest, tar_of(top))
        pieces = [p["id"] for p in json.loads((local / "manifest.json").read_text(encoding="utf-8"))["pieces"]]
        there = set(d.exec(NAME, ["sh", "-c", f"cd {dest} && cat .uploaded 2>/dev/null"])[1].split())
        sent = 0
        for pid in pieces:
            if pid in there or (ids and pid not in ids):
                continue
            pdf = local / "pdf" / f"{pid}.pdf"
            if pdf.exists():
                d.put(NAME, f"{dest}/pdf", tar_of({pdf.name: pdf}))
            work = local / "work" / pid
            if work.exists():
                d.exec(NAME, ["rm", "-rf", f"{dest}/work/{pid}"])
                for batch in batches(work):        # a 4 GB piece in one request never arrived
                    data = tar_files(batch, local / "work")
                    for attempt in range(4):        # Portainer drops a long upload now and then (WinError 10053)
                        try:
                            d.put(NAME, f"{dest}/work", data)
                            break
                        except Exception as exc:  # noqa: BLE001
                            say(f"{pid}: {exc!r}, again")
                            time.sleep(20)
                    else:
                        raise SystemExit(f"{pid} would not upload")
                    sent += len(data)
            d.exec(NAME, ["sh", "-c", f"echo {pid} >> {dest}/.uploaded"])
        say(f"{host}: set {name} uploaded ({sent / 1e9:.2f} GB of work this time)")


def batches(folder: Path, most: int = 200 * 2**20) -> list[list[Path]]:
    out: list[list[Path]] = [[]]
    size = 0
    for path in sorted(p for p in folder.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        if out[-1] and size + path.stat().st_size > most:
            out.append([])
            size = 0
        out[-1].append(path)
        size += path.stat().st_size
    return out


def tar_files(files: list[Path], base: Path) -> bytes:
    held = io.BytesIO()
    with tarfile.open(fileobj=held, mode="w") as tar:
        for path in files:
            tar.add(path, arcname=path.relative_to(base).as_posix())
    return held.getvalue()


def tar_dir(folder: Path, base: Path) -> bytes:
    held = io.BytesIO()
    with tarfile.open(fileobj=held, mode="w") as tar:
        for path in sorted(folder.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                tar.add(path, arcname=path.relative_to(base).as_posix())
    return held.getvalue()


# ------------------------------------------------------------------ jobs

def start(host: str, label: str, argv: list[str]) -> str:
    """camp_server.py with `argv`, detached; its output in /camp/jobs/<job>.log."""
    job = time.strftime("%m%d-%H%M%S-") + label
    inner = " ".join(shq(a) for a in [SERVER_PY, "/camp/bin/camp_server.py", *argv])
    script = f"{inner} > /camp/jobs/{job}.log 2>&1; echo $? > /camp/jobs/{job}.exit"
    with Docker(host) as d:
        d.exec(NAME, ["sh", "-c", script], detach=True)
    say(f"started job {job} on {host}: camp.py log {job} --host {host}  /  camp.py wait {job} --host {host}")
    return job


def shq(a: str) -> str:
    return "'" + a.replace("'", "'\\''") + "'"


def tail(host: str, job: str, lines: int) -> str:
    with Docker(host) as d:
        return d.exec(NAME, ["sh", "-c", f"tail -n {lines} /camp/jobs/{job}.log; "
                                         f"cat /camp/jobs/{job}.exit 2>/dev/null | sed 's/^/EXIT /'"])[1]


def wait(host: str, job: str, every: int = 30) -> int:
    seen = 0
    while True:
        with Docker(host) as d:
            out = d.exec(NAME, ["sh", "-c", f"tail -n +{seen + 1} /camp/jobs/{job}.log; "
                                            f"echo; echo ===EXIT $(cat /camp/jobs/{job}.exit 2>/dev/null)"])[1]
        body, _, end = out.rpartition("===EXIT")
        body = body.rstrip("\n")
        if body:
            print(body, flush=True)
            seen += body.count("\n") + 1
        code = end.strip()
        if code:
            return int(code)
        time.sleep(every)


# ------------------------------------------------------------------ move

def move(tag: str, group: str, source: str, target: str, adopt: bool) -> None:
    """The pieces of a group a run finished on one host, copied into the same
    run on the other (read/<id> and work/<id>), so that the group is scored
    and compared in one place; with `adopt`, their work goes into the target's
    pristine set too (the fresh engine readings become its cache)."""
    from camp_server import GROUPS
    set_name = GROUPS[group][0]
    run = f"/camp/runs/{tag}/{set_name}"
    with Docker(source, timeout=None) as src, Docker(target, timeout=None) as dst:
        ids = src.exec(NAME, ["sh", "-c", f"cd {run}/read && for d in *; do [ -f $d/reading.time.json ] "
                                          f"&& echo $d; done"])[1].split()
        there = set(dst.exec(NAME, ["sh", "-c", f"cd {run}/read 2>/dev/null && for d in *; do "
                                                f"[ -f $d/reading.time.json ] && echo $d; done"])[1].split())
        dst.exec(NAME, ["mkdir", "-p", f"{run}/read", f"{run}/work"])
        moved = 0
        for pid in ids:
            if pid in there:
                continue
            dst.exec(NAME, ["rm", "-rf", f"{run}/read/{pid}", f"{run}/work/{pid}"])
            for sub in ("read", "work"):
                data = src.get(NAME, f"{run}/{sub}/{pid}")
                dst.put(NAME, f"{run}/{sub}", data)
                if sub == "work" and adopt:
                    dst.exec(NAME, ["sh", "-c", f"[ -e /camp/sets/{set_name}/work/{pid}/first ] || "
                                                f"cp -a {run}/work/{pid} /camp/sets/{set_name}/work/"])
            moved += 1
        say(f"{moved} piece(s) of {group} moved from {source} to {target} ({len(ids) - moved} there already)")


# ------------------------------------------------------------------ npm

def npm(worktree: Path, test: bool, host: str = "fridge") -> str:
    """The web app built (and its tests run) on fridge, which has AVX2, in a
    throwaway node container on the campaign volume; the build is fetched
    back into the worktree's src/sheeets/server/web."""
    name, data = snapshot(worktree, ["app", "tools", "src", "tests", "pyproject.toml", "README.md", "CHANGELOG.md",
                                     "Cargo.toml", "Cargo.lock"])
    where = f"/camp/build/{name}"
    with Docker(host) as d:
        d.exec(NAME, ["sh", "-c", f"rm -rf {where} && mkdir -p {where}"])
        d.put(NAME, where, data)
        if d.http.get(d.prefix + "/images/node:22-bookworm/json").status_code == 404:
            say("pulling node:22-bookworm on fridge")
            d.call("POST", "/images/create", params={"fromImage": "node", "tag": "22-bookworm"}, timeout=None)
        script = (f"cd {where}/app && npm ci --no-audit --no-fund --cache /camp/npm-cache --prefer-offline "
                  f"&& npm run build" + (" && npx vitest run" if test else ""))
        made = d.call("POST", "/containers/create", json={
            "Image": "node:22-bookworm", "Cmd": ["sh", "-c", script], "WorkingDir": where,
            "Env": ["SHEEETS_PYTHON=python3", "CI=1"],
            "HostConfig": {"Binds": [f"{VOLUME}:/camp"], "Memory": 8 * 2**30},
            "Labels": {"com.centurylinklabs.watchtower.enable": "false", leftovers.THROWAWAY: "1"}}).json()
        cid = made["Id"]
        try:
            t = time.time()
            d.call("POST", f"/containers/{cid}/start")
            code = d.call("POST", f"/containers/{cid}/wait", timeout=None).json()["StatusCode"]
            logs = d.call("GET", f"/containers/{cid}/logs", params={"stdout": 1, "stderr": 1}).content
            from docker_api import demux
            print(demux(logs)[-6000:])
            say(f"npm exit {code} in {time.time() - t:.0f} s ({where})")
            if code == 0:
                got = d.get(NAME, f"{where}/src/sheeets/server/web")
                target = worktree / "src" / "sheeets" / "server"
                import shutil
                shutil.rmtree(target / "web", ignore_errors=True)
                untar(got, target)
                say(f"built web app fetched into {target / 'web'}")
        finally:
            d.call("DELETE", f"/containers/{cid}", params={"force": 1, "v": 1})
            d.exec(NAME, ["rm", "-rf", where])         # node_modules is ~0.5 GB a build; the npm cache stays
    return name


# ------------------------------------------------------------------ main

def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--host" in argv[1:] and "--" not in argv[:argv.index("--host")]:   # --host after the command too
        k = argv.index("--host")
        argv = argv[k:k + 2] + argv[:k] + argv[k + 2:]
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("setup")
    s.add_argument("--renew", action="store_true", help="re-tag the newest image and make the container anew")
    td = sub.add_parser("teardown")
    td.add_argument("--volume", action="store_true", help="the sets, readings and scores on that server too")
    p = sub.add_parser("push")
    p.add_argument("--worktree", default=".")
    t = sub.add_parser("test")
    t.add_argument("snap")
    t.add_argument("-n", type=int, default=24)
    t.add_argument("--wait", action="store_true")
    t.add_argument("rest", nargs=argparse.REMAINDER)
    r = sub.add_parser("read")
    r.add_argument("snap")
    r.add_argument("tag")
    r.add_argument("--groups", default="finding")
    r.add_argument("--only", default="")
    r.add_argument("--parallel", type=int, default=0)
    r.add_argument("--jobs", type=int, default=1)
    r.add_argument("--score", action="store_true")
    r.add_argument("--again", action="store_true")
    r.add_argument("--wait", action="store_true")
    sc = sub.add_parser("score")
    sc.add_argument("tag")
    sc.add_argument("--groups", default="all")
    sc.add_argument("--only", default="")
    sc.add_argument("--parallel", type=int, default=0)
    sc.add_argument("--wait", action="store_true")
    c = sub.add_parser("compare")
    c.add_argument("before")
    c.add_argument("after")
    c.add_argument("--groups", default="all")
    c.add_argument("--list", type=int, default=10)
    st = sub.add_parser("status")
    st.add_argument("tag", nargs="?", default="")
    sub.add_parser("jobs")
    lg = sub.add_parser("log")
    lg.add_argument("job")
    lg.add_argument("--tail", type=int, default=40)
    w = sub.add_parser("wait")
    w.add_argument("job")
    for name in ("pause", "kill", "rm"):
        x = sub.add_parser(name)
        x.add_argument("tag")
    f = sub.add_parser("fetch")
    f.add_argument("path")
    f.add_argument("local")
    sh = sub.add_parser("sh")
    sh.add_argument("command", nargs=argparse.REMAINDER)
    mv = sub.add_parser("move")
    mv.add_argument("tag")
    mv.add_argument("group")
    mv.add_argument("--from", dest="source", required=True)
    mv.add_argument("--to", dest="target", required=True)
    mv.add_argument("--adopt", action="store_true")
    u = sub.add_parser("upload-set")
    u.add_argument("local")
    u.add_argument("name")
    u.add_argument("--only", default="")
    n = sub.add_parser("npm")
    n.add_argument("--worktree", default=".")
    n.add_argument("--test", action="store_true")
    a = ap.parse_args(argv)

    host = a.host or ("pancake" if a.cmd == "test" else "fridge")
    if a.cmd == "setup":
        for h in (["fridge", "pancake"] if host == "both" or not a.host else [host]):
            setup(h, a.renew)
    elif a.cmd == "teardown":
        for h in (["fridge", "pancake"] if host == "both" else [host]):
            teardown(h, a.volume)
    elif a.cmd == "push":
        push(Path(a.worktree).resolve(), ["fridge", "pancake"] if a.host in ("", "both") else [a.host])
    elif a.cmd == "test":
        rest = a.rest[1:] if a.rest[:1] == ["--"] else a.rest
        if "--wait" in rest and "--" not in a.rest:
            rest.remove("--wait")
            a.wait = True
        job = start(host, f"test-{a.snap}", ["test", "--snap", a.snap, "-n", str(a.n), *rest])
        if a.wait:
            return wait(host, job)
    elif a.cmd in ("read", "score"):
        jobs = []
        for h, gs in split_by_host(a.groups, a.host).items():
            if a.cmd == "read":
                argv2 = ["read", "--snap", a.snap, "--tag", a.tag, "--groups", ",".join(gs), "--parallel",
                         str(a.parallel or PARALLEL[h]), "--jobs", str(a.jobs)]
                argv2 += (["--only", a.only] if a.only else []) + (["--score"] if a.score else []) \
                    + (["--again"] if a.again else [])
            else:
                argv2 = ["score", "--tag", a.tag, "--groups", ",".join(gs), "--parallel",
                         str(a.parallel or 2 * PARALLEL[h]), *(["--only", a.only] if a.only else [])]
            jobs.append((h, start(h, f"{a.cmd}-{a.tag}", argv2)))
        if a.wait:
            return max(wait(h, j) for h, j in jobs)
    elif a.cmd in ("compare", "status"):
        hosts = split_by_host(a.groups, a.host) if a.cmd == "compare" else \
            {h: [] for h in ([a.host] if a.host else ["pancake", "fridge"])}
        worst = 0
        for h, gs in hosts.items():
            argv2 = ["compare", a.before, a.after, "--groups", ",".join(gs), "--list", str(a.list)] \
                if a.cmd == "compare" else ["status", *([a.tag] if a.tag else [])]
            with Docker(h, timeout=None) as d:
                code, out = d.exec(NAME, [SERVER_PY, "/camp/bin/camp_server.py", *argv2])
            print(f"## {h}\n{out}")
            worst = max(worst, code or 0)
        return worst
    elif a.cmd == "jobs":
        with Docker(host) as d:
            print(d.exec(NAME, ["sh", "-c", "cd /camp/jobs && for f in $(ls -t *.log | head -30); do "
                                            "j=${f%.log}; echo \"$j  exit=$(cat $j.exit 2>/dev/null || echo running)\"; done"])[1])
    elif a.cmd == "log":
        print(tail(host, a.job, a.tail))
    elif a.cmd == "wait":
        return wait(host, a.job)
    elif a.cmd in ("pause", "kill", "rm"):
        with Docker(host) as d:
            if a.cmd == "pause":
                cmd = f"mkdir -p /camp/runs/{a.tag}/campaign && touch /camp/runs/{a.tag}/campaign/PAUSE"
            elif a.cmd == "kill":
                # [x] keeps the pattern from matching this shell's own command line
                cmd = (f"pkill -f '[-]-tag {a.tag}( |$)'; pkill -f '[/]camp/runs/{a.tag}/'; sleep 1; "
                       f"pkill -9 -f '[/]camp/runs/{a.tag}/'")
            else:
                cmd = f"rm -rf /camp/runs/{a.tag} /camp/tmp/{a.tag}"
            print(d.exec(NAME, ["sh", "-c", cmd + "; echo done"])[1])
    elif a.cmd == "fetch":
        with Docker(host, timeout=None) as d:
            path = a.path.rstrip("/")
            held = [m for m in LIMITS[host].get("Tmpfs", {}) if path.startswith(m + "/")]
            if held:                          # Docker does not see into a folder in memory: by way of the volume
                out = f"/camp/out/{Path(path).name}"
                d.exec(NAME, ["sh", "-c", f"rm -rf {out} && mkdir -p /camp/out && cp -a {path} {out}"])
                path = out
            names = untar(d.get(NAME, path), Path(a.local))
            if held:
                d.exec(NAME, ["rm", "-rf", path])
        say(f"{len(names)} entries into {a.local}")
    elif a.cmd == "sh":
        command = a.command[1:] if a.command[:1] == ["--"] else a.command
        with Docker(host, timeout=None) as d:
            code, out = d.exec(NAME, ["sh", "-c", " ".join(command)])
        print(out)
        return code or 0
    elif a.cmd == "move":
        move(a.tag, a.group, a.source, a.target, a.adopt)
    elif a.cmd == "upload-set":
        for h in (["fridge", "pancake"] if a.host == "both" else [host]):
            upload_set(Path(a.local), a.name, h, [i for i in a.only.split(",") if i] or None)
    elif a.cmd == "npm":
        npm(Path(a.worktree).resolve(), a.test)
    return 0


if __name__ == "__main__":
    sys.exit(main())
