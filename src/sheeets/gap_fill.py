"""A gap the first engine left in a bar, filled from its own second reading.

Where Copisteria's detector finds no box for a head or a rest, its reading
still places the notes after it at their beats, and its file says so with a
`<forward>`: that much of the voice was not read.  Copisteria reads every
page a second time with its other detector (`two_engines.read_again`), and
that detector often has the box the first one lacked.

A gap is filled where all of this holds, on one staff:

*   the file's bar is one voice on that staff: no `<backup>`, no other
    staff's notes, at least one `<forward>` on it, and at least one note or
    rest besides: a bar with nothing read in it is left to `repeat_signs`
    (a bar-repeat sign the first detector missed is such a bar, and the
    second reading writes it out without saying it is one), and so is a bar
    Copisteria wrote out from a sign it kept (`repeat_signs.written_out`):
    its notes are a copy of the bar before, not a reading, and where that
    bar is filled `repeat_signs.follow` says the copy is stale;
*   the second reading's bar it is paired with (`notes.pair_bars`) is one
    voice too, and stands under the same clef, key and time;
*   the second reading holds every note and rest of the file's bar, at the
    same beat, of the same length, on the same line or pitch, tied alike;
*   what it holds besides lies inside the gaps and covers each one exactly,
    from its first beat to its last, nothing over its edges.

A bar of several voices is filled the same way (`runs`, 2027-01-02): a gap
is then a `<forward>` of one voice, and the other voice may sound over it.
Each thing the second reading holds besides has to lie in the gap of one
voice only, and the gaps it lies in are covered exactly; a voice that begins
late keeps its `<forward>`.

Then the `<forward>` is replaced by those notes and rests, copied from the
second reading, and nothing else in the bar is touched (its words, dynamics
and marks stay).  Each bar so filled is a resolved `second-reading-differs`
doubt saying what was put in.

Measured on 57 drawn percussion pieces made image-only and read as scans,
against each piece's own drawing (2026-12-10, `NOTES.md`, "The scan
campaign, round s3"): a one-voice bar with a gap agreed with the drawing 0
times in 313.  Filled this way: 154 bars the drawing judges, 142 then agree
(101 of 112 filled with notes, 41 of 42 with rests), none that agreed before
was touched; on the same pictures blurred and grained, 45 of 48.  The ones
still different differ mostly for something else (a clef or time signature
in force, an accidental); one bar the reading already held five notes too
many in took one more.  On the engraved percussion sets, against their keys:
clean 70 bars better, photocopied 67, none worse.

Pure functions over trees; the caller has both readings.
"""

from __future__ import annotations

import copy
from collections import Counter
from fractions import Fraction
from xml.etree import ElementTree as ET

from . import frame
from . import notes as notes_mod
from .recognize.movements import _common_divisions, _rescale

KIND = "second-reading-differs"
RESOLVED = "the gap filled from copisteria's second reading"


def _divisions_in_force(part: ET.Element) -> list[int]:
    out, held = [], 1
    for measure in part.findall("measure"):
        text = (measure.findtext("attributes/divisions") or "").strip()
        if text.isdigit() and int(text) > 0:
            held = int(text)
        out.append(held)
    return out


def one_voice(measure: ET.Element, staff: int, divisions: int
              ) -> tuple[list[tuple[Fraction, Fraction, ET.Element]], list[tuple[Fraction, ET.Element]]] | None:
    """([(start, length, forward)], [(onset, note)]) of a bar that is one
    voice on `staff`, in quarters; None where it has a backup or another
    staff's notes.  Chord notes and grace notes come with their onset."""
    cursor, gaps, notes = Fraction(0), [], []
    for child in measure:
        if child.tag == "attributes":
            text = (child.findtext("divisions") or "").strip()
            if text.isdigit() and int(text) > 0:
                divisions = int(text)
        elif child.tag == "backup":
            return None
        elif child.tag in ("forward", "note"):
            if (child.findtext("staff") or "1").strip() != str(staff):
                return None
            length = Fraction(frame._ticks(child), divisions)
            if child.tag == "forward":
                gaps.append((cursor, length, child))
                cursor += length
                continue
            if child.find("chord") is not None or child.find("grace") is not None:
                notes.append((notes[-1][0] if notes else cursor, child))
                continue
            notes.append((cursor, child))
            cursor += length
    return gaps, notes


