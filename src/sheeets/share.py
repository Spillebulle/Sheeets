"""One player's share of a part: some of the instruments that stand on one
staff, still on that staff, with rests where only the others play.

`rows` says what there is to choose from and `only` makes the part.  A note
left out wrongly is the worst fault there is here, since the player never
learns of it.  So:

* a row is an instrument only where the page itself says so: one name stands
  over the staff and the notes under it are on one place (of a set, on no
  more than the set has), the part is that instrument's, its notes have
  pitches, or the file names the instrument of each note.  Everywhere else a
  row is a place on the staff and a notehead, called that, with what
  `sounding` takes it for beside it as a guess;
* a row of a place never reaches over a change of instrument: the third space
  is the snare drum until "To Toms", and after it another row;
* `only` is told what to leave out, and what it is not told stays;
* the notes kept and the notes left out are counted, and are all there were.

A bar nothing is taken out of stays as it is, to the last element.  In the
others the rests that were printed stay, and only the new holes are filled.
How players divide a part and how what is left looks is the musician's word
(2027-01-01, NOTES "Some of the instruments on one staff").

Pure functions over a tree.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field, replace
from fractions import Fraction
from typing import Iterable, Mapping, Sequence
from xml.etree import ElementTree as ET

from . import edits, front_matter, instruments, signs, sounding, streams, texts

ZERO = Fraction(0)
_CROSSED = ("x", "circle-x", "cross")
_HEADS = {"x": "crossed heads", "diamond": "diamond heads", "triangle": "triangular heads", "inverted triangle": "triangular heads, point down",
          "slash": "slashes", "circled": "heads in a ring", "normal": ""}
# A recording `sounding` plays a stroke with, and whose it is.
_WHOSE = {**{one: key for key, those in sounding._SETS.items() for one in those}, "kitsnare": "snare", "kitcross": "snare", "cross": "snare", "rim": "snare",
          "kitrim": "snare", "snareoff": "snare", "softsnare": "snare", "kick": "bass", "kitfloor": "tom", "kittom": "tom", "kitmidtom": "tom", "kithightom": "tom",
          "softtom": "tom", "blocks": "wood", **{f"block{n}": "wood" for n in range(1, 6)}, "openhat": "hat", "pedal": "hat", "ridebell": "ride",
          "triangleshut": "triangle", "congashut": "conga", "cymbalstick": "suspended"}


class Refused(edits.Refused):
    pass


@dataclass
class Row:
    """One thing a player can take or leave."""
    key: str
    instrument: str | None                  # said by the page: a key of `instruments`, or a pitched sound's name
    perhaps: str | None = None              # where the page does not say: what it is played as
    where: str = ""                         # "third space, crossed heads"; empty for an instrument
    under: str = ""                         # the words over the staff it stands under
    staff: int = 1
    bars: list[int] = field(default_factory=list)   # those it plays in, ascending, each once
    notes: int = 0
    missed: list[dict] = field(default_factory=list)   # {"measure", "text"}: a change that may stand there and was not understood
    place: int | None = None                # of a place on the staff: steps over its bottom line, its notehead and the staff's lines
    head: str = "normal"
    lines: int = 5
    kit: bool = False                       # under a drum kit's name, or of a part that is one


@dataclass
class Hand:
    """What one note is."""
    key: str | None                         # its row; None: a cue, which is another player's music
    bar: int
    stretch: int


@dataclass
class _Stretch:
    """From one naming to the next that names something else."""
    asked: sounding.Asked
    by: list[ET.Element]                    # its texts: the first, and those that say the same again
    first: int                              # the bar it begins in
    places: dict = field(default_factory=dict)      # {staff: {(place, head)}}


def named(key: str) -> str:
    one = instruments.BY_KEY.get(key)
    return one.name if one else key[:1].upper() + key[1:]


def place_said(place: int | None, head: str, lines: int) -> str:
    """A place on the staff in words, `place` in steps over its bottom line."""
    if place is None:
        said = "no place on the staff"
    elif lines < 5:
        said = "on the line" if place == 0 else "above the line" if place > 0 else "below the line"
    elif 0 <= place <= 8:
        said = (("bottom line", "second line", "middle line", "fourth line", "top line")[place // 2] if place % 2 == 0
                else ("lowest space", "second space", "third space", "top space")[place // 2])
    elif place in (9, -1):
        said = "just above the staff" if place > 0 else "just below the staff"
    else:
        far = (place - 8) // 2 if place > 0 else -place // 2
        on = place % 2 == 0
        count = {1: "first", 2: "second", 3: "third"}.get(far, f"{far}th")
        said = f"{'on' if on else 'above' if place > 0 else 'below'} the {count} ledger line {'above' if place > 0 else 'below'}"
    how = _HEADS.get(head, f"{head} heads")
    return f"{said}, {how}" if how else said


def _head(note: ET.Element) -> str:
    head = (note.findtext("notehead") or "normal").strip() or "normal"
    return "x" if head in _CROSSED else head


def _of_staff(note: ET.Element, otherwise: int) -> int:
    """A note's own staff: in a chord over two staves each note has its own."""
    return edits._int(note.findtext("staff"), otherwise) or otherwise


