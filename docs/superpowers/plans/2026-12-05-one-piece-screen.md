# One Piece Screen Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One screen per piece (and per set list) with Play, Edit and Check switching in place over one live drawing of the music, every edit saved in the background, and an append-only history of everything done to the piece.

**Architecture:** `routes/Piece.svelte` owns the piece (or set list), the place shown and the mode, which lives in the address (`replaceRoute`, `{#key}` on the piece or set list id only). One `Drawing` per entry holds the pages of the piece's current state (saved version plus unsent edits), drawn by the desk worker or the server and kept on the device; one `PageStack` shows them as `Page`s (the editor's `Sheet`, grown) in Play's arrangements or in a scroll box, never remounting a page on a mode change. Edits go through an `EditSession` into an `Autosave` that sends batches as versions; on the server one `piece_events` table is written by every route that does a thing.

**Tech Stack:** Svelte 5 + TypeScript (runes, `.svelte.ts` classes), Vite, Vitest (jsdom), svelte-check, IndexedDB, Playwright walks in `app/tools/` (PC-side regression only), Lucide; Python 3, FastAPI, SQLite (WAL), pytest.

**Spec:** `docs/superpowers/specs/2026-12-05-one-piece-screen-design.md` (commit 896687d; read it whole). Also read `C:/Users/spill/Code/Umber/docs/perf/tablet-plan.md` and section 9 of `tablet-frame-loop.md` before Task 1.

## Global Constraints

- Worktree `C:\Users\spill\Code\Sheeets\.claude\worktrees\apps-merge`, branch `apps-merge`; paths below are relative to it.
- Python tests: `PYTHONPATH=C:/Users/spill/Code/Sheeets/.claude/worktrees/apps-merge/src /c/Users/spill/.venvs/sheeets/Scripts/python.exe -m pytest -q`, written `$PYTEST`. Never the global Python.
- App tests: `cd app && npx vitest run` and `cd app && npx svelte-check`, green at every commit.
- Walks need the built app on a local server: `cd app && npm run build`, then `PYTHONPATH=<worktree>/src /c/Users/spill/.venvs/sheeets/Scripts/python.exe -m sheeets.cli serve --data work/walk-server --port 8765`; account and token file as the tools' headers say. `work/` is gitignored.
- **The release gate is the owner's figures from the tablet** (Lenovo Tab M11, Mali-G52 MC2, 1920 x 1200 at 90 Hz, about 4 GB, Android WebView), from the measuring page of Task 1: page turn median no slower than the 0.6.2 figures; a mode switch draws no page and is within two display frames of the run's empty press (`noop`); a written note, undo and pinch no slower than 0.6.2. The 6x CPU tools (`turn-latency.mjs`, `touch-speed.mjs`, `mode-switch.mjs`) at 800 x 1280 are a PC-side regression check only and never quoted as the tablet's.
- Speed (the owner: "Performance is very important to me"): changing mode is instant: no fetch, no redraw of the music, the frame of the press.
- The kept-picture rule: a page is turned, zoomed and pinched as a kept picture (CSS transform of the laid-out page, never laid out again mid-gesture; its width set once when a zoom settles, geometry then scaled, not measured); an edit redraws only its page; other kept pages stay unless their first bar or their bars changed.
- Frames: draw on the display's tick with the newest pointer position (`requestAnimationFrame`, `getCoalescedEvents`), never one frame per event.
- Memory: pages kept ready (in the document) are the page shown and those a turn can reach (at most 6: two pages either side of a two-page screen, and the half-turn page), plus the page being edited's last 4 drawings for undo; at most 16 page drawings in memory; the kept store on the device at most 64 MB, oldest out.
- One drawing: every mode shows the one live drawing; the drawing kept on the device for next time is the same drawing stored, keyed by state (version id plus a hash of unsent operations) and print (`printAddress(view)`). Scans stay pictures (`pages.ts` `picture`, `scanPath`); the engraving's stored server pictures (`PageLayer`, `scorePath`) go.
- Autosave: no Save button anywhere. A batch is sent 3,000 ms after the last press, and at once on a mode change, leaving the piece and `visibilitychange` to hidden or `pagehide`; each batch makes a version (older ones kept); unsent edits are on the device at every press and survive closing the app, losing the network and restarting the device. State line words exactly: `"Saved"`, `"Saving"`, `"Not sent yet: no connection"`.
- No change to page layout (`viewer.Print`, `one_page`), the edit operations, doubts' or feedback's data; the API changes only for the events route and fields routes lack (`starts` on previews; `previous` and `since` on saving edits).
- Edit never changes the view: no `delete v.rests` while writing; a multi-bar rest opens when a note is written into it (the existing `multi-rest` `open` operation).
- History is append only: no `UPDATE` or `DELETE` of `piece_events` rows, except that deleting a piece deletes its history.
- Icons, one meaning each, Lucide only, the plain `Pencil` nowhere: Play / open on the stand `BookOpen`; Edit / edit the piece `FileMusic`; Check / doubts / review `ListChecks`; draw on the page `PenLine`; write notes `Music2`; Edit's Select `MousePointer2`; select a marking `Hand`; zoom `ZoomIn` / `ZoomOut` (Plus/Minus only for sizes); back `ArrowLeft`; previous / next page `ChevronLeft` / `ChevronRight`.
- House style (`house-style` skill): tokens only; selected is the neutral `--control` fill; British English, sentence case, full stops in notes and tooltips, no em dashes in shown text; Lucide only.
- Tests are named as sentences; a test pinning a measured value says the measurement in a comment.
- Never commit a score, `fleet/` or `work/`; never `git add -f`.
- Commit messages are sentences about what changed, each ending with:
  ```
  Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_019BvJmWnVRZjz8BSaZ68NEj
  ```
- Stable selectors for walks and the measuring run: `.piece` root with `data-piece-mode`, `data-entry`, `data-version`, `data-unsent` (changes not sent), `data-shown-page`, `data-zoom`; mode buttons `data-piece-mode-button`; each `Page` root `.page` with `data-page`, `data-drawn`; Edit keeps `data-mode="select"|"write"` and `.editor[data-writing]`; Play keeps `.viewer` with `data-leaf`, `data-half`, `data-where`, `data-tool`, `data-zoom`.
- **Beta: yes** marks a task that may go to the test server as a test build once its checks pass (the owner allows that any time; `homelab` skill). The release waits for the owner's tablet figures; in steps, Play + Edit (after Task 12) first, then Check (after Task 14).

## Review Focus

1. **Edits made offline, then the app killed.** Reopened offline, Play shows them drawn on the device and the line says "Not sent yet: no connection"; online again they are sent once and are in the history. Tests: Task 11 (kept at every press, restored, sent once), Task 12 (walk).
2. **Another device's save arriving mid-edit.** The next batch is refused as moved; the unsent edits go on top of the newer version where none of their bars changed (said in the history), otherwise they are kept and the owner asked; nothing is lost. Tests: Task 4 (409), Task 11 (rebase and conflict).
3. **A first open with no kept drawing on a slow tablet.** The server is asked at once instead of waiting for the device's editor to start; offline with nothing kept, the page says it is being drawn; the second open shows the kept drawing in its first frame. Tests: Task 7, Task 9 (walk), Task 1 switch `no-kept`.
4. **Memory on a 600-bar piece.** At most 6 pages in the document in Play plus 4 undo drawings in Edit, 16 drawings in memory, 64 MB kept. Tests: Task 7, Task 8, Task 9 (walk on a 600-bar piece).
5. **A mode change mid-pinch or mid-press.** The pinch ends at whole page with no transform left; presses still queued are done and sent in the batch the mode change flushes; a marking's open text box is kept. Tests: Task 10, Task 12 (walk).

---

## File Structure

Created:

| file | responsibility |
|---|---|
| `app/src/lib/measure.svelte.ts` (+ test) | The measuring run: probes screens offer, switches, timing, the results text. |
| `app/src/components/settings/Measure.svelte` | Settings, Performance: run, progress, Cancel, results, Copy, Save as a file. |
| `app/tools/mode-switch.mjs` | PC-side: switches modes on one piece (and a set list), counts fetches and drawings, asserts. |
| `src/sheeets/server/events.py`, `tests/test_server_events.py` | `piece_events`, `record`, `fill`, `mark_filled`, paged read merged with `annotation_actions`. |
| `app/src/lib/piece/route.ts`, `modes.ts` (+ tests) | Addresses, redirects, mode keys; which modes a piece has. |
| `app/src/lib/piece/kept.ts` (+ test) | The kept drawings on the device (IndexedDB `sheeets-drawings`), by key, 64 MB oldest out. |
| `app/src/lib/piece/drawing.svelte.ts` (+ test) | One entry's live drawing: state key, pages wanted and ready, kept first, desk or server, page starts, memory caps. |
| `app/src/lib/piece/stack.ts` (+ test) | Pure: which pages are ready, where each stands in Play's and Edit's arrangements, the transforms of a turn, a half turn and a pinch. |
| `app/src/components/piece/Page.svelte` | One page of the drawing (from `Sheet.svelte`): kept layers, overlays for Edit (selection, caret, ghosts), Play (markings, doubts, heard bar) and Check (bar tones, chosen bar). |
| `app/src/components/piece/PageStack.svelte` | The ready pages in one keyed list, arranged by `stack.ts`; scroll box in Edit and Check; turn animation, half turn, pinch. |
| `app/src/lib/piece/entries.svelte.ts` | Loading what is played (piece or set list), from `Viewer.svelte`. |
| `app/src/routes/Piece.svelte` | The host: entries, drawings, sessions, autosave, mode, address. |
| `app/src/components/piece/{PieceBar,ModeBar,MoreMenu,SaveState}.svelte` | Header for every mode; mode buttons; More; the small autosave line. |
| `app/src/components/piece/{Stand,PlayPanels,PlayTools}.svelte` | Play's input, markings, listening and zoom (from `Viewer.svelte`); its sheets; its drawing tray. |
| `app/src/lib/piece/editsession.svelte.ts` (+ test) | One entry's edits: history, previews, snapshots, queue, quick answers. |
| `app/src/lib/piece/autosave.svelte.ts` (+ test) | Unsent edits on the device, batches, takes in order, rebase, the state line. |
| `app/src/lib/piece/handover.ts` (+ test) | Pure: place and zoom carried between Play's arrangement and Edit's scroll box. |
| `app/src/components/piece/{EditSurface,EditPanels}.svelte` | Edit's selection, writing and tools on the shown `Page` (from `Editor.svelte`); Piece, Changes and Bar panels. |
| `app/src/lib/piece/checking.svelte.ts` (+ test) | Doubts and proofreading of the saved version, takes through the autosave. |
| `app/src/components/piece/{CheckLayout,CheckSidebar,SaidPanel}.svelte` | Scan, page and sidebar; the selected bar over the doubt list; said and sent. |
| `app/src/lib/events.ts` (+ test), `app/src/components/piece/HistoryPanel.svelte` | The history client and panel. |
| `app/src/lib/icons.ts` (+ test) | The icon table as code, checked against every component. |

