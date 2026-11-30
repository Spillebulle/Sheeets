"""What each note of a Verovio page means, read off its MEI.

No Verovio here: the MEI is written in each test the way Verovio 6 writes one
it has loaded from MusicXML.
"""
from xml.etree import ElementTree as ET

import labels_verovio

NS = 'xmlns="http://www.music-encoding.org/ns/mei"'


def _mei(body: str, defs: str = '<staffDef n="1" lines="5"><clef shape="perc"/></staffDef>',
         score: str = 'meter.count="4" meter.unit="4"') -> ET.Element:
    return ET.fromstring(f'<mei {NS}><score><scoreDef {score}><staffGrp>{defs}</staffGrp></scoreDef>'
                         f'<section>{body}</section></score></mei>')


def _bar(mid: str, layers: str) -> str:
    return f'<measure xml:id="{mid}"><staff n="1">{layers}</staff></measure>'


def test_a_note_s_place_in_its_bar_is_the_lengths_before_it_in_its_layer():
    """Verovio's own timing call answers in ticks of the file's divisions and
    needs a MIDI rendering first; the MEI already holds every length.  A
    triplet's three eighths take a quarter, a chord is one step, a grace
    note none."""
    notes, bars, _ = labels_verovio.meanings(_mei(_bar("m1", (
        '<layer n="1"><note xml:id="a" dur="4" loc="4"/>'
        '<tuplet num="3" numbase="2"><beam><note xml:id="b" dur="8" loc="4"/><note xml:id="c" dur="8" loc="4"/>'
        '<note xml:id="d" dur="8" loc="4"/></beam></tuplet>'
        '<note xml:id="g" dur="8" grace="unacc" loc="4"/>'
        '<chord dur="4" dots="1"><note xml:id="e" loc="2"/><note xml:id="f" loc="6"/></chord>'
        '<rest xml:id="r" dur="8"/></layer>'))))
    assert [notes[k]["src"]["onset"] for k in "abcdgefr"] == ["0", "1", "4/3", "5/3", "2", "2", "2", "7/2"]
    assert notes["c"]["src"]["tm"] == "3/2" and notes["a"]["src"]["tm"] is None
    assert notes["g"]["src"]["grace"] and notes["g"]["src"]["grace_slash"]
    assert notes["e"]["src"]["dots"] == 1 and notes["e"]["subtype"] == "quarter"
    assert notes["r"]["kind"] == "rest" and notes["r"]["subtype"] == "eighth"
    assert bars[("m1", "1")]["clef"] == "perc" and bars[("m1", "1")]["time"] == "4/4"


def test_a_staff_position_is_counted_from_the_middle_line():
    """MEI's `loc` counts from the bottom line; the reader's staff position
    is 0 on the middle line and up is positive (a five-line staff: loc 4)."""
    notes, _, _ = labels_verovio.meanings(_mei(_bar("m1", (
        '<layer n="1"><note xml:id="low" dur="4" loc="0"/><note xml:id="mid" dur="4" loc="4"/>'
        '<note xml:id="high" dur="4" loc="10"/></layer>'))))
    assert [notes[k]["pos"] for k in ("low", "mid", "high")] == [-4, 0, 6]


def test_a_change_of_time_between_bars_holds_from_the_bar_after_it():
    """A new `scoreDef` between two measures is how Verovio writes a change
    of metre or key; the bar before it keeps what it had, and a whole-bar
    rest is listed so that nothing inside its box is called a ghost."""
    body = (_bar("m1", '<layer n="1"><note xml:id="a" dur="1" loc="4"/></layer>')
            + '<scoreDef meter.count="6" meter.unit="8" keysig="2f"/>'
            + _bar("m2", '<layer n="1"><mRest xml:id="quiet"/></layer>'))
    _, bars, quiet = labels_verovio.meanings(_mei(body))
    assert bars[("m1", "1")]["time"] == "4/4" and bars[("m1", "1")]["index"] == 0
    assert bars[("m2", "1")]["time"] == "6/8" and bars[("m2", "1")]["key"] == -2
    assert quiet == {"quiet"}
