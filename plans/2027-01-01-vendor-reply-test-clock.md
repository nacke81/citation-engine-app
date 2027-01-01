# Plan 2027-01-01: pin the clock in vendor_reply_test (t_9987aac9)

Latest lesson read: docs/lessons/2026-12-30-wait-on-every-error-that-means-busy.md (a fix must cover every error path of the same kind, not the one seen; here, every wall-clock read on the relay read path, not only the one seen).

## Defect
`recheck --today D` pins the day stamp, but `MailScanner.messages()` calls the relay reader with no `now`, so `read_relay_messages` cuts its 30 day window from the real clock. Fixture mail dated 2026-12-01 fell out of the window on 2027-01-01.

## Fix (product seam, no rule change)
- `MailScanner(now=None)`: when set and the reader is the relay reader, call `reader(now=self.now)`. Windows, heartbeat limit (15 min), vendor-reply gate and send rules are untouched.
- `recheck()`: when `today` is given and the scanner has no `now`, set it to the end of that UTC day. The heartbeat test (`relay_unread_reason`) stays on the real clock: it answers "is the relay cron alive", and the test writes its heartbeat from the real clock.

## Tests
- Existing `tests/vendor_reply_test.py` green on the real clock and with the date faked to 2027-06-01.
- New check (in that file): a recheck with `--today 2026-12-29` reads 2026-12-01 mail, and the same run with the scanner's `now` moved a year forward fails the read (proves the seam is what rules).
- `guard_harden2_test` green.
