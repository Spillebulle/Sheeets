"""The recognition seam: no engine ships, but the wiring is real and tested."""

import zipfile
from fractions import Fraction
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from sheeets import extract_part
from sheeets.export.musicxml import MusicXmlExporter
from sheeets.recognize import (
    ExternalRecognizer, cached_page, get_recognizer, registered,
)
from sheeets.recognize.engines import AudiverisRecognizer, _unpack
from sheeets.recognize.movements import describe, movement_files
from sheeets.score_xml import check, systems_of

# A stand-in for an OMR program: reads one page image, writes one measure.
FAKE_OMR = '''
import pathlib, sys
inp, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
for n, image in enumerate(sorted(inp.glob("*.png")), start=1):
    (out / (image.stem + ".musicxml")).write_text("""<?xml version="1.0"?>
<score-partwise version="4.0">
  <part-list><score-part id="P1"><part-name>Piano</part-name></score-part></part-list>
  <part id="P1">
    <measure number="1">
      <attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>
      <note><duration>4</duration><type>whole</type></note>
    </measure>
  </part>
</score-partwise>
""")
'''


@pytest.fixture
def fake_engine(tmp_path, monkeypatch):
    script = tmp_path / "omr.py"
    script.write_text(FAKE_OMR)
    command = f"python3 {script} {{input}} {{output}}"
    monkeypatch.setenv("SHEEETS_OMR_COMMAND", command)
    return ExternalRecognizer()


def test_the_engines_are_registered_whether_or_not_they_are_installed():
    assert {"oemer", "audiveris", "external"} <= set(registered())


def test_no_engine_means_a_sentence_not_an_empty_file(score_pdf, tmp_path, monkeypatch):
    monkeypatch.setattr("sheeets.recognize._REGISTRY", {})
    result = extract_part(score_pdf, part="bottom")
    with pytest.raises(RuntimeError, match="SHEEETS_OMR_COMMAND"):
        MusicXmlExporter().write(result, tmp_path / "part.musicxml")
    assert not (tmp_path / "part.musicxml").exists()


def test_an_engine_is_handed_one_page_at_a_time_and_the_pages_are_joined(
    score_pdf, tmp_path, fake_engine, monkeypatch
):
    monkeypatch.setattr("sheeets.recognize._REGISTRY", {"external": fake_engine})
    assert fake_engine.available()
    result = extract_part(score_pdf, part="bottom")
    out = tmp_path / "part.musicxml"
    MusicXmlExporter().write(result, out)
    text = out.read_text()
    # One measure per piece, renumbered into a single run.
    assert text.count("<measure ") == len(result.segments)
    assert f'number="{len(result.segments)}"' in text


def test_get_recognizer_ignores_one_that_is_not_installed(monkeypatch):
    monkeypatch.setattr("sheeets.recognize._REGISTRY", {"external": ExternalRecognizer()})
    monkeypatch.setenv("SHEEETS_OMR_COMMAND", "definitely-not-installed {input} {output}")
    assert get_recognizer() is None
    monkeypatch.delenv("SHEEETS_OMR_COMMAND")
    assert get_recognizer("external") is None


def test_a_percussion_part_is_not_put_on_a_drum_staff():
    """musicxml2ly writes \\new DrumStaff for unpitched music and then fills it
    with ordinary pitches.  A DrumStaff places a note by looking its drum name
    up, so handed a pitch it has nothing to look up — the snare and the bass
    drum came out on the same line from bar 19 to the end of the part."""
    from sheeets.engrave import _plain_staff

    source = (
        '\\new DrumStaff\n<<\n  \\set DrumStaff.instrumentName = "Perc"\n'
        '  \\context DrumStaff <<\n'
        '    \\context DrumVoice = "One" { \\voiceOne \\PartOne }\n  >>\n>>\n'
    )
    out = _plain_staff(source)
    assert "DrumStaff" not in out and "DrumVoice" not in out
    assert "\\new Staff" in out and '\\set Staff.instrumentName = "Perc"' in out
    assert '\\context Voice = "One"' in out


def test_a_percussion_clef_keeps_the_positions_it_was_read_with():
    """LilyPond's percussion clef puts middle C on the middle line; Audiveris
    writes its display positions as a treble reader sees them.  Left alone, the
    snare and bass drum land above the staff a step apart, where the page has
    them four steps apart and inside it."""
    from sheeets.engrave import _plain_staff

    out = _plain_staff('    \\clef "percussion" c4 f,4\n')
    assert '\\clef "percussion"' in out
    assert "middleCPosition = #-6" in out
    assert "middleCClefPosition = #-6" in out


