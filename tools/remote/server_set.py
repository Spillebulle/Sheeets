"""The owner's pieces on the live server as a measuring set, read-only.

    # on the PC (network only, nothing computed):
    python tools/remote/server_set.py fetch --set D:/sheeets-work/server-set \
        --private D:/sheeets-work/remote/server-set-private.json
    python tools/remote/camp.py upload-set D:/sheeets-work/server-set server-set
    # in the campaign container (classes need pymupdf and backup_set):
    python /camp/snap/<snap>/tools/remote/server_set.py classify --set /camp/sets/server-set

What `fetch` does to the live server: lists the pieces through the API (the
device token in ~/.secrets/sheeets.env), reads the `uploads` table with SQLite
in read-only mode inside `sheeets-api-1`, and copies each original's blob out
of that container through Docker's archive route.  Nothing is written there,
no job is queued, no piece is touched.

Pieces are `sv-NNN` in order of creation; titles, piece ids and shas go only
to the private file.  Pieces made for measuring (`measuring`) are left out,
and an original that two pieces share is taken once.  `classify` gives each
piece backup_set's class (drawn, font-drawn, scan, mixed), finding side.
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
API = "https://sheeets.blarrowtv.com"
PROTECTED = re.compile(r"horror\s*show|mnemosyne\s*phrases", re.I)   # some are written without the space

UPLOADS = ("import sqlite3, json\n"
           "db = sqlite3.connect('file:/data/sheeets.db?mode=ro', uri=True)\n"
           "print('JSONSTART' + json.dumps(db.execute('SELECT piece_id, position, sha, media_type "
           "FROM uploads ORDER BY piece_id, position').fetchall()) + 'JSONEND')\n")


def token() -> str:
    for line in (Path.home() / ".secrets" / "sheeets.env").read_text(encoding="utf-8-sig").splitlines():
        if line.startswith("SHEEETS_DEVICE_TOKEN="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("no SHEEETS_DEVICE_TOKEN in ~/.secrets/sheeets.env")


def family_of(row: dict) -> str:
    """backup_set's instrument family from the names (the frozen scorer wants one per piece)."""
    sys.path.insert(0, str(HERE.parent))
    import backup_set
    return backup_set.family(row["title"], row.get("part") or "", row.get("instrument") or "")


def fetch(a) -> int:
    import urllib.request

    sys.path.insert(0, str(HERE))
    from docker_api import Docker

    root = Path(a.set)
    (root / "pdf").mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(API + "/api/pieces", headers={"Authorization": "Bearer " + token()})
    with urllib.request.urlopen(req, timeout=120) as r:
        listed = sorted((p for p in json.loads(r.read()) if not p.get("measuring")), key=lambda p: p["created"])
    with Docker("pancake", timeout=None) as d:
        out = d.exec("sheeets-api-1", ["/opt/sheeets/bin/python", "-c", UPLOADS])[1]
        rows = json.loads(out.split("JSONSTART")[1].split("JSONEND")[0])
        by_piece: dict[str, list] = {}
        for piece_id, position, sha, media in rows:
            by_piece.setdefault(piece_id, []).append((position, sha, media))
        private, ids, seen = {}, [], {}
        for p in listed:
            ups = by_piece.get(p["id"], [])
            if len(ups) != 1 or ups[0][2] != "application/pdf":
                print(f"left out a piece with {len(ups)} upload(s): {[u[2] for u in ups]}")
                continue
            sha = ups[0][1]
            if sha in seen:
                private[seen[sha]]["also"].append({"piece": p["id"], "title": p["title"]})
                continue
            sid = f"sv-{len(ids) + 1:03d}"
            seen[sha] = sid
            ids.append(sid)
            pdf = root / "pdf" / f"{sid}.pdf"
            if not pdf.exists():
                raw = d.get("sheeets-api-1", f"/data/blobs/{sha[:2]}/{sha[2:]}")
                with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
                    pdf.write_bytes(tar.extractfile(tar.getmembers()[0]).read())
            private[sid] = {"title": p["title"], "part": p.get("part"), "instrument": p.get("instrument"),
                            "piece": p["id"], "sha": sha,
                            "protected": bool(PROTECTED.search(p["title"])), "also": []}
    # classes come later (`classify`, on a server); until then every piece is "unclassified"
    (root / "manifest.json").write_text(json.dumps({
        "about": "The owner's originals on the live server (tools/remote/server_set.py); titles only in the "
                 "private file beside the remote campaign's README.",
        "pieces": [{"id": i, "pages": 0, "klass": "unclassified", "side": "finding", "family": family_of(private[i])}
                   for i in ids]}, indent=1),
        encoding="utf-8")
    Path(a.private).write_text(json.dumps(private, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{len(ids)} pieces fetched; protected (read only): {sum(v['protected'] for v in private.values())}")
    return 0


def classify(a) -> int:
    from collections import Counter

    sys.path.insert(0, str(HERE.parent))
    sys.path.insert(0, str(HERE.parent.parent / "src"))
    import backup_set
    import fitz

    root = Path(a.set)
    man = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    for p in man["pieces"]:
        doc = fitz.open(root / "pdf" / f"{p['id']}.pdf")
        p["page_classes"] = [backup_set.page_class(*backup_set.measure_page(page)) for page in doc]
        p["pages"] = len(doc)
        p["klass"] = backup_set.piece_class(p["page_classes"])
    (root / "manifest.json").write_text(json.dumps(man, indent=1), encoding="utf-8")
    print(len(man["pieces"]), "pieces,", sum(p["pages"] for p in man["pieces"]), "pages;",
          dict(Counter(p["klass"] for p in man["pieces"])))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--set", required=True)
    f.add_argument("--private", required=True)
    c = sub.add_parser("classify")
    c.add_argument("--set", required=True)
    a = ap.parse_args(argv)
    return fetch(a) if a.cmd == "fetch" else classify(a)


if __name__ == "__main__":
    sys.exit(main())
