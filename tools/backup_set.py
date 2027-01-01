"""A measuring set made from a MobileSheets backup: extract, classify, split,
read and score.

The music is somebody's copyright and the titles are private: nothing this
writes into the set folder names a piece.  Pieces are `bk-NNN`; the map from
id to title goes only to the private file given with `--private` (kept in the
gitignored `fleet/`).  See `NOTES.md`, "The owner's backup as a measuring set
(2026-12-08)".

    python -I tools/backup_set.py prepare --msb BACKUP.msb --set D:/sheeets-work/backup-set \
        --private fleet/backup-set.md
    python -I tools/backup_set.py read  --set ... --side finding --classes drawn,font-drawn
    python -I tools/backup_set.py score --set ... --side finding

Run with `-I` (the backup is data); the `src` beside this file is put first
on the path, so a snapshot of the code is measured with its own tools.

What a piece is: a MobileSheets song, i.e. the pages of its PDF in the song's
page order (many songs are one page of a book of all the parts).  Classes,
per page and then per piece:

- `drawn`: the music is drawn as vector paths (many paths, no picture under it);
- `font-drawn`: the music is characters of a music font (few paths, many
  characters, no picture);
- `scan`: a picture covers the page and little is drawn over it;
- `mixed`: pages of more than one of those, or drawn music over a picture.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import time
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))

# ------------------------------------------------------------- classifying

PICTURE = 0.5        # of the page's area: a picture this large is a scan's page
MANY_PATHS = 150     # drawn music has hundreds of paths a page (staff lines, stems, beams)
MANY_CHARS = 150     # music set in a font: hundreds of characters a page


def page_class(paths: int, chars: int, picture: float) -> str:
    """One page's class from how much is drawn, set in type and pictured."""
    if picture >= PICTURE:
        return "mixed" if paths >= MANY_PATHS or chars >= 3 * MANY_CHARS else "scan"
    if paths >= MANY_PATHS:
        return "drawn"
    if chars >= MANY_CHARS:
        return "font-drawn"
    return "empty"


def piece_class(pages: list[str]) -> str:
    """A piece's class from its pages' classes; empty pages (a title page,
    a blank) say nothing."""
    seen = {c for c in pages if c != "empty"}
    if not seen:
        return "empty"
    if seen == {"drawn", "font-drawn"}:
        return "drawn"
    if len(seen) == 1:
        return next(iter(seen))
    return "mixed"


FAMILY_WORDS = [
    ("timpani", r"timp|pauke|pauker"),
    ("drum kit", r"trommesett|drum ?kit|drum ?set|drums\b|kit\b"),
    ("mallets", r"vib|marimba|xylo|glock|klokkespill|melodisk|tubes|tubular|bells|crotal|mallet"),
    ("voice", r"\bkor\b|choir|vocal|sats"),
    ("score", r"dirigent|score|partitur|conductor|music plan"),
    ("percussion", r"perc|slagverk|cymbal|tamb|gran cassa|snare|trommemarsj|ad lib|bass ?drum"),
]


def family(*texts: str) -> str:
    """The instrument family a piece is for, from its names: the first that
    any of them names."""
    joined = " ".join(texts).lower()
    for name, pattern in FAMILY_WORDS:
        if re.search(pattern, joined):
            return name
    return "unknown"


def work_of(title: str) -> str:
    """The work a song's title is a part of: what comes before " - ", with
    brackets and a part's name taken off, so that the parts of one work go
    to the same side of the split."""
    t = title.lower().replace(".pdf", "")
    t = t.split(" - ")[0]
    t = re.sub(r"\(.*?\)", "", t)
    t = re.sub(r"\b(og)\b", "and", t)
    t = re.sub(r"\b(drum kit|glockenspiel|tambourine|vibraphone|for brass band)\b", "", t)
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


# ------------------------------------------------------------- the pieces

@dataclass
class Piece:
    id: str
    song: int
    pages: int                      # of the piece (its page order)
    source_pages: int               # of the PDF it is cut from
    page_classes: list[str]
    klass: str
    family: str
    staves: float | None            # median staves a system on its first page with music
    kind: str                       # part | score | unknown
    group: str                      # neutral id of the work, for the split
    side: str = ""                  # finding | held-out
    seen_before: bool = False       # its work was used to tune the reading
    marked: bool = False            # the owner's markings are on it in MobileSheets
    paths: list[int] = field(default_factory=list)
    chars: list[int] = field(default_factory=list)
    pictures: list[float] = field(default_factory=list)


def pages_of(order: str, count: int) -> list[int]:
    """MobileSheets' page order ("1-3,5"; "" every page) as 0-based pages."""
    if not order.strip():
        return list(range(count))
    out: list[int] = []
    for bit in order.split(","):
        bit = bit.strip()
        if "-" in bit:
            a, b = bit.split("-", 1)
            out += range(int(a) - 1, int(b))
        elif bit:
            out.append(int(bit) - 1)
    return [p for p in out if 0 <= p < count]


def measure_page(page) -> tuple[int, int, float]:
    """(paths, characters, the largest share of the page one picture covers)."""
    area = abs(page.rect) or 1.0
    picture = 0.0
    for info in page.get_image_info():
        x0, y0, x1, y1 = info["bbox"]
        picture = max(picture, max(0.0, x1 - x0) * max(0.0, y1 - y0) / area)
    paths = len(page.get_cdrawings())
    chars = sum(len(span.get("chars", ())) for span in page.get_texttrace())
    return paths, chars, min(picture, 1.0)


def staves_per_system(pdf: Path, page_index: int) -> float | None:
    """The median number of staves a system on one page, by the staff detector."""
    import statistics

    from sheeets.pipeline import analyse

    try:
        _src, detected, _dpi = analyse(pdf, pages=[page_index], dpi=300)
    except Exception:
        return None
    systems = [len(s) for page in detected for s in page.systems]
    return float(statistics.median(systems)) if systems else None


