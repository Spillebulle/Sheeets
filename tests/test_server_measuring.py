"""The measuring runs kept on the server, and the stress piece they measure.

A run is posted as it begins, its line put between steps and its results at
the end (`app/src/lib/measure.svelte.ts`); a signed-in device or the
developers' feedback token reads them, newest first."""

from xml.etree import ElementTree as ET

import pytest

from sheeets import instruments, sounding, stress, stress_part, texts
from sheeets.server import auth, measuring
from tests.test_server_api import client, settings, signed_in  # noqa: F401


def begin(client, **more):
    body = {"tag": "t1", "options": {"actions": ["mode"], "piece": "stress"},
            "facts": {"app version": "0.6.3", "screen": "800 x 1280"}, "line": "Starting.", **more}
    return client.post("/api/measurements", json=body)


def test_a_run_is_posted_as_it_begins_and_its_results_put_at_the_end(signed_in):
    run = begin(signed_in).json()["id"]
    assert signed_in.get(f"/api/measurements/{run}").json()["state"] == "running"
    assert signed_in.put(f"/api/measurements/{run}", json={"line": "As it is: opening the piece."}).status_code == 204
    assert signed_in.get("/api/measurements").json()[0]["line"] == "As it is: opening the piece."
    detail = {"samples": [{"action": "mode", "ms": 110}]}
    signed_in.put(f"/api/measurements/{run}", json={"state": "done", "text": "mode  median 110 ms", "detail": detail})
    whole = signed_in.get(f"/api/measurements/{run}").json()
    assert (whole["state"], whole["text"], whole["detail"]) == ("done", "mode  median 110 ms", detail)
    assert whole["facts"]["screen"] == "800 x 1280" and whole["app_version"] == "0.6.3"
    assert whole["device"] == "laptop"
    assert signed_in.get(f"/api/measurements/{run}?text=1").text == "mode  median 110 ms"


def test_runs_are_listed_newest_first_without_their_results_and_found_by_tag(signed_in):
    first = begin(signed_in, tag="a", text="one").json()["id"]
    second = begin(signed_in, tag="b", text="two").json()["id"]
    listed = signed_in.get("/api/measurements").json()
    assert [r["id"] for r in listed] == [second, first]
    assert "text" not in listed[0] and "detail" not in listed[0]
    assert [r["id"] for r in signed_in.get("/api/measurements?tag=a").json()] == [first]
    assert signed_in.get("/api/measurements/latest").json()["id"] == second
    assert signed_in.get("/api/measurements/latest?tag=a").json()["text"] == "one"


def test_the_developers_feedback_token_reads_runs_and_cannot_post_them(signed_in, client):
    run = begin(signed_in).json()["id"]
    store = client.app.state.store
    with store.db() as db:
        account = db.execute("SELECT id FROM accounts").fetchone()[0]
    reader = {"Authorization": f"Bearer {auth.new_token(store, account, 'dev', kind='feedback')}"}
    assert client.get(f"/api/measurements/{run}", headers=reader).status_code == 200
    assert client.get("/api/measurements", headers=reader).json()[0]["id"] == run
    assert client.post("/api/measurements", json={}, headers=reader).status_code == 401
    assert client.put(f"/api/measurements/{run}", json={"line": "x"}, headers=reader).status_code == 401


def test_a_run_needs_a_known_state_and_another_account_cannot_see_it(signed_in, client):
    assert begin(signed_in, state="half done").status_code == 422
    run = begin(signed_in).json()["id"]
    store = client.app.state.store
    other = "acct-other"
    with store.db() as db:      # (a server has one account; a second is put in by hand)
        db.execute("INSERT INTO accounts VALUES (?,?,?,?)", (other, "someone", "x", 0))
    them = {"Authorization": f"Bearer {auth.new_token(store, other, 'theirs')}"}
    assert client.get(f"/api/measurements/{run}", headers=them).status_code == 404
    assert client.get("/api/measurements", headers=them).json() == []
    assert client.get("/api/measurements/latest", headers=them).status_code == 404


def test_only_the_newest_runs_are_kept(signed_in, monkeypatch):
    monkeypatch.setattr(measuring, "KEEP", 3)
    made = [begin(signed_in).json()["id"] for _ in range(5)]
    assert [r["id"] for r in signed_in.get("/api/measurements?limit=10").json()] == made[:1:-1]


def test_a_run_is_deleted(signed_in):
    run = begin(signed_in).json()["id"]
    assert signed_in.delete(f"/api/measurements/{run}").status_code == 204
    assert signed_in.get(f"/api/measurements/{run}").status_code == 404


