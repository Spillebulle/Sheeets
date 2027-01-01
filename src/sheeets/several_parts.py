"""A file that holds more than one printed part, read as the parts it holds.

`read` stands in front of the readers (`two_engines.read_with_two_engines`,
`transcribe.transcribe`).  It looks at the sheets first: a sheet of two cards
or two facing pages is cut (`sheets`), a card printed twice is in the reading
once with its other print as a second reading of it (`beside`), and the pages
are told apart by what stands at their heads (`printed_parts`).  A
file of one part on whole pages is handed on exactly as it came.  Otherwise
each printed part is read as a piece of its own, so that its bar numbers, its
clef and its instrument are its own, and the readings are set under one another
in one file, a part each, all from their own bar 1.

Bars are put in only to fill the shorter parts at the end, which MusicXML
needs; the sidecar says how many each part printed and which pages it came
from.

A page's span in the sidecar then says whose it is (`part`, and `box` where
the page is a piece of its sheet).  Neither is written for an ordinary file.
"""

from __future__ import annotations

import copy
import json
import re
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import replace
from pathlib import Path
from typing import Callable, Mapping, Sequence

from . import beside, dropped_bars, grouped, missing_bars, printed_parts, sheets, transcribe as transcribe_mod
from .recognize import movements
from .transcribe import PAGE_FAILED, Doubt, PageRead, TranscribeResult

SEVERAL = "several-parts"
CUT = "sheet-cut"
LATER = "part-begins-later"

# The id of a bar that is in a part only because MusicXML wants every part as
# long as the longest begins with this: it is no bar of that part, and nothing
# was read there.  Agreed with the app, which draws and counts none of them.
FILLED = "filled-"
IN_FILE = "sheeets-printed-parts"

# What an engine calls a part it was told no name of.
_NO_NAME = re.compile(r"^\W*(?:part|voice|music|instrument|staff|p)?\W*\d*\W*$", re.I)


# ------------------------------------------------------------ looking at pages


UPPER = 0.5            # as much of a page as is looked at: its first staff is there


class _Upper:
    """The upper part of a source's pages, their one-line staves with four
    lines drawn round them for the staff finder: a drum part's page has no
    other staff to stand over."""

    def __init__(self, source, share: float) -> None:
        self._source, self._share = source, share

    def __getattr__(self, name):
        return getattr(self._source, name)

    @property
    def name(self) -> str:
        return self._source.name

    def page_count(self) -> int:
        return self._source.page_count()

    def load(self, index: int, dpi: float):
        from .render import staff_round_single_lines

        page = self._source.load(index, dpi)
        page = replace(page, array=page.array[:round(page.array.shape[0] * self._share)])
        try:
            return replace(page, array=staff_round_single_lines(page.array))
        except Exception:
            return page


def head_of(source, index: int, dpi: float = 300.0) -> printed_parts.Head:
    """What a page prints over its first staff.  A page that cannot be looked
    at says nothing, and so goes with the page before it."""
    from .front_read import page_lines, with_drum_staves
    from .pipeline import analyse

    try:
        for share in (UPPER, 1.0):
            _source, detected, used = analyse(_Upper(source, share), pages=[index], dpi=dpi)
            page = detected[0]
            if page.systems:
                break
        else:
            page = with_drum_staves(page)
            if not page.systems:
                return printed_parts.Head(index, systems=0)
        width = page.image.shape[1]
        space = max(page.space, 1.0)
        top = page.systems[0].staves[0].top
        lines = tuple(
            printed_parts.Line(line.text, line.height / space, line.box[0] / width,
                               line.box[2] / width, (top - line.box[3]) / space, line.confidence)
            for line in page_lines(page, source, used, kinds=("head",)) if line.confidence >= 0.3)
        margin = min(staff.x0 for system in page.systems for staff in system.staves) / width
        return printed_parts.Head(index, lines, margin, len(page.systems))
    except Exception:
        return printed_parts.Head(index)


# --------------------------------------------------------- one file out of many


def _renamed(root: ET.Element, taken: int) -> dict[str, str]:
    """Give a reading's parts the ids that follow `taken` others; old -> new."""
    ids = {}
    for at, entry in enumerate(root.findall("part-list/score-part"), start=taken + 1):
        old, new = entry.get("id", ""), f"P{at}"
        ids[old] = new
        entry.set("id", new)
        inner = {}
        for node in entry.iter():
            was = node.get("id")
            if node is not entry and was:
                inner[was] = new + was[len(old):] if was.startswith(old) else f"{new}-{was}"
                node.set("id", inner[was])
        for part in root.findall("part"):
            if part.get("id") == old:
                for played in part.iter("instrument"):
                    if played.get("id") in inner:
                        played.set("id", inner[played.get("id")])
    parts = root.findall("part")
    was = [part.get("id", "") for part in parts]
    for part, old in zip(parts, was):
        part.set("id", ids.get(old, old))
    return ids


