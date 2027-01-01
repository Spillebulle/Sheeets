"""Whose page is whose, in a file of several printed parts.

A sidecar's `pages` say which bars are on which page.  In an ordinary file
that is one run of bars after another, and every part has every page.  In a
file read as several printed parts (`several_parts`) each part counts its own
bars from 0 on pages of its own, so the span carries the id of the first of
its parts (`part`) and how many there are (`parts`), and a bar is looked up on
the pages of its part only.  A span with no `part` is everybody's.
"""

from __future__ import annotations

from typing import Any, Sequence
from xml.etree import ElementTree as ET


def _said(span: Any, key: str) -> Any:
    return span.get(key) if isinstance(span, dict) else getattr(span, key, None)


def apart(spans: Sequence) -> bool:
    """Whether these pages are of several printed parts."""
    return any(_said(span, "part") for span in spans)


def of_part(spans: Sequence, part: str | None, ids: Sequence[str] = ()) -> list:
    """The spans that hold a part's bars.  `ids` are the file's part ids in
    order, for a printed part that was read as several; no `part` given means
    the first of the file."""
    if not apart(spans):
        return list(spans)
    part = part or (ids[0] if ids else _said(spans[0], "part"))
    out = []
    for span in spans:
        first = _said(span, "part")
        if first in ids and part in ids:
            many = max(int(_said(span, "parts") or 1), 1)
            if ids.index(first) <= ids.index(part) < ids.index(first) + many:
                out.append(span)
        elif first in (None, part):
            out.append(span)
    return out


def ids_of(tree: ET.ElementTree) -> list[str]:
    return [part.get("id", "") for part in tree.getroot().findall("part")]


def printed(spans: Sequence, ids: Sequence[str]) -> list[list[str]]:
    """The ids of each printed part, in the file's order; none where the file
    is a score or a part like any other."""
    firsts = {_said(span, "part") for span in spans} if apart(spans) else set()
    out: list[list[str]] = []
    for one in ids if firsts else ():
        if one in firsts or not out:
            out.append([])
        out[-1].append(one)
    return out


def view(tree: ET.ElementTree, span: Any) -> ET.ElementTree:
    """The file as this page sees it: the parts it is of and no other, the
    very same elements, so that what is written there is written in the file."""
    first, ids = _said(span, "part"), ids_of(tree)
    if not first or first not in ids:
        return tree
    at = ids.index(first)
    mine = set(ids[at:at + max(int(_said(span, "parts") or 1), 1)])
    root = ET.Element(tree.getroot().tag, dict(tree.getroot().attrib))
    for child in tree.getroot():
        if child.tag != "part" or child.get("id") in mine:
            root.append(child)
    return ET.ElementTree(root)
