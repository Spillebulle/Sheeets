"""What a piece sounds like, as times: for playing it back.

`played` is the bars in the order they are played, with repeats, endings and
the signs that send a player somewhere.  `sound` is every note and stroke in
seconds.  How they sound is the player's (`app/src/lib/player.ts`).

It is for hearing what is written, not a performance: the tempo is the last
metronome mark (or what the words usually mean), a fermata is not held and a
ritardando does not slow down.
"""

from __future__ import annotations

import re
from fractions import Fraction
from xml.etree import ElementTree as ET

from . import edits, streams, texts

ZERO = Fraction(0)
MOST_BARS = 6000
STEPS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
LEVELS = {"pppp": 20, "ppp": 28, "pp": 38, "p": 50, "mp": 62, "mf": 74, "f": 90, "ff": 106, "fff": 118, "ffff": 126,
          "n": 12, "fp": 50, "sfp": 50, "pf": 90}
SUDDEN = {"sf", "sfz", "sffz", "fz", "rf", "rfz", "fp", "sfp"}      # louder there, and not after it
_UNIT = {"♩": Fraction(1), "♪": Fraction(1, 2), "1/1": Fraction(4), "1/2": Fraction(2), "1/4": Fraction(1),
         "1/8": Fraction(1, 2), "1/16": Fraction(1, 4)}
_SPEED = [("prestissimo", 190), ("presto", 176), ("vivacissimo", 166), ("vivace", 156), ("allegro vivace", 150),
          ("allegro molto", 144), ("allegretto", 112), ("allegro", 132), ("con fuoco", 140), ("moderato", 104),
          ("andantino", 88), ("andante", 80), ("adagietto", 72), ("adagio", 66), ("larghetto", 62), ("largo", 50),
          ("lento", 54), ("grave", 42), ("march", 112), ("slow", 60), ("fast", 140)]


# ------------------------------------------------------------ the way through


def _jumps(measures: list[ET.Element]) -> dict[int, dict]:
    """What a bar sends a player to or is a place for: {bar: {"dacapo": ...}}."""
    out: dict[int, dict] = {}
    for k, measure in enumerate(measures):
        said: dict[str, str] = {}
        for node in measure.iter("sound"):
            said.update({name: node.get(name) for name in ("dacapo", "dalsegno", "segno", "coda", "tocoda", "fine")
                         if node.get(name)})
        for tag in ("segno", "coda"):
            if measure.find(f"direction/direction-type/{tag}") is not None:
                said.setdefault(tag, tag)
        for node in measure.iterfind("direction/direction-type/words"):
            words = re.sub(r"[\s.]+", " ", (node.text or "").lower()).strip()
            if re.match(r"^(d ?c|da capo)\b", words):
                said.setdefault("dacapo", "yes")
            elif re.match(r"^(d ?s|dal segno)\b", words):
                said.setdefault("dalsegno", "segno")
            elif re.match(r"^(to|al) coda\b", words):
                said.setdefault("tocoda", "coda")
            elif words == "fine":
                said.setdefault("fine", "yes")
        if said:
            out[k] = said
    return out


def _repeats(parts: list[list[ET.Element]], count: int):
    """Where repeats begin and end and which endings stand over a bar.  Any
    part may say it: a reading has a sign on one staff and not on the next."""
    begins, ends, over = set(), {}, {}
    for measures in parts:
        now: set[int] | None = None
        for k in range(min(count, len(measures))):
            for line in measures[k].findall("barline"):
                repeat, ending = line.find("repeat"), line.find("ending")
                if ending is not None and ending.get("type") == "start":
                    now = {int(n) for n in re.findall(r"\d+", ending.get("number") or "1")}
                if repeat is not None and repeat.get("direction") == "forward":
                    begins.add(k)
                if repeat is not None and repeat.get("direction") == "backward":
                    ends[k] = max(ends.get(k, 2), edits._int(repeat.get("times"), 2) or 2)
            if now is not None:
                over.setdefault(k, set()).update(now)
            if any(e.get("type") in ("stop", "discontinue") for e in measures[k].iterfind("barline/ending")):
                now = None
    return begins, ends, over


