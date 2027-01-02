"""Bar-repeat signs found in a bar's ink, learnt from the page's own signs.

Copisteria's detector sees the one-bar repeat sign faintly: on a page where
it boxed some signs surely, it sets others aside or misses them, and its
reading writes those bars empty (a `<forward>`).  `repeat_signs.unread_doubts`
lists each such bar with "repeat the bar before" as the candidate.  From a
PDF's drawing, round 10 of the reading campaign wrote them out (`drawn_bars`);
a scan has no drawing, and on the server no second engine reads the sign
either, so the bars stayed empty (the backup set's drawn pieces made into
pictures: one-bar repeats written 170 -> 106, `repeat-sign-unread` doubts 24
-> 100; `NOTES.md`, "The scan campaign, round s1").

The page itself says what its sign looks like.  Where the reading kept a
sign surely, alone in its bar, that box of the picture is a template; an
empty bar whose ink on the staff matches one (normalised cross-correlation,
the same scale since it is the same page), with nothing else on the staff
in it, is that sign, and is written out as `repeat_signs.fill` writes a sign
the second engine read: Copisteria's own bar before again.  Measured
thresholds and what each guard turned away are in `NOTES.md`.

Where the page has no sure sign to learn from, or prints its signs unevenly,
the sign is known by its own shape instead (`repeat_shape`, `by_shape`).

`templates` and `seen` work on arrays; `fill` changes the tree it is given
and the doubts; `load` is the one that reads files.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping, Sequence
from xml.etree import ElementTree as ET

import numpy as np

from . import repeat_shape, repeat_signs, rest_counts, witness

KIND = repeat_signs.UNREAD
TWO = repeat_signs.TWO_BAR
SIGN_NOT_REST = "a bar-repeat sign that was read as a rest: written out as the bar before"
COUNTED = "a one-bar repeat sign with a number over it: the bar holds the bar before it again"
# A box the detector was this sure of, kept by the reading and alone in its
# bar, is the page's own sign.
TEMPLATE_CONF = 0.9
# The least normalised cross-correlation of a bar's ink with a template that
# makes it the sign (see NOTES: true signs on real scans 0.5-0.98, whole rests
# and two-bar signs at most 0.55, bars of notes and rests on the simulated
# scans at most 0.65).
MATCH = 0.7
# Ink on the staff in the bar beside the match, over the template's own ink:
# a bar of notes or rests has 2 and more; a sign alone 0, up to 1.5 where a
# scan's staff lines are thick or bent and are not all taken off.
EXTRA = 1.0
# Anything else the detector saw in the bar this surely, kept or not, is
# something other than the sign (a whole rest it set aside, a rest of
# several bars).
OTHER = 0.6
# A column of the middle half of a box the detector called a two-bar sign
# dark over this much of the staff's height is a barline through the sign:
# a two-bar sign stands on the barline between its two bars (real scans:
# two-bar signs 0.82-1.0, one-bar signs with a counting number over them
# 0.39-0.66, their slash and the staff lines).
UPRIGHT = 0.75
# Two templates this alike are one sign.
ALIKE = 0.8
# A template from another page is used only where the two pages' staves are
# this near in height (the same piece, one scale).
SCALE = 0.1

_OTHER = ("note", "rest", "mRest", "multiRest", "multiRpt")


def load(readings: str | Path, pages: str | Path, spans: Sequence
         ) -> dict[int, tuple[dict, np.ndarray]]:
    """page -> (its reading with boxes, `rhythm.boxed`; the grey picture the
    boxes are in), for the pages that have a reading, detections and picture."""
    from PIL import Image

    from .recognize.engines import page_file
    from .rhythm import boxed

    out = {}
    for span in spans:
        path = page_file(Path(readings), span.page, ".reading.json")
        if path is None:
            continue
        stem = path.name[:-len(".reading.json")]
        found = sorted(Path(pages).glob(f"{stem}.dets_*.json"), key=lambda p: p.stat().st_mtime)
        picture = Path(pages) / f"{stem}.png"
        if not found or not picture.exists():
            continue
        try:
            reading = json.loads(path.read_text(encoding="utf-8"))
            dets = json.loads(found[-1].read_text(encoding="utf-8"))
            with Image.open(picture) as image:
                gray = np.asarray(image.convert("L"), dtype=np.float32)
        except (OSError, ValueError):
            continue
        if isinstance(reading, dict) and isinstance(dets, list):
            out[span.page] = (_same_confidence(boxed(reading, dets), dets), gray)
    return out


def _same_confidence(reading: dict, dets: Sequence[dict]) -> dict:
    """`reading` without the box of a token whose detection at its index has
    another confidence than the token's own, and with the box of the one
    detection of its class and confidence for a repeat sign that has none.

    Past a point the reading's index runs a few places off the page's
    detections (it leaves some of the low `measure` boxes out): where the
    detection there is of the same class `boxed` takes its box, and
    otherwise gives none.  On the 56 real finding scans 60 tokens of 50,965
    had another detection's box (44 kept by the reading; among them a
    two-bar sign at 0.183 given the box of the one at 0.19 beside it) and
    768 had none; 804 of the 828 have exactly one detection of their class
    and confidence, 29 of them two-bar signs the reading kept.  Only the
    signs are given theirs: `seen` places a bar by every barline box in it,
    and was measured with the boxes as `boxed` gives them."""
    index: dict[tuple, list[int]] = {}
    for at, found in enumerate(dets):
        if isinstance(found, dict) and len(found.get("xyxy") or ()) == 4:
            index.setdefault((found.get("cls"), round(float(found.get("conf", 0)), 3)),
                             []).append(at)
    for key, token in (reading.get("tokens") or {}).items():
        if not isinstance(token, dict) or not str(key).isdigit():
            continue
        said = (token.get("real") or {}).get("det")
        if said is None:
            continue
        if "box" in token:
            found = dets[int(key)]
            if abs(float(found.get("conf", said)) - float(said)) <= 0.0015:
                continue
            del token["box"]
        if witness._detected(token) not in repeat_signs.CLASSES \
                and not witness._detected(token).startswith("repeatMark_"):      # (segno and coda: `jumps`)
            continue
        same = index.get((witness._detected(token), round(float(said), 3)), [])
        if len(same) == 1:
            token["box"] = list(dets[same[0]]["xyxy"])
    return reading


def _tokens(reading: dict) -> list[dict]:
    return [t for t in (reading.get("tokens") or {}).values() if isinstance(t, dict)]


def _bars(reading: dict) -> list[list[dict]]:
    """The reading's bars in its order, each the tokens written after its
    measure token (as `witness.tokens_by_bar` deals them out)."""
    out: list[list[dict]] = []
    for token in _tokens(reading):
        if witness._value(token, "cls") == "measure":
            out.append([])
        elif out:
            out[-1].append(token)
    return out


def _family(token: dict) -> str:
    return witness._detected(token).split("_", 1)[0]


def _closing(tokens: Sequence[dict]) -> list[dict]:
    return [t for t in tokens if witness._detected(t).startswith("barLine") and "box" in t]


def _staff_height(reading: dict) -> float | None:
    heights = [t["box"][3] - t["box"][1] for t in _tokens(reading)
               if witness._detected(t).startswith("barLine") and "box" in t]
    return float(np.median(heights)) if heights else None


def _resized(crop: np.ndarray, width: int, height: int) -> np.ndarray:
    from PIL import Image

    return np.asarray(Image.fromarray(crop).resize((max(1, width), max(1, height)),
                                                   Image.BILINEAR), dtype=np.float32)


def _alike(a: np.ndarray, b: np.ndarray) -> float:
    b = _resized(b, a.shape[1], a.shape[0])
    x, y = a - a.mean(), b - b.mean()
    return float((x * y).sum() / np.sqrt((x * x).sum() * (y * y).sum() + 1e-6))


def crops(reading: dict, gray: np.ndarray) -> list[tuple[float, np.ndarray]]:
    """(confidence, the picture in its box) of each one-bar sign the reading
    kept surely and alone in its bar: no note or rest kept beside it (a sign
    among notes is a beat repeat, `repeat_signs.inside_doubts`)."""
    out = []
    for bar in _bars(reading):
        kept = [t for t in bar if witness._real(t) >= witness.REAL]
        if any(_family(t) in ("note", "rest", "mRest", "multiRest") for t in kept):
            continue
        for token in kept:
            if witness._detected(token) != "mRpt" or "box" not in token \
                    or witness._confidence(token) < TEMPLATE_CONF:
                continue
            x0, y0, x1, y1 = (int(round(v)) for v in token["box"])
            crop = gray[max(y0, 0):y1, max(x0, 0):x1]
            if crop.shape[0] >= 4 and crop.shape[1] >= 4 and crop.std() > 1:
                out.append((witness._confidence(token), crop))
    return out


def templates(pages: Mapping[int, tuple[dict, np.ndarray]]) -> dict[int, list[np.ndarray]]:
    """page -> the sign as that page prints it: one template per shape among
    its surest signs (`crops`), the surest of each.  A page with none of its
    own borrows the other pages' where their staves are the same height,
    scaled to it."""
    own = {page: crops(reading, gray) for page, (reading, gray) in pages.items()}
    height = {page: _staff_height(reading) for page, (reading, _gray) in pages.items()}
    out = {}
    for page in pages:
        pool = list(own[page])
        if not pool and height[page]:
            for other, found in own.items():
                if other == page or not found or not height[other] \
                        or abs(height[other] / height[page] - 1) > SCALE:
                    continue
                scale = height[page] / height[other]
                pool += [(conf, _resized(crop, round(crop.shape[1] * scale),
                                         round(crop.shape[0] * scale))) for conf, crop in found]
        chosen: list[np.ndarray] = []
        for _conf, crop in sorted(pool, key=lambda item: -item[0]):
            if not any(abs(crop.shape[1] / known.shape[1] - 1) < 0.2 and
                       _alike(known, crop) >= ALIKE for known in chosen):
                chosen.append(crop)
        if chosen:
            out[page] = chosen
    return out


def correlation(region: np.ndarray, template: np.ndarray) -> np.ndarray | None:
    """Normalised cross-correlation of `template` at every place it fits
    wholly inside `region`.  A window much flatter than the template (white
    paper) is held to a floor, so it cannot score by its noise."""
    from scipy.signal import fftconvolve

    th, tw = template.shape
    if region.shape[0] < th or region.shape[1] < tw:
        return None
    t = template - template.mean()
    energy = float((t * t).sum())
    if energy <= 0:
        return None
    ones = np.ones_like(template)
    num = fftconvolve(region, t[::-1, ::-1], mode="valid")
    s1 = fftconvolve(region, ones, mode="valid")
    s2 = fftconvolve(region * region, ones, mode="valid")
    var = np.maximum(s2 - s1 * s1 / (th * tw), 0.25 * energy)
    return num / (np.sqrt(var) * np.sqrt(energy))


def _dark(a: np.ndarray) -> np.ndarray:
    return a < 160


def one_bar(gray: np.ndarray, box: Sequence[float], top: float, bottom: float) -> bool:
    """Is what the detector boxed as a two-bar sign a one-bar sign by its ink:
    a slanting stroke of a repeat sign's size (`repeat_shape.slashed`) with no
    upright line through it?

    A two-bar sign stands on the barline between its bars.  Through a pen's
    bold one-bar signs, whose dots run into the stroke, the most upright line
    covers 0.46 to 0.56 of the staff's height, through signs across a barline
    0.82 to 1.0 (2027-01-02)."""
    if not repeat_shape.slashed(gray, box, top, bottom):
        return False
    quarter = (box[2] - box[0]) / 4
    ink = gray[int(top):int(bottom) + 1, int(box[0] + quarter):int(box[2] - quarter) + 1] < repeat_shape.DARK
    return bool(ink.size) and repeat_shape._crossed(ink) < UPRIGHT


def _extra(gray: np.ndarray, left: float, right: float, top: float, bottom: float,
           at: int, template: np.ndarray) -> float:
    """Ink on the staff in the bar beside the match at x `at`, staff lines
    taken off, over the template's own ink off its staff lines."""
    h = bottom - top
    margin = int(0.08 * h)
    band = _dark(gray[max(int(top - 0.1 * h), 0):int(bottom + 0.1 * h),
                      int(left) + margin:max(int(right) - margin, int(left) + margin)]).copy()
    if not band.size:
        return float("inf")
    for row in np.where(band.mean(axis=1) > 0.5)[0]:
        band[max(row - 1, 0):row + 2] = False
    start = at - (int(left) + margin) - 4
    band[:, max(start, 0):max(start + template.shape[1] + 8, 0)] = False
    ink = _dark(template)
    lines = ink.mean(axis=1) > 0.5
    own = ink[~lines].sum() if (~lines).any() else ink.sum()
    return float(band.sum()) / max(1.0, float(own))


