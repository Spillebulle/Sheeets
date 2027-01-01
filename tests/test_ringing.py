"""Curves from a note to nothing on a scan (`ringing`): let ring."""

from xml.etree import ElementTree as ET

from sheeets import ringing
from sheeets.transcribe import PageRead

TOP, SPACE, LEFT, BAR = 100.0, 16.0, 100.0, 400.0
NOTE = ("<note><unpitched><display-step>C</display-step><display-octave>5</display-octave></unpitched>"
        "<duration>2</duration><voice>1</voice><type>half</type></note>")
REST = "<note><rest/><duration>2</duration><voice>1</voice><type>half</type></note>"


def _token(kind, x, wide=20.0):
    return {"cls": {"v": kind, "det": kind}, "real": {"p": 1.0, "det": 1.0}, "grace": {"v": "none"},
            "pos": {"v": 1}, "box": [x, TOP + 24, x + wide, TOP + 40]}


def _run(*bars, curve, tied=False, drawn=()):
    """Each bar a string of "n" and "r", a half each; `curve` from and to, in
    pixels from the first bar's left.  Returns (bar, notes let ring) and the doubts."""
    body, tokens = "", []
    for k, bar in enumerate(bars):
        left = LEFT + k * BAR
        body += f'<measure number="{k + 1}">' + "".join(NOTE if sign == "n" else REST for sign in bar) + "</measure>"
        tokens.append({"cls": {"v": "measure", "det": "measure"}, "real": {"p": 1.0},
                       "clef": {"v": "perc" if not k else None}, "box": [left, TOP, left + BAR, TOP + 4 * SPACE]})
        tokens += [_token("note_half" if sign == "n" else "rest_half", left + 60 + 180 * n) for n, sign in enumerate(bar)]
        tokens.append({**_token("barLine_single", left + BAR - 2), "box": [left + BAR - 2, TOP, left + BAR + 2, TOP + 64]})
    tree = ET.ElementTree(ET.fromstring('<score-partwise><part-list><score-part id="P1"/></part-list><part id="P1">'
                                        + body + "</part></score-partwise>"))
    if tied:
        ET.SubElement(ET.SubElement(next(tree.iter("note")), "notations"), "tied", {"type": "start"})
    reading = {"tokens": {str(i): t for i, t in enumerate(tokens)}, "staves": 1, "systems": 1}
    seen = {1: [("curve", [LEFT + curve[0], TOP + 50, LEFT + curve[1], TOP + 66])]}
    doubts = ringing.as_printed(tree, [PageRead(page=1, first_measure=0, measures=len(bars), parts=1)],
                                {1: reading}, seen, drawn)
    return [m.get("number") for m in tree.iter("measure") for t in m.iter("tied") if t.get("type") == "let-ring"], doubts


def test_a_curve_over_the_rest_after_a_note_lets_it_ring():
    """18 of 18 such curves on one page were lost, and nothing said so (2027-01-01)."""
    found, doubts = _run("nr", "nn", curve=(70, 235))
    assert found == ["1"] and doubts[0]["resolved"] == ringing.RINGS


def test_a_curve_to_another_note_or_past_one_is_no_let_ring():
    assert _run("nn", "nn", curve=(70, 235))[0] == []
    assert _run("nr", "nn", curve=(70, 455))[0] == []                   # over the rest to the next bar's note


def test_a_curve_over_the_barline_lets_ring_only_into_a_bar_of_rest():
    assert _run("nn", "r", curve=(250, 415))[0] == ["1"]
    assert _run("nn", "rn", curve=(250, 415))[0] == []
    assert _run("nn", curve=(250, 395))[0] == []                        # the line's end: a tie to the next line


def test_a_tied_note_and_a_drawn_page_are_left():
    assert _run("nr", curve=(70, 235), tied=True)[0] == []
    assert _run("nr", curve=(70, 235), drawn=[1])[0] == []


def test_a_curve_that_begins_at_no_head_is_not_taken():
    assert _run("rr", "nr", curve=(70, 235))[0] == []
    assert _run("nr", curve=(130, 235))[0] == []


def _stroke(line, kind, head="x", length="quarter", name=None):
    words = (f'<direction id="text-instrument-1"><direction-type><words>{name}</words></direction-type></direction>'
             if name else "")
    return (f'{words}<note><unpitched><display-step>{line}</display-step><display-octave>4</display-octave>'
            f'</unpitched><duration>1</duration><tie type="{kind}"/><voice>1</voice><type>{length}</type>'
            f'<notehead>{head}</notehead><notations><tied type="{kind}"/></notations></note>')


def _tied(one, two):
    from sheeets import ringing
    tree = ET.ElementTree(ET.fromstring(f'<score-partwise><part id="P1"><measure number="10">{one}{two}'
                                        '</measure></part></score-partwise>'))
    found = ringing.no_ties(tree)
    notes = tree.getroot().findall("part/measure/note")
    return [(f["number"], bool(f["resolved"])) for f in found], \
        [[t.get("type") for t in n.findall("notations/tied")] for n in notes]


def test_a_crash_let_ring_over_a_hi_hat_is_not_tied_to_it():
    """Both are crosses on one line: only the two names say they are two."""
    assert _tied(_stroke("F", "start", name="Cr."), _stroke("F", "stop", name="Hi-Hat")) == \
        ([("10", True)], [["let-ring"], []])
    assert _tied(_stroke("F", "start"), _stroke("F", "stop", name="Hi-Hat"))[0] == []


def test_strokes_on_two_lines_are_not_tied():
    assert _tied(_stroke("F", "start"), _stroke("D", "stop"))[1] == [["let-ring"], []]


def test_a_hollow_cross_tied_to_a_black_one_is_one_cymbal():
    """A half note's cross is drawn in a circle or as a diamond: 42 such ties
    on the owner's pieces; and a roll's diamond may be a quarter."""
    assert _tied(_stroke("F", "start", "circle-x", "half"), _stroke("F", "stop"))[0] == []
    assert _tied(_stroke("F", "start", "diamond"), _stroke("F", "stop"))[0] == []
