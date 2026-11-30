"""`sheeets feedback`: bring what people sent back to the repository, and
score readings against it.

    sheeets feedback pull  --server https://… --out fleet/feedback/
    sheeets feedback score fleet/feedback/
    sheeets feedback score fleet/feedback/<piece> --reading new.musicxml
    sheeets feedback token --data <server data folder> --label claude

`pull` writes one folder per piece that was sent (`docs/feedback.md` has the
layout).  The music is somebody's copyright: `pull` refuses to write anywhere
git would track.  `score` reads those folders and nothing else, so it runs
with no server.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

from .. import __version__
from .. import feedback as rules

TOKEN_ENV = "SHEEETS_FEEDBACK_TOKEN"
SECRETS = Path.home() / ".secrets" / "sheeets.env"
MANIFEST = "manifest.json"


def add_parser(subs) -> None:
    fb = subs.add_parser("feedback", help="pull what people sent from a Sheeets server, "
                                          "and score readings against it")
    kinds = fb.add_subparsers(dest="feedback_command", required=True)
    pull = kinds.add_parser("pull", help="download every piece whose feedback was sent")
    pull.add_argument("--server", required=True, help="e.g. https://sheeets.example.com")
    pull.add_argument("--token", default=None,
                      help=f"a feedback token (default: ${TOKEN_ENV}, then {SECRETS})")
    pull.add_argument("--out", required=True,
                      help="where to write; must be ignored by git, e.g. fleet/feedback/")
    pull.add_argument("--no-scans", action="store_true", help="leave the scans on the server")
    score = kinds.add_parser("score", help="real-paper accuracy from pulled feedback")
    score.add_argument("folders", nargs="+",
                       help="a pulled piece's folder, or the folder holding several")
    score.add_argument("--reading", default=None,
                       help="score this MusicXML (a new reading of the same scan) against "
                            "the piece's key instead of the reading that was sent; its "
                            "doubts are read from the .doubts.json beside it")
    score.add_argument("--json", action="store_true", help="print the scores as JSON")
    token = kinds.add_parser("token", help="make a feedback token on the server's machine; "
                                           "prints it once")
    token.add_argument("--data", default=None, help="the server's data folder")
    token.add_argument("--label", default="Developer")


def run(args) -> int:
    if args.feedback_command == "pull":
        return pull(args.server, args.token, Path(args.out), scans=not args.no_scans)
    if args.feedback_command == "score":
        return score(args.folders, args.reading, as_json=args.json)
    return _token(args)


def _token(args) -> int:
    from . import auth
    from .config import Settings
    from .store import Store

    settings = Settings.from_env()
    if args.data:
        settings.data = Path(args.data)
    store = Store(settings)
    with store.db() as db:
        account = db.execute("SELECT id FROM accounts LIMIT 1").fetchone()
    if account is None:
        print("Create the account first, in the web interface.", file=sys.stderr)
        return 1
    print(f"Feedback token (shown once; keep it as {TOKEN_ENV}):")
    print(auth.new_token(store, account[0], args.label, kind="feedback"))
    return 0


# ------------------------------------------------------------------- pulling


def find_token(given: str | None) -> str:
    if given:
        return given.strip()
    if os.environ.get(TOKEN_ENV):
        return os.environ[TOKEN_ENV].strip()
    if SECRETS.exists():
        for line in SECRETS.read_text(encoding="utf-8").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == TOKEN_ENV and value.strip():
                return value.strip().strip("'\"")
    return ""


def tracked_by_git(folder: Path) -> bool:
    """Whether git would track a file written in `folder`.  False outside any
    repository, and inside one where an ignore rule covers the folder."""
    at = folder.resolve()
    while not at.exists():
        at = at.parent
    try:
        inside = subprocess.run(["git", "-C", str(at), "rev-parse", "--is-inside-work-tree"],
                                capture_output=True, text=True, timeout=30)
        if inside.returncode != 0 or inside.stdout.strip() != "true":
            return False
        probe = folder.resolve() / "probe.musicxml"
        ignored = subprocess.run(["git", "-C", str(at), "check-ignore", "-q", str(probe)],
                                 capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return ignored.returncode != 0


def slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40] or "piece"


def folder_name(content: dict) -> str:
    return f"{slug(content['piece']['title'])}--{content['piece']['id']}"


def pull(server: str, token: str | None, out: Path, scans: bool = True, client=None) -> int:
    import httpx

    token = find_token(token)
    if client is None and not token:
        print(f"Give a feedback token with --token, ${TOKEN_ENV}, or a line "
              f"{TOKEN_ENV}=… in {SECRETS}.  Make one in the app's Settings, "
              "under Developer access.", file=sys.stderr)
        return 1
    if tracked_by_git(out):
        print(f"{out} is inside a git repository and not ignored.  Pulled feedback holds "
              "scans and music that are somebody's copyright and must never be committed: "
              "choose an ignored folder (fleet/feedback/).", file=sys.stderr)
        return 1
    own = client is None
    if own:
        client = httpx.Client(base_url=server.rstrip("/"), timeout=120, headers={
            "Authorization": f"Bearer {token}", "User-Agent": f"sheeets-feedback/{__version__}"})
    try:
        listing = client.get("/api/feedback/export")
        if listing.status_code == 401:
            print("The server refused the token.", file=sys.stderr)
            return 1
        listing.raise_for_status()
        latest = [entry for entry in listing.json() if entry["latest"]]
        out.mkdir(parents=True, exist_ok=True)
        kept = set()
        for entry in latest:
            content = client.get(f"/api/feedback/export/{entry['id']}").raise_for_status().json()
            folder = out / folder_name(content)
            kept.add(folder.name)
            fetched = write_bundle(
                folder, content, scans,
                lambda sha, sent=entry["id"]: client.get(
                    f"/api/feedback/export/{sent}/blobs/{sha}").raise_for_status().content)
            print(f"{folder}: {len(content['versions'])} version(s), "
                  f"{len(content['remarks'])} remark(s), {fetched} file(s) fetched")
            try:
                result = evaluate(folder)
                (folder / "feedback.json").write_text(
                    json.dumps(result["summary"], indent=1), encoding="utf-8")
                print(rules.report("  " + content["piece"]["title"], result["score"])
                      if result["score"] else "  no key in this piece yet")
            except Exception as exc:   # a file that will not parse is still pulled
                print(f"  not scored: {exc}", file=sys.stderr)
        for folder in sorted(out.iterdir()):
            if folder.is_dir() and (folder / MANIFEST).exists() and folder.name not in kept:
                print(f"{folder}: no longer sent by the server (withdrawn, or the piece was "
                      "deleted); the copy here is left as it is")
        if not latest:
            print("Nothing has been sent on this server yet.")
        return 0
    finally:
        if own:
            client.close()


def write_bundle(folder: Path, content: dict, scans: bool, fetch) -> int:
    """One piece's folder from its manifest.  A file already there under its
    hash is not fetched again.  Returns how many were."""
    folder.mkdir(parents=True, exist_ok=True)
    have: dict[str, Path] = {}
    index = folder / ".blobs.json"
    if index.exists():
        try:
            have = {sha: folder / name
                    for sha, name in json.loads(index.read_text(encoding="utf-8")).items()
                    if (folder / name).exists()}
        except ValueError:
            have = {}
    wanted: dict[str, str] = {}     # relative path -> sha
    if scans:
        for upload in content["uploads"]:
            name = re.sub(r"[^\w.\- ]+", "_", upload["filename"]) or "scan"
            wanted[f"scan/{upload['position'] + 1:03d}-{name}"] = upload["sha"]
    for version in content["versions"]:
        wanted[f"versions/{version['id']}.musicxml"] = version["musicxml"]
        wanted[f"versions/{version['id']}.doubts.json"] = version["doubts"]
        for name, sha in version["files"].items():
            safe = re.sub(r"[^\w.\-]+", "_", name)
            wanted[f"versions/{version['id']}.{safe}"] = sha
    data: dict[str, bytes] = {}
    fetched = 0
    for path, sha in wanted.items():
        if sha not in data:
            if sha in have:
                data[sha] = have[sha].read_bytes()
            else:
                data[sha] = fetch(sha)
                fetched += 1
    for stale in ("versions", "scan"):
        if (folder / stale).is_dir():
            shutil.rmtree(folder / stale)
    for path, sha in wanted.items():
        target = folder / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data[sha])
    index.write_text(json.dumps({sha: path for path, sha in wanted.items()}), encoding="utf-8")
    (folder / MANIFEST).write_text(json.dumps(content, indent=1), encoding="utf-8")
    return fetched


# ------------------------------------------------------------------- scoring


def evaluate(folder: Path, reading: Path | None = None) -> dict:
    """Score one pulled piece.

    The key is the version a person went through most (`feedback.best_key`),
    the reading is the one that version was made from, unless `reading` names
    another file to score (a new reading of the same scan).  Also writes
    `reading.musicxml`, `reading.doubts.json` and `key.musicxml` in the folder
    as copies, so the benchmarks' tools can be pointed at them by name.
    """
    folder = Path(folder)
    content = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
    entries = {v["id"]: v for v in content["versions"]}
    remarks = content.get("remarks", [])
    said: dict[str, rules.Said] = {}

    def doubts_of(version: str) -> list[dict]:
        try:
            report = json.loads((folder / "versions" / f"{version}.doubts.json")
                                .read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return list(report.get("doubts", [])) if isinstance(report, dict) else []

    def one(version: str) -> rules.Said:
        if version not in said:
            said[version] = rules.said_from(
                entries[version], ET.parse(folder / "versions" / f"{version}.musicxml"),
                doubts_of(version), remarks)
        return said[version]

    def chain(version: str) -> list[rules.Said]:
        line, at, seen = [], version, set()
        while at in entries and at not in seen:
            seen.add(at)
            line.append(one(at))
            if entries[at].get("made") == "reading":
                break
            at = entries[at].get("parent_id")
        return line[::-1]

    key = rules.best_key({v: (chain(v), entries[v].get("created", 0)) for v in entries})
    summary = {"piece": content["piece"], "sent": content.get("sent"),
               "note": content.get("note", ""), "key_version": key, "reading_version": None,
               "remarks": remarks, "score": None}
    if key is None:
        return {"summary": summary, "score": None, "title": content["piece"]["title"]}
    line = chain(key)
    known = rules.truth(line)
    first = line[0]
    summary["reading_version"] = first.id
    summary["provenance"] = entries[first.id].get("provenance", {})
    summary["truth"] = known.as_dict()
    summary["changes"] = rules.diff(first.tree, line[-1].tree).as_dict()["changes"]
    # The answers follow a doubt into the versions made by taking an offer
    # (same list, same places); the last one given is the one that stands.
    reviews = dict(first.reviews)
    for later in line[1:]:
        if len(later.doubts) == len(first.doubts):
            reviews.update({k: v for k, v in later.reviews.items() if v != "open"})
    shutil.copyfile(folder / "versions" / f"{first.id}.musicxml", folder / "reading.musicxml")
    shutil.copyfile(folder / "versions" / f"{first.id}.doubts.json",
                    folder / "reading.doubts.json")
    shutil.copyfile(folder / "versions" / f"{key}.musicxml", folder / "key.musicxml")
    tree, doubts = first.tree, first.doubts
    if reading is not None:
        tree, reviews = ET.parse(reading), {}
        beside = Path(reading).with_suffix(".doubts.json")
        doubts = []
        if beside.exists():
            doubts = list(json.loads(beside.read_text(encoding="utf-8")).get("doubts", []))
        summary["reading_file"] = str(reading)
    result = rules.score(tree, line[-1].tree, known, doubts, reviews, remarks)
    summary["score"] = result.as_dict()
    return {"summary": summary, "score": result, "title": content["piece"]["title"]}


def pieces_in(folders: list[str]) -> list[Path]:
    out = []
    for given in map(Path, folders):
        if (given / MANIFEST).exists():
            out.append(given)
        elif given.is_dir():
            out.extend(sorted(f for f in given.iterdir() if (f / MANIFEST).exists()))
    return out


def score(folders: list[str], reading: str | None = None, as_json: bool = False) -> int:
    pieces = pieces_in(folders)
    if not pieces:
        print("No pulled feedback here (a piece's folder holds manifest.json).", file=sys.stderr)
        return 1
    if reading and len(pieces) != 1:
        print("--reading scores one file against one piece: name that piece's folder.",
              file=sys.stderr)
        return 1
    from ..notes import Tally

    total, bars, right, no_doubt, wrong = Tally(), 0, 0, 0, 0
    kinds: dict[str, rules.KindRecord] = {}
    summaries = []
    for folder in pieces:
        result = evaluate(folder, Path(reading) if reading else None)
        summaries.append(result["summary"])
        found = result["score"]
        if as_json:
            continue
        if found is None:
            print(f"{result['title']}\n  nothing was proofread and no doubt was answered: "
                  "no key here")
            continue
        print(rules.report(f"{result['title']}  ({folder.name})", found))
        total.add(found.tally)
        bars += found.staff_bars
        right += found.staff_bars_right
        no_doubt += found.wrong_no_doubt
        wrong += len(found.wrong_bars)
        for kind, record in found.kinds.items():
            into = kinds.setdefault(kind, rules.KindRecord())
            for name in ("doubts", "records", "no_bar", "outside", "on_wrong", "on_right"):
                setattr(into, name, getattr(into, name) + getattr(record, name))
            into.answers.update(record.answers)
    if as_json:
        print(json.dumps(summaries, indent=1))
        return 0
    if len(pieces) > 1 and bars:
        everything = rules.Score(tally=total, staff_bars=bars, staff_bars_right=right,
                                 kinds=kinds, wrong_no_doubt=no_doubt,
                                 wrong_bars=[{}] * wrong, bars_in_key=bars)
        text = rules.report(f"all {len(pieces)} pieces", everything).splitlines()
        # Over several pieces "of the piece" means nothing: say bars only.
        text[1] = f"  proofread: {bars} staff-bars"
        print("\n".join(text))
    print("\nReal paper, the bars a person went through, and only those.  Not a ceiling "
          "and not the whole page: a bar nobody marked is in no figure here.")
    return 0
