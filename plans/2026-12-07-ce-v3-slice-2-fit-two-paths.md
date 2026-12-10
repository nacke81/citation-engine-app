# Plan: CE v3 slice 2 fix, route record_existing + merge_create_queue through category fit (t_b8e3f0f1)

Date 2026-12-07. Branch ce-v3/slice-2-category-fit (PR 163), base head f8a5e19. Cites `docs/lessons/2026-12-05-an-unlisted-directory-is-not-a-fit.md` (every writer of a queued row asks fit BEFORE it writes; unknown is not a fit; the business is a required argument; new gates break older tests that queue invented domains: give them fit fixtures, never loosen the gate).

QA t_67de5981 attack 2 FAIL: two row-adding paths skipped fit.
1. `transitions.record_existing`: after the bare-domain check and before proof/lock/read/DB/backup, `FIT.require_fit(domain, client)` -> `TransitionRefused`. NAP proof does not bypass it. Dry run refuses too.
2. `create_discovery.merge_create_queue(queue, decisions, rows, day, *, biz, fit_data=None)`: `biz` required keyword (no default business). Each row is checked with `FIT.fit_verdict(row.get("directory"), biz)`; a no-fit row is not appended (printed). `weekly_merge` passes BIZ_KEY.

Tests (tests/category_fit_test.py, F6): goodfirms refused for SCC on both paths (queue bytes equal, 0 DB calls); controls: in-category SCC Directory works on both, goodfirms for NM works on merge_create_queue. Older tests that use invented domains get CE_DIRECTORY_FIT_EXTRA fixtures. Nothing else in slice 2 changes.