class _Part:
    """A part read through once: its bars, what is asked for where, and which row each note is."""

    def __init__(self, tree: ET.ElementTree, part: ET.Element):
        root = tree.getroot()
        self.part = part
        self.measures = part.findall("measure")
        self.every = list(part.iter("note"))    # held, as a note is known here by `id`: one let go would lend its to a new rest
        listed = root.find(f"part-list/score-part[@id='{part.get('id')}']")
        name = " ".join(((listed.findtext("part-name") if listed is not None else "") or "").split())
        self.name, name = name, sounding._player(name, front_matter.plays(listed))
        self.full = name
        self.frames = edits.frames(part)
        self.bars = [streams.read(m, f) for m, f in zip(self.measures, self.frames)]
        given = sounding._given(listed, name)
        self.ids = {one.get("id"): (one.findtext("instrument-name") or "").strip() for one in listed.findall("score-instrument")} if listed is not None else {}
        kit = ("kit",) if not given and not sounding._named(name) and sounding._is_kit(part, self.frames) else ()
        told = sounding._told(listed)
        given = {**given, **told}
        self.kit = bool(kit)
        self.guessed = {key for key in told if key.startswith(sounding.HELD)}     # written by `only` to hold a sound, not said by a page
        self.struck: set[int] = set()
        self.exact: dict[int, tuple] = {}   # by note: the recording it is played with, and how far off it
        self.asked = sounding._asked(part, self.frames, self.bars, name)
        self.coming = sounding._announced(self.bars)
        uses = sounding._uses(self.bars, self.asked)
        self.stretches: list[_Stretch] = []
        self.hands: dict[int, Hand] = {}
        self.rows: dict[str, Row] = {}
        of_turn: dict[int, int] = {}
        found = []                          # (note, bar, stretch, staff, place, head, lines, kind, what)
        for k, bar in enumerate(self.bars):
            for _, now in self.asked[k]:
                if now.turn not in of_turn:
                    last = self.stretches[-1] if self.stretches else None
                    if last and now.by is not None and (last.asked.drums, last.asked.pitched, last.asked.only) == (now.drums, now.pitched, now.only):
                        last.by.append(now.by)
                    else:
                        self.stretches.append(_Stretch(now, [now.by] if now.by is not None else [], k))
                    of_turn[now.turn] = len(self.stretches) - 1
            for (_voice, slot_staff), slots in bar.voices.items():
                for slot in slots:
                    for note in (*slot.graces, *slot.notes):
                        if note.find("rest") is not None:
                            continue        # (a chord that begins with a rest was read once)
                        staff = _of_staff(note, slot_staff)
                        if sounding._is_cue(note):
                            self.hands[id(note)] = Hand(None, k, of_turn[sounding._at(self.asked[k], slot.at).turn])
                            continue
                        now = sounding._in_hand(sounding._at(self.asked[k], slot.at), note, staff, uses)
                        found.append((note, k, of_turn[now.turn], staff, *self._what(note, k, now, staff, kit, given, uses)))
        found = self._in_bass_clef(found)
        for note, k, at, staff, kind, place, head, lines, what in found:
            if kind == "place":
                self.stretches[at].places.setdefault(staff, set()).add((place, head))
        for note, k, at, staff, kind, place, head, lines, what in found:
            row = self._row(at, staff, kind, place, head, lines, what)
            self.hands[id(note)] = Hand(row.key, k, at)
            row.notes += 1
            if not row.bars or row.bars[-1] != k:
                row.bars.append(k)
        for row in self.rows.values():
            row.bars = sorted(set(row.bars))

    def _in_bass_clef(self, found: list) -> list:
        """An old "Drums" part stands in the bass clef with no clef of its own
        for drums: A2 is the first space, a bass drum, and E3 the third, a
        snare drum.  Known by few places, no key and no accidental where no
        instrument with pitches is named; timpani are spread over more."""
        seen: dict[tuple[int, int], set | None] = {}
        for note, k, at, staff, kind, place, head, lines, what in found:
            if kind != "pitch" or what is not None:
                continue
            frame = self.frames[k]
            plain = (frame.clefs.get(staff) or ("G",))[0] == "F" and not frame.keys.get(staff) and note.find("accidental") is None
            held = seen.setdefault((at, staff), set())
            if held is not None:
                held.add(edits._position(note))
                if not plain or len(held) > 4:
                    seen[at, staff] = None
        out = []
        for one in found:
            note, k, at, staff, kind, place, head, lines, what = one
            if kind == "pitch" and what is None and seen.get((at, staff)):
                place = edits._position(note) - sounding._bottom(self.frames[k].clefs[staff])
                shape = (note.findtext("notehead") or "normal").strip()
                one = (note, k, at, staff, "place", place, head if head != "normal" else _head(note), lines,
                       sounding._stroke((), place, shape, lines, set(), (), ())[0])
            out.append(one)
        return out

    def _what(self, note, k, now, staff, kit, given, uses) -> tuple:
        """(kind, place, head, lines, what): a note as `sounding._play` takes it, and how that is known."""
        frame = self.frames[k]
        clef = frame.clefs.get(staff) or ("G", 2, 0)
        percussion, lines, head = clef[0] == "percussion", frame.lines.get(staff, 5), _head(note)
        held = given.get(note.find("instrument").get("id")) if note.find("instrument") is not None else None
        struck = not percussion and note.find("pitch") is not None and (
            sounding._on_drums(now, note, staff, uses) or bool(held) and note.find("instrument").get("id") in self.guessed)
        if struck:
            self.struck.add(id(note))
        if not percussion and not struck and note.find("unpitched") is None:
            self.exact[id(note)] = (now.pitched, now.shift)
            return "pitch", None, "normal", lines, now.pitched
        which = note.find("instrument")
        if held:
            self.exact[id(note)] = (held, 0)
        if held and which.get("id") not in self.guessed:
            return "file", None, which.get("id"), lines, given[which.get("id")]
        at = edits._position(note)
        if at is not None and struck:
            at += 30 - sounding._bottom(clef)
        place = None if at is None else at - 30
        shape = (note.findtext("notehead") or "normal").strip()
        seen = 4 if place is None else place
        drum = now.drums if struck else sounding._whose(now, kit, seen, shape, lines, staff, uses)
        if not held:
            used = tuple(sorted({a - sounding._bottom(clef) for a, _ in uses.pitches[(now.turn, staff, False)]})) if struck else uses.places.get((drum, staff), ())
            if drum == ("tom",) and not now.whole:
                used = tuple(a for a in used if sounding._kit(a, "normal") in sounding._TOMS)
            hand = {n.tag for group in note.iterfind("notations/technical") for n in group}
            self.exact[id(note)] = sounding._stroke(drum, seen, shape, lines, hand, now.ways, used)
        return "place", place, head, lines, held or sounding._stroke(drum, seen, shape, lines, set(), (), ())[0]

    @staticmethod
    def _each_its_own(drums: tuple[str, ...], spots: set) -> dict | None:
        """Several names and as many places, each the usual one of just one of
        them ("Snare & Crash"): then the page has said which is which."""
        if len(drums) < 2 or len(spots) != len(drums) or None in spots:
            return None
        out = {}
        for spot in spots:
            fits = [d for d in drums if sounding._kit(spot, "normal") in sounding._HOME.get(d, ()) or d in sounding._CYMBALS and sounding._kit(spot, "x") in sounding._HOME.get(d, ())
                    or d in sounding._HANGING and sounding._kit(spot, "normal") == "kithightom"]
            if len(fits) != 1:
                return None
            out[spot] = fits[0]
        return out if len(set(out.values())) == len(drums) else None

    def _row(self, at: int, staff: int, kind: str, place, head: str, lines: int, what) -> Row:
        stretch = self.stretches[at]
        now, under = stretch.asked, texts.spelled(stretch.by[0]) if stretch.by else self.full
        if kind == "file":
            key, made = f"file:{head}", Row("", what, None, "", self.ids.get(head, ""), staff)
        elif kind == "pitch":
            if what and not now.only:
                key, made = f"is:{what}", Row("", what, None, "", under, staff)
            else:                           # a drum was named last, or nothing ever was
                key, made = f"pitch:{at}", Row("", None, what, "notes with pitches", under, staff)
        else:
            drums = tuple(d for d in now.drums if d != "kit")
            places = stretch.places[staff]
            room = max(1, len(sounding._SETS.get(drums[0], ())) if len(drums) == 1 else 1)
            # (slashes are "go on like that", on no instrument's place)
            spots, heads = {at_ for at_, h in places if h != "slash"}, {h for _, h in places if h != "slash"}
            if head == "slash":
                drums = drums if len(places) == 1 else ()
                heads = {head}
            if len(drums) == 1 and (len(spots) == 1 or len(heads) == 1 and len(spots) <= room or head == "slash"):
                key, made = f"is:{drums[0]}", Row("", drums[0], None, "", under, staff)
            elif (mine := self._each_its_own(drums, spots)) and len(heads) == 1:
                key, made = f"is:{mine[place]}", Row("", mine[place], None, "", under, staff)
            else:
                key = f"at:{at}:{staff}:{place}:{head}"
                made = Row("", None, _WHOSE.get(what, what), place_said(place, head, lines), under, staff)
                made.place, made.head, made.lines = place, head, lines
        made.key = key
        row = self.rows.setdefault(key, made)
        row.kit = row.kit or kind == "place" and ("kit" in now.drums or self.kit and not now.drums)
        return row


