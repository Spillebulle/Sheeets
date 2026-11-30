# Milestone 1: server, worker, upload and review — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Upload a scan from any browser, have a worker read it with the existing two-engine pipeline, watch progress, and review the doubts beside the scan, served from Docker on `lin-pancake-01` behind the owner's proxy.

**Architecture:** A FastAPI app (`sheeets serve`) owns accounts, device tokens, storage (SQLite + content-addressed files) and a job queue. Workers (`sheeets worker`) claim jobs over HTTP, run `two_engines.read_with_two_engines` (or `transcribe` when only one engine is installed), and post the finished version back. A Svelte 5 web UI, built into the server package, is a client of the same public API.

**Tech Stack:** Python 3.12+ (FastAPI, uvicorn, python-multipart, argon2-cffi, httpx, verovio, pymupdf), SQLite (stdlib `sqlite3`), Svelte 5 + Vite + TypeScript + vitest, Lucide (`@lucide/svelte`), Docker (Ubuntu 24.04 base).

**Spec:** `docs/superpowers/specs/2026-11-10-apps-design.md`

## Global Constraints

- The checkout is **not a git repository** and the owner commits only on request: no commit steps; each task ends with the full test suite green instead (`C:/Users/spill/.venvs/sheeets/Scripts/python.exe -m pytest`, currently 273 tests).
- Use the venv `C:/Users/spill/.venvs/sheeets`, never the global Python (`CLAUDE.md`).
- Server code lives in `src/sheeets/server/`; it is wiring like `cli.py` — it may import any stage, no stage imports it. `notes.py` stays pure.
- New Python dependencies go only in a new extra: `server = ["fastapi", "uvicorn[standard]", "python-multipart", "argon2-cffi", "httpx", "verovio"]`. The core install is unchanged.
- The HTTP API is the one contract. The web UI uses only routes under `/api/` that a desktop or Android client could equally use.
- Ingest as is: the server never edits a reading. A version is immutable once written.
- Never commit or bake a score into the image; fleet music stays in `fleet/`.
- UI: house style from `C:\Users\spill\Code\Design-Principles\STYLE-GUIDE.md`; `tokens.css` copied verbatim with `--accent-h: 330`; `<html class="web">`; Archivo; Lucide icons only; British spelling; sentences; no em dashes in UI copy; both themes; no progress bar animated over an unknown (§7.18); a disabled control explains itself in a tooltip.
- Sign-in required for everything except `GET /api/health`, `POST /api/setup` (only while no account exists), `POST /api/sessions`, and static assets.
- Plain HTTP is for the container network and `localhost`; the public address is HTTPS via the owner's proxy (HomeLab Manager / Nginx Proxy Manager). Sheeets ships no proxy.
- Audiveris 5.6.2 pinned. Copisteria pinned to commit `c685f280914d91a694494588d9f6a376d7917eba`, weights from Hugging Face `kobimusic/copista-28m`, loaded weights-only (the wrapper in `C:\Users\spill\tools\copisteria-safe.py`).
- Upload limits: at most 200 MB per upload, at most 300 pages; accepted types by content (magic bytes): PDF, PNG, JPEG, TIFF.
- Sign-in rate limit: 5 failed attempts per 5 minutes per client address, then `429`.

## Review Focus

1. **Something that is not music, or is damaged** (a photo of a cat, a corrupt PDF, a 0-byte file): an unreadable file is refused at upload with a sentence saying why; a readable file the engines find nothing in ends as a *failed* job with the engine's reason, never stuck as running.
2. **A worker dies mid-job** (container restarted, machine off): the job returns to the queue when its lease runs out and is read again; the UI shows it queued, not running forever.
3. **The server restarts with jobs queued or running**: queued stay queued, running go back to queued, nothing is lost.
4. **The tablet's token is revoked or the session expires mid-use**: every screen reacts to `401` by going to sign-in with a sentence, not a blank page or a spinner.
5. **A doubt that names no bar** (missing bars, a failed page, `measure: null`): it is listed in Review with its page if any, and selecting it shows the page without a highlight rather than throwing.

