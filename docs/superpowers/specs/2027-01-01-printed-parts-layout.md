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
- **Whole pages (done)**: `papers.py` (a leaf) reads the mark (`groups`) and gives one printed part's own file (`alone`: its parts, the very bars of the whole, filling bars behind its
  end left out, those before its beginning kept so that a bar has one place in both; root marks `sheeets-before`, `sheeets-lead`). `viewer.Print.pages` lays out paper after paper and
  stamps each page (`data-paper`). `viewer.index_of` adds `whose` (per page) and `sheets` (per paper: `parts`, `staff` = its first staff in the whole file, `first`, `bars`, `numbers`);
  the boxes' staves are counted over the whole file. Ids: the system's bar is `m-0-<bar>`, a note `n-<part in the whole file>-<bar>-<n>`. No mark: to the byte as before.
- **Desk**: per paper a `Desk` of its own on a shelf of its own (source: `papers.alone`; index: the paper's slice of the version's; page: the page's number among all), fed only the
  edits of its parts (and those of the whole file). So `drawn`, `line`, `settle`, `plain` work as they are and cost what one part costs. The desk above replays the whole file for what is
  told (bars, flags, selection), tells only the bars of the paper shown, finds page -> (paper, its page), and joins `starts`, `whose`, `sheets`. A paper with no edit is not
  touched. `one_page.window_tree` gives notes their ids with `sheeets-before` added, and the page that begins at `sheeets-lead` is the paper's first (head, time shown).
- **App**: one `Drawing`, one set of markings, one edit history. Beside `starts` there is `whose`; `span` ends at the paper's end and `pageOf` is asked with the part: `drawing.svelte.ts`,
  `handover.ts` `deskPage`, `places.svelte.ts` (31, 208), `spans.ts`, `line.ts`, `kept.ts`, `entries.svelte.ts` 512, `PlayPanels` 118, `flat.worker.ts` 239. A staff on a page counts from
  `sheets[k].staff`. An ordinary piece has no `whose`, and not a step more is taken for it.
- **Edits** that go through a score go through the printed part (`alone`, as now).
- **55 parts**: each is laid out by itself (0.1 s against 9.5 s together); a new version should lay out again only the part that changed (keep a paper's pages by what is in it).

## Order of work
1. `printed.py`, `Print.sheet`, whole pages and index (server). 2. The desk: page, edit, save. 3. The app: whose page, Play, Edit, Check, print. 4. Splitting, with pages, doubts and
markings. 5. Playback of the part shown. 6. Speed with 55 parts; pictures on phone, tablet and desktop for the owner.
