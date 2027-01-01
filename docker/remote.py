"""Build the image on one of the owner's Docker hosts through Portainer, and run things in it.

There is no Docker on the development PC, so the image is built where it runs:
the build context is tarred here (the web UI already built, see README.md) and
sent to Portainer's build API.  Nothing under fleet/ or work/ and no PDF can be
in the tar: it holds only the paths the Dockerfile copies.

    python docker/remote.py build 6 sheeets:gpu TORCH_INDEX=cu130 "TORCH_PACKAGES=torch==2.14.1 torchvision"
    python docker/remote.py run   6 sheeets:gpu --gpu -- sheeets-smoke
    python docker/remote.py run   2 sheeets:latest -- sheeets engines
    python docker/remote.py tidy  6 [--look]

A build takes the image away that it took the name from, unless a container
was made from that one or `--keep` is given (the release keeps it until the
deploy has passed its checks).  `tidy` takes away every unnamed Sheeets image
nothing uses (`tools/leftovers.py` says which those are); `--look` only says.

The first argument is Portainer's environment id.  PORTAINER_URL and
PORTAINER_TOKEN come from ~/.secrets/homelab.env and are never printed.
The owner's servers are touched only with the owner's OK (CLAUDE.md).
"""
from __future__ import annotations

import io
import json
import sys
import tarfile
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import leftovers  # noqa: E402
CONTEXT = ["pyproject.toml", "README.md", "LICENSE", "src", "tests", "tools", "docker",
           "app/src/lib/prefs.ts", "app/src/lib/instruments.json", "app/src/lib/sounds.json",
           "app/src/lib/marks.ts", "app/src/lib/viewer.ts", "app/src/lib/stamps.ts", "app/src/lib/gmdrums.json", "app/src/lib/spelling.json",
           "app/src/desk", ".dockerignore"]
NEVER = (".pdf", ".mxl", ".musicxml", ".pyc")


def secrets() -> dict:
    out = {}
    path = Path.home() / ".secrets" / "homelab.env"
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        key, eq, value = line.strip().partition("=")
        if eq and not key.startswith("#"):
            out[key.strip()] = value.strip().strip("\"'")
    return out


def client(timeout: float = 120) -> httpx.Client:
    s = secrets()
    base = "https://" + s["PORTAINER_URL"].removeprefix("https://").rstrip("/")
    return httpx.Client(base_url=base, headers={"X-API-Key": s["PORTAINER_TOKEN"]}, timeout=timeout)


def context() -> bytes:
    """The build context: only what the Dockerfile copies, and no score."""
    if not (ROOT / "src/sheeets/server/web/index.html").is_file():
        sys.exit("build the web UI first: cd app && npm run build")
    held = io.BytesIO()
    # Level 1: most of the context is the built web interface (WebAssembly and
    # Pyodide, already compressed), and level 9 took 7.8 s for 44.3 MB where
    # level 1 takes 2.0 s for 45.6 MB (measured 2026-12-07).
    with tarfile.open(fileobj=held, mode="w:gz", compresslevel=1) as tar:
        for name in CONTEXT:
            for path in sorted([ROOT / name] if (ROOT / name).is_file() else (ROOT / name).rglob("*")):
                if path.is_file() and "__pycache__" not in path.parts and path.suffix.lower() not in NEVER:
                    tar.add(path, arcname=path.relative_to(ROOT).as_posix())
    return held.getvalue()


def build(endpoint: int, tag: str, args: dict[str, str]) -> None:
    start = time.time()
    tar = context()
    print(f"context {len(tar) / 1e6:.1f} MB in {time.time() - start:.1f} s -> environment {endpoint}, {tag} {args or ''}",
          flush=True)
    start = time.time()
    failed, tail, cached = False, [], 0
    with client(timeout=None) as http, http.stream(
            "POST", f"/api/endpoints/{endpoint}/docker/build",
            params={"t": tag, "dockerfile": "docker/Dockerfile", "buildargs": json.dumps(args), "rm": "1", "forcerm": "1"},
            headers={"Content-Type": "application/x-tar"}, content=tar) as reply:
        reply.raise_for_status()
        for line in reply.iter_lines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if "stream" in event and event["stream"].strip():
                text = event["stream"].rstrip()
                # pip's progress is long; steps and the last lines are what matter
                tail.append(text)
                # seconds since the upload began; arrival times only, because Portainer
                # passes the log on in large pieces, minutes late (2026-12-07)
                if text.startswith(("Step ", "Successfully")):
                    print(f"{time.time() - start:6.1f} s  {text[:190]}", flush=True)
                cached += text.strip() == "---> Using cache"
            if "error" in event:
                failed = True
                print(*tail[-25:], sep="\n")
                print("ERROR", event["error"][:3000], flush=True)
    if failed:
        sys.exit(1)
    print(f"{cached} steps taken from the cache", flush=True)


