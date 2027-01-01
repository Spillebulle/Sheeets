"""Some of the instruments on one staff, still on that staff (`share`): what a
player can choose from, and what the part is without the others."""

import random
from fractions import Fraction
from xml.etree import ElementTree as ET

import pytest

from sheeets import edits, share, signs, sounding, streams, texts

LENGTH = {"w": ("whole", 16), "h": ("half", 8), "q": ("quarter", 4), "e": ("eighth", 2), "s": ("16th", 1)}
PLACE = {"b": "F4", "s": "C5", "t": "G5", "f": "A4"}        # a bass drum's space, a snare drum's, above the staff, a floor tom's


def note(said, voice="1"):
    """`q:s` a quarter on the snare drum's place, `e:bs` a chord, `q` a rest, `gs+q:b` a grace note before one; `x` crosses, `~` rolls, `(`/`)` tie."""
    grace, _, said = said.rpartition("+")
    kind, _, on = said.partition(":")
    out = []
    for one in grace.replace("g", ""):
        out.append(f"<note><grace/><unpitched><display-step>{PLACE[one][0]}</display-step><display-octave>{PLACE[one][1]}</display-octave></unpitched>"
                   f"<voice>{voice}</voice><type>eighth</type></note>")
    three = kind.endswith("3")
    name, ticks = LENGTH[kind[0]]
    ticks = Fraction(ticks * 3) * (Fraction(2, 3) if three else 1) * (Fraction(3, 2) if "." in kind else 1)
    after = (f"<duration>{int(ticks)}</duration>" + ("<tie type='stop'/>" if ")" in on else "") + ("<tie type='start'/>" if "(" in on else "")
             + f"<voice>{voice}</voice><type>{name}</type>" + ("<dot/>" if "." in kind else "")
             + ("<time-modification><actual-notes>3</actual-notes><normal-notes>2</normal-notes></time-modification>" if three else ""))
    places = [c for c in on if c in PLACE]
    if not places:
        return f"<note><rest/>{after}</note>"
    for k, one in enumerate(places):
        out.append(f"<note>{'<chord/>' if k else ''}<unpitched><display-step>{PLACE[one][0]}</display-step><display-octave>{PLACE[one][1]}</display-octave></unpitched>{after}"
                   + ("<notehead>x</notehead>" if "x" in on else "")
                   + ("<notations><ornaments><tremolo>3</tremolo></ornaments></notations>" if "~" in on and not k else "") + "</note>")
    return "".join(out)


def text(said, kind="expression"):
    return f"<direction placement='above' id='text-{kind}-9'><direction-type><words>{said}</words></direction-type></direction>"


def level(said):
    return f"<direction placement='below'><direction-type><dynamics><{said}/></dynamics></direction-type></direction>"


def part(*bars, name="Percussion", time=(4, 4), clef="<sign>percussion</sign>"):
    """Bars of words: notes as `note` has them, anything with `<` as it is, `|` between two voices."""
    out = []
    for k, bar in enumerate(bars):
        said = "".join(f"<attributes><divisions>12</divisions><key><fifths>0</fifths></key><time><beats>{time[0]}</beats><beat-type>{time[1]}</beat-type></time>"
                       f"<clef>{clef}</clef></attributes>") if not k else ""
        for v, voice in enumerate(bar if isinstance(bar, tuple) else (bar,)):
            if v:
                said += f"<backup><duration>{int(Fraction(48 * time[0], time[1]))}</duration></backup>"
            said += "".join(one if one.startswith("<") else note(one, str(v + 1)) for one in voice)
        out.append(f"<measure number='{k + 1}'>{said}</measure>")
    return ET.ElementTree(ET.fromstring(
        f"<score-partwise><part-list><score-part id='P1'><part-name>{name}</part-name></score-part></part-list><part id='P1'>{''.join(out)}</part></score-partwise>"))


REST = ["<note><rest measure='yes'/><duration>48</duration><voice>1</voice></note>"]


