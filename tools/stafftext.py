"""Score the words beside the staff, read off a picture, against pages whose
every word is known.

    python tools/stafftext.py --workdir work/stafftext                      # engraved, all inputs
    python tools/stafftext.py --workdir work/stafftext --engraver verovio --inputs clean
    python tools/stafftext.py --pdf part.pdf --workdir work/mypart          # a PDF with its own words

Two kinds of key.

*   **Engraved**: the music of `tools/roundtrip.py` with words put over and
    under it at known bars from a seed (tempo words, metronome marks, how to
    play, instruments, and sentences nobody has a list of), set by LilyPond or
    by Verovio.  The bar a text is written at is held against the bar it was
    put at, lined up by the notes.
*   **A PDF that carries its own words** (`--pdf`): its pages made into
    pictures, read as a scan, and held against what `staff_text` makes of the
    PDF's own text over the same first reading: the same bars, so this scores
    the words and where they stand and not the line-up.

Each text is `written` (words and bar right), `WRONG WORDS`, `WRONG BAR`,
`offered` (a doubt with the words as read; right or not) or `missed`, and what
the page does not print is `INVENTED` (written) or `stray` (offered).

Only the first engine is run: the second has no part in this.  The limits are
`tools/roundtrip.py`'s, and the words were chosen here: **a figure from the
engraved pages is a ceiling**.
"""

from __future__ import annotations

import argparse
import copy
import json
import random
import sys
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import roundtrip  # noqa: E402

from sheeets import notes as notes_mod  # noqa: E402
from sheeets import scan_text, two_engines  # noqa: E402

PIECES = ("melody-c", "melody-d-34", "melody-eb-68", "bass-f", "long-g", "dressed-f",
          "triplets-c", "changes", "five-flats", "alto-68", "piano-g", "duet-a-24", "quartet-bb")

TEMPI = ("Allegro", "Andante", "Più mosso", "Meno mosso", "Adagio molto", "Presto", "Vivace",
         "Allegro con brio", "Andante cantabile", "Poco più mosso", "Moderato", "Largo",
         "Allegro ma non troppo", "Tempo I", "Tempo di marcia", "Slower", "Lively", "Swing",
         "Maestoso", "Slowly and freely", "Con fuoco", "Alla marcia", "L'istesso tempo",
         "Grave", "Molto vivace", "Broadly", "With movement", "Faster", "Lento assai")
CHANGES = ("rit.", "rall.", "accel.", "a tempo", "poco rit.", "molto rall.", "poco a poco accel.",
           "ritardando", "allargando", "stringendo", "rubato", "poco accel.", "calando")
HOW = ("l.v.", "sim.", "solo", "tutti", "pizz.", "arco", "con sord.", "senza sord.", "div.",
       "unis.", "dolce", "espress.", "cantabile", "marcato", "cresc.", "dim.", "soli", "open",
       "muted", "hard sticks", "soft mallets", "on the rim", "sempre legato", "leggiero",
       "loco", "with brushes", "snares off", "sul pont.", "poco a poco cresc.")
INSTRUMENTS = ("To Perc.", "Glock.", "Snare Drum", "To Timp.", "Tam-tam", "Susp. Cym.",
               "Triangle", "Bass Drum", "To Xyl.", "Vibraphone", "Tamb.", "Temple Blocks",
               "Cym.", "Wood Block", "To Glock.", "Marimba")
FREE = ("like a distant bell", "walk slowly off stage", "Dark waters", "second time louder",
        "The door opens", "wait for the cue", "scrape with a coin", "as if from far away",
        "Interlude", "hum along", "turn the page quickly", "cue: clarinet", "Song of the miners",
        "not together", "The Storm", "breathe", "Waking", "clap with the band", "bend the note",
        "stand up")


