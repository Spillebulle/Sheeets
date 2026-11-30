"""Score the reading of a page's front matter against pages whose words are known.

Titles, subtitles, names, the part's name, the copyright line and where each
movement starts are engraved with LilyPond from a seed, so every word on the
page is known; the page is then read by `sheeets.front_read` as it is (a PDF
with its own text), as a clean image (so that the words have to be read by
OCR), and as a simulated photocopy, and each field is scored:

    exact     the words as printed (runs of spaces aside)
    near      the same words but for case, or one or two characters
    wrong     something else was read as this field
    missing   the page prints it and nothing was read as it
    invented  nothing is printed and something was read as it

and, separately, whether what was read was *written* (the reader was sure) or
only *offered* (a doubt with a suggestion).

    python tools/frontmatter.py --workdir work/frontmatter            # all three inputs
    python tools/frontmatter.py --workdir work/frontmatter --only 07
    python tools/frontmatter.py --workdir work/frontmatter --inputs photocopy --show

No OMR engine is needed: the front matter is read from the page image and the
staves `detect/` finds, not from the engines' output.  `--engine audiveris`
also puts a few pieces through `sheeets.transcribe` and scores the *bar* each
movement was placed at, which does need one.

The limits are those of `tools/roundtrip.py` and then some: one engraver,
three layouts, simulated damage, and words chosen here.  **A figure from this
is a ceiling.**  Real title pages are set in display type, in capitals, with
a publisher's furniture round them; `NOTES.md`, "Front matter", has the count
on real pages, read by eye.
"""

from __future__ import annotations

import argparse
import difflib
import json
import random
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sheeets.engrave import _spawn  # noqa: E402

FIELDS = ("title", "subtitle", "composer", "arranger", "lyricist", "part", "rights",
          "dedication")

# Words for the pages.  Invented, or the plain names of very old works; no
# title here is a file in the fleet.
TITLES = [
    "The Old Mill Stream", "March of the Lanterns", "Nocturne", "Suite in Three Parts",
    "A Winter's Tale", "Fanfare and Chorale", "Three Northern Dances", "Song Without Words",
    "The River at Dusk", "Concert Piece No. 2", "Morning on the Fjord", "Variations on a Folk Tune",
    "Little Serenade", "HYMN TO THE SEA", "Intrada", "Rondo alla Turca", "The Clockmaker",
    "Sonatina in G", "FESTIVE OVERTURE", "Lullaby for a Small Bear", "Scenes from the Harbour",
    "Prelude and Fugue", "Elegy", "CASTLE ON THE HILL", "Two Pieces for Band",
    "Divertimento", "The Long Road Home", "Midsummer Waltz", "Toccata", "Aubade",
]
SUBTITLES = ["for brass band", "from the incidental music", "Op. 14", "a concert march",
             "Suite No. 1", "for wind ensemble and percussion", "(1923)", "Three sketches",
             "Theme and four variations", "for young players"]
PEOPLE = ["Johann Meier", "Clara Lindqvist", "A. R. Holloway", "Peter van Dalen", "Maria Castell",
          "J. P. Whitcombe", "Edvard Solheim", "Thomas Arkwright", "Helen M. Byrne",
          "Anton Ruzicka", "George F. Tanner", "Ingrid Aasen", "W. T. Rimmer", "Louis Carpentier"]
DATES = ["", "", "", " (1834-1901)", " (b. 1961)", " (1756-1791)"]
ARR_WORDS = ["arr. {}", "Arr. {}", "Arranged by {}", "arr.: {}", "trans. {}", "ed. {}",
             "Transcribed by {}", "arr. by {}"]
LYR_WORDS = ["Words by {}", "Text: {}", "Lyrics by {}", "Words: {}"]
PARTS = ["Percussion 1", "Percussion 2", "Timpani", "Solo Cornet", "2nd Horn in F", "Euphonium",
         "Drum Set", "Flute 1", "Violin II", "Bass Trombone", "Glockenspiel", "Snare Drum",
         "Mallets", "Clarinet in Bb 1", "Tuba", "1st Trumpet", "Alto Saxophone", "Timpani in F, C",
         "Bass Drum", "Xylophone", "Soprano Cornet", "Flugelhorn", "Baritone 1", "Cymbals",
         "Viola", "Bassoon", "Oboe", "Horn 3", "Triangle", "Vibraphone"]