Modified: `src/sheeets/server/{app.py,editing.py,feedback.py,viewer.py,desk.py}`, `app/src/App.svelte`, `app/src/lib/{client.svelte.ts,nav.ts,update.ts,editor.ts,pages.ts,desk.ts}`, `app/src/lib/offline/{local.ts,keep.ts}`, `app/src/routes/{Settings,Library,Review,Setlists,NewPiece}.svelte`, `app/src/components/{DoubtChoices,DoubtRow,Compare,JobRow,EditorInstruments}.svelte`, walks, `CLAUDE.md`, `NOTES.md`.

Deleted: `routes/Viewer.svelte`, `components/viewer/PageLayer.svelte` (its scan drawing becomes a small `ScanLeaf` inside `PageStack`) (Task 9); `routes/Editor.svelte`, `components/edit/Sheet.svelte` (Task 12); `routes/Proofread.svelte`, `components/desk/{Desk,Modes,Reading}.svelte` (Task 14).

---

### Task 1: A measuring page on the tablet

**Files:**
- Create: `app/src/lib/measure.svelte.ts`, `app/src/lib/measure.test.ts`, `app/src/components/settings/Measure.svelte`
- Modify: `app/src/routes/Settings.svelte` (section "Performance"), `app/src/routes/Viewer.svelte` and `app/src/routes/Editor.svelte` (offer probes)

**Interfaces:**
- Produces (`lib/measure.svelte.ts`):
  ```ts
  export type Action = "open" | "turn" | "mode" | "write" | "undo" | "pinch" | "noop";
  export type SwitchId = "asis" | "no-neighbours" | "pictures" | "no-markings" | "no-animation" | "no-kept" | "server-draws";
  export const SWITCHES: { id: SwitchId; label: string }[];   // "As it is", "Only the page shown kept ready", "Pages as flat pictures", "No markings", "No turn animation", "Nothing kept from last time", "Drawn by the server"
  export const off: Record<SwitchId, boolean>;                 // $state: what components read; all false outside a run
  export interface Probe {                                     // each resolves when the change is on the screen
    open?(): Promise<void>; turn?(by: 1 | -1): Promise<void>; mode?(to: "play" | "edit" | "check"): Promise<void>;
    write?(): Promise<void>; undo?(): Promise<void>; pinch?(scale: number): Promise<void>; noop(): Promise<void>;
  }
  export function offer(probe: Probe): () => void;             // a screen offers one while mounted
  export function after(): Promise<number>;                    // performance.now() at the second animation frame
  export function summary(facts: Record<string, string>, samples: { switch: SwitchId; action: Action; ms: number[] }[]): string;
  export function run(api: Api, say: (line: string) => void, stopped: () => boolean): Promise<string>;
  ```
  The run: makes a scratch piece ("Measuring run", Marimba, 160 bars of half notes, as `touch-walk.mjs`), opens it with `go`, and for each switch the build supports: 2 warming turns, 12 turns 450 ms apart, 3 Play -> Edit -> Play round trips, 6 written notes, 6 undos, a 12-step pinch, 6 empty presses; each sample is ms from the call to `after()` once the probe resolves. Then it deletes the piece and goes back to Settings. A switch the build lacks is listed as "not in this build". Facts: app version, `navigator.userAgent`, screen size and `devicePixelRatio`, `navigator.deviceMemory`, `hardwareConcurrency`, the WebGL unmasked renderer; never a title or a file name.
