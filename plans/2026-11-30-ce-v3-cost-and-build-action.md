# Plan: CE v3 unknown cost is not free + NM create rows route as creates (t_c2310ea2)

Date 2026-11-30. Cites `docs/lessons/2026-11-24-a-second-business-must-not-borrow-the-first-ones-proof.md`: a rule that differs per business goes in the row's own data, never in a branch on the business id, and the count that matters is checked by a read-only query on the real table after a write.

## Facts read before any edit
- `job/buildrows.py` `make_row` labels every Directory `free` unless the Catalog says `paid`. `job/buildqueue.py` `submit_row` fence is `str(cost).startswith("free")`, so it reads the label the builder just wrote. Circular.
- `transitions.create_row` also hard-codes `cost: free`.
- NM create rows live in `fix_queue` with `kind: create`. `transitions._kind_of` ignores the row's own `kind` and answers from the list name, so `record_proof` / the status upsert write `queue_kind=fix` and `proof.build_action(kind)` returns `fix`.
- Ledger read-only GET today: NM manta.com, cylex.us, goodfirms.co carry `queue_kind=fix`, `build_action=fix`. The SCC create rows carry `queue_kind=create`, `build_action=new`.
- DB constraint `ce_directory_status.build_action in (new, claim, fix, existing)`; `queue_kind in (fix, create)`. The literal value `create` is NOT legal for `build_action`. The create path's value is `new`. Decision: ledger backfill writes `queue_kind=create` and `build_action=new` (the same pair the SCC create rows carry). Nate to confirm in the handoff.
- The NM row-test name grep (the card's two names, spelled from pieces here so this file is not counted) totals 15 in 5 files; must not grow. The test counts it over every tracked file.

## Changes
1. `buildqueue.cost_label(value)`: `free` only for the string `free` (trim, case-insensitive), `paid` for `paid`, else `unknown`. One helper, no business argument.
2. `buildrows.make_row` and `decide` use it. `submit_row` fence: only label `free` passes; `paid` keeps the old refusal text; anything else is refused `cost_unknown`. Old rows labelled `free (unverified)` etc. are refused until relabelled (they are all live/needs-human today).
3. `transitions.create_row`: cost comes from the Catalog row when `directories` gives one, else `unknown` (never a free default). Create rows also carry `build_action: create`.
4. `transitions._kind_of`: the row's own `kind` (fix|create) wins over the list it sits in. No NM branch.
5. `job/relabel_cost.py` (dry run by default): relabels cost from the Catalog for rows not yet built; rows in live/submitted/created-unlisted/pending-verify keep label and state. For NM it also stamps `build_action: create` on `kind: create` rows missing it. Backup `<file>.bak-t_c2310ea2` before write. Prints every changed row.
6. Tests `tests/cost_label_test.py` (added to CI): catalog value table, unknown -> row unknown -> submit refused `cost_unknown`, free control passes, relabel keeps live rows, `_kind_of` create-in-fix_queue, create_row, grep-count guard. Mutation run against old line 66 default quoted in the handoff.

## Not done in this PR
Ledger write (after merge, read before and after, only `queue_kind` and `build_action` on three NM rows). Queue file writes happen after dry run review. No Directory contact, no portal write, no STATE.md edit.
