"""Music as a list of notes, and how far two such lists agree.

Everything else in the retype half checks a *bar*: does it add up, are there as
many as the page says.  A bar can add up and be wrong in every note — a third
too high, a quarter where the page has two eighths that happen to sum the same
— and nothing built on arithmetic can see it.  To say how accurate a reading is
the unit has to be the note.

This module turns a MusicXML tree into that: per staff, per bar, a list of
`Event`s with an onset, a length and a pitch.  It deliberately throws away
everything that is *encoding* rather than music — which voice a note was put
in, how the cursor was moved with `<backup>`, what `divisions` was — because
two readings of the same bar differ in all of those and are still the same
bar.

`compare` then lines two scores up bar by bar and counts.  It is used two ways,
and they must not be confused:

* against a **known answer** (`tools/roundtrip.py`), where the count is an
  accuracy;
* between **two readings of the same page** (`transcribe`), where neither is
  the answer and the count is only *agreement* — which is nevertheless the one
  signal available on a real scan that can see a wrong pitch.

Pure functions over trees; nothing here reads a file or runs a program.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction
from xml.etree import ElementTree as ET

ALTER = {-2: "bb", -1: "b", 0: "", 1: "#", 2: "##"}


@dataclass(frozen=True)
class Event:
    """One notehead or one rest.

    `onset` and `duration` are in quarter notes, `onset` from the start of the
    bar.  `pitch` is spelled as printed — "C#4", "Bb3" — so an enharmonic
    respelling is a difference, as it is on the page.  A rest is "rest"; an
    unpitched note is "x:" and where it sits on the staff.

    `head` is the notehead's shape as written ("normal" where none is).  It
    is not part of what makes two events the same: it is scored only when
    asked, by `head_tally`.  Nor is `roll`, the strokes of a single tremolo
    across the stem (0 where there are none), scored only by `roll_tally`.
    """

    onset: Fraction
    duration: Fraction
    pitch: str
    tied: bool = False
    grace: bool = False
    head: str = field(default="normal", compare=False)
    roll: int = field(default=0, compare=False)

    @property
    def is_rest(self) -> bool:
        return self.pitch == "rest"

    def key(self) -> tuple:
        return (self.onset, self.duration, self.pitch)


@dataclass
class Bar:
    events: list[Event] = field(default_factory=list)
    # What is in force at the start of the bar, restated or inherited.
    key: int | None = None  # fifths
    time: tuple[int, int] | None = None
    clef: str | None = None  # "G2", "F4", "C3", "percussion"
    # Where the bar came from, for pointing a person at it.
    number: str = ""
    source: int = -1  # index of the <measure> in its part
    # One written bar standing for several: the N of a multi-measure rest.
    span: int = 1
    # The first bar of a page after the first (`<print new-page="yes">`).
    new_page: bool = False

    @property
    def notes(self) -> list[Event]:
        return [e for e in self.events if not e.is_rest and not e.grace]

    @property
    def rests(self) -> list[Event]:
        return [e for e in self.events if e.is_rest]

    def length(self) -> Fraction:
        """How far the bar's music reaches, in quarters."""
        return max((e.onset + e.duration for e in self.events if not e.grace),
                   default=Fraction(0))


@dataclass
class Staff:
    part: str
    number: int  # 1-based staff within its part
    bars: list[Bar] = field(default_factory=list)

    @property
    def label(self) -> str:
        return self.part if self.number == 1 else f"{self.part}/{self.number}"


def _int(text: str | None, default: int | None = None) -> int | None:
    try:
        return int((text or "").strip())
    except ValueError:
        return default


def _pitch(note: ET.Element) -> str:
    if note.find("rest") is not None:
        return "rest"
    pitch = note.find("pitch")
    if pitch is not None:
        alter = _int(pitch.findtext("alter"), 0) or 0
        return (f"{pitch.findtext('step') or '?'}{ALTER.get(alter, str(alter))}"
                f"{pitch.findtext('octave') or '?'}")
    unpitched = note.find("unpitched")
    if unpitched is not None:
        return (f"x:{unpitched.findtext('display-step') or '?'}"
                f"{unpitched.findtext('display-octave') or '?'}")
    return "?"


def _head(note: ET.Element) -> str:
    return (note.findtext("notehead") or "").strip().lower() or "normal"