def _part(tree: ET.ElementTree, part_id: str) -> ET.Element:
    part = next((p for p in tree.getroot().findall("part") if p.get("id") == part_id), None)
    if part is None:
        raise Refused("There is no such part.")
    return part


def _changes_missed(read: _Part, doubts: Iterable[Mapping]) -> list[tuple[int, int, str]]:
    """(stretch, bar, words): texts that may name an instrument and were not understood as one."""
    found: dict[tuple[int, str], None] = {}
    for doubt in doubts:
        if doubt.get("kind") == "instrument" and not doubt.get("resolved") and doubt.get("part") in (None, read.part.get("id")) \
                and isinstance(doubt.get("measure"), int) and doubt.get("written") is False:
            found[doubt["measure"], str(doubt.get("text") or "")] = None
    for k, measure in enumerate(read.measures):
        for node in texts.of_bar(measure):
            said = texts.spelled(node)
            if texts.kind_of(node) in ("instrument", "expression") and not texts.instrument_of(node) and instruments.asks_for(said) \
                    and not instruments.in_text(said) and not instruments.ways_in(said) and not instruments.is_any(said) and "coda" not in said.lower():
                found[k, said] = None
    out = []
    for k, said in sorted(found):
        at = max((n for n, one in enumerate(read.stretches) if one.first <= k), default=0)
        out.append((at, k, said))
    return out


def rows(tree: ET.ElementTree, part_id: str, doubts: Iterable[Mapping] = ()) -> list[Row]:
    """What there is to choose from, the instruments the page names first, then
    by where each begins.  A part that is one thing has one row."""
    read = _Part(tree, _part(tree, part_id))
    for at, k, said in _changes_missed(read, doubts):
        end = read.stretches[at + 1].first if at + 1 < len(read.stretches) else len(read.measures)
        mine = {h.key for h in read.hands.values() if h.stretch == at and k <= h.bar <= end}
        for key in mine - {None}:
            read.rows[key].missed.append({"measure": k, "text": said})
    return sorted(read.rows.values(), key=lambda r: (r.instrument is None, r.bars[0], r.key))


def may_choose(tree: ET.ElementTree, part_id: str) -> bool:
    """Whether a part can have more than one row, without reading it through:
    drums, or more than one instrument named over its staff."""
    part = _part(tree, part_id)
    if part.find(".//unpitched") is not None or any((c.text or "").strip() == "percussion" for c in part.iterfind("measure/attributes/clef/sign")):
        return True
    listed = tree.getroot().find(f"part-list/score-part[@id='{part_id}']")
    said = set(instruments.in_text((listed.findtext("part-name") if listed is not None else "") or ""))
    for measure in part.findall("measure"):
        for node in texts.of_bar(measure):
            said |= set(instruments.in_text(texts.instrument_of(node) or texts.spelled(node)))
    return len(said) > 1 or "kit" in said


# ------------------------------------------------------------ taking some out


@dataclass
class Made:
    tree: ET.ElementTree
    kept: int                               # noteheads, graces among them
    left: int
    cues: int                               # of those kept: another player's
    emptied: list[int] = field(default_factory=list)    # bars that had notes and have none
    touched: list[int] = field(default_factory=list)    # bars something was taken out of
    struck: set[int] = field(default_factory=set)       # notes written with a pitch that are strokes on a drum
    said: list[dict] = field(default_factory=list)      # {"measure", "detail"}: what a person should look at
    holes: set[int] = field(default_factory=set)        # bars with a place where nothing was read, not a note and not a rest


def only(tree: ET.ElementTree, part_id: str, leave: Iterable[str]) -> Made:
    """The part without these rows.  A row nobody spoke of stays.

    Every note kept sounds as it did.  What a note is played as depends on the
    names before it and the places beside it, so where taking those away would
    change it the names that were only repeated stay after all, and a note that
    is still taken for something else is told what it is (`<instrument>`)."""
    leave = set(leave)
    made, other = _only(tree, part_id, leave, False)
    if other:
        made, other = _only(tree, part_id, leave, True)
    hold: set[int] = set()
    while any(at not in hold for _, _, ats in other for at in ats):
        hold |= {at for _, _, ats in other for at in ats}
        made, other = _only(tree, part_id, leave, True, hold)
    if other:
        _told(made.tree, part_id, [(note, sound) for note, sound, _ in other], made.struck)
    return made


def _told(tree: ET.ElementTree, part_id: str, notes: list[tuple[ET.Element, tuple]], struck: set[int]) -> None:
    listed = tree.getroot().find(f"part-list/score-part[@id='{part_id}']")
    if listed is None:
        return
    have = {one.get("id") for one in listed.findall("score-instrument")}
    for note, (sound, _off) in notes:
        if not sound or note.find("pitch") is not None and id(note) not in struck:
            continue
        key = f"{sounding.HELD}{part_id}-{sound}"
        if key not in have:
            have.add(key)
            one = ET.Element("score-instrument", id=key)
            # (named as the part is: a name of its own would be one of the player's instruments, `front_matter.plays`)
            ET.SubElement(one, "instrument-name").text = (listed.findtext("part-name") or "").strip() or part_id
            ET.SubElement(one, "instrument-sound").text = texts.SOUND + sound
            after = [n for n, child in enumerate(listed) if child.tag in ("part-name", "part-name-display", "part-abbreviation", "part-abbreviation-display", "group",
                                                                          "score-instrument", "identification", "part-link")]
            listed.insert(after[-1] + 1 if after else 0, one)
        edits._drop(note, "instrument")
        edits._place(note, ET.Element("instrument", id=key))


