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
- No animation on a turn unless asked for. *(the owner asked for the choice
  on 2026-11-30; see "Settings in three levels")* At once is what a new
  account gets.
- **Half-page turns: built.** *(my call)* A percussionist turns with a foot
  and reads on; the half turn shows the top of the next page while the bottom
  of this one is still needed. The cut is placed between two lines of music
  of both pages where the index knows them and there is 0.4 of a staff height
  clear either side (`marks.foldAt`), half way down otherwise (always, on a
  scan). One whole page at a time only. The amount is a setting since the
  owner asked ("a percentage for half page turns"); see below.
- **Page width** is the other answer to a small screen lying down: a turn
  moves down 88% of a screenful, then to the next page.
- Two pages side by side pair 1–2, 3–4 and turn two at a time, or one at a
  time ("One page of two": the spreads are then 1–2, 2–3, 3–4).

## Settings in three levels *(the owner's request of 2026-11-30; the rules are mine)*

"I would like to have common settings, then let you set specific override
settings per set list or piece."

- **Piece over set list over common**, per setting. *(my call)* A piece's own
  setting is about that paper (this part needs the large print, this one is
  read from the scan) and holds wherever it is played; a set list's is about
  the evening. The other order would make "this piece" mean nothing inside a
  set list, which is where pieces are played from.
- A level holds only what was set on it. Unset is inherit, down to a
  built-in value. The app sends a whole level at a time and the server keeps
  it whole (`viewer_settings`, one row per account, scope and target; the
  last writer of a level wins). An unknown setting or value is refused, so
  the app's list and the server's are held to each other by a test.
- The resolver is `app/src/lib/prefs.ts` (`resolve`, and `rowAt` for what
  the settings screen says under each row). Pure.
- On the device and not on the server: finger drawing, pen and highlighter
  colour and width, the stamp in hand and the recent ones, the layer written
  on. They are about the hand and the screen. Everything else is layered,
  the pedal's keys too: a pedal is paired with a device, but which keys it
  sends is a habit of the player's, and one account is one player.
- Set-list changes of a level made offline are queued on the device
  (`prefstore.ts`) and sent when the server answers.
- **The part turn's percentage** (30 to 70, 50 built in) is where the cut is
  aimed. With "moves to a gap" on (built in), the cut goes to the clear gap
  between lines of both pages nearest the aim and within 12% of the page
  height of it (`FOLD_REACH`), and stays at the aim where there is none.
  12% is a little more than one line of a thirteen-line page, so there is
  nearly always a gap in reach and the cut never wanders to another part of
  the page. Off, or on a scan: exactly the percentage. The cut is drawn over
  the page while the setting is being changed.
- **Animation.** None, slide (180 ms), fade (140 ms). What is on the stand
  changes at the key or the tap; the animation moves two pages that are
  already drawn, by `transform` and `opacity` only, and a turn made while
  one runs stops it. With slide a dragged page follows the finger. Fade and
  none do not follow. `prefers-reduced-motion` turns both off. Measured in
  `NOTES.md`: the first frame is no later than with none; the page stands
  still about 190 ms after the key with slide.
- **Surround, paper, margin**: built. **Crop**: not built; a crop is per
  page of a scan and wants its own screen.
- The settings a device kept for itself before this are not carried up to
  the server; they were one device's and there was no saying which should
  win.

## What is printed round the music *(the owner's request; the seam is mine)*

Title, subtitle, composer, arranger, part name and movement titles can each
be left off the engraved page, and movements can each start a page or run
on, whatever the file says. These are layered settings and change the
drawing only: `viewer.drawn(row, profile, hide, movements)`, cached per
combination.

- Hiding takes the element out of a copy of the tree before Verovio sees it
  (`viewer.without`); a file without it is untouched.
- Verovio's "smart" breaks ignore the file's page breaks, so the file's own
  layout ("as the file has it") is kept by cutting the same way: a movement
  on a new page is made by drawing each movement as its own document, with
  the clef, key and time in force written into its first bar
  (`viewer.in_movements`), and numbering the pages through.
- **Where a movement starts is one function, `viewer.movement_starts(tree)`**,
  returning measure indices. Today it knows only standard MusicXML: the bar
  after a final (light-heavy, not a repeat) barline that is not the last
  bar. The ingest side's contract (`docs/front-matter.md`, not written when
  this was built) replaces the body of that function and nothing else.
- Bar ids are kept (`m-<part>-<bar>`), so the index and every marking's
  anchor mean the same under any combination; a test holds a marking to its
  bar across "run on" and "new page".
- Tested with a generated two-movement file and with files that have no
  title or movements. **No file from the front-matter ingest has been
  through it.**

### Where each heading is put *(the owner: "placement settings for the different text"; the way is mine)*

