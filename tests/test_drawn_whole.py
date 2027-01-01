"""A bar the drawing contradicts, written as it is drawn (`drawn_whole`).

The page is `test_confirm`'s.  What the rule did to a real part and to 110
engraved pieces with a key is in `NOTES.md`, "The bars a drawn page draws,
written whole".
"""

from dataclasses import replace

from test_confirm import FOURS, KNOWN, LEFT, MIXED, TOP, WIDE, Drawn, fours, held, known, mixed, score

from sheeets import confirm, drawn_whole
from sheeets.transcribe import PageRead


def a_page():
    out = Drawn()
    out.staff_of(mixed, fours, known)
    out.staff_of(known, known, known)
    out.staff_of(fours, mixed, known)
    return out


def a_file(rests=0, **other):
    bars = [MIXED, FOURS, KNOWN, KNOWN, KNOWN, KNOWN, FOURS, MIXED, KNOWN]
    for at, bar in other.items():
        bars[int(at[1:])] = bar
    return score(*bars, *[[(None, "whole", {})]] * rests)


def write(page, tree):
    bars = len(tree.getroot().find("part").findall("measure"))
    return drawn_whole.as_drawn(tree, [PageRead(page=1, first_measure=0, measures=bars, parts=1)],
                                {1: page.layer}, {1: page.boxes})


def pitches(tree, index):
    notes = tree.getroot().findall("part/measure")[index].findall("note")
    return [(n.findtext("pitch/step"), n.findtext("pitch/octave"), n.findtext("type")) for n in notes]


def test_a_bar_that_has_other_notes_than_the_page_is_written_as_drawn():
    page, tree = a_page(), a_file(b1=[("G4", "quarter", {}), ("A4", "quarter", {}), ("D5", "half", {})])
    found = write(page, tree)
    assert pitches(tree, 1) == [("G", "4", "quarter"), ("A", "4", "quarter"), ("B", "4", "quarter"),
                                ("C", "5", "quarter")]
    assert [d["measure"] for d in found] == [1] and found[0]["resolved"]
    assert "The reading held" in found[0]["detail"]            # what was there is not lost
    assert held(page, tree)[1].what == confirm.AGREES


def test_a_dynamic_that_fell_inside_a_note_written_again_goes_to_that_note():
    """The owner's second part, bar 598: its "p" was hung at a time the
    reading's plain eighths gave it, inside a note once the bar was written
    with its triplets.  Written there it stood behind a <backup>, which reads
    as a second voice, and the bar as drawn was not confirmed and put back."""
    import xml.etree.ElementTree as ET

    tree = a_file(b1=[("G4", "eighth", {}), ("A4", "quarter", dict(dot=1)), ("D5", "half", {})])
    measure = tree.getroot().findall("part/measure")[1]
    direction = ET.fromstring("<direction><direction-type><dynamics><p/></dynamics></direction-type></direction>")
    measure.insert(list(measure).index(measure.findall("note")[1]), direction)    # at beat 1.5
    found = write(a_page(), tree)
    assert [d["measure"] for d in found] == [1]
    children = [c.tag for c in tree.getroot().findall("part/measure")[1]]
    assert "backup" not in children and "forward" not in children
    assert children.index("direction") < children.index("note")       # with the first quarter


def test_a_file_the_page_agrees_with_is_not_touched():
    tree = a_file()
    assert write(a_page(), tree) == []


def test_small_notes_over_the_player_s_own_rest_are_a_cue():
    """Nine bars of a real part show another player's solo, to count by."""
    page = a_page()
    page.staff_of(*[lambda p, x, y: p.rest(x + 60, y)] * 3)
    page.rest(LEFT + WIDE + 170, TOP + 4 * 14.0)
    inside = lambda m: LEFT + WIDE < m.x < LEFT + 2 * WIDE and abs(m.y - TOP) < 40  # noqa: E731
    page.layer.marks[:] = [replace(m, size=0.7 * m.size) if inside(m) and m.code == 207 else m
                           for m in page.layer.marks]
    tree = a_file(b1=[("G4", "whole", {})], rests=3)
    found = write(page, tree)
    notes = tree.getroot().findall("part/measure")[1].findall("note")
    assert "a cue" in found[0]["detail"]
    assert [n.find("cue") is not None for n in notes] == [True] * 4 + [False]
    assert notes[-1].find("rest") is not None and notes[-1].findtext("voice") == "2"