def played(tree: ET.ElementTree) -> list[int]:
    """The bars in the order they are played.  After a D.C. or a D.S. the
    repeats are not taken again, and of endings the last is."""
    parts = [p.findall("measure") for p in edits._parts(tree)]
    if not parts or not parts[0]:
        return []
    count = len(parts[0])
    begins, ends, over = _repeats(parts, count)
    jumps: dict[int, dict] = {}
    for measures in parts:
        for k, said in _jumps(measures).items():
            jumps.setdefault(k, {}).update(said)
    out: list[int] = []
    at, start, turn, again, gone = 0, 0, 1, False, set()
    while at < count and len(out) < MOST_BARS:
        if at in begins and at != start:
            start, turn = at, 1
        numbers = over.get(at)
        if numbers is not None:
            group = at                                  # the endings side by side with this one
            last = set(numbers)
            while group in over:
                last |= over[group]
                group += 1
            if (max(last) if again else turn) not in numbers:
                at += 1
                continue
        out.append(at)
        said = jumps.get(at, {})
        if again and "fine" in said:
            break
        if again and "tocoda" in said:
            coda = next((k for k in sorted(jumps) if "coda" in jumps[k] and k > at), None)
            if coda is not None:
                at, start, turn = coda, coda, 1
                again = True
                continue
        if at in ends and not again:
            if turn < max(ends[at], max(numbers or {0}) if at + 1 in over else 0):
                turn += 1
                at = start
                continue
            if at + 1 not in over:
                start, turn = at + 1, 1
        if at not in gone and ("dacapo" in said or "dalsegno" in said):
            gone.add(at)
            segno = next((k for k in sorted(jumps, reverse=True) if "segno" in jumps[k] and k <= at), 0)
            at = segno if "dalsegno" in said else 0
            start, turn, again = at, 1, True
            continue
        was = at in over
        at += 1
        if was and at not in over:
            start, turn = at, 1
    return out


# ------------------------------------------------------------ which instrument

# (a word in the name, how it sounds).  The first that is found is taken.
_DRUMS = [
    (r"drum ?(kit|set)|\bkit\b|^percussion|\bperc\b", "kit"), (r"snare|side drum|\bs ?dr|caisse claire|\bs ?d\b", "snare"),
    (r"bass drum|\bb ?dr|grosse caisse|\bb ?d\b", "bass"), (r"tam.?tam|\bgong|\bt ?.?t\b", "gong"),
    (r"hi.?hat|\bh.?hat", "hat"), (r"tamb(ourine|\b)", "tambourine"), (r"triangle|\btri\b", "triangle"),
    (r"temple|wood ?block|\bw ?b\b|clave|castanet|rim|stick", "wood"), (r"cow ?bell|agogo|anvil|bell tree", "cowbell"),
    (r"cymb|\bcym\b|crash|ride|china|splash", "cymbal"), (r"shaker|maraca|cabasa|guiro|sleigh", "shaker"),
    (r"whip|slapstick|clap", "clap"), (r"tom|bongo|conga|timbale|floor", "tom")]
_PITCHED = [
    (r"glock|crotale|celesta|triangle|music box", "bell"), (r"vibra|vibes?\b", "vibes"), (r"tubular|chime|\bbells?\b", "chimes"),
    (r"marimba|xylo|\bmar\b|\bxyl", "mallet"), (r"timp", "timpani"), (r"piano|keyboard|harp(?!si)|harpsi", "piano"),
    (r"organ|accord", "organ"), (r"guitar|banjo|mandolin|ukulele|pizz", "pluck"),
    (r"flute|picc|clarinet|oboe|bassoon|sax|recorder", "wind"), (r"violin|viola|cello|double bass|contrabass|string", "string"),
    (r"voice|sopran(?!o cornet|o sax)|\balto\b|tenor(?! (horn|sax|tromb))|baritone voice|bass voice|choir", "voice"),
    (r"cornet|trumpet|horn|tromb|tuba|euph|bariton|flug|brass|\bbass in\b", "brass")]


def _sound_of(name: str, table) -> str | None:
    said = re.sub(r"[.\s]+", " ", name.lower()).strip()
    return next((sound for word, sound in table if re.search(word, said)), None)


# A drum kit by where the head is on five lines (steps over the bottom line).
def _kit(position: int, head: str) -> str:
    cross = head in ("x", "circle-x", "cross", "diamond", "triangle", "slash")
    if cross:
        return "pedal" if position <= 0 else "cross" if position <= 5 else "ride" if position == 8 else "hat" if position <= 9 else "crash"
    if position <= 1:
        return "kick"
    return "floor" if position <= 3 else "tom" if position == 4 else "snare" if position <= 5 else "midtom" if position == 6 else "hightom"


# ------------------------------------------------------------------- the music


