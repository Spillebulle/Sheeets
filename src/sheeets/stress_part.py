"""A made-up part for one percussionist, for the measuring run.

The owner (2026-12-07), on the score in `stress.py`: "it doesn't have
representative pages of a single part that is intense.  At least one of the
pages should be one persons part, with a bunch if instrument changes, dense
notes, a lot of bars on a single page etc."  So this is the piece the
measuring run times first; the score is the second.

One staff, the player's, and what is on it changes all the time:

- **Instruments** (13, round and round): snare drum, xylophone, tambourine,
  glockenspiel, timpani, four toms, vibraphone, triangle, suspended cymbal,
  marimba, bass drum, wood block, crotales.  Each is asked for over the rest
  before it ("To Xyl.", `instruments.asks_for`) and named in bold where it
  begins, as a text the app knows is an instrument (`text-instrument-N`), so
  that playback follows (`sounding._asked`).  Pitched and unpitched take
  turns.
- **Staff**: five lines with the percussion clef for drums, the treble or
  bass clef for the pitched ones, and one line for the tambourine and the
  triangle (`<staff-lines>1` and back to 5 inside the part,
  `render.five_for_one`).  No key: accidentals are written.
- **Notes**: dense 16ths and 32nds, tuplets of 3, 5, 6 and 7, rolls
  (`<tremolo>` of 3 strokes, tied on; unmeasured on the cymbal), flams and
  drags, sticking (`<fingering>` R/L), accents and marcato, double stops on
  the mallets, glissandos on the timpani.
- **Over it**: a dynamic on most bars and a hairpin on half, a letter at each
  instrument and in the middle of the long passages, tempo changes (words and
  metronome marks with `<sound tempo>`), the way to play (mallets, sticks,
  brushes, l.v.).
- **Form**: multi-bar rests of 4 to 40 bars between the passages
  (`<multiple-rest>`), repeats with first and second endings, one-bar and
  two-bar repeat signs (`<measure-repeat>`), a double bar before each letter.
- **Layout**: a system break asked for every 6 to 8 bars as drawn (a
  multi-bar rest is one), as a dense part prints them.  Verovio keeps fewer
  at the default print: 1,313 bars, 693 drawn, on 15 pages of 9 or 10 lines,
  4.9 bars a line, about 3,800 SVG elements a page (`NOTES.md`, "The
  measuring run, overhauled").

It is made by rules from one seeded random source, so it is the same every
time and nobody's music.  `musicxml()` makes the file and `stress.original`
draws its pages for the original.
"""

from __future__ import annotations

from dataclasses import dataclass

from .stress import DIV, DYNAMICS, TYPES, WHOLE, Ev, Maker, Part, _n, length, rests_for

TITLE = "Stress part"
PLAYER = "Percussion 1"


@dataclass(frozen=True)
class Held:
    """What the player has in their hands for a passage."""
    name: str                                # printed where it begins
    short: str                               # printed over the rest before it: "To Xyl."
    staff: str                               # five, one, treble, bass
    places: tuple = ()                       # unpitched: (step, octave, head) on the staff
    low: int = 0                             # pitched: the written range, as step numbers
    high: int = 0
    ways: tuple = ()

    @property
    def pitched(self) -> bool:
        return self.staff in ("treble", "bass")