def _filled(parts: Sequence[ET.Element], leads: Sequence[int] = (), base: int = 1) -> None:
    """Every part as long as the longest: empty bars before a part that begins
    `leads` bars later than the first, numbered from `base`, and at the end of
    those that stop sooner.  Each is of the length, and has the time signature,
    of a part that has music there."""
    leads = list(leads) or [0] * len(parts)
    own = [part.findall("measure") for part in parts]
    ends = [lead + len(bars) for lead, bars in zip(leads, own)]
    for part, bars, lead, end in zip(parts, own, leads, ends):
        def like(at: int) -> ET.Element:
            for other, first, last in zip(own, leads, ends):
                if first <= at < last:
                    return other[at - first]
            return bars[0]                              # before every part's first bar

        def blank(at: int) -> ET.Element:
            model = like(at)
            made = transcribe_mod._blank_measure(model)
            made.set("number", str(base + at) if at < lead else model.get("number", str(base + at)))
            made.set("id", f"{FILLED}{part.get('id', '')}-{at + 1}")
            time = model.find("attributes/time")
            if time is not None:
                attributes = ET.Element("attributes")
                attributes.append(copy.deepcopy(time))
                made.insert(0, attributes)
            return made

        before = [blank(at) for at in range(lead)]
        if before:          # the part's own first bar says what it is written in, and so must its first
            stated = before[0].find("attributes")
            if stated is None:
                stated = ET.Element("attributes")
                before[0].insert(0, stated)
            time = stated.find("time")
            stated[:] = []
            for node in (n for a in bars[0].findall("attributes") for n in a):
                if node.tag != "time" and node.tag != "measure-style":
                    stated.append(copy.deepcopy(node))
            time = time if time is not None else copy.deepcopy(bars[0].find("attributes/time"))
            if time is not None:
                stated.insert(next((k for k, n in enumerate(stated) if n.tag not in
                                    ("divisions", "key")), len(stated)), time)
        at = list(part).index(bars[0]) if bars else len(part)
        for k, made in enumerate(before):
            part.insert(at + k, made)
        for place in range(end, max(ends)):
            part.append(blank(place))


def _sums(dicts: Sequence[Mapping | None]) -> dict | None:
    """Counts added up; anything that is not a count is the first's."""
    held = [d for d in dicts if d]
    if not held:
        return None
    out: dict = {}
    for one in held:
        for key, value in one.items():
            if isinstance(value, (int, float)) and not isinstance(value, bool) and key in out:
                out[key] += value
            else:
                out.setdefault(key, value)
    return out


def _joined_blocks(blocks: Sequence[tuple[Mapping | None, str]]) -> dict | None:
    """Several sidecar blocks as one: the first's fields, everybody's lists.
    An entry of a list says whose it is where it did not."""
    held = [(dict(block), part) for block, part in blocks if block]
    if not held:
        return None
    out = dict(held[0][0])
    for key in {k for block, _ in held for k, v in block.items() if isinstance(v, list)}:
        out[key] = []
        for block, part in held:
            for one in block.get(key) or []:
                out[key].append({**one, "part": one.get("part") or part}
                                if isinstance(one, dict) and "measure" in one else one)
    return out