def place(reading: dict, tokens: Sequence[dict]) -> tuple[float, float, float, float] | None:
    """(left, right, top, bottom) of the staff in the bar whose reading is
    `tokens`; None where it does not end in exactly one barline, or nothing
    on its staff opens it."""
    closing = _closing(tokens)
    if len(closing) != 1:
        return None
    right, top, _x, bottom = closing[0]["box"]
    opens = [t["box"][2] for t in _tokens(reading) if "box" in t
             and (witness._detected(t).startswith(("barLine", "clef")))
             and t["box"][2] < right - 5 and not (t["box"][3] < top or t["box"][1] > bottom)]
    return (max(opens), right, top, bottom) if opens else None


def by_shape(reading: dict, gray: np.ndarray, tokens: Sequence[dict], sure: bool = False) -> bool:
    """The bar holds the one-bar sign and nothing else, by the sign's own
    shape, and the detector saw no note or rest in it surely.  `sure`: the
    page has signs the detector was sure of, and one dot may be lost to a
    staff line (`repeat_shape.find`)."""
    at = place(reading, tokens)
    return at is not None and repeat_shape.find(gray, *at, one_dot=sure) is not None and not any(
        _family(t) in _OTHER and _family(t) != "multiRpt" and witness._confidence(t) >= OTHER
        for t in tokens)


