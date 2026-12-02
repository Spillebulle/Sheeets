"""Pictures for the review screen, and the check every upload passes first.

A file is judged by its first bytes, never its name.  The reading is drawn by
Verovio with each measure tagged with its printed number (`data-n`), which is
what a doubt names, so the screen can outline the bar a doubt is about.
"""

from __future__ import annotations

import io
import math
import re
from pathlib import Path
from xml.etree import ElementTree as ET

import fitz
from PIL import Image

from .. import staff_text

PDF = "application/pdf"
# Part of the cache key for drawn pages: change it when the drawing changes,
# or every reading already drawn keeps the old pictures.
LAYOUT = "10"


class UnreadableUpload(ValueError):
    pass


def sniff(data: bytes) -> str | None:
    if data.startswith(b"%PDF"):
        return PDF
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"II*\x00") or data.startswith(b"MM\x00*"):
        return "image/tiff"
    return None


def validate_upload(data: bytes, max_pages: int) -> str:
    """The media type of an upload, or a sentence saying why it cannot be read."""
    kind = sniff(data)
    if kind is None:
        raise UnreadableUpload("This file is not a PDF or an image Sheeets can read.")
    if kind == PDF:
        try:
            with fitz.open(stream=data, filetype="pdf") as doc:
                pages = doc.page_count
                if pages:
                    doc.load_page(pages - 1).get_text()
        except Exception:
            raise UnreadableUpload("This PDF is damaged and cannot be opened.") from None
        if pages == 0:
            raise UnreadableUpload("This PDF has no pages.")
        if pages > max_pages:
            raise UnreadableUpload(f"This file has {pages} pages; the limit is {max_pages}.")
    else:
        try:
            with Image.open(io.BytesIO(data)) as image:
                image.verify()
        except Exception:
            raise UnreadableUpload("This image is damaged and cannot be opened.") from None
    return kind


def scan_pages(path: Path, media_type: str) -> int:
    if media_type == PDF:
        with fitz.open(path) as doc:
            return doc.page_count
    return 1


def scan_page_png(path: Path, media_type: str, page: int, width: int = 1600) -> bytes:
    """One page of an upload (1-based) as a PNG `width` pixels wide."""
    if media_type == PDF:
        with fitz.open(path) as doc:
            if not 1 <= page <= doc.page_count:
                raise IndexError(page)
            sheet = doc.load_page(page - 1)
            zoom = width / sheet.rect.width
            pixmap = sheet.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
            image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
            if image.width != width:
                image = image.resize((width, round(image.height * width / image.width)))
    else:
        if page != 1:
            raise IndexError(page)
        with Image.open(path) as source:
            image = source.convert("RGB")
            image = image.resize((width, round(image.height * width / image.width)))
    out = io.BytesIO()
    image.save(out, "PNG", optimize=True)
    return out.getvalue()


def scan_page_size(path: Path, media_type: str, page: int, dpi: float = 300.0
                   ) -> tuple[float, float]:
    """The size in pixels of the image the engines are given of one page of
    an upload (1-based): a PDF page rendered at `dpi` (what `transcribe`
    renders the first engine's page at), an image as it is.  The boxes of
    what the first engine detected are in these pixels."""
    if media_type == PDF:
        with fitz.open(path) as doc:
            if not 1 <= page <= doc.page_count:
                raise IndexError(page)
            rect = doc.load_page(page - 1).rect
            return rect.width * dpi / 72.0, rect.height * dpi / 72.0
    if page != 1:
        raise IndexError(page)
    with Image.open(path) as source:
        return float(source.width), float(source.height)


def toolkit(page_width_px: int = 2100, page_height_px: int = 2970):
    """A Verovio toolkit set up the way every reading is drawn."""
    import os

    import verovio

    # Off the main thread (every FastAPI request) the toolkit cannot find its
    # fonts by itself and draws nothing ("font resources are not available"),
    # so it is created without them and pointed at the package's data.
    made = verovio.toolkit(False)
    made.setResourcePath(os.path.join(os.path.dirname(verovio.__file__), "data"))
    made.setOptions({
        "pageWidth": page_width_px,
        "pageHeight": page_height_px,
        "adjustPageHeight": False,
        # The reading's own line breaks, with pages made as they fill.  With
        # "encoded" every line went on the one page and the last ones were
        # drawn off its bottom edge, out of sight.  With "line" a page whose
        # breaks could not be counted back (Copisteria writes none) became
        # one unreadable line, so "smart": every break the file has is kept
        # (threshold 0) and a line that would overflow is broken as well.
        "breaks": "smart",
        "breaksSmartSb": 0,
        "svgAdditionalAttribute": ["measure@n"],
        "footer": "none",
    })
    return made


