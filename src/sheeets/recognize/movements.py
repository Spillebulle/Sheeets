"""Putting a page back together when the engine cut it into movements.

Audiveris decides it has found a new *movement* whenever a system is indented,
and an indented system is ordinary printing — a section that starts part way
across the page, a repeat, a change of tempo given its own line.  When it does,
it exports one `.mxl` per movement and **no combined file at all**.

Measured on the photograph case (`score001` of castell-coch-percussion): three
movements holding 28, 38 and 27 measures — 37, 135 and 59 notes.  The old
`_unpack` opened `packed[0]` and returned it, so the run kept 28 measures and
37 notes and dropped 65 measures and 194 notes, silently.  That is the whole of
the "28 bars of about 104" this case is known for.

Joining them is not concatenation, because the pieces disagree:

* **`divisions` differs per movement** — 6, 12 and 4 on that page.  A
  `<duration>` means nothing without the `divisions` in force, so appending
  movement 2's measures under movement 1's declaration would turn every one of
  its quarter notes into a half.  Everything is rescaled to the lowest common
  multiple instead, which is exact (the multiplier is always a whole number)
  and leaves one `divisions` **value** in force over the whole page.  The node
  is still restated once per movement — three of them on that page, at measures
  0, 28 and 66, all reading 12 — and `score_xml.smooth_seams` drops the
  restatements downstream, which it has to: any `<attributes>` mid-run stops
  musicxml2ly merging a multi-measure rest.

  A movement that declares no usable `divisions` at all cannot be rescaled, and
  reading its durations at the joined scale is the same corruption in the other
  direction — measured, a quarter note of movement 2 came out as an eighth.
  Such a movement is left out and said so, rather than passed on silently or
  left for `score_xml.sanitize`, which would back-fill it from a *different*
  movement's declaration and halve its notes.
* **Only the first movement carries a `<time>`** — movement 2 prints a clef of
  its own and no metre, and movement 3 prints neither.  That is correct
  MusicXML for the page: the metre and the clef are printed once and stay in
  force.  Each movement being its own document is what hid it, and joining them
  restores the inheritance with nothing invented — but two thirds of that page
  is then measured against a `<time>` its bars were never printed with, so the
  join says which bars those are (`describe`) rather than leaving a proofreader
  to find out.

A movement begins where a system is indented, so the first measure of every
appended movement is also the first measure of a system.  It is marked as one,
because `score_xml.systems_of` is how a page's recognised measures are lined up
with the systems a human counts on the scan, and without the mark the join
would fuse two systems into one and cost the reconciliation a span.

**This module imports nothing from a later stage.**  `score_xml.merge_trees`
does a similar-looking thing and is not reachable from here: `recognize/` runs
before `score_xml.py` and may not import it (CLAUDE.md, "Shape").  It would not
fit anyway — it joins *pages* of one part, so it takes the first `<part>` only
and never rescales.
"""

from __future__ import annotations

import copy
import io
import math
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET

SCORE_SUFFIXES = (".mxl", ".musicxml", ".xml")


@dataclass
class Joined:
    """A page put back together, and what had to be done to it to get there.

    `notes` is the point of the class.  A page reassembled out of three
    documents, two thirds of it measured against a metre printed in a document
    it was never in, is exactly the kind of thing this project may not do
    quietly (CLAUDE.md, "Every change is reported").  The lines here are plain
    sentences about one page; `retype` prefixes each with its page number and
    puts it in the report's warnings.
    """

    tree: ET.ElementTree
    notes: list[str] = field(default_factory=list)


def movement_files(out_dir: Path, stem: str) -> list[Path]:
    """Every file the engine wrote for one page image, in movement order.

    `<stem>.mvt1.mxl`, `<stem>.mvt2.mxl`, … sorted **numerically**: plain string
    order puts `mvt10` between `mvt1` and `mvt2`, and a page of eleven movements
    would come back shuffled with nothing to show for it.

    Where there are no movement files this is the single score the engine wrote,
    and where both a `.mxl` and a plain file exist for the same movement the
    `.mxl` wins: it is the engine's own artefact, and the plain one may be an
    earlier — possibly truncated — unpacking of it.
    """
    out_dir = Path(out_dir)
    numbered: dict[int, dict[str, Path]] = {}
    singles: dict[str, Path] = {}
    pattern = re.compile(rf"^{re.escape(stem)}(?:\.mvt(\d+))?$", re.IGNORECASE)
    for path in sorted(out_dir.rglob(f"{stem}*")):
        if not path.is_file() or path.suffix.lower() not in SCORE_SUFFIXES:
            continue
        match = pattern.match(path.stem)
        if match is None:
            continue
        suffix = path.suffix.lower()
        if match.group(1) is None:
            singles.setdefault(suffix, path)
        else:
            numbered.setdefault(int(match.group(1)), {}).setdefault(suffix, path)

    def preferred(found: dict[str, Path]) -> Path:
        for suffix in SCORE_SUFFIXES:
            if suffix in found:
                return found[suffix]
        raise AssertionError("unreachable")  # pragma: no cover

    if numbered:
        return [preferred(numbered[key]) for key in sorted(numbered)]
    return [preferred(singles)] if singles else []