Per text (title, subtitle, composer, arranger, part, movement) three layered
settings: across the page (as printed, left, middle, right), line (as
printed, top, second), size (small 0.75, normal, large 1.3). Presets set all
eighteen at the level being changed.

- **Verovio cannot be asked for it.** Measured (`NOTES.md`): of a credit it
  reads `justify` and `valign` and nothing else; a size or a position in the
  file changes nothing. So with anything placed the head is laid out here
  (`viewer.head_rows`): Verovio is given as many one-line place-holders as
  the head is lines high, which holds the room open above the first system,
  and the texts are written into the head of the first page's picture
  (`viewer.set_head`) at positions worked out from where the place-holders
  came out. The stored file is not touched; the drawing is cached per
  arrangement like every other print option.
- With nothing placed nothing of this runs and the head is Verovio's own,
  as before. That is "as printed", and it is not the source's layout: the
  source's positions and sizes were never read.
- The head may hang 0.35 of a line into the white under it before another
  line is held open; a tall head moves the music down and can move bars to
  a later page. Bars keep their ids, so the index and the markings follow
  (tested on a 250-bar piece).
- The preview in the settings is the same layout in the browser
  (`prefs.headRows`), with the names of the texts and not the piece's own
  words: the settings screen for common has no piece. In the viewer the
  page itself is redrawn behind the panel.
- Not built: the tempo heading (it is a direction in the first bar, not a
  header text); a third line; a head on later pages or per movement; the
  real texts in the preview.

## The history *(the owner: "full undo history like in Umber"; the rules are mine)*

- **One history per piece**, shared by every device, each row saying its
  page; "This page" filters. Per page would have split "moved it to the next
  page" in two.
- A row (`annotation_actions`) names what it added and what it removed and
  is `done`, `undone` or `dropped`. Undo removes what it added and **puts
  back** what it removed under the same ids (`restore`, a new op; this
  replaces "a removed id is never used again": a removed marking is never
  *changed*, and may come back as it was). Redo is the reverse.
- Undo takes the newest done row **whoever made it**. *(my call, against
  the coordinator's suggestion of per-device undo)* One player, several
  devices, one list on screen: an undo that skipped rows shown above it
  would not be what the list says. It reverses only that row's own
  markings: one that is already gone, or already back, is left and counted
  ("1 marking was changed since and left alone").
- A new action drops the undone rows (state `dropped`, kept in the table,
  never listed). No action clears the history.
- Going to a row is the undos or redos between here and there, sent as one
  push. Cost: two ops and a state per row; 200 rows back is one request of
  about 600 small ops. Not measured beyond the walk's three rows.
- The newest 200 rows come with the piece, older ones by page of 200.
  Nothing is capped or pruned on the server.
- Offline, rows queue with the markings and get their place in the list
  when the server has them.
- Known limit: two devices undoing and redoing the same rows out of order
  while one is offline can leave a marking twice. Not handled.
- **The editor has no history panel.** Its undo is a stack of whole files in
  memory per session; a panel over it would be a second design. Left.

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

Five new tables (`annotations`, `annotation_ops`, `setlists`, then
`viewer_settings` and `annotation_actions`), `CREATE TABLE IF NOT EXISTS`, no column added to an
existing table, nothing existing rewritten. A test builds a database with
pieces in it the old way and starts the store over it twice.

## Verified, and not

Verified: 47 API tests (`tests/test_server_viewer.py`), 205 vitest tests in
the app altogether, and one walk in a real browser (Edge, `app/tools/view-walk.mjs`):
140 checks (settings at each level and cleared, each way of turning, a
dragged page, headings placed by a preset and by hand, the history gone back
three rows, reloaded, redone and cut short by a new action, a piece with no
reading) and 65 pictures, and five pictures of one head under five
arrangements (`app/tools/head-look.mjs`). The first
73 checks are at 1440 × 900 with a mouse and at 1200 × 1920 with touch events
and pen events sent through the browser's debugging interface, on made-up
pieces, and 45 pictures that were looked at, including a phone (390 × 844)
and a tablet lying down (1920 × 1200) in both themes. Turn times: `NOTES.md`.

Not verified: anything on a tablet, the Lenovo or the Samsung; a real pen
(pressure, lag, hover, the button); a real hand resting on glass; a real
Bluetooth pedal; a real scanned part with a real reading (the pieces were
generated MusicXML and drawn pages); Safari and Firefox; a score with several
parts or a piano staff on screen (the index is tested with two parts on the
server; no such piece was opened); a one-line staff on screen; the history
on two devices in two browsers at once (server and store tests only); a
file with real front matter; whether an animation is smooth on a tablet (the
times in `NOTES.md` are when it ends, not how it looks).