def score_pages_svg(musicxml: Path, page_width_px: int = 2100,
                    page_height_px: int = 2970) -> list[str]:
    """The reading as SVG pages, measures tagged with their printed number."""
    return draw_pages(Path(musicxml).read_text(encoding="utf-8"), page_width_px, page_height_px)


_NOTE = {"whole": "\U0001d15d", "half": "\U0001d15e", "quarter": "\u2669",
         "eighth": "\u266a", "16th": "\U0001d161"}


_WIDE = {c: w for chars, w in (("iljtfrI.,:;'!()[] \u00a0", 0.3), ("mwMW\u2669", 0.78),
                              ("ABCDEFGHKLNOPQRSTUVXYZ&=", 0.68)) for c in chars}
_SPACE = "\u00a0"


def _width(text: str) -> float:
    """About how wide the engraver's text font sets this, in its size."""
    return sum(_WIDE.get(c, 0.48) for c in text)


def _words_over(measure: ET.Element, node: ET.Element) -> bool:
    """Whether words stand over this direction at the same place of the bar."""
    children = list(measure)
    for later in children[children.index(node) + 1:]:
        if later.tag in ("backup", "forward") or (
                later.tag == "note" and later.find("grace") is None):
            return False
        if (later.tag == "direction" and later.get("placement") == node.get("placement") == "above"
                and later.findtext("staff") == node.findtext("staff")
                and later.find("direction-type/words") is not None):
            return True
    return False


def in_order(measure: ET.Element) -> bool:
    """Texts that stand on one another over one place of a bar, a short one
    made wider with spaces that do not show.

    Verovio sets each text down as far as it will go, so a short one falls
    past a long one: over a two-bar rest "Grave" came to stand beside the
    figure, under the four lines it is printed on top of.  Half the width of
    the lowest one is enough for that; all of it lifted the words of the next
    bar over the whole pile.  The file has them from the staff upwards."""
    changed = False
    under: dict[str, float] = {}         # how wide a text over this place has to be
    for node in measure:
        if node.tag == "note" or node.tag in ("backup", "forward"):
            under.clear()
        if node.tag != "direction" or node.get("placement") != "above":
            continue
        words = node.findall("direction-type/words")
        lines = node.findall("direction-type/dashes")      # the one after a "rit."
        if not words or len(words) + len(lines) != len(node.findall("direction-type")):
            continue
        staff = node.findtext("staff") or "1"
        wide = sum(_width(w.text or "") for w in words)
        if staff in under and wide < under[staff]:
            last = words[-1]
            more = math.ceil((under[staff] - wide) / _WIDE[_SPACE])
            last.text = (last.text or "") + _SPACE * more
            changed = True
        under.setdefault(staff, 0.5 * wide)
    return changed


def broken_rests(root: ET.Element) -> bool:
    """A multi-bar rest broken before a bar of it that has something printed
    over or under it, and round a bar with a fermata, as a page is engraved.
    A bar inside such a rest is not drawn, so what stands there was nowhere
    on the page.  In every part at once: Verovio draws their bars together.
    Returns whether anything changed."""
    parts = [part.findall("measure") for part in root.findall("part")]
    breaks: set[int] = set()
    for measures in parts:
        for at, measure in enumerate(measures):
            if measure.find("direction/direction-type") is not None:
                breaks.add(at)
            if measure.find("note/notations/fermata") is not None:
                breaks |= {at, at + 1}
    changed = False
    for measures in parts:
        for at, measure in enumerate(measures):
            for attributes in measure.findall("attributes"):
                style = attributes.find("measure-style/multiple-rest/..")
                said = (style.findtext("multiple-rest") or "").strip() if style is not None else ""
                if not said.isdigit():
                    continue
                end = min(at + int(said), len(measures))
                starts = [at, *sorted(b for b in breaks if at < b < end)]
                if len(starts) == 1:
                    continue
                changed = True
                attributes.remove(style)
                for first, after in zip(starts, [*starts[1:], end]):
                    if after - first < 2:
                        # The bars inside such a rest are written with rests
                        # that are not to be printed; this one is printed.
                        for note in measures[first].findall("note"):
                            if note.find("rest") is not None:
                                note.attrib.pop("print-object", None)
                        continue
                    alone = ET.Element("attributes")
                    new = ET.SubElement(ET.SubElement(alone, "measure-style"), "multiple-rest")
                    new.text = str(after - first)
                    into = measures[first]
                    note = next((k for k, c in enumerate(into) if c.tag == "note"), len(into))
                    into.insert(note, alone)
                if not len(attributes):
                    measure.remove(attributes)
                break
    return changed