def score_bytes(path: Path) -> bytes:
    """The MusicXML inside a file, unzipping a compressed `.mxl` if need be."""
    path = Path(path)
    if path.suffix.lower() != ".mxl":
        return path.read_bytes()
    with zipfile.ZipFile(path) as archive:
        # A .mxl holds META-INF/container.xml naming the real score; the score
        # is the only other .xml in there, so take that.
        names = [n for n in archive.namelist()
                 if n.lower().endswith((".xml", ".musicxml")) and "META-INF" not in n]
        if not names:
            raise RuntimeError(f"{path} contains no score")
        return archive.read(names[0])


def join(sources: list[Path]) -> Joined:
    """Join the movements of one page into the single document a page is."""
    if not sources:
        raise ValueError("nothing to join")
    roots = [ET.parse(io.BytesIO(score_bytes(path))).getroot() for path in sources]
    return join_roots(roots)


def describe(out_dir: Path, stem: str) -> list[str]:
    """What joining this page did, in sentences, or nothing if it was one page.

    Also whether the engine had to read it with the OCR off
    (`without_text_marker`), which is the other thing done to a page between
    the engine and its file that the file cannot show.

    Asked by `retype` so that the report can say a page arrived as several
    documents.  A page of one movement is handed on byte for byte and has
    nothing to declare, and this returns `[]` without parsing anything.

    The join is re-done rather than remembered.  It is milliseconds — the
    minutes are in the engine and in the `.mxl` already on disk — and one
    answer computed one way cannot drift from the answer the run acted on.
    """
    marker = without_text_marker(out_dir, stem)
    said = [marker.read_text(encoding="utf-8").strip()] if marker.exists() else []
    sources = movement_files(Path(out_dir), stem)
    if len(sources) < 2:
        return said
    return said + join(sources).notes


def without_text_marker(out_dir: Path, stem: str) -> Path:
    """The note an engine leaves beside a page it had to read with the OCR off.

    A file and not a return value for the same reason as the join: a `--reuse`
    run takes the page from the cache and has to say it too.  Written by
    `engines.AudiverisRecognizer` after a crash in its text step.
    """
    return Path(out_dir) / f"{stem}.without-text.txt"