def prepare(args) -> int:
    import pymupdf

    from sheeets.imports.mobilesheets import read_library, read_part

    root = Path(args.set)
    (root / "pdf").mkdir(parents=True, exist_ok=True)
    (root / "tmp").mkdir(exist_ok=True)
    library, _container = read_library(args.msb, root / "tmp")
    songs = sorted((s for s in library.songs if any(f.kind == "pdf" and f.part for f in s.files)),
                   key=lambda s: s.id)
    seen_works = {work_of(t) for t in args.seen.split(";") if t.strip()}
    # Measured before (`--reuse`): the pages' counts and the staves are kept.
    before = {p["id"]: p for p in load(root)} if args.reuse and (root / "manifest.json").exists() \
        else {}
    pieces: list[Piece] = []
    private: list[tuple[str, str, str, str]] = []
    groups: dict[str, str] = {}
    files: dict[str, str] = {}                  # source file -> group, so a book stays on one side
    with open(args.msb, "rb") as fh:
        for n, song in enumerate(songs, 1):
            pid = f"bk-{n:03d}"
            pdf = next(f for f in song.files if f.kind == "pdf" and f.part)
            data = read_part(fh, pdf.part)
            whole = pymupdf.open(stream=data, filetype="pdf")
            keep = pages_of(pdf.page_order, whole.page_count)
            out = pymupdf.open()
            for p in keep:
                out.insert_pdf(whole, from_page=p, to_page=p)
            target = root / "pdf" / f"{pid}.pdf"
            if not target.exists():
                out.save(target, garbage=3, deflate=True)
            was = before.get(pid)
            if was is not None:
                stats = list(zip(was["paths"], was["chars"], was["pictures"]))
                staves = was["staves"]
            else:
                stats = [measure_page(page) for page in out]
            classes = [page_class(*s) for s in stats]
            first_music = next((k for k, c in enumerate(classes) if c != "empty"), 0)
            if was is None:
                staves = staves_per_system(target, first_music) if args.staves else None
            kind = "unknown" if staves is None else ("part" if staves < 1.5 else
                                                     "two staves" if staves < 2.5 else "score")
            text = " ".join(page.get_text() for page in out)[:4000]
            # The song's own names first: a page of a book of parts has the
            # other parts' names on it too.
            fam = family(song.title, pdf.path.rsplit("/", 1)[-1])
            if fam == "unknown":
                fam = family(text[:600])
            work = work_of(song.title)
            source = pdf.path.rsplit("/", 1)[-1].lower()
            group = files.get(source) or groups.get(work)
            if group is None:
                group = f"w-{len(set(groups.values()) | set(files.values())) + 1:03d}"
            groups.setdefault(work, group)
            files.setdefault(source, group)
            pieces.append(Piece(pid, song.id, len(keep), whole.page_count, classes,
                                piece_class(classes), fam, staves, kind, group,
                                seen_before=work in seen_works, marked=bool(song.annotations),
                                paths=[s[0] for s in stats], chars=[s[1] for s in stats],
                                pictures=[round(s[2], 3) for s in stats]))
            private.append((pid, song.title, pdf.path.rsplit("/", 1)[-1], pdf.page_order))
            out.close()
            whole.close()
            print(pid, pieces[-1].klass, fam, kind, len(keep), file=sys.stderr)
    split(pieces, args.seed)
    manifest = {
        "made": time.strftime("%Y-%m-%d %H:%M"),
        "about": "The owner's MobileSheets backup as a measuring set. Ids only; the titles are "
                 "in the private fleet/backup-set.md. Never commit.",
        "seed": args.seed,
        "pieces": [asdict(p) for p in pieces],
    }
    (root / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    write_private(Path(args.private), pieces, private)
    totals(pieces)
    return 0


def split(pieces: list[Piece], seed: int) -> None:
    """Finding about two thirds, held out one third, by work (every part of a
    work on one side), stratified by class and instrument family.  A work
    used to tune the reading before is always in the finding set."""
    by_group: dict[str, list[Piece]] = defaultdict(list)
    for p in pieces:
        by_group[p.group].append(p)
    rng = random.Random(seed)

    def stratum(group: list[Piece]) -> tuple[str, str]:
        # a work's stratum: its most common class and family
        return (Counter(p.klass for p in group).most_common(1)[0][0],
                Counter(p.family for p in group).most_common(1)[0][0])

    strata: dict[tuple[str, str], list[str]] = defaultdict(list)
    for g, members in by_group.items():
        if any(p.seen_before for p in members):
            for p in members:
                p.side = "finding"
            continue
        strata[stratum(members)].append(g)
    # Deal works out stratum by stratum, the count carried over between strata
    # so that small strata still come to a third over the whole set.
    turn = rng.randrange(3)
    for key in sorted(strata):
        names = sorted(strata[key])
        rng.shuffle(names)
        for g in names:
            side = "held-out" if turn % 3 == 2 else "finding"
            turn += 1
            for p in by_group[g]:
                p.side = side


def halves(args) -> int:
    """Split the held-out side in two halves, A and B, by work, stratified by
    class (a work's most common class), the works of each stratum shuffled
    with the seed and dealt in turn with the turn carried across strata.
    Written into the manifest as `held_out_half`; prints only counts."""
    root = Path(args.set)
    path = root / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    held = [p for p in manifest["pieces"] if p["side"] == "held-out"]
    if any(p.get("held_out_half") for p in held) and not args.again:
        raise SystemExit("the halves are already made; they are fixed for the campaign")
    by_group: dict[str, list[dict]] = defaultdict(list)
    for p in held:
        by_group[p["group"]].append(p)
    strata: dict[str, list[str]] = defaultdict(list)
    for g, members in by_group.items():
        strata[Counter(p["klass"] for p in members).most_common(1)[0][0]].append(g)
    rng = random.Random(args.seed)
    turn = 0
    for key in sorted(strata):
        names = sorted(strata[key])
        rng.shuffle(names)
        for g in names:
            for p in by_group[g]:
                p["held_out_half"] = "AB"[turn % 2]
            turn += 1
    for p in manifest["pieces"]:
        p.setdefault("held_out_half", None)
    manifest["held_out_seed"] = args.seed
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    tmp.replace(path)
    for half in "AB":
        mine = [p for p in held if p["held_out_half"] == half]
        print(f"half {half}: {len({p['group'] for p in mine})} works, {len(mine)} pieces, "
              f"{sum(p['pages'] for p in mine)} pages; {dict(Counter(p['klass'] for p in mine))}")
    return 0


def totals(pieces: list[Piece]) -> None:
    for side in ("finding", "held-out"):
        mine = [p for p in pieces if p.side == side]
        print(f"{side}: {len(mine)} pieces, {sum(p.pages for p in mine)} pages; "
              f"classes {dict(Counter(p.klass for p in mine))}; "
              f"families {dict(Counter(p.family for p in mine))}")


def write_private(path: Path, pieces: list[Piece], private) -> None:
    rows = {pid: (title, name, order) for pid, title, name, order in private}
    lines = [
        "# The owner's backup as a measuring set: ids to titles (PRIVATE)",
        "",
        "Gitignored with `fleet/`. Never commit, never copy a title out of this file into a",
        "committed one. The set itself is `D:\\sheeets-work\\backup-set\\` (`manifest.json` has",
        "the same split by id). Made by `tools/backup_set.py prepare` on the `backup-set` branch;",
        "`NOTES.md`, \"The owner's backup as a measuring set (2026-12-08)\".",
        "",
        "| id | side | class | family | kind | pages | work | seen before | title | file | page order |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for p in pieces:
        title, name, order = (s.replace("|", "/") for s in rows[p.id])
        lines.append(f"| {p.id} | {p.side} | {p.klass} | {p.family} | {p.kind} | {p.pages} | "
                     f"{p.group} | {'yes' if p.seen_before else ''} | {title} | {name} | {order} |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ------------------------------------------------------------- reading

def load(root: Path) -> list[dict]:
    return json.loads((root / "manifest.json").read_text(encoding="utf-8"))["pieces"]


def chosen(root: Path, side: str, classes: str, only: str = "") -> list[dict]:
    wanted = {c.strip() for c in classes.split(",") if c.strip()}
    names = {n.strip() for n in only.split(",") if n.strip()}
    def on_side(p: dict) -> bool:
        if side == "all":
            return True
        if side in ("held-out-A", "held-out-B"):
            return p["side"] == "held-out" and p.get("held_out_half") == side[-1]
        return p["side"] == side

    return [p for p in load(root)
            if on_side(p) and (not wanted or p["klass"] in wanted)
            and (not names or p["id"] in names)]


def read_one(args) -> int:
    """One piece, as the server reads it: Copisteria twice, Audiveris only
    where Copisteria cannot (no `--thorough`), three preparations, no preview.
    The work folder is kept so a later round reuses the readings."""
    from sheeets.cli import main as cli

    start = time.time()
    if args.name:
        code = read_named(args)
    else:
        code = cli(["transcribe", args.pdf, "-o", args.out, "--workdir", args.work, "--reuse",
                    "--readings", "3", "--no-preview", "--jobs", str(args.jobs)])
    Path(args.out).with_suffix(".time.json").write_text(json.dumps({
        "seconds": round(time.time() - start, 1), "code": code,
        "copisteria": os.environ.get("SHEEETS_COPISTERIA", "copisteria")}), encoding="utf-8")
    return code


def read_named(args) -> int:
    """As `sheeets transcribe` reads, with the upload's file name as `name`
    (the worker passes the file name without its ending; the CLI passes the
    PDF's own stem, which in a set is its id)."""
    from sheeets import two_engines
    from sheeets.transcribe import transcribe
    try:
        from sheeets.several_parts import read
    except ImportError:             # code from before a file could hold several parts
        def read(source, reader, **more):
            return reader(source, **more)

    options = dict(readings=3, workdir=args.work, reuse=True, jobs=args.jobs, preview=False,
                   progress=lambda line: print(f"  {line}", file=sys.stderr), name=args.name)
    if two_engines.both_available():
        result = read(args.pdf, two_engines.read_with_two_engines, out=args.out, thorough=False,
                      **options)
    else:
        result = read(args.pdf, transcribe, out=args.out, **options)
    for warning in result.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    print(result.summary())
    return 0


# The campaign's pause file and its records of pieces being read
# (`tools/campaign.py`): a pause stops the readings, and a piece cut off
# mid-read loses what its run wrote.
CAMPAIGN = Path(os.environ.get("SHEEETS_CAMPAIGN", r"D:\sheeets-work\campaign"))
SCRATCH_TMP = Path(os.environ.get("SHEEETS_SCRATCH_TMP", r"D:\sheeets-scratch\tmp"))


def paused() -> bool:
    return (CAMPAIGN / "PAUSE").exists()


def inflight_record(out: Path, work: Path) -> Path:
    """Write down a piece about to be read, for `campaign.py pause`.  `fresh`:
    its work folder holds nothing yet (a first reading), so all of it goes
    if it is cut off; otherwise only the files the run wrote go."""
    folder = CAMPAIGN / "inflight"
    folder.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(str(out.resolve()).lower().encode()).hexdigest()[:16]
    record = folder / f"{key}.json"
    record.write_text(json.dumps({
        "out": str(out), "work": str(work), "started": time.time(), "pid": os.getpid(),
        "fresh": not (work.exists() and any(work.iterdir()))}), encoding="utf-8")
    return record


# What a reading's log says when the machine, not the page, failed it: the
# paging file could not grow (C: full, 2026-12-08), the disk was full, Java
# ran out of memory.
STARVED = ("WinError 1455", "paging file is too small", "Errno 28", "No space left on device",
           "OutOfMemoryError")


def room() -> tuple[float, float]:
    """(GB of memory that may still be committed, GB free on C:).  On
    Windows the paging file lives on C:, so a full C: caps the commit too."""
    import shutil

    free_c = shutil.disk_usage("C:\\").free / 2**30 if os.name == "nt" else 99.0
    if os.name != "nt":
        return 99.0, free_c
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong),
                    ("total_phys", ctypes.c_ulonglong), ("avail_phys", ctypes.c_ulonglong),
                    ("total_page", ctypes.c_ulonglong), ("avail_page", ctypes.c_ulonglong),
                    ("total_virtual", ctypes.c_ulonglong), ("avail_virtual", ctypes.c_ulonglong),
                    ("extended", ctypes.c_ulonglong)]

    status = Status()
    status.length = ctypes.sizeof(Status)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return status.avail_page / 2**30, free_c


def wait_for_room(commit_gb: float, disk_gb: float) -> None:
    """Hold a reading back until the machine has room for it: Copisteria on
    the card stops with "the paging file is too small" or a CUDA out of
    memory with 8 GB of the card free when the commit is used up (measured
    2026-12-08 with 2.4 to 4.4 GB left), and that page is then read by
    Audiveris alone, which is another reading than the set's."""
    said = False
    while True:
        commit, disk = room()
        if commit >= commit_gb and disk >= disk_gb:
            return
        if not said:
            print(f"{time.strftime('%H:%M:%S')} waiting for room: {commit:.1f} GB to commit, "
                  f"{disk:.2f} GB free on C:", flush=True)
            said = True
        time.sleep(60)


def read(args) -> int:
    """Read the chosen pieces, `--parallel` at a time, each in its own process
    (threads would share one interpreter lock), smallest first."""
    from concurrent.futures import ThreadPoolExecutor

    root = Path(args.set)
    todo = sorted(chosen(root, args.side, args.classes, args.only), key=lambda p: p["pages"])
    SCRATCH_TMP.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, SHEEETS_COPISTERIA=args.copisteria,
               TEMP=str(SCRATCH_TMP), TMP=str(SCRATCH_TMP))
    names = json.loads(Path(args.names).read_text(encoding="utf-8")) if args.names else {}

    def one(p: dict) -> tuple[str, float, int]:
        folder = root / args.into / p["id"]
        folder.mkdir(parents=True, exist_ok=True)
        out = folder / "reading.musicxml"
        if out.with_suffix(".time.json").exists() and not args.again:
            return p["id"], 0.0, 0
        for attempt in range(1, 5):
            wait_for_room(args.commit, args.disk)
            if paused():
                print(f"{time.strftime('%H:%M:%S')} {p['id']}: paused, not begun", flush=True)
                return p["id"], 0.0, -2
            work = root / "work" / p["id"]
            record = inflight_record(out, work)
            command = [sys.executable, "-I", str(Path(__file__).resolve()), "read-one",
                       "--pdf", str(root / "pdf" / f"{p['id']}.pdf"), "--out", str(out),
                       "--work", str(work), "--jobs", str(args.jobs)]
            if names.get(p["id"]):
                command += ["--name", names[p["id"]]]
            with open(folder / "log.txt", "w", encoding="utf-8") as log:
                t = time.time()
                done = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, env=env,
                                      timeout=args.timeout)
            took = time.time() - t
            if paused():
                # stopped by the pause, which discards what this run wrote
                return p["id"], took, -2
            record.unlink(missing_ok=True)
            said = (folder / "log.txt").read_text(encoding="utf-8", errors="replace")
            starved = [m for m in STARVED if m in said]
            print(f"{time.strftime('%H:%M:%S')} {p['id']} {p['pages']} page(s) {took:.0f} s "
                  f"exit {done.returncode}" + (f" STARVED ({starved[0]}), attempt {attempt}"
                                               if starved else ""), flush=True)
            if not starved:
                return p["id"], took, done.returncode
            # The machine ran out of memory or disk, not the reader: nothing of
            # this run is kept, or a later --reuse would build on a page that
            # failed for a reason that is not the page's.
            import shutil

            shutil.rmtree(root / "work" / p["id"], ignore_errors=True)
            for name in ("reading.musicxml", "reading.doubts.json", "reading.time.json"):
                (folder / name).unlink(missing_ok=True)
            time.sleep(300)
        return p["id"], took, -1

    with ThreadPoolExecutor(args.parallel) as pool:
        for _ in pool.map(one, todo):
            pass
    return 0


