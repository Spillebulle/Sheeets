"""A MobileSheets backup (.msb) made in code, laid out as the real ones are
(`docs/import-formats.md`): made-up songs, no real music.

`backup(path, songs, setlists)`: each song is a dict with `title`, `files`
(a list of `(kind, bytes, page_order)`; kind 1 PDF, 0 picture, 2 text, or
"audio"), and optionally `composers`, `artists`, `annotations` (dicts, see
`_annotation`), `bookmarks`, `crops`.  A set list is `(name, [song index...],
{song index: note})`.
"""

from __future__ import annotations

import io
import sqlite3
import struct
import tempfile
from pathlib import Path

import fitz
from PIL import Image

FLT_MAX = 3.4028234663852886e38
SCHEMA = """
CREATE TABLE Songs (Id INTEGER PRIMARY KEY, Title VARCHAR(255), Difficulty INTEGER DEFAULT 0,
  Custom VARCHAR DEFAULT '', Custom2 VARCHAR DEFAULT '', LastPage INTEGER DEFAULT 0,
  OrientationLock INTEGER DEFAULT 0, Duration INTEGER DEFAULT 0, Stars INTEGER DEFAULT 0,
  VerticalZoom FLOAT DEFAULT 1, SortTitle VARCHAR, Sharpen INTEGER DEFAULT 0,
  SharpenLevel INTEGER DEFAULT 4, CreationDate INTEGER, LastModified INTEGER,
  Keywords VARCHAR DEFAULT '', AutoStartAudio INTEGER DEFAULT 0, SongId INTEGER DEFAULT 0);
CREATE TABLE Files (Id INTEGER PRIMARY KEY, SongId INTEGER, Path VARCHAR, PageOrder VARCHAR,
  FileSize INTEGER, LastModified INTEGER, Source INTEGER, Type INTEGER, Password VARCHAR DEFAULT '',
  SourceFilePageCount INTEGER DEFAULT 0, FileHash INTEGER DEFAULT 0, Width INTEGER DEFAULT -1,
  Height INTEGER DEFAULT -1);
CREATE TABLE AudioFiles (Id INTEGER PRIMARY KEY, SongId INTEGER, Title VARCHAR, File VARCHAR,
  FileSource INTEGER, StartPos INTEGER, EndPos INTEGER, FileSize INTEGER, LastModified INTEGER);
CREATE TABLE Artists (Id INTEGER PRIMARY KEY, Name VARCHAR, SortBy INTEGER, Ascending INTEGER,
  DateCreated INTEGER, LastModified INTEGER);
CREATE TABLE ArtistsSongs (Id INTEGER PRIMARY KEY, ArtistId INTEGER, SongId INTEGER);
CREATE TABLE Composer (Id INTEGER PRIMARY KEY, Name VARCHAR, SortBy INTEGER, Ascending INTEGER,
  DateCreated INTEGER, LastModified INTEGER);
CREATE TABLE ComposerSongs (Id INTEGER PRIMARY KEY, ComposerId INTEGER, SongId INTEGER);
CREATE TABLE Setlists (Id INTEGER PRIMARY KEY, Name VARCHAR, LastPage INTEGER, LastIndex INTEGER,
  SortBy INTEGER, Ascending INTEGER DEFAULT 1, DateCreated INTEGER, LastModified INTEGER);
CREATE TABLE SetlistSong (Id INTEGER PRIMARY KEY, SetlistId INTEGER, SongId INTEGER);
CREATE TABLE SetlistSongNotes (Id INTEGER PRIMARY KEY, SetlistId INTEGER, SongId INTEGER,
  ShowNotesOnLoad INTEGER, DisplayTime INTEGER, Notes VARCHAR, TextSize INTEGER, Alignment INTEGER);
CREATE TABLE Bookmarks (Id INTEGER PRIMARY KEY, SongId INTEGER, Name VARCHAR, PageNum INTEGER,
  ShowInLibrary INTEGER, DateCreated INTEGER, LastModified INTEGER);
CREATE TABLE Crop (Id INTEGER PRIMARY KEY, SongId INTEGER, Page INTEGER, Left INTEGER, Top INTEGER,
  Right INTEGER, Bottom INTEGER, Rotation INTEGER);
CREATE TABLE AnnotationsBase (Id INTEGER PRIMARY KEY, SongId INTEGER, Page INTEGER, Type INTEGER,
  Opacity INTEGER, Zoom FLOAT, ZoomY FLOAT, Version INTEGER, SourcePageWidth FLOAT,
  SourcePageHeight FLOAT, Layer INTEGER);
CREATE TABLE DrawAnnotations (Id INTEGER PRIMARY KEY, BaseId INTEGER, LineColor INTEGER,
  FillColor INTEGER, LineWidth FLOAT, DrawMode INTEGER, PenMode INTEGER, SmoothMode INTEGER);
CREATE TABLE TextboxAnnotations (Id INTEGER PRIMARY KEY, BaseId INTEGER, TextColor INTEGER,
  Text VARCHAR, FontFamily INTEGER, FontSize FLOAT, FontStyle INTEGER, FillColor INTEGER,
  BorderColor INTEGER, TextAlign INTEGER, HasBorder INTEGER, BorderWidth INTEGER, AutoSize INTEGER,
  LineSpacing FLOAT DEFAULT 1);
CREATE TABLE StampAnnotations (Id INTEGER PRIMARY KEY, BaseId INTEGER, Type INTEGER, Size FLOAT,
  FilePath VARCHAR, Color INTEGER, Font INTEGER, Symbol VARCHAR);
CREATE TABLE AnnotationPoints (Id INTEGER PRIMARY KEY, AnnotationId INTEGER, Points BLOB, Count INTEGER);
PRAGMA user_version = 61;
"""