def seen(reading: dict, gray: np.ndarray, tokens: Sequence[dict],
         found: Sequence[np.ndarray], at: tuple[float, float, float, float] | None = None) -> dict | None:
    """How the bar whose reading is `tokens` matches the page's signs: the
    best correlation, where, and the ink beside it (`score`, `x`, `extra`);
    None where the bar cannot be placed on the picture -- it does not end in
    exactly one barline, or nothing on its staff opens it.  `at`: where it
    stands, known otherwise (as `place` gives it)."""
    at = at or place(reading, tokens)
    if at is None or not found:
        return None
    left, right, top, bottom = at
    middle, h = (top + bottom) / 2, bottom - top
    best = None
    for template in found:
        th = template.shape[0]
        # The sign stands on the middle of the staff.
        y0 = int(round(middle - th / 2 - 0.15 * h))
        region = gray[max(y0, 0):int(round(middle + th / 2 + 0.15 * h)), int(left):int(right)]
        scores = correlation(region, template)
        if scores is None:
            continue
        k = np.unravel_index(int(np.argmax(scores)), scores.shape)
        score = float(scores[k])
        if best is None or score > best["score"]:
            x = int(left) + int(k[1])
            best = {"score": score, "x": x, "y": middle, "width": template.shape[1],
                    "extra": _extra(gray, left, right, top, bottom, x, template)}
    return best