def _only(tree: ET.ElementTree, part_id: str, leave: set[str], repeated: bool, hold: set[int] = frozenset()) -> tuple[Made, list]:
    """One way of it, and the notes that would sound otherwise: each with what
    it should be and, where only a name over the staff can tell, the stretches whose names would.  `hold`: whose names stay."""
    made = ET.ElementTree(copy.deepcopy(tree.getroot()))
    part = _part(made, part_id)
    read = _Part(made, part)
    unknown = leave - set(read.rows)
    if unknown:
        raise Refused("The music is no longer as it was when this was asked.")
    if leave >= set(read.rows):
        raise Refused("Choose something to play.")
    doomed = {key for key, hand in read.hands.items() if hand.key in leave}
    out = Made(made, 0, 0, sum(hand.key is None for hand in read.hands.values()))
    counted = sum(1 for m in read.measures for n in m.findall("note") if n.find("rest") is None)
    had = [any(s.notes and not s.rest or s.graces for v in bar.voices.values() for s in v) for bar in read.bars]
    _untied(part, doomed)
    _texts(read, doomed, out, repeated, hold)
    _called(read, made, {hand.key for key, hand in read.hands.items() if key not in doomed} - {None})
    _levels(read, doomed, out)
    for k, bar in enumerate(read.bars):
        if _emptied(read, k, doomed, out):
            out.touched.append(k)
            if had[k] and not any(s.notes and not s.rest or s.graces for v in bar.voices.values() for s in v):
                out.emptied.append(k)
    _signs(read, doomed, out)
    _clefs(read, {key for key, hand in read.hands.items() if key not in doomed})
    _rests_joined(read, set(out.touched) | set(out.emptied), out)
    for measure in read.measures:           # where the lines end is the other's layout
        for node in measure.findall("print"):
            for name in ("new-system", "new-page"):
                node.attrib.pop(name, None)
    out.kept = sum(1 for m in part.findall("measure") for n in m.findall("note") if n.find("rest") is None)
    out.left = len(doomed)
    if out.kept + out.left != counted:
        raise Refused(f"{counted} notes were there, {out.kept} are kept and {out.left} left out: nothing was made.")
    after = _Part(made, part)
    other, out.struck = [], read.struck
    for m in after.measures:
        for note in m.findall("note"):
            if id(note) in read.exact and after.exact.get(id(note)) != read.exact[id(note)]:
                at = read.hands[id(note)].stretch
                since = next((n for n in range(at, -1, -1) if read.stretches[n].asked.pitched and not read.stretches[n].asked.only), at)
                other.append((note, read.exact[id(note)], [n for n in dict.fromkeys((at, since)) if read.stretches[n].by] if note.find("pitch") is not None else []))
    return out, other


def _untied(part: ET.Element, doomed: set[int]) -> None:
    """Ties, slurs and the like with an end on a note that goes, off the note that stays."""
    notes = [n for m in part.findall("measure") for n in m.findall("note")]
    open_: dict[tuple, list] = {}
    for note in notes:
        gone = id(note) in doomed
        pitch = ("".join(n.text or "" for n in note.find("pitch")) if note.find("pitch") is not None else
                 f"{note.findtext('unpitched/display-step')}{note.findtext('unpitched/display-octave')}")
        for holder in [note, *note.findall("notations"), *note.findall("notations/ornaments")]:
            for mark in list(holder):
                if mark.tag not in ("tie", "tied", "slur", "glissando", "slide", "wavy-line", "tremolo") or mark.get("type") not in ("start", "stop"):
                    continue
                key = (mark.tag, pitch if mark.tag in ("tie", "tied") else mark.get("number", "1"))
                if mark.get("type") == "start":
                    open_[key] = [holder, mark, gone, note]
                elif key in open_:
                    first, begun, went, starter = open_.pop(key)
                    if went != gone:
                        other, sign, where = (first, begun, starter) if gone else (holder, mark, note)
                        if sign in list(other):
                            other.remove(sign)
                        edits._tidy(where)


def _shape(node: ET.Element, tag: str) -> bool:
    return node.tag == "direction" and node.find(f"direction-type/{tag}") is not None


def _texts(read: _Part, doomed: set[int], out: Made, repeated: bool, hold: set[int]) -> None:
    """A name over the staff stays where what it names begins and is kept."""
    playing: dict[int, set[str]] = {}
    for key, hand in read.hands.items():
        if hand.key is not None and key not in doomed:
            playing.setdefault(hand.stretch, set()).add(hand.key)
    away = {row.instrument or row.perhaps for row in read.rows.values()} - {read.rows[key].instrument or read.rows[key].perhaps for held in playing.values() for key in held}
    gone: set[int] = set()
    last = None                             # what the player holds: None before the first entry
    nodes = [(node, k) for k, bar in enumerate(read.bars) for node in (*bar.head, *(h.element for h in bar.hung)) if node.tag == "direction"]
    place = {id(node): n for n, (node, _) in enumerate(nodes)}
    for at, stretch in enumerate(read.stretches):
        mine = {read.rows[key].instrument or read.rows[key].perhaps for key in playing.get(at, ())}
        said = set(stretch.asked.drums) | ({stretch.asked.pitched} if stretch.asked.pitched and not stretch.asked.only else set())
        if not stretch.by and mine:
            last = said or {""}
        for n, node in enumerate(stretch.by):
            here = instruments.in_text(texts.instrument_of(node) or texts.spelled(node))
            if not here and not instruments.is_any(texts.spelled(node)):
                continue                    # the band's own ("Flugel"): it tells where the music is
            stays = bool(mine) and (not here or "kit" in here or bool(mine & set(here)) or not mine - {None})
            if stays and not n and last == said and not repeated and not instruments.ways_in(texts.spelled(node)):
                stays = False               # it is what the player holds already
            if not stays and at in hold:
                stays = True
                if not here or set(here) - mine and mine:
                    k = next(k for other_, k in nodes if other_ is node)
                    out.said.append({"measure": k, "detail": f"\u201c{texts.spelled(node)}\u201d stays here, as notes after it may be meant by it"})
            if not stays:
                gone.add(id(node))
                continue
            first, last = last is None, said
            if mine & set(here) and None not in mine and (set(here) - mine) & away and texts.means(node) is None:
                _renamed(node, [key for key in here if key in mine])
            if first and (said_ := instruments.asks_for(texts.spelled(node))):
                printed = texts.spelled(node)
                _reworded(node, printed[printed.index(said_):].strip(" :()[]"))     # there is nothing to change from
    # "To Tamb." over the last bar before "Tambourine" goes where that one does
    for bar in read.bars:
        for node in (*bar.head, *(h.element for h in bar.hung)):
            if id(node) in read.coming:
                entered = any(place.get(id(b), 0) < place[id(node)] and id(b) not in gone for s in read.stretches for b in s.by) or bool(playing.get(0))
                after = next((b for s in read.stretches for b in s.by if place.get(id(b), -1) > place[id(node)]), None)
                if after is None or id(after) in gone or not entered:
                    gone.add(id(node))
    _words(read, doomed, gone, out)
    for bar in read.bars:
        bar.head = [n for n in bar.head if id(n) not in gone]
        bar.hung = [h for h in bar.hung if id(h.element) not in gone]


# Words for whoever plays, and the band's own instruments, which tell where the music is.
_EVERYBODY = re.compile(r"\b(time|times|last|first|open|on cue|vamp|g ?p|attacca|tacet|tutti|repeat|segno|coda|fine|d ?c|d ?s|\d ?x|cue|ad lib|play|fill|rit|rall|accel|tempo)\b", re.I)