def signed(argb: int) -> int:
    return argb - (1 << 32) if argb >= 1 << 31 else argb


def pdf(pages: int = 1, size=(595, 842), words="music") -> bytes:
    doc = fitz.open()
    for n in range(pages):
        doc.new_page(width=size[0], height=size[1]).insert_text((72, 72), f"{words} {n + 1}")
    return doc.tobytes()


def png(width=400, height=300) -> bytes:
    out = io.BytesIO()
    Image.new("L", (width, height), 255).save(out, "PNG")
    return out.getvalue()


def stroke_blob(strokes, width: float) -> bytes:
    """A drawing's points as MobileSheets 3 keeps them: [0, n, width, x, y, ...]
    with a MAX pair after every stroke."""
    values: list[float] = []
    for stroke in strokes:
        for x, y in stroke:
            values += [x, y]
        values += [FLT_MAX, FLT_MAX]
    values = [0.0, float(len(values)), width] + values
    return struct.pack(f"<{len(values)}d", *values)


def plain_blob(values) -> bytes:
    return struct.pack(f"<{len(values)}d", *values)


def _database(songs, setlists) -> bytes:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "mobilesheets.db"
        db = sqlite3.connect(path)
        db.executescript(SCHEMA)
        file_id = audio_id = base = 0
        for s, song in enumerate(songs, start=1):
            db.execute("INSERT INTO Songs (Id, Title, SortTitle) VALUES (?,?,?)",
                       (s, song["title"], song["title"].lower()))
            for kind, data, order in song["files"]:
                if kind == "audio":
                    audio_id += 1
                    db.execute("INSERT INTO AudioFiles (Id, SongId, Title, File) VALUES (?,?,?,?)",
                               (audio_id, s, "take", f"take{audio_id}.mp3"))
                    continue
                file_id += 1
                path_name = song.get("path") or f"{song['title']}.{ {1: 'pdf', 0: 'png', 2: 'txt'}[kind] }"
                if kind == 1:
                    with fitz.open(stream=data, filetype="pdf") as doc:
                        count = doc.page_count
                else:
                    count = 1
                db.execute("INSERT INTO Files (Id, SongId, Path, PageOrder, FileSize, Type, "
                           "SourceFilePageCount) VALUES (?,?,?,?,?,?,?)",
                           (file_id, s, path_name, order, len(data or b""), kind, count))
            for name in song.get("artists", []):
                found = db.execute("SELECT Id FROM Artists WHERE Name = ?", (name,)).fetchone()
                artist = found[0] if found else db.execute("INSERT INTO Artists (Name) VALUES (?)", (name,)).lastrowid
                db.execute("INSERT INTO ArtistsSongs (ArtistId, SongId) VALUES (?,?)", (artist, s))
            for name in song.get("composers", []):
                composer = db.execute("INSERT INTO Composer (Name) VALUES (?)", (name,)).lastrowid
                db.execute("INSERT INTO ComposerSongs (ComposerId, SongId) VALUES (?,?)", (composer, s))
            for name, page in song.get("bookmarks", []):
                db.execute("INSERT INTO Bookmarks (SongId, Name, PageNum) VALUES (?,?,?)", (s, name, page))
            for page, left, top in song.get("crops", []):
                db.execute("INSERT INTO Crop (SongId, Page, Left, Top, Right, Bottom, Rotation) "
                           "VALUES (?,?,?,?,?,?,0)", (s, page, left, top, 595 - left, 842 - top))
            for a in song.get("annotations", []):
                base += 1
                _annotation(db, base, s, a)
        for k, (name, members, notes) in enumerate(setlists, start=1):
            db.execute("INSERT INTO Setlists (Id, Name) VALUES (?,?)", (k, name))
            for member in members:
                db.execute("INSERT INTO SetlistSong (SetlistId, SongId) VALUES (?,?)", (k, member + 1))
            for member, note in (notes or {}).items():
                db.execute("INSERT INTO SetlistSongNotes (SetlistId, SongId, Notes) VALUES (?,?,?)",
                           (k, member + 1, note))
        db.commit()
        db.close()
        return path.read_bytes()


