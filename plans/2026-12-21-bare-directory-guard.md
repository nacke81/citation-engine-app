# Plan: a queue row's `directory` must be a bare domain (t_6e5dda96)

Cites lesson `docs/lessons/2026-12-11-a-test-that-makes-temp-dirs-must-own-their-removal.md`: new tests use `tmp_scope`, no prod DB, no live queue read.

## Origin of the bad string
`nm-fix-yahoo` `directory: "yahoo.com (local.yahoo.com)"` is in the very first NM queue file (`queue/nm-fix-queue.json.bak-nm-2026-11-11`): hand-authored by t_0cebbe1b (generated 2026-11-11, source_run `20261018-1100 audit + Edith nm-32-round3`). No generator in code writes it: `buildrows.make_row` takes the domain from ce_directories (DOMAIN_RE guarded), `transitions.create_row` / `record_existing` refuse a non-bare domain, `create_discovery.create_row` takes constants. The gap is that nothing checked a row on load, so it sat 40 days (mail_scan t_5b3b4a3f only learned to ignore it).

## Change
1. `job/buildqueue.py`: `is_bare_directory(s)` (same shape as `directories.DOMAIN_RE`), `require_bare_directory(row)` -> QueueError naming the row id and the value. `parse_rows` calls it for every row (read side, covers every transitions write path, `all_rows`, `load_rows`).
2. Entry points that build a row dict call it before the row joins the queue: `buildrows.make_row`, `create_discovery.merge_create_queue` (rows appended). `transitions.create_row` already refuses; unchanged.
3. `fit.open_off_category` reads through `load_rows`; confirm it goes via `Q.parse_rows` too, else call the check.
4. `directories.ensure_directory` is NOT touched.
5. Tests `tests/bare_directory_test.py` (CI step added): positive (bare, subdomain, hyphen, uppercase-normalised as ensure_directory does), negative (`x (y)`, spaces, scheme, path, trailing dot-less word, empty), read side names the row id, each writer refuses with queue bytes unchanged, ensure_directory still refuses `x (y)` and is unchanged, fixture copies of both live queues' shape pass.

## Data (after PR is reviewable, live)
Backup `queue/nm-fix-queue.json.bak-t_6e5dda96`, set yahoo `directory` only, dry-run fit sweep, mirror through `transitions` sync path, readback.