def under_one_another(read: Sequence[tuple[printed_parts.Part, TranscribeResult]],
                      begins: Sequence[int | None] = (),
                      ) -> tuple[ET.ElementTree, TranscribeResult, list[int], list[int]]:
    """The readings of a file's printed parts as one score, and one result:
    every doubt, span and count under its new part.  Also how many bars each
    printed part had, and how many of the file's stand before its first.

    `begins`: the number the original prints for a part's first bar here,
    where that is not the part's own bar 1.  It is numbered from there and, in
    parts of one piece, stands against the same bar of the others."""
    trees = [ET.parse(result.musicxml) for _part, result in read]
    target = movements._common_divisions([tree.getroot() for tree in trees])
    root = copy.copy(trees[0].getroot())
    for part in list(root.findall("part")):
        root.remove(part)
    listing = root.find("part-list")
    listing = ET.Element("part-list") if listing is None else listing
    fresh = ET.Element("part-list")
    if root.find("part-list") is None:
        root.append(fresh)
    else:
        root[list(root).index(listing)] = fresh

    # one title read two ways on two pages (a letter apart) is one title
    titles: list[str] = []
    for part, _ in read:
        if part.title and not any(printed_parts._same_text(part.title, one) for one in titles):
            titles.append(part.title)
    several_titles = len(titles) > 1
    begins = [number or 1 for number in begins] or [1] * len(read)
    base = 1 if several_titles else min(begins)
    leads = [0 if several_titles else number - base for number in begins]
    everywhere: list[int] = []
    names: Counter = Counter()
    parts, pages, doubts, warnings, bars = [], [], [], [], []
    confirmed: set[tuple[str, int]] = set()
    fronts, texts = [], []
    for (printed, result), tree, number, lead in zip(read, trees, begins, leads):
        mine = tree.getroot()
        for part in mine.findall("part"):
            movements._rescale(part, target)
        ids = _renamed(mine, len(parts))
        first = next(iter(ids.values()), f"P{len(parts) + 1}")
        for entry in mine.findall("part-list/score-part"):
            name = entry.find("part-name")
            if name is None:
                name = ET.Element("part-name")
                entry.insert(0, name)
            said = (name.text or "").strip()
            alone = len(mine.findall("part")) == 1
            label = printed.name if printed.name and (alone or _NO_NAME.match(said)) else \
                "" if _NO_NAME.match(said) else said
            label = label or f"Part {len(bars) + 1}"
            if several_titles and printed.title:
                label = f"{printed.title}: {label}"
            names[label] += 1
            name.text = label if names[label] == 1 else f"{label} ({names[label]})"
            fresh.append(entry)
        own = mine.findall("part")
        bars.append(max((len(p.findall("measure")) for p in own), default=0))
        parts += own
        everywhere += [lead] * len(own)
        again = min((_begins_again(p) for p in own), default=0)
        if number > 1:
            for measure in (m for p in own for m in p.findall("measure")[:again]):
                if (measure.get("number") or "").isdigit():
                    measure.set("number", str(int(measure.get("number")) + number - 1))
        pages += [replace(span, part=first, first_measure=span.first_measure + lead)
                  for span in result.pages]
        doubts += [_moved(d, ids, lead, number - 1 if (d.measure or 0) < again else 0) for d in result.doubts]
        warnings += [f"{printed.name or 'part ' + str(len(bars))}: {line}"
                     for line in result.warnings]
        confirmed |= {(ids.get(part, part), at + lead) for part, at in result.confirmed}
        fronts.append((_later(result.front_matter, lead), first))
        texts.append((_later(result.staff_text, lead), first))
    _filled(parts, everywhere, base)
    for part in parts:
        root.append(part)
    whole = ET.ElementTree(root)
    made = replace(
        read[0][1], parts=transcribe_mod._describe_parts(whole),
        measures=max(n + lead for n, lead in zip(bars, leads)), pages=pages,
        doubts=doubts, warnings=warnings, preview=None,
        compared=sum(r.compared for _, r in read), agreed=sum(r.agreed for _, r in read),
        unchecked=sum(r.unchecked for _, r in read), confirmed=confirmed,
        front_matter=_joined_blocks(fronts), staff_text=_joined_blocks(texts),
        drawing=_sums([r.drawing for _, r in read]))
    return whole, made, bars, leads


def _begins_again(part: ET.Element) -> int:
    """The bar whose number is the first to go down, a next tune's (`begins_again`): from there on the page
    counts from 1 whatever bar the part itself began at.  Where none does, the number of bars."""
    numbers = [int(m.get("number")) if (m.get("number") or "").isdigit() else None for m in part.findall("measure")]
    return next((k for k, (a, b) in enumerate(zip(numbers, numbers[1:]), 1) if a is not None and b is not None and b < a), len(numbers))


def _moved(doubt: Doubt, ids: Mapping[str, str], lead: int, more: int) -> Doubt:
    """A doubt of one part, at its place in the file.  One that names no part
    (the list of a part's titles and names) is that part's all the same: taken
    out as a piece of its own, a part takes its own doubts with it."""
    number = doubt.number
    if more and (number or "").isdigit():
        number = str(int(number) + more)
    if more:
        doubt = replace(doubt)
        dropped_bars.retell([doubt], {str(k): str(k + more) for k in range(2000)})
    return replace(doubt, part=ids.get(doubt.part, doubt.part) if doubt.part else next(iter(ids.values()), None),
                   measure=None if doubt.measure is None else doubt.measure + lead, number=number,
                   bars=None if doubt.bars is None else [k + lead for k in doubt.bars],
                   repeats=None if doubt.repeats is None else [k + lead for k in doubt.repeats],
                   heads=None if doubt.heads is None else [[head[0] + lead, *head[1:]] for head in doubt.heads])


