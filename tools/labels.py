"""Pages whose every note is known *and placed*: MusicXML -> a page image and
a labels file saying where each note, rest and bar is and what it means.

    python tools/labels.py piece.musicxml out/ [--staff-size 18] [--look]

`tools/percussion.py` scores a reading against the file it was engraved from,
bar by bar.  That says how many notes came back; it cannot teach a reader
anything, because it does not know which blob of ink was which note.  This
does: the piece is engraved twice from one LilyPond source, once to the PDF the
benchmarks read and once to SVG with `tools/lytags.ily` in it, where every
printed object carries what it is.  The SVG gives a box and a meaning for each
notehead, rest, barline, clef, time and key signature and tuplet figure, and
the boxes are laid over the PDF's pixels.

The labels are written in the form Copisteria's own training reads
(`copisteria/docs/ARCHITECTURE.md`, "Training"; its `match.targets`), so they
can be put to its evidence model or, later, its detector.  Only what this can
vouch for is labelled: notes, rests, bars and the signs that set clef, key and
time.  Everything else is left out, and `ignore` lists the boxes (whole-bar
and multi-bar rests) where an unlabelled detection must not be called a ghost.

No real score goes through this: the input is a file whose notes are known.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

TAGS = Path(__file__).resolve().with_name("lytags.ily")
VALUES = {-3: "long", -2: "long", -1: "breve", 0: "whole", 1: "half", 2: "quarter", 3: "eighth",
          4: "16th", 5: "32nd", 6: "64th", 7: "128th"}
WORDS = {"One": 1, "Two": 2, "Three": 3, "Four": 4, "Five": 5, "Six": 6, "Seven": 7, "Eight": 8}
STEPS = "CDEFGAB"


# ------------------------------------------------------------------ engraving

def ly_source(musicxml: Path, staff_size: float | None = None) -> str:
    """The LilyPond source `tools/roundtrip.engrave` would engrave, as text."""
    from sheeets.engrave import _plain_staff, _spawn
    ly = musicxml.with_suffix(".convert.ly")
    run = subprocess.run(
        [*_spawn("musicxml2ly"), "--no-beaming", "--output", str(ly), str(musicxml)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    if not ly.exists():
        raise RuntimeError(f"musicxml2ly wrote nothing: {run.stderr[-400:]}")
    source = _plain_staff(ly.read_text(encoding="utf-8"))
    ly.unlink()
    if staff_size is not None:
        source = re.sub(r"#\(set-global-staff-size [0-9.]+\)", f"#(set-global-staff-size {staff_size})", source)
    head = ('#(set-global-staff-size 20)\n' if staff_size is None else "") + \
        '\\paper { #(set-paper-size "a4") tagline = ##f }\n'
    at = source.find("\\version")
    end = source.find("\n", at) + 1 if at >= 0 else 0
    return source[:end] + head + source[end:]


def tagged(source: str) -> str:
    """The same source with every grob tagged.  The include goes just before
    the score: a `set-global-staff-size` after it would throw the layout it
    changed away."""
    at = source.rfind("\\score")
    if at < 0:
        raise RuntimeError("no \\score in the LilyPond source")
    return source[:at] + f'\\include "{TAGS.as_posix()}"\n' + source[at:]


def engrave(source: str, folder: Path, stem: str = "truth") -> tuple[Path, list[Path]]:
    """(the PDF, its pages as tagged SVG), both from `source`."""
    from sheeets.engrave import _spawn
    folder.mkdir(parents=True, exist_ok=True)
    plain, marked = folder / f"{stem}.ly", folder / f"{stem}-tags.ly"
    plain.write_text(source, encoding="utf-8")
    marked.write_text(tagged(source), encoding="utf-8")
    for old in folder.glob(f"{stem}-tags*.svg"):
        old.unlink()
    for ly, more in ((plain, []), (marked, ["-dbackend=svg"])):
        run = subprocess.run(
            [*_spawn("lilypond"), "-dno-point-and-click", *more, "-o", str(ly.with_suffix("")), str(ly)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
        if ly is plain and not plain.with_suffix(".pdf").exists():
            raise RuntimeError(f"lilypond wrote no PDF: {run.stderr[-400:]}")
    one = folder / f"{stem}-tags.svg"
    pages = [one] if one.exists() else sorted(
        folder.glob(f"{stem}-tags-*.svg"), key=lambda p: int(p.stem.rsplit("-", 1)[1]))
    if not pages:
        raise RuntimeError("lilypond wrote no SVG")
    return plain.with_suffix(".pdf"), pages


# ------------------------------------------------------------------ the SVG

_NUMBER = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_COMMAND = re.compile(r"([MmLlHhVvCcSsQqTtAaZz])([^MmLlHhVvCcSsQqTtAaZz]*)")
_PAIRS = {"M": 1, "L": 1, "T": 1, "C": 3, "S": 2, "Q": 2}


def path_points(d: str) -> list[tuple[float, float]]:
    """Every point a path names (control points too: a box a little generous)."""
    points: list[tuple[float, float]] = []
    x = y = 0.0
    for command, rest in _COMMAND.findall(d):
        values = [float(v) for v in _NUMBER.findall(rest)]
        upper, relative = command.upper(), command.islower()
        if upper == "Z":
            continue
        if upper in ("H", "V"):
            for v in values:
                if upper == "H":
                    x = x + v if relative else v
                else:
                    y = y + v if relative else v
                points.append((x, y))
            continue
        if upper == "A":
            for i in range(0, len(values) - 6, 7):
                px, py = values[i + 5], values[i + 6]
                x, y = (x + px, y + py) if relative else (px, py)
                points.append((x, y))
            continue
        size = _PAIRS[upper] * 2
        for i in range(0, len(values) - size + 1, size):
            chunk = values[i:i + size]
            last = (x, y)
            for j in range(0, size, 2):
                px, py = chunk[j], chunk[j + 1]
                last = (x + px, y + py) if relative else (px, py)
                points.append(last)
            x, y = last
    return points


def _transform(text: str | None, matrix: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    """(sx, sy, tx, ty) after the element's own `transform` (translate and
    scale; a rotation is rare, on text, and is left out)."""
    sx, sy, tx, ty = matrix
    for name, body in re.findall(r"(\w+)\(([^)]*)\)", text or ""):
        v = [float(n) for n in _NUMBER.findall(body)]
        if name == "translate" and v:
            tx, ty = tx + sx * v[0], ty + sy * (v[1] if len(v) > 1 else 0.0)
        elif name == "scale" and v:
            sx, sy = sx * v[0], sy * (v[1] if len(v) > 1 else v[0])
    return sx, sy, tx, ty


def _points(node: ET.Element, matrix) -> list[tuple[float, float]]:
    tag = node.tag.rsplit("}", 1)[-1]
    get = lambda k: float(node.get(k) or 0)  # noqa: E731
    local: list[tuple[float, float]] = []
    if tag == "path":
        local = path_points(node.get("d") or "")
    elif tag == "line":
        w = get("stroke-width") / 2
        local = [(get("x1") - w, get("y1") - w), (get("x2") + w, get("y2") + w)]
    elif tag == "rect":
        local = [(get("x"), get("y")), (get("x") + get("width"), get("y") + get("height"))]
    elif tag == "polygon":
        v = [float(n) for n in _NUMBER.findall(node.get("points") or "")]
        local = list(zip(v[0::2], v[1::2]))
    elif tag in ("circle", "ellipse"):
        rx, ry = get("r") or get("rx"), get("r") or get("ry")
        local = [(get("cx") - rx, get("cy") - ry), (get("cx") + rx, get("cy") + ry)]
    sx, sy, tx, ty = matrix
    return [(tx + sx * x, ty + sy * y) for x, y in local]


def grobs(svg: Path) -> tuple[list[dict], tuple[float, float]]:
    """Every tagged object on a page: its tags and its box in the SVG's own
    units; and the page's size in them."""
    root = ET.parse(svg).getroot()
    box = [float(v) for v in (root.get("viewBox") or "0 0 1 1").split()]
    found: list[dict] = []

    def walk(node: ET.Element, matrix, owner: dict | None) -> None:
        matrix = _transform(node.get("transform"), matrix)
        if node.get("data-n"):
            owner = {k[5:]: v for k, v in node.attrib.items() if k.startswith("data-")}
            owner["points"] = []
            found.append(owner)
        if owner is not None:
            owner["points"].extend(_points(node, matrix))
        for child in node:
            walk(child, matrix, owner)

    walk(root, (1.0, 1.0, -box[0], -box[1]), None)
    out = []
    for g in found:
        pts = g.pop("points")
        if not pts:
            continue
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        g["box"] = (min(xs), min(ys), max(xs), max(ys))
        out.append(g)
    return out, (box[2], box[3])


