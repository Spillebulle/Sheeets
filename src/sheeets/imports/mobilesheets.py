"""MobileSheets (Free, Trial and Pro): a library backup (`.msb`) as data.

MobileSheets' own format has never been published.  What is here was put
together from the developer's description relayed in Johan Vromans'
MSPro-Tools, from three other readers of real backups, and checked byte by
byte against the owner's own backup (MobileSheetsFree 3.9.17, database
version 61): `docs/import-formats.md` has the layout, the sources and what
was measured.  In short, big-endian throughout:

    u32 magic 0x499602D4..D7 (backup version 3..6)
    v4+: u32 n, then n x (u16 name length, name, u64 length, settings XML)
    v5+: u64 length, user filters XML
    v6+: u64 length, favourites XML; u64 length, stamp lists JSON;
         u32 n, then n x (u16 name length, name, u64 length, custom stamp)
    u64 length, the SQLite database
    then per song: u64 0x11DEDA2C5161659C, u64 song id, and for each of its
    files (Files rows, then AudioFiles rows, by id) u64 length and the bytes
    (length 0: a placeholder, or a file already written for another song)
    u64 0xFFFFFFFFFFFFFFFF

The media records carry no names: which file is which comes from the
database.  A record is told from the next song's header by its value (no
file is 1.3 exabytes long), so the stream is read without the database.

Nothing here knows the server.  Imports nothing later than the standard
library.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import struct
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO

MAGICS = {0x499602D4: 3, 0x499602D5: 4, 0x499602D6: 5, 0x499602D7: 6}
SONG = 0x11DEDA2C5161659C
END = 0xFFFFFFFFFFFFFFFF
# A point's x above this is the pair that ends one stroke of a drawing
# (float32's largest value, widened to a double).
SEPARATOR = 1e30

# Files.Type
FILE_KINDS = {0: "image", 1: "pdf", 2: "text", 3: "chordpro", 5: "placeholder"}
# AnnotationsBase.Type.  6 is the shapes tool's: DrawMode says which shape.
ANNOTATION_KINDS = {0: "text", 1: "pen", 2: "highlighter", 3: "stamp", 6: "shape"}


class NotABackup(ValueError):
    """Not a MobileSheets backup, or one cut short: says why in a sentence."""


@dataclass
class Part:
    """A stretch of the backup file."""
    offset: int
    length: int


@dataclass
class Container:
    version: int
    database: Part
    media: dict[int, list[Part]] = field(default_factory=dict)
    stamps: dict[str, Part] = field(default_factory=dict)
    settings: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class _Reader:
    def __init__(self, f: BinaryIO, size: int) -> None:
        self.f, self.size = f, size

    @property
    def at(self) -> int:
        return self.f.tell()

    def take(self, n: int) -> bytes:
        data = self.f.read(n)
        if len(data) != n:
            raise NotABackup("The backup ends part way through: it may not have been copied whole.")
        return data

    def u16(self) -> int:
        return struct.unpack(">H", self.take(2))[0]

    def u32(self) -> int:
        return struct.unpack(">I", self.take(4))[0]

    def u64(self) -> int:
        return struct.unpack(">Q", self.take(8))[0]

    def part(self, length: int) -> Part:
        if length > self.size - self.at:
            raise NotABackup("The backup ends part way through: it may not have been copied whole.")
        found = Part(self.at, length)
        self.f.seek(length, os.SEEK_CUR)
        return found

    def name(self) -> str:
        return self.take(self.u16()).decode("utf-8", "replace")


def read_container(f: BinaryIO, size: int | None = None) -> Container:
    """Where everything is in a backup, without reading the files themselves."""
    if size is None:
        f.seek(0, os.SEEK_END)
        size = f.tell()
    f.seek(0)
    r = _Reader(f, size)
    magic = r.u32() if size >= 4 else None
    version = MAGICS.get(magic)
    if version is None:
        raise NotABackup("This is not a MobileSheets backup (.msb): it does not begin as one does.")
    settings: list[str] = []
    stamps: dict[str, Part] = {}
    if version >= 4:
        count = r.u32()
        if count > 10_000:
            raise NotABackup("This backup's list of settings makes no sense; it may be damaged.")
        for _ in range(count):
            settings.append(r.name())
            r.part(r.u64())
    if version >= 5:
        r.part(r.u64())                       # the library's saved filters
    if version >= 6:
        r.part(r.u64())                       # favourite annotation tools
        r.part(r.u64())                       # stamp lists
        count = r.u32()
        if count > 100_000:
            raise NotABackup("This backup's list of stamps makes no sense; it may be damaged.")
        for _ in range(count):
            name = r.name()
            stamps[name] = r.part(r.u64())
    database = r.part(r.u64())
    head = Part(database.offset, min(16, database.length))
    f.seek(head.offset)
    if f.read(16) != b"SQLite format 3\x00":
        raise NotABackup("This backup holds no library database where one belongs.")
    f.seek(database.offset + database.length)
    found = Container(version, database, stamps=stamps, settings=settings)
    song = None
    while True:
        if size - r.at < 8:
            found.warnings.append("The backup has no end marker: its last song's files may be missing.")
            break
        value = r.u64()
        if value == END:
            break
        if value == SONG:
            song = r.u64()
            found.media.setdefault(song, [])
            continue
        if song is None:
            raise NotABackup("This backup's files do not start with a song; it may be damaged.")
        found.media[song].append(r.part(value))
    return found


def read_part(f: BinaryIO, part: Part) -> bytes:
    f.seek(part.offset)
    data = f.read(part.length)
    if len(data) != part.length:
        raise NotABackup("The backup ends part way through a file.")
    return data


# ----------------------------------------------------------------- the library


@dataclass
class SongFile:
    id: int
    path: str
    kind: str                         # FILE_KINDS, or "other"
    page_order: str                   # "1-3,5"; "" for every page in order
    page_count: int                   # what MobileSheets counted; 0 unknown
    part: Part | None = None          # its bytes in the backup; None: not there
    audio: bool = False


@dataclass
class Annotation:
    id: int
    page: int                         # 0-based, a page of the song (after its page order)
    type: int
    kind: str                         # ANNOTATION_KINDS, or "unknown"
    page_size: tuple[float, float]    # the page's size in MobileSheets' own units (PDF points)
    version: int = 0                  # 0: drawn before MobileSheets 3, in screen units
    zoom: tuple[float, float] = (1.0, 1.0)
    layer: int = 0
    opacity: int = 100
    colour: int = 0xFF000000          # ARGB
    fill: int = 0
    width: float = 0.0                # line width, page units
    draw_mode: int | None = None
    pen_mode: int | None = None
    strokes: list[list[tuple[float, float]]] = field(default_factory=list)
    values: list[float] = field(default_factory=list)   # the points as stored, for shapes and stamps
    text: str = ""
    font_size: float = 0.0
    align: int = 0
    symbol: str = ""
    stamp_type: int | None = None
    stamp_size: float = 0.0
    stamp_file: str = ""
    stamp_font: int | None = None


@dataclass
class Song:
    id: int
    title: str
    sort_title: str = ""
    artists: list[str] = field(default_factory=list)
    composers: list[str] = field(default_factory=list)
    albums: list[str] = field(default_factory=list)
    genres: list[str] = field(default_factory=list)
    keys: list[str] = field(default_factory=list)
    collections: list[str] = field(default_factory=list)
    keywords: str = ""
    files: list[SongFile] = field(default_factory=list)
    annotations: list[Annotation] = field(default_factory=list)
    bookmarks: list[tuple[str, int]] = field(default_factory=list)   # name, 0-based page
    cropped: int = 0                  # pages shown cropped in MobileSheets
    audio: int = 0                    # recordings kept with it


@dataclass
class Setlist:
    id: int
    name: str
    songs: list[int]                  # song ids, in the list's order
    notes: dict[int, str] = field(default_factory=dict)   # song id -> its note in this list


@dataclass
class Library:
    version: int                      # the backup's
    database_version: int
    songs: list[Song]
    setlists: list[Setlist]
    warnings: list[str] = field(default_factory=list)


def unsigned(colour) -> int:
    """An Android colour as stored (a signed 32-bit int) as 0xAARRGGBB."""
    return int(colour or 0) & 0xFFFFFFFF


def expand_pages(order: str, count: int) -> list[int]:
    """A page order ("1-3,5", "2-1") as the file's pages, 1-based, in the
    order shown; "" is every page.  Pages past `count` (when it is known)
    are left out."""
    order = (order or "").strip()
    if not order:
        return list(range(1, count + 1))
    out: list[int] = []
    for piece in order.split(","):
        piece = piece.strip()
        if not piece:
            continue
        try:
            if "-" in piece:
                a, _, b = piece.partition("-")
                lo, hi = int(a), int(b)
                out.extend(range(lo, hi + 1) if lo <= hi else range(lo, hi - 1, -1))
            else:
                out.append(int(piece))
        except ValueError:
            continue
    return [p for p in out if p >= 1 and (count <= 0 or p <= count)]


def decode_strokes(values: list[float]) -> tuple[float | None, list[list[tuple[float, float]]]]:
    """A drawing's points (AnnotationPoints, database version 42 on) as its
    width and its strokes.

    [flag, count, width, x, y, x, y, ..., MAX, MAX, x, y, ...]: with flag 0
    every stroke shares the width and `count` is the number of values after
    the first three; with flag 1 each stroke after a MAX pair starts with
    its own two values (a count and a width)."""
    n = len(values)
    if n < 3 or values[0] not in (0.0, 1.0):
        return None, _strokes(values)
    flag, width = values[0], values[2]
    strokes: list[list[tuple[float, float]]] = [[]]
    i = 3
    while i + 1 < n:
        x, y = values[i], values[i + 1]
        if x > SEPARATOR or y > SEPARATOR:
            i += 2
            if strokes[-1]:
                strokes.append([])
            if flag == 1.0 and i + 1 < n and values[i] <= SEPARATOR:
                i += 2                    # this stroke's own count and width
            continue
        strokes[-1].append((x, y))
        i += 2
    return width, [s for s in strokes if s]


def _strokes(values: list[float]) -> list[list[tuple[float, float]]]:
    """Points as plain pairs, strokes split where a pair is past SEPARATOR."""
    strokes: list[list[tuple[float, float]]] = [[]]
    for i in range(0, len(values) - 1, 2):
        x, y = values[i], values[i + 1]
        if x > SEPARATOR or y > SEPARATOR or x > 100_000:
            if strokes[-1]:
                strokes.append([])
            continue
        strokes[-1].append((x, y))
    return [s for s in strokes if s]


class _Db:
    def __init__(self, path: Path) -> None:
        self.c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        self.c.row_factory = sqlite3.Row
        self.tables = {r[0] for r in self.c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self._cols: dict[str, set[str]] = {}

    def cols(self, table: str) -> set[str]:
        if table not in self._cols:
            self._cols[table] = ({r[1] for r in self.c.execute(f'PRAGMA table_info("{table}")')}
                                 if table in self.tables else set())
        return self._cols[table]

    def rows(self, sql: str, *args):
        return self.c.execute(sql, args).fetchall()

    def names(self, lookup: str, column: str, join: str, key: str) -> dict[int, list[str]]:
        """Song id -> the names a lookup table gives it (artists, composers...)."""
        if not {lookup, join} <= self.tables or column not in self.cols(lookup) \
                or key not in self.cols(join):
            return {}
        out: dict[int, list[str]] = {}
        for row in self.rows(f'SELECT j.SongId, l."{column}" FROM "{join}" j JOIN "{lookup}" l '
                             f'ON l.Id = j."{key}" ORDER BY j.Id'):
            name = str(row[1] or "").strip()
            if name and name not in out.setdefault(row[0], []):
                out[row[0]].append(name)
        return out


def _get(row, key, default=None):
    return row[key] if key in row.keys() and row[key] is not None else default


def read_library(path: str | os.PathLike, workdir: str | os.PathLike | None = None) -> tuple[Library, Container]:
    """Read a backup: its songs (with where each file's bytes are), set
    lists and annotations.  The database is copied out to `workdir` (a
    temporary folder by default) and removed again."""
    path = Path(path)
    with open(path, "rb") as f:
        container = read_container(f)
        folder = Path(tempfile.mkdtemp(prefix="msb-", dir=workdir))
        try:
            database = folder / "mobilesheets.db"
            with open(database, "wb") as out:
                f.seek(container.database.offset)
                left = container.database.length
                while left:
                    chunk = f.read(min(left, 1 << 20))
                    if not chunk:
                        raise NotABackup("The backup ends part way through its database.")
                    out.write(chunk)
                    left -= len(chunk)
            db = _Db(database)
            try:
                library = _library(db, container)
            finally:
                db.c.close()
        finally:
            shutil.rmtree(folder, ignore_errors=True)
    library.warnings = container.warnings + library.warnings
    return library, container


def _library(db: _Db, container: Container) -> Library:
    if "Songs" not in db.tables:
        raise NotABackup("This backup's database has no songs table.")
    version = db.rows("PRAGMA user_version")[0][0]
    warnings: list[str] = []
    songs: dict[int, Song] = {}
    order = "SortTitle, Title" if "SortTitle" in db.cols("Songs") else "Title"
    for row in db.rows(f"SELECT * FROM Songs ORDER BY {order}, Id"):
        songs[row["Id"]] = Song(id=row["Id"], title=str(_get(row, "Title", "") or "").strip(),
                                sort_title=str(_get(row, "SortTitle", "") or ""),
                                keywords=str(_get(row, "Keywords", "") or ""))
    for attr, args in (("artists", ("Artists", "Name", "ArtistsSongs", "ArtistId")),
                       ("composers", ("Composer", "Name", "ComposerSongs", "ComposerId")),
                       ("albums", ("Books", "Title", "BookSongs", "BookId")),
                       ("genres", ("Genres", "Type", "GenresSongs", "GenreId")),
                       ("keys", ("Key", "Name", "KeySongs", "KeyId")),
                       ("collections", ("Collections", "Name", "CollectionSong", "CollectionId"))):
        for song_id, names in db.names(*args).items():
            if song_id in songs:
                setattr(songs[song_id], attr, names)
    # Files, in the order their bytes follow in the backup: Files by id, then
    # AudioFiles by id.  The n-th record of a song is its n-th file.
    listed: dict[int, list[SongFile]] = {}
    if "Files" in db.tables:
        for row in db.rows("SELECT * FROM Files ORDER BY SongId, Id"):
            listed.setdefault(row["SongId"], []).append(SongFile(
                id=row["Id"], path=str(_get(row, "Path", "") or ""),
                kind=FILE_KINDS.get(_get(row, "Type", -1), "other"),
                page_order=str(_get(row, "PageOrder", "") or ""),
                page_count=int(_get(row, "SourceFilePageCount", 0) or 0)))
    if "AudioFiles" in db.tables:
        for row in db.rows("SELECT * FROM AudioFiles ORDER BY SongId, Id"):
            listed.setdefault(row["SongId"], []).append(SongFile(
                id=row["Id"], path=str(_get(row, "File", "") or ""), kind="audio",
                page_order="", page_count=0, audio=True))
    for song_id, files in listed.items():
        parts = container.media.get(song_id, [])
        if parts and len(parts) != len(files):
            warnings.append(f"song {song_id}: the backup holds {len(parts)} files where its "
                            f"database lists {len(files)}")
        for k, one in enumerate(files):
            if k < len(parts) and parts[k].length > 0:
                one.part = parts[k]
        if song_id in songs:
            songs[song_id].files = files
    # A file kept once for two songs is written for the first and has length
    # 0 for the second: it is found again by its path.
    by_path = {f.path: f.part for s in songs.values() for f in s.files if f.part and f.path}
    for song in songs.values():
        for one in song.files:
            if one.part is None and one.path in by_path:
                one.part = by_path[one.path]
    _annotations(db, songs)
    if "Bookmarks" in db.tables:
        for row in db.rows("SELECT * FROM Bookmarks ORDER BY SongId, PageNum, Id"):
            if row["SongId"] in songs:
                songs[row["SongId"]].bookmarks.append((str(_get(row, "Name", "") or ""),
                                                       int(_get(row, "PageNum", 0) or 0)))
    if "Crop" in db.tables and {"Left", "Top"} <= db.cols("Crop"):
        for row in db.rows("SELECT SongId, COUNT(*) FROM Crop WHERE Left > 2 OR Top > 2 GROUP BY SongId"):
            if row[0] in songs:
                songs[row[0]].cropped = row[1]
    for song in songs.values():
        song.audio = sum(1 for f in song.files if f.audio)
    setlists: list[Setlist] = []
    if {"Setlists", "SetlistSong"} <= db.tables:
        # No column holds the order: it is the order the entries were made
        # in, SetlistSong.Id, as every other reader found and the owner's
        # backup bears out.
        members: dict[int, list[int]] = {}
        for row in db.rows("SELECT SetlistId, SongId FROM SetlistSong ORDER BY SetlistId, Id"):
            members.setdefault(row[0], []).append(row[1])
        notes: dict[int, dict[int, str]] = {}
        if "SetlistSongNotes" in db.tables and {"SetlistId", "SongId", "Notes"} <= db.cols("SetlistSongNotes"):
            for row in db.rows("SELECT SetlistId, SongId, Notes FROM SetlistSongNotes ORDER BY Id"):
                if str(row[2] or "").strip():
                    notes.setdefault(row[0], {})[row[1]] = str(row[2]).strip()
        for row in db.rows("SELECT * FROM Setlists ORDER BY Id"):
            setlists.append(Setlist(id=row["Id"], name=str(_get(row, "Name", "") or "").strip(),
                                    songs=members.get(row["Id"], []), notes=notes.get(row["Id"], {})))
    return Library(version=container.version, database_version=version,
                   songs=list(songs.values()), setlists=setlists, warnings=warnings)


def _annotations(db: _Db, songs: dict[int, Song]) -> None:
    if "AnnotationsBase" not in db.tables:
        return
    found: dict[int, Annotation] = {}
    for row in db.rows("SELECT * FROM AnnotationsBase ORDER BY SongId, Page, Id"):
        if row["SongId"] not in songs:
            continue
        kind = ANNOTATION_KINDS.get(row["Type"], "unknown")
        alpha = _get(row, "Opacity", None)
        if alpha is None and "Alpha" in row.keys():
            alpha = round((row["Alpha"] or 255) * 100 / 255)
        one = Annotation(
            id=row["Id"], page=int(_get(row, "Page", 0) or 0), type=int(row["Type"]), kind=kind,
            page_size=(float(_get(row, "SourcePageWidth", 0) or 0),
                       float(_get(row, "SourcePageHeight", 0) or 0)),
            version=int(_get(row, "Version", 0) or 0),
            zoom=(float(_get(row, "Zoom", 1) or 1), float(_get(row, "ZoomY", 0) or _get(row, "Zoom", 1) or 1)),
            layer=int(_get(row, "Layer", 0) or 0), opacity=int(alpha if alpha is not None else 100))
        found[one.id] = one
        songs[row["SongId"]].annotations.append(one)
    if "DrawAnnotations" in db.tables:
        for row in db.rows("SELECT * FROM DrawAnnotations"):
            one = found.get(row["BaseId"])
            if one is None:
                continue
            one.colour, one.fill = unsigned(_get(row, "LineColor", 0)), unsigned(_get(row, "FillColor", 0))
            one.width = float(_get(row, "LineWidth", 0) or 0)
            one.draw_mode, one.pen_mode = _get(row, "DrawMode"), _get(row, "PenMode")
    if "TextboxAnnotations" in db.tables:
        for row in db.rows("SELECT * FROM TextboxAnnotations"):
            one = found.get(row["BaseId"])
            if one is None:
                continue
            one.text = str(_get(row, "Text", "") or "")
            one.colour = unsigned(_get(row, "TextColor", 0xFF000000))
            one.fill = unsigned(_get(row, "FillColor", 0))
            one.font_size = float(_get(row, "FontSize", 0) or 0)
            one.align = int(_get(row, "TextAlign", 0) or 0)
    if "StampAnnotations" in db.tables:
        for row in db.rows("SELECT * FROM StampAnnotations"):
            one = found.get(row["BaseId"])
            if one is None:
                continue
            one.symbol = str(_get(row, "Symbol", "") or "")
            one.colour = unsigned(_get(row, "Color", 0xFF000000))
            one.stamp_type = _get(row, "Type")
            one.stamp_size = float(_get(row, "Size", 0) or _get(row, "StampSize", 0) or 0)
            one.stamp_file = str(_get(row, "FilePath", "") or "")
            one.stamp_font = _get(row, "Font")
    if "AnnotationPoints" in db.tables:
        for row in db.rows("SELECT AnnotationId, Points FROM AnnotationPoints ORDER BY Id"):
            one = found.get(row[0])
            blob = row[1] or b""
            if one is None or not isinstance(blob, (bytes, bytearray)):
                continue
            values = list(struct.unpack(f"<{len(blob) // 8}d", blob[: len(blob) // 8 * 8]))
            one.values.extend(values)
    elif "AnnotationPath" in db.tables:          # before database version 42
        for row in db.rows("SELECT AnnotationId, PointX, PointY FROM AnnotationPath ORDER BY Id"):
            one = found.get(row[0])
            if one is not None:
                one.values.extend((float(row[1]), float(row[2])))
    for one in found.values():
        if one.kind in ("pen", "highlighter"):
            width, strokes = decode_strokes(one.values)
            one.strokes = strokes
            if width and not one.width:
                one.width = width
        else:
            one.strokes = _strokes(one.values[:4] if one.kind == "shape" else one.values)
