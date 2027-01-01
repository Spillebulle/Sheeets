"""The front matter in the file: which MusicXML element carries what.

`front_read` reads a title, the names, the part's name and the movements'
headings off the page; this module puts them into the tree and reads them
back out of any tree, so that the server, the editor, the exporters and a
renderer all ask one place.  `docs/front-matter.md` is the same thing as a
contract for a renderer.

Where each thing is kept, and it is kept twice on purpose:

*   **As printed**, one `<credit page="N">` each, with a `<credit-type>`
    (`title`, `subtitle`, `composer`, `arranger`, `lyricist`, `rights`,
    `part name`, `dedication`) and the words exactly as the page has them in
    one `<credit-words>`.  Hiding a thing is removing its credit.
*   **As what it is**, in the element MusicXML has for it, which is what
    other programs read: `<work-title>`, `<creator type="composer">` (the
    name without "arr." or "Words by"), `<rights>`, and for a file of one
    part its `<part-name>`.  A subtitle and a dedication have no element of
    their own and live in their credit alone.

A movement is marked **at its first bar, inside the bar**, in every part, so
that the mark goes where the bar goes when bars are put in or taken out:

    <grouping type="start" member-of="movement">
      <feature type="number">II</feature>
      <feature type="title">II. Andante</feature>
    </grouping>

and the heading is also drawn, in the first part only, as words over that bar
in a `<direction id="movement-title-N">`.  The first is for programs, the
second for eyes; a renderer that sets movement headings itself removes the
second.  `<grouping>` is a standard element that engravers ignore; a program
that drops it on a round trip leaves the visible heading behind.  Bars are
not renumbered here: where the page restarts its numbers the file does, and
a bar is addressed by its index, as everywhere else.

Pure functions over a tree; imports nothing of the readers.
"""

from __future__ import annotations

import re
from typing import Any, Mapping, Sequence
from xml.etree import ElementTree as ET

FRONT = "front-matter"          # the kind of every doubt this makes
MOVEMENT = "movement"           # <grouping member-of="...">
TITLE_ID = "movement-title-"    # <direction id="..."> of a heading drawn over a bar
TEMPO_ID = "movement-tempo-"    # <direction id="..."> of a tempo word put in by the reading

FIELDS = ("title", "subtitle", "composer", "arranger", "lyricist", "part", "rights",
          "dedication")
CREDIT_TYPE = {"title": "title", "subtitle": "subtitle", "composer": "composer",
               "arranger": "arranger", "lyricist": "lyricist", "part": "part name",
               "rights": "rights", "dedication": "dedication"}
CREATORS = ("composer", "arranger", "lyricist")
# Where a credit stands on the page, for a program that places it by these.
_PLACE = {"title": ("center", "top"), "subtitle": ("center", "top"),
          "composer": ("right", "top"), "arranger": ("right", "top"),
          "lyricist": ("left", "top"), "part": ("left", "top"),
          "rights": ("center", "bottom"), "dedication": ("center", "top")}
# The order MusicXML wants the head of a score in.
_HEAD = ("work", "movement-number", "movement-title", "identification", "defaults", "credit",
         "part-list")
_IDENTIFICATION = ("creator", "rights", "encoding", "source", "relation", "miscellaneous")
# Part names an engine writes when it has read none.
_NO_NAME = {"", "voice", "part", "music", "musicxml part", "p1", "part 1", "staff"}


# "II. Andante", "No. 3 - March", "2. Air", "III"
_NUMBERED = re.compile(
    r"^(?P<number>(No|Nr|N°|Nº)\.?\s*\d{1,2}|[IVX]{1,4}(?=\s*[.:)–—-]|\s*$)|\d{1,2}(?=[.:)]))"
    r"\s*[.:)]?\s*[-–—:]?\s*(?P<title>.*)$")


def numbered(text: str) -> tuple[str, str] | None:
    """(number, rest) where a line opens as a movement's heading does."""
    found = _NUMBERED.match(text.strip())
    if not found:
        return None
    number, title = found.group("number").strip(), found.group("title").strip()
    if not title and not re.fullmatch(r"[IVX]{1,4}|(No|Nr|N°|Nº)\.?\s*\d{1,2}|\d{1,2}", number):
        return None
    if title and not any(c.isalpha() for c in title):
        return None
    return number, title


def _text(node: ET.Element | None) -> str:
    return " ".join((node.text or "").split()) if node is not None else ""