def _later(block: Mapping | None, lead: int) -> dict | None:
    """A sidecar block whose entries' bars stand `lead` further on."""
    if not block or not lead:
        return dict(block) if block else None
    return {key: [{**one, "measure": one["measure"] + lead}
                  if isinstance(one, dict) and isinstance(one.get("measure"), int) else one
                  for one in value] if isinstance(value, list) else value
            for key, value in block.items()}


def begins_at(source, part: printed_parts.Part) -> tuple[int | None, bool]:
    """(the number the original prints for the first bar of a part whose own
    first page is not in the file, whether the lines after it bear it out).

    Where the lines are numbered it is the first of their run.  A part that
    numbers every tenth bar has no run: there it is the one number printed over
    the line's first bar."""
    from . import barnum
    from .pipeline import analyse

    try:
        _source, detected, _dpi = analyse(source, pages=list(part.pages), dpi=300.0)
        facts = barnum.survey(detected, starts_the_piece=False)
        from . import reconcile

        if facts and facts[0].number and reconcile.numbers_are_worth_using(facts):
            return (facts[0].number if facts[0].number > 1 else None), True
        staff = detected[0].systems[0].staves[0]
        over = [c.value for c in barnum.read_candidates(detected[0].image, staff.x0, int(staff.top), staff.space)
                if -1.0 <= (c.x - staff.x0) / staff.space <= FIRST_BAR and 1 < c.value < 1000]
        return (over[0], False) if len(over) == 1 else (None, False)
    except Exception:
        return None, False


FIRST_BAR = 5.0        # a number over a line's first bar begins within this many spaces of its left end


def later_doubts(read, begins: Sequence[tuple[int | None, bool]], made: TranscribeResult,
                 leads: Sequence[int], firsts: Sequence[str]) -> list[Doubt]:
    """Each part whose own first page is not in the file."""
    out = []
    for (part, result), (number, sure), lead, first in zip(read, begins, leads, firsts):
        if part.opens or not (number or (part.at or 0) > len(part.pages)):
            continue
        name = part.name or "a printed part"
        page = result.pages[0].page if result.pages else None
        if number:
            out.append(Doubt(
                LATER, f"{name} begins at bar {number} in the original: its first "
                f"{number - 1} bar(s) are on a page that is missing from the original, and they "
                "are not in the reading",
                page=page, part=first, measure=lead, number=str(number),
                resolved=f"numbered from {number}, as the original prints" if sure else ""))
        else:
            out.append(Doubt(
                LATER, f"{name} begins on a later page of its own in the original, and no number "
                "was read over its first bar; it is numbered from 1", page=page, part=first,
                measure=lead, number="1"))
    return out


EQUALLY_LONG = "every part of this movement holds equally many bars: none is missing here"


def _movements(read: Sequence[tuple[printed_parts.Part, TranscribeResult]],
               begins: Sequence[int | None]) -> list[list[int]]:
    """The parts, by their place in `read`, that stand under one title."""
    groups: list[list[int]] = []
    for k, (part, _result) in enumerate(read):
        if not part.title or not part.opens and not begins[k]:
            continue
        mine = next((g for g in groups if printed_parts._same_text(read[g[0]][0].title, part.title)), None)
        if mine is None:
            groups.append([k])
        else:
            mine.append(k)
    return groups


def settle_lengths(read: Sequence[tuple[printed_parts.Part, TranscribeResult]], bars: Sequence[int],
                   begins: Sequence[int | None], firsts: Sequence[str], doubts: Sequence[Doubt]) -> None:
    """Answer, in place, "about 5 bars of this page may be missing" (a count of
    the barlines the detector saw, `missing_bars`, which names no bar) where
    every other part of the movement is as long as this one.

    A part's last line has no number after it, so nothing else here answers
    it.  Not where another check says the part's own bars are not as the
    original counts them."""
    for group in _movements(read, begins):
        if len(group) < 2 or len({(begins[k] or 1) + bars[k] for k in group}) > 1:
            continue
        mine = {firsts[k] for k in group}
        off = {d.part for d in doubts if d.kind == transcribe_mod.BAR_COUNT and not d.resolved}
        for doubt in doubts:
            if doubt.kind == missing_bars.KIND and not doubt.resolved and doubt.measure is None \
                    and doubt.part in mine - off:
                doubt.resolved, doubt.suggestions = EQUALLY_LONG, []


