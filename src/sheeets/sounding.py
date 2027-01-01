"""What a piece sounds like, as times: for playing it back.

`played` is the bars in the order they are played, with repeats, endings and
the signs that send a player somewhere.  `sound` is every note and stroke in
seconds.  How they sound is the player's (`app/src/lib/player.ts`).

It is for hearing what is written, not a performance: the tempo is the last
metronome mark (or what the words usually mean), a fermata is not held and a
ritardando does not slow down.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from fractions import Fraction
from xml.etree import ElementTree as ET

from . import edits, front_matter, instruments, papers, streams, texts

ZERO = Fraction(0)
MOST_BARS = 6000
STEPS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
LEVELS = {"pppp": 20, "ppp": 28, "pp": 38, "p": 50, "mp": 62, "mf": 74, "f": 90, "ff": 106, "fff": 118, "ffff": 126,
          "n": 12, "fp": 50, "sfp": 50, "pf": 90}
SUDDEN = {"sf", "sfz", "sffz", "fz", "rf", "rfz", "fp", "sfp"}      # louder there, and not after it
_UNIT = {"♩": Fraction(1), "♪": Fraction(1, 2), "1/1": Fraction(4), "1/2": Fraction(2), "1/4": Fraction(1),
         "1/8": Fraction(1, 2), "1/16": Fraction(1, 4)}
_SPEED = [("prestissimo", 190), ("presto", 176), ("vivacissimo", 166), ("vivace", 156), ("allegro vivace", 150),
          ("allegro molto", 144), ("allegretto", 112), ("allegro", 132), ("con fuoco", 140), ("moderato", 104),
          ("andantino", 88), ("andante", 80), ("adagietto", 72), ("adagio", 66), ("larghetto", 62), ("largo", 50),
          ("lento", 54), ("grave", 42), ("march", 112), ("slow", 60), ("fast", 140)]
_CHANGING = re.compile(r"\W*(?:poco |molto |un poco |sempre |subito )*(?:rall|rit|accel|string|allarg|slarg|morendo|calando)")


# ------------------------------------------------------------ the way through


def _jumps(measures: list[ET.Element]) -> dict[int, dict]:
    """What a bar sends a player to or is a place for: {bar: {"dacapo": ...}}.

    A rest of several bars is one sign on the page: what stands over it and
    sends a player on does so at the end of its last bar, while a segno or a
    coda there is where it begins."""
    out: dict[int, dict] = {}
    rest = -1                   # the last bar of the counted rest this one is in
    for k, measure in enumerate(measures):
        many = edits._int(measure.findtext("attributes/measure-style/multiple-rest"), 1) or 1
        if many > 1:
            rest = k
            while rest + 1 < min(k + many, len(measures)) and all(n.find("rest") is not None for n in measures[rest + 1].findall("note")):
                rest += 1
        said: dict[str, str] = {}
        for node in measure.iter("sound"):
            said.update({name: node.get(name) for name in ("dacapo", "dalsegno", "segno", "coda", "tocoda", "fine")
                         if node.get(name)})
        for tag in ("segno", "coda"):
            if measure.find(f"direction/direction-type/{tag}") is not None:
                said.setdefault(tag, tag)
        for node in measure.iterfind("direction/direction-type/words"):
            words = re.sub(r"[\s.]+", " ", (node.text or "").lower()).strip()
            if re.match(r"^(d ?c|da capo)\b", words):
                said.setdefault("dacapo", "yes")
            elif re.match(r"^(d ?s|dal segno)\b", words):
                said.setdefault("dalsegno", "segno")
            elif re.match(r"^(to|al) coda\b", words):
                said.setdefault("tocoda", "coda")
            elif words == "fine":
                said.setdefault("fine", "yes")
        for name in [name for name in said if name in ("dacapo", "dalsegno", "tocoda", "fine")] if k < rest else ():
            out.setdefault(rest, {})[name] = said.pop(name)
        if said:
            out.setdefault(k, {}).update(said)
    return out


def _repeats(parts: list[list[ET.Element]], count: int):
    """Where repeats begin and end and which endings stand over a bar.  Any
    part may say it: a reading has a sign on one staff and not on the next."""
    begins, ends, over = set(), {}, {}
    for measures in parts:
        now: set[int] | None = None
        for k in range(min(count, len(measures))):
            for line in measures[k].findall("barline"):
                repeat, ending = line.find("repeat"), line.find("ending")
                if ending is not None and ending.get("type") == "start":
                    # A number that was not read ("x") names no time: taken for a bracket, its bars were never played.
                    now = {int(n) for n in re.findall(r"\d+", ending.get("number") or "")} or None
                if repeat is not None and repeat.get("direction") == "forward":
                    begins.add(k)
                if repeat is not None and repeat.get("direction") == "backward":
                    ends[k] = max(ends.get(k, 2), edits._int(repeat.get("times"), 2) or 2)
            if now is not None:
                over.setdefault(k, set()).update(now)
            if any(e.get("type") in ("stop", "discontinue") for e in measures[k].iterfind("barline/ending")):
                now = None
    return begins, ends, over


def played(tree: ET.ElementTree) -> list[int]:
    """The bars in the order they are played.  After a D.C. or a D.S. the
    repeats are not taken again, and of endings the last is."""
    parts = [p.findall("measure") for p in edits._parts(tree)]
    if not parts or not parts[0]:
        return []
    count = len(parts[0])
    begins, ends, over = _repeats(parts, count)
    jumps: dict[int, dict] = {}
    for measures in parts:
        for k, said in _jumps(measures).items():
            jumps.setdefault(k, {}).update(said)
    out = _walk(count, begins, ends, over, jumps)
    missed = over.keys() - set(out)
    if missed:
        # A bracket no time through comes to (a "2" with no repeat before it) is none: its bars are printed music,
        # and three of 226 parts read lost such a bar without a word (2027-01-01).
        out = _walk(count, begins, ends, {k: over[k] for k in over if k not in missed}, jumps)
    return out


def _walk(count: int, begins: set[int], ends: dict[int, int], over: dict[int, set[int]], jumps: dict[int, dict]) -> list[int]:
    out: list[int] = []
    at, start, turn, again, gone = 0, 0, 1, False, set()
    while at < count and len(out) < MOST_BARS:
        if at in begins and at != start:
            start, turn = at, 1
        numbers = over.get(at)
        if numbers is not None:
            group = at                                  # the endings side by side with this one
            last = set(numbers)
            while group in over:
                last |= over[group]
                group += 1
            if (max(last) if again else turn) not in numbers:
                at += 1
                continue
        out.append(at)
        said = jumps.get(at, {})
        if again and "fine" in said:
            break
        if again and "tocoda" in said:
            coda = next((k for k in sorted(jumps) if "coda" in jumps[k] and k > at), None)
            if coda is not None:
                at, start, turn = coda, coda, 1
                again = True
                continue
        if at in ends and not again:
            if turn < max(ends[at], max(numbers or {0}) if at + 1 in over else 0):
                turn += 1
                at = start
                continue
            if at + 1 not in over:
                start, turn = at + 1, 1
        if at not in gone and ("dacapo" in said or "dalsegno" in said):
            gone.add(at)
            segno = next((k for k in sorted(jumps, reverse=True) if "segno" in jumps[k] and k <= at), 0)
            at = segno if "dalsegno" in said else 0
            start, turn, again = at, 1, True
            continue
        was = at in over
        at += 1
        if was and at not in over:
            start, turn = at, 1
    return out


def copied(measures: list[ET.Element]) -> dict[int, int]:
    """The bars that stand under a sign that repeats the one, two or four
    before it, and the bar each of them is: {bar: bar}.

    What such a bar holds itself is not played: it is empty, or what an engine
    made of the sign."""
    out: dict[int, int] = {}
    first = many = 0
    for k, measure in enumerate(measures):
        for sign in measure.iterfind("attributes/measure-style/measure-repeat"):
            many = (edits._int((sign.text or "").strip(), 0) or edits._int(sign.get("slashes"), 1) or 1) if sign.get("type") == "start" else 0
            first = k
        if many and first >= many:
            at = first - many + (k - first) % many
            out[k] = out.get(at, at)
    return out


def _own(measures: list[ET.Element], like: dict[int, int], tells) -> set[int]:
    """The bars under a repeat sign from where something of their own stands
    over them (a dynamic, another instrument): that holds, not the first time's."""
    out, on = set(), False
    for k, measure in enumerate(measures):
        on = k in like and (on and k - 1 in like or any(tells(d) for d in measure.findall("direction")))
        if on:
            out.add(k)
    return out


