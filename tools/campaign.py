"""Pause, resume and watch the reading campaign's local work.

Plan: `docs/superpowers/plans/2026-12-09-reading-campaign.md`, sections 5 and 6.

    python -I tools/campaign.py run NAME -- COMMAND...   # start a reading detached, remembered for resume
    python -I tools/campaign.py pause                    # stop every local reading now (PAUSE.cmd)
    python -I tools/campaign.py resume                   # start again what pause stopped (RESUME.cmd)
    python -I tools/campaign.py status                   # memory, disk, orphans, logs, the server driver
    python -I tools/campaign.py server-stop              # stop the server driver (pause leaves it running)
    python -I tools/campaign.py note TEXT                # one line in the ledger, with the time

`pause` stops: the process trees in `pids\\`, the backup-set chain (`chain.pid`), and any `python`,
`java`, `copisteria*` or `tesseract` whose command line names `D:\\sheeets-work` (never the server
driver).  Every piece cut off mid-read loses its outputs and the files its run wrote into its work
folder, so a page cache cut off mid-write is never reused; a piece being read for the first time loses
its whole work folder.  Only that piece is read again.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
CAMPAIGN = Path(os.environ.get("SHEEETS_CAMPAIGN", r"D:\sheeets-work\campaign"))
WORK_ROOT = Path(r"D:\sheeets-work")
CHECKOUT = Path(r"C:\Users\spill\Code\Sheeets")
PAUSE = CAMPAIGN / "PAUSE"
PIDS = CAMPAIGN / "pids"
LOGS = CAMPAIGN / "logs"
QUEUE = CAMPAIGN / "queue.json"
INFLIGHT = CAMPAIGN / "inflight"
PAUSED = CAMPAIGN / "paused.json"
LEDGER = CAMPAIGN / "ledger.md"
CHAIN_PID = WORK_ROOT / "backup-set" / "chain.pid"
CHAIN_SCRIPT = WORK_ROOT / "backup-set" / "scripts" / "chain.ps1"
SCRATCH_TMP = Path(r"D:\sheeets-scratch\tmp")
C_GATE_GB = 8.0
COMMIT_GATE_GB = 12.0
STALL_MINUTES = 20
NAMES = ("python", "java", "copisteria", "tesseract")
STARVED = ("STARVED", "WinError 1455", "paging file is too small", "Errno 28",
           "No space left on device", "OutOfMemoryError")

DETACHED = 0x00000008 | 0x00000200       # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
BREAKAWAY = 0x01000000                   # CREATE_BREAKAWAY_FROM_JOB


def psutil():
    import psutil as p
    return p


# ------------------------------------------------------------- helpers

def note(text: str) -> None:
    with open(LEDGER, "a", encoding="utf-8") as fh:
        fh.write(f"- {time.strftime('%H:%M')} {time.strftime('%Y-%m-%d')}: {text}\n")


def room() -> dict:
    """Commit free, C: and D: free, the paging file's size, in GB."""
    out = {"c_free": shutil.disk_usage("C:\\").free / 2**30, "d_free": shutil.disk_usage("D:\\").free / 2**30}
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong),
                    ("total_phys", ctypes.c_ulonglong), ("avail_phys", ctypes.c_ulonglong),
                    ("total_page", ctypes.c_ulonglong), ("avail_page", ctypes.c_ulonglong),
                    ("total_virtual", ctypes.c_ulonglong), ("avail_virtual", ctypes.c_ulonglong),
                    ("extended", ctypes.c_ulonglong)]

    s = Status()
    s.length = ctypes.sizeof(Status)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
    out.update(commit_free=s.avail_page / 2**30, commit_total=s.total_page / 2**30,
               phys_free=s.avail_phys / 2**30)
    try:
        out["pagefile"] = os.path.getsize(r"C:\pagefile.sys") / 2**30
    except OSError:
        out["pagefile"] = None
    return out


def cmdline(proc) -> str:
    try:
        return " ".join(proc.cmdline())
    except Exception:
        return ""


