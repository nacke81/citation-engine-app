# Plan: CE v3 slice 1 QA fix, close D1 + D2 on PR 155 (t_4cf96083)

Date 2026-11-30. Same branch `ce-v3/slice-1-business-is-data`, same PR 155 (label `needs-mike` stays, no merge). Cites:
- `docs/lessons/2026-11-24-a-second-business-must-not-borrow-the-first-ones-proof.md`: a reader or writer of a shared table takes the business as an argument; a guard saying "this proof is complete" must check whose proof it is; a per-business rule is a key in the business's data, not a branch on its id.
- `docs/lessons/2026-11-30-a-business-is-a-row-not-a-branch.md` (slice 1's own lesson): this QA found the same mistake still alive in recheck, mail scan and five other files.

QA round 1 (t_9bfea9a1, head 72d29af): D2 FAIL (a third business is routed as NM), D1 (record_proof has no tenant lock), residual (check_proof takes any proof_nap text).

## Design
1. `businesses.complete_identity(ident)` (idempotent, in place): every business in the registry that has no `ident["BIZ"][code]` gets one derived from its intake file (inline `nap`: name, short, street, city, st, zip, phones, city_aliases, stale_phones, slug) plus the `RX.name`/`RX.street` regexes and `LABEL` the resolvers read. A business that says `nap_from: identity.json` is never overwritten (its entry is the runtime one). `biz_ident(ident, code)` = complete, then return the entry. Intake never needs a hand-made identity entry.
2. New intake key `mail_reader`: `"relay"` (NM: the NM relay file) or absent (listings@ default reader). `recheck.mail_scanner` reads the key; no `biz == NM`.
3. `recheck._bk(row)` returns `{"biz": B.of_row(row)}` for every row (the resolvers' default business was only ever the same value); `queue_biz` returns the default business for an empty queue.
4. `judge`, `run.py:276`, `resolver.py:256`, `sitegate.py:204`, `vault_item.py`, `verify_send.py`, `mail_scan.py`: the business list is `B.codes()`; the vault prefix/org, expected login, browser profile and the relay/relay-window rules come from the row's intake file (new keys `vault_prefix`, `vault_org`, `vault_login`, `browser`, `relay_window`, `phone_call_arm`) not a two-value dict. Defaults of `"SCC"` in signatures become `None` -> the registry default business.
5. D1: `record_proof(row_id, proof, *, client=<required>)`. No default. The row's own business is `B.of_row(row)`; `check_tenant_lock` first (path + id) and a client != row business raises before any read of the DB or write. `db_proof_by_directory` / `mirror_proof_*` lose the default as well.
6. Residual: `check_proof(proof, client)` requires the proof_nap phone to be one of the row's OWN business phones (`B.phones_of(code)`: inline nap or identity entry), refused with no phone source. Applied on the live move in `record_transition`, `record_proof`, `record_existing`. Existing fixtures whose proof phone belonged to no business are corrected.
7. Tests (each RED when its fix is reverted, run and reported):
   - golden 2 extended in `tests/business_data_test.py`: a ZZT row goes through `recheck.recheck` and `recheck.mail_scanner` (read-only fakes, no network) and resolves with ITS identity; the resolver is asked for ZZT's name/city; 0 references to the other two businesses' names in anything handed to a resolver.
   - `tests/biz_branch_grep_test.py`: no quoted business code in `job/*.py` outside `ALLOWED` (exact count per file, each with a reason); control: a planted branch is found.
   - D1 / residual tests in `tests/tenant_proof_test.py`.
8. CI: new tests added to `.github/workflows` list. No migration, no prod write, no Directory contact, no live NM queue write, no review.yaml edit (Nate rewrites it after QA round 2).