def _speed(text: str) -> Fraction | None:
    """Quarter notes a minute that a tempo text asks for."""
    found = texts._MARK.match(text)
    if found:
        unit = _UNIT[found["unit"]] * (Fraction(3, 2) if found["dot"] else 1)
        counts = [int(n) for n in re.findall(r"\d+", found["count"])]
        return unit * Fraction(sum(counts), len(counts))
    said = text.lower()
    return next((Fraction(speed) for word, speed in _SPEED if re.search(rf"\b{word}\b", said)), None)


def _tempi(part: ET.Element) -> dict[int, list[tuple[Fraction, Fraction]]]:
    """{bar: [(where in it, quarter notes a minute)]}."""
    out: dict[int, list[tuple[Fraction, Fraction]]] = {}
    for k, (measure, frame) in enumerate(zip(part.findall("measure"), edits.frames(part))):
        bar = streams.read(measure, frame)
        for at, node in [(ZERO, e) for e in bar.head] + [(h.at, h.element) for h in bar.hung]:
            speed = None
            if node.tag == "sound" and node.get("tempo"):
                speed = _number(node.get("tempo"))
            elif node.tag == "direction":
                if texts.kind_of(node) == "tempo":
                    speed = _speed(texts.spelled(node))
                if speed is None and node.find("sound") is not None:
                    speed = _number(node.find("sound").get("tempo"))
            if speed:
                out.setdefault(k, []).append((at, min(max(speed, Fraction(15)), Fraction(400))))
    return out


def _number(text: str | None) -> Fraction | None:
    try:
        return Fraction(text) if text else None
    except (ValueError, ZeroDivisionError):
        return None


def _levels(part: ET.Element, lengths: list[Fraction]) -> dict[int, list]:
    """How loud each staff is: {staff: [(quarters from the start of the file,
    level, until, level there)]}, a hairpin being a stretch with two ends."""
    starts, total = [], ZERO
    for length in lengths:
        starts.append(total)
        total += length
    marks: dict[int, list[tuple[Fraction, int]]] = {}
    pins: list[tuple[int, Fraction, Fraction, str]] = []
    begun: dict[tuple[str, int], tuple[Fraction, str]] = {}
    for k, (measure, frame) in enumerate(zip(part.findall("measure"), edits.frames(part))):
        bar = streams.read(measure, frame)
        for at, node in [(ZERO, e) for e in bar.head] + [(h.at, h.element) for h in bar.hung]:
            if node.tag != "direction":
                continue
            staff = edits._int(node.findtext("staff"), 1) or 1
            for found in node.iterfind("direction-type/dynamics/*"):
                if found.tag in LEVELS:
                    marks.setdefault(staff, []).append((starts[k] + at, LEVELS[found.tag]))
            for wedge in node.iterfind("direction-type/wedge"):
                key = (wedge.get("number", "1"), staff)
                if wedge.get("type") in ("crescendo", "diminuendo"):
                    begun[key] = (starts[k] + at, wedge.get("type"))
                elif wedge.get("type") == "stop":
                    key = key if key in begun else next((b for b in begun if b[0] == key[0]), key)
                    if key in begun:
                        pins.append((key[1], begun[key][0], starts[k] + at, begun.pop(key)[1]))
    out: dict[int, list] = {}
    shared = len(marks) < 2                 # one line of dynamics between two staves is both's
    every = range(1, max([f.staves for f in edits.frames(part)] or [1]) + 1)
    for staff in every:
        mine = sorted(marks.get(staff) or ([m for all_ in marks.values() for m in all_] if shared else []))
        held = [(p[1], p[2], p[3]) for p in pins if p[0] == staff or shared]
        line, now = [(ZERO, 74, ZERO, 74)], 74
        events = sorted([(at, 1, level, None) for at, level in mine] + [(a, 0, b, kind) for a, b, kind in held],
                        key=lambda e: (e[0], -e[1]))
        for at, what, value, kind in events:
            if what:
                now = value
                line.append((at, now, at, now))
            else:
                after = next((lv for m, lv in mine if value <= m <= value + 1 and m > at), None)
                step = 24 if kind == "crescendo" else -24
                if after is None or (after - now) * step <= 0:
                    after = min(max(now + step, 14), 126)
                line.append((at, now, value, after))
                now = after
        out[staff] = line
    return out


def _level(line, at: Fraction) -> float:
    now = line[0]
    for one in line:
        if one[0] > at:
            break
        now = one
    a, low, b, high = now
    return high if b <= a or at >= b else low + (high - low) * float((at - a) / (b - a))