# --- Audiveris splits a page into movements ---------------------------------
#
# It decides it has found a new movement wherever a system is indented, and then
# writes one .mxl per movement and no combined file.  The fixtures below are
# shaped like the three it wrote for the photograph case: each movement declares
# its own `divisions`, and only the first carries a `<time>`.
#
# A movement is not one voice of quarter notes, and a fixture that pretends it
# is cannot see the rescaling fault that matters.  `<backup>`, `<forward>` and
# `<offset>` are counted in divisions exactly as `<duration>` is, and a rescale
# that moves the notes and forgets them puts every second voice on the wrong
# beat while every note keeps its written length.  Counted on the real page:
# **11 backups and 3 forwards** — 3 backups in movement 1, 5 backups and 2
# forwards in movement 2, 3 backups and 1 forward in movement 3 — of which 7
# sit at a factor other than 1.  The offsets are not from the page; they are
# here because MusicXML scales them and nothing else in the suite would notice
# if the code stopped.

AS_WRITTEN = object()


def _movement_bytes(divisions: int, measures: int, notes: int,
                    time: tuple[int, int] | None = None, clef: bool = False,
                    backups: int = 0, forwards: int = 0, offsets: int = 0,
                    states: object = AS_WRITTEN) -> bytes:
    """One movement: quarter notes in its own divisions, in two voices.

    `backups` bars get a `<backup>` of one quarter before their last note and
    that note into voice 2; `forwards` bars get a `<forward>` of two quarters
    at the end; `offsets` bars get a `<direction>` with an `<offset>` of a
    quarter.  All three are stated in this movement's divisions, so a join that
    rescales the notes alone changes what is played.

    `states` is what the movement *says* its divisions are where that differs
    from what its durations were written in: `None` for a movement that says
    nothing at all, `0` for the `<divisions>0</divisions>` Audiveris emits.
    """
    stated = divisions if states is AS_WRITTEN else states
    root = ET.Element("score-partwise", version="4.0")
    part_list = ET.SubElement(root, "part-list")
    score_part = ET.SubElement(part_list, "score-part", id="P1")
    ET.SubElement(score_part, "part-name").text = "Percussion"
    part = ET.SubElement(root, "part", id="P1")
    for number in range(1, measures + 1):
        measure = ET.SubElement(part, "measure", number=str(number))
        if number == 1:
            attributes = ET.SubElement(measure, "attributes")
            if stated is not None:
                ET.SubElement(attributes, "divisions").text = str(stated)
            if time is not None:
                signature = ET.SubElement(attributes, "time")
                ET.SubElement(signature, "beats").text = str(time[0])
                ET.SubElement(signature, "beat-type").text = str(time[1])
            if clef:
                ET.SubElement(ET.SubElement(attributes, "clef"), "sign").text = "percussion"
    written = part.findall("measure")
    for index in range(notes):  # spread over the bars, as real music is
        note = ET.SubElement(written[index % len(written)], "note")
        ET.SubElement(note, "duration").text = str(divisions)  # a quarter note
        ET.SubElement(note, "type").text = "quarter"
        ET.SubElement(note, "voice").text = "1"

    crowded = [m for m in written if len(m.findall("note")) >= 2]
    for measure in crowded[:backups]:
        # A second voice: back up a quarter and play the last note again there.
        backup = ET.Element("backup")
        ET.SubElement(backup, "duration").text = str(divisions)
        last = measure.findall("note")[-1]
        measure.insert(list(measure).index(last), backup)
        last.find("voice").text = "2"
    for measure in crowded[backups:backups + forwards]:
        forward = ET.SubElement(measure, "forward")
        ET.SubElement(forward, "duration").text = str(2 * divisions)
    for measure in written[:offsets]:
        direction = ET.SubElement(measure, "direction")
        ET.SubElement(ET.SubElement(direction, "direction-type"), "words").text = "cresc."
        ET.SubElement(direction, "offset").text = str(divisions)
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True)


def _played(measure: ET.Element, divisions: int) -> Fraction:
    """How long the bar sounds, in quarter notes — the thing a rescale may not
    change.  The cursor moves forward on a note or a `<forward>` and back on a
    `<backup>`; the bar is as long as the furthest the cursor ever reached."""
    at = longest = Fraction(0)
    for node in measure:
        if node.tag == "note":
            if node.find("chord") is not None or node.find("grace") is not None:
                continue
            at += Fraction(int(node.findtext("duration")), divisions)
        elif node.tag == "backup":
            at -= Fraction(int(node.findtext("duration")), divisions)
        elif node.tag == "forward":
            at += Fraction(int(node.findtext("duration")), divisions)
        longest = max(longest, at)
    return longest


CONTAINER = (
    '<?xml version="1.0" encoding="UTF-8"?><container><rootfiles>'
    '<rootfile full-path="{name}" media-type="application/vnd.recordare.musicxml+xml"/>'
    "</rootfiles></container>"
)


def _write_mxl(path: Path, payload: bytes) -> Path:
    """A .mxl as Audiveris writes one: the score, plus META-INF/container.xml."""
    inner = path.with_suffix(".xml").name
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("META-INF/container.xml", CONTAINER.format(name=inner))
        archive.writestr(inner, payload)
    return path