def length_doubts(read: Sequence[tuple[printed_parts.Part, TranscribeResult]], bars: Sequence[int],
                  begins: Sequence[int | None], firsts: Sequence[str]) -> list[Doubt]:
    """Players of one movement count the same bars: a part that ends at another
    bar than the others is said.

    The one check on a part's last line, which no printed number comes after
    (four parts of one movement ended at 73, 84, 84 and 86 where all print 88,
    and three of them were called settled; 2027-01-01).  Parts are of one
    movement where the title over them is the same.  Where more than half end
    at one bar the others are said; otherwise every part shorter than the
    longest, since bars are lost far oftener than made up."""
    out = []
    for group in _movements(read, begins):
        ends = {k: (begins[k] or 1) + bars[k] - 1 for k in group}
        if len(set(ends.values())) < 2:
            continue
        common, many = Counter(ends.values()).most_common(1)[0]
        right = common if 2 * many > len(group) else max(ends.values())
        like = [read[k][0].name or "a part without a name" for k in group if ends[k] == right]
        others = " and ".join(repr(name) for name in like[:2]) + (f" and {len(like) - 2} more" if len(like) > 2 else "")
        for k in group:
            if ends[k] == right:
                continue
            part, result = read[k]
            far = abs(right - ends[k])
            out.append(Doubt(
                transcribe_mod.BAR_COUNT,
                f"{part.name or 'this part'} ends at bar {ends[k]} in the reading and {others} of the same "
                f"movement at bar {right}.  Parts of one movement are equally long, so {far} bar(s) "
                + (f"are missing here or too many in {'that one' if len(like) == 1 else 'those'}"
                   if ends[k] < right else "too many are here"),
                page=result.pages[0].page if result.pages else None, part=firsts[k],
                suggestions=["compare this part's last bar number with the original's"]))
    return out


# ------------------------------------------------------------------ cut sheets


def _to_sheets(result: TranscribeResult, kept: Sequence[sheets.Printed]) -> TranscribeResult:
    """A reading of the cut pages, its pages said as the sheets they are on."""
    def sheet(page: int | None) -> int | None:
        return kept[page - 1].sheet + 1 if page and 1 <= page <= len(kept) else page

    def words(text: str) -> str:
        return re.sub(r"\bpage (\d+)\b", lambda m: f"page {sheet(int(m[1]))}", text or "")

    def moved(block: Mapping | None, fractions: bool) -> dict | None:
        """A sidecar block's pages and boxes; a box in pixels of the cut page
        has no place on the sheet and is left out."""
        def one(value):
            if isinstance(value, list):
                return [one(v) for v in value]
            if not isinstance(value, dict):
                return value
            out = {k: one(v) if isinstance(v, (dict, list)) and k != "box" else v
                   for k, v in value.items()}
            page = out.get("page")
            if isinstance(page, int) and 1 <= page <= len(kept):
                if out.get("box") and not kept[page - 1].whole:
                    if fractions:
                        out["box"] = [round(v, 4) for v in kept[page - 1].on_sheet(out["box"])]
                    else:
                        del out["box"]
                out["page"] = sheet(page)
            return out
        return one(block) if block else None

    pages = [replace(span, page=sheet(span.page),
                     box=None if kept[span.page - 1].whole else
                     [round(v, 4) for v in kept[span.page - 1].box]) for span in result.pages]
    doubts = [replace(d, page=sheet(d.page), detail=words(d.detail)) for d in result.doubts]
    return replace(result, pages=pages, doubts=doubts,
                   warnings=[words(line) for line in result.warnings],
                   front_matter=moved(result.front_matter, True),
                   staff_text=moved(result.staff_text, False))


def cut_doubts(printed: Sequence[sheets.Printed],
               parts: Sequence[printed_parts.Part] = ()) -> list[Doubt]:
    """What was done with each sheet that is not one page."""
    out = []
    for sheet in sorted({p.sheet for p in printed}):
        mine = [p for p in printed if p.sheet == sheet]
        if len(mine) < 2:
            continue
        copies = sum(p.copy_of is not None for p in mine)
        shape = "two facing pages" if _facing(mine) else f"{len(mine)} separate cards"
        if copies == len(mine) - 1:
            said = ("both" if copies == 1 else "all") + " with the same name and the same music; " \
                "it is in the reading once"
            done = "the copy left out" if copies == 1 else "the copies left out"
        elif copies:
            said = f"{copies} of them a copy of another, with the same name and the same music; " \
                "each is in the reading once"
            done = "read apart, the copies left out" if copies > 1 else "read apart, the copy left out"
        else:
            said = "read " + ("left, then right" if _facing(mine) else "from the top")
            done = "read apart"
        here = [part.name for part in parts
                if part.name and any(printed[k].sheet == sheet for k in part.pages)]
        twice = sorted({name for name in here if here.count(name) > 1})
        if twice:
            said += "; " + " and ".join(repr(name) for name in twice) + " stands on more than one " \
                "of them, not with the very same music, so each is a part of its own"
        out.append(Doubt(CUT, f"this sheet holds {shape}, {said}", page=sheet + 1, resolved=done))
    return out


