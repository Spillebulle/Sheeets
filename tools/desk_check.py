"""The editor on a device held against the editor on the server.

    python tools/desk_bundle.py && python tools/desk_check.py score.musicxml [...]

Makes the same edits on a score in both (`app/tools/desk.mjs` runs the device's
in node), says where an answer differs and how long each took: the page drawn
(`preview`) and the bars told before it (`quick`).  Verovio makes
up the ids of what has none, so those are left out of a page compared."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from sheeets import edits, sounding                 # noqa: E402
from sheeets.server import desk, viewer             # noqa: E402

TITLE = "A piece"


def asks_of(tree: ET.ElementTree, index: dict) -> list[dict]:
    """A page turned, and then an edit of each usual kind, one after another."""
    part = tree.getroot().find("part")
    measures = part.findall("measure")
    found = [(m, n) for m, measure in enumerate(measures)
             for n, note in enumerate(measure.findall("note"))
             if note.find("rest") is None and note.find("chord") is None and note.find("grace") is None]
    out = [{"ops": [], "page": 1}, {"ops": [], "page": max(b[0] for b in index["boxes"])}]
    if not found:
        return out
    where = {"part": part.get("id")}
    first = found[len(found) // 2:]
    ops: list[dict] = []
    for k, op in enumerate([
            {"op": "move", "steps": 1}, {"op": "move", "steps": -2}, {"op": "tremolo", "strokes": 3},
            {"op": "fermata", "on": True}, {"op": "move", "steps": 3}]):
        m, n = first[min(3 * k, len(first) - 1)]
        ops = [*ops, {**op, **where, "measure": m, "notes": [n]}]
        out.append({"ops": ops})
    out.append({"ops": ops[:-1], "focus": {"part": 0, "measure": first[0][0]}})
    # A take played on a keyboard (`record`): two bars from the first note's,
    # a chord, a tie over the barline, a triplet, a second voice and a bar
    # it was unsure of.
    m = first[0][0]
    clef = edits.frames(part)[m].clefs.get(1) or ("G", 2, 0)
    head = "x" if clef[0] == "percussion" else None
    pitch = lambda step, octave, alter=0: [step, octave, alter, head]           # noqa: E731
    take = {"op": "record", **where, "measure": m, "staff": 1, "onset": "0", "length": "6", "layers": [1, 2],
            "notes": [["0", "1/3", 1, [pitch("C", 5)]], ["1/3", "1/3", 1, [pitch("D", 5)]],
                      ["2/3", "1/3", 1, [pitch("E", 5)]], ["1", "3/2", 1, [pitch("G", 4), pitch("B", 4, -1)]],
                      ["5/2", "3", 1, [pitch("F", 5, 1)]], ["0", "4", 2, [pitch("C", 4)]]],
            "tuplets": [["0", "1"]],
            "unsure": [{"bar": 0, "why": "played between two places", "said": "the other place",
                        "other": {"staff": 1, "onset": "0", "length": "1", "notes": [["0", "1", 1, [pitch("C", 5)]]]}}]}
    out.append({"ops": [*ops, take]})
    return out


def plain(svg: str) -> str:
    svg = re.sub(r"<desc>.*?</desc>", "", svg)
    svg = re.sub(r"#[a-z0-9]+ (?=g[.]|ellipse|path|polygon|polyline|rect|svg)", "", svg)
    # a tie over a line end names its other half, the end of a section what it ends
    svg = re.sub(r'\bid-[a-z0-9]+(?= spanning)|(?<=MilestoneEnd )[a-z0-9]+', "", svg)
    return re.sub(r'\b(id|xlink:href|href)="#?(?!m-|n-)[^"]*"', "", svg)


def check(path: Path) -> bool:
    music = path.read_text(encoding="utf-8")
    how = viewer.Print.of("page")
    tree = ET.ElementTree(ET.fromstring(music))
    index = viewer.index_of(how.pages(ET.ElementTree(ET.fromstring(music)), TITLE), tree)

    class Shelf:
        id = "v"
        source = staticmethod(lambda: ET.ElementTree(ET.fromstring(music)))
        spans, title = staticmethod(lambda: []), staticmethod(lambda: TITLE)
        index, page = staticmethod(lambda how: index), staticmethod(lambda how, page: None)
    Shelf.index = staticmethod(lambda _how: index)
    work, asks, here, took, quick = desk.Desk(), asks_of(tree, index), [], [], []
    for ask in asks:
        try:
            quick.append(work.quick(Shelf, ask["ops"]) if ask["ops"] else None)
        except desk.Stopped as stopped:
            quick.append({"refused": str(stopped), "op": stopped.op})
        began = time.perf_counter()
        try:
            here.append(work.preview(Shelf, ask["ops"], ask.get("page"), ask.get("focus")))
        except desk.Stopped as stopped:
            here.append({"refused": str(stopped), "op": stopped.op})
        took.append(1000 * (time.perf_counter() - began))
        state = work.kept("v", ask["ops"])
        if state:
            desk.copy_ahead(state)
    try:
        sound = sounding.sound(work.replay(Shelf, asks[-1]["ops"])["tree"])
    except desk.Stopped:
        sound = None
    with tempfile.TemporaryDirectory() as folder:
        given, got = Path(folder) / "case.json", Path(folder) / "answers.json"
        given.write_text(json.dumps({"music": music, "title": TITLE, "spans": [], "index": index,
                                     "asks": asks}), encoding="utf-8")
        subprocess.run(["node", "tools/desk.mjs", str(given), str(got)], cwd=ROOT / "app", check=True)
        there = json.loads(got.read_text(encoding="utf-8"))
    same = True
    for k, (mine, its) in enumerate(zip(json.loads(json.dumps(here)), there["answers"])):
        wrong = [key for key in {*mine, *its}
                 if (plain(mine.get(key, "")) != plain(its.get(key, "")) if key == "svg"
                     else mine.get(key) != its.get(key))]
        same = same and not wrong
        if "svg" in wrong:
            a, b = plain(mine["svg"]), plain(its["svg"])
            at = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
            print(f"    here  ...{a[max(0, at - 60):at + 60]!r}\n    there ...{b[max(0, at - 60):at + 60]!r}")
        if json.loads(json.dumps(quick[k])) != there["quick"][k]:
            same = False
            wrong.append("quick")
        print(f"  {k}: here {took[k]:5.0f} ms, device {there['took'][k]:5.0f} ms"
              + (f", quick {there['quickTook'][k]:4.0f} ms" if quick[k] is not None else "")
              + (f"  DIFFERS: {', '.join(sorted(wrong))}" if wrong else "")
              + (f"  ({mine['refused']})" if "refused" in mine else ""))
    if json.loads(json.dumps(sound)) != there["sound"]:
        same = False
        print("  the sound DIFFERS")
    print(f"{path.name}: started in {there['started']:.0f} ms, sound {there['sounded']:.0f} ms, "
          + ("the same" if same else "NOT the same"))
    return same


if __name__ == "__main__":
    sys.exit(0 if all([check(Path(p)) for p in sys.argv[1:]]) else 1)
