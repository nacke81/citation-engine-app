# Plan: CE v3 slice 1 QA fix 2, a business with no `mail_reader` reads no mailbox (t_53e7125a)

Date 2026-11-30. Same branch `ce-v3/slice-1-business-is-data`, same PR 155 (`needs-mike` stays, no merge). Base head d19d3bc. Cites:
- `docs/lessons/2026-11-30-a-business-is-a-row-not-a-branch.md`: a per-business rule is a key in the business's data; a missing key must not become another business's value.
- `docs/lessons/2026-11-24-a-second-business-must-not-borrow-the-first-ones-proof.md`: same shape, one business borrowing another's resource.

QA round 2 (t_7fd93962): a business with no `mail_reader` key reads SCC's `listings@` (`MailScanner`: `reader or read_messages`).

## Design
1. `mail_scan.MAIL_READER_KINDS = {"relay": read_relay_messages, "listings": read_messages}`, resolved at call time by `mail_scan.reader_for(code)` -> a reader or `None`. No key, or an unknown value = `None`.
2. `businesses.MAIL_READERS = ("relay", "listings")`. `config/businesses/scc.json` gets `"mail_reader": "listings"` (what SCC always did, now written down).
3. `MailScanner`: no `or read_messages`. `reader=None` and no injected messages = the scanner reads nothing, logs `mail scan skipped: no mail_reader for <name>`, answers "no mail" with `.error` set (so a report says "mailbox not read", never "no approval mail").
4. `recheck.mail_scanner(biz, ident)` uses `reader_for(biz)`. `mail_scan._main`: `--mailbox listings` needs the default business to have `mail_reader: listings`, `--mailbox nm-relay` needs a business with `relay`; else exit 2 with a stderr reason before any read. `verify_send.messages(tenant)`: same table, no key = `BrowserError`-class refusal (no read).
5. Proof SCC is unchanged: a probe (recorder readers, no network) on d19d3bc vs the new head: same reader, same calls and arguments for `recheck.mail_scanner("SCC")`, `verify_send.messages`, `mail_scan._main --presence` and `--reset-link`.
6. Golden in `tests/business_data_test.py` (G2c): third business with no key -> 0 calls to either reader across recheck scanner, verify_send source and the CLI; SCC and NM still read theirs. Revert (`reader or read_messages` back) -> RED, output kept.
7. Grep `job/` for every other `or <default>` on a per-business resource; list, probe a third business, fix any that do not fail closed.
8. CI list already runs `business_data_test.py`. No migration, no prod write, no mail sent, no live queue row, no review.yaml / STATE.md edit.