def _put(root: ET.Element, child: ET.Element, order: Sequence[str]) -> ET.Element:
    """Insert `child` where its tag belongs among `order`."""
    rank = order.index(child.tag) if child.tag in order else len(order)
    at = 0
    for index, other in enumerate(list(root)):
        if other.tag in order and order.index(other.tag) <= rank:
            at = index + 1
    root.insert(at, child)
    return child


def _credits(root: ET.Element, role: str) -> list[ET.Element]:
    return [c for c in root.findall("credit")
            if _text(c.find("credit-type")).casefold() == CREDIT_TYPE[role]]


def _credit_text(credit: ET.Element) -> str:
    return " ".join(_text(words) for words in credit.findall("credit-words")).strip()


def _single_part(root: ET.Element) -> ET.Element | None:
    parts = root.findall("part-list/score-part")
    return parts[0] if len(parts) == 1 else None


# ------------------------------------------------------------------- fields


def printed(tree: ET.ElementTree) -> dict[str, str]:
    """Each field as the page prints it (its credit), where the file has one."""
    root = tree.getroot()
    out = {}
    for role in FIELDS:
        found = _credits(root, role)
        if found and _credit_text(found[0]):
            out[role] = _credit_text(found[0])
    return out


def fields(tree: ET.ElementTree) -> dict[str, str]:
    """Each field the file states, as what it is: a creator is the name.

    Read from the element MusicXML has for it, then from the credit; so a
    file made by any other program answers too.
    """
    root = tree.getroot()
    said = printed(tree)
    out: dict[str, str] = {}
    title = _text(root.find("work/work-title")) or said.get("title", "") \
        or _text(root.find("movement-title"))
    if title:
        out["title"] = title
    for role in CREATORS:
        name = next((_text(c) for c in root.findall("identification/creator")
                     if (c.get("type") or "").casefold() == role and _text(c)), "")
        if not name and role == "lyricist":
            name = next((_text(c) for c in root.findall("identification/creator")
                         if (c.get("type") or "").casefold() == "poet" and _text(c)), "")
        if name or said.get(role):
            out[role] = name or said[role]
    rights = _text(root.find("identification/rights")) or said.get("rights", "")
    if rights:
        out["rights"] = rights
    for role in ("subtitle", "dedication"):
        if said.get(role):
            out[role] = said[role]
    part = said.get("part", "")
    if not part:
        only = _single_part(root)
        name = _text(only.find("part-name")) if only is not None else ""
        if name.casefold() not in _NO_NAME:
            part = name
    if part:
        out["part"] = part
    return out


def set_field(tree: ET.ElementTree, role: str, text: str, as_printed: str | None = None,
              page: int = 1) -> None:
    """State a field, or with empty `text` take it out of the file.

    `text` is what the thing is (a creator's name); `as_printed` the words on
    the page where they say more ("arr. J. Smith"), kept in the credit.
    """
    if role not in FIELDS:
        raise ValueError(f"no such field: {role}")
    root = tree.getroot()
    text = " ".join((text or "").split())
    shown = " ".join((as_printed or text).split())
    for old in _credits(root, role):
        root.remove(old)
    if shown and text:
        credit = ET.Element("credit", {"page": str(max(1, int(page or 1)))})
        ET.SubElement(credit, "credit-type").text = CREDIT_TYPE[role]
        words = ET.SubElement(credit, "credit-words")
        halign, valign = _PLACE[role]
        words.set("justify", halign)
        words.set("halign", halign)
        words.set("valign", valign)
        words.text = shown
        _put(root, credit, _HEAD)
    if role == "title":
        work = root.find("work")
        if text:
            if work is None:
                work = _put(root, ET.Element("work"), _HEAD)
            node = work.find("work-title")
            if node is None:
                node = ET.SubElement(work, "work-title")
            node.text = text
            for movement in root.findall("movement-title"):
                if _text(movement).casefold() == text.casefold():
                    root.remove(movement)      # an engine's copy of the title
        elif work is not None:
            for node in work.findall("work-title"):
                work.remove(node)
            if not len(work):
                root.remove(work)
    elif role in CREATORS or role == "rights":
        ident = root.find("identification")
        if ident is None:
            if not text:
                return
            ident = _put(root, ET.Element("identification"), _HEAD)
        if role == "rights":
            old = ident.findall("rights")
        else:
            old = [c for c in ident.findall("creator")
                   if (c.get("type") or "").casefold() in
                   ({role, "poet"} if role == "lyricist" else {role})]
        for node in old:
            ident.remove(node)
        if text:
            node = ET.Element("rights" if role == "rights" else "creator")
            if role != "rights":
                node.set("type", role)
            node.text = text
            _put(ident, node, _IDENTIFICATION)
    elif role == "part":
        only = _single_part(root)
        if only is not None and text:
            name = only.find("part-name")
            if name is None:
                name = ET.Element("part-name")
                only.insert(0, name)
            name.text = text
            name.attrib.pop("print-object", None)


