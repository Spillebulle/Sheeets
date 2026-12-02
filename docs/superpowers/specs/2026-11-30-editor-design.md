# Library, editor and note entry — design

Written 2026-11-30 by Claude while the owner was away. Nothing here was
approved; every decision is marked *(my call)* with its reason and can be
overruled. Where something was measured the number is given. It continues
`2026-11-10-apps-design.md` (Library is its milestone 2, the editor its
milestone 7).

## Why now, and what decides the trade-offs

The owner is about to hand-correct real percussion parts to make answer keys
and wants to do it in Sheeets. So the test of every choice below is one
sentence: **open a piece from the library, see the scan beside the reading,
fix the wrong bars, save the result as a new version.** Drum kit, snare
(one-line staves too), timpani and mallets first; a touch tablet (Lenovo Tab
M11) and a desktop browser.

"Ingest as is" carries over unchanged: the file changes only on a person's
action, and nothing is corrected for them.

## The editing model

**An edit is a list of small operations, replayed on the server over the
version being edited.** *(my call)*

- The editor holds the list. Each press adds a step (one operation, or one
  per bar when a selection reaches over a barline). Undo and redo are the
  list one step shorter or longer. The list is also kept in the browser's
  storage per version, so closing the tab loses nothing.
- `POST /api/versions/{id}/edit/preview` replays the list over the stored
  MusicXML and returns one page drawn by Verovio, the bars on that page as
  data, and every bar that does not add up. Nothing is stored.
- `POST /api/versions/{id}/edits` replays it once more and stores a **new
  immutable version** whose `parent_id` is the version edited. The old
  version is untouched. The new one becomes the piece's current version.
- What an operation does to a file is `src/sheeets/edits.py`: pure functions
  over a tree, like `decisions.py` and `reconcile.py`. The server module
  (`server/editing.py`) is wiring.

Why server-side and not Verovio's WebAssembly build in the browser:

- **Measured:** replaying and drawing the 61-bar engraved drum-kit part
  (two pages, 775 notes) takes about **130 ms** on this PC (toolkit 44 ms,
  load 38 ms, render 88 ms the first time; less after, since the last 24
  replayed lists are kept in memory and one more edit applies one operation
  to a copy). One edit is one round trip and feels immediate on localhost.
- The edit logic then exists once, in Python, beside the code that scores
  readings (`notes.py`), and is tested without a browser.