def lines_over_rests(root: ET.Element) -> bool:
    """The dashed line after a "rall." over a multi-bar rest, ended in the
    first bar of the rest.

    The file ends it at the head of the bar after the rest, and Verovio counts
    the bars between by the file's, where it draws the rest as one: the line
    was looked for two bars further on and not drawn.  The end of the one bar
    it draws is the same place.  A line that goes on past such a rest into
    later bars is not drawn; its words are."""
    changed = False
    for part in root.findall("part"):
        measures = part.findall("measure")
        begun = False
        for at, measure in enumerate(measures):
            said = (measure.findtext("attributes/measure-style/multiple-rest") or "").strip()
            lines = [mark.get("type") for mark in measure.iter("dashes")]
            begun = begun or "start" in lines
            after = measures[at + int(said)] if said.isdigit()                 and at + int(said) < len(measures) else None
            if begun and after is not None and int(said) > 1 and "stop" not in lines:
                for child in list(after):
                    if child.tag in ("note", "backup", "forward"):
                        break
                    if child.tag == "direction" and staff_text.is_end(child):
                        after.remove(child)
                        measure.insert(next((k for k, c in enumerate(measure) if c.tag == "barline"
                                             and c.get("location", "right") == "right"),
                                            len(measure)), child)
                        begun, changed = False, True
            if "stop" in lines and lines[-1] == "stop":
                begun = False
    return changed


def without_lines_undrawn(made, music: str, pages: list[str]) -> str | None:
    """The score without the dashed lines Verovio had no room for, or None
    where each was drawn.

    A line with no room after its words takes their place from them as well:
    "poco rall." over one bar of rest was drawn through the new tempo in the
    next bar, where without its line it stands under it."""
    if '<dashes' not in music:
        return None
    ids = [found.group(1) for found in re.finditer(
        r'<(?:dir|tempo)\b[^>]*?xml:id="([^"]+)"[^>]*?extender="true"', made.getMEI())]
    drawn = "".join(pages)
    tree = ET.ElementTree(ET.fromstring(music))
    starts = [(at, group, node) for part in tree.getroot().findall("part")
              for at, measure in enumerate(part.findall("measure"))
              for node in measure.findall("direction") for group in node.findall("direction-type")
              if any(mark.get("type") == "start" for mark in group.findall("dashes"))]
    starts.sort(key=lambda one: one[0])             # as Verovio holds them, bar by bar
    if len(ids) != len(starts):
        return None
    undrawn = [one for one, name in zip(starts, ids) if not any(
        "<rect" in drawn[found.end():drawn.find("<g", found.end())]
        for found in re.finditer(rf'<g [^>]*id="{re.escape(name)}"', drawn))]
    if not undrawn:
        return None
    for _at, group, node in undrawn:
        node.remove(group)
    staff_text.mend_lines(tree)
    return ET.tostring(tree.getroot(), encoding="unicode")