def run(endpoint: int, image: str, command: list[str], gpu: bool = False, env: dict[str, str] | None = None,
        user: str = "", quiet: bool = False, put: bytes | None = None, put_at: str = "/tmp",
        get: str | None = None, got: Path | None = None, binds: list[str] | None = None) -> tuple[int, str]:
    """One command in a fresh container, removed afterwards: (exit code, output).

    `put` is a tar unpacked at `put_at` before it starts; `get` is a path in
    the container fetched afterwards as a tar and written to `got`.  `binds`
    are Docker's `volume:/path:ro` strings (the release's rehearsal mounts
    the live data read-only)."""
    docker = f"/api/endpoints/{endpoint}/docker"
    host: dict = {"Binds": binds} if binds else {}
    if gpu:
        host["DeviceRequests"] = [{"Driver": "nvidia", "Count": -1, "Capabilities": [["gpu"]]}]
    with client(timeout=None) as http:
        made = http.post(f"{docker}/containers/create", json={
            "Image": image, "Cmd": command, "Tty": True, "User": user,
            "Env": [f"{k}={v}" for k, v in (env or {}).items()], "HostConfig": host,
            "Labels": {"com.centurylinklabs.watchtower.enable": "false", leftovers.THROWAWAY: "1"}})
        made.raise_for_status()
        cid = made.json()["Id"]
        try:
            if put is not None:
                http.put(f"{docker}/containers/{cid}/archive", params={"path": put_at}, content=put,
                         headers={"Content-Type": "application/x-tar"}).raise_for_status()
            started = http.post(f"{docker}/containers/{cid}/start")
            if started.is_error:
                sys.exit(f"could not start: {started.text[:600]}")
            code = http.post(f"{docker}/containers/{cid}/wait").json()["StatusCode"]
            output = http.get(f"{docker}/containers/{cid}/logs", params={"stdout": 1, "stderr": 1}).text
            if get and got is not None:
                fetched = http.get(f"{docker}/containers/{cid}/archive", params={"path": get})
                fetched.raise_for_status()
                got.write_bytes(fetched.content)
        finally:
            http.delete(f"{docker}/containers/{cid}", params={"force": 1, "v": 1})
    if not quiet:
        print(output)
        print(f"exit {code}")
    return code, output


def container(endpoint: int, name: str) -> dict:
    """How a container is made and runs; empty while there is none (a stack being made anew)."""
    with client() as http:
        reply = http.get(f"/api/endpoints/{endpoint}/docker/containers/{name}/json")
        return {} if reply.status_code == 404 else reply.raise_for_status().json()


def image_of(endpoint: int, container: str) -> str:
    """The id of the image a container was made from (not its tag, which may have moved since)."""
    with client() as http:
        reply = http.get(f"/api/endpoints/{endpoint}/docker/containers/{container}/json")
        reply.raise_for_status()
        return reply.json()["Image"]


def caller(endpoint: int, http: httpx.Client):
    """One host's Docker as `tools/leftovers.py` asks it."""
    return lambda method, path, params=None: http.request(
        method, f"/api/endpoints/{endpoint}/docker{path}", params=params)


def tidy(endpoint: int, say=print, **what) -> list[str]:
    """`leftovers.sweep` on one host: the ids of what should have gone and did not."""
    with client(timeout=300) as http:
        return leftovers.sweep(caller(endpoint, http), say, **what)


def spare_volumes(endpoint: int, name: str) -> list[str]:
    """The empty unnamed volumes of a running container (`leftovers.spare_volumes`)."""
    def holds(folder: str) -> bool:
        code, out = exec_in(endpoint, name, ["find", folder, "-mindepth", "1", "-print", "-quit"])
        return code != 0 or bool(out.strip())

    return leftovers.spare_volumes(container(endpoint, name), holds)


def image_id(endpoint: int, image: str) -> str:
    """The id behind a name; empty where there is none."""
    with client() as http:
        reply = http.get(f"/api/endpoints/{endpoint}/docker/images/{image}/json")
        return reply.json()["Id"] if reply.status_code == 200 else ""


def image_exists(endpoint: int, image: str) -> bool:
    with client() as http:
        return http.get(f"/api/endpoints/{endpoint}/docker/images/{image}/json").status_code == 200


def tag(endpoint: int, image: str, name: str) -> None:
    """Give an image (id or tag) another tag, `repo:tag`."""
    repo, _, label = name.rpartition(":")
    with client() as http:
        http.post(f"/api/endpoints/{endpoint}/docker/images/{image}/tag",
                  params={"repo": repo, "tag": label}).raise_for_status()


def exec_in(endpoint: int, container: str, command: list[str], timeout: float = 600) -> tuple[int, str]:
    """A command in a running container: (exit code, output).  With a terminal,
    so the output comes back as plain text rather than Docker's framed stream."""
    docker = f"/api/endpoints/{endpoint}/docker"
    with client(timeout=timeout) as http:
        made = http.post(f"{docker}/containers/{container}/exec",
                         json={"AttachStdout": True, "AttachStderr": True, "Tty": True, "Cmd": command})
        made.raise_for_status()
        eid = made.json()["Id"]
        output = http.post(f"{docker}/exec/{eid}/start", json={"Detach": False, "Tty": True}).text
        return http.get(f"{docker}/exec/{eid}/json").json()["ExitCode"], output


def main(argv: list[str]) -> int:
    if argv[:1] == ["tidy"] and len(argv) > 1:
        if "--look" not in argv:
            return 1 if tidy(int(argv[1])) else 0
        with client(timeout=300) as http:
            go = leftovers.left_behind(caller(int(argv[1]), http))
        print(f"{len(go)} unnamed Sheeets image(s) nothing uses: {' '.join(map(leftovers.short, go))}")
        return 0
    if len(argv) < 3 or argv[0] not in ("build", "run"):
        sys.exit(__doc__)
    endpoint, image = int(argv[1]), argv[2]
    if argv[0] == "build":
        start = time.time()
        before = image_id(endpoint, image)
        build(endpoint, image, dict(arg.split("=", 1) for arg in argv[3:] if arg != "--keep"))
        print(f"built in {time.time() - start:.0f} s")
        if before and "--keep" not in argv and before != image_id(endpoint, image):
            tidy(endpoint, only=[before])
        return 0
    rest = argv[3:]
    gpu = "--gpu" in rest
    command = rest[rest.index("--") + 1:] if "--" in rest else [a for a in rest if a != "--gpu"]
    env = {"COPISTERIA_DEVICE": "cuda"} if gpu else {}
    return run(endpoint, image, command, gpu=gpu, env=env)[0]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
