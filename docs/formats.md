# Formats in and out

MusicXML is the format of record. Every other format is an importer that
produces it or an exporter that reads it (`src/sheeets/formats/`, a registry:
implement the protocol and `register_importer()` / `register_exporter()`).
The scan path (PDF, PNG, JPEG, TIFF through the engines) is not an importer:
it is a reading, with doubts.

Everything below was measured on 2026-11-30 on one engraved drum-kit part
(PDMX, 61 bars, 775 notes of which 388 carry a cross notehead, 6 grace
notes), as read by the two engines. **One part, one engraver.** A row says
what happened to that part and to nothing else; where a row was not tried it
says so.

## Out

| format | made by | measured on the drum-kit part | verdict |
|---|---|---|---|
| MusicXML `.musicxml` | the file itself | byte for byte | lossless |
| Compressed MusicXML `.mxl` | zip | read back byte for byte | lossless, round-trip verified |
| MEI `.mei` | Verovio | 775 notes, 388 `head.shape="x"`, 6 grace notes, staff positions (`loc`) kept; Verovio loads its own MEI again as 2 pages | one-way; lossy only in layout as far as measured. Rolls are kept in a 10-note test, not counted on the real part (it has none) |
| MIDI `.mid` | Verovio | plays; no channel-10 events, so drums come out as **pitches**; rests, heads, beams gone by the nature of MIDI | for listening only |
| PDF | Verovio SVG through MuPDF | 2 pages, A4, looked at: staves, stems, beams, crosses and grace notes drawn. The first attempt was ten times too large (MuPDF ignores a nested `<svg>`'s viewBox) and had no stems (it ignores the page's style block); both are worked round and one is pinned by a test. Since 2026-12-20 the pages are the view's own (upright sheet, nothing set), so signs Sheeets draws itself are printed, and only lines are stroked (NOTES, "The PDF export: the view's pages, and why it looked bold") | a picture; verified by eye and in Edge's viewer on made-up pieces and two real parts |
| SVG pages `.svg.zip` | Verovio | 2 pages | a picture |
| PNG pages `.png.zip` | the PDF pages at 150 dpi | 2 pages | a picture |
| LilyPond `.ly` | `musicxml2ly` | converts in 0.8 s; 388 cross noteheads are written. The `.ly` was **not engraved or read back** | one-way, unverified beyond "it is written" |
| Humdrum | — | Verovio's MEI-to-Humdrum conversion **crashed the Python process** (segmentation fault) on this part | not offered |
| ABC | — | nothing installed writes it | not offered |
| Audio (WAV, MP3) | — | ffmpeg is installed but cannot play MIDI without a synthesiser and a sound font; none is installed | not offered |

The LilyPond preview PDF made when a scan is read is a separate download
(Review, "Preview PDF") and is not an exporter: it exists only for versions
the worker made one for.

## In

| format | made by | measured | verdict |
|---|---|---|---|
| MusicXML `.musicxml`, `.xml` | — | kept as is; refused if not well-formed, not score-partwise, or without bars | lossless |
| Compressed MusicXML `.mxl` | unzip | the root named by the container, else the first XML in the zip | lossless, round-trip verified |
| MuseScore `.mscz`, `.mscx` | MuseScore's command line (`SHEEETS_MUSESCORE`) | **not tried: MuseScore is not installed here.** The code asks it for `-o score.musicxml` | unverified. Export MusicXML from MuseScore instead; that path is the verified one |
| ABC `.abc` | music21 | a three-bar tune: key, metre, a triplet and a rest came across right | works on a small pitched example; ABC cannot write percussion |
| Humdrum `**kern` `.krn` | music21 | a two-bar tune: pitches and key right | works on a small pitched example |
| MEI `.mei` | music21 | the drum-kit part exported to MEI and read back: all 769 scored notes at the right time, **0 of 775 still unpitched, 0 noteheads, 0 of 61 time signatures** | lossy; do not use for percussion |
| MIDI `.mid` | music21 | the drum-kit part exported to MIDI and read back: 895 notes for 775, **70 bars for 61**, no percussion staff | a starting point to correct, never an answer key |

music21 (BSD 3-clause) is **optional** (`pip install sheeets[formats]`). It
is not installed in the project's environment or in the Docker image: these
four importers were run from a scratch copy, once, and are listed as "not
installed" on a server without it. Its own MusicXML round trip of the
drum-kit part was exact (769 of 769 notes, all noteheads), so what MEI and
MIDI lose is lost by those formats and their readers, not by the conversion
back to MusicXML.

## What an import becomes

- `POST /api/pieces/import` (Library, "Import a notation file"): a new piece
  with no scan, no doubts, and a warning on the version that no engine
  checked it. Provenance: `"imported": {"format", "filename", "lossy"}`.
- `POST /api/pieces/{id}/versions/import` (Library, "Import corrected file"
  on a piece): a new version whose parent is the piece's current version (or
  the one named in `parent`). This is how a reading corrected in MuseScore
  comes back to be an answer key. The parent's doubts follow their bars into
  it by aligning the two files, and it becomes the current version. The form
  field `proofread=all` is recorded for the feedback system.

## Not done

A Humdrum, ABC or audio exporter; MuseScore verified; any format measured on
pitched music, a piano system or a real scan's reading; a lossless importer
for MEI. Verovio reads MEI, ABC and Humdrum for *drawing* and that is not an
import: it writes MEI, not MusicXML.
