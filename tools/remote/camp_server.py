"""The campaign's side on a server: runs inside the `sheeets-camp` container.

`camp.py` on the PC puts this file at /camp/bin/camp_server.py and calls it;
it can also be called by hand inside the container:

    python /camp/bin/camp_server.py read  --snap SNAP --tag TAG [--groups drawn,scans] [--only bk-001,bk-002]
    python /camp/bin/camp_server.py score --tag TAG [--groups ...]
    python /camp/bin/camp_server.py compare TAG_BEFORE TAG_AFTER [--groups ...] [--list 10]
    python /camp/bin/camp_server.py test  --snap SNAP [-n 24] [pytest args...]
    python /camp/bin/camp_server.py status [TAG]

Layout of the volume (/camp):

    sets/<set>/                pristine: manifest.json, pdf/, work/ (cached engine readings), never written by a run
    snap/<snap>/               frozen code: src, tools, tests, pyproject.toml...; b5eed51 is the frozen scorer
    runs/<tag>/<set>/          one reading: manifest.json, pdf -> sets, work/ (a private copy), read/<id>/...
    runs/<tag>/scores/<group>.json, runs/<tag>/meta.json, runs/<tag>/logs/, runs/<tag>/copisteria-calls.log
    jobs/<id>.log, <id>.exit   what camp.py started detached

A run copies the work folders of the pieces it reads, because a reading
rewrites files in them (score.musicxml, as-compared.musicxml...) and two
rounds reading one piece at once must not share them.  Standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

CAMP = Path(os.environ.get("CAMP", "/camp"))
SCORER = CAMP / "snap" / "b5eed51"
PY = "/opt/sheeets/bin/python"

# group: (set, classes, how it is scored, the set whose pdf holds the drawing to score against)
GROUPS = {
    "drawn": ("backup-set", "drawn,font-drawn", "score", "backup-set"),
    "scans": ("backup-set", "scan", "robust", None),
    "rclean": ("raster-clean", "drawn,font-drawn", "score", "backup-set"),
    "rscan": ("raster-scan", "drawn,font-drawn", "score", "backup-set"),
    "owner": ("owner-set", "drawn,font-drawn", "score", "owner-set"),
    "server": ("server-set", "drawn,font-drawn", "score", "server-set"),
    "server-scans": ("server-set", "scan,mixed", "robust", None),
}
FINDING = ["drawn", "scans", "rclean", "rscan", "owner"]
ALIASES = {"finding": FINDING, "all": FINDING + ["server", "server-scans"],
           "server-all": ["server", "server-scans"]}


def groups_of(text: str) -> list[str]:
    out: list[str] = []
    for g in (t.strip() for t in text.split(",") if t.strip()):
        for name in ALIASES.get(g, [g]):
            if name not in GROUPS:
                sys.exit(f"unknown group {name}; groups: {', '.join(GROUPS)}; aliases: {', '.join(ALIASES)}")
            if name not in out:
                out.append(name)
    return out


def chosen(set_name: str, classes: str, only: str) -> list[dict]:
    man = json.loads((CAMP / "sets" / set_name / "manifest.json").read_text(encoding="utf-8"))["pieces"]
    wanted = set(classes.split(","))
    names = {n.strip() for n in only.split(",") if n.strip()}
    return [p for p in man if p["side"] == "finding" and p["klass"] in wanted
            and (not names or p["id"] in names)]


def log(msg: str) -> None:
    print(f"{time.strftime('%H:%M:%S')} {msg}", flush=True)


def meta_update(tag: str, **kw) -> None:
    """Under a lock: two jobs of one tag (one per group set) write it."""
    import fcntl

    path = CAMP / "runs" / tag / "meta.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_suffix(".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        meta = json.loads(path.read_text()) if path.exists() else {}
        meta.update(kw)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(meta, indent=1))
        tmp.replace(path)


def device() -> str:
    return os.environ.get("COPISTERIA_DEVICE", "cpu") or "cpu"


# ------------------------------------------------------------------ read

def prepare(tag: str, set_name: str, pieces: list[dict]) -> Path:
    """The run's copy of a set: manifest, pdf linked, the chosen pieces' work copied."""
    src, root = CAMP / "sets" / set_name, CAMP / "runs" / tag / set_name
    root.mkdir(parents=True, exist_ok=True)
    if not (root / "manifest.json").exists():
        shutil.copy2(src / "manifest.json", root / "manifest.json")
    for name in ("pdf", "names.json"):
        if (src / name).exists() and not (root / name).exists():
            (root / name).symlink_to(src / name)
    (root / "work").mkdir(exist_ok=True)
    for p in pieces:
        have, want = src / "work" / p["id"], root / "work" / p["id"]
        if have.exists() and not want.exists():
            subprocess.run(["cp", "-a", str(have), str(want)], check=True)
    return root


def cmd_read(a) -> int:
    snap = CAMP / "snap" / a.snap
    if not (snap / "tools" / "backup_set.py").exists():
        sys.exit(f"no snapshot {a.snap} (camp.py push first)")
    run = CAMP / "runs" / a.tag
    (run / "logs").mkdir(parents=True, exist_ok=True)
    meta_path = run / "meta.json"
    if meta_path.exists():
        old = json.loads(meta_path.read_text())
        if old.get("snap") != a.snap:
            sys.exit(f"run {a.tag} was read with snapshot {old.get('snap')}, not {a.snap}: use another tag")
    meta_update(a.tag, snap=a.snap, host=os.environ.get("CAMP_HOST", socket.gethostname()), device=device(),
                image=os.environ.get("CAMP_IMAGE", ""), parallel=a.parallel, jobs=a.jobs)
    env = dict(os.environ, SHEEETS_CAMPAIGN=str(run / "campaign"), SHEEETS_SCRATCH_TMP=f"/camp/tmp/{a.tag}",
               # tesseract takes every core per call otherwise: load 45 on fridge's 6 with 4 pieces
               OMP_THREAD_LIMIT=os.environ.get("OMP_THREAD_LIMIT", "1"))
    Path(f"/camp/tmp/{a.tag}").mkdir(parents=True, exist_ok=True)
    # One pool over every group's pieces, the most pages first: backup_set's
    # own loop goes smallest first, so a set's largest piece kept the next set
    # waiting with most of the pool idle (bk-071 alone for half an hour).
    tasks, roots, began = [], {}, time.time()
    for g in groups_of(a.groups):
        set_name, classes, _, _ = GROUPS[g]
        if not (CAMP / "sets" / set_name / "manifest.json").exists():
            log(f"{g}: no set {set_name} on this server, skipped")
            continue
        pieces = chosen(set_name, classes, a.only)
        if not pieces:
            continue
        roots[g] = prepare(a.tag, set_name, pieces)
        tasks += [(g, p) for p in pieces]
        log(f"{g}: {len(pieces)} piece(s) of {set_name}")
    tasks.sort(key=lambda t: -t[1]["pages"])
    log(f"{len(tasks)} piece(s), {a.parallel} at a time, the most pages first")
    codes: dict[str, list[int]] = {g: [] for g in roots}

    def one(task) -> None:
        g, p = task
        set_name, classes, _, _ = GROUPS[g]
        cmd = [PY, "-I", str(snap / "tools" / "backup_set.py"), "read", "--set", str(roots[g]), "--side",
               "finding", "--classes", classes, "--into", "read", "--parallel", "1", "--jobs", str(a.jobs),
               "--copisteria", "/camp/bin/copisteria-logged", "--timeout", str(a.timeout), "--only", p["id"]]
        if a.again:
            cmd += ["--again"]
        calls = run / f"copisteria-calls-{g}.log"
        done = subprocess.run(cmd, env=dict(env, CAMP_CALLS=str(calls)), capture_output=True, text=True)
        said = (done.stdout + done.stderr).strip()
        if said:
            print(f"{g} {said}", flush=True)
        codes[g].append(done.returncode)

    with ThreadPoolExecutor(a.parallel) as pool:
        list(pool.map(one, tasks))
    for g in roots:
        calls = run / f"copisteria-calls-{g}.log"
        n = len(calls.read_text().splitlines()) if calls.exists() else 0
        meta_update(a.tag, **{f"read_{g}": {"seconds": round(time.time() - began), "pieces": len(codes[g]),
                                            "exit": max(codes[g] or [0]), "only": a.only, "device": device(),
                                            "host": os.environ.get("CAMP_HOST", ""), "copisteria_calls": n}})
        log(f"{g}: {len(codes[g])} piece(s); Copisteria run {n} time(s) on {device()} (0: every engine reading "
            f"came from the cache)")
    log(f"read in {time.time() - began:.0f} s")
    if a.score:
        return cmd_score(a)
    return 0


# ------------------------------------------------------------------ score

TOTALS = ("measures", "on_drawn_pages", "agrees", "differs", "unchecked", "not_lined_up",
          "notes_drawn", "notes_in_agreeing_bars", "open_doubts")
ROBUST = ("pages", "measures", "open_doubts", "pages_failed", "missing_bars", "bar_count", "bars_short")


def view_of(tag: str, set_name: str, drawing: str) -> Path:
    """The folder the frozen scorer reads: pdf = the drawing (for a picture
    set, the backup set's own PDF), work and read = the run's."""
    root = CAMP / "runs" / tag / set_name
    if drawing == set_name:
        return root
    view = root / "view"
    view.mkdir(exist_ok=True)
    for name, target in (("manifest.json", root / "manifest.json"), ("pdf", CAMP / "sets" / drawing / "pdf"),
                         ("work", root / "work"), ("read", root / "read")):
        if not (view / name).exists():
            (view / name).symlink_to(target)
    return view


def cmd_score(a) -> int:
    run = CAMP / "runs" / a.tag
    (run / "scores").mkdir(parents=True, exist_ok=True)
    for g in groups_of(a.groups):
        set_name, classes, how, drawing = GROUPS[g]
        root = run / set_name
        if not (root / "read").exists():
            continue
        pieces = [p["id"] for p in chosen(set_name, classes, a.only)
                  if (root / "read" / p["id"] / "reading.time.json").exists()]
        if not pieces:
            continue
        where = view_of(a.tag, set_name, drawing) if how == "score" else root
        t = time.time()
        chunks = [pieces[k::a.parallel] for k in range(min(a.parallel, len(pieces)))]

        def one(k: int) -> list:
            sub = f"{g}-c{k}"
            cmd = [PY, "-I", str(SCORER / "tools" / "backup_set.py"), how, "--set", str(where), "--side", "finding",
                   "--classes", classes, "--read", "read", "--tag", sub, "--only", ",".join(chunks[k])]
            with open(run / "logs" / f"score-{sub}.log", "w") as out:
                subprocess.call(cmd, stdout=out, stderr=subprocess.STDOUT)
            name = f"{sub}-robust-finding.json" if how == "robust" else f"{sub}-finding.json"
            f = where / "scores" / name
            rows = json.loads(f.read_text()) if f.exists() else []
            f.unlink(missing_ok=True)
            return rows

        with ThreadPoolExecutor(len(chunks)) as pool:
            rows = [r for part in pool.map(one, range(len(chunks))) for r in part]
        rows.sort(key=lambda r: r["id"])
        (run / "scores" / f"{g}.json").write_text(json.dumps(rows, indent=1))
        log(f"{g}: scored {len(rows)} piece(s) in {time.time() - t:.0f} s: {totals_line(rows, how)}")
    return 0


def totals(rows: list[dict], how: str) -> dict:
    good = [r for r in rows if not r.get("failed") and not r.get("crashed")]
    keys = ROBUST if how == "robust" else TOTALS
    out = {k: sum(max(0, r.get(k) or 0) for r in good) for k in keys}
    out["pieces"] = len(rows)
    out["no_reading"] = len(rows) - len(good)
    if how != "robust":
        out["heads_on_heads"] = sum(r.get("heads_on_reading_heads") or 0 for r in good)
        out["heads_printed"] = sum(r.get("heads_printed") or 0 for r in good)
    return out


def totals_line(rows: list[dict], how: str) -> str:
    return ", ".join(f"{k} {v}" for k, v in totals(rows, how).items())


def cmd_compare(a) -> int:
    worst = 0
    for g in groups_of(a.groups):
        how = GROUPS[g][2]
        before = CAMP / "runs" / a.before / "scores" / f"{g}.json"
        after = CAMP / "runs" / a.after / "scores" / f"{g}.json"
        if not before.exists() or not after.exists():
            continue
        mb, ma = (json.loads((CAMP / "runs" / t / "meta.json").read_text()) for t in (a.before, a.after))
        rb_, ra_ = mb.get(f"read_{g}") or {}, ma.get(f"read_{g}") or {}
        print(f"===== {g}: {a.before} ({mb.get('snap')}, {rb_.get('copisteria_calls')} fresh Copisteria calls on "
              f"{rb_.get('device')}) -> {a.after} ({ma.get('snap')}, {ra_.get('copisteria_calls')} on "
              f"{ra_.get('device')})", flush=True)
        if rb_.get("device") != ra_.get("device") and (rb_.get("copisteria_calls") or ra_.get("copisteria_calls")):
            print("!!!!! NOT COMPARABLE: fresh Copisteria readings on different devices; read both on one host")
            worst = 2
            continue
        if ra_.get("copisteria_calls") and not rb_.get("copisteria_calls"):
            print("!!!!! note: the after-reading ran Copisteria afresh where the before-reading used the cache "
                  "(read on the PC's RTX 3080): a GPU-vs-GPU difference of a few notes may be in these figures")
        rb, ra = json.loads(before.read_text()), json.loads(after.read_text())
        ids = {r["id"] for r in ra} & {r["id"] for r in rb}
        rb, ra = [r for r in rb if r["id"] in ids], [r for r in ra if r["id"] in ids]
        tb, ta = totals(rb, how), totals(ra, how)
        print(f"{len(ids)} pieces in both")
        print("  " + ", ".join(f"{k} {tb[k]} -> {ta[k]}" + (f" ({ta[k] - tb[k]:+d})" if ta[k] != tb[k] else "")
                               for k in tb))
        if how == "score":
            fb, fa = before.with_name(f"_{g}-b.json"), after.with_name(f"_{g}-a.json")
            fb.write_text(json.dumps(rb)), fa.write_text(json.dumps(ra))
            code = subprocess.call([PY, "-I", str(SCORER / "tools" / "backup_set.py"), "compare", str(fb), str(fa),
                                    "--list", str(a.list)])
            fb.unlink(), fa.unlink()
            worst = max(worst, code)
        else:
            byb, bya = {r["id"]: r for r in rb}, {r["id"]: r for r in ra}
            moved = [(i, {k: (byb[i].get(k), bya[i].get(k)) for k in ROBUST + ("crashed",)
                          if byb[i].get(k) != bya[i].get(k)}) for i in sorted(ids)]
            moved = [(i, d) for i, d in moved if d]
            print(f"  pieces that changed: {len(moved)}")
            for i, d in moved[:a.list]:
                print(f"    {i}: " + ", ".join(f"{k} {x} -> {y}" for k, (x, y) in d.items()))
    return worst


# ------------------------------------------------------------------ adopt

def cmd_adopt(a) -> int:
    """Files a run made in its work copies that the set's cache lacks (fresh
    engine readings: Copisteria's xml and detections, Audiveris' .omr) put
    into /camp/sets/<set>/work, so later runs read them from the cache and
    do not make them again, on another device.  Nothing there is replaced.
    Done once, for the baseline."""
    run = CAMP / "runs" / a.tag
    for g in groups_of(a.groups):
        set_name = GROUPS[g][0]
        work, cache = run / set_name / "work", CAMP / "sets" / set_name / "work"
        if not work.exists():
            continue
        new = [p for p in work.rglob("*") if p.is_file() and not (cache / p.relative_to(work)).exists()]
        for p in new:
            to = cache / p.relative_to(work)
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, to)
        listing = CAMP / "sets" / set_name / f"adopted-{a.tag}.txt"
        with open(listing, "a") as out:
            out.writelines(f"{p.relative_to(work)}\n" for p in new)
        log(f"{g}: {len(new)} file(s) from run {a.tag} put into {cache} (list: {listing})")
    return 0


# ------------------------------------------------------------------ tests

def cmd_test(a) -> int:
    snap = CAMP / "snap" / a.snap
    xml = CAMP / "tmp" / f"tests-{a.snap}-{os.getpid()}.xml"
    xml.parent.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, PYTHONPATH=f"{snap / 'src'}:/opt/pytest")
    t = time.time()
    code = subprocess.call([PY, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider", "-n", str(a.n),
                            f"--junitxml={xml}", *a.rest], cwd=snap, env=env)
    print(f"pytest exit {code} in {time.time() - t:.0f} s with {a.n} processes on snapshot {a.snap} "
          f"(PYTHONPATH={snap / 'src'})")
    return code


# ------------------------------------------------------------------ status

def cmd_status(a) -> int:
    mem = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
    limit = Path("/sys/fs/cgroup/memory.max")
    used = Path("/sys/fs/cgroup/memory.current")
    du = shutil.disk_usage("/camp")
    print(f"host {os.environ.get('CAMP_HOST', socket.gethostname())}, device {device()}; memory available on the "
          f"host {int(mem['MemAvailable'].split()[0]) / 2**20:.1f} GB; container "
          f"{int(used.read_text()) / 2**30:.1f} GB used of "
          f"{limit.read_text().strip() if limit.exists() else '?'}; disk free {du.free / 2**30:.0f} GB; "
          f"load {os.getloadavg()[0]:.1f} on {os.cpu_count()} cpus")
    runs = sorted((CAMP / "runs").glob("*/meta.json"), key=lambda p: p.stat().st_mtime)
    for m in runs:
        tag = m.parent.name
        if a.tag and tag != a.tag:
            continue
        meta = json.loads(m.read_text())
        parts = []
        for g, (set_name, classes, _, _) in GROUPS.items():
            root = m.parent / set_name / "read"
            if not root.exists():
                continue
            want = chosen(set_name, classes, (meta.get(f"read_{g}") or {}).get("only", ""))
            done = sum((root / p["id"] / "reading.time.json").exists() for p in want)
            started = sum((root / p["id"]).exists() for p in want)
            if started:
                parts.append(f"{g} {done}/{len(want)}" + (f" ({started - done} reading)" if started > done else ""))
        scored = sorted(p.stem for p in (m.parent / "scores").glob("*.json")) \
            if (m.parent / "scores").exists() else []
        print(f"{tag}: snap {meta.get('snap')} {meta.get('device')}; " + "; ".join(parts)
              + (f"; scored {','.join(scored)}" if scored else ""))
    busy = subprocess.run(["sh", "-c", "ps -eo pid,etimes,rss,args | grep -E 'read-one|backup_set.py|pytest' "
                                       "| grep -v grep | wc -l"], capture_output=True, text=True).stdout.strip()
    print(f"reading/scoring/test processes now: {busy}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("read")
    r.add_argument("--snap", required=True)
    r.add_argument("--tag", required=True)
    r.add_argument("--groups", default="finding")
    r.add_argument("--only", default="")
    r.add_argument("--parallel", type=int, default=4)
    r.add_argument("--jobs", type=int, default=1)
    r.add_argument("--timeout", type=int, default=4 * 3600)
    r.add_argument("--again", action="store_true")
    r.add_argument("--score", action="store_true", help="score when read")
    s = sub.add_parser("score")
    s.add_argument("--tag", required=True)
    s.add_argument("--groups", default="all")
    s.add_argument("--only", default="")
    s.add_argument("--parallel", type=int, default=8)
    c = sub.add_parser("compare")
    c.add_argument("before")
    c.add_argument("after")
    c.add_argument("--groups", default="all")
    c.add_argument("--list", type=int, default=10)
    ad = sub.add_parser("adopt")
    ad.add_argument("--tag", required=True)
    ad.add_argument("--groups", default="all")
    t = sub.add_parser("test")
    t.add_argument("--snap", required=True)
    t.add_argument("-n", type=int, default=8)
    t.add_argument("rest", nargs=argparse.REMAINDER)
    st = sub.add_parser("status")
    st.add_argument("tag", nargs="?", default="")
    a = ap.parse_args(argv)
    return {"read": cmd_read, "score": cmd_score, "compare": cmd_compare, "test": cmd_test,
            "status": cmd_status, "adopt": cmd_adopt}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
