"""Importers that need a program Sheeets does not ship: music21 for ABC,
Humdrum, MEI and MIDI, and MuseScore's command line for its own files.

Each is registered whether or not its program is here, and says so through
`available()`, so the list a person sees is the same on every server and a
missing converter is named instead of the format silently not existing.

Every one of these is **lossy**, and what each loses was measured on an
engraved drum-kit part on 2026-11-30 (`docs/formats.md`).  The short of it:
only MusicXML carries a percussion part whole.  MEI through music21 keeps
every onset and turns all 775 unpitched notes into pitches; MIDI keeps
neither rests nor bars.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import Unreadable, register_importer
from .builtin import checked


class _Music21:
    lossy = True
    kind = ""          # music21's name for the format
    suffix = ""

    def available(self) -> bool:
        return importlib.util.find_spec("music21") is not None

    def read(self, data: bytes) -> bytes:
        from music21 import converter

        # music21 can leave a file it failed on open, and Windows will not
        # delete an open file: the refusal must not become a crash.
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            source = Path(folder) / f"score{self.suffix}"
            source.write_bytes(data)
            try:
                stream = converter.parse(str(source), format=self.kind)
                written = stream.write("musicxml", fp=str(Path(folder) / "out.musicxml"))
                return checked(Path(written).read_bytes())
            except Unreadable:
                raise
            except Exception as exc:        # music21 raises its own family of errors
                raise Unreadable(f"This {self.label} file could not be converted: "
                                 f"{str(exc).splitlines()[0][:200] if str(exc) else 'no reason given'}"
                                 ) from None


class ABC(_Music21):
    name, label, extensions, kind, suffix = "abc", "ABC", (".abc",), "abc", ".abc"
    note = ("Converted by music21. Tunes come across with key, metre and tuplets; ABC has "
            "no way to write a percussion staff or a notehead shape.")

    def sniff(self, data: bytes) -> bool:
        head = data[:2048].decode("utf-8", errors="ignore")
        return "X:" in head and "K:" in data[:65536].decode("utf-8", errors="ignore")


class Humdrum(_Music21):
    name, label, extensions, kind, suffix = "humdrum", "Humdrum **kern", (".krn", ".kern"), \
        "humdrum", ".krn"
    note = "Converted by music21. Pitches, rhythm, key and metre; nothing of percussion notation."

    def sniff(self, data: bytes) -> bool:
        return b"**kern" in data[:65536]


class MEIIn(_Music21):
    name, label, extensions, kind, suffix = "mei", "MEI", (".mei",), "mei", ".mei"
    note = ("Converted by music21. Measured on a drum-kit part: every note kept at its time, "
            "but all of them came back as pitches with no notehead shapes, and the time "
            "signature was lost. Use MusicXML for percussion.")

    def sniff(self, data: bytes) -> bool:
        return b"<mei" in data[:4096] and b"music-encoding.org" in data[:4096]


class MIDIIn(_Music21):
    name, label, extensions, kind, suffix = "midi", "MIDI", (".mid", ".midi"), "midi", ".mid"
    note = ("Converted by music21, which has to guess the notation: MIDI holds when notes "
            "sound, not how they are written. Measured on a drum-kit part of 61 bars: 70 "
            "bars came back, no rests as written, no percussion staff. A starting point "
            "to correct, never an answer key.")

    def sniff(self, data: bytes) -> bool:
        return data.startswith(b"MThd")


def _musescore() -> str | None:
    named = os.environ.get("SHEEETS_MUSESCORE")
    if named:
        return named if Path(named).exists() or shutil.which(named) else None
    return next((found for found in map(shutil.which, (
        "mscore", "MuseScore4", "MuseScore4.exe", "mscore4portable", "MuseScore3", "musescore"))
        if found), None)


class MuseScore:
    name, label, extensions = "musescore", "MuseScore", (".mscz", ".mscx")
    lossy = True
    note = ("Converted by MuseScore's own command line (set SHEEETS_MUSESCORE to it). Not "
            "tried on this project yet: no MuseScore was installed where it was written. "
            "Until it is, export MusicXML from MuseScore and import that.")

    def available(self) -> bool:
        return _musescore() is not None

    def sniff(self, data: bytes) -> bool:
        if data.startswith(b"PK"):
            import io
            import zipfile

            try:
                with zipfile.ZipFile(io.BytesIO(data)) as archive:
                    return any(n.lower().endswith(".mscx") for n in archive.namelist())
            except zipfile.BadZipFile:
                return False
        return b"<museScore" in data[:4096]

    def read(self, data: bytes) -> bytes:
        program = _musescore()
        if program is None:
            raise Unreadable("MuseScore is not installed on this server.")
        # music21 can leave a file it failed on open, and Windows will not
        # delete an open file: the refusal must not become a crash.
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            source = Path(folder) / ("score.mscz" if data.startswith(b"PK") else "score.mscx")
            source.write_bytes(data)
            target = Path(folder) / "score.musicxml"
            try:
                subprocess.run([program, "-o", str(target), str(source)], capture_output=True,
                               timeout=300, check=False)
            except (OSError, subprocess.TimeoutExpired):
                raise Unreadable("MuseScore could not be run to convert this file.") from None
            if not target.exists():
                raise Unreadable("MuseScore could not convert this file.")
            return checked(target.read_bytes())


for _format in (MuseScore(), MEIIn(), MIDIIn(), ABC(), Humdrum()):
    register_importer(_format)
