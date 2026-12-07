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
| the sliders | the viewer's settings, for everything, for this set list or for this piece (see "Settings") |
| the headphones | listen to it (see "Listening") |
| the pencil | write on the page |
| the square | full screen |

A piece with doubts still open says so in the bar, and their bars are marked
on the engraving until "Mark doubtful bars" is turned off.

The device remembers, per piece: which of the two was showing, the page (by
its first bar, so it survives a change of print size), and which layers were
hidden. The screen is kept awake while the viewer is open where the browser
has the Wake Lock API (and "Keep the screen awake" is on); the settings panel
says whether it is.

**A piece that has not been read** (uploaded, no reading yet, or a reading
that failed) is in the Library with **Open** all the same. It opens on its
scan, takes markings there and can be put in a set list: the page to play
from when nothing else is ready. When its reading arrives while it is open,
"Engraved" becomes available the next time the bar is shown, the tab is seen
again or the network comes back; there is no timer, so not at the very moment.

## Turning

- **Tap** the left third to go back, the right third to go on. Settings can
  make that the whole right half (left edge back), or the bottom third (the
  left side above it back), or turn taps off.
- **Swipe** left to go on, right to go back; or turn swipes off. With the
  sliding animation chosen the page follows the finger and settles when it is
  let go: past a quarter of the width, or a quick flick, it turns; otherwise it
  goes back.
- **Keys**, which is what a Bluetooth pedal sends: PageDown, →, ↓, Space,
  Enter go on; PageUp, ←, ↑, Shift+Space, Backspace go back; Home and End;
  Escape closes.
- **Two pages** side by side whenever the screen is wider than tall (turn it
  off in the settings). Pages pair 1–2, 3–4. "One page of two" turns a spread
  by one page: the right page moves to the left.
- **Page width** makes the page as wide as the screen; a turn then moves down
  a screenful, and to the next page at the bottom.
- **Part of a page** (one whole page at a time): the first turn lays the top
  of the next page over the top of this one, the second shows all of it. How
  much is laid over is a setting, 30% to 70% of the page, 50% as it comes.
  The percentage is where the cut is aimed; on the engraving the cut then
  moves to the nearest gap between two lines of music of both pages, no
  further than 12% of the page away, and stays exactly at the percentage if
  there is no such gap. "Cut exactly here" turns the moving off. On a scan
  nothing is known about where the lines are, and the cut is always exact.
  While the amount is being changed the cut is drawn across the page.
- **How a turn is shown**: at once (as it comes), sliding, or fading. Either
  animation takes about a sixth of a second; the page turned to is drawn
  before the turn either way, and a second turn does not wait for the first
  to finish moving. A device set to reduce motion shows every turn at once.
- **Paper shape** (the engraving only): as it comes 10:16. 10:16, 9:16, 3:4,
  A4, Letter and 16:10 lying down are the same paper, and so the same pages,
  on every device, whichever way it is held. **Each device's own screen** is
  that tablet's whole screen held upright, and A4 on a computer. **Dynamic**
  lays the pages out again for the space there is, also when the device is
  turned.
- **Print size** (the engraving only): Normal or Large (notes 1.4 times the
  size, fewer bars on a page).

## Listening

The headphones play the piece from the first bar of the page shown. The bar
that sounds is marked, and the page turns when the music gets there. A tap on
a bar goes on from there, so while you listen a tap does not turn the page; a
swipe, a key or a pedal does. The tempo in beats a minute, a click on every beat and, in
a score, which instruments sound are beside the button. They fold away to a
corner with the first turn; the sliders bring them back. It always follows the
engraving: from the scan it changes to it.

What is heard, and with which sounds: `docs/editor.md`, "Listening". The app
has the recordings in it and what to play of every piece, so it needs no
network.

## Settings

Every viewer setting has three levels, and **the most specific one that is
set wins: this piece, then the set list it is being played from, then
common.** A level only holds what was set there; everything else follows the
level below. They are kept on the server, so every device signed in has the
same.