def _kept_barlines(reading: dict) -> list[dict]:
    return [t for t in _tokens(reading) if "box" in t and witness._real(t) >= witness.REAL
            and witness._detected(t).startswith("barLine")]


def at_box(reading: dict, gray: np.ndarray, box: Sequence[float],
           found: Sequence[np.ndarray]) -> dict | None:
    """How the ink of a box the detector called a two-bar sign (`multiRpt`)
    matches the page's one-bar sign: the best correlation with a template on
    the staff's middle under the box (`score`), whether a barline the reading
    kept stands in the box's middle half (`through`: a two-bar sign stands on
    the barline between its two bars, a one-bar sign inside one bar), and
    the ink on the staff in the bar beside the match (`extra`, as `seen`).
    None where no barline of the box's staff places it on the picture.

    The box is placed on its staff by the barlines either side of it that the
    reading kept, overlapping it in height; a box that holds a counting
    number over the sign stands higher than the sign, so the staff, not the
    box, gives the sign's middle."""
    x0, y0, x1, y1 = box
    lines = [t["box"] for t in _kept_barlines(reading)
             if not (t["box"][3] < y0 or t["box"][1] > y1)]
    left = [b for b in lines if b[2] <= x0 + 0.25 * (x1 - x0)]
    right = [b for b in lines if b[0] >= x1 - 0.25 * (x1 - x0)]
    if not left or not right or not found:
        return None
    opens, closes = max(left, key=lambda b: b[2]), min(right, key=lambda b: b[0])
    top, bottom = closes[1], closes[3]
    h, middle = bottom - top, (top + bottom) / 2
    through = any(x0 + 0.25 * (x1 - x0) < (b[0] + b[2]) / 2 < x1 - 0.25 * (x1 - x0)
                  for b in lines)
    band = _dark(gray[int(top):int(bottom) + 1,
                      int(x0 + 0.25 * (x1 - x0)):int(x1 - 0.25 * (x1 - x0)) + 1])
    upright = float(band.mean(axis=0).max()) if band.size else 0.0
    best = None
    for template in found:
        th = template.shape[0]
        region = gray[max(int(round(middle - th / 2 - 0.15 * h)), 0):
                      int(round(middle + th / 2 + 0.15 * h)),
                      max(int(x0 - 0.3 * h), 0):int(x1 + 0.3 * h)]
        scores = correlation(region, template)
        if scores is None:
            continue
        k = np.unravel_index(int(np.argmax(scores)), scores.shape)
        score = float(scores[k])
        if best is None or score > best["score"]:
            x = max(int(x0 - 0.3 * h), 0) + int(k[1])
            best = {"score": score, "x": x, "through": through, "upright": upright,
                    "extra": _extra(gray, opens[2], closes[0], top, bottom, x, template)}
    return best


