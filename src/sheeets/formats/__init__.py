"""Notation files in and out: a registry, like the detectors and exporters.

MusicXML is the format of record.  Everything else is an **importer** that
produces it or an **exporter** that reads it; nothing here converts between
two other formats, and nothing in the server asks which format it has in its
hand — it asks the registry.

    register_importer(MyFormat())      # .name, .label, .extensions, .note
    register_exporter(MyFormat())      # .name, .label, .extension, .media_type, .note

An importer's `read(data)` returns MusicXML (score-partwise, uncompressed) as
bytes or raises `Unreadable` with a sentence to show.  An exporter's
`write(musicxml)` returns the file's bytes; one that is a picture of the
pages (PDF, SVG, PNG) also takes `pages`, the view's own drawn pages, and
draws them as the view does where it is not given them.  Each says in `lossy` whether it
is known to drop anything and in `note` what, in words for the person
choosing it; `available()` is false where the program it drives is not
installed, and the format is then listed and greyed, not hidden.

What was measured about each format, on a drum-kit part, is in
`docs/formats.md`.  The scan path (PDF and images through the engines) is not
an importer: it is a reading, with doubts.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


class Unreadable(ValueError):
    """The file cannot be read as this format; the message is a sentence to show."""


@runtime_checkable
class Importer(Protocol):
    name: str
    label: str
    extensions: tuple[str, ...]
    lossy: bool
    note: str

    def available(self) -> bool: ...

    def sniff(self, data: bytes) -> bool: ...

    def read(self, data: bytes) -> bytes: ...


@runtime_checkable
class Exporter(Protocol):
    name: str
    label: str
    extension: str
    media_type: str
    lossy: bool
    note: str

    def available(self) -> bool: ...

    def write(self, musicxml: bytes) -> bytes: ...


_IMPORTERS: dict[str, Importer] = {}
_EXPORTERS: dict[str, Exporter] = {}


def register_importer(importer: Importer) -> None:
    _IMPORTERS[importer.name] = importer


def register_exporter(exporter: Exporter) -> None:
    _EXPORTERS[exporter.name] = exporter


def importers() -> list[Importer]:
    return list(_IMPORTERS.values())


def exporters() -> list[Exporter]:
    return list(_EXPORTERS.values())


def exporter(name: str) -> Exporter | None:
    return _EXPORTERS.get(name)


def importer_for(filename: str, data: bytes) -> Importer | None:
    """The importer for a file: by what its first bytes are where a format
    can be told that way, by its name only among those that cannot."""
    lowered = filename.lower()
    named = [i for i in _IMPORTERS.values() if lowered.endswith(i.extensions)]
    for candidate in named + [i for i in _IMPORTERS.values() if i not in named]:
        try:
            if candidate.sniff(data):
                return candidate
        except Exception:
            continue
    return None


def listing() -> dict:
    """Every format, for a client to show."""
    return {
        "import": [{"name": i.name, "label": i.label, "extensions": list(i.extensions),
                    "lossy": i.lossy, "note": i.note, "available": i.available()}
                   for i in importers()],
        "export": [{"name": e.name, "label": e.label, "extension": e.extension,
                    "media_type": e.media_type, "lossy": e.lossy, "note": e.note,
                    "available": e.available()} for e in exporters()],
    }


from . import builtin, converters  # noqa: E402,F401  (they register)

__all__ = ["Importer", "Exporter", "Unreadable", "register_importer", "register_exporter",
           "importers", "exporters", "exporter", "importer_for", "listing"]
