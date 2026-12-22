"""The editor's session walked at random, as the app runs it (`editsession.svelte.ts`):
presses, undo and redo to pages kept, saves with a pause after them or none,
other pages turned to, pages drawn by this device and by a server that has
drawn other things before.  Every page told by its line (`Desk.settle`) is held
against the page this device, or the server, would draw now of the same question.

`test_desk_settle.walk` draws each page anew for one version and one list of
edits: it never told a page from one drawn before a save, nor from one an undo
went back to (2026-12-22)."""

import collections
import json
import random
from xml.etree import ElementTree as ET

from sheeets import edits
from sheeets.server import desk
from test_desk_line import alike, as_drawn, bars_of
from walked import apart, by_line, differs


class Lies:
    """A version as it lies on a device (`boot.Shelf`)."""

    def __init__(self, version, music, title, laid, how) -> None:
        self.id, self.music, self._title, self.laid, self.how = version, music, title, laid, how
        self.indexes = {how: laid}

    def source(self):
        if not isinstance(self.music, str):
            self.music = ET.tostring(edits.finish(desk.copied(self.music)).getroot(), encoding="unicode")
        return ET.ElementTree(ET.fromstring(self.music))

    def spans(self):
        return []

    def title(self):
        return self._title

    def index(self, _how):
        return self.laid

    def page(self, _how, _page):
        return None


class Works:
    """One desk with the versions that lie on it: a device's worker, or a server (`own` False: it copies on a save)."""

    def __init__(self, shelf, own: bool = True, keep: int = 12) -> None:
        self.desk, self.own, self.how, self.view = desk.Desk(keep=keep), own, shelf.how, shelf.view
        self.lies = {shelf.id: Lies(shelf.id, shelf.music, shelf.title(), shelf.laid, shelf.how)}

    def saved(self, version: str, ops: list, to: str) -> None:
        """`boot.saved`."""
        before = self.lies[version]
        state = self.desk.replay(before, ops)
        if not state.get("fresh"):
            self.desk.laid_out(before, state, self.how)
        fresh = self.desk.renamed(state, to, own=self.own)
        self.lies[to] = Lies(to, fresh["tree"] if self.own else ET.tostring(edits.finish(desk.copied(fresh["tree"])).getroot(), encoding="unicode"),
                             before.title(), before.laid, self.how)

    def would_draw(self, version: str, ops: list, measure: int) -> dict:
        """`draws`, and nothing of it kept: what a desk draws next goes by what it drew before."""
        held = [(key, state, {how: {**view, "pages": dict(view["pages"]), "short": dict(view.get("short", {}))} for how, view in state["views"].items()}
                 if "views" in state else None) for key, state in self.desk.held.items()]
        try:
            return self.draws(version, ops, measure)
        finally:
            self.desk.held.clear()
            for key, state, views in held:
                self.desk.held[key] = state
                state.pop("views", None)
                if views is not None:
                    state["views"] = views

    def draws(self, version: str, ops: list, measure: int) -> dict:
        return self.desk.preview(self.lies[version], ops, None, {"part": 0, "measure": measure}, self.view)


