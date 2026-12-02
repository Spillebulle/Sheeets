"""Errors planted in bars the drawing confirms: how many are still confirmed.

    python tools/plant.py work/dev45-rr5 --only snare

`confirm` answers a doubt where a drawn page agrees with the file, so a wrong
bar it confirms is a wrong bar nobody looks at again.  The answer keys say how
often that happens with the errors the readers really make; this makes the
ones they might.  Each folder of `--workdir` is a piece as `percussion.py
--two` leaves it (`truth.pdf`, `truth.musicxml`, `two-clean.musicxml` with its
sidecar, `two-clean/`).  In every bar that is confirmed and right by the key,
each kind of error is made once, alone, in a copy; the numbers are how many
were planted, how many of those bars are still confirmed (the target is 0),
and how many the drawing contradicts in words.

`--reading file.musicxml --scan file.pdf --work folder` does it for one piece
with no key, taking every confirmed bar for right.
"""

from __future__ import annotations

import argparse
import copy
import json
import random
import sys
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))

import percussion  # noqa: E402

from sheeets import confirm, drawn, notes, noteheads, rhythm, two_engines, witness  # noqa: E402

VALUES = ["whole", "half", "quarter", "eighth", "16th", "32nd", "64th"]


# ---------------------------------------------------- the errors, on one measure

def sounding(m):
    return [n for n in m.findall("note") if n.find("rest") is None and n.find("grace") is None]


def firsts(m):
    """One note of every chord, and the rests."""
    return [n for n in m.findall("note") if n.find("chord") is None and n.find("grace") is None]


def ticks(n):
    return int(n.findtext("duration"))


def chord(m, n):
    found = list(m)
    at, out = found.index(n), [n]
    while at + 1 < len(found) and found[at + 1].tag == "note" \
            and found[at + 1].find("chord") is not None:
        at += 1
        out.append(found[at])
    return out