# ------------------------------------------------------------- scoring

# What a bar the drawing differs from is wrong in, by the first thing `confirm.hold` says.
FAULTS = [
    ("metre", r"^the original draws \d+/\d+ and the reading has"),
    ("heads in the bar", r"head\(s\) in this bar"),
    ("rests in the bar", r"rest\(s\) in this bar"),
    ("heads on a stem", r"head\(s\) on one stem"),
    ("pitch (place)", r"step\(s\) (higher|lower)"),
    ("clef", r"clef in force"),
    ("accidental", r"sounds .* by the signs drawn"),
    ("grace notes", r"small head\(s\)"),
    ("roll strokes", r"stroke\(s\) of a roll"),
    ("rest for note", r"the original draws a [\w -]*rest and the reading has a (?![\w -]*rest)"
                      r"|the original draws a (?![\w -]*rest)[\w -]+ and the reading has a [\w -]*rest"),
    ("bar's rest", r"and the reading a bar's rest"),
    ("value", r"the original draws a .* and the reading has a "),
]


def fault_of(why: list[str]) -> str:
    first = why[0] if why else ""
    for name, pattern in FAULTS:
        if re.search(pattern, first):
            return name
    return "other"


def reason_of(why: list[str]) -> str:
    """An unchecked bar's reason with its numbers taken out, to count by."""
    text = (why[0] if why else "") or "no reason given"
    return re.sub(r"\d+(\.\d+)?", "N", text)[:90]