def _roll(note: ET.Element) -> int:
    """The strokes of a single tremolo on the note's stem; 0 where none, -1
    for a z across the stem (a buzz roll, which has no number of strokes)."""
    for mark in note.findall("notations/ornaments/tremolo"):
        if mark.get("type") == "unmeasured":
            return -1
        if mark.get("type", "single") == "single":
            return _int(mark.text, 3) or 3
    return 0


def staves(tree: ET.ElementTree) -> list[Staff]:
    """Every staff of every part, top to bottom, as bars of events.

    A part that declares two staves (a piano) becomes two `Staff`s, so that
    what is compared is what the eye sees — a line of music — and a note read
    into the wrong hand counts as wrong.

    A multi-measure rest is **not** expanded here, and the first version of
    this did expand it.  MusicXML writes a rest of N bars as N measures, the
    first of them marked `<multiple-rest>N</multiple-rest>`, and Audiveris
    follows that — so adding N-1 bars for the mark counted every rest twice.
    Measured on the publisher's timpani part: 257 measures in the file,
    reported as 346 bars, which looked like a page read twice and was not.
    `Bar.span` still carries the N, on the bar that has the mark.
    """
    out: list[Staff] = []
    for part in tree.getroot().findall("part"):
        part_id = part.get("id", "")
        count = 1
        for node in part.iter("staves"):
            count = max(count, _int(node.text, 1) or 1)
        lines = [Staff(part=part_id, number=n + 1) for n in range(count)]
        divisions = 1
        key: dict[int, int | None] = {n: None for n in range(1, count + 1)}
        clef: dict[int, str | None] = {n: None for n in range(1, count + 1)}
        time: tuple[int, int] | None = None

        for index, measure in enumerate(part.findall("measure")):
            cursor = Fraction(0)
            last_onset = Fraction(0)
            span = 1
            events: dict[int, list[Event]] = {n: [] for n in range(1, count + 1)}
            # What is in force is fixed at the bar's *start*: a clef change
            # written mid-bar belongs to the next bar for this purpose.
            started = False
            snapshot = None

            def snap():
                return dict(key), dict(clef), time

            for element in measure:
                if element.tag == "attributes":
                    value = _int(element.findtext("divisions"))
                    if value and value > 0:
                        divisions = value
                    for node in element.findall("key"):
                        fifths = _int(node.findtext("fifths"))
                        which = _int(node.get("number"))
                        for n in ([which] if which else key):
                            if n in key:
                                key[n] = fifths
                    for node in element.findall("clef"):
                        which = _int(node.get("number"), 1) or 1
                        sign = node.findtext("sign") or "?"
                        name = sign if sign == "percussion" else \
                            f"{sign}{node.findtext('line') or ''}"
                        shift = _int(node.findtext("clef-octave-change"), 0)
                        if shift:
                            name += f"{shift:+d}"
                        if which in clef:
                            clef[which] = name
                    node = element.find("time")
                    if node is not None:
                        beats, kind = _int(node.findtext("beats")), _int(node.findtext("beat-type"))
                        if beats and kind:
                            time = (beats, kind)
                    many = element.find("measure-style/multiple-rest")
                    if many is not None:
                        span = max(1, _int(many.text, 1) or 1)
                elif element.tag == "note":
                    if not started:
                        snapshot, started = snap(), True
                    which = _int(element.findtext("staff"), 1) or 1
                    if which not in events:
                        which = 1
                    grace = element.find("grace") is not None
                    length = Fraction(_int(element.findtext("duration"), 0) or 0, divisions)
                    chord = element.find("chord") is not None
                    onset = last_onset if chord else cursor
                    rest = element.find("rest")
                    whole_bar = rest is not None and rest.get("measure") == "yes"
                    tied = any(t.get("type") == "start" for t in element.findall("tie"))
                    if not whole_bar:
                        # A bar's rest is an empty bar, and is compared as one:
                        # its written length is whatever the engine felt like.
                        events[which].append(Event(onset, Fraction(0) if grace else length,
                                                   _pitch(element), tied, grace,
                                                   _head(element), _roll(element)))
                    if not chord and not grace:
                        last_onset = cursor
                        cursor += length
                elif element.tag == "backup":
                    cursor -= Fraction(_int(element.findtext("duration"), 0) or 0, divisions)
                    cursor = max(cursor, Fraction(0))
                elif element.tag == "forward":
                    cursor += Fraction(_int(element.findtext("duration"), 0) or 0, divisions)
            if snapshot is None:
                snapshot = snap()
            keys, clefs, metre = snapshot
            new_page = any(p.get("new-page") == "yes" for p in measure.findall("print"))
            for n, line in enumerate(lines, start=1):
                bar = Bar(events=sorted(events[n], key=lambda e: (e.onset, e.pitch)),
                          key=keys[n], time=metre, clef=clefs[n],
                          number=measure.get("number", ""), source=index, span=span,
                          new_page=new_page)
                line.bars.append(bar)
        out.extend(lines)
    return out