- **Common**: Settings, the Viewer tab.
- **A set list**: "Viewer settings" on the set list's page.
- **A piece**: the sliders on its row in the Library.
- All three from inside the viewer: the sliders in the bar, then Common /
  This set list / This piece.

Every row says in words where its value comes from. At common: "Chosen"
(set there) or "Built-in" (never set). At a set list: "Set for this set
list" or "From common". At a piece: "Set for this piece", "From the set list"
(while it is played in one) or "From common". A value set at a set list or a
piece has an inherit button that names where the value will come from
instead ("Inherit from common", "Inherit from the set list"), and the level
as a whole has "Inherit all from ..." once it sets two or more. Where a more
specific level hides what is being set, the row says so ("Not in force now:
this piece has its own."). There is no button that puts a common setting
back to the built-in value: a common setting stays as it was chosen.

The groups are in four tabs, one shown at a time, so it is clear which
section is open: **Layout** (Layout, Paper and colours), **Turning**
(Turning the page, Pedal and keys), **The reading** (Headings, Words beside
the music, Rests and movements) and **On the stand**. Four, not eight,
because the same settings are the sheet over the music, about 380 px wide,
and four short tabs fit one line there at every size; eight would wrap or
scroll. The tab is remembered on the device (`sheeets.prefs.tab`, one for
the Settings page, the set list's and piece's pages and the sheet). A tab
holding something set at the level shown has the same small dot as a row
set there. The level's own line ("2 settings set for this piece", Inherit
all) is above the tabs, and it and the tabs stay in sight while the rows
scroll. The Settings page itself has four tabs: Viewer, This device (theme,
full screen, keeping the library, the server, measuring), Signed in
(devices, feedback tokens) and About; a column beside the page where it is
at least 860 px wide, a line above it where it is not.

| tab | group | settings |
|---|---|---|
| Layout | Layout | what a piece opens on (as last time, the reading, the original); two pages when lying down; fit; paper shape; print size; margin |
| Turning | Turning the page | turned by tap, drag or both; where a tap turns; a screenful, part of a page or one page of two; how much of the page a part turn lays over, and whether the cut moves to a gap; at once, sliding or fading |
| Turning | Pedal and keys | which keys turn (all, Page Up and Down, left and right, up and down, Space and Backspace); the two keys swapped |
| Layout | Paper and colours | paper (white, warm, night); round the paper (the app's, black, the paper's colour, a chosen colour) |
| The reading | Headings | a preview of the first page's head, three arrangements to start from, then for one of title, subtitle, composer, arranger, instrument and movement titles at a time: shown or hidden; left, middle or right; top line or second line; small, normal or large; or "as printed". Several instruments on one line or one on each line, with the instrument |
| The reading | Words beside the music | tempos, how to play, changes of instrument: each shown or left off; the last two as the piece has them, all above the staff or all below |
| The reading | Rests and movements | empty bars as in the piece or joined in one multi-bar rest; a multi-bar rest as a bar with its number or as rest signs; each movement on a new page, run on, or as the file has it |
| On the stand | On the stand | doubtful bars marked; the card between two pieces of a set list; screen kept awake |

A setting that is yes or no is a toggle; one with a few short values is a
segmented control; the paper shape and the keys are lists. Every toggle is
`components/Toggle.svelte` and every segmented control is sized by one rule
in `styles/app.css` (house style 7.8 and 7.9): as tall as a button, 32 px
with a pointer and 38 on a touch screen, the toggle's pill 40 by 22. A page
sets only how the segments share the width; the viewer's bar alone has
bigger ones (`.seg.big`).

Kept on the device and not on the server, because they are about the hand
and the screen in front of it: whether a finger may draw, the pen's colour
and width, the highlighter's colour, the stamp in hand, its size and the
last eight used, the layer written on. Per piece per device as before: the
page, engraving or scan, hidden layers.

