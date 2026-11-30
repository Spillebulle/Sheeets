# Doubts: choosing the bar that matches the page

Written 2026-11-30 by Claude, with the owner away. The owner's request, in
their words: "Could we also improve the doubts page, for example where the
engines disagree? Show both in a pop-up, or on the right list instead of
'right/wrong' buttons select which is correct of the options?" Every decision
below marked *(my call)* was made without them and can be overruled.

What was measured while building it is in `NOTES.md`, "Doubts shown as a
choice between bars (2026-11-30)".

## The problem

A doubt about a bar the engines read differently was answered Right or Wrong:
a judgement of the file with the alternative out of sight. The alternative
was there, as a line of text (`Bb4@0+2 Gb4@2+2`) and a button that took it
unseen. On the one real part proofread so far, 164 doubts of that kind stood
on 48 wrong bars, so two answers in three are "the file is right" and the
third is "the other one". Both have to be one tap, and both have to be made
*looking at the bar*.

## What was built

**The server draws each version of the bar.**
`GET /api/versions/<id>/doubts/<n>/choices` returns

```json
{"index": 97,
 "choices": [
   {"id": "file", "label": "As in the file", "doubt": 97, "take": false,
    "answer": "right", "svg": "<svg …>", "note": "", "differs": 5},
   {"id": "second-engine-bar", "label": "Second engine", "doubt": 97,
    "take": true, "answer": "taken", "svg": "<svg …>", "note": "", "differs": 2}],
 "scan": {"page": 1, "box": [0.5886, 0.1503, 0.775, 0.2166]}}
```

- `choices` is empty where the doubt has no alternative that can be drawn.
  Otherwise the first is always the bar as the file has it.
- A candidate with `take: true` is chosen with the existing
  `POST …/doubts/<doubt>/take`; any other with `PUT …/doubts/<n>` and its
  `answer`. **No new way of writing anything**: the route is read-only, and
  what a choice leaves in the feedback is what the old buttons left.
- `svg` is one bar (three where a bar goes in or comes out), engraved by
  Verovio with the clef, key and time in force. The notes and rests one
  version has and another lacks carry the class `differs`.
- `scan.box` is the bar on its scan page, as fractions of the page.

**A candidate is made by the function that takes it.** `offers.apply` is the
body of the `take` route, moved out; `choices.choices` runs it on a copy of
the file and cuts the bar out of the result. A drawing made any other way
could show one bar and write another. A test holds the two together.

**The screen** (`Review.svelte`, `DoubtRow`, `DoubtChoices`, `ScanCrop`,
`Compare`): the selected doubt opens into the bar cut out of the scan with
the versions under it as large cards; a tap on the one that matches is the
answer, and the next doubt to answer is selected by itself.

| the person taps | what is sent | what the feedback says of the bar |
|---|---|---|
| "As in the file" | `PUT` state `right` | right, as a **verdict** |
| a card that can be taken | `POST …/take` | right, as **taken** (a new version) |
| a card that can only be seen | `PUT` state `suggestion` | known **wrong**, still to fix |
| Neither | `PUT` state `wrong` | known **wrong**, still to fix |
| Page is unclear | `PUT` state `unclear` | left out of every count |

## Decisions

1. **In the list, with a larger view on request** *(my call)*. Looked at on
   the real part at 1440 x 900, 1200 x 1920, 1920 x 1200 and 390 x 844. A
   pop-up alone hides the scan and the reading, which are the context; the
   list alone is too narrow for a bar of sextuplets on a desktop. So the
   cards are in the list, and a button (or Enter) opens the same thing
   larger. The larger view **stays open from doubt to doubt**, so a list can
   be gone through there with the number keys.
2. **The bar is cut out of the scan and shown above the cards** *(my call)*.
   On a phone the scan pane is another tab, and on a desktop a bar on a full
   page is a centimetre wide. Without the crop the choice is between two
   drawings and a memory of the page.
3. **An upright tablet gets its own layout** *(my call)*: scan and reading
   side by side above, the doubts across the full width below, where the
   cards lie side by side. Three columns at 1200 px left the scan 200 px
   wide.
4. **No answer without a look.** A row that is not open has no buttons (it
   had Right and Wrong before). The keys do nothing until the choices of the
   selected doubt have arrived.
5. **No "accept all".** The bars one of the second engine's other readings
   holds as the file does (group 4 of `review.order`) get a heading that says
   how many there are and what was measured of such bars (118 of 121 right),
   and are then answered one by one like any other. A key that claims a bar
   nobody looked at is worse than none.
6. **Undo is the last choice, then the one before it.** An answer goes back
   to what it was. A take made a version; undoing it makes the version it was
   made from current again (`PUT /api/pieces/<id>`), where the doubt is open
   and nothing is claimed of the bar. The version that was made is kept, as
   every version is. The list of choices lives in the page: after a reload
   the versions are in the editor's list as before.
7. **A bar that cannot be taken can still be shown** *(my call)*. Where the
   second engine read the bar under another clef, key or time, `take` refuses
   (it always did, with a 409 after the press). The bar is drawn from the
   second engine's own file, under its own clef, and choosing it is the
   answer `suggestion`. On the real part that is 70 of the 116 bars with a
   second reading.
8. **Another doubt's offer on the same bar is a card too**, taken on the
   doubt that offers it. A doubt that is a record of something done is shown
   no other doubt's offers.
9. **Neither** marks the bar wrong and the line that says so carries "Fix in
   the editor", which opens `#/edit/<piece>/<doubt>` on that bar.
10. **The warnings fold away.** Nine warnings filled the doubts pane and left
    150 px for the doubts.

## What it does not do

- **The first engine's second reading is not a card.** It is not kept on the
  server (only whether it differed is, in `reread_differs`).
- **A suggestion that is only words is not drawn**: "read this bar in the
  key 0", a notehead of another shape, a two-bar repeat. Those doubts are
  Right / Wrong / Suggestion is right / Unclear, with the reading's own words
  open above the buttons.
- **A bar's place on the scan is the first engine's.** Where its reading does
  not line up with the file's bars there is no box, and the doubt says to
  look for the bar on its page. The boxes are taken to be pixels of a PDF
  page at 300 dpi, or of an uploaded image as it is; a page whose boxes do
  not fit a page that size gets none rather than a wrong one. A page the
  engine was given at another size (the pixel cap) is such a page.
- **A multi-bar rest is drawn as one bar.**