# ------------------------------------------------------------ which instrument

# Percussion is known by `instruments`, whose keys are the recordings' names
# (`tools/make_sounds.py`); this is the rest of an orchestra, for hearing a
# whole score.  (a word in the name, how it sounds)
_PITCHED = [(re.compile(word), sound) for word, sound in (
    (r"harpsi|cembal|clavecin", "harpsichord"), (r"piano|keyboard|\bpno\b|clavin", "piano"), (r"\bharp|harpe", "harp"), (r"accord|bandone|concertina|trekkspill", "accordion"), (r"organ", "organ"),
    (r"bass ?guitar|electric bass|el\. ?bass|e-bass|bassgitar", "guitarbass"), (r"electric guitar|el\. ?guitar|e-gitar|elgitar", "guitarelectric"),
    (r"banjo", "guitarbanjo"), (r"ukulele", "ukulele"),
    (r"guitar|gitarr|mandolin|\blute\b|laute", "guitar"), (r"\b(e ?b|e♭|es) clarinet|clarinet in e\b|clarinet in e ?(b|♭)|(piccolo|sopranino) clarinet|es-?klarinett", "clarineteb"), (r"picc", "piccolo"),
    (r"alto ?fl(?!ug|üg)|flauto contralto|fl[uû]te alto|flute in g", "flutealto"), (r"bass ?fl(?!ug|üg)|flauto basso|fl[uû]te basse", "flutebass"),
    (r"(sopranino|soprano|descant) recorder|(sopran|diskant)blockfl", "recordersoprano"), (r"tenor recorder|tenorblockfl", "recordertenor"),
    (r"bass recorder|bassblockfl", "recorderbass"), (r"recorder|blockfl|blokkfl", "recorder"), (r"flute|fl[oø]yte", "flute"), (r"oboe|cor anglais|english horn", "oboe"),
    (r"bass ?clarinet|bassklarinett|clarinetto basso|clarinette basse", "clarinetbass"), (r"clarinet|klarinett", "clarinet"), (r"bassoon|fagott", "bassoon"),
    (r"sopran\w* ?sax", "saxophonesoprano"), (r"alto ?sax|altsax", "saxophonealto"), (r"bari\w* ?sax|barysax", "saxophonebaritone"), (r"sax", "saxophone"), (r"double bass|contrabass(?!oon)|string bass|kontrabass", "contrabass"), (r"solo ?(violon)?cello|(violon)?cello solo", "cellosolo"), (r"cello", "cellos"),
    (r"viola|bratsj", "violas"), (r"violin|string|fiolin", "violins"),
    (r"voice|sopran(?!o cornet|o sax)|\balto\b(?! (horn|sax))|tenor(?! (horn|sax|tromb))|baritone voice|bass voice|choir", "voice"),
    (r"cornet|trumpet|flug|kornett|trompet", "trumpet"), (r"bass ?tromb|bassposaune", "trombonebass"), (r"tromb|posaune", "trombone"),
    (r"tuba|sousa|\bbass in\b|\b(e ?b|b ?b|e♭|b♭|eb|bb) bass", "tuba"),
    (r"horn|euph|bariton|brass", "horn"))]
# What a percussionist is asked to play that is no percussion; another of
# those over a percussion staff is a cue.
_KEYS = ("piano", "harp", "organ", "harpsichord")
_OWN: dict[str, str] = {}               # a name whose recording is another's

# A way of playing, and the recording it has for an instrument; "" is the
# instrument as it is.  What is not here is played as ever.
_WAYS = {
    "snare": {"snaresoff": "snareoff", "brush": "brush", "soft": "softsnare", "rim": "cross", "rimshot": "rim"},
    "kitsnare": {"snaresoff": "snareoff", "brush": "brush", "soft": "softsnare", "rim": "kitcross", "rimshot": "kitrim"},
    "snareoff": {"snareson": "snare", "brush": "brush", "soft": "softsnare", "rim": "cross", "rimshot": "rim"},
    "piccolosnare": {"snaresoff": "snareoff", "brush": "brush", "rim": "cross", "rimshot": "rim"},
    "field": {"snaresoff": "tabor", "rim": "cross"}, "bass": {"shut": "bassshut", "superball": "bassrub"}, "timpani": {"superball": "timpanisuperball"},
    "brake": {"bow": "brakebow", "soft": "brakesoft"}, "cowbell": {"shut": "cowbellshut"}, "windgong": {"bow": "windgongbow"}, "tom": {"soft": "softtom", "rim": "cross"}, "framedrum": {"shut": "frameshut"},
    "suspended": {"sticks": "cymbalstick", "bow": "cymbalbow", "bell": "cymbalbell", "scrape": "cymbalscrape", "shut": "cymbalshut", "brush": "brushcrash", "edge": ""},
    "crash": {"soft": "softcrash", "brush": "brushcrash", "bow": "cymbalbow", "bell": "ridebell", "scrape": "cymbalscrape", "shut": "cymbalshut"},
    "ride": {"bell": "ridebell", "bow": "cymbalbow", "scrape": "cymbalscrape", "soft": "softcrash"}, "clash": {"shut": "clashshut"},
    "hat": {"open": "openhat"}, "stack": {"bell": "stackmid"}, "china": {"bow": "cymbalbow", "sticks": "chinastick"}, "splash": {"shut": "cymbalshut"},
    "tamtam": {"bow": "tamtambow", "scrape": "tamtamscrape"}, "gong": {"bow": "tamtambow", "scrape": "tamtamscrape"},
    "triangle": {"shut": "triangleshut"}, "tambourine": {"edge": "tambourineedge", "thumb": "tambourinethumb", "shake": "tambourineshake"},
    "sleigh": {}, "cabasa": {"edge": "cabasahit"}, "bongo": {"shut": "bongoshut"}, "conga": {"shut": "congashut"},
    "vibraphone": {"bow": "vibraphonebow", "hard": "vibraphonehard", "shut": "vibraphoneshut", "dead": "vibraphoneshut"},
    "glockenspiel": {"bow": "glockenspielbow", "brass": "glockenspielbrass", "hard": "glockenspielhard"}, "crotales": {"bow": "crotalesbow"},
    "marimba": {"soft": "marimbasoft", "medium": "marimbamedium", "hard": "marimbahard", "dead": "marimbadead"},
    "xylophone": {"soft": "xylophonesoft", "medium": "xylophonemedium"},
    "violins": {"pizz": "violinspizz", "trem": "violinstrem"}, "violas": {"pizz": "violaspizz", "trem": "violastrem"},
    "cellos": {"pizz": "cellospizz", "trem": "cellostrem"}, "cellosolo": {"pizz": "cellosolopizz"}, "contrabass": {"pizz": "contrabasspizz", "trem": "contrabasstrem"},
    "trumpet": {"shut": "trumpetmute"}, "horn": {"shut": "hornmute"},
}
# A note of a string section with tremolo strokes: the section's own recording of it.
_TREM = {"violins": "violinstrem", "violas": "violastrem", "cellos": "cellostrem", "contrabass": "contrabasstrem"}

