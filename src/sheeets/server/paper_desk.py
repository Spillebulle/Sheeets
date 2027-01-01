"""The desk over a file of several parts printed each on its own paper.

Every paper has a `desk.Desk` of its own, on a file with that part alone, and
is told only the edits that touch it: so a page, a line drawn in a press's
frame and a page settled without being drawn are what they are for a piece of
one part, and cost no more however many papers the file holds.  What is *told*
of the piece (the bars, what does not add up, what is selected) is the whole
file's and comes from the desk above.  This joins the papers' pages to the one
run the screen turns through.
"""

from __future__ import annotations

from xml.etree import ElementTree as ET

from .. import edits, front_matter, papers
from . import one_page, viewer

# The piece's details that a paper prints as its own where it has its own.
_ITS_OWN = ("title", "part")


class PaperShelf:
    """One paper of a version, as `desk.Desk` is handed a version.  `worked`:
    the paper of the file as it is with the edits named so (`PaperDesk.made`)."""

    def __init__(self, over: "PaperDesk", shelf, state: dict, k: int, worked: str = "") -> None:
        self.over, self.shelf, self.state, self.k, self.worked = over, shelf, state, k, worked
        self.id = f"{shelf.id}/{k}" + (f"/{worked}" if worked else "")

    def source(self):
        from .desk import copied
        tree = self.state["tree" if self.worked else "origin"]
        found = papers.groups(tree)
        return edits.finish(copied(papers.alone(tree, found[self.k], papers.titled(found))))

    def spans(self) -> list[dict]:
        return []                       # told of the whole file, by the desk above

    def index(self, how: viewer.Print) -> dict:
        return self.over.slices(self.shelf, how)[self.k]

    def page(self, how: viewer.Print, page: int) -> str | None:
        begin = self.index(how)["from"]
        return None if begin is None or self.worked else self.shelf.page(how, begin + page)

    def title(self) -> str:
        return self.shelf.title()


def named(op: dict) -> list[str] | None:
    """The parts an edit is made in; None for one of the whole file."""
    return op.get("alone") or ([op["part"]] if op.get("part") else None)