def texts_for(bars: int, rng: random.Random) -> list[tuple[int, str, str, bool]]:
    """(bar, kind, words, above) for a piece; a metronome mark is its note's
    length, "=" and the count, after any words."""
    out: list[tuple[int, str, str, bool]] = []
    bar = 0
    while bar < bars:
        what = rng.choices(("tempo", "mark", "change", "how", "instrument", "free"),
                           (4, 4, 4, 5, 4, 3))[0]
        if what == "tempo":
            out.append((bar, "tempo", rng.choice(TEMPI), True))
        elif what == "mark":
            words = rng.choice(TEMPI) if rng.random() < 0.5 else ""
            unit = rng.choices(("quarter", "half", "eighth", "quarter."), (6, 2, 1, 2))[0]
            out.append((bar, "mark", f"{words}|{unit}|{rng.randint(40, 208)}", True))
        elif what == "change":
            out.append((bar, "tempo", rng.choice(CHANGES), True))
        elif what == "how":
            out.append((bar, "expression", rng.choice(HOW), rng.random() < 0.6))
        elif what == "instrument":
            out.append((bar, "instrument", rng.choice(INSTRUMENTS), True))
        else:
            out.append((bar, "free", rng.choice(FREE), rng.random() < 0.7))
        bar += rng.randint(2, 4)
    return out


def put(tree: ET.ElementTree, texts) -> None:
    """The texts as directions at the head of their bars, in the first part."""
    measures = tree.getroot().find("part").findall("measure")
    for bar, kind, words, above in texts:
        made = ET.Element("direction", placement="above" if above else "below")
        unit = count = ""
        if kind == "mark":
            words, unit, count = words.split("|")
        if words:
            node = ET.SubElement(ET.SubElement(made, "direction-type"), "words")
            node.text = words
            if kind in ("tempo", "mark"):
                node.set("font-weight", "bold")
            node.set("font-style", "italic" if kind == "expression" else "normal")
        if unit:
            mark = ET.SubElement(ET.SubElement(made, "direction-type"), "metronome")
            ET.SubElement(mark, "beat-unit").text = unit.rstrip(".")
            if unit.endswith("."):
                ET.SubElement(mark, "beat-unit-dot")
            ET.SubElement(mark, "per-minute").text = count
        if measures[bar].find("backup") is not None or len(
                measures[0].findall("attributes/clef")) > 1:
            ET.SubElement(made, "staff").text = "1"
        children = list(measures[bar])
        at = next((k for k, c in enumerate(children) if c.tag == "note"), len(children))
        measures[bar].insert(at, made)


SHOWN = {"quarter": "♩", "half": "\U0001d15e", "eighth": "♪"}


def wanted(kind: str, words: str) -> list[str]:
    """What the reading may say for a text: a mark's words and the mark are
    one text or two, as they were printed."""
    if kind != "mark":
        return [words]
    said, unit, count = words.split("|")
    mark = f"{SHOWN[unit.rstrip('.')]}{'.' if unit.endswith('.') else ''} = {count}"
    return [said, mark] if said else [mark]


def same(a: str, b: str) -> bool:
    """The same words; "♩." and "♩" are not the same note."""
    def key(text: str) -> str:
        marks = "".join(c for c in text if c in "♩♪\U0001d15d\U0001d15e\U0001d161")
        dotted = any(f"{m}." in text for m in marks)
        return scan_text.plain(text) + marks + ("." if dotted else "")
    return key(a) == key(b)


def texts_of(source, first: Path) -> tuple[ET.ElementTree, list, dict, list]:
    """The first engine's file of a source with the words written into it:
    (the file as it was, its pages, the sidecar's block, the front block)."""
    from sheeets.transcribe import transcribe

    main = transcribe(source, first / "score.musicxml", engine="copisteria",
                      readings=["deskew"], workdir=first, preview=False, front=False, reuse=True)
    tree = ET.parse(main.musicxml)
    warnings: list[str] = []
    _d, front = two_engines.front_matter_of(tree, main.pages, source, None, 300, "", [], warnings,
                                            lambda _line: None, "")
    made = copy.deepcopy(tree)
    _d, block = two_engines.staff_text_of(made, main.pages, source, 300, first, front, warnings,
                                          lambda _line: None)
    for line in warnings:
        print("    warning:", line)
    made.write(first / "texts.musicxml", encoding="UTF-8", xml_declaration=True)
    return tree, main.pages, block or {"items": []}, front


