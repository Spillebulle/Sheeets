"""Every bar the detector of copisteria sees between two barlines is a bar of its reading.

Its front end divides a line into bars by the barlines, after measuring where
the staff begins and ends in the ink.  Three things lose a barline that was
seen.  The music either side of it is then read as one bar -- two bars of notes
in one, or the one written over the other with notes gone -- and every bar
number after it is one too low (2027-01-02: 1 bar in 90 on 56 scans):

* the staff's lines are pale at one end, so the staff ends where they get
  darker, and the barlines outside are not looked at (`reach`);
* a barline it is less than 85 % sure of is refused where the print is too
  pale for a stroke over the staff's whole height, although a bar's own box
  ends there (`seen_lines`);
* the first or last bar of a line in which no note or rest was seen is joined
  to the one beside it.  That is for the staff lines' run into a margin and a
  signature that warns of the next line, but it took every bar whose rest or
  repeat sign was not seen (`_room`).  Kept, it is an empty bar, and the steps
  after look at the picture for what it holds.

`patch` wraps the function.  Loaded by `copisteria-safe.py`, before copisteria
runs, like `one_staff`.  Bars are added on lines of one staff only: on a system
of several the staves check each other.
"""

from __future__ import annotations

#: How sure the detector is of a bar's box (`BOX`), of one whose ends are taken
#: for a barline's witness (`EDGE`), of a barline with such a witness (`LINE`),
#: of one that closes a bar (`ENDS`; a faint one will do where the staff itself
#: ends and the line is in the picture: a double line on pale print was 0.15), and of one that needs none (`FIRM`, which
#: is copisteria's own).
BOX, EDGE, LINE, ENDS, FIRM = 0.6, 0.9, 0.3, 0.5, 0.85
#: How dark an unbroken barline is at the least, of the staff lines' own dark.
PALE = 0.1
#: So near, in staff spaces, a barline and the end of a box are one thing.
AT = 1.0
#: A barline is as tall as the staff, four spaces.  The ticks that end a long
#: rest's thick line are two, and were called barlines where that line was worn
#: away between them.
TALL = 3.2
#: The least sure a barline may be where the picture shows it, and its height
#: then (2027-01-02: at 0.05 to 0.26 five on 56 scans, each printed).
HINT, WHOLE = 0.05, 3.6
#: What may be another sign, for a stroke inside it: a repeat sign written by
#: hand is seen faintly, its slash as a sure barline.
MAYBE = 0.1
#: A staff found this much too short, in spaces, is made longer; less is how
#: it was measured.
SHORT = 2.0
#: No bar is narrower than this many spaces (copisteria's own measure).
NARROW = 2.0
#: A bar nothing was seen in has this much white: a rest or a sign stands in
#: the middle of its bar.
EMPTY = 4.0
#: The middle of a clef stands this near the line that opens its staff.
OPENS = 4.0
#: How sure of a bar's or a long rest that is alone between two barlines, where
#: there is white for it: at 0.31 and 0.32 three of them were joined to the bar
#: before, whose line has no barline at its end or a faint one.
REST = 0.25
#: What stands at the head of a bar and is no music, and what a stroke inside
#: is no barline of: the percussion clef's two bars, a repeat sign's slashes.
HEAD = ("clef", "keySig", "meterSig")
OTHER = (*HEAD, "mRpt", "multiRpt")
MUSIC = ("note", "rest", "mRest", "multiRest", "mRpt", "multiRpt")


def boxes(syms: list, staff) -> list[tuple[tuple, float]]:
    """(box, how sure) of each bar the detector drew on a staff."""
    return [(tuple(syms[i].box), syms[i].p) for i in staff.bars if not syms[i].synthetic]


def _level(sym, staff) -> bool:
    return staff.y0 - staff.sp <= sym.cy <= staff.y1 + staff.sp


def stroke(grey, box, staff) -> bool:
    """Whether one upright line stands in a box from the staff's top line to
    its bottom line, however pale.

    Copisteria asks for ink as dark as the notes' over nine tenths of the
    height.  A thin double barline on a pale print has none, and the two bars
    beside it were one.  Here every row between the staff lines has only to be
    darker in the line's column than the paper beside it, by a tenth of what
    the staff's own lines are."""
    import numpy as np

    sp = staff.sp
    x0, x1 = max(0, int(box[0] - 0.3 * sp)), int(box[2] + 0.3 * sp) + 1
    y0, y1 = max(0, int(staff.y0 - 0.5 * sp)), int(staff.y1 + 0.5 * sp) + 1
    piece = np.asarray(grey[y0:y1, x0:x1], dtype=float)
    if piece.shape[0] < 4 * sp or piece.shape[1] < 3:
        return False
    paper = np.percentile(piece, 80)
    black = paper - np.percentile(piece, 2)
    dark = paper - np.median(piece, axis=1)          # the rows a staff line runs in
    rows = dark < 0.3 * max(black, 1.0)
    rows[:int(0.6 * sp)] = rows[-int(0.6 * sp):] = False
    if rows.sum() < 1.5 * sp or black < 20:
        return False
    there = paper - piece[rows] >= max(PALE * black, 8.0)
    near = there.copy()                              # a page leans: a pixel to either side will do
    near[:, 1:] |= there[:, :-1]
    near[:, :-1] |= there[:, 1:]
    return bool(near.mean(axis=0).max() >= 0.95)