def _annotation(db, base: int, song: int, a: dict) -> None:
    """a: {"type": 1|2|3|0|6, "page": 0, "size": (595, 842), "version": 3, "colour": ARGB,
    "width": 1.4, "strokes": [[(x, y)...]], "values": [...], "symbol": "p", "stamp_size": 18,
    "text": "...", "font_size": 12, "mode": 0}"""
    w, h = a.get("size", (595.0, 842.0))
    db.execute("INSERT INTO AnnotationsBase (Id, SongId, Page, Type, Opacity, Zoom, ZoomY, Version, "
               "SourcePageWidth, SourcePageHeight, Layer) VALUES (?,?,?,?,100,2,2,?,?,?,0)",
               (base, song, a.get("page", 0), a["type"], a.get("version", 3), w, h))
    colour = signed(a.get("colour", 0xFFFF0000))
    if a["type"] in (1, 2, 6):
        db.execute("INSERT INTO DrawAnnotations (BaseId, LineColor, FillColor, LineWidth, DrawMode, "
                   "PenMode, SmoothMode) VALUES (?,?,?,?,?,1,0)",
                   (base, colour, signed(a.get("fill", 0)), a.get("width", 1.4), a.get("mode", 0)))
    if a["type"] == 3:
        db.execute("INSERT INTO StampAnnotations (BaseId, Type, Size, FilePath, Color, Font, Symbol) "
                   "VALUES (?,2,?,?,?,1,?)", (base, a.get("stamp_size", 18.0), a.get("file", ""),
                                              signed(a.get("colour", 0xFF000000)), a.get("symbol", "p")))
    if a["type"] == 0:
        db.execute("INSERT INTO TextboxAnnotations (BaseId, TextColor, Text, FontSize, FillColor) "
                   "VALUES (?,?,?,?,0)", (base, signed(a.get("colour", 0xFF000000)), a["text"],
                                          a.get("font_size", 12.0)))
    blob = (stroke_blob(a["strokes"], a.get("width", 1.4)) if a["type"] in (1, 2)
            else plain_blob(a["values"]))
    db.execute("INSERT INTO AnnotationPoints (AnnotationId, Points, Count) VALUES (?,?,?)",
               (base, blob, len(blob) // 8))


def backup(path, songs, setlists=(), cut: int | None = None) -> Path:
    """Write the backup; `cut` leaves off that many bytes at the end."""
    out = io.BytesIO()
    w = lambda fmt, *v: out.write(struct.pack(">" + fmt, *v))

    def named(name: str, data: bytes) -> None:
        raw = name.encode()
        w("H", len(raw)); out.write(raw); w("Q", len(data)); out.write(data)

    w("I", 0x499602D7)
    prefs = [("default", b"<?xml version='1.0' encoding='utf-8' standalone='yes' ?>\n<map />\n"),
             ("annotation_settings", b"<?xml version='1.0' encoding='utf-8' standalone='yes' ?>\n<map />\n")]
    w("I", len(prefs))
    for name, data in prefs:
        named(name, data)
    for data in (b'<?xml version="1.0" encoding="UTF-8"?><UserFilters/>',
                 b'<?xml version="1.0" encoding="UTF-8"?><MobileSheets/>', b'{"standard": {}}'):
        w("Q", len(data)); out.write(data)
    w("I", 0)                                   # no custom stamps
    database = _database(songs, setlists)
    w("Q", len(database)); out.write(database)
    written: set[bytes] = set()
    for s, song in enumerate(songs, start=1):
        w("Q", 0x11DEDA2C5161659C); w("Q", s)
        ordered = [f for f in song["files"] if f[0] != "audio"] + [f for f in song["files"] if f[0] == "audio"]
        for kind, data, _ in ordered:
            data = data if kind != "audio" else b"ID3fake"
            if data in written and kind != "audio":
                w("Q", 0)                       # kept once, for the first song
                continue
            written.add(data)
            w("Q", len(data)); out.write(data)
    w("Q", 0xFFFFFFFFFFFFFFFF)
    data = out.getvalue()
    if cut:
        data = data[:-cut]
    Path(path).write_bytes(data)
    return Path(path)