def is_sign(tokens: Sequence[dict], match: dict | None) -> bool:
    """The bar is the page's sign: it matches one (`MATCH`), holds no other
    ink on its staff (`EXTRA`), and the detector saw nothing else in it
    (`OTHER`)."""
    if match is None or match["score"] < MATCH or match["extra"] > EXTRA:
        return False
    return not any(_family(t) in _OTHER and witness._confidence(t) >= OTHER for t in tokens)


def _rest_after(measures: Sequence[ET.Element], index: int, number: int) -> bool:
    """The bar after `index` holds only rests and no count yet.  A run of
    signs is closed by `<measure-repeat type="stop">` on the bar after its
    last (`repeat_signs.mark`), and `rest_counts` does not give a bar that
    carries one its printed count: on one finding piece three rests of 3
    bars lost their count after bars written out here (1,516 measures ->
    1,510), so such a sign is left to its doubt."""
    if index + 1 >= len(measures):
        return False
    after = measures[index + 1]
    notes = repeat_signs._of_staff(after, number)
    return bool(notes) and all(n.find("rest") is not None for n in notes) \
        and after.find("attributes/measure-style/multiple-rest") is None


def is_counted(tokens: Sequence[dict], sign: dict, match: dict | None) -> bool:
    """The two-bar sign the detector boxed (`sign`) is the page's one-bar
    sign: its ink matches one (`MATCH`), no upright line crosses the staff
    in the box's middle (`UPRIGHT`: a two-bar sign stands on the barline
    between its bars), nothing else is on the staff in the bar (`EXTRA`),
    and the detector saw nothing else in the bar (`OTHER`), another
    two-bar sign included."""
    if match is None or match["score"] < MATCH or match["upright"] >= UPRIGHT \
            or match["extra"] > EXTRA:
        return False
    return not any(t is not sign and _family(t) in _OTHER and witness._confidence(t) >= OTHER
                   for t in tokens)


