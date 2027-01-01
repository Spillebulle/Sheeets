"""What a doubt offers that a person can take, and the taking of it.

One place for both, because two routes need them to say the same thing: the
`take` route, which makes the new version, and the choices a doubt is shown
with (`choices.py`), which draw the bar *as it would be* beside the bar as it
is.  A drawing made by anything but the function that does the taking could
show a person one bar and write another.
"""

from __future__ import annotations

import ast
import re
from types import SimpleNamespace
from xml.etree import ElementTree as ET

from .. import (decisions, dropped_bars, edits, instrument_doubts, instruments, jumps, many_bars, noteheads, page_spans,
                record, repeat_signs)

# The second engine's reading, kept beside a version so that a person can take
# its version of a bar the engines read differently.
SECOND_READING = "second.musicxml"
# The first engine's own second reading, as it was held against the file: kept
# for the bars it read two ways.
OWN_SECOND_READING = "again.musicxml"
# What the first engine saw on each page (its reading, with the boxes of what
# it detected), kept so that a bar's rhythm can be read from it again when a
# person takes that offer: {"<page>": reading}, as `rhythm.load` returns them.
PAGE_READINGS = "page-readings.json"

# What a person can take, and the file kept beside the version that it needs.
OFFERS = {"second-engine-bar": SECOND_READING, "second-reading-bar": OWN_SECOND_READING,
          "rhythm-as-printed": PAGE_READINGS,
          "take-bar-out": None, "put-bar-in": SECOND_READING, "repeat-previous-bar": None,
          # not taken as it is: a person says which instrument (`take`'s body)
          "instrument": None,
          # a text left out for want of a bar, written at the bar a person picks
          "write-text": None,
          # the notes a doubt of an odd notehead means, in every bar of it, with the head the original prints
          "heads-as-printed": None,
          # a bar of a take played on a keyboard, written the other way it could be
          "recorded-otherwise": None}
WRITE = "write-text"
_REPEAT = re.compile(r"^repeat the previous bar \(bar (\S+)\)")

# What the person chose, for the doubt's record and for the version's.
SAID = {"second-engine-bar": ("the second engine's reading", "the second engine's bar"),
        "second-reading-bar": ("the other reading of this bar", "the other reading of a bar"),
        "rhythm-as-printed": ("the rhythm the original spells", "the rhythm as printed"),
        "take-bar-out": ("to take this bar out again", "a bar taken out again"),
        "put-bar-in": ("to put in the bar the second engine read", "a bar put in"),
        "repeat-previous-bar": ("to repeat the bar before", "the bar before again"),
        "instrument": ("which instrument it is", "which instrument a text means"),
        "write-text": ("the bar to write it at", "a text written at a bar"),
        "heads-as-printed": ("the notehead the original prints", "the notehead as printed"),
        "recorded-otherwise": ("to write the bar the other way", "a recorded bar written the other way")}


def takeable(doubt: dict) -> bool:
    """A doubt about one bar the two engines read differently, where the
    second engine has a version of it: that version is its suggestion, and a
    doubt with none ("the reading at audiveris has no bar here at all") has
    nothing to take."""
    return (doubt.get("kind") == "engines-differ" and doubt.get("measure") is not None
            and bool(doubt.get("part")) and bool(doubt.get("suggestions"))
            and not doubt.get("resolved"))   # settled by the ingest, or taken already


# The texts in a suggestion as the ingest writes them: Python's own quoting.
_QUOTED = re.compile(r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"")
_LEFT_OUT = "write in "


def writable(doubt: dict) -> list[str]:
    """The texts a doubt about words beside the staff left out because no bar
    of the reading was known for them (`staff_text`'s "write in 'Xyloph.'"),
    which a person can write at a bar they pick on the reading; or the words of a
    Dal Segno and its like not read surely (`jumps.unread`), whose bar is known.
    [] for any other doubt, and one settled or taken."""
    if doubt.get("resolved") or not (doubt.get("kind") == jumps.KIND
                                     or doubt.get("kind") == "staff-text" and doubt.get("measure") is None):
        return []
    said = next((s for s in doubt.get("suggestions") or [] if isinstance(s, str) and s.startswith(_LEFT_OUT)), None)
    if said is None:
        return []
    out = []
    for found in _QUOTED.finditer(said[len(_LEFT_OUT):]):
        try:
            text = ast.literal_eval(found.group(0))
        except (ValueError, SyntaxError):
            continue
        if isinstance(text, str) and text.strip():
            out.append(text)
    return out


def chosen_text(doubt: dict, text: str | None) -> str:
    """Which of the doubt's texts is to be written: the one named, or its only one."""
    words = writable(doubt)
    if text is not None and text in words:
        return text
    if text is None and len(words) == 1:
        return words[0]
    raise decisions.Refused("Say which of the texts to write: the doubt has "
                            + ", ".join(f"\u201c{w}\u201d" for w in words) + ".")