def server_driver_pid() -> int | None:
    f = CAMPAIGN / "server-driver.pid"
    try:
        return int(f.read_text().strip())
    except (OSError, ValueError):
        return None


def protected() -> set[int]:
    """This process, its parents, and the server driver: never stopped by pause."""
    ps = psutil()
    keep = {os.getpid()}
    try:
        keep |= {p.pid for p in ps.Process(os.getpid()).parents()}
    except Exception:
        pass
    sd = server_driver_pid()
    if sd:
        keep.add(sd)
    return keep


def ours(proc) -> bool:
    """A reading of the campaign's: a python, java, copisteria or tesseract
    process whose command line names the work folder (not the server driver)."""
    try:
        name = proc.name().lower()
    except Exception:
        return False
    if not any(name.startswith(n) for n in NAMES):
        return False
    line = cmdline(proc).lower()
    return "d:\\sheeets-work" in line.replace("/", "\\") and "campaign_server" not in line


def tree(pid: int) -> list:
    ps = psutil()
    try:
        root = ps.Process(pid)
        return [root] + root.children(recursive=True)
    except Exception:
        return []


def in_flight() -> list[dict]:
    """Pieces being read now: the records `backup_set.py read` keeps in
    `inflight\\`, and any `read-one` process (the backup-set chain's code is
    older and keeps no record), by its --out and --work."""
    out = []
    if INFLIGHT.exists():
        for f in INFLIGHT.glob("*.json"):
            try:
                rec = json.loads(f.read_text(encoding="utf-8"))
                rec["record"] = str(f)
                out.append(rec)
            except (OSError, ValueError):
                pass
    seen = {Path(r["out"]).resolve() for r in out if r.get("out")}
    for proc in psutil().process_iter():
        line = cmdline(proc)
        if " read-one " not in f" {line} ":
            continue
        m_out = re.search(r"--out\s+(\S+)", line)
        m_work = re.search(r"--work\s+(\S+)", line)
        if not m_out or not m_work or Path(m_out.group(1)).resolve() in seen:
            continue
        try:
            started = proc.create_time()
        except Exception:
            started = time.time()
        out.append({"out": m_out.group(1), "work": m_work.group(1), "started": started,
                    "fresh": None, "pid": proc.pid})
        seen.add(Path(m_out.group(1)).resolve())
    return out


def discard(rec: dict) -> str:
    """A piece cut off mid-read: its outputs go, and what its run wrote into
    the work folder; a first reading's whole work folder goes."""
    out = Path(rec["out"])
    for name in (out.name, out.with_suffix(".doubts.json").name, out.with_suffix(".time.json").name):
        (out.parent / name).unlink(missing_ok=True)
    work = Path(rec["work"])
    removed = 0
    if work.exists():
        fresh = rec.get("fresh")
        if fresh is None:
            # No record of what was there before (the chain's own code): a
            # first reading, whose whole folder is from this run.
            fresh = True
        if fresh:
            shutil.rmtree(work, ignore_errors=True)
            removed = -1
        else:
            since = float(rec["started"]) - 2
            for f in sorted(work.rglob("*"), reverse=True):
                try:
                    if f.is_file() and f.stat().st_mtime >= since:
                        f.unlink()
                        removed += 1
                except OSError:
                    pass
    if rec.get("record"):
        Path(rec["record"]).unlink(missing_ok=True)
    what = "whole work folder" if removed == -1 else f"{removed} file(s) written by the run"
    return f"{out.parent.name}: outputs and {what} discarded ({work})"


def kill(procs: list) -> list[str]:
    ps = psutil()
    said = []
    for p in procs:
        try:
            said.append(f"{p.pid} {p.name()}")
            p.kill()
        except Exception:
            pass
    ps.wait_procs([p for p in procs], timeout=15)
    return said


# ------------------------------------------------------------- commands