def _words(read: _Part, doomed: set[int], gone: set[int], out: Made) -> None:
    """Words that say how to play go with the notes they are for; any others
    stay, and are asked about where they stood at notes that are gone."""
    named_by = {id(b) for s in read.stretches for b in s.by} | read.coming
    onsets: list[tuple[int, Fraction, int, list]] = []
    for k, bar in enumerate(read.bars):
        for (_v, staff), slots in bar.voices.items():
            onsets += [(k, slot.at, staff, slot.notes) for slot in slots if slot.notes and not slot.rest]
    onsets.sort(key=lambda o: o[:3])
    for k, bar in enumerate(read.bars):
        for hung in [streams.Hung(ZERO, n, None) for n in bar.head] + bar.hung:
            node = hung.element
            if node.tag != "direction" or id(node) in named_by or id(node) in gone:
                continue
            kind, said = texts.kind_of(node), texts.spelled(node)
            staff = edits._int(node.findtext("staff"), 1) or 1
            if kind == texts.REHEARSAL:
                here = instruments.in_text(said)        # a name in a box, read as a mark
                if here and not any(h.key and key not in doomed and (read.rows[h.key].instrument or read.rows[h.key].perhaps) in here for key, h in read.hands.items()):
                    gone.add(id(node))
                continue
            if kind not in ("instrument", "expression"):
                continue
            at = [o for o in onsets if o[:2] == (k, hung.at) and o[2] == staff]
            for_ = at or [o for o in onsets if o[2] == staff and o[:2] > (k, hung.at)][:1]
            notes = [n for o in for_ for n in o[3]]
            if not notes or any(id(n) not in doomed for n in notes):
                continue
            if instruments.ways_in(said) and not instruments.rest_of(said):
                gone.add(id(node))
            elif at and not _EVERYBODY.search(said) and sounding._pitched_of(said) is None:
                out.said.append({"measure": k, "detail": f"\u201c{said}\u201d stands at notes that are not in this part; is it for this player?"})


def _called(read: _Part, made: ET.ElementTree, kept: set[str]) -> None:
    """A part that is called after its instruments is called after those it has now."""
    listed = made.getroot().find(f"part-list/score-part[@id='{read.part.get('id')}']")
    if listed is None:
        return
    have = list(dict.fromkeys(row.instrument for row in read.rows.values() if row.key in kept and row.instrument))
    have += [key for key in dict.fromkeys(row.perhaps for row in read.rows.values() if row.key in kept and not row.instrument) if key and key not in have]
    in_name = [key for key in instruments.in_text(read.name)]
    mine = [key for key in in_name if key in have]
    if mine and len(mine) < len(in_name) and "kit" not in in_name:
        for tag in ("part-name", "part-name-display", "part-abbreviation", "part-abbreviation-display"):
            for node in listed.findall(tag):
                if tag == "part-name":
                    node.text = ", ".join(named(key) for key in mine)
                else:
                    listed.remove(node)
    for one in listed.findall("score-instrument"):
        said = instruments.in_text(one.findtext("instrument-name") or "")
        if said and not set(said) & {*have, "kit"} and read.part.find(f".//note/instrument[@id='{one.get('id')}']") is None:
            listed.remove(one)


def _reworded(node: ET.Element, text: str) -> None:
    words = node.find("direction-type/words")
    if words is not None and len(node.findall("direction-type/words")) == 1:
        words.text = text


def _renamed(node: ET.Element, keys: Sequence[str]) -> None:
    said = texts.spelled(node)
    text = ("To " if instruments.asks_for(said) else "") + ", ".join(instruments.BY_KEY[key].short for key in keys if key in instruments.BY_KEY)
    words = node.findall("direction-type/words")
    if words:
        words[0].text = text
        for holder in node.findall("direction-type"):
            for more in holder.findall("words"):
                if more is not words[0]:
                    holder.remove(more)
            if not len(holder):
                node.remove(holder)


def _levels(read: _Part, doomed: set[int], out: Made) -> None:
    """Dynamics stay with the notes they are for: one whose note goes is put
    where the player next enters, if nothing else is said by then, and a
    hairpin under nothing but the others' notes goes."""
    enters: dict[int, list[tuple[int, Fraction]]] = {}
    for k, bar in enumerate(read.bars):
        for (_v, slot_staff), slots in bar.voices.items():
            for slot in slots:
                if slot.rest:
                    continue
                for note in slot.notes:
                    if id(note) not in doomed and not sounding._is_cue(note):
                        enters.setdefault(_of_staff(note, slot_staff), []).append((k, slot.at))
    taken: dict[int, list[tuple[int, Fraction]]] = {}
    for k, bar in enumerate(read.bars):
        for (_v, slot_staff), slots in bar.voices.items():
            for slot in slots:
                for note in slot.notes:
                    if id(note) in doomed:
                        taken.setdefault(_of_staff(note, slot_staff), []).append((k, slot.at))
    signs: dict[int, list] = {}
    for k, bar in enumerate(read.bars):
        for hung in [streams.Hung(ZERO, n, None) for n in bar.head] + bar.hung:
            node = hung.element
            if _shape(node, "dynamics") or _shape(node, "wedge"):
                signs.setdefault(edits._int(node.findtext("staff"), 1) or 1, []).append((k, hung.at, node, hung))
    gone: set[int] = set()
    for staff, found in signs.items():
        played = sorted(set(enters.get(staff, ())))
        levels = [one for one in found if _shape(one[2], "dynamics")]
        now = None                          # the last dynamic the player has
        for n, (k, at, node, hung) in enumerate(levels):
            until = levels[n + 1][:2] if n + 1 < len(levels) else (len(read.bars), ZERO)
            first = next((p for p in played if p >= (k, at)), None)
            if first is None or first >= until and first != (k, at):
                if not any((k, at) <= p < until for p in taken.get(staff, ())) and not _ended(read, doomed, staff, k, at):
                    continue                # nothing was taken from under it: it is as it was
                gone.add(id(node))
                now = None                  # the one after it says something again
                continue
            sign = [n.tag for n in node.find("direction-type/dynamics")]
            if first[0] != k and not _sounding(read, doomed, staff, k, at) and (_stroke_at(read, doomed, staff, k, at) or _ended(read, doomed, staff, k, at)):
                gone.add(id(node))
                turned = any(_shape(n, "wedge") and (k, at) <= (b, a) <= first for b, a, n, _ in found)
                if sign != now or turned:
                    read.bars[first[0]].hung.append(streams.Hung(first[1], copy.deepcopy(node), None))
                    out.said.append({"measure": first[0], "detail": f"\u201c{' '.join(sign)}\u201d stood at bar {read.measures[k].get('number')} at notes that are "
                                     "not in this part, and it is written here, where the player enters"})
            now = sign
        begun: dict[str, tuple] = {}
        for k, at, node, hung in found:
            mark = node.find("direction-type/wedge")
            if mark is None:
                continue
            if mark.get("type") in ("crescendo", "diminuendo"):
                begun[mark.get("number", "1")] = (k, at, node)
            elif mark.get("type") == "stop" and mark.get("number", "1") in begun:
                first, since, opened = begun.pop(mark.get("number", "1"))
                if not any((first, since) <= p <= (k, at) for p in played) and not _sounding(read, doomed, staff, first, since):
                    gone |= {id(node), id(opened)}
                elif not _sounding(read, doomed, staff, first, since):
                    enter = next(p for p in played if p >= (first, since))
                    if (first, since) < enter < (k, at) and (_stroke_at(read, doomed, staff, first, since)
                                                             or enter[0] == first and any(b == first and a < since for b, a in taken.get(staff, ()))):
                        gone.add(id(opened))
                        read.bars[enter[0]].hung.append(streams.Hung(enter[1], copy.deepcopy(opened), None))
                        if enter[0] == first:
                            continue        # (within one bar: it begins with the player)
                        out.said.append({"measure": enter[0], "detail": f"the hairpin here began at bar {read.measures[first].get('number')} at notes that are not in this part"})
        for _k, _at, node in begun.values():
            if not any(p >= (_k, _at) for p in played):
                gone.add(id(node))
    for bar in read.bars:
        bar.head = [n for n in bar.head if id(n) not in gone]
        bar.hung = [h for h in bar.hung if id(h.element) not in gone]


