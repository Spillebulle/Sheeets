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

6. **Edits are a draft until saved, and the draft is never lost.** The
   owner: "Editing should make a draft, if I change back to play it should
   show the currently saved version. If I then close the app, open the app,
   go back to play, then go to edit, it should pick back up on the draft
   where I left off (maybe with a little something showing that it picked
   back up a draft)". So: Play and Check always show the saved version; the
   draft is kept on the device (it already is, per version, in
   `localStorage`) across mode switches, closing the app and restarting the
   device; entering Edit on a piece with a draft opens the draft and says so
   in a small notice ("Your unsaved changes from <time> are back", with
   Discard). Save stays a button.
7. **A history of everything done to a piece.** The owner: "a clear audit
   log somewhere for every edit done to a piece, this should include doubt
   selections, proofread changes, drawings added, edits made, everything".
   See "The history" below.
8. **Speed is a requirement, not a nicety** (the owner: "Performance is very
   important to me"). Changing mode is instant: no fetch, no redraw of the
   music, the frame of the press. Play's page turns are no slower than now.
   Measured, not assumed (see "What has to be checked").

## Non-goals

- No change to how pages are drawn (`viewer.Print`, `one_page`, the desk
  worker), to the edit operations, to doubts' data, to feedback's data or to
  the server API, except where a route needs a field it lacks.
- No new features in any mode. What each mode can do now, it can still do.
- Set lists keep their own player route (`#/play/<setlist>`); only a single
  piece's screens are merged. A piece opened from a set list plays as now.

## Anti-goals

- **Play must not get worse on the stand.** Page turns at the same speed,
  the screens before and after still drawn and waiting, markings, offline
  pages, half-page turns, the set list card, full screen, all as now. A
  musician plays from it; a regression here is worse than no merge.
- No mode may lose work: unsaved edits survive switching to Play or Check and
  back, and leaving the piece with unsaved edits asks, as the editor does now.
- No second drawing of the music kept beside the first "for now".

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
  An unsaved draft is shown at the top as "Unsaved draft on this device: N
  changes", not as history.
- **What happened before this exists** is filled in once from what the
  server has: versions and their provenance, current doubt answers (marked
  as "answer as it stands"; earlier answers are lost), markings history.
- Works for a piece with years of entries: paged from the server, not loaded
  whole.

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
- The Viewer's page (`PageLayer`, `pages.ts`, offline pictures) and the
  Editor's `Sheet` already draw the same picture (`viewer.Print`). The builder
  decides which becomes the one page, or how one hands over to the other
  without a visible change; whatever it is, the page must not flash, jump or
  relayout when the mode changes. Play's speed and offline behaviour decide
  any conflict.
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
- A draft survives: edit, switch to Play (the saved version shows), reload
  the app, go to Edit: the draft is back with its notice.
- The history: each kind of thing done appears once, in order, with the
  right words; a changed doubt answer shows both answers.

## Decided after the builder check (Claude's calls, the owner may overrule)

- **Edit and Check show one page in a scroll box**, as the editor does now.
  Play's two-page, half-turn, fit-width and scan-as-page layouts stay Play's;
  going from such a layout into Edit or Check changes to one page once, at the
  page and bar that was shown, and going back restores Play's layout and
  place. The editor's multi-bar rests opened for writing stay as they are.
  No mode learns the others' layouts.
- **Markings show in Play only.** Edit and Check are about the music; the
  markings are anchored to the saved version and are left out there rather
  than mapped through a draft.
- **Set lists use the same piece screen.** The set-list player becomes the
  piece screen holding a list of entries; Edit and Check on an entry switch in
  place and keep the set list. No second page component survives.
- **Check's editing is a switch inside Check** (the address stays `check`):
  it turns on Edit's tools under the music while the scan and the sidebar
  stay. Edit mode itself has only the music and the note tools; its Scan,
  Bar and Doubts panels move to Check. Its Piece and Changes panels stay.
- **Taking a doubt's choice with a draft open** is refused with "Save or
  discard your changes first" and both buttons beside it: taking a choice
  makes a new version, and the draft belongs to the old one.

## Left to the builder

The component split, which page component survives, state ownership,
keyboard shortcuts for the modes, how the sidebar collapses on a phone, and
the order of the work. Released as one version when the whole merge works on
the tablet; if it has to ship in steps, Play + Edit first, then Check.