def write_text(tree: ET.ElementTree, part: str | None, measure: int | None, text: str, placement: str | None = None) -> str:
    """Write `text` over bar `measure` of `part` as the editor writes a text:
    a change of instrument where the words name one (its sound with it where
    they name exactly one), otherwise words on how to play."""
    if not isinstance(measure, int) or isinstance(measure, bool):
        raise decisions.Refused("Say which bar to write it at.")
    named = instruments.in_text(text)
    op = {"op": "text", "part": part, "measure": measure, "text": text, "placement": "below" if placement == "below" else "above",
          "kind": "instrument" if named or instrument_doubts.names_one(text) else "expression"}
    if len(named) == 1:
        op["instrument"] = named[0]
    edits.begin(tree)
    try:
        done = edits.apply(tree, op)
    except edits.Refused as refused:
        raise decisions.Refused(str(refused)) from None
    finally:
        edits.finish(tree)
    return done.said


def written(doubts: list[dict], index: int, tree: ET.ElementTree, part: str | None, measure: int,
            text: str | None) -> list[dict]:
    """The doubts after the text was written: this one names the bar it went
    to, and what it named that is still to place is a doubt of its own, at the
    end, so that no index moves."""
    doubt = doubts[index]
    words = writable({**doubt, "resolved": ""})
    chosen = chosen_text({**doubt, "resolved": ""}, text)
    parts = tree.getroot().findall("part")
    found = next((p for p in parts if p.get("id") == part), parts[0] if parts else None)
    bars = found.findall("measure") if found is not None else []
    number = bars[measure].get("number") if 0 <= measure < len(bars) else None
    out = [dict(d) for d in doubts]
    out[index] = {**out[index], "part": found.get("id") if found is not None else part, "measure": measure,
                  "number": number}
    rest = list(words)
    rest.remove(chosen)
    if rest:
        listed = "; ".join(repr(t) for t in rest)
        detail = re.sub(r"^\d+ text\(s\)", f"{len(rest)} text(s)", str(doubt.get("detail", "")))
        detail = re.sub(r"left out: .*$", f"left out: {listed}", detail, flags=re.S)
        out.append({**{k: v for k, v in doubt.items() if k not in ("index", "rank", "no")},
                    "detail": detail, "suggestions": [_LEFT_OUT + listed], "resolved": ""})
    return out


def _has_heads(doubt: dict) -> bool:
    """Whether a doubt says which notes have another head on the original, and which."""
    return (doubt.get("kind") == noteheads.UNSURE and bool(doubt.get("heads")) and doubt.get("shape") in edits.HEADS
            and not doubt.get("resolved"))


def offered(doubt: dict) -> str | None:
    """Which of `OFFERS` a doubt's candidate is, from the doubt alone; None
    where it has nothing a person can take, or it has been taken."""
    if doubt.get("alone"):          # the other readings of this bar are not to be had as this part (`sharing`)
        return None
    if len(many_bars.of(doubt)) > 1:
        # (any other offer is of one bar: taken, it would close the question for all of them)
        return "heads-as-printed" if _has_heads(doubt) else None
    if takeable(doubt):
        return "second-engine-bar"
    if doubt.get("measure") is None or not doubt.get("part"):
        return None
    if doubt.get("kind") == "second-reading-differs":
        return "second-reading-bar" if doubt.get("suggestions") and not doubt.get("resolved") else None
    if dropped_bars.still_put_in(doubt):
        return "take-bar-out"
    if doubt.get("resolved"):
        return None
    if doubt.get("kind") == instrument_doubts.KIND and doubt.get("text"):
        return "instrument"
    if doubt.get("kind") == "rhythm-as-printed" and doubt.get("suggestions"):
        return "rhythm-as-printed"
    if dropped_bars.offer(doubt):
        return "put-bar-in"
    if doubt.get("kind") == repeat_signs.UNREAD and _repeated(doubt):
        return "repeat-previous-bar"
    if _has_heads(doubt):
        return "heads-as-printed"
    if doubt.get("kind") == record.KIND and isinstance(doubt.get("offer"), dict):
        return "recorded-otherwise"
    return None


# Doubts about words, not the notes of a bar: another reading of the bar's
# notes is no answer to them.
_ABOUT_WORDS = {"instrument", "text", "staff-text", "front-matter", "rehearsal-marks",
                "one-instrument"}


def other_reading(doubt: dict) -> bool:
    """Whether the first engine's own other reading of the doubt's bar may be
    offered beside it as a reading to choose (`choices` shows it only where
    that reading has the bar otherwise): an open doubt about the notes of one
    bar that offers nothing of its own.  The owner, 2026-12-10, on a rest the
    two readings counted differently: "this should be an A or B reading
    selection, not a yes no, as the two readings don't agree"."""
    return (len(many_bars.of(doubt)) == 1 and bool(doubt.get("part")) and not doubt.get("alone")
            and not doubt.get("resolved") and doubt.get("kind") not in _ABOUT_WORDS
            and offered(doubt) is None)


def chosen_offer(doubt: dict, asked: str | None) -> str | None:
    """What a take asks for: the doubt's own offer, else the other reading of
    its bar where the person chose that card (`other_reading`)."""
    return offered(doubt) or ("second-reading-bar" if asked == "second-reading-bar"
                              and other_reading(doubt) else None)