def sound(tree: ET.ElementTree) -> dict:
    """The piece in seconds.

    {"seconds", "bars": [[bar, start, end, beats]], "parts": [{"name", "sound"}],
     "notes": [[start, length, pitch, level, part]], "strokes": [[start, which, level, part]]}
    in the order they come.  `pitch` is a MIDI number."""
    root = tree.getroot()
    parts = edits._parts(tree)
    order = played(tree)
    out = {"seconds": 0.0, "bars": [], "parts": [], "notes": [], "strokes": []}
    if not order:
        return out
    count = len(parts[0].findall("measure"))
    made = [edits.frames(p) for p in parts]
    read = [[streams.read(m, f) for m, f in zip(p.findall("measure"), fs)] for p, fs in zip(parts, made)]
    lengths = [max((bars[k].length for bars in read if k < len(bars)), default=Fraction(4)) or Fraction(4) for k in range(count)]
    tempi: dict[int, list] = {}
    for part in parts:
        for k, found in _tempi(part).items():
            tempi.setdefault(k, []).extend(t for t in found if t[0] not in {a for a, _ in tempi.get(k, [])})

    # when each bar played begins, and how fast it goes
    speed, clock = Fraction(100), 0.0
    spans = []
    for k in order:
        changes = sorted(tempi.get(k, []))
        pieces, at = [], ZERO
        for where, to in [*changes, (lengths[k], None)]:
            where = min(where, lengths[k])
            if where > at:
                pieces.append((at, clock, speed))
                clock += float((where - at) * 60 / speed)
                at = where
            if to is not None:
                speed = to
        pieces = pieces or [(ZERO, clock, speed)]
        under = made[0][k].time[1] if k < len(made[0]) and made[0][k].time else 4
        beats = max(1, round(lengths[k] * under / 4))           # a pickup bar has fewer
        spans.append((k, pieces))
        out["bars"].append([k, round(pieces[0][1], 4), round(clock, 4), beats])
    out["seconds"] = round(clock, 3)

    def when(pieces, at: Fraction) -> float:
        begin = pieces[0]
        for one in pieces:
            if one[0] <= at:
                begin = one
        return begin[1] + float((at - begin[0]) * 60 / begin[2])

    for p, part in enumerate(parts):
        listed = root.find(f"part-list/score-part[@id='{part.get('id')}']")
        name = " ".join(((listed.findtext("part-name") if listed is not None else "") or "").split())
        drums = all(c[0] == "percussion" for f in made[p][:1] for c in (f.clefs or {1: ("G", 2, 0)}).values())
        out["parts"].append({"name": name, "sound": (_sound_of(name, _DRUMS) or "kit") if drums else _sound_of(name, _PITCHED) or "piano"})
        levels = _levels(part, [read[p][k].length if k < len(read[p]) else Fraction(4) for k in range(count)])
        starts, total = [], ZERO
        for bar in read[p]:
            starts.append(total)
            total += bar.length
        shift, instruments = _asked(part, made[p], read[p], name)
        ties: dict[tuple, list] = {}        # what is still sounding, to be made longer
        for k, pieces in spans:
            if k >= len(read[p]):
                continue
            bar = read[p][k]
            for (voice, staff), slots in bar.voices.items():
                for slot in slots:
                    if not slot.notes or slot.rest:
                        continue
                    begin, end = when(pieces, slot.at), when(pieces, min(slot.end, lengths[k]))
                    pitched, drum = instruments[k]
                    line = levels.get(staff) or levels[1]
                    loud = _level(line, starts[k] + slot.at)
                    _play(out, p, slot, begin, max(end, begin + 0.03), loud, made[p][k], staff, shift[k], pitched, drum,
                          ties, float(pieces[0][2]))
    out["notes"].sort(key=lambda n: n[0])
    out["strokes"].sort(key=lambda n: n[0])
    return out


def _asked(part, frames, bars, name):
    """For each bar how many half tones off its notes are written, and which
    instrument plays: the last one named over the staff, from the part's name."""
    shift, now = [], 0
    pitched, drum = _sound_of(name, _PITCHED), _sound_of(name, _DRUMS)
    instruments = []
    for bar, frame in zip(bars, frames):
        for move in bar.measure.iterfind("attributes/transpose"):
            now = (edits._int(move.findtext("chromatic"), 0) or 0) + 12 * (edits._int(move.findtext("octave-change"), 0) or 0)
        for node in [*bar.head, *(h.element for h in bar.hung)]:
            if node.tag == "direction" and texts.kind_of(node) == "instrument":
                said = texts.spelled(node)
                if _sound_of(said, _PITCHED) or _sound_of(said, _DRUMS):
                    pitched, drum = _sound_of(said, _PITCHED) or pitched, _sound_of(said, _DRUMS) or drum
        shift.append(now)
        instruments.append((pitched, drum))
    return shift, instruments