def bars(tree):
    """Each bar as `note` would be told it, one voice after the other."""
    one = tree.getroot().find("part")
    names = {name: key for key, (name, _) in LENGTH.items()}
    at = {"F4": "b", "C5": "s", "G5": "t", "A4": "f"}
    out = []
    for measure, frame in zip(one.findall("measure"), edits.frames(one)):
        voices = []
        for slots in streams.read(measure, frame).voices.values():
            said = []
            for slot in slots:
                head = slot.notes[0] if slot.notes else None
                if head is not None and slot.rest and head.find("rest").get("measure") == "yes":
                    said.append("rest")
                    continue
                places = "".join(at[(n.findtext("unpitched/display-step") or "") + (n.findtext("unpitched/display-octave") or "")] for n in slot.notes if n.find("rest") is None)
                said.append(("g+" if slot.graces else "") + (names[head.findtext("type")] + "." * len(head.findall("dot")) + ("3" if slot.ratio else "") if head is not None else "")
                            + (f":{places}" if places else ""))
            voices.append(" ".join(said))
        out.append(" | ".join(voices))
    return out


def rows(tree, **more):
    return share.rows(tree, "P1", **more)


def without(tree, *what):
    """The part without the rows that are these instruments, by name or by guess."""
    found = [r.key for r in rows(tree) if (r.instrument or r.perhaps) in what]
    assert found
    return share.only(tree, "P1", found)


def said(tree):
    return [(k + 1, texts.spelled(d)) for k, m in enumerate(tree.getroot().iter("measure")) for d in texts.of_bar(m)]


def levels(tree):
    return [(k + 1, d.find("direction-type/dynamics")[0].tag) for k, m in enumerate(tree.getroot().iter("measure")) for d in m.findall("direction")
            if d.find("direction-type/dynamics") is not None]


# ---------------------------------------------------------------- what there is


def test_an_instrument_named_over_the_staff_is_a_row_and_its_passages_are_one():
    tree = part([text("S.D.", "instrument"), "q:s", "q:s", "h"], [text("Tri.", "instrument"), "w:t"], [text("S.D.", "instrument"), "w:s"])
    assert [(r.instrument, r.where, r.bars, r.notes) for r in rows(tree)] == [("snare", "", [0, 2], 3), ("triangle", "", [1], 1)]


def test_where_nothing_is_named_a_row_is_a_place_with_a_guess_beside_it():
    first, second = rows(part(["q:b", "q:s", "q:b", "q:s"]))
    assert (first.instrument, first.perhaps, first.where) == (None, "bass", "lowest space")
    assert (second.instrument, second.perhaps, second.where) == (None, "snare", "third space")


def test_one_line_on_both_sides_of_a_named_change_is_two_rows():
    """The third space is the snare drum until "Toms"; after it, it need not be."""
    tree = part(["q:b", "q:s", "q:b", "q:s"], [text("Toms", "instrument"), "q:b", "q:s", "q:f", "q:tx"])
    third = [r for r in rows(tree) if r.where == "third space"]
    assert [(r.bars, r.under) for r in third] == [([0], "Percussion"), ([1], "Toms")]


def test_the_same_name_said_again_is_no_change():
    tree = part([text("Toms", "instrument"), "q:b", "q:s", "q:f", "q:tx"], [text("Toms", "instrument"), "q:b", "q:s", "q:f", "q:tx"])
    assert [r.bars for r in rows(tree)] == [[0, 1]] * 4


def test_a_change_that_was_not_understood_is_said_on_the_rows_it_may_end():
    tree = part(["q:b", "q:s", "h"], [text("To Zorblax", "instrument"), "q:b", "q:s", "h"], ["q:b", "h."])
    assert [r.missed for r in rows(tree)] == [[{"measure": 1, "text": "To Zorblax"}]] * 2
    doubt = {"kind": "instrument", "part": "P1", "measure": 2, "text": "T mb", "written": False}
    assert [[m["text"] for m in r.missed] for r in rows(tree, doubts=[doubt])] == [["To Zorblax", "T mb"], ["To Zorblax"]]