def file_heads(tree) -> set[str]:
    """The numbers of the measures that open a line in the reading (the
    first measure, and each with a new system or page printed)."""
    part = tree.getroot().find("part")
    heads: set[str] = set()
    if part is None:
        return heads
    for k, m in enumerate(part.findall("measure")):
        node = m.find("print")
        if k == 0 or node is not None and "yes" in (node.get("new-system"), node.get("new-page")):
            heads.add(m.get("number") or "")
    return heads


def score_piece(root: Path, pid: str, read_dir: str = "read") -> dict | None:
    """Every measure of a piece's reading held against the PDF's own drawing
    (`confirm`, as `two_engines.held_against_drawing` does it), and counted:
    agrees, differs, could not be checked (with why), and the measures that
    no printed bar was given to (not lined up) or that stand on a page with
    no drawing.  Notes: heads drawn in the bars read off the drawing, and of
    them, those in bars that agree."""
    from xml.etree import ElementTree as ET

    from sheeets import confirm, drawn, noteheads, ruled
    from sheeets.transcribe import PageRead
    from sheeets.two_engines import seen_boxes

    folder, work = root / read_dir / pid, root / "work" / pid
    xml, sidecar = folder / "reading.musicxml", folder / "reading.doubts.json"
    if not xml.exists() or not sidecar.exists():
        return {"id": pid, "failed": True}
    report = json.loads(sidecar.read_text(encoding="utf-8"))
    spans = [PageRead(**p) for p in report["pages"]]
    tree = ET.parse(xml)
    source = root / "pdf" / f"{pid}.pdf"
    readings, pages = work / "first" / "xml", work / "first" / "pages"
    layers = drawn.layers(source, spans, noteheads.page_images(readings, pages, spans))
    boxes = seen_boxes(pages, spans)
    verdicts = confirm.check(tree, spans, layers, boxes) if layers else []
    staves = confirm.witness._staves(tree)
    total = sum(len(confirm.file_bars(part, staff)) for part, staff in staves)
    # a staff's measures on the pages that have a drawing (every part holds every measure)
    on_drawn = sum(span.measures for span in spans if span.page in layers) * len(staves)
    counts = Counter(v.what for v in verdicts)
    differs = [v for v in verdicts if v.what == confirm.DIFFERS]
    unchecked = [v for v in verdicts if v.what == confirm.UNCHECKED]
    numbers = {part.get("id") or "": [m.get("number") or "" for m in part.findall("measure")]
               for part in tree.getroot().findall("part")}

    def number_at(part_id: str, index: int) -> str:
        names = numbers.get(part_id) or ()
        return names[index] if index < len(names) else str(index)

    def number(v) -> str:
        return number_at(v.part, v.measure)

    # Every measure on a drawn page, by staff, with what the drawing said of
    # it: agrees, differs, unchecked, or not lined up (no verdict); for
    # `compare`, which lists the measures that agreed and no longer do.
    said = {(v.part, v.staff, v.measure): v.what for v in verdicts}
    states: list[list] = []
    for part, staff in staves:
        pid_ = part.get("id") or ""
        for span in spans:
            if span.page not in layers:
                continue
            for index in range(span.first_measure, span.first_measure + span.measures):
                states.append([pid_, staff, index, number_at(pid_, index),
                               said.get((pid_, staff, index), "not lined up")])
    drawn_heads = agreeing_heads = 0
    heads_printed = heads_on_heads = 0
    last_printed: int | None = None
    lining: list[dict] = []
    try:
        printed = confirm.read(tree, spans, layers, boxes, every=True) if layers else {}
        agree = {(v.staff, v.measure) for v in verdicts if v.what == confirm.AGREES}
        # Why a drawn page's measures were given no printed bar: the lines
        # the drawing's staff finder found against the file's lines there.
        first = staves[0][0] if staves else None
        for span in spans:
            if span.page not in layers or first is None:
                continue
            mine = [one for one in printed.get(0, []) if one.number == span.page]
            given = sum(len(one.indices) for one in mine)
            lines = len({id(one.line) for one in mine})
            rows = len(confirm._file_lines(first, span.first_measure, span.measures))
            bars = sum(one.count or 0 for one in mine)
            layer = confirm._apart(layers[span.page], len(staves))    # as `confirm._lines` sees it
            found = ruled.staves(layer, span.page)
            ys = sorted(f.y for f in found)
            # A five-line staff taken as five one-line staves: neighbours a
            # staff space apart (a multi-bar rest's bar drawn as a thick line
            # a little off the middle line breaks the five rows, 2026-12-08).
            split = sum(1 for k, y in enumerate(ys) if any(
                abs(y - o) <= 1.5 * found[0].space for o in ys[max(0, k - 1):k] + ys[k + 1:k + 2]))
            # A staff with a multi-bar rest's bar on it and no barline found.
            rest_lines = sum(1 for f in found if ruled._thick(layer, f) and not ruled.barlines(layer, f))
            lining.append({"page": span.page, "lines_drawn": lines, "lines_file": rows,
                           # what the staff finder saw: staves, and those with a barline
                           "staves": len(found),
                           "staves_with_bars": sum(1 for f in found if ruled.barlines(layer, f)),
                           "one_line_neighbours": split, "rest_lines_without_bars": rest_lines,
                           # bars whose count the drawing could not read (a rest's number, mostly)
                           "unread_counts": sum(1 for one in mine
                                                if one.bar is not None and one.bar.count is None),
                           "bars_drawn": bars, "measures": span.measures, "given": given,
                           "why": ("whole" if given >= span.measures else
                                   # confirm.read gives nothing where `learn` finds no music font
                                   "no music font learnt" if not printed else
                                   "no staff found" if not lines and not found else
                                   "more staves found than the file has lines"
                                   if len(found) > rows * len(staves) else
                                   "fewer staves found than the file has lines"
                                   if len(found) < rows * len(staves) else
                                   "staves without barlines" if lines != rows else
                                   "bars differ" if bars != span.measures else "part")})
        # Printed line-head numbers that land on a line head of the reading
        # (the drawing's number at a line's head, held against the measures
        # that open the reading's lines), and the last bar the drawing
        # numbers: its last numbered line's number plus the bars after it.
        heads = file_heads(tree)
        lines_seen = {id(one.line): one.line for one in printed.get(0, []) if one.line is not None}
        numbered = [line for line in lines_seen.values() if line.number is not None]
        for line in numbered:
            heads_printed += 1
            heads_on_heads += str(line.number) in heads
        if numbered:
            last = max(numbered, key=lambda line: (line.page, line.y))
            # unknown where that line holds a rest whose count is not read
            if last.number == max(line.number for line in numbered) and all(
                    b.count is not None for b in last.bars):
                last_printed = last.number + sum(b.count for b in last.bars) - 1
        for row, bars in printed.items():
            staff = staves[row][1]
            for one in bars:
                if one.page is None or one.count != 1 or not one.indices:
                    continue
                heads = sum(len(e.heads) for e in one.page.events if not e.rest)
                drawn_heads += heads
                if all((staff, i) in agree for i in one.indices):
                    agreeing_heads += heads
    except Exception as exc:                    # the counts of bars stand without it
        drawn_heads = agreeing_heads = -1
        print(f"{pid}: notes not counted ({exc})", file=sys.stderr)
    opened = [d for d in report["doubts"] if not d.get("resolved")]
    return {
        "id": pid, "failed": False, "pages": len(spans), "drawn_pages": len(layers),
        "measures": total, "on_drawn_pages": on_drawn,
        "agrees": counts[confirm.AGREES], "differs": counts[confirm.DIFFERS],
        "unchecked": counts[confirm.UNCHECKED],
        "not_lined_up": max(0, on_drawn - len(verdicts)),
        "notes_drawn": drawn_heads, "notes_in_agreeing_bars": agreeing_heads,
        "open_doubts": len(opened),
        "heads_printed": heads_printed, "heads_on_reading_heads": heads_on_heads,
        # measures of one staff against the last bar the drawing numbers
        "last_printed": last_printed,
        "measures_per_staff": total // max(1, len(staves)),
        "errno": sum(1 for w in report.get("warnings", []) if "Errno" in w),
        "measure_states": states,
        # characters the drawing knows as digits (time signatures, rest counts, bar numbers)
        "digits_known": len(ruled.digits(layers, boxes)) if layers else 0,
        "doubt_kinds": dict(Counter(d["kind"] for d in opened)),
        "faults": [{"bar": number(v), "staff": v.staff, "page": v.page, "class": fault_of(v.why),
                    "why": v.why[:2]} for v in differs],
        "reasons": dict(Counter(reason_of(v.why) for v in unchecked)),
        "lining": lining,
        "warnings": report.get("warnings", [])[:10],
    }