RIGHTS = ["Copyright 1987 by Northfield Music Press. All Rights Reserved.",
          "(c) 2019 Example Editions, Oslo", "Copyright 2004 Harbour Lane Publishing",
          "Public Domain", "(c) 1998 by the composer. Printed in Norway."]
DEDICATIONS = ["for my mother", "To the Town Band on its centenary", "In memoriam H. K.",
               "Dedicated to Anna"]
MOVEMENTS = [["I. Allegro", "II. Andante", "III. Presto"],
             ["1. Prelude", "2. Air", "3. Gigue", "4. Finale"],
             ["No. 1 - March", "No. 2 - Waltz", "No. 3 - Galop"],
             ["I", "II", "III"],
             ["Intrada", "Chorale", "Dance"],
             ["I. Morning", "II. Noon"],
             ["1. Moderato", "2. Lento", "3. Vivace"]]
TEMPI = ["Allegro", "Andante", "Moderato", "Allegro con brio", "Adagio", "Presto", "Lento",
         "Tempo di marcia", "Vivace", "Allegretto", "Maestoso", "Andante cantabile", "Largo",
         "Con moto", "Allegro moderato"]
STYLES = ("lily", "part", "band")
HEADINGS = ("piece", "centred", "page")     # how a movement's title is printed
CLEFS = ("treble", "bass", "percussion")