def runs(measure: ET.Element, staff: int, divisions: int
         ) -> list[tuple[str, list[tuple[Fraction, Fraction, ET.Element]], list[tuple[Fraction, ET.Element]]]] | None:
    """(voice, gaps, notes) of each voice of a bar, gaps and notes as
    `one_voice` has them; None where a voice comes twice, two voices stand in
    one run, or another staff has notes here."""
    cursor, out = Fraction(0), []
    now: tuple[set, list, list] = (set(), [], [])
    for child in measure:
        if child.tag == "attributes":
            text = (child.findtext("divisions") or "").strip()
            if text.isdigit() and int(text) > 0:
                divisions = int(text)
        if child.tag not in ("note", "forward", "backup"):
            continue
        length = Fraction(frame._ticks(child), divisions)
        if child.tag == "backup":
            out.append(now)
            now = (set(), [], [])
            cursor -= length
            continue
        if (child.findtext("staff") or "1").strip() != str(staff):
            return None
        if child.tag == "forward":
            now[1].append((cursor, length, child))
            cursor += length
            continue
        now[0].add((child.findtext("voice") or "1").strip())
        if child.find("chord") is not None or child.find("grace") is not None:
            now[2].append((now[2][-1][0] if now[2] else cursor, child))
            continue
        now[2].append((cursor, child))
        cursor += length
    out.append(now)
    out = [run for run in out if run[2]]
    named = [voice for voices, _gaps, _notes in out for voice in voices]
    if not out or len(named) != len(out) or len(set(named)) != len(named):
        return None
    return [(next(iter(voices)), gaps, notes) for voices, gaps, notes in out]


def _all(measure: ET.Element, staff: int, divisions: int) -> list[tuple[Fraction, ET.Element]]:
    """(onset, note) of every note of a staff in a bar, whatever its voice."""
    cursor, out = Fraction(0), []
    for child in measure:
        if child.tag == "attributes":
            text = (child.findtext("divisions") or "").strip()
            if text.isdigit() and int(text) > 0:
                divisions = int(text)
        if child.tag not in ("note", "forward", "backup"):
            continue
        length = Fraction(frame._ticks(child), divisions)
        if child.tag == "backup":
            cursor -= length
            continue
        late = child.tag == "note" and (child.find("chord") is not None or child.find("grace") is not None)
        if child.tag == "note" and (child.findtext("staff") or "1").strip() == str(staff):
            out.append((out[-1][0] if late and out else cursor, child))
        if not late:
            cursor += length
    return out


def _in_one_voice(voices, put: list[notes_mod.Event]) -> list[tuple[int, Fraction, Fraction, ET.Element]] | None:
    """(which voice, start, length, forward) of the gaps `put` fills, each of
    its events inside the gap of one voice only and each gap filled exactly."""
    gaps = [(k, *gap) for k, (_voice, held, _notes) in enumerate(voices) for gap in held]
    used = set()
    for event in put:
        over = [n for n, (_k, start, length, _f) in enumerate(gaps)
                if start < event.onset + event.duration and event.onset < start + length]
        if len(over) != 1:
            return None
        used.update(over)
    filled = [gaps[n] for n in sorted(used)]
    return filled if _fits([(start, length) for _k, start, length, _f in filled], put) else None


def _key(event: notes_mod.Event) -> tuple:
    return (event.onset, event.duration, event.pitch, event.tied)


def _same(event: notes_mod.Event) -> tuple:
    return (event.onset, event.duration, event.pitch)


def _fits(gaps: list[tuple[Fraction, Fraction]], extra: list[notes_mod.Event]) -> bool:
    """Whether `extra` lies inside the gaps and covers each exactly."""
    spans: dict[int, set] = {}
    for e in extra:
        k = next((k for k, (start, length) in enumerate(gaps)
                  if start <= e.onset and e.onset + e.duration <= start + length), None)
        if k is None:
            return False
        spans.setdefault(k, set()).add((e.onset, e.duration))
    for k, (start, length) in enumerate(gaps):
        at = start
        for onset, duration in sorted(spans.get(k, ())):
            if onset != at:
                return False
            at = onset + duration
        if at != start + length:
            return False
    return True