def score(args) -> int:
    root = Path(args.set)
    rows = []
    for p in chosen(root, args.side, args.classes, args.only):
        try:
            row = score_piece(root, p["id"], args.read)
        except Exception as exc:
            row = {"id": p["id"], "failed": True, "error": repr(exc)[:300]}
        row.update(side=p["side"], klass=p["klass"], family=p["family"])
        rows.append(row)
        if p["side"] != "held-out":         # a held-out piece is seen as totals only
            print(p["id"], {k: row.get(k) for k in ("agrees", "differs", "unchecked", "not_lined_up",
                                                     "notes_drawn", "open_doubts", "failed")},
                  file=sys.stderr, flush=True)
    out = root / "scores" / f"{args.tag}-{args.side}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    if args.side == "finding":
        summarise(rows, faults=True)
    else:
        totals_only(rows)
    return 0


def totals_only(rows: list[dict]) -> None:
    """The sums and nothing per piece, page or bar: what may be seen of a
    held-out set."""
    good = [r for r in rows if not r.get("failed")]
    keys = ("measures", "on_drawn_pages", "agrees", "differs", "unchecked", "not_lined_up",
            "notes_drawn", "notes_in_agreeing_bars", "open_doubts", "heads_printed",
            "heads_on_reading_heads", "errno")
    sums = {k: sum(max(0, r.get(k) or 0) for r in good) for k in keys}
    print(f"{len(rows)} pieces, {len(rows) - len(good)} with no reading; {sums}")