- The tablet never lays out music (the first design's rule for the viewer).
- **Not measured, and the first design asks for it:** Verovio WASM on the
  M11, and the round trip over LTE to the deployed server. I had no tablet.
  The preview sends one page of SVG (about 220 KB for a dense kit page,
  uncompressed), which is the cost to watch on a slow link. If it is too
  slow there, the same operations can be replayed client-side later without
  changing the stored format; that is why the operation list, not a diff, is
  the unit.

Because Verovio keeps an `id` it finds on a MusicXML measure or note
(measured: it does, for `note`, `rest` and whole-bar rests), the server draws
a copy of the file with ids that say where each thing is: `m-<part>-<bar>`
and `n-<part>-<bar>-<note>`, all counted from 0 in file order. A tap is
resolved to those. The stored file never carries them.

### The operations

Named by (part id, index of the `<measure>`, indices among its `<note>`
elements) in the file **as it stands when the operation runs**.

| op | what it does |
|---|---|
| `move`, `pitch` | staff position by steps, or by name. A percussion note moves where it is drawn; a moved note leaves its accidental behind. |
| `duration` | type and dots; a chord changes as one; a whole-bar rest given a length becomes an ordinary rest. |
| `rest`, `note` | note (or whole chord) to rest and back. A new note is unpitched under a percussion clef, and takes the key signature otherwise. |
| `head` | normal, x, circle-x, cross, triangle, inverted triangle, diamond, slash, square, none. |
| `tie` | to the same note straight after in the same voice, over a barline too. Refused where there is none. |
| `tuplet` | the selected notes as N in the time of M (3:2, 5:4, 6:4, 7:4, 2:3 by default), or plain again. |
| `tremolo` | 0 to 4 strokes on the stem (a roll), as `notes._roll` reads them. |
| `accidental` | pitched notes only. |
| `fermata` | `notes`, `on`: over the notes or rests, or none. One chord has one. (2026-12-02) |
| `text` | words beside the staff or a rehearsal mark, in one line: written (`text`, `kind`, `placement`, and `note` to stand at a note), or named by its place among the bar's texts (`index`) and changed, moved to a bar (`to`) or taken out (`remove`). `docs/staff-text.md`, section 3. (2026-12-02) |
| `insert`, `delete` | a note or rest after another (or first in the bar), or into a chord; deletion removes, it does not leave a rest. |
| `insert-bar`, `delete-bar`, `duplicate-bar` | in **every part** at that place; later bar numbers move by one as far as they followed on. |
| `time`, `clef`, `key` | stated at a bar. |

Decisions inside those, each *(my call)*:

- **A bar that does not add up is allowed and flagged, never repaired.** A
  shorter note leaves the bar short; nothing pads it. A longer one leaves it
  long; nothing is trimmed. The preview marks such bars (dashed, caution
  colour), the bar panel says "holds 3½ of 4 quarter notes", and on save each
  edited bar that does not add up is listed as a `bar-length` doubt on the
  new version (marked `"from": "edit"`), settled by a later save in which it
  adds up. A short second voice beside a full first one is how engines write
  voices and is reported, not flagged.
- **Delete removes; `0` makes a rest.** Notation programs turn a deleted note
  into a rest. Here the commonest correction is a note the engine invented,
  and that bar is too long until the note is gone, so the two are separate.
- **Beams of an edited voice are redrawn by the beat** when its rhythm
  changes (duration, rest, insert, delete, tuplet), and only then. Stale
  beams drew a quarter note with a beam. It is presentation, it is done only
  in a bar a person changed, and it is the one thing an edit does that the
  person did not literally ask for; so it is said here.
- **Divisions are restated when a new length needs it** (a 32nd in a file
  counting in sixteenths), exactly, by a whole multiplier, for that part.
- **A clef written at a bar keeps every note on the line it is printed on**
  (the engine read positions and named them under the wrong clef), as far as
  the staff's next clef. `keep: "pitches"` is the other choice. To or from a
  percussion clef the notes become unpitched or pitched where they sit.
- **A key written at a bar respells notes that have no accidental of their
  own**, as `frame.keys_as_printed` does, as far as the next key.
  `respell: false` leaves every note alone.
- **A time signature changes no note.** Bars that no longer fit are flagged.
  A whole-bar rest's written length follows, because it has no content
  beyond "the whole bar".
- **Bar operations act on all parts**, because a partwise file whose parts
  hold different numbers of bars stops lining up. Refused where the parts
  already differ.
- **A saved edit becomes the current version.** The first design said a new
  version never replaces the current one by itself; the `take` route already
  does, and a person who presses Save expects to see what they saved. The
  Library has "Make current" on every version to go back.

### What is kept with an edited version

`edits.json`, a file beside the version (`GET /api/versions/{id}/edits`):

```json
{"format": 1, "parent": "<version id>",
 "ops":  [{"op": "move", "part": "P1", "measure": 3, "notes": [0], "steps": 1,
           "said": "1 note moved in bar 4"}],
 "bars": [{"part": "P1", "measure": 3, "was": 3, "number": "4",
           "before": ["x:G5 eighth head=x", "..."], "after": ["x:F5 eighth head=x", "..."],
           "adds_up": true, "expected": "4", "length": "4"}],
 "removed": [], "flags": []}
```

`ops[].measure` is the index when that operation ran; `bars[].measure` is the
index in the new version and `was` the index in the parent (null for a bar
put in); `removed` lists parent indices of bars taken out. A bar edited and
edited back is still listed: it is a record of what a person did, not a diff.
The record is never copied to a version made from this one (the `take` route
now skips it).

Provenance of an edited version: `"edited": {"ops": N, "bars": N}` and
`"decision": "edited: N changes in M bars"`.

Doubts follow their bars when bars go in or come out; answers given to
doubts carry over, as with `take`.

## Note entry ("writing")

Two modes in the palette under the reading, **Select** and **Write**.

**Touch.** *(my call: the conventions of MuseScore's and Dorico's tablet
palettes, kept to one row of 40 px targets where the width allows.)*

- Select: tap a note or rest to select it (a tap within 22 px of a head
  counts, so a finger does not have to hit the ink); tap elsewhere in a bar
  to work on the bar. Palette buttons act on the selection: lengths, dot,
  Rest, up and down a step, cross head and the head list, Tie, tuplet list,
  roll list, flat/natural/sharp, delete.
- Write: choose a length (and Rest for rests), tap the staff. The height of
  the tap is the line or space (measured from the staff lines Verovio drew
  and the clef's top line; a one-line staff's line is E4, measured against
  Verovio). A tap between notes writes after the note to its left; a tap
  over an existing note adds to its chord; over a rest it turns the rest
  into a note; in an empty bar the first note replaces the whole-bar rest.
- A run of notes (to make sixteen hi-hat notes crosses at once) is selected
  with shift and a tap on a desktop. **On touch there is no range gesture
  yet**; this is the first thing to add.

**Keyboard.** *(my call: MuseScore's keys, since they are the ones most
people correcting scores already know.)*

| key | does |
|---|---|
| ← → | previous / next note; with Shift extend the selection; with Ctrl previous / next bar |
| ↑ ↓ | a step up / down; with Ctrl an octave |
| 1–7 | 64th … whole (5 quarter, 4 eighth) |
| . | dot: none, one, two |
| 0 | make it a rest (or, with nothing selected, write rests) |
| A–G | set the pitch (nearest octave); in Write mode, write that note after the selection; with Shift add it to the chord |
| N | Write mode on and off |
| T | tie |
| X | cross notehead |
| R | roll: none, 1, 2, 3 strokes |
| + − = | sharp, flat, natural |
| Alt+2…9, Alt+1 | tuplet of that many; plain again |
| Delete, Backspace | take the note out |
| Ctrl+Z, Ctrl+Y / Ctrl+Shift+Z, Ctrl+S | undo, redo, save |
| Esc | clear the selection, then leave Write mode |

Two departures from MuseScore, both forced: tuplets are Alt and a number
because Ctrl and a number switches browser tab, and Delete removes instead of
resting (above).

## The screens

- **Library** (`#/library`, now the first destination and the start page):
  every piece, search by title or file name (accents and case aside),
  newest first or by title, Review, Edit, rename in place, delete. Opening a
  row shows its versions, newest first: how each was made (read, a choice on
  a doubt, edited, imported), when, how many doubts are open, which is
  current, "Make current", download MusicXML, and a list of other formats.
  "Import a notation file" makes a new piece; "Import corrected file" on a
  piece makes a new version of it.
- **Editor** (`#/edit/<piece>`): the app's sidebar is hidden to give the
  width to the work. Two panes at 800 px and wider (side by side in
  landscape, scan above reading on an upright tablet), one with a switch
  below that. The left pane is tabbed: **Scan** (follows the bar being
  worked on to its page; zoom), **Bar** (what the bar is read under, whether
  it adds up, bar operations, time/clef/key), **Doubts** (the same order as
  Review; tap one to go to its bar, even after bars have moved), **Changes**
  (every edit in words). The right pane is the reading with the palette.
- Answering a doubt (right / wrong) and taking what a doubt offers stay on
  Review, which owns them. The editor's doubts list is for finding the bar.

## Formats in and out

MusicXML stays the format of record. `src/sheeets/formats/` is a registry
like the detectors and exporters: an importer returns MusicXML, an exporter
reads it, each says whether it is lossy and what it loses, and the server
asks the registry instead of naming a format (`GET /api/formats`,
`GET /api/versions/{id}/export/{name}`, `POST /api/pieces/import`,
`POST /api/pieces/{id}/versions/import`). What each format kept of a real
drum-kit part is measured in `docs/formats.md`. An imported file is a version
with provenance `"imported": {"format", "filename", "lossy"}`; over an
existing piece its parent is the version it corrects and that version's
doubts follow their bars into it by aligning the two files
(`notes.pair_bars`), not by counting.

## Contract with the feedback system

Agreed with the feedback agent (branch `worktree-agent-ab021d51dc4117f52`,
`docs/superpowers/specs/2026-11-30-feedback-design.md`) on 2026-11-30:

1. **Versions.** Neither side adds a column to `versions`. A version is a
   *reading* iff a `jobs` row names it; anything else is person-made. An
   edited version's parent is the version edited; a corrected import's parent
   is the version named in `parent` (default: current). Only an import that
   creates a new piece has no parent.
2. **The edit record** is the `version_files` row `edits.json` described
   above. The feedback system copies it verbatim into what it sends to the
   developers and computes "which bars changed" itself by diffing a version
   against its parent, so it does not depend on the record's shape.
3. **Proofread.** The feedback system owns it (`feedback_proofread`). A bar
   a person changed in an edit or import counts as that person's statement
   of the truth for that bar. The import route accepts the form field
   `proofread=all`, records it in provenance (`imported.proofread`), and has
   a marked line where `feedback_routes.mark_proofread(db, version_id,
   device.id)` goes once both branches are merged.
4. **Verdicts** stay in `doubt_reviews`; the feedback system extends the
   states and owns `DoubtRow.svelte` and the review PUT. The editor has its
   own read-only list (`EditorDoubts.svelte`).
5. **One flow.** The editor owns selecting a bar; the feedback system ships
   `components/BarFeedback.svelte` (`versionId`, `part`, `measure` = index in
   the **stored** version or null for a bar new in the draft, `number`,
   `feedback`, `onchange`). Its mount point is a marked comment in the
   editor's Bar tab with those values in scope (`version.id`, `bar.part`,
   `bar.was`, `bar.number`). Mounting it is one line after the merge.
