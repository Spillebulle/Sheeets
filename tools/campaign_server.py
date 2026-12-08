"""The reading campaign's server pass: the owner's imported pieces read again
on the test server through the deployed code, a few at a time.

Plan: `docs/superpowers/plans/2026-12-09-reading-campaign.md`, section 3.

    python -I tools/campaign_server.py list            # what it would do, nothing changed
    python -I tools/campaign_server.py surface         # keep the imported pieces opening on the original
    python -I tools/campaign_server.py start           # the driver, detached; pid and log in the campaign folder
    python -I tools/campaign_server.py status
    python -I tools/campaign_server.py stop            # writes PAUSE-SERVER; the driver stops before its next job

The device token is read from `~/.secrets/sheeets.env` (`SHEEETS_DEVICE_TOKEN`) and never printed.
Titles are private: the server's pieces are matched to the backup set's `bk-NNN` through the private
`fleet/backup-set.md`, and nothing this writes names a piece by its title.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import random
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = os.environ.get("SHEEETS_URL", "https://sheeets.blarrowtv.com")
CAMPAIGN = Path(os.environ.get("SHEEETS_CAMPAIGN", r"D:\sheeets-work\campaign"))
SERVER_OUT = Path(r"D:\sheeets-work\server")
BACKUP = Path(r"D:\sheeets-work\backup-set")
# the main checkout's gitignored fleet/ (worktrees have none)
PRIVATE_MAP = Path(os.environ.get("SHEEETS_BACKUP_MAP", r"C:\Users\spill\Code\Sheeets\fleet\backup-set.md"))
STOP_FILE = CAMPAIGN / "PAUSE-SERVER"
PID_FILE = CAMPAIGN / "server-driver.pid"
LOG_FILE = CAMPAIGN / "server-driver.log"
STATE_FILE = CAMPAIGN / "server-driver.json"
SETTINGS_BEFORE = CAMPAIGN / "viewer-settings-before.json"
# The owner's library was imported in one batch (2026-12-08); the owner's own
# uploads of the eight parts are older.  A piece made before this is not an
# imported copy and is never read by the pass.
IMPORT_BATCH_FROM = 1796755000.0
SEED = 20261209


def token() -> str:
    path = Path.home() / ".secrets" / "sheeets.env"
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if line.startswith("SHEEETS_DEVICE_TOKEN="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("SHEEETS_DEVICE_TOKEN is not in ~/.secrets/sheeets.env")


class Api:
    def __init__(self):
        self._token = token()

    def call(self, method: str, path: str, body=None, raw: bool = False, tries: int = 5):
        data = None if body is None else json.dumps(body).encode()
        for attempt in range(tries):
            req = urllib.request.Request(BASE + path, data=data, method=method, headers={
                "Authorization": "Bearer " + self._token, "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    payload = r.read()
                return payload if raw else (json.loads(payload) if payload else None)
            except urllib.error.HTTPError as exc:
                if exc.code < 500 or attempt == tries - 1:
                    raise
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                if attempt == tries - 1:
                    raise
            time.sleep(10 * (attempt + 1))

    def get(self, path, raw=False):
        return self.call("GET", path, raw=raw)


def log(msg: str) -> None:
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(line, flush=True)


# ------------------------------------------------------------- the pieces

def backup_rows() -> list[dict]:
    rows = []
    for line in PRIVATE_MAP.read_text(encoding="utf-8").splitlines():
        if line.startswith("| bk-"):
            c = [x.strip() for x in line.strip().strip("|").split("|")]
            rows.append({"id": c[0], "title": c[8], "file": c[9]})
    return rows


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def imported(pieces: list[dict]) -> dict[str, str]:
    """Server piece id -> bk id, for the imported copies only (made in the
    import batch, never read in full).  Matched by title, and by the file's
    name where two songs share a title."""
    rows = backup_rows()
    out: dict[str, str] = {}
    for p in pieces:
        if p["created"] < IMPORT_BATCH_FROM or p.get("measuring"):
            continue
        hits = [b for b in rows if _norm(b["title"]) == _norm(p["title"])]
        if len(hits) > 1:
            name = _norm(p["uploads"][0]["filename"]) if p["uploads"] else ""
            hits = [b for b in hits if _norm(b["file"]) == name]
        if len(hits) == 1:
            out[p["id"]] = hits[0]["id"]
    return out


def manifest() -> dict[str, dict]:
    pieces = json.loads((BACKUP / "manifest.json").read_text(encoding="utf-8"))["pieces"]
    return {p["id"]: p for p in pieces}


OWNER_COPIES = {"bk-158", "bk-159", "bk-160", "bk-161", "bk-162", "bk-163", "bk-164"}


def thorough_sample(man: dict[str, dict]) -> list[str]:
    """Twelve finding pieces, 6 drawn and 6 scans, short ones (three pages
    or fewer: a thorough reading is about 40 minutes a piece on pancake),
    the owner's parts left out, chosen with the campaign's seed."""
    rng = random.Random(SEED)
    out = []
    for klass in (("drawn", "font-drawn"), ("scan",)):
        pool = sorted(p["id"] for p in man.values() if p["side"] == "finding" and p["klass"] in klass
                      and p["pages"] <= 3 and p["id"] not in OWNER_COPIES)
        out += sorted(rng.sample(pool, 6))
    return out


def order(man: dict[str, dict], present: set[str]) -> list[tuple[str, str]]:
    """(bk id, mode) in the plan's order: finding drawn (scored), the owner's
    parts' imported copies, the thorough sample, finding scans, held out
    last; smallest first within each."""
    def group(pred):
        return [i for i in sorted(present, key=lambda i: (man[i]["pages"], i)) if pred(man[i])]

    drawn = ("drawn", "font-drawn")
    first = group(lambda p: p["side"] == "finding" and p["klass"] in drawn and p["id"] not in OWNER_COPIES)
    copies = group(lambda p: p["id"] in OWNER_COPIES)
    scans = group(lambda p: p["side"] == "finding" and p["klass"] not in drawn and p["id"] not in OWNER_COPIES)
    held = group(lambda p: p["side"] == "held-out")
    out = [(i, "one") for i in first + copies]
    out += [(i, "thorough") for i in thorough_sample(man) if i in present]
    out += [(i, "one") for i in scans + held]
    return out


# ------------------------------------------------------------- commands

def cmd_list(args) -> int:
    api = Api()
    pieces = api.get("/api/pieces")
    mine = imported(pieces)
    man = manifest()
    others = [p for p in pieces if p["id"] not in mine]
    print(f"{len(pieces)} pieces on the server; {len(mine)} imported copies matched to the backup "
          f"({len(set(mine.values()))} distinct bk ids); {len(others)} not in the pass:")
    for p in others:
        cur = p["current_version_id"]
        print(f"   {p['id']} versions {len(p['versions'])} measuring {p['measuring']} "
              f"current {'yes' if cur else 'no'}")
    todo = order(man, set(mine.values()))
    print(f"queue: {len(todo)} jobs; one engine {sum(1 for _, m in todo if m == 'one')}, "
          f"thorough {sum(1 for _, m in todo if m == 'thorough')} ({', '.join(i for i, m in todo if m == 'thorough')})")
    print("first ten:", ", ".join(f"{i}:{m}" for i, m in todo[:10]))
    print("pages:", sum(man[i]["pages"] for i, m in todo if m == "one"), "(one engine)")
    vs = api.get("/api/viewer-settings")
    have = {pid: v.get("surface") for pid, v in vs["pieces"].items() if pid in mine}
    print(f"viewer settings: {len(have)} imported pieces have their own; surface scan on "
          f"{sum(1 for v in have.values() if v == 'scan')}")
    return 0


def cmd_surface(args) -> int:
    """Keep every imported piece opening on the original: its own viewer
    settings, read and merged with `surface: scan`, written back whole (a
    PUT replaces the level).  The settings before go to a file first."""
    api = Api()
    pieces = api.get("/api/pieces")
    mine = imported(pieces)
    before = api.get("/api/viewer-settings")["pieces"]
    if SETTINGS_BEFORE.exists():
        log(f"{SETTINGS_BEFORE} exists: kept as the first record, not overwritten")
    else:
        SETTINGS_BEFORE.write_text(json.dumps({
            "saved": time.strftime("%Y-%m-%d %H:%M:%S"),
            "about": "Each imported piece's own viewer settings before the campaign set surface: scan "
                     "({} = none of its own). To undo: PUT each back to /api/viewer-settings/piece/<id> "
                     "(an empty object clears the level).",
            "pieces": {pid: before.get(pid, {}) for pid in sorted(mine)},
            "bk": mine}, indent=1), encoding="utf-8")
    changed = same = 0
    for pid in sorted(mine):
        now = api.get("/api/viewer-settings")["pieces"].get(pid, {}) if args.fresh else before.get(pid, {})
        if now.get("surface") == "scan":
            same += 1
            continue
        if args.dry_run:
            changed += 1
            continue
        api.call("PUT", f"/api/viewer-settings/piece/{pid}", {**now, "surface": "scan"})
        changed += 1
    after = api.get("/api/viewer-settings")["pieces"]
    on = sum(1 for pid in mine if after.get(pid, {}).get("surface") == "scan")
    log(f"surface: {changed} set{' (dry run)' if args.dry_run else ''}, {same} already scan; "
        f"now {on} of {len(mine)} imported pieces open on the original")
    return 0


def load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {"pass": "night-r0", "jobs": {}, "skipped": {}, "failures_in_a_row": 0}


def save_state(state: dict) -> None:
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
    tmp.replace(STATE_FILE)


def until_time(text: str, started: float) -> float:
    h, m = (int(x) for x in text.split(":"))
    start = dt.datetime.fromtimestamp(started)
    end = start.replace(hour=h, minute=m, second=0, microsecond=0)
    if end <= start:
        end += dt.timedelta(days=1)
    return end.timestamp()


def owners_work(api: Api, piece: dict) -> str | None:
    """Why a piece must not be read again: the owner edited its current
    version or answered a doubt on it (plan, section 3, step 2)."""
    vid = piece.get("current_version_id")
    if not vid:
        return None
    v = api.get(f"/api/versions/{vid}")
    if (v.get("provenance") or {}).get("edited"):
        return "edited"
    if any(d.get("state") not in (None, "open") for d in v.get("doubts", [])):
        return "answered doubts"
    return None


def fetch(api: Api, state: dict, key: str, job: dict) -> None:
    rec = state["jobs"][key]
    vid = job.get("version_id")
    rec.update(state_now=job["state"], worker=job.get("worker_id"), finished=job.get("finished"),
               version=vid, error=(job.get("error") or "")[:300], attempts=job.get("attempts"))
    if job["state"] != "done" or not vid:
        return
    folder = SERVER_OUT / state["pass"] / key
    folder.mkdir(parents=True, exist_ok=True)
    version = api.get(f"/api/versions/{vid}")
    (folder / "version.json").write_text(json.dumps({
        "version": vid, "provenance": version.get("provenance"), "warnings": version.get("warnings"),
        "worker": job.get("worker_id"), "created": job.get("created"), "finished": job.get("finished"),
        "attempts": job.get("attempts"), "thorough": job.get("thorough")}, indent=1), encoding="utf-8")
    for name in ("score.musicxml", "doubts.json"):
        (folder / name).write_bytes(api.get(f"/api/versions/{vid}/files/{name}", raw=True))
    rec["fetched"] = str(folder)
    rec["sheeets"] = (version.get("provenance") or {}).get("sheeets")


def cmd_drive(args) -> int:
    api = Api()
    started = time.time()
    end = until_time(args.until, started)
    PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    state = load_state()
    state.update(driver_pid=os.getpid(), driver_started=time.strftime("%Y-%m-%d %H:%M:%S"),
                 until=dt.datetime.fromtimestamp(end).strftime("%Y-%m-%d %H:%M"), depth=args.depth,
                 stopped=None)
    save_state(state)
    man = manifest()
    log(f"driver {os.getpid()} up: depth {args.depth}, until {state['until']}, pass {state['pass']}")
    why_stop = None
    try:
        while True:
            if STOP_FILE.exists():
                why_stop = "PAUSE-SERVER"
                break
            if time.time() >= end:
                why_stop = f"the window ended ({args.until})"
                break
            pieces = api.get("/api/pieces")
            mine = imported(pieces)
            by_bk = {bk: sid for sid, bk in mine.items()}
            by_id = {p["id"]: p for p in pieces}
            ours = {rec["job"] for rec in state["jobs"].values()}
            active = [(p["id"], p["job"]) for p in pieces
                      if p.get("job") and p["job"]["state"] in ("queued", "running")]
            foreign = [j for _, j in active if j["id"] not in ours]
            # Our jobs: follow them to the end and fetch what they made.
            for key, rec in state["jobs"].items():
                if rec.get("state_now") in ("done", "failed") and (rec.get("fetched") or rec.get("state_now") == "failed"):
                    continue
                try:
                    job = api.get(f"/api/jobs/{rec['job']}")
                except urllib.error.HTTPError as exc:
                    log(f"{key}: job {rec['job']} not readable ({exc.code})")
                    continue
                was = rec.get("state_now")
                if job["state"] in ("done", "failed"):
                    fetch(api, state, key, job)
                    if was not in ("done", "failed"):
                        took = (job.get("finished") or time.time()) - rec["submitted"]
                        log(f"{key}: {job['state']} in {took / 60:.1f} min on worker {job.get('worker_id')}"
                            + (f" ({rec.get('error')})" if job["state"] == "failed" else ""))
                        state["failures_in_a_row"] = (state["failures_in_a_row"] + 1
                                                      if job["state"] == "failed" else 0)
                else:
                    rec["state_now"] = job["state"]
                    rec["worker"] = job.get("worker_id")
            save_state(state)
            if state["failures_in_a_row"] >= 3:
                why_stop = "three failed jobs in a row: look at the worker's log"
                break
            running_ours = sum(1 for rec in state["jobs"].values()
                               if rec.get("state_now") in ("queued", "running", None))
            if foreign:
                if state.get("waiting") != "foreign":
                    log(f"waiting: {len(foreign)} job(s) the campaign did not make are queued or running")
                state["waiting"] = "foreign"
                save_state(state)
            elif running_ours < args.depth:
                state["waiting"] = None
                todo = [(bk, mode) for bk, mode in order(man, set(mine.values()))
                        if f"{bk}{'-thorough' if mode == 'thorough' else ''}" not in state["jobs"]
                        and bk not in state["skipped"]]
                if args.no_thorough_after and time.strftime("%H:%M") >= args.no_thorough_after \
                        and time.strftime("%H:%M") < args.until:
                    todo = [t for t in todo if t[1] != "thorough"]
                busy = {rec["bk"] for rec in state["jobs"].values()
                        if rec.get("state_now") in ("queued", "running", None)}
                todo = [t for t in todo if t[0] not in busy]
                if not todo:
                    if running_ours == 0:
                        why_stop = "every piece of the pass has been read"
                        break
                else:
                    bk, mode = todo[0]
                    sid = by_bk[bk]
                    key = f"{bk}{'-thorough' if mode == 'thorough' else ''}"
                    why = owners_work(api, by_id[sid])
                    if why:
                        state["skipped"][bk] = why
                        log(f"{bk}: skipped, the owner's work is on it ({why})")
                    else:
                        try:
                            job = api.call("POST", f"/api/pieces/{sid}/rescan",
                                           {"thorough": True} if mode == "thorough" else {})["job"]
                        except urllib.error.HTTPError as exc:
                            if exc.code == 409:
                                log(f"{bk}: already queued on the server; waiting")
                                time.sleep(args.poll)
                                continue
                            raise
                        state["jobs"][key] = {"bk": bk, "piece": sid, "mode": mode, "job": job["id"],
                                              "submitted": time.time(), "state_now": job["state"],
                                              "pages": man[bk]["pages"]}
                        log(f"{key}: submitted ({man[bk]['pages']} page(s), {mode}), job {job['id']}")
                    save_state(state)
                    continue            # fill the next slot straight away
            time.sleep(args.poll)
    except Exception as exc:          # the log says why; the jobs on the server go on
        why_stop = f"error: {exc!r}"[:300]
        raise
    finally:
        state["stopped"] = f"{time.strftime('%Y-%m-%d %H:%M:%S')}: {why_stop}"
        save_state(state)
        log(f"driver stops: {why_stop}")
        PID_FILE.unlink(missing_ok=True)
    return 0


def alive(pid: int) -> bool:
    try:
        import psutil
        return psutil.pid_exists(pid) and "python" in psutil.Process(pid).name().lower()
    except Exception:
        return False


def cmd_start(args) -> int:
    if PID_FILE.exists() and alive(int(PID_FILE.read_text())):
        print(f"the driver is already running (pid {PID_FILE.read_text()})")
        return 1
    STOP_FILE.unlink(missing_ok=True)
    flags = 0
    if os.name == "nt":
        flags = (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
                 | 0x01000000)                  # CREATE_BREAKAWAY_FROM_JOB
    cmd = [sys.executable, "-I", str(Path(__file__).resolve()), "drive", "--depth", str(args.depth),
           "--until", args.until, "--no-thorough-after", args.no_thorough_after]
    out = open(LOG_FILE, "a", encoding="utf-8")
    try:
        p = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                             creationflags=flags, close_fds=True, cwd=str(CAMPAIGN))
    except OSError:
        p = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                             creationflags=flags & ~0x01000000, close_fds=True, cwd=str(CAMPAIGN))
    print(f"driver started, pid {p.pid}; log {LOG_FILE}")
    return 0


def summary() -> dict:
    state = load_state()
    jobs = state["jobs"].values()
    pid = int(PID_FILE.read_text()) if PID_FILE.exists() else None
    return {"pass": state.get("pass"), "pid": pid, "alive": bool(pid and alive(pid)),
            "until": state.get("until"), "stopped": state.get("stopped"),
            "submitted": len(state["jobs"]),
            "done": sum(1 for j in jobs if j.get("state_now") == "done"),
            "failed": sum(1 for j in jobs if j.get("state_now") == "failed"),
            "active": sum(1 for j in jobs if j.get("state_now") in ("queued", "running", None)),
            "thorough": sum(1 for j in jobs if j.get("mode") == "thorough"),
            "skipped": state.get("skipped", {}), "waiting": state.get("waiting"),
            "stop_file": STOP_FILE.exists(), "log": str(LOG_FILE)}


def cmd_status(args) -> int:
    print(json.dumps(summary(), indent=1))
    return 0


def cmd_stop(args) -> int:
    STOP_FILE.write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")
    print(f"wrote {STOP_FILE}: the driver submits nothing more and stops at its next look "
          "(jobs already on the server finish there)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    s = sub.add_parser("surface")
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--fresh", action="store_true", help="read each piece's settings again just before its PUT")
    for name in ("drive", "start"):
        d = sub.add_parser(name)
        d.add_argument("--depth", type=int, default=2)
        d.add_argument("--until", default="07:30")
        d.add_argument("--no-thorough-after", default="05:30",
                       help="submit no thorough job after this time (about 40 min each on pancake)")
        d.add_argument("--poll", type=int, default=60)
    sub.add_parser("status")
    sub.add_parser("stop")
    args = ap.parse_args(argv)
    return {"list": cmd_list, "surface": cmd_surface, "drive": cmd_drive, "start": cmd_start,
            "status": cmd_status, "stop": cmd_stop}[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