def with_scorer(snapshot: str, argv: list[str]) -> int:
    """Score with another copy of the code: the snapshot's own tool, its own
    `src` first on the path, the same arguments less `--scorer`."""
    rest, skip = [], False
    for a in argv:
        if skip:
            skip = False
            continue
        if a == "--scorer":
            skip = True
            continue
        if a.startswith("--scorer="):
            continue
        rest.append(a)
    tool = Path(snapshot) / "tools" / "backup_set.py"
    if not tool.exists():
        raise SystemExit(f"no scorer at {tool}")
    return subprocess.call([sys.executable, "-I", str(tool), *rest])


def compare(args) -> int:
    """Two score files of one set (`score`), measure by measure: how each
    measure's verdict moved (agrees / differs / unchecked / not lined up),
    every measure that agreed before and does not now, the printed line heads
    on the reading's line heads, and each piece's measures against the last
    bar its drawing numbers."""
    before = {r["id"]: r for r in json.loads(Path(args.before).read_text(encoding="utf-8"))}
    after = {r["id"]: r for r in json.loads(Path(args.after).read_text(encoding="utf-8"))}
    moves: Counter = Counter()
    lost: list[str] = []
    farther: list[str] = []
    heads = [0, 0, 0, 0]               # printed and on heads, before and after
    for pid in sorted(set(before) | set(after)):
        b, a = before.get(pid) or {}, after.get(pid) or {}
        if b.get("failed") != a.get("failed"):
            moves[f"reading {'lost' if a.get('failed') else 'gained'}"] += 1
        old = {(m[0], m[1], m[3]): m[4] for m in b.get("measure_states", [])}
        new = {(m[0], m[1], m[3]): m[4] for m in a.get("measure_states", [])}
        for key in set(old) | set(new):
            was, now = old.get(key, "absent"), new.get(key, "absent")
            moves[(was, now)] += 1
            if was == "agrees" and now != "agrees":
                lost.append(f"{pid} staff {key[1]} bar {key[2]}: agrees -> {now}")
        heads[0] += b.get("heads_printed") or 0
        heads[1] += b.get("heads_on_reading_heads") or 0
        heads[2] += a.get("heads_printed") or 0
        heads[3] += a.get("heads_on_reading_heads") or 0
        lp_b, lp_a = b.get("last_printed"), a.get("last_printed")
        if lp_b and lp_a and b.get("measures_per_staff") and a.get("measures_per_staff"):
            if abs(a["measures_per_staff"] - lp_a) > abs(b["measures_per_staff"] - lp_b):
                farther.append(f"{pid}: {b['measures_per_staff']} -> {a['measures_per_staff']} measures, "
                               f"last printed bar {lp_b} -> {lp_a}")
    states = ("agrees", "differs", "unchecked", "not lined up", "absent")
    if args.totals:
        print(f"agrees -> other: {len(lost)}; heads on heads {heads[1]} of {heads[0]} -> "
              f"{heads[3]} of {heads[2]}; pieces farther from their last printed bar: {len(farther)}")
        for was in states:
            print(f"  {was:>13}: " + ", ".join(f"{now} {moves[(was, now)]}" for now in states
                                              if moves[(was, now)]))
        return 0
    print("measure verdicts, before (rows) -> after:")
    for was in states:
        row = ", ".join(f"{now} {moves[(was, now)]}" for now in states if moves[(was, now)])
        if row:
            print(f"  {was:>13}: {row}")
    for k, v in moves.items():
        if isinstance(k, str):
            print(f"  {k}: {v}")
    print(f"printed line heads on a line head of the reading: {heads[1]} of {heads[0]} -> {heads[3]} of {heads[2]}")
    print(f"pieces whose measures moved away from their last printed bar: {len(farther)}")
    for f in farther:
        print("   " + f)
    print(f"measures that agreed and no longer do: {len(lost)}")
    for line in lost[:args.list]:
        print("   " + line)
    return 1 if lost else 0