def _facing(mine: Sequence[sheets.Printed]) -> bool:
    """Whether a cut sheet's pages stand side by side, as tall as the sheet."""
    return mine[0].box[2] < 1.0 and mine[0].box[0] == 0.0 and \
        all(p.box[1] == 0.0 and p.box[3] == 1.0 for p in mine)


def _pages_said(pages: Sequence[int]) -> str:
    pages = sorted(set(pages))
    if len(pages) == 1:
        return f"page {pages[0]}"
    if pages == list(range(pages[0], pages[-1] + 1)):
        return f"pages {pages[0]} to {pages[-1]}"
    return "pages " + ", ".join(map(str, pages))


# --------------------------------------------------------------------- reading


def look(source, indices: Sequence[int], say=lambda _line: None
         ) -> tuple[list[sheets.Printed], list[printed_parts.Part] | None]:
    """(the printed pages of these sheets, the printed parts they make up).
    The parts' pages are places among the pages that are read; None where a
    sheet was cut, whose pages have to be written before they can be read."""
    printed = sheets.of(source, indices)
    if any(not p.whole for p in printed):
        return printed, None
    if len(printed) < 2:
        return printed, [printed_parts.Part([p.sheet for p in printed])]
    return printed, printed_parts.split([head_of(source, p.sheet) for p in printed])


def parts_of(opened, printed: Sequence[sheets.Printed]) -> list[printed_parts.Part]:
    """The printed parts of a file with cut sheets, `opened` once its pages
    are written one by one: their pages are places among `printed`.

    A copy is in none of them: the same part printed twice on a sheet is in
    the reading once (the owner, 2027-01-01: split it "just when it's actually
    split").  Two cards of one name on one sheet that are not copies, each
    under a title of its own, are two parts: a part goes on from sheet to
    sheet, not from a card to the titled card under it."""
    first = [k for k, p in enumerate(printed) if p.copy_of is None]
    if len(first) < 2:
        return [printed_parts.Part(list(first), *_said(opened, first, len(printed)))]
    heads = {k: head_of(opened, k) for k in first}
    out = []
    for part in printed_parts.split([heads[k] for k in first]):
        at = part.pages[0]
        pages = [[at]]
        for k in part.pages[1:]:
            sheet = [p for p in printed if p.sheet == printed[k].sheet]
            titles = [printed_parts.title_of(heads[j])[0] for j in (pages[-1][-1], k)]
            if printed[k].sheet == printed[pages[-1][-1]].sheet and not _facing(sheet) and all(titles):
                pages.append([])
            pages[-1].append(k)
        for mine in pages:
            title, size = printed_parts.title_of(heads[mine[0]])
            out.append(part if len(pages) == 1 else replace(
                part, pages=mine, names=printed_parts.names_of(heads[mine[0]]) or part.names,
                title=title or part.title, size=size or part.size,
                corner=printed_parts.corner_of(heads[mine[0]]), opens=part.opens or mine is not pages[0]))
    return out


def _copy_of(part: printed_parts.Part, printed: Sequence[sheets.Printed]) -> list[int] | None:
    """The pages of the other print of this part; None unless every page of it
    is printed twice."""
    starts = {}
    for k, p in enumerate(printed):
        starts.setdefault(p.sheet, k)
    out = []
    for page in part.pages:
        twin = next((k for k, p in enumerate(printed) if p.copy_of is not None
                     and starts[p.sheet] + p.copy_of == page), None)
        if twin is None:
            return None
        out.append(twin)
    return out


def _said(opened, first: Sequence[int], pages: int) -> tuple:
    """The name and title of the one page a sheet prints several times."""
    if pages < 2 or not first:
        return ()
    head = head_of(opened, first[0])
    return (printed_parts.names_of(head), *printed_parts.title_of(head))