def _stroke_at(read: _Part, doomed: set[int], staff: int, k: int, at: Fraction) -> bool:
    """Whether notes that go begin just here."""
    return any(slot.at == at and not slot.rest and any(id(n) in doomed and _of_staff(n, s) == staff for n in slot.notes)
               for (_v, s), slots in read.bars[k].voices.items() for slot in slots)


def _ended(read: _Part, doomed: set[int], staff: int, k: int, at: Fraction) -> bool:
    """Whether a sign stands within or at the end of a note that goes (the
    "ff" a roll grows to), and of none that stays."""
    over = [all(id(n) in doomed for n in slot.notes if _of_staff(n, s) == staff) for (_v, s), slots in read.bars[k].voices.items()
            for slot in slots if slot.at < at <= slot.end and slot.notes and not slot.rest and any(_of_staff(n, s) == staff for n in slot.notes)]
    return bool(over) and all(over)


def _sounding(read: _Part, doomed: set[int], staff: int, k: int, at: Fraction) -> bool:
    """Whether a kept note began before this and goes on over it."""
    return any(slot.at < at < slot.end and not slot.rest and any(id(n) not in doomed and _of_staff(n, s) == staff for n in slot.notes)
               for (_v, s), slots in read.bars[k].voices.items() for slot in slots)


def _seen(slot: streams.Slot) -> bool:
    """Something is printed there: a note, or a rest that is not hidden."""
    return bool(slot.notes) and not (slot.rest and slot.notes[0].get("print-object") == "no")


def _without(spans: list[tuple[Fraction, Fraction]], away: Iterable[tuple[Fraction, Fraction]]) -> list[tuple[Fraction, Fraction]]:
    for a, b in away:
        spans = [one for x, y in spans for one in ((x, min(y, a)), (max(x, b), y)) if one[0] < one[1]]
    return spans


def _holes(bar: streams.Bar, staff: int) -> dict:
    """Where nothing was read, {voice: [(from, to)]}, and for the staff as a whole under None.

    A gap (a `<forward>`, a hidden rest) is mostly a voice that leaves the
    silence to the other one.  It is a place the reader saw nothing where no
    voice has anything, or where this one prints its rests itself: the
    original has a note there as often as not (the musician, 2027-01-01), and a
    rest written in would have the player sit out an entry and say nothing."""
    mine = {key: slots for key, slots in bar.voices.items() if key[1] == staff}
    there = {key: [(s.at, s.end) for s in slots if _seen(s)] for key, slots in mine.items()}
    everywhere = [(ZERO, bar.length)]
    bare = _without(everywhere, [one for spans in there.values() for one in spans])
    out = {None: bare}
    for key, slots in mine.items():
        own = any(s.rest and _seen(s) for s in slots) and any(s.notes and not s.rest for s in slots)
        out[key] = _without(everywhere, there[key]) if own else bare
    return out


def _groups(bar: streams.Bar, frame: edits.Frame) -> dict[int, int]:
    """Which beam each note stands under, by note."""
    mates = {id(n): slot.notes for slots in bar.voices.values() for slot in slots for n in slot.notes}
    runs = [run for row in edits._rows(bar.measure, frame).values() for run in edits._beamed(row)]
    return {id(n): g for g, run in enumerate(runs) for ev in run if not ev.rest for n in mates.get(id(ev.note), [ev.note])}


def _emptied(read: _Part, k: int, doomed: set[int], out: Made) -> bool:
    """Take the notes that go out of a bar and write what is silent then as rests; whether any did."""
    bar, frame = read.bars[k], read.frames[k]
    hit = {key for key, slots in bar.voices.items() for s in slots for n in (*s.graces, *s.notes) if id(n) in doomed}
    if not hit:
        # (its texts and dynamics may have changed all the same)
        now = [*bar.head, *(h.element for h in bar.hung)]
        was = [n for n in bar.measure if n.tag not in ("note", "backup", "forward", "barline")]
        if len(now) != len(was) or {id(n) for n in now} != {id(n) for n in was}:
            streams.write(read.part, bar)
        return False
    length, whole = bar.length, sane(bar)
    shift = (bar.expected - length) if bar.expected is not None and bar.measure.get("implicit") == "yes" and bar.expected > length else ZERO
    many = {staff: sum(any(not s.rest and s.notes for s in v) for (_, n), v in bar.voices.items() if n == staff) for staff in {key[1] for key in bar.voices}}
    held = [(slot.at, n.find("notations/fermata")) for slots in bar.voices.values() for slot in slots for n in slot.notes
            if n.find("notations/fermata") is not None and (slot.rest or all(id(one) in doomed for one in slot.notes))]
    beams = _groups(bar, frame)
    holes = {staff: _holes(bar, staff) for staff in {key[1] for key in hit}}
    for key in hit:
        inside = {n for span in streams.tuplets(bar.voices[key]) for n in range(*span)}
        bar.voices[key] = [s for n, s in enumerate(bar.voices[key]) if _seen(s) or s.graces or n in inside or any(a < s.end and s.at < b for a, b in holes[key[1]][key])]
        bar.voices[key] = _silenced(bar.voices[key], key, doomed, frame, shift, out, k, whole)
    for staff in {key[1] for key in hit}:
        mine = {key: slots for key, slots in bar.voices.items() if key[1] == staff}
        alive = [key for key, slots in mine.items() if any(s.notes and not s.rest or s.graces for s in slots)]
        for key in mine:
            if key not in alive:
                del bar.voices[key]
        if not alive:
            blank = ("1" if staff == 1 else str(4 * (staff - 1) + 1), staff)
            if bare := holes[staff][None]:
                _asked(out, k)
                spans = [(a, b, False) for a, b in _without([(ZERO, length)], bare)] + [(a, b, True) for a, b in bare]
                try:
                    bar.voices[blank] = [one for a, b, hole in sorted(spans) for one in (_unseen(a, b, blank, frame, shift) if hole else _rests(a, b, blank, frame, shift))]
                except edits.Refused:       # (what was silent beside it has no length that can be written either)
                    bar.voices[blank] = _unseen(ZERO, length, blank, frame, shift)
            else:
                bar.voices[blank] = _rests(ZERO, length, blank, frame, shift) if shift else [streams.whole_rest(blank, length, frame)]
            _stopped(bar.voices[blank], held)
            continue
        for key in alive:
            _stopped(bar.voices[key], held)
            if holes[staff].get(key):
                _asked(out, k)
        if len(alive) == 1:
            slots = bar.voices[alive[0]]
            if whole:
                slots, odd = _without_gaps(slots, length, alive[0], frame, shift, holes[staff][alive[0]])
                bar.voices[alive[0]] = slots
                if odd:
                    _asked(out, k)
            if many[staff] > 1:             # one line of notes on the staff now: its stems go as they will
                for slot in slots:
                    for note in (*slot.graces, *slot.notes):
                        edits._drop(note, "stem")
                        rest = note.find("rest")
                        if rest is not None:
                            rest[:] = []
    streams.write(read.part, bar)
    frame = replace_divisions(frame, bar.divisions)
    for voice, row in edits._rows(bar.measure, frame).items():
        if voice in hit:
            before = edits._beamed(row)
            edits._unbeam(row, bar.measure)
            # (under the beams of the original, over the rests that are new)
            runs: dict[int, list[int]] = {}
            for n, ev in enumerate(row):
                if not ev.rest and ev.flags and id(ev.note) in beams:
                    runs.setdefault(beams[id(ev.note)], []).append(n)
            after = edits._nested([row[at[0]:at[-1] + 1] for at in runs.values() if len(at) > 1
                                   and all(a.end == b.at for a, b in zip(row[at[0]:at[-1]], row[at[0] + 1:at[-1] + 1]))], row)
            for run in after:
                edits._write_beams(run, frame)
            edits._brackets(bar.measure, row, before, after)
            for members in edits._tuplets_of(row):
                mark = edits._tuplet_mark(bar.measure, members)
                if mark is not None and any(ev.rest for ev in members):
                    mark.set("bracket", "yes")      # the beam alone does not show the group
    return True