def test_a_rim_shot_is_the_snare_drums_and_two_names_on_two_usual_places_are_settled():
    assert [r.instrument for r in rows(part([text("S.D.", "instrument"), "q:s", "q:sx", "h"]))] == ["snare"]
    assert {(r.instrument, r.where) for r in rows(part(["q:b", "q:s", "h"], name="Snare Drum, Bass Drum"))} == {("snare", ""), ("bass", "")}


def test_an_old_drums_part_in_the_bass_clef_goes_by_place():
    tree = part(["q:b", "q:s", "q:b", "q:s"], clef="<sign>F</sign><line>4</line>", name="Drums ad lib")
    for one, step, octave in zip(tree.getroot().iter("note"), "AEAE", "2323"):
        one.remove(one.find("unpitched"))
        one.insert(0, ET.fromstring(f"<pitch><step>{step}</step><octave>{octave}</octave></pitch>"))
    tree.getroot().find(".//part-name").text = "Part 1"
    assert [(r.perhaps, r.where) for r in rows(tree)] == [("bass", "lowest space"), ("snare", "third space")]


# ------------------------------------------------------------- rests and beams


@pytest.mark.parametrize("was, now", [
    (["e:s", "e:s", "q:b", "e:s", "e:b", "q:b"], "e:s e:s q e:s e q"),        # the musician's own example
    (["q:b", "q:b", "q:s", "q:s"], "h q:s q:s"),                              # a half rest for the first half of the bar
    (["q:s", "q:b", "q:b", "q:s"], "q:s q q q:s"),                            # never over the middle
    (["e", "e:b", "q:s", "h:s"], "q q:s h:s"),                                # a printed rest in the same beat joins
    (["q", "q:b", "h:s"], "q q h:s"),                                         # and one in another beat stays as printed
    (["s:s", "s:b", "s:b", "s:s", "q:s", "h:s"], "s:s s s s:s q:s h:s"),
    (["e3:s", "e3:b", "e3:s", "q:s", "h:s"], "e3:s e3 e3:s q:s h:s"),         # what is left of a triplet stays one
    (["e3:b", "e3:b", "e3:b", "q:s", "h:s"], "q q:s h:s"),                    # and nothing left of one is a plain rest
    (["q:bs", "q:b", "h:bs"], "q:s q h:s"),                                   # out of a chord, the other head stays
    (["q", "q:b", "h"], "rest"),
])
def test_the_holes_are_rests_that_show_the_beats(was, now):
    assert bars(without(part(was, ["w:s"]), "bass").tree) == [now, "w:s"]


def test_a_bar_of_three_has_no_half_rest_and_one_of_six_eighths_dotted_ones():
    assert bars(without(part(["q:b", "q:b", "q:s"], time=(3, 4)), "bass").tree) == ["q q q:s"]
    assert bars(without(part(["q.:b", "e:s", "e:b", "e:b"], time=(6, 8)), "bass").tree) == ["q. e:s e e"]


def test_one_voice_is_left_without_the_others_rests_or_stems():
    tree = part((["e", "e:s", "e", "e:s", "h"], ["q:b", "q:b", "h:b"]))
    for one in tree.getroot().iter("note"):
        if one.find("unpitched") is not None:
            edits._set(one, "stem", "up")
    made = without(tree, "bass").tree
    assert bars(made) == ["e e:s e e:s h"] and made.getroot().find(".//stem") is None
    assert bars(without(tree, "snare").tree) == ["q:b q:b h:b"]


def test_a_beam_goes_on_over_a_rest_and_a_triplet_shows_its_bracket():
    tree = part(["s:s", "s:b", "s:s", "s:s", "e3:s", "e3:b", "e3:s", "h:s"])
    for k, kind in ((4, "start"), (6, "stop")):
        edits._notations(tree.getroot().findall(".//note")[k]).append(ET.Element("tuplet", type=kind, number="1"))
    for n, word in zip(tree.getroot().iter("note"), ("begin", "continue", "continue", "end", "begin", "continue", "end")):
        edits._place(n, ET.fromstring(f"<beam number='1'>{word}</beam>"))
    made = without(tree, "bass").tree
    beams = [n.findtext("beam") for n in made.getroot().iter("note")]
    assert beams[:4] == ["begin", None, "continue", "end"]
    assert made.getroot().find(".//tuplet[@type='start']").get("bracket") == "yes"


