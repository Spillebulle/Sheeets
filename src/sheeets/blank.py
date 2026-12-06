"""An empty piece to write in, and instruments put into a score or taken out.

An instrument is said as plain data: its `name`, the clef of each of its
staves (`clefs`: "treble", "bass", "alto", "tenor", "percussion", "treble8"),
how many lines a staff has (`lines`) and how it transposes (`transpose`:
steps of the staff and half tones from what is written to what sounds).
"""

from __future__ import annotations

import re
from fractions import Fraction
from xml.etree import ElementTree as ET

from . import edits, front_matter, staff_text, texts
from .edits import Done, Refused

CLEFS = {"treble": ("G", 2, 0), "bass": ("F", 4, 0), "alto": ("C", 3, 0), "tenor": ("C", 4, 0),
         "percussion": ("percussion", None, 0), "treble8": ("G", 2, -1), "treble8up": ("G", 2, 1),
         "bass8": ("F", 4, -1)}
MOST = 40


def _instrument(spec) -> dict:
    """An instrument as it was said, checked.  Refused where it is none."""
    if not isinstance(spec, dict):
        raise Refused("There is no such instrument.")
    name = " ".join(str(spec.get("name") or "").split())
    clefs = spec.get("clefs") or ["treble"]
    lines = spec.get("lines", 5)
    move = spec.get("transpose") or None
    if not name or len(name) > 200:
        raise Refused("An instrument needs a name.")
    if not isinstance(clefs, list) or not 1 <= len(clefs) <= 4 or any(c not in CLEFS for c in clefs):
        raise Refused("An instrument has from one to four staves, each with a clef.")
    if not isinstance(lines, int) or not 1 <= lines <= 6:
        raise Refused("A staff has from one to six lines.")
    if move is not None and not (isinstance(move, list) and len(move) == 2
                                 and all(isinstance(x, int) and abs(x) <= 36 for x in move)):
        raise Refused("An instrument transposes by steps and half tones.")
    return {"name": name, "short": " ".join(str(spec.get("short") or "").split())[:40], "clefs": clefs,
            "lines": lines, "transpose": move}


def _listed(part_id: str, one: dict) -> ET.Element:
    out = ET.Element("score-part", id=part_id)
    ET.SubElement(out, "part-name").text = one["name"]
    if one["short"]:
        ET.SubElement(out, "part-abbreviation").text = one["short"]
    return out


def _opening(one: dict, divisions: int, key: int | None, time: tuple[int, int] | None) -> ET.Element:
    out = ET.Element("attributes")
    ET.SubElement(out, "divisions").text = str(divisions)
    drums = all(c == "percussion" for c in one["clefs"])
    if key is not None and not drums:
        ET.SubElement(ET.SubElement(out, "key"), "fifths").text = str(key)
    if time:
        node = ET.SubElement(out, "time")
        ET.SubElement(node, "beats").text = str(time[0])
        ET.SubElement(node, "beat-type").text = str(time[1])
    many = len(one["clefs"]) > 1
    if many:
        ET.SubElement(out, "staves").text = str(len(one["clefs"]))
    for n, name in enumerate(one["clefs"], start=1):
        sign, line, shift = CLEFS[name]
        clef = ET.SubElement(out, "clef", {"number": str(n)} if many else {})
        ET.SubElement(clef, "sign").text = sign
        if line:
            ET.SubElement(clef, "line").text = str(line)
        if shift:
            ET.SubElement(clef, "clef-octave-change").text = str(shift)
    if one["lines"] != 5:
        for n in range(1, len(one["clefs"]) + 1):
            details = ET.SubElement(out, "staff-details", {"number": str(n)} if many else {})
            ET.SubElement(details, "staff-lines").text = str(one["lines"])
    if one["transpose"]:
        node = ET.SubElement(out, "transpose")
        ET.SubElement(node, "diatonic").text = str(one["transpose"][0])
        ET.SubElement(node, "chromatic").text = str(one["transpose"][1])
    return out


