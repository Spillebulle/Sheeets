# Front matter: where it is in the file, and how to hide it

A contract for anything that draws or converts a Sheeets MusicXML file: the
viewer, an exporter, another program.  The code that keeps it is
`src/sheeets/front_matter.py` (pure functions over a tree; `describe(tree)`
returns everything below as a dictionary).  The reading that fills it is
`src/sheeets/front_read.py`; how well it reads is in `NOTES.md`, "Front
matter".

Front matter is the words round the music: title, subtitle, composer,
arranger, author of the words, the part's name, the copyright line, a
dedication, each movement's heading and the tempo word over its first bar.
None of it is music.  Removing any of it changes no note, no bar count and no
bar's index.

## 1. One item, two places

Each item is kept **as printed** and **as what it is**.

| item | as printed: `<credit>` with this `<credit-type>` | as what it is |
|---|---|---|
| title | `title` | `<work><work-title>` |
| subtitle | `subtitle` | (nothing else: the credit is the carrier) |
| composer | `composer` | `<identification><creator type="composer">` |
| arranger | `arranger` | `<identification><creator type="arranger">` |
| words by | `lyricist` | `<identification><creator type="lyricist">` |
| copyright line | `rights` | `<identification><rights>` |
| part / instrument | `part name` | `<part-list><score-part><part-name>`, only in a file of one part |
| dedication | `dedication` | (nothing else) |

```xml
<score-partwise>
  <work><work-title>Nocturne</work-title></work>
  <identification>
    <creator type="composer">Edvard Solheim</creator>
    <creator type="arranger">J. P. Whitcombe</creator>
    <rights>(c) 2019 Example Editions</rights>
  </identification>
  <credit page="1">
    <credit-type>title</credit-type>
    <credit-words justify="center" halign="center" valign="top">Nocturne</credit-words>
  </credit>
  <credit page="1">
    <credit-type>arranger</credit-type>
    <credit-words justify="right" halign="right" valign="top">arr. J. P. Whitcombe</credit-words>
  </credit>
  …
  <part-list>…</part-list>
```

Rules:

- **At most one `<credit>` per `<credit-type>`**, each with exactly one
  `<credit-words>`, whose text is the words *exactly as the page prints
  them*: case, punctuation, and "arr." or "Words by" where the page has them.
  A title set on two lines is one string, its lines joined by a space.  One
  player's instruments listed under each other are one part name, the lines
  joined by ", ".  Those two joins are the only thing the reading changes.
- The `<creator>` holds the **name** without those words ("J. P. Whitcombe");
  the credit holds the line ("arr. J. P. Whitcombe").  For a person's own
  entry the two are the same.
- `page` is the page of the scan the words were read from (1-based).  There is
  no `default-x`/`default-y`: the file has no `<defaults>` to measure them
  in.  `halign` and `valign` say which corner of the page (`left`/`center`/
  `right`, `top`/`bottom`).  The exact box, as fractions of the page, is in
  the sidecar (section 4).
- A field that is absent is absent in both places.  Nothing is invented: a
  file whose page prints no composer has no composer.
- Root-level `<movement-title>` and `<movement-number>` are **not** written by
  Sheeets (movements are marked at their bars, section 2).  A file from
  another program may carry them; `front_matter.fields` reads a
  `<movement-title>` as the title only when there is no `<work-title>` and no
  title credit.

### To hide an item

Remove both carriers from a copy of the tree before drawing it:

| hide | remove |
|---|---|
| title | `credit[credit-type='title']`, `work/work-title` |
| subtitle | `credit[credit-type='subtitle']` |
| composer | `credit[credit-type='composer']`, `identification/creator[@type='composer']` |
| arranger | `credit[credit-type='arranger']`, `identification/creator[@type='arranger']` |
| words by | `credit[credit-type='lyricist']`, `identification/creator[@type='lyricist']` |
| copyright | `credit[credit-type='rights']`, `identification/rights` |
| instrument | `credit[credit-type='part name']` (and, to hide the name beside the first staff, set `print-object="no"` on `part-name`; do not delete it, a `score-part` needs one). **A renderer should not draw both**: in a file of one part whose `part-name` is the text of the `part name` credit, the label beside the first staff repeats the heading; the viewer leaves the label off (`viewer.one_name`) |
| dedication | `credit[credit-type='dedication']` |