def test_a_bar_nothing_is_taken_from_is_the_same_to_the_last_element():
    tree = part(["q:s", "q", "e", "e", "q:s"], ["q:b", "h."], ["q:s", "q", "q", "q:s"])
    before = [ET.tostring(m) for m in tree.getroot().iter("measure")]
    after = [ET.tostring(m) for m in without(tree, "bass").tree.getroot().iter("measure")]
    assert after[0] == before[0] and after[2] == before[2] and after[1] != before[1]


def test_a_flam_goes_with_its_note_and_a_snares_drag_into_a_bass_drum_stays_and_is_asked_about():
    assert bars(without(part(["gs+q:s", "h.:b"]), "snare").tree) == ["q h.:b"]
    made = without(part(["q:s", "gs+q:b", "h:s"]), "bass")
    assert bars(made.tree) == ["q:s g+q h:s"] and len(made.said) == 1


def test_a_tie_over_the_barline_goes_or_stays_whole():
    tree = part(["h:b", "h:s(~"], ["q:s)", "h.:b"])
    made = without(tree, "bass").tree
    assert [t.get("type") for t in made.getroot().iter("tie")] == ["start", "stop"]
    assert made.getroot().find(".//tremolo") is not None
    assert without(tree, "snare").tree.getroot().find(".//tie") is None


def test_the_roll_of_a_chord_stays_with_what_is_left_of_it():
    made = without(part(["h:bs~", "h:s"]), "bass").tree
    assert made.getroot().find(".//tremolo") is not None and made.getroot().find(".//chord") is None


def test_a_fermata_stays_on_the_rest():
    tree = part(["w:b"], ["w:s"])
    edits._notations(tree.getroot().find(".//note")).append(ET.Element("fermata"))
    made = without(tree, "bass").tree
    assert made.getroot().find("part/measure/note/rest/../notations/fermata") is not None


# ------------------------------------------------------------- over many bars


def test_empty_bars_are_one_counted_rest_broken_where_a_printed_part_breaks_it():
    mark = "<direction><direction-type><rehearsal>B</rehearsal></direction-type></direction>"
    tree = part(["w:s"], ["w:b"], REST, ["w:b"], [mark, "w:b"], ["w:b"], ["w:s"])
    made = without(tree, "bass").tree
    assert signs.rests_joined(made.getroot().find("part")) == [(1, 3), (4, 2)]


def test_a_name_that_goes_does_not_cut_a_rest():
    tree = part([text("S.D.", "instrument"), "w:s"], REST, [text("Tri.", "instrument"), "w:t"], REST, [text("S.D.", "instrument"), "w:s"])
    made = without(tree, "triangle").tree
    assert signs.rests_joined(made.getroot().find("part")) == [(1, 3)]


def test_a_bar_with_nothing_in_it_was_not_read_and_is_no_rest():
    tree = part(["w:b"], [], ["w:b"], ["w:b"], ["w:s"])
    made = without(tree, "bass").tree
    assert signs.rests_joined(made.getroot().find("part")) == [(2, 2)]
    assert len(made.getroot().findall("part/measure")[1]) == 0


def test_a_repeat_sign_stays_over_a_bar_that_still_has_notes_and_is_a_rest_over_one_that_has_none():
    sign = "<attributes><measure-style><measure-repeat type='{}'>1</measure-repeat></measure-style></attributes>"
    tree = part(["h:b", "h:s"], [sign.format("start")], [sign.format("stop"), "w:b"], [sign.format("start")], [sign.format("stop"), "w:s"])
    made = without(tree, "bass")
    found = made.tree.getroot().findall("part/measure")
    assert found[1].find(".//measure-repeat") is not None
    assert found[3].find(".//measure-repeat") is None and bars(made.tree)[2:4] == ["rest", "rest"]


