"""The cases `app/src/lib/piece/foresee.test.ts` and `instant.test.ts` hold the app's own work to:
random presses on made-up bars, what `sheeets.edits` makes of each, and for some the bar as the
engraver draws it before and after.  Run again when `edits` or the engraver changes what they make:

    PYTHONPATH="src;tests" python app/tools/foresee_fixture.py app/src/lib/piece/foresee.fixture.json
"""
from __future__ import annotations

import copy
import json
import random
import re
import sys
from xml.etree import ElementTree as ET

import test_desk_line
from test_desk_quick import written

from sheeets import blank, edits
from sheeets.server import viewer

SVG = "{http://www.w3.org/2000/svg}"
STEPS, KINDS = "CDEFGAB", ["eighth", "quarter", "16th", "half", "whole"]
WHAT = ["move", "pitch", "note", "rest", "duration", "head", "accidental", "delete", "insert", "chord", "write", "length", "tie"]
DRAWN, ONLY = 3, 7                      # cases of each kind with the drawing, and with the bars alone


def press(rng, bar, what):
    events = bar["events"]
    event = rng.choice(events)
    i, at = event["i"], {"part": bar["part"], "measure": bar["measure"]}
    pitch = {"step": rng.choice(STEPS), "octave": rng.choice([4, 5])}
    value = {"type": rng.choice(KINDS), "dots": rng.choice([0, 0, 1])}
    return {**at, **{
        "move": {"op": "move", "notes": [i], "steps": rng.choice([-7, -2, -1, 1, 2, 7])},
        "pitch": {"op": "pitch", "notes": [i], **pitch}, "note": {"op": "note", "notes": [i], **pitch},
        "rest": {"op": "rest", "notes": [i]}, "delete": {"op": "delete", "notes": [i]},
        "duration": {"op": "duration", "notes": [i], **value},
        "tie": {"op": "tie", "notes": [i], "on": not event["tie_start"]},
        "head": {"op": "head", "notes": [i], "head": rng.choice(["x", "triangle", "normal"])},
        "accidental": {"op": "accidental", "notes": [i], "alter": rng.choice([-2, -1, 0, 1, 2])},
        "insert": {"op": "insert", "after": rng.randint(-1, len(events) - 1), **value, **pitch},
        "chord": {"op": "insert", "after": i, "chord": True, **pitch},
        "write": {"op": "write", "staff": event["staff"], "layer": rng.choice([1, 1, 1, 2]),
                  "onset": rng.choice(["0", "1/2", "1", "3/2", "2", "3"]), **value, **pitch},
        "length": {"op": "length", "note": i, **value}}[what]}


def drawn(tree):
    """Every bar of a piece as drawn: {number: (system, group, what of ties from the line before hangs from its line)}."""
    out = {}
    for page in viewer.Print.of(profile="page").pages(edits.finish(copy.deepcopy(tree)), "T"):
        for system in ET.fromstring(page).iter(f"{SVG}g"):
            for g in system if system.get("class") == "system" else ():
                if (g.get("id") or "").startswith("m-0-"):
                    halves = [t for t in system if "tie" in (t.get("class") or "").split()]
                    out[int(g.get("id")[4:])] = (system.get("id"), g, "".join(text(t) for t in halves))
    return out


def text(group):
    plain = re.sub(r">\s+<", "><", ET.tostring(group, encoding="unicode"))
    return re.sub(r' (?:xmlns(?::\w+)?|stroke-width|data-n)="[^"]*"| id="(?![mn]-)[^"]*"', "", re.sub(r'(#E\w{3})-\w+', r"\1-x", plain)).strip()