# score001 of castell-coch-percussion as Audiveris exported it: measures,
# notes, divisions, backups and forwards all counted off the three real files.
CASTELL = (
    dict(divisions=6, measures=28, notes=37, backups=3, forwards=0, offsets=1,
         time=(2, 4), clef=True),
    dict(divisions=12, measures=38, notes=135, backups=5, forwards=2, offsets=1,
         clef=True),  # a clef of its own, and no <time> at all
    dict(divisions=4, measures=27, notes=59, backups=3, forwards=1, offsets=1),
)


def _castell_page(out_dir: Path, stem: str = "score001") -> Path:
    """The three movements of the photograph case, to their real dimensions."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for number, movement in enumerate(CASTELL, start=1):
        _write_mxl(out_dir / f"{stem}.mvt{number}.mxl", _movement_bytes(**movement))
    return out_dir


def test_every_movement_audiveris_writes_is_kept(tmp_path):
    """Audiveris exports one .mxl per movement and no combined file, and the
    unpacking opened `packed[0]` and returned it.  Measured on the photograph
    case: three movements holding 28, 38 and 27 measures and 37, 135 and 59
    notes — 93 and 231 — of which 28 measures and 37 notes were kept and the
    rest thrown away silently.  That one line is the whole of this case's
    "28 bars of about 104"."""
    xml = _castell_page(tmp_path / "xml")

    produced = _unpack(xml, "score001")

    part = ET.parse(produced).getroot().find("part")
    assert len(part.findall("measure")) == 93
    assert len(part.findall(".//note")) == 231


def test_no_bar_changes_how_long_it_sounds_when_the_movements_are_joined(tmp_path):
    """The movements disagree about `divisions` — 6, 12 and 4 on the photograph
    case — and a `<duration>` means nothing without the one in force.  Appended
    under the first movement's declaration, every quarter note of movement 2
    would become a half and every one of movement 3 an eighth.

    What is checked is the **played length of every bar**, not a set of
    duration strings.  A set of strings cannot see the fault that is actually
    likely here: `<backup>` and `<forward>` are counted in divisions too, and a
    rescale that moves the notes and leaves those behind keeps every note's
    written length while putting voice 2 on the wrong beat.  Mutated that way,
    every one of these tests passed until this one measured the bar."""
    xml = _castell_page(tmp_path / "xml")

    joined = ET.parse(_unpack(xml, "score001")).getroot()

    apart: list[Fraction] = []
    for movement in CASTELL:  # each read under the divisions it was written in
        root = ET.fromstring(_movement_bytes(**movement))
        apart += [_played(m, movement["divisions"])
                  for m in root.find("part").findall("measure")]
    together = [_played(m, 12) for m in joined.find("part").findall("measure")]
    assert len(together) == 93
    assert together == apart

    # And each division-counted element moved by its own movement's factor:
    # 12/6 = 2, 12/12 = 1, 12/4 = 3.  A quarter is 12 everywhere now.
    assert [int(n.findtext("duration")) for n in joined.iter("backup")] == [12] * 11
    assert [int(n.findtext("duration")) for n in joined.iter("forward")] == [24] * 3
    assert [int(n.text) for n in joined.iter("offset")] == [12] * 3

    # One divisions *value* over the page — a common multiple of all three.
    # The three restatements (measures 0, 28 and 66) survive the join, as they
    # do on the real page; `score_xml.smooth_seams` collapses them later.
    assert {node.text for node in joined.iter("divisions")} == {"12"}
    assert len(list(joined.iter("divisions"))) == 3


def test_the_metre_of_the_first_movement_governs_the_ones_that_follow(tmp_path):
    """Only movement 1 prints a time signature; movement 2 carries a clef of
    its own and no metre, and movement 3 carries neither, because the page
    prints them once and they stay in force.  Read on
    their own all 38 of movement 2's measures are measured against a defaulted
    whole-note bar and every one is flagged; joined, they are measured against
    the 2/4 the page is in."""
    xml = _castell_page(tmp_path / "xml")

    checks = check(ET.parse(_unpack(xml, "score001")))

    assert len(checks) == 93
    assert {c.expected for c in checks} == {Fraction(1, 2)}


def test_a_movement_begins_a_system_because_that_is_how_it_was_found(tmp_path):
    """A movement is what Audiveris calls an indented system, so the join says
    so: `systems_of` reads `<print new-system="yes">` and nothing else, and
    without the mark the last system of one movement and the first of the next
    fuse into a single span for the reconciliation to line up against the
    scan."""
    xml = _castell_page(tmp_path / "xml")

    spans = systems_of(ET.parse(_unpack(xml, "score001")))

    # The fixture prints no system breaks of its own, so the two the join adds
    # are the two movement seams: 28, then 38, then 27.
    assert spans == [(0, 28), (28, 66), (66, 93)]


def test_movement_ten_does_not_come_between_movement_one_and_movement_two(tmp_path):
    """Plain string order does exactly that, and a page of eleven movements
    comes back shuffled with nothing on screen to say so."""
    xml = tmp_path / "xml"
    xml.mkdir()
    for movement in range(1, 12):
        _write_mxl(xml / f"score001.mvt{movement}.mxl",
                   _movement_bytes(4, 1, 1, time=(2, 4) if movement == 1 else None))

    found = movement_files(xml, "score001")

    assert [p.name for p in found] == [f"score001.mvt{n}.mxl" for n in range(1, 12)]


def test_a_cached_page_holding_one_movement_of_three_does_not_survive(tmp_path):
    """`--reuse` skipped recognition whenever `<stem>.musicxml` existed, and the
    truncated file the old unpacking wrote has exactly that name — so the
    photograph case would have stayed at 28 of its 93 measures for every later
    run, and no figure the run prints could show it."""
    xml = _castell_page(tmp_path / "xml")
    # What the old code left behind: movement 1 alone, under the page's name.
    (xml / "score001.musicxml").write_bytes(
        _movement_bytes(6, 28, 37, time=(2, 4), clef=True))
    engine = AudiverisRecognizer()

    cached = engine.cached_page(tmp_path / "pages" / "score001.png", xml)

    assert cached is not None  # the .mxl are minutes of Audiveris; they stay
    assert len(ET.parse(cached).getroot().find("part").findall("measure")) == 93


def test_a_page_the_engine_never_read_has_no_cache(tmp_path):
    """Nothing on disk has to mean "run the engine", not an empty document."""
    engine = AudiverisRecognizer()

    assert engine.cached_page(tmp_path / "pages" / "score001.png", tmp_path / "xml") is None


def test_an_engine_that_knows_nothing_about_caches_still_gets_one(fake_engine, tmp_path):
    """`cached_page` is an optional extra and not a change to the protocol: an
    engine that does not implement it keeps the old behaviour, which is to
    believe the file with the right name."""
    xml = tmp_path / "xml"
    xml.mkdir()
    image = tmp_path / "pages" / "score001.png"
    assert cached_page(fake_engine, image, xml) is None

    (xml / "score001.musicxml").write_bytes(_movement_bytes(4, 1, 1, time=(2, 4)))

    assert cached_page(fake_engine, image, xml) == xml / "score001.musicxml"


def test_a_page_of_one_movement_is_handed_on_exactly_as_the_engine_wrote_it(tmp_path):
    """Nine of the ten fleet cases never split, and their cached recognition is
    hours of Audiveris.  A page that needs no joining is therefore not joined:
    the bytes out of the .mxl go through untouched, nothing is rescaled and
    nothing is renumbered, so the publisher's timpani part still reads 402
    measures against 403 bars with 6 flagged."""
    xml = tmp_path / "xml"
    xml.mkdir()
    written = _movement_bytes(6, 4, 4, time=(2, 4), clef=True)
    _write_mxl(xml / "score001.mxl", written)

    produced = _unpack(xml, "score001")

    assert produced.read_bytes() == written


def test_a_movement_that_disagrees_about_how_many_staves_the_page_has_is_left_out(tmp_path):
    """On a part every movement holds one staff and the question never arises;
    on a page of a score it could.  There is no honest join across that seam —
    measures would have to be dropped or a staff invented.

    Refusing the whole page is worse than the fault, though, and that is what
    the first version of this did: `retype` catches per page, warns and carries
    on, so a page that raises is a page *dropped*, and on a one-page part that
    is zero measures where the old silent truncation at least gave a partial
    part.  So the agreeing prefix is kept and the shortfall is stated."""
    xml = tmp_path / "xml"
    xml.mkdir()
    _write_mxl(xml / "score001.mvt1.mxl", _movement_bytes(4, 2, 2, time=(2, 4)))
    two_staves = ET.fromstring(_movement_bytes(4, 3, 3))
    second = ET.SubElement(two_staves, "part", id="P2")
    ET.SubElement(second, "measure", number="1")
    _write_mxl(xml / "score001.mvt2.mxl", ET.tostring(two_staves, encoding="UTF-8"))

    root = ET.parse(_unpack(xml, "score001")).getroot()
    said = describe(xml, "score001")

    assert len(root.find("part").findall("measure")) == 2  # movement 1, kept
    assert len(root.findall("part")) == 1  # and no staff invented for the rest
    assert any("movement 2 hold 2 part(s) where movement 1 holds 1" in line
               and "3 measure(s) not carried over" in line for line in said), said


def test_a_movement_that_never_says_how_long_a_quarter_is_is_left_out(tmp_path):
    """`_rescale` can only restate durations whose scale it knows, so a
    movement that declares no `divisions` is appended at whatever scale it was
    written in and then read at the joined one.  Measured: movement 2's quarter
    note came out as an **eighth**, unrescaled and unreported — the very
    corruption the join exists to prevent, in the other direction."""
    xml = tmp_path / "xml"
    xml.mkdir()
    _write_mxl(xml / "score001.mvt1.mxl", _movement_bytes(6, 2, 2, time=(2, 4)))
    _write_mxl(xml / "score001.mvt2.mxl", _movement_bytes(12, 3, 3, states=None))

    root = ET.parse(_unpack(xml, "score001")).getroot()
    said = describe(xml, "score001")

    assert len(root.find("part").findall("measure")) == 2  # movement 1 alone
    assert any("movement 2 declares no usable <divisions>" in line
               and "3 measure(s) and 3 note(s) not carried over" in line
               for line in said), said


def test_a_movement_declaring_divisions_zero_is_not_left_for_sanitize(tmp_path):
    """Audiveris emits `<divisions>0</divisions>` — `score_xml.sanitize` says
    so and repairs it.  It cannot repair it here: left in the joined document
    the zero is back-filled from a **different movement's** declaration, which
    halved that movement's notes and reported only that a divisions had been
    fixed.  Sanitize has no way to know the value it copies belongs to another
    document, so the zero must not reach it."""
    xml = tmp_path / "xml"
    xml.mkdir()
    _write_mxl(xml / "score001.mvt1.mxl", _movement_bytes(6, 2, 2, time=(2, 4)))
    _write_mxl(xml / "score001.mvt2.mxl", _movement_bytes(12, 3, 3, states=0))

    root = ET.parse(_unpack(xml, "score001")).getroot()
    said = describe(xml, "score001")

    assert [node.text for node in root.iter("divisions")] == ["6"]
    assert len(root.find("part").findall("measure")) == 2
    assert any("movement 2 declares no usable <divisions>" in line
               for line in said), said


def test_a_page_put_back_together_says_which_bars_came_from_where(tmp_path):
    """The join is otherwise invisible: a page reassembled out of three
    documents counts its measures exactly like a page the engine wrote whole,
    and two thirds of this one is measured against a `<time>` printed in a
    document those bars were never in.  The over-long-bar repair then deletes
    notes on the strength of that inheritance, so it is said out loud and lands
    in the report's warnings, not only in a docstring."""
    xml = _castell_page(tmp_path / "xml")

    said = describe(xml, "score001")

    assert "3 movements" in said[0]
    assert "restating divisions 6/12/4 as 12" in said[0]
    assert "bars 29-93 come from movements 2-3" in said[1]
    assert "inherit" in said[1] or "measured against the 2/4 of bars 1-28" in said[1]
    assert "bars 67-93 inherit its clef as well" in said[1]


