# SDD ledger — plan: docs/superpowers/plans/2026-11-10-milestone-1-server-and-ingest.md
Setup: not a git repository (owner commits only on request); no worktree, no commits. Each task's record is its test run.
Pre-flight: T3 consumes ProgressEvent from T4 (report(event)) — ruling: implement progress.py (T4) data class first inside T3 if needed; T3 stores fields stage/done/total/line only.
Pre-flight: T6 consumes validate_upload/render from T5, jobs from T3, auth from T2 — names consistent.
Pre-flight: T7 consumes worker routes of T6 — consistent.
Task 1: complete (tests: pytest → 278 passed in 47.54s)
Task 2: Ruling: require_device/require_worker FastAPI dependencies live in app.py, not auth.py — they need the app's store; auth.py stays framework-free — cost if wrong: a move.
Task 4 before Task 3: Ruling: progress.ProgressEvent is consumed by jobs.report — built first — no cost.
Task 2: complete (tests: pytest → 298 passed in 48.66s)
Task 4: complete (tests: pytest → 298 passed in 48.66s)
Task 3: complete (tests: pytest → 298 passed in 48.66s)
Task 5: complete (tests: test_server_render 7 passed; Ruling: test builds a complete MusicXML — the transcribe test helper has no part-list and Verovio draws nothing from it — no cost)
Task 6: Ruling: worker tokens come from `sheeets add-worker --data DIR --label X`, not `sheeets serve add-worker` — simpler argparse, same effect — cost if wrong: a rename.
Task 6: Ruling: upload limit enforced by Content-Length before parsing plus a running total while reading parts; a chunked body without a length is spooled by Starlette before the total check — the proxy also caps body size — cost if wrong: a large chunked upload fills temp disk before refusal.
Task 6: Ruling: uvicorn trusts X-Forwarded-For from any address (forwarded_allow_ips="*") so the sign-in rate limit keys on the real client behind the proxy; safe only because the container port is reachable from the proxy network alone — cost if wrong: an attacker who can reach the port directly can spoof addresses to dodge the limit.
Task 6: Ruling: Verovio toolkit created without fonts and pointed at its data folder — off the main thread it draws nothing otherwise (measured) — no cost.
Task 6: complete (tests: pytest → 323 passed, 1 warning in 44.91s)
Task 7: complete (tests: test_server_worker 5 passed; manual: real crooked percussion scan through serve + worker --once: 98 measures, engines agree on 67 of 98, same as the CLI reading; 11 min 46 s with the benchmark running alongside)
Task 8: Ruling: dev proxy and API base point at port 8765 locally (8080 inside Docker) — cost: none.
Task 8: Ruling: job progress followed with fetch-read SSE, not EventSource — EventSource cannot send the bearer header — cost: none.
Task 8: complete (vitest api/session; svelte-check 0 errors; build into src/sheeets/server/web; screenshots both themes at 1440, 1200x1920, 800)
Task 9: complete (vitest progress 5 passed; real upload shown progressing "Checking with audiveris · 3 of 3")
Task 10: Ruling: two_engines.compare_engines now numbers its doubts (number_doubts moved into transcribe.py as a helper) — all 31 engine-differ doubts on the real scan had no bar number, so the review screen could not find their bar; also fixes the CLI sidecar — cost if wrong: none found, test_two_engines + test_transcribe green.
Task 10: Ruling: drawing uses Verovio breaks "line" (keep the reading's line breaks, page automatically) not "encoded" — with "encoded" the real scan's bars 87-98 were drawn off the bottom of the one page; render cache keyed by render.LAYOUT so old drawings are not reused — cost: none.
Task 10: Ruling: a doubt with 'resolved' text is badged "Handled" with the text as a tooltip, not "Settled by a vote" — on the real scan resolved held "see the detail", "the number is not used", "listed for reading through", none of them votes — cost: wording only.
Task 10: Ruling: GET /api/pieces/{id} also returns scan_pages so the pager can say "of N" — cost: one PDF open per request.
Task 10: complete (tests: pytest → 330 passed, 1 warning in 42.63s; vitest →       Tests  16 passed (16); real scan reviewed: bar 88 outlined on page 2 of the reading)
Task 11: files written (docker/Dockerfile, compose.yaml, copisteria, copisteria-safe.py, smoke.sh, README.md, .dockerignore); Steps 2-4 (build on lin-pancake-01, smoke, compare) wait for the owner's OK — outward-facing.
Final review: fresh reviewer (opus). 1 Critical, 8 Important, 11 Minor. Re-graded: all Critical/Important stand (C1 reproduced by the reviewer through the proxy path; I1 is an internet-facing takeover; I2-I7 hit the normal case of watching a job finish; I8 is the brief's own scoping rule).
Final: minor (deferred): M1 version insert and job finish are two transactions
Final: minor (deferred): M2 provenance that is valid JSON but not an object gives 500; worker result bodies unbounded
Final: minor (deferred): M3 /api/docs, /api/openapi.json and /api/health counts are public
Final: minor (deferred): M4 no CSP / nosniff / frame-ancestors headers
Final: minor (deferred): M5 chunked uploads spool to disk before the limit
Final: minor (deferred): M6 every scan width 200-3000 is cached separately
Final: minor (deferred): M7 huge images accepted up to Pillow's bomb limit; multi-page TIFF counts as one page
Final: minor (deferred): M8 a revoked worker token prints "server could not be reached" forever
Final: minor (deferred): M9 "Handled" badge on doubts where nothing was handled
Final: minor (deferred): M10 torch and server dependencies not pinned in the image
Final: minor (deferred): M11 progress streams outlive a revoked token
Final: fixed C1 sign-in limit bypass — test_failed_sign_ins_from_many_addresses_are_capped_overall, test_addresses_with_no_recent_failures_are_forgotten, test_only_the_named_proxies_are_trusted_for_the_client_address RED→GREEN (SHEEETS_TRUSTED_PROXIES, '*' refused; overall cap 50/5 min; idle keys pruned)
Final: fixed I1 first visitor owns the server — test_setup_needs_the_code_the_server_printed RED→GREEN (setup code printed by serve)
Final: fixed I2 write lock held across awaits / reads waiting on writers — test_a_read_does_not_wait_for_a_write_in_progress RED→GREEN (deferred reads; uploads and results read fully, then stored in the threadpool; stream polls in a thread)
Final: fixed I3 dead worker's job shown running for ever — test_a_job_whose_lease_ran_out_is_shown_as_queued RED→GREEN (+ API test)
Final: fixed I4 progress stream dies quietly — test_a_quiet_job_stream_sends_keep_alives_so_the_proxy_keeps_it_open and vitest "reconnects when the stream ends before the job does" RED→GREEN
Final: fixed I5 transient errors fail or silently skip the check — test_a_brief_server_error_during_progress_does_not_fail_the_reading, test_losing_the_job_stops_the_reading_even_inside_code_that_catches_errors RED→GREEN (progress best-effort; LostJob is a BaseException)
Final: fixed I6 Review hides warnings and claims a check that did not run — test_a_version_shows_the_readings_warnings_and_what_was_compared and vitest summary(version) x4 RED→GREEN
Final: fixed I7 poison job and silent pages — test_a_job_that_keeps_stopping_its_worker_is_failed_and_the_queue_moves_on, test_a_slow_silent_page_keeps_its_lease, test_a_worker_crash_outside_the_engines_does_not_stop_the_loop RED→GREEN (attempts column + migration; heartbeat thread)
Final: fixed I8 worker routes not scoped to the account — test_a_worker_only_claims_its_own_accounts_jobs, test_a_worker_cannot_fetch_another_accounts_upload RED→GREEN
Final: suite pytest 347/347, vitest 21/21
