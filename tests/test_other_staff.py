"""Notes under beams that go from one staff to the other, which the first engine
measured from the staff the beam began on."""

from types import SimpleNamespace
from xml.etree import ElementTree as ET

from sheeets import other_staff

SPACE = 10.0
TOPS = (100.0, 210.0)       # two staves, 22 steps from middle line to middle line


def _token(cls, box=None, pos=None, sure=1.0):
    token = {"cls": {"v": cls, "p": 1.0, "det": cls}, "real": {"p": 1.0}}
    if box:
        token["box"] = box
    if pos is not None:
        token["pos"] = {"v": pos, "p": sure}
    return token


def _head(x, staff, place, given, sure=1.0):
    middle = TOPS[staff] + 2 * SPACE - place * SPACE / 2
    return _token("note_eighth", [x, middle - 4, x + 12, middle + 4], given, sure)


def _bar(staff):
    token = _token("measure", [50.0, TOPS[staff], 400.0, TOPS[staff] + 4 * SPACE])
    return {**token, "clef": {"v": "G2" if not staff else "F4", "p": 1.0},
            "key": {"v": 0, "p": 1.0}, "time": {"v": "2/4", "p": 1.0}}


def _reading(upper, lower, signs=()):
    tokens = [_bar(0), *upper, _bar(1), *lower, *signs]
    return {"staves": 2, "systems": 1, "tokens": {str(k): t for k, t in enumerate(tokens)}}


def _note(pitch, staff, voice="1", chord=False):
    return (f"<note>{'<chord/>' if chord else ''}<pitch><step>{pitch[0]}</step><octave>{pitch[1:]}</octave></pitch>"
            f"<duration>1</duration><voice>{voice}</voice><type>eighth</type><staff>{staff}</staff></note>")


def _file(notes, fifths=-3):
    return ET.ElementTree(ET.fromstring(
        "<score-partwise><part-list><score-part id='P1'/></part-list><part id='P1'><measure number='1'>"
        f"<attributes><divisions>2</divisions><key><fifths>{fifths}</fifths></key><time><beats>2</beats>"
        "<beat-type>4</beat-type></time><staves>2</staves><clef number='1'><sign>G</sign><line>2</line></clef>"
        "<clef number='2'><sign>F</sign><line>4</line></clef></attributes>" + "".join(notes)
        + "</measure></part></score-partwise>"))


def _written(tree):
    return [(n.findtext("pitch/step") + {None: "", "-1": "b", "1": "#", "0": ""}[n.findtext("pitch/alter")]
             + n.findtext("pitch/octave"), n.findtext("staff")) for n in tree.iter("note")]


SPAN = SimpleNamespace(page=1, first_measure=0, measures=1, parts=1)


def _mend(reading, tree, monkeypatch):
    """The bar's tokens lined up by staff, as `witness.tokens_by_bar` does."""
    mended = other_staff.measured(reading)
    rows, row = {}, -1
    for token in mended["tokens"].values():
        if token["cls"]["v"] == "measure":
            row += 1
        else:
            rows.setdefault((row, 0), []).append(token)
    monkeypatch.setattr(other_staff.witness, "tokens_by_bar", lambda *_a: rows)
    return other_staff.as_printed(tree, [SPAN], {1: mended})


def test_a_chord_of_the_lower_staff_is_written_where_its_heads_stand(monkeypatch):
    """Eb3 came back 21 steps under the treble staff's middle line, on the bass
    staff, and the Bb3 of its chord on the treble staff (2027-01-01)."""
    reading = _reading([_head(100, 0, -8, -8), _head(150, 1, 5, -17)], [_head(150, 1, 1, -21)])
    tree = _file([_note("B3", 1), _note("F2", 1), "<backup><duration>2</duration></backup>",
                  "<forward><duration>1</duration></forward>", _note("D0", 2, "5")])
    found = _mend(reading, tree, monkeypatch)
    assert _written(tree) == [("Bb3", "1"), ("Bb3", "2"), ("Eb3", "2")]
    assert [d["resolved"] for d in found] == ["written where the heads stand"]


def test_the_accidental_before_a_moved_head_is_its_own(monkeypatch):
    head = _head(150, 1, 4, -18)
    x1, y1, x2, y2 = head["box"]
    natural = _token("accid_natural", [x1 - 12, y1 - 8, x1 - 4, y2 + 8])
    tree = _file([_note("E2", 1)])
    _mend(_reading([head], [], [natural]), tree, monkeypatch)
    assert _written(tree) == [("A3", "2")] and tree.find(".//accidental").text == "natural"


def test_a_low_note_on_its_own_ledger_lines_stays(monkeypatch):
    reading = _reading([_head(100, 0, -10, -10)], [_head(150, 1, 1, 1)])
    assert other_staff.measured(reading) is reading


def test_heads_that_cannot_be_told_apart_are_said_and_left(monkeypatch):
    """Two heads of one chord given one height, of which the engine wrote one."""
    reading = _reading([], [_head(150, 1, 1, -24), _head(150, 1, 5, -24)])
    tree = _file([_note("A-1", 2, "5")])
    found = _mend(reading, tree, monkeypatch)
    assert _written(tree) == [("A-1", "2")]
    assert [(d["kind"], d["resolved"]) for d in found] == [("detections-differ", "")]


def test_a_bar_of_such_beams_is_laid_out_from_its_columns(monkeypatch):
    """Upper note, lower chord, upper note, lower chord, each an eighth: the
    lower staff's second chord stood at the upper staff's second note, and
    a head of the first was not written (2027-01-01)."""
    upper = [_head(100, 0, -7, -7), _head(200, 0, -7, -7)]
    lower = [_head(150, 1, 1, -21), _head(150, 1, 5, -17), _head(250, 1, 1, -24), _head(250, 1, 5, -24)]
    beams = [_token("beam", [105, 160, 156, 170]), _token("beam", [205, 160, 256, 170])]
    for token in (*upper, *lower):
        token["dots"] = {"v": 0}
        token["stem"] = "down" if token in upper else "up"
    tree = _file([_note("B3", 1), _note("B3", 1), "<backup><duration>2</duration></backup>",
                  "<direction><direction-type><words>x</words></direction-type></direction>",
                  _note("D0", 2, "5"), _note("F0", 2, "5", chord=True), _note("A-1", 2, "5")])
    _mend(_reading([*upper, *beams], lower), tree, monkeypatch)
    assert _written(tree) == [("Bb3", "1"), ("Eb3", "2"), ("Bb3", "2"), ("Bb3", "1"), ("Eb3", "2"), ("Bb3", "2")]
    notes = tree.findall(".//note")
    assert [n.find("chord") is not None for n in notes] == [False, False, True, False, False, True]
    assert [n.findtext("beam") for n in notes] == ["begin", "end", None, "begin", "end", None]
    assert tree.find(".//backup") is None and len(tree.findall(".//direction")) == 1


def test_a_bar_with_a_rest_in_it_is_not_laid_out(monkeypatch):
    rest = {**_token("rest_eighth", [200.0, 110.0, 210.0, 130.0]), "pos": {"v": 0, "p": 1.0}}
    reading = _reading([_head(100, 0, -8, -8), rest], [_head(150, 1, 1, -21)])
    tree = _file([_note("B3", 1), "<backup><duration>1</duration></backup>", _note("D0", 2, "5")])
    _mend(reading, tree, monkeypatch)
    assert _written(tree) == [("Bb3", "1"), ("Eb3", "2")] and tree.find(".//backup") is not None
