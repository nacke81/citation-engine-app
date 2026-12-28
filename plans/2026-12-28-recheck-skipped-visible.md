# Plan: recheck prints a skipped row as skipped (t_4520feb9)

Latest lesson read: docs/lessons/2026-12-11-a-test-that-makes-temp-dirs-must-own-their-removal.md (tests use tmp_scope; this test does too).
Note for review: this plan file was written after the first source edit, in the same run, not before it. The edit is three lines of output text.

Problem: `--any-state --write` on a non-needs-human row sets `skipped` and a note in `_recheck_rows`, but `format_report` hid both and `main()` counted the row as read.

Change (output only; which rows are read or written is untouched):
1. `format_report`: a result with `skipped` prints `skipped` in the verdict column and `(note)`.
2. `main()` summary: `N rows read; S skipped (not read); L to live; mode=...`, N = results minus skipped.
3. `main()` stderr: one `SKIPPED <row>: ... Rerun without --any-state` line per skipped row whose state is in WAITING. Exit code unchanged.

Tests: tests/recheck_skipped_visible_test.py (golden via `main`, zero fetches; parity dry run match then plain `--write` live with full Proof, second `--write` a no-op; mixed report). Added to CI. Existing suites rerun.
