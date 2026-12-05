# One Piece Screen Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One screen per piece (and per set list) with three modes, Play, Edit and Check, that switch in place without a reload, keep every unsaved edit as a draft, and show an append-only history of everything done to the piece.

**Architecture:** A new route component `routes/Piece.svelte` owns the piece (or set list), its versions, its prefs and the place shown, and keeps the mode in the address with `replaceRoute` (no remount: `{#key}` on the piece or set list id only). Play keeps the viewer's own page (`PageLayer` leaves, offline pictures): its stage stays mounted, hidden, under the other modes. Edit and Check-with-editing use the editor's `Sheet`, fed by an `EditSession` that outlives the surface; Check without editing uses `Reading` with the index and print handed down from Play. On the server, one append-only `piece_events` table is written by every route that does a thing, and one paged route reads it merged with `annotation_actions`.

**Tech Stack:** Svelte 5 + TypeScript (runes, `.svelte.ts` classes), Vite, Vitest (jsdom), svelte-check, Playwright (`playwright-core`, Edge channel) walks in `app/tools/`, Lucide icons; Python 3, FastAPI, SQLite (WAL), pytest.

**Spec:** `docs/superpowers/specs/2026-12-05-one-piece-screen-design.md` (read it whole, with "Decided after the builder check"). Background: `docs/superpowers/specs/2026-12-03-full-editor-design.md`.

## Global Constraints

