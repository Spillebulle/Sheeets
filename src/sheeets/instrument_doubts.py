"""Which instrument: asked about where the words on the page do not settle it.

A player's part says over the staff what to play from there ("To Crot.",
"+ Sus. Cym."), and everything after it is played on that.  `instruments` knows
the names there are.  Here is what a person is asked: a name that is two
instruments to two publishers ("Bells"), a change to something that is not on
the list, and words read off a scan that are not surely read but look like an
instrument.  The doubt names the bar and the instruments it could be; a person
chooses one, of those or any other, and `choose` writes it down.

Nothing is decided here: the words stay as the page has them, and what they
are taken to mean until a person says is what `instruments` reads.
"""

from __future__ import annotations

from typing import Sequence
from xml.etree import ElementTree as ET

from . import instruments, texts

KIND = "instrument"
MOST = 6                                  # how many it offers before the whole list


def percussion(tree: ET.ElementTree, part: ET.Element) -> bool:
    """A part that can be asked to change to a drum: by its clef, its name, or
    because a text over it names one already."""
    if any((clef.findtext("sign") or "") == "percussion" for clef in part.iterfind("measure/attributes/clef")):
        return True
    name = tree.getroot().findtext(f"part-list/score-part[@id='{part.get('id')}']/part-name") or ""
    if instruments.in_text(name) or any(word in instruments.plain(name) for word in ("perc", "drum", "slagverk", "schlag", "mallet")):
        return True
    return any((texts.kind_of(d) == "instrument" or texts.kind_of(d) == "tempo" and instruments.is_change(texts.spelled(d))) and instruments.in_text(texts.spelled(d)) for d in part.iterfind("measure/direction"))


def could_be(text: str) -> list[str]:
    """What a person is offered for a text, the likeliest first."""
    return list(dict.fromkeys([*instruments.unsure(text), *instruments.in_text(text), *instruments.like(text)]))[:MOST]


def names_one(text: str) -> bool:
    """Words that were not surely read, and look like an instrument's name."""
    if instruments.is_any(text):
        return False
    if instruments.in_text(text):
        return len(instruments.rest_of(text)) <= 1
    from .scan_text import HOW, TEMPO       # words that say how to play, and nothing else

    if all(word in HOW or word in TEMPO or word in ("to", "coda", "fine", "end") for word in instruments.plain(text).split()):
        return False
    return instruments.asks_for(text) is not None or bool(instruments.like(text, whole=True))


def _called(keys: Sequence[str]) -> str:
    names = [instruments.BY_KEY[key].name.lower() for key in keys]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]


def _doubt(page, part, staff, measure, number, text, could, detail, written) -> dict:
    return {"kind": KIND, "page": page, "part": part, "staff": staff, "measure": measure, "number": number, "detail": detail,
            "suggestions": [f"it is the {instruments.BY_KEY[key].name.lower()}" for key in could], "resolved": "",
            "text": text, "instruments": could, "written": written}


def unread(page: int, part: str, staff: int | None, measure: int, number: str | None, text: str, placement: str) -> dict:
    """The doubt for words read off a scan and not written."""
    could = could_be(text)
    made = _doubt(page, part, staff, measure, number, text, could,
                  f"the original has \u201c{text}\u201d {placement} the staff here, or nearly that: it was not read surely enough to write, and it "
                  f"looks like the name of an instrument" + (f" ({_called(could[:3])})" if could else ""), False)
    return {**made, "placement": placement}


def written(tree: ET.ElementTree, page_of=lambda measure: None) -> list[dict]:
    """The doubts there are about the texts a file has."""
    out = []
    for part in tree.getroot().findall("part"):
        if not percussion(tree, part):
            continue
        for index, measure in enumerate(part.findall("measure")):
            for direction in texts.of_bar(measure):
                if texts.kind_of(direction) not in ("instrument", "expression") or texts.instrument_of(direction):
                    continue
                text = texts.spelled(direction)
                either, asked = instruments.unsure(text), instruments.asks_for(text)
                if either:
                    detail = (f"\u201c{text}\u201d is {_called(either)}, as publishers use the name differently; it is taken as the "
                              f"{instruments.BY_KEY[either[0]].name.lower()}")
                elif asked and not instruments.in_text(text) and not instruments.ways_in(text) and not instruments.is_any(text)                         and not _another_player(asked):
                    detail = f"\u201c{text}\u201d asks for an instrument that is not known here; what was played before it is played on"
                else:
                    continue
                staff = (direction.findtext("staff") or "").strip()
                out.append(_doubt(page_of(index), part.get("id"), int(staff) if staff.isdigit() else None, index, measure.get("number"),
                                  text, could_be(text), detail, True))
    return out


def _another_player(asked: str) -> bool:
    from .front_read import instrument_in

    return len(asked.split()) > 4 or (instrument_in(asked) is not None and not instruments.like(asked))


def choose(tree: ET.ElementTree, doubt: dict, key: str, others: Sequence[dict] = ()) -> str:
    """Write down which instrument a person says a doubt's text is.  The same
    words over the same part mean the same at every other bar `others` asks
    about, and those doubts are settled with it.  Returns what was done.
    Raises `decisions.Refused` where the file is no longer as the doubt found it."""
    from . import staff_text
    from .decisions import Refused

    one = instruments.BY_KEY.get(key)
    if one is None:
        raise Refused("There is no such instrument on the list.")
    part = next((p for p in tree.getroot().findall("part") if p.get("id") == doubt.get("part")), None)
    measures = part.findall("measure") if part is not None else []
    index = doubt.get("measure")
    if not isinstance(index, int) or not 0 <= index < len(measures) or measures[index].get("number") != (doubt.get("number") or measures[index].get("number")):
        raise Refused("The bar this doubt is about is no longer where it was.")
    said = str(doubt.get("text") or "")
    if doubt.get("written", True):
        def mark(measure: ET.Element) -> bool:
            direction = next((d for d in texts.of_bar(measure) if texts.spelled(d) == said), None)
            if direction is not None:
                direction.set("id", f"{staff_text.ID}instrument-0")
                texts.mean(direction, key, part.get("id"))
            return direction is not None
        if not mark(measures[index]):
            raise Refused("The words this doubt is about are no longer in the bar.")
        done, also = f"\u201c{said}\u201d is the {one.name.lower()}", []
        for other in others:
            at = other.get("measure")
            if other is doubt or other.get("kind") != KIND or other.get("resolved") or not other.get("written") or other.get("text") != said                     or other.get("part") != doubt.get("part") or not isinstance(at, int) or not 0 <= at < len(measures) or not mark(measures[at]):
                continue
            other["resolved"] = f"you chose the {one.name.lower()} for these words at bar {doubt.get('number')}"
            also.append(str(other.get("number")))
        done += f", at bar {', '.join(also)} too" if also else ""
    else:
        # the words could not be read: the name as a part has it
        text = ("To " if instruments.asks_for(said) else "") + one.short
        direction = texts.made(text, "instrument", doubt.get("placement") or "above", doubt.get("staff"))
        texts.mean(direction, key, part.get("id"))
        texts.put(measures[index], direction, None)
        done = f"\u201c{text}\u201d written: the {one.name.lower()}"
    staff_text.renumber(tree)
    return done