# -------------------------------------------------------- names, words, levels


def test_a_name_stands_only_where_a_chosen_instrument_begins():
    tree = part([text("S.D.", "instrument"), "w:s"], [text("To Tri.", "instrument"), "w"], ["w:t"], [text("To S.D.", "instrument"), "w"], ["w:s"],
                [text("To Tamb.", "instrument"), "w"], ["w:t"])
    assert said(without(tree, "triangle", "tambourine").tree) == [(1, "S.D.")]
    assert said(without(tree, "snare").tree) == [(2, "Tri."), (6, "To Tamb.")]      # nothing to change from at the first
    assert said(without(tree, "tambourine").tree) == [(1, "S.D."), (2, "To Tri."), (4, "To S.D.")]


def test_two_names_in_one_text_keep_the_chosen_one():
    tree = part([text("S.D. + B.D.", "instrument"), "q:s", "q:b", "h"], ["w"])
    assert said(without(tree, "bass").tree) == [(1, "S. Dr.")]


def test_how_to_play_goes_with_the_notes_and_other_words_stay_and_are_asked_about():
    tree = part(["q:s", text("soft mallets"), "q:b", "h"], ["q:s", text("cantabile"), "q:b", "h"], ["q:s", text("2nd time only"), "q:b", "h"])
    made = without(tree, "bass")
    assert said(made.tree) == [(2, "cantabile"), (3, "2nd time only")]
    assert [d["measure"] for d in made.said] == [1]


def test_the_level_in_force_is_written_where_the_player_enters_and_asked_about():
    tree = part(["w:s"], [level("mf"), "w:b"], ["w"], ["w:s"])
    made = without(tree, "bass")
    assert levels(made.tree) == [(4, "mf")] and [d["measure"] for d in made.said] == [3]


def test_a_level_the_player_has_or_gets_is_not_carried():
    assert levels(without(part([level("f"), "w:b"], [level("p"), "w:s"]), "bass").tree) == [(2, "p")]
    made = without(part([level("f"), "w:s"], ["w"], ["w:s"]  , ["w:b"]), "bass")
    assert levels(made.tree) == [(1, "f")] and not made.said
    # the same bar: it stands where it stood
    made = without(part([level("f"), "q:b", "h.:s"]), "bass")
    assert levels(made.tree) == [(1, "f")] and not made.said


def test_a_level_after_another_one_that_went_is_said_again():
    """Real case: f, mf under a cymbal alone, f at the next entry."""
    tree = part([level("f"), "w:s"], [level("mf"), "w:b"], [level("f"), "q:b", "h.:s"])
    assert levels(without(tree, "bass").tree) == [(1, "f"), (3, "f")]


def test_a_part_called_after_its_instruments_is_called_after_those_it_has():
    made = without(part(["q:b", "q:s", "h"], name="Snare Drum, Bass Drum"), "bass").tree
    assert made.getroot().findtext(".//part-name") == "Snare drum"


# ------------------------------------------------------------------ nothing lost


def test_nothing_is_guessed_about_what_was_not_spoken_of():
    tree = part(["q:b", "q:s", "q:t", "q:f"])
    keys = [r.key for r in rows(tree)]
    assert share.only(tree, "P1", [keys[0]]).kept == 3
    with pytest.raises(share.Refused):
        share.only(tree, "P1", ["at:9:1:5:normal"])
    with pytest.raises(share.Refused):
        share.only(tree, "P1", keys)


