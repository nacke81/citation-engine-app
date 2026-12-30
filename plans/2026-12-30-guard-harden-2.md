# Plan: guard-harden round 2 (t_84aee61a, from QA t_39d70958 on PR 182)

Latest lesson read: docs/lessons/2026-12-30-a-wall-on-one-route-is-not-a-wall-on-every-route.md (a guard needs the same key as the thing it guards; a refusal must leave a trace of WHICH block it was). Applied here: a verify id is a key for ONE Directory, so the solve is bound to that Directory's host; a cap is a ceiling the caller cannot raise; a ruling is keyed by mail id, not only by a date that a stranger's mail can sit under.

Base: main 1f54855. Branch ce-v3/guard-harden-2. Fixtures come from the QA probes (t_39d70958 probes/p1..p4) and REPORT F1 to F7.

Items (Nate's rulings on the card, built as written):
1. F1 capsolver_solve: HARD_MAX_TRIES = 3. `--max-tries` above 3 is refused, exit 3, one JSON line, no solve, before any queue or mail read. Lower values still lower the cap. Case/padding forms share the cap (already true).
2. F7c verify id bound to its Directory: verify_send._agent_run writes line 1 of the prompt file as `CE-DIRECTORY-HOST: <domain>`. capsolver_solve.verify_claimed reads ONLY line 1 of the file and takes `--url` host (urlparse, http/https) equal to or a subdomain of that host. No host line or a mismatch = exit 3, no solve. send_refusal gets a `url` argument; a verify id with no url is refused.
3. F2 prompt-file shape: verify_claimed refuses when the path is not a regular file, is empty, or has an mtime more than 60 s in the future. Age > SWEEP_HARD_CAP_S stays.
4. F3 relay: a `thread get` result with no `messages` list is a SoftError (no heartbeat). An empty list is a real thread.
5. F4 mail_scan.read_relay_messages: `received` parsed as an ISO datetime (strptime of the relay's own stamp, plus fromisoformat); a non-empty value that does not parse = same as empty/absent (dated now: the mail counts as unread, second send refused, --rule lists it). No string compare against the cutoff for garbage.
6. F5 chrome_keepalive.lease_release(path, card=None): when a card is given, deletes only when the file's card matches. Lease.__exit__ passes its card. batch17_test sets CE_BUILD_LEASE to a temp path before importing. A fence test (guard_harden2_test) runs the lease users with a sentinel LEASE_PATH and asserts the default live path is never stat'ed or opened.
7. F6 quote cuts: 11 more patterns in BOTH cutters (ops/nm_listings_relay.py QUOTE_CUTS, job/mail_scan.py _QUOTE_CUTS), tested as equal lists and equal output on the 11 fixtures + the 18 qa2 styles.
8. F7a vendor_reply.unread_directory_mail: ruled = id in directory_mail_ruled_ids only. `directory_mail_ruled_through` no longer rules a mail by date. (Ruling text: an id not in the list blocks even when dated before `through`; an undated mail always needs its id.)
9. docs/mail-paths.md: accepted limits F7b and the helpdesk host without an alias.

Tests: tests/guard_harden2_test.py (new, added to the CI workflow), one block per ruling; existing guard_harden_test verify fixtures get the host line and a url. Mutation: each of fixes 1 to 8 removed in a scratch copy must turn the suite red. Proof: full CI python list, six live files md5+mtime before/after, root-dir mtime across batch17_test.
