# Plan: a Directory-specific subdomain root is a permalink (t_d99f99ea)

Cites lesson `docs/lessons/2026-12-11-a-test-that-makes-temp-dirs-must-own-their-removal.md`: the new test is offline, no prod DB, no live queue read.

## Problem
`recheck._is_entry_page` returns True for any empty path, so `_permalink` drops `https://nackemedia.hub.biz/` (hub.biz gives each business only its subdomain root) and the read is `no-permalink`; `transitions --to live` is refused for no Proof.

## Change (job/recheck.py only)
1. `_is_entry_page(url, directory=None)`: an empty path stays an entry page (bare homepage) UNLESS `directory` is given and the url host is a proper subdomain of the Directory domain that is not `www` (e.g. `nackemedia.hub.biz` for `hub.biz`). ENTRY_RE is unchanged, so `/add`, `/claim` on a subdomain are still entry pages; a query string still makes it non-bare.
2. `_permalink` passes `d`. No row-id/biz branch: same code for SCC and NM.
3. `resolve_by_search` unchanged.

## Tests (tests/recheck_subdomain_root_test.py, CI step)
Positive: `https://nackemedia.hub.biz/` for `hub.biz`; `_permalink` returns it. Negative: `https://hub.biz/`, `www.hub.biz`, `evilhub.biz`, `nackemedia.hub.biz.evil.com`, a different directory, no directory given, `x.hub.biz/add`, `/claim`. Existing R15/J1/X2/F1 tests must still pass.

## Data (after build)
Backup queue, dry-run then `recheck.py --queue nm-fix-queue.json --row nm-create-hub --write` with Python313, confirm Proof. The designrush 'Memphis' false mismatch is a separate defect: follow-up card, not in this change.
