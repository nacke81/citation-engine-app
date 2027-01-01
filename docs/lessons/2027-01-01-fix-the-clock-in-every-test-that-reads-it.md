# Fix the clock in every test that reads it, not the one that went red

What happened: PR 192 pinned the clock in vendor_reply_test. The same class was still live in guard_harden2_test (F7a, red from 2027-02-03) and in guard_harden_test (red from 2027-01-30, earlier than the date anyone had named). Both hold 2026 fixture mail and read it through a wall-clock window.

Rule: a test that writes dated fixtures and reads them through a day window runs on a fixed NOW (a `datetime` stand-in on the module that reads the clock, heartbeats written from NOW). Do not fix the one file that went red: run the whole tests/ directory with the wall clock faked months ahead and list every red.

How to test it: a wrapper that swaps datetime.datetime and datetime.date in the datetime module, then runpy the test. Run each file real and faked 2027-06-01. Mutant: remove the clock install and the test must go red when faked. Subprocess children do not see the fake, so a test that runs another test as a child needs that child pinned itself.