Each has a test in the task that owns the code (marked **RF1** to **RF5**).

---

## File structure

```
src/sheeets/server/
  __init__.py
  config.py        Settings from env: data dir, limits, lease, CORS-free (same origin)
  store.py         SQLite schema + data access; blobs by sha256 on disk
  auth.py          setup, sign-in, device tokens, rate limit, FastAPI dependencies
  jobs.py          queue: enqueue, claim with lease, renew, finish, fail, requeue
  progress.py      transcribe's progress lines -> ProgressEvent
  render.py        scan page -> PNG; MusicXML page -> SVG (Verovio)
  app.py           FastAPI app factory: routes, static web UI
  worker.py        `sheeets worker` loop: claim, download, read, post
  web/             built UI (output of app/ build; not hand-edited)
src/sheeets/cli.py           + `serve` and `worker` subcommands
tests/test_server_store.py, test_server_auth.py, test_server_jobs.py,
tests/test_server_progress.py, test_server_api.py, test_server_worker.py
app/                          Svelte 5 + Vite + TS
  package.json, vite.config.ts, tsconfig.json, index.html
  src/styles/tokens.css (copied), src/styles/app.css, src/fonts/Archivo.ttf
  src/lib/api.ts       typed client; 401 handling
  src/lib/session.ts   token in localStorage (try/catch), current account
  src/routes/          Setup.svelte, SignIn.svelte, Upload.svelte, Review.svelte, Settings.svelte
  src/components/      Shell.svelte, TopBar.svelte, Sidebar.svelte, BottomBar.svelte, JobRow.svelte, DoubtRow.svelte
  src/lib/*.test.ts    vitest
docker/Dockerfile, docker/compose.yaml, docker/copisteria, docker/README.md
```

---

### Task 1: Storage and configuration

**Files:**
- Create: `src/sheeets/server/__init__.py`, `config.py`, `store.py`
- Modify: `pyproject.toml` (add the `server` extra; `dev` gains `httpx`)
- Test: `tests/test_server_store.py`

**Interfaces:**
- Produces:
  - `Settings` dataclass: `data: Path`, `max_upload_bytes: int = 200 * 2**20`, `max_pages: int = 300`, `lease_seconds: int = 600`; `Settings.from_env()` reads `SHEEETS_DATA` (default `./sheeets-data`), `SHEEETS_MAX_UPLOAD_MB`, `SHEEETS_LEASE_SECONDS`.
  - `Store(settings)`: opens `data/sheeets.db` (WAL), creates schema, `data/blobs/ab/cdef…`.
  - `Store.put_blob(data: bytes) -> str` (sha256 hex; writing the same bytes twice stores once), `Store.blob_path(sha: str) -> Path`.
  - Tables (shapes; builder picks columns beyond these): `accounts(id, name, password_hash, created)`, `devices(id, account_id, label, token_hash, kind 'device'|'worker', created, last_seen, revoked)`, `pieces(id, account_id, title, created, current_version_id)`, `uploads(piece_id, position, sha, filename, media_type)`, `versions(id, piece_id, parent_id, created, provenance_json, musicxml_sha, doubts_sha, preview_sha)`, `jobs(id, piece_id, state 'queued'|'running'|'done'|'failed', worker_id, lease_until, stage, done, total, last_line, error, created, finished)`, `doubt_reviews(version_id, doubt_index, state 'open'|'checked', device_id, at)`.
  - Every row id is a random URL-safe string (`secrets.token_urlsafe(9)`), not an autoincrement, so ids from different devices later cannot collide.

- [ ] **Step 1: Write failing tests** — `test_the_same_bytes_are_stored_once` (put twice, one file on disk, same sha); `test_a_fresh_data_folder_gets_the_schema` (open `Store` on `tmp_path`, `PRAGMA table_info(jobs)` lists `lease_until`); `test_the_store_reopens_without_losing_rows`.
- [ ] **Step 2: Run, expect FAIL** (`ModuleNotFoundError: sheeets.server`).
- [ ] **Step 3: Implement** `Settings`, `Store` as above. `pip install -e .[server,dev]` into the venv.
- [ ] **Step 4: Run tests, expect PASS; run the whole suite, expect 273 + new passing.**

