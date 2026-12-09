# Notes

What was measured, and what it cost to find out. Everything here was run against
a real scan (Obrasso brass band score of Glinka's *Ruslan and Ludmila* overture,
29 pages, A4 landscape, 300 dpi, spiral bound) or against the synthetic pages in
`tools/make_fixture.py`. Keep it that way: if a number appears here it should be
one somebody printed, not one somebody expected.

## Resolution decides whether any of this works

The staves on a nineteen-stave score are tiny. Measured on this scan:

| render dpi | staff space | staves found on p3 (of 19) |
|---|---|---|
| 150 | 5.5 px | 11, and 0 on two pages |
| 300 | 10.9 px | 19 on all 27 music pages |

At 5 px a staff line, a beam and a slur are the same object to any threshold, so
detection does not fail loudly — it returns a plausible, wrong number of staves.
`PdfSource.native_dpi()` reads the resolution the scan actually holds (here the
embedded images are 2480×3508 on an A4 page, so exactly 300) and `--dpi auto`
never goes below 300.

## Skew is real, and its direction is not obvious

Every page of this scan is out of true, alternating in sign because the book was
turned over between pages: measured skews ran from -0.41 to +0.59 degrees. At
+0.59 degrees a staff line drifts 36 px across the page — three staff spaces,
enough that a full-width projection smears five lines into one grey band.

The first fix rotated the wrong way, which is easy to do: "slope in image
coordinates, y down" and "PIL's `rotate` is counter-clockwise" cancel out to a
sign that has to be tried rather than reasoned about. With the sign backwards
the skew *doubles*, and the page still half-works, which is worse than failing:

| page | measured slope | rotate −θ, residual | rotate +θ, residual |
|---|---|---|---|
| p3 | +0.00422 | +0.00829 | **−0.00016** |
| p16 | +0.00987 | +0.01715 | **+0.00009** |
| p21 | −0.00719 | −0.01383 | **−0.00026** |

So the detector rotates, re-measures, and keeps the direction that flattened the
page. It costs one extra detection on a tilted page and it cannot be got wrong.

## Thin means thin, not short

The first component filter kept "wide and less than 22 px tall" (bounding box).
On the two most tilted pages — p16 and p26, both at 0.57 degrees — that threw
away *every* staff line, because a 2 px line that drifts 36 px has a 38 px box.
Both pages came back with zero staves.

Thickness is `area / width`. A staff line is 2–3 px thick however tilted it is.
That one change took the two dead pages to 19 staves each.

## Five in a row is not how staves are found

Grouping "five consecutive detected lines that are evenly spaced" fails whenever
anything else long and thin lands between two staves — a hairpin, a long slur,
the trill line over the timpani. One intruder breaks the run and the whole staff
is lost, and on this score that cost 5 to 9 staves a page.

Searching for the *pattern* instead — for each unused line, look for four more
at multiples of the estimated spacing, within 35 % — is immune to intruders,
because an extra line simply never gets picked up. Same pages, 19 staves.

Staff spacing itself comes from the gaps between detected lines: inside a staff
there are four small gaps and between staves one big one, so the median of the
smaller 60 % is the spacing even when lines are missing.

## The binding shadow, and the barline it ate

A spiral-bound scan has a black band down one edge — holes and shadow — and it
swaps sides page to page (this scan: left on odd pages, right on even; measured
as 15–20 % ink in the outer 60 px). Cropping the label column pulls it in.

Finding it as "the last full-height dark column within the outer 12 %" was
wrong: the *opening double barline* of a staff is full-height ink about 180 px
in, so the trim jumped to it and swallowed the instrument label sitting between
the two. The shadow has to be **contiguous with the page edge**: walk in from
the edge and stop at the first clear run of 20 px. The label came back.

## Cut the systems evenly, not greedily

A system here is 3 300 px wide at 300 dpi (279 mm). Enlarged to a playable
1.75 mm staff it becomes 525 mm, so it has to be cut into pieces — and the cuts
must be barlines, or bars get sliced in half.

Filling each piece to the brim and letting the last take the remainder left a
two-bar stub at the end of all 27 systems. Deciding how many pieces are needed
first (`ceil(width / max)`), aiming for equal widths and snapping each aim to
the nearest barline within 35 % gives lines that look deliberate. Same score, 87
pieces greedy vs 81 even.

## Barlines: both ends, and don't be fussy about the middle

A barline is a column of ink spanning the staff. So is a note stem — measured on
this percussion part, stems reach about 85 % of the staff height, and at that
threshold a bar of quavers offered a "barline" every couple of centimetres. What
separates them is **ink at both ends**: a stem hangs off a notehead and reaches
one outer line, not both. On p4's percussion staff that took 23 candidates down
to 9.

Being strict about the ends was then wrong in the other direction. Measured on
p3, the real barlines cover 93–95 % of the staff and their top pixel lands one
or two rows *under* the fitted staff line — the fit is a least-squares line
through a scan, not a ruler. Testing the outermost row exactly, at 95 %,
rejected three consecutive barlines and left a 970 px stretch of music with no
legal cut point in it, so the layout put a cut through the middle of bar 4. The
fix: measure coverage over the staff inset by 8 %, and look for the ends within
a small zone rather than on one exact row. Same page, 6 barlines → 12.

Belt and braces on top of that: if the aimed-for cut has no barline within the
snap window, take the furthest barline that still fits rather than cutting where
the aim landed. A short line is a cosmetic problem; a sliced bar is a musical
one.

**And then: one staff is not enough to find a barline at all.** All of the above
reads a single staff, which is fine on a percussion part with a note every other
bar and wrong everywhere else. Counted staff by staff across one system of this
score — a system with 13 bars in it:

| staff | "barlines" found |
|---|---|
| Soprano Cornet | 25 |
| Solo Cornet | 34 |
| 1st Trombone | 16 |
| Timpani | 15 |
| Optional Percussion | 11 |
| Solo Horn (semiquavers throughout) | **43** |

A stem that runs from a ledger line above the staff to the bottom line passes
every test a barline passes, and dense music is full of them. So the cornet part
was being cut at stems.

What a barline has and a stem has not is that **it crosses the other staves at
the same place**. Summing the per-staff hits across the system and keeping the
columns with support from 30 % of the staves collapses the cornet's 43 to the
same 13 the percussion gives, and agrees with Audiveris exactly on three of the
first four pages (17 against 13 on the other, which is the page with the title
block on it). The layout cuts at those columns now, so any part of the score is
cut at the score's own bars.

## What belongs to a staff, and what belongs to the page

A part is unplayable without the words around the staff — "S.Dr.", "+ B.Dr.",
the dynamic under the bar. A fixed pad cannot capture them: 3.5 spaces clipped
"mf + B.Dr." in half, and 6 spaces pulled in the copyright line.

Measured below the percussion staff, distance in staff spaces:

| page | what is there | where |
|---|---|---|
| p4 | `mf + B.Dr.` | 3.1 – 4.9 |
| p3 | `ff`, `S.Dr.` | 0.1 – 2.9 |
| p3 | footnote and `© Copyright 2005 by OBRASSO-VERLAG AG…` | 4.0 – 7.2 |

There is **no clear row** between the last two on p3 — the ink is continuous
from the staff to the copyright — so "grow until a blank gap" cannot separate
them, and neither can distance. What does separate them is how the ink is *set*:
a line of text is one long unbroken stretch, 144–186 px per row for the
copyright, where `mf + B.Dr.` measures 105 px end to end. So the band grows to
the midpoint of the neighbouring staff (or 6 spaces at the edge of the page) and
then gives back any *block* of rows that reads as text.

Block, not row: the top rows of a text line, where only the tall letters reach,
are as sparse as any marking. Judged row by row they pass, and the part comes
out with the tops of "© Copyright 2005 b" sliced along its bottom edge — which
is exactly what the first version did.

## Sizes, for reference

| | staff space |
|---|---|
| this score | 0.90–0.93 mm |
| an engraved part (rastral 4) | ~1.75 mm |
| enlargement needed | 1.88× |

Which is the whole reason the reflow exists: the part is unreadable at score
size, and readable size does not fit the page.

## The cross-check that matters

The one end-to-end check available: the same publisher also sells the Timpani
part, and it was to hand. Extracting `--part -2` from the score and putting it
beside the publisher's own part gives the same clef, the same opening bars, the
same music. That is the strongest evidence so far that the selector picks the
staff a person means, and it is one piece of music — not a guarantee about any
other score.

## Retyping, and what an OMR engine actually does with this

Cropping a scan is geometry and can be checked by looking. Retyping means a
machine reads the music, and it gets things wrong in ways that look right, so
everything here is a measurement rather than an impression.

**The engine matters more than anything else in the chain.** Both were given
the same page — one page of the extracted percussion part, 400 dpi:

| | oemer 0.1.8 | Audiveris 5.6.3 |
|---|---|---|
| staff | a piano grand staff, invented | one staff, correct |
| clef | treble, invented | **percussion**, correct |
| multi-bar rests | lost | kept |
| measures found on the page | 27 | 36 |
| measures that add up | 1 of 27 | 16 of 36 |

oemer is an end-to-end neural model trained on piano scores and it returns a
piano score whatever it is shown. It is a pip install and it will run anywhere,
which is its whole appeal. For a part that is not a piano part it is not usable.

**What to feed it matters nearly as much.** Two ways of using the same engine on
the same music, over all 27 pages:

| | reading the extracted part | reading the score pages |
|---|---|---|
| what the engine sees | lines that are *pieces* of systems, most starting mid-phrase with no clef | complete systems, nineteen staves, every clef in place |
| measures found | 192 | **388** |
| per page | wildly uneven: 1, 7, 9, 30, 34, 42, 4, 5, 2 … | steady: 12-19, matching the scan |

Audiveris reported "19 parts along 1 system" on a raw score page — exactly the
19 staves the detector finds — and the wanted part is then chosen out of its
answer *by staff position*. Choosing by part index would be wrong the moment a
piano or a harp takes two staves, which is why `score_xml.staff_spans` counts
staves and not parts.

**Three ways machine-written MusicXML kills an engraver.** All three were hit on
the first real run, all three are repaired by `score_xml.sanitize`, and each one
is reported so nobody thinks the output is untouched:

1. `<divisions>0</divisions>`. Meaningless, and fatal twice: the validator
   divides by it, and so does musicxml2ly, which dies with a ZeroDivisionError
   inside LilyPond's own `musicxml.py`. Replaced with whatever the rest of the
   document uses.
2. A tuplet that stops without starting. musicxml2ly's `group_tuplets` compares
   an index against `None` and raises a TypeError. The unmatched notation is
   dropped.
3. A note with neither `<type>` nor a positive `<duration>`. LilyPond's error
   path for exactly this case references an undefined variable and raises a
   NameError, so the message it was trying to print never appears. The note is
   dropped, and which bar lost it is reported.

**Checking the result without a human.** Two arithmetic tests catch most of what
OMR gets wrong:

- **Every measure against its own time signature.** A measure whose notes do not
  add up is wrong whatever it looks like. A whole-bar or multi-bar rest
  (`<rest measure="yes"/>`) counts as exactly one bar however its duration is
  written, or every multi-rest reads as an error.
- **Bars in the scan against measures read.** The barline positions were already
  found in order to cut the systems, so the number of written bars in the source
  is known *before* recognition. Nothing inside the MusicXML can reveal a bar
  the engine never saw; this can, and did: 192 measures against 400 bars.

Both are reported per score page, so a suspect measure comes with the page it
came from. That is the difference between "measure 147 is wrong" and a fix that
takes ten seconds.

## What real paper does that drawn pages do not

Everything above was learned from one score. The test fleet (see `FLEET.md`)
added nine more sources — a clean published part, a photocopy with pencil on
it, a crooked scan, a photograph of an old part on a table, a born-digital
drum-kit part, three players stacked on a page, hand-copied manuscript, and a
32-page book holding every part in turn — and each one broke something.

**A staff line is often not found in one piece.** Where print has faded, one
line comes back as five or six fragments of a tenth of the page each. The
width test was applied to fragments, so the line vanished; it is now applied
to the line *after* its pieces are put back together. That recovered two
systems at the top of the crooked part and a whole page of the clean one.

**Staff spacing cannot be measured from the gaps between detected lines.** On
the photograph the print has spread and every line is found twice, four pixels
apart, so half the gaps are 4 px and the estimate halves — the comb then hunts
for five lines 8 px apart and finds *no staff at all on the page*. Measured
from the ink instead: the commonest vertical run of ink is the line thickness,
the commonest run of white is the gap between lines, and the distance from one
line to the next is the two added together. That page went from 0 to 7 systems.

| | thickness | white gap | space |
|---|---|---|---|
| bound score | 2 | 9 | 11 |
| clean part | 2 | 16 | 18 |
| photocopy | 4 | 10 | 14 |
| crooked scan | 3 | 14 | 17 |
| photograph | 6 | 15 | 21 |

**Lines wobble and go missing.** One staff of the clean part had its lines
detected 18, 15, 21, 17 apart where the spacing is 18. Four lines now claim a
staff and the fifth is computed from a least-squares fit, with the fit itself
as the check that the four belong together.

**Music is on a grid, so a hole in the grid is evidence.** A gap of exactly two
staves' spacing in an otherwise even column is a staff that was not found, and
knowing *where* to look makes it safe to look with weaker evidence — three
lines instead of four. That recovers the glockenspiel staff on the
three-player page, whose middle lines are buried under beamed semiquavers.

**One threshold does not fit one page, let alone all of them.** The crooked
part's first three systems are printed in lighter ink than the rest (ink
minimum 97 against 0 further down); a level that keeps them drowns the dense
systems below. Four ways of deciding what is ink are tried and the one finding
the most staves wins — but only after a fast path that asks whether the staves
already found *account for the ink on the page*, because eleven evenly spaced
staves look perfectly healthy on a page that has thirteen.

**What makes staves a system is a barline through them.** Four versions of this
test were wrong, each in a way only one case exposed:

| test | broken by |
|---|---|
| the gap between staves is much bigger than usual | a part, where every gap is the same size: eight systems read as one |
| ink joining them at the left edge | a staff line detected short: a 19-stave system split in two |
| ink joining them anywhere in the gap | manuscript, where a stray stroke joins two systems |
| ink running the full height through both staves | the scan's dark left border, 65 columns of it, running the height of the page and joining everything |

The last one plus "inside the music, not in the page's margin" is correct on
all ten cases.

**A part's first page carries the title.** That is how a book of twenty parts
is cut into twenty files. The page margin is no help — across the book the
first staff sits between 9 % and 26 % down the page whether or not the part
changes. The title is found as the longest run of letters recurring across the
headers, compared letters-only so that "RULE BRITANNIA." and "RULE B RITANNIA”"
are the same thirteen characters.

## What a part prints about itself

A score is a machine's problem; a *part* is easier, and the reason is that it
carries its own answer key. Two things are printed on it that say, exactly,
how many bars it has and where they are.

**The bar number over each system.** Every system after the first is numbered:
9, 27, 41, 51. The difference between two of them is precisely how many bars
lie between, so a part with twenty-two systems comes with twenty-one exact
statements about its own length. Nothing inside the MusicXML can be checked
against anything until this is read; afterwards, every system can be.

**The count over each multi-measure rest.** A rest of 34 bars is one bar of
paper, so the two numbers are needed together.

This mattered because of a failure nothing else could have caught. A
publisher's timpani part of *Ruslan and Ludmila* — 401 bars, printed plainly
above the last system as 398 with four bars after it — was recognised as
**255 measures**, and every measure Audiveris produced was well formed. It had
simply dropped the tens digit off every two-digit rest count:

| the page prints | Audiveris read |
|---|---|
| 16 | 6 |
| 24 | 4 (and once, not a rest at all) |
| 14 | 4 |
| 34 | 4 |
| 27 | 7 |

Reading the page's own numbers and making the recognition agree with them
brings that to **402 measures**, with the first page exact — and it is not a
guess anywhere: a multi-measure rest has no content beyond its length, so a
rest the engine missed can be *restored* rather than approximated.

### How each is found

Both follow the rule the rehearsal marks already follow: find the shape, then
read only the shape's label.

- **The rest** is a thick bar centred on the middle staff line, about seven
  tenths of a space deep, with clear white above and below it. The white has to
  be looked for *between* the staff lines — a window that reaches across a line
  finds ink every time and the test never fires. Measured on the timpani part
  that finds every rest and no barline, stem or beam.
- **The number** is a cluster of digit-sized ink above the staff. Digits of one
  number share a baseline, which is the condition that stops "323" swallowing
  the "(tr)" printed beside it and being thrown out as too tall.

### The sequence is the check, twice over

Neither number is trusted on its own reading.

The bar numbers are chosen *as a set*: each system offers several digit
clusters, and the one that is the bar number is the one that lets the whole
part ascend. That is the same longest-chain treatment the rehearsal letters
get, with two extra conditions that come free from what a system is — the
number cannot climb slower than one per system, and a jump of hundreds in one
system is a misread rather than a very long rest.

The rest counts are then checked by arithmetic, and this is the part that makes
the whole thing safe. Once the printed bars of a system are counted, the total
of its rests is *forced*:

    sum of rests = (bars the numbers demand) − (written bars) + (number of rests)

So one unreadable count is solved for, not guessed — the 24 that no OCR setting
would read came out of this. One *wrong* count can also be solved for, but only
when a single position can be changed to fix the sum **and** the new value looks
like a misreading of what was read there: 4 for 44, 27 for 2. Anything less
certain is refused and reported. A part with a rest of the wrong length is
worse than a part that says it does not know, because a player counting 16 bars
of rest cannot tell they were meant to count 24 until it is too late.

### When it still cannot be worked out

Then the missing bars go in as rests anyway, and are reported. This looks like
the app inventing music and is the opposite: bar numbers are what a part is
*for* at a rehearsal, and three bars missing from system one puts every later
number one system out of step with the conductor's score. Better to hand over
three bars marked "proofread these" than four hundred that cannot be counted
from.

### Two OCR settings, and why there are two

Measured against numbers read off by eye first, on the same page:

| | psm 7 | psm 8 / 13 |
|---|---|---|
| bar numbers (small light italic) | 14–17 of 19 | **18 of 19** |
| rest counts (large bold italic) | **16 of 16** | 11–14 of 16 |

And 8 and 13 agree with *each other* on the wrong answer for the rest counts,
so a majority vote across all three is worse than psm 7 alone. Scale matters as
much as the mode: at about 70 px tall the bold italic 7 of this engraving came
back as 4, 2 and 5 on different pages; at 150 px the same crops read 7 every
time.

## Rehearsal marks on a part, and three ideas that made them worse

Reading marks off a *part* is harder than off a score, and the difference is
not the letters — it is that a part has a dozen systems to a page. Two things
followed from that:

- Search **every** system, not the first. On a score there is one system to a
  page and it made no difference; on the timpani part, looking at the first
  alone found three letters of fifteen and put them in the wrong bars.
- Stop at the staff above. Twelve staff spaces of "empty margin" above a
  system on a part is the *previous system*, and its noteheads and rest counts
  became rehearsal boxes.

The marks are then kept as (system, bar in that system) rather than as a
measure number, because a multi-measure rest is one bar on the page and several
measures in the recognition; the two only line up once the recognised systems
are in hand.

Three further ideas were tried against the score's twenty-two boxes, where the
right answer — A to O — is known. All three are worth recording as **rejected**:

1. **Isolating the letter from its frame** by connected components before
   reading it. Plausible, and it broke the run: C read as K, D as G. Tesseract
   does its own thresholding and layout work on what it is handed, and a tight
   crop takes that away.
2. **Enlarging the letter** to about 150 px, which is exactly what fixed the
   rest counts. It broke the run here too.
3. **Searching over box thresholds** — try 0.30, 0.20, 0.12 and keep whichever
   yields the longest run of consecutive letters. This is the detector's own
   ink-strategy pattern and it looked like the right shape of answer. At 0.20
   the score's page yields fifty boxes and the longest run is **A to U**, on a
   piece that has A to O. A run is good evidence that what was read is real; it
   is not evidence that nothing else was invented.

What *did* help is a rule about the answer rather than about the reading: a run
of rehearsal letters begins at **A**. A run that starts anywhere else is a run
of misreadings that happens to ascend, and it is discarded rather than placed.
On the timpani part that means no marks at all, and that is the honest outcome
— the run in the best reading available there is F to P over marks that are in
fact A to O, and placing it would put the wrong letter over fifteen bars.

## The page the player actually reads

Everything above is about getting the notes right. The first time the retyped
timpani part was *looked at* rather than counted, it was correct and unusable,
and none of what was wrong with it appears in any number the run prints. This
is the argument for opening the PDF.

**A multi-measure rest printed as that many empty bars.** Twenty-four bar lines
with nothing between them, which is not something a player counts from. Two
causes stacked on each other:

1. Audiveris marks every measure of a multi-measure rest `print-object="no"` —
   on the page they are not drawn, the thick bar stands for all of them — and
   musicxml2ly takes that literally and writes a **spacer**. Nothing at all is
   drawn. Making whole-bar rests visible again gets `R1*16` out of
   musicxml2ly, which is a real multi-measure rest, drawn and numbered, and
   which is also what MuseScore and Sibelius expect to find.
2. The measures *this app adds* when it lengthens a rest were copied from one
   of the rest's own bars — and an empty `<measure-style/>` left behind in the
   copy is enough to end the rest as far as musicxml2ly is concerned. Nothing
   but the rest survives the copy now.

**Then LilyPond gave a sixteen-bar rest barely more width than a crotchet**,
with its number pressed onto the staff between two barlines a few millimetres
apart. `MultiMeasureRest.minimum-length`, `space-increment` and a little
padding under the number fix it, and they are injected into whatever `\Score`
context musicxml2ly wrote rather than into a second `\layout` block.

**And LilyPond will not break a line for you.** It fills one and then breaks
it, and a multi-measure rest costs it almost nothing, so the part came out with
nine lines of five to eight bars and then one of about thirty — rests squeezed
under their own minimum width, notes touching. There is no LilyPond setting
for "bars per line". There is one for how many systems the whole part gets, and
LilyPond distributes them, which is the same thing said from the other end.

How many bars a line should hold is not a constant, and the interesting part is
that it does not depend on the bars: it depends on **how much is in** one. So
the target is a number of written events to a line, twenty, and the bars follow
from it. The timpani part averages 2.25 events to a bar and lands on nine bars
a line, which is close to what its own publisher does; a part of running
semiquavers lands on four. Between four and twelve either way.

Two things were tried here and are worth not trying again:

- **`SpacingSpanner.base-shortest-duration` and `spacing-increment`.** Widening
  the spacing unit changes where the *early* lines break and leaves the
  over-full one exactly as it was. The line was not over-full because notes
  were too narrow.
- **Putting the breaks in explicitly** — `<print new-system="yes">` every N
  bars, which musicxml2ly turns into a `\break`. This is worse, and the reason
  is a detail of how musicxml2ly handles a second voice: it pads the silent
  voice with one long skip per run of empty bars, and those runs do not line up
  with the other voice's multi-measure rests. A break inside one leaves an
  empty staff line behind and prints the rest twice. LilyPond has to be allowed
  to choose *where*; all it needs is how many.

**Two crashes, both in musicxml2ly, both from OCR.** The fleet was run with
`--retype` for the first time over all ten cases and two produced no PDF at
all:

- A rest can arrive with a duration and no `<type>`: Audiveris knows how long
  the gap is without deciding what rest to draw in it. musicxml2ly dies with
  `'NoneType' object has no attribute 'print_ly'` — LilyPond's own error path,
  naming nothing — and the `.ly` it leaves behind stops in the middle of a bar,
  so the *next* error is a syntax error hundreds of lines later. Every note is
  given a value worked out from its length now. A few lengths no single note
  can be (20 against 12 divisions is five sixths of a bar) are cut to the
  longest that fits, reported, and then padded by the bar filler.
- A smudged tempo marking came back from OCR as `A"egro m0 to al ways`.
  musicxml2ly writes text straight into a LilyPond string, the stray quote
  closed it, and LilyPond died with "EOF found inside string" at the end of the
  file. Quotes and backslashes are taken out of every piece of text.

**And three things at the top of the page.** The instrument name is drawn to
the left of the first system and LilyPond does not grow the indent to fit it,
so "Optional Percussion" printed as "l Percussion" with the rest off the paper;
the indent is worked out from the name. The title printed twice, one line under
the other, because musicxml2ly prints the movement title as a subtitle and
Audiveris fills that in with whatever it read largest on the page — which on a
score page is the title. And the publisher's imprint along the bottom of the
page had been read as **lyrics**, so the part carried "VERLAG AG, 4537
Wicdlisbach," across bar 211 with a stanza mark "1." beside bar 1. What
separates that from a song is not what the words say but how many notes have
one: below one note in ten they are furniture.

## Still open

- ~~Multi-system pages~~ — **eight of the ten fleet cases are one.** A
  publisher's part is nine to thirteen systems to a page, the three-player
  page is four or five, the book of parts five to eleven. What the grouping
  needed in the end was not more unit tests but three signals instead of one:
  a barline joining two staves, equal group sizes, and the gap between them —
  each of which alone gets one of these cases wrong. See "What real paper does
  that drawn pages do not".
- Curled pages. Deskew is a single angle per page, and a scan with a curve near
  the binding will not straighten. The detector tolerates it (the line fits are
  per-component) but the crop band will be looser than it needs to be.
- ~~OCR labels~~ — **run, and it works.** `name:` no longer needs
  `pytesseract`: tesseract is called directly, as the rehearsal marks and the
  bar numbers already do, which is why the feature had never once been
  exercised on this machine. Two things had to change besides. The label
  window reached twelve staff spaces left of the staff where the column is
  twenty-odd, so every name arrived with its first letters missing —
  "impani", "lugel", "shonium". And the match has to be tolerant: read off
  this score all nineteen names come back right but carrying the staff's own
  bracket and a stray tick, `". Timpani ["`, `"_y Eb Bass -~"`, `"= Euphonium
  l"`. Compared on letters alone, with a close match accepted, `name:Timpani`,
  `name:Percussion` and `name:Euphonium` each pick the right staff.

  The staff is then remembered, which matters twice: many scores print the
  names on the first page only, and reading nineteen labels on each of 27
  pages is five hundred OCR calls where nineteen will do.

  Still a convenience, not the thing correctness rests on — `inspect --labels`
  writes the column out as an image and always works.
- **How good a retype can get — measured three ways on one piece.**

  | | Optional Percussion, from the score | Timpani, from the score | Timpani, the publisher's part |
  |---|---|---|---|
  | source | bottom staff of 27 bound pages | second from the bottom, same pages | 2 clean engraved pages |
  | bars the source says it has | **403**, from the printed bar numbers | 403, the same | **403**, from its own printed numbers |
  | measures read | 402 | 402 | 402 |
  | that do not add up | 41 (10 %) | 8 (2 %) | 6 (1.5 %) |
  | rehearsal marks recovered | A–O, all fifteen | A–O | none readable |

  The piece is **401 bars** — the publisher's part prints 398 above its last
  system and has four bars after it, and the retyped percussion ends on a
  fermata at bar 401.

  Two of those columns are the *same instrument* read two ways: the score's
  timpani staff, and the publisher's own printing of that part. They agree at
  402 measures, and both are one over the truth. That is a controlled
  comparison and it is the strongest evidence the retype has produced. The
  third column is the harder job on the same page — percussion is two voices
  of unpitched noteheads with nothing to check a pitch against — and it comes
  out at five times the error rate. Worth stating plainly rather than averaging
  the three into a claim about "OMR".

  Counting barlines made 414 of a 401-bar piece; the printed numbers made 403
  — and 403 from the score's own numbering and 403 from the publisher's part,
  two printings that share nothing but the music. Where a page carries bar
  numbers, they are the count to believe.

  An earlier version of this table had a Timpani column taken from a file
  produced from the *score* and renamed, and then a Percussion column that was
  in fact the score's timpani staff — `--part -2` on this score is Timpani and
  `bottom` is Optional Percussion. Both times the giveaway was two columns
  agreeing too well. If two readings of different music match to the measure,
  suspect the labels before believing the result.

- **Whether feeding the engine a bigger staff helps.** The draft is rendered at
  `--omr-staff-mm 2.2` and `--omr-dpi 400`; neither number has been varied.
- ~~Retyping anything but the two parts from the bound score~~ — **run over
  all ten.** What it found is in FLEET.md; the short version is that the two
  faults were both crashes in musicxml2ly rather than anything in the
  recognition, and that the spread between cases is much wider than any single
  figure suggests.
- **The last page of the book of parts.** Its header reads "cm RULE BRITANNIA”
  — nearmmans", with no legible player, so it is called "part 20". It may be a
  second percussion page rather than a part of its own.
- **Bars that line up in total but not in place.** System 6 of the timpani part
  holds 98 bars and the fresh part gives it 98, but not in the same places: the
  page prints rests of 4, 16, 24, 14, 34 and 3 separated by rehearsal letters,
  and the retype puts a single 73-bar rest at the end of the system. The total
  is forced by the bar numbers and is right; the *distribution* is refused,
  correctly, and `_pad` has nowhere better to put what it must invent.

  It is refused because the arithmetic is genuinely ambiguous. The counts read
  off the page are 44, 16, ?, 14, 34, 3 against a target of 95, so one of them
  is wrong as well as one unreadable — and there are **six** single
  corrections that make the sum work, of which "44 was really 4, so the
  unreadable one is 24" is only one. Audiveris's own reading of the same rests
  ([4, ·, ·, 6, ·, 4, 4, 3, ·]) looks like a tie-break and is not: it drops the
  tens digit off every two-digit count, so its "4" is equally consistent with
  the right answer and with the wrong one. Two witnesses that fail the same way
  are one witness. Something outside the arithmetic is needed — the rehearsal
  letters printed over those rests would do it, which is another reason to want
  them off a part.

  What this costs, and what it does not: the bar *numbering* stays right from
  the next system on, because the total is right; inside the system the numbers
  drift. A player told "from bar 100" is in the wrong place; a player told
  "from letter D" would not be. It is reported as "73 bar(s) the page has and
  the recognition does not — proofread them", and the 73-bar rest is at least
  conspicuous rather than plausible.
- **Trills.** Audiveris returns no `<trill-mark>` and no `<wavy-line>` at all
  from either Ruslan page, and the timpani part has dozens. Nothing downstream
  can put back what was never read, and `words.py` will not help: `tr` with a
  wavy line is not text. Finding them would be a shape hunt of the same kind as
  `marks.find_boxes` — a short horizontal squiggle above a note — and the
  measurement to make first is how often Audiveris misses one.

## Four faults that only the scan could show

The retype had reached the point where every number it printed was healthy:
402 measures against 403 bars on both Ruslan parts, LilyPond silent, the page
fitting the paper. Put page 2 of the fresh timpani part beside page 2 of its
scan and four things are wrong with it, none of which any figure could report.

### An over-long bar poisons every bar after it, and two voices hid most of them

The bar filler shortened a bar that ran past its barline, and refused to look
at any bar holding a `<backup>` — which is every bar with two voices in it, 61
of them on the percussion part. So on the part where it was needed most it
repaired nothing, and from bar 36 the barline grid was off to the end.

Working inside the voices found 113 over-long voices across the fleet where
the old test found a handful. The order things are given back in is the whole
design, least damaging first: the `<forward>` gaps written before a voice
comes in (whitespace — shortening one moves a note), then the voice's trailing
rests, then any other rest in it, and only then the notes at its end.

That last step is capped at half a bar, and the cap is not caution for its own
sake. Every voice in the fleet that overruns by more than half a bar is on a
page where Audiveris printed no `<time>` of its own and the previous page's
carried over; one of them is a bar of five quarters declared 3/8, another is
138 divisions in a bar of 48. Deleting most of a bar to fit a meter that is
itself misread is the worse of two bad answers. With the cap, 113 becomes 34,
and the 34 are all reported as "the time signature is the more likely fault".

Two smaller faults came out of the same measurement. A `<backup>` can step the
cursor back past the start of the bar — Audiveris sizes one for the longest
voice and writes it after every voice — which hides a shorter voice *behind*
the barline where nothing can see it; only an overshoot is corrected, because
a voice that genuinely comes in on beat three is written exactly that way. And
a `<backup>` can be missing altogether: bar 182 of one part is two whole-bar
rests, one per voice, written one after the other, so the second reads as
starting on beat five.

A thing not to repeat: a voice that is too **short** needs nothing done to it.
musicxml2ly pads one with a skip of its own accord — `e4 e4 e4` in a 4/4 bar
comes out `e4 e4 e4 s4` and the bar check passes. Nineteen bars of the
percussion part have a short second voice and every one of them is fine.

### The engraver knew, and nobody asked it

`barcheck failed at: 1/16` had been in LilyPond's log for as long as the fault
had existed. `Engraved.complaints()` reads the log now and the lines that mean
the *music* is wrong — failed bar checks, an unterminated spanner, a
programming error — go into the report's warnings. LilyPond is talkative about
typography; none of that belongs there.

### The barlines were vouching for the wrong witness

The reconciliation lost the timpani part seventy-three bars, and the bisect
put it on the commit that added the barline cross-check. `_page_agrees`
computed how many bars a system ought to hold by **adding up the
multi-measure rest counts read off it** and comparing that with the barlines.
Those counts are the unreliable half — Audiveris drops the tens digit off
them, which is the entire reason `reconcile.py` exists — so the check was
asking the suspect to vouch for the witness. System 6 of that part reads its
rests as 44, 16, ?, 14, 34 and 3, at least a hundred and eleven bars; the
printed numbers say ninety-eight; and the span was thrown out for disagreeing
with counts that were about to be corrected against it.

The barlines can only put a **floor** under a bar number, and the test has to
be one-sided: a system cannot hold fewer bars than it has printed barlines,
and it can only hold more if there is a multi-measure rest to hide them in.

### Words beside the staff: ask which, not what

A percussion part that says which rhythms to play and not which drum is half a
part, and `words.py` had measured that reading them was impossible: three
answers out of ninety-eight runs of text, two of them rubbish. Both halves of
that measurement were wrong in the same way — the question was open.

Two changes make the same crops readable. Only `--psm 7`, tesseract's
single-line mode, suits a two-word label; the earlier attempt voted three
page-segmentation modes against each other and `--psm 13`, which returns noise
at this size, outvoted the mode that was right. And the question becomes "is
this one of two dozen things a part can be told to play, and which?", where
the closeness of the answer is its own filter.

Three settings each cost a real mistake before they were right:

- **One entry per instrument.** "S. Dr." and "Bass Dr." are four characters
  apart. A misread `ff` in front of `S.Dr.` gave `as S.Dr.,`, which scores
  0.91 against *Bass Dr.* Matching word by word rather than whole-line fixes
  that one; folding the spellings of one instrument into a single entry stops
  the rest.
- **Three characters, not two.** Two was chosen to rescue a "Tri." that read
  as "Ti." — 0.80, and no junk in the sample reached it. The sample was one
  part. On the *timpani* part the same setting put "T. Dr.", "B. Dr.", "Cym.",
  "S. Dr.", "Tri.", "Vib." and "Xyl." onto a part that has none of them, every
  one at exactly 0.80 off a two-letter read of something that is not a word:
  `(tr)` — the trill sign — is four fifths of "Tri.". **A vocabulary tuned on
  one part is not tuned.**
- **A stop-list.** A closed vocabulary only works if it is closed on both
  sides, so the nearest neighbour to a reading is allowed to be *nothing*:
  `tr`, `cresc.`, `poco`, the tempo words.

After all three: every correct naming in the measurement comes in at 1.00 and
every wrong one at 0.80 or below, so the line sits above 0.80 rather than
between. What the vocabulary cannot vouch for keeps the honest answer it
always had — a position, mapped to a bar, in the list of markings the fresh
part could not carry.

Then every naming the fleet made was rendered as a contact sheet and looked
at, which is the only verification worth anything here. Thirty-three
markings, thirty-two right — "tamb. on h/h", "Sus.cym. (G#", "Xylophone",
"Tubular bells", "Bass drum", "Tutti, tempo di Marcia." all named correctly
across five parts and three hands — and one wrong: a notehead with a slur
after it, named **Gong**. It is the only one of the thirty-three that a
single enlargement carried on its own; tesseract read "Gon" once and nothing
the other two times. So a fourth rule, and the cheapest of the four: **two of
the three enlargements must point at the same word.** It costs nothing,
because the vocabulary pulls even a poor reading to the right entry — "Gyms.",
"Gyms." and "Cyms." score 0.57, 0.57 and 0.86 and all three name *Cym.*

### What is still missing from the fresh part

Measured against the timpani scan, and worth knowing before the next attempt:

- **Trills.** Audiveris returned zero `<trill-mark>` and zero `<wavy-line>`
  from either page; the part has dozens. Nothing downstream can put back what
  was never read.
- **Rehearsal letters, on a part.** ~~They work on the score and not on a
  part.~~ **Fixed — see "Finding a rehearsal box by its four strokes" below.**
  Both Ruslan parts and the crooked scan carry their letters now.


## Finding a rehearsal box by its four strokes

A band part without rehearsal letters is close to useless at a rehearsal, and
for a long time the app could only get them off a *score*. On a publisher's
part it found 8 of 15 boxes and read 3 of those; the letters were refused, so
the part carried none. Four things were wrong, and only the first is about
image processing.

**The frames are grey.** Measured on a timpani part: no pixel of a rehearsal
box is darker than 100, and most of the frame is lighter than 160. That single
fact defeats a connected-component finder from both sides. Threshold at 160
and the frame arrives in pieces — the "J" box comes out as a 25x40 fragment
scoring 0.13 where 0.30 is wanted. Threshold at 215 and the whole frame is
there, but so is everything else, and the box joins the ties and the bar
number beside it into one component the width of the system.

**So do not look for a blob.** A rectangle is *two tall vertical strokes of the
same height, closed top and bottom, with white between them*, and that
description survives the generous threshold intact. Take the longest vertical
run in each column of the band: on the band holding J, K and L, seventeen
columns of 2480 carry a run of three staff spaces, and they are the six box
sides and nothing else. Then test the **pair** — same height, a plausible gap,
ink along all four edges, not solid in the middle. Fifteen boxes of fifteen,
nothing spurious, and OCR then reads fourteen of them correctly.

Two numbers in that test were wrong first and are worth writing down. The
interior limit was 0.22 and had to be 0.55: a capital letter fills a third to a
half of the space inside its frame, and the four edges are what makes the test
specific — the middle only has to not be solid. And the edge test averaged over
`h/20` rows, which asks a 43-pixel box on a score page to have a frame twice as
thick as it has; it cost ten of the score's twenty-two boxes. Take the *best*
line near each edge instead, which is scale-free.

**Then three faults in what happens to the letters afterwards**, each of which
alone still produced nothing:

- **A box whose letter cannot be read must be kept.** It used to be dropped,
  which was right while the shape test was the generous half. Now the shape
  test is the reliable one, and dropping the box throws away the *position* —
  the one thing that lets a run close over a hole. Fourteen letters read of
  fifteen boxes; kept, the run closes and B goes in where the page has it.
- **The chain must not overwrite a good reading.** It reaches outwards from
  the letters it matched and declares each unused item the next letter without
  looking at it. On the part the chain ran C to O, the item before it read a
  clean "A", the sequence wanted "B" — so it corrected the A, the run then
  began at B, and all fifteen were refused. A clean letter *below* the
  expectation means a box was **missed**, not misread; one *above* it cannot
  belong further back and is a misreading.
- **"A run must begin at A" was too strong.** It was written against a pile of
  misreadings that happened to ascend, and that is worth keeping — but a run
  every letter of which was *read* cannot be shifted along the alphabet, so
  where it begins says only that the boxes before it were missed. One page
  reads a clean B to K, ten letters, nothing corrected, and refusing it placed
  nothing. The rule is now: not starting at A is allowed if the run is at
  least six long and needed no corrections.

## Where a letter may be put, and where it may not

A player trusts a letter, so a letter in the wrong bar is worse than no letter.
Two guards, both of which fired on real parts the first time they were run.

**Not in a system whose bars could not be lined up.** Its total is right and
its insides are not. System 6 of the timpani part holds 98 bars and gets 98,
but as one 73-bar rest at the end instead of the page's 4, 16, 24, 14, 34 and
3 — so C, D, E and F landed on bars 65, 71, 72 and 76 where the page has 81,
105, 119 and 153. `reconcile` now says which systems it could not line up and
those letters are withheld: the part carries A, G, H, I, J, K, L, M, N, O and
says why the other five are missing.

**Not two in one bar, and never out of order.** Rehearsal letters ascend
through a piece; that is checkable, and it catches a mapping that has failed
however plausible each letter looked on its own. On the worst photocopy in the
fleet, where the recognition is ten bars short of the page, G and H both
clamped to the last bar of their system and were engraved on top of each
other. The whole page's letters are refused when that happens.

## Lining up systems the two halves disagree about

"The scan shows 13 system(s) and the recognition 14; the printed bar numbers
were not used" threw away the only outside evidence a page offers, and on the
crooked scan it also threw away ten rehearsal letters that had been read
correctly. Audiveris splits a printed system in two, or the detector loses one
off a crooked page, and neither is rare.

The two sequences can be lined up by what they are made of: each system the
page shows holds a known number of printed bars, counted from its barlines, and
so does each recognised span. Both run in the same order, so this is an
alignment, not a matching — a page system may take up to three recognised spans
(the engine split it) and up to two recognised spans may be left out (the page's
own system was never detected). Measured on the crooked scan, whose thirteen
detected systems hold 10, 7, 6, 5, 5, 7, 7, 7, 9, 8, 7, 6 and 7 bars against
the recognition's fourteen at 9, 10, 7, 5, 5, 5, 6, 7, 7, 8, 8, 7, 6, 6:
leaving out the recognition's *first* span lines the rest up with a
disagreement of four bars in ninety, where pairing them off one for one
disagrees by thirteen. Nothing is accepted unless it is at least twice as good
as pairing off, and the page's letters then land within a bar of where the scan
prints them — checked against the scan for B, D and E, one out for C.

Which also says something about that page: the recognition was right and the
*detector* lost a system, the first one, which is where its ink is lightest.
That is the fault CLAUDE.md records for this case, seen from the other side.

## What Windows broke, and what it says about the seams

The app was written and measured on Linux.  Run unchanged on Windows it got
all the way through recognition and then died three separate times, and each
fault was in the *seam* rather than in any of the music code.  Worth writing
down because none of the three is a Windows quirk exactly: each is an
assumption that was invisible while there was only one machine.

- **Every captured subprocess decoded with the locale codec.**  Nine call
  sites shelled out with `text=True`, which decodes with whatever the platform
  says is local.  On this machine that is cp1252, and tesseract emits UTF-8:
  one byte `0x9d` in a marking crop ended the run with a `UnicodeDecodeError`
  three frames below `words.read`.  The expensive half had already succeeded
  when it happened.  All nine now pass `encoding="utf-8", errors="replace"` —
  tesseract, LilyPond, musicxml2ly and both OMR engines all speak UTF-8 on
  every platform, so the locale codec was never the right reader anywhere.

- **`musicxml2ly` is not an executable.**  LilyPond 2.24.4 for Windows ships
  its `bin/` with `musicxml2ly.py`, a bundled `python.exe`, and no launcher of
  any kind: the name the documentation uses cannot be spawned.  Putting a
  `.cmd` wrapper on PATH satisfies `shutil.which` — and then fails anyway,
  because `CreateProcess` cannot start a batch file.  The error is
  `FileNotFoundError: [WinError 2] The system cannot find the file specified`,
  naming a file that is plainly there, which is as misleading as it sounds.
  `engrave._spawn` resolves the name once and runs a `.py` under the
  interpreter *beside it* (LilyPond's own Python, which is what can read
  LilyPond's own modules) and a `.cmd` through `cmd /c`.

- **The legacy tesseract data, again, on a different OS.**  This file already
  records that Ubuntu ships LSTM-only `eng.traineddata` and that Audiveris
  needs the legacy engine.  The standard Windows build has the same gap:
  UB-Mannheim 5.4.0 installs a 3.9 MB `eng.traineddata` and `--oem 0` refuses
  it outright — *"Tesseract (legacy) engine requested, but components are not
  present"*.  The combined legacy+LSTM `eng` from the `tessdata` repository is
  22.4 MB, and `TESSDATA_PREFIX` has to name the directory holding it.  Two
  operating systems, the same fault: assume the legacy data is missing until
  `tesseract --oem 0` has been run and has printed a word.

**And one number that does not agree across machines — now explained.**  The
crooked scan retyped here read 116 measures where the archived run read 104,
and the bars counted in the scan came out at 105 where `fleet.results.json`
says 93.  Neither figure is a platform difference.  The bar count moves
because the survey that reads the page's printed numbers is violently
sensitive to render resolution: measured over dpi 200-600 on this one page it
returns anywhere from **8 to 14 systems and 53 to 105 "bars in scan"**.  And
the measure count is not the engine at all — Audiveris returned exactly the
104 measures the page prints, in 14 systems, every boundary on the right bar;
the extra twelve are two edits of our own to multi-measure rests.  See "What
a survey of one page can be made to say" below.

## A bar the page prints empty, and two ways the engine fills it

Bar 4 of the publisher's timpani part is empty: one whole-bar rest, nothing
else.  The fresh part plays a half note and a quarter there, and every number
the run printed was healthy — 402 measures, 403 bars, six to proofread, and
this was not one of the six.  It was found by a reader looking at the two
pages side by side, which is the third time that has been the only thing that
could have found a fault.

What the engine returned for that measure, before anything here touched it:

    measure 4   A3:half  A3:quarter  rest:quarter  REST[measure]

The page's system 1 holds 8 written bars and the recognition returned 5, and
that much *was* caught and reported — "3 bar(s) the page has and the
recognition does not; put in as rests" — but the report says nothing about the
bars it did return being wrong, because nothing checked them.

Two shapes come out of this, and only one is detectable by arithmetic.

- **A bar's rest and written notes in the same voice.**  Definitionally a
  contradiction: `measure="yes"` means the bar is empty.  It was passing
  because the check asked whether a bar's rest was present *anywhere* in the
  measure and, finding one, set the bar's length to exactly what the time
  signature wanted — eight beats in a 4/4 bar, called correct.  The test is
  now per voice, so the shortcut needs every voice to be a lone bar's rest.

- **The bar's rest in a second voice, the invented notes in the first.**  This
  is what bar 4 actually is, and it is well-formed MusicXML that adds up to
  exactly 4/4.  No arithmetic can refuse it.  What can be said about it is
  that the shape is *rare*: over the first six pages of the bound score —
  1,634 bars across all nineteen staves, 24 of them written in two voices or
  more — a voice resting a whole bar while another plays appears **once**;
  across the timpani, crooked-scan and photograph parts it appears once, and
  that once is this fault.  Real two-voice writing does not do it nearly as
  often as the engine does it by accident.  So the bar is *named* in the
  report and not refused: `4 bar(s) rest one voice right through while another
  plays — check the scan is not simply empty there`.

Neither is repaired.  Deleting the rest keeps notes the page does not have;
deleting the notes throws away music that might be real; and which is which is
not in the file.  What the file can carry is the doubt, which is the whole
posture of this half of the app.

The first attempt at this fixed only the same-voice case and was reported as
if it had fixed bar 4.  It had not: re-running the part produced the same
`0 do not add up`, because the rest was in voice 2 all along.  Check the bar
the reader complained about, not the class it looks like it belongs to.

## A page the engine cut into three, and the 28 bars that were not the ink

The photograph case (`score001` of castell-coch-percussion) stood at **28
measures of 104** for long enough that `FLEET.md` had drawn a conclusion from
it: that ink quality decides everything and nothing downstream can recover from
a bad enough photocopy. That conclusion was wrong, and the number never had
anything to do with the paper.

Audiveris calls a system it thinks is indented a new **movement**, and when it
finds one it exports one `.mxl` per movement and **no combined file at all**.
`_unpack` opened `packed[0]` and returned it. Measured on the three files it
wrote for that page:

| movement | measures | notes | `divisions` | `<time>` | `<clef>` | first measure |
|---|---|---|---|---|---|---|
| mvt1 | 28 | 37 | 6 | 2/4 | yes (two, G) | numbered 0 — a pickup |
| mvt2 | 38 | 135 | 12 | — | yes (G) | numbered 1 |
| mvt3 | 27 | 59 | 4 | — | — | numbered 1 |

28 of 93 measures and 37 of 231 notes were kept, silently. Joined, the page
reads **93 measures of 104** with 46 flagged, against 28 of 104 with 19 flagged.

**The split is deterministic, and it happens on an indented system.** All three
first measures already carry a `<print>` with a `<system-layout>` whose
`<left-margin>` is 159, 125 and 143 against the page's normal margin — the
indentation Audiveris fired on. That is why the join may mark each appended
movement's first measure `new-system="yes"` without inferring anything: a
movement boundary *is* a system start. The arithmetic agrees. The joined page
offers `systems_of` seven spans — new systems at 13, 28, 43, 56, 66 and 79 —
and the scan has exactly seven systems. Before the fix it offered two.

**Joining is not concatenation.** The three declare `divisions` 6, 12 and 4,
and a `<duration>` means nothing without the value in force: appended under
movement 1's declaration every quarter note of movement 2 becomes a half.
Everything is restated at the lowest common multiple, **12**, so the
multipliers are 2, 1 and 3 — whole numbers, so nothing is ever rounded. The
check that this is exact is not a set of duration strings but the played length
of every bar: all 93 measure the same joined as they do apart (317/2 quarters
over the page, unchanged).

`<backup>`, `<forward>` and `<offset>` are counted in divisions exactly as
`<duration>` is, and they are the half of this most likely to be got wrong,
because getting it wrong is invisible: every note keeps its written length and
the second voice moves off the beat. The real page has **11 backups and 3
forwards** — 3 backups in mvt1 at factor 2, 5 backups and 2 forwards in mvt2 at
factor 1, 3 backups and 1 forward in mvt3 at factor 3 — so 7 of the 14 sit at a
factor other than 1. A fixture of one voice of quarter notes cannot see any of
it: mutated to rescale `note/duration` alone, ten tests written for this change
all passed. The fixture now writes two voices and the test measures the bar.

**What movements 2 and 3 inherit, and why that is right but must be said.**
Only mvt1 prints a `<time>`; mvt3 prints no `<clef>` either. That is correct
MusicXML for the page — the metre and the clef are printed once and stay in
force — and each movement being its own document is what hid it. The inherited
2/4 is corroborated by arithmetic and not only by the eye: 24 of movement 2's
38 bars measure exactly two quarters, and the modal bar over the joined page is
two quarters (42 of 93). The numerals on the scan at 500 dpi are smudged and
are not worth certifying by eye.

But two thirds of this part is now measured against a `<time>` printed in a
document those bars were never in, and the over-long-bar repair deletes notes on
the strength of it — the recognition holds 190 sounding notes and the engraved
part holds 187. So the join is **reported**: `movements.describe` gives the run
one line naming how many movements the page was, the divisions restated and as
what, which bars came from movements after the first, and which of them inherit
the metre and the clef. It lands in the progress output and in the report's
warnings, because no figure the run prints can otherwise tell a reassembled
page from a page the engine wrote whole.

**Two ways a movement is refused rather than joined**, both measured, both
silent before:

- **No usable `<divisions>`.** `_rescale` can only restate durations whose
  scale it knows. A movement declaring none was appended unrescaled and then
  read at the joined scale — its quarter note came out an eighth. A movement
  declaring `<divisions>0</divisions>` (which Audiveris does emit, see
  `score_xml.sanitize`) was worse: the zero reached `sanitize`, which
  back-filled it from a **different movement's** value and halved that
  movement's notes, reporting only that a divisions had been fixed. Either
  way the movement is left out now and the loss is stated in measures and
  notes.
- **A movement holding a different number of parts.** There is no honest join
  across that seam. The first version raised, which reads as strict and is not:
  `retype` catches per page, warns and carries on, so a page that raises is a
  page *dropped* — zero measures on a one-page part where the old truncation at
  least gave a partial one, and permanent across `--reuse` because
  `cached_page` routes through `_unpack` too. The agreeing prefix is joined and
  the shortfall reported instead.

The general lesson is the one `FLEET.md`'s conclusion got wrong: **a fleet
figure is about the whole pipeline, never about the paper alone.** Nine of the
ten cases never split, so nine of them looked fine while one line of unpacking
was throwing two thirds of the tenth away.

## Scoring notes, not bars

Written 2026-11-10, when the goal changed from "one part out of a score" to
"the whole page, as accurately as possible, as MusicXML" (CLAUDE.md, "Where
this is going").  Everything above this line measures a reading by its *bars*:
how many there are, whether each adds up.  None of it can see a wrong pitch,
and a claim about accuracy that cannot see a wrong pitch is not one.

`notes.py` turns a MusicXML tree into notes — per staff, per bar, an onset, a
length and a spelled pitch, with everything that is encoding rather than music
(voice numbers, `<backup>`, `divisions`) thrown away — and `compare` lines two
such scores up bar by bar and counts.  A note is right when its onset, pitch
and length are all right.

`tools/roundtrip.py` supplies the thing to compare against.  It generates
music from a seed, engraves it with LilyPond, optionally degrades the page,
runs `transcribe`, and scores the result.  Eight cases, 1,998 notes, 456 bars:
five single staves (treble and bass, 4/4, 3/4, 6/8, up to three flats or two
sharps, one of them ninety-six bars over two pages), a piano grand staff with
chords in both hands, a four-part score in three clefs, and a duet.

**What it is not.**  It is clean computer engraving of simple generated
music: no slurs, no dynamics, no tuplets, no grace notes, no second voice on a
staff, no lyrics, one engraver's fonts.  The "degraded" inputs are rotation,
blur, grain and a squeezed grey range applied to a perfect page — no
show-through, no binding shadow, no curl, no pencil.  **A figure from this
tool is an upper bound on what real paper gives, never an estimate of it.**
What it is good for is comparing two versions of the pipeline on identical
input, and finding the classes of error a bar count cannot see.

### The first numbers, one reading of each page, nothing done to it

| input | notes exact | F1 | bars exact | wrong bars | flagged | of which wrong |
|---|---|---|---|---|---|---|
| clean PDF, 300 dpi | 1967 / 1998 | 0.985 | 447 / 456 | 9 | 9 | 9 |
| "scan" (0.6 deg, blur 0.6, grain 6) | 1949 / 1998 | 0.976 | 437 / 456 | 19 | 15 | 15 |
| "photocopy" (-1.1 deg, blur 1.0, grain 14, grey 55-215) | 1671 / 1998 | 0.866 | 361 / 456 | 98 | 89 | 88 |

Three things in that table were not known before it existed.

- **On clean engraving every error is a rhythm error, and arithmetic catches
  all of them.**  Nine wrong bars, nine flagged, the same nine.  Not one wrong
  pitch in 1,998 notes.  The typical fault is a lone sixteenth note read as a
  quarter — its two flags missed — which makes the bar three sixteenths too
  long and moves every later note in it.
- **As the page gets worse, errors appear that add up.**  On the "scan" four
  of nineteen wrong bars were not flagged by anything: a note missing from a
  chord, a length wrong in a way another wrong length cancelled.  This is the
  class the old half of the project was structurally blind to.
- **One case fell off a cliff rather than degrading.**  The bass-clef study
  read 157 of 157 notes from the clean page and **26 of 157** from the
  "photocopy" — while the treble studies beside it, same degradation, lost a
  few percent.  A fleet figure is about the whole pipeline (see the section
  above); so is this one, and the average of 0.866 is mostly that one case.
## Cleaning the page before it is read, and the version of it that made things worse

The engine binarises the page itself, and how well depends on the page's
greys.  The bass-clef case above is what it looks like when that fails:
Audiveris's log for the page reads `stem(1 max:1)` and `HeadSeeds{}` — it
measured stems one pixel thick and found no note heads to seed from, because
soft ink on grey paper thresholds *thin*, and a stem is the thinnest thing on
the page.  Everything after that step was built on nothing.

`render.py` prepares the page first.  The first version (`clean`) did three
things: divided out uneven lighting, **blurred by 0.7 px to take the grain
off**, and stretched the greys so paper is white and ink is black.  Measured
alone, one reading per page, F1 over the 1,998 notes:

| preparation | clean PDF | "scan" | "photocopy" |
|---|---|---|---|
| none (`plain`) | 0.985 | 0.976 | 0.866 |
| lighting + blur + stretch (`clean`) | **0.963** | **0.960** | 0.964 |
| lighting + stretch, no blur (`levels`) | 0.985 | 0.986 | **0.982** |
| the same with a 1.2 px blur (`soft`) | — | — | 0.856 |

The blur was the obviously sensible part and it is the part that does harm:
on a perfect page it costs two points and on a noisy one more blur is worse
than no preparation at all.  The engine wants edges.  The stretch alone does
all the good — the "photocopy" goes from 0.866 to 0.982, and the bass-clef
case from 26 notes of 157 back to nearly all of them — and costs nothing on a
page that did not need it.  `clean` and `soft` are still registered, as the
record of what was tried; nothing uses them.

## How big the page is when the engine reads it

Never varied before this (see "Still open": "neither number has been
varied").  Same measurement, by size, with the staff lines 20 px apart at
x1.0:

| size (px between staff lines) | clean PDF | "scan" | "photocopy" |
|---|---|---|---|
| x0.8 (16) | 0.985 | 0.979 | 0.966 |
| x1.0 (20) | 0.985 | 0.976 | 0.866 |
| x1.25 (25) | 0.994 | 0.988 | 0.931 |
| x1.5 (30) | 0.995 | 0.997 | — |
| x1.75, x2 | **nothing** | **nothing** | **nothing** |
| `levels` then x0.8 | 0.985 | 0.975 | 0.977 |
| `levels` then x1.0 | 0.985 | 0.986 | 0.982 |
| `levels` then x1.25 | 0.994 | 0.994 | 0.980 |
| `levels` then x1.5 | 0.995 | 0.989 | 0.982 |

- **Bigger reads better, up to a wall.**  25-30 px between staff lines is
  worth about a point over 20, on every input.  Differences of 0.005 in this
  table are ten notes, two or three bars, and are noise; the step from x1.0 to
  x1.25 is not.
- **The wall is twenty million pixels.**  Audiveris refuses a larger image —
  `Too large image: 34,813,392 pixels (vs 20,000,000 max)` in a log, a clean
  exit, no output.  An A4 page at 300 dpi is 8.7 million; x1.5 is 19.6, just
  under; x1.75 is 26.6.  So the enlargement that reads best on a small page
  reads nothing at all on a slightly larger one, and nothing in the engine's
  exit status says so.  `AudiverisRecognizer.max_pixels` records the limit and
  `transcribe._rendered` brings any page back under it.
- **A multiplier is the wrong unit.**  The real nineteen-stave score has its
  staff lines 11 px apart at 300 dpi and the publisher's part 17; "x1.25"
  means a different reading of each.  The renderings are therefore asked for
  as a staff size — `fit25` resizes the page until the lines are 25 px apart —
  and the cap above then decides how much of that a big page can have.  On the
  dense score it is not much: the cap stops it at about 17 px.

## Reading a page more than once

The readings above are different programs' worth of opinion from one engine:
the same page at another size goes down different branches of every threshold
it has.  The question that decides whether that is useful is whether the
readings make the *same* mistakes.  Measured per bar, on the cached readings,
no new recognition:

| input | readings | best one alone | all right | **at least one right** |
|---|---|---|---|---|
| "scan" | x1.25, x1.0, x0.8 | 448 / 456 | 422 | **454** |
| "photocopy" | x0.8, clean, x1.25, plain, clean x1.25 | 425 / 456 | 325 | **442** |

They do not.  On the "scan" the best single reading has eight bars wrong and
only **two** bars are wrong in all three.  That gap is the whole opportunity,
and a plain majority vote wastes it: two-of-three is right on 444 bars, fewer
than the best reading alone, because the two weaker readings outvote the
strong one.

What works is to let arithmetic choose who may vote (`transcribe.combine`):
a reading of a bar that does not add up is certainly wrong and gets no vote;
among those that do add up the most common version wins, and the main reading
wins a tie.  With `levels` x1.25 as the main reading:

| readings | clean PDF | "scan" | "photocopy" | bars flagged (of 456) | wrong bars not flagged |
|---|---|---|---|---|---|
| 1: `levels` x1.25 | 0.994 | 0.994 | 0.980 | 4 / 5 / 17 | 0 / 1 / 2 |
| 2: + `levels` x1.5 | 0.994 | 0.996 | 0.991 | 4 / 10 / 24 | 0 / 0 / 1 |
| 3: + `levels` x1.0 | 0.994 | 0.998 | 0.995 | 9 / 21 / 33 | 0 / 0 / 1 |
| 5: + x1.5, `levels` x0.8 | 0.995 | 0.998 | 0.999 | 18 / 32 / 67 | 0 / 0 / 0 |

From the first table in this section to this one, on the "photocopy":
**1,671 notes right of 1,998, to 1,987** with three readings.  The cost is
time, linearly, and a longer list of bars to check — every bar two readings
disagree about is listed whether or not the vote settled it, because a settled
bar is still a bar somebody got wrong.

Two things this does not do.  It does not help where every reading makes the
same mistake: the clean PDF keeps the same four wrong bars at every setting
(a lone sixteenth read as a quarter — the engine misses the flags at any
size).  All four are flagged by arithmetic.  And **a bar every reading agrees
on and gets wrong, that also adds up, is invisible** — nothing here can see
it, and the benchmark shows it exists: one bar on the "photocopy" at three
readings.
## What the first real pages did to `transcribe`

Everything in the three sections above was measured on generated pages.  The
first real scans through `transcribe` found five things the benchmark could
not have, and none of them is about recognition quality.

- **A reading can simply crash, and a run with two other readings in hand
  reported the page unreadable.**  On the photograph in the fleet Audiveris
  dies at 25 px a staff space — `NullPointerException: Cannot invoke
  "java.util.Set.size()" because "stems" is null`, in its own stem step — and
  reads the same page at 20 px and at 30.  The main reading was a fixed choice,
  so the page was lost.  Which reading is the main one is now decided **per
  page**: the first of the wanted renderings the engine returned anything for,
  and the substitution is a warning.
- **A multi-measure rest is already written out.**  MusicXML writes a rest of
  N bars as N measures, the first marked `<multiple-rest>N</multiple-rest>`,
  and Audiveris follows that.  `notes.staves` added N-1 bars for the mark and
  so counted every rest twice: the timpani part, 257 measures in the file, was
  reported as 346 bars, and the repeated run of rest lengths (7, 5, 7, 2, 4,
  6 …, which is the recapitulation) looked exactly like a page joined twice.
  It was not.  The generated cases have no multi-measure rests, so no figure
  above was affected.
- **One misread time signature makes every bar "not add up".**  The
  photograph came back as 92 bars measured against 4/4 with 83 of them
  flagged.  The engine had read *no* time signature — 4/4 is only
  `score_xml.check`'s default — and 38 of the bars last exactly two quarters
  against 8 that last four.  `metre_doubts` asks the bars: where under 30 % of
  the bars with notes in them agree with the signature and over half agree on
  one other length **that is a metre**, the signature is corrected and
  reported, and 83 flags became 49.  The "that is a metre" clause was earned
  by the drum-kit part in the same run: 53 of its 68 bars last five
  sixteenths, which is not a time signature to correct to but a reading that
  has failed throughout, and it is reported as that and left alone.
- **A bigger page is how the rest counts get read.**  At 300 dpi with nothing
  done to it the timpani part's second page came back as 99 measures; at 25 px
  a staff space the same page is 145, because the digits over the multi-bar
  rests became legible to the engine.  Not all of them: 16, 24, 14 and 34
  still lose their tens digit, exactly as recorded in "What a part prints
  about itself".
- **So the printed bar numbers are wired into `transcribe` too** —
  `barnum.survey` and `reconcile.reconcile`, unchanged, applied to every
  reading of a page before the readings are compared.  Only where every page
  is a single one-staff part; a score's nineteen parts must stay lined up bar
  for bar and applying the numbers to all of them at once is not written.
  On the timpani part: **402 measures, one bar that does not add up, 25 of 402
  to check**, against 211 measures and 16 that do not add up from one plain
  reading.

  And the open fault at the top of "Still open" — system 6, rests of 4, 16, 24,
  14, 34 and 3 coming out as one 73-bar lump — **did not occur in this run**:
  the counts were read as 4, 16, ?, 14, 34, 3 and the one unreadable count was
  solved for.  That is not a fix and must not be recorded as one.  The survey
  here renders at 300 dpi where `retype` uses the scan's native resolution,
  and "What a survey of one page can be made to say" already measured that
  reading as swinging between 8 and 14 systems across resolutions.  It came
  out right at this one.  The ambiguity it had at the other is still there.

## Three things about the engine's limits

- **The twenty-million-pixel limit is a constant, and it can be raised.**
  `org.audiveris.omr.step.LoadStep.maxPixelCount`, found by searching the jar
  for the log message; it is not in the documentation and the name that looks
  right (`SheetStub`, where the message is logged) is silently ignored.
  `AudiverisRecognizer` passes it on every run, at forty million.  The price
  is time: a 35-million-pixel page took 167 s against about 15 s at 9 million
  (with other work running; the ratio is the point).
- **Enlarging a raster is not the same as rendering larger.**  Four parts on
  13 px staves, clean PDF: 0.894 of notes right as rendered at 300 dpi, and
  **0.819** after "enlarging" that raster towards 25 px — worse than leaving
  it alone, because interpolation gives soft edges and the engine wants hard
  ones (the same lesson as the blur).  A PDF is therefore rendered again at
  the resolution that gives the wanted staff size, and only an image, which
  has no other resolution to offer, is resized.  See `transcribe._rasterise`.
- **Sharpening does nothing.**  An unsharp mask on the "phone" input (200 dpi,
  1.7 degrees, blur 1.2): 0.900 without, 0.904 with it before resizing, 0.850
  with it after, 0.804 with it before the level stretch.  Registered as
  `sharp` for the record; nothing uses it.  The "phone" input stays the weak
  one, at 0.94 with three readings: there are 13 px between its staff lines
  and they are soft, and no arithmetic on the pixels puts back what the lens
  did not resolve.
## Sixteen cases, and what rendering the PDF again was worth

The tables above are from the first eight generated cases (1,998 notes).  The
benchmark was then doubled to sixteen (4,831 notes, 1,136 bars) with the
things the first eight did not have: slurs, staccato and dynamics, triplets, a
change of key and metre mid-piece, five flats, an alto clef, a piano with
markings, four parts printed small and a nine-part band score.  Clean PDF,
notes exactly right (F1):

| | all sixteen | four parts, small print | nine-part score | key and metre change |
|---|---|---|---|---|
| as rendered at 300 dpi, nothing done | 0.964 | 0.894 | 0.946 | 0.956 |
| one reading, raster enlarged to 25 px | 0.963 | 0.819 | 0.985 | 0.921 |
| one reading, **PDF rendered again** at the size wanted | 0.979 | 0.928 | 0.981 | 0.951 |
| three readings, raster enlarged | 0.969 | 0.834 | 0.985 | 0.956 |
| three readings, PDF rendered again | **0.992** | **0.975** | 0.991 | 0.956 |

- Rendering again instead of enlarging is worth a point and a half over the
  set and **eleven to fourteen points on the small print**, which is where
  the raster had least to give.  With three readings, 4,792 notes right of
  4,831; twelve bars wrong of 1,136 and **all twelve are in the list of bars
  to check** (70 bars listed).
- One reading is not uniformly better for it: single cases move by a bar
  either way between any two renderings (`bass-f` and `triplets-c` each lost a
  bar here that the enlarged raster read).  That is the independence the vote
  lives on, not a regression, and the three-reading row takes it back.
- What is left on the small print is the engine's own: a lone sixteenth read
  as a quarter, and a rest dropped so that the bar's later notes arrive early.
  Both leave a bar that does not add up, which is why they are caught.

### The key that arrives a line late

The `changes` case does not move from 0.956 at any setting, and it is one
fault.  The page changes from two sharps to two flats at bar 17, in the middle
of a line, beside a change of metre.  Every reading has the metre at bar 17
and the key at bar **19** — the head of the next system, where it is printed
again.  Bars 17 and 18 are read in the old key: nine notes a semitone out,
both bars adding up, all three readings agreeing.  It is exactly the bar the
last paragraph of "Reading a page more than once" calls invisible.

It is visible from the outside, though: a key that changes at a system's
first bar with no change read on the line before.  `late_key_doubts` lists
the bars from the last change of metre or double bar on that line (a key
seldom changes anywhere else), or the whole line where there is neither, with
the new key as the suggestion.  Nothing is altered — a piece can change key at
a line break, and then the doubt costs one look.  On `changes` it lists
exactly bars 17 and 18.  Not yet seen on real paper.

## The fleet through `transcribe`, three readings, and what "as is" cost

Eight of the fleet's cases, default settings, the code as it stands at the end
of 2026-11-10.  **None of these is an accuracy**: there is no answer key for
any of these pages.  What is counted is how much of its own output the run
doubts.

| case | measures | bars listed to check | two readings agree on |
|---|---|---|---|
| publisher's timpani part, 2 pages | 393 (the page numbers 402) | 9, and 9 bars it says are missing | 783 of 786 |
| crooked scan, 1 page | 104 (the page numbers 117) | 4, and 13 bars missing | 207 of 208 |
| bound score, 4 pages of 19 parts | 54 x 19 | 75 of 1,026 | 1,711 of 1,805 |
| born-digital drum-kit part | 68 | 59 | 88 of 136 |
| photograph | 88 | 75 | 82 of 176 |
| photocopy of a photocopy | 84 | 79 | 20 of 168 |
| hand-copied manuscript, 4 pages | 103 | 92 | 69 of 195 |
| three parts stacked, 7 pages | 322 x 3 | 657 of 966 | 1,258 of 1,981 |

- **The spread is the same spread as `retype`'s.**  Three cases come back as
  something a person could correct from the list; five come back as a list
  that is most of the piece.  Where two readings of a page agree on a fifth
  of its bars the page has not been read, and the run says so in that figure
  before anybody opens the file.
- **The bound score is the surprise**: 75 bars of 1,026 in doubt on four
  pages of nineteen staves 11 px apart, against 168 from one plain reading at
  300 dpi.  That is the rendering size (633 dpi on those pages, held under the
  pixel cap) and the vote.  It is still a count of doubts.  Pitched brass
  parts, transposed, on real paper — exactly the music the fleet's ten cases
  otherwise say nothing about — and the first candidate for a hand-made
  answer key.
- **An engine failure is ordinary.**  Two of the 21 + 12 readings in the last
  two rows of the run wrote nothing (one page of the manuscript and one of
  the score, both at 30 px).  The other readings of those pages carried on.

### Bars nobody read are no longer put in

The first version of this wiring called `reconcile` exactly as `retype` does,
and so the timpani part came back as **402 measures** — nine of them rests
that `_pad` had invented to keep the numbering right.  For a player's part
that is the right trade ("Padding is for the numbering, not for the music").
For a transcription it is the edit the owner ruled out: the file is the
reading, and a repair is a suggestion.  `reconcile(..., pad=False)` now
reports the shortfall and leaves it: 393 measures, and three doubts that say
which systems are 3, 5 and 1 bars short and that every later bar is numbered
that much too low.

What is still applied is a multi-bar rest's **count**: 6 to 16, 4 to 14, an
unreadable one solved to 24.  That is not an invention — the number is
printed on the page, it was read a second time by another reader, and the bar
numbers either side force the sum.  It is listed in the sidecar every time.
The line between the two is: *set a thing to what the page prints* is a
reading; *put in a thing because the count wants it* is an edit.

Set beside the scan, the timpani part's first system shows why the count
alone would mislead: eight bars on the page, five read, and the summary line
would have said "9 of 393 bars to check" with no word of them.  A doubt that
names no bar is now counted in the summary and in the sidecar
(`wider_doubts`).

### Two more things real paper did to the new doubts

- **A part that prints no key starts in no key.**  The timpani part has no
  signature; the engine stated none on system 1, read a flat off system 2 and
  nothing again on system 3.  With no starting value that was not a key
  lasting one line, and `late_key_doubts` reported it as a late change —
  eighteen times, once a bar.  An unstated key is now `0`, and a late key
  with no change of metre or double bar to point at is one doubt for the
  line, not one per bar.  Three flickers on that part, all real misreadings
  of a flat as a signature.
- **The converter dies on an unclosed tuplet bracket.**  `musicxml2ly`:
  `TypeError: '>' not supported between instances of 'int' and 'NoneType'`,
  on the manuscript.  The preview retries without the brackets (they are
  drawing; the triplets are in `<time-modification>`) and says it did.  The
  stacked-parts case still has no preview: the converter writes a `.ly` that
  uses a voice it never defined.  Open.
## Sixteen cases on damaged pages

The same sixteen, as images (so nothing can be rendered again — a damaged
page has only the pixels it has).  One reading at 300 dpi with nothing done,
against the default three:

| input | one plain reading | three readings | bars wrong / of those listed |
|---|---|---|---|
| clean PDF | 0.964 | 0.992 | 12 / 12 |
| "scan" | 0.945 | 0.975 | 48 / 45 |
| "photocopy" | 0.847 | 0.978 | 38 / 37 |
| "phone", the fourteen cases a plain reading returned anything for | 0.821 | 0.929 | — |

- **Small print in a damaged image is where it stops.**  Four parts on 13 px
  staves: 0.975 from the PDF, 0.863 from the "scan", 0.887 from the
  "photocopy", and from the "phone" nothing at all — the engine returns no
  page at any of the three sizes.  The nine-part score from the "phone" comes
  back at 0.479.  Take the four-part case out and the three-reading figures
  for scan and photocopy are 0.995 and 0.993 of notes right (4,086 and 4,079 of 4,106), which is the
  eight-case result again: nearly everything lost is lost on the small
  staves.
- **Enlarging helps a damaged raster and hurt a clean one.**  The clean 13 px
  page read worse enlarged (0.894 to 0.819); the damaged one reads better
  (0.817 to 0.863 on the "scan", with the vote).  Both are measured; the
  rule "render again where there is something to render from, enlarge where
  there is not" is what `_rasterise` does, and it is the right way round for
  both.
- **Not every wrong bar is listed.**  3 of 48 on the "scan" and 1 of 38 on
  the "photocopy" are wrong, add up, and were read the same way three times.
  All four are on the small-print case.  (The first run of the "photocopy"
  gave 0.967 and 51 / 43, all of the difference on the small-print case, with
  two other jobs loading the machine; the rerun from the same work folder
  gave the figures above and the "scan" rerun changed nothing.  The likely
  cause is a reading that did not come back the first time — not confirmed,
  the first run's log was not kept.  Rerun before believing a drop.)  This is the number to watch if `combine`
  is ever changed: accuracy can go up while this gets worse.
- A scanned PDF from a real scanner is a raster in a wrapper, so "rendering
  it again" at a higher resolution is enlargement by another name.  The fleet
  is all such PDFs.  Whether that matters has not been measured — there is no
  answer key to measure it with.
## What was added once the first results were in

All on 2026-11-10, after the tables above.

**Five readings instead of three.**  On the small-print case every
preparation alone lands in the same place — 0.80 to 0.85 of notes on the
"scan" at 16, 20, 25, 30 and 35 px, 0.81 to 0.87 on the "photocopy" — so no
size is the answer and the only lever is more opinions.  `--readings 5` adds
`levels-fit35` and `levels-fit16`:

| | three readings | five |
|---|---|---|
| clean PDF, all sixteen | 0.992, 12 bars wrong, 70 listed | 0.994, 11 wrong, 102 listed |
| "scan", all sixteen | 0.975, 48 wrong, 108 listed | 0.980, 37 wrong, 146 listed |
| "scan", the small-print case | 0.863 | 0.887 |
| "photocopy", the small-print case | 0.887 | 0.896 |

Half a point, a third more bars to look at, and about two thirds more time.
The default stays at three.  (This also settled the "photocopy" figure that
moved between two runs: `levels-fit20` alone on that case is 0.814 with 33
bars listed, exactly the first run's row — the two readings ranked above it
had not come back, and the third was scored as if it were the three.)

**Rehearsal letters, for a part.**  The engine returns none.  `marks.py` and
`retype._place_marks` already find and place them, and are used as they
stand, after the rest counts are set and with the same refusals.  On the
publisher's timpani part all fifteen, A to O, go in; A, C, D, E and F were
checked against the page (bars 45, 81, 105, 119 and 153, less the eight bars
the file is short by that point).  On the crooked scan ten of eleven, the
eleventh being over the system that is thirteen bars short.  A letter is
printed on the page, so this is a reading; where it is refused the doubt
names the letters so that the question can be asked.  `combine` carries a
letter over when it takes a bar's notes from another reading.  Not done for
a score, where the letters sit over the top staff and belong to every part.

**Text is said, not checked.**  The same part came back with its composer as
"Mikhail Gum", `5] (tr)` set over a bar and the publisher's imprint as three
syllables of lyric.  `text_doubts` lists every title, name and part name once
for reading through, and points at the bar for a lyric (in an instrumental
part, page furniture every time so far) and for words that are not plain
words.  Nothing is removed: `retype` deletes the lyric, and here that is the
person's decision.  The test for "plain words" is letters and a little
punctuation; "e romo asawa S", read off the crooked scan, passes it.

**Bar numbers on a score, as a check only.**  `_score_numbers`: where two
printed numbers bracket a system, the reading's bar count for it is compared
and a difference is a doubt with both counts.  Nothing is changed.  On four
pages of the bound score one system could be checked (one number of the four
was not read and the first was read as 11 on a page that begins at bar 1) and
it agreed, at 14 bars.  One system is not evidence that the check is quiet
when it should be; it is evidence that it runs.

**A doubt that is settled is not an open one.**  The summary's count of
doubts about a whole system or page was including every structural repair
(applied) and every discarded bar number (not used): 35 on the score pages,
none of them a question.  Those now carry `resolved`.
The fleet table further up predates the text doubts: with them the bars
listed are 13 (timpani part), 6 (crooked scan), 76 (score pages), 76
(photograph) and 661 (stacked parts); the other three are unchanged.
## The first note-for-note figure on real paper: 0.57 (2026-11-10)

There is a public answer key after all. **OLiMPiC scanned** (Mayer et al.
2024, CC BY-SA, github.com/ufal/olimpic-icdar24 releases, 225 MB) is 2,931
piano systems cut out of real IMSLP scans of 200 songs, each with MusicXML
from the hand-transcribed OpenScore Lieder corpus. It is in
`fleet/datasets/olimpic-scanned/` (gitignored, like the rest of `fleet/`).

One system from each of the 100 dev songs — the first system for half, a
middle one for the rest — through `transcribe`, three readings, scored with
`notes.compare_trees` against the dataset's MusicXML:

| | |
|---|---|
| notes exactly right | 3,044 of 5,691; 5,074 read; **F1 0.566** (pitch+onset 0.616) |
| bars exactly right | 337 of 788; 40 missing, 6 extra |
| systems the engine returned nothing for | 3 of 100 |
| per-system F1 | median 0.60, quartiles 0.29 / 0.60 / 0.86 |
| systems at 0.95 or better | 13; below 0.25: 18 |
| first systems / later systems | 0.55 / 0.59 — the missing time signature is not the cause |
| doubts raised | 1,146 over 770 bars read |

Against 0.975 on the simulated scan. Three of the worst were read by hand and
the errors are the engine's: a key signature read differently on each staff
(and wrong on both), triplets read as plain quavers, bars not found. So the
roundtrip figures are not merely a ceiling, they are a different regime.

What this is not: whole pages (a system is cropped, the voice staff cut off
above it and its lyrics left in), nor parts, nor percussion. Widths run from
593 to 5,690 px, median 3,200. The script is a scratch trial, not yet a tool;
results are in `fleet/work/olimpic/trial-100.txt`. The test split (1,493
systems) is untouched and should stay so until something is being tuned on dev.

A whole-page key exists too — OpenScore String Quartets, 252 IMSLP pages with
MusicXML, on Hugging Face under `guangyangmusic` — but it needs a login.

### Whole pages of string quartet, at 1,024 px: 0.26

OpenScore String Quartets, OMR evaluation set (Hugging Face, `guangyangmusic`,
CC BY 4.0, gated; the token is in the owner's secrets folder). 252 whole pages
from 7 quartets, IMSLP scan plus MusicXML, in
`fleet/datasets/openscore-quartets/pages/`. **Every image is 1,024 px wide —
about 7 px between staff lines**, against the 20–30 the engine wants.

One middle page per quartet, three readings: 771 of 3,161 notes exactly right,
2,684 read, **F1 0.264** (pitch+onset 0.383); bars 149 of 844 exact (counted
per staff), 120 missing. Per page 0.00 to 0.56; one page returned nothing, one
came back with five staves for four. About two minutes a page.

This measures the image size as much as the reader, and is not comparable
with the 0.57 on full-resolution piano systems. The filenames carry IMSLP
numbers, so the same pages can be fetched at full resolution; until that is
done this set says only that a 120 dpi page is not readable.

### Where percussion with an answer key can come from (2026-11-10)

No public set pairs real percussion scans with a note-level key. What exists:

- **PDMX** (254,077 public-domain MuseScore scores as MusicXML, CC BY,
  Zenodo record 15571083; `fleet/datasets/pdmx/`, 1.9 GB). Scanned every
  `.mxl`: 7,901 scores have a percussion part of some kind, 6,718 of them
  with no licence conflict; 6,540 have unpitched notes. 767 are made of
  percussion parts only (671 clean, 360 a single part, 265 with tremolo
  marks). By name, clean scores: drum kit 2,848, snare 1,437, bass drum
  1,285, timpani 1,176, cymbals 1,151, glockenspiel 873, marimba 722,
  vibraphone 649, xylophone 486, tubular bells 376. The list is
  `fleet/datasets/pdmx/percussion.jsonl`. These are files, not scans: we
  engrave them, so any figure from them is a ceiling like the roundtrip's —
  but the music is what people actually write for these instruments.
- **Hauptstimme** (about 96 hand-transcribed orchestral movements, CC0):
  timpani staves in full scores, each naming its IMSLP edition. A real-scan
  key for a timpani staff in a bound score, if the owner downloads the
  editions — IMSLP's disclaimer is theirs to accept, not a script's.


## Percussion, measured for the first time (2026-11-10)

`tools/percussion_pick.py` takes single-part pieces of 16-120 bars with no
licence conflict out of PDMX; `tools/percussion.py` engraves each with LilyPond
and reads it back. 45 pieces in eleven families: there are no single-part
cymbal pieces in that range. Three fail, and fail the same on every run: one
kit part the converter cannot take, one snare and one triangle part the engine
returns nothing for.

For an unpitched piece the figure quoted is `place`: right rhythm on the right
line or space, however it was encoded. It does not score the notehead's shape.

Three readings, F1, before and after reading a percussion-only page for drum
notation. Pitched families are untouched by that, by construction.

| family | pieces | clean, before | clean, after | photocopy, before | photocopy, after |
|---|---|---|---|---|---|
| tubular bells | 1 | 1.000 | | 1.000 | |
| marimba | 6 | 0.913 | | 0.885 | |
| timpani | 6 | 0.901 | | 0.913 | |
| vibraphone | 6 | 0.838 | | 0.830 | |
| xylophone | 5 | 0.811 | | 0.758 | |
| glockenspiel | 4 | 0.792 | | 0.777 | |
| drum kit | 5 of 6 | 0.489 | **0.897** | 0.493 | **0.899** |
| snare | 5 of 6 | 0.792 | 0.759 | 0.658 | 0.666 |
| bass drum | 3 | 0.155 | 0.159 | 0.516 | 0.509 |
| tambourine | 1 | 0.486 | 0.379 | 0.514 | 0.493 |
| all pitched | 28 | 0.873 | | 0.856 | |
| all unpitched | 14 | 0.493 | 0.677 | 0.548 | 0.739 |

A ceiling, like every roundtrip figure: one engraver, simulated damage. What is
different from the roundtrip is that people wrote the music.

### Two engines on the same 45 pieces, clean (evening of 2026-11-10)

`tools/percussion.py --two`: Copisteria writes, Audiveris checks, three
readings. `place` F1 against the clean "after" column above (one engine, drum
reading on). That column was measured before `join_one_instrument`, so the
bass drum gain is partly that join, not only the second engine.

| family | one engine | two engines |
|---|---|---|
| bass drum | 0.159 | **0.932** |
| tambourine | 0.379 | **0.975** |
| snare | 0.759 | 0.897 |
| drum kit | 0.897 | 0.966 |
| xylophone | 0.811 | 0.945 |
| timpani | 0.901 | 0.925 |
| glockenspiel | 0.792 | 0.817 |
| marimba | 0.913 | 0.909 |
| vibraphone | 0.838 | 0.834 |
| tubular bells | 1.000 | 0.992 |
| all pitched | 0.873 | 0.899 |
| all unpitched | 0.677 | **0.940** |
| all | 0.783 | **0.918** |

- **The doubts find most of what is wrong**: 432 bars come back wrong, and 374
  of them (87 %) are listed. 732 bars are listed in all, so about half of
  what a reader is asked to check is actually wrong.
- **Noteheads**: 1,482 x-noteheads printed on the unpitched pieces; the copy
  from Audiveris puts in 1,318. One engine alone put in 1,780, which is more
  than are printed: some of them are invented.
- Marimba, vibraphone and tubular bells are flat or a fraction lower. Nothing
  here is a reason to keep one engine for them.
- Twice the time: 5,230 s against 2,786 s for the 45 pieces on this PC.
- **Simulated photocopy**, same set: all 0.802 → **0.903**, unpitched 0.739 →
  0.934, pitched 0.856 → 0.877. 503 bars wrong, 448 of them listed (89 %), 855
  listed in all. Timpani drops 0.925 → 0.873 and xylophone 0.945 → 0.872 from
  clean, the largest losses; the unpitched families barely move. One snare
  piece that read clean returns nothing here.
  Per family: `work/percussion/run-two-photocopy.txt`.

### Audiveris does not read x-noteheads unless told to

0 of 1,330 on five kit parts, and the notes beside them went too. The jar has
`ProcessingSwitches` constants that are off by default, set with
`-constant org.audiveris.omr.sheet.ProcessingSwitches.<name>=true`. One reading
each, sixteen unpitched pieces:

| switch | kit | bass drum | snare | tambourine | all |
|---|---|---|---|---|---|
| none | 0.484 | 0.595 | 0.654 | 0.562 | 0.565 |
| `drumNotation` | 0.895 | 0.590 | 0.631 | 0.478 | 0.741 |
| `crossHeads` | 0.898 | 0.497 | 0.640 | 0.589 | 0.725 |
| both | same as `drumNotation` to three places | | | | 0.741 |

Neither may be left on. On a marimba part (one reading, base 0.788) `crossHeads`
gave 0.730 with 27 invented x-noteheads and `drumNotation` 0.667 with 71; a
timpani part went from 1.000 to 0.983 and 0.967. `tremolos` changed nothing on
the four pieces tried, none of which depends on it, so it says nothing yet.

So `transcribe` reads a page again with `drumNotation` only when **every staff
the page opens with has a percussion clef**. A score with a drum staff among
pitched ones does not qualify, and its drums stay unread. It also costs
something: the switch invents noteheads on parts with none (a tambourine part,
0 printed and 77 read), and `place` cannot see that.

### Real paper

Two fleet parts qualify. On the drum-kit part the file went from 336 notes and
no x-noteheads to 828 notes and 365 x-noteheads, but put beside the scan the
rhythm is still wrong in most bars: dense sixteenths come out as quarters and
half notes, and 63 of 68 bars are listed where 59 were. Better, not usable.
On the crooked scan 16 x-noteheads appear, and by eye they fall on the printed
cross-sticks; one diamond and one triangle at bar 1 and a diamond at bar 95 look
invented. Bars listed went from 6 to 12. Counts and looking, not accuracy.

The trigger cannot fire where the engine misses the clef: on five real parts
it reported G and F clefs on staves that print a percussion clef.

### One instrument read as two parts

The engine sorts systems into parts by their label, so "Timpani" then "Timp."
makes two parts, each resting through the other's systems. Bars it made up have
no `width`. `join_one_instrument` joins them when every bar was read in exactly
one part and the labels can name one instrument. A timpani piece went from
0.862 to 1.000 at one reading. Labels misread ("ED." for "B.D.") are refused
and listed, which is why bass drum stays low: its pieces come back in up to
four parts. None of the fleet pages has this shape.

### Other things the run showed

- A clef marked two octaves up is not read: every note on the right line, F1
  0.000 for the piece.
- Grace notes on a snare part (98 flams in 18 bars) are read as ordinary notes.

## A second engine, and what two engines agreeing is worth (2026-11-10)

Copisteria (kobimusic, Apache 2.0, CPU, about 15 s a page) installed outside the
project in its own environment. Its checkpoints passed `weights_only=True` and
it is run with that forced on, because its own source asks for False.

Against the answer keys, Copisteria one reading, Audiveris three:

| | Copisteria | Audiveris |
|---|---|---|
| 7 whole quartet pages at 1,024 px | 0.971 | 0.287 (6 pages; hobbled by the image size) |
| 96 real piano systems | **0.868** | 0.576 |
| median piano system | 0.95 | 0.61 |

The 0.868 discards a third staff Copisteria reads on 12 systems: the dataset
crops a vocal staff off the top and leaves a fragment, which the key does not
have. Counted as read, those 12 score 0.08 and the total is 0.761. On a whole
page the staff would be real, so the fairer figure is the first one. The
training set is renders of PDMX, so a benchmark drawn from PDMX (the percussion
set) may flatter it.

Rules for choosing between the engines, scored on the piano systems with the
key used only for scoring: Copisteria alone 0.868; swap in Audiveris bar by bar
where only it adds up 0.867; take the whole page from Audiveris if under half of
Copisteria adds up 0.865; whichever adds up more 0.862. **Swapping does not help.**

Agreement does. 377 bars, all staves together:

| | engines agree | engines differ |
|---|---|---|
| Copisteria right | 90 | 126 |
| Copisteria wrong | **0** | 161 |

Every wrong bar is one the engines differ on. A list of differing bars catches
161 of 161 and also holds 126 of the 216 right bars. "Does not add up" alone
catches 18 of 161. Ninety agreed bars with none wrong puts the true error
rate among agreed bars below about 3 %, on piano music only.

Real percussion, by eye: the crooked scan reads very like the page, 96 bars
where the page has 104; the drum-kit part is poor, 5 of 34 bars add up, and no
x-noteheads are written on either.

Ideas measured and dropped the same day: suggesting a lost dot (49 short bars
would fit one, it was the right fix for 10); shortening the doubts by number
(94 % of wrong bars carry an open doubt and 77 % of bars with one are wrong).

## The server, deployed (night of 2026-11-10)

`https://sheeets.blarrowtv.com`, two containers from one image on
`lin-pancake-01`. What it took, each found by running it:

- **The web UI cannot be built on pancake.** Its Xeon E5-2450 has AVX but not
  AVX2, and the bundler's native code exits with code 132, "Illegal
  instruction". The UI is built on the development PC and copied in.
- **Audiveris's `.deb` will not install on a bare image.** Its post-install
  runs `xdg-desktop-menu install` and `xdg-mime install`, and each exits 3
  ("No writable system menu / mimetype directory found"). Making the four
  directories first is enough. The script does nothing else.
- **`ubuntu:24.04` already has uid 1000** (user `ubuntu`).
- **The first smoke script lied.** `set -e` does not stop inside `a && b`, so
  a pytest that failed to install still ended in "all checks passed". With
  that fixed: 347 passed in the image, none skipped, in 89 s.
- **Through the proxy**: the server logs the caller's public address, so the
  trusted-proxy setting (`172.30.0.1`, the compose network's fixed gateway)
  is right and the sign-in limit counts real clients. A 60 MB body reaches
  the app (401 from Sheeets, not 413 from nginx), so NPM's body limit is not
  the 1 MB nginx default. Its stock value is 2000 MB, and the 200 MB upload
  limit has not been sent end to end.
- `lin-fridge-01`'s GPU, read with `nvidia-smi` in a container: RTX 2070,
  compute 7.5, 8 GB, driver 590.48, CUDA 13.1; CPU i5-9400F with AVX2. Not the
  GTX 1080 the design assumed, so the Pascal worry is gone.

- **The first deployed image served "has not been built".** A non-editable
  install copies only `.py` files, and `web/` was not declared as package
  data; the development PC uses an editable install, so it never showed. The
  build-time check looked at `/src`, not at the installed package. Fixed in
  `pyproject.toml`, and both the Dockerfile and `sheeets-smoke` now assert
  `WEB/index.html` in the installed package.
- **Windows line endings broke the scripts** on the next build: the checkout
  had turned CRLF overnight, and `#!/bin/sh` followed by CR gives "exec ...:
  no such file or directory", exit 255. The Dockerfile strips CR from the
  scripts it copies.

Not verified yet: a piece read by the deployed worker (it needs the account,
which needs the owner), and the progress stream through the proxy.

## The first real piece through the server (2026-11-11)

A born-digital percussion part, two pages, read on pancake in 8 minutes; the
MusicXML is identical to the one this PC writes from the same PDF (dates
aside). The owner looked at it beside the scan and page 1 was wrong
throughout. Four separate faults, each found by looking, not by any figure:

1. **The preview drew page 1 as one line.** Copisteria writes no system
   breaks, `mark_systems` could not count them back on page 1, and Verovio
   with `breaks: "line"` takes encoded breaks only, so page 2's breaks were
   honoured and page 1's 31 bars went on one line. Now `breaks: "smart"`
   with `breaksSmartSb: 0`: every encoded break kept, an overflowing line
   broken as well. Test pins both halves.
2. **`mark_systems` refused page 1**: barlines counted per clef came to
   [5, 7, 5, 6, 5, 5] = 33 against 31 measures written. The second system
   opens with a start-repeat barline, and the first/second-ending system has
   an end-repeat in the middle. With no systems, the page's numbers could not
   be used, so **eight multi-bar rests (26 bars) stayed one bar each**: 31
   measures for about 49 printed bars.
3. **Audiveris 5.6.2 crashes on page 1 at all three sizes**, in TEXTS:
   `NullPointerException ... "ctx.charCount" is null` at
   `MetronomeInter.buildWords`, which is the tempo mark "Andante (c. ♩. = 62)". No
   constant turns metronome parsing off. So page 1 was checked by nothing;
   its 21 `engines-differ` doubts ("the reading at audiveris has no bar here
   at all") are that crash, not 21 disagreements, and the review screen does
   not say so.
4. **Copisteria read 12/8 as 6/4** at bars 24 and 32 (in its raw output).
   Same length, so `metre_doubts` cannot see it, and the engine that would
   have disagreed had crashed.

Also: the bar numbers on this part are printed **in boxes**, and were taken
for 14 rehearsal-letter boxes and refused as a run.

### Multi-bar rests on that part, put right (2026-11-11)

From 31 + 19 measures with every multi-bar rest one bar long, to 73 bars with
all twelve rests at their printed length and every system beginning at the
number the page prints (6, 17, 25, 32, 39, 50, 57, 61, 65, 70). It took five
fixes, each measured on that page, and each one found because the one before
it worked:

1. **Copisteria's systems**: a barline closes a bar only if something has been
   printed since the last one, or it stands more than 30 px from the last
   (a start-repeat opening a line, one barline seen twice). Two-staff parts
   count each system once and only if both staves agree. On 175 engraved
   percussion pages the systems could be marked on 73 pages before and 113
   after. On the 62 marked pages where Audiveris read the same number of
   bars, its system breaks agree with ours on 61 (one vibraphone page split
   4+6 where it has 5+5). Two pages counted a mid-system clef as a system of
   0 bars, and `mark_systems` refuses those.
   Rejected: counting only notes and rests as "something printed", in a band
   as narrow as the barlines' (58 of 175, because notes above and below the
   staff were missed), and every band from one to three clef heights
   without the 30 px rule (62-71).
2. **Boxed bar numbers sit higher**: digit tops 5.3-5.5 staff spaces above
   the staff, where the band read stopped at 5.0, so every one came cut off.
   Now 6.0. The box (about 3 by 3.3 spaces) is still too big to pass as a
   digit.
3. **The box's side read as a leading 1** (25 → 125): it stood 8 px from the
   digits, inside the 7 px margin. Ink that touches the edge of a digit crop
   is now blanked before OCR: it belongs to something that continues outside.
4. **Nothing above a piece's first system is its bar number** unless it is 1:
   the "(" of "Andante (c. ♩. = 62)" read 11, tied with the true run, and
   pushed the 6 over the second system out.
5. **Copisteria's detections replace the page's barline estimate** of
   written bars and rest positions (13 "written bars" for a 5-bar system,
   because stems count). They are used only on a page where they find as many
   systems as the page, and only in a system where they find as many rests as
   the page read counts for. The page's printed numbers and counts are not
   touched.
6. **Two systems between consecutive numbers** (25 and 39, the ending system
   unnumbered) are split only where each system's written bars plus what its
   rests hide add up exactly to the difference, every count read.

The rest counts themselves were read right throughout (4, 4 / 3, 2 / 2 / 3 /
4, 4 / 3, 2 / 2 / 2). Every rest is listed in the sidecar as "put back".
Still not checked: this page against Audiveris, which crashes on its tempo
mark (above).

Fleet, `--retype` over all ten, today's code against the same code with only
the bar-number changes reverted (both from cache): the bound score's printed
numbers now account for **403** bars where they accounted for 393 (the piece
has 403), and the crooked scan comes back with **104** measures against the
105 its numbers say, where it had 116. Nothing else moved. `retype` looked
1.5-4 times slower in the "after" run, but `barnum.survey` alone times the
same with both (24.4 s and 24.9 s on the timpani part): the PC was busy
during that run.

Percussion benchmark, two engines, cached readings, before and after all of
the above: identical to the last count on clean (0.9175, 1,857 of 2,475
bars) and photocopy (0.9026, 1,859 of 2,443). Those engravings give this
code nothing to work with, so it shows no harm and no gain. Deployed to the
server the same day (image `918e749798cd`, `sheeets-smoke` 358 passed).

## Right, wrong, and the other engine's bar (2026-11-11)

The review screen let a doubt be marked "checked" and nothing else, and the
owner said so: there was nothing they could *do* about a doubt. Now:

- **Right / Wrong** on every doubt (`PUT …/doubts/{i}`, states `open`,
  `right`, `wrong`; the old `checked` is read as `right`). Wrong means the
  reading is not what the page prints and it is still to fix; the badge at
  the top counts it ("N marked wrong, to fix") and never says "all checked"
  while one is open.
- **Use the other engine's bar** on an `engines-differ` doubt with a bar and
  a suggestion. The worker now uploads the second engine's whole reading
  (`second.musicxml`, kept in `version_files`); the server moves that bar
  across with `decisions.take_bar` and makes a **new version**, so the old
  one stays exactly as it was read. Reviews carry over to the new version,
  and the doubt's state becomes `taken`. This is a person's choice made
  beside the scan, so it is not an automatic edit under "ingest as is".
- `take_bar` keeps the bar's number, line break, attributes and rehearsal
  marks, restates durations in common `divisions` (Copisteria and Audiveris
  count differently), and refuses where the two readings *state* different
  clef, key or time. The first version refused where either stated nothing:
  on Holy Night Audiveris crashed on page 1, its reading of page 2 has no
  key or time in force, and all four bars offered were refused. Unknown is
  now not different.
- Trial on Holy Night: bar 53 taken. It now holds Audiveris's
  B4+C5+F5 chord at beat 3 in place of Copisteria's single F5, still 73
  bars, and the page renders. The chord Audiveris read is 2 beats where
  Copisteria's was 3, so the bar is a beat short. Taking it was the
  person's call, and the next check of the file will list it.
- A page the second engine could not read is now **one** doubt ("could not
  read page N, so none of its M bars has been checked against a second
  engine"), not a per-bar engines-differ doubt for every bar on it.

## Copisteria's systems, from its own reading (2026-11-11)

Counting barlines counts the *page*; a break has to fall in the right bar of
*Copisteria's file*, and the two differ wherever it drops an empty bar or
takes a multi-bar rest's stroke for a barline. Copisteria writes
`<page>.reading.json` beside its MusicXML (its own `pipeline.py`, so the
server image has it too): measure tokens in writing order (system, staff,
bar), one per bar per staff on 170 of 177 cached pages, its clef head on
the first bar of every line. `systems_from_reading` splits at those heads
and is used only when the lines agree with the reading's own count of
staves and systems, and the totals equal the measures written. Where the
reading exists but fails those checks, nothing falls back to barlines (the
two pages a fallback would add had a different number of lines from the
barline count).

On 177 pages (175 percussion, 2 of a born-digital part) it marks **163**,
where the barline count marked 110 that morning; 115 of the 117 Audiveris
could check agree, and the other two were looked at bar by bar and are
right for the *file* (Audiveris is right for the page, which is not what a
break is for). That check also showed that **agreeing with Audiveris can
hide wrong breaks**: dropping barlines under 0.6 of the median height
(multi-bar-rest strokes) made the count truer to the page and lost 6
correctly marked pages, and the one page it gained was one bar out in two
places. Rejected.

Two barline rules kept, for pages with no reading and for
`bars_and_rests_from_detections` (which counts the page):

- A clef with a barline and music before it on its line is a change of
  clef, not a system. All 26 such clefs were mid-line or courtesy clefs;
  line-opening clefs had at most one mark before them, and 300 of them had
  a barline to their left (the grand-staff joining line), so neither test
  works alone. 110 → 114 marked, all four new ones agreeing.
- An end-repeat touching a start-repeat (0–3 px apart, 10 pairs) is one
  barline. → 119; the page it un-marked had been marked wrongly.

`mark_systems` now also removes breaks an earlier run wrote: a cached page
is marked again on every run and the old breaks stayed beside the new ones.

## What Copisteria saw printed, held against what it wrote (2026-11-11)

Copisteria wrote 6/4 at two bars of the percussion part where the page
prints 12/8, both as `<time print-object="no">`; its own detections had seen
every 12/8 and 6/8 on the page and nothing at either bar.
`two_engines.printed_signature_doubts` compares the *order* of time and key
signatures in the file with the order the detections give (lines are rows
of clefs; courtesy signatures dropped; time voted across level staves; a
line with no key read is C unless the lines either side agree), aligned
over the whole piece with `difflib.SequenceMatcher`, not placed bar by bar.
A signature the page does not print, one printed on another page, one the
page prints that the file lacks, or a hidden one unlike the last printed,
becomes a `printed-signature` doubt with the page's value as suggestion.
Nothing in the file changes. If the check itself fails it is a warning, not
a lost reading.

On the real part it lists exactly the two 6/4 bars. On 44 engraved
percussion pieces against their answer keys:

| | doubts | wrong | wrong stretches found |
|---|---|---|---|
| time, clean | 4 | 0 | 3 of 5 (missed: a hidden 1/4 pickup, one bar the key aligns badly) |
| time, photocopy | 13 | 0 (4 on bars the key lacks, all real faults) | 7 of 7 |
| key, clean / photocopy | 1 / 4 | 0 | all |

Rejected: no courtesy filter (time 3 right / 3 wrong clean, 6 / 7
photocopy); carrying the file's own signature across pages (a correct
hidden 3/4 became a false alarm); a percussion staff's missing key not read
as C (keys 1 / 19, 5 / 14); **clefs** (4 right / 9 wrong clean even on the
opening clef only — octave clefs have no class, F3 is read for F4,
mid-line changes cannot be placed), so clefs are not checked. Keys read
from detections on six real quartet pages match their answer keys. Not yet
measured: a real page where this fires and someone has checked it.

## Which doubt first (2026-11-11)

Of the bars the engines read differently, Copisteria is wrong on 212 of 471
(per staff) on 93 real piano systems (OLiMPiC), and on 371 of 539 / 444 of
652 on engraved percussion, clean / simulated photocopy, against the keys.
To put the wrong ones first: within-file AUC (how often a wrong bar ranks
above a right bar of the same score), data split in half by score, reported
on the half not used to choose.

**Nothing computed from the two readings works on both kinds of music.**
23 features tried — adding up, notes differing, pitch-only or rhythm-only
differences, different note counts, runs of differing bars, page agreement.
The best on piano (different note count, 0.62 / 0.58) is 0.57 / 0.42 on
clean percussion; all of them fitted together 0.59 held out on piano and
0.37–0.56 on percussion.

**Copisteria's own confidence does**: the least sure decision (class,
position, onset, dots) about any note or rest in the bar, from its
`.reading.json`. 0.785 on piano (case bootstrap 0.71–0.85), 0.635 clean
percussion (0.60–0.72), 0.633 photocopy (0.56–0.77); above 0.5 in every
half, weakest 0.55 on one photocopy half; never worse than bar order.
Held out, the first quarter of each file's doubts was 0.61–0.67 wrong on
piano against a base of 0.36–0.49, and 0.76–0.84 on percussion against
0.63–0.73; finding half the wrong bars took 64 and 61 bars instead of 77 and
74 on piano, 115–134 instead of 128–168 on percussion.

Each engines-differ doubt on a bar now carries `confidence`
(`two_engines.bar_confidences`, wired in `read_with_two_engines`), and the
review screen shows those doubts least sure first (`reviewOrder` in
`app/src/lib/doubts.ts`; the server's `review_order` does the same), bars
without a number last in bar order, every other doubt where it was. About 1
in 8 gets no number (a page whose reading holds a different number of bars
from the file is not lined up). An order, not a filter, and not a
probability: the base rate is 45 % wrong on piano and 68 % on percussion,
so it must never be shown as "x % likely wrong". Percussion benchmark notes
unchanged by everything today: clean 1,857 of 2,475 bars, photocopy 1,859
of 2,443.

## Copisteria's reading, held against its own file (2026-11-11)

Where Audiveris cannot read a page nothing checked its bars. Copisteria's
`.reading.json` is a second witness: every (merged) detector box with the
detector's class and confidence and the reading's verdict on whether it is
there, in the order bars are written, so each falls in a bar of the file. A
page is used only when its lines hold exactly the bars the page prints in
the file (a multi-bar rest written as N measures is one printed bar; without
that, Holy Night page 1 was 49 against 31 and went unchecked).
`witness.reading_doubts` lists three disagreements as `detections-differ`,
measured against keys on 44 engraved percussion pieces (clean, simulated
photocopy), 100 real piano systems and six quartet pages, halves by piece:

| check | perc clean | perc photocopy | piano | quartet |
|---|---|---|---|---|
| tuplet bracket seen (≥ 0.5), set aside by the reading | 23/23 | 19/19 | 1/1 | — |
| tuplet written, no tuplet sign detected | 26/31 | 24/29 | 12/16 | 12/18 |
| note values and dots kept ≠ the file's | 7/7 | 11/11 | 6/7 | 14/14 |

(really wrong / fired on; a bar holding any tuplet is wrong 0.56–0.65 of
the time anyway.) Together they find 0.13 / 0.095 of the wrong percussion
bars, 0.05 of piano, 0.24 of quartet: wrong pitch, shifted onsets and notes
the reading also missed are invisible to them. "No tuplet sign seen" is the
likeliest to over-fire on real paper, which drops tuplet numbers after the
first bars.

Rejected (a held-out half not mostly wrong): a note value the reading
changed from the detector's (one half 8/16); accidentals seen and not
written (3/6); dots counted (7/18); rest counts (0.23–0.41 off piano); rest
types (0/38); a bar rest seen where bars are written (0.01–0.48); empty
bars (0.05–0.22); notes the reading discarded (1/12); low confidence of any
kind (0.08–0.50 off piano). Raw `dets_*.json` boxes cut by barlines were not
used: measure boxes match the file's bars on 44 of 175 pages. On Holy Night
it fires once, bar 31, where the file writes a stray quarter into a printed
whole-bar rest (also a `rest-and-notes` doubt). Not yet measured: a real
page where it fires and someone has checked it.

Deployed with the owner's OK the same day: image `6d4c135f0d88`,
`sheeets-smoke` 399 passed, stack 60 redeployed with its Env kept, health
OK, the served bundle the one built here.

## Extra bars, and where they come from (2026-11-11)

Bars Copisteria writes that the answer key has not — 13 on clean engraved
percussion, 89 on simulated photocopy, 36 on 100 real piano systems,
counted as columns through the system (24 / 108 / 95 per staff) — have two
causes:

- **One printed bar cut in pieces** (53 photocopy bars outright, about 25
  more of the same shape). Its measure detector put two or three boxes over
  one bar with **no barline between them**: none of 20 placeable boundaries
  had a barline token, so it is not a stem or slur read as a barline. Its
  writer keeps onsets within the printed bar, so the first piece ends in a
  hidden rest and each later piece opens with a `<forward>` to where its
  music really is; an empty piece is a bar of `<forward>` alone.
- **A line cut by the image edge** (35 of 36 piano bars): an OLiMPiC crop
  catches part of the next system; its measure boxes are half height and
  run off the image.

No extra bar came from a multi-bar rest; none from a bar read twice across
a system break; one from a clef.

`extra_bars.split_bars` lists a run of bars whose printed music follows on
(each starts no earlier than the last ended, no whole-bar rest, one page) as
a `split-bar` doubt, suggestion "merge bars a to b". Photocopy: 31 runs, 29
right (17/17 and 12/14 by halves), finds 53 of 89. It fired on none of
1,904 clean percussion bars, 423 piano bars or 211 quartet bars.
`cut_lines` makes a first or last line under 0.7 of the tallest line's
height, touching the image edge, a page-level `cut-off-line` doubt: 14 of
100 piano images, all 14 really cut (7/7 per half, 29 of 36 extra bars);
none of 175 percussion pages. Without the edge condition it fired falsely
on a clean page.

Rejected, fires / right (clean, photocopy, piano): a bar opening with
`<forward>` 8/3, 60/43, 32/10; a beam carried in 2/0, 24/17, 9/3; no
barline token at the boundary 16/1, 38/24, 1/1; a measure token Copisteria
added itself (`real.det` 0.5) 296/1, 126/15; a bar with nothing printed
29/0, 105/30; Audiveris having no bar there 11/0, 102/69, 14/8 (though it
agrees on 29 of the 31 split runs — `compare_engines` already lists those as
"no bar here at all", without a suggestion). The printed bar numbers
(`bar-count`) are right on 8 of 9 systems with too many bars but cover only
16 extra bars. Nothing in the file changes; a failing check is a warning.
Not yet measured: a real page where `split-bar` fires and someone checked it.

## Audiveris's tempo-mark crash, read round (2026-11-11)

The crash on Holy Night page 1 is Audiveris 5.6.2's metronome parser, not
the note figure. OCR gives "Andante (c. J. = 62)"; any line matching the
metronome pattern is a Metronome (no constant stops it); the parser takes
"c. J." as the note, finds it in neither the "=" word nor the one before,
and gives up before setting `charCount`, which `buildWords` then unboxes.
**The "c." is the trigger** — and "c." before a metronome figure is common.

`TesseractOCR.useOCR=false` (in the jar, not the docs) turns OCR off and
the page reads: 43 bars, notes identical to a run that only keeps the
metronome role off that line (`TextRole.maxTinyLength=200`, rejected: it
misses marks between staves). OCR off cost nothing measurable: page 2
identical; 12 real OLiMPiC systems 399/770 notes right against their keys
both ways. So `AudiverisRecognizer` reads a page again without OCR **only**
when it exported nothing and its log shows a crash in `TextsStep`, and
leaves `<stem>.without-text.txt`, which `movements.describe` turns into a
warning (also on `--reuse`). Normal pages run the same command as before
(pinned by a test), so the fleet, whose caches hold no text-step crash,
cannot move. The caches held five kinds of text-step crash (49 logs); one
page of each through the retry: four read, one (roundtrip band score,
phone) gets past TEXTS and dies in CURVES. Gap: only the main reading's
folder is described, so a retry in another reading is not said.

On Holy Night page 1 now has 12 engines-differ doubts in place of one
"could not read" doubt. Checked against the scan: Copisteria right on 11,
Audiveris right on bar 31 (the stray quarter in a printed rest bar, already
flagged twice); Audiveris wrong in bars 1–2 (tremolo slashes as noteheads),
empty or part-missed in 20, 24, 28, 37, 38; and four of its "differences"
(9, 13, 33, 46) fall inside printed multi-bar rests. The percussion,
roundtrip and OLiMPiC benchmarks will move on their next run, because
pages that failed there are now read — a measured change, not noise.

**Confidence on pages with multi-bar rests.** `_rate` lined Copisteria's
reading up with the file only when they held the same number of bars, and
the file writes a rest of N bars as N measures where the reading has one.
So every page with a multi-bar rest — most real parts — got no confidence
and its doubts fell back to bar order: Holy Night page 1, 31 printed bars
and 49 measures, gave all 12 none. Now lined up through
`witness.printed_bars`. On Holy Night 13 of the 17 differing bars get a
number, and the one bar where Audiveris is right (bar 31, the stray
quarter) comes first, at 0.83 against 0.99+ for the rest; the four that fall
inside printed rests get none and go last.

## Two engines on a tilted page, and why small print fell off (2026-11-11)

`tools/roundtrip.py --two` (new; `--engine copisteria` for one engine) runs
the sixteen cases the way `sheeets transcribe` does with both engines
installed. Clean it was 0.995 of notes right against Audiveris's 0.992, with
every wrong bar listed (33 of 33). On the simulated photocopy it was
**0.803** against 0.978: the small-print quartet 0.023 (0 of 160 bars),
`quartet-bb` 0.439, the scan's small print 0.791, the phone's 0.567.

Copisteria's detector saw the same symbols on every input (1,525–1,537
confident detections, 183–188 barlines). What failed was its geometry: its
staff-line finder thresholds at 254, so paper that is never pure white is
all ink and no staff is found; the measure-box fallback then grouped the
photocopy's 28 staves into **one** system, and bars decided "where most
staves show one" across 28 tilted staves left each line as one bar.
Rotation alone, on clean engraving: 0.3° 0.999, 0.6° 0.788, 1.1° 0.023.
Grain, blur and grey range without rotation: 0.999. **Copisteria does not
deskew**, and small print breaks first because thin lines leave their row
sooner. Interline is not it: Copisteria scales every page to 10.6 px
between lines itself, and `fitNN` never reached it (its reading was `plain`).

Turning the page flat first (`detect.projection`'s slope: 0.00° clean,
−0.60° scan, +1.10° photocopy, −1.32° phone) gave the small-print case
0.999 on every input including the phone, and all sixteen 0.995 clean
(the same notes) and 0.994 photocopy (36 wrong bars, 36 listed) — measured
by the agent with a wrapper. `levels` instead fixed the scan only. It did
nothing for Audiveris (0.835 → 0.852 on one photocopy reading), which
deskews itself.

So: `render.deskewed` is registered as `deskew` and is what Copisteria
reads in `read_with_two_engines` (was `plain`). Its files are then named
`page001-deskew.*`, and so are a small-print PDF page's (`page001-d529.*`),
which four of six lookups (confidence, witness, extra bars, transcribe's
detected bars) never found: they asked only for `page001.*`. All six now go
through `recognize.engines.page_file`, newest first where a reused folder
holds two. Caveats: the damage here is one fixed tilt and real paper also
bows; on the phone the two wrong bars that remain are unlisted, because
Audiveris reads nothing there to check against.

Measured through the real path afterwards (`roundtrip.py --two`, our own run,
not the wrapper): clean **0.995** (4,796 of 4,831, 33 wrong bars, 33 listed —
the same as before deskew), photocopy **0.994** (4,792, 36 wrong, 36 listed;
was 0.803). Percussion `--two`: clean unchanged to the bar (1,857/2,475,
place F1 0.918; engraved pages are flat, so `deskewed` returns them as they
are). Photocopy 1,859/2,443 → 1,852/2,475, place F1 0.903 → 0.919. Two
things moved it and they are separable per piece:

* *Deskew.* Pieces read on both runs go up where the photocopy had cost
  them (snare-02 0.704 → 1.000, timpani-06 0.750 → 0.859, xylophone-01
  0.751 → 0.946, xylophone-03 0.871 → 0.984). The few that went down now
  read exactly as their clean copy does: kit-02's bars 61/80 → 31/80 is its
  clean figure (31/80, F1 0.920), so the photocopy's 61 was the tilt
  happening to help, not a loss.
* *A piece that failed now has a file.* snare-03 was "audiveris could not
  read any page"; it now comes back, with 3 notes of 113 (0/32 bars) — its
  clean copy is the same (7 of 113). That is Copisteria on a one-line staff:
  16 barlines detected, 3 measure boxes, one bar written. The 32 bars it
  adds to the denominator are all wrong, which is why bars exact barely
  moves while notes improve. Nothing in the sidecar said the file held one
  bar of a page with sixteen barlines — see the next section.

## Missing bars: the file holds fewer bars than the page shows (2026-11-11)

snare-03 (above) was a silent loss: Copisteria's file held one bar of a page
with sixteen barlines, Audiveris read nothing, and the sidecar had a `text`
and a `printed-signature` doubt and nothing else. `missing_bars.py` now
lists a `missing-bars` doubt per page whose file holds clearly fewer bars
than Copisteria's own detections show there. The file is not changed.

Copisteria's detections were counted two ways against the bars its file
holds per page (`witness.printed_bars`; Copisteria writes no
`<multiple-rest>`, so here that is the measures) on every cached two-engine
page: 44 percussion pieces × clean and photocopy (176 pages; triangle-01 has
no cached first-engine run) and the 16 roundtrip cases × clean and
photocopy (40 pages), 216 in all.

* **Level with each clef** (`engines.systems_from_detections`, the count
  that marks the systems). Compared system by system with the truth's
  systems on the pieces that fired, wherever the truth's breaks are the
  engraving's, it matched on every system but three: bass-drum-03 line 6
  one under, glockenspiel-01 line 2 and xylophone-03 line 1 one over
  (both lines with a multi-bar rest). It was **never above the file on a
  page whose file was right**. But it counts only lines whose clef was
  seen, and the clef is what goes missing on the pages that lose bars:
  snare-03 has no clef detected on any of its four lines (count 0), kit-02
  page 1 a clef on one line of three (count 3, the file's 3, the truth 10).
* **Every barline, line by line** (`missing_bars.line_count`): barline boxes
  of confidence ≥ 0.5 at least twice as tall as wide, grouped into lines by
  overlapping height, two within 30 px one; on several staves the opening
  barline of each staff (a box per staff, measured: marimba 5 per staff for
  4 bars) taken off. It sees the lines without clefs (snare-03: 11 on the
  photocopy, 10 clean, the truth 14) but counts a repeat or double bar: on
  pages whose file is right it was 1–2 above the file on 8 of 216
  (kit-01 p2, snare-04 p1/p2, xylophone-02 p2, xylophone-05 p2 clean and
  photocopy, timpani-05 p6, timpani-06 p2) and never 3.

**The rule**: a doubt when the clef count is ≥ 1 above the file's bars, or
the line count is ≥ 3 above. Truth per page is the truth MusicXML's bars on
that page (its `new-page` breaks) with runs of whole-bar rests taken as one,
as `skipBars` prints them; that estimate was checked by hand against the
truth's systems on the pages that fired.

| | pages | fired | bars really missing | right |
|---|---|---|---|---|
| percussion, clean | 88 | 13 | 12 | 1 (see below) |
| percussion, photocopy | 88 | 14 | 14 | 0 |
| roundtrip, clean + photocopy | 40 | 0 | 0 | 40 |
| **all** | **216** | **27** | **26** | |

Fired, file / clef count / line count / truth: snare-03 2/0/10/14 and
1/0/11/14 (by the line count; nothing else lists these), kit-02 p1 3/3/10/10
twice (by the line count), kit-02 p2 19/40/42/43 twice, tambourine-01
28/31/31/30 twice, xylophone-03 p1 21 and 22/24/24/23, marimba-04
28/30/30/29 twice, and fourteen more one or two bars short (bass-drum-02,
bass-drum-03 ×2, glockenspiel-01 photocopy, glockenspiel-04, kit-05 p1 ×2,
kit-06, timpani-01, xylophone-02 ×2, xylophone-03 p2, xylophone-05 ×2), each
by the clef count, each below the truth's count for its page, and the short
line found by eye wherever the truth's systems are the engraving's.

The one fire whose page total is right: glockenspiel-01 clean, file 47,
clef count 48, truth 47. Its last line prints three bars and the file has
two (a bar really is missing there); line 2 prints nine and both the file
and the detections have ten, so the page total hides it. The doubt is
right about the line and wrong about the total.

**Missed**: kit-05 pages 2 and 3 (file 35 and 32, truth estimate 36 and 34)
— the detections agree with the file there, so nothing here can see it,
and the truth estimate may itself be off. The two-bar losses that only the
line count could see are below its threshold by construction.

Of the 27 fires, 4 (snare-03 ×2, kit-02 p1 ×2) are pages that lost 7–13 bars
and had no clef count to say so; the other 23 a clef count already
computed by `transcribe._detected_bars` but never held against the file.

## Deskew on real paper: three fleet scans (2026-11-11)

Two-engine `transcribe`, Audiveris's readings reused, against the runs of
2026-11-10 (Copisteria on the plain page):

| scan | bars written | agreed with Audiveris | bar-count doubts | rehearsal letters placed |
|---|---|---|---|---|
| crooked scan (1.22°) | 98 → 95 | 67/98 → 56/95 | 4 → 2 | 10 → 0 |
| born-digital drum kit | 65 → 68 | 2/65 → 5/68 | 11 → 1 | – |
| photograph | – → 99 | 34/99 | – (no earlier two-engine run) | – |

The crooked scan went backwards, and not because the page was turned
wrongly: straightened, it is level, Copisteria finds the same 14 clefs and
more measure boxes (80 against 67), and its detections give the same 14
lines and 96 bars as before. Its *file*, though, holds 95: it dropped one bar
on line 4 and wrote no clef at that line's head, so its reading has 13 lines
(`systems_from_reading` refuses), and the barline count (96) is not the 95
written (`systems_from_detections`'s fallback refuses). With no system breaks,
the printed bar numbers and all ten rehearsal letters went unused. It was
not silent — "the scan shows 14 systems and the recognition 1", and the new
`missing-bars` doubt names the lost bar — but one dropped bar costs a whole
page's structure. The reading's lines ([9,10,11,5,…]) are the detection
lines ([9,10,7,5,5,…]) with two merged and one bar short, so they could be
lined up to put in the 13 breaks both agree on; that is the next thing to
try. One page, so it is not a verdict on deskew: the drum kit improved and
the benchmarks above moved 0.803 → 0.994.

## A missed clef head, lined up with the barlines (2026-11-11)

The crooked scan, straightened, lost all its system breaks to one dropped
bar (section above). Copisteria's reading has 13 lines, [9, 10, 11, 5, 5, 6,
7, 7, 8, 8, 7, 6, 6] = 95, the 95 bars it wrote, though the same reading
says 14 systems; the barlines level with each clef give 14 lines, [9, 10, 7,
5, 5, 5, 6, 7, 7, 8, 8, 7, 6, 6] = 96. Each alone refused.

`engines.systems_by_alignment` now lines the two up when the reading
refuses: the file's lines are the page's with some run together, at most a
bar off on any line, and the one way of running them together that differs
from the page least is taken (`line_up`; a tie is refused). Every break of
the reading then falls on a break of the page, and goes in. Inside a line
that holds two of the page's, a break needs a witness: the counts adding up
exactly (then at the page's count), or **Copisteria's own clef symbol**. Its
tokens come measure first, then what is printed in that bar, and a clef
whose head it did not read is still there as a `clef_perc` token after the
first measure of its line. On the crooked scan it stands after the eighth
measure of the merged line: [7, 4] against the page's [7, 5]. Where neither
witness speaks, or they disagree, the line stays whole, and only on a page
whose file is short of the page, so that the `missing-bars` doubt fires and
names it. Guards: one part of one staff; fewer lines in the reading than its
own layout counts, and that count equal to the page's clef lines.

The clef symbols are not a rule on their own: a change of clef mid-line is
a clef symbol too, and splitting at every one split 44 of 679 pages whose
lines were right (xylophone and marimba parts, and olimpic crops).

**An answer key for Copisteria's lines.** The `.html` it writes beside each
page carries `SYMS`, a box for each symbol, and the reading's token keys
are its `i` (all 1043 boxed tokens of the crooked scan have the same class
in both; 5 tokens Copisteria added itself have no box). A measure box
starting left of the one before is a new line, so the boxes give the lines
the file actually has. Used here only to check, not to mark: it is a
viewer's file, not a format.

Over every cached reading (792: work/percussion, percussion-cop, roundtrip,
holynight, fleet/work two-*, cop, olimpic, quartets; many are one page read
twice, plain and straightened):

| | readings |
|---|---|
| marked by the reading alone, as before | 679 |
| reading refuses | 113 |
| — of those, the barlines alone would add up (still not used) | 4 |
| — several parts in the file | 66 |
| — two staves to a system | 27 |
| — no clef lines in the detections | 7 |
| — empty file | 3 |
| — as many lines in the reading as on the page | 3 |
| — no line-up within a bar a line (kit-02 p2: file 19, page 40) | 3 |
| — reading does not count the file | 2 |
| — layout disagrees with the clef lines | 1 |
| — **lined up, all breaks placed** | **1** (crooked scan) |
| — lined up, a line left whole | 0 |

The one page lined up comes out [9, 10, 7, 4, 5, 5, 6, 7, 7, 8, 8, 7, 6, 6],
exactly the lines Copisteria's measure boxes give (its fourth line's first
box starts at x=653, after where the clef stands). `mark_systems` was run on
a copy of all 792 with and without the lining up: 791 identical, the
crooked scan the one difference.

No truth file can check this: the percussion truths carry PDMX's breaks,
which LilyPond did not follow (`truth.ly` has no `\break`), and the
roundtrip truths have none.

`missing-bars` now names the line where the file's lines line up with the
page's: "line 4 (bars 27-30) holds 4 and the page shows 5 there", placed at
the line's first bar; a line left whole is named as "lines i-j … are one
system in the file … no break could be placed between them".

Two-engine `transcribe` of the crooked scan, readings reused: 97 measures
(95 + a 3-bar rest set to what the page prints), bar-count doubts 2 → 6,
rehearsal-marks 1 → 2, **letters placed 0 → 9 of 11**. C (system 3) and D
(system 4, the short line) are left out as in a system whose bars could not
be lined up; the other nine sit on the same bars as in the plain-page run
of 2026-11-10, one measure number lower from E on because of the bar
dropped in line 4. Of the four new bar-count doubts, two are that line (5
on the page, 4 read; every later bar numbered one low) and two are system
3, where the page's bar numbers want 31 bars and 7 are read — Audiveris's
reading of the same page says the same, so it is the page's numbers or a
misread rest count, not the breaks.

Not handled, and the larger part of what refuses: a file of **several
parts** (`mark_systems` takes staves from a single part, so a band score or
a quartet never gets breaks — 14 of the 40 roundtrip readings, and the box
lines agree with the reading's heads on all of them), and a **two-staff**
part with a missed head (marimba-02 p5 photocopy, xylophone-04 p1
photocopy: the clef symbols give the box lines exactly there).

## Systems on a score of several parts (2026-11-11)

`mark_systems` took its staves per system from the file only when it had
one part, so on a duet, a quartet or a band score Copisteria's reading was
grouped one line to a system, never matched its own count of systems, and
the page got no breaks — 66 of the 113 refusals over the 792 cached
readings, 14 of them the roundtrip's generated scores. Without breaks the
score's printed bar numbers (`_score_numbers`) could not be checked, and the
signature check could not place what it found.

The rule now: **staves per system = the staves of every part added up**
(each part's most `<staves>`, the count `witness._staves`,
`bar_confidences` and `printed_signature_doubts` already used), every part
must hold the same measures, and the reading's lines must group into that
many staves a system with equal bars and agree with its own count of staves
and systems. The break goes into every part at the same bar (it already
did). The barlines alone (no reading) are still used for one part only:
without a reading there is no count of staves to say a staff was left out.

A part's staff left out of a system where it rests is the risk on a real
score: the reading's lines carry no staff number, so grouped N at a time
they would pair staves of two systems. The reading's own count refuses it —
one staff dropped makes its staves no multiple of the file's; one dropped in
each of two systems makes a system too few. Both are tests.

`mark_systems` on copies of all 792 cached readings, before and after:

| | readings |
|---|---|
| marked before | 680 |
| marked now | 732 |
| a page marked before that changed | **0** |
| several parts, refused before | 66 |
| — now marked | 52 (roundtrip 14 of 14, quartets 7 of 7, cop 18 of 24, olimpic 11 of 17, percussion 2 of 4) |
| — of those, on the lines Copisteria's measure boxes give | 48 |
| — one system, no break written, box key unsure (2 tokens unboxed) | 4 |
| — still refused | 14 |

The 14 still refused are right to be: 12 olimpic crops (6 pages read twice)
where the file has three staves (voice and piano) and Copisteria's reading
counts two a system, and one xylophone page read twice with 11 lines. Every
newly marked file has the same breaks in every part. The two-staff part
alone (marimba) is unchanged: counting a part's staves as its most
`<staves>` rather than its first measure's changed no page.

**Roundtrip, two engines, clean** (`--two --tag multipart`, readings
reused, about 2 minutes): ALL 4831 notes, 4796 exact, 0.995, 1103/1136 bars,
33 wrong, 46 flagged, 33 caught — identical to before, case by case. Doubts
83 → 81: the quartet and the duet each lose a false "the scan shows 5 (7)
systems and the reading 1; its bar count could not be checked" — with the
breaks in, the systems match.

The first run of that said 47 flagged: the band score gained a
`printed-signature` doubt, "the page prints no sharps or flats on page 2,
line 3", on the third part, where every line prints three flats. The keySig
was missed on that line (the dets have none), and `_printed_keys`' guard —
a line with no key read is not C when the lines either side agree — looked
only at its own page, and that line is the page's last. Before the breaks,
`place` gave no measure and the doubt was silently dropped. The guard is now
applied over the staff's lines of the whole piece (`_unimplied`). Over the
235 cached two-engine runs (every percussion, roundtrip and fleet two-*
reading) it changes one printed key: that one.

Left alone: the band score's three "bar number 7 / 21 / 35 … the pages
either side of it do not hold 6 and 7 bars; dropped" doubts were there
before this change and come from the page's facts (`drop_what_the_page_denies`),
not from the breaks; on that page the breaks give [6, 7, 7] and [7, 7, 7], so
the numbers 7, 21 and 35 are right and the page check is what refuses them.
Not looked into.

## Reading a piece again, and deleting one (2026-11-11)

The owner asked for both. `POST /api/pieces/{id}/rescan` queues the piece
again (409 while it is already queued or being read); the reading that comes
back becomes current, and the one it replaces stays as its parent version, so
decisions made on it are not lost, only no longer shown first. Before this a
worker's result became current only for a piece's first reading, which was
right while there was no way to ask for a second. `DELETE /api/pieces/{id}`
removes the piece, its uploads, versions, decisions, kept second readings,
cached drawings and jobs. A worker still reading it gets 409 at its next
report and stops, as for a lost lease. Files are kept once by their hash,
so a file goes only when no row names it any more; that check runs under the
same write lock as every insert that names a blob, so an upload of the same
scan arriving at that moment cannot lose its file. In the interface, both are
on the Upload list (a piece whose reading failed has no Review page) and on
Review; deleting asks first and says how many readings go with the piece.
Checked by clicking through on a local server: the badge shows the new reading's
progress, the button is disabled while it runs, and after a delete the piece
is gone from both lists.

## Why Copisteria writes fewer bars than the page: the line's empty edge (2026-11-11)

The 27 `missing-bars` fires of the percussion benchmark (section above)
were taken apart with Copisteria's own front end (`front.build` on the
cached detections, `_segment` instrumented): its bars per line, at each of
its steps. On every one of the 27 its single pass gives exactly the bars the
file holds, so the loss is in the front end, before the model, and it has
three causes:

* **The empty edge of a line (25 of 27 pages, 69 bars named below).** A
  first or last stretch of a line with no note or rest at 0.4 is "no bar" to
  `front._segment` -- meant for staff lines running into a margin or a
  courtesy clef after the last barline -- and it drops such stretches one
  after another until one holds music. What was in the bars it dropped,
  looked at: a whole-bar rest its detector did not see at any confidence
  (xylophone-02 and -05 line 1, timpani-01's last bar), a multi-bar rest seen
  as `rest_breve` 0.35-0.39 (kit-05, glockenspiel-04), a rest under a
  fermata, or a bar the engraving prints empty. kit-02's 24 + 7 lost bars
  are all of the last kind: the PDMX source has measures holding only a
  `<forward>`, LilyPond prints them as `s1`, and nothing is in them -- an
  artefact of the benchmark, not of paper. Against the truth, of the 206
  truth bars missing from the two-engine files over both inputs, 180 hold no
  note; the 26 that do are snare-03's and one of kit-02's.
* **A one-line staff (snare-03, both inputs).** Copisteria's staff finder
  wants five lines, and its detector draws no measure box on a one-line
  staff (one, 4 px tall, at 0.16), so there is no staff to put bars on.
  Audiveris reads nothing there either. Resized, Copisteria read more by
  luck (x0.8: 12 bars, fit30: 13, rhythm F1 at most 0.44; the plain page
  0.08) -- no preparation reads it, and nothing was changed for it.
* **Two staves (marimba-04, both inputs)**: the last system's two barlines
  not believed as strokes (`ink` false on both staves) and the four-bar
  rest's stretch dropped at the edge. Not predicted here (one staff only).

Nothing on the real fleet loses a page: the four fleet pages that fire are
one or two bars short. Two are the same edge: the timpani part's line 6
opens with a four-bar rest seen as `multiRest` 0.26, and the festival part's
line 3 ends in a bar-repeat sign (`%`) Copisteria did not see.

**What was tried as a fix, and why none is applied.** On seven of the pages
(glockenspiel-01, kit-02 p1, marimba-04, snare-03, tambourine-01,
timpani-01, xylophone-03 p1, all clean):

| Copisteria read | bars written (file 47/3/28/2/28/35/21; page 48/10/30/32/31/36/24) | complete |
|---|---|---|
| `deskew` (as now) | 47 3 28 2 28 35 21 | 0 of 7 |
| `--detector 2m` (its smaller detector, the one knob it has) | 47 3 28 3 28 36 20 | 1 |
| `small` (x0.8) | 47 3 28 12 28 36 21 | 1 |
| `large` (x1.25) | 47 3 28 1 28 36 21 | 1 |
| `fit15` / `fit30` | 47 3 28 4 28 36 22 / 47 3 28 13 28 36 21 | 1 / 1 |
| `sharp` / `x0.6` | 47 3 28 1 28 35 21 / 47 3 28 1 29 36 21 | 0 / 1 |

Copisteria rescales every page to 10.6 px between lines itself, so a
preparation changes only resampling noise: timpani-01's last whole rest
appears at five other sizes and under the small detector, nothing else is recovered, and a re-read on
the missing-bars check would buy one bar on one page in seven for a second
run and a whole page's notes read differently. Not done. Taking Audiveris's
page instead was not tried for want of a case: where Copisteria lost a page
(snare-03, kit-02) Audiveris is short too (nothing; 7 of 10 and 40 of 43).
Writing the bar back in is padding -- what is in it is not known (a rest, a
multi-bar rest, a repeat sign, nothing) -- so under "ingest as is" it is a
suggestion.

**What is done: the dropped bars are found and named.** `missing_bars.
edge_drops` applies the front end's rule to the detections: per line (the
clef count's lines and bars, `engines.bar_spans_from_detections`), the
bars at either edge with no note, rest, multi-bar rest or bar repeat at 0.4
within a staff's height of the staff (the staff taken from the measure boxes
level with the clef; two clef heights reached the next line's notes on
xylophone-02). It gave Copisteria's lines exactly on **21 of the 27** pages;
the other six are snare-03 (no clef), kit-02 page 1 (lines printed empty,
which the clef count counts as no bars) and marimba-04 (two staves), each
twice. Where the file's lines are the page's less the dropped bars, one for
one -- or the file is one unbroken line and they add up to it (kit-02 page
2, whose breaks Copisteria's reading refused) -- the `missing-bars` doubt
now says "1 bar after bar 35 (the end of line 9), where copisteria saw no
note or rest", adds what the detector saw there faintly ("multiRest 0.26"),
is placed at that bar, and carries a candidate fix: "put back the 1 bar the
page prints after bar 35: a whole-bar rest, a multi-bar rest (with the
count the page prints), a bar-repeat sign or an empty bar". Elsewhere the
line naming of the section before speaks as it did. Which pages fire is
unchanged; nothing is put in the file.

| | fired | dropped bars named | pages named |
|---|---|---|---|
| percussion, clean | 13 | 34 | 10 |
| percussion, photocopy | 14 | 35 | 11 |
| fleet (two-engine, deskewed) | 4 | 2 (timpani line 6, festival line 3) | 2 |

Every named place checked against the page where looked at (timpani-01,
xylophone-02, kit-05, kit-02 p2, both fleet pages): the bar is there and
holds what the suggestion lists. kit-02 page 2's last line opens with three
empty bars that neither the file nor the clef count holds; they stay
unnamed. Castell (line 3 one bar short at its start, line 6 short by a
barline Copisteria did not believe) and prismatic (the dropped clef head of
the section above) keep the line naming.

## Lining the two engines' bars up around rests (2026-11-11)

The worry: `compare_engines` lines Copisteria's file up with Audiveris's
reading bar by bar, and around a multi-bar rest the two may drift a bar
apart, after which every bar would be listed against its neighbour.
**Measured first, that is not what happens.** The comparison was already a
global alignment (`notes.align`, every staff voting), and over every cached
two-engine run with an answer key — 43 percussion pieces clean and
photocopy, 16 roundtrip cases clean and photocopy — no engines-differ doubt
was an alignment artefact: of the bars listed where Copisteria is right, the
three (clean) and two (photocopy) whose Audiveris bar is also right are all
kit-05, where one engine writes `<unpitched>` and the other `<pitch>` on the
same line, not a drift. Of 82 readings of equal length, where `align` takes
the straight line whenever most notes match along it, none would pair
differently under the full alignment. Before, per benchmark (doubts on a
bar; Copisteria wrong and listed; Audiveris wrong and listed; doubts at no
bar): percussion clean 539 / 368 / 171 / 17, photocopy 620 / 385 / 235 / 13;
roundtrip 45 / 33 / 12 / 0 and 73 / 36 / 37 / 0.

What the measuring found instead is the other half of the problem: where the
two readings do not hold the same bars, the old comparison was **silent or
placeless**.

* A rest the engines count differently (file 4 bars, Audiveris 3): the
  spare measure, being empty, was "no difference" — nothing listed at all.
* Bars Audiveris has and the file lacks: one doubt per score, "found N more
  bar(s) on this page", at no bar (`page` was 0), 30 of them in the
  benchmark sidecars, 7 on the crooked scan, 96 on the timpani part.
* Bars the file has and Audiveris lacks, if empty: nothing.

`two_engines.engine_disagreements` now does the comparison (it replaces the
call to `transcribe.disagreements`, which `combine` still uses):

1. Bars are paired by `notes.pair_bars`: `align` with two changes. A bar of
   rest on every staff scores 0.5 against another such bar and 0.25 against
   a bar of notes, so a rest's spare bars stay among the rests; and the
   straight line is taken only where both readings have notes in the same
   bars. Grouping a whole multi-bar rest as one unit (the first version)
   was worse on Holy Night — Audiveris writes some printed rests there as
   a bar of junk notes and three empty bars, and units of different shape
   on the two sides scattered into 21 doubts; measure by measure it is 19.
2. Consecutive pairs with no note on either side are taken together; equal
   totals agree, different totals are **one** doubt at the first bar of the
   group naming both counts ("this file has 4 bars of rest here where the
   reading at audiveris has 3 bars of rest" / "... has no bar at all").
   Whether a rest is written as `<multiple-rest>` or as plain empty
   measures does not matter. A group stops where a page starts
   (`Bar.new_page`, from `<print new-page>`): with Audiveris unable to read
   Holy Night page 1, the file's rests at its end were taken with page 2's
   opening rest, the doubt landed on the unread page and was dropped, and
   page 2 agreed on 17 of 24 bars instead of 20.
3. Bars with notes only Audiveris has are one doubt at the file's bar they
   come before (or after, at the end), naming what they hold; if that bar
   is a doubt already the text goes into it.
4. Neither 2 nor 3 has a suggestion, so the server will not offer "use the
   other engine's bar" on them (a count of bars is not one bar to take).
   `decisions.other_bar` pairs with `pair_bars` too, so the bar offered for
   taking is the one the doubt was about.
5. `compared` / `agreed` now count every bar of the file outside pages the
   second engine could not read; before, an unread page's empty bars were
   counted as compared and agreed.

Checked against the answer keys by running the same comparison between
Copisteria's file and the key: every rest-count doubt (6 clean, 6
photocopy) is a place where the file's rests really differ from the key —
all twelve silent before; the doubts for bars only Audiveris has are at a
real shortfall of the file 11 of 15 clean and 11 of 13 photocopy (the
others are Audiveris's own extra bars, which before were in the placeless
count). One the key-check called right (marimba-02 bar 94) was looked at:
the file has two empty bars there the key has not.

Offline, the same cached readings, before → after:

| | doubts on a bar | at no bar | Copisteria-wrong bars listed | of wrong bars |
|---|---|---|---|---|
| percussion clean | 539 → 554 | 17 → 5 | 368 → 369 | 430 |
| percussion photocopy | 620 → 633 | 13 → 3 | 385 → 386 | 433 |
| roundtrip clean | 45 → 45 | 0 | 33 → 33 | 33 |
| roundtrip photocopy | 73 → 73 | 0 | 36 → 36 | 36 |

No doubt on a bar Copisteria got wrong was lost in any case (the old and
new lists were diffed case by case: nothing on a bar went, only came; and
the comparison changes no note). The roundtrip cases have no multi-bar
rests and come out identical.

Through the tools, readings reused, in copies of the workdirs
(`work/roundtrip-align`, `work/percussion-align`), the old comparison
patched in for "before":


Run after the change, readings reused: percussion `--two` clean ALL 45 2
18319 16693 0.918 1857/2475, photocopy 45 2 18319 16714 0.919 1852/2475,
roundtrip `--two` clean 4831 4796 0.995 1103/1136, 33 wrong, 46 flagged, 33
caught -- all the same as before, as they should be: no note moved, and
a `missing-bars` doubt names no part, so it flags no bar for the scorer.
The same 13 doubts fire on the clean percussion; ten of them now name their
bars. The refactor of `engines._bars_per_staff` (it now also gives where each
bar starts and ends) changes no count: 470 tests pass.
| | notes right | bars exact | wrong bars | flagged | caught | doubts |
|---|---|---|---|---|---|---|
| percussion clean | 16,693 = | 1857/2475 = | 432 | 750 → 766 | 384 → 385 | 908 → 911 |
| percussion photocopy | 16,714 = | 1852/2475 = | 434 | 834 → 846 | 393 → 394 | 1005 → 1008 |
| roundtrip clean | 4,796 = | 1103/1136 = | 33 | 46 = | 33 = | 81 = |
| roundtrip photocopy | 4,792 = | 1100/1136 = | 36 | 73 = | 36 = | 112 = |

(Percussion: 43 pieces scored, `place` for notes; the gain in caught is
kit-02, whose file lacks 25 bars and now has the doubts at the places.)
Doubts barely move in number because a placeless count became several placed
doubts and two folded into doubts on the same bar.

Real paper, no answer key, so counts only. Holy Night, with page 1 now read
by Audiveris (the text-step retry): 17 → 19 doubts. Same per-bar doubts
(bars 9, 13, 33, 46, the ones inside printed rests, are Audiveris reading a
bar of junk notes where the page prints a rest, and stay), plus two new
rest-count doubts (file 3 bars of rest where Audiveris has 2; 6 where it has
3). Audiveris's reading is 67 bars to the file's 73; the file's count is the
page's, so both new doubts are Audiveris's mistakes — but before they were
not said anywhere. Crooked scan 40 → 41 (the placeless "7 more bars"
became two doubts at the file's bars 4 and 19: one empty bar where
Audiveris has a 4-bar and a 2-bar rest — real, the page prints those rests).
Timpani part 19 → 23 (a placeless "96 more" became five placed doubts,
including "5 bars of rest where audiveris has 91"). Drum kit 64 → 64. The
**castell** timpani part, which has no multi-bar rests, is the one case
whose doubts *moved*: four bars no longer listed (48, 77, 81, 88), five
newly listed, the same count — the rest-to-rest preference re-pairs a
sparse part's empty bars. Without a key it cannot be said which pairing
is right there; it is the thing to look at first if a real key arrives.

Left: `copy_noteheads` still pairs by `notes.align` (it changes no note
and no doubt). kit-05's pitched-against-unpitched difference on the same
line is still a doubt (2–3 bars). A bar the file has with notes and
Audiveris has not at all is still one doubt per bar, as before.

## The real-paper fleet through both engines, today's code (2026-11-11)

Eight fleet cases through `sheeets transcribe` with Copisteria writing and
Audiveris checking, from a frozen copy of the code as it stood before the
edge-drop and rest-alignment changes above (so their doubt counts are not in
it). Output in `fleet/out/transcribe/two-today/`. No answer key: every figure
is a count, and "agree" is agreement between engines, not accuracy. Set
beside yesterday's Audiveris-only run (section "The fleet through
`transcribe`…", where "agree" was between three Audiveris readings — not the
same measure, so compare the measures column, not the agreement).

| case | page numbers | Audiveris alone | Copisteria writes | bars to check | engines agree |
|---|---|---|---|---|---|
| timpani part, 2 pp | 402 | 393 | 306 | 18 + 4 page doubts | 288 of 306 |
| crooked scan | 117 | 104 | 97 | 39 | 58 of 97 |
| born-digital drum kit | — | 68 | 68 | 63 | 5 of 68 |
| photograph | — | 88 | 99 | 65 | 34 of 99 |
| photocopy of a photocopy | — | 84 | 85 | 79 | 6 of 85 |
| manuscript, 4 pp | — | 103 x 1 | 154 x **2** | 77 of 308 | not compared |
| bound score, 4 pp of 19 parts | 54 | 54 x 19 | 310 x **5** | 715 of 1,550 | not compared |
| stacked parts, 7 pp | — | 322 x 3 | 320 x 3 | 464 of 960 | 499 of 960 |

What this says:

- **On the two cases with many staves, Copisteria's file has the wrong
  shape.** The bound score comes back as 5 parts of 310 bars where the page
  is 19 parts of 54 — systems of 19 staves read as runs of a few staves — and
  the manuscript as 2 parts where it has one. The comparison then refuses
  ("the two engines found 5 and 19 staves, so no bar could be compared") and
  says so in one doubt, but the file itself is not usable, and Audiveris's
  reading of the same pages was. This is the largest fault found today and
  nothing in the doubts list makes it obvious beyond that one line.
- **The timpani part is 96 bars short of the page** (306 of 402). The
  rest-alignment section above found Audiveris holding 96 bars the file
  lacks; with today's later code those become doubts at bars, not one
  placeless count.
- **Drum kit and photocopy: the engines agree on under a tenth of the bars**,
  so almost the whole file is "to check" — accurate as a doubt list, useless as
  a shortcut.
- The crooked scan and the stacked parts are where both engines see the same
  shape and the list of doubts is a real proofreading list.

Per case: `fleet/out/transcribe/two-today/<name>.log`; which name is which
scan is in `tests.md`.

## When copisteria's parts come apart, audiveris writes the file (2026-11-12)

The run above found the bound score written as 5 parts of 310 bars and the
manuscript as 2 parts. Copisteria's own `reading.json` says why: it found
every staff (19 on each score page) and then grouped them into systems of 2
to 6 staves, so its pages held 5, 13, 6, 6 parts (manuscript 2, 1, 1, 1).
Its engine, so nothing here can regroup them.

`two_engines.uneven_grouping`: when the first engine's pages hold different
numbers of parts, the second read the same number on every page, and the
two files end with different numbers of parts, the second engine's file is
the one written, with one `second-engine-wrote` doubt at the top saying
why, and nothing is compared. A page count that differs on its own is not
enough (a score may drop its empty staves); the steady second reading is the
witness.

Rerun of the eight from cache with all of today's code
(`fleet/out/transcribe/two-now/`): it fires on the bound score (now 19 parts
x 54 bars, the page's own numbering; 76 of 1,026 bars to check) and the
manuscript (1 part, 103 bars, as Audiveris alone) and on none of the other
six. Doubt counts elsewhere moved by the rest-alignment change only: timpani
19 -> 23 engines-differ, crooked scan 40 -> 41, festival 80 -> 78, stacked
parts 462 -> 470.

Left: the stacked parts, where two pages were grouped into 4 and 5 parts and
the file kept 3 — the extra staves are empty on those pages and the
`parts-changed` doubt says so. Taking Audiveris's page there would mix
engines inside one file, and its own readings agree on under two thirds of
those bars.

## What the engines differ on: read differently, or only written differently (2026-11-12)

The worry: on real percussion the engines agree on almost nothing (drum kit 5
of 68 bars, photocopy 9 of 85, photograph 33 of 99, crooked scan 56 of 97 in
`two-now`), and kit-05 was known to hold bars listed only because one engine
writes `<pitch>` and the other `<unpitched>`. If most of the list were that
kind of difference the comparison could be made blind to it.

**Measured, it is not.** Every bar of the file was paired with Audiveris's
(`notes.pair_bars`) and put in one class, the first that fits. Bars of the
file per class:

| class | drum kit | photocopy | photograph | crooked scan |
|---|---|---|---|---|
| same notes | 5 | 9 | 35 | 59 |
| *written differently only:* pitched against unpitched, same lines | 0 | 0 | 0 | 0 |
| tie against one long note | 0 | 0 | 0 | 0 |
| same line under two different clefs | 0 | 0 | 0 | 0 |
| accidental only | 0 | 1 | 0 | 0 |
| same notes at the same times, lengths differ | 0 | 0 | 0 | 1 |
| same notes in order, at other times (rests one side lacks) | 0 | 0 | 3 | 4 |
| same onsets, other lines or more heads on a stem | 4 | 4 | 11 | 1 |
| Audiveris has every note of the file and more | 0 | 0 | 10 | 26 |
| Audiveris lacks notes the file has | 1 | 3 | 1 | 1 |
| Audiveris's bar is empty / the file's is | 1 / 0 | 1 / 1 | 11 / 3 | 1 / 0 |
| rhythm differs outright | 48 | 47 | 15 | 4 |
| no bar of Audiveris's lines up | 9 | 19 | 10 | 0 |
| bars of the file | 68 | 85 | 99 | 97 |

("Same notes" is by this classifier, a pair at a time; the tool's "agree"
is a few lower where a run of rests is counted differently.) Voice, stem
direction, notehead, grace notes, tremolo marks and how a rest or a gap is
written cannot be differences at all: `notes.staves` drops every one of them
before anything is compared. Neither engine writes a `<tremolo>` on any of
the four.

What the scans show, a band of each looked at beside the two readings:

* **Drum kit.** The page prints ghost notes (small triangular heads) on the
  middle line on every off sixteenth. Copisteria reads them (561 notes on
  that line), Audiveris 42, and with the notes gone its bars do not add up
  (42 of the 54 paired differing bars; Copisteria's 12). A real difference,
  and Audiveris's fault on the three lines looked at.
* **Crooked scan.** The 26 "Audiveris has more" bars are four sixteenths
  after a half and a quarter rest, or two sixteenths in a run of eighths,
  where the file has one sixteenth too few. Looked at in the first four
  lines of the page (bars 2, 7, 9, and the run from 30): the page prints
  what Audiveris has. These doubts are Copisteria's mistakes, found.
* **Photograph.** Rolls are half notes with slashes through the stem;
  Audiveris reads the slashes as further heads (C5 with D4 and E4 below it),
  which is most of "same onsets, other lines" and "has more". And the page
  prints bar-repeat signs: Copisteria detected eight (`mRpt`) and wrote the
  bar before out again; Audiveris writes an empty bar. Six of the eleven
  "Audiveris's bar is empty" are those (file bars 10, 17, 18, 25, 26, 40).
  **This is the one difference of writing found on real paper**, and it is
  left listed: no benchmark piece has a bar-repeat sign, so nothing measures
  whether forgiving it would hide a wrong bar. Seen in the same two lines:
  at least four bar-repeat signs that *both* engines wrote as empty bars,
  which agree and are wrong.
* **Photocopy.** Two voices on one staff with rolls; Audiveris's bars run
  over (46 of 57 paired differing bars do not add up, none of Copisteria's).
  Not checked bar by bar against the scan.

Each class on the benchmarks with answer keys, cached readings
(`work/percussion-align`, `work/roundtrip-align`): bars listed in that class,
then of those the bars Copisteria has wrong against the key (in brackets:
wrong with no other doubt on the bar, so un-listing would lose it).

| class | percussion clean | percussion photocopy | roundtrip clean | roundtrip photocopy |
|---|---|---|---|---|
| pitched against unpitched, same lines | 3, 0 wrong | 2, 0 wrong | 0 | 0 |
| tie against one long note | 0 | 0 | 0 | 0 |
| accidental only | 33, 28 (26) | 29, 24 (22) | 10, 8 (8) | 13, 10 (10) |
| same line under two clefs | 2, 2 (1) | 2, 2 (1) | 0 | 0 |
| lengths differ only | 15, 6 (5) | 23, 7 (6) | 0 | 4, 0 |
| same notes at other times | 74, 54 (50) | 46, 25 (23) | 4, 1 (1) | 17, 0 |
| same onsets, other lines | 103, 51 (51) | 124, 51 (47) | 0 | 0 |
| Audiveris adds heads on the file's stems | 10, 7 (7) | 11, 9 (5) | 0 | 0 |
| Audiveris has more notes | 61, 61 (45) | 63, 62 (46) | 23, 23 (22) | 23, 23 (22) |
| Audiveris lacks notes | 29, 8 (7) | 43, 23 (22) | 2, 0 | 2, 0 |
| Audiveris's bar empty | 17, 9 (5) | 16, 6 (2) | 0 | 0 |
| rhythm differs | 186, 139 (92) | 253, 171 (119) | 6, 1 (0) | 14, 3 (2) |

Also counted and rejected: dropping a doubt because Audiveris's own bar does
not add up. Of the "rhythm differs" bars where it does not, Copisteria is
wrong on 75 of 116 (clean) and 94 of 156 (photocopy).

So one class may go, and it is small: **pitched against unpitched on the
same lines**, all of it kit-05 (and one bar of kit-02 once the pairing sees
it). It is not quite a matter of writing either. In every such bar
Copisteria had read the line's percussion clef as a treble clef and written
pitches; the notes are on the right lines and the clef is wrong, which the
`place` score forgives.

What changed (`two_engines.engine_disagreements`):

1. `_same_lines`: a pair agrees if its notes are the same once an unpitched
   note is named by its `display-step` and a pitch under a G2 or percussion
   clef by itself. A pitch under any other clef is not comparable (display
   steps are written as under a treble clef), and an accidental still
   differs.
2. Such bars are not listed one by one. Per staff and page, one
   `engines-write-differently` doubt at the first of them says how many, how
   each engine wrote them and under which clef, and to check the clef. No
   suggestion, so no "take the other bar".
3. Bars are paired with unpitched notes named as pitches
   (`notes.unpitched_as_pitches`, pairing only; `decisions.other_bar` pairs
   the same way). kit-02's one bar written as pitches shared no note with
   any unpitched bar and had been paired six bars off.

`notes.compare`, and so every score against a key, is untouched.

Through the tools, cached readings, in copies of the workdirs
(`work/percussion-drums`, `work/roundtrip-drums`). Another change landed in
`two_engines.py` the same afternoon (`take_fuller_bars`) and moves notes, so
"before" is the same code with this change switched off, except clean
percussion, which ran before that change arrived and matched the handover
baseline note for note:

| | wrong bars | flagged | caught | doubts |
|---|---|---|---|---|
| percussion clean | 432 = | 766 → 765 | 385 → 386 | 911 → 910 |
| percussion photocopy | 376 = | 835 = | 334 → 335 | 976 = |
| roundtrip clean | 12 = | 46 = | 12 = | |
| roundtrip photocopy | 17 = | 73 = | 17 = | |

(kit-05 loses 2 flagged bars clean and 1 photocopy; kit-02 gains one, a bar
now paired with its own and differing from it, which the file has wrong.
The roundtrip music has no unpitched note and comes out identical.)

The four real cases from cache, with and without the change, today's code
(`fleet/out/transcribe/two-drums/`): **no bar moves on any of them.**

| | engines-differ doubts | engines agree |
|---|---|---|
| drum kit | 64 = | 5 of 68 = |
| photocopy | 78 = | 9 of 85 = |
| photograph | 66 = | 33 of 99 = |
| crooked scan | 41 = | 56 of 97 = |

The lists on real percussion are long because the readings differ, not
because of how they are written. What would shorten them is not in the
comparison: Audiveris reading tremolo slashes as heads and missing the
small noteheads, and, the one thing here that could be done, the
bar-repeat sign, which needs benchmark pieces that print one first.

## Where the wrong notes come from, and the one bar that is taken (2026-11-12)

An experiment against the answer keys, on the cached two-engine readings:
43 engraved percussion pieces clean and photocopied (`work/percussion-align`),
the 16 generated cases clean and photocopied (`work/roundtrip-align`), and the
100 real piano systems (`fleet/work/olimpic`, 97 of them read by Audiveris;
the fragment of a third staff dropped as in "A second engine"). Nothing was
read again. The totals are the tools' own: 16,693 and 16,714 of 18,319;
4,796 and 4,792 of 4,831; piano 4,911 of 5,691 (0.870; 4,811 of 5,587 and
0.868 on the 97).

### Anatomy of the percussion loss

Every note of the key that is not in the file, put to one cause. Inside a
bar a note of the key is paired with a note of the file in this order: same
time and length (the pitch is wrong), same time and pitch (the length), same
pitch and length (the time), same pitch, same time; what is left over was
not read. `place` scoring for unpitched pieces, as the tool does.

| cause | clean | photocopy |
|---|---|---|
| the time only: right note, right length, wrong place in the bar | 307 | 302 |
| time and length both, right pitch | 286 | 286 |
| not read: no note of the file left to pair it with | 281 | 281 |
| the length only | 189 | 184 |
| pitch, in a bar under a clef the file has wrong | 176 | 176 |
| the bar is not in the file | 131 | 131 |
| pitch, an octave or more out (same note name) | 103 | 99 |
| pitch, more than a third out | 75 | 69 |
| pitch, the accidental only | 49 | 49 |
| pitch, a step or a third out | 24 | 24 |
| pitch and length | 5 | 4 |
| **all** | **1,626** | **1,605** |

What that says:

- **Rhythm is half of it** (782 of 1,626 in the three rows that are a time
  or a length), and
  most of the misplaced notes are a knock-on: 289 of the 307 notes at the
  wrong time, on both inputs, sit in a bar whose first wrong note has a
  wrong *length*. One wrong duration early in a bar costs every note after
  it. 101 bars begin wrong with a length, 106 with a note not read, 98 with a
  pitch, 92 with a note at the wrong time.
- **Tuplets** are the worst single thing written in a bar: 412 of the 1,687
  notes in bars the key writes with a tuplet are lost (24 %, against 9 %
  overall). Bars with a tremolo 113 of 640 (18 %), with a dot 600 of 4,977,
  with a tie 279 of 2,670, with two voices 681 of 8,496 (8 %), with a chord
  462 of 8,875 (5 %), with a grace note 46 of 1,030 (4 %). These overlap.
- **Whole bars missing cost 131 notes, and 113 of them are one piece**
  (snare-03, the one-line staff neither engine finds); the other 18 are two
  bars of vibraphone-06. The 203 bars missing in all are otherwise the empty
  edge bars of "Why Copisteria writes fewer bars than the page": they hold
  no note. No page and no
  system of notes is lost anywhere else.
- **Clef and time, per piece**: glockenspiel-02 loses all 116 of its notes
  to a clef printed two octaves up and written one octave up; xylophone-02
  and -05 lose 28 each in four bars after a change of clef that was not
  read; marimba-03 has 38 bars of 7/8 written as 4/4 (107 notes at the wrong
  time); marimba-02 has a staff written one to three octaves up in 101
  notes. 268 lost notes are in bars whose time signature differs from the
  key's, 185 in bars whose clef does.
- **Notes read that are not in the key**: 162 clean, 105 of them in bars the
  key does not have (vibraphone-06 comes back with 16 such bars, marimba-02
  with 6); 144 photocopied.
- **Six pieces hold half the loss** on both inputs: vibraphone-06 (200),
  marimba-02 (170), marimba-03 (147), snare-05 (147, tuplets), timpani-06
  (144), bass-drum-02 (133); with glockenspiel-02 and snare-03, seven tenths.

By family, lost of written, clean (photocopy within a point of it):
glockenspiel 131 of 705 (19 %, the clef), vibraphone 301 of 1,778 (17 %),
snare 296 of 2,209 (13 %), marimba 327 of 3,540 (9 %), timpani 184 of 2,314
(8 %), bass drum 147 of 2,078 (7 %), xylophone 85 of 1,529 (6 %), tambourine
7 of 180, kit 147 of 3,924 (4 %), tubular bells 1 of 62. Two pieces of the 45
are outside all of this: kit-04 (it cannot be engraved) and triangle-01
(Audiveris returns nothing for it).

### The most a choice between the engines could buy

For every bar of the file, Audiveris's bar (the voted reading, paired as the
comparison pairs them) and the key's. An oracle that takes whichever of the
two is closer to the key:

| | Copisteria alone | oracle | bars taken | F1 |
|---|---|---|---|---|
| percussion, clean | 16,693 | 17,171 (+478) | 219 | 0.918 → 0.943 |
| percussion, photocopy | 16,714 | 17,160 (+446) | 208 | 0.919 → 0.945 |
| generated, clean | 4,796 | 4,831 (+35), every note | 33 | 0.995 → 1.000 |
| generated, photocopy | 4,792 | 4,830 (+38) | 35 | 0.994 → 1.000 |
| real piano systems | 4,911 | 5,081 (+170) | 72 | 0.870 → 0.898 |

Letting the oracle also choose among Audiveris's other readings (taken from
its own doubts, so approximate) adds 55, 57, 0, 0 and 26 more. So a perfect
selection is worth about a third of the percussion loss and a fifth of the
piano loss; the rest is wrong in both engines or not in the file at all.

Bar by bar, where the file's bar has a bar of the key and of Audiveris:

| | both right | only Copisteria right | only Audiveris right | both wrong | engines agree, and wrong |
|---|---|---|---|---|---|
| percussion, clean (2,067 bars) | 1,516 | 166 | **185** | 200 | 33 of 1,549 |
| percussion, photocopy (2,148) | 1,515 | 232 | **167** | 234 | 32 of 1,547 |
| generated, clean (1,136) | 1,091 | 12 | **33** | 0 | 0 of 1,091 |
| generated, photocopy (1,136) | 1,063 | 37 | **35** | 1 | 0 of 1,063 |
| real piano (744) | 291 | 253 | **45** | 155 | 3 of 294 |

On piano Audiveris is exactly right in 45 of the 200 bars Copisteria has
wrong and wrong in 253 of the 544 it has right: any rule has to find the 45
among the 253. Where both are wrong Copisteria is the closer three times in
four. Which of Copisteria's wrong bars Audiveris has exactly right, by the
bar's first wrong note (percussion clean): a note not read 68 of 106, a note
at the wrong time 53 of 92, a pitch 33 of 98, a length 23 of 101.

### Rules that use no key

Each cell: notes right gained, then bars taken / better / worse. "Agreed"
is that none of Audiveris's own readings differed on the bar; "adds up" is
`score_xml.check`; "same frame" is no stated difference of clef, key or
time. Decided per staff except the last two rows.

| rule: take Audiveris's bar where… | perc. clean | perc. photocopy | gen. clean | gen. photocopy | piano |
|---|---|---|---|---|---|
| Copisteria's does not add up and its does (the rule of 2026-11-10) | +34, 14/10/4 | +79, 14/12/2 | +3, 1/1/0 | +3, 1/1/0 | **−4**, 6/1/5 |
| … and agreed | +63, 10/9/1 | **−3**, 6/4/2 | +3, 1/1/0 | 0 | 0, none |
| … agreed, same frame | +74, 9/9/0 | **−3**, 6/4/2 | +3 | 0 | 0, none |
| both add up, agreed, same frame (every such differing bar) | +35, 150/103/43 | +9, 165/112/49 | +30, 30/30/0 | +29, 31/30/1 | **−20**, 19/10/8 |
| … and only the pitches differ (Copisteria's rhythm, Audiveris's pitches) | **−50**, 42/16/24 | **−19**, 41/19/20 | +8, 8/8/0 | +10, 10/10/0 | **−6**, 4/2/2 |
| … and only the rhythm differs (same pitches, same count) | +58, 28/27/0 | +50, 31/25/5 | +1 | +2 | 0, none |
| Copisteria's confidence under 0.5, Audiveris adds up, agreed | **−69**, 41/23/17 | +10, 13/8/4 | 0 | 0 | **−5**, 5/3/1 |
| … confidence under 0.5 or 0.8, same frame | +63 / +49 | +45 / +51 | 0 / +5 | 0 / +4 | **−6** / **−6** |
| Audiveris holds every note of Copisteria's bar and more, nothing else asked | +91, 72/66/6 | +83, 81/66/15 | +23, 23/23/0 | +23, 23/23/0 | +49, 33/20/13 |
| … adds up, agreed, same frame, bar not empty (**the rule put in**) | **+81**, 57/56/1 | **+70**, 58/58/0 | **+21**, 21/21/0 | **+19**, 19/19/0 | **+4**, 3/3/0 |
| the reverse, as a control: Audiveris holds fewer notes, all Copisteria's | −25, 8/0/8 | −70, 12/1/11 | 0 | 0 | −6, 9/5/4 |
| Copisteria's does not add up, Audiveris's does, same frame, only the rhythm differs | +56, 7/7/0 | +75, 9/9/0 | +3, 1/1/0 | +3, 1/1/0 | +2, 1/1/0 |
| … and agreed | +56, 7/7/0 | +31, 3/3/0 | +3, 1/1/0 | 0, none | 0, none |

- The rule of 2026-11-10 loses on piano again (one bar better, five worse),
  as it did then; agreement among Audiveris's readings removes every piano
  case and still loses on the photocopy.
- **Copisteria's confidence does not choose.** It ranks doubts ("Which
  doubt first") and is no ground for a swap on any set.
- **Pitches are not Audiveris's to give.** Where only the pitches differ it
  is the worse engine on percussion and piano.
- **One shape of bar wins on every set**: Audiveris has every note
  Copisteria wrote, at the same time with the same length and spelling, and
  more. Copisteria left a note out — a rest written where a note is printed,
  usually — and Audiveris's three readings saw it alike. Taken alone the
  shape gains the most notes of anything tried, piano included (+49), and
  is wrong too often to be done unasked: 13 of 33 piano bars made worse,
  15 of 81 on the photocopy. With the bar adding up and the readings
  agreeing it is 3 of 3 on piano and 157 of 158 over all five sets, 156 of
  them exactly the key's bar. That is the trade made: fewer notes gained,
  for a change that is nearly never wrong. The one worse (timpani-06,
  bar 85) is a note Audiveris made up over a bar that was right. Allowing a
  bar Copisteria left empty added one bar and it was wrong (marimba-01 bar
  22, a note made up in a rest), so an empty staff takes nothing.

### What was put in

`two_engines.take_fuller_bars`, called by `read_with_two_engines` after the
comparison. A measure is replaced by Audiveris's when, on every staff of
the part, Audiveris holds every note of the file's bar and more on at least
one staff that was not empty; both state the same time, and the same clef
on any staff with notes; Audiveris's measure adds up; and none of its
readings differed on it, at least two having come back for the page
(`settled_bars`). The engines' bars are paired as the comparison pairs
them, and the notes are compared as written, so an unpitched bar is not
filled from a pitched one. Applied to the cached files it takes 57, 58, 21,
19 and 2 measures (+81, +70, +21, +19 and +2 notes): the third piano bar
of the table is in a system where Copisteria wrote a third staff, and
nothing is compared there.

- **It is listed.** The bar's `engines-differ` doubt stays, `resolved`
  "used the bar audiveris read", saying which notes were added and what
  Copisteria read. It has no suggestion, so the server does not offer "use
  the other engine's bar" on a bar that already is the other engine's. A
  `bar-length` doubt on the bar is marked resolved too.
- **Only the notes cross.** The first bar looked at (timpani-01 bar 2)
  came across with the piece's title as a direction and a lyric under a
  drum note — Audiveris's text. So `_dress` strips the taken measure of
  Audiveris's lyrics, directions and harmonies, and puts back what
  Copisteria wrote beside its notes: directions and harmonies at the time
  they stood at (`<offset>`), barlines, and lyrics, ties, slurs and other
  notations on the notes they were on — every one of its notes is in the
  taken bar, that being the rule. A note only Audiveris read keeps its
  articulations and loses any tie or slur, which would end nowhere.
- `decisions.take_bar` is split so the moving itself (`move_bar`) can be
  called with the bars already paired; a person's choice behaves as before,
  and still brings Audiveris's text with it.
- This is the first note `transcribe` changes on one engine's word against
  the other's, and it sits on the reading side of "set a thing to what the
  page prints": the notes are ones an engine read on the page, three times
  alike, and nothing is put in for a count.

Through the tools, readings reused, in copies (`work/percussion-anatomy`,
`work/roundtrip-anatomy`), the rule switched off for "before":

| | notes right | bars exact | wrong bars | flagged | wrong and flagged | wrong, not flagged |
|---|---|---|---|---|---|---|
| percussion clean | 16,693 → 16,774 (0.9175 → 0.9199) | 1857 → 1912 of 2475 | 432 → 377 | 765 = | 386 → 331 | 46 = |
| percussion photocopy | 16,714 → 16,784 (0.9191 → 0.9212) | 1852 → 1910 | 434 → 376 | 835 = | 393 → 335 | 41 → 41 |
| generated clean | 4,796 → 4,817 (0.995 → 0.997) | 1103 → 1124 of 1136 | 33 → 12 | 46 = | 33 → 12 | 0 = |
| generated photocopy | 4,792 → 4,811 (0.994 → 0.996) | 1100 → 1119 | 36 → 17 | 73 = | 36 → 17 | 0 = |
| real piano (the function on the cached files, not a run) | 4,911 → 4,913 | 571 → 573 of 788 | | | | |

Every taken bar was a listed bar already and stays one, so the list is as
long as it was (910 and 976 doubts on percussion, unchanged) and holds fewer
wrong bars: on the generated music two thirds and a half of what was wrong
is now right in the file. No piece lost a note. The one right bar made
wrong (timpani-06 bar 85, clean) is on the list like the rest.

The preview of timpani-01 with its ten taken bars was engraved and put
beside the engraving it was read from: the ten bars are the page's.

### Found and left alone

- **The rhythm rule** (last two rows of the table): Copisteria's bar does
  not add up, Audiveris's does under the same frame, and the two hold the
  same pitches in the same number. 19 measures over the five sets and all
  19 better, and it is worth as many notes on percussion as the rule put in.
  Not put in: ten of the sixteen percussion measures are one piece
  (timpani-06), the real paper has one, and it is the losing rule of
  2026-11-10 narrowed after looking at the same keys. It wants a set it was
  not found on — the OLiMPiC test split is untouched.
- **Rhythm-only differences where both add up** (+58, +50 on percussion,
  five bars worse on the photocopy, no case on piano): the same, weaker.
- A page whose readings found different bars is not held back as a whole;
  doing so cost one or two right bars and saved none.
- Bars Audiveris has and the file lacks are still not put in: the keys say
  nothing about them here (the file's missing bars hold no notes, snare-03
  apart, and Audiveris has no reading of snare-03).
- The remaining ceiling, about 400 notes on percussion and 165 on piano,
  is in bars where Audiveris changes something Copisteria wrote. No signal
  tried separates those: of bars both engines add up on with agreed
  readings, Audiveris is the better in two of three on percussion and one
  of two on piano.
- What no choice between these engines reaches: tuplets, a wrong length
  early in a bar, the two clef cases, the one-line staff. Those are
  Copisteria's to read, or a third reading's.
- `CLAUDE.md` still says "Nothing is swapped" and "Noteheads are the one
  exception"; it was not edited in this run.

## The fuller-bar rule on the real fleet (2026-11-12)

Eight cases from cache with `take_fuller_bars` in (`fleet/out/transcribe/two-fuller/`):
25 bars taken on the crooked scan, 1 on the photograph, none on the other
six. The crooked scan's are the bars the drum-notation section found
Copisteria dropping one sixteenth in (confirmed on the scan for bars 2, 7, 9
and the run from 30), so the rule lands where the page says it should — by
looking at a sample, not by a key. Each stays listed, marked resolved.

## Reading a page twice with Copisteria (2026-11-12)

The question: Copisteria writes the file from one reading of each page
(`deskew`). Does reading the page with it more than once help, the way three
Audiveris readings do? Measured against the keys, in copies of the cached
workdirs (`work/roundtrip-multi`, `work/percussion-multi`), every extra
reading its own whole-score file, one Copisteria run at a time. "Percussion"
below is 28 of the 45 pieces (kit, snare, timpani, vibraphone, xylophone;
kit-04 does not engrave), 11,754 notes; the other 17 were not read again.
Everything "offline" is a simulation on `notes.staves` (bars of the first
reading replaced by another reading's paired bar, scored by `notes.compare`);
everything "as shipped" is the tools run on the code, readings reused.

**How different the readings are.** Bars (per staff) whose notes differ from
the `deskew` reading, and each reading alone against the key:

| reading | generated, clean (6 cases, 632 bars) | generated, photocopy (6, 632) | percussion, clean (12 pieces, 487) | percussion, photocopy (12, 488) |
|---|---|---|---|---|
| `deskew-levels` | 0 of 496 (3 cases) | 12 (1.9 %) | — | 36 (7.4 %) |
| `deskew-x0.85` | 5 (0.8 %) | **0** | — | — |
| `deskew-fit30` | 10 (1.6 %) | **0** | — | — |
| `deskew-small` (x0.8) | 11 (1.7 %) | 7 (1.1 %) | 36 (7.4 %) | — |
| PDF rendered at 250 dpi | 18 (2.8 %) | (an image) | 33 (6.8 %) | — |
| `deskew-fit20` | 28 of 496 (5.6 %) | — | — | — |
| `--detector 2m` | 21 (3.3 %) | 24 (3.8 %) | 89 (18.3 %) | 86 (17.6 %) |
| any of them | 36 (5.7 %, without fit20/levels/x0.85) | 35 (5.5 %) | 117 (24 %) | 96 (20 %) |

Over all sixteen generated cases the small detector differs on 37 and 43 of
1,136 bars (3.3 %, 3.8 %); over the 28 percussion pieces on 336 of 1,357
(24.8 %) on both inputs. So there is something to vote on, but not from
resizing: Copisteria rescales every page itself, and on the photocopy a page
at x0.85 or at 30 px a staff reads as the page at its own size does (0 bars of
632; on the one page looked at, the same file byte for byte). What changes
its reading is a different rasterisation of the PDF, the grey levels of a
damaged page, a big enough reduction, and above all its other detector.
Alone, no reading is better than `deskew` by more than five notes on the six
generated cases (2,552 right; the others 2,546 to 2,557; `fit20` 1,836 of
1,901 against 1,887), and the small detector alone is worse on percussion
(10,591 and 10,491 right against 10,741 and 10,740). It is a second opinion,
never the reading to keep.

**The oracle**: per bar, the best of the readings by the key, against the one
reading used now.

| set | readings | notes right | wrong bars |
|---|---|---|---|
| generated clean, 6 cases | + fit30, x0.8, 250 dpi, 2m | 2,552 → 2,567 of 2,573 | 21 → 6 |
| generated photocopy, 6 | + levels, fit30, x0.8, x0.85, 2m | 2,553 → 2,568 | 20 → 5 |
| generated clean, 16 | + 2m | 4,796 → 4,820 of 4,831 | 33 → 11 |
| generated photocopy, 16 | + 2m | 4,792 → 4,817 | 36 → 14 |
| percussion clean, 12 | + 2m, 250 dpi, x0.8 | 4,469 → 4,519 of 4,628 (2m alone 4,513) | 70 → 39 |
| percussion photocopy, 12 | + 2m, levels | 4,445 → 4,517 | 78 → 39 |
| percussion clean, 28 | + 2m | 10,741 → 10,928 of 11,754 | 282 → 198 |
| percussion photocopy, 28 | + 2m | 10,740 → 10,910 | 284 → 195 |

The small detector carries most of it, so the rules below were measured with
that one extra reading on every set.

**Rules that use no key** (offline; bars changed, better / worse than the
first reading's bar):

| rule | generated clean, 16 | generated photocopy, 16 | percussion clean, 28 | percussion photocopy, 28 |
|---|---|---|---|---|
| (a) `combine`-style vote of the two readings (a bar that adds up may vote; main wins a tie) | +3 notes, 1 / 0 | +3, 1 / 0 | +17, 8 / 1 | +18, 7 / 2 |
| (a) with more readings, where read | 6 cases, four extra: +7, 7 / 0; two extra, six pairings: 3 / 0 to 7 / 1, one 5 / 2 | 6 cases, five extra: +0, nothing changed | 12 pieces, three extra: +2, 4 / 1 | 12 pieces, 2m + levels: +20, 10 / 1 |
| (c) take the second reading's bar where Audiveris's bar is exactly that | +24, 22 / 0 | +24, 21 / 0 | +84, 51 / 1 | +70, 49 / 2 |
| (c) with Audiveris's bar also the same in all its readings and adding up | +22, 20 / 0 | +17, 16 / 0 | +70, 40 / 1 | +58, 39 / 1 |
| today's other rule alone (`take_fuller_bars`) | +21 | +19 | +71 | +60 |
| that rule, then (c) where the second reading has no fewer notes | +31, wrong bars 33 → 4 | +32, 36 → 7 | +104, 282 → 218 | +88, 284 → 221 |

(a) is not taken up: with one extra reading it can only replace a first
reading that does not add up, it buys an eighth to a quarter of what (c)
does, and it got a bar worse on every percussion set — the same answer plain voting among
Audiveris readings gave. (c) is: of the bars it changed, 43 of 43 better on
generated music, 100 of 103 on percussion. The three worse are one kit bar on
both inputs (three whole notes; the small detector and Audiveris both missed
the cymbal), hence "not fewer notes", chosen after seeing it on the first
twelve pieces and then worse on none of the other sixteen clean; and on the
photocopy a vibraphone bar the key does not have at all. Asking more of
Audiveris's bar (settled, adds up) removed good bars and neither bad one.

**As a doubt** (b). Against the sidecars as handed over (before
`take_fuller_bars`), Copisteria's bar wrong = the truth:

| signal | generated clean (33 wrong) | generated photocopy (36) | percussion clean (282) | percussion photocopy (284) |
|---|---|---|---|---|
| engines-differ: caught / flagged | 33 / 45 | 36 / 73 | 248 / 390 | 249 / 414 |
| the two Copisteria readings differ | 23 / 37 | 23 / 43 | 197 / 336 | 194 / 336 |
| both | 23 / 26 (0.88) | 23 / 25 (0.92) | 190 / 226 (0.84) | 186 / 226 (0.82) |
| either | 33 / 56 | 36 / 91 | 255 / 500 | 257 / 524 |
| readings differ, no doubt of any kind on the bar | 0 / 11 | 0 / 18 | 5 / 104 | 5 / 103 |

Listing the bars only the second reading points at would send a person to
236 more bars to find 10 wrong ones: not listed. Dropping engines-differ bars
the second reading agrees on would lose 10, 13, 58 and 63 wrong bars: not
dropped. But among the bars the engines differ on it is the best order
measured so far (within-file AUC, a wrong bar above a right one; ties half):
differing bars first and confidence after, 0.83 / 0.77 on generated music
(50 and 115 pairs) against 0.57 / 0.38 for confidence alone, 0.73 / 0.78 on
percussion (2,065 and 2,313 pairs) against 0.63 / 0.61.

**What is done.** `CopisteriaRecognizer.second_opinion()` is the same engine
with `--detector 2m`. `two_engines.read_again` reads the pages with it when
the engines differ on at least one bar (own folder, `again/`), and then:

1. `second_reading_marks` puts `reread_differs` (true / false) on every
   engines-differ doubt on a bar, and a sentence in its detail where true.
   `review_order` (and `reviewOrder` in the app) show the differing ones
   first, then by confidence as before; a bar already taken is not moved up.
   No doubt is added or removed.
2. `take_second_readings`, after `take_fuller_bars`: a measure is replaced
   by the second reading's where, on every staff of the part, the two
   readings agree or the second is note for note Audiveris's bar (or the same
   lines written as drums by one and pitches by the other), has no fewer
   notes than the first, and stands under the same clef, key and time. The
   engines-differ doubt stays, resolved ("used copisteria's second reading"),
   saying what the first reading held and what was listed before.

As shipped (tools, readings reused; "before" is today's code without the
second reading):

| | notes right | bars exact | wrong bars | flagged | bars taken from the second reading |
|---|---|---|---|---|---|
| generated clean, 16 cases | 4,817 → 4,827 of 4,831 | 1,124 → 1,132 of 1,136 | 12 → 4 | 46 = | 8, all then exactly right |
| generated photocopy, 16 | 4,811 → 4,824 | 1,119 → 1,129 | 17 → 7 | 73 = | 10, all exactly right |
| percussion clean, 28 pieces | 10,812 → 10,845 of 11,754 | 1,119 → 1,137 | 236 → 218 | 409 = | 19, all better, 18 then exactly right |
| percussion photocopy, 28 | 10,800 → 10,828 | 1,119 → 1,134 | 236 → 221 | 431 = | 17: 16 better, 1 worse (the bar the key lacks) |

No case or piece lost a note, an exact bar or F1 on any of the four. The
order, on the files as written, among the engines-differ bars still open
(the taken ones are right and out of it): generated clean 0.25 → 0.25
(6 pairs: 16 open, 4 wrong, the 3 differing ones all right), generated
photocopy 0.56 → 0.69 (36 pairs), percussion clean 0.62 → 0.70 (1,712 pairs),
percussion photocopy 0.60 → 0.75 (1,871 pairs; of 346 open bars the second
reading differs on 165 and 128 of those are wrong, against 56 of the 181 it
agrees on).

**Real paper.** The 100 real piano systems with a key (`fleet/work/olimpic`,
read only; the second reading in `work/olimpic-multi`), each read once more
with the small detector and the shipped functions run offline on the cached
readings — the first reading there is the page as it came, not `deskew`. The
second reading differs on 236 of 840 bars (28 %) and alone is worse (4,592
notes right against 4,811 on the 97 systems Audiveris read). Notes right:
4,911 of 5,691 as read, 4,913 with `take_fuller_bars`, **4,919** with
`take_second_readings` after it: 6 bars taken on 6 systems, each one note
better, wrong bars 225 → 220, no system worse. The order among the 398
engines-differ bars still open: 0.70 by confidence alone, 0.78 with the
differing bars first (435 pairs); the second reading differs on 157 of them
and 114 of those are wrong, against 46 of the 229 it agrees on (12 are
unmarked; on six systems the second reading found other staves than the
first). So the order holds on real paper
and is the larger part of what the second reading buys there; the bars taken
are few and none was a loss.

**Cost**, on this machine's GPU with two other benchmark runs going: the
small detector 10 s a page (median of 135; 7 to 22), the usual one 20 s
(median of 115; 15 to 47), and about 10 s a page more for the rest of a
separate `transcribe` run (render, turn level, page numbers). So about 20 s a
page for the second reading (Audiveris, read three ways, is minutes a page by
this project's earlier measurements; not timed again here), and nothing where
the engines agree on every bar. One real piano
system: 7 s for the whole second run (median of 100; 6 to 12).

Not done, and why: more than one extra reading (under rule (c) the others
together added 1 to 5 notes to what the small detector gave on the sets where
they were read, for 30 s a page each); `levels` before Copisteria on a grey
page (alone 2,555 against 2,553 on six photocopied cases and 4,452 against
4,445 on twelve percussion pieces, wrong bars 17 against 20 and 78 against 78
— worth a run of its own, it changes the main reading); the 17 percussion pieces not read again; the
fleet, which has no key. The generated and engraved figures are a ceiling;
the piano systems are one kind of real paper, read from cached crops.

Deployed 2026-11-12 with the owner's OK: image `a5e1eac7b711`, `sheeets-smoke`
510 passed, stack 60 redeployed with its Env kept, health OK, served bundle
`index-D8jpAgNp.js` (the one built here). In it: the hand-over when
Copisteria's parts come apart, rests compared as blocks, dropped edge bars
named, the clef note, the fuller-bar rule, Copisteria's second reading.

**All 45 percussion pieces with the second reading (2026-11-12, after the
deploy).** Notes right, of 18,319: clean 16,693 at the start of the day →
16,774 with the fuller bar → 16,798 with the second reading (0.921, bars
1938/2475); photocopy 16,714 → 16,784 → 16,836 (0.924, 1939/2475). (Per-instrument figures not compared with the earlier run.)
On the fleet (`two-twice`, no key, so counts only): the
second reading's bar was taken once (on one percussion part), the
fuller-bar rule still gives its 25 bars on the crooked scan, and second-reading
marks appear on three cases (8 on the timpani part, 3 on the crooked scan, 2
on that percussion part); the other five are unchanged.

## The frame: time, clefs, tuplets and the main reading (2026-11-12)

The wrong notes left on the percussion benchmark were sorted by cause, and
the large causes are not notes: a clef, a time signature, a tuplet. Each was
looked for in what Copisteria leaves beside its file (`.reading.json`: the
tokens of every bar with the detector's class and confidence), counted
against the answer keys, and only what was right every time is applied
(`frame.py`, called from `two_engines.set_frame` before the engines are
compared). Everything below was measured on 43 engraved percussion pieces
(18,319 notes; clean and simulated photocopy), the 16 generated cases
(4,831), and 100 real piano systems read from cached crops (5,691), unless
it says otherwise. The engraved and generated figures are a ceiling.

**How it was measured.** Two ways, and they are kept apart below. *Offline*:
the shipped functions in the shipped order on the cached readings of all
three engines' passes, minutes for every set. *The tools*: `percussion.py
--two` and `roundtrip.py --two` on my own copies of the work folders
(`work/percussion-frame`, `work/roundtrip-frame`), before and after, from a
snapshot of the code taken while another change (bar-repeat signs) was being
made in the same files, so that the two columns differ by this change only.
The before column is that snapshot with `set_frame` switched off.

### Time: the writer chooses a metre, the reader saw one

Copisteria's writer settles the metre a page opens in by how well the bars
fit, then fits each bar to it with `<forward>` gaps or by making a tuplet. A
piece printed in 7/8, the signature seen by the detector on both staves at
0.9 and more, came back as 4/4 with a gap in 18 of 19 bars; `metre_doubts`
did run on the file and saw nothing, because every bar had been stretched to
add up.

The signal is the detector's own time-signature token (`meterSig_N_D`) at
the head of a bar, on every staff of the system. Survey of bars where the
page's token and the file's time in force differ: the page was the key's in
72 bars clean and 66 photocopied, the file's in 0. On the generated set all
608 tokens agree with the file. What is applied:

- the file is set to the page's time from that bar until the page prints
  another; where the two are of different lengths, more than half of the
  bars with notes must add up to the printed metre once the gaps are out,
  and those bars are closed up, each voice separately;
- a token in an empty bar followed by the same token at the next bar is the
  announcement at the end of a line, not a change;
- a page whose reading does not line up with the file changes nothing.

Time signatures changed: 5 clean, 4 photocopied (one piece 4/4 to 7/8, one
2/2 to 4/4, one 6/8 to 3/4 where the page prints 3/4 and the lengths are the
same). Bars with gaps taken out, against the key: 34 better, 2 the same, 0
worse.

### A tuplet nothing prints

The same fitting makes triplets of plain notes. Where the file has a tuplet,
no tuplet number or bracket was detected in the bar at any confidence, and
the notes at their printed values with no gap fill the bar exactly, they are
written plain: 13 bars (7 clean, 5 photocopied, 1 piano), 13 better.

The rest of the tuplet loss is not a frame and was left. Tuplet bars that
are wrong on the clean set, by cause: 31 bars (118 notes) where fewer notes
were read than printed; 18 (128) with the right count and another ratio; 7
(61) with more notes; 4 (59) and 4 (12) of other kinds. Whether a tuplet
number was seen does not say whether the file's tuplet is right: where the
key has a tuplet, the file has one and a number was seen, 64 bars are right
and 61 wrong. One rule was right every time and is too small to ship: equal
notes under k seen numerals, written as k equal groups (4 bars clean, 2
photocopied, 6 of 6 right, two pieces).

### Clefs

*A change of clef in the line that the file does not have* (two xylophone
pieces, 28 notes each). The detector saw it. A clef token at 0.5 or more
before a bar's first note (the last such, where there are two) or after its
last note (then it is for the next bar) that is not the clef the file has
the staff under: 15 sightings on percussion, 2 on piano, 1 on the quartet
pages, and every one is the key's clef. The clef is set and the notes of the
staff are moved to the same places on the staff under it, to the next clef
seen; a note takes the key signature of its new line and keeps a printed
accidental. Not touched: percussion clefs, a clef between the notes of a
bar, a sighting in an empty bar, a bar where the file itself changes clef.
Bars moved: 10 clean, 10 photocopied, 4 piano, all better, none worse.

*A clef with a 15 read as one with an 8* (one glockenspiel piece, 116 notes
an octave low). The detector calls the printed 15 `clef_G2_8a` at 0.93 to
0.98, clean and photocopied: nothing the reader saw contradicts the file, so
nothing is changed. Every staff under a clef with an octave figure is listed
once (`octave-clef`, unresolved). Counting the digit blobs over the clef in
the image was tried on that one piece and not validated on anything else.

*Notes octaves out under an octave line* (one marimba piece, 101 notes).
Left. The `octave_8a`/`octave_8b` tokens are there at 0.14 to 0.61 and the
direction is not reliable; bars with such a token are wrong 13 times and
right 6 clean, 12 and 9 photocopied, and it is one piece.

### What setting the frame did to the second reading, and two rules rejected

Setting both Copisteria readings to the printed 3/4 on the marimba piece let
`take_second_readings` into bars it had never taken. As written, the first
reading had 48 bars under an unprinted 6/8 and the second 26 (photocopy);
the 22 between stood under different stated times. With both at 3/4 twelve
of them were taken: bars under the octave line, which the first reading had
applied and the small detector and Audiveris had not. 891 notes right to
858.

- *Refuse a second reading that is the first's notes in other octaves.*
  Rejected. Alone: clean 16,798 to 16,819, photocopy 16,833 to 16,822; with
  the frame one photocopied piece 267 to 252, where the first reading's
  octave line was the mistake. Bars of that kind where the second reading is
  Audiveris's: the first reading right in 6 clean and 10 photocopied, the
  second in 1 and 3, and in every one the first has an octave line and the
  second none, so the line does not tell them apart.
- *Leave every bar whose time signature the frame changed.* Rejected: the
  same piece 857 to 870 clean but bars exactly right 155 to 151, and 891 to
  884 photocopied; second readings taken 47 to 21. Most of those bars were
  being taken rightly before.
- *Leave the bars the two readings wrote under different times*
  (`timed_apart`, from the two files as written). Shipped. It keeps out
  exactly the bars that were kept out before, and no piece of any set holds
  a note fewer than before.

### The figures

Offline, the whole chain (frame, compare, fuller bars, second readings),
before and after:

| set | notes right | bars exactly right | wrong bars | engines differ | pieces worse |
|---|---|---|---|---|---|
| percussion, clean (18,319) | 16,798 → 17,071 | 1,938 → 1,989 | 351 → 300 | 553 → 529 | 0 |
| percussion, photocopy | 16,833 → 17,086 | 1,937 → 1,983 | 349 → 303 | 607 → 604 | 0 |
| generated, clean (4,831) | 4,827 → 4,827 | 1,132 → 1,132 | 4 → 4 | 45 → 45 | 0 |
| generated, photocopy | 4,824 → 4,824 | 1,129 → 1,129 | 7 → 7 | 73 → 73 | 0 |
| 100 piano systems (5,691) | 4,919 → 4,930 | 578 → 582 | 220 → 216 | 409 → 408 | 0 |

Pieces changed, notes right (clean; photocopy): bass-drum-02 980 → 1,045;
1,000 → 1,059 (gaps); marimba-03 870 → 1,015; 874 → 1,008 (7/8);
marimba-04 79 → 82 (clean only); timpani-05 86 → 90; 87 → 91; xylophone-02
363 → 391 both; xylophone-05 332 → 360; 330 → 358 (clefs). One piano system
21 → 32 (a clef).

Through the tools (`percussion.py --two`, `roundtrip.py --two`, cached
readings, the snapshot with `set_frame` off and on). They agree with the
offline figures to the note on three sets and within three notes on the
fourth (16,836 against 16,833 before):

| set | notes right | bars exactly right | wrong bars | of them flagged | doubts |
|---|---|---|---|---|---|
| percussion, clean | 16,798 → 17,071 (0.921 → 0.936) | 1,938 → 1,989 of 2,475 | 351 → 300 | 305 → 258 | 910 → 915 |
| percussion, photocopy | 16,836 → 17,089 (0.924 → 0.938) | 1,939 → 1,985 | 347 → 301 | 310 → 267 | 990 → 1,017 |
| generated, clean | 4,827 → 4,827 | 1,132 → 1,132 of 1,136 | 4 → 4 | 4 → 4 | 46 → 46 flagged |
| generated, photocopy | 4,824 → 4,824 | 1,129 → 1,129 | 7 → 7 | 7 → 7 | 73 → 73 flagged |

No piece of either percussion run has a note or an exact bar fewer. By
family, notes right, clean then photocopy: bass drum 1,931 → 1,996 and 1,954
→ 2,013; marimba 3,210 → 3,358 and 3,249 → 3,383; timpani 2,146 → 2,150 and
2,143 → 2,147; xylophone 1,448 → 1,504 and 1,442 → 1,498; the other families
unchanged. Two of the 45 pieces fail in the tool before and after (one in
the engraving of its key, one Audiveris reads no page of). The piano systems
have no tool; their figures are the offline ones.

On the real fleet nothing changes: a dry run of the frame over the cached
Copisteria readings of eight cases found 11 of 22 pages whose reading lines
up with the file and no sighting that contradicts it. That is a count of
changes, not an accuracy; the fleet has no key.

Looked at beside the page: the previews of the 7/8 piece and of one
xylophone piece. The clef changes are where the page has them. Two things
seen there that are older than this change: once a time signature is hidden
(`\omit Staff.TimeSignature`) later printed ones are not drawn either, and
the 7/8 piece's preview has LilyPond bar-check failures before and after (10
both; its internal errors went from 3 to 6).

### The main reading: `deskew-levels` against `deskew`

Copisteria alone, one reading of each piece prepared each way, against the
keys (`levels` divides the lighting out and stretches the greys; the earlier
note measured it on 6 and 12 pieces):

| set | `deskew` | `deskew-levels` | pieces better | worse |
|---|---|---|---|---|
| generated, clean (16) | 4,796 | 4,796 | 0 | 0 |
| generated, photocopy (16) | 4,792 | 4,795 | 3 | 3 |
| percussion, clean (43) | 16,693 | 16,693 | 0 | 0 |
| percussion, photocopy (42) | 16,714 | 16,686 | 14 | 14 |

Not adopted. On clean pages every piece comes back with the same count; on
the photocopies it moves as many pieces down as up, by 1 to 17 notes each
(the largest loss 1,000 to 983, the largest gain 192 to 200), bars exactly
right 1,100 to 1,101 generated and 1,852 to 1,844 percussion. The rule was
to take it only if it lost nowhere, and it loses on 17 pieces. One
photocopied snare piece is read by neither (no page with `levels`, 3 notes
of 113 and none right without) and is left out of the percussion row. What
the table does say is what `Reading a page twice` found for the small
detector: two preparations make different mistakes, so the levelled reading
could be measured as a third witness for the review order. That was not
done here.

### Left

- The glockenspiel's 15 and the marimba's octave line, above.
- 24% of the notes in tuplet bars are still lost; the causes are in the
  table of wrong tuplet bars above and the largest is notes not read.
- An octave guard on second readings would give 21 notes on clean pages of
  one piece and costs 15 on another: there is no sign in either reading that
  says which octave is the page's.
- Stale `pageNNN.reading.json` files from before the deskew step tie on
  modification time with `pageNNN-deskew.reading.json` in caches copied from
  older runs, and `page_file` can pick the wrong one. 558 were removed from
  my copies only; the shared caches were not touched.

## Bar-repeat signs (2026-11-12)

The sign that means "the bar before again" (`%`), its two-bar form and the
slashes that repeat a beat are everywhere in real percussion and drum-kit
parts, and no benchmark piece printed one.  `tools/repeats.py` now does.

**The cases.**  Nine, generated from seeds and written straight to LilyPond
(`\repeat percent`; `musicxml2ly` does not read MusicXML's `<measure-repeat>`),
40 bars and one page each: three staves (a five-line percussion staff with one
voice, a drum-kit staff with two, a treble staff) times three layouts --
`-percent` (one-bar signs inside a line), `-edges` (one-bar signs as the last
and first bar of a line) and `-other` (five lines of two-bar signs, five of
beat repeats in five shapes).  Per input: 63 one-bar signs (36 inside a line,
15 ending one, 12 opening one), 21 two-bar signs and 30 bars with a beat
repeat.  **The key holds the notes the signs stand for, written out**, because
`notes.compare` scores notes; which bars print a sign is kept beside it
(`signs.json`, and `<measure-repeat>` in the key) and scored separately, per
sign.  Unpitched cases are scored by place, as `tools/percussion.py` does.
They are a set of their own (`work/repeats`), in no total of the sixteen or
of the percussion pieces.  A ceiling like the others: one engraver, one shape
of sign, simulated damage -- and the real photograph below reads differently.
(The first run scored against a key with two drums on the wrong lines --
LilyPond puts `hh` in the top space and `tomh` on the top line -- and its
figures were thrown away; every figure here is from the corrected key.)

**What each engine does**, its own file, before anything here changed.
"kept" is Copisteria's reading keeping a sign its detector reported (`mRpt`,
`multiRpt`); the bar is then the last bar it wrote anything in, again.

| kind (per input) | Copisteria, clean | Copisteria, photocopy | Audiveris, clean | Audiveris, photocopy |
|---|---|---|---|---|
| one-bar, opening a line (12) | 12 kept (detector 0.99-1.0) | 12 kept | 12 marked `<measure-repeat>` and written out | 11 marked, 12 written out |
| one-bar, inside a line (36) | 15 kept (0.51-0.69), 1 seen at 0.51 and set aside, 18 not seen at any confidence -> an empty bar, 2 not in the file | 14 kept (0.50-0.70), 21 not seen -> empty, 1 not in the file | 36 marked | 36 marked |
| one-bar, ending a line (15) | 5 kept (0.53-0.86); 10 not seen, **and the bar is not in the file** | 4 kept; 11 not in the file | 15 marked | 13 marked, 1 bar missing |
| two-bar (21) | 14 kept as `multiRpt` (0.80-0.96): **one bar written where the page has two, holding the one bar before**; where not seen, two empty bars or bars lost | 15 kept (0.72-0.94), the same | 21 marked (`slashes="2"`), both bars written out, 41 of 42 bars right | the same, 41 of 42 |
| beat repeat (30 bars) | no class for it: 30 of 30 bars wrong (the printed beat only); a slash is reported as `mRpt` and kept in 16 bars | 30 wrong, 15 kept | 30 of 30 wrong, none marked | the same |

- Copisteria's detector is weak on this engraver's sign inside a line (15 of
  36 kept, clean) and nearly certain of the same sign after a clef.  It
  reported **no repeat sign at any confidence on the 314 pages of the two
  existing sets**, which print none: a box is evidence even when faint.
- Its front end counts a sign as music only at 0.4 or above
  (`front._segment`), so a line that ends in a sign it did not see loses the
  bar: 10 and 11 of 15.  That is the edge drop of "Why Copisteria writes fewer
  bars than the page", with a sign in it.
- Its bars written out from a kept one-bar sign (`repeat_signs.written_out`):
  33 clean and 31 photocopy.  **62 of the 64 are bars the page prints as a
  one-bar sign**; the other two are one beat-repeat bar on both inputs
  (LilyPond's sign for a beat of mixed rhythm is a small `%`).  55 of the 62
  are note for note the key's bar; the 7 that are not repeat a bar that was
  itself read wrong.  The sign is right; the bar is as right as the bar
  before.
- **Audiveris reads the sign on a clean engraving** -- it marks the bar and
  writes the bar before out, two-bar signs included -- which nobody knew,
  because **on the eight real fleet scans it marks none** (0 `measure-repeat`
  in every file) and writes a sign as an empty bar.  So on engraved pages the
  engines *agree* on a bar Copisteria wrote out, and "the engines differ" on
  a written-out bar is a real-paper matter only.
- Empty bars in Copisteria's file (a measure holding only `<forward>`) where
  Audiveris marked a one-bar sign: 19 clean, 21 photocopy, **all 40 printed
  as a one-bar sign**; Copisteria's own bar before is the key's bar in 38 (the
  2 repeat a bar read wrong).
- A beat repeat is wrong in both engines and they often agree on it: 17
  (clean) and 18 (photocopy) of the 30 bars had no doubt at all.

**What was put in** (`repeat_signs.py`, wired in `read_with_two_engines`;
`witness.py`, `missing_bars.py`):

a. *The comparison.*  A bar Copisteria wrote out from a kept one-bar sign,
   where Audiveris has an empty bar or none, is not listed as one the engines
   differ on (`forgive`); one `repeat-signs` doubt per page and staff, at the
   first of them, names them all and says a sign is right only if the bar it
   repeats is.  Un-listed rather than kept, on the 62 of 64 above.  Where
   Audiveris read notes in the bar the doubt stays and says a sign was seen.
   **The benchmark cannot measure the un-listing itself**: Audiveris never
   leaves a sign empty there, so no doubt was dropped on any of the eighteen
   runs; it is measured on the photograph below.  `witness` no longer lists
   such a bar as "written and not read" either (47 and 45 `detections-differ`
   doubts on the nine cases, every one of them on a bar holding a kept
   sign and no note read; 8 on the photograph).
b. *The silent case.*  (i) An empty bar where Audiveris read a one-bar sign
   is **filled with Copisteria's own bar before** and listed
   (`repeat-sign-unread`, resolved): the 40 of 40 above, and all 40 are the
   key's bar in the finished file.  Not Audiveris's notes, and not under its
   two-bar sign.  (ii) An empty bar with no such
   witness is a doubt at the bar with "repeat the previous bar (bar N): ..."
   as the candidate and a whole-bar rest as the other -- where Copisteria's
   detector saw a sign and its reading set it aside, or the page has a sign
   somewhere and the bar follows music.  Not applied: the engraved cases
   leave 19 such doubts open over both inputs, 18 of them under a two-bar
   sign Audiveris read (the doubt says so: the bar before is the wrong bar
   for it) and one on a bar the key does not have, so nothing there measures
   the candidate; the photograph does, below.  And the 28 empty bars of the
   percussion pieces, clean, are all rests the detector missed, none wrong,
   on pages with no sign -- so a page with no sign seen says nothing.
c. *The edge drop.*  `missing_bars` now says of a dropped bar "a bar-repeat
   sign, which copisteria's detector saw faintly (mRpt 0.31): bar N again"
   where a sign under 0.4 is in it, and on a page where signs were seen names
   the sign first of the four possibilities and says how many were seen.
   The bar is not put in.  On the engraved cases the dropped signs have no
   box at any confidence, so it is the second wording that speaks there.
d. *The file.*  Bars written out from a sign (and the filled ones) carry
   `<measure-style><measure-repeat type="start">1</measure-repeat>`, the run
   closed with a `stop` on the bar after it, notes left in place
   (`repeat_signs.mark`; one-staff parts only).  Verovio draws the sign in
   those bars and keeps a `data-n` per measure (8 marked, 8 drawn, 99
   measures on the photograph; counted in the SVG, the picture not looked
   at); **a start with no stop made it draw every bar to the end of the
   piece as a sign** (78 for 10).  `musicxml2ly` ignores the mark and the
   preview engraves the notes, with the same complaints as without it.
   A marked bar is not marked if it was itself replaced by a later rule, and
   one whose bar before was replaced afterwards is a doubt, not rewritten
   (that never happened in eighteen runs, so nothing measures it).

Two more doubts the measurements asked for: `two-bar-repeat` at a bar where
a two-bar sign was kept ("the file is a bar short and this bar holds only
the second of them", candidate "replace this bar with bars X and Y again"),
and `repeat-sign-in-notes` where a one-bar sign was kept in a bar holding
other notes -- which on these cases is a beat repeat.  Against the key: 29
of the 30 `two-bar-repeat` doubts are on a two-bar sign (one on a beat
repeat), and 28 of the 29 `repeat-sign-in-notes` on a beat-repeat bar (one on
a bar the key does not have), every one a wrong bar.

**The nine cases through the tool**, readings reused, "before" the code as it
stood when the day's work began (a copy of `src/sheeets`):

| | notes right of 2,713 | bars exact of 360 | wrong bars | flagged | wrong and flagged | wrong, not flagged | doubts |
|---|---|---|---|---|---|---|---|
| clean | 2,120 -> 2,240 | 276 -> 290 | 55 -> 41 | 115 -> 105 | 38 -> 38 | 17 -> 3 | 191 -> 194 |
| photocopy | 2,086 -> 2,256 | 273 -> 292 | 56 -> 37 | 122 -> 116 | 38 -> 32 | 18 -> 5 | 205 -> 206 |

"Wrong and flagged" falls on the photocopy because 19 wrong bars became
right; no case has more unflagged wrong bars than before and none lost a
note.  The three `-percent` cases read every note on both inputs (the kit
442 of 442 from 364 and 340).  What is left: bars missing at a line's end (4
or 5 a case in `-edges`), the two-bar sign (a bar short for each) and the
beat repeat (30 of 30 wrong, now 27 and 25 of them listed).  One beat-repeat
bar on each input is marked as a bar-repeat sign in the file, wrongly; it is
in the page's list.

**The existing sets**, in copies (`work/roundtrip-rpt`, `work/percussion-rpt`):
identical before and after, piece by piece and case by case, in notes right,
bars exact, wrong bars, flagged, wrong-and-flagged and doubts.  No page of
either set has a repeat-sign box or token, so the new code does not run on
them; the runs say that nothing else moved.

| | notes right | bars exact | wrong bars | flagged | wrong and flagged | doubts |
|---|---|---|---|---|---|---|
| generated clean, 16 | 4,827 of 4,831 | 1,132 of 1,136 | 4 | 46 | 4 | 81 |
| generated photocopy, 16 | 4,824 | 1,129 | 7 | 73 | 7 | 112 |
| percussion clean, 43 of 45 read | 17,071 of 18,319 | 1,989 of 2,475 | 300 | 774 | 258 | 915 |
| percussion photocopy, 43 of 45 | 17,057 | 1,979 | 307 | 840 | 271 | 1,010 |

(The generated "before" ran on the code as it stood at the start; the
percussion "before" and the generated photocopy one ran an hour in, with
the first of these changes already in the tree, and the other work going
on in `two_engines.py` the same evening is in both columns.  The percussion
copy was three second readings short on the photocopy, which the "before"
run read; "after" reused them.)

**The photograph** (`fleet/out/transcribe/two-repeats/`, from a scratch copy
of the cache; "before" the same copy of the code).  The page prints 15
one-bar signs, counted on the scan.  Copisteria kept 8 and wrote them out;
it has no box at all for the other 7, which both engines wrote as empty bars.

| | before | after |
|---|---|---|
| engines-differ | 66 | 59: the 7 written-out bars Audiveris left empty are gone; the eighth (bar 48, where Audiveris read a note) stays and says a sign was seen |
| detections-differ | 8, all on the 8 written-out bars | 0 |
| repeat-signs | | 1, naming bars 10, 17, 18, 25, 26, 40, 48, 50, all marked in the file |
| repeat-sign-unread | | 10: bars 11, 12, 19, 27, 42, 44, 49 are the seven signs nothing saw; 13, 28 and 75 are two-bar rests written as one empty bar |
| doubts / bars to check | 77 / 66 of 99 | 73 / 69 of 99 |

Every one of the fifteen signs is now either marked or listed with the bar
to repeat, and the three other bars listed are wrong in the file too.
Checked on the scan line by line (lines 1-4 and 6).  No note of the file
changed: Audiveris marks no sign on this page, so nothing was filled.  Two
other fleet cases were run for their detections (`multiRpt` on both): one is
written by Audiveris, where none of this applies, and the other came out
doubt for doubt as before.

**Found and left alone.**
- A bar dropped at a line's end where Audiveris has the bar, marked as a
  sign (it has all 15 line-ending signs clean and 14 of 15 photocopied, 28
  of the 29 marked): putting it in is putting a bar in, and it moves every
  number after it.  Listed twice now (missing-bars, and "audiveris has 1 bar just after
  this one"), not done.
- The two-bar sign: Audiveris reads both bars right (41 of 42) where
  Copisteria has one bar or two empty ones.  Taking two bars for one is not
  a bar swap; it is a suggestion.
- Beat repeats: neither engine writes them and Copisteria's detector has no
  class.  `<slash>` in the file was not attempted.
- On real paper the detector misses about half the signs (7 of 15 on the
  one page looked at).  The empty-bar doubt finds them only beside a sign
  it did see; a page of signs with none seen says nothing.
- The engraved one-bar sign inside a line is seen far less (0.5-0.7) than
  the same glyph after a clef (0.99): the figures above are this engraver's.
- "engines agree" still counts a forgiven bar as differing.
- A person who replaces the bar before a marked bar in the editor leaves
  the old notes under the mark.

**The combined code on the live tree, and a second deploy (2026-11-12, late).**
With the frame and the repeat signs both in: suite 580, vitest 28. Through the
tools on `work/roundtrip-multi` and `work/percussion-multi`: generated clean
4,827 of 4,831 and photocopy 4,824 (both unchanged), percussion clean 17,071
of 18,319 (1989/2475 bars). Percussion photocopy came out 17,057, not the
17,089 measured on the frame's own copy: on two pieces (a timpani and a
xylophone piece) the frame made no change, because the cache held an
un-deskewed `pageNNN.reading.json` from an older run beside the `-deskew` one
and `page_file` took it — on one piece on a tied timestamp (now the prepared
page wins a tie; test in `test_recognize.py`), on the other the stale file was
simply newer. A cache artefact of copied folders, not a reading difference; the
stale files were removed from the two `-multi` copies and the run repeated
(558 files removed by the same rule on the frame's copy; after it: 17,089, 1985/2475, as measured there). Deployed: image `096ec74ee64e`, `sheeets-smoke`
580 passed, stack 60 healthy, bundle `index-Doe-VPVD.js`.

**The fleet on the deployed code** (`fleet/out/transcribe/two-frame`,
2026-11-13, no key, counts only). Seven of the eight cases come out doubt for
doubt as in `two-twice`: the frame made no change on real paper, as its dry
run said. The photograph is the one that moves, through the repeat signs:
77 doubts → 73, `engines-differ` 66 → 59, `detections-differ` 8 → 0, one
`repeat-signs` note and 10 `repeat-sign-unread`. What is left is the same as
before: 470 differing bars on the stacked parts, 78 on the photocopy of a photocopy and 64 on the drum kit
— reading differences, and nothing here can say which engine is right.

## Wrong bars by cause, dropped bars put in, and a rhythm two readers doubt (2026-11-13)

Three things, in the order they were done: every wrong bar of the finished
file put to one cause; the bars Copisteria drops from a line, put in from
Audiveris where the page's own barlines show them; and one more bar taken
from Audiveris, for its rhythm.  Sets as before: 43 engraved percussion
pieces (18,319 notes; clean and simulated photocopy), the 16 generated cases
(4,831), the nine repeat-sign cases (2,713) and 100 real piano systems read
from cached crops (5,691).  The engraved and generated figures are a ceiling;
the piano systems are one kind of real paper; the fleet has no key.

**How it was measured.**  Two ways, kept apart below.  *The tools*
(`percussion.py --two`, `roundtrip.py --two`, `repeats.py`) on my own copies
of the caches (`work/percussion-next`, `work/roundtrip-next`,
`work/repeats-next`), before and after.  The "before" runs gave the figures
the last section ends on, to the note: 17,071 and 17,089, 4,827 and 4,824,
2,240 and 2,256 (the photocopied percussion lists 1,014 doubts, where the
frame's own table says 1,017).  *From cache*: the live `read_with_two_engines`
with `transcribe` replaced by a loader of the readings each run left
(`first/`, `second/`, `again/`), so the whole shipped chain runs in seconds a
piece and no engine starts; outputs go to a scratch folder.  It gives the
tools' "before" figures to the note on all six runs and the 4,930 of the
piano systems, which have no tool (their readings were copied out of
`fleet/work/olimpic` and `work/olimpic-multi` to a scratch folder, no image
and no key with them).  Everything "offline" below is that; rules were
measured on the shared `-multi` caches, read only.

### Every wrong bar, by cause

A wrong bar is one staff's bar where file and key differ (`notes.compare`).
Each is put to the first cause it fits, in the order of the table; "notes
lost" are the key's notes not in the file and add up to the set's whole loss.
"Flagged" is any doubt on the bar, "open" one not marked resolved.  Audiveris
(its voted file) and Copisteria's second reading (framed as the chain frames
it) are each aligned with the key on their own, so "exact" is that reading
holding the key's bar note for note.  The files are the ones the code of
2026-11-12 writes.

Percussion, clean: 17,071 of 18,319 right, 1,248 lost; 1,989 of 2,475 bars
exact; 189 bars of the key that hold no note are not in the file.

| cause | bars | notes lost | extra notes | flagged | open | Audiveris exact | second reading exact | either |
|---|---|---|---|---|---|---|---|---|
| bar not in the file | 14 | 131 | 0 | 0 | 0 | 0 | 0 | 0 |
| bar the key does not have | 17 | 0 | 105 | 16 | 16 | | | |
| bar in the file with no note in it | 3 | 15 | 0 | 0 | 0 | 0 | 0 | 0 |
| notes in a bar the key has empty | 2 | 0 | 7 | 0 | 0 | 0 | 0 | 0 |
| notes missing, the rest right | 33 | 55 | 0 | 20 | 19 | 4 | 7 | 11 |
| extra notes, the rest right | 2 | 0 | 2 | 2 | 1 | 0 | 1 | 1 |
| pitch: the whole bar an octave or more out | 47 | 239 | 239 | 44 | 30 | 0 | 3 | 3 |
| pitch: accidentals only | 31 | 38 | 38 | 31 | 31 | 22 | 9 | 27 |
| pitch only, rhythm right | 1 | 3 | 3 | 0 | 0 | 0 | 0 | 0 |
| tuplet in the bar, rhythm wrong | 63 | 475 | 463 | 60 | 60 | 9 | 6 | 15 |
| rhythm only, the same pitches | 81 | 166 | 166 | 67 | 67 | 32 | 12 | 44 |
| fewer notes read, and others wrong | 16 | 96 | 34 | 14 | 14 | 1 | 4 | 5 |
| more notes read, and others wrong | 2 | 12 | 14 | 2 | 2 | 0 | 0 | 0 |
| the same count, pitch and rhythm both wrong | 2 | 18 | 18 | 2 | 2 | 0 | 0 | 0 |
| **all** | 314 | 1,248 | 1,089 | 258 | 242 | 68 | 42 | 106 |

Percussion, photocopy: 17,089 right, 1,230 lost; 1,985 bars exact; 191 empty
bars of the key not in the file.

| cause | bars | notes lost | extra notes | flagged | open | Audiveris exact | second reading exact | either |
|---|---|---|---|---|---|---|---|---|
| bar not in the file | 14 | 131 | 0 | 0 | 0 | 0 | 0 | 0 |
| bar the key does not have | 16 | 0 | 85 | 13 | 11 | | | |
| bar in the file with no note in it | 3 | 15 | 0 | 0 | 0 | 0 | 0 | 0 |
| notes in a bar the key has empty | 1 | 0 | 3 | 1 | 1 | 0 | 1 | 1 |
| notes missing, the rest right | 42 | 75 | 0 | 34 | 33 | 6 | 15 | 21 |
| pitch: the whole bar an octave or more out | 37 | 192 | 192 | 34 | 31 | 1 | 4 | 4 |
| pitch: accidentals only | 33 | 39 | 39 | 32 | 32 | 19 | 11 | 27 |
| pitch only, rhythm right | 1 | 5 | 5 | 1 | 1 | 0 | 0 | 0 |
| tuplet in the bar, rhythm wrong | 63 | 477 | 460 | 63 | 63 | 14 | 4 | 18 |
| rhythm only, the same pitches | 77 | 161 | 161 | 63 | 63 | 32 | 16 | 48 |
| fewer notes read, and others wrong | 20 | 84 | 37 | 18 | 18 | 6 | 6 | 10 |
| more notes read, and others wrong | 5 | 36 | 42 | 5 | 5 | 0 | 0 | 0 |
| the same count, pitch and rhythm both wrong | 3 | 15 | 15 | 3 | 3 | 0 | 0 | 0 |
| **all** | 315 | 1,230 | 1,039 | 267 | 261 | 78 | 57 | 129 |

The 100 real piano systems: 4,930 of 5,691 right, 761 lost; 582 of 788 bars
exact.

| cause | bars | notes lost | extra notes | flagged | open | Audiveris exact | second reading exact | either |
|---|---|---|---|---|---|---|---|---|
| bar not in the file | 2 | 11 | 0 | 0 | 0 | 1 | 0 | 1 |
| bar the key does not have | 12 | 0 | 30 | 9 | 9 | | | |
| bar in the file with no note in it | 3 | 14 | 0 | 1 | 1 | 1 | 0 | 1 |
| notes in a bar the key has empty | 1 | 0 | 1 | 1 | 1 | 0 | 1 | 1 |
| notes missing, the rest right | 39 | 98 | 0 | 25 | 25 | 11 | 8 | 18 |
| extra notes, the rest right | 30 | 0 | 45 | 25 | 25 | 10 | 1 | 10 |
| pitch: the whole bar moved (a clef) | 3 | 16 | 16 | 2 | 2 | 0 | 0 | 0 |
| pitch, under a clef that is not the key's | 11 | 28 | 28 | 10 | 10 | 0 | 0 | 0 |
| pitch: accidentals only | 15 | 23 | 23 | 12 | 12 | 5 | 1 | 6 |
| pitch only, rhythm right | 11 | 25 | 25 | 9 | 9 | 3 | 3 | 6 |
| under a time signature that is not the key's | 4 | 7 | 7 | 0 | 0 | 0 | 3 | 3 |
| tuplet in the bar, rhythm wrong | 34 | 380 | 365 | 29 | 29 | 2 | 7 | 8 |
| rhythm only, the same pitches | 21 | 33 | 33 | 18 | 17 | 1 | 7 | 8 |
| fewer notes read, and others wrong | 15 | 80 | 35 | 9 | 9 | 3 | 1 | 4 |
| more notes read, and others wrong | 9 | 21 | 43 | 9 | 9 | 2 | 0 | 2 |
| the same count, pitch and rhythm both wrong | 8 | 25 | 25 | 7 | 7 | 0 | 1 | 1 |
| **all** | 218 | 761 | 676 | 166 | 165 | 39 | 33 | 69 |

What the tables say:

- **A tuplet in the bar is the largest cause on both kinds of music**: 475
  and 477 of the percussion's 1,248 and 1,230, and 380 of the piano's 761 --
  half of everything lost on real paper, in 34 bars of 14 systems.  Neither
  other reading helps (exact in 15, 18 and 8 of the bars).  Percussion: 14
  pieces, most in snare-05 (104), timpani-06 (103) and bass-drum-02 (64).
  On the piano bars looked at, the page prints triplets with no figure after
  the first bar or two; Copisteria's writer then fits six or twelve eighths
  to the bar as plain notes by stacking them or leaving some out, where the
  key has them three to a beat.  The tokens are in its `.reading.json`.  Not
  attempted: it is a bar rebuilt from the reading, on the evidence of
  beaming and the bar's sum, and wants a run of its own.
- **Whole bars an octave out** are two pieces (marimba-02 and
  glockenspiel-02), as on 2026-11-12; nothing new.
- **Rhythm only, the same pitches**: 166 and 161 notes on percussion, 33 on
  piano; Audiveris has the key's bar in 32 of 81 and 32 of 77.  The rule
  below comes from here.
- **Accidentals only** is small (38, 39, 23 notes) and Audiveris is exact in
  two bars of three on percussion, one of three on piano.
- **Bars not in the file**: 131 of the percussion notes are snare-03 (the
  one-line staff, 113) and vibraphone-06 (18), and Audiveris has neither.
  The other missing bars hold no note: 189 and 191 of them.
- **Wrong and under no doubt**: 42 bars and 121 notes clean, 34 and 84
  photocopied, 50 and 200 on piano.  Clean, by cause: rhythm only 14, notes
  missing 13, an empty bar 3, an octave 3, tuplet 3, others 6.  On piano:
  notes missing 14, fewer notes 6, extra notes 5, tuplet 5, the time
  signature 4, others 16.
- A grace note is in the key's or the file's bar in 12, 11 and 9 of the wrong
  bars (44, 41, 12 notes lost): `compare` does not count grace notes or
  ties, so they cost only where one was read as a note.

### Dropped bars: what putting in Audiveris's bar would do

Every run of bars of Audiveris's file that pairs with no bar of the finished
file (`notes.pair_bars`), put into a copy at the place the pairing gives it
and scored against the key, one run at a time.  "Exact": every bar of the run
is then a bar of the key's, note for note, none extra.

| | percussion clean | percussion photocopy | repeats clean | repeats photocopy | piano | generated |
|---|---|---|---|---|---|---|
| runs (bars) | 18 (40) | 16 (37) | 23 (30) | 24 (30) | 1 (2) | 0 |
| exact / better / worse | 13 / 0 / 5 | 11 / 0 / 5 | 22 / 1 / 0 | 21 / 3 / 0 | 0 / 0 / 1 | |
| runs with notes: exact / worse | 0 / 2 | 0 / 3 (46 notes lost) | 22 (+1 better) | 21 (+3 better) | 0 / 1 | |
| notes gained if all were put in | 0 | -46 | +242 | +251 | 0 | |

So on the repeat-sign cases it is nearly always right and worth a tenth of
the notes; on the percussion pieces the bars with notes in them are all
wrong (a bar of 36 notes that was two bars, bars the key does not have), and
the right ones are bars of rest.  Guards, runs chosen and how they came out,
over the four sets where there is anything (exact / worse):

| guard | perc. clean | perc. photocopy | repeats clean | repeats photocopy |
|---|---|---|---|---|
| Audiveris's readings agree, the bar adds up, same clef, key and time | 4 / 1 | 6 / 0 | 20 / 0 | 20 / 0 |
| ... and both neighbours hold the same notes in both engines | 0 / 1 | none | 19 / 0 | 19 / 0 |
| the page's barlines count Audiveris's bars in the line and the file's line is short by these, alone | 5 / 0 | 6 / 1 (-40 notes) | 22 (+1 better) | 20 (+3 better) |
| all of both | 4 / 0 | 6 / 0 | 20 / 0 | 19 / 0 |
| ... and the place certain: neighbours the same or none, or Copisteria's own edge drop names it | 4 / 0 | 6 / 0 | 19 / 0 | 18 / 0 |

The one bar that passes every guard but the count is the reason for the
count: a timpani line where Audiveris has two more bars of rest than
Copisteria, neighbours identical on both sides, and the page's barlines
count the two bars the file holds.  The last row is what was put in: **47
runs, 56 bars, every one exactly the key's bar.**

### What was put in (`dropped_bars.py`)

`dropped_bars.put_in`, called from `read_with_two_engines` after the
noteheads and before the repeat signs are marked.  A bar of Audiveris's is
put into the file where:

1. the page shows it: Copisteria's barlines, counted level with the line's
   clef (`missing_bars._edges`), give the line exactly as many bars as
   Audiveris has in it; every bar of the file's line pairs with a bar of
   Audiveris's line; the file's line is short by exactly the bars left over;
   and the page has the same number of lines in the file, in Audiveris's
   file and in the detections;
2. Audiveris read it the same in each reading (`settled_bars`) and it adds
   up, and it is no part of a multi-bar rest;
3. it stands under the clef, key and time of the file's bar before it;
4. its place is certain: the file's bars either side hold the same notes in
   both engines (or there is none on that side), or Copisteria's detections
   predict exactly these bars dropped from that edge (`edge_drops`).

One staff, one part only.  Only the notes cross: no words, clefs, barlines,
ties or slurs of Audiveris's.  A bar that opens its line takes the line's
break.  The bars after it are renumbered (a gap already in the numbers is
used first), the pages' spans and the measure count grow, every doubt keeps
its bar by index and by number, and what other doubts say of bars by number
("repeat bar 6", "bars 4 and 5 again") is rewritten to the new numbers --
the first run left "replace this bar with bars 4 and 5 again" on bars that
had become 5 and 6.  Listed: one `bar-put-in` doubt a bar, resolved ("put in
the bar audiveris read"), with "take this bar out again" as its candidate
(`decisions.remove_bar` does that; **the server has no action for it yet**)
and, on a bar of rest, "repeat the bar before, if the page prints a
bar-repeat sign here", because Audiveris writes a sign it cannot read as an
empty bar on real paper.  The page's `missing-bars` doubt says how many were
put in and is resolved when that is all of them; the "audiveris has N bars
just before this one" doubt is resolved; a `two-bar-repeat` doubt on the bar
after one put in is resolved (the bar put in is the first of the two).

**Where the page and Audiveris show a bar and another guard fails, nothing
is put in and the bar is the candidate**: a `missing-bars` doubt on the bar
it would come before, saying which guard, with "put in the bar audiveris
read before bar N: ..." as its suggestion.  Not an engines-differ doubt: the
server offers "take the other engine's bar" on any of those with a
suggestion, and that replaces a bar.

As run, from cache (the tools' figures are in the table at the end):

| | bars put in | exactly the key's | notes | bars exact | candidates listed instead |
|---|---|---|---|---|---|
| percussion clean | 4 (4 pieces, all rests) | 4 | 0 | 1,989 -> 1,993 | 1 |
| percussion photocopy | 6 (5 pieces, all rests) | 6 | 0 | 1,985 -> 1,991 | 1 |
| repeats clean | 23 (6 cases) | 23 | 2,240 -> 2,431 | 290 -> 313 | 4 |
| repeats photocopy | 23 (6 cases) | 23 | 2,256 -> 2,435 | 292 -> 315 | 5 |
| generated, piano | 0 | | unchanged | unchanged | 0 |

No case or piece has a note, an exact bar or an unflagged wrong bar the
worse.  The repeat-sign cases gain because the bar Copisteria drops there is
a sign at a line's end, which Audiveris reads and writes out on a clean
engraving; several are the first bar of a two-bar sign.  Of the 189 empty
bars the percussion files lack, Audiveris has 38 as bars of its own and 4
pass; most of the rest are in kit-02, whose file has no line breaks, or are
in neither engine.

The preview of one repeat-sign case with two bars put in was engraved and
set beside the page it was read from: the bars are the page's, the numbers
run on, LilyPond has no complaint before or after.

**Real paper.**  The eight fleet cases from their cached readings (read
only, outputs in a scratch folder): no bar is put in on any of them.  Two
candidates are listed.  One was looked at on the scan: a percussion part's
fourth line prints five bars alike, the file holds four, and Audiveris's
bar (nine notes, the same in three readings) is what the page prints; it is
not put in because the engines read the bars beside it differently.  The
other is a bar of rest that does not add up as Audiveris wrote it.  A third
line (the timpani part) is short by a bar inside a run of multi-bar rests
and its lines do not pair.  That is a count and one bar looked at, not an
accuracy.

### One more rule: a rhythm two readers doubt

Every measure of the finished file beside Audiveris's paired bar,
Copisteria's second reading and the key (offline, after the dropped bars).
Notes gained, then bars taken / better / worse; "base" is Audiveris's
readings agreeing, its bar adding up, and the same clef, key and time.

| take Audiveris's bar where... | perc. clean | perc. photocopy | gen. clean | gen. photocopy | piano |
|---|---|---|---|---|---|
| only accidentals differ | +19, 31/22/4 | +16, 27/19/4 | -5, 6/4/2 | -5, 8/5/3 | **-10**, 8/2/6 |
| ... base | +16, 14/13/0 | +18, 16/15/0 | +4, 4/4/0 | +5, 5/5/0 | none |
| only pitches differ, not only accidentals; base | **-65**, 23/1/21 | **-66**, 25/1/20 | none | none | none |
| same pitches, another rhythm; Copisteria's bar does not add up; same frame | +55, 6/6/0 | +74, 8/8/0 | none | none | none |
| ... base | +55, 6/6/0 | +31, 3/3/0 | none | none | none |
| same pitches, another rhythm; both add up; base | +46, 25/25/0 | +43, 29/24/5 | none | none | none |
| ... and Copisteria's second reading differs from its first | +36, 18/18/0 | +42, 16/16/0 | none | none | none |
| Copisteria's does not add up; base (any difference) | +64, 7/7/0 | -12, 5/3/2 | none | none | none |
| a tuplet in Copisteria's bar and none in Audiveris's; base | +36, 9/6/3 | -10, 11/6/4 | none | none | none |
| Audiveris has more notes and is not a superset; base | -2, 6/2/4 | +9, 7/5/1 | none | none | none |
| Audiveris has fewer notes; base | -38, 12/1/11 | **-154**, 22/0/21 | none | none | -1, 2/1/1 |
| every differing bar; base | +11, 91/49/39 | **-123**, 107/49/50 | +4, 4/4/0 | +5, 5/5/0 | -1, 2/1/1 |

(The repeat-sign cases add only to "more notes": 8/8/0 and 7/7/0, bars of a
beat repeat Audiveris read further into.)  Taking Copisteria's second
reading on its own word loses under every selector tried (any difference
-1,045 notes over the sets; only accidentals -43; only rhythm -517; a
superset of the first reading +38 with 36 better and 35 worse).

**Put in: `two_engines.take_agreed_rhythms`**, after `take_second_readings`.
A measure is Audiveris's where, on every staff, the engines hold the same
pitches in the same number as written and differ in times or lengths; the
same time, and the same clef and key on a staff with notes; Audiveris's bar
adds up and its readings agree; and Copisteria's own reading of the rhythm is
in doubt: its bar does not add up, or its second reading read the bar
differently under the same clef, key and time.  The engines-differ doubt
stays, resolved "used the bar audiveris read", saying why and what
Copisteria read.

- The witness matters.  Rhythm-only bars where Copisteria's bar adds up and
  its second reading agrees with its first: 6 better clean, 8 better and 5
  worse photocopied.  Where the second reading differs: 34 of 34 better.
- As run, from cache: 23 measures taken clean and 18 photocopied, **all 41
  better, 39 then exactly right**, +87 and +64 notes, in eight pieces
  (kit-05 9 and 7, timpani-06 7 and 5, marimba-02 3 and 2, kit-01 2 and 1,
  vibraphone-06 1 and 1, vibraphone-03, marimba-04, snare-05).  One wrong
  length early in a bar moves every note after it, which is why 41 bars are
  151 notes.
- **It did not arise once on the generated cases, the repeat-sign cases, the
  100 piano systems or the eight fleet cases.**  So it is 41 of 41 on one
  body of music in two renderings and has no reading of real paper behind
  it, for or against; the rule of 2026-11-12 it descends from was left for
  that reason, and what is new is the second reading as the witness and the
  41 bars.  If a key for real percussion paper ever says otherwise, this is
  the first rule to take out.

**Rejected: accidentals from Audiveris.**  With the base guards 39 bars, 37
better, 2 the same, none worse, on four sets -- and none of it real paper.
On the piano systems the unguarded rule is 2 better and 6 worse and no bar
passes the guards (Audiveris's readings do not agree on any of the eight).
On percussion 14 of the 16 pieces' bars are two pieces (glockenspiel-03,
where Copisteria misses naturals under a key of flats, and vibraphone-03).
What makes the guarded rule clean is the same frame: every unguarded loser
on the engraved sets but two is a bar the engines read under different key
signatures.  Left: one rule was asked for, the rhythm is the larger class
(+151 notes against +43), and the only real-paper figure there is points the
other way.  It is the next thing to measure when there is a key for real
pitched paper.

### The figures

Through the tools on my copies, readings reused, before and after both
changes:

| set | notes right | bars exact | wrong bars | wrong, no doubt | doubts |
|---|---|---|---|---|---|
| percussion clean (18,319 notes, 2,475 bars) | 17,071 -> 17,158 | 1,989 -> 2,015 | 300 -> 278 | 42 -> 42 | 915 -> 920 |
| percussion photocopy | 17,089 -> 17,153 | 1,985 -> 2,008 | 301 -> 284 | 34 -> 34 | 1,014 -> 1,021 |
| generated clean (4,831, 1,136) | 4,827 -> 4,827 | 1,132 -> 1,132 | 4 -> 4 | 0 -> 0 | 81 -> 81 |
| generated photocopy | 4,824 -> 4,824 | 1,129 -> 1,129 | 7 -> 7 | 0 -> 0 | 112 -> 112 |
| repeats clean (2,713, 360) | 2,240 -> 2,431 | 290 -> 313 | 41 -> 41 | 3 -> 3 | 194 -> 221 |
| repeats photocopy | 2,256 -> 2,435 | 292 -> 315 | 37 -> 37 | 5 -> 5 | 206 -> 234 |

The same figures as the run from cache, to the note.  No piece or case has
fewer notes right, fewer bars exact, more wrong bars or more wrong bars
under no doubt than before; the generated cases did not change at all.  Two
percussion pieces fail in the tool before and after alike (one will not
engrave, one Audiveris cannot read) and are in neither count.

The 100 piano systems, the shipped chain from cache: 4,930 of 5,691 before
and after, 582 of 788 bars exact, 216 wrong bars, 50 of them under no doubt,
603 doubts; no system changed.  Suite 614 (580 before), vitest 29 (28 before).

### Found and left alone

- **Implied triplets** (above): half the piano loss.  The largest thing
  left that the page itself could settle.
- **Taking a bar out again** has a function (`decisions.remove_bar`) and no
  server action or button; nor has "put in the bar audiveris read".  The
  server would also have to move its doubts' bar indexes.
- A bar put in is not marked as a bar-repeat sign in the file even where
  Audiveris marked one; its notes are written out and the doubt says so.
- Bars only Audiveris has on a file with no line breaks (kit-02: 25 bars of
  rest, all the key's) or in a part of several staves: not put in, since
  the barlines are only counted line by line for one staff.
- Unsettled rhythm-only bars where Copisteria's bar does not add up (5 on
  the photocopy, all better, +43 notes): left with the other unsettled bars.
- The `missing-bars` doubt of a page with bars put in keeps its old
  line-by-line wording and adds how many were put in and their numbers.
- 42, 34 and 50 wrong bars under no doubt at all; a third of them on
  percussion are rhythm-only bars the engines agree on.
- `CLAUDE.md` still lists two exceptions to "almost nothing is swapped";
  there are now four, and its test counts are behind.  Not edited here.

## The checker's side of a difference (2026-11-13)

The question: on real paper Audiveris, the checker, is often the weak one.
On one seven-page part its three readings agree on 1,258 of 1,981 bars and
the file gets 470 `engines-differ` doubts for 960 bars. `review_order` put
those in order by Copisteria's side only (`reread_differs`, then its
confidence). Does anything on the checker's side improve the order, and can
some differences be said to be weak?

Measured against the keys, from caches only, in copies (`work/percussion-order`,
`work/roundtrip-order`, `work/repeats-order`; the 100 real piano systems
offline as in "Reading a page twice with Copisteria", `fleet/work/olimpic`
read only). Among the engines-differ doubts on a bar **still open** in the
files as written; "wrong" is Copisteria's bar against the key. AUC is within
a file (a wrong bar above a right one, ties half), top-k is the first k % of
each file's list, pooled. Everything on the checker's side comes from what
`read_with_two_engines` has at hand: Audiveris's file and its own sidecar,
where a `readings-disagree` doubt holds another reading's bar in full.

**Each signal alone** (AUC; first the two there were, then the order there
was). The generated and repeat sets are small (6, 36, 10 and 29 pairs), and
on the repeat sets the facts could be joined to 10 and 15 of the bars only.

| signal (larger = looked at sooner) | piano (398 open, 166 wrong) | perc clean (418, 229) | perc photocopy (513, 233) | generated clean (16, 4) | generated photocopy (44, 7) | repeats clean (33, 23) | repeats photocopy (38, 16) |
|---|---|---|---|---|---|---|---|
| Copisteria's confidence alone | 0.70 | 0.61 | 0.57 | 0.25 | 0.56 | 0.20 | 0.84 |
| `reread_differs` alone | 0.70 | 0.72 | 0.70 | 0.50 | 0.83 | 0.75 | 0.67 |
| **the order before: reread, then confidence** | 0.78 | 0.72 | 0.72 | 0.25 | 0.69 | 0.50 | 0.86 |
| a. Audiveris's readings unanimous on its bar | 0.51 | 0.47 | 0.52 | 0.50 | 0.75 | 0.60 | 0.50 |
| a. fewer of its readings differ from its main one | 0.53 | 0.47 | 0.54 | 0.50 | 0.75 | 0.50 | 0.40 |
| a. none of its other readings is the file's bar | 0.56 | 0.52 | 0.56 | 0.50 | 0.60 | 0.50 | 0.50 |
| b. its bar adds up | 0.54 | 0.48 | 0.52 | 1.00 | 0.54 | 0.40 | 0.50 |
| c. its bar was not put in by its own vote | 0.48 | 0.49 | 0.51 | 0.50 | 0.50 | 0.50 | 0.45 |
| d. it has more notes than the file | 0.56 | 0.57 | 0.56 | 0.50 | 0.83 | 0.50 | 0.55 |
| d. the note count differs | 0.56 | 0.55 | 0.52 | 0.50 | 0.79 | 0.65 | 0.60 |
| d. not a pitch-only difference | 0.53 | 0.68 | 0.60 | 0.00 | 0.33 | 0.50 | 0.50 |
| d. not a rhythm-only difference | 0.55 | 0.39 | 0.45 | 1.00 | 0.96 | 0.45 | 0.45 |
| e. the page: its readings agree more | 0.52 | 0.44 | 0.52 | 0.33 | 0.49 | 0.30 | 0.34 |

Top 25 % of each list, wrong / shown, on the three sets large enough to
read: bar order 54/127, 61/118, 63/139; the order before 79/127, 79/118,
87/139; unanimous alone 54, 60, 62; adds up alone 60, 56, 65; more notes
alone 58, 68, 71. Nothing on the checker's side alone is far from bar order.

**Rejected**, each because it is below or at 0.5 on at least one of the
large sets, or changes sign between kinds of music:

- *Unanimity.* Wrong among open bars where Audiveris's three readings agree
  on its bar / where they do not: piano 33 of 85 / 121 of 294 (0.39 / 0.41);
  percussion clean 134 of 241 / 89 of 147; photocopy 130 of 232 / 94 of 247;
  generated photocopy 7 of 26 / 0 of 18. A checker of one mind is no more
  often right against Copisteria on piano or clean percussion. Put after
  `reread_differs` in the order it lowers piano (0.78 to 0.76).
- *Adds up.* Piano 58 of 129 wrong where Audiveris's bar adds up, 96 of 250
  where it does not; percussion clean 133 of 232 / 90 of 156.
- *Swapped in by its own vote* (`combine`): 13 of 30, 8 of 19, 14 of 52
  wrong; no different from the rest.
- *Kind of difference.* Pitch-only: 7 of 42 wrong on piano, 47 of 88 and
  50 of 102 on percussion, 10 of 15 on generated music. Rhythm-only: 14 of
  65 on piano, 86 of 138 and 73 of 142 on percussion, 0 of 39 generated.
  The same finding as "Which doubt first": what the two readings differ in
  says different things on different music.
- *Page agreement.* Below 0.5 on clean percussion and both repeat sets.
- Combined orders with unanimity or adding up after `reread_differs`
  (ten tried): each loses on piano or percussion clean to the order below.

**The one that holds: one of Audiveris's other readings is exactly the
file's bar.** Its settled reading differs from Copisteria's, a reading it
did not settle on is Copisteria's bar note for note (where its own vote
replaced its main reading, that one is rebuilt from the sidecar and counted).
As implemented, open bars, file's bar right / such bars:

| | such bars | right | and Copisteria's second reading agreed with its first | and it differed |
|---|---|---|---|---|
| real piano systems | 34 | 32 | 30 of 31 | 2 of 3 |
| percussion clean | 20 | 20 | 19 of 19 | 1 of 1 |
| percussion photocopy | 47 | 47 | 42 of 42 | 5 of 5 |
| generated clean / photocopy | 2 / 7 | 2 / 7 | 2 of 2 / 7 of 7 | none |
| repeats clean / photocopy | 1 / 10 | 0 / 10 | none / 9 of 9 | 0 of 1 / 1 of 1 |
| all | 121 | 118 | 109 of 110 | 9 of 11 |

Against base rates of 42 % wrong on piano and 45 to 55 % on percussion. Not
the 90 of 90 of agreed bars: 2 of 34 on real paper were wrong (both with one
agreeing reading of three and an Audiveris bar that does not add up). The
first version also counted a bar the file holds **empty** and one Audiveris
reading holds empty too: 3 such bars on the repeat cases, 2 of them a
two-bar repeat sign neither read, so nothing read twice is not counted (one
right piano bar goes with it, 35 to 34). The one wrong bar on the repeat
cases is a beat-repeat bar Copisteria reread differently, which is why
`reread_differs` stays in front.

**What is done.** `two_engines.checker_marks`, called on the doubts
`compare_engines` returns: each engines-differ doubt on a bar and staff gets
`checker_agrees` (how many of Audiveris's other readings hold exactly the
file's bar; `None` where not held: no staff, no paired bar, an empty bar),
and where it is not 0 its detail gains "N of audiveris's other readings of
the page is/are exactly this file's bar". `review_order` (and `reviewOrder`
in the app, type and test mirrored): bars Copisteria reread differently
first as before; among the rest, those bars last; confidence inside each
group as before. Not resolved, not dropped, not relabelled as right: listed
last with the fact said. The order, as implemented (no ties: bar order
breaks them), before to after:

| set | AUC | top 10 % wrong / shown | top 25 % | top 50 % |
|---|---|---|---|---|
| real piano systems (435 pairs) | 0.752 to 0.763 | 52 = 52 of 85 | 79 = 79 of 127 | 113 = 113 of 212 |
| percussion clean (1,644) | 0.726 to 0.731 | 33 = 33 of 55 | 72 = 72 of 112 | 132 = 132 of 207 |
| percussion photocopy (2,496) | 0.721 to 0.737 | 46 to 47 of 71 | 87 = 87 of 139 | 150 to 152 of 263 |
| generated clean (6) | 0.167 = 0.167 | 1 of 5 | 1 of 7 | 2 of 9 |
| generated photocopy (36) | 0.694 to 0.861 | 3 of 10 | 3 of 15 | 3 to 5 of 24 |
| repeats clean (10) | 0.500 = 0.500 | 4 of 9 | 7 of 12 | 12 of 20 |
| repeats photocopy (29) | 0.897 = 0.897 | 4 of 9 | 6 of 13 | 10 of 22 |

Never worse, better on four of seven, and small: it moves a tail, so the top
of the list is as it was. Putting those bars last of all, in front of
`reread_differs`, was tried first: 0.761 on piano, 0.739 on photocopied
percussion, and 0.500 to 0.400 on repeats clean (the beat-repeat bar), so
not kept. The percussion sets here are today's code (395 and 513 open bars),
not the 418 the signal table was drawn from an hour earlier, another change
having landed in between.

**No note changes.** Every file of the six sets (136) was written twice in
one process, with `checker_marks` and with it turned off: MusicXML byte for
byte the same on all 136, and the doubts the same list but for the new field
and sentence. Totals as before: generated 4,827 and 4,824 of 4,831,
percussion 17,158 and 17,153 of 18,319, repeats 2,431 and 2,435 of 2,713.

**Real paper, counts only** (the fleet's `two-frame` outputs, no key; the
marks computed offline from the cached readings, nothing written to
`fleet/`). Open engines-differ doubts on a bar, and where they fall:

| case | open | first (Copisteria reread it differently) | middle | last (a checker's reading is the file's bar) |
|---|---|---|---|---|
| the seven-page part (470 listed) | 470 | 104 | 338 | 28 (4 more are reread differently and stay first) |
| crooked scan (59 listed) | 57 | 13 | 37 | 7 (3 more stay first) |
| festival part (78) | 78 | 35 | 41 | 2 (2 more stay first) |
| war part (64) | 64 | 60 | 4 | 0 |
| prismatic part (41) | 15 | 5 | 7 | 3 |
| timpani part (23) | 19 | 2 | 17 | 0 |

So on the part that prompted this, 28 of 470 go to the tail and 338 stay in
the middle in confidence order: the flood is not much smaller. On that part
Audiveris's readings are split on 307 of the 405 bars that could be held
against them and its bar does not add up on 289, and neither fact says
anything about Copisteria's bar on the sets with a key, so neither is used.
These are counts, not accuracy: whether the 28 are right is not known.

Not done: the checker's incoherence as a reason to say less (a page where
it is split on most bars could be listed once, as an unread page is; that
is a change to what is listed, not to the order, and nothing here measures
it); the levelled Copisteria reading as a third witness; the web bundle in
`src/sheeets/server/web/` was not rebuilt, so the deployed order is the old
one until it is. The benchmark figures are a ceiling; the piano systems are
one kind of real paper, read from cached crops.

**Third deploy, 2026-11-13.** Dropped bars put in, the rhythm two readers
doubt, and the checker's-own-reading order, verified on the live tree first:
suite 615, vitest 29; percussion clean 17,158 of 18,319 (2015/2475) and
photocopy 17,153 (2008); generated 4,827 and 4,824 of 4,831; repeats 2,431
and 2,435 of 2,713 — each the figure its agent measured. Image
`dbb9ca0a6b57`, `sheeets-smoke` 615 passed, stack 60 healthy, bundle
`index-C0lko8QT.js`.

## A bar's rhythm, rebuilt from its heads and beams (2026-11-13)

The largest cause of wrong notes left was the tuplet bar: 58 bars and 421
notes on percussion clean, 58 and 443 on the photocopy, 34 bars and 380 of
the 761 notes lost on the real piano systems ("Wrong bars by cause", above;
re-measured here before anything was changed, from the same caches, and the
totals came out to the note: 17,158 / 17,153 of 18,319, 4,827 / 4,824 of
4,831, 2,431 / 2,435 of 2,713, piano 4,930 of 5,691).

**What goes wrong.** On the piano systems the damage is the *implied*
triplet: the figure 3 is printed over the first bar or two and then stops.
Copisteria's reader then calls some of the later notes triplets and some
not, and its writer fits whatever it was told to the bar. Twelve eighths in
4/4 come out as eight in a row and four stacked on the last four, or with
some at half a beat and some at a third. Every head is in the file, on the
right line, with the right value; only the times are wrong. One system
(twelve triplet eighths a bar in both hands) had 17 of 95 notes right.

**What is still on the page.** A token of `.reading.json` has no box, but its
key is its index into the page's `dets_*.json`, so every notehead, rest,
beam, tuplet figure and bracket has a place. That is enough to lay a bar out
without the reader's onsets (`rhythm.py`): heads at one x are a chord (a
second is printed beside the stem: 0.55 to 1.25 head widths away and one
staff step apart, it joins); a voice's events run left to right; a beam
belongs to the voice of most of the stems it covers; a group may be a
triplet where its printed length times two thirds is a power of two of
quarters and it starts on a multiple of that; a group nothing is printed
over must be equal values of an eighth or shorter; every figure or bracket
seen (real >= 0.5, or a bracket detected >= 0.5) must stand over a group;
and each voice must fill the bar exactly **in one way only**. The heads are
then paired with the file's notes by place on the staff, value and dots; if
they do not pair off one for one nothing is done. No note is made and none
moved on the staff: a file note takes its head's time.

A rebuilt bar that differs from the file is one of four kinds, and they were
measured apart (the framed first reading against the key, bar by bar; the
second Copisteria reading, `--detector 2m`, as a second sample of the same
pages, never as extra bars):

| kind | set | bars | better | same | worse | exact after | notes |
|---|---|---|---|---|---|---|---|
| **triplets written in** (a voice all of one value, all triplets, no beam running from one group of three into the next) | piano | 7 | 7 | 0 | 0 | 6 | +138 |
| | percussion clean | 1 | 1 | 0 | 0 | 1 | +14 |
| | percussion photocopy | 0 | | | | | |
| | piano, second reading | 5 | 5 | 0 | 0 | 5 | +122 |
| **printed values written in** (no triplet; the file's bar does not add up; the reader called no note of it a tuplet) | piano | 3 | 3 | 0 | 0 | 3 | +7 |
| | percussion clean | 20 | 20 | 0 | 0 | 18 | +89 |
| | percussion photocopy | 21 | 21 | 0 | 0 | 19 | +115 |
| | piano, second reading | 5 | 5 | 0 | 0 | 5 | +16 |
| | percussion clean, second reading | 20 | 20 | 0 | 0 | 20 | +135 |
| | percussion photocopy, second reading | 22 | 21 | 1 | 0 | 20 | +132 |
| *offer:* triplets under the figures seen | percussion clean | 5 | 4 | 0 | 1 | 3 | +57 |
| | percussion photocopy | 8 | 3 | 0 | 5 | 3 | +43 |
| | clean / photocopy, second reading | 3 / 9 | 2 / 7 | 1 / 1 | 0 / 1 | 2 / 7 | +13 / +73 |
| *offer:* triplets nothing prints, among other notes | percussion clean | 1 | 0 | 0 | 1 | 0 | -4 |
| | percussion photocopy | 3 | 1 | 1 | 1 | 1 | +10 |
| | piano, second reading | 1 | 1 | 0 | 0 | 1 | +9 |
| | clean / photocopy, second reading | 8 / 6 | 3 / 3 | 0 / 0 | 5 / 3 | 3 / 3 | -4 / +4 |
| *offer:* printed values, where the file's bar adds up or the reader said tuplet | percussion clean | 2 | 2 | 0 | 0 | 2 | +5 |
| | percussion photocopy | 2 | 2 | 0 | 0 | 2 | +3 |
| | piano, second reading | 1 | 0 | 0 | 1 | 0 | -5 |
| | clean / photocopy, second reading | 4 / 3 | 4 / 3 | 0 / 0 | 0 / 0 | 4 / 2 | +18 / +13 |

The generated set and the repeats set: no bar of either kind, either
condition (their tuplet bars are already right, or the heads do not fill the
bar one way). So the two written rules are 13 bars and 91 bars, 103 better,
1 the same, **none worse**, and 20 of them are real paper (the second
reading's piano bars are the same systems read again, so 10 distinct
first-reading bars is the honest count of real evidence). The offers,
over both readings, are better in 35 bars of 56 and worse in 18, so they stay
offers: a `rhythm-as-printed` doubt, nothing changed, the rebuilt bar as its
suggestion (`rhythm.take` writes it on a person's choice; the server has no
action for it yet).

**What was tried and thrown out, each on the keys:**

- *The reader's `chord` flag for which heads sound together.* Unreliable in
  order and in value; x position and the displaced second replaced it.
- *Ratios other than three in the time of two* (five in four, seven in
  four). Where a triplet's head was missed the bar "fills exactly" as a
  quintuplet: invented on three percussion pieces (a snare, a tambourine and
  a timpani part), right nowhere. Not offered either.
- *Cutting triplets by the beams alone.* A beam of six is two triplets or a
  sextuplet or six plain notes; the bar arithmetic has to choose.
- *Implied triplets with long values or mixed values written in.* One
  timpani bar 5 notes right to 1, a xylophone bar, and one piano system 17
  to 0. This is why an unfigured group must be equal values of an eighth or
  less, and why even then a bar that mixes triplets with other notes is only
  offered.
- *Printed values written in wherever they fill the bar*, including where
  the file's bar already adds up: 29 bars on the prototype, one real piano
  bar worse. Hence "only where the file's bar does not add up".
- *Printed values written in where the reader called a note of the bar a
  tuplet*: 4 bars, 3 better, 1 worse (a piano bar in the second reading,
  5 right to 0: a triplet bar two quarters long under a guessed 3/4, whose
  heads at face value happen to fill three). The reader's say-so is the
  guard; such a bar is offered.
- *Bar arithmetic with the other staff* (idea 3): not built. The piano bars
  that remain are not ones the other staff would settle (below), and a rule
  that times one hand from the other puts a thing in because a count wants
  it.

**Before and after, the whole chain** (offline from the caches, the live
`read_with_two_engines`; the tools' own figures follow):

| set | notes right | bars exact | wrong bars | wrong and unlisted | doubts |
|---|---|---|---|---|---|
| percussion clean | 17,158 → 17,193 of 18,319 | 2015 → 2022 of 2475 | 278 → 271 | 42 → 41 | 920 → 926 |
| percussion photocopy | 17,153 → 17,228 | 2008 → 2022 | 284 → 270 | 34 → 34 | 1021 → 1025 |
| generated clean | 4,827 → 4,827 of 4,831 | 1132 → 1132 of 1136 | 4 → 4 | 0 → 0 | 81 → 81 |
| generated photocopy | 4,824 → 4,824 | 1129 → 1129 | 7 → 7 | 0 → 0 | 112 → 112 |
| repeats clean | 2,431 → 2,431 of 2,713 | 313 → 313 of 360 | 41 → 41 | 3 → 3 | 221 → 221 |
| repeats photocopy | 2,435 → 2,435 | 315 → 315 | 37 → 37 | 5 → 5 | 234 → 234 |
| **piano (real paper)** | **4,930 → 5,075 of 5,691** | 582 → 591 of 788 | 216 → 207 | 50 → 49 | 603 → 608 |

No piece is worse on any of the four measures on any set. Pieces that moved:
percussion clean six (a timpani part 865 → 885, a kit part 1277 → 1284, a
marimba 860 → 864, and three by one or two notes); photocopy six (the same
timpani part 862 → 911, a marimba 893 → 906, a kit 1283 → 1291); piano six
systems (17 → 95, 49 → 82, 4 → 28, 74 → 79, 57 → 60, 67 → 69). The gain on
percussion end to end (+35, +75) is smaller than the bar-by-bar table says
(+103, +115) because most of those bars were already being put right later
in the chain, by the fuller bar or Copisteria's second reading; they are
now right before the engines are compared, and listed as such.

**The tools, on the live tree** (`tools/percussion.py --two`,
`tools/roundtrip.py --two`, `tools/repeats.py`, clean and photocopy, from the
`-tup` copies of the caches, nothing read fresh): percussion 17,193 and
17,228 of 18,319 (2022 and 2022 of 2475 bars); generated 4,827 and 4,824 of
4,831 (1132 and 1129 of 1136); repeats 2,431 and 2,435 of 2,713 (313 and 315
of 360, 221 and 234 doubts) -- each the offline figure above, to the note.
The tools were not run on the tree as it was before: they put the checkout's
own `src` first on the path, so the copy of the source made for that was
never imported, and the six result files in the `-tup` folders tagged
`before-*` are in fact the *after*. The "before" column is the offline chain
with the step turned off, which gives the figures the last sections quote.

**Tuplet bars still wrong, by why nothing was done** (the same anatomy as
before, after the change; percussion clean 57 bars / 411 notes, photocopy
53 / 394, piano 27 / 241 — from 58 / 421, 58 / 443 and 34 / 380):

| why | clean | photocopy | piano |
|---|---|---|---|
| the heads fill the bar in no way or in more than one, with as many heads as the key has notes (a value, a dot or a rest misread; a ratio that is not a triplet's; two ways) | 29 / 168 | 22 / 156 | 10 / 69 |
| the same, with fewer heads than the key has notes (a head missed) | 13 / 108 | 13 / 96 | 1 / 2 |
| the same, with more heads than the key (a head invented, or one read twice) | 7 / 44 | 7 / 42 | 5 / 54 |
| offered and not written: triplets under the figures seen | 5 / 60 | 7 / 57 | 0 |
| offered and not written: the other two kinds | 1 / 1 | 2 / 15 | 0 |
| the page's reading does not line up with its bars (`witness.tokens_by_bar` refuses) | 2 / 30 | 2 / 28 | 10 / 111 |
| rebuilt as the file has it, and both wrong | 0 | 0 | 1 / 5 |

On the piano systems the largest thing left, 10 bars and 111 notes on three
crops, is not a rhythm question at all: a stray fragment of the staff above
is in the crop, the reading holds a different number of staves than the
file, and nothing in the reading can be placed. 13 of the 100 crops do not
line up. Four bars of one system have more heads than the key has
notes. On percussion the rest is misread values
and missed heads; no arithmetic restores a head that was not seen.

**Where it sits.** `two_engines.set_frame`, after the frame's time, clef and
tuplet checks and before the engines are compared, on the main reading and
on Copisteria's second reading alike (so the two are compared as the page
spells them). A bar written in is a `written-as-printed` doubt, resolved,
whose detail ends with what the file held. The witness's "the file writes a
tuplet and no figure was seen" is not said again on a bar the rhythm step
has spoken for (`said_by_the_rhythm`). If the step raises, the file is as it
was and a warning says the rhythm was not read again.

**The real fleet, counts only** (cached Copisteria readings, read-only, with
the step and without; no key, so none of this is accuracy):

| case | bars whose notes changed | offered | doubts |
|---|---|---|---|
| timpani part | 0 | 0 | 59 → 59 |
| prismatic part | 0 | 0 | 55 → 55 |
| war part (a drum kit) | 2 | 0 | 80 → 81 |
| castell part | 0 | 1 (implied) | 73 → 74 |
| festival part | 0 | 1 (implied) | 83 → 84 |
| the seven-page part | 0 | 1 (figures) | 495 → 496 |
| the two whose file is Audiveris's | 0 | 0 | unchanged |

The two changed bars were looked at beside the page. They are the same
figure eight bars apart: sixteen sixteenths on a kit staff with ghost notes,
and on the second beat a ghost head printed against the full head beside it, a
second apart. The file had that ghost a sixteenth early in one bar (two heads
on the fourth sixteenth, none on the fifth) and the full head a sixteenth
late in the other; rebuilt, both stand on the beat under the cymbal, as printed.
Every other note of the two bars is where it was. Two bars looked at is two
bars looked at.

**What this is not.** The generated, percussion and repeats figures are
ceilings: engraved music, one engraver, simulated damage. The piano systems
are the only real paper with a key, they are one kind of paper (scanned
piano-vocal crops), and the rule that earned most there — whole bars of
running triplets — is a piano habit. Not done: a server action for
`rhythm.take`; the web bundle was not rebuilt; readings that do not line up;
ratios other than a triplet's; a missed or invented head.

## The offers, taken on a person's choice (2026-11-13)

Four offers the ingest lists and does not apply are now actions in the server
and the review screen, beside the one there was (the second engine's bar). A
person looks at the bar beside the scan and presses; nothing here runs
otherwise, so none of it is an automatic edit.

**What was wired.** One route does all five, `POST
/api/versions/{id}/doubts/{index}/take`, as before: no body, the device's
token, `{"version", "said"}` back, a new version whose parent is the old one,
the reviews carried over, the doubt marked `resolved: "you chose …; <said>"`
and its review state `taken`. `GET /api/versions/{id}` gives each doubt
`take`, the name of what it offers that can be taken here, or null
(`can_take` is the same as a yes or no, kept for the first interface):

| `take` | the doubt | what is called | needs, kept with the version |
|---|---|---|---|
| `second-engine-bar` | `engines-differ` | `decisions.take_bar` (unchanged) | `second.musicxml` |
| `rhythm-as-printed` | `rhythm-as-printed` | `rhythm.take` | `page-readings.json` |
| `put-bar-in` | `missing-bars` with "put in the bar audiveris read …" | `dropped_bars.put_in_chosen` (new) | `second.musicxml` |
| `take-bar-out` | `bar-put-in`, still "put in the bar audiveris read" | `dropped_bars.take_out` (new, over `decisions.remove_bar`) | nothing |
| `repeat-previous-bar` | `repeat-sign-unread` with "repeat the previous bar (bar N)" | `repeat_signs.repeat_previous` (new) | nothing |

`page-readings.json` is new: the worker sends what the first engine saw on
each page (`rhythm.load`: the reading with the boxes of its detections,
`{"<page>": reading}`) as an optional `page_readings` part of its result,
because `rhythm.take` reads the bar from the page again and the worker's
folder is gone by then. Measured on two engraved pieces: 276 kB for a page of
kit, 1.28 MB for two pages of dense bass drum. A version read before this has
none, and its rhythm offers show no button (409 if asked).

**What each refuses** (409 with the sentence, no version made):

- every one but the first: the bar at the doubt's index no longer carries the
  number the doubt was listed with (`decisions.bar_of`);
- rhythm: whatever `rhythm.take` refuses — the page spells no other rhythm
  than the file has (so also a second press), a grace note, a clef in the bar;
- put a bar in: the second engine's reading has no bars beside the bar named
  that pair with nothing in the file *and* hold exactly the notes the doubt
  says (so a bar already in is not put in twice); a stated difference of
  clef, key or time; a bar of a multi-bar rest; more than one part or staff;
- take a bar out: the doubt is not still "put in"; the bar does not hold
  exactly the notes the doubt says were put in (a later decision changed it);
  more than one part or staff;
- repeat the bar before: the bar is no longer empty; the nearest earlier bar
  with anything in it is not the bar the doubt named, or has no notes; a part
  of several staves.

**The sidecar follows the file.** Where a bar goes in or comes out, every
doubt's `measure` and `number` move with its bar and "bar N" in details and
suggestions is retold, by the rule `put_in` already kept (`_follow`,
`_retell`); `measures` and the page's span in `pages` are restated. The doubt
taken comes to name the first bar put in; each bar put in gets a `bar-put-in`
doubt of its own with taking it out as the candidate, appended, so no doubt's
index changes (the reviews are kept by index). A doubt of a bar taken out
names no bar afterwards, and a page's `missing-bars` doubt that the putting in
had settled is open again and says so.

**Verified.** Unit: 25 new tests (13 pure, 11 through the API, 1 worker), 4
for the interface. By hand, through HTTP against `sheeets serve` on this PC
with a fresh data folder, the account made with the printed setup code and a
worker token from `add-worker`: two engraved benchmark pieces (generated
music from `work/`: a kit study of repeat signs, clean; a bass-drum piece,
clean), handed in as a worker does with the worker's own `page_readings`
over the benchmark's folders. Each action once, the stored MusicXML and
sidecar read back after each:

| action | bar | file after | doubts off their bar | the same again |
|---|---|---|---|---|
| repeat the bar before | 9 | holds bar 8's seven notes | none of 40 | 409 |
| put bars in | 16 and 17 (two bars offered together) | 38 → 40 bars, numbered 1 to 40 | none of 42 | 409 |
| take a bar out | 3 (one the ingest put in) | 40 → 39 bars, numbered 1 to 39 | none of 42 | 409 |
| the rhythm as printed | 5 | its notes moved from thirds of a beat to halves, as offered | none of 17 | 409 |

"Off their bar" is: the measure at the doubt's index carries the doubt's
number. All ten `put-bar-in` offers in the benchmark caches (eight runs) were
also applied by the function alone: none refused, each put in exactly the
notes its doubt offered. That is the mechanism working, not accuracy: these
are the bars a guard failed on, and whether a given one is right is what the
person is asked.

Looked at in the review screen, both themes, before and after putting the two
bars in: line 4 of the reading went from two bars to the four the scan's line
has, the outline moved to the first bar put in, the count went from 40 to 42
doubts with 41 unchecked, the row says "Bar put in", and the rows of the bars the ingest
put in further down read 20 to 23 where they read 18 to 21.

**Found and left alone.**

- Taking the second engine's bar pairs the bars afresh each time
  (`decisions.other_bar`). After another decision changed the bar (seen: an
  empty bar written out as the bar before, then "use the other engine's
  bar" on the same bar), the bar that pairs with it is no longer the one the
  doubt's suggestion shows, and the action says it took the second engine's
  reading while leaving the same notes. It can also be pressed twice through
  the API. Unchanged here; it wants the same check the new actions have
  (the bar found must be the bar the doubt offered).
- A rhythm offer on a page where a bar was put in (by the ingest or by hand)
  is refused as "the page spells no other rhythm": the reading no longer
  holds exactly the file's bars, and `rhythm.take` cannot tell that from a
  bar that agrees. Not met in the two pieces run.
- A bar put in is not added up again: no `bar-length` doubt is made for it
  (one of those put in above was refused by the ingest because it did not
  add up as Audiveris read it; the `missing-bars` doubt still says so).
- `repeat-previous-bar` writes the notes of the bar before as it now stands,
  which may no longer be the notes the suggestion lists if that bar was
  changed since; and it writes no `<measure-repeat>`.
- The `bar-put-in` doubt's second candidate ("repeat the bar before, if the
  page prints a bar-repeat sign here") and the stale-sign doubt ("repeat bar N
  as it now stands") have no action.
- There is no undo beyond the earlier version being kept; nothing in the API
  makes an earlier version current again. Taking a bar out is the undoing of
  putting it in, and only while the bar is as it was put in.

**Fourth deploy, 2026-11-13: the rhythm rebuilt from heads and beams.** From a
snapshot of the tree packed when the suite stood at 644 (before the review
actions and the line-up work went in). On the live tree first: percussion
clean 17,193 of 18,319 (2022/2475), generated 4,827 and 4,824 of 4,831 — the
agent's figures. Image `b46bede9a841`, `sheeets-smoke` 644 passed, stack 60
healthy, bundle `index-CR6eIrmn.js` (the snapshot's; the tree has moved on).

**The second engine's bar, once only (2026-11-13).** Found while the other
offers were wired: `take` on an `engines-differ` doubt answered 200 a second
time and made a version that changed nothing, was still offered on a
difference the ingest had settled itself (a fuller bar taken), and did not
check that the bar still carried its number. Now a resolved doubt offers no
bar, and the route holds the bar against the number the doubt was listed with
before taking, as the four newer actions do. Three tests in
`test_server_actions.py`, seen failing. Left: after another decision has
changed the same bar, `take_bar` pairs the bars afresh and may take a bar
other than the one the suggestion shows.

## Lining up the part of a page that is certain (2026-11-13)

The frame, the rhythm rebuild, the witness checks and the repeat signs all
read Copisteria's own tokens bar by bar, and all of them get those bars from
`witness.tokens_by_bar`, which refused a whole page unless the reading's lines
were exactly the file's staves, system after system. This section counts why
pages were refused, lines up what can be lined up without guessing, and says
what that changed. The engraved and generated figures are ceilings; the 100
piano systems are the only real paper with a key; fleet figures are counts.

### Census: which pages line up, and why the others do not

Every cached page of every set, Copisteria's first reading and its second
(`--detector 2m`, where one was made). "Pages" on the piano set are single
systems cut from a page.

| | perc. clean | perc. photocopy | generated (both) | repeats (both) | **piano (real)** | **fleet (real)** |
|---|---|---|---|---|---|---|
| pages, first / second reading | 88 / 83 | 88 / 86 | 40 / 40 | 18 / 18 | 100 / 100 | 22 / 14 |
| lined up whole before | 85 / 79 | 86 / 82 | 40 / 40 | 18 / 17 | 87 / 87 | 11 / 11 |
| **refused, by cause:** | | | | | | |
| a system with fewer staves than the file: a fragment of the line above or below caught at the edge of the picture, or a staff the page hides | 1 / 0 | | | | 6 / 6 | 1 / 0 |
| the same, and a clef mark wrong as well | | | | | 2 / 2 | |
| a clef marked in mid-line (a change of clef), every system whole | | | | | 3 / 3 | |
| a clef head not read on one staff of a system | | 0 / 1 | | | 1 / 2 | |
| one staff to a system, as many bars read as written, and the lines not the number the layout counted (a clef head not read) | 1 / 3 | 1 / 2 | | 0 / 1 | | 1 / 1 |
| the page has fewer parts than the file (pages joined from the top) | | | | | | 3 / 0 |
| a system whose staves hold different numbers of bars | | | | | 1 / 0 | |
| a sliver of a bar before each clef, so both marks are a bar late | 1 / 0 | 1 / 0 | | | | |
| one staff: fewer bars read than written | 0 / 1 | 0 / 1 | | | | |
| a score whose staves are not the file's parts (19 to 21 staves read for 5 parts; 16 to 18 for 3) | | | | | | 6 / 2 |
| **now lined up, whole or in part** | 2 / 3 | 1 / 3 | | 0 / 1 | **12 / 13** | **5 / 1** |
| staff-bars lined up before | 2242 / 2045 | 2265 / 2147 | 2272 / 2272 | 661 / 587 | 718 / 701 | 1092 / 1077 |
| staff-bars newly lined up | 39 / 84 | 19 / 61 | 0 | 0 / 31 | 125 / 130 | 205 / 92 |

Three causes the question was asked with turned out not to be causes at all:
no page is refused for a multi-bar rest (`printed_bars` already counts one as
the one bar the page prints), none for a repeat barline, and none for a
change of key. The clef is the cause that was not expected: the reader marks
the bar that opens a line by the clef it read there, `systems_from_reading`
splits lines on that mark, and the reader marks a change of clef in mid-line
the same way (and leaves a line unmarked when it misses the head).

How Copisteria's writer treats a system with fewer staves was read in its
source (`write._plan_parts`, `_align_systems`): the parts are planned on the
fullest system; a shorter system is written as bars of its own, its staves
placed among the fullest system's by clef, label and brace. So a fragment is
*bars in the file*, on a staff the writer chose, and the reading does not say
which.

### What is done now (`lineup.py`, called from `witness.tokens_by_bar`)

Only when the old test refuses, and only when the caller hands over the
file's staves (`written`; all four callers do, through `witness.staves_on`):

1. **One staff to a system and as many bars read as written:** the tokens are
   dealt out in order. Where a line ends does not come into it.
2. **Marks more or fewer than the layout's staves:** the lines are the one
   choice among the marks (or the one place for the missing ones) that gives
   every system staves of equal length and the page the file's bars.
3. **A system with fewer staves than the file:** the systems that show every
   staff are lined up; the short system's bars are *left out of the answer*.
   Which staff the writer put them on is not looked for.
4. **A page with fewer parts than the file** is lined up with the parts it has.

A line-up from 2 to 4 is every arrangement the counts allow, and then a
check: the heads in its bars must be the file's notes (same places on the
staff counted from the bar's lowest, same values, same dots) in at least two
of every three bars that hold any; there must be exactly one such line-up;
and every other line-up the counts allow must be under one third. Bars with
no notes say nothing, and a page of them is refused.

A bar left out is not a bar of rests. `frame.as_printed` forgets the printed
metre at such a bar and `frame._page_clefs` the printed clef, as both already
did past a page that was refused; the other callers only walk what they are
given.

### The two safety checks

**(a) Pages that lined up before: 0 bars differ.** All 643 cached readings of
a page that lined up whole (332 percussion, 80 generated, 35 repeats, 174
piano, 22 fleet; 18,079 staff-bars) go down the old path untouched, and the
live call with the file's staves handed over returns the same tokens for the
same bars on every one. Asked independently, the new search finds exactly one
arrangement for each of the 643 and it is the old one: 0 bars differ.

**(b) Newly lined-up bars against the file's notes and against the boxes.**
The heads of each bar paired with the file's notes (the rhythm step's own
pairing: place, value, dots), and the detections' boxes (a line-up's bars
must run left to right along a line, a new line must start back at the left,
a lower staff must lie below the upper):

| | pages | staff-bars | bars with notes | heads are the file's notes | bars out of order / line starts not at the left / staves not below (multi-staff pages) |
|---|---|---|---|---|---|
| percussion, first reading | 3 | 58 | 48 | 48 | 0 of 14 / 0 of 5 / 0 of 3 |
| percussion, second reading | 6 | 145 | 139 | 139 | 0 of 14 / 1 of 5 / 0 of 3 |
| repeats, second reading | 1 | 31 | 31 | 29 | one staff |
| **piano, first reading** | 12 | 125 | 107 | 102 | 0 of 95 / 0 of 17 / 0 of 17 |
| **piano, second reading** | 13 | 130 | 110 | 103 | 0 of 95 / 0 of 18 / 0 of 18 |
| **fleet, first reading** | 5 | 205 | 166 | 164 | 0 of 6 / 0 of 1 / 0 of 1 |
| **fleet, second reading** | 1 | 92 | 84 | 84 | one staff |

669 of 686 bars pair cleanly; the 17 that do not are bars whose heads and
notes differ in number or value, which is what the witness lists. (The one line start
"not at the left" is a xylophone line whose first bar holds nothing boxed;
the same test fails 10 times in 1,499 on pages that lined up before.) On
five piano readings the counts allowed two line-ups, the fragment above the
system or below it; the right one scored 11 of 11, 5 of 6, 5 of 5, 4 of 4
and 5 of 6, the other 0 of 12, 0 of 7, 1 of 4, 0 of 2 and 0 of 5.

What the check on the notes is worth, measured on the 643 pages whose
line-up is known: the right line-up scores under two thirds on 4 (pages of
four bars or fewer); the same line-up moved one bar late reaches two thirds
on 19 (12 percussion, 7 piano: bars that repeat); with the staves changed
over, on 0 of 309. With note values alone and no places it was worse: a
wrong line-up tied or beat the right one on 29 pages against 14. So the
check refuses, and the counts have to leave one answer; neither alone lines
anything up.

### What it changed downstream

Offline, the live `read_with_two_engines` over the cached readings, the new
module switched off and on; then the tools.

| set | notes right | bars exact | wrong bars | wrong and unlisted | doubts |
|---|---|---|---|---|---|
| percussion clean | 17,193 → 17,193 of 18,319 | 2022 → 2022 of 2475 | 271 → 271 | 41 → 41 | 926 → 927 |
| percussion photocopy | 17,228 → 17,228 | 2022 → 2022 | 270 → 270 | 34 → 34 | 1025 → 1025 |
| generated clean | 4,827 → 4,827 of 4,831 | 1132 → 1132 of 1136 | 4 → 4 | 0 → 0 | 81 → 81 |
| generated photocopy | 4,824 → 4,824 | 1129 → 1129 | 7 → 7 | 0 → 0 | 112 → 112 |
| repeats clean | 2,431 → 2,431 of 2,713 | 313 → 313 of 360 | 41 → 41 | 3 → 3 | 221 → 221 |
| repeats photocopy | 2,435 → 2,435 | 315 → 315 | 37 → 37 | 5 → 5 | 234 → 234 |
| **piano (real paper)** | **5,075 → 5,107 of 5,691** | 591 → 595 of 788 | 207 → 203 | 49 → 46 | 608 → 617 |

No piece is worse on any of the four measures on any set. Two piano systems
moved: 68 → 83 of 123 notes and 34 → 51 of 77. Each change that newly fired,
against the key:

| what fired | where | against the key |
|---|---|---|
| rhythm: triplets written in | piano, 4 bars on 2 systems | 4 better, 0 same, 0 worse; all 4 exact after (9 → 18 of 18, 12 → 18, 6 → 11 of 11, 0 → 12 of 12): +32 notes |
| witness: different notes read from written | piano, 2 bars | both wrong bars, wrong before too |
| witness: a tuplet written and no figure seen | piano, 3 bars | 2 on bars that are right (implied triplets the file already had right), 1 on a system whose parts do not match the key's |
| witness: a tuplet bracket seen and set aside | percussion clean, 1 bar | a wrong bar |
| engines-differ on the 2 rewritten bars of one system | piano | reworded (the main reading now has the triplets); the bars are now right |
| frame (time, clef, plain tuplet), repeat signs | none | nothing fired on any newly lined-up bar of any set |

So the whole gain is the rhythm rebuild reaching four bars it could not see,
and the cost is two doubts on right bars.

It is much less than the 10 bars and 111 notes "A bar's rhythm" put on the
line-up, and the reason is in the bars: the systems now line up, the rebuild
runs on every bar of them, and it does there what it does elsewhere. Four of
the thirteen systems hold tuplets. In the first (111 tuplet notes in the
key) two bars were rewritten, two more were already right, one bar's 21
heads fill the bar in no single way, and one holds 18 heads against 12 notes
in the file and does not pair. In the second (63) two bars were rewritten and
the heads of the other two fill the bar in no single way. In the third (10)
the two figured bars rebuild as the file has them. The fourth scores 0 of 40
against its key before and after, which is not a rhythm fault and was not
looked into. Those bars now belong to that section's rows about heads that do not fill
the bar or do not pair, not to "does not line up".

**The tools** (`percussion.py --two`, `roundtrip.py --two`, `repeats.py`, on
the `-line` copies of the caches, nothing read fresh; this time run on the
tree *before* any production file was touched, and again after):

| tool | before | after |
|---|---|---|
| percussion clean | 17,193 of 18,319; 2022 of 2475 bars | the same |
| percussion photocopy | 17,228; 2022 | the same |
| generated clean | 4,827 of 4,831; 1132 of 1136 | the same |
| generated photocopy | 4,824; 1129 | the same |
| repeats clean | 2,431 of 2,713; 313 of 360; 221 doubts | the same |
| repeats photocopy | 2,435; 315; 234 doubts | the same |

Each is the offline figure to the note, and the baseline the last section
left. The only line of the six outputs that differs is one marimba part's
doubts, 116 to 117 (the bracket set aside, above). The piano systems have no
tool; their figures are the offline chain, run from a patched copy of the
source while the tools' "before" was still running and again from the live
tree afterwards, with the same totals.

### The real fleet, counts only

Cached readings, read-only, the live chain with the new module off and on.

| case | pages usable, first reading | staff-bars | bars whose notes changed | doubts |
|---|---|---|---|---|
| timpani, war, castell, festival | all, as before | | 0 | unchanged |
| prismatic (the crooked scan) | 0 → 1 of 1 | 0 → 95 | 0 | 55 → 56 |
| the part whose file is Audiveris's (one staff read as two parts) | 0 → 4 of 4 | 0 → 110 | 0 | 227 → 227 |
| the bound score (file is Audiveris's) | 0 → 0 of 4 | | 0 | 168 → 168 |
| the seven-page score | 5 → 5 of 7 | 672 | 0 | 496 → 496 |
| **all eight** | **11 → 16 of 22** | 1092 → 1297 | **0** | +1 |

No bar of any fleet file changed. The one new doubt is on the crooked scan,
bar 59, "the file writes a tuplet in this bar and copisteria saw no tuplet
number or bracket printed in it", and it was looked at beside the page: a
cymbal and drum struck together, a quarter rest, eight sixteenths, no figure
anywhere; the file has the first three as a triplet. The doubt is right and
the tokens are that bar's (two quarter heads at one x, a quarter rest, eight
sixteenths under two beams). On the four pages of the part whose file is
Audiveris's the line-up is used by nothing that reaches the file.

### Tried or considered, and not done

- **Note values alone as the check** (the witness's own comparison): a
  line-up one bar late tied the right one on 29 of 643 pages. Places from the
  bar's lowest note were added; 14.
- **Lines from the boxes instead of the marks.** A measure token has no box,
  so a line cannot be read off the geometry directly; what stands in the bar
  has, and that is check (b), not the rule.
- **Dealing one system's bars out evenly whatever the marks say.** It would
  add one page (a marimba's last, clean and photocopy, 4 bars on 2 staves:
  a sliver of a bar before each clef, both marks a bar late), and there it
  would be right. One engraved page is no ground; refused.
- **Placing a fragment's bars.** The writer chose the staff by clef, label
  and brace; the notes could say which, and with one note to a bar "same
  place from the lowest" is no test at all. Left out: 9 to 12 staff-bars a
  system on the piano crops, none of them music the key has.
- **A system whose staves hold different numbers of bars** (one piano
  system: 3, 3 and 1), **one staff with fewer bars read than written** (two
  second readings), and **the two scores whose staves are not the file's
  parts** (6 fleet pages; for one of them the file is Audiveris's anyway):
  no arrangement the counts allow, or dozens (15, 28 and 90 on three pages
  of the bound score, several of them agreeing with the notes) -- refused.
- `two_engines.bar_confidences`, which orders the review list, still uses
  the old test and gives a refused page no confidences. Not touched: it
  changes no file, and the order was measured with it as it is.

**What this is not.** The piano gain is four bars on two systems. The 12
piano systems newly lined up are one kind of paper and one kind of fault
(single systems cut from a page, so a fragment at the edge is common there
and will be rarer on whole pages; a change of clef in mid-line will not be).
The fleet has no key: five more pages usable and no bar changed is a count.

**Fifth deploy, 2026-11-13: the offers taken on a choice, the partial
line-up, the second engine's bar once only.** Live tree first: suite 690,
vitest 33; percussion clean 17,193 of 18,319 and generated clean 4,827 of
4,831, unchanged as the line-up's own runs said (its gain is on the real piano
systems, 5,075 → 5,107, measured offline by its agent and not rerun here).
`sheeets-smoke` 690 passed, stack 60 redeployed, bundle `index-DTArH64A.js`.
Rhythm offers on pieces read before this deploy have no button until the
piece is read again: the page's reading was not kept before.

## Held-out piano systems (2026-11-13)

Every rule added to the two-engine chain since 2026-11-12 was measured on the
same 100 real piano systems, and the figure quoted for them rose from 4,911 to
5,107 of 5,691 notes while it was being measured. That is tuning on the test
set. This section reads 100 systems no rule has seen and scores the same chain
on them. Measurement only: no production code and no test was changed.

**The short of it.** On unseen systems the chain is worth **22 notes in
5,453, not 196 in 5,691**: Copisteria alone 0.895, the finished file 0.899.
The rhythm rebuild and the partial line-up, which are 177 and 32 of the 196
notes on the first hundred, change the score of no bar here. No rule is net
harmful. What holds up unchanged is the *listing*: wrong bars with no doubt on
them, and the review order. What does not hold is "every bar the engines agree
on is right": 10 of 285 are wrong here.

### The set, fixed before anything was read

- **Dataset**: OLiMPiC scanned, as before (`fleet/datasets/olimpic-scanned/`,
  read only): piano systems cut from IMSLP scans of printed songs, the key
  from OpenScore Lieder.
- **Rule** — the first hundred's own, moved to the other split, so the two
  sets are drawn the same way: `samples.test.txt`; one system from each of
  its 100 songs; songs sorted by id; a song at an even place (from 0) gives
  its first system in sorted order, a song at an odd place its middle one
  (`items[len // 2]`). Nothing is random, so there is no seed. The list was
  written to a file before the first engine started.
- **Splits**: the first hundred are from **dev** (the same rule over
  `samples.dev.txt` gives exactly the 100 folders of `fleet/work/olimpic` and
  of `work/olimpic-multi` — checked), the held-out hundred from **test**, which
  nothing here had read.
- **Disjoint, checked by id**: 0 of 100 system ids shared; 0 songs shared; 0
  of the held-out songs occur anywhere in the dev list (the dataset splits by
  song: 100 and 100, none in both).
- 81 of the 100 are a page's first system (77 of the first hundred).
- This set is now spent as far as any rule is tuned on it. The test split
  has 1,393 more systems, but all from these same 100 songs.

### How they were read

As the first hundred: Copisteria on the crop as it came (`plain`, not
`deskew`), Audiveris three ways (`levels-fit25`, `-fit30`, `-fit20`),
Copisteria's small detector (`--detector 2m`, `plain`) for every system. Into
`work/olimpic-heldout/<id>/first`, `second`, `again`; nothing written under
`fleet/`. Audiveris 5.6.2 as pinned.

- **Failures, kept in the set**: Audiveris read nothing on 3 systems
  (5656522_p1-s1, 5837811_p3-s1, 5840228_p1-s1; also 3 on the first hundred);
  Copisteria read all 100 both times. On 10 more systems the engines found
  different numbers of staves (9 times 3 against 2, once 2 against 1), so no
  bar was compared: 13 systems unchecked, 16 on the first hundred. Copisteria
  read a third staff on 13 (the fragment of the vocal line; dropped before
  scoring, as always: 14 on the first hundred).
- **Time**, two systems at once with other work on the GPU: 53 minutes by
  the clock, 6,191 engine-seconds. Copisteria 10.9 s a system (median; 8.5
  to 20.9), Audiveris's three readings 39.7 s (14 to 70), the small detector
  8.3 s (6.1 to 18).

Scored offline as "Wrong bars by cause" describes: the live
`read_with_two_engines` with `transcribe` replaced by a loader of the cached
readings, `notes.compare` against the dataset's MusicXML. The harness gives
the first hundred's published figures to the note (4,911; 5,107 of 5,691;
595 of 788; 203 wrong; 46 unlisted). A rule is switched off by replacing its
function for one run (`take_fuller_bars`, `take_second_readings`,
`frame.as_printed`, `rhythm.as_read`, `take_agreed_rhythms`,
`dropped_bars.find`, `repeat_signs.written_out` and `fill`,
`lineup.partly`). With all of them off the notes are Copisteria's own on both
sets, so the list is complete.

### The two sets side by side

"Unlisted" is a wrong bar with no doubt of any kind on it.

| | first 100 (dev; tuned on) | | | | held-out 100 (test) | | | |
|---|---|---|---|---|---|---|---|---|
| | notes right | bars exact | wrong bars | unlisted | notes right | bars exact | wrong bars | unlisted |
| Copisteria alone, as written | 4,911 / 5,691 (0.863) | 571 / 788 | 227 | 219 | 4,880 / 5,453 (0.895) | 596 / 816 | 224 | 222 |
| Audiveris alone, three readings | 3,045 (0.535) | 337 | 417 | | 3,173 (0.582) | 352 | 443 | |
| **the chain as shipped** | **5,107 (0.897)** | **595** | **203** | **46** | **4,902 (0.899)** | **604** | **216** | **44** |
| what the chain adds | +196 | +24 | −24 | | **+22** | **+8** | **−8** | |
| *the chain with one rule off:* | | | | | | | | |
| no fuller bar | 5,105 | 593 | 205 | 46 | 4,900 | 603 | 217 | 44 |
| no second reading taken | 5,102 | 591 | 207 | 46 | 4,889 | 598 | 222 | 44 |
| no frame (time, clefs, plain tuplets) | 5,096 | 591 | 207 | 46 | 4,895 | 603 | 217 | 44 |
| — clefs alone off | 5,096 | 591 | 207 | 46 | 4,901 | 604 | 216 | 44 |
| no rhythm rebuild | 4,930 | 582 | 216 | 47 | 4,902 | 604 | 216 | 44 |
| — triplets not written in | 4,937 | 585 | 213 | 46 | 4,902 | 604 | 216 | 44 |
| — printed values not written in | 5,100 | 592 | 206 | 46 | 4,902 | 604 | 216 | 44 |
| no agreed rhythms | 5,107 | 595 | 203 | 46 | 4,902 | 604 | 216 | 44 |
| no dropped bars put in | 5,107 | 595 | 203 | 46 | 4,902 | 604 | 216 | 44 |
| no repeat signs written out | 5,107 | 595 | 203 | 46 | 4,902 | 604 | 216 | 44 |
| no partial line-up | 5,075 | 591 | 207 | 49 | 4,902 | 604 | 216 | 45 |
| all of them off | 4,911 | 571 | 227 | 50 | 4,880 | 596 | 224 | 45 |

Copisteria by itself is three points better on the held-out set than on the
first (0.895 against 0.863), so the two finished figures being alike (0.899,
0.897) is a coincidence of two different sets and not the chain holding up:
the gain is 0.4 of a point here against 3.4 there.

### Each rule, bar by bar

The bars (one staff's bar of the key) whose notes differ between the chain
and the chain without the rule. Better is more of the key's notes; with the
same number, fewer notes the key lacks. One rule off at a time, so a rule
that feeds another is charged with both: without the frame the second
reading is not framed either, and 6 of the frame's 7 held-out notes are a bar
`take_second_readings` then no longer takes.

| rule | first 100: bars changed | better / same / worse | notes | held-out: bars changed | better / same / worse | notes |
|---|---|---|---|---|---|---|
| fuller bar | 2 | 2 / 0 / 0 | +2 | 3 | 2 / 0 / **1** | +2 |
| second reading taken | 5 | 5 / 0 / 0 | +5 | 7 | 6 / 0 / **1** | +13 |
| frame | 4 | 4 / 0 / 0 | +11 | 3 | 2 / 1 / 0 | +7 |
| — clefs alone | 4 | 4 / 0 / 0 | +11 | 2 | 1 / 1 / 0 | +1 |
| rhythm rebuild | 14 | 14 / 0 / 0 | +177 | 2 | 0 / 2 / 0 | 0 |
| — triplets written in | 11 | 11 / 0 / 0 | +170 | 0 | | 0 |
| — printed values written in | 3 | 3 / 0 / 0 | +7 | 2 | 0 / 2 / 0 | 0 |
| agreed rhythms | 0 | | 0 | 0 | | 0 |
| dropped bars | 0 | | 0 | 0 | | 0 |
| repeat signs | 0 | | 0 | 0 | | 0 |
| partial line-up | 4 | 4 / 0 / 0 | +32 | 0 | | 0 |
| all together | 26 | 26 / 0 / 0 | +196 | 15 | 10 / 3 / 2 | +22 |

- **No rule is net harmful on the held-out set.** Two bars are worse, both
  by one note the key does not have, and neither rule's count of right notes
  falls:
  - *fuller bar*, 6686592_p1-s1, lower staff, bar 2: Copisteria had all ten
    notes and no other; Audiveris's bar, taken, has the ten and an A2 quaver
    on the second beat besides. An exact bar made inexact. The rule's record
    on real paper is now 4 better and 1 worse (it was 2 of 2).
  - *second reading taken*, 6570192_p2-s1, lower staff, bar 17: the first
    reading lacked the fourth quaver; the second reading, which Audiveris
    agrees with, has it as B flat where the key has B double flat. Five of
    six right before and after, one wrong note where there was a gap. Its
    record on real paper is 11 better and 1 worse.
- **The rhythm rebuild does nothing here.** No bar of triplets is written in
  (11 on the first hundred, 170 notes); two bars are written at their
  printed values and are as wrong after as before (3 of 7 and 2 of 4 right);
  five more are offered and left. The held-out key has 34 staff-bars with a
  tuplet in them (52 in the first hundred): 8 are exact as Copisteria wrote
  them and 8 in the finished file (17 and 27 there). Of the 26 wrong, 10 have
  the key's pitches at other times, which is what the rule is for, and it
  took none of them. The +177 was 14 bars on eight systems of the first
  hundred (78 of the notes on one), and nothing of the kind is written in
  on the next hundred.
- **The partial line-up** changes no note here and lists one more wrong bar
  (unlisted 45 without it, 44 with); on the first hundred it was 32 notes.
- **Agreed rhythms, dropped bars and repeat signs** change no bar on either
  set of piano systems; their measurements are all on engraved percussion.
- The frame's own held-out change is one clef on one system (6716614_p1-s3,
  two bars, one note better).
- Eight systems are better for the chain and none is worse in notes right
  (15 and none on the first hundred); 35 systems have every note right, 33
  as Copisteria wrote them (34 and 29).

### Bars the two engines agree on

A staff's bar the engines were compared on (`engine_disagreements`, after the
frame), judged in the finished file. "A second engine" counted whole bars of
both staves on the unframed reading and found 90 agreed, none wrong.

| | first 100 | held-out |
|---|---|---|
| agree, right | 254 | 275 |
| agree, **wrong** | 2 | **10** |
| differ, right | 263 | 294 |
| differ, wrong | 153 | 169 |
| systems with no bar compared | 16 | 13 |

So 3.5 % of agreed bars are wrong on unseen systems (10 of 285), against
0.8 % on the first hundred, and "below about 3 %" was optimistic. What both
engines get wrong the same way, read off the ten: a note missing from both
(four bars: a low whole note three bars running on one system, one quaver),
an octave (two: a whole right-hand bar an octave low, one low C an octave
high), an accidental (A natural read as A flat three times in a bar), a
length (a crotchet read dotted), two notes half a beat early, and triplets
no figure prints read as plain quavers by both. Five of the ten sit in a
measure with no doubt of any kind. Of the 44 unlisted wrong bars 35 are in
the 13 systems nothing was compared on and 9 in systems that were compared;
on the first hundred 44 and 2.

### The review order

`review_order` over the open `engines-differ` bars, "the file's bar is
wrong" as the thing ranked, pairs within a system:

| | first 100 | held-out |
|---|---|---|
| open bars, of them wrong | 398, 152 | 424, 167 |
| AUC, confidence alone | 0.607 | 0.639 |
| **AUC, the order as shipped** | 0.754 (435 pairs) | **0.748** (468 pairs) |
| second reading differs: wrong | 108 of 150 | 116 of 165 |
| second reading agrees: wrong | 38 of 236 | 49 of 251 |

The order holds: it was fitted on the first hundred and is as good on the
second.

### What this does and does not say

- It is **one dataset of one kind of real paper**: scans of printed piano
  music (song accompaniments from IMSLP), cut into single systems, the
  vocal staff cropped off above and often leaving a fragment. Not whole
  pages, not parts, not percussion, not manuscript; the fleet still has no
  key.
- The first reading is the crop as it came, where `sheeets transcribe` now
  reads `deskew`; the same on both sets, so the comparison is fair and
  neither is exactly what ships.
- A hundred systems is small for rules that fire on a handful of bars: "0
  better, 0 worse" for the rhythm rebuild says it did not recur, not that
  it never will, and one worse bar in three is not a rate.
- The engraved sets (percussion, generated, repeat signs) were not read
  again; they have no held-out half, and every rule that shows nothing here
  was measured mainly on them.
- **Left exactly as found.** Nothing was tuned on these systems. Things a
  later session might look at, with a *third* set to check them on: the two
  worse bars above; why 10 bars of the key's pitches at other times in
  tuplet bars draw no rebuild; an octave both engines misread.

The readings are in `work/olimpic-heldout` (gitignored); the selection list,
the harness and the per-bar results were scratch files of the session and are
not in the tree.

## Systems nothing was compared on (2026-11-13)

"Held-out piano systems" ended on a count: of the 44 wrong bars with no doubt
of any kind on them, 35 sat in 13 systems the engines were never compared on
(first hundred: 44 of 46 in 16).  `compare_engines` gave up when the two files
held different numbers of staves, and said one thing about the whole file; a
second engine that read nothing left a warning and no doubt at all.  This
section is what was done about that.  **Doubts only: no note of any file
changes**, checked byte for byte on every set below.

**The short of it.** Staves are now matched by the notes they share and the
matched ones compared bar by bar; a staff with no match, and a file the second
engine did not read, is said to be unchecked a line at a time and counted; and
where nothing checked a bar, Copisteria's own second reading lists the bars it
reads differently.  Wrong bars with nothing said about them: **46 to 3** on
the first hundred, **44 to 9** on the held-out hundred (run once, after the
design was fixed).  The price is doubts on right bars: about half of the
newly listed bars on a staff of the key are right, on both hundreds (38 of 78
and 26 of 55).

### Census: what "not compared" was

First hundred (`fleet/work/olimpic`, second readings `work/olimpic-multi`),
16 systems, 249 staff-bars written, 48 wrong bars against the key, 44 of them
with no doubt:

| what differs | systems | wrong bars | unlisted | what the sidecar said |
|---|---|---|---|---|
| Audiveris read nothing | 3 | 4 | 3 | a warning; **no doubt** |
| 3 staves against 2: Copisteria wrote the fragment of the vocal line above as a part of its own (one staff) and the piano as a part of two; Audiveris wrote the piano only | 9 | 23 | 21 | one `engines-differ` with no bar |
| 3 against 2: Copisteria wrote three one-staff parts (the piano's staves not joined, one of them read twice or split) | 3 | 17 | 16 | the same |
| 2 against 1: Audiveris read one staff of the piano's two | 1 | 4 | 4 | the same |

The other doubts those 16 systems carried were about other things: 21
`bar-length` (empty bars at the end of a line, mostly), 14 `cut-off-line`, 8
`printed-signature`, 6 `detections-differ`, 16 `text`.  The held-out hundred
(looked at only after the run below): 3 read nothing, 8 + 1 three against
two, 1 two against one; 37 wrong, 35 unlisted.

Engraved sets (caches read only; `work/percussion-multi`, `roundtrip-multi`,
`repeats-next`):

- **Percussion**: 8 of 86 files not compared (5 clean, 3 photocopied), 295
  staff-bars, all the same thing: one staff to a line, which Audiveris wrote
  as 2, 3 or 4 **parts**, one for each label it read beside a line ("B.D." /
  "Bass Drums"), each part resting where another plays.  `join_one_instrument`
  had refused to join them because the labels are not one instrument's.  In
  every bar at most one of the parts holds notes.  Two more files (one piece,
  clean and photocopied): Audiveris read nothing; 2 bars and 1.
- **Generated (sixteen cases) and repeat signs (nine)**: none, clean or
  photocopied.
- No page of any set was unread by Audiveris inside a file it otherwise read.

Fleet (`fleet/out/transcribe/two-frame`, caches `fleet/work/two-*`, counts
only): of the eight cases six are compared on **every** staff-bar they hold
(99, 960, 85, 97, 306, 68) and two are Audiveris's file because Copisteria's
parts came apart (`uneven_grouping`; 103 and 1,026 staff-bars, one
`second-engine-wrote` doubt each).  No stave mismatch, no unread page, no
second engine silent.  So this hole was the piano systems' and the percussion
benchmark's, and nothing on the fleet moves (below).

### The matching rule, and its check

`match_staves(mine, theirs)`: a staff of the file and a staff of the second
engine are the same staff when the notes they share (same time, length and
spelling; bars paired by `pair_bars`) are

- at least **5**,
- at least **a fifth** of the notes of whichever staff holds fewer, and
- at least **3 times** what either shares with any other staff;

and all matches found must run top to bottom in both files, or none is used.
Notes only: a pitch is spelled under its clef, so shared notes are the same
clef.  A staff that fails is left out, so of two close pairings neither is
taken.  `as_one_staff` is the other case: where the file has one staff and
the second engine's staves never hold notes in the same bar, they are one
staff written as several parts, and are compared as one.

**The check**: every file the engines read with the *same* number of staves,
where the right answer is each staff with itself.  Three ways: all staves
together; one of the second engine's staves alone against all of the file's
(the 2-against-1 case); one of the file's alone against all of the second
engine's.

| set | files | staves | matched (each way) | matched with another staff |
|---|---|---|---|---|
| first hundred piano systems | 84 | 168 | 123 | **0** |
| engraved percussion, two staves | 18 | 36 | 36 | **0** |
| generated, two to six staves | 12 | 40 | 40 | **0** |
| fleet (the one case of three staves) | 1 | 3 | 1 | **0** |

What the three numbers are there for: among those files the best-scoring
staff for one of Audiveris's was *not* the staff itself 5 times, always where
its reading of the right staff shared nothing with it, and the wrong staff
then shared 1 to 3 notes.  With "2 notes, 1.5 times any rival" as the whole
rule a staff alone was matched wrongly twice; with 3 notes and no share
asked, once; with the factor of 3 alone, 7 times over the three ways.  Either
of "5 notes" and "a fifth" alone removes all of them; both are kept.  The
largest count shared by two *different* staves was 11 on piano, 22 on a
generated band score and 72 on the fleet's three-staff case, which is what
the factor of 3 is for.

On the 13 first-hundred systems with staves that differ, the rule compares
all 13 on at least one staff: in the nine with a vocal fragment both piano
staves matched (8) or one (1), and the fragment is left; of the three with
three one-staff parts, two parts matched in two and one in the third; the
2-against-1 matched its one.  Held against the key afterwards (which staff
of the key each matched staff shares most with): 22 of the 23 matched pairs
are the same staff of the key; the 23rd is an upper staff Audiveris read in
plain eighths where the key has triplets, so that it shares one note with
the key at all, and 23 with the file's upper staff, which is the staff it
is.  Held-out, looked at after the run: 13 of 13.

### What the sidecar says now

- **Matched staves**: `engines-differ` bar by bar, exactly as when the counts
  agree, with Audiveris's bar as the suggestion, the confidence, and the
  second reading's mark where it has the same staves.  One `engines-differ`
  on the whole file says how the staves were matched and which were not.
- **A line of a staff nothing checked**: one `not-checked` doubt at its first
  bar, naming its bars ("bars 1 to 6 of this line (6 bars, staff 1) have
  not been checked against a second engine: ...").  One a line, not one a
  bar: nothing is known about any one of them.  A page Audiveris could not
  read keeps the one doubt it had.
- **The count**: `readings.bars_unchecked` in the sidecar beside
  `bars_compared`, in the same unit (a staff's bar); the summary line says "N
  bar(s) not checked by a second engine", and the review screen "checked by
  audiveris on 40 bars; 12 bars not checked by it".  Before, a file compared
  on one staff of three would have said "checked on 40 bars" and stopped.
- **`second-reading-differs`**: on a bar nothing checked, where Copisteria's
  second reading (`--detector 2m`) holds other notes than its first, with
  that reading as the suggestion.  `read_again` now also runs when bars went
  unchecked, not only when the engines differ on a bar; about 20 s a page,
  and only on files that have such bars.  Nothing is taken from it.
- The second engine reading nothing is now `not-checked` doubts for every
  line as well as the warning.

### First hundred (dev; the set this was designed on)

Offline, as "Held-out piano systems" describes: the live chain over the
cached readings (copies; `fleet/work/olimpic` untouched), scored with
`notes.compare` against the dataset's keys.

| | before | after |
|---|---|---|
| wrong bars | 203 | 203 |
| wrong, some doubt on the bar | 157 | 195 |
| wrong, no doubt on the bar, in a line said to be unchecked | — | 5 |
| **wrong, nothing said** | **46** | **3** |
| doubts | 633 | 750 |
| staff-bars compared | 672 | 802 |
| staff-bars counted unchecked | — | 119 (47 on a staff of the key) |
| MusicXML files changed | | **0 of 100** (sha256) |

The 117 added doubts, and where the per-bar ones sit ("a staff of the key":
the vocal fragment Copisteria wrote is in no key, so a doubt on it cannot be
scored; it is a doubt on notes that should not be in the file at all):

| added | doubts | on a wrong bar | on a right bar | on the fragment staff |
|---|---|---|---|---|
| `engines-differ` on a bar | 70 | 34 | 33 | 3 |
| — second reading differs too | 22 | 19 | 3 | |
| — second reading agrees | 39 | 14 | 22 | 3 |
| — second reading has other staves, unmarked | 9 | 1 | 8 | |
| `second-reading-differs` | 27 | 6 | 5 | 16 |
| `not-checked` (a line each) | 20 | | | |

So the newly listed bars are right about half the time (34 of 67), which is
what `engines-differ` is on the systems that were always compared (153 wrong
of 416), and the review order puts the likely ones first as before (19 of 22
where the second reading differs too).  The 3 left with nothing said: two
were always in compared systems (bars the engines agree on and both got
wrong) and one is a bar of a newly compared staff that the engines agree on.

### Held-out hundred, once

Run once, with the code as it is now, after the rule and its numbers were
fixed on the first hundred (`work/olimpic-heldout`, a copy).  Nothing was
changed afterwards.

| | before | after |
|---|---|---|
| wrong bars | 216 | 216 |
| wrong, some doubt on the bar | 172 | 199 |
| wrong, no doubt on the bar, in a line said to be unchecked | — | 8 |
| **wrong, nothing said** | **44** | **9** |
| — of them in the 13 systems | 35 | **0** |
| doubts | 628 | 716 |
| staff-bars compared | 753 | 803 |
| staff-bars counted unchecked | — | 137 (80 on a staff of the key) |
| MusicXML files changed | | **0 of 100** |

| added | doubts | on a wrong bar | on a right bar | on the fragment staff |
|---|---|---|---|---|
| `engines-differ` on a bar | 23 | 5 | 15 | 3 |
| `second-reading-differs` | 45 | 24 | 11 | 10 |
| `not-checked` (a line each) | 20 | | | |

It disappoints in one way and not in another, and both are reported as they
came.  **Fewer systems match**: 8 of the 13 are compared on some staff (13 of
16 before).  Three are Audiveris reading nothing; in the other two it read
4 bars where the file has 9, and 18 notes (one staff under a G clef on the
first line) where the file has 58, and no staff shares enough.  And **the matched staves list fewer wrong bars**: 5 of 20
newly listed bars are wrong where it was 34 of 67.  What carries the held-out
result is the second reading on the unchecked bars: of 80 unchecked bars on a
staff of the key it differs on 35 and 24 of those are wrong, against 8 wrong
of the 45 it reads the same (first hundred: 6 of 11 against 5 of 36).  That
signal was already known to hold on held-out data ("The review order"), and
here it is the only witness there is.

### Engraved sets

Through the tools, on copies of the caches (`work/percussion-staves`,
`roundtrip-staves`, `repeats-staves`), before and after the change; never
`--fresh`.  A wrong bar is "flagged" by the tools if any doubt names its bar,
so a `not-checked` doubt flags the first bar of its line and no other.

| set | input | wrong bars | bars some doubt names | wrong and not named | notes right | files changed |
|---|---|---|---|---|---|---|
| percussion (43 pieces read) | clean | 271 | 779 → 862 | **41 → 27** | 17,193 → 17,193 | 0 of 43 |
| | photocopy | 270 | 845 → 923 | **34 → 28** | 17,228 → 17,228 | 0 of 43 |
| generated (16) | clean | 4 | 46 → 46 | 0 → 0 | 4,827 → 4,827 | 0 of 16 |
| | photocopy | 7 | 73 → 73 | 0 → 0 | 4,824 → 4,824 | 0 of 16 |
| repeat signs (9) | clean | 41 | 128 → 128 | 3 → 3 | | 0 of 9 |
| | photocopy | 37 | 139 → 139 | 5 → 5 | | 0 of 9 |

All 136 MusicXML files the tools wrote are byte for byte what they were.  The
generated and repeat-sign cases have no file of the kind and nothing in them
moves.  On percussion it is ten files:

- **The eight written as parts** (`as_one_staff`): 295 bars now compared, 118
  agreed.  159 bars newly listed, **18 of them wrong, and those are all 18
  wrong bars of these files that no doubt had named** (12 clean, 6
  photocopied).  The other 141 are right bars.  One file accounts for the
  shape of it: on a one-line bass-drum part Audiveris writes nearly every
  head a step higher than Copisteria (`x:A5` where the file has `x:G5`), so 42
  of 44 bars differ and 5 are wrong.  Two files are the other way (51 bars,
  49 agreed, the 2 listed both wrong; 34 bars, all agreed).  This is what
  `engines-differ` costs on engraved percussion in general, more so: 11 % of
  these listings are wrong bars against 29 % of all bars named on the set.
- **The two Audiveris read nothing on** (one snare piece, 2 bars and 1): a
  `not-checked` doubt each; the second reading, now made for them, lists 2
  bars clean, both wrong and neither named before, and 1 photocopied that
  another doubt named already.

### The fleet, counts only

The live chain over copies of the eight cases' cached readings
(`fleet/work/two-*`), before and after: **no bar moves.**  Every one of the
eight files is byte-identical and carries the same doubts, kind for kind
(74, 496, 84, 227, 55, 168, 59, 81).  `bars_unchecked` is 0 on the six
Copisteria wrote, where every staff-bar was compared before as now.  The two
files Audiveris wrote (`uneven_grouping`) are a whole file one engine read
alone, said by their one `second-engine-wrote` doubt; they are not counted as
unchecked and nothing here touches that path.  So on real paper this has been
shown on piano systems only.

### Rejected, or considered and not done

- **Matching by clef as well as by notes.**  Not used.  Audiveris named a G
  clef on the first line and one on the third on a system whose two staves
  share 13 and 8 notes with the file's two; a clef test would have refused
  it, and shared notes already mean the same clef where it matters.
- **Smaller thresholds.**  Measured above: 2 or 3 shared notes with no share
  asked match a staff with the wrong one; the factor of 3 by itself does not
  stop it.
- **Matches that cross.**  Refused outright, all of them: none occurred on
  the 23 piano systems of the two hundreds whose staves differ in number.
- **One `not-checked` doubt a bar.**  119 and 137 doubts on the two hundreds
  for bars about which nothing is known, against 20 lines each; the count is
  in `bars_unchecked` instead.
- **Putting a page Audiveris could not read under the same doubts.**  Left
  with its one page doubt (tests pin it and it points at the page); its bars
  are in `bars_unchecked` and the second reading lists the ones it differs
  on.  No set here has such a page.
- **Forgiving a constant offset of one line between the engines** on a
  percussion staff, which is most of the 141 right bars listed above.  Not
  done: every forgiveness so far was measured against keys first ("What the
  engines differ on") and this one has not been.
- **Taking anything on the strength of a matched staff.**  `take_fuller_bars`,
  `take_second_readings`, `take_agreed_rhythms` and `dropped_bars` still do
  nothing when the staves differ in number, which is why no note changes.
  They could use the matching; that is a change to notes and wants its own
  measurement, on systems neither hundred has.
- `repeat_signs.forgive` took a doubt off by the second engine's bar *in the
  same row*; with other staves that is another staff, and it now takes
  nothing off there.  Before today no such file had a doubt to take off.

### Found and left alone

- `second_reading_marks` and `checker_marks` mark nothing where the reading
  has other staves than the file: 9 of the 70 bars newly listed on the first
  hundred have no second-reading mark, so they sort by confidence alone.
- `repeat_signs.fill` and `second_saw` pair the two files' staves by their
  place even when the counts differ.  As before; not looked into.
- The review app offers "Use the other engine's bar" on a newly listed bar
  as on any `engines-differ` with a suggestion, and `decisions.other_bar`
  refuses it (the files hold different numbers of staves), so the press comes
  back with the sentence saying so.  Not changed.
- The fragment of the vocal staff that Copisteria writes as a part of its own
  is in the file, on most of these systems.  Its lines are `not-checked`
  and 16 + 10 of the `second-reading-differs` doubts are on it; nothing
  removes it or says "this staff is not the piano's" (the `cut-off-line`
  doubt says a line is cut by the image's edge).
- The mirror of `as_one_staff` (the *file* holding several parts that never
  play together, the second engine one staff) did not occur and is not done.
- The review screen was not put beside a scan for this change; the summary
  line and the two new sentences are covered by vitest only.

The first hundred's and the held-out hundred's readings were copied to a
scratch folder and read there; `fleet/` and `work/olimpic-heldout` were not
written to.  The engraved copies are `work/percussion-staves`,
`work/roundtrip-staves` and `work/repeats-staves` (gitignored; about 6 GB,
safe to delete).  The harness and the per-bar results were scratch files of
the session and are not in the tree.

### The sixth deploy (2026-11-13)

Image `e3703df60f5a`, 704 tests in the smoke run, bundle `index-C_bIE4lU.js`,
health OK. Checked on the live tree from cache before it went: generated clean
4,827 of 4,831 and percussion clean 17,193 of 18,319 (2,022 of 2,475 bars),
both as before. The work copies of every earlier experiment were deleted
(73 GB); `work/*-multi`, `repeats-next` and the two `olimpic-*` folders stay.
Not looked at: the review screen with a `not-checked` doubt beside a scan.

## A fresh hundred, and where the wrong notes are (2026-11-13)

Both hundreds of piano systems are spent: the first was tuned on, the second
was read once to see whether the tuning held.  This section reads a third
hundred, says what the chain is worth on it, takes every wrong bar of the
finished files apart by cause, and counts what the list of doubts costs a
person.  **Measurement only: nothing under `src/` or `app/` was changed, no
rule was touched on the strength of anything here.**

**The short of it.**  Copisteria alone 4,841 of 5,965 notes (0.812), the
finished file 4,993 (0.837): the chain adds 152, in 27 bars, 26 better, one the
same, none worse.  But 90 of the 152 are triplets written in on two systems of
songs where the same rule had already fired in the first hundred; in songs
where no rule had fired before it adds 60.  The largest thing found is not a
rule that exists: **six systems are written under a key signature that is not
the page's, 267 notes are lost in their bars, and on five of the six
Copisteria's own detections print the right signature and the sidecar already
says so** (`printed-signature`).  Under the printed signature those five files
would hold 144 more of the key's notes.  Of 762 doubts, 536 are
`engines-differ`, and 292 of those sit on a right bar.

### The set, and why it is not from a train split

- **OLiMPiC scanned has no train split.**  The archive (`fleet/datasets/
  olimpic-scanned/`, from github.com/ufal/olimpic-icdar24, as before) holds
  `samples.dev.txt` (1,438 systems of 100 songs) and `samples.test.txt` (1,493
  of 100 songs) and nothing else; the dataset's train set is the *synthetic*
  one, which is engraved, not scanned, and is not on this machine.  Nothing
  was downloaded.
- **So the fresh hundred is the rest of the dev split**: for each of the 100
  dev songs, sorted by id, the systems of that song that are not in the first
  hundred, sorted, and one taken with `random.Random(20261113)`, one
  `rng.choice` a song in that order.  Written to a file before the first
  engine started.
- **Disjoint by system, not by song.**  0 of the 100 ids are in
  `fleet/work/olimpic`, `work/olimpic-multi` or `work/olimpic-heldout`.  All
  100 songs are songs of the first hundred (another system of each); none is
  a song of the test split.
- **Why dev and not test.**  The test split's other 1,393 systems are from
  songs no rule has been tuned on.  Drawing the tuning set from dev leaves
  them as the only place a later rule can be checked on songs it has not
  seen.  The price is that today's "what the chain adds" is on songs the
  rules were tuned on, and it shows (below).
- **A different mix of systems**: 16 of the 100 are a page's first system (77
  and 81 of the first two hundreds, whose rule took a first system from every
  other song).  Page-first 700 of 871 notes right (0.804), the other 84
  systems 4,293 of 5,094 (0.843).
- **This is now the tuning set.**  A rule may be designed and measured on
  `work/olimpic-fresh`.  It is not evidence that a rule holds; that needs
  systems of the test split that are not in the held-out hundred, read once.

### How they were read

As the held-out hundred, with its harness (`run_engines.py`, the folder
changed; `hlab.py` and `score.py` imported as they are): Copisteria on the
crop as it came, Audiveris 5.6.2 three ways, Copisteria's small detector for
every system, into `work/olimpic-fresh/<id>/first`, `second`, `again`; scored
offline by the live `read_with_two_engines` over the cached readings against
the dataset's MusicXML.  Nothing written under `fleet/`.

- Audiveris read nothing on 2 systems (5079391_p3-s4, 6505088_p4-s4); the
  small detector read nothing on 2 (6001354_p1-s3, 6641170_p3-s3); Copisteria
  read all 100.  No bar was compared on 4 systems.  Copisteria wrote a
  fragment of the vocal staff on 8.
- 52 minutes by the clock with two systems at once, 6,193 engine-seconds:
  Copisteria 10.8 s a system (median), Audiveris's three readings 39.7 s, the
  small detector 8.4 s.

### The three hundreds side by side

| | first 100 (dev; tuned on) | held-out 100 (test) | **fresh 100 (dev songs, other systems)** |
|---|---|---|---|
| Copisteria alone | 4,911 / 5,691 (0.863) | 4,880 / 5,453 (0.895) | **4,841 / 5,965 (0.812)** |
| — bars exact, wrong bars | 571 / 788, 227 | 596 / 816, 224 | 525 / 808, 269 |
| Audiveris alone, three readings | 3,045 (0.535) | 3,173 (0.582) | 2,965 (0.497) |
| **the chain as shipped** | 5,107 (0.897) | 4,902 (0.899) | **4,993 (0.837)** |
| — bars exact, wrong bars | 595, 203 | 604, 216 | 548, 246 |
| what the chain adds: notes, bars exact | +196, +24 | +22, +8 | **+152, +23** |
| bars the chain changes: better / same / worse | 26 / 0 / 0 | 10 / 3 / 2 | **26 / 1 / 0** |
| doubts (open) | 750 | 716 | 762 (635) |
| wrong bars some doubt names | 195 | 199 | 238 |
| wrong, only in a line said to be unchecked | 5 | 8 | 4 |
| **wrong, nothing said** | 3 | 9 | **4** |
| staff-bars compared, agreed | 802 | 803 | 771, 230 |
| bars the engines agree on: wrong of all | 2 of 256 | 10 of 285 | 1 of 227 |
| review order, AUC (confidence alone) | 0.754 (0.607) | 0.748 (0.639) | 0.760 (0.687), 479 pairs |
| second reading differs: wrong | 108 of 150 | 116 of 165 | 151 of 202 |
| second reading agrees: wrong | 38 of 236 | 49 of 251 | 75 of 295 |

(The first two columns' doubt and unlisted figures are the ones "Systems
nothing was compared on" gives after its change; the agreed-bar and order
figures are from "Held-out piano systems", before it.)

This set is the hardest of the three as Copisteria reads it (0.812), and the
finished figure is six points under the other two.  The listing holds: 4
wrong bars of 246 with nothing said, one agreed bar wrong, the same order.

Each rule, one switched off at a time, bars judged by the key's notes held:

| rule | bars changed | better / same / worse | notes |
|---|---|---|---|
| fuller bar | 1 | 1 / 0 / 0 | +1 |
| second reading taken | 10 | 10 / 0 / 0 | +11 |
| frame (time, clefs, plain tuplets) | 0 | | 0 |
| rhythm rebuild | 17 | 16 / 1 / 0 | +142 |
| — triplets written in | 4 | 4 / 0 / 0 | +90 |
| — printed values written in | 13 | 12 / 1 / 0 | +52 |
| agreed rhythms, dropped bars, repeat signs | 0 | | 0 |
| partial line-up | 1 | 1 / 0 / 0 | +2 |
| all together | 27 | 26 / 1 / 0 | +152 |

- **The triplets are the same songs.**  The four bars of triplets written in
  are two systems (6389103_p1-s2, 80 notes; 4985990_p5-s3, 10), and both are
  songs where the rule wrote triplets in on the first hundred.  A song that
  prints unfigured triplets prints them on every system, so this is the rule
  finding the same music again, not finding new music.  It fired on no other
  song of the hundred (it fired on six songs of the first hundred, on none of
  the held-out).
- **The printed values are new songs**: 13 bars on 9 systems of 9 songs, none
  a song where it had fired before (it was 3 bars and 7 notes on the first
  hundred, 2 bars and nothing held-out): 12 better, 1 the same, 52 notes; 22
  of them on one system (5098678_p2-s2).
- **Second reading taken**: 10 bars on 8 systems, all better, all exact
  afterwards; 8 songs, none where it had fired on the first hundred.  With
  the held-out record that is 16 better and 1 worse on real paper outside
  the set it was designed on.
- Over the songs where no rule had changed a bar of the first hundred the
  chain adds 60 notes; the other 92 are three songs.
- The frame changes nothing here, though the frame is where this set is
  worst (below): what it sets is the time signature, a missing clef change
  and a figureless tuplet.  It does not set the key signature.

### Every wrong bar, by cause

As "Wrong bars by cause" (its `classify`, each bar to the first cause it
fits, in the table's order), with the pitch causes split finer and the key
signature added.  972 notes lost in 266 differences on 83 systems: 246 are a
bar of the file (3 of them on a staff the file lacks), 20 a bar of the key
the file has no bar for.  "Exact" is the other reading holding the key's bar
note for note, aligned with the key on its own; "would add" is the key's
notes that reading holds beyond the file's, summed over the bars where it
holds more, so it is an oracle: it assumes the better bar is known.  The
second reading is framed as the chain frames it.

| cause | bars | notes lost | extra notes | some doubt names the bar | Audiveris exact | second reading exact | either | Audiveris's bar would add | the second reading's would add | the better of the two | systems |
|---|---|---|---|---|---|---|---|---|---|---|---|
| bar not in the file | 23 | 174 | 0 | 0 | 7 | 1 | 8 | 98 | 37 | 123 | 9 |
| bar the key does not have | 8 | 0 | 36 | 8 | | | | | | | 4 |
| notes missing, the rest right | 23 | 47 | 0 | 21 | 7 | 2 | 9 | 14 | 7 | 20 | 19 |
| extra notes, the rest right | 47 | 0 | 134 | 46 | 14 | 1 | 14 | 0 | 0 | 0 | 28 |
| pitch: accidentals only | 16 | 30 | 30 | 16 | 5 | 3 | 8 | 9 | 7 | 15 | 11 |
| pitch: a step out | 7 | 7 | 7 | 7 | 2 | 1 | 3 | 2 | 1 | 3 | 5 |
| pitch: some notes an octave out | 1 | 1 | 1 | 1 | 0 | 1 | 1 | 0 | 1 | 1 | 1 |
| pitch: a third out at most | 2 | 2 | 2 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 2 |
| pitch: further out, or mixed | 8 | 26 | 26 | 8 | 1 | 1 | 2 | 4 | 12 | 13 | 7 |
| pitch: the whole bar moved (a clef) | 4 | 22 | 22 | 4 | 2 | 3 | 3 | 15 | 18 | 18 | 2 |
| pitch, under a clef that is not the key's | 20 | 72 | 72 | 19 | 2 | 3 | 3 | 6 | 22 | 23 | 11 |
| accidentals only, under a key signature that is not the key's | 18 | 133 | 133 | 18 | 7 | 0 | 7 | 48 | 51 | 99 | 5 |
| under a time signature that is not the key's | 1 | 6 | 10 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 |
| tuplet in the bar, rhythm wrong | 20 | 219 | 225 | 20 | 4 | 2 | 5 | 38 | 46 | 70 | 13 |
| rhythm only, the same pitches | 19 | 60 | 60 | 19 | 3 | 7 | 9 | 10 | 17 | 24 | 15 |
| fewer notes read, and others wrong | 24 | 119 | 68 | 24 | 9 | 2 | 10 | 72 | 26 | 81 | 13 |
| more notes read, and others wrong | 17 | 25 | 89 | 17 | 5 | 1 | 6 | 7 | 7 | 11 | 16 |
| the same count, pitch and rhythm both wrong | 8 | 29 | 29 | 8 | 2 | 2 | 4 | 11 | 10 | 20 | 7 |
| **all** | 266 | 972 | 944 | 238 | 70 | 30 | 92 | 334 | 262 | 521 | 83 |

No bar was "notes written on the other staff" (the test is that every lost
note of the bar is a spare note of the other staff's bar), and no lost note
taken singly is either.  Voice cannot be judged: `notes.py` leaves it out on
purpose.

The same, grouped the way the question was asked, by notes lost:

| cause | bars | notes lost | either reading exact | the better of the two would add |
|---|---|---|---|---|
| tuplets | 20 | 219 | 5 | 70 |
| a bar of the key not in the file | 23 | 174 | 8 | 123 |
| several things at once (other) | 49 | 173 | 20 | 112 |
| frame: key signature | 18 | 133 | 7 | 99 |
| frame: clef | 24 | 94 | 6 | 41 |
| rhythm only | 19 | 60 | 9 | 24 |
| missing notes | 23 | 47 | 9 | 20 |
| pitch: accidental | 16 | 30 | 8 | 15 |
| pitch: further, a third, mixed | 10 | 28 | 2 | 13 |
| pitch: step | 7 | 7 | 3 | 3 |
| frame: time signature | 1 | 6 | 0 | 0 |
| pitch: octave | 1 | 1 | 1 | 1 |
| extra notes (134 of them) | 47 | 0 | 14 | 0 |
| a bar the key does not have (36 extra notes) | 8 | 0 | | |

The oracle over everything: taking Audiveris's bar wherever it holds more of
the key's notes is +334, the second reading's +262, the better of the two
+521 of the 972.  Nothing here says how to know which bar is the better one;
every selection rule tried so far has lost ("Where the wrong notes come
from").  The finished file never holds fewer of the key's notes in a wrong
bar than Copisteria's own file did (0 bars).

Each lost note on its own, put with the nearest spare note of the file's bar:

| what became of the key's note | notes |
|---|---|
| the file has it with another accidental | 237 |
| it is in a bar the file lacks | 174 |
| no note of the file answers it | 169 |
| the file has a note at that time and length, further off than a third | 113 |
| the same pitch at another time and another length | 89 |
| the same pitch and length at another time | 82 |
| the same pitch and time, another length | 53 |
| an octave or octaves out | 19 |
| a third out | 14 |
| a step out | 12 |
| another pitch and length at that time | 10 |
| **all** | 972 |

315 spare notes of the file answer no lost note.

What the tables say:

- **The frame is the largest cause, counted by what is in force rather than
  by first fit.**  Wrong bars whose key signature is not the key's: 40, on 6
  systems, 267 notes lost in them (197 of the 237 "another accidental"
  notes).  Whose clef is not the key's: 27 bars on 13 systems, 109 lost
  (17 a G clef where the key has F, 10 the other way).  Whose time is not the
  key's: 7 bars on 2 systems, 62 lost (6 of them 4/4 for 2/2, where the notes
  lost are the key signature's, the same system).  The first-fit table hides
  this because a bar under the wrong key that also has a tuplet or a missing
  note is counted there.
- **The key signature, system by system.**  The file has no signature where
  the key has 3 sharps, 5 sharps, 4 flats, 4 sharps (four systems); none on
  the upper staff and 2 flats on the lower where the key has 4 flats (one);
  3 sharps where the key has 4 flats before a change to 5 sharps (one,
  5989993_p2-s3).  Audiveris's file has the key's signature on 34 of the 40
  bars (five systems of six), Copisteria's second reading on 16 (two).
  **Copisteria's own detections print the key's signature on five of the six**,
  and the sidecar says so in a `printed-signature` doubt on each ("the file
  has no sharps or flats in the key signature here; the page prints 4
  flats"); on the sixth the two staves' printed signatures differ (none, 6
  flats) and neither is the key's.  Three other key doubts of that kind are
  on files whose signature is right: two on the vocal fragment, one printing
  4 sharps on a lower staff whose key (and file) has 5.
- **What the printed signature would be worth**, simulated in a scratch copy
  and written nowhere: on the five systems, the signature set to the one
  printed and every note with no accidental of its own (and none earlier on
  its line in the bar) given the signature's alteration: **126 → 270 of 337
  notes right, 4 → 19 of 38 bars exact**; by system +9, +33, +44, +5, +53.
  That is 144 of the 972 lost notes, from five systems, with the evidence
  already read and listed.  A rule that asked for both staves to print the
  same signature and Audiveris to have read it too would have taken these
  five and none of the other four (one hundred; a count, not a rate).  On
  the first hundred "accidentals only" was 23 notes; this set has more
  systems from the middle of a page.
- **Tuplets** are 219 notes in 20 bars on 13 systems after the rebuild has
  taken its 142.  In 12 the key has a tuplet (three bars of one system lose
  57: nineteen notes each, none right in any reading); in 8 the tuplet is the
  file's and the key has none, and Audiveris has the key's bar exactly in 4
  of those 8.  Either reading is exact in 5 of the 20.
- **Bars not in the file** are 174 notes on 9 systems, and it is not a bar
  dropped from a line: in 5 of the 9 Copisteria's file has three staves (the vocal fragment, or the
  piano's staves not joined) and in 2 one staff, each with fewer bars than
  the page, and in 2 it has two staves and is one or two bars short (the
  file's staves hold 1 to 4 bars where the key has 2 to 6).  **Audiveris wrote two staves with the key's number
  of bars on all nine** and holds 98 of the 174 notes.  No doubt names such a
  bar (there is no bar to name), but 8 of the 9 files carry a `missing-bars`
  or `not-checked` doubt; `dropped_bars.put_in` took none (it wants one part,
  one staff, and the place certain).
- **Several things at once** (173 notes, 49 bars) is where Audiveris's bar is
  most often the better one: exact in 16, +90 notes; 9 of the 24 "fewer notes
  read" bars are exact in Audiveris.
- **Extra notes, the rest right**: 47 bars, 134 notes the key does not have,
  no note lost; Audiveris exact in 14.  All but one named by a doubt.
- **Clef**: Audiveris's bar is under the key's clef in 15 of the 27, the
  second reading's in 5; but its bar is exact in only 4 of the 24 first-fit
  clef bars.  `frame.clefs_as_printed` changed nothing on this set.
- **Half of the 972 are in 11 systems**; the worst ten lose 68, 57, 57, 56,
  43, 41, 40, 35, 35, 32.  27 systems have every note right, 17 differ from
  the key in nothing.  A grace note is in 9 of the wrong bars (8 notes).
- **Wrong and named by no doubt**: 28 differences: the 20 bars with no bar
  in the file, 3 on a staff the file lacks, and 5 others (2 notes missing, 1
  extra note, 1 time signature, 1 clef).

### What the list of doubts costs

762 doubts on 100 files (7.6 a file, median 7, most 24), 635 of them open.
The files hold 813 staff-bars of a staff of the key; 246 are wrong.  Some
doubt names 560 of them: 238 wrong, **322 right**, so 56 % of the right bars
(322 of 570) carry a doubt and 58 % of the bars a person is sent to are right.

| doubt kind | doubts | resolved (the file was changed, or it is a list) | names no bar | on the fragment staff | on a wrong bar | on a right bar | wrong, of those on a scored bar |
|---|---|---|---|---|---|---|---|
| `engines-differ` | 536 | 10 | 8 | 0 | 236 | 292 | 45 % |
| — second reading differs too | 211 | 9 | | | 152 | 59 | 72 % |
| — second reading agrees | 296 | 1 | | | 75 | 221 | 25 % |
| — — and one of Audiveris's other readings is the file's bar | 33 | 0 | | | 0 | 33 | 0 % |
| — second reading unmarked | 21 | 0 | | | 9 | 12 | 43 % |
| — one of Audiveris's other readings is the file's bar (all) | 39 | 0 | | | 0 | 39 | 0 % |
| — no confidence given | 97 | 2 | | | 46 | 51 | 47 % |
| `text` | 100 | 100 | 100 | | | | |
| `detections-differ` | 40 | 0 | 0 | 2 | 29 | 9 | 76 % |
| `written-as-printed` | 17 | 17 | 0 | 1 | 4 | 12 | 25 % |
| `printed-signature` | 17 | 0 | 2 | 2 | 12 | 1 | 92 % |
| `not-checked` (a line each) | 15 | 0 | | | | | 6 wrong of 74 bars in those lines; 5 lines hold one |
| `bar-length` | 13 | 0 | 0 | 0 | 4 | 9 | 31 % |
| `cut-off-line` | 8 | 0 | 8 | | | | |
| `second-reading-differs` | 6 | 0 | 0 | 3 | 2 | 1 | 67 % |
| `missing-bars` | 5 | 0 | 5 | | | | |
| `rhythm-as-printed` | 2 | 0 | 0 | 0 | 2 | 0 | |
| `split-bar`, `voice-rests-alone`, `rest-and-notes` | 3 | 0 | 1 | 0 | 1 | 1 | |

(A `written-as-printed` doubt is the record of a change, so "on a right bar"
is the change having worked: 12 of 16; the 4 are bars still wrong after it.)

Open `engines-differ` doubts on a bar of the key, by the first engine's
confidence in the bar: under 0.9, 134 wrong of 191; 0.9 to 0.99, 23 of 70;
0.99 to 0.999, 25 of 116; 0.999 and over, 7 of 46; none given, 46 of 95.
"Audiveris has no bar here at all": 10 wrong of 22.

The kinds with the worst record, by doubts on right bars:

1. **`engines-differ` where Copisteria's second reading agrees with its
   first**: 221 doubts on right bars, three quarters of that group and 68 %
   of every doubt on a right bar (221 of 325).  Inside it the bars one of Audiveris's own
   other readings holds as the file does are right 33 times of 33 (39 of 39
   counting those the second reading differs on); on the first two hundreds
   that mark was 32 of 34 and was left as order and wording.  With today's
   that is 71 of 73 on real piano.
2. **`engines-differ` at high confidence**: 0.999 and over, 39 right of 46;
   0.99 and over, 130 right of 162.
3. **`bar-length`**: 9 right of 13 (19 bar-doubts on right bars counting both
   staves of a measure).
4. **`text`**: one a file, 100 doubts that name no bar and are first in every
   sidecar.  Not a precision, a fixed cost: 13 % of all doubts.

The best: `printed-signature` (12 of 13 on a wrong bar, and it is the key
signature above), `detections-differ` (29 of 38), `engines-differ` with the
second reading differing (152 of 211).

**How far the first doubts reach.**  Within each file, its doubts in the
given order; a cell is the wrong bars a named doubt has reached (of the 246)
and how many doubts were read to get there, summed over the 100 files.
`not-checked` names a line, not a bar, and reaches nothing here.

| order within each file | first 10 % of its doubts | 25 % | 50 % | 100 % |
|---|---|---|---|---|
| as the review screen shows them (the sidecar's order, `engines-differ` bars re-ordered among their own places) | 15 (6 %) in 119 | 74 (30 %) in 226 | 141 (57 %) in 410 | 238 (97 %) in 762 |
| as the sidecar lists them | 15 (6 %) in 119 | 55 (22 %) in 226 | 112 (46 %) in 410 | 238 (97 %) in 762 |
| at random (mean of 200 shuffles) | 43 (18 %) in 119 | 82 (33 %) in 226 | 141 (57 %) in 410 | 238 (97 %) in 762 |
| the `engines-differ` bars first, in review order, then the rest | 78 (32 %) in 119 | 136 (55 %) in 226 | 197 (80 %) in 410 | 238 (97 %) in 762 |
| `engines-differ` bars alone, in review order | 67 (27 %) in 94 | 110 (45 %) in 164 | 155 (63 %) in 283 | 236 (96 %) in 528 |
| the best any order could do | 96 (39 %) in 119 | 157 (64 %) in 226 | 222 (90 %) in 410 | 238 (97 %) in 762 |

| | the first doubt of each file | 2 | 3 | 5 | 10 |
|---|---|---|---|---|---|
| as the review screen shows them | 8 (3 %) in 100 | 58 (24 %) in 197 | 104 (42 %) in 293 | 153 (62 %) in 470 | 225 (91 %) in 713 |
| at random | 35 (14 %) in 100 | 69 (28 %) in 197 | 101 (41 %) in 293 | 158 (64 %) in 470 | 230 (94 %) in 713 |
| the `engines-differ` bars first | 66 (27 %) in 100 | 121 (49 %) in 197 | 150 (61 %) in 293 | 197 (80 %) in 470 | 237 (96 %) in 713 |
| the best any order could do | 83 (34 %) in 100 | 139 (57 %) in 197 | 176 (72 %) in 293 | 218 (89 %) in 470 | 238 (97 %) in 713 |

- **The order of the review screen as a whole is no better than chance**
  until half the list has been read, and worse at the top: the doubts that
  name no bar (`text` always, `cut-off-line`, the notes on the file) come
  first in the sidecar and the review order only moves the differing bars
  among their own places.  The first doubt of a file reaches a wrong bar 8
  times in 100.
- **The review order itself is good**: with the differing bars put first it
  reaches 32 % of the wrong bars in the first tenth of the doubts and 80 % in
  half, against 39 % and 90 % for an order that knew the answers, and 66 of
  100 first doubts are on a wrong bar.  AUC 0.760 within files, as on the
  other two hundreds.
- 8 wrong bars are reached by no doubt at any length (4 in a line said to be
  unchecked, 4 with nothing said); the 20 bars the file has no bar for are
  not among the 246.

### What this does and does not say

- One dataset, one kind of paper, single systems cut from a page, as before;
  a hundred systems; the first reading is `plain`, where the product reads
  `deskew`.
- The songs are the first hundred's.  The +152 is not an unseen-song figure
  and the triplets show why; the held-out +22 stays the only one of those.
- The anatomy is of this set.  The key signature was 23 notes on the first
  hundred and is 267 here in six systems: causes sit in a few systems, and
  the next hundred will have its own.
- The oracle columns are upper bounds with the answer known, not what a rule
  would get.
- **Nothing was changed.**  What a later session might try on this set, in
  the order of what the tables say it could buy, each to be checked once on
  unread systems of the test split:
  1. The key signature set to what the page prints (`frame.py` already sets
     time and clef; the detections and the doubt exist): 144 notes on five
     systems here, guarded by the two staves printing the same and the second
     engine agreeing.  It is a reading, not an edit, by this project's rule.
  2. A system Copisteria wrote with the wrong staves (three parts, or one
     staff) while Audiveris wrote two staves and more bars: 7 systems, 135
     notes in bars the file lacks, Audiveris holding 70 of them.  The `uneven_grouping` idea, for a single page.
  3. The doubts on right bars: the checker's mark (71 of 73 right on real
     piano over three hundreds) and where the bar-less doubts stand in the
     list.  Order and wording, no note.
  4. Tuplets the file invents (8 bars, Audiveris exact in 4).  Small, and the
     rule that touches tuplets is the one that transferred worst.

The readings are in `work/olimpic-fresh` (gitignored, 100 folders).  The
selection list (seed 20261113), the harness and the per-bar results were
scratch files of the session and are not in the tree.

## One review order over every doubt (2026-11-13)

"What the list of doubts costs" found the review screen's order no better
than chance: the sidecar's order stood, with `text` and the notes on the file
first, and only the `engines-differ` bars moved, among their own places.
This makes it one order over every kind, decided in one place.  **Order only:
no doubt is dropped, hidden or settled, no note changes, the sidecar's list
and its indices are as they were.**

### The order (`review.py`, `review.order`)

Seven groups; within a group the first engine's confidence, lowest first,
those with none after, in bar order, then as the sidecar lists them.

| | group | what is in it |
|---|---|---|
| 0 | bars or a page the file lacks | open `missing-bars`, `bar-count`, `page-failed` |
| 1 | a bar the first engine read two ways | open, on a bar, `reread_differs`, or the kind `second-reading-differs` |
| 2 | any other open doubt on a bar | every kind, the kind deciding nothing |
| 3 | any other open doubt | names no bar (`cut-off-line`, staves the engines could not match, …), or a line (`not-checked`) |
| 4 | a differing bar the checker half agrees with | open, `checker_agrees` |
| 5 | a record, on a bar | resolved (`written-as-printed`, a bar taken or put in), and `text` on a bar |
| 6 | a record, no bar | `text`, and anything else resolved that names no bar |

Where it is decided and who follows:

- `review.py` is a leaf (it imports nothing of the readers; a test holds its
  four kind names against theirs) and works on a `Doubt` or on the
  dictionary a sidecar holds.  `two_engines.review_order` is now that
  function and returns every index, where it returned the differing bars.
- The sidecar gains `"review_order"`: the indices in the order to read them.
  Its `"doubts"` list does not move, because a review and an offer are kept
  by a doubt's place in it.  The `take` route writes the new version's order.
- The server gives every doubt a `rank` when a version is asked for, worked
  out then from the doubts and not read from the sidecar, **so a version read
  before today is shown in the new order too**.
- The app sorts by `rank` (`reviewOrder` in `app/src/lib/doubts.ts`); a list
  that comes with none is shown as before.

### What it reaches

As "How far the first doubts reach": within each file, the wrong bars a named
doubt has reached once the first 10 / 25 / 50 / 100 % of its doubts are read,
and with the first doubt alone, summed over the files.  Designed on the fresh
hundred with that section's harness (`study.pkl`, the doubts of the chain as
it was this morning); the first hundred was run once afterwards, through the
same `study.py` over its cached readings and the code as it stood at the
time (another change to the frame was in progress in the tree).

| fresh hundred, 246 wrong bars, 762 doubts | 10 % | 25 % | 50 % | 100 % | first doubt |
|---|---|---|---|---|---|
| as shown before | 15 | 74 | 141 | 238 | 8 |
| at random (200 shuffles) | 43 | 81 | 141 | 238 | 35 |
| `engines-differ` bars first, the rest as written (that section's row) | 78 | 136 | 197 | 238 | 66 |
| **one order** | **75** | **134** | **199** | 238 | **63** |
| the best any order could do | 96 | 157 | 222 | 238 | 83 |

| first hundred, 203 wrong bars, 750 doubts | 10 % | 25 % | 50 % | 100 % | first doubt |
|---|---|---|---|---|---|
| as shown before | 8 | 49 | 107 | 195 | 2 |
| at random | 34 | 65 | 110 | 195 | 27 |
| `engines-differ` bars first, the rest as written | 73 | 121 | 164 | 195 | 56 |
| **one order** | **72** | **122** | **168** | 195 | **57** |
| the best any order could do | 91 | 148 | 187 | 195 | 71 |

The first doubt of a file is on a wrong bar in 63 files of the fresh hundred
(5 before, whose 8 bars were both staves of a measure) and 57 of the first (2
before).  By group, doubts on a scored bar that is wrong: fresh 153 of 200 (two
ways), 132 of 350 (other open bars), 0 of 39 (checker agrees), 5 of 26
(records); first hundred 132 of 180, 87 of 329, 2 of 35, 2 of 26.

- **It is the old review order, given the whole list.**  The row "bars
  first, the rest as written" was already within three of this; nothing found
  today beats what the second reading, the checker's mark and the confidence
  already gave.  The gain is entirely in where everything else stands.
- **The three short of that row in the first tenth are `missing-bars` put
  first**, on purpose (below).  Without it: 78 / 137 / 199 and 67.
- **The curve cannot see a bar the file lacks**: the 20 bars of the key with
  no bar in the file are not among the 246.  Credited (an open doubt naming
  no bar reaches its file's lacking bars, a `not-checked` line its wrong
  bars): fresh 83 / 142 / 218 of 266 against 15 / 84 / 161 before; first
  hundred 72 / 122 / 168 of 205 against 8 / 49 / 110.

### Where the doubts that name no bar belong, measured

- **`missing-bars`: first.**  5 doubts on the fresh hundred; 4 are on a file
  that is short of the key (three lack 8 bars between them, one lacks a
  staff), and those files have 148 of 235 notes right.  First of all it
  costs 3 wrong bars at 10 % and 25 %, none at 50 %, and reaches 8 bars
  nothing else can.  Five doubts: a judgement that a bar not in the file
  outranks a wrong note, not a rate.  None on the first hundred.
  `bar-count` and `page-failed` say the same from other witnesses and are
  put with it **unmeasured** (neither occurs on piano systems; 321 open
  `bar-count` doubts in the sidecars of the other sets).
- **Every open doubt with no bar first: rejected, and only the second set
  showed why.**  On the fresh hundred the 12 files that carry one
  (`cut-off-line`, `missing-bars`, staves not matched) have 417 of 644 notes
  right against 0.837 overall and are all 8 of the files that lack a bar;
  first, credited, 88 / 144 / 218 of 266 against 78 / 139 / 214.  On the first hundred 18 files
  carry one and none lacks a bar (16 `cut-off-line` doubts, 13 of staves):
  59 / 110 / 159 against 74 / 121 / 166.  Uncredited it loses on both (68 /
  122 / 192 and 56 / 103 / 156).  They are how single systems cut from a
  page look, and say little.
- So they stand after every open bar and **before** the checker-agrees bars,
  which costs nothing on either set (those bars are right 39 of 39 and 33 of
  35).  `not-checked` lines with them: 5 of 15 lines hold a wrong bar (7 of
  20), 4 of the 6 wrong bars in them named by nothing else.
- After the two-ways bars and before the rest: 74 / 128 / 193 and 70 / 113 /
  158.  Worse.

### Rejected, against the same order without `missing-bars` first (78 / 137 / 199 fresh, 74 / 121 / 166 first)

| variant | fresh | first hundred |
|---|---|---|
| the kinds with the best record in the top group (`printed-signature` 92 %, `detections-differ` 76 %, `rhythm-as-printed`) | 76 / 133 / 192 | 70 / 119 / 160 |
| `printed-signature` alone at the top | 77 / 135 / 195 | 73 / 120 / 162 |
| a tier for every kind, by its precision | 76 / 134 / 184 | |
| every doubt of a bar together, the bar standing where its best doubt does | 73 / 121 / 177 | |
| the same by measure (both staves together) | 68 / 109 / 170 | |
| confidence alone, no second reading | 75 / 128 / 193 | 56 / 102 / 158 |
| the checker's mark not used | 76 / 135 / 199 | 74 / 120 / 166 |
| a bar with no confidence counted as 0.99 | 79 / 139 / 198 | 74 / 122 / 165 |
| a bar with no confidence first in its group | 76 / 134 / 191 | 70 / 117 / 162 |
| `bar-length` after the other open bars | 78 / 137 / 199 | 74 / 124 / 168 |
| open bars as the sidecar has them, no marks at all | 55 / 98 / 157 | |

- **The precise kinds do not belong first, and that was the surprise.**  All
  but four `detections-differ` doubts and every `printed-signature` doubt on
  a scored bar sit on a bar an `engines-differ` doubt already names; a place
  at the top is spent on a bar already reached.  Where no `engines-differ`
  doubt is on the bar, `detections-differ` was wrong 0 times of 4 and
  `bar-length` 0 of 8.  The precision of those kinds is the precision of the
  differing bars they stand on (a differing bar with another open doubt on
  it: 29 of 32 wrong where the second reading differs, 11 of 15 where it
  agrees — a count, not used).
- **Grouping a bar's doubts together** costs places by this measure and gains
  nothing counted by stops (a run of doubts on one bar as one stop: 83 / 136
  / 193 against 87 / 140 / 203).  Not done; the app could still show them
  together without the order changing.
- **0.99 for a missing confidence** is a point or two on one set and a fitted
  constant.  `bar-length` last is three bars on the set it was not chosen on
  and a rule about one kind.  Neither taken.
- **No fitted model was tried.**  The fixed order is 21 / 23 / 23 bars short
  of an order that knows the answers.
- One thing changed inside the differing bars: a checker-agrees bar the
  first engine also read two ways used to stay in the first group.  5 right
  of 5 here, 14 of 16 over every set, among bars that are 77 % wrong; it is
  last with the others now.  Nothing in the curve either way.

### What was checked

- `pytest`: the suite passes (15 tests in `tests/test_review.py`, 2 in
  `test_server_actions.py`, three in `test_two_engines.py` restated: they
  held the old order's exact output).  `npx vitest run`: 36.  The web
  interface builds.
- The generated benchmark from cache on a copy of `work/roundtrip-multi`
  (`tools/roundtrip.py --two`, clean): 4,827 of 4,831, every case `=`, and
  all 620 MusicXML files under the copy byte for byte what they were (174
  rewritten by the run).  The copy is deleted.
- Not looked at on the review screen beside a scan; no deploy.

### What this does and does not say

- Designed on one hundred piano systems, checked on the hundred the rules
  were tuned on, both single systems, both through the same two engines.
  The held-out hundred was not used.  Nothing here was measured on a part, a
  score or percussion: there the open doubts on a bar are mostly
  `bar-length`, `readings-disagree` and `voice-rests-alone` with no second
  reading and no confidence, and this order leaves them in bar order.
- Group 0 is a judgement on five doubts.  It is the first thing to revisit
  with a real page that has `bar-count` doubts on every system.
- A wrong bar reached is a doubt read, not a bar put right.

## The key signature as printed, and a system handed over (2026-11-13)

"A fresh hundred" ended with two things a rule might buy: a key signature
Copisteria's detector saw and its writer did not write (267 notes lost in 40
bars of 6 systems), and a system whose staves Copisteria got wrong where
Audiveris wrote two staves and more bars (7 systems, 135 notes in bars the
file lacks).  The first is now a rule.  The second was measured, lost, and is
a suggestion on a doubt.  Tuned on `work/olimpic-fresh` only; checked once on
100 unread systems of the test split (`work/olimpic-test2`).

**The short of it.**  Fresh hundred 4,993 to **5,137** of 5,965 notes (+144),
32 staff-bars changed, 28 better, 4 the same, none worse, on five systems.
First hundred, held-out hundred, all six engraved figures and the eight fleet
files: no note changed.  Unread test systems, once: Copisteria alone 4,775 of
5,928, the chain before 4,789, the chain after **4,804**: one system, 4 bars,
4 better, +15.  Handing a system to Audiveris: -4 notes on the 7 fresh
systems (5 better, 2 worse), -21 on 7 of the first hundred, so not done.

### A. The key signature (`frame.keys_as_printed`, `two_engines.key_lines`, `set_keys`)

What goes wrong: the writer settles a line's key itself.  On the fresh
hundred it wrote no signature under 3 sharps, 5 sharps, 4 flats and 4 sharps
seen on both staves at 0.99 or over, and none and 2 flats (the staves as two
parts) under 4 flats.  Every note the signature alters is a semitone out;
every bar adds up.

The rule, per line of a page:

- every staff of the system opens with one key signature in Copisteria's
  detections (`pageNNN.dets_*.json`; after the clef, before any barline;
  0.5 or over; one value), the same on all staves;
- no other key signature box on the line at any confidence, a courtesy
  signature at the line's end apart;
- Audiveris's file has that key on every one of its staves at the first bar
  of the same line of the same page (its lines counted by its own system
  breaks; the page must have the same number of lines in both files);
- the file states no key after the line's first bar;
- the page's clefs are a whole number of the file's systems and the file has
  as many lines on the page (otherwise which bars a line holds is not known).

Then the line's key is set, and each pitched note that has no `<accidental>`
of its own, follows none on its line of its staff earlier in the bar, and is
spelled as the file's old signature spells its step, is spelled as the
printed one does.  A note with an accidental, its line after it, and a note
whose alteration is not the old signature's (tied in) are not touched.  The
file's own key is stated again on the next line that is not set.  One
resolved `written-as-printed` doubt for each part of each line, saying what
the file had (its suggestion is the old signature).  It runs after the second
engine is read and before the engines are compared, so the bars are compared
under the printed key; the `printed-signature` doubts are made again from the
file as set.  Copisteria's second reading is set the same way from its own
detections, so that the two readings are compared under one key.

**Fresh hundred** (the tuning set), the live chain over the cached readings:

| | notes right | bars exact | wrong bars | doubts (open) |
|---|---|---|---|---|
| before | 4,993 / 5,965 | 548 / 808 | 246 | 762 (635) |
| after | **5,137** | 563 | 231 | 751 (614) |

| system | signature | file had | notes right, of | bars: better / same / worse |
|---|---|---|---|---|
| 5023603_p4-s3 | 3 sharps | none | 14 → 23 of 49 | 4 / 4 / 0 |
| 5079442_p1-s1 | 5 sharps | none | 13 → 46 of 48 | 4 / 0 / 0 |
| 5935864_p6-s3 | 4 flats | none | 34 → 78 of 102 | 8 / 0 / 0 |
| 6581327_p8-s4 | 4 sharps | none | 15 → 20 of 32 | 4 / 0 / 0 |
| 6805149_p3-s3 | 4 flats | none, 2 flats | 50 → 103 of 106 | 8 / 0 / 0 |
| all five | | | 126 → 270 of 337 | 28 / 4 / 0 |

- **No bar is worse.**  The four that are the same are the upper staff of
  5023603, no note right before or after (it is under a wrong clef as well).
- 270 is the scratch simulation's figure to the note.
- Open doubts on the five files 50 → 29; the ten `printed-signature` doubts
  became ten resolved `written-as-printed` ones.
- **Two wrong bars lost their only doubt.**  Wrong bars with no doubt naming
  them 5 → 7, and bars the engines agree on that are wrong 1 of 227 → 3 of
  238: 5935864 upper staff bar 84 (three notes of another length in both
  engines) and 6805149 upper staff bar 41 (an E flat neither engine read).
  Both were listed before only because every bar of the line differed by its
  key.  They are the price of comparing under the right key and are not
  hidden by anything: the engines now agree on them.
- **The guard, line by line.**  88 of the 100 systems give a line (12 do not:
  the file's staves are not the page's clefs); 164 of their 181 staves open
  with one signature; 79 lines print one signature on every staff; Audiveris
  has one key on 61 lines and the printed one on 59.  On 7 lines every staff
  prints one signature and the file is in another: 5 set, all the key's; 2
  not set: 5989993_p2-s3 (detector 5 sharps at the opening, the key is 4
  flats until a change in the line; two faint boxes later in the line, and
  the file changes key in the line) and 6474359_p5-s1 (3 flats printed and
  right, the file goes to no signature mid-line; Audiveris has no key on one
  staff).  The sixth system of "A fresh hundred" is the first of those two.
  5098728 (a wrong key on the vocal fragment of a three-staff file) gives no
  line.
- Setting Copisteria's second reading or not changes no note on this set;
  it changes which bars are marked as read differently a second time on
  three of the five systems (a bar that differed only by the key is no
  longer "read differently").

**The other piano hundreds** (both spent; regression only):

| set | before | after | bars changed |
|---|---|---|---|
| first hundred | 5,107 / 5,691 | 5,107 | 0 |
| held-out hundred | 4,902 / 5,453 | 4,902 | 0 |

Each has one line the guard refused where the printed signature was the
key's: 6001354_p3-s3 (4 sharps printed, file none, Audiveris 2 sharps) and
6570255_p1-s1 (3 sharps, the file changes key in the line).  And one refused
rightly (6687153_p4-s1, a change of key in the line, both keys the key's).

**Engraved sets**, on copies of the caches (deleted afterwards), no `--fresh`:

| set | to hold | after |
|---|---|---|
| generated, clean | 4,827 / 4,831 | 4,827 |
| generated, photocopy | 4,824 | 4,824 |
| percussion, clean | 17,193 / 18,319 | 17,193 |
| percussion, photocopy | 17,228 | 17,228 |
| repeats, clean | 2,431 / 2,713 | 2,431 |
| repeats, photocopy | 2,435 | 2,435 |

135 of the 136 MusicXML files are byte for byte the morning's.  No key was
set in any first reading.  The one file that differs is marimba-02 clean,
the 97th measure: Copisteria's *second* reading had another key on that line, is now
set to the printed one, and so counts as "the same frame, another rhythm"
for `take_agreed_rhythms`, which took Audiveris's bar.  The key has no bar
there (it is one of the file's six extra bars), so it cannot be judged; the
piece's figures are the same (864 of 1,037 exact, 159 bars).

**Unread test systems, once.**  `samples.test.txt`, the ids of
`work/olimpic-heldout` taken out, one system from each of the 100 songs with
`random.Random(20261114)` (songs sorted, the song's remaining systems sorted,
one `rng.choice` each); the list written before the first engine started and
before any code was written; 0 ids and 0 songs shared with dev, 0 ids with
any set read before; 20 are a page's first system.  Read as the held-out
hundred was (Copisteria `plain`, Audiveris three ways, the small detector)
into `work/olimpic-test2`: 46 minutes by the clock with two at once, 5,482
engine-seconds (medians 9.9, 35.9, 7.6 s).  Audiveris read nothing on one
system (5837811_p1-s4).  Scored once, after the code was frozen:

| | notes right | bars exact | wrong bars |
|---|---|---|---|
| Copisteria alone | 4,775 / 5,928 (0.806) | 547 / 844 | 286 |
| Audiveris alone | 3,334 (0.562) | 332 | 507 |
| the chain before (the key rule off) | 4,789 (0.808) | 554 | 279 |
| **the chain after** | **4,804 (0.810)** | **557** | **276** |

- The key rule: one system (5659823_p3-s2: 2 sharps on both staves, the file
  none, Audiveris 2 sharps), 59 → 74 of 74, 4 staff-bars changed, 4 better,
  none worse.  On this set only one line prints a signature on every staff
  that the file lacks, and it was set.
- So five systems in the tuning hundred and one in an unseen hundred: the
  rule holds where it fires, and how often it fires belongs to the set (the
  first and held-out hundreds: no system).
- **What the same run says of the rest of the chain** (measured, nothing
  changed): the other rules together add 14 notes to Copisteria's 4,775 here,
  16 bars changed, 11 better, 5 worse.  Second reading taken: 8 bars, 7
  better, 1 worse (6570192_p2-s4, 2 → 0 of 2), +13.  Rhythm rebuild: triplets
  3 bars, 3 better, +16; printed values 3 bars, 1 better, 2 worse
  (5000459_p2-s1 9 → 8 of 9, 6993176_p1-s4 6 → 4 of 6), +2.  **The clef set
  as printed: 2 bars, both worse, -16** (6621051_p7-s1, lower staff, 8 → 0
  of 8 twice).  Fuller bar, agreed rhythms, dropped bars, repeat signs,
  partial line-up: no bar.  Bars the engines agree on: 8 wrong of 265.
- This set is now spent too.

**The fleet.**  `sheeets transcribe` on the eight cases with `--reuse` into
`fleet/out/transcribe/two-keysig`: every MusicXML is byte for byte what the
chain wrote before the change (held against a run of the morning's code over
the same cached readings), no key set, no page offered, doubt kinds the same.
Against `two-frame` (the last run kept there, before the rhythm rebuild) only
war differs, by that rebuild's two bars.

### B. A system handed over: measured, not done

The proposal: where Copisteria's reading of a system is structurally wrong
(three staves or one for a piano system, bars missing) and Audiveris wrote two
staves with more bars, write Audiveris's system, as `uneven_grouping` does for
a whole file.  Measured as the whole system's notes right, the chain's file
against Audiveris's:

| systems where the engines count the staves differently and … | fresh | first hundred | held-out | test2 (after the decision) |
|---|---|---|---|---|
| Audiveris wrote no fewer bars | 7: 166 → 162, 5 better, 2 worse (-20, -14) | 7: 332 → 311, 1 better, 1 same, 5 worse | 9: 413 → 366, 3 better, 6 worse | 7: 246 → 330, 3 better (+9, +38, +100), 4 worse |
| Audiveris wrote more bars | 6: 147 → 138, 4 better, 2 worse | none | not counted | 4: 180 → 135, 1 better, 3 worse |

Narrower, on the fresh hundred: "and no staff could be matched" 2 systems,
+8; "one staff in the file, two in Audiveris's" 2 systems, +9; "the same
staves, more bars, and a `missing-bars` doubt" 2 systems, +18 and 0.  Each is
two systems, and none of them fires on the first hundred at all.  The eighth
system whose staves differ, where Audiveris wrote *fewer* bars, is 55 notes
worse in its file.  Audiveris alone is 0.50 on this set and it shows: where
its staves are right its notes often are not.

So nothing is handed over.  The narrower form (keep Copisteria's staves that
match, compare those, list the rest) is what "Systems nothing was compared
on" already does and stays.  Added: where the staves are counted differently
and Audiveris wrote no fewer bars on a page, the doubt that says the staves
differ now carries Audiveris's reading of that page as a suggestion
(`two_engines.offer_other_staves`: "audiveris's reading of page 1: 2 staves,
3 bars, where this file has 3 staves, 2 bars").  It fires on exactly the 7
fresh systems and on 7 of test2; not on the fleet or any engraved file; not
where Audiveris wrote one staff as several parts.  No new doubt kind, no
note.  An app could offer "take this page from the second engine" from it.

### Rejected, or considered and not done

- **Setting a key the second engine did not read.**  Would have set three
  more right lines over three hundreds (above) and the 5989993 line wrongly:
  5 sharps where the key is 4 flats.  The second engine's agreement is what
  keeps that out as well as the faint boxes do.
- **Setting a line on which the file changes key.**  Two refused lines were
  right and one was wrong; the bar of the change is not known from the
  detections.
- **A line that opens with no signature** (the page in C, the file in
  another key): not set.  No signature seen is also what a missed detection
  looks like; it did not occur on the fresh hundred.
- **Taking the note's own `alter: key` from the reading** in place of "no
  `<accidental>`": the reading has it, but it needs the page lined up with
  the file's bars; the simpler test gave the simulation's figure exactly.
- **A file whose staves are not the page's** (the vocal fragment written as
  a third staff): gives no line.  One wrong key of the fresh hundred is
  there, on the fragment itself.
- **The handing over**, in every form above.

### Found and left alone

- The clef rule's two worse bars and the printed values' two on test2
  (above).  `clefs_as_printed` was 18 of 18 on the sets it was measured on
  and is now 18 right and 2 wrong with one unseen system; it needs a set
  neither it nor this has seen.
- Two right lines the key guard refuses (6001354_p3-s3, 6570255_p1-s1), both
  on spent sets.
- `score.py`'s "order" figures count every open doubt since `review_order`
  became one order over every kind this morning, so the AUC it prints
  (0.716 on the fresh hundred, 0.704 on test2) is not the 0.760 of "A fresh
  hundred" measured again.

The readings are in `work/olimpic-test2` (gitignored, 100 folders); the
selection list (seed 20261114), harness and per-bar results were scratch
files of the session.  Tests: 9 in `test_frame.py`, 9 in
`test_two_engines.py`.

### The seventh deploy (2026-11-13)

Image `b4188aaca78c`, 739 tests in the smoke run, bundle `index-CToHPTbl.js`,
health OK: the key signature as printed, the staves suggestion, and one review
order over every doubt. Checked on the live tree from cache before it went:
generated clean 4,827 of 4,831, photocopy 4,824, both as before. Not looked
at: the review screen in its new order beside a scan.

## The older rules, held to a second witness (2026-11-13)

The two test hundreds read so far said the older note-changing rules are
weaker than their tuning figures: 10 bars better, 3 the same and 2 worse on
the held-out hundred, 14 better and 5 worse on test2.
The key-signature rule, the newest, is guarded by a second witness (Audiveris
read the same key on that line) and was 32 of 32 not worse.  This section
puts every bar every rule changed on the four real-piano hundreds in one
table, looks for a guard of that kind for each rule that made a bar worse,
and keeps two.  Checked once on a third unread hundred of the test split
(`work/olimpic-test3`).

**The short of it.**  Five bars of 119 were made worse, all on test2, by
three rules.  Two guards went in and take three of the five back; neither
costs a bar on the two tuning hundreds, a note on the six engraved figures
or a byte of the eight fleet files.  (1) Printed values are not written into
a bar that Audiveris read note for note as the file has it; the bar is
offered (`rhythm-as-printed`, one press in the app).  (2) A clef that does
not stand level with the staff's notes is not that staff's clef and is not
set; where it is another clef than the file's it is an open
`detections-differ` doubt.  **Both were chosen after looking at the worse
bars of test2, so both are tuned on test2**, each on one system: the +17
notes they show there (4,804 to 4,821) is a fit, not a result.  The second
is not a second witness at all: every guard that asks a witness for the
clef refuses all four of the tuning set's good bars (below).  Everything
else was left alone; of the two worse bars that remain on test2, no witness
speaks to one and both witnesses are wrong about the other.  On the third
hundred, read once: Copisteria alone 5,243 of 5,933, the
chain before the guards 5,265, after 5,265.  **Neither guard changed a bar
there, so that hundred says nothing for or against them.**  What it does say
is about a rule left alone: the second reading taken was 5 better and 3
worse, 14 notes *lost*, all three an octave line both witnesses missed.

### Every bar every rule changed, on 400 real piano systems

The live chain over the cached readings (`read_with_two_engines`, the
recognisers replaced by loaders), each rule switched off alone and the bars
of the finished file that differ judged by the key's notes held: changed:
better / same / worse, notes.  As the code stood this morning, before
anything below.  The first hundred (`work/olimpic-multi`, its first and
second readings in `fleet/work/olimpic`) and the fresh hundred are the tuning
sets; the held-out hundred and test2 are test-split systems **already read
and scored, shown here as description only**.

| rule | first hundred | fresh | held-out (seen) | test2 (seen) | all |
|---|---|---|---|---|---|
| clef as printed | 4: 4 / 0 / 0, +11 | none | 2: 1 / 1 / 0, +1 | 2: 0 / 0 / 2, -16 | 8: 5 / 1 / 2, -4 |
| time as printed | none | none | none | none | none |
| plain tuplets | none | none | 1: 1 / 0 / 0, +6 | none | 1: 1 / 0 / 0, +6 |
| triplets written in | 11: 11 / 0 / 0, +170 | 4: 4 / 0 / 0, +90 | none | 3: 3 / 0 / 0, +16 | 18: 18 / 0 / 0, +276 |
| printed values written in | 3: 3 / 0 / 0, +7 | 13: 12 / 1 / 0, +52 | 2: 0 / 2 / 0, 0 | 3: 1 / 0 / 2, +2 | 21: 16 / 3 / 2, +61 |
| fuller bar | 2: 2 / 0 / 0, +2 | 1: 1 / 0 / 0, +1 | 3: 2 / 1 / 0, +2 | none | 6: 5 / 1 / 0, +5 |
| second reading taken | 5: 5 / 0 / 0, +5 | 10: 10 / 0 / 0, +11 | 7: 6 / 1 / 0, +13 | 8: 7 / 0 / 1, +13 | 30: 28 / 1 / 1, +42 |
| agreed rhythms | none | none | none | none | none |
| dropped bar put in | none | none | none | none | none |
| key signature as printed | none | 32: 28 / 4 / 0, +144 | none | 4: 4 / 0 / 0, +15 | 36: 32 / 4 / 0, +159 |
| **all together** | 26: 26 / 0 / 0, +196 | 59: 54 / 5 / 0, +296 | 15: 10 / 5 / 0, +22 | 19: 14 / 0 / 5, +29 | 119: 104 / 10 / 5, +543 |

- Copisteria alone 4,911, 4,841, 4,880, 4,775; the chain 5,107, 5,137,
  4,902, 4,804 (of 5,691, 5,965, 5,453, 5,928).
- Time as printed, agreed rhythms and dropped bars have never changed a bar
  of real piano: 400 systems, no bar.  Their figures are engraved figures
  only.  Plain tuplets: one bar.
- The held-out hundred's two worse bars ("Held-out piano systems":
  6686592_p1-s1 for the fuller bar, 6570192_p2-s1 for the second reading)
  are "the same" in this table.  Each gained a note the key does not have
  and lost none; the table counts the key's notes held, as the per-rule
  tables of "A fresh hundred" and the key rule do, and does not see an extra
  note.  By that count the hundred is 10 / 5 / 0.
- No rule made a bar worse on either tuning hundred, so nothing below could
  be designed on them alone: the tuning sets can only say what a guard
  *costs*.

The five worse bars, each looked at:

| system, staff, bar | rule | notes right | what happened |
|---|---|---|---|
| 6621051_p7-s1, lower, bars 1 and 2 of the system | clef as printed | 8 → 0 of 8, twice | The picture holds the top of the next system.  The detector saw the lower staff's bass clef (0.98, 382 to 442 px down) and the next system's treble clef (0.99, 562 to 648); the reading put both at the head of the lower staff's first bar, and "the last clef before the first note" moved two right bars to the treble clef.  Audiveris found one staff where the file has two and the lower one could not be matched; Copisteria's small detector saw the same two clefs (0.53, 0.84). |
| 5000459_p2-s1, upper, bar 5 | printed values | 9 → 8 of 9 | The file's bar was right and did not add up: two half notes that start on the third beat, over running eighths.  The rebuild put one of them at the start of the bar.  Audiveris's bar and Copisteria's second reading were both note for note the file's. |
| 6993176_p1-s4, upper, bar 4 | printed values | 6 → 4 of 6 | The same shape: a half-note pair on the first beat and two quarter-note pairs on the second and third, right in the file, not adding up; the rebuild put one pair on the first beat and split the other over the second and third.  Audiveris holds 1 of the 6 notes either way. |
| 6570192_p2-s4, upper, bar 6 | second reading taken | 2 → 0 of 2 | An octave line.  The first reading had the two notes an octave up, rightly; the small detector and Audiveris both missed the line and agree with each other.  The fault "The frame" already records, where refusing a second reading that differs by octaves was measured and lost. |

### What a witness would keep and refuse, rule by rule

For each bar a rule changed, what the other witnesses hold: Audiveris's bar
and Copisteria's second reading as written, each paired with the key's bar
on its own (so this is an oracle's pairing and only a first look; what was
implemented was measured through the chain).  "Kept" is the bars the guard
would still change: better / same / worse (notes).  Tuning is the first and
fresh hundreds, seen is the other two.

*Printed values written in* (tuning 15 / 1 / 0, +59; seen 1 / 2 / 2, +2):

| the bar is written only if … | tuning kept | tuning refused | seen kept | seen refused |
|---|---|---|---|---|
| **Audiveris's bar is not the file's bar as it was** | 15 / 1 / 0 (+59) | none | 1 / 2 / 1 (+3) | 0 / 0 / 1 (-1) |
| Audiveris's bar is the new bar | 3 / 0 / 0 (+11) | 12 / 1 / 0 (+48) | none | 1 / 2 / 2 (+2) |
| the new bar shares no fewer notes with Audiveris's than the old | 13 / 1 / 0 (+48) | 2 / 0 / 0 (+11) | 1 / 2 / 1 (+3) | 0 / 0 / 1 (-1) |
| the new bar shares more notes with Audiveris's than the old | 7 / 0 / 0 (+32) | 8 / 1 / 0 (+27) | 1 / 1 / 0 (+5) | 0 / 1 / 2 (-3) |
| the second reading is not the file's bar as it was | 11 / 1 / 0 (+54) | 4 / 0 / 0 (+5) | 1 / 1 / 1 (+3) | 0 / 1 / 1 (-1) |
| the second reading is the new bar | 3 / 0 / 0 (+8) | 12 / 1 / 0 (+51) | none | 1 / 2 / 2 (+2) |
| the new bar shares no fewer notes with the second reading than the old | 7 / 0 / 0 (+35) | 8 / 1 / 0 (+24) | 1 / 1 / 0 (+5) | 0 / 1 / 2 (-3) |
| Audiveris or the second reading is the new bar | 5 / 0 / 0 (+17) | 10 / 1 / 0 (+42) | none | 1 / 2 / 2 (+2) |

Only the first costs nothing.  Asking for agreement *with the change* (the
key rule's form) refuses eleven to thirteen of the sixteen tuning bars:
Audiveris is 0.50 to 0.58 on these sets and rarely holds a bar of running
eighths exactly, so its silence says nothing; its agreement with the bar
*as it was* does.  The two forms that also catch the second worse bar cost
27 and 24 notes of the tuning sets' 59.

*Clef as printed* (tuning 4 / 0 / 0, +11; seen 1 / 1 / 2, -15):

| the clef is set only if … | tuning kept | tuning refused | seen kept | seen refused |
|---|---|---|---|---|
| Audiveris has the bar under the new clef | none | 4 / 0 / 0 (+11) | 1 / 0 / 0 (+1) | 0 / 1 / 2 (-16) |
| the second reading was written under the new clef | none | 4 / 0 / 0 (+11) | 1 / 0 / 0 (+1) | 0 / 1 / 2 (-16) |
| Audiveris's bar or the second reading is the new bar | none | 4 / 0 / 0 (+11) | 1 / 0 / 0 (+1) | 0 / 1 / 2 (-16) |
| the new bar shares no fewer notes with Audiveris's than the old | 3 / 0 / 0 (+9) | 1 / 0 / 0 (+2) | 1 / 1 / 0 (+1) | 0 / 0 / 2 (-16) |

The first three take the wrong bars out and all four tuning bars with them;
the last keeps three of the four, and refuses the two wrong bars only
because Audiveris has no staff there at all.  Both other readers write a
line's clef the way Copisteria's writer does and miss the change the rule
exists to put in: on 6636042_p1-s1, four bars better, Audiveris and the
second reading both have the bass clef throughout.  So no witness guard was
taken for the clef.
What separates the wrong system is where the clef *is*.  Over the four
hundreds, of the clefs the detector saw at 0.5 or more after the first clef
of a staff's line, 119 overlap that first clef by three quarters of the
smaller box's height or more and 24 by nothing; none between.  On the
engraved sets all 27 overlap fully.  21 of the 24 are on the file's top
staff: the clef of the vocal staff above, cut by the top of the picture,
read beside the piano staff's own.  22 are the same clef as the file has the
bar under, so the rule never moved a note for them; the other two are the
wrong system here and a three-staff file of the fresh hundred, where the
rule had changed nothing.

*Second reading taken* (28 / 1 / 1): the rule is already "Audiveris read
exactly that", and the one worse bar has both witnesses for it.  Nothing a
witness can say.  *Triplets written in* (18 / 0 / 0), *fuller bar* (5 / 1 /
0), *plain tuplets* (1 / 0 / 0): no worse bar, nothing to guard; every
witness guard tried on the triplets would refuse 6 to 14 of the 15 tuning
bars (Audiveris holds the triplet bar exactly once in 18).

### What went in

**1. Printed values, and the bar the engines agree on** (`rhythm.as_read`,
its new `agreed`; `two_engines.agreed_bars`; `set_frame`'s new `other`).
A bar that does not add up, whose heads at their printed values do, is still
rewritten, unless the second engine's file holds the bar note for note as
the file has it under the frame as set (staves matched and bars paired as
`compare_staves` does; a bar with no note is no witness).  Then nothing is
written and the bar is a `rhythm-as-printed` offer, saying why, with the
rebuilt bar as its suggestion: the app's "Use the rhythm as printed".
Triplets are written in as before: no triplet bar on any set was one the
engines agreed on, so there was nothing to measure a guard on.  For this the
second engine is now read *before* `set_frame` (it used to be read after);
what is done with its reading or its failure is where it was.  The first
engine's second reading is framed with the same witness.

**2. A clef that is not on the staff** (`frame._not_this_staffs`, `_level`;
`set_frame` now gives the frame the readings with their boxes,
`rhythm.load`).  A staff's bars are taken a line at a time (a bar starting
further left than the one before starts a line); the line's clefs seen at
0.5 or more are grouped by standing level (overlapping by a quarter of the
smaller height: the measured values are 0, and 0.75 and up); where there is
more
than one group, the staff's is the one nearest the median of the line's note
heads, and with no head to say so, none is.  The other clefs are not used.
Where one of them is another clef than the file has the bar under, it is an
open `detections-differ` doubt on the bar with the change as a suggestion in
words (there is no button for moving a bar under a clef).  Readings without
boxes are treated as before.  **This is a check on the evidence, not a
second witness**, and it is here because the fault is visible in the
picture, not because a table said so.

No new kind of doubt.  The app is unchanged.

### Before and after

The same harness, the guards in (the per-rule columns again for test2; the
other three sets' files are byte for byte the same with and without the
guards, so their columns above stand):

| set | Copisteria alone | chain before | chain after | bars the guards change |
|---|---|---|---|---|
| first hundred (tuning) | 4,911 / 5,691 | 5,107 | 5,107 | none |
| fresh hundred (tuning) | 4,841 / 5,965 | 5,137 | 5,137 | none; one doubt more (below) |
| held-out (seen) | 4,880 / 5,453 | 4,902 | 4,902 | none |
| test2 (seen, **and tuned on**) | 4,775 / 5,928 | 4,804 | 4,821 | 3, all better: +1 (the rhythm), +16 (the clef) |

| rule, on test2 with the guards in | bars: better / same / worse, notes |
|---|---|
| clef as printed | none (was 2: 0 / 0 / 2, -16) |
| printed values written in | 2: 1 / 0 / 1, +3 (was 3: 1 / 0 / 2, +2) |
| second reading taken | 8: 7 / 0 / 1, +13 |
| triplets written in | 3: 3 / 0 / 0, +16 |
| key signature as printed | 4: 4 / 0 / 0, +15 |
| all together | 16: 14 / 0 / 2, +46 (was 19: 14 / 0 / 5, +29) |

- Bars exact 557 to 558, wrong bars 276 to 275 on test2; doubts 801 to 799
  (open 682 to 683).  On 5000459 the bar left alone is one the engines agree
  on, so its `engines-differ` doubt is gone and its only doubt is the offer:
  an open doubt on a right bar.
- One doubt more on the fresh hundred, no note: 6641170_p3-s3, a file of
  three staves, where a treble clef seen among the lowest staff's signs is
  not level with it (`detections-differ`, open).  The rule had not set it.
- The review order is untouched (`review.py`); its AUC over all open doubts,
  as `score.py` counts it now, 0.733, 0.718, 0.719, 0.703 on the four sets.

### The engraved sets

On copies of the caches (`work/roundtrip-multi`, `work/percussion-multi`,
`work/repeats-next`; deleted afterwards), no `--fresh`, the tools as they
are: `roundtrip.py --two`, `percussion.py --two`, `repeats.py`, clean and
`--degrade photocopy`.

| set | to hold | after |
|---|---|---|
| generated, clean | 4,827 / 4,831 | 4,827 |
| generated, photocopy | 4,824 | 4,824 |
| percussion, clean | 17,193 / 18,319 | 17,193 |
| percussion, photocopy | 17,228 | 17,228 |
| repeats, clean | 2,431 / 2,713 | 2,431 |
| repeats, photocopy | 2,435 | 2,435 |

All 136 MusicXML files are byte for byte the morning's (the run kept from
"The key signature as printed"), and all 136 sidecars are the same but for
the folder's name.  No bar that printed values or triplets were written into
on these sets is one the engines agreed on (none refused; the 56 and 54
`written-as-printed` changes on percussion, clean and photocopied, stand as
they were, and the other four sets have none), and every clef seen after a
line's first stands level with it (27 of 27).  So there was no trade to
weigh: the guards cost no engraved note.

### One reading of a third unread hundred (`work/olimpic-test3`)

`samples.test.txt`, the ids of `work/olimpic-heldout` and
`work/olimpic-test2` taken out, one system from each of the 100 songs with
`random.Random(20261115)` (songs sorted, the song's remaining systems
sorted, one `rng.choice` each); the seed and the list written before the
first engine started and before any guard was looked for; 0 ids shared with
any set read before, 0 songs with dev; 15 are a page's first system.  Read
as test2 was (Copisteria `plain`, Audiveris 5.6.2 three ways, the small
detector) into `work/olimpic-test3`: 82 minutes by the clock with two at
once, 9,799 engine-seconds (medians 14.3, 57.7, 11.2 s; slower than test2's
9.9, 35.9, 7.6 because the measuring above ran on the same machine
meanwhile).  Audiveris read nothing on one system (6209608_p5-s4).  Scored
once, after the code was frozen; nothing was changed afterwards.

| | notes right | bars exact | wrong bars |
|---|---|---|---|
| Copisteria alone | 5,243 / 5,933 (0.884) | 621 / 848 | 216 |
| Audiveris alone | 3,499 (0.590) | 373 | 464 |
| the chain before (both guards off) | 5,265 (0.887) | 629 | 208 |
| **the chain after** | **5,265 (0.887)** | **629** | **208** |

| rule | bars changed: better / same / worse, notes |
|---|---|
| clef as printed | none |
| time as printed | none |
| plain tuplets | 1: 1 / 0 / 0, +2 |
| triplets written in | 4: 3 / 1 / 0, +16 |
| printed values written in | 5: 2 / 2 / 1, +6 |
| fuller bar | none |
| second reading taken | 8: 5 / 0 / 3, **-14** |
| agreed rhythms | none |
| dropped bar put in | none |
| key signature as printed | 6: 5 / 1 / 0, +13 |
| the two guards | none |
| all together | 23: 15 / 4 / 4, +22 |

- **The guards did nothing here.**  No bar that printed values were written
  into was one the engines agreed on (5 written, with the guard and
  without), and the clef rule changed no bar at all.  The clef check set
  one clef aside, on a bar the rule had not changed (6726319_p1-s2: a treble
  clef among the upper staff's signs, not level with it, the file in the
  bass clef; one `detections-differ` doubt more, 714 to 715).  The files of
  all 100 systems are byte for byte the same with the guards and without.
  So each guard's record is still one system, on the hundred it was chosen
  on, and no cost anywhere: 500 real systems, the six engraved figures, the
  fleet.
- **The second reading taken lost notes for the first time**: 5 bars
  better (+7), 3 worse (-21).  All three are an octave: 6570192_p2-s3, two
  bars under an 8va line (8 of 8 and 12 of 12 right, to none), another system
  of the song whose bar it made worse on test2; and 6753259_p3-s4 (a C1
  written C2).  In each the first reading had the octave right and the small
  detector and Audiveris both missed the line, as on test2.  Over the three
  unseen hundreds the rule is 18 better, 1 the same, 4 worse (+12 notes), and
  the four worse are all this.  The guard that would catch it ("the second
  reading is the first's notes in other octaves") was measured on engraved
  percussion in "The frame" and lost there (a photocopied piece 267 to 252,
  where the first reading's octave line was the mistake).  Not measured on
  real paper before today, and not to be tuned on this hundred now.
- Printed values: 2 better, 2 the same, 1 worse (6592539_p1-s4, 2 of 4 right
  to 0; Audiveris holds none of its notes either way, so no witness).  Over
  the three unseen hundreds 3 better, 4 the same, 2 worse (+9) with the
  guard (3 worse and +8 without it), against 15 better of 16 and +59 on the
  tuning sets.
- Triplets 3 better, 1 the same, on three systems; the key rule 5 better,
  1 the same, on one (6568021_p1-s3); a plain tuplet, 1 better.  No clef, no
  fuller bar.
- The chain as a whole: +22 notes on Copisteria's 5,243, 23 bars, 15 better,
  4 the same, 4 worse.  Held-out +22, test2 +29 (+46 with the guards tuned
  on it), test3 +22: about twenty notes in six thousand on systems no rule
  has seen, a third of a point.
- The listing holds: 7 wrong bars of 208 with no doubt naming them, 5 bars
  the engines agree on wrong of 312; the review order's AUC 0.777 over 748
  pairs (confidence alone 0.690).
- This hundred is spent.  The test split has 1,193 systems left, all from
  songs read three times now.

### The fleet

`sheeets transcribe` on the eight cases with `--reuse` into
`fleet/out/transcribe/two-guards`: every MusicXML is byte for byte
`two-keysig`'s, and every sidecar is the same but for the folder's name in
its paths.  No clef set aside, no rhythm refused.

### Rejected, or considered and not done

- **A witness for the clef**, in each form in the table above: the three
  that ask a witness for the clef itself refuse all four good bars of the
  tuning sets.
- **A witness that agrees with the change**, for printed values and for
  triplets: refuses most of what is right (tables above).  Audiveris's
  agreement with the bar as it was is worth something; its not holding the
  new bar is not.
- **Copisteria's second reading as the witness against a rewrite** ("the
  second reading is the file's bar as it was"): 4 good tuning bars refused
  for 1 wrong bar of the seen sets.  The small detector repeats the first
  one's bar far more often than Audiveris does, right or wrong.
- **The same guard on the triplets.**  Not measured to do anything: 0 of 18
  piano bars and no engraved bar had the engines agreeing.  Left out rather
  than shipped untested.
- **Refusing every printed-value rewrite of a bar with a second voice**
  (both worse bars are a held note or chord in one voice and moving notes in
  another): not tried.  It would be designed on two bars of a spent set and
  nothing else, with no witness in it; 6993176 stays wrong.
- **Anything for the second reading taken.**  One wrong bar in 30, an octave
  line both witnesses missed; "The frame" has the measurement of the only
  guard that would see it (it lost).
- **"The staff has no match in Audiveris's file"** as the clef guard: it
  separates the same bars on these four sets (the wrong system's lower staff
  is unmatched) and is a coincidence; the clef is on another staff whether
  or not Audiveris counted the staves.

### Found and left alone

- 6993176_p1-s4 and 6570192_p2-s4 (above): two bars the chain still makes
  worse on test2.
- Time as printed, agreed rhythms and dropped bars have no real-piano record
  at all, good or bad.  `take_agreed_rhythms` is still "the first rule to
  remove if a real key disagrees"; no key has had the chance.
- The clef census found 23 clefs of the staff above read into the top
  staff's first bar.  They change nothing today.  They would if the two
  staves were under different clefs.
- A rhythm offer on a right bar (5000459) is a doubt a person has to read
  that the old code had resolved wrongly; one such on 400 systems.

Tests: 5 in `test_frame.py`, 3 in `test_rhythm.py`, 2 in
`test_two_engines.py` (749 in all).  The harness, the selection list of the
third hundred (seed 20261115) and the per-bar results were scratch files of
the session; the readings are in `work/olimpic-test3` (gitignored).

### The eighth deploy (2026-11-13)

Image `fe0fbb5f4615`, 749 tests in the smoke run, bundle unchanged
(`index-CToHPTbl.js`), health OK: the two guards on printed values and on a
clef that is not the staff's. Engraved sets and fleet byte-identical before
it went (the agent's runs on the final code; not re-run by hand).

## Percussion: where the wrong notes are, and what was done (2026-11-14)

The owner's priority as of today: the ingest as close to every note right as
it can be got, percussion first.  This section is the anatomy of what the
engraved percussion benchmark still loses, what of that is the count's fault
and not the reading's, two sets of pieces no rule had seen, what was built,
what those sets did to it, and what is left.  **The short of it: 144 notes
gained on the pieces the fix was made on, and on pieces it had not seen as
many bars made worse as better.  It is in the code as an offer, the file changes
in four bars of the 43 pieces, and the percussion figure is where it
was.**  Every figure from the engraved sets is a ceiling: one engraver,
simulated damage.  None of it says what real paper gives.

**How it was measured.**  As on 2026-11-13: the live `read_with_two_engines`
with `transcribe` replaced by a loader of the readings each tool run left
(`first/`, `second/`, `again/`), over `work/percussion-multi` read only
(43 of the 45 pieces; kit-04 cannot be engraved and Audiveris returns
nothing for triangle-01).  Before anything was changed it gave the tools'
figures to the note: 17,193 and 17,228 of 18,319 (2,022 and 2,022 of 2,475
bars).  The tools themselves were run at the end, on copies.  "Before" is
always the source as it stood this morning, kept as a copy and put first on
the path.

### Every wrong bar, by cause

A wrong bar is one staff's bar where file and key differ (`notes.compare`;
`place` scoring for an unpitched piece, as the tool does).  Each is put to
the first cause it fits, in the order of the table.  "Audiveris exact" and
"second reading exact" are that reading, aligned with the key on its own,
holding the key's bar note for note.  "Heads seen" is Copisteria's own
`.reading.json` holding, in that bar, as many noteheads on each line as the
key has notes (grace notes apart); "and values" the same with each head's
note value and dots.  The existing rebuild (`rhythm.rebuild`) gives the
key's bar in none of them: where it could, the chain had already written it.

Percussion, clean: 17,193 right, 1,126 lost in 285 bars.

| cause | bars | notes lost | extra notes | flagged | open | Audiveris exact | second reading exact | either | heads seen | and values |
|---|---|---|---|---|---|---|---|---|---|---|
| bar not in the file | 14 | 131 | 0 | 0 | 0 | 0 | 0 | 0 | | |
| bar the key does not have | 17 | 0 | 105 | | | | | | | |
| bar in the file with no note in it | 3 | 15 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| notes in a bar the key has empty | 2 | 0 | 7 | 2 | 2 | 0 | 0 | 0 | 0 | 0 |
| frame: the clef is not the key's | 24 | 116 | 116 | 24 | 24 | 0 | 0 | 0 | 0 | 0 |
| line or pitch only, the rhythm right | 55 | 164 | 164 | 52 | 38 | 22 | 12 | 30 | 32 | 32 |
| a tuplet in the bar (the key's or the file's) | 64 | 420 | 399 | 64 | 64 | 4 | 11 | 15 | 37 | 23 |
| grace notes in the bar | 8 | 20 | 19 | 8 | 8 | 3 | 1 | 4 | 5 | 1 |
| notes missing, the rest right | 25 | 45 | 0 | 21 | 19 | 4 | 9 | 12 | 0 | 0 |
| extra notes, the rest right | 1 | 0 | 1 | 1 | 0 | 0 | 1 | 1 | 1 | 1 |
| rhythm only, two voices on the staff | 30 | 55 | 55 | 16 | 16 | 6 | 1 | 7 | 30 | 8 |
| rhythm only, one voice | 23 | 36 | 36 | 23 | 23 | 5 | 10 | 15 | 20 | 7 |
| fewer notes read, and others wrong | 15 | 94 | 33 | 13 | 13 | 1 | 4 | 5 | 0 | 0 |
| more notes read, and others wrong | 2 | 12 | 14 | 2 | 2 | 0 | 0 | 0 | 0 | 0 |
| the same count, line and rhythm both wrong | 2 | 18 | 18 | 2 | 2 | 0 | 0 | 0 | 0 | 0 |
| **all** | 285 | 1,126 | 967 | 228 | 211 | 45 | 49 | 89 | 125 | 72 |

Percussion, photocopy: 17,228 right, 1,091 lost in 284 bars.

| cause | bars | notes lost | extra notes | flagged | open | Audiveris exact | second reading exact | either | heads seen | and values |
|---|---|---|---|---|---|---|---|---|---|---|
| bar not in the file | 14 | 131 | 0 | 0 | 0 | 0 | 0 | 0 | | |
| bar the key does not have | 16 | 0 | 85 | | | | | | | |
| bar in the file with no note in it | 3 | 15 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| notes in a bar the key has empty | 1 | 0 | 3 | 1 | 1 | 0 | 1 | 1 | 0 | 0 |
| frame: the clef is not the key's | 24 | 116 | 116 | 24 | 24 | 0 | 0 | 0 | 0 | 0 |
| line or pitch only, the rhythm right | 47 | 120 | 120 | 43 | 40 | 20 | 15 | 31 | 34 | 34 |
| a tuplet in the bar (the key's or the file's) | 69 | 419 | 377 | 69 | 69 | 10 | 9 | 19 | 32 | 19 |
| grace notes in the bar | 6 | 16 | 15 | 6 | 6 | 2 | 1 | 3 | 4 | 1 |
| notes missing, the rest right | 26 | 50 | 0 | 22 | 20 | 2 | 8 | 10 | 1 | 1 |
| rhythm only, two voices on the staff | 27 | 49 | 49 | 13 | 13 | 5 | 2 | 7 | 27 | 5 |
| rhythm only, one voice | 27 | 47 | 47 | 27 | 27 | 10 | 10 | 20 | 22 | 7 |
| fewer notes read, and others wrong | 17 | 78 | 34 | 17 | 17 | 4 | 6 | 8 | 0 | 0 |
| more notes read, and others wrong | 5 | 36 | 42 | 5 | 5 | 0 | 0 | 0 | 0 | 0 |
| the same count, line and rhythm both wrong | 2 | 14 | 14 | 2 | 2 | 0 | 0 | 0 | 0 | 0 |
| **all** | 284 | 1,091 | 902 | 229 | 224 | 53 | 52 | 99 | 120 | 67 |

The notes lost in bars where another reading holds the key's bar are the
most any choice between readings could buy: Audiveris 68 clean and 114
photocopied, Copisteria's second reading 99 and 99, either 162 and 199 --
a seventh of the loss.  The other six sevenths are in no reading.

**Half the loss is five pieces, and eight tenths is eight** (clean; the
photocopy has the same eight):

| piece | notes lost | what it is |
|---|---|---|
| vibraphone-06 | 197 | the page is not the key (below): LilyPond's own bar checks fail in bars 2, 3, 7 and 17 and the first line runs off the paper |
| marimba-02 | 173 | 124 under an octave sign: an 8 with a dashed line *under* the upper staff (ottava bassa); Copisteria's detector calls it `octave_8a` or `octave_8b` about evenly (the engraved sign is a bare 8 either way) and its writer raised the notes; Audiveris reads no octave sign at all, and the chain takes Copisteria's second reading where it is Audiveris's, so the file is an octave out both ways.  36 more in bars the reader called tuplets that are not |
| snare-05 | 118 | 105 in quintuplet bars (ten eighths in 4/4, a 5 over each beam of five) written as a mix of plain notes and triplets; 13 with grace notes |
| glockenspiel-02 | 116 | every note: the clef prints a 15 over it (two octaves up) and the detector has only `clef_G2_8a` |
| snare-03 | 113 | twelve bars of a one-line staff.  Copisteria's detector sees the heads, beams and barlines (198 boxes) and no clef, its reading keeps ten tokens of them and its file has two bars; Audiveris returns nothing |
| timpani-06 | 73 | 57 in tuplet bars: quintuplets, and bracketed sixteenth triplets with a value misread |
| bass-drum-02 | 68 | 67 in triplet bars of up to 55 notes, a head missed or the triplets placed wrong |
| vibraphone-04 | 65 | 64 in eight bars of seven in the time of four (three quarters and an eighth under a bracket), written as triplets |

By family, lost of written, clean: vibraphone 277 of 1,778, snare 256 of
2,209, marimba 175 of 3,540, glockenspiel 128 of 705, timpani 96 of 2,314,
bass drum 82 of 2,078, kit 82 of 3,924, xylophone 23 of 1,529, tambourine 7
of 180.  The unpitched pieces together: 7,964 of 8,391 right (0.949) clean,
7,957 photocopied; the pitched ones 9,229 and 9,271 of 9,928.

**The tuplet row by what the key writes** (notes lost, clean / photocopy):
triplets 134 / 150; five in the time of four 120 / 120; no tuplet in the key
and one in the file 95 / 60; seven in the time of four 64 / 64; six in the
time of four 7 / 19; a triplet and a sextuplet 0 / 6.  Copisteria's detector
has a class for a tuplet's number (`tupletNum`, 299 seen on the clean set)
that does not say which number, and bracket classes `tuplet_3` (106),
`tuplet_6` (32) and `tuplet_5` (1); a 5 was boxed as `tuplet_6` more than
once.  So the figure says *that* there is a tuplet and where; how many notes
it holds has to come from the beam or the bracket.

**The bars the chain itself made worse** (Copisteria's file as written holds
the key's bar and the finished file does not): 7 bars and 30 notes clean,
none photocopied.  Six are the marimba's octave bars, where the frame put the
first reading right by chance of the detector's class and the second reading,
equal to Audiveris's, was then taken; one is an extra note.

### What the count gets wrong

Looked for by taking every wrong bar where the file, Audiveris and
Copisteria's second reading all hold the same notes (42 bars and 160 notes
clean, 31 and 102 photocopied) and putting the page beside the key.

| what | notes | which way |
|---|---|---|
| **kit-02: a snare quarter printed as an eighth.**  The key has the snare's quarter notes in the lower voice with their stems up; LilyPond prints each on the stem of the hi-hat's beamed eighth above it, so the page shows one chord of two heads on one beamed stem.  All three readings write an eighth, which is what is printed | 33 clean, 33 photocopied (17 bars) | counted wrong, read as printed |
| **vibraphone-06: the page is not the key.**  `musicxml2ly` writes bars LilyPond's bar checks reject (bars 2, 3, 7, 17: "barcheck failed at 7/16", "Bar number is 9; expected 10"), bar 4 is printed with two of its ten notes before a double bar, and the first line runs off the right edge of the paper.  287 notes in the key, 90 right clean and 89 photocopied, and 105 / 85 of the notes "in bars the key does not have" are this piece.  Nothing can be said of the reading from this key | 197 / 198 lost, of which 30 in bars all three readings agree on | unknown; the piece should not be scored |
| **a septuplet the key rounds.**  The keys are MuseScore exports at 480 divisions to the quarter, which cannot hold seven in the time of four: a septuplet quarter is written 274 ticks (it is 274 and two sevenths), the group ends a tick short and everything after it starts a tick early.  A reading that writes the tuplet exactly could never be counted right | 64 (vibraphone-04, 8 bars) | could not be counted right however read; wrong today as well, so no note of the 17,193 changes |
| marimba-02, bar 93: a time signature inside the bar, LilyPond's bar check off by 1/960 | 22 | not looked at further |

So the figure to quote for what was read rightly of what the page prints,
before today's changes, is 17,136 of 18,032 (0.950) clean and 17,172
(0.952) photocopied -- vibraphone-06 left out and kit-02's 33 counted --
against the tool's 17,193 and 17,228 of 18,319 (0.939, 0.940).  **This is
bookkeeping, not accuracy gained.**

What was done about it: `notes.exact_tuplets` (a copy of a tree with a
tuplet note whose written length is its printed value's, rounded to the
file's divisions, set to that value exactly; a `<backup>` goes back to where
it went before) and `tools/percussion.py` scores both trees through it.  On
the files as they were this changes no figure on any set (percussion 17,193
and 17,228 with it and without).  kit-02 and vibraphone-06 are left in the
tool as they are, so that its figures stay comparable with every earlier
section; they are named here.

### What the count does not see

`notes.compare` counts a note by its time, its length and its line.  On the
14 unpitched pieces, of the notes that are right by that count (clean /
photocopy):

- **Notehead shapes.**  x written x 1,316 / 1,313; **x written as an
  ordinary head 126 / 123**; a slashed head as ordinary 98 / 96 (kit-05); a
  diamond as ordinary 31 / 20 (kit-01); a triangle as ordinary or x 20 / 20;
  an ordinary head written x 1 / 4.  So about 276 notes of 8,032 that count
  as right have the wrong head.  Copisteria has no notehead class at all;
  every shape in the file is Audiveris's, copied where both engines put a
  note at the same time on the same line.  Of the 126 x-heads missing,
  Audiveris has no note at that time in 44, plain heads on other lines in
  44, a plain head on the same line in 17, an x on another line in 4, and an
  x on the same line that was not copied in 17 (the bar's notes pair off
  differently).  At most 21 more could be copied by anything in this code.
- **Grace notes.**  269 in the keys, 248 / 264 in the files.  In bars that
  are otherwise right, 20 / 3 of the key's grace notes are not in the file.
  The 98 flams read as ordinary notes on 2026-11-10 are now read as grace
  notes.
- **Rests.**  Of 1,824 / 1,823 bars right in every note, 26 / 34 have rests
  that differ from the key's.
- **Rolls.**  159 notes of the keys carry a tremolo stroke.  No file has a
  tremolo mark: Copisteria has no class for one and Audiveris returns none.
  88 / 95 of those notes are at least right as notes; 35 / 30 are written
  *shorter* -- LilyPond draws the stroke on a beamed note as a short bar
  across the stem, and the reader takes it for a second beam (an eighth
  read as a sixteenth) -- and 36 / 34 have no note at their time and place.

### A second set, picked before any fix

`tools/percussion_pick.py`'s source is on this machine (`fleet/datasets/pdmx`:
the index, `percussion.jsonl` and the archive), so the held-out set is new
pieces, not a split of the 45.  Written down before anything was read: seed
20261114; the tool's rules unchanged (no licence conflict, one part, 16 to
120 bars, the family by the part's name); the 45 left out; quota in the
tool's family order snare 6, kit 6, timpani 3, marimba 4, vibraphone 1 --
the only families with anything left (38, 68, 3, 24 and 1 pieces; every
bass drum, cymbal, triangle, tambourine, glockenspiel, xylophone and
tubular-bells piece that qualifies is already in the 45).  20 pieces,
`work/percussion-heldout` (`picked/` holds the files and `picked.json`),
engraved and read by the tool as the 45 were, clean and photocopy, with this
morning's source.  Its results were not opened until the code was frozen.
h-snare-01 cannot be engraved (LilyPond fails on the converter's file), so
19 pieces, 7,769 notes, 834 bars.

That set was spent on finding two faults (below), so a second was picked the
same way before they were mended: seed 20261115, the 45 and the first twenty
left out, snare 7, kit 8, marimba 5 (timpani and vibraphone have nothing
left), `work/percussion-heldout2`, names `g-`.  All 20 engrave: 9,376 notes,
1,023 bars.  Its results were opened once, after the mended code was frozen.

### What was built

**1. A tuplet the page marks whole** (`rhythm.marked`, `rhythm.MARKED`).  The
rebuild of 2026-11-13 allows only triplets, because with other ratios and
nothing but the bar's sum to go on, a triplet with a head missed "fills
exactly" as a quintuplet (invented on three pieces, right nowhere).  What
that left out is the evidence the page prints: **where the group begins and
ends.**  A group is marked whole when one figure stands over its middle and

- the notes one run of beams ties are exactly the group -- all of them and
  no other, evenly spaced (no gap more than one and a half times the
  smallest), the beam ending at the first and last stems; or
- the group is the events from one end of a bracket to the other
  (`spanEnd_bl` / `spanEnd_br`, or the top pair).

Its printed length must be three halves, or five or seven fourths, of a
power of two of quarters, and it takes that power of two; three events are
only ever a triplet.  Such a group is that and nothing else: no triplet may
run into it and its notes are not plain.  The rest is as before -- every
figure over a group, each voice filling the bar exactly, one way only, heads
paired one for one with the file's notes, no note made or moved on the staff.

Each guard is a failure that was measured first, on the 43 pieces:

| without it | what happened |
|---|---|
| the figure required | (2026-11-13) quintuplets invented on three pieces |
| the beam ending where the heads do | snare-06, bar 16: six sixteenths under a 6 with the *first* head not read are five evenly spaced under one beam and one figure; written five in four, 4 notes right to 1.  The beam starts most of a head's width before the first head that was read |
| the figure seen once | timpani-06: the number is boxed as `tupletNum` and, at the same place, the tuplet as `tuplet_6`; two figures over one group refused it |
| a stray bracket end | vibraphone-04: a second left end, faintly seen, between a bracket's two ends hid the bracket.  Every left end since the last right end is tried; groups that overlap are both dropped |
| three under a bracket are a triplet | timpani-06, five bars: a bracketed triplet of sixteenths with the middle one read as a thirty-second is five thirty-seconds long, "five in the time of four"; written so, 7 notes right to 5 |

**2. A stem says which voice a note is in** (`rhythm.layout`).  On a kit staff
the reader puts some of the bass drum's notes (stems down) in the voice of
the cymbals (stems up), and then neither voice fills the bar and the bar is
not rebuilt.  Where the reader has exactly two voices, one mostly stems up
and the other mostly stems down, each note with a stem goes to the voice of
its stem.  Nothing else changes: such a bar is then rebuilt and written or
offered by the rules of 2026-11-13 (printed values written only where the
file's bar does not add up and the reader called nothing a tuplet).

**3. The scoring**, above: `notes.exact_tuplets`, in `tools/percussion.py`.

No new kind of doubt, so nothing in `app/`.

### The 43 pieces it was made on: marked bars written in

As first frozen, a bar all of whose tuplets are marked whole was **written
in**.  From cache, this morning's source against that, each key bar whose
count of right notes changed, by what the file says was done to it:

| | clean | photocopy |
|---|---|---|
| notes right, before | 17,193 | 17,228 |
| notes right, marked bars written, scored as before | 17,281 | 17,326 |
| the same, tuplets scored at their exact lengths | 17,337 | 17,382 |
| tuplets marked whole: bars changed / better / worse | 15 / 15 / 0 (+134 notes) | 14 / 14 / 0 (+149) |
| ... of them five in four | 5 (snare-05 3, timpani-06 2; +50) | 4 (+40) |
| ... seven in four | 7 (vibraphone-04; +56, countable only with the exact scoring) | 7 (+56) |
| ... triplets | 3 (bass-drum-02 2, kit-01 1; +28) | 3 (+53) |
| voices by stem, then printed values written | 3 / 3 / 0 (kit-05; +6) | 1 / 1 / 0 (+2) |
| a second reading taken that was not before | 2 / 2 / 0 (+4) | 1 / 1 / 0 (+3) |

Every changed bar was then the key's bar note for note.  `tools/percussion.py`
on a copy of the cache gave the same 17,337 and 17,382; `tools/roundtrip.py`
and `tools/repeats.py` on copies gave 4,827, 4,824, 2,431 and 2,435 as
before; of 500 real piano systems two bars changed (one to the key's, one
rewritten and no better); the eight fleet cases were byte-identical, files
and doubts.  **That is the figure this section does not claim**, for what
follows.

### The first held-out set: two faults

Once, on the 19 pieces of `work/percussion-heldout`:

| | clean | photocopy |
|---|---|---|
| Copisteria alone | 6,689 of 7,769 | 6,703 |
| Audiveris alone | 6,722 | 6,017 |
| the chain, this morning's source | 6,782 (626 of 834 bars) | 6,797 (628) |
| the chain, as first frozen | 6,758 | 6,785 |
| bars changed / better / same / worse | 4 / 0 / 1 / 3 | 2 / 0 / 1 / 1 |

Not one bar better, and both faults were the marked rule's:

- **It took bars away from the rule of the day before.**  h-kit-03, two bars
  clean and one photocopied: sixteenth triplets beamed in threes, written in
  as `TRIPLETS` this morning and right (40, 39 and 40 notes).  A 3 stands
  over some of the groups and not the others; the voice was then "some
  marked, some not", which was classed with the figure offers, and the bars
  were no longer written: 29, 28 and 28 notes right.  The 43 pieces have no
  such bar.
- **Three notes under a beam are a triplet too.**  h-snare-04, one bar: a
  beamed triplet of eighths with the middle one read as a sixteenth is five
  sixteenths long and was written five in four, 9 notes right to 7.  The
  guard existed for brackets and not for beams.

(h-snare-03, one bar, clean and photocopied: written by the marked rule in
place of `take_agreed_rhythms`, to the same notes.)  The stem rule changed no
bar.  It was first blamed for the kit bars, taken out, the set run again to
the same figures, and put back: a diagnosis is a measurement too.

Both were mended, each from a failing test: a group of three is a triplet
whatever marks it, and a voice of one value beamed in threes is `TRIPLETS`
as before whether or not a figure marks some of its groups.  The 43 pieces
kept their 17,337 and 17,382, this set went back to exactly 6,782 and 6,797,
and that is tuning on a held-out set, which is why there is a second.

### The second held-out set, once

The 20 pieces of `work/percussion-heldout2`, the mended code frozen:

| | clean | photocopy |
|---|---|---|
| Copisteria alone | 8,143 of 9,376 | 8,166 |
| Audiveris alone (it returns nothing for two pieces) | 7,430 | 7,222 |
| the chain, this morning's source | 8,229 (655 of 1,023 bars) | 8,247 (656) |
| the chain, mended | 8,227 | 8,267 |
| tuplets marked whole: bars changed / better / worse | 1 / 0 / 1 (-2 notes) | 3 / 2 / 1 (+20) |
| voices by stem | 0 | 0 |

Four bars written, two better and two worse.  The two better are a bar of
sixteenth quintuplets (g-snare-01, 0 of 20 notes right to 20) and one of
g-snare-04 (10 of 12 to 12), both photocopied.  The two worse are one bar of
g-snare-04, clean and photocopied: beat three is a sextuplet -- two eighths
and two sixteenths under a 6 -- and the second eighth was read as a
sixteenth.  An eighth and three sixteenths are five sixteenths, evenly
spaced, under one beam ending where they do, with one figure over the
middle: every guard passes, and it was written five in four, 12 notes right
to 10.

So what the 43 pieces could not show is the weak point of the whole idea:
**the count of a marked group comes from the values read, and one value
misread inside a triplet or sextuplet makes a five.**  The page's 5 would
settle it, and the first engine's `tupletNum` does not say which number it
saw.  29 better and none worse where it was made; 2 and 2 where it was not.

### What is in the code

By the project's rule -- a reading that is not clearly what the page prints
is a suggestion -- **the marked rebuild is an offer**: a `rhythm-as-printed`
doubt ("with a tuplet under each figure whose beam or bracket marks its group
whole"), the rebuilt bar as its suggestion, taken bar by bar like the other
rhythm offers.  And so that a mark can never again touch what the rule of
2026-11-13 writes, `rhythm.rebuild` runs twice: first without marks, and what
that finds to write (`TRIPLETS`, `PLAIN`) stands as it is; only then with
them, where the bar can come out `MARKED` or `FIGURES`, both offers.  (Before
the two were kept apart a mark had also narrowed the search enough to make a
`TRIPLETS` bar of one the unmarked search did not rebuild: one bar of the
fresh piano hundred, to the key's as it happened.  It is an offer now.)

The stem rule stays: it changes nothing of how a bar is judged, only which
voice the heads are dealt to, and it made no bar worse anywhere.

With that, from cache, this morning's source against the final one:

| set | before | after | files changed |
|---|---|---|---|
| percussion, clean | 17,193 / 18,319 | **17,200** | 1 of 43 (kit-05: 3 bars by the stem rule, +6; one second reading taken, +1) |
| percussion, photocopy | 17,228 | **17,230** | 1 (kit-05: 1 bar, +2) |
| first held-out, clean / photocopy | 6,782 / 6,797 of 7,769 | the same | 0 of 19, 0 of 19 |
| second held-out, clean / photocopy | 8,229 / 8,247 of 9,376 | the same | 0 of 20, 0 of 20 |
| generated, clean / photocopy | 4,827 / 4,824 of 4,831 | the same | 0 of 16, 0 of 16 |
| repeats, clean / photocopy | 2,431 / 2,435 of 2,713 | the same | 0 of 9, 0 of 9 |
| piano, first hundred | 5,107 / 5,691 | 5,107 | 0 |
| piano, fresh hundred | 5,137 / 5,965 | 5,137 | 0 |
| piano, held-out hundred of 2026-11-13 | 4,902 / 5,453 | 4,902 | 1 |
| piano, `test2` / `test3` | 4,821 / 5,928, 5,265 / 5,933 | the same | 0, 0 |

No bar worse on any set.  The held-out piano hundred's one bar is the stem
rule: the left hand of a bar the key writes with unprinted triplets, 3 of
its 7 notes right before and 3 after, with a different note misplaced -- a
bar rewritten and no better, the kind the 2026-11-13 rule for printed values
already risked.  The exact scoring changes no figure on any set with the
final code (the septuplets it was needed for are offers).  These last
figures are from the cache harness, which has matched the tools to the note
each time both were run; the tools themselves were not run again on the
final code.

The offers the marked rebuild now makes, and what taking each would do:
on the 43 pieces 15 clean and 14 photocopied, every one the key's bar; on
the first held-out set 1 and 1 (the same notes the file has by another
rule); on the second 1 and 3 -- two better, two worse.

With vibraphone-06 left out and kit-02's 33 counted, as above: 17,143 of
18,032 (0.951) clean and 17,174 (0.952) photocopied.

### The fleet

The eight cases, `--reuse`, into `fleet/out/transcribe/two-perc`, against
`two-guards`: **every MusicXML byte-identical and every list of doubts the
same doubt for doubt** (timpani 59, prismatic 56, war 81, castell 74,
festival 84, fourminute 227, ruslan 168, essence 496), with the marked bars
written in, and again with the final code.  So there is no changed bar to put
beside its scan, and neither rule has yet fired on real paper -- not even as
an offer.

### Rejected, or measured and not done

- **Counting beams to tell a roll from a sixteenth.**  The detector gives one
  `beam` box for a group however many beams it has: of 4,300 sixteenths in
  bars that are right, 4,173 have one box over them and 45 two.  The stroke
  itself is boxed as nothing.  Not possible from these detections.
- **A rhythm offer written where the second engine has that rhythm.**  Of the
  figure and printed-value offers (clean 10, photocopy 13), Audiveris's
  paired bar holds the rebuilt rhythm in one.  It reads the same tuplet bars
  badly; it is no witness for them.
- **"Triplets under the figures seen" offers written.**  8 bars clean, 4
  better and 4 worse; 9 photocopied, 3 and 6.  They stay offers.
- **Marked bars written in**, above: 29 of 29 where made, 2 of 4 elsewhere.
- **Guarding the marked rule again after the second set** (say, a group of
  five must be notes of one value).  It would be the third round of mending
  on the evidence that was meant to judge it, with no pieces left to judge
  the mend.
- **A fuller bar from Copisteria's own second reading** (every note of the
  file's bar and more).  Where Audiveris has every added note: 9 bars clean,
  6 better and 3 worse; 13 photocopied, 9 and 4; repeats 7 of 7.  Where it
  has a note at each added time but not that note: 16 bars, 15 worse.  Not
  clean enough to write, and the doubt on such a bar already carries
  Audiveris's version.
- **The octave sign by which side of the staff it is on** (marimba-02, 124
  notes).  Measured: of 19 octave boxes on that piece 15 are below the staff
  they were read with and 4 above, and the detector's class (`8a` / `8b`) is
  right about as often as a coin.  Not done: on a two-staff part a sign
  between the staves is under one staff and over the other, the rule would
  turn on which staff the reader gave it to, the only evidence is one
  engraved piece (LilyPond prints a bare 8 for both; a publisher prints 8va
  and 8vb), and it would need a guard in `take_second_readings` as
  `timed_apart` is one.  It wants real piano pages with octave signs first.
- **Rebuilding snare-03's twelve bars from the raw boxes.**  The heads, beams
  and barlines are in `dets_*.json`; the reading that orders them into bars
  and voices is not.  That is writing the half of an engine this project
  decided not to write.
- **Scoring kit-02's quarters as eighths, or dropping vibraphone-06, in the
  tool.**  Left as they are so that the tool's figure stays comparable; the
  corrected figure is given above.

### What is left, and what each would need

The anatomy above stands but for kit-05's seven and two notes (clean 1,119
lost, photocopy 1,089):

| what | notes lost, clean / photocopy | what it would take |
|---|---|---|
| the page is not the key (vibraphone-06) and kit-02's shared stems | 230 / 231 | nothing to read: a better engraving of the key, or leaving the piece out |
| a tuplet in the bar | 420 / 419 | 134 / 149 of these are in the marked offers, right when taken on these pieces and a coin on others.  What would make them writable is **the number**: the first engine saying whether the figure is a 3, a 5, a 6 or a 7, which is a change to its classes or a small reader of the figure's crop -- and then a set no rule has seen.  The rest: a head missed (snare-05's other quintuplet bars hold nine heads of ten), a value misread (a roll's stroke read as a beam), tuplets the reader invented where the key has none (marimba-02, timpani-03) |
| line or pitch only | 164 / 120 | 124 / 83 are marimba-02's octave sign (above); the rest accidentals and a step, where Audiveris is exact in 22 of 55 bars and 20 of 47 and nothing says which |
| bars not in the file | 131 / 131 | 113 are snare-03: the first engine has to find a one-line staff with no clef it knows.  18 are vibraphone-06 |
| the clef two octaves up (glockenspiel-02) | 116 / 116 | a detector class for a clef with a 15; today it is an `octave-clef` doubt and the notes are an octave out |
| fewer notes read, and others wrong | 94 / 78 | 66 / 41 are vibraphone-06 |
| rhythm only | 85 / 94 | 33 are kit-02's artefact.  The rest are one or two notes a bar; the second reading is exact in 11 and 12 bars and nothing says when |
| notes missing, the rest right | 45 / 50 | a head not seen by the first engine; its second reading has it in 9 and 8 bars of 25 and 26 |
| grace notes | 20 / 16 | |

And outside the count: 276 right notes with the wrong head, because the
first engine has no notehead class and the second finds the note in about
half the cases; 159 rolls with no tremolo mark in any file.

The two new sets say more than the 43 about where the loss is.  Snare parts
are the worst family by far on pieces nobody chose: 857 of 1,756 notes by
Copisteria alone on the second set, two pieces at nothing (g-snare-02,
g-snare-06) and four more below 0.85.  Those were not taken apart today;
they are the next anatomy, and it should be done before another rule.

**What this does and does not say.**  Engraved music, one engraver, simulated
damage; the keys are files people wrote and the pages are LilyPond's.  Both
held-out percussion sets are now spent.  Nothing here has been compared note
for note with a real percussion page: the fleet has no key.

Tests: 18 new in `test_rhythm.py`, 2 in `test_notes.py` (769 in all).  The
harness and the per-bar results were scratch files of the session; the
readings are in `work/percussion-heldout` and `work/percussion-heldout2`
(gitignored), each with its `picked/picked.json`.

### The ninth deploy (2026-11-14)

Image `323b5bcc1f79`, 769 tests in the smoke run, bundle unchanged, health OK:
the marked-tuplet offer, voices by stem, `notes.exact_tuplets`. Percussion
clean re-run on the live tree from cache before it went: 17,200 of 18,319
(2,026 of 2,475 bars).

## Noteheads read off the page (2026-11-14)

The count of notes right has never looked at a notehead: on the 14 unpitched
pieces of the engraved percussion set about 276 notes it counted right had the
wrong head.  Copisteria, which writes the file, has no class for a cross, and
the only crosses in the file were Audiveris's, copied where both engines put a
note at the same time on the same line (`copy_noteheads`).  This section is a
way to count heads, a reader of the head's shape off the page, a rule for
writing what it reads, and what three sets of pieces and the fleet did with
it.  **Every engraved figure is a ceiling: one engraver (LilyPond), simulated
damage.  The fleet section shows how much of it real paper keeps: on real
paper the reader is much worse, and the rule wrote 6 heads on one part.**

How it was measured: the cache harness of the last two days (the live
`read_with_two_engines` over the readings each tool run left), the source
as it stood this morning kept as "before" and the same source with only
`noteheads.py`, `two_engines.py` and `notes.py` changed as "after".  The
harness gave the tools' figures before and after (percussion 17,200 /
17,230, held-out 6,782 / 6,797 and 8,229 / 8,247, generated 4,827 / 4,824,
repeats 2,431 / 2,435) and then the tools themselves were run once on copies
of the caches (below).

### Counting heads

`notes.head_tally(truth, read, comparison=None)`: over the notes `compare`
counts right (time, length, line), each paired with a key's note of the same
time, length and line, a head of the same shape first: (key's shape, file's
shape) -> how many.  `Event` carries `head` ("normal" where no `<notehead>`),
left out of equality, so no figure anywhere changes; it is asked for or not.
`tools/percussion.py` now prints it after its tables and keeps it per piece
(`heads`) in its results.

**The key is not always the page.**  kit-05's 112 "back slashed" heads are
printed by LilyPond as ordinary heads (`musicxml2ly` drops the shape): looked
at, every one is round on the page.  They are kept in the tables as the key
says and counted wrong, as before; with them taken as round the chain's
wrong heads below are 98 / 96 fewer.

The 14 unpitched pieces of the 43, notes right by place, by key shape
(file's head right / key's notes):

| key's head | Copisteria alone | chain before | chain after | Audiveris alone |
|---|---|---|---|---|
| clean: x | 0 / 1,432 | 1,315 / 1,439 | **1,370** / 1,439 | 1,334 / 1,343 |
| ordinary | 6,216 / 6,216 | 6,382 / 6,383 (1 x) | the same | 4,295 / 4,296 |
| diamond | 0 / 30 | 0 / 31 | 0 / 31 | 0 / 31 |
| triangle | 0 / 20 | 0 / 20 (5 x) | the same | 0 / 19 (19 x) |
| "back slashed" (printed round) | 0 / 96 | 0 / 98 | 0 / 98 | 0 / 92 |
| photocopy: x | 0 / 1,432 | 1,312 / 1,439 (6 diamond) | **1,368** / 1,439 | 1,323 / 1,341 |
| ordinary | 6,239 / 6,239 | 6,369 / 6,373 (4 x) | the same | 4,663 / 4,667 |
| diamond | 0 / 31 | 11 / 31 | 11 / 31 | 11 / 31 |
| triangle | 0 / 20 | 0 / 20 (3 x) | the same | 0 / 16 |
| "back slashed" | 0 / 95 | 0 / 96 | 0 / 96 | 0 / 91 |

Wrong heads among notes right, chain: 274 -> 219 clean, 267 -> 211
photocopied.  The x-heads still missing after: snare-06's 49 cross-sticks on
the snare line, bass-drum-01 12 / 14, kit-01 5, bass-drum-02 2, kit-05 1.

### The reader

`noteheads.shape(page, box, value)`.  Copisteria's detector boxes each head
(head-sized: 26 x 24 px at 300 dpi), and its reading pairs boxes with its
file's notes.  The head is cropped from the page the detector saw
(`pageNNN-deskew.png`), rows with ink on both sides of the box taken out as
staff line, and the ink measured in regions of the box: the whole (`fill`),
the middle, above-and-below-the-middle (`notch`), the four corners.  An
ordinary black head is an ellipse tilted up to the right: notch inked, two
corners white.  A cross: four corners inked, notch white.  Rules: cross if
notch < 0.5, centre >= 0.6, every corner >= 0.3 and top right >= 0.45;
ordinary if notch >= 0.6 and fill >= 0.85; otherwise another shape.  Only
black heads (quarter and shorter) are judged.  No model was trained: the
simple features separate the classes with room to spare on engraved pages.

Distributions it was set from (43 pieces, clean; photocopy within 0.05):
notch, 1st-99th percentile, crosses 0.00-0.38, ordinary heads 0.70-1.00;
fill, ordinary 0.90-0.96 at the 5th-99th, diamonds 0.73-0.78, triangles
0.73-0.81; triangle top-right corner 0.01-0.43 against crosses' 0.52-0.90.

Accuracy against the key, every head paired with a key's note:

| key's head | tuning clean | tuning photocopy | held-out 1 clean / photocopy | held-out 2 clean / photocopy |
|---|---|---|---|---|
| x, read as cross | 1,419 of 1,430 (8 hollow, not judged; 3 other) | 1,419 of 1,430 | 1,061 of 1,063 / 1,069 of 1,070 | 2,649 of 2,660 / 2,664 of 2,675 (11 not judged) |
| ordinary, read as cross | **0** of 15,138 (532 hollow not judged, 5 other) | **0** of 15,178 (8 other) | 0 of 5,432 / 0 of 5,429 (1 / 7 other) | 0 of 5,371 / 0 of 5,394 (3 / 3 other) |
| diamond, read as another shape | 30 of 30 | 31 of 31 | 43 of 44 / 44 of 45 | 94 of 94 / 94 of 94 |
| triangle, read as another shape | 20 of 20 | 20 of 20 | | |
| circle-x | | | read as a cross 34 of 38 / 38 of 38 | |
| inverted triangle | | | **read as ordinary 83 of 83 / 82 of 82** | |

Hollow heads are not judged because a half or whole note on a line has the
line through its hole: four whole notes of the marimba pieces read as crosses
before values were limited.  The held-out inverted triangles are a miss the
tuning set could not show (it has none); the reader has no class for a
circle-x either and calls it a cross.

### The rule

`noteheads.as_printed`, run in `two_engines` right after `copy_noteheads`
(both when Audiveris read the piece and when it did not), as
`heads_as_printed`.  A head pairs with a note only where the bar's heads
stand on exactly the lines of its notes, as many on each (from the lowest of
each side), and then in order on each line.  A cross the reader sees, on a
note the file does not have as a cross, is **written** where a second witness
says that line takes crosses:

- Audiveris read a cross on that line of that staff somewhere in the piece, or
- the staff is under a percussion clef and another note on that line already
  has a cross in the file (as it stood before this step).

One resolved `noteheads-as-printed` doubt per bar, holding what the file had.
What fails the guard is an open `notehead-differs` doubt with the cross as its
suggestion; so is an ordinary head the page shows where the file has a cross
(not undone: the second engine is a witness too), and, on a percussion staff
only, a black head of another shape where the file has an ordinary head or a
cross.  Nothing but `<notehead>` is ever touched.

The guard, measured on the 43 finished files (heads the reader calls a cross
on notes the file has otherwise; key where it has the note):

| witness | clean | photocopy |
|---|---|---|
| Audiveris's crosses on the line | 18 (all x) | 16 (all x) |
| both | 37 x, 3 not in the key | 32 x + 6 x over Audiveris's diamond, 4 not in the key |
| the file's own crosses on the line only | 0 | 0 |
| none: listed | 62 (all x) | 64 (all x) |

Every cross the reader saw on these pieces was a cross, guarded or not; the
guard costs 62 / 64 right heads on two pieces (snare-06's cross-sticks share
the snare line with round heads; bass-drum-01's lines A4 and F4).  Kept
anyway: these are engraved pages, and the reader alone is one witness.
Writing on a percussion clef alone would have written all of them here; it
is not shipped (below).

Other things the reader shows, 43 pieces clean / photocopy: ordinary head
where the file has Audiveris's cross 1 / 4 (all ordinary in the key);
another shape over an ordinary head 50 / 50 (38 / 37 a diamond or triangle in
the key, 5 / 7 ordinary, the rest not in the key); another shape over a cross
7 / 5 (5 / 3 triangles Audiveris called crosses).

### What it did, tuning set (from cache)

| set | notes right before / after | heads changed | written in bars | open head doubts |
|---|---|---|---|---|
| percussion clean | 17,200 / 17,200 | 58 ordinary -> x (55 right by the key, 3 notes the key lacks) | 20 | 41 |
| percussion photocopy | 17,230 / 17,230 | 60 (56 right incl. 6 diamond -> x) | 24 | 43 |
| repeats clean / photocopy | 2,431 / 2,435, the same | 4 / 4, every one right (x heads 658 -> 662 of 662, 651 -> 655 of 655) | 4 / 4 | 10 / 9 |
| generated clean / photocopy | 4,827 / 4,824, the same | **0** | 0 | 0 |
| piano, first hundred / fresh hundred | 5,107 / 5,137, the same | **0**, all 200 files byte-identical, no doubt added | 0 | 0 |

The repeats' open doubts are all beat-repeat slashes Copisteria read as
quarter notes: the page prints a slash, the key writes the notes out.  No
head was made worse on any set.

### Held out, once, after the code was frozen

`work/percussion-heldout` and `work/percussion-heldout2`.  Their rhythm
results were looked at yesterday; their noteheads never were, and no head
figure on them was opened before the code above was frozen, so for this rule
they are unseen.  Nothing was changed afterwards.

| | chain before | chain after |
|---|---|---|
| held-out 1 clean: x right | 973 / 1,082 | **1,079** / 1,082 |
| photocopy | 827 / 1,088 | **1,085** / 1,088 |
| held-out 2 clean | 2,396 / 2,687 | **2,623** / 2,687 |
| photocopy | 2,238 / 2,695 (9 as diamond) | **2,647** / 2,695 |
| ordinary heads made crosses | | **0** on all four |
| notes right | 6,782 / 6,797; 8,229 / 8,247 | the same |

+106, +258, +227 and +409 crosses.  The 38 circle-x of h-kit-03 are written
x where before 34 / 18 were (copied) and the rest round: wrong either way.
Its 83 inverted triangles stay round (the reader calls them ordinary).
Open doubts that a cross is unconfirmed: held-out 1, 0 / 1 (an x); held-out
2, 80 / 66, every one whose note the key has an x (55 / 41; g-kit-03's 24 are
notes the key does not have, g-snare-05's 40 cross-sticks the bulk).  Not
flagged and wrong: 9 / 4 ordinary heads Audiveris wrote as diamonds (the rule
flags only an ordinary head under a cross).

### The tools, on copies of the caches

(`work/*-heads`, deleted afterwards.)  roundtrip --two 4,827 / 4,824;
repeats 2,431 / 2,435; percussion --two 17,200 / 17,230 (2,026 / 2,023 bars),
all as before.  The percussion tool's new line: "noteheads of the notes
counted right: 16,981 as in the key, 219 not" clean and 17,019 / 211
photocopied, the harness's figures to the note.

A trap worth writing down: `tools/roundtrip.py` and `tools/repeats.py` put
the checkout's `src` first on `sys.path` themselves, so `PYTHONPATH` does
not pin the source a tool runs.  The first percussion run here picked up
another session's unfinished `rhythm.py` (tremolo marks) and gave 17,208 /
17,392; it was run again from a copy of `tools/` beside a copy of the frozen
source.  The roundtrip and repeats figures above came from the live tree
and match the pinned harness exactly.

### The fleet, looked at

Eight cases, `--reuse`, into `fleet/out/transcribe/two-heads`, against
`two-perc`: seven MusicXML files byte-identical; the drum-kit part (war)
gains 6 crosses in 5 bars (5 resolved doubts).  Put beside the scan,
all six are thin crosses on the G5 line where the page prints crosses: right.
But the doubts are the finding: **70 open `notehead-differs` doubts, 62 on
the drum-kit part and 8 on the crooked scan (prismatic), almost all wrong
in kind.**  The reader was set on LilyPond's thick crosses; a publisher's
crosses are thin strokes, and their corners measure 0.33-0.36, under the
0.45 the triangle guard wants, so they come out "another shape".  Of the
drum-kit part's 1,561 heads, 993 are "another shape": its thin crosses (131
of them already crosses in the file, 9 read as crosses) and a filled
triangular head on the snare line that the page does print (those doubts are
right).  On the photographed part (essence) 584 ordinary heads are "another
shape" -- grey, soft heads that never reach 0.85 filled -- and only the
absence of a percussion clef at those bars keeps them off the list.  No
ordinary head on any fleet page was read as a cross.  So on real paper the
reader is safe in one direction and noisy in the other, and the "another
shape" doubt is not fit for real paper as it stands.

### Rejected, or measured and not done

- **A trained classifier.**  Not needed on engraved pages (above); the fleet
  says what it would need is real heads, which have no key.
- **Writing on a percussion clef alone** (no second witness).  +62 / +64 on
  the 43, all right, and on held-out 2 +55 / +41; not done: on real paper
  the reader's cross is not yet a witness on its own.
- **Audiveris's crosses anywhere on the staff as the witness.**  Would have
  written snare-06's cross-sticks; not a witness for a line that holds both
  shapes, which is exactly snare-06's line.
- **Undoing a copied cross the page shows round** (1 / 4, all right to undo):
  listed instead; too few to set a rule on.
- **Classes for diamond and triangle.**  30 and 20 heads, one piece each, one
  engraver: the held-out inverted triangles show what that would have been.

### What is left

- Thin crosses (publisher's, scanned): the corner thresholds come from thick
  engraved strokes.  Needs real pages with crosses and a key -- the fleet's
  drum-kit part, transcribed by hand, would do.
- "Another shape" on real paper: restrict the doubt to heads also unlike the
  staff's other heads, or drop it, once a real key can say which.
- Inverted triangles and circle-x have no class.
- Ordinary heads Audiveris wrote as diamonds (held-out 9 / 4) are not flagged.

Tests: 12 in `test_noteheads.py`, 3 in `test_notes.py`, 2 in
`test_two_engines.py`.  Scratch: the harness and per-head tables were
session files.

## Snare parts, tuplet numbers and rolls (2026-11-14)

The evening's work, in the order the morning's section left it: why snare
parts are the worst family, a reader for the number printed on a tuplet
figure, and a reader for a roll's stroke.  **The short of it: half of all
snare loss is the one-line staff, which neither engine reads at all, and four
lines drawn round it on the page bring back about nine notes in ten -- that
is measured, not built; in a third held-out set drawn at random, five of its
ten snare pieces were one-line.  The tuplet number is read right in 267 of
270 figures clean (none wrong) and 256 of 271 photocopied (2 wrong), but
writing the marked rebuild where the number counts the group did not hold
out (14 bars better and 1 worse on the 45; 0 better and 1 worse held out;
worse on the one real bar), so it marks the offer and writes nothing.  Rolls
are told from beams on the picture with no false roll in 7,773 engraved
heads; their value is written in (held out: 14 bars better, none worse) and
each gets a tremolo -- and on real paper one in five of those was a false
stroke.**  Every engraved figure is a ceiling: one engraver,
simulated damage.

**How it was measured.**  As in the morning's section: the live
`read_with_two_engines` over cached readings, `transcribe` replaced by a
loader, on read-only sets; "before" is the source as it stood at 17:17,
frozen as a copy and imported first; "after" the same copy with today's four
files (`rhythm.py`, `strokes.py`, `tupletnum.py`, `notes.py`) laid over it,
so that the other agent's notehead work in progress was in neither.

### Snare parts: where the notes go

Eighteen snare pieces over the three spent sets (the 45's six, five of the
first held-out set -- h-snare-01 cannot be engraved -- and seven of the
second): 5,327 notes.  Copisteria alone 4,004 clean and 4,019 photocopied,
the chain 4,073 and 4,077 (0.765); lost 1,254 and 1,250.

Per piece, clean (photocopy within a few notes of it, but snare-01's
Audiveris at 157):

| piece | notes | Copisteria | its second reading | Audiveris | chain |
|---|---|---|---|---|---|
| snare-01 | 445 | 445 | 445 | 409 | 445 |
| snare-02 | 226 | 226 | 210 | 226 | 226 |
| **snare-03** | 113 | 0 | 0 | nothing | 0 |
| snare-04 | 465 | 458 | 461 | 465 | 465 |
| snare-05 | 534 | 387 | 413 | 409 | 416 |
| snare-06 | 426 | 397 | 408 | 315 | 401 |
| h-snare-02 | 158 | 142 | 143 | 158 | 145 |
| h-snare-03 | 114 | 85 | 85 | 93 | 92 |
| h-snare-04 | 487 | 416 | 420 | 436 | 428 |
| h-snare-05 | 270 | 269 | 270 | 224 | 269 |
| h-snare-06 | 333 | 322 | 324 | 333 | 324 |
| g-snare-01 | 261 | 194 | 183 | 209 | 198 |
| **g-snare-02** | 315 | 0 | 0 | nothing | 0 |
| g-snare-03 | 325 | 181 | 213 | 238 | 181 |
| g-snare-04 | 201 | 130 | 112 | 114 | 130 |
| g-snare-05 | 356 | 295 | 294 | 24 | 295 |
| **g-snare-06** | 236 | 1 | 1 | nothing | 1 |
| g-snare-07 | 62 | 56 | 58 | 57 | 57 |

Every wrong bar of them, put to the first cause it fits (the anatomy script
of the morning, `anat.py`, on all three sets; "another reading exact" is
the notes lost in bars where Audiveris or Copisteria's second reading holds
the key's bar note for note):

| cause | bars clean | notes lost clean | another reading exact | notes lost photocopy |
|---|---|---|---|---|
| **a one-line staff** (snare-03, g-snare-02, g-snare-06) | 111 | 663 | 0 | 664 |
| a tuplet in the bar (the key's or the file's) | 60 | 339 | 80 | 362 |
| a roll in the bar, the rhythm wrong | 52 | 162 | 99 | 179 |
| a roll in the bar, other | 10 | 32 | 24 | 29 |
| bar not in the file | 3 | 36 | 12 | 0 |
| time signature differs | 4 | 10 | 10 | 2 |
| missing notes, rhythm only, other | 10 | 12 | 6 | 14 |
| **all** | 250 | 1,254 | 231 | 1,250 |

What it is *not*: grace notes (flams) are read -- in 37 snare bars with grace
notes the file's count of them differs from the key's in one; accents are not
read as notes and the sticking under the staff (R and L, written as lyrics in
14 of the 18 keys) is not read as anything -- outside the one-line pieces the
notes extra to the key (511 clean) are as many as the notes lost, which is
rhythm displaced, not ink invented.

**The one-line staff is half the snare loss and no reading has it.**  The
three pieces print the snare on a single line (the keys say
`<staff-lines>1</staff-lines>` and put every note on E4, the line's place in
MusicXML, where lines count up from the bottom of a five-line staff).
Copisteria's detector sees the heads, beams and barlines, its reader cannot
order them into bars on a staff it does not know: snare-03 comes back as two
bars of 32, g-snare-02 as 20 of 38 with a guessed 4/4, g-snare-06 as 42 of 59
in 4/4 for 6/8, every note on B4.  Audiveris returns nothing for all three.
Even moved to the one line, the readings as they are give 5, 97 and 85 notes
of 113, 315 and 236.

*Measured, not built:* four lines drawn on the page round each single line,
a head's height apart (the line found as a row more than 45 % dark and no
more than four pixels thick; the spacing the median height of the detector's
noteheads), and the page given to Copisteria once more:

| piece | notes | before | page with four lines drawn, notes on the middle line moved to the one line |
|---|---|---|---|
| snare-03 | 113 | 0 | 112 |
| g-snare-02 | 315 | 0 | 279 |
| g-snare-06 | 236 | 1 | 227 (59 of 59 bars, 6/8 read) |

618 of 664 notes, from a preparation of the page and a mapping of one line
-- the largest single thing found for percussion today.  It is not in the
code: it needs a page preparation that finds one-line staves and draws the
lines (`render.py`'s registry is where it would go), the file written with
`<staff-lines>1</staff-lines>` and its notes moved by the clef Copisteria
read (it called g-snare-06's clef a bass clef, D3 on the middle line), a
resolved doubt saying so, and pieces it has not seen.  The third held-out
set below turned out to hold five such pieces; the preparation was not run
on them, so they are still unspent for it.

The tuplets are the rest of the snare story (339 notes, and 80 of them in
bars another reading has right) and rolls (194, 123 of them so); both are
below.

### The number on a tuplet figure (`tupletnum.py`)

Ground truth: every figure token Copisteria's first reading kept
(`tupletNum` at real >= 0.5, or a `tuplet_N` bracket seen at >= 0.5) in a bar
that lines up with the key, labelled with the key's number where it can be
told -- every printed tuplet of the bar one number, or as many figures as
tuplets, paired left to right.  On the 45: 270 `tupletNum` boxes labelled
clean (3: 195, 5: 24, 6: 35, 7: 16) and 271 photocopied.  The `tuplet_N`
boxes are a group's notes and bracket, not a number, and are not read.

| how it was asked | clean right / wrong / none of 270 |
|---|---|
| psm 10, whitelist 3567, enlarged to 80 px | 262 / 1 / 7 |
| psm 8 or 13, 3567, the box's own size (27 px) | 263 / 5 / 2; 262 / 6 / 2 |
| psm 8 or 13, 3567, 150 px | 260 / 10 / 0 |
| psm 8 or 13, all ten digits, 27 px | 138 / 131 / 1 |
| psm 10 at 80 px agreeing with psm 8 (photocopy) | 241 / 2 / 28 of 271 |
| **as shipped: edge ink and staff lines out, black and white, psm 10, 3567, 80 px, one character** | **267 / 0 / 3**; photocopied **256 / 2 / 13** of 271 |

The two misreadings left are a 3 read as 5 under the photocopy's grain
(xylophone-03, bar 8) and a 6 read as 5 (timpani-06, bar 75).  What made the
difference: the staff line through a 3 printed on the top line (xylophone-03,
read 5 until the line was taken out of the crop), black and white at 160
(photocopied wrong answers 6 to 2), and refusing a box taller than 1.4 heads
(timpani-06: a `tupletNum` box twice a figure's height on a roll's strokes and
an arpeggio, read 5).  Despeckling before reading changed nothing.

**The number as the second witness** (`rhythm._counted`, `Rebuilt.counted`):
as built and frozen, a `MARKED` or `FIGURES` bar was written in -- a resolved
`written-as-printed` doubt holding what the file had -- where every tuplet group of the rebuilt bar
has exactly one number read over it, that number is the count of the group's
notes and rests in its shortest value (six sixteenths' worth under a 6), the
ratio the rebuild gave it divides it (a 6 is two threes), and every number
read in the bar stands over a group.  g-snare-04's sextuplet with an eighth
read as a sixteenth (an eighth and three sixteenths, five sixteenths under one
beam and one figure) is refused by its 6.  Anything else stayed the offer it
was.  **After the held-out set and the fleet (below) it writes nothing**: a
counted bar stays a `rhythm-as-printed` offer, whose detail now adds that the
number printed on each figure counts the notes under it.  The page is read in `rhythm.load`, which now opens the picture the
detections were made on (`pageNNN-deskew.png` beside `pageNNN-deskew.dets_*`)
and gives each figure token its `number`.

### Rolls (`strokes.py`)

The detector boxes a beamed group as one `beam` however many beams it has,
and the stroke as nothing (the morning's section).  On the picture, row by
row along the stem from the head, how far the ink runs out on each side says
what crosses it: a line or a beam passing through runs out far on both
sides; a beam ending at the stem, a broken beam, a flag or a second's head on
one side; a stroke a little on both, with bare stem above and below.  Its ink,
stem and staff lines taken away, must be no wider than 1.7 heads and no
taller than a space.  The beams are the stroke-free blocks at least 0.3 of a
space thick stacked at the stem's far end.

Ground truth: heads paired one for one with the key's notes, in bars that line
up, one voice, no chords (7,977 heads clean, 7,855 photocopied on the 45).
Of 92 key rolls, Copisteria's value was one step short in 55 (an eighth read
as a sixteenth, a sixteenth as a thirty-second) and right in 37; 14 non-rolled
heads had wrong values.

| version | rolls found clean / photocopy (of 91 / 92) | non-rolls called rolls (of 7,773 / 7,651) |
|---|---|---|
| first, stem width measured at 60 % of its length | 14 / -- | 0 |
| stem width the narrowest of six places | 52 / -- | 0 |
| a stroke's slanted ends allowed one-sided | 88 / 59 | 18 (marimba-02's steep cross-staff beams) |
| its ink no wider than 1.7 heads, no taller than a space | 88 / 59 | 0 |
| **staff lines taken out of that ink, broken or not** (shipped) | **86 / 86** | **0** |

(1.25 heads gave the same; 1.1 lost 8 and 12.)  Where a roll was found on a
beamed note, the beams counted gave the key's value in 73 of 73 clean and 69
of 70 photocopied; on unbeamed notes the detector's value was kept, right in
12 of 13 and 13 of 16.

What is done with it:

- **The value** (`rhythm.printed_value`): a head with a stroke whose value
  read is exactly one step shorter than its beams give is laid out at the
  beams' value -- only that confusion was ever measured.  A bar holding such a
  head that then fills in one way as plain notes or triplets is written in
  even where the file's bar adds up (Copisteria pads it with a rest), and the
  notes take the printed type.
- **The tremolo** (`rhythm.mark_rolls`): each note whose head has a stroke gets
  `<tremolo type="single">` with the strokes seen, where the bar's heads and
  notes pair off in order, chord for chord, at the same places; one resolved
  `written-as-printed` doubt a bar (`rhythm.ROLLS`).  `notes.roll_tally`
  (opt-in, as `head_tally` is; no figure changes) counts (key's strokes,
  file's) over the notes right.

### The 45: what each did

From cache, before (17:17 source) against after; bars of the key whose count
of right notes changed, by the doubt the file carries at the bar:

| | clean | photocopy |
|---|---|---|
| notes right, before | 17,200 | 17,230 |
| rolls only (value and tremolo) | 17,208 | 17,244 |
| both (the number rule writing, as frozen) | 17,318 | 17,336 |
| **as shipped (the number rule an offer)** | **17,208** | **17,244** |
| roll value: bars better / worse (notes) | 13 / 0 (+16) | 16 / 0 (+21) |
| tuplet number: bars better / worse (notes) | 8 / 0 (+103) | 6 / 1 (+82) |
| moved by the chain after: better / worse | 1 / 1 | 1 / 0 |
| rolls in the key on notes right: written as rolls (count right) | 60 of 74 (56) | 62 of 79 (51) |
| notes without a roll given one | 0 | 0 |

The one bar worse by a rule is marimba-02 bar 86, photocopied: a triplet's
head not read, the rebuild put the triplet on the last note under one beam
and the two under the next, and the 3 printed over the second counts three --
7 notes right to 1.  A guard (a number counts only a group under one beam)
was drafted and not kept: it would have been made on the bar it mends.  The
kit-05 bar worse "by the chain" is bar 44: a roll read right on the page, and
the bar no longer written by the printed-values rule because the roll's value
no longer fits it; the key writes that bar's roll as two notes.

### The third held-out set, once

Picked before rule 2 or 3 was designed (`pick_heldout3.py`, seed
20261116, written first): one-part PDMX percussion of 16-120 bars, licence
clear, none of the 45 or either earlier held-out set; snare 10, kit 6,
marimba 4 (all that was left were about 25, 54 and 15).  Engraved, read by
both engines clean and photocopied, and the frozen source run once on it.
Nothing was tuned after.

| | clean | photocopy |
|---|---|---|
| notes in the keys | 8,538 | 8,538 |
| Copisteria alone | 6,260 | 6,251 |
| Audiveris alone (5 pieces nothing) | 6,006 | 5,799 |
| chain, before | 6,315 | 6,349 |
| chain, frozen (both rules writing) | 6,343 | 6,376 |
| **chain, as shipped** | **6,350** | **6,376** |
| roll value: bars better / worse (notes) | 8 / 0 (+35) | 6 / 0 (+27) |
| tuplet number: bars better / worse (notes) | 0 / 1 (-7) | did not fire |
| rolls in the key on notes right: written as rolls (count right) | 69 of 72 (67) | 65 of 71 (49) |
| notes without a roll given one | 0 | 0 |

The number's one bar is t-kit-06 bar 8: its first figure printed faint, the
detector's `tupletNum` at 0.22, under the 0.5 a figure needs; the number read
over the second group was the count, and the bar was written with the first
group plain -- 14 notes right to 7.  That is the failure the 45 could not
show: the rule asked every *group* for a number, but a figure the detector
dropped leaves a group the rebuild never made.  **So the rule is an offer.**

Family by family, before: kit 3,163 of 3,520 (0.901), marimba 2,117 of
2,484, snare 1,069 of 2,534 (0.49).  **Five of the ten snare pieces print a
one-line staff** (t-snare-02, 03, 05, 06, 09; 1,333 notes, of which the
chain has about 120), which is 88 % of the snare notes lost here -- the
measurement above, on a set nobody chose.  (t-snare-06 is 113 notes read as
7, as snare-03 is; it may be the same piece under another PDMX id.)

### The other sets, on copies of the caches

With the frozen source (the number rule writing), on copies of the caches
(`work/*-snare`, deleted afterwards):

| set | before | frozen | note |
|---|---|---|---|
| generated, roundtrip `--two`, clean / photocopy | 4,827 / 4,824 of 4,831 | 4,827 / 4,824 | nothing fired |
| repeats, clean / photocopy | 2,431 / 2,435 of 2,713 | 2,431 / 2,435 | nothing fired |
| percussion `--two` (the 45), clean / photocopy | 17,200 / 17,230 of 18,319 | 17,374 / 17,392 | see below |
| real piano, first hundred | 5,107 | 5,107 | nothing fired |
| real piano, the "fresh" hundred (spent) | 5,137 | 5,145 frozen; 5,137 as shipped | the number rule, one system (5653497_p2-s2), 1 bar better |

The percussion tool counts 56 notes more than the lab on the 45: all of
them vibraphone-04, bars 82-94, seven bars the number rule wrote as
septuplets.  Its key prints those bars with notes 137/240 of a beat long --
the PDMX source's own irregular tuplet -- which the tool's scorer counts
right and the lab's exact comparison does not.  With the number rule an
offer they are as before.  `kit-04` fails in both, as in every run since
2026-11-12 (`engrave: TypeError`), and `triangle-01` is not read.  The
tool was not run again with the shipped source; the lab's 17,208 / 17,244
is the shipped figure.

### The fleet

Eight cases, `--reuse`, before and frozen, into
`fleet/out/transcribe/two-snare-*`.  timpani, war, fourminute and ruslan:
identical files.  Every changed bar looked at beside the scan:

| case | bar | rule | on the scan |
|---|---|---|---|
| prismatic | 96 | tremolo | a roll, right; a neighbouring roll in the same line not found |
| castell | 2, 22 | tremolo | rolls, right; printed with 2 strokes, written with 1 |
| festival | 52 | tremolo | a roll, right; printed 3 strokes, written 1; a neighbouring roll missed |
| essence | 65 | tremolo | **false**: a plain sixteenth in a group of four whose two beams the copy has fused into one block; one "stroke", no beam |
| essence | 159 | tuplet number | **worse**: the page prints a quarter rest and three triplets, the bracketed first with a rest in it and only the other two figures read; the file had the first triplet right and the other two each a head short; written, the first and third came out as eighths and only the middle triplet right |

So on real paper the tremolo is right on 4 notes of 5 and its stroke count
on 1 of 4, and the number rule's one bar is worse.  Nothing of the roll
*value* rule fired on the fleet.  With the number rule an offer, essence bar
159 is as before; the false tremolo on bar 65 stays and is listed as a
resolved doubt.

### Rejected, or measured and not done

- **Building the one-line staff** -- measured above (618 of 664), not built:
  it is a new page preparation, a mapping of the file and a new doubt, and
  wants pieces nobody chose.
- **Asking tesseract for all ten digits**, or at the box's own size: 131 of
  270 wrong.  **Psm 8 or 13**: more wrong answers than psm 10.  **Two modes
  agreeing**: fewer answers, the same wrong ones.  **Despeckling** the
  photocopy: no change.
- **Reading `tuplet_N` boxes**: they hold the notes and bracket, not the
  number.
- **A guard against a number counting a group across two beams** (marimba-02,
  bar 86): one bar, the one it was drawn from.
- **Writing the counted marked rebuild** (the task as set): 14 better, 1
  worse on the 45; 0 better, 1 worse held out; 1 better on real piano; worse
  on the one fleet bar.  Kept as an offer that says the number agrees.  What
  it would need: a check that every group the *page* prints has a figure the
  detector kept, not only every group the rebuild made (t-kit-06's faint
  figure, essence's bracketed 3).
- **Taking the second reading or Audiveris for roll bars** (99 of the 162
  notes lost in rhythm-wrong roll bars are in bars one of them has right):
  nothing says when, as the morning found for the second reading generally.

### What is left, and what each would need

| what | snare notes lost clean (of 1,254) | what it would take |
|---|---|---|
| the one-line staff | 663 | the preparation above, built and held out |
| tuplets | 339 (the numbers write nothing) | heads missed and values misread inside tuplets that no number can mend; the count works only where the heads are all there |
| rolls | 194 less what the values took | unbeamed rolls whose value the detector misread (3 of 16 photocopied), bars that do not rebuild, and on real paper the stroke count (1 of 4) and fused beams read as a stroke |

Tests: `test_strokes.py` (9), `test_tupletnum.py` (7, five need tesseract),
12 in `test_rhythm.py` (one of them pins that a counted bar is only offered),
2 in `test_notes.py`.  Scratch: the anatomy, pairing
and evaluation scripts and the one-line experiment were session scratch files;
the third set's readings are in `work/percussion-heldout3` (gitignored) with
`picked/picked.json`.

## Thin crosses and triangles (2026-11-14)

The fleet's born-digital drum-kit part (war), looked at beside its scan
after the section above, prints two head shapes the reader got wrong in
kind: thin crosses on the G5 line (301 written round, 128 crosses copied
from Audiveris) and filled triangles, point down, on the B4 line (the
tambourine; 557 written round).  The reader called both "another shape":
the crosses because thin strokes give corners of 0.29-0.55 and a top right
under the 0.45 the guard against sideways triangles wants; the triangles
because nothing named them.  This section is what was done about each, and
it changes nothing on any engraved set.  **The real-paper figures are one
part, labelled by eye, not against a key.**

How it was measured: the harness of the section above (the live chain over
the cached readings), the source as it stood (`src-base`: the morning's
frozen source with the caller's `as_printed` change that says "another
shape" only over a round head) against the same with only `noteheads.py`
changed.  Features were added in a scratch reader and tried on every keyed
black head of the 43 tuning pieces (17,419 clean, 17,440 photocopied) and
on every head of three fleet parts paired with a note (war 1,561,
prismatic 324, essence 1,035).

**Labels on war, by eye.**  No key: I looked at crops and labelled by line
-- 40 of the G5 heads written round (39 thin crosses, 1 hollow square), 40
of the B4 heads (all triangles; two boxes take in a neighbouring head too),
48 of the rest (46 round F4/C5/E4 heads, 2 crosses on the A5 ledger line).
The tables below take G5 and A5 as crosses, B4 as triangles and the other
lines as round; every head where the reader and that labelling disagree
was looked at and is named.

### Alternative A, rejected: write a cross where the reader says "another shape" and the witness holds

On the finished tuning files (proto tables of the section above): heads the
reader calls another shape, the file not a cross, with Audiveris's crosses
on the line or the file's own on a percussion staff: 15 clean, every one a
**triangle** in the key; 18 photocopied, 17 triangles and 1 cross.  So the
witness says "this line takes crosses", not "this head is one" -- it would
have written 15 / 17 crosses over triangles.  Not done.

### Thin crosses: a second way to be a cross

Distributions (tuning clean; photocopy within 0.02), against war:

| | thick (engraved) cross | war thin cross | ordinary | sideways triangle | war triangle |
|---|---|---|---|---|---|
| fill | 0.50-0.71 | 0.34-0.55 | 0.90+ (1st pct) | 0.73-0.82 | 0.46-0.72 |
| notch (above/below middle) | 0.00-0.40 | 0.00-0.04 | 0.79+ | 0.39-0.61 | 0.40-0.52 |
| corners, min | 0.27+ | 0.25-0.47 | -- | tr 0.00-0.39 | bl 0.00-0.29 |
| top band - bottom band | small | 0.00-0.04 | small | bottom fuller | top fuller by 0.3-0.6 |

Rule added to `shape` after the first cross rule: notch < 0.3, centre >=
0.5, every corner >= 0.2 and >= half the fullest corner, and top and bottom
bands within 0.2 of each other.  The corner ratio is the stroke-normalised
measure: thin strokes reach all four corners about evenly, a triangle or an
ellipse leaves one or two white.  A fill limit (< 0.5) was tried first and
dropped: it lost the ledger-line crosses on A5 (fill 0.51-0.55).

| | before | after |
|---|---|---|
| tuning clean: x read as x | 1,419 / 1,422 | 1,419 / 1,422 |
| tuning photocopy: x read as x | 1,419 / 1,422 | 1,420 / 1,422 |
| tuning: ordinary / diamond / triangle read as x | 0 / 0 / 0 | 0 / 0 / 0 |
| war: crosses (G5, A5 and one on C6) read as x | 9 / 443 | **434** / 443 (+1 on C6) |
| war: the 9 left | | hollow squares on G5: another shape, rightly |
| war: triangles or round heads read as x | 0 | 0 (a version without the top/bottom test made 2 triangles crosses) |
| prismatic: F5 crosses read as x | 7 / 15 | 14 / 15 |
| essence (photographed): heads read as x | 0 | 0 |

### Triangles pointing down: a class

`TRIANGLE = "inverted triangle"` (MusicXML: "the inverted triangle shape
has the tip of the triangle pointing down"; war's is a right triangle,
flat top and upright right side, and that is the nearest value).  Read
where neither cross nor round: top band >= 0.6 inked, bottom <= 0.4 and
0.3 under the top, and both top corners >= 0.45.  The corner test came in
after the first version read 2 of essence's grey ordinary heads as
triangles (a tilted ellipse leaves its top left white); it cost 15 of war's
triangles (553 -> 538).  No class for a triangle pointing up: no page here
prints one, and the tuning set's 20 "triangle" heads point sideways
(LilyPond's glyph, apex left), so it could not be checked.

| | triangle read |
|---|---|
| war B4: 561 heads | **538**; 19 another shape (boxes over a triangle and its neighbour, triangles crossed by a stem), 4 round (3 printed round, 1 a box over two heads) |
| war: other heads | 0 |
| tuning clean / photocopy: 30,000-odd ordinary heads and crosses, 50 / 51 diamonds and sideways triangles | 0 |
| essence | 0 |

**The held-out "inverted triangles" are printed round.**  Looked at after
freezing (16 of held-out 1's 83 crops): every one an ordinary head.
`musicxml2ly` maps `inverted triangle` to nothing (`musicxml.py`:
`'inverted triangle': None,  # TODO`), as it does "back slashed".  So the
section above's "inverted triangle read as ordinary 83 of 83 / 82 of 82" is
the reader being right and the key not being the page; no engraved set has
a printed triangle point down.  And Audiveris writes `inverted triangle`
where nothing like one is printed: 79 and 459 times in the held-out caches'
second readings, against 0 printed.  `copy_noteheads` copies those already;
nothing here does.

### The rule for triangles

As for crosses: a triangle the reader sees is written where the second
engine read `inverted triangle` on that line of that staff, or the staff is
a percussion staff and another note on that line already has one.
Otherwise, on a percussion staff, a `notehead-differs` doubt that now says
"the page prints a triangle notehead, point down, that nothing else here
confirms at B4@0, ..." and offers `inverted triangle at ...`.  On a pitched
staff nothing is said, as for "another shape".  The written doubt keeps its
wording for crosses alone; it names triangles where it writes them.

### What it did

| set | notes right | files changed | doubts changed |
|---|---|---|---|
| tuning (43) clean / photocopy | 17,200 / 17,230, the same | **0** of 43 / 43 | 0 |
| repeats clean / photocopy | 2,431 / 2,435 | 0 | 0 |
| generated clean / photocopy | 4,827 / 4,824 | 0 | 0 |
| held-out 1 clean / photocopy | 6,782 / 6,797 | 0 | 0 |
| held-out 2 clean / photocopy | 8,229 / 8,247 | 0 | 0 |
| piano, first hundred / fresh hundred | 5,107 / 5,137 | **0** of 200 | 1 added (below) |

The held-out sets' notehead results were looked at once before, by the
section above, for crosses; for thin crosses and triangles this is a
second look, after freezing.  The reader on held-out heads: one cross more
read as a cross (held-out 1 clean, 1,061 -> 1,062 of 1,063), nothing else
changed.

The piano doubt: system 5987937_p1-s2 of the fresh hundred, a double sharp
beside a chord that Copisteria read as an eighth note and paired with an F4.
Its box is all thin cross by these measures; the rule listed it ("a cross
notehead that nothing else here confirms"), wrote nothing.  The note it
stands for is Copisteria's mistake, so the doubt is not useless, but its
wording is wrong.

**The fleet, `--reuse`, into `fleet/out/transcribe/two-heads3`,** against
the same three run from `src-base`:

| part | heads by line before | after | doubts before | after |
|---|---|---|---|---|
| war | G5 301 round / 128 x; A5 2 / 12; C6 1 round; B4 561 round | G5 **9** round / **420** x; A5 0 / 14; C6 1 x; B4 561 round | 62 notehead-differs (862 heads "neither ordinary nor a cross"), 5 written | 62 notehead-differs (**538 triangles named and offered**, 29 heads another shape), **55** written |
| prismatic | F5 16 x, 1 diamond | the same, byte for byte | 0 | 0 |
| essence | all round | the same | 0 | 0 |

295 heads made crosses on war, on lines where Audiveris read crosses or
the file already had them (the C6 one by Audiveris alone).  Looked at beside the output: a sample of 64 of them (all 3 off G5
and 61 of the 292 on it), every one a thin cross on the page.  The 9 round
heads left on G5 are hollow squares (an open hi-hat sign?) -- another shape,
listed, rightly.  The 29 heads still "another shape": those 9, 19 boxes on B4
over a triangle and its neighbour or with a stem through it, and 1 cut-off
cross on B5.  The triangles stay round in the file: Audiveris read none on
B4, so nothing confirms them; the doubt now says what they are.

### The tools, on copies of the caches

Run from a copy of `tools/` beside a frozen copy of the source (another
session was editing `rhythm.py`; the tools put the checkout's `src` first
on `sys.path` themselves), caches copied to `work/*-heads3` and deleted
afterwards: roundtrip --two 4,827 / 4,824; repeats 2,431 / 2,435;
percussion --two 17,200 / 17,230 (2,026 / 2,023 bars), and its notehead
line 16,981 / 219 and 17,019 / 211, all as before.

### What is left

- A double sharp read as a note looks like a thin cross (1 in 200 piano
  systems).  A box much larger than the staff's heads would tell it; not
  done on one case.
- Triangles pointing up, circle-x, hollow squares: no class.  War's hollow
  squares (9) are listed as another shape.
- Audiveris's invented `inverted triangle`s (79 / 459 on the held-out
  caches) are copied by `copy_noteheads` where both engines read the note;
  an ordinary head the page shows under one is not flagged (the "ordinary
  where the file has a cross" doubt is for crosses only).  Measure on the
  tuning set's 4 before widening it.
- A real key for war would turn the by-eye labels into accuracy.

Tests: 4 more in `test_noteheads.py` (thin cross, triangle read, triangle
written with a witness, triangle doubt named and offered).

## One-line staves, read as five (2026-11-14)

The measurement in "Snare parts, tuplet numbers and rolls" is now built.
When a page prints its staves on one line, Copisteria reads it with four
lines drawn round each one, and the file is written back on that one line.
**In short: on the third held-out set, which nobody chose, the chain went
from 1 to 849 of the 1,333 notes in its five one-line pieces clean (858
photocopied), and the set went from 6,350 to 7,198 of 8,538 (6,376 to 7,233
photocopied).  Four of the five pieces were drawn round.  The fifth was not
found, because its heads hang under the line.  On one piece the page cannot
be scored by place: 0 of 157 by place, 145 by rhythm.  Every page that is not
a one-line page reads byte for byte as before, on every set and the fleet.**
Every engraved figure is a ceiling: one engraver, simulated damage.  No real
one-line staff has been through this.  The fleet has none.

### What was built

- **`detect/single.py`** (`find`).  It finds a one-line staff with the staff
  finder's own pieces: `line_candidates`, the same straight-line fit, and
  `comb_staves`.  `projection.py` is not changed, so the fleet's geometry
  layer was not run.  A line counts as a one-line staff only when all of
  these hold:
  - it is a staff's width (a fifth of the page or more) and as thin as a
    staff line;
  - it is in no five-line staff, and no other wide line comes within three
    heads of it;
  - something crosses it;
  - it has no partner: no long thin ink (up to 12 px thick) runs within one
    and a half heads of it along a quarter of its length or more.

  A page counts as a one-line page only when the comb finds no five-line
  staff on it, one of its lines carries four heads (that line gives the head
  height), and its lines carry eight heads each on average.  The head height
  is the median height of the head-shaped marks on the line.  Small holes are
  filled first, so that a half note is measured whole.
- **`render.py`, `oneline`** (`staff_round_single_lines`).  Four lines are
  drawn a head apart, with the single line as the middle one of five.  They
  follow its slope, run as far as it runs, and are as thick and as grey as it
  is.  Any other page comes back as the same array.
- **`two_engines.one_line_pages`**.  Before the first engine reads, each page
  is rasterised and turned level by `transcribe`'s own `_rasterise` and
  `_rendered`, into the folder `transcribe` uses anyway, and `find` is run on
  it.  If any page of the piece is a one-line page, Copisteria reads every
  page as `deskew-oneline`.  Both of its readings do: `read_again` takes the
  same preparation.  Otherwise every page is read as `deskew`, as before.
  Asking costs about half a second a page.  A page with no one-line staff in
  such a piece is not drawn on, only saved under the other name.
- **`one_line.write`** runs last of all in `read_with_two_engines`, because
  every check before it was made on the staff as drawn.  In the bars of the
  one-line pages:
  - each note is made unpitched and moved from the drawn middle line to E4,
    under whichever clef was read (B4 under a treble clef, D3 under the bass
    clef Copisteria gave g-snare-06);
  - accidentals are taken out, and so are clefs read inside the one-line
    stretch;
  - `<clef>` percussion/2 and `<staff-lines>1</staff-lines>` go at its first
    bar, and five lines and the clef come back after it if the part goes on.

  That is how all eight engraved answer keys spell a one-line staff.  Each
  page gets one resolved `one-line-staff` doubt, and the app has a sentence
  for it.
- **Audiveris is not given the drawn page** (see below).

### Tuning: the four spent one-line pieces

These are snare-03 and triangle-01 from the 45, and g-snare-02 and g-snare-06
from the second held-out set.  The first held-out set has none.  Scores are
by place, as `tools/percussion.py` scores them.  "As printed" is the cached
reading of the page as printed.  The chain columns are the tool's output on
copies of the caches.

| piece | input | notes | Copisteria as printed | Copisteria, lines drawn (written on one line) | chain before | chain after |
|---|---|---|---|---|---|---|
| snare-03 | clean | 113 | 0 | 110 | 0 | 110 |
| snare-03 | photocopy | 113 | 0 | 111 | 0 | 111 |
| triangle-01 | clean | 38 | nothing | 38 | failed | 38 |
| triangle-01 | photocopy | 38 | nothing | 38 | failed | 38 |
| g-snare-02 | clean | 315 | 0 | 280 | 0 | 296 |
| g-snare-02 | photocopy | 315 | 0 | 283 | 0 | 280 |
| g-snare-06 | clean | 236 | 1 | 232 | 1 | 232 |
| g-snare-06 | photocopy | 236 | 0 | 227 | 0 | 227 |
| **all** | clean | 702 | 1 | 660 | 1 | 676 |
| **all** | photocopy | 702 | 0 | 659 | 0 | 656 |

triangle-01 was a failed piece before: neither engine read anything, and the
piece raised an error.  It now reads 38 of 38.

**Whether Audiveris also gets the drawn page.**  Measured on the same four
pieces by giving its three readings `-oneline`, with Copisteria's readings
reused:

| | snare-03 | triangle-01 | g-snare-02 | g-snare-06 |
|---|---|---|---|---|
| Audiveris on the drawn page, clean / photocopy (written on one line) | 29 / 8 of 113 | nothing / nothing | 94 / nothing of 315 | 11 / 0 of 236 |
| chain notes right, both inputs | same as without | same | same | same |
| doubts, g-snare-06 clean | | | | 23 without, 66 with (`engines-differ` on its wrong bars) |

So it reads badly, often nothing, changes no note, and adds doubts about its
own misreadings, at the cost of three Audiveris readings a page.  It is not
given the drawn page.  On a one-line page the second engine reads nothing as
before, so every bar is `not-checked` and Copisteria's second reading orders
them.

**The detector held against every spent page.**  The pages were the 45, both
spent held-out sets, the roundtrip and repeats caches, the fleet's 22 read
pages, and the 200 real piano systems (first hundred and fresh hundred): 584
in all.

| version | one-line pages found | of them wrong |
|---|---|---|
| first: no five-line staff on the page, a line isolated by three heads | 19 | **11**, all real piano systems |
| **shipped: also no partner line, and 8 heads a line** | **8** | 0 (exactly the eight pages of the four pieces) |

The eleven piano systems were scans whose staff lines came out 6.0-6.8 px
thick.  That is past the comb's 6, so it found no staff, and a thinner line
came out alone.  Seven had partners 0.8-0.9 of a head away.  All eleven had 0
to 6 heads on their lone lines between them, against 16 to 31 a line on the
engraved one-line pages.

### Validation, once: the five one-line pieces of the third held-out set

The source was frozen first, and then the set was run once.  "Before" is the
same frozen copy with the preparation turned off (one line changed).  Both
were run with `tools/percussion.py --two` on a copy of
`work/percussion-heldout3`.

| piece | input | notes | Copisteria as printed | Copisteria, lines drawn (written on one line) | chain before | chain after | pages drawn |
|---|---|---|---|---|---|---|---|
| t-snare-02 | clean | 535 | 0 | 295 | 0 | 295 | 1, 2 |
| t-snare-02 | photocopy | 535 | 0 | 316 | 0 | 316 | 1, 2 |
| t-snare-03 | clean | 157 | 0 | 0 (145 by rhythm) | 0 | 0 (145 by rhythm) | 1, 2 |
| t-snare-03 | photocopy | 157 | 0 | 0 (145 by rhythm) | 0 | 0 (145 by rhythm) | 1, 2 |
| t-snare-05 | clean | 471 | 0 | 443 | 0 | 443 | 1, 2 |
| t-snare-05 | photocopy | 471 | 0 | 430 | 0 | 430 | 1, 2 |
| t-snare-06 | clean | 113 | 0 | 110 | 0 | 110 | 1 |
| t-snare-06 | photocopy | 113 | 0 | 111 | 0 | 111 | 1 |
| t-snare-09 | clean | 57 | 1 | 1 (not drawn) | 1 | 1 | none |
| t-snare-09 | photocopy | 57 | 1 | 1 (not drawn) | 1 | 1 | none |
| **all** | clean | 1,333 | 1 | 849 | 1 | **849** | |
| **all** | photocopy | 1,333 | 1 | 858 | 1 | **858** | |

| the whole third set (tool) | clean | photocopy |
|---|---|---|
| before | 6,350 of 8,538 | 6,376 |
| **after** | **7,198** | **7,233** |
| the 15 pieces that are not one-line pages | byte-identical (file and sidecar) | byte-identical |

What the validation showed:

- **t-snare-03: the page is not the key.**  It is engraved as a LilyPond
  `RhythmicStaff`, which prints every note on the line, while its key puts
  the notes on D4 and F4, below and above the line (133 and 79 of them).
  The file writes every note on the line, as printed, and so scores 0 by
  place.  With the key's notes moved to the line as well, it is 145 of 157 in
  both inputs.  Two sounds that one line does not separate cannot be read off
  this page.
- **t-snare-09 was not found.**  It is a two-staff system of one-line staves
  under a percussion clef, with every head hanging *under* its line.  The run
  of ink through the line is then half a head (12.5 px measured), and the
  lines carry 0 to 6 head-shaped marks.  The head test refuses the page.
  This was not changed, since that would be tuning on the validation set.  A
  head hung off the line, and a staff of two one-line staves, are what it
  would need.
- **t-snare-02 (295 of 535)** loses its notes in bars of 6, 9 and 5 tuplets
  and in bars the reader split.  That is the tuplet story of the morning's
  section, not the line.
- The set's snare family, which lost 88 % of its notes to the one-line
  pieces before, goes from 1,069 to 1,903 of 2,534 clean (the tool's family
  line).

### The other sets, on copies of the caches

The frozen source and frozen `tools/` copies were in the scratchpad, because
another agent was editing `noteheads.py`.  The copy was checked identical to
the checkout before the runs.

| set | before | after | |
|---|---|---|---|
| percussion `--two` (the 45), tool, clean | 17,208 of 18,319 (kit-04, triangle-01 failed) | **17,356 of 18,357** (kit-04 failed; triangle-01 read, its 38 notes now counted) | snare-03 +110, triangle-01 +38; the other 42 pieces byte-identical, file and sidecar |
| the same, photocopy | 17,244 | **17,393** | snare-03 +111, triangle-01 +38; the other 42 byte-identical |
| roundtrip `--two`, clean / photocopy | 4,827 / 4,824 of 4,831 | 4,827 / 4,824 | no page found |
| repeats, clean / photocopy | 2,431 / 2,435 of 2,713 | 2,431 / 2,435 | no page found |
| real piano, first hundred / fresh hundred (lab, `full`) | 5,107 / 5,137 | 5,107 / 5,137 | first hundred byte-identical to the previous agent's last shipped run; of the fresh hundred one file differs from that older run, totals equal (not investigated; the lab never asks the question, below) |

The piano lab replaces `transcribe` with a loader, so the question is never
asked there.  The 200 systems' images were put to `find` directly (the
detector table above): none is a one-line page.

### The fleet

The eight cases were run with `--reuse` into `fleet/out/transcribe/two-oneline`,
and again with the preparation off.  All sixteen files, MusicXML and sidecar,
are identical apart from the output path written in the sidecar.  No fleet
page is a one-line page, so there was nothing to put beside a scan.  The
real-paper behaviour of this preparation is therefore unmeasured.

### Rejected, or measured and not done

- **Audiveris on the drawn page.**  Table above: it reads badly, adds doubts
  about its own misreadings, and costs time.
- **The first detector**, which had no partner rule and no heads-per-line
  rule.  It found 11 real piano systems to be one-line pages.
- **Measuring the head through the line without filling holes.**  A half
  note is measured by its outline: 10 px on triangle-01, where the real head
  is 21.
- **Drawing on a page that also has five-line staves.**  Every lone line on
  such a page among the 584 was something else (20 lines on 15 pages), and
  no page mixing the two has been seen.  It is not touched.
- **The spacing taken from other staves on the page.**  Since a mixed page is
  not touched, there are no other staves.  The heads give the spacing.

### Known limits

- The `take` route for the second engine's bar would put Audiveris's
  five-line bar into a one-line staff.  On every one-line page measured,
  Audiveris read nothing, so no such offer was made.
- A one-line staff whose heads sit off the line (t-snare-09), or two sounds
  above and below the line, are not handled.
- Real paper: none.

Tests: `test_single_lines.py` (10), `test_one_line.py` (8), 3 in
`test_render.py`, 3 in `test_two_engines.py` (one of them was already
passing: a five-line page reads as before).  `tools/make_fixture.py` draws a
one-line staff (`lines=1`) and hollow heads (`hollow=True`).  `Canned` in
`test_transcribe.py` takes `-oneline` as the page.  The suite has 846 tests.

### The tenth deploy (2026-11-14)

Noteheads read off the page (crosses thick and thin, triangles point down),
rolls valued from their strokes, the tuplet-number suggestion, one-line
staves read with four lines drawn, and `copy_noteheads` no longer copying
Audiveris's `inverted triangle`.  That last change, held-out 1 run with and
without it: notes identical (6,807 clean, 6,834 photocopy of 7,769); the 12
and 2 heads that took an invented triangle are now plain (the key has a
diamond there, so they are still wrong, but no longer a shape the page does
not print).  No fleet output had a copied triangle.  847 tests in the image,
smoke passed, `/api/health` ok.

## Copisteria on a GPU, and what the timing run found broken (2026-11-30)

Task 13 of the first plan: a worker on `lin-fridge-01`'s RTX 2070, and the
development PC's RTX 3080 for local work.  Only Copisteria can use a GPU;
Audiveris and tesseract cannot.

### What a CUDA torch does to Copisteria if nothing is said

Its detector takes the GPU by itself whenever torch can see one
(`detect.Detector`), its reader only with `--device`, and on a GPU both leave
float32 for bfloat16 (an autocast round the detector, the dtype handed to
`EvidenceNet.basis`).  So installing CUDA wheels alone would move half of it
and change its arithmetic.  The wrapper (`copisteria-safe.py`, here and in
`docker/`) now decides both: `COPISTERIA_DEVICE` is `cpu` (default) or
`cuda`, and on a GPU `COPISTERIA_PRECISION` is `float32` (default) or
`bfloat16`.

### Forty pages, read on each (agreement, not accuracy)

14 systems of `olimpic-fresh`, 21 pages of `percussion-heldout3` (clean and
photocopied), 5 generated; each page a fresh process and its own copy, so no
cached detections cross over.  torch 2.15.0 everywhere (`+cpu`, `+cu132`).

| against this PC's CPU reading | notes the same, of 6,938 | bars the same, of 1,029 | pages with a differing bar |
|---|---|---|---|
| the CUDA environment told `cpu` | 6,938 | 1,029 | 0 (first 2 pages byte-identical; not run on all 40) |
| RTX 3080, float32 | 6,934 | 1,026 | 3 |
| RTX 3080, bfloat16 (its own default) | 6,842 | 1,009 | 9 |
| fridge image, its CPU (i5-9400F) | 6,938 | 1,029 | 0 |
| fridge image, RTX 2070, float32 | 6,935 | 1,027 | 2 |

- **bfloat16 reads differently**: 96 notes and 20 bars in 40 pages, and on
  two small one-line snare pages almost every note.  Nothing here says which
  reading is the better one; every figure in this file was measured in
  float32, so float32 is what a GPU is held to.
- **float32 on a GPU is not bit-identical either**: 3 or 4 notes in 6,938.
  The detections differ in their last digits on every page (0 of 40
  detection files identical) and now and then one crosses a threshold.  That
  is rounding, it cannot be configured away, and it means a piece read by
  the GPU worker can differ from the same piece read on a CPU by a bar in a
  few hundred.
- bfloat16 was **no faster** than float32 on the 3080 (451 s against 439 s
  for the forty), so nothing is given up.

### Time

Seconds a page, one process a page as `CopisteriaRecognizer` runs it (median
of the 26 full pages; the 14 single systems are 9 to 10 s on anything,
because that is mostly starting Python and loading the models):

| | CPU | GPU, float32 |
|---|---|---|
| this PC (RTX 3080) | 18.6 | 11.7 |
| fridge (i5-9400F, RTX 2070), all 40 pages | 14.8 | 7.3 |

In one process with the models loaded once, a full page on the 3080 is 7 s
against 14 s.  Peak GPU memory for a page: 0.8 GB allocated, 1.0 reserved.
The 2070 had 2.2 of 8 GB in use by the owner's other containers.

A whole piece, both engines, three readings (an engraved two-page drum-kit
part from `percussion-heldout3`, 61 bars, 769 notes):

| where | time | |
|---|---|---|
| this PC, Copisteria on CPU, `--jobs 3` | 314 s | |
| this PC, Copisteria on the 3080 | 358 s | the same file, byte for byte |
| pancake, the deployed image, `--jobs 6` | 639 s | second reading failed (below); 768 of 769 notes as the PC |
| fridge, GPU image, `--jobs 3` | 261 s | 769 of 769 notes as the PC |

**The GPU does not make a two-engine job faster on this PC**: Audiveris,
three readings a page and a fourth pass for drum notation, is nearly all of
it.  The fridge worker is 2.4 times faster than pancake's because its
processor is seven years newer, and a little because of the card.  What a
GPU is worth is Copisteria alone: the benchmarks that read hundreds of pages
with it, and `--engine copisteria`.  The next thing to do for speed there is
to stop starting a process a page (its pipeline takes many pages in one
call); for a whole job it is Audiveris, and nothing was tried.

### Found by the timing run: the image had no small detector

`two_engines.read_again` reads with `--detector 2m`, whose weights
(`small/v7_obj-recall_best.pt`) are in a second published model,
`kobimusic/copista-2m`.  The Dockerfile fetched only `copista-28m`.  So in
the deployed image every second reading has failed since it was introduced
on 2026-11-12 — "copisteria was not read again (copisteria could not read
any page)" — and with it the review order's first witness
(`reread_differs`) and `take_second_readings`.  The 847 tests and the smoke
run cannot see it: no test runs an engine.  The Dockerfile now fetches both,
pinned (`c37d89e`) and hash-checked against this PC's file.  **The GPU image
has the fix; pancake's `sheeets:latest` does not until it is rebuilt.**

### Building on fridge

- From a container on fridge, `archive.ubuntu.com` and `security.ubuntu.com`
  answer on neither port 80 nor 443 (a TCP connection opens on 443 and the
  TLS handshake never finishes); `mirrors.edge.kernel.org`,
  `no.archive.ubuntu.com` and `ftp.acc.umu.se` answer.  Pancake builds from
  Canonical's servers without trouble.  The Dockerfile takes `APT_MIRROR`.
  apt will not use HTTPS without a certificate bundle even with
  `Verify-Peer=false`, so "switch to HTTPS" is not a way round it.
- The driver is 590.48 ("CUDA 13.1"); the `cu132` wheels run on it, which
  keeps torch at pancake's 2.15.0.
- `docker/remote.py` builds through Portainer from a tar of exactly what the
  Dockerfile copies, and runs a command in a fresh container.  From Git Bash
  it needs `MSYS_NO_PATHCONV=1`, or `/opt/...` arrives as `C:/Program
  Files/Git/opt/...`.

### Deployed

Portainer stack `sheeets-gpu` (id 61) on `lin-fridge-01`, image
`sheeets:gpu` (`09df10908b41`), one service: `sheeets worker --server
https://sheeets.blarrowtv.com --jobs 3`, `COPISTERIA_DEVICE=cuda`, float32,
its own worker token (label `fridge-gpu`).  847 tests passed in the image on
the card.  The container is up and its log is silent, which is what a worker
that reaches the server and is accepted prints.  **Not verified: a piece
read by it through the server** — that needs an upload from the account.
Pancake's CPU worker is still running, so a job goes to whichever asks
first.


## Feedback as an answer key: what was checked, and what was not (2026-11-30)

`sheeets/feedback.py` scores a reading against the bars a person vouched for
(design: `docs/superpowers/specs/2026-11-30-feedback-design.md`; use:
`docs/feedback.md`). **No real page has been through it.** What was checked is
the arithmetic, on engraved pieces whose key is known
(`work/percussion-heldout3`), by giving the known key as the "corrected
version" with the whole of it marked proofread:

| piece | `feedback.score` | `notes.compare` on the same two files |
|---|---|---|
| snare-01 | 72 of 74 notes, 16 of 17 bars | 72/74, 16/17 |
| kit-01 | 769 of 769, 61 of 72 bars, 11 missing | 769/769, 61/72, 11 missing |
| marimba-01 | 285 of 613, 34 of 106, 4 missing, 52 extra | 285/613, 34/106, 4 missing, 52 extra |
| marimba-02 | 181 of 183, 34 of 36 | (through a local server, `pull` and `score`) |

So with everything proofread the two agree, as they must. What the new count
adds on those: kit-01's 11 wrong bars are all bars the reading lacks, and
**no doubt names any of them by bar** (two `bar-count` doubts name no bar);
marimba-01 has 72 wrong staff-bars and 51 with no doubt of any kind. Those
are engraved pieces and the figures are the benchmark's, restated; they are
here to show the count works, not as news.

What a partial key gives, on snare-01 with bars 1 to 8 marked, bar 3 called
wrong, bar 11 unclear: 7 staff-bars proofread of 17, 26 of 26 notes, one bar
"called wrong and not put right" counted against its `engines-differ` doubt
and in no note count. A bar nobody marked is in no figure.

Not measured, and not to be assumed: how long proofreading a page takes at a
stand, whether "a bar a person changed is truth" holds up (it is a ruling,
and the source is kept so it can be dropped), and anything at all about real
paper.

## The viewer: page turns, and what was looked at (2026-11-30)

Design: `docs/superpowers/specs/2026-11-30-viewer-design.md`. Use:
`docs/viewer.md`. **Nothing here was measured on a tablet.** The first
design's budget is "page turn, input to new page fully drawn: under 100 ms,
every time" on the Lenovo Tab M11. Neither that tablet nor the Samsung was
available, nor a pen, nor a pedal. What was measured is this PC's Edge
(Chromium, headless, through Playwright) with the browser's own processor
throttle as a stand-in for a slow device. A throttle slows scripting and
layout; it says nothing true about a tablet's graphics, memory or display.
These are numbers about the design, not about the M11.

### How a turn is timed

`app/tools/turn-latency.mjs`, 24 turns 450 ms apart (PageDown and PageUp,
as a pedal sends them), then 6 turns 90 ms apart, at a 1200 x 1920 pixel
viewport (800 x 1280 at 1.5) on a generated 120-bar part of three pages:

- **frame**: the key's own timestamp to the first animation frame after the
  handler ran. All this app does for a turn is done by then.
- **after**: to the frame after that. The turned page has been handed over.
- **paint**: what the browser reports itself (Event Timing, "to the next
  paint"). It comes in steps of 8 ms and is not reported under 16 ms, so "2
  of 24 reported" means the other 22 were under 16.
- **first**: the first turn after opening, on the "after" clock.
- **quick**: the six turns 90 ms apart, on the "after" clock.

The first version of the script took the animation frame's own timestamp and
printed negative times: that timestamp is the start of the frame, which can
be before the key. It reads `performance.now()` inside the frame now.

### The figures (the last of three runs; milliseconds)

| what is on the stand | slowed | first | frame med / worst | after med / worst | paint med / worst | quick med / worst |
|---|---|---|---|---|---|---|
| engraving, one page | 1 | 88 | 2 / 5 | 4 / 7 | 16 / 24 (7 of 24 reported) | 4 / 7 |
| engraving, two pages lying down | 1 | 7 | 1 / 5 | 4 / 9 | 16 / 16 (1 of 24) | 3 / 7 |
| engraving, one page | 4 | 38 | 9 / 24 | 19 / 32 | 24 / 40 | 17 / 28 |
| engraving, two pages lying down | 4 | 26 | 5 / 10 | 9 / 16 | 16 / 16 (9 of 24) | 10 / 25 |
| engraving, one page | 6 | 55 | 22 / 47 | 29 / 67 | 32 / 64 | 29 / 41 |
| engraving, two pages lying down | 6 | 44 | 6 / 21 | 14 / 57 | 32 / 48 (11 of 24) | 10 / 25 |
| engraving, 60 pen strokes over the 3 pages | 1 | 6 | 2 / 7 | 5 / 10 | 16 / 24 (13 of 24) | 5 / 7 |
| engraving, 60 pen strokes | 4 | 39 | 13 / 89 | 20 / 115 | 24 / **120** | 22 / 89 |
| engraving, 60 pen strokes | 6 | 58 | 41 / 134 | 51 / 145 | 56 / **152** | 69 / 118 |
| scan, one page | 1 | 19 | 2 / 6 | 4 / 10 | 16 / 16 (3 of 24) | 5 / 9 |
| scan, one page | 4 | 13 | 11 / 40 | 17 / 45 | 24 / 56 | 27 / 46 |
| scan, one page | 6 | 68 | 21 / 93 | 33 / 109 | 32 / **112** | 24 / 41 |

What that says, and no more:

- Unthrottled, a turn is inside one frame. That was the point of drawing
  pages into a canvas ahead of time and only changing what is visible.
- **The worst turn is over 100 ms where there are many markings or the
  processor is slowed six times.** With 60 strokes (twenty a page) the worst
  was 120 ms at four times and 152 at six; the run before had 64 and 168 for
  the same two lines, and one first turn of 852 ms at six times that the
  other two runs did not repeat (67 and 58) and that I cannot explain. The
  median stays at 24 to 56. The markings are an SVG over the canvas, and
  showing a page shows all its strokes at once; drawing settled markings
  into the canvas with the page would take that out of the turn. Not done.
  If the M11 behaves like the six-times line, this is the first thing to do.
- Run to run the worst figures move by a factor of two (scan at six times:
  48, 72, 112 over the three runs). One run each; a worst of 24 turns is one
  turn. Do not read a difference of 30 ms between two lines as a finding.

### Drawing the waiting pages one at a time: not shown to help

Between the first run and the second, a page waiting to be turned to was
changed from being drawn at once (all the neighbours in one task) to being
drawn in a task of its own, the next page 1 ms later and the page before 40
ms later (`PageLayer`'s `wait`), so that a key pressed meanwhile is handled
between two drawings. The browser's paint figure is the one clock both runs
share:

| | before, median / worst | after (two runs), median / worst |
|---|---|---|
| engraving, one page, x4 | 16 / 48 | 16 / 24, 24 / 40 |
| engraving, one page, x6 | 32 / 96 | 32 / 88, 32 / 64 |
| 60 strokes, x4 | 24 / 72 | 24 / 64, 24 / 120 |
| 60 strokes, x6 | 40 / 96 | 48 / 168, 56 / 152 |
| scan, x6 | 24 / 48 | 40 / 72, 32 / 112 |

No better, and on the marked pages the worst is worse, inside the noise
above. The change is kept because the reasoning stands for a slow device
(drawing a 1200 x 1920 canvas is the one long task there is) and it costs
nothing measured here unthrottled; it is **not** a measured improvement and
must not be quoted as one.

### Where a half-page turn cuts

The cut is placed between the lines of music of both pages (`marks.foldAt`).
The first version wanted 0.9 of a staff height clear on each side of the cut
and, on the test part, found no such height and cut half way down, through a
line: thirteen staves a page 0.103 of the page width apart, each 0.034 high,
the first page's 0.012 lower than the second's, leaves 0.056 clear of both
(1.6 staff heights). It asks for 0.4 either side now and takes the height
with most room near the middle. Seen in the walk's picture, not by a check:
the check ("a half-page turn shows the top of the next page first") passed
both times.

### What was looked at

`app/tools/view-walk.mjs`: 73 checks, all passing, and 45 pictures, in Edge.
A desktop (1440 x 900, mouse), a tablet upright (1200 x 1920, touch events,
and pen events with pressure sent through the debugging interface), a phone
(390 x 844) and a tablet lying down (1920 x 1200), the last two in both
themes. Pieces were generated MusicXML and one drawn "scan". Looking at the
pictures found what no check did: a page header drawn as "â€“ 2 â€“" (Verovio's
dashes read back in the wrong encoding on Windows; repaired in
`viewer.py`), the half-page cut above, and the Library's heading squeezed to
one word a line beside its buttons on a phone.

The walk's own faults, for whoever extends it: going to the address the page
is already at is no navigation, so a "reopened" viewer was the old one and
knew nothing of a new version (it reloads now); and a check that a marking
is "not drawn" passed while the viewer stood on another page.

Not looked at, by anyone: a real tablet, a real pen (whether the Tab Pen
reports pressure to a browser, how far ink trails the tip), a palm on glass,
a Bluetooth pedal, a real scanned part with a real reading, a score of
several parts or a piano staff in the viewer, a one-line staff, Safari and
Firefox.

## Doubts shown as a choice between bars (2026-11-30)

Design and decisions: `docs/superpowers/specs/2026-11-30-doubt-choices-design.md`.
A doubt with a candidate is no longer answered Right or Wrong beside a line
of note names: the bar as the file has it and the bar as each offer would
leave it are engraved side by side under the bar cut out of the scan, and a
tap on the one that matches the page is the answer.

Everything below is one real part, the percussion part proofread on
2026-11-30 (six pages, 342 bars, 341 doubts, read by Copisteria and checked
by Audiveris), loaded into a server on this PC from the pulled feedback.
One part. Nothing here is a rate.

### Where a bar is on the scan

The boxes of what the first engine detected (`page-readings.json`) carry no
page size. Held against the staves `detect` finds on the scan rendered at
300 dpi, they are the same pixels: staff tops at 577, 849, 1469 against
measure boxes at 577.1, 849.1, 1468.1, lines from x 209 to 2303 against
212-225 to 2304-2307, on a page of 2480 x 3509. So a box is taken to be
pixels of a PDF page at 300 dpi (an uploaded image: its own pixels), and a
page whose boxes do not fit a page that size, or all sit in one half of it,
gets none (`choices.fits`). No box is fitted to the staves: the first idea
was to, and it was not needed.

322 of the 342 bars have a box (`witness.tokens_by_bar`, in part where the
page does not line up whole). Of the 277 doubts that name a bar, 7 name one
with no box; those say so and point at the page.

### What there is to choose between

Of the 277 doubts on a bar:

| the doubt | how many | what is drawn |
|---|---|---|
| engines differ, the second engine's bar can be taken | 46 | file, second engine (one also: rhythm as printed) |
| engines differ, it cannot (another clef, key or time) | 70 | file, second engine's own bar: to see, not to take |
| engines differ, the second engine has no bar or the doubt is a record | 48 | nothing: right, wrong, unclear |
| an empty bar that may be a repeat sign | 3 | file, the bar before again |
| the rhythm as printed | 1 | file, rhythm as printed, second engine |
| another kind, on a bar the engines also differ on | 5 | file, second engine |
| every other doubt on a bar | 104 | nothing; 73 of them records |

**70 of the 116 bars with a second reading cannot be taken.** `take` always
refused them (409, after the press): the second engine read the page under
another clef or time. They are shown now, under their own clef, and choosing
one marks the bar as still to fix. Whether a bar read under another clef
could be respelled and taken is the open question this table raises; it was
not tried.

The one `missing-bars` doubt that offers a bar to put in is refused when it
is tried, so it shows nothing.

### Time

Lining the two readings' bars up (`notes.pair_bars`) is the same for every
doubt of a version and was done again for each: 1.5 s of a doubt's 2. It is
done once a version now (`decisions.pairing`, kept for the two versions last
asked about). `rhythm.take` laid out every bar of every page to find one; it
is given the bar's own page. With both: median 0.16 s a doubt, nine in ten
under 0.37, worst 0.71; the first of a version about 1.4. The screen asks
for the next doubt's while the present one is looked at. The answer is kept
in `renders` by version and doubt.

### What was looked at

`app/tools/doubts-walk.mjs` on that part, in Edge at 1440 x 900: 45 checks,
all passing. The file's bar chosen (the feedback has a verdict); the second
engine's taken (a new version, the bar "taken", the earlier answer carried);
undone (the version before current again, nothing claimed of the bar, the
earlier answer still there); Neither (known wrong) and the editor opened on
that bar; the keys 1, 2, Z, U and the arrows; a doubt with no other version;
the larger view kept open across a choice.

`app/tools/shots-doubts.mjs`: both themes at 1440 x 900, 1200 x 1920 and
1920 x 1200 with touch, and 390 x 844. Looking found what the checks did
not: nine warnings leaving 150 px for the doubts; three columns leaving the
scan 200 px wide on an upright tablet; the selected doubt opening below the
fold; the reading still showing the old version after a take (the page
number said 1, the picture was the last page); a second engine's bar headed
with *its* bar number, 270 on the file's bar 309; and, on the first press of
Enter, nothing (the row had the key).

And what the choices themselves showed on the first three bars looked at,
which no count did: the file's bar 11 under 4/4 where the page prints 3/4;
bar 233, "may be a repeat sign", is a two-bar rest on the page, so neither
card is right.

Not looked at: a real tablet or phone (touch was simulated), a score of
several parts or a piano staff (one part, one staff), an uploaded image
rather than a PDF, a one-line staff, a bar put in or taken out on real paper
(drawn only in the tests), Safari and Firefox.

## The viewer: animations, the head of the page, and the second walk (2026-11-30)

Same machine, same stand-ins and the same warning as the section above:
**this PC's Edge with the processor throttled, not a tablet.**

### A turn shown moving

`node app/tools/turn-latency.mjs <url> <token> <piece> animations`: the
generated 120-bar part, 24 turns 450 ms apart per line, one run. "Frame" and
"after" are the clocks defined above (the first and the second animation
frame after the key): that is **input to first frame**. "Settled" is new:
the key to the app's own mark at the end of the animation, when the new page
stands still. A turn shown at once has no animation, and "after" is when it
stands still. Milliseconds, median / worst.

| shown | on the stand | slowed | frame | after | settled |
|---|---|---|---|---|---|
| at once | one page | 1 | 1 / 3 | 5 / 13 | (= after) |
| at once | two pages | 1 | 1 / 6 | 4 / 12 | |
| at once | one page | 4 | 10 / 27 | 14 / 36 | |
| at once | two pages | 4 | 3 / 15 | 8 / 22 | |
| at once | one page | 6 | 26 / 60 | 36 / 70 | |
| at once | two pages | 6 | 7 / 20 | 17 / 42 | |
| sliding (180 ms) | one page | 1 | 2 / 14 | 5 / 18 | 187 / 198 |
| sliding | two pages | 1 | 1 / 3 | 4 / 7 | 185 / 189 |
| sliding | one page | 4 | 14 / 31 | 25 / 40 | 205 / 221 |
| sliding | two pages | 4 | 5 / 21 | 11 / 33 | 200 / 216 |
| sliding | one page | 6 | 27 / 59 | 42 / 69 | 223 / 251 |
| sliding | two pages | 6 | 9 / 39 | 18 / **209** | 211 / 227 |
| fading (140 ms) | one page | 1 | 2 / 4 | 4 / 7 | 144 / 147 |
| fading | two pages | 1 | 1 / 2 | 4 / 8 | 144 / 152 |
| fading | one page | 4 | 10 / 24 | 17 / 39 | 157 / 178 |
| fading | two pages | 4 | 6 / 21 | 9 / 33 | 154 / 169 |
| fading | one page | 6 | 30 / **101** | 44 / **147** | 184 / **293** |
| fading | two pages | 6 | 14 / 39 | 27 / 99 | 179 / 211 |

- **Input to first frame is the same with and without an animation** within
  what one run can show (medians within 11 ms of each other at every
  throttle; the section above says not to read 30 ms between two lines as a
  finding). The animation starts on that frame; it does not wait for
  anything, because the page it moves is already drawn.
- **Input to settled is the animation's length plus that**: about 185 ms
  sliding and 145 fading unthrottled, 180 to 225 at six times. That is past
  the first design's 100 ms "new page fully drawn", by construction: a page
  that takes 180 ms to arrive has not arrived at 100. During a slide the new
  page is on screen and readable from the first frame, moving; during a fade
  it is there and faint. Whether that counts as drawn is the owner's call,
  and it is why "at once" stays what a new account gets.
- Three worst figures over 100 (209, 101/147/293) and three first turns
  after opening of 508, 549 and 168 ms, all with an animation and all
  throttled four or six times; the six lines without one had no first turn
  over 69. The earlier section has an unexplained 852 ms first turn without
  any animation, so this is not shown to be the animation's doing, and with
  one run each it is not shown not to be. Not explained.
- "Settled" is reported for 23 of 24 turns upright and 11 of 24 lying down:
  the part is three pages, so two pages side by side are two screens and
  every other key meets the end and turns nothing.
- Not measured: a dragged page (the script sends keys), whether the motion
  is smooth (these are end times; a dropped frame in the middle is not in
  them), anything with markings on the page, the scan.

### What Verovio reads of a credit

For "where the headings are put". One bar, 2100 x 2970, credits written
every way (scratch script, the first staff line's y in Verovio's units as
the measure of how much room the head took):

| credits | what came out | first staff at |
|---|---|---|
| none, a `work-title` | the title in the middle at 607 px | 1254 |
| three, `justify` centre / right / left, `default-y` and `font-size` 24 / 12 / 12 | three columns, **all on one line, all 405 px** | 1083 |
| the same with other `default-y`, sizes 14 / 10 / 10 | identical | 1083 |
| two at `justify="center"` | the second under the first, 363 units lower | 1439 |
| `valign` top / middle / bottom | three lines 361 apart | 1800 |
| `font-size` as `xx-large`, `8`, `150%` | all 405 px | 1083 |
| `halign` in place of `justify` | not read: everything at the left, stacked | 1439 |
| a `composer` creator and no credits | not printed at all | |

So: three columns and stacking, nothing else. A size cannot be asked for and
a line only by `valign`. What is done (`viewer.with_head`, `set_head`): as
many right-justified one-line place-holders as the wanted head is lines
high, then the texts written over them in the first page's SVG, with the
right edge, the size of a line (405) and the height of a line (361) read off
the place-holders. Title 1.4 lines as printed; small 0.75, large 1.3 of a
text's own size.

Looked at (`app/tools/head-look.mjs`, a generated piece with five credits):
as printed (Verovio's own: all five at the left, one under the other, since
the file gives no `justify`), Classic, Compact, a large title at the left
with the instrument at the right, and all five large in the middle of one
line. All five read correctly and none touches the first staff. Compact puts
the first staff about 40 px higher than Classic in a picture 1200 px wide. On the
walk's piece (a title and no credits) Compact with a large left title prints
the part's name under the title as a heading, because Compact places the
instrument: intended, and a surprise the first time.

Not looked at: a real file's credits (MuseScore's, Finale's, the
front-matter ingest's), a title too long for its column (nothing wraps or
shrinks: two long texts on one line will run into each other), a part of
several staves, the `large` and `wide` prints with a placed head (the
positions are read off the place-holders, so they should hold; not seen).

### The second walk

`app/tools/view-walk.mjs`: **140 checks, all passing, 65 pictures.** New
since the 73: the three levels of settings (common set, a piece overriding
it, a set list overriding common while the piece still wins, an override
cleared), ways of turning (taps at the bottom, drag only, tap only, one page
of two, Page Up and Down only and swapped), the part turn (its line drawn
while the amount is set; half a page cut at 0.54 between two lines, 30% cut
at 0.25, and at 0.3 when told to cut exactly), a black surround with a margin,
both animations, a page dragged by a finger and let go before and past a
quarter of the way, a heading hidden, headings placed by a preset
and by hand and a piece left as printed, the history (five strokes, back
three rows, reload, state kept, redo, a new action dropping the grey rows),
and a scan uploaded and not read: in the Library with Open, opened on its
scan, drawn on, in a set list, then given a reading the way a worker does
and "Engraved" offered without reopening.

What the pictures showed that no check did, this time: the "slide in
flight" picture shows the page standing still (a screenshot takes longer
than the slide; the picture proves nothing about the motion and is kept
only as the state after it), and the first picture of a placed head had the
viewer's bar lying over the head of the page, so it showed no head at all
while its check passed.

Not walked: the "right half" tap zones, a part turn at more than half, a
chosen surround colour, the history on two devices at once in two browsers (the server
tests and the store's tests with a server that behaves like the real one
cover the interleaving; nobody watched it), a set-list change of settings
made offline and sent later, in a browser.


## Front matter: the words round the music (2026-11-30)

`front_read.py` reads them off the page, `front_matter.py` keeps them in the
file, `docs/front-matter.md` is the contract for anything that draws them.
The hook is `transcribe.front_matter_of`, called last, after every rule that
touches a note; `two_engines` calls it once on the file it writes.

**Notes did not move.** `tools/roundtrip.py --two`, before and after, same
cached readings: clean 4,827 of 4,831 exact and 1,132 of 1,136 bars both
times; photocopy 4,824 and 1,129 both times. The 32 files written before and
after hold the same notes, staff for staff and bar for bar (`notes.compare`
of each pair: 32 of 32 with no difference). What changed in them is a title
credit, and on one case a part name.

### How a line is found and read

- **A PDF's own text is used where it has any** (`_pdf_lines`), music fonts
  left out; a page that is mostly one image is a scan with somebody's OCR
  under it and is read from the picture like any other.
- **Otherwise lines are found in the picture** (`find_lines`): ink above the
  first staff, between systems, and under the last, gathered into words and
  words into lines; a frame round the words is left out. Each line goes to
  tesseract alone (`--psm 7`), and the mean word confidence comes back with
  it.
- **One ink level for the page, not one per strip.** With a level of its own
  the foot of the page (one line of small print) gave no level at all: the
  copyright line was found on 2 clean pages of 10. With the page's: 10 of 10.
- **The crop is close above and below and wide at the sides.** A wide crop
  all round read 12 of 15 tempo words on the photocopies, a close one 14 of
  15 but lost closing brackets; three pixels above and below and half a
  line's height at the sides kept both.
- **How tall a line is, is how tall its small letters are** (the rows holding
  at least half the ink of the fullest row). By its box a subtitle in 12
  point with a "y" in it was "as large as" a title in 26.
- **`SURE = 0.80`.** At or over it the words are written; under it they are
  offered. On the engraved photocopies every graded line under 0.80 was
  misread. It is not a guarantee the other way: one title in 30
  was written with one letter wrong at 0.8 or more ("Lullabv").

### What says what a line is

Words first, wherever they stand: "arr.", "trans.", "ed.", "Words by",
"Music by", "©". Then place and size on the first page **with music on it**
(a bound score's is its third): the largest centred line is the title, what
is centred under it the subtitle, the top of the right margin the composer,
a line holding a known instrument at a margin the part. A tempo is a line
over the start of a system whose first word is one of a list. A movement
starts at a numbered heading ("II", "2.", "No. 3", with or without words),
or at an unnumbered heading only where two things in the layout agree (the
system set in, a wider gap above). Everything read and not placed is
*offered*, not dropped: each is a `front-matter` doubt with the words.

### Engraved pages whose words are known (`tools/frontmatter.py`)

Thirty pieces from a seed, three layouts, three ways of heading a movement;
read as the PDF, as a clean 300 dpi image, and as a simulated photocopy.
**A ceiling**: one engraver, invented words, simulated damage.

| field | printed | PDF exact | image exact / near / wrong / missing | photocopy exact / near / wrong / missing |
|---|---|---|---|---|
| title | 30 | 30 | 28 / 1 / 1 / 0 | 28 / 1 / 1 / 0 |
| subtitle | 15 | 15 | 14 / 0 / 0 / 1 | 14 / 0 / 0 / 1 |
| composer | 25 | 25 | 25 / 0 / 0 / 0 | 25 / 0 / 0 / 0 |
| arranger | 10 | 10 | 10 / 0 / 0 / 0 | 10 / 0 / 0 / 0 |
| words by | 5 | 5 | 5 / 0 / 0 / 0 | 4 / 1 / 0 / 0 |
| part | 25 | 25 | 20 / 5 / 0 / 0 | 21 / 4 / 0 / 0 |
| copyright | 10 | 10 | 10 / 0 / 0 / 0 | 10 / 0 / 0 / 0 |
| dedication | 4 | 4 | 4 / 0 / 0 / 0 | 4 / 0 / 0 / 0 |
| movement starts | 47 | 46 | 41 found, 0 false | 40 found, 0 false |
| tempo at a start | 43 | 42 | 40 | 41 |

Nothing was invented on any input. Written and wrong: nothing from a PDF;
from an image one title of 30, where a year in brackets set close under the
title came back as part of it ("... (1923)"), and the one-letter slip above.
The five part names that are "near" are all "Violin II" read "Violin I1" or
"IT": tesseract does not read a roman numeral standing alone, so a part
name ending in one is offered with the numeral as a second suggestion, and
a bare "I / II / III" heading at the top of a page is the movement start
this misses (a piece headed that way: 1 start of 3 found from an image).

Through the engine (`--engine audiveris`, seven pieces of several
movements): 19 of 20 starts marked at exactly the bar the movement starts
at, none at another bar. The one missed is the one not read.

### Ten real first pages, checked by reading the page

The fleet's parts and the piece in the feedback folder, copied out of the
repository, read by `front_read.read`, and each result held against the
page by eye (the private notes name the files). **Small n, and a tuning
set**: the rules in the next list were written looking at these pages, so
this is what the reader does on pages it was fitted to, not what it will do
on the next ten.

| field | printed on the ten | written, right | written, wrong | offered, words right | offered, misread | not read |
|---|---|---|---|---|---|---|
| title | 10 | 8 | 0 | 1 | 1 | 0 |
| subtitle | 3 | 3 | 0 | 0 | 0 | 0 |
| composer | 10 | 7 | 0 | 1 | 2 | 0 |
| arranger | 3 | 2 | 0 | 1 | 0 | 0 |
| part | 9 | 6 | 0 | 0 | 1 | 2 |
| copyright line | 6 | 4 | 1 | 0 | 0 | 1 |
| dedication | 2 | 1 | 0 | 0 | 1 | 0 |
| first tempo | 8 | 5 | 0 | 2 | 0 | 1 |

One of the ten has three movements: all three starts found at the right
systems with their headings, and no rehearsal letter taken for one. One
false start was *offered* on another part (a system the detector saw as set
in, under a wider gap); none was written. Six lines were offered as "other"
(a journal's name, a publisher's line, "QUICK MARCH", a catalogue number, a
soloist's line, a part name as large as the title).

What that table says: on these pages nothing wrong was written for a title,
a name or a part, and the cost is that about a third of what is printed is
offered or missed rather than written. The one wrong thing written is a
copyright line of small italics, two characters out at 0.85. The not-read:
a title drawn as artwork in a font whose letters the PDF cannot spell (kept
in its place and offered as what could be made of it, so that a movement
heading was not written as the title in its stead), a part name set at an
angle, a part name as large as the title, a handwritten tempo, a copyright
line on a grey photocopy.

### What the real pages changed, each measured there

- **A PDF may carry each word as its own span with no space in either.** A
  name came back as one word with its year, and a numbered heading was not
  known for one. Spans further apart than a tenth of their size get a space.
- **Rehearsal letters are roman numerals.** A part lettered A to X gave
  three movements, "I", "V" and "X". Now: a movement's number follows the
  one before; a bare numeral out of turn is dropped unless the layout also
  says a movement starts there (then offered); and where a PDF's text shows
  other letters standing alone, a bare I, V or X is one of them.
- **One player's instruments listed under each other are one part name**,
  the lines joined by ", " (the later pages of the same part print it that
  way on one line).
- **A tempo marking of three lines stands fifteen staff spaces up.** The
  reach is 16, only for small type at the left, with a capital; "medium hard
  mallets." is how to play. The first reach of 16 without those took a
  centred title beginning "March" for a tempo and its opus number for the
  title: caught by the benchmark, not by looking.
- **An instrument printed on the first staff of a page is a change of
  instrument, not the page's header**: two such made a book of parts out of
  one player's. A header stands four spaces clear.
- **A gap three times the usual is staves nobody found, not a movement.**
- **A subtitle is under the title, not merely in the middle third**, and a
  line with no word to say what it is, read under 0.6, is left out: pencil
  and slur ends were being offered as subtitles.
- **What stands within five spaces of the first staff and is not a name at
  the margin is the music's**: ten playing instructions were listed on one
  page.
- **A "1" is a stroke a sixth of a space wide** and was dropped before it
  could join its line: "Percussion 1" was written as "Percussion".
- **Display type let out wide is one line** where the words share top and
  bottom; a kind of piece ("QUICK MARCH") at the right margin is not the
  composer; a name with a mark standing alone in it was misread and is
  offered.
- **A copyright block is all its lines**, the address between "©" and "All
  Rights Reserved" included; a speck under it is not a line.
- **A book of parts shows itself by its later headers** even where the first
  page's own name was not made out.
- **A name the engine wrote and the page was not read as printing is taken
  out, and said.** An engine names things by where they stand: the same
  piece through Audiveris had the first of the player's instruments, top
  left, as the author of the words ("GIockenspieI"), and the Library would
  have shown it. Composer, arranger, author and copyright only; the title
  and the part's own name are left. An open doubt with the words as its
  suggestion.

### Not done, not verified

- Nothing handwritten is read. A title that is a picture is not read.
- A cover page (no staves) is not read at all; the piece is taken to start
  on the first page with music.
- The names of the staves down the left of a score are not front matter
  here; they are the engines' part names.
- Movement starts on real paper were checked at the *system*, by eye, on
  the one real piece that has movements. That piece was also put through
  `transcribe --engine audiveris`: the three marks landed on the bars that
  hold what the page prints there (the rehearsal letter, the key and the
  two-bar rest of the second; the directions over the third), 3 of 3. The
  engine's own bar *numbers* at those bars are 114 and 219 where the page
  prints 161 and 284: it read fewer bars than the page has, which is the
  engine's and is why a movement is addressed by index and marked in its
  bar. Two engines on real paper: not run for this.
- The preview PDF goes through `musicxml2ly`, which guesses its own header
  from the credits; the LilyPond *export* rewrites the header from the file,
  the preview was not looked at.
- Verovio draws a bottom-aligned copyright credit in the page head, under
  the title. That is the renderer's, and the viewer's to place.
- `detect/` missed an indented first staff on one engraved page and three
  systems on one real page; the reader works with the staves it is given.

## Rolls and multi-bar rests on real parts (2026-11-30)

The owner read some of their own percussion parts on the server and reported
two things: a rest of many bars (one bar, a thick line, a number over it)
came out wrong nearly every time, and the strokes across a stem that mark a
roll "almost never came with".  Both were true, both were quiet, and neither
shows in any figure the benchmarks printed: `notes.compare` counts neither a
rest's length nor a tremolo mark.

Note for whoever reads the owner's report again: the server had no second
Copisteria reading until the image was rebuilt on 2026-11-30, which costs
review order and a few taken bars but neither of these two things.

### What was happening to a roll

`strokes.across` (2026-11-14) reads a stem row by row and calls a run of
rows with ink a little way out on both sides a stroke, *if bare stem lies
above and below it*.  That is LilyPond's roll: one stroke, clear of
everything.  Counted on the fleet's outputs before any change
(`<tremolo>` marks in the file): castell 2, festival 1, prismatic 1, essence
1, the other four 0.

The castell part (a publisher's side-drum part, photocopied) prints about 30
rolled notes, counted by hand off an overlay.  Two things lost them:

- **Three strokes inside the staff.**  At a staff space of 28 px the strokes
  are 10 px thick and 5 apart, one of them touching a staff line, and they
  lean into one another: there is no row of bare stem between them.  The
  row string of one stem: `ossssssssoosllllssssssssssooooooossssssoooo`
  -- one segment, taller than a space, refused.
- **Stems the photocopy has broken.**  `_stem` followed a stem over gaps of
  2 rows.  These have 6 to 14 rows missing between staff lines, so on most
  heads of the page no stem was found and nothing was looked for.

What is done now, in `strokes.py`:

- `_crossings`: the staff lines looked through (a full row no thicker than
  0.3 of a space is replaced by what stands on both sides of it), the stem's
  columns taken out, then each row beside the stem is summed *on a slant* --
  six slopes from level to 0.5 -- and a stroke is a run of slanted rows with
  ink a quarter of a head out on both sides.  The slant that finds most is
  taken.  A piece of ink that runs on a head's width from the stem is not
  counted (a beam, a slur, the ledger line of the next note), and the ink
  in the run must come to 0.10 space x head.  The count is the larger of
  this and the old row-by-row count, so nothing the old reader found is
  lost.
- `_stem`: where no stem two spaces long is found the old way, it is looked
  for again over gaps of 0.6 of a space, no further than 4.2 spaces, and
  only if six rows in ten of it are dark.

Tried first and thrown away: counting runs down one column either side of
the stem (strokes that lean merge into one run a space tall), and pieces of
ink touching the stem on both sides (a stroke abutting a staff line joins
the next one through it).

**The ledger line, and a threshold set on the wrong evidence.**  The first
version of the slanted count, run over the 45 engraved pieces, marked 10
notes the key does not roll, where the old reader marked none.  Nine were
the ledger line of the next note crossing a stem; the tenth a slur from a
grace note.  A rule on the ink's mass (0.18 space x head) was put in for
those, and the false marks went.  Then the reach was shortened to one head
for the owner's part (below), and the three-staff percussion part (essence),
whose strokes are a publisher's thin ones, was looked at: 12 rolls marked
where four pages of it looked at stem by stem hold about 45.  The mass
rule was swept with the reach at one head, counting stems with a stroke on
four of that part's pages, the other real parts, and the engraved pieces
that had shown false marks: at 0.10 those pages of essence give 45, castell
24, festival 46, the owner's part 9 (as at 0.18), and the engraved pieces
that the key does not roll give none.

The ledger lines had been stopped by the reach all along (a ledger line
runs on past a head; a stroke does not), and the mass rule was only costing
thin strokes.  It is 0.10 now.  Slopes steeper than 0.5 were tried for the
same page and marked notes on the engraved set that the key does not roll;
they are not used.

**A word over a beam.**  Held-out 4 had been run once, at 0.18.  Run again
at 0.10 its notes were the same and two notes of one kit part had a roll
the key does not print.  The page: "Reff" printed a third of a space above
the beam of the first cymbal note of a group.  That beam leaves its stem to
the right only, so its rows are not full across and were not taken for a
beam; the stem was followed through it into a letter, and the serifs of two
letters crossed the column on both sides.  Nothing is looked for now past
0.3 of a space of rows that are solid for 0.9 of a head on either side of
the stem.  Both false marks went, one of the tuning set's two went with
them (the same thing), and no real part lost a mark.  So held-out 4 has
been looked at three times for the rolls and is spent *for them*: its roll
figures below are no longer unseen ones.  Its note figures never moved
(15,721 and 15,781 at every step after the first).

### What was happening to a rest

Copisteria's detector has a class for the thick line (`multiRest`) and
writes one bar of rest; it reads the number only through an OCR it does not
have here.  The count reached the file in one case only: a part that prints
bar numbers on most of its lines, where `reconcile` sets the rests to what
the numbers add up to.  Most band parts print no bar numbers.  So on castell
the rest of 14 bars was one bar, every bar after it numbered 13 too low, and
there was no doubt of any kind.  On the 45 engraved pieces LilyPond prints
64 multi-bar rests (285 bars; `tools/rests.py` takes them from the `R1*7` of
the engraver's source, because `musicxml2ly` joins a run of whole-bar rests
whether or not the key marks it) and the files held **none** of them as a
rest of that length.

`rest_counts.py`, run last in `two_engines` (after everything that holds a
bar by its index), one part of one staff:

- every bar the file holds as rest, whose only signs on the page are rests
  of a bar or longer, is looked at; the number is searched for above the
  staff over the middle of the sign(s) with the reader the bar numbers use
  (`barnum._ocr_digits`, `--psm 7`);
- a number of two or more makes the bar that many bars
  (`<multiple-rest>`, N measures), the bars after are renumbered, every
  doubt keeps its bar, and a resolved `written-as-printed` doubt says the
  count was read and nothing checks it;
- a rest the file already counts (from the bar numbers) is left, and a
  different number is a `rest-count-differs` doubt;
- a thick line with no number read is a `rest-count-unread` doubt that says
  what it costs;
- the picture is also searched the way `barnum.multi_rests` searches it, on
  staves taken from the reading's bar boxes, and a thick line three spaces
  long that the first engine has no sign for is a `rest-count-unread` doubt
  on the page.  The festival part's rest of 17 is one of these: the
  detector boxed nothing, so there was nothing to hang a count on.

Things learned on the way:

- **An old block rest comes back in pieces.**  LilyPond (and castell's
  publisher) print rests of up to ten bars as blocks between the lines.  The
  detector boxes the pieces as `mRest_measure`, some of them faintly (0.3 to
  0.5).  The number stands over the middle of the whole sign, so the search
  is centred on every piece down to 0.2, not on the confident one: kit-03's
  six rests went from 2 read to 5.
- **A bar with no bar box.**  The staff's top line and spacing came from the
  bar box round the sign; a line's first bar and a bar the reader was unsure
  of have none ("no staff" on 9 of 30 looked at).  The line the sign is on,
  then the nearest barline, stand in.
- **The dropped digit, again.**  One of prismatic's rests was read `2` by a
  second crop where the page plainly holds a longer rest.  Asking two
  tesseract modes to agree was tried and lost castell's 14 (one mode says 4)
  and two right single digits.  What is used instead is the shape of the
  ink: 37 single digits measured 0.46 to 0.89 as wide as tall, 8 two-digit
  counts 1.17 to 1.68; a reading whose digits do not fit its ink's width is
  not used, nor one with another digit-sized piece of ink beside it.
- **The timpani part adds up.**  It prints 401 bars.  Before: 306.  With
  the counts read: 375, and the two things said in doubts are a rest whose
  count was not read (the page: 24) and a thick line the detector has no
  sign for (the page: 4).  375 + 23 + 3 = 401.  That is the one real-paper
  arithmetic check there is on this rule, and it closes.

### The owner's first proofread part

A born-digital percussion part of six pages, read on the server and gone
through bar by bar by the owner: 342 bars, 251 marked right, 91 marked wrong
and not corrected, 87 notes written (`tests.md` says where it is kept).  It
is the first real page with anything like a key, and what it is good for
here is two things: which of the owner's complaints a change touches, and
that the 251 right bars do not move.

Read again on this PC from the PDF with the code as it stood before this
work, the file is the server's reading bar for bar (342 bars, none differ in
notes, heads or rolls), so the server's result is reproducible here.

It found two faults in the first version of the rules above, neither of
which any engraved page or fleet part had shown:

- **A bar number is a number over a bar.**  The part numbers its bars.  A
  line opens on a bar of plain rest with `189` over it; another bar of rest
  stands a space and a half from `31`.  Both were written as rests of that
  many bars: 342 bars became 571.  Now a sign that is not a thick line may
  stand for ten bars at most (an old block sign's range), no count is taken
  over the plain rest that opens a line after the piece's first, and the
  number has to stand within two spaces (plus a tenth of the sign's width)
  of the sign's middle instead of anywhere over a wide sign.
- **A short beam is a level stroke.**  16ths in a triplet stand a head
  apart, and the second beam between two of them is as thick as a stroke
  and ends a head away on each side.  One note was given a roll.  A piece
  of ink that reaches a full head from the stem is now a beam (it was 1.2
  heads); castell's long strokes reach 0.6.

With both in, against the owner's marks:

| | before | after |
|---|---|---|
| bars in the file | 342 | 353 |
| `<multiple-rest>` | 10 | 14 |
| tremolo marks | 5 | 9 |
| of the 251 right bars, changed | | 2 |
| of the 91 wrong bars, changed | | 5 |

- The four rests written (2, 3, 8, 2 bars) are four the owner wrote down:
  "missing 2 bars rest before E", "should be 3 bars rest", "supposed to be 8
  bars rest", "should be 2 bars rest".  Two more are now open doubts on
  their page (a thick line the first engine has no sign for, "with 2 over
  it"), which fit two more of the owner's notes but are not placed.  Not
  touched: two rests "missing after this bar" (the bar is not in the file
  at all), and the bar that should be 28 bars in five metres.  The six
  rehearsal marks the owner found two to four bars out follow from the rest
  counts and were not re-checked.
- Rolls: of the owner's 11 "missing roll" bars, 4 now carry a tremolo.  The
  other 7: five are on the one-line staff the file writes as five lines,
  two were not looked into.
- **The two right bars that changed** both hold a roll the file wrote with
  2 strokes and now writes with 3.  The page prints three (looked at, both).
  The owner marked those bars right with the wrong stroke count in them, so
  "right" on this part does not vouch for a roll's strokes.  No note, head
  or bar of the 251 changed otherwise.
- **What `sheeets feedback score --reading` says of the new file**, and how
  to read it: notes 1,374 of 1,374 and heads 863 of 863 as before; "rolls 0
  right of 2 printed, 2 of the right notes differ in their strokes" -- those
  are the two bars above, where the key is the server's own 2 and the page
  prints 3; and "1 bar in the reading that the page does not print" -- the
  second bar of a rest the owner marked right *and* annotated "should be 2
  bars rest".  Both are the key being the reading that was sent.  A scorer
  that takes a remark's text over the mark would not count either.

What this part says that nothing here fixes (the owner's other notes, for
whoever takes them next): quintuplets and sextuplets read as 32nd triplets
and triplets invented where an x and a drum note stacked on one beat were
split; hollow diamond heads read as normal (7 bars); two flats written on
untuned sections (7 bars) and a change to untuned after a double bar
missed; a one-line staff written as five lines and its last two bars
missing; three changes of time missed; hairpins (17), fermatas (5), tempo
text and double barlines, none of which the first engine writes.

### What was measured, and on what

Engraved, released weights, the same caches, the code before this work and
after (`tools/rolls.py`, `tools/rests.py`, `tools/percussion_compare.py`):

| | tuning clean | tuning photocopy | held-out 4 clean | held-out 4 photocopy |
|---|---|---|---|---|
| notes right, before | 17,356 | 17,393 | 15,698 | 15,781 |
| after | 17,361 | 17,394 | 15,721 | 15,781 |
| bars better / worse | 2 / 0 | 1 / 0 | 5 / 1 | 0 / 0 |
| rolls in the key | 143 | 143 | 400 | 400 |
| marked, before | 59 | 65 | 165 | 156 |
| after | 72 | 75 | 198 | 166 |
| with the key's strokes, before | 56 | 56 | 161 | 152 |
| after | 68 | 70 | 193 | 161 |
| marked where the key has none, before | 0 | 0 | 2 | 1 |
| after | 1 | 0 | 0 | 2 |
| multi-bar rests printed (bars in them) | 64 (285) | 64 | 89 (758) | 89 |
| in the file with the printed count, before | 0 | 0 | 0 | 1 |
| after | 13 | 10 | 21 | 15 |
| rests given a count at all, after | 13 | 10 | 27 | 20 |
| measures in the file, before | | | 1,619 | 1,643 |
| after (the key: 2,101 and 2,237) | 1,988 | 1,980 | 1,821 | 1,877 |

Two things that table does not flatter.  **Half the key's rolls are still
not marked**, and most of the missing half are on notes the first engine
did not read right in the first place (219 of 400 are on a right note
clean held-out; 198 of those are marked).  And **the rests: a quarter**.
`tools/rests.py` undercounts a little (LilyPond splits a long rest at a
rehearsal mark and prints some the source writes otherwise), but the main
loss is real: the first engine's detector boxes no sign for most of
LilyPond's thick lines, the picture search finds them, and a thick line
with no sign token is only a doubt on the page, because there is no bar in
the file to hang the count on.  Of the six rests held-out that were given
a count the key does not have, looked at one by one: two are right (the
tool's undercount), one is `reconcile`'s from the bar numbers and is
flagged `rest-count-differs` with the number read, and one is a misreading
that got through every guard -- **a printed 75 read 19 clean and 79
photocopied**.  A wrong count is silent to everything but the bar numbers,
and its doubt is a resolved one, last in the review order.  That is the
known cost of writing instead of offering, taken because the owner's
complaint was that these are nearly always wrong, and now most that are
read are right; whoever sees a second misread count on real paper should
turn the write into an offer.

Real paper, the fleet's eight cases, old code against new on the same
caches: **no bar's notes or heads differ on any case** (2,744 staff-bars).
What changed:

| case | tremolo marks | multi-bar rests | measures |
|---|---|---|---|
| castell | 2 -> 24 | 0 -> 1 (the 14) | 99 -> 112 |
| festival | 1 -> 44 | 0 | 85 |
| essence | 1 -> 45 | 0 | 960 |
| prismatic | 1 -> 1 | 1 -> 3 | 97 -> 102 |
| timpani | 0 | 26 -> 31 | 306 -> 375 |
| war, fourminute, bound score | 0 | unchanged | unchanged |

Real paper, by hand off an overlay of the page (red where a stroke was
counted): castell, about 30 rolled notes printed, 2 found before, 24 after,
none where none is printed; festival, 56 printed, 1 in the file before, 44
after, 1 or 2 doubtful (a flagged note).  Essence was looked at on four
pages only and not counted through; its 45 are not a checked figure.  What
is still missed: a roll on a whole note (no stem to look along), half
notes of the lower voice with the stem down through the staff, and heads
the detector did not box.  The drum-kit part (war) has no stem direction
for 2,666 of its 3,239 heads and nothing is looked for on those.  The
timpani part's rolls are trills, which nothing reads.

A stroke that is seen and cannot be given to a note is no longer silent.
Before: essence had 46 of 154 strokes seen on pages that did not line up
with the file, fourminute 8 of 18 in bars left out of the line-up, the
bound score 6 of 6.  `rhythm.mark_rolls` now leaves an open
`roll-not-written` doubt on the bar (heads and notes do not pair off) or on
the page (not lined up).

What is not covered, plainly: both rules run only in the two-engine path
with Copisteria's file as the file.  `--engine audiveris`, and a piece
whose file is Audiveris's (`uneven_grouping`), get neither.  No rest count
is read on a part of more than one staff.  `notes.compare` still counts
neither a roll nor a rest's length, so `tools/roundtrip.py` and the
percussion totals cannot see a regression in either: `tools/rolls.py` and
`tools/rests.py` are the only nets, and they need LilyPond's source.

## An evidence model taught on percussion (2026-11-30)

The percussion sections of 2026-11-14 end the same way three times: what is
left is inside the first engine.  This is the first change made *there*.
Copisteria is two models: a detector that boxes every symbol (28.7M
parameters, 270 classes), and a small transformer, its "evidence model"
(2.03M), that reads the boxes in context and decides each note's value,
dots, voice, chord, tuplet and place in the bar, and each bar's clef, key
and time.  Its repository holds the training code for the second and
describes the labels it wants; its renderer is not published.  So the work
was: a way to make labelled pages here, a fine-tune of the evidence model on
percussion, and the measurement.  The detector was not touched: what it
does not box (a one-line staff, an x-notehead class, a tremolo) is as
missing as before.

**The short of it.**  On engraved percussion the new weights are better
than the released ones on the tuning set and far better on music no rule
had seen (0.932 to 0.974 of notes; 112 bars better, 15 worse).  On real
paper they are worse: on the fleet's drum-kit part the bars that do not add
up go from 12 to 34, and on the owner's proofread part a bar marked right
has a pitch made wrong.  They are therefore **opt-in and not for real
paper** (`SHEEETS_COPISTERIA_MODEL=<file>`), not what `sheeets
transcribe` uses, and nothing on the servers knows of them.

### Pages whose every note is known and placed

`tools/percussion.py` already engraves a file whose notes are known.  What
it never had is *where* each note is on the page.

`tools/lytags.ily` is a LilyPond engraver that writes into each printed
object's `output-attributes` its name, voice, the moment it sounds at, and
for a note or rest the value, dots and tuplet ratio of the event behind it.
With `-dbackend=svg` LilyPond wraps each object in a `<g data-...>`.
`tools/labels.py` engraves a piece twice from one source -- the PDF as the
benchmarks read it, and the tagged SVG -- reads each object's box off the
SVG's paths and lays it over the PDF's pixels, in the form Copisteria's own
`match.targets` reads (elements with a type, a box and a `src`; a bar's box
is the staff's height between its barlines; a staff position counts from
the middle line, up).

`tools/labels_verovio.py` does the same from Verovio: the SVG's ids are the
MEI's, the MEI says what each note is, and the SVG is rasterised with
resvg (MuPDF draws Verovio's SVG blank).  Here the picture *is* the SVG, so
the labels cannot be out of place.

Things that were wrong first:

- **The tagger was thrown away by the file's own staff size.**
  `#(set-global-staff-size ...)` rebuilds the default layout; an `\include`
  before it tags nothing.  The include goes just before `\score`.
- **Glyph outlines are relative.**  LilyPond writes `M218 136c55 0 ...`; a
  box made from the numbers as absolute points sits at the origin.
- **A triplet and a sextuplet scale a note alike** (2/3).  The reader's
  tuplet head has a class for each, so the ratio is taken from the
  `TupletNumber`'s own event, by voice and moment.
- **A part lifted from a score keeps the score's layout.**  `<print
  new-page>` on every other bar: one part of 83 bars came out on 83 pages
  (295 pieces, 3,528 pages).  And the score's staff size: 11 px between
  lines at 300 dpi on a landscape page, where the detector's staff positions
  were a step out on 707 notes of three pieces.  A lifted part now drops the
  breaks and `<defaults>`.
- **The PDF and the SVG are not always the same layout.**  LilyPond measures
  text differently for the two backends, and a title a few points longer
  moves a system.  Of the first 2,100 pages, 143 held 19,518 of the 20,273
  notes the detector saw where no label was (one page 17 px out vertically;
  another 3 px vertically and wholly out horizontally).  `evidence_data.py
  --sift` sets a page aside when the detector's notes and the labels do not
  line up: 609 of 11,399 page renders.
- **A grace note's slash** is not in LilyPond's note event; it is read from
  the flag's stroke style in the context.
- **Percussion has no key**, and the reader's key head answered one anyway;
  a percussion-clef bar's key is left out of the loss.

Checked on a tuning piece that was never trained on (kit-01): 2,716 of
2,720 labelled notes matched by the detector, none seen where no label is;
the released model against the labels: class 0.998, position 1.0, voice
0.999, chord 0.998, tuplet 0.977.  That agreement is the evidence the labels
mean what Copisteria's own labels meant; where they did not (a tuplet the
released model calls none), it was a 7:4 or a ratio it has no class for.

### The music, and what was kept out of it

PDMX again: 7,901 files unpacked (`work/pdmx-perc`), a part lifted out of a
score where it is a percussion instrument's (`tools/percussion_parts.py`).
Any piece sharing 0.3 or more of its telling bars with a tuning or held-out
piece was left out of training (22 pieces), and held-out 4 was picked and
committed before any of this was read (below).  2,450 pieces engraved by
both engravers (26 would not engrave), LilyPond at staff sizes 16 to 22 and
Verovio in several fonts and scales chosen by a hash of the name,
5,395 pages, each tokenised clean and once damaged (scan, photocopy or
soft): 10,790 page renders kept.

### The fine-tune

Copisteria's own `train.py`, started from its released weights
(`--init`), lr 1e-4, 200 steps of warm-up.  On the RTX 3080 a batch of 24
does not fit beside the detector's features (it spills to shared memory and
runs at over 2 s a step); batch 8 with 3 accumulated is 0.43 s a step.  The
tokeniser in float32 fills the card with three processes; in bfloat16 four
of them make about 95 page renders a minute.  Training and tokenising at
once is slower than either after the other.

Two runs:

| | pages | steps | made of |
|---|---|---|---|
| v1 | 3,814 train, 57 held back | 6,000 | LilyPond only |
| v2 | 10,790 renders, 2 % held back by piece | 8,000 | LilyPond and Verovio |

v1 against its held-back pages, released weights first: class 0.9986 to
0.9999, position 0.9971 to 0.9988, explicit accidentals 0.969 to 0.990, key
set 0.966 to 1.0 -- and clef set 0.981 to 0.947, tuplet 0.9594 to 0.9581.
Symbol accuracy is not notes in a file, and the next table is why the first
was not trusted.

### The 45 tuning pieces

`tools/percussion.py --two`, the chain unchanged, Copisteria's two readings
made again with the named weights from its cached detections
(`tools/percussion_recopy.sh`, `percussion_preread.py`,
`percussion_reread.sh`); `tools/percussion_compare.py` counts, for every bar
of the key, the notes each run has right in it.  Notes of 18,357:

| | clean | bars better / same / worse | photocopy | better / same / worse |
|---|---|---|---|---|
| released | 17,361 | | 17,394 | |
| v1 | 17,429 | 70 / 2,410 / 28 | 17,401 | 71 / 2,400 / 37 |
| v2 | 17,507 | 72 / 2,416 / 20 | 17,504 | 74 / 2,402 / 32 |

(v1 was measured before the roll work, against 17,356 and 17,393; the two
bars that work changed are not in its columns.)  v1 on photocopies gains
139 notes in the bars it betters and loses 131 in those it worsens: a coin.
v2 gains 202 and loses 92.

By family, v2, notes gained clean / photocopied: bass drum +52 / +26, kit
+22 / +35, marimba +34 / -15, snare +14 / +16, timpani +4 / +24, xylophone
+13 / +13, glockenspiel +7 / +7, tambourine +2 / +4, vibraphone -2 / 0.

Where it is worse, looked at:

- **Marimba, photocopied: 8 bars better, 12 worse.**  Nine of the twelve
  are one run of bars in one piece an octave out (a clef the chain then
  sets from the detections), where the released weights are *two* octaves
  out in the bars either side.  A clef the piece changes often; neither
  reading holds it.
- **Timpani-06 with v1: 35 notes lost** in bars of beamed eighths where two
  drums are struck together.  The chord is read as two notes one after the
  other and Copisteria's writer then fits triplets to make the bar add up
  (bar 42: 23 right to 4).  On 1,048 training pages of timpani the chord
  head agrees with the labels 0.9975 released and 0.9977 v1, so it is not a
  label fault; v2 loses 8 notes there clean and gains 1
  photocopied.

### Verovio pages, and what they say about the released weights

`tools/percussion.py --engraver verovio --alone` sets the same 45 pieces
with Verovio and reads them with the first engine alone.  Released weights:
17,716 of 18,744 notes (0.949).  The piece LilyPond's page defeats
(vibraphone-06, 0.314) reads 0.990; a one-line snare part 0.991.  The
released weights were taught on something very like Verovio's output, and
part of what the percussion benchmark has been measuring since 2026-11-14
is LilyPond's engraving being unfamiliar to them.  v1, which saw no Verovio
page: 17,795 (83 bars better, 55 worse).  1,707 heads are wrong among the
right notes there, because no second engine copied a cross in.

### Held-out 4

Picked before anything was tuned: `tools/percussion_parts.py heldout`, seed
20261130, a quota per family (snare 8, kit 8, marimba 5, timpani 3,
glockenspiel, xylophone, vibraphone and bass drum 2 each, cymbals,
tambourine and triangle 1, and 2 more of snare and kit from lifted parts),
39 pieces, 6 turned away (one the same music as a held-out piece of an
earlier set, five with fewer than 30 notes); the list was committed before
any page of it was read.  Its caches were warmed with the released weights
during the work and the results not opened.  Read once, with the code and
weights frozen (`7e9d40c`, v2):

| 39 pieces, 16,941 notes | clean | bars better / same / worse | photocopy | better / same / worse |
|---|---|---|---|---|
| released | 15,721 (0.932) | | 15,781 (0.937) | |
| v2 | 16,429 (0.974) | 112 / 2,224 / 15 | 16,359 (0.970) | 115 / 2,226 / 10 |

Notes gained in the bars made better, lost in those made worse: 743 and 34
clean, 612 and 32 photocopied.  That is five times the tuning set's gain,
and the reason is in the families: the vibraphone parts 1,307 to 1,705 (42
bars better, 1 worse), the snare parts 1,714 to 1,877 and 533 to 647 (43
better, 3 worse), bass drum 541 to 551 (9, 0), lifted kit parts 668 to 688
(9, 2).  The eight whole kit pieces: 7,088 to 7,089, **5 bars better and 8
worse** -- nothing.  Marimba, glockenspiel, timpani, cymbals, tambourine:
within two notes.  One xylophone bar worse.  Rolls follow the notes: 325 of
the key's 400 marked against 198, none where the key has none.

So on engraved pages the gain is real and unseen music confirms it: 12 to
1 by bars.  What the figure is a ceiling *of* matters more than usual here.
The held-out pieces were lifted and engraved exactly as the training pieces
were -- other music, the same LilyPond, the same way of laying out a lifted
part -- and the gain sits in parts whose LilyPond pages the released weights
read badly.  It measures how well the weights learned this engraver's
pages, which is what they were taught.

### Real paper, with v2: worse

The fleet has no key, so this is counts, and they are one-sided enough to
act on.  The eight cases read again with v2 on copies of the caches, the
code the same, held against the released weights' files bar by bar:

| case | bars whose notes differ | bars that do not add up, released | v2 |
|---|---|---|---|
| drum-kit part (war) | 47 of 68 | 12 | 34 |
| three percussion staves (essence) | 47 of 960 | 3 | 40 |
| festival | 10 of 85 | 0 | 1 |
| prismatic | 5 of 102 | 1 | 5 |
| castell | 1 of 112 | 1 | 2 |
| timpani | 2, and four rests' counts lost | 0 | 0 |
| fourminute, bound score | 0 | | |

A bar that does not add up is wrong whatever its notes are.  On the two
parts where v2 changes most, three to thirteen times as many bars fail the
one check that needs no key.

### The owner's proofread part, with v2

The same part as in the section above, read with v2 and held against the
released weights' file under the same code.  Of the 251 bars the owner
marked right, **two changed for the model's own reasons and a third fell
out of the line-up**: one bar has a B flat written B natural (a pitch made
wrong on a bar that was right), one lost a rest.  Of the 91 wrong bars six
changed, and with no key for them nothing says which way.  Four fewer
multi-bar rests were given their count (the file has 345 bars against
353).  One part is one part; it is still the only real page with marks, and
on it the model is not safe to switch on.

### What was not done, and what is left

- **The detector.**  Everything the 2026-11-14 sections list as needing the
  first engine's detector still does.  Its training code is not in the
  repository; a head classifier on crops (crosses, diamonds, triangles)
  taught from these same labelled pages is the cheapest next thing, and the
  owner's part asks for it: 7 bars of hollow diamonds read as normal.
- **No MuseScore.**  It is not on this PC; two engravers, not three.
- **Real paper in the training.**  None.  The damage is simulated.
- **A mixed model.**  The fine-tune has only percussion to look at, and the
  pitch made wrong on the owner's part is what forgetting looks like.
  Training on these pages *with* pitched pages (OLiMPiC's systems have
  boxes of a kind; Verovio will set any MusicXML) is the obvious next run,
  and a tuning check on the piano hundreds before any switch.
- `SHEEETS_COPISTERIA_MODEL` names the weights for both of Copisteria's
  readings.  Using the new weights for one reading and the released for the
  other (a second witness that differs more) was not tried.

Where things are: weights in `C:\Users\spill\tools\copisteria-percussion`
(`evidence-percussion-v1.pt`, `-v2.pt`; 8 MB each, weights only, loaded
with `weights_only=True`); labelled pages and tokens under `work/train`;
the readings under `work/dev45-*` and `work/h4-*`; a venv for the engraving
side in `C:\Users\spill\.venvs\sheeets-lab` (verovio, resvg-py).  The
`copisteria` venv and its `models` folder were not written to; training
ran from the `copisteria-gpu` venv, read-only.  `CopisteriaRecognizer`
stamps each folder of readings with the weights that made them
(`evidence-model.txt`) and will not reuse a reading made under other
weights.

## What went onto the servers, 30 November and 1 December 2026

Four deploys, each to pancake (`sheeets:latest`, stack 60) and, from the
second, to fridge (`sheeets:gpu`, stack 61). Every image ran `sheeets-smoke`
inside itself before its stack was updated, and no job was queued or running
at any restart.

| what | in-image tests |
|---|---|
| the viewer: markings, stamps, set lists, page turns | 1,034 |
| doubt choices, layered viewer settings, history, the GitHub link | 1,085 |
| front matter: titles, credits, movements | 1,209 |
| rolls and multi-bar rest counts (`percussion-ingest`) | 1,245 |

Two images failed their own tests first and were not deployed:

- One test reads `app/src/lib/prefs.ts` to hold the app's list of settings
  against the server's, and the image had no `app/`. The file is now copied
  in (`Dockerfile`, `.dockerignore`, `remote.py` `CONTEXT`).
- `test_labels.py` and `test_labels_verovio.py` import four files from
  `tools/` that the image lacked. They are copied in; they import nothing
  outside the standard library until run.

Both are the same fault: a test that reaches outside `src/` and `tests/`
passes on this PC and cannot be collected in the image. A new test that
imports from `tools/` or reads from `app/` needs its file in all three places.

Not done after any of the four: reading one real piece on the new build and
looking for "was not read again". Pieces read before a deploy keep their old
reading until they are read again.

## The apps: a shell round the interface (2026-12-01)

The owner asked for installers on GitHub "like our other apps". There was no
native shell at all, so this is the first one: Tauri 2 round the built
interface, a release workflow, and a download table in the README.
`docs/apps.md` is the how-to; this is what was measured and decided.

**What the siblings do.** Seven have a release workflow. Only Brokey is
Tauri (the rest are egui or browser extensions), so Brokey is the model:
tag `v*` publishes, `workflow_dispatch` rehearses, runners `ubuntu-22.04`,
`ubuntu-22.04-arm`, `windows-latest`, the notes are the changelog section
verbatim, the README links each file of one release by name. **None of them
builds an APK**, so no Android signing convention exists to copy and no
Android secret exists in any of their repositories. What was not copied:
Brokey's own `.deb`/`.rpm` scripts (they enrol the machine in the package
archive), its WiX MSI inside a setup executable, the Arch package and the
AUR push. Tauri's bundler makes the `.deb`, `.rpm`, AppImage and an NSIS
setup program instead, renamed to the house's file names.

**Every call already went through one class.** `grep` for `/api`, `fetch(`,
`href`, `EventSource`, `download` over `app/src`: 90 call sites, all of
them `api.get/post/put/del/request/blobUrl/text/follow` or the two helpers
in `pages.ts` that take the `Api`. Images, SVG pages
and downloads are fetched with the token and shown from blob addresses,
because an `<img>` cannot send a bearer header. So the base address is one
constructor argument, now a function (`Api`, `client.svelte.ts`). The only
`fetch(` outside `Api` is a parameter of that name in `markstore.older`.

**CORS on the server, not Tauri's HTTP plugin.** The plugin needs no server
change, but it carries bodies through the app's message channel; the
WebView's own `fetch` streams an upload and the job events as a browser
does. The cost is a server change that has to be deployed first, and one
preflight per address (cached two hours). The origins were read off the
running app, not assumed: WebView2 reports `http://tauri.localhost`.
`tauri://localhost` (Linux) and the Android origin are from Tauri's
documentation and have not been observed.

**A server without the change looks exactly like no server.** A refused
cross-origin answer and a dead address are the same `TypeError` to a page.
Asked again with `mode: "no-cors"` the answer is opaque but exists, which
tells them apart. Measured in the built app: `nothing-here.invalid` says no
server answered; `example.com` and `https://sheeets.blarrowtv.com` (live,
without the change: 200 on `/api/health`, no `access-control-allow-origin`)
say the server does not let the app in; a scratch server from this branch
goes on to setup. The sentence has to cover both a Sheeets server that is
too old and a site that is not Sheeets, because the app cannot tell which.

**Run in the built app on this PC** against a scratch server from this
branch (port 38765, its own data folder): address screen, `http://` to
another machine refused, setup with the code, an upload (multipart, then the
row saying Queued and "1 queued" in the bar, so the health poll and the job
row both crossed origins), Settings with the server row, the device listed
as "Sheeets app on Windows" (it said "Edge on Windows" before, the WebView's
claim), restart with address and token kept, Change server (the server's log has
`DELETE /api/devices/<id>` 204, and the app is back at the address screen
with neither address nor token kept), and a cold start with the server down. The server's log shows the preflights
(`OPTIONS /api/setup`, `/api/health`, `/api/pieces`, all 200). The browser
build served by the same server still asks `/api/setup` of its own origin
and shows no server screen.

**Sizes.** The NSIS setup program is 1,547,494 bytes and `sheeets-app.exe`
3,662,848, with the 1.1 MB interface inside it; WebView2 is the system's.
The first release build took more than three minutes here (not timed
closer).

**Four things that were wrong first.**

- `http://[::1]:*` in the content policy's `connect-src`: Chromium said "an
  invalid source … will be ignored". An IPv6 host cannot be named with any
  port, so `[::1]` is not accepted as an address either.
- The "too old" sentence was shown for `example.com`. It said the server
  had to be updated; it now says what is known.
- The version check was first going to be a Python test. The image runs the
  whole suite and holds neither `app/src-tauri` nor `CHANGELOG.md` (see the
  section above this one: the same fault, twice already). It is a vitest
  file, `app/src/lib/version.test.ts`, which the image never runs.
- The publish job wrote its notes to `notes.md` in the checkout. Rehearsing
  that step on this PC overwrote and then deleted `NOTES.md`: Windows file
  names do not tell the two apart. Restored from git, nothing lost; the
  workflow writes to `$RUNNER_TEMP/release-notes.md`. Do not name a file
  `notes.md` in this repository.

**The opener is scoped.** `opener:allow-open-url` allows `https://*` only.
Asked from the page's console in the built app, the releases address opened
in the system's browser and `file:///C:/Windows/win.ini` came back "Not
allowed to open url".

**Not verified, and it is most of the release.** No Linux bundle, no ARM64
Windows installer and no APK has been built: this PC has no Android SDK and
the workflows have never run. They were parsed as YAML, the three shell
steps that need no runner (version, staging with its "exactly one file"
guard, notes with the tag check) were run here against the real bundle, and
the rest was compared with Brokey's workflow line by line. `actionlint` was
not available. On Android nothing is known: the origin, the file chooser,
downloads through a blob link, the pen, the pedal. The first
`workflow_dispatch` run is the test, and the tablet is the second.


## Words above and below the staff (2026-12-02)

A percussionist proofreading their own six-page part (born digital, a PDF
from a notation program; "the first real part" below, named in `tests.md`)
reported three things, in this order: the instruments at the top left were
printed twice, the title was nowhere, and most of the text over the staves
was missing. The third is `staff_text.py`; the first two are at the end of
this section.

**Two witnesses, and only the exact one is used for the words.** A PDF from
a notation program carries every word with its place, font and size
(pymupdf's spans). What a text says is taken from there and from nowhere
else: nothing is read off a picture. Which bar it stands over comes from the
first engine's own boxes (`rhythm.boxed`, measure tokens line by line), with
the file's bar from `systems_from_reading` or, where the page does not line
up whole, `witness.tokens_by_bar`. A scan has no text layer and gets nothing
from this module. That is the weaker half and it is not built.

**What the first engine's boxes are like.** On the first real page 19 of 54
measure tokens have no box of their own (key beyond the detections, `det`
0.5); they are laid between the bar before and the barline token that closes
them. One token's key named a stray box at the foot of another page; a box
whose middle is off its line's median is dropped.

**The answer key, by hand.** Every text on the six pages was listed from the
PDF pictures and its bar read off the printed bar numbers. "Right bar" means
the bar under the text's left edge; where the file itself has merged two
printed bars into one, the merged bar counts as right and is counted apart.

| kind (as classed) | written, right bar | wrong bar | wrong words | listed, not written | invented |
|---|---|---|---|---|---|
| tempo (bold: tempo words, metronome marks, rit./accel., headings over a system) | 72 | 0 | 0 | 4 | 0 |
| expression (how to play, in plain type) | 43 | 0 | 0 | 3 | 0 |
| instrument ("To ...", an instrument named) | 36 | 0 | 0 | 1 | 0 |
| rehearsal letters written or moved | 17 | 0 | 0 | 0 | 0 |
| rehearsal letters already right in the file | 13 | - | - | - | - |

168 written of 176 printed (a metronome mark and the words set over it count
as one), every one in the bar the page has it over. 13 of those sit in a bar
the file merged or beside a bar the file lacks (page 2's first system, where
three printed bars are one measure; page 6, where a three-bar rest after a
2/4 bar is missing and its letter, tempo and "To Perc." are on the 2/4 bar).
The 8 listed are all on the last two systems of the last page, which the
engine did not read and the staff finder did not find: three tempos, a
"molto rall.", and four plain texts. They are one open doubt with the texts
as its suggestion. **This is the part the rules were tuned on.** Every
number below was set by looking at this part's misses.

The kinds are a classing for the `id` and for hiding, not a reading: plain
names of instruments with no "To" and not in the vocabulary ("Toms",
"Hats.", "Susp. Cym.") are classed as expression, and a bold character
heading ("Like a choral.") as tempo. Nothing depends on it but the id.

What it took, each a miss on this part first:

- A metronome's note is a letter in a music font between two runs of words;
  it is attached only to words on the same baseline, size and weight. The
  first version wrote "A (note) = 54", the rehearsal letter standing nearer.
- Two texts level with each other and 0.8 of the type's size apart are two
  ("Slow (shine)" and the "rit." after it). Lines are joined at under 0.6.
- A sign inside a sentence ("Random accents (eighth note) of no more than
  mp, ...") is bridged, and the lines inside one drawn frame are one text.
- Plain lines stand up to 5.2 staff spaces from their staff on their own;
  the nearest plain line that is not the music's (the running header) is
  14.2 off. `REACH` is 5.5. Bold lines stand up to 8.5 off on their own
  (`REACH_TEMPO`); one at 8.7 is level with another that is nearer, and a
  tempo of three lines is taken by being set directly over a line that is
  the staff's. A movement's heading stands as near as 7.0 and is known only
  by front matter having taken it.
- Where a page sets some words bold, bold is the tempo and plain is how to
  play: "Fast roll." in plain type is not a tempo, and no word list says so.
- A tempo and a rehearsal letter belong to the staff *under* them; the top
  line of a stack is nearer the staff above.
- A text's left edge stands 2 spaces left of what it is over (`NUDGE`), a
  metronome mark up to 4 (`HEAD`): "Allegro (note) = 126" starts 0.9 of a
  space left of the double barline its bar begins at. A metronome mark with
  none of its bar's notes left under it and the next barline within 8 spaces
  is the next bar's ("Slower. Pesante." begins 4.5 spaces early, over the
  end of a two-bar rest). An empty first bar of a line begins after its clef
  and signature.
- Rehearsal letters: the PDF's text has them, with their place. `marks.py`,
  reading the picture, had A four bars late, B two bars late, Q two bars
  early, and Y and Z on a page that ends at X (its run closing over what it
  had not read). Where a page's text carries rehearsal letters, the file's
  are set to them: three moved, two taken out, each said. Where it carries
  none, nothing is touched.
- A text at no staff that was found is said and not dropped. The first
  version dropped the last page's eight without a word.

**Unseen.** One other real part with a text layer (the fleet's born-digital
drum-kit part, two pages, cached reading): it prints a metronome mark, two
playing instructions (one of them twice) and "V.S.". Three written, all in
the right bar by eye; "V.S." listed (its bar did not line up); the fourth
was "already in the file", which showed a fault: that file was the second
engine's, and it held the engine's own reading of the same words, "tamb. on
Mb", in the bar where the page's text has "tamb. on h/h". An engine's words
in the same bar that are the same letters to 0.7 (that pair is 0.75) are now
taken out for the page's, and said. Five texts measure nothing but "no
inventions".

**Engraved.** The sixteen roundtrip cases are LilyPond PDFs with a text
layer and print no staff text: 0 written, 0 invented, over dynamics, bar
numbers, tuplet numbers and two piano cases. They did show a false open
doubt on every file: the staff's name left of the first bar ("Solo",
"Violin II") listed as a text whose bar is not known. A line that ends
left of the bars level with it is now skipped (not left of every bar on
the page: a piece's first line is set in, and the first try missed them
all for that; the engine's first box of a line starts up to 32 px left of
the staff, so the name may reach one type size into it). All sixteen are
silent now. `tools/roundtrip.py --two`: clean 4,827 of
4,831 and photocopy 4,824, both as before; no note is touched by this module
(`test_no_note_is_touched`).

**Not measured:** lyrics (a row under the staff is counted and not written,
on a drawn test only), chord symbols and fingering (skipped by pattern, on
drawn tests only), a score of several parts (the staff under a text is
found; the part it is written to has not been looked at on a real score), a
PDF whose text is outlines (it has no text and gets nothing), and any scan.

**How it is drawn (Verovio 6.4.1, measured by drawing it).**

- It stops reading a bar at the `<attributes>` holding `<multiple-rest>`:
  every direction after it in the bar was dropped, so nothing over a
  multi-bar rest was drawn, front matter's tempo included. The copy that is
  drawn gets the `<measure-style>` in an `<attributes>` of its own after the
  directions (`render.for_verovio`); the file is as it was.
- Words over a staff are slanted unless `font-style="normal"` is said. It is
  now said, on front matter's tempo word as well.
- A direction's words are drawn before its metronome mark whatever their
  order and with no space: "c. (note) = 34 (in 8)" came out "c.(in 8)(note)
  = 34". The drawn copy gives words before a mark a space and writes a mark
  with words after it out as words.
- A metronome mark is stacked apart from words, outermost: a mark under a
  line of words is drawn above it. A mark is therefore joined to the words
  directly over it into one direction (also where it opens with "c."). What
  is left: a mark that is *lower* on the page than another text of its bar
  can still be drawn above it.
- `<dashes>` are not drawn, and none are written: "rall. _ _ _" is "rall.".
- `<sound tempo>` is not written. "c. 34 (in 8)" is not a number to play at,
  and nothing here plays.

**LilyPond preview.** `musicxml2ly` writes the words as markup and the
metronome marks as `\tempo`. On the first real part its output stops at bar
154 of 353 with or without the texts (the file as it was before stops at
the same bar); the 107 texts in those bars are all there. (Found and mended:
"The preview that stopped at bar 154 of 353".)

**Edits.** A note edit leaves the bar's words where they are. A bar written
again does not repeat them (they are the place's, like a rehearsal letter).
Taking the second engine's bar used to drop them with the old notes; they
are now carried over, at the head of the bar. A deleted bar takes its words
with it. There is no operation to add, change or move a text, and the
viewer cannot hide them yet (`staff_text.without` is there for it). (Both
were added the same day; see the end of this file.)

### The instruments printed twice, and the title

The part's name was drawn twice on page 1: as the credit front matter wrote
and as the staff's label. `viewer.one_name` hides the label on the copy that
is drawn when the one part's name is the credit's text. The title: the page
sets it as artwork in a display font whose letters the PDF maps to private
code points, so two of ten letters have no character and it was read "0 %
sure" and offered. Two changes. The viewer falls back to the Library's title
when the file has none, as the centred credit, and gives it a row of its
own where the other credits are wide (`with_title`, `head_apart`). And the
upload's file name is a second witness for the spelling
(`front_read.in_name`): the read title has to be, letter for letter, 0.8 of
one run of the name's words, 0.1 clear of any other run, and not only an
instrument's name; a name in all small letters or all capitals says nothing
about case.

Measured before deciding whether to write it: on 120 engraved first pages
(sixty pieces, picture and photocopy) no title is read unsurely, so the rule
never fires there. Asked of every title anyway it rebuilt 118 of 120 from a
name holding it, 2 none, 0 wrong (4 lost the stop in "No. 2" until the name
was cut as typed and not rebuilt from its words). Every title against every
*other* piece's name: 0 answers of 7,080. Ten real first pages against each
other's names: 0 of 90; the nine fleet names are all lower case and say
nothing; the first real part's was right. One real firing is not a
measurement, so it is the doubt's first suggestion and not a write.

## Marks from the page's own drawing (2026-12-02)

The owner proofread a real six-page percussion part (born digital, about
350 bars) and left 202 remarks. The notes were not the bulk of them. This is
about the classes of remark that are *signs round the notes*, where each is
lost, and what was done for a page that is drawn rather than scanned.
Modules `vector.py`, `places.py`, `drawn.py`; one hook,
`two_engines.drawn_as_printed`; a counter, `tools/marks.py`.

### Where each class is lost

| class | what the page prints | what the file had | lost in |
|---|---|---|---|
| rehearsal marks (14 missing, 6 in the wrong bar) | 30 boxed marks, A to Z and AA to DD | 18, 11 of them on the right bar | here: `marks.py` finds the boxes (the first engine has no class for one) and `retype._place_marks` gives each a bar by counting barlines in the picture; a multi-bar rest's end strokes count as barlines |
| hairpins (about 17) | 51, 2 of them over a line end, one of those over three lines | 44 | the first engine: its detector boxes a closed hairpin and not the open piece that carries one on to the next line; one diminuendo written as a crescendo |
| noteheads (10) | one character for a cross (1,257 times), one for a hollow diamond (7), a circle with a cross | 43 crosses ordinary; diamonds ordinary | the first engine: one class for a black head of any shape. `noteheads.as_printed` then reads each head alone and wants a second witness on the line |
| fermatas (5) | 8 | 1 | the first engine's *file*: its detector boxed all 8 at 0.99; the file keeps one only over a note, and 7 are over rests |
| double barlines | 52 | 45 right, 4 as a final barline, 2 plain | the first engine: read as `barLine_final`, or as single |
| repeats (2 "should not repeat") | a percussion clef at the head of a line | `<repeat direction="forward">` | the first engine: a `barLine_repeat_start` it was 0.05 and 0.06 sure of, written anyway |
| the four-bar repeat sign | `////` with a 4 over it | one bar, and a `two-bar-repeat` doubt | the first engine: no class for it (`multiRpt`); listed, never expanded |
| tuplets (4 bars) | 3, 5 and 6 over beamed groups | triplets of the wrong value, or one head short | the first engine's sequence: a head missing or a value wrong. The figure and its number *are* read (each of the 36 tuplet digits the page draws has a detector figure; `tupletnum` read the same number over 33 and none over 3, never a wrong one); no number repairs a missing head. The one bar the rebuild can lay out is already a `rhythm-as-printed` offer |
| time signatures (about 4), "28 bars in a mix of metres" | changes on a one-line staff | bars merged or missing | the first engine, on one-line staves: the bars themselves are missing, so there is nowhere to put the signature (the one-line work, not this) |
| accents and articulations | | 518 accents, 52 strong accents in the file | not lost: no remark class once the bars are right |
| rolls (11 "missing roll") | strokes on a stem of a one-line staff | none | one-line staves (not this) |

### What a drawn page is, and how many there are

`vector.read` asks PyMuPDF for a page's characters (`rawdict`) and its
drawings, scaled to the picture the first engine read. A page is *drawn*
when no picture covers more than a fifth of it and it holds at least 40
things; `registered` then wants nine in ten of its characters' pen places
to stand on ink in that picture.

- Of the fleet's ten real PDFs **two are drawn** (both from one notation
  program) and eight are pictures, two of those with a few characters of
  somebody's OCR under them. Most real input is a scan: it gets the
  letters' places and the fermata doubt below, and nothing else here.
- The engraved benchmarks (`truth.pdf`, LilyPond) are drawn too, so the
  clean runs of `percussion.py` and `roundtrip.py` do go through the code.

**No table of fonts.** The first plan was a table from character code to
sign. On the drawn part 21 of 38 music characters arrive with private-use
codes: the PDF was printed again by a browser, which renumbers them. So a
character is what the first engine's detector calls it *where it stands*
(`vector.glyph_classes`): each glyph votes for the class of the smallest
detector box its pen is in, and a character with three votes, four in five
alike, has that class and the middle offsets of those boxes. The detector
is then the witness for *what* a character is, and the drawing for *where
every one of them is*, including the ones the detector missed.

**Where a bar is** (`places.py`): the reading's bar boxes, each given the
file's bar by which bar's signs stand in it. One bar in five on this part
has no box (the reader wrote it from barlines); those run between their
barlines. Bars known: 35 of 54 on page 1 before that, 99 % of the part
after.

Two things got in the way and are fixed in the code: filled shapes (beams)
arrive as outlines, and their edges are not strokes (152 "slanted lines"
on one page were beams); and a hairpin's two lines miss their point by a
tenth of a point, so gaps under half a point count as none.

### What is written, class by class

Everything is a doubt, resolved where written (`written-as-printed`,
`rehearsal-marks`, `noteheads-as-printed`), open where it is not.

**Rehearsal marks** (`place_rehearsal_marks`). An outlined box with one to
three letters or digits in it, over a staff; the bar is the one that
starts under it (within two staff spaces), or the first of the line when
the box stands in the line's first ten spaces. The file's own marks are
taken out on a page where the drawn ones are placed, so a mark is moved,
not doubled. All marks of a page are refused if two would share a bar or
come out of order. On the part: 30 drawn, **27 placed**, 3 refused (E, F,
AA: each stands over bars the file merged or lacks, and says so).

*Rejected:* the first-bar rule without the ten-space limit accepted E and
AA over a merged bar.

**Hairpins** (`write_hairpins`). Two lines from one point, or two lines
that open (a continuation); pieces are joined across a line end when one
ends open at the right margin and the next starts open at the left. The
file's hairpins on a drawn page are *replaced* by the drawn ones, and only
where the detector's own hairpin boxes lie on the drawn pieces (four in
five): a program that draws hairpins some other way keeps the file's. An
end is placed among the bar's signs by its x; an end past the last known
bar of its line goes to the nearest bar and the doubt says so. On the
part: 54 pieces, 51 hairpins, **48 written** where the file had 44; the 3
not written lie under lines the file has no bars for. The eight bars of
the long crescendo the owner marked "no crescendo" are right.

**Noteheads** (`write_heads`). One character is one head. Its shape is
read off all its glyphs together (`noteheads.shape`, and `diamond`: no ink
in the corners of the box, 0.00 for each of the seven hollow diamonds,
0.17 at least for a half note's head), and named when four in five of at
least three agree. Only black-valued notes whose head the reader boxed
are touched. On the part: **11 bars changed** (43 crosses that were
ordinary, 7 hollow diamonds), 234 bars' heads settled, which removes the
`notehead-differs` doubts in them. The circle with a cross in it (a
tam-tam) is no shape this names and is left.

**Fermatas** (`fermatas`). A character voted `fermata` is written on the
note or rest it stands over, where the bar has none. On the part: 8
drawn, 1 in the file, **6 written** (all five the owner marked), 1 open
doubt where the signs and the notes could not be paired (a half rest
among notes). On a scan the detector's box alone is an open
`detections-differ` doubt and nothing is written, and the box has to be
0.9 sure (`sure_of`): the detector also calls the count over a multi-bar
rest a fermata.

| fermata boxes | 0.9 and more | 0.5 to 0.9 |
|---|---|---|
| the engraved pieces, clean | 20, the 20 printed | 2 (0.69: the 2 over a rest; 0.51: not looked at) |
| the same photocopied | 20, the 20 printed | 0 (two at 0.36, 0.39) |
| eight real parts | 3 (0.98 to 1.0) | 6 (0.56 to 0.84): rest counts and the ends of ties, looked at one by one |

The engraved files had all 20 already (they are over notes), so the doubt
says nothing there. On the eight real parts it is said once: a fermata
over a double barline on a photocopy, and it is there.

**Double barlines** (`write_barlines`). Two thin upright lines of one
thickness and height, half a point to five points apart; believed where
the detector's `barLine_double` boxes lie on the pairs. On the part: 52
pairs, **6 written** (4 the file had as final barlines, 2 as plain).

**A clef read as a repeat** (`clefs_read_as_repeats`). The reading's
opening repeat is a sighting below 0.5, a character voted a clef stands at
the head of the bar, and the page draws no thick upright line there: the
repeat is taken out. On the part: **2 of 2**. *Not* from faintness alone,
so not on a scan: of 48 repeats in the engraved files, one clean and two
photocopied were seen below 0.5, and the key has all three.

### Rehearsal letters on a scan, by the same places

The drawing gave an answer key for a question about scans: is the bar
under the box a better place for a letter than a count of barlines? The
part's own pictures were read as a scan is (`marks.find_marks` above each
line of the first engine's picture, `marks.tidy_sequence` over the piece,
nothing of the drawing used) and each letter given `bar_under`, with the
drawn marks as the truth:

| | letters in the file | on the drawn bar | on another |
|---|---|---|---|
| counted (`marks.measure_of`, `retype._place_marks`) | 18 | 11 | 7 |
| by place (`drawn.place_letters`) | 23 | 23 | 0 |

(30 are drawn. The box finder misses I and M and `tidy_sequence` stops at
Z, so AA to DD are not read; E and F are over bars the file lacks and are
refused, and taken off the bars counting had put them on.)

On two real parts of the fleet, by eye beside the scan: all 18 letters
counting had placed are on the same bar by place, and 7 it had refused
("in a system whose bars could not be lined up") have one. Four of those
are over the multi-bar rests of the timpani part's system 6. Each is put
on the rest under its box, which is the right bar of the *file* whatever
its number: the rule that a letter may only go where its bar is known was
written for a count into a system, and a count cannot be made into a
system whose rests came out wrong; a place can. The fifth letter of that
line, B, stands where the file lacks a bar and is refused.

So on a scan, for one part of one staff, `place_letters` moves a letter
to the bar under its box, puts in one counting refused, leaves a letter
it did not find where it is, and changes nothing if the letters would not
then ascend through the piece. A resolved `rehearsal-marks` doubt per
page says which were moved from where; an earlier open doubt that letters
were left out is resolved where every letter it names is now in the file
or named in a new one.

*Rejected:* checking the order page by page. Page 5's letters were all
refused because Y and Z, still on the wrong bars of page 6, came before
them; the check is over the piece.

Not done: the same on a score (the letter is over the top staff of a
system and belongs to every part), and letters past Z.

### What it measured

`tools/marks.py` counts the signs round the notes bar by bar against a key
(bars lined up as `notes.compare` lines them up): in the key, in the file,
in the same bar of both. Nothing counted them before: `percussion.py` and
`feedback score` count notes, heads and rolls.

**The owner's part** (`feedback score`, 251 proofread staff-bars): notes
1,374 of 1,374 and bars 251 of 251 before and after; no wrong bar lost its
only doubt. The 12 `notehead-differs` doubts are gone (their bars' heads
are settled by the drawing) and 11 `noteheads-as-printed` records stand in
their place. Between the two readings (`marks.py --between`, which is
agreement, not accuracy): hairpins 44 -> 48, fermatas 1 -> 7, rehearsal
marks 18 -> 27 with 11 left where they were, heads other than ordinary
1,045 -> 1,095, double barlines +2 and 4 changed from final, repeats
2 -> 0. Accents, dynamics, graces, ties, rolls, times, tuplets: the same.

**The engraved percussion pieces** (`work/dev45-rr5`, my copy; 44 pieces,
one fails in the tool before and after):

| clean | key | file before | same bar before | file after | same bar after |
|---|---|---|---|---|---|
| hairpin | 77 | 70 | 56 | 72 | 61 |
| head (not ordinary) | 1,614 | 1,383 | 1,369 | 1,440 | 1,427 |
| fermata | 20 | 20 | 20 | 20 | 20 |
| barline (not plain) | 95 | 103 | 66 | 104 | 67 |
| repeat | 65 | 66 | 60 | 66 | 60 |
| rehearsal | 13 | 1 | 0 | 1 | 0 |

Notes exact 17,361 of 18,357 and bars 2,115 of 2,508, the same before and
after, piece by piece. Heads of the notes counted right: 219 not as the
key before, 161 after (`x>normal` 69 -> 12, `normal>x` 1 -> 0; the keys'
98 back slashes, 31 diamonds and 20 triangles are as they were, and why
the diamonds were not named was not looked into). LilyPond's
rehearsal marks have no box round them, so no mark was placed; one double
barline was written and it is the key's. The first run of this raised two
fermata doubts on these pages, in pieces whose keys have no fermata; the
one looked at is the 2 over a two-bar rest. That is where the 0.9 comes
from, and at 0.9 there is none.

Photocopied, the pages are pictures and only the scan's two things can
happen: no letter was placed and no fermata doubt raised. Notes exact
17,394 before and after, heads and every count of `marks.py` the same.
43 of the 44 files hold the baseline's notes bar for bar. The 44th is a
bar short (2,105 bars exact against 2,106: a `bar-put-in` that no longer
fires) and is, note for note and doubt for doubt, the file the branch's
base code writes without any of this: the baseline was made before the
branch point.

**`roundtrip.py --two`**, my copy of the cached readings: clean 4,827 of
4,831 exact and 1,132 of 1,136 bars; photocopy 4,824 and 1,129: the
figures before. The 32 files hold the same notes as the 32 before, staff
for staff and bar for bar, and the same signs and the same doubts by kind.

**The fleet's eight cases** against `fleet/out/transcribe/pi-final3`, staff
by staff and bar by bar: every staff-bar holds the same notes in all eight
(112, 85, 102, 68, 375, 103, 1,026 and 960 of them). What differs, apart
from the front-matter doubts that came in between the two runs:

- the drawn drum-kit part: 10 heads (9 hollow diamonds, 1 cross), three
  `notehead-differs` doubts answered;
- a photocopied part: one open fermata doubt (true);
- two parts with boxed letters: 9 -> 11 and 9 -> 14 letters, the 9 where
  they were; the three open "left out" doubts are closed and one new one
  stands, for the one letter with no bar.

The other four hold no change at all, and no letter was found on a page
that has none.

### Looked at beside the scan

Rendered with Verovio (`tools/verovio_pages.py`) and set beside the page:

- the long crescendo over three lines starts and stops where it is drawn,
  and a diminuendo broken over a line end runs on to its `p`;
- K and L stand on their bars, and L's bar no longer opens a repeat;
- the fermatas are over the rests they are printed over;
- the hollow diamonds (an open hi-hat on the last sixteenth) are diamonds,
  with their staccato;
- the 40 heads of the tambourine line the file had as ordinary are
  crosses on the page.

On the fleet's drawn drum-kit part the nine hollow diamonds and the one
cross written are on the page as such. The one fermata doubt on real
paper (a photocopy) is a fermata over a double barline, and it is there.

What the looking showed that no figure did: the doubts named bars by a
number that went stale when `rest_counts` lengthened a rest after them
(the hook was moved after it), and the detector's "fermata" at 0.69 on an
engraved page is the 2 over a two-bar rest (the 0.9 above).

### Left, and why

- **Tuplets.** See the table: the number is not what is missing. The one
  bar of this part the rebuild can lay out is a `MARKED` offer, and its
  drawn digits could have been the witness to write it. The same rule
  from numbers read off the picture was 14 better, 1 worse on the tuning
  pieces and 0 better, 1 worse held out, and the picture's numbers were
  not wrong here (33 of 36 the same, 3 unread). Left an offer.
- **The four-bar repeat sign, time signatures on merged bars, rolls on a
  one-line staff, E, F and AA:** each waits on bars the file lacks.
- **Double barlines the file invents.** The engraved files hold 35
  double barlines where the keys have 12 (`barLine_double` on a plain
  line; one piece has 6 and its key none). A drawn page could take them
  out as it takes out a repeat. Not done: that needs every real double
  barline of a page to be found in its drawing, and the pair finder has
  been checked on two programs' drawings only. On the engraved pages it
  wrote one barline, the key's; elsewhere the pairs the detector's boxes
  confirmed were already double barlines in the file.
- **A double barline after a multi-bar rest.** `rest_counts` makes one
  bar of rest into N by adding bars after it, and a right barline the
  first engine wrote stays on the first of them. The drawing is read
  after it, so the six written here are on the last bar; the ones the
  file already had are where they were (another piece of work owns that
  file).

## One-line staves on a real part (2026-12-01)

The first part a person proofread (born digital, six pages, a percussionist's
part with six instruments; which piece is in `tests.md`) came back with the
remark that its one-line staves were wrong, or at the end missing. The file
held 353 measures and the page prints 410.

**Why the one-line path of 2026-11-14 never fired.** `detect.single.find`
accepts a page only when it has *no* five-line staff. This part is mixed: it
changes between five lines and one between systems and inside a system (the
middle line runs on alone and the other four stop). Thirteen stretches on
four of the six pages; `find` said "8 staves, 0 lines" on page 2 and
"8 staves, 2 lines, not a one-line page" on page 6. Copisteria read the
stretches as nothing, or as five lines with every note on B4, and whole
lines went missing with their bars.

**Finding a stretch** (`single.stretches`). For each wide thin line: how many
of the four places a space and two spaces above and below it carry thin
level ink. Two or more for a space and a half is staff; the rest is a
candidate if it is at least 6 spaces long and the line is the middle line of
a staff (by the comb of the page's staves) or belongs to none. What it took,
in the order it went wrong:

- The line fitted through the median slope of its fragments tilted on a line
  broken by stems: the slope is now the widest fragment's.
- Ledger lines gave line 2 of a staff four "neighbours": the comb decides
  which line is the middle one, not the count.
- A run of 32nds under slanted beams cut every staff line to pieces shorter
  than a ledger line and the middle line came out as a stretch 7 spaces
  long. Veto: any ink along 60% of a 6-space window at two neighbour rows.
- Everything above passed on **310** lone lines over 1,032 cached pages
  (engraved percussion tuning and four held-out sets, the generated cases,
  repeats, four hundreds of real piano systems, the lab, the fleet): pedal
  and octave lines, first-ending brackets, a system's edge at the top of a
  cropped image. Alignment with the staves, a count of crossings and the
  other guards tried did not separate them. **A percussion clef on the line
  does**: its two thick bars, a space each way, at or before the stretch.
  With it: 0 false on the 1,032 pages, 13 of 13 on the part. `find`'s
  one-line pages on the same caches unchanged (4 / 0 / 4 / 14 / 16).
- Every page of the nine fleet PDFs (79 pages): 0 one-line pages, 0
  stretches. So the part above is the only real paper with a one-line staff
  that has been read, and it is the paper the rule was tuned on. Nothing
  here is a held-out real-paper figure.

**Drawing** (`render.staff_round_single_lines`, `whole_pages=False` for the
staff finder). Four lines at one and two of the page's own staff spaces
along each stretch.

- Lines alone: the last two lines of page 6 came back as 3 bars of 5 and 2
  of 3. A one-line barline is printed a space each way, half a barline once
  the lines are drawn. Strokes through the line no wider than 0.3 space are
  drawn on to the outer lines: 5 of 5 and 3 of 3, page 1 line 10 6 → 7. It
  cost one bar elsewhere: page 2 line 6, 6 bars read without, 5 with (a
  barline detected at 0.22). The clef's bars are as tall and three times as
  thick; drawn taller they read as a heavy double bar, so they are not.
- The count over a multi-bar rest stands with its foot where the top drawn
  line goes. Struck through, a 2 and a 3 were read by nothing and one came
  back as a 3/4. The two upper lines are not drawn across it
  (`_over_a_long_rest`), and `rest_counts` reads the count on a stretch from
  the page as printed, a space lower: page 6's 2, 3, 2 written, 11 bars.
- The staff finder (`_page_evidence`) sees the drawn page too
  (`transcribe._StretchesDrawn`): 8 → 11 systems on page 2 and 8 → 10 on
  page 6, so those pages' printed bar numbers are used again.

**Which bars** (`one_line.stretch_bars`, `write`). By where the first
engine's own boxes for the bar's notes and rests are; a bar with no box is
as its neighbour on its line; a multi-bar rest is all its measures. Written
per staff: percussion clef and `<staff-lines>1` at the stretch's first bar,
the clef and five lines back at the bar after. A page whose reading does not
line up gets an open `one-line-staff` doubt and stays on five lines.

**Drawing changes bars nowhere near it.** On pages 2 and 6 Copisteria picks
another inference scale for the drawn page (2720 and 2688 → 2656); on page 4
the scale is the same and a bar still changed. Eleven five-line bars on the
four pages read differently: 5 better (a bar that now adds up, an empty bar
written as a rest, a 4/4 + 2/4 the plain page ran together, two crosses), 6
worse (two triplets invented, a first note dropped, a rest dropped, a cross
lost, a sextuplet half undone), and 5 of the 6 were bars the proofreader
had marked right. So the pages are read a third time, as printed, and a bar
not on a stretch is that reading's (`one_line.keep_as_printed`,
`two_engines.five_lines_as_printed`): same place on the page, the same
clef, key and time in force, and no other bar of the file overlapping it
(without that last guard a bar the drawn page had as two got its end
twice). Three things found doing it:

- The two joined files state durations in different divisions (240 and 24):
  the first version compared them and did nothing at all, silently.
- The later checks hold a bar against the *drawn* page's detections. The
  notehead rule then missed crosses in the taken bars (858 → 853 of the
  printed heads); it is run on the plain reading first, with Audiveris as
  its witness, and its records travel with the bar: 863 of 863.
- `page_file` takes the newest reading of a page in a folder. A work folder
  copied without its file times read page 6 from the plain file's
  detections under the drawn file's bars. The plain reading has its own
  folder (`plain/`), as the second reading has (`again/`).

It costs a third pass of the first engine over a piece with stretches, and
nothing otherwise. Of the five bars drawing had made better, the taking
keeps four (the rest bar, the split 4/4 + 2/4, which the guard leaves as
drawn, and the two crosses, which the notehead rule finds either way) and
gives back one bar that adds up.

**No key under a percussion clef** (`one_line.no_key_when_unpitched`). Seven
of the part's remarks were two flats on untuned lines, carried from the
glockenspiel's line before. Where the file changes to a percussion clef
with a key in force and every note under the clef is unpitched, key 0 is
stated there, and the old key again where a pitched clef returns without
one. A resolved `written-as-printed`. Fires on none of the eight fleet
files and changed no benchmark file.

**The part, before and after** (printed measures counted by hand):

| page | printed | before | after |
|---|---|---|---|
| 1 | 65 | 62 | 65 |
| 2 | 79 | 49 | 78 |
| 3 | 62 | 62 | 62 |
| 4 | 57 | 53 | 57 |
| 5 | 78 | 72 | 72 |
| 6 | 69 | 55 | 69 |
| all | 410 | 353 | 403 |

(Merged with the staff text on 2026-12-02, all 160 texts of the part are at a
bar: the eight over the last two lines had no staff until `staff_text_of` was
given the page with its stretches drawn.)

The seven missing: one on page 2 line 6 (the one-line system at bar 102,
5 of 6; a `missing-bars` doubt names the line), six on page 5, which has no
one-line staff (two 2-bar rests and a repeat sign the first engine has no
sign for; `rest-count-unread` and `missing-bars` name lines 2, 3, 7, 10).

Against the proofreader's marks (251 bars marked right, 91 wrong; the key is
the reading as sent with the wrong bars left wrong):

| | before | after |
|---|---|---|
| notes right in the right-marked bars | 1,374 of 1,374 | 1,373 of 1,374 |
| bars right | 251 of 251 | 249 of 251 |
| printed heads other than normal, right | n/a | 863 of 863 |
| wrong-marked bars changed | n/a | 14 of 91 |

Both bars no longer "right" are bars on one line that the key spells B4 on
five lines (it is the old reading) and the file now has on E4 of one line,
as the page prints. One more right-marked bar differs from the key: an empty
bar now holds its bar's rest. The 14 wrong-marked bars: 12 are the bars on
one line (tam-tam, bass drum), now on one line; 2 gained the cross the page
prints. Looked at beside the scan, pages 2 and 6: the last two lines of the
piece (nine bars, tam-tam roll, the tied whole note, the 2-bar rest) are
there and as printed; the bass drum's nine whole notes are nine bars where
the old file had five bars holding eleven notes.

**Still wrong, and it needs the first engine.** The tambourine's 27 bars
on page 2 (crosses on the line, grace notes, a time signature in nearly
every bar: 4/8, 3/8, 3/16, 2/8) are all but one in the file and on the
line, and their insides are poor: the heads are written normal (no second
witness has a cross there; each is a `notehead-differs` offer), 3/16 is
never read and a 3/8 came back as 3/4, and several bars carry a stray
whole-bar rest. The same bars were one bar of 26 notes before. Rolls on
these staves: the stroke count is as before (0 of 2 in the marked bars).
Verovio draws five lines for the whole staff whatever `<staff-details>`
says mid-piece; the server's drawing takes the four lines off itself (next
section).

**Rejected.** Lines without the barlines drawn tall; drawing through the
rest counts; any guard but the clef; taking the drawn reading whole; the
plain bar by position alone (the doubled bar end); comparing divisions.

## Staves that change to one line, as the server draws them (2026-12-02)

The file says `<staff-lines>1` at the bar where a part goes on one line and
`5` where it comes back. LilyPond draws that; Verovio 6.4.1 does not. Tried:
a later `<staff-details>` in MusicXML (the converter reads the first and drops
the rest; its own MEI holds one `lines=`), and in MEI a later `<scoreDef>`
with `<staffDef lines="1">` at a system break, the same inside a system, and a
bare `<staffDef>` in the section ("Unsupported"). Five lines in every bar each
time. The number of lines is the part's first, for the whole drawing.

So `render.five_for_one` gives Verovio a copy on five lines throughout, the
notes of the one-line bars on the middle line, and `render.off_the_page` takes
four lines off those bars in the picture and cuts their barlines to a space
each way. In the copy only:

- A note on a line alone is E4, which on five lines is the bottom line: it is
  moved four steps up. Without that the heads stood two spaces under the line
  that is left.
- A whole rest is told to hang from B4. Verovio hangs it from the fourth
  line, which is one of those taken off. Half rests and shorter already sit
  round the middle line.
- The clef said again at such a change (percussion after percussion) is not
  drawn: the page prints none, and Verovio put one before the barline.
- The staff keeps `data-span`, where its five lines were, and
  `viewer.page_boxes` reads it, so a bar is as high as it was. A marking is
  anchored in staff heights; with the height 0 every marking on those bars
  would have moved.

The editor asks the picture for the staff's lines and the server for the top
line's pitch (`edits.model`, which counted a one-line staff rightly already):
on five drawn lines a tap on the top line was written as E4. On one it is
right; tapped on the line in a one-line bar, it wrote E4 there.

Looked at in Chrome and Edge beside pages 2 and 6 of the part: all five
stretches, four that start or end inside a line. The short double barline
before five lines return is printed as it is drawn. Not changed, and not as
the page: a stem or an accent on a one-line note is where the file or Verovio
puts it (the page has every accent above), and a rest of two or three bars is
drawn with the old signs where the page has a bar with a number. Only one line
is handled; a change to two or three lines is drawn on five, as before.

## What stands over a multi-bar rest, checked again (2026-12-02)

A letter over the first bar of a multi-bar rest was reported as not drawn. It
is drawn: the drawing it was missing from was made by `tools/verovio_pages.py`,
which hands Verovio the file as it is. The server's drawing goes through
`render.for_verovio`, which says the rest after the bar's directions.
Counted on the part with 30 letters and 176 texts, through the viewer's own
routes: every letter, text, dynamic and hairpin of the file (371 things) is on
a page, at each of the three page sizes; a test holds letters, words, tempos,
dynamics and a segno to that.

One thing beside it was wrong. Verovio sets each text down as far as it will
go, so at the second movement "Grave", printed on top of four lines, fell past
them and stood beside the rest's figure. A text that stands on others is given
spaces that do not show until it is half as wide as the lowest
(`render.in_order`). Widths are estimated (a table of letters). All of the
lowest one's width, and six tenths, lifted the next bar's "l.v" over the pile.

A metronome mark was stacked outside every other text, which the section on
words beside the staff lists as left. Five bars of the same part had it
("Allegro" under "Con Fuoco (note) = 130"; a movement's mark over the
movement's own heading). Where other words stand over a mark at the same place
of the bar, grace notes counted as no distance, the mark is now written out as
words on the drawn copy, so all of them stack in the file's order. Two
of the five were held against the heights of the words in the PDF: in order,
except that a movement's tempo word, put in by front matter, stands over
"Meditative." where the page has it under.

## Editing the words beside the staff, letters and fermatas (2026-12-02)

`text` and `fermata` are operations like the others (`edits.py`), undone the
same way. What was decided, none of it measured: a text is one line, so a
person types "Allegro 1/4 = 120" and `texts` makes the metronome mark; it is
named by its place among the bar's texts; a moved one goes to the head of the
other bar; a new one goes outside the ones that are there and under a
movement's heading.

Found beside it: a preview after an edit that selects no note (a time
signature, a bar taken out, now a text) drew page 1 whatever page the bar was
on. It shows the page of the last edit's bar.

A letter over a four-bar rest moved one bar on was on no page: the bars inside
a multi-bar rest are not drawn, so nothing that stands in them was either. The
drawn copy breaks such a rest at a bar that has something over or under it and
round a bar with a fermata (`render.broken_rests`), as a page is engraved. The
file's `<multiple-rest>` is as it was. A bar that is inside such a rest and has
nothing in it still cannot be tapped in the editor.

## Every kind of doubt has a sentence (2026-12-02)

Four kinds were shown as "Something to check.": `front-matter`,
`rest-count-unread`, `rest-count-differs` and `roll-not-written`. The app's own
test compared its sentences with a list kept by hand beside them, so it passed.
`tests/test_doubt_kinds.py` now reads the kinds out of the source (every
`Doubt(...)` and every dict with a "kind" and a "detail", the name followed to
its constant; a kind it cannot follow fails the test) and holds them against
`tests/doubt_kinds.json`; the app's test holds its sentences against the same
file. A new kind needs a line in each.

`written-as-printed` had come to cover thirteen different changes under one
sentence that named some of them. The row now says which change it was, from
the doubt's `resolved`. A rest whose printed length the file does not have is
in the review order's first group with the missing bars: every bar after it has
the wrong number. That is by what it means; no set measured for the order has
such a rest.

## The five tests the image skipped (2026-12-02)

1,349 passed and 5 skipped in the Docker image. All five are in
`tests/test_front_read.py` and asked for `arial.ttf`, which no image has. They
draw with the font Pillow carries now (`ImageFont.load_default(size)`), so they
run anywhere and draw the same everywhere; one had its words placed again for
the narrower letters. `docker/smoke.sh` fails when any test is skipped, and
prints why it was. Checked here in a copy that holds only what the Dockerfile
copies in; the image itself was not built.

## The preview that stopped at bar 154 of 353 (2026-12-02)

The file opened a repeat at bar 76 and another at bar 155 and closed neither
(today's reading of the same part holds one; another it read was
taken out, `drawn.REPEAT_NOT_DRAWN`). `musicxml2ly` 2.24.4
(`group_repeats`) puts everything from an open sign to the end in a repeat less
its last element; with two open signs the last element is the repeat made of
the second, so all from bar 155 went, and no log says so. One open sign loses
only the last thing in the part.

`engrave.close_repeats` takes a repeat or an ending that is opened and never
closed out of the copy the converter is given, keeps the line, and says so in
the preview's warnings. The MusicXML keeps the sign: it is what was read. All
353 bars are on the paper now, and the last page was looked at.

The score counts its own bars as well (an engraver that writes the number in
the log, `Engraved.bars`), and the preview says first if more than two bars, or
2 %, are not on the paper. Thirteen files of `fleet/out` were engraved: where
the barline grid is right the count is the file's exactly (402, 102, 54); where
it is off there are more, up to 189 for 119, never fewer. So this sees music
that was dropped and not a grid that is off, which the failed bar checks see.
Left: an older reading of the same part has 24 failed bar checks and lines
running off the paper; today's has 3, at bars 88 to 90.

## A turn onto a page full of markings (2026-12-02)

The page after the next one is made in the same task as a turn, and its
markings with it: twenty pen strokes are twenty outlines worked out and twenty
paths put in the page before the turned one is shown. They are now put in after
the turn has been shown (`PageLayer`, `marked`), and at once if the page is
turned to first.

`app/tools/turn-latency.mjs` with its strokes changed to twenty a page on a
generated part of five pages, four turns on and four back, in Edge, the two
builds taken alternately; 24 turns a run, milliseconds. The PC was busy with
other work the whole time, so the worst figures are worth little.

| slowed | before: to the first frame, median / worst | after | before: to the next paint, median / worst | after |
|---|---|---|---|---|
| x4, three runs and two | 20 / 36, 20 / 34, 19 / 49 | 11 / 27, 11 / 32 | 32 / 56, 32 / 56, 40 / 64 | 24 / 48, 24 / 40 |
| x6, two runs each | 32 / 96, 45 / 1103 | 27 / 387, 26 / 449 | 48 / 112, 56 / 1128 | 40 / 400, 48 / 464 |

The app's part of a turn is nearly halved at four times, and at four times no
turn is near 100 ms. **At six times the worst turn is still over it**, and the
markings are not why: drawing a page's picture into its canvas the first time
took about 400 ms there (22 to 31 unslowed, 2 when it is drawn again), and a
key pressed while it runs waits for it. It is one call into the browser and
cannot be cut up from here. What is left to try is handing it a bitmap the
server made. The 120 and 168 ms measured on 2026-11-30 were not seen again at
four times, before or after, on the script as it was.

## Lines to play from (2026-12-02)

The viewer kept every line break of the page read (`breaksSmartSb` 0, which
the review screen needs to stand beside the scan). A printed line too wide for
the sheet then left its last bar alone, stretched, on the next. The owner's
403-bar part, systems holding one bar, by how full a line must be for its
printed break to be kept:

| threshold | page | large | wide |
|---|---|---|---|
| 0 (before) | 10 of 81, 9 pages | 11 of 104, 16 pages | 10 of 81, 21 pages |
| 0.4 | 1 of 70, 8 | 8 of 100, 15 | 1 of 70, 19 |
| **0.6** | 1 of 68, 8 | 8 of 96, 14 | 1 of 68, 19 |
| 0.8 | 1 of 66, 8 | 7 of 95, 14 | 1 of 66, 19 |

0.6 is used in the viewer only (`viewer.LINES`). One part was measured.

## Dynamics (2026-12-02)

A real part (born-digital, six pages, 132 dynamics) came back with a `p` in
bar 1 that is not printed, an `mf` that ends a crescendo drawn in the bar
after it, and others a note late. `dynamics.py` puts them right;
`tools/dynamics.py` counts them against a key: right (bar, beat and mark),
wrong beat, wrong mark, wrong bar, missing, invented. The counts of marks
made before looked at the bar only, and could not see any of this.

**Where they went wrong.** In the first engine's own file, before anything
here touches it. Not in the rests written out, and not in our chain. Its
detector boxes dynamics well; its writer places them by two fixed rules:

1. *The nearest staff.* Where the lines of a page are close and a low note,
   an accent or a word hangs under the staff, the nearest staff is the next
   line. The dynamic is written over a bar there, five to seven bars late in
   a photocopied march.
2. *In the bar, before the first note whose middle is right of the dynamic's
   middle (less half a staff space).* The real part lines every dynamic up by
   its left edge. An `mf` is wide, so its middle is a whole space right of its
   note and it is written at the next one, or, under the last note, after it,
   where a viewer draws it at the head of the next bar.

The invented ones are the detector's: twice the P of the word "Percussion",
once the `mp` inside a boxed sentence.

**What is done.**

- *Where the page lines its dynamics up* is learned from the piece: left edge
  or middle, and the shift, whichever makes the dynamics stand nearest their
  notes. It takes 12 dynamics, half of them within 0.4 of a space; with less,
  middles over each other is assumed and only a dynamic within half a space of
  its new note is moved.
- *Within a bar*, a dynamic goes to an **earlier** note that is clearly nearer
  (half a space). A hairpin's end that stood between goes along.
- *Between lines*, a dynamic read over a staff goes back under the one above
  where the piece prints them under their staff, every part has one staff, it
  hangs at most 7 spaces under, and it is in line with a note there. Where the
  bar it was read into has since come from the second engine and the dynamic
  is lost, it is put in.
- *On a drawn page only*: which characters are letters of dynamics is learned
  from the detector's boxes (no font table; a browser's reprint had moved them
  into private codes). Then one the page draws and the file lacks is put in,
  one it does not draw is taken out, one read as another is set right. Four in
  five of the detector's dynamics must agree with the drawing first. In a file
  of several parts none is put in or renamed.

Each changed page is one resolved `written-as-printed` doubt naming every
change. A dynamic drawn over no known bar is an open doubt.

**The real part**, all 132 looked at on the page (tuned on):

| | right | a note late | wrong mark | missing | invented |
|---|---|---|---|---|---|
| before | 112 | 18 | 1 | 1 | 3 |
| after | 132 | 0 | 0 | 0 | 0 |
| read as a scan (boxes only) | 129 | 1 | 1 | 1 | 3 |

The last line is the same part with its drawing kept from the code, and is
what the rule by position does alone: 17 of the 18. The 51 hairpins have all
102 ends where they were; notes 1,373 of 1,374, bars 249 of 251 and heads 863
of 863 against the proofreader's marks, as before.

**Engraved percussion.** 44 pieces of `dev45-rr5` (tuned on) and 38 of
`h4-new3` (not looked at until the rules were fixed):

| | key | right | beat | mark | bar | missing | invented |
|---|---|---|---|---|---|---|---|
| tuned, clean | 232 | 206 -> 209 | 8 -> 9 | 3 -> 2 | 6 -> 6 | 9 -> 6 | 15 -> 5 |
| tuned, photocopy | 232 | 205 -> 209 | 8 -> 6 | 5 -> 5 | 5 -> 5 | 9 -> 7 | 12 -> 10 |
| unseen, clean | 97 | 87 -> 88 | 4 -> 4 | 0 | 0 | 6 -> 5 | 14 -> 11 |
| unseen, photocopy | 97 | 87 -> 88 | 4 -> 4 | 1 -> 1 | 0 | 5 -> 4 | 8 -> 7 |

Small, because this engraver centres its dynamics, which is what the first
engine's rule expects. Nothing on the unseen set got worse; it changed two
pieces clean and one photocopied, so it is thin evidence. The one more on a
wrong beat on the tuned set was missing before. Most of what is left is in
bars whose notes are wrong, or a fault in the key (vibraphone-06).

**Real scans and parts** (the fleet; no key, so every change was looked at
beside the page): 28 dynamics moved or put in on four cases, all 28 in the bar
the page prints them in. 11 on the photocopied march (8 had stood over the
next line, a ninth was lost), 10 on another part, 5 on a drawn one, 2 on
three parts written by hand. In one bar of the march the beat could not be
told and is by proportion. Two further cases had nothing changed. The two
whose file is Audiveris's do not go through this.

**Generated music** (`tools/roundtrip.py --two`, 16 cases; not looked at until
the rules were fixed). Notes are as before: 4,827 of 4,831 clean, 4,824
photocopied, 46 and 74 bars flagged. Dynamics, of the three cases that have
any: the band score 67 -> 72 of 72 and 5 -> 0 invented, clean and
photocopied alike (five had been given to the part below); the other two
unchanged (8 of 8, and 7 of 8 with one on a wrong beat).

**Rejected.**
- *Moves to a later note.* One was made on real paper, in the handwritten
  part, and it was wrong. The engine's rule only errs late.
- *Moving wherever nearer when the alignment is not known.* An `sf` printed a
  space left of its note went to the rest before.
- *Learning the alignment from 6 dynamics, with a wider range of shifts.* It
  learned a wrong shift from 7.
- *Lifting to the line above by distance alone.* A smudge read as `f` went
  along. In line with a note is the guard.
- *The bar box instead of the bar the engine gave it.* A box that ran past its
  barline put an `f` a bar early.
- *The nearest staff for a dynamic only the drawing has.* Wrong for the same
  reason as the engine's.
- *Cutting letters into dynamics at a gap in the pen alone.* One program
  leaves 0.1 of the font's height inside `mp`: 206 right became 196.

**Left.** On a scan a wrong mark (`f` for `p`), an invented one and a missing
one cannot be seen from the boxes the file came from. Parts of two staves are
not lifted. The engine gives hairpins to the nearest staff by the same rule;
on scans that is not touched. The viewer says of three short hairpins
of the real part that their start is not before their end, and leaves them
out; it said so before, and the file's hairpins were not changed here. Where a bar lacks a
note the page prints, the file has a gap there; a dynamic written at the gap
is at its right beat and the viewer draws it at the next rest (one `sfz` of
the real part).

## The last bars: a drawn page counted from its own barlines (2026-12-02)

After the one-line work the same six-page part (born digital) came back with
403 of its 410 bars, a four-bar repeat sign written as one bar, and a page-2
passage of 27 bars on one line, a new time signature in nearly every bar,
whose insides were poor. The first engine read none of it and the second read
nothing there, so no comparison of readings could help. The PDF's drawing
holds all of it. Modules `ruled.py` and `drawn_bars.py`, hook
`two_engines.bars_as_drawn`.

### The witness

`ruled` lists each line's bars from the drawing alone: the stretches between
its barlines, a thick line on the middle of the staff under a number being
that many. That is still a belief about somebody's drawing, so it is held to
the bar numbers the page prints at the head of its lines, which are plain
text: from one number to the next there must be exactly the bars counted, and
only the lines where that holds are believed. Nothing that was recognised is
on either side of that sum.

| | lines | believed |
|---|---|---|
| the part | 61 | 61, 410 bars |
| the fleet's other drawn PDF (a drum-kit part) | 21 | 21 |
| engraved percussion, one staff (LilyPond's numbers) | most pieces | all their lines |
| engraved percussion, two staves | | none, and nothing is done |

Digits are learned from the detector's time-signature boxes, as characters
are everywhere in this half. A 1 is hardly ever sighted (the detector has no
class for 3/16 or 9/16), but the only lower number that ends in a 6 is 16, so
the character before that 6 is a 1; and a font whose learned digits all have
the digits' own codes has the others' too.

### What is written

Each printed bar is given the file's bar whose heads and rests stand in it.
Then, each a resolved `written-as-printed` with what was there before:

| | on the part |
|---|---|
| the count of a multi-bar rest the file held as one bar | 2 rests, 2 bars |
| a multi-bar rest the file had no bar for | 1 rest, 3 bars |
| two printed bars run into one, cut at the barline drawn | 1 |
| the time signatures drawn | 22 bars were in another metre, 19 of them on page 2; one printed again unchanged is in the file again (3) |
| a bar's notes at their printed values where the bar did not fill the metre drawn and those values do | 31 (25 of them on page 2) |
| a rest at the end of a bar that is not drawn, the bar too long by exactly it | counted in those 31 |
| a note drawn with a small head | grace notes, and its head has the shape of the big heads of its character |
| a repeat opened where no thick line is drawn | 1 |
| a sign that repeats the last N bars | marked with `<measure-repeat>` over as many bars as it is drawn over: the sign with a 4 stands over 4 bars, of which the file had 3 |

**Nothing is invented.** A printed bar with heads in it that no reading has a
bar for is an open `missing-bars` doubt naming its place. A head drawn in a
bar the file has and no reading holds is an open `head-not-read` doubt with
which head it is and, where only one value fills the bar, that value and its
beat; the bar then has a gap there (10 on the part: bars 37, 90, 91, 94, 99,
100, 218, 219, 258, 380). One of those is a whole bar's only note.

**The sign that repeats four bars** is not written out (the project lists
signs for two bars and more). The four bars are in the file, three empty, the
fourth still holding the first engine's copy of the bar it repeats: the
proofreader passed that bar, and taking the copy out cost it in the feedback
score (4 notes, 1 bar). The open `multi-bar-repeat` doubt offers writing the
four bars out. MusicXML's `<measure-repeat>` is what a notation program reads;
**Verovio has no sign for more than one bar** and draws three empty bars and a
one-bar sign, so the viewer does not show this one as printed.

### Order

Last of all, after the words beside the staff. Every step before it lines the
file's bars up with the first engine's tokens, and a bar put in has none. The
doubts (with the bars they name in words), the pages' spans, the movements and
the texts are moved along; the bars are added up again; and what earlier steps
said of missing bars, unread counts and time signatures on a page that now
holds everything it draws is marked answered. The server lines the file up
with the reading *afterwards*, to show a bar on its scan: a bar put in, and
the second half of one cut, carries `id="not-read-N"` and
`witness.printed_bars` steps over it.

### Figures

| page | printed | before | after |
|---|---|---|---|
| 1 | 65 | 65 | 65 |
| 2 | 79 | 78 | 79 |
| 3 | 62 | 62 | 62 |
| 4 | 57 | 57 | 57 |
| 5 | 78 | 72 | 78 |
| 6 | 69 | 69 | 69 |
| all | 410 | 403 | 410 |

The file's number is the page's at all 61 printed numbers. All 189 texts are
at their bar. Feedback score unchanged: 1,373 of 1,374 notes, 249 of 251
bars, 863 of 863 heads (the two bars are ones the page prints on one line and
the key has on five). Open doubts 280 -> 231; `bar-length` 17 -> 1,
`printed-signature` 31 -> 1.

Looked at beside the PDF, pages 1, 2 and 5: the one-line passage is the
page's bar for bar (metres, grace notes, crosses, accents) but for the five
heads listed there, two accents that stand on the grace note before the head
nobody read, and Verovio's five lines. Page 5 has its rests of 2, 8, 2 and 3.
Seen there and *not* touched: a treble clef drawn in the middle of the first
line reaches the file three bars late, so two bars of glockenspiel are
unpitched (a proofreader's "wrong" bar; a `key-change-late` names it).

**The engraved percussion set has a key** (39 pieces, clean; the hook run
alone over the finished readings): bars right 2,112 -> 2,119, bars missing
152 -> 146, notes 17,314 -> 17,316 of 18,303 read, rests right 1,594 ->
1,600, time signatures right 2,286 -> 2,292; no piece lost anything. It
changes 10 of the 39 pieces: rests of 2 bars put in (3), bars whose printed
values fill the metre. Its `head-not-read` doubts are right: in the 10 pieces
whose bars are numbered as the key's, 19 bars are said to draw more heads
than the file has, and in 19 the key has exactly the number drawn. In a
bar like that nothing else here knew that a note was missing.

Round trip, two engines: clean 4,827 of 4,831, photocopy 4,824, as before.
The drum-kit part: one bar, a small head the file counted as an eighth now a
grace note, and the bar adds up. A scan has no drawing and the hook returns
at once.

### Rejected

- **Believing the barlines without the numbers.** On an engraved two-staff
  piece every upright between the staves counts; the sum says no to all of
  them and nothing else would.
- **Finding barlines by height alone.** A stem can be exactly the staff high
  (left out by its thickness), the strokes that end a thick rest line are as
  high as a barline of a one-line staff, and a ledger line or the dashes
  after "rall." look like a piece of staff.
- **Taking the first engine's copy out of the four-bar sign**, above.
- **Inserting before the words are placed.** It saves moving the texts and
  breaks `tokens_by_bar` for every page with a bar put in.
- **Giving a head nobody read the note of its neighbours.** Right in the
  one-line passage, where every head is on the one line, and a guess
  everywhere else; its accent and shape would be a guess there too.
- **A slash on a grace note made here.** None is looked for, so none is
  written.

## Words off a scan (2026-12-02)

`staff_text.py` wrote the words beside the staff from a PDF's own text and
nothing from a picture. `scan_text.py` is the other half: the same words read
off the page the first engine read, with the same bars. What it may write is
decided by a list of words; the rest is offered.

### The answer keys

- **The first real part**, six pages, whose PDF carries its words (193 of
  them beside the staff): made into pictures four ways (clean at 300 dpi and
  `roundtrip.py`'s simulated scan, photocopy and phone), each read by the
  first engine, and scored against the PDF's own text put through the same
  bars. It is the part everything was tuned on.
- **Engraved pages** (`tools/stafftext.py`): the roundtrip music with words at
  known bars from a seed, set by LilyPond and by Verovio in five fonts. The
  line-up is scored too: which bar a text is in is held against where it was
  put. Seed 1 was looked at while building; seed 7 was held out, found three
  faults, and is spent; seed 11 was held out, found one, and is spent; seed 23
  was run once, with the code as it is.
- **Engraved percussion people wrote** (the 44 tuning pieces and the 97
  held-out ones), words only, not bars.
- **Real paper with no key**, every written text looked at beside the scan:
  a photocopied part (1 page), a printed timpani part (2), a printed
  percussion part (1), a hand-lettered part (7).

Readings for the first two were made with the first engine on the GPU, in
their own folders, and mixed into no benchmark.

### How a line is found and read

The first engine boxes the music and leaves words alone: over six pages it
put one box on a word, a dynamic inside a sentence. So the words are what is
left when the staves, what touches them and what is boxed are taken out.
Letters become words and lines by baseline, size and distance. Each line is
cut out on its own ink and read by tesseract twice, at 60 and 44 px; a third
time at 90 where only one of the two is known words.

**Written** is a line where two readings are the same words, none is other
known words, every word is in the list (496: tempos, how to play,
instruments, the small words between them), and at least one of them says
something alone. `fold` makes i, l, 1 and | one letter ("rail." is "rall.");
"più" is known by what follows it.

**A metronome mark** is never read as a line. The equals sign is looked for:
two level strokes, or one block with a lighter middle where the strokes have
run together. The note left of it is told by its shape in the greys (its stem
on a photocopy is a sixth as dark as its head and is no mark at all): filled,
hollow or in between, which is not called; a flag; a dot. The number is read
as digits at three sizes, which have to agree, and then its figures have to
have the closed loops of that number in them. Blurred "90" was "20" at three
sizes of five; "20" has one loop and the print had two.

**Which staff** is where a picture gives less than a PDF. A tempo stands over
its staff and other words over or under; a PDF says what is bold and a picture
is measured for it (`weight`: plain 0.08-0.12 of the type's size, bold
0.13-0.22). Where the words and the weight do not say the same, and it would
change the staff, the text is an offer. So is one that stands midway.

### What came out

The first real part, words and bars, texts whose bar the key knows:

| input | written, right | written, wrong | offered (right words) | no bar or not read |
|---|---|---|---|---|
| clean, 300 dpi | 119 | 0 | 21 (17) | 11 |
| simulated scan | 105 | 0 | 20 (16) | 10 |
| simulated photocopy | 100 | 0 | 17 (15) | 18 |
| simulated phone (9 px between lines) | 56 | 8, see below | 22 (9) | 35 |

The 8 on the phone are half a text: a tempo word without the metronome mark
under it, or without its second word. Seven are in their bar and one is a bar
early. Nothing was
written on any of the four that the page does not print (four the key does
not list are there on the page: front matter had taken the same words).

Reading alone, by kind (right of all; nothing sure was wrong on any of the
four):

| | tempo words | metronome marks | how to play | instruments |
|---|---|---|---|---|
| clean | 58 of 78 | 37 of 37 | 35 of 46 | 32 of 37 |
| scan | 56 of 78 | 36 of 37 | 33 of 46 | 32 of 37 |
| photocopy | 58 of 78 | 36 of 37 | 32 of 46 | 30 of 37 |
| phone | 51 of 78 | 15 of 37 | 26 of 46 | 24 of 37 |

What is not written is mostly words nobody has a list of ("Like a ...").

Engraved, with bars:

| set | clean | photocopy | phone |
|---|---|---|---|
| LilyPond seed 1 | 144 of 144 | 140 of 140 | 116 of 118 |
| LilyPond seed 11, held out | 129 of 130 | 140 of 141 | 120 of 121 |
| Verovio seed 11, held out, no metronome marks | 118 of 118 | 115 of 115 | 113 of 113 |
| LilyPond seed 23, run once, the code as it is | 143 of 143 | 136 of 136 | 103 of 103 |

(written right, of written; seed 1 as it stood before the two wrong on the
phone were mended). The one wrong of seed 11 is one mark: an eighth written as
a quarter, its flag half a letter from its stem. Seed 7 had found the dot of a
dotted quarter lost on a photocopy (2 marks), "poco a poco" without its middle
(2, phone) and an instrument exactly between two staves written at the upper
(1, phone). All are mended and have tests; over the 85 marks of the LilyPond
pages 80, 79 and 31 are now sure and none is wrong.

Engraved percussion, held out (97 pieces): 82 sure clean and 78 photocopied,
all right. These pages print few words from the list and much sticking
("R L R R"), which is not offered.

Real paper, by eye: **26 written, 26 right, every one over its bar** (8 on the
photocopied part, 8 on the timpani part, 1 on the printed percussion part, 9
on the hand-lettered one). Before the last rule there was also "Sus." of a
hand-lettered "Sus. cym.". A page of the photocopied part has about ten more
that were neither written nor offered: abbreviations set against a dynamic or
a stem, and words written in by hand.

No words at all were found on the sixteen engraved roundtrip files that print
none, clean or photocopied, and their notes are what they were
(4,827 of 4,831 clean, 4,824 photocopied). The eight fleet cases hold the same notes before and after the
words go in. The first real part as the PDF it is: the same 195 words and
numbers, in the same bars, as before.

### Offers

A line that reads as words and is not known is one doubt a page, with each
text, its bar, and "write in ..." as the suggestion. Both readings the same
and at least 0.85 sure is right 90% of the time on the real part (77 of 85,
four inputs) and 93% on the engraved percussion (631 of 681): the wrong ones
are a rehearsal letter's neighbour, a verse number lost, letters with no tail
("Pla er"). That is why confidence writes nothing. Hand lettering does worse:
"molfo rif." is what both readings say of "molto rit.".

### Tried, and not kept

- **Writing what is read confidently**, list or no list: the 90% above.
- **One reading.** "90" as "20", "solo" as "soli", and every garbled line
  that happened to be known words came from one size; none came from two.
- **The words of a list wherever they stand.** "mosso" is the end of a "Poco
  più mosso" whose start was not read, "Suspended cymbal with" the first line
  of three. Some words need company, and a line may not end in "with".
- **Cutting a figure off the end of a line** as a tuplet's: "tom 2" and "tom
  3" became "tom", six times, surely. Only a rehearsal letter of another size
  is cut.
- **How bold a line is, alone, as what makes it a tempo.** Italics in one font
  measure as bold, and the text went to the staff under it; so did the reverse
  with a word that is a tempo's on one page and a title on another.
- **The staves this program finds, alone.** At 9 px between lines it lost 14
  of 56, and the words beside a lost staff went to the next one's bars (3 of
  46). The first engine had bars on all 14; its boxes are the staves there.
- **Front matter's words taken out by what they say.** "Allegro" read as a
  subtitle took every later "Allegro" with it. They are taken out by where
  they stand, and what front matter read and put nowhere ("a tempo" over the
  first line) is the music's.

### Left, and why

- **Italic** is not told off a picture.
- **An offered mark whose note was not told says a quarter.** On seed 23's clean
  pages three eighths after "(" were offered as "♩ = 190 )". A mark without its
  note is never written, but the offer should be looked at before it is taken.
- **A page whose file is the second engine's** (two fleet cases) gets no words:
  the bars are known from the first engine's boxes.
- **Small print from a phone.** A metronome mark there is 15 of 37; a tempo
  word is written without it.
- **Verovio's metronome marks** are not in the benchmark: the pictures it is
  drawn with here have no font for the note and print boxes.
- **Time.** 90 to 180 calls of tesseract a page, four at a time: 20 to 35 s a
  page on this machine with everything else it was doing (each call is one
  thread, `OMP_THREAD_LIMIT`).

## Rolls on whole notes, final barlines and hairpins off the drawing (2026-12-02)

The owner's drawn part, every sign counted by looking at its six pages and
again in the PDF's own drawing. Before is the file of the day before, after is
a reading made from the start.

| | printed, per page | before | after |
|---|---|---|---|
| rolls of three strokes | 2, 1, 1, 9, 0, 6 (19) | 7 right, 12 missing | 19 right |
| buzz rolls (a z on the stem) | 0, 0, 0, 2, 0, 1 (3) | 3 wrong (two strokes) | 3 right |
| a tremolo between two notes | 1, 0, 0, 0, 0, 0 (1) | missing, its bar too long | 1 right, the bar adds up |
| hairpins | 18, 4, 5, 6, 6, 14 (53) | 49 right, 2 wrong, 2 missing | 53 right |
| rings at a hairpin's tip (niente) | 1, 0, 0, 0, 0, 4 (5) | 5 missing | 5 right |
| heads that are a circle with a cross in it | 0, 0, 0, 9, 0, 1 (10) | 10 plain | 10 right |
| double and final barlines | 8, 8, 8, 9, 11, 13 (57) | 53 right, 1 wrong, 3 missing, 3 invented | 57 right |

No roll was invented before or after. Page 5 draws none. The final barline is one; the
movements before the last end in double ones. `feedback score` is what it was
(1,373 of 1,374 notes, 249 of 251 bars, 863 of 863 heads). Its "rolls 0 right
of 2" is the key's: the two bars were proofread before the z could be written.

**Where they were lost.** `strokes.py` follows a stem, and a whole note has
none. A z has two level bars, so it was counted as two strokes. The barline
rule wanted a detector's box on every pair of lines and a line on all five
staff lines, and eight doubles of this part stand on a one-line staff.

**What is written, on what witness** (`drawn_rolls.py`, `drawn_lines.py`; each
a resolved `written-as-printed` doubt):

- A roll's stroke is a filled bar across a stem or over a head (LilyPond), or a
  character that stands in stacks and whose ink, drawn again four times as
  large, is as many slanted bars as there are in the stack (Sibelius). No
  font's code is used. The note is the head at the stem's end, or the whole
  note under or over the strokes; anything less is an open `roll-not-written`.
- A z is a bar, a slant from right to left, and a bar, across a stem, in four of
  five of that character's places. `<tremolo type="unmeasured">0`.
- A mark the page does not draw is taken out only where four in five of the
  file's marks are drawn.
- A tremolo between two notes: bars between two hollow notes that stand next
  to each other, *and* the bar too long by exactly one of them. Both are drawn
  with the length of the pair. Otherwise an open doubt.
- A thin line and a thick one close together end the piece or a section, and
  nothing else is drawn so, so they need no box. Two thin ones still do. A
  double the file has where one line is drawn is made plain.
- A hollow head that is a circle with a cross in it (`drawn_heads`): a ring, an
  arm in each quarter and white straight above and below the middle, in four of
  five of that character's places. 10 of 10 here, and none of the part's 11 other
  hollow heads. On three engraved sets one piece was given any: a held-out kit part whose
  key has 83, all shorter notes the first engine read as halves; 61 got the head.
  Black heads with the sign are not looked at.
- A hairpin that starts close after a dynamic starts at the dynamic's note (18
  of 53 had started one note late). In a bar of two voices it goes by the
  signs under it (one drew nothing), and one that runs to the bar's end stops
  after the voice that goes furthest (one stopped before it began). Short stubs open at both ends are the
  ends of hairpins broken over a line (two of 3 points).

**Engraved percussion, 44 pieces, clean** (`tools/rolls.py`; these PDFs are
drawn too): 143 rolls in the key, 88 on a note read right; marked 72 -> 88,
with the key's strokes 68 -> 84, marked where the key has none 1 -> 0. On twenty held-out
pieces, whose old files hold no roll: 75 on a note read right, 71 marked, 67 with
the key's strokes, none where the key has none (there the drawing's rolls were
put into finished files, not read from the start).
Thirteen of the 88 are one marimba piece whose strokes had never been read. One
mark was wrongly taken out on the way: LilyPond turns the strokes of a beamed
note with the beam, ends and all, and only bars with upright ends were seen.
`vector.slab` takes both now. And the scan reader gave every note of a rolled
chord a mark (13 chords, 25 marks); `rhythm.mark_rolls` writes one, on the
chord's first note. The seven pieces these two touched were read again. Barlines
other than plain in the bar the key has them in: 67 -> 86 of 95. One quarter has five strokes drawn where the key
says three (the converter's); it is written with four, which is all the editor
offers.

**Scans** (`strokes.over_whole`). Whole notes' strokes can be read off a
picture: two to four bars, one thickness, evenly spaced, rising to the right,
nothing at their ends, over or under the chord. It looks twice. At the first
setting it says whether there is a roll:

| whole notes without a roll | given one |
|---|---|
| 279 on real piano systems | 0 |
| 78 on generated pages | 0 |

On the fleet 117 whole notes were looked at on a contact sheet: 13 were
given a roll, all real (8 of 9 on one part, about 2 of 6 on another, 2 of
2, and 1). It finds all 7 of the engraved set, clean and photocopied, 22
on the two held-out sets, and all 11 of the owner's part as a picture. That
setting counts thin strokes short (4 to 7 of 12 came out three), so a looser
one counts: all right. In the files: 3, 2 and 2 new marks on three parts,
every note the same, the rest named in a `roll-not-written` doubt because
their page's reading does not line up with the file.

Tried and not used:

- One stroke: an accent, a tie's end and a ledger line are one mark too.
- A looser first setting (bars 0.10 of a space thick, dark in three quarters):
  75 false of 357.
- Looking between the heads of a chord: a handwritten chord's heads are bars.
- The staff space from the detector's boxes: 14.5 where the lines are 13.9
  apart, and heads a third apart became stacks. The drawing's own lines are
  used.

**Totals.** `roundtrip.py --two` clean 4,827 of 4,831 and photocopied 4,824;
engraved percussion clean 17,361 and photocopied 17,394 of 18,357: the same as
before. Photocopied, where there is no drawing, the engraved rolls went from 75 to 82
marked of 92 on a note read right, 70 to 77 with the key's strokes, none
invented: the seven are the marimba piece's whole notes. Six fleet parts were
read again: no note, barline or hairpin differs.

**Against a proofreading of all 410 bars** that reads the PDF on its own
(2026-12-02): every roll, z, circled head, hairpin and barline it listed is now as
printed. It listed no double barline at the end of a four-bar repeat sign; the
page was looked at and prints one, as the file has.

**Left.** A hairpin between two dynamics a beat apart (two bars) is in the file
and drawn with almost no width by Verovio. A z on a scan is still two strokes. One stroke over a whole note on a
scan is not read. A final barline on a scan is left as the engine had it. A
ring is found only where it is a character. `musicxml2ly` drops the z and the
ring, so the preview lacks both; the app (Verovio) draws both, and its editor
shows a z as three strokes.


## The notes a drawn page draws (2026-12-02)

A proofreader held the same six-page part (born digital, 410 bars) against its
PDF, bar by bar. The bars were all there; inside them a clef changed in the
middle of a line was lost to the line's end, a quarter rest beside another rest
was dropped, quintuplets were sixes, and beams were broken at barlines or never closed. The drawing
holds all of it. Modules `stems.py` (what a bar draws) and `drawn_notes.py`
(the file held against it), hook `two_engines.notes_as_drawn`, straight after
`bars_as_drawn`. The beams are `vector.Layer.slabs`, which the rolls use too.

### The witness

`stems.bar_of` puts one printed bar together from the drawing alone, as the
columns a player reads:

- **a value**: the head's, halved once for each beam that crosses its stem, or
  what the flags on the stem are worth (learned from the first engine's values
  of the notes that wear them, as characters are everywhere in this half);
- **rests, dots and small heads**: characters at places;
- **a tuplet**: a number in the characters a tuplet's number is drawn in, over
  the middle of the notes it counts, which are those inside its bracket or under
  one beam. The number and the heads have to agree: under a 5 or a 6, five or
  six of one value; under a 3, notes that come to three of one value (a quarter
  and an eighth). A number with no such notes leaves the whole bar unread.

A tremolo between two notes is `drawn_rolls.write_between`'s: a bar that has one
is left to it.

It is believed only where those columns **fill the metre drawn exactly, and in
one way**. One voice: two columns side by side leave the bar unread (the part's
16 bars of two voices; most bars of a drum-kit part).

The digit and the heads have to agree because quintuplets were once invented
("What a bar's own heads spell"): that rule saw a figure, no number, and tried
fives. This one never tries a number the page does not print.

### What is written

The file's notes are paired with the heads drawn, in order and each as far over
the lowest. Each change is a resolved `written-as-printed`:

| | on the part |
|---|---|
| a clef drawn in the middle of a line, set from the next bar to where the file has it | 3 of 3: bars 24-28, 167-168, 268-270 |
| a bar's rests, values and tuplets as drawn | bars 7, 23, 260, 394 |
| the same, with a head no reading holds | bars 37, 90, 91, 94, 99, 100, 218, 219, 258, 380 |
| a fermata over a rest, the column now being known | bar 23 |
| the beams drawn | 31 bars, 4 beams over a barline among them |

**Clefs.** A clef after a bar's last note or rest is the next bar's. To a
percussion clef each note is unpitched at its place on the staff, and the key
goes with `one_line.no_key_when_unpitched`; the key's naturals are not shown
(`print-object="no"`: the page draws none in the middle of a line). To a
pitched clef each note takes the accidental drawn before it, or the last one on
its line in the bar, or the key's, so every note has to be a head drawn:
otherwise nothing is changed and it is an open doubt.

**A head no reading holds** was an open `head-not-read` with a gap, because "what
note it is no reading holds". Its stem, its beams and its height on the staff
say what note it is, and the bar adds up with it and not without: all ten on
the part are the page's, and every bar of the engraved sets that was given one
is better against its key. It is written only
then, its shape the one the file has for nine in ten of that character. Not
where an accidental on its line is drawn in the bar. Its accent is not written
here.

**Beams.** A run over a barline is one beam, begun in one bar and ended in the
next (MusicXML allows it and Verovio 6.4.1 draws it, over a line end too). Then
`close_open` goes through the voice: no beam is left open and none ended that
was never begun, which holds for bars that could not be read as well.

**Bar 291 is left as it is.** It holds the first engine's copy of bar 287 inside
the marked four-bar repeat of 288-291, whose other three bars are empty. Either
all four bars are written out or none is, and both are the person's to choose:
the open `multi-bar-repeat` doubt offers the first, and the second takes out a
bar the proofreader passed. Nothing on the page says which, so there is no rule
to write.

### Figures

The proofreader's comparison with the PDF, run again: the differences in notes,
rests, values, accidentals, tuplets and clefs are gone in every bar named above,
and no bar has a new one.

Against the keys, the stage alone over what `bars_as_drawn` left, clean input:

| set | notes | bars right | changed bars better / same / worse |
|---|---|---|---|
| dev45 (tuned on) | 17,363 -> 17,437 of 18,357 | 2,122 -> 2,143 of 2,508 | 26 / 8 / 0 |
| h4-new3 (tuned on, for the guard) | 15,718 -> 15,764 of 16,941 | 1,709 -> 1,722 of 2,351 | 16 / 1 / 0 |
| `percussion-heldout` | 6,782 -> 6,837 of 7,769 | 628 -> 644 of 834 | 22 / 4 / 0 |
| `percussion-heldout2` | 8,229 -> 8,370 of 9,376 | 669 -> 697 of 1,023 | 33 / 1 / 0 |
| `percussion-heldout3` | 6,316 -> 6,326 of 8,538 | 663 -> 668 of 1,133 | 6 / 1 / 0 |

Engraved and drawn by one engraver: a ceiling. No mid-line clef was in any of
them, so the clefs rest on the part's three places and the tests.

The round trip with two engines: clean 4,827 of 4,831 and 1,132 of 1,136 bars,
photocopied 4,824, as before. dev45 through the whole pipeline on the merged code:
17,361 -> 17,437 notes and 2,143 bars, no piece with fewer. A drum-kit part: bars 65, 66 and 68
written at their printed values, checked beside the PDF; 57 of its 64 bars with
notes are two voices and are left.

**The part's own key goes the other way**, and the key is what is wrong:
1,373 -> 1,317 of 1,374 notes, 249 -> 244 of 251 bars. The bars the proofreader
passed were passed as the file had them. In 25, 27, 28 and 270 that was under
the wrong clef (56 notes; the page draws a percussion clef at the end of 23 and
has a treble one from 268), and in 218 the page has sixteen heads and the file
had fifteen. All five were looked at on the page.

### The second set, and what it found

Tuned on the part and dev45 alone, this had no bar worse on either. On the
second set (`work/h4-new3`, 38 pieces) **nine bars were worse**, and on the
generated round trip seven notes of 4,831 were lost. All of one cause: a sign
is known by what the detector calls that character across the piece, and an
eighth rest, a dot or a flag that occurs once or twice has no name. "Rest,
eighth" without its rest and without its flag is one quarter, which fills the
metre exactly and in one way. The sum cannot see what was left out of it.

So `stems._unnamed`: a character of the fonts the piece's notes, rests and flags
are drawn in, with no name, on the staff or against a stem, leaves the bar
unread. The two numbers of a time signature that was read are not such a sign.
On the part the file is byte for byte what it was.

The round trip kept six of its seven wrong notes with that guard, for the signs
were not there to be named: `vector.read` dropped any character that is white
space, and a font cut down to its used characters is numbered from 0. Codes 9
to 13 of LilyPond's are rests, flags and dots, 60 of them on one generated case
of two pages. They are kept now (`vector._blank`): every step that reads a drawn page
sees them, and the only file here that could change by it is an engraved one
(the part's own font has no such codes).

The guard was written after looking at that set, so h4-new3 is tuned on now.
The three older held-out sets had never been through this code; they were run
afterwards, and again when the lost characters were kept: no bar worse either time.

### Rejected

- **Taking a beam's shape for any solid shape.** The strokes of a roll are four
  corners too. A beam has an end on a stem; one drawn out over rests on both
  sides has none, and is longer than a roll's stroke (2.2 staff spaces).
- **The stem nearest a head.** In a run the heads touch, and one's left edge is
  the next one's right: 33 bars were unread, and 19 once a stem had to go up
  from the right edge or down from the left one.
- **Reading a bar past a sign nobody has named.** See "The second set" above.

### Left

Two voices on one staff; a clef between two notes of a bar; a 2 or a 4 over a
tuplet in compound time; the accent over a note written here; a slash on a
grace note written here.

## Small signs from the page's own drawing (2026-12-02)

A proofreader went through the owner's drawn part bar by bar and listed what
was left: a text in the wrong bar, no dashed line after "rall.", dots and
accents missing or on the wrong note, a tie missing, slashes on grace notes
that print none, grace notes of the wrong value, rolled chords with no arrow.
All of it is in the PDF's drawing to a hair. `drawn_signs.py`, hook
`two_engines.signs_as_drawn`, after `bars_as_drawn`; one part of one staff; a
scan has no drawing and the hook returns at once.

### Which note a head drawn is

Nothing here is written by counting along a bar. `ruled` proves the page's
bars by the bar numbers it prints and `drawn_bars.place` says which of the
file's each is. In a bar the heads drawn are gathered into columns, and they
are the file's notes only where there are as many, each small where the note
is a grace note, and each as far above the one before as the notes are. Where
the file lacks a note (a `head-not-read` gap), the rest are known if they can
stand under only one head each. Otherwise the bar is left alone.

What a character is comes from the detector's boxes standing on it, as in
`drawn`: no table of fonts.

### The rules, and the count on the owner's part

| what | rule | printed and wrong before | after |
|---|---|---|---|
| words in the wrong bar | `staff_text.bar_at` with the barlines drawn instead of the first engine's boxes, which end off the barline; only on to the next bar; a double barline belongs to the bar it opens | 1 | 0, and the only one of 189 moved |
| words at the end of a multi-bar rest's first bar | a bar with no note holds its time as a `<forward>`; the words now go before it | 1 | 0 |
| dashed lines | a level line drawn with gaps that starts just right of a text written from the page and level with it; a piece at the start of the next line carries on one that ran to the line's end | 22 missing (23 strokes) | 0; every one ends in the bar the proofreader named |
| dots and accents | the character the detector's accents (dots) stand on, over or under one column | 12 missing, 2 on the grace note before their head | 0 missing; the 2 taken off the grace note, their head is in no reading |
| ties | a filled bow from a full-size head to the next head of that line, at the same place on the staff, as far from the one as from the other; two halves over a line end; not where the voice rests between the two; a slur the file has there instead is taken out | 1 missing | 0 |
| slash on a grace note | taken out where nothing slanted, and no character without a name, crosses the stem | 14 | 0 |
| a grace note's value | what the piece's other notes with that flag have (3 at least, 9 in 10 the same) | 6 | 0 |
| rolled chords | the wavy line before the chord, and a filled shape on one end of it for the arrow | 3 | 0 |

Two of the proofreader's accents cannot be written yet: the head each stands
at (bars 91 and 100) is one no reading holds. It is an open `head-not-read`
doubt; the accent comes as soon as the note does.

A sign is **taken out** only where the drawing has its whole say: every
character near the note has a name, and the detector's own signs of that sort
(for a tie, its curves) lie on drawn ones four times in five.

### The dashed line in the file, and in everything that reads it

`<dashes type="start">` is a second `<direction-type>` of the text's own
direction, and the stop is a direction of its own with the text's kind in its
id (`text-tempo-12`), before the first note drawn right of the line's end. An
end that has lost its other end is drawn to the end of the piece, so
`staff_text.mend_lines` runs after everything that can part them: a text
taken out, moved or made a rehearsal mark, a bar taken out, a hidden kind in
the viewer. The end is no text: the editor neither lists nor counts it. A
line over a multi-bar rest stops at the head of the next bar; a direction
inside the rest makes an engraver break it.

A line that does not reach the first note or rest of a bar ended with the bar
before. Without that a "rit." of one bar ran four bars on over the rest that
follows it, its line being drawn a hair past the barline.

**Verovio** draws `<dashes>` (6.4.1), and counts a multi-bar rest as one
measure when it looks for the end: a line that ends at the head of the bar
after the rest was not drawn. `render.lines_over_rests` puts the end where it
looks, on the copy it draws from only. A line with **no room** after its words
(a tempo word over one bar of rest) is not drawn, and takes the words' own
place from them with it: "poco rall." was drawn through the new tempo of the
next bar, where before there was a line it stood under it. `draw_pages` looks
for lines that came out with no dash and draws the score again without those
(2 of 22 on the part, 66 and 148; the file keeps them).

**LilyPond's converter** (`musicxml2ly` 2.24.4) makes a *trill sign with a
wavy line* of each, 22 trills on a part with none. Seen only by opening the
preview: no log says it. `engrave.without_dashes` takes them out of the copy it
is given and says how many are not drawn. Writing the line into the `.ly`
instead was not tried.

### On music with a key

`tools/signs.py` is new: articulations, ties, slurs, grace notes and rolled
chords of a reading against its key, note by note. The engraved percussion set
(44 pieces, clean, drawn pages), the last steps replayed with and without
this:

| | in the key | right | on the wrong note | missing | invented |
|---|---|---|---|---|---|
| accents, dots | 798 | 705 -> 705 | 72 -> 72 | 21 -> 21 | 7 -> 5 |
| ties (each end) | 750 | 640 -> 672 | 40 -> 44 | 70 -> 34 | 60 -> 60 |
| slurs | 12 | 2 -> 2 | 2 -> 2 | 8 -> 8 | 458 -> 432 |
| grace notes | 219 | 141 -> 141 | 60 -> 60 | 18 -> 18 | 1 -> 1 |
| rolled, upwards | 16 | 8 -> 8 | 0 | 8 -> 8 | 4 -> 4 |

No note, bar or length changed in any file, and nothing got worse in any
piece. The 4 tie ends new on the wrong note are two ties, their notes read an octave
off.
13 of the ties were in the file as slurs: the engine's name for the same bow,
which is drawn once, and the slur is taken out as the tie goes in. The
"invented" slurs that are left are the grace notes' own (below).

**The set nothing was tuned on** (38 pieces, `work/h4-new3`), run at the end:
accents and dots 767 -> 775 right of 859, 54 -> 46 missing, 5 -> 4 invented;
grace notes the same; no note changed. It also showed two slurs written as
ties: a marimba piece slurs a note over a rest to the same note in the next
bar. The condition on rests is from there, and with it the ties are the same
as without this (86 of 100). That set has been looked at now. A second
condition made with it, no tie where the file has a slur, was wrong: it lost
22 of the 32 tie ends on the first set.

Round trip, two engines: clean 4,827 of 4,831, photocopy 4,824, as before,
and nothing here fires on any of the sixteen. The proofread part: 1,373 of
1,374 notes, 249 of 251 bars, 863 of 863 heads, as before. On a scan one thing
differs: words over a bar in which nothing was read stand at its head, not
behind its gap (`staff_text.write`).

The drum-kit part, the other real drawn page: no change. It draws no curve
and no accent.

### Looked at

The changed bars as the server draws them, beside the PDF: pages 1
and 2 whole, and bars 66, 81-83, 91, 97-106, 148, 206, 240, 254-256, 273, 342, 350-353, 371-372,
382 and 403-405. Every dashed line starts and ends where the page's does but
the two with no room (Verovio's dashes are sparser); dots, accents, slashes,
the tie and the arrows are the page's. Seen there and not touched: a beam
that is opened at the end of bar 83 and never closed, drawn over the two bars
after it (it is in the file without this too).

### Rejected, and left

- **Slurs.** None of the owner's part's curves is one. On the engraved set
  400 and more of the slurs drawn are LilyPond's own from grace notes, which
  the keys do not state, so a rule cannot be measured there. They are not
  touched, but for one that is a tie (above). The first version wrote two of them as ties, where the grace note's
  small head had no name; a tie is now as far from the one head as from the
  other, and never to a head with a nameless small one before it.
- **Writing a slash in.** 14 were to come out and none to go in, so the rule
  for one has nothing to be measured on.
- **Counting a beam on a stem that has a flag.** The beam of the notes round
  a grace note runs close over it; 5 of the 6 wrong values were hidden by it.
- **An accent over a head no reading holds**, given to the nearest note. That
  is the fault being mended.
- **More than one staff.** The lines of two staves are not told apart by the
  bar numbers alone.

## The page's own drawing against the file: doubts settled on a drawn page (2026-12-02)

`confirm.py`, hook `two_engines.held_against_drawing`, `tools/plant.py`.

The owner's part, a PDF the notation program drew, is read with 249 of the 251
bars they marked right, and its sidecar asked them to check 246 of 410 bars.
Of the open `engines-differ` doubts on bars the owner has judged, 113 were on
a right bar and 51 on a wrong one: the second engine reads this page badly.
The page itself says what it prints, so each bar of the finished file is held
against the drawing, and the drawing answers the doubt or says what is
different.

### The rule

A bar gets one of three verdicts. It **agrees** only where every sign drawn in
it is a sign of the file's bar and the other way round:

- the page and the file hold as many bars (the whole page, or line by line;
  a rest of N bars in both), so which bar is which is not a guess;
- the same heads on the same lines, over the same stems, left to right; with
  two voices, the same things at each time and the times in order;
- each note's value from its head, its beams or its flag, its dots and the
  strokes of a roll; each rest's from its character;
- what each head sounds, from the clef and the signature *drawn* at the head
  of its line (or where they change) and the accidentals drawn before it in
  the bar;
- every tuplet of the file numbered over its middle, and every number drawn
  counting one;
- the grace notes before the same notes;
- the metre drawn is the file's, and one voice fills it, with every other
  voice starting and ending under a note of that one.

It **differs** where the bar was read whole and is another bar; what differs
is said. It is **not checked** wherever anything is uncertain: a character
nobody has named, a stem with no head, a dot that could lengthen two things, a
number that counts no tuplet, an octave line, a repeat sign. That is the
answer to every doubt, because a wrong bar confirmed is a wrong bar nobody
looks at again.

**A character is named by the whole piece, never by the bar in question.** At
least three sightings by the first engine's detector, four in five of one
sort. So a head the engine misread here is still the head its character is
elsewhere, and the drawing is a witness the file did not come from. No table
of fonts is kept. LilyPond's characters have no codes a PDF reader can use (it
numbers its signs from 0, and the tenth has the code of a tab, so
`Layer.glyphs` had dropped them): `Layer.marks` holds every character by
its place in the font. `Layer.slabs` holds the filled four-cornered shapes:
beams and strokes.

Settled, where every bar and staff the doubt speaks of agrees:
`engines-differ`, `second-reading-differs`, `rhythm-as-printed`,
`voice-rests-alone`, `rest-and-notes`, and the `detections-differ` about notes
and tuplets. The reason is "the page's own drawing agrees with the file" and
what the doubt offers stays in it. A rest of N bars needs all N; a doubt that
says bars are missing before this one needs the one before too. Not settled:
heads' shapes, fermatas, keys and clefs over a line, missing bars.

Where it differs, the doubt stays open and says what is different; a bar with
no open doubt gets one, `drawing-differs`. **No note is written from the
drawing here.**

### Wrong bars confirmed: the figure the rule was chosen by

| | bars | agree | of those wrong | differ | not checked |
|---|---|---|---|---|---|
| the owner's part | 410 | 382 | 0 of the 13 known wrong | 18 | 10 |
| engraved percussion, 44 pieces (tuned on) | 2,385 | 1,267 | 4 | 101 | 490 |
| engraved percussion, 38 pieces (second set) | 1,951 | 789 | 0 | 71 | 338 |

(All on readings made with the rolls, barlines and heads of `wholerolls` in.
The other bars of the two sets, 527 and 753, are on pages where the page's bars
and the file's do not line up: nothing is said of them.)

The four are bars 34 to 37 of kit-02, where the fault is the key's and was
known ("Percussion, measured out"): the page prints eighths and the key has
quarters. Of the 101 that differ, 74 are wrong by their notes. The other 27
were held against the *key's* bar in the same way: 24 times the key is exactly
what is drawn and the file lacks a rest, a grace note or a dot, which the
comparison of notes does not count; twice a roll has five strokes on the page,
three in the key and four in the file; one could not be said. Of the 8 such
bars in the second set the key is what is drawn in 7.

On the owner's part the
drawing also found what nobody had: bar 7 has a natural where a flat
earlier in the bar still holds. Both engines had agreed on it.

**Errors planted** (`tools/plant.py`): in every confirmed, right bar each of
twenty-four errors is made once, alone, in a copy.

| error | the part: planted | still confirmed | engraved: planted | still confirmed | second set: planted | still confirmed |
|---|---|---|---|---|---|---|
| a step down | 267 | 0 | 1,023 | 0 | 630 | 0 |
| a step up | 267 | 0 | 1,026 | 0 | 626 | 0 |
| a third up | 267 | 0 | 1,032 | 0 | 625 | 0 |
| accidental | 45 | 0 | 679 | 0 | 252 | 0 |
| an octave | 267 | 0 | 1,013 | 0 | 621 | 0 |
| chord's head added | 267 | 0 | 1,023 | 0 | 627 | 0 |
| chord's head dropped | 38 | 0 | 444 | 0 | 430 | 0 |
| chord's head on another | 28 | 0 | 365 | 0 | 343 | 0 |
| dot added | 276 | 0 | 1,068 | 0 | 573 | 0 |
| dot taken | 5 | 0 | 308 | 0 | 51 | 0 |
| dotted for even | 252 | 0 | 770 | 0 | 485 | 0 |
| grace note dropped | 26 | 0 | 28 | 0 | 4 | 0 |
| note and rest changed over | 68 | 0 | 191 | 0 | 179 | 0 |
| note dropped | 267 | 0 | 1,034 | 0 | 629 | 0 |
| rest for a note | 267 | 0 | 1,024 | 0 | 632 | 0 |
| rest swallowed by a note | 58 | 0 | 153 | 0 | 178 | 0 |
| roll given | 252 | 0 | 999 | 0 | 623 | 0 |
| roll taken | 18 | 0 | 33 | 0 | 13 | 0 |
| tuplet gone | 25 | 0 | 39 | 0 | 12 | 0 |
| tuplet's value | 25 | 0 | 39 | 0 | 12 | 0 |
| two notes changed over | 94 | 0 | 679 | 0 | 398 | 0 |
| value halved | 276 | 0 | 996 | 0 | 568 | 0 |
| values of two changed over | 147 | 0 | 735 | 0 | 390 | 0 |
| voice turned | 2 | 0 | 299 | 0 | 256 | 0 |
| **all** | 3,504 | 0 | 15,000 | 0 | 9,157 | 0 |

The first run had 16 still confirmed on the part, all a whole bar's rest given
half its length or a dot (`measure="yes"`, and the sum was not asked of it); it
is asked now. And 4 on the engraved set that were no errors: two whole notes
that start together have no stems, so which voice a head is in is neither
drawn nor heard. Nearly all the rest are contradicted in words, not only left
unchecked.

### Doubts before and after

| | open doubts | bars to check |
|---|---|---|
| the owner's part | 230 -> 44 | 246 -> 34 |
| engraved percussion, 44 pieces | 869 -> 686 | 771 -> 504 |
| engraved percussion, 38 pieces (second set) | 862 -> 802 | 671 -> 574 |

(The owner's part read before `wholerolls` was in: 231 -> 57 and 246 -> 46, the
difference being the rolls it now writes.) The second set gives less because
in nine of its pieces, most of them short snare parts, no line of bars could
be read, and because more of its bars are wrong.

On the engraved set no wrong bar lost its open doubt: 197 of the 235 had one
before and the same 197 have one now. The 24 doubts that are new
(`drawing-differs`) are on 2 bars with wrong notes and 22 with a rest, a grace
note or a roll that is not the page's. In the second set 7 are new.

`bars_to_check` used to count every bar
any doubt names, settled or not. A bar the drawing agrees with on every staff
and that has no open doubt is now not counted (`TranscribeResult.settled`);
everything else is counted as before, and a scan, which has no drawing, gives
the same file and the same doubts. The sidecar's `drawing` says how many bars
got which verdict.

No note of any file changes: the owner's part is byte for byte the file made
without the hook, its feedback score is 1,373 of 1,374 notes, and the round trip is
4,827 of 4,831 clean and 4,824 photocopied, as before. (Two bars the score calls wrong
for their rolls are confirmed: the page draws three strokes, the key, an
older reading, has two.)

**Review order.** Contradicted bars are a group of their own, after bars the
file lacks and before bars the first engine read two ways: 98 of 101 such
doubts are on a wrong bar, against 101 of 140. With them first, five doubts
into each of the 44 pieces name 98 of 259 wrong bars, and 88 with them left
where their kind put them (69 before any of this); ten doubts 156 and 149
(129 before). On the second set 76 and 66 (65), 125 and 121 (119), of 244.
Here a rest, a grace note or a roll that is not the key's counts as wrong. Counting notes only the
two orders are the same.

### What cannot be checked, and why

On the owner's part, 10 bars: a tremolo between two notes, four bars under a
repeat sign, three with a "Z" on the stem (a buzz roll; seen too seldom for a
name), one with a line that is no stem and one where no voice fills the metre.
On the engraved set the commonest reasons are a character seen fewer than three times (short
pieces use each of LilyPond's signs once or twice), voices that do not fill
the metre (the file leaves rests out of a second voice), octave lines, and
four pieces whose staves or barlines `ruled` does not read.
Ties, slurs, articulations, dynamics, words and the shape of a head are not
looked at.

### Rejected, or wrong the first time

- **Naming a character by its font's code.** Right for one publisher's fonts
  and meaningless in LilyPond's, whose codes are the order of first use.
- **Letting the detection in this bar name this bar's head.** It is the
  witness the file was written from; a misread head would confirm itself.
- **A rest drawn for a silent voice as a contradiction.** The second set was
  to be run once. It confirmed no wrong bar (785 of 785 right), and 49 of the
  57 bars it contradicted with every note right were no use to anyone: one
  drum-kit part draws a whole rest over the hands in 46 bars and the file
  leaves it out, and in three the dot of a high note was nearer the staff
  above or was given to such a rest. Both were put right after that run, so
  the 71 and the 338 in the table are tuned; the figure that matters, 0 wrong
  bars confirmed, stood before and after.
- **Giving a head between two lines of a part to its ledger lines.** Right
  between the staves of a system and wrong between systems: 27 bars of one
  marimba part got heads of the line beside them.
- **Rolls as characters only.** LilyPond draws a roll's strokes as shapes, and
  at a whole note they cross no stem; such a bar agreed with a file that had no
  roll. Found when the rolls were written and the page was said to have none.
- **Going on past a sign with no name.** A lone natural, seen twice in a
  piece and so without a name, took a key back; the bar it stood in was not
  checked and the next was held against the old key. Now a nameless sign of
  the music's size before the first note or after the last leaves the rest of
  its line unchecked. With words counted too it cost 11 bars of the owner's part
  for nothing.
- **Dots by distance alone.** A staccato over a head, the dot of the head
  beside it and the dots of a repeat all stand within two spaces of a note.
- **A tied note's accidental.** It holds over the barline without being
  drawn, so a tied note that no sign in its bar explains is not checked; it
  was "contradicted" at first.

## What went onto the servers, 1 and 2 December 2026

The same two images, each smoke-tested inside itself before its stack was
updated. The last three of the second day:

| what | in-image tests | the owner's part, read again on the server |
|---|---|---|
| dynamics, the last bars, lines filled in the viewer | 1,489 | 410 bars, 246 to check; 58 min |
| words off a scan, rolls, notes, small signs, the page's own drawing | 1,666 | **348 bars: page 3 lost**; 25 min |
| a page that fails is read again | 1,667 | 410 bars, 19 to check, 17 open doubts, note for note the PC's reading; 26 min |

**One page of six was lost on fridge, and only looking found it.** Copisteria
stopped with exit status 1 on page 3, a `page-failed` doubt said so, and the
job was "done". The same page read without fault on this PC with the same
code. The card is shared with InvokeAI, Immich and Viseron, so it may have been
full for a moment; that is a guess, because `CopisteriaRecognizer` kept the
command line and threw away what the engine had said. Now a page that stops
with an error is read once more, then on the processor where it runs on a GPU,
and the error holds the engine's last line
(`engines.CopisteriaRecognizer._run`).

After a deploy, count the bars of a piece read again, not only that it is done.

**Which worker takes a job is whichever asks first.** 58 minutes is the older
machine, 25 the one with the card. To re-read one piece on the fast one, stop
`sheeets-worker-1` on pancake until it is done.

**The benchmarks on everything merged** (2 December, HEAD of the second row):
`roundtrip.py --two` clean 4,827 and photocopied 4,824 of 4,831, unchanged.
Engraved percussion, the 44 tuning pieces, clean: 17,437 of 18,357 (17,361 that
morning). `tools/plant.py`: 3,710 errors planted in the owner's part and 15,232
in the tuning pieces, none still confirmed. The owner's part on this PC:
410 bars, 19 to check, 17 open doubts (246 and 230 that morning), 398 bars
confirmed by the page's drawing. Against the owner's key 1,317 of 1,374, down
from 1,373: 56 notes in bars 25, 27, 28 and 270 were marked right under the
wrong clef, and bar 218 as marked has one head too few. The percussion clef
at the end of bar 23 is on the page.

**Several instruments under each other** (2 December, `viewer.instruments_of`).
A credit each, which Verovio stacks 361 units apart, so a list of six takes
six lines of head; the owner's part stays at 8 pages, and with the long line
gone the title no longer needs a row of its own. The interface asks for it by
name although it is the default: a device keeps a page for a year under its
address, and the bare address is the page from before.

**The sign that repeats four bars, drawn** (2 December, `render.repeats_apart`,
`with_repeat_signs`). The owner read the live part through again: every other
doubt was fine and this was the one thing wrong. Verovio has no such sign, so
its bars are handed over empty and the music font's own character (E501 for
two bars, E502 for four) is put on the middle barline with the number over it,
as the page has it. Notes in those bars are left off the picture only where
they are the repeated bars' own (the file still holds the first engine's copy
of bar 291); other notes are shown, and then, as where the bars come on two
lines, the sign is said in words as before. The doubt is now a settled one.

Drawing a version better did not reach a device that had opened it: pages are
kept for a year under an address that did not change, and nor did it when a
piece was renamed. The index carries `drawn`, a word for how its pages were
drawn, which goes into their addresses, and is itself asked for every time.

## Why the interface was slow (2026-12-02)

The owner: every press seems to wait for the server, and a mark in Proofread
sometimes takes ten seconds. It did wait. On the live server with nothing
running, a mark was 0.15 to 0.4 s and then all the feedback was fetched again:
0.12 s for a piece as read, 0.8 to 1.05 s for one with edits, more with each
saved version. The editor took 4.7 s to open the first time. Each edit drew
the whole score again (0.5 to 1.1 s on this PC). Verovio holds Python's lock
while it lays a score out, so a request of 0.12 s took 1.8 s behind one
drawing. The ten seconds themselves were never measured: the likely case is a
reading running on the same machine at the same priority.

What was done:

- **The screen does not wait** (`app/src/lib/outbox.ts`). A mark, an answer or
  a bar taken is shown at once and sent in order behind it. The next doubts,
  pages and scans are fetched ahead.
- **One page is drawn, not the score** (`server/one_page.py`): a window of
  bars with the clef, key and time in force stated at its head. Each drawing
  says where the next page starts, so no bar can fall between two. A page
  drawn alone may break an overfull line elsewhere than the whole drawing.
- **Drawing is in processes of its own** (`render.draw_apart`,
  `SHEEETS_DRAW_PROCESSES`, 3), and a new version is drawn before it is asked
  for (`server/drawings.py`).
- Feedback is remembered by the files it compares, replies are compressed,
  reads take no write lock, and the worker has `cpu_shares: 64`.

On this PC: an edit 0.16 to 0.29 s, a save 0.18 s, feedback asked for again
0.017 s. `app/tools/press-latency.mjs` goes through the three screens in a
browser with every write held back three seconds: a mark shows in 0.03 to
0.12 s, the next doubt in 0.03 s or less, and the server ends with what the
screen showed. Run it after a change to any of the three.

**Android: the bars came back over the page.** The update test passed and its
pictures showed the clock over the top bar again. Android makes the window
anew when the text size or the theme changes, and the padding had been put on
the first one. It is now put on every window as it is made, which was seen on
Android 14 at the start, after a new text size and after dark mode. An
emulator's home screen that hangs is told to wait.

## What the owner's tablet showed (2026-12-02)

The first version on a real tablet, and four faults no test here could see.

**The staves with no lines.** In the editor, Review and Proofread of every
0.1.2 app the notes stood on nothing; the browser and the viewer were right.
A `<style>` had been added to `app/index.html` for the first moment of the
start. Tauri answers that by adding a nonce to the app's own content policy,
and a nonce cancels `'unsafe-inline'` in the same directive. Verovio writes its
line widths and colours as a `<style>` inside each drawing, which is then
blocked, and a path with no stroke is invisible while a filled notehead is not.
The viewer draws its pages from a blob as a picture, where the policy does not
reach. Found by starting the built app with a debugging port and reading the
computed stroke (`none`); `app/tools/csp.mjs` does that and fails on it.

**White above and below.** The engraving was laid out for an A4 sheet (2100 by
2970) and fitted into a screen of 10:16, which left 5 to 6 per cent empty at
each end and more under an unfilled last line. A page is now asked for in the
screen's own shape: the width is kept (2100, or 1500 for large print), the
height is the screen's in steps of 50, rounded down, and the lines are spread
over it. On a screen of 800 by 1280 the page is 800 by 1276. The owner's part
shows ten lines on its first page where it showed eight.

**A system taller than the page was cut off at its foot**, at any size:
Verovio draws it past the edge and says nothing. `shrinkToFit` makes it fit.

**The whole screen.** An Android WebView has the Fullscreen API and does
nothing with it. The activity's own two bars are hidden instead, and come back
for a moment when swiped in from the edge, over the page, so that no line of
music moves.

The editor on a tablet gave the music under half of the screen, the rest being
the scan and the lists. The music now has 78 per cent of an upright screen's
height and the others open over it.

**Two presses in the viewer's settings, the first lost.** Each was worked out
from the settings in force, and a print size is in force only when its pages
are laid out. The second press within that half second was worked out from the
old ones. They now add to what has been pressed.

The first version of that layout asked the browser whether the pointer is
coarse, and passed in a browser pretending to be a tablet. On Android 14's
emulator the old two columns came back: the app was told of a mouse. A tablet
with a pen or a keyboard cover may be too. `app/src/lib/touch.ts` goes by the
system instead, and `tools/android_stand.py` takes the pictures.

## Everything on the device (2026-12-02)

The owner, with the tablet's network off: everything says it cannot reach the
server. The design is in `docs/apps.md`, "The copy on the device". Measured on
this PC in Edge, told it is the app, against a server of 21 made-up pieces and
one of real size:

- the whole library is 6 MB there (engraving packed to a fifth; a real scan at
  2200 pixels is 0.2 to 0.4 MB a page, so a real piece is several MB). The
  first time took 44 s, nearly all of it the server drawing each piece in two
  shapes; with them drawn, 8 s;
- cold start with the network cut to the library: 0.2 s; a piece never opened
  on the device: 0.4 s;
- eight changes made offline, the page reloaded between them, all on the
  server 5 s after the network was back.

A page laid out in the screen's own shape is drawn when it is first asked for:
4 s for the owner's part on the live server. The server now remembers the last
four ways it was asked (in memory) and draws a new version that way ahead.

## The paper's shape (2026-12-03)

The owner did not want the pages laid out for whatever space there was. Now the
paper is the tablet's whole screen, upright, and stays so when it is turned: an
800x1280 screen is `s2100x3350` both ways (7 pages of a real-sized part, page 1
the same lines lying and upright; it was 7 and 10). The live server's log showed
the owner's tablet asking for `s2100x3250`: the 25 to 40 dots missing are the
strip beside the camera. `screen.width` and `screen.height` say the whole screen
in Android's WebView, also with a camera hole; its `env(safe-area-inset-top)`
was 0, so the plugin tells the page (`--hole`).

## Playback, and which instrument (2026-12-03)

Nobody has listened to these sounds by ear while they were made: everything
here is measured, with `app/tools/hear.mjs`, which records what the player puts
out. The owner's ear is the only check on whether they are the *right* sounds.

- **The recordings' own loudness cannot be used.** Files of one library are each
  normalised, so a soft layer is as loud as a hard one. Each clip is set to one
  loudness and the player does the dynamics.
- **A roll is normalised by its median, not its peak**, and evened out along its
  length: many begin with an accent, and normalised by that a crescendo on them
  got no louder.
- **A hairpin drawn on over the note it arrives at** ended a quarter after the
  *ff* and was taken to *mf*: a swell from *p* to *ff* was 5 dB. It goes to the
  next dynamic now, wherever the hairpin is drawn to: 8 to 10 dB on snare, cymbal,
  tam-tam, timpani, triangle and marimba.
- **Balance**, loudest 0.2 s of the hardest layer, K-weighted: 173 sounds lay
  between -12 and -26 dB. Bowed metal and choked cymbals were brought down 3 to
  6 dB, glockenspiel, crotales, xylophone and triangle up 2 to 3. Egg shakers and a
  closed hi-hat are still 7 under a snare drum, which is what they are.
- **No recording was found** of a bowed glockenspiel (bowed crotales stand in) or
  of a waterphone. One layer only, so no change of colour with loudness: crotales,
  hard marimba, tuned gongs, harp and some twenty others.
- **The words a scan may be believed to say** (`scan_text.LEXICON`) took 532 more
  from the instrument list, of five letters and up: "rail" read for "rall" is why
  no shorter. Engraved pages, seed 41, not used before, clean and photocopied: of
  188 texts on each one more is written right and none less, nothing is invented,
  and "instrument" stays 29 written of 31. Two names are missed both ways.
- **What is asked about.** The first rule asked seven questions of the owner's
  kind of part (442 bars) with two names put in to be asked about; the other five
  were "To Perc.". That is not an instrument and goes back to the staff's own.
  A line is asked about as a name misread at 0.75 alike as a whole: of 26 names with
  a letter or two wrong, one was not found ("Vih."); of 50 other lines of a part,
  "battle", "clock" and "bells up" are asked about.

### Whose line it is, and the sign that repeats bars (2026-12-04)

The owner listened to a real part and reported two things. Neither was in any
figure: every stroke had a recording, and the sound of a wrong drum is as well
formed as the right one's.

**The last name said was the whole staff's.** "Snare" over a groove made the
bass drum's line a snare drum, and after "To Perc." the staff was the part's
*name*, a list of what the player needs ("Glockenspiel, Percussion, Tam-tam,
..."), so the hi-hat's crosses were a tam-tam (about 450 strokes) and the snare
drum's line a tambourine. Now a name is for its own place on the staff
(`sounding._HOME`, `_whose`); the other places keep what was named there
before, else a drum kit's or an orchestra's. An instrument with no place of its
own (triangle, tam-tam, whip) has the place it is written at most. One that is
alone under its name is on whatever line that is, as a bass drum on the middle
line. Four toms on the four spaces are toms; two toms beside a bass drum are
not. `_announced`: "To Tamb." followed by "Tambourine" only says what comes;
the notes between were changed too early. Checked by listing every place, head
and recording under each of 39 namings of that part and reading the list.

Not settled: "Sec." and "l.v." hold until another name, where they are often
for one note.

**The sign that repeats the last N bars** was silent: `<measure-repeat>` was
drawn and not read. `copied` gives each bar under it the bar it is. What the
bar holds itself is not played, being empty or what an engine made of the
sign; a dynamic or a change of instrument of its own does hold. The player
still shows the bars under the sign, not the ones they repeat.

### What the player has, where nothing over the staff says (2026-12-04)

A second real part played 938 of its notes on a piano. Four faults, all in the
words, none in the notes:

- **Names in bold type were tempi.** Where a page sets some words bold, bold
  meant tempo, and this publisher sets "Glockensp." and "Xylophone" as bold as
  "Presto". A line that names an instrument and nothing else is one now
  (`staff_text._names_one`); `sounding._says` takes the files read before so too.
- **A name over the first bar was front matter**, and front matter's words are
  left out wherever they come again: no "Tub. Bells" of the part was written.
  It also made "Percussion 1" an unsure name for the part.
- **The page that lists the players was not read.** `front_read.player_lists`
  reads "Percussion 1: Tubular Bells, Marimba, ..." off a page with no music,
  from a PDF's own text only (a scanned list is not read), and the part's own
  player's list goes into the file as `<score-instrument>`s. Right on all four
  of the parts of one piece that were at hand.
- **"mallets" after a bow** made a glockenspiel a marimba. It is the same
  instrument, struck.

What is played: the last name over the staff; where there is none, the first
instrument with pitches on the part's list, at that instrument's octave.
"Percussion" in the list still means the staff's own places.

The same font keeps a metronome's quarter, eighth and half note under the
letters of other alphabets; before "= 54" they are read as the notes.

## Is the second engine worth its time? (2026-12-04)

The owner had not seen one doubt where the second engine was right, and asked.
Measured on raw readings, before any rule; nothing was changed. A bar is
"right" when its notes are the key's.

**The owner's first part**, its first reading held against the version they
read through (398 of 410 bars confirmed by the page's drawing; it descends
from Copisteria's reading, so it is not a neutral key for the other 12). Of
the 292 bars with notes: only Audiveris right **0**; Copisteria right and
Audiveris wrong or without the bar 129. 143 of the bars that could be judged had an `engines-differ`
doubt: 14 wrong, 129 right. Without Audiveris 2 wrong bars lose their only
doubt and 94 right bars lose a needless one.

**The owner's second part** (no key): 219 open `engines-differ`, of which 167
say Audiveris has an *empty* bar and 29 that it has none. 21 hold two readings.

**With keys**: what a difference names, by Audiveris and by Copisteria's own
second reading (`--detector 2m`), raw `first`, `second`, `again`:

| set | wrong bars | named by Audiveris | named by the second reading | right bars doubted: Audiveris | second reading | wrong bars only Audiveris has right |
|---|---|---|---|---|---|---|
| real piano scans, three unseen hundreds | 686 | 639 | 452 | 866 of 1,683 | 262 | 134 |
| engraved percussion, held-out 3 and 4, clean | 790 | 392 | 585 | 383 of 1,617 | 211 | 87 |
| the same, photocopied | 837 | 377 | 595 | 424 of 1,616 | 225 | 78 |

(A bar with no partner in a reading counts as different where the whole
reading was compared. The 134 cannot be picked out: taking them by any rule
tried is worth about 20 notes in 6,000.)

Cost on a piano system, this PC, median: Copisteria 14.3 s, the small detector
11.2, Audiveris's three readings 57.7: about 70% of the engines' time.

So on percussion the first engine's own second reading is the better witness
at a fifth of the time. On scanned piano Audiveris still names 187 more wrong
bars, at 604 more false alarms.

**Left out by default, and what that costs** (the same day, finished files;
`tools/piano.py --check second|again`, `tools/percussion.py --two [--alone]`).
Copisteria now always reads twice. "Thorough" is with Audiveris.

| set | notes, thorough | read twice | wrong bars named | right bars named | open doubts |
|---|---|---|---|---|---|
| piano, tuning hundred | 5,137 of 5,965 | 5,034 | | | |
| piano, three unseen hundreds | 14,965 of 17,314 | 14,931 | 661 of 705 / 492 of 723 | 976 / 408 | 2,433 / 1,597 |
| percussion held-out 3, clean | 7,200 of 8,538 | 7,180 | | | |
| the same, photocopied | 7,235 of 8,538 | 7,194 | | | |
| percussion held-out 4, clean | 15,764 of 16,941 | 15,476 | | | |
| the same, photocopied | 15,781 of 16,941 | 15,516 | | | |

So 34 notes in 17,314 on piano no rule has seen (the 103 on the tuning hundred
is what tuning on it looks like), and 24 more of every hundred wrong bars with
nothing said. On the owner's first part one note of the 410 bars is lost (bar
347), and the doubt on that bar offers the bar that has it.

Held-out 4 is the dear one: 288 and 265 notes of 16,941, most of them one dense
engraved drum-kit piece (u-kit-05), where the rule that takes Audiveris's fuller
bar did the work; 135 of its crosses are round there too. If a real drum-kit
part reads badly, "Check more thoroughly" is the first thing to try.

**Crosses needed a new witness.** Copisteria has no cross notehead. On a scan
`noteheads.as_printed` wrote one only where Audiveris had a cross on that line,
so a photocopied drum kit read alone came out with every head round (465 of
465 in one piece, 1,300 over the set). Where no second engine has read the
page, three crosses seen on one line of a percussion staff are now enough
(`REPEATED`): held-out 3 photocopied 62 heads wrong of 7,194, with Audiveris 56
of 7,235; clean 27 and 22. One or two on a line are still a doubt.

**A bar Audiveris read nothing in is no difference** (`nothing_read`): with
`thorough`, "(empty)" as its version, or no bar at all, is now said once a line
as unchecked. It was 196 of the 219 open differences on the owner's second part.

## A music font numbered anew on every page (2026-12-04)

The check against the page's own drawing confirmed no bar of the owner's second
part, a PDF printed from a browser. Its music font is embedded once per page
and numbered by first use: the same code is a flat on one page, a head on the
next and a rest on the third. Everything that names a character over the whole
piece was wrong, and not only silent: digits of rest counts and time signatures
were read wrongly and written. What was found, in the order it was found:

- **Characters are told apart by their outline** in a font whose codes disagree
  between pages (`vector.same_signs`; `OWN` codes from 0xF0000). The outlines
  come from `get_svg_image(text_as_path=1)`. Fonts whose codes agree are left.
- **The publisher's order number, set upright in the margin**, was read as bar
  numbers (`vector._sideways` leaves it out).
- **A whole passage in small heads is not grace notes**; one character can be
  all three strokes of a roll, with the pen on the stem (`Signs.strokes`); bar
  numbers of the same family are not tuplet numbers (`Signs.number_size`);
  digits of a text font inside a clef's box are no clef.
- **Rest counts**: the thick line is one thick stroke, not a filled box; the
  digits 0 and 1 stand in no time signature, so they are learned from rests
  whose count the printed bar numbers prove (`ruled._by_the_sum`); a character
  nobody knows beside a known digit gives no count ("13" had been 3).
- **A rest too long in the file** is cut to the drawn count
  (`drawn_bars._shorten`). It was only ever lengthened. `reconcile` had read 11
  over an empty bar.
- **A time signature printed after a line's last barline**, as a warning, came
  back as whole notes over each other with a bar of their own
  (`recognize.engines.drop_warned_bars`). The line then held a bar more than the page,
  `reconcile` gave its counts to the wrong bars, and a bar with a note in it
  became a rest. Over 25,650 lines of cached readings 41 ended so, at most 0.8 of
  a space from the barline and 1.9 wide; the nearest real bar is 2.4 wide and of
  quarter notes. It also happens on scanned piano and on engraved sets.

Together: 618 bars written before, 600 now, and every one of the 64 printed line
numbers is the file's (the page holds 601; the last line is short of one and says
so). The page's drawing agrees with 487 bars, differs from 63 and cannot be held
against about 50; it was 0. Open doubts on bars: 219 differences with Audiveris
before, 43 between the two readings now. The owner's first part: 397 bars confirmed, 398 with Audiveris.

What "differs" names there was looked at on the page and is a fault in the file
each time. The largest group is not fixed: where a silent second voice's
whole-bar rest is printed in the middle of a bar, Copisteria leaves out the
bar's second half (11 bars or more), and it misses heads in dense runs of
triplets. The drawing holds all of those notes.

## What a doubt is about, shown and said (2026-12-04)

The owner could not tell from many doubts what was being doubted. Counted on
their second part (396 doubts): only those on one bar with another version of it
had a picture, and the sentence under a doubt was the reader's own ("adds up to
5/4 of a whole note where the metre asks for 3/4", "D#5@0+0.5 Bb4@1.5+0.25").

- **The place.** Everything needed was already stored with the version: the boxes
  of bars, of words beside the staff and of the title page. Every doubt of that
  part now has a place, but for a handful about the whole piece. All 396 take 4 s.
- **The words.** 192 real details of every kind, from every cached reading, were
  put through `about.ts` and read through by eye. Questions were turned so that
  yes always means the file is right; some had asked the opposite.
- **Looking at the pictures found two faults nothing else could.** The outline
  round words stood half a line too high: a CSS border is inside `aspect-ratio`,
  so the picture behind was 1 % taller than its frame thought. And "flat in the
  file, natural on the page" showed two equal pictures, because the file holds
  the flat without a sign; the excerpt now prints it.
- **A shop's line about the buyer up the margin, and an ISMN, are no doubts**
  (`staff_text._sideways`, `_FOOT`): four of the five unplaced texts of that part.

## The owner's second round on a drawn part (2026-12-05)

The owner played and proofread a part of 601 bars, a PDF with the page drawn in
it, and wrote down bar by bar what was wrong. What each turned out to be:

- **A bar the drawing contradicts is now written as it is drawn**
  (`drawn_whole.py`). Until now `confirm` only said so. The sort of fault: an
  accidental of one note of a chord given to the next note, one of two heads
  side by side lost. Written only where the drawing was read whole, the notes
  are one voice that fills the metre in one way, and the bar as written agrees
  with the drawing when held against it again. Five engraved percussion sets
  with keys, clean PDFs: 259 bars written, 258 of them the key's; notes right
  55,456 -> 55,763 of 60,943. The one that is not is a truncated piece lined
  up wrongly, not a changed bar. Moving the notes along with a corrected clef
  made two right bars wrong, so where only the clef is wrong the notes stay
  (`_stand`). On the real part open doubts went from about 60 to 16.
- **Small notes filling a bar over the player's own whole rest are a cue**:
  another player's music, printed to count by. Written as `<cue/>`, beside the
  rest. The name over a cue is the other player's instrument and changes
  nothing for this one; a cue is played as that instrument, never as this
  player's.
- **Ties**: a curve belongs to the head both its ends are as far from (`EVEN`,
  1.1 spaces); two notes a step apart had every curve counted for both. A curve
  from a head to nothing, 5 spaces at most, lets it ring (`let-ring`), and was
  a tie to a note that does not exist. Against the keys of the five sets: 626
  ties of 850 right before, 662 after; wrong ones 166 before, 168 after.
- **A repeat closed where the page draws no dots is taken out**
  (`drawn_signs.repeats`). It made the whole piece play twice (about 2,400 s
  for 1,173 s). None of the 182 repeats in the keys was touched.
- **Rehearsal marks that are the numbers of their bars, in frames with rounded
  corners**: the frame is drawn as four curves and four lines and was no box
  (`vector._rounded`), and a number was never a mark. They are told from the
  ordinary bar numbers by type or frame, and believed because most of them are
  the number of the bar they stand at (`staff_text.numbers_marked`). 53 of 53.
- **The last line had one bar of four**: the thick stroke of the final barline
  set what a barline is, and the thin ones were stems (`ruled.barlines`).
- **"(dotted half) = (quarter)"** is a metronome with two notes and no number.
- **A tempo in smaller type beside its heading** stood at the bar it was
  printed over, up to three bars late. It is the heading's, and the movement
  begins there (`front_matter.follow_tempi`), not at the first bar of its line.
- **Names over the staff**: "Tamb.", "W.B." and "Bongos" were refused for a full
  stop, or for drum places on the pitched clef the first engine had kept. A
  saucer has no recording that may be given on; it plays a short triangle.
- **A cover page is no failed page**, the shop's order number up the edge of
  each page is no text of the music (`staff_text.sideways`), and "2024-25" in
  the corner is a year.

Not settled on that part: bar 8, where the page itself prints too few beats,
and about ten bars the drawing cannot be read whole in.

## Why the editor was slow, and where it runs now (2026-12-05)

One press was 430 to 540 ms on this PC and 1,350 ms on the server, all of it
work: copying 600 bars, counting every bar for flags, writing both files out to
see whether a page was the same, and laying a page out. A spare copy is now
made between presses, flags are counted once for a state, and only bars that
changed are gone through: about 100 ms here.

The trip and the server's old processor were still in every press, so **the same
Python runs on the device** (`server/desk.py` is shared; `app/src/desk/` is the
worker, Pyodide and Verovio's own WebAssembly). It starts in 2 to 3 s; until
then, and wherever it fails, the server answers. A press shows itself at once
(10 to 90 ms) and the page follows in about 150 ms. Rewriting the editor in
TypeScript was not considered for long: it would be a second set of rules for
what an edit does, and the two would come apart.
`tools/desk_check.py <musicxml>` makes the same edits in both and compares the
pages, the answers and the sound.

## The owner's answers on the last 13 doubts of a drawn part (2026-12-05)

The owner answered every open doubt of the 601-bar part read by 0.5.0: two
"the file is right" (a rest the drawing counts otherwise, a natural the second
reading had sharp), eleven "the file is wrong". What each wrong one was:

- **Bars 496-497, four doubts each.** The first engine missed an eighth rest
  and a rolled eighth, and two eighths, and filled the bars with hidden rests.
  The drawing could not rebuild them because two of its characters had no
  name: a staccato dot and two roll strokes as one character, each seen once
  or twice. A font cut down page by page gives one sign several characters
  whose outlines differ only in where they start. `confirm._same_shapes` now
  moves each outline's pieces to their own box and names an unnamed character
  that is the same shape as a named one, is made only of pieces of a roll's
  stroke character (a stroke, of as many strokes as pieces), or holds every
  piece of a named accidental and two more. Both bars are now the page's,
  written as drawn; their doubts went.
- **Cautionary accidentals in brackets**, "(#)" and "(n)", drawn as one
  character each: two unnamed characters sharing curved pieces three times as
  tall as wide are a bracketed sign and are harmless (it restates the pitch).
- **Fermatas, bars 304 and 380.** 304: the fermata stands over the second of
  two rests of a 9/8 bar and the detector's boxes would not pair with the
  file's rests, one of which the first engine had added hidden.
  `drawn._rest_under` pairs the page's own drawn rests with the file's printed
  ones in a bar of rests only. 380: drawn in a second music font with one
  character, so never named; `drawn._drawn_alone_in` takes the detector's box
  where one drawn character alone, not a letter of a word, stands in it.
  Both now on the rest the page puts them over.
- **Bar 509: not fixed.** The file has E#5 where the page prints E5 (the sharp
  printed after it is the next G's). The drawing reader stops on "a character
  that has no name" in that bar and two guesses at which one (the 0 of the
  bar number, the bracketed sharp) changed nothing; both were taken out.
- **"Xyloph." at bar 508: not fixed.** Placed by the first engine's bars, and
  the last bar of that line is not lined up with the file's.
- **Not a fault, and nearly made one:** the saucer, wood block, bongos and
  tambourine are all written as cues, and that is right. This publisher prints
  another player's cues as small heads under a plain (not bold) name over this
  player's full-size rest; the player's own instruments have bold names. A
  change that called a small-drawn staff "the player's own" was made and
  taken out again. Playback gives each cue the named instrument's sound.

On the part: open doubts 13 -> 4 (509, 554, the unplaced word, bar 8), 601
bars, 53 of 53 rehearsal marks; the drawing agrees with 595 bars, 5
unchecked. Held-out percussion 4, clean, two engines, before and after:
15,831 of 16,941 notes both, one piece one more doubt on a right bar.

## A press in the frame it is made, and notes aimed before they are written (2026-12-05)

The owner, after the device desk: "Editing is much faster, but can be faster
still, still a tiny delay, not like typing a letter speed." Measured per stage
(node Pyodide, the 402-bar timpani part, one page drawn per press):

| stage | before | after |
|---|---|---|
| applying the op | 2-8 ms | the same |
| `model` of the bars sent | 13-30 ms (every part) | only the changed bars, counts kept per state |
| flags | 6-8 ms (whole part) | the changed bars again (`_flags_again`) |
| `one_page.window` + `for_verovio` | 10-14 + 14 ms | one tree, not written out and read back |
| Verovio load / render | 17-22 / 11-13 ms | the same |
| SVG fixing, `Print.page` | ~11, ~80 ms | the same, but in another worker |
| answer | ~325 kB (SVG 175 kB) | quick answer: the changed bars only |
| a part copied (`copy_ahead`) | 41 ms `deepcopy` | 25 ms `_clone` |

What changed is less the numbers than where they are waited for:

- **Two workers**: "edit" without Verovio, which answers `Desk.quick` (the
  changed bars, said, flags, selection) in 5-17 ms in node and 7-25 ms in the
  browser; "draw", with Verovio, which draws the page in 80-100 ms (it was
  100-130). Each keeps its own copy of the edits.
- **Drawn ahead in the frame of the press** (`drawn.foretold`, `ghostsOf`): a
  moved head is translated, a written note is a ghost where it will stand, the
  notes it writes over are dimmed, and anything not drawn ahead is coloured
  as waiting. Every press shows in 0-1 ms; the page lands 94-134 ms after it
  and replaces all of it. Seven notes typed one every 60 ms: each ghost after
  0-1 ms. With the browser's processor throttled four times: shown 2-7 ms,
  drawn 181-232 ms. Before, the page landed 118-159 ms after a press and a
  write or a length showed nothing until then.
- **`Desk.quick` is only an answer where the other bars are read the same**:
  only ops in `QUICK`; the changed bars' attributes and the ends reaching into
  them unchanged, bar 0's (divisions) too; no changed bar inside a joined
  rest; no new voice; the part's reaching things (ties, slurs, wedges, octave
  lines, dashes, brackets, pedals, glissandi, trills) unchanged; the same
  number of bars. Otherwise it answers nothing and the whole preview is
  asked for. A property test (5 seeds of 300 random presses,
  `tests/test_desk_quick.py`) found two stale bars before the reaching checks:
  a slur start after a write over the slur's end, and a tie to nothing taken
  out of a bar not listed.
- `tools/desk_check.py` compares the quick answers too: the same on the
  timpani part, a four-minute piece and a piano-and-percussion part. The
  server's previews are byte-identical to main's.
- A Svelte 5 trap cost the ghosts: an effect that read the `svg` prop re-ran
  whenever the parent's `preview` object changed, and cleared them in the same
  frame. Read it once through `$derived`.

**Note entry** (the owner: "easily navigate in the staff what tune of the note
you want to place and where in the bar"; the coordinator's proposal after
MuseScore, Dorico, Sibelius and Flat.io): while writing, the place under the
mouse or pen is a ghost with a label, "Snare drum · Beat 3", "F♯5 · Beat 2
and". A tap writes on lift; a finger that moves at once scrolls and writes
nothing; held still 380 ms it aims and the note follows it up and down. A
selected head is pulled up or down to change pitch or drum (never sideways).
On a five-line drum staff the places follow `sounding._kit` (`app/src/lib/kit.ts`),
a cymbal's place gets a cross where no head is chosen, up and down go drum by
drum, and each drum is a button in the writing strip. Labels beside each
staff line were not built: half a staff space is about 4 px
on the tablet, so the name is in the aim label and on the buttons instead.
`app/tools/entry-walk.mjs` walks it all in a browser at 1440, 800 x 1280 and
390 wide in both themes.

**Cues are played, as the instrument named over them.** For a while that
day `sounding.sound` skipped them, by the line above that says a cue is not
played. Taken back the same evening: the owner asked to hear the saucer, wood
block, bongos and tambourine of their part, and in that part all four are
cues (small heads under a plain name over their own rest). What playback
never does is play a cue as the player's own instrument. Cues are written
(`cue` op, Q, a button) and drawn by Verovio at 0.54 of a head against 0.72.

**A bar-repeat sign** can be put on bars (`simile`, one-staff parts only, as
the reading marks them); the bar holds the bar before too. Verovio draws the
sign with the repeated bar's count over it.


## Three faults the owner found on the 0.6.0 re-read (2026-12-05)

**A rolled cue lost its strokes in the drawing.** The file had
`<tremolo type="single">` on both cue notes of a real part's bars 496-497 and
playback rolled them; Verovio 6.4.1 draws no stem strokes on any note it draws
small, whether by `<cue/>` or `<type size="cue">` (checked both: the MEI
keeps the `bTrem` and `stem.mod`, the SVG has no E22x glyph). `render.cue_rolls`
gives each rolled cue note an id in the drawn copy and `with_cue_rolls` adds
the engraver's own tremolo glyph (Leipzig E220-E222, also in the device's
`glyphs.json`) on the stem, at 0.75 of the note's size, 1.55 spaces from the
tip as Verovio puts them on a full note, 2.4 on a flagged one to clear the
flag. Looked at beside the full-size version.

**A wrong note looked right.** Bar 509's sixth note was `E` with
`<alter>1</alter>` and no `<accidental>`: playback played E sharp, the main
view drew a plain E (Verovio draws only the `<accidental>` a note has), and the
doubts' small drawings, which run `streams.accidentals`, drew the sharp. The
owner checked the main view against the page, found it right, and took the
doubt drawings for the faulty ones. `render.signs_heard` now runs
`streams.accidentals` on the drawn copy in `for_verovio` (only where a bar has
an alter, a printed sign or a key): on the 601-bar part three notes gained a
sign (37 B flat, 509 E sharp, 574 D natural), 20 ms over the parse
`for_verovio` already does (the parse and write alone are 38 ms). The file's
note is still wrong; the reading's fault there is not found.

**The tempo shown after "eighth = eighth".** Presto quarter = 180, then the
mark over a bar of 3/8 and 3/4 again: `sound()` took the mark's note as what
the music counts in from then on and showed 360 (eighths) until the next mark.
The speed was right. An equation now leaves the count to the time signature
(`_beat`), told again at each change of time: 180 a quarter, 120 a dotted
quarter in 6/8 and 9/8.

## The editor under a finger, with the processor slowed (2026-12-05)

The owner tried 0.6.0 on the tablet (800 x 1280 upright) and in the browser:
the hole of a half note did not select it, a pulled head did not move until it
was let go, the Select/Write switch was hidden and the drum buttons wrote at a
caret nobody could see, a sideways swipe did nothing when zoomed out, the
tools' tab did not follow the selection, and writing, undo, redo and zooming
were slow. No Android device was used here: everything below is Chromium with
`Emulation.setCPUThrottlingRate`, touch emulated, at 800 x 1280
(`app/tools/touch-speed.mjs`, `touch-walk.mjs`). The base was 0.6.0 built from
1b4c62a and served beside this branch, same tools, same 200-bar piece.

| cpu x6, touch, ms after the finger lifts | 0.6.0 | now |
|---|---|---|
| write: first change / its frame / page drawn | 9 / 50 / 503 | 12 / 44 / 419 |
| undo: shown (= drawn) | 287 (450 on a first run) | 21 |
| redo: shown | 326 (500) | 28 |
| pinch: each step's wait for a frame, median / worst | 59 / 190 | 1 / 1 |
| pinch: long tasks over 12 steps | 1,301 | 127 |

Keyboard presses at cpu x4 (`edit-speed.mjs`) are unchanged: shown 1-4 ms, the
page 280-330 ms; seven notes typed 60 ms apart each shown in 3-6 ms.

Where the time went, from CPU profiles at x6:

- **A pinch** set the zoom at every finger move, so the page was laid out at
  a new width and every staff line and head measured again
  (`getBoundingClientRect`, 515 ms of a 1.8 s pinch, the rest layout and
  paint). Now the page is drawn with a CSS scale while the fingers move and
  laid out once when they lift (`touch.pinches`), and a page made larger has
  its places scaled, not measured (`drawn.scaled`).
- **Undo and redo** asked for the whole page again, 290-500 ms with nothing
  drawn ahead. The client now keeps the page drawn for each of the last 16
  states of the history (named by the state's last step, which no other state
  can have), and `components/edit/Sheet.svelte` keeps the last four drawings
  laid out and hidden with `content-visibility: hidden`, so a state seen
  before is shown with no trip, no parse and no measuring. A state never
  drawn (typed through faster than the page) still asks for its page.
- **Keeping drawings beside each other duplicated ids**, and the browser then
  walks the whole drawing for every `querySelector("#id")`: measuring one page
  went to 872 ms. `drawn.measured` now finds every head in one walk. Each
  drawing's glyph ids are renamed apart too, or a `<use>` could draw from a
  hidden page.
- **A write** was already drawn ahead (the ghost); its frame was held back
  when the quick answer came back first and was worked through in the same
  frame (100-150 ms). The editor now waits for the frame with the ghost on it
  before posting anything. The ghost has a stem now: it is meant to look like
  the note, so that the press reads as done.
- **The page drawn after a write** (~400 ms at x6) is the drawing worker plus
  parsing and laying out a 6,000-element SVG; what is left of it is the
  browser's layout and paint, not script.
- A tap at a page edge asked `scrollWidth` on every touchend (a forced layout)
  for the sweep check; it is asked only once a sweep is seen.

The faults that were not speed:

- **A pulled head** was moved by screen pixels in the drawing's own units,
  about ten units to a pixel, so it barely moved until let go. It is now moved
  by half a staff space measured from its staff's lines (`drawn.halfStep`).
- **A tap** is matched to a head by the box round the whole head (at least a
  space either way) grown by 3 px for a mouse or 14 px / 1.2 spaces for a
  finger, nearest box winning (`select.headUnder`), not by the pixel the
  pointer landed on. While writing only a tap on a note's own head selects it:
  beside it is a chord note.
- **Drums**: a drum button chooses what the next tap on a drum staff writes,
  whatever its height ("By height" goes back to the drum tapped); with drum
  notes selected it changes them. The caret-writing buttons are gone.
- **A sweep** sideways (60 px, at least 1.6 times as far across as down, under
  700 ms) turns the page when the page fits the width; the box then also has
  `touch-action: pan-y`. Zoomed in, the page pans.
- **The tab** follows the kind of thing selected (`tools.tabFor`), only when
  that kind changes, so accents put on one note after another stay in Marks.

## One screen for a piece: the baseline (2026-12-05)

**PC, Chromium (Edge) with the processor slowed six times: a regression check,
not the tablet.** The figures that decide are the owner's, from the measuring
page in Settings (`app/src/lib/measure.svelte.ts`). These are the 0.6.2
screens (separate `#/view`, `#/edit`, `#/review`), built from HEAD 1ae9357:
the 0.6.2 screens with only Task 1's measuring probes added, a local server, 800 x 1280, touch, scale 2,
Windows PC. Tools: `app/tools/mode-switch.mjs ... --old`,
`turn-latency.mjs`, `touch-speed.mjs ... 6`; a piece of 160 bars of eighths
made by the tool (200 for `touch-speed`).

Changing mode, on page 3 pinched to 150 % (`mode-switch.mjs --old`, three
runs; the walk fails if it did not reach page 3 at 150 % first). The clock
starts inside the page on the line before the hash change (or the button's
click), so both paths are timed alike; "frame" is the first frame after it,
"last change" the last mutation after it. "Drawings" counts page containers
(`.page`, `[data-page]`, `.paper`) added and canvases, imgs and svgs added
inside a page container or a `.screen` (toolbar and icon svgs are outside and
not counted), plus `data-drawn` changes and canvas resizes. A page holds
several svgs, so it is a size and not a count of pages; it is the same in
every run:

| switch | frame ms | last change ms | drawings | `/api/` requests |
|---|---|---|---|---|
| Play -> Edit | 2-199 | 754-1,085 | 43 | 4: viewer settings, piece, version, `edit/preview` |
| Edit -> Review | 57-75 | 274-351 | 4 | 5 to 9: the original (`scan/1.png`), `view/s…` (3), `edit/desk` (2), settings, piece, version |
| Review -> Play | 15-40 | 609-788 | 10 | 5 to 9: `view/s…`, annotations, settings, piece, version |

Every switch fetches and every one draws again: the first version of this
table said Play -> Edit drew nothing, and that was the counter missing
drawings that are not a new `.page`, canvas or img. Play comes back on the
page it was left on but is fetched again. The one screen's own checks
(`mode-switch.mjs` without `--old`) want none of those requests and no
drawing; the tool exits 1 until Task 12 makes it so.

Page turns (`turn-latency.mjs`, x6, ms from the key): upright, no markings,
frame median 14 / worst 43, after 19 / 55, first turn 64; lying down two pages
9 / 18, 13 / 22; upright with 60 strokes over 3 pages 16 / 38, 21 / 51; six
turns 90 ms apart: median 17-20, worst 29-40. (x1 and x4 rows are in the
tool's output; at x1 every turn is under 8 ms.)

The editor under a finger (`touch-speed.mjs`, x6, ms after the finger lifts,
median): write shown 11, frame 26, page drawn 466; undo shown 30, frame 67;
redo shown 29, frame 55; pinch of 12 steps: each step's wait for its frame
median 0 / worst 7, long tasks 195 ms. The pinch figures sit near the
2026-12-05 "editor under a finger" ones above (write 12 / 44 / 419, undo 21).

Reading these next to the tablet's: the PC has a faster core and a different
GPU, and a slowed processor does not slow painting. A PC figure is never to be
quoted as the tablet's.

**The tablet, the owner's run (2026-12-05).** App 0.6.3-beta.2: the 0.6.2
screens with Task 1's probes. Lenovo Tab M11 (Android 15 WebView, Chrome 158,
800 x 1280 at 1.5, the browser reports 8 GB, which is its ceiling, and 8
processors; Mali-G52 MC2). Median / p95 in ms; open n 3, turn and pinch n 12,
the rest n 6:

| | as it is | no markings | no turn animation |
|---|---|---|---|
| open, cold | 425 / 449 | 577 / 599 | 418 / 422 |
| open, warm | 299 / 306 | 305 / 317 | 300 / 315 |
| turn | 24 / 27 | 22 / 29 | 26 / 38 |
| mode | 536 / 637 | 350 / 1,941 | 357 / 411 |
| write | 626 / 814 | 333 / 624 | 349 / 609 |
| undo | 109 / 266 | 67 / 100 | 67 / 101 |
| pinch | 22 / 120 | 22 / 79 | 22 / 55 |
| empty press (`noop`) | 22 / 23 | 22 / 23 | 22 / 22 |

What it says. The empty press is two frames at 90 Hz (22 ms), and a turn and a
pinch step are already there: the kept picture works on this tablet. Changing
mode is half a second, the gap the one screen exists to close (the gate: within
two frames of `noop`, so about 44 ms). The markings cost about 300 ms of every
written note and about 190 ms of every mode change (626 against 333, 536
against 350): the one screen must not draw the markings again when only the
notes change. Cold open is not slower than with markings off here (425 against
577 on n 3), so read the open rows as noise at that n.

## One screen for a piece: Play on the live drawing (2026-12-06)

Task 9 put Play on the piece's one live drawing (`routes/Piece.svelte`,
`components/piece/Stand.svelte` on `PageStack`). The stand of 0.6.2 turned
canvases of pictures the server drew; this one turns Verovio pages laid out
in the document, about 4,500 elements a page with `<use>` glyphs. Measured on
this PC with `app/tools/turn-latency.mjs` against the baseline above (160 bars
of eighths, 800 x 1280 at 1.5, Edge). **PC figures, not the tablet's.**

As first wired, a turn was far slower than 0.6.2: x6 upright, frame median
226-274 ms against 14, the frame after 439-494 against 19. A Chrome trace
(`disabled-by-default-devtools.timeline.invalidationTracking`) and a
MutationObserver logging large nodes put in or taken out at the key found
four causes, none of them visible in a CPU profile ("(program)"):

1. **Every page's glyphs had the same names.** `Page` renamed a drawing's
   glyph ids with a counter of its own, so every page was `-1`; a page leaving
   re-resolved every `<use>` on the others (8,464 glyph clones put in again in
   eight turns). One counter for the document. x6 frame 226 -> 37.
2. **Each drawing carried a `<style>`**, and one coming or going restyled the
   whole document. Taken out; its fixed rules are written once in `Page`.
3. **The keyed list of pages was in "wanted" order** (the page shown first),
   so every turn moved a whole page's element out and back in (4,379 elements
   restyled and laid out). In the document by leaf now. x6 frame 32 -> 8.
4. **`visibility` and `pointer-events` are inherited**: hiding the page left
   and showing the page turned to restyled every element of both, 18 ms at x1
   timed in the page (moving a page aside, opacity or a clip: 0.2 ms). A page
   waiting is now moved aside (`translate`) on a `will-change: transform`
   layer; without the layer it was worse (x6 after 105 against 67). The desk,
   whose box scrolls sideways, still hides with visibility.

Also: the page a turn brings into reach is built, and the page it leaves
taken out, two frames after the turn rather than in it.

After (x6, median / worst, ms from the key; Task 2's in brackets):

| | frame | after | first turn |
|---|---|---|---|
| upright, no markings | 14 / 24 (14 / 43) | 90 / 133 (19 / 55) | 207 (64) |
| lying, two pages | 9 / 19 (9 / 18) | 15 / 130 (13 / 22) | 163 |
| upright, 60 strokes | 15 / 36 (16 / 38) | 84 / 111 (21 / 51) | 276 |

At x1 every frame is 1-3 ms and the frame after 7-10. **The turn's own frame
is 0.6.2's again; the frame after it is not**: upright it is four to five
times 0.6.2's at x6. What is left is painting and layerizing the page turned
to (about 6 ms at x1 in the trace), which a canvas did not cost. One quick run
of the same build gave 7 / 67, so the after figure moves by about a third
between runs. This is the
gap the measuring page's "Pages as flat pictures" switch exists to decide on
the tablet, where painting is the slow part (the spec's kept-picture rule);
it works in Edge (the measuring page ran every switch, pictures included).
Until the owner's run, the stand draws pages as laid-out music, because Play
measures each page's staves (`Page.staffBoxes`) to put the markings, the
doubtful bars and the bar heard on it, and a flat picture cannot be measured.

The measuring page in Edge on this PC (headless, x1, RTX 3080; not the
tablet), final build: turn median 4-7 ms with every switch, 10 with only the
page shown kept ready; mode Play <-> Edit 97 ms (64-100 by switch: the 0.6.2
editor still opens over the stand until Task 12); open warm 153, 165 with
nothing kept; write 102, undo 17, pinch 8, noop 8. An earlier run had 24
Svelte `derived_inert` warnings: work a page or an open had scheduled ran
after the screen was left (`Stand.measureLeaf` a frame late, the open's
answer); both are dropped once the stand has gone, and the final run had none.

Fix round 1 (review). Opening a set list made every piece's drawing at once:
each one opened the device's editor (one `edit/desk` fetch and one score put
into both Pyodide workers per piece, racing, the last to finish staying) and
drew its first page, and the sixteen-drawing memory rule held per drawing, so
a set list held sixteen per piece. Now a piece's drawing is made only when a
turn can reach one of its pages (`Entries.reach`, from the stand's ready
pages), one at a time; the others' page counts come from their index, as in
0.6.2; only the piece played lays itself out in the device's editor
(`Drawing.focus`), a neighbour is drawn from what was kept or by the server
until it is played; the sixteen are over every drawing (`Drawing.makeRoom`);
and `Desk` puts one score at a time, skipping one a later open overtook.
mode-switch, a set list of three on a fresh tab: 1 drawing, `edit/desk` asked
once (for the first piece), previews only of the first, three indexes (the
first piece's for the device's editor, a count for each of the other two).
Edit and Check opened from a link no longer wait for Play's open: the piece's
row is asked for when the screen is made, the old editor or doubts screen
mounts from the route at once, and the stand opens its drawing the first time
Play is shown (mode-switch: straight into Edit, no stand page in the
document and no drawing made).

**The owner's tablet, 0.6.3-beta.3** (Lenovo Tab M11, Android 15 WebView
Chrome 158, 800 x 1280 at 1.5; the measuring page, which runs every switch
itself). Median / p95 ms, beta.2 (0.6.2's screens) in brackets:

| | as it is | pages as flat pictures |
|---|---|---|
| turn | 49 / 78 (24 / 27) | 27 / 33 |
| open cold | 566 / 709 (425 / 449) | 352 / 390 |
| open warm | 413 / 414 (299 / 306) | 351 / 388 |
| mode | 421 / 651 (536 / 637) | 274 / 760 |
| write | 519 / 901 (626 / 814) | 389 / 656 |
| undo | 85 / 158 (109 / 266) | 86 / 208 |
| pinch | 25 / 106 (22 / 120) | 22 / 115 |
| noop | 22 / 23 (22 / 23) | 22 / 23 |

**On the tablet a turn of laid-out Verovio pages is twice 0.6.2's** (49
against 24 ms, three frames against one at 90 Hz is felt), as the PC's
"after" frame said; turned as flat pictures it is 27, within a frame of
0.6.2. So the kept-picture rule stands: Play must turn pictures and get the
staff boxes for markings, doubts and the bar heard some way that does not
keep the page laid out in the document. "As it is" opens slower than every
single switch (566 cold against 299-414), including ones that should change
nothing about an open (no turn animation 299); the switches run after it, so
part of that may be the first run warming up, and a later run in another
order should say. Mode, write and undo are already better than 0.6.2's;
mode is far from the gate (two frames of noop, about 44) until Task 12.

## One screen for a piece: Edit on the piece's screen (2026-12-06)

Task 12 put Edit on the piece's own screen (`components/piece/EditSurface.svelte`,
`EditPanels.svelte`, `piece/handover.ts`) in place of 0.6.2's editor, and
made Play turn pictures (the kept-picture rule above). Every figure here is
**PC figures (Edge, headless, this PC's processor slowed x6 where said), not
the tablet's**; the owner's run of the measuring page is what decides.

A mode change must draw nothing and ask for nothing. As first wired, Play ->
Edit at x6 was a 565 ms frame. Three causes, each found by trace:

1. **Mounting the editor in the switch.** It is now mounted ahead, moved
   aside (`.editor.resting { translate: 0 -300vh }`), its session made 1.5 s
   after the open when the browser is idle, and the desk's zoom set ahead.
2. **The desk's page laid out again at the desk's zoom.** Edit's page is
   now laid out ahead in its own box (`.deskroom`), transparent under the
   stand, at the size it will have; the stand's pictures are not resized.
3. **What a class change on an ancestor hands down restyled every element**
   (5,541 elements, about 110 ms at x6): `pointer-events`, `touch-action`, and
   `overflow` hidden -> auto on the stage. These are now the same in both
   modes and set on the boxes that do not change (`.room`, `.deskroom`).

After: Play -> Edit frame 28-32 ms at x6, 0 pages drawn, 0 requests; with
`inert` on the resting editor (so its controls are not reached by keyboard or
screen reader twice) 41-54 ms. Edit -> Play 14-15 ms. The measuring page at
x1: mode 21 ms median against noop 14 (inside the gate of two frames of noop).
`inert` is kept; it is the first thing to take off if the tablet's mode
figure is over the gate.

Two faults found by the walks, not by any figure:

- **Play's later pages stopped being drawn** after a reload with every page
  kept. `Drawing.enqueue` kept its pump with `??=`; a pump with nothing to
  await finished inside the call, so a finished pump was kept and every later
  page was handed to it and never drawn. Kept now only while running
  (`drawing.test.ts`, "after a choice taken with every page kept...").
- **Playback went back to the same bar at the foot of a page.** An effect
  that seeked to `barAt?.measure` re-ran on every new selection object; a
  `$derived` of the bar number fixed it.

PC figures, x6, 800 x 1280, touch (two runs):

| | 0.6.2 | this |
|---|---|---|
| write: ghost shown | 9-12 | 6-8 |
| undo shown | 21 | 23-27 |
| redo shown | 28 | 19-24 |
| pinch step's frame | 1 | 0-1 (worst 5) |
| turn frame, upright | 14 | 15 (worst 134, once) |
| turn after, upright | 19 | 25 |
| turn frame / after, scan | | 13 / 22 |

Undo is at the edge of the 10 % gate (23 against 23.1 in one run, 27 in the
other). The measuring page at x1, "as it is": turn 5 ms (p95 18), open warm
186, write 109 (58-62 with any switch, so the first run's warm-up is in it),
undo 17, pinch 14, noop 14; no Svelte warnings, no errors. The 600-bar
piece keeps at most six stand pages in the document.

Fix round 1 (review), 2026-12-06. **PC figures, not the tablet's.**

- **The desk's page was made ready 400 ms after every turn.** Each one laid
  a whole Verovio page out in the document, just outside the frames
  turn-latency timed. Now it is made ready only once Play has stood still
  for 1 s (no turn, no zoom), in `requestIdleCallback` (timeout 2 s), never
  with a pointer down, and only when the page or the zoom changed. After the
  last turn, the desk is ready at +0.5 to +2.0 s. That layout is one or two
  long tasks there: 80 ms at x4 and 122 ms (182 in all) at x6, lying down.
  mode-switch still draws nothing and asks for nothing on entering Edit
  (x6 frame 45 ms).
- **turn-latency now counts long tasks in the second after each turn.** The
  first run, with the desk fixed, found **a long task after nearly every
  upright turn** at x4/x6: median 136 / 240 ms per turn, worst 191 / 341
  (x6, 60 strokes: 226, worst 405). The quick turns' worst at x6 was 303 ms,
  because the long task landed on the next turn. The cause is not the desk
  but the pictures: a page coming into reach is rasterized from its SVG on
  the main thread (`image.decode` + `drawImage`, 11-35 ms at x1), and in
  upright a page that left reach was made again each time it came back.
  The last six pictures are now kept as `ImageBitmap`s (`lib/piece/pictures.ts`,
  about 9 MB each at 1200 x 1920) and put back with one copy (0-4 ms). After:
  **0 long tasks in the second after any turn, in every row** (upright,
  lying, 60 strokes, scan; x1, x4, x6). Quick worst at x6 is 26 ms (60
  strokes: 33), and frame / after at x6 upright is 12 / 24 ms.
- Play laying out a picture's drawing aside for its staff boxes ("staff
  boxes aside", review Minor 5) runs 3 times per open with markings on 3
  pages: 56 ms in all at x1 (largest 26), 86 at x4, 125 at x6 (largest 72).
  It happens once per drawing at the open, not on turns.
- Check's switch (Task 14's) is printed on its own line in mode-switch: 4
  pages drawn, 5 page requests, 8 requests in all.

## One screen for a piece: Check on the piece's screen (2026-12-06)

Task 14 put Check on the piece's own screen (`components/piece/CheckLayout`,
`CheckSidebar`, `SaidPanel`) in place of 0.6.2's Review and Proofread, which
are gone; `#/review/<id>` and `#/proof/<id>` now land on `#/piece/<id>/check`.
Check shows Play's own pictures of the reading (the stand arrangement, not a
laid-out page), with the bar tones and taps worked out from each picture's
SVG text (`stack.svgBoxes`, a scan of the tags the server's `page_boxes`
reads), the original beside it, and one sidebar for the bar and the doubts.
"Correct" (and "Correct this bar") turns Edit's tools on in Check's room, on
the desk's page, with the original and the sidebar kept. Every figure here is
**PC figures (Edge, headless, this PC's processor slowed x6 where said), not
the tablet's**; the owner's run of the measuring page is what decides. It
times Check since fix round 1 ("check", "check-turn": its piece is given an
original of drawn staves, unread, with the reading imported as a version);
the caveat that Check was not timed is printed only if that setup fails.

Entering Check must draw nothing and ask for nothing. It does, because
everything it needs is made ready in idle time once Play's first page is
shown: the `Checking` (doubts, feedback), the bar boxes on the original, the
first doubt's choices, the original's page picture, and the bar boxes of
each stand page (`svgBoxes`, one page per idle callback). The last was found
by profile: parsing the pages' SVG at the switch was 36 ms of a 134 ms first
entry at x6; done ahead, the first entry is 80 ms in the same profile.

mode-switch at x6, 800 x 1280, touch (Play -> Edit -> Check -> Play, page 3
at 150 %), last runs:

| switch | frame ms | last change ms | drawn | `/api/` requests |
|---|---|---|---|---|
| Play -> Edit | 38-49 | 23-26 | 0 | 0 |
| Edit -> Check | 46-64 (84-153 before the boxes were made ahead) | 44-61 | 0 | 0 |
| Check -> Play | 34-40 | 34-38 | 0 | 0 |
| 0.6.2 Edit -> Review (baseline) | 57-75 | 274-351 | 4 | 5 to 9 |

Entering Check on a piece read with doubts (Play -> Check): 0 drawn, 0
requests, once the device's editor has started (below).

Faults found by the walks, not by any figure or unit test:

- **The piece screen did not open at all** ("Maximum call stack size
  exceeded" in Svelte's `mark_reactions`): `entry` comes from
  `stand.place()`, the stand's pages read its `check` prop, and the prop was
  `mode === "check"`, which comes from the entry. A `$derived` cycle; the
  prop now comes from `$state` set in an `$effect.pre`.
- **Undo went back past every choice made in quick succession**
  (`press-latency`, server held back 3 s): four takes pressed before the first
  was made all kept the first version as their parent, because the entries of
  later choices were replaced by copies and lost the identity their own save
  looked for. The screen said "Undone: bar 7" and the server went back to the
  reading. Entries are now changed in place (`checking.test.ts`).
- "Undone: ..." was wiped when the version came back through the host (the
  doubt selected again cleared it).
- A place the server knows no page for (`page` and `box` null,
  `evidence._bars`) threw on every frame in the app offline, because Check's
  sidebar is now made ready behind Play.
- Entering a mode before the device's editor has started (Pyodide, 2.2-2.6 s
  from a reload on this PC, asking nothing meanwhile) fetches `edit/desk`
  and the index at the switch, as it always did for Edit. The walks now wait
  for the editor's first request before timing a change.

Other PC figures:

- press-latency (x1, 1280 x 900, every write held back 3 s): Check opened
  3.6 s (all reads go through); a bar marked right or wrong shown in 12-21
  ms; a doubt taken or answered and the next one shown in 12-16 ms; an undo
  of a take reaches the server 3.3 s after the key (one held write).
- turn-latency after the change (Play, x6 upright): frame median 16, worst
  24; after 29 / 40; 0 long tasks after any turn. In mode-switch, six
  turns by key at x6: Play 2-17 ms to the next frame, Check 9-34 (first 17
  and 34 in two runs): Check's turns are the slower, by the tones drawn over
  the page turned to. The gate for a turn in Check (within a frame of
  0.6.2's, about 27 ms) is the tablet's.
- Upright with "Correct" on, the music had about 140 px of the 1280 between
  the original (30 %) and Edit's tools and the sidebar. Fix round 1 (the
  controller's ruling): correcting upright or under 700 px, the sidebar folds
  to its top part (the bar, its doubt's choices, its facts), the list behind
  the fold control, at most what leaves the music's room half the screen
  (42 % with the list open). proof-walk, 800 x 1280: the room 642 px of 1280;
  of that, Edit's strip and the Bars panel take about 290, so about 350 px of
  page show between them.
- Walks on made-up pieces: `tools/walk-pieces.mjs` now also makes a
  "checked" piece (given a worker token): doubts offering the second
  reading's bar, one about a page, two asking which instrument. Its bars
  have no boxes on the original (that needs the first engine's page
  readings), so the walks answer `/bars` with boxes of the drawn staves where
  the server has none (`boxesWhereNone`).

Fix round 1 of Task 14 (review), PC figures (Edge headless, this PC; x6
where said), not the tablet's:

- **Turns in Check were re-toning every ready page at every turn**: the
  drawing's `origins` array was a new one each turn, so the overlay function
  Check hands the pages changed identity and every page worked its tones out
  again (spans x doubts each). The array is now kept while its contents are
  the same, and a tone is worked out once per stored bar. mode-switch, six
  turns by key at x6: Check 10 17 13 7 7 7 ms to the next frame (9-34
  before), Play 4 6 26 6 12 6. turn-latency (Play, x6 upright): frame median
  14, worst 25; scan 14 / 22; 0 long tasks after any turn.
- **`inert` restyles**: toggled on Check's layer with 150 doubts (1,395
  elements), 1.8 ms at full speed on the PC (median of 20, a forced style
  read after each toggle); `aria-hidden` 0.00. Check now rests by
  `translate` and `aria-hidden` alone, and a control reached by Tab while it
  rests is blurred (`keepOut`). mode-switch x6: Play -> Edit 52 ms, Edit ->
  Check 56, Check -> Play 43; 0 drawn, 0 requests.
- The measuring page in Edge (x1, 800 x 1280), run to the end, no page
  error: check (Play -> Check) median 10-19 ms by switch, 15 as it is;
  check-turn median 4-8 ms (p95 14-45); turn 5-8; mode 21-24; noop 14.
- The wide layout's page was cut sideways where the room is narrower than
  the page sized for the screen: 1280 x 1000 and 1400 x 1200 (not 1300 x 830,
  1440 x 900 or 1920 x 1080, where it fits). The pages are now scaled to the
  room (0.82 and 0.74 there), worked out once on entry from the room's
  insets; scaling the room itself shrank its own clip with it and cut the
  page again, so the scale is on the pages inside it. A tap still chooses
  the bar under it.
- After a choice that moves bars, Check waits for the new version's row; a
  failed fetch of it was swallowed and the screen stayed busy. It is fetched
  again (1, 2, 4, 8, 16, then every 30 s) while still wanted. The original's
  bar boxes now say which version they are of and are fetched again when the
  entry's version differs.
- "Read the original again" is followed on the piece screen as the old
  Review followed it ("Reading again · Queued" in the bar), and the new
  reading is shown when it is done; a reading already going when the piece
  opens is followed too (checked against the walk server with a made-up
  worker result).

## One screen for a piece: Edit and Check on a set list's entry (2026-12-06)

PC figures (Edge headless, this PC), not the tablet's.

- On a set list the modes are those of what is on the stand
  (`modesFor(entry.piece)`): the card before a piece is only played, and
  Check's pedal keys turn only inside its piece (a turn onto the card would
  have dropped Check to Play). Edit and Check use the entry's own drawing and
  session; the address is `play/<list>/<entry>/edit|check`, and back in Play it
  is the set list's as it was opened.
- **Edit is made ready for an entry in idle time, never on a turn.** Before,
  Edit's session and the desk's page followed the entry on the stand at once,
  so a turn onto the next piece of a set list unmounted Edit and put the next
  piece's page on the desk (a Verovio page laid out) in the turn's frame. Now
  the entry Edit is ready for (`edited`) moves with the desk's page, once Play
  has stood still for 1 s and the device is idle, or at once when Edit is
  entered sooner. mode-switch `--setlist`: Edit on the second piece after
  3.5 s still, 0 drawn and 0 requests; at most one drawing a piece.
- **Resting Edit and Check without `inert` and without a trap**
  (`lib/piece/pastlayer.ts`). Task 14's guard sent focus back to
  `relatedTarget`, so forward Tab never got past a resting layer, and with no
  `relatedTarget` focus fell to the body. Focus that Tab brings into a resting
  layer (`aria-hidden="true"`) now goes on to the next control after it, or
  the one before it for Shift+Tab, round the document's ends. The editor's
  `inert` went the same way (about 15 ms more at x6 at the switch, Task 12).
  mode-switch: 30 Tabs in Play reach 13 controls, none in a resting layer,
  none the body.
- mode-switch `--setlist`, x6, 800 x 1280, touch: -> edit 34 ms frame, ->
  check 57, -> play 42; 0 drawn, 0 requests. Turn frames by key, Play 29 60
  11 32 16 39, Check 2 11 11 7 9 7.

## One screen for a piece: the owner's beta.5 run and what it led to (2026-12-06)

**The tablet, the owner's run of 0.6.3-beta.5** (3ea079d; Lenovo Tab M11
TB330XU, Android 15 WebView Chrome 158, 800 x 1280 at 1.5, 8 GB, 8 cores,
Mali-G52 MC2). Median (p95) ms; the switches still ran one after another,
"As it is" first:

| probe | As it is | page shown only | laid out | no markings | no animation | nothing kept | server-drawn |
|---|---|---|---|---|---|---|---|
| open-cold | 845 (1050) | 397 | 390 | 485 | 417 | 502 | 383 |
| open-warm | 635 (657) | 394 | 397 | 406 | 397 | 475 | 482 |
| turn | 25 (139) | 30 (79) | 52 (70) | 29 (94) | 32 (83) | 29 (39) | 29 (51) |
| mode | 89 (360) | 79 (109) | 109 (129) | 67 (108) | 69 (134) | 86 (148) | 65 (141) |
| check | 50 (79) | 47 | 103 | 45 | 63 | 53 | 48 |
| check-turn | 23 (138) | 43 (57) | 51 (135) | 35 (61) | 34 (51) | 26 (75) | 33 (58) |
| write | 580 (837) | 371 | 362 | 352 | 401 | 339 | 268 (631) |
| undo | 76 (123) | 71 | 73 | 63 | 69 | 72 | 87 (241) |
| pinch | 23 (67) | 22 | 22 | 23 | 22 | 22 | 22 |
| noop | 22 (23) | 22 | 22 | 22 | 22 | 22 | 22 |

Against 0.6.2 (turn 24, open cold 425, warm 299, mode 536, write 626, undo
109, pinch 22): the turn gate is met (Play 25, Check 23); the mode gate (two
frames of `noop`, about 44) is not, 89 median and 360 p95, six times better
than 0.6.2. "As it is" is the slowest row for open, write and the tails even
where nothing it switches could matter (write 580 against 401 with only the
turn animation off). The owner, in words: Check slow to open the first time
from Play and fast after; "Edits still take quite some time to apply".

### A. The measuring run takes turns

The run tried each switch's probes one switch after another, so whatever the
device warms up (the first layout of each screen, the editor's first answers,
the browser's caches) fell on the first switch. **The same on this PC** (Edge
headless, x1, 800 x 1280 at 1.5; PC figures, not the tablet's), run before
the change: "As it is" write 131 ms against 64-69 for every other switch,
open cold 226 against 172-217, mode p95 101 against 14-25. Now one round
tries every switch once, in an order turned by two places each round (no
switch keeps its place or is first twice), after a warm-up round whose
samples are thrown away; each switch gets the same samples over three rounds
as one long turn gave (open 3, turn 12, mode 6, check 3, write 6, undo 6,
pinch 12, noop 6), and the results read as before, with one line saying the
order. After, same PC: write 72 against 65-70, open cold 185 against 174-213,
mode p95 15 against 14-30. So the tablet's "As it is" row was mostly its
place in the run; the next tablet run is the first whose rows can be read
against each other. A run is now about 140 s on this PC (106 before).

### B. The first entry into Check, and into Edit

The owner: Check slow the first time from Play, fast after. On this PC (Edge
headless, x6 CPU, a freshly loaded scanned piece, from the press to the mode
shown and a frame; PC figures) before the change, three loads: the first
Check 226-284 ms, the second 141-151; the first Edit 149-169, the second
97-108. A CPU profile and a trace of the first and second entries
(`--minify false` keeps the names) found four parts in the first Check:

- **Script that runs only the first time, about 40 ms**: each span's tone and
  rectangle (`pageSpans`, `spanRect`, `toneOf`) for the pages shown, and the
  bar list Check reads. Now worked out in idle time with the bar boxes
  (`stack.spannedOf`, kept per page's boxes and end; the idle loop in
  `Piece.svelte` also tones each span), and the bar list's derived is kept
  connected by an effect so it is not worked out again at the entry.
- **A major garbage collection, 45-84 ms, inside the press**, of the kind
  "external finalize": the script heap was 9 MB, so Blink's own memory (the
  page pictures, about 9 MB each as bitmaps) started it. It is the first
  major collection after the open and lands on whatever is pressed next.
  Script cannot move it. Calling `gc()` before each entry (`--expose-gc`) to
  see past it made every entry slower, so it is no way to measure either.
- **After that collection, the SVG documents of the pictures made at the open
  are taken down**, about 107 ms each at x6 under tracing (`Frame::Detach`,
  about 5,500 layout objects each). An `Image` made from an SVG keeps its
  document alive until a major collection; clearing its `src` does not hasten
  it (tried). This is after the frame, so it costs the next frame, not the
  entry as timed.
- **The scan's first decode**, 31 ms on a raster thread.

In Edit the first entry laid the desk page out and measured its geometry
(`measured`, a forced layout, about 40 ms of script). The desk page is now
measured in idle time as soon as it is drawn (`Page` `ahead`, on the desk
only).

After, same PC and method, three loads: the first Check 189-258 against
140-173; the first Edit 120-123 against 100-105. In `mode-switch.mjs`, which
now times both on two fresh loads and holds them as checks: Check 194, 228
then 140, 149; Edit 131, 126 then 107, 115. Edit's gap is gone to the noise
(the check: within 50 ms of the second). Check's is about halved and what is
left is mostly the collection, which the check allows for (within 150 ms of
the second, and nothing fetched). The tablet will say whether the collection
is as large there; if it is, the next thing to try is making fewer pictures
at the open (or bitmaps closed as soon as drawn) so there is less to collect.

**The review: that check passed on the code before the change, and the
collection story did not hold.** Run on the build before B (55291a2), the
checks above passed: 150 and 50 ms are wider than the gap B closed. And if
the first collection fell on whatever came next, turning a page first should
have taken it off the first Check. `mode-switch.mjs` now loads the piece
four times, and on two of them turns a page forward and back before
entering Check. Same PC, x6, every build with the device's editor (see D's
third correction: the first runs of this were made on builds without it),
first Check / second Check per load, and the middle of the four loads' gaps:

| build | plain loads | page turned first | middle gap | Edit gap |
|---|---|---|---|---|
| before B (55291a2), run 1 | 136, 136 / 114, 119 | 132, 168 / 110, 119 | 21 | 55 |
| before B, run 2 | 134, 138 / 117, 115 | 144, 134 / 109, 110 | 24 | 32 |
| before B, run 3 | 145, 128 / 130, 107 | 160, 140 / 108, 102 | 29 | 39 |
| after B and C (9b7f2a6) | 128, 125 / 99, 96 | 136, 163 / 92, 105 | 36 | 6 |
| after this round, run 1 | 120, 119 / 102, 95 | 114, 122 / 102, 92 | 21 | 8 |
| after this round, run 2 | 155, 119 / 104, 99 | 121, 117 / 94, 93 | 26 | 1 |
| after this round, run 3 | 128, 117 / 101, 101 | 116, 119 / 149, 100 | 17 | 12 |

The turn is an ordinary turn (29-37 ms, two frames) and the first Check
after it is as far above the second as without it. So nothing is moved
onto the turn, and which press takes a collection, if any does, these runs
cannot say.

Edit's gap tells the builds apart (32-55 before, -8 to 20 after over six runs), and its check
is now 25 ms on the middle of the loads' gaps. Check's does not: both
firsts and seconds came down by about 15 ms since B and C, and the gap
left, 17-36 on either side, swings as much as what B took out. So the
check holds what B did instead: `stack.spannedOf` leaves a performance mark
each time it works a page's spans out, and every Check entry must find them
worked out ahead (3 pages) and work out none itself. The build before B
fails it (it has no such work ahead), and so does this build with the idle
loop in `Piece.svelte` switched off, where the first Check comes out at
214-272 against 96-102, a middle gap of 152 ms: the work B moved is still
worth about 115-150 ms at x6 on today's code, it is only that the code
before B did less of it at the entry. Check's time is held to 50 ms as a
guard (that switched-off build fails that too).

Fewer pictures at the open was not tried: with no collection shown to be
what is left, there was no figure for it to move.

### C. The mode switch's tail

Tablet: mode median 89 ms, p95 360, against a gate of about 44 (two frames
over the empty press). Traced on this PC at x6 (PC figures), press by press,
with the script profiled. Two switches did work that had nothing to do with
the mode being entered:

- **Every entry into Check, and every way out of it, made Edit's whole
  toolbar again** under the resting editor: the bar snippet chose between
  Edit's own bar and Check's strip on `mode === "check"`, so it flipped on
  each change of mode although Edit was resting. 23 ms of a 70 ms entry's
  script. It now flips on `editingInCheck` (correcting a bar in Check), which
  is when the strip is wanted.
- **Every return to Play made Play's bar again** (`{#if active && ...}` round
  it): 24 of the 34 ms of script in Edit -> Play. The bar is now kept while
  another mode shows, moved aside (`translate`), `aria-hidden`, and focus
  that reaches it is moved on (`pastlayer.keepOut`), as the resting Edit and
  Check layers already were.

After, same PC and trace: Play return about 90 ms against 120-140 before,
later Check entries about 112 against about 150. In `mode-switch.mjs` (x6,
frame after the press): Check 78 -> 48, Play 53 -> 25, Edit 43 -> 44; later
Check entries on a fresh load 140-149 -> 110-115. The measuring run at x1, where a
switch is already near a frame, barely moves: mode "As it is" median 14 -> 12,
p95 16 -> 13.

What is left in a switch is mostly rendering, about 85-100 ms at x6:
pre-paint 16 + 12, paint 20 + 18, layers 11-14, because a switch changes
which large layer is shown. `will-change: transform` on the resting layers,
or on the desk page, changed nothing measurable and was not kept. Major
collections also land on switches now and then (the same "external finalize"
kind as in B), and on a slower device that is the likeliest source of a
360 ms p95; only the tablet can say. The walk itself had leaned on the old
behaviour: with Play's bar away after turning, its timed press found the mode
button in the resting Edit layer's bar, which no person can press. It now
brings the bar with a tap before the clock, and never presses a button
inside an `aria-hidden` layer.

### D. Where a written note's time goes, and what was cut

The owner: "Edits still take quite some time to apply." All figures here are
this PC's (Edge headless, x6 CPU, 800 x 1280 at 2, touch), not the tablet's.

**A correction first.** The first version of this section said nothing of
size was spent on Play's pictures, because the stand's pages are frozen while
the desk shows. That was measured on a piece entered from Play. On a piece
opened straight into Edit (as `touch-speed.mjs` and the measuring run open
it, and as a reload in Edit does) nothing was held when the desk came up, so
nothing was frozen, and the stand's page written on was drawn again as a
picture at every write: an image of the page decoded and painted, about 160
ms of the main thread at x6. It was the largest single part of a write there.

**And a second: "drawn" was not the page on the screen.** `touch-speed.mjs`
timed "drawn" at the moment the new drawing went into the document, before
its style, layout and paint. It now also says "painted" (the task after the
frame that follows), which is the figure to read; moving work after the
insertion lowers "drawn" without showing the page any sooner.

Where a write's time went before this round, traced (a 200-bar piece of
eighths, opened in Edit; the figures are under tracing, so larger):

| part | ms (x6) |
|---|---|
| the press's own frame, with the draw-ahead | about 55 |
| the edit posted to the workers, after that frame | at 60-90 |
| drawing the page in the device's worker | 190-240 |
| the answer handled: parse 63-79, style forced by measuring 117-129 (5,524 elements), layout 21, script about 85, a major GC 0-87 | about 300-420 |
| the stand's picture of the page: its image decoded (style 93) and drawn (70) | about 160 |
| pre-paint, paint and layers | about 50 |

What was done, each its own commit, each build measured on the same server
and the same kind of piece, the six builds taking turns, two rounds
(`touch-speed`-style runs of 12 writes, the median; "painted" from the lift):

| build | frame | drawn | painted | what changed |
|---|---|---|---|---|
| before the round (eae60c6) | 41-42 | 407-441 | 763-809 | |
| a. markings laid out by the index | 41-48 | 443-484 | 761-881 | nothing here: the walk's piece has no markings |
| b. posted at the press | 47-48 | 378-388 | 713-724 | the page put in 30-60 ms sooner |
| the stand's page frozen | 46-48 | 372-385 | 427-436 | the picture no longer made |
| c. measured after the frame | 38-49 | 212-234 | 389-437 | "drawn" mostly (see above) |
| d. only the changed bars put in | 34-41 | 188-195 | 247-255 | |

**A third correction, to this table.** Its first version gave the first
three builds as 1,042-1,138 painted. Those three had been built in a
scratch checkout, which lacks `app/public/desk` (the device's Python, made
by `npm run desk` and ignored by git), so every write in them went to the
server and nothing said so but a console warning. Rebuilt with it, and run
in turns with the others, they are the figures above; the rest of the
table was already right. The first-entry figures for B's review (in B,
above) were redone the same way.

- **a. Markings** (`places.svelte.ts`). The layout of the markings was keyed
  on the drawing's state, which every write changes, and the pages a write
  keeps came back as new objects, so their staves were lost and every marked
  page was measured again on the way back to Play (a picture laid out aside,
  85-130 ms each at x6 in `turn-latency`). Now the measure is kept by
  drawing and page (a page held over an edit lends its measure to its copy),
  the index stays the same object while no staff box changes, and the
  layout is keyed on that object. A write that moves no staff places
  nothing again. The walk's piece has no markings, so this shows in no
  figure above; the unit tests hold it.
- **b. Posted at the press** (`EditSurface.act`, `EditSession.quickly`,
  `drawSoon`, `Desk.post`'s `after`). The workers sat idle through the
  press's frame. Now both questions go to the device's workers at the press
  and their answers are taken after the frame, so the frame still holds only
  the draw-ahead. Asking the server's half of the race at the press as well
  made the press's frame later, 82-92 ms against 55-61 over three runs each
  (its request is work on this thread, and the local server draws on the
  same PC); so the server is asked once the frame has come. With that the
  frame is unchanged (58-59 against 53-56) and the page is put in 25-50 ms
  sooner in `touch-speed` (471-517 against 518-526); in the 12-write walk
  in turns, 30-60 ms sooner drawn and 40-90 sooner painted.
- **The stand's page frozen** (`PageStack.nowOf`). A stand page first drawn
  while the desk shows keeps that first drawing until the stand shows again,
  as those present when the desk came up already did. Painted fell by about
  290 ms (713-724 to 427-436), the largest of the cuts.
- **c. Measured after the frame** (`Page.present`, `later`, `fresh`). A
  drawing new to the page is measured in the task after its first frame;
  until then the overlays stand where they stood, and a press, a hover while
  writing, a foretold note or anything that asks where things are measures
  first, so nothing is placed by the drawing before. The forced style moved
  out of the handler into the frame, and the measuring (about 60 ms of
  script at x6) after it; drawn fell by about 150 ms and painted by 0-40,
  because the style pass still comes before the paint.
- **d. Only the changed bars put in** (`patch.ts`, `Page.patched`). Where the
  new drawing is the old one with some bars different, only those
  `g.measure` groups are parsed and put in, with any glyph the old drawing
  lacked added to its `<defs>`. Verovio names everything the editor does not
  (systems, staves, layers, stems, beams, barlines, milestones) afresh at
  every drawing, and nothing refers to those names, so they are left out of
  the comparison; without that no two drawings ever matched. Anything else
  that differs lays the page out whole, as before: the frame round the bars
  (a system moved up or down, a bar moved to another system, the page's
  headings), a glyph drawn differently, other bars or another order, an id
  twice, more than half the bars. On real drawings: a pitch changed patches
  one bar; a quarter over two eighths moved the first system down (every bar
  moved) and a whole bar of rest moved a bar up a system, and both are laid
  out whole. In the 12-write walk 5 writes of 8 were patched, 26-48 ms each
  at x6. Undo and redo go through the same path (the drawing shown is put
  right back), and a page patched four times, undone twice and redone once
  was the same, pixel for pixel and in its drawing's text, as the same state
  laid out whole after a reload.

`touch-speed.mjs` (its own piece, 4 writes, from the lift), before the
round and after it, three runs each in turns, PC x6:

| | write: frame | drawn | painted | undo: shown | painted | redo: shown | painted |
|---|---|---|---|---|---|---|---|
| before (eae60c6) | 38-47 | 469-527 | 829-869 | 30-35 | 96-105 | 30-35 | 99-105 |
| after this round | 43-51 | 236-252 | 415-443 | 42-49 | 100-110 | 42-51 | 109-111 |

Undo and redo were already quick (a page seen before is put back) and stay
so; their first change on the page now comes about 10 ms later at x6, not
looked into (painted barely moves). The measuring
run in Edge at x1, run to the end (139 s, nothing said wrong): write 49-55
ms over the seven switches, against 65-72 before the round.

**Not done, and why.** Drawing less (one system, not the page) needs Verovio
to draw part of a page, which it does not; the worker's 190-240 ms is now the
largest part of a write that patches. Drawing on the server: the tablet's
"server-drawn" write (268 against 580) is not evidence for it. That switch
sends only Play's pages to the server; the edit's own page is raced as
always, and the write row fell with the order the switches ran in (580, 371,
362, 352, 401, 339, 268, server-drawn last). On this PC, interleaved (x1),
write "As it is" 66-72, "server-drawn" 65-68. The next tablet run, which takes
turns, will say whether there is anything in it.

### E. The original or the reading, at every size

The owner: "I want both portrait and landscape to have the original/reading
toggle instead of showing both at the same time." Check's layout
(`CheckLayout.svelte`) had three shapes: the original 31 % beside the music
and the sidebar on a screen 1280 x 821 or larger; the original 30 % above the
music upright from 700 px; the swap only lying smaller and on phones. Now
every size shows one of the two in the music's place, with the "Original" /
"Reading" swap above it; the sidebar stays where it was (right when lying,
under the music when upright, folding to a line under 700 px). Correcting
upright, the sidebar folds to its top part as on a phone: the music's room
was 797 of 1280 px in proof-walk (at least half the screen, the ruling on
review I3). The walks now check, at desk, upright and lying, that the
original is not shown beside the music, that the swap shows it in the same
place with the sidebar right or under it, and that mode-switch shows the
original before tapping a bar on it.

### F. A doubt that looked hovered on a touch screen

The owner, upright: "It highlights the bottom visible doubt in the list as if
my cursor was hovering over it; if I scroll it moves to whichever doubt is
visible latest in the list." The cause is the browser's hover, not the app:
after a tap the browser keeps a hover where the finger was, and after a scroll
it puts the hover on whatever is now under that place (a pen held over the
glass hovers too), and every list row and button here drew `:hover`. Shown in
touch-walk on this PC (800 x 1280, touch, a pointer sent where the browser
keeps it): after a tap near the bottom of the list and a scroll, row 3 looked
hovered; after another scroll, row 4. Now no hover look is drawn on a touch
device (`html.tablet`, `lib/touch.ts`): `app.css` and every component's
`:hover` rule go through `:where(html:not(.tablet))`, which keeps each rule's
weight as it was. touch-walk checks that after a tap, a scroll and a pointer
over a row no row but the picked doubt looks different from the rest.

### G. Check's sidebar made compact

The owner: "We can do a lot of work on compressing the doubt and check
sidebar, for example the two reading comparisons side by side instead of
above each other, make the right wrong etc. buttons smaller." Done in house
style (`Design-Principles`, sections 0, 2.4, 5, 6.3-6.5, 7.6, 7.9, 7.16):

- The versions to choose between stand side by side wherever the place they
  are in is 320 px wide or more (a container query on the doubt's work area,
  so the sidebar, the phone and the larger view each decide for themselves):
  each bar then about 150 px wide or more. Stacked below that. The version's
  line ("Right as it is", "Put this in the reading") is on a line of its own,
  so the two bars stay level. "In the reading" and "Second reading" of a
  doubt with nothing to choose go side by side the same way.
- Every answer button, the field and "Correct this bar" are a button's
  height (`--h-button`, 32 px at web scale) with a mouse, and the house's
  touch row (`--h-nav`, 38 px) on a touch device (`html.tablet`); they were
  40-48 px, and 46 on a tablet.
- Tighter: padding 8 by 14 px in place of 14 all round, the bar's answers no
  longer padded twice, list rows 6 px over and under (8 on a tablet: two
  lines of text keep a row above 38 px), the list's head a panel head
  (`--h-panelhead`), and the 2 px line under the top part 1 px (the house
  has no 2 px lines but a selected card's).
- The original's own head ("ORIGINAL", its zoom and pages) is gone: its
  tools sit at the right of the swap's row while it is shown, which gives
  the original 44 px more of the screen.

Screenshots before and after at 800 x 1280, 1280 x 800, 390 x 844 and
1440 x 900, dark and light, are kept outside the repository for the owner.
Measured off those pictures (upright, dark): from the bar's name to its
doubt's title 198 px against 249 before.  The two versions stood side by
side before only upright, where the sidebar is the screen's width (800 px);
now they do lying (a 435 px sidebar), on the desktop (440 px) and on a 390 px
phone too.

### H. A pen taken out in Play draws at once

The owner: "In play mode, if I take out my stylus and start drawing on the
page, it should immediately switch to the drawing mode automatically and
start drawing." In Play a press whose `pointerType` is `pen`, with no tool in
the hand and a page that may be drawn on (`viewer.penPicksUp`), picks up the
pen (the pen as last set) in the same `pointerdown`, and that press goes on
to draw: its first point is the stroke's first point. A finger still turns,
scrolls and pinches, and once a pen has been seen it no longer draws (as
before). The tools' bar shows from that press.

One thing had to change for it: the tools' bar takes room from the page, so
the page shrank under the pen as it was set down (touch-walk, 800 x 1280:
800 px wide to 725, 38 px to the right, within 300 ms). Each later point of
the stroke was then aimed at music that had moved. While the stroke that
picked up the pen is drawn the bar is laid over the page instead
(`PlayTools` `over`), and it takes its room once the pen is lifted; the
stroke, kept by the music it was drawn on, moves with the page. touch-walk
sets a synthetic pen down (`Input.dispatchMouseEvent`, `pointerType: "pen"`),
holds it 300 ms, draws across 0.3 to 0.6 of the page's width and checks: the
pen picked up, the bar shown, one stroke, the page unmoved while the pen was
down, the stroke from 0.299 to 0.601 of the page's width, and a finger after
it turning the page and drawing nothing.

### I. A choice or a version made current on another device's save

Before, the app asked for the piece (`GET /api/pieces/<id>`) and then sent
the take, or the Make current, if the version had not moved. Another
device's save in the gap between the two went under unseen (the race named
at `Autosave.takeOne`). Now the server checks: `POST .../doubts/<n>/take`
and `PUT /api/pieces/<id>` with `current_version_id` take `previous`, the
version this device shows, and refuse with 409 and the edits route's body
(`{message, moved}`, `moved` the version now current) where the piece's
current version is another. The take checks before it reads the page and
again inside the write, before it makes the version. A request with no
`previous` is taken as before, so an app from before this keeps working
until it is reloaded. In the app the take sends `previous` and makes no GET
first; a 409 goes to the conflict flow the edits already had (asked about
where the other device changed the choice's bar, made on top otherwise).
Make current sends `previous` (its own batch's version where its flush made
one) and a 409 is "Another device saved this piece since". Tests: three in
`test_server_actions.py` (refused and nothing made; no `previous` as
before; Make current refused), and `autosave.test.ts` with a fake server
that refuses as the real one does.

### Three things carried over from Task 21's review

1. A written note is shown at once (`Page.foretell`) and taken back when the
   page is drawn again. The take-back asked `current !== layer`, but a patch
   keeps `current` the same object, so a write's mark taken back after its
   page was patched could take back what a later write had marked. It now
   counts the drawings put on the page (`presents`, a patch included) and
   takes back only while none has come since. Test in
   `PageStack.svelte.test.ts`.
2. A page drawn again and not measured yet is placed by its staves as they
   were (`Places.indexOf`). After a write that puts a bar in or takes one
   out, those staves placed a doubt, a marking or the bar heard in the bar
   that used to be there. Stand-in boxes are now used only where the page
   holds the same bars as the page they were measured on (`barsOn`). With
   them dropped, `boxOf`'s fallback for a bar under a multi-bar rest took
   the last bar of the page before, so the index now says where each page
   ends (`ends`, the first bar after it) and no bar is placed across a
   page's end. Test in `places.test.ts`.
3. mode-switch's "presses still queued at a mode change are sent in its
   batch" failed once in six runs in Task 21 ("Saved 1 change" for three
   presses). It now says which of two things happened: it checks that the
   piece shows unsent changes (`data-unsent`) after the three presses and
   before the mode change, and that the batch made exactly one new history
   row after it, before the history's wording is checked. Nine runs
   (plain, `--worker`, `--setlist`, three each): all three checks passed
   every time, `data-unsent` 1 each time.

### The first entries after E-I, held against the build before them

mode-switch's two first-entry bounds (Check within 50 ms of the second
entry, Edit within 25 ms) failed in 7 of 9 runs during this work, Edit
nearly every time, while the PC was busy (entries 130-200 ms at x6). Held
against the build before E (8331563) in turns, six builds, two rounds of
four loads each, once the PC was quiet: the first entry into Edit median
87 ms before and 87.5 after (12 loads each), first less second median 9.5
and 13.5 ms; Check's first entry 95-129 before and 95-115 after. No
change in the app; the failures came from the walk on a busy machine (its
fixed wait, "The first-entry checks made steady" below). Two earlier A/B runs taken while it
was busy differed by 30 ms between two builds of the same code, which is
the size of the noise those bounds meet on a busy PC.

### H, again: a hand on the glass before the pen

The review found what a tablet held in the hand does first: a palm or
finger rests on the page before the pen comes down. Its touch began a
gesture, and a pen press that found a gesture under way was turned away
(`if (drag) return`), so the pen neither picked up nor drew, and the hand's
slide carried on. touch-walk now rests a finger on the page and moves it 40
px (the page slid 40 px with turns set to slide) before the pen: before the
fix the tool stayed "none", no stroke, the page 40 px off under the pen;
after, the pen is picked up, its stroke runs from 0.300 to 0.600 of the
page's width as drawn, the page is back where it was under the pen and
does not turn. A pen press that finds a touch's gesture now puts back what
it began (the slide released, a scroll or a moved close page put back) and
draws (`Stand.letHandGo`). The tools' bar laid over the page during the
first stroke is also let go when the tools are put away or Play stops
being shown, not only when the pen is lifted in Play.

### The first-entry checks made steady

The review: a walk that fails most runs is not green. What Edit's 25 ms
bound guards is the desk's page measured at the first entry (about 40 ms
at x6, B above). The walk gave the idle loop a fixed 4 s after the desk
was fetched; on a busy PC the page is drawn later and its idle measuring
(`requestIdleCallback`, up to 3 s) can fall after that, so the first entry
then did the measuring and the gap came out about 45 ms: the failures were
the walk, not the app. Now:

- `Page.measure` says whether it measured the desk's page (`detail.desk`),
  and the walk waits for that, up to 10 s more, before slowing the
  processor and pressing.
- A check like Check's: every first entry into Edit finds the desk's page
  measured before it and measures it no more, in the entry or the 1.5 s
  after.
- Six fresh loads in place of four, Edit entered on each (it was two), and
  both timing bounds on the middle of the six.

What it still catches (the new block alone, quiet PC): with the desk's
idle measuring switched off, the desk measured 0 times before and once in
each entry (FAIL) and Edit's gap 43 ms (FAIL); on the build before Task
21's B (55291a2), nothing measured ahead (FAIL, and Check's spans FAIL as
before) and Edit's gap 39 ms (FAIL). On this build, nine full runs (plain,
`--worker`, `--setlist`, three each): exit 0 every time, Edit's gap 0-15
ms, Check's 10-23 ms. Two more with 8 of the PC's 16 cores kept busy by a
script (entries 93-188 ms, as on the busy PC before): exit 0, Edit's gap 1
and 16 ms, Check's 27 and 21.

## One screen for a piece: the final checks on the PC (Task 20, 2026-12-07)

**These are the PC's figures (Edge headless, this PC's processor slowed x6,
800 x 1280 at 2, touch), a regression check only. They are not the tablet's
and are never to be quoted as such; the release gate is the owner's run of the
measuring page.** Build: the worktree at 29edecb plus the shots tool, a
fresh local server and data folder, a quiet PC.

Tests: `npx vitest run` 681 passed, `npx svelte-check` 0 errors and 0
warnings in 4,834 files, `pytest` 2,098 passed.

### The walks

All fifteen walks (mode-switch plain, `--setlist` and `--bars 600`;
touch-walk with a worker; entry, edit, view, offline, doubts, proof, score,
tablet, listen, instrument and upload) ran against the build. Four walks failed
in the first pass and passed when run again, on a fresh server, on a quiet
PC. None of the four was the app:

| walk | first pass | cause | rerun |
|---|---|---|---|
| mode-switch | Edit's first entry within 25 ms of the second failed | the walk's bound on a busy PC (see "The first entries after E-I", above); the PC was busy with the test runs before it | three runs in a row, exit 0 (Edit's gap 4 ms, Check's 24) |
| tablet-walk | the page did not fill the height upright; the paper not "this screen's"; three "another shape" rows | the server's one shared viewer setting had been left on "page" by the walks before it (view-walk sets the paper shape); the walk assumes the default | clean server: all right |
| offline-walk | "lying down" (a page missing), the rename and the set list not on the server | the walks before it had made three pieces with the same title, and the walk renames the first row with that title, which was not its piece | clean server: all right |
| view-walk | a stamp moved 0 px, then a 30 s timeout on a first load | the same polluted server; and the very first load of a fresh server's first piece waits on a cold start | clean server: every check passed (once on the second try after the cold-start timeout) |

A walk run against a server other walks have used is a fair thing to
distrust: run `tablet-walk`, `offline-walk` and `view-walk` on a fresh data
folder, and make the pieces once (`walk-pieces.mjs`).

### PC x6 against the baseline (the 0.6.2 section above)

Changing mode, page 3 at 150 % (`mode-switch.mjs`, three runs, ms):

| switch | 0.6.2 frame | 0.6.2 last change | 0.6.2 drawings / requests | now frame | now last change | now drawings / requests |
|---|---|---|---|---|---|---|
| Play -> Edit | 2-199 | 754-1,085 | 43 / 4 | 28-42 | 22-25 | 0 / 0 |
| Edit -> Check (0.6.2: Edit -> Review) | 57-75 | 274-351 | 4 / 5-9 | 33-39 | 31-34 | 0 / 0 |
| Check -> Play (0.6.2: Review -> Play) | 15-40 | 609-788 | 10 / 5-9 | 18-23 | 17-22 | 0 / 0 |

Against Task 21's own rows (Play -> Edit 38-49, Edit -> Check 46-64, Check ->
Play 34-40) every switch is the same or a little quicker.

Page turns (`turn-latency.mjs`, x6, ms from the key, frame / after, median and worst):

| | 0.6.2 | now |
|---|---|---|
| upright, no markings | 14 (43) / 19 (55) | 14 (26) / 25 (37) |
| upright, 60 strokes | 16 (38) / 21 (51) | 14 (24) / 25 (38) |
| lying, two pages | 9 (18) / 13 (22) | 10 (20) / 16 (33) |
| upright, with an original | | 16 (24) / 25 (35) |

The frame of a turn is the same or better; the frame after it is 3 to 6 ms
later than 0.6.2's (25 against 19), as recorded in the turn sections above and
kept: the page turned is laid out in that frame. This is a PC figure; the
tablet run (step 5) settles it. If the tablet's turn row fails, it goes back to
Task 9 (Play on the one live drawing), which first recorded the extra frame as
painting and layerizing the page turned to; the suspect switch is that layerizing
of the turned page (the kept picture's layer), not the turn's own frame.

The editor under a finger (`touch-speed.mjs ... 6`, two runs, median ms
after the lift):

| | 0.6.2 | Task 21's last | now |
|---|---|---|---|
| write: ghost / first change shown | 11 | 6-8 | 7-8 |
| write: frame | 26 | 43-51 | 61-67 |
| write: page drawn | 466 | 236-252 | 232-239 |
| write: painted | | 415-443 | 390-410 |
| undo shown / frame | 30 / 67 | 42-49 / | 38-46 / 46-52 |
| redo shown / frame | 29 / 55 | 42-51 / | 37-38 / 44-47 |
| pinch: worst wait for a frame | 7 | | 1-2 |
| pinch: long tasks | 195 | | 110-112 |

The write's frame is the one row worse than both earlier columns. One run's
four writes read 85, 67, 42 and 40 ms (the tool prints the upper median, 67),
so the warm-up writes carry it; the page drawn and painted, which the player
sees, are the best yet. Not looked into further on the PC. This is a PC
figure; the tablet run (step 5) settles it. If the tablet's write row fails it
goes back to Task 21 (the edit path) and Task 22 (the stylus pickup in Play);
the suspect switch is the draw-ahead at the press, the largest part of the
press's own frame in Task 21's trace (about 55 ms at x6).

### Looked at

`tools/shots.mjs` now shoots 390 x 844, 800 x 1280, 1280 x 800 and 1440 x 900
(it had a 1200 x 1920 "tablet" that no device has), and with no addresses
takes Play, Edit and Check of the newest piece. Forty pictures, dark and
light, of Play, Edit, Check and a set list's second entry in Edit, each
looked at: nothing scrolls sideways (the page's scroll width equals the
window's in all forty, counted by script as well), the mode bar fits at
390 (it wraps onto a second row on a piece with an original, it does not
overflow), the "Saved" line sits in the tool bar and never over the music,
Check's list is a sheet below the music on a phone and upright and beside it
lying down, the selected mode and tool are on the neutral fill. Two things
were noticed. Play's surface switch was labelled "Engraved" and "Original"
(the spec's names are "the reading" and "the original"); fixed in 8645975, and
2bdab7c took the shown "engraving" wording out of the viewer settings and the
preview tooltip too. The Notes palette's selected buttons carry an accent border
on `--control-active` (`edit/Palette.svelte`, `.tool.on`), which is not on
STYLE-GUIDE 2.4's list; it predates this branch (14940a7 on main) and is routed
to the final whole-branch review's triage, not changed here.

### The final review's fixes (2026-12-07)

- **A batch or a take sent again after its answer was lost.** The server made
  the version, the answer was lost (status 0), and the app sent the same body
  again, still following the old version. It was refused as another device's
  save (409, `moved` its own version), the diff of its own bars asked "Another
  device saved this piece", and both answers put the operations on top again:
  a bar put in, a note added to a chord or a paste went in twice. The server
  now answers the version it made where the current version's parent is the
  version posted to and it holds exactly the posted operations (`edits.json`),
  or, for a take, the same doubt's decision and history line. Old apps send
  nothing new. Tests: `test_server_events.py`, `test_server_actions.py`.
- **Kept edits leave the device without the piece being opened.** Only that
  piece's screen read `sheeets.unsent.*`, and closing the screen stopped the
  retries. `piece/sender.svelte.ts` sends every piece no screen shows, on start,
  on `online` and in the offline copy's look, through an `Autosave` with no
  screen (`leave`); a closing screen hands its autosave over and an opening one
  takes it back, so no piece is sent by two. Whatever needs the owner (another
  device's save, a refusal, a question open as the screen closed) is left on
  the device for the piece's screen. Sign-out's warning counts these edits.
- **Undo of a choice in Check** sends `previous` and is refused over another
  device's save, as Make current is.
- **Each batch re-sends and replays every operation since the base**, so the
  server's cost grows over a long edit session until a take or a rebase moves
  the base.
- **The pinch probe's scales.** Task 21's rounds each pinched 1.3 to 2.2 by
  0.3; the 0.6.2 baseline went 1.1 to 2.2 by 0.1 in one turn, so the pinch row
  did not read against it. The twelve steps are now dealt four a round in
  order, each round led in from the step before, and the results' header says
  `pinch scales`. A run without that line is not to be read against 0.6.2 on
  pinch.

### The tablet's figures for the merged screen

**The owner's run of 0.6.3-beta.14** (2026-12-07; Lenovo Tab M11 TB330XU,
Android 15 WebView Chrome 158, 800 x 1280 at 1.5, 8 GB, 8 cores, Mali-G52
MC2). The first tablet run in turned order with a warm-up round thrown away,
and the first with the pinch at the 0.6.2 baseline's scales, so its rows can
be read against each other and its pinch against 0.6.2. Median (p95) ms; open
and check n 3, turn, check-turn and pinch n 12, the rest n 6:

| probe | As it is | page shown only | laid out | no markings | no animation | nothing kept | server-drawn |
|---|---|---|---|---|---|---|---|
| open-cold | 394 (397) | 376 | 382 | 401 | 385 | 500 | 383 (679) |
| open-warm | 437 (486) | 378 | 380 | 403 | 396 | 494 | 391 |
| turn | 34 (95) | 30 (52) | 55 (66) | 38 (62) | 33 (108) | 35 (72) | 38 (118) |
| mode | 114 (134) | 124 (149) | 148 (168) | 116 (128) | 134 (138) | 134 (145) | 132 (138) |
| check | 76 (91) | 52 | 112 | 53 | 58 | 51 | 49 |
| check-turn | 37 (47) | 44 | 57 | 36 | 36 | 37 | 34 |
| write | 494 (602) | 473 | 460 | 483 | 418 | 467 | 487 |
| undo | 58 (97) | 45 | 49 | 53 | 51 (241) | 52 | 51 |
| pinch | 22 (55) | 22 | 34 | 25 | 26 | 24 | 23 |
| noop | 22 (23) | 21 | 27 | 21 | 22 | 22 | 22 |

Held against 0.6.2 (beta.2, "as it is": turn 24 (27), mode 536 (637), write
626 (814), undo 109 (266), pinch 22 (120), noop 22) by the gate:

| gate | 0.6.2 | beta.14 | |
|---|---|---|---|
| turn median no slower | 24 | 34 (30 to 38 over the switches but laid out) | **fails**, by one frame at 90 Hz |
| mode within two frames of noop (about 44) | 536 | 114 (beta.5: 89) | **fails**; 4.7 times better than 0.6.2, worse than beta.5 |
| write no slower | 626 | 494 | passes |
| undo no slower | 109 | 58 | passes |
| pinch no slower | 22 (120) | 22 (55) | passes |

No switch takes the turn back to 24: the best is "page shown only", 30, and
"laid out" is 55 as expected. Since beta.5 the turn sat at 29 to 32 on every
switch but the first ("As it is", 25, the row the gate was read on then), so
the extra frame is not new; the gate was met on one row's place in the run.
The mode row is slower on every switch than at beta.5 (65 to 109 then, 114 to
148 now), so something since beta.5 costs about 30 to 40 ms a change on the
tablet; the measuring run changes mode at the whole page.

Looked for on the PC first (mode-switch at x6, which pinches to 150 % before
switching): a mode change drew pages again, 4 into Edit and 8 back into Play
from Check, where Task 20 had none. Cause: the sharp zoom (e716bd5) chose each
stand page's drawing by whether it was in sight, which changes with the mode,
and Check is handed the whole page, which put the zoom's settling back to the
picture and, 200 ms later, sharp again. Settled in Play alone now (8c732a6):
0 drawn each way. The same walk found an older version opening without its
strip, from Play's bar starting away (577fe19); fixed in the same commit. Neither
touches the tablet's mode row, which is taken at the whole page.

The measuring page itself on this PC, beta.5's build (3ea079d, its own
measuring code: switches one after another) against today's (8c732a6, turned
order), Edge headless, x4 CPU, 800 x 1280 at 1.5, two runs each, one server
each on fresh data. **PC figures, not the tablet's.** Medians in ms, the six
switches but "laid out":

| | beta.5, run 1 | beta.5, run 2 | today, run 1 | today, run 2 |
|---|---|---|---|---|
| mode | 52-63 | 43-82 | 53-64 | 61-82 |
| mode, middle of the six | 53 | 54 | 60 | 64 |
| turn | 9-15 | 11-15 | 11-20 | 11-27 |
| write | 169-251 | 139-237 | 171-267 | 187-239 |
| noop | 8 | 8-9 | 7-9 | 8-9 |

The PC sees the same direction as the tablet: a mode change about 8 to 10 ms
slower at x4 (15 to 20 %), turns a few ms slower, write and noop the same.
That is about the size of one run's spread, so finding the commit by running
this page at each step would take several runs a step.

Traced instead (Edge headless, x4, six Play -> Edit -> Play changes by the
mode buttons after two thrown away, self time on the main thread in the
400 ms after each press; PC figures):

- **A written piece with the writing tool on**: every change restyled 5,552
  elements, the whole of Edit's resting page (about 45 ms of 110). The desk's
  page was handed no editing props while Edit rested, so its `.writing`
  class (`cursor`, inherited) flipped at every change. The class now follows
  the props only while there are any (73030df): 39 elements, frames 68-96 ms
  against 144-200 under tracing. The measuring run does not write with the
  tool, so its mode row did not move (two runs after: 53-71 and 53-106 medians,
  the second with two other jobs starting on the PC).
- **A piece with an original, as the measuring run uses**, beta.5 against
  today, two runs each: frame from the press to the second frame 69-318 ms
  against 59-125; script 47-57 against 20-22 ms a change, paint 18-20 against
  12-16, pre-paint 16-17 against 11-13, style 12-13 against 3-4. A press is
  quicker today on every part. A CPU profile of today's change: about 12 ms
  of the app's own script at x4 (Svelte's flush 6, the click 3, a forced
  layout reading `clientWidth` 3, `replaceState` 2); the rest is painting and
  layers, which the tablet's graphics chip decides.

So on the PC a mode change by the button is quicker than beta.5's, and only
the measuring page's own mode row, whose code changed between the two tablet
runs (turned order, a fresh open before each switch's turn), says otherwise.
The next tablet run, on a build with 8c732a6 and 73030df, says which.

**The owner's run of 0.6.3-beta.15** (same tablet, same measuring code as
beta.14). Median (p95) ms, beta.14's medians in brackets:

| probe | As it is | page shown only | laid out | no markings | no animation | nothing kept | server-drawn |
|---|---|---|---|---|---|---|---|
| open-cold | 396 (394) | 381 | 390 | 397 | 410 | 503 | 398 |
| open-warm | 412 (437) | 418 | 380 | 401 | 403 | 514 | 400 |
| turn | 33 (34) | 29 (30) | 55 (55) | 32 (38) | 30 (33) | 33 (35) | 31 (38) |
| mode | 115 (114) | 112 (124) | 134 (148) | 125 (116) | 118 (134) | 129 (134) | 116 (132) |
| check | 41 (76) | 42 | 102 | 46 | 107 | 44 | 41 |
| check-turn | 33 (37) | 37 | 46 | 30 | 27 | 32 | 28 |
| write | 524 (494) | 426 | 534 | 483 | 543 | 533 | 531 |
| undo | 57 (58) | 102 | 45 | 56 | 48 | 51 | 59 |
| pinch | 25 (22) | 22 | 40 | 24 | 22 | 24 | 22 |
| noop | 21 (22) | 21 | 23 | 21 | 21 | 21 | 21 |

As expected, the mode row did not move (the run changes mode without the
writing tool, so 73030df does not reach it), nor did the turn; entering
Check is quicker (41 against 76), the rest within a run's spread. The gate
stands where beta.14 left it: turn 33 against 0.6.2's 24 (one frame), mode
115 against about 44; write 524, undo 57 and pinch 25 still pass.

**The owner's run of beta.16**, with two switches asking whether what rests
is painted ahead (Chrome rasters no layer at opacity 0, nor one far off the
screen). Median (p95) ms against "As it is" in the same run:

| | As it is | Edit's page painted while it rests | pages waiting painted under the page shown |
|---|---|---|---|
| mode | 127 (152) | **110 (122)** | 116 (149) |
| turn | 29 (100) | 30 (105) | 32 (60) |
| check | 44 (45) | 49 (125) | 148 (185) |

Edit's page painted while it rests is the best mode row of any switch so
far, 10-15 %, for about 9 MB of tiles: it is the default now
(`.spot.desk-row` `will-change: opacity, transform` on the stand). The pages
waiting painted did nothing for a turn's median and tripled entering Check:
not kept. Neither is the large part of the 110 ms; on the PC the change is
already about 45 ms at x4, so what is left is the tablet's own, and the next
step is a trace on the tablet itself (wireless debugging, 2026-12-07).

**Traced on the tablet itself (2026-12-07).** The tablet is now driven over
wireless adb (`app/tools/tablet.mjs`: install, start, go, eval, wait, trace,
shot; betas built by `beta.sh` carry Tauri's `devtools` feature, so the
WebView answers CDP). The full measuring run was started and read from the PC
on beta.17 (beta.16 plus devtools): turn 32, mode 115, write 463, undo 58,
pinch 29, noop 21, as beta.16. A trace of four mode changes on the owner's
largest piece (8,057 elements, 12,082 layout objects), per press:

- main thread about 85-95 ms: one style recalc of **4,150 elements, 32 ms**,
  30-50 ms after the press; Paint 15-20, PrePaint 7-17, Layerize 6-12,
  script 11-48;
- into Edit the GPU thread rasters 60-90 ms (the desk's page made visible);
  back to Play 25-40.

Invalidation tracking (`SHEEETS_TRACE_CATS=disabled-by-default-devtools.timeline.invalidationTracking`)
named only the stage and the `.spot.desk-row` changing class, nothing that
accounts for 4,150. The cause: in Edit the stage has a real 6 px scrollbar on
the tablet (`scrollbar-width: auto` on `.stage.desk`: clientWidth 794 of
800), so the 800-wide desk page stopped "fitting", `fits` left the desk spot,
and its `touch-action: pan-y` went. Chrome keeps the *effective* touch-action
as an inherited value, so the whole page under it was restyled, and again on
the way back. Pinning the spot's touch-action by an injected style removed
the recalc on the tablet (Edit 71, Play 84 ms in one sample against 76-114).
`deskFits` is now held against the stage's outer width (`bind:offsetWidth`).
Same trap, not fixed: entering Check turns `.room` from `touch-action: none`
to `pan-x pan-y`, which restyles every page in the room (check, not gated).
**Rule: touch-action, like cursor, visibility and pointer-events, must not
change on an ancestor of a laid-out page at a mode change.**

beta.18 (with that fix), the owner's run started and read over adb: mode 111
(115), turn 32, check 48, write 520, undo 41, pinch 23, noop 19. The measuring
piece's page is small, so the flip cost it little; on the owner's largest
piece the recalc fell from 4,150 elements to 45, and a press measured as two
frames after the click is 50-90 ms. What is left per press there: two
lifecycles (style 5, layout 4, prepaint 6-12; then layout 2 of 7 dirty
objects, prepaint 5-10, paint 15, layerize 6-11), then the GPU. Hiding the
desk's scrollbar on the tablet (injected style) changed nothing (Edit 63-68,
Play 62-96 against 50-90) and the second layout stayed: not the cause.

**beta.19 on the stress pieces (2026-12-08), the new baseline.** The first
full run of the overhauled measuring page, started by address over adb and
read back from `/api/measurements` (554 s for both pieces, 3 rounds, seven
switches). "As it is", median (p95) ms:

| | part (one percussionist, 1,313 bars) | score (eleven parts) |
|---|---|---|
| open-cold | 690 (1,514) | 467 (470) |
| open-warm | 699 (715) | 466 (568) |
| turn | 28 (44) | 26 (29) |
| mode | 105 (133) | 97 (114) |
| check | 100 (101) | 48 (70) |
| check-turn | 28 (39) | 24 (32) |
| write | 500 (705) | 276 (288) |
| undo | 71 (86) | 84 (97) |
| pinch | 23 (160) | 20 (62) |
| noop | 15 (42) | 19 (38) |

What the breakdown said, part: an open has one long frame of 175 ms, 126 ms
of it script in an `IDBRequest.onsuccess` with 61 ms of forced layout, then
"picture made" 271 ms and "staff boxes aside" 118 ms; a mode change is three
frames, the longest 77 ms, with 33 ms from the press to "handing over" (the
app's marks). A CPU profile of four mode presses on the owner's largest piece
(`tablet.mjs profile`, `profile-names.mjs` with the beta's source maps): the
app's whole script is about 10 ms a press, of which `history.replaceState`
4.4 ms and a forced layout in Edit's scroll placement 2.6 ms; the rest of a
60-74 ms press is the browser's rendering. Two changes from this (c4a0ec3):
the stand keeps the box it was last measured at off the desk, so the inset
desk's height no longer places the hidden stand's pages again (the second
lifecycle) nor flips `tall` on the way back; and `replaceRoute` writes the
address after the frame.

**A turn marked the doubt list eleven times over.** A tablet profile of six
turns on the owner's piece put about 32 ms a turn in Svelte's
`mark_reactions`, ten to fifteen calls deep, under `step`; the stress part (324
marks, no doubts) had about 5 ms. Svelte 5.57 marks a derived again for every
path that reaches it, and only starts remembering what it marked past 100,000
calls. `tools/marks.mjs` counts it: a dev build with `mark_reactions` wrapped,
each value named by its variable. One turn: 23,176 marks, 22,931 of them from
the stand's `at`; 6,655 were the doubt list's `{@const head}` and 5,588 its
rows' `where`, reached through `checking`. The path: `Piece.at` was derived
from `stand.place()`, a new object on every turn, so `entry`, `checking` and
the 605 rows under it were marked once for each of the roughly eleven paths
from the stand's position to `place`, though the entry never changed. `at` is
now a state written by a pre-effect only when the entry changes: 2,441 marks a
turn (2,196 from `at`). What is left is the stand's own (`rows`, `room`,
`placed`, the desk's deriveds).

Then the stress part (324 markings, no doubts): 3,635 marks a turn, and
after the change above more, because three other things marked every
marking on every page. Stand's `cur` (the entry's paper, fit and step) was
derived from `at`, so each marking's colour was marked through `paper` and
`night`; it now follows a state written when the entry changes. Measuring
the page a turn brings into reach bumps `Places.rev`, and every marking was
placed again as a new object, so each page's `MarkArt` set all 659 items
anew; `places.kept` keeps the objects, and a page's list, where nothing
moved. And PageStack's `rows` were new objects every turn, so each row's
`{@const}`s marked their page's whole subtree though every value was the
same (a `{@const}` stops at an equal value when it is worked out, not when it
is marked); a row that says the same is now last time's object. A turn on
the stress part: about 1,500 marks; on the owner's piece about 640, from
23,176.

**What a turn's frame is made of on the tablet** (beta.22, stress part,
traced, medians of 8 turns, pages already drawn): the app's flush after the
key about 15 ms, layout 3, prepaint 3, paint 9, layerize 11, commit 3; the
frame committed 44-48 ms after the press. beta.19 traced the same way is the
same (flush 14-24, layerize ~10, commit at 43-55 ms), so the measuring run's
28 ms (beta.19) against 32 (beta.22, 32 turns) is spread between runs, not a
change. Two things found by profiling with a marker before each press
(`profile-names.mjs --marker`): Stand's `fold` ran `foldAt` over every staff
of the piece on every turn though only a part turn uses it (1.5 ms a turn,
now skipped without `halves`); and most of the paint was the page turned to,
painted in the turn's own frame because a page waiting beside the stand was
moved 300vh off, outside what Chrome paints ahead. Tried by injecting styles
over the bridge: hiding the markings took paint 9.2 to 2.5 ms; hiding the
desk page (Edit's, transparent on the stand) took layerize 11 to 7 and
layout 2.8 to 0.6, but it is what makes entering Edit draw nothing, so it
stays; `will-change: translate` and `contain: strict` round the desk changed
nothing. Waiting pages standing in place, transparent (`opacity: 0`, in a
layer of their own), took the traced paint 9.2 to 1.8 ms and prepaint 2.8 to
0.6, and **did not make the measured turn quicker**: 32 ms over 32 turns
(beta.23), as before. It is what PageStack's own note already said from
beta.16 (turn 32 against 29, Check 148 against 44), which I had not read
first. It also cost the mode change: the rule caught the desk's page, which
is not `.seen` on the stand, and its `pointer-events: none`, inherited,
restyled all 5,573 elements at every press (53-63 ms of style recalc, mode
129 ms). Taken out again (b1e9b6e's stand half); the `fold` change stays.
Lesson kept: a trace's paint figure going down is not a turn going quicker,
and an inherited property on a `.spot` reaches the desk's page.

The mode walk's "-> edit drew 3 pages" after c4a0ec3 did not come back on a
second run (0), and the base drew 0 as well; the Edit first-entry check (25
ms) fails on the base too. The walk now names what it counted as drawn.

**The markings as pictures, and the desk's page not rendered while it rests**
(2026-12-08, stress part on the tablet, medians of 32 turns and 16 mode
presses, each build run twice).

- *Markings on a canvas* (e7686d4, `lib/markcanvas.ts`, `MarkCanvas.svelte`).
  A page that is only shown (Play, no tool, not the reader's own layer being
  edited: `still` in PageStack's marks) has its markings painted onto two
  canvases, the highlighter's blended as MarkArt's strokes are, instead of
  659 SVG elements each. An SVG drawn into an `<img>` was tried first and is
  still vector (paint 17 ms); a canvas is a bitmap. beta.25 30-32 / 69-74 ms
  (turn / mode), beta.26 28-30 / 65-71.
- *The desk's page* (Edit's, resting under the stand in Play) was layerized
  and laid out again at every turn and painted again at every return to Play.
  `content-visibility: hidden` on `.stage:not(.desk) > .deskroom >
  .spot.desk-row` (c687f45). Traced with the style injected: a turn's frame
  committed at 28 ms against 36-38 (layerize 1.8 against 7.5-10), back to Play
  in 44-47 ms against about 70. The first try's selector caught an outer
  `.stage` and Edit drew nothing; look at a screenshot of Edit after such a
  rule.
- *Under `content-visibility: hidden` the browser gives an SVG head an empty
  box at 0,0* (`getBoundingClientRect`; the page's own box is right). The
  desk's page is measured ahead in idle time under Play, so after a save every
  note stood at the page's corner and the first tap in Edit picked nothing:
  mode-switch.mjs's offline edit was never made, twice in two runs, and passed
  with the rule taken out. `Page.measure` lifts the skip for the measuring
  (f5a35d2). Two walk faults came with it: its first wait took the first drawn
  page in the document, now the hidden desk's, and timed out.
- *Measured unrendered, the page is laid out for the measuring* (about 19 ms on
  the tablet), and the desk's page follows the stand's, so the first idle
  moment put it inside every turn: beta.27 turn 59 ms. It now waits until the
  pages have stood still 1.2 s (`ahead` effect). beta.28: turn 31 and 37,
  mode 51 and 48; turn p95 111-166 against about 280. Traced, a turn's frame
  commits at 26 ms; the app's script before it is about 10-13 ms (Svelte's
  own bookkeeping most of it, `saveBookmark` writing localStorage 0.25 ms),
  the rest the browser's.
- *The pages either side measured later, tried twice and taken out.* The
  page a turn brings into reach has its staff boxes laid out aside (16-19 ms)
  a frame after the turn. In idle time (beta.29): the browser counts the gap
  between the press and the turn's frame as idle, the layout there took 44 ms,
  turn median 61-76 ms on the part, 60-68 on the score. 250 ms after the turn
  (beta.30): 36-41 and 43-48, mode 55-60 and 66-87, against beta.28's 31-37 /
  48-51: the measuring run presses every 450 ms, a neighbouring page is
  painted about 100 ms after a turn, and its measuring then lands in the next
  press. Measured a frame after the turn, as before (reverted, fb53c41).
  The full pass on beta.28 against 0.6.2 (write 626, undo 109, pinch 22): write 520 ms part,
  320 score; undo 68 and 66; pinch 19 and 21; turn 25 and 37 (12 turns each);
  mode 55 and 71.
- *Where the gate stands* (beta.31, released to the test server 2026-12-08:
  the code of beta.28). Write, undo and pinch are quicker than 0.6.2 on both
  pieces. The turn is 25-37 ms against 0.6.2's 24 (part), 37-48 on the score;
  a mode change 48-55 ms against the goal of about 44 (part), 66-71 on the
  score. A turn on the part now marks 667 values (`tools/marks.mjs`, from
  23,176 and then about 1,500), so what is left of its 10-13 ms of script is
  DOM work, not bookkeeping. An entry into Edit is mostly one layout of the
  desk's page (about 9 ms on the score, forced where Edit's scroll placement
  reads the page's size): the layout every turn used to pay is now paid
  there, once.
- *Staff boxes read off the drawing's text* (9d10223). With turns 1.5 s
  apart the tablet spent 126-144 ms, about 240 ms after every turn, laying
  the page a turn brought into reach out aside to find its staves for the
  markings (`Page.staffBoxes`); the measuring run, pressing every 450 ms,
  mostly missed it. `stack.svgBoxes` (Check's and the server's own reading
  of a drawing) gives the same boxes within 0.0006 page widths on ten pages
  of the stress part (a one-line staff keeps the five lines' height round its
  line, and `marks.band` places a marking the same either way): 2-38 ms.
- *The desk's page laid out ahead, and when.* Measuring it lays it out, and
  the layout ahead is what keeps an entry into Edit quick: measured ahead
  (beta.32) mode 45-55 ms, seldom measured ahead (beta.34, 3 s after the last
  input) 94-96. The first layout is from nothing, 135-143 ms on the tablet;
  1.2 s or 3 s after the desk's own last drawing it fell on a turn (the desk
  does not take a new drawing at every turn). Now (beta.35): the first
  waits for 3 s without key, touch or wheel; later ones (about 13 ms) run
  120 ms after a new drawing's frame. beta.35, two runs: turn part 31 and 25,
  score 23 and 23 (p95 49-67, from 65-173); mode part 86 and 52, score 70 and
  63. The part's 86 is a run where the first layout never came: the run
  presses every 450 ms from the open, which a player reading the page does
  not.
- *Found by a review of the night's changes* (beta.37): the markings'
  canvas was not the `.marks` overlay that Check hides
  (`.stage.check :global(.marks)`), so Play's markings stood over the
  reading in Check (beta.36 on the tablet: 3 canvases shown in Check, 0 now);
  and a scan pinched closer in Play kept its markings as a 1x picture,
  stretched (PageStack never hands ScanLeaf `closer`), now SVG once the zoom
  has rested, as a drawn page's are. No walk has markings on a piece in
  Check; checked on the tablet's stress part.
- *An Edit press on the score, taken apart again* (beta.38, 2026-12-08, the
  piece left still 6 s first so the desk is laid out ahead). Edit 59 ms, Play
  39 (medians of 8); part 70 and 34. Traced, Edit: script 11-15 ms, style
  8.6 ms (41 elements counted, the desk's skipped subtree styled as it is
  shown), prepaint 7, paint about 12.6, layerize 4.6, commit 2. Two things
  tried and dropped: (1) the desk's page left rendered while Play rests
  (injected `content-visibility: visible`): Edit 53-61, Play 47-69, paint not
  smaller, so most of Edit's paint is not the desk's first painting; (2)
  Edit's scroll placement (`Piece.toDesk`, sizes read in `tick()`, 4 ms a
  press in `get clientWidth` in a CPU profile) moved into the press's own
  `requestAnimationFrame` (beta.39 test build): script 15.2 -> 13.1 ms, to
  commit 47.8 -> 45.5, medians 46 and 57 in two runs against 59. The forced
  layout is the one the frame does anyway, and the 8.6 ms of style stayed.
  The measuring run's own mode figure on beta.38 (turns first, every 450 ms,
  then modes) is 84 part / 81 score, with "page measured" inside the presses:
  the desk's first layout had not come, as with beta.35's 86.
- *beta.38's full pass* (2026-12-08, both stress pieces, 8 rounds): turn 27
  part / 26 score; write 489 / 454 (the score's first figure, 1,070 with p95
  4,260, was taken while pancake read two pieces: "edit: no quick answer" and
  the answer at 1.6 s; measure write with no piece being read); undo 70 / 66;
  pinch 20 / 20; noop 16 / 17. Against 0.6.2's write 626, undo 109, pinch 22
  every one is quicker; turn is 24 in 0.6.2. Mode in a pass is 85-102 part,
  56-94 score, the desk's first layout falling inside it (above).
- *Every other write on the part lays the page out whole* (about 640 ms, a
  frame of 320-540 ms, against about 375 for the others). Captured on the PC
  (every SVG put into the page during the run's writes): the run's write, a
  quarter G4 at the start of a bar, makes a dense bar narrower, and with
  `breaks: smart` a line that had overflowed takes a bar back: the first line
  goes from 3 bars to 4 and all 46 bars move, so `patchOf` rightly refuses
  (frame differs). The second write is on the new layout and patches. Not a
  fault; a player's write on a full line pays the same.
- *Where the slow turns come from* (beta.38's full pass, the six slowest of
  32 on each piece, 54-172 ms against a median of 26-27). Two kinds. (1) A
  neighbour's picture being made (`Page.paint`): an SVG decoded as an image is
  parsed, styled and laid out on the main thread as one task of 150-245 ms
  (traced: parse 48-72 ms, style 43-62 ms of about 5,000 elements, layout
  18-25 ms, then the paint into the canvas). With presses 450 ms apart a task
  a third as long lands in some of them wherever it is put; only a picture
  made off the main thread (a rasteriser in a worker, or pictures drawn on the
  server) takes it away. (2) Edit's session made ahead (`editing.sessionOf`,
  45-51 ms of script, named from the beta's own bundle at the position the
  run reported) in `requestIdleCallback`, 1.5 s after the piece opened: in
  three of the six on each piece. Now `lib/quiet.ts` `whenQuiet`: at least
  1.5 s after, and only once nothing has been pressed for 1 s, on a timer.
  Test build, turn and mode run: the session in 1 of the 6 slowest turns on
  the part (3-4 before) and none on the score; turn medians 29 / 22 against
  beta.38's 27-34 / 24-26. Rested presses unchanged (Edit 57-59 score, 71-72
  part). In a run that turns without pausing, the session is now made in the
  first Edit press instead.
- *The drawing's style is mostly its own* (beta.38, the part's desk page on
  the tablet, 3,903 elements put in at once, medians of 5): style 71 ms and
  style and layout 93 ms in the document; 50 and 71 in a shadow root, where
  the app's rules do not reach. The difference holds the rules that stand for
  the drawing's own stylesheet (`Page.svelte`'s `.stack .ink ...`), which the
  shadow root lacked, so the rest of the app's CSS costs well under 20 ms. No
  `:has()` or universal rule reaches the drawing (one `*` for box-sizing).
  The desk's first measure of a newly opened piece is 121-123 ms each time,
  traced 86 ms of style and 22 of layout: not a once-only cost.
- *beta.39's full pass* (2026-12-08 12:00, both stress pieces, server idle;
  round 4 and the session made when quiet): turn 23 part / 25 score (p95
  170 / 57; 0.6.2 24), write 506 / 315, undo 66 / 65, pinch 20 / 20, noop
  16 / 17, mode 107 / 57 (the desk's first layout inside it, as before).
  Every action but mode at or under 0.6.2 on both pieces. Its first try
  stopped at once: started as the app opened, the stress piece was read back
  with no current version and every marking was refused ("A marking on the
  engraving names the version it was drawn on"); `asReading` now takes the
  version from the import's own answer and stops plainly if there is none.
- *A run of write and undo alone stopped* ("No screen offers write"): Edit's
  screen offers them only once it has mounted, after the mode change has
  drawn. The run now waits up to 10 s for the offer (`offered`).
- *The run rests 3.5 s after each opening* (`READER_REST`, the owner's call
  on 2026-12-08: wait as makes sense), as a reader looks before pressing, so
  what `whenQuiet` makes ahead is made then and not in the first Edit press.
  Figures from runs before beta.41 have no rest: their mode times hold the
  session (about 45-51 ms of script) where a reader's would not. Not yet
  measured with the rest.
- *The GPU worker is in `release.py` since e18140b* (`gpu_half`: build,
  retried once when Portainer drops the stream with WinError 10054, smoke
  `--gpu`, idle check, `stack-up 61`; `--no-gpu` leaves it). Before that
  fridge's `sheeets:gpu` was rebuilt by hand; beta.37's release did both in
  638 s.

## After the merge: rests, sign-out, selected rows (2026-12-07)

- **A multi-bar rest is drawn as a bar with its number** (`render.options`,
  `multiRestStyle: "block"`). Verovio's own `auto` draws a rest of two to four
  bars as the old rest signs (2: one block, 3: block and a whole-bar rest, 4:
  the long block) and five bars or more as the bar, so one part had both. The
  owner: "I want the default to be horizontal bar with number". The signs are a
  setting (`restStyle`, common, set list or piece; `?reststyle=signs`,
  `viewer.Print.reststyle`), and with them a longer rest is still the bar:
  Verovio's `symbols`, which never falls back, draws thirty bars as eight
  signs in a row (probed at 2, 3, 4, 5, 8, 10, 11, 16, 30). `render.LAYOUT`
  is 15, so every page drawn before is drawn again. An app from before sends
  no `reststyle` and gets the bar. The SVG and PDF downloads have their own
  toolkit (`formats/builtin._toolkit`) and draw the bar too; they do not read
  the viewer's settings. Tests: `test_server_viewer.py`, rests;
  `test_formats.py`.
- **Sign-out in a browser.** The warning said unsent edits are thrown away,
  but a browser forgets nothing at sign-out (`way.forget` is the offline
  copy's, the app's alone). It now says they stay in that browser, and the
  sender runs whenever somebody signs in, not only at start and on `online`.
- **Selected on a popover.** In the dark theme `control` (L 0.244) on
  `popover` (0.227) was fainter than a menu's hover (`control-hover`, 0.276),
  so a selected row stood out only by its bolder text. Design-Principles has a
  new derived token, `popover-selected` (`popover_border` dark, `control`
  light), used for the selected rows and segments on Sheeets' popover panels.
- **Pages kept on the device outlived the code that drew them.** The rest
  setting looked broken on the owner's browser: the page store
  (`piece/kept.ts`, IndexedDB) named a page by version, print and number only,
  and the default print had not changed, so the pages drawn before the deploy
  (with signs) went on being shown. The device's editor now says how it draws
  (`boot.drawn_by`: `render.LAYOUT` and `viewer.VIEW`, as the server's own
  cache is named); where that differs from what the device last saw, every
  kept page is let go and the drawings on screen are drawn again
  (`kept.renewed`). The old page shows for the moment the editor takes to
  start, once per change of drawing. `tools/rests-walk.mjs` marks the kept
  pages as another code's and sees them drawn again.
- **A set list played offline** (`tools/setlist-offline-walk.mjs`, three
  made-up pieces, two never opened, the set list's own rest signs): every
  piece drawn, both cards, the setting held, with nothing reachable. Its
  first run kept the library before any piece had been opened, and the set
  list's first page came up blank. That was **not** a page left undrawn, and
  what was written here about the prints was wrong. Looked at again the same
  day: the page was drawn, and Play's bar was over it. The bar covers the top
  113 px of the page as it opens (800 x 1280), and the first piece is one
  line, so all of its music lay under the bar. The same picture comes from a
  device that opened a piece first, and with the network on. A tap takes the
  bar away and the line is there. Nothing in "keeping" depends on a page
  having been seen: it keeps the device's editor (`desk/sheeets.zip`), what
  each version's editor is given (`edit/desk`) and the index of each print
  in force, and the device draws every page itself
  (`desk.post`: no server, an open on its way, drawn here). The built-in
  paper (10x16) prints the same whatever the screen's shape, and where the
  paper is the window the guessed shapes are kept and `Local.nearest` gives
  the nearest kept height. The walk now has two new devices, `new` (keeps
  before opening anything) and `used`, and turns each on its side offline.
  Each passes every check, before and after, and its first picture is taken
  with the bar away. Its check had been any drawn page's staff, which Edit's
  page and a neighbour drawn out of sight also have; it is now the page in
  sight (`.spot.seen`). Measured on this PC, headless Edge, local server:
  keeping 3 pieces 4.9 s, 238 KB, no drawn page kept (`used`: 1). The set
  list opens offline in 3.4 to 4.0 s either way: the device starts its editor
  and draws, because the page kept for the piece alone is not in the set
  list's print (rest signs). Not measured on the tablet, where starting the
  editor takes longer. `keep.test.ts` pins what is kept. Whether the bar
  should leave the top line clear as a piece opens is for the owner.
- **The viewer settings say where each value comes from** (owner, the same
  day: "it's not clear if an override is set on a piece or setlist now, or
  if it's inheriting ... please make that clear, and with an inherit button.
  Also please remove the revert to default buttons"). Eight groups, the most
  used first; each row says "Set for this piece" / "From the set list" /
  "From common" (at common "Chosen" / "Built-in"), a set value has an
  Inherit button naming the level it falls back to, and a level with two or
  more set has "Inherit all". Nothing puts a common setting back to the
  built-in value any more. `prefs.ts` `levelRows`, `sourceOf`, `ownWords`;
  `ViewerPrefs.svelte` lays each row out by its own width (container query
  at 560 px), so the Settings page and Play's sheet share it. Yes-or-no
  settings are toggles. Not yet seen on the tablet.
- **The settings in tabs, and one size for their controls** (owner, the same
  day: "the sections aren't as clear as I hoped ... could we have tabs? And
  the top theme and open pieces in full screen toggles don't look the same
  as the rest"). Four viewer tabs, not eight: the sheet over the music is
  about 380 px, and Layout / Turning / The reading / On the stand fit one
  segmented line there at 390, 800 and 1280 px (measured: one line each);
  the eight groups are headings inside them (`lib/tabs.ts`, `GROUP_KEYS`).
  The Settings page has four tabs of its own, a column from 860 px of page.
  Before, worked out from the CSS: the Settings page's segmented controls
  were about 29 px tall on a tablet and with a mouse, the viewer's 44 and
  38, the sheet's level switch 46; house style 7.9 says as tall as a
  button. Now, measured in the screenshots, all 38 on a tablet and 32 with
  a mouse (`styles/app.css`, `Toggle.svelte`), pills
  22 high everywhere. In the light theme a selected tab could hardly be
  seen (`control` 0.929 on `window` 0.944); Design-Principles' light
  `control` is now 0.912. Screenshots only; not yet seen on the tablet.
- **Then the open points.** On a tablet every `.btn` and `.field` is a nav
  row tall (38; measured on the Settings page, all 38) unless the component
  sets its own; Library, Upload, Set lists, Review and Edit's toolbars
  looked at upright, lying and at 390, nothing scrolls sideways. Each
  Settings pane opens with its name as a heading (house style 9), which
  parts the page's tabs from the viewer's where both are segmented rows.
  And Play opens with its bar away (owner: "Top bar should not show when a
  piece opens into play"; `Stand.svelte`, `chrome` starts as `!active`): a
  tap brings it. Opened in Edit, the bar is there on the first change to
  Play, since it was just used. Checked on a piece and a set list at three
  sizes, both themes.
- **Ctrl and the wheel zoom the piece, not the app** (owner: "control+scroll
  zooms in and out on the piece instead of the browsers integrated zoom that
  zooms everything"). `lib/pc.ts`: in Play the stand's own zoom (it had one,
  but only with the pointer over the page), in Edit and in Check's original
  the page drawn scaled while the wheel turns and laid out once it rests
  160 ms, as a pinch is (laying out at every step was 84 ms a step). Ctrl and
  plus, minus, nought do the same; anywhere else on the piece screen (the
  bar, a sidebar) Ctrl and the wheel are kept from the browser, and on every
  other screen the browser's own zoom is left alone. One notch is about 1.16
  times: at 1.35 four notches made a page 3.3 times its size. Checked with
  `tools/zoom-walk.mjs` on a made-up piece, all passing; the desktop app's
  webview has its own zoom keys off (Tauri's default), so it behaves the same.
- **Play held closer is sharp** (owner: "if I zoom in it gets pixelated, it
  shouldn't do that, it should work like an SVG"). Play draws its pages as
  pictures (a canvas at the page's size: turns 27 ms against 49 laid out,
  Task 12) and its zoom only scaled that picture. Now, once a zoom has rested
  200 ms, the page in sight is drawn as the drawing itself and its spot drops
  `will-change` (which keeps a layer at the size it was made); while it moves
  it stays the picture, scaled, and at the whole page the kept picture comes
  back, so turning is as before. A canvas drawn larger instead was refused:
  `canvasSize` caps at 9 M pixels, about two times on the tablet. `zoom-walk`
  checks both changes. Not yet timed on the tablet.
- **A slow Ctrl+wheel from the whole page did nothing in Play** (owner on
  beta.13: "I have to scroll really fast to initiate the zoom"). Play counts
  a zoom under 1.08 as the whole page, so a pinch that barely moved does not
  leave it a hair off, and asked that after every wheel event: a smooth
  wheel's or a touchpad's small steps each went back to 1. Now the wheel is
  asked once it has rested 300 ms. `zoom-walk`: twelve steps of 15 px, 100
  before, 125 after.
- **Playback speed is set between 10 and 400 a minute** (owner: "I can't
  adjust the BPM over 108?"). It was a rate kept to a quarter and twice the
  tempo written, so a piece opening at 54 stopped at 108 (and 14 the other
  way), and a faster section later allowed more. Now the limits are beats a
  minute at the tempo written where it is set (`player.rateWithin`,
  `TEMPO_RANGE`); the rate still carries the tempo changes after it along.
- **A hairpin starts after the dynamic at its start** (owner: "sometimes the
  start dynamic of a crescendo overlaps with the crescendo"). Verovio 6.4.1
  links a hairpin to a dynamic on the same note and staff (whatever the
  placement, `<offset>`, `<staff>`, voice, or one `<direction>` or two: all
  linked) and starts it a quarter of a space after the dynamic's right edge
  (`View::DrawHairpin`), but only where at least a space is left before the
  hairpin's end; otherwise it drops the adjustment and draws the hairpin from
  the note, through the dynamic. Its spacing makes no room for either. So
  the short ones overlap: on 147 made-up bars (p, mf, ff, sfz, fp, ppp;
  crescendo and diminuendo; above and below; over a sixteenth, an eighth, a
  quarter, to the barline; with an end dynamic, niente, words) 71 overlapped,
  up to 3.7 spaces (a ppp under a crescendo over one quarter; an mf over one
  quarter 2.8). Nothing in the file or the options changes that: there is no
  option for it. So `render.hairpins_after_dynamics` starts each hairpin
  that begins inside its dynamic where Verovio would have started it, a space
  long at least (lengthened past its end note if need be); where that would
  run into the next dynamic, hairpin or the staff's end the dynamic goes left
  instead, by half its width at most and not into what is before it (a
  hairpin ending at it is shortened to no less than a space). After: 3 of 147
  overlap: two where Verovio set two dynamics a sixteenth apart on one
  another (nothing is moved there; it would need room in the spacing), and a
  dynamic in the middle of a long hairpin, which is not a start and was left
  as it is. `render.LAYOUT` is 16. Made-up bars only: the owner's piece was
  not available, so the case they saw is assumed to be the short-hairpin one.
  The SVG and PDF downloads (`formats/builtin`) still draw as Verovio does.
  **Its cost, because the device draws a page again after every written
  note.** The first version drew such pages with `svgBoundingBoxes` and read
  each page into a tree to find the boxes: on a made-up page of 40 short
  crescendos (2 pages) the drawing went from about 84 ms to 253 ms on this
  PC, its own step 85 ms a page, and 43 ms on a page with no hairpin (the
  boxes double the page). Now nothing extra is asked of Verovio: the hairpins
  and dynamics alone are read by pattern, a dynamic's width from Leipzig's
  glyph sizes (`_DYNAMIC_GLYPHS`, held to the font by a test) and its staff's
  space from its glyph's scale (a quarter of the font size), and a page with
  no hairpin comes back as it was. The step: 2.0 ms on that page (30 of 90
  hairpin and dynamic pairs overlapping before, 0 after), 0.08 ms on a page
  with no hairpin; the drawing 90 ms against 84. A dynamic in words is
  measured as half its size a letter. Tests: `test_server_render.py`, the hairpin tests.
- **Is Play's page soft on a PC?** (owner: "Do we render at full resolution
  for whichever screen it's getting viewed at? It looks a bit blurry on my
  PC"). Measured in Edge with the browser's own scale factor
  (`--force-device-scale-factor`, as Windows scaling gives it; Playwright's
  emulated `deviceScaleFactor` reports a wrong `devicePixelContentBoxSize`
  and screenshots at CSS size, so it cannot answer this). PC figures, a
  made-up piece. At the whole page the picture is not the cause: at 100,
  125, 150, 175 and 200 % and nine window sizes its canvas is exactly the
  device-pixel box the browser shows it in (29 of 29 pages; 125 %: 443 x 707
  CSS px, canvas 554 x 884, box 554 x 884, at a device x of 508.75), the
  screen is the canvas pixel for pixel (100 % of pixels within 8 levels),
  and the same drawing laid out in the same box is as sharp (share of grey
  in the ink 0.380 against 0.389 at 125 %, 0.464 both at 150 %). What is
  soft there is the antialiasing of a small page at 100 %, the same laid
  out. Three faults of ours were found, each fixed:
  - **A change of screen density was never drawn for.** Windows keeps a
    window's size in points when it is moved to a screen of other scaling,
    so the page's width in CSS px stays, and the picture was drawn again
    only for a new width: moved from 100 % to 150 %, 501 x 799 pixels shown
    in 752 x 1199, from 125 % to 175 % 626 x 999 in 877 x 1398. Now the
    density is watched (`lib/density.svelte.ts`, a `resolution` media query)
    and a page is painted again when it changes (`Page.svelte`). Headless
    Edge fires no media query when emulation changes the density, so the
    query's listeners were told by the walk after the change: then 752 x
    1199 and 877 x 1398. A real move from one screen to another has not been
    tried.
  - **A page fit to the width of a large screen was stretched.** The 9 M
    pixel ceiling of `canvasSize` held it under the screen: fit to width at
    2560 x 1440 and 100 %, 2,375 pixels across shown in 2,536; at 2048 x
    1152 and 125 %, 2,375 in 2,530; at 1707 x 960 and 150 %, 2,375 in 2,526.
    Such a page is now laid out (`pictureCoarse`, `PageStack.svelte`), sharp
    at any size: edge energy per ink pixel 9,954 -> 19,505, 10,037 -> 18,825
    and 9,809 -> 19,282 on those three. Never at the whole page on the
    tablet (1200 x 1920 pixels: 5.2 M lying down, fit to width), so its turn
    is as before; fit to width at 1920 x 1080 and 100 % (5.7 M) stays a
    picture.
  - **A page could open blank.** Now and then a stand page is given width 0
    before its real one (1 load in 9 to 10 at 200 %, recorded by a
    MutationObserver); its picture was asked for at width 0, which paints
    nothing, and only a page painted once was painted again for a new width.
    Old build: the one load in ten that began at 0 px stayed 300 x 150 (the
    canvas's default) after 8 s; new build: that load painted. A paint
    overtaken by a new width is now begun again for it as well.
  Check and Edit: Check's pages are the same pictures, measured 1:1 at 100
  and 125 %; Edit's page is laid out. turn-latency x6 medians as before
  (upright frame 20 -> 15, lying down 12 -> 11 ms; two runs after, each with
  one worst of 500-700 ms in a different case, on a turn with a long task;
  the run before had a 436 ms long task); zoom-walk all right; mode-switch
  32 checks right, 0 pages drawn on a change of mode.

- **Settings: the built-in value, a Reset tag, and the print size as a slider**
  (owner, 2026-12-07: "I changed the print size from normal to large, then
  back. Somehow this now shows the setting as Chosen when it's on the
  default." / "Could we add more print sizes? Maybe a slider instead of
  buttons? I want to be able to really fine tune it per piece." / "can we
  mark which setting is the default somehow? Or a tiny button the same size
  as Chosen to revert to default.")
  - **Why it said Chosen.** Choosing Normal again stored `print: "normal"` at
    common, and a stored value is "set here" however it compares with the
    built-in one. At common the built-in value and no value are the same
    thing: `withValues(set, values, level)` does not keep it at common (a
    piece or a set list does keep it: that is a decision not to follow what is
    above), and `levelRows` reads a stored built-in value at common as
    Built-in, so what was stored before this fixed is read right too. Test:
    `prefs.test.ts`, "choosing the built-in value at common".
  - **Marked.** A ring in the built-in segment of a segmented control, "(built-in)"
    in a dropdown's option, a tick named "Built-in 100%" under a slider,
    "Built-in: off" beside a toggle or colour that is not on it, and one line
    at the top of the panel saying what the ring is. Beside Chosen at common,
    only where a value is chosen, a **Reset** tag exactly its size (padding,
    border, type; 18.9 px high each, measured on the tablet); on touch its hit
    area is made 38 px tall by a pseudo-element, the tag does not grow. It
    sends `undefined`, which at common is the built-in value again.
  - **Print size is a number**, `print`, 75 to 200 per cent in steps of five
    (26 values), 100 built in. Before: "normal" or "large". Old stored values
    are read as 100 and 140 (`clean` on the device, `clean_settings` on the
    server, which also accepts the old words from an older app); an older app
    reading a number drops it and inherits. The page is drawn
    `printWidth(p) = round(2100 * 100 / p, to ten)` units wide, so the staff
    is the same on a narrower page (Verovio's units); 100 and 140 are still
    2100 and 1500, named `page` and `large` or `s2100x..` / `s1500x..`, so
    **every page kept before this is still the one used**. The server draws
    only the 26 widths (`viewer.PRINT_WIDTHS`, from the same rule in
    `viewer.print_width`) and heights in steps of 50 from 600 to 5000 (the
    floor was 900; 200 per cent of a lying-down sheet is 650 high). So a print
    is at most 26 widths x the shapes a piece is read in: the device's kept
    pages are cut to 64 MB (oldest read first) as before, and the server keeps
    one set of drawings per print asked for, as for any print.
  - **Speed.** Nothing is asked while the knob moves: `Slider.svelte` calls
    `onmove` for the figure beside it and `onchange` once it is let go (a key
    press waits 350 ms after the last one, so holding an arrow is one
    change). Measured with a pointer drag of 20 moves across the print
    slider in Play (made-up 160-bar piece, the server on this PC): 0 requests
    while moving, one `PUT /api/viewer-settings`, one request for the new
    print's index after. The new print is drawn once, the first time it is
    asked for: about 0.8 to 1.2 s for the index of 160 bars, then 0.2 s a
    page (curl on this PC, five sizes); the same print again is 0.2 to 0.25 s.
    A page turn, a mode change and a write are untouched (no code in them was
    changed; the prints' names are the same strings as before).
  - The head of a page (`head_apart`) now estimates letter width against the
    page's own width, so a long title on larger print is not taken for
    fitting; an unchanged page at 100.
  - Walks: `tools/view-walk.mjs` set the print by clicking Large and Normal;
    it fills the slider with 140 and 100. Not re-run in full (needs its
    own setup); the settings walk above was run by hand on the phone, the
    tablet and the desktop, both themes.
- **Every sidebar is resized by dragging its edge** (`ResizeHandle.svelte`,
  `lib/sidesize.ts`). The owner: "The sidebars should be resizable by dragging
  them like in Umber for example." The main sidebar (right edge, 200 to 400 px
  and at most 40 % of the window), Check's sidebar (left edge lying down, 320 to
  720 px and at most 60 %; the top edge upright from 700 px, 160 px to 70 % of
  the height; none under 700 px, where it is a folded line, nor while correcting
  upright with the list folded), Edit's panels, and Check's "Said and sent" and
  History panels (left edge, 300 to 760 px). Copied from Umber
  (`panels.rs` `width_splitter`, `dock.rs` `set_width`): the handle on the
  panel's inner edge (so a press is never one on the music beside it), a
  resize cursor, a limit each way and whole pixels, the size kept. Not in
  Umber and added here: a double press gives the usual size back, the arrow
  keys step it (16 px, Shift 64, Home and End the limits) on a
  `role="separator"` with `aria-valuenow`, and the size is kept per sidebar in
  this browser (`sheeets.size.<name>`, guarded storage, as `lib/tabs.ts`).
  Check's container query is untouched: it reads the sidebar's own width, so a
  wider sidebar puts the versions side by side as before. **Speed:** while the
  pointer moves only the handle moves (a transform) and the size is set once,
  on release, as a pinch is. Measured on this PC (made pieces, Edge,
  `app/tools/resize-walk.mjs`; PC figures, never the tablet's): the browser's
  own layout counter did 0 layouts and the pages' DOM 0 mutations during a
  drag by mouse or by a finger, in all five places; on release 4 layouts (Check
  lying down), 3 (upright), 2 (Edit's panel), 1 (the main sidebar), from the
  pointer going up to the second frame 18 to 34 ms at full speed and 186 ms
  with the processor slowed six times (Check lying down, 120 px wider; 32 to 40
  ms for the others). The handle's strip is 8 px with a mouse and 22 px on the
  tablet (`html.tablet`) and takes the finger only there (`touch-action:
  none`), so the page's swipe and pinch are as they were. touch-walk all
  well; mode-switch 32 checks right, 0 pages drawn on a change of mode (its
  first run had two checks fail, the 25 ms first entry into Edit and presses
  queued at a mode change; both passed on the second run, and no sidebar is in
  either). Not done: the
  Play sheet (a scrolling settings sheet, not a sidebar), and nothing has been
  tried on the owner's tablet.

## Bringing a MobileSheets library in (2026-12-07)

The owner plays from MobileSheetsFree and asked for its library to come in:
the pieces, their set lists in order, and the drawings and stamps placed on
the originals; with the same choice as an upload of reading the music or
keeping the original, and a third choice for both, reading only the titles.
The format, its sources and what each field means are in
`docs/import-formats.md`; this is what was measured and decided.

- **The backup is the way in.** MobileSheets' "Backup Library" writes one
  `.msb`: a big-endian container holding the app's settings, its SQLite
  database and every song's files, in that order
  (`src/sheeets/imports/mobilesheets.py`, pure reading, nothing executed).
  Its other exports carry either no files (`.mss`) or no way to take the
  files out (`.msf`). The owner's backup: MobileSheetsFree 3.9.17, 185 MB,
  container version 6, database version 61 (MSPro-Tools' schema is 58; the
  columns are read at run time, so the reader does not care).
- **The owner's library, read whole:** 164 songs, every one a single PDF with
  a page order (several show a few pages of one larger PDF), no pictures,
  text, recordings or passwords; 21 set lists with 184 entries; 680
  annotations: 530 pen, 120 shapes (116 flat rectangles, which draw as short
  lines, and 4 hairpins), 30 stamps, no text boxes or highlighter. All
  `Version` 3, `Layer` 0, opacity 100. Composer and artist tables empty.
- **Where an annotation lands.** Its numbers are in the page's own units: all
  680 were drawn on a page within 1 pt of their PDF page's size (worst
  0.8 pt), so each axis is divided by that size and y put in page widths, as
  a scan marking wants (`server/import_marks.py`). Drawn back on three of the
  owner's pages they sit on the music they belong to: a natural beside a
  note's name, an "F" stamp over a whited-out mp, strokes over the notes.
  They are relative to the whole page; MobileSheets' crop is ignored, which
  is right because Sheeets shows the original whole.
- **What came in:** 164 pieces, 21 set lists with all 184 entries in their
  order (the order is `SetlistSong.Id`; no order column exists), 680 of 680
  annotations placed as 2,913 markings: 2,883 ink (one per stroke: 2,763
  pen strokes, 120 shapes), 22 stamps, 8 text. Inks: red 2,369, white 379,
  black 145, orange 13, blue 5, green 2.
- **White is a correction pen.** 63 of 530 pen annotations (379 strokes) are
  white, up to 50 pt wide, laid over printed marks to hide them. They come in
  as a covering ink (`COVERS.white` in `viewer.ts`), not offered as a pen,
  drawn in the colour of the paper it lies on: white, warm or night (`PAPERS`;
  the owner, 2026-12-08: "White correction pen should match the paper in the
  read version"; until then it was white on warm paper). A grey (9E9E9E, BEBEBE) is a
  pencil and goes to black, never white.
- **Stamps are characters of a music font.** Only signs two sources agree on,
  or the owner's pages bear out, are mapped (`STAMPS`): f 8, ff 5, natural 4,
  mp 2, mf 2, eighth note 1. "∑" 3, "/" 2, "’" 2 and "Ï" 1 were not certain
  and are kept as text markings of their character, said in the summary. The owner
  is content with that (2026-12-08).
  An earlier map that guessed "∑" as a whole rest and "Ï" as fff was taken
  out: a wrong sign on a player's page is worse than a plain character.
- **Not brought over, and said:** 403 cropped pages (shown whole), the 8
  stamps above (kept as characters). Recordings, bookmarks, text and ChordPro
  files, picture stamps and anything on a page the original lacks are counted
  and said the same way; none were in the owner's backup.
- **Speed.** The upload is streamed to disk (`data/imports/<id>.partial`;
  the magic is checked after 4 bytes, the size against
  `SHEEETS_MAX_IMPORT_MB`, default 8 GiB) and a server thread brings the
  library in, its progress in the `imports` table and streamed over SSE like
  a reading's. The owner's 185 MB: 16.5 s on this PC, with `/api/health`
  answering in at most 0.42 s meanwhile. Nothing is added to the piece
  screen: the markings are ordinary rows, read as before. An import
  interrupted by a restart is taken up again (`Importer.resume`), and a song
  brought in twice is found again by its title and file hash (`imported`)
  unless its piece was deleted.
- **Titles only** (`jobs.mode = "front"`): a job that runs `front_read.read`
  on the original and fills the title, names, instrument and movements'
  headings the person has not edited (never the title of an imported piece,
  which is the person's), in seconds and with no notes; "Read the music" in
  the library and on the job reads it in full later. A worker from before
  claims `full` jobs only (`claim?modes=` defaults to `full`).
- **Not yet:** forScore, piaScore, Newzik and Henle are listed in
  `docs/import-formats.md` with what each exports; the Upload page names them
  and suggests sending their PDFs. Not tried on the tablet; the stamps kept as
  characters and the hairpin's opening (the fifth number taken as the full
  height, per the manual) want a look beside the app.

Tests: `test_import_mobilesheets.py` (36), `test_server_import.py` (14),
`test_server_front.py` (8), from a backup made in code (`tests/msb_fixture.py`,
made-up songs); `uploads.test.ts`, `imports.test.ts`.

## The developer's loop (2026-12-07)

The owner: "sometimes I feel like we aren't developing, just waiting for you
to finish some invisible run". Each step measured before and after; the PC
figures move by a third with what else is running on it (another session's
browsers at 100% made a 52 s parallel run take 254 s), so take the best of a
few.

| step | before | after | what changed |
|---|---|---|---|
| Python tests on the PC | 226 s | 52-60 s (`-n 12`; 54 s at 16, 60 s at 8) | pytest-xdist (`dev` extra). All 2,122 pass in parallel, none needed changing. |
| vitest | 44-49 s | 10-16 s | jsdom was made 67 times, 83% of the run. Files run without a document unless their first line asks for one (`// @vitest-environment jsdom`, twelve files). Every file keeps its own worker. |
| image build after a code change | 260-290 s | 85-98 s | the Python packages are a layer of their own, read from `pyproject.toml` (`dependencies` + `server`) and held to `constraints.txt`; Sheeets goes in last, `--no-deps`, then `pip check`. |
| image build, nothing changed | | about 28 s | |
| context tar | 7.8 s | 2.0 s | gzip level 1: 45.6 MB against 44.3 MB, the web UI is already compressed |
| smoke test on pancake | 1,023 s | 207-235 s of tests, 218-246 s in all | pytest-xdist in the image, one process per processor (32) |
| code change to a tested image | about 21 min | 316 s (98 s build, 218 s smoke) | `tools/release.py --tag sheeets:fasttest --no-web` |
| release step | by hand, one at a time | `tools/release.py` | the APK is built on the PC while pancake builds and tests |

What did not help, or was not done:

- **vitest's `pool: 'vmThreads'`**, which vitest itself suggests: 63 s, and two
  tests failed (`api.test.ts`, a reconnect; `PageStack.svelte.test.ts`, a
  measurement). **`isolate: false`** was 14 s with every test passing, but
  files would share one document and its globals; the per-file environment
  gets the same time and keeps them apart.
- **One BLAS thread per test process** on pancake: 200 s against 235 s, not
  used, because the server runs with threaded BLAS and the tests should see
  what it runs. 16 processes instead of 32: 256 s.
- **The smoke test on fridge.** Its i5 ran a suite of the same size in 83 s
  with 6 processes, a third of pancake's time, but the deployed image is built
  on pancake and the smoke test has to test that image. Fetching it out of
  pancake (`images/<tag>/get`, 3 GB through Portainer) gave nothing usable in
  six minutes. Building the image twice would test a different build.
- **Fewer tests in the image.** Considered (only what can fail there:
  engines, fonts, paths) and not done: the whole suite in four minutes is
  affordable, and a list of image-only tests would go stale.
- **The slowest Python tests** are three full-page runs in
  `test_two_engines.py` (11.5, 7.9 and 7.4 s) and the desk's quick press
  (3-4 s each, five seeds). In parallel the 11.5 s test is the floor; making
  the pages smaller would change what they test.
- `npm run build` (9 s) and `svelte-check` (18 s) were left as they are.
- `beta.sh` (outside the repository, `E:\sheeets-android`) runs `npm ci` and
  `tauri android init` every time; another session was using it, so it was
  not changed or timed here.

Guarantees kept, and how:

- **A smoke test that says "passed" ran its tests.** pytest writes a junit
  report and `docker/smoke_check.py` reads it: no report, no tests, a
  nonzero exit, a failure or a skip fails. `tests/test_smoke_check.py` holds
  each of those, including the script as it is called with no report. Run in
  the image with pytest's files deleted, the smoke test said "FAILED: pytest
  wrote no report (exit 1); no test is known to have run", exited 1 and did
  not print "smoke: all checks passed". `tools/release.py` deploys only when
  the smoke test exited 0 *and* printed both its verdict lines.
- pytest and pytest-xdist are installed when the image is built, pinned by
  hash (`docker/test-requirements.txt`); the smoke test fetched an unpinned
  pytest from PyPI on every run until now. setuptools is pinned the same way
  (`docker/build-requirements.txt`).
- `nproc` answers `OMP_NUM_THREADS` when it is set: a run with it at 1 went to
  one process for twelve minutes. The smoke test counts with
  `os.sched_getaffinity`.
- Portainer's build API passes the build log on in large pieces, minutes
  late (on one build everything arrived at the end, on another everything up
  to the long step at once), so the step times `remote.py` prints are arrival
  times; whole builds were compared instead.

## The measuring run, overhauled: two stress pieces, where the time went, partial runs, runs kept (2026-12-07)

The owner (2026-12-07): "make a new test piece that has every single feature
we support, and it should be quite large as this is intended as a stress
test"; then, "it doesn't have representative pages of a single part that is
intense. At least one of the pages should be one persons part, with a bunch
if instrument changes, dense notes, a lot of bars on a single page"; and
"When we do full test passes we can do both pieces". The button stays in
Settings > This device > Performance.

**The pieces** (made up by rules from one seeded random source, the same bytes
every time, served at `/api/measure/{part,score}.{musicxml,pdf}`, written to
files by `tools/stress_piece.py`):

- `part` (`stress_part.py`), measured first: one percussionist, one staff,
  13 instruments in turn (snare drum, xylophone, tambourine, glockenspiel,
  timpani, four toms, vibraphone, triangle, suspended cymbal, marimba, bass
  drum, wood block, crotales), each asked for over the rest before it ("To
  Xyl.") and named in bold where it begins (`text-instrument-N`); percussion
  clef on five lines, treble and bass clefs, a one-line staff for the
  tambourine and the triangle. Dense 16ths, 32nds, tuplets of 3, 5, 6 and 7,
  rolls tied on, flams, drags, sticking, accents, a dynamic on four bars of
  five, hairpins on half, 62 letters (A to JJJ), 43 instrument changes,
  tempo changes, rests of 4 to 40 bars, repeats with endings, one- and two-bar repeat signs. 1,313 bars,
  693 drawn, 5,726 notes, 1.5 MB. At the default print (`s2100x3350`):
  **15 pages, 142 systems (9.5 a page), 4.9 bars a system** (2 to 11; 44 a
  page) and **3,795 SVG elements a page** against the score's 3,566. The
  owner asked for 6 to 8 bars a line and 10 to 12 lines: Verovio's spacing
  at this print does not put 7 dense bars on a line; the first try (dense
  bars only) gave 3.2 a line, a mix of a third dense and short metres gave
  4.9. Playback follows every instrument (13 of 13 sounds heard). Original:
  19 A4 pages, 3.9 MB, 10 s to make.
- `score` (`stress.py`): 11 parts, 13 staves, 73 bars, every feature, about
  38 pages, original of 41 pages.
- `small`: the 0.6.2 marimba, outside the whole run, for reading against
  0.6.2.

Each stress piece is imported as the reading of its original (so Check can
be entered) with markings put on through the API: three pen notes and three
stamps a bar, a span every second bar, words every fourth, six of each on
every page of the original. The score is marked on every drawn bar (1,014),
the part on every second (2,609).

**Faults met making them**, each fixed where it was ours:

- The original is the server's own pages through MuPDF (`stress.flat`). It
  scales no nested `<svg viewBox>` (pages ten times too large), reads no
  `<style>`/`currentColor` (no stems; Verovio's hidden placeholder ellipses
  drawn as four dots above the first staff: not signs of the music), and
  draws a stroked `<text>`, or one with white space between its spans at
  font-size 0, twice. The last copy left, "Allegro", was an empty `<text/>`
  (an unprinted bar number) taking the next text into its match.
- Verovio 5 draws a key change on every staff, the percussion's too (2
  sharps on 13 of 13 staves, however the percussion's key is written: fifths
  0, mode none, print-object no, no key). Not fixed: the viewer's.
- Verovio draws no mid-line change to the percussion clef (from treble to a
  drum after a rest); the clef is in the file. Not fixed: the viewer's.
- "sticks" alone over a drum is played as the instrument Sticks, struck
  together (`instruments.named` prefers a name to a way); both pieces now
  write "with sticks". A cymbal at G5 with an x head on a part's five lines
  was played as a hi-hat; at A5, the crash's place, as the cymbal.

**What a run says now** (`measure.svelte.ts`, `trace.ts`): per action, a line
of where its time went, as means over the samples under "As it is": the
browser's long frames (over 50 ms; Long Animation Frames) split into script
(by function or caller, file:position; `app/tools/loaf-names.mjs` maps a
position to the source through the hidden source maps kept in `app/maps/`),
forced layout, rendering steps, style and layout, the rest; the frames and
the longest gap; the app's own marks with when each came (`open: first page
drawn @135`); requests and bytes; elements, pages and heap afterwards. The
marks are `lib/timing.ts` `step`: a flag tested when no run measures. 10 M
steps off take 7.9 ms on the PC (0.8 ns each; an open passes 7), on 367 ns.
The old always-on marks in `Page.svelte` ("picture made", "page laid out
whole", "staff boxes aside") are as they were.

**Partial runs** from an address, with `start=1` to begin at once:
`#/settings/measure?actions=open,mode&switches=asis&rounds=1&warm=0&start=1`.
`actions` takes open (both opens), all or names; `piece` part, score, small,
several with commas, or both; left out it is both for the whole run and the
part for a run that narrows actions, switches or rounds. `trace=0`, `keep=1`
(keep the piece and use it next time), `tag=x`.

**Runs kept**: every run is posted as it starts and put as it goes
(`server/measuring.py`): `POST /api/measurements`, `PUT .../{id}`,
`GET /api/measurements?tag=&limit=`, `/latest?tag=`, `/{id}` (`?text=1` for
the text); a signed-in device or the feedback token reads, only a device
posts; 200 kept an account. Copy and Save stay on the page.

On the PC (Edge headless, 800 x 1280 at 1.5, touch, no CPU slowing; **PC
figures, not the tablet's**): the partial run above on the part, 25 s from
the address to the results (13 s making the piece); the whole run, both
pieces, every switch, 3 rounds after a warm-up, **447 s**. "As it is"
medians, part / score: open-cold 287 / 300 ms, turn 7 / 6, mode 20 / 21,
check 15 / 13, write 133 / 280, undo 19 / 28, pinch 7 / 7. No long frame
over 50 ms at x1 but in the opens; at CPU x6 the breakdowns fill (an
earlier score run: open-cold 7,094 ms, its first page drawn at 6,119). The
first open of a new part after the server started took 8.7 s, the server
drawing its pages for the first time.

## A reading round: tuplets, rests run together, fermatas lost (2026-12-08)

The owner (2026-12-07): "Quintuplets and septuplets for example don't get
read correctly at all. I have another part ... that we can go through, proof
read etc. to get learnings for weakpoints. But importantly. The goal would
not be to get a perfect reading of [that part], but to get examples of what
the reader reads poorly to improve it in general."

**The proofread.** The owner's second percussion part of the same piece (a
PDF with the page drawn in it, 601 printed bars, the server's reading of
2026-12-07) was looked at system by system, every one of 74: the printed
system cropped from the PDF, the reading's bars drawn under it with Verovio
the way the server draws them. About 51 faults, by kind (bars):

| kind | bars | said by a doubt |
|---|---|---|
| a 5 or 7 not written as one | 7 | 7 |
| one head lost | 5 | 5 |
| a bar lost, or two bars as one | 2 | 2 |
| two rests run into one bar and read as one rest of 60 | 1 (+55 bars to every later number) | wrongly: "a rest of 60 written in" |
| drags written as notes | 1 | indirectly |
| fermata missing | 3 + 1 | 1; on one a resolved doubt said it was written |
| let it ring missing | 6 | 0 |
| vibraphone pedal brackets missing | ~15 systems | 0 |
| words over the staff missing or misplaced | 7 | 0 |
| rehearsal mark one bar late / missing | 2 | 1 |
| pitch (a flat lost on a staff that changes clef; a tie between two pitches) | 2 | 0 |

Every fault in the notes had a doubt; every fault in what stands round them
(fermata, let ring, pedal, words) had none. Against the first part's 46
doubts the owner marked wrong and the scanned part's 87 remarks
(`fleet/perc2-findings.md`, private): lost heads and 5s/7s read as 3s are
the largest note kinds on all three, and wrong rest counts or bars run
together did the most damage on all three. Kinds worked on: the 5s and 7s,
the rests run together, the fermata the sidecar said was written.

**5 in the time of 3, 7 in the time of 6.** Every 5 and 7 of the part fills
a whole bar: five quarters in 3/4 and seven eighths in 6/8. The drawn path
read the number (`stems.tuplet_numbers`), but took a 5 only as 5:4 and a 7
only as 7:4, found no way to fill the bar, and left the bar to the first
engine, which lost a head and fitted the rest with triplets. Now, where no
group fills the bar at the usual ratio, the number also stands for the other
ratios it is printed at (`stems.OTHER`: 5 in the time of 3 or 6, 7 in the
time of 6 or 8, 4 in 3 or 6, 9 in 6, 2 in 3), in `stems.bar_of`,
`confirm.lay` and `drawn_whole`, and in that second round a group with no
bracket must be the whole of its beam (`stems._whole_beam`: a 5 over the
middle of a beam of eight was given a span inside it in a test). Mixed values
summing to the number of units are allowed there (`_unit(loose=True)`).

| set | before | after |
|---|---|---|
| owner's second part: the 5s and 7s (86, 88, 90, 92, 96, 143, 144) | 0 of 7 right | 7 of 7; nothing else changed |
| owner's first part | | unchanged bar for bar |
| 45 engraved pieces, tuning (clean) | 17,736 of 18,576 notes | same; 0 bars better, 0 worse |
| 20 fresh engraved pieces, unseen, picked for tuplets (`fresh5`, clean) | 7,271 of 8,512 | same; 0 better, 0 worse |

The engraved sets' 5s and 7s stay as they were: on the 45, 5s 4 of 12 bars
right and 7s 1 of 10; on the 20 fresh ones 8 of 12 and 18 of 32. They fail
for other reasons, none of them the ratio: a page whose reading does not
line up (a snare piece's 5s), a tuplet number in a font no `tupletNum` box
names (a vibraphone piece's 7s), signs the detector has no class for. On a
picture (a scan, a photocopy) nothing changed: the 5:4/7:4 offers of
`rhythm.marked` stay offers, 0 of 12 5s right on the photocopied 45.

**Two rests run into one bar.** The page prints a rest of 2 bars in 4/4, a
3/4, and a rest of 3 bars. The first engine wrote one bar of rest; the count
over it was read off the picture as 60 (`rest_counts`), 59 bars were added,
and with 55 bars too many on the page the drawn bars (`drawn_bars`) could
not be lined up, so nothing corrected it. Two changes:

- On a drawn page a count read off the picture is not taken where the drawn
  bars under the sign deny it (`rest_counts._drawing_denies`): the sign
  stands over more than one printed bar, or over one with another number
  drawn. A bar with no number read in the drawing says nothing. Rejected on
  the way: not reading a drawn page's picture at all lost 11 counts of 27 on
  the fresh set (bars exact 1,023 -> 988), and taking only a count the
  drawing has somewhere on the page lost 2 (one on each set: a rest of 3 at
  the head of a piece whose number the drawing does not read).
- A file bar of rest over several printed bars, every one of them only rest,
  is cut where the drawing's barlines are, each bar with its count and
  metre (`drawn_bars`, a resolved `written-as-printed` doubt that names the
  counts and says the printed bar numbers add up with it).

The part went from 655 measures to 600 (601 printed; the other is the
598-599 merge, not touched), and with the bars lined up the drawing wrote
two more bars right (334 and 336, a lost head each). Open doubts on the
part: 48 before the round, 20 after; three of the ones gone were false
("the reading has a rest of 4 bars and the number over it reads 1": the
drawing's 4 was right). On the engraved sets the rest counts are as before
(`tools/rests.py`: 15 of 64 printed rests written with their count on the
45, 27 of 66 on the fresh 20), and every bar is as before (bars exact 2,168
of 2,508 and 1,023 of 1,349). The owner's first part is unchanged. On
pictures, where nothing of this runs, the fresh 20 photocopied (6,971 of
8,512 notes, 880 bars exact, all three changes in) and the owner's scanned
part (410 bars, read with an earlier form of the rest change) are unchanged
bar for bar.

**A fermata over a rest lost when the bar was written again.** The drawing's
fermata was written on the file's rest (`drawn.fermatas`), then the bar was
written as drawn (`drawn_whole`) with new rests, and the fermata went with
the old rest; its resolved doubt still said it was written. Put back on the
rest at the same time it went on the wrong rest on the first part (bar 511:
one bar of rest in the file, drawn as a whole rest and a quarter rest with
the fermata over the quarter). Now the fermatas the old rests carried go on
the rests drawn under a fermata of the drawing (`_rest_fermatas`), at most
as many as there were. Second part bar 343 and first part bar 511 now have
theirs, on the rest the page draws it over. The engraved sets' keys have 16
fermata bars, all read before and after.

Not done, and what would come next: let it ring on a half note into a rest
(the same figure was read five bars earlier), the vibraphone's pedal
brackets, words over the staff, and the lost head in a group of sixteenths
(5 bars here, 14 on the first part, mostly cues), which is the largest kind
on all three parts and the first engine's.

## A second reading round: let ring, pedal, words (2026-12-08)

The same part and the same method as the round before: the faults of the
owner's second part that no doubt said anything about, worked on in the order
let ring, the vibraphone's pedal brackets, the words over the staff. Before
and after are both local readings of the original PDF (two engines, the
cached pages reused), so the server's own reading is not the "before".

**Why five let-rings were not read.** The same figure, a half note with a
short curve into the rest after it, was read in bars 9-14 and not in 27-31.
The curve rule was not at fault: no bar of the line 26-32, nor of the line
before it, was given its measure. Bar 26 is a rest the first engine did not
read, put in by the drawn bars (`id="not-read-1"`), and the line's break went
with it. A bar put in is not among the printed bars (`witness.printed_bars`),
so `drawn_bars._file_lines` never saw the break and made one line of 19-32
out of the file's two; it then matched nothing on the page and both lines
were left out of everything that goes by the drawing's bars (signs, ties,
the check against the drawing). A break on a bar put in between two printed
bars now starts a line. With it the five let-rings are read, and the boxed
26, put on the line's first bar when the file had no bar 26, is moved to the
bar put in there (`drawn_bars._marks_to_head`; it was one bar late).

**The splash's let-ring at 600** is a curve 5.72 spaces long, and a curve to
nothing was let ring only up to 5 (`drawn_signs.RING`). Now up to 6. On the
engraved sets no tie changed (the curve rule needs no head within two spaces
after the curve's end, so a slur or tie to a note never qualifies).

**Pedal brackets** (`drawn_signs.brackets`, `pedals`). The vibraphone's
pedal is drawn as a bracket under the staff: one open path, a level line with
an upright tick going up at one end or both, 0.48 pt pen, no "Ped." sign
(that one, at bar 37, the first engine reads itself). Through the PDF's
drawing: 44 such lines on six pages of the second part, 34 of them pieces of
pedal lines (29 of them, five carried over a line end) and 10 the halves of
the five 5s' brackets under the staff. Told apart:

- a tuplet's bracket halves face each other across a gap, each with its
  tick at its outer end; a whole one has its number over its middle third
  and spans its group, no more heads under it than twice the number. Any
  digit at its height was the first guard and lost three pedals: a triplet's
  3 under a beam stands on the pedal line near its end on the first part
  (bar 422), in its middle on the second (the same bar, fourteen heads under
  the line), and a 6 near the start of one on the second (bar 360).
- closed over its ticks it is an outline, not a bracket: on the engraved
  pieces LilyPond's beams are stroked outlines, and without that guard 33
  bars of 8 tuning pieces and 57 of 11 unseen ones got pedals none of them
  has. The first version also stopped the whole signs step on one kit piece
  (a note given to two bars), which lost its accents; a pedal that cannot be
  placed is now refused instead.
- a line carried over a line end has no tick at that end and runs past the
  line's last head (or starts before its first, after the clef); the pieces
  are joined only between lines whose bars follow.

A start or stop goes before the first head or rest drawn from its tick on,
where the file's rests are as many as the rests drawn; a stop with nothing
drawn after it goes at the end of its bar if it is in the bar's second half
or after a head. Written as `<pedal type="start|stop" line="yes"
sign="no"/>` below the staff, one resolved doubt per page naming the bars.
One that cannot be placed is an open doubt naming its bars, so a page's pedal
brackets are never passed over in silence. Not where the file already has a
pedal in those bars.

| set | before | after |
|---|---|---|
| owner's second part | 1 pedal (the "Ped." line), 28 brackets unsaid | 28 pedals: 27 brackets written, 1 (552-554) an open doubt, its stop standing before a rest the file holds invisibly |
| owner's first part | none of its 3 brackets | 3 of 3 written (421-423 over a line end, 503-504, 552-554) |
| 45 engraved pieces, tuning (`dev45-rr5`, clean) | 17,517 of 18,357 notes, 2,168 of 2,508 bars | same; 0 bars changed |
| 38 engraved pieces, unseen (`h4-new3`, clean) | 15,831 of 16,941 notes, 1,755 of 2,351 bars | same; 0 bars changed |

(The 20 fresh tuplet pieces of the round before were in a scratch folder that
is gone; `h4-new3` stands in as the unseen set, one piece failing to engrave
before and after as on the tuning set. With no bar changed, every sign
`tools/signs.py` counts is as before too: ties 674 of 750 right on the 45,
accents 724 of 798. The unseen set's keys have no pedal, and of the 45 only
vibraphone-03 has any: 30, which LilyPond prints with its "Ped." sign and
the first engine reads, 29 of 30, before and after. The engraved sets were
last run before the final change, which only touches a pedal refused after
its start was put in and so never runs where no bracket is found; the two
parts were run again with it and are the same bar for bar.)

**Words.** "2+2+3" and "2+3", how the beats of a 7/8 and a 5/8 are grouped,
were dropped as digits (`staff_text.kind_of`): four bars on each part. A
grouping of single digits joined by plus signs is now an expression and is
written over its bar like any other (`staff_text._GROUPING`). "Splash" over
the first bar of the second part's last line was put back a bar, into the
merged 598-599, by `drawn_signs.words_in_their_bars`, which looked for the
text's bar on the line the file had it on, not the line it stands over; it
now uses the staff the words are nearest (within `staff_text.REACH`). It is
now on 600, as printed. "lunga" stays a bar late: the drawing's bars of that
line are given to the file's wrongly because of the 598-599 merge (two
printed bars given one measure), and nothing here can tell.

What changed on the owner's parts, bar for bar: the second part 50 bars (5
let-rings and the splash's, 27 pedal lines over 42 bars, the 4 groupings,
the mark 26 and "Splash" moved to their printed bars, and bar 21, where the
same notes are now written by `drawn_notes` and lose four stem directions),
open doubts 20 -> 21 (the pedal at 552-554). The first part 9 bars, all the
pedal lines and groupings, nothing else.

Not done: the 598-599 merge and what rides on it ("lunga"; the three
fermatas of 599), the lost sixteenth heads, the coda-like sign at 14, and the
stop of a pedal before a rest the file does not hold as drawn.

## A third reading round: heads lost from a group (2026-12-08)

The faults of the owner's two parts where one head of a beamed group or a
chord was lost and no rule put it back: on the second part bars 349, 562
and 597; on the first (`mx7sk50p00avewda`) the cue bars 148-156 and 223 and
the player's own bars 5, 360, 560, 580 and 581. Before and after are local
readings of the original PDFs, two engines, the cached pages reused, as in
the two rounds before.

**The first part was already right.** Every one of its target bars comes out
as printed from the code as it stands; the server's version of that piece
was read before `drawn_whole` existed (`NOTES.md`, "The bars a drawn page
draws, written whole"), and that is all its lost heads were. Checked against
the page: 148-151 (the cue's sixteenths, four heads a beat) and 580-581.
Reading the piece again on the server is the repair.

**562 and 597: a line the reading holds otherwise is lined up from both
ends** (`confirm._ends`). Each is a triplet that lost a head, on a line
where the page's bars and the file's part: on 562's line a rest the first
engine counted differently, on 597's two printed bars run into one bar too
long. `confirm._given` gave a line's bars only where `lay` fitted the whole
line, so neither line had a bar held against the drawing and nothing was
written. Now, where `lay` fails, the line is paired from its first bar
forwards and from its last bar backwards while each printed bar and its
file measure are the same size (one bar each, or a rest of the same count),
and the bars between are left out. Where the file is short and as many
single bars are too long as there are bars missing, those too-long bars are
where the pairing stops; a line with a bar lost and none too long is not
lined up (it cannot be told where the bar went).

**349: another player's flat on the percussion staff.** A glockenspiel cue,
small heads over the player's whole rest under the percussion clef, one an E
flat. Any accidental under a percussion clef made the bar unreadable
(`confirm._alters` raised), and the bar had been read as 5/4 with a rest
nobody drew. A head under 0.85 of the music font's size (`confirm._CUE`, the
same figure `_is_cue` already used) may now carry one, and it is written on
the unpitched note as `<accidental>flat</accidental>` with no `<alter>`. A
full-size head with an accidental under a percussion clef still stops the
bar. The tie from the E flat into 350 is put in by `drawn_signs` as for any
other tie.

**`<cue/>` was after the pitch.** MusicXML puts it first; `drawn_notes._pitch`
inserted the pitch before everything but `grace` and `chord`. All 63 cue
notes of the two parts had it in the wrong place. Verovio drew them anyway.

**Engraved pages with a line not found** (`confirm._given`, the numbers at
the line heads). On two snare pieces words close over a staff hid it from
the drawing's staff finder: the page had one line fewer than the file, and
`_given` then gave no bar of the page at all. Where the counts differ, a
drawn line is now paired with the file's line that starts at the bar number
printed at its head, if the next drawn line's number says the line holds the
bars drawn on it (the last line needs no next number), and `lay` fits it.

**Marimba and xylophone on two staves** (`drawn_whole`, staff by staff).
`drawn_whole` looked only at files of one staff, so a piece on a grand staff
never had a bar written as drawn. Each staff is now read against its own
rows of the drawing (`witness._staves`) and written alone: its own voice
(voice 1 or 5, as the file numbers them), `<staff>` on every note written,
the other staff's notes and voices left as they were. The clef check runs
only on a file of one staff.

| set | before | after |
|---|---|---|
| owner's second part | 349, 562, 597 each a head short; 21 open doubts | the three as printed; 16 open doubts; no other bar changed |
| owner's first part | its targets already right | no bar changed (the `<cue/>` order only) |
| 45 engraved, tuning (`dev45-rr5`), as the server reads (`--alone`) | 17,442 of 18,357 notes, 2,105 of 2,508 bars | 17,481, 2,124: 19 bars better (9 by the line heads, 10 on two staves), 8 the same (on two staves), none worse |
| 38 engraved, unseen (`h4-new3`), `--alone` | 15,766 of 16,941, 1,730 of 2,351 | 15,848, 1,738: 8 better (the line heads), none worse; no two-staff bar changed |
| 45 engraved, tuning, both engines (thorough) | 17,517, 2,168 | 17,538, 2,177: 9 better (5 by the line heads, 4 on two staves), 9 the same, none worse |
| 38 engraved, unseen, thorough | 15,831, 1,755 | 15,903, 1,762: 7 better, 1 the same, none worse |
| 23 fresh engraved pieces, `--alone` | 6,860 of 8,335, 707 of 1,129 | 6,861, 708: one bar better (marimba-01 13), one changed and the same (8), none worse |

(The round before quoted figures read with both engines; the server reads
with Copisteria alone, lower on both sets, so both are given, and each
"before" is that mode's own run of the code before this round. Lining up
from both ends and the cue's flat moved no engraved bar: they are for the
owner's parts. The 23 fresh pieces were picked from PDMX for this round,
none used by any earlier set; scratch only, now deleted.)

Rejected or not done:

- Bars where the lost head is in a second voice (kit-05, a kit piece of the
  unseen set, vibraphone-06, a timpani piece with a clef the reading doubts):
  `confirm.lay` fits one voice and refuses these. Not attempted, and what
  their doubts say was not checked.
- Bars refused because a character in them has no name in the font's table
  (snare-06, vibraphone-01).
- The merged 598-599 on the second part, and page 8's line from 396, whose
  rest count was not read, so its seven bars are given no measure.

## A fourth reading round: two voices, a font's own names, two bars run into one (2026-12-08)

What the third round left, in the order it was asked for: heads lost in a
second voice, bars refused for a character with no name, and the owner's
second part's bars 598-599, run into one bar of 17/4. Measured as in the round
before: the 45 tuning pieces (`dev45-rr5`) and the 38 unseen ones (`h4-new3`),
clean, read as the server reads (`--alone`) and with both engines; the owner's
two parts read from their original PDFs. Every "before" is the code at the
start of the round run again, and came out exactly as the third round's
"after" on all four engraved runs.

**What the doubts said before.** A bar whose head is lost in a second voice
was not silent: `confirm.hold` said "the original draws N head(s) in this bar
and the reading has M note(s)", or, where the file has two voices, named the
heads ("the original draws 16th B4, 16th B4 where the reading has eighth B4,
eighth B4"), and `drawn_bars` named the head by its place from the left. What
it could not do was write the bar: `confirm.lay` lays one voice, and two notes
at one time are closer than any one voice's notes may be.

**Two voices** (`drawn_whole._two_voices`). Where one voice cannot be laid,
the notes with their stems up and the rests over the middle line are one
voice, the stems down and the rests under it the other, and each is laid
alone; the bar is written in voices 1 and 2 and kept only where it then agrees
with the drawing, as every bar `drawn_whole` writes. Refused, and the bar left
as it was: a tuplet's number (which voice it counts is not drawn), a grace
note, a head with no stem (a whole note is either voice's), a rest within
three quarters of a space of the middle line, a voice that does not fill the
bar or fills it two ways, or either voice empty. A drum kit writes its hands
stems up and its feet stems down; so do the two lines of a mallet part.

**A dynamic inside a note.** A bar written anew kept what hangs between its
notes at the times the old notes gave it. Where that time falls inside a
note written now (the second part's bar 598, whose triplets had been plain
eighths when its "p" was hung), `streams.write` put it behind a `<backup>`,
which `confirm.file_bars` reads as a second voice, and the bar was never
confirmed. Such a thing now goes to the note it fell in, and one past the
bar's end to the end (a `<forward>` past it made bar 599 add up to 25/16).

**A font's own names** (`vector.Glyph.name`, `confirm._font_names`). LilyPond's
music font gives most of its characters no code, but its embedded program
names every one: "rests.1", "rests.2", "dots.dot", "noteheads.s2" (PyMuPDF:
the glyph number from `get_texttrace`, the name from
`mupdf.fz_get_glyph_name2` on the extracted font). The bars refused for a
character with no name were: vibraphone-01, a half rest seen twice and a
quarter rest seen once; snare-06, a dot seen once and a 6 in the italic text
font over a sextuplet, seen once. The vote wants three sightings. A character
it left unnamed now takes its font's name where that name is one of a short
list (LilyPond's and SMuFL's heads, rests, dots and accidentals), the
detector boxed it at least once, and every box it stands in is that sort of
sign; a digit of a text font where every box is a tuplet's number. The font
alone names nothing: kit-05's first bar stays unread, its unnamed character
being the note of a metronome mark the detector never boxed.

**Two printed bars run into one** (`drawn_bars._sure_of`, `_cut(timed=False)`).
The cut already existed and asked that the first engine's values fill each
printed bar. On 598 (a quarter rest, then three triplets of eighths with a
drag before seven of them) they did not: the triplets counted as plain
eighths, and 599's dotted quarter rest was read with two dots. Now, where
that fails, the bar is still cut where the page's own drawing reads both
printed bars whole (`confirm.read(every=True)`, `read_bar`) and each fills the
metre the page has in force in one way (`confirm.lay`, with its tuplets).
The notes go to their bars one for one as before, at the first engine's
values with no tuplet, and `drawn_whole` writes each bar as drawn afterwards.
The fermatas the file's rests carried go on the rests written anew under a
fermata, no more than there were (one was lost with the old rest).

| set | before | after | bars better / worse |
|---|---|---|---|
| 45 tuning, as the server reads | 17,481 of 18,357 notes, 2,124 of 2,508 bars | 17,527, 2,156 | 32 / 0 |
| 45 tuning, both engines | 17,538, 2,177 | 17,562, 2,189 | 12 / 0 |
| 39 unseen, as the server reads | 15,848 of 16,941, 1,738 of 2,351 | 16,251, 1,790 | 52 / 0 |
| 39 unseen, both engines | 15,903, 1,762 | 16,291, 1,806 | 44 / 0 |

One piece of each set fails before and after (no reading). Of the better
bars, 16, 4, 47 and 38 were written in two voices; the rest are one-voice
bars written as drawn once a character had its font's name or a hung
dynamic went to its note, and a few changed downstream of those. No bar is
worse on any set, and no existing guard was loosened.

**The owner's parts.** The second part, both ways of reading: 598 is cut in
two and each bar is written as drawn (a quarter rest, then 6/4 of triplets
with their drags; 599 the rests the page prints), so the part has 601 bars
and every bar from 599 on carries its printed number, where before it had
600 and every bar after 597 was one short. "lunga" stays on 599, "Splash"
and "a tempo" on 600. One of 599's three fermatas comes through: the file's
old rest carried one, and no more are put on than there were. Open doubts
16 -> 11 as the server reads, 65 -> 39 with both engines; nothing else
differs. The first part with both engines: no bar differs, open doubts
68 -> 58, from characters named by their font. As the server reads it: no
bar and no doubt differs. (A first try at that "before" sat at 0% CPU for an
hour after Audiveris had run out of memory elsewhere; read again on a quiet
machine, it took six minutes.)

**Rejected or left.**

- *Two voices where the drawing does not say which voice a thing is in*:
  a tuplet's number, a grace, a stemless head, a rest at the middle line.
  Each would be a guess; those bars keep their doubt. Of the wrong bars with
  stems both ways left after the round (38 on the tuning set, 12 unseen,
  both engines), most are refused for one of these (vibraphone-06's tuplets
  and chords of two values, vibraphone-04's numbers) or are wrong in pitch
  rather than voice (an accidental: vibraphone-01, glockenspiel-03,
  xylophone-01), which this round did not touch; kit-02's four are faults
  in the key, as before.
- *kit-05's first bar*: its unnamed character is a metronome mark's note the
  detector never boxed. The font names it, but a name with no box behind it
  is not used.
- *The second part's bar 565*, two printed bars read as one, stays refused:
  "a line stands in the bar that is no stem". Nothing was loosened for it.
- *The other two fermatas on 599* are not put in: the file carried one, and
  a fermata the file never had would be an addition.
- *`tools/percussion.py --jobs` runs threads*, so the Python half of a
  reading holds the interpreter lock: four chunks in separate processes ran
  a set about three times faster than `--jobs 4`. Audiveris under that load
  ran out of memory (Java `hs_err` files); its readings are cached, so the
  cost was a re-run, not a wrong figure, and every "before" came out exactly
  as round 3's "after".
- *Review note (merge, 2026-12-08)*: a cut made without the first engine's
  values (`_cut(timed=False)`) leaves each bar at those values with no tuplet
  until `drawn_whole` writes it as drawn. `_sure_of` asks the same reading
  and the same `lay` first, so the two should agree; if a bar is ever found
  cut and not rewritten, that is where to look.

## A fifth reading round: what a note sounds (2026-12-08)

What round 4 left on pitched percussion, "wrong in pitch rather than voice",
and the accidental faults of the owner's two parts. Measured as round 4: the
45 tuning pieces (`dev45-rr5`) and the 38 unseen ones (`h4-new3`), clean,
read as the server reads (`--alone`) and with both engines, and the owner's
two parts from their original PDFs. Each "before" is the code at the start
of the round run again on copies of the sets' caches, and came out exactly
as round 4's "after" on all four engraved runs (17,527 / 2,156; 16,251 /
1,790; 16,291 / 1,806 notes / bars; one piece of each set fails to engrave
on every run, as before).

**What is wrong, by bar.** Of the wrong bars before the round, those whose
only fault is what a note sounds (the same heads at the same times and
values, an accidental not as in the key): tuning set as the server reads 19
of 218, with both engines 17 of 189; unseen set none (0 of 185 and 0 of
167). They are five pieces:

- glockenspiel-03 (8 bars): B for B flat, C and G for C flat and G flat. No
  key, no sign on the page; the first engine wrote flats the drawing does not
  have. Five bars were judged "differs" by the drawing (an accidental only)
  and not written, because `drawn_whole._write` could not lay them: two
  voices with chords of two values. Bar 14 the drawing could not hold at all
  (the file's chords stand otherwise than the stems), bar 7 is under a clef
  the drawing is not sure of, bar 31 is on a line whose key signature it
  could not read. Bars 7, 14 and 31 had no doubt at all.
- xylophone-01 (6 bars): F sharp for F, C sharp for C, in bars of two
  voices, judged "differs" for an accidental only, not laid.
- vibraphone-01 (3 bars): the file changes the key to one sharp at bar 28,
  where the page prints no key (a `printed-signature` doubt said so), so
  every F after it sounds F sharp. The drawing reads its key as none, says
  "differs" on the three bars with an F, and each has an open doubt.
  Writing the bar is refused because the key drawn is not the file's.
- xylophone-02 and -05 (the same piece twice), bar 24, as the server reads
  only: C flat for C, with no doubt. Not looked into.

No courtesy accidental was among them, and no sign the drawing held too
long or too short: `confirm._alters` holds a sign to the end of its bar at
its place, and every bar it judged here it judged right.

**What each note sounds, written as drawn** (`confirm.sounds_drawn`,
`drawn_whole._sounds`). A bar the drawing says differs and `_write` did not
write: each note of the file is given the alter of the head drawn at its
place (and the sign drawn on it, where there is one), and the altered bar
must then agree with the drawing in everything (`hold` says nothing), and
does again when written (`judge` is held against the file afterwards; a bar
that does not is put back). Refused: a note tied over a barline (what it
sounds is carried, not drawn), heads that do not stand where the file's
notes do, and a file whose key is not the key drawn (the `hold` guard is not
loosened, so vibraphone-01 keeps its doubts). A resolved
`written-as-printed` doubt names each note: "Bb4 at beat 1 is B4".

**An open doubt where the drawing cannot hold the bar** (`confirm.sounds_apart`,
`drawn_whole._apart`). A bar not held against the drawing as a whole whose
heads are at the file's places, a note tied in from the bar before left out,
and sound otherwise: a `drawing-differs` doubt naming what is drawn and what
the file has. Nothing written: which note is which head is not certain.

| set | before | after | bars better / worse |
|---|---|---|---|
| 45 tuning, as the server reads | 17,527 of 18,357 notes, 2,156 of 2,508 bars | 17,545, 2,167 | 11 / 0 |
| 45 tuning, both engines | 17,562, 2,189 | 17,580, 2,200 | 11 / 0 |
| 38 unseen, as the server reads | 16,251 of 16,941, 1,790 of 2,351 | same | 0 / 0 |
| 38 unseen, both engines | 16,291 of 16,941, 1,806 of 2,351 | same | 0 / 0 |

The 11 are glockenspiel-03's bars 8, 9, 11, 23, 24 and xylophone-01's 17,
19, 20, 21, 24, 25, each written by `_sounds`; no bar changed anywhere else.
Accidental-only wrong bars on the tuning set: 19 -> 8 as the server reads,
17 -> 6 with both engines. Open doubts added: one on each set in each
mode, both on wrong bars (glockenspiel-03 bar 14, which had none; bar 70 of
the unseen vibraphonep-02, which had two open already). glockenspiel-03's bars 7 and 31 and
xylophone-02/05's bar 24 stay wrong with no doubt; vibraphone-01's three
keep theirs.

**The owner's parts.** The first part's 13 accidental faults from its
proofread (`fleet/perc2-findings.md`) are all written as drawn by the code
before this round ("the note sounds natural by the signs drawn and the
reading has it flat; it is written as drawn"): the server's version was read
before `drawn_whole`, so reading it again is the repair, as for its lost
heads in round 3. As the server reads, before and after: 601 measures, no
bar differs, 4 open doubts each; with both engines the same, 58 open each
(round 4's figure). The second part has one
accidental fault, a C sharp tied from bar 553 into a C natural in 554: the
drawing gives the tied note no sign of its own, so it reads natural there
and the bar "agrees". A tie that joins two pitches is not looked for; left,
and still silent. The second part's after-run could not be compared: its
cached first reading of page 9 had been cut short when the disk filled
(below), and with it read again the workdir took the second engine alone
(547 measures, before and after alike, no bar differing). On the ten other
pages of the cut-short run nothing of this round was written or said.

**How the round went wrong, for the next one.**

- *A measuring script imports `tools/roundtrip.py`, which puts the `src`
  beside it first on the path*: the first "after" runs, made with a copy of
  the new `src` on `PYTHONPATH` and the old `tools/`, ran the old code. They
  are kept as a check that a re-run is exact (30 pieces, the same bar for
  bar). Measure a snapshot with its own `tools/`.
- *The disk filled* (another task's 4.6 GB log, deleted). While it was full
  `tesseract` calls hung at 0% CPU and never returned, one cached reading was
  written cut short, and one unseen piece's "before" came out different
  (u-snarep-01 with both engines; run again, it is the "after" exactly). Look for
  `[Errno 28]` and for files that do not parse before believing a figure.

**Rejected or left.**

- *Writing the pitch where the file's key is not the key drawn*
  (vibraphone-01, the key changed at 28 that the page does not print). The
  drawing is sure of both, but `hold` refuses a bar under another key and
  that guard is not loosened here. Setting the key itself as drawn would be
  the next step; it was not tried.
- *A tie between two pitches* (the second part's 554): not looked for.
- glockenspiel-03's bars 7 (a clef the drawing is not sure of) and 31 (a key
  signature it could not read), and xylophone-02's bar 24.


## A sixth reading round: pages of rests from a notation program (2026-12-08)

The owner sent five parts no rule had seen ("the owner's new parts", here new
parts A-E: A a timpani part, B and C two percussion parts of the same piece,
all three drawn by one notation program and printed to PDF by a browser; D a
percussion part and E a timpani part of a piece by another publisher, drawn
by another program and printed the same way). All five PDFs are drawn, no
picture over any page. The owner's goal for the round: "the goal is permanent
ingest improvement, not per part fixes"; a fix may help one part only if it is
a rule for a kind of mistake other parts will meet.

**How it was measured.** As rounds 4 and 5: the 45 tuning pieces
(`dev45-rr5`) and the 38 unseen ones (`h4-new3`), clean, read as the server
reads (`--alone`) and with both engines, on copies of their caches; and the
owner's parts read locally from their original PDFs the way the worker reads
them (`read_with_two_engines`, three readings, the file name as `name`).
Each "before" is the code at the start of the round run again.

**What is wrong on the new parts, by class.** Read as the server reads,
before the round. Parts D and E read well (E: 601 measures, every printed
line-head number on a line head of the reading, the drawing agrees with 587
bars and could not hold 14). The faults are on A and B:

| class | where | said by a doubt |
|---|---|---|
| a line of the drawing with no barlines, so nothing on it is held against the drawing | B 11 of 46 lines, A 5 of 53; every one holds a multi-bar rest | no |
| a page whose multi-bar rests were each read as one bar and whose line breaks the first engine did not write | B page 2: 8 rests, about 30 bars missing, every later bar number wrong | yes (bar counts, 23 time signatures) |
| bars of whole rest dropped at the end of a line | A 167-168 and three more on pages 4-5 | yes, "nothing was put in" |
| one cross head for half and quarter notes, so the character has no name and the bar is not held | A 15 bars (1-4, 8-11, 15-23, 161-164, 271-275) | yes (bar length) |
| a wavy line (glissando, an aleatoric box) with no name | A 259-262, B 15 bars | correctly unchecked |

**Lines with no barlines** (`ruled.barlines`). A barline and a stem can be
equally tall, so where the uprights on a staff are of two thicknesses the
stems' one is left out, and the stems' thickness was taken from every
upright off that staff. On a page of rests nearly all of those are the other
staves' barlines (B page 2: 0.554 pt, 79 of 130 uprights), the barlines were
taken for stems, and on a line with a multi-bar rest only the strokes that
end its thick line were left; those are thrown out too, so the line had no
bar at all. The other staves' barlines (an upright from a staff's top line
to its bottom one) are no longer counted as stems. Drawing lines found on B
35 -> 46, checked against the printed numbers 27 -> 44; on A 48 -> 53 and
43 -> 50. On the other six owner parts, lines and bars found are the same
before and after.

**A rest drawn off its pen** (`vector.glyph_classes`). The program's whole
bar rest stands 7 px over its pen (a 55 px font), so its pen was in no box
of the detector and the character had no class; `drawn_bars` then could not
tell that a bar the first engine dropped at the end of a line holds only a
rest ("what stands in it is not known"), and put nothing in. A character
whose pen stands in no box anywhere now takes the class of a rest's box over
its middle within a quarter of the font's height of its pen, the look
`confirm._over` already has for the same reason. Only rest boxes.

**What the two changes did.** Bars better / same / worse by notes right per
key bar (`percussion_compare --bars`), clean:

| set | mode | notes right before -> after | better | same | worse |
|---|---|---|---|---|---|
| 45 tuning pieces | as the server reads | 17,764 -> 17,765 of 18,576 | 1 | 2,507 | 0 |
| 45 tuning pieces | both engines | 17,799 -> 17,799 of 18,576 | 0 | 2,508 | 0 |
| 38 unseen pieces | as the server reads | 16,374 -> 16,374 of 17,067 | 0 | 2,351 | 0 |
| 38 unseen pieces | both engines | 16,414 -> 16,414 of 17,067 | 0 | 2,351 | 0 |

(kit-04 fails in the benchmark's own engraving, before and after alike.) The
engraved pieces are LilyPond's and MuseScore's pages, where a barline and a
stem are never the same height and rests stand on their pens, so neither
change was expected to move them. The one better bar (a marimba piece, bar
9, 3 -> 4 of 4 notes) was not traced to one of the two.

The owner's parts, read as the server reads, from their PDFs:

| part | measures | bars of the drawing that agree | printed line heads on a line head of the reading | open doubts |
|---|---|---|---|---|
| new part A | 401 -> 404 | 298 -> 366 | 22 -> 36 of 53 | 62 -> 56 |
| new part B | 366 -> 366 | 203 -> 263 | (page 2, below) | 95 -> 79 |
| new part C | 399 -> 405 | 266 -> 295 | 7 -> 27 of 62 | 102 -> 83 |
| new part D | 601, the same file | 534, same | 68 of 68, same | 48 -> 48 |
| new part E | 601, the same file | 587, same | all, same | 13 -> 13 |
| the three older parts | same files, bar for bar | | | |

Part C was used for neither class, and is the evidence that they are not
one part's fixes: it is the same notation program's, and its six bars put in
are all bars of whole rest the first engine dropped at the end of a line (a
`missing-bars` doubt each before: 12 -> 6), the first of them on line 1, so
every line head from bar 7 to 142 is now at its printed number. On part B,
15 bars differ in content after: the drawing now writes the bars it can hold
(whole rests typed, a quintuplet, two flats the reading had wrong at 160 and
197, time signatures as printed). None of this was proofread against the page
bar by bar; the counts above are what the drawing and the printed numbers say.

**Left as found, and why.**

- *B page 2*, the largest fault (about 30 bars short): the first engine wrote
  no line breaks for the page and two bars fewer than its own detections
  count, so `confirm._given` cannot pair the page's lines with the file's,
  and the drawing, which now reads the page whole, has nothing to write into.
  The next step is line breaks from the drawing for a page the first engine
  wrote none on. Not attempted: it is one page of one part so far.
- *One cross head for two values*: the value is not in the character, so a
  class cannot be learnt for it; `confirm.lay` would need to try a head of
  either value and let the metre decide. 15 bars of part A, each already a
  bar-length doubt.
- *The both-engine readings of the owner's parts* were begun and not
  compared: while the machine was short of memory (below) Audiveris wrote
  nothing on a different set of pages in each run, so the two could not be
  set side by side. The engraved sets are the both-engine measurement.
- *The machine ran out of commit and disk*: Copisteria's processes grew the
  paging file until C: had 0.24 GB free, and every `tesseract` call then sat
  at 0% CPU, holding its reading with it; readings that did finish wrote
  `[Errno 28]` into their sidecar `warnings`, and three of them had to be run
  again. Benchmark runs now set `TMP`/`TEMP` to another disk and run at most
  eight at once; grep a run's sidecars for `Errno` before trusting its totals.

Nothing from the round was kept as a set to reuse: the copies of the caches
were deleted.

## The owner's backup as a measuring set (2026-12-08)

The owner's rule for this work: "the goal is permanent ingest improvement,
not per part fixes." So a set from the owner's own library, with a part of
it held out, to find classes of fault on one side and to check on the other
that a fix made for them generalises.

**What the set is.** The owner's MobileSheets backup of 2026-12-07: 164
songs, each a PDF, 1,701 pages in all. Most of those pages are other
players' parts: a song is often a page or two of a book of every part
(`SongFile.page_order`). A piece here is a song as MobileSheets shows it,
its pages cut out of the PDF with PyMuPDF (`insert_pdf`, so the drawing is
kept): **164 pieces, 456 pages**, `bk-001` to `bk-164`. Copyright and
private: the PDFs, readings and caches are in `D:\sheeets-work\backup-set\`
(never committed); the map from id to title is only in the private
`fleet/backup-set.md`. Almost all is percussion (parts named percussion,
timpani, mallets, drum kit), with a few choir parts, conductor's pages and
one text document. 74 pieces carry the owner's markings in MobileSheets;
they are not in the PDF and do not matter here.

**Classes** (`tools/backup_set.py`, `page_class`, every page, not page 1
alone), from what PyMuPDF counts on a page: drawing paths
(`get_cdrawings`), characters (`get_texttrace`) and the largest picture's
share of the page (`get_image_info`):

| class | rule | pieces | pages |
|---|---|---|---|
| drawn | 150 paths or more, no picture over half the page | 82 | 305 |
| font-drawn | fewer paths, 150 characters or more (heads, stems and beams in a music font) | 9 | 12 |
| scan | a picture over half the page, little drawn on it | 73 | 139 |
| mixed | pages of two classes, or music drawn over a picture | 0 | 0 |

"Drawn" pages are notation programs' PDFs; most draw the heads with a music
font and the lines as paths (Finale's Maestro, Sibelius's Opus, and others).
The 8 that the first look called "drawn with images too" carry a small
picture (a logo) and are drawn here. No piece mixes classes.

**The split** (`split`, seed 20261208): by work, so every part of one work,
and every song cut from one book, is on one side; stratified by class and
instrument family, the works of each stratum shuffled and dealt in turn with
the count carried across strata so that small strata still come to a third.
Works the reading has been tuned on (the owner's two parts of rounds 1-5,
their sister parts, and the fleet's pieces that are in the library: nine
works, 17 pieces) are always on the finding side.

| side | pieces | pages | works | drawn / font-drawn / scan |
|---|---|---|---|---|
| finding | 113 | 360 | 68 | 51 / 6 / 56 |
| held out | 51 | 96 | 30 | 31 / 3 / 17 |

The held-out side is a third of the pieces and a quarter of the pages (the
seen works are long). `manifest.json` in the set folder has every piece's
side, class, family, page counts and the counts each class came from.
Held-out readings are looked at as totals only.

**How it is read.** As the server reads (`server/worker.py`): `sheeets
transcribe` with no `--thorough`, three preparations, Copisteria twice
(its second reading with the small detector), Audiveris only where
Copisteria reads nothing; no preview. Copisteria on the RTX 3080
(`SHEEETS_COPISTERIA=copisteria-gpu`) for the whole set, never the CPU.
Each piece in its own process, one page at a time (`--jobs 1`), one piece at
a time, smallest first; work folders kept (`work\bk-NNN`, with `--reuse`
a later round reads nothing again that it has not changed).

**How it is scored** (`backup_set.py score`): every measure of the reading
held against the PDF's own drawing exactly as
`two_engines.held_against_drawing` does it (`confirm.check`): agrees,
differs, or could not be checked (with `confirm`'s reason). A measure no
printed bar is given to (the page and the file could not be lined up) is
counted apart as "not lined up", with what the drawing's staff finder saw
on that page. Notes: the heads drawn in the bars read off the drawing, and
of them those in bars that agree.

**Reading time.** Copisteria on the card takes 13 s a page alone; a whole
piece as the server reads it took 53 s a page on average over the first 44
pieces (68 pages, 3,574 s), 22 to 140 s a one-page piece, with the
processor at 85-96 % from round 6's runs alongside. Two pieces at once were
slower than one after the other (121-142 s against 34-67 s a piece): the
card sat idle and the processor was the limit. The machine had first to be
given memory: 96 workers of a session of 3 December, their parent gone, held
51 GB of commit, C: was full so the paging file could not grow, and
Copisteria on the card stopped with "WinError 1455, the paging file is too
small" or a CUDA "out of memory" with 8 GB of the card free. The page then
went to Audiveris alone, another reading than the set's; such runs were
thrown away. `backup_set.py read` now waits for 12 GB of commit before each
piece and discards and repeats a run whose log shows the machine failed it.

**Baseline, finding side, drawn and font-drawn, as far as read**
(`scores\baseline-partial-finding.json`; 44 of the 57 pieces, 68 of 249
pages: the pieces are read smallest first, so the 13 left are the long ones,
181 pages, among them one of 90):

| | measures |
|---|---|
| agrees with the drawing | 1,971 (42 %) |
| differs | 31 |
| could not be checked | 356 |
| not lined up (no printed bar given to it) | 2,302 (49 %) |
| in all | 4,660 |

Heads drawn in the bars read off the drawing: 5,842, of which 5,503 in bars
that agree. Open doubts: 1,065 (388 `second-reading-differs`, 214
`notehead-differs`, 71 `missing-bars`, 69 `repeat-sign-unread`, 57
`bar-count`). Only 14 of the 68 drawn pages were lined up whole.

So on the owner's own library **half of every drawn piece is never held
against its drawing**, and everything that goes by the drawing's bars (the
bars written as drawn, the signs, the ties, the rest counts held against the
drawing, the check itself) is off on that half. The engraved sets of rounds
1-5 never showed this: they are LilyPond's and Verovio's pages, and almost
every one lined up.

**Fault classes, finding side, ranked by measures** (each page not lined up
counted once, under the first cause that applies, in the order of the
table's notes; ids are pieces, `pN` the piece's page):

| # | class | measures | pages | pieces | examples |
|---|---|---|---|---|---|
| 1 | a staff carrying a multi-bar rest has no barline found | 887 | 11 | 9 | bk-021 p1, bk-043 p1, bk-061 p1-2, bk-002, bk-060, bk-101, bk-104 p2 |
| 2 | a five-line staff taken as five one-line staves | 542 | 10 | 9 | bk-011 p1, bk-001, bk-003, bk-058, bk-064 p1-2, bk-065, bk-152 |
| 3 | a multi-bar rest's count not read in the drawing (no digits learnt) | 389 | 12 | 12 | bk-023 p1, bk-039, bk-082, bk-088 p3, bk-089-093 |
| 4 | a page of one-line staves only: no staff found | 191 | 5 | 4 | bk-062 p1, bk-119, bk-152 p2, bk-154 p1-2 |
| 5 | bars differ for another reason (counts read, totals not equal) | 186 | 12 | 7 | bk-019 p1-2, bk-032, bk-054, bk-056 p1-3 |
| 6 | the music drawn as outlines, no characters at all: nothing read | 58 | 1 | 1 | bk-040 |
| 7 | a short extra staff (an ossia or cue line) counted as a line | 16 | 2 | 2 | bk-030 p1, bk-102 p2 |

1. *The rest's end ticks taken for barlines* (`ruled.barlines`). A
   multi-bar rest's bar ends in two short upright ticks, as tall as a staff
   and thinner than the barlines (0.39 pt against 0.60 on bk-021). The
   stem test in `barlines` sees the page's commonest upright width (0.60:
   the other staves' barlines and the stems) and, because this staff "has
   another thin one", keeps only the thin ones, the ticks; the next filter
   then drops the ticks for standing at the ends of the thick bar. The staff
   is left with no barline and `ruled.read` drops the line, so the whole
   page's bars and the file's no longer agree. Every staff with a rest on
   bk-021 lost all its barlines (8 tall uprights each, 0 kept).
2. *The thick bar splits the staff's rows* (`ruled.staves`). Finale draws
   a multi-bar rest's bar as a stroke 2.88 pt wide whose centre is 0.24 pt
   below the middle line. Rows are joined only within 0.15 pt, so the
   middle line becomes two rows, no five rows are evenly spaced, and each of
   the five lines is then taken as a one-line staff (bk-011: 21 staves found
   on a page of 9).
3. *No digits learnt* (`ruled.digits`). On 23 of the 44 pieces the drawing
   knows three digits or fewer (none on bk-023, Sibelius's Opus font, and
   bk-040); a rest's number is then not read (`Bar.count` None) and no line
   holding a multi-bar rest can be lined up.
4. *No five-line staff on the page.* `ruled.staves` adds one-line staves
   only beside a five-line one (`if not out: return []`); a part on one line
   throughout (a clap stack, a tambourine) gets none.

Classes 1 to 3 are all the multi-bar rest, and between them 1,818 of the
2,302 measures not lined up. They are in the drawing's reading
(`ruled.py`), not in the engine.

Within the bars that were lined up, **could not be checked** (356):

| reason | bars |
|---|---|
| the clef is not certain | 138 |
| a character that has no name | 92 |
| a sign that changes what is played | 33 |
| the line is played an octave from where it is written | 24 |
| an accidental under a percussion clef | 24 |
| the key signature is not certain | 21 |
| others (voices not told apart, a tied note no sign explains, ...) | 24 |

A character with no name stops its bar and makes the clef unknown for the
rest of the line (`confirm.read_bar`), so the first two rows are mostly one
fault (bk-089: 20 bars of "clef not certain" after 3 unnamed characters).
The 24 "octave" bars are bk-030's vibraphone pedal marks: Copisteria's
detector boxes "Ped.__|" as `octave_8b` and `confirm._ottava` then takes
every line with one for an 8vb line.

**Differs** (31 bars, the reading's faults where the drawing could judge):
rests in the bar 18 (bk-019 bars 55-63, 128: the reading's voice 1 holds a
visible half rest and a hidden one where the page draws one; bk-060 bars
105, 129), heads in the bar 9 (bk-060 bars 109, 114, 138 a head short;
bk-103 bars 11, 17; bk-003 bars 30-31 heads too many), a bar's rest for a
half rest 3 (bk-019 88, bk-032 43, bk-060 140), a value 1 (bk-032 42).

**Scans, robustness only** (`backup_set.py robust`,
`scores\baseline-partial-robust-finding.json`; 14 of the 15 sampled finding
scans, 25 pages, read the same way, 35-199 s a piece): no reading crashed,
no page failed. The printed bar numbers want 148 bars more than the readings
hold (`bar-count`, 17 doubts in 7 pieces; bk-077 64 bars short, one system
59 of it; bk-015 39; bk-041 28), and Copisteria's own barlines show more
bars than its file in 10 pieces (`missing-bars`, 16 doubts). Open doubts:
966, 39 a page, from 8 to 122 a page (bk-028: 243 on 2 pages); by kind
`second-reading-differs` 426, `repeat-sign-unread` 136, `notehead-differs`
81, `bar-length` 56, `detections-differ` 42, `printed-signature` 39,
`two-bar-repeat` 27. bk-020 (6 pages) was still being read.

**Duplicates.** bk-089 and bk-091 have the same page content (two songs on
one page); bk-090 reads the same. bk-017 and bk-046 likewise, held out.
Each pair is one work and on one side; the figures count both.

**Not yet read when this was written** (21:10, the reading still running
detached, `D:\sheeets-work\backup-set\scripts\chain.ps1`, logs
`read-finding.log`, `read-scans.log`, `read-heldout.log`): the 13 long
finding pieces (181 pages, about 2.3 hours at the rate above), then the
held-out drawn pieces (34, 68 pages, about an hour). The scan sample (15
finding scans, 31 pages: bk-005, 015, 020, 022, 028, 029, 035, 041, 072,
077, 086, 107, 117, 139, 146) was read alongside; the chain skips what is
already read. To finish the figures:

    python -I tools/backup_set.py score  --set D:/sheeets-work/backup-set --side finding
    python -I tools/backup_set.py score  --set D:/sheeets-work/backup-set --side held-out
    python -I tools/backup_set.py robust --set D:/sheeets-work/backup-set --side finding --classes scan \
        --only bk-005,bk-015,bk-020,bk-022,bk-028,bk-029,bk-035,bk-041,bk-072,bk-077,bk-086,bk-107,bk-117,bk-139,bk-146

`score` on the held-out side prints totals only. A round that changes the
reading keeps the work folders (`--reuse`) and writes its readings to a copy
of `read\`, never over the baseline's.

**For round 7.** The largest class by far is the multi-bar rest in the
drawing's reading: fix classes 1-3 in `ruled.py` (the thin ticks at a rest's
ends are not the barlines; a thick stroke on the middle line is not a row of
the staff; digits of a font learnt from the time signatures and bar numbers
the page draws), measure on this set's finding side by the measures lined
up, the agreeing bars and the notes in them, and only then on the held-out
side, where nothing has been looked at but totals. Then the unnamed
character that stops the rest of its line, and "Ped." taken for 8vb.

## The reading campaign, round 0: tools and baselines (2026-12-08)

The plan is `docs/superpowers/plans/2026-12-09-reading-campaign.md`; its
private appendix and the ledger of every decision taken while running it are
outside the repository (`fleet/reading-campaign-private.md`,
`D:\sheeets-work\campaign\ledger.md`). Round 0 changes no reading code.

**Tools.**

- `tools/campaign.py`: `run NAME -- COMMAND` starts a reading detached and
  remembers it; `pause` (or `PAUSE.cmd` in the campaign folder) stops every
  local reading, the backup-set chain too, and throws away what a piece cut
  off mid-read wrote: its outputs, and in its work folder the files written
  since it began (a first reading loses the whole folder), so a cached page
  half written is never reused and the cached pages of a re-read are kept;
  `resume` starts the same commands again (finished pieces are skipped);
  `status` gives free commit, C: and D:, the paging file, orphan
  `multiprocessing` workers and Audiveris JVMs, `tesseract` hung at 0 % CPU
  (54 were already hung from round 6 and only a reboot frees them, so only
  new ones are an alarm), `hs_err` files, sidecars with `Errno`, logs with a
  `STARVED` marker, quiet logs, the GPU and the server driver. `pause` leaves
  the server driver alone; `server-stop` stops it.
- `tools/campaign_server.py`: the night pass on the test server. It matches
  the server's pieces to the backup set's ids by title (the owner's library
  was imported as 164 pieces with no reading; the owner's own eight uploads
  are older and are never read by the pass), keeps every imported piece
  opening on the original (`surface: scan`, read, merged and written back
  whole, the settings before saved first), and submits one-engine rescans,
  two at a time, stopping while any job it did not make is queued or running
  and at 07:30.
- `tools/backup_set.py`: `read --into read-<tag>` (a baseline is never
  overwritten), a record of each piece in flight for `pause`, `TMP` on D:, a
  disk gate of 8 GB on C:, `--names` (the upload's file name as `name`, as
  the worker passes it); `score --read` and `--scorer <snapshot>` (the frozen
  scorer, `D:\sheeets-work\campaign\scorer-r0`, so a change to the drawing's
  reader cannot grade itself), every measure's verdict kept in the score
  file, printed line-head numbers on the reading's line heads, and the last
  bar the drawing numbers (only where the last numbered line's rest counts
  are all read); `compare` lists every measure that agreed and no longer
  does; `halves` splits the held-out side into halves A and B (by work,
  stratified by class, seed 20261209; A 15 works and 29 pieces, B 15 works
  and 22 pieces). A held-out set is printed as totals only.
- `tools/campaign_eng.py`: an engraved set in chunks, in processes, each mode
  in its own copy of the cache (`--two --alone` and `--two` write the same
  file names). `tools/percussion_pick.py` takes `--exclude` and `--out`: with
  the 144 scores of the earlier sets left out, PDMX's single-part percussion
  of 16-120 bars has 9 pieces in three families, so the fresh-final set (29
  pieces: snare, kit and marimba 8 each, bass drum 3, tambourine and tubular
  bells 1) takes 8-300 bars. It is engraved and read overnight and nobody
  scores it before phase 3.

**Measured on the way.** A cached re-read of a backup piece with `--reuse`
(no engine runs) took 36 s a page, three at a time, so about 12 s a page of
wall time: a round's re-read of the finding side's drawn pages is minutes.
On the server, a one-engine rescan took about 1 minute a page on fridge's
GPU worker and about 3 on pancake's CPU worker.

**Baseline, the finding side's drawn pieces read before round 6 was in the
code, read again from cache with round 6** (52 of the 57 pieces, the five the
backup chain had not finished left for later; the same figures under the
frozen scorer and HEAD's, as they must be):

| | before round 6 (42b41b1) | round 0 (round 6 in) |
|---|---|---|
| measures | 7,778 | 7,673 |
| agree with the drawing | 4,453 | 4,605 |
| differ | 87 | 38 |
| could not be checked | 586 | 622 |
| not lined up | 2,652 | 2,408 |
| heads in agreeing bars | 11,435 of 12,086 | 11,626 of 12,181 |
| printed line heads on a line head of the reading | 406 of 754 | 458 of 754 |
| open doubts | 1,706 | 1,667 |

88 measures that agreed before round 6 no longer do (58 now unchecked, 24
not lined up); none differs. On round 0 the measures not lined up are, by
the page's first cause: more staves found than the file has lines 951 (24
pages), bars differ 733 (29), staves without barlines 379 (7); 17 pages of 14
pieces carry a multi-bar rest's staff with no barline (883 measures), 10
pages of 9 pieces a staff taken as one-line staves (504), 25 pages of 22
pieces a rest count the drawing could not read (1,046). Of the bars that
could not be checked: clef not certain 190, a character with no name 182, a
sign that changes what is played 81, an accidental under a percussion clef 26.

**The engraved sets** read again from copies of their caches, all four runs
exactly round 6's "after", so the copies and the snapshot are right: tuning
17,765 (as the server reads) and 17,799 (both engines) of 18,576 notes, bars
exact by place 2,168 and 2,200 of 2,508; unseen 16,374 and 16,414 of 17,067,
1,790 and 1,806 of 2,351 (kit-04 and u-snare-07 fail in the benchmark's own
engraving, as before). (`percussion.py`'s own
total counts notes another way, 17,546 of 18,357; the figures quoted in
rounds 4-6 are `percussion_compare.py`'s.)

**Server against local.** The first 28 drawn pieces read on the server match
the local reading in measures and notes on 25; each server reading has one
more open doubt, a `front-matter` doubt, because the worker passes the
upload's file name where the local read passes the set's id. Three pieces,
all read on fridge, differ by more than 2 % of their measures (68 / 71, 32 /
38, 59 / 61): not yet looked into.

## The reading campaign, round 7: the multi-bar rest in the drawing's reading (2026-12-08)

Round 0 put 1,818 of the 2,302 measures that the owner's backup never held
against its drawing on the multi-bar rest, in `ruled.py`, for three reasons;
round 6 had already fixed part of the first. Five changes, all in `ruled.py`,
none keyed to a piece, a font name or a page:

1. **A rest's end strokes are set aside before the stem test**
   (`barlines`). They are thinner than the barlines (0.39 pt against 0.60 on
   a Finale part) and as tall as a one-line barline; where the barlines were
   as thick as most stems, they were taken for "another, thinner upright"
   and the barlines were left out as stems, then the strokes themselves at
   the rest's ends: no barline on the line. They are now dropped first, as
   they were dropped after. Before: 17 pages of 14 pieces (44 staves) had a
   staff with a rest and no barline; after: none.
2. **A level stroke thicker than 1.2 pt is no staff row** (`_level`, the
   limit the filled boxes there already had). Finale draws the rest's bar as
   one stroke 2.88 pt thick, 0.24 pt under the middle line; as its own row
   it split the staff's five rows and each line became a one-line staff.
   Before: 10 pages of 9 pieces; after: none.
3. **A music font none of whose digits a time signature showed is asked by
   the sum** (`_by_the_sum`, `_music_fonts`): the counts the printed numbers
   prove now vote for the characters of any font the detector calls notes or
   rests in, not only for fonts some digit was already known in. A page of
   rests shows few time signatures.
4. **A font's digits keep codes of their own in three layouts**
   (`_own_codes`): text "0"-"9" (as before), a symbol font's bytes from
   U+F000 (Sibelius's Opus printed from a browser: U+F030-F039) and SMuFL's
   time signature digits U+E080-E089 (Finale's Maestro). One digit learned
   in such a font names the other nine; and one proved count is enough
   where the character's code is that digit's (a part whose only proved
   count was a 7, at U+F037). A renumbered font (codes of its own numbering)
   still needs two sightings and gets nothing from the code.
5. **A page of one-line staves only has staves** (`_one_line_staves`). With
   no five lines to measure, the space is half the reach of the tallest
   upright crossing each long line as far above it as below (Finale: 9.3 pt
   each way, the rest's end strokes 4.5 pt, the music font 18.5 pt, so 4.6 pt
   a space); a long line no such barline crosses is not a staff.

Why they should hold elsewhere: the end strokes and the thick stroke are how
two notation programs draw every multi-bar rest; the three digit layouts are
standards (a symbol font's encoding in a PDF, SMuFL), not one part's font;
the one-line rule needs a barline on the line and leaves a page without one
as it was.

**Measured.** The 52 finding pieces of round 0, read again from their cached
engine pages with round 7's code (`read-r7b`, snapshot 5584c1c), scored by
round 7's scorer and by the frozen one (`campaign\scorer-r0`):

| | round 0 | round 7, its own scorer | round 7, frozen scorer |
|---|---|---|---|
| measures | 7,673 | 7,720 | 7,720 |
| agree with the drawing | 4,605 | 5,857 | 4,656 |
| differ | 38 | 36 | 51 |
| could not be checked | 622 | 800 | 615 |
| not lined up | 2,408 | 1,027 | 2,398 |
| heads in agreeing bars | 11,626 of 12,181 | 13,394 of 13,767 | 11,904 of 12,435 |
| printed line heads on a line head of the reading | 458 of 754 | 519 of 819 | 474 of 754 |
| open doubts | 1,667 | 1,539 | 1,539 |

Drawn pages lined up whole: 46 -> 66. Pages with a bar whose count the
drawing could not read: 25 (1,046 measures) -> 9 (141). The frozen scorer
cannot see most of the gain, since it is the code that could not read those
lines; what it does see is the reading itself changing, and there 51 more
measures agree and the printed line heads on the reading's line heads go
458 -> 474 of the same 754.

**No measure that agreed now differs**, under either scorer (`compare`, by
bar number). By bar number 14 (own) and 23 (frozen) agreeing measures are
now unchecked or not lined up, but that comparison is skewed where bars were
put in: on bk-044 four bars came in on page 2, so "bar 125" before and after
are different printed bars. Matched by page and place on the page instead
(a page whose measure count changed matched from both ends, both required),
none of round 0's agreeing measures went to differs or not lined up under
round 7's scorer, and 7 are agree-or-unchecked by which end. Under the
frozen scorer 29 are ambiguous that way, on four pieces whose page counts
changed by 3 to 12.

**Measures against the last bar printed.** Moved nearer on every piece where
it is known: bk-021 68 -> 60 (60), bk-064 62 -> 68 (68), bk-153 38 -> 41
(41), bk-058 67 -> 71 (71), bk-062 71 -> 74 (74), bk-154 97 -> 100 (100),
bk-157 61 -> 62 (62), bk-122 65 -> 86 (88), bk-112 181 -> 199 (201), bk-152
137 -> 140 (147). The frozen scorer says three moved away (bk-064 to 64,
bk-153 to 37, bk-152 to 112): it reads the last bar off the last line it can
read, and those last lines carry a thick rest it cannot. Looked at on the
page: bk-064 ends 64, a rest of 3, 68; bk-153 37, a rest of 3, two bars, 41.

**Printed line heads on the reading's line heads**, per piece: more on 14
pieces of 13 works under the round's scorer (bk-154 0 -> 12, bk-157 0 -> 10,
bk-062 0 -> 7, bk-002 and bk-064 6 -> 12, ...), more on 6 pieces of 5 works
under the frozen one; fewer on one, bk-044, 1 -> 0 under both. There the
first engine wrote no line breaks on page 1, so from page 2 on the reading
counts two bars short; its one head that landed (101) did so because a rest
of 4 on the line before was one bar. Now that rest is four, every head on
pages 2-4 is uniformly two short. Round 8's class.

The 11 bars that went from not lined up to differs are the reading's own
faults where the drawing can now judge: a half rest the reading has as a
bar's rest (bk-089 40 and 42, bk-090 40, the class already seen on bk-019,
bk-032, bk-060), heads too few or too many (bk-044 74 and 101, bk-154 95,
bk-112 196-197), an accidental (bk-157 20).

**Looked at** (each printed bar cropped from the page beside the reading's
measures, eleven bars of seven pieces, all newly lined up): bk-021 a rest of
3 and bar 11 (C5 and D5 halves); bk-011 the rests of 7 (after a 4/4, bar 10)
and 3 (bar 17); bk-121 the rests of 16 (bar 50) and 8 (bar 66); bk-062 (one-
line staves) the rest of 7 at bar 27 and bar 37 (rest, note, rest, note on
the line); bk-060 the rest of 7 at bar 30; bk-154 the rest of 8 at bar 17;
bk-002 the rest of 12 at bar 37. Every one is the page's bar and count. In
two the reading's number is still not the page's: bk-121 calls bar 50 "39"
(its first two lines hold rests of 8, 11, 12 and 11 and the reading ran one
rest into one bar there, so those lines do not line up), and bk-060 calls
bar 30 "29" (a bar missing earlier; the piece is 142 of 149).

**The owner's eight parts** (`D:\sheeets-work\owner-set`, read again from
their cached pages with round 7's code): every reading byte for byte the
same as round 0's, so every figure the same (3,607 of 3,989 measures agree,
172 not lined up, 387 of 470 printed line heads on the reading's). Round 6
had already given their rest lines barlines, and the digits of both fonts
were known from their time signatures. What is left on new parts B and C
(62 and 60 measures not lined up on one page each) is the first engine
writing no line breaks on a page, round 8's class, not the drawing's reading:
the plan's "line heads up on B and C" was not this round's to win.

**Engraved sets** (copies of round 0's caches, `D:\sheeets-work\eng\r7`,
`percussion_compare --bars` against round 0's):

| set | mode | notes right before -> after | better | same | worse |
|---|---|---|---|---|---|
| 45 tuning pieces | as the server reads | 17,765 -> 17,765 of 18,576 | 0 | 2,508 | 0 |
| 45 tuning pieces | both engines | 17,799 -> 17,799 of 18,576 | 0 | 2,508 | 0 |
| 38 unseen pieces | as the server reads | 16,374 -> 16,374 of 17,067 | 0 | 2,351 | 0 |
| 38 unseen pieces | both engines | 16,414 -> 16,414 of 17,067 | 0 | 2,351 | 0 |

(kit-04 and u-snare-07 fail in the benchmark's own engraving, as before; no
sidecar of any run in this round has `Errno`, no log a `STARVED` marker.)

LilyPond's and MuseScore's pages draw no multi-bar rest this way and their
digits were known, so no change was expected there.

The round 0 tool `campaign.py pause --only NAME` wrote the campaign's global
`PAUSE` file, which every other reading loop stops at; it was found by using
it (round 7's first re-read, superseded, was stopped with it) and deleted by
hand within half a minute, before any loop reached its next piece. `--only`
now leaves no such file.

**Left.** Not lined up after the round: 1,027 measures, by the page's first
cause "more staves found than the file has lines" 500 (17 pages; most are
pages where the first engine wrote no line breaks, round 8's class, and
bk-082, a piece of two staves to a system read as one), "bars differ" 436
(30 pages; counts read and the totals still unequal, as bk-121's first two
lines), bk-040 drawn as outlines 58. Of the bars that could not be checked,
"a character that has no name" 182 -> 257 and "the clef is not certain" 190
-> 255 grew with the bars now lined up: round 9's class.

## The reading campaign, round 8: line breaks from the drawing (2026-12-09)

Round 7 left 500 measures of the finding side not lined up under "more
staves found than the file has lines", most of them pages where Copisteria
wrote no line breaks at all: `mark_systems` writes them only where its own
lines (or its barlines) count exactly the measures it wrote, and a page with
none could not be given to the drawing, neither by `drawn_bars.place` (one
file line, so only the drawn line most of the page's tokens stood on was
tried, and it failed) nor by `confirm._given`. A rest of several bars read
as one then stayed one bar. Triage over the finding side's drawn pieces and
the owner's parts: pages whose file holds one line where the drawing holds
several are bk-004 p5, bk-044 p1 and p4, bk-055 p2 and X2 p2 (and its copy
in the backup), four works; bk-119 p1 (a page read as one bar) is another
fault.

Two changes:

1. **Each bar goes to the drawn line it stands on** (`drawn_bars._by_where`,
   `_break_lines`). On a page the file holds as one line, every bar of the
   file is given to the drawn line its own heads and rests stand on in the
   first engine's reading (where it has none, its closing barline); the
   lines must run top to bottom or nothing is done. A bar nothing was seen
   in goes with its neighbours where both stand on one line, and between
   two lines only where exactly one way of dealing it out lets both lines be
   given their bars (`_give`); otherwise both lines are left out. A line
   break is written at the head of every line given its bars and after its
   last bar (a line given holds exactly its own bars), one resolved
   `written-as-printed` doubt a page; the existing cuts then write each
   rest's count and put in bars of rest, as on any other page. The closing
   barline was needed on bk-044 p1: two bars of whole rest nobody read lay
   between two lines and three ways of dealing them out all fitted, so both
   lines were refused; their barlines put them on the first.
2. **An empty box of Copisteria's reading is no bar of its file**
   (`lineup.candidates`). Copisteria writes two boxes of one staff under one
   bar column as one bar (`write.build`), so an empty box vanishes from its
   MusicXML. X2 p2: 67 bars read, 62 written, 5 of the 67 empty; with them
   stepped over the other 62 hold the file's notes in 15 of the 15 bars that
   have any, where before the page lined up with nothing (so neither the
   rest counts printed nor the drawing could reach it). Stepped over only
   where the surplus is exactly the empty boxes, and the heads' check of
   `partly` still has to pass; of the 303 pages of the finding side and the
   owner's parts, one other had empty boxes, and its file wrote them (48 and
   48), so it is not touched.

Why they should hold elsewhere: the missing breaks are Copisteria's own
habit (it writes none where its count fails, on any page), and the line a
bar's heads stand on is the page's geometry, not arithmetic; the empty box
is how its writer joins columns.
3. **A page's count of missing bars is settled where each is said in
   place** (`drawn_bars.settle`, `Written.named`). The first measurement put
   `bar-count` + `missing-bars` up on bk-044 and bk-055: the drawing now
   named each missing bar at its place and the page-wide doubts ("page 2
   system 7: 3 bars the original has", "about 2 bars of this page may be
   missing") stayed beside them. Where every line of a page was given its
   bars and every bar the file still lacks has its own doubt, the page-wide
   ones are resolved. It also settles doubts left stale on pages whose
   reading did not change: bk-032 page 1 has six system shortfalls (2, 4, 1,
   1, 1, 3) and exactly those twelve bars named in place; bk-043's four
   system shortfalls were rests already written in by their counts. Doubts
   only: the file is not touched.

**Measured.** The 52 finding pieces of round 7, read again from their
cached engine pages with round 8's code (`read-r8c`, snapshot c9ebd20;
`read-r8`, snapshot 9a3a458 without change 3, has byte-identical MusicXML),
scored by round 8's scorer and the frozen one:

| | round 7 | round 8, own scorer | round 7, frozen | round 8, frozen |
|---|---|---|---|---|
| measures | 7,720 | 7,762 | 7,720 | 7,762 |
| agree with the drawing | 5,857 | 6,049 | 4,656 | 4,802 |
| differ | 36 | 38 | 51 | 52 |
| could not be checked | 800 | 851 | 615 | 657 |
| not lined up | 1,027 | 824 | 2,398 | 2,251 |
| heads in agreeing bars | 13,394 of 13,767 | 13,817 of 14,204 | 11,904 of 12,435 | 12,029 of 12,567 |
| printed line heads on a line head of the reading | 519 of 819 | 534 of 819 | 474 of 754 | 489 of 754 |
| open doubts | 1,539 | 1,418 | 1,539 | 1,418 |

The readings changed on four pieces of four works: bk-044 (agree 58 ->
105, not lined up 117 -> 47, one bar of rest put in), bk-055 (148 -> 216,
108 -> 21, 9 bars put in, page 2 now ten lines for ten), bk-163 (the
backup's copy of X2: 263 -> 340, 70 -> 24, 32 bars put in) and bk-004 (line
breaks on page 5, no verdict changed: the piece numbers each movement from
1 and its lines do not line up by number). `bar-count` + `missing-bars`
161 -> 122, down on 11 pieces of 9 works, up on one (bk-044, 1 -> 2: bar 37,
the first bar of a line under a two-bar repeat sign, now named in place;
lines 1-3 of its page hold uprights the drawing takes for barlines, so they
are not given and the page-wide doubt stays). No piece's measure count moved
away from its last printed bar.

**No measure that agreed now differs.** Matched page by page (on each page
the bars the first engine wrote, a bar put in and a rest's later measures
left out, paired in order; all 115 pages had as many before and after): 0
measures that agreed under round 7 do anything else under round 8, by
either scorer. By bar number `compare` lists 71 (own) and 60 (frozen), all
on bk-044, bk-055 and bk-163, where bars were put in and the numbers moved.

**Engraved sets** (copies of round 7's caches, `D:\sheeets-work\eng\r8`):
0 better and 0 worse bars in all four runs; notes right 17,765 and 17,799 of
18,576 (tuning, as the server reads and both engines), 16,374 and 16,414 of
17,067 (unseen), as round 7. One reading changed byte-wise, kit-02 in both
modes: its file had no line breaks on a page, and now has the drawing's,
with a time signature written where drawn; its notes are the same. So the
class is on an engraved page too.

**The owner's eight parts** (`owner-set`, read again from their cached
pages; `read-r8c`): seven readings byte for byte round 7's; X2 changed.
X2: 366 -> 398 measures (410 printed), drawing agrees 263 -> 340, not lined
up 70 -> 24, open doubts 79 -> 50, printed line heads on the reading's 13 ->
21 of 45, and every printed head from 1 to 149 at its number (page 2's 67,
79, 88, 99, 108, 124, 138, 144, 149 were all wrong before). The other 12
bars are on pages 3 and 4, where Copisteria's own reading lacks them (line
175 of page 3: 2 bars read of 6 printed, three of them rests of 4, 3 and 2;
page 4 lines 2 and 5): its open `bar-count` doubts say so, and every head
from 187 on is 7, then 12, short. So the plan's "measures within 2 of the
printed count" is not met, and it is not this class. Over all eight: line
heads 387 -> 395 of 470, fewer on none; matched page by page, no measure
that agreed does anything else (both scorers). X3 is unchanged: its bar
short between 142 and 149 is two printed bars read as one (bar 146), named
there by an open doubt since round 6's code; its page-wide doubts about page
3 are now settled beside it (open doubts 83 -> 79). Y1's page caches were
lost to a pause during this round (below) and read again on the same card:
its reading came out byte for byte the same.

**Scans** (the 15-piece finding sample, read from cache with round 7's code
and round 8's, one run after the other): all 15 readings byte for byte the
same; crashes 0, pages failed 0, `missing-bars` 20, `bar-count` 29, open
doubts 1,057 over 31 pages, before and after. Neither change can reach a
scan's file (no drawing; and no scan page of the finding side has empty
boxes in its reading), which this confirms. No sidecar or log of any run of
the round has `Errno` or `STARVED`.

**Looked at** (each printed bar cropped from the page image the engine read,
beside the reading's measure as text): X2 page 2, bars 72 (a rest of 5),
79 (the line's head, a bar's rest, a break there now), 96 and 97 (3/16 and
3/8, a bar's rest each), 109 (4/4 and a rest of 9), 149 (the line's head,
4/4 and a rest of 7) and 158 (a rest of 2); bk-055 page 2, the rests of 7
(bar 82, after a double bar) and 5 (bar 91) and bars 141 and 142, which the
drawing now holds and wrote whole (9 and 10 heads; 142 the reading had
empty) -- each head and value as printed; bk-044 page 1, bars 35-37: 35 and
36 lie under one two-bar repeat sign, and 35, the bar put in, is written as
a bar with nothing in it under the marked sign, as `drawn_bars` does for
such bars (36 holds the bar Copisteria wrote out from the sign); 37 is an
empty bar under the next two-bar sign, not put in and named by an open
`missing-bars` doubt. All fourteen are the page's bar and count.

**Rejected on the way.** Breaking "after a line's last bar" at its last
index plus one: where an earlier step had written a rest of several bars as
that many measures, the break fell after the rest's first measure (a line
of one bar on bk-055); the break now goes before the next bar the reading
has. Lines from the heads and rests alone: on bk-044 two bars of whole rest
nobody read lay between two lines and three cuts all fitted, so both lines
were refused; the closing barline places them. Without change 3 the
round's own gate on missing-bars doubts failed (bk-044 1 -> 2, bk-055 19 ->
22) although no reading had got worse.

**Left.** X2's pages 3 and 4 (bars Copisteria's reading lacks, under rests
whose counts it did not see); bk-044 page 1 lines 1-3, where the drawing
finds more uprights than the printed numbers allow, so they are not given;
`confirm._given` pairing lines by printed number when the file's lines are
still fewer than the drawing's and an earlier page has moved its numbers
(bk-055 before change 1 completed its breaks); bk-082 (two staves read as
one), untouched. The pause tool (`campaign.py pause`) deletes what a cut-off
re-read wrote into its work folder, and a cached re-read rewrites every
cached page (`mark_systems`), so pausing one throws its page caches away and
the next read runs Copisteria again (here on the same card, with the same
result); and two reading runs over the same pieces at once share their work
folders, so a before-and-after pair of runs has to go one after the other.

## The reading campaign, round 9: characters with no single name (2026-12-09)

After round 8 the finding side's drawn pieces had 287 bars the drawing left
unchecked for "a character that has no name" and 265 for "the clef is not
certain" (round 8's own scorer). A character the drawing cannot name stops
its bar, and where it stands before the bar's first note or after its last,
`confirm.read_bar` took it for a possible clef or key signature and made the
clef unknown for the rest of the line. Triage (every such bar of the 30
pieces that had them, with the unnamed characters, where they stand and what
the detector boxed them as) found these, none keyed to one piece:

| what the character is | where |
|---|---|
| one head for two values: a cross head the detector calls half and black (OpusStd 0x4f), a circled cross it calls half and whole (Opus 0x59) | XT (18 bars), bk-055, bk-056, bk-101, bk-163, bk-164 |
| a roll's three strokes drawn as three characters, stacked on the stem, in a font that draws no heads (OpusSpecialStd 0xe6) | bk-023, bk-027, bk-043, bk-055, bk-056, bk-101, bk-103, bk-164 |
| a standard-layout (SMuFL) character seen once or twice: treble clef, quarter and half rests, naturals, a three-stroke tremolo | bk-001, bk-003, bk-058, bk-064, bk-152 (Finale's newer Maestro) |
| a natural boxed 8 times as one and 3 times inside a key signature's box | bk-122 (Finale's older Maestro) |
| a tempo mark "q = 108" half a space over the staff, its note and its number in two text fonts | XT, bk-163 |
| the digits of a line's head number in a text font the drawing knows no digits of | bk-044 |
| a wavy line (glissando, aleatoric box) drawn as a chain of one short wave | bk-163 |
| after any of these before a bar's notes: the rest of the line "clef not certain" | most of the 265 |

Not this class, left: bk-089, bk-090 and bk-091 (one work, 81 bars) have a
treble clef with "15" over it, which `confirm` does not read (and the file's
clef name with its octave is not one `file_bars` reads either); bk-060's and
bk-088's lines open the same way; bk-044's slash heads (a jazz font's "'",
boxed as quarter notes and quarter rests) still have no name.

What was done, all in `confirm.py`:

1. **A head of two values** (`learn`, `_stems`, `read_bar`, `one_value`).
   Where the detector's boxes over a head character are mixed (no value
   four in five, each of two at least one in five), the character is
   `either`, with the values it was boxed as. Each sighting is told apart
   on the page: no stem, a whole note; a beam or a flag, black; between half
   and quarter, the one choice with which the bar fills its metre in one
   voice (`_lay`), tried over every head of the bar (at most eight); two
   choices that fill, or none, leave the bar unchecked with its own reason,
   "a head drawn alike for two values".
2. **A nameless character stops the rest of its line only where it may be
   a clef or a key signature** (`_may_be_clef`): its pen within five and a
   half steps of the middle line, the detector's boxes over it at least one
   in five a clef or an accidental (or none at all), and no copy of it
   standing over or under it at the same place. Otherwise only its own bar
   is unchecked, as before.
3. **SMuFL codes** (`_smufl`): in a font where at least three characters the
   vote named are what the standard layout says (four in five), a character
   nobody named is named by its code where the detector boxed it at least
   once as that sort (a tremolo's strokes and a fermata need no box). The
   table is checked against Verovio's Bravura; Opus uses U+E0xx for other
   signs, which the font check keeps out.
4. **Stacked strokes in a font of no heads** (`_strokes`): a character
   nearly always on a stem, with a copy of itself over or under it on the
   same stem in four of five sightings, and boxed as nothing but a flag, is
   a roll's stroke there too (before, only fonts that draw heads were looked
   at, since a lone character at a stem's tip may be a flag).
5. **A key signature's votes go to the accidental the character's own boxes
   call it** (`learn`), where those call it one, four in five.
6. **Text** (`_in_text`, `_head_digit`): a character of a run of text in
   fonts that draw no heads, the run holding a letter or "=", and the digits
   of the line's head number, over its first bar, stop nothing. A number
   alone still does: it may count a tuplet.
7. **A chain of one character's copies** (`_chains`), each drawn where the
   one before ends, three or more, four in five of its sightings so: a line,
   harmless. Digits never.

Why they should hold for other parts: the two-valued head and the stacked
strokes are how two notation programs' fonts draw them on every page; SMuFL
is the layout of Finale's newer fonts, Dorico's and MuseScore 4's; a key
signature box over cancelling naturals, a tempo mark over the staff and a
line number are on any part; the clef rule changes only which bars after an
unread character are read, never how one is read.

**Finding side** (52 drawn pieces, read again from their cached pages with
this round's code, `read-r9`; before is round 8's `read-r8c`):

| | round 8 | round 9 |
|---|---|---|
| own scorer: agrees / differs / unchecked | 6,049 / 38 / 851 | 6,322 / 41 / 575 |
| own scorer: "clef not certain" + "no name" | 265 + 287 = 552 | 147 + 131 = 278 |
| own scorer: notes drawn | 14,204 | 14,957 |
| frozen scorer: agrees / differs / unchecked | 4,802 / 52 / 657 | 4,801 / 53 / 657 |
| open doubts | 1,418 | 1,314 |
| printed line heads at the reading's (own) | 534 of 819 | 534 of 819 |
| failed pieces | 5 | 5 (the same) |

No piece's measure count changed, so `compare` by bar number is exact. Own
scorer: 273 bars unchecked -> agrees and 3 unchecked -> differs, nothing that
agreed does anything else. The three are reading faults the page shows, now
seen: bk-122 36-37, where the page changes key (cancelling naturals and one
sharp) and the reading keeps six flats until bar 40; bk-044 22, a cross
missing from a chord at a line's opening (the line number used to stop it).
Frozen scorer: one bar agrees -> differs, bk-011 76, a bass-clef E with a
natural drawn before it, after a C sharp: round 8's reading had E flat (the
natural boxed inside a key signature's box was named a flat, change 5), the
drawing now names it and the bar is written as drawn; the frozen scorer still
calls that character a flat. The bar is right now and was wrong before.

Readings changed byte-wise in 9 finding pieces, every changed bar looked at
beside the page and right as drawn: bk-002 31-34 (a flat carried through the
bar; the cymbal bars' percussion clef and three-stroke rolls), bk-003 27 (a
quarter rest the reading lacked), bk-011 76, bk-055 155 and 160-162 (an F
clef the reading invented after chimes; the page keeps the percussion clef),
bk-060 54 (a clef the page does not print removed), bk-064 48 (an F sharp),
bk-122 19 (a B natural sixteenth the reading lacked), bk-163 186, 199, 224,
237 (naturals for flats, three rests, and two triplets that are the page's
5:4).

**Owner's parts** (`owner-set\read-r9`): X1, X3, Y1, Y2 and YT byte for byte
round 8's; X2 4 bars, XT 15, Y3 11. Agrees 3,684 -> 3,786 of 4,021, differs 4
-> 5, unchecked 207 -> 104; line heads the same on every part (395 of 470);
no measure that agreed does anything else, by either scorer. XT: every bar
with the two-valued cross head (1-4, 8-11, 15-23, 161-164, 269-270) agrees
with the drawing; 15 of them rewritten from a quarter and a rest, or a half
read as two, to the half the page prints. Its line 271-275 is still not
lined up. X2: 186, 199, 224 and 237 as on bk-163 (the same part). Y3 (newer
Finale font): 36, 359, 360 a half note's open triangle head written half
(before quarter and rest), 503-504 a half with three strokes tied over, 513
-517 the circled crosses on G5 (before B3, an unknown clef); its bar 8 now
differs, a whole note in 5/4 the reading pads with a rest the page does not
print.

**Engraved sets** (copies of round 8's caches, `eng\r9`): dev45 alone and
both engines, clean and photocopy, every reading byte for byte round 8's;
h4 the same except u-kit-04 alone, clean, bar 59: 9 -> 10 of 10 notes.

**Scans** (the 15-piece finding sample, `read-r9s` against round 8's
`read-r8s`): all 15 files byte for byte the same, and every sidecar the same
but for its own folder's name. Every change is in `confirm.py`, which a page
with no drawing never reaches. No `Errno` or `STARVED` in any sidecar or log
of the round.

**Rejected or not done:** the 15ma treble clef (bk-089/090/091, one work,
81 bars) is a clef `confirm` cannot read and the file's octave clef is not
one `file_bars` reads; both are a clef class, not this one. A two-valued
head in a bar that fills both ways is left unchecked with its reason, never
guessed (no bar on the sets so far). A nameless character inside a bar
still stops that bar: naming it from where it stands alone would be the
"head or rest by position" guess round 7 measured wrong.

## The reading campaign, round 10: bar-repeat signs the reading has no bar for (2026-12-09)

**Triage.** After round 9 the finding side's drawn pieces had 824 measures
not lined up with the drawing (round 9's own scorer), by the page's first
cause (`backup_set.py score`, `lining.why`; measures the file holds on the
page minus those given a printed bar):

| cause | measures | pages | pieces |
|---|---|---|---|
| bars differ: lines and counts read, totals unequal | 461 | 33 | 25 |
| more staves found than the file has lines | 272 | 14 | 6 (bk-004 139, bk-164 69, bk-044 39) |
| no music font learnt (bk-040, outlines) | 58 | 1 | 1 |
| part | 21 | 1 | 1 |

Then line by line over the 27 pieces with such pages (each drawn line held
against the file's line, and `drawn_bars.place` asked why it did not mend
the line):

| what the line has | lines | measures (file) | works |
|---|---|---|---|
| printed bars the file has no bar for, line otherwise given | 36 | 181 | 11 |
| a line the printed numbers do not prove | 26 | 139 | 12 |
| a rest of several bars and a bar the file ran into one | 9 | 75 | 5 (bk-004, bk-043, bk-054/056, bk-102, bk-121) |
| the drawing's bars not given in one way | 4 | 29 | 4 |
| other (a count written as one bar, a bar too many) | 22 | 20 | 5 |

Of the printed bars in the first row, 54 on 8 works hold nothing but a
character the detector boxes as a one-bar repeat sign (`mRpt`): bk-004,
bk-019, bk-030, bk-032, bk-055, bk-060, bk-061, bk-152. The rest are
two-bar signs (`multiRpt`, 5), characters with no name, and a rest. On the
same lines the first engine held more signs as an empty bar (a `<forward>`,
with a `repeat-sign-unread` doubt offering the bar before). That is the
class: Copisteria's detector sees this sign faintly inside a line, and
where it sets it aside it drops the bar (at the end of a line, "Bar-repeat
signs", 2026-11-12: 10 of 15) or writes it empty (18 of 36 inside a line);
one line of the finding side has two printed bars, two signs dropped and
two held empty. Other candidates, smaller or one work: the treble clef with
15 over it (bk-089/090/091, one work, 81 bars unchecked), "Ped." taken for
an 8vb line (24 bars, bk-030 10), the one-line pages left (bk-119 1 measure
now), XT 271-275, X2 pages 3-4.

Target, stated in the ledger before the final measurement: at least 40 of
the 54 put in; on the 8 pieces, measures not lined up 354 -> at most 236;
finding side 824 -> at most 740; nothing that agreed does anything else.

**What was done** (`drawn_bars.as_printed`, three helpers):

1. **A printed bar the file has no bar for, holding a one-bar sign** is put
   in (`_one_bar_sign`, `_bar_before`): only on a line `place` gave its bars
   (the printed numbers prove its count, and the first engine's own heads
   put each file bar in one printed bar), only where the bar draws no note,
   no rest, no time signature and no sign over several bars, and holds a
   character the detector boxes `mRpt` standing on the staff wholly inside
   the bar (a two-bar sign stands across a barline). It is written as
   Copisteria writes a sign it keeps: the nearest bar before it that holds
   anything, copied without ties, slurs, beams or words
   (`repeat_signs._copy_bar`), marked `<measure-repeat>` (`_mark_signs`:
   a run opened on its first bar unless the file already has one open,
   closed on the bar after its last). A sign after a bar of rest is said
   and not written, as `repeat_signs.fill` refuses it. The bar before may
   be on the page before: three lines of bk-152's second page open with a
   sign.
2. **The same sign in a bar the file holds empty** (no note at all) is
   written out the same way; its `repeat-sign-unread` doubt is answered
   (`Written.signed`, `settle`). `repeat_signs.fill` writes such a bar out
   where Audiveris read the sign (40 of 40 printed signs, 38 the key's bar);
   the drawing's character, boxed by the detector, is that witness here.
3. A bar of several such characters apart is not a bar's sign (beat
   repeats, which the detector boxes as the same class) and is left.

Why it should hold elsewhere: the sign is the commonest abbreviation in
drum and percussion parts, and Copisteria's weakness on it is its
detector's, measured on engraved pages in November; here it was found on
eight works by two notation programs. The guards are the ones the
two-engine path already uses.

**Finding side** (52 drawn pieces, read again from their cached pages with
this round's code, `read-r10b`, snapshot 673c315; before is round 9's
`read-r9`):

| | round 9 | round 10 |
|---|---|---|
| measures | 7,762 | 7,816 |
| own scorer: agrees / differs / unchecked / not lined up | 6,322 / 41 / 575 / 824 | 6,361 / 41 / 711 / 703 |
| own scorer: heads in agreeing bars | 14,550 of 14,957 | 14,775 of 15,218 |
| frozen scorer: agrees / differs / unchecked / not lined up | 4,801 / 53 / 657 / 2,251 | 4,826 / 53 / 734 / 2,203 |
| printed line heads at the reading's (own; frozen) | 534 of 819; 489 of 754 | 561 of 819; 512 of 754 |
| open doubts (missing-bars; repeat-sign-unread) | 1,314 (100; 86) | 1,191 (46; 24) |
| failed pieces | 5 | 5 (the same) |

Bars written: 54 put in where the reading had none, 62 written out where it
held the bar empty (76 `repeat-sign-unread` doubts answered), on 7 pieces of
7 works (bk-004 9, bk-019 19, bk-032 21, bk-055 19, bk-060 7, bk-061 24,
bk-152 17). Every one of the 116 printed bars holds one sign. bk-030's two
are a two-bar sign and a character with no name, and are left. On the 8
pieces, measures not lined up 354 -> 233 (target 236); bk-032 30 -> 0, bk-061
36 -> 0, bk-055 21 -> 4, bk-152 28 -> 8, bk-019 46 -> 32. The written bars
are themselves "unchecked" (a sign that changes what is played), so agrees
rise only by the other bars of the lines now lined up: 39 measures went not
lined up -> agrees and 86 -> unchecked.

Compared by place (the bars this round put in taken out of the after list,
the rest paired one for one; the counts match on every piece), **no measure
that agreed does anything else**, under either scorer. `compare` by bar
number lists 91 "agreed and no longer do": all on the 7 pieces, where every
bar after a put-in bar has a new number. Measures against the last printed
bar: nearer on 5 pieces (bk-032 45 -> 57 of 57, bk-061 107 -> 116 of 116,
bk-055 311 -> 323 of 326, bk-060 142 -> 147 of 149, bk-152 140 -> 148 of
147), and `compare` says one moved away: bk-019 145 -> 150 against a last
printed bar of 147. That 147 is the scorer's misreading: the drawing reads
the last line's number as 143 (a boxed rehearsal 143 stands over the line
before), and the page's last line is numbered 149 and holds 5 bars, so the
piece ends at 153; the drawing's own bar count is 152. bk-152's one bar too
many (148 of 147) was there before (a line on page 2 where the file holds a
bar the page does not draw). Printed line heads: more on 6 pieces, fewer on
bk-061 (1 -> 0): its reading numbers its first bar 0, so with every line now
whole each head is one below the page's; the one that landed before did so
because a line was a bar short (as bk-044 in round 7).

**Owner's parts** (`owner-set\read-r10b`): all eight readings and their
sidecars byte for byte round 9's (but for the folder's name), so every
figure is round 9's (3,786 of 4,021 measures agree, line heads 395 of 470).
None of the eight has a printed bar holding only a one-bar sign that the
first engine dropped or held empty.

**Engraved sets** (copies of round 9's caches, `eng\r10`, snapshot 673c315,
`percussion_compare --bars` against `eng\r9`): dev45 and h4, as the server
reads and with both engines, clean and photocopied: every reading byte for
byte round 9's (0 of 266 and 0 of 230 files differ), 0 bars better, 0 worse
(dev45 17,765 / 17,613 alone, 17,799 / 17,613 both; h4 16,375 / 15,904
alone, 16,414 / 15,904 both). No benchmark piece prints a one-bar sign the
first engine drops, so they guard against harm and measure nothing here.

The first fix alone (b3f68d1, put in, without writing out the empty bars)
was measured over the finding side first: the same figures but open doubts
1,253, since the empty bars stayed empty. The last commit (3f3abc4: a bar of
several signs apart is left; the doubt names the bar it repeats by its new
number) changes no reading of the round: every one of the 116 bars holds
one sign, and bk-032 and bk-152 read again with it are byte for byte the
same files.

**Scans** (the 15-piece finding sample, `read-r10s`, read with b3f68d1
against round 9's `read-r9s`): all 15 files byte for byte the same, every
sidecar the same but for its folder's name. Everything this round changes
is inside `drawn_bars.as_printed`, which returns at once for a page with no
drawing. No `Errno` or `STARVED` in any sidecar or log of the round.

**Looked at** beside the page (the printed line cropped from the engine's
page picture, the reading's bars listed): bk-032 line 4 (bar 23 put in,
25 and 27 written out, between Copisteria's own written-out 24, 26, 28: a
groove and six signs), bk-019 lines 2-3 (8, 10, 14, 15, 17 written out, 12
and 19 put in), bk-061 line 8 (61-63 put in after a bar of a drum part's top
voice), bk-055 line 1 (5-9 put in: four bars of wood block and five signs
with counting numbers 2, 4, 6 over them), bk-152 (119-120 put in, and 121-125,
a whole line of signs at the head of page 2, repeating the last bar of page
1), bk-060 line 10 (71-74 put in, after a bar of slashes). Every one is a
printed sign at its printed place, and holds the bar before as the reading
has it. Two carry that bar's own faults: bk-019's Copisteria-written bar 13
has round heads where the bar it repeats has crosses, and 14-15 copy it;
bk-060's slash bar is read as notes of the values Copisteria gave them.

**Rejected or not done.** A rest of several bars and a bar the file ran
into one bar (75 measures, 5 works) is the next class: `_cut` cuts only
bars that each fill a metre, and a rest of 11 drawn after a bar of notes
is one bar's length in the file (bk-121 38: a quarter, a rest and a hidden
rest of a bar). Copisteria's own written-out bars carry plain heads where
the bar they repeat has crosses (bk-019 13 to 15): the heads are read only
where they are drawn, and a sign has none; a bar written out here copies
whatever its bar before holds. A sign standing among a bar's own notes (a
drum part's top voice over a groove sign, bk-061) is not this class
(`repeat-sign-in-notes`). Two-bar signs Copisteria dropped (bk-055 pages
2-3, bk-030) are not put in: `_repeats` wants the digit over them.

## The reading campaign, round 11: a rest drawn in a bar of its own, run into a bar of notes (2026-12-09)

**Triage.** What round 10 left on the finding side's drawn pieces, in
measures not lined up with the drawing (round 10's own scorer, `read-r10b`):

| class | measures | works | a general rule? |
|---|---|---|---|
| more staves found than the file has lines | 272 | 6 (bk-004 139, bk-164 69, bk-044 39) | several causes; the largest piece is one part |
| lines whose bar count the printed numbers do not prove | 139 | 12 | no one cause |
| the treble clef with 15 over it | 81 | 1 (bk-089/090/091) | one work, three copies |
| a rest of several bars and a bar of notes the file ran into one | 75 | 5 | yes: the first engine's habit |
| no music font learnt (bk-040, outlines) | 58 | 1 | needs outline matching |
| "Ped." taken for an 8vb line | 24 | 1 (bk-030) | in `confirm._ottava`, the check; one work here |
| two-bar repeat signs dropped | (in "bars differ") | 2 (bk-055, bk-030) | the digit over them is wanted |

The fourth row is general (a habit of Copisteria, which every percussion
part with a multi-bar rest beside a bar of notes can meet) and the round 10
notes named it next, so it was taken.  A read of the 8 pieces with a dump of
every printed run `drawn_bars` could not cut found 13 places that say "the
reading holds them as one ... not cut", 10 of them with a printed bar that
holds a rest and nothing else:

| piece, place | printed bars | the file's bar | cut now? |
|---|---|---|---|
| bk-121 p1 l2 (2/4) | quarter, quarter rest; rest of 11 | the notes, a hidden rest of a bar | yes |
| bk-102 p2 l6 | 7/8 of nine notes; 4/4 rest of 6 | the notes, a hidden rest | yes |
| bk-054 p1 l8 (2/2) | a whole note; rest of 7 | the note, a hidden rest of a bar | yes |
| bk-164 p3 l1 (X3's copy) | 2/4 whole rest; 4/4 two rests and five eighths | the notes only (the rest bar dropped) | yes |
| bk-054 p1 l9 | rest of 7; eight eighths | a bar's rest, a backup, 2 of the 6 heads | no: heads lost |
| bk-102 p3 l4 | whole rest; rests and two eighths | rests only | no: heads lost |
| bk-102 p3 l8 | rest of 5; a whole note | a hidden rest only | no: head lost |
| bk-043 p1 l6, bk-056 p2 l4, p3 l6 | rest of 2 or 3; a bar whose head the drawing has no name for | a bar's rest, a backup, one note or none | no: head not named |
| bk-004 p3 l3 | rest of 8 read as a chord of two whole notes; a whole rest | the chord, a hidden rest | no |

(bk-119's six bars held as one are the one-line page class; bk-004 p3 l4
holds two bars of notes, a head of the second unread.)

What the first engine does: where it misses the barline between a rest of
several bars and the bar beside it, it writes the bar of notes and then a
rest of one bar's length, mostly hidden; where the rest comes first, a
bar's rest, a `<backup>` and the next bar's notes over its end; and a whole
rest in a 2/4 bar before a bar of notes simply goes.  Why `_cut` refused
every one: it cut only where each printed bar's events fill the metre drawn,
and a rest of several bars has no note value (`mRest`), while a whole rest
counted as four quarters fills only 4/4.

**What was done** (`drawn_bars._cut`): a printed bar that holds a rest and
nothing else (`_rest_only`) takes none of the file's notes and is written as
that many bars of rest, the first carrying `<multiple-rest>` where the count
drawn over it is more than one.  The bar or bars of notes are cut as before:
every drawn head has a note of the file on it and every note a head
(`events`, `_fits`), their printed values fill the metre drawn, and the
notes are laid at those values.  Whatever rests the file held in the bar go,
as every rest of a bar cut here has always been written from the drawing.
The line must be one `place` gave its bars, so the printed numbers prove
the count.  A whole rest that fills its metre at a whole note's value is
laid as before, so a 4/4 whole rest cut before is written the same way
(one finding piece; checked byte for byte).  Where a head is lost, nothing
is cut and the doubt says so, as before: the rest is certain, but where the
lost notes stood is not.

Why it should hold elsewhere: the habit is the first engine's, seen on four
works here (and at six more places where the bar of notes also lost heads),
and a multi-bar rest beside a bar of notes is in every orchestral or band
percussion part.

Target, stated in the ledger before the measurement: the 4 places cut on 4
works; on bk-054/102/121/164 measures not lined up down by a sixth (the
ledger's "129" was mis-added; the true before is 168, so at most 139);
finding side 703 -> at most 690; X3's line heads after 149 at their printed
numbers; nothing that agreed does anything else.

**Finding side** (52 drawn pieces read again from their cached pages,
`read-r11`, snapshot cb120b8; before is round 10's `read-r10b`): 48 of the
52 files byte for byte round 10's; bk-054, bk-102, bk-121 and bk-164
changed, each at exactly its place.

| | round 10 | round 11 |
|---|---|---|
| measures | 7,816 | 7,841 |
| own scorer: agrees / differs / unchecked / not lined up | 6,361 / 41 / 711 / 703 | 6,403 / 41 / 712 / 685 |
| frozen scorer: agrees / differs / unchecked / not lined up | 4,826 / 53 / 734 / 2,203 | 4,853 / 53 / 735 / 2,200 |
| printed line heads at the reading's (own; frozen) | 561 of 819; 512 of 754 | 577 of 819; 528 of 754 |
| open doubts | 1,191 | 1,181 |
| failed pieces | 5 | 5 (the same) |

On the four pieces: measures 1,070 -> 1,095 (bk-054 312 -> 319 of 326
printed, bk-102 197 -> 203 of 205, bk-121 156 -> 167 of 167, bk-164 405 ->
406 of 410), agrees 853 -> 895, not lined up 168 -> 150 (target 139: not
met), line heads 42 -> 58.  Why the measures not lined up fell so little:
on each page another line is still out (bk-121 line 1, where the reading's
third rest is 11, set from the printed numbers, and the page draws 12 over
it; bk-054 line 9,
one of the six places with heads lost; bk-102 page 3), and the scorer lines
a page up whole or line by line from its ends, so the lines between stay out.
Pages now lined up whole: bk-102 page 2 (52 of 52) and bk-164 page 3 (38 of
38).  The frozen scorer does not line bk-121's page up at all (147 -> 158
not lined up; it cannot read the page's numbered rests), which is why its
figure moves least.

Compared by place (each piece's measures paired by content with difflib
over the measures less their id and line break, a changed run one for one
where both sides hold as many, the rest listed with their verdicts), **no
measure that agreed does anything else** under either scorer: 14 not lined
up -> agrees (own), 11 (frozen), and the four changed runs.  `compare` by
bar number lists 29 (own) and 39 (frozen) "agreed and no longer do", all on
the four pieces after the bars put in; no piece's measures moved away from
its last printed bar.  bk-102's line heads 5 -> 4: its printed 135 (page 2)
landed before on a page-3 line the reading numbered 135 seven bars too low;
the metric counts a printed number found anywhere among the reading's line
heads.  Page 2's own heads are now one low, as on page 1, not seven.

**Owner's parts** (`owner-set\read-r11`): seven readings and sidecars byte
for byte round 10's.  X3 (op-3) is bk-164's page: its one bar short between
printed 142 and 149, open since round 6 as a `missing-bars` doubt at bar 146,
is the 2/4 bar of rest, now written; line heads 27 -> 39 of 62 (every head
from 149 to the end of page 4 at its number), 405 -> 406 measures, open
doubts 79 -> 75.  All eight: line heads 395 -> 407 of 470, fewer on none;
agrees 3,786 -> 3,787 (own), 3,684 -> 3,685 (frozen); by place nothing that
agreed does anything else.  X3 has no proofread list; no part with one
changed.

**Engraved sets** (`eng\r11`, copies of round 10's caches, snapshot
cb120b8, `percussion_compare --bars` against `eng\r10`), clean pages, as
the server reads and with both engines: every reading byte for byte round
10's (0 of 133 files differ in each dev45 copy, 0 of 115 in each h4), 0 bars
better, 0 worse (dev45 17,765 alone, 17,799 both, of 18,576; h4 16,375 and
16,414 of 17,067).  No benchmark piece has a rest run into a bar of notes
that the old cut refused, so they guard against harm and measure nothing
here.

**Scans** (the 15-piece finding sample, `read-r11s`): all 15 files and
sidecars byte for byte round 10's (`robust`: crashed 0, pages failed 0,
missing-bars 20, bar-count 29, open doubts 1,057 over 31 pages).  No `Errno` or `STARVED` in any sidecar
or log of the round.

**Looked at** beside the page (the printed line cropped from the PDF, the
reading's bars listed): bk-121 bars 35-39 (a bar of B flat quarter and
quarter rest, then the rest of 11 under rehearsal D with its double barline:
written 38, 39-49, the barline after 49); bk-054 line 8 (a whole note under
2/2 after a time change, a let-ring curve, then the rest of 7: 74, 75-81,
the next line opening at 82); bk-102 page 2 line 6 (a 7/8 bar of an eighth,
four sixteenths and four eighths, then the rest of 6 under 4/4 at J: the
time signature now on the rest, not on the next line's first bar);
bk-164 page 3 line 1 (142-148: a 2/4 bar of rest, then 4/4 two rests and
five eighths, then 3/4: 146 the rest, 147 the notes, 149 opening line 2).
Every bar is the page's.  Two things seen there that are other faults: the
vibraphone's notes on bk-164 are unpitched (the treble clef at the change of
instrument is not in the file), and bk-121's rehearsal D is not written:
`staff_text` places letters before the bars are cut, when no bar stood
under it.

**Rejected or not done.**

- The six places where the bar of notes lost heads (or has one the drawing
  cannot name) are not cut.  The rest is certain, but the first engine
  writes what it kept of the next bar's notes after a `<backup>` over the
  rest, and which notes those are and where they stood is not.  Writing the
  rest and keeping the file's notes as read would put the numbering right
  and make those bars differ; that is a guess about the notes, so it stays a
  doubt.
- Resolving the first engine's `missing-bars` doubt for a line every bar of
  which the drawing now gives (bk-121 line 2 still says "holds 4 and the
  original shows 5"): the doubt is the page's and can name several lines, so
  one line being whole does not answer it.  Left; it is resolved where the
  page is whole, as before.
- `campaign_eng.py` reads the clean pages only; the photocopy readings in
  `eng\r10` and `eng\r11` are older copies (04:12), so a photocopy compare
  between rounds compares the same files.  Round 10's photocopy figures
  were of those copies.

## The reading campaign, round 12: a drawn line the first engine read nothing on (2026-12-09)

**Triage.** What round 11 left on the finding side's drawn pieces (52) and
the owner's eight parts, in measures not lined up with the drawing (round
11's own scorer, `read-r11`), and the two faults round 11 saw that no count
measures:

| class | measures | works | a general rule? |
|---|---|---|---|
| more staves found than the file has lines | 268 | 6 | several causes (below) |
| lines whose bar count the printed numbers do not prove | 139 | 12 | no one cause |
| the treble clef with 15 over it | 81 (unchecked) | 1 (bk-089/090/091) | one work |
| no music font learnt (bk-040) | 58 | 1 | outline matching |
| "Ped." taken for an 8vb line | 24 (unchecked) | 2 (bk-030; bk-092/093) | the scorer's check, mostly |
| two-bar repeat signs dropped | (in "bars differ") | 2 | the digit over them is wanted |
| a clef the drawing shows that the reading lacks | 7 (6 with notes) | 5 pieces | almost none (below) |
| rehearsal letters placed before bars are cut | 1 letter (bk-121 D) | 1 | not in any figure |

*The missing clef at an instrument change.*  Counted with `confirm.read`
over every lined-up bar of the 52 pieces and the 8 parts: the drawing's
clef in force (`Printed.clef`, where certain) against the clef the reading
has in force at that measure.  Only 7 measures differ (6 with notes):
bk-055 162, bk-056 234, bk-112 50, bk-159 462 and 536 (380 holds no
notes), bk-164 188.  The vibraphone bars 147-149 of bk-164 (the owner's
third part) are not among them: the page itself prints no treble clef
there.  The vibraphone enters at 144 under a double barline with a key
signature of two flats and the percussion clef still in force, and line
149 opens with the percussion clef and the two flats again; the treble
clef first appears at 165.  The drawing reads it so ("an accidental under
a percussion clef", 3 bars), and bk-060 page 2 prints a pitched line the
same way (24 bars).  So the reading's unpitched notes there are what the
page prints, and the class is 6 bars on 5 pieces: not taken.

*More staves than the file has lines* is several causes: staves with no
bars (an instrument legend, a cue line: bk-030, bk-163 p3-4, bk-164 p6,
X2 p3-4), lines `place` could not give because their counts are not
proved (bk-004 p3/p5, bk-044 p1), and drawn lines the first engine read
nothing on at all.  Over every drawn line `place` gives no bars
(`drawn_bars.place` on the r11 readings, each line asked whether any of
the reading's bars stands on it):

| what the line is | lines | printed bars |
|---|---|---|
| read, but its count not proved by the printed numbers | 60 | 473 |
| read and proved, not given | 6 | 45 |
| nothing read on it, a bar of notes on it | 17 | 158 |
| nothing read on it, rests only | 1 (bk-164 p5 l1 = X3 p5 l1) | 5 |

Most of the 17 are pages a later step rewrote, so the r11 file no longer
lines up with the page's reading there; the lines genuinely dropped are
bk-004 p3 l5, p4 l2 and p8.  The last two rows are one habit of
Copisteria: it drops a whole staff, and the staves it dropped hold
rests: a rest of 5 alone at the head of X3's page 5 (every bar after it
five low, the page's 60 measures not lined up, every line head from 245 on
wrong), a bar of one note between rests of 7 and 8 (bk-004 p3 l5), a rest
of 2 and a bar of slashes (bk-004 p4 l2).  That was taken: it is the
owner's own part, it is general by its cause (a staff with no heads on it
is the one a staff detector misses, and a multi-bar rest alone on a line
is common in orchestral and band percussion parts), and it is seen on two
works.

Target, stated in the ledger before the measurement: X3's rest of 5 put in
(on bk-164 and op-3), measures not lined up there 68 -> at most 15, X3's
line heads 39 -> at least 50 of 62; bk-004's two lines given their rests
and each bar of notes named; finding side not lined up 685 -> at most 630;
nothing that agreed does anything else; no piece farther from its last
printed bar.

**What was done** (`drawn_bars._nothing_read`, called at the end of
`place` for each page).  A drawn line `place` gave no bars is given its
place where

*   its count is proved by the printed numbers (`Line.checked`) and every
    bar's count is read;
*   no bar of the reading stands on it (`_line_of`, the line most of a
    bar's heads and rests stand on);
*   the lines either side are given (or it is first or last on its page),
    and no bar of the file lies between the last bar of the line before
    (with the bars its rest covers) and the first of the line after;
*   it is not before the file's first bar, which holds its divisions.

Each printed bar is then one the file has none for (`Placed.alone`,
`before` the first bar of the line after), and `as_printed` does with it
what it does with any such bar: a rest is put in with its count, a bar of
notes is named in its place by an open `missing-bars` doubt and nothing is
invented.  Its first bar takes a line break of its own (`_line_head`): at
the head of a page it takes the page's break and the bar after it keeps a
new line; elsewhere the bar after keeps its own.

Not done: a line whose neighbour is not given (bk-004 p4 l2, after a line
whose counts the numbers do not prove), and the whole of bk-004 page 8,
whose reading does not line up with its file at all.

**Finding side** (52 drawn pieces read again from their cached pages,
`read-r12`, snapshot 4fc1292; before is round 11's `read-r11`): 50 of the
52 files and sidecars byte for byte round 11's; bk-004 and bk-164 changed.

| | round 11 | round 12 |
|---|---|---|
| measures | 7,841 | 7,861 |
| own scorer: agrees / differs / unchecked / not lined up | 6,403 / 41 / 712 / 685 | 6,457 / 41 / 723 / 640 |
| own scorer: heads in agreeing bars | 14,820 of 15,263 | 14,961 of 15,404 |
| frozen scorer: agrees / differs / unchecked / not lined up | 4,853 / 53 / 735 / 2,200 | 4,902 / 53 / 751 / 2,155 |
| printed line heads at the reading's (own; frozen) | 577 of 819; 528 of 754 | 593 of 819; 544 of 754 |
| open doubts | 1,181 | 1,175 |
| failed pieces | 5 | 5 (the same) |

bk-164: the rest of 5 put in as line 1 of page 5 (245-249); measures 406
-> 411, agrees 301 -> 355, not lined up 68 -> 8, line heads 39 -> 55 of 62
(every head of page 5 and 6 at its number now: 245 250 256 261 264 270 275
284 294 302, 310 ... 365).  The measure count is now one over the printed
410: page 7's heads are each one high (373 for 372 ...).  That bar was
there before: in round 11 page 7's heads were 4 low with 5 bars missing.
It is on page 6's last line (365: a rest of 2 and the vibraphone's bars),
another fault, and the count moved nearer the printed last bar (4 short ->
1 over).  bk-004: the rests of 7 and 8 of page 3 line 5 put in (223 -> 238
measures), its bar 34 (one eighth note) named in place; its first note had
been run by the first engine into the last bar of the line before, which
already has a doubt saying it holds two printed bars as one.  bk-004's not
lined up rose 139 -> 154: the 15 bars put in stand on a page the scorer
does not line up (lines 1, 7-9 are not proved).  So the finding side's
figure fell 685 -> 640 and **the target of 630 is not met**; the other
targets are.

Compared by place (each changed piece's measures paired by content with
difflib, less id, number and print, a changed run one for one where both
sides hold as many), **no measure that agreed does anything else** under
either scorer: 49 not lined up -> agrees (own; 44 frozen), 11 -> unchecked
(16), and the 20 bars put in (5 agree, 15 not lined up).  `compare` by bar
number lists 9 (own) and 8 (frozen) "agreed and no longer do", all on
bk-164 after the five bars put in; no piece's measures moved away from its
last printed bar.

**Owner's parts** (`owner-set\read-r12`): seven readings and sidecars byte
for byte round 11's.  X3 (op-3) is bk-164's music and changed the same
way: 406 -> 411 measures, agrees 3,787 -> 3,841 over the eight (own; 3,685
-> 3,734 frozen), not lined up 125 -> 65, line heads 407 -> 423 of 470
(X3 39 -> 55), fewer on none; by place nothing that agreed does anything
else.  X3 has no proofread list; no part with one changed.

**Engraved sets** (`eng\r12`, copies of round 11's caches, snapshot
4fc1292, `percussion_compare --bars` against `eng\r11`), clean pages, as
the server reads and with both engines: every reading byte for byte round
11's (44 of 44 clean files in each dev45 copy, 38 of 38 in each h4), 0
bars better, 0 worse (dev45 17,765 alone, 17,799 both, of 18,576; h4
16,375 and 16,414 of 17,067; u-snare-07 fails as it did in round 11).  No
benchmark page has a line its first engine read nothing on, so they guard
against harm and measure nothing here.

**Scans** (the 15-piece finding sample, `read-r12s`): all 15 files and
sidecars byte for byte round 11's (`robust`: crashed 0, pages failed 0,
missing-bars 20, bar-count 29, open doubts 1,057 over 31 pages).  No
`Errno` or `STARVED` in any sidecar or log of the round.

The doubt's wording was changed after the measurement (b336f17: "no bar of
the reading stands on this line", where it said the reading had nothing of
the line: on bk-004 a note of the line had been run into the bar before);
bk-004, bk-164 and op-3 read again with it give byte for byte the same
MusicXML.

**Looked at** beside the page (the printed lines cropped from the PDF, the
reading's bars listed): bk-164 page 5 lines 1-3 (and op-3, the same
music): 245-249 the rest of 5 alone on its line, 250-252 the rest of 3,
253 (half and quarter rest, a rolled quarter tied on), 254 (an eighth let
ring, rests), 255 (a bar's rest under "To S. D."), 256 (a bar's rest under
Q), 257 (half rest, four accented 32nds, rests), 258 (half rest, a rolled
half under "Fast roll."); the line breaks at 245, 250 and 256 as printed.
bk-004 page 3 line 5: bar 34 (one eighth note, rests: named by its open
doubt), 35-41 the rest of 7, 42-49 the rest of 8, line 6 opening at 50.
Every bar is the page's.  Seen there and not this class: the boxed
rehearsal number 42 over bk-004's rest of 8 is not written, because
rehearsal marks are placed before bars are put in, as bk-121's D (round
11); and X3's page 6 last line holds one bar more than the page prints
(367, an empty measure, a `<forward>`, at the vibraphone's entry, where
the page draws its clef and key after the rest of 2), which
puts page 7's heads one high.

**Left.** The rehearsal marks over bars put in or cut (two works now:
bk-121, bk-004); X3's empty bar at a change of instrument; lines whose
counts the printed numbers do not prove (60 lines, 473 printed bars, the
largest class left); the clef with 15 over it; "Ped." for an 8vb line;
two-bar repeat signs dropped; the six rest-and-notes places with heads
lost; bk-121 line 1's rest of 11 where the page prints 12.

## The reading campaign, round 13: rehearsal marks lost or misplaced after the drawing placed them (2026-12-09)

**Triage.** What round 12 left (finding side's 52 drawn pieces and the
owner's eight parts, `read-r12`, round 12's own scorer), with the two
classes no not-lined-up count can see counted another way:

| class | at stake | works | a general rule? |
|---|---|---|---|
| lines whose bar count the printed numbers do not prove | 473 printed bars on 60 lines | 12 | no one cause found |
| more staves found than the file has lines | 268 measures | 6 | several causes (round 12) |
| the treble clef with 15 over it | 81 unchecked | 1 (bk-089/090/091) | one work |
| no music font learnt (bk-040) | 58 | 1 | outline matching |
| "Ped." taken for an 8vb line | 24 unchecked | 2 | the scorer's check, mostly |
| an empty measure (a `<forward>` only) at an instrument entry | 1 bar (bk-164 367 = op-3) | 1 | no: see below |
| **rehearsal marks the drawing finds, not on their bar in the file** | **51 marks of 1,001** | **16 pieces, 5 owner parts** | **yes: two steps' order and one wrong test** |

*Empty measures.* Over the 52 pieces and 8 parts, 37 measures hold a
`<forward>` and nothing else, on 10 works; nearly all stand under a
two-bar repeat sign (marked since round 10) or carry a
`repeat-sign-unread` doubt.  The one at an instrument entry with no sign
is bk-164's (and op-3's) bar 367 alone: one place, not taken.

*Rehearsal marks.* Counted from the sidecars: `drawn.place_rehearsal_marks`
found 1,001 marks on the drawn pages and put 962 on a bar.  Of the 39 it
did not, 13 stayed unwritten (open doubts) and 26 were written later by
the PDF's own text (`staff_text`), at a bar it chose before
`drawn_bars` put bars in or cut them: bk-121's D on 38, the bar of notes,
where the page draws it over the rest of 11 that round 11 cut off (39).
And of the 962 placed, 12 were then taken out again by
`staff_text.letters_as_printed` as "this page does not print it" (bk-001
18 and 32, bk-002 37 and 93, bk-058 D, bk-064 I, bk-153 37, bk-164 and
op-3 R and BB, op-4 T); every one of them is a framed line of the page's
own PDF text that the text step had not placed among its letters (R
beside a tempo's words, boxed bar numbers at line heads).  Both are
general by cause: any part with a rehearsal mark over a multi-bar rest
the first engine dropped or ran into the bar before, and any framed mark
the text step files as something else.  A player trusts a mark, so a
missing one, or one a bar early, is a real fault, and no bar count can
see it.  Counted in marks; the numbered ones (a boxed bar number) check
themselves: they must stand on the bar of that number where the file's
numbering is right.

Target, stated in the ledger before the measurement: each mark drawn once
on its page over a bar `drawn_bars` puts in or cuts on that bar (at least
bk-121's D and bk-004's boxed 42, two works), the open "not written"
doubt answered; the 12 marks taken out kept; numbered marks on their own
bar not fewer on any piece; no other change in any MusicXML; nothing that
agreed does anything else.

**What was done.**

*   `drawn_bars._marks_to_bars`, at the end of `as_printed`: for each
    drawn page, each mark whose text is drawn once on the page is held
    against that page's lines (`_bar_marked`: the nearest line it stands
    over by no more than eight staff spaces, the bar whose left barline is
    within two spaces and half the box of the mark's middle, or the line's
    first bar at its head, as `drawn.bar_under`).  Where that printed bar
    was given a bar made here (put in, or cut off the one before), the mark
    goes on it, taken off the bar of the page it had been written on, if
    that keeps the page's marks in their drawn order.  A resolved
    `rehearsal-marks` doubt says which bar it was taken from;
    `drawn_bars.settle` answers the open "not written" doubt that named it.
*   `staff_text.letters_as_printed`: a mark the page's text holds as a
    framed line of its own is printed, and is not taken out though the
    text step did not place it.  It still moves a letter its text places
    over another bar, and still takes out one the page's text does not
    have at all (round 1's Y and Z on a page that ends at X).  Only what has
    a mark's shape (`_mark_shaped`: a number, one capital, or one capital
    two or three times): the first measurement (snapshot d21e9c2) kept a
    boxed "BD" on bk-112, an instrument change in a frame that the drawing
    takes for a mark and the text step used to take out; b5eed51 takes it
    out again, and the figures below are b5eed51's.

The first version of `_bar_marked` held a mark against every page's lines;
a notation program sets its pages on one grid, so page 3's marks found
page 1's bars (seen on the dev read of bk-004, before any measurement).
Fixed, with a test.

**Finding side** (52 drawn pieces read again from their cached pages,
`read-r13b`, snapshot b5eed51; before is round 12's `read-r12`): 41 of
the 52 files and sidecars are round 12's; the other 11 differ in
rehearsal directions only (each file held against round 12's with every
`<rehearsal>` direction taken out: the same, byte for byte).

| piece | mark | round 12 | round 13 | how |
|---|---|---|---|---|
| bk-001 | 18, 32 | taken out | on 18, 32 | framed text |
| bk-002 | 37, 93 | taken out | on 37, 93 | framed text |
| bk-004 | 42 | not written | on the rest of 8 (file 110) | put in |
| bk-044 | 97 | not written | on the rest of 4 (file 96, the file one low from 40) | put in |
| bk-054 | R | on the G.P. bar | on the rest of 4 after it | cut |
| bk-058 | D | taken out | on the rest of 14 (35) | framed text |
| bk-064 | I | taken out | on the line's head (58, one low) | framed text |
| bk-102 | J | on the 7/8 bar | on the rest of 6 after it | cut |
| bk-121 | D | on 38 (notes) | on 39, the rest of 11 | cut |
| bk-153 | 37 | taken out | on 37 | framed text |
| bk-164 | R, BB | taken out | on 264, 373 (page 7 one high since round 12) | framed text |

So 17 marks on 11 works (12 framed, 5 over bars made); numbered marks
on their own bar 4 -> 6 (bk-001), 10 -> 12 (bk-002), 3 -> 4 (bk-153),
fewer on none.  Of the 51 marks at stake the other 34 are left: marks
the PDF's text wrote later and that stay where it put them, not checked
one by one (op-4's U and W are right, the file 6 low there; bk-163's K
and L, on two adjacent bars of an unproved line, are not), marks over
lines `drawn_bars` does not give or over a bar the file lacks and only
names (bk-004's 34), and pages that do not line up at all (bk-004 p8,
bk-119's one-line page).

| | round 12 | round 13 |
|---|---|---|
| measures | 7,861 | 7,861 |
| own scorer: agrees / differs / unchecked / not lined up | 6,457 / 41 / 723 / 640 | the same, measure for measure |
| frozen scorer: agrees / differs / unchecked / not lined up | 4,902 / 53 / 751 / 2,155 | the same, measure for measure |
| printed line heads at the reading's (own; frozen) | 593 of 819; 544 of 754 | the same |
| open doubts | 1,175 | 1,174 (bk-044's "not written" answered) |
| failed pieces | 5 | 5 (the same) |

`compare`: no measure changes verdict under either scorer, no piece moves
from its last printed bar.  No bar moves at all, so no pairing by place
was needed.

**Owner's parts** (`owner-set\read-r13b`): six readings and sidecars
round 12's.  op-3 (X3, bk-164's music) keeps R and BB as bk-164; op-4 (the
timpani part) keeps T on the head of the line the page numbers 284 (the
file's 278: it is 6 low there, as its other marks are).  Every verdict the
same under both scorers (agrees 3,841 own, 3,734 frozen; not lined up
65), line heads 423 of 470, fewer on none.  No bar a proofread lists
changes: a mark is added to two bars of op-4 and op-3, the notes of none.

**Engraved sets** (`eng\r13`, copies of round 12's caches, clean pages,
as the server reads and with both engines, against `eng\r12`): read
with d21e9c2 and again with b5eed51, every clean reading and sidecar byte
for byte round 12's both times (44 of 44 in each dev45 copy, 38 of 38 in
each h4), 0 bars better, 0 worse (dev45 17,765 alone, 17,799 both, of
18,576; h4 16,375 and 16,414 of 17,067; u-snare-07 fails as before).  No
benchmark page draws a mark over a bar `drawn_bars` makes, or a framed
mark its text step would take out: they guard against harm and measure
nothing here.

**Scans** (the 15-piece finding sample, `read-r13bs`): all 15 files and
sidecars byte for byte round 12's (`robust`: crashed 0, pages failed 0,
missing-bars 20, bar-count 29, open doubts 1,057 over 31 pages).  No
`Errno` or `STARVED` in any sidecar or log of the round.

**Looked at** beside the page (each page rendered from the PDF, the
reading's bars listed): bk-121 line 2 (35-38, then D over the rest of 11:
on 39); bk-102 page 2 line 7 (111-113, J over the rest of 6 under 4/4: on
the rest); bk-054 page 2 line 8 (181-185, the G.P. bar, R over the rest of
4 in 3/4: on the rest, the file 7 low there as K and L are); bk-044 page 2
line 6 (91-96, the boxed 97 over the rest of 4: on it, line 101 opening
after); bk-004 page 3 line 5 (34 a bar of notes the file names, the rest
of 7, the boxed 42 over the rest of 8: on the rest; 34 is not written, its
bar is not in the file); bk-058 (D over the rest of 14 at a line head: on
35); bk-001 (boxed 18 and 32 at line heads: on 18 and 32); bk-064 page 2
(I at the head of line 3, after H's rest of 4 and a 2/4 bar); bk-164
page 5 (R over line 264's head, under "Everyone back to parts": on 264);
op-4 page 4 (T at the head of the third movement's first line).  Every
mark is where the page draws it.  Seen there and not this class: bk-112's
framed instrument changes ("BD", "timp.", "gl. sp.") beside circled
rehearsal numbers, and bk-164 page 5's treble clef at the vibraphone
entry on line 269.

**Left.**  `drawn.rehearsal_marks` takes a framed instrument change
("BD", "A2" on bk-112, bar 23 since before this round) for a mark: the
same shape test belongs there, unmeasured.  Marks over lines `drawn_bars`
does not give (bk-163's K and L on page 3's unproved line, written by the
text at 179 and 180, two adjacent bars); a mark over a printed bar the
file lacks and only names (bk-004's 34);
bk-004 page 8 (not lined up at all); op-6's 568, bk-060's 78 and bk-112's
BD (open doubts, other causes); the sidecar's `staff_text` items still
list a moved mark at its old bar (evidence only).  And round 12's list:
the unproved lines (473 printed bars), X3's empty bar 367, the clef with
15 over it, "Ped." for an 8vb line, two-bar repeat signs, the six
rest-and-notes places, bk-121 line 1's rest of 11 where 12 is printed.

## The reading campaign: results (2026-12-09)

Phase 3 of the plan (`docs/superpowers/plans/2026-12-09-reading-campaign.md`):
the code after rounds 7-13 (apps-merge 8fa3779, measured from its snapshot
b5eed51, whose `src` and `tools` are the same) held against round 0 (the
code with round 6 in: readings from d9e4c11, round-0 scorer ffb5194). No
reading code was changed in this phase. Each set is scored three ways where
it can be, because **the drawing grades its own pupil**: the bars the
drawing's reader writes are written to agree with it, and rounds 7-13
changed the scorer as well as the reader.

- *each round's own scorer*: round 0's reading scored by round 0's code,
  the final reading by the final code: what the rounds reported;
- *the same scorer*: both readings scored by the final code, so only the
  reading changed;
- *frozen*: both scored by round 0's code (`campaign\scorer-r0`).

Readings were made from cache (no engine ran) except where said. Ledger
lines "PHASE 3" in `D:\sheeets-work\campaign\ledger.md` hold every figure.

### Backup set, finding side (52 drawn and font-drawn pieces)

| | round 0, own | final, own | round 0, same scorer | final, same | round 0, frozen | final, frozen |
|---|---|---|---|---|---|---|
| measures | 7,673 | 7,861 | 7,673 | 7,861 | 7,673 | 7,861 |
| agree with the drawing | 4,605 | 6,457 | 5,839 | 6,457 | 4,605 | 4,902 |
| differ | 38 | 41 | 117 | 41 | 38 | 53 |
| could not be checked | 622 | 723 | 555 | 723 | 622 | 751 |
| not lined up | 2,408 | 640 | 1,162 | 640 | 2,408 | 2,155 |
| heads in agreeing bars | 11,626 of 12,181 | 14,961 of 15,404 | 13,379 of 14,234 | 14,961 of 15,404 | 11,626 of 12,181 | 12,378 of 12,953 |
| printed line heads on a line head of the reading | 458 of 754 | 593 of 819 | 485 of 819 | 593 of 819 | 458 of 754 | 544 of 754 |
| pieces at their last printed bar | 14 of 34 | 29 of 46 | 19 of 46 | 29 of 46 | 14 of 34 | 18 of 34 |
| measures off the last printed bar, summed | 234 | 130 | 312 | 130 | 234 | 107 |
| open doubts | 1,667 | 1,174 | | | | |

Measure by measure (`backup_set.py compare`, by bar number): of the
measures that agreed in round 0, 10 differ now under the final scorer and 5
under the frozen. Every one but one is on a piece where bars were put in
earlier on the page (rounds 7, 8, 10, 12), so its number now names another
bar; each round paired them by place and found none. The one is a bar where
round 9 writes the natural the page prints and the frozen scorer still
reads a flat (ruled on in round 9). One piece is farther from its last
printed bar under the final scorer (3 bars, ruled on in round 10); the
frozen scorer's four are its own misread last lines (round 7).

The reading changed on 32 of the 52 pieces. Under the same scorer agrees
rose on 27 and fell on none, differs fell on 17 and rose on 2, not lined up
fell on 20 and rose on 2 (bars put in on pages the scorer does not line
up), could not be checked rose on 11 (bars now lined up whose characters
or clef the drawing cannot name), and printed line heads on a line head
rose on 18 and fell on 2 (one numbers its pickup 0, ruled on in round 10;
one loses one head of 23 after round 11's cut, not looked into). The
largest gains (40-100 measures a piece) are pages of multi-bar rests with
no barline in the drawing (round 7) and pages where the first engine wrote
no line breaks (round 8). Under the frozen scorer agrees rose on 15 and
fell on 1 (the natural above), and not lined up rose on 10: the frozen
scorer cannot line up the bars put in.

### Held-out halves (totals only, never opened)

Half B was spent here, once; half A was spent at checkpoint A (after
round 9) and read again here for the record.

| | half B, round 0 | half B, final | half A, round 0 | half A, checkpoint A | half A, final |
|---|---|---|---|---|---|
| pieces (drawn) | 14 | 14 | 19 | 19 | 19 |
| measures | 3,247 | 3,255 | 2,721 | 2,738 | 2,848 |
| agree, frozen | 306 | 322 | 810 | 853 | 867 |
| agree, same scorer (final) | 428 | 468 | 1,138 | 1,249 | 1,283 |
| differ, frozen | 28 | 30 | 9 | 11 | 11 |
| differ, same scorer | 51 | 37 | 20 | 11 | 11 |
| not lined up, frozen | 2,860 | 2,849 | 1,537 | 1,394 | 1,270 |
| not lined up, same scorer | 2,668 | 2,556 | 1,225 | 1,034 | 900 |
| heads in agreeing bars, same scorer | 1,317 of 1,508 | 1,659 of 1,679 | 3,958 of 4,250 | 4,417 of 4,666 | 4,683 of 4,932 |
| line heads at printed number, frozen | 26 of 73 | 26 of 73 | 97 of 217 | 97 of 217 | 134 of 217 |
| line heads, same scorer | 33 of 161 | 57 of 161 | 103 of 228 | 103 of 228 | 145 of 228 |
| open doubts | 673 | 653 | 1,189 | 1,140 | 906 |

(Checkpoint A was scored by its own code, 7bd2686, in the "same scorer"
row.) Half B is the hard half: most of its measures are on pages the
drawing cannot line up at all, under any scorer, and rounds 7-13 moved
that by 4 %. On half A, rounds 10-13 (measured on it for the first time
here) kept the direction checkpoint A showed: not lined up down another
124 (frozen), line heads at their printed number 97 -> 134. Under the
frozen scorer differs rose by 2 on each half; held out, they cannot be
opened.

### The owner's eight parts

As the worker reads (Copisteria, three readings, the upload's file name as
`name`), round 0 against final:

| | round 0, own | final, own | round 0, final's scorer | final, frozen scorer |
|---|---|---|---|---|
| measures | 3,989 | 4,027 | 3,989 | 4,027 |
| agree | 3,607 | 3,841 | 3,681 | 3,734 |
| differ | 4 | 5 | 28 | 4 |
| could not be checked | 206 | 116 | 108 | 224 |
| not lined up | 172 | 65 | 172 | 65 |
| heads in agreeing bars | 9,249 of 9,302 | 9,634 of 9,691 | 9,406 of 9,523 | 9,407 of 9,460 |
| printed line heads on a line head of the reading | 387 of 470 | 423 of 470 | 387 | 423 |
| measures off the last printed bar, summed | 55 | 19 | 55 | 19 |
| open doubts | 303 | 201 | | |

Four readings changed and a fifth changed only in its doubts; three are
as they were (they already agreed with the drawing in 97 % of their
measures or more). Line heads at their printed number fewer on none.
The two parts that gained most are the two whose pages of rests the first
engine ran together, wrote without line breaks or dropped a line of.

With both engines (the second engine reads every page, three
preparations), final code only: there is no round-0 both-engine reading of
these parts. Read four at a time from copies of their work folders, about
17-49 minutes a part. Every measure's verdict is the one-engine reading's
under both scorers (agree 3,841, not lined up 65, line heads 423 of 470);
the open doubts go from 201 to 438, nearly all `not-checked` (+220: lines
where the two engines' staves could not be matched) and `engines-differ`
(+38). Audiveris wrote nothing on 11
pages of four parts, on every preparation, and those 11 are exactly the
pages Copisteria found no music on (front matter, a page with no staff).
Audiveris has failed on a different set of music pages each run under
memory pressure before (round 6); at four readings at once with about
30 GB of memory free it lost none.

### Engraved sets (a real answer key)

`tools/percussion_compare.py --bars`, clean pages, round 0 against final:

| set | mode | notes right, round 0 | final | bars better | worse | bars exact by place |
|---|---|---|---|---|---|---|
| tuning (`dev45-rr5`) | as the server reads | 17,765 of 18,576 | 17,765 | 0 | 0 | 2,168 -> 2,168 of 2,508 |
| tuning | both engines | 17,799 | 17,799 | 0 | 0 | 2,200 -> 2,200 |
| unseen (`h4-new3`) | as the server reads | 16,374 of 17,067 | 16,375 | 1 | 0 | 1,790 -> 1,791 of 2,351 |
| unseen | both engines | 16,414 | 16,414 | 0 | 0 | 1,806 -> 1,806 |
| **fresh-final** (29 pieces, read once, here) | as the server reads | 13,903 of 15,114 | 13,914 | 5 | 0 | 1,640 -> 1,645 of 2,176 |
| fresh-final | both engines | 13,943 | 13,950 | 3 | 0 | 1,668 -> 1,671 |

Fresh-final's round-0 figure as the server reads is round 0's code
(ffb5194) reading the same cache in a copy; its both-engine figure is the
overnight reading made with round 0's code before anyone scored the set.
No piece failed in any of the four fresh-final runs.

### Scans (robustness, no key)

`backup_set.py robust`, round 0 against final. The scans had been read
locally only for the 15-piece sample; the other 41 finding scans and the
17 held-out ones were read here first with round 0's code (engines run,
so the caches were made then) and then from those caches with the final
code.

| | pieces, pages | crashed | pages failed | `missing-bars` | `bar-count` | bars short of the printed numbers | open doubts |
|---|---|---|---|---|---|---|---|
| finding sample | 15, 31 | 0 -> 0 | 0 -> 0 | 20 -> 20 | 29 -> 29 | 197 -> 197 of 2,525 | 1,057 -> 1,057 |
| finding, the other 41 | 41, 80 | 0 -> 0 | 0 -> 0 | 39 -> 39 | 32 -> 32 | 441 -> 441 of 4,776 | 2,241 -> 2,241 |
| held-out | 17, 28 | 0 -> 0 | 0 -> 0 | 15 -> 15 | 8 -> 8 | 69 -> 69 of 1,744 | 1,119 -> 1,119 |

Every scan's MusicXML is byte for byte the same before and after: rounds
7-13 all work through the PDF's own drawing, which a scan does not have.

### The rounds, one line each

| round | class | gain (finding side, own scorer, unless said) |
|---|---|---|
| 7 | the multi-bar rest in the drawing's reading | not lined up 2,408 -> 1,027, agree +1,252 (frozen +51); owner parts unchanged |
| 8 | line breaks from the drawing where the first engine wrote none; the line-up steps over empty reading bars | agree 5,857 -> 6,049, not lined up 1,027 -> 824 (frozen 2,398 -> 2,251); an owner part 366 -> 398 measures of 410 |
| 9 | characters with no single name (one head for two values, a roll's strokes as characters, rare music-font characters) | could not be checked 851 -> 575, agree 6,049 -> 6,322; 30 owner bars rewritten as drawn |
| 10 | one-bar repeat signs the reading had no bar for, put in and written out | not lined up 824 -> 703, line heads 534 -> 561; 54 bars put in, 62 written out |
| 11 | a rest drawn in a bar of its own, run into a bar of notes, cut off | not lined up 703 -> 685; an owner part's missing bar written |
| 12 | a drawn line the first engine read nothing on | not lined up 685 -> 640; owner line heads 407 -> 423 of 470 |
| 13 | rehearsal marks lost or misplaced after the drawing placed them | 17 marks back on their printed bar on 11 works; no verdict changed |

On the engraved sets every round was 0 bars worse in all four runs.

### Rejected, and left

Each round's section has its own list. Left after round 13, largest
first: lines whose bar count the printed numbers do not prove (60 lines,
473 printed bars, no one cause); more staves found than the file has lines
(268 measures, several causes); the treble clef with 15 over it (81 bars,
one work); music drawn as outlines with no font (58 measures); "Ped." taken
for an 8vb line; two-bar repeat signs the first engine dropped; the places
where a rest and a bar of notes ran together and the bar lost heads (not
cut: which notes stood where is a guess). Rejected on the way: breaking a
line after a rest's first measure (round 8), lines from heads and rests
alone where three cuts fit (round 8), naming a lone character by where it
stands (round 7, measured wrong), resolving a page-wide doubt because one
line of it is whole (round 11). Not used: a round 14; phase 3 started
early instead.

### How much of the gain is the drawing grading itself

Measures that agree with the drawing, round 0 to final, three ways:

| set | each round's own scorer | same scorer (final) | frozen |
|---|---|---|---|
| finding side, 52 pieces | +1,852 | +618 | +297 |
| owner's eight | +234 | +160 | +127 |
| held-out half A | +473 | +145 | +57 |
| held-out half B | +162 | +40 | +16 |

So about two thirds of the gain the rounds reported is the scorer
changing: the final code, given round 0's own reading, already finds
5,839 measures agreeing where round 0's code found 4,605 (it lines up and
names more of the drawing). The reading's own gain is the middle column,
and the frozen scorer sees two fifths to four fifths of that (least on
the backup pieces, most on the owner's parts), mostly because it cannot
line up the bars that were put in. Two checks owe nothing to the drawing's
reader and agree with the middle column: the page's printed bar numbers
(line heads at their printed number 485 -> 593 of 819 under the final
scorer, 458 -> 544 of 754 under the frozen; measures off the last printed
bar 312 -> 130), and the engraved keys, which gained 1 note on the two
gate sets and 11 and 7 on fresh-final, with no bar worse anywhere. The
engraved sets cannot show more: their pages have none of the faults these
rounds fixed (drawn multi-bar rests, missing line breaks, dropped repeat
signs and lines, rehearsal marks), so on them the rounds can only prove
they did no harm, which they did not.

## The library opening, 2026-12-09 (0.7.0 and after)

The owner: "the library takes quite some time just to load all the pieces". Two halves, measured apart.

- **The server's list** (`GET /api/pieces`, 173 pieces): 1.2 s on pancake. `describe_piece` ran five queries and
  opened four connections a piece, and `versions` and `jobs` had no index on `piece_id`, so two of the five read the
  whole table. Now `describe_pieces` asks one query per kind over all pieces in one connection, with indexes
  `versions_piece` and `jobs_piece`: 1,064 -> 31 ms on a made library of 173 pieces (3 versions, 8 jobs, 20 markings
  each) on this PC; live on pancake after 0.7.0's deploy 1.2 s -> 0.10 s.
- **The tablet drawing the rows**: with the list already in memory, opening the library still took 1.06-1.22 s on the
  owner's tablet (1.38 s after a restart). A CPU profile put it in Svelte's attribute and prop work and the Lucide
  icons: 171 rows of nine icons. Rows are now drawn 24 first and 12 at a time in idle callbacks: a full screen in
  177-184 ms (873 ms after a restart, which includes the fetch), every row by about 1.8 s. A list kept from the last
  opening in this session is shown at once while a fresh one is fetched.

## Into Edit: the desk's page no longer hidden by content-visibility (2026-12-09, 0.7.1-beta.3)

The tablet's measuring run on 0.7.1-beta.2 (stress part, `actions=mode`):
into Edit 140-166 ms, back to Play 27-32. A trace of the press into Edit
(`tablet.mjs trace`) had one forced `UpdateLayoutTree` of **5,121 elements**
and a `Layout` of 5,772 of 6,201 objects, forced at Piece.svelte `toDesk`'s
scroll placement (it reads the page's size; the read only brings forward
what the next frame would do). With `timeline.invalidationTracking` the
invalidations named a dozen nodes, none with `subtree: true`: the browser
itself restyled the desk's page because it came out of
`content-visibility: hidden` (PageStack, the rule from 2026-12-08). Measuring
the page ahead (`Page.measure` lifted the rule for the measuring) did not
spare it.

A/B on the tablet, the rule overridden by a style put in through
`tablet.mjs eval`, two runs of five rounds each, alternated (ms, medians):

| | rule (as shipped) | no rule |
|---|---|---|
| into Edit | 145, 150 | 75, 76 |
| back to Play | 31, 30 | 41, 43 |
| turn (n 20) | 24, 23 | 28, 25 |
| into Check (one run each, put back on beta.3) | 51, 53 | 73 |
| write / undo | 517 / 57 | 548-588 / 54-57 (noise: the rule never applies in Edit) |

The rule is gone (beta.3 measured: into Edit 76 and 69, Play 42 and 43,
turn 27 and 29). Into Edit is now script 13 ms, style 7, layout 3, then one
frame of prepaint 11, paint 12, layerize 8. What the rule bought (Check 20
ms, the way back 12, a turn 2-4) is the desk's page prepainted, painted and
layerized with everything else when the stage changes: entering Check moves
the stage (its insets), so every frame there walks the desk's page too.
Getting that back means the desk's page out of the stage's subtree while it
rests, a larger change; not done. `Page.measure` no longer lifts anything,
and must never measure a page under `content-visibility: hidden` (heads
measured as boxes of nothing at 0,0).