# How many half tones off an instrument's music is written, by its name: for a
# file that does not say, as one read off a page does not.  (word, the clef it
# holds for, half tones)
_WRITTEN = [(re.compile(word), clef, off) for word, clef, off in (
    (r"glock|campanelli|crotale", None, 24), (r"xylo|celest|picc", None, 12), (r"double bass|contrabass|string bass", None, -12), (r"guitar", "G", -12),
    (r"bari\w* sax", "G", -21), (r"tenor sax", "G", -14), (r"alto sax", "G", -9), (r"sopran\w* sax", "G", -2), (r"bass clarinet", "G", -14),
    (r"soprano cornet|clarinet in e|(e ?b|e♭|eb) clarinet", "G", 3), (r"clarinet in a\b|trumpet in a\b", "G", -3), (r"(trumpet|clarinet) in c\b", "G", 0),
    (r"clarinet|cornet|flug|trumpet in b|(b ?b|b♭|bb) trumpet", "G", -2), (r"(tenor|alto) horn|horn in e", "G", -9), (r"horn in f|french horn|\bf horn", "G", -7),
    (r"euph|bariton|tromb\w* in b|(b ?b|b♭|bb) tromb", "G", -14), (r"(e ?b|e♭|eb) (bass|tuba)|(bass|tuba) in e", "G", -21), (r"(b ?b|b♭|bb) (bass|tuba)|(bass|tuba) in b", "G", -26))]

# ---- winds, 2026-12-22: the written pitch of the winds added with their own sounds and stand-ins (first, as
# "bass clarinet" would otherwise take "contrabass clarinet")
_WRITTEN[:0] = [(re.compile(word), clef, off) for word, clef, off in (
    (r"cor anglais|english horn|corno inglese|englischhorn|engelsk ?horn", "G", -7), (r"alto ?fl(?!ug|üg)|flute in g", "G", -5),
    (r"bass ?fl(?!ug|üg)", "G", -12), (r"contra ?bassoon|contrafag|kontrafag|double bassoon", None, -12), (r"contra ?alto clarinet", "G", -21),
    (r"contra ?bass clarinet|kontrabassklarinett", "G", -26), (r"alto clarinet|altklarinett", "G", -9), (r"bass sax|basssax", "G", -26),
    (r"(sopranino|soprano|descant) recorder|(sopran|diskant)blockfl", None, 12), (r"bass recorder|bassblockfl", "F", 12))]

# ---- stand-ins, 2026-12-22: an instrument no free recording of has been found is played by the nearest that has
# one, and the part says so (`standin`, beside `sound`).  (a word in the name, the sound that plays it, what it
# stands in for.)  The winds first: "alto clarinet" before the brass band's "alto horn".
STAND_INS = [(re.compile(word), sound, what) for word, sound, what in (
    (r"cor anglais|english horn|corno inglese|englischhorn|engelsk ?horn", "oboe", "cor anglais"),
    (r"contra ?bassoon|contrafag|kontrafag|double bassoon", "bassoon", "contrabassoon"),
    (r"contra ?alto clarinet", "clarinetbass", "contra-alto clarinet"), (r"contra ?bass clarinet|kontrabassklarinett", "clarinetbass", "contrabass clarinet"),
    (r"alto clarinet|altklarinett", "clarinet", "alto clarinet"), (r"bass sax|basssax", "saxophonebaritone", "bass saxophone"),
    # The brass band (NOTES.md "Brass"): played with the brass sound the name reads as (`_PITCHED`; no sound given
    # here), and only when it reads as brass ("Bb Bass Clarinet" and "Baritone Saxophone" are not).  Their colour
    # measured beside IRCAM's: a flugelhorn's (harmonic centroid 2.4 at G4) lies between the trumpet's pp and mf
    # (1.7, 3.3), a euphonium's (2.0 at F3) on the horn's mf (2.0); the trombone's mf is brighter (2.5).
    (r"cornet|kornett", None, "cornet"), (r"flug", None, "flugelhorn"), (r"(tenor|alto) ?horn|althorn", None, "tenor horn"),
    (r"euph", None, "euphonium"), (r"bariton(?!e? ?sax|e voice)", None, "baritone"), (r"sousa", None, "sousaphone"),
    (r"\b(e ?b|b ?b|e♭|b♭|eb|bb) bass\b(?! ?tromb)|\bbass in\b", None, "brass band bass"))]
_BRASS = ("trumpet", "horn", "trombone", "trombonebass", "tuba")


def stand_in(name: str) -> tuple[str, str] | None:
    """The sound a part of this name is played with, and the instrument it
    stands in for, where no recording of that instrument was found."""
    said = _plain(name)
    for word, sound, what in STAND_INS:
        if not word.search(said):
            continue
        if sound is None:
            sound = next((s for w, s in _PITCHED if w.search(said)), None)
            if sound not in _BRASS:
                continue
        return sound, what
    return None


def _plain(name: str) -> str:
    return re.sub(r"[.\s]+", " ", name.lower()).strip()


def _pitched_of(name: str) -> str | None:
    drums = instruments.in_text(name)
    mallets = next((key for key in drums if instruments.BY_KEY[key].pitched or key == "timpani"), None)
    if drums:
        return _OWN.get(mallets, mallets)
    said = _plain(name)
    instead = stand_in(said)
    return instead[0] if instead else next((sound for word, sound in _PITCHED if word.search(said)), None)


def _drums_of(name: str) -> tuple[str, ...]:
    """Every drum a name or a text over the staff asks for."""
    out = [key for key in instruments.in_text(name) if not instruments.BY_KEY[key].pitched and key != "timpani"]
    ways = instruments.ways_in(name)
    if not out:                             # "Snares off", "Rim shot" are a snare drum's
        out = [{"snaresoff": "snareoff", "rimshot": "rim", "rim": "cross"}[way] for way in ways if way in ("snaresoff", "rimshot", "rim")]
    return tuple(out)


def _played(what: str, ways: tuple[str, ...]) -> str:
    """The recording of an instrument played in these ways, the last said first."""
    has = _WAYS.get(what, {})
    return next((has[way] for way in reversed(ways) if has.get(way)), what)


# A drum kit by where the head is on five lines (steps over the bottom line).
def _kit(position: int, head: str) -> str:
    if head == "circled":                   # a ring round the head is the drum's rim, wherever the drum stands
        return "kitcross"
    if head in ("x", "circle-x", "cross", "diamond", "triangle", "slash"):
        if head == "circle-x" and position >= 7:
            return "openhat"
        if head == "diamond" and position == 8:
            return "ridebell"
        return "pedal" if position <= 0 else "kitcross" if position <= 5 else "ride" if position == 8 else "hat" if position <= 9 else "crash"
    if position <= 1:
        return "kick"
    return ("kitfloor" if position <= 3 else "kittom" if position == 4 else "kitsnare" if position <= 5 else "kitmidtom" if position == 6
            else "kithightom")


# Where on a staff of drums an instrument has its place (`_kit`'s names for
# them).  One that is not here stands wherever the music puts it.
_SNARES = ("snare", "snareoff", "piccolosnare", "field", "marching", "tabor")
_HANGING = ("crash", "suspended", "clash", "splash", "china", "stack", "sizzle")
_TOMS = frozenset(("kitfloor", "kittom", "kitmidtom", "kithightom"))
_HOME = {**dict.fromkeys(("bass", "bigdrum", "kick"), frozenset(("kick",))), **dict.fromkeys(_SNARES, frozenset(("kitsnare", "kitcross"))),
         "tom": _TOMS, **dict.fromkeys(("hat", "openhat", "pedal"), frozenset(("hat", "openhat", "pedal"))),
         **dict.fromkeys(("ride", "ridebell"), frozenset(("ride", "ridebell"))), **dict.fromkeys(_HANGING, frozenset(("crash",)))}
_CYMBALS = ("clash", "suspended", "cymbalstick", "crash", "ride", "hat", "tamtam", "gong")