def test_a_page_the_engine_wrote_whole_has_nothing_to_declare(tmp_path):
    """The disclosure must not appear where it does not apply: nine of the ten
    fleet cases never split, and a line about movements on the publisher's
    timpani part would be a plain falsehood in its report."""
    xml = tmp_path / "xml"
    xml.mkdir()
    _write_mxl(xml / "score001.mxl", _movement_bytes(6, 4, 4, time=(2, 4), clef=True))

    assert describe(xml, "score001") == []


def test_each_engine_setting_keeps_its_own_cache_and_a_drum_page_reads_small_heads():
    """A page read one way is not a reading of the other.  `implicitTuplets`,
    tried for ordinary pages, went 0.566 to 0.562 on 100 real piano systems at
    three readings and was not kept."""
    from sheeets.recognize.engines import AudiverisRecognizer

    plain = AudiverisRecognizer(command="x")
    assert plain.cache_folder == "xml"
    assert plain.drum_reader().cache_folder == "xml-drumNotation-smallHeads"


# --- Audiveris crashes in its text step -------------------------------------

NO_TEXT = "org.audiveris.omr.text.tesseract.TesseractOCR.useOCR=false"

# The tail of what Audiveris 5.6.2 printed on page 1 of a real percussion part,
# at every page size: the tempo mark "Andante (c. ♩. = 62)" OCR'd as
# "Andante (c. J. = 62)", then an exception, then nothing exported, exit 0.
TEXT_CRASH = """\
INFO  [page001]            StepMonitoring 98   | TEXTS
INFO  [page001]            MetronomeInter 1408 | Metronome. Note characters not found in line: TextLine{ "Andante (c. J. = 62)" }
WARN  [page001]                 SheetStub 1396 | Error in performing [LOAD, BINARY, SCALE, GRID, HEADERS, STEM_SEEDS, BEAMS, LEDGERS, HEADS, STEMS, REDUCTION, CUE_BEAMS, TEXTS, MEASURES, CHORDS, CURVES, SYMBOLS, LINKS, RHYTHMS, PAGE] java.util.concurrent.ExecutionException: java.lang.RuntimeException: java.lang.NullPointerException: Cannot invoke "java.lang.Integer.intValue()" because "ctx.charCount" is null
Caused by: java.lang.NullPointerException: Cannot invoke "java.lang.Integer.intValue()" because "ctx.charCount" is null
\tat org.audiveris.omr.sig.inter.MetronomeInter.buildWords(MetronomeInter.java:1150)
\tat org.audiveris.omr.sig.inter.MetronomeInter.create(MetronomeInter.java:988)
\tat org.audiveris.omr.text.TextBuilder.createSystemInters(TextBuilder.java:221)
\tat org.audiveris.omr.text.TextBuilder.processSystem(TextBuilder.java:1005)
\tat org.audiveris.omr.text.TextsStep.doSystem(TextsStep.java:113)
INFO  [page001]                      Book 599  | Could not export since transcription did not complete successfully
"""

