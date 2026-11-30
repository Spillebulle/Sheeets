# Sheeets apps: server, viewer, editor — design

Written 2026-11-10 from a conversation with the owner. Where a decision is the
owner's it says so; everything marked *(my call)* was decided by Claude and
can be overruled.

## Why this exists

The owner is a percussionist. Parts arrive as scans, photos and PDFs of every
quality. Sheeets already reads them into MusicXML with a list of doubts
(`sheeets transcribe`, two engines: Copisteria writes, Audiveris checks). What
is missing is everything around that: a way to send a scan in without a
terminal, check what came back against the scan, and then **play from it** on
the owner's tablet, with notes, set lists and a library. Later, a full editor.

Success, in the owner's terms: the owner reads from their Android tablet on the
stand, the app is fast on that tablet, and the processing happens somewhere
else.

## Goals, in the owner's priority order

1. **Ingest** — upload any image or PDF, watch it being read, get MusicXML +
   doubts back, review the doubts beside the scan. Docker server first; local
   processing on desktop later.
2. **Viewer** — read sheet music on the tablet: page turns, notes, pen tool,
   stamp tool, set lists, a library ("sheet music database").
3. **Editor** — a full notation editor like the professional programs: add
   bars, rests, notes; copy and paste whole parts or a few bars of a part
   between pieces.

Later, not now (the owner said so): several accounts, sharing pieces on the
server, browsing a "server library" of shared pieces.

## Non-goals and anti-goals

- **No processing on Android.** The owner said that is fine. The tablet
  displays, annotates and stores; it never runs an engine.
- **No second recognition pipeline.** The server wraps `sheeets transcribe`
  exactly as the CLI does. Everything in `CLAUDE.md` about measuring
  recognition still applies; the apps never make a reading look more certain
  than its doubts say.
- **Anti-goal: a slow page turn.** A page that lags behind a pedal press in
  the middle of a piece makes the app useless however good everything else is.
- **Anti-goal: losing annotations.** Re-reading a scan, editing a bar or
  rotating the tablet must never silently drop or misplace a marking.
- **Anti-goal: three separate apps.** One interface codebase for browser,
  desktop and Android.

## Constraints

- **The owner's tablet:** Lenovo Tab M11 (MediaTek Helio G88, 8 GB RAM,
  11" 1920 × 1200, Lenovo Tab Pen), LTE. Low-spec CPU. Every performance
  decision is judged on this device, measured, not assumed.
- **Portrait and landscape** both supported (owner).
- **Page turns by touch, pen and foot pedal**, all three (owner).
- **Design:** the house style, `C:\Users\spill\Code\Design-Principles\STYLE-GUIDE.md`
  and its `tokens.css` (owner). Archivo, Lucide icons, British spelling, no em
  dashes in UI copy, both themes.
- **Offline:** each device keeps finished files and works without the server,
  and syncs when it can reach it (owner).
- Recognition takes minutes per page and needs Java, Audiveris 5.6.2 (pinned,
  see `CLAUDE.md`), Copisteria's own Python 3.13 + CPU torch, tesseract,
  LilyPond. Copyrighted scores are never committed (`CLAUDE.md` rules stand).

## Architecture (owner's decisions, then mine)

**Owner:** a Docker container does all processing; the web UI and the apps
connect to it. Desktop may optionally process locally and upload the finished
file to the server. Android never processes.

**Shape** *(my call)*:

```
            ┌──────────────────────── Docker server ────────────────────────┐
browser ──┐ │  HTTP API (Python, FastAPI)  ─  job queue  ─  sheeets transcribe │
desktop ──┼─┤  storage: SQLite + content-addressed files on a /data volume    │
android ──┘ │  page renderer (Verovio, Python binding)                        │
            └─────────────────────────────────────────────────────────────────┘
desktop with local processing:  the same server package, run on localhost by
the desktop app, plus "upload finished version" to the real server.
```

- **Server: Python**, in this repository as `src/sheeets/server/`, installed
  with an extra (`pip install sheeets[server]`). It is wiring, like `cli.py`:
  it may import any stage, no stage imports it. FastAPI + uvicorn *(my call)*.
  The HTTP API is the **one contract**; it is written as an OpenAPI document
  and every client goes through it. The browser UI gets no private shortcuts.
