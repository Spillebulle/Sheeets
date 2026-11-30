# The viewer, markings and set lists

How to use what `docs/superpowers/specs/2026-11-30-viewer-design.md` designs.
What was measured is in `NOTES.md`, "The viewer: page turns, and what was
looked at".

## Opening a piece

**Library → Open** (or **Open** in the editor's header) shows a piece full
screen at `#/view/<piece>`. The bar at the top hides at the first turn; a tap
in the middle of the screen brings it back.

| in the bar | does |
|---|---|
| Engraved / Scan | the reading drawn by Verovio, or the pages that were uploaded. A piece that was imported has no scan; a piece not read yet has only its scan. |
| `#` | go to a page, or to a bar by its printed number (key: G) |
| the list (set lists only) | every piece of the set list; tap one to go to it |
| the sliders | one or two pages, fit, half-page turns, paper, print size, doubtful bars, whether a finger may draw |
| the pencil | write on the page |
| the square | full screen |

A piece with doubts still open says so in the bar, and their bars are marked
on the engraving until "Mark doubtful bars" is turned off.

The device remembers, per piece: which of the two was showing, the page (by
its first bar, so it survives a change of print size), and which layers were
hidden. The screen is kept awake while the viewer is open where the browser
has the Wake Lock API; the View panel says whether it is.

## Turning

- **Tap** the left third to go back, the right third to go on.
- **Swipe** left to go on, right to go back.
- **Keys**, which is what a Bluetooth pedal sends: PageDown, →, ↓, Space,
  Enter go on; PageUp, ←, ↑, Shift+Space, Backspace go back; Home and End;
  Escape closes.
- **Two pages** side by side whenever the screen is wider than tall (turn it
  off under View). Pages pair 1–2, 3–4.
- **Page width** makes the page as wide as the screen; a turn then moves down
  a screenful, and to the next page at the bottom.
- **Half-page turns** (one whole page at a time): the first turn lays the top
  of the next page over the top of this one, cut between two lines of music,
  the second shows all of it.
- **Print** (the engraving only): Normal, Large (the same sheet, notes 1.4
  times the size) or Wide (laid out a screenful at a time for a screen lying
  down).

## Writing on the page

The pencil opens a tray under the page; the page moves up to make room, so
the tray never covers music.

| tool | |
|---|---|
| Hand | tap a marking to pick it; drag it to move it; drag the round handle to resize it (a line: either end); − and + and the bin in the tray |
| Pen | five inks, three widths; wider where a pen presses harder, where the pen says how hard |
| Highlighter | four colours |
| Eraser | rub over a marking and the whole marking goes |
| Text | tap where it goes, type, Enter. Pick a text with the Hand to edit it. |
| Stamps | the last one used stays in hand: tap to place. The last eight used are in the tray. |

**Stamps.** Single notes (whole to sixteenth, dotted, stem down, a cross
head, a grace note, accidentals), rests, breath mark, caesura, fermata,
dynamics *ppp* to *fff*, *fp*, *sf*, *sfz*, accent, marcato, staccato, tenuto,
roll strokes, trill, R and L, counts 1 to 8 with + e a, glasses for "watch",
a ring, a box, arrows, segno, coda, repeat signs, and words (V.S., tacet,
sticks, mallets, soft and hard mallets, brushes, …). On the engraving a stamp
is the size of the staff it is put on.

**Lines** are dragged from where they start to where they end: crescendo,
diminuendo, slur or tie (over or under), line, dashed line, bracket, arrow.
Afterwards either end can be taken and moved.

**Who draws.** A pen and a mouse always draw. A finger draws until a pen has
touched the screen; from then on a finger turns the page and scrolls, and
only the pen draws. "A finger may draw" under View turns finger drawing off
altogether.

**Layers.** Three, the same on every device: My markings, From the conductor,
Practice. New markings go on the one chosen; each can be hidden. "Clear this
page" removes what is shown on the page (undo brings it back).

**Undo and redo** cover everything, including an erase, a move and a clear.

### What happens to markings

- They are kept on the server, per piece, and are **never written into the
  MusicXML**. A download of the piece does not carry them.
- A marking is only ever added or removed. Moving one removes it and adds
  another. Removed markings stay in the database (`annotations.removed = 1`).
- On the **scan** a marking belongs to its page and stays put whatever
  happens to the reading.
- On the **engraving** a marking belongs to its bar. When the piece is edited
  or read again, the markings are shown on the new version at the same bars,
  found by lining the two versions up. A marking whose bar the new version
  does not have is not shown and not dropped: the viewer says how many there
  are and lists them, and they are back on the page whenever the version they
  were drawn on is made current (Library → Make current).
- With no network, what is drawn waits on the device (the tray says "3 to
  send") and is sent when the server can be reached again, also after the
  tab was closed.

## Set lists

**Set lists** in the sidebar or the bottom bar. Name one, open it, **Add
pieces from the library** (a piece may be in a list twice), drag a row by its
grip or use the arrows, write a note for the stand on each entry ("sticks",
"tacet until C"). Copy, delete. A piece can also be added from its row in the
Library (open the row, "Add to a set list…").

**Play** opens the list in the viewer at `#/play/<list>`; the triangle on an
entry starts there. After the last page of a piece comes a card with the next
piece's title and note, then its first page. Turning back goes the same way.

## Without a network

Covered: once a piece or a set list is open, every page of it is fetched in
the background, and pages already fetched turn with no network. Markings
drawn meanwhile wait and are sent later. Going back into a piece that was
open earlier in the same tab works from what the tab remembers.

Not covered: starting the app, or reloading the page, with no network (the
app itself is not kept offline; that is the Tauri shell's job in the first
design's milestone 3). A piece never opened in this tab. A print size not
shown before. Set-list changes made offline are not queued: the editor says
"Not saved".

## For developers

| | |
|---|---|
| routes | `GET /api/versions/{id}/view/{profile}` (the index: pages, every bar's box, printed numbers), `…/view/{profile}/{page}.svg`, `GET`/`POST /api/pieces/{id}/annotations`, `/api/setlists…` (`src/sheeets/server/viewer.py`) |
| tables | `annotations`, `annotation_ops`, `setlists`: new tables only, made with `CREATE TABLE IF NOT EXISTS` |
| logic | `app/src/lib/`: `marks.ts` (anchors), `ink.ts`, `stamps.ts` + `glyphs.ts`, `markstore.ts` (queue, undo), `viewer.ts` (turns, keys, settings), `pages.ts`, `setlists.ts` |
| screens | `routes/Viewer.svelte`, `routes/Setlists.svelte`, `components/viewer/` |
| a new stamp | one line in `STAMPS` in `stamps.ts`; for a new music glyph, its SMuFL code in `app/tools/glyphs.py` first |
| look at it | `node tools/view-walk.mjs <url> <token-file> <out> <piece> <piece-with-scan> <setlist>` (73 checks and 45 pictures; it writes markings and saves an edit, so a local server) |
| measure it | `node tools/turn-latency.mjs <url> <token-file> <piece> [<piece-with-scan>]` |