HELD = [
    Held("Snare drum", "S. D.", "five", (("C", 5, "normal"),), ways=("snares on", "with sticks", "brushes", "snares off")),
    Held("Xylophone", "Xyl.", "treble", low=_n("F", 4), high=_n("C", 7), ways=("hard mallets",)),
    Held("Tambourine", "Tamb.", "one", (("E", 4, "normal"),), ways=("shake", "on the skin")),
    Held("Glockenspiel", "Glock.", "treble", low=_n("G", 4), high=_n("C", 7), ways=("brass mallets", "hard mallets")),
    Held("Timpani", "Timp.", "bass", low=_n("D", 2), high=_n("A", 3), ways=("soft mallets", "medium mallets")),
    Held("4 Toms", "Toms", "five", (("E", 5, "normal"), ("C", 5, "normal"), ("A", 4, "normal"), ("F", 4, "normal")),
         ways=("with sticks", "soft mallets")),
    Held("Vibraphone", "Vib.", "treble", low=_n("F", 4), high=_n("F", 6), ways=("motor", "soft mallets", "no motor")),
    Held("Triangle", "Tri.", "one", (("E", 4, "normal"),), ways=("l.v.",)),
    Held("Suspended cymbal", "Sus. Cym.", "five", (("A", 5, "x"),), ways=("soft mallets", "l.v.", "with sticks")),
    Held("Marimba", "Mar.", "treble", low=_n("C", 4), high=_n("C", 7), ways=("medium mallets", "soft mallets")),
    Held("Bass drum", "B. D.", "five", (("F", 4, "normal"),), ways=("soft mallets", "l.v.")),
    Held("Wood block", "W. Bl.", "five", (("C", 5, "normal"), ("A", 4, "normal")), ways=("hard mallets",)),
    Held("Crotales", "Crot.", "treble", low=_n("C", 5), high=_n("C", 7), ways=("brass mallets",)),
]
CLEFS = {"five": ("percussion", 0), "one": ("percussion", 0), "treble": ("G", 2), "bass": ("F", 4)}
# Short bars mostly, as the parts with many bars to a line are: 4/4 of 16ths
# fills a third of a line, and the 12/8 and 5/4 of the first try left lines
# of one bar.
METRES = [(4, 4), (3, 4), (2, 4), (6, 8), (5, 8), (2, 4), (7, 8), (3, 8), (3, 4), (2, 2), (2, 4), (9, 8)]
LONG = [12, 16, 10, 20, 14, 8, 18, 24, 11, 15]       # bars of music in each passage, round and round
RESTS = [4, 12, 7, 23, 40, 9, 16, 5, 31, 6, 18, 11, 27, 8]   # the multi-bar rest before each
EACH = [7, 6, 8, 7]                                   # bars to a system, as drawn
TEMPOS = [("Allegro", 132), ("Moderato", 108), ("Presto", 176), ("Andante", 80), ("Vivace", 152),
          ("Allegretto", 116), ("Lento", 56), ("Più mosso", 144)]
# What a bar holds, round and round.  A third of them dense (16ths, 32nds,
# tuplets: a 4/4 bar of those is a third of a line by itself), the rest the
# eighths and quarters that let a page hold many bars, as a real part does.
UNPITCHED = ["sixteenths", "eighths", "quarters", "tuplets", "eighths", "rolls", "drags", "quarters", "ruffs", "eighths"]
PITCHED = ["runs", "eighths", "quarters", "tuplets", "doubles", "rolled", "eighths", "graces", "quarters", "scales"]
DRUMS = ["rolls", "eighths", "gliss", "tuplets", "quarters", "runs", "eighths", "rolls"]
PASSAGES = 44