# ---------------------------------------------------------------- comparing


@dataclass
class Tally:
    """Counts for one comparison.  `truth` is the reference side."""

    truth: int = 0
    read: int = 0
    exact: int = 0        # onset, pitch and length all right
    pitch_onset: int = 0  # the right note in the right place, any length
    onset: int = 0        # something starts where something should
    bars: int = 0
    bars_exact: int = 0
    bars_missing: int = 0  # in the reference, not in the reading
    bars_extra: int = 0
    rests_truth: int = 0
    rests_read: int = 0
    rests_exact: int = 0
    keys: int = 0
    keys_right: int = 0
    times: int = 0
    times_right: int = 0
    clefs: int = 0
    clefs_right: int = 0

    def add(self, other: "Tally") -> None:
        for name in self.__dataclass_fields__:
            setattr(self, name, getattr(self, name) + getattr(other, name))

    @staticmethod
    def _ratio(a: int, b: int) -> float:
        return a / b if b else 1.0

    @property
    def recall(self) -> float:
        return self._ratio(self.exact, self.truth)

    @property
    def precision(self) -> float:
        return self._ratio(self.exact, self.read)

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p + r else 0.0

    @property
    def pitch_f1(self) -> float:
        p = self._ratio(self.pitch_onset, self.read)
        r = self._ratio(self.pitch_onset, self.truth)
        return 2 * p * r / (p + r) if p + r else 0.0

    def line(self) -> str:
        return (f"notes {self.exact}/{self.truth} right, {self.read} read "
                f"(F1 {self.f1:.3f}, pitch+onset F1 {self.pitch_f1:.3f}); "
                f"bars {self.bars_exact}/{self.bars} exact"
                + (f", {self.bars_missing} missing" if self.bars_missing else "")
                + (f", {self.bars_extra} extra" if self.bars_extra else ""))


def _overlap(a: Counter, b: Counter) -> int:
    if len(a) > len(b):
        a, b = b, a
    return sum(min(count, b[key]) for key, count in a.items())


def bar_tally(truth: Bar | None, read: Bar | None) -> Tally:
    """Score one bar against its reference.  Either side may be absent."""
    tally = Tally(bars=1 if truth is not None else 0)
    t_notes = truth.notes if truth else []
    r_notes = read.notes if read else []
    tally.truth, tally.read = len(t_notes), len(r_notes)
    tally.exact = _overlap(Counter(e.key() for e in t_notes),
                           Counter(e.key() for e in r_notes))
    tally.pitch_onset = _overlap(Counter((e.onset, e.pitch) for e in t_notes),
                                 Counter((e.onset, e.pitch) for e in r_notes))
    tally.onset = _overlap(Counter(e.onset for e in t_notes),
                           Counter(e.onset for e in r_notes))
    t_rests = truth.rests if truth else []
    r_rests = read.rests if read else []
    tally.rests_truth, tally.rests_read = len(t_rests), len(r_rests)
    tally.rests_exact = _overlap(Counter(e.key() for e in t_rests),
                                 Counter(e.key() for e in r_rests))
    if truth is None:
        tally.bars_extra = 1
        return tally
    if read is None:
        tally.bars_missing = 1
        return tally
    if tally.exact == tally.truth == tally.read:
        tally.bars_exact = 1
    for name in ("key", "time", "clef"):
        want, got = getattr(truth, name), getattr(read, name)
        if want is None:
            continue
        # No key signature written and a key signature of no sharps or flats
        # are the same thing on the page; an engine writes the first.
        if name == "key":
            got = got or 0
        setattr(tally, name + "s", 1)
        if got == want:
            setattr(tally, name + "s_right", 1)
    return tally