class Session:
    def __init__(self, shelf, rng: random.Random, framed: bool = True) -> None:
        self.rng, self.framed = rng, framed
        self.edit, self.draw, self.server = Works(shelf), Works(shelf), Works(shelf, own=False, keep=24)
        self.base, self.how = shelf.id, shelf.how
        self.done, self.undone, self.batches, self.kept = [], [], [], {}
        self.exact, self.count, self.why = None, collections.Counter(), collections.Counter()
        self.saves = 0
        self.turn(rng.choice(desk._starts(shelf.laid)))

    # ---- the history
    def flat(self) -> list:
        return [op for step in self.done for op in step]

    def target(self) -> tuple[str, list, int]:
        all_ = self.flat()
        for version, ops in reversed(self.batches[-3:]):
            if len(ops) <= len(all_) and all(a is b for a, b in zip(ops, all_)):
                return version, all_[len(ops):], len(ops)
        return self.base, all_, 0

    def state(self) -> int:
        return id(self.done[-1]) if self.done else 0

    # ---- the pages
    def whole(self, got: dict, how_drawn: str) -> None:
        self.exact = {**got, "ops": self.flat(), "by": how_drawn}
        self.kept[self.state()] = self.exact

    def page_of(self, got: dict, frame=True) -> dict:
        lines = by_line(got["svg"])
        return {"lines": lines, "staves": [apart(got["svg"], bar) for bar, _y, _t in lines], "first": lines[0][0], "through": got["through"],
                "frame": json.loads(json.dumps(got.get("frame"))) if frame else None}

    def drawn(self, first: int) -> None:
        version, ops, _ = self.target()
        if self.rng.random() < 0.4:
            full = self.server.draws(version, ops, first)
            got = self.page_of(full, self.framed)
            self.otherwise(full, "the server")
            self.whole(got, f"server {'with' if self.framed else 'without'} frame")
        else:
            full = self.draw.draws(version, ops, first)
            got = self.page_of(full)
            self.otherwise(full, "this device")
            if got["frame"] and self.rng.random() < 0.4:        # (`measureSoon`)
                got["frame"]["plain"] = self.draw.desk.plain(self.draw.lies[version], ops, self.how, {
                    "from": got["first"], "through": got["through"], "lines": [bar for bar, _y, _t in got["lines"]]})
            self.whole(got, "device")

    def otherwise(self, full: dict, who: str) -> None:
        """A page that came out longer or shorter than it was thought to (`Desk.drawn`): the next is not told from it."""
        if full["frame"]["short"] is None:
            self.count[f"longer or shorter, by {who}"] += 1

    def turn(self, first: int) -> None:
        self.drawn(first)

    def save(self) -> None:
        version, ops, _ = self.target()
        if not ops:
            return
        self.saves += 1
        to = f"saved-{self.saves}"
        for works in (self.edit, self.draw, self.server):
            works.saved(version, ops, to)
        self.batches.append((to, self.flat()))
        if self.rng.random() < 0.5:                             # a pause: `checkSoon(true)`
            got, e = self.page_of(self.draw.draws(to, [], self.exact["first"])), self.exact
            if e["ops"] == self.flat() and got["first"] == e["first"]:
                if same_page(e["lines"], got["lines"]):
                    e["frame"] = got["frame"]
                elif [x[0] for x in e["lines"]] == [x[0] for x in got["lines"]] and got["through"] == e["through"]:
                    self.exact = {**got, "ops": e["ops"], "by": "drawn after a save"}

    def told(self, m: int) -> dict | None:
        """`lineSoon` and `takeSettled`: the page with the press just made, by its line."""
        version, ops, skipped = self.target()
        e, all_ = self.exact, self.flat()
        if len(e["ops"]) < skipped or len(e["ops"]) > len(all_) or any(a is not b for a, b in zip(e["ops"], all_)):
            return None
        shelf, work = self.edit.lies[version], self.edit.desk
        lines = e["lines"]
        at = max(k for k, (bar, _y, _t) in enumerate(lines) if bar <= m)
        where = {"first": lines[at][0], "end": lines[at + 1][0] if at + 1 < len(lines) else e["through"], "from": e["first"], "through": e["through"],
                 "was": len(e["ops"]) - skipped, "frame": e["frame"], "lines": [b for b, _y, _t in lines], "tops": [y for _b, y, _t in lines]}
        line = work.line(shelf, ops, self.how, where)
        if line is None:
            return None
        got = line["page"]
        if got.get("need") == "was":
            got = work.settle(shelf, ops, self.how, where)
        if "tops" not in got or apart(line["svg"], lines[at][0]) != e["staves"][at]:
            return None
        texts = [text for _b, _y, text in lines]
        if any("rotate(" in t or "<g transform" in t for k, t in enumerate(texts) if k == at or got["tops"][k] != lines[k][1]):
            return None
        texts[at] = as_drawn(bars_of(line["svg"]), line["id"])
        return {**e, "lines": [(b, y, t) for (b, _y, _t), y, t in zip(lines, got["tops"], texts)], "frame": json.loads(json.dumps(got["frame"]))}


def same_page(a: list, b: list) -> bool:
    return [x[:2] for x in a] == [x[:2] for x in b] and all(alike(p[2], q[2]) for p, q in zip(a, b))