- **Processing is one self-contained piece** that runs in two places: as the
  Docker server, and as a local process launched by the desktop app. Same
  code, same API. The desktop app cannot tell which it is talking to except
  by address.
- **Clients: one TypeScript web interface** (Svelte 5 + Vite *(my call)*:
  small bundles, no virtual DOM, good on a slow CPU), served by the server to
  any browser, and wrapped by **Tauri 2** for Windows/macOS/Linux and Android.
  The Rust side of Tauri owns what must be robust on every device: offline
  storage, the file cache, sync. Rust was the owner's suggestion; the owner
  accepted that processing stays Python/Java.
- **Music display: Verovio**, rendering MusicXML to SVG pages *(my call)*.

### Why pages are rendered on the server *(my call)*

The tablet must never lay out music while the player is waiting. The server
renders each version to SVG pages per **layout profile** (page size and staff
size; portrait and landscape are two profiles for the same device) and the
device caches them. Offline, a device has the pages for the profiles it has
used, so rotating offline works. A profile not yet cached offline falls back
to the nearest cached one, scaled, with a quiet note.

The builder should, in milestone 2, also measure Verovio's WebAssembly build
rendering on the M11. If it lays out a dense page fast enough to be invisible,
client rendering may replace or supplement the server; the measurement
decides, not preference.

## Data model *(my call; shapes, not schema)*

- **Account** — exists from day one with exactly one row, created at first
  start. Every record has an owner. Several accounts and sharing come later
  without a migration of everything.
- **Piece** — title, composer, part/instrument, tags; editable. Owns versions.
- **Version** — **immutable**. Holds files by content hash: the source
  scan(s), the MusicXML, the `.doubts.json`, the LilyPond preview PDF, and
  **provenance** (Sheeets version, engines and their versions, settings,
  where it was processed: server or which desktop). A version uploaded from
  a desktop's local processing is stored as is and never re-read. Edits
  (from a resolved doubt or the editor) make a new version with its parent
  recorded.
- **Doubt review state** — per version, per doubt: open / checked, by whom,
  when. Today a doubt's suggestions are prose, so the first review screen can
  only mark doubts checked; applying a suggestion needs suggestions to become
  structured in `transcribe.py`, which is later work.
- **Annotation** — pen strokes, stamps, text notes. **Never written into the
  MusicXML.** Stored as their own records, append-only: a stroke is created
  or deleted (tombstone), never edited in place, so two devices cannot
  conflict over one.
  - On rendered music a stroke is **anchored to the music**: the part, staff
    and measure it begins in, with points relative to that measure's box.
    That is what lets it follow a rotation (different layout, same measure)
    and survive a new version (the measure still exists). A stroke whose
    measure no longer exists in a newer version is kept, shown on the old
    version, and listed, never dropped.
  - On a **scan page** (the viewer can show the original scan, which is the
    fallback when a reading is poor) a stroke is anchored to page coordinates.
- **Set list** — ordered pieces (later: per entry, which version and start
  page). Last writer wins per list.

## Sync *(my call)*

- Version files are content-addressed and immutable: a device fetches what
  it lacks by hash; nothing to merge.
- Everything mutable (annotations, set lists, piece metadata, doubt review
  state) is a log of operations. The server assigns each accepted operation a
  sequence number; a device pushes its pending operations and pulls
  everything after its last cursor. Annotations cannot conflict (append and
  tombstone); the rest is last writer wins per record, by server order.
- A device chooses what to keep offline (by default: everything in a set
  list, and anything opened in the last month). The tablet has 128 GB but
  that is not a reason to fetch every scan.

## The screens

House style throughout. **The app stamps `class="web"` on every platform**
*(my call)*: its main device is a touch tablet, and the web scale is the
style guide's touch scale. Desktop shell per §6.2 (52 px top bar, 280 px
sidebar); below 1024 px, bar navigation per §6.3 (≤ 5 destinations:
Library, Set lists, Upload, Review, Settings — exact set the builder's).
Accent hue **330** *(my call)*: no sibling uses it (Umber 68, Tally 255/300,
HomeLab 160, Brokey 18). A score page is **content, not chrome**: it stays
paper-white in the dark theme (§7.21 spirit); a dark "night" rendering of the
music is a later viewer option.

1. **Upload** (milestone 1). Drop or choose files (PDF, PNG, JPEG, several
   images as one piece). A job row per upload with honest progress: pages
   read of pages total, never an animated bar over an unknown (§7.18). A
   failure says what failed and what to do.
2. **Review** (milestone 1). The scan page on one side, the rendered reading
   on the other, the doubts list as rows. Selecting a doubt shows its bar on
   both sides where the bar's position is known (Copisteria's detections give
   barline boxes; where no position is known, the page is shown and the bar
   named). Mark checked. Download MusicXML / preview PDF.
