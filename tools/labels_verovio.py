"""Labelled pages from a second engraver: MusicXML set by Verovio.

    <sheeets-lab python> tools/labels_verovio.py piece.musicxml out/ [--font Bravura] [--look]
    <sheeets-lab python> tools/labels_verovio.py pieces/ pages/ --suffix -v [--jobs 6]

`tools/labels.py` labels LilyPond's page of a file.  A reader taught on one
engraver's pages learns that engraver.  This is the same thing from another
program and other fonts: Verovio's SVG gives every note, rest, bar and sign an
id, its MEI gives each id a meaning, and the picture is drawn from that very
SVG, so a label cannot be off its ink (LilyPond's PDF and SVG are two layouts
often enough that one page in thirteen had to be set aside).

The labels are in the same form (`tools/labels.py`, Copisteria's
`match.targets`).  A piece with a one-line staff is not labelled here: such a
page is read with lines drawn round it by the project's own code, which this
environment does not hold.

It needs `verovio` and `resvg-py` (`C:/Users/spill/.venvs/sheeets-lab`).
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import labels as L  # noqa: E402

MEI = "{http://www.music-encoding.org/ns/mei}"
XMLID = "{http://www.w3.org/XML/1998/namespace}id"
SVG = "{http://www.w3.org/2000/svg}"
HREF = "{http://www.w3.org/1999/xlink}href"
VALUES = {"long": "long", "breve": "breve", "1": "whole", "2": "half", "4": "quarter", "8": "eighth",
          "16": "16th", "32": "32nd", "64": "64th", "128": "128th"}
QUARTERS = {"long": Fraction(16), "breve": Fraction(8)}


def _quarters(dur: str, dots: int) -> Fraction:
    base = QUARTERS.get(dur) or Fraction(4, int(dur))
    return base * (2 - Fraction(1, 2 ** dots))


def _fifths(sig: str | None) -> int:
    m = re.fullmatch(r"(\d+)([sf])", sig or "")
    return (int(m.group(1)) * (1 if m.group(2) == "s" else -1)) if m else 0


def _clef(node: ET.Element, prefix: str = "") -> str | None:
    shape = node.get(prefix + "shape")
    if not shape:
        return None
    if shape == "perc":
        return "perc"
    line = node.get(prefix + "line") or {"G": "2", "F": "4", "C": "3"}.get(shape, "2")
    dis, place = node.get(prefix + "dis"), node.get(prefix + "dis.place")
    octave = {"8": "8", "15": "15"}.get(dis or "", "")
    return f"{shape}{line}" + (f"_{octave}{'a' if place == 'above' else 'b'}" if octave else "")


def meanings(mei: ET.Element) -> tuple[dict, dict, dict]:
    """What the MEI says each id is.

    notes: id -> the label's `src` and attributes for a note or rest.
    bars: (measure id, staff n) -> {index, clef, key, time, lines} at the bar's start.
    quiet: ids of whole-bar and multi-bar rests and repeat signs (nothing is
    labelled inside their boxes).
    """
    notes: dict[str, dict] = {}
    bars: dict[tuple[str, str], dict] = {}
    quiet: set[str] = set()
    state: dict[str, dict] = {}
    index = 0

    def define(node: ET.Element) -> None:
        if node.tag == MEI + "scoreDef":
            for st in state.values():
                if node.get("keysig") or node.get("key.sig"):
                    st["key"] = _fifths(node.get("keysig") or node.get("key.sig"))
                if node.get("meter.count"):
                    st["time"] = f"{node.get('meter.count')}/{node.get('meter.unit') or 4}"
            for sub in node.iter(MEI + "keySig"):
                if sub.get("sig") and not any(p.tag == MEI + "staffDef" for p in _parents(node, sub)):
                    for st in state.values():
                        st["key"] = _fifths(sub.get("sig"))
            for sub in node.iter(MEI + "meterSig"):
                if sub.get("count") and not any(p.tag == MEI + "staffDef" for p in _parents(node, sub)):
                    for st in state.values():
                        st["time"] = f"{sub.get('count')}/{sub.get('unit') or 4}"
        for sd in ([node] if node.tag == MEI + "staffDef" else node.iter(MEI + "staffDef")):
            st = state.setdefault(sd.get("n"), {"clef": "G2", "key": 0, "time": "4/4", "lines": 5})
            st["lines"] = int(sd.get("lines") or st["lines"])
            clef = _clef(sd, "clef.") or next((c for c in map(_clef, sd.iter(MEI + "clef")) if c), None)
            if clef:
                st["clef"] = clef
            if sd.get("keysig") or sd.get("key.sig"):
                st["key"] = _fifths(sd.get("keysig") or sd.get("key.sig"))
            for sub in sd.iter(MEI + "keySig"):
                if sub.get("sig"):
                    st["key"] = _fifths(sub.get("sig"))
            if sd.get("meter.count"):
                st["time"] = f"{sd.get('meter.count')}/{sd.get('meter.unit') or 4}"
            for sub in sd.iter(MEI + "meterSig"):
                if sub.get("count"):
                    st["time"] = f"{sub.get('count')}/{sub.get('unit') or 4}"

    def layer(node: ET.Element, where: dict, st: dict) -> None:
        clock = [Fraction(0)]

        def walk(n: ET.Element, ratio: Fraction, tm: str | None, grace: str | None) -> None:
            tag = n.tag.replace(MEI, "")
            if tag == "tuplet":
                num, base = int(n.get("num") or 3), int(n.get("numbase") or 2)
                for c in n:
                    walk(c, ratio * Fraction(base, num), f"{num}/{base}", grace)
            elif tag in ("beam", "graceGrp", "bTrem", "fTrem", "beamSpan"):
                g = grace or (n.get("grace") if tag == "graceGrp" else None) or ("acc" if tag == "graceGrp" else None)
                for c in n:
                    walk(c, ratio, tm, g)
            elif tag in ("note", "chord", "rest", "space"):
                g = grace or n.get("grace")
                dur = n.get("dur")
                if not dur:
                    return
                dots = int(n.get("dots") or 0)
                heads = [n] if tag != "chord" else list(n.iter(MEI + "note"))
                for h in heads if tag != "space" else []:
                    src = {**where, "onset": str(clock[0]), "dots": dots, "tm": tm, "grace": bool(g),
                           "grace_slash": g == "unacc"}
                    item = {"src": src, "subtype": VALUES.get(dur, "x"), "kind": "rest" if tag == "rest" else "note"}
                    if tag != "rest":
                        if h.get("loc") is not None:
                            item["pos"] = int(h.get("loc")) - (st["lines"] - 1)
                        elif h.get("pname") and h.get("oct"):
                            item["pname"], item["oct"] = h.get("pname"), int(h.get("oct"))
                        if h.get("pname"):
                            src["pitch"] = f"{h.get('pname').upper()}{h.get('oct')}"
                            ges = h.get("accid.ges") or h.get("accid") or next(
                                (a.get("accid") or a.get("accid.ges") for a in h.iter(MEI + "accid")), None)
                            src["alter"] = {"s": 1, "f": -1, "ss": 2, "x": 2, "ff": -2, "n": 0}.get(ges or "", 0)
                    notes[h.get(XMLID)] = item
                if not g:
                    clock[0] += _quarters(dur, dots) * ratio
            elif tag in ("mRest", "multiRest", "mRpt", "mRpt2", "multiRpt", "beatRpt", "halfmRpt"):
                quiet.add(n.get(XMLID))
            elif tag == "clef":
                clef = _clef(n)
                if clef:
                    st["clef"] = clef

        for child in node:
            walk(child, Fraction(1), None, None)

    def _parents(root: ET.Element, target: ET.Element) -> list[ET.Element]:
        path: list[ET.Element] = []

        def find(n: ET.Element) -> bool:
            if n is target:
                return True
            for c in n:
                if find(c):
                    path.append(n)
                    return True
            return False

        find(root)
        return path

    def visit(node: ET.Element) -> None:
        nonlocal index
        for child in node:
            if child.tag in (MEI + "scoreDef", MEI + "staffDef"):
                define(child)
            elif child.tag == MEI + "measure":
                ties = {t.get("startid", "").lstrip("#") for t in child.iter(MEI + "tie")}
                for staff in child.findall(MEI + "staff"):
                    n = staff.get("n")
                    st = state.setdefault(n, {"clef": "G2", "key": 0, "time": "4/4", "lines": 5})
                    bars[(child.get(XMLID), n)] = {"index": index, **st}
                    for lay in staff.findall(MEI + "layer"):
                        where = {"part": 0, "staff": int(n) - 1, "mi": index, "measure": str(index + 1),
                                 "voice": lay.get("n") or "1"}
                        layer(lay, where, st)
                for nid in ties:
                    if nid in notes:
                        notes[nid]["src"]["tie_start"] = True
                index += 1
            else:
                visit(child)

    visit(mei)
    return notes, bars, quiet


def _glyphs(root: ET.Element) -> dict[str, tuple[float, float, float, float]]:
    out = {}
    for defs in root.iter(SVG + "defs"):
        for g in defs:
            pts = []
            for path in g.iter(SVG + "path"):
                sx, sy, tx, ty = L._transform(path.get("transform"), (1.0, 1.0, 0.0, 0.0))
                pts += [(tx + sx * x, ty + sy * y) for x, y in L.path_points(path.get("d") or "")]
            if pts and g.get("id"):
                out["#" + g.get("id")] = (min(p[0] for p in pts), min(p[1] for p in pts),
                                          max(p[0] for p in pts), max(p[1] for p in pts))
    return out


def page_labels(svg_text: str, notes: dict, bars: dict, quiet: set, width: int, height: int, source: str) -> dict | None:
    root = ET.fromstring(svg_text)
    glyphs = _glyphs(root)
    inner = next((s for s in root.iter(SVG + "svg") if s is not root and s.get("viewBox")), root)
    box = [float(v) for v in inner.get("viewBox").split()]
    kx, ky = width / box[2], height / box[3]

    def extent(node: ET.Element, matrix) -> list[float] | None:
        """The box of everything drawn under `node`, in pixels."""
        pts: list[tuple[float, float]] = []

        def walk(n: ET.Element, m) -> None:
            m = L._transform(n.get("transform"), m)
            if n.tag == SVG + "use":
                g = glyphs.get(n.get(HREF) or "")
                if g:
                    sx, sy, tx, ty = m
                    pts.extend([(tx + sx * g[0], ty + sy * g[1]), (tx + sx * g[2], ty + sy * g[3])])
            else:
                pts.extend(L._points(n, m))
            for c in n:
                walk(c, m)

        walk(node, matrix)
        if not pts:
            return None
        xs, ys = [p[0] * kx for p in pts], [p[1] * ky for p in pts]
        return [min(xs), min(ys), max(xs), max(ys)]

    elements: list[dict] = []
    staves: list[dict] = []
    ignore: list[list[float]] = []
    counter = [0]

    def new_id() -> int:
        counter[0] += 1
        return counter[0]

    def xywh(b):
        return [b[0], b[1], b[2] - b[0], b[3] - b[1]]

    system = -1

    def visit(node: ET.Element, matrix, measure: str | None, staff: dict | None) -> None:
        nonlocal system
        matrix_here = L._transform(node.get("transform"), matrix)
        kind = (node.get("class") or "").split(" ")[0]
        if kind == "system":
            system += 1
        if kind == "measure":
            measure = node.get("id")
        if kind == "staff" and measure:
            n = None
            for (mid, sn), _b in bars.items():       # which staff of the bar this group is: by order
                pass
            lines = [extent(c, matrix_here) for c in node if c.tag == SVG + "path"]
            lines = [b for b in lines if b]
            order = [c for c in parent_of[node] if (c.get("class") or "").split(" ")[0] == "staff"]
            n = str(order.index(node) + 1)
            bar = bars.get((measure, n))
            if bar is None or not lines:
                return
            ys = sorted((b[1] + b[3]) / 2 for b in lines)
            x0, x1 = min(b[0] for b in lines), max(b[2] for b in lines)
            staff = {"n": int(n) - 1, "system": system, "x0": x0, "x1": x1, "ys": ys, "bar": bar}
            if len(ys) < 5:
                raise OneLine()
            elements.append({"id": new_id(), "type": "measure", "bbox": [x0, ys[0], x1 - x0, ys[-1] - ys[0]],
                             "src": {"part": 0, "staff": staff["n"], "system": system, "index": bar["index"],
                                     "number": str(bar["index"] + 1)}})
            mine = next((s for s in staves if s["system"] == system and s["staff"] == staff["n"]), None)
            if mine is None:
                staves.append({"part": 0, "staff": staff["n"], "system": system, "x0": x0, "x1": x1, "lines": ys,
                               "clef": bar["clef"], "key": bar["key"], "time": bar["time"]})
            else:
                mine["x1"] = max(mine["x1"], x1)
        if staff is not None and kind in ("note", "rest", "clef", "keySig", "meterSig", "mRest", "multiRest",
                                         "mRpt", "mRpt2", "multiRpt", "beatRpt", "halfmRpt"):
            where = {"part": 0, "staff": staff["n"], "system": system}
            bar = staff["bar"]
            if kind == "note":
                head = next((c for c in node if (c.get("class") or "") == "notehead"), None)
                b = extent(head if head is not None else node, matrix_here)
                item = notes.get(node.get("id"))
                if b and item:
                    space = (staff["ys"][-1] - staff["ys"][0]) / 4
                    pos = item.get("pos")
                    if pos is None:      # placed by the picture: half a space a step, 0 the middle line
                        pos = round((staff["ys"][2] - (b[1] + b[3]) / 2) / (space / 2))
                    slot = sorted(voices[(staff["bar"]["index"], staff["n"])]).index(item["src"]["voice"]) + 1
                    elements.append({"id": new_id(), "type": "note", "subtype": item["subtype"], "bbox": xywh(b),
                                     "staff_position": int(pos), "voice_slot": slot,
                                     "src": {**item["src"], "system": system, "tie_start":
                                             bool(item["src"].get("tie_start"))}})
            elif kind == "rest":
                b = extent(node, matrix_here)
                item = notes.get(node.get("id"))
                if b and item:
                    slot = sorted(voices[(staff["bar"]["index"], staff["n"])]).index(item["src"]["voice"]) + 1
                    elements.append({"id": new_id(), "type": "rest", "subtype": item["subtype"], "bbox": xywh(b),
                                     "voice_slot": slot, "src": {**item["src"], "system": system}})
            elif kind == "clef":
                b = extent(node, matrix_here)
                if b:
                    name, _, octave = bar["clef"].partition("_")
                    shift = {"8a": 1, "8b": -1, "15a": 2, "15b": -2}.get(octave, 0)
                    elements.append({"id": new_id(), "type": "clef", "subtype": bar["clef"], "bbox": xywh(b),
                                     "src": {**where, "clef": "percussion" if name == "perc" else name,
                                             "octave": shift}})
            elif kind == "keySig":
                b = extent(node, matrix_here)
                if b:
                    elements.append({"id": new_id(), "type": "keySig", "bbox": xywh(b),
                                     "src": {**where, "fifths": bar["key"]}})
            elif kind == "meterSig":
                b = extent(node, matrix_here)
                if b:
                    beats, _, unit = bar["time"].partition("/")
                    elements.append({"id": new_id(), "type": "meterSig", "subtype": f"{beats}_{unit}",
                                     "bbox": xywh(b), "src": {**where, "beats": beats, "beat_type": unit}})
            else:
                b = extent(node, matrix_here)
                if b:
                    ignore.append(b)
            if kind in ("note", "rest", "clef", "keySig", "meterSig"):
                return
        for child in node:
            visit(child, matrix_here, measure, staff)

    parent_of = {c: p for p in root.iter() for c in p}
    voices: dict[tuple[int, int], set] = {}
    for item in notes.values():
        voices.setdefault((item["src"]["mi"], item["src"]["staff"]), set()).add(item["src"]["voice"])
    try:
        visit(root, (1.0, 1.0, -box[0], -box[1]), None, None)
    except OneLine:
        return None
    if not staves:
        return None
    spaces = sorted((s["lines"][-1] - s["lines"][0]) / 4 for s in staves)
    return {"image": {"width": width, "height": height}, "staff_space": spaces[len(spaces) // 2],
            "source": source, "elements": elements, "staves": staves, "ignore": ignore, "version": 2,
            "engraver": "verovio"}


class OneLine(Exception):
    pass


def make(musicxml: Path, folder: Path, font: str = "Leipzig", scale: int = 100, width: int = 2481,
         source: str | None = None) -> list[dict]:
    import resvg_py
    import verovio
    from PIL import Image

    tk = verovio.toolkit()
    tk.setOptions({"pageWidth": 2100, "pageHeight": 2970, "scale": scale, "font": font,
                   "adjustPageHeight": False, "footer": "none", "header": "none", "breaks": "auto",
                   "svgViewBox": True})
    if not tk.loadData(Path(musicxml).read_text(encoding="utf-8", errors="replace")):
        raise RuntimeError("verovio could not load the file")
    notes, bars, quiet = meanings(ET.fromstring(tk.getMEI()))
    folder.mkdir(parents=True, exist_ok=True)
    rows = []
    for n in range(1, tk.getPageCount() + 1):
        svg = tk.renderToSVG(n)
        png = resvg_py.svg_to_bytes(svg_string=svg, width=width, background="white")
        picture = Image.open(io.BytesIO(bytes(png))).convert("L")
        labels = page_labels(svg, notes, bars, quiet, picture.width, picture.height, source or musicxml.stem)
        if labels is None:
            continue
        image, path = folder / f"page{n:03d}.png", folder / f"page{n:03d}.labels.json"
        picture.save(image, dpi=(300, 300))
        path.write_text(json.dumps(labels), encoding="utf-8")
        rows.append({"image": str(image), "labels": str(path)})
    return rows


FONTS = ["Leipzig", "Bravura", "Leland", "Gootville", "Petaluma"]
SCALES = [85, 95, 100, 110, 120]


def _one(job) -> tuple[str, str]:
    import zlib
    musicxml, folder = job
    if (folder / "done").exists():
        return musicxml.stem, "already"
    try:
        seed = zlib.crc32(musicxml.stem.encode())
        rows = make(musicxml, folder, FONTS[seed % len(FONTS)], SCALES[(seed // 7) % len(SCALES)],
                    source=folder.name)
        (folder / "done").write_text(str(len(rows)), encoding="utf-8")
        return musicxml.stem, f"{len(rows)} pages"
    except Exception as exc:
        return musicxml.stem, "FAILED " + (str(exc).strip().splitlines() or ["?"])[-1][:120]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("musicxml", type=Path, help="a file, or a folder of them")
    ap.add_argument("out", type=Path)
    ap.add_argument("--font", default="Leipzig")
    ap.add_argument("--scale", type=int, default=100)
    ap.add_argument("--suffix", default="-v", help="a folder's pieces are written as <name><suffix>")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--look", action="store_true")
    args = ap.parse_args()
    if args.musicxml.is_dir():
        from concurrent.futures import ProcessPoolExecutor
        work = [(p, args.out / (p.stem + args.suffix)) for p in sorted(args.musicxml.glob("*.musicxml"))]
        failed = 0
        with ProcessPoolExecutor(args.jobs) as pool:
            for n, (name, what) in enumerate(pool.map(_one, work, chunksize=4)):
                failed += what.startswith("FAILED")
                if n % 100 == 0 or (what.startswith("FAILED") and failed <= 10):
                    print(n, name, what, flush=True)
        print(len(work), "pieces,", failed, "failed", flush=True)
        return 0
    rows = make(args.musicxml, args.out, args.font, args.scale)
    for row in rows:
        labels = json.loads(Path(row["labels"]).read_text(encoding="utf-8"))
        kinds: dict[str, int] = {}
        for e in labels["elements"]:
            kinds[e["type"]] = kinds.get(e["type"], 0) + 1
        print(Path(row["image"]).name, kinds)
        if args.look:
            L.look(row, Path(row["image"]).with_suffix(".look.png"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