def test_the_pieces_to_measure_are_served_to_a_device(signed_in):
    answer = signed_in.get("/api/measure/score.musicxml")
    assert answer.status_code == 200 and answer.content == stress.musicxml()
    assert signed_in.get("/api/measure/part.musicxml").content == stress_part.musicxml()
    assert signed_in.get("/api/measure/stress.musicxml").status_code == 404


def test_what_is_kept_can_be_made_from_another_thing_kept():
    """The original is made from the piece inside the same lock: a plain lock
    hung the first measuring run on the PC, fetching both at once."""
    kept = measuring.Originals()
    assert kept.get("pdf", lambda: kept.get("musicxml", lambda: b"<score/>") + b" drawn") == b"<score/> drawn"
    assert kept.get("pdf", lambda: b"made again") == b"<score/> drawn"


def test_measuring_needs_a_token(client):
    for path in ["/api/measurements", "/api/measurements/latest", "/api/measure/part.musicxml", "/api/measure/score.pdf"]:
        assert client.get(path).status_code == 401


# ------------------------------------------------------------ the stress piece


@pytest.fixture(scope="module")
def piece():
    return ET.fromstring(stress.musicxml())


def test_the_stress_piece_is_the_same_every_time():
    assert stress.musicxml(24) == stress.musicxml(24)


def test_every_bar_of_every_voice_adds_up(piece):
    adds_up(piece)


def adds_up(piece):
    for part in piece.findall("part"):
        beats = beat_type = None
        for measure in part.findall("measure"):
            time = measure.find("attributes/time")
            if time is not None:
                beats, beat_type = int(time.findtext("beats")), int(time.findtext("beat-type"))
            want = stress.DIV if measure.get("implicit") == "yes" else beats * stress.WHOLE // beat_type
            sums: dict[str, int] = {}
            for note in measure.findall("note"):
                if note.find("chord") is None and note.find("grace") is None:
                    sums[note.findtext("voice")] = sums.get(note.findtext("voice"), 0) + int(note.findtext("duration"))
            assert all(s == want for s in sums.values()), (part.get("id"), measure.get("number"), sums, want)


def test_the_stress_piece_holds_every_feature_it_says(piece):
    text = stress.musicxml().decode()
    wanted = ["<staff-lines>1</staff-lines>", "<staves>2</staves>", "<multiple-rest>", '<measure-repeat type="start">1',
              '<measure-repeat type="start">2', '<repeat direction="forward"', '<repeat direction="backward" times="3"',
              '<ending number="2"', "<segno", "<coda", "D.S. al Coda", "To Coda", '<sound fine="yes"',
              "<metronome>", '<sound tempo="', "<rehearsal", "<wedge", '<octave-shift type="down"', '<pedal type="start"',
              "<harmony>", "<lyric", "<cue/>", '<grace slash="yes"/>', "<arpeggiate/>", '<tied type="let-ring"/>',
              "<glissando", "<slide", "<wavy-line", "<fingering", '<fermata', "<sfz/>", "<tremolo", 'type="unmeasured"',
              "<midi-unpitched>", "<unpitched>", "text-instrument", "<credit-type>title", '<print new-system="yes"/>',
              '<print new-page="yes"/>', 'implicit="yes"', "<type>whole</type>",
              "<type>64th</type>", "<dot/><dot/>", "<actual-notes>5", "<actual-notes>6", "<actual-notes>7",
              "<actual-notes>3", '<beam number="4">']
    wanted += [f"<{a}/>" for a in stress.ARTICULATIONS + stress.TECHNICAL]
    wanted += [f"<{o}/>" for o in stress.ORNAMENTS if o != "trill-mark"] + ["<trill-mark/>"]
    wanted += [f"<notehead>{h}</notehead>" for h in stress.HEADS] + ['parentheses="yes"']
    wanted += [f"<{d}/></dynamics>" for d in stress.DYNAMICS]
    wanted += [f"<bar-style>{s}</bar-style>" for s in ("light-light", "dashed", "dotted", "heavy", "tick", "short",
                                                       "light-heavy", "heavy-light")]
    wanted += [f"<beats>{b}</beats><beat-type>{t}</beat-type>" for b, t in stress.METRES]
    wanted += [f"<fifths>{k}</fifths>" for k in stress.KEYS]
    missing = [w for w in wanted if w not in text]
    assert not missing, missing
    assert len(piece.findall("part")) == len(stress.PARTS) == 11
    assert len(piece.find("part").findall("measure")) == stress.BARS


