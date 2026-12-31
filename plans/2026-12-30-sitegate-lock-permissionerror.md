# Plan 2026-12-30: site guard lock waits through a Windows PermissionError (t_36218202)

Latest lesson read: docs/lessons/2026-12-30-a-timing-check-must-measure-from-the-start-it-had.md (assert only what the test itself observes; a harness must not hide the real fault behind its own crash).

Problem: `_Lock.__enter__` catches only FileExistsError. On Windows `os.open(O_CREAT|O_EXCL)` on a lock file another process is deleting raises PermissionError (delete-pending), so a reader crashes instead of polling (1 in 6000 acquires in the t_b56377fa probe). In S2 a crashed child prints nothing and `sorted(float(o[0]) ...)` raises IndexError.

Change:
1. job/sitegate.py `_Lock.__enter__`: catch `(FileExistsError, PermissionError)`; same 0.05 s poll, same 60 s timeout, same 30 s stale rule (stale check runs only for FileExistsError). Remember the last PermissionError; on timeout raise TimeoutError naming it. No other OSError caught.
2. tests/sitegate_test.py S2: capture stderr and return code per child; a crash or non-4-field output gives FAIL lines for both S2 checks with the stderr tail, never an exception. S2 relations a to d and the gap check unchanged.
3. New unit test: patched `os.open` raises PermissionError twice then succeeds (enters, >= 2 polls); always PermissionError with a small timeout raises TimeoutError naming it.

Proof: lock_race x3, 30 runs under 16 burners, mutant (no PermissionError catch), mutant (child sys.exit(3)), leak_check.
