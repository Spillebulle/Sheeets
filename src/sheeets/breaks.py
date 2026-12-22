"""Where lines begin: the reading's breaks, kept clear of multi-bar rests.

A reading's line breaks are where the original's lines began
(`<print new-system="yes">`, `new-page` at a page turn), and the editor keeps
the lines of the page it was opened on.  Bars of rest joined into one rest
afterwards (in the editor, or `viewer.joined_rests`) can hold such a bar inside
them, and the engraver cannot begin a line inside a rest it draws as one: the
break was lost and two lines ran together.  On the owner's part (2026-12-11)
joining rests on page 1 made the first line 13 bars where it had been 6, and
one line 10 rests and two bars of notes, every bar squeezed narrow
(`NOTES.md`, "Joined rests and lost line starts").

The drawing moves such a break to the rest's first bar or to the bar after it,
whichever leaves the two lines it divides nearer the widths they had before
the rest was joined (in bars drawn: a joined rest is one); the file is not
changed.

**Breaks a person chooses** (the `break` edit, Edit's Bars tab).  A reading's
breaks are where the original's lines began, and the engraver drops one whose
line would be short (`viewer.LINES`, `breaksSmartSb`), and fills its pages
itself.  A break the owner sets is always kept (the owner, 2026-12-11: "I
can't see a good way to set if a bar should go to the next or previous
page"):

* a new line: `<print new-system="yes" id="sheeets-break-...">`;
* a new page: `<print new-page="yes" id="sheeets-break-...">`, and the piece
  is cut there as at a movement that starts a page (`viewer.page_breaks`);
* bars kept on the line before: `<print new-system="no">` on each, and a new
  line chosen at the bar after them, so the bars a page began with can go
  back to the page before.

The `id` (MusicXML's own attribute of `<print>`) is what tells a chosen break
from a reading's; `new-system="no"` no reading writes.  Where the engraver's
first layout does not keep them, the page is laid out again with its lines
given (`held_lines`).
"""

from __future__ import annotations

import re
from xml.etree import ElementTree as ET

CHOSEN = "sheeets-break-"
KINDS = ("line", "page", "keep")


def breaking(node: ET.Element) -> bool:
    """A `<print>` that begins a line (a new page begins one too)."""
    return node.get("new-system") == "yes" or node.get("new-page") == "yes"


def chosen(node: ET.Element) -> bool:
    """A `<print>` a person set (`break`), not one the reading has."""
    return (node.get("id") or "").startswith(CHOSEN)


def chosen_at(measure: ET.Element) -> str | None:
    """"line", "page" or "keep" where a person chose how the bar's line
    begins, or None."""
    for node in measure.findall("print"):
        if chosen(node) and node.get("new-page") == "yes":
            return "page"
        if chosen(node) and node.get("new-system") == "yes":
            return "line"
        if node.get("new-system") == "no":
            return "keep"
    return None


def rest_runs(measures: list[ET.Element]) -> list[tuple[int, int]]:
    """(first bar, bars) of each multi-bar rest of a part, from its count."""
    out = []
    for at, measure in enumerate(measures):
        said = None
        for attributes in measure.findall("attributes"):
            said = attributes.findtext("measure-style/multiple-rest")
            if said is not None:
                break
        said = (said or "").strip()
        if said.isdigit() and int(said) > 1:
            out.append((at, min(int(said), len(measures) - at)))
    return out


