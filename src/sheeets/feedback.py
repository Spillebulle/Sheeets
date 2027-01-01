"""What a person said about a reading, held against the reading.

Every figure this project has for real paper is a count of doubts, because no
real page has an answer key (`NOTES.md`, "Scoring notes, not bars").  A person
who proofreads a reading in the app is making one, a bar at a time.  This
module turns what they did into the three things the developers lack:

* `diff` -- any two versions of one piece, bar by bar.  A corrected version
  *is* the feedback: held against the reading it came from it says which bars
  were wrong and what they should have been, with nothing more to press.
* `truth` -- which bars of a version a person has vouched for, and how: marked
  proofread, changed by hand, taken from an offer, or answered "right" on a
  doubt.  A bar nobody touched and nobody marked is **not** truth, so a
  half-proofread piece is a usable, partial key and never a wrong one.
* `score` -- a reading against that key, over the vouched-for bars only:
  notes right of notes, each doubt kind's record, and the wrong bars no doubt
  named.

Used two ways that must not be confused, as `notes.compare` says of itself:
the bars a person *marked proofread* are an unbiased sample of the page and
the count over them is an accuracy; the bars known only from a doubt's answer
are the bars the reading already doubted, and say something about the doubts
and nothing about the page.  `Score` keeps them apart.

Pure functions over trees and plain dictionaries; nothing here reads a file,
a database or a network.  `server/feedback.py` and `server/feedback_cli.py`
are the wiring.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Iterable
from xml.etree import ElementTree as ET

from . import many_bars, notes

# How a bar came to be vouched for.  "marked": inside a range a person marked
# proofread.  "changed": a person rewrote it in an editor or a corrected file.
# "taken": a person took what a doubt offered for it.  "verdict": a person
# answered "right" on a doubt that names it.
MARKED, CHANGED, TAKEN, VERDICT = "marked", "changed", "taken", "verdict"
# The answers on a doubt (`doubt_reviews.state`).  "suggestion": the file was
# wrong and what the doubt offered is what the page prints.  "unclear": the
# page itself does not settle it.  "corrected": the reading was wrong here and
# the person has since written what the page prints.
VERDICTS = ("open", "right", "wrong", "suggestion", "unclear", "taken", "corrected")
# The kinds of remark.  "wrong": this bar is not what the page prints (the way
# to name a wrong bar no doubt names).  "missing": something printed is absent
# from the file.  "unclear": the page cannot settle it.  "note": anything else.
REMARKS = ("wrong", "missing", "unclear", "note")
MISSING_THINGS = ("roll", "rehearsal-mark", "dynamic", "articulation", "text", "grace-note",
                  "repeat", "tie-or-slur", "other")

Bar = tuple[str, int]    # (part id, 0-based index of the <measure> in its part)


# ------------------------------------------------------------------ the diff


def _show(events: Iterable[notes.Event]) -> str:
    """Events as the sidecar writes them: `x:C5@1.5+0.25`."""
    def number(value) -> str:
        return f"{float(value):g}"
    return " ".join(f"{e.pitch}@{number(e.onset)}+{number(e.duration)}" for e in events) or "-"


def _what_differs(old: notes.Bar | None, new: notes.Bar | None) -> list[str]:
    """In which respects two bars of one staff differ; [] where in none.

    "notes" is what `notes.compare` counts.  The rest is what it leaves out on
    purpose and a person correcting a percussion part changes all the time: a
    rest, a notehead's shape, a roll's strokes, the clef, key or time.
    """
    if old is None or new is None:
        return ["bar"]
    out = []
    if Counter(e.key() for e in old.notes) != Counter(e.key() for e in new.notes):
        out.append("notes")
    if Counter(e.key() for e in old.rests) != Counter(e.key() for e in new.rests):
        out.append("rests")
    if "notes" not in out:
        if Counter((e.key(), e.head) for e in old.notes) != \
                Counter((e.key(), e.head) for e in new.notes):
            out.append("noteheads")
        if Counter((e.key(), e.roll) for e in old.notes) != \
                Counter((e.key(), e.roll) for e in new.notes):
            out.append("rolls")
    if (old.clef, old.key or 0, old.time) != (new.clef, new.key or 0, new.time):
        out.append("frame")
    if Counter(e.key() for e in old.events if e.grace) != \
            Counter(e.key() for e in new.events if e.grace):
        out.append("grace-notes")
    return out


@dataclass
class Change:
    """One bar of one staff that is not the same in the two versions."""

    part: str
    staff: int                 # 1-based within its part
    old: int | None            # 0-based measure index in the old version; None: put in
    new: int | None            # the same in the new version; None: taken out
    old_number: str
    new_number: str
    what: list[str]
    was: str                   # the old bar's notes, as a sidecar writes them
    now: str

    def as_dict(self) -> dict:
        return dict(self.__dict__)


@dataclass
class Diff:
    pairs: list[tuple[int | None, int | None]]    # (old index, new index)
    changes: list[Change]
    bars_old: int
    bars_new: int
    staves_old: int
    staves_new: int

    def changed(self) -> set[Bar]:
        """The bars of the *new* version that differ from the old one."""
        return {(c.part, c.new) for c in self.changes if c.new is not None}

    def as_dict(self) -> dict:
        return {"bars_old": self.bars_old, "bars_new": self.bars_new,
                "staves_old": self.staves_old, "staves_new": self.staves_new,
                "changes": [c.as_dict() for c in self.changes]}


def diff(old: ET.ElementTree, new: ET.ElementTree) -> Diff:
    """Two versions of one piece, bar by bar and staff by staff.

    The bars are lined up as `notes.compare` lines a reading up with its key
    (every staff together, so a bar put in or taken out does not shift every
    bar after it into a difference), which is why this works the same whether
    the new version came from the editor, from an offer taken, or from a file
    corrected in another program and brought back.
    """
    a, b = notes.staves(old), notes.staves(new)
    pairs_new_old = notes.align([s.bars for s in b], [s.bars for s in a])
    pairs = [(j, i) for i, j in pairs_new_old]
    changes: list[Change] = []
    for index in range(max(len(a), len(b))):
        old_staff = a[index] if index < len(a) else None
        new_staff = b[index] if index < len(b) else None
        named = new_staff or old_staff
        for j, i in pairs:
            was = old_staff.bars[j] if old_staff and j is not None and j < len(old_staff.bars) \
                else None
            now = new_staff.bars[i] if new_staff and i is not None and i < len(new_staff.bars) \
                else None
            if was is None and now is None:
                continue
            what = _what_differs(was, now)
            if what:
                changes.append(Change(
                    named.part, named.number, j if was is not None else None,
                    i if now is not None else None, was.number if was else "",
                    now.number if now else "", what,
                    _show(was.notes) if was else "", _show(now.notes) if now else ""))
    return Diff(pairs, changes, max((len(s.bars) for s in a), default=0),
                max((len(s.bars) for s in b), default=0), len(a), len(b))


# ------------------------------------------------------- which bars are truth


@dataclass
class Said:
    """One version, and everything a person said on it.

    `statements` are proofread marks in the order they were made: `{"part":
    id or None for every part, "first": index, "last": index (both None: the
    whole version), "state": "proofread" | "not"}`.  `doubts` is the version's
    sidecar list and `reviews` the answer on each by index.  `remarks` are the
    remarks made on this version that were not withdrawn.  `made` says how the
    version came about: "reading" (an engine), "taken" (an offer a person
    took) or "edited" (an editor, or a corrected file brought in).
    """

    tree: ET.ElementTree
    made: str = "reading"
    statements: list[dict] = field(default_factory=list)
    doubts: list[dict] = field(default_factory=list)
    reviews: dict[int, str] = field(default_factory=dict)
    remarks: list[dict] = field(default_factory=list)
    id: str = ""


@dataclass
class Truth:
    """What is known about the bars of one version."""

    right: dict[Bar, str] = field(default_factory=dict)     # bar -> how it is vouched for
    wrong: dict[Bar, str] = field(default_factory=dict)     # known wrong, not put right: why
    unclear: set[Bar] = field(default_factory=set)          # the page does not settle it

    def by_source(self) -> dict[str, int]:
        return dict(Counter(self.right.values()))

    def as_dict(self) -> dict:
        return {"right": [[p, i, how] for (p, i), how in sorted(self.right.items())],
                "wrong": [[p, i, why] for (p, i), why in sorted(self.wrong.items())],
                "unclear": [[p, i] for p, i in sorted(self.unclear)]}


def _bars_of(tree: ET.ElementTree) -> dict[str, int]:
    return {part.get("id", ""): len(part.findall("measure"))
            for part in tree.getroot().findall("part")}


def bars_covered(statement: dict, sizes: dict[str, int]) -> set[Bar]:
    parts = [statement["part"]] if statement.get("part") else list(sizes)
    out: set[Bar] = set()
    for part in parts:
        size = sizes.get(part, 0)
        first = statement.get("first")
        last = statement.get("last")
        first = 0 if first is None else max(0, int(first))
        last = size - 1 if last is None else min(size - 1, int(last))
        out.update((part, i) for i in range(first, last + 1))
    return out


def truth(chain: list[Said], compare=None, bars_of=None) -> Truth:
    """What a person has vouched for in the last version of `chain`.

    `compare(before, said)` and `bars_of(said)` stand in for `diff` and the
    counting of bars where the caller has the answers already: versions never
    change, and the server is asked this after every mark.

    `chain` runs from a reading to a version made from it, each made from the
    one before.  What was said on an earlier version follows its bar into the
    later ones by lining the two up; a bar with no partner in the later version
    takes nothing with it.

    The rules, each a ruling rather than a measurement (the design note has
    the reasons):

    * a bar inside a range marked proofread is right ("marked");
    * a bar a person rewrote, in an editor or a corrected file, is that
      person's statement of what the page prints ("changed"), and a bar where
      a person took an offer likewise ("taken") -- the later version wins over
      anything said of the bar before;
    * a doubt answered "right" vouches for its bar ("verdict");
    * a doubt answered "corrected" says the person rewrote its bar: the bar is
      right as rewritten ("changed"), over anything said wrong before;
    * a bar remarked wrong, or whose doubt was answered "wrong" or
      "suggestion", is *known wrong* and is nobody's truth however wide the
      range marked round it -- until a later version changes it;
    * "unclear" takes a bar out of both: the page cannot be scored there.
    """
    known = Truth()
    before: Said | None = None
    for said in chain:
        sizes = bars_of(said) if bars_of else _bars_of(said.tree)
        if before is not None:
            between = compare(before, said) if compare else diff(before.tree, said.tree)
            where = {j: i for j, i in between.pairs if i is not None and j is not None}
            changed = between.changed()
            how = TAKEN if said.made == "taken" else CHANGED
            moved = Truth()
            for (part, j), source in known.right.items():
                if j in where:
                    moved.right[(part, where[j])] = source
            for (part, j), why in known.wrong.items():
                if j in where:
                    moved.wrong[(part, where[j])] = why
            moved.unclear = {(part, where[j]) for part, j in known.unclear if j in where}
            for bar in changed:
                moved.wrong.pop(bar, None)
                moved.unclear.discard(bar)
                moved.right[bar] = how
            known = moved
        for statement in said.statements:
            covered = bars_covered(statement, sizes)
            if statement.get("state") == "not":
                for bar in covered:
                    if known.right.get(bar) == MARKED:
                        del known.right[bar]
            else:
                known.right.update({bar: MARKED for bar in covered})
        for index, doubt in enumerate(said.doubts):
            state = said.reviews.get(index, "open")
            if doubt.get("measure") is None or not doubt.get("part"):
                continue
            bars = [(doubt["part"], at) for at in many_bars.of(doubt)]
            if state == "corrected" and len(bars) > 1:
                continue            # (which of them was put right, the edits say)
            for bar in bars:
                if bar[1] >= sizes.get(bar[0], 0):
                    continue
                if state == "right":
                    known.right.setdefault(bar, VERDICT)
                elif state == "corrected":
                    known.wrong.pop(bar, None)
                    known.unclear.discard(bar)
                    known.right[bar] = CHANGED
                elif state in ("wrong", "suggestion"):
                    known.wrong[bar] = f"doubt answered {state}"
                elif state == "unclear":
                    known.unclear.add(bar)
        for remark in said.remarks:
            if remark.get("measure") is None or not remark.get("part"):
                continue
            bar = (remark["part"], int(remark["measure"]))
            if remark.get("kind") == "wrong":
                known.wrong[bar] = "remarked wrong"
            elif remark.get("kind") == "unclear":
                known.unclear.add(bar)
        for bar in list(known.wrong) + list(known.unclear):
            known.right.pop(bar, None)
        for bar in known.unclear:
            known.wrong.pop(bar, None)
        before = said
    return known


# ------------------------------------------------------------------ the score


@dataclass
class KindRecord:
    """One kind of doubt, held against the key."""

    doubts: int = 0
    records: int = 0        # resolved by the ingest, or a list of words: not a question
    no_bar: int = 0         # names no bar
    outside: int = 0        # on a bar nobody vouched for
    on_wrong: int = 0
    on_right: int = 0
    answers: Counter = field(default_factory=Counter)   # what the person pressed

    @property
    def precision(self) -> float | None:
        scored = self.on_wrong + self.on_right
        return self.on_wrong / scored if scored else None

    def as_dict(self) -> dict:
        return {"doubts": self.doubts, "records": self.records, "no_bar": self.no_bar,
                "outside_the_key": self.outside, "on_wrong_bar": self.on_wrong,
                "on_right_bar": self.on_right, "precision": self.precision,
                "answers": dict(self.answers)}


@dataclass
class Score:
    """A reading against what a person vouched for.

    `proofread` counts only the bars *marked proofread*, changed or taken: a
    person went through them, so the figures are an accuracy over those bars.
    `tally` is `notes.compare`'s count over the same bars.  Bars known only
    from a doubt's answer are in `from_doubts` and in no accuracy.
    """

    tally: notes.Tally = field(default_factory=notes.Tally)
    staff_bars: int = 0                 # staff-bars in the key that are vouched for
    staff_bars_right: int = 0           # right in their notes (what `tally` counts)
    # Noteheads and rolls, over the notes that are right, from 2026-11-30: a
    # percussion part is mostly these, and `notes.compare` leaves them out.
    staff_bars_as_printed: int = 0      # right in notes, noteheads and rolls
    heads_differ: int = 0               # right notes whose notehead is not the key's
    heads_printed: int = 0              # right notes the key prints with another head than normal
    heads_printed_right: int = 0
    rolls_differ: int = 0
    rolls_printed: int = 0              # right notes the key prints as a roll
    rolls_printed_right: int = 0
    bars_missing: int = 0               # in the key, not in the reading
    bars_extra: int = 0                 # in the reading, between vouched-for bars, not in the key
    known_wrong_uncorrected: int = 0    # known wrong, truth not given: in no note count
    unclear: int = 0
    sources: dict[str, int] = field(default_factory=dict)
    from_doubts: Counter = field(default_factory=Counter)   # bars known by a verdict only
    kinds: dict[str, KindRecord] = field(default_factory=dict)
    wrong_bars: list[dict] = field(default_factory=list)    # every wrong staff-bar, with its doubts
    wrong_no_doubt: int = 0             # wrong, and no doubt of any kind names the bar
    wrong_no_open_doubt: int = 0        # wrong, and only records name it
    remarks: Counter = field(default_factory=Counter)       # (kind, what) -> how many
    bars_in_key: int = 0                # staff-bars in the whole key version

    @property
    def coverage(self) -> float:
        return self.staff_bars / self.bars_in_key if self.bars_in_key else 0.0

    def as_dict(self) -> dict:
        t = self.tally
        return {
            "notes_right": t.exact, "notes_in_key": t.truth, "notes_read": t.read,
            "note_recall": t.recall if t.truth else None, "note_f1": t.f1 if t.truth else None,
            "staff_bars_in_key_version": self.bars_in_key,
            "staff_bars_vouched_for": self.staff_bars,
            "staff_bars_right": self.staff_bars_right,
            "staff_bars_as_printed": self.staff_bars_as_printed,
            "noteheads_differ": self.heads_differ, "noteheads_printed": self.heads_printed,
            "noteheads_printed_right": self.heads_printed_right,
            "rolls_differ": self.rolls_differ, "rolls_printed": self.rolls_printed,
            "rolls_printed_right": self.rolls_printed_right, "bars_missing": self.bars_missing,
            "bars_extra": self.bars_extra,
            "known_wrong_uncorrected": self.known_wrong_uncorrected, "unclear": self.unclear,
            "vouched_by": self.sources, "known_from_a_doubt_only": dict(self.from_doubts),
            "wrong_bars_no_doubt": self.wrong_no_doubt,
            "wrong_bars_no_open_doubt": self.wrong_no_open_doubt,
            "doubt_kinds": {kind: record.as_dict() for kind, record in sorted(self.kinds.items())},
            "wrong_bars": self.wrong_bars,
            "remarks": {f"{kind}:{what}" if what else kind: n
                        for (kind, what), n in sorted(self.remarks.items())},
        }


def _printed(wanted: notes.Bar, read: notes.Bar, mark: str, plain) -> tuple[int, int, int]:
    """A notehead's shape (`head`) or a roll's strokes (`roll`) over the notes
    of one bar that are right in time, length and line, paired as
    `notes.head_tally` pairs them (the same mark first).  Returns how many of
    those notes differ in the mark, how many the key prints other than
    `plain`, and how many of those the reading has."""
    pool: dict[tuple, list] = {}
    for e in read.notes:
        pool.setdefault(e.key(), []).append(getattr(e, mark))
    differ = special = special_right = 0
    for e in sorted(wanted.notes, key=lambda e: getattr(e, mark) not in pool.get(e.key(), ())):
        have = pool.get(e.key())
        if not have:
            continue
        want = getattr(e, mark)
        got = want if want in have else have[0]
        have.remove(got)
        differ += got != want
        special += want != plain
        special_right += want != plain and got == want
    return differ, special, special_right


def _is_record(doubt: dict) -> bool:
    return bool(doubt.get("resolved")) or doubt.get("kind") == "text"


def score(reading: ET.ElementTree, key: ET.ElementTree, known: Truth,
          doubts: list[dict] | None = None, reviews: dict[int, str] | None = None,
          remarks: list[dict] | None = None) -> Score:
    """Score `reading` against the bars of `key` that `known` vouches for.

    `doubts` is the reading's own sidecar list, `reviews` what a person
    answered on each.  The key is put through `notes.exact_tuplets` first, as
    every key from an engraving program is.  A doubt is "on a wrong bar"
    where the staff it names (any staff of its part where it names none)
    differs from the key in its notes, a notehead's shape or a roll's
    strokes.  The note counts are `notes.compare`'s and so comparable with
    every benchmark; heads and rolls are counted beside them, over the notes
    that are right, and a bar right in its notes and wrong in a head is in
    `wrong_bars` with `what` saying so.  Rests are still not scored.
    """
    doubts, reviews = doubts or [], reviews or {}
    out = Score(sources=known.by_source())
    wanted = notes.staves(notes.exact_tuplets(key))
    got = notes.staves(reading)
    comparison = notes.compare(wanted, got)
    pairs = comparison.pairs                         # (key index, reading index)
    back = {j: i for i, j in pairs if j is not None}  # reading index -> key index or None
    out.bars_in_key = sum(len(s.bars) for s in wanted)
    # A bar known only from a doubt's answer is one the reading doubted: it
    # may stand in the doubts' record and in nothing said of the page.
    surveyed = {bar for bar, how in known.right.items() if how != VERDICT}
    out.from_doubts = Counter({"right": sum(1 for how in known.right.values() if how == VERDICT)})

    named: dict[tuple[str, int], list[int]] = {}     # (part, reading measure) -> doubt indices
    for index, doubt in enumerate(doubts):
        if doubt.get("measure") is not None and doubt.get("part"):
            for at in many_bars.of(doubt):
                named.setdefault((doubt["part"], at), []).append(index)

    wrong_staff_bars: set[tuple[str, int, int]] = set()   # (part, staff, reading index)
    for index, staff in enumerate(wanted):
        read = got[index] if index < len(got) else None
        before_ok = True
        for i, j in pairs:
            if i is None:
                # A bar the reading has and the key has not: extra where the
                # key's bars either side of it are vouched for.
                if read is None or j is None or j >= len(read.bars):
                    continue
                after = next((a for a, _ in pairs[pairs.index((i, j)) + 1:] if a is not None), None)
                if before_ok and (after is None or (staff.part, after) in surveyed):
                    out.bars_extra += 1
                    out.tally.add(notes.bar_tally(None, read.bars[j]))
                    wrong_staff_bars.add((staff.part, staff.number, j))
                continue
            before_ok = (staff.part, i) in surveyed
            if i >= len(staff.bars) or (staff.part, i) not in known.right:
                continue
            bar = read.bars[j] if read is not None and j is not None and j < len(read.bars) \
                else None
            one = notes.bar_tally(staff.bars[i], bar)
            noted = bool(one.bars_exact)
            heads = _printed(staff.bars[i], bar, "head", "normal") if bar else (0, 0, 0)
            rolls = _printed(staff.bars[i], bar, "roll", 0) if bar else (0, 0, 0)
            what = ([] if noted else ["notes"]) + (["noteheads"] if heads[0] else [])                 + (["rolls"] if rolls[0] else [])
            exact = not what
            if (staff.part, i) in surveyed:
                out.tally.add(one)
                out.staff_bars += 1
                out.staff_bars_right += noted
                out.staff_bars_as_printed += exact
                out.bars_missing += one.bars_missing
                out.heads_differ += heads[0]
                out.heads_printed += heads[1]
                out.heads_printed_right += heads[2]
                out.rolls_differ += rolls[0]
                out.rolls_printed += rolls[1]
                out.rolls_printed_right += rolls[2]
            if not exact:
                if j is not None:
                    wrong_staff_bars.add((staff.part, staff.number, j))
                if (staff.part, i) in surveyed:
                    listed = named.get((staff.part, j), []) if j is not None else []
                    listed = [d for d in listed
                              if doubts[d].get("staff") in (None, staff.number)]
                    out.wrong_bars.append({
                        "part": staff.part, "staff": staff.number, "key_measure": i,
                        "reading_measure": j, "number": staff.bars[i].number, "what": what,
                        "wanted": _show(staff.bars[i].notes),
                        "read": _show(bar.notes) if bar else "",
                        "doubts": [doubts[d].get("kind") for d in listed]})
                    if not listed:
                        out.wrong_no_doubt += 1
                    elif all(_is_record(doubts[d]) for d in listed):
                        out.wrong_no_open_doubt += 1

    # Bars a person called wrong and never put right: wrong for the doubts'
    # record, and counted, but there is no truth to score their notes by.
    still_wrong_in_reading: set[tuple[str, int]] = set()
    forward = {i: j for i, j in pairs if i is not None}
    for (part, i) in known.wrong:
        j = forward.get(i)
        if j is not None:
            still_wrong_in_reading.add((part, j))
    out.known_wrong_uncorrected = len(known.wrong)
    out.unclear = len(known.unclear)

    for index, doubt in enumerate(doubts):
        record = out.kinds.setdefault(doubt.get("kind") or "?", KindRecord())
        record.doubts += 1
        answer = reviews.get(index, "open")
        if answer != "open":
            record.answers[answer] += 1
        if _is_record(doubt):
            record.records += 1
        if doubt.get("measure") is None or not doubt.get("part"):
            record.no_bar += 1
            continue
        part, bars = doubt["part"], many_bars.of(doubt)
        if any((part, j) in still_wrong_in_reading for j in bars):
            record.on_wrong += 1
            continue
        staffs = [s.number for s in got if s.part == part]
        on = [n for n in staffs if doubt.get("staff") in (None, n)]
        if any((part, n, j) in wrong_staff_bars for n in on for j in bars):
            record.on_wrong += 1
        elif all(back.get(j) is not None and (part, back[j]) in known.right for j in bars):
            record.on_right += 1
        else:
            record.outside += 1

    for remark in remarks or []:
        out.remarks[(remark.get("kind") or "note", remark.get("what") or "")] += 1
    return out


def best_key(candidates: dict[str, tuple[list[Said], float]]) -> str | None:
    """Which version to use as a piece's key: the one with the most bars a
    person went through (marked, changed or taken), the newest of those that
    tie; None where no version has any.  `candidates` maps a version's id to
    its chain from a reading and when it was made."""
    best, best_rank = None, None
    for version, (chain, created) in candidates.items():
        known = truth(chain)
        through = sum(1 for how in known.right.values() if how != VERDICT)
        if not through and not known.right and not known.wrong:
            continue
        rank = (through, len(known.right) + len(known.wrong), created)
        if best_rank is None or rank > best_rank:
            best, best_rank = version, rank
    return best


def report(title: str, result: Score) -> str:
    """The score of one piece as lines to print."""
    t = result.tally
    lines = [title]
    if not result.staff_bars and not result.kinds:
        return title + "\n  nothing was proofread and no doubt was answered: no key here"
    if result.staff_bars:
        lines.append(
            f"  proofread: {result.staff_bars} of {result.bars_in_key} staff-bars "
            f"({result.coverage:.0%} of the piece; "
            + ", ".join(f"{n} {how}" for how, n in sorted(result.sources.items())
                        if how != VERDICT) + ")")
        lines.append(f"  notes: {t.exact} right of {t.truth} in the proofread bars"
                     + (f" ({t.recall:.3f}); {t.read} read, F1 {t.f1:.3f}" if t.truth else ""))
        lines.append(
            f"  bars: {result.staff_bars_right} right of {result.staff_bars}"
            + (f", {result.bars_missing} missing from the reading" if result.bars_missing else "")
            + (f", {result.bars_extra} in the reading that the original does not print"
               if result.bars_extra else ""))
        if result.heads_printed or result.heads_differ:
            lines.append(
                f"  noteheads: {result.heads_printed_right} right of {result.heads_printed} "
                f"printed other than normal; {result.heads_differ} of the right notes "
                "have another head than the original")
        if result.rolls_printed or result.rolls_differ:
            lines.append(
                f"  rolls: {result.rolls_printed_right} right of {result.rolls_printed} printed; "
                f"{result.rolls_differ} of the right notes differ in their strokes")
        if result.staff_bars_as_printed != result.staff_bars_right:
            lines.append(f"  bars right in notes, noteheads and rolls: "
                         f"{result.staff_bars_as_printed} of {result.staff_bars}")
        wrong = len(result.wrong_bars)
        lines.append(f"  wrong bars with no doubt at all: {result.wrong_no_doubt} of {wrong}"
                     + (f" (and {result.wrong_no_open_doubt} named only by a record of a change)"
                        if result.wrong_no_open_doubt else ""))
    else:
        lines.append("  no bar was marked proofread or corrected: no accuracy, "
                     "only the doubts' record below")
    if result.known_wrong_uncorrected:
        lines.append(f"  {result.known_wrong_uncorrected} bar(s) called wrong and not put right: "
                     "counted against their doubts, in no note count (the notes figure "
                     "leaves them out, so it is too kind by that much)")
    if result.unclear:
        lines.append(f"  {result.unclear} bar(s) the original itself does not settle: left out")
    if result.from_doubts.get("right"):
        lines.append(f"  {result.from_doubts['right']} bar(s) known only from a doubt answered "
                     "right: in the doubts' record, in no accuracy")
    if result.kinds:
        lines.append("  doubt kind                      doubts  on wrong  on right  precision  "
                     "outside key  no bar  answers")
        for kind, record in sorted(result.kinds.items(), key=lambda item: -item[1].doubts):
            precision = "    -" if record.precision is None else f"{record.precision:5.0%}"
            answers = " ".join(f"{state}={n}" for state, n in sorted(record.answers.items()))
            lines.append(f"  {kind:<30} {record.doubts:>7} {record.on_wrong:>9} "
                         f"{record.on_right:>9}      {precision} {record.outside:>12} "
                         f"{record.no_bar:>7}  {answers}")
    if result.remarks:
        lines.append("  remarks: " + ", ".join(
            f"{n} {kind}" + (f" ({what})" if what else "")
            for (kind, what), n in sorted(result.remarks.items())))
    return "\n".join(lines)


def said_from(entry: dict[str, Any], tree: ET.ElementTree, doubts: list[dict],
              remarks: list[dict]) -> Said:
    """A `Said` from one version's entry in a bundle's manifest."""
    return Said(tree=tree, made=entry.get("made", "reading"),
                statements=list(entry.get("proofread", [])), doubts=doubts,
                reviews={int(k): v for k, v in (entry.get("reviews") or {}).items()},
                remarks=[r for r in remarks if r.get("version_id") == entry.get("id")],
                id=entry.get("id", ""))
