# Sheeets

Turn a scan of sheet music into a file you can edit — and tell you which bars
of it to check.

```console
$ sheeets transcribe scan.pdf -o piece.musicxml --workdir work/
  reading 2 page(s) with audiveris, 3 ways each (levels-fit25, levels-fit30, levels-fit20)
    page 1 read (levels-fit25)
    ...
24 measure(s) in 4 part(s) from 2 page(s), read by audiveris; 2 of 96 bar(s) to check;
two readings agree on 189 of 192
  musicxml: piece.musicxml
  doubts:   piece.doubts.json
  preview:  piece.preview.pdf  (repaired to engrave; not the product)
       3  readings-disagree
```

(That is a real run, on a generated four-part page: computer engraving, the
easiest input there is.)

That is the main thing this project does now. It also still does what it was
first written for — cutting one part out of a score (`extract`, `retype`,
below) — and those work as documented, but the direction is transcription:
any image or PDF in, the whole of its music out as **MusicXML**, which
MuseScore, Sibelius, Dorico and Finale all open.

## Download the app

**Sheeets 0.6.1.** Sheeets also runs as a server (`sheeets serve`, or the image
in [`docker/`](docker/README.md)) with an interface for uploading scans,
reviewing the doubts, editing, writing pieces of your own, and playing from
the result on a music stand.
Any browser can open it. The app is that same interface in a window of its
own, for a tablet on the stand or a desktop. Take the file for your system, or
browse the [release itself](https://github.com/Spillebulle/Sheeets/releases/latest)
for the notes.

| Your system | x86-64 | ARM64 |
|---|---|---|
| Android 7 and later | not built | [`.apk`](https://github.com/Spillebulle/Sheeets/releases/download/v0.6.1/sheeets-0.6.1.apk), also for 32-bit ARM |
| Windows 11, Windows 10 | [`setup.exe`](https://github.com/Spillebulle/Sheeets/releases/download/v0.6.1/sheeets-setup-0.6.1-x64.exe) | [`setup.exe`](https://github.com/Spillebulle/Sheeets/releases/download/v0.6.1/sheeets-setup-0.6.1-arm64.exe) |
| Debian, Ubuntu, Mint, Pop!_OS | [`.deb`](https://github.com/Spillebulle/Sheeets/releases/download/v0.6.1/sheeets_0.6.1_amd64.deb) | [`.deb`](https://github.com/Spillebulle/Sheeets/releases/download/v0.6.1/sheeets_0.6.1_arm64.deb) |
| Fedora, RHEL, openSUSE | [`.rpm`](https://github.com/Spillebulle/Sheeets/releases/download/v0.6.1/sheeets-0.6.1-1.x86_64.rpm) | [`.rpm`](https://github.com/Spillebulle/Sheeets/releases/download/v0.6.1/sheeets-0.6.1-1.aarch64.rpm) |
| Any other Linux | [AppImage](https://github.com/Spillebulle/Sheeets/releases/download/v0.6.1/Sheeets-0.6.1-x86_64.AppImage), one file with nothing to install | [AppImage](https://github.com/Spillebulle/Sheeets/releases/download/v0.6.1/Sheeets-0.6.1-aarch64.AppImage) |

The app needs a Sheeets server: it reads no scan itself. It asks for the
server's address the first time it starts. After that it keeps the whole
library on the device, so every piece opens with no network, and what you
change is sent when the server can be reached again. The editor
([`docs/editor.md`](docs/editor.md)) and reading a scan need the server. A server on another machine has to be reached over
`https://`. Keep it at the app's version or newer: one before 0.1.3 cannot lay
the engraving out for the app's screen.

On Android the app is drawn by Android System WebView, which has to be version
111 (2023) or newer; the Play Store keeps it so on most devices.
On Android, open the `.apk` and allow your browser or file manager to install
apps when asked. On Windows the setup program installs for you alone and asks
for no Administrator; it is not signed, so SmartScreen shows "Windows
protected your PC" the first time, and More info, Run anyway goes on. Windows
10 without the WebView2 runtime gets it fetched by the installer. On Linux
the `.deb` and `.rpm` pull in WebKitGTK 4.1, and the program they install is
`sheeets-app`, so that it does not take the name of the command line below.

From 0.1.2 the app tells you when there is a newer version and updates itself;
a `.deb` or `.rpm` gets the name of the file to download.

What has been run and what has not, how a release is cut, and what the app
leaves out: [`docs/apps.md`](docs/apps.md).

## Transcribing

`transcribe` reads every page with an optical music recognition engine (not
included — see "Installing an engine"), joins the pages part by part, and
writes three files:

- **`piece.musicxml`** — the music as it was read. Nothing musical is changed
  on a guess: a bar that does not add up is left not adding up, and bars the
  page numbers but the engine did not read are left out and reported, not
  filled with rests. Two things *are* corrected, both from what the page
  itself prints and both listed: the count over a multi-bar rest, and a time
  signature that nearly none of its own bars agree with.
- **`piece.doubts.json`** — every reason to distrust a bar, as data: which
  part, which staff, which bar, which page of the scan, what was seen, and
  what the alternatives are. This is the file an app would turn into
  questions.
- **`piece.preview.pdf`** — the result engraved by LilyPond, to put beside
  the scan. It is *not* the same as the MusicXML: bars that do not add up are
  padded or trimmed so the page can be set at all.

**How it decides what to doubt.** Four checks, and they catch different
things:

| check | catches | cannot catch |
|---|---|---|
| every bar is added up against its time signature | a note of the wrong length, a missed rest | a wrong pitch; a missing chord note |
| each page is read **more than once**, prepared differently, and the readings compared | wrong pitches, missing notes — anything two readings disagree on | a mistake every reading makes |
| a key signature or clef that changes for one system and changes straight back | a misread key signature, which puts a whole line a semitone out while every bar still adds up | a key misread the same way on every system |
| a new key first seen at the head of a system, with no change read on the line before | a change of key printed mid-line and missed, so the bars after it were read in the old key | a change that really falls on the line break (it is listed anyway, and costs a look) |

On a part that numbers its bars, the printed numbers are a fifth check: a
system that holds fewer bars than the numbers either side of it say is
reported as short, by how many. On a score the same numbers are compared with
the bars read and a difference is reported; nothing is changed.

With Copisteria installed the pages are read twice, and each bar the two
readings hold differently is listed with the other version. `--thorough` lets
Audiveris read every page as well: about three times as long, more of the wrong
bars found in scanned piano music, and many more right ones listed. A staff or
a whole file it did not read is then listed as not checked and counted
(`readings.bars_unchecked` in the sidecar); it is never passed as though it had
been compared.

Two things are read off the page separately from the notes. **Rehearsal
letters** on a single-staff part are found by their boxes and put on the bar
that starts under the box; a letter over a place the file has no bar for is
left out and named in the doubts. (Measured on one part whose PDF says where
its marks are, read as a picture: 23 letters, all on their bar, where counting
barlines had 11 of 18. Letters past Z are not read.) **Text** — titles, names, words beside the staff — is kept as the
engine read it, which is often wrong, and listed in the doubts for reading
through; words that were read as lyrics under an instrumental part (usually
the publisher's imprint) are pointed at bar by bar rather than deleted.

**A PDF that was exported from a notation program and never printed** is
more than a picture: its file says where every character and line is. From
that, on such pages only, rehearsal marks, hairpins (also the ones broken over
a line end), cross and diamond noteheads, fermatas over rests and double
barlines are written as the page draws them, each listed in the doubts. Tried
on two real parts, both from one notation program, and on the benchmark's own
engravings; a PDF from another program may draw these differently, and then
they are left as the engine read them. A scan gets none of this.

Where the main reading of a bar cannot be right (it does not add up) and
another reading can, the other reading is used and the bar is still listed.
`--readings 1` turns the second check off and is three times faster.
`--readings 5` is for small print on a poor scan: about two points more of
the notes on the hardest generated case, half a point overall, for two thirds
more time and a longer list.

**How accurate is it?** Measured, on generated music whose every note is
known (`tools/roundtrip.py`: sixteen pieces, 4,831 notes, 1,136 bars — single
lines, piano, a quartet, a nine-part score, triplets, slurs and dynamics, a
change of key and metre):

| the page | notes exactly right, one plain reading | with the default three readings | bars still wrong, and how many of those are in the list to check |
|---|---|---|---|
| clean PDF | 96.4 % | 99.2 % | 12 of 1,136; all 12 listed |
| simulated flatbed scan | 94.5 % | 97.5 % | 48; 45 listed |
| simulated photocopy | 84.7 % | 97.8 % | 38; 37 listed |
| simulated phone photograph | 82 % of fourteen pieces; two not read at all | 93 % of the same fourteen | small print is not readable: one piece failed, one came back half wrong |

**Read those as a ceiling, not a promise.** The benchmark is clean computer
engraving — no second voices, no lyrics, no handwriting — degraded by blur,
grain and tilt, which is kinder than real paper. The last column matters as
much as the percentage: a wrong bar that is *not* listed is one nobody will
be asked about, and there are some on every input but the clean one.

The weakest thing measured is **small print in a degraded image**: four
parts on small staves come back 97.5 % right from a PDF and 86–89 % from a
simulated scan or photocopy of it. A PDF can be rendered again at any size;
a scan has only the pixels it has.

On the real scans this project is tested against, every case but one is
percussion or timpani and nobody has written down the right answer note by
note, so there is **no accuracy figure for real paper at all**. What has been
run on real paper is listed under "What is verified, and what is not".

**The words round the music** — title, subtitle, composer, arranger, author
of the words, the part's name, the copyright line, a dedication, each
movement's heading and where it starts — are read off the page by
`front_read.py` (a PDF's own text where it has any, tesseract otherwise) and
written into the MusicXML where they were surely read; anything else read is
listed as a doubt with the words as a suggestion, and nothing is tidied or
guessed. `docs/front-matter.md` says where each is in the file and how to
hide it; `tools/frontmatter.py` scores the reading on engraved pages whose
words are known. Those figures are a ceiling like the ones above. On ten real
first pages, checked by reading each page, nothing wrong was written for a
title, a name or a part, and one copyright line went in with two characters
misread; what real paper costs is that more is *offered* than written
(`NOTES.md`, "Front matter"). Not read: a title drawn as artwork, anything
handwritten, a name set at an angle, a cover page with no music on it.

**The words above and below the staff** — tempo words and metronome marks,
"rit.", how to play, changes of instrument — are written at their bars, from a
PDF's own text where it has any and otherwise read off the picture. Off a
picture only words from a closed list and metronome marks are written, and
only where two readings agree; any other words are offered, with their bar. On
pages whose words are known this wrote nothing wrong from a clean picture or a
simulated scan or photocopy of one real part, and about two thirds of what is
printed there; on 11 pages of four real parts, checked by reading the pages,
26 texts were written and all 26 were right. A phone's picture of small print
gets half, and loses most metronome marks (`NOTES.md`, "Words off a scan").

Things the engine does not read and that are therefore simply absent from the
output, with nothing to flag: **trills**, rehearsal letters on a full score,
some of the text printed beside the staff, and anything handwritten.

## Cutting one part out of a score

You have a conductor's score as a PDF — twenty staves to a page, one system per
page — and you want the percussion line on its own, big enough to play from.
Sheeets finds the staves, takes the one you asked for off every page, cuts each
system at its barlines into pieces that fit the paper, and lays them out as a
part.

```python
from sheeets import extract_part

extract_part("score.pdf", part="bottom", pages="3-", out="percussion.pdf")
```

```console
$ sheeets inspect score.pdf --pages 3-
score.pdf: rendered at 300 dpi
  p3: systems=1 staves=[19] space=10.6px (0.90mm) skew=+0.24deg
  p4: systems=1 staves=[19] space=10.9px (0.92mm) skew=+0.35deg
  ...
  total staves: 513

$ sheeets extract score.pdf --part bottom --pages 3- -o percussion.pdf \
      --name "Optional Percussion" --title "Ruslan and Ludmila · Overture"
Optional Percussion: 81 piece(s) from 27 page(s) -> percussion.pdf
```

## Install

```console
pip install -e .          # numpy, pillow, pymupdf, scipy
pip install -e .[dev]     # and pytest
```

## Choosing the part

`--part` (or `part=`) takes:

| spec | means |
|---|---|
| `bottom`, `top` | the last or first staff of each system |
| `-1`, `-2`, `17` | by position; negative counts from the bottom, as in Python |
| `17..18` | a run of staves, for a part printed on two |
| `all` | every staff — which is how an already-extracted part passes through |
| `name:Perc` | match the printed instrument label (needs `tesseract` on PATH) |

The reliable way to find the index is to look:

```console
sheeets inspect score.pdf --pages 3 --overlay out/
```

writes the page with every staff boxed and numbered from the top *and* from the
bottom, so you can read the number off the instrument you want. `--labels out/`
writes the label column beside each staff as its own small image, which is the
same answer without OCR.

`name:` reads the labels instead, and it is tolerant: on the score this was
built against the nineteen names come back carrying the staff's own bracket and
the odd stray tick — `". Timpani ["`, `"_y Eb Bass -~"` — and the comparison is
on letters alone, so `name:Timpani`, `name:Euphonium` and `name:Percussion` all
land on the right staff. The staff that matched is remembered, so a score that
prints its names on the first page only still works, and a 27-page score costs
nineteen OCR calls rather than five hundred. It is still a convenience: check
it with `--overlay` before trusting a part to it.

## Output

The suffix of `--out` decides the format:

- **`.pdf`** — the part, laid out to be played from. `--staff-mm` sets how big
  (1.75 mm between staff lines is a normal engraved part; the score it came from
  is nearer 0.9 mm), `--page`/`--landscape`/`--margin-mm`/`--gap-mm` set the
  paper, `--show-sources` prints the source page number beside each system.
- **a folder** — one PNG per piece, named in playing order.
- **`.json`** — the geometry: every staff found, every band cropped, every cut
  made, in pixels plus the dpi to turn them into millimetres. This is the seam
  for anything that wants to edit or re-run the layout.
- **`.musicxml`** — needs an optical music recognition engine, which Sheeets does
  not include. See "Retyping" below; without one it fails with a sentence saying
  so rather than writing an empty file.

## Retyping: fresh files rather than a cropped scan

`extract` gives you the scan, cut up and enlarged. `retype` gives you *new*
sheet music: the part is read by an optical music recognition engine and set
again by LilyPond, so the output is clean vector notation with no scanner grain,
and a MusicXML file you can open in MuseScore, Sibelius or Dorico and edit.

```console
$ sheeets engines
optical music recognition:
  [yes] audiveris
  [no ] external
  [yes] oemer
engraver:
  [yes] lilypond GNU LilyPond 2.24.3

$ sheeets retype score.pdf --part bottom --pages 3- -o fresh.pdf \
      --name "Optional Percussion" --workdir work/ --report proof.json
```

**Read the report before you play from it.** Recognition is the one part of this
that guesses, and it guesses plausibly, so the run checks itself and tells you
where to look:

- every measure is added up against its own time signature — one that does not
  add up is wrong, no argument;
- the number of bars the *source* holds is worked out before any recognition
  happens, and compared with the number of measures that came back.

```
Optional Percussion: 402 measures read by audiveris, 414 bars counted in the
scan, 8 measure(s) that do not add up — needs proofreading
  score page -> measures (bars seen in the scan / measures read):
    p3      1-13   (23 / 13)
    p16   204-221  (18 / 18)  4 suspect
  measures to proofread: 211(p16), 218(p16), 219(p16) …
```

So a flagged bar is never just a number: it comes with the page of the score it
came from, which is what makes fixing it quick.

**If the source is a part, it is checked against what it prints about itself.**
An engraved part numbers the first bar of every system, and puts a count over
every multi-measure rest. Those two numbers together say exactly how many bars
each system holds — including the ones hidden inside a rest, which is the thing
recognition is worst at. Sheeets reads them and makes the recognition agree:

```
403 bars, from the bar numbers printed on the part (21 of 22 systems carry one)
  page 1 system 6: one multi-bar rest could not be read; the bar numbers make it 24
  page 1 system 6: a multi-bar rest read as 4, the page prints 34
  page 1 system 6: bar 5 is a 24-bar rest on the page and was not read as one — put back
  page 1 system 1: 3 bar(s) the page has and the recognition does not; put in
                   as rests so the numbering stays right — proofread them
```

On a publisher's timpani part of a 401-bar overture that is the difference
between 255 measures and 402: Audiveris had dropped the tens digit off every
two-digit rest count, and nothing inside the MusicXML could show it. Every
change is listed, and where the bars cannot be recovered they still go in as
rests — a part whose bar numbers do not match the conductor's score is no use
at a rehearsal, so the numbering is kept and the bad bars are named.

**Installing an engine.** Neither is bundled. Audiveris is much the better of
the two and takes a build; these are the steps that worked here (Ubuntu 24.04):

```console
sudo apt install openjdk-21-jdk tesseract-ocr tesseract-ocr-eng lilypond
git clone https://github.com/Audiveris/audiveris && cd audiveris
git checkout 5.6.3          # master needs Java 25; 5.6.3 builds on 21
./gradlew :app:installDist
export SHEEETS_AUDIVERIS=$PWD/app/build/install/app/bin/Audiveris
export TESSDATA_PREFIX=/usr/share/tesseract-ocr/5/tessdata
```

oemer is one command — `pip install oemer` — but it needs `numpy<2` and
`onnxruntime==1.16.3` alongside it, so give it its own virtualenv and point
`SHEEETS_OEMER` at that. `sheeets engines` then says what it can see.

**Which engine, and what to feed it.** Two are wired up: `oemer` (pip install,
neural, quick to set up) and `audiveris` (Java, has to be built, much better).
Neither ships with Sheeets. By default the engine is handed **the original score
pages** and the wanted part is picked out of its answer by staff position —
Audiveris reads a nineteen-stave system as nineteen parts, and each keeps its
own clef. `--read-from part` hands it the extracted part instead, which sounds
simpler and reads worse: the draft's lines are pieces of systems, so most begin
mid-phrase with no clef.

`--jobs 3` reads three pages at once (the engines are subprocesses, and a
nineteen-stave page takes Audiveris about four minutes). `--workdir` keeps the
page images and the per-page MusicXML; `--reuse` then skips recognition and
re-does only the joining, checking and engraving, which turns a repeat run from
an hour into seconds.

Because recognition in score mode is *per page* and the part is chosen
afterwards, a second part from the same score costs nothing:

```console
sheeets retype score.pdf --part -2 -o timpani.pdf --workdir work/ --reuse
```

`--proof proof.pdf` writes the scan of every page whose bars were flagged, with
the measure numbers to look at. The loop is: read the flag, look at the bar in
the proof sheet, correct it in the MusicXML, done.

**The whole process, start to finish:**

```console
sheeets inspect score.pdf --pages 3 --overlay out/     # which staff is the part
sheeets extract score.pdf --part bottom --pages 3- -o part.pdf     # faithful
sheeets retype  score.pdf --part bottom --pages 3- -o fresh.pdf \
        --workdir work/ --jobs 3 --proof proof.pdf --report report.json
```

The extracted part is finished work; the retyped one is a draft with a list of
what to check.

## A book with every part in it

Band libraries often hold one PDF per piece with every player's pages inside
it, one after another. `sheeets parts` finds the boundaries:

```console
$ sheeets parts book.pdf --split parts/
book.pdf: 20 part(s), title read as 'rulebritannia'
  p1   1-3          3 page(s)  Soloist
  p4   4-4          1 page(s)  Soprano
  p5   5-6          2 page(s)  Solo Cornet
  ...
  p27  27-28        2 page(s)  Bass Eb
  p29  29-30        2 page(s)  Bass Bb
  p31  31-31        1 page(s)  Percussion
  wrote 20 file(s) to parts/
```

It works off the **title**: every part's first page carries it at the top next
to that player's name, and no continuation page does. The title is found as the
longest run of letters that recurs across the headers, compared letters-only so
that "RULE BRITANNIA." and "RULE B RITANNIA”" are the same string. Where OCR
truncates it, two weaker signals make up the difference — enough of the title
to be unmistakable, and a line that *begins* with a player's name.

`--split DIR` writes one PDF per player; `--manifest FILE.json` writes the same
list as fleet cases, so a book can be added to a test fleet in one command.
Either way you can also skip the splitting entirely and pass `--pages 5-6`
straight to `extract`.

## How it works

Six stages, each replaceable, wired together in `pipeline.py`:

| stage | module | contract |
|---|---|---|
| read | `sources.py` | `PageSource` → greyscale pages at a dpi |
| find staves | `detect/projection.py` | `StaffDetector` → `DetectedPage` |
| group | `layout.py` | staves → systems |
| choose | `select.py` | `PartSelector` → which staves are the part |
| crop | `crop.py` | staff + neighbours → a band on the page |
| reflow | `reflow.py` | band + barlines → pieces that fit the paper |
| write | `export/` | `Exporter` → PDF, images, JSON, MusicXML |

and, for retyping, three more:

| stage | module | contract |
|---|---|---|
| recognise | `recognize/` | `Recognizer` → MusicXML per page |
| join and check | `score_xml.py` | merge, repair, add up every bar |
| engrave | `engrave.py` | MusicXML → a fresh PDF, via LilyPond |

`transcribe` uses none of the first table — the engine finds the staves
itself — and is wired in `transcribe.py`:

| stage | module | contract |
|---|---|---|
| prepare the page | `render.py` | a page → the same page with the lighting divided out, at a chosen staff size; several preparations per page |
| recognise | `recognize/` | each preparation → MusicXML |
| check against the page | `barnum.py`, `reconcile.py` | printed bar numbers and rest counts, on a part that has them |
| compare and vote | `notes.py`, `transcribe.combine` | readings lined up bar by bar; only a bar that adds up may vote |
| doubt | `transcribe.py` | everything uncertain → `.doubts.json` |

The detector works on the ink: keep pixels that sit in a long horizontal run,
label what survives, keep the components that are wide and thin, fit a line to
each, take the median slope as the page's skew, rotate the page flat, then find
groups of five evenly spaced lines. `NOTES.md` has the measurements behind every
threshold, and the four traps that cost real time.

## Extending it

Nothing in the pipeline knows about the others' internals, so:

- **another detector** — implement `detect(page) -> DetectedPage` and
  `detect.register("mine", MyDetector)`. A model-based one would slot in here.
- **another output** — implement `write(extraction, path, **options)` and
  `export.register("mine", MyExporter())`.
- **a single part as input** — `--part all` treats every staff on the page as
  the part, so a part PDF passes straight through to the exporters (or to a
  recogniser).
- **another OMR engine** — implement `recognize_page(image, out_dir) -> Path`
  and `recognize.register("mine", MyEngine())`. Anything that reads a folder of
  images and writes MusicXML needs no code at all:

  ```console
  export SHEEETS_OMR_COMMAND="my-omr --in {input} --out {output}"
  sheeets retype score.pdf --part bottom -o fresh.pdf --engine external
  ```

  The two engines that are wired up are found the same way, by environment
  variable: `SHEEETS_AUDIVERIS` and `SHEEETS_OEMER`.

## What is verified, and what is not

**Measured, against a real 29-page scanned brass band score** (Glinka/Lorriman,
*Ruslan and Ludmila*, 300 dpi, spiral bound, pages scanned alternately upside
down):

- 19 staves found on all 27 music pages, no page short and none over.
- Staff spacing 10.6–11.0 px, skew ±0.03 to 0.59 degrees, corrected on every
  page; the deskew's direction is checked by re-measuring, not assumed.
- The bottom staff (Optional Percussion) extracted from all 27 pages into an
  8-page part, cut at barlines, at 1.75 mm staff size.
- The Timpani staff (`--part -2`) extracted and compared bar for bar against the
  publisher's own Timpani part: same clef, same opening, same music.

**Measured, over a fleet of ten real scans** — a bound score, a clean part, two
photocopies, a crooked scan, a born-digital drum-kit part, three parts stacked
on one page, a hand-copied manuscript and a 32-page book holding every part in
turn. Every staff on every page is found, and the book is split into its twenty
parts by name. The music is copyright and is not in this repository; see
`FLEET.md`.

**Measured, for the retype** — one piece read three ways:

| | Optional Percussion, from the score | Timpani, from the score | Timpani, the publisher's part |
|---|---|---|---|
| measures read | 402 | 402 | 402 |
| that do not add up | 41 (10 %) | 8 (2 %) | 6 (1.5 %) |
| rehearsal marks recovered | A–O, all fifteen | A–O | none readable |

The piece is 401 bars. Two of those columns are the same instrument read two
ways — the score's timpani staff and the publisher's own printing of that part
— and they agree at 402 measures. The third is the harder job on the same page:
percussion is two voices of unpitched noteheads with nothing to check a pitch
against, and it comes out at five times the error rate.

**Measured against a real answer key** — 100 piano systems cut from real scans
of 19th-century songs (the public OLiMPiC set), three readings: 3,044 of 5,691
notes exactly right, F1 **0.57**, median system 0.60. That is one kind of
music, one system at a time. It is the only note-for-note figure on real paper
here, and it is far below the generated figures quoted above.

**Percussion, engraved and read back** — 45 single-part pieces from a public
collection, F1 with three readings, clean input. This is a ceiling, like the
generated figures: drum kit 0.90, timpani 0.90, marimba 0.91, vibraphone 0.84,
xylophone 0.81, glockenspiel 0.79, snare 0.76, bass drum 0.16 (0.51 from a
photocopy; the engine splits these parts up by misread labels). Unpitched notes
are scored by rhythm and place on the staff, not by the shape of the notehead.
A page gets the engine's drum reading only if every staff on it has a
percussion clef, so a drum staff inside a full score is not helped. On a real
drum-kit part that reading brought the x-noteheads back and the rhythms stayed
wrong in most bars.

Noteheads are now read off the page as well: a cross or a triangle (point
down) is written only where the second engine has that head on the same line,
and otherwise listed with the head offered. A staff that prints a single line
is read with four lines drawn round it and written back as one line; on five
engraved one-line snare pieces nobody had tuned on, that took 1 note of 1,333
to 849. **No real one-line staff has been through it.**

**Run, but not verified, for `transcribe`** — eight of the fleet's real scans,
three readings each. There is no answer key for any of them, so what follows
is how much of its own output each run doubts, not how right it is:

| the page | measures | bars listed to check | two readings agree on |
|---|---|---|---|
| a publisher's timpani part | 393 (the page numbers 402; three systems reported short) | 13 | 783 of 786 |
| a crooked scan of a part | 104 (the page numbers 117; one system reported short) | 6 | 207 of 208 |
| four pages of the 19-stave score | 54 in each of 19 parts | 76 of 1,026 | 1,711 of 1,805 |
| a born-digital drum-kit part | 68 | 59 | 88 of 136 |
| a photograph of a part | 88 | 76 | 82 of 176 |
| a photocopy of a photocopy | 84 | 79 | 20 of 168 |
| a hand-copied manuscript | 103 | 92 | 69 of 195 |
| three parts stacked as one system | 322 in each of 3 | 661 of 966 | 1,258 of 1,981 |

Three of those are something a person could correct from the list. Five are
not read: when two readings of a page agree on a fifth of its bars, the list
of bars to check is most of the piece.

**Not verified:**

- **Any note of any real page from `transcribe`.** The figures in
  "Transcribing" are from generated music. Until some real pages are
  transcribed by hand to compare against, nothing here says how accurate it
  is on paper.
- Any other score. One publisher, one engraver, one scanner.
- Handwritten or very old engraving; pages with a curl rather than a tilt (the
  deskew is one angle for the whole page).
- The retype on anything but those two parts. Detection is good on all ten
  fleet cases; recognition has been measured on two.
- Rehearsal marks on a part rather than a score. On the one part tried, none
  could be read with confidence, and the app says so instead of inventing them.

## A note on copyright

Scores are usually somebody's copyright. Sheeets is for making a part from music
you already have the right to use — your own scans, your band's library, public
domain editions. It keeps no copy of anything: no score is committed to this
repository, and the tests draw their own synthetic pages (`tools/make_fixture.py`).

## The sounds it plays with

Playback uses recordings of real instruments that their makers give away: the
Versilian Community Sample Library, VSCO 2 Community Edition, Virtuosity Drums,
Big Rusty Drums, Swirly Drums, FreePats World Percussion and Body Percussion
(all CC0), Ethan Winer's SoundFonts, jSteelDrum, the University of Iowa Musical
Instrument Samples, and single recordings from Freesound. The wind machine is by
[YleArkisto](https://freesound.org/people/YleArkisto/sounds/455592/)
([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)), shortened and evened
out. `tools/make_sounds.py` says where each one comes from and cuts them to size.

## Tests

```console
python -m pytest          # 1,986 tests, no score and no OMR engine required
```

## Licence

GPL-3.0-or-later; see `LICENSE`. That covers this code and nothing else — the
music you put through it is yours or somebody else's, and the section above
says what that means in practice.
