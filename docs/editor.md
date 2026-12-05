# The editor

How to use what `docs/superpowers/specs/2026-12-03-full-editor-design.md`
designs. It is the viewer with other tools: the same paper, the same print,
the same titles, and it closes to the page it was opened from.

## Opening it

- From the viewer: the button with a note on a sheet, in the bar at the top.
- From the Library: **Edit** on a piece, or **New piece** for an empty one.
- From a doubt or a bar in Proofread.

The page is drawn on the device after each change, by the server's own code
(`app/src/desk/`). It is ready about two seconds after the editor opens; until
then, and where a browser cannot do it, the server draws. The server is needed
to open and to save. Changes not yet saved are kept on the device. **Save** makes a new version; the one before
is kept, and markings follow their bars.

## A new piece

**New piece** asks for the title, the instruments, time, key, how many bars,
the tempo and an upbeat if there is one. Bars can be added and taken out
later. "Make multi-bar rests by themselves" draws empty bars in a row as one
numbered rest, and takes it apart when something is written in it.

## Selecting

| to | do |
|---|---|
| select a note, a rest, a dynamic, a hairpin, a text | tap it |
| select a bar | tap where it is empty |
| select a stretch | drag over the music with a mouse or a pen; with a finger, hold it still for a moment first, then drag |
| make it longer or shorter | drag the round handles, Shift and a tap, or Shift and the arrow keys |
| select far apart | select the first bar, **Selection → Up to…**, turn the page, tap the last |

A selection can go over several bars and several staves. Then:

- **Delete** (or the bin) empties it. Rests take the place of the notes.
- **Remove bars** takes the bars themselves out, in every instrument.
- **Copy** and **Cut** keep it on the device. Open another piece, select where
  it should go, and **Paste over** writes it over the music there, or **Paste
  as new bars** puts new bars in.
- Everything in the palette that fits is done to all of it: move up an octave,
  accents, a slur, a crescendo.

## Writing

Press **Write** (N). Choose a length, then tap on the staff, or type the
notes: `A` to `G`, Shift for another note in the chord, `0` for a rest. Over
the music is shown where the next note comes.

**Keep bars full** is on for pieces written here: a note takes the place of
what was under it, and rests fill what is left over. It is off for a piece
read from a scan, where a bar being put right is wrong halfway. A bar that
does not add up is marked and never repaired by itself.

| tab | holds |
|---|---|
| Notes | lengths, dots, rests, pitch, accidentals, ties, tuplets, four voices, grace notes, noteheads |
| Marks | articulation, rolls, trills and ornaments, slurs, glissandi, sticking, bowing and other playing signs |
| Dynamics | crescendo and diminuendo, `pppp` to `ffff`, `sfz` and the like, octave lines, pedal |
| Bars | multi-bar rests, bars in and out, upbeat, time, key, clef, barlines, repeats, endings, segno, coda, D.C. and D.S. |
| Text | rehearsal marks, tempo, how to play, change of instrument, lyrics, chord symbols |
| Selection | copy, paste, write again, remove, transpose, select everything |

## Keys

| key | does |
|---|---|
| `1` to `7` | 64th note to whole note; `.` dot; `0` rest |
| `A` to `G` | the note; with Shift into the chord |
| arrows | left and right select, up and down move the note; with Ctrl by a bar or an octave |
| `+` `-` `=` | sharp, flat, natural |
| `T` `S` `R` `X` | tie, slur, roll, cross notehead |
| `<` `>` | crescendo, diminuendo over what is selected |
| Alt+`3` | triplet, and the other numbers likewise; Alt+`1` plain again |
| Ctrl+`M` `T` `Alt+T` `L` `K` | rehearsal mark, how to play, tempo, lyrics, chord symbol |
| Ctrl+`C` `X` `V` `Shift+V` `R` | copy, cut, paste over, paste as new bars, write again |
| Delete, Ctrl+Delete | empty the selection, take the bars out |
| Ctrl+`Z` `Y` `S` | undo, redo, save |

## Empty bars in a row

Settings → Viewer → **Empty bars in a row**: as the file has them, or joined
to multi-bar rests. Like the other viewer settings it can be set for
everything, one set list or one piece. It is a way of printing; the file keeps
its bars. While you write, joined rests are shown bar by bar so there is
somewhere to write.

## Listening

**Play** (Space) plays from the selected bar, with the changes not yet saved,
and the page goes along. Beside it are the tempo in beats a minute, a click on every
beat, and which instruments sound. Repeats, endings, D.C., D.S. and the signs
that repeat one or more bars are played;
dynamics, hairpins, accents, rolls and grace notes are heard. The same player
is in the viewer, where the page turns by itself (`docs/viewer.md`).

The instruments are recordings: about 170 sounds, of 90 percussion instruments
and of the common others. **Change of instrument** (under Text) has a search
over all 90, by any name in English, Norwegian, Italian, German or French, and
lets you hear one before you choose it. From that beat on the part is played
with it. A change written by hand or read off the page ("To Vib.", "+ Sus.
Cym.", "Triangle") does the same where the name is known, and so do words for
how it is played: *bowed*, *soft mallets*, *with brushes*, *snares off*, *on the
rim*, *l.v.* and *damped*, until other such words, *ord.*, or another
instrument. "To Perc." goes back to what the staff's places mean. On a
five-line drum staff the place and the notehead say which drum it is, and a
name over it is for its own line: after "Snare" the bass drum's line is still
the bass drum.

It is for hearing what is written, not a performance. The tempo is the last
metronome mark, or what a word like Allegro usually means, or 100 where there
is neither. A fermata is not held and a *rit.* does not slow down. Where a
recording cannot be fetched the app makes a plain sound in its place. Who made
the recordings is under Settings, About.

## Several instruments

**Piece → Instruments** puts an instrument in, takes one out, moves and
renames it. Each is an edit and can be undone. A new one has the bars, time
signatures and barlines the score has.

**A part for each player** makes a piece of each instrument you tick, with the
score's tempo marks, rehearsal letters, headings, repeats and D.S. in it, and
its empty bars joined to multi-bar rests. Save the score first. Write them out
again after a change: a part that changed gets a new version, so it stays in
its set lists and keeps its markings, and one that did not is left alone. What
you edited in a part itself is in its earlier version when the score's change
replaces it.

## In Proofread and the doubts

Both show the page as the viewer does. **Correct it** on a bar that is wrong
opens this editor at that bar with the scan beside it. **Save** goes back to
where you were.

## What it does not do

- Lines and pages are broken by the engraver; a break cannot be moved by hand.
- A first-time bracket over a multi-bar rest is drawn to the end of the next
  bar (Verovio's drawing; the file is right).

## For developers

`edits.py` holds the operations (`OPS`), `signs.py` the signs, `passages.py`
copy and paste, `blank.py` new pieces and instruments, `sounding.py` what is
played and when (`lib/player.ts` makes the sound), `one_part.py` a player's part, `server/editing.py` the API. In the app:
`routes/Editor.svelte`, `components/edit/`, `lib/select.ts` (what is selected),
`lib/drawn.ts` (what is under the finger), `lib/tools.ts` (the palette).

```console
node app/tools/edit-walk.mjs <url> <token-file> <out-dir> [touch]
```

writes a piece in a real browser and checks what the server got. It makes its
own pieces. `score-walk.mjs` does the same for playing, instruments and parts,
and `proof-walk.mjs <url> <token-file> <piece> <out-dir> [desk|upright|lying]`
for Proofread and the doubts. Run them with and without `touch`, and look at
the pictures.
