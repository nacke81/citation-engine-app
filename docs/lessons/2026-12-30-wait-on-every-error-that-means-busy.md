# Wait on every error that means "busy", and never let a test harness crash on a crashed child

On Windows a lock file that another process is deleting is "busy", but `os.open(O_EXCL)` reports it as PermissionError, not FileExistsError. A lock that waits only for FileExistsError turns a one-in-6000 race into a crash.

Rule: when polling for a resource, list every error the platform uses for "someone else has it" and wait on all of them, but only those: other OSErrors stay loud. On timeout, name the last error so the cause is not hidden behind a generic message.

Test side: a harness that parses child output must treat a crashed child as a FAIL line with the stderr tail. An uncaught IndexError on an empty list hid the real fault for a whole review round.
