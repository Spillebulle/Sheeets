"""A drawn page read line by line, for the tests that hold one page against another."""

import re

from sheeets.server import one_page, standing
from test_desk_line import as_drawn, bars_of


def by_line(svg: str) -> list[tuple[int, int, str]]:
    """A page's lines: the bar each begins with, how far down it stands and what is on it."""
    starts, name = standing.tops(svg), re.search(r'<svg[^>]*\sid="([^"]+)"', svg).group(1)
    held: dict[int, list[str]] = {bar: [] for bar, _y in starts}
    for text in bars_of(svg):
        bar = int(one_page._BAR.search(text).group(1))
        held[max(b for b in held if b <= bar)].append(text)
    return [(bar, y, as_drawn(held[bar], name)) for bar, y in starts]


def differs(a: str, b: str) -> str:
    a, b = (text.replace('<g class="keySig" /> ', "") for text in (a, b))
    at = next((k for k, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return f"...{a[max(0, at - 80):at + 80]} | {b[max(0, at - 80):at + 80]}"


def apart(svg: str, first: int) -> list[int]:
    """How far below its first staff each staff of a line stands."""
    down = standing.staves(svg, first)
    return [y - down[0] for y in down]
