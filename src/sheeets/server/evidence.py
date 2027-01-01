"""What a doubt is about, to be looked at: the place on the page, the same
place as the file has it, and as the first engine's second reading had it.

The owner asked for it on 2026-12-04: a doubt always shows the part it is
about, whatever that is -- a bar, a line, a word over the staff, the title --
on the page and in both readings, the second only where it differs.  Until
then only a doubt about one bar with another version of it had a picture.

`places` gives them.  Everything comes from what the version was stored with:
the boxes of its bars (`choices.bar_boxes`), of the words beside the staff and
of the title page, and the two readings' files.  A place is found from, in this
order: the words the doubt quotes, the bar it is on, the line or the bars its
text names, and then the whole page.  Only a doubt about the whole piece has
none.  Nothing here decides or changes anything.
"""

from __future__ import annotations

import re
from typing import Callable, Mapping, Sequence
from xml.etree import ElementTree as ET

from .. import page_spans
from . import choices

WHOLE = [0.0, 0.0, 1.0, 1.0]
MOST = 12                              # places drawn for one doubt
WORDS = ("staff-text", "front-matter", "text", "instrument")
_LINE = re.compile(r"\b(?:system|line) (\d+)\b")
_PAGE = re.compile(r"\bpage (\d+)\b")
_BARS = re.compile(r"\bbars? (\d+(?:(?:, | and | to |-|–)\d+)*)")
_FIELDS = {"title": "Title", "subtitle": "Subtitle", "part": "Part", "composer": "Composer",
           "arranger": "Arranger", "lyricist": "Lyricist", "dedication": "Dedication",
           "rights": "Copyright"}


def around(box: Sequence[float], wide: float = 0.3, tall: float = 0.07) -> list[float]:
    """A box with enough of the page round it to see where it stands."""
    out = []
    for low, high, least in ((box[0], box[2], wide), (box[1], box[3], tall)):
        size = min(max((high - low) * 1.15, least), 1.0)
        start = min(max((low + high - size) / 2, 0.0), 1.0 - size)
        out.append((round(start, 4), round(start + size, 4)))
    return [out[0][0], out[1][0], out[0][1], out[1][1]]


def _join(boxes: Sequence[Sequence[float]]) -> list[float]:
    return [min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes)]


def _quoted(text: str, detail: str) -> bool:
    return bool(text) and (f"'{text}'" in detail or f'"{text}"' in detail or f"“{text}”" in detail)


