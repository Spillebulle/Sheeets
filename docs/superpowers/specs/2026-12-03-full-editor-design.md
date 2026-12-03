# The editor as a full notation editor

2026-12-03. The owner's request, and the plan they answered with "go in
whichever order makes sense". It builds on `2026-11-30-editor-design.md`: an
edit is still a list of small operations replayed on the server over a version
that never changes, and a bar that does not add up is kept and said.

## What was asked for

1. Everything a piece can hold can be written: enough for pieces of their own.
2. Blank pieces.
3. A solid selection: across notes and bars, by mouse, finger and keyboard.
   It can be deleted, copied, cut and pasted, also into another piece.
4. An option that joins bars of rest into multi-bar rests by itself.
5. Editing, proofreading and doubts are the normal viewer with other tools:
   the same paper, title, print and place. A wrong bar can be put right there
   instead of described.

## How it is built

**One drawing.** `viewer.Print` is what a page is drawn by (shape of paper,
hidden texts, movements, head, sides, instruments, rests). The viewer's kept
pages and the editor's one page at a time (`one_page`) both go through it, so
they are the same picture. `tests/test_server_editing.py` holds one against
the other page by page.

**Operations** (`edits.OPS`). The notes' were there. New, in `signs.py`:
dynamics, hairpins, octave lines, pedal, slurs, glissandi, articulations,
ornaments and playing signs, grace notes, barlines, repeats, endings, segno,
coda and the words that send a player there, multi-bar rests, lyrics and
sticking, chord symbols, the pickup bar. In `passages.py`: a range of bars or
of notes taken out, copied as a passage and put in.

**A passage** is MusicXML: the bars as they stand, opening with what is in
force. The device keeps the last one copied, which is how it goes from one
piece to another. Pasted, it is given the piece's divisions, its staves and
parts are matched from the one pasted at downwards, and what it states of
clef, key and time is left behind unless it is pasted as new bars and asked to
bring them.

**Filling bars.** A piece written by hand is kept full: writing a note takes
the place of the rests and notes under it and leaves rests for what is over
(`overwrite`). A reading of a scan is edited the other way by default, since a
bar being put right is wrong halfway. The choice is one button.

**Multi-bar rests by themselves** are a way of printing (`rests=joined`), like
the side the words stand on. The file keeps its bars, so nothing has to be
taken apart when a note is written into one.

**The screen** is one component for editing, proofreading and doubts. The page
is laid out by the viewer's own functions.

## Order

1. Drawing, operations, passages, blank pieces, rests, and the edit screen.
2. Proofreading and doubts on the same screen.
3. Scores of several instruments: parts in and out, parts for each player,
   playing it back.

Each is released when it works on the tablet.
