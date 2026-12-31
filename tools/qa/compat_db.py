"""A database of an older server opened by a newer one, and by the older again (a rollback): nothing gone, nothing changed, both work.

    python tools/qa/compat_db.py <old tree> <new tree> <folder>      (invented music only)
Leaves <folder>/old and <folder>/new, two copies of the old server's data, and token files, for tools/qa/compat.mjs.
"""
import hashlib, json, os, shutil, sqlite3, subprocess, sys, time, urllib.error, urllib.request
from pathlib import Path

old, new, folder = (Path(a).resolve() for a in sys.argv[1:4])
folder.mkdir(parents=True, exist_ok=True)
data, token_file, worker_file = folder / "data", folder / "token", folder / "worker"
bad = 0


def check(what, ok, more=""):
    global bad
    bad += not ok
    print("ok " if ok else "BAD", what, more, flush=True)


def tree_env(tree): return dict(os.environ, PYTHONPATH=str(tree / "src"))


class Server:
    def __init__(self, tree, port, name):
        self.base, self.log = f"http://127.0.0.1:{port}", open(folder / f"{name}.log", "ab")
        self.run = subprocess.Popen([sys.executable, "-m", "sheeets.cli", "serve", "--data", str(data), "--port", str(port)],
                                    env=tree_env(tree), stdout=self.log, stderr=subprocess.STDOUT)
        for _ in range(240):
            try: self.call("GET", "/api/health"); return
            except (OSError, urllib.error.URLError): time.sleep(0.25)
        raise SystemExit(f"{name} did not start: {(folder / (name + '.log')).read_text()[-2000:]}")

    def call(self, method, path, body=None, token=None, raw=False):
        headers = {"Authorization": "Bearer " + (token or token_file.read_text())}
        if body is not None: headers["Content-Type"] = "application/json"
        asked = urllib.request.Request(self.base + path, method=method, headers=headers, data=None if body is None else json.dumps(body).encode())
        try:
            with urllib.request.urlopen(asked, timeout=120) as r: got, status = r.read(), r.status
        except urllib.error.HTTPError as e: got, status = e.read(), e.code
        if raw: return status, got
        if status >= 400: raise RuntimeError(f"{method} {path}: {status} {got[:300]}")
        return json.loads(got) if got else None

    def stop(self): self.run.terminate(); self.run.wait(30)


def rows():
    """Every table, row by row, without what a server writes by being asked (last seen, pictures drawn) and the new column."""
    db = sqlite3.connect(data / "sheeets.db"); db.row_factory = sqlite3.Row; out = {}
    for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
        if t != "renders": out[t] = {hashlib.sha256(json.dumps({k: str(r[k]) for k in r.keys() if k not in ("last_seen", "card")}, sort_keys=True).encode()).hexdigest() for r in db.execute(f"SELECT * FROM {t}")}
    whole = db.execute("PRAGMA integrity_check").fetchone()[0]; db.close(); return out, whole


def answers(s):
    """What an app reads of every piece."""
    out = {"lists": s.call("GET", "/api/setlists")}
    for p in s.call("GET", "/api/pieces"):
        one = s.call("GET", f"/api/pieces/{p['id']}"); v = one["current_version_id"]; ver = s.call("GET", f"/api/versions/{v}")
        out[p["id"]] = [one["title"], v, len(one.get("versions", [])), [(d["kind"], d.get("state")) for d in ver["doubts"]], s.call("GET", f"/api/pieces/{p['id']}/annotations?after=0&history=0")["added"],
                        hashlib.sha256(s.call("GET", f"/api/versions/{v}/files/score.musicxml", raw=True)[1]).hexdigest(), s.call("GET", f"/api/versions/{v}/bars", raw=True)[0]]
    return out


def lost(a, b): return {t: len(a[t] - b.get(t, set())) for t in a if a[t] - b.get(t, set())}


