# CLAUDE.md

Guidance for Claude Code working in this repository.

## What this is

Sheeets takes a scanned score and writes out one part as its own sheet music.
`README.md` says how to use it; `NOTES.md` is the engineering log — every
threshold in the code has a measurement behind it there, and most of them exist
because something plausible was wrong. Read `NOTES.md` before changing a number
in `detect/`, `crop.py` or `reflow.py`.

## Production: the owner's daily driver — from 2026-12-19, read this first

The owner said on 2026-12-19: "I have started using Sheeets as my daily
driver now for notes, so be really careful." `https://sheeets.blarrowtv.com`
(stacks 60 and 61) is no longer a test server. What that means:

- **Protected pieces.** A piece whose title contains "Horror show" or
  "Mnemosyne phrases" is never edited, rescanned, re-versioned, marked or
  deleted, not even for a test. Reading it (GET) is fine. Seven such pieces on
  2026-12-19.
- **No testing on live pieces.** Every other piece may be read and
  duplicated for measuring, but tests run on a duplicate, a throwaway stack on
  a port of its own, or a local server (`sheeets-shots`), never on the live
  data. At most one queued job per worker; the owner's uploads go first.
- **Only the lead deploys**, with `tools/release.py`, and only while
  `/api/health` says `"running": 0`. Watchtower pulls nothing here: the
  images are built on the servers.
- **What a deploy does now**, besides build, smoke test and live check: it
  opens the library and a sample (every protected piece and the three newest
  others: piece, markings, scan page 1, version, page 1 drawn — GETs only),
  tags the running images `sheeets:previous` and `sheeets:gpu-previous`,
  snapshots the database inside the running server
  (`/data/snapshots/release-<time>-<old>-to-<new>.db`, SQLite's backup
  routine, integrity checked), starts the new image's server on a copy of
  that snapshot in a throwaway container with the live volume read-only and
  refuses if a table or column went or a table lost rows, and after the deploy
  opens the same pieces and fails if any piece is gone, a check that answered
  before no longer does, or markings went with no change recorded.
- **Rollback:** `python tools/release.py --rollback` puts `sheeets:previous`
  (and `sheeets:gpu-previous`) back and redeploys, after its own snapshot; the
  replaced image stays as `sheeets:rolled-back`. The database is not touched:
  the schema only ever grows (`tests/test_snapshot.py` holds every migration
  to an added column with a default, no drop or rename, and no new column on a
  table written by position), so the older server runs on it. Putting a
  snapshot back loses everything the owner did since it was taken: only with
  the owner's OK, stack stopped, the snapshot copied over `sheeets.db`, its
  `-wal` and `-shm` removed.
- **Backup.** The server writes a consistent snapshot every six hours
  (`SHEEETS_SNAPSHOT_HOURS`, eight kept) into `/data/snapshots`. Duplicati on
  pancake backs up all of `/var/lib/docker/volumes` (the volume
  `sheeets_sheeets-data` with it) to Google Drive every night at 01:00 Oslo
  time, encrypted, kept daily for a week, weekly for four weeks, monthly for a
  year; 42,990 files of Sheeets' volume in the backup of 2026-12-19 (10.2 GB of
  blobs, a 25 MB database). No restore has ever been recorded in its log.
  `NOTES.md`, "The daily driver: backups and safe releases", has the details
  and what is still open.

## Where this is going — decided 2026-11-10, read this first

The owner restated the goal on 2026-11-10, and it is **not** the one the
paragraph above describes. Everything below this section was written for the
old goal (one part out of a score) and is still true of the code it describes;
this section says what the code is now *for*.

1. **Ingest any image or PDF of sheet music and reproduce it, whole, in a
   common notation format.** One format first — **MusicXML** — and others
   later as exporters that read it (MIDI, MEI, LilyPond, PDF). MusicXML was
   chosen because the retype half already produces and checks it, and because
   MuseScore, Sibelius, Dorico and Finale all open it.
2. **Accuracy above everything, and doubt is surfaced, not resolved.** Where
   the reading is uncertain the user is to be *asked* (eventually in an app
   built around this). Until the app exists, every doubt goes into a
   machine-readable sidecar next to the MusicXML, with the bar, the reason,
   and the candidate fixes where there are any.
3. **Ingest as is.** No automatic musical edits. Padding a system with rests,
   changing a rest's length to fit the bar numbers, trimming an over-long bar
   — under this goal those are *suggestions* in the sidecar, not changes to
   the file. Structural repairs that only stop an engraver crashing are still
   allowed, still reported.
4. **Pulling one part out of a score is no longer an ingest feature.** It
   becomes an operation in the later app's editor, on the output file.
   `extract`, `--part` and `retype` stay and stay working, but they are not
   where new work goes.

What this changes in practice:

- The product is the MusicXML for the whole page. The engraved PDF is a
  *preview* to put beside the scan.
- The new entry point is `sheeets transcribe` (`transcribe.py`), which keeps
  every part the engine read instead of selecting one.
- Accuracy has to be measured at the level of **notes**, which nothing here
  did before: bar counts and bars-that-add-up cannot see a wrong pitch.
  `tools/roundtrip.py` engraves music whose every note is known, puts it
  through the pipeline, and scores what comes back. See `NOTES.md`, "Scoring
  notes, not bars", for what it measures and — as important — what it cannot.
- The fleet is ten percussion and timpani cases. It remains the regression
  net for real paper and says nothing about pitched music, chords or piano.

### The transcribe half, as built on 2026-11-10

Four modules, all new, and one tool:

| module | what it is |
|---|---|
| `notes.py` | MusicXML as notes (onset, length, spelled pitch per staff per bar) and `compare`, which lines two scores up bar by bar and counts. Pure functions. Used two ways that must not be confused: against a known answer it is *accuracy*; between two readings of one page it is only *agreement*. |
| `render.py` | Preparing a page for the engine: `levels` (lighting divided out, greys stretched), `fitNN` (resize until staff lines are NN px apart), registered by name like detectors. Photography, knows nothing about music. |
| `transcribe.py` | The wiring, and the doubts: join pages part by part, read each page several ways, vote, check, write MusicXML + `.doubts.json` + a preview PDF. |
| `tools/roundtrip.py` | The benchmark: sixteen generated cases, four kinds of input. |
| `two_engines.py` | Two engines on one score: the first writes, the second's disagreements become doubts, its notehead shapes are copied where both read the note. |
| `tools/percussion.py` | Percussion from PDMX (`tools/percussion_pick.py` chooses it), engraved and read back. A ceiling, on music people wrote. |
| `rest_counts.py` | The count printed over a multi-bar rest, read off the page and written in or said. |
| `tools/rolls.py`, `tools/rests.py` | Rolls and multi-bar rests of an engraved set counted against the key: the note totals see neither. |

How a page is read, in order, and why each step is there — every one of
these has a section in `NOTES.md` with the measurement:

1. **A PDF is rendered at the resolution that puts 30 px between staff
   lines**, capped by pixels, instead of rendering at 300 dpi and enlarging.
   Enlarging a raster made a small-print score read *worse* than leaving it.
2. **Each page is read three ways** — `levels-fit25`, `levels-fit30`,
   `levels-fit20` — because different preparations make different mistakes:
   on the simulated scan the best single reading has 8 bars wrong of 510 and
   only 2 are wrong in all three.
3. **The main reading is chosen per page**: the first that the engine
   returned anything for. Audiveris can crash on one preparation of a page.
4. **A part's multi-bar rest counts are set to what the page prints**
   (`barnum`, `reconcile`) — every reading, before they are compared. Called
   with `pad=False`: a count read off the page is a reading, but bars nobody
   read are *not* put in as rests here the way `retype` does. The shortfall
   is a doubt and the file stays short.
5. **A time signature its bars disagree with is corrected**
   (`metre_doubts`), but only to a length that is a metre.
6. **`combine` votes bar by bar**: only a reading whose bar adds up may vote,
   the most common version wins, the main reading wins a tie.
7. **Two checks on the key**, neither of which changes anything: a key that
   lasts one system and changes back (`signature_doubts`), and a key first
   seen at the head of a system with no change read on the line before
   (`late_key_doubts`) — the engine misses a mid-line change of key and picks
   it up a line late, with every bar adding up.
8. **Rehearsal letters are read off the page and put in**, for a single-staff
   part only, by `marks.py` and `retype._place_marks` exactly as `retype`
   uses them. A refusal names the letters in its doubt.
9. **Text is listed, not checked** (`text_doubts`): titles and names once, a
   lyric or a non-word beside the staff at its bar. Nothing is removed.
10. **On a score the printed bar numbers are a check only** (`_score_numbers`).
11. **A page where every staff has a percussion clef is read again for drum
   notation** (`drum_reader`). The setting finds x-noteheads and invents
   them on pitched music, so it is never left on.
12. **One staff to a system read as several parts is joined**
   (`join_one_instrument`) when the labels can be one instrument, and
   listed when they cannot.
13. Everything doubtful is written to the sidecar; a bar settled by a vote is
   still listed, and a doubt that names no bar (missing bars, a failed page)
   is counted separately in the summary.
14. **The front matter is read off the page and written in**
   (`front_read.py` reads, `front_matter.py` keeps; `front_matter_of` in
   `transcribe.py` is the one hook, called last so it can change no note):
   title, subtitle, composer, arranger, words by, the part's name, the
   copyright line, a dedication, each movement's heading, first bar and
   tempo word. Written where surely read (a resolved `front-matter` doubt),
   offered where not. Contract for anything that draws it:
   `docs/front-matter.md`. Benchmark: `tools/frontmatter.py`. Figures and the
   real pages read by eye: `NOTES.md`, "Front matter".
15. **The words above and below the staff are written at their bars**
   (`staff_text.py`; `staff_text_of` in `two_engines.py` is the one hook,
   after front matter, two engines only): tempo words and metronome marks,
   "rit.", how to play, changes of instrument, as
   `<direction id="text-<kind>-<n>">`. What a text says comes from the PDF's
   own text where it has any; off a picture it is read (`scan_text.py`), and
   only words from a closed list and metronome marks, read the same way more
   than once, are written. Everything else that reads as words is offered: an
   open doubt with the words and their bar. Which bar comes from the first
   engine's boxes either way. Contract: `docs/staff-text.md`. Figures:
   `NOTES.md`, "Words above and below the staff" and "Words off a scan".

Rules for working on it, each learned by getting it wrong the same day:

- **Run `tools/roundtrip.py` before and after, on at least clean and
  photocopy.** It is to this half what the fleet is to the other, and it has
  already reversed two "obvious" improvements: blurring the grain off a page
  (two points *worse* on clean input) and sharpening a soft one (nothing).
- **A roundtrip figure is a ceiling.** Generated music, one engraver, simulated
  damage. Never quote one as what real paper will give. The README says this
  where it quotes them; keep it there.
- **Do not blur.** The engine wants edges. `clean` and `soft` are registered
  only as the record of that.