def join_roots(roots: list[ET.Element]) -> Joined:
    """The join itself, over parsed documents — the testable half."""
    if not roots:
        raise ValueError("nothing to join")
    notes: list[str] = []
    numbered = list(enumerate(roots, start=1))
    # What each movement was before anything was done to it.  Read now or not
    # at all: `_rescale` overwrites the `divisions` it declared, and the first
    # movement's `<part>` is the thing every later movement is appended *into*,
    # so by the end it holds the whole page and can no longer say how much of
    # the page was its own.
    before = {index: _Movement(
        divisions=_declared_divisions(root),
        measures=_measures_in(root),
        notes=len(root.findall(".//note")),
        time=_time_of(root),
        clef=root.find(".//clef") is not None,
    ) for index, root in numbered}

    # 1. A movement nobody can scale.  `_rescale` can only restate durations it
    #    knows the scale of, so a movement that declares no `divisions` (or
    #    declares 0, which Audiveris does emit) would be appended at whatever
    #    scale it was written in and read at the joined one.  Measured: a
    #    quarter note of movement 2 comes out as an eighth, silently.
    usable = [(index, root) for index, root in numbered
              if before[index].divisions is not None]
    if not usable:
        # Nothing on the page states its scale, so no movement is at the wrong
        # one *relative to the others* either: the target is 1, nothing is
        # rescaled, and the page is exactly as unreadable as a single movement
        # of it would have been.  That is not a reason to say nothing.
        notes.append(
            f"no movement on this page declares a usable <divisions>; the "
            f"{len(numbered)} movements were joined unscaled and every duration "
            f"on the original depends on a value the engine did not write down"
        )
        usable = numbered
    elif len(usable) < len(numbered):
        kept = {index for index, _ in usable}
        for index, root in numbered:
            if index not in kept:
                notes.append(
                    f"movement {index} declares no usable <divisions>, so its "
                    f"durations cannot be restated at the original's scale; it was "
                    f"left out — {before[index].measures} measure(s) and "
                    f"{before[index].notes} note(s) not carried over"
                )

    first_index, first = usable[0]
    parts = first.findall("part")
    if not parts:
        raise RuntimeError("the first movement has no <part>")

    target = _common_divisions([root for _, root in usable])
    for _, root in usable:
        for part in root.findall("part"):
            _rescale(part, target)

    joined = [(first_index, first)]
    for position, (index, root) in enumerate(usable[1:], start=1):
        others = root.findall("part")
        if len(others) != len(parts):
            # Dropping the odd part out quietly is the fault this module
            # exists to fix, and inventing a staff to hang it on would be
            # worse.  Refusing the whole page is worse again: it would leave a
            # one-page part with no measures at all, where the old bug at
            # least left a truncated one.  So the agreeing prefix is kept and
            # the shortfall is stated.
            rest = usable[position:]
            names = (f"movement {rest[0][0]}" if len(rest) == 1
                     else f"movements {rest[0][0]}-{rest[-1][0]}")
            notes.append(
                f"{names} hold {len(others)} part(s) where movement "
                f"{first_index} holds {len(parts)}; they were left out — "
                f"{sum(before[i].measures for i, _ in rest)} measure(s) not "
                f"carried over"
            )
            break
        for mine, theirs in zip(parts, _in_the_order_of(parts, others)):
            for measure_at, measure in enumerate(theirs.findall("measure")):
                copied = copy.deepcopy(measure)
                if measure_at == 0:
                    _starts_a_system(copied)
                mine.append(copied)
        joined.append((index, root))

    for part in parts:
        _renumber(part)
    if len(numbered) > 1:
        notes[:0] = _what_the_join_did(before, [index for index, _ in joined], target)
    return Joined(ET.ElementTree(first), notes)


@dataclass
class _Movement:
    """One movement as the engine wrote it, read before the join touches it."""

    divisions: int | None
    measures: int
    notes: int
    time: str | None
    clef: bool


def _what_the_join_did(before: dict[int, _Movement], joined: list[int],
                       target: int) -> list[str]:
    """The sentences a proofreader needs about a page that was reassembled.

    Two facts, and they are the two nothing else in the run can show.  That the
    page was several documents at all — no count of measures differs between a
    page the engine wrote whole and a page put back together.  And which bars
    are being measured against a `<time>` (and drawn with a `<clef>`) that was
    printed in a document they were not in: on the photograph case that is
    two thirds of the part, and the over-long-bar repair deletes notes on the
    strength of it.
    """
    scales = "/".join(str(before[index].divisions or 0) for index in joined)
    counts = [before[index].measures for index in joined]
    total = sum(counts)
    if len(joined) < 2:
        return [f"the engine split this page into {len(before)} movements; only "
                f"movement {joined[0]} of them could be joined, {total} bar(s)"]
    lines = [
        f"the engine split this page into {len(before)} movements; joined as "
        f"one page of {total} bars, restating divisions {scales} as {target}"
    ]

    first_bars = counts[0]
    spans, at = [], 1
    for count in counts:
        spans.append((at, at + count - 1))
        at += count
    appended = list(zip(joined[1:], spans[1:]))
    metre = before[joined[0]].time
    without_time = _span([span for index, span in appended if before[index].time is None])
    without_clef = _span([span for index, span in appended if not before[index].clef])

    where = (f"movement {joined[1]}" if len(appended) == 1
             else f"movements {joined[1]}-{joined[-1]}")
    appended_span = f"{spans[1][0]}-{spans[-1][1]}"
    line = f"bars {appended_span} come from {where}"
    if without_time:
        line += ("; they carry" if without_time == appended_span
                 else f"; bars {without_time} carry")
        line += (" no time signature of their own and are measured against the "
                 + (f"{metre} of bars 1-{first_bars}" if metre else
                    "engraver's default, no <time> being printed on the original"))
        if without_clef:
            line += f" (bars {without_clef} inherit its clef as well)"
        line += " — check the metre against the original"
    else:
        line += " and carry their own time signature"
    lines.append(line)
    return lines


def _span(spans: list[tuple[int, int]]) -> str:
    """`[(29, 66), (67, 93)]` as `29-93`; gaps are kept and listed."""
    merged: list[list[int]] = []
    for start, end in sorted(spans):
        if merged and start == merged[-1][1] + 1:
            merged[-1][1] = end
        else:
            merged.append([start, end])
    return ", ".join(f"{start}-{end}" for start, end in merged)