def called_rests(tree: ET.ElementTree, spans: Sequence, pages: Mapping[int, tuple[dict, np.ndarray]]
                 ) -> tuple[list[tuple[int, int]], list[dict]]:
    """Each bar written as a rest because the detector called its bar-repeat
    sign a rest of several bars, written out as the bar before it, and the bars
    of signs behind it, which are copies of that rest, with it.

    The sign is told from a rest by its slanting stroke
    (`repeat_shape.slashed`).  One-staff parts, where the bar before holds
    notes and nothing but the sign was seen in the bar.  Returns the bars
    written, (staff from 0, measure index), and the fields of the doubts that
    say so."""
    staves = witness._staves(tree)
    if not staves or len(staves) != len(tree.getroot().findall("part")):
        return [], []
    done: list[tuple[int, int]] = []
    said: list[dict] = []
    for span in spans:
        if span.page not in pages:
            continue
        reading, gray = pages[span.page]
        printed = witness.printed_bars(staves[0][0], span.first_measure, span.measures)
        bars = witness.tokens_by_bar(reading, len(staves), printed, witness.staves_on(staves, span))
        for (row, index), tokens in sorted((bars or {}).items()):
            part, number = staves[row]
            measures = part.findall("measure")
            kept = [t for t in tokens if "box" in t and witness._real(t) >= witness.REAL
                    and _family(t) in (*_OTHER, "mRpt")]
            if (row, index) in done or index <= span.first_measure or not _rests_only(measures[index], number) \
                    or not kept or any(_family(t) != "multiRest" for t in kept) \
                    or rest_counts.no_slash(kept, reading, gray):
                continue
            source = repeat_signs._of_staff(measures[index - 1], number)
            if not any(n.find("rest") is None for n in source):
                continue
            run = [index]
            while (row, run[-1] + 1) in bars and _rests_only(measures[run[-1] + 1], number):
                seen = [t for t in bars[row, run[-1] + 1] if "box" in t and witness._real(t) >= witness.REAL
                        and _family(t) in (*_OTHER, "mRpt")]
                if not seen or any(_family(t) not in ("mRpt", "multiRpt") for t in seen):
                    break
                run.append(run[-1] + 1)
            if _rest_after(measures, run[-1], number):
                continue
            for k in run:
                repeat_signs._copy_bar(measures[k], measures[index - 1])
                done.append((row, k))
            named = [measures[k].get("number") for k in run]
            said.append({
                "kind": "written-as-printed", "page": span.page, "part": part.get("id"), "measure": index,
                "number": named[0], "resolved": SIGN_NOT_REST,
                "detail": f"the sign in bar {named[0]} was read as a rest; it is the bar-repeat sign by its slanting "
                          f"stroke, so the bar is the bar before it (bar {measures[index - 1].get('number')}) again"
                          + (f", and so are the bars of signs behind it, up to bar {named[-1]}" if run[1:] else ""),
                "suggestions": []})
    return done, said