Not built: cropping a page. The settings a device had chosen before this
(one or two pages, fit, paper) are not carried over; they start as built in.

**Where the headings are put.** A small picture of the head of the first
page shows the arrangement at the level being changed; tap a text in it (or
its name underneath) and set where it goes across the page, which line it is
on and its size. Two texts at the same place on a line go under each other.
Three arrangements to start from: **Classic** (title in the middle; under it
the instrument left and the composer right), **Compact** (everything small on
one line, to leave the height to the music) and **As printed**. A preset
sets all eighteen settings at that level, so "As printed" on one piece wins
over a common Classic.

"As printed" means the engraver's own reading of the file, which is all the
viewer did before: it takes left, middle or right from the file and nothing
else, so a file that does not say draws every heading at the left, one under
the other. As soon as one text is placed, the whole head is laid out by the
viewer and the texts left "as printed" take the usual places (title in the
middle of the top line; subtitle under it; composer and arranger right,
instrument left). Placing the instrument on a piece with no instrument
heading prints the part's name there. The tempo marking is notation, not a
heading, and is not placed. Only the first page has a head; a movement title
is placed only where it is in the head of the first page.

**Words beside the music.** What is a tempo, how to play or a change of
instrument is what the reading wrote on it (`docs/staff-text.md`). Words an
engine read off a picture, and a file from another program, do not say: there
a metronome mark is a tempo and every other word is how to play. Rehearsal
letters, dynamics, D.C., D.S., Fine and Coda are never left off. "Below the
staff" moves the words and nothing else; a tempo stays above.

"Printed round the music" changes the picture and not the file. A file with
no composer or movements is drawn as before whatever is chosen.

**The part's name is printed once.** A part's file carries its instrument
both as a heading and as the name of its one staff, and an engraver draws
both. Where a file of one part has its name as a heading of the first page
(or the name is placed as one), the label beside the first staff is not
drawn, and hiding the part's name hides it altogether. A file of several
parts keeps every label. Where the head's texts would run through each other
(nothing in it wraps) the title gets a line to itself.

**A page always has a title.** Where the file states none (a title drawn as
artwork is not read, and is not written), the page is drawn under the
piece's name in the Library. That is the picture only: the file still has no
title, a download has none, and the reading's offer of what it made of the
page's title stays open. Renaming the piece draws it under the new name;
"title" off leaves it off.

What stands over a multi-bar rest (a tempo, a rehearsal letter, a movement's
heading) is drawn: the engraver skipped it until the file was handed to it
with the rest said last (`render.rests_last`).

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
only the pen draws. "A finger may draw" in the tray's settings turns finger
drawing off altogether.

**Layers.** Three, the same on every device: My markings, From the conductor,
Practice. New markings go on the one chosen; each can be hidden. "Clear this
page" removes what is shown on the page (undo brings it back).

**History.** Everything done to a piece's markings is one list, kept with
the piece on the server: "Pen stroke", "Stamp: accent", "Moved crescendo",
"Erased 3 markings", "Cleared page 4", each with its page, the newest at the
bottom. The clock in the tray opens it.

- Undo and redo (the arrows, Ctrl+Z, Ctrl+Shift+Z or Ctrl+Y) walk that list.
- Tapping a row goes back to the page as it was just after it. The rows below
  turn grey and can be done again, one by one or by tapping one of them,
  until something new is done; then they are gone from the list (the server
  keeps them, marked dropped).
- It survives a reload and is the same on another device: there is **one
  history per piece**, not one per device. Undo takes back the newest row
  whoever made it, and only what that row itself did. If a marking of that
  row was changed since by something else, that part is left alone and the
  viewer says how many were.
- "This page" lists only the rows about the page on the stand.
- Nothing clears it. Clearing a page, moving a marking to another layer and
  removing a marking with no bar are rows like any other.
- The newest 200 rows come with the piece; "Earlier" fetches 200 more.

