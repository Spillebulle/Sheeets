"""The release step in one command, every part timed: web, image, smoke, deploy, live check, beta APK, upload.

    python tools/release.py --beta 0.6.3-beta.2              all of it, onto the test server
    python tools/release.py --tag sheeets:fasttest           build and smoke-test only, deploy nothing
    python tools/release.py --tag sheeets:fasttest --host 6  the same on lin-fridge-01
    python tools/release.py --beta 0.6.3-beta.2 --no-gpu     leave the GPU worker on fridge as it is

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
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOMELAB = Path.home() / ".claude" / "skills" / "homelab" / "scripts" / "homelab.py"
BETA = Path("E:/sheeets-android/beta.sh")
LIVE = "https://sheeets.blarrowtv.com"
STACK, LIVE_TAG, LIVE_HOST = 60, "sheeets:latest", 2
# The GPU worker (docker/README.md, "A GPU worker"): fridge cannot reach Canonical's package servers.
GPU_STACK, GPU_TAG, GPU_HOST = 61, "sheeets:gpu", 6
GPU_ARGS = ["TORCH_INDEX=cu132", "TORCH_PACKAGES=torch==2.15.0 torchvision==0.29.2",
            "APT_MIRROR=http://mirrors.edge.kernel.org/ubuntu"]
PASSED = "smoke: all checks passed"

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


def assets(index: str) -> set[str]:
    return set(re.findall(r"assets/[\w.-]+", index))


def homelab(*args: str) -> list[str]:
    if not HOMELAB.is_file():
        raise Failed(f"the homelab skill's script is not at {HOMELAB}")
    return [sys.executable, str(HOMELAB), *args]


def server_half(args, logs: Path, deploy: bool) -> None:
    py = sys.executable
    step("image", [py, "docker/remote.py", "build", str(args.host), args.tag, *args.build_arg], logs,
         show=lambda line: re.match(r"context |built in|\d+ steps taken|ERROR", line) is not None)
    out = step("smoke", [py, "docker/remote.py", "run", str(args.host), args.tag, "--", "sheeets-smoke"], logs,
               show=lambda line: re.search(r"^(== |MISSING|FAILED|unit tests:|smoke:|\(\d+ processes)|\d+ passed", line)
               is not None)
    # Both: the exit code and the line that is printed only after smoke_check.py read the report.
    if PASSED not in out or "all passed, none skipped" not in out:
        checked("smoke verdict", 0, False, "the smoke test exited 0 but did not say every test ran and passed")
    if not deploy:
        say("[deploy] skipped: this tag or host is not what the live stack runs, or --no-deploy")
        return
    began = time.time()
    health = json.loads(fetch("/api/health"))
    checked("idle", time.time() - began, health.get("running", 1) == 0,
            f"the server is reading {health.get('running')} piece(s); deploy later" if health.get("running")
            else "the server is reading nothing")
    step("deploy", homelab("stack-up", str(STACK)), logs, show=lambda line: True)
    began = time.time()
    want = assets((ROOT / "src/sheeets/server/web/index.html").read_text(encoding="utf-8"))
    version = re.search(r'__version__ = "([^"]+)"', (ROOT / "src/sheeets/__init__.py").read_text()).group(1)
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


def gpu_half(logs: Path) -> None:
    py = sys.executable
    build = [py, "docker/remote.py", "build", str(GPU_HOST), GPU_TAG, *GPU_ARGS]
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
    step("gpu deploy", homelab("stack-up", str(GPU_STACK)), logs, show=lambda line: True)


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
    args = parser.parse_args(argv)
    deploy = not args.no_deploy and args.tag == LIVE_TAG and args.host == LIVE_HOST
    if args.beta and not deploy:
        parser.error("--beta uploads to the live test server, so it needs the deploy (sheeets:latest on 2)")
    logs = Path(tempfile.mkdtemp(prefix="sheeets-release-"))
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
            server_half(args, logs, deploy)
            if deploy and not args.no_gpu:
                gpu_half(logs)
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
        print("\nstep                       time    result")
        for name, seconds, result in times:
            print(f"{name[:26]:26} {seconds:6.0f} s  {result}")
        print(f"{'whole':26} {time.time() - started:6.0f} s  {'FAILED: ' + failed[0] if failed else 'ok'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