def align(truth: list[list[Bar]], read: list[list[Bar]]) -> list[tuple[int | None, int | None]]:
    """Pair bars of the reference with bars of the reading.

    The staves are aligned *together*: a bar is a column through the whole
    system, so a bar the reading dropped is dropped from every staff at once,
    and nineteen staves voting on where it went is a far better alignment than
    any one of them alone.  Both sides are lists of staves, each a list of bars;
    staves beyond the shorter list are ignored for the purposes of alignment.

    Plain global alignment.  A pairing scores the notes the two bars share,
    plus a little for being a pairing at all so that two empty bars line up
    with each other rather than each with a gap.
    """
    n = max((len(s) for s in truth), default=0)
    m = max((len(s) for s in read), default=0)
    shared = min(len(truth), len(read))
    if n == 0 or m == 0 or shared == 0:
        return [(i, None) for i in range(n)] + [(None, j) for j in range(m)]

    def keys(staff: list[Bar], index: int) -> Counter:
        if index >= len(staff):
            return Counter()
        return Counter(e.key() for e in staff[index].notes)

    t_keys = [[keys(truth[s], i) for s in range(shared)] for i in range(n)]
    r_keys = [[keys(read[s], j) for s in range(shared)] for j in range(m)]

    def gain(i: int, j: int) -> float:
        return 0.25 + sum(_overlap(a, b) for a, b in zip(t_keys[i], r_keys[j]))

    # When the counts agree and the diagonal is good there is nothing to find.
    if n == m:
        return [(i, i) for i in range(n)] if _diagonal_is_fine(t_keys, r_keys) \
            else _needleman(n, m, gain)
    return _needleman(n, m, gain)


def pair_bars(mine: list[list[Bar]], theirs: list[list[Bar]]) -> list[tuple[int | None, int | None]]:
    """Pair the bars of two readings of the same music, as `align` does, for
    holding one reading against the other rather than scoring it.

    Two differences from `align`, both about rests.  A bar with no note on
    any staff scores better against another such bar than against a bar of
    notes, so a rest the two count differently leaves its spare bars among
    the rests and not among the music after it.  And two readings of one
    length are paired straight across only where they have notes in the same
    bars: `align` takes the straight line whenever most notes match along it,
    which puts a stretch after a rest read 2 bars long by one engine and 3 by
    the other, with a bar fewer later, against its neighbours.

    Both sides are lists of staves, each a list of bars; staves beyond the
    shorter list are ignored.
    """
    shared = min(len(mine), len(theirs))
    a, b = mine[:shared], theirs[:shared]
    n = min((len(s) for s in a), default=0)
    m = min((len(s) for s in b), default=0)
    if n == 0 or m == 0 or shared == 0:
        return [(i, None) for i in range(n)] + [(None, j) for j in range(m)]

    def keys(staves, index):
        found = [Counter(e.key() for e in s[index].notes) for s in staves]
        return found if any(found) else None   # None: a bar of rest

    ka = [keys(a, i) for i in range(n)]
    kb = [keys(b, j) for j in range(m)]

    def gain(i: int, j: int) -> float:
        if ka[i] is None and kb[j] is None:
            return 0.5
        if ka[i] is None or kb[j] is None:
            return 0.25
        return 0.25 + sum(_overlap(x, y) for x, y in zip(ka[i], kb[j]))

    if n == m and all((ka[i] is None) == (kb[i] is None) for i in range(n))             and _diagonal_is_fine([k for k in ka if k is not None], [k for k in kb if k is not None]):
        return [(i, i) for i in range(n)]
    return _needleman(n, m, gain)


def unpitched_as_pitches(staves: list[list[Bar]]) -> list[list[Bar]]:
    """The same bars, an unpitched note named as the pitch printed on its line.

    For **pairing** two readings of one page (`pair_bars`), never for scoring
    one: an engine that reads a percussion clef as a treble clef writes the
    same heads as pitches, and held against the other engine's unpitched bars
    such a bar shares no note with any of them.  Measured on an engraved
    drum-kit piece: the one bar written that way was paired with a bar six
    further on.  New bars; the ones given are not changed.
    """
    from dataclasses import replace
    return [[replace(bar, events=[replace(e, pitch=e.pitch[2:]) if e.pitch.startswith("x:") else e
                                  for e in bar.events]) for bar in staff] for staff in staves]


_QUARTERS = {"long": 16, "breve": 8, "whole": 4, "half": 2, "quarter": 1, "eighth": Fraction(1, 2),
             "16th": Fraction(1, 4), "32nd": Fraction(1, 8), "64th": Fraction(1, 16),
             "128th": Fraction(1, 32)}