def _among(named: tuple[str, ...], position: int, head: str) -> str:
    """Which of several instruments on one staff a note is for: the bass drum
    lowest, the snare in the middle, what is of metal at the top or crossed."""
    kind = _kit(position, head)
    drums = [d for d in named if d not in _CYMBALS]
    if head not in ("normal", "circled") or kind in ("kithightom",):
        light = [d for d in named if d in _CYMBALS] or [d for d in named if d in ("triangle", "tambourine", "wood", "cowbell")]
        if light:
            return light[0]
    if kind in ("kick", "kitfloor") and "bass" in named:
        return "bass"
    middle = [d for d in drums if d != "bass"]
    return middle[0] if middle else named[0]


@dataclass
class Uses:
    """Where on the staff the notes are, for telling whose a place is."""
    places: dict                    # {(drums, staff): every place under them}
    turns: dict                     # {(which naming, staff): {(place, head)}}
    others: dict                    # {(drums, staff): the kinds of place used where something else is asked for}
    mostly: dict                    # {(drum, staff): the kind of place it is most at}
    pitches: dict = field(default_factory=dict)  # {(which naming, staff, a cue): {(place, accidental)} of notes with pitches}
    cued: dict = field(default_factory=dict)     # {(which naming, staff): whether the first note after it is a cue}
    over_cue: dict = field(default_factory=dict)  # the same of any note, graces left out: the naming is a cue's


NOWHERE = Uses({}, {}, {}, {})


def _is_cue(note: ET.Element) -> bool:
    return note.find("cue") is not None


def _on_drums(asked: "Asked", note: ET.Element, staff: int, uses: Uses) -> bool:
    """Whether a note that has a pitch is a stroke on the drum last named.

    "W. Bl.", "Bongos" and "Tamb." stand over a staff that keeps the treble
    clef of the marimba before them, and most often over a cue.  A drum is on
    one place or, of a set, on as many as it has, and no note of it has an
    accidental; a marimba that nobody named again soon is on more."""
    if not asked.only:
        return False
    here = uses.pitches.get((asked.turn, staff, _is_cue(note)), set())
    most = max([3, len(asked.drums), *(len(_SETS.get(drum, ())) for drum in asked.drums)])
    return 0 < len({place for place, _ in here}) <= most and not any(accidental for _, accidental in here)


def _in_hand(asked: "Asked", note: ET.Element, staff: int, uses: Uses) -> "Asked":
    """A name over a cue is the other player's: what comes after the cue is
    played on what was in hand before it."""
    if asked.only and asked.back is not None and uses.cued.get((asked.turn, staff)) and not _is_cue(note) and note.find("pitch") is not None:
        return asked.back
    return asked


def _whose(now: "Asked", kit: tuple[str, ...], place: int, head: str, lines: int, staff: int, uses: Uses) -> tuple[str, ...]:
    """The instrument a place on the staff is, as `_stroke` is told it.

    A name over the staff is for its own place.  "Snare" in the middle of a
    groove leaves the bass drum line a bass drum and the crosses on top a
    hi-hat: measured on a real part, 18 strokes on the bass drum's line were
    played as a snare drum and about 450 on the hi-hat's as a tam-tam, because
    the last name said was the whole staff's."""
    drums = tuple(d for d in now.drums if d != "kit")
    if not drums or now.whole or lines < 5:
        return now.drums or kit
    kind, key = _kit(place, head), (now.drums, staff)
    there = uses.turns.get((now.turn, staff), set())
    kinds = {_kit(*one) for one in there}
    mine = next((d for d in drums if kind in _HOME.get(d, ())), None)
    if mine is not None:
        # a drum kit's own snare drum, where it is played with the rest of the kit
        return ("kit",) if kit and mine == "snare" and kinds - _HOME["snare"] else (mine,)
    kept = next((d for d in reversed(now.before) if kind in _HOME.get(d, ()) or uses.mostly.get((d, staff)) == kind and kind in _TOMS), None)
    rest = (kept,) if kept and not (kit and kept == "snare") else kit
    if len(drums) > 1:
        light = any(d in _CYMBALS for d in drums)
        return rest if now.turn and kind in ("kick", "kitsnare", "hat", "ride", "crash") and not (head != "normal" and light) else now.drums
    drum, others = drums[0], uses.others.get(key, set())
    every = set(uses.places.get(key, ()))
    if len(kinds) < 2 and not (kind in others and drum in _HOME and (head != "normal" or drum in _SNARES)):
        return drums                                        # it is all there is
    if drum in _HANGING:                                    # on the hi-hat's place where there is no hi-hat, or a plain head high up
        return drums if kind == "kithightom" or kind in ("hat", "openhat", "ride") and kind not in others else rest
    if drum == "tom":                                       # four toms on the four spaces are toms
        row = sorted(p for p, h in there if h == "normal")
        even = len(row) > 3 and len(row) == len(there) and all(b - a == 2 for a, b in zip(row, row[1:]))
        return drums if even else rest
    if drum in _HOME:
        return rest
    if drum in _SETS or drum == "cowbell":                  # a row of blocks is on every line; the crosses over it are not
        if head != "normal" and any(h == "normal" for _, h in there):
            return rest
        return rest if kind == "kick" and len(_SETS.get(drum, ())) == 2 and all(p >= 4 for p in every if p > 1) else drums
    if kind == uses.mostly.get((drum, staff)):
        return drums
    return rest if kind not in _TOMS or kept else drums


# Sets of one instrument on one staff, the lowest first.
_SETS = {"bongo": ("bongolow", "bongohigh"), "conga": ("congalow", "congahigh"), "timbale": ("timbalelow", "timbalehigh"), "agogo": ("agogolow", "agogohigh"),
         "wood": ("woodlow", "wood"), "darbuka": ("darbukalow", "darbukahigh"), "framedrum": ("framedrum", "framesmall"), "tenor": ("tenor", "tenorhigh"),
         "tom": ("floor", "tom", "midtom", "hightom"), "softtom": ("softfloor", "softtom", "softmidtom", "softhightom"),
         "temple": tuple(f"temple{n}" for n in range(1, 6)), "stone": tuple(f"stone{n}" for n in range(1, 6)), "turtle": ("slit1", "slit3", "slit5", "slit7"),
         "blocks": tuple(f"block{n}" for n in range(1, 6))}


def heard(key: str) -> tuple[str, ...]:
    """The recordings an instrument of the catalogue is let be heard with."""
    if key == "kit":
        return ("kick", "hat", "kitsnare", "hat", "kick", "hat", "kitsnare", "openhat")
    return (_OWN[key],) if key in _OWN else _SETS.get(key, (key,))


def _one_of(what: str, position: int, middle: int, used: tuple[int, ...]) -> str:
    """Which of a set a place on the staff is.  Where a staff has them on more
    than two places they are dealt out over the set, from the lowest; else a
    line or a space is one."""
    own = _SETS[what]
    if len(used) > 2 and what == "wood":
        own = _SETS["blocks"]
    if len(used) > 2 and position in used and len(own) > 2:
        step = min(1.0 if len(used) >= len(own) - 1 else 2.0, (len(own) - 1) / (len(used) - 1))
        at = (len(own) - 1) / 2 + (used.index(position) - (len(used) - 1) / 2) * step
        return own[min(len(own) - 1, max(0, int(at + 0.5)))]
    if len(own) == 2:
        if len(used) == 2 and position in used:         # two places are its two, wherever they stand
            return own[used.index(position)]
        return own[position >= middle]
    up = position - middle
    if len(own) == 4:
        return own[0 if up < -1 else 1 if up <= 0 else 2 if up <= 2 else 3]
    return own[min(4, max(0, 2 + round(up / 2 + 0.01)))]


# A staff that says no instrument, or only "Percussion", and is no drum kit.
_BAND = {"kick": "bass", "kitsnare": "snare", "kitcross": "cross", "crash": "suspended", "kitfloor": "floor", "kittom": "tom", "kitmidtom": "midtom",
         "kithightom": "hightom"}