def said_repeats(root: ET.Element) -> bool:
    """A sign that repeats several bars, said in words over its first bar.

    Verovio has a sign for one bar and for two, and drew the owner's four-bar
    sign as three empty bars and a one-bar sign, which is other music."""
    changed = False
    for part in root.iter("part"):
        inside = False
        for measure in part.findall("measure"):
            for attributes in measure.findall("attributes"):
                for style in attributes.findall("measure-style"):
                    sign = style.find("measure-repeat")
                    if sign is None:
                        continue
                    count = (sign.text or "").strip()
                    if sign.get("type") == "start" and count.isdigit() and int(count) > 1:
                        inside = True
                        said = ET.Element("direction", placement="above")
                        words = ET.SubElement(ET.SubElement(said, "direction-type"), "words",
                                              {"font-weight": "bold"})
                        words.text = f"Repeat the last {count} bars"
                        measure.insert(list(measure).index(attributes) + 1, said)
                    elif not (inside and sign.get("type") == "stop"):
                        continue
                    else:
                        inside = False
                    style.remove(sign)
                    if not len(style):
                        attributes.remove(style)
                    changed = True
    return changed


def for_verovio(musicxml: str) -> str:
    """The file as Verovio has to be handed it to draw what it says.  The
    copy that is drawn; never the file.  Measured on Verovio 6.4.1:

    *   **What stands over a multi-bar rest.**  Reading a bar, it stops at
        the `<attributes>` that holds `<multiple-rest>` and reads nothing
        after it, so a tempo, a rehearsal letter, a dynamic or a movement's
        heading in the first bar of a multi-bar rest was not drawn at all,
        nor a change of time or clef stated in the same `<attributes>`.  A
        percussion part changes tempo over its rests more often than over
        its notes.  What comes before that element is read, so the
        `<measure-style>` is given an `<attributes>` of its own after the
        bar's directions.
    *   **What stands inside one**: `broken_rests`.
    *   **A dashed line over one**: `lines_over_rests`.
    *   **Words round a metronome mark.**  It draws a direction's words
        first and its metronome mark after them whatever their order, with
        no space between: "c. (note) = 34 (in 8)" came out "c.(in 8)(note) =
        34".  Words before the mark are given a space; a mark with words
        after it is written out as words, its note as the character.
    *   **Texts over one another**: `in_order`.
    *   **A metronome mark under other words.**  It stacks tempos outside
        every other text of the bar: "Allegro" over "Con Fuoco (note) = 130"
        came out the other way round.  Such a mark is written out as words
        too, so that the two are the same to it and stack as the file has
        them, the nearer to the staff first.
    """
    if not any(tag in musicxml for tag in ("<multiple-rest", "<metronome", "<measure-repeat")):
        return musicxml
    root = ET.fromstring(musicxml)
    changed = said_repeats(root)
    changed = lines_over_rests(root) or changed
    changed = broken_rests(root) or changed
    for measure in root.iter("measure"):
        for node in measure.findall("direction"):
            kinds = [kind for kind in node.findall("direction-type")
                     if kind.find("dashes") is None]
            marks = [k for k, kind in enumerate(kinds) if kind.find("metronome") is not None]
            under = len(marks) == 1 and _words_over(measure, node)
            if len(marks) != 1 or (len(kinds) == 1 and not under):
                continue
            at = marks[0]
            if any(kind.find("words") is None for k, kind in enumerate(kinds) if k != at):
                continue
            if at == len(kinds) - 1 and not under:
                for kind in kinds[:at]:
                    last = kind.find("words")
                    if last.text and not last.text.endswith(" "):
                        last.text += " "
                        last.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                        changed = True
                continue
            mark = kinds[at].find("metronome")
            note = _NOTE.get((mark.findtext("beat-unit") or "").strip())
            if note is None or mark.find("per-minute") is None:
                continue
            said = [(kind.find("words").text or "").strip() if k != at else
                    f"{note}{'.' if mark.find('beat-unit-dot') is not None else ''} = "
                    f"{(mark.findtext('per-minute') or '').strip()}"
                    for k, kind in enumerate(kinds)]
            if len(kinds) == 1:
                bold = mark.get("font-weight", "bold")
                ET.SubElement(kinds[0], "words", {"font-weight": bold, "font-style": "normal"})
                kinds[0].remove(mark)
            keep = kinds[0 if at or len(kinds) == 1 else 1]
            keep.find("words").text = " ".join(filter(None, said))
            for kind in kinds:
                if kind is not keep:
                    node.remove(kind)
            changed = True
        for attributes in measure.findall("attributes"):
            style = next((s for s in attributes.findall("measure-style")
                          if s.find("multiple-rest") is not None), None)
            if style is None:
                continue
            children = list(measure)
            after = children[children.index(attributes) + 1:]
            last = max((i for i, c in enumerate(after)
                        if c.tag in ("direction", "print", "barline")
                        and not (c.tag == "barline" and c.get("location", "right") == "right")),
                       default=-1)
            if last < 0 and len(attributes) == 1:
                break
            attributes.remove(style)
            alone = ET.Element("attributes")
            alone.append(style)
            measure.insert(children.index(attributes) + 1 + last + 1, alone)
            if not len(attributes):
                measure.remove(attributes)
            changed = True
            break
        changed = in_order(measure) or changed
    return ET.tostring(root, encoding="unicode") if changed else musicxml