def _asked(out: Made, k: int) -> None:
    if k not in out.holes:
        out.holes.add(k)
        out.said.append({"measure": k, "detail": "nothing was read at a place in this bar, neither a note nor a rest"})


def _unseen(at: Fraction, end: Fraction, key, frame, shift: Fraction) -> list[streams.Slot]:
    """A hole as the reading has it: nothing is seen there, and the bar is full."""
    try:
        made = _rests(at, end, key, frame, shift)
    except edits.Refused:
        node = streams.blank(key, frame)
        node.insert(0, ET.Element("rest"))
        made = [streams.Slot(at, end - at, [node])]
    for one in made:
        one.notes[0].set("print-object", "no")
    return made


def _stopped(slots: list[streams.Slot], held: list[tuple[Fraction, ET.Element]]) -> None:
    """A fermata over a note that went, or over a rest written anew, on the
    rest that is there now: the whole band stops."""
    for at, sign in held:
        here = next((s for s in slots if s.rest and s.at <= at < s.end), None)
        if here is not None and here.notes[0].find("notations/fermata") is None:
            edits._notations(here.notes[0]).append(copy.deepcopy(sign))


def replace_divisions(frame: edits.Frame, divisions: int) -> edits.Frame:
    return frame if frame.divisions == divisions else replace(frame, divisions=divisions)


def sane(bar: streams.Bar) -> bool:
    """Whether a bar's voices fit in it, one thing after another.  In one that
    was read too long a hole gets a rest of its own length and no more."""
    return all(s.at >= 0 and s.end <= bar.length for v in bar.voices.values() for s in v) and \
        all(a.end <= b.at for v in bar.voices.values() for a, b in zip(v, v[1:]))


