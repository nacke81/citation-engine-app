# Plan: a parked row's recheck date opens a card by itself (t_941fd06c)

Latest lesson read: docs/lessons/2026-12-30-a-guard-that-skips-what-it-cannot-find-is-open.md (an input the reader cannot place is reported, not skipped; a bad date is named, never silently dropped; a test that drives a step must fence every path env var before first import). Applied here: a malformed `recheck_due` counts as due and is named; a missing or unreadable queue is a logged line, never a silent pass; tests fence CE_NM_QUEUE, CE_QUEUE, CE_LOGS.

Base: origin/main c9c4162 (contains the per-route guard, PR 181). No guard file is touched.

Build:
1. `job/due_rows.py`
   - `due_rows(code, queue, today)` pure: (due, undated). Reads the queue dict only. Only `state == needs-human`; `walls.is_stopped` rows in neither list; a date that is not a real `YYYY-MM-DD` is due and flagged `malformed`; due list oldest first (malformed first); WAITING-state rows never listed.
   - `digest_key(code, due)`: `due-rows:<code>:<first 12 hex of sha256 of the sorted "<id>|<recheck_due>" lines>` (Nate's comment on the card wins over the body).
   - `card_argv(...)` and `file_card(...)` copy the postcard pattern: board citations, `--idempotency-key`, list argv, never raises, `CE_NO_CARDS=1` makes no call. Title `<PREFIX><CODE> due rows <today>: <n> parked rows are due for a recheck`. Body: per row id, Directory, due date, reason code, evidence URL, full last history note; then the rules block from `docs/due-rows-card.md`.
   - `step(...)`: per business, config key `due_rows_card` (`assignee`, `title_prefix`); none means no card and one log line. Missing queue file: no card, one log line. Any exception: one log line, returns, never fails the host run. Undated report: printed and written to `<logs>/due-rows-undated.json` when `report=True` (weekly run); no card for it.
2. Config: `due_rows_card` in nm.json (citation-submitter) and scc.json (reviewer seat, prefix `PAUSED (SCC pause): `). `businesses.load_file` unchanged unless it rejects unknown keys.
3. Wiring (no new task, no new cron): `postcard_step.main` calls `due_rows.step(cards=True)` before its own run (non-fatal); `run.py` weekly calls `due_rows.step(cards=True, report=True)` after `postcard_step()` (non-fatal).
4. Docs: `docs/due-rows-card.md`.
5. Tests: `tests/due_rows_test.py` added to CI. Fixture queues, fake runner, config routing, digest-key cases from the card comment, wiring and non-fatal cases. `postcard_step_test.py` fences the queue env vars so its `main` call reads no live queue.

Proof: dry run on copies of the two live queues; two mutants (drop `needs-human` filter, drop date compare); full CI python list; md5 of six live files before and after.

Hard no kept: queue files read only, no Directory traffic, no runtime clone, no live guard or ledger write, no new scheduled task, no merge, one push, no force.

## Round 2 (t_941fd06c, 2026-12-30 evening)

Nate ruling: the SCC pause was lifted, so scc.json routes to citation-submitter with an empty prefix. Kept an optional `initial_status: blocked` switch in due_rows_card (validated; card_argv adds --initial-status blocked; body first line names the business). Tests G1b, G2, G2b, G5, G5b, G6; mutant: drop the flag, G2 goes red.