# A crash somewhere else: in the stem step, as on a photograph in the fleet.
STEM_CRASH = """\
WARN  [page001]                 SheetStub 1396 | Error in performing [LOAD, BINARY, SCALE, GRID, HEADERS, STEM_SEEDS, BEAMS, LEDGERS, HEADS, STEMS, REDUCTION, CUE_BEAMS, TEXTS, MEASURES, CHORDS, CURVES, SYMBOLS, LINKS, RHYTHMS, PAGE] java.lang.NullPointerException
\tat org.audiveris.omr.sheet.stem.StemsBuilder.linkCueBeams(StemsBuilder.java:400)
INFO  [page001]                      Book 599  | Could not export since transcription did not complete successfully
"""


def _fake_audiveris(monkeypatch, crash: str | None):
    """Stand in for the Audiveris program: record every command line; write the
    page's .mxl unless `crash` is given and text recognition is still on."""
    import subprocess

    calls: list[list[str]] = []

    def run(argv, **_kwargs):
        calls.append(list(argv))
        out_dir = Path(argv[argv.index("-output") + 1])
        stem = Path(argv[-1]).stem
        (out_dir / f"{stem}.omr").write_bytes(b"book")
        if crash is not None and NO_TEXT not in argv:
            return subprocess.CompletedProcess(argv, 0, stdout=crash, stderr="")
        _write_mxl(out_dir / f"{stem}.mxl", _movement_bytes(4, 3, 3, time=(3, 4), clef=True))
        return subprocess.CompletedProcess(argv, 0, stdout="exported", stderr="")

    monkeypatch.setattr("sheeets.recognize.engines.subprocess.run", run)
    return calls


