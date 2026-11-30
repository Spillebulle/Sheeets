# Feedback: pulling it and using it

For a Claude Code session (or anyone) working in this repository. People
proofread readings in the app and choose, piece by piece, to send what they
said to the developers. This is how to fetch that and what to do with it.
The design and its reasons: `docs/superpowers/specs/2026-11-30-feedback-design.md`.

**The music is copyright. Pulled feedback holds real scans. It goes under
`fleet/feedback/` (gitignored) and nowhere else, and is never committed,
quoted at length, or copied into a test.** `pull` refuses a folder git would
track; do not work round that.

## Pull

```console
PY=C:/Users/spill/.venvs/sheeets/Scripts/python.exe
$PY -m sheeets.cli feedback pull --server https://sheeets.blarrowtv.com --out fleet/feedback/
```

The token is read from `--token`, then `$SHEEETS_FEEDBACK_TOKEN`, then a line
`SHEEETS_FEEDBACK_TOKEN=…` in `~/.secrets/sheeets.env`. If there is none, ask
the owner to make one in the app: Settings, Developer access, "Make a feedback
token" (or, on the server's machine, `sheeets feedback token --data <data>`).
It can read only what was sent; it cannot read the library.

Pulling again fetches only files that are new. A piece that was withdrawn or
deleted on the server is reported and its local copy left alone.

## What arrives

One folder per piece, `fleet/feedback/<title>--<piece id>/`:

| file | what it is |
|---|---|
| `manifest.json` | as sent: the piece, the uploads, every version (how it was made, provenance, the answers on its doubts, its proofread marks), every remark |
| `scan/001-<name>` | the original upload(s), so the page can be read again |
| `versions/<id>.musicxml`, `.doubts.json` | every version; `<id>.second.musicxml`, `<id>.page-readings.json`, `<id>.edits.json` where the server kept them |
| `reading.musicxml`, `reading.doubts.json` | the reading the key was made from (copies, by a fixed name) |
| `key.musicxml` | the version a person went through most (a copy). **Only its vouched-for bars are truth**: see `feedback.json` |
| `feedback.json` | which bars are truth and how (`truth.right`: part, bar, marked/changed/taken/verdict), which are known wrong, what changed since the reading, and the score |

`made` on a version is `reading` (an engine), `taken` (a person took an
offer) or `edited` (the editor, or a corrected file brought in).

## Score

```console
$PY -m sheeets.cli feedback score fleet/feedback/              # every piece, and a total
$PY -m sheeets.cli feedback score fleet/feedback/ --json       # the same, for a script
```

Per piece it prints: how much was proofread; notes right of notes in the
proofread bars; bars right, missing and extra; **wrong bars with no doubt at
all**; then one row per doubt kind (doubts, on a wrong bar, on a right bar,
precision, outside the key, naming no bar, what the person answered); then the
remarks by kind.

After a change to the pipeline, read the scan again and score the new reading
against the same key:

```console
$PY -m sheeets.cli transcribe "fleet/feedback/<piece>/scan/001-<name>.pdf" \
    -o work/feedback/<piece>/new.musicxml --workdir work/feedback/<piece> --reuse
$PY -m sheeets.cli feedback score "fleet/feedback/<piece>" --reading work/feedback/<piece>/new.musicxml
```

(`--reading` takes its doubts from the `.doubts.json` beside the file.)

From Python: `sheeets.server.feedback_cli.evaluate(folder, reading=None)`
returns the `Score`; `sheeets.feedback.diff/truth/score` are the pure
functions under it. To point `notes.compare` at a key yourself, restrict it to
the bars in `feedback.json` → `truth.right`: comparing the whole of
`key.musicxml` treats bars nobody checked as the answer.

## How to read the figures

- **It is real paper, over the bars a person went through, and only those.**
  Not a ceiling (those are the engraved benchmarks), not the whole page.
  Quote it with its coverage ("412 of 430 notes in the 96 proofread bars of
  3 pieces"), never as "accuracy on real paper".
- Accuracy uses bars *marked*, *changed* or *taken*. Bars known only from a
  doubt's answer are the bars the reading already suspected, so they are in
  the doubt kinds' record and in no accuracy.
- "Changed" means a person rewrote the bar, which is taken as their statement
  of the truth. If a piece's key looks wrong, look at the `changed` bars
  first.
- A bar called wrong and never corrected has no truth to score notes by; the
  report says how many, and the notes figure is too kind by that much.
- A wrong bar is one whose notes differ, as in `notes.compare`, or whose
  notes are right and a notehead's shape or a roll's strokes is not (each
  wrong bar says which in `what`). The note counts are still
  `notes.compare`'s; noteheads and rolls get their own lines, counted over
  the notes that are right. Rests show in the diff (`feedback.json` →
  `changes[].what`) and are not scored.
- Remarks of kind `missing` are the list of what the reading dropped (rolls,
  rehearsal marks, dynamics). There is nothing in the file to score them
  against; count them and read them.
- The pieces are the ones the owner chose to correct. Not a sample.

## What to do with it

1. Write the numbers in `NOTES.md` with the date, the pieces by a neutral
   name (no titles: `tests.md` is where a real file is named), and the
   coverage.
2. A rule that changes readings is now measured on these as well as on the
   engraved sets: score before and after with `--reading`.
3. Wrong bars no doubt named are the place to look for a new check; doubt
   kinds with low precision are the place to look for a doubt to demote
   (`review.py`).
4. Do not tune on a piece and then quote it. Keep some sent pieces unread.
