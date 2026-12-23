"""`sheeets sounds-upload <folder> --server <address>`: the app's own sounds,
as `tools/make_sounds.py` made them, sent to a server (`builtin_sounds.py`).

A device fetches a sound in parts (`make_sounds.parted`, 2026-12-23): every
part the index names (`app/src/lib/sounds.json`, or `--index`) has to be
`<folder>/parts/<name>.<n>.flac` with the index's sha256; one that is not stops
the whole run before anything is sent, so a server never holds half of a set
that does not fit its index.  The sounds' whole files are not sent: nothing
fetches them.  The server is asked which it has, and only the rest
are sent, in pieces, carrying on from where an earlier run stopped.

It signs in as the account (`--name`, the password from `SHEEETS_PASSWORD` or
asked), and lets go of the device it made at the end; `--token` (or
`SHEEETS_TOKEN`) uses a device's token instead.
"""

from __future__ import annotations

import getpass
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Callable

import httpx

from .. import __version__

CHUNK = 8 * 2**20


def planned(folder: Path, index: dict) -> list[tuple[str, Path, str, int]]:
    """(name, file, sha256, bytes) for every part of every sound of the
    index, checked against the files.  Raises ValueError naming every one
    missing or not the index's."""
    out, wrong = [], []
    for name, one in index["sounds"].items():
        if not one.get("parts"):
            wrong.append(f"{name}: the index lists no parts of it; make the set again (tools/make_sounds.py)")
            continue
        for n, (sha, size, _) in enumerate(one["parts"]):
            path = folder / "parts" / f"{name}.{n}.flac"
            if len(sha) != 64:
                wrong.append(f"{name}: the index names part {n} by an old sum ({sha!r})")
                continue
            if not path.is_file():
                wrong.append(f"{name}: {path} is not there")
                continue
            digest = hashlib.sha256()
            with path.open("rb") as f:
                for block in iter(lambda: f.read(2**20), b""):
                    digest.update(block)
            if digest.hexdigest() != sha:
                wrong.append(f"{name}: {path.name} has another sha256 than the index says")
                continue
            out.append((f"{name}.{n}", path, sha, path.stat().st_size))
    if wrong:
        raise ValueError("\n".join(wrong))
    return out


def send(client: httpx.Client, files: list[tuple[str, Path, str, int]], say: Callable[[str], None] = print) -> tuple[int, int]:
    """Send what the server lacks.  Returns (sounds sent, bytes sent)."""
    there = {}
    for k in range(0, len(files), 1000):
        asked = client.post("/api/sounds/builtin/have", json=[sha for _, _, sha, _ in files[k:k + 1000]])
        asked.raise_for_status()
        there.update(asked.json())
    sent = sent_bytes = 0
    for name, path, sha, size in files:
        if there.get(sha) == "have":
            continue
        at = int(there.get(sha) or 0)
        with path.open("rb") as f:
            while at < size or size == 0:
                f.seek(at)
                data = f.read(CHUNK)
                last = at + len(data) - 1
                answer = client.put(f"/api/sounds/builtin/{sha}", content=data,
                                    headers={"Content-Range": f"bytes {at}-{last}/{size}"})
                if answer.status_code == 409:
                    at = int(answer.json()["detail"]["received"])
                    continue
                answer.raise_for_status()
                sent_bytes += len(data)
                at = last + 1
                if size == 0:
                    break
        sent += 1
        say(f"{name}: {size / 1e6:.2f} MB sent")
    return sent, sent_bytes


def main(folder: Path, server: str, index_path: Path, name: str | None, token: str | None) -> int:
    try:
        index = json.loads(index_path.read_text(encoding="utf8"))
        files = planned(folder, index)
    except (OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    headers = {"User-Agent": f"sheeets-sounds-upload/{__version__}"}
    with httpx.Client(base_url=server.rstrip("/"), headers=headers, timeout=120) as client:
        made = None
        if not token:
            if not name:
                print("Give --name (the account) or --token.", file=sys.stderr)
                return 1
            password = os.environ.get("SHEEETS_PASSWORD") or getpass.getpass(f"Password for {name} at {server}: ")
            answer = client.post("/api/sessions", json={"name": name, "password": password, "label": "sounds-upload"})
            if answer.status_code != 200:
                print(f"Not signed in: {answer.status_code} {answer.text}", file=sys.stderr)
                return 1
            made = token = answer.json()["token"]
        client.headers["Authorization"] = f"Bearer {token}"
        try:
            sent, size = send(client, files)
            print(f"{sent} of {len(files)} parts sent ({size / 1e6:.0f} MB); the server has all "
                  f"{sum(s for *_, s in files) / 1e6:.0f} MB of them.")
        finally:
            if made:
                devices = client.get("/api/devices")
                for d in devices.json() if devices.status_code == 200 else []:
                    if d.get("this"):
                        client.delete(f"/api/devices/{d['id']}")
    return 0