def plays(score_part: ET.Element | None) -> list[str]:
    """The instruments a player has, as the page lists them, in its order."""
    if score_part is None:
        return []
    return [name for name in (_text(one.find("instrument-name")) for one in score_part.findall("score-instrument"))
            if name.casefold() not in _NO_NAME]


def set_plays(score_part: ET.Element, names: Sequence[str]) -> None:
    """One `<score-instrument>` each, after any the notes may already name."""
    had = {name.casefold() for name in plays(score_part)}
    number = len(score_part.findall("score-instrument"))
    at = max((k for k, child in enumerate(score_part) if child.tag in (
        "identification", "part-link", "part-name", "part-name-display", "part-abbreviation",
        "part-abbreviation-display", "group", "score-instrument")), default=-1) + 1
    for name in names:
        if name.casefold() in had:
            continue
        number += 1
        one = ET.Element("score-instrument", id=f"{score_part.get('id')}-I{number}")
        ET.SubElement(one, "instrument-name").text = name
        score_part.insert(at, one)
        at += 1


# ---------------------------------------------------------------- movements


def _groupings(measure: ET.Element) -> list[ET.Element]:
    return [g for g in measure.findall("grouping") if g.get("member-of") == MOVEMENT]


def _headings(measure: ET.Element, prefix: str = TITLE_ID) -> list[ET.Element]:
    return [d for d in measure.findall("direction") if (d.get("id") or "").startswith(prefix)]


_YEARS = re.compile(r"^\(?(?:ca?\. ?)?(?:1[5-9]|20)\d\d(?: ?[-–/] ?(?:\d{2}|\d{4}))?\)?$")


def set_composed(root: ET.Element, text: str) -> None:
    """When a piece was written, in the place MusicXML has for what it has no
    name for: `<miscellaneous-field name="composed">`."""
    identification = root.find("identification")
    if identification is None:
        return
    held = identification.find("miscellaneous")
    if held is None:
        held = ET.SubElement(identification, "miscellaneous")
    for field in held.findall("miscellaneous-field"):
        if field.get("name") == "composed":
            held.remove(field)
    ET.SubElement(held, "miscellaneous-field", {"name": "composed"}).text = text.strip("() ")


def starts_movement(measure: ET.Element) -> bool:
    return bool(_groupings(measure))


def movements(tree: ET.ElementTree) -> list[dict[str, Any]]:
    """The movements the file marks: [{"measure", "number", "title"}], in
    order.  `measure` is the 0-based index of the movement's first bar."""
    part = tree.getroot().find("part")
    out = []
    if part is None:
        return out
    for index, measure in enumerate(part.findall("measure")):
        for grouping in _groupings(measure)[:1]:
            said = {f.get("type"): _text(f) for f in grouping.findall("feature")}
            out.append({"measure": index, "number": said.get("number", ""),
                        "title": said.get("title", "")})
    return out


def _at_head(measure: ET.Element, node: ET.Element) -> None:
    """Put `node` after the bar's print and attributes, before its music."""
    at = 0
    for index, child in enumerate(list(measure)):
        if child.tag in ("print", "attributes") or (
                child.tag == "grouping" and child.get("member-of") == MOVEMENT):
            at = index + 1
        elif child.tag in ("note", "backup", "forward", "direction", "harmony"):
            break
    measure.insert(at, node)


def clear_movement(measure: ET.Element) -> bool:
    """Take a movement's mark and its drawn heading off one bar."""
    found = [*_groupings(measure), *_headings(measure)]
    for node in found:
        measure.remove(node)
    return bool(found)