def summarise(rows: list[dict], faults: bool) -> None:
    good = [r for r in rows if not r.get("failed")]
    keys = ("measures", "on_drawn_pages", "agrees", "differs", "unchecked", "not_lined_up",
            "notes_drawn", "notes_in_agreeing_bars", "open_doubts")
    sums = {k: sum(max(0, r.get(k) or 0) for r in good) for k in keys}
    print(f"{len(rows)} pieces, {len(rows) - len(good)} with no reading; {sums}")
    lined: Counter = Counter()
    lost: Counter = Counter()
    for r in good:
        for page in r.get("lining", []):
            lined[page["why"]] += 1
            lost[page["why"]] += page["measures"] - page["given"]
    print("  drawn pages by how they were lined up (pages, measures given no printed bar): "
          + ", ".join(f"{k} {lined[k]} ({lost[k]})" for k, _ in lined.most_common()))
    pages = [(r["id"], page) for r in good for page in r.get("lining", [])]
    split = [(i, p) for i, p in pages if p.get("one_line_neighbours")]
    rests = [(i, p) for i, p in pages if p.get("rest_lines_without_bars")]
    print(f"  pages with a staff taken as one-line staves: {len(split)} in "
          f"{len({i for i, _ in split})} pieces ({sum(p['measures'] - p['given'] for _, p in split)} "
          f"measures not lined up); with a multi-bar rest's staff and no barline: {len(rests)} pages in "
          f"{len({i for i, _ in rests})} pieces ({sum(p['rest_lines_without_bars'] for _, p in rests)} staves, "
          f"{sum(p['measures'] - p['given'] for _, p in rests)} measures not lined up)")
    unread = [(i, p) for i, p in pages if p.get("unread_counts") and p["why"] != "whole"]
    print(f"  pages not lined up whole with a bar whose count the drawing could not read: {len(unread)} "
          f"in {len({i for i, _ in unread})} pieces ({sum(p['unread_counts'] for _, p in unread)} bars, "
          f"{sum(p['measures'] - p['given'] for _, p in unread)} measures not lined up)")
    if not faults:
        return
    by: Counter = Counter()
    pieces: dict[str, set] = defaultdict(set)
    examples: dict[str, list] = defaultdict(list)
    for r in good:
        for f in r["faults"]:
            by[f["class"]] += 1
            pieces[f["class"]].add(r["id"])
            if len(examples[f["class"]]) < 6:
                examples[f["class"]].append(f"{r['id']} bar {f['bar']}: {f['why'][0][:80]}")
    for name, n in by.most_common():
        print(f"  {name}: {n} bars in {len(pieces[name])} pieces")
        for e in examples[name]:
            print(f"      {e}")
    reasons: Counter = Counter()
    for r in good:
        reasons.update(r["reasons"])
    print("  unchecked, why:")
    for why, n in reasons.most_common(15):
        print(f"    {n:5d}  {why}")
    kinds: Counter = Counter()
    holders: dict[str, set] = defaultdict(set)
    for r in good:
        kinds.update(r.get("doubt_kinds", {}))
        for k in r.get("doubt_kinds", {}):
            holders[k].add(r["id"])
    print("  open doubts by kind (pieces):")
    for kind, n in kinds.most_common(15):
        print(f"    {n:5d}  {kind} ({len(holders[kind])})")