def test_another_player_s_flat_on_the_percussion_staff_is_read_and_drawn_as_printed():
    """The owner's second part, bar 349: a glockenspiel's notes, small, over
    the player's own whole rest on the percussion staff, one with a flat.  An
    accidental under a percussion clef left the bar unread and the E flat
    lost (the bar added up to 5/4 with a rest the reading did not draw).  A
    head of the page's own size with one is read so too (2027: 39 bars of
    bells), and the bar asks that the reading has the sign.  And `<cue/>`
    stands before the pitch, as MusicXML orders it: all 63 cue notes of the
    owner's two parts had it after."""
    from sheeets import vector

    signs = confirm.Signs(names={("M", 1): "accid_flat"}, size=40.0)
    flat = vector.Glyph("M", 1, 90.0, 0.0, 40.0, 98.0)

    def head(size):
        return confirm.Head(vector.Glyph("M", 2, 100.0, 0.0, size, 112.0), 1, "black", False,
                            clef="percussion")

    small = head(28.0)
    confirm._alters([small], [flat], signs, 0, 10.0)
    assert (small.accidental, small.alter) == (-1, 0)
    big = head(40.0)
    confirm._alters([big], [flat], signs, 0, 10.0)
    assert (big.accidental, big.alter) == (-1, 0)
    event = confirm.Event(100.0, False, "eighth", heads=[small], small=True)
    note = drawn_whole._note(small, event, False, True, drawn_whole.MAIN, None)
    assert [child.tag for child in note][:2] == ["cue", "unpitched"]
    assert note.findtext("accidental") == "flat" and note.find("pitch") is None


def test_a_staff_of_two_is_written_as_drawn_and_the_other_staff_is_left_as_it_was():
    """Engraved marimba and xylophone pieces on two staves: a bar that had
    lost heads (marimba-02's lower staff, bar 8, 15 of 20) was never written,
    because a file of two staves was not looked at at all.  Each staff is now
    held against its own drawing and written alone, in its own voice and with
    its staff.  Read as the server reads, 10 bars better and 8 the same on
    the 45 tuning pieces, 1 better and 1 the same on 23 fresh ones, none
    worse, and none changed on 38 unseen ones."""
    import xml.etree.ElementTree as ET

    from test_confirm import DIVISIONS, bar_of

    page = Drawn()
    for k, bars in enumerate(((mixed, fours, known), (known, known, known), (fours, mixed, known),
                              (known, known, known))):
        y = page.staff_of(*bars)
        if k == 1:
            page.metre(LEFT + 40, y, 4, 4)                      # on both staves, as printed
    upper = [MIXED, FOURS, KNOWN, FOURS, MIXED, KNOWN]
    lower = [KNOWN] * 6
    lower[1] = [KNOWN[0], KNOWN[1], (None, "half", {})]           # the half note A4 lost
    head = (f"<attributes><divisions>{DIVISIONS}</divisions><key><fifths>0</fifths></key>"
            "<time><beats>4</beats><beat-type>4</beat-type></time><staves>2</staves>"
            '<clef number="1"><sign>G</sign><line>2</line></clef>'
            '<clef number="2"><sign>G</sign><line>2</line></clef></attributes>')

    def staffed(bar, staff, voice):
        out = ET.fromstring(f"<m>{bar_of(bar)}</m>")
        for note in out:
            note.find("voice").text = voice
            ET.SubElement(note, "staff").text = str(staff)
        return "".join(ET.tostring(n, encoding="unicode") for n in out)

    body = "".join(
        f'<measure number="{k + 1}">' + ('<print new-system="yes"/>' if k in (0, 3) else "")
        + ("" if k else head) + staffed(upper[k], 1, "1")
        + f"<backup><duration>{4 * DIVISIONS}</duration></backup>" + staffed(lower[k], 2, "5") + "</measure>"
        for k in range(6))
    tree = ET.ElementTree(ET.fromstring('<score-partwise><part-list><score-part id="P1"/></part-list>'
                                        f'<part id="P1">{body}</part></score-partwise>'))
    above = [ET.tostring(n) for n in tree.getroot().findall("part/measure")[1].findall("note")
             if n.findtext("staff") == "1"]
    found = write(page, tree)
    assert [(d["measure"], d["staff"]) for d in found] == [(1, 2)]
    notes = tree.getroot().findall("part/measure")[1].findall("note")
    assert [ET.tostring(n) for n in notes if n.findtext("staff") == "1"] == above
    below = [n for n in notes if n.findtext("staff") == "2"]
    assert [(n.findtext("pitch/step"), n.findtext("type"), n.findtext("voice")) for n in below] == [
        ("G", "quarter", "5"), (None, "eighth", "5"), ("A", "half", "5")]