def _pitch(note: ET.Element, shift: int) -> int | None:
    node = note.find("pitch")
    if node is None:
        return None
    step, octave = (node.findtext("step") or "").strip(), edits._int(node.findtext("octave"))
    if step not in STEPS or octave is None:
        return None
    alter = _number((node.findtext("alter") or "0").strip()) or 0
    return int(12 * (octave + 1) + STEPS[step] + alter + shift)


def _drum(note: ET.Element, frame, staff: int, drum: str | None) -> str:
    if frame.lines.get(staff, 5) < 5 and drum and drum != "kit":
        return drum
    if drum and drum != "kit":
        head = (note.findtext("notehead") or "normal").strip()
        return drum if drum not in ("snare", "tom") or head != "x" else "wood" if drum == "tom" else "cross"
    position = edits._position(note)
    # on a percussion staff the bottom line is E4
    return _kit((position if position is not None else 34) - 30, (note.findtext("notehead") or "normal").strip())


def _play(out, p, slot, begin, end, loud, frame, staff, shift, pitched, drum, ties, speed) -> None:
    head = slot.notes[0]
    marks = {n.tag for note in slot.notes for group in note.iterfind("notations/articulations") for n in group}
    sudden = any(n.tag in SUDDEN for n in head.iterfind("notations/dynamics/*"))
    loud += 16 if "strong-accent" in marks or sudden else 11 if "accent" in marks else 0
    loud = int(min(max(loud, 8), 127))
    length = end - begin
    if marks & {"staccato", "staccatissimo", "spiccato"}:
        length *= 0.35 if "staccatissimo" in marks else 0.5
    percussion = (frame.clefs.get(staff) or ("G",))[0] == "percussion"

    def one(note, at, long, level) -> None:
        pitch = None if percussion or note.find("unpitched") is not None else _pitch(note, shift)
        if pitch is None:
            out["strokes"].append([round(at, 4), _drum(note, frame, staff, drum), level, p])
        else:
            out["notes"].append([round(at, 4), round(long, 4), pitch, level, p])

    for k, grace in enumerate(slot.graces):
        if grace.find("chord") is None:
            at = max(0.0, begin - 0.07 * (len(slot.graces) - k))
            one(grace, at, 0.07, max(8, loud - 14))
    rolled = next((t for note in slot.notes for t in note.iterfind("notations/ornaments/tremolo")), None)
    trill = any(note.find(f"notations/ornaments/{tag}") is not None for note in slot.notes for tag in ("trill-mark", "shake"))
    if rolled is not None and rolled.get("type", "single") == "single" or trill:
        strokes = edits._int(rolled.text, 3) or 3 if rolled is not None else 3
        # as many as the strokes mean, and a roll where that is too many to count
        rate = min(speed / 60 * 2 ** (strokes + (1 if (slot.notes[0].findtext("type") or "") == "eighth" and strokes < 3 else 0)), 15.0)
        rate = 13.0 if strokes >= 3 or trill else max(rate, 2.0)
        times = max(1, round(length * rate))
        tied = any(t.get("type") == "stop" for n in slot.notes for t in n.findall("tie"))
        for k in range(times):
            for note in slot.notes:
                at, long = begin + k * length / times, length / times
                level = loud if k == 0 and not tied else max(8, loud - 12)
                if trill and k % 2 and _pitch(note, shift) is not None and not percussion:
                    out["notes"].append([round(at, 4), round(long, 4), _pitch(note, shift) + 2, level, p])
                else:
                    one(note, at, long, level)
        return
    arpeggio = any(note.find("notations/arpeggiate") is not None for note in slot.notes)
    for k, note in enumerate(slot.notes):
        kinds = {t.get("type") for t in note.findall("tie")}
        pitch = None if percussion or note.find("unpitched") is not None else _pitch(note, shift)
        key = (staff, pitch if pitch is not None else edits._position(note))
        if "stop" in kinds and key in ties:
            held = ties[key] if "start" in kinds else ties.pop(key)
            if held and abs(held[0] + held[1] - begin) < 0.2:
                held[1] = round(end - held[0], 4)
            if held is not None:
                continue
        at = begin + (0.035 * k if arpeggio else 0)
        before = len(out["notes"])
        one(note, at, length, loud)
        if "start" in kinds:
            # a stroke does not sound on: a tied one is struck once
            ties[key] = out["notes"][-1] if len(out["notes"]) > before else []
        else:
            ties.pop(key, None)
