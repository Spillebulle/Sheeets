# One screen for a piece, with three modes

2026-12-05. The owner's request, after using 0.6.2 on the tablet. It finishes
point 5 of `2026-12-03-full-editor-design.md` ("editing, proofreading and
doubts are the normal viewer with other tools"), which got the same picture
everywhere but kept four screens.

## Why

The owner, in their words: "we have too many screens and sub screens and
different views for pieces. The play screen, edit screen, doubts screen,
proofread screen etc." and "Find a nice balance and a way to merge all this
stuff for less clutter and fewer reloads and the same view everywhere".

Today a piece opens in four routes, each its own component that loads the
piece, its version and its pages again: `#/view/<id>` (`Viewer.svelte`, 1,700
lines), `#/edit/<id>` (`Editor.svelte`, 1,500), `#/review/<id>`
(`Review.svelte`) and `#/proof/<id>` (`Proofread.svelte`). `Modes.svelte`
switches between them with links, so every switch is a reload. "Correct this
bar" in the doubts and proofreading leaves for the editor and comes back.

## Goals

1. **One screen per piece with three modes: Play, Edit, Check.** Switching
   mode never reloads: the piece, the version, the drawn pages, the page
   shown, the zoom and the scroll place stay.
2. **Play and Edit are the same page.** Edit only lets taps write and select
   notes and shows the note tools; the owner: "the button just lets you start
   clicking to edit as it is now".
3. **Check is doubts and proofreading together.** The scan beside (or above)
   the music, and a sidebar on the right: the selected bar at the top with
   right / wrong / lacking and, where the bar has a doubt, the doubt's
   choices; a dividing line; the list of doubts below, as the doubts screen
   has it. Picking a doubt selects its bar, which then fills the top. A tap on
   any bar on the music or the scan selects it, as proofreading does now.
4. **Correcting a bar in Check edits in place**: Check with editing switched
   on, scan and sidebar still there, no trip to another screen.
5. **One icon, one meaning, across the whole app** (the owner: "When playing a
   piece, the pen is the drawing notation tool, but in the library the pen is
   to edit the piece"). The table below, used in the library, the piece
   screen, the review list and everywhere else.

6. **Edits save themselves, and Play shows them** (changed by the owner the
   same day, replacing a draft kept apart from the saved version: "please let
   play use the draft, then we don't need to worry about double drawing etc.
   and we can actually have the perfectly same visual in both modes without
   redrawing, and instead of saving I would just like auto save as I edit in
   the background. No manual save button necessary"). So:
   - **One drawing of the music**, the editor's live one, is what every mode
     shows. Switching mode never redraws it; Play shows exactly what Edit
     shows, edits included.
   - **Every edit is saved in the background**, with no Save button. Edits
     made close together are sent as one batch (a few seconds after the last
     press, and at once on changing mode, leaving the piece or the app going
     to the background), each batch a new version as saves are now, older
     versions kept. Offline, batches wait on the device and are sent when the
     server can be reached; nothing is lost by closing the app.
   - **Something small shows the state** ("Saved", "Saving", "Not sent yet:
     no connection"), never in the way of playing.
   - The history lists each batch with its operations in words, so every
     edit is in it even though versions are made per batch.
7. **A history of everything done to a piece.** The owner: "a clear audit
   log somewhere for every edit done to a piece, this should include doubt
   selections, proofread changes, drawings added, edits made, everything".
   See "The history" below.
8. **Speed is a requirement, not a nicety** (the owner: "Performance is very
   important to me"). Changing mode is instant: no fetch, no redraw of the
   music, the frame of the press. Play's page turns are no slower than now.
   Measured, not assumed (see "What has to be checked").

## Non-goals

- No change to how a page is laid out (`viewer.Print`, `one_page`), to the
  edit operations, to doubts' data or to feedback's data. Play's pages come
  from the same live drawing as Edit's instead of the server's stored
  pictures; the server API changes only where a route needs a field it lacks.
- No new features in any mode. What each mode can do now, it can still do.

## Anti-goals

- **Play must not get worse on the stand.** Page turns at the same speed,
  the screens before and after still drawn and waiting, markings, offline
  pages, half-page turns, the set list card, full screen, all as now. A
  musician plays from it; a regression here is worse than no merge.
- No edit may be lost: one not yet sent survives switching mode, closing the
  app, losing the network and restarting the device.
- No second drawing of the music kept beside the first "for now". A drawing
  kept on the device to show at once next time is the same drawing stored,
  not a second one.

## The history

One list per piece, newest first, opened from the piece screen (a History
button in Check's sidebar, and in the "More" menu in every mode). Each entry:
when, which device, what kind, and one line in words ("Bar 509: answered
wrong", "Saved 3 changes in bars 496-497 as a new version", "Took the second
reading's bar 554", "Drew 2 pen lines on page 4", "Marked bars 1-40
proofread", "Read the scan again"). An entry that made a version opens that
version; a filter by kind (edits, doubts, proofreading, drawings, reading).

- **Append only.** Today a doubt answer overwrites the last
  (`doubt_reviews`, one row per doubt) and proofreading notes are not
  logged per change. A new server table of events, one row per thing done,
  never updated or deleted, written by the same requests that do the thing
  (versions made by a reading, a save, a doubt's choice taken or a bar put
  in; doubt answers set or changed; proofreading marks, remarks and stretches
  marked done; markings added, changed or removed, which `annotation_actions`
  already records and may simply be read from; rename, details, delete of a
  version, a re-read asked for, sending to the developers).
- **Saved edits name what they did.** A saved version's entry lists its
  operations in words (the editor's "Changes" panel already has this wording).
  Edits not yet sent are shown at the top as "Not sent yet: N changes", not
  as history.
- **What happened before this exists** is filled in once from what the
  server has: versions and their provenance, current doubt answers (marked
  as "answer as it stands"; earlier answers are lost), markings history.
- Works for a piece with years of entries: paged from the server, not loaded
  whole.

## Two names, everywhere

The owner: "add common naming for the original file, and the ingested read
file? Just decide on naming and make it global everywhere, doubts, buttons
etc." Decided (Claude's call):

- **Original**: what the owner uploaded, PDF, scan or photo. Replaces "scan",
  "the page", "the PDF", "the uploaded file" in anything shown.
- **Reading**: what Sheeets read from it, the music played, edited and
  checked. Replaces "the file", "the transcription", "the result" in
  anything shown. Edits make new versions of the reading.

Examples: "Read the original again", "The reading has 4 doubts", "Bar 509:
the reading has E sharp, the original prints E", Check shows the original
beside the reading. Every label, button, tooltip, notice and empty state in
the app, and every doubt text the server writes (`detail`, suggestions'
words, the review order's wording) is put in these words; tests that pin
the old strings change with them. Internal names in code (`scan`, `musicxml`,
`file`) stay. The two words and their examples go into the project
`CLAUDE.md` beside the icon table.

## The tablet, and what Umber learnt on it

The owner plays from a Lenovo Tab M11: Mali-G52 MC2 graphics, 1920 x 1200 at
90 Hz, 8 GB of memory by its browser's report, Android's WebView. Umber (the owner's painting
app, `C:/Users/spill/Code/Umber`, `docs/perf/tablet-plan.md` and
`tablet-frame-loop.md`) was made fast on the same tablet in December 2026, and
three of its findings bind this work:

- **Estimates from a fast PC were five to ten times wrong about the graphics
  chip** and about right about the processor. Slowing the processor six times
  in Chromium, as the editor's speed work did, says nothing about how long
  the tablet takes to paint and composite a page. So the decisive figures are
  measured **on the tablet**: a measuring page in the app (Settings), which
  times mode switches, page turns, a written note appearing, undo and pinch
  on the device, can switch one thing off at a time, and shows the results
  to send. The owner runs it; nobody here has the tablet or a cable.
- **A kept picture beat drawing again.** Umber went from 6 to 90 frames a
  second by keeping one flattened picture and redrawing only where something
  changed. Here: a page is turned, zoomed and pinched as a kept picture
  (transformed, not laid out again), and an edit redraws only its page.
- **Frames queued behind each other add delay.** Draw on the display's tick
  with the newest finger position (`requestAnimationFrame`, coalesced pointer
  events), never one frame per event.

And memory: 8 GB shared with the system means every page kept drawn has to be
counted. Pages kept ready are the page shown and the ones a turn can reach,
not the whole piece.

## Icons

One meaning each, Lucide only. The plain pencil (`Pencil`) is used nowhere.

| Meaning | Icon |
|---|---|
| Play mode; open on the stand | `BookOpen` |
| Edit mode; edit the piece (library too) | `FileMusic` |
| Check mode; doubts; review | `ListChecks` |
| Draw on the page (the marking pen) | `PenLine` (highlighter, eraser, text, stamps as now) |
| Write notes (Edit's Write) | `Music2` |
| Select (Edit's Select) | `MousePointer2` |
| Select a marking (Play's drawing tools) | `Hand`, as now |
| Zoom | `ZoomIn` / `ZoomOut` everywhere (Plus/Minus stay only for sizes, as stamp size) |
| Back / close | `ArrowLeft` |
| Previous / next page | `ChevronLeft` / `ChevronRight` |

The builder lists every icon in use with its meaning, settles any other
double meaning the same way, and writes the final table into `app/CLAUDE.md`
(or the project `CLAUDE.md` if the app has none) so it stays one meaning each.

## Approaches considered

1. **One page component for every mode (chosen).** One route, one component
   owning the piece, version, pages and place; the modes switch tools, input
   and side panels around that one page. Biggest rebuild (Viewer and Editor
   are about 3,200 lines together), but it is what was asked for: no reload,
   same view, one place to fix things.
2. **Keep the four components, mount them in one shell, hide and show.**
   Quick, but the music would still be drawn by two components that can lay
   it out differently, every fix made twice, and memory doubled on the tablet.
   It hides the clutter instead of removing it. Rejected by the owner's
   choice of option 1.

## The shape (the builder's to refine)

- Route `#/piece/<id>/<mode>`, mode `play`, `edit` or `check` (default
  `play`); the mode is in the address so back and a link land in it, but
  changing it replaces the address without remounting (`{#key}` on the piece
  id only). Old routes `#/view/<id>`, `#/edit/<id>[/<doubt>]`,
  `#/review/<id>`, `#/proof/<id>` redirect to the new one (keep a doubt
  index: `#/piece/<id>/check/<doubt>`), so links, bookmarks and the app's
  saved places keep working.
- **The one page is the editor's live drawing** (`Sheet`, drawn on the device
  by the desk worker, or by the server where the device cannot). Play's
  stored pictures (`PageLayer`, `pages.ts`) go. What Play keeps is its
  behaviour: the page shown and the pages a turn reaches drawn and waiting,
  two pages side by side, half-page turns, set list cards, full screen,
  markings over the page. Opening a piece shows at once the drawing of its
  current state kept on the device from last time (the same drawing, stored,
  keyed by the file and the print settings), and offline it is drawn on the
  device. The page must not flash, jump or relayout when the mode changes.
- Check's sidebar is today's `BarFeedback` (top) and `EditorDoubts` /
  `DoubtRow` / `DoubtChoices` (list), joined. On a tablet upright, the
  sidebar becomes a panel under the music as Proofread does now; the builder
  picks the layout for phone width.
- The review *list of pieces* (`#/review` with no piece, the Review
  destination) stays a list; choosing a piece opens `#/piece/<id>/check`.
  Re-reading, "check more thoroughly" and deleting move to the piece screen's
  "More" menu, which the editor already has.
- `Modes.svelte` becomes buttons that change mode in place, labelled Play,
  Edit, Check with their icons; Check is shown only for a piece read from a
  scan, as Doubts and Proofread are now.

## What has to be checked

- Every vitest and Python test still passes; the touch and entry walks
  (`app/tools/touch-walk.mjs`, `entry-walk.mjs`) pass against the new route.
- A walk that switches Play → Edit → Check → Play on one piece and asserts
  the pages were not fetched or drawn again, the page and zoom stayed, and an
  unsaved edit survived.
- Page-turn timing in Play measured before and after, at 6x CPU slow-down,
  800 x 1280, as the editor's speed was (`NOTES.md`, the 2026-12-05 editor
  section): no worse.
- Screenshots of all three modes, dark and light, 390, 800 x 1280 upright and
  lying down, 1440 (`app/tools/shots.mjs`), looked at.
- Offline: a piece opened before plays with the network off, as now.
- An edit survives: edit with the network off, switch to Play (the edit
  shows), close and reopen the app, turn the network on: it is sent and in
  the history. No Save button anywhere.
- On the tablet, through the measuring page: mode switch, page turn, a
  written note appearing, undo, pinch. The owner sends the figures; the
  release waits for them.
- The history: each kind of thing done appears once, in order, with the
  right words; a changed doubt answer shows both answers.

## Decided after the builder check (Claude's calls, the owner may overrule)

- **Edit and Check show one page in a scroll box**, as the editor does now.
  Play's two-page, half-turn, fit-width and scan-as-page layouts stay Play's;
  going from such a layout into Edit or Check changes to one page once, at the
  page and bar that was shown, and going back restores Play's layout and
  place. Entering Edit does not open multi-bar rests (that would redraw);
  a multi-bar rest opens when a note is written into it.
  No mode learns the others' layouts.
- **Markings show in Play only.** Edit and Check are about the music, and an
  edit can move the bars a marking is anchored to.
- **Set lists use the same piece screen.** The set-list player becomes the
  piece screen holding a list of entries; Edit and Check on an entry switch in
  place and keep the set list. No second page component survives.
- **Check's editing is a switch inside Check** (the address stays `check`):
  it turns on Edit's tools under the music while the scan and the sidebar
  stay. Edit mode itself has only the music and the note tools; its Scan,
  Bar and Doubts panels move to Check. Its Piece and Changes panels stay.
- **Taking a doubt's choice** first sends any edits not yet sent and then
  makes its version on top of them; offline it waits with the edits.
- **Another device saved in the meantime**: the edits not yet sent are put on
  top of the newer version when they still apply, and said in the history;
  where they no longer apply they are kept and the owner is asked.

## Left to the builder

The component split, which page component survives, state ownership,
keyboard shortcuts for the modes, how the sidebar collapses on a phone, and
the order of the work. Released as one version when the whole merge works on
the tablet; if it has to ship in steps, Play + Edit first, then Check.
