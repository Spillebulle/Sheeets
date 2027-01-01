# A piece of several printed parts, laid out like its original

The owner: "I want it to reflect the original, with some kind of option to split it into separate parts. But that would make a new piece"; "just when it's actually
split ... if in the same staff it should be that way in our reading too".

## What is seen
- Separately printed parts follow one another in the original's order, each on pages of its own with its own name, title and bar numbers. Staves of one system stay together.
- A piece without the reader's mark looks as it does today, to the byte.
- "Split into separate pieces" among the piece's actions, saying how many it makes; "Make it a piece of its own" for one. Each takes its pages of the original, its doubts and its
  markings along. The piece it came from is not changed.
- Play plays the part on the screen.

## What the file says
- `identification/miscellaneous/miscellaneous-field name="sheeets-printed-parts"`: JSON, the original's order, `[{"parts": ["P2", "P3"], "title": "", "number": 1}]`.
  Two entries or more, every part in exactly one; anything else counts as no mark.
- A bar that only makes a part as long as the others has `id="filled-<part>-<place>"`; only the beginning counts. Such bars stand at a part's start or end, and are never drawn,
  counted, played or printed as the part's. One written into loses the id.

## How
- **Server and desk.** `printed.py` (a leaf) reads the mark and gives one printed part alone. `viewer.Print` gets `sheet` (which printed part, none for an ordinary piece); every
  method of it works on that part's own file, so the kept pages, the desk's views and the quick line of a press work as they are, keyed by the print. A layer above joins the parts'
  pages: number of pages, and for each page its first bar and whose it is. Bars and notes keep the ids they have in the whole file (`m-0-<bar>` the system's bar, `n-<part>-...`).
- **App.** One `Drawing`, one set of markings, one edit history. Beside `starts` a page has `whose`; a page is found by its bar and its part. A staff on a page is counted from the
  part's first staff in the file. An ordinary piece has no `whose`, and not a step more is taken for it.
- **Edits** that go through a score go through the printed part (`alone`, as now).
- **55 parts**: each is laid out by itself (0.1 s against 9.5 s together), and a new version lays out again only the part that changed.

## Order of work
1. `printed.py`, `Print.sheet`, whole pages and index (server). 2. The desk: page, edit, save. 3. The app: whose page, Play, Edit, Check, print. 4. Splitting, with pages, doubts and
markings. 5. Playback of the part shown. 6. Speed with 55 parts; pictures on phone, tablet and desktop for the owner.
