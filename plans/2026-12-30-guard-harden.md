# Plan: harden the follow-up send guard (t_b0067fd2)

Latest lesson read: docs/lessons/2026-12-29-an-answer-nobody-reads-is-a-second-request.md (a "no mail found" is a fact only if the read succeeded; guard every path that sends; fixtures come from real data). Applied here: a soft gog error is not a read (no heartbeat), an undated relay line is not invisible, an unknown row id is not "no send on record", and the fixtures are the QA probe styles and the real empty gog shape.

Base: main 275ce1c (PR 180 merged). Branch ce-v3/guard-harden. Not touched: job/sitegate.py, tests/sitegate_test.py (card t_1e47883f).

Items (the reviewer rulings on the card thread included):
1. capsolver_solve.py: strip+lowercase the id. Two namespaces, each fails closed. (a) queue row: found -> guard as today, canonical id logged; not found or no queue file -> exit 3, one JSON line, no runner, no log line, `nearest row id: <id>` via difflib. (b) `verify-<uuid>` (anchored 8-4-4-4-12 hex): accepted only if verify-prompts/verify-agent-<uuid>.txt exists under sitegate.logs_dir() and its mtime is within verify_bridge.SWEEP_HARD_CAP_S; path built from the matched uuid only; no reply guard, no mail read. captcha_route.py hint says a real queue row id. pagekit_v3_test W1-W3 get a fixture queue.
2. nm_listings_relay: no heartbeat on a soft error (`error` key, or no `threads` list); the real empty shape {"nextPageToken": "", "threads": []} still writes it. Guard: an empty/absent `received` counts as mail dated now (read_relay_messages + find_vendor_replies/rule compare). Relay script not installed; paths and sha1 in the handoff.
3. vendor_reply: at a second send only, mail from the Directory's own host (domain, subdomain, alias), after the last send, class not approval/verify/reset/receipt and not already a vendor-reply the existing path covers, refuses with `UNREAD DIRECTORY MAIL (n), needs a look` + date + scrubbed subject. `--rule` stores `directory_mail_ruled_through` (new key in VENDOR_REPLY_KEYS) and prints the mails it clears. No vendor_reply written, no card. docs/mail-paths.md known limit (zendesk host).
4. Six new quote cuts in both cutters; one test over all 18 QA styles on both excerpt_of functions.
5. Strip C0/C1/bidi in quoted(), refusal text, card title.
6. Test fences: CE_BUILD_LEASE temp in vendor_reply_test; build_runner.main releases the lease when connect() raises (+test); recheck_skipped_visible_test sets CE_SITE_GUARD/CE_LOGS/CE_SITE_GAP temp. md5 proof on six live files around one full CI run.

Proof: full CI python list; mutation runs for items 1, 2, 3 and the two verify checks; CI green on the pushed head.
