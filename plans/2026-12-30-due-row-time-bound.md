# Plan: bound the time card_argv takes on huge fields (t_34b2285f, QA t_064f55a5 findings 1 and 2)

Latest lesson read: docs/lessons/2026-12-30-a-timing-check-must-measure-from-the-start-it-had.md. Applied here: the timing test measures the whole build from the first call, with distinct field text per row so no cache or repeat can hide the cost, and the bound is generous (a fixed 5 s against a measured 0.3 s).

Base: origin/main bbc8967.

Finding (profiled with cProfile, 1 row of five 40,000-char fields, 24 s): the shrink loop is not the cost by itself. 99% of the time is `re.sub` on `_EMAIL` inside `_clean`. The pattern `[A-Za-z0-9._%+\-]+@...` restarts at every character of a long run of address characters that has no `@`, so it is quadratic (0.44 s per 40,000 chars). `card_argv` rebuilds the body about 13 times (binary searches), so each field is cleaned about 13 times. Capping first would not remove the quadratic term inside one clean.

Build (job/due_rows.py only):
1. Round 2 (review round 1 found the lookbehind drops the second of two glued addresses, because it reads the original string while re.sub restarts after a match). `_scrub_email` replaces it: walk the '@' positions left to right, back up over local characters but never below the end of the last match, then match the domain at the '@'. Same matches as `_EMAIL.sub`, linear time (each back-scan stops at the previous '@'). `_EMAIL` stays the plain address shape. An exhaustive plus random old-vs-new sweep is in w/sweep.py, 0 diffs.
2. `_clean` drops control characters with `str.translate` over the distinct characters of the string, not one category lookup per character. Same output.
No change to caps, key or output.

Tests (tests/due_rows_harden_test.py):
- H3d huge id in the "More rows" short list is cut to 300 (QA mutant X6).
- T1 8 rows of five 40,000-char distinct fields build in under 5 s, names all 8 rows, fits the cap (T1b).
- T2 the email scrub is linear on 40,000 address characters; T2b it still removes an address, also behind a long run.
- Output equivalence old vs new on 37 cases (live-shaped fixtures, F7 emoji/quote/CJK sets, header 299/300/301/2000, a 40,000 one-row case): argv and key identical (script outside the repo).

Mutants, each shown red: M1 plain re.sub back, M8 scan position not advanced past a match, M3 short-list id uncapped, M6 email scrub removed. Tests T2c and T2d feed glued addresses and are red on db2b885. M5 (per-char loop back) is performance only and survives; that is stated, not hidden.