class PaperDesk:
    def __init__(self, whole) -> None:
        self.whole = whole              # the desk above
        self.desks: dict[int, object] = {}
        self.sliced: dict[tuple, list[dict]] = {}

    def desk(self, k: int):
        if k not in self.desks:
            self.desks[k] = type(self.whole)(keep=8, above=False)
        return self.desks[k]

    def slices(self, shelf, how: viewer.Print) -> list[dict]:
        """The version's index, paper by paper: pages and staves from each one's own first."""
        key = (shelf.id, how)
        if key not in self.sliced:
            index, boxes = shelf.index(how), {}
            for box in index["boxes"]:
                boxes.setdefault(index["whose"][box[0] - 1], []).append(box)
            out = []
            for k, sheet in enumerate(index["sheets"]):
                begin = index["whose"].index(k) if k in index["whose"] else 0
                out.append({"from": begin, "pages": index["whose"].count(k),
                            "numbers": sheet["numbers"][:sheet["first"] + sheet["bars"]],
                            "boxes": [[b[0] - begin, b[1], b[2] - sheet["staff"], *b[3:]] for b in boxes.get(k, [])]})
            while len(self.sliced) > 8:
                del self.sliced[next(iter(self.sliced))]
            self.sliced[key] = out
        return self.sliced[key]

    @staticmethod
    def mine(ops: list[dict], paper: papers.Paper) -> list[dict]:
        """The edits that touch this paper, as they are made on it alone."""
        out = []
        for op in ops:
            parts = named(op)
            if parts is not None and not set(parts) & set(paper.parts):
                continue
            if op.get("op") == "front" and (op.get("field") == "part" or (op.get("field") in _ITS_OWN and paper.title)):
                continue
            out.append({k: v for k, v in op.items() if k != "alone"})
        return out

    @staticmethod
    def worked_on(ops: list[dict], paper: papers.Paper) -> bool:
        return any(set(named(op) or ()) & set(paper.parts) for op in ops)

    @staticmethod
    def _whose(found: list[papers.Paper], part: str | None) -> int | None:
        return next((k for k, paper in enumerate(found) if part in paper.parts), None)

    def pressed(self, found: list[papers.Paper], ops: list[dict]) -> int:
        """The paper the last edit was made on."""
        for op in reversed(ops):
            k = self._whose(found, (named(op) or [None])[0])
            if k is not None:
                return k
        return 0

    def made(self, shelf, state: dict, ops: list[dict], k: int) -> tuple:
        """A paper's desk, what it is handed, the edits made on it and how it
        then is.  An edit it cannot make alone (one over the bars that only
        fill the part up, say) is made in the whole file, and the paper is
        then that file's, laid out from there."""
        from .desk import Stopped
        desk, its, mine = self.desk(k), PaperShelf(self, shelf, state, k), self.mine(ops, state["papers"][k])
        try:
            one = desk.replay(its, mine)
        except Stopped:
            one = None
        if one is not None and len(one["tree"].getroot().find("part").findall("measure")) == state["papers"][k].end:
            return desk, its, mine, one
        its = PaperShelf(self, shelf, state, k, self.whole.keys(shelf.id, ops)[-1][:16])
        one = desk.replay(its, [])
        one["fresh"] = True
        return desk, its, [], one

    def starts(self, shelf, state: dict, ops: list[dict], how: viewer.Print, k: int) -> list[int]:
        """Where the pages of a paper begin.  One nothing was done to is not opened."""
        from .desk import _starts
        if not self.worked_on(ops, state["papers"][k]) and self.desk(k).kept(f"{shelf.id}/{k}", []) is None:
            return _starts(self.slices(shelf, how)[k])
        desk, its, _ops, one = self.made(shelf, state, ops, k)
        return one_page.unkept(one["tree"], desk.laid_out(its, one, how)["starts"])

    def preview(self, shelf, state: dict, ops: list[dict], how: viewer.Print, page: int | None, focus: dict | None) -> dict:
        found = state["papers"]
        begin = [self.starts(shelf, state, ops, how, k) for k in range(len(found))]
        k, measure, local = 0, None, 0
        if page is not None:
            local = min(max(page - 1, 0), sum(map(len, begin)) - 1)
            while local >= len(begin[k]):
                local, k = local - len(begin[k]), k + 1
        elif focus is not None:
            parts, part = [p for paper in sorted(found, key=lambda paper: paper.at) for p in paper.parts], focus.get("part")
            if isinstance(part, int):           # (its place in the file)
                part = parts[part] if 0 <= part < len(parts) else None
            k, measure = self._whose(found, part) or 0, focus["measure"]
        elif state["select"]:
            k, measure = self._whose(found, state["select"][0][0]) or 0, state["select"][0][1]
        elif ops:
            k, at = self.pressed(found, ops), ops[-1].get("to", ops[-1].get("measure"))
            measure = at if isinstance(at, int) else None
        desk, its, mine, one = self.made(shelf, state, ops, k)
        if measure is not None:
            measure = max(min(measure, found[k].end - 1), found[k].first)
        got = desk.shown(its, one, mine, how, local, measure)
        begin[k] = got["starts"] or begin[k]
        if got["svg"] and papers.stamp_of(got["svg"]) is None:
            got["svg"] = papers.stamped(got["svg"], k)
        return {**self.told(shelf, state, got.pop("places"), k), **got,
                "pages": sum(map(len, begin)), "page": sum(map(len, begin[:k])) + got["page"],
                "starts": [s for one in begin for s in one], "whose": [j for j, one in enumerate(begin) for _ in one]}

    def told(self, shelf, state: dict, places, k: int) -> dict:
        """What is told of a state beside a page of one paper: the bars' numbers
        and where they were are that paper's, which every page is read by."""
        told = self.whole._tell(shelf, state, places, state["papers"][k].parts)
        own = told["sheets"][k]
        if k and "front" in told:       # (the movements of the file are its first part's)
            only = ET.Element("score-partwise")
            only.append(next(p for p in state["tree"].getroot().findall("part") if p.get("id") == own["parts"][0]))
            told["front"] = {**told["front"], "movements": front_matter.movements(ET.ElementTree(only))}
        return {**told, "measures": own["first"] + own["bars"], **{key: own[key] for key in ("origins", "numbers", "scan_pages")}}

    def along(self, name: str, shelf, state: dict, ops: list[dict], how: viewer.Print, where: dict, *more):
        """`line`, `settle` and `plain` of the paper on the screen (`where["paper"]`)."""
        found = self.whole.several(state)
        k = where["paper"] if where.get("paper") in range(len(found)) else self.pressed(found, ops)
        desk, mine = self.desk(k), self.mine(ops, found[k])
        if "was" in where:
            where = {**where, "was": len(self.mine(ops[:where["was"]], found[k]))}
        got = getattr(desk, name)(PaperShelf(self, shelf, state, k), mine, how, where, *more)
        for one in (got, (got or {}).get("page")):
            if isinstance(one, dict) and "told" in one:
                now = self.whole.replay(shelf, ops)
                one["told"] = self.told(shelf, now, range(where["from"], where["through"]), k)
        return got

    def ready(self, state: dict, version_id: str, ops: list[dict]) -> None:
        for k, desk in self.desks.items():
            desk.ready(f"{version_id}/{k}", self.mine(ops, state["papers"][k]))

    def renamed(self, state: dict, was: str, ops: list[dict], version_id: str, own: bool) -> None:
        """Saved as a new version: each paper worked on lies under it too,
        with its pages where they were, and so are the others'."""
        ways = [how for old, how in self.sliced if old == was]
        for k, paper in enumerate(state["papers"]):
            if not self.worked_on(ops, paper):
                continue
            desk, its, _mine, one = self.made(_Named(was, self), state, ops, k)
            for how in ways:
                desk.laid_out(its, one, how)
            desk.renamed(one, f"{version_id}/{k}", own)
        for how in ways:                # (which page of the new version is a paper's first is not known)
            self.sliced[version_id, how] = [{**one, "from": None} for one in self.sliced[was, how]]


class _Named:
    """A version already sliced, by its name."""

    def __init__(self, name: str, over: PaperDesk) -> None:
        self.id, self.over = name, over

    def title(self) -> str:
        return ""