def exact_tuplets(tree: ET.ElementTree) -> ET.ElementTree:
    """A copy of `tree` in which a tuplet note whose written length is its
    printed value's, rounded to the file's divisions, has that value exactly.

    For **scoring against a key**, never for a file that is written out.  A
    key exported at 480 divisions to the quarter cannot hold seven in the
    time of four: a septuplet quarter is 274 ticks where it should be 274
    and two sevenths, the group comes out a tick short and everything after
    it a tick early, and a reading that writes the tuplet exactly can never
    be counted right.  Only rounding is undone: a note a whole tick or more
    from what its value, dots and ratio spell is left as written.  A
    `<backup>` goes back to where it went before, counted in the lengths as
    written.
    """
    import copy
    import math

    out = copy.deepcopy(tree)
    for part in out.getroot().findall("part"):
        ratios = [_int(node.text, 1) or 1 for node in part.iter("actual-notes")]
        factor = math.lcm(*ratios) if ratios else 1
        if factor == 1:
            continue
        divisions = 1
        for measure in part.findall("measure"):
            written = exact = 0     # the cursor in the lengths as written, and as set
            for element in measure:
                if element.tag == "attributes":
                    node = element.find("divisions")
                    value = _int(node.text if node is not None else None)
                    if node is not None and value and value > 0:
                        divisions = value
                        node.text = str(value * factor)
                    continue
                if element.tag not in ("note", "backup", "forward"):
                    continue
                node = element.find("duration")
                if node is None:
                    continue
                ticks = (_int(node.text, 0) or 0) * factor
                if element.tag == "backup":
                    written = max(written - ticks, 0)
                    node.text = str(max(exact - written, 0))
                    exact = written
                    continue
                if element.tag == "forward":
                    node.text = str(ticks)
                    written += ticks
                    exact += ticks
                    continue
                length = ticks
                change = element.find("time-modification")
                value = _QUARTERS.get((element.findtext("type") or "").strip())
                if change is not None and value is not None and element.find("grace") is None:
                    actual = _int(change.findtext("actual-notes"))
                    normal = _int(change.findtext("normal-notes"))
                    dots = len(element.findall("dot"))
                    if actual and normal:
                        printed = (value * (2 - Fraction(1, 2 ** dots)) * normal / actual
                                   * divisions * factor)
                        if printed.denominator == 1 and abs(printed - ticks) < factor:
                            length = int(printed)
                node.text = str(length)
                if element.find("chord") is None and element.find("grace") is None:
                    written += ticks
                    exact += length
    return out


def _diagonal_is_fine(t_keys, r_keys) -> bool:
    hits = 0
    total = 0
    for a_row, b_row in zip(t_keys, r_keys):
        for a, b in zip(a_row, b_row):
            total += sum(a.values())
            hits += _overlap(a, b)
    return total == 0 or hits / total > 0.8


def _needleman(n: int, m: int, gain) -> list[tuple[int | None, int | None]]:
    best = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        row, above = best[i], best[i - 1]
        for j in range(1, m + 1):
            row[j] = max(above[j - 1] + gain(i - 1, j - 1), above[j], row[j - 1])
    pairs: list[tuple[int | None, int | None]] = []
    i, j = n, m
    while i > 0 and j > 0:
        if best[i][j] == best[i - 1][j - 1] + gain(i - 1, j - 1):
            pairs.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif best[i][j] == best[i - 1][j]:
            pairs.append((i - 1, None))
            i -= 1
        else:
            pairs.append((None, j - 1))
            j -= 1
    while i > 0:
        pairs.append((i - 1, None))
        i -= 1
    while j > 0:
        pairs.append((None, j - 1))
        j -= 1
    pairs.reverse()
    return pairs


@dataclass
class Difference:
    """One bar of one staff where the two sides differ."""

    staff: int
    truth_bar: int | None
    read_bar: int | None
    missing: list[Event]  # in the reference, not in the reading
    extra: list[Event]

    def describe(self) -> str:
        def show(events: list[Event]) -> str:
            return " ".join(f"{e.pitch}@{e.onset}/{e.duration}" for e in events) or "-"
        where = f"staff {self.staff + 1}, bar {'-' if self.truth_bar is None else self.truth_bar + 1}"
        return f"{where}: wanted {show(self.missing)}; got {show(self.extra)}"