def walk(shelf, seed: int, count: int, press_of, framed: bool = True, stop: bool = True) -> tuple[collections.Counter, list]:
    """`count` presses.  What was told how often, and the pages told otherwise than drawn."""
    rng = random.Random(seed)
    on, tried, wrong = Session(shelf, rng, framed), 0, []
    while tried < count:
        r = rng.random()
        if r < 0.12:
            on.save()
        elif r < 0.27 and on.done:
            on.undone.append(on.done.pop())
        elif r < 0.33 and on.undone:
            on.done.append(on.undone.pop())
        elif r < 0.36:
            on.turn(rng.choice(desk._starts(shelf.laid)))
            continue
        else:
            version, ops, _ = on.target()
            tree, e = on.edit.desk.replay(on.edit.lies[version], ops)["tree"], on.exact
            press = next((p for p in (press_of(rng, tree) for _ in range(400)) if e["first"] <= p[0]["measure"] < e["through"]), None)
            if press is None:
                on.turn(rng.choice(desk._starts(shelf.laid)))
                continue
            try:
                on.edit.desk.quick(on.edit.lies[version], [*ops, *press])
            except desk.Stopped:
                continue
            tried += 1
            was = on.exact["by"]
            unlike = on.exact["frame"] is not None and on.exact["frame"]["short"] is None
            on.done.append(press)
            on.undone = []
            got = on.told(press[0]["measure"])
            if unlike:
                on.count["pressed on a page that came out longer or shorter"] += 1
            if got is None:
                on.count["drawn"] += 1
                on.drawn(e["first"] if rng.random() < 0.8 else press[0]["measure"])
                continue
            on.count["told"] += 1
            assert not unlike and e["frame"] is not None
            on.count[f"told, from a page by: {was}"] += 1
            if on.target()[2] > 0:
                on.count["told, counted from a version saved"] += 1
            version, ops, _ = on.target()
            its = by_line(on.draw.would_draw(version, ops, e["first"])["svg"])
            here = same_page(got["lines"], its)
            there = here or same_page(got["lines"], by_line(on.server.would_draw(version, ops, e["first"])["svg"]))
            on.count["told as drawn here" if here else "told as the server alone draws it" if there else "told otherwise"] += 1
            if not there:
                a, b = [x[:2] for x in got["lines"]], [x[:2] for x in its]
                off = next((differs(p[2], q[2]) for p, q in zip(got["lines"], its) if not alike(p[2], q[2])), "")
                wrong.append({"n": tried, "press": press, "from": was, "version": version, "edits": len(ops), "stands": None if a == b else (a, b), "differs": off, "frame": e["frame"]})
                if stop:
                    raise AssertionError(wrong[-1])
            on.whole(got, was if was.startswith("told") else f"told < {was}")
            continue
        # an undo, a redo: the page kept for that state, or drawn
        kept = on.kept.get(on.state())
        if r >= 0.12 and kept is not None and kept["ops"] == on.flat():
            on.exact = {**kept, "by": f"kept ({kept['by'].split(' < ')[-1]})"}
        elif r >= 0.12:
            on.drawn(on.exact["first"])
    return on.count, wrong


def at_the_foot(on_exact, press_of):
    """Presses that make a page longer or shorter: half of them in its last bars, notes crowded in or taken out."""
    def press(rng: random.Random, tree) -> list[dict]:
        if rng.random() < 0.5:
            return press_of(rng, tree)
        first, through = on_exact()
        parts = tree.getroot().findall("part")
        part, m = rng.choice(parts), max(first, through - rng.randint(1, 8))
        at, notes = {"part": part.get("id"), "measure": m}, part.findall("measure")[m].findall("note")
        if rng.random() < 0.4:
            return [{**at, "op": "delete", "notes": [0]}] if len(notes) > 1 else [{**at, "op": "clear", "to_measure": m}]
        return [{**at, "op": "insert", "after": rng.randrange(-1, len(notes)), "step": rng.choice("CDEFG"), "octave": rng.choice([2, 4, 6])} for _ in range(rng.randint(1, 5))]
    return press