3. **Library** (milestone 2). Pieces as rows or cards, search, filter by tag
   and instrument.
4. **Viewer** (milestone 2, annotations milestone 4). Full screen, chrome
   hidden while playing.
   - Portrait: one page. Landscape: one page or two side by side (setting).
   - Page turns: tap zones at the left/right page edges (also for the pen),
     swipe, and keys — foot pedals present as Bluetooth keyboards sending
     arrow / PageUp / PageDown / Space; all of those turn. A pen tap in a
     turn zone turns the page only when no drawing tool is selected.
   - Next and previous pages are always decoded and ready before they are
     needed.
   - Annotation tools (milestone 4): pen (pressure if the Tab Pen reports
     it; the builder checks), highlighter, eraser, stamps (a fixed set to
     start: dynamics, breath, accent, "look", fermata, plus the percussion
     ones the owner names), text. Undo.
5. **Set lists** (milestone 4). Ordered pieces; playing a set list moves from
   the last page of one piece to the first of the next.
6. **Settings.** Server address and sign-in, offline storage, theme
   (system / dark / light), turn behaviour, local processing on desktop.

## Performance budgets, on the Lenovo Tab M11

Measured on the device, in a release build, at every milestone that touches
the viewer:

- Page turn, input to new page fully drawn: **under 100 ms**, every time,
  including the first turn after opening a piece.
- Pen: ink appears under the pen tip with no visible lag. Measure the
  Android WebView first; if it lags, that one surface becomes a small native
  Android view (low-latency front-buffer ink) behind a Tauri plugin. Decided
  by measurement.
- Opening a cached piece: under 1 s to the first page.
- Idle on a page: no timers, no polling, no animation. A rehearsal is hours.

## Milestones *(my call; order follows the owner's priorities)*

1. **Server + browser ingest.** API, job queue, storage, Upload and Review
   screens, served by `sheeets serve` locally and as a Docker image
   (`docker/Dockerfile`, compose file, a `/data` volume). One account.
   *This is what gets built first.*
2. **Viewer in the browser.** Library, Verovio pages per profile, page
   turns by touch/keys, both orientations. Measure on the M11's browser.
3. **Tauri shells** for desktop and Android, offline cache, sync of versions.
4. **Annotations and set lists**, synced.
5. **Local processing on desktop**: the server package bundled as an
   optional download (~2 GB with Java, Audiveris, Copisteria), "process
   locally", "upload finished version".
6. **Accounts, sharing, server library** (owner: later).
7. **Editor.** Its own design when it comes. The only thing required of
   milestones 1 to 6 is that nothing rules it out: versions are immutable
   with parents, annotations are anchored to measures, and MusicXML stays the
   format of record.

## Docker image notes

- Linux builds of everything: Audiveris 5.6.2 (pinned; the Linux package of
  the same release), Java 21, tesseract with legacy `eng.traineddata`,
  LilyPond 2.24 + `musicxml2ly`, Copisteria in its own venv with checkpoints
  forced to weights-only loading (as the Windows wrapper does today), model
  weights fetched at build time from their published source and checked by
  hash.
- One job at a time by default (recognition is CPU-heavy and already runs
  readings in parallel); configurable. Jobs survive a restart: an interrupted
  job is re-queued.
- The LAN server is plain HTTP by default; Android's WebView will need
  cleartext allowed for that address, or the owner puts it behind a reverse
  proxy with HTTPS. The builder documents both.

## Owner's answers after the builder check

- **Reachable from outside from the start** (owner). The tablet on LTE at a
  rehearsal must reach the server. So milestone 1 includes, not defers:
  - real sign-in (password, stored with a modern hash) for the one account,
    and **a token per device**, listed and revocable in Settings;
  - **HTTPS**, provided by the owner's existing proxy and certificates (see
    Hosts below); the apps only ever talk HTTPS to the server, plain HTTP is
    for `localhost` only, and the Android cleartext exception is not used;
  - upload size limits, rate limiting on sign-in, and nothing served
    without a token except the sign-in page and static assets.
  Copyrighted scores then travel over the internet, encrypted, to the
  owner's own devices only; nothing is public.