# The drums of General MIDI, which a file from a notation program gives its notes.
_MIDI = {35: "kick", 36: "kick", 37: "kitcross", 38: "kitsnare", 39: "clap", 40: "kitrim", 41: "kitfloor", 42: "hat", 43: "kitfloor", 44: "pedal", 45: "kittom",
         46: "openhat", 47: "kitmidtom", 48: "kitmidtom", 49: "crash", 50: "kithightom", 51: "ride", 52: "china", 53: "ridebell", 54: "tambourine", 55: "splash",
         56: "cowbell", 57: "crash", 58: "vibraslap", 59: "ride", 60: "bongohigh", 61: "bongolow", 62: "congashut", 63: "congahigh", 64: "congalow", 65: "timbalehigh",
         66: "timbalelow", 67: "agogohigh", 68: "agogolow", 69: "cabasa", 70: "maracas", 71: "whistle", 72: "whistle", 73: "guiro", 74: "guiro", 75: "claves",
         76: "wood", 77: "woodlow", 80: "triangleshut", 81: "triangle", 82: "shaker", 83: "sleigh", 84: "marktree", 85: "castanets", 86: "bass", 87: "bass"}


def _given(listed, name: str) -> dict[str, str]:
    """The recording for each instrument a part's notes name by `id`, where
    the file says which drum of General MIDI that is."""
    if listed is None:
        return {}
    out = {}
    for one in listed.findall("midi-instrument"):
        which = _MIDI.get(edits._int(one.findtext("midi-unpitched"), 0) - 1)
        if which:
            out[one.get("id")] = which
    if "kit" in _drums_of(name) or len(set(out.values())) >= 4 and not _drums_of(name):
        return out
    return {key: _BAND.get(which, which) for key, which in out.items()}


HELD = "as-"                               # before the id of an instrument that only holds a note to what it was played as (`share`)


def _told(listed) -> dict[str, str]:
    """The recording of each instrument a part's notes name by `id`, where
    Sheeets itself wrote down which it is (`share`)."""
    said = {one.get("id"): (one.findtext("instrument-sound") or "").strip() for one in listed.findall("score-instrument")} if listed is not None else {}
    return {key: one.removeprefix(texts.SOUND) for key, one in said.items() if one.startswith(texts.SOUND)}


def _is_kit(part, frames) -> bool:
    """A staff of drums with no name: a kit has its hi-hat or ride on top."""
    if not any(c[0] == "percussion" for f in frames for c in (f.clefs or {}).values()):
        return False
    return any((note.findtext("notehead") or "") == "x" and (edits._position(note) or 0) >= 38 for note in part.iterfind("measure/note"))


def _stroke(named: tuple[str, ...], position: int, head: str, lines: int, marks: set[str], ways: tuple[str, ...] = (),
            used: tuple[int, ...] = ()) -> tuple[str, int]:
    """Which recording a stroke is, and how many half tones off it is played."""
    middle, shift = 4 if lines == 5 else 0, 0
    if not named or named == ("kit",):
        what = _kit(position, head) if lines == 5 else "snare"
        if not named:
            what = _BAND.get(what, what)
    else:
        named = tuple(d for d in named if d != "kit") or named
        what = named[0] if len(named) == 1 or lines < 5 else _among(named, position, head)
    up = position - middle
    if what == "tom" and head in ("x", "circled"):
        return "cross", 0
    if "stopped" in marks:
        ways = (*ways, "shut")
    if marks & {"open", "open-string", "harmonic"}:
        ways = (*ways, "open")
    what = _played(what, ways)
    if what in _SETS:
        what = _one_of(what, position, middle, used)
    elif what == "cowbell":
        shift = max(-5, min(5, up))
    elif what in ("snare", "snareoff", "field", "piccolosnare") and head in ("x", "circled"):
        what = "cross"
    return what, shift


# ------------------------------------------------------------------- the music


def _speed(text: str) -> Fraction | None:
    """Quarter notes a minute that a tempo text asks for."""
    found = texts._MARK.match(text)
    if found:
        unit = _UNIT[found["unit"]] * (Fraction(3, 2) if found["dot"] else 1)
        counts = [int(n) for n in re.findall(r"\d+", found["count"])]
        return unit * Fraction(sum(counts), len(counts))
    said = text.lower()
    if _CHANGING.match(said):           # "rall. poco a poco al lento" says where it is going, and no speed yet
        return None
    return next((Fraction(speed) for word, speed in _SPEED if re.search(rf"\b{word}\b", said)), None)


def _counted(text: str) -> tuple[Fraction, bool] | None:
    """The note a metronome mark counts in, as (quarters, whether dotted)."""
    found = texts._MARK.match(text) or texts._LIKE.match(text)
    if found is None:
        return None
    like = "like" in found.groupdict()
    return _UNIT[found["like" if like else "unit"]], bool(found["likedot" if like else "dot"])


def _ratio(text: str) -> Fraction | None:
    """How many times as fast "(dotted half) = (quarter)" makes a quarter: the
    old note is as long as the new."""
    found = texts._LIKE.match(text)
    if found is None:
        return None
    old = _UNIT[found["unit"]] * (Fraction(3, 2) if found["dot"] else 1)
    new = _UNIT[found["like"]] * (Fraction(3, 2) if found["likedot"] else 1)
    return new / old


@dataclass(frozen=True)
class Tempo:
    speed: Fraction                       # quarter notes a minute, or how many times as fast as before
    times: bool = False
    unit: tuple[Fraction, bool] | None = None        # what the page counts in


def _tempi(part: ET.Element) -> dict[int, list[tuple[Fraction, Tempo]]]:
    """{bar: [(where in it, how fast from there)]}."""
    out: dict[int, list[tuple[Fraction, Tempo]]] = {}
    for k, (measure, frame) in enumerate(zip(part.findall("measure"), edits.frames(part))):
        bar = streams.read(measure, frame)
        for at, node in [(ZERO, e) for e in bar.head] + [(h.at, h.element) for h in bar.hung]:
            speed, unit, times = None, None, False
            if node.tag == "sound" and node.get("tempo"):
                speed = _number(node.get("tempo"))
            elif node.tag == "direction":
                if texts.kind_of(node) == "tempo":
                    said = texts.spelled(node)
                    speed, unit = _ratio(said), _counted(said)
                    times = speed is not None
                    speed = speed if times else _speed(said)
                if speed is None and node.find("sound") is not None:
                    speed = _number(node.find("sound").get("tempo"))
            if speed:
                out.setdefault(k, []).append((at, Tempo(speed if times else min(max(speed, Fraction(15)), Fraction(400)), times, unit)))
    return out


def _beat(time) -> tuple[Fraction, bool]:
    """What a time signature counts in, where no mark says."""
    top, under = time if time else (4, 4)
    if under >= 8 and top % 3 == 0 and top > 3:
        return Fraction(8, under), True
    return (Fraction(2) if under == 2 else Fraction(1)), False


_BEATS = {Fraction(4): "whole", Fraction(2): "half", Fraction(1): "quarter", Fraction(1, 2): "eighth", Fraction(1, 4): "16th"}


def _number(text: str | None) -> Fraction | None:
    try:
        return Fraction(text) if text else None
    except (ValueError, ZeroDivisionError):
        return None