def _measures_in(root: ET.Element) -> int:
    part = root.find("part")
    return 0 if part is None else len(part.findall("measure"))


def _time_of(root: ET.Element) -> str | None:
    """The first time signature the movement prints, as `2/4`."""
    signature = root.find(".//time")
    if signature is None:
        return None
    beats = signature.findtext("beats")
    beat_type = signature.findtext("beat-type")
    if not beats or not beat_type:
        return None
    return f"{beats.strip()}/{beat_type.strip()}"


def _declared_divisions(root: ET.Element) -> int | None:
    """The first `divisions` above zero this movement states, or None.

    None means the movement cannot be restated at another scale, and a
    duration in it means nothing that can be compared with a duration in
    another movement.  Zero counts as None: `score_xml.sanitize` records
    Audiveris emitting `<divisions>0</divisions>`, and a zero here is the
    engine saying it does not know either.
    """
    for node in root.iter("divisions"):
        value = _whole(node.text)
        if value and value > 0:
            return value
    return None


def _in_the_order_of(parts: list[ET.Element], others: list[ET.Element]) -> list[ET.Element]:
    """Line a movement's parts up with the first movement's, by id where it can.

    Audiveris numbers the parts of each movement from P1, so the ids usually
    match; positional order is the fallback and is the same answer whenever
    they do.
    """
    by_id = {part.get("id"): part for part in others if part.get("id")}
    if len(by_id) == len(others) and all(part.get("id") in by_id for part in parts):
        return [by_id[part.get("id")] for part in parts]
    return others


def _common_divisions(roots: list[ET.Element]) -> int:
    """The lowest common multiple of every `divisions` any movement declares.

    Rescaling to this is exact: the multiplier for each movement is a whole
    number, so no duration is ever rounded.  A `divisions` of 0 — which
    Audiveris does emit, see `score_xml.sanitize` — is meaningless and is left
    for `sanitize` to replace rather than used here.
    """
    target = 1
    for root in roots:
        for node in root.iter("divisions"):
            value = _whole(node.text)
            if value and value > 0:
                target = math.lcm(target, value)
    return target


def _rescale(part: ET.Element, target: int) -> None:
    """Restate one part in `target` divisions per quarter note.

    Every `<duration>` and every `<offset>` is counted in divisions, so all of
    them move together; nothing else in a measure does.

    The value in force starts as the *first* one the part declares rather than
    as nothing, so that a part which states its divisions late does not have
    the measures before that point left behind at the old scale — which would
    be the same silent corruption in miniature.
    """
    current = next((value for value in
                    (_whole(node.text) for node in part.iter("divisions"))
                    if value and value > 0), 0)
    for measure in part.findall("measure"):
        for attributes in measure.findall("attributes"):
            for node in attributes.findall("divisions"):
                value = _whole(node.text)
                if value and value > 0:
                    current = value
                    node.text = str(target)
        if current <= 0 or current == target:
            continue
        if target % current:  # impossible for a common multiple; refuse anyway
            raise RuntimeError(f"cannot restate divisions {current} as {target}")
        factor = target // current
        for tag in ("duration", "offset"):
            for node in measure.iter(tag):
                value = _whole(node.text)
                if value is not None:
                    node.text = str(value * factor)


def _starts_a_system(measure: ET.Element) -> None:
    """Say that this measure begins a system, because a movement does."""
    printing = measure.find("print")
    if printing is None:
        printing = ET.Element("print")
        measure.insert(0, printing)
    # Said outright even where a `new-page` is already there: `systems_of`
    # looks for `new-system` and nothing else, and a page break is a system
    # break too.
    printing.set("new-system", "yes")


def _renumber(part: ET.Element) -> None:
    """Number the joined measures as one run of bars.

    Every movement starts again at 1, so joined untouched a page holds three
    bar 1s.  The page's *first* number is kept, because a pickup Audiveris
    numbers 0 is a real statement about the music; everything after it counts
    on from there.
    """
    measures = part.findall("measure")
    if not measures:
        return
    number = _whole(measures[0].get("number"))
    if number is None:
        number = 1
        measures[0].set("number", "1")
    for measure in measures[1:]:
        number += 1
        measure.set("number", str(number))


def _whole(text: str | None) -> int | None:
    text = (text or "").strip()
    if not text:
        return None
    body = text[1:] if text[:1] == "-" else text
    return int(text) if body.isdigit() else None