def read(source: str | Path, reader: Callable[..., TranscribeResult], out: str | Path,
         workdir: str | Path | None = None, pages: str | Sequence[int] | None = None,
         preview: bool = True, progress=None, **options) -> TranscribeResult:
    """Read `source` with `reader`, each printed part in it on its own."""
    from .sources import open_source, parse_pages

    say = progress or (lambda _line: None)
    whole = dict(out=out, workdir=workdir, preview=preview, progress=progress, **options)
    if pages is not None:
        whole["pages"] = pages
    try:
        opened = open_source(source)
        indices = parse_pages(pages, opened.page_count()) if pages is None or \
            isinstance(pages, str) else [int(i) for i in pages]
        printed, parts = look(opened, indices)
    except Exception as exc:        # looking first is never why a piece is not read
        say(f"the pages were not looked through for several parts ({exc})")
        return reader(source, **whole)
    if parts is not None and len(parts) <= 1:
        return reader(source, **whole)

    out, given = Path(out), source
    temporary = None if workdir else tempfile.TemporaryDirectory(prefix="sheeets-parts-")
    holder = Path(workdir or temporary.name)
    try:
        kept = None
        if parts is None:
            kept = printed
            holder = holder / "cut"
            source = sheets.write(source, kept, holder / "pages.pdf")
            opened = open_source(source)
            parts = parts_of(opened, kept)
            for doubt in cut_doubts(printed, parts):
                say(f"page {doubt.page}: {doubt.detail}")
        return _read_each(given, source, reader, parts, printed, kept, holder, out, preview, say,
                          dict(progress=progress, **options))
    finally:
        if temporary is not None:
            temporary.cleanup()


