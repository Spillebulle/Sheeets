# Viewer, markings and set lists — design

Written 2026-11-30 by Claude while the owner was away, from the owner's
request "Please also complete the whole viewer, noting, stamps, drawing etc.,
setlists, page turning" and a later addition about stamps (quoted below).
Nothing here was approved; every decision is marked *(my call)* with its
reason and can be overruled. It carries out milestones 2 and 4 of
`2026-11-10-apps-design.md` (the first design) in the browser. Where that
design decided something, it is followed and not repeated; where it left
something open, it is settled here. How to use the result: `docs/viewer.md`.

## What decides the trade-offs

The first design's two anti-goals: **a slow page turn** and **losing
annotations**. Every choice below is one of those two, or it is the owner's
own words about stamps.

## Pages

**The device draws no music.** *(the first design's call; kept)* The server
draws a version per **profile** and the device asks for pictures:

- `GET /api/versions/{id}/view/{profile}` — the index: number of pages, their
  shape, the box of every bar's staff on its page, the printed bar numbers.
- `GET /api/versions/{id}/view/{profile}/{page}.svg`.

Three profiles *(my call)*: `page` (2100 × 2970, an upright sheet), `large`
(1500 × 2121: the staff is the same size, so the notes are 1.4 times as large
on the same screen), `wide` (2100 × 1312: a screenful on a 16:10 tablet lying
down). The first design wanted a profile per device and orientation; three
fixed ones cover the M11 both ways up and are cached once for every device.
The profile is chosen by the player, never switched by itself on rotation,
because a relayout moves the music under the eye.

The pages are drawn from a copy of the file whose bars carry `m-<part>-<bar>`
(the editor's ids). The stored file never carries them. The index is read
from the SVG's staff lines on the server (`viewer.page_boxes`), so a device
never has to lay an SVG out to know where a bar is.

**A turn only changes what is visible.** *(my call)* Each page's picture is
drawn once into a canvas at the size it is shown, and the screens either side
of the one on show are mounted and drawn already. Turn times are in
`NOTES.md`. The alternative considered, the SVG put into the page as the
review screen does it, would be laid out and painted at the turn; it was
**not measured** against this. A page waiting to be turned to is drawn in a
task of its own, the next one first, so that a pedal pressed straight after a
turn is heard between two pages being drawn; two runs before and after that
change do not show that it helped (`NOTES.md`).

Verovio's WebAssembly build in the browser was **not measured** (the first
design asks for that on the M11, which I did not have).

## Turning *(the first design's list; the numbers are mine)*

- Tap zones: the left 30% goes back, the right 30% on, the middle 40% shows
  or hides the bar. The right is not made larger than the left: a zone that
  is where the eye expects it is worth more than a bigger target.
- Swipe: 48 px, mostly sideways, inside 1.2 s.
- Keys: PageDown, →, ↓, Space, Enter go on; PageUp, ←, ↑, Shift+Space,
  Backspace go back; Home, End; Escape; G for "go to". A pedal in any of its
  modes sends one of these pairs. A key turns the page even when a button has
  the focus.
- No animation on a turn. It would spend the budget on decoration.
- **Half-page turns: built.** *(my call)* A percussionist turns with a foot
  and reads on; the half turn shows the top of the next page while the bottom
  of this one is still needed. The cut is placed between two lines of music
  of both pages where the index knows them and there is 0.4 of a staff height
  clear either side (`marks.foldAt`), half way down otherwise (always, on a
  scan). One whole page at a time only.
- **Page width** is the other answer to a small screen lying down: a turn
  moves down 88% of a screenful, then to the next page.
- Two pages side by side pair 1–2, 3–4 and turn two at a time. Turning one
  page at a time in a spread was left out.

## Markings

**Never in the MusicXML; added or removed, never changed.** *(the first
design's call; kept)* A move, a resize, a recolour and an edited text are
each "remove this one, add that one", in one push. Undoing a removal adds a
copy under a new id: a removed id is never used again, so a removal can
never be confused with a later addition by another device.

Stored: `annotations` (one row per marking, the body as the device sent it,
`removed` set and never unset) and `annotation_ops` (the log: a sequence
number per accepted addition or removal). A device pushes what it has and
gets back everything after its cursor, in one request. A push is safe to send
twice.

**Anchors.** On a scan: the page, and x and y as fractions of the page's
width. On the engraving *(the first design said "the part, staff and measure
it begins in, with points relative to that measure's box"; the details are my
call)*:

- the version drawn on, the bar's index in that version, the staff of the
  system, how far across the bar (0 to 1), and how far below the staff's top
  line in **staff heights**;
- the anchor is the *middle* of a stroke, and its points are offsets from
  there in staff heights. So a marking **moves with its bar and never
  stretches with it**: a ring stays round when the bar gets wider. The cost
  is that a long stroke over three bars follows only the bar under its
  middle. A dragged line avoids that by being anchored at both ends.
- Sizes are staff heights too, which is what makes "sized to the staff it is
  dropped on" true on the engraving without measuring anything.
- On a scan nothing knows where the staves are, so the unit is a fixed 3.2%
  of the page's width (a staff on a part with ten or twelve staves). The
  stamp size control is there for the pages that guess is wrong for.

**Another version.** *(the first design's call; kept)* Markings are shown on
the version on the stand by lining the version they were drawn on up with it
(`notes.pair_bars`, the same alignment `notes.compare` and the corrected-file
import use), directly, not through the chain of versions between. The server
sends the map with the markings; nothing is rewritten, so going back to the
old version shows them where they were. A marking whose bar has no partner is
counted in the viewer and listed, with a button to remove it; it is never
removed for the player. **Placing** such a marking on a bar of the new
version by hand was left out: the list offers only "remove", and "make the
old version current" is how to see them again.

**Scan or engraving** are two sets of markings, by design: a mark on a
photograph of a page cannot be put on a bar without knowing where the bars
are on the photograph, and where the reading is poor the scan is what is
played from.

**Pen.** Pointer events, the coalesced ones too; points thinned (Ramer,
Douglas, Peucker at half a screen pixel) and drawn as a curve through the
middles of its segments. Where the pointer reports pressure the stroke is an
outline, half the chosen width at no pressure and 1.45 times at full. The
highlighter ignores pressure. **Not measured on the Tab Pen**: whether it
reports pressure in the browser, and how far the ink trails the tip. The
first design's fallback (a native ink layer behind a Tauri plugin) stands.

**Palm rejection.** *(the first design: "pen draws while finger turns")* A
pen and a mouse always draw. A finger draws until the first pen event of the
visit, then never; and never while the pen is down. A switch turns finger
drawing off altogether. With a tool chosen, a pen tap never turns the page
(the first design's rule).

**Eraser**: whole markings, by rubbing. A partial eraser would need a stroke
to be split, which is a change to a marking; left out.

**Layers**: three fixed ones *(my call)* — My markings, From the conductor,
Practice — rather than layers a player names, so that no layer list has to be
synced and every device shows the same three. Hidden layers are remembered
per piece per device.

**Stamps.** The owner, on 2026-11-30: "Stamps should also have just single
notes for quick additions, breaks, dynamics, crecendos and decrecendos that
you can drag from start to end, accents etc." So:

- single notes (whole to sixteenth, dotted, stem down, cross head, grace) and
  rests, as **markings**: a stamped note does not change the file. A note
  that should be in the file is the editor's job;
- dynamics, articulations, roll strokes, sticking, counting, signs, words;
- **lines dragged from start to end**: crescendo, diminuendo, slur or tie
  over and under, line, dashed line, bracket, arrow. Either end can be taken
  and moved afterwards;
- every stamp can be moved, resized (a corner handle, and − / + in the tray)
  and removed after it is placed; the last eight used are in the tray.

The music glyphs are **Bravura** (SIL Open Font License 1.1), taken from the
glyph files inside the verovio package by `app/tools/glyphs.py` into
`app/src/lib/glyphs.ts`: 42 glyphs, 26 kB. *(my call)* over drawing sixty
symbols by hand, and over shipping a music font (which the Tab's browser
would have to load before the first stamp). The first design said "Lucide
first"; Lucide has no music symbols. Signs that are not music (glasses,
ring, arrows) are drawn in `stamps.ts` as plain strokes. The first
design left "the percussion ones the owner names" to be asked at this
milestone; the owner named kinds, not a list, so the list is mine and is one
line per stamp to change.

## Set lists

A row per list with its entries as one JSON value: `{id, piece_id, note}`.
**The last writer wins, whole list at a time** *(the first design's call)*.
A deleted piece leaves every list. Playing is the viewer with several pieces:
what is turned through is every piece's pages with a **card** before each
piece after the first (title, the entry's note, "2 of 5"). The card costs one
turn and is where "tacet" or "sticks to mallets" is read; skipping it was not
made an option. A piece with nothing to show keeps its card and says why.
Which version and which start page per entry (the first design's "later")
were left out: an entry plays the piece's current version from its first
page, on whichever of scan and engraving that piece was last read from.

## Sync and offline *(my calls)*

- Markings: pulled on opening, pushed half a second after a change, and both
  again when the tab becomes visible or the network comes back. **No timer
  runs while a page is being read** (the first design's rule), so a marking
  made on another device shows up at the next of those moments, not live.
- The queue of unsent changes is in the browser's storage per piece. What the
  server refuses outright is set aside in storage, not dropped, and said.
- Pages of whatever is open are fetched in the background and kept in memory
  for the life of the tab.
- Not built: an offline app (service worker, or the first design's Tauri
  shell), pages kept across a reload, set-list changes queued offline.

## The data folder

Three new tables, `CREATE TABLE IF NOT EXISTS`, no column added to an
existing table, nothing existing rewritten. A test builds a database with
pieces in it the old way and starts the store over it twice.

## Verified, and not

Verified: 19 API tests (`tests/test_server_viewer.py`), 64 vitest tests of
the logic (156 in the app altogether), and one walk in a real browser (Edge, `app/tools/view-walk.mjs`):
73 checks at 1440 × 900 with a mouse and at 1200 × 1920 with touch events
and pen events sent through the browser's debugging interface, on made-up
pieces, and 45 pictures that were looked at, including a phone (390 × 844)
and a tablet lying down (1920 × 1200) in both themes. Turn times: `NOTES.md`.

Not verified: anything on a tablet, the Lenovo or the Samsung; a real pen
(pressure, lag, hover, the button); a real hand resting on glass; a real
Bluetooth pedal; a real scanned part with a real reading (the pieces were
generated MusicXML and drawn pages); Safari and Firefox; a score with several
parts or a piano staff on screen (the index is tested with two parts on the
server; no such piece was opened); a one-line staff on screen.
