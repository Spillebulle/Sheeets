"""Invented pieces of several printed parts on a local server's fresh data folder, marked as the reader marks them: four parts, a pair of staves with a part that
begins at bar 10, two cards, a book of 55 and one ordinary part.  Writes `token` and `ids.json` into the folder.

    PYTHONPATH=src python app/tools/seed_parts.py <new data folder>
    PYTHONPATH=src python -m sheeets.cli serve --data <that folder> --port 8147
"""
import json, pathlib, random, sys
from xml.etree import ElementTree as ET
import fitz
from fastapi.testclient import TestClient
from sheeets import papers
from sheeets.server import auth
from sheeets.server.app import create_app
from sheeets.server.config import Settings
from sheeets.server.store import Store

STEPS = "CDEFGAB"
def bar(r, number, first=False, empty=False, clef="G", new=False):
    m = ET.Element("measure", number=str(number))
    if first:
        a = ET.SubElement(m, "attributes")
        ET.SubElement(a, "divisions").text = "2"
        k = ET.SubElement(a, "key"); ET.SubElement(k, "fifths").text = "0"
        t = ET.SubElement(a, "time"); ET.SubElement(t, "beats").text = "4"; ET.SubElement(t, "beat-type").text = "4"
        c = ET.SubElement(a, "clef"); ET.SubElement(c, "sign").text = clef; ET.SubElement(c, "line").text = "2" if clef == "G" else "4"
    if empty:
        n = ET.SubElement(m, "note"); ET.SubElement(n, "rest", measure="yes"); ET.SubElement(n, "duration").text = "8"; ET.SubElement(n, "voice").text = "1"
        return m
    left = 8
    while left:
        d = r.choice([1, 1, 2, 2, 4]); d = min(d, left)
        if d == 3: d = 2
        n = ET.SubElement(m, "note")
        if r.random() < .12: ET.SubElement(n, "rest")
        else:
            p = ET.SubElement(n, "pitch"); ET.SubElement(p, "step").text = r.choice(STEPS); ET.SubElement(p, "octave").text = r.choice("45" if clef == "G" else "23")
        ET.SubElement(n, "duration").text = str(d); ET.SubElement(n, "voice").text = "1"
        ET.SubElement(n, "type").text = {1: "eighth", 2: "quarter", 4: "half"}[d]
        left -= d
    return m
def parts(lengths, seed=1, tunes=None):
    """lengths: bars of each part. tunes: {part index: [bars of each tune]} numbered from 1 again."""
    r = random.Random(seed); longest = max(lengths)
    root = ET.Element("score-partwise", version="3.1"); pl = ET.SubElement(root, "part-list")
    for p, count in enumerate(lengths, 1):
        sp = ET.SubElement(pl, "score-part", id=f"P{p}"); ET.SubElement(sp, "part-name").text = f"Part {p}"
    for p, count in enumerate(lengths, 1):
        part = ET.SubElement(root, "part", id=f"P{p}")
        numbers = [k + 1 for k in range(longest)]
        if tunes and p - 1 in tunes: numbers = [k + 1 for t in tunes[p - 1] for k in range(t)]
        for k in range(longest):
            part.append(bar(r, numbers[k], first=k == 0, empty=k >= count, clef="G" if p % 2 else "F"))
    return ET.ElementTree(root)
def spans(lengths, per=40):
    """Pages in order of the book: each part its own, `part` said."""
    out, page = [], 1
    for p, count in enumerate(lengths, 1):
        for first in range(0, count, per):
            out.append({"page": page, "first_measure": first, "measures": min(per, count - first), "parts": 1, "readings": 1, "part": f"P{p}"}); page += 1
    return out


data = pathlib.Path(sys.argv[1]); store = Store(Settings(data=data))
account = auth.create_account(store, "walk", "a-long-password-for-a-walk"); token = auth.new_token(store, account, "walk")
(data / "token").write_text(token)
app = create_app(Settings(data=data)); client = TestClient(app, headers={"Authorization": f"Bearer {token}"})
worker = {"Authorization": "Bearer " + auth.new_token(store, account, "w", kind="worker")}
def book(spans, lines=10):
    doc = fitz.open()
    for s in spans:
        p = doc.new_page(width=595, height=842); p.insert_text((40, 40), f"{s.get('part', 'P1')}  original page {s['page']}  bars {s['first_measure'] + 1}-{s['first_measure'] + s['measures']}", fontsize=16)
        for l in range(lines):
            for k in range(5): p.draw_line((40, 80 + l * 74 + k * 6), (555, 80 + l * 74 + k * 6))
            for b in range(5): p.draw_line((40 + b * 128.75, 80 + l * 74), (40 + b * 128.75, 104 + l * 74))
    return doc.tobytes()
