"""Score the transcription against music whose every note is known.

The fleet is real paper and nobody has written down what it says, so it can
tell you a bar is missing and never that a note is wrong.  This goes the other
way round: start from a score that exists as data, engrave it with LilyPond,
optionally make the page worse the way a scanner does, put it through
`sheeets.transcribe`, and count the notes that came back right.

    python tools/roundtrip.py --workdir work/roundtrip              # all cases
    python tools/roundtrip.py --workdir work/roundtrip --only piano
    python tools/roundtrip.py --workdir work/roundtrip --degrade scan
    python tools/roundtrip.py --workdir work/roundtrip --two      # copisteria writes, audiveris checks
    python tools/roundtrip.py --workdir work/roundtrip --engine copisteria
    python tools/roundtrip.py --list

The music is generated here from a seed — a random walk on a scale with a
handful of rhythm cells — so it is nobody's copyright and can be regenerated
exactly.  That is also its limit, and it is a serious one: **this is clean,
computer-set engraving of simple music**.  A figure from here is an upper
bound on what real paper will give, never an estimate of it.  What it is good
for is *comparing two versions of the pipeline on identical input*, and for
finding the classes of error that no bar count can see.

Results are written as JSON beside the work directory and the next run prints
the change, the same way `tools/fleet.py` does.
"""

from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sheeets import notes as notes_mod  # noqa: E402
from sheeets.engrave import _spawn  # noqa: E402

DIV = 12  # divisions per quarter: three to a sixteenth, so a triplet is whole
TICKS = 3  # divisions in a sixteenth; lengths below are in sixteenths
STEPS = "CDEFGAB"
SHARPS = "FCGDAEB"
FLATS = "BEADGCF"
TYPES = {1: ("16th", 0), 2: ("eighth", 0), 3: ("eighth", 1), 4: ("quarter", 0),
         6: ("quarter", 1), 8: ("half", 0), 12: ("half", 1), 16: ("whole", 0)}

# Rhythm cells, in sixteenths.  A bar is built from whole cells, so nothing
# here ever needs a tie to be spelled.
CELLS = {
    (4, 4): (8, [[8], [4, 4], [4, 2, 2], [2, 2, 4], [2, 2, 2, 2], [6, 2],
                 [3, 1, 4], [4, 3, 1], [2, 1, 1, 4], [4, 1, 1, 1, 1]]),
    (3, 4): (4, [[4], [4], [2, 2], [2, 2], [1, 1, 1, 1], [3, 1], [2, 1, 1]]),
    (2, 4): (4, [[4], [2, 2], [2, 2], [1, 1, 1, 1], [3, 1], [2, 1, 1], [1, 1, 2]]),
    (6, 8): (6, [[6], [2, 2, 2], [2, 2, 2], [4, 2], [2, 4], [3, 1, 2], [1, 1, 1, 1, 1, 1]]),
}
RANGES = {"G2": (28, 40), "F4": (16, 28), "C3": (22, 33)}  # diatonic index, C0 = 0


@dataclass
class Sound:
    """A chord (one or more pitches) or a rest, lasting `length` sixteenths."""

    pitches: list[tuple[int, int]]  # (diatonic index, alter); empty = rest
    length: int
    tie: bool = False       # tied to the next sound
    tied_from: bool = False
    triplet: int = 0        # 1, 2, 3: which of three eighths in the time of two
    slur: str = ""          # "start" or "stop"
    staccato: bool = False
    dynamic: str = ""       # printed under this sound: "p", "mf", "f"

    @property
    def ticks(self) -> int:
        return 4 if self.triplet else self.length * TICKS


@dataclass
class Line:
    clef: str
    bars: list[list[Sound]] = field(default_factory=list)


@dataclass
class PartSpec:
    name: str
    lines: list[Line]


@dataclass
class Case:
    name: str
    title: str
    key: int
    time: tuple[int, int]
    parts: list[PartSpec]
    staff_size: int = 20
    what: str = ""
    # bar index -> (key, metre) from that bar on, for a piece that changes.
    changes: dict[int, tuple[int, tuple[int, int]]] = field(default_factory=dict)


def key_alter(step: str, fifths: int) -> int:
    if fifths > 0 and step in SHARPS[:fifths]:
        return 1
    if fifths < 0 and step in FLATS[:-fifths]:
        return -1
    return 0


