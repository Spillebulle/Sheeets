"""Bar-repeat signs, engraved here and read back: what each engine does with them.

    python tools/repeats.py --workdir work/repeats                  # clean
    python tools/repeats.py --workdir work/repeats --degrade photocopy
    python tools/repeats.py --list

Real percussion and drum-kit parts are full of the sign that means "play the
bar before again" (`%`), its two-bar form and the slashes that repeat a beat,
and no piece of `tools/roundtrip.py` or `tools/percussion.py` prints one.  The
nine cases here do: three staves (a five-line percussion staff with one voice,
a drum-kit staff with two, a treble staff) times three layouts (one-bar signs
inside a line; one-bar signs as the first and last bar of a line; two-bar
signs and beat repeats).  The music is generated from a seed, so it is
nobody's copyright, and it is written straight to LilyPond (`\\repeat
percent`): MusicXML has an encoding for the sign and `musicxml2ly` does not
read it.

**The answer key holds the notes the signs stand for, written out**
(`truth.musicxml`), because `notes.compare` scores notes and a player plays
them.  Which bars the page prints as a sign is kept beside it (`signs.json`,
and `<measure-repeat>` in the key's own measures), and is scored separately:
per sign, what each engine wrote in that bar.

These cases are a set of their own.  They are **not** part of the sixteen of
`roundtrip.py` or the pieces of `percussion.py`, so those totals stay
comparable with every figure quoted before 2026-11-12.

A figure from here is a ceiling for the same reason theirs are: one engraver,
one shape of sign, simulated damage.
"""

from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import roundtrip  # noqa: E402
import percussion  # noqa: E402

from sheeets import notes as notes_mod  # noqa: E402
from sheeets.engrave import _spawn  # noqa: E402

DIV = 4            # divisions per quarter: lengths are in sixteenths
PER_BAR = 16       # every case is in 4/4
LY_LENGTH = {1: "16", 2: "8", 3: "8.", 4: "4", 6: "4.", 8: "2", 12: "2.", 16: "1"}
XML_TYPE = roundtrip.TYPES
# LilyPond's default drum style: where each drum sits, named as a treble
# reader names the line (which is how an engine writes `<display-step>`).
DRUMS = {"bd": ("F", 4), "toml": ("A", 4), "sn": ("C", 5), "hh": ("E", 5), "tomh": ("F", 5)}
CROSS = {"hh"}

Sound = tuple[tuple[str, ...], int]      # (heads, sixteenths); no heads = a rest


@dataclass
class Bar:
    voices: list[list[Sound]]
    # What the page prints in this bar: "" (its notes), "percent" (the one-bar
    # sign), "double" / "double2" (the two bars a two-bar sign stands across),
    # "beat" (notes, then slashes that repeat a beat).
    sign: str = ""
    where: str = ""        # of a sign: "start", "middle" or "end" of its line
    source: str = ""       # LilyPond for the bar where it is not its plain notes


@dataclass
class Case:
    name: str
    what: str
    staff: str                       # "perc", "kit" or "pitched"
    bars: list[Bar] = field(default_factory=list)
    lines: list[int] = field(default_factory=list)     # bars on each line
    # LilyPond pieces in order: (source, bars it covers)
    pieces: list[tuple[str, int]] = field(default_factory=list)


# ------------------------------------------------------------ the music


def _pitch_name(index: int) -> str:
    """Diatonic index (C0 = 0) as a LilyPond note name."""
    octave = index // 7
    marks = "'" * (octave - 3) if octave >= 3 else "," * (3 - octave)
    return "cdefgab"[index % 7] + marks


