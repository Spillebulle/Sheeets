"""What Sheeets' own builds and test runs leave behind on a server, and taking it away.

Every build that gives `sheeets:latest` or `sheeets:gpu` to a new image leaves
the one before it without a name.  Until 2027-01-01 nothing took those away:
107 of them on lin-pancake-01, at least 47 GB of a disk that stood at 91 %,
and 69 on lin-fridge-01 (NOTES.md, "Builds that clean up after themselves").

`choose` says what goes and is pure; `sweep` does it, through a `call(method,
path, params)` that reaches one host's Docker (`docker/remote.py`'s `caller`).

What goes is an image that has no name, that no container was made from,
running or stopped, and that is plainly a build of docker/Dockerfile.  A named
image never goes unless the caller names it.  Never a prune and never `force`:
both would reach what is not ours.  One by one, each looked at again first.
"""
from __future__ import annotations

import re
import time
from typing import Callable, Iterable

# Said by the Dockerfile's first ENV line and by no other program's image.
OURS = re.compile(r"\bENV\b.*\bSHEEETS_AUDIVERIS=")
# Its last line: a build that came to its end.
WHOLE = re.compile(r'CMD \["sheeets" "serve"')
# A build that is under way has an unnamed image after every step; one that
# stopped halfway leaves its last.  So an unfinished one is left for a day.
UNFINISHED_AFTER = 24 * 3600
# On every container docker/remote.py makes for one command.  It removes them
# itself; one is left only where the script was stopped in between, and then
# it holds its image for ever (one of 19 December on pancake, never started).
THROWAWAY = "sheeets.throwaway"
STRAY_AFTER = 24 * 3600
# What the images declare as folders and a stack may leave unnamed.
DECLARED = ("/data", "/work")


def names_of(image: dict) -> list[str]:
    return [tag for tag in image.get("RepoTags") or [] if tag != "<none>:<none>"]


def choose(images: Iterable[dict], used: dict[str, list[str]], steps: dict[str, list[str]],
           now: float) -> tuple[list[str], dict[str, str]]:
    """(the ids that go, {id: why it stays} of the other unnamed ones).

    `images` as Docker lists them, `used` the containers by the id of their
    image (stopped ones too), `steps` each unnamed image's build lines, the
    newest first."""
    go, stay = [], {}
    for image in images:
        ident = image["Id"]
        if names_of(image):
            continue
        lines = steps.get(ident) or []
        if used.get(ident):
            stay[ident] = f"used by {', '.join(used[ident])}"
        elif image.get("RepoDigests") and image["RepoDigests"] != ["<none>@<none>"]:
            stay[ident] = "fetched, not built here"
        elif not any(OURS.search(line) for line in lines):
            stay[ident] = "not Sheeets' own"
        elif not WHOLE.search(lines[0]) and now - image["Created"] < UNFINISHED_AFTER:
            stay[ident] = "an unfinished build less than a day old"
        else:
            go.append(ident)
    return go, stay


def strays(containers: Iterable[dict], now: float) -> list[dict]:
    """Our own one-command containers that stopped, or never ran, a day ago or more."""
    return [c for c in containers if THROWAWAY in (c.get("Labels") or {})
            and c.get("State") in ("created", "exited", "dead") and now - c["Created"] >= STRAY_AFTER]


Call = Callable[..., object]


def look(call: Call) -> tuple[list[dict], dict[str, list[str]], dict[str, list[str]]]:
    images = call("GET", "/images/json").json()
    used: dict[str, list[str]] = {}
    for container in call("GET", "/containers/json", params={"all": 1}).json():
        used.setdefault(container["ImageID"], []).append(container["Names"][0].lstrip("/"))
    steps = {image["Id"]: [line["CreatedBy"] for line in
                           call("GET", f"/images/{image['Id']}/history").json()]
             for image in images if not names_of(image) and image["Id"] not in used}
    return images, used, steps


def left_behind(call: Call, now: float | None = None) -> list[str]:
    """The unnamed Sheeets images a sweep would take: none, after a release."""
    return choose(*look(call), time.time() if now is None else now)[0]


def room(call: Call) -> int | None:
    """What all images take on the host's disk, shared layers once."""
    try:
        return call("GET", "/system/df", params={"type": "image"}).json().get("LayersSize")
    except Exception:  # only for the sentence at the end
        return None


def sweep(call: Call, say: Callable[[str], None], names: Iterable[str] = (),
          volumes: Iterable[str] = (), only: Iterable[str] | None = None,
          now: float | None = None) -> list[str]:
    """Take away `names` (image names no longer wanted), `volumes` (by name)
    and the unnamed images `choose` picks, and say what went.  `only`: of
    those, no others than these ids.  Returns what should have gone and is
    still there."""
    now = time.time() if now is None else now
    before = room(call)
    if only is None:
        for made in strays(call("GET", "/containers/json", params={"all": 1}).json(), now):
            reply = call("DELETE", f"/containers/{made['Id']}", params={"v": 1})
            say(f"container {made['Names'][0].lstrip('/')}, left by a stopped script, "
                + ("is gone" if reply.status_code == 204 else f"stays: {_why(reply)}"))
    for name in names:
        if call("GET", f"/images/{name}/json").status_code != 200:
            continue
        reply = call("DELETE", f"/images/{name}")
        say(f"{name} is gone" if reply.status_code == 200 else f"{name} stays: {_why(reply)}")
    wanted = None if only is None else set(only)
    go, stay = choose(*look(call), now)
    for ident in stay if wanted is None else wanted & set(stay):
        say(f"{short(ident)} has no name and stays: {stay[ident]}")
    went = []
    for ident in go:
        if wanted is not None and ident not in wanted:
            continue
        seen = call("GET", f"/images/{ident}/json")
        if seen.status_code != 200 or names_of(seen.json()):
            say(f"{short(ident)} is not what it was a moment ago; left alone")
            continue
        reply = call("DELETE", f"/images/{ident}")    # refused by Docker where anything uses it
        if reply.status_code == 200:
            went.append(ident)
            say(f"{short(ident)} of {_day(seen.json())} is gone")
        else:
            say(f"{short(ident)} stays: {_why(reply)}")
    for volume in volumes:
        reply = call("DELETE", f"/volumes/{volume}")
        if reply.status_code not in (204, 404):
            say(f"volume {volume[:12]} stays: {_why(reply)}")
    after = room(call)
    freed = f", {(before - after) / 1e9:.1f} GB free again" if before is not None and after is not None else ""
    say(f"{len(went)} unnamed Sheeets image(s) taken away{freed}")
    left = left_behind(call, now)
    return left if wanted is None else [ident for ident in left if ident in wanted]


def spare_volumes(container: dict, holds: Callable[[str], bool]) -> list[str]:
    """The unnamed volumes a container got only because the image declares the
    folder and its stack gives it none: nothing else can ever find them once
    the container is made anew.  `holds(folder)` says whether anything is in
    it, and then it is not spare: a stack whose file lost its data's line must
    not lose the data as well."""
    return [mount["Name"] for mount in container.get("Mounts") or []
            if mount.get("Type") == "volume" and re.fullmatch(r"[0-9a-f]{64}", mount.get("Name") or "")
            and mount.get("Destination") in DECLARED and not holds(mount["Destination"])]


def short(ident: str) -> str:
    return ident.removeprefix("sha256:")[:12]


def _day(image: dict) -> str:
    return str(image.get("Created", ""))[:10]


def _why(reply) -> str:
    try:
        return str(reply.json().get("message"))[:160]
    except ValueError:
        return f"status {reply.status_code}"