- `summary` line format: `` `${action.padEnd(6)} ${switchLabel.padEnd(34)} median ${m} ms  p95 ${p} ms  n ${n}` `` under a header of the facts.
- `Measure.svelte`: "Measure this tablet" (primary), a progress line, Cancel, the results in a `<pre>`, Copy (`navigator.clipboard.writeText`) and Save as a file (`sheeets-measure.txt`).
- 0.6.2 probes: Viewer offers `turn` (resolves at its `sheeets-turn-settled` mark or the next frame when shown at once), `pinch`, `mode` (a route change, resolved when the target screen's first page is drawn), `noop`; Editor offers `write` (resolves when the drawn page lands, `data-drawn` changes), `undo`, `noop`. Switches `asis`, `no-animation`, `no-markings` are read by the Viewer.

- [ ] **Step 1: Write the failing tests**

```ts
it("the results give a median and a 95th percentile for each action and switch", () => {
  const text = summary({ version: "0.6.2" }, [{ switch: "asis", action: "turn", ms: [10, 12, 11, 40, 13] }]);
  expect(text).toMatch(/turn\s+As it is\s+median 12 ms\s+p95 40 ms\s+n 5/);
});
it("the results name no piece and no file", () => expect(summary({ version: "0.6.2" }, [])).not.toMatch(/Measuring run|\.pdf|\.musicxml/));
it("nothing is switched off outside a run", () => expect(Object.values(off).every((v) => v === false)).toBe(true));
it("a screen's probe is withdrawn when it goes", () => { const gone = offer({ noop: async () => {} }); gone(); /* run() then finds no probe and says so */ });
```

- [ ] **Step 2: Run them to see them fail**

Run: `cd app && npx vitest run src/lib/measure.test.ts`
Expected: FAIL, cannot resolve `./measure.svelte`.

- [ ] **Step 3: Implement `measure.svelte.ts`, `Measure.svelte`, the Settings section and the 0.6.2 probes**

- [ ] **Step 4: Run it**

Run: `cd app && npx vitest run && npx svelte-check`; build; open `#/settings`, run it in Edge at 800 x 1280.
Expected: green; the run completes and shows results for turn, mode, write, undo, pinch, noop.

- [ ] **Step 5: Commit**

```bash
git add app/src/lib/measure.svelte.ts app/src/lib/measure.test.ts app/src/components/settings/Measure.svelte app/src/routes/Settings.svelte app/src/routes/Viewer.svelte app/src/routes/Editor.svelte
git commit -m "A measuring page in Settings that times page turns, mode changes, a note written, undo and pinch on the device itself, and shows the figures to send"
```

**Beta: yes.** Release it and ask the owner to run it on the tablet and send the results: those are the 0.6.2 figures the release is held to. Write them into `NOTES.md` when they come.

---

### Task 2: The PC-side baseline

**Files:**
- Create: `app/tools/mode-switch.mjs`
- Modify: `NOTES.md` (section `## One screen for a piece: the baseline (2026-12-05)`)

**Interfaces:**
- Produces: `node tools/mode-switch.mjs <base-url> <token-file> <out-dir> [--old] [--cpu N] [--setlist] [--bars N]`. Makes its own piece (`--bars`, default 160), opens it at 800 x 1280, touch, scale 2, CPU slowed `--cpu` (default 6) times, turns to page 3, pinches to 150 %, switches Play -> Edit -> Check -> Play. Per switch it prints frame ms, `/api/` requests (paths), and pages drawn (new `.page` layers, new `canvas`, new `img`, by a `MutationObserver`). Without `--old` it prints `ok` / `FAIL` checks and exits 1 on a FAIL; with `--old` it drives `#/view`, `#/edit`, `#/review`, `#/view` and checks nothing. Checks added by later tasks go in this file.

- [ ] **Step 1: Write `mode-switch.mjs`** (its first checks, failing until Task 12):

```js
check("no page is fetched or drawn on a mode change", switches.every((s) => s.requests.filter((p) => /\/view\/|\/edit\/preview|\/scan\//.test(p)).length === 0 && s.drawn === 0), true);
check("Play comes back on the page and zoom it left", [await attr(".piece", "data-shown-page"), await attr(".viewer", "data-zoom")], ["3", "150"]);
check("there is no Save button anywhere", await page.getByRole("button", { name: /^Save/ }).count(), 0);
```

- [ ] **Step 2: Run the baseline on 0.6.2**

Run (HEAD 896687d built): `node tools/mode-switch.mjs ... work/baseline --old`; `node tools/turn-latency.mjs ...`; `node tools/touch-speed.mjs ... 6`.
Expected: all three complete.

- [ ] **Step 3: Write the rows into `NOTES.md`**, marked "PC, Chromium with the processor slowed six times: a regression check, not the tablet".

- [ ] **Step 4: Commit**

```bash
git add app/tools/mode-switch.mjs NOTES.md
git commit -m "A PC-side walk over the three modes, and the 0.6.2 figures it and the page turns are checked against"
```

**Beta: no.**

---

### Task 3: The events table, its backfill and its paged read

**Files:**
- Create: `src/sheeets/server/events.py`, `tests/test_server_events.py`
- Modify: `src/sheeets/server/app.py` (create tables, install route, `forget_piece` in `delete_piece`), `src/sheeets/server/editing.py` (`how_made` to module level)

**Interfaces:**
- Produces (`sheeets.server.events`):
  ```python
  KINDS = ("edit", "doubt", "proofread", "drawing", "reading", "piece")
  PAGE = 50
  def create_tables(store: Store) -> None
  def fill(db, piece_id: str) -> None            # once per piece, rows backfilled = 1; no-op when filled
  def mark_filled(db, piece_id: str) -> None     # a piece made by this request
  def record(db, piece_id: str, device_id: str | None, kind: str, line: str,
             version_id: str | None = None, detail: dict | None = None) -> str
  def forget_piece(db, piece_id: str) -> None
  def install(app: FastAPI, store: Store, require_device) -> None
  ```
- HTTP: `GET /api/pieces/{piece_id}/events?before=<cursor>&kind=<kind>&limit=<n>` -> `{"events": [{"id", "at", "device", "kind", "line", "version_id", "detail", "backfilled"}], "next": str | null}`, newest first, limit default 50 and at most 200, cursor `"<at>:<id>"`. Drawing rows are read from `annotation_actions` (state not `dropped`): id `"a-<id>"`, kind `drawing`, line = label plus `" on page N"`. `device` is the device's label.
- Table:
  ```sql
  CREATE TABLE IF NOT EXISTS piece_events (
      seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL UNIQUE, piece_id TEXT NOT NULL,
      device_id TEXT, kind TEXT NOT NULL, line TEXT NOT NULL, version_id TEXT,
      detail_json TEXT NOT NULL DEFAULT '{}', at REAL NOT NULL, backfilled INTEGER NOT NULL DEFAULT 0);
  CREATE INDEX IF NOT EXISTS piece_events_piece ON piece_events (piece_id, at);
  CREATE TABLE IF NOT EXISTS piece_events_filled (piece_id TEXT PRIMARY KEY, at REAL NOT NULL);
  ```
- Backfill: every version (kind and words from `how_made`, `version_id` set); every current doubt answer `f"{where}: answer as it stands: {WORDS[state]}"`; every `feedback_proofread` and `feedback_remarks` row in Task 5's words (deleted remarks end `" (since taken back)"`); every `feedback_sent` row as `"Sent to the developers"`.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_piece_read_before_the_history_existed_is_filled_in_once(signed_in, worker):
    piece, version = read_piece(signed_in, worker)
    signed_in.put(f"/api/versions/{version}/doubts/0", json={"state": "wrong"})
    forget_events(signed_in)
    first, again = (signed_in.get(f"/api/pieces/{piece}/events").json()["events"] for _ in range(2))
    assert [e["line"] for e in first] == [e["line"] for e in again]
    assert any(e["line"].endswith("answer as it stands: wrong") and e["backfilled"] for e in first)

def test_the_history_is_newest_first_and_paged_by_its_cursor(signed_in, worker): ...   # 120 rows: page 2 starts at "row 69", no id on both pages
def test_a_kind_filter_shows_only_that_kind(signed_in, worker): ...
def test_markings_are_read_from_their_own_history(signed_in, worker): ...
def test_nothing_updates_or_deletes_a_history_row():
    for path in Path("src/sheeets/server").glob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "UPDATE piece_events" not in text
        assert text.count("DELETE FROM piece_events") == (1 if path.name == "events.py" else 0)
def test_deleting_a_piece_deletes_its_history(signed_in, worker): ...
def test_another_accounts_piece_has_no_history_to_read(signed_in, worker): ...         # 404
```

- [ ] **Step 2: Run them to see them fail**

Run: `$PYTEST tests/test_server_events.py`
Expected: FAIL, `No module named 'sheeets.server.events'`.

- [ ] **Step 3: Implement** (the read is one `UNION ALL` ordered `at DESC, id DESC` with `(at, id) < (?, ?)`, after `fill` in a write transaction)

- [ ] **Step 4: Run them to see them pass**

Run: `$PYTEST tests/test_server_events.py tests/test_server_api.py tests/test_server_editing.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/sheeets/server/events.py src/sheeets/server/app.py src/sheeets/server/editing.py tests/test_server_events.py
git commit -m "A history of each piece: an append-only table, filled once from what the server already has, read newest first a page at a time with the markings' own history merged in"
```

**Beta: no.**

---

### Task 4: Versions and doubts write their history; saving edits knows its batch

**Files:**
- Modify: `src/sheeets/server/app.py` (`store_piece`, `store_result`, `rescan`, `review`, `take`), `src/sheeets/server/editing.py` (`Edit` body, `save`, `store_edit`, `change_piece`, `new_piece`, `parts`, `import_piece`, `import_version`)
- Test: `tests/test_server_events.py`, `tests/test_server_editing.py`

**Interfaces:**
- Consumes: Task 3.
- Produces (HTTP): `POST /api/versions/{id}/edits` body gains `previous: str | None` (the version this batch follows: the last one this session made, or `id` itself for the first batch) and `since: int = 0` (operations of `ops` already in `previous`). When the piece's current version is not `previous`, the answer is `409 {"message": "Another device saved this piece since.", "moved": <current id>}` and nothing is stored. Without `previous` it behaves as today.
- Rule: in each route's write transaction `events.fill(db, piece_id)` comes first; `events.record` after; a route that makes a piece calls `mark_filled`.
- Lines (exact):

  | route | kind | line |
  |---|---|---|
  | worker result | reading | `f"Read by {engines}"` |
  | `rescan` | reading | `"Asked for the scan to be read again"` / `"..., more thoroughly"` |
  | `edits`, `len(ops) >= since` | edit | `f"Saved {n} change{s} in {bars} as a new version"`, `n = len(ops) - since`, `bars` `"bar 12"` or `"bars 496-497"` from the printed numbers of the bars `ops[since:]` name, left out when none; `detail = {"said": state["said"][since:]}` |
  | `edits`, `len(ops) < since` | edit | `f"Undid {since - len(ops)} change{s} as a new version"` |
  | `edits` with `base` (Task 11's rebase) | edit | `f"Saved {n} change{s} in {bars} on top of a version saved on another device"` |
  | `change_piece` | piece | details `f"Changed the details: {fields}"`; title only `f"Renamed to “{title}”"`; current `f"Made the version of {d.day} {d:%b %Y, %H:%M} current"` |
  | `review` | doubt | `f"{where}: answered {WORDS[s]}"`; over a different answer `f"{where}: answer changed from {WORDS[old]} to {WORDS[new]}"`; the same again: no row |
  | `take` | doubt | `f"{where}: took {offers.SAID[action][1]}"`; instrument `f"{where}: chose the instrument {name}"` |
  | `new_piece` / `import_piece` / `parts` / `import_version` | piece / edit | `"Begun as an empty piece"` / `f"Imported from {filename}"` / `f"Written out from {score_title}"` / `f"Imported {filename} as a new version"` |

  `where` = `f"Bar {number or measure + 1}"`, else `f"Page {page}"`, else `"The whole piece"`. `WORDS = {"right": "right", "wrong": "wrong", "suggestion": "the suggestion is what the page prints", "unclear": "the page is unclear", "open": "open again", "taken": "taken"}`. Every `edits` row has `version_id` = the new version.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_batch_names_only_its_own_changes(signed_in, worker):
    piece, v0 = read_piece(signed_in, worker)
    v1 = signed_in.post(f"/api/versions/{v0}/edits", json={"ops": ops_in_bar(12, 2), "previous": v0, "since": 0}).json()["version"]
    signed_in.post(f"/api/versions/{v0}/edits", json={"ops": ops_in_bar(12, 2) + ops_in_bar(14, 1), "previous": v1, "since": 2})
    lines = [e["line"] for e in history(signed_in, piece) if e["kind"] == "edit"]
    assert lines[:2] == ["Saved 1 change in bar 14 as a new version", "Saved 2 changes in bar 12 as a new version"]

def test_a_batch_after_another_devices_save_is_refused_and_stores_nothing(signed_in, worker):
    piece, v0 = read_piece(signed_in, worker)
    other = signed_in.post(f"/api/versions/{v0}/edits", json={"ops": ops_in_bar(3, 1)}).json()["version"]
    r = signed_in.post(f"/api/versions/{v0}/edits", json={"ops": ops_in_bar(12, 1), "previous": v0, "since": 0})
    assert r.status_code == 409 and r.json()["detail"]["moved"] == other
    assert current(signed_in, piece) == other

def test_a_changed_answer_is_a_second_row_and_names_both_answers(signed_in, worker): ...   # ["Bar 509: answer changed from right to wrong", "Bar 509: answered right"]
def test_a_choice_taken_names_what_was_taken_and_opens_its_version(signed_in, worker): ...
def test_undoing_across_a_batch_is_a_version_that_says_so(signed_in, worker): ...           # since 3, ops 1: "Undid 2 changes as a new version"
def test_asking_for_a_reading_again_is_in_the_history(signed_in, worker): ...
def test_a_rename_a_detail_and_making_a_version_current_are_in_the_history(signed_in, worker): ...
def test_a_piece_made_here_has_nothing_filled_in_twice(signed_in): ...
def test_a_refused_take_leaves_no_row(signed_in, worker): ...
```

- [ ] **Step 2: Run them to see them fail**

Run: `$PYTEST tests/test_server_events.py tests/test_server_editing.py`
Expected: FAIL (no rows; `previous` ignored).

- [ ] **Step 3: Implement** (`review` reads the old row before its `INSERT OR REPLACE`; `store_edit(row, ops, device, *, kind="edit", since=0, base=None)`)

- [ ] **Step 4: Run them to see them pass**

Run: `$PYTEST tests/test_server_events.py tests/test_server_api.py tests/test_server_actions.py tests/test_server_editing.py tests/test_server_details.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/sheeets/server/app.py src/sheeets/server/editing.py tests/test_server_events.py tests/test_server_editing.py
git commit -m "Every version made, every doubt answered or changed and every choice taken is in the piece's history, and a batch of edits names its own changes and is refused when another device saved first"
```

**Beta: yes** (server only).

---

### Task 5: Proofreading, drawings and sending write their history

**Files:**
- Modify: `src/sheeets/server/feedback.py` (`add_remark`, `withdraw_remark`, `proofread`, `send`, `withdraw`), `src/sheeets/server/viewer.py` (`push`, `state` ops)
- Test: `tests/test_server_events.py`

**Interfaces:**
- Lines (kind `proofread` unless said): whole piece `"Marked the whole piece proofread"` / `"Took back the proofread marks on the whole piece"`; range `f"Marked bars {first + 1}-{last + 1} proofread"` (one bar `f"Marked bar {first + 1} proofread"`; `not`: `"Took back the proofread mark on bars a-b"` / `bar a`); remarks `f"Bar {n}: marked wrong"`, `f"Bar {n}: the page is unclear"`, `f"Bar {n}: missing {what}"` (a scan pin `f"Page {page}: missing {what}"`), `f"Bar {n}: note “{text[:60]}”"`; withdrawn `f"Took back: {its line}"`; kind `drawing`: `f"Undid: {label}"` / `f"Did again: {label}"`; kind `piece`: `"Sent to the developers"` / `"Took back what was sent to the developers"`.

- [ ] **Step 1: Write the failing tests**

```python
def test_proofreading_marks_and_remarks_each_appear_once_with_their_words(signed_in, worker):
    ...   # mark bars 0-39, remark wrong on bar 12, withdraw it
    assert lines == ["Took back: Bar 12: marked wrong", "Bar 12: marked wrong", "Marked bars 1-40 proofread"]
def test_undoing_a_marking_is_a_row_of_its_own(signed_in, worker): ...
def test_sending_to_the_developers_is_in_the_history(signed_in, worker): ...
```

- [ ] **Step 2: Run them to see them fail** — `$PYTEST tests/test_server_events.py -k "proofreading or undoing or sending"` -> FAIL.

- [ ] **Step 3: Implement.**

- [ ] **Step 4: Run them to see them pass** — `$PYTEST tests/test_server_events.py tests/test_server_feedback.py tests/test_server_viewer.py` -> PASS.

- [ ] **Step 5: Commit**

```bash
git add src/sheeets/server/feedback.py src/sheeets/server/viewer.py tests/test_server_events.py
git commit -m "Proofread marks, remarks, markings undone or done again, and sending to the developers are in the piece's history"
```

**Beta: yes.**

---

### Task 6: Piece addresses, modes and redirects (pure)

**Files:**
- Create: `app/src/lib/piece/route.ts`, `route.test.ts`, `modes.ts`, `modes.test.ts`
- Modify: `app/src/lib/client.svelte.ts`, `nav.ts`, `update.ts`

**Interfaces:**
- Produces:
  ```ts
  export type Mode = "play" | "edit" | "check";
  export type PieceRoute =
    | { kind: "piece"; pieceId: string; mode: Mode; doubt: string; version: string }   // doubt "" | "12" | "b12.0"; version "" or an older one (Play only)
    | { kind: "setlist"; setlistId: string; entry: number; mode: Mode };
  export function pieceRoute(parts: string[]): PieceRoute | null;
  export function addressOf(r: PieceRoute): string;
  export function redirectOf(parts: string[]): string | null;
  export function modeKey(e: Pick<KeyboardEvent, "key" | "altKey" | "ctrlKey" | "metaKey" | "shiftKey">): Mode | null;   // Alt+1, Alt+2, Alt+3
  export function modesFor(piece: Pick<Piece, "scan_pages" | "current_version_id">): Mode[];
  export function settledMode(wanted: Mode, piece: Pick<Piece, "scan_pages" | "current_version_id">): Mode;
  export const MODE_NAMES: Record<Mode, string>;   // Play, Edit, Check
  export function replaceRoute(path: string): void;   // client.svelte.ts: history.replaceState, then route.parts
  ```
  Addresses `piece/<id>/<mode>[/<doubt>]`, `piece/<id>/play/v/<version>`, `play/<setlist>[/<entry>[/<mode>]]` (mode left out for Play). Redirects: `view/<id>` -> `piece/<id>/play`; `edit/<id>` -> `piece/<id>/edit`; `edit/<id>/<doubt>` -> `piece/<id>/check/<doubt>`; `review/<id>`, `proof/<id>` -> `piece/<id>/check`; `proof` -> `review`; `piece/<id>` -> `piece/<id>/play`. `nav.section`: `piece` -> library, `play` -> setlists. `update.mayInterrupt` false on `piece` and `play`.

- [ ] **Step 1: Write the failing tests**

```ts
it("an old doubt link lands in Check on that doubt", () => {
  expect(redirectOf(["edit", "p1", "12"])).toBe("piece/p1/check/12");
  expect(redirectOf(["review", "p1"])).toBe("piece/p1/check");
  expect(redirectOf(["proof"])).toBe("review");
  expect(redirectOf(["library"])).toBeNull();
});
it("a piece address round-trips through its parts", () => {
  for (const a of ["piece/p1/play", "piece/p1/check/12", "piece/p1/play/v/v9", "play/s1/2/edit", "play/s1/2"]) expect(addressOf(pieceRoute(a.split("/"))!)).toBe(a);
});
it("Alt and a digit change mode and nothing else does", () => {
  expect(modeKey({ key: "2", altKey: true, ctrlKey: false, metaKey: false, shiftKey: false })).toBe("edit");
  expect(modeKey({ key: "2", altKey: false, ctrlKey: false, metaKey: false, shiftKey: false })).toBeNull();
});
it("a piece with no scan has no Check and is shown in Play when Check is asked for", () => {
  expect(modesFor({ scan_pages: 0, current_version_id: "v" })).toEqual(["play", "edit"]);
  expect(settledMode("check", { scan_pages: 0, current_version_id: "v" })).toBe("play");
});
it("a piece not read yet is only played", () => expect(settledMode("edit", { scan_pages: 3, current_version_id: null })).toBe("play"));
```

- [ ] **Step 2: Run them to see them fail** — `cd app && npx vitest run src/lib/piece` -> FAIL, cannot resolve `./route`.

- [ ] **Step 3: Implement.**

- [ ] **Step 4: Run them to see them pass** — `cd app && npx vitest run && npx svelte-check` -> PASS.

- [ ] **Step 5: Commit**

```bash
git add app/src/lib/piece app/src/lib/client.svelte.ts app/src/lib/nav.ts app/src/lib/update.ts
git commit -m "Addresses for one screen per piece with its mode in them, the old addresses redirected there, and the modes a piece has"
```

**Beta: no.**

---

### Task 7: The live drawing, kept on the device

**Files:**
- Create: `app/src/lib/piece/kept.ts`, `kept.test.ts`, `app/src/lib/piece/drawing.svelte.ts`, `drawing.test.ts`
- Modify: `src/sheeets/server/desk.py` (`preview` returns `"starts"`), `app/src/lib/editor.ts` (`Preview.starts: number[]`), `tests/test_server_editing.py`

**Interfaces:**
- Produces (Python): `Desk.preview(...)` answers also `"starts": starts` (the first bar of each page in this view). The worker runs the same file, so both ways answer it.
- Produces (`kept.ts`):
  ```ts
  export const KEPT_BYTES = 64 * 1024 * 1024;
  export interface KeptStore { get(key: string): Promise<Preview | null>; put(key: string, page: Preview): Promise<void>; rename(fromPrefix: string, toPrefix: string): Promise<void>; size(): Promise<number>; }
  export function keptStore(name?: string): Promise<KeptStore>;   // IndexedDB "sheeets-drawings"; a memory store where IndexedDB refuses
  export function memoryStore(): KeptStore;
  export function pageKey(state: string, print: string, page: number): string;   // `${state}|${print}|${page}`
  export function stateKey(versionId: string, unsent: Op[]): string;            // versionId, or `${versionId}+${hash}` (FNV-1a of JSON) with unsent operations
  ```
  `put` drops the least recently read pages while the total is over `KEPT_BYTES`.
- Produces (`drawing.svelte.ts`):
  ```ts
  export const IN_MEMORY = 16;
  export class Drawing {
    constructor(deps: { desk: DeskLike; kept: KeptStore; version: string; unsent: () => Op[]; view: Record<string, string> });
    state: string; pages: number; starts: number[];          // $state
    shown: Map<number, Preview>;                              // $state.raw: drawn pages in memory, at most IN_MEMORY
    now(page: number): Preview | null;                        // what is here without waiting
    want(page: number): Promise<Preview>;                     // kept first, then the desk (the server where the device's editor is not ready: `desk.post` already chooses)
    keepReady(pages: number[]): void;                         // the ready set first, in order; nothing else is asked
    pageOf(measure: number): number;                          // from starts
    edited(got: Preview): void;                               // after a press: its page replaced; another page kept only if its first bar and its bars' ids are unchanged
    saved(newVersion: string): Promise<void>;                 // the state renamed in memory and in the kept store; nothing redrawn
    setView(view: Record<string, string>): void;              // another print: pages asked again (kept first)
  }
  ```
  `DeskLike` is defined here (moved later into `editsession` imports): `open`, `ready`, `quick`, `post`, `saved`, as `lib/desk.ts`'s `Desk`.

- [ ] **Step 1: Write the failing tests**

```ts
it("a page kept from last time is shown before anything is asked", async () => {
  const kept = memoryStore(); await kept.put(pageKey("v1", "page", 1), pageOf(1));
  const d = drawing({ kept }); const got = await d.want(1);
  expect(got.svg).toBe(pageOf(1).svg); expect(desk.posts).toHaveLength(0);
});
it("with the device's editor not ready the server is asked at once", async () => {
  desk.isReady = false; await drawing().want(2); expect(desk.serverPosts).toHaveLength(1);   // desk.post with ready() false goes to the server
});
it("only the pages a turn can reach are asked for", () => { const d = drawing(); d.keepReady([4, 5, 3]); expect(desk.asked).toEqual([4, 5, 3]); });
it("no more than sixteen drawings are held in memory", async () => { const d = drawing(); for (let p = 1; p <= 30; p++) await d.want(p); expect(d.shown.size).toBe(16); });
it("an edit redraws its page and keeps a later page whose bars did not move", () => {
  const d = drawingWith([1, 2, 3]); d.edited({ ...pageOf(2), starts: sameStarts });
  expect([...d.shown.keys()].sort()).toEqual([1, 2, 3]);
  d.edited({ ...pageOf(2), starts: shiftedFrom3 }); expect(d.shown.has(3)).toBe(false);
});
it("a saved batch renames the drawing instead of drawing it again", async () => { /* stateKey v1+hash -> v2: kept.get(pageKey("v2","page",1)) is the same svg; desk.posts unchanged */ });
it("the kept store lets the oldest page go past its size", async () => { /* KEPT_BYTES small in the test store: the first put is gone */ });
```
Python: `def test_a_preview_says_where_each_page_begins(...)`: `starts[0] == 0`, `len(starts) == pages`, strictly increasing.

- [ ] **Step 2: Run them to see them fail** — `cd app && npx vitest run src/lib/piece/kept.test.ts src/lib/piece/drawing.test.ts`; `$PYTEST tests/test_server_editing.py -k starts` -> FAIL.

- [ ] **Step 3: Implement.**

- [ ] **Step 4: Run them to see them pass** — `cd app && npx vitest run && npx svelte-check`; `$PYTEST tests/test_server_editing.py tests/test_desk.py` (whichever desk tests exist) -> PASS.

- [ ] **Step 5: Commit**

```bash
git add app/src/lib/piece/kept.ts app/src/lib/piece/kept.test.ts app/src/lib/piece/drawing.svelte.ts app/src/lib/piece/drawing.test.ts app/src/lib/editor.ts src/sheeets/server/desk.py tests/test_server_editing.py
git commit -m "One live drawing of a piece's state, its pages asked for only where a turn can reach, held sixteen at a time, and kept on the device to show at once next time"
```

**Beta: no.**

---

### Task 8: One page component and its arrangements

**Files:**
- Create: `app/src/lib/piece/stack.ts`, `stack.test.ts`, `app/src/components/piece/Page.svelte`, `app/src/components/piece/PageStack.svelte`

**Interfaces:**
- Consumes: Task 7 (`Drawing`, `Preview`); `lib/viewer.ts` (`Leaf`, `screens`, `screenOf`, `turn`, `pageSize`, `Zoom`, `zoomed`); `lib/drawn.ts`; `lib/marks.ts`.
- Produces (`stack.ts`, pure):
  ```ts
  export type Arrangement = "stand" | "desk";
  export const READY_MOST = 6;
  export function readyPages(list: number[][], all: Leaf[], screen: number, half: boolean): Leaf[];   // shown screen, the screens either side, the half-turn screen; at most READY_MOST pages
  export type Spot = { leaf: number; left: number; top: number; width: number; height: number; visible: boolean; clip: number | null };
  export function spots(a: Arrangement, ready: Leaf[], shown: number[], sizes: Map<number, { width: number; height: number }>, stage: { width: number; height: number }, fold: number | null): Spot[];
  export function boxesOf(drawn: Drawn, page: number, width: number): PageIndex["boxes"];   // a drawn page's bars as page fractions, for markings, doubts and the heard bar
  ```
- Produces (`Page.svelte`, from `Sheet.svelte` with `PageLayer`'s overlays): props `{ preview: Preview; width: number; paper: Paper; presentation: "dom" | "picture"; edit: SheetEditProps | null; marks: { items: Placed[]; hide; ghost; live; picked } | null; tones: { bars: Span[]; look: (b: Span) => { tone: Tone; noted?: boolean }; chosen: number | null } | null; doubts: Rect[]; heard: Rect | null; onpresented: () => void; ontapbar?: (bars: Span, staff: number) => void }`, where `SheetEditProps` is `Sheet`'s present props from `selection` to `onturn`. It keeps the last 4 drawings laid out (`content-visibility: hidden`) as Sheet does; `presentation: "picture"` draws the same SVG once into a canvas at the page's size (the measuring switch `pictures`). Root `.page` with `data-page`, `data-drawn`. It never sets its own width mid-gesture.
- Produces (`PageStack.svelte`): props `{ drawing: Drawing; arrangement: Arrangement; leaves: Leaf[]; list: number[][]; screen: number; half: boolean; fold: number | null; zoom: Zoom; deskZoom: number; perPage: (leaf: number) => PageExtras }`; renders `readyPages` in **one keyed `{#each}`** (key: leaf index), each a `Page` (or a `ScanLeaf` canvas for a scan page, or a set list card) placed by `spots`; turn animation as Viewer's `settle` on the spots' elements; the pinch is a transform of the shown screen's container; `desk` is the shown page in a scroll box (`Sheet`'s box rules: pinch, sideways sweep turns, scroll). Exports `element(leaf: number): HTMLElement | null`, `pageEl(): HTMLElement | null` (the shown page), `scrollBox(): HTMLElement | null`. Changing `arrangement` changes styles only: no `Page` is unmounted or remounted.

- [ ] **Step 1: Write the failing tests**

```ts
it("a single-page stand keeps the page shown and the one either side ready", () => expect(readyPages(single(10), leaves10, 4, false).map((l) => l.page)).toEqual([5, 4, 6]));
it("two pages a screen keep six ready and no more", () => expect(readyPages(twos(10), leaves10, 2, false)).toHaveLength(6));
it("a half turn keeps the next screen ready too", () => { /* half true at the last screen but one: its next screen included */ });
it("a 600-bar piece keeps no more pages ready than a short one", () => expect(readyPages(single(120), leaves120, 60, false)).toHaveLength(3));
it("the desk shows the page Play showed, alone, at the same width", () => {
  const s = spots("desk", readyOf([4, 5, 6]), [5], sizes(700, 990), { width: 800, height: 1200 }, null);
  expect(s.filter((x) => x.visible).map((x) => [x.leaf, x.width])).toEqual([[5, 700]]);
});
it("a drawn page's bars become fractions of the page", () => expect(boxesOf(drawnTwoBars, 3, 700)[0].slice(0, 2)).toEqual([3, 0]));
```

- [ ] **Step 2: Run them to see them fail** — `cd app && npx vitest run src/lib/piece/stack.test.ts` -> FAIL, cannot resolve `./stack`.

- [ ] **Step 3: Implement `stack.ts`, `Page.svelte`, `PageStack.svelte`** (`Sheet.svelte` stays, unused by them, until Task 12 removes it).

- [ ] **Step 4: Run them to see them pass** — `cd app && npx vitest run && npx svelte-check` -> PASS.

- [ ] **Step 5: Commit**

```bash
git add app/src/lib/piece/stack.ts app/src/lib/piece/stack.test.ts app/src/components/piece/Page.svelte app/src/components/piece/PageStack.svelte
git commit -m "One page component for every mode, and the stand's and the desk's arrangements of it, keeping ready only the pages a turn can reach"
```

**Beta: no.**

---

### Task 9: The piece screen, with Play on the live drawing

**Files:**
- Create: `app/src/lib/piece/entries.svelte.ts`, `app/src/routes/Piece.svelte`, `app/src/components/piece/{PieceBar,ModeBar,MoreMenu,Stand,PlayPanels,PlayTools}.svelte`
- Modify: `app/src/App.svelte`, `app/src/lib/pages.ts` (scorePath goes), `app/src/lib/offline/{local.ts,keep.ts}`, `app/src/lib/desk.ts` (the zip and `edit/desk` asked through `way`, so the app's copy keeps them), links in `Library`, `NewPiece`, `JobRow`, `EditorInstruments`, walks `view-walk`, `offline-walk`, `listen-walk`, `head-look`, `mode-switch` (new checks)
- Delete: `app/src/routes/Viewer.svelte`, `app/src/components/viewer/PageLayer.svelte`

**Interfaces:**
- Consumes: Tasks 6, 7, 8, and `lib/measure.svelte.ts` (`offer`, `off`).
- Produces (`entries.svelte.ts`), Viewer's loading moved: `Entry` gains `drawing: Drawing | null` and `version: Version | null`, loses `indexes` (pages, starts and boxes come from the drawing); `class Entries { list; setlist; prefsAll; sheet; loading; fatal; notice; effs; constructor(api, ids: { pieceId?; setlistId?; versionId? }); print(values, size?); prof(e); open(measure, settled, start): Promise<{ entry: number; page: number }>; patch(i, c); refreshUnread(); versionMade(i, versionId): Promise<void> }`.
- Produces (`Stand.svelte`): Viewer's turning, markings input and tools state, listening, zoom and keys, moved; props `{ entries: Entries; stack: PageStack; active: boolean; bar: Snippet }`; exports `leave(): void` (commit an open text box, cancel a drag, end a pinch at whole page, stop listening, sync markings), `place(): PlayPlace`, `goToBar(entry: number, stored: number | null): void`. Markings are laid out with `boxesOf` from each drawn page (`View` index built from the drawn pages; a bar the unsent edits put in has no stored number and carries no marking). It offers the measuring probe (`turn`, `pinch`, `open`, `noop`) and reads `off`.
- Produces: `ModeBar.svelte` `{ mode; modes; onmode }` (icons `BookOpen`/`FileMusic`/`ListChecks`, words hidden under 700 px, `data-piece-mode-button`); `PieceBar.svelte` `{ title; sub?; mode; modes; onmode; onback; tools?; more?; overlay? }`; `MoreMenu.svelte` `{ piece; version; onhistory; onsaid?; onerror }` (downloads, read again, check more thoroughly, delete, History).
- Produces (`Piece.svelte`): props `{ route: PieceRoute }`; owns `Entries`, the shown mode (`settledMode`), `replaceRoute` on a change, `modeKey`; renders `PieceBar`, one `PageStack`, `Stand` (Play), and, until Tasks 12 and 14, the old `Editor` / `Review` for `edit` / `check` over it.
- `App.svelte`: `redirectOf` applied with `replaceRoute`, except `review/<id>` and `proof/<id>` until Task 14 (one guarded `if` naming Task 14); `{#key}` on `piece:<id>` or `play:<setlist>`.
- Offline: `local.ts` keeps `GET /api/versions/<v>/edit/desk` answers (narrow `AROUND` to its POSTs); `keep.ts` keeps, for each piece, its version, `edit/desk`, the index for this device's prints and its scan, instead of the engraved pages; the desk zip is fetched through `way.fetch` and kept.

- [ ] **Step 1: Add the walk checks** (`mode-switch.mjs`)

```js
check("an old link to the stand lands on the piece screen in Play", (await go(`#/view/${piece}`)).endsWith(`#/piece/${piece}/play`), true);
check("a second open shows the kept drawing before any page is asked for", await secondOpen(), { drawnBeforeRequest: true });
check("Check is not offered on a piece with no scan", await page.locator('[data-piece-mode-button="check"]').count(), 0);
check("on a 600-bar piece the stand keeps at most six pages in the document", await countPagesWhileTurning(big, 20), { most: 6 });
```
and in `offline-walk.mjs`: open once online, then with the network off and the server stopped, reopen through `#/piece/<id>/play` and through `#/view/<id>`; the page shows and turns.

- [ ] **Step 2: Run them to see them fail** — build; `node tools/mode-switch.mjs ... work/t9 --bars 600` -> FAIL "an old link to the stand lands on the piece screen in Play".

- [ ] **Step 3: Implement; move Viewer's code (bodies kept) into `Stand`, `PlayPanels`, `PlayTools`; delete `Viewer.svelte` and `PageLayer.svelte`; change the links** (`#/view/<id>` -> `#/piece/<id>/play`, Library Edit -> `#/piece/<id>/edit`, Review -> `#/piece/<id>/check`, NewPiece -> `piece/<id>/edit`). `Stand` stays under 1,100 lines, `Piece.svelte` under 450.

- [ ] **Step 4: Run them**

Run: `cd app && npx vitest run && npx svelte-check`; build; `mode-switch.mjs` (Step 1's checks ok), `view-walk.mjs`, `offline-walk.mjs`, `listen-walk.mjs`; `turn-latency.mjs` (PC regression: x6 medians within 5 % of Task 2's, or say why in `NOTES.md`); the measuring page in Edge.
Expected: no FAIL.

- [ ] **Step 5: Commit**

```bash
git add -A app/src app/tools NOTES.md
git commit -m "One screen for a piece and for a set list, with Play on the live drawing: the stand as it was, the kept drawing shown at once, and the old addresses leading there"
```

**Beta: yes.** Ask the owner for a measuring run (turn, open, pinch) against Task 1's figures.

---

### Task 10: An edit session that outlives its surface

**Files:**
- Create: `app/src/lib/piece/editsession.svelte.ts`, `editsession.test.ts`
- Modify: `app/src/routes/Editor.svelte` (uses it)

**Interfaces:**
- Consumes: Task 7 (`Drawing`, `DeskLike`).
- Produces:
  ```ts
  export type Where = { page?: number; focus?: { part: number; measure: number } };
  export const UNREACHABLE = "Editing needs the server or this device's editor, and neither can be reached. Play still works.";
  export class EditSession {
    constructor(deps: { desk: DeskLike; drawing: Drawing; base: Version; history?: History; onpush: (h: History) => void });
    base: Version; history: History; preview: Preview | null; known: Map<string, Bar>;   // $state.raw
    busy: boolean; redrawing: boolean; error: string; note: string;
    view: Record<string, string>;
    queue(work: () => unknown): Promise<unknown>;
    idle(): Promise<void>;                  // every queued press done
    refresh(where: Where | null, changed?: boolean): Promise<Preview | null>;
    quickly(): Promise<Preview | null | false>;
    drawSoon(): void;                       // its result goes to drawing.edited
    push(step: Op[]): void;                 // history, then onpush(history)
    fromSnap(): Preview | null;
    stepBack(): Promise<Preview | null>;
    stepAgain(): Promise<Preview | null>;
    rebased(onto: Version, history: History): void;   // the autosave moved the base
  }
  ```
  Bodies are `Editor.svelte`'s `queue`, `keepSnap`, `fromSnap`, `refresh`, `quickly`, `drawSoon`, undo and redo, moved; no `save`, no drafts. A failed `refresh` with `status === 0` sets `error = UNREACHABLE`.

- [ ] **Step 1: Write the failing tests**

```ts
it("a press is handed on at once with the history it makes", () => { const seen: History[] = []; const s = session({ onpush: (h) => seen.push(h) }); s.push([op("write")]); expect(seen[0].done).toEqual([[op("write")]]); });
it("presses queued before the surface goes are still done", async () => { const s = session(); s.queue(async () => { s.push([op("write")]); await s.quickly(); }); /* surface unmounts */ await s.idle(); expect(s.history.done).toHaveLength(1); });
it("undo shows a state drawn before with no trip", async () => { /* push, refresh, push, refresh, stepBack: desk.post called twice */ });
it("an edit the version refuses is dropped and said", async () => { /* quick throws 409 {op: 0} */ });
it("with nothing reachable, entering editing says so and nothing else breaks", async () => { /* desk.post rejects status 0: refresh null, error UNREACHABLE */ });
```

- [ ] **Step 2: Run them to see them fail** — `cd app && npx vitest run src/lib/piece/editsession.test.ts` -> FAIL.

- [ ] **Step 3: Implement; make `Editor.svelte` use it (its Save still posts as before until Task 12).**

- [ ] **Step 4: Run them** — `cd app && npx vitest run && npx svelte-check`; build; `touch-walk.mjs`, `entry-walk.mjs`, `edit-walk.mjs` -> no FAIL.

- [ ] **Step 5: Commit**

```bash
git add app/src/lib/piece/editsession.svelte.ts app/src/lib/piece/editsession.test.ts app/src/routes/Editor.svelte
git commit -m "The editor's history, drawings and queue in a session of their own that lasts as long as the piece's screen"
```

**Beta: yes** (no visible change).

---

### Task 11: Autosave

**Files:**
- Create: `app/src/lib/piece/autosave.svelte.ts`, `autosave.test.ts`
- Modify: `app/src/lib/editor.ts` (`saveDraft`/`loadDraft` removed; `loadLegacyDraft(storage, versionId): Op[][]` kept for one release)

**Interfaces:**
- Consumes: Task 4's `previous`/`since`/409; `GET /api/versions/{old}/diff/{new}` (`{bars_old, bars_new, staves_old, staves_new, changes: [{part, new, ...}]}`).
- Produces:
  ```ts
  export const QUIET_MS = 3000;
  export type Line = "Saved" | "Saving" | "Not sent yet: no connection";
  export type Unsent = { pieceId: string; base: string; previous: string; history: History; sent: number; at: number; takes: { doubt: number; instrument?: string }[] };   // localStorage `sheeets.unsent.<pieceId>`
  export function touched(ops: Op[]): Set<string>;                         // "part:measure" each operation names, ranges included
  export function rebaseApplies(diff: Diff, ops: Op[]): boolean;          // bars and staves counts equal, and no changed bar among touched(ops)
  export class Autosave {
    constructor(deps: { api: Pick<Api, "get" | "post">; storage: Keeper; pieceId: string; base: Version; now?: () => number; ask: (q: { changes: number; at: number }) => Promise<"on-top" | "discard"> });
    unsent: Unsent | null; line: Line; changes: number;                  // $state; changes = operations not yet in a version
    pressed(history: History): void;                                       // kept at once; a batch QUIET_MS after the last
    flush(): Promise<void>;                                                // now: mode change, leaving, hidden, pagehide
    take(doubt: number, instrument?: string): Promise<string | null>;     // after the unsent edits, on top; offline it waits and resolves when sent
    onversion: (v: string, history: History, sent: number) => void;        // a batch or a take made a version
    retry(): void;                                                         // on "online" and every 15,000 ms while unsent
  }
  ```
  A batch posts `POST /api/versions/{base}/edits {ops: flat(history), previous, since: sent}`. On `409 moved`: when `flat(history)` still begins with the `sent` operations already in `previous`, it reads the diff `previous` -> moved; if `rebaseApplies` holds for `ops[sent:]`, it posts those to `moved` with `base: previous` and the session's base becomes the new version (history = the rebased operations; the undo stack before is said to end in `note`); otherwise it keeps everything and calls `ask` ("Your N changes from <time> were made on a version another device has since changed in the same bars." with "Put them on top anyway" and "Discard"). Status 0: kept, `line = "Not sent yet: no connection"`. An old `sheeets.draft.<version>` found for the base is taken in as unsent edits.

- [ ] **Step 1: Write the failing tests** (fake api, fake timers)

```ts
it("a press is on the device at once and sent three seconds after the last", async () => {
  const a = autosave(); a.pressed(hist(1)); expect(JSON.parse(storage.getItem("sheeets.unsent.p1")!).history.done).toHaveLength(1);
  vi.advanceTimersByTime(2999); expect(api.posts).toHaveLength(0);
  a.pressed(hist(2)); vi.advanceTimersByTime(3000); await settle(); expect(api.posts).toEqual([{ path: "/api/versions/v0/edits", body: { ops: flat(hist(2)), previous: "v0", since: 0 } }]);
});
it("changing mode sends at once", async () => { const a = autosave(); a.pressed(hist(1)); await a.flush(); expect(api.posts).toHaveLength(1); });
it("edits made offline survive the app being closed and are sent once when it can", async () => {
  api.offline = true; autosave().pressed(hist(2)); await vi.runAllTimersAsync();
  const again = autosave(); expect(again.line).toBe("Not sent yet: no connection"); expect(again.changes).toBe(2);
  api.offline = false; again.retry(); await settle(); expect(api.posts.filter((p) => !p.failed)).toHaveLength(1);
});
it("a choice taken waits for the edits before it and is made on top of them", async () => { /* pressed, take(3): POST edits then POST /api/versions/v1/doubts/3/take */ });
it("another device's save under bars not touched: the edits go on top, and the history will say so", async () => { /* 409 moved v9, diff with no change in touched: POST /api/versions/v9/edits {base: v0} */ });
it("another device's save in the same bars: nothing is sent, nothing is lost, the owner is asked", async () => { /* diff changes bar 12: ask called; unsent kept */ });
it("an operation names the bars it touches, a range all of them", () => expect([...touched([{ op: "clear", part: "P1", measure: 3, to_measure: 5 }])]).toEqual(["P1:3", "P1:4", "P1:5"]));
it("a draft kept by the old editor becomes unsent edits", () => { /* sheeets.draft.v0 present: changes 1, the old key removed after the first batch */ });
```

- [ ] **Step 2: Run them to see them fail** — `cd app && npx vitest run src/lib/piece/autosave.test.ts` -> FAIL.

- [ ] **Step 3: Implement.**

- [ ] **Step 4: Run them to see them pass** — `cd app && npx vitest run && npx svelte-check` -> PASS.

- [ ] **Step 5: Commit**

```bash
git add app/src/lib/piece/autosave.svelte.ts app/src/lib/piece/autosave.test.ts app/src/lib/editor.ts app/src/lib/editor.test.ts
git commit -m "Edits save themselves a few seconds after the last press, wait on the device with no connection, go on top of another device's save where they still apply, and are never lost"
```

**Beta: no** (nothing uses it yet).

---

### Task 12: Edit on the piece screen

**Files:**
- Create: `app/src/lib/piece/handover.ts`, `handover.test.ts`, `app/src/components/piece/{EditSurface,EditPanels,SaveState}.svelte`
- Modify: `app/src/routes/Piece.svelte`, `Stand.svelte` (`goToBar`), walks `touch-walk`, `entry-walk`, `edit-walk`, `edit-speed`, `touch-speed`, `hear`, `score-walk`, `tablet-walk`, `mode-switch`
- Delete: `app/src/routes/Editor.svelte`, `app/src/components/edit/Sheet.svelte`

**Interfaces:**
- Consumes: Tasks 8-11.
- Produces (`handover.ts`):
  ```ts
  export type PlayPlace = { entry: number; page: number; surface: "score" | "scan"; zoom: Zoom; two: boolean };
  export function deskPage(place: PlayPlace, starts: number[], bookmarkBar: number | null): number;   // score: the page itself; scan: the page of the bookmark's bar, else 1
  export function storedOf(origins: (number | null)[], draft: number): number | null;   // the stored bar a drawn bar came from, or the nearest before it that has one
  export function deskZoomOf(z: Zoom): number;                 // Math.min(4, Math.max(1, Math.round(z.z * 4) / 4))
  export function centreOf(z: Zoom, stage: { width: number; height: number }, page: { left: number; top: number; width: number; height: number }): { fx: number; fy: number };
  export function scrollFor(at: { fx: number; fy: number }, box: { width: number; height: number }, page: { width: number; height: number }): { left: number; top: number };
  ```
- Produces (`EditSurface.svelte`): Editor's selection, writing, `run`/`carryOut`, questions, `pressed`, `hint` and the Palette, Ask, signs and rest strips, pages pill with `Listen`, moved, acting on `stack.pageEl()`'s `Page` through its `edit` props; props `{ session: EditSession; autosave: Autosave; piece: Piece; prefs: AllPrefs; active: boolean; side: "piece" | "changes" | "bar" | null; onbar?: (b: Bar | null) => void }`; exports `leave(): { measure: number | null }` (closes a question, lets the queue run), `jumpTo(p, measure)`. Its view is Play's print in Select and Write alike. It offers the probe's `write`, `undo`, `mode`. Write's icon is `Pencil` until Task 16.
- Produces: `EditPanels.svelte` (Piece, Changes, and Bar without `BarFeedback`: length, voices, `EditorTexts`, bar buttons stay in Edit, for a piece with no scan has no Check); `SaveState.svelte` `{ line: Line; changes: number }` in the bar, quiet, never over the music.
- Host rules: one `EditSession` and one `Drawing` per entry, one `Autosave` per piece, made on first need and kept until the screen closes. Entering Edit: `Stand.leave()`, the arrangement becomes `desk` on `deskPage(...)`, `deskZoomOf`, `scrollFor(centreOf(...))`, `autosave.flush()` on every mode change. Leaving Edit for Play: `EditSurface.leave()`, then `goToBar` only when the bar is not on Play's page; Play's zoom is its own. Leaving the screen or the app going to the background: `autosave.flush()`. `Piece` sets `data-unsent`.

- [ ] **Step 1: Write the failing tests**

```ts
it("Edit opens on the page Play shows", () => expect(deskPage({ entry: 0, page: 4, surface: "score", zoom: WHOLE, two: true }, [0, 20, 40, 60, 80], null)).toBe(4));
it("a scan on the stand opens Edit at the page of the bar last seen", () => expect(deskPage({ entry: 0, page: 2, surface: "scan", zoom: WHOLE, two: false }, [0, 20, 40], 25)).toBe(2));
it("Play's pinch becomes the desk's nearest size", () => expect(deskZoomOf({ z: 1.6, x: -10, y: -40 })).toBe(1.5));
it("the music under the middle of the screen stays under it", () => {
  const at = centreOf({ z: 2, x: -400, y: -600 }, { width: 800, height: 1200 }, { left: 0, top: 0, width: 800, height: 1131 });
  expect(scrollFor(at, { width: 800, height: 1100 }, { width: 1600, height: 2262 })).toEqual({ left: 400, top: 650 });
});
```
`mode-switch.mjs` gains:
```js
check("entering Edit draws nothing, not even a multi-bar rest opened", await switchCost("edit"), { drawn: 0, requests: 0 });
await writeOneNote(); await modeButton("play").tap();
check("Play shows the note just written", await noteVisibleInPlay(), true);
await page.context().setOffline(true); await writeOneNote(); await page.reload();
check("an edit made offline is still there after the app is closed", [await attr(".piece", "data-unsent"), await saveStateText()], ["1", "Not sent yet: no connection"]);
await page.context().setOffline(false); await waitForText("Saved");
check("it is sent once and is in the history", await historyLines(/^Saved 1 change/), 2);   // the online note and the offline one, one row each
await pinchStart(); await page.keyboard.press("Alt+2"); await pinchEnd(); await page.keyboard.press("Alt+1");
check("a pinch cut short by a mode change leaves the page whole", await attr(".viewer", "data-zoom"), "100");
await pressNotesFast(3); await page.keyboard.press("Alt+1"); await waitForText("Saved");
check("presses still queued at a mode change are sent in its batch", await historyTop(), "Saved 3 changes in bar 1 as a new version");
```

- [ ] **Step 2: Run them to see them fail** — `cd app && npx vitest run src/lib/piece/handover.test.ts` -> FAIL; build; `mode-switch.mjs` -> FAIL "no page is fetched or drawn on a mode change".

- [ ] **Step 3: Implement; move the walks to `#/piece/<id>/edit` (no Save button: they wait for "Saved"); delete `Editor.svelte` and `Sheet.svelte`.**

- [ ] **Step 4: Run them**

Run: `cd app && npx vitest run && npx svelte-check`; build; `mode-switch.mjs`, `touch-walk.mjs`, `entry-walk.mjs`, `edit-walk.mjs`, `score-walk.mjs`, `tablet-walk.mjs`; `touch-speed.mjs ... 6` (PC regression: write ghost, undo, redo within 10 % of 12 / 21 / 28 ms); `turn-latency.mjs`.
Expected: no FAIL; figures into `NOTES.md`.

- [ ] **Step 5: Commit**

```bash
git add -A app/src app/tools NOTES.md
git commit -m "Edit on the piece's own screen: the same drawing with the note tools, entered and left without drawing anything, every edit saved by itself and shown in Play"
```

**Beta: yes** (Play + Edit). Ask the owner for a full measuring run.

---

### Task 13: Checking a version

**Files:**
- Create: `app/src/lib/piece/checking.svelte.ts`, `checking.test.ts`
- Modify: `app/src/lib/doubts.ts` (+ test)

**Interfaces:**
- Consumes: Task 11 (`Autosave.take`); existing `Outbox`, `reviewOrder`, `toAnswer`, `nextToAnswer`, `request`, `staysPut`, `sameBar`, `canUndo`, `withMark`, `withRemark`, `withoutRemark`.
- Produces: `doubtsOn(order: Doubt[], part: string, first: number, last?: number): Doubt[]` in `doubts.ts`, and
  ```ts
  export type Selected = { part: string; measure: number; upTo: number };   // stored bars of the saved version
  export class Checking {
    constructor(deps: { api: Pick<Api, "get" | "put" | "post" | "del">; piece: Piece; version: Version; autosave: Autosave; onversion: (v: Version) => void });
    version: Version; feedback: PieceFeedback | null; look: Look | null; selected: number | null; bar: Selected | null;
    done: Done[]; busy: boolean; error: string; note: string; waiting: number[];   // doubts whose choice waits to be sent
    readonly order: Doubt[]; readonly left: number;
    load(): Promise<void>; pick(d: Doubt): Promise<void>; pickBar(b: Selected): void;
    answer(d: Doubt, state: Doubt["state"]): void;
    take(index: number, instrument?: string): Promise<void>;   // through autosave.take; offline it waits, listed in `waiting`
    undo(): Promise<void>; tell(next: PieceFeedback, send: () => Promise<unknown>): void;
    say(kind: Remark["kind"], what: string, pin: { page: number; x: number; y: number; text: string }): void;
    all(state: "proofread" | "not"): void; withdraw(r: Remark): void; close(): void;
  }
  ```
  Bodies from `Review.svelte` and `Proofread.svelte`, moved; the take goes through the autosave instead of posting itself.

- [ ] **Step 1: Write the failing tests**

```ts
it("a choice is made after the edits not yet sent, on top of them", async () => { const c = checking({ autosave: fakeAutosave }); await c.take(3); expect(fakeAutosave.takes).toEqual([{ doubt: 3 }]); expect(api.posts.some((p) => p.endsWith("/take"))).toBe(false); });
it("a choice made offline waits and says so", async () => { fakeAutosave.offline = true; const c = checking(); c.take(3); expect(c.waiting).toEqual([3]); });
it("picking a doubt selects its bar, and picking a bar selects its first doubt to answer", async () => { /* as before */ });
it("a bar with no doubt is selected with none", () => { /* selected null */ });
it("answers go out in the order they were given", async () => { /* PUTs in order */ });
it("doubts on a bar are those of its part or of no part", () => expect(doubtsOn(order, "P1", 12).map((d) => d.index)).toEqual([4, 7]));
```

- [ ] **Step 2: Run them to see them fail** — `cd app && npx vitest run src/lib/piece/checking.test.ts src/lib/doubts.test.ts` -> FAIL.

- [ ] **Step 3: Implement.**

- [ ] **Step 4: Run them to see them pass** — `cd app && npx vitest run && npx svelte-check` -> PASS.

- [ ] **Step 5: Commit**

```bash
git add app/src/lib/piece/checking.svelte.ts app/src/lib/piece/checking.test.ts app/src/lib/doubts.ts app/src/lib/doubts.test.ts
git commit -m "Doubts and proofreading of one version in one place, a choice made on top of the edits not yet sent"
```

**Beta: no.**

---

### Task 14: Check on the piece screen

**Files:**
- Create: `app/src/components/piece/{CheckLayout,CheckSidebar,SaidPanel}.svelte`
- Modify: `app/src/routes/Piece.svelte`, `app/src/App.svelte` (remove Task 9's guard), `app/src/routes/Review.svelte` (the list only), `app/src/components/{DoubtChoices,DoubtRow,Compare}.svelte` ("Correct this bar" calls `onfix`; take buttons carry `data-take`), walks `doubts-walk`, `proof-walk`, `instrument-walk`, `press-latency`, `shots-doubts`, `mode-switch`
- Delete: `app/src/routes/Proofread.svelte`, `app/src/components/desk/{Desk,Modes,Reading}.svelte`

**Interfaces:**
- Consumes: Tasks 8, 12, 13.
- Produces (`CheckLayout.svelte`): `{ scan: Snippet | null; sidebar: Snippet; tools?: Snippet }` around the shared `PageStack` (which `Piece` positions in its page slot): wider than 1279 and taller than 820 px: scan 31 %, page, sidebar `clamp(340px, 29vw, 460px)`; lying smaller: a Scan / Music swap, sidebar right; upright: scan 30 % above, sidebar under the music at most 42 %; under 700 px: the swap, sidebar under the music at 45 %, collapsing to one line naming the bar (`ChevronUp` / `ChevronDown`).
- Produces (`CheckSidebar.svelte`): `{ checking: Checking; editing: boolean; session: EditSession | null; bar: Bar | null; scanUrl: string; onfix: (d: Doubt | null) => void; onhistory: () => void }`, root `data-sidebar`; top: the selected bar, `BarFeedback`, the `DoubtChoices` of `doubtsOn(...)` ("Waiting to be sent" on a doubt in `checking.waiting`), and when `editing` the bar's editing facts; a line; the list (warnings, headings, `DoubtRow`s, last-answer strip with Undo); History in its head.
- Produces (`SaidPanel.svelte`): Proofread's "Said and sent", `{ checking; onpick; onpage; onclose }`.
- Host rules: Check without editing shows the shared `Page` with `tones` (Proofread's and Review's colours) and its bar taps (`ontapbar`, mapped to stored bars with `storedOf(preview.origins, measure)`); the editing switch (`FileMusic`, "Correct", `aria-pressed`, `data-check-editing`) turns on `EditSurface` on the same `Page` with scan and sidebar kept; "Correct this bar" turns it on at that bar; a take refreshes `entries.versionMade` and the drawing's base. `check/<n>` opens on doubt `n`, `check/b<m>.<p>` on that bar. More has Said and sent.

- [ ] **Step 1: Write the walk checks** (`mode-switch.mjs`, with a scanned piece made as `doubts-walk.mjs` does)

```js
check("Check shows the scan, the music and the doubts together", await page.locator(".piece [data-scan], .piece .page, .piece [data-sidebar]").count() >= 3, true);
check("entering Check draws nothing", await switchCost("check"), { drawn: 0, requests: 0 });
await page.locator("[data-doubt]").nth(1).tap();
check("picking a doubt selects its bar on the music", await chosenBar(), doubts[1].measure);
await page.locator("[data-check-editing]").tap(); await writeOneNote(); await page.locator("[data-take]").first().tap();
check("a choice is made after the note just written, on top of it", await historyTop(2), [/^Bar \d+: took /, /^Saved 1 change/]);
check("an old proofreading link lands in Check", (await go(`#/proof/${scanned}`)).endsWith(`#/piece/${scanned}/check`), true);
```

- [ ] **Step 2: Run them to see them fail** — build; `mode-switch.mjs` -> FAIL "Check shows the scan, the music and the doubts together".

- [ ] **Step 3: Implement; reduce `Review.svelte` to its list; delete the four files; move the walks.**

- [ ] **Step 4: Run them** — `cd app && npx vitest run && npx svelte-check`; build; `mode-switch.mjs` (all checks), `doubts-walk.mjs`, `proof-walk.mjs`, `instrument-walk.mjs`, `press-latency.mjs` -> no FAIL; rows into `NOTES.md`.

- [ ] **Step 5: Commit**

```bash
git add -A app/src app/tools NOTES.md
git commit -m "Check on the piece's own screen: the scan, the same drawing and one sidebar for the bar and the doubts, correcting in place"
```

**Beta: yes** (the Check step).

---

### Task 15: Set lists with Edit and Check on an entry

**Files:**
- Modify: `app/src/routes/Piece.svelte`, `app/tools/mode-switch.mjs` (`--setlist`); test in `route.test.ts`

**Interfaces:**
- Rules: on a set list the modes are those of the entry on the stand (`modesFor(entry.piece)`; a card has only Play); Edit and Check act on that entry's drawing, session and the piece's autosave; the address is `play/<setlist>/<entry>/<mode>` in Edit and Check and stays as opened in Play; back in Play, `goToBar(entry, bar)`.

- [ ] **Step 1: Write the failing tests**

```ts
it("a set list's mode is kept with its entry in the address", () => expect(addressOf({ kind: "setlist", setlistId: "s1", entry: 2, mode: "check" })).toBe("play/s1/2/check"));
```
```js
await turnToEntry(1); await modeButton("edit").tap(); await writeOneNote(); await modeButton("play").tap();
check("back in Play the set list is on the entry that was edited, with the edit", [await attr(".viewer", "data-where").then((w) => /2 of 2/.test(w)), await noteVisibleInPlay()], [true, true]);
await page.keyboard.press("ArrowLeft"); await page.keyboard.press("ArrowLeft"); await modeButton("edit").tap();
check("Edit on another entry opens that entry, and the first one's edit was sent", [await attr(".piece", "data-entry"), await historyTopOf(piece2)], ["0", /^Saved 1 change/]);
```

- [ ] **Step 2: Run them to see them fail** — build; `mode-switch.mjs --setlist` -> FAIL (no Edit button on a set list).

- [ ] **Step 3: Implement.**

- [ ] **Step 4: Run them** — `cd app && npx vitest run && npx svelte-check`; `mode-switch.mjs --setlist`; `view-walk.mjs` -> no FAIL.

- [ ] **Step 5: Commit**

```bash
git add app/src/routes/Piece.svelte app/src/lib/piece app/tools/mode-switch.mjs
git commit -m "A set list's piece is edited and checked in place on the stand, and the set list is where it was afterwards"
```

**Beta: yes.**

---

### Task 16: One icon, one meaning

**Files:**
- Create: `app/src/lib/icons.ts`, `icons.test.ts`
- Modify: components named below; `CLAUDE.md` (section "Icons, one meaning each"; there is no `app/CLAUDE.md`)

**Interfaces:**
- Produces: `export const ICONS: Record<string, { meaning: string }>` keyed by Lucide name: the Global Constraints rows plus `X` close or take away; `Plus` / `Minus` add one more or make larger / smaller, never zoom; `Check` chosen or right; `History` the piece's and the markings' history; `Play` (triangle) sound playback only; `Headphones` listen on the stand; `MoreHorizontal` More; `Undo2` / `Redo2`; `ClipboardList` said and sent; `TextCursorInput` a text marking changed; and every other icon in use with its one meaning.
- Changes: `nav.ts` Review `CircleCheck` -> `ListChecks`; Library Edit `Pencil` -> `FileMusic`, its Review button -> `ListChecks` "Check"; Play's draw-on-the-page `Pencil` -> `PenLine`; Edit's Write `Pencil` -> `Music2`; markings history `edit` row `Pencil` -> `TextCursorInput`; Said and sent `ListChecks` -> `ClipboardList`; Setlists "Play" `Play` -> `BookOpen`; JobRow Review -> `ListChecks` "Check".

- [ ] **Step 1: Write the failing test**

```ts
const sources = { ...import.meta.glob("../**/*.svelte", { query: "?raw", import: "default", eager: true }), ...import.meta.glob("./*.ts", { query: "?raw", import: "default", eager: true }) } as Record<string, string>;
const imported = (t: string) => (/import \{([^}]*)\} from "@lucide\/svelte"/.exec(t)?.[1] ?? "").split(",").map((s) => s.trim()).filter(Boolean);
it("the plain pencil is used nowhere", () => expect(Object.entries(sources).filter(([, t]) => imported(t).includes("Pencil")).map(([f]) => f)).toEqual([]));
it("every icon in use is in the table with its one meaning", () => expect([...new Set(Object.values(sources).flatMap(imported))].filter((n) => !ICONS[n]).sort()).toEqual([]));
it("a ticked circle is not used for review", () => expect(Object.values(sources).some((t) => imported(t).includes("CircleCheck"))).toBe(false));
```

- [ ] **Step 2: Run it to see it fail** — `cd app && npx vitest run src/lib/icons.test.ts` -> FAIL listing users and unlisted icons.

- [ ] **Step 3: Write `icons.ts`, make the changes, write the table into `CLAUDE.md`.**

- [ ] **Step 4: Run it to see it pass** — `cd app && npx vitest run && npx svelte-check` -> PASS.

- [ ] **Step 5: Commit**

```bash
git add app/src CLAUDE.md
git commit -m "One icon, one meaning, everywhere in the app, kept by a test and written into CLAUDE.md"
```

**Beta: yes.**

---

### Task 17: The history panel, and opening the version an entry made

**Files:**
- Create: `app/src/lib/events.ts`, `events.test.ts`, `app/src/components/piece/HistoryPanel.svelte`
- Modify: `Piece.svelte`, `entries.svelte.ts` (a given `versionId`), `MoreMenu.svelte`, `CheckSidebar.svelte`

**Interfaces:**
- Consumes: Task 3's route, `Autosave.changes`, Task 6's `piece/<id>/play/v/<version>`.
- Produces:
  ```ts
  export type EventKind = "edit" | "doubt" | "proofread" | "drawing" | "reading" | "piece";
  export type PieceEvent = { id: string; at: number; device: string | null; kind: EventKind; line: string; version_id: string | null; detail: { said?: string[] } & Record<string, unknown>; backfilled: boolean };
  export const FILTERS: { id: EventKind | "all"; label: string }[];   // All, Edits, Doubts, Proofreading, Drawings, Reading
  export function eventsPath(pieceId: string, kind: EventKind | "all", before: string | null): string;
  export function merged(held: PieceEvent[], page: PieceEvent[]): PieceEvent[];
  export function unsentLine(changes: number): string | null;   // "Not sent yet: 1 change" / "Not sent yet: N changes"; null for 0
  ```
- `HistoryPanel.svelte` `{ pieceId; unsent: number; onversion: (id: string) => void; onclose }`: filter chips, the unsent line on top (not a row), rows with time (`relative`), device, line, an edit's `detail.said` folded under it, a row with `version_id` a button, "Show older" while `next`. Opened from More in every mode and from Check's sidebar.
- An older version (`piece/<id>/play/v/<version>`): Play on that version's drawing with no unsent edits, a strip "A version from <date>, not the current one" with "Make current" and "Back to the current version"; Edit and Check not offered.

- [ ] **Step 1: Write the failing tests**

```ts
it("a page of older rows is put under the ones held, once each", () => expect(merged([e("b", 20), e("a", 30)], [e("b", 20), e("c", 10)]).map((x) => x.id)).toEqual(["a", "b", "c"]));
it("edits not yet sent are a line of their own, never a row of the history", () => { expect(unsentLine(3)).toBe("Not sent yet: 3 changes"); expect(unsentLine(1)).toBe("Not sent yet: 1 change"); expect(unsentLine(0)).toBeNull(); });
it("the filter is asked of the server", () => expect(eventsPath("p1", "doubt", "30:x")).toBe("/api/pieces/p1/events?kind=doubt&before=30%3Ax"));
```
`mode-switch.mjs`: More -> History shows "Saved 1 change in bar 1 as a new version" first after an edit, the unsent line while offline, and a tap on the row lands on `#/piece/<id>/play/v/<version>` with the strip.

- [ ] **Step 2: Run them to see them fail** — `cd app && npx vitest run src/lib/events.test.ts` -> FAIL.

- [ ] **Step 3: Implement.**

- [ ] **Step 4: Run them** — `cd app && npx vitest run && npx svelte-check`; build; `mode-switch.mjs` -> no FAIL.

- [ ] **Step 5: Commit**

```bash
git add app/src app/tools/mode-switch.mjs
git commit -m "The history of everything done to a piece, from the More menu and from Check, a page at a time, with a way to open the version an entry made"
```

**Beta: yes.**

---

### Task 18: Remove what the merge left behind

**Files:**
- Modify: whatever the sweep finds (`client.svelte.ts` `before()` if unused, old route names in `update.ts` and `nav.ts`, `pages.ts` leftovers, `offline/local.ts` `LASTING` engraving pattern, `components/desk/ScanPane.svelte` moved to `components/piece/`)

- [ ] **Step 1: Write the failing test** (`route.test.ts`)

```ts
const sources = import.meta.glob("../../**/*.{svelte,ts}", { query: "?raw", import: "default", eager: true }) as Record<string, string>;
it("nothing links to an old piece address or draws the stored engraving any more", () => {
  const old = /#\/(view|edit|review|proof)\/|go\(`(view|edit|proof)\/|route\.parts\[0\] === "(view|edit|proof)"|scorePath\(|PageLayer/;
  expect(Object.entries(sources).filter(([f, t]) => !/route\.ts|\.test\.ts/.test(f) && old.test(t)).map(([f]) => f)).toEqual([]);
});
```

- [ ] **Step 2: Run it** — `cd app && npx vitest run src/lib/piece/route.test.ts` -> FAIL naming leftovers (or PASS: go on).

- [ ] **Step 3: Remove them and any export no file imports any more.**

- [ ] **Step 4: Run** — `cd app && npx vitest run && npx svelte-check`; `$PYTEST` -> PASS.

- [ ] **Step 5: Commit**

```bash
git add -A app/src
git commit -m "The four screens a piece had and the stored engraving pictures are gone, and nothing links to them"
```

**Beta: yes.**

---

### Task 19: Final checks, and the tablet's figures

**Files:**
- Modify: `app/tools/shots.mjs` (a lying 1280 x 800 size; the three modes' addresses by default), `NOTES.md`, skills named below

- [ ] **Step 1: Every test** — `cd app && npx vitest run && npx svelte-check`; `$PYTEST` -> all pass.

- [ ] **Step 2: Every walk against the build** — `mode-switch.mjs` (plain, `--setlist`, `--bars 600`), `touch-walk`, `entry-walk`, `edit-walk`, `view-walk`, `offline-walk`, `doubts-walk`, `proof-walk`, `score-walk`, `tablet-walk`, `listen-walk`, `instrument-walk`, `upload-walk` -> no FAIL.

- [ ] **Step 3: PC regression** — `turn-latency.mjs`, `touch-speed.mjs ... 6`, `mode-switch.mjs` at x6 against Task 2; table into `NOTES.md`, marked as PC figures.

- [ ] **Step 4: Screenshots, looked at** — `node tools/shots.mjs http://localhost:8765 work/walk-server/token.txt work/shots piece/<id>/play piece/<id>/edit piece/<scanned>/check play/<setlist>/1/edit`; dark and light at 390, 800 x 1280, 1280 x 800, 1440: nothing scrolls sideways, the mode bar fits at 390, the save line never covers music, Check's sidebar collapses on a phone, British English, no em dash, neutral selected fill.

- [ ] **Step 5: The tablet** — release the build as a test build; the owner runs Settings, Performance, and sends the text. Hold it against Task 1's 0.6.2 figures by the gate in Global Constraints; write both tables into `NOTES.md`. A row worse than 0.6.2 goes back to the task that owns it, with the switch that moved it named; nothing ships before the figures pass.

- [ ] **Step 6: Keep the skills up to date, and commit** — add to `C:\Users\spill\.claude\skills\sheet-music\references\editing.md` what the merge measured (the tablet's rows, which measuring switch moved what, the presentation kept for pages); the icon rule to `house-style` only if it holds for every app. Then:

```bash
git add app/tools/shots.mjs NOTES.md
git commit -m "The merged piece screen checked on the PC, looked at in both themes at four sizes, and held to the tablet's own figures"
```

**Beta: no** (the release candidate; the owner says when it ships).