### Task 2: Accounts, sign-in and device tokens

**Files:**
- Create: `src/sheeets/server/auth.py`
- Test: `tests/test_server_auth.py`

**Interfaces:**
- Consumes: `Store`.
- Produces:
  - `create_account(store, name: str, password: str) -> str` — raises `AccountExists` if any account exists (one account in M1). Password at least 10 characters, else `ValueError("Use at least 10 characters.")`. Hash with argon2id.
  - `sign_in(store, name, password, label: str, kind="device") -> str` — returns a new token (`secrets.token_urlsafe(32)`); stores only `sha256(token)`; raises `BadCredentials`.
  - `device_for(store, token: str) -> Device | None` (None if unknown or revoked; updates `last_seen`).
  - `list_devices(store, account_id) -> list[Device]`, `revoke(store, account_id, device_id)`.
  - `RateLimiter(attempts=5, window=300).check(key: str)` raises `TooManyAttempts`; `.fail(key)`; `.clear(key)`.
  - FastAPI dependencies (used by Task 6): `require_device` (kind `device`), `require_worker` (kind `worker`); both read `Authorization: Bearer <token>`, `401` otherwise.

- [ ] **Step 1: Write failing tests** — `test_only_a_hash_of_the_token_is_stored` (raw token not in any `devices` column); `test_a_revoked_device_is_no_longer_signed_in` (**RF4** at store level); `test_a_second_account_is_refused_in_milestone_one`; `test_a_short_password_is_refused_with_a_sentence`; `test_the_sixth_failed_sign_in_in_five_minutes_is_refused` (inject a clock); `test_a_worker_token_cannot_act_as_a_device`.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** `auth.py` as above.
- [ ] **Step 4: Tests PASS; whole suite green.**

### Task 3: The job queue

**Files:**
- Create: `src/sheeets/server/jobs.py`
- Test: `tests/test_server_jobs.py`

**Interfaces:**
- Consumes: `Store`, `Settings.lease_seconds`.
- Produces (all take `store` first; `now` injectable for tests):
  - `enqueue(store, piece_id) -> str`
  - `claim(store, worker_id, now) -> Job | None` — oldest `queued` job, or a `running` job whose `lease_until < now`; sets `running`, `worker_id`, `lease_until = now + lease`. Atomic (`BEGIN IMMEDIATE`) so two workers never get one job.
  - `report(store, job_id, worker_id, event: ProgressEvent, now)` — renews the lease, stores stage/done/total/last_line; refuses (`LostLease`) if the job now belongs to another worker.
  - `finish(store, job_id, worker_id, version_id)`, `fail(store, job_id, worker_id, error: str)`.
  - `recover(store)` — on server start: `running` → `queued` (**RF3**).
  - `Job` dataclass mirrors the row.