def _levels(part: ET.Element, lengths: list[Fraction]) -> dict[int, list]:
    """How loud each staff is: {staff: [(quarters from the start of the file,
    level, until, level there)]}, a hairpin being a stretch with two ends."""
    starts, total = [], ZERO
    for length in lengths:
        starts.append(total)
        total += length
    marks: dict[int, list[tuple[Fraction, int]]] = {}
    pins: list[tuple[int, Fraction, Fraction, str]] = []
    begun: dict[tuple[str, int], tuple[Fraction, str]] = {}
    for k, (measure, frame) in enumerate(zip(part.findall("measure"), edits.frames(part))):
        bar = streams.read(measure, frame)
        for at, node in [(ZERO, e) for e in bar.head] + [(h.at, h.element) for h in bar.hung]:
            if node.tag != "direction":
                continue
            staff = edits._int(node.findtext("staff"), 1) or 1
            for found in node.iterfind("direction-type/dynamics/*"):
                if found.tag in LEVELS:
                    marks.setdefault(staff, []).append((starts[k] + at, LEVELS[found.tag]))
            for wedge in node.iterfind("direction-type/wedge"):
                key = (wedge.get("number", "1"), staff)
                if wedge.get("type") in ("crescendo", "diminuendo"):
                    begun[key] = (starts[k] + at, wedge.get("type"))
                elif wedge.get("type") == "stop":
                    key = key if key in begun else next((b for b in begun if b[0] == key[0]), key)
                    if key in begun:
                        pins.append((key[1], begun[key][0], starts[k] + at, begun.pop(key)[1]))
    out: dict[int, list] = {}
    shared = len(marks) < 2                 # one line of dynamics between two staves is both's
    every = range(1, max([f.staves for f in edits.frames(part)] or [1]) + 1)
    for staff in every:
        mine = sorted(marks.get(staff) or ([m for all_ in marks.values() for m in all_] if shared else []))
        held = [(p[1], p[2], p[3]) for p in pins if p[0] == staff or shared]
        line, now = [(ZERO, 74, ZERO, 74)], 74
        events = sorted([(at, 1, level, None) for at, level in mine] + [(a, 0, b, kind) for a, b, kind in held],
                        key=lambda e: (e[0], -e[1]))
        for at, what, value, kind in events:
            if what:
                now = value
                line.append((at, now, at, now))
            else:
                # A hairpin goes to the mark that comes next, also where it is drawn
                # on past it, over the note it arrives at.
                mark = next(((m, lv) for m, lv in mine if at < m <= value + 1), None)
                after = mark[1] if mark else None
                value = min(value, mark[0]) if mark else value
                step = 24 if kind == "crescendo" else -24
                if after is None or (after - now) * step <= 0:
                    after = min(max(now + step, 14), 126)
                line.append((at, now, value, after))
                now = after
        out[staff] = line
    return out


def _level(line, at: Fraction) -> float:
    now = line[0]
    for one in line:
        if one[0] > at:
            break
        now = one
    a, low, b, high = now
    return high if b <= a or at >= b else low + (high - low) * float((at - a) / (b - a))


def sound_of(tree: ET.ElementTree, paper: int | None = None) -> dict:
    """`sound`; of several printed parts (`papers`) one alone, with its own
    repeats and tempos, as the player who has that paper plays.  Its bars are
    counted as in the whole file, `at` is its first part's place there and
    `papers` how many there are."""
    found = papers.groups(tree)
    if not found:
        return sound(tree)
    mine = found[paper if paper in range(len(found)) else 0]
    made = sound(papers.by_itself(tree, mine))
    return {**made, "bars": [[bar + mine.first, *rest] for bar, *rest in made["bars"]], "at": mine.at, "papers": len(found)}


def sound(tree: ET.ElementTree) -> dict:
    """The piece in seconds.

    {"seconds", "bars": [[bar, start, end, beats]],
     "tempos": [[start, how many a minute, of what: "quarter", "quarter."...]], "parts": [{"name", "sound"}],
     "notes": [[start, length, pitch, level, part, what]],
     "strokes": [[start, what, level, part, shift]],
     "rolls": [[start, length, what, pitch or None, [[after, level]], part, shift, hand]]}
    in the order they come.  `pitch` is a MIDI number, `what` a recording,
    `shift` half tones off it, and `hand` how far into a stroke's time this
    note of a rolled chord is struck."""
    root = tree.getroot()
    parts = edits._parts(tree)
    order = played(tree)
    out = {"seconds": 0.0, "bars": [], "tempos": [], "parts": [], "notes": [], "strokes": [], "rolls": []}
    if not order:
        return out
    count = len(parts[0].findall("measure"))
    made = [edits.frames(p) for p in parts]
    read = [[streams.read(m, f) for m, f in zip(p.findall("measure"), fs)] for p, fs in zip(parts, made)]
    signs = [copied(p.findall("measure")) for p in parts]
    music = [[bars[like.get(k, k)] for k in range(len(bars))] for bars, like in zip(read, signs)]
    lengths = [max((bars[k].length for bars in music if k < len(bars)), default=Fraction(4)) or Fraction(4) for k in range(count)]
    tempi: dict[int, list] = {}
    for part in parts:
        for k, found in _tempi(part).items():
            tempi.setdefault(k, []).extend(t for t in found if t[0] not in {a for a, _ in tempi.get(k, [])})

    # when each bar played begins, and how fast it goes
    speed, clock = Fraction(100), 0.0
    unit: tuple[Fraction, bool] | None = None       # what is counted in, where a mark says it
    spans = []

    def tell(at: float, k: int) -> None:
        note, dotted = unit or _beat(made[0][k].time if k < len(made[0]) else None)
        count = speed / (note * Fraction(3, 2) if dotted else note)
        now = [round(at, 4), round(float(count), 2), _BEATS.get(note, "quarter") + ("." if dotted else "")]
        if out["tempos"] and out["tempos"][-1][0] == now[0]:
            out["tempos"].pop()
        if not out["tempos"] or out["tempos"][-1][1:] != now[1:]:
            out["tempos"].append(now)

    for k in order:
        changes = sorted(tempi.get(k, []), key=lambda t: t[0])
        if not out["tempos"] or (unit is None and k < len(made[0]) and k and made[0][k].time != made[0][k - 1].time):
            tell(clock, k)
        pieces, at = [], ZERO
        for where, to in [*changes, (lengths[k], None)]:
            where = min(where, lengths[k])
            if where > at:
                pieces.append((at, clock, speed))
                clock += float((where - at) * 60 / speed)
                at = where
            if to is not None:
                speed = min(max(speed * to.speed, Fraction(15)), Fraction(400)) if to.times else to.speed
                # "(eighth) = (eighth)" names the note the change is in, not what the
                # music counts in from then on: that is the time signature's beat.
                unit = None if to.times else to.unit
                tell(clock, k)
        pieces = pieces or [(ZERO, clock, speed)]
        under = made[0][k].time[1] if k < len(made[0]) and made[0][k].time else 4
        beats = max(1, round(lengths[k] * under / 4))           # a pickup bar has fewer
        spans.append((k, pieces))
        out["bars"].append([k, round(pieces[0][1], 4), round(clock, 4), beats])
    out["seconds"] = round(clock, 3)

    def when(pieces, at: Fraction) -> float:
        begin = pieces[0]
        for one in pieces:
            if one[0] <= at:
                begin = one
        return begin[1] + float((at - begin[0]) * 60 / begin[2])

    for p, part in enumerate(parts):
        listed = root.find(f"part-list/score-part[@id='{part.get('id')}']")
        name = " ".join(((listed.findtext("part-name") if listed is not None else "") or "").split())
        shown, name = name, _player(name, front_matter.plays(listed))
        drums = all(c[0] == "percussion" for f in made[p][:1] for c in (f.clefs or {1: ("G", 2, 0)}).values())
        out["parts"].append({"name": shown, "sound": ((*_drums_of(name), "kit")[0]) if drums else _pitched_of(name) or "piano"})
        if not drums and not instruments.in_text(name) and stand_in(name):
            out["parts"][-1]["standin"] = stand_in(name)[1]        # no recording of it: the sound stands in
        levels = _levels(part, [music[p][k].length if k < len(music[p]) else Fraction(4) for k in range(count)])
        starts, total = [], ZERO
        for bar in music[p]:
            starts.append(total)
            total += bar.length
        given = _given(listed, name)
        kit = ("kit",) if not given and not _named(name) and _is_kit(part, made[p]) else ()
        given = {**given, **_told(listed)}
        asked = _asked(part, made[p], read[p], name)
        uses = _uses(read[p], asked)
        measures = part.findall("measure")
        louder = _own(measures, signs[p], lambda d: d.find("direction-type/dynamics") is not None or d.find("direction-type/wedge") is not None)
        other = _own(measures, signs[p], lambda d: _says(d) == "instrument" or texts.instrument_of(d) is not None)
        ties: dict[tuple, list] = {}        # what is still sounding, to be made longer
        for k, pieces in spans:
            if k >= len(read[p]):
                continue
            bar, like = music[p][k], signs[p].get(k, k)
            for (voice, staff), slots in bar.voices.items():
                for slot in slots:
                    if not slot.notes or slot.rest:
                        continue
                    begin, end = when(pieces, slot.at), when(pieces, min(slot.end, lengths[k]))
                    now = _at(asked[k if k in other else like], slot.at)
                    if all(_is_cue(note) for note in slot.notes) and not (
                            now.turn and uses.over_cue.get((now.turn, staff))):
                        # Another player's music with no name of theirs over it:
                        # never played as this player's own instrument.
                        continue
                    line = levels.get(staff) or levels[1]
                    def loud(share: float, line=line, at=starts[k if k in louder else like] + slot.at, long=slot.length) -> float:
                        return _level(line, at + long * Fraction(share).limit_denominator(64))

                    _play(out, p, slot, begin, max(end, begin + 0.03), loud, made[p][like], staff, now, kit, given, ties, float(pieces[0][2]), uses)
    out["notes"].sort(key=lambda n: n[0])
    out["strokes"].sort(key=lambda n: n[0])
    out["rolls"].sort(key=lambda n: n[0])
    return out