def two_voices(page, x, y):
    """Stems up: four quarters on D5.  Stems down: F4, F4, a quarter rest
    under the middle line, F4.  As a drum-kit part draws its hands and its feet."""
    from drawn_page import SPACE
    from test_confirm import height

    from sheeets import vector

    for k in range(4):
        page.chord(x + 50 * k, y, ["D5"])
        if k == 2:
            page.rested(x + 50 * k, y + 2 * SPACE)
            continue
        at = y - height("F4") * SPACE / 2
        page.glyph("Music", 207, x + 50 * k, at)
        page.boxes.append(("note_quarter", [x + 50 * k, at - 7, x + 50 * k + 16, at + 7]))
        page.layer.strokes.append(vector.Stroke(x + 50 * k + 1, at, x + 50 * k + 1, at + 3.2 * SPACE, 1.0))


def two_voice_file(lower):
    """The bar as a file of two voices; `lower` the second voice's notes."""
    import xml.etree.ElementTree as ET

    from test_confirm import DIVISIONS, bar_of

    def voiced(notes, voice):
        out = ET.fromstring(f"<m>{bar_of(notes)}</m>")
        for note in out:
            note.find("voice").text = voice
        return "".join(ET.tostring(n, encoding="unicode") for n in out)

    upper = [("D5", "quarter", {})] * 4
    tree = a_file()
    measure = tree.getroot().findall("part/measure")[1]
    for note in measure.findall("note"):
        measure.remove(note)
    for node in ET.fromstring(f"<m>{voiced(upper, '1')}<backup><duration>{4 * DIVISIONS}</duration></backup>"
                              f"{voiced(lower, '2')}</m>"):
        measure.append(node)
    return tree


def test_a_head_lost_from_the_lower_voice_is_written_as_drawn():
    """A head lost from a second voice (the feet of a drum kit, stems down
    under the hands' stems up) left the bar as the first engine read it:
    `confirm.lay` fits one voice, and two at one time are closer than any
    one voice's notes.  Now the stems up and the rests over the middle line
    are one voice, the stems down and the rests under it the other, each
    laid alone, and the bar is written only where it then agrees with the
    drawing.  Measured in `NOTES.md`, "A fourth reading round"."""
    page = Drawn()
    page.staff_of(mixed, two_voices, known)
    page.staff_of(known, known, known)
    page.staff_of(fours, mixed, known)
    full = [("F4", "quarter", {}), ("F4", "quarter", {}), (None, "quarter", {}), ("F4", "quarter", {})]
    assert write(page, two_voice_file(full)) == []           # as drawn: not touched
    tree = two_voice_file([("F4", "quarter", {}), ("F4", "half", {}), ("F4", "quarter", {})])
    found = write(page, tree)
    assert [d["measure"] for d in found] == [1] and "two voices" in found[0]["detail"]
    notes = tree.getroot().findall("part/measure")[1].findall("note")
    assert [(n.findtext("pitch/step"), n.findtext("type"), n.findtext("voice")) for n in notes] == [
        ("D", "quarter", "1")] * 4 + [("F", "quarter", "2"), ("F", "quarter", "2"), (None, "quarter", "2"),
                                      ("F", "quarter", "2")]
    assert held(page, tree)[1].what == confirm.AGREES


def test_two_voices_are_not_written_where_a_rest_stands_at_the_middle_line():
    """Which voice a rest at the middle line is in is not drawn: the bar is left."""
    from drawn_page import SPACE

    def middle_rest(page, x, y):
        two_voices(page, x, y)
        page.layer.marks[:] = [m for m in page.layer.marks if not (m.code == 305 and m.y == y + 2 * SPACE)]
        page.layer.glyphs[:] = [m for m in page.layer.glyphs if not (m.code == 305 and m.y == y + 2 * SPACE)]
        page.rested(x + 100, y)

    page = Drawn()
    page.staff_of(mixed, middle_rest, known)
    page.staff_of(known, known, known)
    page.staff_of(fours, mixed, known)
    tree = two_voice_file([("F4", "quarter", {}), ("F4", "half", {}), ("F4", "quarter", {})])
    assert write(page, tree) == []


