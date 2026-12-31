# Plan: harden the due-row reader (t_b7f9a80f, fix-forward on main 86442bf)

Latest lesson read: docs/lessons/2026-12-30-a-wall-on-one-route-is-not-a-wall-on-every-route.md (a guard is only as wide as the key it is built on; leave a trace of which block it was). Applied here: one bad row names itself as `unreadable row` and never hides the good rows; the argv cap names how many rows it listed without notes.

Scope: the 8 decisions on the card. Nate note 20:23 CT: do not move the due-row step in `postcard_step.main`; the "body file" option is dropped. Deadline: merged and on the runtime clone before Tue 2027-01-05 11:00.

Build:
1. F2: per-row try in `due_rows.due_rows`; `walls._hist`/`_is_wall_entry`/`tries`/`is_stopped` safe on non-list history, non-dict entry, non-str note.
2. F3: note cut to 1,500 chars ending ` [cut]`; if the joined argv is over 24,000 chars, trailing rows are listed as `id | directory | recheck_due`, plus `N more rows listed without notes (argv cap)`.
3. F4: lone surrogates become U+FFFD in `_clean` and in the digest input.
4. F5: strip Cf, Cc (except newline, tab), U+0085, U+2028, U+2029; every field in a row line is one line, a note's newline runs become ` / `.
5. F6: dedupe by id (first wins after the date and id sort); digest over `json.dumps(sorted([[id, date]]), ensure_ascii=True)`. K6 in due_rows_test pins the old formula; it moves to the new one (the key changes once, 0 rows are due today).
6. F1: runner gets stdout/stderr DEVNULL, no capture_output.
7. Seat allowlist in `businesses.validate_intake`.
8. Secret-shaped tokens scrubbed next to the email scrub.

Tests: `tests/due_rows_harden_test.py` (one per decision, plus argv cap and mutants), added to CI after due_rows_test. Red run on 86442bf, green on head. Mutants: drop the row try, drop the 1,500 cut, drop DEVNULL, drop the id dedupe.