def make_piece(seed: int) -> dict:
    """One piece: what is printed, and how."""
    rng = random.Random(seed * 7919 + 13)
    people = rng.sample(PEOPLE, 3)
    style = STYLES[seed % len(STYLES)]
    truth = {"title": TITLES[seed % len(TITLES)]}
    if rng.random() < 0.6:
        truth["subtitle"] = rng.choice(SUBTITLES)
    if rng.random() < 0.9:
        truth["composer"] = people[0] + rng.choice(DATES)
    if rng.random() < 0.55:
        truth["arranger"] = rng.choice(ARR_WORDS).format(people[1])
    if rng.random() < 0.25:
        truth["lyricist"] = rng.choice(LYR_WORDS).format(people[2])
    if rng.random() < 0.75 or style != "lily":
        truth["part"] = PARTS[(seed * 5 + 3) % len(PARTS)]
    if rng.random() < 0.5:
        truth["rights"] = rng.choice(RIGHTS)
    if rng.random() < 0.2:
        truth["dedication"] = rng.choice(DEDICATIONS)
    several = rng.random() < 0.5
    titles = rng.choice(MOVEMENTS) if several else [""]
    heading = HEADINGS[(seed // 2) % len(HEADINGS)] if several else ""
    movements = []
    for title in titles:
        movements.append({
            "title": title,
            "tempo": rng.choice(TEMPI) if rng.random() < 0.7 else "",
            "bars": rng.randrange(9, 22),
            "metre": rng.choice(["4/4", "3/4", "2/4", "6/8"]),
            "key": rng.choice(["c", "g", "f", "d", "bes", "ees"]),
        })
    return {"name": f"fm-{seed:02d}", "seed": seed, "style": style, "heading": heading,
            "clef": CLEFS[seed % len(CLEFS)], "sans": seed % 4 == 3,
            "truth": {**truth, "movements": movements}}


def _quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _music(rng: random.Random, movement: dict, clef: str) -> str:
    beats, unit = (int(x) for x in movement["metre"].split("/"))
    pitches = ["c'", "d'", "e'", "f'", "g'", "a'", "b'", "c''"] if clef != "bass" else \
        ["c", "d", "e", "f", "g", "a", "b", "c'"]
    bars = []
    for _ in range(movement["bars"]):
        if unit == 8:
            cells = rng.choice([["4.", "4."], ["8", "8", "8", "4."], ["4", "8", "4", "8"]])
        else:
            cells = []
            for _beat in range(beats):
                cells.extend(rng.choice([["4"], ["8", "8"], ["4"], ["8", "16", "16"]]))
        bars.append(" ".join(rng.choice(pitches) + length for length in cells))
    tempo = f"\\tempo {_quote(movement['tempo'])} " if movement["tempo"] else ""
    head = f"\\clef {clef} " + (f"\\key {movement['key']} \\major " if clef != "percussion" else "")
    return (f"{{ {head}\\time {movement['metre']} {tempo}\n    "
            + " |\n    ".join(bars) + ' \\bar "|." }')


_PART_TITLES = r"""
  bookTitleMarkup = \markup \column {
    \fill-line { \fromproperty #'header:dedication }
    \vspace #0.5
    \fill-line { \bold \fromproperty #'header:instrument
                 \abs-fontsize #22 \bold \fromproperty #'header:title \null }
    \vspace #0.4
    \fill-line { \abs-fontsize #13 \fromproperty #'header:subtitle }
    \vspace #0.6
    \fill-line { \fromproperty #'header:poet \fromproperty #'header:composer }
    \fill-line { \null \fromproperty #'header:arranger }
    \vspace #0.6
  }
"""
_BAND_TITLES = r"""
  bookTitleMarkup = \markup \column {
    \fill-line { \box \pad-markup #0.4 \abs-fontsize #12 \bold \fromproperty #'header:instrument
                 \null \fromproperty #'header:composer }
    \fill-line { \italic \fromproperty #'header:dedication }
    \vspace #0.3
    \fill-line { \abs-fontsize #26 \bold \fromproperty #'header:title }
    \vspace #0.3
    \fill-line { \abs-fontsize #12 \italic \fromproperty #'header:subtitle }
    \vspace #0.4
    \fill-line { \fromproperty #'header:poet \fromproperty #'header:arranger }
    \vspace #0.8
  }
"""


def lilypond(piece: dict) -> str:
    """The piece as LilyPond source: one `\\score` a movement."""
    truth = piece["truth"]
    rng = random.Random(piece["seed"])
    header = {"title": truth["title"], "subtitle": truth.get("subtitle"),
              "composer": truth.get("composer"), "arranger": truth.get("arranger"),
              "poet": truth.get("lyricist"), "instrument": truth.get("part"),
              "copyright": truth.get("rights"), "dedication": truth.get("dedication")}
    lines = ['\\version "2.24.0"', "#(set-global-staff-size 20)", "\\paper {",
             '  #(set-paper-size "a4")', "  tagline = ##f"]
    if piece["sans"]:
        lines.append('  property-defaults.fonts.serif = "Arial"')
    if piece["style"] == "part":
        lines.append(_PART_TITLES)
    elif piece["style"] == "band":
        lines.append(_BAND_TITLES)
    lines.append("}")
    lines.append("\\header {")
    lines += [f"  {key} = {_quote(value)}" for key, value in header.items() if value]
    lines.append("}")
    staff = "DrumStaff" if False else "Staff"
    for k, movement in enumerate(truth["movements"]):
        title = movement["title"]
        if k and piece["heading"] == "page":
            lines.append("\\pageBreak")
        if title and piece["heading"] in ("centred", "page"):
            lines.append(f"\\markup \\vspace #1")
            lines.append(f"\\markup \\fill-line {{ \\bold \\large {_quote(title)} }}")
        lines.append("\\score {")
        lines.append(f"  \\new {staff} {_music(rng, movement, piece['clef'])}")
        if title and piece["heading"] == "piece":
            lines.append(f"  \\header {{ piece = {_quote(title)} }}")
        lines.append("  \\layout { }")
        lines.append("}")
    return "\n".join(lines) + "\n"


def engrave(piece: dict, holder: Path, reuse: bool = True) -> Path:
    holder.mkdir(parents=True, exist_ok=True)
    pdf = holder / "piece.pdf"
    ly = holder / "piece.ly"
    source = lilypond(piece)
    if reuse and pdf.exists() and ly.exists() and ly.read_text(encoding="utf-8") == source:
        return pdf
    ly.write_text(source, encoding="utf-8")
    run = subprocess.run(
        [*_spawn("lilypond"), "-dno-point-and-click", "-o", str(holder / "piece"), str(ly)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    if not pdf.exists():
        raise RuntimeError(f"lilypond wrote no PDF: {run.stderr[-800:]}")
    (holder / "truth.json").write_text(json.dumps(piece, indent=2), encoding="utf-8")
    return pdf


def as_images(pdf: Path, folder: Path, dpi: int = 300) -> Path:
    """The PDF's pages as plain images: the same page with no text to copy."""
    import pymupdf
    from PIL import Image

    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.png"):
        old.unlink()
    with pymupdf.open(pdf) as document:
        for index, page in enumerate(document):
            pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
            Image.frombytes("L", (pix.width, pix.height), pix.samples).save(
                folder / f"page{index + 1:03d}.png", dpi=(dpi, dpi))
    return folder


# ------------------------------------------------------------------ scoring


def _plain(text: str) -> str:
    return " ".join((text or "").split())


def grade(printed: str | None, read: str | None) -> str:
    printed, read = _plain(printed or ""), _plain(read or "")
    if not printed:
        return "invented" if read else "none"
    if not read:
        return "missing"
    if printed == read:
        return "exact"
    a, b = printed.casefold(), read.casefold()
    if a == b:
        return "near"
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    wrong = max(len(a), len(b)) - sum(block.size for block in matcher.get_matching_blocks())
    return "near" if wrong <= 2 and len(a) >= 4 else "wrong"


def score(piece: dict, reading) -> dict:
    """One piece's fields graded, and its movements."""
    truth = piece["truth"]
    row: dict = {"name": piece["name"], "fields": {}, "written": {}}
    for name in FIELDS:
        item = reading.best(name)
        offered = reading.offered(name)
        text = item.text if item is not None else (offered.text if offered is not None else "")
        row["fields"][name] = grade(truth.get(name), text)
        row["written"][name] = item is not None
        if row["fields"][name] not in ("exact", "none"):
            row.setdefault("detail", {})[name] = [truth.get(name, ""), text]
    printed = [m for m in truth["movements"]]
    several = len(printed) > 1
    found = reading.movements
    row["movements_printed"] = len(printed) if several else 0
    row["movements_read"] = len(found)
    # A boundary is right when it heads the movement in the same place in the
    # order; its title is graded like any field.
    titles = []
    if several:
        want = printed[1:] if not printed[0]["title"] else printed
        have = [m for m in found]
        if printed[0]["title"] and (not have or not have[0].first):
            have = [None, *have]        # the first movement's title was not read
        elif not printed[0]["title"]:
            have = [m for m in have if not m.first]
        for k, movement in enumerate(want):
            got = have[k] if k < len(have) else None
            titles.append(grade(movement["title"] or None, got.title if got else ""))
        row["boundaries_right"] = sum(1 for k in range(len(want)) if k < len(have) and have[k])
        row["boundaries_wanted"] = len(want)
        row["boundaries_extra"] = max(0, len(have) - len(want))
    else:
        row["boundaries_right"] = row["boundaries_wanted"] = 0
        row["boundaries_extra"] = len([m for m in found if not m.first])
    row["movement_titles"] = titles
    tempi = []
    read_tempi = [_plain(t.text) for t in reading.items if t.role == "tempo"]
    for movement in printed:
        if movement["tempo"]:
            tempi.append("exact" if movement["tempo"] in read_tempi else
                         "near" if any(grade(movement["tempo"], t) == "near" for t in read_tempi)
                         else "missing")
    row["tempi"] = tempi
    row["tempi_extra"] = max(0, len(read_tempi) - sum(1 for m in printed if m["tempo"]))
    return row


def table(rows: list[dict], label: str) -> str:
    out = [f"-- {label}: {len(rows)} piece(s)",
           f"{'field':<12}{'printed':>8}{'exact':>7}{'near':>6}{'wrong':>7}{'missing':>9}"
           f"{'invented':>10}{'written':>9}{'  written and wrong'}"]
    for name in FIELDS:
        grades = [row["fields"][name] for row in rows]
        printed = sum(1 for g in grades if g not in ("none", "invented"))
        written = sum(1 for row in rows if row["written"][name])
        bad = sum(1 for row in rows if row["written"][name]
                  and row["fields"][name] in ("wrong", "invented"))
        out.append(f"{name:<12}{printed:>8}{grades.count('exact'):>7}{grades.count('near'):>6}"
                   f"{grades.count('wrong'):>7}{grades.count('missing'):>9}"
                   f"{grades.count('invented'):>10}{written:>9}{bad:>8}")
    for name, key in (("mvt title", "movement_titles"), ("tempo", "tempi")):
        grades = [g for row in rows for g in row[key]]
        extra = sum(row.get("tempi_extra", 0) for row in rows) if key == "tempi" else 0
        out.append(f"{name:<12}{len(grades):>8}{grades.count('exact'):>7}{grades.count('near'):>6}"
                   f"{grades.count('wrong'):>7}{grades.count('missing'):>9}{extra:>10}")
    wanted = sum(row["boundaries_wanted"] for row in rows)
    right = sum(row["boundaries_right"] for row in rows)
    extra = sum(row["boundaries_extra"] for row in rows)
    out.append(f"movement starts: {right} of {wanted} found, {extra} that are not there")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workdir", default="work/frontmatter")
    parser.add_argument("--pieces", type=int, default=30)
    parser.add_argument("--first", type=int, default=0, help="the first seed")
    parser.add_argument("--only", default="")
    parser.add_argument("--inputs", default="pdf,image,photocopy")
    parser.add_argument("--show", action="store_true", help="print every field not exact")
    parser.add_argument("--tag", default="")
    parser.add_argument("--engine", default="",
                        help="also read the pieces with several movements through this "
                             "engine, and score the bar each movement is marked at")
    args = parser.parse_args(argv)

    import roundtrip
    from sheeets import front_read

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    workdir = Path(args.workdir)
    pieces = [make_piece(seed) for seed in range(args.first, args.first + args.pieces)]
    pieces = [p for p in pieces if not args.only or args.only in p["name"]]
    results: dict[str, list[dict]] = {}
    for how in filter(None, args.inputs.split(",")):
        rows = []
        for piece in pieces:
            holder = workdir / piece["name"]
            pdf = engrave(piece, holder)
            if how == "pdf":
                source: Path = pdf
            elif how == "image":
                source = holder / "pages-image"
                if not any(source.glob("*.png")):
                    as_images(pdf, source)
            else:
                source = holder / f"pages-{how}"
                if not any(source.glob("*.png")):
                    roundtrip.degrade(pdf, source, how)
            reading = front_read.read(source)
            row = score(piece, reading)
            (holder / f"read-{how}.json").write_text(
                json.dumps(reading.as_dict(), indent=2), encoding="utf-8")
            rows.append(row)
            if args.show:
                for name, (printed, read) in row.get("detail", {}).items():
                    print(f"  {piece['name']} {how} {name}: {row['fields'][name]}: "
                          f"printed {printed!r}, read {read!r}"
                          f"{'' if row['written'][name] else ' (offered)'}")
                if row["boundaries_right"] != row["boundaries_wanted"] or row["boundaries_extra"]:
                    print(f"  {piece['name']} {how} movements: {row['boundaries_right']} of "
                          f"{row['boundaries_wanted']}, {row['boundaries_extra']} extra "
                          f"({piece['heading']})")
        results[how] = rows
        print(table(rows, how))
    if args.tag:
        (workdir / f"results-{args.tag}.json").write_text(json.dumps(results, indent=2))
    if args.engine:
        placed(pieces, workdir, args.engine)
    return 0


def placed(pieces: list[dict], workdir: Path, engine: str) -> None:
    """Through `sheeets.transcribe`, to the file: is each movement marked at
    the bar it starts at?  The answer is the bars engraved before it."""
    from xml.etree import ElementTree as ET

    from sheeets import front_matter
    from sheeets.transcribe import transcribe

    right = wrong = unplaced = wanted = extra = 0
    for piece in pieces:
        movements = piece["truth"]["movements"]
        if len(movements) < 2:
            continue
        holder = workdir / piece["name"]
        try:
            result = transcribe(holder / "piece.pdf", holder / f"read-{engine}.musicxml",
                                engine=engine, readings=1, preview=False,
                                workdir=holder / f"work-{engine}", reuse=True)
        except Exception as exc:
            print(f"  {piece['name']}: not read ({exc})")
            continue
        tree = ET.parse(result.musicxml)
        marked = [m["measure"] for m in front_matter.movements(tree)]
        starts, at = [], 0
        for k, movement in enumerate(movements):
            if k or movement["title"]:
                starts.append(at)
            at += movement["bars"]
        bars = len(tree.getroot().find("part").findall("measure"))
        block = result.front_matter or {}
        missing = sum(1 for m in block.get("movements", []) if m["measure"] is None)
        good = sum(1 for s in starts if s in marked)
        right += good
        wanted += len(starts)
        unplaced += missing
        wrong += sum(1 for m in marked if m not in starts)
        print(f"  {piece['name']} ({piece['heading']}): {at} bars engraved, {bars} read; starts "
              f"at {starts}, marked at {marked}; {missing} read and not placed; fields written: "
              f"{sorted(r for r, e in block.get('fields', {}).items() if e['written'])}")
    print(f"movement starts through {engine}: {right} of {wanted} marked at their bar, {wrong} "
          f"marked at another bar, {unplaced} read off the page and not placed")


if __name__ == "__main__":
    raise SystemExit(main())