def moved_starts(bars: int, starts: list[int], runs: list[tuple[int, int]]) -> list[int]:
    """Line starts (bar indexes) none of which is inside a rest of `runs`.

    A start inside a rest goes to the rest's first bar or the bar after it.
    A line's width is counted in bars drawn, a rest being one, and the one
    chosen leaves the line before and the line after nearer (in the sum of
    the squares) the widths they had with the rests that held a start drawn
    as their bars; the first bar on a tie.  Starts are taken in order, each
    against the ones already placed."""
    inside = {}
    for first, count in runs:
        for k in range(first + 1, first + count):
            inside[k] = (first, first + count)
    if not any(s in inside for s in starts):
        return starts
    held = {first for first, _ in runs}
    opened = {inside[s][0] for s in starts if s in inside}

    def drawn(a: int, b: int, joined: bool) -> int:
        """Bars drawn from a to b (not included)."""
        out, k = 0, a
        while k < b:
            out += 1
            if k in held and (joined or k not in opened):
                k = next(f + n for f, n in runs if f == k)
            else:
                k += 1
        return out

    ordered = sorted(set(starts))
    out: list[int] = []
    for at, start in enumerate(ordered):
        if start not in inside:
            out.append(start)
            continue
        first, after = inside[start]
        before = out[-1] if out else 0
        following = next((s for s in ordered[at + 1:] if s > start), bars)
        if after > following:
            after = following
        was = (drawn(before, start, False), drawn(start, following, False))
        best = None
        for to in (first, after):
            if to <= before or to >= bars or (out and to == out[-1]):
                continue
            off = (drawn(before, to, True) - was[0]) ** 2 + (drawn(to, following, True) - was[1]) ** 2
            if best is None or off < best[0]:
                best = (off, to)
        if best is not None:
            out.append(best[1])
    out = sorted(set(out))
    # A line of one rest and nothing else, stretched across the page, is
    # joined by the line after it (rests whose lines all ran into each other).
    moved = set(out) - set(starts)
    k = 0
    while k + 1 < len(out):
        if out[k] in moved and drawn(out[k], out[k + 1], True) == 1:
            del out[k + 1]
            continue
        k += 1
    return out


def off_rests(root: ET.Element) -> bool:
    """Each line break inside a multi-bar rest moved out of it
    (`moved_starts`), in every part; whether anything changed.  A break
    already where one is moved to takes its place."""
    changed = False
    for part in root.findall("part"):
        measures = part.findall("measure")
        runs = rest_runs(measures)
        if not runs:
            continue
        nodes = {at: [n for n in m.findall("print") if breaking(n)] for at, m in enumerate(measures)}
        starts = [at for at, found in nodes.items() if found]
        wanted = moved_starts(len(measures), starts, runs)
        if wanted == starts:
            continue
        changed = True
        spare = []
        for at in starts:
            if at not in wanted:
                for node in nodes[at]:
                    measures[at].remove(node)
                    spare.append(node)
        for at in wanted:
            if at not in starts:
                node = spare.pop(0) if spare else ET.Element("print", {"new-system": "yes"})
                measures[at].insert(0, node)
    return changed


# ------------------------------------------------------------ the edit


def _unbroken(measure: ET.Element) -> None:
    """The bar with no break of any kind before it, chosen or read."""
    for node in measure.findall("print"):
        if not (breaking(node) or chosen(node) or node.get("new-system") == "no"):
            continue
        for name in ("new-system", "new-page", "id"):
            node.attrib.pop(name, None)
        if not node.attrib and not len(node):
            measure.remove(node)


def _fresh_id(tree: ET.ElementTree) -> str:
    taken = {node.get("id") for node in tree.getroot().iter("print")}
    n = 1
    while f"{CHOSEN}{n}" in taken:
        n += 1
    return f"{CHOSEN}{n}"


def _op_relayout(tree: ET.ElementTree, op: dict):
    """The lines of the piece laid out again, as Play lays them out.  Nothing
    in the file changes: the editor keeps the lines of the page it opened, and
    this is a step of its history so that it is drawn anew, saved and undone
    like any other (`desk.relays`; the owner, 2026-12-12, after writing many
    notes into one bar squeezed its line where a name stands beside it)."""
    from . import edits

    return edits.Done("the lines laid out again", [], [])