def test_where_only_the_clef_was_wrong_the_notes_stay_as_they_are():
    """Two engraved pieces: the notes were the treble clef's and the file said
    bass.  Moved with the clef, every one was wrong."""
    tree = a_file()
    measures = tree.getroot().findall("part/measure")
    was = pitches(tree, 3)
    for index, (sign, line) in ((3, ("F", "4")), (4, ("G", "2"))):
        node = measures[index].makeelement("attributes", {})
        clef = node.makeelement("clef", {})
        for tag, text in (("sign", sign), ("line", line)):
            one = clef.makeelement(tag, {})
            one.text = text
            clef.append(one)
        node.append(clef)
        measures[index].insert(0, node)
    found = write(a_page(), tree)
    assert pitches(tree, 3) == was
    assert [d["resolved"] for d in found] == [drawn_whole.CLEF]


def test_a_rest_written_again_keeps_the_fermata_over_the_rest_it_is_drawn_over():
    """The owner's second percussion part, bar 343, and the first, bar 511: a
    fermata the drawing shows over a rest was written on the file's rest, the
    bar was then written as drawn with new rests, and the fermata went with
    the old one while its doubt still said it was written.  Put back by time
    it went on the wrong rest: bar 511 was one bar of rest in the file, drawn
    as a whole rest and a quarter rest with the fermata over the quarter."""
    import xml.etree.ElementTree as ET

    from drawn_page import DOWN, SPACE

    page = a_page()
    x = LEFT + 2 * WIDE + 90 + 50                         # the eighth rest of bar 3
    page.sign(309, "fermata", x, TOP - 3.5 * SPACE)
    for k in (0, 1):                                      # known: seen three times
        page.sign(309, "fermata", LEFT + WIDE * k + 90, TOP + DOWN - 3.5 * SPACE)
    tree = a_file(b2=[(None, "whole", {})])
    rest = tree.getroot().findall("part/measure")[2].find("note")
    ET.SubElement(ET.SubElement(rest, "notations"), "fermata")
    found = write(page, tree)
    assert [d["measure"] for d in found] == [2]
    notes = tree.getroot().findall("part/measure")[2].findall("note")
    assert [n.find("notations/fermata") is not None for n in notes] == [False, True, False]
    assert notes[1].find("rest") is not None
    tree = a_file(b2=[(None, "whole", {})])                 # none in the file: none put in
    write(page, tree)
    assert tree.getroot().find("part/measure[3]").find(".//fermata") is None


# ------------------------------------------- what a note sounds, as drawn

def alters(tree, index):
    notes = tree.getroot().findall("part/measure")[index].findall("note")
    return [(n.findtext("pitch/step"), n.findtext("pitch/alter"), n.findtext("accidental")) for n in notes]


def test_a_bar_that_cannot_be_laid_and_only_sounds_otherwise_has_its_pitches_written_as_drawn(monkeypatch):
    """Engraved pitched percussion, round 5: glockenspiel-03 and xylophone-01
    had bars in two voices that `_write` could not lay and whose only fault
    was a flat or a sharp the drawing does not have (Bb4 for B4, F#4 for F4):
    11 bars on the two pieces, every one right once the drawing's alters were
    written.  Here `_write` is made to fail and the sharp on G4 goes."""
    page, tree = a_page(), a_file(b1=[("G4", "quarter", dict(alter=1)), ("A4", "quarter", {}),
                                      ("B4", "quarter", {}), ("C5", "quarter", {})])
    monkeypatch.setattr(drawn_whole, "_write", lambda *a, **k: False)
    found = write(page, tree)
    assert alters(tree, 1) == [("G", None, None), ("A", None, None), ("B", None, None), ("C", None, None)]
    assert [(d["measure"], d["resolved"]) for d in found] == [(1, drawn_whole.SOUNDS)]
    assert "G#4 at beat 1 is G4" in found[0]["detail"]
    assert held(page, tree)[1].what == confirm.AGREES


