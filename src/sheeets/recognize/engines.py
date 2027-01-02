"""The optical music recognition engines Sheeets knows how to drive.

None of them is bundled — each is a program somebody else wrote, found on PATH
or pointed at with an environment variable.  What is written here is only how to
call it and where its answer lands:

    SHEEETS_OEMER       path to the `oemer` executable
    SHEEETS_AUDIVERIS   path to the Audiveris launcher script
    SHEEETS_OMR_COMMAND a command template, for anything else

Both engines are given **a page of the extracted part**, not the original score
and not a single strip.  A strip is too small — oemer works out its scale from
the staves it can see and divides by zero on one line of music.  The original
score is the wrong question: the point of the part is that the other eighteen
staves are gone.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from . import movements, register


class OemerRecognizer:
    """https://github.com/BreezeWhite/oemer — end-to-end neural OMR, Python.

    Fast to install and it will read anything, but it assumes a piano score: it
    returns a grand staff with a treble and a bass clef whatever it was given,
    so a one-staff part comes back with an empty staff attached and percussion
    comes back as pitches.  Useful as a draft; see NOTES.md for what it did to
    the percussion part.
    """

    def __init__(self, command: str | None = None) -> None:
        self._explicit = command

    @property
    def name(self) -> str:
        return "oemer"

    @property
    def command(self) -> str:
        return self._explicit or os.environ.get("SHEEETS_OEMER", "oemer")

    def available(self) -> bool:
        return shutil.which(self.command) is not None

    def recognize_page(self, image: Path, out_dir: Path, timeout: int = 1800) -> Path:
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [self.command, str(image), "-o", str(out_dir)],
            check=True, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
        produced = out_dir / f"{Path(image).stem}.musicxml"
        if not produced.exists():
            raise RuntimeError(f"oemer wrote no MusicXML for {image.name}")
        return produced


# Audiveris 5.6.2 crashes in its TEXTS step on a tempo mark such as "Andante
# (c. ♩. = 62)" (OCR'd "Andante (c. J. = 62)"): `MetronomeInter.create` takes
# everything between "(" and "=" as the note, "c. J.", which is two OCR words,
# finds it in neither the word holding "=" nor the one before, and gives up
# before setting `ctx.charCount`; `buildWords` then unboxes it.  It logs the
# exception, exports nothing and exits 0.  No constant turns metronome parsing
# off -- a line is a metronome whenever its text matches the pattern -- but
# `TesseractOCR.useOCR` (in the jar, not the documentation) turns the OCR off,
# and the step then has no text to parse.  Measured on that page (2026-11-11):
# the crash at all three page sizes; with the OCR off it reads, 43 bars, and
# its notes are identical to a run with text on in which only the metronome
# role is kept off that line (`TextRole.maxTinyLength=200`).
TEXT_STEP = "org.audiveris.omr.text.TextsStep"
NO_TEXT = "org.audiveris.omr.text.tesseract.TesseractOCR.useOCR=false"


class AudiverisRecognizer:
    """https://github.com/Audiveris/audiveris — the established open-source OMR.

    Slower, needs Java and Tesseract, and has to be built; in exchange it reads
    a single staff as a single staff, keeps multi-bar rests, and exports
    compressed MusicXML (.mxl), which is unzipped here.
    """

    # Audiveris will not load an image above a pixel count ("Too large image:
    # 34,813,392 pixels (vs 20,000,000 max)").  It says so in its log and
    # exits cleanly having written nothing, so the caller has to know the
    # limit — and twenty million is too low to be useful: an A4 page at
    # 300 dpi is 8.7, so a dense score cannot be enlarged past about 17 px
    # between staff lines, where the engine reads best at 25 to 30.  The limit
    # is a constant (`LoadStep.maxPixelCount`, found in the jar, not in the
    # documentation) and is raised for each run here.  The price is time: a
    # 35-million-pixel page took 167 s where the same page at 9 million takes
    # about 15.
    max_pixels = 40_000_000

    def __init__(self, command: str | None = None, switches: tuple[str, ...] = ()) -> None:
        self._explicit = command
        self._switches = switches

    @property
    def cache_folder(self) -> str:
        """Where this setting's pages are kept: another setting is another reading."""
        return "-".join(("xml", *sorted(self._switches)))

    def drum_reader(self) -> "AudiverisRecognizer":
        """The same engine set to read drum notation.

        Off by default, the engine finds no x-noteheads at all: 0 of 1,330 on
        five engraved kit parts, with the notes around them lost too (F1 0.48
        over six kit parts).  With `drumNotation` the same parts give 0.90.
        It cannot simply be left on: on a marimba part it took 0.79 to 0.67 and
        invented 71 x-noteheads.  `crossHeads` alone measured the same on kit
        and worse on bass drum (0.50 against 0.59).
        """
        # `smallHeads` reads flams: a snare part 0.40 to 0.85 at one reading,
        # kit 0.82 to 0.87.  On real piano it cost 0.514 to 0.500, so drum
        # pages only.
        return AudiverisRecognizer(self._explicit,
                                   switches=(*self._switches, "drumNotation", "smallHeads"))

    @property
    def name(self) -> str:
        return "audiveris"

    @property
    def command(self) -> str:
        return self._explicit or os.environ.get("SHEEETS_AUDIVERIS", "audiveris")

    def available(self) -> bool:
        command = self.command
        return bool(shutil.which(command) or Path(command).is_file())

    def recognize_page(self, image: Path, out_dir: Path, timeout: int = 1800) -> Path:
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        stem = Path(image).stem
        marker = movements.without_text_marker(out_dir, stem)
        marker.unlink(missing_ok=True)
        said = self._run(image, out_dir, timeout)
        if movements.movement_files(out_dir, stem) or TEXT_STEP not in said:
            return _unpack(out_dir, stem)
        # Audiveris 5.6.2 died in its text step and exported nothing.  The
        # one cause seen is a tempo mark with "c." before its note, which
        # every page size of the page hits alike; see `TEXT_STEP`.  A reading
        # without words is still a check of the notes, so the page is read
        # again with the OCR off, and says so.  Only here: a page that reads
        # keeps the settings the fleet was measured with.
        self._run(image, out_dir, timeout, "-constant", NO_TEXT)
        produced = _unpack(out_dir, stem)
        marker.write_text(
            "audiveris crashed recognising the text on this page and wrote nothing; "
            "read again without text, so its words, tempo and dynamics marks "
            "written as text are missing from this reading\n", encoding="utf-8")
        return produced

    def _run(self, image: Path, out_dir: Path, timeout: int, *extra: str) -> str:
        switches = [
            argument for name in self._switches
            for argument in ("-constant", f"org.audiveris.omr.sheet.ProcessingSwitches.{name}=true")
        ]
        done = subprocess.run(
            [self.command, "-batch", "-export",
             "-constant", f"org.audiveris.omr.step.LoadStep.maxPixelCount={self.max_pixels}",
             *switches, *extra,
             "-output", str(out_dir), "--", str(image)],
            check=True, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
        return (done.stdout or "") + (done.stderr or "")

    def cached_page(self, image: Path, out_dir: Path) -> Path | None:
        """What an earlier run left for this page, if it can still be believed.

        The expensive artefacts are the `.omr` and the `.mxl` — minutes of
        Audiveris each — and they are kept.  The unpacked `.musicxml` beside
        them costs milliseconds and is **rebuilt** rather than trusted, because
        a `.musicxml` written before this module existed holds the first
        movement only and matches the same name.  A cache like that is
        indistinguishable from a good one by its name, its date or its shape,
        and it survives every `--reuse` run forever: the photograph case was
        stuck at 28 of its 93 measures with nothing on screen to say so.

        Rebuilding from the movements on disk is also why a good cache is not
        thrown away: nothing here re-runs the engine.
        """
        out_dir = Path(out_dir)
        if not movements.movement_files(out_dir, Path(image).stem):
            return None
        return _unpack(out_dir, Path(image).stem)


_STAMP = threading.Lock()
RETRY_AFTER = 5.0      # seconds before a page that stopped with an error is read again


class CopisteriaRecognizer:
    """https://github.com/kobimusic/copisteria — a learned reader of printed music.

    On 96 real piano systems with an answer key it gets 0.868 of notes right
    where Audiveris gets 0.576 (`NOTES.md`, "A second engine").  It runs from
    its own environment through a command, `copisteria` on PATH or named by
    `SHEEETS_COPISTERIA`, taking an image and `--out`.  It has no class for an
    x-notehead and does not read a bar's worth of text as Audiveris does.

    `detector` is its `--detector`: the one setting it has, "2m" for the
    smaller of its two detectors.
    """

    #: It writes the file, so a part a later page is the first to print is a
    #: part of the file (`transcribe.join_pages`, `widen`).
    writes_every_staff = True

    def __init__(self, detector: str = "") -> None:
        self.detector = detector

    @property
    def name(self) -> str:
        return "copisteria"

    def second_opinion(self) -> "CopisteriaRecognizer | None":
        """The same engine reading with its small detector, for a second
        reading of a page; None from the one that already is.

        A page at another size is not a second reading: it rescales every page
        to its own staff size, and a simulated photocopy at x0.85 and at 30 px
        a staff came back byte for byte the same file.  The small detector is
        a different opinion (3 to 4 % of generated bars and a quarter of
        engraved percussion bars differ) and a worse one alone on percussion,
        so it is never the reading the file holds (`two_engines.read_again`).
        """
        return None if self.detector else CopisteriaRecognizer(detector="2m")

    @property
    def command(self) -> str:
        return os.environ.get("SHEEETS_COPISTERIA", "copisteria")

    def available(self) -> bool:
        command = self.command
        return bool(shutil.which(command) or Path(command).is_file())

    @property
    def model(self) -> str:
        """Another checkpoint for its evidence model, named by
        `SHEEETS_COPISTERIA_MODEL`; empty for the one it ships with.

        Opt-in, and never the default: every figure in `NOTES.md` before
        2026-11-30 was read with the released weights.  The one made here was
        trained on engraved percussion (`NOTES.md`, "An evidence model taught
        on percussion") and is measured only there.
        """
        return os.environ.get("SHEEETS_COPISTERIA_MODEL", "").strip()

    def _same_model(self, out_dir: Path, claim: bool = False) -> bool:
        """Whether the readings in `out_dir` were made with the model in use.

        A reading kept from one model and reused under another is the mix a
        comparison must never hold, and nothing in the file says which it
        was.  So the folder is stamped; `claim` empties a folder stamped
        otherwise and takes it.
        """
        stamp = Path(out_dir) / "evidence-model.txt"
        was = stamp.read_text(encoding="utf-8").strip() if stamp.exists() else ""
        now = Path(self.model).name if self.model else ""
        if was == now or not claim:
            return was == now
        with _STAMP:
            was = stamp.read_text(encoding="utf-8").strip() if stamp.exists() else ""
            if was != now:
                for stale in [*Path(out_dir).glob("*.musicxml"), *Path(out_dir).glob("*.reading.json")]:
                    stale.unlink()
                if now:
                    stamp.write_text(now, encoding="utf-8")
                else:
                    stamp.unlink()
        return True

    def _run(self, command: Sequence[str], timeout: int) -> None:
        """Run it, and again where it stops with an error: a page is never
        lost to a passing one.

        On 2026-12-02 the GPU worker lost one page of six on the owner's part
        (348 bars for 410) to an exit status 1, where the same image and the
        same page read without fault elsewhere; the card is shared with other
        programs.  So: once more as it was, then, where it runs on a GPU, on
        the processor.  What it said is kept in the error, because nothing
        else keeps it.
        """
        gpu = os.environ.get("COPISTERIA_DEVICE", "").strip().lower() == "cuda"
        tries = [None, None, *(["cpu"] if gpu else [])]
        for turn, device in enumerate(tries):
            try:
                subprocess.run(
                    command, check=True, capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=timeout,
                    env={**os.environ, "COPISTERIA_DEVICE": device} if device else None)
                return
            except subprocess.CalledProcessError as exc:
                if turn + 1 < len(tries):
                    time.sleep(RETRY_AFTER)
                    continue
                said = [line.strip() for line in (exc.stderr or exc.stdout or "").splitlines()
                        if line.strip()]
                raise RuntimeError(f"copisteria stopped with exit status {exc.returncode} "
                                   f"{len(tries)} times: {said[-1] if said else 'it said nothing'}"
                                   ) from exc

    def recognize_page(self, image: Path, out_dir: Path, timeout: int = 1800) -> Path:
        out_dir = Path(out_dir).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        self._same_model(out_dir, claim=True)
        produced = out_dir / f"{Path(image).stem}.musicxml"
        self._run([shutil.which(self.command) or self.command, str(Path(image).resolve()),
                   "--out", str(out_dir), *(["--detector", self.detector] if self.detector else []),
                   *(["--model", str(Path(self.model).resolve())] if self.model else [])], timeout)
        if not produced.exists():
            raise RuntimeError(f"copisteria wrote no MusicXML for {Path(image).name}")
        # It can write a file that holds no music, and a page with no parts
        # stops the joining dead; as a failed page it is merely reported.
        if b"<part " not in produced.read_bytes():
            produced.unlink()
            raise RuntimeError(f"copisteria found no music on {Path(image).name}")
        mark_systems(produced, Path(image))
        return produced

    def cached_page(self, image: Path, out_dir: Path) -> Path | None:
        produced = Path(out_dir) / f"{Path(image).stem}.musicxml"
        if not produced.exists() or not self._same_model(Path(out_dir)):
            return None
        mark_systems(produced, Path(image))
        return produced


def page_file(folder: Path, page: int, suffix: str) -> Path | None:
    """The file an engine left for page `page` (from 1): `page001<suffix>`, or
    the same page read under a preparation, `page001-<name><suffix>` (a finer
    render `-d529`, a page turned level `-deskew`).  `suffix` may hold a glob
    (`.dets_*.json`).  Where a reused folder holds more than one, the newest
    is the one just read; of two written at the same moment, the prepared one."""
    folder = Path(folder)
    if not folder.is_dir():
        return None
    plain = list(folder.glob(f"page{page:03d}{suffix}"))
    found = [*plain, *folder.glob(f"page{page:03d}-*{suffix}")]
    # written at the same moment (a copied cache): the prepared page is the one read
    return max(found, key=lambda path: (path.stat().st_mtime, path not in plain)) if found else None


def systems_from_detections(detections: list[dict], staves: int = 1) -> list[int] | None:
    """Bars per system, from where copisteria saw clefs and barlines.

    Its MusicXML has no system breaks, and without them nothing can use the
    bar numbers a page prints.  A clef marks each staff, and the barlines level
    with it are its bars.  On a crooked scan of a percussion part that gave 96
    bars over 14 systems, the 96 it wrote.  A part of `staves` staves takes its
    clefs that many at a time, and a system counts only if its staves agree.

    Measured on 175 pages of engraved percussion (2026-11-11): the plain count
    matched the bars written on 73; leaving out barlines that close nothing,
    and counting a two-staff system once, on 113.  On 177 (the same and two
    of a born-digital part), 110 before and 119 after leaving out clefs that
    change clef in mid-line and counting `:||:` once.  Where copisteria wrote
    its reading of the page, `mark_systems` uses that instead: it counts the
    page, and this counts the file.
    """
    lines = [d for d in detections if d.get("cls", "").startswith("barLine")]
    marks = [d for d in detections if not d.get("cls", "").startswith(STRUCTURE_CLASSES)]
    clefs = _line_clefs(detections, lines, marks)
    if not clefs or len(clefs) % staves:
        return None
    counts = [count for count, _rests in _bars_per_staff(clefs, lines, marks, detections)]
    systems = []
    for first in range(0, len(counts), staves):
        group = set(counts[first:first + staves])
        if len(group) != 1:
            return None
        systems.append(group.pop())
    return systems


def systems_from_reading(reading: dict, staves: int = 1) -> list[int] | None:
    """Bars per system, from copisteria's own reading of the page.

    Beside its MusicXML it writes `<page>.reading.json`.  The measure tokens in
    it come in the order it writes the bars -- system, staff, bar (its
    `features.page_arrays`) -- one per bar per staff, and its clef head is read
    on the first bar of every line.  So the lines are its systems, in its bars,
    which no count of the page's barlines can promise: where it drops an empty
    bar or takes a multi-bar rest's stroke for a barline, the page and its file
    differ, and a break counted off the page lands one bar out.

    Used only when the lines it gives agree with its layout's own count of
    staves and systems, and every system's staves hold as many bars.  Measured
    on 177 cached pages (2026-11-11): one measure token per written bar per
    staff on 170; marked 163 (the barline count 119); of the 117 Audiveris
    could check, 115 agree, and the other two were checked bar by bar and are
    right for copisteria's file.  Its token keys are not indices into the
    detections file (it merges boxes first), so no box is looked up here.
    """
    lines: list[int] = []
    for token in (reading.get("tokens") or {}).values():
        if ((token.get("cls") or {}).get("v")) != "measure":
            continue
        if opens_line(token) or not lines:
            lines.append(0)
        lines[-1] += 1
    if not lines or len(lines) % staves or len(lines) != reading.get("staves")             or len(lines) // staves != reading.get("systems"):
        return None
    systems = []
    for first in range(0, len(lines), staves):
        group = set(lines[first:first + staves])
        if len(group) != 1:
            return None
        systems.append(group.pop())
    return systems


# In a page's reading: on every measure token, whether it opens a line, where
# `place_lines` took the lines from where the bars stand (`opens_line`).
LINE = "sheeets_line"


def opens_line(token: dict) -> bool:
    """Whether a measure token of copisteria's reading opens a line: its
    clef head, or where `place_lines` placed the lines, what it said."""
    if LINE in token:
        return bool(token[LINE])
    clef = token.get("clef")
    return bool(clef.get("v")) if isinstance(clef, dict) else False


def _token_box(key: str, token: dict, detections: Sequence[dict]) -> list[float] | None:
    """The detector's box a token was read from, or None.  A token's key is
    the index of its box in the detections file, except for what the reader
    made with no box of its own (its `real.det` is 0.5): those take the next
    keys, which can be the indices of boxes it set aside.  So the box is the
    token's only where its class and its confidence are the box's: 383,873 of
    the 386,466 tokens of the picture sets (below) whose key is inside the
    detections file."""
    try:
        index = int(key)
    except (TypeError, ValueError):
        return None
    if not 0 <= index < len(detections):
        return None
    box, said = detections[index], token.get("real") or {}
    confidence = said.get("det") if isinstance(said, dict) else None
    if not isinstance(box, dict) or box.get("cls") != (token.get("cls") or {}).get("det") \
            or not isinstance(confidence, (int, float)) \
            or abs(float(box.get("conf", -1.0)) - float(confidence)) > 0.0015:
        return None
    return [float(v) for v in box["xyxy"]]


# What stands on a staff, not over or under it: where a bar with no box is.
_ON_THE_STAFF = ("note", "rest", "mRest", "multiRest", "mRpt", "multiRpt", "barLine", "clef",
                 "keySig", "meterSig", "accid")


def lines_by_place(reading: dict, detections: Sequence[dict]) -> list[int] | None:
    """Bars per line of copisteria's reading, from where its bars stand.

    A bar stands where its measure box is, or, for a bar the reader made with
    no box, over what is written in it on the staff (the boxes of the heads,
    rests, barlines, clefs and signs after its measure token: left edge, and
    the middle of their tops and bottoms; a dynamic under the staff stood a
    bar of rests on a line of its own).  A
    bar whose middle is lower than the last placed bar's by more than the
    page's measure boxes are tall (the middle of their heights: a staff)
    opens a line; one as much higher refuses the page.  Bars with no place
    between two lines go with the line before, from the first whose clef head
    was read on, which opens the line; none read between two lines refuses
    the page.  None where no bar has a place.

    A box's own edges are not the measure: a bar the reader made of a few
    heads is as tall as they are, and a measure box set aside can be a sliver
    (30 px against the staff's 87 on one page), so two bars of one line can
    stand clear of each other."""
    bars: list[list] = []
    for key, token in (reading.get("tokens") or {}).items():
        if not isinstance(token, dict):
            continue
        box = _token_box(key, token, detections)
        kind = str((token.get("cls") or {}).get("v") or "")
        if kind == "measure":
            bars.append([token, box, []])
        elif bars and box is not None and kind.startswith(_ON_THE_STAFF):
            bars[-1][2].append(box)
    heights = sorted(box[3] - box[1] for _token, box, _inside in bars if box is not None)
    if not heights:
        return None
    staff = heights[len(heights) // 2]
    lines: list[int] = []
    last: list[float] | None = None
    waiting: list[bool] = []          # bars of no place since `last`: clef head read
    for token, box, inside in bars:
        if box is None and inside:
            tops, bottoms = sorted(b[1] for b in inside), sorted(b[3] for b in inside)
            box = [min(b[0] for b in inside), tops[len(tops) // 2],
                   max(b[2] for b in inside), bottoms[len(bottoms) // 2]]
        if box is None:
            clef = token.get("clef")
            waiting.append(bool(clef.get("v")) if isinstance(clef, dict) else False)
            continue
        if last is None:
            lines.append(len(waiting) + 1)
        else:
            drop = (box[1] + box[3]) / 2 - (last[1] + last[3]) / 2
            if drop > staff:
                cut = next((k for k, head in enumerate(waiting) if head), len(waiting))
                if waiting and cut == len(waiting):
                    return None
                lines[-1] += cut
                lines.append(len(waiting) - cut + 1)
            elif drop < -staff:
                return None
            else:
                lines[-1] += len(waiting) + 1
        waiting = []
        last = box
    if not lines:
        return None
    lines[-1] += len(waiting)
    return lines


def place_lines(reading: dict, detections: Sequence[dict], staves: int,
                measures: Sequence[int]) -> bool:
    """Copisteria's lines from where its bars stand (`lines_by_place`), where
    its clef heads do not give its own count of lines and these do: every
    measure token is told whether it opens a line (`LINE`), so everything
    that walks the reading's lines (`opens_line`) walks these.  Only where
    they make up its own count of staves and systems (`systems_from_reading`)
    and every part's `measures`; True where the reading was changed.

    On a picture a clef head the reader did not read at a line's first bar
    runs two lines into one, and one read on a bar inside a line cuts it, and
    either way the page got no line breaks, so its printed bar numbers, rest
    counts and rehearsal letters could not be used.  Measured on the cached
    readings of the backup set's drawn pages made pictures, clean and with
    mild scan damage (2026-12-10): of 861 page readings whose clef heads
    give their lines, the places give the same lines on 833 and refuse or
    give another count of lines on 28 (never other lines of that count); of
    the 135 whose heads do not, they give lines that make up the measures
    written on 124.  NOTES.md, "The scan campaign, round s6".
    """
    if systems_from_reading(reading, staves) is not None:
        return False
    lines = lines_by_place(reading, detections)
    if not lines or not measures or any(count != sum(lines) for count in measures):
        return False
    tokens = [t for t in (reading.get("tokens") or {}).values()
              if isinstance(t, dict) and (t.get("cls") or {}).get("v") == "measure"]
    opening, at = set(), 0
    for count in lines:
        opening.add(at)
        at += count
    before = {id(t): t.get(LINE) for t in tokens if LINE in t}
    for index, token in enumerate(tokens):
        token[LINE] = index in opening
    if systems_from_reading(reading, staves) is None:
        for token in tokens:
            if id(token) in before:
                token[LINE] = before[id(token)]
            else:
                token.pop(LINE, None)
        return False
    return True


def _reading_lines(reading: dict) -> list[list[int]]:
    """Copisteria's lines as `systems_from_reading` splits them, each as the
    places (measures from the line's start, never 0) where a clef *symbol*
    follows a measure token.  Its tokens come measure first and the symbols
    printed in that bar after it, so a clef whose head it did not read is
    still there as a symbol, in the bar it was printed in."""
    lines: list[list[int]] = []
    counts: list[int] = []
    for token in (reading.get("tokens") or {}).values():
        kind = (token.get("cls") or {}).get("v") or ""
        if kind == "measure":
            if opens_line(token) or not counts:
                counts.append(0)
                lines.append([])
            counts[-1] += 1
        elif kind.startswith("clef_") and counts and counts[-1] > 1:
            at = counts[-1] - 1
            if at not in lines[-1]:
                lines[-1].append(at)
    return [[count, *places] for count, places in zip(counts, lines)]


def line_up(have: Sequence[int], shown: Sequence[int], slack: int = 1
            ) -> list[tuple[int, int]] | None:
    """Which of the page's lines (`shown`, bars per line counted off the page)
    each of the file's lines (`have`) holds, as (first, past-last) indices.

    The file's lines are the page's with some run together -- copisteria
    missed a clef head and wrote two lines as one -- and a bar here and there
    dropped or extra, at most `slack` on any line.  Returns the one way of
    running them together that differs from the page by fewest bars, or None
    where there is none or more than one: a break put in on a tie is a bar
    number and a rehearsal letter in the wrong place.
    """
    rows, columns = len(have), len(shown)
    if not rows or rows > columns:
        return None
    big = float("inf")
    cost = [[big] * (columns + 1) for _ in range(rows + 1)]
    ways = [[0] * (columns + 1) for _ in range(rows + 1)]
    back: list[list[int | None]] = [[None] * (columns + 1) for _ in range(rows + 1)]
    cost[0][0], ways[0][0] = 0, 1
    for i in range(rows):
        for j in range(columns):
            if cost[i][j] == big:
                continue
            total = 0
            for k in range(j + 1, columns - (rows - i - 1) + 1):
                total += shown[k - 1]
                off = abs(total - have[i])
                if off > slack:
                    if total > have[i]:
                        break
                    continue
                here = cost[i][j] + off
                if here < cost[i + 1][k]:
                    cost[i + 1][k], ways[i + 1][k], back[i + 1][k] = here, ways[i][j], j
                elif here == cost[i + 1][k]:
                    ways[i + 1][k] = min(2, ways[i + 1][k] + ways[i][j])
    if cost[rows][columns] == big or ways[rows][columns] != 1:
        return None
    out, k = [], columns
    for i in range(rows, 0, -1):
        j = back[i][k]
        out.append((j, k))
        k = j
    return out[::-1]


@dataclass
class Lined:
    """Copisteria's systems, lined up with the page's: bars per system as the
    breaks go in, and which of those systems still hold more than one of the
    page's lines because no break inside them could be placed."""
    counts: list[int]
    unplaced: list[int]


def systems_by_alignment(reading: dict, shown: Sequence[int], measures: int) -> Lined | None:
    """Copisteria's systems where its reading and the page each fall short.

    On the straightened crooked scan of the fleet (2026-11-11) the reading has
    13 lines for the page's 14 -- one clef head not read -- and the barlines
    level with each clef count 96 bars where the file holds 95, so
    `systems_from_reading` and `systems_from_detections` both refuse and the
    page had no breaks: no printed bar number and none of its ten rehearsal
    letters could be used.  Lined up (`line_up`), every break of the reading
    falls on a break of the page, and those go in.  Inside a line that holds
    two of the page's, a break goes in only with a witness: where the bars
    add up exactly, at the page's count; otherwise where copisteria's own
    clef symbol stands in the line, if the page's counts allow it there
    (no line holding more bars than the page shows for it).  Two witnesses
    that disagree, or none, and the line is left whole and named in
    `unplaced` -- only where that line is short of the page's bars, so the
    `missing-bars` doubt fires on the page and names it; anything else is
    refused.  One staff per system only; the file is never changed here
    beyond its breaks.

    Measured on 792 cached readings (2026-11-11): the reading alone marks 679;
    of the 113 it refuses, this lines up the one it is for (the crooked scan,
    13 breaks, all where copisteria's own measure boxes put them) and
    refuses the rest -- several parts or staves (93), no clef lines (7), an
    empty file (3), lines that differ by more than a bar (3), as many lines
    in the reading as on the page (3), a layout that disagrees (1), a reading
    that does not count the file (2).  No page marked before changed.
    """
    lines = _reading_lines(reading)
    have = [line[0] for line in lines]
    # Only the case it is for: fewer lines in the reading than its own layout
    # counted, and the page's clefs agreeing with that layout.  Lines that
    # differ only in their bars are not a missed head, and are left alone.
    if not have or sum(have) != measures or len(have) >= len(shown) \
            or reading.get("staves") != len(shown) or reading.get("systems") != len(shown):
        return None
    groups = line_up(have, list(shown))
    if groups is None:
        return None
    counts: list[int] = []
    unplaced: list[int] = []
    for line, (first, last) in zip(lines, groups):
        page = list(shown[first:last])
        if len(page) == 1:
            counts.append(line[0])
            continue
        found = []
        if sum(page) == line[0]:
            found.append(page)
        places = sorted(line[1:])
        if len(places) == len(page) - 1:
            split = [b - a for a, b in zip([0, *places], [*places, line[0]])]
            off = [p - s for p, s in zip(page, split)]
            if all(o >= 0 for o in off) or all(o <= 0 for o in off):
                found.append(split)
        if found and all(f == found[0] for f in found):
            counts.extend(found[0])
        elif sum(page) > line[0]:
            unplaced.append(len(counts))
            counts.append(line[0])
        else:
            return None
    # A line left whole has to be said, and `missing_bars` says it -- but only
    # on a page whose file is short of the page's bars.
    if unplaced and sum(shown) <= measures:
        return None
    return Lined(counts, unplaced)


def _line_clefs(detections, lines, marks) -> list[dict]:
    """The clefs that open a line, top to bottom.

    A clef with a barline to its left and music printed before it on its line
    is a change of clef, or the courtesy clef that ends a line, not a new
    system.  Measured on 177 cached pages (2026-11-11): the 26 clefs with both
    were all of that kind, with 23 to 73 marks before each; no clef opening a
    line had more than one mark before it, and 300 had a barline there (the
    line joining a grand staff), so neither test is enough alone.
    """
    out = []
    for clef in (d for d in detections if d.get("cls", "").startswith("clef_")):
        x0, top, _x1, bottom = clef["xyxy"]
        height = bottom - top
        barline = any(d["xyxy"][2] < x0 and not (d["xyxy"][3] < top or d["xyxy"][1] > bottom)
                      for d in lines)
        music = any((d["xyxy"][0] + d["xyxy"][2]) / 2 < x0
                    and not (d["xyxy"][3] < top - height or d["xyxy"][1] > bottom + height)
                    for d in marks)
        if not (barline and music):
            out.append(clef)
    return sorted(out, key=lambda d: d["xyxy"][1])


def _bars_per_staff(clefs, lines, marks, detections) -> list[tuple[int, list[int]]]:
    """Per clef: the bars closed on its staff, and which bar each multi-bar
    rest on it is in (counting from 0)."""
    return [(len(closing), rests) for _start, closing, rests
            in _closing_barlines(clefs, lines, marks, detections)]


def bar_spans_from_detections(detections: list[dict]
                              ) -> list[tuple[dict, list[tuple[float, float]]]] | None:
    """Per line of a one-staff part, top to bottom: the clef that opens it,
    and each bar the clef count (`systems_from_detections`) counts there, as
    its left and right x -- from the clef or the barline before it to the
    barline that closes it."""
    lines = [d for d in detections if d.get("cls", "").startswith("barLine")]
    marks = [d for d in detections if not d.get("cls", "").startswith(STRUCTURE_CLASSES)]
    clefs = _line_clefs(detections, lines, marks)
    if not clefs:
        return None
    return [(clef, list(zip([start, *closing], closing))) for clef, (start, closing, _rests)
            in zip(clefs, _closing_barlines(clefs, lines, marks, detections))]


def _closing_barlines(clefs, lines, marks, detections) -> list[tuple[float, list[float], list[int]]]:
    """Per clef: where its first bar starts, the x of each barline that closes
    a bar on its staff, and which bar each multi-bar rest is in."""

    def level(d, top, bottom):
        return not (d["xyxy"][3] < top or d["xyxy"][1] > bottom)

    # How tall a staff is: as tall as the detector's boxes of its bars.
    tall = sorted(d["xyxy"][3] - d["xyxy"][1] for d in detections
                  if d.get("cls") == "measure" and float(d.get("conf", 1)) >= SURE)
    high = tall[len(tall) // 2] if tall else 0.0
    out = []
    for clef in clefs:
        top, bottom = clef["xyxy"][1] - 10, clef["xyxy"][3] + 10
        # Anything printed within two clef heights belongs to this staff's
        # bars: notes above and below the staff are its music too, and a band
        # as narrow as the barlines' made real bars look empty (58 of 175).
        height = clef["xyxy"][3] - clef["xyxy"][1]
        here = [(d["xyxy"][0] + d["xyxy"][2]) / 2 for d in marks
                if level(d, clef["xyxy"][1] - 2 * height, clef["xyxy"][3] + 2 * height)]
        # A barline with nothing printed since the last one closes no bar when
        # it opens the line (a start-repeat) or stands within 30 px of the last
        # (one barline seen twice).  See the test with the measured page.
        # And a barline that starts where the last one ended is the same
        # barline: `:||:` comes as an end-repeat and a start-repeat 0-3 px
        # apart (10 pairs on 177 pages, never further).
        # Nor does one so near the last that a bar has hardly room between
        # them, where the detector drew no bar and saw no note, rest or sign:
        # the repeat that opens a line after its time signature, under a
        # tempo's note; a percussion clef's strokes called a double barline.
        # The box is what tells them from bars as narrow that hold a repeat
        # sign nobody read (13 of 13 had one, 2027-01-02).
        # And one much shorter than the staff is none: the slash of a
        # bar-repeat sign, a percussion clef's strokes, one of the two
        # uprights of a rest drawn the old way (2.0 to 2.8 staff spaces; 40 of
        # the 66 on 56 scans that no bar ended at).  A line that has only
        # short ones is a staff of one line, and keeps them.
        own = [d for d in lines if level(d, top, bottom)]
        full = [d for d in own if d["xyxy"][3] - d["xyxy"][1] >= STANDS * high]
        own = full or own
        room = ROOM * high
        bars = [(d["xyxy"][0] + d["xyxy"][2]) / 2 for d in detections if level(d, top, bottom)
                and (d.get("cls") == "measure" and float(d.get("conf", 1)) >= BAR_BOX
                     or str(d.get("cls", "")).split("_", 1)[0] in MUSIC_CLASSES)]
        at, end, closing = clef["xyxy"][2], None, []
        for line, right in sorted((d["xyxy"][0], d["xyxy"][2]) for d in own):
            touching = end is not None and line - end <= 5
            end = right
            if touching or line - at < room and not any(at < x < line for x in bars):
                continue
            if any(at < x < line for x in here) or (closing and line - at > 30):
                closing.append(line)
                at = line
        rests = sorted((d["xyxy"][0] + d["xyxy"][2]) / 2 for d in detections
                       if d.get("cls", "") == "multiRest" and level(d, top, bottom))
        out.append((clef["xyxy"][2], closing, [sum(1 for c in closing if c < x) for x in rests]))
    return out


def bars_and_rests_from_detections(detections: list[dict], staves: int = 1
                                   ) -> list[tuple[int, list[int]]] | None:
    """Per system, its bars and which of them each multi-bar rest is in.

    The same count as `systems_from_detections`, for a one-staff part only:
    the page's own barline estimate puts stems among the barlines on a part
    (13 bars for a 5-bar system), and the rests' places with them.
    """
    if staves != 1:
        return None
    lines = [d for d in detections if d.get("cls", "").startswith("barLine")]
    marks = [d for d in detections if not d.get("cls", "").startswith(STRUCTURE_CLASSES)]
    clefs = _line_clefs(detections, lines, marks)
    if not clefs:
        return None
    return _bars_per_staff(clefs, lines, marks, detections)


# What copisteria's detections call the page's furniture rather than its
# music: none of these is anything printed inside a bar.
MUSIC_CLASSES = ("note", "rest", "mRest", "multiRest", "mRpt", "multiRpt")
#: A bar's least width, of the staff's height: 3.2 staff spaces (the narrowest true one on 56 scans 3.3).
ROOM = 0.79
BAR_BOX = 0.3
#: A barline's least height, of the staff's, and how sure a bar's box is to say that.
STANDS, SURE = 0.75, 0.85
STRUCTURE_CLASSES = ("clef_", "keySig", "meterSig", "barLine", "measure", "grpSym")


def _part_staves(part) -> int:
    """How many staves a part has: the most any `<staves>` in it says, else 1."""
    return max([int(s.text) for s in part.iter("staves")
                if (s.text or "").strip().isdigit()] or [1])


WARNED = "warned_bars"          # in a page's reading: the bars `drop_warned_bars` took out


def _is_a_warning(bar: list[tuple[str, list[float]]], before: list[tuple[str, list[float]]]) -> bool:
    """Whether what was read after the last barline of a line is the time
    signature to come and no bar: nothing but whole notes and time signatures,
    one over the other, close behind a barline and closed by none."""
    closing = [box for kind, box in before if kind.startswith("barLine")]
    if not bar or not closing             or any(not kind.startswith(("note_whole", "meterSig")) for kind, _box in bar):
        return False
    barline = max(closing)
    space = (barline[3] - barline[1]) / 4
    left, right = min(box[0] for _k, box in bar), max(box[2] for _k, box in bar)
    return -space <= left - barline[2] <= 1.5 * space and right - left <= 2.35 * space


def _box_of(key: str, name: str | None, sure: float | None, detections: list[dict]
            ) -> list[float] | None:
    """The box of a token: its key is the detection's place in the list, but a
    faint one's is a few places off, and then the only detection of its class
    and confidence is it.  Two lines' bars of a time signature stayed bars of
    whole notes because one faint digit's box was another sign's (2027-01-01)."""
    at = int(key) if str(key).isdigit() else -1
    if 0 <= at < len(detections) and detections[at].get("cls", name) == name:
        return detections[at]["xyxy"]
    same = [d["xyxy"] for d in detections if d.get("cls") == name and sure is not None
            and abs(float(d.get("conf", -1)) - sure) < 0.002]
    return same[0] if len(same) == 1 else None


def drop_warned_bars(tree, reading: dict, detections: list[dict], staves: int) -> int:
    """Take the bars copisteria made of a time signature printed *after* the
    last barline of a line, as a warning, out of its file and its reading.

    The digits come out as whole notes over each other, and the writer gives
    them a bar.  On the owner's second part (2026-12-04) that was two bars of
    503, and they cost more than themselves: the line held a bar more than
    the page, so the counts of its rests were given to the wrong bars and a
    bar with a note in it was made a rest.  Over 25,650 lines of cached
    readings 41 end so, none further than 0.8 of a space from the barline nor
    wider than 1.9 spaces; the nearest real bar is 2.4 wide and holds
    quarter notes.  A hand-set 9/8 is 2.2 wide (2027-01-01).

    Both are changed in place; the number of bars taken out is returned, and
    the reading says which (`WARNED`, the bar's place in the file as it was)."""
    from xml.etree import ElementTree as ET

    tokens = reading.get("tokens") or {}
    bars: list[tuple[dict, list[str]]] = []
    for key, token in tokens.items():
        if (token.get("cls") or {}).get("v") == "measure":
            bars.append((token, [key]))
        elif bars:
            bars[-1][1].append(key)
    lines: list[list[list[str]]] = []
    for token, keys in bars:
        if opens_line(token) or not lines:
            lines.append([])
        lines[-1].append(keys)
    parts = [part.findall("measure") for part in tree.getroot().findall("part")]
    systems = [lines[k:k + staves] for k in range(0, len(lines), staves)]
    if len(lines) % staves or any(len({len(line) for line in system}) != 1 for system in systems)             or any(len(measures) != sum(len(system[0]) for system in systems) for measures in parts):
        return 0

    def seen(keys: list[str]) -> list[tuple[str, list[float]]]:
        out = []
        for k in keys[1:]:
            cls = tokens[k].get("cls") or {}
            box = _box_of(k, cls.get("det") or cls.get("v"),
                          (tokens[k].get("real") or {}).get("det"), detections)
            if box is not None:
                out.append((str(cls.get("v")), box))
        return out

    at, gone = 0, []
    for system in systems:
        at += len(system[0])
        if len(system[0]) > 1 and all(_is_a_warning(seen(line[-1]), seen(line[-2]))
                                      for line in system):
            gone.append(at - 1)
            for line in system:
                for key in line[-1]:
                    del tokens[key]
    for part, measures in zip(tree.getroot().findall("part"), parts):
        for index in reversed(gone):
            following = measures[index + 1] if index + 1 < len(measures) else None
            metre = measures[index].find("attributes/time")
            # what it warns of holds from the next line, where that does not say
            if following is not None and metre is not None                     and following.find("attributes/time") is None:
                stated = following.find("attributes")
                if stated is None:
                    stated = ET.Element("attributes")
                    following.insert(1 if following.find("print") is not None else 0, stated)
                stated.insert(sum(1 for child in stated if child.tag in ("divisions", "key")), metre)
            part.remove(measures[index])
        if gone:
            for number, measure in enumerate(part.findall("measure"), 1):
                measure.set("number", str(number))
    if gone:
        reading[WARNED] = gone
    return len(gone)


def mark_systems(musicxml: Path, image: Path | None = None) -> bool:
    """Write copisteria's systems into its MusicXML, if they can be trusted.

    From its own reading of the page where it wrote one (`systems_from_reading`),
    and only from that; otherwise from the barlines counted per system.  Either
    way only when the systems add up to exactly the measures it wrote;
    otherwise the file is left as it came.

    A score's system holds every staff of every part, so its staves are
    counted over all parts, every part must hold the same measures, and the
    break goes into every part at the same bar.  The barlines are counted
    only for a file of one part.  Measured on 792 cached readings
    (2026-11-11): of the 66 files of several parts refused before, 52 are
    marked, the 48 with a box key all on the lines copisteria's measure boxes
    give (the other 4 are one system, no break); the 14 still refused are
    readings whose own count of staves disagrees with the file's.  No page
    marked before changed.
    """
    import json
    from xml.etree import ElementTree as ET

    # copisteria keeps its detections beside the page image it was given, and
    # its reading beside the MusicXML.
    reading = musicxml.with_name(f"{musicxml.stem}.reading.json")
    found = sorted(image.parent.glob(f"{image.stem}.dets_*.json")) if image else []
    found = found or sorted(musicxml.parent.glob(f"{musicxml.stem}.dets_*.json"))
    if not found and not reading.exists():
        return False
    tree = ET.parse(musicxml)
    parts = tree.getroot().findall("part")
    # A system of a score holds every staff of every part, and its reading a
    # line for each (the count `witness` and `bar_confidences` make too).  A
    # staff left out of one system cannot be told from here, which system lost
    # it -- the reading's own count of staves and systems refuses it.
    staves = sum(_part_staves(part) for part in parts) or 1
    if reading.exists():
        # Its own lines, where it has them, and not a second opinion beside
        # them: a barline count that disagrees with them puts the breaks in
        # the wrong bars of its file (see `systems_from_reading`).
        try:
            read = json.loads(reading.read_text(encoding="utf-8"))
            detections = json.loads(found[0].read_text(encoding="utf-8")) if found else None
            # Where its clef heads lose a line, where its bars stand (and the
            # reading says so, for everything that walks its lines after).
            placed = isinstance(detections, list) and place_lines(
                read, detections, staves, [len(m) for m in (p.findall("measure") for p in parts)])
            if found and drop_warned_bars(tree, read, detections, staves):
                tree.write(musicxml, encoding="UTF-8", xml_declaration=True)
                placed = True
            if placed:
                reading.write_text(json.dumps(read), encoding="utf-8")
            counts = systems_from_reading(read, staves)
            # Where its lines fall short of its own count of systems, the
            # barlines say where the missing ones go -- only together, and
            # only the breaks both put in the same place.
            if counts is None and found and staves == 1 and len(parts) == 1:
                shown = systems_from_detections(
                    json.loads(found[0].read_text(encoding="utf-8")), staves)
                lined = shown and systems_by_alignment(
                    read, shown, len(parts[0].findall("measure")))
                counts = lined.counts if lined else None
        except (ValueError, AttributeError, TypeError, KeyError, IndexError):
            counts = None
    elif len(parts) == 1:
        # The barlines only for one part: with no reading there is no count of
        # staves to say a part's staff was left out of a system.
        counts = systems_from_detections(json.loads(found[0].read_text(encoding="utf-8")), staves)
    else:
        counts = None
    measures = [part.findall("measure") for part in parts]
    # Copisteria writes no breaks, so any in its file were written here by an
    # earlier count (a cached page is marked again on every run); one the
    # count no longer gives would stay beside the new ones.
    stale = False
    for part_measures in measures:
        for measure in part_measures:
            for printing in measure.findall("print"):
                if printing.attrib.pop("new-system", None) is not None:
                    stale = True
                    if not len(printing) and not printing.attrib:
                        measure.remove(printing)
    if not counts or not parts or any(c < 1 for c in counts) \
            or any(len(m) != sum(counts) for m in measures):
        if stale:
            tree.write(musicxml, encoding="UTF-8", xml_declaration=True)
        return False
    starts, at = set(), 0
    for count in counts[:-1]:
        at += count
        starts.add(at)
    for part_measures in measures:
        for index, measure in enumerate(part_measures):
            if index not in starts:
                continue
            printing = measure.find("print")
            if printing is None:
                printing = ET.Element("print")
                measure.insert(0, printing)
            printing.set("new-system", "yes")
    tree.write(musicxml, encoding="UTF-8", xml_declaration=True)
    return True


def _unpack(out_dir: Path, stem: str) -> Path:
    """Audiveris writes <stem>.mxl (a zip) into a folder named after the input.

    Or, when it thinks it has seen an indented system, one `<stem>.mvtN.mxl`
    per movement and no combined file — see `movements.py`, which is where the
    joining and the measurement that prompted it are written down.
    """
    sources = movements.movement_files(out_dir, stem)
    if not sources:
        raise RuntimeError(f"audiveris wrote nothing for {stem} in {out_dir}")
    target = out_dir / f"{stem}.musicxml"
    if len(sources) == 1:
        # One movement is the ordinary case and gets the ordinary answer: the
        # bytes the engine wrote, unchanged.  Nothing is rescaled or renumbered
        # on a page that never needed joining.
        if sources[0] == target:
            return target
        target.write_bytes(movements.score_bytes(sources[0]))
        return target
    # What the join had to do is on `Joined.notes`, and `retype` asks for it
    # again with `movements.describe` rather than having it handed back
    # through here: an engine's answer to a page is a path and nothing else,
    # and this runs on whichever of the reading threads got the page.
    movements.join(sources).tree.write(target, encoding="UTF-8", xml_declaration=True)
    return target


register("audiveris", AudiverisRecognizer())
register("oemer", OemerRecognizer())
register("copisteria", CopisteriaRecognizer())