def renumber(tree: ET.ElementTree) -> None:
    """Give each drawn heading the id of its movement's place in the order."""
    part = tree.getroot().find("part")
    if part is None:
        return
    count = 0
    for measure in part.findall("measure"):
        if not starts_movement(measure):
            continue
        count += 1
        for prefix in (TITLE_ID, TEMPO_ID):
            for heading in _headings(measure, prefix):
                heading.set("id", f"{prefix}{count}")


def set_movement(tree: ET.ElementTree, measure: int, number: str = "", title: str = "") -> None:
    """Mark bar `measure` (0-based) as a movement's first, in every part, and
    draw its heading over it in the first.  Marking a bar again restates it."""
    parts = tree.getroot().findall("part")
    number, title = " ".join(number.split()), " ".join(title.split())
    for k, part in enumerate(parts):
        bars = part.findall("measure")
        if not 0 <= measure < len(bars):
            if k == 0:
                raise IndexError(measure)
            continue
        bar = bars[measure]
        clear_movement(bar)
        grouping = ET.Element("grouping", {"type": "start", "member-of": MOVEMENT})
        if number:
            ET.SubElement(grouping, "feature", {"type": "number"}).text = number
        if title:
            ET.SubElement(grouping, "feature", {"type": "title"}).text = title
        _at_head(bar, grouping)
        if k == 0 and title:
            heading = ET.Element("direction", {"placement": "above", "id": TITLE_ID})
            kind = ET.SubElement(heading, "direction-type")
            words = ET.SubElement(kind, "words", {"font-weight": "bold", "relative-y": "40"})
            words.text = title
            _at_head(bar, heading)
    renumber(tree)


def remove_movement(tree: ET.ElementTree, measure: int) -> bool:
    found = False
    for part in tree.getroot().findall("part"):
        bars = part.findall("measure")
        if 0 <= measure < len(bars):
            found = clear_movement(bars[measure]) or found
    renumber(tree)
    return found


def move_movement(tree: ET.ElementTree, measure: int, to: int) -> None:
    """The movement that starts at `measure` starts at `to` instead."""
    here = next((m for m in movements(tree) if m["measure"] == measure), None)
    if here is None:
        raise KeyError(measure)
    tempo = None
    part = tree.getroot().find("part")
    bars = part.findall("measure")
    if not 0 <= to < len(bars):
        raise IndexError(to)
    for heading in _headings(bars[measure], TEMPO_ID):
        tempo = heading
        bars[measure].remove(heading)
    remove_movement(tree, measure)
    set_movement(tree, to, here["number"], here["title"])
    if tempo is not None:
        _at_head(part.findall("measure")[to], tempo)
    renumber(tree)


def _same(text: str) -> str:
    return "".join(c for c in text.casefold() if c.isalnum())


def follow_tempi(tree: ET.ElementTree, front: dict | None, text: dict | None, doubts: Sequence = ()) -> int:
    """Put each movement where its own tempo stands, once the words over the
    staff are in their bars (`staff_text`); how many were moved.

    A movement is marked at the first bar of its line, and one can begin after
    a double bar inside it: two of a real part's four did, each a bar too
    early.  Its tempo and its heading are then there once and not twice."""
    part = tree.getroot().find("part")
    bars = part.findall("measure") if part is not None else []
    moved = 0
    for entry in (front or {}).get("movements") or []:
        was, tempo = entry.get("measure"), _same(entry.get("tempo") or "")
        if not entry.get("written") or not isinstance(was, int) or not 0 <= was < len(bars):
            continue
        here = [item for item in (text or {}).get("items") or [] if item.get("written")
                and item.get("page") == entry.get("page") and isinstance(item.get("measure"), int)]
        to = next((item["measure"] for item in here if tempo and _same(item["text"]) == tempo
                   and was <= item["measure"] <= was + 8), None)
        if to is None:
            continue
        if to != was and any(m["measure"] == was for m in movements(tree)):
            move_movement(tree, was, to)
            entry["measure"], moved = to, moved + 1
            for doubt in doubts:
                if getattr(doubt, "kind", "") == FRONT and repr(entry.get("title")) in doubt.detail:
                    doubt.detail = doubt.detail.replace(
                        f"a movement starts at bar {bars[was].get('number') or was + 1} (",
                        f"a movement starts at bar {bars[to].get('number') or to + 1} (")
        for node in _headings(bars[to], TEMPO_ID):
            if _same(" ".join(w.text or "" for w in node.iter("words"))) == tempo:
                bars[to].remove(node)
        title = _same(entry.get("title") or "")
        for item in here:           # the heading's own words, written as a tempo
            if item["measure"] == to and title and _same(item["text"]) and _same(item["text"]) in title:
                for node in bars[to].findall("direction"):
                    if (node.get("id") or "").startswith("text-") and _same(
                            " ".join(w.text or "" for w in node.iter("words"))) == _same(item["text"]):
                        bars[to].remove(node)
                        item["written"], item["why"] = False, "the movement's heading"
    return moved


