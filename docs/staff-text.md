# Staff text: where it is in the file, and what the sidecar says

The words printed above and below the staff: tempo words and metronome
marks, "rit." and "accel.", how to play, which instrument to change to.
`staff_text.py` writes them and has the rules; the measurements are in
`NOTES.md`, "Words above and below the staff". This is the contract for
anything that draws, hides or edits them.

The words come from the PDF's own text where it carries any (a file from a
notation program), and are read off the picture where it does not
(`scan_text.py`; `NOTES.md`, "Words off a scan"). Off a picture only words
from a closed list and metronome marks are written, and only where they were
read the same way more than once; anything else that reads as words is
*offered*: a doubt with the words and their bar, and nothing in the file.

## 1. In the file

Each text is one `<direction>` in the bar it stands over, in the part and on
the staff it stands at:

```xml
<direction placement="above" id="text-tempo-12">
  <direction-type><words font-weight="bold" font-style="normal">c.</words></direction-type>
  <direction-type><metronome font-weight="bold">
    <beat-unit>quarter</beat-unit><per-minute>34</per-minute>
  </metronome></direction-type>
  <direction-type><words font-weight="bold" font-style="normal">(in 8)</words></direction-type>
</direction>
<direction placement="below" id="text-expression-13">
  <direction-type><words font-style="italic">sim.</words></direction-type>
</direction>
```

- `id` is `text-<kind>-<n>`: kind one of `tempo`, `expression`,
  `instrument`; `n` counts from 1 through the file in file order
  (`staff_text.renumber`). The kind is a classing for hiding and nothing
  else: bold words on a page that sets its tempos bold are `tempo`, "To ..."
  and a named instrument are `instrument`, the rest `expression`.
- `placement` is where the page has it. `<staff>` is said in a part of more
  than one staff.
- `font-style` is always said (`normal` or `italic`): an engraver slants
  words over a staff if it is left out. `font-weight="bold"` and
  `enclosure="rectangle"` are said where the page has them.
- A metronome mark is a `<metronome>`; words before and after it ("c.",
  "(in 8)") are `<words>` in the same direction, in their order. A tempo
  word set directly over its mark is in the same direction. There is no
  `<sound tempo>`.
- **How long a "rit." lasts.** Where a drawn page has a dashed line after a
  text (`drawn_signs.lasting`), the text's direction ends with a group
  `<dashes type="start" number="1"/>`, and the line's end is a `<direction>`
  of its own that holds nothing but `<dashes type="stop" number="1"/>`. The
  end has an `id` of the text's kind (and a count of its own), so whatever
  hides or keeps texts by `id` treats both alike; it is no text, and no
  listing of a bar's texts has it (`texts.kind_of` is None for it,
  `staff_text.is_end` is true). It stands before the first note right of the
  line's end, or at the end of the bar; for a line over a multi-bar rest, at
  the head of the bar after it, because an engraver breaks such a rest where
  something stands inside it. Whatever takes out or moves a text calls
  `staff_text.mend_lines`, which takes out an end that has lost its other
  one: a line with one end is drawn to the end of the piece.
- A direction stands before the note it is printed at, or at the head of the
  bar. The bar is what is promised; the place within it is a hint.
- Rehearsal letters are `marks.py`'s and carry no `id`. Where a page's own
  text has rehearsal letters, the file's are set to them (moved, put in,
  taken out), each said in a doubt. Off a picture they are left alone.
- Bold off a picture is measured from how thick the strokes are and italic is
  not told: such a text says `font-style="normal"`.

### To hide them

The viewer does it on the copy it draws (`viewer.without`, by
`viewer.text_kind`): settings "Words beside the music", `hide=tempo`,
`expression`, `instrument`. The same function says what words without an `id`
are, and that D.C., D.S., Fine and Coda are never hidden. `viewer.on_side`
puts the two kinds that are not tempos all above or all below.
`staff_text.without(tree, kinds)` takes out only what Sheeets wrote.

### To draw them

`server/render.for_verovio` changes the copy that is drawn, never the file:
the `<measure-style>` of a multi-bar rest is moved after the bar's
directions (Verovio 6.4.1 reads nothing after it), words before a metronome
mark get a space, and a mark with words after it is written out as words.

## 2. The sidecar