def make_line(rng: random.Random, clef: str, key: int, metre: tuple[int, int], bars: int,
              chords: float = 0.0, rests: float = 0.12, accidentals: float = 0.06,
              ties: float = 0.08, busy: float = 1.0, triplets: float = 0.0) -> Line:
    low, high = RANGES[clef]
    unit, cells = CELLS[metre]
    per_bar = metre[0] * 16 // metre[1]
    at = rng.randint(low + 3, high - 3)
    line = Line(clef)
    carry: list[tuple[int, int]] | None = None
    for bar_index in range(bars):
        sounds: list[Sound] = []
        last_bar = bar_index == bars - 1
        if last_bar or (metre == (4, 4) and rng.random() < 0.06):
            lengths = [per_bar] if per_bar in TYPES else [unit] * (per_bar // unit)
        else:
            lengths = []
            for _ in range(per_bar // unit):
                cell = rng.choice(cells)
                if busy < 1.0 and rng.random() > busy:
                    cell = [unit] if unit in TYPES else cell
                lengths.extend(cell)
        for n, length in enumerate(lengths):
            # A quarter's worth of triplet eighths in place of a plain quarter.
            # Guarded so that a line without triplets draws exactly the random
            # numbers it always did: the first eight cases must not change.
            if triplets and length == 4 and not (carry is not None and n == 0) \
                    and not last_bar and rng.random() < triplets:
                for position in (1, 2, 3):
                    at += rng.choice([-1, 1, 1, -1, 2, -2])
                    at = max(low, min(high, at))
                    sounds.append(Sound([(at, key_alter(STEPS[at % 7], key))], 2,
                                        triplet=position))
                continue
            if carry is not None and n == 0:
                sounds.append(Sound(list(carry), length, tied_from=True))
                carry = None
                continue
            if rng.random() < rests and not (last_bar and n == 0):
                sounds.append(Sound([], length))
                continue
            at += rng.choice([-2, -1, -1, 1, 1, 2, 0, 3, -3])
            at = max(low, min(high, at))
            step = STEPS[at % 7]
            alter = key_alter(step, key)
            if rng.random() < accidentals:
                if alter == -1:
                    alter = 0
                elif alter == 0 and step in "CDFGA":
                    alter = 1
                elif alter == 1:
                    alter = 0
            pitches = [(at, alter)]
            if length >= 4 and rng.random() < chords:
                for gap in rng.sample([2, 4, 5, 7], k=rng.choice([1, 1, 2])):
                    other = at - gap
                    if other >= low - 2:
                        pitches.append((other, key_alter(STEPS[other % 7], key)))
            sounds.append(Sound(pitches, length))
        final = sounds[-1]
        if not last_bar and final.pitches and not final.triplet and rng.random() < ties:
            final.tie = True
            carry = final.pitches
        line.bars.append(sounds)
    return line


def decorate(line: Line, rng: random.Random, slurs: float = 0.25, dots: float = 0.15,
             dynamics: int = 4) -> Line:
    """Put on a line what real music has around its notes and the first eight
    cases do not: slurs, staccato dots, dynamics.

    None of it changes which notes are played, so none of it is scored.  It is
    here because it is *ink*: a slur passes over the note heads and a dot sits
    beside one, and an engine that reads a bare line perfectly has more to get
    wrong on a dressed one.  Its own random stream, so the notes are untouched.
    """
    for bar_index, bar in enumerate(line.bars):
        pitched = [s for s in bar if s.pitches]
        if dynamics and bar_index % dynamics == 0 and pitched:
            pitched[0].dynamic = rng.choice(["p", "mp", "mf", "f", "ff"])
        run: list[Sound] = []
        for sound in bar + [Sound([], 0)]:
            plain = sound.pitches and not sound.tie and not sound.tied_from \
                and not sound.triplet
            if plain:
                run.append(sound)
                continue
            if len(run) >= 2 and rng.random() < slurs * 2:
                run[0].slur, run[-1].slur = "start", "stop"
            else:
                for one in run:
                    if one.length <= 4 and rng.random() < dots:
                        one.staccato = True
            run = []
    return line


def joined(first: Line, second: Line) -> Line:
    return Line(first.clef, first.bars + second.bars)


# ------------------------------------------------------------------ cases


def cases() -> list[Case]:
    out: list[Case] = []

    def solo(name, title, clef, key, metre, bars, seed, what, **kw):
        rng = random.Random(seed)
        out.append(Case(name, title, key, metre,
                        [PartSpec("Solo", [make_line(rng, clef, key, metre, bars, **kw)])],
                        what=what))

    solo("melody-c", "Study in C", "G2", 0, (4, 4), 32, 11,
         "one treble staff, no key signature, 4/4")
    solo("melody-d-34", "Waltz in D", "G2", 2, (3, 4), 40, 12,
         "two sharps, 3/4 — every F and C is sharp only by the signature")
    solo("melody-eb-68", "Jig in E flat", "G2", -3, (6, 8), 32, 13,
         "three flats, compound time")
    solo("bass-f", "Bass study in F", "F4", -1, (4, 4), 32, 14,
         "bass clef, one flat")
    solo("long-g", "Long study in G", "G2", 1, (4, 4), 96, 15,
         "ninety-six bars: more than one page, so the pages have to be joined")

    rng = random.Random(21)
    out.append(Case(
        "piano-g", "Piano piece in G", 1, (4, 4),
        [PartSpec("Piano", [make_line(rng, "G2", 1, (4, 4), 24, chords=0.35),
                            make_line(rng, "F4", 1, (4, 4), 24, chords=0.3, busy=0.5)])],
        what="a grand staff with chords in both hands"))

    rng = random.Random(22)
    out.append(Case(
        "quartet-bb", "Quartet in B flat", -2, (4, 4),
        [PartSpec("Violin I", [make_line(rng, "G2", -2, (4, 4), 24)]),
         PartSpec("Violin II", [make_line(rng, "G2", -2, (4, 4), 24, busy=0.7)]),
         PartSpec("Viola", [make_line(rng, "C3", -2, (4, 4), 24, busy=0.6)]),
         PartSpec("Cello", [make_line(rng, "F4", -2, (4, 4), 24, busy=0.5)])],
        staff_size=18,
        what="four parts on four staves, three clefs, read as a score"))

    rng = random.Random(23)
    out.append(Case(
        "duet-a-24", "Duet in A", 3, (2, 4),
        [PartSpec("Flute", [make_line(rng, "G2", 3, (2, 4), 40)]),
         PartSpec("Bassoon", [make_line(rng, "F4", 3, (2, 4), 40, busy=0.6)])],
        what="two parts, three sharps, 2/4"))

    # --- the second eight: what the first eight leave out -----------------
    # Added 2026-11-10 once the first eight read at 99.5 % and stopped being
    # able to tell two versions of the pipeline apart.

    rng, ink = random.Random(31), random.Random(131)
    out.append(Case(
        "dressed-f", "Song in F", -1, (4, 4),
        [PartSpec("Solo", [decorate(make_line(rng, "G2", -1, (4, 4), 32), ink)])],
        what="slurs, staccato and dynamics over an ordinary melody"))

    rng = random.Random(32)
    out.append(Case(
        "triplets-c", "Triplet study", 0, (4, 4),
        [PartSpec("Solo", [make_line(rng, "G2", 0, (4, 4), 28, triplets=0.25)])],
        what="eighth-note triplets among ordinary rhythms"))

    rng = random.Random(33)
    out.append(Case(
        "changes", "Piece that changes", 2, (4, 4),
        [PartSpec("Solo", [joined(make_line(rng, "G2", 2, (4, 4), 16),
                                  joined(make_line(rng, "G2", -2, (3, 4), 16),
                                         make_line(rng, "G2", -2, (2, 4), 12)))])],
        changes={16: (-2, (3, 4)), 32: (-2, (2, 4))},
        what="a change of key and of metre in the middle, then of metre again"))

    rng = random.Random(34)
    out.append(Case(
        "small-quartet", "Quartet, small print", 4, (3, 4),
        [PartSpec("Violin I", [make_line(rng, "G2", 4, (3, 4), 40)]),
         PartSpec("Violin II", [make_line(rng, "G2", 4, (3, 4), 40, busy=0.7)]),
         PartSpec("Viola", [make_line(rng, "C3", 4, (3, 4), 40, busy=0.6)]),
         PartSpec("Cello", [make_line(rng, "F4", 4, (3, 4), 40, busy=0.5)])],
        staff_size=13,
        what="four sharps, staves two thirds the usual size, as in a full score"))

    rng, ink = random.Random(35), random.Random(135)
    out.append(Case(
        "dressed-piano", "Piano piece in D", 2, (3, 4),
        [PartSpec("Piano", [
            decorate(make_line(rng, "G2", 2, (3, 4), 32, chords=0.3), ink),
            decorate(make_line(rng, "F4", 2, (3, 4), 32, chords=0.3, busy=0.5), ink,
                     dynamics=0)])],
        what="a grand staff with chords, slurs, staccato and dynamics"))

    rng = random.Random(36)
    out.append(Case(
        "five-flats", "Study in D flat", -5, (4, 4),
        [PartSpec("Solo", [make_line(rng, "G2", -5, (4, 4), 32, accidentals=0.12)])],
        what="five flats and twice the accidentals"))

    rng, ink = random.Random(37), random.Random(137)
    out.append(Case(
        "band-score", "March for six", -3, (2, 4),
        [PartSpec(name, [decorate(make_line(rng, clef, -3, (2, 4), 48, busy=busy), ink,
                                  slurs=0.15)])
         for name, clef, busy in (("Cornet", "G2", 1.0), ("Horn", "G2", 0.7),
                                  ("Baritone", "G2", 0.6), ("Trombone", "F4", 0.6),
                                  ("Euphonium", "F4", 0.7), ("Bass", "F4", 0.4))],
        staff_size=15,
        what="six parts, small staves, dressed: the nearest thing here to a band score"))

    rng = random.Random(38)
    out.append(Case(
        "alto-68", "Viola study", 1, (6, 8),
        [PartSpec("Viola", [make_line(rng, "C3", 1, (6, 8), 32)])],
        what="alto clef throughout, compound time"))
    return out


# ------------------------------------------------------------- MusicXML out


def _note(parent: ET.Element, pitch, sound: Sound, staff: int, voice: int,
          chord: bool) -> None:
    note = ET.SubElement(parent, "note")
    if pitch is None:
        ET.SubElement(note, "rest")
    else:
        if chord:
            ET.SubElement(note, "chord")
        index, alter = pitch
        node = ET.SubElement(note, "pitch")
        ET.SubElement(node, "step").text = STEPS[index % 7]
        if alter:
            ET.SubElement(node, "alter").text = str(alter)
        ET.SubElement(node, "octave").text = str(index // 7)
    ET.SubElement(note, "duration").text = str(sound.ticks)
    if pitch is not None:
        if sound.tied_from:
            ET.SubElement(note, "tie").set("type", "stop")
        if sound.tie:
            ET.SubElement(note, "tie").set("type", "start")
    ET.SubElement(note, "voice").text = str(voice)
    name, dots = ("eighth", 0) if sound.triplet else TYPES[sound.length]
    ET.SubElement(note, "type").text = name
    for _ in range(dots):
        ET.SubElement(note, "dot")
    if sound.triplet:
        change = ET.SubElement(note, "time-modification")
        ET.SubElement(change, "actual-notes").text = "3"
        ET.SubElement(change, "normal-notes").text = "2"
    ET.SubElement(note, "staff").text = str(staff)
    marks: list[ET.Element] = []
    if pitch is not None and not chord:
        if sound.tied_from:
            marks.append(ET.Element("tied", type="stop"))
        if sound.tie:
            marks.append(ET.Element("tied", type="start"))
        if sound.slur:
            marks.append(ET.Element("slur", type=sound.slur, number="1"))
        if sound.triplet == 1:
            marks.append(ET.Element("tuplet", type="start", bracket="yes"))
        if sound.triplet == 3:
            marks.append(ET.Element("tuplet", type="stop"))
        if sound.staccato:
            articulations = ET.Element("articulations")
            ET.SubElement(articulations, "staccato")
            marks.append(articulations)
    elif pitch is not None:
        if sound.tied_from:
            marks.append(ET.Element("tied", type="stop"))
        if sound.tie:
            marks.append(ET.Element("tied", type="start"))
    if marks:
        ET.SubElement(note, "notations").extend(marks)


def _attributes(measure: ET.Element, spec: PartSpec, key: int, metre: tuple[int, int],
                first: bool) -> None:
    attributes = ET.SubElement(measure, "attributes")
    if first:
        ET.SubElement(attributes, "divisions").text = str(DIV)
    ET.SubElement(ET.SubElement(attributes, "key"), "fifths").text = str(key)
    time = ET.SubElement(attributes, "time")
    ET.SubElement(time, "beats").text = str(metre[0])
    ET.SubElement(time, "beat-type").text = str(metre[1])
    if not first:
        return
    if len(spec.lines) > 1:
        ET.SubElement(attributes, "staves").text = str(len(spec.lines))
    for s, line in enumerate(spec.lines, start=1):
        clef = ET.SubElement(attributes, "clef")
        if len(spec.lines) > 1:
            clef.set("number", str(s))
        ET.SubElement(clef, "sign").text = line.clef[0]
        ET.SubElement(clef, "line").text = line.clef[1]


def to_musicxml(case: Case) -> ET.ElementTree:
    root = ET.Element("score-partwise", version="3.1")
    ET.SubElement(ET.SubElement(root, "work"), "work-title").text = case.title
    part_list = ET.SubElement(root, "part-list")
    for n, spec in enumerate(case.parts, start=1):
        entry = ET.SubElement(part_list, "score-part", id=f"P{n}")
        ET.SubElement(entry, "part-name").text = spec.name
    for n, spec in enumerate(case.parts, start=1):
        part = ET.SubElement(root, "part", id=f"P{n}")
        key, metre = case.key, case.time
        for bar in range(len(spec.lines[0].bars)):
            measure = ET.SubElement(part, "measure", number=str(bar + 1))
            if bar in case.changes:
                key, metre = case.changes[bar]
            if bar == 0 or bar in case.changes:
                _attributes(measure, spec, key, metre, first=bar == 0)
            per_bar = metre[0] * 16 // metre[1] * TICKS
            for s, line in enumerate(spec.lines, start=1):
                if s > 1:
                    ET.SubElement(ET.SubElement(measure, "backup"), "duration").text = str(per_bar)
                for sound in line.bars[bar]:
                    if sound.dynamic:
                        direction = ET.SubElement(measure, "direction", placement="below")
                        ET.SubElement(ET.SubElement(ET.SubElement(
                            direction, "direction-type"), "dynamics"), sound.dynamic)
                        ET.SubElement(direction, "staff").text = str(s)
                    if not sound.pitches:
                        _note(measure, None, sound, s, s, False)
                    for k, pitch in enumerate(sound.pitches):
                        _note(measure, pitch, sound, s, s, k > 0)
    ET.indent(root)
    return ET.ElementTree(root)

# ---------------------------------------------------------------- engraving


def engrave(musicxml: Path, pdf: Path, staff_size: int, rewrite=None) -> None:
    """MusicXML -> LilyPond -> PDF, plainly.  Not `sheeets.engrave`: that one
    lays a *part* out, and this wants an ordinary page of an ordinary score.
    `rewrite` may change the LilyPond source before it is engraved."""
    ly = pdf.with_suffix(".ly")
    run = subprocess.run(
        [*_spawn("musicxml2ly"), "--no-beaming", "--output", str(ly), str(musicxml)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    if not ly.exists():
        raise RuntimeError(f"musicxml2ly wrote nothing: {run.stderr[-800:]}")
    source = ly.read_text(encoding="utf-8")
    if rewrite is not None:
        source = rewrite(source)
    head = (f'#(set-global-staff-size {staff_size})\n'
            '\\paper { #(set-paper-size "a4") tagline = ##f }\n')
    marker = "\\version"
    at = source.find(marker)
    end = source.find("\n", at) + 1 if at >= 0 else 0
    ly.write_text(source[:end] + head + source[end:], encoding="utf-8")
    run = subprocess.run(
        [*_spawn("lilypond"), "-dno-point-and-click", "-o", str(pdf.with_suffix("")), str(ly)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    if not pdf.exists():
        raise RuntimeError(f"lilypond wrote no PDF: {run.stderr[-800:]}")


DEGRADE = {
    # name: (dpi, rotation in degrees, blur radius, noise sigma, black level, white level)
    "scan": (300, 0.6, 0.6, 6.0, 30, 235),
    "photocopy": (300, -1.1, 1.0, 14.0, 55, 215),
    "phone": (200, 1.7, 1.2, 10.0, 45, 225),
}


def degrade(pdf: Path, folder: Path, how: str, seed: int = 0) -> Path:
    """Turn the clean PDF into a folder of page images that look scanned.

    Rotation, blur, grain and a squeezed grey range — the four things a flatbed
    does to a page.  It does not do what paper does: no show-through, no
    binding shadow, no curl, no pencil.  A page from here is easier than a real
    scan of the same engraving.
    """
    import numpy as np
    import pymupdf
    from PIL import Image, ImageFilter

    dpi, angle, blur, sigma, black, white = DEGRADE[how]
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.png"):
        old.unlink()
    rng = np.random.default_rng(seed)
    with pymupdf.open(pdf) as document:
        for index, page in enumerate(document):
            pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
            image = Image.frombytes("L", (pix.width, pix.height), pix.samples)
            image = image.rotate(angle, resample=Image.BICUBIC, fillcolor=255, expand=False)
            image = image.filter(ImageFilter.GaussianBlur(blur))
            array = np.asarray(image, dtype=np.float32)
            array = black + array * (white - black) / 255.0
            array += rng.normal(0.0, sigma, array.shape)
            Image.fromarray(np.clip(array, 0, 255).astype("uint8")).save(
                folder / f"page{index + 1:03d}.png", dpi=(dpi, dpi))
    return folder


# ------------------------------------------------------------------ running


def run_case(case: Case, workdir: Path, how: str | None, reuse: bool,
             options: dict) -> dict:
    from sheeets.transcribe import transcribe

    holder = workdir / case.name
    holder.mkdir(parents=True, exist_ok=True)
    truth_path = holder / "truth.musicxml"
    truth = to_musicxml(case)
    truth.write(truth_path, encoding="UTF-8", xml_declaration=True)
    pdf = holder / "truth.pdf"
    if not (reuse and pdf.exists()):
        engrave(truth_path, pdf, case.staff_size)
    source: Path = pdf
    tag = how or "clean"
    if how:
        source = degrade(pdf, holder / f"pages-{how}", how)
    started = time.time()
    # Another engine's reading is another row: `input` carries it so that the
    # history keeps the Audiveris row beside it instead of overwriting it.
    options = dict(options)
    two = options.pop("two", False)
    engine = options.get("engine")
    mode = "two" if two else (engine if isinstance(engine, str) else "")
    row: dict = {"name": case.name, "input": f"{tag}+{mode}" if mode else tag}
    out_tag = f"{tag}-{mode}" if mode else tag
    try:
        if two:  # as `sheeets transcribe` runs when both engines are installed
            from sheeets.two_engines import read_with_two_engines
            result = read_with_two_engines(source, holder / f"read-{out_tag}.musicxml",
                                           workdir=holder / f"two-{tag}", reuse=reuse,
                                           preview=False, readings=options.get("readings", 3))
        else:
            result = transcribe(source, holder / f"read-{out_tag}.musicxml",
                                workdir=holder / f"work-{out_tag}", reuse=reuse,
                                preview=False, **options)
    except Exception as exc:  # a case that cannot be read is a result too
        row["error"] = str(exc).strip().splitlines()[-1][:200]
        return row
    comparison = notes_mod.compare(notes_mod.staves(truth),
                                   notes_mod.staves(ET.parse(result.musicxml)))
    t = comparison.total
    row.update({
        "seconds": round(time.time() - started, 1),
        "staves": [comparison.staves_truth, comparison.staves_read],
        "notes": t.truth, "read": t.read, "exact": t.exact,
        "pitch_onset": t.pitch_onset, "onset": t.onset,
        "f1": round(t.f1, 4), "pitch_f1": round(t.pitch_f1, 4),
        "bars": t.bars, "bars_exact": t.bars_exact,
        "bars_missing": t.bars_missing, "bars_extra": t.bars_extra,
        "keys": [t.keys_right, t.keys], "times": [t.times_right, t.times],
        "clefs": [t.clefs_right, t.clefs],
        "doubts": len(result.doubts),
        "doubt_bars_wrong": None, "wrong_bars_flagged": None,
    })
    # How good is the doubt list?  Two questions, and both matter: of the bars
    # that are wrong, how many were pointed at; of the bars pointed at, how
    # many are wrong.
    wrong = set()
    for d in comparison.differences:
        if d.read_bar is not None:
            wrong.add((d.staff, d.read_bar))
    flagged = result.flagged_bars()
    if flagged is not None:
        row["wrong_bars"] = len(wrong)
        row["flagged_bars"] = len(flagged)
        row["wrong_and_flagged"] = len(wrong & flagged)
    (holder / f"differences-{out_tag}.txt").write_text(
        "\n".join(d.describe() for d in comparison.differences), encoding="utf-8")
    return row


def render(rows: list[dict], previous: dict[str, dict]) -> None:
    print(f"{'case':<16}{'input':<10}{'notes':>6}{'exact':>7}{'F1':>8}{'pitch':>8}"
          f"{'bars':>10}{'wrong':>7}{'flagged':>9}{'caught':>8}{'sec':>7}  change")
    for row in rows:
        if "error" in row:
            print(f"{row['name']:<16}{row['input']:<10}  FAILED: {row['error']}")
            continue
        before = previous.get(f"{row['name']}|{row['input']}")
        change = ""
        if before and "f1" in before:
            delta = row["f1"] - before["f1"]
            change = f"{delta:+.4f}" if abs(delta) >= 0.00005 else "="
        print(f"{row['name']:<16}{row['input']:<10}{row['notes']:>6}{row['exact']:>7}"
              f"{row['f1']:>8.3f}{row['pitch_f1']:>8.3f}"
              f"{str(row['bars_exact']) + '/' + str(row['bars']):>10}"
              f"{row.get('wrong_bars', ''):>7}{row.get('flagged_bars', ''):>9}"
              f"{row.get('wrong_and_flagged', ''):>8}{row['seconds']:>7}  {change}")
    good = [r for r in rows if "error" not in r]
    if good:
        def total(name: str) -> int:
            return sum(r.get(name) or 0 for r in good)

        notes, exact, read = total("notes"), total("exact"), total("read")
        p, r_ = exact / max(1, read), exact / max(1, notes)
        # Two different questions about the doubt list, and a run can be good
        # at one and bad at the other: `caught` of `wrong` is how many of the
        # wrong bars a person would have been sent to; `flagged` is how many
        # bars they would have been sent to in all.
        print(f"{'ALL':<26}{notes:>6}{exact:>7}{2 * p * r_ / max(1e-9, p + r_):>8.3f}"
              f"{'':>8}{str(total('bars_exact')) + '/' + str(total('bars')):>10}"
              f"{total('wrong_bars'):>7}{total('flagged_bars'):>9}"
              f"{total('wrong_and_flagged'):>8}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workdir", default="work/roundtrip")
    parser.add_argument("--only", default="")
    parser.add_argument("--degrade", default="", choices=["", *DEGRADE])
    parser.add_argument("--fresh", action="store_true", help="ignore cached recognition")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--readings", default=None,
                        help="a count, or the renderings to read with: plain,clean,large")
    parser.add_argument("--no-resolve", action="store_true",
                        help="report where readings differ but keep the main one everywhere")
    parser.add_argument("--jobs", type=int, default=4, help="cases to run at once")
    parser.add_argument("--switches", default="", help="engine switches to turn on")
    parser.add_argument("--tag", default="", help="name for this run's results file")
    parser.add_argument("--two", action="store_true",
                        help="copisteria writes, audiveris checks (three readings unless --readings)")
    parser.add_argument("--engine", default="", help="read with this engine alone, e.g. copisteria")
    args = parser.parse_args(argv)

    chosen = [c for c in cases() if not args.only or args.only in c.name]
    if args.list:
        for case in cases():
            print(f"{case.name:<16}{case.what}")
        return 0
    workdir = Path(args.workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    history = workdir / "results.json"
    previous = {}
    if history.exists():
        previous = {f"{r['name']}|{r['input']}": r for r in json.loads(history.read_text())}
    options: dict = {"resolve": not args.no_resolve}
    if args.readings is not None:
        options["readings"] = int(args.readings) if args.readings.isdigit() \
            else args.readings.split(",")
    if args.switches:
        from sheeets.recognize.engines import AudiverisRecognizer
        options["engine"] = AudiverisRecognizer(switches=tuple(args.switches.split(",")))
    if args.engine:
        options["engine"] = args.engine
    if args.two:
        options["two"] = True
    from concurrent.futures import ThreadPoolExecutor

    def one(case: Case) -> dict:
        row = run_case(case, workdir, args.degrade or None, not args.fresh, options)
        print(f"... {case.name} done", file=sys.stderr, flush=True)
        return row

    # The engine is a subprocess, so threads are the right shape; a case is
    # independent of every other.
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        rows = list(pool.map(one, chosen))
    render(rows, previous)
    merged = dict(previous)
    merged.update({f"{r['name']}|{r['input']}": r for r in rows})
    history.write_text(json.dumps(list(merged.values()), indent=2))
    if args.tag:
        (workdir / f"results-{args.tag}.json").write_text(json.dumps(rows, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