def robust(args) -> int:
    """For scans, where there is no drawing to hold a bar against: what a
    reading survived.  Pages the engine failed on, a reading that crashed
    (no sidecar), the doubts that say bars are missing against the printed
    bar numbers (`missing-bars`, `bar-count`), and open doubts a page.
    Robustness, not accuracy."""
    root = Path(args.set)
    rows = []
    for p in chosen(root, args.side, args.classes, args.only):
        folder = root / args.read / p["id"]
        sidecar = folder / "reading.doubts.json"
        log = (folder / "log.txt").read_text(encoding="utf-8", errors="replace") \
            if (folder / "log.txt").exists() else ""
        timing = json.loads((folder / "reading.time.json").read_text()) \
            if (folder / "reading.time.json").exists() else {}
        row = {"id": p["id"], "pages": p["pages"], "seconds": timing.get("seconds"),
               "exit": timing.get("code"), "crashed": not sidecar.exists(),
               "failed_page_lines": len(re.findall(r"FAILED page \d+", log)),
               "starved": any(m in log for m in STARVED)}
        if sidecar.exists():
            report = json.loads(sidecar.read_text(encoding="utf-8"))
            opened = [d for d in report["doubts"] if not d.get("resolved")]
            kinds = Counter(d["kind"] for d in opened)
            row.update(measures=report["measures"], open_doubts=len(opened),
                       open_per_page=round(len(opened) / max(1, p["pages"]), 1),
                       pages_failed=kinds.get("page-failed", 0),
                       missing_bars=kinds.get("missing-bars", 0), bar_count=kinds.get("bar-count", 0),
                       # bars the printed bar numbers want and the reading lacks (`bar-count`)
                       bars_short=sum(int(n) for d in opened if d["kind"] == "bar-count" for n in
                                      re.findall(r"(\d+) bar\(s\) the original has and the recognition "
                                                 r"does not", d["detail"])),
                       kinds=dict(kinds.most_common(8)))
        rows.append(row)
        if p["side"] != "held-out":         # a held-out piece is seen as totals only
            print(row, flush=True)
    out = root / "scores" / f"{args.tag}-robust-{args.side}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    done = [r for r in rows if not r["crashed"]]
    print(f"{len(rows)} pieces, {sum(r['pages'] for r in rows)} pages; crashed {len(rows) - len(done)}; "
          f"pages failed {sum(r.get('pages_failed', 0) for r in done)}; "
          f"missing-bars doubts {sum(r.get('missing_bars', 0) for r in done)}, "
          f"bar-count {sum(r.get('bar_count', 0) for r in done)} "
          f"({sum(r.get('bars_short', 0) for r in done)} bars short of the printed numbers, of "
          f"{sum(r.get('measures', 0) for r in done)} read); open doubts "
          f"{sum(r.get('open_doubts', 0) for r in done)} over {sum(r['pages'] for r in done)} pages")
    return 0


# ------------------------------------------------------------- the CLI

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="command", required=True)
    pr = sub.add_parser("prepare", help="extract, classify and split")
    pr.add_argument("--msb", required=True)
    pr.add_argument("--set", required=True)
    pr.add_argument("--private", required=True, help="the id-to-title map (a gitignored file)")
    pr.add_argument("--seen", default="", help="titles of works used to tune the reading, ';'-separated")
    pr.add_argument("--seed", type=int, default=20261208)
    pr.add_argument("--no-staves", dest="staves", action="store_false")
    pr.add_argument("--reuse", action="store_true", help="keep the counts a manifest already has")
    for name in ("read", "score", "robust"):
        one = sub.add_parser(name)
        one.add_argument("--set", required=True)
        one.add_argument("--side", default="finding",
                         choices=("finding", "held-out", "held-out-A", "held-out-B", "all"))
        one.add_argument("--classes", default="drawn,font-drawn")
        one.add_argument("--only", default="", help="ids, ','-separated")
        if name == "read":
            one.add_argument("--parallel", type=int, default=2)
            one.add_argument("--jobs", type=int, default=3, help="pages at a time within a piece")
            one.add_argument("--copisteria", default="copisteria-gpu")
            one.add_argument("--timeout", type=int, default=4 * 3600)
            one.add_argument("--again", action="store_true")
            one.add_argument("--commit", type=float, default=12.0,
                             help="GB of commit to wait for before each piece")
            # C: holds the paging file; under 8 GB free it cannot grow and
            # readings fail (2026-12-08; the campaign plan, section 6)
            one.add_argument("--disk", type=float, default=8.0, help="GB free on C: to wait for")
            one.add_argument("--into", default="read",
                             help="the folder in the set the readings go to (read-<tag>), so a "
                                  "baseline is never overwritten")
            one.add_argument("--names", default="",
                             help="a JSON file of id -> the upload's file name without its ending, "
                                  "passed as `name` as the worker does (private: keep it in the set)")
        else:
            one.add_argument("--tag", default="baseline")
            one.add_argument("--read", default="read", help="the folder of readings to score")
            one.add_argument("--scorer", default="",
                             help="a snapshot of the code (its src and tools) to score with: the "
                                  "campaign's frozen scorer, so a fix to the drawing's reader does "
                                  "not grade itself")
    ro = sub.add_parser("read-one")
    ro.add_argument("--pdf", required=True)
    ro.add_argument("--out", required=True)
    ro.add_argument("--work", required=True)
    ro.add_argument("--jobs", type=int, default=3)
    ro.add_argument("--name", default="", help="the upload's file name without its ending")
    ha = sub.add_parser("halves", help="split the held-out side into halves A and B")
    ha.add_argument("--set", required=True)
    ha.add_argument("--seed", type=int, default=20261209)
    ha.add_argument("--again", action="store_true")
    co = sub.add_parser("compare", help="two score files of one set, measure by measure")
    co.add_argument("before")
    co.add_argument("after")
    co.add_argument("--list", type=int, default=200, help="how many lost measures to list")
    co.add_argument("--totals", action="store_true",
                    help="totals only, nothing per piece or measure (a held-out set)")
    args = ap.parse_args(argv)
    if getattr(args, "scorer", "") and args.command in ("score", "robust"):
        return with_scorer(args.scorer, list(argv if argv is not None else sys.argv[1:]))
    return {"prepare": prepare, "read": read, "read-one": read_one, "score": score,
            "robust": robust, "compare": compare, "halves": halves}[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