def engraved(name: str, holder: Path, engraver: str, how: str, seed: int) -> Counter:
    case = next(c for c in roundtrip.cases() if c.name == name)
    tree = roundtrip.to_musicxml(case)
    texts = texts_for(len(tree.getroot().find("part").findall("measure")),
                      random.Random(f"{seed}-{name}"))
    if engraver == "verovio":
        # The note of a metronome mark comes out of this renderer as boxes (no
        # font it has holds the sign), which is no test of anything.
        texts = [(bar, "tempo", words.split("|")[0], above) if kind == "mark" else
                 (bar, kind, words, above) for bar, kind, words, above in texts
                 if kind != "mark" or not words.startswith("|")]
    put(tree, texts)
    holder.mkdir(parents=True, exist_ok=True)
    truth = holder / "truth.musicxml"
    tree.write(truth, encoding="UTF-8", xml_declaration=True)
    if engraver == "verovio":
        import percussion

        fonts = ("Leipzig", "Bravura", "Leland", "Petaluma", "Gootville")
        source = percussion.verovio_pages(truth, holder / "pages-verovio",
                                          fonts[sum(map(ord, name)) % len(fonts)], True)
        if how != "clean":
            source = percussion.degrade_images(source, holder / f"pages-verovio-{how}", how)
    else:
        pdf = holder / "truth.pdf"
        if not pdf.exists():
            roundtrip.engrave(truth, pdf, case.staff_size)
        source = roundtrip.degrade(pdf, holder / f"pages-{how}", how)
    read, _pages, block, _front = texts_of(source, holder / f"work-{engraver}-{how}" / "first")
    key, got = notes_mod.staves(tree), notes_mod.staves(read)
    pairs = notes_mod.compare(key, got).pairs
    at = {key[0].bars[i].source: got[0].bars[j].source for i, j in pairs
          if i is not None and j is not None and i < len(key[0].bars) and j < len(got[0].bars)}
    out: Counter = Counter()
    left = list(block["items"])
    for bar, kind, words, _above in texts:
        for want in wanted(kind, words):
            sort = "mark" if any(c in want for c in SHOWN.values()) else kind
            home = at.get(bar)
            hits = [i for i in left if i["measure"] is not None and home is not None
                    and abs(i["measure"] - home) <= 1
                    and (same(i["text"], want)
                         or scan_text.plain(want) in scan_text.plain(i["text"]))]
            hits.sort(key=lambda i: (i["measure"] != home, not i["written"]))
            if not hits:
                hits = [i for i in left if home is not None and i["measure"] == home
                        and _near(i, want)]
            if not hits:
                out[sort, "missed"] += 1
                print(f"    {sort} missed {want!r} bar {bar + 1}"
                      + ("" if home is not None else " (its bar was not read)"))
                continue
            hit = hits[0]
            hit.setdefault("used", 0)
            hit["used"] += 1
            right = same(hit["text"], want) or (kind == "mark" and same(
                hit["text"], " ".join(wanted(kind, words))))
            if hit.get("why") == "already in the file":
                label = "already"
            elif hit["written"]:
                label = ("WRONG WORDS" if not right else
                         "WRONG BAR" if hit["measure"] != home else "written")
            else:
                label = f"offered {'right' if right else 'wrong'}"
            out[sort, label] += 1
            if label != "written":
                print(f"    {sort} {label} {want!r} bar {bar + 1} -> {hit['text']!r} "
                      f"in {hit['measure']} (home {home}) {hit.get('why', '')}")
    for item in left:
        if not item.get("used"):
            label = "INVENTED" if item["written"] else \
                "stray offer" if item.get("offered") else "stray, no bar"
            out["-", label] += 1
            print(f"    {label} {item['text']!r} in {item['measure']} p{item['page']} "
                  f"{item.get('why', '')}")
    return out


def _near(item: dict, want: str) -> bool:
    import difflib

    return difflib.SequenceMatcher(None, scan_text.plain(item["text"]), scan_text.plain(want),
                                   autojunk=False).ratio() >= 0.6


