# Feedback: from a person at a music stand to an answer key in the repository

Written 2026-11-30 by Claude, with the owner away. The owner's request, in
their words: "figuring out a better way to give feedback than our current
'Correct or not' review process, and a way to send that back to you from
sheets itself". Every decision below is marked *(my call)* with its reason and
can be overruled. The contract with the editor (another branch, built the same
day) is at the end and is the same text as in
`2026-11-30-editor-design.md`.

How to pull and score what was sent: `docs/feedback.md`.

## The problem, stated as what is missing

1. A doubt can be answered Right or Wrong and the answer goes nowhere. The
   developers never see it.
2. The project has **no answer key for real paper** (`CLAUDE.md`, "Where it
   stands", item 1). Every real-paper figure is a count of doubts.
3. Doubts are the only thing a person can answer, so a person can only speak
   about bars the reading *already suspected*. The dangerous class is the
   opposite: a wrong bar nothing doubted, and something printed that is absent
   from the file (a roll, a rehearsal letter), which no doubt can point at.

The owner is about to correct real percussion parts by hand. That effort
should become the key, with no second pass to "give feedback" on top of it.

## What was considered

**(a) A corrected version is the feedback.** Diff it against the reading it
came from and every changed bar is a wrong bar with its truth attached, at
zero extra clicks. *Chosen as the backbone.* Its one gap: an unchanged bar is
either "checked and right" or "never looked at", and the diff cannot tell
which. Calling unchanged bars right would turn a half-corrected piece into a
key that vouches for bars nobody read, which is the worst possible key. So
(d) is required with it.

**(b) Richer answers on a doubt.** The brief suggested five: file right,
suggestion right, both wrong, page ambiguous, doubt was noise. *Four kept:*
right, wrong, **suggestion** (the file is wrong and what the doubt offers is
what the page prints), **unclear** (the page does not settle it). "Noise" was
dropped *(my call)*: to the person pressing it, it is indistinguishable from
"right", and what the developers want from it (how often does this kind of
doubt land on a right bar) is exactly the kind's precision, which is computed
from "right" answers and from the key without asking anyone to judge the
doubt itself. "Both wrong" is "wrong". What each answer buys:

| answer | lets the developers measure |
|---|---|
| right / wrong | precision of each doubt kind, on real paper |
| suggestion | whether an offer is worth taking: per kind, how often the candidate was the truth |
| unclear | bars to leave out of every count, instead of forcing a coin flip into the key |

**(c) Remarks.** Free text is slow on a tablet, so a remark is first a
*kind* and only then, optionally, a sentence: `wrong` (this bar is not what
the page prints: the one-tap way to name a wrong bar no doubt named),
`missing` plus a closed list of what (roll, rehearsal mark, dynamic,
articulation, grace note, tie or slur, repeat, words, other), `unclear`, and
`note`. Anchored to a **bar** (part, 0-based measure, printed number) or to a
**place on the scan** (page, x, y as fractions): what the reading dropped
altogether has no bar to hang on, and the scan is the only place it exists. A
region (a dragged box) was rejected for a point: dragging on a touch screen
fights with scrolling, and a point plus a kind says the same thing.

**(d) Proofread marks.** "These bars of this version are what the page
prints." Append-only statements (a range, or the whole version; `proofread`
or `not`), replayed in order. One tap at the end of a line marks everything
back to the last proofread bar. *Chosen.*

**(e) Effort at the stand.** The loop that costs least: read along the scan,
tap only the bars that are wrong (one tap each), tap the last bar of the page
and press "bars 1 to 24 are all right". Wrong bars inside that range **stay
wrong**. Twenty-four bars, three taps, and the result is a partial key plus
the exact list of wrong bars, before any note has been edited.

**Rejected outright**

- *A star rating or a comment box per piece.* Nothing measurable comes out.
- *The server pushing feedback out* (a webhook, an issue tracker, email). The
  music is copyright and private; it must not leave the owner's machines for a
  third party, and the server should not need to know where a developer is.
- *Automatic sending.* Everything is opt-in, per piece.
- *Writing verdicts into the MusicXML or the sidecar.* Versions are immutable
  and feedback never changes a file ("ingest as is").
- *A column on `versions` saying how a version was made.* Two branches insert
  eight values into that table; a ninth would break whichever merged second.
  How a version was made is derived instead (below).

## The model *(my call)*

Feedback is **statements about a version**, never changes to one.

| what | where it lives | shape |
|---|---|---|
| answer on a doubt | `doubt_reviews.state`, as before | `open`, `right`, `wrong`, `suggestion`, `unclear`, `taken` |
| remark | `feedback_remarks` | kind, what, text, anchor (bar or scan point), tombstoned not edited |
| proofread mark | `feedback_proofread` | version, part or all, first..last or whole, `proofread`/`not`; append-only |
| what was sent | `feedback_sent` | a frozen manifest per sending |

**How a version was made** is derived, not stored: a version some `jobs` row
names is a **reading**; otherwise it is person-made: **edited** (provenance
has `imported` or `edited`, the editor's keys) or **taken** (a `decision`
from the take route). "The reading a correction came from" is the nearest
reading up the `parent_id` chain.