@dataclass(frozen=True)
class Asked:
    """What a player has in their hands."""
    shift: int = 0                        # half tones its notes sound higher than written
    pitched: str | None = None
    drums: tuple[str, ...] = ()
    ways: tuple[str, ...] = ()
    before: tuple[str, ...] = ()          # the drums named before these, the last last: their places are still theirs
    turn: int = 0                         # which naming this is, 0 the part's own
    whole: bool = False                   # the part is this one instrument's
    only: bool = False                    # the last naming named drums and nothing with pitches
    back: "Asked | None" = None           # what was in hand before it
    by: ET.Element | None = field(default=None, compare=False)  # the text that names them; None: the part's name


def _player(name: str, plays: list[str]) -> str:
    """A part's name with what the page lists its player as having, where the
    name itself ("Percussion 1") says none."""
    return name if not plays or instruments.in_text(name) else ", ".join(filter(None, (name, *plays)))


def _says(direction: ET.Element) -> str | None:
    """`texts.kind_of`, and a name that was read as a tempo because it is in
    bold type is the instrument it names."""
    kind = texts.kind_of(direction)
    if kind == "tempo":
        said = texts.spelled(direction)
        if instruments.is_change(said) and _speed(said) is None:
            return "instrument"
    return kind


def _named(name: str) -> tuple[str, ...]:
    """The drums a part's name says its staff is.  "Glockenspiel, Percussion,
    Tam-tam, Temple Blocks" says what the player needs, and "Percussion" among
    them is the staff whose places are the instruments."""
    return () if any(instruments.is_any(one) for one in re.split(r"[,;/&+]|\band\b", name)) else _drums_of(name)


def _announced(bars) -> set[int]:
    """The texts that only say what comes: "To Tamb." over the last bar of a
    groove, "Tambourine" where it begins.  The notes between are still the
    groove's."""
    out, last = set(), None
    for bar in bars:
        for node in [*bar.head, *(h.element for h in bar.hung)]:
            if node.tag != "direction" or _says(node) not in ("instrument", "expression"):
                continue
            said = texts.spelled(node)
            means = instruments.in_text(said) if instruments.is_change(said) else ()
            means = "any" if instruments.is_any(said) or "kit" in means else means
            if not means:
                continue
            to = instruments.asks_for(said) is not None
            if last is not None and last[1] == means and not to:
                out.add(id(last[0]))
            last = (node, means) if to else None
    return out


def _asked(part, frames, bars, name) -> list[list[tuple[Fraction, Asked]]]:
    """For each bar what is asked for and from where in it: the last instrument
    named over the staff, from the part's name on, and how it is played.

    Words that only say how ("soft mallets", "bowed") hold until others do, or
    until another instrument is asked for."""
    says = part.find("measure/attributes/transpose") is not None
    clef = next(iter((frames[0].clefs if frames else {}).values()), ("G", 2, 0))
    first = _pitched_of(name) if instruments.in_text(name) else None       # of a player's several, the first has the pitches
    own_name = instruments.BY_KEY[first].name if first in instruments.BY_KEY else name
    now = Asked(0 if says else _written(own_name, clef), _pitched_of(name), _named(name), instruments.ways_in(name), whole=len(_named(name)) == 1)
    own, turn = now, 0
    percussion = bool(instruments.in_text(name)) or "perc" in name.lower() or any(c[0] == "percussion" for f in frames for c in (f.clefs or {}).values())
    out, coming = [], _announced(bars)
    for bar, frame in zip(bars, frames):
        line = [(ZERO, now)]
        for move in bar.measure.iterfind("attributes/transpose"):
            now = replace(now, shift=(edits._int(move.findtext("chromatic"), 0) or 0) + 12 * (edits._int(move.findtext("octave-change"), 0) or 0))
            line.append((ZERO, now))
        for at, node in [(ZERO, e) for e in bar.head] + [(h.at, h.element) for h in bar.hung]:
            if node.tag != "direction" or id(node) in coming:
                continue
            kind, chosen = _says(node), texts.instrument_of(node)
            if kind not in ("instrument", "expression") and chosen is None:
                continue
            said = chosen or texts.spelled(node)
            ways = instruments.ways_in(texts.spelled(node))
            if chosen is None and instruments.is_any(said):      # "To Perc.": as the part began
                turn += 1
                now = Asked(now.shift, now.pitched, own.drums, (), (), turn, own.whole, by=node)
                line.append((at, now))
                continue
            if chosen is None and now.pitched and instruments.plain(said) == "mallets":   # no longer with a bow
                now = replace(now, ways=())
                line.append((at, now))
                continue
            mallets, drums = _pitched_of(said), _drums_of(said)
            if kind == "instrument" or chosen is not None or percussion and instruments.is_change(said):
                if mallets and not drums and not instruments.in_text(said) and percussion and mallets not in _KEYS:
                    continue                # another player's, over a cue
                if mallets or drums:
                    shift = _written(instruments.BY_KEY[mallets].name if mallets in instruments.BY_KEY else said, clef) if mallets and not drums and not says else now.shift
                    turn += 1
                    before = now.before
                    if drums:
                        before = tuple(d for d in (*before, *now.drums) if d not in drums)
                    now = Asked(shift, mallets or now.pitched, drums or now.drums, ways, before, turn, now.whole and not drums,
                                bool(drums) and not mallets, now if now.back is None or not now.only else now.back, node)
                    line.append((at, now))
                    continue
            if ways and not instruments.rest_of(said):
                now = replace(now, ways=() if ways[-1] == "plain" else ways)
                line.append((at, now))
        out.append(line)
    return out


def _at(line: list[tuple[Fraction, Asked]], at: Fraction) -> Asked:
    now = line[0][1]
    for where, asked in line:
        if where <= at:
            now = asked
    return now


def _uses(bars, asked) -> Uses:
    """Where the notes of a part are on the staff, by what is asked for there."""
    out, under, count = Uses({}, {}, {}, {}), {}, {}
    for bar, line in zip(bars, asked):
        for (_voice, staff), slots in bar.voices.items():
            for slot in slots:
                if not slot.notes or slot.rest:
                    continue
                now = _at(line, slot.at)
                out.over_cue.setdefault((now.turn, staff), all(_is_cue(n) for n in slot.notes))
                for note in (*slot.graces, *slot.notes):
                    place = edits._position(note)
                    if place is not None and note.find("pitch") is not None:
                        out.cued.setdefault((now.turn, staff), _is_cue(note))
                        out.pitches.setdefault((now.turn, staff, _is_cue(note)), set()).add((place, note.find("accidental") is not None))
                for note in slot.notes:
                    place = edits._position(note)
                    if place is None or note.find("pitch") is not None:
                        continue
                    place, head = place - 30, (note.findtext("notehead") or "normal").strip()
                    kind = _kit(place, head)
                    out.turns.setdefault((now.turn, staff), set()).add((place, head))
                    under.setdefault((now.drums, staff), set()).add(kind)
                    if len(now.drums) == 1:
                        out.places.setdefault((now.drums, staff), set()).add(place)
                        tally = count.setdefault((now.drums[0], staff), {})
                        tally[kind] = tally.get(kind, 0) + 1
    out.places = {key: tuple(sorted(places)) for key, places in out.places.items()}
    out.mostly = {key: max(tally, key=tally.get) for key, tally in count.items()}
    out.others = {key: set().union(*(kinds for other, kinds in under.items() if other != key and other[1] == key[1])) for key in under}
    return out