def pieces():
    yield written()
    yield test_desk_line.a_piece(test_desk_line.ONE, 34)
    for fifths, beats, kind in ((2, 4, 4), (-3, 6, 8)):
        tree = edits.begin(blank.piece({"title": "e", "bars": 8, "instruments": [{"name": "Vibraphone", "clefs": ["treble"]}]}))
        edits.apply(tree, {"op": "time", "part": "P1", "measure": 0, "beats": beats, "beat_type": kind})
        edits.apply(tree, {"op": "key", "part": "P1", "measure": 0, "fifths": fifths})
        yield edits.finish(tree)
    # Triplets, some still to be filled, beside plain notes.
    tree = edits.begin(blank.piece({"title": "e", "bars": 8, "instruments": [{"name": "Vibraphone", "clefs": ["treble"]}]}))
    for m in range(8):
        at = {"part": "P1", "measure": m}
        for k, on in enumerate("0123"):
            edits.apply(tree, {"op": "write", **at, "staff": 1, "layer": 1, "onset": on, "type": "quarter", "dots": 0, "step": STEPS[(m * 3 + k * 2) % 7], "octave": 4 + (k + m) % 2})
        for one in (2, 0)[: 1 + m % 2]:
            edits.apply(tree, {"op": "divide", **at, "note": one, "actual": 3})
        for note in (3 + 2 * (m % 2), 4 + 2 * (m % 2))[: m % 3]:
            edits.apply(tree, {"op": "note", **at, "notes": [note], "step": "G", "octave": 4})
    yield edits.finish(tree)


def ties_over(each=3):
    """A tie from a bar's last note to the next bar's first, put on and taken off again: both bars, and
    both as drawn, on one line and from the end of one to the beginning of the next."""
    rng, out = random.Random(7), []
    for tree in pieces():
        tree = edits.begin(tree)
        for want in (True, False):
            found = 0
            for _ in range(60):
                if found == each:
                    break
                now, model = copy.deepcopy(tree), edits.model(tree)
                bar = rng.choice([b for b in model if b["events"]][:24])
                mate = next((b for b in model if b["part"] == bar["part"] and b["measure"] == bar["measure"] + 1), None)
                last = next((e for e in reversed(bar["events"]) if not e["rest"] and not e["grace"]), None)
                if not mate or not last or last["unpitched"] or last["tie_start"]:
                    continue
                first = next((e for e in mate["events"] if e["voice"] == last["voice"] and not e["grace"]), None)
                step, octave = STEPS[last["position"] % 7], last["position"] // 7
                try:
                    if first is None:
                        continue
                    edits.apply(now, {"op": "note" if first["rest"] else "pitch", "part": bar["part"], "measure": mate["measure"], "notes": [first["i"]], "step": step, "octave": octave})
                    if last["alter"] is not None:
                        edits.apply(now, {"op": "accidental", "part": bar["part"], "measure": mate["measure"], "notes": [first["i"]], "alter": last["alter"]})
                    op = {"op": "tie", "part": bar["part"], "measure": bar["measure"], "notes": [last["i"]], "on": True}
                    done = copy.deepcopy(now)
                    said = edits.apply(done, op)
                except edits.Refused:
                    continue
                was, then = drawn(now), drawn(done)
                m, on = bar["measure"], was[bar["measure"]][0] == was.get(bar["measure"] + 1, (None,))[0]
                if on != want:
                    continue
                found += 1
                for a, b, da, db, put in ((now, done, was, then, True), (done, now, then, was, False)):
                    before, after = ({b["id"]: b for b in edits.model(t)} for t in (a, b))
                    out.append({"bar": before[bar["id"]], "op": {**op, "on": put}, "after": after[bar["id"]], "next": after[mate["id"]], "select": [f'n-{bar["id"][2:]}-{last["i"]}'],
                                "voices": {}, "beside": [next((b for b in before.values() if b["part"] == bar["part"] and b["measure"] == m - 1), None), before[mate["id"]]],
                                "row": sum(b["staves"] for b in before.values() if b["measure"] == m and b["p"] < bar["p"]),
                                "others": [b for b in before.values() if b["measure"] == m and b["p"] != bar["p"]],
                                "line": [(m - 1) in da and da[m - 1][0] == da[m][0], on],
                                "was": text(da[m][1]), "now": text(db[m][1]), "wasNext": text(da[m + 1][1]) if m + 1 in da else None, "nowNext": text(db[m + 1][1]) if m + 1 in db else None,
                                "wasHalf": "" if on or m + 1 not in da else da[m + 1][2], "nowHalf": "" if on or m + 1 not in db else db[m + 1][2]})
    return out