### Which bars are truth (`sheeets.feedback.truth`)

Walking from the reading to the version in question, lining each version up
with the one before (`notes.align`, so a bar put in does not shift the rest):

1. A bar inside a range **marked** proofread is right.
2. A bar a person **changed** in an edited version is that person's statement
   of what the page prints; a bar where they took an offer likewise
   (**taken**). The later version wins over anything said of the bar before.
   *Reason:* nobody rewrites a bar without looking at it, and asking for a
   second tap to confirm one's own correction is the kind of friction that
   stops people proofreading. The source is kept, so if it turns out too
   generous the score can drop it.
3. A doubt answered **right** vouches for its bar (**verdict**).
4. A bar remarked **wrong**, or whose doubt was answered wrong or suggestion,
   is *known wrong* and is nobody's truth however wide the range marked round
   it, until a later version changes it.
5. **Unclear** takes a bar out of both.
6. Everything else is **not truth**. Silence is never counted as correct.

Marks made on one version follow their bars into the versions made from it,
so proofreading page 1 and then fixing a bar on page 2 loses nothing.

### What a score may claim (`sheeets.feedback.score`)

`notes.py` warns that one count is *accuracy* against a known answer and
*agreement* between two readings. Feedback adds a third trap: **bars known
only from a doubt's answer are the bars the reading already suspected**. They
are a biased sample, wrong far more often than the page as a whole. So:

- **Accuracy** (notes right of notes; bars right of bars; missing and extra
  bars) is counted only over bars a person *went through*: marked, changed or
  taken.
- **Each doubt kind's record** (on a wrong bar, on a right bar, outside the
  key, naming no bar, and what the person answered) uses every vouched-for
  bar, including verdict-only ones.
- **Wrong bars with no doubt at all**, and wrong bars named only by a record
  of a change, are counted over the went-through bars. This is the number the
  project has never had.
- A bar called wrong and never corrected counts against its doubts but has no
  truth to score notes by; the report says so and says the notes figure is
  too kind by that much.
- The figure is real paper, over proofread bars only. It is not a ceiling and
  not the whole page, and the tool prints that under every table.

A bar is "wrong" where its notes differ (onset, length, pitch), as in
`notes.compare`, or, since the merge on 2026-11-30, where its notes are right
and a notehead or a roll is not: a percussion part is corrected mostly in
those. The note counts are untouched, so they stay comparable with every
other figure in `NOTES.md`; heads and rolls are counted beside them over the
notes that are right. Rests and the frame are reported in the diff only.

## The way back to the developers *(my call)*

```
person, per piece ── "Send to the developers" ──► feedback_sent (frozen manifest)
                                                       │
developer session ── sheeets feedback pull ────────────┘  (feedback-only token)
        └─► fleet/feedback/<title>--<piece id>/   (gitignored)
        └─► sheeets feedback score fleet/feedback/
```

- **Sending is explicit and per piece**, from the Proofread page. It says in
  words what goes: the scan, every version, the answers, remarks and marks.
  It freezes a manifest. What is said or made afterwards is **not** sent until
  it is pressed again (the page then says "changed since it was sent").
  Withdrawing, or deleting the piece, removes it from the next pull; copies
  already pulled cannot be recalled, and the page says that too.
- **The scan is included.** A key without its scan can score one reading
  once; with the scan, a developer can re-read the page after a change to the
  pipeline and score the *new* reading against the same key
  (`score --reading`). That is what makes a pulled piece a regression case.
- **A token of its own kind** (`feedback`), made in Settings under "Developer
  access" or with `sheeets feedback token`. It reads what was sent and nothing
  else: every library route answers it 401, and it can fetch a file only if a
  sending names that file's hash. Same reasoning as the worker token: the
  thing handed to an automated session must not be a key to the library.
- **Pull, not push**, over the one HTTP API, so it works against the deployed
  server from the owner's PC with nothing new on the server's side.
- **`pull` refuses a folder git would track** (it asks `git check-ignore`).
  The rule that no score is ever committed should not depend on a session
  typing the right path.
- The diff and the score are **computed by the puller**, from the files, not
  frozen at send time: the rules for what counts as truth will be argued
  with, and old sendings should be re-scored under new rules without being
  sent again.

Beaten alternative: letting any device token pull. It works (a device token
is accepted too) but a session should hold the narrow one.

## The screens

- **Review** (existing; two small additions). A selected doubt shows
  "Suggestion is right" (only where the doubt suggests something and was not
  already handled) and "Page is unclear" under its detail. A "Proofread"
  button in the header.
- **Proofread** (new, `#/proof/<piece>`). The scan beside the reading (above
  it on a tablet held upright, so both stay the full width). Every bar of the
  reading is tinted: green vouched for, red called wrong, grey unclear, a
  dashed outline where a remark sits. Tap a bar: three large buttons (Right,
  Wrong, Unclear), "bars a to b are all right", "something printed is missing
  here" with the closed list as chips, and an optional note. Tap the scan:
  a pin, and the same chips for what the reading lacks there. A side panel
  lists the remarks, the bars corrected since the reading with what changed,
  and the send panel.