def _written(name: str, clef) -> int:
    said = _plain(name)
    if len(clef) > 2 and clef[2]:               # the clef says the octave
        return 0
    return next((off for word, only, off in _WRITTEN if word.search(said) and only in (None, clef[0])), 0)


def _bottom(clef) -> int:
    """The place of the bottom line under a clef, as `edits._position` counts."""
    sign, line = clef[0], clef[1] or 2
    return {"G": 32, "F": 24, "C": 28}.get(sign, 32) - 2 * (line - 1) if sign in "GFC" else 30


def _pitch(note: ET.Element, shift: int) -> int | None:
    node = note.find("pitch")
    if node is None:
        return None
    step, octave = (node.findtext("step") or "").strip(), edits._int(node.findtext("octave"))
    if step not in STEPS or octave is None:
        return None
    alter = _number((node.findtext("alter") or "0").strip()) or 0
    return int(12 * (octave + 1) + STEPS[step] + alter + shift)


def _play(out, p, slot, begin, end, level, frame, staff, asked, kit, given, ties, speed, uses) -> None:
    head = slot.notes[0]
    marks = {n.tag for note in slot.notes for group in note.iterfind("notations/articulations") for n in group}
    hand = {n.tag for note in slot.notes for group in note.iterfind("notations/technical") for n in group}
    sudden = any(n.tag in SUDDEN for n in head.iterfind("notations/dynamics/*"))
    more = 16 if "strong-accent" in marks or sudden else 11 if "accent" in marks else 0

    def held(loud: float) -> int:
        return int(min(max(loud, 8), 127))

    loud = held(level(0) + more)
    length = end - begin
    if marks & {"staccato", "staccatissimo", "spiccato"}:
        length *= 0.35 if "staccatissimo" in marks else 0.5
    clef = frame.clefs.get(staff) or ("G", 2, 0)
    percussion = clef[0] == "percussion"
    asked = _in_hand(asked, head, staff, uses)
    ways = asked.ways + (("shut",) if "stopped" in hand else ())
    pitched = _played(asked.pitched or "piano", ways)

    def what(note) -> tuple[int | None, str, int]:
        """Its pitch, the recording, and how far off that."""
        told = note.find("instrument")
        if told is not None and (told.get("id") or "").startswith(HELD) and told.get("id") in given:
            return None, given[told.get("id")], 0       # also of a stroke written with a pitch
        struck = not percussion and note.find("pitch") is not None and _on_drums(asked, note, staff, uses)
        pitch = None if percussion or struck or note.find("unpitched") is not None else _pitch(note, asked.shift)
        if pitch is not None:
            return pitch, pitched, 0
        named = note.find("instrument")
        if named is not None and named.get("id") in given:
            return None, given[named.get("id")], 0
        position = edits._position(note)            # on a percussion staff the bottom line is E4
        if struck:
            position += 30 - _bottom(clef)
        place, shape, lines = (position if position is not None else 34) - 30, (note.findtext("notehead") or "normal").strip(), frame.lines.get(staff, 5)
        drum = asked.drums if struck else _whose(asked, kit, place, shape, lines, staff, uses)
        used = uses.places.get((drum, staff), ())
        if struck:
            used = tuple(sorted({at - _bottom(clef) for at, _ in uses.pitches[(asked.turn, staff, _is_cue(note))]}))
        if drum == ("tom",) and not asked.whole:            # what else was played under the name is no tom
            used = tuple(at for at in used if _kit(at, "normal") in _TOMS)
        return None, *_stroke(drum, place, shape, lines, hand, asked.ways, used)

    def one(note, at, long, loud) -> None:
        pitch, sound, off = what(note)
        if pitch is None:
            out["strokes"].append([round(at, 4), sound, loud, p, off])
        else:
            out["notes"].append([round(at, 4), round(long, 4), pitch, loud, p, sound])

    for k, grace in enumerate(slot.graces):
        if grace.find("chord") is None:
            at = max(0.0, begin - 0.07 * (len(slot.graces) - k))
            one(grace, at, 0.07, max(8, loud - 14))
    rolled = next((t for note in slot.notes for t in note.iterfind("notations/ornaments/tremolo")), None)
    if rolled is not None and rolled.get("type", "single") not in ("single", "unmeasured"):
        rolled = None
    trill = any(note.find(f"notations/ornaments/{tag}") is not None for note in slot.notes for tag in ("trill-mark", "shake"))
    count = (edits._int(rolled.text, 3) or 3) if rolled is not None else 3
    if trill and rolled is None and what(head)[0] is not None and pitched != "timpani":
        times = max(1, round(length * 13))
        for k in range(times):
            for note in slot.notes:
                pitch, sound, _ = what(note)
                out["notes"].append([round(begin + k * length / times, 4), round(length / times, 4), pitch + 2 * (k % 2), held(level(k / times) + (more if not k else -8)), p, sound])
        return
    if trill or rolled is not None and count >= 3:
        # a roll is one sound that goes on, over a tie too
        tied = any(t.get("type") == "stop" for n in slot.notes for t in n.findall("tie"))
        goes = any(t.get("type") == "start" for n in slot.notes for t in n.findall("tie"))
        steps = min(12, max(1, round(length / 0.3)))
        for k, note in enumerate(slot.notes):
            pitch, sound, off = what(note)
            if pitch is not None:
                sound = _TREM.get(sound, sound)
            line = [[round(length * n / steps, 3), held(level(n / steps) + (more if n == 0 else 0))] for n in range(steps + 1)]
            key = ("roll", staff, sound, pitch, off)
            before = ties.pop(key, None) if tied else None
            if before is not None and abs(before[0] + before[1] - begin) < 0.2:
                since = begin - before[0]
                before[4] += [[round(since + at, 3), loud] for at, loud in line[1:]]
                before[1] = round(end - before[0], 4)
                roll = before
            else:
                roll = [round(begin, 4), round(length, 4), sound, pitch, line, p, off, round(k / len(slot.notes), 2)]
                out["rolls"].append(roll)
            if goes:
                ties[key] = roll
        return
    if rolled is not None:
        # as many as the strokes mean
        rate = min(max(speed / 60 * 2 ** (count + ((slot.notes[0].findtext("type") or "") == "eighth")), 2.0), 15.0)
        times = max(1, round(length * rate))
        for k in range(times):
            for note in slot.notes:
                one(note, begin + k * length / times, length / times, held(level(k / times) + (more if not k else -5)))
        return
    arpeggio = any(note.find("notations/arpeggiate") is not None for note in slot.notes)
    for k, note in enumerate(slot.notes):
        kinds = {t.get("type") for t in note.findall("tie")}
        pitch = what(note)[0]
        key = (staff, pitch if pitch is not None else edits._position(note))
        if "stop" in kinds and key in ties:
            tie = ties[key] if "start" in kinds else ties.pop(key)
            if tie and abs(tie[0] + tie[1] - begin) < 0.2:
                tie[1] = round(end - tie[0], 4)
            if tie is not None:
                continue
        at = begin + (0.035 * k if arpeggio else 0)
        before = len(out["notes"])
        one(note, at, length, loud)
        if "start" in kinds:
            # a stroke does not sound on: a tied one is struck once
            ties[key] = out["notes"][-1] if len(out["notes"]) > before else []
        else:
            ties.pop(key, None)