def over_graces():
    """Written over a note with a grace note before it, and beside one."""
    tree = test_desk_line.a_piece(test_desk_line.ONE, 34)
    for k, m in enumerate(tree.getroot().iter("measure")):
        notes = [n for n in m.findall("note") if n.find("rest") is None]
        if k in (4, 10, 16) and notes:
            at = list(m).index(notes[k % len(notes)])
            m.insert(at, ET.fromstring('<note><grace slash="yes"/><pitch><step>B</step><octave>4</octave></pitch><voice>1</voice><type>eighth</type></note>'))
    tree, out = edits.begin(tree), []
    was = drawn(tree)
    for bar in (b for b in edits.model(tree) if any(e["grace"] for e in b["events"])):
        graced = next(e for e in bar["events"] if e["grace"])["onset"]
        for on in ("0", graced):
            new, m = copy.deepcopy(tree), bar["measure"]
            op = {"op": "write", "part": bar["part"], "measure": m, "staff": 1, "layer": 1, "onset": on, "type": "quarter", "dots": 0, "step": "C", "octave": 5}
            done = edits.apply(new, op)
            model, after = edits.model(tree), {b["id"]: b for b in edits.model(new)}
            out.append({"bar": bar, "op": op, "after": after[bar["id"]], "select": [edits.note_id(0, a, n) for _, a, n in done.select], "voices": {"1 1": "1"},
                        "beside": [next((b for b in model if b["measure"] == m + by), None) for by in (-1, 1)], "row": 0, "others": [],
                        "line": [(m + by) in was and was[m + by][0] == was[m][0] for by in (-1, 1)], "was": text(was[m][1]), "now": text(drawn(new)[m][1])})
    return out


def ringed():
    """A ring put round a head and taken off, and ringed notes moved, made
    longer, given a dot, a sign and a second head: stems both ways.  And a
    quarter with a hollow diamond (`filled="no"`) moved."""
    rng, out = random.Random(11), []
    for tree in (edits.begin(t) for k, t in enumerate(pieces()) if k in (0, 1, 4)):     # (the others have no notes)
        for turn in range(9):
            bar = rng.choice([b for b in edits.model(tree) if any(not e["rest"] and not e["grace"] for e in b["events"])][:9])
            i, m = rng.choice([e for e in bar["events"] if not e["rest"] and not e["grace"]])["i"], bar["measure"]
            at, old = {"part": bar["part"], "measure": m}, copy.deepcopy(tree)
            ring = {"op": "head", **at, "notes": [i], "head": "circled"}
            op = [ring, {**ring, "head": "normal"}, {"op": "move", **at, "notes": [i], "steps": rng.choice([-2, 2])},
                  {"op": "duration", **at, "notes": [i], "type": "eighth", "dots": 1}, {"op": "duration", **at, "notes": [i], "type": "half", "dots": 0},
                  {"op": "accidental", **at, "notes": [i], "alter": 1}, {"op": "insert", **at, "after": i, "chord": True, "step": rng.choice(STEPS), "octave": 5}, ring, {"op": "move", **at, "notes": [i], "steps": 1}][turn]
            try:
                if turn and op is not ring:
                    edits.apply(old, ring if turn < 8 else {**ring, "head": "diamond"})
                if turn == 8:
                    note = old.getroot().findall("part")[bar["p"]].findall("measure")[m].findall("note")[i]
                    note.find("notehead").set("filled", "no")
                new = copy.deepcopy(old)
                done = edits.apply(new, op)
            except edits.Refused:
                continue
            before, after = ({b["id"]: b for b in edits.model(t)} for t in (old, new))
            was = drawn(old)
            out.append({"bar": before[bar["id"]], "op": op, "after": after[bar["id"]], "select": [edits.note_id(bar["p"], a, n) for _, a, n in done.select], "voices": {},
                        "beside": [next((b for b in before.values() if b["part"] == bar["part"] and b["measure"] == m + by), None) for by in (-1, 1)],
                        "row": sum(b["staves"] for b in before.values() if b["measure"] == m and b["p"] < bar["p"]),
                        "others": [b for b in before.values() if b["measure"] == m and b["p"] != bar["p"]],
                        "line": [(m + by) in was and was[m + by][0] == was[m][0] for by in (-1, 1)], "was": text(was[m][1]), "now": text(drawn(new)[m][1])})
    return out