def stroke(s, piece, name):
    v = s.call("GET", f"/api/pieces/{piece}")["current_version_id"]
    ink = {"id": f"ink-{name}", "kind": "ink", "layer": "mine", "anchor": {"surface": "score", "version": v, "measure": 1, "staff": 0, "fx": 0.5, "sy": -0.4},
           "tool": "pen", "colour": "red", "width": 0.06, "points": [0, 0, 0.5, 0.2, 0.1, 0.5]}
    return s.call("POST", f"/api/pieces/{piece}/annotations", {"ops": [{"op": "add", "annotation": ink}]})


subprocess.run([sys.executable, str(Path(__file__).with_name("seed.py")), str(data), str(token_file), str(worker_file)], env=tree_env(old), check=True)
s = Server(old, 8431, "old-1"); worker = worker_file.read_text()
check("the older server does not know the card", "card" not in s.call("GET", "/api/health"))
made = subprocess.run(["node", str(new / "app/tools/seed-doubts.mjs"), s.base, str(token_file), str(worker_file), "--doubts", "60", "--pieces", "8"], capture_output=True, text=True, timeout=600)
print(made.stdout.strip(), made.stderr[-600:]); piece = made.stdout.split()[-1]; (folder / "piece").write_text(piece)
listed = s.call("POST", "/api/setlists", {"name": "Invented evening"}); print("set list", json.dumps(listed)[:120])
try: stroke(s, piece, "one"); inked = True
except RuntimeError as e: inked = False; print("stroke:", e)
check("a stroke was taken", inked)
before = answers(s); s.stop(); first, whole = rows(); check("0.9.2's database is whole", whole == "ok", {t: len(r) for t, r in first.items()})
for n in ("old", "new"): shutil.copytree(data, folder / n)

n1 = Server(new, 8432, "new-1"); health = n1.call("GET", "/api/health")
check("the new server opens it", "card" in health and health["card"] is None, health)
check("every answer is the same", answers(n1) == before)
got, whole = rows(); check("no row gone or changed", not lost(first, got) and whole == "ok", lost(first, got))
for said, want, code in (("", "ok", 200), ("no CUDA device", "missing", 503)):
    n1.call("POST", "/api/worker/card", {"missing": said}, worker)
    status, _ = n1.call("GET", "/api/health/card", raw=True); check(f"the card is {want}", n1.call("GET", "/api/health")["card"] == want and status == code, status)
n1.call("POST", "/api/setlists", {"name": "Made on the new server"}); stroke(n1, piece, "two"); fresh = n1.call("POST", "/api/sessions", {"name": "qa", "password": "made-up-password", "label": "a new device"})["token"]
after = answers(n1); n1.stop(); second, _ = rows()

o2 = Server(old, 8433, "old-2")
check("rolled back, 0.9.2 opens it", "card" not in o2.call("GET", "/api/health"))
check("with all that was made on the new one", answers(o2) == after); got, whole = rows(); check("no row gone or changed by going back", not lost(second, got) and whole == "ok", lost(second, got))
check("a device signed in on the new one still is", o2.call("GET", "/api/pieces", token=fresh, raw=True)[0] == 200)
check("a new device signs in on 0.9.2", bool(o2.call("POST", "/api/sessions", {"name": "qa", "password": "made-up-password", "label": "another"})["token"]))
o2.call("POST", "/api/setlists", {"name": "Made after going back"}); stroke(o2, piece, "three")
claim = o2.call("POST", "/api/worker/claim", token=worker, raw=True)[0]; check("a worker asks 0.9.2 for work", claim in (200, 204), claim)
card = o2.call("POST", "/api/worker/card", {"missing": ""}, worker, raw=True)[0]; print("    a new worker telling 0.9.2 of its card is answered", card)
third = answers(o2); o2.stop()
n2 = Server(new, 8434, "new-2"); check("and the new server again, with everything", answers(n2) == third); n2.stop()
print(f"{bad} BAD" if bad else "all right"); sys.exit(1 if bad else 0)