def test_a_page_read_normally_is_read_once_with_text_on(tmp_path, monkeypatch):
    """The retry is for a failed page only: every page that reads keeps the
    settings the fleet's numbers were measured with."""
    calls = _fake_audiveris(monkeypatch, crash=None)
    out = AudiverisRecognizer(command="aud").recognize_page(tmp_path / "page001.png", tmp_path / "xml")

    assert out.exists()
    assert len(calls) == 1
    assert NO_TEXT not in calls[0]
    assert describe(tmp_path / "xml", "page001") == []


def test_a_crash_in_the_text_step_is_read_again_without_text_and_says_so(tmp_path, monkeypatch):
    """Audiveris 5.6.2 dies in TEXTS on a tempo mark with "c." before the note
    ("Andante (c. ♩. = 62)": the note it looks for spans two OCR words, its
    parser gives up before it has set `charCount`, and building the words
    dereferences it).  It wrote nothing at all three page sizes, so the page
    had no second-engine check.  With OCR off the same page reads, 43 bars,
    and its notes are identical to a run that only stops the tempo mark being
    taken for a metronome mark (`TextRole.maxTinyLength=200`)."""
    calls = _fake_audiveris(monkeypatch, crash=TEXT_CRASH)
    out = AudiverisRecognizer(command="aud").recognize_page(tmp_path / "page001.png", tmp_path / "xml")

    assert out.exists()
    assert len(calls) == 2
    assert NO_TEXT not in calls[0] and NO_TEXT in calls[1]
    said = describe(tmp_path / "xml", "page001")
    assert len(said) == 1 and "without text" in said[0]


def test_a_crash_anywhere_else_is_not_retried(tmp_path, monkeypatch):
    """Minutes a run: turning text off cannot help a crash in the stem step,
    so it is not paid for, and the page fails as before."""
    calls = _fake_audiveris(monkeypatch, crash=STEM_CRASH)
    with pytest.raises(RuntimeError, match="wrote nothing"):
        AudiverisRecognizer(command="aud").recognize_page(tmp_path / "page001.png", tmp_path / "xml")
    assert len(calls) == 1


def test_a_page_read_without_text_still_says_so_from_the_cache(tmp_path, monkeypatch):
    """A `--reuse` run takes the .mxl and must not lose the warning with it;
    a later ordinary reading of the page that succeeds takes it away."""
    _fake_audiveris(monkeypatch, crash=TEXT_CRASH)
    engine = AudiverisRecognizer(command="aud")
    engine.recognize_page(tmp_path / "page001.png", tmp_path / "xml")

    assert engine.cached_page(tmp_path / "page001.png", tmp_path / "xml") is not None
    assert describe(tmp_path / "xml", "page001")

    _fake_audiveris(monkeypatch, crash=None)
    engine.recognize_page(tmp_path / "page001.png", tmp_path / "xml")
    assert describe(tmp_path / "xml", "page001") == []