def piece(title, tree, spans, doubts):
    made = client.post("/api/pieces", files={"files": ("invented.pdf", book(spans), "application/pdf")}, data={"title": title, "read": "1"}); assert made.status_code < 300, made.text
    job = client.post("/api/worker/claim", headers=worker).json()["job"]["id"]
    report = {"doubts": doubts, "measures": len(tree.getroot().find("part").findall("measure")), "pages": spans, "warnings": []}
    done = client.post(f"/api/worker/jobs/{job}/result", headers=worker, files={"musicxml": ("score.musicxml", ET.tostring(tree.getroot()), "application/xml"), "doubts": ("d.json", json.dumps(report).encode(), "application/json"), "provenance": ("p.json", b'{"engines": "made up"}', "application/json")})
    assert done.status_code == 200, done.text
    return made.json()["piece"]["id"]
def mark(tree, lengths, groups, names, titles=None, leads=None, number=None):
    root = tree.getroot()
    for listed, name in zip(root.iter("score-part"), names): listed.find("part-name").text = name
    for p, (part, n) in enumerate(zip(root.findall("part"), lengths)):
        lead = (leads or {}).get(p, 0)
        for k, m in enumerate(part.findall("measure")):
            if not lead <= k < n:
                m.set("id", f"{papers.FILLED}{part.get('id')}-{k}")
                for note in m.findall("note")[1:]: m.remove(note)
                one = m.find("note")
                for c in list(one): one.remove(c)
                ET.SubElement(one, "rest", measure="yes"); ET.SubElement(one, "duration").text = "8"; ET.SubElement(one, "voice").text = "1"
    holder = ET.Element("identification")
    ET.SubElement(ET.SubElement(holder, "miscellaneous"), "miscellaneous-field", name=papers.IN_FILE).text = json.dumps(
        [{"parts": g, "title": (titles or [""] * len(groups))[k], "number": (number or {}).get(k, 1)} for k, g in enumerate(groups)])
    root.insert(0, holder)
    return tree
def doubts_of(sp, parts):
    return [{"kind": "engines-differ", "part": f"P{p}", "staff": 1, "measure": m, "number": str(m + 1), "page": next((s["page"] for s in sp if s["part"] == f"P{p}" and s["first_measure"] <= m < s["first_measure"] + s["measures"]), 1),
             "detail": "the engines read this bar differently", "suggestions": ["the second program: E"], "resolved": ""} for p in parts for m in (3, 15)]
ids = {}
L = [120, 96, 104, 64]; sp = spans(L)
ids["four"] = piece("Invented overture, percussion", mark(parts(L), L, [["P1"], ["P2"], ["P3"], ["P4"]], ["Timpani", "Percussion 1", "Percussion 2", "Mallets"]), sp, doubts_of(sp, [1, 2, 3, 4]))
L = [80, 80, 60, 50]; sp = spans(L)
ids["pair"] = piece("Invented suite", mark(parts(L, seed=3), L, [["P1", "P2"], ["P3"], ["P4"]], ["Marimba", "Marimba", "Timpani", "Drums"], leads={2: 9}), sp, doubts_of(sp, [1, 3, 4]))
L = [40, 32]; sp = spans(L)
ids["cards"] = piece("Invented march cards", mark(parts(L, seed=4), L, [["P1"], ["P2"]], ["Drums", "Drums"], titles=["Gallop of Nobody", "Second March"]), sp, doubts_of(sp, [1, 2]))
L = [max(20, 90 - (7 * k) % 45) for k in range(55)]; sp = spans(L)
ids["book"] = piece("Invented book", mark(parts(L, seed=5), L, [[f"P{k + 1}"] for k in range(55)], [f"Player {k + 1}" for k in range(55)]), sp, doubts_of(sp, range(1, 56)))
L = [90]; sp = [{k: v for k, v in s.items() if k != "part"} for s in spans(L)]
ids["plain"] = piece("Invented plain part", parts(L, seed=6), sp, [])
(data / "ids.json").write_text(json.dumps(ids)); print(ids)