def seen_lines(syms: list, staff, seen: list, grey=None) -> list[tuple[float, float]]:
    """(x, how sure) of the barlines on a staff that are no stroke of another
    sign, and that are sure, or stand where a bar's sure box begins or ends, or
    are an unbroken line in the picture (`stroke`)."""
    others = [s.box for s in syms if s.fam in OTHER and s.p >= MAYBE and _level(s, staff)]
    edges = [x for box, p in seen if p >= EDGE for x in (box[0], box[2])]
    heads = [s.box for s in syms if s.fam == "note" and s.p >= MAYBE]

    def faint(s) -> bool:
        """Hardly seen, but as tall as the staff, unbroken in the picture, and
        no note's stem."""
        return grey is not None and s.p >= HINT and s.box[3] - s.box[1] >= WHOLE * staff.sp \
            and not any(box[0] - 0.5 * staff.sp <= s.cx <= box[2] + 0.5 * staff.sp
                        and box[3] >= staff.y0 - 4 * staff.sp and box[1] <= staff.y1 + 4 * staff.sp for box in heads) \
            and stroke(grey, s.box, staff)

    return sorted((s.cx, s.p) for s in syms if s.fam == "barLine" and _level(s, staff)
                  and s.box[3] - s.box[1] >= TALL * staff.sp
                  and (s.p >= FIRM or s.p >= LINE and (any(abs(s.cx - x) <= AT * staff.sp for x in edges)
                                                    or grey is not None and stroke(grey, s.box, staff))
                       or faint(s))
                  and not any(box[0] <= s.cx <= box[2] for box in others))


def reach(syms: list, staff, staves: list, seen: list, grey=None) -> None:
    """The staff from its clef or its first sure bar to its last barline, where
    its lines were found much shorter, in place.  Not across another staff at
    its height (two pages side by side on one sheet)."""
    beside = [s for s in staves if s is not staff and min(s.y1, staff.y1) - max(s.y0, staff.y0) > 0]
    low = max([s.x1 for s in beside if s.x1 <= staff.x0 + staff.sp], default=float("-inf"))
    high = min([s.x0 for s in beside if s.x0 >= staff.x1 - staff.sp], default=float("inf"))
    starts = [*(box[0] for box, p in seen if p >= BOX),
              *(s.box[0] for s in syms if s.fam == "clef" and s.p >= FIRM and _level(s, staff))]
    ends = [*(box[2] for box, p in seen if p >= BOX), *(x for x, _p in seen_lines(syms, staff, seen, grey))]
    left = min((x for x in starts if x > low), default=staff.x0)
    right = max((x for x in ends if x < high), default=staff.x1)
    if left < staff.x0 - SHORT * staff.sp:
        staff.x0 = left
    if right > staff.x1 + SHORT * staff.sp:
        staff.x1 = right


def _room(syms: list, staff, left: float, right: float) -> bool:
    """Whether there is white for a rest or a sign between two barlines, after
    what stands at the head of the bar.  Before the line that opens the staff,
    which the clef stands behind, is its name and no bar."""
    head = [s for s in syms if s.fam in HEAD and s.p >= LINE and _level(s, staff)]
    if any(s.fam == "clef" and right <= s.cx <= right + OPENS * staff.sp for s in head) \
            and left <= staff.x0 + staff.sp and not any(s.fam == "clef" and left <= s.cx <= right for s in head):
        return False
    return right - max([left, *(s.box[2] for s in head if left <= s.cx <= right)]) >= EMPTY * staff.sp