def set_tempo(tree: ET.ElementTree, measure: int, text: str) -> bool:
    """A tempo word over a movement's first bar, in the first part, unless
    the bar already says it.  True where it was put in."""
    part = tree.getroot().find("part")
    bars = part.findall("measure") if part is not None else []
    if not 0 <= measure < len(bars) or not text.strip():
        return False
    bar = bars[measure]
    wanted = "".join(c for c in text.casefold() if c.isalnum())
    for words in bar.iter("words"):
        if "".join(c for c in (words.text or "").casefold() if c.isalnum()) == wanted:
            return False
    heading = ET.Element("direction", {"placement": "above", "id": TEMPO_ID})
    kind = ET.SubElement(heading, "direction-type")
    # upright, and said: an engraver slants words over a staff if left to itself
    ET.SubElement(kind, "words", {"font-weight": "bold", "font-style": "normal"}).text = (
        " ".join(text.split()))
    _at_head(bar, heading)
    renumber(tree)
    return True


def describe(tree: ET.ElementTree) -> dict[str, Any]:
    """Everything the file states: for the library and for an exporter."""
    return {"fields": fields(tree), "printed": printed(tree), "movements": movements(tree)}


# ------------------------------------------------- from a reading to the file


def _system_starts(part: ET.Element, first: int, count: int) -> list[int]:
    """Indices of the bars that begin a line, among bars first..first+count."""
    bars = part.findall("measure")
    out = []
    for index in range(first, min(first + count, len(bars))):
        mark = bars[index].find("print")
        if index == first or (mark is not None and (
                mark.get("new-system") == "yes" or mark.get("new-page") == "yes")):
            out.append(index)
    return out


def _ends_piece(measure: ET.Element) -> bool:
    return any((b.findtext("bar-style") or "") in ("light-heavy", "light-light")
               for b in measure.findall("barline"))


def _field(obj: Any, name: str, default: Any = None) -> Any:
    return obj.get(name, default) if isinstance(obj, dict) else getattr(obj, name, default)


_NOT_PLACED = "words at the head of the original that were not placed: "


def _others_said(others: Sequence[Mapping]) -> str:
    return "; ".join(f"{o['text']!r}" + (f" ({o['why']})" if o.get("why") else "") for o in others)


def placed_since(doubts: list, block: Mapping | None, items: Sequence[Mapping]) -> None:
    """The words at the head of a page that have since been written at their
    bars as words of the music (`staff_text`: "Hi-Hat" over the first line)
    are no longer asked about, in place: the doubt names the others, or goes."""
    others = (block or {}).get("others") or []
    done = {(i.get("page"), " ".join(str(i.get("text")).split())) for i in items if i.get("written")}
    left = [o for o in others if (o.get("page"), " ".join(str(o["text"]).split())) not in done]
    if len(left) == len(others):
        return
    block["others"][:] = left
    for doubt in [d for d in doubts if d.detail.startswith(_NOT_PLACED) and not d.resolved]:
        if left:
            doubt.detail = _NOT_PLACED + _others_said(left)
        else:
            doubts.remove(doubt)


def place(tree: ET.ElementTree, spans: Sequence[Any], page: int, system: int,
          systems_on_page: int | None) -> int | None:
    """The index of the bar that begins system `system` of page `page`, or
    None where the file's lines on that page are not the page's."""
    part = tree.getroot().find("part")
    span = next((s for s in spans if _field(s, "page") == page), None)
    if part is None or span is None:
        return None
    starts = _system_starts(part, _field(span, "first_measure"), _field(span, "measures"))
    if not starts:
        return None
    if system == 0:
        return starts[0]
    if systems_on_page is not None and len(starts) != systems_on_page:
        return None
    return starts[system] if system < len(starts) else None