def piece(spec: dict) -> ET.ElementTree:
    """A piece with its instruments and empty bars, and nothing else.

    `spec`: {"title", "subtitle", "composer", "instruments", "time": [4, 4],
    "key": 0, "bars": 32, "tempo": "Allegro 1/4 = 120", "pickup": "1"}."""
    held = spec.get("instruments")
    if not isinstance(held, list) or not 1 <= len(held) <= MOST:
        raise Refused(f"A piece has from 1 to {MOST} instruments.")
    instruments = [_instrument(one) for one in held]
    time, key, bars = spec.get("time") or [4, 4], spec.get("key") or 0, spec.get("bars") or 32
    if not (isinstance(time, (list, tuple)) and len(time) == 2 and isinstance(time[0], int)
            and 1 <= time[0] <= 32 and time[1] in (1, 2, 4, 8, 16, 32)):
        raise Refused("A time signature is a number of beats over 1, 2, 4, 8, 16 or 32.")
    if not isinstance(key, int) or not -7 <= key <= 7:
        raise Refused("A key signature has from seven flats to seven sharps.")
    if not isinstance(bars, int) or not 1 <= bars <= 2000:
        raise Refused("A piece has from 1 to 2000 bars to begin with.")
    root = ET.Element("score-partwise", version="4.0")
    listed = ET.SubElement(root, "part-list")
    divisions = 4
    while (Fraction(time[0] * 4, time[1]) * divisions).denominator != 1:
        divisions *= 2
    for n, one in enumerate(instruments, start=1):
        listed.append(_listed(f"P{n}", one))
        part = ET.SubElement(root, "part", id=f"P{n}")
        frame = edits.Frame(divisions=divisions, time=tuple(time), staves=len(one["clefs"]))
        for number in range(1, bars + 1):
            measure = edits._empty_bar(frame)
            measure.set("number", str(number))
            if number == 1:
                measure.insert(0, _opening(one, divisions, key, tuple(time)))
            part.append(measure)
        ending = ET.SubElement(part[-1], "barline", location="right")
        ET.SubElement(ending, "bar-style").text = "light-heavy"
    tree = ET.ElementTree(root)
    for role in ("title", "subtitle", "composer", "arranger"):
        text = " ".join(str(spec.get(role) or "").split())[:300]
        if text:
            front_matter.set_field(tree, role, text)
    if len(instruments) == 1:
        front_matter.set_field(tree, "part", instruments[0]["name"])
        for node in listed[0].findall("part-abbreviation"):     # it would stand before every line
            listed[0].remove(node)
    tempo = " ".join(str(spec.get("tempo") or "").split())
    if tempo:
        texts.put(root.find("part")[0], texts.made(tempo[:texts.LONGEST], "tempo", "above"))
        staff_text.renumber(tree)
    if spec.get("pickup"):
        edits.apply(tree, {"op": "pickup", "measure": 0, "length": str(spec["pickup"])})
        edits.finish(tree)
    return tree


# -------------------------------------------------------- instruments of a score