6. **Files.** Mine: `src/sheeets/edits.py`, `src/sheeets/formats/`,
   `server/editing.py` (installed by one line in `create_app`), `Library`,
   `Editor`, `EditorDoubts`, `lib/editor.ts`, `lib/library.ts`, their tests,
   this document, `docs/formats.md`. Touched lightly: `app.py` (import, the
   install line, the `take` copy), `server/render.py` (drawing from text),
   `nav.ts`, `App.svelte`, `client.svelte.ts` (start page), `api.ts` (an
   error's detail), `Sidebar`, `BottomBar`, `Review.svelte` (one Edit link),
   `Upload.svelte` (one sentence), `pyproject.toml` (an optional extra). Not
   touched: `DoubtRow`, `doubts.ts`, `Settings`, `store.py`, `cli.py`.

## Out of scope, said plainly

- Voices: moving a note to another voice, adding a voice. A note written
  beside a note of voice 2 stays in voice 2; that is all.
- Beams by hand, stems, slurs, articulations, dynamics, text, rehearsal
  marks, grace notes (an existing one can be moved, re-headed or deleted;
  none can be made), repeats and endings, multi-bar rests as such.
- Copy and paste; selecting a run of notes by touch.
- Deleting a single version. Splitting or extracting a part.
- Offline editing: the editor needs the server for every edit.
- Playback.

## Verified, and not

Verified: the operations by 77 unit tests and the routes by 25 API tests and the formats by 12;
the client logic by 40 vitest tests; an edit carried out in a real browser
(Edge, by `app/tools/edit-walk.mjs`) by mouse and keyboard at 1440 × 900 and
by touch events at 1200 × 1920, on two engraved PDMX percussion readings (a
drum-kit part and a snare part), saved, and the saved file compared with its
parent by `notes.compare_trees`: exactly the edited bars differ.

Not verified: anything on the actual tablet (touch accuracy on small notes,
speed, the palette under a thumb); the round trip over LTE; a real scanned
part (the readings edited were of engraved PDFs); a one-line staff in the
browser (its line's position was measured against Verovio, the tap path was
not exercised on one); multi-part scores and piano staves in the browser
(the staff-to-part mapping is written for them and untested on screen); the
MuseScore importer (no MuseScore installed).