`front_matter.set_field(tree, role, "")` does exactly this for one role
(`title`, `subtitle`, `composer`, `arranger`, `lyricist`, `part`, `rights`,
`dedication`), except that it leaves `part-name` alone.

Measured with the Verovio the server draws with (6.4.1, `header: auto`): the
page header is built from the `<credit>` elements by their `halign`/`valign`,
one line each, and the MEI head takes `work-title`, the three creators and
`rights`.  Removing a credit removes its line and nothing else.

## 2. Movements

A movement is marked **inside its first bar**, in **every part**, as the first
thing after the bar's `<print>` and `<attributes>`:

```xml
<measure number="1">
  <print new-system="yes"/>
  <grouping type="start" member-of="movement">
    <feature type="number">II</feature>          <!-- as printed; absent if none -->
    <feature type="title">II. Andante</feature>  <!-- the whole heading as printed; absent if none -->
  </grouping>
  <direction placement="above" id="movement-title-2">   <!-- first part only, and only if there is a heading -->
    <direction-type><words font-weight="bold" relative-y="40">II. Andante</words></direction-type>
  </direction>
  <direction placement="above" id="movement-tempo-2">   <!-- first part only; only where the reading put a tempo word in -->
    <direction-type><words font-weight="bold" font-style="normal">Andante</words></direction-type>
  </direction>
  <note>…
```

- **The boundary is the `<grouping type="start" member-of="movement">`.**  A
  movement runs from that bar to the bar before the next such mark, or to the
  end.  `front_matter.movements(tree)` returns
  `[{"measure": 12, "number": "II", "title": "II. Andante"}, …]`, `measure`
  being the 0-based index of the bar among its part's `<measure>` elements.
- **Bars before the first mark** belong to an unnamed first movement.  A file
  with no mark is one movement.  The first movement is marked (at bar index 0)
  only when the page prints a heading for it.
- **`<grouping>` is a standard MusicXML element** that Verovio, LilyPond's
  converter and MuseScore ignore when drawing.  A program that drops it on a
  round trip leaves the visible heading (the `<direction>`) behind, so the
  loss is of the *mark*, not of what the player sees.
- **The drawn heading** is the `<direction>` whose `id` starts with
  `movement-title-`; the number after it is the movement's place in the
  order of marks (1-based) and is rewritten whenever a mark is added, moved
  or removed (`front_matter.renumber`).  A tempo word *the reading added* at a
  movement's first bar has an `id` starting `movement-tempo-`.  A tempo the
  engine read itself is an ordinary `<direction>` with no id.
- **Bar numbers are not touched.**  Where the page restarts its numbers at a
  movement, `measure/@number` restarts too; where it runs on, it runs on.
  Address a bar by its index, never by its number.
- The mark is in the bar, so it goes where the bar goes: `edits.py` moves it
  to the next bar when its bar is taken out, keeps it on the first bar when a
  bar is put in before it, and does not copy it when a bar is written again.

### To hide movement headings

Remove every `direction[starts-with(@id, 'movement-title-')]`.  Keep the
`<grouping>`: it draws nothing.  (To hide the tempo words the reading added,
remove `direction[starts-with(@id, 'movement-tempo-')]`; that is not front
matter in the sense of the display options and is normally left.)

### Each movement on a new page, or movements running on

The file does not say which: it says where each movement starts.  For a
renderer:

