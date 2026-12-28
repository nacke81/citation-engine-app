# Plan: a NAMED terminal-skipped row prints as skipped (t_782528a0)

Latest lesson read: docs/lessons/2026-12-28-a-skipped-row-must-say-so-in-the-report.md (when code decides not to act, the decision goes in the output; golden test on printed text plus zero-fetch assertion). This card is the same rule applied to the one row #178 left silent.

Problem: `candidates()` drops `Q.SKIPPED` rows, so `--row <skipped-id>` prints no line and the summary says `0 rows read; 0 skipped`.

Change (Nate's decisions 1-5, settled):
1. `candidates(..., with_skipped=False)`: new flag, default off, so every existing caller is unchanged. When on, a row in state skipped whose id is in `only` is returned. An unnamed sweep never returns it.
2. `_recheck_rows` calls with `with_skipped=True`. A result whose `before` is skipped gets `skipped=True` and note `terminal skipped state: not read, nothing written`, then `continue` before any read, write or backoff. The existing report and summary code already prints `skipped` in the verdict column and counts it apart. The stderr hint only fires for WAITING states, so none is printed.

Tests: extend tests/recheck_skipped_visible_test.py (already in CI): section S, named skipped row x dry/--write x with/without --any-state (line, summary, fetch=0, sink=0, queue bytes), plus control: unnamed sweep prints no line. Negative run: the same test against main's recheck.py.