- Worktree: `C:\Users\spill\Code\Sheeets\.claude\worktrees\apps-merge`, branch `apps-merge`. Paths below are relative to it.
- Python tests: `PYTHONPATH=C:/Users/spill/Code/Sheeets/.claude/worktrees/apps-merge/src /c/Users/spill/.venvs/sheeets/Scripts/python.exe -m pytest -q` (never the global Python). Written `$PYTEST` below.
- App tests: `cd app && npx vitest run` and `cd app && npx svelte-check`. Both green at every commit.
- Walks and measurements need the built app on a local server: `cd app && npm run build`, then `PYTHONPATH=<worktree>/src /c/Users/spill/.venvs/sheeets/Scripts/python.exe -m sheeets.cli serve --data work/walk-server --port 8765`; the account and token file as the tools' headers say. `work/` is gitignored; keep it there.
- Speed is a requirement (the owner: "Performance is very important to me"). Changing mode is instant: no fetch, no redraw of the music, the frame of the press. Play's page turns are no slower than the Task 1 baseline, measured at 6x CPU slow-down, 800 x 1280 (`app/tools/turn-latency.mjs`).
- Play must not get worse on the stand: page turns at the same speed, the screens before and after still drawn and waiting, markings, offline pages, half-page turns, the set list card, full screen, all as now.
- No second drawing of the music kept beside the first "for now". Play draws with `PageLayer`; Edit and Check-with-editing draw with `Sheet`; Check without editing draws with `Reading`. All three show the same `viewer.Print` at the same print, one at a time. No mode learns the others' layouts.
- No change to how pages are drawn (`viewer.Print`, `one_page`, the desk worker), to the edit operations, to doubts' data, to feedback's data or to the server API, except the events table and route (Tasks 2-4) and fields a route lacks.
- No new features in any mode beyond the spec's (history, draft notice, viewing an older version from the history).
- Drafts: Play and Check without editing always show the saved version; the draft is kept per version in `localStorage` (`sheeets.draft.<versionId>`) across mode switches, closing the app and restarting the device; entering editing on a piece with a draft opens the draft with the notice "Your unsaved changes from <time> are back", with Discard. Save stays a button.
- History is append only: no `UPDATE` or `DELETE` of `piece_events` rows anywhere, except that deleting a piece deletes its history with it.
- Icons, one meaning each, Lucide only, the plain `Pencil` used nowhere:

  | Meaning | Icon |
  |---|---|
  | Play mode; open on the stand | `BookOpen` |
  | Edit mode; edit the piece (library too) | `FileMusic` |
  | Check mode; doubts; review | `ListChecks` |
  | Draw on the page (the marking pen) | `PenLine` (highlighter, eraser, text, stamps as now) |
  | Write notes (Edit's Write) | `Music2` |
  | Select (Edit's Select) | `MousePointer2` |
  | Select a marking (Play's drawing tools) | `Hand`, as now |
  | Zoom | `ZoomIn` / `ZoomOut` everywhere (Plus/Minus stay only for sizes, as stamp size) |
  | Back / close | `ArrowLeft` |
  | Previous / next page | `ChevronLeft` / `ChevronRight` |

- House style (`C:\Users\spill\Code\Design-Principles`, skill `house-style`): colours and sizes from tokens only; selected is the neutral `--control` fill, not the accent; British English, sentence case, full stops in notes and tooltips, no em dashes in any shown text; Lucide only.
- Tests are named as sentences about the behaviour (`it("a draft kept before its time was recorded is still opened", ...)`, `def test_a_changed_answer_is_a_second_row_and_names_both_answers`). A test that pins a measured value says the measurement in a comment.
- Never commit a score, `fleet/` or `work/`; never `git add -f`.
- Commit messages are sentences about what changed (as `git log` shows), each ending with:
  ```
  Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_019BvJmWnVRZjz8BSaZ68NEj
  ```
- Walk selectors kept stable: the Play stage root stays `.viewer` with its data attributes (`data-leaf`, `data-half`, `data-where`, `data-tool`, `data-zoom`, `data-waiting`, `data-print`); the edit surface root stays `.editor` with `data-page`, `data-writing`, `data-busy`; Edit's Select/Write switch keeps `data-mode="select"` / `data-mode="write"`; the Piece root is `.piece` with `data-piece-mode`, `data-entry`, `data-version`, `data-draft` (changes in the draft), `data-shown-page`, `data-zoom`; mode buttons carry `data-piece-mode-button="play|edit|check"`.
- Beta: a task marked **Beta: yes** may be built and released to the test server as a test build once its checks pass (the owner allows test builds on the servers at any time; the `homelab` skill has the route). The release proper waits for the whole merge on the tablet; if it ships in steps, Play + Edit (after Task 9) first, then Check (after Task 11).

## Review Focus

1. **A draft whose version is no longer current after another device saved.** Entering editing says the changes were made on an earlier version; nothing is lost; Save asks before making a version that leaves the other device's work out. Tests: Task 7 (`staleDraft`), Task 8 (`save` asks), Task 9 (walk step).
2. **Switching mode mid-write or mid-pinch.** A marking's text box open in Play is committed; a pinch in progress ends at whole page with no transform left; Edit's queued presses still finish and land in the draft after the surface is put away; an open Edit question closes. Tests: Task 8 (queued step kept), Task 9 (walk steps).
3. **A piece with no scan in Check.** No Check button; `#/piece/<id>/check` on such a piece shows Play with the address replaced; an unread piece's Edit falls back to Play. Tests: Task 5 (`settledMode`), Task 6 (walk step).
4. **Offline Play after the merge.** A piece opened before plays with the network off, from the new route and through the old one; entering Edit with nothing reachable says so and leaves Play working. Tests: Task 6 (`offline-walk.mjs`), Task 8 (`refresh` sentence).
5. **A set list entry opened in Edit, then the set list turned.** Back in Play the set list is on that entry at the bar edited; turning to the next entry and pressing Edit opens that entry with its own draft (none), and the first entry's draft is still on the device. Tests: Task 12.

---

## File Structure

Created:

| file | responsibility |
|---|---|
| `src/sheeets/server/events.py` | `piece_events` table, `record`, `fill` (backfill once per piece), `mark_filled`, the paged read route merged with `annotation_actions`, and the words of each line. |
| `tests/test_server_events.py` | The table, backfill, paging, and one test per kind of thing done. |
| `app/src/lib/piece/route.ts` (+ `.test.ts`) | Piece and set-list addresses: parse, format, redirect old routes, mode keys. |
| `app/src/lib/piece/modes.ts` (+ `.test.ts`) | Which modes a piece has and which mode an address settles on. |
| `app/src/lib/piece/entries.svelte.ts` | Loading what is played (piece or set list entries, versions, indexes, markings, prefs), moved out of `Viewer.svelte`. |
| `app/src/lib/piece/handover.ts` (+ `.test.ts`) | Pure: the place and zoom carried between Play's leaves and Edit's one page, both ways. |
| `app/src/lib/drafts.ts` (+ `.test.ts`) | Drafts with the time of the last change; stale drafts; the notice's words. |
| `app/src/lib/piece/editsession.svelte.ts` (+ `.test.ts`) | One version being edited: history, previews, snapshots, the queue, quick answers, save; outlives the surface. |
| `app/src/lib/piece/checking.svelte.ts` (+ `.test.ts`) | Doubts and proofreading of one version: answers, takes, undo, remarks, marks, the outbox, refusal while a draft is open. |
| `app/src/lib/events.ts` (+ `.test.ts`) | History client: types, kinds and filters, pages merged, the draft line. |
| `app/src/lib/icons.ts` (+ `icons.test.ts`) | The icon table as code, and a test that scans every component for the plain pencil and for an icon used against its meaning. |
| `app/src/routes/Piece.svelte` | The screen host: entries, mode, address, sessions, draft notice placement, leaving. |
| `app/src/components/piece/PieceBar.svelte` | The header every mode uses: back, title and line under it, `ModeBar`, tools, More. |
| `app/src/components/piece/ModeBar.svelte` | Play / Edit / Check buttons with icons; changes mode in place. |
| `app/src/components/piece/MoreMenu.svelte` | Downloads, read again, check more thoroughly, delete, History, Said and sent. |
| `app/src/components/piece/PlayStage.svelte` | Viewer's stage: leaves, turns, pictures, zoom, listening, markings input. |
| `app/src/components/piece/PlayPanels.svelte` | Play's sheets: viewer settings, go to, set list, layers, markings history, unplaced. |
| `app/src/components/piece/PlayTools.svelte` | Play's drawing tray. |
| `app/src/components/piece/EditSurface.svelte` | Edit's selection, writing and tools around `Sheet`, `Palette`, `Ask`, `Listen`. |
| `app/src/components/piece/EditPanels.svelte` | Edit's Piece, Changes and Bar panels (Bar without proofreading). |
| `app/src/components/piece/DraftNotice.svelte` | "Your unsaved changes from <time> are back" and the stale-draft notice. |
| `app/src/components/piece/CheckLayout.svelte` | Scan, page (Reading or EditSurface) and sidebar, per screen shape. |
| `app/src/components/piece/CheckSidebar.svelte` | Selected bar on top (feedback, its doubts' choices, editing facts), a line, the doubt list. |
| `app/src/components/piece/SaidPanel.svelte` | Remarks, corrections, whole-piece mark and sending (from `Proofread.svelte`). |
| `app/src/components/piece/HistoryPanel.svelte` | The piece's history, filters, older pages, the draft line. |
| `app/tools/mode-switch.mjs` | Measures and walks Play, Edit, Check, Play on one piece (and a set list). |

Modified: `src/sheeets/server/{app.py,editing.py,feedback.py,viewer.py}` (record events), `app/src/App.svelte`, `app/src/lib/client.svelte.ts` (`replaceRoute`), `app/src/lib/nav.ts`, `app/src/lib/update.ts`, `app/src/lib/editor.ts` (drafts move out), `app/src/components/desk/Reading.svelte` (index and print props), `app/src/components/{DoubtChoices,DoubtRow,Compare,JobRow,EditorInstruments}.svelte`, `app/src/routes/{Library,Review,Setlists,NewPiece}.svelte`, `app/tools/*-walk.mjs` that use old routes, `CLAUDE.md` (icon table), `NOTES.md`.

Deleted: `app/src/routes/Viewer.svelte` (Task 6), `app/src/routes/Editor.svelte` (Task 9), `app/src/routes/Proofread.svelte`, `app/src/components/desk/Desk.svelte`, `app/src/components/desk/Modes.svelte` (Task 11).

---

### Task 1: Measure the baseline

**Files:**
- Create: `app/tools/mode-switch.mjs`
- Modify: `NOTES.md` (new section at the end)

**Interfaces:**
- Produces: `node tools/mode-switch.mjs <base-url> <token-file> <out-dir> [--old] [--cpu N] [--setlist]`. Prints one line per switch: `<from> -> <to>  frame <ms>  requests <n> (<paths>)  drawn <n>  page <before>/<after>  zoom <before>/<after>`, and with no `--old` prints `ok`/`FAIL` checks and exits 1 on any FAIL. `--old` drives the 0.6.2 routes (`#/view`, `#/edit`, `#/review`, `#/view` by `page.goto`) and checks nothing.
- Measures per switch, from the click (or goto) timestamp: `frame` = first animation frame after; `requests` = requests to `/api/` during the switch until the network is idle 500 ms; `drawn` = new `canvas` in `.paper` plus new `.ink` layers in `[data-page]` plus new `img` in `[data-reading]`, by a `MutationObserver` added in `addInitScript`.

- [ ] **Step 1: Write `mode-switch.mjs`**

It makes its own piece (as `touch-walk.mjs` does: `POST /api/pieces/new`, 160 bars of half notes, saved with one `edits` call), opens it at 800 x 1280, touch, deviceScaleFactor 2, sets `Emulation.setCPUThrottlingRate` to `--cpu` (default 6), turns to page 3, pinches to 150 %, then switches Play -> Edit -> Check -> Play. Without `--old`, between Edit and Check it writes one note (`[data-mode="write"]`, tap the staff) and asserts:

```js
check("no page is fetched or drawn on a switch after the first entry to Edit", switches.slice(1).every((s) => s.requests.filter((p) => /\/view\/|\/edit\/preview|\/scan\//.test(p)).length === 0 && s.drawn === 0), true);
check("Play comes back on the page it left", await attr(".piece", "data-shown-page"), "3");
check("Play comes back at the zoom it left", await attr(".viewer", "data-zoom"), "150");
check("the unsaved note is still in the draft", await attr(".piece", "data-draft"), "1");
check("Play shows the saved version", await attr(".piece", "data-version"), saved);
```

then reloads the page, presses Edit, and asserts `data-draft` is `"1"` and the notice text matches `/^Your unsaved changes from .+ are back$/`. (These checks fail until Task 9 and Task 11; Task 1 runs only `--old`.)

- [ ] **Step 2: Run the baseline on 0.6.2**

Build HEAD (`7911f8b`, 0.6.2 plus the design) and serve it. Run:
`node tools/mode-switch.mjs http://localhost:8765 work/walk-server/token.txt work/baseline --old`
`node tools/turn-latency.mjs http://localhost:8765 work/walk-server/token.txt <piece> <scanned-piece>`
Expected: both complete; turn-latency prints the x1, x4, x6 rows for upright and lying.

- [ ] **Step 3: Write the numbers down**

Add `## One screen for a piece: the baseline (2026-12-05)` to `NOTES.md`: a table of the x6 upright and lying turn rows (frame, after, paint, settled medians) and the mode-switch rows (frame, requests, drawn), the build measured, and the command lines. These are the numbers Tasks 6, 9, 11 and 16 are held to.

- [ ] **Step 4: Commit**

```bash
git add app/tools/mode-switch.mjs NOTES.md
git commit -m "A walk that switches Play, Edit and Check and counts what each switch fetches and draws, and the 0.6.2 baseline it and the page turns are held to"
```

---

### Task 2: The events table, its backfill and its paged read

**Files:**
- Create: `src/sheeets/server/events.py`, `tests/test_server_events.py`
- Modify: `src/sheeets/server/app.py` (create tables, install route, delete with the piece), `src/sheeets/server/editing.py` (`how_made` to module level)

**Interfaces:**
- Produces (Python, `sheeets.server.events`):
  ```python
  KINDS = ("edit", "doubt", "proofread", "drawing", "reading", "piece")
  PAGE = 50
  def create_tables(store: Store) -> None
  def fill(db, piece_id: str) -> None            # once per piece; no-op when filled
  def mark_filled(db, piece_id: str) -> None     # a piece made by this request: nothing to fill
  def record(db, piece_id: str, device_id: str | None, kind: str, line: str,
             version_id: str | None = None, detail: dict | None = None) -> str   # the row id; calls fill first
  def forget_piece(db, piece_id: str) -> None    # only from delete_piece
  def install(app: FastAPI, store: Store, require_device) -> None
  ```
- Produces (HTTP): `GET /api/pieces/{piece_id}/events?before=<cursor>&kind=<kind>&limit=<n>` -> `{"events": [{"id": str, "at": float, "device": str | null, "kind": str, "line": str, "version_id": str | null, "detail": dict, "backfilled": bool}], "next": str | null}`, newest first; `limit` default 50, at most 200; cursor `"<at>:<id>"`; `kind` one of `KINDS` or absent (all). Drawing rows come from `annotation_actions` (state not `dropped`) as `id "a-<id>"`, `kind "drawing"`, `line` = the action's label plus `" on page N"` where it has a page. `device` is the device's label.
- Produces (Python, `sheeets.server.editing`): `how_made(provenance: dict, read: bool) -> tuple[str, str]` at module level (unchanged body).
- Table:
  ```sql
  CREATE TABLE IF NOT EXISTS piece_events (
      seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL UNIQUE, piece_id TEXT NOT NULL,
      device_id TEXT, kind TEXT NOT NULL, line TEXT NOT NULL, version_id TEXT,
      detail_json TEXT NOT NULL DEFAULT '{}', at REAL NOT NULL, backfilled INTEGER NOT NULL DEFAULT 0);
  CREATE INDEX IF NOT EXISTS piece_events_piece ON piece_events (piece_id, at);
  CREATE TABLE IF NOT EXISTS piece_events_filled (piece_id TEXT PRIMARY KEY, at REAL NOT NULL);
  ```
- Backfill rows (`backfilled = 1`, `at` = the original time): every version (`kind` "reading" for a reading, "edit" for an edit or import, "doubt" for a choice, "piece" for written or part, from `how_made`; `version_id` set); every current doubt answer, `f"{where}: answer as it stands: {WORDS[state]}"` at its `at` with its device; every `feedback_proofread` row and every `feedback_remarks` row (deleted ones end `" (since taken back)"`), in the words of Task 4; every `feedback_sent` row as "Sent to the developers".

- [ ] **Step 1: Write the failing tests**

```python
def test_a_piece_read_before_the_history_existed_is_filled_in_once(signed_in, worker):
    piece, version = read_piece(signed_in, worker)          # helper: upload + worker result
    signed_in.put(f"/api/versions/{version}/doubts/0", json={"state": "wrong"})
    forget_events(signed_in)                                 # helper: drop piece_events rows and the filled mark, as before this existed
    first = signed_in.get(f"/api/pieces/{piece}/events").json()["events"]
    again = signed_in.get(f"/api/pieces/{piece}/events").json()["events"]
    assert [e["line"] for e in first] == [e["line"] for e in again]
    assert any(e["line"].endswith("answer as it stands: wrong") and e["backfilled"] for e in first)
    assert any(e["kind"] == "reading" and e["version_id"] == version for e in first)

def test_the_history_is_newest_first_and_paged_by_its_cursor(signed_in, worker):
    piece, _ = read_piece(signed_in, worker)
    with store_of(signed_in).db() as db:
        for n in range(120):
            events.record(db, piece, None, "piece", f"row {n}")
    page1 = signed_in.get(f"/api/pieces/{piece}/events?limit=50").json()
    page2 = signed_in.get(f"/api/pieces/{piece}/events?limit=50&before={page1['next']}").json()
    assert page1["events"][0]["line"] == "row 119" and page2["events"][0]["line"] == "row 69"
    assert {e["id"] for e in page1["events"]}.isdisjoint(e["id"] for e in page2["events"])

def test_a_kind_filter_shows_only_that_kind(signed_in, worker): ...      # kind=doubt returns only "doubt" rows
def test_markings_are_read_from_their_own_history(signed_in, worker): ... # one pushed action appears once as kind "drawing" with its label and page
def test_nothing_updates_or_deletes_a_history_row():
    for path in Path("src/sheeets/server").glob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "UPDATE piece_events" not in text
        assert text.count("DELETE FROM piece_events") == (1 if path.name == "events.py" else 0)   # forget_piece only
def test_deleting_a_piece_deletes_its_history(signed_in, worker): ...
def test_another_accounts_piece_has_no_history_to_read(signed_in, worker): ...   # 404
```

- [ ] **Step 2: Run them to see them fail**

Run: `$PYTEST tests/test_server_events.py`
Expected: FAIL, `ModuleNotFoundError: No module named 'sheeets.server.events'`.

- [ ] **Step 3: Implement `events.py`, wire it in `create_app` (`events.create_tables(store)`, `events.install(app, store, require_device)`), call `events.forget_piece(db, piece_id)` in `delete_piece`, move `how_made` to module level in `editing.py`**

The read is one `SELECT ... FROM piece_events UNION ALL SELECT ... FROM annotation_actions ... ORDER BY at DESC, id DESC LIMIT ?` with the cursor as `(at, id) < (?, ?)`, a `LEFT JOIN devices` for the label, after `fill(db, piece_id)` in a write transaction.

- [ ] **Step 4: Run them to see them pass**

Run: `$PYTEST tests/test_server_events.py tests/test_server_api.py tests/test_server_editing.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/sheeets/server/events.py src/sheeets/server/app.py src/sheeets/server/editing.py tests/test_server_events.py
git commit -m "A history of each piece: an append-only table, filled once from what the server already has, read newest first a page at a time with the markings' own history merged in"
```

**Beta: no** (no interface yet).

---

### Task 3: Versions and doubts write their history

**Files:**
- Modify: `src/sheeets/server/app.py` (`store_piece`, `store_result`, `rescan`, `review`, `take`), `src/sheeets/server/editing.py` (`change_piece`, `store_edit`, `new_piece`, `parts`, `import_piece`, `import_version`)
- Test: `tests/test_server_events.py`

**Interfaces:**
- Consumes: `events.record`, `events.fill`, `events.mark_filled` (Task 2).
- Rule: inside each route's write transaction, `events.fill(db, piece_id)` is the first statement, before any row it changes; `events.record(...)` comes after. A route that makes a piece calls `events.mark_filled` instead of `fill`.
- Lines (exact):

  | route | kind | line | version_id |
  |---|---|---|---|
  | worker result (`store_result`) | reading | `f"Read by {engines}"` (`provenance["engines"]` or `"the engines"`) | the new version |
  | `rescan` | reading | `"Asked for the scan to be read again"`; thorough: `"Asked for the scan to be read again, more thoroughly"` | none |
  | `edits` (`store_edit`) | edit | `f"Saved {n} change{s} in {bars} as a new version"`, `bars` = `"bar 12"` or `"bars 496-497"` from the edited bars' printed numbers (min to max), dropped when no bar is named; `detail = {"said": state["said"]}` | the new version |
  | `change_piece` details edit | piece | `f"Changed the details: {', '.join(fields)}"` (fields as the API names them, title first) | the version made, if any |
  | `change_piece` title only | piece | `f"Renamed to “{title}”"` | none |
  | `change_piece` current | piece | `f"Made the version of {d.day} {d:%b %Y, %H:%M} current"` (`d` = version's created, local time) | that version |
  | `review` | doubt | first answer: `f"{where}: answered {WORDS[state]}"`; a different answer over one: `f"{where}: answer changed from {WORDS[old]} to {WORDS[new]}"`; the same answer again: no row | the version |
  | `take` | doubt | `f"{where}: took {offers.SAID[action][1]}"`; instrument: `f"{where}: chose the instrument {name}"` | the new version |
  | `new_piece` / `import_piece` / `parts` | piece / edit | `"Begun as an empty piece"` / `f"Imported from {filename}"` / `f"Written out from {score_title}"` | the version |
  | `import_version` | edit | `f"Imported {filename} as a new version"` | the version |

  `where` = `f"Bar {doubt['number'] or doubt['measure'] + 1}"`, else `f"Page {doubt['page']}"`, else `"The whole piece"`. `WORDS = {"right": "right", "wrong": "wrong", "suggestion": "the suggestion is what the page prints", "unclear": "the page is unclear", "open": "open again"}` (and `"taken"` for backfill: `"taken"`).

- [ ] **Step 1: Write the failing tests**

```python
def test_each_thing_done_to_a_version_appears_once_in_order_with_its_words(signed_in, worker):
    piece, v1 = read_piece(signed_in, worker)
    signed_in.post(f"/api/versions/{v1}/edits", json={"ops": two_ops_in_bar_12()})
    lines = [e["line"] for e in history(signed_in, piece)]          # newest first
    assert lines[0] == "Saved 2 changes in bar 12 as a new version"
    assert lines[1] == "Read by copisteria, checked by audiveris"
    assert len([l for l in lines if l.startswith("Saved")]) == 1

def test_a_changed_answer_is_a_second_row_and_names_both_answers(signed_in, worker):
    piece, v = read_piece(signed_in, worker)                         # doubt 0 on bar 509
    signed_in.put(f"/api/versions/{v}/doubts/0", json={"state": "right"})
    signed_in.put(f"/api/versions/{v}/doubts/0", json={"state": "wrong"})
    signed_in.put(f"/api/versions/{v}/doubts/0", json={"state": "wrong"})
    lines = [e["line"] for e in history(signed_in, piece) if e["kind"] == "doubt"]
    assert lines == ["Bar 509: answer changed from right to wrong", "Bar 509: answered right"]

def test_a_choice_taken_names_what_was_taken_and_opens_its_version(signed_in, worker): ...  # "Bar 554: took the second engine's bar", version_id = the new one
def test_a_saved_edit_lists_its_changes_in_words(signed_in, worker): ...                    # detail["said"] == the save's "said"
def test_asking_for_a_reading_again_is_in_the_history(signed_in, worker): ...
def test_a_rename_a_detail_and_making_a_version_current_are_in_the_history(signed_in, worker): ...
def test_a_piece_made_here_has_nothing_filled_in_twice(signed_in): ...                      # new piece: exactly one row, "Begun as an empty piece"
def test_a_refused_take_leaves_no_row(signed_in, worker): ...
```

- [ ] **Step 2: Run them to see them fail**

Run: `$PYTEST tests/test_server_events.py -k "version or answer or choice or saved or reading or rename or made_here or refused"`
Expected: FAIL (no rows written).

- [ ] **Step 3: Add `fill` and `record` to each route listed**

`review` reads the old `doubt_reviews` row before its `INSERT OR REPLACE` to choose the line. `store_edit` takes a keyword `kind: str = "edit"`, and `change_piece` passes `"piece"` with the details line.

- [ ] **Step 4: Run them to see them pass**

Run: `$PYTEST tests/test_server_events.py tests/test_server_api.py tests/test_server_actions.py tests/test_server_editing.py tests/test_server_details.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/sheeets/server/app.py src/sheeets/server/editing.py tests/test_server_events.py
git commit -m "Every version made, every doubt answered or changed and every choice taken is written to the piece's history in words"
```

**Beta: yes** (server only; nothing reads it yet).

---

### Task 4: Proofreading, drawings and sending write their history

**Files:**
- Modify: `src/sheeets/server/feedback.py` (`add_remark`, `withdraw_remark`, `proofread`, `send`, `withdraw`), `src/sheeets/server/viewer.py` (`push`: `state` ops)
- Test: `tests/test_server_events.py`

**Interfaces:**
- Consumes: Task 2's `record`, `fill`.
- Lines (exact), kind `proofread` unless said:

  | what | line |
  |---|---|
  | whole piece marked / taken back | `"Marked the whole piece proofread"` / `"Took back the proofread marks on the whole piece"` |
  | range | `f"Marked bars {first + 1}-{last + 1} proofread"`, one bar `f"Marked bar {first + 1} proofread"`; `"not"`: `f"Took back the proofread mark on bars {a}-{b}"` / `bar {a}` |
  | remark wrong / unclear | `f"Bar {number}: marked wrong"` / `f"Bar {number}: the page is unclear"` |
  | remark missing | `f"Bar {number}: missing {what}"`, a pin on the scan `f"Page {page}: missing {what}"` |
  | remark note | `f"Bar {number}: note “{text[:60]}”"` (or `Page {page}`) |
  | remark withdrawn | `f"Took back: {the remark's own line}"` |
  | drawing undone / done again (kind `drawing`) | `f"Undid: {label}"` / `f"Did again: {label}"` |
  | sent / withdrawn (kind `piece`) | `"Sent to the developers"` / `"Took back what was sent to the developers"` |

  `number` = the remark's `number`, else `measure + 1`.

- [ ] **Step 1: Write the failing tests**

```python
def test_proofreading_marks_and_remarks_each_appear_once_with_their_words(signed_in, worker):
    piece, v = read_piece(signed_in, worker)
    signed_in.post(f"/api/versions/{v}/proofread", json={"state": "proofread", "part": "P1", "first": 0, "last": 39})
    made = signed_in.post(f"/api/versions/{v}/remarks", json={"kind": "wrong", "part": "P1", "measure": 11, "number": "12"}).json()
    signed_in.delete(f"/api/remarks/{made['id']}")
    lines = [e["line"] for e in history(signed_in, piece) if e["kind"] == "proofread"]
    assert lines == ["Took back: Bar 12: marked wrong", "Bar 12: marked wrong", "Marked bars 1-40 proofread"]

def test_undoing_a_marking_is_a_row_of_its_own(signed_in, worker): ...   # push an action, then a state op "undone": rows "Pen stroke on page 1" and "Undid: Pen stroke"
def test_sending_to_the_developers_is_in_the_history(signed_in, worker): ...
```

- [ ] **Step 2: Run them to see them fail**

Run: `$PYTEST tests/test_server_events.py -k "proofreading or undoing or sending"`
Expected: FAIL.

- [ ] **Step 3: Add `fill` and `record` to the routes listed**

- [ ] **Step 4: Run them to see them pass**

Run: `$PYTEST tests/test_server_events.py tests/test_server_feedback.py tests/test_server_viewer.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/sheeets/server/feedback.py src/sheeets/server/viewer.py tests/test_server_events.py
git commit -m "Proofread marks, remarks, markings undone or done again, and sending to the developers are written to the piece's history"
```

**Beta: yes.**

---

### Task 5: Piece addresses, modes and redirects (pure)

**Files:**
- Create: `app/src/lib/piece/route.ts`, `app/src/lib/piece/route.test.ts`, `app/src/lib/piece/modes.ts`, `app/src/lib/piece/modes.test.ts`
- Modify: `app/src/lib/client.svelte.ts`, `app/src/lib/nav.ts`, `app/src/lib/update.ts` (+ their tests where they exist)

**Interfaces:**
- Produces (`lib/piece/route.ts`):
  ```ts
  export type Mode = "play" | "edit" | "check";
  export type PieceRoute =
    | { kind: "piece"; pieceId: string; mode: Mode; doubt: string; version: string }   // doubt "" | "12" | "b12.0"; version "" or an older version's id (Play only)
    | { kind: "setlist"; setlistId: string; entry: number; mode: Mode };
  export function pieceRoute(parts: string[]): PieceRoute | null;
  export function addressOf(r: PieceRoute): string;        // no leading "#/"
  export function redirectOf(parts: string[]): string | null;
  export function modeKey(e: Pick<KeyboardEvent, "key" | "altKey" | "ctrlKey" | "metaKey" | "shiftKey">): Mode | null;   // Alt+1 play, Alt+2 edit, Alt+3 check
  ```
  Addresses: `piece/<id>/<mode>[/<doubt>]`, `piece/<id>/play/v/<version>`, `play/<setlist>[/<entry>[/<mode>]]`. Redirects: `view/<id>` -> `piece/<id>/play`; `edit/<id>` -> `piece/<id>/edit`; `edit/<id>/<doubt>` -> `piece/<id>/check/<doubt>`; `review/<id>`, `proof/<id>` -> `piece/<id>/check`; `proof` -> `review`; `piece/<id>` -> `piece/<id>/play`; anything else null.
- Produces (`lib/piece/modes.ts`):
  ```ts
  export function modesFor(piece: Pick<Piece, "scan_pages" | "current_version_id">): Mode[];   // play always; edit with a version; check with scan_pages > 0 and a version
  export function settledMode(wanted: Mode, piece: Pick<Piece, "scan_pages" | "current_version_id">): Mode;   // wanted if offered, else "play"
  export const MODE_NAMES: Record<Mode, string>;   // { play: "Play", edit: "Edit", check: "Check" }
  ```
- Produces (`lib/client.svelte.ts`): `export function replaceRoute(path: string): void` (`history.replaceState(null, "", "#/" + path)`, then `route.parts` set from the new hash; `before()` unchanged).
- `nav.section`: `piece` -> `"library"`, `play` -> `"setlists"`. `update.mayInterrupt`: false for `piece` and `play` (and the old names while they exist).

- [ ] **Step 1: Write the failing tests**

```ts
it("an old doubt link lands in Check on that doubt", () => {
  expect(redirectOf(["edit", "p1", "12"])).toBe("piece/p1/check/12");
  expect(redirectOf(["edit", "p1", "b12.0"])).toBe("piece/p1/check/b12.0");
  expect(redirectOf(["review", "p1"])).toBe("piece/p1/check");
  expect(redirectOf(["proof"])).toBe("review");
  expect(redirectOf(["library"])).toBeNull();
});
it("a piece address round-trips through its parts", () => {
  for (const a of ["piece/p1/play", "piece/p1/edit", "piece/p1/check/12", "piece/p1/play/v/v9", "play/s1/2/edit"]) expect(addressOf(pieceRoute(a.split("/"))!)).toBe(a);
});
it("a set list with no entry starts at the first in Play", () => expect(pieceRoute(["play", "s1"])).toEqual({ kind: "setlist", setlistId: "s1", entry: 0, mode: "play" }));
it("an unknown mode is Play", () => expect(pieceRoute(["piece", "p1", "draw"])).toMatchObject({ mode: "play" }));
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

- [ ] **Step 2: Run them to see them fail**

Run: `cd app && npx vitest run src/lib/piece`
Expected: FAIL, cannot resolve `./route`.

- [ ] **Step 3: Implement `route.ts`, `modes.ts`, `replaceRoute`, and the `nav`/`update` changes**

- [ ] **Step 4: Run them to see them pass**

Run: `cd app && npx vitest run && npx svelte-check`
Expected: PASS, 0 errors.

- [ ] **Step 5: Commit**

```bash
git add app/src/lib/piece app/src/lib/client.svelte.ts app/src/lib/nav.ts app/src/lib/update.ts app/src/lib/*.test.ts
git commit -m "Addresses for one screen per piece with its mode in them, the old addresses redirected there, and the modes a piece has"
```

**Beta: no** (nothing uses it yet).

---

### Task 6: The piece screen, with Play on it

**Files:**
- Create: `app/src/lib/piece/entries.svelte.ts`, `app/src/routes/Piece.svelte`, `app/src/components/piece/{PieceBar,ModeBar,MoreMenu,PlayStage,PlayPanels,PlayTools}.svelte`
- Modify: `app/src/App.svelte`, `app/src/routes/Library.svelte`, `app/src/routes/Setlists.svelte` (links only), `app/src/routes/NewPiece.svelte`, `app/src/components/{JobRow,EditorInstruments}.svelte` (links), `app/tools/{offline-walk,view-walk,listen-walk,head-look}.mjs` (new addresses where they assert the URL or a link's `href`)
- Delete: `app/src/routes/Viewer.svelte`

**Interfaces:**
- Consumes: Task 5 (`pieceRoute`, `addressOf`, `redirectOf`, `replaceRoute`, `modesFor`, `settledMode`, `modeKey`, `MODE_NAMES`).
- Produces (`lib/piece/entries.svelte.ts`), moved from `Viewer.svelte`'s loading section with its behaviour unchanged:
  ```ts
  export type Entry = {
    key: string; n: number; pieceId: string; title: string; note: string; piece: Piece | null; versionId: string | null;
    version: Version | null; doubts: number[]; scanPages: number; indexes: Record<string, PageIndex>;
    surface: "score" | "scan"; marks: Markings; rev: number; problem: string; hidden: string[];
  };
  export class Entries {
    list: Entry[];                // $state.raw
    setlist: Setlist | null;      // $state.raw
    prefsAll: AllPrefs;           // $state.raw
    sheet: { width: number; height: number };   // the screen the pages are laid out for
    loading: boolean; fatal: string; notice: string;
    constructor(api: Api, ids: { pieceId?: string; setlistId?: string; versionId?: string });
    effs: Prefs[];                                     // $derived, inForce per entry
    print(values: Prefs, size?: { width: number; height: number }): string;
    prof(e: Entry): string;
    open(measure: () => { width: number; height: number }, settled: () => Promise<void>, start: number): Promise<{ entry: number; page: number }>;
    patch(i: number, changes: Partial<Entry>): void;
    loadIndex(e: Entry, print: string): Promise<PageIndex | null>;
    refreshUnread(): Promise<void>;
    versionMade(i: number, versionId: string): Promise<void>;   // after a save or a take: piece, version, index for the current print
  }
  ```
- Produces (`components/piece/ModeBar.svelte`): props `{ mode: Mode; modes: Mode[]; onmode: (m: Mode) => void }`; one button per mode in `modes`, icon `BookOpen` / `FileMusic` / `ListChecks` with its `MODE_NAMES` word, `aria-pressed`, `data-piece-mode-button`. Under 700 px the words are hidden visually but kept as `aria-label`.
- Produces (`components/piece/PieceBar.svelte`): props `{ title: string; sub?: Snippet; mode: Mode; modes: Mode[]; onmode: (m: Mode) => void; onback: () => void; tools?: Snippet; more?: Snippet; overlay?: boolean }`. `overlay` is Play's bar (absolute over the stage); otherwise it is in the flow (Edit, Check). Back is `ArrowLeft`; More is `MoreHorizontal` with `data-more`.
- Produces (`components/piece/MoreMenu.svelte`): props `{ piece: Piece; version: Version | null; onhistory: () => void; onsaid?: () => void; onerror: (said: string) => void }`; items Download MusicXML / preview PDF / doubts (from `Review.svelte`), Read the scan again, Check more thoroughly, Delete the piece (`pieces.ts` helpers, as Review does), History (`History` icon), Said and sent (only when `onsaid`, Check).
- Produces (`components/piece/PlayStage.svelte`): the rest of `Viewer.svelte`'s script and markup, moved, with props `{ entries: Entries; start: { entry: number; page: number }; shown: boolean; pieceBar: Snippet; onplace: (p: PlayPlace) => void }` (`PlayPlace` from Task 9's `handover.ts`; until then a local type with the same fields `{ entry: number; page: number; surface: "score" | "scan"; zoom: Zoom; two: boolean }`) and exports `leave(): void` (commit an open text box, cancel a drag, end a pinch at whole page, stop listening, sync markings), `goToBar(entry: number, stored: number | null): void`, `place(): PlayPlace`. The bar (`PieceBar` with `overlay`) is rendered where Viewer's `.bar` was; the panels markup moves into `PlayPanels.svelte` and the tray into `PlayTools.svelte`, each given the state they show and callbacks for what they change; the state itself stays in `PlayStage`. `shown = false` hides the stage with `visibility: hidden; content-visibility: hidden` and stops its key handler and its picture fetching loop, without unmounting.
- Produces (`routes/Piece.svelte`): props `{ route: PieceRoute }`. Owns `Entries`, `mode` (from the route, through `settledMode`), sets the address on a mode change with `replaceRoute(addressOf(...))`, handles `modeKey`, and renders `.piece` with the data attributes in Global Constraints. Until Task 9 it renders the old `Editor` for `edit` (with `doubt`), and until Task 11 the old `Review` for `check` with no doubt and the old `Editor` with the doubt for `check/<doubt>`; those components keep their own headers.
- `App.svelte`: before rendering, `const moved = redirectOf(route.parts)`; if set, `replaceRoute(moved)`. Until Task 11, `review/<id>` and `proof/<id>` are left alone (one guarded `if`, with a comment naming Task 11) and rendered as now. `{#key}` is `piece:<id>` or `play:<setlist>`.

- [ ] **Step 1: Add the walk checks**

In `app/tools/mode-switch.mjs` (no `--old`) add, before the Edit checks:

```js
check("an old link to the stand lands on the piece screen in Play", (await go(`#/view/${piece}`)).endsWith(`#/piece/${piece}/play`), true);
check("Check is not offered on a piece with no scan", await page.locator('[data-piece-mode-button="check"]').count(), 0);
check("asking for Check on a piece with no scan shows Play and says so in the address", (await go(`#/piece/${piece}/check`)).endsWith(`#/piece/${piece}/play`), true);
```

and in `app/tools/offline-walk.mjs` open the piece by `#/piece/<id>/play` once and by `#/view/<id>` once, each with the network off after the first visit, asserting the page turns as before.

- [ ] **Step 2: Run them to see them fail**

Run (server built from this branch): `node tools/mode-switch.mjs http://localhost:8765 work/walk-server/token.txt work/t6`
Expected: FAIL "an old link to the stand lands on the piece screen in Play" (the address stays `#/view/...`).

- [ ] **Step 3: Implement `entries.svelte.ts`, `Piece.svelte`, `PieceBar`, `ModeBar`, `MoreMenu`, `PlayStage`, `PlayPanels`, `PlayTools`; wire `App.svelte`; change the links (`#/view/<id>` -> `#/piece/<id>/play`, Library's Edit -> `#/piece/<id>/edit`, Review -> `#/piece/<id>/check` for scanned pieces, NewPiece -> `piece/<id>/edit`, EditorInstruments -> `piece/<id>/play`); delete `Viewer.svelte`**

Move code, do not rewrite it: the turning, settling, pictures, pointer and markings logic keeps its bodies. The Viewer's "open doubts" badge calls `onmode("check")`; its Edit link is gone (the mode bar has it); its write-on-the-page button keeps `Pencil` until Task 13. `PlayStage` is not to pass 1,100 lines; `Piece.svelte` not 450.

- [ ] **Step 4: Run the checks**

Run: `cd app && npx vitest run && npx svelte-check`, then build, then
`node tools/mode-switch.mjs ... work/t6` (the checks added in Step 1 pass; the Edit and Check ones still fail until Tasks 9 and 11),
`node tools/view-walk.mjs ...`, `node tools/offline-walk.mjs ...`, `node tools/listen-walk.mjs ...`, and
`node tools/turn-latency.mjs ...`.
Expected: vitest and svelte-check green; the walks print no FAIL; turn-latency's x6 upright and lying medians (frame, after, settled) within 5 % of Task 1's, or better. Write the turn rows into the `NOTES.md` section from Task 1.

- [ ] **Step 5: Commit**

```bash
git add -A app/src app/tools NOTES.md
git commit -m "One screen for a piece and for a set list, with Play on it as the stand was: the old addresses lead there, and the page turns are as quick as before"
```

**Beta: yes.**

---

### Task 7: Drafts that know when they were made

**Files:**
- Create: `app/src/lib/drafts.ts`, `app/src/lib/drafts.test.ts`
- Modify: `app/src/lib/editor.ts` (remove `saveDraft`, `loadDraft`, `draftKey`), `app/src/lib/editor.test.ts` (their tests move), `app/src/routes/Editor.svelte` (imports; `loadDraft(...).history`)

**Interfaces:**
- Produces:
  ```ts
  export type Keeper = Pick<Storage, "getItem" | "setItem" | "removeItem">;
  export type Draft = { history: History; at: number | null };          // at: seconds, the last change; null for a draft kept before times were
  export type Kept = { versionId: string; at: number | null; changes: number };
  export function saveDraft(storage: Keeper, versionId: string, history: History, now?: number): void;  // stores {"at": now, "done": [...]}; removes when empty
  export function loadDraft(storage: Keeper, versionId: string): Draft;  // reads both {at, done} and the old bare array
  export function discardDraft(storage: Keeper, versionId: string): void;
  export function staleDraft(storage: Keeper, versions: { id: string; created: number }[], current: string | null): Kept | null;   // the newest draft kept for a version that is not current
  export function draftTime(at: number | null, now?: number): string;
  export function resumeLine(at: number | null, now?: number): string;
  export function staleLine(at: number | null, now?: number): string;
  ```
  Words (exact): `draftTime`: the same day `"14:32"`, the day before `"yesterday at 14:32"`, else `"3 Dec at 14:32"` (en-GB, 24-hour). `resumeLine`: `` `Your unsaved changes from ${draftTime(at)} are back` ``, or `"Your unsaved changes are back"` when `at` is null. `staleLine`: `` `Your unsaved changes from ${draftTime(at)} were made on an earlier version. Another device has saved since.` `` (no time: `"Your unsaved changes were made..."`).

- [ ] **Step 1: Write the failing tests**

```ts
const store = () => { const m = new Map<string, string>(); return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v), removeItem: (k: string) => void m.delete(k) }; };
it("a draft keeps the time of its last change", () => {
  const s = store(); saveDraft(s, "v1", { done: [[op("write")]], undone: [] }, 1_764_934_320);
  expect(loadDraft(s, "v1")).toEqual({ history: { done: [[op("write")]], undone: [] }, at: 1_764_934_320 });
});
it("a draft kept before its time was recorded is still opened", () => {
  const s = store(); s.setItem("sheeets.draft.v1", JSON.stringify([[op("write")]]));
  expect(loadDraft(s, "v1")).toEqual({ history: { done: [[op("write")]], undone: [] }, at: null });
});
it("a draft on a version that is no longer current is found, the newest first", () => {
  const s = store(); saveDraft(s, "v1", hist(2), 100); saveDraft(s, "v2", hist(1), 200);
  expect(staleDraft(s, [{ id: "v1", created: 1 }, { id: "v2", created: 2 }, { id: "v3", created: 3 }], "v3")).toEqual({ versionId: "v2", at: 200, changes: 1 });
  expect(staleDraft(s, [{ id: "v2", created: 2 }], "v2")).toBeNull();
});
it("the notice says the time of the changes in words", () => {
  const now = Date.UTC(2026, 11, 5, 15, 0) / 1000;
  expect(resumeLine(now - 1800, now)).toMatch(/^Your unsaved changes from \d\d:\d\d are back$/);
  expect(resumeLine(now - 86400, now)).toMatch(/^Your unsaved changes from yesterday at \d\d:\d\d are back$/);
  expect(resumeLine(null, now)).toBe("Your unsaved changes are back");
});
it("storage that refuses leaves the edits for this visit only", () => { /* setItem throws: saveDraft does not throw */ });
```

- [ ] **Step 2: Run them to see them fail**

Run: `cd app && npx vitest run src/lib/drafts.test.ts`
Expected: FAIL, cannot resolve `./drafts`.

- [ ] **Step 3: Implement `drafts.ts`; move the callers in `Editor.svelte` to it**

- [ ] **Step 4: Run them to see them pass**

Run: `cd app && npx vitest run && npx svelte-check`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/src/lib/drafts.ts app/src/lib/drafts.test.ts app/src/lib/editor.ts app/src/lib/editor.test.ts app/src/routes/Editor.svelte
git commit -m "A draft keeps the time of its last change, a draft left on an older version can be found, and the words that say so"
```

**Beta: no** (no visible change).

---

### Task 8: An edit session that outlives the editing surface

**Files:**
- Create: `app/src/lib/piece/editsession.svelte.ts`, `app/src/lib/piece/editsession.test.ts`
- Modify: `app/src/routes/Editor.svelte` (uses the session for its server section; still the editor until Task 9)

**Interfaces:**
- Consumes: Task 7 (`saveDraft`, `loadDraft`, `discardDraft`, `Draft`).
- Produces:
  ```ts
  export type Where = { page?: number; focus?: { part: number; measure: number } };
  export interface DeskLike {
    open(version: string, view: Record<string, string>): Promise<void>;
    ready(version: string, view?: Record<string, string>): boolean;
    quick<T>(version: string, ops: unknown[]): Promise<T | null>;
    post<T>(version: string, work: "preview" | "copy" | "sound", body: Record<string, unknown>): Promise<T>;
    saved(from: string, ops: unknown[], to: string): Promise<void>;
  }
  export const UNREACHABLE = "Editing needs the server or this device's editor, and neither can be reached. Play still works.";
  export class EditSession {
    constructor(deps: { api: Pick<Api, "get" | "post">; desk: DeskLike; storage: Keeper; pieceId: string; version: Version; now?: () => number });
    version: Version; history: History; preview: Preview | null; known: Map<string, Bar>;   // $state.raw
    busy: boolean; drawing: boolean; saving: boolean; error: string; note: string;          // $state
    view: Record<string, string>;                                                             // set by the surface
    readonly draftAt: number | null;      // the draft's time when the session was made; null without one
    get dirty(): boolean;                 // history.done.length > 0
    queue(work: () => unknown): Promise<unknown>;
    refresh(where: Where | null, changed?: boolean): Promise<Preview | null>;
    quickly(): Promise<Preview | null | false>;
    drawSoon(): void;
    push(step: Op[]): void;               // history = push(...), saveDraft with now()
    fromSnap(): Preview | null;
    stepBack(): Promise<Preview | null>;  // undo: from a snapshot, else refresh
    stepAgain(): Promise<Preview | null>;
    save(confirmStale: (newer: { id: string; created: number }) => boolean): Promise<{ version: string; flags: unknown[] } | null>;
    discard(): void;                      // empty history, discardDraft, snapshots cleared
  }
  ```
  The bodies are `Editor.svelte`'s `queue`, `keepSnap`, `fromSnap`, `refresh`, `quickly`, `drawSoon`, `stepBack`/`stepAgain` (the history part) and `save` (the server part), moved. `save` first `GET /api/pieces/<id>`; when its `current_version_id` is not `version.id`, it calls `confirmStale` with that version's `{id, created}` and returns null on false. A `refresh` that fails with `status === 0` sets `error = UNREACHABLE`.

- [ ] **Step 1: Write the failing tests** (a fake desk and api; `preview` answers with a page)

```ts
it("a press is kept in the draft with its time at once", () => {
  const s = session({ now: () => 500 }); s.push([op("write")]);
  expect(loadDraft(storage, "v1")).toEqual({ history: { done: [[op("write")]], undone: [] }, at: 500 });
});
it("a step queued before the surface is put away is still done and kept in the draft", async () => {
  const s = session(); let surface: { gone: boolean } | null = { gone: false };
  const done = s.queue(async () => { s.push([op("write")]); await s.quickly(); });
  surface = null;                                  // the surface unmounts; the session stays with the screen
  await done;
  expect(loadDraft(storage, "v1").history.done).toHaveLength(1);
});
it("undo shows a state drawn before with no trip", async () => { /* push, refresh, push, refresh, stepBack: desk.post called 2 times, not 3 */ });
it("saving over a version another device has replaced asks first and keeps the draft when told no", async () => {
  api.current = "v2";                                         // GET /api/pieces/p1 says v2 is current
  const s = session(); s.push([op("write")]);
  expect(await s.save(() => false)).toBeNull();
  expect(loadDraft(storage, "v1").history.done).toHaveLength(1);
  expect(api.posted).not.toContain("/api/versions/v1/edits");
});
it("a save clears the draft and the session goes on in the new version", async () => { /* save(() => true): draft gone, s.version.id === "v2" */ });
it("an edit the version refuses is dropped from the draft and said", async () => { /* quick throws ApiError 409 {op: 0}: history empty, note set */ });
it("with nothing reachable, entering editing says so and nothing else breaks", async () => {
  desk.post = () => Promise.reject(Object.assign(new Error("offline"), { status: 0 }));
  const s = session(); expect(await s.refresh({ page: 1 })).toBeNull(); expect(s.error).toBe(UNREACHABLE);
});
```

- [ ] **Step 2: Run them to see them fail**

Run: `cd app && npx vitest run src/lib/piece/editsession.test.ts`
Expected: FAIL, cannot resolve `./editsession.svelte`.

- [ ] **Step 3: Implement `EditSession`; make `Editor.svelte` use it (its `act`, selection and tools unchanged)**

- [ ] **Step 4: Run them to see them pass**

Run: `cd app && npx vitest run && npx svelte-check`; build; `node tools/touch-walk.mjs ...`, `node tools/entry-walk.mjs ...`, `node tools/edit-walk.mjs ...` (old routes still redirect to the old editor).
Expected: PASS; walks print no FAIL.

- [ ] **Step 5: Commit**

```bash
git add app/src/lib/piece/editsession.svelte.ts app/src/lib/piece/editsession.test.ts app/src/routes/Editor.svelte
git commit -m "The editor's drafts, drawings and saving in a session of their own that lasts as long as the piece's screen, and saving over a newer version asks first"
```

**Beta: yes** (the editor behaves as before, plus the stale-save question).

---

### Task 9: Edit on the piece screen

**Files:**
- Create: `app/src/lib/piece/handover.ts`, `app/src/lib/piece/handover.test.ts`, `app/src/components/piece/{EditSurface,EditPanels,DraftNotice}.svelte`
- Modify: `app/src/routes/Piece.svelte`, `app/src/components/piece/PlayStage.svelte` (`goToBar`), `app/tools/{touch-walk,entry-walk,edit-walk,edit-speed,touch-speed,hear,score-walk,tablet-walk}.mjs` (open by `#/piece/<id>/edit`; `score-walk` and `tablet-walk` no longer look for the Scan, Bar-feedback or Doubts panels in Edit)
- Delete: `app/src/routes/Editor.svelte`

**Interfaces:**
- Consumes: Task 6 (`Entries`, `PlayStage.place()/goToBar()/leave()`, `PieceBar`, `ModeBar`), Task 7 (`resumeLine`, `staleLine`, `staleDraft`, `loadDraft`), Task 8 (`EditSession`, `Where`).
- Produces (`lib/piece/handover.ts`):
  ```ts
  export type PlayPlace = { entry: number; page: number; surface: "score" | "scan"; zoom: Zoom; two: boolean };
  export function editWhere(index: PageIndex | null, place: PlayPlace, bookmarkBar: number | null): Where;   // score: { focus: { part: 0, measure: firstBarOn(index, page) ?? 0 } }; scan or no index: the bookmark's bar, else { page: 1 }
  export function storedOf(origins: (number | null)[], draft: number): number | null;                     // the stored bar a draft's bar came from, or the nearest one before it that has one
  export function editZoomOf(z: Zoom): number;                                                             // Math.min(4, Math.max(1, Math.round(z.z * 4) / 4))
  export function centreOf(z: Zoom, stage: { width: number; height: number }, page: { left: number; top: number; width: number; height: number }): { fx: number; fy: number };   // the page fraction under the stage's centre
  export function scrollFor(at: { fx: number; fy: number }, box: { width: number; height: number }, page: { width: number; height: number }): { left: number; top: number };   // the scroll that puts that fraction at the box's centre, clamped at 0
  ```
- Produces (`components/piece/EditSurface.svelte`): `Editor.svelte`'s selection, writing, `run`/`carryOut`, questions, `pressed`, `hint` and markup (Sheet, Palette, Ask, signs strip, rest strip, pages pill with `Listen`, zoom), moved, with props `{ session: EditSession; piece: Piece; prefs: AllPrefs; sheet: { width: number; height: number }; where: Where; zoom: number; scroll: { fx: number; fy: number } | null; shown: boolean; side: "piece" | "changes" | "bar" | null; onpresented: () => void; onbar?: (b: { part: string; measure: number; was: number | null } | null) => void }` and exports `leave(): { measure: number | null; zoom: number }` (closes an open question, keeps the queue running, returns the bar it is on and its zoom), `jumpTo(p: number, measure: number): Promise<void>`. The root keeps `.editor` and its data attributes; the Select/Write switch keeps `data-mode`; Write's icon stays `Pencil` until Task 13. `onpresented` fires when `Sheet` has presented its first drawing (`data-drawn` > 0).
- Produces (`components/piece/EditPanels.svelte`): Editor's Piece and Changes panels, and its Bar panel without `BarFeedback` (length line, voices, `EditorTexts`, bar buttons stay in Edit: a piece with no scan has no Check to find them in), props `{ session: EditSession; side: "piece" | "changes" | "bar"; bar: Bar | null; picked: ...as Editor passes now; onact; onjump; onclose }`.
- Produces (`components/piece/DraftNotice.svelte`): props `{ line: string; changes: number; ondiscard: () => void; onclose: () => void; onopen?: () => void }`; root class `draft-notice`; a small strip under the bar with the line, Discard (asks `confirm(\`Discard ${n} unsaved ${n === 1 ? "change" : "changes"}? This cannot be undone.\`)`), a close `X`, and for a stale draft an "Open them" button.
- Host rules (`Piece.svelte`):
  - One `EditSession` per entry, made on the first entry to editing for that entry, kept until the screen closes or its version is replaced by a take; `Map<string /* entry key */, EditSession>`.
  - Entering editing: Play's `leave()`, `place()`; `editWhere(...)`; `editZoomOf(place.zoom)`; `centreOf` for the scroll. The Play stage stays shown until `onpresented`, then is hidden (no frame without a page). Afterwards the `EditSurface` stays mounted and is hidden with `content-visibility: hidden` while in Play or Check-without-editing.
  - Leaving editing for Play: `EditSurface.leave()`; `PlayStage.goToBar(entry, storedOf(preview.origins, measure))` only when `measure` is not null and that bar is not on the page Play left; Play's zoom is its own, unchanged.
  - The notice: shown on each entry to editing when the session's history is not empty (`resumeLine(draftAt)`), hidden on the first new press, on Discard and on close. A stale draft (`staleDraft` for the piece's other versions) shows `staleLine` with Open them (a session on that version, its Save asking through `confirmStale`: `confirm("Another device saved a newer version since. Save yours as the current version anyway? The newer one stays in the history.")`) and Discard.
  - Leaving the screen with a draft asks nothing: the draft is kept (as the editor does now); Back's title says "Unsaved changes are kept on this device."
  - Warming: after Play has been still 4 s, the host calls `session.refresh(editWhere(...))` in the background for the entry shown, only if measuring (Step 4) shows Play's x6 turns are not slower with it; otherwise warming starts at the first press of Edit and the handover covers the wait.

- [ ] **Step 1: Write the failing tests**

`handover.test.ts`:
```ts
it("Edit opens at the first bar of the page Play shows", () => {
  expect(editWhere(index3pages, { entry: 0, page: 2, surface: "score", zoom: WHOLE, two: false }, null)).toEqual({ focus: { part: 0, measure: 40 } });   // index3pages: page 2 starts at bar 40
});
it("a scan on the stand opens Edit at the bar last seen", () => expect(editWhere(index3pages, { entry: 0, page: 2, surface: "scan", zoom: WHOLE, two: false }, 17)).toEqual({ focus: { part: 0, measure: 17 } }));
it("a bar put in by the draft goes back to the stored bar before it", () => expect(storedOf([0, 1, null, 2], 2)).toBe(1));
it("Play's pinch becomes the editor's nearest size", () => expect(editZoomOf({ z: 1.6, x: -10, y: -40 })).toBe(1.5));
it("the music under the middle of the screen stays under it", () => {
  const at = centreOf({ z: 2, x: -400, y: -600 }, { width: 800, height: 1200 }, { left: 0, top: 0, width: 800, height: 1131 });
  expect(scrollFor(at, { width: 800, height: 1100 }, { width: 1600, height: 2262 })).toEqual({ left: 400, top: 650 });
});
```

`mode-switch.mjs` (already has the Edit and draft checks from Task 1) gains:
```js
// another device saves meanwhile
await call("POST", `/api/versions/${saved}/edits`, { ops: [oneMoreNote] });
await page.reload(); await modeButton("edit").tap();
check("a draft on an older version says so and is not opened silently", await page.locator(".draft-notice").textContent().then((t) => /were made on an earlier version/.test(t)), true);
// mid-pinch and mid-write
await pinchStart(); await page.keyboard.press("Alt+2"); await pinchEnd(); await page.keyboard.press("Alt+1");
check("a pinch cut short by a mode change leaves the page whole", await attr(".viewer", "data-zoom"), "100");
await openMarkingText("ff"); await page.keyboard.press("Alt+2"); await page.keyboard.press("Alt+1");
check("a marking being typed when the mode changed is kept", await markingsCount(), before + 1);
```

- [ ] **Step 2: Run them to see them fail**

Run: `cd app && npx vitest run src/lib/piece/handover.test.ts` -> FAIL, cannot resolve `./handover`. Build, `node tools/mode-switch.mjs ... work/t9` -> FAIL "no page is fetched or drawn on a switch after the first entry to Edit".

- [ ] **Step 3: Implement `handover.ts`, `EditSurface`, `EditPanels`, `DraftNotice`; host rules in `Piece.svelte`; move the walks to `#/piece/<id>/edit`; delete `Editor.svelte`**

- [ ] **Step 4: Run and measure**

Run: `cd app && npx vitest run && npx svelte-check`; build; `node tools/mode-switch.mjs ... work/t9`; `node tools/touch-walk.mjs`, `entry-walk.mjs`, `edit-walk.mjs`, `score-walk.mjs`, `tablet-walk.mjs`; `node tools/touch-speed.mjs ... 6` and `node tools/edit-speed.mjs ... 4`; `node tools/turn-latency.mjs ...` with warming on, then off.
Expected: green; mode-switch prints ok for every Play/Edit and draft check (the Check ones stay FAIL until Task 11); touch-speed's write ghost, undo and redo within 10 % of `NOTES.md`'s 0.6.2 figures (12 / 21 / 28 ms); turn-latency within 5 % of Task 1 with the warming rule chosen. Write the switch and turn rows, and which warming rule was kept and why, into `NOTES.md`.

- [ ] **Step 5: Commit**

```bash
git add -A app/src app/tools NOTES.md
git commit -m "Edit on the piece's own screen: the same page with the note tools, entered and left in the frame of the press, the draft kept with a notice that it is back"
```

**Beta: yes** (the Play + Edit step).

---

### Task 10: Checking a version (doubts and proofreading together)

**Files:**
- Create: `app/src/lib/piece/checking.svelte.ts`, `app/src/lib/piece/checking.test.ts`
- Modify: `app/src/lib/doubts.ts` (+ test) with `doubtsOn`

**Interfaces:**
- Consumes: `Outbox`, `reviewOrder`, `toAnswer`, `nextToAnswer`, `request`, `staysPut`, `sameBar`, `canUndo`, `withMark`/`withRemark`/`withoutRemark` (existing libs).
- Produces (`lib/doubts.ts`): `export function doubtsOn(order: Doubt[], part: string, first: number, last?: number): Doubt[]` (doubts whose bar is in `first..last` and whose part is `part` or none).
- Produces (`lib/piece/checking.svelte.ts`): the logic of `Review.svelte` (pick, answer, take, undo, outbox, looks) and `Proofread.svelte` (feedback, tell, say, all, take a remark) in one class:
  ```ts
  export const SAVE_FIRST = "Save or discard your changes first";
  export type Selected = { part: string; measure: number; upTo: number };
  export class Checking {
    constructor(deps: { api: Pick<Api, "get" | "put" | "post" | "del">; piece: Piece; version: Version; draftOpen: () => boolean; onversion: (v: Version) => void });
    piece: Piece; version: Version; feedback: PieceFeedback | null; look: Look | null;   // $state.raw
    selected: number | null; bar: Selected | null; done: Done[]; busy: boolean; error: string; note: string;
    blocked: number | null;               // the doubt whose choice was refused for an open draft
    readonly order: Doubt[]; readonly left: number;
    load(): Promise<void>;                // feedback and scan boxes
    pick(d: Doubt): Promise<void>;        // selects the doubt and its bar
    pickBar(b: Selected): void;           // selects the bar and its first doubt still to answer, if any
    answer(d: Doubt, state: Doubt["state"]): void;     // allowed with a draft open
    take(index: number, instrument?: string): Promise<"taken" | "blocked" | "refused">;   // "blocked" while draftOpen()
    undo(): Promise<void>;                // an answer always; a take's undo is "blocked" while draftOpen()
    tell(next: PieceFeedback, send: () => Promise<unknown>): void;
    say(kind: Remark["kind"], what: string, pin: { page: number; x: number; y: number; text: string }): void;
    all(state: "proofread" | "not"): void;
    withdraw(remark: Remark): void;
    close(): void;
  }
  ```

- [ ] **Step 1: Write the failing tests** (fake api recording calls)

```ts
it("taking a doubt's choice with a draft open is refused and makes no version", async () => {
  const c = checking({ draftOpen: () => true });
  expect(await c.take(3)).toBe("blocked");
  expect(c.blocked).toBe(3);
  expect(api.calls.some((p) => p.endsWith("/doubts/3/take"))).toBe(false);
});
it("an answer is given with a draft open, for it makes no version", () => { const c = checking({ draftOpen: () => true }); c.answer(doubt(3), "wrong"); expect(api.puts).toContain("/api/versions/v1/doubts/3"); });
it("undoing a take with a draft open is refused, for the draft is on the version the take made", async () => { /* take with no draft, then draftOpen true, undo: blocked, no PUT /api/pieces */ });
it("picking a doubt selects its bar, and picking a bar selects its first doubt to answer", async () => {
  const c = checking(); await c.pick(doubtOnBar(12)); expect(c.bar).toEqual({ part: "P1", measure: 12, upTo: 12 });
  c.pickBar({ part: "P1", measure: 30, upTo: 30 }); expect(c.selected).toBe(doubtOnBar(30).index);
});
it("a bar with no doubt is selected with none", () => { const c = checking(); c.pickBar({ part: "P1", measure: 99, upTo: 99 }); expect(c.selected).toBeNull(); });
it("answers go out in the order they were given", async () => { /* answer 1, 2, 3: PUTs in that order */ });
it("doubts on a bar are those of its part or of no part", () => expect(doubtsOn(order, "P1", 12).map((d) => d.index)).toEqual([4, 7]));
```

- [ ] **Step 2: Run them to see them fail**

Run: `cd app && npx vitest run src/lib/piece/checking.test.ts src/lib/doubts.test.ts`
Expected: FAIL, cannot resolve `./checking.svelte`.

- [ ] **Step 3: Implement `doubtsOn` and `Checking` (bodies moved from `Review.svelte` and `Proofread.svelte`)**

- [ ] **Step 4: Run them to see them pass**

Run: `cd app && npx vitest run && npx svelte-check`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/src/lib/piece/checking.svelte.ts app/src/lib/piece/checking.test.ts app/src/lib/doubts.ts app/src/lib/doubts.test.ts
git commit -m "Doubts and proofreading of one version in one place, refusing a choice that would make a version while a draft is open"
```

**Beta: no** (nothing uses it yet).

---

### Task 11: Check on the piece screen

**Files:**
- Create: `app/src/components/piece/{CheckLayout,CheckSidebar,SaidPanel}.svelte`
- Modify: `app/src/routes/Piece.svelte`, `app/src/App.svelte` (remove the Task 6 guard), `app/src/routes/Review.svelte` (the list only; a piece opens `#/piece/<id>/check`), `app/src/components/desk/Reading.svelte` (props `index?: PageIndex | null`, `print?: string`: when given, nothing is fetched for them), `app/src/components/{DoubtChoices,DoubtRow,Compare}.svelte` ("Correct this bar" calls `onfix` instead of linking to `#/edit/...`), `app/tools/{doubts-walk,proof-walk,instrument-walk,press-latency,shots-doubts}.mjs`
- Delete: `app/src/routes/Proofread.svelte`, `app/src/components/desk/Desk.svelte`, `app/src/components/desk/Modes.svelte`

**Interfaces:**
- Consumes: Task 10 (`Checking`, `SAVE_FIRST`, `doubtsOn`), Task 9 (`EditSurface`, `EditSession`, handover), Task 6 (`PieceBar`, `MoreMenu`, `Entries`).
- Produces (`components/piece/CheckLayout.svelte`): props `{ scan: Snippet | null; page: Snippet; sidebar: Snippet; tools?: Snippet }`. Layouts (pinned): wider than 1279 px and taller than 820 px: scan 31 %, page, sidebar `clamp(340px, 29vw, 460px)` on the right; lying below that: a Scan / Music swap over one pane (as Review's `.swap`), sidebar on the right; upright (portrait): scan 30 % above the page, sidebar a panel under the music, at most 42 % high; phone (under 700 px wide): the swap, and the sidebar a panel under the music at 45 % that collapses to one line naming the selected bar (`ChevronUp` / `ChevronDown`).
- Produces (`components/piece/CheckSidebar.svelte`): props `{ checking: Checking; editing: boolean; session: EditSession | null; bar: Bar | null; scanUrl: string; onfix: (d: Doubt | null) => void; onsave: () => void; ondiscard: () => void; onhistory: () => void }`. Top: the selected bar's name, `BarFeedback` (with `checking.feedback` and `checking.tell`), each doubt of `doubtsOn(...)` with its `DoubtChoices`; when `checking.blocked` is one of them, under its choices the line `SAVE_FIRST` and the buttons Save and Discard; when `editing`, the editing facts of the bar (length line, voices, `EditorTexts`, bar buttons, as Edit's Bar panel). Then a line, then the list: warnings, headings, `DoubtRow`s in `checking.order`, the last-answer strip with Undo. A History button (`History` icon) in its head.
- Selectors the walks use (pinned): the sidebar root `data-sidebar`; the refusal block `data-blocked` holding exactly the Save and Discard buttons; each choice card's take button in `DoubtChoices` `data-take`; `DoubtRow` keeps `data-doubt`; `Reading` keeps `data-reading` and `rect.on`; `ScanPane` keeps `data-scan`.
- Produces (`components/piece/SaidPanel.svelte`): Proofread's "Said and sent" panel, props `{ checking: Checking; onpick: (part: string | null, measure: number | null) => void; onpage: (page: number) => void; onclose: () => void }`; its open button in Check's tools keeps `ListChecks` until Task 13.
- Host rules (`Piece.svelte`):
  - Check is offered by `modesFor`; the page is `Reading` given `entries.prof(entry)` and the current index from `Entries` (no fetch on entering); taps select bars through `checking.pickBar`; picking a doubt selects its bar and `Reading` shows it (`chosen`).
  - The editing switch: a toggle in Check's tools, `FileMusic`, the word "Correct", `aria-pressed`, `data-check-editing`. On: the page becomes the entry's `EditSurface` (handover from `Reading` as from Play), Undo, Redo and Save in the bar, the palette under the music; scan and sidebar stay; the address stays `check`. A sidebar or doubt "Correct this bar" turns it on at that bar (`draftIndex(preview.origins, barOf(doubt))`). After a Save in Check the switch turns off, `entries.versionMade(...)`, `checking` gets the new version, and the bar stays selected.
  - A take that makes a version: `entries.versionMade(...)`; the entry's `EditSession` is dropped only when it has no draft (it cannot have one: takes are refused while it does).
  - `check/<doubt>`: a number opens on that doubt; `b<measure>.<part>` selects that bar of that part.
  - The More menu in Check has Said and sent.
- `App.svelte`: the Task 6 guard for `review/<id>` and `proof/<id>` is removed; all of `redirectOf` applies.

- [ ] **Step 1: Write the walk checks**

`mode-switch.mjs` (its scanned piece made as `doubts-walk.mjs` makes one, with a worker result) gains:
```js
check("Check shows the scan, the music and the doubts together", await page.locator(".piece [data-scan], .piece [data-reading], .piece [data-sidebar]").count(), 3);
await page.locator("[data-doubt]").nth(1).tap();
check("picking a doubt selects its bar on the music", await page.locator("[data-reading] rect.on").getAttribute("data-bar"), String(doubts[1].measure));
await page.locator("[data-check-editing]").tap();
check("correcting edits in place with the scan and the sidebar still there", [await page.locator(".piece .editor").isVisible(), await page.locator(".piece [data-scan]").isVisible(), await page.locator(".piece [data-sidebar]").isVisible()], [true, true, true]);
await writeOneNote();
await page.locator("[data-take]").first().tap();
check("a choice with a draft open is refused with both ways out beside it", [await page.locator("[data-sidebar]").textContent().then((t) => t.includes("Save or discard your changes first")), await page.locator("[data-blocked] button").count()], [true, 2]);
check("an old proofreading link lands in Check", (await go(`#/proof/${scanned}`)).endsWith(`#/piece/${scanned}/check`), true);
```

- [ ] **Step 2: Run them to see them fail**

Build; `node tools/mode-switch.mjs ... work/t11`
Expected: FAIL "Check shows the scan, the music and the doubts together" (the old Review is shown).

- [ ] **Step 3: Implement `CheckLayout`, `CheckSidebar`, `SaidPanel`, the host rules, the `Reading` props and the `onfix` callbacks; reduce `Review.svelte` to its list; delete `Proofread.svelte`, `Desk.svelte`, `Modes.svelte`; move the walks to the new addresses and selectors**

- [ ] **Step 4: Run them**

Run: `cd app && npx vitest run && npx svelte-check`; build; `node tools/mode-switch.mjs ... work/t11` (every check ok, the spec's walk complete: Play -> Edit -> Check -> Play with no page fetched or drawn after the first entry to Edit, page and zoom kept, the unsaved edit kept, the draft back after a reload with its notice); `doubts-walk.mjs`, `proof-walk.mjs`, `instrument-walk.mjs`; `press-latency.mjs` (Check opened on its first doubt no slower than Review was, in `NOTES.md`).
Expected: no FAIL. Write the switch rows into `NOTES.md`.

- [ ] **Step 5: Commit**

```bash
git add -A app/src app/tools NOTES.md
git commit -m "Check on the piece's own screen: the scan, the music and one sidebar for the bar and the doubts, correcting in place, and no choice taken over unsaved changes"
```

**Beta: yes** (the Check step).

---

### Task 12: Set lists with Edit and Check on an entry

**Files:**
- Modify: `app/src/routes/Piece.svelte`, `app/src/routes/Setlists.svelte` (its links stay `#/play/...`), `app/tools/mode-switch.mjs` (`--setlist`)
- Test: `app/src/lib/piece/route.test.ts`

**Interfaces:**
- Consumes: Tasks 5, 6, 9, 11.
- Rules: on a set list the modes are those of the entry on the stand (`modesFor(entry.piece)`); Edit and Check act on that entry's session and checking; the address is `play/<setlist>/<entry>/<mode>` (`replaceRoute`), and in Play it stays `play/<setlist>/<entry>` as it was opened (turning does not rewrite it); a card leaf has only Play. Back in Play after editing entry `n`: `PlayStage.goToBar(n, stored)`. Each entry keeps its own session; turning to another entry and pressing Edit opens that entry's session.

- [ ] **Step 1: Write the failing tests**

```ts
it("a set list's mode is kept with its entry in the address", () => {
  expect(addressOf({ kind: "setlist", setlistId: "s1", entry: 2, mode: "edit" })).toBe("play/s1/2/edit");
  expect(addressOf({ kind: "setlist", setlistId: "s1", entry: 2, mode: "play" })).toBe("play/s1/2");
});
```
`mode-switch.mjs --setlist` (makes a set list of two pieces with `POST /api/setlists`):
```js
await turnToEntry(1); await modeButton("edit").tap(); await writeOneNote(); await modeButton("play").tap();
check("back in Play the set list is on the entry that was edited", await attr(".viewer", "data-where").then((w) => /2 of 2/.test(w)), true);
await page.keyboard.press("ArrowLeft"); await page.keyboard.press("ArrowLeft"); await modeButton("edit").tap();
check("Edit on another entry opens that entry with no draft", await attr(".piece", "data-draft"), "0");
check("the first entry's draft is still on the device", await page.evaluate((v) => !!localStorage.getItem(`sheeets.draft.${v}`), versionOfEntry2), true);
```

- [ ] **Step 2: Run them to see them fail**

Run: `cd app && npx vitest run src/lib/piece/route.test.ts` (passes if Task 5 already formats it; then the walk fails); build; `node tools/mode-switch.mjs ... work/t12 --setlist`
Expected: FAIL "back in Play the set list is on the entry that was edited" or the Edit button is absent on a set list.

- [ ] **Step 3: Implement the rules in `Piece.svelte`**

- [ ] **Step 4: Run them**

Run: `cd app && npx vitest run && npx svelte-check`; build; `node tools/mode-switch.mjs ... --setlist`; `node tools/view-walk.mjs ...` (its set-list part).
Expected: no FAIL.

- [ ] **Step 5: Commit**

```bash
git add app/src/routes/Piece.svelte app/src/lib/piece app/tools/mode-switch.mjs
git commit -m "A set list's piece is edited and checked in place on the stand, and the set list is where it was afterwards"
```

**Beta: yes.**

---

### Task 13: One icon, one meaning, across the app

**Files:**
- Create: `app/src/lib/icons.ts`, `app/src/lib/icons.test.ts`
- Modify: every component listed below, `CLAUDE.md` (a section "Icons, one meaning each"; there is no `app/CLAUDE.md`)

**Interfaces:**
- Produces (`lib/icons.ts`):
  ```ts
  export const ICONS: Record<string, { icon: string; meaning: string }>;   // the table below, keyed by Lucide name
  ```
  Final table (Global Constraints' rows, plus): `X` close a panel or take a thing away; `Plus` / `Minus` add one more or make larger / make smaller, never zoom; `Check` chosen or right; `History` the piece's history and the markings' history; `Play` (triangle) sound playback only; `Headphones` listen on the stand; `MoreHorizontal` More; `Undo2` / `Redo2` undo, redo; `Save` save; `ClipboardList` said and sent; `TextCursorInput` a text marking changed (markings history row).
- Changes (pinned): `nav.ts` Review `CircleCheck` -> `ListChecks`; Library Edit `Pencil` -> `FileMusic`, Library Review button -> `ListChecks` "Check"; Play's write-on-the-page button `Pencil` -> `PenLine`; Edit's Write `Pencil` -> `Music2`; markings history `edit: Pencil` -> `TextCursorInput`; Said and sent `ListChecks` -> `ClipboardList`; Setlists "Play" (the set list on the stand) `Play` -> `BookOpen`; JobRow Review link -> `ListChecks` "Check".

- [ ] **Step 1: Write the failing test**

```ts
const sources = import.meta.glob("../**/*.svelte", { query: "?raw", import: "default", eager: true }) as Record<string, string>;
const imported = (text: string) => (/import \{([^}]*)\} from "@lucide\/svelte"/.exec(text)?.[1] ?? "").split(",").map((s) => s.trim()).filter(Boolean);
it("the plain pencil is used nowhere", () => {
  expect(Object.entries(sources).filter(([, t]) => imported(t).includes("Pencil")).map(([f]) => f)).toEqual([]);
});
it("every icon in use is in the table with its one meaning", () => {
  const used = new Set(Object.values(sources).flatMap(imported));
  expect([...used].filter((name) => !ICONS[name]).sort()).toEqual([]);
});
it("a ticked circle is not used for review", () => expect(Object.values(sources).some((t) => imported(t).includes("CircleCheck"))).toBe(false));
```
(`nav.ts` is checked too: add it to the scan with a second glob over `../lib/*.ts`.)

- [ ] **Step 2: Run it to see it fail**

Run: `cd app && npx vitest run src/lib/icons.test.ts`
Expected: FAIL listing `Pencil` users and the icons not yet in the table.

- [ ] **Step 3: Write `icons.ts` with every icon in use (list them from the failing test's output, each with its one meaning), make the pinned changes, write the table into `CLAUDE.md`**

- [ ] **Step 4: Run it to see it pass**

Run: `cd app && npx vitest run && npx svelte-check`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/src CLAUDE.md
git commit -m "One icon, one meaning, everywhere in the app, kept by a test and written into CLAUDE.md"
```

**Beta: yes.**

---

### Task 14: The history panel, and opening the version an entry made

**Files:**
- Create: `app/src/lib/events.ts`, `app/src/lib/events.test.ts`, `app/src/components/piece/HistoryPanel.svelte`
- Modify: `app/src/routes/Piece.svelte`, `app/src/lib/piece/entries.svelte.ts` (`versionId` given: that version, not the current), `app/src/components/piece/{MoreMenu,CheckSidebar}.svelte` (open it)

**Interfaces:**
- Consumes: Task 2's route; the entry's `EditSession.history.done.length` (Task 8) for the draft line; Task 5's `piece/<id>/play/v/<version>`; Task 6's `Entries` constructor `versionId`.
- Produces (`lib/events.ts`):
  ```ts
  export type EventKind = "edit" | "doubt" | "proofread" | "drawing" | "reading" | "piece";
  export type PieceEvent = { id: string; at: number; device: string | null; kind: EventKind; line: string; version_id: string | null; detail: { said?: string[] } & Record<string, unknown>; backfilled: boolean };
  export type EventPage = { events: PieceEvent[]; next: string | null };
  export const FILTERS: { id: EventKind | "all"; label: string }[];   // All, Edits, Doubts, Proofreading, Drawings, Reading
  export function eventsPath(pieceId: string, kind: EventKind | "all", before: string | null): string;   // /api/pieces/<id>/events[?kind=..][&before=..]
  export function merged(held: PieceEvent[], page: PieceEvent[]): PieceEvent[];   // by id, newest first
  export function draftLine(changes: number): string | null;   // "Unsaved draft on this device: 1 change" / "N changes"; null for 0
  ```
- Produces (`HistoryPanel.svelte`): props `{ pieceId: string; draftChanges: number; onversion: (versionId: string) => void; onclose: () => void }`; the filter chips (`FILTERS`), the draft line on top (not a history row), each row: time (`relative`), device (or "this account" when null), the line, and for an edit the `detail.said` list under it, folded; a row with `version_id` is a button that calls `onversion`; "Show older" while `next`. Opened as a side sheet from More (every mode) and from Check's sidebar.
- An older version: `piece/<id>/play/v/<version>` shows Play on that version with markings mapped as Play does for any version (`marks.maps`), a strip "A version from <date>, not the current one" with "Make current" (`PUT /api/pieces/<id>` `current_version_id`, then the plain address) and "Back to the current version"; Edit and Check are not offered there.

- [ ] **Step 1: Write the failing tests**

```ts
it("a page of older rows is put under the ones held, once each", () => expect(merged([e("b", 20), e("a", 30)], [e("b", 20), e("c", 10)]).map((x) => x.id)).toEqual(["a", "b", "c"]));
it("an unsaved draft is a line of its own, never a row of the history", () => {
  expect(draftLine(3)).toBe("Unsaved draft on this device: 3 changes");
  expect(draftLine(1)).toBe("Unsaved draft on this device: 1 change");
  expect(draftLine(0)).toBeNull();
});
it("the filter is asked of the server, not done here", () => expect(eventsPath("p1", "doubt", "30:x")).toBe("/api/pieces/p1/events?kind=doubt&before=30%3Ax"));
```
`mode-switch.mjs` gains: open More -> History; check the first row reads "Saved 1 change in bar 1 as a new version" after a save, the draft line is shown with a draft open, and tapping that row lands on `#/piece/<id>/play/v/<version>` with the strip shown.

- [ ] **Step 2: Run them to see them fail**

Run: `cd app && npx vitest run src/lib/events.test.ts`
Expected: FAIL, cannot resolve `./events`.

- [ ] **Step 3: Implement `events.ts`, `HistoryPanel.svelte`, the older-version view, and the two ways to open the panel**

- [ ] **Step 4: Run them**

Run: `cd app && npx vitest run && npx svelte-check`; build; `node tools/mode-switch.mjs ... work/t14`
Expected: no FAIL.

- [ ] **Step 5: Commit**

```bash
git add app/src app/tools/mode-switch.mjs
git commit -m "The history of everything done to a piece, from the More menu and from Check, newest first a page at a time, with a way to open the version an entry made"
```

**Beta: yes.**

---

### Task 15: Remove what the merge left behind

**Files:**
- Modify: whatever the sweep finds; `app/src/lib/client.svelte.ts` (`before()` if nothing uses it), `app/src/lib/update.ts` and `nav.ts` (drop the old route names)

**Interfaces:**
- Consumes: everything above.

- [ ] **Step 1: Write the failing test**

`app/src/lib/piece/route.test.ts`:
```ts
const sources = import.meta.glob("../../**/*.{svelte,ts}", { query: "?raw", import: "default", eager: true }) as Record<string, string>;
it("nothing links to an old piece address any more", () => {
  const old = /#\/(view|edit|review|proof)\/|go\(`(view|edit|proof)\/|route\.parts\[0\] === "(view|edit|proof)"/;
  expect(Object.entries(sources).filter(([f, t]) => !f.includes("route.ts") && !f.endsWith(".test.ts") && old.test(t)).map(([f]) => f)).toEqual([]);
});
```

- [ ] **Step 2: Run it to see it fail**

Run: `cd app && npx vitest run src/lib/piece/route.test.ts`
Expected: FAIL naming any file still using an old address (or PASS if the earlier tasks left none; then go on).

- [ ] **Step 3: Remove the leftovers it names, unused exports (`npx svelte-check` and a search for each export of the deleted files' former imports), the old route names in `update.ts` and `nav.ts`, and `components/desk/` if only `Reading.svelte` and `ScanPane.svelte` remain (move both to `components/piece/` and fix the imports)**

- [ ] **Step 4: Run it to see it pass**

Run: `cd app && npx vitest run && npx svelte-check`; `$PYTEST`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add -A app/src
git commit -m "The four screens a piece had are gone, and nothing links to them"
```

**Beta: yes.**

---

### Task 16: Final measurements, walks and screenshots

**Files:**
- Modify: `app/tools/shots.mjs` (a lying tablet size 1280 x 800; the three modes' addresses as defaults when none are given), `NOTES.md`, `CHANGELOG.md` if the repo keeps one at the release, the skills named below

**Interfaces:**
- Consumes: everything.

- [ ] **Step 1: Run every test**

Run: `cd app && npx vitest run && npx svelte-check`; `$PYTEST`
Expected: all pass (847 Python tests plus Tasks 2-4's; vitest all green).

- [ ] **Step 2: Run every walk against the build**

Run: `mode-switch.mjs` (plain and `--setlist`), `touch-walk.mjs`, `entry-walk.mjs`, `edit-walk.mjs`, `view-walk.mjs`, `offline-walk.mjs`, `doubts-walk.mjs`, `proof-walk.mjs`, `score-walk.mjs`, `tablet-walk.mjs`, `listen-walk.mjs`, `instrument-walk.mjs`, `upload-walk.mjs`.
Expected: no FAIL anywhere.

- [ ] **Step 3: Measure against Task 1**

Run: `turn-latency.mjs` and `mode-switch.mjs` at x6, 800 x 1280, and `touch-speed.mjs ... 6`.
Expected: page turns no worse than the baseline (x6 medians within noise, 5 %); every switch after the first entry to Edit fetches nothing from `/view/`, `/edit/preview` or `/scan/` and draws nothing, in the frame of the press. Write the before/after table into `NOTES.md` under the Task 1 section, with what was not measured (no Android device: Chromium with the throttle stands in for the tablet).

- [ ] **Step 4: Screenshots, looked at**

Run: `node tools/shots.mjs http://localhost:8765 work/walk-server/token.txt work/shots piece/<id>/play piece/<id>/edit piece/<scanned>/check piece/<scanned>/check/3 play/<setlist>/1/edit`
Look at every picture: dark and light; 390, 800 x 1280 upright, 1280 x 800 lying, 1440. Check: nothing scrolls sideways; the mode bar fits at 390 (icons only); Check's sidebar collapses on a phone; the draft notice and the refusal line read in British English with no em dash; selected states use the neutral fill.

- [ ] **Step 5: Keep the skills up to date and commit**

Add to `C:\Users\spill\.claude\skills\sheet-music\references\editing.md` what the merge measured (mode switch cost, the warming rule and why), and to `house-style` the icon table's new rows if they are a rule for every app (else a pointer to Sheeets' `CLAUDE.md`). Then:

```bash
git add app/tools/shots.mjs NOTES.md CHANGELOG.md
git commit -m "The merged piece screen measured against 0.6.2, every walk run, and the three modes looked at in both themes at four sizes"
```

**Beta: no** (this is the release candidate for the tablet; the owner says when it ships).