def main(to):
    ET.register_namespace("", SVG[1:-1])
    ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
    rng, cases, had, no = random.Random(5), [], {}, []
    trees = [edits.begin(t) for t in pieces()]
    for turn in range(900):
        k, what = turn % len(trees), WHAT[turn // len(trees) % len(WHAT)]
        model = edits.model(trees[k])
        bar = rng.choice([b for b in model if b["events"]][:9])
        # (two alike beside each other are rare: a tie has somewhere to go)
        alike = [b for b in model if any(e["spelled"] == n["spelled"] != "rest" and e["voice"] == n["voice"] for e, n in zip(b["events"], b["events"][1:]))]
        if what == "tie" and alike:
            bar = rng.choice(alike)
        op, new = press(rng, bar, what), copy.deepcopy(trees[k])
        try:
            done = edits.apply(new, op)
        except edits.Refused as error:
            if what in ("accidental", "tie") and len(no) < 24:
                no.append({"bar": bar, "op": op, "said": str(error)})
            continue
        after = {b["id"]: b for b in edits.model(new)}
        count = had[what] = had.get(what, 0) + 1
        if count <= DRAWN + ONLY:
            case = {"bar": bar, "op": op, "after": after[bar["id"]],
                    "select": [edits.note_id([p.get("id") for p in new.getroot().findall("part")].index(p), m, n) for p, m, n in done.select],
                    "voices": {f'{e["staff"]} {e["layer"]}': e["voice"] for b in model if b["part"] == bar["part"] for e in b["events"]},
                    "beside": [next((b for b in model if b["part"] == bar["part"] and b["measure"] == bar["measure"] + by), None) for by in (-1, 1)]}
            if count <= DRAWN:
                was, now, m = drawn(trees[k]), drawn(new), bar["measure"]
                case |= {"row": sum(b["staves"] for b in model if b["measure"] == m and b["p"] < bar["p"]),
                         "others": [b for b in model if b["measure"] == m and b["p"] != bar["p"]],
                         "line": [(m + by) in was and was[m + by][0] == was[m][0] for by in (-1, 1)],
                         "was": text(was[m][1]), "now": text(now[m][1])}
            cases.append(case)
        if rng.random() < 0.6:
            trees[k] = new
    cases += over_graces() + ringed()
    over = ties_over()
    # Fields every note or bar has alike are written once.
    events = [e for c in (*cases, *over) for b in (c["bar"], c["after"], *c["beside"], *c.get("others", [])) if b for e in b["events"]]
    usual = {f: json.loads(max(values, key=values.count)) for f in events[0] if (values := [json.dumps(e.get(f)) for e in events])}

    def small(value):
        if isinstance(value, dict) and "events" in value:
            return {**{f: small(v) for f, v in value.items() if f != "events"}, "events": [{f: v for f, v in e.items() if v != usual.get(f, 0)} for e in value["events"]]}
        if isinstance(value, dict):
            return {f: small(v) for f, v in value.items()}
        return [small(v) for v in value] if isinstance(value, list) else value
    lines, refused, tied = (",\n".join(json.dumps(small(c), separators=(",", ":")) for c in some) for some in (cases, no, over))
    with open(to, "w", encoding="utf-8", newline="\n") as f:
        f.write(f'{{"usual":{json.dumps(usual, separators=(",", ":"))},\n"cases":[\n{lines}\n],\n"refused":[\n{refused}\n],\n"over":[\n{tied}\n]}}\n')
    print(len(cases), "cases", had, len(no), "refused", len(over), "ties over a barline")


if __name__ == "__main__":
    main(sys.argv[1])