class Player(Maker):
    """The part, bar by bar: a plan first, then the music of each bar."""

    def __init__(self, passages: int = PASSAGES, seed: int = 20261207) -> None:
        super().__init__(0, seed)
        self.passages = passages
        self.part = Part("P1", PLAYER, "Perc. 1", "player", [("percussion", 0)])

    # ------------------------------------------------------------- plan

    def plan(self) -> list[dict]:
        bars: list[dict] = []
        drawn = 0                                    # bars as drawn, since the last system break
        each = 0

        def add(**bar) -> dict:
            nonlocal drawn, each
            bar.setdefault("hidden", False)
            if not bar["hidden"]:
                if drawn >= EACH[each % len(EACH)]:
                    bar["new_system"] = True
                    drawn = 0
                    each += 1
                drawn += 1
            bars.append({"index": len(bars), "new_system": False, **bar})
            return bars[-1]

        for p in range(self.passages):
            held = HELD[p % len(HELD)]
            beats, beat_type = METRES[p % len(METRES)]
            frame = {"passage": p, "held": held, "beats": beats, "beat_type": beat_type}
            if p:
                rest = RESTS[p % len(RESTS)]
                for k in range(rest):
                    add(**frame, kind="rest", rest=rest if k == 0 else 0, hidden=k > 0, to=held.short if k == 0 else "")
            long = LONG[p % len(LONG)]
            cells = PITCHED if held.pitched and held.staff != "bass" else DRUMS if held.staff == "bass" else UNPITCHED
            for k in range(long):
                bar = add(**frame, kind="music", k=k, cell=cells[(p + k) % len(cells)])
                bar["begins"] = k == 0
                bar["letter"] = k == 0 or (long >= 16 and k == 8)
                bar["tempo"] = TEMPOS[(p // 2) % len(TEMPOS)] if k == 0 and p % 2 == 0 else None
                # repeats with first and second endings
                if p % 3 == 1 and long >= 10:
                    bar["repeat_start"], bar["ending1"], bar["ending2"] = k == 2, k == 4, k == 5
                bar["times"] = 3 if p % 6 == 4 else 2
                # repeat signs, on the drums: a groove, then the bar again three times; two bars, again
                if not held.pitched and long >= 12:
                    if k == 6:
                        bar["cell"] = "groove"
                    bar["simile"] = 7 <= k <= 9
                    bar["style"] = "start1" if k == 7 else "stop" if k == 10 else ""
                    if long >= 16:
                        if k in (long - 5, long - 4):
                            bar["cell"] = "groove"
                        if k in (long - 3, long - 2):
                            bar["simile"] = True
                        if k == long - 3:
                            bar["style"] = "start2"
                        if k == long - 1:
                            bar["style"] = "stop"
                if bar.get("simile"):
                    bar["cell"] = "repeat"
        bars[-1]["final"] = True
        for bar, after in zip(bars, bars[1:]):
            bar["double"] = after.get("letter", False)
        return bars

    # ------------------------------------------------------------- music

    def hit(self, held: Held, t: str, dots: int = 0, dur: int | None = None, place: int | None = None) -> Ev:
        step, octave, head = held.places[place if place is not None else self.rng.randrange(len(held.places))]
        return Ev(dur or length(t, dots), t, dots, [(step, octave, head, "")], unpitched=True)

    def struck(self, held: Held, bar: dict, span: int) -> list[Ev]:
        """A bar of a drum, a cymbal, a block or a one-line instrument."""
        rng, cell = self.rng, bar["cell"]
        out: list[Ev] = []
        left = span
        eighth = TYPES["eighth"]

        def stick(e: Ev) -> Ev:
            e.marks.append(f'<technical><fingering placement="above">{"RL"[self.counter("stick") % 2]}</fingering></technical>')
            return e

        def accent(e: Ev, often: float = 0.3) -> Ev:
            if rng.random() < often:
                e.marks.append(f"<articulations><{'strong-accent' if rng.random() < 0.2 else 'accent'}/></articulations>")
            return e

        if cell == "groove":
            while left >= eighth:
                if left >= DIV:
                    out += [accent(self.hit(held, "eighth", place=0), 1.0), self.hit(held, "16th", place=-1),
                            self.hit(held, "16th", place=-1)]
                    left -= DIV
                else:
                    out.append(self.hit(held, "eighth", place=0))
                    left -= eighth
        elif cell == "rolls":
            unmeasured = held.short == "Sus. Cym."
            while left >= eighth:
                t, dots = next(((t, d) for t, d in (("half", 0), ("quarter", 1), ("quarter", 0), ("eighth", 0))
                                if length(t, d) <= left), ("eighth", 0))
                e = self.hit(held, t, dots, place=0)
                kind = "unmeasured" if unmeasured else "single"
                e.marks.append(f'<ornaments><tremolo type="{kind}">{3 if kind == "single" else 0}</tremolo></ornaments>')
                out.append(e)
                left -= e.dur
            if out and out[-1].type != "eighth" and left == 0 and len(out) > 1:
                pass
            for a, b in zip(out, out[1:]):              # tied on, the last let go with an accent
                a.tie = "start" if not a.tie else "both"
                b.tie = "stop"
            if out:
                accent(out[-1], 1.0)
        elif cell == "tuplets":
            groups = [(3, 2, "eighth"), (5, 4, "16th"), (6, 4, "16th"), (7, 4, "16th")]
            while left >= eighth:
                if left >= DIV:
                    actual, normal, t = groups[self.counter("tuplet") % len(groups)]
                    whole = DIV
                else:
                    actual, normal, t = 3, 2, "16th"
                    whole = eighth
                for i in range(actual):
                    e = stick(self.hit(held, t, dur=whole // actual))
                    e.tuplet = (actual, normal, "start" if i == 0 else "stop" if i == actual - 1 else "", 1)
                    out.append(accent(e, 0.5 if i == 0 else 0.05))
                left -= whole
        elif cell in ("eighths", "quarters"):
            while left >= eighth:
                t = "quarter" if cell == "quarters" and left >= DIV and rng.random() < 0.7 else "eighth"
                if rng.random() < 0.25:
                    out.append(Ev(TYPES[t], t))                       # a rest
                else:
                    e = stick(self.hit(held, t))
                    if rng.random() < 0.12:
                        grace = self.hit(held, "eighth", place=0)
                        grace.grace, grace.dur = True, 0
                        out.append(grace)
                    out.append(accent(e))
                left -= TYPES[t]
        else:
            while left >= eighth:
                if cell == "ruffs":
                    shape = rng.choice((("32nd", "32nd", "16th"), ("16th", "32nd", "32nd"), ("32nd",) * 4))
                elif cell == "drags":
                    shape = ("eighth",)
                else:
                    shape = rng.choice((("16th", "16th"), ("16th", "16th"), ("eighth",), ("16th", "32nd", "32nd")))
                for i, t in enumerate(shape):
                    e = stick(self.hit(held, t))
                    if i == 0 and (cell == "drags" or rng.random() < 0.15):
                        for _ in range(2 if cell == "drags" else 1):     # a drag, or a flam
                            grace = self.hit(held, "16th" if cell == "drags" else "eighth", place=0)
                            grace.grace, grace.dur = True, 0
                            out.append(grace)
                    out.append(accent(e, 0.35 if i == 0 else 0.08))
                left -= eighth
        out += rests_for(left)
        return out

    def played(self, held: Held, bar: dict, span: int) -> list[Ev]:
        """A bar of a pitched instrument, mallets or timpani."""
        rng, cell = self.rng, bar["cell"]
        part = Part("x", held.name, held.short, "pitched", [], held.low, held.high)
        walk = [(held.low + held.high) // 2]
        out: list[Ev] = []
        left = span
        eighth = TYPES["eighth"]

        def nxt() -> int:
            step = rng.choice((-2, -1, 1, 2, 3, -3)) if held.staff != "bass" else rng.choice((-3, -1, 1, 3))
            walk.append(max(held.low, min(held.high, walk[-1] + step)))
            return walk[-1]

        def note(t: str, dots: int = 0, chord: int = 1, dur: int | None = None) -> Ev:
            top = nxt()
            e = Ev(dur or length(t, dots), t, dots, [self.pitch(part, top - 2 * i, 0) for i in range(chord)])
            if rng.random() < 0.15:
                e.marks.append(f"<articulations><{rng.choice(('accent', 'staccato', 'tenuto', 'strong-accent'))}/></articulations>")
            return e

        if cell in ("rolled", "rolls", "gliss"):
            while left >= eighth:
                t, dots = next(((t, d) for t, d in (("half", 1), ("half", 0), ("quarter", 1), ("quarter", 0), ("eighth", 0))
                                if length(t, d) <= left))
                e = note(t, dots, chord=2 if cell == "rolled" and rng.random() < 0.4 else 1)
                if cell != "gliss" or rng.random() < 0.5:
                    e.marks.append('<ornaments><tremolo type="single">3</tremolo></ornaments>')
                out.append(e)
                left -= e.dur
            if cell == "gliss" and len(out) > 1:
                out[0].marks.append('<glissando type="start" line-type="wavy" number="1"/>')
                out[1].marks.append('<glissando type="stop" line-type="wavy" number="1"/>')
            elif cell == "rolls" and len(out) > 1 and out[0].notes == out[1].notes:
                out[0].tie, out[1].tie = "start", "stop"
        elif cell == "tuplets":
            groups = [(3, 2, "eighth"), (5, 4, "16th"), (6, 4, "16th"), (7, 4, "16th")]
            while left >= eighth:
                if left >= DIV:
                    actual, normal, t = groups[self.counter("tuplet") % len(groups)]
                    whole = DIV
                else:
                    actual, normal, t, whole = 3, 2, "16th", eighth
                for i in range(actual):
                    e = note(t, dur=whole // actual)
                    e.tuplet = (actual, normal, "start" if i == 0 else "stop" if i == actual - 1 else "", 1)
                    out.append(e)
                left -= whole
        elif cell in ("eighths", "quarters"):
            while left >= eighth:
                t, dots = "eighth", 0
                if cell == "quarters" and left >= DIV:
                    t, dots = rng.choice((("quarter", 0), ("quarter", 0), ("half", 0), ("quarter", 1)))
                    if length(t, dots) > left:
                        t, dots = "quarter", 0
                out.append(Ev(length(t, dots), t, dots) if rng.random() < 0.2 else note(t, dots))
                left -= length(t, dots)
        else:
            if cell == "graces":
                grace = note("eighth")
                grace.grace, grace.dur = True, 0
                out.append(grace)
            while left >= eighth:
                if cell == "scales":
                    shape = ("32nd",) * 4
                elif cell == "doubles":
                    shape = ("eighth",) if rng.random() < 0.6 else ("16th", "16th")
                else:
                    shape = rng.choice((("16th", "16th"), ("16th", "16th"), ("eighth",)))
                for t in shape:
                    out.append(note(t, chord=2 if cell == "doubles" else 1))
                left -= eighth
        out += rests_for(left)
        return out

    # ------------------------------------------------------------- XML

    def attributes(self, bar: dict, before: dict | None) -> str:
        held, x = bar["held"], []
        if before is None:
            x += [f"<divisions>{DIV}</divisions>", "<key><fifths>0</fifths></key>"]
        if before is None or (before["beats"], before["beat_type"]) != (bar["beats"], bar["beat_type"]):
            x.append(f"<time><beats>{bar['beats']}</beats><beat-type>{bar['beat_type']}</beat-type></time>")
        if bar["kind"] == "music" and bar.get("begins") or before is None:
            had = None if before is None else before["held"] if before["kind"] == "music" else self.holding
            sign, line = CLEFS[held.staff]
            if had is None or CLEFS[had.staff] != CLEFS[held.staff] or (had.staff == "one") != (held.staff == "one"):
                x.append(f"<clef><sign>{sign}</sign>{f'<line>{line}</line>' if line else ''}</clef>")
            if (had is None and held.staff == "one") or (had is not None and (had.staff == "one") != (held.staff == "one")):
                x.append(f"<staff-details><staff-lines>{1 if held.staff == 'one' else 5}</staff-lines></staff-details>")
            self.holding = held
        if bar.get("rest"):
            x.append(f"<measure-style><multiple-rest>{bar['rest']}</multiple-rest></measure-style>")
        return f"<attributes>{''.join(x)}</attributes>" if x else ""

    def bar_xml(self, bar: dict, before: dict | None) -> str:
        held, rng = bar["held"], self.rng
        span = bar["beats"] * WHOLE // bar["beat_type"]
        x = [f'<measure number="{bar["index"] + 1}">']
        if bar["new_system"]:
            x.append('<print new-system="yes"/>')
        left = []
        if bar.get("repeat_start"):
            left.append('<bar-style>heavy-light</bar-style><repeat direction="forward"/>')
        if bar.get("ending1") or bar.get("ending2"):
            left.append(f'<ending number="{1 if bar.get("ending1") else 2}" type="start"/>')
        if left:
            x.append(f'<barline location="left">{"".join(left)}</barline>')
        # the first bar's clef is the first instrument's
        if before is None:
            self.holding = held
        x.append(self.attributes(bar, before))
        style = {"start1": '<measure-repeat type="start">1</measure-repeat>',
                 "start2": '<measure-repeat type="start">2</measure-repeat>',
                 "stop": '<measure-repeat type="stop"/>'}.get(bar.get("style", ""))
        if style:
            x.append(f"<attributes><measure-style>{style}</measure-style></attributes>")
        beat = WHOLE // bar["beat_type"] * (3 if bar["beat_type"] == 8 and bar["beats"] % 3 == 0 else 1)
        if bar["beat_type"] == 2:
            beat = DIV
        if bar["kind"] == "rest" or bar.get("simile"):
            events = [Ev(span, "whole", measure_rest=True)]
        elif held.pitched:
            events = self.played(held, bar, span)
        else:
            events = self.struck(held, bar, span)
        self.over(bar, events)
        self.beam(events, beat)
        x += [self.note_xml(e, 1, 1, self.part) for e in events]
        right = ""
        if bar.get("ending1"):
            right = (f'<bar-style>light-heavy</bar-style><ending number="1" type="stop"/>'
                     f'<repeat direction="backward" times="{bar["times"]}"/>')
        elif bar.get("ending2"):
            right = '<ending number="2" type="discontinue"/>'
        elif bar.get("final"):
            right = "<bar-style>light-heavy</bar-style>"
        elif bar.get("double"):
            right = "<bar-style>light-light</bar-style>"
        if right:
            x.append(f'<barline location="right">{right}</barline>')
        x.append("</measure>")
        return "".join(x)

    def over(self, bar: dict, events: list[Ev]) -> None:
        """What is printed over and under the staff."""
        rng, held = self.rng, bar["held"]
        first = next((e for e in events if not e.grace), events[0])
        notes = [e for e in events if e.notes and not e.grace]
        if bar["kind"] == "rest":
            if bar.get("to"):
                first.before.append(self.words(f"To {bar['to']}", italic=False, ident=self.ident("text-instrument")))
            return
        if bar.get("letter"):
            self.letter += 1
            n = self.letter - 1
            letter = chr(65 + n % 26) * (1 + n // 26)
            first.before.append(self.direction(f'<rehearsal enclosure="rectangle">{letter}</rehearsal>'))
        if bar.get("tempo"):
            name, bpm = bar["tempo"]
            if bar["passage"] % 4 == 0:
                first.before.append(self.direction(f'<words font-weight="bold">{name}</words>',
                                                   ident=self.ident("text-tempo"), sound=f'<sound tempo="{bpm}"/>'))
            else:
                first.before.append(self.direction(
                    f"<metronome><beat-unit>quarter</beat-unit><per-minute>{bpm}</per-minute></metronome>",
                    ident=self.ident("text-tempo"), sound=f'<sound tempo="{bpm}"/>'))
        if bar.get("begins"):
            first.before.append(self.words(held.name, italic=False, ident=self.ident("text-instrument")))
            if held.ways:
                first.before.append(self.words(held.ways[bar["passage"] % len(held.ways)]))
        if not notes:
            return
        if rng.random() < 0.8 or bar.get("begins"):
            dyn = DYNAMICS[self.counter("dynamic") % len(DYNAMICS)]
            notes[0].before.append(self.direction(f"<dynamics><{dyn}/></dynamics>", placement="below"))
        if len(notes) > 3 and rng.random() < 0.5:
            wedge = "crescendo" if rng.random() < 0.5 else "diminuendo"
            notes[0].before.append(self.direction(f'<wedge type="{wedge}" number="1"/>', placement="below"))
            end = notes[min(len(notes) - 1, 3 + rng.randrange(len(notes) - 3))]
            end.before.append(self.direction('<wedge type="stop" number="1"/>', placement="below"))
        if rng.random() < 0.04:
            notes[-1].marks.append("<dynamics><sfz/></dynamics>")

    def credits(self) -> str:
        made = [("title", TITLE, 1600, "center", 1100), ("subtitle", "for the measuring run: one player, every instrument", 1500, "center", 1100),
                ("part name", PLAYER, 1500, "left", 200), ("composer", "Made up by Sheeets", 1440, "right", 1900),
                ("rights", "Made up for measuring; free to copy", 100, "center", 1100)]
        return "".join(
            f'<credit page="1"><credit-type>{kind}</credit-type><credit-words default-x="{x}" default-y="{y}" '
            f'justify="{h}" halign="{h}" valign="{"bottom" if kind == "rights" else "top"}">{text}</credit-words></credit>'
            for kind, text, y, h, x in made)

    def musicxml(self) -> bytes:
        bars = self.plan()
        measures, before = [], None
        for bar in bars:
            measures.append(self.bar_xml(bar, before))
            before = bar
        body = (f'<?xml version="1.0" encoding="UTF-8"?>'
                f'<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
                f'"http://www.musicxml.org/dtds/partwise.dtd">'
                f'<score-partwise version="4.0"><work><work-title>{TITLE}</work-title></work>'
                f'<identification><creator type="composer">Made up by Sheeets</creator>'
                f'<rights>Made up for measuring; free to copy</rights></identification>'
                f"{self.credits()}"
                f'<part-list><score-part id="P1"><part-name>{PLAYER}</part-name>'
                f"<part-abbreviation>Perc. 1</part-abbreviation></score-part></part-list>"
                f'<part id="P1">{"".join(measures)}</part></score-partwise>')
        return body.encode("utf-8")


def musicxml(passages: int = PASSAGES) -> bytes:
    """The part as MusicXML: the same bytes every time."""
    return Player(passages).musicxml()