def apply(tree: ET.ElementTree, spans: Sequence[Any], reading: Any,
          given_title: str = "") -> tuple[list[dict], dict]:
    """Write what was surely read into the file and say the rest.

    Returns (doubts, block): the doubts as dictionaries of a `Doubt`'s
    fields, and the sidecar's `front_matter` block.  A thing written is a
    resolved doubt; a thing read but not surely, or read where a person has
    already said otherwise, is an open one with what was read as its
    suggestion.  Nothing is written that the page does not print.
    """
    root = tree.getroot()
    first_part = root.find("part")
    part_id = first_part.get("id", "") if first_part is not None else None
    before = fields(tree)
    doubts: list[dict] = []
    block: dict[str, Any] = {"fields": {}, "others": [], "movements": [], "pages": [],
                             "warnings": list(_field(reading, "warnings", []))}

    def doubt(detail: str, page=None, measure=None, suggestions=(), resolved="",
              confidence=None) -> None:
        number = None
        if measure is not None and first_part is not None:
            number = first_part.findall("measure")[measure].get("number")
        doubts.append({"kind": FRONT, "detail": detail, "page": page,
                       "part": part_id if measure is not None else None, "measure": measure,
                       "number": number,
                       "suggestions": list(suggestions), "resolved": resolved,
                       "confidence": confidence})

    def how(item) -> str:
        if item.source == "pdf-text":
            return "the original's own text"
        return f"read from the image, {round(100 * item.confidence)} % sure"

    seen: set[str] = set()
    for item in _field(reading, "items", []):
        entry = {"text": item.text, "page": item.page, "box": list(item.box),
                 "confidence": item.confidence, "source": item.source, "written": False}
        if item.name and item.name != item.text:
            entry["name"] = item.name
        if item.why:
            entry["why"] = item.why
        if item.role == "tempo":
            continue                    # with its movement, below
        if item.role not in FIELDS:
            block["others"].append(entry)
            continue
        role = item.role
        if role in seen:                # a second line of the same kind
            block["others"].append({**entry, "role": role})
            continue
        seen.add(role)
        value = item.name or item.text
        had = before.get(role, "")
        was = f"; the engine had read {had!r}" if had and had != value else ""
        if role == "title" and given_title.strip():
            entry["why"] = "the piece was given a title; the original's was not written over it"
            if given_title.strip().casefold() != value.casefold():
                doubt(f"the original prints the title {item.text!r} ({how(item)}); the reading keeps "
                      f"the title it was given, {given_title.strip()!r}", page=item.page,
                      suggestions=[f"set the title to {item.text!r}"],
                      confidence=item.confidence)
        elif item.sure:
            set_field(tree, role, value, item.text, item.page)
            entry["written"] = True
            doubt(f"{role} {item.text!r} written as the original prints it ({how(item)}){was}",
                  page=item.page, resolved="written as the original prints it",
                  confidence=item.confidence)
        else:
            # The page says which words, the file's name how they are
            # spelled (`front_read.in_name`).  Offered first, not written: it
            # has fired on one real page (right) and on none of 120 engraved
            # ones, where no title is read unsurely.
            named = _field(item, "spelled", "") if role == "title" else ""
            offers = [f"set the {role} to {value!r}"]
            if named and named != value:
                offers.insert(0, f"set the {role} to {named!r}")
                entry["spelled"] = named
                was += f"; the original's file name spells those words {named!r}"
            if "may be a roman numeral: " in item.why:      # the cleaned-up reading, second
                offers.append(f"set the {role} to {item.why.split(': ', 1)[1]}")
            doubt(f"{role} read as {item.text!r} ({how(item)}) and not written: "
                  f"{item.why or 'not surely read'}{was}", page=item.page,
                  suggestions=offers, confidence=item.confidence)
        block["fields"][role] = entry
    # What this player plays, off the page that lists every player's.
    player = "".join(c for c in (block["fields"].get("part") or {}).get("text", "").casefold() if c.isalnum())
    only = _single_part(root)
    for head, names in (_field(reading, "lists", None) or {}).items():
        if only is not None and player and player == "".join(c for c in head.casefold() if c.isalnum()):
            set_plays(only, names)
            block["plays"] = list(names)
            doubt(f"{head} plays {', '.join(names)}: the original's own list, used where nothing over the staff says "
                  "which instrument it is", resolved="written as the original prints it")
    # A name the engine wrote that the page was not read as printing.  An
    # engine names things by where they stand: on a real part the first of
    # the player's instruments, top left, came out as the author of the
    # words ("GIockenspieI").  It is taken out and said, with its words as
    # the suggestion; the title and the part's own name are not touched.
    if _field(reading, "pages", []):
        for role in ("composer", "arranger", "lyricist", "rights"):
            had = before.get(role, "")
            if had and role not in seen:
                set_field(tree, role, "")
                doubt(f"the engine wrote the {role} {had!r}; nothing on the original was read as "
                      f"one, and it was taken out", suggestions=[f"set the {role} to {had!r}"])
    # "2024-25" under the composer's name is when it was written.
    for other in [o for o in block["others"] if _YEARS.match(o["text"]) and "composer" in (o.get("why") or "")]:
        block["others"].remove(other)
        block["composed"] = other["text"]
        set_composed(root, other["text"])
        doubt(f"{other['text']!r} under the composer's name is the year it was written, kept with the piece",
              page=other["page"], resolved="written as the original prints it")
    if block["others"]:
        doubt(_NOT_PLACED + _others_said(block["others"]),
              page=block["others"][0]["page"],
              suggestions=["say what each is in the piece's details, if it should be kept"])

    pages = {_field(p, "page"): p for p in _field(reading, "pages", [])}
    for seen_page in pages.values():
        block["pages"].append({"page": seen_page.page, "systems": seen_page.systems,
                               "part": seen_page.part, "source": seen_page.source})
    bars = first_part.findall("measure") if first_part is not None else []
    for movement in _field(reading, "movements", []):
        on_page = pages.get(movement.page)
        at = place(tree, spans, movement.page, movement.system,
                   on_page.systems if on_page is not None else None)
        entry = {"page": movement.page, "system": movement.system, "measure": at,
                 "number": movement.number, "title": movement.title, "tempo": movement.tempo,
                 "first": movement.first, "cues": list(movement.cues),
                 "confidence": movement.confidence, "source": movement.source,
                 "box": list(movement.box) if movement.box else None, "written": False}
        block["movements"].append(entry)
        name = repr(movement.title) if movement.title else "with no heading"
        where = f"page {movement.page}, system {movement.system + 1}"
        cues = ", ".join(movement.cues)
        if at is None:
            doubt(f"a movement starts on {where} ({name}; {cues}), and the reading's lines on "
                  f"that page are not the original's, so its first bar is not known",
                  page=movement.page,
                  suggestions=[f"mark the movement's first bar: {movement.title!r}"
                               if movement.title else "mark the movement's first bar"],
                  confidence=movement.confidence)
            continue
        sure = movement.sure
        if not sure and not movement.title and at and len(movement.cues) >= 2 \
                and _ends_piece(bars[at - 1]):
            sure = True
            entry["cues"].append("the bar before ends with a double barline")
        number = bars[at].get("number", "") if at < len(bars) else ""
        if sure:
            set_movement(tree, at, movement.number, movement.title)
            entry["written"] = True
            doubt(f"a movement starts at bar {number or at + 1} ({name}; {cues}): marked, "
                  f"and its heading written as the original prints it", page=movement.page,
                  measure=at, resolved="marked as the original prints it",
                  confidence=movement.confidence)
        else:
            doubt(f"a movement may start at bar {number or at + 1} ({name}; {cues}); "
                  f"nothing was marked", page=movement.page, measure=at,
                  suggestions=[f"start a movement here: {movement.title!r}" if movement.title
                               else "start a movement here"], confidence=movement.confidence)
    for item in _field(reading, "items", []):
        if item.role != "tempo":
            continue
        on_page = pages.get(item.page)
        at = place(tree, spans, item.page, item.system or 0,
                   on_page.systems if on_page is not None else None)
        if at is None:
            continue
        number = bars[at].get("number", "") if at < len(bars) else ""
        if not item.sure:
            doubt(f"a tempo over bar {number or at + 1} read as {item.text!r} ({how(item)}) "
                  f"and not written", page=item.page, measure=at,
                  suggestions=[f"write {item.text!r} over this bar"],
                  confidence=item.confidence)
        elif set_tempo(tree, at, item.text):
            doubt(f"tempo {item.text!r} written over bar {number or at + 1} as the original "
                  f"prints it ({how(item)})", page=item.page, measure=at,
                  resolved="written as the original prints it", confidence=item.confidence)
    for line in block["warnings"]:
        if "more than one part" in line:
            doubt(line, suggestions=["split the original by part (`sheeets parts`) and read each"])
    block["stated"] = describe(tree)
    return doubts, block
