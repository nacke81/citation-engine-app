# Plan 2027-01-01: pin the clock in guard_harden2_test and guard_harden_test (t_2e1f2f99)

Latest lesson read: docs/lessons/2026-12-30-wait-on-every-error-that-means-busy.md (cover every site of the same kind, not only the one seen). Applied here: sweep every test file under a faked clock, not only guard_harden2.
Note: the plan file was written after the first edit, in the same session; the scope did not change between the two.

## Defect
`tests/guard_harden2_test.py` F7a writes relay mail dated 2026-12-05 and `VR.check_send` reads the relay with GUARD_DAYS = 60 from the wall clock. Reproduced: faked 2027-02-15 is 153/156 (3 F7a checks). Faked 2027-01-03 is 156/156, so the reported F7c failure at 01-03 does not reproduce.
The sweep found a second one: `tests/guard_harden_test.py` (also run by guard_harden2 F5 in a child process) holds fixture mail dated 2026-12-01 (m1) and 2026-12-10. It goes red when 2026-12-01T20:27Z + 60 days passes, 2027-01-30 ~20:27Z, before the named 2027-02-03.

## Fix (tests only, no product change)
- Same fixed-clock pattern as tests/vendor_reply_test.py: a `datetime` module stand-in whose now()/today() answer NOW (2026-12-30 12:00Z) installed on `mail_scan` and `vendor_reply`; fixture heartbeats written from NOW.
- `check_send` does read the clock through `MS.read_relay_messages` and `MS.relay_unread_reason`, both of which use the module's `datetime`, so no product seam is needed. GUARD_DAYS, windows, heartbeat limit, gate and send rules are untouched.
- New check F7a clock pin: move the test clock a year forward (heartbeat with it) and the 12-05 mail leaves the window and the block goes; at NOW it blocks.

## Tests
- guard_harden2, guard_harden, vendor_reply, captcha_route: real clock, faked 2027-06-01, faked 2028-01-01.
- Mutant: drop the clock install line in guard_harden2, run faked 2027-06-01: must go red.
- Every tests/*_test.py run real and faked 2027-06-01 (wrapper in scratch, not committed).
