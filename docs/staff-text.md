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
  `<sound tempo>` and there are no `<dashes>`.
- A direction stands before the note it is printed at, or at the head of the
  bar. The bar is what is promised; the place within it is a hint.
- Rehearsal letters are `marks.py`'s and carry no `id`. Where a page's own
  text has rehearsal letters, the file's are set to them (moved, put in,
  taken out), each said in a doubt. Off a picture they are left alone.
- Bold off a picture is measured from how thick the strokes are and italic is
  not told: such a text says `font-style="normal"`.

### To hide them

`staff_text.without(tree, kinds)` takes the directions of those kinds out of
a copy. The viewer does not offer it yet.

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

## 3. Edits

A note edit leaves a bar's texts where they are. `duplicate-bar` does not
copy them and taking the second engine's bar keeps them (both as for a
rehearsal letter). `delete-bar` takes them with the bar. There is no
operation that adds, changes or moves one.