class Evidence:
    """One version, ready to be asked about its doubts."""

    def __init__(self, tree: ET.ElementTree, report: Mapping, boxes: Mapping[str, Mapping],
                 size_of: Callable[[int], tuple[float, float] | None],
                 own: ET.ElementTree | None = None, own_paired: tuple | None = None):
        self.tree, self.report, self.boxes = tree, report, boxes
        self.size_of, self.own, self.own_paired = size_of, own, own_paired
        self.parts = tree.getroot().findall("part")
        self.ids = page_spans.ids_of(tree)
        self.spans = [s for s in report.get("pages") or []
                      if isinstance(s, dict) and isinstance(s.get("page"), int)]

    # ------------------------------------------------------------ places

    def _part(self, part_id: str | None) -> ET.Element | None:
        return next((p for p in self.parts if p.get("id") == part_id),
                    self.parts[0] if self.parts and not part_id else None)

    def _lines(self, page: int) -> list[list[int]]:
        """The measures of each line of a page, top to bottom."""
        span = next((s for s in self.spans if s["page"] == page), None)
        part = self._part(span.get("part")) if span is not None else None
        if span is None or part is None:
            return []
        measures = part.findall("measure")
        first = int(span.get("first_measure") or 0)
        out: list[list[int]] = []
        for index in range(first, min(first + int(span.get("measures") or 0), len(measures))):
            if not out or any(p.get("new-system") == "yes" for p in measures[index].findall("print")):
                out.append([])
            out[-1].append(index)
        return out

    def _span_of(self, measure: int, part_id: str | None) -> dict | None:
        return next((s for s in page_spans.of_part(self.spans, part_id, self.ids)
                     if int(s.get("first_measure") or 0) <= measure
                     < int(s.get("first_measure") or 0) + int(s.get("measures") or 0)), None)

    def _page_of(self, measure: int, part_id: str | None = None) -> int | None:
        span = self._span_of(measure, part_id)
        return span["page"] if span else None

    def _whose(self, page: int) -> str | None:
        """The part a page is of, where the file holds several printed ones."""
        return next((s.get("part") for s in self.spans if s["page"] == page), None)

    def _seen(self, part_id: str | None, first: int, last: int) -> tuple[int, list[float]] | None:
        """(page, box) of these bars, every one of them that has a box on the
        page of the first that has one."""
        held = [self.boxes[part_id]] if part_id in self.boxes else list(self.boxes.values())
        found = [bars[str(k)] for bars in held for k in range(first, last + 1) if str(k) in bars]
        if not found:
            return None
        page = found[0][0]
        return page, _join([b[1:] for b in found if b[0] == page])

    def _drawn(self, tree: ET.ElementTree, part_id: str, first: int, last: int, name: str,
               number: str | None = None) -> tuple[str, list] | None:
        return choices.excerpt(tree, part_id, first, last, name, number)

    def _bars(self, part_id: str | None, first: int, last: int, label: str,
              name: str) -> dict | None:
        """The place of these bars, with the file's and the second reading's."""
        part = self._part(part_id)
        measures = part.findall("measure") if part is not None else []
        if not 0 <= first < len(measures):
            return None
        last = min(last, len(measures) - 1)
        seen = self._seen(part_id, first, last)
        page, box = seen if seen else (self._page_of(first, part_id), None)
        if box is None and page is not None:       # its line, or else the page
            line = next((ln for ln in self._lines(page) if first in ln), None)
            near = self._seen(part_id, line[0], line[-1]) if line else None
            box = near[1] if near and near[0] == page else \
                list((self._span_of(first, part_id) or {}).get("box") or WHOLE)
        out = {"label": label, "page": page, "box": box, "mark": None, "text": None,
               "svg": "", "again": None, "agree": False}
        mine = self._drawn(self.tree, part.get("id"), first, last, f"{name}a")
        if mine is None:
            return out
        marks: set[str] = set()
        if first == last and self.own is not None:
            try:
                found = choices.decisions.other_bar(self.tree, self.own, part.get("id"), first,
                                                    self.own_paired)
            except Exception:
                found = None
            theirs = self._drawn(self.own, part.get("id"), found[0], found[0], f"{name}b",
                                 measures[first].get("number")) if found else None
            if theirs is not None:
                marks, others = choices.differing(mine[1], theirs[1])
                if marks or others:
                    out["again"] = {"svg": choices.marked(choices.draw(theirs[0]), others),
                                    "differs": len(others)}
                else:
                    out["agree"] = True
        out["svg"] = choices.marked(choices.draw(mine[0]), marks)
        return out

    def _word(self, label: str, page: int, box: Sequence[float], text: str, where: str) -> dict:
        return {"label": label, "page": page, "box": around(box),
                "mark": [round(v, 4) for v in box], "text": text, "where": where, "svg": "",
                "again": None, "agree": False}

    def _words(self, doubt: Mapping) -> list[dict]:
        """The titles, names and words beside the staff a doubt is about."""
        detail, page = str(doubt.get("detail") or ""), doubt.get("page")
        text = str(doubt.get("text") or "")
        out: list[dict] = []
        front = self.report.get("front_matter") or {}
        if doubt.get("kind") in ("front-matter", "text"):
            listed = [(_FIELDS.get(name, name.capitalize()), one)
                      for name, one in (front.get("fields") or {}).items()]
            listed += [("Words on the original", one) for one in front.get("others") or []]
            for label, one in listed:
                if isinstance(one, dict) and one.get("box") and _quoted(one.get("text"), detail) \
                        and page in (None, one.get("page")):
                    out.append(self._word(label, one["page"], one["box"], one["text"],
                                          "in the reading" if one.get("written") else "not in the reading"))
        for one in ((self.report.get("staff_text") or {}).get("items") or []) if not out else []:
            if not isinstance(one, dict) or not one.get("box") or page not in (None, one.get("page")) \
                    or not (_quoted(one.get("text"), detail) or text and one.get("text") == text):
                continue
            at = one.get("measure")
            if doubt.get("measure") is not None and at != doubt["measure"]:
                continue
            size = self.size_of(one["page"])
            box = choices.on_page(tuple(one["box"]), size) if size else None
            if box is None:
                continue
            number = None
            part = self._part(one.get("part"))
            if at is not None and part is not None:
                measures = part.findall("measure")
                number = measures[at].get("number") if 0 <= at < len(measures) else None
            out.append(self._word("Words beside the staff", one["page"], box, one["text"],
                                  "not in the reading" if not one.get("written") else
                                  f"in the reading, at bar {number}" if number else "in the reading"))
        return out

    def _named(self, doubt: Mapping) -> list[dict]:
        """The line, or the bars, a doubt about a page names in its words."""
        detail = str(doubt.get("detail") or "")
        told = _PAGE.search(detail)
        page = doubt.get("page") or (int(told[1]) if told else None)
        if page is None:
            return []
        line = _LINE.search(detail)
        if line:
            lines = self._lines(page)
            at = int(line[1]) - 1
            if 0 <= at < len(lines):
                found = self._bars(self._whose(page), lines[at][0], lines[at][-1],
                                   f"Line {at + 1} of page {page}", "l")
                return [found] if found else []
        whose = self._whose(page)
        part = self._part(whose)
        numbers: dict[str, int | None] = {}
        for k, measure in enumerate(part.findall("measure") if part is not None else []):
            number = measure.get("number") or ""
            numbers[number] = None if number in numbers else k      # two of one number: neither
        out, done = [], set()
        for match in _BARS.finditer(detail):
            run = re.fullmatch(r"(\d+)(?: to |-|–)(\d+)", match[1])
            for first, last in ([(run[1], run[2])] if run else
                                [(n, n) for n in re.findall(r"\d+", match[1])]):
                a, b = numbers.get(first), numbers.get(last)
                if a is None or b is None or b < a or b - a > 12 or (a, b) in done \
                        or self._page_of(a, whose) != page or len(out) >= MOST:
                    continue
                done.add((a, b))
                found = self._bars(whose, a, b, f"Bar {first}" if a == b else
                                   f"Bars {first} to {last}", f"b{len(out)}")
                if found:
                    out.append(found)
        return out

    def places(self, doubt: Mapping) -> list[dict]:
        """Where to look for this doubt and what both readings have there, all
        on one page of the scan; empty for one about the whole piece.  Each is
        {"label", "page", "box", "mark", "text", "where", "svg", "again",
        "agree"}: `box` the part of the page to show and `mark` the very words
        in it (fractions of the page), then the file's music or words, then the
        second reading's where it differs; `agree` where it has the same."""
        at = doubt.get("measure")
        words = self._words(doubt)
        if at is not None:
            found = self._bars(doubt.get("part"), int(at), int(at),
                               f"Bar {doubt['number']}" if doubt.get("number") else "The bar", "m")
            if found:
                if words and words[0]["page"] == found["page"] and found["box"]:
                    found["mark"] = words[0]["mark"]
                    found["box"] = _join([found["box"], words[0]["mark"]])
                    found["text"], found["where"] = words[0]["text"], words[0]["where"]
                return [found]
        out = words[:MOST] or self._named(doubt)
        if not out:
            told = _PAGE.search(str(doubt.get("detail") or ""))
            page = doubt.get("page") or (int(told[1]) if told else None)
            if page is None:
                return []
            out = [{"label": f"Page {page}", "page": page, "box": list(WHOLE), "mark": None,
                    "text": None, "svg": "", "again": None, "agree": False}]
        return [p for p in out if p["page"] == out[0]["page"] and p["box"]]