def cmd_run(args) -> int:
    """Start a command detached (it outlives the shell that started it),
    log in `logs\\NAME.log`, pid in `pids\\NAME.pid`, remembered in
    `queue.json` so resume can start it again."""
    if PAUSE.exists():
        print(f"{PAUSE} exists: the campaign is paused; resume first")
        return 1
    command = list(args.command)
    # argparse hands everything after the name over, options included:
    # what comes before "--" are run's own options.
    if "--" in command:
        cut = command.index("--")
        own, command = command[:cut], command[cut + 1:]
        if "--cwd" in own:
            args.cwd = own[own.index("--cwd") + 1]
    queue = load_queue()
    queue[args.name] = {"cmd": command, "cwd": args.cwd or os.getcwd(), "finished": False,
                        "log": str(LOGS / f"{args.name}.log"), "added": time.strftime("%Y-%m-%d %H:%M:%S")}
    save_queue(queue)
    return start(args.name, queue[args.name])


def load_queue() -> dict:
    return json.loads(QUEUE.read_text(encoding="utf-8")) if QUEUE.exists() else {}


def save_queue(q: dict) -> None:
    QUEUE.parent.mkdir(parents=True, exist_ok=True)
    tmp = QUEUE.with_suffix(".tmp")
    tmp.write_text(json.dumps(q, indent=1), encoding="utf-8")
    tmp.replace(QUEUE)


def env_for_readings() -> dict:
    SCRATCH_TMP.mkdir(parents=True, exist_ok=True)
    return dict(os.environ, TMP=str(SCRATCH_TMP), TEMP=str(SCRATCH_TMP), PYTHONUNBUFFERED="1")


def start(name: str, entry: dict) -> int:
    PIDS.mkdir(parents=True, exist_ok=True)
    LOGS.mkdir(parents=True, exist_ok=True)
    wrap = [sys.executable, "-I", str(Path(__file__).resolve()), "_wrap", name]
    log = open(entry["log"], "a", encoding="utf-8")
    log.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} started: {' '.join(entry['cmd'])}\n")
    log.flush()
    kw = dict(stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, cwd=entry["cwd"],
              env=env_for_readings(), close_fds=True)
    try:
        p = subprocess.Popen(wrap, creationflags=DETACHED | BREAKAWAY, **kw)
    except OSError:
        p = subprocess.Popen(wrap, creationflags=DETACHED, **kw)
    (PIDS / f"{name}.pid").write_text(str(p.pid), encoding="utf-8")
    print(f"{name}: started, pid {p.pid}, log {entry['log']}")
    return 0


def cmd_wrap(args) -> int:
    """The detached side of `run`: run the command, and mark it finished
    when it ends by itself with code 0 (not when pause stopped it)."""
    entry = load_queue()[args.name]
    code = subprocess.call(entry["cmd"], cwd=entry["cwd"])
    print(f"=== {time.strftime('%Y-%m-%d %H:%M:%S')} exit {code}", flush=True)
    if code == 0 and not PAUSE.exists():
        q = load_queue()
        if args.name in q:
            q[args.name]["finished"] = True
            q[args.name]["ended"] = time.strftime("%Y-%m-%d %H:%M:%S")
            save_queue(q)
    (PIDS / f"{args.name}.pid").unlink(missing_ok=True)
    return code