def _op_break(tree: ET.ElementTree, op: dict):
    """Where a line or a page begins, as a person sets it (`kind`): "line" or
    "page" begins one at `measure` (the same again takes it out), "keep"
    keeps `measure` to `to_measure` on the line before, beginning a line after
    them (the same again lets them go)."""
    from . import edits

    kind = op.get("kind")
    if kind not in KINDS:
        raise edits.Refused("There is no such break.")
    index = op.get("measure")
    parts = edits._even(tree, index)
    lead = parts[0].findall("measure")
    last = op.get("to_measure", index)
    if not isinstance(last, int) or not index <= last < len(lead):
        raise edits.Refused("The reading has no such bar.")
    if index == 0:
        raise edits.Refused("The piece begins a line and a page there already." if kind != "keep"
                            else "The first bar has no line before it.")
    runs = rest_runs(lead)
    within = next(((s, n) for s, n in runs if s < index < s + n), None)
    name = edits._bar_name(lead[index], index)
    had = chosen_at(lead[index])
    if kind in ("line", "page"):
        if within is not None:
            raise edits.Refused("A line cannot begin inside a multi-bar rest. Write it as single bars first.")
        from .signs import _signed
        if any(first < index < after for first, after, _ in _signed(lead)[1]):
            raise edits.Refused("A line cannot begin inside a sign that repeats several bars.")
        for part in parts:
            measure = part.findall("measure")[index]
            _unbroken(measure)
            if had != kind:
                measure.insert(0, ET.Element("print", {f"new-{'system' if kind == 'line' else 'page'}": "yes",
                                                      "id": _fresh_id(tree)}))
        what = "new line" if kind == "line" else "new page"
        said = f"a {what} at {name}" if had != kind else f"the {what} at {name} taken out"
        return edits.Done(said, [(p.get("id"), index) for p in parts], [])
    # Kept on the line before: every bar of a rest the selection reaches.
    if within is not None:
        index = within[0]
        name, had = edits._bar_name(lead[index], index), chosen_at(lead[index])
    last = next((s + n - 1 for s, n in runs if s <= last < s + n), last)
    if had == "keep":
        for part in parts:
            for measure in part.findall("measure")[index:last + 1]:
                if chosen_at(measure) == "keep":
                    _unbroken(measure)
        return edits.Done(f"{name} no longer kept on the line before",
                          [(p.get("id"), k) for p in parts for k in range(index, last + 1)], [])
    after = last + 1
    for part in parts:
        measures = part.findall("measure")
        for measure in measures[index:last + 1]:
            _unbroken(measure)
            measure.insert(0, ET.Element("print", {"new-system": "no"}))
        if after < len(measures) and chosen_at(measures[after]) not in ("line", "page"):
            _unbroken(measures[after])
            measures[after].insert(0, ET.Element("print", {"new-system": "yes", "id": _fresh_id(tree)}))
    bars = (name if last == index else
            f"bars {lead[index].get('number') or index + 1}-{lead[last].get('number') or last + 1}")
    return edits.Done(f"{bars} kept on the line before",
                      [(p.get("id"), k) for p in parts for k in range(index, min(after + 1, len(lead)))], [])


# ------------------------------------------------------------ the drawing

_SYSTEM = re.compile(r'<g [^>]*class="system"')
_BAR = re.compile(r'<g\b[^>]*\bid="([^"]+)"[^>]*\bclass="measure\b|<g\b[^>]*\bclass="measure\b[^>]*\bid="([^"]+)"')


def _drawn_starts(pages: list[str], where: dict[str, int]) -> tuple[set[int], int]:
    """The bar each drawn line begins with, and the last bar drawn."""
    drawn: set[int] = set()
    seen = -1
    for svg in pages:
        cuts = [m.start() for m in _SYSTEM.finditer(svg)] + [len(svg)]
        for a, b in zip(cuts, cuts[1:]):
            ids = [where[x or y] for x, y in _BAR.findall(svg[a:b]) if (x or y) in where]
            if ids:
                drawn.add(min(ids))
                seen = max(seen, *ids)
    return drawn, seen


def apart_from(starts: set[int], spans: list[tuple[int, int]], bars: int) -> set[int]:
    """Line starts none of which is inside a span (first bar, last bar): one
    inside goes to the span's first bar, or to the bar after it where that is
    nearer or the first bar begins a line already, and is dropped where
    neither can be."""
    out = set(starts)
    for first, last in sorted(spans):
        inside = sorted(s for s in out if first < s <= last)
        if not inside:
            continue
        out -= set(inside)
        before = max((s for s in out if s < first), default=0)
        after = min((s for s in out if s > last), default=bars)
        pull = last + 1 - inside[0]          # bars brought back to the line before
        push = inside[-1] - first            # bars sent on to the next line
        if first not in out and first > before and (push <= pull or last + 1 >= after):
            out.add(first)
        elif last + 1 < after and last + 1 < bars:
            out.add(last + 1)
    return out


_MEASURE_TAG = re.compile(r"<measure(?=[\s>])[^>]*>")
_ID = re.compile(r'\sid="([^"]*)"')