def test_chosen_and_left_out_are_all_the_notes_and_each_sounds_as_it_did():
    """Forty made-up parts with names, chords, voices and triplets: every note is in just one of two halves, and plays the recording it played."""
    rng = random.Random(7)
    for _ in range(40):
        out = []
        for _bar in range(12):
            beats = []
            for _beat in range(4):
                spell = rng.choice((["q"], ["e", "e"], ["e", "s", "s"], ["e3", "e3", "e3"], ["s", "s", "s", "s"]))
                beats += [one + rng.choice(("", ":s", ":b", ":bs", ":t", ":fx", ":sx", ":tx")) for one in spell]
            if rng.random() < 0.3:
                beats.insert(0, text(rng.choice(("S.D.", "To Tri.", "Toms", "B.D. + S.D.", "Kit", "Tamb.", "To Perc.")), "instrument"))
            out.append((beats, ["h:b", "h"]) if rng.random() < 0.3 else beats)
        tree = part(*out)
        keys = [r.key for r in rows(tree)]
        leave = set(rng.sample(keys, max(1, len(keys) // 2)))
        if leave == set(keys):
            continue
        whole = share._Part(tree, tree.getroot().find("part"))
        halves = [share.only(tree, "P1", leave), share.only(tree, "P1", set(keys) - leave)]
        assert halves[0].kept == halves[1].left and halves[0].kept + halves[1].kept == sum(r.notes for r in rows(tree))
        got = []
        for made in halves:
            one = made.tree.getroot().find("part")
            read = share._Part(made.tree, one)
            got += [(hand.bar, n.findtext("unpitched/display-step"), n.findtext("notehead"), read.exact[id(n)]) for n in one.iter("note") if (hand := read.hands.get(id(n)))]
            for measure, frame in zip(one.findall("measure"), edits.frames(one)):
                for slots in streams.read(measure, frame).voices.values():
                    assert sum((s.length for s in slots), Fraction(0)) == 4
        want = [(hand.bar, n.findtext("unpitched/display-step"), n.findtext("notehead"), whole.exact[id(n)]) for n in tree.getroot().iter("note") if (hand := whole.hands.get(id(n)))]
        assert sorted(got, key=str) == sorted(want, key=str)
        assert sorted(s[1] for made in halves for s in sounding.sound(made.tree)["strokes"]) == sorted(s[1] for s in sounding.sound(tree)["strokes"])


# What the musician found beside the page (2027-01-01).


def _without_snare(*bars, leave="is:bass", **more):
    tree = part(*bars, **more)
    made = share.only(tree, "P1", {leave})
    return made, [[("R" if n.find("rest") is not None else "N", float(Fraction(int(n.findtext("duration")), 12))) if n.tag == "note" else ("gap", float(Fraction(int(n.findtext("duration")), 12)))
                   for n in m if n.tag in ("note", "forward")] for m in made.tree.getroot().iter("measure")]


NAMES = text("S.D. + B.D.", "instrument")


def test_where_nothing_was_read_no_rest_is_written_in():
    """A snare drum's eighth the reader lost: it prints its own rests, and has neither note nor rest on the second half of beat two."""
    gap = "<forward><duration>6</duration></forward>"
    made, bars = _without_snare(([NAMES, "e", "e:s", "e", gap, "e", "e:s", "e", "e:s"], ["e:b", "e", "e:b", "e", "e:b", "e", "e:b", "e"]))
    assert bars[0] == [("R", .5), ("N", .5), ("R", .5), ("gap", .5), ("R", .5), ("N", .5), ("R", .5), ("N", .5)]
    assert [(one["measure"], "nothing was read" in one["detail"]) for one in made.said] == [(0, True)]


def test_a_voice_that_left_the_silence_to_the_other_gets_rests():
    gap = "<forward><duration>12</duration></forward>"
    made, bars = _without_snare(([NAMES, "q:s", gap, "q:s", gap], [gap, "q:b", gap, "q:b"]))
    assert bars[0] == [("N", 1), ("R", 1), ("N", 1), ("R", 1)] and made.said == []


def test_a_bar_with_a_hole_is_no_bar_of_rest_and_cuts_a_long_one():
    hidden = note("h.").replace("<note>", "<note print-object='no'>")
    made, bars = _without_snare([NAMES, "q:s", "q", "h"], ["w:b"], ["q:b", hidden], ["w:b"], ["w:b"])
    assert bars[2] == [("R", 1), ("R", 1), ("R", 2)]
    assert [n.get("print-object") for n in made.tree.getroot().findall("part/measure")[2].iter("note")] == [None, "no", "no"]
    assert dict(signs.rests_joined(made.tree.getroot().find("part"))) == {3: 2}
    assert [one["measure"] for one in made.said] == [2]


def test_hidden_bars_within_a_printed_long_rest_are_bars_of_it():
    """The reader writes the bars of a counted rest hidden: seen on two of the three real pieces, whose rests of 8 came out as 4 and 4."""
    count = "<attributes><measure-style><multiple-rest>3</multiple-rest></measure-style></attributes>"
    hidden = REST[0].replace("<note>", "<note print-object='no'>")
    made, _ = _without_snare([NAMES, "q:s", "q", "h"], ["w:b"], [count, REST[0]], [hidden], [hidden], [hidden])
    notes = [bar.find("note").get("print-object") for bar in made.tree.getroot().findall("part/measure")]
    assert dict(signs.rests_joined(made.tree.getroot().find("part"))) == {1: 4} and notes == [None] * 5 + ["no"] and made.said == []


def test_a_hole_no_plain_rest_can_write_is_still_one():
    """A real part was refused altogether for one such bar."""
    gap = lambda ticks: f"<forward><duration>{ticks}</duration></forward>"       # noqa: E731
    made, _ = _without_snare([NAMES, "q:s", "q", "h"], ["q:b", gap(5), "h", gap(7)], ["q:b", gap(5), "q:s", gap(19)])
    bar = made.tree.getroot().findall("part/measure")[1]
    assert {n.get("print-object") for n in bar.findall("note")} == {"no"} and sum(int(n.findtext("duration")) for n in bar.findall("note")) == 48
    assert [one["measure"] for one in made.said] == [1, 2] and made.kept == 2


def test_a_level_at_the_end_of_a_roll_goes_with_the_roll():
    made, _ = _without_snare([NAMES, "q:s", "q", "h"], ["h:b~", level("ff"), "h"], ["w"], [level("p"), "w:s"])
    assert [n.tag for n in made.tree.getroot().iterfind(".//dynamics/*")] == ["p"]


def test_the_beams_are_the_originals():
    """Eighths beamed over two beats stay so, also over a rest that is new; those with flags keep their flags."""
    beam = lambda said, word: note(said).replace("</note>", f"<beam number='1'>{word}</beam></note>")       # noqa: E731
    made, _ = _without_snare([NAMES, beam("e:s", "begin"), beam("e:b", "continue"), beam("e:b", "continue"), beam("e:s", "end"), "e:s", "e:s", "e:b", "e"])
    assert [n.findtext("beam") for n in made.tree.getroot().iter("note") if n.find("rest") is None] == ["begin", "end", None, None]


def test_a_hairpin_begins_with_the_player_within_its_bar():
    wedge = lambda kind: f"<direction><direction-type><wedge type='{kind}'/></direction-type></direction>"       # noqa: E731
    made, _ = _without_snare([NAMES, wedge("crescendo"), "q:b", "q:s", "q:s", wedge("stop"), "q:s"])
    bar = made.tree.getroot().find("part/measure")
    order = [n.find("direction-type/wedge").get("type") if n.tag == "direction" and n.find("direction-type/wedge") is not None else "rest" if n.find("rest") is not None else "note"
             for n in bar if n.tag == "note" or n.tag == "direction" and n.find("direction-type/wedge") is not None]
    assert order == ["rest", "crescendo", "note", "note", "stop", "note"] and made.said == []


def test_a_hairpin_on_a_rest_after_a_note_that_went_begins_with_the_player_too():
    wedge = lambda kind: f"<direction><direction-type><wedge type='{kind}'/></direction-type></direction>"       # noqa: E731
    made, _ = _without_snare([NAMES, "e:b", wedge("crescendo"), "e", "q:s", "q:s", wedge("stop"), "q:s"])
    order = ["rest" if n.find("rest") is not None else "note" if n.tag == "note" else n.find("direction-type/wedge").get("type")
             for n in made.tree.getroot().find("part/measure") if n.tag == "note" or n.find("direction-type/wedge") is not None]
    assert order == ["rest", "crescendo", "note", "note", "stop", "note"]
