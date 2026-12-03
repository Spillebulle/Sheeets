# The editor

How to use what `docs/superpowers/specs/2026-12-03-full-editor-design.md`
designs. It is the viewer with other tools: the same paper, the same print,
the same titles, and it closes to the page it was opened from.

## Opening it

- From the viewer: the button with a note on a sheet, in the bar at the top.
- From the Library: **Edit** on a piece, or **New piece** for an empty one.
- From a doubt or a bar in Proofread.

It needs the server, which draws the page and keeps the versions. Changes not
yet saved are kept on the device. **Save** makes a new version; the one before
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

## What it does not do

- It does not play the music.
- It does not write out a part for each player of a score.
- Lines and pages are broken by the engraver; a break cannot be moved by hand.
- A first-time bracket over a multi-bar rest is drawn to the end of the next
  bar (Verovio's drawing; the file is right).

## For developers

`edits.py` holds the operations (`OPS`), `signs.py` the signs, `passages.py`
copy and paste, `blank.py` new pieces, `server/editing.py` the API. In the app:
`routes/Editor.svelte`, `components/edit/`, `lib/select.ts` (what is selected),
`lib/drawn.ts` (what is under the finger), `lib/tools.ts` (the palette).

```console
node app/tools/edit-walk.mjs <url> <token-file> <out-dir> [touch]
```

writes a piece in a real browser and checks what the server got. It makes its
own pieces. Run it with and without `touch`, and look at the pictures.