def cmd_pause(args) -> int:
    """`--only NAME` stops that one entry of the queue and nothing else (no
    chain, no sweep of the work folder's processes): the same code, for a
    test that must not touch the readings that are running.  It leaves no
    `PAUSE` file: every other `read` loop stops at that file before its next
    piece (round 7 stopped one entry this way, and the file it left held up
    the owner set's reading for half a minute until it was deleted)."""
    ps = psutil()
    if not args.dry_run and not args.only:
        PAUSE.write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")
    keep = protected()
    flying = in_flight()               # before anything is killed: the read-one command lines
    victims: dict[int, object] = {}
    chain_running = False
    roots = []
    pid_files = ([PIDS / f"{args.only}.pid"] if args.only else
                 list(PIDS.glob("*.pid")) if PIDS.exists() else [])
    for f in pid_files:
        try:
            roots.append(int(f.read_text().strip()))
        except (OSError, ValueError):
            pass
    if CHAIN_PID.exists() and not args.only:
        try:
            cp = int(CHAIN_PID.read_text().strip())
            if ps.pid_exists(cp):
                chain_running = True
                roots.append(cp)
        except ValueError:
            pass
    for pid in roots:
        for p in tree(pid):
            victims[p.pid] = p
    if not args.only:
        for p in ps.process_iter():
            if p.pid not in victims and ours(p):
                for q in tree(p.pid):
                    victims[q.pid] = q
    for pid in list(victims):
        if pid in keep:
            victims.pop(pid)
    if args.only:
        # only the pieces this entry's processes were reading
        flying = [rec for rec in flying if rec.get("pid") in victims]
    if args.dry_run:
        names: dict[str, int] = {}
        for p in victims.values():
            try:
                names[p.name()] = names.get(p.name(), 0) + 1
            except Exception:
                pass
        sd = server_driver_pid()
        print(f"would stop {len(victims)} process(es) {names}"
              + (" (the backup-set chain among them)" if chain_running else ""))
        print(f"the server driver (pid {sd}) is {'among them: WRONG' if sd in victims else 'left alone'}")
        for rec in flying:
            print(f"  would discard {Path(rec['out']).parent} "
                  f"({'whole work folder' if rec.get('fresh') in (None, True) else 'files written since it began'})")
        return 0
    stopped = kill(list(victims.values()))
    for f in pid_files:
        f.unlink(missing_ok=True)
    said = [discard(rec) for rec in flying]
    PAUSED.write_text(json.dumps({"paused": time.strftime("%Y-%m-%d %H:%M:%S"),
                                  "chain_was_running": chain_running,
                                  "stopped": stopped, "discarded": said}, indent=1), encoding="utf-8")
    r = room()
    print(f"paused at {time.strftime('%H:%M:%S')}: {len(stopped)} process(es) stopped"
          + (" (the backup-set chain among them)" if chain_running else ""))
    for s in said:
        print("  " + s)
    print(f"commit free {r['commit_free']:.1f} GB, C: {r['c_free']:.1f} GB free, D: {r['d_free']:.0f} GB free")
    print("the server driver keeps running (campaign.py server-stop stops it)")
    note(f"PAUSE: {len(stopped)} processes stopped, {len(said)} piece(s) cut off and discarded"
         + (", backup chain stopped" if chain_running else ""))
    return 0


def cmd_resume(args) -> int:
    if not PAUSE.exists():
        print("not paused")
    PAUSE.unlink(missing_ok=True)
    paused = json.loads(PAUSED.read_text(encoding="utf-8")) if PAUSED.exists() else {}
    started = []
    for name, entry in load_queue().items():
        if entry.get("finished") or (args.only and name != args.only):
            continue
        pidf = PIDS / f"{name}.pid"
        if pidf.exists():
            try:
                if psutil().pid_exists(int(pidf.read_text())):
                    continue
            except ValueError:
                pass
        start(name, entry)
        started.append(name)
    if paused.get("chain_was_running") and CHAIN_SCRIPT.exists() and not args.only:
        flags = DETACHED
        p = subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(CHAIN_SCRIPT)],
                             creationflags=flags | BREAKAWAY, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True,
                             env=env_for_readings())
        CHAIN_PID.write_text(str(p.pid), encoding="ascii")
        started.append(f"backup-set chain (pid {p.pid})")
    print(f"resumed: {', '.join(started) or 'nothing was waiting'}")
    note(f"RESUME: {', '.join(started) or 'nothing'}")
    return 0


