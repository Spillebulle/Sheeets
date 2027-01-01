"""A made-up score for the measuring run: every feature, and a lot of it.

The app's measuring page (`app/src/lib/measure.svelte.ts`) times a device on
this piece (`score`) after one percussionist's part (`stress_part.py`,
`part`); a partial run takes either.  It is made up, note by note, by the rules below, so
it is nobody's music and carries nobody's name; it is the same every time it
is made (one seeded random source), so two runs measure the same piece.

The owner (2026-12-07): "make a new test piece that has every single feature
we support, and it should be quite large as this is intended as a stress
test ... up to 11 pages and very intense.  That is the standard.  Our
measurement testing should be stressing the device, so larger and more
features than that."

What it holds (each from the code that reads, draws, plays or edits it):

- **Parts** (11): vibraphone, glockenspiel (written two octaves down,
  `sounding._WRITTEN`), xylophone with an 8va line, marimba on two staves
  (treble and bass, `<staves>2`), timpani (bass clef, keys, glissandos), a
  snare drum and a bass drum on one-line staves (`<staff-lines>1`,
  `one_line.py`), a percussionist changing instruments on a one-line staff
  (words that name an instrument, `sounding` instrument changes), a drum kit
  on five lines with a General MIDI map (`<midi-unpitched>`, x, circle-x,
  diamond and triangle heads, two voices), bongos and congas on five lines
  (a set dealt out by place, `sounding._among`), and a piano on two staves
  with chord symbols, a pedal line and lyrics.
- **Frame**: a pickup bar, time signatures 4/4, 3/4, 6/8, 5/4, 7/8, 2/2,
  12/8 and 3/8, key signatures from five flats to four sharps (left off the
  percussion), clef changes (piano and marimba lower staves to treble and
  back, timpani to tenor), a second movement after a final barline on a new
  page (`viewer.movement_starts`, `page_breaks`).
- **Notes**: every value from the whole note to the 64th, single and double dots,
  tuplets of 3, 5, 6 and 7 with brackets, chords, ties across bars, rests of
  every value and whole-bar rests, grace notes (slashed), cue notes, every
  notehead the editor writes (`edits` heads: x, circle-x, cross, triangle,
  inverted triangle, diamond, slash, square, none; parentheses), accidentals
  outside the key, beams to four levels.
- **Signs on notes**: every articulation, ornament and technical mark the
  editor writes (`signs.mark`), arpeggios, let-ring ties, sticking
  (`<fingering>` R/L), fermatas, accents struck harder (`sounding`), single
  -note rolls of 1, 2, 3 and 4 strokes and unmeasured (`<tremolo>`), trills
  with wavy lines, slurs, glissandos and slides, note-level sfz.
- **Over the staff**: dynamics from pppp to ffff and fp, sfp; hairpins long
  and short, one begun at its own dynamic (`render.hairpins_after_dynamics`);
  tempo marks with metronome and `<sound tempo>`, tempo words, a metric
  modulation; rehearsal letters in boxes every system or so; expression and
  playing words (soft mallets, brushes, snares off, l.v., ...); instrument
  changes; octave lines; a pedal line.
- **Form**: repeats with first and second endings (one played three times),
  segno, To Coda, D.S. al Coda and the coda, Fine; barlines double, dashed,
  dotted, heavy, tick, short and final; multi-bar rests (`<multiple-rest>`)
  on every part at once and on single parts; one-bar and two-bar repeat
  signs (`<measure-repeat>`).
- **Layout**: credits (title, subtitle, composer, arranger, rights) and
  system breaks (`<print new-system="yes">`) every few bars.

`musicxml()` makes the file; `original(music)` draws it (or the part) as
the server draws pages and returns them as a PDF, to upload as the piece's
original so that Check can be entered.  `tools/stress_piece.py` writes
them to files.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from xml.sax.saxutils import escape

TITLE = "Stress study"
DIV = 1680                                   # divisions to a quarter: 3, 5, 6, 7 and the 64th fit
WHOLE = 4 * DIV
TYPES = {"breve": 2 * WHOLE, "whole": WHOLE, "half": WHOLE // 2, "quarter": DIV, "eighth": DIV // 2,
         "16th": DIV // 4, "32nd": DIV // 8, "64th": DIV // 16}
LEVELS = {"eighth": 1, "16th": 2, "32nd": 3, "64th": 4}
STEPS = "CDEFGAB"
SHARPS, FLATS = "FCGDAEB", "BEADGCF"

ARTICULATIONS = ["accent", "strong-accent", "staccato", "tenuto", "detached-legato", "staccatissimo",
                 "spiccato", "stress", "unstress", "breath-mark", "caesura", "scoop", "plop", "doit",
                 "falloff"]
ORNAMENTS = ["trill-mark", "turn", "inverted-turn", "mordent", "inverted-mordent", "schleifer", "shake"]
TECHNICAL = ["up-bow", "down-bow", "open-string", "stopped", "snap-pizzicato", "harmonic",
             "thumb-position", "double-tongue", "triple-tongue", "open", "half-muted"]
HEADS = ["x", "circle-x", "cross", "triangle", "inverted triangle", "diamond", "slash", "square", "circled", "none"]
DYNAMICS = ["pppp", "ppp", "pp", "p", "mp", "mf", "f", "ff", "fff", "ffff", "fp", "sfp"]
WORDS = ["dolce", "espressivo", "cresc.", "dim.", "subito", "sempre", "poco a poco", "marcato"]
# ("with sticks": "sticks" alone over a drum is played as the instrument
# Sticks, struck together, `instruments.named` preferring a name to a way.)
WAYS = {"pitched": ["soft mallets", "hard mallets", "medium mallets", "l.v.", "ord.", "motor"],
        "drum": ["snares off", "snares on", "brushes", "with sticks", "rim shot", "ord."],
        "kit": ["brushes", "with sticks", "rim", "ord."]}
TEMPOS = [("Allegro", 132), ("Andante", 76), ("Presto", 168), ("Moderato", 108), ("Vivace", 152),
          ("Adagio", 60), ("Allegretto", 116)]
METRES = [(4, 4), (3, 4), (6, 8), (5, 4), (7, 8), (2, 2), (12, 8), (3, 8), (4, 4)]
KEYS = [0, 2, -3, 4, -1, -5, 3, 1, -2]
SECTION = 8                                  # bars to a section; a rehearsal letter at each


@dataclass
class Part:
    id: str
    name: str
    short: str
    kind: str                                # pitched, grand, timpani, line, kit, set
    clefs: list[tuple[str, int]]             # (sign, line) per staff
    low: int = 0                             # the lowest written note, as a step number
    high: int = 0
    lines: int = 5
    midi: dict[str, int] = field(default_factory=dict)


def _step(n: int) -> tuple[str, int]:
    """A step number (C4 = 28) as (step, octave)."""
    return STEPS[n % 7], n // 7


def _n(step: str, octave: int) -> int:
    return octave * 7 + STEPS.index(step)


KIT = {"kick": ("F", 4, 36, "normal"), "snare": ("C", 5, 38, "normal"), "hat": ("G", 5, 42, "x"),
       "openhat": ("G", 5, 46, "circle-x"), "pedal": ("D", 4, 44, "x"), "ride": ("F", 5, 51, "x"),
       "bell": ("F", 5, 53, "diamond"), "crash": ("A", 5, 49, "x"), "hightom": ("E", 5, 50, "normal"),
       "midtom": ("D", 5, 47, "normal"), "lowtom": ("B", 4, 45, "normal"), "floor": ("A", 4, 41, "normal"),
       "rim": ("C", 5, 37, "x"), "cowbell": ("E", 5, 56, "triangle")}

PARTS = [
    Part("P1", "Vibraphone", "Vib.", "pitched", [("G", 2)], _n("F", 4), _n("F", 6)),
    Part("P2", "Glockenspiel", "Glock.", "pitched", [("G", 2)], _n("G", 4), _n("C", 7)),
    Part("P3", "Xylophone", "Xyl.", "pitched", [("G", 2)], _n("F", 4), _n("C", 7)),
    Part("P4", "Marimba", "Mar.", "grand", [("G", 2), ("F", 4)], _n("A", 2), _n("C", 7)),
    Part("P5", "Timpani", "Timp.", "timpani", [("F", 4)], _n("D", 2), _n("A", 3)),
    Part("P6", "Snare drum", "S. D.", "line", [("percussion", 0)], lines=1),
    Part("P7", "Bass drum", "B. D.", "line", [("percussion", 0)], lines=1),
    Part("P8", "Percussion", "Perc.", "line", [("percussion", 0)], lines=1),
    Part("P9", "Drum kit", "D. Kit", "kit", [("percussion", 0)], midi={k: v[2] for k, v in KIT.items()}),
    Part("P10", "Bongos, Congas", "Bgo., Cga.", "set", [("percussion", 0)]),
    Part("P11", "Piano", "Pno.", "grand", [("G", 2), ("F", 4)], _n("C", 2), _n("C", 7)),
]


@dataclass
class Ev:
    dur: int                                 # divisions, as sounding (after a tuplet)
    type: str
    dots: int = 0
    notes: list = field(default_factory=list)   # [(step, alter, octave)] pitched, [(step, octave, head, instr)] unpitched
    unpitched: bool = False
    head: str = ""
    paren: bool = False
    tuplet: tuple | None = None              # (actual, normal, "start"|"stop"|"", bracket number)
    tie: str = ""                            # start, stop, both
    marks: list[str] = field(default_factory=list)   # XML inside <notations>
    before: list[str] = field(default_factory=list)  # directions to stand before it
    grace: bool = False
    cue: bool = False
    lyric: str = ""
    syllabic: str = "single"
    measure_rest: bool = False
    beam: list[str] = field(default_factory=list)


def length(kind: str, dots: int = 0) -> int:
    base = TYPES[kind]
    return base + (base // 2 if dots >= 1 else 0) + (base // 4 if dots >= 2 else 0)


def rests_for(span: int) -> list[Ev]:
    """Rests filling `span` divisions, longest first."""
    out = []
    for kind in ("whole", "half", "quarter", "eighth", "16th", "32nd", "64th"):
        for dots in (1, 0):
            d = length(kind, dots)
            while span >= d and not (dots and kind == "64th"):
                out.append(Ev(d, kind, dots))
                span -= d
    assert span == 0, span
    return out


class Maker:
    def __init__(self, bars: int, seed: int = 20261207) -> None:
        self.rng = random.Random(seed)
        self.bars = bars
        self.ids: dict[str, int] = {}
        self.letter = 0

    def counter(self, kind: str) -> int:
        """How many times this has been asked for `kind` before."""
        self.ids["#" + kind] = self.ids.get("#" + kind, -1) + 1
        return self.ids["#" + kind]

    def ident(self, kind: str) -> str:
        self.ids[kind] = self.ids.get(kind, 0) + 1
        return f"{kind}-{self.ids[kind]}"

    # ------------------------------------------------------------- plan

    def plan(self) -> list[dict]:
        """What happens in each bar, for every part: its metre, key, the
        section it is in and what the form puts there."""
        bars = []
        section = 0
        b = 0
        mid = (self.bars // 2) // SECTION * SECTION
        while b < self.bars:
            beats, beat_type = METRES[section % len(METRES)]
            key = KEYS[section % len(KEYS)]
            tempo = TEMPOS[section % len(TEMPOS)]
            for k in range(SECTION):
                if b >= self.bars:
                    break
                bars.append({"index": b, "section": section, "in": k, "beats": beats, "beat_type": beat_type,
                             "key": key, "tempo": tempo, "pickup": False})
                b += 1
            section += 1
        bars[0].update(pickup=True, beats=4, beat_type=4, key=0)
        last = len(bars) - 1
        sections = bars[-1]["section"] + 1
        for bar in bars:
            s, k = bar["section"], bar["in"]
            bar["kind"] = ["runs", "tuplets", "chords", "long", "fast", "rests", "groove", "signs"][s % 8]
            bar["tacet"] = 0                       # a multi-bar rest for every part: its length at its first bar
            bar["repeat_start"] = s % 5 == 1 and k == 0
            bar["ending1"] = s % 5 == 1 and k == SECTION - 2
            bar["ending2"] = s % 5 == 1 and k == SECTION - 1
            bar["times"] = 3 if s % 10 == 6 else 2
            bar["simile"] = bar["kind"] == "groove" and k in (2, 3, 4)
            bar["simile_two"] = bar["kind"] == "groove" and k in (6, 7)
            bar["barline"] = {0: "heavy", 1: "light-light", 2: "dashed", 3: "dotted", 4: "tick", 5: "short"}.get(
                s % 8) if k == 3 else None
            bar["new_system"] = k % 4 == 0 and bar["index"] > 0
            bar["movement"] = bar["index"] == mid
        # Tacets: every part rests together, inside one section (one metre), at two places.
        for at, n in ((5 * SECTION + 2, 4), (7 * SECTION + 1, 6)):
            if at + n < last - SECTION:
                bars[at]["tacet"] = n
                for i in range(at, at + n):
                    bars[i]["resting"] = True
        # The form: segno, to coda, D.S. al coda, the coda, fine.
        # (a short piece, for the tests, has what fits)
        if last > 6 * SECTION:
            bars[2 * SECTION + 1]["segno"] = True
            bars[3 * SECTION + 4]["to_coda"] = True
            bars[last - SECTION]["ds"] = True
            bars[last - SECTION + 1]["coda"] = True
        if mid > 0:
            bars[mid - 1]["fine"] = True
        bars[last]["final"] = True
        self.planned = bars
        return bars

    # ------------------------------------------------------------- music

    def pitch(self, part: Part, n: int, key: int) -> tuple[str, int, int]:
        n = max(part.low, min(part.high, n))
        step, octave = _step(n)
        alter = (1 if step in SHARPS[:key] else 0) if key > 0 else (-1 if step in FLATS[:-key] else 0)
        if self.rng.random() < 0.12:
            alter += self.rng.choice((-1, 1))
            alter = max(-2, min(2, alter))
        return (step, alter, octave)

    def line_of(self, part: Part, bar: dict, staff: int, span: int, voice: int = 1) -> list[Ev]:
        """One voice of one staff of a pitched part for one bar."""
        kind, rng = bar["kind"], self.rng
        low, high = part.low, part.high
        if part.kind == "grand":
            middle = _n("C", 4)
            low, high = (middle, high) if staff == 1 else (low, middle + 2)
        centre = (low + high) // 2
        walk = [centre]

        def nxt() -> int:
            walk.append(max(low, min(high, walk[-1] + rng.choice((-2, -1, 1, 2, 3, -3)))))
            return walk[-1]

        def note(kind_: str, dots: int = 0, chord: int = 1, dur: int | None = None) -> Ev:
            top = nxt()
            notes = [self.pitch(part, top - 2 * i, bar["key"]) for i in range(chord)]
            return Ev(dur or length(kind_, dots), kind_, dots, notes)

        out: list[Ev] = []
        beat = WHOLE // bar["beat_type"]
        if bar["beat_type"] == 8 and bar["beats"] % 3 == 0:
            beat *= 3
        left = span
        if kind == "runs":
            while left >= TYPES["eighth"]:
                e = note("eighth")
                if rng.random() < 0.3:
                    e.marks.append(f"<articulations><{rng.choice(ARTICULATIONS[:6])}/></articulations>")
                out.append(e)
                left -= e.dur
            if out:
                out[0].marks.append('<slur type="start" number="1"/>')
                out[-1].marks.append('<slur type="stop" number="1"/>')
        elif kind == "tuplets":
            choices = [(3, 2, "eighth"), (5, 4, "16th"), (6, 4, "16th"), (7, 4, "16th"), (3, 2, "quarter")]
            while left > 0:
                actual, normal, t = choices[self.counter("tuplet") % len(choices)]
                whole_group = TYPES[t] * normal
                if whole_group > left:
                    out += rests_for(left)
                    break
                for i in range(actual):
                    e = note(t, dur=whole_group // actual)
                    e.tuplet = (actual, normal, "start" if i == 0 else "stop" if i == actual - 1 else "", 1)
                    out.append(e)
                left -= whole_group
        elif kind == "chords":
            while left >= DIV:
                e = note("quarter", chord=rng.choice((2, 3, 4)))
                if rng.random() < 0.4:
                    e.marks.append("<arpeggiate/>")
                if rng.random() < 0.3:
                    e.marks.append(f"<technical><{rng.choice(TECHNICAL)}/></technical>")
                out.append(e)
                left -= DIV
            out += rests_for(left)
            if out and bar["in"] == SECTION - 1:
                out[-1].marks.append('<fermata type="upright"/>')
        elif kind == "long":
            opening = (("whole", 0),) if bar["index"] % 2 else (("quarter", 2), ("eighth", 0))
            for kind_, dots in (*opening, ("half", 1), ("half", 0), ("quarter", 1), ("quarter", 0)):
                d = length(kind_, dots)
                if d <= left:
                    e = note(kind_, dots)
                    if rng.random() < 0.5:
                        e.marks.append(f'<ornaments><tremolo type="{"unmeasured" if rng.random() < 0.2 else "single"}">{rng.choice((1, 2, 3, 3, 4))}</tremolo></ornaments>')
                    elif rng.random() < 0.5:
                        e.marks.append('<ornaments><trill-mark/><wavy-line type="start" number="1"/></ornaments>')
                        e.marks.append('<ornaments><wavy-line type="stop" number="1"/></ornaments>')
                    out.append(e)
                    left -= d
            out += rests_for(left)
        elif kind == "fast":
            grace = note("eighth")
            grace.grace, grace.dur = True, 0
            out.append(grace)
            while left >= TYPES["16th"]:
                t = "32nd" if left >= TYPES["32nd"] * 4 and rng.random() < 0.6 else "16th"
                if t == "32nd" and rng.random() < 0.3:
                    for _ in range(2):
                        out.append(note("64th"))
                    left -= 2 * TYPES["64th"]
                    continue
                e = note(t)
                out.append(e)
                left -= e.dur
            out += rests_for(left)
        elif kind == "rests":
            for kind_, dots in (("quarter", 0), ("eighth", 1), ("16th", 0), ("eighth", 0), ("32nd", 0),
                                ("32nd", 0), ("16th", 0)):
                d = length(kind_, dots)
                if d <= left:
                    out.append(Ev(d, kind_, dots))
                    left -= d
                    if left >= d:
                        e = note(kind_, dots)
                        e.marks.append(f"<ornaments><{rng.choice(ORNAMENTS)}/></ornaments>")
                        out.append(e)
                        left -= d
            out += rests_for(left)
        elif kind == "signs":
            while left >= TYPES["eighth"]:
                e = note("eighth", chord=rng.choice((1, 1, 2)))
                e.marks.append(f"<articulations><{ARTICULATIONS[self.counter("sign") % len(ARTICULATIONS)]}/></articulations>")
                out.append(e)
                left -= e.dur
            out += rests_for(left)
        else:                                          # groove: dotted rhythms and ties
            while left > 0:
                if left >= length("quarter", 1) + TYPES["eighth"]:
                    out += [note("quarter", 1), note("eighth")]
                    left -= DIV * 2
                else:
                    out += rests_for(left)
                    left = 0
        return out

    def drum_line(self, part: Part, bar: dict, span: int) -> list[Ev]:
        """A one-line staff: everything on the line (E4 under the percussion clef)."""
        rng, kind = self.rng, bar["kind"]
        out: list[Ev] = []
        left = span

        def hit(t: str, dots: int = 0, dur: int | None = None) -> Ev:
            return Ev(dur or length(t, dots), t, dots, [("E", 4, "", "")], unpitched=True)

        if kind in ("long", "chords"):
            while left >= DIV:
                t = "half" if left >= TYPES["half"] else "quarter"
                e = hit(t)
                e.marks.append(f'<ornaments><tremolo type="single">{rng.choice((3, 3, 2, 1, 4))}</tremolo></ornaments>')
                if rng.random() < 0.3:
                    e.tie = "start"
                out.append(e)
                left -= e.dur
            for a, b in zip(out, out[1:]):
                if a.tie == "start":
                    b.tie = "stop" if not b.tie else "both"
        elif kind == "tuplets":
            while left >= DIV:
                for i in range(3):
                    e = hit("eighth", dur=DIV // 3)
                    e.tuplet = (3, 2, "start" if i == 0 else "stop" if i == 2 else "", 1)
                    out.append(e)
                left -= DIV
        else:
            while left >= TYPES["16th"]:
                t = rng.choice(("eighth", "16th", "16th", "eighth")) if left >= TYPES["eighth"] else "16th"
                e = hit(t)
                if rng.random() < 0.25:
                    flam = hit("eighth")
                    flam.grace, flam.dur = True, 0
                    out.append(flam)
                if rng.random() < 0.3:
                    e.marks.append("<articulations><accent/></articulations>")
                e.marks.append(f'<technical><fingering placement="above">{"RL"[len(out) % 2]}</fingering></technical>')
                out.append(e)
                left -= e.dur
        out += rests_for(left)
        return out

    def kit_voices(self, part: Part, bar: dict, span: int) -> list[list[Ev]]:
        """Hands above (cymbals, snare, toms), feet below."""
        rng = self.rng
        hands, feet = [], []

        def hit(names: list[str], t: str, dots: int = 0, dur: int | None = None) -> Ev:
            notes = [(KIT[n][0], KIT[n][1], KIT[n][3], n) for n in names]
            return Ev(dur or length(t, dots), t, dots, notes, unpitched=True)

        left = span
        top = "ride" if bar["section"] % 2 else "hat"
        i = 0
        while left >= TYPES["eighth"]:
            names = [top] + (["snare"] if i % 4 == 2 else []) + (["crash"] if i == 0 and bar["in"] == 0 else [])
            if bar["kind"] == "fast" and i % 4 == 3:
                for t in ("hightom", "midtom"):
                    hands.append(hit([t], "16th"))
                left -= TYPES["eighth"]
            else:
                e = hit(names, "eighth")
                if rng.random() < 0.15:
                    e.notes[0] = (*KIT["openhat"][:2], "circle-x", "openhat") if top == "hat" else (*KIT["bell"][:2], "diamond", "bell")
                hands.append(e)
                left -= TYPES["eighth"]
            i += 1
        hands += rests_for(left)
        left = span
        while left >= DIV:
            feet.append(hit(["kick"] if rng.random() < 0.7 else ["kick", "pedal"], "quarter"))
            left -= DIV
        feet += rests_for(left)
        return [hands, feet]

    def set_line(self, part: Part, bar: dict, span: int) -> list[Ev]:
        """Bongos and congas: four places on five lines, every head the editor writes."""
        rng = self.rng
        places = [("E", 5), ("C", 5), ("A", 4), ("F", 4)]
        out, left = [], span
        while left >= TYPES["16th"]:
            t = "16th" if rng.random() < 0.5 else "eighth"
            if TYPES[t] > left:
                t = "16th"
            step, octave = rng.choice(places)
            head = HEADS[len(out) % len(HEADS)] if bar["kind"] == "signs" else ("normal" if rng.random() < 0.8 else rng.choice(HEADS))
            e = Ev(TYPES[t], t, 0, [(step, octave, head, "")], unpitched=True, paren=rng.random() < 0.05)
            out.append(e)
            left -= e.dur
        out += rests_for(left)
        return out

    # ------------------------------------------------------------- beams

    def beam(self, events: list[Ev], beat: int) -> None:
        at, groups, cur, start = 0, [], [], 0
        for e in events:
            if e.grace:
                continue
            if at // beat != start // beat or not e.notes or e.type not in LEVELS:
                if len(cur) > 1:
                    groups.append(cur)
                cur, start = [], at
            if e.notes and e.type in LEVELS:
                if not cur:
                    start = at
                cur.append(e)
            at += e.dur
        if len(cur) > 1:
            groups.append(cur)
        for g in groups:
            for level in range(1, 5):
                for i, e in enumerate(g):
                    if LEVELS[e.type] < level:
                        continue
                    left = i > 0 and LEVELS[g[i - 1].type] >= level
                    right = i < len(g) - 1 and LEVELS[g[i + 1].type] >= level
                    if left and right:
                        e.beam.append("continue")
                    elif right:
                        e.beam.append("begin")
                    elif left:
                        e.beam.append("end")
                    elif level > 1:
                        e.beam.append("forward hook" if i == 0 else "backward hook")
                    else:
                        e.beam.append("begin" if i == 0 else "end")

    # ------------------------------------------------------------- XML

    def note_xml(self, e: Ev, staff: int, voice: int, part: Part) -> str:
        if not e.notes:
            head = ('<note><rest measure="yes"/>' if e.measure_rest else "<note><rest/>")
            body = f"<duration>{e.dur}</duration><voice>{voice}</voice>"
            if not e.measure_rest:
                body += f"<type>{e.type}</type>" + "<dot/>" * e.dots
            if e.tuplet:
                body += f"<time-modification><actual-notes>{e.tuplet[0]}</actual-notes><normal-notes>{e.tuplet[1]}</normal-notes></time-modification>"
            body += f"<staff>{staff}</staff>"
            if e.tuplet and e.tuplet[2]:
                body += f'<notations><tuplet type="{e.tuplet[2]}" number="1" bracket="yes"/></notations>'
            return "".join(e.before) + head + body + "</note>"
        out = list(e.before)
        for k, n in enumerate(e.notes):
            x = ["<note>"]
            if e.grace:
                x.append('<grace slash="yes"/>')
            if e.cue:
                x.append("<cue/>")
            if k:
                x.append("<chord/>")
            if e.unpitched:
                x.append(f"<unpitched><display-step>{n[0]}</display-step><display-octave>{n[1]}</display-octave></unpitched>")
            else:
                alter = f"<alter>{n[1]}</alter>" if n[1] else ""
                x.append(f"<pitch><step>{n[0]}</step>{alter}<octave>{n[2]}</octave></pitch>")
            if not e.grace:
                x.append(f"<duration>{e.dur}</duration>")
            if e.tie in ("stop", "both"):
                x.append('<tie type="stop"/>')
            if e.tie in ("start", "both"):
                x.append('<tie type="start"/>')
            if e.unpitched and n[3] and part.midi:
                x.append(f'<instrument id="{part.id}-{n[3]}"/>')
            x.append(f"<voice>{voice}</voice>")
            x.append(f'<type{" size=\"cue\"" if e.cue else ""}>{e.type}</type>' + "<dot/>" * e.dots)
            if not e.unpitched and n[1]:
                x.append(f"<accidental>{ {2: 'double-sharp', 1: 'sharp', -1: 'flat', -2: 'flat-flat'}[n[1]] }</accidental>")
            if e.tuplet:
                x.append(f"<time-modification><actual-notes>{e.tuplet[0]}</actual-notes><normal-notes>{e.tuplet[1]}</normal-notes></time-modification>")
            x.append(f"<stem>{'up' if voice % 2 else 'down'}</stem>" if e.unpitched else "")
            head = n[2] if e.unpitched and len(n) > 2 and n[2] else e.head
            if head and head != "normal":
                x.append(f'<notehead{" parentheses=\"yes\"" if e.paren else ""}>{head}</notehead>')
            elif e.paren:
                x.append('<notehead parentheses="yes">normal</notehead>')
            x.append(f"<staff>{staff}</staff>")
            if k == 0:
                x += [f'<beam number="{i + 1}">{b}</beam>' for i, b in enumerate(e.beam)]
            marks = []
            if e.tie in ("stop", "both"):
                marks.append('<tied type="stop"/>')
            if e.tie in ("start", "both"):
                marks.append('<tied type="start"/>')
            if k == 0:
                if e.tuplet and e.tuplet[2]:
                    marks.append(f'<tuplet type="{e.tuplet[2]}" number="1" bracket="yes"/>')
                marks += e.marks
            elif any("arpeggiate" in m for m in e.marks):
                marks.append("<arpeggiate/>")
            if marks:
                x.append(f"<notations>{''.join(marks)}</notations>")
            if e.lyric and k == 0:
                x.append(f'<lyric number="1"><syllabic>{e.syllabic}</syllabic><text>{escape(e.lyric)}</text></lyric>')
            x.append("</note>")
            out.append("".join(x))
        return "".join(out)

    def direction(self, inner: str, placement: str = "above", staff: int = 1, ident: str = "",
                  sound: str = "") -> str:
        named = f' id="{ident}"' if ident else ""
        return (f'<direction placement="{placement}"{named}><direction-type>{inner}</direction-type>'
                f"<staff>{staff}</staff>{sound}</direction>")

    def words(self, text: str, **how) -> str:
        style = ' font-style="italic"' if how.pop("italic", True) else ' font-weight="bold"'
        return self.direction(f"<words{style}>{escape(text)}</words>", **how)

    # ------------------------------------------------------------- the file

    def part_list(self) -> str:
        out = ["<part-list>"]
        for p in PARTS:
            out.append(f'<score-part id="{p.id}"><part-name>{escape(p.name)}</part-name>'
                       f"<part-abbreviation>{escape(p.short)}</part-abbreviation>")
            for name, number in p.midi.items():
                out.append(f'<score-instrument id="{p.id}-{name}"><instrument-name>{name}</instrument-name></score-instrument>')
            for name, number in p.midi.items():
                out.append(f'<midi-instrument id="{p.id}-{name}"><midi-channel>10</midi-channel>'
                           f"<midi-unpitched>{number}</midi-unpitched></midi-instrument>")
            out.append("</score-part>")
        out.append("</part-list>")
        return "".join(out)

    def credits(self) -> str:
        made = [("title", TITLE, 1600, "center", "top", 1100), ("subtitle", "for the measuring run, every feature", 1500, "center", "top", 1000),
                ("composer", "Made up by Sheeets", 1440, "right", "top", 1900), ("arranger", "dealt out by a seeded random source", 1400, "right", "top", 1900),
                ("rights", "Made up for measuring; free to copy", 100, "center", "bottom", 1100)]
        out = []
        for kind, text, y, halign, valign, x in made:
            out.append(f'<credit page="1"><credit-type>{kind}</credit-type><credit-words default-x="{x}" default-y="{y}" '
                       f'justify="{halign}" halign="{halign}" valign="{valign}">{escape(text)}</credit-words></credit>')
        return "".join(out)

    def attributes(self, part: Part, bar: dict, before: dict | None) -> str:
        x = []
        if before is None:
            x.append(f"<divisions>{DIV}</divisions>")
        # The percussion states no key wherever the others' changes, as a
        # printed part does.  Verovio 5 still draws the new key on every staff
        # (2 sharps on all 13 staves, however the percussion's key is written:
        # fifths 0, mode none, print-object no, or no key at all).
        key = 0 if part.kind in ("line", "kit", "set") else bar["key"]
        if before is None or before["key"] != bar["key"]:
            x.append(f"<key><fifths>{key}</fifths></key>")
        if before is None or (before["beats"], before["beat_type"]) != (bar["beats"], bar["beat_type"]) or before["pickup"]:
            x.append(f"<time><beats>{bar['beats']}</beats><beat-type>{bar['beat_type']}</beat-type></time>")
        staves = len(part.clefs)
        if before is None:
            if staves > 1:
                x.append(f"<staves>{staves}</staves>")
            for i, (sign, line) in enumerate(part.clefs, 1):
                number = f' number="{i}"' if staves > 1 else ""
                x.append(f"<clef{number}><sign>{sign}</sign>{f'<line>{line}</line>' if line else ''}</clef>")
            if part.lines != 5:
                x.append(f"<staff-details><staff-lines>{part.lines}</staff-lines></staff-details>")
        else:
            # Clef changes: the lower staff of a grand part up to treble in "fast" sections, timpani to tenor.
            for i, (sign, line) in enumerate(part.clefs, 1):
                want = self.clef_at(part, bar, i)
                had = self.clef_at(part, before, i)
                if want != had:
                    number = f' number="{i}"' if staves > 1 else ""
                    x.append(f"<clef{number}><sign>{want[0]}</sign><line>{want[1]}</line></clef>")
        if bar.get("tacet") and not bar.get("_part_rest"):
            x.append(f"<measure-style><multiple-rest>{bar['tacet']}</multiple-rest></measure-style>")
        return f"<attributes>{''.join(x)}</attributes>" if x else ""

    @staticmethod
    def clef_at(part: Part, bar: dict, staff: int) -> tuple[str, int]:
        sign, line = part.clefs[staff - 1]
        if part.kind == "grand" and staff == 2 and bar["kind"] == "fast":
            return ("G", 2)
        if part.kind == "timpani" and bar["kind"] == "signs":
            return ("C", 4)
        return (sign, line)

    def measure(self, part: Part, p: int, bar: dict, before: dict | None, simile: dict) -> str:
        span = bar["beats"] * WHOLE // bar["beat_type"]
        if bar["pickup"]:
            span = DIV
        number = "0" if bar["pickup"] else str(bar["index"])
        implicit = ' implicit="yes"' if bar["pickup"] else ""
        x = [f'<measure number="{number}"{implicit}>']
        if bar["new_system"] or bar["movement"]:
            x.append('<print new-page="yes"/>' if bar["movement"] else '<print new-system="yes"/>')
        left_bar = []
        if bar["repeat_start"]:
            left_bar.append('<bar-style>heavy-light</bar-style><repeat direction="forward"/>')
        if bar["ending1"] or bar["ending2"]:
            left_bar.append(f'<ending number="{1 if bar["ending1"] else 2}" type="start"/>')
        if left_bar:
            x.append(f'<barline location="left">{"".join(left_bar)}</barline>')
        x.append(self.attributes(part, bar, before))
        staves = len(part.clefs)
        beat = WHOLE // bar["beat_type"] * (3 if bar["beat_type"] == 8 and bar["beats"] % 3 == 0 else 1)
        if bar["beat_type"] == 2:
            beat = DIV

        # Measure-repeat signs on the kit and the bongos.
        style = ""
        if part.kind in ("kit", "set"):
            if bar["simile"] and bar["in"] == 2:
                style = '<measure-repeat type="start">1</measure-repeat>'
            elif bar["in"] == 5 and bar["kind"] == "groove":
                style = '<measure-repeat type="stop"/>'
            elif bar["simile_two"] and bar["in"] == 6 and part.kind == "kit":
                style = '<measure-repeat type="start">2</measure-repeat>'
            elif before is not None and before.get("simile_two") and before["in"] == 7 and part.kind == "kit":
                style = '<measure-repeat type="stop"/>'
            if style:
                x.append(f"<attributes><measure-style>{style}</measure-style></attributes>")
        voices: list[tuple[int, int, list[Ev]]] = []
        resting = bar.get("resting") or (part.kind == "timpani" and bar["kind"] == "rests" and bar["section"] % 3 == 0)
        repeated = part.kind in ("kit", "set") and (bar["simile"] or (bar["simile_two"] and part.kind == "kit"))
        if resting or repeated:
            for s in range(1, staves + 1):
                voices.append((s, 1 if s == 1 else 5, [Ev(span, "whole", measure_rest=True)]))
            if part.kind == "timpani" and not bar.get("resting") and bar["in"] == 0:
                x.append(f"<attributes><measure-style><multiple-rest>{SECTION}</multiple-rest></measure-style></attributes>")
        elif part.kind in ("pitched", "timpani"):
            voices.append((1, 1, self.line_of(part, bar, 1, span)))
        elif part.kind == "grand":
            voices.append((1, 1, self.line_of(part, bar, 1, span)))
            voices.append((2, 5, self.line_of(part, bar, 2, span)))
        elif part.kind == "line":
            voices.append((1, 1, self.drum_line(part, bar, span)))
        elif part.kind == "kit":
            hands, feet = self.kit_voices(part, bar, span)
            voices += [(1, 1, hands), (1, 2, feet)]
        else:
            voices.append((1, 1, self.set_line(part, bar, span)))
        held = self.tied.pop(part.id, None)
        if held and not (resting or repeated) and part.kind in ("pitched", "grand"):
            head = next((e for e in voices[0][2] if not e.grace), None)
            if head is not None and head.notes and not head.tuplet:
                head.notes, head.tie = held, "stop"
        if not (resting or repeated):
            self.decorate(part, p, bar, voices, span)
        for i, (staff, voice, events) in enumerate(voices):
            if i:
                x.append(f"<backup><duration>{span}</duration></backup>")
            self.beam(events, beat)
            for e in events:
                x.append(self.note_xml(e, staff, voice, part))
        right = []
        if bar["ending1"]:
            right.append(f'<bar-style>light-heavy</bar-style><ending number="1" type="stop"/>'
                         f'<repeat direction="backward" times="{bar["times"]}"/>')
        elif bar["ending2"]:
            right.append('<ending number="2" type="discontinue"/>')
        elif bar.get("final") or bar["index"] == bar.get("_mid", -2):
            right.append("<bar-style>light-heavy</bar-style>")
        elif bar["barline"]:
            right.append(f"<bar-style>{bar['barline']}</bar-style>")
        if right:
            x.append(f'<barline location="right">{"".join(right)}</barline>')
        x.append("</measure>")
        return "".join(x)

    def decorate(self, part: Part, p: int, bar: dict, voices, span: int) -> None:
        """What stands over the staff: dynamics, hairpins, words, tempo,
        letters, the form's signs; and lyrics, chord symbols, cues."""
        rng = self.rng
        first = next((e for e in voices[0][2] if not e.grace), voices[0][2][0])
        notes = [e for e in voices[0][2] if e.notes and not e.grace]
        below = "below"
        if p == 0:                                   # the top part carries what the score says once
            if bar["in"] == 0:
                # (a letter at each section but the pickup's; a tempo at every one)
                if not bar["pickup"]:
                    self.letter += 1
                    letter = chr(64 + (self.letter - 1) % 26 + 1) + ("" if self.letter <= 26 else str((self.letter - 1) // 26))
                    first.before.append(self.direction(f'<rehearsal enclosure="rectangle">{letter}</rehearsal>'))
                name, bpm = bar["tempo"]
                if bar["section"] % 4 == 3:
                    # a metric modulation: dotted half = quarter
                    first.before.append(self.direction(
                        "<metronome><beat-unit>half</beat-unit><beat-unit-dot/><beat-unit>quarter</beat-unit></metronome>",
                        ident=self.ident("text-tempo")))
                elif bar["section"] % 2:
                    first.before.append(self.direction(
                        f"<metronome><beat-unit>quarter</beat-unit><per-minute>{bpm}</per-minute></metronome>",
                        ident=self.ident("text-tempo"), sound=f'<sound tempo="{bpm}"/>'))
                else:
                    first.before.append(self.direction(f'<words font-weight="bold">{name}</words>',
                                                       ident=self.ident("text-tempo"), sound=f'<sound tempo="{bpm}"/>'))
            if bar.get("segno"):
                first.before.append(self.direction("<segno/>", sound='<sound segno="segno"/>'))
            if bar.get("to_coda"):
                first.before.append(self.direction('<words font-weight="bold">To Coda</words>', sound='<sound tocoda="coda"/>'))
            if bar.get("ds"):
                first.before.append(self.direction('<words font-weight="bold">D.S. al Coda</words>', sound='<sound dalsegno="segno"/>'))
            if bar.get("coda"):
                first.before.append(self.direction("<coda/>", sound='<sound coda="coda"/>'))
            if bar["movement"]:
                first.before.append(self.words("II. Second movement", italic=False, ident="movement-title-2"))
        # Dynamics and hairpins, every part, most bars.
        if notes and bar["in"] % 2 == 0:
            dyn = DYNAMICS[(bar["index"] + p) % len(DYNAMICS)]
            notes[0].before.append(self.direction(f"<dynamics><{dyn}/></dynamics>", placement=below, staff=voices[0][0]))
            if len(notes) > 2 and rng.random() < 0.7:
                # a short hairpin begun at its dynamic, ended a few notes on
                wedge = "crescendo" if rng.random() < 0.5 else "diminuendo"
                notes[0].before.append(self.direction(f'<wedge type="{wedge}" number="1"/>', placement=below, staff=voices[0][0]))
                end = notes[min(len(notes) - 1, 2 + rng.randrange(3))]
                end.before.append(self.direction('<wedge type="stop" number="1"/>', placement=below, staff=voices[0][0]))
        elif notes and bar["in"] % 4 == 1 and len(notes) > 1:
            # a long hairpin over the whole bar
            notes[0].before.append(self.direction('<wedge type="diminuendo" number="2"/>', placement=below, staff=voices[0][0]))
            notes[-1].before.append(self.direction('<wedge type="stop" number="2"/>', placement=below, staff=voices[0][0]))
        if notes and bar["in"] == 3:
            ways = WAYS["kit" if part.kind == "kit" else "drum" if part.kind in ("line", "set") else "pitched"]
            notes[0].before.append(self.words(ways[(bar["section"] + p) % len(ways)]))
        if notes and bar["in"] == 5 and p % 3 == 0:
            notes[0].before.append(self.words(WORDS[(bar["section"] + p) % len(WORDS)], ident=self.ident("text-expression")))
        if notes and rng.random() < 0.05:
            notes[0].marks.append("<dynamics><sfz/></dynamics>")
        # Instrument changes on the one-line percussion part.
        if part.id == "P8" and bar["in"] == 0 and notes:
            name = ["Triangle", "Tambourine", "Suspended cymbal", "Wood block", "Claves"][bar["section"] % 5]
            notes[0].before.append(self.words(name if bar["section"] % 5 else "To Triangle", italic=False,
                                              ident=self.ident("text-instrument")))
        # An octave line on the xylophone; a pedal line, lyrics and chord symbols on the piano.
        if part.id == "P3" and bar["kind"] == "runs" and bar["in"] in (1, 2) and notes:
            if bar["in"] == 1:
                notes[0].before.append(self.direction('<octave-shift type="down" size="8" number="1"/>'))
            else:
                notes[-1].before.append(self.direction('<octave-shift type="stop" size="8" number="1"/>'))
        if part.id in ("P11", "P1") and notes and bar["in"] in (0, 4):
            notes[0].before.append(self.direction('<pedal type="start" line="yes"/>', placement="below",
                                                  staff=len(part.clefs)))
            notes[-1].before.append(self.direction('<pedal type="stop" line="yes"/>', placement="below",
                                                   staff=len(part.clefs)))
        if part.id == "P11" and notes:
            roots = ["C", "F", "G", "A", "D", "E", "B"]
            for k, e in enumerate(notes[:4:2]):
                root = roots[(bar["index"] + k) % 7]
                kinds = [("major", ""), ("minor-seventh", "m7"), ("dominant", "7"), ("half-diminished", "m7b5")]
                kind, text = kinds[(bar["index"] + k) % 4]
                e.before.append(f'<harmony><root><root-step>{root}</root-step></root><kind text="{text}">{kind}</kind></harmony>')
            if bar["kind"] in ("long", "chords"):
                syllables = [("la", "single"), ("mea", "begin"), ("sur", "middle"), ("ing", "end"), ("run", "single")]
                for k, e in enumerate(notes):
                    e.lyric, e.syllabic = syllables[k % len(syllables)]
        if part.id == "P2" and bar["kind"] == "groove":
            for e in notes:
                e.cue = True
        if part.id == "P5" and bar["kind"] == "long" and len(notes) > 1:
            notes[0].marks.append('<glissando type="start" line-type="wavy" number="1"/>')
            notes[1].marks.append('<glissando type="stop" line-type="wavy" number="1"/>')
        if part.id == "P4" and bar["kind"] == "runs" and len(notes) > 1:
            notes[-2].marks.append('<slide type="start" line-type="solid" number="1"/>')
            notes[-1].marks.append('<slide type="stop" line-type="solid" number="1"/>')
        if part.id == "P1" and bar["kind"] == "chords" and notes:
            notes[-1].marks.append('<tied type="let-ring"/>')
        # Ties across the barline on pitched parts: the last note of a "long" bar held into the next.
        after = self.planned[bar["index"] + 1] if bar["index"] + 1 < len(self.planned) else None
        if (part.kind in ("pitched", "grand") and bar["kind"] == "long" and bar["in"] < SECTION - 2
                and after is not None and not after.get("resting")):
            tail = voices[0][2][-1]
            if tail.notes and not tail.cue:
                tail.tie = "both" if tail.tie == "stop" else "start"
                self.tied[part.id] = list(tail.notes)
        if p == 0 and bar.get("fine"):
            first.before.append(self.direction('<words font-weight="bold">Fine</words>', sound='<sound fine="yes"/>'))

    def musicxml(self) -> bytes:
        self.tied: dict[str, list] = {}
        bars = self.plan()
        mid = next((b["index"] for b in bars if b["movement"]), -1)
        for b in bars:
            b["_mid"] = mid - 1
        parts = []
        for p, part in enumerate(PARTS):
            measures = []
            before = None
            for bar in bars:
                measures.append(self.measure(part, p, bar, before, {}))
                before = bar
            parts.append(f'<part id="{part.id}">{"".join(measures)}</part>')
            self.tied.clear()
        body = (f'<?xml version="1.0" encoding="UTF-8"?>'
                f'<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
                f'"http://www.musicxml.org/dtds/partwise.dtd">'
                f'<score-partwise version="4.0"><work><work-title>{TITLE}</work-title></work>'
                f'<identification><creator type="composer">Made up by Sheeets</creator>'
                f'<rights>Made up for measuring; free to copy</rights></identification>'
                f"{self.credits()}{self.part_list()}{''.join(parts)}</score-partwise>")
        return body.encode("utf-8")


BARS = 73


def musicxml(bars: int = BARS) -> bytes:
    """The stress piece as MusicXML: the same bytes every time."""
    return Maker(bars).musicxml()


_INNER = re.compile(r'<svg class="definition-scale"([^>]*?) viewBox="0 0 ([\d.]+) ([\d.]+)">')


def flat(svg: str, width: int) -> str:
    """A Verovio page as MuPDF draws it right.  Four things it does not do as
    a browser does, each seen on the stress piece's original:

    - a nested `<svg>` is not scaled by its viewBox: every page was ten
      times too large, one letter of the first part's name on each;
    - `currentColor` and the page's `<style>` (which strokes every path and
      hides the placeholders) are not read: stems and barlines went
      undrawn, and Verovio's hidden placeholders (an ellipse where a system
      or a page break is) were drawn as dots above the first staff;
    - a `<text>` stroked, or holding white space between its spans at
      font-size 0, is drawn twice: every word had a faint copy beside it.
      An empty `<text/>` (a bar number not printed) is passed over, or the
      next real text is joined to it and keeps its copy ("Allegro").
    """
    found = _INNER.search(svg)
    if found is None:
        return svg
    scale = width / float(found.group(2))
    svg = svg[:found.start()] + f'<g transform="scale({scale:g})" stroke="black"{found.group(1)}>' + svg[found.end():]
    last = svg.rfind("</svg>")
    inner = svg.rfind("</svg>", 0, last)
    svg = svg[:inner] + "</g>" + svg[inner + len("</svg>"):]
    svg = _PLACEHOLDER.sub("", svg)
    svg = _TEXT.sub(lambda m: _GAP.sub("><", m.group(0)).replace(' font-size="0px"', "").replace("<text ", '<text stroke="none" ', 1)
                    .replace("<text>", '<text stroke="none">', 1), svg)
    return svg.replace("currentColor", "black")


_PLACEHOLDER = re.compile(r'<g [^>]*class="[^"]*\bplaceholder\b[^"]*"[^>]*>.*?</g>', re.S)
_TEXT = re.compile(r"<text\b(?:[^>/]|/(?!>))*>.*?</text>", re.S)
_GAP = re.compile(r">\s+<")


def original(music: bytes, width: int = 2100, height: int = 2970) -> bytes:
    """The piece's own pages, drawn as the server draws them, as a PDF: an
    original whose pages match the piece."""
    import pymupdf

    from .server import render

    pages = render.draw_pages(music.decode("utf-8"), width, height)
    out = pymupdf.open()
    for svg in pages:
        one = pymupdf.open(stream=flat(svg, width).encode("utf-8"), filetype="svg")
        out.insert_pdf(pymupdf.open("pdf", one.convert_to_pdf()))
    return out.tobytes(garbage=3, deflate=True)