def signs_whole(music: str, pages: list[str], signs: list[list[str]]) -> str | None:
    """The file with its lines given so that no sign repeating several bars
    is cut by the end of a line, to be laid out with `breaks: "line"`; None
    where none was.  `signs`: the ids of each sign's bars, in order.

    The engraver's own breaks (`breaksSmartSb`) took the original's line
    start two bars into a four-bar sign, and a sign cannot be drawn on two
    lines (the owner, 2026-12-13, "Having repeats like this cross to a new
    line should not be allowed").  Past the pages drawn the file's own
    breaks are held to the same."""
    # No sign cut, which is nearly every page: known from the text, without
    # the file being read (22-52 ms a page in node's Pyodide, 2026-12-22).
    first_part = music[:end] if (end := music.find("</part>")) >= 0 else music
    where = {found.group(1): k for k, tag in enumerate(_MEASURE_TAG.findall(first_part))
             if (found := _ID.search(tag))}
    spans = [(min(found), max(found)) for names in signs
             if len(found := [where[n] for n in names if n in where]) > 1]
    if not spans or not any(first < s <= last for s in _drawn_starts(pages, where)[0]
                            for first, last in spans):
        return None
    root = ET.fromstring(music)
    parts = root.findall("part")
    lead = parts[0].findall("measure") if parts else []
    where = {m.get("id"): k for k, m in enumerate(lead) if m.get("id")}
    spans = [(min(found), max(found)) for names in signs
             if len(found := [where[n] for n in names if n in where]) > 1]
    if not spans:
        return None
    drawn, seen = _drawn_starts(pages, where)
    if not any(first < s <= last for s in drawn for first, last in spans):
        return None
    starts = drawn | {k for k, m in enumerate(lead) if k > seen
                      and any(breaking(n) for n in m.findall("print"))}
    starts = apart_from(starts, spans, len(lead)) - {0}
    for part in parts:
        for k, measure in enumerate(part.findall("measure")):
            for node in measure.findall("print"):
                if breaking(node) and k not in starts:
                    for name in ("new-system", "new-page"):
                        node.attrib.pop(name, None)
                    if not node.attrib and not len(node):
                        measure.remove(node)
            if k in starts and not any(breaking(n) for n in measure.findall("print")):
                measure.insert(0, ET.Element("print", {"new-system": "yes"}))
    return ET.tostring(root, encoding="unicode")


def held_lines(music: str, pages: list[str]) -> str | None:
    """The file with its lines given where the engraver's own layout (`pages`)
    did not keep a break a person chose, to be laid out with `breaks: "line"`;
    None where it kept them all (and for every file with none, from a look
    at the text).

    The lines are the ones drawn, with each chosen line begun and no line
    begun at a bar kept on the line before; past the pages drawn (the editor
    draws one) the file's own breaks stay."""
    if CHOSEN not in music and 'new-system="no"' not in music:
        return None
    root = ET.fromstring(music)
    parts = root.findall("part")
    lead = parts[0].findall("measure") if parts else []
    where = {m.get("id"): k for k, m in enumerate(lead) if m.get("id")}
    if not where:
        return None
    drawn, seen = _drawn_starts(pages, where)
    marks = {k: chosen_at(m) for k, m in enumerate(lead)}
    wanted = {k for k, how in marks.items() if how in ("line", "page") and k > 0}
    kept = {k for k, how in marks.items() if how == "keep"}
    if all(k in drawn for k in wanted if k <= seen) and not (kept & drawn):
        return None
    starts = (drawn - kept) | wanted
    starts |= {k for k, m in enumerate(lead) if k > seen and k not in kept
               and any(breaking(n) for n in m.findall("print"))}
    for part in parts:
        for k, measure in enumerate(part.findall("measure")):
            for node in measure.findall("print"):
                if breaking(node) and not chosen(node):
                    for name in ("new-system", "new-page"):
                        node.attrib.pop(name, None)
                    if not node.attrib and not len(node):
                        measure.remove(node)
            if k in starts and k > 0 and not any(breaking(n) for n in measure.findall("print")):
                measure.insert(0, ET.Element("print", {"new-system": "yes"}))
    return ET.tostring(root, encoding="unicode")