def from_pdf(pdf: Path, holder: Path, how: str) -> Counter:
    source = roundtrip.degrade(pdf, holder / f"pages-{how}", how)
    first = holder / f"work-{how}" / "first"
    tree, pages, block, front = texts_of(source, first)
    _d, key = two_engines.staff_text_of(copy.deepcopy(tree), pages, pdf, 300, first, front, [],
                                        lambda _line: None)

    def over(a, b) -> bool:
        return min(a[2], b[2]) - max(a[0], b[0]) > 0.3 * min(a[2] - a[0], b[2] - b[0]) \
            and min(a[3], b[3]) - max(a[1], b[1]) > 0.35 * min(a[3] - a[1], b[3] - b[1])

    out: Counter = Counter()
    used: set[int] = set()
    for want in [i for i in (key or {"items": []})["items"] if i["kind"] != "rehearsal"]:
        hit = [k for k, i in enumerate(block["items"])
               if i["page"] == want["page"] and over(i["box"], want["box"])]
        used |= set(hit)
        got = [block["items"][k] for k in hit]
        written = [g for g in got if g["written"]]
        right = same(" ".join(g["text"] for g in got), want["text"])
        if want.get("why") == "already in the file":
            label = "already"
        elif written:
            label = ("WRONG WORDS" if not right else "WRONG BAR" if any(
                g["measure"] != want["measure"] for g in written) else "written")
        elif any(g.get("offered") for g in got):
            label = f"offered {'right' if right else 'wrong'}"
        else:
            label = "already" if any("already" in g.get("why", "") for g in got) else \
                "no bar" if got else "missed"
        sort = "mark" if any(c in want["text"] for c in SHOWN.values()) else want["kind"]
        out[sort, label + ("" if want["measure"] is not None else " (no bar in the key)")] += 1
        if label != "written":
            print(f"    p{want['page']} {sort} {label} {want['text']!r} in {want['measure']} -> "
                  f"{[(g['text'], g['measure'], g.get('why', '')) for g in got]}")
    for k, item in enumerate(block["items"]):
        if k not in used:
            label = "INVENTED" if item["written"] else \
                "stray offer" if item.get("offered") else "stray, no bar"
            out["-", label] += 1
            print(f"    {label} {item['text']!r} in {item['measure']} p{item['page']} "
                  f"{item.get('why', '')}")
    return out


def show(title: str, found: Counter) -> None:
    print(title)
    for sort in sorted({s for s, _ in found}):
        print(f"  {sort:11s}", "  ".join(f"{label} {n}" for (s, label), n in sorted(
            found.items(), key=lambda kv: kv[0][1]) if s == sort))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--workdir", type=Path, default=Path("work/stafftext"))
    ap.add_argument("--pdf", type=Path, help="a PDF with its own words, read as a scan")
    ap.add_argument("--engraver", default="lilypond", choices=["lilypond", "verovio"])
    ap.add_argument("--inputs", default="clean,photocopy,phone")
    ap.add_argument("--only", default="")
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    roundtrip.DEGRADE.setdefault("clean", (300, 0.0, 0.01, 0.0, 0, 255))
    for how in args.inputs.split(","):
        total: Counter = Counter()
        if args.pdf:
            total = from_pdf(args.pdf, args.workdir, how)
        else:
            for name in PIECES:
                if args.only and args.only not in name:
                    continue
                print(f"  {name} {args.engraver} {how}", flush=True)
                try:
                    holder = args.workdir / f"{name}-{args.engraver}-{args.seed}"
                    total += engraved(name, holder, args.engraver, how, args.seed)
                except Exception as exc:  # a piece that cannot be read is a result too
                    total["-", "not read"] += 1
                    print(f"    not read: {str(exc).strip().splitlines()[-1][:200]}")
        show(f"{args.pdf.name if args.pdf else args.engraver} {how}", total)
        args.workdir.mkdir(parents=True, exist_ok=True)
        (args.workdir / f"results-{args.engraver if not args.pdf else 'pdf'}-{args.seed}-{how}.json"
         ).write_text(json.dumps({f"{s}/{label}": n for (s, label), n in total.items()}, indent=1),
                      encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