- **New page per movement**: at every bar that carries the mark and is not
  bar index 0, set `new-page="yes"` on the bar's `<print>` in every part
  (make a `<print>` as the bar's first child where it has none), on a copy.
  With Verovio, that needs `breaks: "encoded"` or `"smart"` to be honoured.
- **Movements run on**: at those bars remove `new-page` from the `<print>`
  (leave `new-system="yes"`: a movement does start a line on every page
  seen so far) and remove nothing else.
- To set a heading as a centred line between systems instead of words over
  the first bar, remove the `movement-title-` direction and draw the
  `title` feature yourself, or split the copy into one tree a movement at
  the marks and give each its heading as a `title` credit.  Splitting is
  safe at these bars and only there: `front_matter.movements` gives the
  indices, and every part has the same bars.

## 3. What reads and writes it

- `front_matter.fields(tree)` → `{role: text}`, each item as what it is.
  It answers for a file from any program: it falls back from the element to
  the credit, reads `creator type="poet"` as the lyricist, and a single
  part's `<part-name>` as the instrument unless it is a name an engine
  writes for want of one ("Voice", "Part 1", "MusicXML Part").
- `front_matter.printed(tree)` → `{role: text}`, each as printed (the credit).
- `front_matter.movements(tree)` as above.
- `front_matter.describe(tree)` → `{"fields", "printed", "movements"}`.
- A person's change is an operation of `edits.py`, replayed and recorded
  like a changed note:
  `{"op": "front", "field": "<role>", "text": "…"}` (empty text takes the
  item out) and `{"op": "movement", "measure": i, "title": "…", "number":
  "…"}` to start or rename one, `{"op": "movement", "measure": i, "to": j}`
  to move it, `{"op": "movement", "measure": i, "remove": true}`.
- `notes.py` reads only notes and is blind to all of it.

## 4. The sidecar

`score.doubts.json` gains a `front_matter` block, `null` where nothing was
read (a single-engine sub-reading, an import):

```json
"front_matter": {
  "fields": {
    "title": {"text": "Nocturne", "page": 1, "box": [0.39, 0.047, 0.60, 0.07],
              "confidence": 0.92, "source": "ocr", "written": true},
    "arranger": {"text": "arr. J. P. Whitcombe", "name": "J. P. Whitcombe", "…": "…"}
  },
  "others": [{"text": "Edition Nordheim", "why": "at the left margin, with no word saying what it is", "…": "…"}],
  "movements": [{"page": 1, "system": 3, "measure": 12, "number": "II", "title": "II. Andante",
                 "tempo": "Andante", "first": false, "cues": ["a numbered heading", "a wider gap above it"],
                 "confidence": 0.91, "source": "ocr", "box": [0.44, 0.41, 0.56, 0.42], "written": true}],
  "pages": [{"page": 1, "systems": 10, "part": "Clarinet in Bb 1", "source": "ocr"}],
  "warnings": [],
  "stated": {"fields": {}, "printed": {}, "movements": []}
}
```

- `box` is `[x0, y0, x1, y1]` as fractions of the page's width and height.
- `source` is `"pdf-text"` (the PDF carried the words; exact) or `"ocr"`.
- `written` says whether the item went into the file.  An item read and not
  written (`written: false`) is also an open doubt of kind `front-matter`
  whose suggestion is the text; a written one is a resolved doubt.
- `spelled`, on a title that was not surely read: the same words as the
  upload's file name spells them (`front_read.in_name`: what was read is,
  letter for letter, nearly one run of the name's words, and no other run
  comes close).  It is the doubt's first suggestion and is not written.  The
  name is passed as `name` (`sheeets transcribe` and the worker pass the
  file's own); a title a person gave the piece is used instead of it.
- `stated` is `front_matter.describe` of the file as written.

## 5. The API

`GET /api/pieces` and `/api/pieces/{id}` carry, beside `title`: `subtitle`,
`composer`, `arranger`, `lyricist`, `part`, `instrument`, `movements` (as
`front_matter.movements`, of the current version), `read` (`{role: text}`:
what the page was read as saying, whether or not it is used) and `edited`
(the roles a person has set; a later reading never overwrites those).

`part` is the part's name ("Percussion 2") and `instrument` the player's
instruments ("Tubular Bells, Tam-tam, Marimba").  The file has one place for
the line that heads a part (role `part`), and a page prints there either of
the two, or one name that is both ("Timpani"); `server/details.split_part`
says which (a list is instruments, a name with a player's number or
"Percussion" is a part's name, any other single name both), and `read`
carries the line split the same way (`read.part`, `read.instrument`).  The
instruments are the library's alone: a person's change to them makes no
version.  A part's name is also taken from the upload's file name, after its
last dash (`front_read.part_in_name`), until a reading or a person gives one.

`PUT /api/pieces/{id}` takes any of `title`, `subtitle`, `composer`,
`arranger`, `lyricist`, `part`, `instrument`, and `keep_title: true`, which
makes the title the person's as it stands (the title the page prints is no
longer offered; nothing is written into the file).  `GET /api/versions/{id}` carries the
sidecar's `front_matter`; the editor's preview carries `front`
(`front_matter.describe` with the unsaved edits applied).