- **Hosts** (owner, read from Portainer 2026-11-10): `lin-pancake-01` runs
  most of the owner's apps (x86_64, Ubuntu 24.04, 32 CPUs, 406 GB RAM,
  Docker 28, managed through Portainer). `lin-fridge-01` (x86_64, 6 CPUs,
  34 GB, NVIDIA runtime installed) has a GPU the owner offers for
  processing. The owner remembered it as a GTX 1080. Checked with `nvidia-smi`
  in a container on 2026-11-10, it is an **RTX 2070** (Turing, compute 7.5,
  8 GB, driver 590.48, CUDA 13.1), and the CPU is an i5-9400F with AVX2.
- **Domain, SSL and monitoring are the owner's HomeLab Manager's job**
  (owner), with Nginx Proxy Manager already running on `lin-pancake-01`. So
  Sheeets ships **no reverse proxy of its own**: its container serves plain
  HTTP on the internal network, HomeLab Manager / the proxy give it a
  `*.blarrowtv.com` name and a certificate, and the server exposes a health
  endpoint for monitoring. Sign-in and per-device tokens stay Sheeets's own.
- **API and processing are separate containers from the start** *(my call)*:
  one image, two commands. The API container (storage, accounts, sync, page
  rendering) runs on `lin-pancake-01`. **Workers** take jobs from the API over
  HTTP, read pages, and send results back. The first worker also runs on
  `lin-pancake-01` (32 cores is plenty for both engines on CPU). A GPU worker
  on `lin-fridge-01` is then a deploy change, not a code change, and the
  desktop's local processing (milestone 5) is the same worker on localhost.
- **GPU** (owner asked): Copisteria is a PyTorch model and would run faster
  on an NVIDIA GPU (CUDA). Audiveris (Java) and tesseract are CPU only. The
  image is CPU by default with an optional CUDA variant, used only if the
  host has an NVIDIA card; any gain is measured, not assumed. The Pascal risk
  this paragraph first named does not apply, because the card is Turing and
  every current CUDA wheel includes it. What still has to be shown is that the
  GPU build reads pages the same as the CPU build (checked on the OLiMPiC
  systems before it takes real jobs).

## Settled after the builder check *(all my calls)*

- **Which version is on the stand.** Each piece has a *current version*. A
  new reading or edit never replaces it by itself; the owner switches. When
  they do, annotations are carried over by **aligning the two versions**
  (the same bar-by-bar alignment `notes.compare` already does, which does not
  shift every later bar when one is inserted), never by bar index. Strokes
  whose bar has no match stay on the old version and are listed for the
  owner to place or drop. Measure identity is therefore stored as the bar's
  index *in its version*, and moving to another version always goes through
  an alignment.
- **Scores with several parts.** The file keeps every part (ingest as is).
  The viewer may **show a chosen subset of parts** (Verovio hides parts
  without editing the file); the choice is a per-piece view setting and part
  of the page cache key. Extracting a part into its own file stays an editor
  feature.
- **A book of parts** (one PDF holding many parts) is out of scope for
  milestone 1: one upload is one piece, and the Upload screen says so.
  Splitting a book on upload (`sheeets parts` already finds the boundaries)
  is a later addition.
- **Doubts on the stand.** A piece with unchecked doubts carries a `caution`
  badge in the library and the viewer header, always. Marking the doubtful
  bars on the page is a viewer toggle, **on by default** until the piece's
  doubts are all checked. Unmarked music must not read as certain when it
  is not.
- **The Docker image is built locally**, not published to a registry, until
  the licence of Copisteria's model weights (separate from its Apache-2.0
  code) has been checked for redistribution. The same check gates the
  desktop download in milestone 5.
- **Progress** becomes structured (pages done of pages total, per stage) by
  a small change to `transcribe.py`'s progress callback.
- **Percussion stamps** are asked of the owner at milestone 4.

## Left to the builder

Exact API routes, database schema, component structure, the Svelte routing
and state approach, the stamp artwork (Lucide first; anything drawn by hand
follows §11), file layout inside `app/`, the precise bottom-bar destinations,
and how the review screen draws a bar highlight on the scan.
