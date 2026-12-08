# Reading campaign, night of 2026-12-08 to 15:00 on 2026-12-09

A plan for about seventeen hours on the reading (ingest): the night and the next working day, with the PC (RTX 3080)
and the test server (pancake's CPU worker, fridge's RTX 2070 worker) both working. Planning only: nothing here has
been run yet.

**The owner's words.** "You'll have the whole night and whole workday to work on improving reading ingest ... plan how
to best spend that time with both the server and local PC with GPU available to improve as much as possible, firstly
based on [the two works of the owner's eight parts], then the 160ish other pieces I imported." And: "the goal is
permanent ingest improvement, not per part fixes"; "fixes that help only one part is fine, as long as you think it will
help other parts in the future". The owner may ask to pause so they can use the PC: local work must stop and resume
cleanly (section 5).

Real titles are not in this file. The owner's eight parts are **X1-X3, XT** (one work: percussion 1-3, timpani) and
**Y1-Y3, YT** (another work), the backup's pieces are `bk-NNN`; the map is in the private
`fleet/reading-campaign-private.md` and `fleet/backup-set.md`. In `NOTES.md` terms: XT = new part A, X2 = new part B,
X3 = new part C, Y3 = new part D, YT = new part E, Y1 = "the first part", Y2 = "the second part", and X1 is the drawn
original of the "scanned part" of rounds 1-5.

Read before starting: `CLAUDE.md`; `NOTES.md`, the six reading rounds of 2026-12-08 and "The owner's backup as a
measuring set" (branch `backup-set`); the private `fleet/owner-parts-findings.md`, `fleet/perc2-findings.md`,
`fleet/backup-set.md`; the `sheet-music` and `homelab` skills.

## 0. Where things stand (21:30, 2026-12-08)

- `apps-merge` is at `d0a6391` (round 6 merged). The server reports `0.6.2`, queue empty; whether its image holds
  round 6 is checked in round 0, not assumed.
- The backup set (`D:\sheeets-work\backup-set\`, branch `backup-set`, not yet merged): 164 pieces, 456 pages; finding
  side 113 pieces (51 drawn, 6 font-drawn, 56 scan), held out 51 (31 / 3 / 17), split by work. Another agent's reading
  (`scripts\chain.ps1`, `chain.pid`) is still running from a code snapshot in `D:\sheeets-work\backup-set-code`:
  finding drawn pieces done up to the long ones (57 of 57 folders begun), then the 15-piece scan sample, then the 34
  held-out drawn pieces. Expect it to finish about 01:00. **It was read with code from before round 6** (`42b41b1`),
  so its baseline does not yet include round 6's barline fix.
- Its first baseline (44 finding pieces, 4,660 measures): 42 % agree with the drawing, 49 % never lined up with it.
  Of the 2,302 not lined up, 1,818 are the multi-bar rest in the drawing's reading (`ruled.py`): end ticks taken for
  barlines (887), the thick bar splitting the staff's rows (542), the rest's digits not learnt (389). Then one-line
  pages (191), counts read but totals unequal (186), outlined music (58), a cue line counted as a line (16). Within
  bars lined up, 356 could not be checked: clef not certain 138, unnamed character 92, others small.
- The owner's parts, round 6's open faults: X2's page 2 has its eight multi-bar rests each read as one bar and no line
  breaks from the first engine (about 30 bars short, every later number wrong); X3 is one bar short between printed
  142 and 149 (every line head after it off by one); XT uses one cross head for half and quarter notes (15 bars not
  held); wavy lines (glissando, an aleatoric box) leave bars unchecked (XT 4 bars, X2 15).
- Engraved sets with keys: `work\dev45-rr5` (45 pieces, tuning) and `work\h4-new3` (38, "unseen" but used as the
  no-worse gate in every round since round 2, so no longer truly unseen). Both on C:.
- PC: C: 46 GB free (the paging file grows into it), D: 415 GB free. GPU idle at 21:30.

## 1. Goal metrics and the protocol per round

### What counts

The product is a better reading of pieces nobody tuned on. Each round is judged on four sets, in this order:

| set | what it measures | measure | role |
|---|---|---|---|
| **backup, finding side, drawn and font-drawn** (57 pieces, 249 pages) | the owner's library, with the PDF's drawing as a per-bar check | measures that **agree** with the drawing; measures **not lined up**; heads in agreeing bars; open doubts by kind; printed line-head numbers that land on a line head of the reading; measures against the last printed bar number | where faults are found and fixes proven |
| **engraved tuning and unseen** (`dev45-rr5`, `h4-new3`), clean, as the server reads (`--alone`) and with both engines | a real answer key, notes and bars | notes right, bars exact, bars better / same / worse (`tools/percussion_compare.py --bars`) | the accuracy gate: the drawing cannot grade itself |
| **the owner's eight parts**, read as the worker reads | the two works first asked for | the counts above, plus the proofread fault lists (private) bar by bar | phase 1's target |
| **backup scans** (finding sample of 15, then all 56) | robustness only: no key | crashes, pages failed, `missing-bars` / `bar-count` doubts, open doubts a page (`backup_set.py robust`) | must not get worse |

**The drawing grades its own pupil.** The bars `drawn_whole` writes are written to agree with the drawing, and a fix in
`ruled.py` or `confirm.py` changes the scorer as well as the reader. So "agrees" rising is not by itself accuracy. Three
guards: (1) every round also scores its readings with a **frozen scorer**, a snapshot of the code at round 0
(`D:\sheeets-work\campaign\scorer-r0\`), on the measures both scorers line up; (2) the engraved sets, which have a true
key, are the gate for "no bar worse"; (3) every round **looks at** ten changed bars from at least three pieces, the
printed bar cropped from the PDF beside the reading drawn with Verovio (the proofread method of round 1). A round that
cannot show its gain by (1) or (2) or the looking does not claim it.

### No bar worse

A round merges only if all of these hold:

1. Engraved tuning and unseen, both modes: **0 bars worse**. One worse bar is explained in `NOTES.md` and shown to be a
   fault in the key, or the round is changed until it is gone.
2. Backup finding: **no measure that agreed before now differs**, under the frozen scorer and under the new one; no
   piece's measure count moves away from its printed last bar; no new reading crash.
3. Owner's parts: no bar the proofread lists as right changes; line heads at their printed number not fewer on any part.
4. Scans: no more crashes or failed pages; `missing-bars` + `bar-count` not up by more than 2 over the 15.
5. No sidecar of the run contains `Errno` or a `STARVED` marker (section 6). A run that does is run again, not judged.
6. Unit tests all pass (`PYTHONPATH=<worktree>/src`, `pytest -n 12`), and a new rule has a test named as a sentence
   with the measurement in its docstring.

**Generality.** A fix is for a class: it must change bars in at least two works, or the round says in `NOTES.md` why it
expects the class elsewhere (a notation program's habit, a common sign). Never a threshold tuned to make one part come
out.

### Held-out sets stay unseen

- **Backup held-out** (51 pieces, 30 works): split in round 0, by work and stratified by class, into **half A** (15
  works) and **half B** (15 works), seed fixed and written into `manifest.json` (`held_out_half`). Only `score` totals
  are ever printed for them; no doubt, bar or picture of a held-out piece is opened, by any agent. Half A is spent
  **once**, at checkpoint A (07:30, after phase 1). Half B is spent **once**, in phase 3. A rule changed after its half
  was looked at is not measured on that half again.
- **Engraved `h4-new3`** stays the per-round "unseen" gate (it guards against harm, not to claim gain). For a true
  final figure, round 0 picks a **fresh-final** set of about 30 PDMX pieces none of the earlier sets used
  (`tools/percussion_pick.py`, a new seed, excluding every name in `dev45-rr5`, `h4-new3` and
  `fleet/datasets/pdmx/picked`), engraves it and reads it into a cache overnight, and **nobody scores it until phase
  3**.
- Server readings of held-out pieces (section 3) are totals only, like the local ones.

### A round, step by step

1. **Triage** (read-only helper, can run while the previous round is measured): from the latest finding scores, the
   pieces and pages of the class, with the `confirm` reasons and the drawing's own counts. Choose evidence from at least
   two works.
2. **Fix** in the round's worktree, one class only. Unit tests.
3. **Measure** from a snapshot of the round's code (`git archive` to `D:\sheeets-work\snap\<sha>\`, `src` and `tools`
   together: a measuring script that imports `tools/roundtrip.py` runs the `src` beside it). The "before" is the
   previous round's "after" (rounds 4-6 each found the new "before" equal to the old "after" bar for bar); round 0
   makes the first one.
4. **Look** at ten changed bars beside the original.
5. **Gates** above; then `NOTES.md` section (the round's measurement, what was rejected), merge, tests on the merge.
6. Update the `sheet-music` skill if the round taught something for other projects, and the private findings files.

## 2. Phases and time boxes

Times are wall clock. A round that has not passed its gates by the end of its box is parked on its branch with a
note, and the next round starts; nothing half-measured merges.

| when | what |
|---|---|
| 21:45-23:15 | **Round 0**: tools, baselines, server check (below) |
| 23:15 | server night pass starts (section 3) |
| 23:15-02:15 | **Round 7**: the multi-bar rest in the drawing's reading |
| about 01:00 | the backup-set chain ends; local GPU queue starts (section 3) |
| 02:15-05:00 | **Round 8**: line breaks from the drawing; bars run together on a page with none |
| 05:00-07:30 | **Round 9**: characters with no single name (one head for two values; wavy lines) |
| 07:30-08:30 | **Checkpoint A**: held-out half A totals; release; server day mode; the owner's eight parts read again on the server |
| 08:30-10:30 | **Round 10**: phase 2, top class by measured gain |
| 10:30-12:00 | **Round 11**: phase 2, second class (hard stop 12:00) |
| 12:00-13:00 | **Phase 3**: final measurements (held-out half B, fresh-final engraved, owner's parts both ways) |
| 13:00-13:30 | final release |
| 13:30-15:00 | server: changed pieces read again; server against local; `NOTES.md`, skills, report |

### Round 0 (21:45-23:15): tools and baselines

Code (branch `campaign-tools` from `apps-merge`, merging `backup-set` first; the running chain uses its own snapshot,
so merging does not disturb it):

- `backup_set.py read --into <dir>`: readings to `read-<tag>\` instead of `read\`, so the baseline is never overwritten;
  `score --read <dir>` and `--scorer <snapshot>` (the frozen scorer); `compare <before> <after>`: per measure, agree /
  differs / unchecked / not lined up before and after, listing every measure that agreed and no longer does; it also
  counts printed line heads on reading line heads, and measures against the last printed bar number, if `score` does
  not already.
- `read` gets a pause check (a `PAUSE` file, section 5), records each in-flight piece in `campaign\inflight.json`, and
  sets `TMP`/`TEMP` to `D:\sheeets-scratch\tmp`. Its disk gate goes from `--disk 0.2` to `--disk 8` (GB free on C:).
- `read-one --name <file name>` so the eight owner parts can be read with their file name as `name`, as the worker
  does. The eight become a small set of their own, `D:\sheeets-work\owner-set\` (ids `op-1` to `op-8`, map private),
  read and scored with the same tool.
- `tools/campaign.py pause|resume|status` and `D:\sheeets-work\campaign\PAUSE.cmd` / `RESUME.cmd` (section 5).
- `tools/campaign_server.py` (section 3), dry-run only in round 0: lists the imported pieces and what it would do.
- `held_out_half` A/B written into the manifest (seed 20261209).

Baselines:

- Snapshot `apps-merge` HEAD to `D:\sheeets-work\campaign\scorer-r0\` (the frozen scorer) and `snap\<sha>`.
- Re-read the finding drawn pieces the chain has finished **from cache** with HEAD into `read-r0\` (CPU only: the
  engines' pages are cached; measure how long a cached re-read takes a page, which sets every round's measuring time).
  Score. This is the true "before" of round 7, with round 6 in it, and it re-ranks the classes.
- Engraved: copy `dev45-rr5` and `h4-new3` to `D:\sheeets-work\eng\r0\` (keeps C: free); run the four runs (two sets x
  `--alone` / `--two`) in four processes each, and check they equal round 6's "after" (17,765 / 17,799 of 18,576;
  16,374 / 16,414 of 17,067). Equal means the copies and the snapshot are right.
- The owner's eight from their PDFs as the worker reads (one engine), into `owner-set\read-r0\`.
- Server: `GET /api/health` (queue empty?), and `grep` the container's `/src/src/sheeets/ruled.py` for round 6's change.
  If round 6 is not deployed, release `0.6.3-beta.N` (N the next after the last uploaded; the release log or the
  server's beta list says) before the night pass. The release also offers a beta APK to the owner's tablet: no more
  than three releases in the campaign.
- Fresh-final engraved set picked and engraved; its readings queued for the GPU after the chain (section 3).

## 3. What runs where

| machine | does | how many at once | when |
|---|---|---|---|
| **PC, GPU (3080)** | Copisteria readings of pages not yet cached: the backup pieces the chain does not read (41 finding scans outside the sample, 17 held-out scans, XT), the fresh-final engraved set, any page a fix makes read differently | 1-2 pieces (two at once was slower than one: the processor, not the card, is the limit) | after the chain ends, about 01:00; never alongside the chain's own reading beyond one |
| **PC, CPU** | cached re-reads of the backup and owner sets per round; the engraved reruns; scoring; Audiveris for both-engine runs (cached on the engraved sets) | **8 reading processes in all**, GPU readings included; Audiveris (both-engine owner parts) at most 4 alongside | all night and day, paused on request |
| **server** (pancake CPU + fridge GPU workers) | full readings of the owner's imported pieces through the deployed code: the real path end to end (upload, queue, worker, sidecar, viewer) | **2 campaign jobs** at night (one per worker), **1** in the day (a worker always free for the owner); never while a job the campaign did not make is queued | night pass 23:15-07:30; day mode until 15:00 |

Commit memory, not cores, is what has failed (section 6): `backup_set.py read` already waits for 12 GB of commit before
each piece; every campaign reading goes through it.

### The server pass

`tools/campaign_server.py`, run on the PC, with the device token from `~/.secrets/sheeets.env` (never printed):

1. **Before any reading, for every imported piece: keep it opening on the original.** `GET /api/viewer-settings`,
   take the piece's own settings, add `"surface": "scan"`, `PUT /api/viewer-settings/piece/<id>` with **the whole
   merged set** (a PUT replaces the level; sending only `surface` would drop anything else set for that piece). The old
   settings are written to `D:\sheeets-work\server\settings-before.json` first, so it can be undone. This changes the
   owner's data and is done on purpose, as asked.
2. Skip any piece whose current version has `provenance.edited` or answered doubts (the owner's work stays current);
   list them for the report.
3. Queue `POST /api/pieces/<id>/rescan` with `{}` (one engine, as the owner's own uploads are read) at the depth
   above. Order: finding drawn pieces first (they are scored), then the X/Y parts' imported copies, then scans, then
   held-out last. A sample of 12 pieces (6 drawn, 6 scans, all finding) also gets `{"thorough": true}` once, at night
   only (about 40 minutes each on pancake).
4. For each job: record worker, time and version; fetch the MusicXML and sidecar to
   `D:\sheeets-work\server\<pass>\<piece>\`. Score them with the frozen scorer (drawn ones) or `robust` (scans).
5. Stop on `D:\sheeets-work\campaign\PAUSE-SERVER`, at the end of the window, if `/api/health` shows a job the campaign
   did not make, or after three failed jobs in a row (then look at the worker's log).
6. **Before each release**: stop queuing and wait for `"running": 0`, so no job is cut off when the workers restart.

The first five pieces set the projection. If the pass will not end by 07:30, the rest moves to the day at depth 1, in
the same order.

**Server against local.** The night pass reads with the deployed code (round 0's); the local `read-r0` is the same
code. Compare them per piece: differences come from the path (worker, `name`, environment) or the device (3080 / 2070
in float32 / pancake's CPU; float32 on a GPU changed 3-4 notes of 6,938 before). A piece differing in more than 2 % of
its measures is looked into as a path fault. Never mix devices inside one before/after comparison.

**After the final release**, only the pieces whose local reading changed between `read-r0` and the final run are read
again on the server (the rest would come out the same), plus the owner's eight uploaded parts (step 2's check first).

## 4. How agents are used

- **One fix round at a time on the reading code.** Rounds 7-9 all touch `ruled.py`, `confirm.py`, `drawn_bars.py`,
  `drawn_whole.py`: two at once would conflict and each would measure the other's bars. Each round is one implementer
  (the main session or one subagent) in its own worktree (`git worktree add .claude/worktrees/round-N -b round-N
  apps-merge`).
- **Parallel helpers only for reading and scoring**, never editing `src/`: one runs the measurements of the round just
  fixed (from its snapshot), one triages the next class from the scores (read-only). A helper is given the exact
  commands and the gates, and returns figures, not judgements.
- **Merge gate**: unit tests on the branch, measurement gates (section 1), `NOTES.md` section written, then `git merge
  --no-ff round-N` into `apps-merge`, tests again on the merge. Check `git log apps-merge` first: other sessions merge
  into it too.
- **Release gate**: checkpoint A and the final only (round 0's only if round 6 is not deployed). `python
  tools/release.py --beta 0.6.3-beta.N`, after the server queue drains. After a release, read one piece on the server
  and look for "was not read again" (both detectors in the image, `CLAUDE.md`).
- Never push. No bare `git stash`. Commit messages end with the session's two attribution lines.
- No helper opens a held-out piece's bars, doubts or pages.

## 5. Pause and resume

The owner may need the PC at any time. **Double-click `D:\sheeets-work\campaign\PAUSE.cmd`** (or `python -I
tools/campaign.py pause`):

1. Writes `D:\sheeets-work\campaign\PAUSE`; every `read` loop checks it before the next piece.
2. Stops every local reading now: the process trees of the pids in `campaign\pids\` and of any `python`, `java`,
   `copisteria*` or `tesseract` whose command line names `D:\sheeets-work` (the backup-set chain's too, if it is still
   running: `chain.pid`).
3. For each piece in `inflight.json`: deletes its outputs in the read folder **and its work folder**, so a page cache
   cut off mid-write is never reused (round 5 had a cached reading cut short). Only that piece is read again.
4. Prints what was stopped, commit free and disk free. The server feeder keeps running (it uses no PC resources worth
   having); `PAUSE-SERVER` stops it separately.

`RESUME.cmd` (or `campaign.py resume`) deletes `PAUSE` and restarts the same commands from `campaign\queue.json`; every
finished piece is skipped (its `reading.time.json` exists) and every cached page reused (`--reuse`). The backup-set
chain resumes with `scripts\chain.ps1`, which skips what it has.

`campaign.py status`, after every run and on a timer through the night (Monitor with an until-loop):

- free commit (`GlobalMemoryStatusEx`), C: and D: free, `C:\pagefile.sys` size;
- orphans: `python` with `multiprocessing.spawn` whose parent is gone, `java` with no live parent, `tesseract` at 0 %
  CPU for over 10 minutes (it cannot be killed, only a reboot frees it: stop the readings before memory runs out);
- new `hs_err_pid*.log` files (Java out of memory) anywhere under the checkout or `D:\sheeets-work`;
- GPU memory (`nvidia-smi`);
- any sidecar of the run with `Errno` in its warnings, or a log with a `STARVED` marker;
- a reading whose log has not grown in 20 minutes.

## 6. Risks and how to see them

| risk | seen by | done |
|---|---|---|
| commit memory used up (about 30 readings today; Copisteria then fails with "paging file too small" or CUDA out of memory with the card free) | `status`: commit under 12 GB; `STARVED` in logs | cap of 8 readings; `read` waits for 12 GB; a starved run is thrown away and repeated |
| C: fills (the paging file grows there); `tesseract` then hangs at 0 % and readings write `[Errno 28]` | C: free under 8 GB; `Errno` in sidecars | caches, copies and `TMP` on D:; disk gate 8 GB; the engraved caches copied off C: |
| Audiveris failing under memory pressure ("audiveris wrote nothing" on different pages each run) | `hs_err` files; the per-page warnings | both-engine runs at most 4 at once and never during a GPU reading burst; compare only runs where no page failed |
| orphan workers from a killed run (96 found once, 51 GB) | `status` | after every killed run; stop only processes this campaign started |
| server load while the owner uses it | `/api/health` queue; jobs the campaign did not make | depth 2 at night, 1 by day, stop when the owner's job appears |
| a release cutting off a job | `"running"` in health | drain first |
| GPU float differences (3080, 2070, pancake CPU) | server against local per piece | never compare across devices inside a before/after; flag over 2 % |
| the scorer moving with the fix | frozen scorer disagrees with the new one | both reported; the engraved key decides |
| tuning to the finding set | held-out half A at checkpoint, half B at the end, fresh-final engraved | each spent once |
| the backup-set chain still running when the campaign wants the GPU or a work folder | `chain.pid` alive | campaign reads go to `read-<tag>\`; no piece the chain has not finished is re-read; GPU queue waits for the chain |
| the owner's edits or answers on a reading lost by a rescan | `provenance.edited`, answered doubts | skipped and listed |
| a round overrunning | the time box | park the branch, note it, start the next |

## 7. The first three rounds

### Round 7 (23:15-02:15): the multi-bar rest in the drawing's reading

**Class.** On a drawn page a staff carrying a multi-bar rest is lost to the drawing, so nothing on its line is lined up:
(a) the rest's end ticks (an upright as tall as the staff, thinner than a barline) kept as the "thin" uprights and then
dropped for standing at the rest's ends, leaving no barline (`ruled.barlines`); (b) a thick bar a little off the middle
line splitting that line into two rows, so no five rows are evenly spaced and the staff becomes five one-line staves
(`ruled.staves`, rows joined only within 0.15 pt); (c) the rest's number in a font whose digits the drawing has not
learnt (`ruled.digits`), so `Bar.count` is None. Round 6 fixed one cause of (a) (other staves' barlines counted as
stems); round 0's re-score says how much of (a) is left.

**Evidence.** Backup finding: (a) bk-021 p1, bk-043, bk-061 p1-2, bk-002, bk-060, bk-101, bk-104 p2; (b) bk-011, bk-001,
bk-003, bk-058, bk-064, bk-065, bk-152; (c) bk-023 (no digits at all, the Sibelius font the X parts use), bk-039,
bk-082, bk-088 p3, bk-089-093. Owner's parts X2, XT, X3 (pages of rests); Y3, YT as the "must not change" side.
Digits can be learnt from what the page itself draws with known values: time signatures, printed bar numbers at line
heads, the count over a rest whose bar span is known.

**Success.** On the finding drawn pieces, measures not lined up fall by at least 600 from round 0's figure (about a
third of what classes 1-3 held before round 6); measures agreeing rise; no measure agree -> differs under either
scorer; printed line heads on reading line heads up on X2 and X3 and on at least four backup pieces of three works;
engraved 0 bars worse in all four runs; ten newly lined-up bars looked at and right.

### Round 8 (02:15-05:00): line breaks from the drawing where the first engine wrote none

**Class.** A page where Copisteria wrote no system breaks (`mark_systems` writes them only where its barline count
equals its measures) cannot be lined up with the drawing at all (`confirm._given`), even when the drawing reads the
page whole after round 7; a multi-bar rest read as one bar then stays one bar. X2 page 2: eight rests (3, 5, 2, 9, 2,
8, 7, 2) each one bar, the file two bars short of its own detections, about 30 bars missing and every number after 68
wrong. Also X3's one bar short between 142 and 149, which the triage must first place (a dropped bar at a line end, or
a merge).

**Fix direction.** Where the drawing's lines are certain (bar numbers at line heads in a run, barlines found, counts
read), take the line breaks from the drawing for a page the first engine wrote none on, then let the existing cuts
(`drawn_bars`) split each one-bar rest by the drawing's count; or rewrite a run of rest bars between two matched bars
from the drawing. Write in only what the page prints; a bar put in is a resolved doubt as now.

**Evidence.** X2 page 2 and X3; on the backup, every page whose file has no breaks (round 0 counts them: pages with
`missing-bars` or `bar-count` doubts and no break in the file), at least two works besides X.

**Success.** X2's line heads 79-160 at their printed numbers and its measures within 2 of the printed count; X3's heads
after 149 right or the missing bar named by a doubt at its place; backup `bar-count` + `missing-bars` doubts down on at
least three pieces of two works with no piece's measure count further from its printed last bar; the usual gates.

### Round 9 (05:00-07:30): characters with no single name

**Class.** A character the drawing cannot name stops its bar, and `confirm.read_bar` then treats the clef as unknown for
the rest of the line (bk-089: 20 bars of "clef not certain" after 3 unnamed characters). Two kinds: (a) one glyph for
two values: the Sibelius font's x head for half and quarter notes (XT: called half 38 times, quarter 17, eighth 16, so
no name; 15 bars), where `confirm.lay` should try the head at each value it is boxed as and keep the bar only where
exactly one way fills the metre; (b) signs with no musical value (a glissando's wavy line, an aleatoric box's line:
X2 15 bars, XT 4) that should be named as lines and set aside, and an unnamed character that is not at a clef's place
should stop only its own bar.

**Evidence.** XT and X2; backup "a character that has no name" (92 bars) and "the clef is not certain" (138) on the
finding side, the pieces listed by the triage; any other piece using the same font (bk-023 by round 7's evidence).

**Success.** XT's 15 bars held against the drawing and each either agreeing or with its doubt; on the backup, "clef not
certain" + "unnamed" bars down by at least a third, none of the bars freed differing where it agreed under the frozen
scorer; engraved 0 worse (LilyPond's and MuseScore's pages name every head, so no change is expected there: any change
is looked at).

### Phase 2 candidates, after round 9 (re-ranked by the scores of the time)

Ranked by measures at stake on the first baseline; round 0 and each round's scores re-rank them:

1. A page of one-line staves only: no staff found (`ruled.staves` adds one-line staves only beside a five-line one):
   191 measures, 4 pieces (bk-062, bk-119, bk-152 p2, bk-154).
2. Counts read, totals unequal: 186 measures, 7 pieces (bk-019, bk-032, bk-054, bk-056).
3. The scans' robustness faults, from `robust` over all 56 finding scans (read on the GPU overnight): ranked once read.
4. "Ped." taken for an 8vb line (`confirm._ottava`; 24 bars on bk-030, and the sign is common in mallet parts).
5. Differs: a hidden rest in voice 1 where the page draws one (bk-019 bars 55-63), heads lost (bk-060, bk-103).
6. An accidental under a percussion clef, a key signature not certain (24 and 21 bars).
7. A short cue or ossia staff counted as a line (16 measures, 2 pieces).
8. Music drawn as outlines with no characters (bk-040, 58 measures): needs outline matching; last.

### Phase 3 (12:00-15:00)

Final figures with the merged code against `read-r0`: finding side, held-out half B (spent here), half A again (totals,
for the record), fresh-final engraved (spent here), the owner's eight both ways (both engines at low load, Audiveris
alone), the 56 finding scans and the 17 held-out scans (`robust`). One `NOTES.md` section for the campaign with
before / after per set and what was rejected. Final release; the server reads the changed pieces again and the owner's
eight uploaded parts; server against local. The report says what got better on the owner's own parts and library, what
did not, and which pieces the owner should look at first.