def _one_voice(rng: random.Random, staff: str, state: dict) -> list[Sound]:
    unit, cells = roundtrip.CELLS[(4, 4)]
    out: list[Sound] = []
    for _ in range(PER_BAR // unit):
        for length in rng.choice(cells):
            if out and rng.random() < 0.1:
                out.append(((), length))
            elif staff == "perc":
                out.append(((rng.choice(["sn"] * 6 + ["tomh", "toml", "bd"]),), length))
            else:
                at = state.get("at", 33) + rng.choice([-2, -1, -1, 1, 1, 2, 0, 3, -3])
                state["at"] = at = max(29, min(39, at))
                out.append(((_pitch_name(at),), length))
    return out


_HANDS = [[("hh", 2)] * 8, [("hh", 4)] * 4, [("hh", 2)] * 6 + [("hh", 4)],
          [("hh", 4)] + [("hh", 2)] * 6]
_FEET = [[("bd", 4), ("sn", 4), ("bd", 4), ("sn", 4)],
         [("bd", 4), ("sn", 4), ("bd", 2), ("bd", 2), ("sn", 4)],
         [("bd", 6), ("bd", 2), ("sn", 4), ("bd", 4)],
         [("bd", 4), ("sn", 2), ("bd", 2), ("", 2), ("bd", 2), ("sn", 4)],
         [("bd", 2), ("bd", 2), ("sn", 4), ("bd", 4), ("sn", 2), ("sn", 2)],
         [("bd", 4), ("sn", 4), ("", 4), ("sn", 4)]]


def _new_bar(rng: random.Random, staff: str, state: dict, before: Bar | None) -> Bar:
    """A bar of notes, never the same as the bar before it: a sign is the only
    thing here that repeats a bar, so a repeated bar in a reading is a sign
    read."""
    for _ in range(50):
        if staff == "kit":
            voices = [[((h,), n) for h, n in rng.choice(_HANDS)],
                      [((h,) if h else (), n) for h, n in rng.choice(_FEET)]]
        else:
            voices = [_one_voice(rng, staff, state)]
        if before is None or voices != before.voices:
            break
    return Bar(voices)


def _sound(sound: Sound) -> str:
    heads, length = sound
    if not heads:
        return f"r{LY_LENGTH[length]}"
    if len(heads) == 1:
        return f"{heads[0]}{LY_LENGTH[length]}"
    return f"<{' '.join(heads)}>{LY_LENGTH[length]}"


def _voices(voices: list[list[Sound]]) -> str:
    if len(voices) == 1:
        return " ".join(_sound(s) for s in voices[0])
    return "<< { " + " } \\\\ { ".join(" ".join(_sound(s) for s in v) for v in voices) + " } >>"


def _beat_bar(rng: random.Random, staff: str, state: dict) -> Bar:
    """A bar that prints a beat (or two beats) of notes and slashes after it."""
    def head() -> str:
        if staff == "perc":
            return rng.choice(["sn", "sn", "sn", "tomh", "toml"])
        if staff == "kit":
            return "sn"
        state["at"] = max(29, min(39, state.get("at", 33) + rng.choice([-2, -1, 1, 2])))
        return _pitch_name(state["at"])

    def cell(lengths):
        return [((head(),), n) for n in lengths]

    def plain(lengths):
        return cell(lengths)

    shape = rng.choice(["eighths4", "eighths2", "sixteenths3", "dotted4", "half2"])
    # (cell, times printed: 1 = plain notes, more = that many less one slashes)
    if shape == "eighths4":
        groups = [(cell([2, 2]), 4)]
    elif shape == "eighths2":
        groups = [(cell([2, 2]), 2), (plain([4, 4]), 1)]
    elif shape == "sixteenths3":
        groups = [(plain([4]), 1), (cell([1, 1, 1, 1]), 3)]
    elif shape == "dotted4":
        groups = [(cell([3, 1]), 4)]
    else:
        groups = [(cell([4, 2, 2]), 2)]
    if staff == "kit":
        # Two voices: the hands repeat with the feet, as a kit part prints it.
        groups = [(notes, times) for notes, times in groups]
    sounds: list[Sound] = []
    source = []
    for notes, times in groups:
        sounds.extend(notes * times)
        text = " ".join(_sound(s) for s in notes)
        source.append(text if times == 1 else f"\\repeat percent {times} {{ {text} }}")
    voices = [sounds]
    text = " ".join(source)
    if staff == "kit":
        feet = [(("bd",), 4), (("bd",), 4), (("bd",), 4), (("bd",), 4)]
        voices = [sounds, feet]
        text = f"<< {{ {text} }} \\\\ {{ {' '.join(_sound(s) for s in feet)} }} >>"
    return Bar(voices, sign="beat", source=text)


# A line as letters: N a new bar, % the one-bar sign.
MIDDLE = ["N%NN", "NN%N", "N%%N", "NNNN", "NN%N", "N%NN", "N%%N", "NN%N", "N%NN", "NNNN"]
EDGES = ["NNN%", "%NNN", "NNN%", "NNNN", "NN%%", "%NNN", "NNN%", "%%NN", "NNN%", "%NNN"]


def _percent_case(name: str, what: str, staff: str, plan: list[str], seed: int) -> Case:
    rng, state = random.Random(seed), {}
    case = Case(name, what, staff)
    run: list[Bar] = []          # a new bar and the signs after it

    def close():
        if run:
            body = _voices(run[0].voices)
            case.pieces.append((body if len(run) == 1
                                else f"\\repeat percent {len(run)} {{ {body} }}", len(run)))
            run.clear()

    for line in plan:
        case.lines.append(len(line))
        for at, letter in enumerate(line):
            where = "start" if at == 0 else "end" if at == len(line) - 1 else "middle"
            if letter == "%":
                bar = Bar(case.bars[-1].voices, sign="percent", where=where)
            else:
                close()
                bar = _new_bar(rng, staff, state, case.bars[-1] if case.bars else None)
            run.append(bar)
            case.bars.append(bar)
    close()
    return case


def _other_case(name: str, what: str, staff: str, seed: int) -> Case:
    """Five lines of two-bar signs, then five of beat repeats."""
    rng, state = random.Random(seed), {}
    case = Case(name, what, staff)

    def plain(count: int):
        for _ in range(count):
            bar = _new_bar(rng, staff, state, case.bars[-1] if case.bars else None)
            case.bars.append(bar)
            case.pieces.append((_voices(bar.voices), 1))

    def two_bar(times: int):
        first = _new_bar(rng, staff, state, case.bars[-1] if case.bars else None)
        second = _new_bar(rng, staff, state, first)
        case.bars.extend([first, second])
        for _ in range(times - 1):
            case.bars.append(Bar(first.voices, sign="double", where="middle"))
            case.bars.append(Bar(second.voices, sign="double2", where="middle"))
        case.pieces.append((f"\\repeat percent {times} {{ {_voices(first.voices)} | "
                            f"{_voices(second.voices)} }}", 2 * times))

    for times, tail in ((2, 0), (3, 0), (2, 1), (2, 0), (3, 0)):
        two_bar(times)
        plain(tail)
        case.lines.append(2 * times + tail)
    for line in ("BNB", "NBB", "BBN", "BNB", "BBN"):
        case.lines.append(len(line))
        for letter in line:
            if letter == "B":
                bar = _beat_bar(rng, staff, state)
                case.bars.append(bar)
                case.pieces.append((bar.source, 1))
            else:
                plain(1)
    return case


STAVES = {"perc": "a five-line percussion staff, one voice",
          "kit": "a drum-kit staff, two voices",
          "pitched": "a treble staff"}


def cases() -> list[Case]:
    out = []
    for n, staff in enumerate(STAVES):
        out.append(_percent_case(f"{staff}-percent", f"{STAVES[staff]}: one-bar signs inside "
                                 "the line", staff, MIDDLE, 51 + n))
        out.append(_percent_case(f"{staff}-edges", f"{STAVES[staff]}: one-bar signs as the "
                                 "first and last bar of a line", staff, EDGES, 61 + n))
        out.append(_other_case(f"{staff}-other", f"{STAVES[staff]}: two-bar signs, then beat "
                               "repeats", staff, 71 + n))
    return out


# ------------------------------------------------------- LilyPond and the key


def to_lilypond(case: Case) -> str:
    music = "\n    ".join(source + " |" for source, _bars in case.pieces)
    breaks = " ".join(f"s1*{count} \\break" for count in case.lines[:-1])
    breaks += f" s1*{case.lines[-1]}"
    if case.staff == "pitched":
        staff = f"\\new Staff <<\n  {{ \\clef treble \\time 4/4\n    {music}\n    \\bar \"|.\" }}\n  {{ {breaks} }}\n>>"
    else:
        staff = (f"\\new DrumStaff <<\n  \\drummode {{ \\time 4/4\n    {music}\n    \\bar \"|.\" }}\n"
                 f"  {{ {breaks} }}\n>>")
    return ('\\version "2.24.0"\n#(set-global-staff-size 20)\n'
            '\\paper { #(set-paper-size "a4") tagline = ##f }\n'
            f'\\header {{ title = "Repeat study: {case.name}" }}\n'
            f"\\score {{\n{staff}\n\\layout {{ }}\n}}\n")


def to_musicxml(case: Case) -> ET.ElementTree:
    """The key: every bar's notes written out, with `<measure-repeat>` on the
    bars the page prints as a sign."""
    root = ET.Element("score-partwise", version="3.1")
    ET.SubElement(ET.SubElement(root, "work"), "work-title").text = f"Repeat study: {case.name}"
    entry = ET.SubElement(ET.SubElement(root, "part-list"), "score-part", id="P1")
    ET.SubElement(entry, "part-name").text = case.staff
    part = ET.SubElement(root, "part", id="P1")
    for index, bar in enumerate(case.bars):
        measure = ET.SubElement(part, "measure", number=str(index + 1))
        # A run of signs is opened on its first bar and closed on the bar
        # after its last: a reader of MusicXML (Verovio) draws every measure
        # as a sign from a "start" until it meets a "stop".
        before = case.bars[index - 1].sign if index else ""
        family = {"percent": "1", "double": "2", "double2": "2"}
        opens = bar.sign in family and family.get(before) != family[bar.sign]
        closes = before in family and family.get(bar.sign) != family[before]
        if index == 0 or opens or closes:
            attributes = ET.SubElement(measure, "attributes")
            if index == 0:
                ET.SubElement(attributes, "divisions").text = str(DIV)
                ET.SubElement(ET.SubElement(attributes, "key"), "fifths").text = "0"
                time_ = ET.SubElement(attributes, "time")
                ET.SubElement(time_, "beats").text = "4"
                ET.SubElement(time_, "beat-type").text = "4"
                clef = ET.SubElement(attributes, "clef")
                if case.staff == "pitched":
                    ET.SubElement(clef, "sign").text = "G"
                    ET.SubElement(clef, "line").text = "2"
                else:
                    ET.SubElement(clef, "sign").text = "percussion"
            if closes:
                ET.SubElement(ET.SubElement(attributes, "measure-style"),
                              "measure-repeat", type="stop")
            if opens:
                ET.SubElement(ET.SubElement(attributes, "measure-style"),
                              "measure-repeat", type="start").text = family[bar.sign]
        for v, voice in enumerate(bar.voices, start=1):
            if v > 1:
                ET.SubElement(ET.SubElement(measure, "backup"), "duration").text = str(PER_BAR)
            for heads, length in voice:
                for k, head in enumerate(heads or ("",)):
                    note = ET.SubElement(measure, "note")
                    if not head:
                        ET.SubElement(note, "rest")
                    else:
                        if k:
                            ET.SubElement(note, "chord")
                        if case.staff == "pitched":
                            node = ET.SubElement(note, "pitch")
                            name = head.rstrip("',")
                            ET.SubElement(node, "step").text = name.upper()
                            ET.SubElement(node, "octave").text = str(
                                3 + head.count("'") - head.count(","))
                        else:
                            node = ET.SubElement(note, "unpitched")
                            ET.SubElement(node, "display-step").text = DRUMS[head][0]
                            ET.SubElement(node, "display-octave").text = str(DRUMS[head][1])
                    ET.SubElement(note, "duration").text = str(length)
                    ET.SubElement(note, "voice").text = str(v)
                    name, dots = XML_TYPE[length]
                    ET.SubElement(note, "type").text = name
                    for _ in range(dots):
                        ET.SubElement(note, "dot")
                    if head in CROSS:
                        ET.SubElement(note, "notehead").text = "x"
    ET.indent(root)
    return ET.ElementTree(root)


def engrave(case: Case, holder: Path) -> Path:
    ly, pdf = holder / "truth.ly", holder / "truth.pdf"
    ly.write_text(to_lilypond(case), encoding="utf-8")
    run = subprocess.run(
        [*_spawn("lilypond"), "-dno-point-and-click", "-o", str(pdf.with_suffix("")), str(ly)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    if not pdf.exists():
        raise RuntimeError(f"lilypond wrote no PDF: {run.stderr[-800:]}")
    return pdf


# ------------------------------------------------------------------ scoring


def _place(tree: ET.ElementTree, unpitched: bool) -> list[notes_mod.Staff]:
    staves = notes_mod.staves(tree)
    return percussion.by_place(staves) if unpitched else staves


def _keys(bar: notes_mod.Bar | None) -> Counter:
    return Counter(e.key() for e in bar.notes) if bar is not None else Counter()


def what_was_written(truth: list[notes_mod.Staff], read: list[notes_mod.Staff],
                     signs: dict[int, str]) -> dict[int, str]:
    """Per bar the page prints as a sign: what the reading holds there.

    "right" the notes the sign stands for; "empty" a bar with no note;
    "wrong" other notes; "missing" no bar of the reading lines up with it.
    """
    out = {}
    if not read:
        return {index: "missing" for index in signs}
    pairs = dict((i, j) for i, j in notes_mod.align([s.bars for s in truth[:1]],
                                                    [s.bars for s in read[:1]]) if i is not None)
    for index in signs:
        j = pairs.get(index)
        if j is None:
            out[index] = "missing"
            continue
        got, want = _keys(read[0].bars[j]), _keys(truth[0].bars[index])
        out[index] = "right" if got == want else "empty" if not got else "wrong"
    return out


def seen_signs(holder: Path) -> list[tuple[str, float]]:
    """Every repeat sign copisteria's detector reported on the pages it read:
    (class, confidence)."""
    out = []
    for path in sorted((holder / "first" / "pages").glob("page*.dets_*.json")):
        for d in json.loads(path.read_text(encoding="utf-8")):
            if str(d.get("cls", "")).split("_", 1)[0] in ("mRpt", "multiRpt"):
                out.append((d["cls"], round(float(d.get("conf", 0)), 3)))
    return out


def run_case(case: Case, workdir: Path, how: str | None, reuse: bool) -> dict:
    from sheeets.two_engines import read_with_two_engines

    holder = workdir / case.name
    holder.mkdir(parents=True, exist_ok=True)
    truth_tree = to_musicxml(case)
    truth_path = holder / "truth.musicxml"
    truth_tree.write(truth_path, encoding="UTF-8", xml_declaration=True)
    signs = {i: bar.sign for i, bar in enumerate(case.bars) if bar.sign}
    where = {i: bar.where for i, bar in enumerate(case.bars) if bar.sign}
    (holder / "signs.json").write_text(json.dumps(
        [{"bar": i + 1, "sign": signs[i], "where": where[i]} for i in signs], indent=1),
        encoding="utf-8")
    pdf = holder / "truth.pdf"
    if not (reuse and pdf.exists()):
        engrave(case, holder)
    tag = how or "clean"
    source: Path = roundtrip.degrade(pdf, holder / f"pages-{how}", how) if how else pdf
    row: dict = {"name": case.name, "staff": case.staff, "input": tag}
    started = time.time()
    two = holder / f"two-{tag}"
    try:
        result = read_with_two_engines(source, holder / f"read-{tag}.musicxml", workdir=two,
                                       reuse=reuse, preview=False, readings=3)
    except Exception as exc:
        row["error"] = str(exc).strip().splitlines()[-1][:200]
        return row
    unpitched = case.staff != "pitched"
    truth = _place(truth_tree, unpitched)
    read_tree = ET.parse(result.musicxml)
    read = _place(read_tree, unpitched)
    final = notes_mod.compare(truth, read)
    t = final.total
    wrong = {(d.staff, d.read_bar) for d in final.differences if d.read_bar is not None}
    flagged = result.flagged_bars() or set()
    row.update({
        "seconds": round(time.time() - started, 1),
        "notes": t.truth, "read": t.read, "right": t.exact, "f1": round(t.f1, 4),
        "bars": t.bars, "bars_exact": t.bars_exact, "bars_missing": t.bars_missing,
        "bars_extra": t.bars_extra, "doubts": len(result.doubts),
        "wrong_bars": len(wrong), "flagged_bars": len(flagged),
        "wrong_and_flagged": len(wrong & flagged),
        "seen": seen_signs(two),
        "kinds": dict(Counter(d.kind for d in result.doubts)),
    })
    # Per sign: the file as written, and each engine's own reading of it.
    per = {"file": what_was_written(truth, read, signs)}
    for engine, folder in (("copisteria", "first"), ("audiveris", "second")):
        path = two / folder / "score.musicxml"
        per[engine] = (what_was_written(truth, _place(ET.parse(path), unpitched), signs)
                       if path.exists() else {i: "missing" for i in signs})
    # Which of the sign bars a doubt points at, and of what kind.
    pairs = dict((i, j) for i, j in final.pairs if i is not None)
    at: dict[int, list[str]] = defaultdict(list)
    for d in result.doubts:
        if d.measure is not None:
            at[d.measure].append(d.kind + ("" if not d.resolved else "*"))
    row["signs"] = [{"bar": i + 1, "sign": signs[i], "where": where[i],
                     "file": per["file"][i], "copisteria": per["copisteria"][i],
                     "audiveris": per["audiveris"][i],
                     "marked": _marked(read_tree, pairs.get(i)),
                     "doubts": at.get(pairs.get(i), []) if pairs.get(i) is not None else []}
                    for i in sorted(signs)]
    (holder / f"differences-{tag}.txt").write_text(
        "\n".join(d.describe() for d in final.differences), encoding="utf-8")
    return row


def _marked(tree: ET.ElementTree, index: int | None) -> bool:
    """Whether the file says this bar is printed as a repeat sign."""
    from sheeets import repeat_signs

    marks = repeat_signs.marked_by(tree)
    return index is not None and bool(marks) and index in marks[0]


def show(rows: list[dict]) -> None:
    print(f"{'case':<18}{'input':<10}{'notes':>6}{'right':>6}{'F1':>7}{'bars':>8}{'miss':>5}"
          f"{'wrong':>6}{'flag':>5}{'caught':>7}{'doubts':>7}{'sec':>6}")
    for r in rows:
        if "error" in r:
            print(f"{r['name']:<18}{r['input']:<10}  FAILED: {r['error']}")
            continue
        print(f"{r['name']:<18}{r['input']:<10}{r['notes']:>6}{r['right']:>6}{r['f1']:>7.3f}"
              f"{str(r['bars_exact']) + '/' + str(r['bars']):>8}{r['bars_missing']:>5}"
              f"{r['wrong_bars']:>6}{r['flagged_bars']:>5}{r['wrong_and_flagged']:>7}"
              f"{r['doubts']:>7}{r['seconds']:>6.0f}")
    good = [r for r in rows if "error" not in r]
    if not good:
        return
    def total(name):
        return sum(r[name] for r in good)
    print(f"{'ALL':<28}{total('notes'):>6}{total('right'):>6}"
          f"{2 * total('right') / max(1, total('notes') + total('read')):>7.3f}"
          f"{str(total('bars_exact')) + '/' + str(total('bars')):>8}{total('bars_missing'):>5}"
          f"{total('wrong_bars'):>6}{total('flagged_bars'):>5}{total('wrong_and_flagged'):>7}"
          f"{total('doubts'):>7}")
    print()
    print("Per sign the page prints: what is in that bar (right = the notes it stands for)")
    print(f"{'staff':<9}{'sign':<9}{'where':<8}{'signs':>6}  {'file':<28}{'copisteria':<28}"
          f"{'audiveris':<28}{'marked':>7}{'doubt':>6}")
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in good:
        for s in r["signs"]:
            groups[(r["staff"], s["sign"], s["where"])].append(s)

    def tally(items, who):
        count = Counter(s[who] for s in items)
        return " ".join(f"{k} {count[k]}" for k in ("right", "empty", "wrong", "missing")
                        if count[k])

    for key in sorted(groups):
        items = groups[key]
        print(f"{key[0]:<9}{key[1]:<9}{key[2]:<8}{len(items):>6}  {tally(items, 'file'):<28}"
              f"{tally(items, 'copisteria'):<28}{tally(items, 'audiveris'):<28}"
              f"{sum(1 for s in items if s['marked']):>7}"
              f"{sum(1 for s in items if s['doubts']):>6}")
    print()
    print("Repeat signs copisteria's detector reported (class confidence), per case")
    for r in good:
        printed = Counter(s["sign"] for s in r["signs"])
        print(f"{r['name']:<18}{r['input']:<10}printed {dict(printed)}; seen "
              + (" ".join(f"{c} {p}" for c, p in r["seen"]) or "none"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--workdir", type=Path, default=Path("work/repeats"))
    ap.add_argument("--only", default="", help="comma-separated parts of case names")
    ap.add_argument("--degrade", default="", choices=["", *roundtrip.DEGRADE])
    ap.add_argument("--fresh", action="store_true", help="ignore cached recognition")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--engrave-only", action="store_true")
    ap.add_argument("--tag", default="")
    args = ap.parse_args()
    chosen = [c for c in cases()
              if not args.only or any(w in c.name for w in args.only.split(","))]
    if args.list:
        for case in chosen:
            signs = Counter(b.sign for b in case.bars if b.sign)
            print(f"{case.name:<18}{len(case.bars):>3} bars  {dict(signs)}  {case.what}")
        return 0
    args.workdir.mkdir(parents=True, exist_ok=True)
    if args.engrave_only:
        for case in chosen:
            holder = args.workdir / case.name
            holder.mkdir(parents=True, exist_ok=True)
            print(engrave(case, holder))
        return 0
    how = args.degrade or None
    # One case at a time: the engines are the cost, and the machine is shared.
    rows = [run_case(case, args.workdir, how, not args.fresh) for case in chosen]
    show(rows)
    tag = args.tag or (how or "clean")
    (args.workdir / f"results-{tag}.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