`score.doubts.json` gains a `staff_text` block, `null` where no words were
found beside a staff or one engine read alone:

```json
"staff_text": {
  "items": [
    {"text": "c. ♩ = 34 (in 8)", "kind": "tempo", "page": 1, "box": [318.0, 412.5, 590.2, 447.0],
     "placement": "above", "measure": 0, "part": "P1", "written": true},
    {"text": "Tam-tam", "kind": "instrument", "page": 6, "box": [284.6, 2850.8, 402.5, 2885.4],
     "placement": "below", "measure": null, "written": false,
     "why": "it stands at no staff that was found on the page"},
    {"text": "Dark waters", "kind": "expression", "page": 2, "box": [301.0, 902.4, 498.0, 938.1],
     "placement": "above", "measure": 41, "part": "P1", "written": false, "offered": true,
     "why": "not one of the words known here"}
  ],
  "pages": [{"page": 1, "source": "pdf-text", "written": 34, "not_written": 0, "already": 3, "lyrics": 0}]
}
```

- `box` is pixels of the page as the first engine read it; `measure` the
  0-based index of the bar among its part's measures, `null` where not known.
- `source`, on a page: `"pdf-text"`, `"ocr"` (read off the picture) or
  `null` (neither). A page read off the picture has an `offered` count too.
- `offered`, on an item: read off the picture but not surely; it is not in
  the file, `measure` is where it would go and `why` says what is doubted.
- `instead_of`, on an item: words an engine had read off the picture in that
  bar, taken out for these.
- Doubts are of kind `staff-text`, none on a bar: one resolved a page for
  what was written (each text with its bar), one resolved where rehearsal
  letters were moved or an engine's words replaced, one open a page for
  texts not written (their bar is not known, or they stand at no staff that
  was found; the texts are the suggestion), one open for a row of words to
  sing, which is counted and not written, and one open a page for what is
  offered (`"suggestions": ["write in bar 42 'Dark waters'; bar 50 ..."]`).

### Which instrument

Some texts are asked about on their own, as a doubt of kind `instrument` on
the bar (`instrument_doubts.py`): a name two publishers use for two
instruments ("Bells", "T.B."), a change to something not on the list, and
words read off a scan not surely enough to write that look like a name. Only
on a percussion part. It carries `text`, `instruments` (keys of
`instruments.py`, the likeliest first, may be empty) and `written` (whether the
words are in the file). Taking it needs the one chosen:
`POST /api/versions/{id}/doubts/{index}/take` with `{"instrument": "chimes"}`.
The words stay as printed; what they mean is written beside them as
`<sound><instrument-change><instrument-sound>sheeets.chimes</…>`, and the same
words at the other bars asked about are settled with it. Unread words are
written as the instrument's short name.

## 3. Edits

A note edit leaves a bar's texts where they are. `duplicate-bar` does not
copy them and taking the second engine's bar keeps them (both as for a
rehearsal letter). `delete-bar` takes them with the bar.

The operation `text` (`edits.py`, with `sheeets/texts.py`) writes, changes,
moves and takes out one, and a rehearsal mark the same way. The bar panel of
the editor lists a bar's texts; a tap on a text on the page opens its bar.

| to | fields beside `op`, `part`, `measure` |
|---|---|
| say which instrument one means | `instrument`, a key of `instruments.py`; `""` is as the words read |
| write one | `text`, `kind` (`tempo`, `expression`, `instrument`, `rehearsal`), `placement` (`above`, `below`), `note` (stand at this note; the bar's head without it), `staff` |
| change one | `index` (its place among the bar's `texts`), and any of `text`, `kind`, `placement` |
| move it to another bar | `index`, `to` (a bar); it goes to the head of that bar |
| take it out | `index`, `remove` |

A dashed line stays with its text when the text is said differently, goes when
it is taken out or made a rehearsal mark, and stays through a move unless the
text then stands behind where the line ends. A bar taken out gives the end of a
line that stopped in it to the bar before.

A text is one line. A metronome mark in it is typed `1/4 = 120`, `1/8. = 60`
(the lengths as the palette labels them) or with the characters ♩ and ♪, and is
written as a `<metronome>`. Text that changes and stays the same kind keeps its
slant, weight and size. What holds a dynamic, a hairpin or a segno is no text
here, and a movement's heading belongs to front matter.