def _rests(at: Fraction, end: Fraction, key, frame, shift: Fraction) -> list[streams.Slot]:
    """A silence as rests that show the beats: one for each beat, and for the
    first or the second half of a bar of four one."""
    beat, out = edits._beat(frame), []
    four = frame.time is not None and frame.expected == 4 * beat and frame.time[1] == 4
    at, end = at + shift, end + shift
    while at < end:
        half = 2 * beat
        to = at + half if four and at % half == 0 and at + half <= end else min(end, (at // beat + 1) * beat)
        if beat == Fraction(3, 2) and at % beat and at % Fraction(1, 2) == 0:
            to = min(to, at + Fraction(1, 2))       # the second and the third eighth of a beat of three
        out += streams.rests(at, to, key, frame)
        at = to
    for slot in out:
        slot.at -= shift
    return out


def _promoted(slot: streams.Slot, doomed: set[int]) -> None:
    """A chord without the notes that go: what stood on its first note for all of it moves on."""
    first, kept = slot.notes[0], [n for n in slot.notes if id(n) not in doomed]
    if kept and kept[0] is not first:
        head = kept[0]
        edits._drop(head, "chord")
        for mark in first.findall("notations"):
            for one in list(mark):
                if one.tag in ("tied", "slur", "technical", "glissando", "slide"):
                    continue
                into = edits._notations(head)
                there = into.find(one.tag)
                if there is None:
                    into.append(copy.deepcopy(one))
                elif one.tag in ("ornaments", "articulations"):
                    there.extend(copy.deepcopy(n) for n in one if there.find(n.tag) is None)
    slot.notes = kept


def _silenced(slots: list[streams.Slot], key, doomed: set[int], frame, shift: Fraction, out: Made, k: int, sound: bool) -> list[streams.Slot]:
    """A voice with rests where notes went, those and the rests beside them written as one silence.
    What is left of a tuplet stays one, with its rests."""
    whole = {n: span for span in streams.tuplets(slots) for n in range(*span)}
    silent: list[bool] = []                 # by slot: nothing sounds here now, and something did
    for slot in slots:
        slot.graces = [n for n in slot.graces if id(n) not in doomed]
        if not slot.notes or slot.rest:
            slot.notes = [n for n in slot.notes if id(n) not in doomed]
            silent.append(False)
            continue
        keeps = any(id(n) not in doomed for n in slot.notes)
        if not keeps and slot.graces:
            out.said.append({"measure": k, "detail": "the small notes here led to a note that is not in this part"})
        if keeps:
            _promoted(slot, doomed)
        silent.append(not keeps)
    quiet = [s or slot.rest and _seen(slot) for s, slot in zip(silent, slots)]
    made: list[streams.Slot] = []
    at = 0

    def plain(n: int) -> bool:
        """Silence that is written anew: outside tuplets, or in one with no note left."""
        if not sound or not quiet[n] or slots[n].graces or slots[n].rest and slots[n].notes[0].find("notations/fermata") is not None:
            return False
        span = whole.get(n)
        return span is None or all(quiet[i] and not slots[i].graces for i in range(*span)) and any(silent[i] for i in range(*span))

    beat = edits._beat(frame)

    def joins(n: int) -> bool:
        """A printed rest that lies in one beat with a hole beside it."""
        one = slots[n]
        if not one.rest or not plain(n) or (one.at + shift) // beat != (one.end + shift - Fraction(1, 1024)) // beat:
            return False
        before, after = n - 1, n + 1
        return before >= 0 and silent[before] and plain(before) and (slots[before].end + shift - Fraction(1, 1024)) // beat == (one.at + shift) // beat \
            or after < len(slots) and silent[after] and plain(after) and (slots[after].at + shift) // beat == (one.at + shift) // beat

    while at < len(slots):
        slot = slots[at]
        if plain(at) and (silent[at] or whole.get(at) or joins(at)):
            end = at
            while end + 1 < len(slots) and plain(end + 1) and slots[end + 1].at == slots[end].end and (silent[end + 1] or whole.get(end + 1) or joins(end + 1)):
                end += 1
            try:
                made += _rests(slot.at, slots[end].end, key, frame, shift)
            except edits.Refused:
                made += [_rest_of(one, key, frame) if one.notes and not one.rest else one for one in slots[at:end + 1]]
            at = end + 1
            continue
        if silent[at]:
            made.append(_rest_of(slot, key, frame))
        else:
            made.append(slot)
        at += 1
    return [s for s in made if s.notes or s.graces]


def _rest_of(slot: streams.Slot, key, frame) -> streams.Slot:
    """A rest as long as the note that stood there, with its place in a tuplet."""
    old = slot.notes[0]
    node = streams.blank(key, frame)
    node.insert(0, ET.Element("rest"))
    for tag in ("type", "dot", "time-modification"):
        for one in old.findall(tag):
            edits._place(node, copy.deepcopy(one))
    marks = [copy.deepcopy(one) for note in slot.notes for one in note.iterfind("notations/tuplet")]
    if marks:
        edits._notations(node).extend(marks)
    return streams.Slot(slot.at, slot.length, [node], slot.graces)


def _without_gaps(slots: list[streams.Slot], length: Fraction, key, frame, shift: Fraction,
                  holes: list[tuple[Fraction, Fraction]]) -> tuple[list[streams.Slot], bool]:
    """The one voice left on a staff, with a rest wherever it had left the
    silence to another; where nothing was read there is nothing still.  And
    whether a silence has a length no rest can be written for: a hole as well."""
    made, at, odd = [], ZERO, False
    for slot in [*slots, None]:
        until = slot.at if slot is not None else length
        for a, b in _without([(at, until)], holes) if until > at else ():
            try:
                made += _rests(a, b, key, frame, shift)
            except edits.Refused:
                made += _unseen(a, b, key, frame, shift)
                odd = True
        if slot is not None:
            made.append(slot)
            at = max(at, slot.end)
    return made, odd


# ------------------------------------------------------- what stands over bars


def _sounds(measure: ET.Element) -> bool:
    return any(n.find("rest") is None for n in measure.findall("note"))


def _signs(read: _Part, doomed: set[int], out: Made) -> None:
    """A sign that repeats bars stays where one of those still has notes, and
    is a bar of rest where none has."""
    like = sounding.copied(read.measures)
    if not like:
        return
    emptied = set(out.emptied)
    signed: list[list[int]] = []
    for k in sorted(like):
        starts = any(s.get("type") == "start" for s in read.measures[k].iterfind("attributes/measure-style/measure-repeat"))
        if starts or not signed or signed[-1][-1] != k - 1:
            signed.append([])
        signed[-1].append(k)
    for bars in signed:
        sources = {like[k] for k in bars}
        if not sources & emptied or any(_sounds(read.measures[k]) for k in sources):
            continue
        for k in [*bars, bars[-1] + 1]:
            if k >= len(read.measures):
                continue
            for attributes in read.measures[k].findall("attributes"):
                for style in attributes.findall("measure-style"):
                    sign = style.find("measure-repeat")
                    if sign is not None and (k in bars or sign.get("type") == "stop"):
                        attributes.remove(style)
                if not len(attributes):
                    read.measures[k].remove(attributes)
        for k in bars:
            if _sounds(read.measures[k]):
                out.said.append({"measure": k, "detail": "the sign here repeats a bar of which nothing is left in this part, and notes of its own were read in it"})
                continue
            bar = read.bars[k]
            bar.voices = {("1", 1): [streams.whole_rest(("1", 1), bar.length, read.frames[k])]}
            streams.write(read.part, bar)
            out.emptied.append(k)
            out.touched.append(k)


def _clefs(read: _Part, kept: set[int]) -> None:
    """A change of clef or key that no note kept stands under is the others':
    it would cut a rest in two and say nothing."""
    pitched = any(n.find("pitch") is not None for m in read.measures for n in m.findall("note") if id(n) in kept)
    for tag in ("clef", "key"):
        events: dict[str, list] = {}
        for k, measure in enumerate(read.measures):
            for node in measure:
                if node.tag == "attributes":
                    for one in node.findall(tag):
                        events.setdefault(one.get("number", "1") if tag == "clef" else "", []).append((node, one, measure))
                elif node.tag == "note" and node.find("rest") is None:
                    events.setdefault((node.findtext("staff") or "1").strip() if tag == "clef" else "", []).append((None, None, measure))
        for found in events.values():
            stated = [n for n, (_, one, _m) in enumerate(found) if one is not None]
            force = None
            for n, at in enumerate(stated):
                holder, one, measure = found[at]
                said = tuple((c.tag, (c.text or "").strip()) for c in one)
                until = stated[n + 1] if n + 1 < len(stated) else len(found)
                if force is not None and (said == force or until == at + 1 or tag == "key" and not pitched):
                    holder.remove(one)
                    if not len(holder):
                        measure.remove(holder)
                    continue
                force = said


def _rests_joined(read: _Part, touched: set[int], out: Made) -> None:
    """Bars of rest that follow one another as one counted rest, begun again
    where a printed part does (`signs.rest_breaks`), at a fermata, and after a
    pickup.  A bar with nothing in it at all is no rest: it was not read.  No
    more is one with a hole in it.  But a hidden whole-bar rest within the
    count of a printed long rest is one of its bars, and no hole."""
    measures = read.measures
    counted = {n for k, many in signs.rests_joined(read.part) for n in range(k, k + many)}

    def silent(k: int) -> bool:
        notes = measures[k].findall("note")
        return bool(notes) and k not in out.holes and all(
            (rest := n.find("rest")) is not None and (n.get("print-object") != "no" or k in counted and rest.get("measure") == "yes") for n in notes)
    for k, measure in enumerate(measures):
        notes = measure.findall("note")
        if k not in touched and all(n.find("rest") is not None for n in notes) and len({n.get("print-object") == "no" for n in notes}) == 2 \
                and any(_holes(read.bars[k], staff)[None] for staff in {key[1] for key in read.bars[k].voices}):
            _asked(out, k)                  # (half of a bar between rests: what stood there may have been this player's)
    at = 0
    while at < len(measures):
        end = at
        while end < len(measures) and silent(end):
            end += 1
        if end == at:
            at += 1
            continue
        if touched & set(range(at, end)):
            for k in range(at, end):        # (each may be a rest by itself now)
                for note in measures[k].findall("note"):
                    note.attrib.pop("print-object", None)
            cuts = {at, end, *signs.rest_breaks(read.part, at, end - 1)}
            for k in range(at, end):
                if any(n.find("notations/fermata") is not None for n in measures[k].findall("note")) or measures[k].get("implicit") == "yes" and not k:
                    cuts |= {k, k + 1}
            for k, _many in signs.rests_joined(read.part):
                if at <= k < end:
                    signs._join(read.part, k, 1)
            edges = sorted(cuts)
            for first, after in zip(edges, edges[1:]):
                if after - first > 1:
                    signs._join(read.part, first, after - first)
        at = end