def found(tree: ET.ElementTree, again: ET.ElementTree, skip=frozenset()
          ) -> list[tuple[str, int, int, int, list[notes_mod.Event]]]:
    """(part id, staff number, measure index in `tree`, measure index in
    `again`, the events put in) of every bar whose gaps the second reading
    fills, by the rule in the module's docstring.  A bar in `skip` (part id,
    staff number, measure index) is left: a bar written out from a sign."""
    mine, twice = notes_mod.staves(tree), notes_mod.staves(again)
    if not mine or len(mine) != len(twice) or any(
            (a.part, a.number) != (b.part, b.number) for a, b in zip(mine, twice)):
        return []
    a, b = [s.bars for s in mine], [s.bars for s in twice]
    to = {i: j for i, j in notes_mod.pair_bars(a, b) if i is not None and j is not None}
    parts = {p.get("id"): p for p in tree.getroot().findall("part")}
    theirs = {p.get("id"): p for p in again.getroot().findall("part")}
    out = []
    for s, staff in enumerate(mine):
        part, other = parts.get(staff.part), theirs.get(staff.part)
        if part is None or other is None:
            continue
        measures, others = part.findall("measure"), other.findall("measure")
        held, held_other = _divisions_in_force(part), _divisions_in_force(other)
        for i, bar in enumerate(staff.bars):
            j = to.get(i)
            if j is None or j >= len(b[s]) or (staff.part, staff.number, bar.source) in skip:
                continue
            there = b[s][j]
            if not (0 <= bar.source < len(measures) and 0 <= there.source < len(others)):
                continue
            mine_read = one_voice(measures[bar.source], staff.number, held[bar.source])
            voices = runs(measures[bar.source], staff.number, held[bar.source]) if mine_read is None else None
            if not (mine_read and mine_read[0]) and not any(gaps for _v, gaps, _n in voices or ()):
                continue
            theirs_read = one_voice(others[there.source], staff.number, held_other[there.source])
            if voices is None and (theirs_read is None or theirs_read[0]):
                continue
            if (bar.clef, bar.key or 0, bar.time) != (there.clef, there.key or 0, there.time):
                continue
            heard = [e for e in bar.events if not e.grace]
            extra = [e for e in there.events if not e.grace]
            if voices is not None:
                # Only notes: a rest printed once stands for both voices, and the
                # second reading gives it to each (28 of 30 rests looked at).
                heard = [e for e in heard if e.pitch != "rest"]
                extra = [e for e in extra if e.pitch != "rest"]
            wrote = Counter(map(_same if voices is not None else _key, heard))
            if not wrote:
                continue
            left, put = wrote.copy(), []
            for e in extra:
                key = (_same if voices is not None else _key)(e)
                if left[key] > 0:
                    left[key] -= 1
                else:
                    put.append(e)
            if +left or not put:
                continue
            if voices is not None:
                if not _in_one_voice(voices, put):
                    continue
            elif not _fits([(start, length) for start, length, _f in mine_read[0]], put):
                continue
            out.append((staff.part, staff.number, bar.source, there.source, put))
    return out


def fill(tree: ET.ElementTree, again: ET.ElementTree, skip=frozenset()
         ) -> list[tuple[str, int, int, list[notes_mod.Event]]]:
    """Fill every gap `found` gives, in place: each `<forward>` of the bar
    replaced by the second reading's notes and rests over its beats.
    Returns (part id, staff number, measure index, events put in) per bar."""
    todo = found(tree, again, skip)
    if not todo:
        return []
    source = again
    if not _exact(tree, again, todo):
        # A note of the second reading has no whole length in the file's
        # divisions (a triplet in a file of plain quarters): both are restated
        # in one, as `decisions.move_bar` does.
        source = copy.deepcopy(again)
        target = _common_divisions([tree.getroot(), source.getroot()])
        for part in tree.getroot().findall("part"):
            _rescale(part, target)
        for part in source.getroot().findall("part"):
            _rescale(part, target)
    parts = {p.get("id"): p for p in tree.getroot().findall("part")}
    theirs = {p.get("id"): p for p in source.getroot().findall("part")}
    held = {k: _divisions_in_force(p) for k, p in parts.items()}
    held_other = {k: _divisions_in_force(p) for k, p in theirs.items()}
    done = []
    for part_id, number, index, other_index, put in todo:
        measure = parts[part_id].findall("measure")[index]
        other = theirs[part_id].findall("measure")[other_index]
        mine = one_voice(measure, number, held[part_id][index])
        there = one_voice(other, number, held_other[part_id][other_index])
        if mine is None:
            if _fill_voice(measure, other, number, held[part_id][index], held_other[part_id][other_index], put):
                done.append((part_id, number, index, put))
            continue
        if there is None:
            continue
        ratio = Fraction(held[part_id][index], held_other[part_id][other_index])
        for start, length, forward in mine[0]:
            inside = [_restated(note, ratio) for onset, note in there[1]
                      if start <= onset < start + length]
            position = list(measure).index(forward)
            measure.remove(forward)
            for k, note in enumerate(inside):
                measure.insert(position + k, note)
        done.append((part_id, number, index, put))
    return done