def shift(n, steps):
    node = n.find("pitch") if n.find("pitch") is not None else n.find("unpitched")
    before = "" if node.tag == "pitch" else "display-"
    height = rhythm._height(n) + steps
    node.find(before + "step").text = "CDEFGAB"[height % 7]
    node.find(before + "octave").text = str(height // 7)


def set_value(m, n, value, length, dots=0):
    for note in chord(m, n):
        note.find("type").text = value
        for dot in note.findall("dot"):
            note.remove(dot)
        note.find("duration").text = str(length)
        for _ in range(dots):
            note.insert(list(note).index(note.find("type")) + 1, ET.Element("dot"))


def moved(steps):
    def make(m, rng):
        shift(rng.choice(sounding(m)), steps)
    return make


def accidental(m, rng):
    node = rng.choice([n for n in sounding(m) if n.find("pitch") is not None]).find("pitch")
    alter = node.find("alter")
    old = int(alter.text) if alter is not None else 0
    if alter is None:
        alter = ET.Element("alter")
        node.insert(1, alter)
    alter.text = str(rng.choice([v for v in (-1, 0, 1) if v != old]))


def plain(n):
    return n.findtext("type") in VALUES[:-1] and n.find("time-modification") is None


def value_halved(m, rng):
    n = rng.choice([n for n in firsts(m) if n.findtext("type") in VALUES[:-1] and not ticks(n) % 2])
    set_value(m, n, VALUES[VALUES.index(n.findtext("type")) + 1], ticks(n) // 2,
              len(n.findall("dot")))


def pairs(m, keep):
    found = firsts(m)
    return [(a, b) for a, b in zip(found, found[1:]) if keep(a, b)]


def values_swapped(m, rng):
    a, b = rng.choice(pairs(m, lambda a, b: plain(a) and plain(b) and ticks(a) != ticks(b)))
    first, second = [(n.findtext("type"), ticks(n), len(n.findall("dot"))) for n in (a, b)]
    set_value(m, a, *second)
    set_value(m, b, *first)


def alike(a, b):
    return plain(a) and plain(b) and ticks(a) == ticks(b) and not a.findall("dot") \
        and a.findtext("type") == b.findtext("type")


def dotted_for_even(m, rng):
    a, b = rng.choice(pairs(m, lambda a, b: alike(a, b) and not ticks(a) % 2))
    value, length = a.findtext("type"), ticks(a)
    set_value(m, a, value, length * 3 // 2, 1)
    set_value(m, b, VALUES[VALUES.index(value) + 1], length // 2)


def rest_swallowed(m, rng):
    a, b = rng.choice(pairs(m, lambda a, b: alike(a, b) and a.find("rest") is None
                            and b.find("rest") is not None and a.findtext("type") != "whole"))
    set_value(m, a, VALUES[VALUES.index(a.findtext("type")) - 1], ticks(a) * 2)
    m.remove(b)


def dot_added(m, rng):
    n = rng.choice([n for n in firsts(m) if n.findtext("type") and not n.findall("dot")
                    and not ticks(n) % 2])
    set_value(m, n, n.findtext("type"), ticks(n) * 3 // 2, 1)


def dot_taken(m, rng):
    n = rng.choice([n for n in firsts(m) if n.findall("dot")])
    set_value(m, n, n.findtext("type"), ticks(n) * 2 // 3)


def note_dropped(m, rng):
    for n in chord(m, rng.choice([n for n in firsts(m) if n.find("rest") is None])):
        m.remove(n)


def note_to_rest(m, rng):
    first, *others = chord(m, rng.choice([n for n in firsts(m) if n.find("rest") is None]))
    for n in others:
        m.remove(n)
    node = first.find("pitch") if first.find("pitch") is not None else first.find("unpitched")
    at = list(first).index(node)
    first.remove(node)
    first.insert(at, ET.Element("rest"))


def head_dropped(m, rng):
    m.remove(rng.choice([n for n in sounding(m) if n.find("chord") is not None]))


def head_added(m, rng):
    n = rng.choice([n for n in firsts(m) if n.find("rest") is None])
    fresh = copy.deepcopy(n)
    fresh.insert(0, ET.Element("chord"))
    m.insert(list(m).index(n) + 1, fresh)
    shift(fresh, 2)


def neighbours_swapped(m, rng):
    a, b = rng.choice(pairs(m, lambda a, b: a.find("rest") is None and b.find("rest") is None
                            and len(chord(m, a)) == len(chord(m, b)) == 1
                            and rhythm._height(a) != rhythm._height(b)))
    steps = rhythm._height(b) - rhythm._height(a)
    shift(a, steps)
    shift(b, -steps)


def head_moved(m, rng):
    """A chord's head put on another note of the bar."""
    head = rng.choice([n for n in sounding(m) if n.find("chord") is not None])
    to = rng.choice([n for n in firsts(m) if n.find("rest") is None and head not in chord(m, n)
                     and rhythm._height(head) not in [rhythm._height(g) for g in chord(m, n)]])
    m.remove(head)
    m.insert(list(m).index(to) + 1, head)
    set_value(m, head, to.findtext("type"), ticks(to), len(to.findall("dot")))


def grace_dropped(m, rng):
    m.remove(rng.choice([n for n in m.findall("note") if n.find("grace") is not None]))


def rest_moved(m, rng):
    a, b = rng.choice(pairs(m, lambda a, b: (a.find("rest") is None) != (b.find("rest") is None)
                            and ticks(a) == ticks(b)
                            and len(chord(m, a)) == len(chord(m, b)) == 1))
    i, j = list(m).index(a), list(m).index(b)
    m[i], m[j] = b, a


def tuplet_gone(m, rng):
    found = [n for n in m.findall("note") if n.find("time-modification") is not None]
    rng.choice(found)
    for n in found:
        n.remove(n.find("time-modification"))


def tuplet_value(m, rng):
    n = rng.choice([n for n in firsts(m) if n.find("time-modification") is not None
                    and n.findtext("type") in VALUES[1:]])
    n.find("type").text = VALUES[VALUES.index(n.findtext("type")) - 1]


def roll_taken(m, rng):
    note = rng.choice([n for n in sounding(m) if n.find("notations/ornaments/tremolo") is not None])
    note.find("notations").remove(note.find("notations/ornaments"))


def roll_given(m, rng):
    note = rng.choice([n for n in firsts(m) if n.find("rest") is None
                       and n.find("notations/ornaments/tremolo") is None])
    at = note.find("notations")
    at = ET.SubElement(note, "notations") if at is None else at
    ET.SubElement(ET.SubElement(at, "ornaments"), "tremolo", type="single").text = "3"


def voice_turned(m, rng):
    """The second voice starts with its second note and ends with its first."""
    at = list(m).index(rng.choice(m.findall("backup")[-1:]))
    voice = [n for n in list(m)[at + 1:] if n.tag == "note"]
    found = [n for n in voice if n.find("chord") is None and n.find("grace") is None]
    mine = chord(m, found[0])
    rng.choice([n for n in voice if n not in mine])
    for n in mine:
        m.remove(n)
    end = list(m).index([n for n in voice if n not in mine][-1]) + 1
    for n in reversed(mine):
        m.insert(end, n)


KINDS = {
    "a step up": moved(1), "a step down": moved(-1), "a third up": moved(2),
    "an octave": moved(7), "accidental": accidental, "value halved": value_halved,
    "values of two changed over": values_swapped, "dotted for even": dotted_for_even,
    "rest swallowed by a note": rest_swallowed, "dot added": dot_added, "dot taken": dot_taken,
    "note dropped": note_dropped, "rest for a note": note_to_rest,
    "chord's head dropped": head_dropped, "chord's head added": head_added,
    "chord's head on another": head_moved, "two notes changed over": neighbours_swapped,
    "grace note dropped": grace_dropped, "note and rest changed over": rest_moved,
    "tuplet gone": tuplet_gone, "tuplet's value": tuplet_value, "voice turned": voice_turned,
    "roll taken": roll_taken, "roll given": roll_given,
}


# -------------------------------------------------------------------- the pieces

def load(reading: Path, work: Path, scan: Path):
    """(tree, sidecar, spans, layers, boxes) of a finished reading."""
    tree = ET.parse(reading)
    side = json.loads(reading.with_suffix(".doubts.json").read_text(encoding="utf-8"))
    spans = [SimpleNamespace(**page) for page in side["pages"]]
    xml, pages = work / "first" / "xml", work / "first" / "pages"
    layers = drawn.layers(scan, spans, noteheads.page_images(xml, pages, spans))
    return tree, side, spans, layers, two_engines.seen_boxes(pages, spans)


def wrong_bars(tree, key: Path | None) -> set[tuple[int, int]]:
    """(staff from 0, measure) of the file's bars that are not the key's."""
    if key is None:
        return set()
    wanted, read = [notes.staves(notes.exact_tuplets(t)) for t in (ET.parse(key), tree)]
    if percussion.is_unpitched(wanted):
        wanted, read = percussion.by_place(wanted), percussion.by_place(read)
    return {(d.staff, d.read_bar) for d in notes.compare(wanted, read).differences}


def said(bar: confirm.FileBar) -> list[str]:
    """What the bar says; which voice a whole note is in is not drawn and not
    heard, and is no error."""
    return sorted(str((n.onset, n.length, n.rest, n.value, n.dots, n.ratio, n.small, n.roll,
                       sorted(n.heads, key=str))) for n in confirm._as_stemless(bar.notes))


def plant(tree, spans, layers, boxes, wrong, tally, left, name) -> None:
    rng = random.Random(7)
    printed = confirm.read(tree, spans, layers, boxes)
    for row, (part, staff) in enumerate(witness._staves(tree)):
        held = confirm.file_bars(part, staff)
        for one in printed.get(row, ()):
            index = one.indices[0]
            if one.count != 1 or (row, index) in wrong \
                    or confirm.judge(one, held)[0] != confirm.AGREES:
                continue
            old = part.findall("measure")[index]
            at = list(part).index(old)
            for kind, make in KINDS.items():
                fresh = copy.deepcopy(old)
                try:
                    make(fresh, rng)
                except (IndexError, AttributeError, TypeError, ValueError):
                    continue                # nothing in the bar to make this error of
                part[at] = fresh
                now = confirm.file_bars(part, staff)
                part[at] = old
                if said(now[index]) == said(held[index]):
                    continue
                what, _why = confirm.judge(one, now)
                count = tally.setdefault(kind, [0, 0, 0])
                count[0] += 1
                count[1] += what == confirm.AGREES
                count[2] += what == confirm.DIFFERS
                if what == confirm.AGREES:
                    left.append(f"{name} bar {old.get('number')} staff {row + 1}: {kind}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("workdir", type=Path, nargs="?")
    ap.add_argument("--only", default="")
    ap.add_argument("--reading", type=Path)
    ap.add_argument("--scan", type=Path)
    ap.add_argument("--work", type=Path)
    args = ap.parse_args()
    if args.reading:
        found = [(args.reading.stem, args.reading, args.work, args.scan, None)]
    else:
        found = [(h.name, h / "two-clean.musicxml", h / "two-clean", h / "truth.pdf",
                  h / "truth.musicxml") for h in sorted(args.workdir.iterdir())
                 if (h / "two-clean.musicxml").exists()
                 and any(w in h.name for w in args.only.split(","))]
    tally: dict[str, list[int]] = {}
    left: list[str] = []
    for name, reading, work, scan, key in found:
        tree, _side, spans, layers, boxes = load(reading, work, scan)
        plant(tree, spans, layers, boxes, wrong_bars(tree, key), tally, left, name)
    print(f"{'error':<30}{'planted':>8}{'still confirmed':>17}{'contradicted':>14}")
    for kind, count in [*tally.items(), ("ALL", [sum(c[k] for c in tally.values())
                                                 for k in range(3)])]:
        print(f"{kind:<30}{count[0]:>8}{count[1]:>17}{count[2]:>14}")
    print("\n".join(left[:40]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