def test_a_sign_drawn_on_a_note_whose_alter_is_written_is_written_too(monkeypatch):
    """The fourth bar draws its G with a sharp; a file with G natural there
    gets the sharp and its sign."""
    page = a_page()
    tree = a_file(b3=[("G4", "quarter", dict(dot=1)), (None, "eighth", {}), ("A4", "half", {})])
    monkeypatch.setattr(drawn_whole, "_write", lambda *a, **k: False)
    found = write(page, tree)
    assert alters(tree, 3)[0] == ("G", "1", "sharp")
    assert [d["measure"] for d in found] == [3]


def test_a_bar_wrong_in_more_than_what_its_notes_sound_is_not_given_alters(monkeypatch):
    """A head at another place as well: the drawing does not have the file's
    notes, so only `_write` may write the bar."""
    page, tree = a_page(), a_file(b1=[("G4", "quarter", dict(alter=1)), ("A4", "quarter", {}),
                                      ("B4", "quarter", {}), ("D5", "quarter", {})])
    monkeypatch.setattr(drawn_whole, "_write", lambda *a, **k: False)
    assert write(page, tree) == []
    assert alters(tree, 1)[0] == ("G", "1", None)


def test_a_tied_note_does_not_have_what_it_sounds_changed(monkeypatch):
    """What a tie carries over a barline is not in the bar's own signs
    (`confirm._one`): the note keeps its sharp and the bar its doubt."""
    import xml.etree.ElementTree as ET

    page, tree = a_page(), a_file(b1=[("G4", "quarter", dict(alter=1)), ("A4", "quarter", {}),
                                      ("B4", "quarter", {}), ("C5", "quarter", {})])
    tree.getroot().findall("part/measure")[1].find("note").append(ET.Element("tie", type="start"))
    monkeypatch.setattr(drawn_whole, "_write", lambda *a, **k: False)
    assert write(page, tree) == []
    assert alters(tree, 1)[0] == ("G", "1", None)


def test_a_bar_whose_chords_are_not_the_drawing_s_but_whose_notes_sound_otherwise_gets_an_open_doubt(monkeypatch):
    """glockenspiel-03, bar 14 (round 5): the file's chords stand otherwise
    than the stems drawn, so the bar could not be held against the drawing
    and nothing said that its B was a B flat.  The heads are at the file's
    places, so what sounds otherwise is named; nothing is written."""
    page = a_page()
    tree = a_file(b1=[("G4 A4", "quarter", dict(alter=1)), ("B4", "quarter", {}), ("C5", "half", {})])
    monkeypatch.setattr(drawn_whole, "_write", lambda *a, **k: False)
    found = write(page, tree)
    assert [(d["measure"], d["kind"], d["resolved"]) for d in found] == [(1, confirm.DRAWN, "")]
    assert "sound G4, A4 where the reading has G#4, A#4" in found[0]["detail"]
    assert alters(tree, 1)[0] == ("G", "1", None)


def test_small_notes_the_bar_cannot_do_without_are_played_in_time():
    """Two small eighths before an accent were taken for graces of the quarter
    after them, and the bar was two notes short (three bars of one part; a
    bar of soft and loud strokes in one beam was asked about though right)."""
    page = a_page()
    small = lambda m: LEFT + WIDE + 80 < m.x < LEFT + WIDE + 180 and abs(m.y - TOP) < 40  # noqa: E731
    page.layer.marks[:] = [replace(m, size=0.7 * m.size) if small(m) and m.code == 207 else m
                           for m in page.layer.marks]
    tree = a_file(b1=[("B4", "half", {}), ("C5", "half", {})])
    write(page, tree)
    assert pitches(tree, 1) == [("G", "4", "quarter"), ("A", "4", "quarter"), ("B", "4", "quarter"),
                                ("C", "5", "quarter")]
    assert held(page, tree)[1].what == confirm.AGREES
    assert held(page, a_file())[1].what == confirm.AGREES


def test_a_note_written_on_a_staff_of_one_line_is_on_the_line():
    head = confirm.Head(confirm.vector.Glyph("M", 2, 100.0, 0.0, 40.0, 112.0), 0, "black", False, clef="percussion")
    event = confirm.Event(100.0, False, "quarter", heads=[head])
    on = [drawn_whole._note(head, event, False, False, drawn_whole.MAIN, None, lines) for lines in (1, 5)]
    assert [(n.findtext("unpitched/display-step"), n.findtext("unpitched/display-octave")) for n in on] == [
        ("E", "4"), ("B", "4")]