def _fill_voice(measure: ET.Element, other: ET.Element, staff: int, mine: int, theirs: int,
                put: list[notes_mod.Event]) -> bool:
    """`put` written into the gaps of the one voice each belongs to, from the
    second reading's own notes; False, and nothing done, where one of them is
    not found there by itself."""
    voices = runs(measure, staff, mine)
    gaps = _in_one_voice(voices, put) if voices else None
    if not gaps:
        return False
    wanted = Counter((e.onset, e.duration, e.pitch) for e in put)
    ratio = Fraction(mine, theirs)
    made: list[list[ET.Element]] = [[] for _ in gaps]
    for onset, note in _all(other, staff, theirs):
        if note.find("grace") is not None:
            continue
        key = (onset, Fraction(frame._ticks(note), theirs), notes_mod._pitch(note))
        if not wanted[key]:
            continue
        wanted[key] -= 1
        n = next(n for n, (_k, start, length, _f) in enumerate(gaps) if start <= onset < start + length)
        fresh = _restated(note, ratio)
        at = made[n][-1] if made[n] else None
        chord = fresh.find("chord")
        if chord is not None and (at is None or at.get("onset") != str(onset)):
            fresh.remove(chord)                  # its own first note is one the file has
        elif chord is None and at is not None and at.get("onset") == str(onset):
            return False                         # two voices of the second reading in one gap
        fresh.set("onset", str(onset))
        named = fresh.find("voice")
        if named is not None:
            named.text = voices[gaps[n][0]][0]
        made[n].append(fresh)
    if +wanted:
        return False
    for (_k, _start, _length, forward), fresh in zip(gaps, made):
        position = list(measure).index(forward)
        measure.remove(forward)
        for k, note in enumerate(fresh):
            note.attrib.pop("onset")
            measure.insert(position + k, note)
    return True


def _exact(tree: ET.ElementTree, again: ET.ElementTree, todo) -> bool:
    """Whether every note to be put in has a whole duration in the divisions
    the file has in force at its bar."""
    parts = {p.get("id"): p for p in tree.getroot().findall("part")}
    theirs = {p.get("id"): p for p in again.getroot().findall("part")}
    for part_id, number, index, other_index, _put in todo:
        mine_held = _divisions_in_force(parts[part_id])[index]
        their_held = _divisions_in_force(theirs[part_id])[other_index]
        bar = theirs[part_id].findall("measure")[other_index]
        there = one_voice(bar, number, their_held)
        notes = there[1] if there else _all(bar, number, their_held)
        for _onset, note in notes:
            if (frame._ticks(note) * mine_held) % their_held:
                return False
    return True


def _restated(note: ET.Element, ratio: Fraction) -> ET.Element:
    """A copy of `note` with its duration in the file's divisions."""
    fresh = copy.deepcopy(note)
    node = fresh.find("duration")
    if node is not None and ratio != 1:
        node.text = str(int(frame._ticks(note) * ratio))
    return fresh


def resolve(doubts: list, tree: ET.ElementTree, done, make, number) -> None:
    """Say each filled bar in `doubts`: an open `second-reading-differs` on it
    is resolved, or one is added resolved.  `make(kind, detail, part=, measure=)`
    builds a doubt and `number(tree, doubts)` numbers new ones."""
    from .transcribe import _describe

    fresh = []
    for part_id, staff, index, put in done:
        detail = (f"copisteria left part of this bar unread (nothing written where "
                  f"{_describe(put)} stand in its second reading); its second reading, with "
                  "its other detector, holds every note and rest of the bar as the first did "
                  "and those as well, and the reading holds them")
        hosts = [d for d in doubts if d.kind == KIND and d.part == part_id
                 and d.measure == index and not d.resolved]
        if hosts:
            for host in hosts:
                host.detail = f"{detail}.  Listed before: {host.detail}"
                host.resolved = RESOLVED
                host.suggestions = []
            continue
        doubt = make(KIND, detail, part=part_id, measure=index)
        doubt.resolved = RESOLVED
        doubt.reread_differs = True
        fresh.append(doubt)
    if fresh:
        number(tree, fresh)
        doubts.extend(fresh)