def test_a_page_s_files_are_found_whatever_preparation_it_was_read_under(tmp_path):
    """A small-print PDF page is rendered as `page001-d529.png`, and a page
    the first engine reads turned level as `page001-deskew.png`; four of six
    lookups asked only for `page001.*` and found nothing for such a page
    (2026-11-11).  Where a cache holds two, the newer is the one just read."""
    import os

    from sheeets.recognize.engines import page_file

    old = tmp_path / "page001.reading.json"
    new = tmp_path / "page001-deskew.reading.json"
    old.write_text("{}")
    new.write_text("{}")
    os.utime(old, (1, 1))
    (tmp_path / "page011.reading.json").write_text("{}")
    (tmp_path / "page002-d529.reading.json").write_text("{}")
    assert page_file(tmp_path, 1, ".reading.json") == new
    assert page_file(tmp_path, 2, ".reading.json") == tmp_path / "page002-d529.reading.json"
    assert page_file(tmp_path, 3, ".reading.json") is None
    assert page_file(tmp_path / "absent", 1, ".reading.json") is None


def test_copisteria_s_second_opinion_is_the_same_engine_with_its_small_detector(tmp_path, monkeypatch):
    """Its one other way of reading.  Resizing the page is not one: it rescales
    every page to its own staff size, and a simulated photocopy at x0.85 and
    at 30 px a staff came back byte for byte the reading at the page's own
    size (0 of 632 bars differ); the small detector differs in 3 to 4 % of
    generated bars and a quarter of engraved percussion bars (2026-11-12)."""
    import subprocess

    from sheeets.recognize.engines import CopisteriaRecognizer

    calls = []

    def run(argv, **_kwargs):
        calls.append(argv)
        out = Path(argv[argv.index("--out") + 1])
        (out / f"{Path(argv[1]).stem}.musicxml").write_text(
            '<score-partwise><part id="P1"><measure number="1"/></part></score-partwise>')
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    monkeypatch.setattr("sheeets.recognize.engines.subprocess.run", run)
    monkeypatch.delenv("COPISTERIA_DEVICE", raising=False)   # the GPU image sets it, and the card is asked for through the same run
    image = tmp_path / "page001.png"
    image.write_bytes(b"")
    plain = CopisteriaRecognizer()
    again = plain.second_opinion()
    plain.recognize_page(image, tmp_path / "a")
    again.recognize_page(image, tmp_path / "b")
    assert "--detector" not in calls[0]
    assert calls[1][-2:] == ["--detector", "2m"]
    assert again.name == "copisteria" and again.second_opinion() is None


def _copisteria_that_writes(monkeypatch, calls):
    import subprocess

    def run(argv, **_kwargs):
        calls.append(argv)
        out = Path(argv[argv.index("--out") + 1])
        (out / f"{Path(argv[1]).stem}.musicxml").write_text(
            '<score-partwise><part id="P1"><measure number="1"/></part></score-partwise>')
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    monkeypatch.setattr("sheeets.recognize.engines.subprocess.run", run)
    monkeypatch.delenv("COPISTERIA_DEVICE", raising=False)   # the GPU image sets it, and the card is asked for through the same run


def test_a_page_that_stops_with_an_error_is_read_again_and_at_last_on_the_processor(
        tmp_path, monkeypatch):
    """2026-12-02: the GPU worker lost page 3 of 6 of the owner's part to one
    exit status 1, and the reading came back with 348 bars for 410 and nothing
    of why.  The page is read again, then on the processor; where that fails
    too, the error says what the engine said."""
    import subprocess

    import pytest

    from sheeets.recognize import engines

    ran: list = []
    good = 3

    def run(argv, env=None, **_kwargs):
        ran.append((env or {}).get("COPISTERIA_DEVICE"))
        if len(ran) < good:
            raise subprocess.CalledProcessError(1, argv, "", "Traceback" + chr(10) + "CUDA out of memory")
        (Path(argv[argv.index("--out") + 1]) / "page001.musicxml").write_text(
            '<score-partwise><part id="P1"><measure number="1"/></part></score-partwise>')
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    monkeypatch.setattr(engines.subprocess, "run", run)
    monkeypatch.setattr(engines, "RETRY_AFTER", 0)
    monkeypatch.setenv("COPISTERIA_DEVICE", "cuda")
    image = tmp_path / "page001.png"
    image.write_bytes(b"")
    monkeypatch.setattr(engines.card, "missing", lambda: "")
    reader = engines.CopisteriaRecognizer()
    assert reader.recognize_page(image, tmp_path / "a").exists()
    assert ran == [None, None, "cpu"]
    # and it is said, with why, until the page is read on the card again
    said = reader.remarks(image, tmp_path / "a")
    assert len(said) == 1 and "on the processor" in said[0] and "CUDA out of memory" in said[0]
    ran.clear()
    good = 1
    reader.recognize_page(image, tmp_path / "a")
    assert reader.remarks(image, tmp_path / "a") == []

    monkeypatch.delenv("COPISTERIA_DEVICE")
    ran.clear()
    good = 9
    with pytest.raises(RuntimeError, match="2 times: CUDA out of memory"):
        engines.CopisteriaRecognizer().recognize_page(image, tmp_path / "b")
    assert len(ran) == 2