rests_last = for_verovio


# A staff that changes to one line in the middle of a piece.
#
# Verovio 6.4.1 takes the number of lines a staff has from the first
# `<staff-details>` of the part and draws every bar of the piece with it.  A
# later one is not read from MusicXML, and a `<staffDef lines="1">` in a later
# `<scoreDef>` of its own format changes nothing either, at the head of a line
# or inside it (tried both, 2026-12-02).  So the bars are drawn on five lines
# with their notes on the middle one, and four lines are taken off the picture.
_SVG = "{http://www.w3.org/2000/svg}"
_STEPS = "CDEFGAB"
_STAFF_LINE = re.compile(r"^M\s*(-?[\d.]+)[ ,]+(-?[\d.]+)\s*L\s*(-?[\d.]+)[ ,]+(-?[\d.]+)$")
_ONE_LINE_ID = "one-line-"


def _up(step: ET.Element | None, octave: ET.Element | None, by: int) -> None:
    if step is None or octave is None or (step.text or "").strip() not in _STEPS:
        return
    at = int(octave.text) * 7 + _STEPS.index(step.text.strip()) + by
    step.text, octave.text = _STEPS[at % 7], str(at // 7)


def _on_five(note: ET.Element) -> None:
    """A note or rest written for a staff of one line (which is E4 under the
    clef it stands under), placed as far from the middle line of five."""
    rest = note.find("rest")
    if rest is not None:
        if rest.find("display-step") is None:
            # A whole rest hangs from the one line there is; from the fourth
            # line, where five have it, it would hang from nothing.
            if rest.get("measure") == "yes" or note.findtext("type") in (None, "whole"):
                ET.SubElement(rest, "display-step").text = "B"
                ET.SubElement(rest, "display-octave").text = "4"
        else:
            _up(rest.find("display-step"), rest.find("display-octave"), 4)
        return
    for tag, step, octave in (("pitch", "step", "octave"),
                              ("unpitched", "display-step", "display-octave")):
        node = note.find(tag)
        if node is not None:
            _up(node.find(step), node.find(octave), 4)


def five_for_one(musicxml: str) -> tuple[str, dict[str, set[int]]]:
    """The file with every bar on five lines where a staff of it changes to
    one or back, and which bars those are: {the id of the bar as it will be
    drawn: the staves of the system, counted from 0}.  A part on one line
    from its first bar to its last is drawn rightly as it is, and a file with
    no such change comes back untouched."""
    if "<staff-lines>" not in musicxml:
        return musicxml, {}
    root = ET.fromstring(musicxml)
    parts = root.findall("part")
    drawn = parts[0].findall("measure") if parts else []
    found: dict[str, set[int]] = {}
    above = 0
    for part in parts:
        measures = part.findall("measure")
        staves = max([int(n.text) for n in part.iter("staves") if (n.text or "").isdigit()] or [1])
        for staff in range(1, staves + 1):
            lines, held, clef = 5, [], None
            same: list[tuple[ET.Element, ET.Element]] = []
            for measure in measures:
                for attributes in measure.findall("attributes"):
                    stated = [d for d in attributes.findall("staff-details")
                              if int(d.get("number", 1)) == staff
                              and (d.findtext("staff-lines") or "").strip().isdigit()]
                    for mark in attributes.findall("clef"):
                        if int(mark.get("number", 1)) != staff:
                            continue
                        sign = (mark.findtext("sign") or "").strip()
                        if stated and sign == clef == "percussion":
                            same.append((attributes, mark))
                        clef = sign
                    for details in stated:
                        lines = int(details.findtext("staff-lines"))
                held.append(lines)
            if 1 not in held or len(set(held)) == 1:
                continue
            # The clef is said again at such a change, and the page prints it
            # no second time inside a line.
            for attributes, mark in same:
                attributes.remove(mark)
            for at, (measure, count) in enumerate(zip(measures, held)):
                for details in measure.findall("attributes/staff-details"):
                    if int(details.get("number", 1)) == staff:
                        for node in details.findall("staff-lines"):
                            node.text = "5"
                if count != 1 or at >= len(drawn):
                    continue
                for note in measure.findall("note"):
                    if int(note.findtext("staff") or 1) == staff:
                        _on_five(note)
                name = drawn[at].get("id")
                if not name:
                    name = f"{_ONE_LINE_ID}{at}"
                    drawn[at].set("id", name)
                found.setdefault(name, set()).add(above + staff - 1)
        above += staves
    return (ET.tostring(root, encoding="unicode"), found) if found else (musicxml, {})


def _line(path: ET.Element) -> list[float] | None:
    met = _STAFF_LINE.match((path.get("d") or "").strip())
    return [float(v) for v in met.groups()] if met else None


def off_the_page(svg: str, bars: dict[str, set[int]]) -> str:
    """The picture with four of the five lines taken off the staves of
    `bars`, and the barlines there as long as a staff of one line has them: a
    space each way.  Each such staff keeps where its five lines were as
    `data-span`, because a bar is as high as it was for a marking or an
    outline laid on it (`viewer.page_boxes`)."""
    if not any(f'id="{name}"' in svg for name in bars):
        return svg
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
    root = ET.fromstring(svg)
    for measure in root.iter(f"{_SVG}g"):
        one = bars.get(measure.get("id") or "")
        if one is None or "measure" not in (measure.get("class") or "").split():
            continue
        ends: list[tuple[float, float]] = []       # (where the line ended, where it ends now)
        staves = [c for c in measure if "staff" in (c.get("class") or "").split()]
        for at in one:
            if at >= len(staves):
                continue
            paths = sorted(((line[1], path) for path in staves[at].findall(f"{_SVG}path")
                            if (line := _line(path)) and line[1] == line[3]), key=lambda p: p[0])
            if len(paths) != 5:
                continue
            ys = [y for y, _ in paths]
            for k, (_, path) in enumerate(paths):
                if k != 2:
                    staves[at].remove(path)
            staves[at].set("data-span", f"{ys[0]:g} {ys[4]:g}")
            ends += [(ys[0], ys[1]), (ys[4], ys[3])]
        for barline in measure.iter(f"{_SVG}g"):
            if "barLine" not in (barline.get("class") or "").split():
                continue
            for path in barline.iter(f"{_SVG}path"):
                line = _line(path)
                if line is None or line[0] != line[2]:
                    continue
                for old, new in ends:
                    for k in (1, 3):
                        if abs(line[k] - old) < 12:      # a barline may run over by half a line's width
                            line[k] = new
                path.set("d", f"M{line[0]:g} {line[1]:g} L{line[2]:g} {line[3]:g}")
    return ET.tostring(root, encoding="unicode")


def draw_pages(musicxml: str, page_width_px: int = 2100,
               page_height_px: int = 2970, options: dict | None = None) -> list[str]:
    """MusicXML text as SVG pages.  An `id` on a measure or a note in the
    file is kept on what is drawn, which is how the editor knows which note
    was touched."""
    made = toolkit(page_width_px, page_height_px)
    if options:
        made.setOptions(options)
    music, one_line = five_for_one(for_verovio(musicxml))
    if not made.loadData(music):
        raise ValueError("The reading could not be drawn.")
    pages = [made.renderToSVG(n) for n in range(1, made.getPageCount() + 1)]
    fewer = without_lines_undrawn(made, music, pages)
    if fewer is not None and made.loadData(fewer):
        pages = [made.renderToSVG(n) for n in range(1, made.getPageCount() + 1)]
    return [off_the_page(svg, one_line) for svg in pages] if one_line else pages