- **A size is a staff size, not a multiplier**, and there is a pixel limit
  (`AudiverisRecognizer.max_pixels`, raised to forty million by a constant
  that is not in Audiveris's documentation). Past the limit the engine writes
  nothing and exits 0.
- **Two readings that both add up and differ are not a majority.** The main
  one stays and the bar is a doubt. Do not make `combine` braver without the
  benchmark saying so: plain two-of-three voting was *worse* than the best
  reading alone.
- **MusicXML writes a multi-bar rest as N measures.** Do not expand it again.
- **Nothing from `transcribe` has been compared note for note with a real
  page.** The fleet has no answer key. Until some real pages are transcribed
  by hand and checked in beside the fleet (outside the repository), every
  real-paper claim about this half is a count of doubts, not an accuracy.
- **Set a thing to what the page prints; never put a thing in because a
  count wants it.** A rest's printed length and a metre the bars themselves
  spell out are readings and are applied, listed. Padding rests, a "probable"
  key, a trimmed bar are edits and are suggestions. If a new correction does
  not fall clearly on the first side, it is a suggestion.

### Two engines, from the evening of 2026-11-10

**Since 2026-12-04 Audiveris is left out unless it is asked for** (`thorough`:
`--thorough`, "Check more thoroughly" in the app, a column of the job; the
library's own default is still True). Copisteria reads every page twice and
each bar the two readings hold differently is a `second-reading-differs`
doubt that offers the other bar (`again/as-compared.musicxml`, kept as
`again.musicxml`, taken as `second-reading-bar`). Audiveris is then asked only
where Copisteria reads nothing or its parts come apart from page to page. The
owner had never seen it be right; `NOTES.md`, "Is the second engine worth its
time?", has what is lost (34 notes of 17,314 of scanned piano, 0.2 to
1.7 in a hundred of engraved percussion, and a quarter of the wrong bars named there). With `thorough`, a bar
Audiveris read nothing in is said to be unchecked, a line at a time, and is
no `engines-differ` doubt (`nothing_read`; "(empty)" in a doubt's *detail* is
the notes the file lacks, its bar is the suggestion). Everything below that
speaks of Audiveris as a witness is about `thorough`; the key as printed has
the second reading as its witness otherwise.

`two_engines.py` is what `sheeets transcribe` runs when both engines are
installed: **Copisteria writes the file, Audiveris checks it.** Copisteria is
an external program (`copisteria` on PATH, a `.cmd` in `C:\Users\spill\tools\bin`
that runs it from its own venv with checkpoints forced to weights-only loading;
`CopisteriaRecognizer` in `recognize/engines.py`). Measured against real answer
keys (`NOTES.md`, "A second engine"): 96 real piano systems 0.868 against
Audiveris's 0.576; and every bar Copisteria got wrong was a bar the engines
read differently, while all 90 bars they agreed on were right. So:

- **Read the held-out figures before believing any of the rules below**
  (`NOTES.md`, "Held-out piano systems (2026-11-13)"). Every rule here was
  measured on the same 100 real piano systems (OLiMPiC dev), where the chain
  adds 196 notes to Copisteria's 4,911 of 5,691. On 100 systems from the test
  split that no rule had seen it adds **22** to 4,880 of 5,453: 15 bars
  changed, 10 better, 3 the same, 2 worse. The rhythm rebuild and the partial
  line-up, +209 on the first hundred, changed nothing there. No rule is net
  harmful; none is worth what the first hundred said. And bars the engines
  agree on are *not* all right: 10 of 285 wrong held-out (2 of 256 before).
  What did hold: the review order (AUC 0.748 against 0.754). Of 44
  held-out wrong bars with no doubt, 35 sat in systems never compared; the
  stave matching below leaves 9 unsaid and 8 in lines said unchecked. That test
  sample is now spent; a new rule needs systems neither hundred has.
- **Almost nothing is swapped.** Taking Audiveris's bar where only it adds up
  scored 0.867 against 0.868, and eleven other selection rules lost on at
  least one set (`NOTES.md`, "Where the wrong notes come from"). The second
  engine produces doubts (`engines-differ`, with its version as the
  suggestion), with the listed exceptions below:
- **A fuller bar is taken** (`take_fuller_bars`, 2026-11-12): where
  Audiveris's bar holds every note Copisteria wrote *and more*, adds up, its
  readings agree, and clef, key and time are the same. 157 of 158 such bars
  were better against the keys; the unguarded version made 13 of 33 piano
  bars worse. The doubt stays, marked resolved, with Copisteria's version.
  Do not loosen the guards without all five sets.
- **Copisteria reads a page twice when the engines differ** (`read_again`,
  `--detector 2m`, about 20 s a page). Its second reading is never the file
  and never votes (a vote was worse on a bar in every percussion set). It
  does two things: a differing bar where the two Copisteria readings also
  differ goes first in the review order (`reread_differs`; AUC 0.73-0.83
  against 0.38-0.63 for confidence alone), and where the second reading's bar
  is exactly Audiveris's and holds no fewer notes, it is taken and listed
  (`take_second_readings`; 54 bars on the benchmarks, 53 better, none worse
  against a key that has the bar). Resizing the page is *not* a second
  reading: 0 of 632 bars differed.
- **Noteheads.** Copisteria has no x-notehead class;
  where both engines put a note at the same time on the same line, Audiveris's
  head shape is copied, and that is listed.
- **A file whose parts come apart is Audiveris's** (`uneven_grouping`): when
  Copisteria's pages hold different numbers of parts and Audiveris read the
  same number on every page, Audiveris's file is written, with one
  `second-engine-wrote` doubt.
- **The frame is set to what the page prints** (`frame.py`, `set_frame`,
  2026-11-12), first of all, from Copisteria's own detections: a printed time
  signature the file's bars were stretched to avoid (72 bars the page's, 0 the
  file's), a clef change the file lacks (18 of 18), a tuplet with no number
  or bracket anywhere in its bar written plain (13 of 13). Each is a resolved
  `written-as-printed` doubt. Bars the two Copisteria readings wrote under
  different times are kept out of `take_second_readings` (`timed_apart`);
  two other guards lost notes. `deskew-levels` as the main reading lost on
  photocopies and is not used.
- **A bar's rhythm is rebuilt from Copisteria's own heads and beams**
  (`rhythm.py`, `rhythm.as_read`, run in `set_frame`, 2026-11-13). Two things
  are written in, each a resolved `written-as-printed` doubt holding the bar
  the file had: triplets, for a voice that is all one value beamed in threes
  (13 bars, 13 better), and the printed values, only where the file's bar
  does not add up and the reader called nothing a tuplet (91 bars, 90 better,
  1 same). No note is made or moved on the staff. On the 100 real piano
  systems: 4,930 → 5,075 of 5,691 (5,107 with `lineup.py`). Everything else it can rebuild is a
  `rhythm-as-printed` offer (35 of 56 better, 18 worse — which is why).
  Quintuplets and septuplets were invented, not found. Do not loosen without
  the piano systems.
- **A page's reading is lined up with the file's bars in part where it
  cannot be whole** (`lineup.py`, behind `witness.tokens_by_bar`): the frame,
  the rhythm and the witness all need it, and it used to refuse the whole
  page (13 of 100 real piano systems, half the fleet's pages). Only where
  the counts leave exactly one arrangement and its heads match the file's
  notes in two of every three bars; a bar left out is *unknown*, not a rest.
  On 643 pages that lined up before, 0 of 18,079 staff-bars differ. Do not
  loosen it without both of those checks: a wrong line-up rewrites a bar from
  another bar's heads.
- **A dropped bar is put in** (`dropped_bars.put_in`, 2026-11-13): where
  Copisteria's own barlines show a bar its file lacks, they count exactly
  Audiveris's bars on that line, the place is certain, and Audiveris's bar is
  settled, adds up and has the same clef, key and time. One part, one staff.
  56 bars, 56 the key's; unguarded, bars with notes were 0 right of 5. A
  resolved `bar-put-in` doubt; later bars are renumbered. Where a guard
  fails, the `missing-bars` doubt carries Audiveris's bar as the suggestion.
- **A rhythm two readers doubt is Audiveris's** (`take_agreed_rhythms`): same
  pitches in the same number, only the rhythm differs, Audiveris settled and
  adding up, and either Copisteria's bar does not add up or its own second
  reading differs. 41 bars, 41 better — on engraved percussion only. It has
  never fired on real paper; it is the first rule to remove if a real key
  disagrees. Without the second-reading witness it was 24 better, 5 worse.
- **Audiveris's other readings are held against each differing bar**
  (`checker_marks`, `Doubt.checker_agrees`): where one of them is exactly
  Copisteria's bar, the doubt says so and goes last in the review order,
  unless Copisteria reread the bar differently. 118 of 121 such bars were
  Copisteria's right (32 of 34 on real piano) — not clean enough to resolve,
  so it is order and wording only. Audiveris being unanimous, adding up, or
  agreeing with itself across a page predicted nothing and is not used.
- **Staves the engines count differently are matched by their notes, and
  what cannot be matched is said** (`match_staves`, `as_one_staff`,
  `not_checked_doubts`, 2026-11-13). Two staves are one staff when they share
  at least 5 notes, at least a fifth of the smaller staff's, and 3 times what
  either shares with any other; all matches run top to bottom or none is
  used. Matched staves are compared bar by bar; a line of an unmatched staff
  is one `not-checked` doubt, a bar there that Copisteria reread differently
  is `second-reading-differs`, and `readings.bars_unchecked` counts them.
  Doubts only: no file changed on any set. Wrong bars with nothing said:
  46 → 3 on the first hundred piano systems, 44 → 9 held-out (run once);
  about half the added per-bar doubts are on right bars. Looser numbers
  mis-matched staves (2 and 7 wrong matches); do not loosen them without the
  identity check in `NOTES.md`, "Systems nothing was compared on". The taking
  rules, `repeat_signs.forgive` and `fill` pair staves by position and must
  not run across differing stave counts.
- **Dynamics stand at the note they are printed at** (`dynamics.py`, hook
  `two_engines.dynamics_as_printed`, 2026-12-02; counter `tools/dynamics.py`).
  The first engine reads them well and places them by two fixed rules that are
  wrong on real parts: the nearest staff (so five to seven bars late where
  lines are close) and the next note right of the middle (so a wide one is a
  note late, or after the last). The page's own way of lining them up is
  learned from all of them. On a scan they are only moved, to an *earlier*
  note or back under the line above; on a drawn page they are also put in,
  renamed and taken out. The real part: 112 -> 132 of 132 right, 3 invented
  -> 0. Do not add moves to later notes, or moves over half a space where the
  alignment is unknown: each made a wrong one on real paper.
- **Words off a scan** (`scan_text.py`, 2026-12-02; benchmark
  `tools/stafftext.py`, with the first engine on the GPU). The list is the
  rule: a line is written only if every word of it is in `LEXICON`, one of
  them says something alone (`TELLING`), and two readings at two sizes are
  the same words. Do not write a line for being read confidently, and do not
  write part of one: a sure line with an unread one close over, under or
  beside it is an offer (`_whole`). A metronome mark is found by its equals
  sign and never by reading; its note is told by shape, its number by three
  sizes and by the holes in the figures (`holes_agree`: "90" was read "20" at
  three sizes of five). A word added to the list is added because a page
  printed it and never to a benchmark's words. Where the page's staves were
  not found, the engine's boxes are the staves (`all_staves`); without that
  texts went to the next staff's bars. How bold a word is off a picture is
  measured and not trusted alone: where it and the words do not agree and it
  would change the staff, the text is an offer.
- **The key signature is set to what the page prints** (`frame.keys_as_printed`,
  `two_engines.set_keys`, 2026-11-13; after the second engine is read, before
  the comparison): only where every staff of the line opens with the same
  signature in Copisteria's detections, no other signature box is on the
  line, Audiveris has that key on every staff of that line, and the file
  states no change later in the line. Notes with no accidental of their own
  are respelled; a resolved `written-as-printed` doubt per part per line.
  Tuned on the fresh hundred (`work/olimpic-fresh`): 4,993 → 5,137 of 5,965,
  28 bars better, 4 same, 0 worse. On 100 unread test systems
  (`work/olimpic-test2`, now spent) it fired once: 4 bars, 4 better, +15.
  Nothing changed on the first hundred, held-out, engraved sets or fleet. Do
  not drop the Audiveris guard: without it a line in 4 flats becomes 5 sharps.
  Two wrong bars lost their only doubt by it (they were listed only because
  the whole line differed by key).
- **A system is not handed to Audiveris** when the staves differ: 166 → 162
  fresh, 332 → 311 first hundred, 413 → 366 held-out. `offer_other_staves`
  puts Audiveris's reading on the existing staves doubt as a suggestion only.
- **A file of several printed parts is read as the parts it holds**
  (`several_parts.read`, in front of both readers, 2026-12-31; `NOTES.md`,
  "Several printed parts in one file"). `sheets` cuts a sheet of cards or of
  two facing pages; a part printed twice is in the reading once, its other
  print a second reading of it (`beside`). `printed_parts.split` tells from the
  heads of the pages where another part begins; each is read on its own and
  they stand under one another, each from the bar its own page prints, filled
  at its ends only with bars whose ids begin `filled-`, all of it said
  (`several-parts`, `sheet-cut`, `part-begins-later`). Only then does a page's
  span in the sidecar carry `part` (and `box`): look a bar up through
  `page_spans`, never by its index alone. `printed_parts` in the sidecar, and
  the same in the MusicXML (`sheeets-printed-parts`), is agreed with the app:
  every part id in exactly one entry, in the order printed. One staff stays one
  part however many instruments it names. A file of one part goes to the
  reader with the very arguments it came with.
  **In the app such a piece looks like its original** (`papers.py`, the owner,
  2027-01-01): part after part, each laid out, edited and played by itself, so
  a bar is found by its place *and* its part, never by its place alone; a
  piece without the mark must stay to the byte as it was. Made into pieces of
  their own only on request (`server/split.py`). `NOTES.md`, "A piece of
  several printed parts looks like its original".
- **The ink is the witness for what the first engine has no class for**
  (2026-12-31; `NOTES.md`, from "Rests of many bars that were lost" on). Each
  of these looks at the picture itself, between barlines the reading kept, and
  writes only what stands there: `rest_cells` and `rest_signs` (a thick line,
  or the old block signs), `rest_run_in` (a long rest run into the bar of music
  beside it: 34 on 25 of 153 pieces, silent), `repeat_shape` and `sign_bars`,
  `slashes`, `waved`, `octave_ink` (a pedal mark is not an 8vb), `drum_clef`.
  A shape rule is tried on every allowed piece and every find looked at before
  it may write. A bar put in gets an id that begins `witness.PUT_IN`, and every
  doubt, movement, word and page span moves with it (`two_engines.bars_put_in`).
- **The reading is held against the page once more as it ends** (2027-01-01;
  `NOTES.md`, "What was wrong and said by nothing"). `line_numbers` holds the
  numbers printed at the lines against the bars the file ends with: a doubt about
  missing bars is resolved only there, and it runs last, so a step that puts bars
  in goes before it. A later step that lines the reading up with the file's bars
  reads `witness.READ_AS` on a bar written from several of the reading's. A sign
  that sends the player on (`jumps`, `jump_shapes`), a final barline inside a part
  (`end_lines`) and a stroke at a stem's tip (`strokes`) each need their own ink.
  Text in a music font is never text. Many doubts of one cause are one doubt with
  its bars listed (`grouped`), which the app shows at each bar.
- **Two staves under one instrument's name are one part** (`transcribe.one_player`),
  and a head under a beam that goes between them has its height from its own box
  (`other_staff`), only where the engine's is a staff off.
- **One unread count may be solved for, never a read one changed**
  (`rest_by_marks`, as `reconcile` does with the lines' numbers): three boxed
  bar numbers or more after it agree, all before it right.
- **One review order over every doubt** (`review.py`, a pure leaf; the sidecar
  carries `review_order`, the API a `rank` per doubt computed at request
  time): bars or a page the file lacks, bars Copisteria read two ways, other
  open doubts on a bar by confidence, open doubts naming no bar,
  checker-agrees bars (last even if reread differently), then records of
  changes and text. First doubt on a wrong bar: 5 → 63 files of the fresh
  hundred, 2 → 57 of the first. Promoting a doubt by its kind's precision
  lost on both hundreds; do not.
- **The tuning set is `work/olimpic-fresh`** (100 dev systems, same songs as
  the first hundred). Both test-split hundreds are spent. On the second one
  the rules before the key rule added 14 notes to 4,775 of 5,928, 11 bars
  better and 5 worse, and `clefs_as_printed` made 2 bars worse (-16): its
  "18 of 18" is an engraved-and-tuned figure.
- **The older rules on unseen systems, and two guards** (`NOTES.md`, "The
  older rules, held to a second witness (2026-11-13)"). A third unread
  hundred (`work/olimpic-test3`, spent): Copisteria 5,243, chain 5,265 of
  5,933; 15 bars better, 4 same, 4 worse. The chain adds about twenty notes
  in six thousand on unseen systems (+22, +29, +22). `take_second_readings`
  lost notes there for the first time (5 better, 3 worse, -14); over three
  unseen hundreds it is 18 better, 4 worse, all four an octave line both
  witnesses missed. It is the first rule to re-measure, on a fourth sample.
  Two guards, each tuned on one test2 system and firing on nothing else:
  printed values are offered (`rhythm-as-printed`), not written, where
  Audiveris holds the file's bar note for note (`agreed_bars`); a clef not
  level with the staff's notes is not set and is a `detections-differ` doubt.
  The second engine is now read before `set_frame`. Time as printed, agreed
  rhythms and dropped bars have never changed a bar on 500 real piano systems.
- **Percussion, measured out on 2026-11-14** (`NOTES.md`, "Percussion: where
  the wrong notes are, and what was done"). Of 1,126 notes lost on the
  engraved set, only about a seventh sit in bars where Audiveris or the
  second reading holds the key's bar; the rest is in no reading. Eight
  pieces carry 80% of it. A tuplet whose extent the page marks
  (`rhythm.marked`, 5:4 and 7:4 too) was 29 bars of 29 better on the tuning
  pieces and 2 better, 2 worse on unseen ones, so it is a `rhythm-as-printed`
  offer only: `rhythm.rebuild` runs without marks first and what that writes
  stands. Voices are split by stem in `rhythm.layout`. `notes.exact_tuplets`
  stops the key's 7:4 rounding being counted as wrong. kit-02 (33 notes) and
  vibraphone-06 (197) are faults in the key, not the reading. Both held-out
  percussion sets (`work/percussion-heldout`, `-heldout2`) are spent. What
  is left needs the first engine: a one-line staff, x-notehead and tremolo
  classes, an ottava and a 15ma clef class, the number on a tuplet figure.
- **Words beside the staff** (`staff_text.py`, 2026-12-02). Tuned on one real
  six-page part with an answer key made by hand: 168 of 176 printed texts
  written, every one in its bar, 8 on two unread systems listed, none
  invented; 13 rehearsal letters already right, 3 moved and 2 taken out
  (where a page's text carries rehearsal letters they are set to it; where
  it carries none `marks.py` stands). Unseen: one two-page part, 3 written
  right, and sixteen engraved files that print none, 0 written. So it is one
  part's figure. A text over a bar the file cannot name, or at no staff that
  was found, is one open doubt a page and never written: a text in the wrong
  bar is worse than none. Do not widen `REACH`, `REACH_TEMPO`, `NUDGE` or
  `HEAD` without the hand count. It writes no `<sound tempo>` and no dashes. The engraver's
  habits are worked round on the drawn copy only (`render.for_verovio`):
  Verovio stops reading a bar at `<multiple-rest>`, slants words not said to
  be upright, and draws a direction's words before its metronome mark.
- **A title not surely read is offered as the upload's file name spells it**
  (`front_read.in_name`), first suggestion, not written: it has fired on one
  real page and on none of 120 engraved ones. The viewer shows the Library's
  title where the file has none, and a single part's name once.
- **Bar-repeat signs** (`repeat_signs.py`, benchmark `tools/repeats.py`): a
  bar Copisteria wrote out from a sign it saw is un-listed where Audiveris
  left it empty, and named once per page (`repeat-signs`); an empty bar is
  filled with the bar before only where Audiveris read a one-bar sign (40 of
  40), otherwise it is a `repeat-sign-unread` doubt. Two-bar and beat repeats
  are listed, never expanded. No bar is inserted.
- **Copisteria writes no system breaks.** `mark_systems` counts barlines level
  with each clef in its detections and writes them in only when the count
  equals the measures written. Without that the page's bar numbers, rest
  counts and rehearsal letters cannot be used.
- **Percussion noteheads, rolls and one-line staves** (2026-11-14; `NOTES.md`,
  "Noteheads", "Thin crosses", "One-line staves, read as five").
  `noteheads.as_printed` reads each head off Copisteria's own box: a cross
  (thick or a publisher's thin strokes) or a triangle point down is written
  only where Audiveris has that head on that line of that staff, or the
  percussion staff's other notes on that line do; otherwise a
  `notehead-differs` doubt offering it. Held-out crosses 973 -> 1,079; the
  fleet's drum-kit part 128 -> 420 of 443 thin crosses. `copy_noteheads` no
  longer copies Audiveris's `inverted triangle` (79 and 459 invented on the
  held-out caches, 0 printed). A roll's value is set from its strokes
  (`strokes.py`, `rhythm.mark_rolls`; held out 14 bars better, 0 worse); the
  printed tuplet number is a suggestion only (held out 0 better, 1 worse).
  A page whose staves print one line (`detect.single`) is read by Copisteria
  with four lines drawn round each (`render` `oneline`) and written back as
  `<staff-lines>1</staff-lines>` (`one_line.py`, resolved `one-line-staff`);
  Audiveris is not given the drawn page (it read almost nothing and added
  false doubts). Held-out 3's five one-line pieces: 1 -> 849 of 1,333 notes
  clean, 1 -> 858 photocopied; the other 15 pieces byte-identical; no false
  page among 584. Engraved only: no real one-line staff has been read.
  (Read on seventeen real parts on 2027-01-01, `NOTES.md`, "What the kept
  pictures hid". The picture is drawn anew each time; a long rest's end
  strokes are not barlines; `recognize/one_staff.py` keeps a letter's frame
  from joining two lines and has to be copied beside `copisteria-safe.py`.)
- **One-line stretches on a page that has five-line staves too** (2026-12-01;
  `NOTES.md`, "One-line staves on a real part"). A real part changes between
  five lines and one between systems and inside one, and `single.find` takes
  only a page with no five-line staff: 13 stretches on 4 of the first
  proofread part's 6 pages were read as nothing and the file was 57 bars
  short (353 of 410; now 403). `single.stretches` finds them, and **the guard
  is the percussion clef on the line**: without it 310 lone lines on 1,032
  cached pages passed (pedal lines, ending brackets), with it 0. The page is
  drawn round each stretch (barlines drawn tall, the clef's bars and the
  count over a rest left alone), the bars on a stretch are found by the
  first engine's own boxes and written per staff (`one_line.stretch_bars`,
  `write`), a page that does not line up is an open `one-line-staff` doubt.
  **Drawing changes five-line bars elsewhere on the page** (11 bars, 6 worse),
  so the page is also read plain and every bar not on a stretch is that
  reading's (`one_line.keep_as_printed`; folder `plain/`): do not drop it,
  and do not drop its guard against a plain bar the drawn page has as two.
  `one_line.no_key_when_unpitched` ends a key carried onto a percussion clef
  whose notes are all unpitched. Tuned on that one part; the fleet's 79
  pages hold no one-line staff, so there is no unseen real page. The
  tambourine bars there (crosses, a time signature a bar) are in the file
  and poor inside: that is the first engine's.
- **Rolls and multi-bar rests, from the owner's own parts** (2026-11-30;
  `NOTES.md`, "Rolls and multi-bar rests on real parts"). Both were quiet
  and in no figure: `notes.compare` counts neither a tremolo nor a rest's
  length, so only `tools/rolls.py` and `tools/rests.py` (which need
  LilyPond's source) and the page can see them. `strokes._crossings` counts
  strokes along their own slant with the staff lines looked through, and
  `_stem` follows a stem a photocopy has broken: fleet tremolo marks castell
  2 -> 24 (about 30 printed, none false), festival 1 -> 44 of 56, essence
  1 -> 45 (not counted through by hand); engraved held-out 165 -> 198 of
  400 marked. Three guards, each from one page: ink that reaches a full head
  from the stem is a beam, the ink must come to 0.10 space x head (0.18 lost
  a publisher's thin strokes), nothing is looked for past a beam (a word
  over a beamed group). A stroke seen and not placed is an open
  `roll-not-written` doubt. `rest_counts.py` reads the number over a rest's
  sign and writes the bar as that many (`<multiple-rest>`, resolved
  `written-as-printed`, run last in `two_engines`); a thick line with no
  number read, or one the first engine has no sign for, is a
  `rest-count-unread` doubt; a count `reconcile` already set is left and a
  different number is `rest-count-differs`. Timpani part 306 -> 375 of 401
  bars, and the two doubts name the other 26. Engraved: a quarter of printed
  rests get their count (21 of 89 held-out), because the detector boxes no
  sign for most thick lines. One count misread through every guard (75 as
  19); if a second turns up on real paper, make the write an offer. A bar
  number over a bar of plain rest is not a count (342 bars became 571 on
  the owner's part): a sign that is not a thick line stands for ten bars at
  most and never opens a later line. Two-engine path only, one staff only.
- **A percussion evidence model exists and is not used** (2026-11-30;
  `NOTES.md`, "An evidence model taught on percussion").
  `SHEEETS_COPISTERIA_MODEL=<file>` makes Copisteria read with other
  evidence weights (in `tools/copisteria-percussion` under the user's home,
  v2 the better); readings are stamped with their weights and never reused
  across them. On engraved percussion no rule had seen: 0.932 -> 0.974 of
  notes, 112 bars better, 15 worse. On real paper worse: the fleet's
  drum-kit part 12 -> 34 bars that do not add up, essence 3 -> 40, and on
  the owner's proofread part a right bar's pitch made wrong. Do not make it
  the default and do not put it on a server without a real-paper key saying
  otherwise. `tools/labels.py`, `labels_verovio.py`, `evidence_data.py` make
  the training pages. Held-out 4 (`work/percussion-heldout4`) is spent.
- **A page that is drawn, not scanned, is read from its own drawing**
  (2026-12-02; `vector.py`, `places.py`, `drawn.py`, hook
  `two_engines.drawn_as_printed` after the rest counts; `NOTES.md`, "Marks
  from the page's own drawing"). A PDF exported from a notation program
  hands out its characters and lines. No table of fonts is kept (a browser
  reprint renumbers the characters): a character is what the detector's
  boxes call it where it stands (`vector.glyph_classes`), and a class of
  drawn thing is believed only where the detector's own boxes lie on it.
  Written, each a resolved doubt: rehearsal marks on the bar that starts
  under the box (27 of 30 on the owner's part, where barline counting had
  11 of 18 right), hairpins with the pieces broken over a line end joined
  (44 -> 48 of 51), a head by its character (43 crosses, 7 hollow
  diamonds), a fermata over a rest (1 -> 7 of 8), a double barline (6), and
  a repeat taken out where the page draws a clef and no thick line (2 of
  2). Not written where the bar is not known: an open doubt. Two of the
  fleet's ten PDFs are drawn. `tools/marks.py` counts the signs round the
  notes against a key, which no other tool does. Tuplets, the four-bar
  repeat sign and time signatures on merged bars are lost in the first
  engine's sequence, not in anything a drawing supplies.
- **A drawn page's bars are counted from its barlines** (2026-12-02;
  `ruled.py`, `drawn_bars.py`, hook `two_engines.bars_as_drawn`; `NOTES.md`,
  "The last bars"). Believed only on lines where the bars counted come to
  the difference between the bar numbers the page prints; do not drop that
  sum. Written there, each a resolved doubt: multi-bar rest counts and rests
  the file has no bar for, two bars run into one, the time signatures drawn,
  a bar's printed values where they fill the metre drawn, small heads as
  grace notes. A head drawn that no reading holds is an open `head-not-read`
  (19 of 19 right against the key) and a gap here; the next step may write it. The owner's part
  403 -> 410 bars, the page's. A sign over four bars is marked with
  `<measure-repeat>` over four bars and not written out; Verovio cannot draw
  it. The hook runs **last**: a bar put in has no token, so it carries
  `id="not-read-N"` and `witness.printed_bars` steps over it. A new step that
  lines the file up with the reading goes before it or uses `printed_bars`.
- **Its notes are held against its stems, beams and digits** (2026-12-02;
  `stems.py`, `drawn_notes.py`, hook `two_engines.notes_as_drawn` straight
  after; `NOTES.md`, "The notes a drawn page draws"). A bar is read from the
  drawing alone and believed only where its columns fill the metre drawn in
  exactly one way; do not drop that, nor that a tuplet's digit and the heads
  under it must agree (quintuplets were invented once), nor `stems._unnamed`:
  a bar with a music character nobody named on it is not read (a rest and a
  flag left out of the sum made nine bars of the second set worse). Written, each a
  resolved doubt: a clef drawn in the middle of a line from the next bar on
  (notes keep their places; to a pitched clef only with the accidentals
  drawn), rests, values, 5s and 6s, a fermata over its column, the beams drawn, over a barline
  too, and a head no reading holds where the bar is whole with it and not
  without (10 of 10 on the part). 61 bars better, 6 same, 0 worse on three
  engraved sets it had not seen. No
  beam is left open in such a file (`close_open`). One voice only. The
  owner's key has five bars the page has otherwise (25, 27, 28, 218, 270), so
  the feedback score goes *down* by it: 1,373 -> 1,317 notes.
- **The small signs of a drawn page are set after that** (2026-12-02;
  `drawn_signs.py`, hook `two_engines.signs_as_drawn`; counter
  `tools/signs.py`; `NOTES.md`, "Small signs from the page's own drawing").
  Accents and dots, ties, a grace note's slash and value, a rolled chord's
  arrow, words put one bar early, and the dashed line after "rall." as
  `<dashes>`. One part of one staff, and only in a bar whose heads drawn are
  the file's notes column by column (`match`); a sign is taken out only where
  everything drawn near the note has a name. Slurs are left alone. **A dashed
  line has two ends in two bars**: whatever takes out, moves or hides a text
  or a bar calls `staff_text.mend_lines` after it. Verovio needs its own copy
  of them (`render.lines_over_rests`, `without_lines_undrawn`) and the
  LilyPond converter makes a trill of each, so `engrave.py` leaves them out.
- **A bar the drawing contradicts is written as drawn** (2026-12-05;
  `drawn_whole.py`, hook `two_engines.notes_as_drawn`): only read whole, one
  voice, one way to fill the metre, and agreeing when held against the page
  again. 258 of 259 bars the key's. Where only the clef is wrong the notes
  stay. Small notes over the player's own whole rest are a cue (`<cue/>`):
  another player's, not played, and the name over them changes nothing.
  Measurements: `NOTES.md`, "The owner's second round on a drawn part".
- **A drawn page answers for its own bars** (2026-12-02; `confirm.py`, hook
  `two_engines.held_against_drawing`, the very last step; `NOTES.md`, "The
  page's own drawing against the file"). Each bar of the finished file is read
  again from the PDF's heads, stems, beams, dots, rests, accidentals and
  tuplet numbers: it agrees, differs (and what is said) or is not checked.
  Agreeing settles the doubts about its notes ("the page's own drawing agrees
  with the file"); differing marks the doubt for the top of the review order,
  or makes one (`drawing-differs`). No note is written. The owner's part: open
  doubts 230 -> 44, bars to check 246 -> 34, none of 13 known wrong bars
  confirmed; engraved percussion, two sets: 2,056 bars confirmed, 4 of them wrong
  by a key that is itself at fault, none other. **Keep the hook last**: a step that
  changes the file goes before it. **A wrong bar confirmed is the one serious failure here**:
  before loosening anything run `tools/plant.py`, which plants twenty-four
  kinds of error in confirmed bars (27,661 planted, 0 still confirmed). A
  character is named by the detector over the whole piece, never in the bar
  it is used on, and anything left over in a bar makes it not checked.
- **A code is not one sign on every page** (2026-12-04; `vector.same_signs`;
  `NOTES.md`, "A music font numbered anew on every page"). In a PDF a browser
  printed, the same code was a flat, a head and a rest on three pages: no bar
  of 599 could be checked, and digits of rest counts and time signatures were
  read wrongly and written. Characters of such a font are told apart by their
  outline. Also there: the publisher's order number set upright in the margin
  was read as bar numbers, a whole drum passage in small heads was taken for
  grace notes, and one character can be all three strokes of a roll. A rest
  longer in the file than drawn is cut (`drawn_bars._shorten`), and the digits 0
  and 1 are learned from rests the printed bar numbers prove.
- **Two things that hold for every input, scans too** (same day). A time
  signature printed after a line's last barline, as a warning, is read as whole
  notes and given a bar; it is taken out of the page's file *and its
  `.reading.json`* before anything counts bars (`drop_warned_bars`, called from
  `mark_systems`, so cached pages are changed once). And where no second engine
  has read the page, three crosses on one line of a percussion staff are their
  own witness (`noteheads.REPEATED`); do not take that out while Audiveris is
  off, or every scanned drum kit has round heads.
- **On a scan, two things from the same code** (`drawn.place_letters`,
  `drawn.fermatas`). A boxed rehearsal letter `marks.py` finds is put on the
  bar that starts under its box (`places`) instead of a count of barlines:
  on the pictures of the drawn part, with its drawing as the answer, 18
  letters and 11 right by counting, 23 and all right by place; on two real
  parts the 18 placed letters stay and 7 refused ones go in. One part of
  one staff; nothing changes if the letters would not ascend through the
  piece; a letter over the middle of a bar is taken off and said. This
  places a letter over a multi-bar rest whose count is wrong, on purpose:
  it is the bar under the box, and "its bar is known" was a rule about
  counting into a system. A fermata the detector saw and its file lacks is
  an open `detections-differ` doubt only at 0.9 (below that the boxes are
  rest counts and the ends of ties: 7 of 8 looked at, the one at 0.51 not).
  Faintness alone
  never removes a repeat (3 faint ones on the engraved sets are the key's).
- **Rolls, final barlines and hairpins off a drawn page, and whole-note
  rolls off a scan** (2026-12-02; `drawn_rolls.py`, `drawn_lines.py`,
  `drawn_heads.py` for a circle with a cross in it,
  `strokes.over_whole`; `NOTES.md`, "Rolls on whole notes"). A stroke
  character is one whose ink is slanted bars and which stands stacked, a
  buzz roll's z one with a z's ink on a stem; each goes on the note it
  stands over, under or across (owner's part 7 -> 22 of 22, the z as
  `unmeasured`). A tremolo between two notes is written only where the bar
  is too long by exactly one of them. A thin line and a thick one are a
  final barline and need no detector box; two thin ones still do (57 of 57,
  three invented ones made plain). A hairpin close after a dynamic starts at
  the dynamic's note; a ring at its tip is `niente` (53 of 53, 5 rings). On
  a scan only two to four strokes over or under a whole note are read, seen
  at one setting and counted at a looser one: 0 false of 357 whole notes
  without one, and one stroke is never read. Do not search between the
  heads of a chord, and do not loosen `SEEN`.
- **A reading round on the owner's second part** (2026-12-08; `NOTES.md`, "A
  reading round"; the proofread list, private, is `fleet/perc2-findings.md`).
  A drawn tuplet number that fills its bar at no usual ratio is read at the
  others it is printed at (`stems.OTHER`: 5 in the time of 3 or 6, 7 in 6
  or 8), a group without a bracket only as the whole of its beam: 7 of 7
  bars on that part, nothing changed on the first part or two engraved sets.
  On a drawn page a rest count read off the picture is dropped where the
  drawn bars under the sign deny it (`rest_counts._drawing_denies`; one
  rest of 60 that was two rests of 2 and 3), and a file bar of rest over
  several printed rest bars is cut where they are drawn (`drawn_bars`).
  Skipping the picture's counts on drawn pages altogether lost 11 of 27 on
  engraved pieces; do not. A bar written as drawn keeps the fermatas its
  rests had, over the rest the drawing puts each over (`_rest_fermatas`).
- **A second round on the same part** (2026-12-08; `NOTES.md`, "A second
  reading round"). A bar put in at the head of a line carries the line's
  break and is not a printed bar: `drawn_bars._file_lines` must look at the
  bars between printed ones, or two lines become one and nothing of either
  is read off the drawing (five let-rings were lost that way). A pedal
  drawn as a bracket under the staff is written (`drawn_signs.pedals`);
  tuplet brackets (halves facing, or a number over the middle and few heads)
  and outlines closed over their ticks (LilyPond's beams: 90 false bars
  without that guard) are not, and one that cannot be placed is an open
  doubt. Beat groupings ("2+2+3") are words, not digits.
- **A third round: heads lost from a group** (2026-12-08; `NOTES.md`, "A
  third reading round"). A drawn line that `lay` cannot fit whole is lined
  up from both ends while each printed bar and its measure are the same size
  (`confirm._ends`); where bars are missing, only as many too-long bars as
  are missing may be where it stops. A drawn line whose neighbour was not
  found is paired by the number printed at its head. A small head under a
  percussion clef may carry an accidental (a pitched cue), written on the
  unpitched note; a full-size one still stops the bar. `<cue/>` comes before
  the pitch. `drawn_whole` reads and writes each staff of a two-staff file
  alone, in that staff's voice.
- **A fourth round: two voices, font names, bars run together** (2026-12-08;
  `NOTES.md`, "A fourth reading round"). A bar one voice cannot lay is laid
  as stems up and stems down (`drawn_whole._two_voices`), refused for a
  tuplet number, a grace, a stemless head or a rest at the middle line. A
  character seen too seldom to vote takes its embedded font's glyph name
  (`vector.Glyph.name`, `confirm._font_names`) only where it was boxed and
  every box agrees. Two printed bars in one are cut without the first
  engine's values filling them only where the drawing reads each whole and
  each lays (`drawn_bars._sure_of`). Tuning 32 and 12 bars better, unseen 52
  and 44, none worse.
- **A fifth round: what a note sounds** (2026-12-08; `NOTES.md`, "A fifth
  reading round"). A bar the drawing says differs only in its accidentals,
  which `_write` cannot lay, has each note given the alter of the head drawn
  at its place where the bar then agrees with the drawing in everything
  (`confirm.sounds_drawn`, `drawn_whole._sounds`); never a note tied over a
  barline, never under a key the drawing does not share. A bar the drawing
  cannot hold whose heads sound otherwise gets an open `drawing-differs`
  doubt (`sounds_apart`). Tuning 11 bars better both ways, unseen and the
  owner's first part unchanged, none worse. A measuring script that imports
  `tools/roundtrip.py` runs the `src` beside it, whatever `PYTHONPATH` says.
- `--engine audiveris` (or any engine) still runs one engine as before.

Where it stands at the end of 2026-11-10 (figures in `NOTES.md`, per-file
detail in `tests.md`): on the sixteen generated cases three readings get
0.992 of notes right from a clean PDF, 0.975 from a simulated scan, 0.978
from a simulated photocopy. On real paper, eight fleet cases run: three come
back correctable from the list of doubts (the timpani part, the crooked scan,
four pages of the bound score) and five are not read. What to do next, in
order of what it would buy:

1. **An answer key for real pages.** Transcribe by hand, or correct in
   MuseScore, the four score pages and the timpani part; keep the MusicXML in
   `fleet/` and point `notes.compare` at it. Nothing else turns the
   real-paper figures into accuracy, and it needs the owner or a musician.
2. **Small print in a damaged image** — the one benchmark case far below the
   rest (0.86–0.89), and unreadable from the simulated phone. No page size
   fixes it (measured at five sizes); `--readings 5` buys two points.
3. **Bar numbers on a score** are checked but not applied, and the check has
   run on one system of real paper. Rehearsal letters on a score are not
   read at all.
4. What the engine never returns: trills. Text it returns wrongly, and
   nothing here can correct it — it is only listed.
5. The preview for the stacked-parts case (the converter writes a `.ly` that
   uses an undefined voice).

## The server and the apps, from the night of 2026-11-10

Design: `docs/superpowers/specs/2026-11-10-apps-design.md`. Plan and progress:
`docs/superpowers/plans/2026-11-10-milestone-1-server-and-ingest.md`, ledger in
`.superpowers/sdd/…/progress.md` (every ruling made while building is there).
Milestone 1 is **deployed** at `https://sheeets.blarrowtv.com` (2026-11-10, with
the owner's OK): Portainer stack `sheeets` (id 60) on `lin-pancake-01`, host
port 38431, HomeLab Manager service 46 (DNS, NPM proxy host 136, Let's
Encrypt) and Kuvasz monitor 48 on `/api/health`. The owner's servers are still
touched only with their OK.

**The pieces on the server are the owner's own now (2026-12-11): never change
one.** No edit, rescan or delete of an existing piece, the measuring run's
stress pieces included. In the owner's words: "Still use the data to improve,
just make duplicates when testing instead of editing them or changing them."
Measure on a duplicate (`POST /api/pieces/<id>/duplicate`) or an invented
piece, and delete it afterwards. Updating the server's software in a release
is allowed ("Feel free to update the servers too"). And: "If there are certain
pieces that would in the future pay off a lot on re-reading after ingest
improvements, let me know": after a reading round, name them to the owner (in
the message, never in a committed file) and let the owner start the re-read.

- `src/sheeets/server/` is wiring like `cli.py`: `store.py` (SQLite + blobs by
  sha256), `auth.py` (argon2id, one token per device, sha256 stored, sign-in
  limit per address and overall), `jobs.py` (queue, leases, attempt cap),
  `progress.py` (reads transcribe's progress lines; its tests pin the exact
  strings), `render.py` (scan PNGs, Verovio SVG with `data-n` per measure),
  `app.py` (the API — the one contract every client uses), `worker.py`.
  The `take` route applies what a doubt offers (the `take` field: the second
  engine's bar, the rhythm as printed, a bar put in or taken out, the bar
  before repeated); the worker sends `page_readings` for the rhythm offer.
- **A doubt with a candidate is answered by choosing a bar, not Right or
  Wrong** (2026-11-30; `docs/superpowers/specs/2026-11-30-doubt-choices-design.md`,
  `NOTES.md`, "Doubts shown as a choice between bars"). `offers.py` is the
  body of the `take` route; `choices.py` runs it on a copy of the file and
  engraves the bar each way (`GET /api/versions/<id>/doubts/<n>/choices`,
  read-only, cached in `renders`), so **what is drawn is what a take writes:
  never draw a candidate any other way.** Choosing the file's bar is the old
  `right`, a takeable card the old `take`, a card that can only be seen
  (second engine under another clef, key or time: 70 of 116 on the one real
  part) is `suggestion`; `feedback.truth` is unchanged. No "accept all", no
  answer on a row that is not open. Undo of a take makes the parent version
  current; nothing is deleted. The bar's place on the scan assumes the first
  engine's boxes are pixels of the page at 300 dpi and gives no box where
  they do not fit. After changing the screen run
  `node tools/doubts-walk.mjs <url> <token-file> <piece>` (in `app/`, on a
  **copy** of a two-engine piece: it answers doubts) and look at
  `tools/shots-doubts.mjs`'s pictures at all four sizes.
- **Check's sidebar, as the owner arranged it on 2026-12-10**: the original
  always above the readings (left of them where the sidebar is wide and low,
  the tablet upright, so every answer stays in sight); a whole page shown in
  the sidebar where no closer place is known; any open doubt about one bar's
  notes offers the first engine's other reading as card 2 where it differs
  (`offers.other_reading`, the take names the card in `offer`). "Reading is
  wrong" never moves on; correcting starts from it ("Correct from reading N"
  takes that reading first) and ends with "Done, it matches", which says the
  bar corrected (right where nothing changed) and moves on. "C, I have
  corrected the reading" stays for edits made outside Check. No "Correct"
  switch and no "Up to…": a bar held on a touch screen reaches the selection
  (`lib/hold.ts`). A corrected bar is green with `FileMusic` in its corner.
- **Every doubt shows what it is about, and says it in words** (the owner,
  2026-12-04: "always show the relevant part", "I can't figure out what it's
  actually doubting"). `server/evidence.py` finds the place (words quoted, the
  bar, the line or bars named, else the page) and the `/choices` answer carries
  `places`: the page's part, the file's version, and Copisteria's second reading
  only where it differs. `app/src/lib/about.ts` turns `detail` into a title, what
  to look for and a question. Three rules: **"Yes" always means the file is
  right** (it is stored as `right`); no note lists, engine names or fractions of
  a whole note outside "Technical details"; and a change to the wording of a
  `detail` needs its pattern in `about.ts` looked at, or the plain sentence of
  its kind is all that is shown. A drawn excerpt gives each note the sign it
  needs (`choices._as_it_sounds`): a flat stored without one looked like the
  natural it was doubted against.
- **A staff that changes to one line is drawn by taking lines off the
  picture** (`render.five_for_one`, `off_the_page`): Verovio gives a part one
  number of lines for the whole piece, whatever MusicXML or MEI says later.
  Everything is done to the copy; the bar keeps its five-line height
  (`data-span`) so that markings stay put. Do not write the shifted notes
  anywhere but into what Verovio is handed.
- `sheeets serve` prints a **setup code** until the account exists;
  `sheeets add-worker` makes a worker token; `sheeets worker` reads pieces.
- `SHEEETS_TRUSTED_PROXIES` names the proxy; `*` is refused, because trusting
  every address let a client choose its own and dodge the sign-in limit.
- `app/` is the Svelte 5 interface, house style, accent hue 330, built into
  `src/sheeets/server/web/` by `npm run build`. `npx vitest run` for its tests,
  `node tools/shots.mjs <url> <token-file> <out> <hash…>` for screenshots in
  both themes at three widths.
- `docker/` holds the image (everything pinned and hash-checked; no score can
  enter it) and the compose file. **Build the web UI on this PC first and never
  inside the image**: pancake's Xeon E5-2450 has no AVX2 and the bundler dies
  there with "Illegal instruction". The image is built on pancake through
  Portainer's build API from a context tar; `sheeets-smoke` in it runs the
  whole suite and fails if a test is skipped (a test that draws words uses the
  font Pillow carries, `ImageFont.load_default(size)`, never one by name). A smoke script that says "passed" has to have run them:
  the first version printed it after pytest failed to install. Its verdict
  is now read from pytest's junit report (`docker/smoke_check.py`, held by
  `tests/test_smoke_check.py`), and the tests run in parallel with
  pytest-xdist baked into the image, pinned by hash. Sheeets' code is the
  last layer, so a code change rebuilds in 85-100 s and the smoke test takes
  about 3.5 minutes (were 4.5 and 17). `tools/release.py`
  runs the whole release step, timed (`NOTES.md`, "The developer's loop").
- **A GPU worker runs on `lin-fridge-01`** (RTX 2070; Portainer stack
  `sheeets-gpu`, id 61, image `sheeets:gpu`, since 2026-11-30;
  `docker/compose.gpu.yaml`, built with `docker/remote.py`). Read `NOTES.md`,
  "Copisteria on a GPU", before touching it. Only Copisteria uses the card,
  and a two-engine job is mostly Audiveris: the worker is 2.4 times faster
  than pancake's because of its processor. `COPISTERIA_DEVICE=cuda` is held
  to float32 by `copisteria-safe.py`; Copisteria's own bfloat16 changed 96
  notes of 6,938, float32 on a GPU still changes 3 or 4. Fridge cannot reach
  Ubuntu's package servers (`APT_MIRROR`).
- **Locally, `SHEEETS_COPISTERIA=copisteria-gpu` reads on the RTX 3080**
  (venv `copisteria-gpu` beside the others); plain `copisteria` stays on the
  CPU, which is what every cached benchmark reading was made with. Do not mix
  the two inside one benchmark run.
- **The image must hold both of Copisteria's detectors.** Until 2026-11-30 it
  lacked `copista-2m`'s, so every second reading failed on the server and no
  test could see it. Pancake's `sheeets:latest` still lacks it until rebuilt.
  After a deploy, read one real piece and look for "was not read again".
- **The apps** (2026-12-01; `docs/apps.md`, and `NOTES.md`, "The apps: a shell
  round the interface"): `app/src-tauri/` is a thin Tauri 2 shell, built and
  published by `.github/workflows/release.yml` on a `v*` tag. The page talks
  to the server itself, so the server must name the apps' origins
  (`APP_ORIGINS` in `server/app.py`; never a wildcard) and must be deployed
  before an app can use it. The version has copies; `app/src/lib/version.test.ts`
  holds them to `src/sheeets/__init__.py`. Only the Windows installer has
  been run. Never write a file called `notes.md` here: on Windows it is
  `NOTES.md`.
- Look at the review screen beside the scan, as with the PDF: doing so found
  engine-difference doubts with no bar number and a reading drawn off the
  bottom of its page, neither visible in any figure.

### The viewer, markings and set lists, from 2026-11-30

Design and every decision made for the owner:
`docs/superpowers/specs/2026-11-30-viewer-design.md`. How to use it:
`docs/viewer.md`. Measurements: `NOTES.md`, "The viewer: page turns, and what
was looked at". **Nothing of it has been on a tablet, under a real pen or a
real pedal**; say so wherever it is described.

- `server/viewer.py` (installed by one line in `create_app`, like
  `editing.py`): a version drawn per **profile** (`page`, `large`, `wide`)
  with an **index** of where every bar's staff is on its page; markings
  (`annotations`, `annotation_ops`); set lists (`setlists`). New tables only:
  the deployed database holds the owner's pieces, and a migration there may
  add and never alter.
- **A marking is added, removed or put back as it was; never changed, and
  never written into the MusicXML.** A move is a removal and an addition. A
  removed row stays in the table; undo puts it back under its own id (the
  `restore` op). Do not add an "update" route: two devices editing one stroke
  is the conflict this shape exists to rule out.
- **One history per piece, shared by every device** (`annotation_actions`,
  `app/src/lib/history.ts`, `markstore.ts`): a row names what it added and
  removed and is done, undone or dropped. Undo takes the newest done row
  whoever made it and reverses only that row's own markings; a new action
  drops the undone rows; nothing clears the list. Every command that changes
  a marking must go through `Markings.act` with a name, or it cannot be
  undone. The editor has no such panel.
- **The viewer's settings are three levels, piece over set list over
  common** (`app/src/lib/prefs.ts`, table `viewer_settings`). A level holds
  only what was set on it. A new setting is one line in `CHOICES` and one in
  `viewer.SETTINGS`; a test reads both files and compares them. What is
  about the hand and the screen (finger drawing, pen, stamp in hand) stays
  on the device.
- **How the engraving is printed is a parameter of the drawing, never a
  change to the file**: headings hidden (`hide=`), movements on new pages or
  run on (`movements=`), headings placed (`head=`). Where a movement starts
  is `viewer.movement_starts` and nothing else: the front-matter contract
  goes there. Verovio reads only `justify` and `valign` of a credit, so a
  placed head is written into the first page's picture over place-holders
  (`viewer.with_head`, `set_head`); look at it with `app/tools/head-look.mjs`
  after touching it.
- **What can be left off a page and what can be placed in its head are two
  lists** (`viewer.HEAD`, and `HIDEABLE` = `HEAD` + `TEXTS`). Words beside the
  staff stand at their bars: hidden by kind (`text_kind`), all on one side
  (`on_side`), never in a head. D.C., D.S., Fine and Coda are never hidden.
- **A turn's animation moves two pages that are already drawn and never
  holds the turn back** (`Viewer.svelte`, `settle`): what is on the stand
  changes at the key, a second turn stops the first's animation. Measure
  with `turn-latency.mjs … animations`.
- **A marking on the engraving is anchored to a bar of the version it was
  drawn on**, and shown on another version through `viewer.bar_map`
  (`notes.pair_bars`), never by counting bars and never by rewriting the
  marking. A bar with no partner makes the marking *unplaced*: counted and
  listed in the viewer, never dropped. `tests/test_server_viewer.py` holds
  an edit, a re-read and a deleted bar to that.
- **A marking moves with its bar and does not stretch with it**: its anchor
  is a point (how far across the bar, how far below the top staff line) and
  its shape is in staff heights (`app/src/lib/marks.ts`).
- **A turn only changes what is visible.** Pages are pictures drawn into a
  canvas ahead of the turn (`components/viewer/PageLayer.svelte`); the device
  never lays music out. Before changing how a page is drawn or mounted, run
  `app/tools/turn-latency.mjs` before and after and put the numbers in
  `NOTES.md`.
- **No timer while a page is being read.** Markings sync on opening, after a
  change, when the tab is seen again and when the network comes back.
- Stamps are data: one line in `app/src/lib/stamps.ts`. Music glyphs are
  Bravura's, generated into `glyphs.ts` by `app/tools/glyphs.py` from the
  verovio package (SIL OFL 1.1; keep the notice at the top of that file).
- `node app/tools/view-walk.mjs <url> <token-file> <out> <piece>
  <piece-with-scan> <setlist> [<worker-token-file> <scan.pdf>
  <reading.musicxml>]` walks the whole viewer in Edge with a picture
  per step. It writes markings and saves edits: a local server with made-up
  pieces only. Read the pictures; the first run of it found a page header
  drawn as "â€“ 2 â€“" and a half-page turn cut through a line of music, and
  no check had failed.

### The notation editor, from 2026-12-03

Design: `docs/superpowers/specs/2026-12-03-full-editor-design.md`; use:
`docs/editor.md`. All three stages are built (0.2.0 and 0.3.0).

- **One drawing.** The editor's page and the viewer's go through
  `viewer.Print` and are the same picture; `tests/test_one_page.py` and
  `tests/test_server_editing.py` hold them against each other. A setting that
  changes what is printed goes in `viewer.SETTINGS`, `prefs.ts` (`printOf`)
  and nowhere else.
- **Operations**: notes in `edits.py`, signs in `signs.py`, ranges in
  `passages.py`, new pieces and instruments in `blank.py`; each registers in
  `edits._APPLY`. `streams.py` is a voice as a row of events. A refusal is a
  sentence the person reads.
- **Beams and tuplet brackets are the file's** (Verovio neither beams nor
  decides a bracket by itself beyond "none over a beam of the tuplet's own"):
  `edits.rebeam` draws them as engravers do, only on bars a person edits; a
  reading keeps what it was read with (NOTES, "Beams that follow the
  original's habits"). A beam holds a tuplet whole or lies inside it.
- **Joined rests are printing, not music** (`rests: joined`). `multi-rest`
  writes `<multiple-rest>` in the file; that one is an edit.
- **"Keep bars full"** is on for a piece written here and off for one with a
  scan. Off, the old rule holds: a bar that does not add up stays and is said.
- **An edit is made and drawn on the device** (2026-12-05): `server/desk.py`
  is the one copy of that code, run by the server and, in Pyodide, by
  `app/src/desk/`. It may need nothing but Python's own library. `npm run
  build` packs it (`tools/desk_bundle.py`, so it needs a Python). After a
  change to `edits`, `signs`, `viewer` or `one_page` run `tools/desk_check.py
  <musicxml>`: both must answer the same.
- **A doubt has a number (`no`) that never changes** (`review.numbered`); the
  owner writes "doubt 12". Never renumber by order.
- **A selection is bars and fractions, not drawn things** (`select.ts`), so it
  survives the page being drawn again. Commands queue, so fast typing is not
  lost while the server draws.
- **Proofread and Review are the viewer's page** (`components/desk/`):
  `Reading.svelte` shows the viewer's own pictures, never a drawing of its
  own, so it also works with no network. `GET /api/versions/{id}/bars` says
  where each bar is on the scan.
- **Playback**: `sounding.py` (pure) makes times out of the file, the order of
  bars included; `lib/player.ts` plays them with recordings
  (`app/public/sounds/`, listed in `lib/sounds.json`), and with the browser's
  oscillators only where one cannot be had. An edit ends the playing; in the
  viewer (`GET /api/versions/{id}/sound`) the pages follow.
- **The recordings are made by `tools/make_sounds.py`**, never by hand: every
  source is pinned (commit, or sha256 in `tools/sounds.sums.json`) and may be
  given on. Its terms are shown in Settings; the wind machine is CC BY and has to
  stay named there. Do not search Freesound by machine: its robots.txt forbids it.
  `node app/tools/hear.mjs` writes what is heard to a WAV to be measured.
- **`instruments.py` is the one list of percussion instruments** (90, with
  their names in five languages): for reading changes off the page, playback,
  the instrument question and the app's search. After changing it run `python
  tools/instruments.py`. A name that is two instruments goes in `EITHER`, and
  is then asked about. A key there must have a recording
  (`tests/test_sounding.py`).
- **A player's part** (`one_part.py`): what stands once for everybody (tempo,
  rehearsal marks, headings, segno, coda, D.C.) is copied in. Written out
  again it is a new version of the same piece, and no version where the
  score's part is byte for byte the one written last. Never change a bar
  there: markings follow bars.
- `node app/tools/edit-walk.mjs <url> <token> <out> [touch]` after any change
  here, both ways, and look at the pictures; `score-walk.mjs` likewise,
  `proof-walk.mjs` for Proofread and Review, `instrument-walk.mjs` for the
  instrument question and `listen-walk.mjs` for listening in the viewer.

### The Library, the editor and the formats, from 2026-11-30

Design and every decision made on the owner's behalf:
`docs/superpowers/specs/2026-11-30-editor-design.md`. What each format keeps
of a drum-kit part: `docs/formats.md`. Local only; not deployed.

- **An edit is a list of operations replayed on the server** (`edits.py`,
  pure functions like `decisions.py`; `server/editing.py` is the wiring,
  installed by one line in `create_app`). `edit/preview` replays the list and
  draws a page; `edits` stores a new version whose parent is the one edited,
  with `edits.json` beside it (the operations, and each touched bar before
  and after). Undo is the list one step shorter. 130 ms for a 61-bar part.
- **A bar an edit leaves not adding up is kept and flagged, never repaired**:
  marked on the page, said in the bar panel, and a `bar-length` doubt
  (`"from": "edit"`) on the saved version. Do not add padding or trimming.
- **The preview PDF is checked for being whole** (`engrave.py`, 2026-12-02):
  LilyPond writes its own bar count in the log and `complaints()` says when
  bars of the file are missing. `musicxml2ly` drops music after repeats that
  are opened and never closed; `close_repeats` takes them out of its copy.
- **A new kind of doubt goes in `tests/doubt_kinds.json` and gets a sentence**
  in `app/src/lib/doubts.ts` (and what to look for in `about.ts`); `tests/test_doubt_kinds.py` finds the kinds in
  the source and fails otherwise (so does vitest, on the sentence).
- **Texts, rehearsal marks and fermatas are edits too** (`text` and `fermata`
  in `edits.py`, `texts.py`, `EditorTexts.svelte`; 2026-12-02). A text is one
  line both ways, named by its place among the bar's texts. A preview with
  nothing selected shows the page of the last edit's bar, not page 1.
- The server draws a copy of the file with ids (`m-<part>-<bar>`,
  `n-<part>-<bar>-<note>`); Verovio keeps them, and a tap is resolved to
  them. Verovio draws all parts' bars as one measure under the first part's
  id. A one-line staff's line is E4 (measured).
- What an edit does that was not literally asked for, all said in the design:
  beams of a voice whose rhythm changed are redrawn by the beat, divisions
  are restated exactly, bar numbers move, a whole-bar rest follows a new time
  signature. Nothing else.
- `formats/` is a registry (importer returns MusicXML, exporter reads it,
  each says what it loses). Only MusicXML and `.mxl` carry a percussion part
  whole. **MuPDF does not apply a nested `<svg>`'s viewBox or the page's
  style block**: the first PDF export was two noteheads filling the sheet,
  then had no stems. Look at an export before believing it.
- music21 is optional (`sheeets[formats]`) and not installed here or in the
  image; MuseScore's importer has never run.
- **The app has the whole library on the device** (`app/src/lib/offline/`,
  `docs/apps.md`, "The copy on the device"): one fetcher under `Api`, no code in
  any screen. A new route that writes either gets a rule in `changes.ts` (its
  effect on the kept answers, and the server taking the same id twice) or it
  needs the server. Run `app/tools/offline-walk.mjs`, and before a release
  `tools/android_offline.py`. After a change to how the app starts or to
  what it keeps in files of its own (`begin.ts`, `guard.ts`, `localkeep.ts`,
  `public/early.js`): `app/tools/loss-walk.mjs`. An edit goes to those files
  with its frame, and a start takes the later of them and localStorage: a new
  key that must survive a kill goes into `DEAR` (`localkeep.ts`).
- **A piece is duplicated whole, on the server** (2026-12-08;
  `server/duplicate.py` says what goes and why): new rows naming the same
  blobs, every version (a marking is anchored to the version it was drawn
  on), its answers, proofread marks, reading jobs, details, viewer settings
  and history; markings only when the person says so in the dialog
  (`DuplicateDialog.svelte`); never a set list. It needs the server (no
  device can name the copy's versions), so the button is disabled offline.
  A copied version's provenance carries `copied_from`, which keeps a copy of
  a written-out part from being taken for the part.
- `app/tools/tablet-walk.mjs <url> <token-file> <piece> <out>` is a tablet,
  upright and lying: the editor's panes, the page filling the screen, two
  fingers on a page and a stroke drawn while it is held closer.
  `app/tools/upload-walk.mjs <url> <token-file> <out> <a.pdf>` is several files
  at once. `tools/android_stand.py` does the stand and the editor on a connected
  Android device and keeps pictures: look at them. `app/tools/csp.mjs <exe>` starts the **built** app and fails where a
  style inside an inline SVG is blocked: the fault it is for (staves with no
  lines, `NOTES.md`, "The staves with no lines") is in no browser and no test.
- `app/tools/edit-walk.mjs` carries out an edit in a real browser with a
  picture at each step (it saves a version: local servers only);
  `tap-staff.mjs` prints what a tap at a staff height became.
- Not tried on the tablet. Selecting a run of notes by touch does not exist
  yet. A bar being written into is drawn narrow, which makes the second tap
  fiddly; zoom or the letter keys get round it.

## Instruments and MIDI keyboards, from 2026-12-20

The Instruments tab (`routes/Instruments.svelte`, loaded when first opened) plays every recording
live. Read `NOTES.md`, "Instruments played live, and MIDI keyboards", before changing any of it.

- **Score playback and live playing share one voice code** (`lib/voices.ts`) and one AudioContext
  (`lib/audio.ts`). `player.trace.test.ts` holds score playback to what it was, call for call; a
  change to `voices.ts` that moves its hashes changes what the owner hears on the stand, and must be
  meant.
- `lib/midi.ts` is the only place that talks to MIDI (a `Source`: Web MIDI today); `lib/controllers.ts`
  binds roles, never devices, and says per profile where its figures come from. A profile's figure is
  "read off the owner's keyboard" only when it was (the M32's knobs, 14-21, and its identity reply).
- Windows lets one program hold a MIDI port: a script that opens the M32's port while another is
  reading it gets nothing. `app/tools/instruments-shots.mjs` never opens it.
- Nothing is sent to a controller's HID interface; `lib/hid.ts` only reads, and is a hook for the
  M32's HID driver (buttons, encoder, lights, screen), which is built on its own branch.
- **Variants, sample libraries and MIDI out (phase I2)**: `lib/variants.ts` (a variant laid over
  untouched recordings; `localStorage["sheeets.variants"]`), `lib/sampler/` (SFZ, SF2/SF3, Decent
  Sampler and plain recordings named by note (`raw.ts`) read in the browser, kept in IndexedDB
  `sheeets-sounds`, played by `sampler/play.ts` as the voices' `Others`), `lib/midiout.ts` (score
  playback stamped ahead, a channel a part, drums on 10). Libraries and variants are the account's:
  `server/sounds.py` keeps the recordings in the blob store by sha256 (resumable 8 MB pieces, new
  tables only, counted by `Store.forget_unused`), `sampler/sync.ts` sends a set once and fetches an
  instrument's recordings on another device when it is first played. A piece played as written
  runs the player's old `fill`; a changed part or MIDI out runs `otherwise.ts`, which only
  `scoresound.ts` loads. Nothing of it loads at app start: Listen reads two localStorage keys and
  imports the rest only when something is chosen. NOTES, "Variants, sample libraries and MIDI out".

## Icons, one meaning each

Lucide only, in `app/src/lib/icons.ts`, which is the table; `icons.test.ts`
fails on an icon in use that is not in it, on a row nothing uses, and on the
plain `Pencil` and `CircleCheck` anywhere. An icon never means two things and a
thing never has two icons. Change the table first, then the screens.

| icon | meaning |
|---|---|
| `BookOpen` | Play: open the piece on the stand (also a set list's "Play") |
| `FileMusic` | Edit: change the piece itself |
| `ListChecks` | Check: doubts and review of a reading (nav Review, Library's Check) |
| `PenLine` | draw on the page |
| `Music2` | write notes (Edit's Write) |
| `MousePointer2` / `Hand` | Edit's Select / select a marking |
| `TextCursorInput` | a text marking changed (markings history) |
| `ZoomIn` / `ZoomOut` | zoom; `Plus` / `Minus` are only for add one more and larger / smaller, never zoom |
| `X` | close, or take away |
| `Check` | chosen, or right |
| `History` | the piece's and the markings' history |
| `ClipboardList` | Said and sent |
| `Play` | sound playback only (the triangle); `Headphones` listen on the stand |
| `Piano` / `KeyboardMusic` | the Instruments tab / a MIDI keyboard or controller |
| `CircleDot` / `CircleStop` | record a take from a MIDI keyboard / stop recording it |
| `MoreHorizontal` | More |
| `Undo2` / `Redo2` | undo / redo |
| `ArrowLeft`, `ChevronLeft` / `ChevronRight` | back, previous / next page |
| `Type` / `TextCursor` | a text marking / rename |
| `Copy` / `CopyPlus` | copy what is selected / make another of this (a set list, a piece, a bar) |

Every other icon and its meaning is in `icons.ts`. A new icon gets a row there
with one meaning, or an existing icon is used instead.

## Two names: the original and the reading

Decided 2026-12-05 (spec `2026-12-05-one-piece-screen-design.md`, "Two names,
everywhere"). Everything shown to a person uses two words:

| word | is | replaces |
|---|---|---|
| **the original** | what the owner uploaded: a PDF, a scan or a photo | "scan", "the page" (meaning the upload), "the PDF", "the uploaded file" |
| **the reading** | what Sheeets read from it: the music played, edited and checked; edits make new versions of it | "the file", "the transcription", "the result" |

Examples: "Read the original again"; "The reading has 4 doubts"; "Bar 509: the
reading has E sharp, the original prints E"; Check shows the original beside
the reading. Another engine's version is always qualified ("the second
engine's reading"), never "the reading" alone. "Page" for a page of music
stays (a page turn, the page shown, drawing on the page).

One deliberate exception: the engine-difference details say "the reading at
audiveris has ..." and "this file has ...". Python reads those words
(`dropped_bars.py`, `two_engines.py`, `confirm._BARS`) and so does
`lib/about.ts`, which says them to the person in the two names. Leave them
unless every reader is changed with them; `test_naming.py`'s `READERS` holds
each reader against its writer.

Scope: every label, button, tooltip, notice and empty state in the app; every
doubt text the server writes (`detail`, `resolved`, suggestions, `offers.SAID`,
`choices.LABELS`) and the server's `HTTPException` and `ValueError` messages.
Internal names stay: `scan`, `scanPath`, `ScanLeaf`, `musicxml`, `file`, data
keys, routes, CSS classes. Stored sidecars are not rewritten: a piece read
before shows its details in the old words until it is read again, so
`lib/about.ts` parses both wordings and says either in the new ones.

Two guards keep it: `app/src/lib/naming.test.ts` (every string the app can
show) and `tests/test_naming.py` (doubt texts, notices and warnings: every
string of a module that writes them, and of the modules in `FEEDS_SHOWN`
whose lines a caller makes into a doubt or warning, such as `reconcile`,
`engrave` and `recognize/movements`; progress lines, command-line help, log
lines, regular expressions and the words a reader compares aside). Each has
an allow-list, every entry a pattern and why; add to it only for a page of
music or a file the app downloads. A new module whose lines reach a doubt
goes into `FEEDS_SHOWN` with where they go.

## Feedback, from 2026-11-30

Design: `docs/superpowers/specs/2026-11-30-feedback-design.md`. **How to pull
and score it: `docs/feedback.md`; read that before touching `fleet/feedback/`.**

- A person's proofreading is the answer key real paper never had. Three
  things are kept beside the answers on doubts, and none changes a file:
  remarks (`wrong`, `missing` + what, `unclear`, `note`; on a bar or a point
  on the scan), proofread marks (append-only ranges), and what was sent.
- `sheeets/feedback.py` is pure, like `notes.py`: `diff` (any two versions),
  `truth` (which bars a person vouched for, and how), `score`.
  `server/feedback.py` is the tables and routes, `server/feedback_cli.py`
  is `sheeets feedback pull | score | token`.
- **A bar nobody marked, changed or answered is not truth.** Never score a
  reading against the whole of a `key.musicxml`; only against its vouched-for
  bars. And bars known only from a doubt's answer are the bars the reading
  already suspected: they are in the doubt kinds' record and in no accuracy.
- A version is a *reading* iff a `jobs` row names it; anything else a person
  made. There is no column for it, on purpose (two modules insert eight
  values into `versions`).
- Nothing leaves a library unless a person presses Send for that piece, the
  sending is a frozen manifest, and the developers' token (`kind="feedback"`)
  reads what was sent and nothing else. `pull` refuses a folder git would
  track. Pulled feedback is real music: `fleet/feedback/` only.
- A figure from pulled feedback is real paper **over the proofread bars of
  the pieces the owner chose**. Quote it with its coverage. It is not a
  ceiling and not "accuracy on real paper".
- The Proofread page (`#/proof/<piece>`) puts the scan *above* the reading
  up to 1279 px: three columns on the 1200 px tablet drew noteheads too
  small to judge, and one pane at a time took the scan away.
  `node tools/shots-proof.mjs <url> <token-file> <out> <piece>` for
  screenshots with a bar chosen.

## Where this is up to

**Both halves run end to end on ten real scans, and the honest summary is that
`extract` works and `retype` varies enormously with the paper.**

`extract` — cut a staff out of a scan and lay it out as a part — is the settled
half. It is verified against a bound nineteen-stave score, a photograph, a
photocopy of a photocopy, and a book of thirty-two pages holding twenty parts.

`retype` — recognise the music and set it again — produces a PDF on all ten,
and that is the *only* thing true of all ten. On the two Ruslan parts it is
close to usable: 402 measures against the 403 the pages number themselves,
LilyPond's bar check clean, rehearsal letters in, page fits the paper. On the
worst photocopy it reads 93 bars of about 104, and 46 of them do not add up.
The spread is the fact, and `FLEET.md` keeps the table.

What a fresh part now carries beyond the notes: multi-measure rests drawn as
one numbered bar, dynamics, `solo`, rehearsal letters where their bar is known,
and instrument changes where a closed vocabulary can vouch for the reading.
What it does not carry: **trills** (Audiveris returns no `<trill-mark>` and no
`<wavy-line>` at all — nothing downstream can restore what was never read), and
anything else printed beside the staff that the vocabulary cannot name, which
is reported as a list of bars to check rather than dropped silently.

The current open faults are the last section of `NOTES.md`. The two that matter
most: the timpani part's system 6, where the page's rests of 4/16/24/14/34/3
come out as one 73-bar lump because six different single corrections fit the
arithmetic equally well; and the trills.

## The rule this project turns on

**Measure, then write it down.** This is image processing on real paper: every
"obviously correct" threshold here has already been wrong once, and the failures
are quiet — a wrong number of staves, not an exception. So:

- Print what a page actually contains before believing a change helped.
- When you learn something (a dpi, a skew, a threshold that separates two
  things), put the number in `NOTES.md`, not in a commit message.
- Never state that something works against a real score unless a real score has
  been through it. `docs/command-line.md`'s "verified / not verified" split (moved out of the README, 2026-12-07) is load-bearing;
  keep it honest.

## Two halves, and the difference between them

`extract` is geometry: it cuts the right staff out of the scan. It can be
checked by looking, and it is verified against a real score.

`retype` is recognition: an OMR engine reads the music and LilyPond sets it
again. It **guesses**, and it guesses plausibly. Everything in that half is
built around not trusting it: every measure is added up against its time
signature, the bars in the scan are counted before recognition happens so a
missing bar can be seen at all, and the result carries a `trustworthy` flag and
a page-by-page report rather than prose.

Never soften that. If a change makes the retype path look more confident than
its numbers justify, it is the wrong change.

## A part carries evidence a score does not

A page prints its own answer key: a bar number over every system after the
first, and a count over every multi-measure rest. `barnum.py` reads both and
`reconcile.py` makes the recognition agree with them. This is the only outside
check the retype half has, and it caught a failure nothing internal could: a
401-bar timpani part recognised as 255 measures, every measure of it well
formed.

Rules that keep it honest, and that must survive a refactor:

- **A bar number belongs to the system; a rest count belongs to a staff.**
  That distinction is the whole reason this works on a score and not only on a
  part. The number printed above the top staff counts the same bars for the
  percussion at the bottom as for the cornets at the top, so it is read there
  and used for any staff. The multi-measure rests are read on the staff being
  extracted (`reconcile.staves_by_page`) — read them off the top of a score and
  they are the first instrument's.
- **Nothing is used unless it is a *run*.** `numbers_are_worth_using` wants
  most systems to carry a number; `choose` takes the longest ascending
  selection; `drop_what_the_page_denies` throws out any number that makes
  nonsense of the systems either side of it. A misread number is a plausible
  number in the wrong place and it spoils *two* spans, not one.
- **Arithmetic before OCR.** Once the printed bars are counted, the total of a
  system's rests is forced by the bar numbers. One unreadable count is solved
  for. A count that was read is **not** corrected to fit the sum (changed
  2026-12-10, `NOTES.md`, "The scan campaign, round s2"): the old rule (one
  change that fixes the sum and looks like a misreading) set 10 counts on the
  pictures and 7 of them were right counts made wrong, because the bars it
  sums are the recognition's, the weaker witness. A count is read off the
  digits' shapes as well as by tesseract (`barnum.count_digits`); counts that
  do not add up are refused and reported. On the fleet no count was lost and
  the timpani part's system 6 came right (375 -> 398 of 401 bars). One
  refusal is not the count's fault (round s8, `NOTES.md`, "The scan
  campaign, round s8"): the first engine ran the rest into the bar after it
  (a whole-bar rest, a `<backup>`, that bar's first notes, all in one
  measure), so the system is a bar short. Where every count is read and the
  shortfall is exactly one bar per such measure, the measure is cut in two
  at the missing barline (`reconcile._run_together`,
  `score_xml.cut_rest_from_notes`): the rest gets the count the page prints,
  the notes a bar of their own, and both are said at their bars. The count
  is still never changed to fit.
- **A restored rest is not a guess** — a multi-measure rest has no content
  beyond its length — but changing a rest's length silently would be. Every
  change is reported and lands in the report's warnings.
- **Padding is for the numbering, not for the music.** Where bars cannot be
  recovered they go in as rests so that bar 300 is still bar 300, and they are
  named for proofreading. Never quietly.
- **The page's systems and the recognition's are not always the same count.**
  Audiveris splits a printed system in two; a crooked page loses one to the
  detector. Throwing the page's numbers away when the counts differ discards
  the only outside evidence there is — and on one part it also discarded ten
  rehearsal letters that had been read correctly. `reconcile.align_spans`
  lines the two up by how many bars each holds, allowing a page system to take
  several recognised spans and a few recognised spans to be left out, and
  refuses unless the answer is clearly better than pairing them off.
- **A letter may only be placed where its bar is known.** A player trusts a
  letter, so a letter in the wrong bar is worse than none. Nothing is placed
  in a system whose bars the reconciliation could not line up (its total is
  right and its insides are not), and a page's letters are all refused if any
  two would share a bar or come out of order — rehearsal letters ascend, which
  makes the mapping checkable.
- **The barlines may only put a *floor* under a bar number.** They are the
  independent witness that catches a number read as something else entirely,
  and the first version of `_page_agrees` used them wrongly: it added up the
  multi-measure rest counts read off the system and refused any bar number
  that disagreed with the total. Those counts are the unreliable half — the
  dropped tens digit is the whole reason this machinery exists — so it was
  asking the suspect to vouch for the witness, and it silently cost a timpani
  part seventy-three bars. What the paper can honestly say is that a system
  cannot hold *fewer* bars than it has barlines, and cannot hold more unless
  there is a multi-measure rest to hide them in.

## Shape

Roughly 8,900 lines of Python under `src/sheeets/`, 2,900 of tests, no score
in the repository. Stages are independent and registered, and that is worth
protecting:

- The transcribe half is `render.py` (prepare the page) → `recognize/` →
  `barnum.py`/`reconcile.py` → `score_xml.py` → `notes.py` (compare the
  readings), wired only in `transcribe.py`. `notes.py` and `render.py` import
  nothing later than `detect/`; keep `notes.py` pure.

- `sources.py` → `detect/` → `layout.py` → `select.py` → `crop.py` →
  `reflow.py` → `export/`, wired only in `pipeline.py`.
- The retype half is `barnum.py` (read the page's own numbers) →
  `recognize/` → `reconcile.py` (make the two agree) → `score_xml.py` →
  `engrave.py`, wired only in `retype.py`.  `reconcile.py` is pure functions
  over a tree and a list of facts; keep it that way, it is the part most
  likely to need arguing with.
- A stage may not import a later one. `detect/` must not know what an exporter
  is; `export/` must not know how staves were found.
- New detector, exporter or recogniser: implement the protocol and `register()`.
  No `if` in the pipeline.
- `recognize/` is a seam, not a feature. No OMR engine ships here; two are
  driven as external programs (`recognize/engines.py`) and found by environment
  variable. Writing half an engine would be worse than none.
- `score_xml.sanitize` may only make *structural* repairs — things that stop an
  engraver dead. It must never change which notes are played, and every repair
  it makes is reported.

## Look at the PDF

The retype half checks itself with numbers, and the numbers are worth what they
say — but the first time the retyped timpani part was *looked at* rather than
counted it was correct and unusable: multi-measure rests drawn as two dozen
empty bars, the instrument's name half off the paper, the publisher's imprint
sung across bar 211 as a lyric, and a line with thirty bars on it. None of that
appears in any figure the run prints, and none of it would have been found by
adding another check.

So: open the PDF. Render a page and read it before believing a change to the
engraving helped. `NOTES.md` has the four faults and what each one turned out
to be.

**Then put it beside the scan.** Looking at the fresh part alone is already
worth more than every number the run prints, and it is still not enough: the
faults it cannot show are the ones where something on the page is simply
*absent* from the output, because a page with nothing wrong on it looks fine.
Setting the retyped timpani part next to page 2 of its scan, at the point
where every count agreed and LilyPond had no complaint, showed two whole
classes of loss at once — fifteen boxed rehearsal letters and every one of the
part's trill signs. Neither is in any figure, and neither would ever have been
found by looking at the output on its own.

**And check what the engraver said.** `LilyPondEngraver.engrave` keeps the log
and `Engraved.complaints()` reads it. A failed bar check means the barline grid
is wrong from that point to the end of the part, and no count of measures can
see it: the run that put a timpani part 915 pt wide on a 595 pt page printed
402 measures, 402 bars, six flagged, and one line in a log nobody read.

## How testing works here — read this before running anything

Three layers, and they test different things. The first needs nothing but the
checkout; the other two need the fleet, which is real copyright music and is
**not in this repository**.

| layer | what it proves | what it needs | how long |
|---|---|---|---|
| **1. unit tests** | nothing was broken structurally | the checkout only | ~1 min with `-n 12`, ~4 min without |
| **2. fleet, geometry** | staves are still found on real paper | the fleet PDFs | ~4 min |
| **3. fleet, `--retype`** | the music still comes out | fleet + Audiveris + LilyPond + tesseract | 25–40 min cold |

```console
PY=C:/Users/spill/.venvs/sheeets/Scripts/python.exe        # not the global python

$PY -m pytest -n 12                                       # layer 1, 2,122 tests, in parallel
$PY tools/fleet.py --manifest fleet/fleet.json
$PY tools/fleet.py --manifest fleet/fleet.json --only castell --retype
$PY -m sheeets.cli retype fleet/scores/ruslan-timpani-part.pdf \
    --part all -o out.pdf --workdir work/ --reuse
```

**Where the fleet is on this machine.** `fleet/` in the checkout
(`C:/Users/spill/Code/Sheeets/fleet/`) — `scores/` (nine PDFs, ten cases),
`fleet.json`, `rule-parts.json` (the book's twenty parts),
`fleet.results.json` (the baseline the change column diffs against), `work/`
(cached recognition for castell, prismatic, timpani and ruslan-perc) and
`out/`. **The whole folder is gitignored and must stay that way**: it is in
the tree for convenience, not in the repository. It was kept outside until
2026-11-10 because the checkout then sat in a synced OneDrive tree, where an
ignore rule stops a commit but not a sync; the checkout has since moved out
of OneDrive, so that reason is gone. If the checkout ever moves back under a
synced folder, move `fleet/` out again first. The paths inside both
manifests are absolute and were retargeted on the move — retarget them again
(recipe in `fleet/README.txt`) if the checkout moves.

**`tests.md` in the repo root is the private index of that fleet** — which
file is which case, what each one historically broke, the measured geometry
per case, and the baseline table. It is gitignored, along with `fleet/`,
`*.pdf`, the manifests and `work/`, `out/`, `scores/`. `FLEET.md` stays the public
description and names no real file; anything that names one goes in
`tests.md`. **Keep it that way**, and add to `tests.md` whenever a case
teaches something about *that page*.

**The toolchain on this machine, installed 2026-08-27.** All three layers
run. Check with `sheeets engines` rather than assuming, and if a layer cannot
run, **say which one and why** rather than reporting the layers that did as
though they were the whole net.

| | where | how it is found |
|---|---|---|
| Python + `sheeets` | `C:\Users\spill\.venvs\sheeets` | **use this venv, not the global Python** |
| Audiveris 5.6.2 | `C:\Users\spill\tools\audiveris\Audiveris.exe` | `SHEEETS_AUDIVERIS` (user env var) |
| LilyPond 2.24.4 | winget package dir, `bin` on PATH | `lilypond` on PATH |
| `musicxml2ly` | `C:\Users\spill\tools\bin\musicxml2ly.cmd` | that dir is on PATH |
| tesseract 5.4.0 | `C:\Program Files\Tesseract-OCR` | on PATH |
| legacy `eng.traineddata` | `C:\Users\spill\tools\tessdata` | `TESSDATA_PREFIX` (user env var) |
| sound library build (41 GB, HOME-GAMING) | `D:\sheeets-sound\` : `sheeets-sound-cache-merged`, `sheeets-sound-cache-fs2`, `sheeets-sounds-built`, `sheeets-sounds-built-chunks`, `sheeets-sound-research` | moved from `C:\Users\spill\` on 2026-12-26; junctions with the same names there keep the old paths working (never delete those recursively) |

Both env vars are set for the user, so any program can pick them up, not
only this session. The venv is outside the OneDrive tree on purpose.

**The global Python cannot run the suite.** Something in the user's global
site-packages installs a top-level `tests` package, and `from tests.conftest
import SPACE, STAVES` binds to *that* one — two collection errors and no way
to run. This repo's `tests/` has no `__init__.py`, so it loses to a regular
package whatever the path order; a `PYTHONPATH` fix does not help and adding
an `__init__.py` here to win a fight with an unrelated package would be the
wrong repair. Use the venv.

**Audiveris 5.6.2, not the newest.** 5.11.0 exists. 5.6.2 is the nearest
*release* to the 5.6.3 tag the fleet's numbers were measured against, and
recognition output is what the whole baseline compares to, so the version is
pinned deliberately. Upgrading is allowed — but it is a fleet-wide change and
belongs in a run where the change column is read, not a quiet bump. The
Windows MSI carries its own Java 21, so the Java note above applies only to
building from source.

**`work/` was not in the archive**, so the first `--retype` run here is a cold
one: 25–40 minutes over all ten. Keep the directory afterwards — with it a
fleet run is about four minutes.

## The test suite

**2,122 tests, no score and no OMR engine needed, about a minute with
`-n 12`** (pytest-xdist, in the `dev` extra; 226 s in one process) — all pass
on this machine; four skip where tesseract or LilyPond is missing. They are
the fast half of the safety net; the fleet (next section) is the slow half, and
neither substitutes for the other. Every test here is named as a sentence about
the behaviour, and where a test exists because something was measured and found
wrong, its docstring carries the measurement — those docstrings are the reason
to read a test rather than skim it.

```console
pip install -e .[dev]
python -m pytest -n 12              # all of them, in parallel
python -m pytest tests/test_marks.py
python -m pytest tests/test_reflow.py::test_a_one_staff_system_still_has_barlines
python -m pytest -k "barline or rehearsal"
```

**Where the pages come from.** No real music is committed — it is somebody's
copyright and it is megabytes. `tools/make_fixture.py` *draws* a page instead:
evenly spaced staves, barlines, note-shaped ink, optionally tilted by a known
angle so the deskew can be checked against a number rather than an impression.
`tests/conftest.py` puts that on the path and exposes it as fixtures
(`score_pdf`, `page_image`, `expected_tops`). Tests that need MusicXML build
the tree with `ElementTree` in the test itself, shaped the way Audiveris
actually writes one.

| file | tests | what it holds down |
|---|---|---|
| `test_detect.py` | 8 | Staff finding: long horizontal runs, Otsu, deskew against a known angle, a line broken into fragments, and a staff recovered where the grid says one belongs — plus that nothing is *invented* where the grid is already even. |
| `test_layout.py` | 9 | Grouping staves into systems. The three signals — a barline joining two staves, equal group sizes, the gap between them — each get a case that the other two get wrong. |
| `test_crop.py` | 5 | The band around a staff: keep the markings, leave the page furniture. |
| `test_select.py` | 9 | `--part`: `bottom`, `top`, an index, a range, `all`, `name:`. Includes the OCR'd-name matching and the sticky staff memory that stops nineteen labels being read on all 27 pages. |
| `test_reflow.py` | 12 | Cutting a system into page-width pieces. Barlines vs stems, never cutting mid-bar, a faint barline, a one-staff system, and not slicing through something printed over the barline. |
| `test_pipeline.py` | 8 | The extract path end to end on a drawn page, plus the manifest round-trip and that a missing part is a warning and not a crash. |
| `test_cli.py` | 4 | `inspect` and `extract` from the command line, including the overlay. |
| `test_book.py` | 8 | Splitting a book of parts by its page headers, using headers as OCR really returned them. |
| `test_recognize.py` | 30 | The recognition *seam*. No engine ships here, so what is tested is the registry, the protocol and the wiring — plus rejoining the movement files Audiveris writes when it thinks a system is indented, which is where the photograph case lost two thirds of its music. |
| `test_barnum.py` | 20 | Reading the page's own bar numbers and multi-measure rest counts, and `bars_wanted` arithmetic over them, including boxed numbers printed high and two unnumbered systems split only when the sum is exact. |
| `test_reconcile.py` | 13 | Which witness is believed where — the printed numbers or the barline count — and the two placement guards. Getting this backwards silently drops bars out of the middle of a part, which is exactly what it did once. |
| `test_marks.py` | 28 | Rehearsal boxes and the words beside the staff: finding a box by its four strokes, keeping one whose letter cannot be read, the sequence logic, and the vocabulary matcher with the junk readings that broke it. |
| `test_score_xml.py` | 48 | The biggest file, and the part of retyping that needs no engine at all: joining pages, checking every bar against its time signature, multi-measure rests, spanners, voices, over-long bars, note naming, and LilyPond's own complaints. |
| `test_retype.py` | 11 | The retype wiring: a page counted, joined, checked and reported, and the result telling the truth about how much of it to trust. |
| `test_notes.py` | 19 | MusicXML as notes and the comparison: a wrong pitch, a wrong length, a missing bar and a multi-bar rest each counted as what it is, and a missing bar not shifting every bar after it into an error. |
| `test_render.py` | 15 | Page preparations: the registry and chained names (`levels-fit25`), a fitted page landing on the staff size asked for, and uneven lighting divided out without the ink going with it. |
| `test_transcribe.py` | 57 | The transcribe wiring with a canned recogniser: every part kept, pages joined part by part, the vote and its refusal to vote, the metre correction, the per-page fallback when a reading fails, and every doubt reaching the sidecar. |
| `test_two_engines.py` | 155 | One engine writes, the other checks: agreed bars unlisted, differing bars listed with both versions, nothing swapped, either engine failing, noteheads crossing over, Copisteria's system breaks (from its own `.reading.json` first, barlines otherwise; a mid-line clef and a `:||:` are not breaks; stale breaks cleared), where its multi-bar rests sit, a page the second engine could not read said once, time and key signatures held against what the page prints, each differing bar's confidence for the review order, rests taken together when the two readings count them differently, and a part only a later page has not stopping the others being compared. |
| `test_witness.py` | 13 | Copisteria's reading held against its own file: a tuplet bracket set aside, a tuplet with no sign seen, note values that differ, and a page whose reading does not line up left unchecked. |
| `test_decisions.py` | 8 | Taking the second engine's bar on a person's choice: notes replaced, number and line break kept, durations restated in common divisions, refused under a stated different clef, key or time, and unknown is not different. |
| `test_dropped_bars.py` | 20 | A bar the page shows and Audiveris read, put into Copisteria's file: only where the barlines count Audiveris's bars, the place is certain and the frame is the same; later bars renumbered, doubts following their bar; otherwise a suggestion. |
| `test_rhythm.py` | 66 | A bar laid out again from its heads, beams and tuplet figures: chords by position, voices by stem, a triplet group on its own grid, each voice filling the bar in one way only, heads paired one for one with the file's notes, and nothing done when any of that fails. |
| `test_lineup.py` | 21 | Lining up part of a page: one staff dealt out in order, the one choice of clef marks that fits, a short system left out and never placed, a page with fewer parts, and refusal where a rival arrangement fits the notes too. |
| `test_chosen_bars.py` | 13 | A bar put in, taken out or written as the bar before on a person's choice, every doubt following its bar, and each refused where the file is no longer as the doubt found it. |
| `test_server_device.py` | 9 | What a device asks for its own sake: a page in the shape of its screen and refused outside sane sizes, a system taller than the page made to fit it, a scan kept without being read and read later, and a piece, a set list or a remark sent twice under one id being one. |
| `test_one_page.py` | 10 | One page of a score drawn without the rest: the same bars as in the whole drawing, its clef and key stated, no bar lost between two pages however wrong the starts were, and the same drawing from a process of its own. |
| `test_server_actions.py` | 26 | The five offers taken through the API (`take`): a new version each, reviews carried, a second press refused, a settled difference offering nothing. |
| `test_server_choices.py` | 25 | A doubt's bar drawn each way it could be: the drawn bar is the bar a take writes, the route changes nothing, a bar under another clef shown but not takeable, differing notes marked, the bar's box on the scan (and none where the boxes do not fit the page), and each choice leaving in the feedback what the old buttons left. |
| `test_evidence.py` | 10 | What a doubt is about, found on the page and shown from both readings: a bar, a line, bars named, words outlined, a title, a whole page, nothing for the whole piece; the second reading only where it differs. |
| `test_extra_bars.py` | 15 | Bars the page does not print: one printed bar cut in pieces (each piece's music starting where the last stopped) and a line cut by the image's edge — listed, never merged. |
| `test_missing_bars.py` | 21 | Bars the page shows and the file lacks: Copisteria's file held against its own barlines, per clef line and line by line, so a one-line staff written as one bar is said, and a bar dropped from the empty edge of a line named where it fell, with a faintly seen repeat sign said. |
| `test_frame.py` | 56 | The frame set to what the page prints, from Copisteria's own detections: a time signature the file stretched bars to avoid, a clef change the file lacks (notes kept on their staff positions), a tuplet with no number or bracket on the page written plain, and an octave-figure clef listed. |
| `test_engrave.py` | 6 | A repeat or ending opened and never closed, and the dashed line after a "rall.", taken out of the copy that is engraved, and a PDF that lacks bars of the file saying so. |
| `test_doubt_kinds.py` | 1 | Every kind of doubt the source can make is in `doubt_kinds.json`, which the app's sentences are held to. |
| `test_review.py` | 17 | One review order over every doubt: bars the file lacks, bars read two ways, other open bars by confidence, bar-less doubts, checker-agrees bars, then records and text; nothing dropped; the sidecar and `two_engines.review_order` saying the same order. |
| `test_scan_text.py` | 30 | The words beside the staff read off a drawn page: the closed list and what may stand alone in it, letters tesseract cannot tell apart, lines that are one text joined and two tempos kept apart, half a text never sure, a metronome mark as a note, an equals sign and a number, the holes in the figures, a staff only the first engine saw, and front matter's words not read twice. |
| `test_staff_text.py` | 49 | The words above and below the staff: a PDF's spans gathered into lines (a metronome's note put back, a frame's lines one text), what is and is not staff text (digits, chord symbols, a staff's name), a text written over the bar its left edge stands at with its weight and slant, a metronome mark with its words kept, a text whose bar is not known or that stands at no staff listed and not written, rehearsal letters set to the page's text, an engine's misreading of the same words taken out, and no note touched. Off a scan: sure words written with their doubt saying so, unsure ones offered with their bar, words the bar nearly says already left, no rehearsal letter changed. |
| `test_repeat_signs.py` | 42 | Bar-repeat signs: a bar written out from a seen sign un-listed and named once per page, an empty bar filled only where Audiveris read a one-bar sign, any other empty bar on such a page a doubt, two-bar and beat repeats listed, and `<measure-repeat>` opened and closed. |
| `test_noteheads.py` | 23 | Noteheads read off the page from the first engine's own boxes: a cross (thick or thin strokes) or a triangle point down written only with a second witness on that line, anything else listed and offered, a head the file has as a cross never called another shape. |
| `test_strokes.py` | 21 | Tremolo strokes counted from the image, on a stem and over or under a whole note: close together inside the staff, on a broken stem, and not a ledger line, a short beam or a word over a beam. |
| `test_sheets.py` | 13 | The printed pages on one sheet: framed cards and facing pages cut, a copy told mark for mark, the box a system draws round itself not taken for a card. |
| `test_printed_parts.py` | 18 | Where one printed part ends and the next begins, from the heads of the pages: another name with a title, the title block again, another number; a movement's heading, an instrument over the first bar and "wooden mallets" are none of these. |
| `test_several_parts.py` | 15 | A file of several printed parts read part by part and set under one another, a part printed twice in it once, a part that begins on a later page numbered from there, one part's failure not costing the others, and an ordinary file handed on untouched. |
| `test_papers.py`, `test_paper_desk.py` | 43 | A piece of several printed parts laid out one after another, each from its own bar 1 and with its own head, no filling bar shown; edited on a desk for each part; played part by part; and a piece without the reader's mark to the byte as it was. |
| `test_server_split.py` | 11 | A printed part made a piece of its own with its pages, doubts and markings, once however often it is sent, and the piece it came from untouched. |
| `test_share.py`, `test_server_sharing.py` | 57 | Some of the instruments on one staff as a piece of its own: what is an instrument and what only a place, every note kept or counted as left out, a place where nothing was read never made a rest, and other readings of a bar offered without the others' notes. |
| `test_apart.py` | 1 | The drawing processes end when their server is gone, killed too. |
| `test_page_spans.py` | 5 | Which page a bar is on when each printed part counts its own bars. |
| `test_rest_counts.py` | 30 | The number over a multi-bar rest read and written in, a bar number not taken for one, a thick line with no number or no sign said. |
| `test_rest_cells.py` | 21 | What stands between two barlines round a thick line is a rest of many bars, whatever was read there; one real note and nothing is said, also of a note the page has no place for. A leaning line is followed; a rest a copyist drew as two blocks is said. |
| `test_rest_signs.py` | 10 | The old rest signs counted by what they are, on worn copies too. |
| `test_rest_run_in.py` | 14 | A long rest the engine ran into the bar of music beside it put in as its own, the notes kept; not where the heads differ or the drawing was there first; words go with their bar, a boxed letter to the bar it stands over the start of; a leaning line. |
| `test_rest_by_marks.py` | 5 | An unread rest's length from three or more boxed bar numbers after it, and every reason not to. |
| `test_waved.py` | 8 | A roll or trill drawn as a wavy line written on the notes it stands over. |
| `test_digits.py` | 26 | A music font's digits told by shape, the second witness for a count. |
| `test_repeat_shape.py` | 13 | The one-bar repeat sign and the signs on a barline known by their ink. |
| `test_sign_bars.py` | 14 | Bars of repeat signs the reading has none for put in, and nothing after a bar not known. |
| `test_slashes.py` | 11 | Rhythm slashes as slashes, a beat each; a lone stroke among notes only in a part that prints them. |
| `test_octave_ink.py` | 9 | Octave lines and clefs held against the figure printed: a pedal mark is no 8vb, and a sign between two lines of music is its own line's. |
| `test_one_staff.py` | 11 | A staff the engine found twice is one, also with a hole in its line, and two pages on one sheet keep their staves. |
| `test_drum_clef.py` | 3 | A percussion clef known by its shape, boxed as a barline. |
| `test_beside.py` | 9 | Each printed part's second readings kept bar for bar, and a second print of it used as one. |
| `test_begins_again.py` | 8 | Bar numbers beginning again at a headed movement as the page prints them, the doubts' words with them. |
| `test_numbers_again.py` | 5 | The same music numbered through and from 1 again at its second tune, put through the same presses: markings, answers, remarks, pages, playback, exports and a new reading differ in the numbers alone. |
| `test_many_bars.py` | 10 | One doubt about many bars: its bars and note places moved with the music, the printed notehead written in all of them at once, one answer for all, and no offer that would mend only one. |
| `test_line_numbers.py` | 13 | The numbers at the lines held against the finished reading: a stretch that agrees answers what was said of it, one that does not is one open doubt, a misread number is left out. The one unread count of a short line is offered what the numbers leave room for. |
| `test_empty_bars.py` | 6 | Bars the reading holds nothing in. |
| `test_end_lines.py` | 5 | A final barline inside a part held against its ink: double where its strokes are alike, said where they cannot be told apart. |
| `test_grouped.py` | 7 | One doubt for one cause, however many bars it is in. |
| `test_jumps.py` | 9 | Segno, coda and the words that send a player on: false signs out, missed ones found by shape and written with a second witness, an order that leads nowhere said. |
| `test_one_player.py` | 4 | Two staves under one instrument's name are one part on two staves; a choir and two players are not. |
| `test_other_staff.py` | 6 | Notes under beams between two staves at their own heads' height, and such a bar laid out from its columns of heads. |
| `test_ringing.py` | 5 | Let ring on a scan: a curve from a note to nothing over rests, not a tie or a slur. |
| `test_same_clef.py` | 5 | The second reading put under the file's clef where the staff has no pitch. |
| `test_labels.py`, `test_labels_verovio.py` | 12 | Training labels for the evidence model made from LilyPond's and Verovio's own output. |
| `test_tupletnum.py` | 4 | The number printed over a tuplet figure, read for a suggestion only. |
| `test_single_lines.py` | 18 | One-line staves found on a page (`detect.single`): staff-wide thin lines in no five-line staff, with heads on them, and no partner line; piano scans' thick lines not taken for one. |
| `test_one_line.py` | 8 | A staff read with four lines drawn round it written back as one line: unpitched on E4, a percussion clef, `<staff-lines>1</staff-lines>`, five lines back after it. |
| `test_vector.py` | 16 | A page's own drawing (`vector`): a drawn page told from a scan with OCR under it, characters and lines scaled to the picture, a beam's outline not taken for lines, and a character named by the detector's boxes where it stands. |
| `test_dynamics.py` | 25 | A dynamic at the note it is printed at: the page's own way of lining them up, only ever to an earlier note, back under the line above, letters learned from the detector's boxes on a drawn page, what is put in, renamed and taken out there, and the counter. |
| `test_drawn.py` | 60 | Where a bar is on the page (`places`) and what a drawn page prints (`drawn`): a rehearsal mark on the bar under it or refused, a hairpin joined over a line end, heads by their character, a fermata over a rest, a double barline, a repeat that is a clef; and on a scan a boxed letter moved to the bar under it, kept, refused or taken off, and a fermata that is only a doubt. |
| `test_drawn_rolls.py` | 15 | Rolls as a drawn page draws them: strokes told by their own ink, a whole note's strokes over or under it, a z, a mark no stroke is drawn for, and a tremolo between two notes written only where it makes the bar add up. |
| `test_drawn_heads.py` | 16 | A circle with a cross in it told from a plain hollow head, a stroke, a bare cross and a diamond, with a staff line through it or not, and written. |
| `test_drawn_lines.py` | 16 | Final, double and short double barlines, a false double made plain, a ring at a hairpin's tip, a hairpin starting with the dynamic before it, and a line's first bar with no barline. |
| `test_stretches.py` | 13 | A stretch of one-line staff among five-line staves: found by its percussion clef, a lone line without one left, staff lines cut up by stems not taken for one, four lines drawn round it, barlines drawn tall, the count over a rest not struck through. |
| `test_ruled.py` | 30 | The bars of a drawn page's lines: stretches between barlines, a thick line under a number as that many, believed only where the printed bar numbers add up; digits learned from the detector's boxes; a stem, a rest's end stroke and a repeat behind the clef not taken for barlines. |
| `test_drawn_bars.py` | 62 | The file held against those bars: a count set, a rest put in, two bars cut apart, metres and printed values written, a head nothing read said and never written, a sign over two or four bars marked, also where it opens its line, a bar of slashes put in; every doubt, text and movement following its bar; a scan untouched. The page is drawn by `drawn_page.py`. |
| `test_drawn_notes.py` | 28 | The notes of a drawn page at what its drawing says (`stems`, `drawn_notes`): a rest beside a rest, a fermata over it, five under a 5 and nothing where digit and heads disagree, two brackets, a head no reading holds written only where the bar is whole with it, a beam over a barline, none left open, a bar with an unnamed sign left alone, a clef in the middle of a line with the key and the accidentals. |
| `test_drawn_signs.py` | 37 | Small signs of a drawn page on the notes they are drawn at: accents, dots, ties (a half over a line end, none from a grace note), a grace note's slash and flag, a rolled chord's arrow, words at a barline, and the dashed line after "rit." to where it ends, with nothing done in a bar whose notes are not the heads drawn. |
| `test_confirm.py` | 46 | A bar held against its drawing: confirmed only when every sign is accounted for, each single error contradicted in words, a nameless sign or a headless stem not checked; which doubts that settles, over every staff and bar they mean, and the bars no longer counted as ones to check. |
| `test_drawn_whole.py` | 4 | A bar the page contradicts written as it is drawn, a file the page agrees with untouched, small notes over the player's own rest a cue, the notes kept where only the clef was wrong. |
| `test_desk.py` | 7 | The editor's desk, the same on the server and on the device: edits going on from what is kept, a copy made ahead used once, and nothing in it that needs more than Python. |
| `test_one_line_stretches.py` | 20 | The bars of a stretch written on one line and five lines back after; no key carried onto an unpitched percussion clef; a five-line bar of such a page taken from the page read plain, and each case where it is left. |
| `test_front_read.py` | 87 | Which line at the head of a page is which, from lines as tesseract and a PDF's own text returned them: title by size and place, names by the words that introduce them, a part by a known instrument, a tempo by a list, movements by numbered headings in order (rehearsal letters are not), and everything unsure offered. |
| `test_front_matter.py` | 36 | Front matter in the file: one credit and one element per field, movements marked in their first bar in every part, set, moved and removed without a note changing, and a reading applied (written where sure, a doubt where not). |
| `test_server_details.py` | 11 | A piece's details on the server: filled from the reading, a person's entry never overwritten by a later one, the read title offered and not applied, an edit made as a version. |
| `test_feedback.py` | 22 | What a person said held against the reading: the diff of two versions lined up bar by bar, which bars are truth (marked, changed, taken, answered) and which never are (untouched, called wrong, unclear), and a score that counts accuracy only over bars a person went through. |
| `test_server_feedback.py` | 29 | Feedback through the API and back to the repository: the two new answers on a doubt, remarks on a bar or a point on the scan, proofread marks that follow their bars into a corrected version, nothing sent until a piece is sent, a feedback token that reads nothing else, and `sheeets feedback pull` and `score`, including its refusal of a folder git would track. |
| `test_signs.py`, `test_passages.py`, `test_blank.py`, `test_streams.py` | 104 | The notation editor's operations: every sign put in and taken out again and the rest of the bar untouched, notes written over notes with the bar kept full, a range copied, emptied and pasted in another piece with other divisions, new pieces, instruments in and out. |
| `test_sounding.py`, `test_instruments.py`, `test_instrument_doubts.py` | 113 | What is played, when, how loud and with which recording; every name an instrument has and no name two have unsaid; which instrument a text means asked, chosen and played. |
| `test_server_viewer.py` | 64 | The viewer through the API: a version drawn per profile with every bar's box, markings kept as sent, sent twice kept once, removed as a tombstone, pulled from a cursor; a marking following its bar through an edit and a re-read, and kept with no place where its bar is gone; the history kept with the piece, undone and redone under the same ids, on two devices, a page at a time; set lists; the settings' three levels kept whole and held to the app's list; headings hidden and placed and movements on new pages with every bar still found and the stored file untouched; the new tables made beside a database that was there before. |

The interface's own logic is tested with vitest in `app/` (`npx vitest run`,
374 tests): for the viewer, `marks.test.ts` (anchors, placing, touching, the
cut of a part turn), `ink.test.ts`, `stamps.test.ts`, `markstore.test.ts`
(the queue, the history against a server that behaves like the real one),
`history.test.ts` (rows named, undo, redo, going to a row), `prefs.test.ts`
(the three levels, how a print is asked for, the head's layout),
`viewer.test.ts` (turns, keys, zones, who draws) and `setlists.test.ts`.

**Two conventions worth keeping.** A test name is a claim in English —
`test_a_trill_sign_is_not_a_triangle`,
`test_a_missed_box_does_not_overwrite_the_letter_beside_it`,
`test_a_slur_that_changes_voice_is_not_a_slur` — so a failure reads as a
sentence about what broke. And when a guess turns out wrong, the test that
pins the correction records **what was measured**, not just the expected value:
`test_a_naming_carried_by_one_reading_alone_is_dropped` says which of
thirty-three namings was wrong and why it was the only single-vote one. Those
notes are what stop the next session re-making the same mistake, and several
already have.

**What the suite cannot tell you.** It draws its own pages, so they are upright,
evenly printed and complete, which is exactly what real paper is not. It has no
OMR engine and no LilyPond in the loop, so nothing here proves the output is
*musically* right. Every fault in the "Look at the PDF" section above passed the
whole suite. Green tests mean nothing was broken; they never mean the part is
good.

## The fleet

`FLEET.md` describes a set of real scans the pipeline is run over — a bound
score, a clean part, a photocopy, a crooked scan, a photograph, a
born-digital part, stacked parts, manuscript, a book of parts. **The music is
copyright and is never committed**; the manifest and the PDFs are kept out of
the repository and `tools/fleet.py` is pointed at them. On this machine they
are in the gitignored `fleet/` folder, and `tests.md` says which file is which
case — see "How testing works here" above.

Run it before and after any change to `detect/`, `layout.py`, `crop.py` or
`reflow.py` — and, since the retype half started making claims about the music,
before and after anything in `reconcile.py`, `marks.py`, `words.py` or
`score_xml.py` too. A change that improves one case and quietly ruins another
is the normal failure mode here, and the fleet's change column is the only
thing that catches it.

It has earned that twice over recently. A vocabulary for the words beside the
staff was tuned on the percussion part, where it named four markings correctly
and invented none; run over the *timpani* part it put seven drums onto a part
that has none of them. And the voice-aware bar repair looked finished at 113
over-long voices fixed until the fleet showed that 34 of them were bars whose
*time signature* was the real fault. One case says ship it; two cases say what
the setting should be.

`--retype` over all ten is 25–40 minutes with Audiveris. `--only <name>` is the
loop to work in; the geometry-only run (no `--retype`) is about four minutes and
is enough for anything in `detect/`, `layout.py`, `crop.py` or `reflow.py`.

## Things that will look like shortcuts and are not

- Rendering below 300 dpi because it is faster. At 150 dpi this score loses a
  third of its staves and says nothing about it.
- Assuming the deskew direction instead of re-measuring it.
- Filtering staff-line candidates by bounding-box height. Use thickness
  (`area / width`); a tilted line has a tall box.
- Cutting a system anywhere but at a barline.
- Committing a score. They are copyrighted and they are megabytes; the tests
  draw their own pages with `tools/make_fixture.py` and the fleet keeps its
  music in the gitignored `fleet/` folder (`FLEET.md`). `.gitignore` covers
  `fleet/`, `*.pdf`, the manifests and `tests.md` — do not loosen it, never
  `git add -f` anything under `fleet/`, and do not put a score anywhere else
  in the tree.
- Judging a detector change on the synthetic fixtures alone. They are upright,
  evenly printed and complete, which is exactly what real paper is not.
- Stopping at the first binarisation that "looks reasonable". Eleven evenly
  spaced staves look perfectly healthy on a page that has thirteen.
- Taking the longest run of rehearsal letters as the right one. Loosening the
  box detector doubles what is found and the longest run gets *longer* — A to U
  on a piece with A to O. A run says what was read is real; it says nothing
  about what else was invented. A run that does not begin at A is not placed,
  and neither is one that is mostly *correction*: the chain reaches outwards
  and declares each unused candidate the next letter without looking at it,
  which is right for one misread box in a good run and catastrophic otherwise.
  Measured with a generous detector on a publisher's part: twenty-six
  candidates, four letters actually read, and a confident A to Z came back.
- Looking for a rehearsal box as **one connected component**. On a publisher's
  part the frames are printed grey — no pixel darker than 100, most of the
  frame lighter than 160 — so at a threshold tight enough to separate a box
  from the music the frame arrives in pieces, and at one generous enough to
  catch the whole frame the box joins the ties and the bar number beside it.
  Eight boxes of fifteen, three of them read. A rectangle is **two tall
  vertical strokes of the same height, closed top and bottom, with white
  between them**, and that description survives the generous threshold: the
  longest vertical run in each column picks the sides out exactly (seventeen
  columns of 2480 on one band, and they are the six box sides and nothing
  else). Fifteen of fifteen, nothing spurious.
- Dropping a box whose letter could not be read. That was right while the
  shape test was the generous half; it is the other way round now, and
  dropping the box throws away the *position*, which is what lets the run
  close over the hole. Keep the box with an empty reading and let the sequence
  supply the letter.
- Reading a word off the page by asking what it says. Ask which of a known
  list it is. Two- and three-letter abbreviations at this size are past
  tesseract on their own — the first attempt got three answers out of
  ninety-eight and two were rubbish — and the same crops read correctly once
  the question is "S. Dr., B. Dr., Tri., … or none of them?", because the
  closeness of the answer is then its own filter. Two things had to be right
  as well: `--psm 7` alone (the earlier version voted three page-segmentation
  modes against each other and the noisy one outvoted the right one), and one
  vocabulary entry per instrument. "S. Dr." and "Bass Dr." are four characters
  apart, and a misread `ff` in front of `S.Dr.` scores 0.91 against the wrong
  drum.
- Handing tesseract a tighter, cleaner, bigger crop. It does its own
  thresholding and layout work on what it is given. Isolating a rehearsal
  letter from its frame and enlarging it — both plausible, both measured, both
  broke a run that the plain crop reads correctly. The same enlargement is
  what *fixed* the rest counts. Measure per case; do not generalise.
- Believing a barline count, or checking the printed numbers against one. On a
  part there is no second staff to vote, so a stem crossing the staff counts as
  a barline: the estimate is within a fifth on five of the ten fleet cases and
  **518 against 68** on a tightly written drum-kit part. Two ways of filtering
  those stems out were measured and both are recorded as rejected in
  `reflow.system_barlines` — each fixes the dense cases and destroys the
  photocopies, where nothing has clear paper beside it. Where a page numbers
  its systems, those numbers win outright; the barline count is a fallback and
  is labelled an estimate when reported.

## Commands

```console
pip install -e .[dev]
python -m pytest -n 12                               # 2,122 tests in about a minute (pytest-xdist)

python tools/release.py --tag sheeets:fasttest       # image built and smoke-tested on pancake, nothing deployed
python tools/release.py --beta 0.6.3-beta.N          # web, image, smoke, deploy, live check, beta APK, upload
python tools/release.py --rollback                   # the images the last release replaced, back (database untouched)

sheeets engines                                      # what is installed here
sheeets inspect score.pdf --pages 3 --overlay out/   # which staff is which
sheeets extract score.pdf --part bottom -o part.pdf
sheeets retype  score.pdf --part bottom -o fresh.pdf --workdir work/ --reuse
sheeets parts   book.pdf -o parts/                   # split a book by part
```

`--part` takes `bottom`, `top`, an index (`-1`, `17`), a range (`17..18`),
`all`, or `name:Timpani`. The entry point is `sheeets` (`pyproject.toml`
`[project.scripts]`); `python -m sheeets.cli` is the same thing and is what to
use from a checkout that is not installed.

**What has to be on PATH.** `lilypond` and `musicxml2ly` for the engraving, and
an OMR engine found by environment variable — `SHEEETS_AUDIVERIS`,
`SHEEETS_OEMER`, or a template in `SHEEETS_OMR_COMMAND`. Audiveris is much the
better of the two and takes a build: it needs Java 21 where master needs Java
25, so build the 5.6.3 tag, and it wants `TESSDATA_PREFIX` pointing at a
tessdata directory with the **legacy** `eng.traineddata` (Ubuntu ships
LSTM-only). `tesseract` itself is called directly — not through `pytesseract` —
for the instrument labels, the rehearsal letters and the bar numbers, so
without it those three go quiet rather than failing.

Always pass `--workdir` and `--reuse` while working on the joining, checking or
engraving stages: recognition is the slow part (Audiveris is minutes a page)
and re-doing it wastes an hour. In score mode the cache is per *page*, so a
second part from the same score costs nothing.

For the fleet, `--only` is the fast loop:

```console
python tools/fleet.py --manifest fleet/fleet.json    # geometry, ~4 min
python tools/fleet.py --manifest fleet/fleet.json --only castell --retype
```