def _op_part(tree, op) -> Done:
    """An instrument put into the score (`add`, with `after` the part it goes
    under), taken out (`remove`), moved (`to`, its place from the top) or
    called something else (`name`)."""
    root = tree.getroot()
    parts, listed = edits._parts(tree), root.find("part-list")
    if "add" in op:
        one = _instrument(op["add"])
        if len(parts) >= MOST:
            raise Refused(f"A piece has at most {MOST} instruments.")
        used = {p.get("id") for p in parts} | {s.get("id") for s in listed.iter("score-part")}
        name = next(f"P{n}" for n in range(1, 10_000) if f"P{n}" not in used)
        after = edits._part(tree, op["after"]) if op.get("after") else parts[-1] if parts else None
        lead = parts[0]
        fresh = ET.Element("part", id=name)
        made = edits.frames(lead)
        drums = all(c == "percussion" for c in one["clefs"])
        divisions = 4
        for frame in made:
            while frame.expected is not None and (frame.expected * divisions).denominator != 1:
                divisions *= 2
        before: tuple | None = None
        for measure, frame in zip(lead.findall("measure"), made):
            state = edits.bar_state(measure, frame)
            own = edits.Frame(divisions=divisions, time=frame.time, staves=len(one["clefs"]))
            bar = edits._empty_bar(own)
            for attr in ("number", "implicit"):
                if measure.get(attr) is not None:
                    bar.set(attr, measure.get(attr))
            if measure.get(edits.WAS) is not None:
                bar.set(edits.WAS, measure.get(edits.WAS))
            if measure.get("implicit") == "yes":
                for node in bar.iter("duration"):
                    node.text = str(int(state["length"] * divisions))
            key = frame.keys.get(1, 0)
            if before is None:
                bar.insert(0, _opening(one, divisions, key, frame.time))
            else:
                attributes = ET.Element("attributes")
                if key != before[0] and not drums:
                    ET.SubElement(ET.SubElement(attributes, "key"), "fifths").text = str(key)
                if frame.time != before[1] and frame.time:
                    node = ET.SubElement(attributes, "time")
                    ET.SubElement(node, "beats").text = str(frame.time[0])
                    ET.SubElement(node, "beat-type").text = str(frame.time[1])
                if len(attributes):
                    bar.insert(0, attributes)
            before = (key, frame.time)
            for line in measure.findall("barline"):
                copied = ET.fromstring(ET.tostring(line))
                bar.insert(0 if line.get("location") == "left" else len(bar), copied)
            fresh.append(bar)
        root.insert(list(root).index(after) + 1, fresh)
        beside = next((k for k, s in enumerate(listed) if s.get("id") == after.get("id")), len(listed) - 1)
        listed.insert(beside + 1, _listed(name, one))
        return Done(f"{one['name']} put into the score", [], [(name, 0, 0)])
    part = edits._part(tree, op.get("part"))
    score_part = next((s for s in listed.iter("score-part") if s.get("id") == part.get("id")), None)
    called = (score_part.findtext("part-name") or "").strip() if score_part is not None else ""
    if op.get("remove"):
        if len(parts) < 2:
            raise Refused("This is the only instrument; a piece has to keep one.")
        root.remove(part)
        for parent in listed.iter():
            if score_part is not None and any(c is score_part for c in parent):
                parent.remove(score_part)
                break
        return Done(f"{called or 'an instrument'} taken out of the score", [], [])
    if "to" in op:
        to = op["to"]
        if not isinstance(to, int) or not 0 <= to < len(parts) or parts[to] is part:
            raise Refused("An instrument is moved to another place in the score.")
        if any(s.tag != "score-part" for s in listed):      # brackets between them go with their places
            for group in listed.findall("part-group"):
                listed.remove(group)
        at = list(root).index(parts[0])
        order = [p for p in parts if p is not part]
        order.insert(to, part)
        names = {s.get("id"): s for s in listed.findall("score-part")}
        for p in parts:
            root.remove(p)
        for k, p in enumerate(order):
            root.insert(at + k, p)
            if p.get("id") in names:
                listed.remove(names[p.get("id")])
                listed.append(names[p.get("id")])
        return Done(f"{called or 'an instrument'} moved in the score", [], [(part.get("id"), 0, 0)])
    name = " ".join(str(op.get("name") or "").split())
    if not name or len(name) > 200:
        raise Refused("An instrument needs a name.")
    if name == called and "short" not in op:
        raise Refused("The instrument is called that already.")
    if score_part is None:
        raise Refused("The reading has no such part.")
    if len(parts) == 1:
        front_matter.set_field(tree, "part", name)
    score_part.find("part-name").text = name
    if "short" in op:
        for node in score_part.findall("part-abbreviation"):
            score_part.remove(node)
        short = re.sub(r"\s+", " ", str(op["short"] or "")).strip()[:40]
        if short:
            node = ET.Element("part-abbreviation")
            node.text = short
            score_part.insert(list(score_part).index(score_part.find("part-name")) + 1, node)
    return Done(f"{called or 'an instrument'} called {name}", [], [])


edits._APPLY["part"] = _op_part
