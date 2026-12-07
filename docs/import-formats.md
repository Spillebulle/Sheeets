# Libraries from other apps: what each app exports

Sheeets can bring in a whole library from another sheet-music app
(`src/sheeets/imports/`, `src/sheeets/server/importer.py`, the Upload page).
This is what each app's export is, where that was learned, and how sure it is.
MobileSheets is read now; the others are here so the import can grow.

Confidence marks: **(A)** the developer's own words (in the manual, on the
forum, or relayed in MSPro-Tools); **(B)** other people's readers checked
against real files; **(C)** inferred; **(M)** measured on the owner's own
backup (MobileSheetsFree 3.9.17, 2026-12-07; private, never committed).

## MobileSheets (Free, Trial and Pro)

Zubersoft has never published the format: "No, not at the moment", the
developer, 2019-12-24 ([forum thread 5981][f5981]). Free and Pro share it.
The free app on the tablet is `com.zubersoft.mobilesheetsfree`; newer store
listings call it "MobileSheets Trial" and limit it to 8 songs (store text,
v3.9.45; the developer, [thread 12410][f12410]). The owner's Free 3.9.17
backup holds 164 songs, so the limit is newer than that version or not
applied to an existing library (M).

### Making the backup

Library screen, overflow menu, **Settings, Backup and Restore, Backup
Library** (A, [User Guide 1.1.7][manual] pp. 44-46). Options: the folder,
whether audio files go in, whether the app's settings go in. The result is
one `.msb` file. The PC Companion app can make and open one too (pp.
183-185). Other exports, not read here: `.mss` (a set list as XML: titles
and file names, no files), `.msf` (songs or set lists with their files, a
binary bundle "with no way to extract the PDFs outside of MobileSheets"),
"Share files" (the PDFs, optionally with annotations drawn in), and "Expose
Database File" (the live `mobilesheets.db`).

### The `.msb` container

Big-endian, byte-aligned. From the developer's description in
[MSPro-Tools][msprotools] (`script/msb_unpack.pl`, "MSB File Format, as told
by Mike") (A), and every field below found where it says in the owner's
backup (M):

```
u32  magic: 0x499602D4 (v3), D5 (v4), D6 (v5), D7 (v6; the owner's, and 3.9.45's)
v4+: u32 n, then n x (u16 name length, name, u64 length, data)   Android
     SharedPreferences XML, one per settings file; the owner's had 33
     ("default", "annotation_settings", "tab_states", ...)
v5+: u64 length, user filters XML
v6+: u64 length, favourite annotation tools XML
     u64 length, stamp lists JSON
     u32 n, then n x (u16 name length, name, u64 length, data)   custom stamps
u64  length, then the SQLite database (the owner's: 1,664,000 bytes)
then per song:
     u64 0x11DEDA2C5161659C
     u64 song id (Songs.Id)
     for each of its files, Files rows by Id then AudioFiles rows by Id:
         u64 length (0: a placeholder, or a file already written for an
         earlier song), then the raw bytes
u64  0xFFFFFFFFFFFFFFFF
```

The file records carry no names. Which record is which file comes from the
database; a record is told from the next song's header by its value (no
file is 0x11DE... bytes long), so the stream can be walked without the
database. A file kept once for two songs (a book of parts, each song showing
its own pages) is found again by its `Files.Path`. PDFs and pictures are
stored as they are, not compressed (A, M).

### The database

`PRAGMA user_version` was 58 in MSPro-Tools' `schema/schema.sql` (2021) and
**61** in the owner's (M). Read the columns at run time
(`PRAGMA table_info`); the reader does. What it reads:

| table | columns used | meaning |
|---|---|---|
| `Songs` | `Id, Title, SortTitle, Keywords` | one per song |
| `Files` | `Id, SongId, Path, PageOrder, Type, SourceFilePageCount` | `Type` 0 picture, 1 PDF, 2 text, 3 ChordPro, 5 placeholder (A) |
| `AudioFiles` | `Id, SongId, File` | recordings; their bytes follow the files' |
| `Artists`+`ArtistsSongs`, `Composer`+`ComposerSongs`, `Books`+`BookSongs`, `Genres`+`GenresSongs`, `"Key"`+`KeySongs`, `Collections`+`CollectionSong` | `Name` (or `Title`, `Type`), joined by `<X>Id, SongId` | names given to songs |
| `Setlists` | `Id, Name` | set lists |
| `SetlistSong` | `Id, SetlistId, SongId` | **no order column: the order is `Id`**, the order the entries were made in (B: every reader does this; M: the owner's lists come out in their playing order). A song can be in a list twice. |
| `SetlistSongNotes` | `SetlistId, SongId, Notes` | a song's note in one list |
| `Bookmarks` | `SongId, Name, PageNum` | |
| `Crop` | `SongId, Page, Left, Top, Right, Bottom, Rotation` | how a page is shown cropped |
| `AnnotationsBase` | `Id, SongId, Page, Type, Opacity, Zoom, ZoomY, Version, SourcePageWidth, SourcePageHeight, Layer` | one per annotation |
| `DrawAnnotations` | `BaseId, LineColor, FillColor, LineWidth, DrawMode, PenMode, SmoothMode` | pens, highlighters, shapes |
| `TextboxAnnotations` | `BaseId, TextColor, Text, FontSize, FillColor, TextAlign` | text boxes |
| `StampAnnotations` | `BaseId, Type, Size, FilePath, Color, Font, Symbol` | stamps |
| `AnnotationPoints` | `AnnotationId, Points, Count` | the points (database version 42 on; before it `AnnotationPath`, one row a point) |

**Pages.** `PageOrder` is a 1-based page list with ranges ("1-3,5", "22",
"3-1"); empty is every page. A song's pages are its files' listed pages in
turn, and `AnnotationsBase.Page` is 0-based over those (B, M). In the owner's
library every song has a `PageOrder`, and several show a few pages of a
larger PDF (a book of parts).

### Annotations

`AnnotationsBase.Type`: 0 text box, 1 pen, 2 highlighter, 3 stamp (A), 6 the
shapes tool (B; M). The owner's 680: 530 pens, 120 shapes, 30 stamps, all
`Version` 3, all `Layer` 0, all `Opacity` 100 (M).

**Units.** From MobileSheets 3 (`Version` > 0) every coordinate is in the
page's own units, `SourcePageWidth` x `SourcePageHeight`, origin top left, y
down (B). For a PDF that is PDF points: all 680 of the owner's annotations
were drawn on a page size within 1 pt of their PDF page's (M), and drawn back
on the page they sit exactly on the music they belong to (M, by eye, three
pages). They are relative to the **whole** page, not the cropped view. Before
MobileSheets 3 (`Version` 0, page size 0) they are screen pixels at the
zoom they were drawn at: divide by `Zoom`, `ZoomY` (A, MSPro-Tools `PDF.pm`;
none in the owner's backup).

**Colours** are Android ARGB in a signed 32-bit integer: mask with
`0xFFFFFFFF` (B). The owner's pens: red 439, white 63, black 9, and a few
greys, blue, green, amber (M). **White is a correction pen**: strokes up to
50 pt wide laid over printed marks to hide them (M).

**Points** (`AnnotationPoints.Points`) are little-endian float64s, `Count`
of them (B, M). A pen or highlighter: `[flag, n, width, x, y, x, y, ...]`;
with flag 0 (all 530 of the owner's) `n` is the number of values after the
first three and every stroke ends with a pair of float32-max values
(3.4028234663852886e38), so one annotation holds several strokes (the
owner's: 2,763 strokes in 530). With flag 1 each stroke after a max pair
starts with its own two values (B, kabakakao). The width repeats
`DrawAnnotations.LineWidth`, in page units.

**Shapes** (`Type` 6): `DrawMode` 4 and 5 with five values are a hairpin:
the first point is its tip, the second its open end, the fifth "the vertical
distance between the two end points of the lines" (A, manual p. 128). The
owner's 4: three opening to the right (mode 4), one to the left (mode 5).
`DrawMode` 2 with four values is a rectangle by two corners (B); all 116 of
the owner's have the two corners level, 0.5 to 17 pt apart, so they draw as
short lines (M). An ellipse is `DrawMode` 4 with four values (B).

**Stamps** (`Type` 3): one point, the stamp's middle (B, M), `Size` is the
font size in page units (B; M: 13 to 20 pt), `Font` 1 is a music font laid
out as Sonata/Maestro, `Symbol` the character (B). The owner's: `f` 8, `ƒ`
5, `n` 4, `∑` 3, `P` 2, `F` 2, `/` 2, `’` 2, `e` 1, `Ï` 1. Borne out on the
owner's pages: `F` is mf (stamped over a whited-out mp) and `n` a natural
(beside a note's name). `∑`, `Ï`, `/` and `’` are not certain and are kept as
their character. A stamp with a `FilePath` is the person's own picture.

**Text boxes** (`Type` 0): the first point is the box's top left;
`FontSize` in page units (A, 1.5.0 notes). None in the owner's backup.

### What Sheeets does with each (`server/import_marks.py`)

| MobileSheets | Sheeets |
|---|---|
| song | a piece; title and composer (`Composer`, else `Artists`) are the person's |
| one PDF shown whole | the original, byte for byte |
| pictures only | an original of pictures |
| several files, or a page order that leaves out or moves pages | one PDF of exactly the pages shown, in order |
| text, ChordPro | not brought in: said |
| recording, bookmark, crop | not brought over: counted and said |
| set list | a set list in the same order, with each entry's note |
| pen, highlighter stroke | one ink marking per stroke, anchored at its middle, nearest named ink (white: a covering ink, `COVERS` in `viewer.ts`) |
| hairpin, line, rectangle, ellipse | an ink marking of its outline (Sheeets does not fill) |
| stamp with a known sign | the same Sheeets stamp, its size the font's em |
| any other stamp character | a text marking of the character, said |
| picture stamp | not brought over: said |
| text box | a text marking at its top left; box and border not kept |

## Other apps (not read yet)

- **forScore** (iOS). Official ([file types][fs-types], [4sb][fs-4sb]):
  `.4sc` one score (PDF, metadata, editable annotations), `.4ss` a set list
  (XML: `<forScore kind="setlist">` with `<score path= title=>`), `.4sb` a
  backup (metadata, set lists, annotations, no PDFs) or, from 10.4.7, an
  archive with the PDFs. Reverse-engineered (B, [S2][s2], forScore 15.2.6):
  `.4sc` is a gzipped binary plist (`pdfData`, `"<file>|title"`, `|composer`,
  ...); annotations are PNG layers per page (`"<file>|<page>.png"`), not
  strokes. `.4sb` starts `<--4SBV03-->`, then 16-digit decimal lengths,
  a gzipped plist index and gzipped assets. Share also gives PDFs with the
  annotations drawn in. A CSV of the metadata can be exported.
- **piaScore**: no documented backup; annotations leave only drawn into a
  PDF ("PDF file with writing", [help][pia]).
- **Newzik**: exports PDFs or a ZIP of PDFs, with visible annotation layers
  drawn in ([support][newzik]); no documented backup format.
- **Henle Library**: no export of a library or of annotations
  ([support][henle]).
- **A folder of PDFs**: file names, folders as collections, the PDF's own
  title and author, and PDF annotation objects (what every "share with
  annotations" above writes). The plainest second importer.

## Sources

- [manual]: Zubersoft, MobileSheets User Guide 1.1.7 (for 3.6.2),
  https://www.zubersoft.com/mobilesheets/MobileSheets.pdf
- [msprotools]: Johan Vromans, MSPro-Tools, https://github.com/sciurius/MSPro-Tools
  (`script/msb_unpack.pl`, `schema/schema.sql`, `schema/schema-1.5.0-annotated.sql`,
  `lib/MobileSheetsPro/Annotations/PDF.pm`)
- [s2]: mobilesheets-forscore-converter, https://github.com/fivepercentfornothing/mobilesheets-forscore-converter
- kabakakao, mobilesheets-web-analyzer, https://github.com/kabakakao/mobilesheets-web-analyzer (`app.js`)
- menees, MobileSheetsExtractor, https://github.com/menees/MobileSheetsExtractor
- [f5981]: https://www.zubersoft.com/mobilesheets/forum/thread-5981.html
- [f12410]: https://zubersoft.com/mobilesheets/forum/thread-12410.html
- Points layout, the developer: https://zubersoft.com/mobilesheets/forum/showthread.php?tid=8939
- Old annotations (`Version` 0): https://zubersoft.com/mobilesheets/forum/archive/index.php?thread-6949-15.html
- Database file location: https://www.zubersoft.com/mobilesheets/forum/thread-12909.html
- [fs-types]: https://forscore.co/developers-file-types
- [fs-4sb]: https://forscore.co/4sb-archives/
- [pia]: https://help.piascore.com/hc/en-us/articles/360000544911
- [newzik]: https://support.newzik.com/en/support/solutions/articles/77000153535
- [henle]: https://henle-library.com/en/support/

[manual]: https://www.zubersoft.com/mobilesheets/MobileSheets.pdf
[msprotools]: https://github.com/sciurius/MSPro-Tools
[s2]: https://github.com/fivepercentfornothing/mobilesheets-forscore-converter
[f5981]: https://www.zubersoft.com/mobilesheets/forum/thread-5981.html
[f12410]: https://zubersoft.com/mobilesheets/forum/thread-12410.html
[fs-types]: https://forscore.co/developers-file-types
[fs-4sb]: https://forscore.co/4sb-archives/
[pia]: https://help.piascore.com/hc/en-us/articles/360000544911
[newzik]: https://support.newzik.com/en/support/solutions/articles/77000153535
[henle]: https://henle-library.com/en/support/
