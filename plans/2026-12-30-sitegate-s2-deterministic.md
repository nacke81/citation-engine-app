# Plan 2026-12-30: sitegate_test S2 deterministic (t_b56377fa)

Latest lesson read: docs/lessons/2026-12-30-a-wall-on-one-route-is-not-a-wall-on-every-route.md (a test must prove the rule it names, not a side effect of the setup).

Problem: S2 "both reads logged, one of them waited" asserts a fixed `waited_s >= 1.5` with gap 2. The second child reaches `reserve` later under load, so it waits less (seen 1.4). The gap itself held.

Change (tests/sitegate_test.py only; job/sitegate.py untouched):
1. Children also print the wall-clock time just before `reserve` (attempt time) and wait for a shared start instant (argv) so both attempts are near-simultaneous. The start instant is computed after both Popen calls, 3 s ahead; imports happen before it.
2. Keep `reads >= gap apart` as is.
3. Replace the fixed bound: later.attempt + later.waited >= earlier.attempt + gap - 0.15 (0.1 s log rounding + clock slack). Holds for any start offset. Also: if the offset between attempts is under gap - 0.5, the later one must have waited > 0.

Proof: 20 runs under 4 CPU burners, mutation (reserve skips wait) red on both S2 checks, leak_check.

## Round 2 (Nate review of PR 184 head c167ad6)
The round 1 waited check still depended on lock time (red 6 of 6 with the lock held 0.15 s longer, gap check green). Replaced with relations from the later finisher's printed done / waited / ask: a done_l >= att_e + gap - 0.02; b done_l - att_l >= waited_raw - 0.02; c log read 2 waited_s == round(waited_raw, 1) and len(reads) == 2; d offset < 1.0 implies waited_raw > 0. Gap check unchanged. Proof: 12 burners x 20 runs, slow-lock probe 6/6, both mutants red on both S2 checks, leak_check.