def _after_rest(syms: list, staff, grey) -> list[float]:
    """The barlines the detector did not see between a long rest and music.

    A rest of many bars is alone in its bar.  Where a note, a rest or another
    of them stands beside it with no barline between, the picture has one: a
    percussion clef before it hid it from the detector (2027-01-02: two scans).
    The clef's own two strokes are two spaces tall, a barline is four.  Only
    where there is one such line; a stem has its note's head on it."""
    if grey is None:
        return []
    sp = staff.sp
    long = [s for s in syms if s.cls == "multiRest" and s.p >= EDGE and _level(s, staff)]
    music = [s for s in syms if s.fam in MUSIC and s.p >= ENDS
             and staff.y0 - 4 * sp <= s.cy <= staff.y1 + 4 * sp]
    lines = [s.cx for s in syms if s.fam == "barLine" and s.p >= LINE and _level(s, staff)]
    out: list[float] = []
    for rest in long:
        for side in (1, -1):
            edge = rest.box[2] if side > 0 else rest.box[0]
            near = [s.box[0] if side > 0 else s.box[2] for s in music
                    if s is not rest and side * (s.cx - rest.cx) > 0 and not rest.box[0] <= s.cx <= rest.box[2]]
            if not near:
                continue
            other = min(near, key=lambda x: abs(x - edge))
            a, b = sorted((edge + side * 0.4 * sp, other - side * 0.8 * sp))    # clear of its stem
            if b - a < sp or any(a - sp <= x <= b + sp for x in lines):
                continue
            step = max(1, int(0.1 * sp))
            there = [x for x in range(int(a), int(b), step) if stroke(grey, (x - 0.2 * sp, 0, x + 0.2 * sp, 0), staff)]
            if there and there[-1] - there[0] <= 1.5 * sp:
                out.append((there[0] + there[-1]) / 2)
    return out


def missed(syms: list, staff, seen: list, grey=None) -> list[float]:
    """The barlines inside the staff's bars as they stand."""
    music = [s.cx for s in syms if s.fam in MUSIC and s.p >= 0.4
             and staff.y0 - 4 * staff.sp <= s.cy <= staff.y1 + 4 * staff.sp]
    strokes = sorted([*seen_lines(syms, staff, seen, grey), *((x, FIRM) for x in _after_rest(syms, staff, grey))])
    shuts = [(s.box[0], s.box[2], s.p, s.box) for s in syms if s.fam == "barLine" and _level(s, staff)]
    heads = [s.box for s in syms if s.fam in HEAD and s.p >= LINE and _level(s, staff)]
    rests = [s.cx for s in syms if s.cls in ("mRest_measure", "multiRest") and s.p >= REST and _level(s, staff)
             and not any(box[0] <= s.cx <= box[2] for box in heads)]
    out: list[float] = []
    for i in staff.bars:
        left, _top, right, _bottom = syms[i].box
        last = i == staff.bars[-1]
        at = [left]
        for x, _p in strokes:
            if x - at[-1] >= NARROW * staff.sp and right - x >= NARROW * staff.sp:
                at.append(x)
        # a stretch that is no bar goes with the one before it, or at the head of the line the one after
        begun = False
        for a, b in zip(at, [*at[1:], right]):
            bar = any(a <= x <= b for x in music) \
                or b - a >= EMPTY * staff.sp and any(a + staff.sp <= x <= b - staff.sp for x in rests) \
                or _room(syms, staff, a, b) \
                and any(x0 - AT * staff.sp <= b <= x1 + AT * staff.sp
                        and (p >= ENDS or last and b == right and p >= MAYBE
                             and (grey is None or stroke(grey, box, staff))) for x0, x1, p, box in shuts)
            if bar and begun:
                out.append(a)
            begun = begun or bar
    return out


def cut(front, syms: list, staff, at: list[float]) -> None:
    """The staff's bars with those cut in two that one of `at` stands in."""
    bars: list[int] = []
    for i in staff.bars:
        left, top, right, bottom = syms[i].box
        xs = [left, *(x for x in at if left < x < right), right]
        if len(xs) == 2:
            bars.append(i)
            continue
        for a, b in zip(xs, xs[1:]):
            made = front.Sym(i=len(syms), cls="measure", post={front.CLS_ID["measure"]: 1.0}, p=0.0, n=0,
                             box=(a, top, b, bottom), synthetic=True)
            syms.append(made)
            bars.append(made.i)
    staff.bars = bars


def patch(front) -> None:
    """Have copisteria's `front` divide its lines so."""
    segment, unframe = front._segment, front.unframe
    page = [None]            # the grey picture: the bar step itself is given only what is ink

    def _unframe(picture, *more, **named):
        page[0] = unframe(picture, *more, **named)
        return page[0]

    def _segment(syms, staves, system, gray):
        here = [staves[k] for k in system.staves]
        seen = [boxes(syms, staff) for staff in here]
        for staff, own in zip(here, seen):
            reach(syms, staff, staves, own, page[0])
        segment(syms, staves, system, gray)
        if len(here) == 1:
            found = missed(syms, here[0], seen[0], page[0])
            if found:
                cut(front, syms, here[0], found)

    front._segment, front.unframe = _segment, _unframe
