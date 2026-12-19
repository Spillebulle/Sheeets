"""Docker on the owner's servers through Portainer, for the campaign tools.

The PC has no Docker and no SSH keys for the servers: Portainer proxies the
whole Docker API at `/api/endpoints/<id>/docker/...`.  PORTAINER_URL and
PORTAINER_TOKEN come from ~/.secrets/homelab.env and are never printed.
"""
from __future__ import annotations

import io
import json
import struct
import tarfile
from pathlib import Path

import httpx

HOSTS = {"pancake": 2, "fridge": 6}


def secrets() -> dict:
    out = {}
    path = Path.home() / ".secrets" / "homelab.env"
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        key, eq, value = line.strip().partition("=")
        if eq and not key.startswith("#"):
            out[key.strip()] = value.strip().strip("\"'")
    return out


class Docker:
    def __init__(self, host: str, timeout: float | None = 600):
        s = secrets()
        base = "https://" + s["PORTAINER_URL"].removeprefix("https://").rstrip("/")
        self.host = host
        self.prefix = f"/api/endpoints/{HOSTS[host]}/docker"
        self.http = httpx.Client(base_url=base, headers={"X-API-Key": s["PORTAINER_TOKEN"]},
                                 timeout=timeout)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.http.close()

    def call(self, method: str, path: str, **kw) -> httpx.Response:
        reply = self.http.request(method, self.prefix + path, **kw)
        if reply.is_error:
            raise RuntimeError(f"{self.host} {method} {path}: {reply.status_code} {reply.text[:500]}")
        return reply

    # ---------------------------------------------------------- containers

    def container(self, name: str) -> dict | None:
        reply = self.http.get(self.prefix + f"/containers/{name}/json")
        return None if reply.status_code == 404 else reply.json()

    def exec(self, name: str, cmd: list[str], env: dict | None = None, workdir: str = "",
             detach: bool = False) -> tuple[int | None, str]:
        """A command in a running container: (exit code, stdout+stderr).
        Detached: (None, "") at once; the command goes on by itself."""
        made = self.call("POST", f"/containers/{name}/exec", json={
            "AttachStdout": not detach, "AttachStderr": not detach, "Tty": False, "Cmd": cmd,
            "Env": [f"{k}={v}" for k, v in (env or {}).items()], "WorkingDir": workdir}).json()
        started = self.call("POST", f"/exec/{made['Id']}/start", json={"Detach": detach, "Tty": False})
        if detach:
            return None, ""
        out = demux(started.content)
        code = self.call("GET", f"/exec/{made['Id']}/json").json().get("ExitCode")
        return code, out

    def put(self, name: str, at: str, tar: bytes) -> None:
        """A tar unpacked into `at` (which must exist) inside the container."""
        self.call("PUT", f"/containers/{name}/archive", params={"path": at}, content=tar,
                  headers={"Content-Type": "application/x-tar"})

    def get(self, name: str, path: str) -> bytes:
        """`path` inside the container as a tar (its last name at the tar's top)."""
        return self.call("GET", f"/containers/{name}/archive", params={"path": path}).content


def demux(raw: bytes) -> str:
    """Docker's multiplexed stream (8-byte frame headers) as text."""
    out, i = [], 0
    while i + 8 <= len(raw):
        kind, size = raw[i], struct.unpack(">I", raw[i + 4:i + 8])[0]
        if kind not in (0, 1, 2) or raw[i + 1:i + 4] != b"\0\0\0":
            return raw.decode("utf-8", "replace")      # not framed (a tty)
        out.append(raw[i + 8:i + 8 + size])
        i += 8 + size
    return b"".join(out).decode("utf-8", "replace")


def tar_of(files: dict[str, bytes | Path], mode: int = 0o644) -> bytes:
    """A tar of {name in the tar: bytes or a file on this PC}."""
    held = io.BytesIO()
    with tarfile.open(fileobj=held, mode="w") as tar:
        for name, what in files.items():
            data = what.read_bytes() if isinstance(what, Path) else what
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), (0o755 if name.endswith((".sh", "-logged")) else mode)
            tar.addfile(info, io.BytesIO(data))
    return held.getvalue()


def untar(data: bytes, into: Path) -> list[str]:
    into.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        names = tar.getnames()
        tar.extractall(into, filter="data")
    return names


def pretty(obj) -> str:
    return json.dumps(obj, indent=1, ensure_ascii=False)