def test_the_stress_piece_is_played_with_a_sound_for_every_part(piece):
    heard = sounding.sound(ET.ElementTree(piece))
    assert len(heard["parts"]) == 11 and heard["notes"] and heard["rolls"]
    assert {"vibraphone", "glockenspiel", "marimba", "timpani", "kit", "piano"} <= {p["sound"] for p in heard["parts"]}


def test_a_page_of_verovio_is_made_flat_for_the_pdf():
    svg = ('<svg width="2100px" height="2970px"><style>path {stroke:currentColor}</style>'
           '<svg class="definition-scale" color="black" viewBox="0 0 21000 29700"><path d="M0 0" fill="currentColor"/>'
           '<g id="a" class="pb placeholder"><ellipse cx="3" cy="4" rx="90" ry="90" /></g>'
           '<text x="3" y="4" font-size="0px" />'
           '<text x="1" font-size="0px">\n  <tspan class="text">\n    <tspan font-size="405px">Piano</tspan>\n  </tspan>\n</text>'
           '</svg></svg>')
    flat = stress.flat(svg, 2100)
    assert '<g transform="scale(0.1)" stroke="black" color="black">' in flat
    assert flat.count("<svg") == 1 and flat.endswith("</g></svg>") and "currentColor" not in flat
    assert "ellipse" not in flat
    assert '<text stroke="none" x="1"><tspan class="text"><tspan font-size="405px">Piano</tspan></tspan></text>' in flat


# ------------------------------------------------------------ the part


@pytest.fixture(scope="module")
def part():
    return ET.fromstring(stress_part.musicxml())


def test_the_part_is_the_same_every_time():
    assert stress_part.musicxml(5) == stress_part.musicxml(5)


def test_every_bar_of_the_part_adds_up(part):
    adds_up(part)


def test_the_part_holds_every_feature_it_says(part):
    text = stress_part.musicxml().decode()
    wanted = ["<staff-lines>1</staff-lines>", "<staff-lines>5</staff-lines>", '<measure-repeat type="start">1',
              '<measure-repeat type="start">2', '<repeat direction="forward"', '<repeat direction="backward" times="3"',
              '<ending number="2"', "<metronome>", '<sound tempo="', '<rehearsal enclosure="rectangle">AA<', "<wedge",
              '<tremolo type="single">3', '<tremolo type="unmeasured">', '<grace slash="yes"/>', "<fingering", "<accent/>",
              "<strong-accent/>", "<glissando", "<chord/>", "<type>32nd</type>", '<print new-system="yes"/>',
              "<clef><sign>G</sign><line>2</line></clef>", "<clef><sign>F</sign><line>4</line></clef>",
              "<clef><sign>percussion</sign></clef>", "<bar-style>light-light</bar-style>", "<credit-type>part name"]
    wanted += [f"<actual-notes>{n}</actual-notes>" for n in (3, 5, 6, 7)]
    wanted += [f">To {held.short}<" for held in stress_part.HELD] + [f">{held.name}<" for held in stress_part.HELD]
    missing = [w for w in wanted if w not in text]
    assert not missing, missing
    assert len(part.findall("part")) == 1
    rests = [int(r.text) for r in part.iter("multiple-rest")]
    assert min(rests) == 4 and max(rests) == 40


def test_every_instrument_the_part_names_is_one_the_app_knows():
    for held in stress_part.HELD:
        assert instruments.is_change(held.name), held.name
        assert instruments.asks_for(f"To {held.short}") and instruments.is_change(f"To {held.short}"), held.short


def test_the_part_is_played_on_every_instrument_it_asks_for(part):
    """'sticks' alone over the snare drum was played as the instrument Sticks
    (struck together), and a cymbal on the hi-hat's place as a hi-hat: both
    are written so that they are not."""
    for direction in part.iter("direction"):
        if (direction.get("id") or "").startswith("text-instrument"):
            assert texts.kind_of(direction) == "instrument"
    heard = sounding.sound(ET.ElementTree(part))
    sounds = {n[5] for n in heard["notes"]} | {s[1] for s in heard["strokes"]} | {r[2] for r in heard["rolls"]}
    # "hard mallets" on the glockenspiel and "medium mallets" on the marimba have recordings of their own
    assert {"snare", "xylophone", "tambourine", "glockenspielhard", "timpani", "tom", "vibraphone", "triangle", "suspended",
            "marimbamedium", "bass", "wood", "crotales"} <= sounds
    assert not sounds & {"sticks", "hat", "openhat"}