- [ ] **Step 1: Write failing tests** — `test_two_workers_never_claim_the_same_job`; `test_a_job_whose_worker_went_quiet_is_claimed_again_after_its_lease` (**RF2**: claim at t, claim by another worker at t+lease+1 succeeds, the first worker's `report` raises `LostLease`); `test_after_a_restart_running_jobs_are_queued_and_queued_stay_queued` (**RF3**); `test_progress_renews_the_lease`.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** `jobs.py`.
- [ ] **Step 4: Tests PASS; whole suite green.**

### Task 4: Progress lines as events

`transcribe` reports progress as text lines (`Progress = Callable[[str], None]`). Rather than change the engine side, the server reads the lines it already prints; the tests pin the exact strings so a change there fails here.

**Files:**
- Create: `src/sheeets/server/progress.py`
- Test: `tests/test_server_progress.py`

**Interfaces:**
- Produces: `ProgressEvent(stage: str, done: int | None, total: int | None, line: str)`; `class Tracker: def feed(self, line: str) -> ProgressEvent`.
- Line shapes, verbatim from `transcribe.py:1254-1278` and `two_engines.py:165-177`:
  - `first engine: <name>` → stage `"Reading with <name>"`, done/total reset to None
  - `second engine: <name>` → stage `"Checking with <name>"`, reset
  - `reading <n> page(s) with <name>` (optionally followed by `, <k> ways each (…)`) → total = n × k (k = 1 if absent), done = 0
  - `  page <i> read (<label>)` and `  FAILED page <i> (…)` → done += 1
  - anything else → same stage/done/total, `line` updated
  - `done` never exceeds `total`.

- [ ] **Step 1: Write failing tests** — `test_three_readings_of_two_pages_count_to_six`; `test_the_second_engine_starts_its_own_count`; `test_a_failed_page_still_counts_as_done`; `test_an_unknown_line_keeps_the_count`.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** with regexes for the shapes above.
- [ ] **Step 4: Tests PASS; whole suite green.**

### Task 5: Rendering pages for review

**Files:**
- Create: `src/sheeets/server/render.py`
- Test: `tests/test_server_render.py`

**Interfaces:**
- Consumes: `Store` blobs.
- Produces:
  - `scan_pages(path: Path, media_type: str) -> int` (PDF page count via pymupdf; an image is 1).
  - `scan_page_png(path: Path, media_type: str, page: int, width: int = 1600) -> bytes` (1-based page; PDF rendered to that width; an image resized to that width).
  - `score_pages_svg(musicxml: Path, page_width_px: int = 2100, page_height_px: int = 2970) -> list[str]` via the `verovio` Python toolkit, with options `{"pageWidth": …, "pageHeight": …, "svgAdditionalAttribute": ["measure@n"], "adjustPageHeight": False, "breaks": "encoded"}`, so each `<g class="measure">` carries `data-n` = the MusicXML measure number (what `Doubt.number` holds) and the reading's own system breaks are kept.
  - Results are cached as blobs keyed by `(version_id, kind, page, width)` in a `renders` table (add it in this task).
- Validation: `validate_upload(data: bytes) -> str` returns the media type from magic bytes (`%PDF`, PNG signature, `\xff\xd8\xff`, `II*\0`/`MM\0*`) or raises `UnreadableUpload("This file is not a PDF or an image Sheeets can read.")`; a PDF that pymupdf cannot open raises `UnreadableUpload("This PDF is damaged and cannot be opened.")`; more than `max_pages` raises `UnreadableUpload(f"This file has {n} pages; the limit is {max_pages}.")`.

- [ ] **Step 1: Write failing tests** — `test_a_text_file_renamed_pdf_is_refused_with_a_sentence` (**RF1**); `test_an_empty_file_is_refused` (**RF1**); `test_a_damaged_pdf_is_refused` (truncate a PDF made with pymupdf; **RF1**); `test_a_two_page_pdf_renders_each_page_at_the_asked_width` (make the PDF in the test with pymupdf); `test_rendered_measures_carry_their_printed_number` (a two-measure MusicXML built with `tests.test_transcribe.page`, number `"1"` and `"2"`; skip if `verovio` is not installed; assert `data-n="2"` in the SVG).
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Tests PASS; whole suite green.**

### Task 6: The HTTP API

**Files:**
- Create: `src/sheeets/server/app.py`
- Modify: `src/sheeets/cli.py` (`serve` subcommand: `--host 0.0.0.0 --port 8080 --data <dir>`; runs `recover` then uvicorn)
- Test: `tests/test_server_api.py` (FastAPI `TestClient`)

**Interfaces:**
- Consumes: Tasks 1 to 5.
- Produces `create_app(settings: Settings) -> FastAPI` with these routes (JSON unless stated). The OpenAPI document FastAPI generates at `/api/openapi.json` is the published contract; route names and shapes below are fixed, field names beyond them are the builder's.

| method + path | who | does |
|---|---|---|
| `GET /api/health` | anyone | `{"ok": true, "version": __version__, "queued": n, "running": n}` |
| `GET /api/setup` | anyone | `{"needed": bool}` |
| `POST /api/setup` | anyone, only while no account | `{name, password}` → creates account, returns `{token}` for this device |
| `POST /api/sessions` | anyone | `{name, password, label}` → `{token}`; rate limited |
| `GET /api/devices`, `DELETE /api/devices/{id}` | device | list, revoke |
| `POST /api/pieces` | device | multipart `files` (1+, kept in order), optional `title` → validates each (Task 5), stores blobs, creates piece + job → `{piece, job}` |
| `GET /api/pieces`, `GET /api/pieces/{id}` | device | piece with uploads, versions, latest job |
| `GET /api/jobs/{id}` | device | job row |
| `GET /api/jobs/{id}/events` | device | `text/event-stream`; one `progress` event per change (poll the row every 1 s server-side), ends with `done` or `failed` |
| `GET /api/pieces/{id}/scan/{page}.png?width=` | device | Task 5 |
| `GET /api/versions/{id}` | device | provenance, doubts (from the stored `.doubts.json`) each with its review state, page count of the rendering |
| `GET /api/versions/{id}/score/{page}.svg` | device | Task 5 |
| `GET /api/versions/{id}/files/{name}` | device | `score.musicxml`, `doubts.json`, `preview.pdf` as downloads |
| `PUT /api/versions/{id}/doubts/{index}` | device | `{state: "open"|"checked"}` |
| `POST /api/worker/claim` | worker | `{job, piece, uploads: [{position, filename, media_type, url}]}` or `204` |
| `GET /api/worker/uploads/{sha}` | worker | the bytes |
| `POST /api/worker/jobs/{id}/progress` | worker | `ProgressEvent` JSON; `409` on `LostLease` |
| `POST /api/worker/jobs/{id}/result` | worker | multipart `musicxml`, `doubts`, optional `preview`, `provenance` (JSON) → version (parent = piece's current), sets piece's current version if it had none, finishes job |
| `POST /api/worker/jobs/{id}/failure` | worker | `{error}` |

- Static: the built UI from `src/sheeets/server/web/` served at `/` with SPA fallback to `index.html` for non-`/api` paths. If the folder is missing, `/` returns a one-line page saying the web UI has not been built.
- Upload size is enforced while reading the body (`413` with a sentence), not after.
- `sheeets serve add-worker --label fridge` prints a worker token once (signs in the account's worker kind without a password, local access to the data folder only).

- [ ] **Step 1: Write failing tests** — `test_everything_but_health_setup_and_sign_in_needs_a_token`; `test_setup_is_refused_once_an_account_exists`; `test_an_upload_makes_a_piece_and_a_queued_job`; `test_an_unreadable_upload_is_refused_with_its_sentence` (**RF1**); `test_an_upload_over_the_limit_is_refused_while_it_arrives`; `test_a_pdf_and_images_together_are_refused_with_a_sentence` (`"Upload either one PDF or images, not both."`; also more than one PDF); `test_a_revoked_token_gets_401_on_its_next_request` (**RF4**); `test_a_worker_result_becomes_the_pieces_first_version` (post a canned MusicXML + doubts JSON with one `measure: null` doubt; `GET /api/versions/{id}` lists it with `state: "open"` — **RF5** at API level); `test_a_job_reported_by_a_worker_that_lost_its_lease_is_409`.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** `create_app` and the `serve` subcommand.
- [ ] **Step 4: Tests PASS; whole suite green. Manually: `sheeets serve --data <scratch>`; `GET /api/health` answers.**

### Task 7: The worker

**Files:**
- Create: `src/sheeets/server/worker.py`
- Modify: `src/sheeets/cli.py` (`worker` subcommand: `--server URL`, `--token` or `SHEEETS_WORKER_TOKEN`, `--workdir`, `--once`)
- Test: `tests/test_server_worker.py`

**Interfaces:**
- Consumes: the worker routes of Task 6; `two_engines.both_available()`, `two_engines.read_with_two_engines(source, out, workdir, readings=3, jobs=…, preview=True, title=…, progress=…)`, `transcribe.transcribe(…)` as `cli._transcribe` uses them; `progress.Tracker`.
- Produces: `run_once(client: httpx.Client, workdir: Path, read=default_read) -> bool` (True if a job was handled); `serve_forever(client, workdir, idle_seconds=5)`.
  - Several uploads of one piece: images are copied into one folder in upload order (`page001.png`, …) and that folder is the source (transcribe reads a folder of images); one PDF is passed as is; a mix of PDF and images is refused at upload (Task 6 returns `"Upload either one PDF or images, not both."`).
  - Progress lines go through `Tracker` and are posted at most once a second (and always on stage change).
  - Provenance JSON: `{"sheeets": __version__, "engines": result.engine, "readings": 3, "processed_on": socket.gethostname(), "finished": iso8601}`.
  - Any exception from reading → `failure` with the exception's message (first line, at most 300 characters). A `409` on progress stops work on that job without posting a result.
  - `read` is injectable so tests use a fake that writes a canned MusicXML and `.doubts.json`.

- [ ] **Step 1: Write failing tests** (worker against `TestClient(create_app(...))` wrapped as an httpx transport) — `test_a_claimed_job_ends_as_a_version`; `test_an_engine_that_finds_nothing_ends_as_a_failed_job_with_its_reason` (**RF1**); `test_a_worker_that_lost_its_lease_posts_no_result` (**RF2**); `test_images_reach_the_engine_in_upload_order`.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Tests PASS; whole suite green. Manually, on this PC with both engines: `sheeets serve` + `sheeets worker --once` on a fleet percussion page (`tests.md` names it); the version's doubts match what `sheeets transcribe` writes for the same file.**

### Task 8: Web UI shell, setup and sign-in

**Files:**
- Create: `app/` scaffold (Vite + Svelte 5 + TS), `app/src/styles/tokens.css` (verbatim copy from `C:\Users\spill\Code\Design-Principles\tokens.css`, `--accent-h: 330`), `app/src/fonts/Archivo.ttf` + `OFL.txt`, `app/src/lib/api.ts`, `session.ts`, `app/src/components/{Shell,TopBar,Sidebar,BottomBar}.svelte`, `app/src/routes/{Setup,SignIn,Settings}.svelte`
- Test: `app/src/lib/api.test.ts`, `session.test.ts` (vitest)

**Interfaces:**
- Produces: `api.ts` — `class Api { constructor(base: string, token: () => string | null, onSignedOut: (why: string) => void); get<T>(path): Promise<T>; post<T>(path, body | FormData): Promise<T>; put…; del…; events(path, onEvent): () => void }`. Every `401` calls `onSignedOut("You have been signed out. Sign in again.")` before rejecting. Errors carry the server's sentence (`detail`) for display.
- `session.ts` — `loadToken()`, `saveToken(t)`, `clearToken()`; all wrapped in try/catch so a blocked storage still renders (signed out).
- Vite builds into `../src/sheeets/server/web/`; dev server proxies `/api` to `localhost:8080`.
- Shell per §6.2 at web scale: 52 px top bar (22 px accent mark, "Sheeets" 15 px 700), right side the server health in `text-dim` and a sign-out control; 280 px sidebar with nav rows (Upload, Review, Settings) and version in the footer; below 1024 px the §6.3 bottom bar with the same three. Theme follows the system; Settings has the three-state theme control (system / dark / light) per §9 and the device list with revoke.
- Routing: hash-based (`#/upload`, `#/review/<pieceId>`, …) so the same build works from any base path and later inside Tauri.

- [ ] **Step 1: Write failing vitest tests** — `a 401 signs the user out with a sentence` (**RF4**); `a server error shows the server's sentence`; `a blocked storage counts as signed out`.
- [ ] **Step 2: Run `npm test` in `app/`, expect FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: `npm test` PASS; `npm run build` writes `src/sheeets/server/web/index.html`; with `sheeets serve`, first visit shows Setup, then the shell; look at both themes at 1280 px and 800 px wide.**

### Task 9: Upload screen

**Files:**
- Create: `app/src/routes/Upload.svelte`, `app/src/components/JobRow.svelte`, `app/src/lib/progress.ts`
- Test: `app/src/lib/progress.test.ts`

**Interfaces:**
- Consumes: `POST /api/pieces`, `GET /api/pieces`, `GET /api/jobs/{id}/events`.
- Produces: `describe(job): { label: string; fraction: number | null }` in `progress.ts` — `fraction` is `done/total` only when both are known, else `null` (the bar shows an empty track, never an animation); label e.g. `"Reading with copisteria · 4 of 6"`, `"Queued"`, `"Failed: <error>"`, `"Done"`.
- Screen: a dashed drop area (§1: dashed = where something goes) plus "Choose files…"; optional title field; one row per piece with its job (`JobRow`), newest first; a done row links to Review. Copy states "One upload is one piece. A book of several parts is not split yet."

- [ ] **Step 1: Write failing tests** — `an unknown total gives no fraction`; `a failed job shows its reason`; `a queued job that was running before a restart reads as queued` (**RF2/RF3** in the UI's terms: state wins over stale counts).
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Tests PASS; upload a fleet page through the browser with a local worker running and watch it reach Done.**

### Task 10: Review screen

**Files:**
- Create: `app/src/routes/Review.svelte`, `app/src/components/DoubtRow.svelte`, `app/src/lib/doubts.ts`
- Test: `app/src/lib/doubts.test.ts`

**Interfaces:**
- Consumes: `GET /api/versions/{id}`, `/score/{page}.svg`, `/api/pieces/{id}/scan/{page}.png`, `PUT /api/versions/{id}/doubts/{index}`, `/files/{name}`.
- Produces: `doubts.ts` — `target(doubt): { scanPage: number | null; measureNumber: string | null }`; `groupLabel(kind)` in plain words for each kind in `transcribe.py`'s closed list (one sentence each; e.g. `engines-differ` → "The two engines read this bar differently.").
- Layout: wide (≥ 1024 px): scan left, reading right, doubts list as a third column (rows per §7.16, open ones with a `caution` dot, checked with `good`); narrow: segmented control Scan / Reading / Doubts (§7.9). Selecting a doubt shows its scan page and the reading page containing `g.measure[data-n="<number>"]`, outlined (a 2 px `accent` rect drawn over the measure's bounding box — the accent means "the thing in hand"). A doubt without a measure shows the page (or nothing if no page either) and a sentence "This doubt is about the whole page." (**RF5**). "Mark checked" toggles via `PUT`. Downloads: MusicXML, doubts, preview PDF. A piece with open doubts shows "<n> doubts not checked" in the header with a `caution` badge.

- [ ] **Step 1: Write failing tests** — `a doubt with no bar targets its page only` (**RF5**); `a doubt with no page and no bar targets nothing`; `every kind of doubt has a sentence` (list the kinds from `transcribe.py`'s constants in the test).
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Tests PASS; review a real fleet piece in the browser and put the reading beside the scan (CLAUDE.md "Look at the PDF"); note in `tests.md` what the review screen showed for that case.**

### Task 11: Docker image

**Files:**
- Create: `docker/Dockerfile`, `docker/compose.yaml`, `docker/copisteria` (wrapper script, the Linux twin of `copisteria.cmd` + `copisteria-safe.py`), `docker/README.md`

**Interfaces:**
- Image stages: (1) `node:24` builds `app/` → `web/`; (2) `ubuntu:24.04` runtime: Python 3.12 venv with `sheeets[server]`; Audiveris 5.6.2 Linux package from the project's GitHub release (verify the asset name; set `SHEEETS_AUDIVERIS`); `tesseract-ocr` + legacy `eng.traineddata` from `tesseract-ocr/tessdata` into `/opt/tessdata` (`TESSDATA_PREFIX`); `lilypond` (24.04 ships 2.24.3; preview only, record the difference in `docker/README.md`); Copisteria at the pinned commit in `/opt/copisteria/.venv` (CPU torch wheels from the PyTorch CPU index), weights via `hf download kobimusic/copista-28m --include "*.pt"` at build time, checked against sha256 sums recorded in the Dockerfile from the files on this PC; `copisteria` wrapper on PATH.
- One image, two commands: `sheeets serve --data /data` and `sheeets worker --server http://api:8080 --workdir /work`.
- `compose.yaml`: services `api` (volume `sheeets-data:/data`, port `8080` exposed to the proxy network only, healthcheck `GET /api/health`) and `worker` (env `SHEEETS_WORKER_TOKEN`, volume `sheeets-work:/work`, `depends_on: api`). No GPU in M1.
- `sheeets engines` inside the image lists audiveris, copisteria, lilypond, tesseract as available.

- [ ] **Step 1: Write a smoke script** `docker/smoke.sh`: inside the built image, `sheeets engines` shows all four `[yes]`; `python -m pytest -q` passes; `copisteria --help` exits 0.
- [ ] **Step 2: Build the image on `lin-pancake-01`** (no Docker on this PC). Building on the owner's server is an outward-facing action: **ask the owner before the first build**, then build through Portainer.
- [ ] **Step 3: Run `docker/smoke.sh` in the image; expect all checks to pass.**
- [ ] **Step 4: Read one fleet page through the containerised worker and compare its doubts and note count with the same page read on this PC; differences go in `NOTES.md`.**

### Task 12: Deploy behind the owner's proxy

- [ ] **Step 1: Ask the owner** for the public name (e.g. `sheeets.blarrowtv.com`) and confirmation to deploy the stack on `lin-pancake-01` and to add the proxy host and monitor in HomeLab Manager.
- [ ] **Step 2: Deploy** the compose stack through Portainer; create the worker token with `sheeets serve add-worker` inside the `api` container; set it on the worker.
- [ ] **Step 3: Add** the proxy host with SSL and a health monitor on `/api/health` through HomeLab Manager.
- [ ] **Step 4: Verify from outside**: over HTTPS from the tablet on LTE, run setup, upload a page, watch progress, review. Then revoke the tablet's token from the PC and check the tablet lands on sign-in (**RF4** end to end).
- [ ] **Step 5: Update `README.md`** (verified / not verified, honestly), `CLAUDE.md` (server section, test counts), and `NOTES.md` (anything measured, e.g. time per page in the container vs this PC).

### Task 13: A GPU worker on lin-fridge-01, measured

Added at the owner's request after the plan was written. Only Copisteria can use the GPU; Audiveris and tesseract stay on the CPU.

- [ ] **Step 1: Find a PyTorch build that runs on the card**: it turned out to be an RTX 2070 (Turing, compute 7.5; measured 2026-11-10), not the GTX 1080 the plan assumed, so any current CUDA wheel will do. Record the pairing in `docker/README.md`.
- [ ] **Step 2: Build a `worker-gpu` image variant** (same Dockerfile, a build argument choosing the CUDA torch wheels) and a compose service for `lin-fridge-01` with `runtime: nvidia` / the GPU device reservation. **Ask the owner before building or deploying on `lin-fridge-01`.**
- [ ] **Step 3: Check that it reads identically**: the 96 OLiMPiC systems and the 7 quartet pages read on the GPU and on the CPU, compared with `notes.compare` against each other (agreement, not accuracy). Any difference is a finding for `NOTES.md`, and the GPU worker stays off until it is explained.
- [ ] **Step 4: Measure** seconds per page on both workers for the same pages (Copisteria alone, and the whole two-engine job). Write the figures in `NOTES.md`.
- [ ] **Step 5: Decide by the numbers**: if it matches and saves meaningful time, deploy it alongside the CPU worker; otherwise leave it off and tell the owner the figures.