# ------------------------------------------------------------------ labels

def _clef(g: dict) -> tuple[str, int]:
    glyph, pos, tr = g.get("glyph", ""), int(float(g.get("clefpos", 0))), int(float(g.get("cleftr", 0)))
    octave = {7: 1, -7: -1, 14: 2, -14: -2}.get(tr, 0)
    if "percussion" in glyph:
        return "percussion", 0
    letter = "G" if ".G" in glyph else "F" if ".F" in glyph else "C" if ".C" in glyph else ""
    if not letter:
        return "other", 0
    return f"{letter}{pos // 2 + 3}", octave


def _voice(ctx: str) -> int:
    word = re.search(r"Voice([A-Z][a-z]+)$", ctx or "")
    return WORDS.get(word.group(1), 9) if word else 9


def page_labels(svg: Path, width: int, height: int, source: str, parts_staves: int = 1,
                first_index: dict | None = None) -> dict:
    """One page's labels, in pixels of an image `width` x `height`.

    `parts_staves`: how many staves a system holds (every system has all of
    them: LilyPond hides none by default).  `first_index`: running bar count
    per staff from the pages before, updated here.
    """
    items, (vw, vh) = grobs(svg)
    kx, ky = width / vw, height / vh

    def px(box):
        return [box[0] * kx, box[1] * ky, box[2] * kx, box[3] * ky]

    for g in items:
        g["px"] = px(g["box"])
        g["cx"], g["cy"] = (g["px"][0] + g["px"][2]) / 2, (g["px"][1] + g["px"][3]) / 2

    symbols = sorted((g for g in items if g["n"] == "StaffSymbol"), key=lambda g: g["px"][1])
    staves: list[dict] = []
    for k, g in enumerate(symbols):
        x0, y0, x1, y1 = g["px"]
        lines = int(float(g.get("lines", 5)))
        staves.append({"k": k, "x0": x0, "x1": x1, "y0": y0, "y1": y1, "n_lines": lines,
                       "system": k // parts_staves, "staff": k % parts_staves, "part": 0})
    if not staves or len(staves) % parts_staves:
        raise RuntimeError(f"{len(staves)} staves on the page for systems of {parts_staves}")
    five = [s for s in staves if s["n_lines"] > 1]
    space = (sorted((s["y1"] - s["y0"]) / (s["n_lines"] - 1) for s in five)[len(five) // 2]
             if five else 0.0)
    if not space:      # one-line staves only: a head is a staff space tall
        heads = sorted(g["px"][3] - g["px"][1] for g in items if g["n"] == "NoteHead")
        space = heads[len(heads) // 2] if heads else 20.0

    def staff_of(g) -> dict:
        return min(staves, key=lambda s: abs((s["y0"] + s["y1"]) / 2 - g["cy"]))

    for g in items:
        g["s"] = staff_of(g)["k"]

    # bars: between the barlines level with each staff
    content = [g for g in items if g["n"] in ("NoteHead", "Rest", "MultiMeasureRest", "PercentRepeat",
                                              "DoublePercentRepeat")]
    first_index = first_index if first_index is not None else {}
    elements: list[dict] = []
    bars_of: dict[int, list[dict]] = {}
    counter = 0

    def new_id() -> int:
        nonlocal counter
        counter += 1
        return counter

    for s in staves:
        mine = sorted((g for g in items if g["n"] == "BarLine" and g["s"] == s["k"]
                       and g["px"][3] - g["px"][1] >= 0.5 * max(space, s["y1"] - s["y0"])),
                      key=lambda g: g["cx"])
        edges = [(s["x0"], s["x0"])] + [(g["px"][0], g["px"][2]) for g in mine]
        if not mine or s["x1"] - mine[-1]["px"][2] > 2 * space:
            edges.append((s["x1"], s["x1"]))
        inside = sorted(g["cx"] for g in content if g["s"] == s["k"])
        segments = []
        for (_, a), (b, _) in zip(edges, edges[1:]):
            if b - a < space:
                continue
            holds = any(a <= x <= b for x in inside)
            if not holds and not segments:
                continue                      # a start-repeat after the clef: no bar yet
            if not holds and segments and segments[-1][2] is False:
                continue
            segments.append([a, b, holds])
        if segments:
            segments[0][0] = s["x0"]          # the first bar takes the clef, as the detector boxes it
        top = s["y0"] if s["n_lines"] > 1 else s["y0"] - 2 * space
        bottom = s["y1"] if s["n_lines"] > 1 else s["y1"] + 2 * space
        bars = []
        for a, b, _ in segments:
            index = first_index.get(s["staff"], 0)
            first_index[s["staff"]] = index + 1
            bar = {"id": new_id(), "type": "measure", "bbox": [a, top, b - a, bottom - top],
                   "src": {"part": 0, "staff": s["staff"], "system": s["system"], "index": index,
                           "number": str(index + 1)}, "x0": a, "x1": b}
            bars.append(bar)
        bars_of[s["k"]] = bars
        elements.extend(bars)

    def bar_of(g) -> dict | None:
        bars = bars_of.get(g["s"]) or []
        for bar in bars:
            if bar["x0"] <= g["cx"] <= bar["x1"]:
                return bar
        return min(bars, key=lambda b: min(abs(b["x0"] - g["cx"]), abs(b["x1"] - g["cx"]))) if bars else None

    # signs that set the frame
    for g in items:
        s = staves[g["s"]]
        where = {"part": 0, "staff": s["staff"], "system": s["system"]}
        x0, y0, x1, y1 = g["px"]
        box = [x0, y0, x1 - x0, y1 - y0]
        if g["n"] == "Clef":
            name, octave = _clef(g)
            sub = {"percussion": "perc"}.get(name, name) + {1: "_8a", -1: "_8b", 2: "_15a", -2: "_15b"}.get(octave, "")
            elements.append({"id": new_id(), "type": "clef", "subtype": sub, "bbox": box,
                             "src": {**where, "clef": name, "octave": octave}})
        elif g["n"] == "KeySignature":
            elements.append({"id": new_id(), "type": "keySig", "bbox": box,
                             "src": {**where, "fifths": int(g.get("fifths", 0))}})
        elif g["n"] == "TimeSignature":
            beats, _, beat_type = g.get("time", "4/4").partition("/")
            elements.append({"id": new_id(), "type": "meterSig", "subtype": f"{beats}_{beat_type}", "bbox": box,
                             "src": {**where, "beats": beats, "beat_type": beat_type}})
    for s in staves:
        clefs = sorted((g for g in items if g["n"] == "Clef" and g["s"] == s["k"]), key=lambda g: g["cx"])
        if clefs:
            name, octave = _clef(clefs[0])
            s["clef"] = ("perc" if name == "percussion" else name) + \
                {1: "_8a", -1: "_8b", 2: "_15a", -2: "_15b"}.get(octave, "")
            s["key"], s["time"] = int(clefs[0].get("fifths", 0)), clefs[0].get("time", "4/4")
        else:
            s["clef"], s["key"], s["time"] = "G2", 0, "4/4"

    # tuplets: the figure or bracket last begun in a voice says which ratio a scaled note is in
    figures: dict[str, list[tuple[Fraction, str]]] = {}
    for g in items:
        if g["n"] in ("TupletNumber", "TupletBracket") and g.get("tup"):
            figures.setdefault(g["ctx"], []).append((Fraction(g["mom"]), g["tup"]))
    for v in figures.values():
        v.sort()

    def ratio(g) -> str | None:
        scale = Fraction(g.get("scale", "1"))
        if scale == 1:
            return None
        plain = f"{scale.denominator}/{scale.numerator}"
        at = Fraction(g["mom"])
        began = [t for m, t in figures.get(g["ctx"], []) if m <= at]
        if began and Fraction(began[-1]) == Fraction(plain):
            return began[-1]
        return plain

    ties = [g for g in items if g["n"] == "Tie"]
    timed = [g for g in items if g["n"] in ("NoteHead", "Rest")]
    for g in timed:
        g["bar"] = bar_of(g)
    early: dict[int, Fraction] = {}
    voices: dict[int, set[int]] = {}
    for g in timed:
        if g["bar"] is None:
            continue
        key = g["bar"]["id"]
        early[key] = min(early.get(key, Fraction(0)), Fraction(g["mp"]))
        voices.setdefault(key, set()).add(_voice(g["ctx"]))
    for g in timed:
        bar = g["bar"]
        if bar is None:
            continue
        s = staves[g["s"]]
        x0, y0, x1, y1 = g["px"]
        log = int(float(g.get("log", 2)))
        grace = Fraction(g.get("gr", "0")) != 0
        onset = (Fraction(g["mp"]) - early[bar["id"]]) * 4
        slot = sorted(voices[bar["id"]]).index(_voice(g["ctx"])) + 1
        src = {"part": 0, "staff": s["staff"], "system": s["system"], "measure": bar["src"]["number"],
               "mi": bar["src"]["index"], "voice": g["ctx"], "onset": str(onset),
               "dots": int(g.get("dots", 0)), "tm": ratio(g), "grace": grace}
        element = {"id": new_id(), "bbox": [x0, y0, x1 - x0, y1 - y0], "src": src, "voice_slot": slot,
                   "subtype": VALUES.get(log, "x")}
        if g["n"] == "NoteHead":
            element["type"] = "note"
            element["staff_position"] = int(float(g.get("pos", 0)))
            element["style"] = g.get("style", "")
            octave, step, alter = (g.get("pitch") or "0 0 0").split()
            src["pitch"] = f"{STEPS[int(step)]}{int(octave) + 3}"
            src["alter"] = int(Fraction(alter) * 2)
            src["tie_start"] = g.get("tie") == "1" or any(
                x0 - 0.3 * space <= t["px"][0] <= x1 + 1.5 * space and abs(t["cy"] - g["cy"]) <= 1.2 * space
                for t in ties if t["s"] == g["s"])
            src["grace_slash"] = g.get("slash") == "1"
        else:
            element["type"] = "rest"
        elements.append(element)

    ignore = [g["px"] for g in items if g["n"] in ("MultiMeasureRest", "PercentRepeat", "DoublePercentRepeat")]
    figure_boxes = [{"px": g["px"], "tup": g.get("tup")} for g in items if g["n"] == "TupletNumber"]
    for bar in elements:
        bar.pop("x0", None), bar.pop("x1", None)
    return {
        "image": {"width": width, "height": height}, "staff_space": space, "source": source,
        "elements": elements,
        "staves": [{"part": 0, "staff": s["staff"], "system": s["system"], "x0": s["x0"], "x1": s["x1"],
                    "lines": ([s["y0"] + i * (s["y1"] - s["y0"]) / (s["n_lines"] - 1) for i in range(s["n_lines"])]
                              if s["n_lines"] > 1 else [(s["y0"] + s["y1"]) / 2]),
                    "clef": s["clef"], "key": s["key"], "time": s["time"]} for s in staves],
        "ignore": ignore, "tuplet_numbers": figure_boxes, "version": 2,
    }


def staves_in_system(musicxml: Path) -> int:
    root = ET.parse(musicxml).getroot()
    total = 0
    for part in root.iter("part"):
        counts = [int(s.text) for s in part.iter("staves") if (s.text or "").strip().isdigit()]
        total += max(counts, default=1)
    return max(total, 1)


def make(musicxml: Path, folder: Path, staff_size: float | None = None, dpi: int = 300,
         source: str | None = None) -> list[dict]:
    """Engrave `musicxml` into `folder` and label every page.  Returns one row
    a page: {"image", "labels"} (the image is the clean page at `dpi`)."""
    import pymupdf
    from PIL import Image

    pdf, svgs = engrave(ly_source(musicxml, staff_size), folder)
    per_system = staves_in_system(musicxml)
    rows, running = [], {}
    with pymupdf.open(pdf) as document:
        if len(document) != len(svgs):
            raise RuntimeError(f"{len(document)} pages in the PDF, {len(svgs)} in the SVG")
        for n, (page, svg) in enumerate(zip(document, svgs), 1):
            pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
            image = folder / f"page{n:03d}.png"
            picture = Image.frombytes("L", (pix.width, pix.height), pix.samples)
            labels = page_labels(svg, pix.width, pix.height, source or musicxml.stem, per_system, running)
            if any(len(s["lines"]) == 1 for s in labels["staves"]):
                # a one-line staff is read with four lines drawn round it (`render` `oneline`)
                import numpy as np
                from sheeets import render
                picture = Image.fromarray(render.get("oneline")(np.asarray(picture)))
                labels["one_line"] = True
            picture.save(image, dpi=(dpi, dpi))
            path = folder / f"page{n:03d}.labels.json"
            path.write_text(json.dumps(labels), encoding="utf-8")
            rows.append({"image": str(image), "labels": str(path)})
    return rows


def look(row: dict, out: Path) -> None:
    """The page with every label drawn on it, to be looked at."""
    from PIL import Image, ImageDraw
    image = Image.open(row["image"]).convert("RGB")
    draw = ImageDraw.Draw(image)
    labels = json.loads(Path(row["labels"]).read_text(encoding="utf-8"))
    colours = {"note": (220, 0, 0), "rest": (0, 120, 220), "measure": (0, 160, 0), "clef": (160, 0, 160),
               "keySig": (160, 0, 160), "meterSig": (160, 0, 160)}
    for e in labels["elements"]:
        x, y, w, h = e["bbox"]
        draw.rectangle([x, y, x + w, y + h], outline=colours.get(e["type"], (90, 90, 90)), width=2)
        if e["type"] in ("note", "rest"):
            s = e["src"]
            draw.text((x, y - 24), f"{e['subtype'][:2]}{'.' * s['dots']} {s['onset']}"
                      f"{' t' + s['tm'] if s['tm'] else ''} v{e['voice_slot']}", fill=colours[e["type"]])
    image.save(out)


def _one(job) -> tuple[str, str]:
    musicxml, folder, size = job
    if (folder / "done").exists():
        return musicxml.stem, "already"
    try:
        rows = make(musicxml, folder, size)
        (folder / "done").write_text(str(len(rows)), encoding="utf-8")
        return musicxml.stem, f"{len(rows)} pages"
    except Exception as exc:
        return musicxml.stem, "FAILED " + str(exc).strip().splitlines()[-1][:120]


def many(source: Path, out: Path, jobs: int, sizes: list[float]) -> None:
    """Every `.musicxml` in `source`, each at a staff size drawn by its name
    (so a run is repeatable) from `sizes`; 0 is the file's own size."""
    import zlib
    from concurrent.futures import ThreadPoolExecutor
    work = []
    for musicxml in sorted(source.glob("*.musicxml")):
        size = sizes[zlib.crc32(musicxml.stem.encode()) % len(sizes)]
        work.append((musicxml, out / musicxml.stem, size or None))
    failed = 0
    with ThreadPoolExecutor(jobs) as pool:
        for n, (name, what) in enumerate(pool.map(_one, work)):
            failed += what.startswith("FAILED")
            if what.startswith("FAILED") or n % 50 == 0:
                print(n, name, what, flush=True)
    print(len(work), "pieces,", failed, "failed", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("musicxml", type=Path, help="a file, or a folder of them")
    ap.add_argument("out", type=Path)
    ap.add_argument("--staff-size", type=float, default=None)
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--sizes", default="0,16,17,18,19,20,21,22",
                    help="staff sizes a folder's pieces are drawn at, by name; 0 is the file's own")
    ap.add_argument("--look", action="store_true", help="also write each page with its labels drawn on it")
    args = ap.parse_args()
    if args.musicxml.is_dir():
        many(args.musicxml, args.out, args.jobs, [float(v) for v in args.sizes.split(",")])
        return 0
    rows = make(args.musicxml, args.out, args.staff_size, args.dpi)
    for row in rows:
        labels = json.loads(Path(row["labels"]).read_text(encoding="utf-8"))
        kinds: dict[str, int] = {}
        for e in labels["elements"]:
            kinds[e["type"]] = kinds.get(e["type"], 0) + 1
        print(Path(row["image"]).name, kinds)
        if args.look:
            look(row, Path(row["image"]).with_suffix(".look.png"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