def _read_each(given, source, reader, parts, printed, kept, holder: Path, out: Path, preview: bool,
               say, options: dict) -> TranscribeResult:
    def sheet(index: int) -> int:                 # 1-based, as a page is said
        return (kept[index].sheet if kept else index) + 1

    if len(parts) > 1:
        say(f"{len(parts)} printed parts in this file: " + "; ".join(
            f"{part.name or 'a part whose name was not read'} "
            f"({_pages_said([sheet(p) for p in part.pages])})" for part in parts))
    read: list[tuple[printed_parts.Part, TranscribeResult]] = []
    others: list[dict] = []                       # each part's other readings, laid beside it
    failed: list[Doubt] = []
    broke: Exception | None = None
    for at, part in enumerate(parts, start=1):
        if len(parts) > 1:
            say(f"part {at} of {len(parts)}: {part.name or 'name not read'}")
        folder = holder / f"part-{at:02d}"
        # Told only where it is not what the reader would take it for.
        more = {} if part.opens == (min(part.pages) == 0) else {"opens": part.opens}
        folder.mkdir(parents=True, exist_ok=True)
        beside.taken(holder)
        try:
            # One work folder for all: its files are named by page, so what is
            # kept there is what a reading of the whole file would keep.
            result = reader(source, out=folder / "score.musicxml", workdir=holder,
                            pages=list(part.pages), preview=False, **more, **options)
        except Exception as exc:
            broke = exc
            say(f"part {at} was not read ({exc})")
            failed.append(Doubt(
                PAGE_FAILED, f"{part.name or 'a printed part'} on "
                f"{_pages_said([sheet(p) for p in part.pages])} was not read ({exc})",
                page=sheet(part.pages[0])))
            continue
        tree, laid = ET.parse(result.musicxml), {}
        for name, other in beside.taken(holder).items():
            laid[name] = beside.laid(tree, other)
        twin = _copy_of(part, kept) if kept else None
        if twin:
            laid[beside.AGAIN] = _second_print(source, reader, twin, tree, result, folder, holder,
                                               laid.get(beside.AGAIN), say, options)
        others.append(laid)
        read.append((part, _to_sheets(result, kept) if kept else result))
    if not read:
        raise broke or RuntimeError("no pages to read")

    if len(read) == 1:
        tree, made = ET.parse(read[0][1].musicxml), read[0][1]
    else:
        # Only now, and only for the parts that were read: it looks at the pages again.
        begins = [(None, True) if part.opens else begins_at(source, part) for part, _ in read]
        tree, made, bars, leads = under_one_another(read, [number for number, _ in begins])
        groups = _printed(tree, [len(ET.parse(r.musicxml).getroot().findall("part")) for _, r in read])
        called = {part.get("id"): (part.findtext("part-name") or "").strip()
                  for part in tree.getroot().findall("part-list/score-part")}
        made.printed_parts = [
            {"name": part.name or called.get(ids[0], ""), "title": part.title, "parts": ids,
             "pages": [sheet(p) for p in part.pages], "first": lead, "bars": count,
             "number": number or 1}
            for (part, _), ids, lead, count, (number, _sure) in zip(read, groups, leads, bars, begins)]
        _say_in_file(tree.getroot(), made.printed_parts)
        named = [entry["name"] for entry in made.parts]
        said = "; ".join(
            f"{part.name or 'a part whose name could not be read'} "
            f"({_pages_said([sheet(p) for p in part.pages])}, {count} bars)"
            for (part, _), count in zip(read, bars))
        made.doubts.insert(0, Doubt(
            SEVERAL,
            f"the original holds {len(parts)} printed parts, one after another: {said}. "
            "Each was read on its own and they stand under one another, "
            + ("all from their own bar 1" if not any(number for number, _ in begins) else
               "each from the bar the original begins it at")
            + ("" if len(set(bars)) == 1 and not any(leads) else
               "; the shorter ones are filled with empty bars"),
            page=made.pages[0].page if made.pages else None,
            resolved=f"read as {len(named)} parts"))
        made.doubts += length_doubts(read, bars, [number for number, _ in begins],
                                     [ids[0] for ids in groups])
        settle_lengths(read, bars, [number for number, _ in begins], [ids[0] for ids in groups], made.doubts)
        made.doubts[1:1] = later_doubts(read, begins, made, leads, [ids[0] for ids in groups])
    made.doubts[:0] = cut_doubts(printed, parts)
    made.doubts += failed
    made.doubts = grouped.headings(made.doubts)
    for name in beside.LEFT:            # as one reading of the whole file would have left them
        if any(laid.get(name) for laid in others):
            (holder / name).parent.mkdir(parents=True, exist_ok=True)
            beside.joined([laid.get(name) or beside.nothing(ET.parse(result.musicxml))
                           for laid, (_part, result) in zip(others, read)], tree,
                          leads if len(read) > 1 else ()).write(
                holder / name, encoding="UTF-8", xml_declaration=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.suffix.lower() not in {".musicxml", ".xml"}:
        out = out.with_suffix(".musicxml")
    ET.indent(tree)
    tree.write(out, encoding="UTF-8", xml_declaration=True)
    made = replace(made, source=str(given), musicxml=out, report=out.with_suffix(".doubts.json"), preview=None)
    if preview:
        try:
            made.preview = transcribe_mod._preview(tree, out.with_suffix(".preview.pdf"),
                                                   made.warnings)
        except Exception as exc:
            made.warnings.append(f"no preview: {exc}")
    made.report.write_text(json.dumps(made.as_dict(), indent=2), encoding="utf-8")
    if len(read) > 1:
        say(made.summary())
    return made


def _say_in_file(root: ET.Element, groups: Sequence[Mapping]) -> None:
    """The same grouping in the MusicXML, where it goes along through edits and
    copies: the app's drawing and its editor see the file and no sidecar."""
    identification = root.find("identification")
    if identification is None:
        identification = ET.Element("identification")
        before = ("work", "movement-number", "movement-title")
        root.insert(next((k for k, node in enumerate(root) if node.tag not in before), len(root)),
                    identification)
    held = identification.find("miscellaneous")
    if held is None:
        held = ET.SubElement(identification, "miscellaneous")       # the last it may hold
    for old in held.findall("miscellaneous-field"):
        if old.get("name") == IN_FILE:
            held.remove(old)
    ET.SubElement(held, "miscellaneous-field", name=IN_FILE).text = json.dumps(
        [{key: one[key] for key in ("parts", "title", "number")} for one in groups], ensure_ascii=False)


def _printed(tree: ET.ElementTree, counts: Sequence[int]) -> list[list[str]]:
    """The part ids of each printed part, one after another in the file."""
    ids = iter([part.get("id", "") for part in tree.getroot().findall("part")])
    return [[next(ids) for _ in range(count)] for count in counts]


def _second_print(source, reader, pages: Sequence[int], tree: ET.ElementTree,
                  result: TranscribeResult, folder: Path, holder: Path, again, say, options: dict):
    """Read the other print of a part and say where the two differ, on
    `result`; the first engine's second reading, with that print's bars where
    they do."""
    say("the other print of this part, as a second reading")
    less = {**options, "thorough": False} if "thorough" in options else options
    try:
        twin = reader(source, out=folder / "copy.musicxml", workdir=holder, pages=list(pages),
                      preview=False, **less)
        found, again = beside.copy_doubts(tree, ET.parse(twin.musicxml), result.pages,
                                          result.doubts, again)
        result.doubts.extend(found)
    except Exception as exc:
        result.warnings.append(f"the other print of this part was not read ({exc})")
    beside.taken(holder)
    return again