- **Settings.** "Developer access": make a feedback token, shown once.
- The bar sheet is one component (`BarFeedback.svelte`) so the editor mounts
  the same thing in its bar panel: one way to say these things, not two.

Looked at on 2026-11-30 at three widths and both themes, with two engraved
public-domain percussion pieces (`work/percussion-heldout3`): the first
layout put three columns on the 1200 px tablet and drew noteheads too small
to judge, and the first fix (one pane at a time) took the scan away from the
reading. Hence scan above reading.

## What this cannot tell you

- A bar marked proofread by a tired person is still a person's word. The key
  is as good as the proofreading.
- The pieces sent are the pieces the owner chose to correct: not a sample of
  paper in general.
- A range mark covers every part in the range unless a part is named; on a
  score that is a strong statement and the UI makes it per tapped part.
- Remarks of kind `missing` are counted and listed, not scored: there is
  nothing in the file to hold them against. They are the list of what the
  engines never return, from real pages, which is its own use.

## Contract with the editor (agreed with the editor's agent, 2026-11-30)

1. **Versions.** Neither side adds a column to `versions`. An edited
   version's `parent_id` is the version edited. A corrected file imported
   onto a piece has `parent_id` = the form field `parent` (default: the
   piece's current version). Only an import that makes a *new* piece has no
   parent. A reading is a version a `jobs` row names.
2. **The edit record** is the editor's: a `version_files` row named
   `edits.json` on the new version, `{"format": 1, "parent": id, "ops": [...],
   "bars": [{"part", "measure" (child index), "was" (parent index or null),
   ...}], "removed": [...], "flags": [...]}`. Feedback copies it into the
   developer bundle verbatim and does not interpret it: which bars a person
   touched is computed by diffing a version against its parent, so it is the
   same for an edit, an offer taken and a file corrected elsewhere.
   `edits.json` is not copied from a version to the versions made from it.
3. **Proofread is truth** as in "Which bars are truth" above, including
   "changed by hand is that person's statement". The editor's import route
   accepts `proofread=all` and calls `feedback.mark_proofread(db, version,
   device.id)` (wired by whoever merges second; until then it is recorded in
   provenance as `imported.proofread`).
4. **Answers on a doubt** stay in `doubt_reviews.state`; feedback owns
   `DoubtRow.svelte`, `doubts.ts` and the review PUT. The editor has its own
   read-only doubts list.
5. **Remarks and marks** are feedback's tables and routes.
6. **One flow.** The editor owns selecting a bar and mounts
   `<BarFeedback versionId part measure number />` in its bar panel, with
   `measure` the bar's index in the *stored* version, or null for a bar that
   exists only in an unsaved draft (the component then says "Save your
   changes first"). `#/proof/<piece>` remains as the page for reading through
   without editing and for sending.
7. **Import is the editor's.** A file corrected in MuseScore re-enters as a
   new version through `POST /api/pieces/{id}/versions/import`; feedback
   builds no second upload path. Provenance key `imported` (and `edited` for
   editor versions) is what feedback tests for.
8. **Files.** Feedback: `src/sheeets/feedback.py`,
   `src/sheeets/server/feedback.py`, `src/sheeets/server/feedback_cli.py`,
   `app/src/lib/feedback.ts`, `app/src/components/BarFeedback.svelte`,
   `SendFeedback.svelte`, `app/src/routes/Proofread.svelte`,
   `app/tools/shots-proof.mjs`, `tests/test_feedback.py`,
   `tests/test_server_feedback.py`, `docs/feedback.md`; light touches in
   `app.py` (import, review states, one line in `delete_piece`, the install
   line), `cli.py` (two places), `App.svelte` (one route), `Review.svelte`
   (one button, one type), `DoubtRow.svelte`, `doubts.ts`, `Settings.svelte`.
   The editor: `edits.py`, `formats/`, `server/editing.py`, Library and
   Editor routes and components, `nav.ts`, `types.ts`, `Upload.svelte`,
   `JobRow.svelte`. Both install lines sit together before the web catch-all.
9. **Deletes.** `delete_piece` calls `feedback.forget_piece`. Anything that
   ever deletes a version calls `feedback.forget(db, [ids])`.

## Waits for the merge with the editor

- Mounting `BarFeedback` in the editor's bar panel (their marked mount point).
- `mark_proofread` in the import route for `proofread=all`.
- An end-to-end run with a file really corrected in MuseScore: until the
  import route is on the same branch, the tests and the screenshots put the
  corrected version straight into the store.
- Tinting proofread bars in the editor (the data is in
  `GET /api/pieces/{id}/feedback`, `truth.right`).

## Next, in order of what it would buy

1. The owner proofreads the first real percussion part and sends it. Until
   then every figure this produces is from engraved pieces whose answer was
   already known, which proves the plumbing and nothing about paper.
2. `tools/percussion.py`-style table over `fleet/feedback/` once there are
   several pieces, and a line in `NOTES.md` with the first real numbers.
3. (Done at the merge.) Noteheads and rolls are scored against the key.
4. Remarks on the scan shown as pins in the editor.