Known limit: a row whose marking was moved on another device and then redone
after an undo of both, out of order, can leave two copies; the list is meant
to be walked in order. The editor has no such list (its own undo is
separate).

### What happens to markings

- They are kept on the server, per piece, and are **never written into the
  MusicXML**. A download of the piece does not carry them.
- A marking is only ever added, removed or put back as it was. Moving one
  removes it and adds another; undoing the move puts the first back under its
  own id. Removed markings stay in the database (`annotations.removed = 1`).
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
piece's title and note, then its first page (the set list's setting "the card
between pieces" leaves it out). Turning back goes the same way.

## Without a network

Covered: once a piece or a set list is open, every page of it is fetched in
the background, and pages already fetched turn with no network. Markings
drawn meanwhile wait and are sent later. Going back into a piece that was
open earlier in the same tab works from what the tab remembers.

In a browser that is all: starting or reloading the page needs the server, and
so do a piece never opened in this tab, a print size or a shape of screen not
shown before, and changes to a set list. The app keeps the whole library and
does all of these (`docs/apps.md`, "The copy on the device").

## For developers

| | |
|---|---|
| routes | `GET /api/versions/{id}/view/{profile}` (the index: pages, every bar's box, printed numbers; `?hide=title,composer…&movements=source\|page\|run`), `&head=title.l.1.l,composer.r.2.n` (kind, then left/centre/right or p, line 1/2 or p, size s/n/l), `{profile}` is `page`, `large`, `wide` or a screen's own shape, `s2100x3350` (the width is the print size, the height in steps of 50), `&texts=above\|below`, `&instruments=lines` (a player's several under each other; the interface's default, and not the address's), `hide` also taking `tempo`, `expression`, `instrument`, `…/view/{profile}/{page}.svg`, `GET`/`POST /api/pieces/{id}/annotations` (`history=<cursor>` asks for the rows too), `GET /api/pieces/{id}/history?before=<seq>`, `GET /api/viewer-settings`, `PUT /api/viewer-settings/common\|setlist/{id}\|piece/{id}` (the whole level each time; empty removes it), `/api/setlists…` (`src/sheeets/server/viewer.py`) |
| tables | `annotations`, `annotation_ops`, `annotation_actions`, `setlists`, `viewer_settings`: new tables only, made with `CREATE TABLE IF NOT EXISTS` |
| logic | `app/src/lib/`: `marks.ts` (anchors, the part-turn cut), `ink.ts`, `stamps.ts` + `glyphs.ts`, `markstore.ts` (queue, history), `history.ts` (rows, undo, jump), `prefs.ts` (the settings and their three levels), `prefstore.ts`, `viewer.ts` (turns, keys, zones), `pages.ts`, `setlists.ts` |
| a new setting | one line in `CHOICES` in `prefs.ts` and one in `SETTINGS` in `viewer.py` (a test holds the two lists to each other), a row in `ViewerPrefs.svelte` and its key in its group in `GROUP_KEYS` (`lib/tabs.ts`; `tabs.test.ts` fails on a setting in no tab) |
| movements | `viewer.movement_starts(tree)` is the one place that says where a movement begins; see the design note |
| screens | `routes/Viewer.svelte`, `routes/Setlists.svelte`, `routes/Settings.svelte`, `components/viewer/` |
| a new stamp | one line in `STAMPS` in `stamps.ts`; for a new music glyph, its SMuFL code in `app/tools/glyphs.py` first |
| look at it | `node tools/view-walk.mjs <url> <token-file> <out> <piece> <piece-with-scan> <setlist>` `[<worker-token-file> <scan.pdf> <reading.musicxml>]` (140 checks and 65 pictures with the last three, which walk a piece that is not read yet; it writes markings and settings and saves an edit, so a local server) |
| look at a head | `node tools/head-look.mjs <url> <token-file> <out> <piece>`: the first page's head under five arrangements |
| measure it | `node tools/turn-latency.mjs <url> <token-file> <piece> [<piece-with-scan>] [animations]` |