def _repeated(doubt: dict) -> str | None:
    """The number of the bar an unread sign's doubt offers to repeat."""
    found = next((m for m in map(_REPEAT.match, doubt.get("suggestions") or []) if m), None)
    return found.group(1) if found else None


def write_heads(tree: ET.ElementTree, doubt: dict) -> str:
    """Every note of `doubt["heads"]` still where the doubt found it, with the head it says is printed.  Nothing else
    of the note is touched; one moved or taken out since is left as it is, and said."""
    part = next((p for p in tree.getroot().findall("part") if p.get("id") == doubt["part"]), None)
    measures = part.findall("measure") if part is not None else []
    divisions, shape, done = noteheads._divisions(part) if measures else [], doubt["shape"], set()
    for at in sorted({h[0] for h in doubt["heads"]}):
        if not 0 <= at < len(measures):
            continue
        placed = noteheads._staff_notes(measures[at], doubt.get("staff") or 1, divisions[at])
        for _bar, pitch, onset in (h for h in doubt["heads"] if h[0] == at):
            for when, note in placed:
                if "".join(noteheads._line(note) or ()) == pitch and abs(float(when) - float(onset)) < 0.01:
                    edits.set_head(note, shape)
                    done.add((at, pitch, onset))
    if not done:
        raise decisions.Refused("None of these notes is where it was read any more.")
    gone = len(doubt["heads"]) - len(done)
    return (f"{len(done)} {'notehead' if len(done) == 1 else 'noteheads'} written as {shape}"
            + (f"; {gone} changed since {'was' if gone == 1 else 'were'} left as {'it is' if gone == 1 else 'they are'}" if gone else ""))


def apply(action: str, tree: ET.ElementTree, doubts: list[dict], index: int, pages: list,
          second: ET.ElementTree | None = None, seen: dict | None = None,
          paired: tuple | None = None, instrument: str | None = None,
          at: tuple | None = None) -> tuple[str, tuple[int, int] | None]:
    """Do what `doubts[index]` offers to `tree`, in place.

    `second` is the reading the offer takes its bar from (the second engine's,
    or the first engine's own other one) and `seen` what the first engine
    saw on each page, for the offers that need them (`OFFERS`); `pages` is the
    sidecar's list of which bars are on which page.  Returns a sentence saying
    what was done and, where a bar went in or came out, (its measure index,
    how many bars: negative for out) -- `doubts` then follows its bars, in
    place.  Raises `decisions.Refused`, nothing changed, where the file is no
    longer as the doubt found it.  `paired` is `decisions.pairing(tree,
    second)` where the caller has it (it does not depend on the bar).  `at`
    is (part, measure, text) for a text written at a bar a person picked.
    """
    doubt = doubts[index]
    if action == WRITE:
        part, measure, text = at or (None, None, None)
        return write_text(tree, part, measure, chosen_text(doubt, text), doubt.get("placement")), None
    part, measure = doubt["part"], int(doubt["measure"])
    if action in ("second-engine-bar", "second-reading-bar"):
        decisions.bar_of(tree, part, measure, doubt.get("number"))
        return decisions.take_bar(tree, second, part, measure, paired), None
    if action == "rhythm-as-printed":
        from .. import rhythm

        decisions.bar_of(tree, part, measure, doubt.get("number"))
        # Only the page the bar is on is read again: every bar of a page is
        # laid out afresh to find the one, and a long piece has many pages.
        spans = [SimpleNamespace(**span) for span in pages]
        spans = page_spans.of_part(spans, part, page_spans.ids_of(tree))
        here = [s for s in spans if isinstance(getattr(s, "first_measure", None), int)
                and isinstance(getattr(s, "measures", None), int)
                and s.first_measure <= measure < s.first_measure + s.measures]
        return rhythm.take(
            page_spans.view(tree, spans[0]) if spans else tree, here or spans,
            {int(page): reading for page, reading in (seen or {}).items()},
            part, measure, doubt.get("staff")), None
    if action == "take-bar-out":
        said, at, by = dropped_bars.take_out(tree, doubts, index)
        return said, (at, by)
    if action == "put-bar-in":
        said, at, by = dropped_bars.put_in_chosen(tree, second, doubts, index)
        return said, (at, by)
    if action == "repeat-previous-bar":
        decisions.bar_of(tree, part, measure, doubt.get("number"))
        return repeat_signs.repeat_previous(tree, part, measure, _repeated(doubt)), None
    if action == "heads-as-printed":
        return write_heads(tree, doubt), None
    if action == "recorded-otherwise":
        try:
            return record.take_other(tree, doubt), None
        except edits.Refused as refused:
            raise decisions.Refused(str(refused)) from None
    if action == "instrument":
        if not instrument:
            raise decisions.Refused("Say which instrument it is.")
        return instrument_doubts.choose(tree, doubt, instrument, doubts), None
    raise decisions.Refused("This doubt offers nothing that can be taken.")