def cmd_status(args) -> int:
    ps = psutil()
    r = room()
    alarms = []
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {'PAUSED' if PAUSE.exists() else 'running'}")
    print(f"commit free {r['commit_free']:.1f} of {r['commit_total']:.0f} GB, physical free {r['phys_free']:.1f} GB, "
          f"C: {r['c_free']:.1f} GB free, D: {r['d_free']:.0f} GB free, pagefile "
          f"{r['pagefile'] if r['pagefile'] is None else round(r['pagefile'], 1)} GB")
    if r["commit_free"] < COMMIT_GATE_GB:
        alarms.append(f"commit free under {COMMIT_GATE_GB:g} GB")
    if r["c_free"] < C_GATE_GB:
        alarms.append(f"C: under {C_GATE_GB:g} GB free")
    # what runs
    queue = load_queue()
    for name, entry in queue.items():
        pidf = PIDS / f"{name}.pid"
        pid = int(pidf.read_text()) if pidf.exists() else None
        live = bool(pid and ps.pid_exists(pid))
        state = "finished" if entry.get("finished") else ("running" if live else "stopped")
        log = Path(entry["log"])
        age = (time.time() - log.stat().st_mtime) / 60 if log.exists() else None
        print(f"  {name}: {state}" + (f", pid {pid}" if live else "")
              + (f", log quiet {age:.0f} min" if age is not None and state == "running" else ""))
    chain = int(CHAIN_PID.read_text().strip()) if CHAIN_PID.exists() else None
    print(f"  backup-set chain: {'running, pid %d' % chain if chain and ps.pid_exists(chain) else 'not running'}")
    # pieces in flight and stalled logs
    for rec in in_flight():
        log = Path(rec["out"]).parent / "log.txt"
        quiet = (time.time() - log.stat().st_mtime) / 60 if log.exists() else None
        took = (time.time() - float(rec["started"])) / 60
        line = f"  in flight: {Path(rec['out']).parent} ({took:.0f} min" + (
            f", log quiet {quiet:.0f} min)" if quiet is not None else ")")
        print(line)
        if quiet is not None and quiet > STALL_MINUTES:
            alarms.append(f"stalled: {Path(rec['out']).parent} log quiet {quiet:.0f} min")
    # orphans
    procs = list(ps.process_iter(["pid", "ppid", "name", "create_time"]))
    live = {p.info["pid"] for p in procs}
    spawn = [p for p in procs if (p.info["name"] or "").lower().startswith("python")
             and "multiprocessing.spawn" in cmdline(p) and p.info["ppid"] not in live]
    # Audiveris's Java (another program's JVM, a build daemon, is not ours)
    javas = [p for p in procs if (p.info["name"] or "").lower().startswith("java")
             and p.info["ppid"] not in live
             and "audiveris" in cmdline(p).lower()]
    stuck = []
    for p in procs:
        if (p.info["name"] or "").lower().startswith("tesseract") and time.time() - p.info["create_time"] > 600:
            try:
                if p.cpu_percent(interval=0.5) == 0.0:
                    stuck.append(p)
            except Exception:
                pass
    readers = [p for p in procs if ours(p)]
    print(f"  readers (python/java/copisteria/tesseract naming D:\\sheeets-work): {len(readers)}")
    if spawn:
        mem = sum(p.memory_info().private for p in spawn if p.is_running()) / 2**30
        alarms.append(f"{len(spawn)} orphan multiprocessing workers ({mem:.1f} GB): pids "
                      + " ".join(str(p.pid) for p in spawn[:12]))
    if javas:
        alarms.append(f"{len(javas)} java with no live parent: " + " ".join(str(p.pid) for p in javas[:12]))
    # Those hung before the campaign began are known (a reboot is the only
    # cure); only new ones are an alarm.
    known_file = CAMPAIGN / "known-stuck-tesseract.json"
    known = set(json.loads(known_file.read_text())) if known_file.exists() else None
    if known is None:
        known = {p.pid for p in stuck}
        known_file.write_text(json.dumps(sorted(known)))
    new = [p for p in stuck if p.pid not in known]
    print(f"  tesseract hung at 0% CPU: {len(stuck)} ({len(stuck) - len(new)} known from before)")
    if new:
        alarms.append(f"{len(new)} new tesseract at 0% CPU for over 10 min (only a reboot frees them; "
                      f"stop the readings before memory runs out): " + " ".join(str(p.pid) for p in new))
    # Java crashes, sidecars with Errno, starved logs
    since = float((CAMPAIGN / "started").read_text()) if (CAMPAIGN / "started").exists() else time.time() - 86400
    hs = []
    for root in (CHECKOUT, WORK_ROOT):
        for f in root.rglob("hs_err_pid*.log"):
            try:
                if f.stat().st_mtime >= since:
                    hs.append(str(f))
            except OSError:
                pass
    if hs:
        alarms.append(f"{len(hs)} hs_err file(s) since the campaign began: {hs[:4]}")
    errno, starved = [], []
    for side in WORK_ROOT.glob("*"):
        if not side.is_dir() or side.name in ("backup-set-code", "snap", "campaign"):
            continue
        sidecars = side.rglob("*.doubts.json") if side.name == "eng" else side.glob("read*/*/reading.doubts.json")
        for f in sidecars:
            try:
                if f.stat().st_mtime < since:
                    continue
                warnings = json.loads(f.read_text(encoding="utf-8")).get("warnings", [])
            except (OSError, ValueError):
                continue
            if any("Errno" in w for w in warnings):
                errno.append(str(f))
    for f in list(LOGS.glob("*.log")) + list((WORK_ROOT / "backup-set").glob("*.log")):
        try:
            if f.stat().st_mtime >= since and any(m in f.read_text(encoding="utf-8", errors="replace")
                                                  for m in STARVED):
                starved.append(str(f))
        except OSError:
            pass
    if errno:
        alarms.append(f"{len(errno)} sidecar(s) with Errno in their warnings: {errno[:4]}")
    if starved:
        alarms.append(f"{len(starved)} log(s) with a STARVED marker: {starved[:4]}")
    # GPU
    try:
        gpu = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total,utilization.gpu",
                              "--format=csv,noheader"], capture_output=True, text=True, timeout=20).stdout.strip()
        print(f"  GPU: {gpu}")
    except Exception:
        print("  GPU: nvidia-smi not answering")
    # the server driver
    try:
        sys.path.insert(0, str(HERE))
        import campaign_server
        s = campaign_server.summary()
        print(f"  server driver: {'running' if s['alive'] else 'not running'}"
              + (f", pid {s['pid']}" if s['alive'] else "")
              + f"; submitted {s['submitted']}, done {s['done']}, failed {s['failed']}, active {s['active']}"
              + (f", waiting for the owner's job" if s.get("waiting") == "foreign" else "")
              + (f"; stopped {s['stopped']}" if s.get("stopped") and not s['alive'] else "")
              + (f"; skipped {s['skipped']}" if s['skipped'] else ""))
        if not s["alive"] and not s.get("stopped") and s["submitted"]:
            alarms.append("the server driver is not running and did not say why")
    except Exception as exc:
        print(f"  server driver: not read ({exc!r})")
    if alarms:
        print("ALARMS:")
        for a in alarms:
            print("  ! " + a)
    else:
        print("no alarms")
    return 1 if alarms and args.strict else 0


def cmd_server_stop(args) -> int:
    sys.path.insert(0, str(HERE))
    import campaign_server
    return campaign_server.cmd_stop(args)


def cmd_note(args) -> int:
    note(" ".join(args.text))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("name")
    r.add_argument("--cwd", default="")
    r.add_argument("command", nargs=argparse.REMAINDER)
    w = sub.add_parser("_wrap")
    w.add_argument("name")
    for name in ("pause", "resume"):
        pr = sub.add_parser(name)
        pr.add_argument("--only", default="", help="one entry of the queue (a test); nothing else")
        if name == "pause":
            pr.add_argument("--dry-run", action="store_true", help="say what would be stopped; stop nothing")
    s = sub.add_parser("status")
    s.add_argument("--strict", action="store_true", help="exit 1 when there is an alarm")
    sub.add_parser("server-stop")
    n = sub.add_parser("note")
    n.add_argument("text", nargs="+")
    args = ap.parse_args(argv)
    return {"run": cmd_run, "_wrap": cmd_wrap, "pause": cmd_pause, "resume": cmd_resume,
            "status": cmd_status, "server-stop": cmd_server_stop, "note": cmd_note}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