def _rests_only(measure: ET.Element, number: int) -> bool:
    notes = repeat_signs._of_staff(measure, number)
    return bool(notes) and all(n.find("rest") is not None for n in notes) \
        and measure.find("attributes/measure-style/multiple-rest") is None


def counted(tree: ET.ElementTree, spans: Sequence, pages: Mapping[int, tuple[dict, np.ndarray]],
            doubts: list) -> tuple[list[tuple[int, int]], list[dict]]:
    """Each bar an open `two-bar-repeat` doubt names whose sign is the page's
    one-bar sign (`is_counted`): on real parts a run of one-bar signs is
    often counted with a number over each (2, 3, 4 ... or 4, 8), and the
    detector calls such a sign a two-bar sign (77 of 98 such boxes on the
    backup set's real scans; `NOTES.md`, "The scan campaign, round s5").

    Copisteria writes the bar before into such a bar, as for a one-bar sign;
    where the file holds exactly that, nothing is written; where the bar is
    empty it is written out as `fill` does.  Either way the bar is one of
    the bars written out from a sign (returned, (staff from 0, measure
    index), to be marked and followed like them) and its doubt is resolved.
    A bar holding anything else keeps its doubt.  One-staff parts, and only
    where the bar before holds notes and the bar after is not a rest still
    waiting for its count (`_rest_after`).  Also returns what was looked at
    in each bar a doubt names (for measuring)."""
    staves = witness._staves(tree)
    if not staves or len(staves) != len(tree.getroot().findall("part")):
        return [], []
    shapes = templates(pages)
    done: list[tuple[int, int]] = []
    looked: list[dict] = []
    for span in spans:
        if span.page not in pages:
            continue
        reading, gray = pages[span.page]
        printed = witness.printed_bars(staves[0][0], span.first_measure, span.measures)
        bars = witness.tokens_by_bar(reading, len(staves), printed, witness.staves_on(staves, span))
        if not bars:
            continue
        for doubt in doubts:
            if doubt.kind != TWO or doubt.resolved or doubt.page != span.page \
                    or doubt.measure is None:
                continue
            row = next((r for r, (part, _n) in enumerate(staves)
                        if part.get("id") == doubt.part), None)
            if row is None or (row, doubt.measure) not in bars:
                continue
            tokens = bars[(row, doubt.measure)]
            signs = [t for t in tokens if witness._detected(t) == "multiRpt" and "box" in t
                     and witness._real(t) >= witness.REAL]
            if len(signs) != 1:
                continue
            part, number = staves[row]
            measures = part.findall("measure")
            measure = measures[doubt.measure]
            if measure.find("attributes/measure-style/multiple-rest") is not None:
                continue
            source = repeat_signs.before(measures, number, doubt.measure, span.first_measure)
            if source is None:
                continue
            was = repeat_signs._of_staff(measures[source], number)
            if not any(n.find("rest") is None for n in was):
                continue
            here = repeat_signs._of_staff(measure, number)
            if here and repeat_signs._shape(here) != repeat_signs._shape(was):
                continue
            match = at_box(reading, gray, signs[0]["box"], shapes.get(span.page, ()))
            learnt = is_counted(tokens, signs[0], match)
            where = rest_counts.staff_of(reading, signs[0]["box"])
            sign = learnt or by_shape(reading, gray, tokens) or where is not None and one_bar(
                gray, signs[0]["box"], where[0], where[0] + 4 * where[1])
            closes = _rest_after(measures, doubt.measure, number)
            looked.append({"page": span.page, "measure": doubt.measure,
                           "number": measure.get("number"), "sign": sign and not closes,
                           "shape": sign and not learnt,
                           "empty": not here, **({"rest_after": True} if closes else {}),
                           **({k: (round(v, 3) if isinstance(v, float) else v)
                               for k, v in match.items()} if match else {})})
            if not sign or closes:
                continue
            if not here:
                repeat_signs._copy_bar(measure, measures[source])
            done.append((row, doubt.measure))
            doubt.detail += (
                "; but the ink in this bar is the one-bar repeat sign"
                + (" as this page prints it elsewhere" if learnt else " by its shape")
                + ", inside one bar with no barline through it: the number over it "
                "counts the bars of a run of one-bar signs, so the bar is the bar before it "
                f"(bar {measures[source].get('number')}) again"
                + ("" if here else ", written out"))
            doubt.suggestions = []
            doubt.resolved = COUNTED
    return done, looked