@dataclass
class Comparison:
    total: Tally
    by_staff: list[Tally]
    pairs: list[tuple[int | None, int | None]]
    differences: list[Difference]
    staves_truth: int
    staves_read: int


def compare(truth: list[Staff], read: list[Staff]) -> Comparison:
    """Score a reading against a reference, staff by staff and bar by bar.

    Staves are paired in order.  A reading with a staff too few scores every
    note of the staves it lacks as missed, which is the right penalty: the
    music is not there.
    """
    t_bars = [s.bars for s in truth]
    r_bars = [s.bars for s in read]
    pairs = align(t_bars, r_bars)
    by_staff: list[Tally] = []
    differences: list[Difference] = []
    total = Tally()
    for index in range(max(len(truth), len(read))):
        tally = Tally()
        t_staff = t_bars[index] if index < len(t_bars) else []
        r_staff = r_bars[index] if index < len(r_bars) else []
        for i, j in pairs:
            a = t_staff[i] if i is not None and i < len(t_staff) else None
            b = r_staff[j] if j is not None and j < len(r_staff) else None
            if a is None and b is None:
                continue
            one = bar_tally(a, b)
            tally.add(one)
            if one.exact != one.truth or one.exact != one.read:
                want = Counter(e.key() for e in (a.notes if a else []))
                got = Counter(e.key() for e in (b.notes if b else []))
                missing = [e for e in (a.notes if a else []) if (want - got)[e.key()] > 0]
                extra = [e for e in (b.notes if b else []) if (got - want)[e.key()] > 0]
                differences.append(Difference(index, i, j, missing, extra))
        by_staff.append(tally)
        total.add(tally)
    return Comparison(total, by_staff, pairs, differences, len(truth), len(read))


def head_tally(truth: list[Staff], read: list[Staff],
               comparison: Comparison | None = None) -> Counter:
    """(key's notehead, file's notehead) -> how many, over the notes that
    `compare` counts right (time, length and line), bars paired as it pairs
    them.  Opt-in: nothing else here looks at a head, so no figure changes
    unless this is asked for.  Where one time and place holds several notes,
    a head of the same shape is paired first."""
    if comparison is None:
        comparison = compare(truth, read)
    out: Counter = Counter()
    for index in range(min(len(truth), len(read))):
        t_staff, r_staff = truth[index].bars, read[index].bars
        for i, j in comparison.pairs:
            if i is None or j is None or i >= len(t_staff) or j >= len(r_staff):
                continue
            pool: dict[tuple, list[str]] = {}
            for e in r_staff[j].notes:
                pool.setdefault(e.key(), []).append(e.head)
            wanted = sorted(t_staff[i].notes,
                            key=lambda e: e.head not in pool.get(e.key(), ()))
            for e in wanted:
                have = pool.get(e.key())
                if not have:
                    continue
                got = e.head if e.head in have else have[0]
                have.remove(got)
                out[(e.head, got)] += 1
    return out


def roll_tally(truth: list[Staff], read: list[Staff],
               comparison: Comparison | None = None) -> Counter:
    """(key's strokes, file's strokes) -> how many, over the notes that
    `compare` counts right, bars paired as it pairs them; a note with no
    roll is 0.  Opt-in, as `head_tally` is.  Where one time and place holds
    several notes, a note with the same strokes is paired first."""
    if comparison is None:
        comparison = compare(truth, read)
    out: Counter = Counter()
    for index in range(min(len(truth), len(read))):
        t_staff, r_staff = truth[index].bars, read[index].bars
        for i, j in comparison.pairs:
            if i is None or j is None or i >= len(t_staff) or j >= len(r_staff):
                continue
            pool: dict[tuple, list[int]] = {}
            for e in r_staff[j].notes:
                pool.setdefault(e.key(), []).append(e.roll)
            wanted = sorted(t_staff[i].notes,
                            key=lambda e: e.roll not in pool.get(e.key(), ()))
            for e in wanted:
                have = pool.get(e.key())
                if not have:
                    continue
                got = e.roll if e.roll in have else have[0]
                have.remove(got)
                out[(e.roll, got)] += 1
    return out


def compare_trees(truth: ET.ElementTree, read: ET.ElementTree) -> Comparison:
    return compare(staves(truth), staves(read))