def test_a_page_is_never_read_on_the_processor_because_the_card_is_gone(tmp_path, monkeypatch):
    """2026-12-31: with the card gone every page went to the processor, unsaid.
    A page the card fails on may; a card that is not there stops the reading."""
    import pytest

    from sheeets.recognize import engines

    ran, there = [], ["", "CUDA finds no card (error 100)"]

    def run(argv, env=None, **_kwargs):
        ran.append((env or {}).get("COPISTERIA_DEVICE"))
        raise engines.subprocess.CalledProcessError(1, argv, "", "this torch can see no GPU")

    monkeypatch.setattr(engines.subprocess, "run", run)
    monkeypatch.setattr(engines, "RETRY_AFTER", 0)
    monkeypatch.setattr(engines.card, "missing", lambda: there.pop(0))
    monkeypatch.setenv("COPISTERIA_DEVICE", "cuda")
    with pytest.raises(engines.card.CardGone, match="no card"):
        engines.CopisteriaRecognizer().recognize_page(tmp_path / "page001.png", tmp_path / "a")
    assert ran == [None]


def test_asking_for_a_card_says_why_there_is_none(monkeypatch):
    """The real question, on a machine whose driver library is not to be found."""
    from sheeets.recognize import card

    monkeypatch.setattr(card, "_ASK", card._ASK.replace("nvcuda.dll", "none.dll").replace("libcuda.so.1", "none.so"))
    assert card.missing() == "the NVIDIA driver's library is not here"


def test_another_evidence_model_is_asked_for_by_name_and_only_then(tmp_path, monkeypatch):
    """`SHEEETS_COPISTERIA_MODEL` hands Copisteria's `--model` a checkpoint;
    unset, nothing is passed and it reads with the weights it ships with, as
    every figure before 2026-11-30 was read."""
    from sheeets.recognize.engines import CopisteriaRecognizer

    calls: list = []
    _copisteria_that_writes(monkeypatch, calls)
    image = tmp_path / "page001.png"
    image.write_bytes(b"")
    monkeypatch.delenv("SHEEETS_COPISTERIA_MODEL", raising=False)
    CopisteriaRecognizer().recognize_page(image, tmp_path / "a")
    assert "--model" not in calls[0]
    weights = tmp_path / "percussion.pt"
    monkeypatch.setenv("SHEEETS_COPISTERIA_MODEL", str(weights))
    CopisteriaRecognizer().recognize_page(image, tmp_path / "b")
    assert calls[1][calls[1].index("--model") + 1] == str(weights.resolve())
    CopisteriaRecognizer(detector="2m").recognize_page(image, tmp_path / "c")
    assert "--detector" in calls[2] and "--model" in calls[2]


def test_a_reading_kept_from_one_evidence_model_is_not_reused_under_another(tmp_path, monkeypatch):
    """`--reuse` asks only whether the page's file is there, and a file does
    not say which weights wrote it.  A GPU and a CPU reading already differ by
    a bar in a few hundred (2026-11-30) and must not be mixed; two models
    differ by far more.  The folder is stamped with the model's name, a
    reading stamped otherwise is not offered, and reading into such a folder
    empties it first."""
    from sheeets.recognize.engines import CopisteriaRecognizer

    calls: list = []
    _copisteria_that_writes(monkeypatch, calls)
    one, two = tmp_path / "page001.png", tmp_path / "page002.png"
    one.write_bytes(b""), two.write_bytes(b"")
    out = tmp_path / "xml"
    monkeypatch.delenv("SHEEETS_COPISTERIA_MODEL", raising=False)
    engine = CopisteriaRecognizer()
    engine.recognize_page(one, out)
    engine.recognize_page(two, out)
    assert engine.cached_page(one, out) is not None

    monkeypatch.setenv("SHEEETS_COPISTERIA_MODEL", str(tmp_path / "percussion.pt"))
    assert engine.cached_page(one, out) is None
    engine.recognize_page(one, out)
    assert engine.cached_page(one, out) is not None
    assert not (out / "page002.musicxml").exists()       # the other model's page went with the stamp

    monkeypatch.delenv("SHEEETS_COPISTERIA_MODEL")
    assert engine.cached_page(one, out) is None


def test_two_files_for_a_page_written_at_the_same_moment_give_the_prepared_one(tmp_path):
    """A cache copied from an older run holds `page001.reading.json` beside
    `page001-deskew.reading.json` with one timestamp.  The plain one was
    picked, and on two photocopied percussion pieces the page's own time and
    clef were then not set: 17,057 notes right of 18,319 against 17,089."""
    import os
    from sheeets.recognize.engines import page_file
    plain = tmp_path / "page001.reading.json"
    level = tmp_path / "page001-deskew.reading.json"
    for path in (level, plain):
        path.write_text("{}")
        os.utime(path, (1_700_000_000, 1_700_000_000))
    assert page_file(tmp_path, 1, ".reading.json") == level