def fill(tree: ET.ElementTree, spans: Sequence, pages: Mapping[int, tuple[dict, np.ndarray]],
         doubts: list) -> tuple[list[tuple[int, int]], list[dict]]:
    """Write out each bar an open `repeat-sign-unread` doubt names where its
    ink is the page's own sign (`is_sign`), as the bar before it on its page
    (`repeat_signs._copy_bar`); its doubt is resolved.  One-staff parts, and
    only where the bar before holds notes (`repeat_signs.fill` asks the same).
    Returns the bars written, (staff from 0, measure index), and what was
    looked at in each bar a doubt names (for measuring)."""
    staves = witness._staves(tree)
    if not staves or len(staves) != len(tree.getroot().findall("part")):
        return [], []
    shapes = templates(pages)
    filled: list[tuple[int, int]] = []
    looked: list[dict] = []
    for span in spans:
        if span.page not in pages:
            continue
        reading, gray = pages[span.page]
        printed = witness.printed_bars(staves[0][0], span.first_measure, span.measures)
        bars = witness.tokens_by_bar(reading, len(staves), printed, witness.staves_on(staves, span))
        if not bars:
            continue
        for doubt in doubts:
            if doubt.kind != KIND or doubt.resolved or doubt.page != span.page \
                    or doubt.measure is None:
                continue
            row = next((r for r, (part, _n) in enumerate(staves)
                        if part.get("id") == doubt.part), None)
            if row is None or (row, doubt.measure) not in bars:
                continue
            part, number = staves[row]
            measures = part.findall("measure")
            measure = measures[doubt.measure]
            if repeat_signs._of_staff(measure, number) or \
                    measure.find("attributes/measure-style/multiple-rest") is not None:
                continue
            source = repeat_signs.before(measures, number, doubt.measure, span.first_measure)
            if source is None or not any(n.find("rest") is None
                                         for n in repeat_signs._of_staff(measures[source], number)):
                continue
            tokens = bars[(row, doubt.measure)]
            match = seen(reading, gray, tokens, shapes.get(span.page, ()))
            learnt = is_sign(tokens, match)
            sign = learnt or by_shape(reading, gray, tokens, bool(shapes.get(span.page)))
            closes = _rest_after(measures, doubt.measure, number)
            looked.append({"page": span.page, "measure": doubt.measure,
                           "number": measure.get("number"), "sign": sign and not closes,
                           "shape": sign and not learnt,
                           **({"rest_after": True} if closes else {}),
                           **({k: round(v, 3) for k, v in match.items()} if match else {})})
            sign = sign and not closes
            if not sign:
                continue
            repeat_signs._copy_bar(measure, measures[source])
            filled.append((row, doubt.measure))
            doubt.detail += (f"; the ink in this bar is the bar-repeat sign "
                             + ("as this page prints it elsewhere" if learnt
                                else "by its shape, a stroke with a dot either side")
                             + f", so it is written out as the bar before it "
                             f"(bar {measures[source].get('number')}) again")
            doubt.resolved = ("written out as the bar before: the bar holds the bar-repeat sign "
                              + ("as the original prints it elsewhere" if learnt else "by its shape"))
    return filled, looked
